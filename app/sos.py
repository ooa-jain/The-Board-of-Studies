"""School of Sciences only: its UG Curriculum, as the school asked (December 2026).

- the current batch has tracks, typed by the department under Programme
  details, with streams under each; a Minor's courses sit under them
- Major (DSE), SEC (TD/PCL) and Multi-Disciplinary are "pop-up rows" in every
  batch: the row holds the semester and the category, and its courses — code,
  title, L-T-P-E, credits, CA, ESE — are typed in its pop-up (`choice_courses`)
- a student takes one course of a pop-up row, so its credits count once

`applies` is the one place that decides who gets it: a UG programme of a
School of Sciences department under the UGC rule. PG programmes, Allied
Healthcare and Sciences and every other school are not touched by anything here."""

import copy
import re

from .schema import CATEGORY_LABELS, DSE, NEP_CATEGORIES, SEC_TD, is_flow, is_pg

OPEN = "Multidisciplinary"
# the pop-up categories and what their rows are called: "Major (DSE) 1" …
CHOICE = {DSE: "Major (DSE)", SEC_TD: "SEC (TD/PCL)", OPEN: "Multi-Disciplinary"}
SECTION = "choice_courses"
HOURS = ("l", "t", "p", "e")
CARRIED = HOURS + ("credits", "cia", "ese")

def is_sos(department) -> bool:
    return str((department or {}).get("school") or "").strip().lower() == "school of sciences"


def applies(department, degree_level="") -> bool:
    return is_sos(department) and not is_pg(degree_level) and not is_flow(department)


def _txt(v):
    return str(v if v is not None else "").strip()


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return int(f) if f == int(f) else f


def _rows(data, key):
    v = (data or {}).get(key)
    return [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []


# ---------------------------------------------------------------------------
# the pop-up rows
# ---------------------------------------------------------------------------

def is_choice(row, labels=CHOICE) -> bool:
    """A row whose courses are in its pop-up — not one with a course of its own
    (typed on the row before the pop-ups, and kept as it is). `labels`: the
    pop-up categories and their names (Law has its own, app/law.py)."""
    title = _txt(row.get("course_title"))
    return row.get("nep_category") in labels and not _txt(row.get("course_code")) \
        and (not title or any(re.fullmatch(re.escape(x) + r" \d+", title) for x in labels.values()))


FIGURES = ("credits", "cia", "ese", "total_marks")


def no_credit(row) -> bool:
    """SEC (TD/PCL) in an odd semester carries no credits and no marks: its
    even semester does. The one place that decides it (noCredit in stage.js)."""
    sem = _num((row or {}).get("semester"))
    return (row or {}).get("nep_category") == SEC_TD and isinstance(sem, int) and sem % 2 == 1


def blank_figures(row) -> dict:
    """A no_credit row without its credits and marks. Those typed before are
    kept in "held", and come back when the row moves to an even semester."""
    had = {k: row[k] for k in FIGURES if row.get(k) not in (None, "")} if no_credit(row) else {}
    if not had:
        return row
    return {**row, **{k: "" for k in FIGURES}, "held": {**(row.get("held") or {}), **had}}


def choice_rows(rows, labels=CHOICE) -> list:
    """[(slot_id, "Major (DSE) 1", row)] in order, numbered in each category.
    Honours and Honours with Research list one row twice: it is counted once."""
    out, seen, n = [], set(), {}
    for r in rows or []:
        if not isinstance(r, dict) or not is_choice(r, labels):
            continue
        sid = _txt(r.get("slot_id"))
        if sid and sid in seen:
            continue
        seen.add(sid)
        cat = r["nep_category"]
        n[cat] = n.get(cat, 0) + 1
        out.append((sid, f"{labels[cat]} {n[cat]}", r))
    return out


def courses_of(data, slot_id) -> list:
    sid = _txt(slot_id)
    return [c for c in _rows(data, SECTION) if sid and _txt(c.get("slot_id")) == sid]


def with_courses(data, key="semester_structure") -> dict:
    """For the report, Word and Excel: each pop-up row with its courses
    ("kids"), and each Minor course named by its track and stream."""
    if not isinstance(data, dict):
        return data
    rows = []
    for r in _rows(data, key):
        kids = courses_of(data, r.get("slot_id")) if is_choice(r) else []
        rows.append({**r, "kids": kids} if kids else r)
    out = {**data, key: rows}
    names, minors = [], []
    slots = {_txt(r.get("slot_id")): r for r in rows if _txt(r.get("slot_id"))}
    for m in _rows(data, "minors"):
        name = stream_name(m)
        # its own L-T-P-E, else its row's
        ltpe = next((h for h in ([_txt(x.get(k)) for k in ("l", "t", "p", "e")]
                                 for x in (m, slots.get(_txt(m.get("slot_id"))) or {})) if all(h)), [])
        minors.append({**m, "minor_title": name, "ltpe": "-".join(ltpe)})
        if name and name not in names:
            names.append(name)
    if minors:
        out["minors"] = minors
    return out


# ---------------------------------------------------------------------------
# tracks and streams (the current batch)
# ---------------------------------------------------------------------------

def tracks(value) -> list:
    """details.sos_tracks as [{"name", "streams": [...]}], empty names left out."""
    out = []
    for t in value if isinstance(value, list) else []:
        if not isinstance(t, dict):
            continue
        streams = [_txt(x) for x in t.get("streams") or [] if _txt(x)] if isinstance(t.get("streams"), list) else []
        if _txt(t.get("name")) or streams:
            out.append({"name": _txt(t.get("name")), "streams": streams})
    return out


def tracks_text(data) -> str:
    """"Analytical: Organic, Inorganic; Industrial: Polymer" — for a line of the report."""
    details = data.get("details") if isinstance((data or {}).get("details"), dict) else {}
    return "; ".join(t["name"] + (": " + ", ".join(t["streams"]) if t["streams"] else "")
                     for t in tracks(details.get("sos_tracks")))


def stream_name(course) -> str:
    return " › ".join(x for x in (_txt(course.get("track_name")), _txt(course.get("minor_title"))) if x)


TRACKS_FIELD = {
    "name": "sos_tracks", "label": "Name of the tracks", "type": "sos_tracks", "wide": True, "max_items": 12,
    "help": "Type a track's name and click Add, then add the streams under it. "
            "Their courses are typed in each Minor's pop-up, in the programme structure below.",
}


# ---------------------------------------------------------------------------
# the form
# ---------------------------------------------------------------------------

def _section(batch, annexure):
    num = {"type": "integer", "required": True, "min": 0}
    return {
        "key": SECTION, "type": "table", "min_rows": 0, "rules": ["choice_courses"],
        "title": f"Major (DSE), SEC (TD/PCL) and Multi-Disciplinary courses · Annexure {annexure}"
                 + (f" · Batch of {batch}" if batch else ""),
        "help": "Filled from the pop-ups (→ Courses) of the course list above.",
        "columns": [
            {"name": "slot", "label": "Row", "type": "readonly"},
            {"name": "semester", "label": "Semester", "type": "readonly"},
            {"name": "course_code", "label": "Course code", "type": "text",
             "pattern": "^[A-Za-z0-9][A-Za-z0-9 /\\-.]{1,60}$"},
            {"name": "course_title", "label": "Course title", "type": "text", "required": True},
            {**num, "name": "l", "label": "L", "max": 10},
            {**num, "name": "t", "label": "T", "max": 10},
            {**num, "name": "p", "label": "P", "max": 20},
            {**num, "name": "e", "label": "E", "max": 20},
        ],
    }


def sos_stage(stage):
    """The Curriculum form, as the School of Sciences fills it: the current
    batch's, or an earlier batch's. The page and the checks both use this."""
    if not stage or stage.get("level") == "PG" or not (stage.get("key") == "prog_curriculum" or stage.get("existing_batch")):
        return stage
    current = stage["key"] == "prog_curriculum"
    source = "semester_structure" if current else "batch_courses"
    s = copy.deepcopy(stage)
    cats = []
    for c in NEP_CATEGORIES:
        cats.append(c)
        if c == "Major (Core)":
            cats.append(DSE)
        elif c == "Skill Enhancement Courses (SEC)":
            cats.append(SEC_TD)
    keys = [sec["key"] for sec in s["sections"]]
    if source not in keys:
        return s
    s["choice"] = {"labels": CHOICE, "section": SECTION, "from": source, "tracks": current, "hours": True}
    for sec in s["sections"]:
        if sec["key"] == source:
            for c in sec["columns"]:
                if c["name"] == "nep_category":
                    c["options"] = cats
                    c["option_labels"] = {**CATEGORY_LABELS, DSE: CHOICE[DSE], SEC_TD: CHOICE[SEC_TD]}
            sec["help"] = (sec.get("help") or "") + (" For Major (DSE), SEC (TD/PCL) and Multi-Disciplinary, the courses "
                                                     "are entered in the pop-up (→ Courses), with their L-T-P-E; credits and marks on the row. "
                                                     "SEC (TD/PCL) has no credits in odd semesters.")
        elif sec["key"] == "minors":
            # a Minor's course may have its own L-T-P-E; left empty, it is its row's
            sec["columns"] += [{"name": k, "label": k.upper(), "type": "integer", "min": 0, "max": mx}
                               for k, mx in (("l", 10), ("t", 10), ("p", 20), ("e", 20))]
            if not current:
                continue
            for c in sec["columns"]:
                if c["name"] == "minor_title":
                    c.update({"label": "Stream", "required": False, "help": "One of the streams under Programme details › Tracks."})
            at = next(i for i, c in enumerate(sec["columns"]) if c["name"] == "minor_title")
            sec["columns"].insert(at, {"name": "track_name", "label": "Track", "type": "text"})
        elif sec["key"] == "details" and current:
            fs = sec["fields"]
            at = next((i for i, f in enumerate(fs) if f["name"] == "minor_streams"), None)
            if at is not None:
                # the streams by themselves stay kept here (item 9 reads them), not asked twice
                fs[at]["hidden"] = True
                fs.insert(at, copy.deepcopy(TRACKS_FIELD))
    at = keys.index("minors") if "minors" in keys else keys.index(source)
    s["sections"].insert(at + 1, _section("" if current else stage.get("batch"), "II" if "minors" in keys else "I"))
    return s
