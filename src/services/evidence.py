"""Field verification and anti-spoofing (Extension 4).

Compares the complaint, the BEFORE photo and the AFTER photo, and the time and place stored inside each photo (EXIF).
Every check gives one of three results: matched, suspicious or uncertain. Missing or unclear evidence is "uncertain": we ask for more
evidence, it is NOT treated as cheating. Anything suspicious or uncertain goes to a human reviewer. The AI alone can never prove a repair:
even the best result is only "plausible" and a person still confirms it.

Only Pillow and numpy are used (no AI model), so the result is the same every time and every sentence can be explained.
"""
import hashlib
import io
import math
from datetime import datetime

import numpy as np
from PIL import Image, ImageOps

MATCHED, SUSPICIOUS, UNCERTAIN = "matched", "suspicious", "uncertain"
SAME_PHOTO = 6          # perceptual-hash distance (of 64 bits) at or below this = the same picture
MAX_DISTANCE_M = 150    # before and after photos farther apart than this are "a different location"
MIN_SIDE = 480          # smaller photos are too small to judge
BLUR_LIMIT = 40.0       # sharpness (variance of the Laplacian) below this = too blurry to judge
MIN_CHANGE, MAX_CHANGE = 0.02, 0.65   # share of the picture that changed between before and after


# ---------- reading a photo ----------
def open_image(data: bytes):
    img = Image.open(io.BytesIO(data))
    img.load()
    return ImageOps.exif_transpose(img).convert("RGB")


def _gray(img, size=None):
    g = img.convert("L")
    return np.asarray(g.resize(size, Image.LANCZOS) if size else g, dtype=float)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def dhash(img) -> int:
    """64-bit 'difference hash': survives resizing, re-saving and small colour changes."""
    g = _gray(img, (9, 8))
    bits = (g[:, 1:] > g[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def distance(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def sharpness(img) -> float:
    g = _gray(img)
    if min(g.shape) < 3:
        return 0.0
    lap = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return float(lap.var())


def _ratio(v):
    return float(v[0]) / float(v[1]) if isinstance(v, tuple) else float(v)


def _degrees(dms, ref):
    d, m, s = (_ratio(x) for x in dms)
    value = d + m / 60 + s / 3600
    return -value if ref in ("S", "W") else value


def metadata(data: bytes) -> dict:
    """{"taken": datetime|None, "lat": float|None, "lon": float|None}. Missing values are simply None."""
    out = {"taken": None, "lat": None, "lon": None}
    try:
        exif = Image.open(io.BytesIO(data)).getexif()
        stamp = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
        if stamp:
            out["taken"] = datetime.strptime(str(stamp).strip()[:19], "%Y:%m:%d %H:%M:%S")
        gps = exif.get_ifd(0x8825)
        if gps.get(2) and gps.get(4):
            out["lat"] = _degrees(gps[2], gps.get(1, "N"))
            out["lon"] = _degrees(gps[4], gps.get(3, "E"))
    except Exception:
        pass
    return out


def metres(a: dict, b: dict) -> float | None:
    if None in (a.get("lat"), a.get("lon"), b.get("lat"), b.get("lon")):
        return None
    p1, p2 = math.radians(a["lat"]), math.radians(b["lat"])
    dp, dl = p2 - p1, math.radians(b["lon"] - a["lon"])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def fingerprint(data: bytes) -> dict:
    img = open_image(data)
    return {"sha256": sha256(data), "dhash": dhash(img), "size": list(img.size)}


# ---------- comparing photos ----------
def _shrink(img, width=320):
    return img.resize((width, max(int(img.size[1] * width / img.size[0]), 1)), Image.BILINEAR) if img.size[0] > width else img


def _corr(a, b) -> float:
    a, b = a.flatten(), b.flatten()
    if a.std() == 0 or b.std() == 0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


def is_crop_of(small, big) -> bool:
    """True when `small` looks like a part of `big` (a cropped copy, even if enlarged again).
    Slides windows (40% to 85% of the picture) over `big` and compares each with `small`. It counts as a crop only when
    a smaller window matches almost perfectly AND matches much better than the whole picture does,
    so a normal before/after pair of the same spot is not mistaken for a crop."""
    big, small = _shrink(big), _shrink(small)
    w, h = big.size
    target = _gray(small, (32, 32))
    whole = _corr(_gray(big, (32, 32)), target)
    best = 0.0
    aspect = small.size[0] / small.size[1]
    for scale in (0.85, 0.8, 0.75, 0.7, 0.65, 0.6, 0.55, 0.5, 0.45, 0.4):
        cw = int(w * scale)
        ch = int(cw / aspect)
        if ch > h or cw < 32 or ch < 32:
            continue
        stepx, stepy = max((w - cw) // 10, 1), max((h - ch) // 10, 1)
        for x in range(0, w - cw + 1, stepx):
            for y in range(0, h - ch + 1, stepy):
                best = max(best, _corr(_gray(big.crop((x, y, x + cw, y + ch)), (32, 32)), target))
    return best >= 0.95 and best - whole >= 0.08


def changed_share(before, after) -> tuple[float, str]:
    """Share of the picture that is different, and where the biggest change is (3 x 3 grid)."""
    a, b = _gray(before, (96, 96)), _gray(after, (96, 96))
    diff = np.abs(a - b) > 30
    share = float(diff.mean())
    cells = [(diff[r * 32:(r + 1) * 32, c * 32:(c + 1) * 32].mean(), r, c) for r in range(3) for c in range(3)]
    _, r, c = max(cells)
    place = f"{('top', 'middle', 'bottom')[r]} {('left', 'centre', 'right')[c]}".replace("middle centre", "centre")
    return share, place


def layout_similarity(before, after) -> float:
    """How alike the two scenes are overall (-1..1). Low = probably a different place or a different view."""
    a, b = _gray(before, (24, 24)).flatten(), _gray(after, (24, 24)).flatten()
    if a.std() == 0 or b.std() == 0:
        return 0.0
    return float(np.corrcoef(a, b)[0, 1])


# ---------- the whole check ----------
def check(label, status, text):
    return {"check": label, "status": status, "text": text}


def analyze(before: bytes | None, after: bytes | None, complaint_time: datetime | None = None, mode: str = "before_after",
            note: str = "", earlier: list | None = None) -> dict:
    """earlier = fingerprints of photos already used on OTHER cases: [{"case": "GRV-000012", "sha256":..., "dhash":..., "bytes_path"?}].
    Returns {"checks": [...], "verdict", "summary", "needs_human", "fingerprints": {...}, "changes": text}."""
    checks, earlier = [], earlier or []
    prints = {}
    if mode == "officer_note" and not (before and after):
        ok = len((note or "").strip()) >= 20
        checks.append(check("Officer note", MATCHED if ok else UNCERTAIN,
                            "A written officer note is on file." if ok else "This category accepts an officer note, but the note is missing or too short."))
        return _finish(checks, prints, "No photos needed under the active policy (officer note).", mode)
    if not (before and after):
        what = "both photos" if not before and not after else ("the BEFORE photo" if not before else "the AFTER photo")
        checks.append(check("Photos provided", UNCERTAIN, f"Missing {what}. Please upload it so the repair can be compared."))
        return _finish(checks, prints, "", mode)
    try:
        img_b, img_a = open_image(before), open_image(after)
    except Exception:
        checks.append(check("Photos readable", UNCERTAIN, "One of the files could not be read as a photo. Please upload a JPG or PNG."))
        return _finish(checks, prints, "", mode)
    prints = {"before": fingerprint(before), "after": fingerprint(after)}
    meta_b, meta_a = metadata(before), metadata(after)

    # 1. the AFTER photo must not be the BEFORE photo, or any photo used on another case
    d = distance(prints["before"]["dhash"], prints["after"]["dhash"])
    if prints["before"]["sha256"] == prints["after"]["sha256"] or (d <= SAME_PHOTO and changed_share(img_b, img_a)[0] < 0.01):
        checks.append(check("Reused photo", SUSPICIOUS, "The AFTER photo is the same picture as the BEFORE photo, so it cannot show a repair."))
    elif is_crop_of(img_a, img_b) or is_crop_of(img_b, img_a):
        checks.append(check("Reused photo", SUSPICIOUS, "One photo is a cropped part of the other (same picture, cut smaller)."))
    else:
        reused = next((e for e in earlier if e.get("sha256") == prints["after"]["sha256"]
                       or distance(e["dhash"], prints["after"]["dhash"]) <= SAME_PHOTO), None)
        if reused:
            checks.append(check("Reused photo", SUSPICIOUS, f"The AFTER photo was already used on {reused.get('case', 'another case')}."))
        else:
            checks.append(check("Reused photo", MATCHED, "The AFTER photo is not a copy of the BEFORE photo or of earlier evidence."))

    # 2. quality
    for name, img in (("BEFORE", img_b), ("AFTER", img_a)):
        small = min(img.size) < MIN_SIDE
        blurry = sharpness(img) < BLUR_LIMIT
        if small or blurry:
            checks.append(check(f"{name} photo quality", UNCERTAIN,
                                f"The {name} photo is " + ("too small" if small else "too blurry") + " to judge. Ask for a clearer photo. This is not proof of cheating."))
        else:
            checks.append(check(f"{name} photo quality", MATCHED, f"The {name} photo is clear enough to compare."))

    # 3. time
    tb, ta = meta_b["taken"], meta_a["taken"]
    if tb is None or ta is None:
        checks.append(check("Photo time", UNCERTAIN, "A photo has no time stamp inside it, so the order cannot be checked. Ask for the original photo from the camera."))
    elif ta <= tb:
        checks.append(check("Photo time", SUSPICIOUS, f"The AFTER photo ({ta:%d %b %H:%M}) was taken before or at the same time as the BEFORE photo ({tb:%d %b %H:%M})."))
    elif complaint_time and tb < complaint_time.replace(tzinfo=None) - _day():
        checks.append(check("Photo time", SUSPICIOUS, f"The BEFORE photo ({tb:%d %b %Y}) is older than the complaint ({complaint_time:%d %b %Y})."))
    else:
        checks.append(check("Photo time", MATCHED, f"BEFORE {tb:%d %b %H:%M}, AFTER {ta:%d %b %H:%M}: the order is correct."))

    # 4. place
    gap = metres(meta_b, meta_a)
    if gap is None:
        checks.append(check("Photo location", UNCERTAIN, "A photo has no GPS location inside it, so the place cannot be checked. Ask for a photo with location on."))
    elif gap > MAX_DISTANCE_M:
        checks.append(check("Photo location", SUSPICIOUS, f"The two photos were taken {gap:,.0f} m apart, so they may not show the same place."))
    else:
        checks.append(check("Photo location", MATCHED, f"Both photos were taken within {max(gap, 1):,.0f} m of each other."))

    # 5. what changed
    sim, (share, where) = layout_similarity(img_b, img_a), changed_share(img_b, img_a)
    if sim < 0.3:
        checks.append(check("Same scene", SUSPICIOUS, "The two photos do not look like the same place (the overall layout is very different)."))
        changes = "The scenes look different, so no repair can be compared."
    elif share < MIN_CHANGE:
        checks.append(check("Visible change", SUSPICIOUS, f"Almost nothing changed ({share:.1%} of the picture). The problem may still be there."))
        changes = f"Only {share:.1%} of the picture changed."
    elif share > MAX_CHANGE:
        checks.append(check("Visible change", UNCERTAIN, f"Most of the picture changed ({share:.0%}). Lighting or a different angle could explain this. A person should look."))
        changes = f"{share:.0%} of the picture changed."
    else:
        checks.append(check("Visible change", MATCHED, f"{share:.0%} of the picture changed, mostly {where}. This fits a local repair."))
        changes = f"{share:.0%} of the picture changed, mostly {where}."
    return _finish(checks, prints, changes, mode)


def _day():
    from datetime import timedelta
    return timedelta(days=1)


def _finish(checks, prints, changes, mode) -> dict:
    states = {c["status"] for c in checks}
    if SUSPICIOUS in states:
        verdict, needs = "needs_review", True
        summary = "Something looks wrong. A human reviewer must look at this evidence before the case can be resolved."
    elif UNCERTAIN in states:
        verdict, needs = "needs_more_evidence", True
        summary = "The evidence is not clear enough to judge. Ask for more evidence. This is not proof of cheating."
    else:
        verdict, needs = "plausible", True
        summary = "The evidence looks consistent with a repair. A person still confirms it: the AI alone cannot prove a repair."
    return {"checks": checks, "verdict": verdict, "summary": summary, "needs_human": needs,
            "fingerprints": prints, "changes": changes, "mode": mode}