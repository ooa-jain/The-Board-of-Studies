"""Incomplete mail: departments that submitted with the skill mapping not done,
or with no track, and a mail asking them to complete it.

Only what is submitted is looked at, and nothing a department saved is changed.
Who can get the mail (`choices`), each ticked by the Office:
- HoD, SPOC and CC from the Office's mailing list (an Excel file, read once: only
  names and addresses are kept in `mail_list`; its Password column is never read);
- the people who filled the portal on the department's login (`people`)."""

from __future__ import annotations

import io
import re
import smtplib
import threading
from datetime import timedelta

from .db import audit, get_db, now, to_ist

HOLD = timedelta(minutes=30)              # a department is not mailed twice at once
KINDS = {"hod": "HoD", "spoc": "SPOC", "filled": "Filled by", "cc": "CC"}
FIRST_TRACK_SEMESTER = 5                  # a batch whose semesters end before it has no tracks yet
_MAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")


# ---------------------------------------------------------------------------
# what is left
# ---------------------------------------------------------------------------

def _part_name(key) -> str:
    from .schema import STAGE_BY_KEY
    from .workflow import batches
    if key == "prog_curriculum":
        return "Curriculum"
    return "Syllabus, Batch " + (batches()["current"] if key == "prog_syllabus" else STAGE_BY_KEY[key].get("batch", ""))


def track_gap(key, data, programme, dept, semesters=()) -> str:
    """What the tracks of a submitted Curriculum (or an earlier batch) need, or ""."""
    from .schema import STAGE_BY_KEY, has_tracks, is_pg, track_tree
    from .workflow import basket_courses
    if key != "prog_curriculum" and not STAGE_BY_KEY[key].get("existing_batch"):
        return ""
    if is_pg(programme.get("degree_level")) or programme.get("level") in ("PG", "PGD") or not has_tracks(dept, programme):
        return ""
    if semesters and max(semesters) < FIRST_TRACK_SEMESTER:
        return ""
    details = (data or {}).get("details")
    if not any(track_tree((details if isinstance(details, dict) else {}).get("dse_tracks")).values()):
        return "no track added"
    return "" if basket_courses(data, programme, dept) else "track named, no courses added"


def gaps(submission, dept) -> dict:
    """{"skills": [line], "tracks": [line]} over the department's submitted pages."""
    from .schema import STAGE_BY_KEY, has_skill_mapping
    from .skills import skill_count
    from .workflow import (open_for_skills, parts_for, programme_batches, programme_stage_state, programmes_of,
                           use_department)
    use_department(dept)
    out = {"skills": [], "tracks": []}
    for p in programmes_of(submission or {}, dept):
        code, name = p["programme_code"], p.get("display_name") or p.get("programme_name")
        sems = {b["key"]: b["semesters"] for b in programme_batches(p)}
        for key in parts_for(STAGE_BY_KEY["curriculum"], programme=p):
            st = programme_stage_state(submission or {}, code, key)
            if st.get("status") != "submitted":
                continue
            where = f"{name}, {_part_name(key)}"
            left = len(open_for_skills(key, st)) if has_skill_mapping(key) else 0
            if left:
                out["skills"].append(f"{where}: {left} of {skill_count(st.get('data'))[1]} courses left")
            track = track_gap(key, st.get("data"), p, dept, sems.get(key) or ())
            if track:
                out["tracks"].append(f"{where}: {track}".replace("Syllabus, Batch", "Batch"))
    return out


# ---------------------------------------------------------------------------
# who can get it
# ---------------------------------------------------------------------------

def addresses(v) -> list[str]:
    """The addresses in a cell, however they were typed: "Dr X <x@y>", "a@y, b@y"."""
    out = []
    for a in _MAIL.findall(str(v or "")):
        if a.lower() not in [x.lower() for x in out]:
            out.append(a)
    return out


def _norm(v) -> str:
    return " ".join(str(v or "").lower().split())


def read_list(blob) -> dict | None:
    """{username: {"name", "hod", "spoc", "cc"}} from the mailing list as Excel: the HoD
    from the tab with Username and Email; the SPOCs and CC from the "BoS Mail" tab (its To,
    without the HoD). None when no tab has them. The Password column is never read."""
    from openpyxl import load_workbook
    main, bos = {}, {}
    for ws in load_workbook(io.BytesIO(blob), read_only=True, data_only=True).worksheets:
        rows = list(ws.iter_rows(max_row=1000, max_col=40, values_only=True))
        at = next((i for i, r in enumerate(rows[:15]) if {"department", "username"} <= {_norm(c) for c in r}), None)
        if at is None:
            continue
        heads = [_norm(c) for c in rows[at]]
        get = lambda r, h: r[heads.index(h)] if h in heads and heads.index(h) < len(r) else None
        into = main if "email" in heads and not main else bos if "to" in heads and not bos else None
        for r in rows[at + 1:] if into is not None else []:
            user = _norm(get(r, "username"))
            if user:
                into[user] = {"name": str(get(r, "department") or "").strip(), "hod_name": str(get(r, "hod name") or "").strip(),
                              "to": addresses(get(r, "email" if into is main else "to")), "cc": addresses(get(r, "cc"))}
    if not main and not bos:
        return None
    out = {}
    for user in {**main, **bos}:
        m, b = main.get(user), bos.get(user)
        hod = m["to"] if m else []
        low = {a.lower() for a in hod}
        out[user] = {"name": (m or b)["name"], "cc": (b or m)["cc"],
                     "hod": [{"name": m["hod_name"] if len(hod) == 1 else "", "email": a} for a in hod],
                     "spoc": [{"name": "", "email": a} for a in (b["to"] if b else []) if a.lower() not in low]}
    return out


def save_list(found: dict, depts: list[dict]) -> tuple[int, list[str]]:
    """Keep the addresses of `depts`, matched by login. Returns how many were
    found, and the rows whose login no department has."""
    db = get_db()
    n = 0
    for d in depts:
        rec = found.get(_norm(d.get("username"))) if d.get("username") else None
        n += bool(rec)
        keep = {k: (rec or {}).get(k) or [] for k in ("hod", "spoc", "cc")}
        db.mail_list.update_one({"dept_code": d["dept_code"]}, {"$set": keep}, upsert=True)
    known = {_norm(d.get("username")) for d in db.departments.find({}, {"username": 1})}
    return n, [f"{r['name']} ({u})" for u, r in found.items() if u not in known]


def choices(rec: dict | None, people: list[dict]) -> list[dict]:
    """[{kind, name, email}]: each address once, under the first kind it has."""
    rec, seen, out = rec or {}, set(), []
    for kind, rows in (("hod", rec.get("hod")), ("spoc", rec.get("spoc")), ("filled", people),
                       ("cc", [{"email": a} for a in rec.get("cc") or []])):
        for p in rows or []:
            a = str(p.get("email") or "").strip()
            if _MAIL.fullmatch(a) and a.lower() not in seen:
                seen.add(a.lower())
                out.append({"kind": kind, "name": p.get("name") or "", "email": a})
    return out


# ---------------------------------------------------------------------------
# the mail
# ---------------------------------------------------------------------------

def compose(dept_name: str, left: dict, portal: str = "") -> tuple[str, str]:
    """(subject, body): only what is left is spoken of."""
    skills, tracks = left["skills"], left["tracks"]
    what = "Skill mapping and track" if skills and tracks else "Skill mapping" if skills else "Track"
    block = lambda title, lines: f"\n\n{title}\n" + "\n".join("• " + x for x in lines) if lines else ""
    how = []
    if skills:
        how.append("Skill mapping: open the Syllabus, press \"Add the skill mapping\", extract the skill mapping of each "
                   "course, check it and acknowledge it, then submit again.")
    if tracks:
        how.append("Track: open the Curriculum (or the earlier batch), press \"Edit again\", add the track, its sub-tracks "
                   "and courses, then submit again.")
    return (f"BoS Portal: {what} to be completed | " + " ".join(str(dept_name or "").split()),
            "Dear Sir/Madam,\n\nThank you for submitting your BoS details in the portal. We see that the following is yet "
            "to be completed:"
            + block("Skill mapping is not done", skills) + block("Track is not added", tracks)
            + "\n\nPlease go through it, complete it and check it once.\n\n" + "\n\n".join(how)
            + (f"\n\nOpen the BoS Portal: {portal}" if portal else "")
            + "\n\nFor any help, raise a ticket under \"Query\" in the portal."
            + "\n\n— Office of Academic Affairs\nJAIN (Deemed-to-be University)")


def sample(portal: str = "") -> tuple[str, str]:
    """The mail for a made-up department: the test mail."""
    return compose("Department of Demonstration", {
        "skills": ["Bachelor of Computer Applications, Syllabus, Batch 2027–2028: 4 of 12 courses left"],
        "tracks": ["Bachelor of Computer Applications, Curriculum: no track added"]}, portal)


# ---------------------------------------------------------------------------
# sending
# ---------------------------------------------------------------------------

def is_sending(rec: dict | None) -> bool:
    at = (rec or {}).get("sending")
    return bool(at and to_ist(at) > now() - HOLD)


def send(mails: list[dict], actor: str) -> int:
    """Send in the background; each department is taken once, so a second click
    (or a second person) does not mail it again. Returns how many were taken."""
    from flask import current_app
    db, mine = get_db(), []
    for m in mails:
        db.mail_list.update_one({"dept_code": m["dept_code"]}, {"$setOnInsert": {"hod": [], "spoc": [], "cc": []}}, upsert=True)
        free = {"dept_code": m["dept_code"], "$or": [{"sending": None}, {"sending": {"$lte": now() - HOLD}}]}
        if db.mail_list.update_one(free, {"$set": {"sending": now()}}).modified_count:
            mine.append(m)
    app = current_app._get_current_object()
    if app.config.get("TESTING"):
        _deliver(app, mine, actor)
    elif mine:
        threading.Thread(target=_deliver, args=(app, mine, actor), daemon=True).start()
    return len(mine)


def _deliver(app, mails, actor) -> None:
    from . import notify
    from .queries import mail_error
    stop = ""
    with app.app_context():
        db = get_db()
        for m in mails:
            why, refused = stop, []
            if not stop:
                try:
                    refused = notify.deliver_mail(m["to"], m["subject"], m["body"], app.config, cc=m["cc"]) or []
                except Exception as e:
                    why = mail_error(e)
                    if isinstance(e, (smtplib.SMTPAuthenticationError, RuntimeError)):
                        stop = why                 # the mailbox itself is refused: do not try it 30 times
            last = {"at": now(), "by": actor, "to": m["to"], "cc": m["cc"], "status": "failed" if why else "sent",
                    "why": why or ("Not accepted: " + ", ".join(refused) if refused else "")}
            db.mail_list.update_one({"dept_code": m["dept_code"]}, {"$set": {"last": last}, "$unset": {"sending": ""}})
            audit(actor, "incomplete_mail." + last["status"], m["dept_code"])
