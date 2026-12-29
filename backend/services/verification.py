"""Extension 4: Field Verification & Anti-Spoofing (pure Pillow + NumPy).

Compares the original complaint, before/after photos, and available EXIF time/location metadata:
- Perceptual difference hash (dHash 64-bit) & Hamming distance -> detects reused/identical copies.
- Sliding cropped-copy check across normalized edge/intensity patches -> detects cropped copies.
- Change summary (mean pixel delta, changed-region %) -> explains what appears to have changed.
- EXIF metadata inspection (DateTimeOriginal, GPS, Software edit tags, dimensions/aspect).

Design rule from the brief:
- Missing timestamp or unclear image = reason to ask for more evidence, NOT proof of cheating.
- AI/automated assessment alone can NEVER prove a repair happened; doubtful evidence routes to human review.
"""
import io
import json
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import ExifTags, Image, ImageDraw, ImageFilter

from backend.services.ext_store import get_conn, utc_now_iso

DEMO_PHOTO_DIR = Path(__file__).resolve().parent.parent / "data" / "demo_photos"


def _dhash(img: Image.Image, hash_size: int = 8) -> int:
    gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    arr = np.asarray(gray, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bits = 0
    for b in diff.flatten():
        bits = (bits << 1) | int(b)
    return bits


def _hamming(h1: int, h2: int) -> int:
    return (h1 ^ h2).bit_count()


def _extract_exif(img: Image.Image) -> dict:
    info = {
        "width": img.size[0],
        "height": img.size[1],
        "format": img.format,
        "timestamp": None,
        "has_gps": False,
        "gps_lat": None,
        "gps_lon": None,
        "software": None,
    }
    try:
        exif = img.getexif()
        if not exif:
            return info
        tag_map = {ExifTags.TAGS.get(k, k): v for k, v in exif.items()}
        info["timestamp"] = tag_map.get("DateTimeOriginal") or tag_map.get("DateTime")
        info["software"] = tag_map.get("Software")
        if 34853 in exif:  # GPSInfo IFD
            gps = exif.get_ifd(34853)
            if gps:
                info["has_gps"] = True
                info["gps_lat"] = _dms_to_deg(gps.get(2), gps.get(1))
                info["gps_lon"] = _dms_to_deg(gps.get(4), gps.get(3))
    except Exception:
        pass
    return info


def _dms_to_deg(dms, ref):
    if not dms or len(dms) != 3:
        return None
    try:
        deg = float(dms[0]) + float(dms[1]) / 60.0 + float(dms[2]) / 3600.0
        if ref in ("S", "W"):
            deg = -deg
        return round(deg, 5)
    except Exception:
        return None


def _approx_distance_m(lat1, lon1, lat2, lon2) -> float | None:
    if None in (lat1, lon1, lat2, lon2):
        return None
    # Haversine approximation in meters
    r = 6371000.0
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp = np.radians(lat2 - lat1)
    dl = np.radians(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return float(2 * r * np.arctan2(np.sqrt(a), np.sqrt(1 - a)))


def _detect_cropped_copy(before: Image.Image, after: Image.Image) -> tuple[bool, float]:
    """Compare normalized center/quadrant crops of `before` against `after` to catch cropped copies."""
    b_gray = np.asarray(before.convert("L").resize((64, 64), Image.Resampling.LANCZOS), dtype=float)
    a_gray = np.asarray(after.convert("L").resize((64, 64), Image.Resampling.LANCZOS), dtype=float)

    def ncc(x, y):
        x0, y0 = x - x.mean(), y - y.mean()
        denom = float(np.linalg.norm(x0) * np.linalg.norm(y0))
        if denom == 0:
            return 0.0
        return float(np.sum(x0 * y0) / denom)

    full_corr = ncc(b_gray, a_gray)
    best_crop_corr = 0.0
    # Test 55%-85% sub-crops of `before` resized to match `after`
    bw, bh = before.size
    for frac in (0.85, 0.75, 0.65, 0.55):
        cw, ch = int(bw * frac), int(bh * frac)
        if cw < 32 or ch < 32:
            continue
        offsets = [
            ((bw - cw) // 2, (bh - ch) // 2),
            (0, 0),
            (bw - cw, 0),
            (0, bh - ch),
            (bw - cw, bh - ch),
        ]
        for ox, oy in offsets:
            crop = before.crop((ox, oy, ox + cw, oy + ch)).convert("L").resize((64, 64), Image.Resampling.LANCZOS)
            c_arr = np.asarray(crop, dtype=float)
            corr = ncc(c_arr, a_gray)
            if corr > best_crop_corr:
                best_crop_corr = corr
    # True cropped copy aligns MUCH better with a zoomed sub-crop than with the full frame
    is_cropped = best_crop_corr >= 0.92 and (best_crop_corr - full_corr) >= 0.08
    return is_cropped, round(max(full_corr, best_crop_corr), 3)


def _blur_score(img: Image.Image) -> float:
    gray = img.convert("L").resize((128, 128), Image.Resampling.LANCZOS)
    edges = np.asarray(gray.filter(ImageFilter.FIND_EDGES), dtype=float)
    return round(float(edges.var()), 1)


def _visual_change(before: Image.Image, after: Image.Image) -> dict:
    b_arr = np.asarray(before.convert("RGB").resize((128, 128), Image.Resampling.LANCZOS), dtype=float)
    a_arr = np.asarray(after.convert("RGB").resize((128, 128), Image.Resampling.LANCZOS), dtype=float)
    diff = np.abs(b_arr - a_arr).mean(axis=2)
    changed_pct = float((diff > 28.0).mean() * 100.0)
    mean_delta = float(diff.mean())
    # Describe which band changed most (top sky/background vs middle vs bottom road surface)
    h = diff.shape[0]
    bottom_chg = float(diff[h // 2 :, :].mean())
    top_chg = float(diff[: h // 2, :].mean())
    region = "lower/surface area (consistent with road/pipe repair)" if bottom_chg > top_chg * 1.15 else "whole frame / upper area"
    return {
        "changed_pct": round(changed_pct, 1),
        "mean_delta": round(mean_delta, 1),
        "primary_region": region,
    }


def analyze_pair(
    before_bytes: bytes,
    after_bytes: bytes,
    complaint_text: str = "",
    before_label: str = "before.jpg",
    after_label: str = "after.jpg",
    before_meta: dict | None = None,
    after_meta: dict | None = None,
    known_hashes: list[str] | None = None,
) -> dict:
    """Compare before/after images and metadata. Returns structured findings (matched, suspicious, uncertain)."""
    before = Image.open(io.BytesIO(before_bytes))
    after = Image.open(io.BytesIO(after_bytes))
    b_exif = {**_extract_exif(before), **(before_meta or {})}
    a_exif = {**_extract_exif(after), **(after_meta or {})}

    b_hash = _dhash(before)
    a_hash = _dhash(after)
    dist = _hamming(b_hash, a_hash)
    is_crop, crop_corr = _detect_cropped_copy(before, after)
    change = _visual_change(before, after)
    a_sharp = _blur_score(after)

    matched = []
    suspicious = []
    uncertain = []

    # 1. Exact / near-duplicate reuse check
    if before_bytes == after_bytes or dist <= 4:
        suspicious.append(
            f"Reused or nearly identical photo detected (perceptual hash distance={dist}/64)."
        )
    elif known_hashes and any(_hamming(a_hash, int(h, 16)) <= 4 for h in known_hashes if h):
        suspicious.append("After-photo matches a previously submitted repair photo from another case.")
    elif is_crop and dist > 4:
        suspicious.append(
            f"Possible cropped/zoomed copy of the before-photo detected (crop correlation={crop_corr:.2f})."
        )
    else:
        matched.append(
            f"Distinct before/after imagery (hash distance={dist}/64, ~{change['changed_pct']}% pixels changed in {change['primary_region']})."
        )

    # 2. Location check (GPS)
    if b_exif.get("has_gps") and a_exif.get("has_gps"):
        meters = _approx_distance_m(b_exif["gps_lat"], b_exif["gps_lon"], a_exif["gps_lat"], a_exif["gps_lon"])
        if meters is not None:
            if meters > 250:
                suspicious.append(f"Location mismatch: photos appear ~{int(meters)}m apart (possible wrong site).")
            else:
                matched.append(f"GPS coordinates match within ~{int(meters)}m.")
    else:
        uncertain.append("GPS location metadata missing — ask for geo-tagged confirmation (not proof of cheating).")

    # 3. Timestamp check
    bt, at = b_exif.get("timestamp"), a_exif.get("timestamp")
    if bt and at:
        try:
            def _norm_ts(v):
                s = str(v).strip()
                if " " in s:
                    d_part, t_part = s.split(" ", 1)
                    return f"{d_part.replace(':', '-')} {t_part}"
                return s
            b_dt = datetime.fromisoformat(_norm_ts(bt))
            a_dt = datetime.fromisoformat(_norm_ts(at))
            if a_dt < b_dt:
                suspicious.append(f"After-photo timestamp ({at}) is earlier than before-photo timestamp ({bt}).")
            else:
                matched.append(f"Timestamp order is consistent (before: {bt}, after: {at}).")
        except Exception:
            uncertain.append("Timestamp format could not be parsed cleanly — request clearer evidence.")
    else:
        uncertain.append("Capture timestamp missing from EXIF — request time-stamped evidence (does not prove cheating).")

    # 4. Blur / resolution check
    if a_sharp < 25 or min(after.size) < 160:
        uncertain.append(f"After-photo is blurry or low-resolution ({after.size[0]}x{after.size[1]}, sharpness={a_sharp}) — ask for a clearer photo.")
    else:
        matched.append(f"After-photo clarity is acceptable ({after.size[0]}x{after.size[1]}).")

    # 5. Edit software hint
    sw = str(a_exif.get("software") or "").lower()
    if any(k in sw for k in ("photoshop", "gimp", "snapseed", "picsart", "canva")):
        suspicious.append(f"Editing software tag detected in metadata: '{a_exif['software']}'.")

    # 6. Verdict (NEVER auto-proves repair without human officer!)
    if suspicious:
        verdict = "Suspicious — Send to Human Reviewer"
        requires_human = True
    elif uncertain:
        verdict = "Needs More Evidence (Human Review)"
        requires_human = True
    else:
        verdict = "Plausible Repair — Ready for Human Confirmation"
        requires_human = True  # AI assessment alone never proves a repair happened

    return {
        "before_label": before_label,
        "after_label": after_label,
        "before_hash": f"{b_hash:016x}",
        "after_hash": f"{a_hash:016x}",
        "distance": dist,
        "crop_correlation": crop_corr,
        "change_summary": change,
        "matched": matched,
        "suspicious": suspicious,
        "uncertain": uncertain,
        "verdict": verdict,
        "requires_human": requires_human,
        "explanation": (
            f"Compared against complaint ({complaint_text[:100]}): "
            f"{len(matched)} check(s) matched, {len(suspicious)} suspicious flag(s), "
            f"{len(uncertain)} uncertain/missing evidence note(s). "
            "AI checks cannot prove a repair alone; a human reviewer confirms closure."
        ),
    }


def save_verification(case_id: str, result: dict, db_path: Path | None = None) -> int:
    conn = get_conn(db_path)
    try:
        cur = conn.execute(
            """
            INSERT INTO field_verifications
                (case_id, before_label, after_label, before_hash, after_hash, distance,
                 verdict, findings_json, requires_human, reviewer_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending Review', ?)
            """,
            (
                case_id,
                result["before_label"],
                result["after_label"],
                result["before_hash"],
                result["after_hash"],
                result["distance"],
                result["verdict"],
                json.dumps(result, ensure_ascii=False),
                int(result["requires_human"]),
                utc_now_iso(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_verifications(case_id: str | None = None, db_path: Path | None = None) -> list[dict]:
    conn = get_conn(db_path)
    try:
        if case_id:
            rows = conn.execute(
                "SELECT * FROM field_verifications WHERE case_id = ? ORDER BY id DESC", (case_id,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM field_verifications ORDER BY id DESC LIMIT 50").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["findings"] = json.loads(d.pop("findings_json") or "{}")
            out.append(d)
        return out
    finally:
        conn.close()


def ensure_sample_photos() -> dict[str, Path]:
    """Generate clean, realistic synthetic road-repair demo photos for the Extension 4 demo check."""
    DEMO_PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    before_p = DEMO_PHOTO_DIR / "pothole_before.png"
    after_good_p = DEMO_PHOTO_DIR / "pothole_after_repaired.png"
    after_crop_p = DEMO_PHOTO_DIR / "pothole_after_cropped_spoof.png"

    if not before_p.is_file():
        img = Image.new("RGB", (480, 320), (145, 195, 235))
        draw = ImageDraw.Draw(img)
        # Road horizon & asphalt
        draw.rectangle([0, 120, 480, 320], fill=(82, 86, 92))
        draw.rectangle([0, 110, 480, 125], fill=(120, 150, 95))
        # Lane markings
        for x in (40, 160, 280, 400):
            draw.rectangle([x, 190, x + 60, 198], fill=(235, 235, 225))
        # Buildings / landmark cue
        draw.rectangle([30, 45, 110, 112], fill=(210, 190, 165))
        draw.rectangle([350, 55, 445, 112], fill=(195, 175, 155))
        # Large dark pothole filled with murky water
        draw.ellipse([135, 215, 345, 292], fill=(42, 38, 36), outline=(115, 108, 100), width=5)
        draw.ellipse([160, 228, 320, 280], fill=(78, 86, 94))
        draw.text((16, 16), "Nanded Main Rd - BEFORE REPAIR", fill=(20, 35, 60))
        img.save(before_p, format="PNG")

    if not after_good_p.is_file():
        img = Image.new("RGB", (480, 320), (165, 212, 245))
        draw = ImageDraw.Draw(img)
        # Brighter afternoon daylight + fresh dark tarred patch + white stripe restored + green verge
        draw.rectangle([0, 118, 480, 320], fill=(96, 100, 108))
        draw.rectangle([0, 106, 480, 122], fill=(102, 162, 82))
        draw.rectangle([28, 42, 114, 112], fill=(224, 206, 182))
        draw.rectangle([346, 52, 448, 112], fill=(210, 190, 168))
        # Large repaired asphalt patch covering the former pothole
        draw.rectangle([108, 200, 378, 306], fill=(46, 50, 56), outline=(140, 146, 154), width=4)
        for y in range(214, 298, 12):
            draw.line([(116, y), (370, y)], fill=(64, 68, 76), width=2)
        for x in (36, 156, 276, 396):
            draw.rectangle([x, 186, x + 64, 197], fill=(250, 250, 240))
        # Orange safety cones moved aside after paving
        draw.polygon([(40, 250), (26, 292), (54, 292)], fill=(240, 110, 25))
        draw.polygon([(436, 250), (422, 292), (450, 292)], fill=(240, 110, 25))
        draw.text((16, 16), "Nanded Main Rd - AFTER REPAIR PATCH", fill=(18, 92, 42))
        img.save(after_good_p, format="PNG")

    if not after_crop_p.is_file():
        base = Image.open(before_p).convert("RGB")
        # Cropped/zoomed copy of the same before photo (anti-spoofing test!)
        cropped = base.crop((60, 40, 420, 280)).resize((480, 320), Image.Resampling.LANCZOS)
        cropped.save(after_crop_p, format="PNG")

    return {
        "before": before_p,
        "after_repaired": after_good_p,
        "after_cropped": after_crop_p,
    }
