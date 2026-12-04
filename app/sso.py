"""One department login for the Office's other portals.

The Semester Readiness portal signs a department in with its BoS username
and password: it sends them here, server to server, and this says whether
they are right. Nothing is copied, so a password changed in BoS is the one
that works there too.

    POST /api/sso/check     header X-SSO-Key: <SSO_SHARED_KEY>
    {"username": "BNG_fet_cse", "password": "…"}
    → {"ok": true, "username", "dept_code", "dept_name", "campus", "place"}
    → {"ok": false}

Only a request carrying the shared key is answered (403 otherwise; with no
key set the check is switched off). Wrong passwords count towards the same
15-minute wait as the sign-in page. Only active department logins pass.
"""

from __future__ import annotations

import hmac
import re

from flask import Blueprint, abort, current_app, jsonify, request

from . import throttle
from .db import audit, check_password, get_db

bp = Blueprint("sso", __name__)


def _find(typed: str):
    db = get_db()
    q = {"active": True, "role": "department"}
    return (db.users.find_one({**q, "username": typed})
            or db.users.find_one({**q, "username": typed.lower()})
            or (db.users.find_one({**q, "username": {"$regex": "^" + re.escape(typed) + "$", "$options": "i"}})
                if typed else None))


@bp.post("/api/sso/check")
def check():
    key = current_app.config.get("SSO_SHARED_KEY") or ""
    given = request.headers.get("X-SSO-Key") or ""
    if not key or not hmac.compare_digest(given.encode(), key.encode()):
        abort(403)
    data = request.get_json(silent=True) or {}
    typed = str(data.get("username") or "").strip()[:80]
    password = str(data.get("password") or "")[:200]
    # the user's own address, passed on by the other portal; else the caller's
    address = str(data.get("address") or request.remote_addr or "")[:64]
    if not typed or not password:
        return jsonify(ok=False)
    if throttle.blocked("sso", typed, address):
        return jsonify(ok=False, locked=True), 429
    user = _find(typed)
    if not user or not check_password(password, user.get("password") or ""):
        throttle.failed("sso", typed, address)
        audit(typed.lower(), "sso.failed", address)
        return jsonify(ok=False)
    throttle.cleared("sso", typed, address)
    dept = get_db().departments.find_one({"dept_code": user.get("dept_code")}) or {}
    audit(user["username"], "sso.ok", address)
    return jsonify(ok=True, username=user["username"], dept_code=user.get("dept_code") or "",
                   dept_name=dept.get("dept_name") or user.get("name") or "",
                   campus=dept.get("campus") or "", place=dept.get("place") or "")
