"""What is new in the portal, told to the departments on their next visits.

While an announcement runs (its Indian dates), a department login sees it as a
pop-up on up to `times` visits — a visit is signing in, or the first page
opened on a new day — until it opens "See how it works"; a ✨ icon beside the
bell opens it any time, with a dot until it has been read. Not for the Office,
nor while the Office edits a department. Kept per login on its user record:
users.news.<id> = {shown, last, visit, read, read_at}."""
import secrets
from datetime import date

from .db import get_db, now, to_ist

NEWS = {
    "id": "replicate-2026-12",
    "title": "New: Replicate from another programme",
    "start": date(2026, 12, 11),
    "end": date(2026, 12, 25),       # the last day it shows (Indian date)
    "times": 5,                      # visits it pops up on, while they skip it
}


# the pages a visit may start on that it does not open over: who is working, the terms, the intro
QUIET = ("dept.who", "dept.terms", "dept.intro")


def today():
    return to_ist(now()).date()


def current():
    """The announcement running today, or None."""
    return NEWS if NEWS["start"] <= today() <= NEWS["end"] else None


def for_user(user, session, endpoint=None):
    """What a page shows the signed-in user: {"id", "title", "unread", "popup"},
    or None (no announcement, not a department login, or the Office acting).
    The pop-up waits for a page past who is working, the terms and the intro."""
    item = current()
    if not item or not user or user.get("role") != "department" or user.get("acting") or not user.get("username"):
        return None
    doc = get_db().users.find_one({"username": user["username"]}, {f"news.{item['id']}": 1}) or {}
    seen = ((doc.get("news") or {}).get(item["id"])) or {}
    read = bool(seen.get("read"))
    popup = (not read and int(seen.get("shown") or 0) < item["times"] and endpoint not in QUIET
             and seen.get("visit") != visit_key(session))
    return {"id": item["id"], "title": item["title"], "unread": not read, "popup": popup}


def visit_key(session):
    """This visit: a mark made once per sign-in (kept in the session) and today's
    date — so signing in, or the first page on a new day, is a new visit."""
    mark = session.get("news_visit")
    if not mark:
        mark = session["news_visit"] = secrets.token_hex(6)
    return f"{mark}:{today().isoformat()}"


def mark(username, news_id, what, visit=None):
    """"shown" (the pop-up opened on this visit) or "read" (How it works opened).
    "shown" counts once a visit, even if it comes twice (a page left as it opened)."""
    key = f"news.{news_id}"
    if what == "shown":
        get_db().users.update_one({"username": username, f"{key}.visit": {"$ne": visit}},
                                  {"$inc": {f"{key}.shown": 1}, "$set": {f"{key}.last": now(), f"{key}.visit": visit}})
    elif what == "read":
        get_db().users.update_one({"username": username}, {"$set": {f"{key}.read": True, f"{key}.read_at": now()}})
