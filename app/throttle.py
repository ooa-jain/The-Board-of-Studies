"""Too many wrong passwords: a short wait.

Each wrong password is noted twice — under the username tried and under the
address it came from — and kept for 15 minutes (a TTL index removes it). Ten
for one username, or a hundred from one address, and the next try is refused
without the password even being checked. The address limit is high because a
whole campus can sign in from one address. Real and made-up usernames are
treated alike, so the message says nothing about which exist. MongoDB holds
the count, so every server worker sees the same one.
"""

from __future__ import annotations

from datetime import timedelta

from .db import get_db, now

WINDOW = timedelta(minutes=15)
PER_NAME = 10
PER_ADDRESS = 100


def _keys(kind, name, address):
    return f"{kind}:user:{(name or '').strip().lower()}", f"{kind}:ip:{address or ''}"


def blocked(kind: str, name: str, address: str, limit: int | None = None) -> bool:
    """limit: how many a name may have in the window (wrong passwords: 10)."""
    user_key, ip_key = _keys(kind, name, address)
    since = now() - WINDOW
    col = get_db().throttle
    per_name = limit or PER_NAME
    return (col.count_documents({"key": user_key, "at": {"$gte": since}}) >= per_name
            or col.count_documents({"key": ip_key, "at": {"$gte": since}}) >= max(PER_ADDRESS, per_name))


def failed(kind: str, name: str, address: str) -> None:
    user_key, ip_key = _keys(kind, name, address)
    at = now()
    get_db().throttle.insert_many([{"key": user_key, "at": at}, {"key": ip_key, "at": at}])


def cleared(kind: str, name: str, address: str) -> None:
    user_key, _ = _keys(kind, name, address)
    get_db().throttle.delete_many({"key": user_key})
