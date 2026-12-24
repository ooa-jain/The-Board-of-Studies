"""Law only: the Curriculum as the School of Law's own Course Matrix lays it
out (LL.M. and LL.B.).

- one DSE row (the Honours specialisation, optional) with a course for each
  specialisation; its credits count once
- a No Credit category; CA and ESE are any marks, or none, and the total is
  worked out from them
- hours a week and a semester, and the credits from L, T, P and E, worked out
- each course mapped to the programme outcomes: H, M, L or –

`is_law` is the one place that decides which department it is. Allied
Healthcare, every other department and Law's own earlier batches are not
touched by anything here."""

import copy
import json
import re
from functools import lru_cache
from pathlib import Path

from . import ugc_rules as U
from .schema import (DSE, FLOW_CATEGORIES, FLOW_LABELS, FLOW_SHORT, PG_ELECTIVE, PG_NON_CREDIT, PG_RESEARCH,
                     TEACHING_WEEKS, is_flow, is_pg, outcome_items)

SEC = "Skill Enhancement Courses (SEC)"
NO_CREDIT_UG = "Mandatory Non-Credit Course"
NO_CREDIT = (NO_CREDIT_UG, PG_NON_CREDIT)
DSE_LABEL = "DSE — Honours specialisation"
ONE_YEAR = "PG - 1 Year"

# the LL.M.: the sheet's own categories, each kept as the PG category it is
PG_LABELS = {"Generic Core": "Core", PG_ELECTIVE: DSE_LABEL, SEC: "SEC — Skill Enhancement Course",
             PG_RESEARCH: "Research Projects / Dissertation", PG_NON_CREDIT: "No Credit"}
PG_SHORT = {"Generic Core": "Core", "Specialisation Core": "Specialisation Core", PG_ELECTIVE: "DSE",
            "Open Elective": "Open Elective", SEC: "SEC", PG_RESEARCH: "Research / Dissertation"}
UG_LABELS = {**FLOW_LABELS, DSE: DSE_LABEL, NO_CREDIT_UG: "No Credit"}

LEVELS = ("H", "M", "L", "-")
LEVEL_NAMES = {"H": "High", "M": "Medium", "L": "Low", "-": "No mapping"}

# the LL.M.'s specialisations: the sheet's short name, its full name, and the
# word that tells it in a programme's name
SPECIALISATIONS = [("Cl", "Criminal Law and Criminal Justice", "criminal"),
                   ("IP", "Intellectual Property Law and Development", "intellectual"),
                   ("CC", "Corporate and Commercial Law", "corporate"),
                   ("CA", "Constitutional and Administrative Law", "constitutional")]


def is_law(department) -> bool:
    """The Department of Law (not Allied Healthcare, which shares its No UGC rule)."""
    name = str((department or {}).get("dept_name") or "")
    return bool(re.search(r"\blaw\b", name, re.I)) and not re.search(r"allied\s+health", name, re.I)


def applies(department, degree_level) -> bool:
    """Law's own Curriculum: its LL.M., and its LL.B. while Law is No UGC."""
    return is_law(department) and (is_pg(degree_level) or is_flow(department))


def default_length(curriculum) -> str:
    """An LL.M. whose length is not chosen: one year, as the sheet has it —
    two, when the department has already entered a later semester."""
    rows = (curriculum or {}).get("semester_structure") or []
    return "PG - 2 Year" if any((_num(r.get("semester")) or 0) > 2 for r in rows if isinstance(r, dict)) else ONE_YEAR


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(f) if f == int(f) else f


def _txt(v):
    return str(v if v is not None else "").strip()


def _rows(data, key):
    v = (data or {}).get(key)
    return [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []


def spec_short(name) -> str:
    """Cl, IP, CC, CA — or the first letters of a specialisation of the department's own."""
    for short, full, _word in SPECIALISATIONS:
        if _txt(name).lower() == full.lower():
            return short
    words = [w for w in re.findall(r"[^\W\d_]+", _txt(name)) if w.lower() not in ("and", "of", "the", "in", "for", "law")]
    return "".join(w[0] for w in words[:3]).upper() or _txt(name)[:3]


def dse_category(pg) -> str:
    return PG_ELECTIVE if pg else DSE


def is_dse(row, pg) -> bool:
    """A DSE row with its courses in the pop-up (an older one may hold a course of its own)."""
    return row.get("nep_category") == dse_category(pg) and not _txt(row.get("course_code"))


def rows_ready(data):
    """The Curriculum with what the portal works out for Law: Total = CA + ESE
    (empty when both are), and no credits on a No Credit course. What the
    department typed is not changed."""
    if not isinstance(data, dict) or not isinstance(data.get("semester_structure"), list):
        return data
    out = []
    for r in data["semester_structure"]:
        if isinstance(r, dict):
            r = dict(r)
            ca, ese = _num(r.get("cia")), _num(r.get("ese"))
            r["total_marks"] = "" if ca is None and ese is None else (ca or 0) + (ese or 0)
            if r.get("nep_category") in NO_CREDIT:
                r["credits"] = 0
        out.append(r)
    return {**data, "semester_structure": out}


# ---------------------------------------------------------------------------
# the form
# ---------------------------------------------------------------------------

def law_stage(stage, data=None, programme=None):
    """The current batch's Curriculum form, as Law fills it. The page and the
    checks both use this, so they ask for the same things."""
    if not stage or stage.get("key") != "prog_curriculum" or not (stage.get("level") == "PG" or stage.get("flow")):
        return stage
    pg = stage.get("level") == "PG"
    s = copy.deepcopy(stage)
    used = {_txt(r.get("nep_category")) for r in _rows(data, "semester_structure")}
    if pg:
        cats = list(PG_LABELS)
        labels = dict(PG_LABELS)
    else:
        cats, labels = FLOW_CATEGORIES + [NO_CREDIT_UG], dict(UG_LABELS)
    s["law"] = {"weeks": TEACHING_WEEKS, "dse": dse_category(pg), "no_credit": PG_NON_CREDIT if pg else NO_CREDIT_UG,
                "short": {full: short for short, full, _ in SPECIALISATIONS},
                "columns": [[c, n] for c, n in (PG_SHORT if pg else FLOW_SHORT).items()
                            if c in cats or c in used]}
    if isinstance(s.get("slots"), dict):
        s["slots"] = {**s["slots"], "label": "DSE", "word": "Specialisation", "category_label": DSE_LABEL,
                      "mode": "law_pg" if pg else "flow_plain"}
    sections = []
    for sec in s["sections"]:
        key = sec["key"]
        if key == "details":
            for f in sec.get("fields") or []:
                if f.get("name") == "minor_streams":
                    f.update({"label": "Honours specialisations", "item": "specialisation", "hidden": False,
                              "required": False, "placeholder": "For example: Criminal Law",
                              "help": "Optional. Each specialisation the programme offers. A DSE row in the programme "
                                      "structure can list a course for each one."})
        elif key == "profile":
            for f in sec.get("fields") or []:
                if f.get("name") == "course_specialisation" and f.get("derive_from"):
                    f["derive_from"] = [x for x in f["derive_from"] if x != "details.minor_streams"]
        elif key == "minors":
            sec["title"] = "DSE — Honours specialisation — Annexure I"
            sec["help"] = ("Optional. Filled from the DSE rows of the programme structure (→ Courses): "
                           "a course for each specialisation.")
            for c in sec["columns"]:
                if c["name"] == "minor_title":
                    c.update({"label": "Specialisation", "required": False,
                              "help": "Empty: the course is for every student."})
        elif key == "semester_structure":
            _structure(sec, pg, cats + sorted(c for c in used if c and c not in cats and pg), labels)
        elif key == "credit_classification":
            sec["title"] = "Credits by category"
            sec["help"] = "Worked out from the programme structure. A DSE counts its credits once."
        sections.append(sec)
        if key == "semester_structure":
            sections.append({
                "key": "po_mapping", "title": "PO mapping of the courses", "type": "law_po", "rules": ["law_po_map"],
                "help": "For each course, how strongly it meets each programme outcome: H high, M medium, L low, "
                        "– no mapping. The columns are the POs under 1.A."})
    s["sections"] = sections
    if pg:
        s["law"]["fill"] = fill_data((programme or {}).get("programme_name"))
    return s


def _structure(sec, pg, cats, labels):
    from .schema import PG_CATEGORY_LABELS
    labels = {**{c: PG_CATEGORY_LABELS.get(c, c) for c in cats if c not in labels}, **labels}
    cols = []
    for c in sec["columns"]:
        n = c["name"]
        if n == "nep_category":
            c["options"], c["option_labels"] = cats, labels
        elif n in ("l", "t", "p", "e", "credits"):
            # asked by the law_courses rule: a No Credit course may leave them empty
            c["required"], c["starred"] = False, True
            if n == "p":
                c["help"] = "Practical hours, in 2s: 2 hours make 1 credit"
            elif n == "e":
                c["help"] = "Experiential hours, in 3s: 3 hours make 1 credit"
        elif n in ("cia", "ese"):
            c["required"] = False
            c.pop("max", None)
            c.pop("sums_with", None)
            c["help"] = "Any marks, or empty"
        elif n == "total_marks":
            c = {"name": n, "label": "Total marks", "type": "readonly", "calc": "total", "help": "CA + ESE, worked out"}
        cols.append(c)
        if n == "course_title":
            cols.append({"name": "_spec", "label": "Specialisation", "type": "readonly", "calc": "spec",
                         "help": "Common to all students, or a course for each specialisation"})
        elif n == "credits":
            cols += [{"name": "_week", "label": "Hrs / Week", "type": "readonly", "calc": "week",
                      "help": "L + T + P + E, worked out"},
                     {"name": "_sem", "label": "Hrs / Sem", "type": "readonly", "calc": "sem",
                      "help": f"Hours a week × {TEACHING_WEEKS} weeks, worked out"},
                     {"name": "_check", "label": "Check", "type": "readonly", "calc": "check",
                      "help": "Do the hours make the credits? L 1, T 1, P ½, E ⅓"}]
    sec["columns"] = cols
    sec["rules"] = [r for r in sec.get("rules", []) if r not in ("marks_add_up", "credit_marks_ratio")] + ["law_courses"]
    sec["help"] = ("One row per course. DSE is the Honours specialisation and is optional: one DSE row holds a course "
                   "for each specialisation (→ Courses) and its credits count once. Choose No Credit for a course "
                   "that carries none. CA and ESE can be any marks, or empty.")


# ---------------------------------------------------------------------------
# the LL.M. courses of the sheet
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _sheet():
    return json.loads((Path(__file__).parent / "data" / "llm_matrix.json").read_text(encoding="utf-8"))


def programme_specs(name) -> list:
    """The specialisations an LL.M. offers, from its name (the grouped one: all four)."""
    low = _txt(name).lower()
    return [x[0] for x in SPECIALISATIONS if x[2] in low] or [x[0] for x in SPECIALISATIONS]


def fill_data(name) -> dict:
    """"Fill from the LL.M. matrix": the sheet's courses this programme offers
    (the common ones, and its own specialisations'), and the POs."""
    specs = programme_specs(name)
    full = {short: fn for short, fn, _ in SPECIALISATIONS}
    cat = {"Core": "Generic Core", "SEC": SEC, "Research Projects / Dissertation": PG_RESEARCH}
    sheet = _sheet()
    cols = [p["k"] for p in sheet["po"]]
    return {"specs": [full[x] for x in specs],
            "po": [f"{p['t']}: {p['s']}" for p in sheet["po"]],
            "courses": [{"code": c["code"], "title": c["title"], "semester": c["sem"],
                         "dse": c["cat"] if c["cat"].startswith("DSE") else "",
                         "category": cat.get(c["cat"], PG_ELECTIVE), "spec": full.get(c["spec"], ""),
                         **{k: c[k] for k in ("l", "t", "p", "e")}, "credits": c["cr"], "cia": c["ca"], "ese": c["ese"],
                         "po_map": dict(zip(cols, c["po"]))}
                        for c in sheet["courses"] if c["spec"] in specs or c["spec"] == "Common"]}


# ---------------------------------------------------------------------------
# the PO mapping
# ---------------------------------------------------------------------------

def po_columns(data) -> list:
    """[("PO1", its words)] — each programme outcome that is described."""
    prof = (data or {}).get("profile")
    items = outcome_items((prof or {}).get("programme_outcomes") if isinstance(prof, dict) else None)
    return [(f"PO{i}", t) for i, t in enumerate(items, 1) if t]


def mapped_courses(data, pg) -> list:
    """[(the row that keeps its po_map, specialisation)]: every course entered,
    in the structure's order — an empty DSE has none."""
    out = []
    kids = _rows(data, "minors")
    for r in _rows(data, "semester_structure"):
        if is_dse(r, pg):
            sid = _txt(r.get("slot_id"))
            out += [(k, _txt(k.get("minor_title"))) for k in kids
                    if sid and _txt(k.get("slot_id")) == sid and (_txt(k.get("course_title")) or _txt(k.get("course_code")))]
        elif _txt(r.get("course_title")) or _txt(r.get("course_code")):
            out.append((r, ""))
    return out


def level(row, po) -> str:
    v = (row.get("po_map") or {}).get(po) if isinstance(row.get("po_map"), dict) else ""
    return v if v in LEVELS else ""


def po_gaps(data, pg) -> list:
    """What the PO mapping still needs: one line a course."""
    cols = [k for k, _ in po_columns(data)]
    out = []
    for r, _spec in mapped_courses(data, pg):
        left = [k for k in cols if not level(r, k)]
        if left:
            name = _txt(r.get("course_code")) or _txt(r.get("course_title"))
            out.append(f"PO mapping: choose H, M, L or – for {name} "
                       + (f"({', '.join(left)})." if len(left) < len(cols) else "(every PO)."))
    return out


# ---------------------------------------------------------------------------
# the tables, for the report, Word, Excel, PDF and ZIP
# ---------------------------------------------------------------------------

ROMAN = ["", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]


def matrix(data, pg) -> dict:
    """Everything the sheet shows, worked out from a saved Curriculum."""
    data = rows_ready(data or {})
    w = U.DEFAULT_OTHER_RULES["credit_from_hours"]
    kids_of = {}
    for k in _rows(data, "minors"):
        if _txt(k.get("course_title")) or _txt(k.get("course_code")):
            kids_of.setdefault(_txt(k.get("slot_id")), []).append(k)
    details = data.get("details") if isinstance(data.get("details"), dict) else {}
    names = [_txt(x) for x in (details.get("minor_streams") or []) if _txt(x)] \
        if isinstance(details.get("minor_streams"), list) else []
    short = {**(PG_SHORT if pg else {}), **FLOW_SHORT, **(PG_SHORT if pg else {})}   # the LL.M.'s own order first
    sems, lines, dse_no = {}, [], 0
    for r in _rows(data, "semester_structure"):
        sem = _num(r.get("semester"))
        if sem is None:
            continue
        cat, dse = r.get("nep_category") or "", is_dse(r, pg)
        hours = [_num(r.get(x)) for x in ("l", "t", "p", "e")]
        week = sum(h or 0 for h in hours) if any(h is not None for h in hours) else None
        credits = _num(r.get("credits"))
        nc = cat in NO_CREDIT
        due = sum((h or 0) * w[n] for h, n in zip(hours, ("lecture", "tutorial", "practical", "experiential")))
        line = {"sem": sem, "category": cat, "label": "No Credit" if nc else short.get(cat, cat),
                "code": _txt(r.get("course_code")), "title": _txt(r.get("course_title")), "dse": dse, "no_credit": nc,
                "l": hours[0], "t": hours[1], "p": hours[2], "e": hours[3], "credits": credits, "week": week,
                "hours": None if week is None else week * TEACHING_WEEKS,
                "check": None if nc or credits is None or week is None else abs(due - credits) < 0.01,
                "ca": _num(r.get("cia")), "ese": _num(r.get("ese")), "total": _num(r.get("total_marks")), "kids": []}
        if dse:
            dse_no += 1
            line["title"] = f"DSE {dse_no}"
            line["kids"] = [{"code": _txt(k.get("course_code")), "title": _txt(k.get("course_title")),
                             "spec": _txt(k.get("minor_title")), "short": spec_short(k.get("minor_title"))
                             if _txt(k.get("minor_title")) else "Common"} for k in kids_of.get(_txt(r.get("slot_id")), [])]
            for k in line["kids"]:
                if k["spec"] and k["spec"] not in names:
                    names.append(k["spec"])
        lines.append(line)
        sems.setdefault(sem, []).append(line)
    total = lambda ls, k: sum(x[k] or 0 for x in ls)
    # the categories in use, in their order, and No Credit as a count
    cats = [c for c in short if any(x["category"] == c for x in lines)]
    cats += sorted({x["category"] for x in lines} - set(cats) - set(NO_CREDIT) - {""})
    by_cat = lambda ls: [sum(x["credits"] or 0 for x in ls if x["category"] == c) for c in cats]
    count = lambda ls: sum(1 for x in ls if x["no_credit"])
    # one student's hours and credits: the common courses and that specialisation's
    takes = lambda x, n: not x["kids"] or any(k["spec"] in (n, "") for k in x["kids"])
    specs = [{"name": n, "short": spec_short(n), "hours": total([x for x in lines if takes(x, n)], "hours"),
              "credits": total([x for x in lines if takes(x, n)], "credits")} for n in names]
    pos = po_columns(data)
    courses = [{"code": _txt(r.get("course_code")), "title": _txt(r.get("course_title")), "spec": spec,
                "short": spec_short(spec) if spec else "Common", "levels": [level(r, k) for k, _ in pos]}
               for r, spec in mapped_courses(data, pg)]
    return {"semesters": [{"sem": s, "roman": ROMAN[s] if isinstance(s, int) and 0 < s <= 10 else str(s), "lines": ls,
                           **{k: total(ls, k) for k in ("credits", "week", "hours", "total")}}
                          for s, ls in sorted(sems.items())],
            "courses": len(lines), "credits": total(lines, "credits"),
            "by_category": {"heads": [short.get(c, c) for c in cats],
                            "rows": [{"sem": s, "values": by_cat(ls), "no_credit": count(ls), "credits": total(ls, "credits")}
                                     for s, ls in sorted(sems.items())],
                            "total": {"values": by_cat(lines), "no_credit": count(lines), "credits": total(lines, "credits")}},
            "specs": specs,
            "po": {"cols": pos, "rows": courses,
                   "counts": [(LEVEL_NAMES[v], [sum(1 for c in courses if c["levels"][i] == v) for i in range(len(pos))])
                              for v in LEVELS]} if pos and any(any(c["levels"]) for c in courses) else None}
