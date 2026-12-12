"""Bo's pictures for the portal, from the jumping GIF in tools/brand/.

    python tools/make_bo_assets.py

Writes app/static/img/bo/, every picture see-through (no ground round Bo):
  bo-jump.webp   the 9-frame jump, looped (160 ms a frame)
  bo-still.webp  the first frame: Bo standing
  bo-face.webp   the same, with the three dots on the face taken out (filled in
                 from the white around them), so the page can draw its own dots
                 on top and bounce them while Bo "talks" (bo.js)

The GIF's ground is painted in three navies (#091f43 and two a shade lighter),
with a shadow under Bo. It is cut away (cut_out), and the shadow round her feet
stays as a soft see-through dark, so Bo stands on any page — white, grey or
dark. Every picture is cropped the same, so the still and the jump line up when one
replaces the other. Their version (a hash of the files) is written into bo.js,
which puts it on their URLs. Needs Pillow, numpy and scipy — only here, to make the
files; the portal itself just serves them.
"""
import hashlib
import re
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "tools" / "brand" / "bo-jump.gif"
OUT = ROOT / "app" / "static" / "img" / "bo"
BO_JS = ROOT / "app" / "static" / "js" / "bo.js"
PICS = ("bo-face.webp", "bo-jump.webp", "bo-still.webp")
CROP = (24, 0, 464, 337)          # every frame, with room for the jump and the gold lines
GROUND = (9, 31, 67)               # #091f43
# the only colours the GIF paints its open ground in (its own palette); the shadows
# round Bo use darker navies — the same ones as Bo's legs where they are in shade
GROUND_INKS = ((9, 31, 67), (11, 33, 71), (12, 35, 73))
LEG_GAP = 31                       # a gap shorter than this between Bo above and Bo below is Bo
SHADE = (9, 22, 48)                # the shadow, kept as a see-through dark
LUMA = np.array([0.299, 0.587, 0.114])


def cut_out(img, ref=None):
    """Bo off the navy ground, as RGBA. What is Bo is found on `ref` (the same
    frame, for the face picture), then applied to `img`'s colours.
    Colour alone cannot tell Bo's legs in her own shade from the shadow she
    casts (the same dark navies), so the picture is split along its edges (a
    watershed): seeds of sure ground (the GIF's ground navies reached from the
    edges) and of sure Bo (white, gold, bright navy) grow until they meet where
    the picture changes most (solid patches of the shadow she casts are sure
    ground too). Then a short dark gap between Bo above and Bo
    below (the top of a leg, under the body) is closed — never through the open
    ground's own navies. The shadow under Bo stays as a soft see-through dark;
    specks off Bo go (the jump's gold lines stay)."""
    g = np.array(GROUND, float)
    a = np.asarray((ref or img).convert("RGB")).astype(float)
    rgb = np.asarray(img.convert("RGB")).astype(float)
    d = np.sqrt(((a - g) ** 2).sum(axis=2))
    lum, glum = a @ LUMA, g @ LUMA
    lab, _ = ndimage.label(d < 6)
    edge = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    ground0 = np.isin(lab, sorted(edge))
    ai = a.astype(int)
    inks = np.zeros(a.shape[:2], bool)
    for c in GROUND_INKS:
        inks |= (ai == c).all(axis=2)
    lab_i, _ = ndimage.label(inks)
    edge_i = set(np.unique(np.concatenate([lab_i[0], lab_i[-1], lab_i[:, 0], lab_i[:, -1]]))) - {0}
    ground_ink = np.isin(lab_i, sorted(edge_i))
    sure_bo = ndimage.binary_erosion((lum > glum + 10) | (a[..., 2] - a[..., 0] > 72) | (d > 60))
    # the shadow she casts (darker than the ground, and not blue as her legs are): ground too,
    # where it is a solid patch (her own shading that this takes is closed back in below)
    cast = (a[..., 2] - a[..., 0] < 60) & (lum < glum - 2) & ~sure_bo
    sure_g = (ndimage.binary_erosion(ground0) | ground_ink | ndimage.binary_erosion(cast, iterations=2)) & ~sure_bo
    sm = ndimage.gaussian_filter(a, (1, 1, 0))
    grad = np.sqrt((ndimage.sobel(sm, axis=1) ** 2 + ndimage.sobel(sm, axis=0) ** 2).sum(axis=2))
    markers = np.zeros(a.shape[:2], np.int16)
    markers[sure_g] = 1
    markers[sure_bo] = 2
    body = ndimage.watershed_ift((grad / max(grad.max(), 1) * 65535).astype(np.uint16), markers) == 2
    body |= ndimage.binary_closing(body, np.ones((LEG_GAP, 1), bool)) & ~inks
    body = ndimage.binary_fill_holes(body) & (body | ~inks)
    body[:4] = body[-2:] = False                     # a frame's own edge is never Bo
    body[:, :2] = body[:, -2:] = False
    lab2, n2 = ndimage.label(body)
    if n2:
        ids = np.arange(1, n2 + 1)
        keep = ids[(ndimage.sum(body, lab2, ids) >= 60) | (ndimage.mean(d, lab2, ids) > 120)]
        body = np.isin(lab2, keep)
    # a soft edge, coloured from Bo (not the navy), so no dark rim shows on a light page
    near = ndimage.distance_transform_edt(~body, return_indices=True)[1]
    col = rgb[near[0], near[1]]
    alpha_b = np.where(body, 1.0, ndimage.gaussian_filter(body.astype(float), 0.7) * 1.6).clip(0, 1)
    alpha_b[body & ~ndimage.binary_erosion(body)] = 0.85
    # the shadow on the floor (only round her feet): as dark as it is darker than the ground
    rows = np.where(body.any(axis=1))[0]
    floor = (rows.max() - 0.12 * (rows.max() - rows.min())) if rows.size else 0
    under = np.arange(a.shape[0])[:, None] >= floor
    alpha_s = np.where(~body & under, ((glum - lum) / 22.0).clip(0, 1) * 0.45, 0.0)
    out_a = alpha_b + alpha_s * (1 - alpha_b)
    shade = np.array(SHADE, float)
    out = (col * alpha_b[..., None] + shade * (alpha_s * (1 - alpha_b))[..., None]) / np.maximum(out_a, 1e-6)[..., None]
    return Image.fromarray(np.dstack([out.clip(0, 255), out_a * 255]).astype("uint8"), "RGBA")


def pic_version():
    """A short hash of the three pictures: bo.js puts it on their URLs."""
    h = hashlib.sha256()
    for name in PICS:
        h.update((OUT / name).read_bytes())
    return h.hexdigest()[:8]


def stamp_version():
    """Writes the pictures' version into bo.js (PIC_V), so a browser fetches the new ones."""
    js = BO_JS.read_text(encoding="utf-8")
    new = re.sub(r'const PIC_V = "[0-9a-f]+";', f'const PIC_V = "{pic_version()}";', js, count=1)
    assert new != js or f'"{pic_version()}"' in js, "PIC_V not found in bo.js"
    BO_JS.write_text(new, encoding="utf-8")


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
    cut = [cut_out(f) for f in fr]
    cut[0].save(OUT / "bo-jump.webp", save_all=True, append_images=cut[1:], duration=ms, loop=0,
                quality=82, alpha_quality=90, method=6)
    cut[0].save(OUT / "bo-still.webp", quality=86, alpha_quality=90, method=6)
    mask, dots = face_dots(fr[0])
    cut_out(fill(fr[0], mask), ref=fr[0]).save(OUT / "bo-face.webp", quality=86, alpha_quality=90, method=6)
    stamp_version()
    w, h = fr[0].size
    print(f"{w}x{h}, {len(fr)} frames at {ms} ms")
    for x, y, r in dots:
        print(f"dot: left {100 * x / w:.2f}%  top {100 * y / h:.2f}%  size {200 * r / w:.2f}% of the width")
    for p in sorted(OUT.glob("*.webp")):
        print(p.name, p.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
