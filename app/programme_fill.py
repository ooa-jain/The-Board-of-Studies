"""Fill one programme from another, step by step.

A department fills one programme fully, then goes to the next. There the
page offers to fill it from a programme already done: Curriculum, the
current batch's Syllabus, each earlier batch's Syllabus, Course Revision and
the skill mapping — one part per request, so the page can show each step,
stop, and carry on later. The job (source, mode, steps done) is kept on the
programme, so "Continue" picks up where it stopped.

Modes: "replace" — a part the programme already has is replaced;
"keep" — what is there stays, and only empty parts (and, in a syllabus,
empty courses) are filled. A submitted part, or a final record, is never
touched (the Office may correct a submitted part, as it may edit one).
"""
from __future__ import annotations

import copy

from .db import get_db, now
from .schema import STAGE_BY_KEY
from .workflow import (batches, part_status, parts_for, prefill_for, programme_stage_state,
                       programmes_of, same_course, save_draft)

SKILLS_STEP = "skills"
# the skill fields of a syllabus: a module's coloured phrases, a CO's colour
_MOD_SKILL = ("skill_spans", "skills_text", "skills")
_CO_SKILL = ("skill", "skill_text")


def _stage_def():
    return next(s for s in STAGE_BY_KEY.values() if s.get("parts"))


def _keys():
    """Curriculum, the current Syllabus, each earlier batch's Syllabus, then
    Course Revision (which compares the syllabi)."""
    keys = parts_for(_stage_def(), None)
    last = [k for k in keys if k == "prog_revision"]
    return [k for k in keys if k != "prog_revision"] + last


def _data(sub, code, key):
    d = programme_stage_state(sub, code, key).get("data")
    return d if isinstance(d, dict) else {}


def _module_filled(m):
    return isinstance(m, dict) and bool(str(m.get("revised") or m.get("title") or "").strip())


def _course_filled(r):
    """A course with something written in it: an outcome, or a module."""
    if not isinstance(r, dict):
        return False
    return bool(str(r.get("outcomes") or "").strip()
                or any(str((c or {}).get("text") or "").strip() for c in r.get("co_table") or [])
                or any(_module_filled(m) for m in r.get("modules") or []))


def has_data(sub, code, key):
    """Whether a programme's part has been begun (anything saved in it)."""
    if key == SKILLS_STEP:
        return any((m or {}).get("skill_spans")
                   for r in _data(sub, code, "prog_syllabus").get("courses") or [] if isinstance(r, dict)
                   for m in r.get("modules") or [])
    st = programme_stage_state(sub, code, key)
    if st.get("status") not in ("draft", "submitted", "returned"):
        return False
    return _filled(key, st.get("data"))


def _filled(key, d):
    """Real content, not the empty draft a page saves when it is first
    opened: a structure with course codes, a syllabus or revision with a
    course written in."""
    if not isinstance(d, dict):
        return False
    if key == "prog_curriculum":
        return any(isinstance(r, dict) and str(r.get("course_code") or "").strip()
                   for r in d.get("semester_structure") or [])
    rows = [r for r in (d.get("courses") or []) if isinstance(r, dict)]
    if key == "prog_revision":
        return any(str((m or {}).get("revised") or "").strip() for r in rows for m in r.get("modules") or [])
    batch_rows = [r for r in (d.get("batch_courses") or []) if isinstance(r, dict)]
    return any(_course_filled(r) for r in rows) or any(str(r.get("course_code") or "").strip()
                                                       for r in batch_rows)


def label(key):
    if key == SKILLS_STEP:
        return "Skill mapping"
    d = STAGE_BY_KEY[key]
    if key == "prog_curriculum":
        return "Curriculum"
    if key == "prog_syllabus":
        return f"Syllabus — current batch {batches()['current']}".strip()
    if d.get("existing_batch"):
        return f"Syllabus — earlier batch {d.get('batch', '')}".strip()
    if key == "prog_revision":
        return "Course Revision"
    return d["title"]


def steps(sub, source, target):
    """The steps, in order, with what each side has. The skill mapping is
    the last step, when the source's syllabus has one."""
    out = []
    for key in _keys() + [SKILLS_STEP]:
        part_key = "prog_syllabus" if key == SKILLS_STEP else key
        out.append({"key": key, "label": label(key),
                    "source_has": has_data(sub, source, key),
                    "target_has": has_data(sub, target, key),
                    "locked": part_status(sub, target, part_key) == "submitted"})
    return out


def sources(sub, dept, target):
    """The other programmes a programme can be filled from: those begun, the
    most filled first."""
    out = []
    for p in programmes_of(sub, dept):
        code = p["programme_code"]
        if code == target:
            continue
        n = sum(1 for k in _keys() if has_data(sub, code, k))
        if n:
            out.append({"code": code, "name": p.get("programme_name") or code, "filled": n,
                        "done": sum(1 for k in _keys() if part_status(sub, code, k) == "submitted")})
    out.sort(key=lambda x: (-x["done"], -x["filled"]))
    return out


def job(sub, target):
    j = ((sub.get("programmes") or {}).get(target) or {}).get("fill_job")
    return j if isinstance(j, dict) else None


def set_job(dept_code, year, target, value):
    path = f"programmes.{target}.fill_job"
    q = {"dept_code": dept_code, "academic_year": year}
    if value is None:
        get_db().submissions.update_one(q, {"$unset": {path: ""}})
    else:
        get_db().submissions.update_one(q, {"$set": {path: value}})


def _strip_skills(data):
    for r in data.get("courses") or []:
        if not isinstance(r, dict):
            continue
        for m in r.get("modules") or []:
            if isinstance(m, dict):
                for f in _MOD_SKILL:
                    m.pop(f, None)
        for c in r.get("co_table") or []:
            if isinstance(c, dict):
                for f in _CO_SKILL:
                    c.pop(f, None)
    return data


def _merge_courses(have, new):
    """keep mode: the programme's own courses stay; an empty one, or one it
    does not have, is taken from the source. Returns (rows, courses taken)."""
    rows = [r for r in have if isinstance(r, dict)]
    taken = 0
    for r in new:
        if not isinstance(r, dict):
            continue
        mine = same_course(rows, r.get("course_code"), r.get("course_title"))
        if mine is None:
            rows.append(r)
            taken += 1
        elif not _course_filled(mine):
            rows[rows.index(mine)] = {**r, "course_code": mine.get("course_code") or r.get("course_code"),
                                      "course_title": mine.get("course_title") or r.get("course_title")}
            taken += 1
    return rows, taken


def _copy_skills(sub, source, target):
    """The source's skill colours on the target's syllabus: a module or CO
    takes them only where its text is the same, so a colour always belongs
    to the words it was given for. Returns (data, items coloured)."""
    src = _data(sub, source, "prog_syllabus").get("courses") or []
    data = copy.deepcopy(_data(sub, target, "prog_syllabus"))
    n = 0
    for r in data.get("courses") or []:
        if not isinstance(r, dict):
            continue
        s = same_course([x for x in src if isinstance(x, dict)], r.get("course_code"), r.get("course_title"))
        if not s:
            continue
        for m, sm in zip(r.get("modules") or [], s.get("modules") or []):
            if (isinstance(m, dict) and isinstance(sm, dict) and sm.get("skill_spans")
                    and str(m.get("revised") or "") == str(sm.get("revised") or "")):
                for f in _MOD_SKILL:
                    if f in sm:
                        m[f] = copy.deepcopy(sm[f])
                n += 1
        for c, sc in zip(r.get("co_table") or [], s.get("co_table") or []):
            if (isinstance(c, dict) and isinstance(sc, dict) and sc.get("skill")
                    and str(c.get("text") or "") == str(sc.get("text") or "")):
                for f in _CO_SKILL:
                    if f in sc:
                        c[f] = sc[f]
                n += 1
    return data, n


def copy_step(dept, year, sub, source, target, key, mode, programme, office=False):
    """One step: copy part `key` of `source` into `target`. Returns
    {"result": copied | merged | kept | locked | nothing, "detail": text}."""
    part_key = "prog_syllabus" if key == SKILLS_STEP else key
    if not office and (sub.get("status") == "sealed" or part_status(sub, target, part_key) == "submitted"):
        return {"result": "locked", "detail": "Submitted — left as it is"}
    if key == SKILLS_STEP:
        if not has_data(sub, source, key):
            return {"result": "nothing", "detail": "No skill mapping in the source"}
        if not has_data(sub, target, "prog_syllabus"):
            return {"result": "nothing", "detail": "No syllabus here to colour"}
        data, n = _copy_skills(sub, source, target)
        if not n:
            return {"result": "nothing", "detail": "No module with the same text"}
        save_draft(dept["dept_code"], year, part_key, data, target,
                   status=part_status(sub, target, part_key) if office else "draft")
        return {"result": "copied", "detail": f"{n} module{'s' if n != 1 else ''} and COs coloured"}
    src = copy.deepcopy(_data(sub, source, key))
    if not _filled(key, src):
        return {"result": "nothing", "detail": "Nothing filled in the source"}
    if key == "prog_syllabus":
        _strip_skills(src)                     # the skill mapping is its own step
    mine = _data(sub, target, key)
    count = len([r for r in (src.get("courses") or src.get("semester_structure") or [])
                 if isinstance(r, dict) and str(r.get("course_code") or "").strip()])
    result = "copied"
    if has_data(sub, target, key) and mode != "replace":
        if isinstance(mine.get("courses"), list) and isinstance(src.get("courses"), list):
            rows, taken = _merge_courses(mine["courses"], src["courses"])
            if not taken:
                return {"result": "kept", "detail": "Already filled — kept"}
            src = {**copy.deepcopy(mine), "courses": rows}
            count, result = taken, "merged"
        else:
            return {"result": "kept", "detail": "Already filled — kept"}
    # the programme's own name, code and other read-only details stay its own
    pinned = prefill_for(key, dept, year, programme, sub, readonly_only=True) or {}
    for sec, vals in pinned.items():
        if isinstance(vals, dict):
            box = src.get(sec) if isinstance(src.get(sec), dict) else {}
            src[sec] = {**box, **vals}
        else:
            src[sec] = vals
    save_draft(dept["dept_code"], year, key, src, target,
               status=part_status(sub, target, key) if office and part_status(sub, target, key) == "submitted"
               else "draft")
    if count:
        detail = f"{count} course{'s' if count != 1 else ''} {'added' if result == 'merged' else 'filled'}"
    else:
        detail = "Filled"
    return {"result": result, "detail": detail}


def start_job(source, mode):
    return {"source": source, "mode": "replace" if mode == "replace" else "keep",
            "done": [], "stopped": False, "started_at": now().isoformat()}
