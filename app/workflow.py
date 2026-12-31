"""
Stage state machine.

A submission is one document per (department, academic year):

    {
      dept_code, academic_year,
      stages:     { <stage_key>: {status, data, issues, submitted_at, ...} },
      programmes: { <programme_code>: { <stage_key>: {status, data, issues, ...} } },
      status:     draft | in_progress | submitted | sealed
    }

Stage status values
    locked      previous stage not yet submitted — cannot be opened
    open        can be filled
    draft       partially filled, saved but not submitted
    submitted   submitted and validated clean; read-only for the department
    returned    the Office of Academic Affairs sent it back for correction
"""

from __future__ import annotations

import re

from . import catalogue
from .db import get_db, now, rules_doc, settings, to_ist
from .schema import (STAGE_BY_KEY, STAGE_KEYS, STAGES, degree_name, degree_tag, degree_years, programme_level,
                     stage_index)
from .validation import build_context, validate_stage

OPENABLE = {"open", "draft", "returned"}
DONE = {"submitted"}


def get_or_create_submission(dept_code: str, academic_year: str):
    db = get_db()
    doc = db.submissions.find_one({"dept_code": dept_code, "academic_year": academic_year})
    if doc:
        return doc
    doc = {
        "dept_code": dept_code,
        "academic_year": academic_year,
        "stages": {},
        "programmes": {},
        "status": "draft",
        "created_at": now(),
        "updated_at": now(),
    }
    db.submissions.insert_one(doc)
    return doc


def stage_state(submission: dict, stage_key: str) -> dict:
    return (submission.get("stages") or {}).get(stage_key) or {}


def programme_stage_state(submission: dict, programme_code: str, stage_key: str) -> dict:
    return (((submission.get("programmes") or {}).get(programme_code) or {})
            .get(stage_key) or {})


def use_department(department) -> None:
    """Earlier batches below are this department's (an FET department has
    2023–2024 too) for the rest of the request."""
    from flask import g, has_app_context
    if has_app_context():
        g.batch_dept = department or None


def _batch_department():
    from flask import g, has_app_context
    return g.get("batch_dept") if has_app_context() else None


def batches(s=None, dept=None) -> dict:
    """The current batch, and the earlier batches whose syllabi are kept —
    both set in Admin > Settings — and, for an FET department, its faculty's
    own (2024–2025, semesters 7 and 8)."""
    from .schema import (DEFAULT_BATCH_SEMESTERS, DEFAULT_CURRENT_BATCH, DEFAULT_EXISTING_BATCHES, batch_key,
                         batch_label, batch_start, faculty_batches)
    s = settings() if s is None else s
    extra = faculty_batches(dept if dept is not None else _batch_department())
    cur = batch_start(s.get("current_batch") or DEFAULT_CURRENT_BATCH)
    raw, chosen = s.get("existing_batches"), s.get("batch_semesters")
    if raw is None:
        raw = DEFAULT_EXISTING_BATCHES
        chosen = DEFAULT_BATCH_SEMESTERS if chosen is None else chosen
    years = sorted({y for y in list(batch_start(x) for x in raw) + list(extra) if y and y != cur
                    and batch_key(y) in STAGE_BY_KEY})
    # which semesters each earlier batch's syllabus covers, as Settings says
    # (none chosen: the whole syllabus); a faculty's own batch, as it says
    sems = {**{str(y): v for y, v in extra.items()}, **(chosen or {})}
    existing = [{"key": batch_key(y), "label": batch_label(y), "start": y,
                 "semesters": sorted(int(n) for n in (sems.get(str(y)) or []))}
                for y in years]
    # in semester order: the batch of Sem 3–4 before the batch of Sem 5–6
    # (one with no semesters chosen first, then by year)
    existing.sort(key=lambda b: (b["semesters"][0] if b["semesters"] else 0, b["start"]))
    return {"current": batch_label(cur) if cur else "", "existing": existing}


def semester_words(sems) -> str:
    """[5, 6] → "semesters 5 and 6"; [3] → "semester 3"."""
    sems = [str(n) for n in sems or []]
    if not sems:
        return ""
    if len(sems) == 1:
        return f"semester {sems[0]}"
    return "semesters " + ", ".join(sems[:-1]) + " and " + sems[-1]


def semester_short(sems) -> str:
    """[5, 6] -> "Sem 5-6"; [3] -> "Sem 3"; [1, 3] -> "Sem 1, 3"."""
    sems = sorted(int(n) for n in sems or [])
    if not sems:
        return ""
    if len(sems) == 1:
        return f"Sem {sems[0]}"
    if sems == list(range(sems[0], sems[-1] + 1)):
        return f"Sem {sems[0]}\u2013{sems[-1]}"
    return "Sem " + ", ".join(str(n) for n in sems)


def programme_semesters(programme):
    """The last semester a programme has: 4 for a 2-year PG, 2 for a 1-year
    PG or PG Diploma; None (no limit) for a UG programme."""
    from .schema import degree_years, is_pg
    p = programme or {}
    deg = p.get("degree_level")
    if not (p.get("level") in ("PG", "PGD") or is_pg(deg) or str(deg or "").startswith("PG")):
        return None
    years = degree_years(deg)
    return 2 * years if years else 4


def programme_batches(programme=None, s=None, dept=None) -> list:
    """The earlier batches a programme has: a PG programme leaves out a batch
    asked only for semesters it does not have (Sem 5–6, Sem 7), and keeps a
    batch's semesters up to its last; a UG programme has them all."""
    existing = batches(s, dept)["existing"]
    last = ((programme or {}).get("batch_semesters") or programme_semesters(programme)) if programme else None
    if not last:
        return existing
    out = []
    for b in existing:
        sems = b.get("semesters") or []
        if sems and not any(n <= last for n in sems):
            continue
        out.append({**b, "semesters": [n for n in sems if n <= last]})
    return out


def parts_for(stage: dict, s=None, programme=None) -> list:
    """The parts a programme shows, in order: the current batch — Curriculum,
    Syllabus, Course Revision — then each earlier batch, a part of its own
    (its course list and its syllabus). Given a programme, only its own
    earlier batches (a PG programme's fit its semesters)."""
    return list(stage.get("parts", [])) + [b["key"] for b in programme_batches(programme, s)]


def dev_mode() -> bool:
    """Is the sequential lock switched off?

    Developer mode opens every stage of every department at once, so the
    portal can be walked through, shown or tested without filing twelve
    stages to reach the thirteenth. It is a view of the same data, not a
    different one: nothing is written differently while it is on, and a
    stage filled during it stays filled after it goes off.
    """
    try:
        from flask import g
        # Cached for the request. The analysis screen builds a board for every
        # department in the institution; without this, each one would go back
        # to the database to ask the same question.
        if not hasattr(g, "_dev_mode"):
            g._dev_mode = bool(settings().get("dev_mode"))
        return g._dev_mode
    except Exception:
        # Called with no application context — a script, or a test
        # exercising these functions directly. The lock is the safe answer.
        return False


def compute_status(submission: dict, stage_key: str, dev: bool | None = None) -> str:
    """Resolve the live status of a stage, applying the sequential lock.

    `dev` is the developer-mode flag. Leave it None and it is looked up;
    pass it when resolving a whole board, so thirteen stages cost one
    lookup rather than thirteen.
    """
    stage = STAGE_BY_KEY.get(stage_key) or {}
    if stage.get("parent"):
        return compute_status(submission, stage["parent"], dev)

    stored = stage_state(submission, stage_key).get("status")
    if stage.get("parts"):
        # A container: open once the stage before is done, then as far on
        # as its programme parts are.
        if _gate(submission, stage_key, dev) == "locked":
            return "locked"
        return parts_status(submission, stage)

    if stored in ("submitted", "returned", "draft"):
        return stored
    return _gate(submission, stage_key, dev)


def _gate(submission, stage_key, dev=None):
    """Every stage is open from the start: a department can fill them in any
    order. What holds a stage back is its own content — submit_stage keeps it
    a draft until every required item is filled in and passes its checks."""
    return "open"


def parts_status(submission: dict, stage: dict) -> str:
    """submitted once every part of every programme is submitted."""
    states = [programme_stage_state(submission, p["programme_code"], part).get("status")
              for p in programmes_of(submission) for part in stage["parts"]]
    if not states:
        return "open"
    if "returned" in states:
        return "returned"
    if all(s == "submitted" for s in states):
        return "submitted"
    if any(states):
        return "draft"
    return "open"


def part_status(submission: dict, programme_code: str, part_key: str) -> str:
    return programme_stage_state(submission, programme_code, part_key).get("status") or "open"


def stage_board(submission: dict, dev: bool | None = None):
    """The full stage list with live status, for the department dashboard."""
    if dev is None:
        dev = dev_mode()
    board, unlocked_upto = [], True
    for s in STAGES:
        st = compute_status(submission, s["key"], dev)
        state = stage_state(submission, s["key"])
        board.append({
            "key": s["key"],
            "title": s["title"],
            "group": s["group"],
            "blurb": s["blurb"],
            "per_programme": bool(s.get("per_programme")),
            "source_templates": s.get("source_templates") or [],
            "status": st,
            "can_open": st in OPENABLE,
            "errors": (state.get("summary") or {}).get("errors", 0),
            "warnings": (state.get("summary") or {}).get("warnings", 0),
            "submitted_at": state.get("submitted_at"),
            "returned_note": state.get("returned_note"),
        })
        if st not in DONE:
            unlocked_upto = False
    return board


def grouped_board(board):
    """The same stage list, folded into its groups.

    Thirteen stages read as thirteen unrelated errands when they are listed
    flat. Grouped, the side menu can say which ones belong together, how many
    of each group are done, and which group you are working inside.

    The key is "stages" rather than "items": a template asking a dict for
    .items gets the dict's own method, silently, and renders nothing.
    """
    groups = []
    for s in board:
        if not groups or groups[-1]["name"] != s["group"]:
            groups.append({"name": s["group"], "stages": []})
        groups[-1]["stages"].append(s)

    for g in groups:
        g["total"] = len(g["stages"])
        g["done"] = sum(1 for s in g["stages"] if s["status"] in DONE)
        g["complete"] = g["done"] == g["total"]
    return groups


def department_analysis(dept, submission, user=None):
    """Where one department stands, as one row.

    Everything the Office asks about a department — has it started, how far
    has it got, is a stage half-filled, has anyone even signed in, is anything
    failing validation — answered from the submission rather than from a
    conversation.
    """
    board = stage_board(submission or {})
    by_status = {}
    for s in board:
        by_status[s["status"]] = by_status.get(s["status"], 0) + 1

    done = by_status.get("submitted", 0)
    total = len(board)
    errors = sum(s["errors"] for s in board)
    warnings = sum(s["warnings"] for s in board)

    # A stage that is a draft has been opened and left part-filled; that is a
    # different thing from one nobody has touched, and the Office chases them
    # differently.
    half = by_status.get("draft", 0)
    returned = by_status.get("returned", 0)

    signed_in = bool((user or {}).get("last_login"))
    # The user record is what decides whether a login exists; the department's
    # own `username` field is a copy of it, and a copy can be missing.
    has_login = bool(user) or bool(dept.get("username"))

    if not has_login:
        state, label = "no_login", "No login issued"
    elif not signed_in:
        state, label = "never_in", "Never signed in"
    elif done == total and total:
        state, label = "complete", "All stages submitted"
    elif returned:
        state, label = "returned", "Sent back for correction"
    elif done or half:
        state, label = "in_progress", "In progress"
    else:
        state, label = "not_started", "Signed in, nothing filed"

    nxt = next_action(submission or {})
    return {
        "dept": dept,
        "state": state,
        "label": label,
        "done": done,
        "total": total,
        "percent": round(done * 100 / total) if total else 0,
        "half": half,
        "returned": returned,
        "locked": by_status.get("locked", 0),
        "open": by_status.get("open", 0),
        "errors": errors,
        "warnings": warnings,
        "next": nxt,
        "has_login": has_login,
        "signed_in": signed_in,
        "last_login": (user or {}).get("last_login"),
        "updated_at": (submission or {}).get("updated_at"),
        "sealed": (submission or {}).get("status") == "sealed",
        "board": board,
    }


def institution_analysis(rows):
    """The totals across every department, from the rows themselves.

    Counted here rather than re-queried, so the summary can never disagree
    with the table underneath it.
    """
    totals = {
        "departments": len(rows),
        "complete": 0, "in_progress": 0, "not_started": 0,
        "returned": 0, "never_in": 0, "no_login": 0,
        "stages_done": 0, "stages_total": 0,
        "half_filled": 0, "errors": 0, "warnings": 0,
        "sealed": 0,
    }
    for r in rows:
        totals[r["state"]] = totals.get(r["state"], 0) + 1
        totals["stages_done"] += r["done"]
        totals["stages_total"] += r["total"]
        totals["half_filled"] += r["half"]
        totals["errors"] += r["errors"]
        totals["warnings"] += r["warnings"]
        totals["sealed"] += 1 if r["sealed"] else 0

    totals["percent"] = (round(totals["stages_done"] * 100 / totals["stages_total"])
                         if totals["stages_total"] else 0)
    totals["with_errors"] = sum(1 for r in rows if r["errors"])
    totals["untouched"] = totals["not_started"] + totals["never_in"] + totals["no_login"]
    return totals


def stage_analysis(rows_of_boards):
    """How far the whole institution has got, stage by stage."""
    out = []
    for i, stage in enumerate(STAGES):
        tally = {"submitted": 0, "draft": 0, "returned": 0, "open": 0, "locked": 0}
        for board in rows_of_boards:
            st = board[i]["status"]
            tally[st] = tally.get(st, 0) + 1
        total = max(1, len(rows_of_boards))
        out.append({
            "key": stage["key"], "title": stage["title"], "group": stage["group"],
            "n": i + 1, **tally,
            "percent": round(tally["submitted"] * 100 / total),
        })
    return out


def programme_progress(submission: dict, department: dict | None = None) -> list:
    """Each programme of a department and how far it has got: its steps
    (Curriculum, the batch syllabi, Course Revision) submitted of all, and
    the average syllabus change its Course Revision reports. A department that
    has saved nothing yet shows the catalogue's programmes, none begun."""
    submission = submission or {}
    stage_def = next(s for s in STAGES if s.get("parts"))
    if department:
        use_department(department)
    out = []
    for p in programmes_of(submission, department):
        code = p["programme_code"]
        keys = parts_for(stage_def, programme=p)
        statuses = [part_status(submission, code, k) for k in keys]
        held = lambda k: programme_stage_state(submission, code, k).get("data") or {}
        rev = held("prog_revision").get("courses") or []
        rows = [r for r in (held("prog_curriculum").get("semester_structure") or []) if isinstance(r, dict)]
        credits = 0
        from .sos import no_credit
        for r in rows:
            if no_credit(r):
                continue
            try:
                credits += float(r.get("credits") or 0)
            except (TypeError, ValueError):
                pass
        changes = []
        for r in rev:
            try:
                changes.append(float((r or {}).get("avg_change")))
            except (TypeError, ValueError):
                pass
        out.append({"code": code, "name": p.get("programme_name") or code, "level": p.get("level") or "",
                    "done": sum(1 for x in statuses if x == "submitted"), "total": len(keys),
                    "complete": all(x == "submitted" for x in statuses),
                    "started": any(x != "open" for x in statuses),
                    "parts": [{"key": k, "status": x, "label": {"prog_curriculum": "Curriculum",
                               "prog_syllabus": "Syllabus"}.get(k) or "Batch " + (STAGE_BY_KEY[k].get("batch") or k)}
                              for k, x in zip(keys, statuses)],
                    "courses": len(rows), "credits": round(credits, 1) if credits % 1 else int(credits),
                    "syllabi": len(held("prog_syllabus").get("courses") or []), "revised": len(rev),
                    "revision": round(sum(changes) / len(changes), 1) if changes else None})
    return out


def next_action(submission: dict):
    """The one stage a department should work on next, or None when done.

    A thirteen-stage sequence is easy to lose your place in, so the portal
    works this out rather than leaving it to the person. Order of urgency:
    a stage sent back for correction, then one already in progress, then the
    next one that has opened.
    """
    board = stage_board(submission)
    for wanted in ("returned", "draft", "open"):
        for s in board:
            if s["status"] == wanted:
                return s
    return None


def progress(submission: dict):
    done = sum(1 for s in STAGES if compute_status(submission, s["key"]) in DONE)
    return {"done": done, "total": len(STAGES),
            "percent": round(done * 100 / len(STAGES)) if STAGES else 0}


def curriculum_degree(data, catalogue_degree="", department=None):
    """A programme's degree: as its Curriculum names it — or, for a UG
    programme whose Curriculum does not (or names only the worked-out one),
    from its structure: semesters 7–8 make it 4-year, else 3-year. An
    Engineering (FET) department's UG programme is a B.Tech: always 4-year."""
    from .schema import FET_UG_DEGREE, is_fet, ug_degree
    details = (data or {}).get("details") if isinstance((data or {}).get("details"), dict) else {}
    deg = str(details.get("degree_level") or "")
    if deg and not details.get("_degree_auto"):
        return deg
    if catalogue_degree == "PG" and not deg:
        from .law import default_length, is_law
        if is_law(department):                        # Law's LL.M.: one year, as its Course Matrix
            return default_length(data)
    if _DEGREE_LEVEL.get(catalogue_degree):           # a PG programme of the catalogue
        return deg or _DEGREE_LEVEL[catalogue_degree]
    if department is not None and is_fet(department) and not deg.startswith("PG"):
        return FET_UG_DEGREE
    rows = (data or {}).get("semester_structure") or []
    return ug_degree(rows) if rows else deg


def programmes_of(submission: dict, department: dict | None = None):
    """The programmes mapped to the department — kept in Department
    Information — with the details each one's Curriculum holds."""
    offered = offered_programmes(submission)
    if offered is None:
        offered = catalogue_rows(department, offered=True) if department else []
    out, seen = [], set()
    for p in offered:
        code = str(p.get("programme_code") or "").strip()
        if not code or code.upper() in seen:
            continue
        seen.add(code.upper())
        curric = programme_stage_state(submission, code, "prog_curriculum").get("data") or {}
        details = curric.get("details") or {}
        row = {"programme_code": code, "programme_name": p.get("programme_name") or code,
               "degree": p.get("degree", ""), "category": p.get("category", "")}
        row["degree_level"] = curriculum_degree(curric, p.get("degree"), department or {})
        from .schema import LAW_UG, is_law_ug
        if is_law_ug({**p, "degree_level": row["degree_level"]}):
            row["degree_level"] = LAW_UG          # Law: 10 semesters
        from .law import applies, is_law
        if applies(department, row["degree_level"]):
            row["law"] = True                     # Law's own Curriculum (app/law.py)
        from .sos import applies as sos_applies
        if sos_applies(department, row["degree_level"]):
            row["sos"] = True                     # the School of Sciences' own (app/sos.py)
        if is_law(department) and p.get("degree") == "PG":
            row["batch_semesters"] = 4            # its earlier batches ran two years: they stay
        row["specialisation"] = details.get("specialisation", "")
        row["batch"] = details.get("batch", "")
        row["degree_tag"] = degree_tag(row["degree_level"])
        row["display_name"] = degree_name(row["programme_name"], row["degree_level"])
        from .schema import is_fet, strip_degree_tag, degree_label
        if is_fet(department) and programme_level(row["degree_level"] or "UG") == "UG" \
                and (p.get("degree") or "UG") == "UG":
            # FET: B.Tech carries no (Honours with Research)
            row.update(degree_tag="", display_name=strip_degree_tag(row["programme_name"]),
                       degree_label=degree_label(row["degree_level"]), no_degree_tag=True, fet_ug=True)
        years = degree_years(row["degree_level"])
        row["duration_years"] = years
        row["semesters"] = years * 2 if years else None
        if row["degree_level"]:
            row["level"] = programme_level(row["degree_level"])
        else:
            row["level"] = "UG" if (p.get("degree") or "UG") == "UG" else "PG"
        out.append(row)
    return out


def _ctx_for(submission, stage_key, programme=None):
    return build_context(submission, programme, rules_doc())


def outcome_moves(old_profile, new_profile):
    """A PO or PSO taken out from the middle moves the ones after it up (PO3
    becomes PO2). What each moved one was called and is called now, the one
    taken out going to None: {"PO1": None, "PO2": "PO1", "PO3": "PO2"}. Empty
    when nothing moved — one added, the last one taken off, or text changed."""
    from .schema import outcome_items
    moves = {}
    for key, prefix in (("programme_outcomes", "PO"), ("programme_specific_outcomes", "PSO")):
        old = outcome_items((old_profile or {}).get(key) if isinstance(old_profile, dict) else None)
        new = outcome_items((new_profile or {}).get(key) if isinstance(new_profile, dict) else None)
        if len(old) < 2 or len(new) != len(old) - 1:
            continue

        def off(r):
            return sum(a != b for a, b in zip(old[:r] + old[r + 1:], new))
        # the one taken out: where the rest lines up with what is left (the last of equals)
        gone = min(range(len(old)), key=lambda r: (off(r), -r))
        if gone == len(old) - 1 or off(gone) > 1:          # the last one, or not a removal
            continue
        for k in range(gone, len(old)):
            moves[f"{prefix}{k + 1}"] = f"{prefix}{k}" if k > gone else None
    return moves


def _moved(d, moves):
    out = {}
    for k, v in d.items():
        if k not in moves:
            out[k] = v
        elif moves[k]:
            out[moves[k]] = v
    return out


def follow_outcomes(submission, programme_code, new_curriculum):
    """When the Curriculum takes a PO or PSO out of the middle, every course's
    CO-PO-PSO Mapping and Articulation in the programme's Syllabus pages
    move with it, so each figure stays under the outcome it was given for.
    The $set to make, or {}."""
    prog = ((submission or {}).get("programmes") or {}).get(programme_code) or {}
    old = ((prog.get("prog_curriculum") or {}).get("data") or {}).get("profile")
    moves = outcome_moves(old, (new_curriculum or {}).get("profile"))
    if not moves:
        return {}
    sets = {}
    for key, st in prog.items():
        if not (key == "prog_syllabus" or key.startswith("prog_syllabus_b")) or not isinstance(st, dict):
            continue
        data = st.get("data")
        if not isinstance(data, dict):
            continue
        changed = False
        for rows in data.values():
            for row in rows if isinstance(rows, list) else []:
                if not isinstance(row, dict):
                    continue
                if isinstance(row.get("co_po"), list):
                    row["co_po"] = [_moved(m, moves) if isinstance(m, dict) else m for m in row["co_po"]]
                    changed = True
                if isinstance(row.get("articulation"), dict):
                    row["articulation"] = _moved(row["articulation"], moves)
                    changed = True
        if changed:
            sets[f"programmes.{programme_code}.{key}.data"] = data
    return sets


def save_draft(dept_code, academic_year, stage_key, data, programme_code=None, status="draft"):
    """Save without validating — used by autosave."""
    db = get_db()
    moved = {}
    if programme_code and stage_key == "prog_syllabus":
        data = adopt_revision(db.submissions.find_one({"dept_code": dept_code, "academic_year": academic_year}),
                              programme_code, data)
    if programme_code:
        path = f"programmes.{programme_code}.{stage_key}"
        if stage_key == "prog_curriculum":
            moved = follow_outcomes(db.submissions.find_one({"dept_code": dept_code, "academic_year": academic_year}),
                                    programme_code, data)
    else:
        path = f"stages.{stage_key}"
    db.submissions.update_one(
        {"dept_code": dept_code, "academic_year": academic_year},
        {"$set": {f"{path}.data": data,
                  f"{path}.status": status,
                  f"{path}.updated_at": now(),
                  "updated_at": now(),
                  **moved},
         # the first time anything was saved here: the start of "time taken"
         "$min": {f"{path}.started_at": now()}},
        upsert=True,
    )
    if programme_code and stage_key == "prog_syllabus":
        _sync_revision(db, dept_code, academic_year, programme_code, data, status)
    _mark_in_progress(db, dept_code, academic_year)


def _mark_in_progress(db, dept_code, academic_year):
    """A save marks the record in progress — but a final record stays final:
    a programme left out of it is still filled and submitted on its own."""
    db.submissions.update_one({"dept_code": dept_code, "academic_year": academic_year,
                               "status": {"$ne": "sealed"}}, {"$set": {"status": "in_progress"}})


def apply_defaults(stage_key, data, programme=None, flow=False):
    """The standard wording a department sees as grey placeholder text
    ("prefill_text"), and item 9 worked out from the programme's name and
    specialisation ("derive_from"), stand in for any box left empty. Applied
    when checking and submitting, so leaving a box empty means accepting it.
    A PG programme's Curriculum takes the PG wording and course groups."""
    from .schema import FET_UG_DEGREE, for_level, category_groups, is_fet, ug_degree
    data = dict(data or {})
    if stage_key == "dept_info":
        from .schema import add_students
        data = add_students(data, fill=True)
    if stage_key == "prog_curriculum":
        # a UG programme's degree is not asked: unless it has one, its structure
        # says — a B.Tech (FET UG) is always 4-year
        details = dict(data.get("details") or {}) if isinstance(data.get("details"), dict) else {}
        named = str(details.get("degree_level") or "")
        fet = bool((programme or {}).get("fet_ug")) or (
            (programme or {}).get("level") != "PG" and is_fet(_batch_department()))
        if not flow and (programme or {}).get("level") != "PG" and not named.startswith("PG") \
                and (not named or details.get("_degree_auto")) and (data.get("semester_structure") or fet):
            details.update(degree_level=FET_UG_DEGREE if fet else ug_degree(data.get("semester_structure")),
                           _degree_auto=True)
            data["details"] = details
    deg = ((data.get("details") or {}) if isinstance(data.get("details"), dict) else {}).get("degree_level") \
        or (programme or {}).get("degree_level")
    stage = for_level(STAGE_BY_KEY.get(stage_key) or {}, deg)
    sos = bool((programme or {}).get("sos"))
    if stage_key == "prog_curriculum":
        law = bool((programme or {}).get("law"))
        data = category_groups(data, deg, flow=flow, law=law, sos=sos)
        if law:
            from .law import rows_ready
            data = rows_ready(data)
    elif stage.get("existing_batch"):
        data = category_groups(data, deg, "batch_courses", flow=flow, sos=sos,
                               law="earlier" if (programme or {}).get("law") else False)

    def read(ref):
        sec, name = ref.split(".", 1)
        raw = ((data.get(sec) or {}) if isinstance(data.get(sec), dict) else {}).get(name)
        if isinstance(raw, list):
            # the minors: "Minors: Analytics / Digital Marketing"
            names = [str(x).strip() for x in raw if str(x or "").strip()]
            if (programme or {}).get("law"):
                return ""                    # Law's specialisations are listed in its own Annexure
            return ("Minors: " + " / ".join(names)) if names else ""
        v = str(raw or "").strip()
        if name == "programme_name":
            if (programme or {}).get("no_degree_tag"):
                return v
            return degree_name(v, (data.get("details") or {}).get("degree_level")) if isinstance(data.get("details"), dict) else v
        return "" if name == "degree_level" else v

    for section in stage.get("sections", []):
        if section.get("type", "fields") != "fields":
            continue
        vals = dict(data.get(section["key"]) or {})
        for f in section.get("fields", []):
            if f.get("type") == "fixed" or str(vals.get(f["name"]) or "").strip():
                continue
            if f.get("prefill_text"):
                vals[f["name"]] = f["prefill_text"]
            elif f.get("derive_from"):
                made = " — ".join(v for v in map(read, f["derive_from"]) if v)
                if made:
                    vals[f["name"]] = made
        if vals:
            data[section["key"]] = vals
    return data


def _flow_for(submission, stage_key, programme):
    """Is this a No UGC department's UG Curriculum (or an FET department's
    earlier batch), which keeps its own course categories?"""
    earlier = bool((STAGE_BY_KEY.get(stage_key) or {}).get("existing_batch"))
    if not programme or not (earlier or stage_key == "prog_curriculum"):
        return False
    from .schema import batch_flow, is_flow, is_pg
    dept = get_db().departments.find_one({"dept_code": submission.get("dept_code")},
                                         {"credit_rules": 1, "school": 1, "faculty": 1, "dept_name": 1})
    if earlier:
        return batch_flow(dept, programme.get("degree_level"))
    return is_flow(dept) and not is_pg(programme.get("degree_level"))


def _with_revision(submission, stage_key, data, programme, issues, summary):
    """A syllabus: each course's revision (done in the Syllabus) checked too."""
    code = (programme or {}).get("programme_code")
    from .schema import has_skill_mapping
    if code and has_skill_mapping(stage_key):
        # every batch's Syllabus: each course's skill mapping, acknowledged
        from .skills import skill_gaps
        left = skill_gaps(data)
        issues = list(issues) + [{"level": "error", "section": "courses", "message": m} for m in left]
        summary = {**summary, "errors": summary.get("errors", 0) + len(left)}
    if not code or stage_key != "prog_syllabus":
        return issues, summary
    adopt_revision(submission, code, data)
    gaps = revision_gaps(submission, code, data)
    issues = list(issues) + [{"level": "error", "section": "courses", "message": m} for m in gaps]
    return issues, {**summary, "errors": summary.get("errors", 0) + len(gaps)}


def validate_only(submission, stage_key, data, programme=None):
    data = apply_defaults(stage_key, data, programme, _flow_for(submission, stage_key, programme))
    issues, summary = validate_stage(stage_key, data, _ctx_for(submission, stage_key, programme))
    return _with_revision(submission, stage_key, data, programme, issues, summary)


def submit_stage(dept_code, academic_year, stage_key, data, programme=None, actor=""):
    """Validate and, if clean, lock the stage and unlock the next one."""
    db = get_db()
    submission = get_or_create_submission(dept_code, academic_year)
    data = apply_defaults(stage_key, data, programme, _flow_for(submission, stage_key, programme))
    issues, summary = validate_stage(stage_key, data, _ctx_for(submission, stage_key, programme))

    issues, summary = _with_revision(submission, stage_key, data, programme, issues, summary)
    programme_code = (programme or {}).get("programme_code")
    path = (f"programmes.{programme_code}.{stage_key}" if programme_code
            else f"stages.{stage_key}")

    status = "submitted" if summary["errors"] == 0 else "draft"
    update = {
        **(follow_outcomes(submission, programme_code, data) if programme_code and stage_key == "prog_curriculum"
           else {}),
        f"{path}.data": data,
        f"{path}.issues": issues,
        f"{path}.summary": summary,
        f"{path}.status": status,
        f"{path}.updated_at": now(),
        "updated_at": now(),
    }
    if status == "submitted":
        update[f"{path}.submitted_at"] = now()
        update[f"{path}.submitted_by"] = actor
    db.submissions.update_one({"dept_code": dept_code, "academic_year": academic_year},
                              {"$set": update, "$unset": {f"{path}.returned_note": ""},
                               "$min": {f"{path}.started_at": now()}})
    if programme_code and stage_key == "prog_syllabus":
        _sync_revision(db, dept_code, academic_year, programme_code, data, status)
    _mark_in_progress(db, dept_code, academic_year)

    if status == "submitted":
        seal_if_ready(dept_code, academic_year)
    return issues, summary, status


# ---------------------------------------------------------------------------
# HoD / Dean sign-off: before the record goes to the Office as final, the
# Head of the Department approves it, then the Dean — each with name and
# time. The record is final ("sealed") once every stage is submitted and
# both have approved.
# ---------------------------------------------------------------------------

APPROVERS = (("hod", "Head of the Department"), ("dean", "Dean"))


def approvals(submission) -> dict:
    a = (submission or {}).get("approvals")
    return {k: v for k, v in (a or {}).items() if k in dict(APPROVERS) and isinstance(v, dict) and v.get("name")}


def approved(submission) -> bool:
    a = approvals(submission)
    return all(k in a for k, _ in APPROVERS)


def finished_programmes(submission, dept=None) -> list:
    """The programmes whose own steps are all submitted (Course Revision the
    last) — the ones the record goes with; the rest follow on their own."""
    stage = next(s for s in STAGE_BY_KEY.values() if s.get("parts"))
    out = []
    for p in programmes_of(submission, dept):
        code = p["programme_code"]
        if all(part_status(submission, code, k) == "submitted"
               for k in stage["parts"] if not STAGE_BY_KEY[k].get("optional")):
            out.append(code)
    return out


def all_submitted(submission) -> bool:
    """Every stage submitted; for the programmes, at least one finished —
    a programme not yet finished is submitted on its own later."""
    for k in STAGE_KEYS:
        if STAGE_BY_KEY[k].get("parts"):
            if not finished_programmes(submission):
                return False
        elif compute_status(submission, k) != "submitted":
            return False
    return True


def seal_if_ready(dept_code, academic_year):
    """Final once every stage is submitted and the HoD and the Dean have approved."""
    db = get_db()
    fresh = db.submissions.find_one({"dept_code": dept_code, "academic_year": academic_year})
    if fresh and fresh.get("status") != "sealed" and approved(fresh) and all_submitted(fresh):
        db.submissions.update_one({"_id": fresh["_id"]}, {"$set": {"status": "sealed", "sealed_at": now()}})
        return True
    return False


def approve(dept_code, academic_year, role, name, person=None):
    """The HoD (first) or the Dean approves the record."""
    if role not in dict(APPROVERS):
        raise ValueError(role)
    sub = get_or_create_submission(dept_code, academic_year)
    if role == "dean" and "hod" not in approvals(sub):
        raise ValueError("The Head of the Department approves first.")
    get_db().submissions.update_one({"_id": sub["_id"]}, {"$set": {
        f"approvals.{role}": {"name": name, "at": now(), "person": person or {}}, "updated_at": now()}})
    seal_if_ready(dept_code, academic_year)


def withdraw_approval(dept_code, academic_year, role):
    """Take an approval back (the HoD's takes the Dean's with it)."""
    unset = {"approvals.dean": ""} if role == "dean" else {"approvals": ""}
    get_db().submissions.update_one({"dept_code": dept_code, "academic_year": academic_year},
                                    {"$unset": unset, "$set": {"updated_at": now()}})


def clear_approvals(dept_code, academic_year):
    """Sent back by the Office: the corrected record is approved again."""
    get_db().submissions.update_one({"dept_code": dept_code, "academic_year": academic_year},
                                    {"$unset": {"approvals": ""}})


def approval_lines(submission) -> list:
    """[("Head of the Department", "Dr. X", "19 Nov 2026, 10:42 AM"), …] for the documents."""
    a = approvals(submission)
    out = []
    for k, label in APPROVERS:
        if k in a:
            at = a[k].get("at")
            out.append((label, a[k]["name"], to_ist(at).strftime("%d %b %Y, %I:%M %p") if at else ""))
    return out


def return_stage(dept_code, academic_year, stage_key, note, actor="", programme_code=None):
    """Office of Academic Affairs sends a submitted stage back for correction."""
    clear_approvals(dept_code, academic_year)
    stage = STAGE_BY_KEY.get(stage_key) or {}
    if stage.get("parts"):
        # every submitted part goes back — or just one programme's
        sub = get_or_create_submission(dept_code, academic_year)
        update = {"status": "in_progress", "updated_at": now()}
        for p in programmes_of(sub):
            code = p["programme_code"]
            if programme_code and code != programme_code:
                continue
            for part in stage["parts"]:
                if programme_stage_state(sub, code, part).get("status") == "submitted":
                    path = f"programmes.{code}.{part}"
                    update[f"{path}.status"] = "returned"
                    update[f"{path}.returned_note"] = note
                    update[f"{path}.returned_by"] = actor
                    update[f"{path}.returned_at"] = now()
        get_db().submissions.update_one({"_id": sub["_id"]}, {"$set": update})
        return
    get_db().submissions.update_one(
        {"dept_code": dept_code, "academic_year": academic_year},
        {"$set": {f"stages.{stage_key}.status": "returned",
                  f"stages.{stage_key}.returned_note": note,
                  f"stages.{stage_key}.returned_by": actor,
                  f"stages.{stage_key}.returned_at": now(),
                  "status": "in_progress",
                  "updated_at": now()}})


# A department may open its own submitted stage (or programme part) again,
# up to this many times each; after that the Office sends it back.
REOPEN_LIMIT = 3


def reopens_left(state) -> int:
    return max(0, REOPEN_LIMIT - int((state or {}).get("reopens") or 0))


def open_for_skills(stage_key, state) -> list:
    """What the skill mapping of a submitted Syllabus still needs."""
    from .schema import has_skill_mapping
    from .skills import skill_gaps
    if (state or {}).get("status") != "submitted" or not has_skill_mapping(stage_key):
        return []
    return skill_gaps(state.get("data"))


def open_for_po(stage_key, state, programme=None) -> list:
    """Law: what the PO mapping of a submitted Curriculum still needs."""
    if (state or {}).get("status") != "submitted" or stage_key != "prog_curriculum" or not (programme or {}).get("law"):
        return []
    from .law import po_gaps
    return po_gaps(state.get("data"), programme.get("level") == "PG")


def po_to_add(submission, department=None) -> list:
    """Law's Curricula submitted before the PO mapping was asked, for the
    department's reminder: [{code, name, key, title, left}]."""
    from .law import is_law
    if (submission or {}).get("status") == "sealed" or not is_law(department):
        return []
    out = []
    for p in programmes_of(submission, department):
        left = open_for_po("prog_curriculum", programme_stage_state(submission, p["programme_code"], "prog_curriculum"), p)
        if left:
            out.append({"code": p["programme_code"], "name": p.get("programme_name") or p["programme_code"],
                        "key": "prog_curriculum", "title": STAGE_BY_KEY["prog_curriculum"]["title"], "left": len(left)})
    return out


def skills_to_add(submission, department=None) -> list:
    """The Syllabi submitted before their skill mapping was done, for the
    department's reminder: [{code, name, key, title, left}]. None once the
    record is final (the Office sends it back to change it)."""
    if (submission or {}).get("status") == "sealed":
        return []
    stage_def = next(s for s in STAGES if s.get("parts"))
    out = []
    for p in programmes_of(submission, department):
        for key in parts_for(stage_def, programme=p):
            left = open_for_skills(key, programme_stage_state(submission, p["programme_code"], key))
            if left:
                out.append({"code": p["programme_code"], "name": p.get("programme_name") or p["programme_code"],
                            "key": key, "title": STAGE_BY_KEY[key]["title"], "left": len(left)})
    return out


def reopen_by_department(dept_code, academic_year, stage_key, programme_code=None, actor=""):
    """The department opens a submitted stage — or one programme's part —
    for editing again: it becomes a draft, its data kept. Returns
    (reopens left, None) or (None, why not)."""
    stage = STAGE_BY_KEY.get(stage_key)
    if not stage or stage.get("parts"):
        return None, "This stage cannot be opened again."
    sub = get_or_create_submission(dept_code, academic_year)
    if sub.get("status") == "sealed":
        return None, ("The record is complete and approved by the HoD and the Dean. "
                      "Ask the Office of Academic Affairs to send it back.")
    if stage.get("parent"):
        if not programme_code:
            return None, "Choose the programme."
        state, path = programme_stage_state(sub, programme_code, stage_key), f"programmes.{programme_code}.{stage_key}"
    else:
        state, path = stage_state(sub, stage_key), f"stages.{stage_key}"
    if state.get("status") != "submitted":
        return None, "Only a submitted stage can be opened again."
    # to add the skill mapping it was submitted without: not one of the three
    free = bool(open_for_skills(stage_key, state))
    if not free and stage_key == "prog_curriculum":
        dept = get_db().departments.find_one({"dept_code": dept_code})
        prog = next((p for p in programmes_of(sub, dept) if p["programme_code"] == programme_code), None)
        free = bool(open_for_po(stage_key, state, prog))         # Law: to add its PO mapping
    if reopens_left(state) <= 0 and not free:
        return None, (f"You have already opened this stage again {REOPEN_LIMIT} times. "
                      "Ask the Office of Academic Affairs to send it back.")
    get_db().submissions.update_one(
        {"_id": sub["_id"]},
        {"$set": {f"{path}.status": "draft", f"{path}.reopened_at": now(), f"{path}.reopened_by": actor,
                  "status": "in_progress", "updated_at": now()},
         "$inc": {f"{path}.reopens": 0 if free else 1},
         "$unset": {f"{path}.returned_note": ""}})
    # changed again: the HoD and the Dean approve the corrected record
    clear_approvals(dept_code, academic_year)
    return reopens_left({"reopens": int(state.get("reopens") or 0) + (0 if free else 1)}), None


def unlock_stage(dept_code, academic_year, stage_key, actor=""):
    """Admin override: force a stage open without submitting its predecessor."""
    get_db().submissions.update_one(
        {"dept_code": dept_code, "academic_year": academic_year},
        {"$set": {f"stages.{stage_key}.status": "open",
                  f"stages.{stage_key}.force_opened_by": actor,
                  f"stages.{stage_key}.force_opened_at": now(),
                  "updated_at": now()}}, upsert=True)


def prefill_for(stage_key, department, academic_year, programme=None, submission=None,
                readonly_only=False):
    """Values a stage opens with: from the department master or the programme
    ("prefill"), from the programme it is filed for ("prefill_programme"), or
    standing university wording ("prefill_text").

    With readonly_only, just the read-only fields — refreshed on every open
    so a changed BoS date or degree shows up everywhere it is copied."""
    stage = STAGE_BY_KEY.get(stage_key) or {}
    source = dict(department or {})
    source["academic_year"] = academic_year
    if source.get("online") and not source.get("school"):
        source["school"] = source.get("dept_name") or "JAIN Online"   # JAIN Online: no school of its own
    info = (stage_state(submission or {}, "dept_info").get("data") or {}).get("identity") or {}
    if info.get("dept_name"):
        source["dept_name"] = info["dept_name"]
    meeting = (stage_state(submission or {}, "bos_documents").get("data") or {}).get("meeting") or {}
    source["bos_date"] = meeting.get("bos_date")
    if programme:
        source.update({k: v for k, v in programme.items() if v not in (None, "")})
        source["specialisation"] = programme.get("specialisation") or "—"
    # the batch a programme's curriculum is for: the current batch's first
    # year to the year the programme ends
    from .schema import batch_start, degree_years
    start = batch_start(batches()["current"])
    years = degree_years((programme or {}).get("degree_level"))
    if start:
        source["batch_auto"] = f"{start}-{start + years}" if years else batches()["current"].replace("–", "-")
    # the year this revision is approved: the BoS meeting's, else the current batch's
    bos_year = str(source.get("bos_date") or "")[:4]
    source["revision_year"] = bos_year if bos_year.isdigit() else (str(start) if start else "")
    prog = dict(programme or {})
    try:
        prog["duration_months"] = int(float(prog.get("duration_years"))) * 12
    except (TypeError, ValueError):
        pass
    out = {}
    for section in stage.get("sections", []):
        if section.get("type") == "programme_list":
            out[section["key"]] = catalogue_rows(department)
            continue
        if section.get("type") != "fields":
            continue
        vals = {}
        for f in section.get("fields", []):
            if readonly_only and f.get("type") != "readonly" and not section.get("frozen"):
                continue
            key = f.get("prefill")
            pkey = f.get("prefill_programme", f["name"] if programme else None)
            if key and source.get(key) not in (None, ""):
                vals[f["name"]] = source[key]
            elif pkey and prog.get(pkey) not in (None, ""):
                vals[f["name"]] = prog[pkey]
            # "prefill_text" is shown as the placeholder and stands in for an
            # empty box when submitting (apply_defaults) — it is not a value
        if vals:
            out[section["key"]] = vals
    return out


MASTER_FIELDS = ("programme_code", "programme_name", "degree", "year_introduced",
                 "category", "minors")


def workbook_programmes(department):
    """The department's programmes as the Office of Academic Affairs workbook lists them."""
    everyone = list(get_db().departments.find({}, {"dept_name": 1, "campus": 1}))
    return [{k: r.get(k, "") for k in MASTER_FIELDS}
            for r in catalogue.programmes_for(department or {}, everyone)]


def master_programmes(department):
    """The department's own programme list, kept from year to year: the one
    the Office set on its Edit page (Departments › Edit), or else the
    workbook's."""
    kept = (department or {}).get("programmes_master")
    if isinstance(kept, list):
        return [{k: r.get(k, "") for k in MASTER_FIELDS} for r in kept if isinstance(r, dict)]
    return workbook_programmes(department)


def catalogue_rows(department, offered=False):
    """The department's programmes (its own list, or the workbook's), as
    rows of the Programmes offered list. Each starts not offered: the
    department ticks the ones it runs ("keep" is ticked, "remove" is not)."""
    return [{**r, "source": "catalogue", "decision": "keep" if offered else "remove"}
            for r in master_programmes(department)]


def programme_list(submission, department):
    """Department Information's Programmes offered for the year, every row —
    run this year or not — and whether the list was ever saved. Never saved,
    it is the Office's catalogue, each counted as run (as programmes_of does)."""
    data = stage_state(submission, "dept_info").get("data") or {}
    rows = data.get("programmes_offered") if isinstance(data, dict) else None
    if isinstance(rows, list):
        return [dict(r) for r in rows if isinstance(r, dict)], True
    return catalogue_rows(department, offered=True), False


def save_programme_list(dept_code, academic_year, rows):
    """The Office's change to a department's Programmes offered, for that year."""
    db = get_db()
    sub = get_or_create_submission(dept_code, academic_year)
    data = stage_state(sub, "dept_info").get("data")
    data = dict(data) if isinstance(data, dict) else {}
    data["programmes_offered"] = rows
    db.submissions.update_one({"_id": sub["_id"]},
                              {"$set": {"stages.dept_info.data": data, "stages.dept_info.updated_at": now(),
                                        "updated_at": now()}})
    return data


def offered_programmes(submission):
    """Programmes offered, as confirmed in Department Information — None if
    that list has never been saved (older records file programmes by hand)."""
    data = stage_state(submission, "dept_info").get("data") or {}
    rows = data.get("programmes_offered")
    if not isinstance(rows, list):
        return None
    return [r for r in rows
            if r.get("decision") != "remove" and str(r.get("programme_code") or "").strip()]


# Only the unambiguous ones: a UG row in the workbook could be three years or
# four, so the department chooses that itself.
_DEGREE_LEVEL = {"PG": "PG - 2 Year", "PG-1Yr": "PG - 1 Year", "PGD": "PG Diploma - 1 Year"}


def sync_programme_rows(existing, offered):
    """Rows for Programme Information, one per programme offered, in that
    order. What was already filled against a code is kept; code and name
    follow Department Information."""
    by_code = {str(r.get("programme_code") or "").strip().upper(): r
               for r in existing or [] if isinstance(r, dict)}
    out = []
    for p in offered:
        code = str(p["programme_code"]).strip()
        row = dict(by_code.get(code.upper()) or {})
        if not row and _DEGREE_LEVEL.get(p.get("degree")):
            row["degree_level"] = _DEGREE_LEVEL[p["degree"]]
        row["programme_code"] = code
        row["programme_name"] = p.get("programme_name") or row.get("programme_name", "")
        out.append(row)
    return out


def course_fill_source(submission, programme_code):
    """Courses for the "fill in all" button in Syllabus: every coded course in
    the programme structure, with its credits and hours (15 teaching weeks)."""
    data = ((submission.get("programmes") or {}).get(programme_code, {})
            .get("prog_curriculum", {}).get("data") or {})
    # the revision is the one this BoS approves: its year is the latest revision
    bos = str(((stage_state(submission, "bos_documents").get("data") or {})
               .get("meeting") or {}).get("bos_date") or "")
    year = bos[:4] if bos[:4].isdigit() else ""
    from .schema import course_info
    out, seen = [], set()
    for r in data.get("semester_structure") or []:
        if not isinstance(r, dict) or r.get("syllabus") == "No":
            continue          # the department said this course has no syllabus
        for code, title in course_options(r.get("course_code"), r.get("course_title")):
            if code.upper() in seen:
                continue
            seen.add(code.upper())
            # its semester, credits, L-T-P-E, contact hours and CA : ESE, as the table has them
            row = {"course_code": code, "course_title": title, **course_info(r)}
            if year:
                row["year_latest"] = year
            out.append(row)
    # the test department's DSE basket: each sub-track's courses, labelled with it; their
    # L-T-P-E, hours and marks from the Track course they stand for in the structure
    from .schema import track_slots
    structure = [x for x in data.get("semester_structure") or [] if isinstance(x, dict)]
    nth = {}
    dept = get_db().departments.find_one({"dept_code": submission.get("dept_code")}) \
        if submission.get("dept_code") else None
    for r, label in basket_courses(data, {"programme_code": programme_code}, dept):
        key = (r.get("elective_track"), r.get("elective_subtrack"), str(r.get("semester")))
        k = nth[key] = nth.get(key, -1) + 1
        slots = track_slots(structure, r.get("semester")) if r.get("semester") else []
        slot = (slots[k] if k < len(slots) else slots[-1]) if slots else {}
        src = {**{f: v for f, v in slot.items() if f not in ("course_code", "course_title", "nep_category")},
               "semester": r.get("semester"), "credits": r.get("credits") if r.get("credits") not in (None, "")
               else slot.get("credits")}
        for code, title in course_options(r.get("course_code"), r.get("course_title")):
            if code.upper() in seen:
                continue
            seen.add(code.upper())
            row = {"course_code": code, "course_title": title, "track": label, **course_info(src)}
            if year:
                row["year_latest"] = year
            out.append(row)
    # each bucket's courses (Minor 1, Specialisation Elective 1 …), typed in its pop-up:
    # semester, L-T-P-E, hours and marks from the bucket's row in the structure
    from .sos import is_choice
    for c, slot, label in slot_courses(structure, popup_courses(data)):
        src = {**{f: v for f, v in slot.items() if f not in ("course_code", "course_title")},
               "credits": c.get("credits") if c.get("credits") not in (None, "") and not is_choice(slot)
               else slot.get("credits")}
        for code, title in course_options(c.get("course_code"), c.get("course_title")):
            if code.upper() in seen:
                continue
            seen.add(code.upper())
            row = {"course_code": code, "course_title": title, "track": label, **course_info(src)}
            if year:
                row["year_latest"] = year
            out.append(row)
    return out


def popup_courses(data):
    """Every course typed in a pop-up: the Minors' (or electives'), and the
    School of Sciences' Major (DSE), SEC (TD/PCL) and Multi-Disciplinary."""
    data = data if isinstance(data, dict) else {}
    return [c for k in ("minors", "choice_courses") if isinstance(data.get(k), list) for c in data[k]]


def slot_courses(rows, minors):
    """[(course, its bucket's row, "Minor 1 · Data Science")]: each coded course
    of the bucket pop-ups (minors) whose bucket row is still in the course list
    — the programme structure, or an earlier batch's course list."""
    slots, n = {}, 0
    for r in rows or []:
        if isinstance(r, dict) and r.get("slot_id") and not str(r.get("course_code") or "").strip() \
                and str(r["slot_id"]) not in slots:
            slots[str(r["slot_id"])] = r
    out = []
    for c in minors or []:
        if not isinstance(c, dict) or not str(c.get("course_code") or "").strip():
            continue
        slot = slots.get(str(c.get("slot_id") or ""))
        if slot is None:
            continue
        name = str(c.get("slot") or slot.get("course_title") or "").strip()
        stream = " › ".join(x for x in (str(c.get(k) or "").strip() for k in ("track_name", "minor_title")) if x)
        # a School of Sciences course has its own L-T-P-E; credits and marks are its row's
        own = {k: c[k] for k in ("l", "t", "p", "e") if c.get(k) not in (None, "")}
        slot = {**slot, **own} if own else slot
        out.append((c, slot, " · ".join(x for x in (name, stream) if x)))
    return out


def basket_courses(curriculum, programme=None, department=None):
    """The DSE basket's coded courses, under a track switched on and one of
    its sub-tracks, each with its label "Professional › Full-Stack". Only a
    programme with Tracks and Sub-tracks counts (has_tracks: any programme of
    a No UGC department with track, a BCA one under UGC with track); a basket
    another programme saved before counts for nothing."""
    from .schema import has_tracks, is_bca, track_tree
    details = ((curriculum or {}).get("details") or {}) if isinstance((curriculum or {}).get("details"), dict) else {}
    who = {**details, **(programme or {})}
    if not (has_tracks(department, who) if department is not None else is_bca(who)):
        return []
    tree = track_tree(details.get("dse_tracks"))
    out = []
    for r in (curriculum or {}).get("dse_basket") or []:
        if not isinstance(r, dict) or not str(r.get("course_code") or "").strip():
            continue
        t, sub = str(r.get("elective_track") or "").strip(), str(r.get("elective_subtrack") or "").strip()
        if t in tree and sub in tree[t]:
            out.append((r, f"{t} › {sub}"))
    return out


def course_options(code, title):
    """An elective pair "A1 / A2" titled "X / Y" is two courses, each with its own syllabus."""
    codes = [c.strip() for c in str(code or "").split("/") if c.strip()]
    titles = [t.strip() for t in str(title or "").split(" / ")]
    if len(titles) != len(codes):
        titles = [str(title or "").strip()] * len(codes)
    return list(zip(codes, titles))


def programme_fill_source(submission, department):
    """Programmes for the "fill in all" button in Programme Information:
    the list confirmed in Department Information, or — if that was never
    saved — the department's programmes from the Office of Academic Affairs
    workbook."""
    offered = offered_programmes(submission)
    if offered is None:
        offered = catalogue_rows(department, offered=True)
    out = []
    for p in offered:
        code = str(p.get("programme_code") or "").strip()
        if not code:
            continue
        row = {"programme_code": code, "programme_name": p.get("programme_name", "")}
        if _DEGREE_LEVEL.get(p.get("degree")):
            row["degree_level"] = _DEGREE_LEVEL[p["degree"]]
        out.append(row)
    return out


def form_data(stage_key, submission, department, academic_year, editable):
    """What a stage's form opens with: the saved draft, with the prefill for
    any section it has never held, and — for Programme Information — the
    programme rows lined up with Department Information. Returns (data,
    synced) where `synced` says the programme rows are fixed by that list."""
    data = dict(stage_state(submission, stage_key).get("data") or {})
    if not editable:
        return data, False
    for key, value in prefill_for(stage_key, department, academic_year).items():
        data.setdefault(key, value)

    synced = False
    stage = STAGE_BY_KEY.get(stage_key) or {}
    for section in stage.get("sections", []):
        if section.get("synced_from") != "dept_info":
            continue
        offered = offered_programmes(submission)
        if offered:
            data[section["key"]] = sync_programme_rows(data.get(section["key"]), offered)
            synced = True
    return data, synced


def _module_text(m):
    """One module of a syllabus sheet as the revision table shows it:
    "Module 1: Title (12 Hrs) — content"."""
    if not isinstance(m, dict):
        return ""
    head = str(m.get("title") or "").strip()
    hrs = str(m.get("hours") or "").strip()
    body = str(m.get("revised") or "").strip()
    first = head + (f" ({hrs} Hrs)" if hrs else "")
    return " — ".join(x for x in (first, body) if x)


def same_course(rows, code, title=""):
    """The same course in another batch's list: the same code, the same code
    without its year (25BCA1C01 and 26BCA1C01), or the same title."""
    code = str(code or "").strip().upper()
    no_year = re.sub(r"^\d{2}", "", code)
    title = str(title or "").strip().lower()
    key = lambda r: str(r.get("course_code") or "").strip().upper()
    return (next((r for r in rows if key(r) == code), None)
            or next((r for r in rows if re.sub(r"^\d{2}", "", key(r)) == no_year), None)
            or (next((r for r in rows if str(r.get("course_title") or "").strip().lower() == title), None)
                if title else None))


def complete_syllabus(c, objectives=""):
    """A sample (or Drive) syllabus sheet made whole for the template: its
    objectives (the programme's Objective, when it has one), each course
    outcome with its Bloom's level (from its opening verb), a CO-PO-PSO
    Mapping, text books and web references — whatever it does not have already."""
    from .schema import OUTCOME_COLUMNS as cols, bloom_level
    title = c.get("course_title") or "the course"
    lines = lambda v: [x.strip() for x in str(v or "").splitlines() if x.strip()]
    if objectives and (not lines(c.get("objectives")) or c.get("objectives") == c.get("_objectives_auto")):
        c["objectives"] = c["_objectives_auto"] = objectives
    elif not lines(c.get("objectives")):
        c["objectives"] = (f"To explain the core concepts and principles of {title}.\n"
                           f"To develop the skills to apply {title} to practical problems.\n"
                           f"To build the ability to analyse and evaluate practice in {title}.")
    if not isinstance(c.get("co_table"), list):
        c["co_table"] = [{"text": t, "bloom": str(bloom_level(t) or 3)} for t in lines(c.get("outcomes"))]
    if not isinstance(c.get("co_po"), list):
        # the sample's PO1-PO9 and PSO1-PSO4: every CO high on the first PO,
        # medium on every third column after it
        c["co_po"] = [{col: "3" if j == 0 else "2" if (j + k) % 3 == 0 else "-" for j, col in enumerate(cols)}
                      for k in range(len(c["co_table"]))]
    if not isinstance(c.get("articulation"), dict):
        # the sample's Articulation: each column's average, as a department would enter it
        art = {}
        for col in cols:
            vals = [int(m[col]) for m in c["co_po"] if isinstance(m, dict) and str(m.get(col)) in ("1", "2", "3")]
            if vals:
                art[col] = f"{sum(vals) / len(vals):.1f}".rstrip("0").rstrip(".")
        c["articulation"] = art
    if not lines(c.get("text_books")):
        c["text_books"] = "\n".join(lines(c.get("books"))[:1]) or "Core text of the discipline, latest edition."
    if not lines(c.get("web_references")):
        c["web_references"] = "University Grants Commission https://www.ugc.gov.in\nSWAYAM https://swayam.gov.in"
    return c


def course_objectives(c, objectives):
    """A course's Course Objectives: its own — or the programme's Objective as
    it is now, while the course has none or still has it as it was put in."""
    own = str(c.get("objectives") or "").strip()
    if objectives and (not own or own == str(c.get("_objectives_auto") or "").strip()):
        return objectives
    return c.get("objectives") or ""


def batch_semesters(key, s=None, programme=None) -> list:
    """The semesters Settings asks an earlier batch for ([] for all of them),
    for this programme (a PG programme's up to its last semester)."""
    b = next((x for x in programme_batches(programme, s) if x["key"] == key), None)
    return list((b or {}).get("semesters") or [])


def _sem(row):
    try:
        return int(float(row.get("semester")))
    except (TypeError, ValueError, AttributeError):
        return None


def in_semesters(rows, sems):
    """The rows in these semesters (all of them when none are given)."""
    rows = [r for r in rows or [] if isinstance(r, dict)]
    return [r for r in rows if _sem(r) in sems] if sems else rows


def batch_revision_rows(data, batch_label, year_latest="", sems=()):
    """An earlier batch's Course Revision, to start from: each course of its
    syllabus, the modules as the batch studied them on both sides — the
    department then changes the revised side."""
    out, seen = [], set()
    year = str(batch_label or "")[:4]
    for c in in_semesters(data.get("courses"), sems):
        code = str(c.get("course_code") or "").strip()
        if not code or code.upper() in seen:
            continue
        seen.add(code.upper())
        row = {"course_code": code, "course_title": c.get("course_title", ""),
               "prev_code": code, "prev_title": c.get("course_title", "")}
        if c.get("semester") not in (None, ""):
            row["semester"] = c["semester"]
        if year.isdigit():
            row["year_previous"] = year
        if year_latest:
            row["year_latest"] = year_latest
        texts = [t for t in (_module_text(m) for m in c.get("modules") or []) if t]
        if texts:
            row["modules"] = [{"previous": t, "revised": t} for t in texts]
        out.append(row)
    return out


def revision_year(submission) -> str:
    """The year a revision is approved: the BoS meeting's, else the current batch's first year."""
    from .schema import batch_start
    bos = str(((stage_state(submission, "bos_documents").get("data") or {})
               .get("meeting") or {}).get("bos_date") or "")
    if bos[:4].isdigit():
        return bos[:4]
    start = batch_start(batches()["current"])
    return str(start) if start else ""


def revision_fill_source(submission, programme_code):
    """Courses for Course Revision's "fill in all": every course of the
    current batch syllabus (or, failing that, of the curriculum), with its
    revised modules from that syllabus and its previous modules, code, title
    and year from the latest earlier batch's syllabus of the same course."""
    progs = (submission.get("programmes") or {}).get(programme_code, {})
    cur = [c for c in ((progs.get("prog_syllabus") or {}).get("data") or {}).get("courses") or []
           if isinstance(c, dict) and str(c.get("course_code") or "").strip()]
    base = {r["course_code"].upper(): r for r in course_fill_source(submission, programme_code)}
    if not cur:
        cur = list(base.values())
    # the earlier batches, latest first
    older = []
    for b in sorted(batches()["existing"], key=lambda b: b["start"], reverse=True):
        bd = (progs.get(b["key"]) or {}).get("data") or {}
        rows = bd.get("courses") or bd.get("batch_courses") or []
        older.append((b["label"][:4], [c for c in rows if isinstance(c, dict)]))
    # the programme structure says which courses are revised in this BoS
    not_revised = set()
    for r in ((progs.get("prog_curriculum") or {}).get("data") or {}).get("semester_structure") or []:
        if isinstance(r, dict) and r.get("revision") == "No":
            not_revised |= {x.strip().upper() for x in str(r.get("course_code") or "").split("/") if x.strip()}
    out = []
    for c in cur:
        code = str(c["course_code"]).strip()
        if code.upper() in not_revised:
            continue
        row = {"course_code": code, "course_title": c.get("course_title", "")}
        b = base.get(code.upper()) or {}
        if b.get("track"):
            row["track"] = b["track"]
        for k in ("semester", "year_latest"):
            if (c.get(k) or b.get(k)) not in (None, ""):
                row[k] = c.get(k) or b.get(k)
        if not row.get("year_latest"):
            # no BoS date yet: the current batch's first year
            from .schema import batch_start
            start = batch_start(batches()["current"])
            if start:
                row["year_latest"] = str(start)
        revised = [_module_text(m) for m in c.get("modules") or []]
        prev, year = None, ""
        for y, courses in older:
            prev = same_course(courses, code, row["course_title"])
            if prev:
                year = y
                break
        previous = [_module_text(m) for m in (prev or {}).get("modules") or []]
        n = max(len(revised), len(previous))
        if n:
            row["modules"] = [{"previous": previous[i] if i < len(previous) else "",
                               "revised": revised[i] if i < len(revised) else ""} for i in range(n)]
        if prev:
            row["year_previous"] = year
            row["prev_code"] = prev.get("course_code", "")
            row["prev_title"] = prev.get("course_title", "")
        out.append(row)
    return out


def previous_courses(submission, programme_code) -> dict:
    """Each course's previous version, for its revision in the Syllabus:
    the same course (same_course) in the latest earlier batch that has it.
    {COURSE CODE: {year, code, title, modules: ["Title (N Hrs) — content", …]}},
    keyed by the current syllabus's (or curriculum's) course codes. Not in
    this programme's earlier batches, a course also taught in another
    programme takes its version there (with "programme"). A course with no
    earlier version anywhere has its previous version typed by hand, or is
    "Revision: No" in the structure (a new course, nothing to revise)."""
    allp = submission.get("programmes") or {}
    progs = allp.get(programme_code, {})
    cur = [c for c in ((progs.get("prog_syllabus") or {}).get("data") or {}).get("courses") or []
           if isinstance(c, dict) and str(c.get("course_code") or "").strip()]
    cur += course_fill_source(submission, programme_code)

    def older_of(p):
        out = []
        for b in sorted(batches()["existing"], key=lambda b: b["start"], reverse=True):
            bd = (p.get(b["key"]) or {}).get("data") or {}
            rows = bd.get("courses") or bd.get("batch_courses") or []
            out.append((b["label"][:4], [c for c in rows if isinstance(c, dict)]))
        return out
    # this programme's earlier batches first; then — a course also taught in
    # another programme of the department — that programme's earlier batches
    sources = [(None, older_of(progs))] + [(code, older_of(p)) for code, p in sorted(allp.items())
                                            if code != programme_code and isinstance(p, dict)]
    out = {}
    for c in cur:
        code = str(c["course_code"]).strip().upper()
        if code in out:
            continue
        for other, older in sources:
            for y, courses in older:
                prev = same_course(courses, code, c.get("course_title", ""))
                if prev:
                    out[code] = {"year": y, "code": prev.get("course_code", ""), "title": prev.get("course_title", ""),
                                 "modules": [_module_text(m) for m in prev.get("modules") or []]}
                    if other:
                        out[code]["programme"] = other
                    break
            if code in out:
                break
    return out


def previous_skills(submission, programme_code, stage_key) -> dict:
    """Each course's skill mapping in the batch before (the latest one that
    has it), to show beside this batch's: {COURSE CODE: {year, code, title,
    modules: [{title, spans}], cos: [{text, skill}]}}."""
    from .skills import valid_spans
    allp = submission.get("programmes") or {}
    mine = allp.get(programme_code) or {}
    data = lambda p, k: ((p.get(k) or {}).get("data") or {})
    this = STAGE_BY_KEY.get(stage_key) or {}
    existing = sorted(batches()["existing"], key=lambda b: b["start"], reverse=True)
    if this.get("existing_batch"):
        start = next((b["start"] for b in existing if b["key"] == stage_key), 0)
        existing = [b for b in existing if b["start"] < start]
        cur = list(data(mine, stage_key).get("batch_courses") or [])
    else:
        cur = list(course_fill_source(submission, programme_code))
    cur += data(mine, stage_key).get("courses") or []

    def mapped(c):
        return isinstance(c, dict) and any(valid_spans(m) for m in c.get("modules") or [] if isinstance(m, dict))
    # this programme's own batches first, then the department's other programmes'
    older = [(b["label"], [c for c in data(p, b["key"]).get("courses") or [] if mapped(c)])
             for p in [mine] + [p for k, p in sorted(allp.items()) if k != programme_code and isinstance(p, dict)]
             for b in existing]
    older = [x for x in older if x[1]]
    out = {}
    for c in cur if older else []:
        code = str((c or {}).get("course_code") or "").strip().upper() if isinstance(c, dict) else ""
        if not code or code in out:
            continue
        for label, courses in older:
            was = same_course(courses, code, c.get("course_title", ""))
            if was:
                out[code] = {"year": label, "code": was.get("course_code", ""), "title": was.get("course_title", ""),
                             "modules": [{"title": m.get("title", ""), "spans": valid_spans(m) or []}
                                         for m in was.get("modules") or [] if isinstance(m, dict)],
                             "cos": [{"text": x.get("text", ""), "skill": x.get("skill", "")
                                      if x.get("skill_text") == x.get("text") else ""}
                                     for x in was.get("co_table") or [] if isinstance(x, dict) and x.get("text")]}
                break
    return out


def not_revised_codes(submission, programme_code) -> set:
    """The courses the programme structure marks "Revision: No"."""
    progs = (submission.get("programmes") or {}).get(programme_code, {})
    out = set()
    for r in ((progs.get("prog_curriculum") or {}).get("data") or {}).get("semester_structure") or []:
        if isinstance(r, dict) and r.get("revision") == "No":
            out |= {x.strip().upper() for x in str(r.get("course_code") or "").split("/") if x.strip()}
    return out


# the two answers to "changed less or greater than 30%?" ("New course" is gone:
# a course not revised is "Revision: No" in the Programme structure)
REVISION_BANDS = {"major": "Changed more than 30%", "minor": "Changed less than 30%"}


def course_revisable(row, prev, not_revised) -> bool:
    """A course revised in the Syllabus: it has an earlier version (or
    previous text typed in), or the department answered less / greater than
    30% for it — and the structure does not say "Revision: No". A course
    with no previous version found is asked less or greater than 30% all the
    same, and its previous version is typed by hand; a new course that is not
    revised is set to "Revision: No" in the structure."""
    code = str(row.get("course_code") or "").strip().upper()
    if code in not_revised:
        return False
    if row.get("rev_band") in ("major", "minor"):
        return True
    return bool(prev.get(code)) or any(str((m or {}).get("previous") or "").strip()
                                       for m in row.get("modules") or [] if isinstance(m, dict))


def revision_from_syllabus(submission, programme_code, syllabus) -> dict:
    """Course Revision, built from the Syllabus: for each course revised
    there, its modules previous vs revised with each module's % of change,
    the course average, and the years — as the Course Revision document and
    the Office's figures read it."""
    from .schema import batch_start
    prev = previous_courses(submission, programme_code)
    skip = not_revised_codes(submission, programme_code)
    year_now = revision_year(submission) or str(batch_start(batches()["current"]) or "")
    courses = []
    for r in (syllabus or {}).get("courses") or []:
        if not isinstance(r, dict) or not str(r.get("course_code") or "").strip():
            continue
        if not course_revisable(r, prev, skip):
            continue
        p = prev.get(str(r["course_code"]).strip().upper()) or {}
        mods = []
        for k, m in enumerate(r.get("modules") or []):
            if not isinstance(m, dict):
                continue
            pm = p.get("modules") or []
            before = str(m.get("previous") or "").strip() or (pm[k] if k < len(pm) else "")
            pct = m.get("pct")
            mods.append({"previous": before, "revised": _module_text(m),
                         "pct": pct if pct not in (None, "") else None, "pct_manual": pct not in (None, "")})
        filled = [x for x in mods if x["revised"] and x["pct"] is not None]
        try:
            avg = round(sum(float(x["pct"]) for x in filled) / len(filled), 2) if filled else None
        except (TypeError, ValueError):
            avg = None
        row = {"course_code": r["course_code"], "course_title": r.get("course_title", ""),
               "semester": r.get("semester", ""), "year_latest": str(r.get("year_latest") or year_now),
               "year_previous": str(r.get("year_previous") or p.get("year") or ""),
               "prev_code": r.get("prev_code") or p.get("code", ""),
               "prev_title": r.get("prev_title") or p.get("title", ""),
               "rev_band": r.get("rev_band") or "", "modules": mods, "avg_change": avg}
        if r.get("track"):
            row["track"] = r["track"]
        courses.append(row)
    return {"courses": courses}


def adopt_revision(submission, programme_code, syllabus) -> dict:
    """A syllabus with each course's revision answers kept: what was typed
    before on the Course Revision page (each module's % of change and its
    previous text) brought into the Syllabus rows where they have none, and
    a course with every module's % typed but no band given the band its
    average says (above 30% is "more than 30%")."""
    if not isinstance(syllabus, dict):
        return syllabus
    old = (((submission or {}).get("programmes") or {}).get(programme_code) or {}).get("prog_revision") or {}
    before = {str(r.get("course_code") or "").strip().upper(): r
              for r in ((old.get("data") or {}).get("courses") or []) if isinstance(r, dict)}
    for r in syllabus.get("courses") or []:
        if not isinstance(r, dict):
            continue
        mods = [m for m in r.get("modules") or [] if isinstance(m, dict)
                and str(m.get("revised") or m.get("title") or "").strip()]
        was = before.get(str(r.get("course_code") or "").strip().upper())
        if was and not any(m.get("pct") not in (None, "") for m in mods):
            for m, w in zip(mods, [w for w in was.get("modules") or [] if isinstance(w, dict)]):
                if w.get("pct") not in (None, ""):
                    m["pct"] = w["pct"]
                # previous text only beside a module's content (alone, it is refused)
                if w.get("previous") and not m.get("previous") and str(m.get("revised") or "").strip():
                    m["previous"] = w["previous"]
            for k in ("year_previous", "prev_code", "prev_title"):
                if was.get(k) and not r.get(k):
                    r[k] = was[k]
        if r.get("rev_band") in REVISION_BANDS:
            continue
        typed = [m for m in mods if str(m.get("revised") or m.get("title") or "").strip()]
        try:
            pcts = [float(m["pct"]) for m in typed if m.get("pct") not in (None, "")]
        except (TypeError, ValueError):
            continue
        if typed and len(pcts) == len(typed):
            r["rev_band"] = "major" if sum(pcts) / len(pcts) > 30 else "minor"
    return syllabus


def revision_gaps(submission, programme_code, syllabus) -> list:
    """What a syllabus still needs for each course's revision: the band
    (more or less than 30%) and each module's % of change."""
    prev = previous_courses(submission, programme_code)
    skip = not_revised_codes(submission, programme_code)
    out = []
    for r in (syllabus or {}).get("courses") or []:
        if not isinstance(r, dict) or not str(r.get("course_code") or "").strip():
            continue
        if not course_revisable(r, prev, skip):
            continue
        name = f"{r['course_code']} {r.get('course_title') or ''}".strip()
        if r.get("rev_band") not in ("major", "minor"):
            out.append(f"{name}: say whether the course changed more or less than 30% (Revision).")
            continue
        missing = [str(k + 1) for k, m in enumerate(r.get("modules") or [])
                   if isinstance(m, dict) and str(m.get("revised") or m.get("title") or "").strip()
                   and m.get("pct") in (None, "")]
        if missing:
            out.append(f"{name}: type the % of change of module {', '.join(missing)} (Revision).")
    return out


def _sync_revision(db, dept_code, academic_year, programme_code, syllabus, status):
    """Course Revision follows the Syllabus: rebuilt from it on every save
    and submit, with the Syllabus's status."""
    sub = db.submissions.find_one({"dept_code": dept_code, "academic_year": academic_year})
    if not sub:
        return
    path = f"programmes.{programme_code}.prog_revision"
    old = (((sub.get("programmes") or {}).get(programme_code) or {}).get("prog_revision") or {}).get("data")
    data = {**(old if isinstance(old, dict) else {}), **revision_from_syllabus(sub, programme_code, syllabus)}
    upd = {f"{path}.data": data, f"{path}.status": status, f"{path}.updated_at": now()}
    if status == "submitted":
        upd[f"{path}.submitted_at"] = now()
    db.submissions.update_one({"_id": sub["_id"]}, {"$set": upd, "$min": {f"{path}.started_at": now()}})


def stage_timing(state):
    """When a stage was started, submitted, and how long it took, in words."""
    started, done = state.get("started_at"), state.get("submitted_at")
    took = ""
    if started and done and done >= started:
        secs = int((done - started).total_seconds())
        days, rest = divmod(secs, 86400)
        hours, rest = divmod(rest, 3600)
        mins = rest // 60
        parts = [f"{days} day{'s' if days != 1 else ''}"] if days else []
        if hours:
            parts.append(f"{hours} hr")
        if mins and not days:
            parts.append(f"{mins} min")
        took = " ".join(parts) or "under a minute"
    fmt = lambda d: to_ist(d).strftime("%d %b %Y, %H:%M") if d else ""
    return {"started": fmt(started), "submitted": fmt(done), "took": took,
            "returned": fmt(state.get("returned_at")), "updated": fmt(state.get("updated_at"))}

