"""The Office's analysis as a PDF: which departments have completed, are
filling or have not started, the key findings, the stages and the campuses.
Drawn from the same reading as the page (admin.analysis_context)."""

from __future__ import annotations

import io
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY, INK, MUTED = colors.HexColor("#0f2a5c"), colors.HexColor("#1d2433"), colors.HexColor("#5b6577")
LINE, HEAD = colors.HexColor("#d9dfe9"), colors.HexColor("#e9eef7")
GROUPS = [("complete", "Completed", "#15803d"), ("in_progress", "In progress", "#1d4ed8"),
          ("not_started", "Yet to fill", "#5b6577")]
WIDTH = A4[0] - 32 * mm


def _style(name, **kw):
    base = {"fontName": "Helvetica", "fontSize": 9, "leading": 12, "textColor": INK}
    return ParagraphStyle(name, **{**base, **kw})


BODY = _style("body")
SMALL = _style("small", fontSize=8, leading=10.5, textColor=MUTED)
CELL = _style("cell", fontSize=8.5, leading=11)
TH = _style("th", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=NAVY)
H1 = _style("h1", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=NAVY)
H2 = _style("h2", fontName="Helvetica-Bold", fontSize=12, leading=15, textColor=NAVY, spaceBefore=12, spaceAfter=5,
            keepWithNext=1)


def _p(text, style=CELL):
    return Paragraph(escape(str(text if text not in (None, "") else "—")), style)


def _table(head, rows, widths, th=TH):
    data = [[_p(h, th) for h in head]] + [[c if not isinstance(c, (str, int)) else _p(c) for c in r] for r in rows]
    t = Table(data, colWidths=[WIDTH * w for w in widths], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), HEAD), ("GRID", (0, 0), (-1, -1), .5, LINE),
                           ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 4),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


def build(ctx) -> io.BytesIO:
    from .db import to_ist
    pic, year = ctx["pic"], str(ctx["year"]).replace("-", "–")
    n, fill, t = pic["totals"]["departments"], pic["fill"], pic["totals"]
    when = to_ist(ctx["made"]).strftime("%d %b %Y, %I:%M %p")
    out = []

    logo = Path(__file__).parent / "static" / "img" / "jain-logo.png"
    if logo.exists():
        img = Image(str(logo), width=42 * mm, height=42 * mm * 319 / 1103)
        img.hAlign = "LEFT"
        out += [img, Spacer(1, 8)]
    where = ctx.get("place") or " and ".join(p["name"] for p in ctx["by_place"])
    out += [Paragraph(f"Board of Studies {escape(year)}: progress report" + (f", {escape(where)}" if where else ""), H1),
            Paragraph(f"Office of Academic Affairs · as of {when}", SMALL), Spacer(1, 10)]

    # the counts, as four boxes
    boxes = [(f"{t['percent']}%", "Progress", "#0f2a5c")] + [(len(fill[k]), w, c) for k, w, c in GROUPS]
    big = lambda v, c: Paragraph(str(v), _style("big", fontName="Helvetica-Bold", fontSize=20, leading=24,
                                                textColor=colors.HexColor(c)))
    tiles = Table([[big(v, c) for v, _, c in boxes], [_p(w, SMALL) for _, w, _ in boxes]], colWidths=[WIDTH / 4] * 4)
    tiles.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), .7, LINE), ("LINEAFTER", (0, 0), (-2, -1), .7, LINE),
                               ("LEFTPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 1), (-1, 1), 8)]))
    out += [tiles, Spacer(1, 4),
            Paragraph((f"{100 - t['percent']}% yet to finish · " if t["percent"] < 100 else "")
                      +
                      f"{pic['programmes']['complete']} of {pic['programmes']['total']} programmes completed, "
                      f"{pic['programmes']['started']} started", SMALL)]

    if ctx["by_place"]:
        out.append(Paragraph(escape(where), H2))
        out.append(_table(["Place", "Progress", "Completed", "In progress", "Yet to fill", "Programmes"],
                          [[p["name"], f"{p['percent']}%", p["complete"], p["in_progress"], p["not_started"],
                            f"{p['prog_done']}/{p['prog_total']}"]
                           for p in ctx["by_place"]], [.2, .16, .16, .16, .16, .16]))

    if ctx["findings"]:
        out.append(Paragraph("Key findings", H2))
    out += [Paragraph(f"{i}. {escape(f)}", _style("f", leftIndent=12, firstLineIndent=-12, spaceAfter=3))
            for i, f in enumerate(ctx["findings"], 1)]

    for key, word, colour in GROUPS:
        rows = fill[key]
        out.append(Paragraph(f'<font color="{colour}">{word}</font> ({len(rows)})', H2))
        if not rows:
            out.append(_p("No departments.", BODY))
        elif key == "not_started":
            out.append(_table(["#", "Department", "School", "Campus"],
                              [[i, r["dept"].get("dept_name"), r["dept"].get("school"), r["dept"].get("campus")]
                               for i, r in enumerate(rows, 1)], [.06, .4, .32, .22]))
        else:
            out.append(_table(["#", "Department", "Campus", "Stages", "Programmes", "Filling now"],
                              [[i, r["dept"].get("dept_name"), r["dept"].get("campus"),
                                f"{r['done']}/{r['total']} ({r['percent']}%)",
                                f"{r['prog_done']}/{len(r['programmes'])}", ", ".join(r["filling_now"])]
                               for i, r in enumerate(rows, 1)], [.06, .31, .18, .13, .13, .19]))

    out.append(Paragraph("Stage by stage", H2))
    out.append(_table(["Stage", "Progress", "Completed", "In progress", "Being corrected", "Yet to fill"],
                      [[f"{s['n']}. {s['title']}", f"{round(s['submitted'] * 100 / (n or 1))}%", s["submitted"], s["in_progress"], s["returned"], s["not_started"]]
                       for s in pic["stages"]], [.3, .13, .13, .14, .16, .14]))
    for title, key in (("By campus", "by_campus"), ("By school", "by_school")):
        if pic[key]:
            out.append(Paragraph(title, H2))
            out.append(_table([title[3:].capitalize(), "Departments", "Completed", "Stages completed"],
                              [[g["name"], g["departments"], g["complete"], f"{g['done']}/{g['total']} ({g['percent']}%)"]
                               for g in pic[key]], [.46, .16, .16, .22]))

    colour = {"submitted": "#146c35", "draft": "#1d4ed8", "returned": "#b42318"}
    tiny = _style("tiny", fontSize=7.5, leading=9.5)
    word = lambda c: Paragraph(f'<font color="{colour.get(c["status"], "#5b6577")}">{c["word"]}</font>', tiny) \
        if c else _p("—", tiny)
    out += [PageBreak(), Paragraph("Department details", _style("h", fontName="Helvetica-Bold", fontSize=14,
                                                               leading=18, textColor=NAVY))]
    for d in ctx["details"]:
        r, dept = d["row"], d["row"]["dept"]
        out += [Paragraph(escape(dept.get("dept_name") or dept["dept_code"]), H2),
                Paragraph(escape(" · ".join(x for x in (
                    dept["dept_code"], dept.get("school"), dept.get("campus"), f"{r['done']}/{r['total']} stages",
                    f"{r['prog_done']}/{len(r['programmes'])} programmes", f"{d['files']} documents") if x)),
                    _style("w", fontSize=8, leading=10.5, textColor=MUTED, keepWithNext=1, spaceAfter=4)),
                Paragraph(" &nbsp;|&nbsp; ".join(
                    f'{escape(s["title"])}: <font color="{colour.get(s["status"], "#5b6577")}">{s["word"]}'
                    + (f' {to_ist(s["at"]).strftime("%d %b %Y")}' if s["at"] else "") + "</font>" for s in d["stages"]),
                    _style("s", fontSize=8, leading=11, spaceAfter=5))]
        if d["programmes"]:
            k = len(d["heads"])
            fixed = [.29, .07, .085, .08, .08]
            out.append(_table(["Programme", "Level", "Courses", "Credits", "Syllabi"] + d["heads"],
                              [[_p(f"{p['name']} ({p['code']})", tiny), _p(p["level"], tiny), _p(p["courses"] or "—", tiny),
                                _p(p["credits"] or "—", tiny), _p(p["syllabi"] or "—", tiny)] + [word(c) for c in p["cells"]]
                               for p in d["programmes"]], fixed + [(1 - sum(fixed)) / k] * k, _style(
                                   "tth", fontName="Helvetica-Bold", fontSize=6.8, leading=8.6, textColor=NAVY, wordWrap=None)))

    def foot(c, doc):
        c.setFont("Helvetica", 7.5)
        c.setFillColor(MUTED)
        c.drawString(16 * mm, 9 * mm, f"JAIN (Deemed-to-be University) · Board of Studies {year} · {when}")
        c.drawRightString(A4[0] - 16 * mm, 9 * mm, f"Page {doc.page}")

    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                      bottomMargin=16 * mm, title=f"Board of Studies {year}: progress report",
                      author="Office of Academic Affairs").build(out, onFirstPage=foot, onLaterPages=foot)
    buf.seek(0)
    return buf
