"""The BOS logo as vectors, from the concept in tools/brand/bos-logo-concept.webp.

    python tools/make_bos_logo.py [--font Montserrat[wght].ttf]

Writes:
  app/static/img/bos-logo.svg    the lockup: the BOS circle, BOARD OF STUDIES,
                                 LEARN • DISCUSS • GROW — navy and gold
  app/static/img/bos-mark.svg    the circle alone
  app/templates/_bos_logo.html   the lockup inline, its colours from CSS
                                 (--bos-logo-ink, --bos-logo-paper, --bos-logo-gold),
                                 so it is navy on white and white on navy
  app/templates/_bos_mark.html   the circle inline, the same way

The letters are Montserrat (SIL Open Font License), turned into paths here, so
the portal loads no font for the logo. Needs fontTools, only to make the files;
without --font the variable font is fetched from the google/fonts repository.
"""
import argparse
import tempfile
import urllib.request
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = Path(__file__).resolve().parents[1]
FONT_URL = "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf"
NAVY, GOLD, WHITE = "#011948", "#fbb50b", "#ffffff"


class Face:
    def __init__(self, var_font, weight):
        self.font = instancer.instantiateVariableFont(TTFont(var_font), {"wght": weight})
        self.cmap = self.font.getBestCmap()
        self.glyphs = self.font.getGlyphSet()
        self.upm = self.font["head"].unitsPerEm
        self.cap = self.font["OS/2"].sCapHeight

    def width(self, text, size, track=0.0):
        adv = sum(self.font["hmtx"][self.cmap[ord(c)]][0] for c in text)
        return adv * size / self.upm + track * (len(text) - 1)

    def path(self, text, x, baseline, size, track=0.0):
        """One path for the text, its left edge at x, standing on the baseline."""
        pen = SVGPathPen(self.glyphs)
        s = size / self.upm
        for c in text:
            g = self.cmap[ord(c)]
            if c != " ":
                self.glyphs[g].draw(TransformPen(pen, (s, 0, 0, -s, x, baseline)))
            x += self.font["hmtx"][g][0] * s + track
        return pen.getCommands()

    def fit(self, text, x, baseline, cap_px, width=None):
        """Text whose capitals are cap_px tall, stretched by tracking to the width."""
        size = cap_px * self.upm / self.cap
        track = 0.0
        if width:
            track = (width - self.width(text, size)) / max(1, len(text) - 1)
        return self.path(text, x, baseline, size, track), size, track


def build(font_path):
    heavy, black, semi = Face(font_path, 800), Face(font_path, 900), Face(font_path, 600)

    def to_width(face, text, x, baseline, width, track=0.0):
        """Text scaled so it spans the width (letters spaced by `track` units of its size)."""
        size = width / (face.width(text, 1000) / 1000 + track * (len(text) - 1) / 1000)
        return face.path(text, x, baseline, size, track * size / 1000), size

    # the circle: "BOS" in it, the gold dot between the O and the S
    cx, cy, r = 330, 340, 222
    bos_w = 352
    bos_x = cx - bos_w / 2
    probe = bos_w / (heavy.width("BOS", 1000) / 1000 + 2 * 0.01)
    base = cy + probe * heavy.cap / heavy.upm / 2
    bos, size = to_width(heavy, "BOS", bos_x, base, bos_w, track=10)
    o_end = bos_x + heavy.width("BO", size, 10 * size / 1000)
    cap_top = base - size * heavy.cap / heavy.upm
    dot = (o_end + 6, cap_top - 4, 23)
    # the name, each line as wide as the other
    board, s1 = to_width(black, "BOARD OF", 772, 302, 993, track=6)
    studies, s2 = to_width(black, "STUDIES", 772, 502, 998, track=6)
    # the motto: words in navy, the bullets as gold dots, from x0 to x1
    words = ["LEARN", "DISCUSS", "GROW"]
    cap, x0, x1, gap = 36, 1054, 1920, 40
    tsize = cap * semi.upm / semi.cap
    letters = sum(len(w) for w in words)
    natural = sum(semi.width(w, tsize) for w in words)
    track = (x1 - x0 - natural - gap * 4) / (letters - len(words))
    x = x0
    motto, golds = [], []
    for i, w in enumerate(words):
        motto.append(semi.path(w, x, 576, tsize, track))
        x += semi.width(w, tsize, track)
        if i < len(words) - 1:
            golds.append((x + gap, 576 - cap / 2, 7.5))
            x += gap * 2
    return {"circle": (cx, cy, r), "bos": bos, "dot": dot, "board": board, "studies": studies,
            "motto": " ".join(motto), "golds": golds, "bar": (772, 540, 1014 - 772, 34),
            "rule": (660, 160, 12, 415)}


def svg(p, ink, paper, gold, mark=False, attrs=""):
    # a CSS variable goes in style= (an SVG fill attribute does not take var() everywhere)
    def paint(c):
        return f'style="fill:{c}"' if c.startswith("var(") else f'fill="{c}"'
    cx, cy, r = p["circle"]
    dx, dy, dr = p["dot"]
    parts = [f'<circle cx="{cx}" cy="{cy}" r="{r}" {paint(ink)}/>',
             f'<path d="{p["bos"]}" {paint(paper)}/>',
             f'<circle cx="{dx:.1f}" cy="{dy:.1f}" r="{dr}" {paint(gold)}/>']
    if mark:
        box = f"{cx - r - 6} {cy - r - 6} {2 * r + 12} {2 * r + 12}"
    else:
        rx, ry, rw, rh = p["rule"]
        bx, by, bw, bh = p["bar"]
        parts += [f'<rect x="{rx}" y="{ry}" width="{rw}" height="{rh}" {paint(ink)}/>',
                  f'<path d="{p["board"]}" {paint(ink)}/>',
                  f'<path d="{p["studies"]}" {paint(ink)}/>',
                  f'<rect x="{bx}" y="{by}" width="{bw:.1f}" height="{bh}" {paint(ink)}/>',
                  f'<path d="{p["motto"]}" {paint(ink)}/>']
        parts += [f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rr}" {paint(gold)}/>' for x, y, rr in p["golds"]]
        box = "100 112 1832 476"
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}"{attrs}>' + "".join(parts) + "</svg>\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--font")
    font = ap.parse_args().font
    if not font:
        font = str(Path(tempfile.gettempdir()) / "Montserrat-wght.ttf")
        if not Path(font).exists():
            urllib.request.urlretrieve(FONT_URL, font)
    p = build(font)
    img, tpl = ROOT / "app" / "static" / "img", ROOT / "app" / "templates"
    (img / "bos-logo.svg").write_text(svg(p, NAVY, WHITE, GOLD))
    (img / "bos-mark.svg").write_text(svg(p, NAVY, WHITE, GOLD, mark=True))
    var = ("var(--bos-logo-ink, #011948)", "var(--bos-logo-paper, #ffffff)", "var(--bos-logo-gold, #fbb50b)")
    head = ('{# The BOS logo, inline (tools/make_bos_logo.py makes this file — do not edit by hand).\n'
            '   Colours: --bos-logo-ink, --bos-logo-paper, --bos-logo-gold (bos.css). #}\n')
    label = ' class="bos-logo{{ (" " ~ logo_cls) if logo_cls }}" role="img" aria-label="Board of Studies — Learn, Discuss, Grow"'
    (tpl / "_bos_logo.html").write_text(head + svg(p, *var, attrs=label))
    mlabel = ' class="bos-mark{{ (" " ~ logo_cls) if logo_cls }}" role="img" aria-label="BOS — Board of Studies"'
    (tpl / "_bos_mark.html").write_text(head + svg(p, *var, mark=True, attrs=mlabel))
    for f in ("bos-logo.svg", "bos-mark.svg"):
        print(f, (img / f).stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
