"""Replicate from another programme, one page at a time.

A department fills one programme, then goes to the next:
- its Curriculum offers "Do you want to replicate the Curriculum from a
  previous programme?" — one is chosen, only the Curriculum is copied;
- its Syllabus lists the newly added courses, and the courses also taught in
  another programme, to replicate one or all.

Modes: "keep" — what the programme already has stays, only what is empty is
filled; "replace" — start over with the copy. A submitted part, or a final
record, is never touched (the Office may correct a submitted part, as it may
edit one). Each copy says how much typing it saved, roughly.
"""
from __future__ import annotations

import copy

from .workflow import (course_fill_source, part_status, prefill_for, programme_stage_state, programmes_of,
                       same_course, save_draft)

# a box typed by hand: about three seconds
SECONDS_PER_BOX = 3
# a course's own Course Information: its Curriculum row, never another programme's
_COURSE_INFO = ("course_code", "course_title", "semester", "ltpe", "credits", "hours_per_week", "teaching_hours",
                "ca_ese", "track", "year_latest")
# its CO-PO-PSO mapping: kept only when the two programmes have the same POs and PSOs
_MAPPING = ("co_po", "articulation")
# its revision: compared with its own previous version, and answered by this
# programme (less or greater than 30%, each module's % of change)
_PREVIOUS = ("year_previous", "prev_code", "prev_title", "rev_band")


def _data(sub, code, key):
    d = programme_stage_state(sub, code, key).get("data")
    return d if isinstance(d, dict) else {}


def _module_filled(m):
    return isinstance(m, dict) and bool(str(m.get("revised") or m.get("title") or "").strip())


def course_filled(r):
    """A course with something written in it: an outcome, or a module."""
    if not isinstance(r, dict):
        return False
    return bool(str(r.get("outcomes") or "").strip()
                or any(str((c or {}).get("text") or "").strip() for c in r.get("co_table") or [])
                or any(_module_filled(m) for m in r.get("modules") or []))


def curriculum_filled(d):
    """A structure with course codes — not the empty draft a page saves when first opened."""
    return isinstance(d, dict) and any(isinstance(r, dict) and str(r.get("course_code") or "").strip()
                                       for r in d.get("semester_structure") or [])


def boxes(value):
    """How many boxes a value fills: every non-empty text or number in it."""
    if isinstance(value, dict):
        return sum(boxes(v) for k, v in value.items() if not str(k).startswith("_"))
    if isinstance(value, list):
        return sum(boxes(v) for v in value)
    if isinstance(value, bool) or value is None:
        return 0
    return 1 if str(value).strip() else 0


def locked(sub, target, key, office=False):
    return not office and (sub.get("status") == "sealed" or part_status(sub, target, key) == "submitted")


# ---------------------------------------------------------------------------
# Curriculum
# ---------------------------------------------------------------------------

def curriculum_sources(sub, dept, target):
    """The other programmes whose Curriculum is filled, submitted ones first."""
    out = []
    for p in programmes_of(sub, dept):
        code = p["programme_code"]
        if code == target:
            continue
        d = _data(sub, code, "prog_curriculum")
        if curriculum_filled(d):
            out.append({"code": code, "name": p.get("programme_name") or code,
                        "courses": sum(1 for r in d.get("semester_structure") or []
                                       if isinstance(r, dict) and str(r.get("course_code") or "").strip()),
                        "submitted": part_status(sub, code, "prog_curriculum") == "submitted"})
    out.sort(key=lambda x: (not x["submitted"], -x["courses"]))
    return out


def _pin(src, key, dept, year, programme, sub):
    """The programme's own name, code and other read-only details stay its own."""
    pinned = prefill_for(key, dept, year, programme, sub, readonly_only=True) or {}
    for sec, vals in pinned.items():
        if isinstance(vals, dict):
            box = src.get(sec) if isinstance(src.get(sec), dict) else {}
            src[sec] = {**box, **vals}
        else:
            src[sec] = vals
    return src


def replicate_curriculum(dept, year, sub, source, target, mode, programme, office=False):
    """The Curriculum of `source` into `target`. keep: a structure already
    there stays, and only rows it does not have are added; replace: the copy.
    Returns {"result": copied | merged | kept | locked | nothing, "detail", "seconds"}."""
    key = "prog_curriculum"
    if locked(sub, target, key, office):
        return {"result": "locked", "detail": "Submitted — left as it is", "seconds": 0}
    src = copy.deepcopy(_data(sub, source, key))
    if not curriculum_filled(src):
        return {"result": "nothing", "detail": "Nothing filled in that programme's Curriculum", "seconds": 0}
    mine = _data(sub, target, key)
    rows = [r for r in src.get("semester_structure") or [] if isinstance(r, dict)]
    result, seconds = "copied", boxes(src) * SECONDS_PER_BOX
    if curriculum_filled(mine) and mode != "replace":
        have = [r for r in mine.get("semester_structure") or [] if isinstance(r, dict)]
        add = [r for r in rows if str(r.get("course_code") or "").strip()
               and same_course(have, r.get("course_code"), r.get("course_title")) is None]
        if not add:
            return {"result": "kept", "detail": "Every course is there already — kept", "seconds": 0}
        merged = copy.deepcopy(mine)
        for sec, val in src.items():              # an empty section takes the copy
            if not boxes(merged.get(sec)):
                merged[sec] = val
        merged["semester_structure"] = have + add
        src, rows, result, seconds = merged, add, "merged", boxes(add) * SECONDS_PER_BOX
    _pin(src, key, dept, year, programme, sub)
    status = part_status(sub, target, key)
    save_draft(dept["dept_code"], year, key, src, target,
               status=status if office and status == "submitted" else "draft")
    n = sum(1 for r in rows if str(r.get("course_code") or "").strip())
    return {"result": result, "seconds": seconds,
            "detail": f"{n} course{'s' if n != 1 else ''} {'added' if result == 'merged' else 'replicated'}"}


# ---------------------------------------------------------------------------
# Syllabus
# ---------------------------------------------------------------------------

def _own_courses(sub, target):
    """This programme's syllabus courses: those it has, then its Curriculum's not yet added."""
    have = [r for r in _data(sub, target, "prog_syllabus").get("courses") or [] if isinstance(r, dict)]
    out = list(have)
    for r in course_fill_source(sub, target):
        if same_course(out, r.get("course_code"), r.get("course_title")) is None:
            out.append(r)
    return [r for r in out if str(r.get("course_code") or "").strip()]


def syllabus_matches(sub, dept, target):
    """Each course of this programme's Syllabus: new (filled in no other
    programme) or shared (filled in another — to replicate from there).
    {"new": [{course_code, course_title, filled}],
     "shared": [{course_code, course_title, filled, from: [{code, name}]}]}"""
    others = []
    for p in programmes_of(sub, dept):
        code = p["programme_code"]
        if code == target:
            continue
        rows = [r for r in _data(sub, code, "prog_syllabus").get("courses") or [] if course_filled(r)]
        if rows:
            others.append((code, p.get("programme_name") or code,
                           part_status(sub, code, "prog_syllabus") == "submitted", rows))
    others.sort(key=lambda o: not o[2])          # submitted programmes first
    new, shared = [], []
    for r in _own_courses(sub, target):
        item = {"course_code": r["course_code"], "course_title": r.get("course_title", ""),
                "filled": course_filled(r)}
        found = [{"code": code, "name": name} for code, name, _, rows in others
                 if same_course(rows, r["course_code"], r.get("course_title"))]
        if found:
            shared.append({**item, "from": found})
        else:
            new.append(item)
    return {"new": new, "shared": shared}


def same_outcomes(sub, source, target):
    """The two programmes' Curricula have the same POs and PSOs, word for word
    (as after "Replicate the Curriculum") — so a course's CO-PO-PSO Mapping
    means the same in both."""
    from .schema import programme_columns
    cols = [programme_columns(_data(sub, c, "prog_curriculum").get("profile") or {}) for c in (source, target)]
    norm = [[(n, " ".join(str(t or "").split()).lower()) for n, t in c] for c in cols]
    # (none written: PO1 and PSO1 blank in both — nothing to be the same)
    return any(t for _, t in norm[0]) and norm[0] == norm[1]


def _replicated_course(src_row, own, keep_mapping=False):
    """A course from another programme, made this programme's: its own
    Course Information, its CO-PO-PSO Mapping only when the POs and PSOs are
    the same, its skill mapping to extract and its revision to answer here."""
    row = copy.deepcopy(src_row)
    for f in (() if keep_mapping else _MAPPING) + _PREVIOUS:
        row.pop(f, None)
    row.pop("skills_ack", None)            # checked and acknowledged here, after its extract
    for m in row.get("modules") or []:
        if isinstance(m, dict):
            m.pop("previous", None)
            m.pop("pct", None)
            m.pop("pct_manual", None)
    # its skill mapping is extracted here, course by course — that opens its revision
    for m in (row.get("modules") or []) + (row.get("co_table") or []):
        if isinstance(m, dict):
            for k in [k for k in m if k.startswith("skill")]:
                m.pop(k)
    for f in _COURSE_INFO:
        if own.get(f) not in (None, ""):
            row[f] = own[f]
    return row


def replicate_syllabus(dept, year, sub, target, picks, mode, programme, office=False):
    """Courses of other programmes into this programme's Syllabus. `picks`:
    [{course_code, source}], or "all" (every shared course, from the first
    programme that has it). keep: a course already written stays.
    Returns {"result", "detail", "seconds", "courses": [codes]}."""
    key = "prog_syllabus"
    if locked(sub, target, key, office):
        return {"result": "locked", "detail": "Submitted — left as it is", "seconds": 0, "courses": []}
    matches = syllabus_matches(sub, dept, target)
    sources_of = {m["course_code"].upper(): [f["code"] for f in m["from"]] for m in matches["shared"]}
    if picks == "all":
        picks = [{"course_code": m["course_code"], "source": m["from"][0]["code"]} for m in matches["shared"]]
    rows = _own_courses(sub, target)
    order = [r["course_code"].upper() for r in rows]
    taken, seconds, skipped = [], 0, 0
    same_pos = {}                              # source -> the same POs and PSOs as this programme
    for pick in picks or []:
        code = str((pick or {}).get("course_code") or "").strip().upper()
        source = (pick or {}).get("source")
        if code not in sources_of or source not in sources_of[code]:
            continue
        own = next((r for r in rows if r["course_code"].upper() == code), None)
        if own is None:
            continue
        if course_filled(own) and mode != "replace":
            skipped += 1
            continue
        src_rows = [r for r in _data(sub, source, key).get("courses") or [] if course_filled(r)]
        src_row = same_course(src_rows, own["course_code"], own.get("course_title"))
        if not src_row:
            continue
        if source not in same_pos:
            same_pos[source] = same_outcomes(sub, source, target)
        new = _replicated_course(src_row, own, keep_mapping=same_pos[source])
        rows[rows.index(own)] = new
        taken.append(own["course_code"])
        seconds += boxes({k: v for k, v in new.items() if k not in _COURSE_INFO}) * SECONDS_PER_BOX
    if not taken:
        detail = "Every course is written already — kept" if skipped else "No course to replicate"
        return {"result": "kept" if skipped else "nothing", "detail": detail, "seconds": 0, "courses": []}
    data = copy.deepcopy(_data(sub, target, key))
    data["courses"] = sorted(rows, key=lambda r: order.index(r["course_code"].upper())
                             if r["course_code"].upper() in order else len(order))
    _pin(data, key, dept, year, programme, sub)
    status = part_status(sub, target, key)
    save_draft(dept["dept_code"], year, key, data, target,
               status=status if office and status == "submitted" else "draft")
    n = len(taken)
    # each course's CO-PO-PSO Mapping came too — or, other POs and PSOs, is to fill here
    return {"result": "copied", "seconds": seconds, "courses": taken, "mapping": all(same_pos.values()),
            "detail": f"{n} course{'s' if n != 1 else ''} replicated"}
