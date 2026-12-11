"""Bo's pictures for the portal, from the jumping GIF in tools/brand/.

    python tools/make_bo_assets.py

Writes app/static/img/bo/:
  bo-jump.webp   the 9-frame jump, looped (160 ms a frame), on its navy ground
  bo-still.webp  the first frame: Bo standing
  bo-face.webp   the same, with the three dots on the face taken out (filled in
                 from the white around them), so the page can draw its own dots
                 on top and bounce them while Bo "talks" (bo.js)

The GIF's ground is a flat navy, #091f43: Bo always stands on that colour
(--bos-stage in bos.css). Every picture is cropped the same, so the still and
the jump line up when one replaces the other. Needs Pillow, numpy and scipy —
only here, to make the files; the portal itself just serves them.
"""
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "tools" / "brand" / "bo-jump.gif"
OUT = ROOT / "app" / "static" / "img" / "bo"
CROP = (24, 0, 464, 337)          # every frame, with room for the jump and the gold lines
GROUND = (9, 31, 67)               # #091f43


def frames():
    im = Image.open(SRC)
    out = []
    for i in range(im.n_frames):
        im.seek(i)
        out.append(im.convert("RGB").crop(CROP))
    return out, im.info.get("duration", 160)


def face_dots(still):
    """The three navy dots inside the white face: a mask of them, a little wider."""
    a = np.asarray(still).astype(int)
    white = a.min(axis=2) > 200
    lab, n = ndimage.label(white)
    sizes = ndimage.sum(white, lab, range(1, n + 1))
    panel = lab == (int(np.argmax(sizes)) + 1)
    holes = ndimage.binary_fill_holes(panel) & ~panel
    lab2, n2 = ndimage.label(holes)
    dots = [i for i in range(1, n2 + 1) if (lab2 == i).sum() > 200]
    assert len(dots) == 3, f"expected 3 dots, found {len(dots)}"
    mask = np.isin(lab2, dots)
    centres = []
    for i in dots:
        ys, xs = np.where(lab2 == i)
        centres.append((xs.mean(), ys.mean(), (xs.max() - xs.min() + 1) / 2))
    return ndimage.binary_dilation(mask, iterations=3), sorted(centres)


def fill(img, mask, rounds=900):
    """Fill the masked pixels smoothly from their neighbours (harmonic fill)."""
    a = np.asarray(img).astype(float)
    m = mask[..., None]
    out = a.copy()
    out[mask] = a[~mask].mean(axis=0)
    for _ in range(rounds):
        avg = (np.roll(out, 1, 0) + np.roll(out, -1, 0) + np.roll(out, 1, 1) + np.roll(out, -1, 1)) / 4
        out = np.where(m, avg, a)
    return Image.fromarray(np.clip(out, 0, 255).astype("uint8"))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    fr, ms = frames()
    fr[0].save(OUT / "bo-jump.webp", save_all=True, append_images=fr[1:], duration=ms, loop=0,
               quality=82, method=6)
    fr[0].save(OUT / "bo-still.webp", quality=86, method=6)
    mask, dots = face_dots(fr[0])
    fill(fr[0], mask).save(OUT / "bo-face.webp", quality=86, method=6)
    w, h = fr[0].size
    print(f"{w}x{h}, {len(fr)} frames at {ms} ms")
    for x, y, r in dots:
        print(f"dot: left {100 * x / w:.2f}%  top {100 * y / h:.2f}%  size {200 * r / w:.2f}% of the width")
    for p in sorted(OUT.glob("*.webp")):
        print(p.name, p.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
