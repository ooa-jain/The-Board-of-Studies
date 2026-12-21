"""Queries from departments — the Query button on the right of every
department page.

Technical: how to use the portal. The department is shown the sections of
the Help walkthrough and goes straight to the one it needs; nothing is
stored. Academics: a question for the Office of Academic Affairs. It is
raised as a ticket (Q-0001, Q-0002…), listed on the admin Queries page and
put on the Updates feed.

Email (SMTP_* in .env): when a ticket is raised, the person who raised it
gets "your ticket is raised" and the Office's addresses (QUERY_MAIL_TO) get
the ticket. When the Office marks it resolved it may write a reply: the
department sees it on its home page and the bell, and gets it by mail.
Without SMTP set up nothing is mailed; the tickets work the same.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from pymongo import ReturnDocument

from .db import get_db, now

MAX_TEXT = 3000
MAX_SUBJECT = 150


def help_sections(static_folder) -> list[dict]:
    """The sections of the Help walkthrough (static/help/chapters.json)."""
    try:
        chapters = json.loads((Path(static_folder) / "help" / "chapters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [{"n": i + 1, "title": c.get("title", ""), "sub": c.get("sub", "")}
            for i, c in enumerate(chapters) if isinstance(c, dict)]


def _next_number(counter="queries") -> int:
    doc = get_db().counters.find_one_and_update(
        {"_id": counter}, {"$inc": {"n": 1}}, upsert=True, return_document=ReturnDocument.AFTER)
    return int(doc["n"])


def ticket_no(n, prefix="Q", at=None) -> str:
    """Q-0012-17DEC26: the number, then the day it was raised (IST)."""
    base = f"{prefix}-{int(n):04d}"
    if at is None:
        return base
    from datetime import timedelta, timezone
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return base + "-" + (at + timedelta(hours=5, minutes=30)).strftime("%d%b%y").upper()


def tracker(doc: dict) -> str:
    """A ticket's tracker number — an older ticket (Q-0012) gets its date too."""
    t = str((doc or {}).get("ticket") or "")
    if t.count("-") >= 2 or not doc.get("number") or not doc.get("at"):
        return t
    return ticket_no(doc["number"], t.split("-")[0] or "Q", doc["at"])


SHOT_TYPES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
SHOT_MAX = 5 * 1024 * 1024


def report_bug(dept: dict, *, title: str, text: str, where: str, email: str, person: dict | None,
               shot_bytes: bytes, shot_type: str, upload_root, page: str = "", year: str = "",
               actor: str = "") -> dict:
    """A bug a department reports, with its screenshot: a ticket B-0001 …"""
    import uuid
    n = _next_number("bugs")
    at = now()
    folder = Path(upload_root) / "bug_reports"
    folder.mkdir(parents=True, exist_ok=True)
    stored = f"{ticket_no(n, 'B', at)}-{uuid.uuid4().hex[:8]}{SHOT_TYPES[shot_type]}"
    (folder / stored).write_bytes(shot_bytes)
    doc = {
        "number": n, "ticket": ticket_no(n, "B", at), "kind": "bug",
        "dept_code": dept["dept_code"], "dept_name": dept.get("dept_name", ""),
        "campus": dept.get("campus", ""), "academic_year": year,
        "subject": title[:MAX_SUBJECT], "text": text[:MAX_TEXT], "where": where[:60],
        "name": (person or {}).get("name", ""), "email": email[:120],
        "screenshot": stored, "screenshot_type": shot_type,
        "actor": actor, "page": page[:300], "status": "open", "at": at,
    }
    doc["_id"] = get_db().queries.insert_one(doc).inserted_id
    send_mail(doc, "raised")
    return doc


def raise_ticket(dept: dict, *, subject: str, text: str, person: dict | None,
                 page: str = "", year: str = "", actor: str = "", where: str = "",
                 shot_bytes: bytes | None = None, shot_type: str | None = None, upload_root=None) -> dict:
    """Store an Academics query as a ticket and return it; `where` is the
    stage the query is about (Pre-BoS, Curriculum …); a screenshot is optional."""
    n = _next_number()
    at = now()
    doc = {
        "number": n, "ticket": ticket_no(n, "Q", at), "kind": "academics",
        "dept_code": dept["dept_code"], "dept_name": dept.get("dept_name", ""),
        "campus": dept.get("campus", ""), "academic_year": year,
        "subject": subject[:MAX_SUBJECT], "text": text[:MAX_TEXT], "where": where[:60],
        "name": (person or {}).get("name", ""), "email": (person or {}).get("email", ""),
        "actor": actor, "page": page[:300], "status": "open", "at": at,
    }
    if shot_bytes and shot_type in SHOT_TYPES and upload_root:
        import uuid
        folder = Path(upload_root) / "bug_reports"
        folder.mkdir(parents=True, exist_ok=True)
        stored = f"{doc['ticket']}-{uuid.uuid4().hex[:8]}{SHOT_TYPES[shot_type]}"
        (folder / stored).write_bytes(shot_bytes)
        doc.update(screenshot=stored, screenshot_type=shot_type)
    doc["_id"] = get_db().queries.insert_one(doc).inserted_id
    send_mail(doc, "raised")
    return doc


def set_status(ticket_id, status: str, by: str, extra_q: dict | None = None, reply: str = "") -> bool:
    """Resolve (with the Office's reply, if any) or reopen a ticket."""
    if status not in ("open", "resolved"):
        raise ValueError(status)
    change = {"status": status}
    reply = (reply or "").strip()[:MAX_TEXT]
    if status == "resolved":
        change.update(resolved_at=now(), resolved_by=by, reply_seen=not reply)
        if reply:
            change.update(reply=reply, replied_at=change["resolved_at"])
    if status == "resolved":
        upd = {"$set": change}
        if reply:
            upd["$push"] = {"comments": {"by": "office", "name": by, "text": reply, "at": change["resolved_at"]}}
    else:
        upd = {"$set": change, "$unset": {"resolved_at": "", "resolved_by": ""}}
    res = get_db().queries.update_one({"_id": ticket_id, **(extra_q or {})}, upd)
    if res.modified_count and status == "resolved":
        doc = get_db().queries.find_one({"_id": ticket_id})
        if doc:
            send_mail(doc, "resolved")
    return bool(res.modified_count)


def _department_email(ticket: dict) -> str:
    """Where the department's mail goes: the person who raised the ticket,
    else the department's Head."""
    email = (ticket.get("email") or "").strip()
    if not email:
        d = get_db().departments.find_one({"dept_code": ticket.get("dept_code")}, {"hod_email": 1}) or {}
        email = (d.get("hod_email") or "").strip()
    return email if "@" in email else ""


DESK_DAYS = 30


def _desk_signer():
    from flask import current_app
    from itsdangerous import URLSafeTimedSerializer
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="query-desk-v1")


def desk_token(email: str) -> str:
    """The Office address's own link to the Queries desk (app/desk.py)."""
    return _desk_signer().dumps(email.strip().lower())


def desk_email(token: str) -> str | None:
    """Whose desk link this is — None when it is forged, older than
    DESK_DAYS, or the address is no longer one of the Office's."""
    from itsdangerous import BadSignature
    try:
        email = _desk_signer().loads(token, max_age=DESK_DAYS * 86400)
    except BadSignature:
        return None
    if not isinstance(email, str) or email not in [a.lower() for a in office_addresses()]:
        return None
    return email


def desk_url(email: str, portal: str, ticket: dict | None = None) -> str:
    """The link an Office mail carries: that address's desk, at the ticket."""
    if not portal:
        return ""
    try:
        url = f"{portal}/desk/{desk_token(email)}"
    except RuntimeError:                  # no app (a unit test of the wording)
        return f"{portal}/admin/queries"
    return url + (f"#q-{ticket['_id']}" if ticket and ticket.get("_id") else "")


def mails_for(ticket: dict, what: str, office: list[str], portal: str = "") -> list[tuple[list[str], str, str]]:
    """The mails a ticket sends: (to, subject, body) each. Each Office
    address gets its own mail, with its own link to the Queries desk."""
    kind = "bug report" if ticket.get("kind") == "bug" else "query"
    no, dept = tracker(ticket), ticket.get("dept_name") or ticket.get("dept_code", "")
    about = (ticket.get("subject") or "").strip() or (ticket.get("text") or "")[:80]
    mine = _department_email(ticket)
    sign = "\n\n— BoS Academic Portal, Office of Academic Affairs" + (f"\n{portal}" if portal else "")
    out = []
    if what == "raised":
        if mine:
            out.append(([mine], f"BoS Portal: your {kind} {no} is raised",
                        f"Dear {ticket.get('name') or dept},\n\nYour {kind} has been raised as ticket {no}. "
                        f"The Office of Academic Affairs will look into it and reply in the portal.\n\n"
                        f"Subject: {about}\n\n{ticket.get('text', '')}" + sign))
        for a in office:
            link = desk_url(a, portal, ticket)
            out.append(([a], f"BoS Portal: new {kind} {no} from {dept}",
                        f"{dept} raised {kind} {no}"
                        + (f" about {ticket['where']}" if ticket.get("where") else "") + ".\n\n"
                        f"From: {ticket.get('name') or '—'} {('<' + ticket['email'] + '>') if ticket.get('email') else ''}\n"
                        f"Subject: {about}\n\n{ticket.get('text', '')}"
                        + (f"\n\nOpen the Queries desk: {link}" if link else "") + _desk_note(link) + sign))
    elif what == "comment" and ticket.get("_last_comment"):
        c = ticket["_last_comment"]
        if c.get("by") == "office" and mine:
            out.append(([mine], f"BoS Portal: new comment on your {kind} {no}",
                        f"Dear {ticket.get('name') or dept},\n\nThe Office of Academic Affairs commented on your "
                        f"{kind} {no} ({about}):\n\n{c.get('text', '')}"
                        + (f"\n\nSee and answer it in the portal: {portal}/department/queries" if portal else "")
                        + sign))
        elif c.get("by") == "department":
            for a in office:
                link = desk_url(a, portal, ticket)
                out.append(([a], f"BoS Portal: {dept} commented on {kind} {no}",
                            f"{c.get('name') or dept} ({dept}) commented on {kind} {no} ({about}):\n\n{c.get('text', '')}"
                            + (f"\n\nOpen the Queries desk: {link}" if link else "") + _desk_note(link) + sign))
    elif what == "resolved":
        reply = (ticket.get("reply") or "").strip()
        if mine:
            out.append(([mine], f"BoS Portal: your {kind} {no} is resolved",
                        f"Dear {ticket.get('name') or dept},\n\nYour {kind} {no} ({about}) has been resolved."
                        + (f"\n\nReply from the Office of Academic Affairs:\n{reply}" if reply else "") + sign))
        by = ticket.get("resolved_by") or "the Office"
        for a in office:
            link = desk_url(a, portal, ticket)
            out.append(([a], f"BoS Portal: {kind} {no} from {dept} is resolved",
                        f"{kind.capitalize()} {no} from {dept} ({about}) was marked resolved by {by}."
                        + (f"\n\nReply:\n{reply}" if reply else "")
                        + (f"\n\nOpen the Queries desk: {link}" if link else "") + _desk_note(link) + sign))
    return out


def _desk_note(link: str) -> str:
    if "/desk/" not in link:
        return ""
    return (f"\n\nThis link is yours: it opens every query without signing in, so you can comment and "
            f"mark them resolved. It works for {DESK_DAYS} days; each new mail brings a fresh one.")


def send_mail(ticket: dict, what: str) -> None:
    """Mail the ticket (see mails_for) in the background, so raising or
    resolving a ticket never waits on the mail server. What happened is kept
    on the ticket (`mail`) so the Office sees it on the Queries page."""
    try:
        from flask import current_app
        c = current_app.config
        app = current_app._get_current_object()
    except RuntimeError:
        return
    if c.get("TESTING") and not c.get("QUERY_MAIL_IN_TESTS"):
        return
    from .notify import smtp_servers
    if not smtp_servers(c):
        _note(ticket, what, "skipped", "Email is not set up on the server (.env)")
        return
    mails = mails_for(ticket, what, office_addresses(c), c.get("PUBLIC_URL") or "")
    if not mails:
        _note(ticket, what, "skipped", "No e-mail address to send to")
        return
    if c.get("QUERY_MAIL_SYNC"):
        _deliver(app, ticket.get("_id"), what, mails)
        return
    import threading
    threading.Thread(target=_deliver, args=(app, ticket.get("_id"), what, mails), daemon=True).start()


def _note(ticket, what, status, why="", to=None) -> None:
    if not (ticket or {}).get("_id"):
        return
    get_db().queries.update_one({"_id": ticket["_id"]}, {"$set": {"mail": {
        "status": status, "what": what, "why": (why or "")[:200], "to": to or [], "at": now()}}})


def mail_error(e: Exception) -> str:
    """A mail error as the Office can read it (smtplib's text holds no password)."""
    return f"{type(e).__name__}: {e}"[:200]


def _deliver(app, ticket_id, what, mails) -> None:
    import logging
    from .notify import deliver_mail
    sent, failed = [], []
    for to, subject, body in mails:
        try:
            deliver_mail(to, subject, body, app.config)
            sent += list(to)
        except Exception as e:                  # a mail that fails never breaks the ticket
            failed.append(mail_error(e))
            logging.getLogger(__name__).warning("query mail to %s failed: %s", to, e)
    with app.app_context():
        _note({"_id": ticket_id}, what, "failed" if failed else "sent", "; ".join(failed), sent)


def unseen_replies(dept_code: str) -> list[dict]:
    """The Office's replies and comments on this department's tickets it has not yet read."""
    return list(get_db().queries.find({"dept_code": dept_code, "reply_seen": False}).sort("at", -1))


EMAIL_RE = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")
MAX_OFFICE_ADDRESSES = 20


def portal_addresses() -> list[str]:
    """The Office's addresses set on the Queries page (they get every ticket)."""
    from .db import settings
    return [a for a in (settings().get("query_mail_to") or []) if isinstance(a, str)]


def office_addresses(config=None) -> list[str]:
    """Who gets every ticket: QUERY_MAIL_TO in .env and the addresses set in the portal."""
    if config is None:
        from flask import current_app
        config = current_app.config
    out = []
    for a in list(config.get("QUERY_MAIL_TO") or []) + portal_addresses():
        if a.strip().lower() not in [x.lower() for x in out]:
            out.append(a.strip())
    return out


def add_comment(ticket_id, by: str, name: str, text: str) -> dict | None:
    """A comment on a ticket's thread, by the Office or the department; the
    other side sees it in the portal and gets it by mail."""
    text = (text or "").strip()[:MAX_TEXT]
    if by not in ("office", "department") or not text:
        return None
    c = {"by": by, "name": (name or "")[:120], "text": text, "at": now()}
    change = {"$push": {"comments": c}}
    if by == "office":
        change["$set"] = {"reply": text, "replied_at": c["at"], "reply_seen": False}
    else:
        change["$set"] = {"office_seen": False}
    doc = get_db().queries.find_one_and_update({"_id": ticket_id}, change, return_document=ReturnDocument.AFTER)
    if doc:
        send_mail({**doc, "_last_comment": c}, "comment")
    return doc


def thread(ticket: dict) -> list[dict]:
    """A ticket's conversation, oldest first: its comments, and a reply given
    when it was resolved before comments existed."""
    out = [c for c in (ticket.get("comments") or []) if isinstance(c, dict)]
    if ticket.get("reply") and not any(c.get("by") == "office" and c.get("text") == ticket["reply"] for c in out):
        out.insert(0, {"by": "office", "name": ticket.get("resolved_by", ""), "text": ticket["reply"],
                       "at": ticket.get("resolved_at") or ticket.get("at")})
    return out


def mark_reply_seen(ticket_id, dept_code: str) -> bool:
    return bool(get_db().queries.update_one({"_id": ticket_id, "dept_code": dept_code},
                                            {"$set": {"reply_seen": True}}).modified_count)


def open_count(extra_q: dict | None = None) -> int:
    return get_db().queries.count_documents({"status": "open", **(extra_q or {})})
