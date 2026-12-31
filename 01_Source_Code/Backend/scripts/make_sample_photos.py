"""Make demo photos for the field-verification demo (Extension 4).  Run:  python scripts/make_sample_photos.py [folder]
They are drawn pictures with real time and GPS stored inside (EXIF), so no real person or place appears in them.
Files made:
  before.jpg            pothole on a road, 10:00, Nanded
  after_good.jpg        the same road, pothole filled, 11:30, 20 m away   -> plausible repair
  after_reused.jpg      the BEFORE picture again, with a later time       -> reused photo
  after_cropped.jpg     a cut-out of the BEFORE picture, enlarged         -> cropped copy
  after_other_place.jpg a different road, 5 km away                       -> different location
  after_no_metadata.jpg the good repair photo, but without time and GPS   -> uncertain (ask for more evidence)
  after_blurry.jpg      the good repair photo, blurred                    -> uncertain (ask for a clearer photo)
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 800, 600


def scene(seed: int, pothole: bool, brightness: float = 1.0, noise_seed: int = 0):
    rng = np.random.default_rng(seed)
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(240):                                   # sky
        d.line([(0, y), (W, y)], fill=(110 + y // 4, 160 + y // 5, 220))
    x = 0
    while x < W:                                           # houses
        w, h = int(rng.integers(70, 150)), int(rng.integers(60, 170))
        color = tuple(int(c) for c in rng.integers(90, 200, 3))
        d.rectangle([x, 240 - h, x + w, 240], fill=color)
        for wx in range(x + 12, x + w - 16, 30):
            d.rectangle([wx, 240 - h + 15, wx + 14, 240 - h + 35], fill=(235, 225, 150))
        x += w + int(rng.integers(0, 25))
    d.rectangle([0, 240, W, H], fill=(60, 120, 60))        # grass
    d.polygon([(0, H), (W, H), (W * 0.62, 240), (W * 0.38, 240)], fill=(88, 88, 92))   # road
    for i in range(7):                                     # lane marks
        t0, t1 = i / 7, (i + 0.5) / 7
        def pt(t, off):
            y = H - (H - 240) * t
            return (W / 2 + off * (0.2 + 0.8 * (1 - t)), y)
        d.polygon([pt(t0, -9), pt(t0, 9), pt(t1, 9), pt(t1, -9)], fill=(235, 235, 235))
    if pothole:
        d.ellipse([300, 430, 560, 550], fill=(25, 22, 20))
        d.ellipse([320, 445, 540, 535], fill=(45, 40, 36))
    else:
        d.ellipse([300, 430, 560, 550], fill=(78, 78, 82))   # patched
    arr = np.asarray(img, dtype=float)
    arr += np.random.default_rng(noise_seed).normal(0, 9, arr.shape)   # film grain keeps the photo sharp
    arr *= brightness
    return Image.fromarray(np.clip(arr, 0, 255).astype("uint8"))


def save(img, path, taken=None, lat=None, lon=None):
    exif = Image.Exif()
    if taken:
        exif[0x0132] = taken
        exif.get_ifd(0x8769)[0x9003] = taken
    if lat is not None:
        g = exif.get_ifd(0x8825)
        g[1], g[3] = "N" if lat >= 0 else "S", "E" if lon >= 0 else "W"
        for tag, v in ((2, abs(lat)), (4, abs(lon))):
            deg = int(v); minutes = int((v - deg) * 60)
            g[tag] = (float(deg), float(minutes), round((v - deg - minutes / 60) * 3600, 2))
    img.save(path, "JPEG", quality=92, exif=exif if (taken or lat is not None) else b"")


def main(folder="sample_photos"):
    out = Path(folder); out.mkdir(parents=True, exist_ok=True)
    lat, lon = 19.1383, 77.3210                              # Nanded
    before = scene(1, True, noise_seed=11)
    save(before, out / "before.jpg", "2026:12:30 10:00:00", lat, lon)
    good = scene(1, False, brightness=1.04, noise_seed=22)
    save(good, out / "after_good.jpg", "2026:12:30 11:30:00", lat + 0.00015, lon + 0.0001)
    save(before, out / "after_reused.jpg", "2026:12:30 12:10:00", lat, lon)
    crop = before.crop((int(W * .15), int(H * .2), int(W * .85), int(H * .9))).resize((W, H), Image.LANCZOS)
    save(crop, out / "after_cropped.jpg", "2026:12:30 12:15:00", lat, lon)
    save(scene(7, False, noise_seed=33), out / "after_other_place.jpg", "2026:12:30 12:20:00", lat + 0.045, lon + 0.01)
    save(good, out / "after_no_metadata.jpg")
    save(good.filter(ImageFilter.GaussianBlur(9)), out / "after_blurry.jpg", "2026:12:30 11:30:00", lat, lon)
    print("Made", len(list(out.glob("*.jpg"))), "photos in", out.resolve())


if __name__ == "__main__":
    main(*sys.argv[1:2])