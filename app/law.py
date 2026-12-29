"""Law only: the Curriculum as the School of Law's own Course Matrix lays it
out (LL.M. and LL.B.).

- one DSE row (the Honours specialisation, optional) with a course for each
  specialisation; its credits count once
- a No Credit category; CA and ESE are any marks, or none, and the total is
  worked out from them
- the total marks (CA + ESE), worked out; no hours columns (the Office took them out)
- each course mapped to the programme outcomes: H, M, L or –
- Optional and Honours, in every batch: rows Optional 1, Honours 1 … whose
  courses are in a pop-up (`choice_courses`, as the School of Sciences'); L-T-P-E,
  credits and marks are the row's and count once, and a row may stay empty
- the LL.B.s (B.A. LL.B., B.B.A. LL.B., LL.B.) follow the B.A. LL.B. Course Matrix
  in every batch (`ug_structure`): its columns and categories alone, a Course
  Type, and a stream for each Honours course; what was saved before stays

`is_law` is the one place that decides which department it is. Allied
Healthcare and every other department are not touched by anything here; Law's
own earlier batches go through `law_choice`."""

import copy
import json
import re
import uuid
from functools import lru_cache
from pathlib import Path

from .schema import (CATEGORY_LABELS, DSE, FLOW_LABELS, FLOW_SHORT, LAW_CHOICE, LAW_CORE, PG_ELECTIVE,
                     PG_NON_CREDIT, PG_RESEARCH, is_flow, is_pg, outcome_items)
from .sos import SECTION, choice_rows, courses_of, is_choice

SEC = "Skill Enhancement Courses (SEC)"
NO_CREDIT_UG = "Mandatory Non-Credit Course"
NO_CREDIT = (NO_CREDIT_UG, PG_NON_CREDIT)
DSE_LABEL = "DSE — Honours specialisation"
ONE_YEAR = "PG - 1 Year"
CHOICE = {c: c for c in LAW_CHOICE}          # the pop-up categories, by the name of their rows


def _after(names, key, extra=LAW_CHOICE):
    """The list (or the dict's keys) with Optional and Honours after `key`."""
    out = [x for x in names if x not in extra]
    at = out.index(key) + 1 if key in out else len(out)
    return out[:at] + list(extra) + out[at:]


# the LL.M.: the sheet's own categories, each kept as the PG category it is
PG_LABELS = {"Generic Core": "Core", PG_ELECTIVE: DSE_LABEL, SEC: "SEC — Skill Enhancement Course",
             PG_RESEARCH: "Research Projects / Dissertation", PG_NON_CREDIT: "No Credit"}
PG_SHORT = {"Generic Core": "Core", "Specialisation Core": "Specialisation Core", PG_ELECTIVE: "DSE",
            "Open Elective": "Open Elective", SEC: "SEC", PG_RESEARCH: "Research / Dissertation"}
CORE, AEC, INTERNSHIP = "Major (Core)", "Ability Enhancement Courses (AEC)", "Summer Internship"
# the B.A. LL.B. Course Matrix's own categories; an older one is offered only where a row has it
UG_NAMES = {CORE: "Core (Law)", **{c: c for c in LAW_CORE}, AEC: "AEC", SEC: "SEC", INTERNSHIP: "Internship",
            **CHOICE, NO_CREDIT_UG: "No Credit"}
UG_LABELS = {**CATEGORY_LABELS, **FLOW_LABELS, DSE: DSE_LABEL, **UG_NAMES}
PG_LABELS = {c: {**PG_LABELS, **CHOICE}[c] for c in _after(PG_LABELS, PG_ELECTIVE)}
PG_SHORT = {c: {**PG_SHORT, **CHOICE}[c] for c in _after(PG_SHORT, PG_ELECTIVE)}
UG_SHORT = {**{c: n for c, n in UG_NAMES.items() if c != NO_CREDIT_UG},
            **{c: n for c, n in FLOW_SHORT.items() if c not in UG_NAMES}}

NON_CREDIT_TYPE = "Non Credit (C.C)"
COURSE_TYPES = ["Theory", "Practical", "Clinical", NON_CREDIT_TYPE]
# the four streams the Honours courses run in, and their short names
STREAMS = {"IPR": "IPR", "Public / Constitutional Law": "Public", "Criminal Law": "Criminal",
           "Corporate / Business Law": "Corporate"}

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


def stream_short(name) -> str:
    return STREAMS.get(_txt(name)) or spec_short(name) if _txt(name) else "Common"


def second_core(programme):
    """Core (BA) for B.A. LL.B., Core (BBA) for B.B.A. LL.B., None for LL.B."""
    name = " ".join(_txt((programme or {}).get(k)) for k in ("programme_name", "programme_code"))
    if re.search(r"business\s+administration|\bB\.?\s?B\.?\s?A\b|\bBBALLB", name, re.I):
        return LAW_CORE[1]
    return LAW_CORE[0] if re.search(r"bachelor\s+of\s+arts|\bB\.?\s?A\b|\bBALLB", name, re.I) else None


def no_credit(row) -> bool:
    """A course that carries no credits: No Credit as its category, or Non
    Credit as its Course Type (lawNoCredit in stage.js; change both together)."""
    return row.get("nep_category") in NO_CREDIT or _txt(row.get("course_type")) == NON_CREDIT_TYPE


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
            if no_credit(r):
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
        cats, labels = ug_categories(programme, used), dict(UG_LABELS)
    s["law"] = {"dse": dse_category(pg), "no_credit": PG_NON_CREDIT if pg else NO_CREDIT_UG, "ug": not pg,
                "short": {**{full: short for short, full, _ in SPECIALISATIONS}, **({} if pg else STREAMS)},
                "columns": [[c, n] for c, n in (PG_SHORT if pg else UG_SHORT).items()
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
            sec["help"] = "Worked out from the programme structure. A DSE, Optional or Honours row counts its credits once."
        sections.append(sec)
        if key == "semester_structure":
            sections.append({
                "key": "po_mapping", "title": "PO mapping of the courses", "type": "law_po", "rules": ["law_po_map"],
                "help": "For each course, how strongly it meets each programme outcome: H high, M medium, L low, "
                        "– no mapping. The columns are the POs under 1.A."})
    s["sections"] = sections
    if pg:
        s["law"]["fill"] = {**fill_data((programme or {}).get("programme_name")), "name": "LL.M. matrix"}
    else:
        s = ug_structure(s, data, programme)
        if second_core(programme) == LAW_CORE[0]:
            s["law"]["fill"] = {**fill_data_ug(), "name": "B.A. LL.B. matrix"}
    return law_choice(s)


def ug_categories(programme, used=()) -> list:
    """The categories a row of the LL.B. offers: the sheet's, and any other a
    row was saved with before."""
    own = second_core(programme)
    cats = [c for c in UG_NAMES if c not in LAW_CORE or c == own]
    return cats + sorted(c for c in used if c and c not in cats)


def ug_structure(stage, data=None, programme=None):
    """An LL.B.'s structure (the current batch's, or an earlier batch's course
    list) with the columns of the B.A. LL.B. Course Matrix, in its order. The
    DSE of the current batch, and the Minors of an earlier one, stay only
    where the department has used them."""
    source = "semester_structure" if stage.get("key") == "prog_curriculum" else "batch_courses"
    used = {_txt(r.get("nep_category")) for r in _rows(data, source)}
    pops = (stage.get("slots") or {}).get("category")
    keep = pops in used or any(_txt(k.get("course_title")) or _txt(k.get("course_code")) for k in _rows(data, "minors"))
    details = (data or {}).get("details") if isinstance((data or {}).get("details"), dict) else {}
    named = details.get("minor_streams") if isinstance(details.get("minor_streams"), list) else []
    if not keep:
        stage.pop("slots", None)
        stage["sections"] = [sec for sec in stage["sections"] if sec["key"] != "minors"]
    for sec in stage["sections"]:
        if sec["key"] == "details" and not keep and not any(_txt(x) for x in named):
            sec["fields"] = [f for f in sec.get("fields") or [] if f.get("name") != "minor_streams"]
        if sec["key"] != source:
            continue
        cols = {c["name"]: c for c in sec["columns"]}
        cols["nep_category"].update(options=ug_categories(programme, used), option_labels=dict(UG_LABELS), label="Category")
        cols["course_type"] = {"name": "course_type", "label": "Course type", "type": "select", "options": COURSE_TYPES,
                               "help": "As in the Course Matrix. Non Credit (C.C): the course carries no credits"}
        first = ["course_code", "course_title", "nep_category", "course_type", *(["_spec"] if keep and "_spec" in cols else []),
                 "semester", "cia", "ese", "l", "t", "p", "e", "credits"]
        gone = {"_spec", "total_marks"} if source == "semester_structure" else set()
        sec["columns"] = [cols[n] for n in first if n in cols] + [c for n, c in cols.items() if n not in first and n not in gone]
        if source == "semester_structure":
            sec["help"] = ("One row per course, as the Course Matrix has it. Optional and Honours rows (Optional 1, Honours 1 …) "
                           "list their courses in a pop-up (→ Courses); a student takes one, so the credits count once. "
                           "A Non Credit course carries none. CA and ESE can be any marks, or empty.")
    return stage


def law_choice(stage, data=None, programme=None):
    """Optional and Honours in a Curriculum form of Law: the current batch's
    (through law_stage) or an earlier batch's, which in an LL.B. also takes the
    Course Matrix's structure. The page and the checks both use this."""
    current = (stage or {}).get("key") == "prog_curriculum"
    source = "semester_structure" if current else "batch_courses"
    keys = [sec["key"] for sec in (stage or {}).get("sections") or []]
    if source not in keys or SECTION in keys:
        return stage
    s = copy.deepcopy(stage)
    pg = s.get("level") == "PG" if current else is_pg((programme or {}).get("degree_level"))
    if not pg and not current:
        s = ug_structure(s, data, programme)
        keys = [sec["key"] for sec in s["sections"]]
    for c in s["sections"][keys.index(source)]["columns"]:
        if c["name"] == "nep_category" and pg:
            had = list(c["options"])
            c["options"] = _after(had, next((x for x in (dse_category(pg and current), "Major (Core)") if x in had), ""))
            c["option_labels"] = {**(c.get("option_labels") or {}), **CHOICE}
    at = keys.index("minors") if "minors" in keys else keys.index(source)
    s["sections"].insert(at + 1, {
        "key": SECTION, "type": "table", "min_rows": 0, "rules": ["choice_courses"],
        "title": f"Optional and Honours courses · Annexure {'II' if 'minors' in keys else 'I'}"
                 + ("" if current else f" · Batch of {stage.get('batch')}"),
        "help": "Optional. Filled from the pop-ups (→ Courses) of the course list above.",
        "columns": [
            {"name": "slot", "label": "Row", "type": "readonly"},
            {"name": "semester", "label": "Semester", "type": "readonly"},
            {"name": "course_code", "label": "Course code", "type": "text",
             "pattern": "^[A-Za-z0-9][A-Za-z0-9 /\\-.]{1,60}$"},
            {"name": "course_title", "label": "Course title", "type": "text", "required": True}]})
    s["choice"] = {"labels": CHOICE, "section": SECTION, "from": source, "tracks": False, "hours": False}
    if not pg:
        s["choice"].update(streams=[[n, s_] for n, s_ in STREAMS.items()], streams_for="Honours")
        s["sections"][at + 1]["columns"].append(
            {"name": "stream", "label": "Stream", "type": "text", "help": "The stream an Honours course runs in"})
    if not current:
        sec = s["sections"][keys.index(source)]
        sec["help"] = (sec.get("help") or "") + (" For Optional and Honours, the courses are entered in the pop-up "
                                                 "(→ Courses); a student takes one, so the row's credits count once.")
    return s


def with_courses(data, key="semester_structure") -> dict:
    """For Word: each Optional and Honours row with its courses ("kids")."""
    rows = []
    for r in _rows(data, key):
        kids = courses_of(data, r.get("slot_id")) if is_choice(r, CHOICE) else []
        rows.append({**r, "kids": kids} if kids else r)
    return {**data, key: rows} if isinstance(data, dict) else data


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
    sec["columns"] = cols
    sec["rules"] = [r for r in sec.get("rules", []) if r not in ("marks_add_up", "credit_marks_ratio")] + ["law_courses"]
    sec["help"] = ("One row per course. DSE is the Honours specialisation and is optional: one DSE row holds a course "
                   "for each specialisation (→ Courses) and its credits count once. Optional and Honours rows "
                   "(Optional 1, Honours 1 …) list their courses the same way. Choose No Credit for a course "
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
    (the common ones, and its own specialisations'). Its POs and PO mapping
    are not filled: the department types them (the Office, December 2026)."""
    specs = programme_specs(name)
    full = {short: fn for short, fn, _ in SPECIALISATIONS}
    cat = {"Core": "Generic Core", "SEC": SEC, "Research Projects / Dissertation": PG_RESEARCH}
    return {"specs": [full[x] for x in specs],
            "courses": [{"code": c["code"], "title": c["title"], "semester": c["sem"],
                         "dse": c["cat"] if c["cat"].startswith("DSE") else "",
                         "category": cat.get(c["cat"], PG_ELECTIVE), "spec": full.get(c["spec"], ""),
                         **{k: c[k] for k in ("l", "t", "p", "e")}, "credits": c["cr"], "cia": c["ca"], "ese": c["ese"]}
                        for c in _sheet()["courses"] if c["spec"] in specs or c["spec"] == "Common"]}


def fill_curriculum(data, name) -> dict:
    """An LL.M.'s Curriculum with the sheet's courses, as the button fills them
    (lawFill in stage.js; change both together): what is typed stays, a course
    not in the list is added, only empty boxes are filled, and no PO is."""
    from .schema import course_category
    f = fill_data(name)
    data = copy.deepcopy(data) if isinstance(data, dict) else {}
    blank = lambda v: v is None or v == ""
    rows = [r for r in _rows(data, "semester_structure")
            if any(_txt(r.get(k)) for k in ("course_title", "course_code", "nep_category"))]
    kids = _rows(data, "minors")
    elsewhere = _rows(data, SECTION)                    # in an Optional or Honours pop-up
    details = data["details"] = dict(data["details"]) if isinstance(data.get("details"), dict) else {}
    have = [_txt(x) for x in details["minor_streams"] if _txt(x)] if isinstance(details.get("minor_streams"), list) else []
    details["minor_streams"] = have + [x for x in f["specs"] if x.lower() not in {h.lower() for h in have}]

    if not _txt(details.get("degree_level")):
        details["degree_level"] = default_length(data)      # the page sets it only on an empty Curriculum

    def same(r, c):
        code = _txt(r.get("course_code")).upper()
        return bool(code) and code == c["code"].upper() or _txt(r.get("course_title")).lower() == c["title"].lower()

    def bucket(r):
        cat = course_category(r.get("nep_category"), r.get("credits"), r.get("course_title"), pg=True, law=True)
        title = _txt(r.get("course_title"))
        return cat == PG_ELECTIVE and not _txt(r.get("course_code")) and (
            not title or bool(re.fullmatch(r"(DSE|Specialisation Elective|Minor|Track Specialisation)[\s-]*\d+", title, re.I)))

    def put(r, c):
        for k in ("semester", "l", "t", "p", "e", "credits"):
            if blank(r.get(k)):
                r[k] = c[k]
        if blank(r.get("cia")) and blank(r.get("ese")):
            r["cia"], r["ese"] = c["cia"], c["ese"]
        if blank(r.get("nep_category")):
            r["nep_category"] = c["category"]

    groups = {}
    for c in f["courses"]:
        if any(same(k, c) for k in elsewhere):
            continue
        r = next((x for x in rows if same(x, c)), None)
        if not c["dse"]:
            if r is None:
                r = {"course_code": c["code"], "course_title": c["title"]}
                rows.append(r)
            if blank(r.get("course_code")):
                r["course_code"] = c["code"]
            put(r, c)
            continue
        if r is not None:
            continue                                    # entered as a row of its own
        if c["dse"] not in groups:
            # this DSE's row: the one that has one of its courses, or the same one of that semester
            kin = [x for x in f["courses"] if x["dse"] == c["dse"]]
            row = next((x for x in rows if bucket(x) and _txt(x.get("slot_id")) and any(
                _txt(k.get("slot_id")) == _txt(x["slot_id"]) and any(same(k, y) for y in kin) for k in kids)), None)
            if row is None:
                nth = len({x["dse"] for x in f["courses"] if x["dse"] and x["semester"] == c["semester"] and x["dse"] < c["dse"]})
                here = [x for x in rows if bucket(x) and _num(x.get("semester")) == c["semester"]]
                row = here[nth] if nth < len(here) else None
            if row is None:
                row = {"nep_category": PG_ELECTIVE}
                rows.append(row)
            if not _txt(row.get("slot_id")):
                row["slot_id"] = "s" + uuid.uuid4().hex[:8]
            put(row, c)
            groups[c["dse"]] = row
        sid = groups[c["dse"]]["slot_id"]
        mine = [k for k in kids if k.get("slot_id") == sid]
        if any(same(k, c) or _txt(k.get("minor_title")).lower() == c["spec"].lower() for k in mine):
            continue                                    # there already, or the department's own course
        kids.append({"minor_title": c["spec"], "course_code": c["code"], "course_title": c["title"], "slot_id": sid})
    # the names, semesters and credits the page keeps in step (syncSlots)
    for n, row in enumerate([r for r in rows if bucket(r)], 1):
        row.update(course_title=f"DSE {n}", course_code="")
        for k in kids:
            if _txt(row.get("slot_id")) and k.get("slot_id") == row["slot_id"]:
                k.update(slot=f"DSE {n}", semester=row.get("semester"), credits=row.get("credits"))
    data["semester_structure"], data["minors"] = rows, kids
    return rows_ready(data)


@lru_cache(maxsize=1)
def _sheet_ug():
    return json.loads((Path(__file__).parent / "data" / "ballb_matrix.json").read_text(encoding="utf-8"))


def fill_data_ug(semesters=None) -> dict:
    """The B.A. LL.B. sheet's courses (all ten semesters, or an earlier batch's
    own). "group": the Optional or Honours row a course is offered in; "twice":
    a title the sheet has in two semesters, each a course of its own."""
    cat = {"CORE (LAW)": CORE, "CORE (BA)": LAW_CORE[0], "AEC": AEC, "SEC": SEC, "Internship": INTERNSHIP, **CHOICE}
    courses = _sheet_ug()["courses"]
    titles = [c["title"] for c in courses]
    return {"courses": [{"code": c["code"], "title": c["title"], "semester": c["sem"], "category": cat[c["cat"]],
                         "group": c["group"], "type": c["type"], "stream": c["stream"], "twice": titles.count(c["title"]) > 1,
                         **{k: c[k] for k in ("l", "t", "p", "e")}, "credits": c["cr"], "cia": c["ca"], "ese": c["ese"]}
                        for c in courses if not semesters or c["sem"] in semesters]}


def fill_curriculum_ug(data, semesters=None, key="semester_structure") -> dict:
    """A B.A. LL.B.'s Curriculum (or an earlier batch's course list, with
    key="batch_courses") with the sheet's courses, as the button fills them
    (lawFillUg in stage.js; change both together): what is typed stays, a course
    not in the list is added, only empty boxes are filled, and no PO is."""
    data = copy.deepcopy(data) if isinstance(data, dict) else {}
    blank = lambda v: v is None or v == ""
    rows = [r for r in _rows(data, key) if any(_txt(r.get(k)) for k in ("course_title", "course_code", "nep_category"))]
    kids = _rows(data, SECTION)
    courses = fill_data_ug(semesters)["courses"]

    def same(r, c):
        code, sem = _txt(r.get("course_code")).upper(), _num(r.get("semester"))
        if code and code == c["code"].upper():
            return True
        return re.sub(r"\s+", " ", _txt(r.get("course_title"))).lower() == c["title"].lower() \
            and (not c["twice"] or sem in (None, c["semester"]))

    def put(r, c):
        for k in ("semester", "l", "t", "p", "e", "credits"):
            if blank(r.get(k)):
                r[k] = c[k]
        if blank(r.get("cia")) and blank(r.get("ese")):
            r["cia"], r["ese"] = c["cia"], c["ese"]
        if blank(r.get("nep_category")):
            r["nep_category"] = c["category"]
        if blank(r.get("course_type")):
            r["course_type"] = c["type"]

    groups = {}
    for c in courses:
        if any(same(k, c) for k in _rows(data, "minors")):
            continue                                    # in a pop-up of the older form
        r = next((x for x in rows if same(x, c)), None)
        if not c["group"]:
            if any(same(k, c) for k in kids):
                continue
            if r is None:
                r = {"course_code": c["code"], "course_title": c["title"]}
                rows.append(r)
            if blank(r.get("course_code")):
                r["course_code"] = c["code"]
            put(r, c)
            continue
        if r is not None:
            continue                                    # entered as a row of its own
        if c["group"] not in groups:
            # this group's row: the one that has one of its courses, or the same one of that semester
            kin = [x for x in courses if x["group"] == c["group"]]
            pops = [x for x in rows if x.get("nep_category") == c["category"] and is_choice(x, CHOICE)]
            row = next((x for x in pops if _txt(x.get("slot_id")) and any(
                _txt(k.get("slot_id")) == _txt(x["slot_id"]) and any(same(k, y) for y in kin) for k in kids)), None)
            if row is None:
                nth = len({x["group"] for x in courses if x["category"] == c["category"] and x["semester"] == c["semester"]
                           and x["group"] < c["group"]})
                here = [x for x in pops if _num(x.get("semester")) == c["semester"]]
                row = here[nth] if nth < len(here) else None
            if row is None:
                row = {"nep_category": c["category"]}
                rows.append(row)
            if not _txt(row.get("slot_id")):
                row["slot_id"] = "c" + uuid.uuid4().hex[:8]
            put(row, c)
            groups[c["group"]] = row
        sid = groups[c["group"]]["slot_id"]
        if any(same(k, c) for k in kids) or (c["stream"] and any(
                k.get("slot_id") == sid and _txt(k.get("stream")).lower() == c["stream"].lower() for k in kids)):
            continue                                    # there already, or the department's own course
        kids.append({"course_code": c["code"], "course_title": c["title"], "stream": c["stream"], "slot_id": sid})
    # the names and semesters the page keeps in step (syncChoice)
    for sid, label, row in choice_rows(rows, CHOICE):
        row.update(course_title=label, course_code="")
        for k in kids:
            if sid and k.get("slot_id") == sid:
                k.update(slot=label, semester=row.get("semester"))
    if key == "batch_courses":
        for r in rows:
            if blank(r.get("total_marks")) and not blank(r.get("cia")) and not blank(r.get("ese")):
                r["total_marks"] = r["cia"] + r["ese"] if all(isinstance(r[k], (int, float)) for k in ("cia", "ese")) else ""
    data[key], data[SECTION] = rows, kids
    return rows_ready(data)


FILL_BACKUP = "law_fill_backup"


def _to_fill(p, dept):
    """[(stage, its mark, what fills it)] for a programme of Law: an LL.M.'s
    current batch; the B.A. LL.B.'s, and its earlier batches' own semesters."""
    code, name = p["programme_code"], p.get("programme_name")
    if is_pg(p.get("degree_level")):
        return [("prog_curriculum", code, lambda data: fill_curriculum(data, name))] \
            if re.search(r"\bLL\.?\s?M\b|master of laws?\b", _txt(name), re.I) else []
    from .schema import is_law_ug
    if not is_law_ug(p) or second_core(p) != LAW_CORE[0]:
        return []
    from .workflow import programme_batches
    return [("prog_curriculum", code, fill_curriculum_ug)] + [
        (b["key"], f"{code}:{b['key']}", lambda data, sems=tuple(b["semesters"]): fill_curriculum_ug(data, sems, "batch_courses"))
        for b in programme_batches(p, None, dept) if b["semesters"]]


def fill_law(d):
    """The sheets' courses put into each LL.M. and the B.A. LL.B. of the
    Department of Law, once a programme and batch (settings.law_filled), as the
    portal starts: a draft for the department to change. What is submitted is
    left as it is. A copy of what was there is kept in the collection law_fill_backup."""
    from .db import now
    from .workflow import get_or_create_submission, programmes_of
    year = (d.settings.find_one({"_id": "app"}) or {}).get("academic_year")
    for dept in d.departments.find({"test": {"$ne": True}, "active": {"$ne": False}}):
        if not year or not is_law(dept):
            continue
        sub = get_or_create_submission(dept["dept_code"], year)
        for p in programmes_of(sub, dept):
            code = p["programme_code"]
            if not p.get("law") or "." in code or code.startswith("$"):
                continue
            for stage, mark, fill in _to_fill(p, dept):
                key = f"{dept['dept_code']}:{mark}"
                if not d.settings.update_one({"_id": "app", "law_filled": {"$ne": key}},
                                             {"$addToSet": {"law_filled": key}}).modified_count:
                    continue                            # done before, or by another worker
                try:
                    _fill_one(d, sub["_id"], f"programmes.{code}.{stage}", fill, key, now)
                except Exception:
                    d.settings.update_one({"_id": "app"}, {"$pull": {"law_filled": key}})      # the next start tries again
                    raise


def _fill_one(d, sub_id, path, fill, key, now):
    _, code, stage = path.split(".")
    for _ in range(20):
        sub = d.submissions.find_one({"_id": sub_id}) or {}
        state = ((sub.get("programmes") or {}).get(code) or {}).get(stage) or {}
        if sub.get("status") == "sealed" or state.get("status") == "submitted":
            return
        d[FILL_BACKUP].update_one({"_id": key}, {"$set": {"state": state, "at": now()}}, upsert=True)
        t = now()
        # read again when the department saved it in between
        if d.submissions.update_one({"_id": sub_id, f"{path}.updated_at": state.get("updated_at"),
                                     f"{path}.status": state.get("status")},
                                    {"$set": {f"{path}.data": fill(state.get("data")),
                                              f"{path}.status": state.get("status") or "draft", f"{path}.updated_at": t}}).matched_count:
            return
    raise RuntimeError(f"{key}: the Curriculum kept changing while it was filled")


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
    in the structure's order — an empty DSE, Optional or Honours row has none."""
    out = []
    kids = _rows(data, "minors")
    for r in _rows(data, "semester_structure"):
        if is_dse(r, pg):
            sid = _txt(r.get("slot_id"))
            out += [(k, _txt(k.get("minor_title"))) for k in kids
                    if sid and _txt(k.get("slot_id")) == sid and (_txt(k.get("course_title")) or _txt(k.get("course_code")))]
        elif is_choice(r, CHOICE):
            out += [(k, _txt(k.get("stream"))) for k in courses_of(data, r.get("slot_id"))
                    if _txt(k.get("course_title")) or _txt(k.get("course_code"))]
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
    """Everything the sheet shows, worked out from a saved Curriculum. "ug":
    an LL.B., laid out as the B.A. LL.B. Course Matrix (its columns, and the
    number of courses beside each category's credits)."""
    data = rows_ready(data or {})
    kids_of = {}
    for k in _rows(data, "minors"):
        if _txt(k.get("course_title")) or _txt(k.get("course_code")):
            kids_of.setdefault(_txt(k.get("slot_id")), []).append(k)
    details = data.get("details") if isinstance(data.get("details"), dict) else {}
    names = [_txt(x) for x in (details.get("minor_streams") or []) if _txt(x)] \
        if isinstance(details.get("minor_streams"), list) else []
    short = {**(PG_SHORT if pg else {}), **UG_SHORT, **(PG_SHORT if pg else {})}   # the LL.M.'s own order first
    sems, lines, dse_no = {}, [], 0
    popups = {sid: label for sid, label, _ in choice_rows(_rows(data, "semester_structure"), CHOICE)}
    for r in _rows(data, "semester_structure"):
        sem = _num(r.get("semester"))
        if sem is None:
            continue
        cat, dse = r.get("nep_category") or "", is_dse(r, pg)
        credits = _num(r.get("credits"))
        nc = no_credit(r)
        line = {"sem": sem, "category": cat, "label": "No Credit" if cat in NO_CREDIT else short.get(cat, cat),
                "type": _txt(r.get("course_type")),
                "code": _txt(r.get("course_code")), "title": _txt(r.get("course_title")), "dse": dse, "no_credit": nc,
                **{x: _num(r.get(x)) for x in ("l", "t", "p", "e")}, "credits": credits,
                "ca": _num(r.get("cia")), "ese": _num(r.get("ese")), "total": _num(r.get("total_marks")), "kids": [], "note": ""}
        if is_choice(r, CHOICE):
            # Optional 1, Honours 1 …: a student takes one of its courses
            line.update(dse=True, title=popups.get(_txt(r.get("slot_id"))) or line["title"] or cat)
            line["kids"] = [{"code": _txt(k.get("course_code")), "title": _txt(k.get("course_title")),
                             "spec": _txt(k.get("stream")), "short": stream_short(k.get("stream"))} for k in courses_of(data, r.get("slot_id"))]
            line["note"] = "choose one course" if len(line["kids"]) > 1 else "" if line["kids"] else "may stay empty"
        if dse:
            dse_no += 1
            line["title"] = f"DSE {dse_no}"
            line["kids"] = [{"code": _txt(k.get("course_code")), "title": _txt(k.get("course_title")),
                             "spec": _txt(k.get("minor_title")), "short": spec_short(k.get("minor_title"))
                             if _txt(k.get("minor_title")) else "Common"} for k in kids_of.get(_txt(r.get("slot_id")), [])]
            for k in line["kids"]:
                if k["spec"] and k["spec"] not in names:
                    names.append(k["spec"])
            line["note"] = "a course for each specialisation" if line["kids"] else "Honours specialisation (optional)"
        lines.append(line)
        sems.setdefault(sem, []).append(line)
    total = lambda ls, k: sum(x[k] or 0 for x in ls)
    # the categories in use, in their order, and No Credit as a count
    cats = [c for c in short if any(x["category"] == c for x in lines)]
    cats += sorted({x["category"] for x in lines} - set(cats) - set(NO_CREDIT) - {""})
    if not pg:
        cats += [c for c in NO_CREDIT if any(x["category"] == c for x in lines)]
        short[NO_CREDIT_UG] = short[PG_NON_CREDIT] = "No Credit"
    by_cat = lambda ls: [sum(x["credits"] or 0 for x in ls if x["category"] == c) for c in cats]
    count = lambda ls: sum(1 for x in ls if x["no_credit"])
    how_many = lambda ls: [sum(1 for x in ls if x["category"] == c) for c in cats]
    # one student's credits: the common courses and that specialisation's
    takes = lambda x, n: not x["kids"] or x["category"] in CHOICE or any(k["spec"] in (n, "") for k in x["kids"])
    specs = [{"name": n, "short": spec_short(n), "credits": total([x for x in lines if takes(x, n)], "credits")} for n in names]
    pos = po_columns(data)
    courses = [{"code": _txt(r.get("course_code")), "title": _txt(r.get("course_title")), "spec": spec,
                "short": (stream_short if _txt(r.get("stream")) else spec_short)(spec) if spec else "Common", "levels": [level(r, k) for k, _ in pos]}
               for r, spec in mapped_courses(data, pg)]
    return {"ug": not pg, "semesters": [{"sem": s, "roman": ROMAN[s] if isinstance(s, int) and 0 < s <= 10 else str(s), "lines": ls,
                           **{k: total(ls, k) for k in ("credits", "total")}}
                          for s, ls in sorted(sems.items())],
            "courses": len(lines), "credits": total(lines, "credits"),
            "by_category": {"heads": [short.get(c, c) for c in cats],
                            "rows": [{"sem": s, "values": by_cat(ls), "counts": how_many(ls), "courses": len(ls),
                                      "no_credit": count(ls), "credits": total(ls, "credits")}
                                     for s, ls in sorted(sems.items())],
                            "total": {"values": by_cat(lines), "counts": how_many(lines), "courses": len(lines),
                                      "no_credit": count(lines), "credits": total(lines, "credits")}},
            "specs": specs,
            "po": {"cols": pos, "rows": courses,
                   "counts": [(LEVEL_NAMES[v], [sum(1 for c in courses if c["levels"][i] == v) for i in range(len(pos))])
                              for v in LEVELS]} if pos and any(any(c["levels"]) for c in courses) else None}
