"""Progress mail: the Office congratulates a department that has completed its
BoS work, and encourages one that is in progress to finish it.

Only Bangalore's departments (PLACE). Who gets it comes from the Office's two
Excel files, matched to the portal's departments:
- the credentials mailing list: Username, HoD Name, Email, CC (its Password
  column is never read);
- the SPOC nominations: the Bangalore sheet's SPOC 1 and SPOC 2.
The files are not kept, only names and addresses (`mail_list`, one record a
department). Nothing goes out until the Office presses Send."""

from __future__ import annotations

import io
import re
import smtplib
import threading
from datetime import timedelta

from .db import audit, get_db, now

PLACE = "Bangalore"
HOLD = timedelta(minutes=30)              # a department is not mailed twice at once
KINDS = {"complete": "Congratulations", "in_progress": "Keep going"}
_MAIL = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")


def _norm(v) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(v or "").lower().replace("&", " and ")).split())


def dept_key(name) -> str:
    """"Department of Humanities & Social Sciences" → "humanities and social sciences"."""
    return re.sub(r"^(department|dept) of ", "", _norm(name))


def addresses(v) -> list[str]:
    """The addresses in a cell, however they were typed: "Dr X <x@y>", "a@y, b@y"."""
    out = []
    for a in _MAIL.findall(str(v or "")):
        if a.lower() not in [x.lower() for x in out]:
            out.append(a)
    return out


def _person(name, mail) -> list[dict]:
    name = " ".join(str(name or "").split())
    return [{"name": name if i == 0 else "", "email": a} for i, a in enumerate(addresses(mail))]


# ---------------------------------------------------------------------------
# reading the two Excel files
# ---------------------------------------------------------------------------

def _table(ws):
    """(columns, rows) of a sheet whose heading row has a Department column."""
    rows = [list(r) for r in ws.iter_rows(max_row=1000, max_col=40, values_only=True)]
    for i, r in enumerate(rows[:15]):
        heads = [_norm(c) for c in r]
        if "department" in heads:
            return heads, rows[i + 1:]
    return [], []


def _col(heads, *words):
    return next((i for i, h in enumerate(heads) if all(w in h for w in words)), None)


def read_files(blobs) -> dict:
    """{"hod": [...] or None, "spoc": [...] or None} from the Excel files given."""
    from openpyxl import load_workbook
    out = {"hod": None, "spoc": None}
    for blob in blobs:
        wb = load_workbook(io.BytesIO(blob), read_only=True, data_only=True)
        spoc = []
        for ws in wb.worksheets:
            heads, rows = _table(ws)
            if not heads:
                continue
            at = lambda r, i: r[i] if i is not None and i < len(r) else None
            dept = heads.index("department")
            if _col(heads, "mail", "spoc 1") is not None:
                spoc.append((ws.title.lower(), heads, rows))
            elif out["hod"] is None and "username" in heads and "email" in heads:
                user, mail, cc = heads.index("username"), heads.index("email"), _col(heads, "cc")
                out["hod"] = [{"dept": str(at(r, dept)).strip(), "username": str(at(r, user) or "").strip(),
                               "hod": _person(at(r, _col(heads, "hod", "name")), at(r, mail)),
                               "cc": addresses(at(r, cc))} for r in rows if at(r, dept)]
        if spoc and out["spoc"] is None:
            named = [s for s in spoc if PLACE.lower() in s[0]]
            title, heads, rows = (named or [s for s in spoc if "location" in s[1]] or [(None, [], [])])[0]
            if not heads:
                raise ValueError(f"The SPOC file has no {PLACE} sheet and no Location column.")
            dept, where, last, found = heads.index("department"), _col(heads, "location"), "", {}
            for r in rows:
                last = str(at(r, dept) or "").strip() or last       # a pivot leaves a repeated name empty
                if not last or (where is not None and PLACE.lower() not in _norm(at(r, where))):
                    continue
                people = found.setdefault(last, [])
                for n in ("1", "2"):
                    people += _person(at(r, _col(heads, "name", "spoc " + n)), at(r, _col(heads, "mail", "spoc " + n)))
            out["spoc"] = [{"dept": d, "people": _once(p)} for d, p in found.items() if p]
    return out


def _once(people) -> list[dict]:
    seen, out = set(), []
    for p in people:
        if p["email"].lower() not in seen:
            seen.add(p["email"].lower())
            out.append(p)
    return out


def save_list(found: dict, depts: list[dict], elsewhere: set) -> dict:
    """Match the files to `depts` and keep the addresses. A name that matches
    none, or more than one, is reported and never guessed. `elsewhere`: the
    logins of departments in other places, left out quietly."""
    db = get_db()
    by_user = {str(d.get("username") or "").lower(): d["dept_code"] for d in depts if d.get("username")}
    by_name = {}
    for d in depts:
        by_name.setdefault(dept_key(d.get("dept_name")), []).append(d["dept_code"])
    codes, unmatched, count = [d["dept_code"] for d in depts], [], {}

    def by_dept(name):
        hit = by_name.get(dept_key(name), [])
        if len(hit) > 1:                   # the same name twice: the one on the mailing list, if only one is
            listed = {m["dept_code"] for m in db.mail_list.find({"hod.0": {"$exists": True}})}
            hit = [c for c in hit if c in listed] if len(listed & set(hit)) == 1 else hit
        if len(hit) == 1:
            return hit[0]
        unmatched.append(name + (" (more than one department has this name)" if hit else ""))
        return None

    for part in ("hod", "spoc"):
        if found.get(part) is None:
            continue
        got = {}
        for r in found[part]:
            user = r.get("username", "").lower()
            if user in elsewhere:
                continue
            code = by_user.get(user) if user else by_dept(r["dept"])
            if user and not code:
                unmatched.append(f"{r['dept']} ({r['username']})")
            if code:
                got[code] = {"hod": r["hod"], "cc": r["cc"]} if part == "hod" else {"spoc": r["people"]}
        empty = {"hod": [], "cc": []} if part == "hod" else {"spoc": []}
        for code in codes:
            db.mail_list.update_one({"dept_code": code}, {"$set": got.get(code, empty)}, upsert=True)
        count[part] = len(got)
    # kept, so that the page goes on saying who was left out
    db.settings.update_one({"_id": "progress_mail"}, {"$set": {"unmatched": unmatched}}, upsert=True)
    return {"count": count, "unmatched": unmatched}


# ---------------------------------------------------------------------------
# the mail
# ---------------------------------------------------------------------------

def recipients(rec: dict | None) -> tuple[list[dict], list[str]]:
    """(To: the HoD, SPOC 1 and SPOC 2; CC: the list's CC)."""
    rec = rec or {}
    to = _once((rec.get("hod") or []) + (rec.get("spoc") or []))
    have = {p["email"].lower() for p in to}
    return to, [a for a in rec.get("cc") or [] if a.lower() not in have]


def compose(kind: str, dept_name: str, people: list[dict], percent: int, left: list[str], year: str,
            portal: str = "") -> tuple[str, str]:
    """(subject, body) of a department's mail."""
    names = [p["name"] for p in people if p.get("name")]
    dear = (", ".join(names[:-1]) + " and " + names[-1]) if len(names) > 1 else names[0] if names else "Sir/Ma'am"
    link = f"\n\nOpen the portal: {portal}" if portal else ""
    sign = "\n\n— Office of Academic Affairs\nJAIN (Deemed-to-be University)"
    if kind == "complete":
        return ("BoS Portal: Congratulations! Your BoS work is complete",
                f"Dear {dear},\n\nCongratulations! {dept_name} has completed all its stages in the BoS Academic "
                f"Portal for {year}.\n\nThank you to you and your team for the good work." + link + sign)
    done = (f"{dept_name} has completed {percent}% of its BoS work for {year}." if percent
            else f"{dept_name} has started its BoS work for {year}.")
    return ("BoS Portal: Well done so far, let's finish it",
            f"Dear {dear},\n\nCongratulations on your progress! {done}\n\n"
            + ("You are nearly there. " if percent >= 60 else "") + "Let's go and finish it."
            + ("\n\nStill to complete:\n" + "\n".join("• " + s for s in left) if left else "")
            + link + "\n\nNeed help? Use the Query button in the portal." + sign)


def mail_for(row: dict, rec: dict | None, year: str, portal: str = "") -> dict | None:
    """A department's mail as it stands now, or None when it has not begun."""
    kind = row["fill"]
    if kind not in KINDS:
        return None
    to, cc = recipients(rec)
    left = [s["title"] for s in row["board"] if s["status"] != "submitted"]
    subject, body = compose(kind, row["dept"].get("dept_name", ""), to, row["percent"], left, year, portal)
    return {"dept_code": row["dept"]["dept_code"], "kind": kind, "percent": row["percent"], "to": to, "cc": cc,
            "subject": subject, "body": body}


def samples(year: str, portal: str = "") -> list[tuple[str, str]]:
    """Both mails for a made-up department: the test mail and the page's preview."""
    people = [{"name": "HoD name"}, {"name": "SPOC 1 name"}, {"name": "SPOC 2 name"}]
    return [compose("complete", "Department of Demonstration", people, 100, [], year, portal),
            compose("in_progress", "Department of Demonstration", people, 67, ["Syllabus"], year, portal)]


# ---------------------------------------------------------------------------
# sending
# ---------------------------------------------------------------------------

def is_sending(rec: dict | None) -> bool:
    at = (rec or {}).get("sending")
    return bool(at and at > now() - HOLD)


def send(mails: list[dict], actor: str) -> int:
    """Send in the background; each department is taken once, so a second click
    (or a second person) does not mail it again. Returns how many were taken."""
    from flask import current_app
    db, mine = get_db(), []
    for m in mails:
        free = {"dept_code": m["dept_code"], "$or": [{"sending": None}, {"sending": {"$lte": now() - HOLD}}]}
        if m["to"] and db.mail_list.update_one(free, {"$set": {"sending": now()}}).modified_count:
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
            to, why, refused = [p["email"] for p in m["to"]], stop, []
            if not stop:
                try:
                    refused = notify.deliver_mail(to, m["subject"], m["body"], app.config, cc=m["cc"]) or []
                except Exception as e:
                    why = mail_error(e)
                    if isinstance(e, (smtplib.SMTPAuthenticationError, RuntimeError)):
                        stop = why                 # the mailbox itself is refused: do not try it 30 times
            last = {"kind": m["kind"], "percent": m["percent"], "at": now(), "by": actor, "to": to, "cc": m["cc"],
                    "status": "failed" if why else "sent",
                    "why": why or ("Not accepted: " + ", ".join(refused) if refused else "")}
            db.mail_list.update_one({"dept_code": m["dept_code"]}, {"$set": {"last": last}, "$unset": {"sending": ""}})
            audit(actor, "progress_mail." + last["status"], m["dept_code"], {"kind": m["kind"]})
