"""
A programme's Curriculum and Syllabus as Word documents, laid out as the
Office of Academics' own templates are:

    Curriculum   the BCom (Corporate Finance) programme-structure document —
                 landscape, the JAIN logo and the programme's line in the
                 header, "Prepared and Approved by Office of Academics" in the
                 footer; the title block, the profile (items 1 to 12), the
                 Classification of Credits, the Programme Structure semester
                 by semester, the Summary and Annexure I (minors)
    Syllabus     Template_Syllabus — one bordered sheet per course: the
                 programme, code and name, credits and hours, pedagogy,
                 course outcomes, modules with their hours, skill development
                 activities and books for reference

Both are built from what the department entered, so they are always current.
The letterhead (logo, header line, footer) comes from
app/doc_templates/jain_base.docx — the curriculum template with its body
removed.
"""

from __future__ import annotations

import copy
import contextvars
import functools
import io
import re
from datetime import datetime

from .db import now_ist
from pathlib import Path

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Emu, Pt, RGBColor

from .schema import DEFAULT_REGULATIONS, FLOW_SHORT, STAGE_BY_KEY, btl, contact_hours
from .workflow import programmes_of

BASE = Path(__file__).parent / "doc_templates" / "jain_base.docx"

# the template's own colours
GREEN = "C6E0B4"      # table titles and column heads
PALE = "D9EAD3"       # course-group bands
BLUE = "ADD8E6"       # Honours / Honours with Research bands
NAVY = "1F4E79"       # semester bands, headings

GROUP_HEADS = [
    ("Major (Core)", "MAJOR COURSES — CORE COURSES (CC)"),
    ("Discipline Specific Elective (DSE)", "DISCIPLINE SPECIFIC ELECTIVES"),
    ("Minor Stream", "MINOR COURSES"),
    ("Multidisciplinary", "MULTIDISCIPLINARY / OPEN ELECTIVE COURSES"),
    ("Ability Enhancement Courses (AEC)", "ABILITY ENHANCEMENT COURSES"),
    ("Ability Enhancement Courses (AEC) - Language", "ABILITY ENHANCEMENT COURSES — LANGUAGE"),
    ("Skill Enhancement Courses (SEC)", "SKILL ENHANCEMENT COURSES"),
    ("SEC (TD/PCL)", "SKILL ENHANCEMENT COURSES (TD/PCL)"),
    ("Value Added Courses (VAC)", "VALUE ADDED COURSES"),
    ("Summer Internship", "SUMMER INTERNSHIP"),
    ("Research Project / Dissertation", "RESEARCH PROJECT / DISSERTATION"),
    # a No UGC department's own categories
    ("Programme Core Course (PCC)", "PROGRAMME CORE COURSES (PCC)"),
    ("Basic Science Course (BSC)", "BASIC SCIENCE COURSES (BSC)"),
    ("Engineering Science Course (ESC)", "ENGINEERING SCIENCE COURSES (ESC)"),
    ("Humanities, Social Sciences and Management Course (HSMC)",
     "HUMANITIES, SOCIAL SCIENCES AND MANAGEMENT COURSES (HSMC)"),
    ("Programme Elective Course (PEC)", "PROGRAMME ELECTIVE COURSES (PEC)"),
    ("Open Elective Course (OEC)", "OPEN ELECTIVE COURSES (OEC)"),
    ("Generic Elective Course (GEC)", "GENERIC ELECTIVE COURSES (GEC)"),
    ("Project (PROJ)", "PROJECT (PROJ)"),
    ("Mandatory Non-Credit Course", "MANDATORY NON-CREDIT COURSES"),
    ("Mandatory Non-Credit Audit Course", "MANDATORY NON-CREDIT AUDIT COURSES"),
    # a PG programme's: the PG Course Matrix's six, in its order
    ("Generic Core", "GENERIC CORE"),
    ("Specialisation Core", "SPECIALISATION CORE"),
    ("Specialisation Elective", "SPECIALISATION ELECTIVE"),
    ("Open Elective", "OPEN ELECTIVE"),
    ("Research / Thesis / Project / Patent", "RESEARCH / THESIS / PROJECT / PATENT"),
    ("Mandatory Non-Credit", "MANDATORY NON-CREDIT"),
]
# the PG Course Matrix's order: Generic Core first … Mandatory Non-Credit last
PG_ORDER = {c: n for n, c in enumerate(("Generic Core", "Specialisation Core",
                                        "Specialisation Elective", "Open Elective",
                                        "Research / Thesis / Project / Patent", "Mandatory Non-Credit"))}

# Classification of Credits columns, as the template heads them
DIST_GROUPS = [
    ("Major (Core)", "Major"),
    ("Minor Stream", "Minor"),
    ("Multidisciplinary", "Multi-Disciplinary / OE"),
    ("Ability Enhancement Courses (AEC)", "Ability Enhancement / AEC"),
    ("Skill Enhancement Courses (SEC)", "Skill Enhancement / SEC"),
    ("Value Added Courses (VAC)", "Common Value Added / VAC"),
    ("Summer Internship", "Summer Internship / INTERNSHIP"),
    ("Research Project / Dissertation", "Research Project / Dissertation / PROJECT"),
]
NC_COURSE = "Mandatory Non-Credit Course"
NC_AUDIT = "Mandatory Non-Credit Audit Course"


# ---------------------------------------------------------------------------
# small Word helpers
# ---------------------------------------------------------------------------

def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(f) if f == int(f) else f


def _fmt(v):
    v = _num(v)
    return "" if v is None else str(v)


def _shade(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def _borders(table, size=6):
    tbl_pr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        b = OxmlElement(f"w:{edge}")
        b.set(qn("w:val"), "single")
        b.set(qn("w:sz"), str(size))
        b.set(qn("w:space"), "0")
        b.set(qn("w:color"), "000000")
        borders.append(b)
    tbl_pr.append(borders)


def _widths(table, widths):
    """Fixed column widths (EMU), on the grid as well as each cell — Word
    reads the cells, LibreOffice the grid."""
    table.autofit = False
    widths = [Emu(int(w)) for w in widths]
    grid = table._tbl.tblGrid
    for i, col in enumerate(grid.findall(qn("w:gridCol"))):
        if i < len(widths):
            col.set(qn("w:w"), str(int(widths[i].twips)))
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    table._tbl.tblPr.append(layout)
    for row in table.rows:
        seen = set()
        for i, cell in enumerate(row.cells):
            if id(cell._tc) in seen or i >= len(widths):
                continue
            seen.add(id(cell._tc))
            span = int(cell._tc.grid_span or 1)
            cell.width = Emu(sum(int(w) for w in widths[i:i + span]))


def _write(cell, text, bold=False, size=9, align=None, color=None, italic=False):
    """Replace a cell's text with one or more lines."""
    cell.text = ""
    lines = str(text if text is not None else "").split("\n")
    p = cell.paragraphs[0]
    for n, line in enumerate(lines):
        if n:
            p = cell.add_paragraph()
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.space_before = Pt(1)
        if align is not None:
            p.alignment = align
        run = p.add_run(line)
        run.bold = bold
        run.italic = italic
        run.font.size = Pt(size)
        if color:
            run.font.color.rgb = RGBColor.from_string(color)
    return cell


def _labelled(cell, label, value, size=10, align=None):
    """ "Label: value" with the label in bold, as the syllabus sheet prints it."""
    p = cell.paragraphs[0] if not cell.paragraphs[0].text else cell.add_paragraph()
    p.paragraph_format.space_after = Pt(1)
    if align is not None:
        p.alignment = align
    r = p.add_run(label)
    r.bold = True
    r.font.size = Pt(size)
    if value not in (None, ""):
        r2 = p.add_run(" " + str(value))
        r2.font.size = Pt(size)
    return p


def _band(table, text, fill, color="000000", bold=True, size=9):
    row = table.add_row()
    cell = row.cells[0].merge(row.cells[-1])
    _write(cell, text, bold=bold, size=size, align=WD_ALIGN_PARAGRAPH.CENTER, color=color)
    if fill:
        _shade(cell, fill)
    return row


def _para(doc, text, bold=False, size=11, align=WD_ALIGN_PARAGRAPH.CENTER, color=None, after=0):
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_after = Pt(after)
    run = p.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    return p


def _page_break(doc):
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def _lines(text):
    """A textarea's entries, one per line, without any numbering typed in."""
    out = []
    for line in str(text or "").splitlines():
        line = re.sub(r"^\s*(?:[a-zA-Z]\)|\(?[0-9ivx]+[.)]|[-•*])\s+", "", line).strip()
        if line:
            out.append(line)
    return out


# ---------------------------------------------------------------------------
# the letterhead
# ---------------------------------------------------------------------------

def _letterhead(header_line, portrait=False):
    doc = Document(str(BASE))
    sec = doc.sections[0]
    if portrait:
        # the template is landscape; turn it and pull the logo and the red
        # rule in by the width the page loses
        w, h = sec.page_width, sec.page_height
        shrink = int(w) - int(h)
        sec.orientation = WD_ORIENT.PORTRAIT
        sec.page_width, sec.page_height = h, w
        sec.left_margin = sec.right_margin = Emu(720000)
        for el in sec.header._element.iter():
            tag = el.tag.rsplit("}", 1)[-1]
            if tag == "posOffset" and el.text and int(el.text) > 5_000_000:
                el.text = str(int(el.text) - shrink)
            elif tag in ("extent", "ext") and int(el.get("cx", 0)) > 5_000_000:
                el.set("cx", str(int(el.get("cx")) - shrink))
    # the programme's own line where the template names BCom
    for p in sec.header.paragraphs:
        if p.text.strip():
            # runs with no text hold the logo and the rule: leave them be
            texts = [r for r in p.runs if r.text]
            texts[0].text = header_line
            for r in texts[1:]:
                r.text = ""
            break
    if portrait:
        # the footer pads "Prepared and Approved…" out to the page number for
        # the landscape width; on a portrait page that pushes it to a new line
        for p in sec.footer.paragraphs:
            for r in p.runs:
                if r.text.strip().startswith("Prepared"):
                    r.text = r.text.rstrip() + " " * max(1, len(r.text) - len(r.text.rstrip()) - 115)
    for st in doc.styles:
        if st.name == "Normal":
            st.font.size = Pt(10)
    return doc


def _title(text):
    """Word keeps a document title to 255 characters."""
    text = str(text)
    return text if len(text) <= 255 else text[:254] + "…"


# the department's HoD / Dean sign-off, printed at the end of the documents
# made while it is set (curriculum, syllabus, course revision)
_SIGNOFF = contextvars.ContextVar("bos_signoff", default=None)


def with_signoff(fn):
    @functools.wraps(fn)
    def run(db, dept_code, year, *a, **kw):
        token = _SIGNOFF.set((db, dept_code, year))
        try:
            return fn(db, dept_code, year, *a, **kw)
        finally:
            _SIGNOFF.reset(token)
    return run


def _signoff_block(doc):
    ctx = _SIGNOFF.get()
    if not ctx:
        return
    db, dept_code, year = ctx
    from .workflow import approval_lines
    sub = db.submissions.find_one({"dept_code": dept_code, "academic_year": year}) or {}
    lines = approval_lines(sub)
    doc.add_paragraph()
    p = doc.add_paragraph()
    r = p.add_run("Approval")
    r.bold, r.font.size = True, Pt(10.5)
    for label, name, at in lines:
        q = doc.add_paragraph()
        q.paragraph_format.space_after = Pt(1)
        a = q.add_run(f"{label}: ")
        a.bold, a.font.size = True, Pt(10)
        b = q.add_run(f"{name} — approved {at}")
        b.font.size = Pt(10)
    if not lines:
        q = doc.add_paragraph()
        b = q.add_run("Not yet approved by the Head of the Department and the Dean.")
        b.italic, b.font.size = True, Pt(10)


def _save(doc):
    _signoff_block(doc)
    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# a programme's stored record
# ---------------------------------------------------------------------------

def programme_record(db, dept_code, year, programme_code):
    """(dept, programme, curriculum data, syllabus courses) or None."""
    dept = db.departments.find_one({"dept_code": dept_code})
    if not dept:
        return None
    from .workflow import use_department
    use_department(dept)
    sub = db.submissions.find_one({"dept_code": dept_code, "academic_year": year}) or {}
    prog = next((p for p in programmes_of(sub, dept)
                 if p["programme_code"].upper() == str(programme_code).upper()), None)
    if not prog:
        return None
    stored = (sub.get("programmes") or {}).get(prog["programme_code"]) or {}
    cur = (stored.get("prog_curriculum") or {}).get("data") or {}
    syl = ((stored.get("prog_syllabus") or {}).get("data") or {}).get("courses") or []
    return dept, prog, cur, [c for c in syl if isinstance(c, dict)]


def _title_line(prog, cur):
    details = cur.get("details") or {}
    name = details.get("programme_name") or prog.get("programme_name") or prog["programme_code"]
    return name, (details.get("specialisation") or prog.get("specialisation") or ""), \
        (details.get("batch") or prog.get("batch") or "")


def _minor_line(cur):
    """The programme's minors, as one line: "Analytics / Digital Marketing"."""
    v = (cur.get("details") or {}).get("minor_streams")
    names = [str(x).strip() for x in v if str(x or "").strip()] if isinstance(v, list) else []
    return " / ".join(names)


def _version_line(name, batch):
    return f"{name} {batch}_v1_{now_ist().strftime('%d/%m/%Y')}".replace("  ", " ")


# ---------------------------------------------------------------------------
# Curriculum
# ---------------------------------------------------------------------------

def _blocks(rows):
    """The template's three runs of semesters: the common ones, then the
    Honours and the Honours with Research semesters (7 and 8)."""
    track = lambda r: r.get("track") or "All semesters"    
    special = {_num(r.get("semester")) for r in rows if track(r) != "All semesters"}
    base = [r for r in rows if _num(r.get("semester")) not in special]
    blocks = [(None, base)]
    for t in ("Honours", "Honours with Research"):
        rs = [r for r in rows if _num(r.get("semester")) in special
              and track(r) in (t, "All semesters")]
        if any(track(r) == t for r in rs):
            blocks.append((t, rs))
    return base, blocks


def _sems(rows):
    return sorted({_num(r.get("semester")) for r in rows if _num(r.get("semester")) is not None})


# a No UGC department's Classification of Credits: its own categories, a
# column for each one the programme uses (the language course in AEC)
def _flow_dist_groups():
    from .schema import FLOW_CATEGORIES, FLOW_SHORT, AEC_LANGUAGE
    return [(c, FLOW_SHORT[c]) for c in FLOW_CATEGORIES if c != AEC_LANGUAGE]


def _law_groups(rows):
    """Law's earlier batches: a column for Optional and Honours, when used."""
    from .schema import LAW_CHOICE
    return [(c, c) for c in LAW_CHOICE if any(r.get("nep_category") == c for r in rows)]


def _used_groups(rows, flow=False):
    if not flow:
        return DIST_GROUPS + _law_groups(rows)
    groups = _flow_dist_groups()
    used = [g for g in groups if any(_in_group(r, g[0], True) for r in rows)]
    return used or groups[:1]


def _in_group(r, cat, flow=False):
    c = r.get("nep_category")
    return c == cat or (not flow and cat == "Major (Core)" and c == "Discipline Specific Elective (DSE)") or \
        (cat == "Ability Enhancement Courses (AEC)" and c == "Ability Enhancement Courses (AEC) - Language") or \
        (cat == "Skill Enhancement Courses (SEC)" and c == "SEC (TD/PCL)")


def _credits(rows):
    return sum(_num(r.get("credits")) or 0 for r in rows)


def _profile_table(doc, cur, width, degree_level=None, programme_name=None, law=False):
    from .schema import PG_REGULATIONS, for_level, is_pg
    prof = cur.get("profile") or {}
    details = cur.get("details") or {}
    t = doc.add_table(rows=0, cols=3)
    _borders(t)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    fields = next(s for s in for_level(STAGE_BY_KEY["prog_curriculum"], degree_level)["sections"]
                  if s["key"] == "profile")["fields"]
    defaults = {**DEFAULT_REGULATIONS, **(PG_REGULATIONS if is_pg(degree_level) else {})}
    from .schema import pso_na
    fields = [f for f in fields if f["name"] != "pso_na"]          # said under 1.B instead
    for n, f in enumerate(fields, start=1):
        # numbered as the form numbers it: 1, 1.A, 1.B, 2 …
        no = re.match(r"^(\d+(?:\.[A-Z])?)\.?\s", f["label"])
        label = re.sub(r"^\d+(?:\.[A-Z])?\.?\s*", "", f["label"])
        row = t.add_row().cells
        _write(row[0], no.group(1) if no else str(n), align=WD_ALIGN_PARAGRAPH.CENTER, size=9.5)
        _write(row[1], label, size=9.5)
        value = prof.get(f["name"])
        if f["name"] == "reservation_policy":
            cell = row[2]
            cell.text = ""
            for part in f.get("fixed_table") or []:
                _labelled(cell, part["head"] + ":", "  ".join(part["items"]), size=9)
                p = cell.add_paragraph(part.get("note") or "")
                p.runs[0].font.size = Pt(8.5) if p.runs else None
            continue
        if f["name"] == "duration_months":
            m = _num(value)
            value = f"{_fmt(m / 12)} {'year' if m == 12 else 'years'} / {_fmt(m)} months" if m else ""
        if f["name"] == "course_specialisation" and not value:
            minors = [str(x).strip() for x in (details.get("minor_streams") or []) if str(x or "").strip()] \
                if isinstance(details.get("minor_streams"), list) else []
            word = "Specialisations" if law else "Specialisation Elective streams" if is_pg(degree_level) else "Minors"
            value = " — ".join(x for x in (details.get("programme_name"), details.get("specialisation"),
                                          (f"{word}: " + " / ".join(minors)) if minors else "") if x)
        if value in (None, "") and f["name"] in defaults:
            value = defaults[f["name"]]
            if f["name"] == "award":
                from .schema import award_wording
                value = award_wording(value, details.get("programme_name") or programme_name,
                                      details.get("specialisation"))
        if f["name"] == "objective":
            items = _lines(value)
            value = "\n".join(f"{i}. {x}" for i, x in enumerate(items, start=1))
        if f.get("type") == "outcome_list":
            # PO1: … one per line
            from .schema import outcome_texts
            value = "\n".join(f"{f.get('prefix', '')}{i}: {x}" for i, x in enumerate(outcome_texts(value), start=1))
            if f.get("unless") == "pso_na" and pso_na(prof):
                value = "Not applicable to this programme."
        _write(row[2], _fmt(value) if isinstance(value, (int, float)) else (value or ""), size=9.5)
    _widths(t, [width * 0.06, width * 0.17, width * 0.77])


def _classification_table(doc, rows, width, title="Classification of Credits and Number of Non-Credit Courses",
                          flow=False):
    base, blocks = _blocks(rows)
    groups = _used_groups(rows, flow)
    heads = (["Semester"] + [g[1] for g in groups] +
             ["Total Credits", "No. of Mandatory Non-Credit Course/s",
              "No. of Mandatory Non-Credit Audit Course/s"])
    t = doc.add_table(rows=0, cols=len(heads))
    _borders(t)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    _band(t, title, GREEN, size=10)
    hr = t.add_row().cells
    for i, h in enumerate(heads):
        _write(hr[i], h, bold=True, size=8.5, align=WD_ALIGN_PARAGRAPH.CENTER,
               color="FF0000" if "Audit" in h else None)
        _shade(hr[i], GREEN)

    nc = lambda rs: len([r for r in rs if r.get("nep_category") == NC_COURSE or      
                         (_num(r.get("credits")) == 0 and r.get("nep_category") != NC_AUDIT)]) or ""
    audit = lambda rs: len([r for r in rs if r.get("nep_category") == NC_AUDIT]) or ""

    def line(label, rs, bold=False):
        cells = t.add_row().cells
        vals = ([label] + [_fmt(_credits([r for r in rs if _in_group(r, g[0], flow)])) for g in groups]
                + [_fmt(_credits(rs)), str(nc(rs)), str(audit(rs))])
        for i, v in enumerate(vals):
            _write(cells[i], v, bold=bold, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)

    for n, (title, rs) in enumerate(blocks):
        if title:
            _band(t, title, BLUE)
        for s in _sems(rs):
            line(str(s), [r for r in rs if _num(r.get("semester")) == s])
        line("TOTAL", rs if n == 0 else base + rs, bold=True)
    w = width / len(heads)
    _widths(t, [w] * len(heads))


def _structure_table(doc, rows, width, flow=False):
    t = doc.add_table(rows=0, cols=7)
    _borders(t)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    _band(t, "Programme Structure", GREEN)
    heads = ["Course Code", "Course Title", "Category" if flow else "Major / Minor", "Credits",
             "Continuous Assessment Marks", "End Semester Examination Marks", "Total Marks"]
    hr = t.add_row().cells
    for i, h in enumerate(heads):
        _write(hr[i], h, bold=True, size=8.5, align=WD_ALIGN_PARAGRAPH.CENTER)
        _shade(hr[i], GREEN)

    order = {c: n for n, (c, _) in enumerate(GROUP_HEADS)}
    heads_by = dict(GROUP_HEADS)
    track = lambda r: r.get("track") or "All semesters"    
    for s in _sems(rows):
        in_sem = [r for r in rows if _num(r.get("semester")) == s]
        tracks = ["All semesters"] + [x for x in ("Honours", "Honours with Research")
                                      if any(track(r) == x for r in in_sem)]
        for tr in tracks:
            rs = [r for r in in_sem if track(r) == tr]
            if not rs:
                continue
            title = f"SEMESTER {s}" + ("" if tr == "All semesters" else f" — {tr.upper()}")
            _band(t, title, NAVY, color="FFFFFF")
            groups = sorted({r.get("nep_category") or "" for r in rs}, key=lambda c: order.get(c, 99))
            for g in groups:
                _band(t, heads_by.get(g, (g or "OTHER COURSES").upper()), PALE)
                for r in [x for x in rs if (x.get("nep_category") or "") == g]:
                    mm = (FLOW_SHORT.get(g, "") if flow else
                          "Major" if _in_group(r, "Major (Core)") else
                          "Minor" if g == "Minor Stream" else "")
                    total = lambda x: _fmt(x.get("total_marks") or ((_num(x.get("cia")) or 0)
                                                                    + (_num(x.get("ese")) or 0)) or "")
                    kids = r.get("kids") or []       # a School of Sciences pop-up row: its courses under it
                    lines = [[r.get("course_code") or "", (r.get("course_title") or "") + (" (any one)" if len(kids) > 1 else ""),
                              mm, _fmt(r.get("credits")), _fmt(r.get("cia")), _fmt(r.get("ese")), total(r)]]
                    lines += [[k.get("course_code") or "", "– " + (k.get("course_title") or ""), "", "", "", "", ""] for k in kids]
                    for vals in lines:
                        cells = t.add_row().cells
                        for i, v in enumerate(vals):
                            _write(cells[i], v, size=9,
                                   align=None if i in (0, 1) else WD_ALIGN_PARAGRAPH.CENTER)
            tot = t.add_row().cells
            _write(tot[0], "Total", bold=True, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write(tot[3], _fmt(_credits(rs)), bold=True, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write(tot[6], _fmt(sum(_num(r.get("total_marks")) or 0 for r in rs)), bold=True,
                   size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
    _widths(t, [width * x for x in (0.12, 0.40, 0.08, 0.07, 0.11, 0.11, 0.11)])


def _summary_table(doc, rows, width, title="SUMMARY"):
    """Credits by assessment. title=None: no band over it (the PG Course
    Matrix puts "SUMMARY" above the table instead)."""
    base, blocks = _blocks(rows)
    t = doc.add_table(rows=0, cols=5)
    _borders(t)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    if title:
        _band(t, title, GREEN, size=10)
    heads = ["Semester", "100% Continuous Assessment Credits",
             "Term End (University) Examination Credits", "Total Credits", "Total Marks"]
    hr = t.add_row().cells
    for i, h in enumerate(heads):
        _write(hr[i], h, bold=True, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
    ca_only = lambda r: _num(r.get("ese")) == 0 and _num(r.get("cia")) is not None

    def line(label, rs, bold=False):
        cells = t.add_row().cells
        ca = _credits([r for r in rs if ca_only(r)])
        vals = [label, _fmt(ca) if ca else "-", _fmt(_credits([r for r in rs if not ca_only(r)])),
                _fmt(_credits(rs)), _fmt(sum(_num(r.get("total_marks")) or 0 for r in rs))]
        for i, v in enumerate(vals):
            _write(cells[i], v, bold=bold, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)

    for n, (title, rs) in enumerate(blocks):
        if title:
            _band(t, title, "FFFFFF")
        for s in _sems(rs):
            line(str(s), [r for r in rs if _num(r.get("semester")) == s])
        line("Total Credits", rs if n == 0 else base + rs, bold=True)
    _widths(t, [width * 0.13, width * 0.17, width * 0.18, width * 0.11, width * 0.11])


def _minors_table(doc, minors, width, order=(), word="Minor", plain=False):
    """Annexure I as the Course Matrix lays it out: a semester a row, and for
    each minor (Analytics, Digital Marketing …) its Course Code and Course
    Title side by side; two courses of one minor in a semester take two rows.
    Shaded green; a PG programme's (plain) has no fill, as its template."""
    fill = None if plain else GREEN

    def paint(cell):
        if fill:
            _shade(cell, fill)

    names = [str(x).strip() for x in order if str(x or "").strip()]
    for m in minors:
        n = str(m.get("minor_title") or "").strip() or word
        if n not in names:
            names.append(n)
    k = len(names)
    # slots from the programme structure (Minor 1, Minor 2 …): a column of their own
    sl = 1 if any(str(m.get("slot") or "").strip() for m in minors) else 0
    t = doc.add_table(rows=0, cols=1 + sl + 2 * k)
    _borders(t)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    _band(t, f"Annexure – I – {word}", fill, size=10)
    top = t.add_row().cells
    for j in range(1 + sl):
        paint(top[j])
    for i, n in enumerate(names):
        cell = top[1 + sl + 2 * i].merge(top[2 + sl + 2 * i])
        _write(cell, n.upper(), bold=True, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
        paint(cell)
    hr = t.add_row().cells
    _write(hr[0], "Semester", bold=True, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
    paint(hr[0])
    if sl:
        _write(hr[1], "Slot", bold=True, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
        paint(hr[1])
    for i in range(k):
        for j, h in enumerate(("Course Code", "COURSE TITLE")):
            _write(hr[1 + sl + 2 * i + j], h, bold=True, size=8.5, align=WD_ALIGN_PARAGRAPH.CENTER)
            paint(hr[1 + sl + 2 * i + j])
    by = {n: [m for m in minors if (str(m.get("minor_title") or "").strip() or word) == n] for n in names}
    for s in _sems(minors):
        in_sem = [m for m in minors if _num(m.get("semester")) == s]
        groups = []
        for m in in_sem:
            g = str(m.get("slot") or "").strip() if sl else ""
            if g not in groups:
                groups.append(g)
        for g in groups:
            cols = [[m for m in by[n] if _num(m.get("semester")) == s
                     and (not sl or str(m.get("slot") or "").strip() == g)] for n in names]
            for line in range(max(len(c) for c in cols) or 1):
                cells = t.add_row().cells
                _write(cells[0], _fmt(s), size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
                if sl:
                    _write(cells[1], g, size=8.5, align=WD_ALIGN_PARAGRAPH.CENTER)
                for i, c in enumerate(cols):
                    if line < len(c):
                        _write(cells[1 + sl + 2 * i], c[line].get("course_code") or "", size=8.5)
                        _write(cells[2 + sl + 2 * i], c[line].get("course_title") or "", size=8.5)
    each = (width * (0.92 - 0.1 * sl)) / max(k, 1)
    _widths(t, [width * 0.08] + [width * 0.1] * sl + [each * 0.36, each * 0.64] * k)


KIND_ORDER = {"Track core": 0, "Track elective": 1}


def _dse_basket_table(doc, rows, width, order=(), annexure="I", title="DSE Tracks — Tracks and Sub-tracks"):
    """The track annexure as the Course Matrix lays it out: a table for each
    track (Professional, Entrepreneurship, Research), a column for each of its
    sub-tracks, and a row for each slot (Track Specialisation 1 …) or semester."""
    def txt(x):
        return str(x or "").strip()
    tracks = [txt(x) for x in (list(order) if isinstance(order, dict) else order) if txt(x)]
    for r in rows:
        n = txt(r.get("elective_track")) or "Track"
        if n not in tracks:
            tracks.append(n)
    sl = any(txt(r.get("slot")) for r in rows)

    def slot_no(r):
        m = re.search(r"(\d+)\s*$", txt(r.get("slot")))
        return int(m.group(1)) if m else 10 ** 6
    first = True
    for n in tracks:
        mine = [r for r in rows if (txt(r.get("elective_track")) or "Track") == n]
        if not mine:
            continue
        subs = [txt(x) for x in ((order.get(n) if isinstance(order, dict) else None) or []) if txt(x)]
        for r in mine:
            if txt(r.get("elective_subtrack")) not in subs:
                subs.append(txt(r.get("elective_subtrack")))
        keys = []
        for r in sorted(mine, key=lambda r: (slot_no(r), _num(r.get("semester")) or 0)):
            k = (txt(r.get("slot")) if sl else "", _num(r.get("semester")))
            if k not in keys:
                keys.append(k)
        lead = 1 + sl
        t = doc.add_table(rows=0, cols=lead + len(subs))
        _borders(t)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        if first:
            _band(t, f"Annexure – {annexure} – {title}", GREEN, size=10)
            first = False
        _band(t, f"{n.upper()} TRACK", NAVY, color="FFFFFF", size=10)
        hr = t.add_row().cells
        for i, h in enumerate((["Slot"] if sl else []) + ["Sem"] + [x.upper() for x in subs]):
            _write(hr[i], h, bold=True, size=8.5, align=WD_ALIGN_PARAGRAPH.CENTER)
            _shade(hr[i], GREEN)
        for slot, sem in keys:
            c = t.add_row().cells
            if sl:
                _write(c[0], slot, size=8.5, align=WD_ALIGN_PARAGRAPH.CENTER)
            _write(c[sl], _fmt(sem), bold=True, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
            for i, sub in enumerate(subs):
                here = [r for r in mine if txt(r.get("elective_subtrack")) == sub and _num(r.get("semester")) == sem
                        and (not sl or txt(r.get("slot")) == slot)]
                _write(c[lead + i], "\n".join(
                    txt(r.get("course_title")) + (f" ({txt(r.get('course_code'))})" if txt(r.get("course_code")) else "")
                    for r in here), size=8.5)
        each = (width * (1 - 0.07 - 0.13 * sl)) / max(len(subs), 1)
        _widths(t, [width * 0.13] * sl + [width * 0.07] + [each] * len(subs))
        doc.add_paragraph()


def _pg_semester_tables(doc, rows, width):
    """One table a semester: Course Code, Course Title, Category, Credits and
    the marks, then a SEMESTER I row — as the PG Course Matrix lays them out
    (plain, with bold heads)."""
    from .schema import PG_CATEGORY_LABELS
    roman = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]
    for s in _sems(rows):
        rs = sorted([r for r in rows if _num(r.get("semester")) == s],
                    key=lambda r: (PG_ORDER.get(r.get("nep_category"), 99), str(r.get("course_code") or "")))
        t = doc.add_table(rows=0, cols=7)
        _borders(t)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        head = t.add_row()
        # the head row repeats if the semester runs onto the next page
        head._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        hr = head.cells
        for i, h in enumerate(("Course Code", "Course Title", "Category", "Credits",
                               "Continuous Assessment Marks", "Term End Examination Marks", "Total Marks")):
            _write(hr[i], h, bold=True, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
        _band(t, f"SEMESTER {roman[int(s) - 1] if 0 < int(s) <= 10 else s}", "FFFFFF")
        for r in rs:
            cells = t.add_row().cells
            cat = r.get("nep_category") or ""
            vals = [r.get("course_code") or "", r.get("course_title") or "", PG_CATEGORY_LABELS.get(cat, cat),
                    _fmt(r.get("credits")), _fmt(r.get("cia")), _fmt(r.get("ese")),
                    _fmt(r.get("total_marks") or ((_num(r.get("cia")) or 0) + (_num(r.get("ese")) or 0)) or "")]
            for i, v in enumerate(vals):
                _write(cells[i], v, size=9, align=None if i in (0, 1, 2) else WD_ALIGN_PARAGRAPH.CENTER)
            for k in r.get("kids") or []:            # Law's Optional and Honours rows: their courses
                cells = t.add_row().cells
                _write(cells[0], k.get("course_code") or "", size=9)
                _write(cells[1], "– " + (k.get("course_title") or ""), size=9)
        tot = t.add_row().cells
        _write(tot[0], "Total", bold=True, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
        _write(tot[3], _fmt(_credits(rs)), bold=True, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
        _write(tot[6], _fmt(sum(_num(r.get("total_marks")) or 0 for r in rs)), bold=True,
               size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
        _widths(t, [width * x for x in (0.12, 0.34, 0.18, 0.07, 0.10, 0.10, 0.09)])
        doc.add_paragraph()


def _pg_category_table(doc, rows, width):
    """The PG Course Matrix's credits by category: a semester a row, the five
    credit categories, Mandatory Non-Credit (the number of such courses: they
    carry no credits) and TOTAL CREDITS, then a TOTAL row."""
    from .schema import PG_CATEGORIES, PG_CATEGORY_LABELS, PG_NON_CREDIT
    cats = [c for c in PG_CATEGORIES if c != PG_NON_CREDIT] + [c for c, _ in _law_groups(rows)]
    heads = ["Semester"] + [PG_CATEGORY_LABELS.get(c, c) for c in cats] + ["Mandatory Non-Credit", "TOTAL CREDITS"]
    t = doc.add_table(rows=0, cols=len(heads))
    _borders(t)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hr = t.add_row().cells
    for i, h in enumerate(heads):
        _write(hr[i], h, bold=True, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
    nc = lambda rs: len([r for r in rs if r.get("nep_category") == PG_NON_CREDIT
                         or _num(r.get("credits")) == 0])

    def line(label, rs, bold=False):
        cells = t.add_row().cells
        vals = ([label] + [_fmt(_credits([r for r in rs if r.get("nep_category") == c])) for c in cats]
                + [str(nc(rs) or ""), _fmt(_credits(rs))])
        for i, v in enumerate(vals):
            _write(cells[i], v, bold=bold, size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER)

    for s in _sems(rows):
        line(str(s), [r for r in rows if _num(r.get("semester")) == s])
    line("TOTAL", rows, bold=True)
    w = width / len(heads)
    _widths(t, [w] * len(heads))


def _law_grid(doc, heads, title=None):
    """A Law table's first rows: its title band and its heads, which repeat on each page."""
    t = doc.add_table(rows=0, cols=len(heads))
    _borders(t)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    if title:
        _band(t, title, GREEN, size=10)
    hr = t.add_row()
    if not title:
        hr._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for i, h in enumerate(heads):
        _write(hr.cells[i], h, bold=True, size=8.5, align=WD_ALIGN_PARAGRAPH.CENTER)
        _shade(hr.cells[i], GREEN)
    return t


def _law_line(t, vals, left=(), bold=False, size=8.5, fill=None):
    row = t.add_row()
    # a course is not cut between two pages
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    for i, v in enumerate(vals):
        _write(row.cells[i], v if isinstance(v, str) else "–" if v is None else str(v), bold=bold, size=size,
               align=None if i in left else WD_ALIGN_PARAGRAPH.CENTER)
        if fill:
            _shade(row.cells[i], fill)


def _law_summary(doc, c, width):
    """An LL.B.'s credits as its Course Matrix's Credit Summary: the courses
    and the credits of each category, semester by semester."""
    names = c["heads"] + ["Total"]
    t = _law_grid(doc, ["Semester"] + [x for n in names for x in (n, "")], "Credits by category")
    top = t.rows[-1].cells
    under = t.add_row().cells
    for i in range(len(names)):
        top[1 + 2 * i].merge(top[2 + 2 * i])
        for j, h in ((1 + 2 * i, "Courses"), (2 + 2 * i, "Credits")):
            _write(under[j], h, bold=True, size=7, align=WD_ALIGN_PARAGRAPH.CENTER)
            _shade(under[j], GREEN)
    top[0].merge(under[0])
    pairs = lambda x: [v for n, cr in zip([*x["counts"], x["courses"]], [*x["values"], x["credits"]])
                       for v in ((n, cr) if n else ("–", "–"))]
    for x in c["rows"]:
        _law_line(t, [x["sem"], *pairs(x)], size=9)
    _law_line(t, ["TOTAL", *pairs(c["total"])], bold=True, size=9)
    each = 0.9 / (2 * len(names))
    _widths(t, [width * 0.1] + [width * each] * (2 * len(names)))


def _law_structure_ug(doc, m, width):
    """An LL.B.'s structure with the columns of the B.A. LL.B. Course Matrix;
    an Optional or Honours row's courses under it, each with its stream."""
    t = _law_grid(doc, ["Course Code", "Course Title", "Category", "Course Type", "CA", "ESE", "L", "T", "P", "E", "Credits"])
    for s in m["semesters"]:
        _band(t, f"SEMESTER {s['roman']}", NAVY, color="FFFFFF")
        for c in t.rows[-1].cells:                         # never alone at the foot of a page
            for par in c.paragraphs:
                par.paragraph_format.keep_with_next = True
        for x in s["lines"]:
            note = f" — {x['note']}" if x["note"] else ""
            _law_line(t, [x["code"], x["title"] + (note if x["dse"] else ""), x["label"], x["type"],
                          x["ca"], x["ese"], x["l"], x["t"], x["p"], x["e"], x["credits"]],
                      left=(0, 1, 2, 3), bold=x["dse"], fill=PALE if x["dse"] else None)
            for k in x["kids"]:
                _law_line(t, [k["code"], k["title"], k["spec"]] + [""] * 8, left=(0, 1, 2))
        _law_line(t, ["Total", "", "", "", "", "", "", "", "", "", s["credits"]], bold=True)
    _widths(t, [width * x for x in (0.13, 0.36, 0.13, 0.1, 0.04, 0.04, 0.03, 0.03, 0.03, 0.03, 0.08)])


def _law_credits(doc, cur, width, pg):
    """Law: credits by category, and each specialisation's credits."""
    from .law import matrix
    m = matrix(cur, pg)
    c = m["by_category"]
    if m["ug"]:
        _law_summary(doc, c, width)
        if not m["specs"]:
            return
        doc.add_paragraph()
    heads = ["Semester"] + c["heads"] + ["No Credit courses", "Total Credits"]
    t = _law_grid(doc, heads, "Credits by category")
    for x in c["rows"]:
        _law_line(t, [x["sem"], *[v or "–" for v in x["values"]], x["no_credit"] or "–", x["credits"]], size=9)
    _law_line(t, ["TOTAL", *c["total"]["values"], c["total"]["no_credit"] or "–", c["total"]["credits"]], bold=True, size=9)
    _widths(t, [width / len(heads)] * len(heads))
    if m["specs"]:
        doc.add_paragraph()
        t = _law_grid(doc, ["", "Specialisation", "Credits"], "Credits by specialisation")
        for s in m["specs"]:
            _law_line(t, [s["short"], s["name"], s["credits"]], left=(1,), size=9)
        _widths(t, [width * x for x in (0.1, 0.65, 0.25)])


def _law_structure(doc, cur, width, pg):
    """Law's structure, as its Course Matrix: credits and marks a course, and a
    DSE's course for each specialisation under it; its credits count once."""
    from .law import matrix
    heads = ["Category", "Course Code", "Course Title", "For", "L", "T", "P", "E", "Credits",
             "CA", "ESE", "Total"]
    m = matrix(cur, pg)
    if m["ug"]:
        return _law_structure_ug(doc, m, width)
    t = _law_grid(doc, heads)
    for s in m["semesters"]:
        _band(t, f"SEMESTER {s['roman']}", NAVY, color="FFFFFF")
        for c in t.rows[-1].cells:                         # never alone at the foot of a page
            for par in c.paragraphs:
                par.paragraph_format.keep_with_next = True
        for x in s["lines"]:
            note = f" — {x['note']}" if x["note"] else ""
            _law_line(t, [x["label"], x["code"], x["title"] + (note if x["dse"] else ""), "" if x["dse"] else "Common",
                          x["l"], x["t"], x["p"], x["e"], x["credits"], x["ca"], x["ese"], x["total"]],
                      left=(0, 1, 2), bold=x["dse"], fill=PALE if x["dse"] else None)
            for k in x["kids"]:
                _law_line(t, ["", k["code"], k["title"], k["short"]] + [""] * 8, left=(1, 2))
        _law_line(t, ["Total", "", "", "", "", "", "", "", s["credits"], "", "", s["total"]], bold=True)
    _widths(t, [width * x for x in (0.11, 0.10, 0.38, 0.08, 0.035, 0.035, 0.035, 0.035, 0.06, 0.04, 0.04, 0.05)])
    if m["specs"]:
        _para(doc, " · ".join(f"{s['short']}: {s['name']}" for s in m["specs"]), size=8.5, align=WD_ALIGN_PARAGRAPH.LEFT)


def _law_po(doc, cur, width, pg):
    """Law: how strongly each course meets each programme outcome, and the count."""
    from .law import matrix
    m = matrix(cur, pg)
    po = m["po"]
    if not po:
        return
    _page_break(doc)
    _para(doc, "PO Mapping of the Courses", bold=True, size=13, color=NAVY, after=4)
    _para(doc, "H: High · M: Medium · L: Low · –: No mapping", size=9, after=4)
    names = [k for k, _ in po["cols"]]
    t = _law_grid(doc, ["Course Code", "Course Title", "For"] + names)
    for x in po["rows"]:
        _law_line(t, [x["code"], x["title"], x["short"], *[v if v in ("H", "M", "L") else "–" for v in x["levels"]]], left=(0, 1))
    for name, ns in po["counts"]:
        _law_line(t, ["", name, "", *ns], left=(1,), bold=True, fill=PALE)
    each = 0.45 / len(names)
    _widths(t, [width * 0.10, width * 0.37, width * 0.08] + [width * each] * len(names))


@with_signoff
def curriculum_docx(db, dept_code, year, programme_code):
    rec = programme_record(db, dept_code, year, programme_code)
    if not rec:
        return None
    _dept, prog, cur, _ = rec
    from .schema import category_groups, flow_rows, is_flow, is_pg
    deg = (cur.get("details") or {}).get("degree_level") or prog.get("degree_level")
    flow = is_flow(_dept) and not is_pg(deg)
    law = bool(prog.get("law"))
    cur = category_groups(cur, deg, flow=flow, law=law, sos=bool(prog.get("sos")))
    tracks = ""
    if prog.get("sos"):
        from .sos import tracks_text, with_courses
        tracks, cur = tracks_text(cur), with_courses(cur)
    if flow:
        cur = flow_rows(cur)
    if law:
        from .law import rows_ready
        cur = rows_ready(cur)
    if is_pg(deg):
        return _pg_curriculum_docx(prog, cur, deg)
    name, spec, batch = _title_line(prog, cur)
    doc = _letterhead(_version_line(name, batch))
    sec = doc.sections[0]
    width = int(sec.page_width - sec.left_margin - sec.right_margin)

    _para(doc, "JAIN (Deemed-to-be University), Bangalore", bold=True, size=15)
    _para(doc, name, bold=True, size=14)
    if spec:
        _para(doc, spec, size=14)
    if tracks:
        _para(doc, "Tracks — " + tracks, size=12)
    elif _minor_line(cur):
        # the minors on offer, under the title: Analytics / Digital Marketing / …
        _para(doc, _minor_line(cur), size=12)
    _para(doc, f"Programme Structure {batch}".strip(), bold=True, size=14, after=6)
    _profile_table(doc, cur, width, programme_name=prog.get("programme_name"), law=law)

    rows = [r for r in (cur.get("semester_structure") or [])
            if isinstance(r, dict) and _num(r.get("semester")) is not None]
    _page_break(doc)
    if rows and law:
        _law_credits(doc, cur, width, pg=False)
    elif rows:
        _classification_table(doc, rows, width, flow=flow)
    else:
        _para(doc, "Classification of Credits — the programme structure is not entered yet.",
              size=10, align=WD_ALIGN_PARAGRAPH.LEFT)

    _page_break(doc)
    _para(doc, "Programme Structure", bold=True, size=13, color=NAVY, after=6)
    if rows:
        if law:
            _law_structure(doc, cur, width, pg=False)
        else:
            _structure_table(doc, rows, width, flow=flow)
        doc.add_paragraph()
        _summary_table(doc, rows, width)
    else:
        _para(doc, "No courses entered yet.", size=10, align=WD_ALIGN_PARAGRAPH.LEFT)

    from .schema import basket_title, track_mode
    # Minors in UGC (no track); the track annexure in the two track modes
    mode = track_mode(_dept, prog)          # Tracks and Sub-tracks: a BCA programme's only
    if law and rows:
        _law_po(doc, cur, width, pg=False)
    minors = [m for m in (cur.get("minors") or []) if isinstance(m, dict)] \
        if mode in ("ugc", "flow_plain") and not law else []      # Law's DSE courses are in its structure
    if minors:
        _page_break(doc)
        _minors_table(doc, minors, width, () if prog.get("sos") else (cur.get("details") or {}).get("minor_streams") or (),
                      word="DSE" if mode == "flow_plain" else "Minor")
    basket = [m for m in (cur.get("dse_basket") or []) if isinstance(m, dict)] \
        if mode in ("ugc_tracks", "flow") else []
    if basket:
        _page_break(doc)
        _dse_basket_table(doc, basket, width, (cur.get("details") or {}).get("dse_tracks") or (),
                          annexure="II" if minors else "I", title=basket_title(_dept, prog))
    doc.core_properties.title = _title(f"{name} — Curriculum {batch}".strip())
    return _save(doc)


def _pg_curriculum_docx(prog, cur, deg):
    """A PG programme's curriculum in the PG Course Matrix's layout: the
    profile (1–12) with the credits by category under it; a table a semester;
    then the SUMMARY of credits by assessment; then the Specialisation
    Electives' annexure, when it has any — each part under the heading."""
    name, spec, batch = _title_line(prog, cur)
    doc = _letterhead(_version_line(name, batch))
    sec = doc.sections[0]
    width = int(sec.page_width - sec.left_margin - sec.right_margin)

    def heading(first=False):
        _para(doc, "Jain (Deemed-to-be University), Bangalore", bold=True, size=15 if first else 13)
        _para(doc, name, bold=True, size=14 if first else 12)
        if spec:
            _para(doc, spec, size=13 if first else 12)
        _para(doc, f"Programme Structure {batch}".strip(), bold=True, size=14 if first else 12, after=6)

    heading(first=True)
    _profile_table(doc, cur, width, deg, programme_name=prog.get("programme_name"), law=bool(prog.get("law")))
    rows = [r for r in (cur.get("semester_structure") or [])
            if isinstance(r, dict) and _num(r.get("semester")) is not None]
    if rows:
        doc.add_paragraph()
        if prog.get("law"):
            _law_credits(doc, cur, width, pg=True)
        else:
            _pg_category_table(doc, rows, width)
        _page_break(doc)
        heading()
        if prog.get("law"):
            _law_structure(doc, cur, width, pg=True)
        else:
            _pg_semester_tables(doc, rows, width)
        _page_break(doc)
        heading()
        _para(doc, "SUMMARY", bold=True, size=12, after=4)
        _summary_table(doc, rows, width, title=None)
        # the Specialisation Electives' courses, each in its slot (as a DSE annexure)
        from .schema import slot_rows
        slots = {sid for sid, _, _ in slot_rows(rows, "pg")} if not prog.get("law") else set()
        if prog.get("law"):
            _law_po(doc, cur, width, pg=True)
        electives = [m for m in (cur.get("minors") or []) if isinstance(m, dict) and m.get("slot_id") in slots]
        if electives:
            _page_break(doc)
            heading()
            _minors_table(doc, electives, width, (cur.get("details") or {}).get("minor_streams") or (),
                          word="Specialisation Electives", plain=True)
    else:
        _para(doc, "No courses entered yet.", size=10, align=WD_ALIGN_PARAGRAPH.LEFT)
    doc.core_properties.title = _title(f"{name} — Programme Structure {batch}".strip())
    return _save(doc)


# ---------------------------------------------------------------------------
# Syllabus
# ---------------------------------------------------------------------------

def _course_sheet(doc, programme_name, c, width, cols=None):
    """One course as the sample syllabus lays it out: Course Information,
    Course Objectives, the Course Outcomes with their Bloom's Taxonomy level,
    the CO-PO-PSO Mapping with its Articulation row, the Course Content, and
    the Text Books, Book References and Web References (then Pedagogy and
    Skill Development Activities, when they are given)."""
    from .schema import bloom_level, mapping_title, mapping_value, programme_columns
    cols = cols or [n for n, _ in programme_columns({})]          # the programme's POs and PSOs
    center, left = WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.LEFT

    def heading(text):
        _para(doc, text, bold=True, size=11, align=left, after=3)

    def numbered(text):
        for n, line in enumerate(_lines(text), start=1):
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Pt(18)
            p.paragraph_format.space_after = Pt(1)
            p.add_run(f"{n}.  {line}").font.size = Pt(10)

    # Course Information
    heading("Course Information:")
    t = doc.add_table(rows=4, cols=4)
    _borders(t, size=6)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    top = t.rows[0].cells
    _write(top[0], "Course Title", bold=True, size=10)
    _write(top[1].merge(top[3]), c.get("course_title") or "", bold=True, size=10)
    sem = _num(c.get("semester"))
    for r, (k1, v1, k2, v2) in enumerate((
            ("Course Code", c.get("course_code") or "", "L-T-P-E", c.get("ltpe") or ""),
            ("Semester", ROMAN[int(sem) - 1] if sem and 1 <= sem <= len(ROMAN) else _fmt(c.get("semester")),
             "Contact Hours", _fmt(contact_hours(c))),
            ("Credits", _fmt(c.get("credits")), "CA: ESE", c.get("ca_ese") or "")), start=1):
        cells = t.rows[r].cells
        for n, (v, bold) in enumerate(((k1, True), (v1, False), (k2, True), (v2, False))):
            _write(cells[n], str(v), bold=bold, size=10)
    _widths(t, [width * 0.2, width * 0.3, width * 0.2, width * 0.3])

    heading("Course Objectives:")
    numbered(c.get("objectives"))

    # Course Outcomes, each with its Bloom's Taxonomy level
    cos = [x for x in (c.get("co_table") or []) if isinstance(x, dict) and str(x.get("text") or "").strip()] \
        if isinstance(c.get("co_table"), list) else \
        [{"text": line, "bloom": bloom_level(line) or ""} for line in _lines(c.get("outcomes"))]
    heading("Course Outcomes (COs):")
    mods = [m for m in (c.get("modules") or []) if isinstance(m, dict)]
    if any(_co_skill(co) for co in cos) or any(any((x or {}).get("k") for x in (_skill_spans(m) or [])) for m in mods):
        _skill_legend(doc)
    _para(doc, "At the end of the course, the learner will be able to:", size=10, align=left, after=3)
    t = doc.add_table(rows=1, cols=3)
    _borders(t, size=6)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for n, h in enumerate(("Course Outcome", "Description", "Bloom’s Taxonomy Level")):
        _write(t.rows[0].cells[n], h, bold=True, size=10, align=center)
    for n, co in enumerate(cos, start=1):
        cells = t.add_row().cells
        _write(cells[0], f"CO {n}", bold=True, size=10, align=center)
        _write(cells[1], str(co.get("text") or "").strip(), size=10, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
        if _co_skill(co):
            for run in cells[1].paragraphs[0].runs:
                run.font.highlight_color = _skill_marks()[_co_skill(co)]
        _write(cells[2], str(co.get("bloom") or ""), size=10, align=center)
    _widths(t, [width * 0.16, width * 0.64, width * 0.2])

    # CO-PO-PSO Mapping, and each column's average
    heading(mapping_title(cols) + ":")
    rows = c.get("co_po") if isinstance(c.get("co_po"), list) else []
    t = doc.add_table(rows=1, cols=len(cols) + 1)
    _borders(t, size=6)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for n, h in enumerate(["CO"] + cols):
        _write(t.rows[0].cells[n], h, bold=True, size=8.5, align=center)
    for n in range(len(cos)):
        m = rows[n] if n < len(rows) and isinstance(rows[n], dict) else {}
        cells = t.add_row().cells
        _write(cells[0], f"CO{n + 1}", bold=True, size=8.5, align=center)
        for k, col in enumerate(cols, start=1):
            v = str(m.get(col) or "").strip()
            _write(cells[k], v if v in ("1", "2", "3") else "-", size=8.5, align=center)
    # the Articulation row, as the department entered it
    art = c.get("articulation") if isinstance(c.get("articulation"), dict) else {}
    cells = t.add_row().cells
    _write(cells[0], "Articulation", bold=True, size=8.5, align=center)
    for k, col in enumerate(cols, start=1):
        v = mapping_value(art.get(col))
        _write(cells[k], _fmt(v) if v is not None else "-", bold=True, size=8.5, align=center)
    _widths(t, [width * 0.12] + [width * 0.88 / max(len(cols), 1)] * len(cols))
    _para(doc, "3-High, 2-Medium, 1-Low", size=9, align=left, after=4)

    # Course Content
    heading("Course Content:")
    for n, m in enumerate([m for m in (c.get("modules") or []) if isinstance(m, dict)], start=1):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.tab_stops.add_tab_stop(Emu(int(width)), alignment=2)   # the hours, on the right
        r = p.add_run(f"Module {n}: {m.get('title') or ''}".rstrip(": "))
        r.bold, r.font.size = True, Pt(10)
        tags = [", ".join(m["cos"]) if isinstance(m.get("cos"), list) and m.get("cos") else "", btl(m.get("bta"))]
        if any(tags):
            extra = p.add_run("  (" + "; ".join(x for x in tags if x) + ")")
            extra.font.size = Pt(9)
        if _fmt(m.get("hours")):
            h = p.add_run(f"\t{_fmt(m.get('hours'))} Hours")
            h.bold, h.font.size = True, Pt(10)
        body = str(m.get("revised") or m.get("content") or "").strip()
        if body and not _skill_para(doc, m):
            _para(doc, body, size=10, align=WD_ALIGN_PARAGRAPH.JUSTIFY, after=4)

    heading("Text Books:")
    numbered(c.get("text_books"))
    heading("Book References:")
    numbered(c.get("books"))
    if _lines(c.get("web_references")):
        heading("Web References:")
        numbered(c.get("web_references"))
    if str(c.get("pedagogy") or "").strip():
        heading("Pedagogy:")
        _para(doc, str(c["pedagogy"]).strip(), size=10, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
    if _lines(c.get("skill_activities")):
        heading("Skill Development Activities:")
        numbered(c.get("skill_activities"))


def _earlier(db, dept_code, year, prog, part):
    """An earlier batch's stored data, its label and its semesters (in words)."""
    from .workflow import batch_semesters, semester_words
    from .workflow import use_department
    use_department(db.departments.find_one({"dept_code": dept_code}))
    sub = db.submissions.find_one({"dept_code": dept_code, "academic_year": year}) or {}
    data = ((((sub.get("programmes") or {}).get(prog["programme_code"]) or {}).get(part) or {})
            .get("data") or {})
    sems = batch_semesters(part, programme=prog)
    words = semester_words(sems)
    label = STAGE_BY_KEY[part].get("batch", "")
    return data, sems, f"Batch of {label}" + (f" · {words[0].upper()}{words[1:]}" if words else "")


@with_signoff
def syllabus_docx(db, dept_code, year, programme_code, part="prog_syllabus"):
    rec = programme_record(db, dept_code, year, programme_code)
    if not rec:
        return None
    _dept, prog, cur, courses = rec
    name, spec, batch = _title_line(prog, cur)
    if part != "prog_syllabus":
        # an earlier batch: its own syllabus, in its own semesters
        from .workflow import in_semesters
        data, sems, batch = _earlier(db, dept_code, year, prog, part)
        courses = in_semesters(data.get("courses"), sems)
    doc = _letterhead(_version_line(name, batch), portrait=True)
    sec = doc.sections[0]
    width = int(sec.page_width - sec.left_margin - sec.right_margin)

    _para(doc, "JAIN (Deemed-to-be University), Bangalore", bold=True, size=14)
    _para(doc, name, bold=True, size=13)
    if spec:
        _para(doc, spec, size=12)
    _para(doc, (f"Syllabus — {batch}" if part != "prog_syllabus" else f"Syllabus {batch}").strip(),
          bold=True, size=13, after=8)
    if not courses:
        _para(doc, "No syllabus entered yet.", size=10, align=WD_ALIGN_PARAGRAPH.LEFT)
    courses = sorted(courses, key=lambda c: (_num(c.get("semester")) or 99))
    # Course Objectives the course has not written itself are the programme's Objective
    from .schema import objective_lines
    from .workflow import course_objectives
    goals = "\n".join(objective_lines((cur.get("profile") or {}).get("objective")))
    # the mapping's columns: the programme's POs and PSOs, as its Curriculum has them
    from .schema import programme_columns
    cols = [n for n, _ in programme_columns(cur.get("profile"))]
    sem = object()
    for n, c in enumerate(courses):
        if n:
            _page_break(doc)
        if c.get("semester") != sem and _num(c.get("semester")):
            sem = c.get("semester")
            s_n = int(_num(sem))
            _para(doc, f"SEMESTER {ROMAN[s_n - 1] if 1 <= s_n <= len(ROMAN) else _fmt(sem)}",
                  bold=True, size=11, color=NAVY, after=4)
        c = copy.deepcopy(c)
        c["objectives"] = course_objectives(c, goals)
        _course_sheet(doc, name, c, width, cols)
    doc.core_properties.title = _title(f"{name} — Syllabus {batch}".strip())
    return _save(doc)


def batch_syllabus_file(path, programme_name, batch_label, courses):
    """An earlier batch's syllabus as a stand-in file for its upload box (the
    Drive import): the syllabus template's headings, course by course, as
    plain paragraphs — quick to write for every programme and batch."""
    from docx import Document
    doc = Document()
    doc.add_heading(f"{programme_name} — Syllabus, Batch of {batch_label}", level=1)
    doc.add_paragraph("JAIN (Deemed-to-be University), Bangalore")
    courses = sorted([c for c in courses or [] if isinstance(c, dict)], key=lambda c: (_num(c.get("semester")) or 99))
    for c in courses:
        doc.add_heading(f"Course Code: {c.get('course_code') or ''} — Name of the Course: {c.get('course_title') or ''}", level=2)
        doc.add_paragraph(f"Semester {_fmt(c.get('semester'))} · Course Credits: {_fmt(c.get('credits'))} · "
                          f"No. of Hours per Week: {_fmt(c.get('hours_per_week'))} · "
                          f"Total No. of Teaching Hours: {_fmt(contact_hours(c))}")
        outs = _lines(c.get("outcomes"))
        if outs:
            doc.add_paragraph("Course Outcomes: " + "; ".join(f"CO{i}: {o}" for i, o in enumerate(outs, 1)))
        for n, m in enumerate([m for m in c.get("modules") or [] if isinstance(m, dict)], 1):
            doc.add_paragraph(f"Module No. {n}: {m.get('title') or ''} ({_fmt(m.get('hours'))} Hours) — "
                              f"{str(m.get('revised') or m.get('content') or '').strip()}")
        books = _lines(c.get("books"))
        if books:
            doc.add_paragraph("Books for reference: " + "; ".join(books))
    if not courses:
        doc.add_paragraph("Syllabus: Course Code, Name of the Course, Course Credits, Course Outcomes, "
                          "Module No., Hours, Books for reference — to be uploaded by the department.")
    doc.core_properties.title = f"Syllabus, Batch of {batch_label} — {programme_name}"[:250]
    doc.save(str(path))


# ---------------------------------------------------------------------------
# Course Revision — the "Percentage of change in syllabus revision" document
# (BBA Syllabus Revision 2024): its letterhead, orange bands, (A)–(D),
# course-wise by semester, module-wise for every course
# ---------------------------------------------------------------------------

REVISION_BASE = Path(__file__).parent / "doc_templates" / "revision_base.docx"
ORANGE = "FF9933"
YELLOW = "FFFF00"
GREY = "D3D3D3"
THRESHOLD = 30
ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]


def _rev_font(doc):
    for st in doc.styles:
        if st.name == "Normal":
            st.font.name = "Palatino Linotype"
            st.font.size = Pt(10)


def _orange_band(doc, text, width, size=11, underline=True):
    t = doc.add_table(rows=1, cols=1)
    _borders(t)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = t.rows[0].cells[0]
    _write(cell, text, bold=True, size=size, align=WD_ALIGN_PARAGRAPH.CENTER)
    for r in cell.paragraphs[0].runs:
        r.underline = underline
    _shade(cell, ORANGE)
    _widths(t, [width])
    return t


def _sem_heading(doc, sem):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(4)
    label = f"SEMESTER {ROMAN[int(sem) - 1]}" if sem and 0 < int(sem) <= 10 else "SEMESTER NOT GIVEN"
    r = p.add_run(label)
    r.bold = True
    r.underline = True
    r.font.size = Pt(11)


def _pct(v):
    v = _num(v)
    return "—" if v is None else f"{_fmt(v)}%"


def _skill_marks():
    from docx.enum.text import WD_COLOR_INDEX
    # as the Office highlights a syllabus: Employability blue (turquoise),
    # Entrepreneurship yellow, Skill Development green
    return {"employability": WD_COLOR_INDEX.TURQUOISE, "entrepreneurship": WD_COLOR_INDEX.YELLOW,
            "skill_development": WD_COLOR_INDEX.BRIGHT_GREEN}


def _skill_spans(m):
    """A module's highlighted phrases, if they still belong to its text."""
    spans = m.get("skill_spans")
    text = str(m.get("revised") or "")
    if (not isinstance(spans, list) or m.get("skills_text") != text
            or "".join(str((x or {}).get("t") or "") for x in spans) != text):
        return None
    return spans


def _skill_para(doc, m, size=10):
    """A syllabus module's content, phrase by phrase, each highlighted in its
    skill's colour (the test department). Returns False, writing nothing,
    when the module has no highlights for its text."""
    spans = _skill_spans(m)
    if not spans or not any((x or {}).get("k") for x in spans):
        return False
    marks = _skill_marks()
    text = "".join(str(x.get("t") or "") for x in spans)
    lead = len(text) - len(text.lstrip())
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_after = Pt(4)
    for n, x in enumerate(spans):
        t = str(x.get("t") or "")
        if n == 0:
            t = t[lead:]
        if n == len(spans) - 1:
            t = t.rstrip()
        if not t:
            continue
        run = p.add_run(t)
        run.font.size = Pt(size)
        if x.get("k") in marks:
            run.font.highlight_color = marks[x["k"]]
    return True


def _co_skill(co):
    """A course outcome's skill colour, if it still belongs to its text."""
    k = co.get("skill")
    return k if k in _skill_marks() and co.get("skill_text") == co.get("text") else ""


def _skill_legend(doc):
    """The key to the colours, above a highlighted syllabus."""
    from .skills import LABELS
    marks = _skill_marks()
    p = doc.add_paragraph()
    run = p.add_run("Skills highlighted:  ")
    run.bold = True
    run.font.size = Pt(9)
    for k, label in LABELS.items():
        r = p.add_run(f" {label} ")
        r.font.size = Pt(9)
        r.bold = True
        r.font.highlight_color = marks[k]
        p.add_run("   ").font.size = Pt(9)


@with_signoff
def revision_docx(db, dept_code, year, programme_code, part="prog_revision"):
    """The programme's Course Revision in the Office's revision template —
    the current batch's, or (part: an earlier batch) that batch's own."""
    from .exporter import revision_summary
    rec = programme_record(db, dept_code, year, programme_code)
    if not rec:
        return None
    dept, prog, cur, _ = rec
    batch = ""
    if part == "prog_revision":
        sub = db.submissions.find_one({"dept_code": dept_code, "academic_year": year}) or {}
        stored = ((sub.get("programmes") or {}).get(prog["programme_code"]) or {}).get("prog_revision") or {}
        courses = [c for c in ((stored.get("data") or {}).get("courses") or []) if isinstance(c, dict)]
    else:
        from .workflow import in_semesters
        data, sems, batch = _earlier(db, dept_code, year, prog, part)
        courses = in_semesters(data.get("revision_courses"), sems)
    name = _title_line(prog, cur)[0]
    rev_year = next((str(c.get("year_latest")) for c in courses if c.get("year_latest")), year[:4])

    doc = Document(str(REVISION_BASE))
    _rev_font(doc)
    sec = doc.sections[0]
    width = int(sec.page_width - sec.left_margin - sec.right_margin)
    s = revision_summary(courses, THRESHOLD)

    # --- page 1: who and when, (A)–(D), the note, the signatures
    _orange_band(doc, "Percentage of change in syllabus revision for all Courses" + (f" — {batch}" if batch else ""),
                 width * 0.72, underline=False)
    t = doc.add_table(rows=2, cols=4)
    _borders(t)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for r, (l1, v1, l2, v2) in enumerate((("NAME OF THE PROGRAMME :", name, "PROGRAMME CODE :", prog["programme_code"]),
                                           ("NAME OF THE DEPARTMENT :", dept.get("dept_name", ""), "YEAR OF REVISION :", rev_year))):
        cells = t.rows[r].cells
        for i, (txt, label) in enumerate(((l1, True), (v1, False), (l2, True), (v2, False))):
            _write(cells[i], txt, bold=True, size=9.5, align=None if label else WD_ALIGN_PARAGRAPH.CENTER)
            if label:
                for run in cells[i].paragraphs[0].runs:
                    run.underline = True
                _shade(cells[i], ORANGE)
    _widths(t, [width * x for x in (0.16, 0.26, 0.15, 0.15)])
    doc.add_paragraph()

    t = doc.add_table(rows=0, cols=3)
    _borders(t)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for k, label, v in (("(A)", "Total Number of Courses", str(s["A"])),
                        ("(B)", f"Number of Courses with Syllabus revision above {THRESHOLD}%", str(s["B"])),
                        ("(C)", "Percentage of Courses revised\nFormula: (B / A) x 100", _fmt(s["C"])),
                        ("(D)", "Average Percentage of Syllabus revised considering the percentage of "
                                "syllabus revision in each course *", _pct(s["D"]))):
        cells = t.add_row().cells
        _write(cells[0], k, bold=True, size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER)
        _write(cells[1], label, bold=True, size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER)
        _write(cells[2], v, bold=True, size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER)
        if k == "(D)":
            _shade(cells[2], YELLOW)
    _widths(t, [width * 0.06, width * 0.56, width * 0.1])
    doc.add_paragraph()
    t = doc.add_table(rows=1, cols=1)
    _borders(t)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    _write(t.rows[0].cells[0],
           f"* In {name}, out of {s['A']} number of Courses, {s['B']} number of Courses have undergone syllabus "
           f"revision with more than {THRESHOLD}% is considered and the same is highlighted in YELLOW COLOUR. "
           f"And, the other courses in which the syllabus revision is less than {THRESHOLD}% are highlighted in "
           "GREY COLOUR which are not considered in the above-mentioned percentage of syllabus revision.",
           bold=True, size=9, align=WD_ALIGN_PARAGRAPH.CENTER)
    _widths(t, [width * 0.62])
    for _ in range(3):
        doc.add_paragraph()
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Pt(40)
    r = p.add_run("Head of the Department" + "\t" * 6 + "Director / Deputy Director of the School")
    r.bold = True

    if not courses:
        _page_break(doc)
        _para(doc, "No Course Revision has been entered for this programme yet.", size=11)
        doc.core_properties.title = _title(f"{name} — Course Revision {batch or rev_year}")
        return _save(doc)

    pairs = list(zip(s["rows"], s["avgs"]))
    sems = sorted({_num(c.get("semester")) for c, _ in pairs}, key=lambda x: (x is None, x or 0))

    # --- course-wise, semester by semester
    _page_break(doc)
    _orange_band(doc, "PERCENTAGE OF CHANGE IN SYLLABUS – COURSE-WISE FOR ALL SEMESTERS", width)
    for sem in sems:
        _sem_heading(doc, sem)
        t = doc.add_table(rows=1, cols=4)
        _borders(t)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(("SL", "COURSE CODE", "COURSE TITLE", "PERCENTAGE OF CHANGE IN SYLLABUS")):
            _write(t.rows[0].cells[i], h, bold=True, size=9.5)
            for run in t.rows[0].cells[i].paragraphs[0].runs:
                run.underline = True
            _shade(t.rows[0].cells[i], ORANGE)
        for n, (c, avg) in enumerate([x for x in pairs if _num(x[0].get("semester")) == sem], 1):
            cells = t.add_row().cells
            mark = YELLOW if (avg or 0) > THRESHOLD else GREY
            for i, v in enumerate((str(n), c.get("course_code") or "", str(c.get("course_title") or "").upper(),
                                   _pct(avg))):
                _write(cells[i], v, bold=True, size=9.5)
                _shade(cells[i], mark)
        _widths(t, [width * x for x in (0.06, 0.18, 0.52, 0.18)])

    # --- module-wise, course by course
    _page_break(doc)
    _orange_band(doc, "PERCENTAGE OF CHANGE IN SYLLABUS – MODULE-WISE FOR ALL COURSES", width * 0.72)
    for sem in sems:
        _sem_heading(doc, sem)
        t = doc.add_table(rows=1, cols=2)
        _borders(t)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        _write(t.rows[0].cells[0], "NAME OF THE PROGRAMME :", bold=True, size=10)
        t.rows[0].cells[0].paragraphs[0].runs[0].underline = True
        _write(t.rows[0].cells[1], name, bold=True, size=10, align=WD_ALIGN_PARAGRAPH.CENTER)
        _widths(t, [width * 0.2, width * 0.22])
        for c, avg in [x for x in pairs if _num(x[0].get("semester")) == sem]:
            doc.add_paragraph()
            t = doc.add_table(rows=1, cols=4)
            _borders(t)
            t.alignment = WD_TABLE_ALIGNMENT.CENTER
            for i, h in enumerate(("", "YEAR OF PREVIOUS REVISION IN A SUBJECT / COURSE",
                                   "YEAR OF LATEST REVISION OF A SUBJECT / COURSE", "PERCENTAGE OF CHANGE")):
                _write(t.rows[0].cells[i], h, bold=True, size=9.5, align=WD_ALIGN_PARAGRAPH.CENTER)
                for run in t.rows[0].cells[i].paragraphs[0].runs:
                    run.underline = True
                _shade(t.rows[0].cells[i], ORANGE)
            for label, prev, new in (("YEAR", c.get("year_previous") or "—", c.get("year_latest") or rev_year),
                                     ("SUBJECT / COURSE TITLE", (c.get("prev_title") or "—").upper(),
                                      str(c.get("course_title") or "").upper()),
                                     ("SUBJECT CODE", c.get("prev_code") or "—", c.get("course_code") or "")):
                cells = t.add_row().cells
                _write(cells[0], label, bold=True, size=9.5)
                cells[0].paragraphs[0].runs[0].underline = True
                _write(cells[1], prev, bold=True, size=10, align=WD_ALIGN_PARAGRAPH.CENTER)
                _write(cells[2], new, bold=True, size=10, align=WD_ALIGN_PARAGRAPH.CENTER)
            for n, m in enumerate([m for m in c.get("modules") or [] if isinstance(m, dict)], 1):
                cells = t.add_row().cells
                pct = _num(m.get("pct"))
                _write(cells[0], f"Module {ROMAN[n - 1] if n <= 10 else n}", size=9.5,
                       align=WD_ALIGN_PARAGRAPH.CENTER)
                _write(cells[1], m.get("previous") or "", size=9, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
                _write(cells[2], m.get("revised") or "", size=9, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
                _write(cells[3], _pct(pct), size=10, align=WD_ALIGN_PARAGRAPH.CENTER)
                if str(m.get("revised") or "").strip() and (pct or 0) > 0:
                    _shade(cells[2], YELLOW)
            cells = t.add_row().cells
            _write(cells[0], "AVERAGE PERCENTAGE ON REVISION CONSIDERING ALL MODULES", bold=True, size=9.5)
            _write(cells[3], _pct(avg), bold=True, size=10, align=WD_ALIGN_PARAGRAPH.CENTER)
            _shade(cells[3], YELLOW if (avg or 0) > THRESHOLD else GREY)
            _widths(t, [width * x for x in (0.16, 0.34, 0.34, 0.12)])

    doc.core_properties.title = _title(f"{name} — Course Revision {batch or rev_year}")
    return _save(doc)


# ---------------------------------------------------------------------------
# an earlier batch's Curriculum: the courses it studied, in its semesters
# ---------------------------------------------------------------------------

def batch_curriculum_docx(db, dept_code, year, programme_code, part):
    """An earlier batch's course list as the Curriculum lays it out: the
    classification of its credits and its programme structure (a PG
    programme: semester by semester), in the semesters Settings asks for."""
    rec = programme_record(db, dept_code, year, programme_code)
    if not rec:
        return None
    _dept, prog, cur, _ = rec
    from .schema import batch_flow, category_groups, is_pg
    from .workflow import in_semesters
    data, sems, batch = _earlier(db, dept_code, year, prog, part)
    deg = (cur.get("details") or {}).get("degree_level") or prog.get("degree_level")
    flow = batch_flow(_dept, deg)                 # FET: the current batch's own categories
    data = category_groups(data, deg, "batch_courses", flow=flow, sos=bool(prog.get("sos")),
                           law="earlier" if prog.get("law") else False)
    if prog.get("law") and is_pg(deg):
        from .law import with_courses
        data = with_courses(data, "batch_courses")
    if prog.get("sos"):
        from .sos import with_courses
        data = with_courses(data, "batch_courses")
    rows = [r for r in in_semesters(data.get("batch_courses"), sems) if _num(r.get("semester")) is not None]
    name, spec, _ = _title_line(prog, cur)
    # a BCA programme's tracks for this batch
    own = data.get("details") if isinstance(data.get("details"), dict) else {}
    doc = _letterhead(_version_line(name, STAGE_BY_KEY[part].get("batch", "")))
    sec = doc.sections[0]
    width = int(sec.page_width - sec.left_margin - sec.right_margin)
    _para(doc, "JAIN (Deemed-to-be University), Bangalore", bold=True, size=15)
    _para(doc, name, bold=True, size=14)
    if spec:
        _para(doc, spec, size=14)
    _para(doc, f"Curriculum — {batch}", bold=True, size=14, after=6)
    if not rows:
        _para(doc, "No courses entered for this batch yet.", size=10, align=WD_ALIGN_PARAGRAPH.LEFT)
    elif is_pg(deg):
        # the PG Course Matrix's credits by category, then a table a semester
        _pg_category_table(doc, rows, width)
        _page_break(doc)
        _pg_semester_tables(doc, rows, width)
    elif prog.get("law"):
        # Law's LL.B.: the Course Matrix's layout, as its current batch
        own = {**data, "semester_structure": rows}
        _law_credits(doc, own, width, pg=False)
        _page_break(doc)
        _para(doc, "Programme Structure", bold=True, size=13, color=NAVY, after=6)
        _law_structure(doc, own, width, pg=False)
        doc.add_paragraph()
        _summary_table(doc, rows, width)
    else:
        _classification_table(doc, rows, width, flow=flow)
        _page_break(doc)
        _para(doc, "Programme Structure", bold=True, size=13, color=NAVY, after=6)
        _structure_table(doc, rows, width, flow=flow)
        doc.add_paragraph()
        _summary_table(doc, rows, width)
        from .schema import basket_title, has_tracks
        basket = [m for m in (data.get("dse_basket") or []) if isinstance(m, dict)] \
            if has_tracks(_dept, prog) else []
        if basket:
            # a BCA programme: this batch's Tracks and Sub-tracks
            _page_break(doc)
            _dse_basket_table(doc, basket, width, own.get("dse_tracks") or (), title=basket_title(_dept, prog))
    # a batch of Sem 3–4: its Minors' (a PG programme's Specialisation Electives') courses — Annexure I
    from .schema import slot_rows
    ids = {sid for sid, _l, _r in slot_rows(data.get("batch_courses") or [], "pg" if is_pg(deg) else "flow_plain" if flow else "ugc")}
    minors = [m for m in (data.get("minors") or []) if isinstance(m, dict) and m.get("slot_id") in ids
              and (m.get("course_code") or m.get("course_title"))]
    if rows and minors:
        _page_break(doc)
        word = "Specialisation Electives" if is_pg(deg) else "DSE" if flow else "Minor"
        _minors_table(doc, minors, width, word=word, plain=is_pg(deg))
    doc.core_properties.title = _title(f"{name} — Curriculum, {batch}")
    return _save(doc)


# ---------------------------------------------------------------------------
# a programme's whole record, every batch, as one ZIP
# ---------------------------------------------------------------------------

def _file_name(text):
    """A name a file or folder can carry on any computer."""
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", str(text or "")).replace("\u2013", "-").strip(" .")
    return re.sub(r"\s+", " ", text)[:90].strip() or "Untitled"


def programme_files(db, dept_code, year, programme_code):
    """[(path, bytes)] — a folder for the programme, and in it one for the
    current batch and one for each earlier batch, each with its Curriculum,
    Syllabus and Course Revision in the Office's templates. None if there is
    no such programme."""
    from .workflow import batches, programme_batches, semester_short
    rec = programme_record(db, dept_code, year, programme_code)
    if not rec:
        return None
    _dept, prog, cur, _ = rec
    code = prog["programme_code"]
    root = _file_name(f"{code} - {_title_line(prog, cur)[0]}")
    b = batches()
    folders = [(f"1 Current batch {b['current']}", curriculum_docx, syllabus_docx, revision_docx, None)]
    for n, e in enumerate(programme_batches(prog), start=2):      # a PG programme's own
        sems = semester_short(e["semesters"])
        folders.append((f"{n} Earlier batch {e['label']}" + (f" ({sems})" if sems else ""),
                        batch_curriculum_docx, syllabus_docx, revision_docx, e["key"]))
    out = []
    for folder, make_c, make_s, make_r, part in folders:
        path = f"{root}/{_file_name(folder)}"
        for title, make, kw in (("Curriculum", make_c, {"part": part} if part else {}),
                                ("Syllabus", make_s, {"part": part} if part else {}),
                                ("Course Revision", make_r, {"part": part} if part else {})):
            try:
                buf = make(db, dept_code, year, code, **kw)
                if buf is not None:
                    out.append((f"{path}/{title}.docx", buf.getvalue()))
            except Exception as e:            # one document's trouble does not cost the rest
                out.append((f"{path}/{title} - could not be made.txt",
                            f"The {title} could not be made: {e.__class__.__name__}: {e}\n".encode()))
    return out


def programme_zip(db, dept_code, year, programme_code):
    """(buffer, file name) for the programme's whole record, or None."""
    import zipfile
    files = programme_files(db, dept_code, year, programme_code)
    if files is None:
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, data in files:
            z.writestr(path, data)
    buf.seek(0)
    return buf, f"BoS-{_file_name(programme_code)}-{year}.zip"


# ---------------------------------------------------------------------------
# the same document as a web page (the share viewer)
# ---------------------------------------------------------------------------

def _cell_view(tc, doc):
    from docx.table import _Cell
    cell = _Cell(tc, doc)
    pr = tc.tcPr
    span, fill = 1, None
    if pr is not None:
        gs = pr.find(qn("w:gridSpan"))
        span = int(gs.get(qn("w:val"))) if gs is not None else 1
        shd = pr.find(qn("w:shd"))
        fill = shd.get(qn("w:fill")) if shd is not None else None
    lines = []
    for p in cell.paragraphs:
        runs = [r for r in p.runs if r.text]
        if not runs and not p.text:
            continue
        lines.append({"text": p.text, "bold": bool(runs) and all(r.bold for r in runs),
                      "color": next((str(r.font.color.rgb) for r in runs
                                     if r.font.color is not None and r.font.color.type is not None), None),
                      "align": {1: "center", 2: "right", 3: "justify"}.get(
                          int(p.alignment) if p.alignment is not None else 0)})
    return {"span": span, "fill": fill if fill and fill.lower() not in ("auto", "ffffff") else None,
            "lines": lines}


def to_view(buf):
    """A generated document as blocks a page can show in order:
    ("p", {text, bold, size, color, align}), ("break", None) and
    ("table", [[cell, …], …]) with each cell's span, fill and lines."""
    from docx.text.paragraph import Paragraph
    doc = Document(buf)
    out = []
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            if child.xpath(".//w:br[@w:type='page']"):
                out.append(("break", None))
                continue
            p = Paragraph(child, doc)
            runs = [r for r in p.runs if r.text]
            if not runs:
                continue
            r = runs[0]
            out.append(("p", {"text": p.text, "bold": bool(r.bold),
                              "size": r.font.size.pt if r.font.size else 10,
                              "color": str(r.font.color.rgb) if r.font.color is not None
                              and r.font.color.type is not None else None,
                              "align": "center" if p.alignment == WD_ALIGN_PARAGRAPH.CENTER else "left"}))
        elif tag == "tbl":
            rows = []
            for tr in child.iterchildren(qn("w:tr")):
                rows.append([_cell_view(tc, doc) for tc in tr.iterchildren(qn("w:tc"))])
            out.append(("table", rows))
    header = " ".join(p.text for p in doc.sections[0].header.paragraphs if p.text).strip()
    return {"header": header, "blocks": out,
            "landscape": doc.sections[0].page_width > doc.sections[0].page_height}
