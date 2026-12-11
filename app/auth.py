"""Login, logout, password change, and the access decorators."""

from __future__ import annotations

from functools import wraps

from urllib.parse import quote

from flask import (Blueprint, abort, flash, redirect, render_template,
                   request, session, url_for)

from .db import audit, check_password, get_db, hash_password, now

bp = Blueprint("auth", __name__)


def safe_next(nxt):
    """A page of this site to go to after signing in, or None: one leading
    slash and a path — never //elsewhere, /\\elsewhere or a full address."""
    nxt = (nxt or "").strip()
    if not nxt.startswith("/") or nxt.startswith("//") or "\\" in nxt:
        return None
    if any(ord(ch) < 32 for ch in nxt):
        return None
    return nxt


# ---------------------------------------------------------------------------
# decorators
# ---------------------------------------------------------------------------

def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not session.get("user"):
            return redirect(url_for("auth.login", next=request.path))
        return fn(*a, **kw)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        u = session.get("user")
        if not u:
            return redirect(url_for("auth.login", next=request.path))
        if u.get("role") != "admin":
            abort(403)
        return fn(*a, **kw)
    return wrapper


def department_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        u = session.get("user")
        if not u:
            return redirect(url_for("auth.login", next=request.path))
        if u.get("role") != "department" and not acting():
            abort(403)
        return fn(*a, **kw)
    return wrapper


def acting():
    """The department the Office is editing in the department's own pages —
    {"dept_code", "year"} — or None. Only for an admin who may edit
    departments and may see this one; checked afresh on every request."""
    u = session.get("user") or {}
    a = session.get("act_as")
    if u.get("role") != "admin" or not isinstance(a, dict) or not a.get("dept_code"):
        return None
    from .access import allows, current_user, may_see
    if not allows(current_user(), "departments", "edit") or not may_see(a["dept_code"]):
        return None
    return a


def page_user():
    """Who a page is for: the signed-in account — or, in the department's pages
    while the Office edits that department, the department, with the Office's
    name on what is saved."""
    u = session.get("user") or None
    a = acting() if request.blueprint == "dept" else None
    if not a:
        return u
    name = u.get("name") or u.get("username")
    return {"role": "department", "dept_code": a["dept_code"], "username": u.get("username"),
            "name": name, "acting": True, "year": a.get("year"),
            "person": {"name": f"{name} (Office of Academic Affairs)",
                       "email": u.get("email") or u.get("username")}}


# ---------------------------------------------------------------------------
# routes
# ---------------------------------------------------------------------------

def _signin_url(nxt=None):
    """The one place the sign-in form lives: the home page."""
    base = url_for("public.landing")
    nxt = safe_next(nxt)
    if nxt:
        return f"{base}?next={quote(nxt, safe='/')}#signin"
    return base + "#signin"


@bp.route("/login", methods=["GET", "POST"])
def login():
    """POST only, in effect.

    There is no separate login page any more — the form is on the home page —
    so a GET here is somebody following an old link, or being sent by
    @login_required, and it goes to the form, carrying `next` with it.
    """
    if session.get("user"):
        return _home_for(session["user"])

    nxt = safe_next(request.form.get("next") or request.args.get("next"))
    if request.method == "GET":
        return redirect(_signin_url(nxt))

    typed = (request.form.get("username") or "").strip()
    username = typed.lower()
    password = request.form.get("password") or ""
    db = get_db()
    from . import throttle
    address = request.remote_addr or ""
    if throttle.blocked("login", username, address):
        audit(username or "unknown", "login.locked", address)
        flash("Too many attempts. Please wait 15 minutes and try again.", "error")
        resp = redirect(_signin_url(nxt))
        resp.status_code = 303
        return resp
    # as typed, else in small letters, else any mix of capitals
    # (BNG_sos_btg, bng_sos_btg and Bng_Sos_Btg are the same login)
    import re as _re
    user = (db.users.find_one({"username": typed, "active": True})
            or db.users.find_one({"username": username, "active": True})
            or (db.users.find_one({"username": {"$regex": "^" + _re.escape(typed) + "$", "$options": "i"},
                                   "active": True}) if typed else None))

    if not user or not check_password(password, user["password"]):
        throttle.failed("login", username, address)
        audit(username or "unknown", "login.failed", request.remote_addr or "")
        # the form lives on the home page, so the message has to go back there
        flash("That username and password do not match any account.", "error")
        return redirect(_signin_url(nxt))

    payload = {
        "username": user["username"],
        "role": user["role"],
        "name": user.get("name") or user["username"],
        "dept_code": user.get("dept_code"),
        "must_change": bool(user.get("must_change")),
    }
    session["user"] = payload
    session.permanent = True
    session.pop("news_visit", None)         # signing in is a new visit: what is new may show again (news.py)
    db.users.update_one({"_id": user["_id"]},
                        {"$set": {"last_login": now()},
                         "$inc": {"login_count": 1}})
    if user["role"] == "department" and user.get("dept_code"):
        # the first sign-in is noted; the issued password stays readable to the
        # Office (credential sheet, Export logins) until the department sets its own
        db.departments.update_one(
            {"dept_code": user["dept_code"], "first_login_at": {"$exists": False}},
            {"$set": {"first_login_at": now()}})
    throttle.cleared("login", username, address)
    audit(user["username"], "login.ok", request.remote_addr or "")

    if nxt:
        return redirect(nxt)
    return _home_for(payload)


def _home_for(user):
    if user["role"] == "admin":
        from .access import home_url
        return redirect(home_url())
    return redirect(url_for("dept.dashboard"))


@bp.route("/logout")
def logout():
    u = session.pop("user", None)
    if u:
        audit(u["username"], "logout")
    flash("You have been signed out.", "info")
    return redirect(url_for("public.landing"))


@bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    error = None
    if request.method == "POST":
        current = request.form.get("current") or ""
        new = request.form.get("new") or ""
        confirm = request.form.get("confirm") or ""
        db = get_db()
        user = db.users.find_one({"username": session["user"]["username"]})
        from . import throttle
        address = request.remote_addr or ""

        if throttle.blocked("password", user["username"], address):
            error = "Too many attempts. Please wait 15 minutes and try again."
        elif not check_password(current, user["password"]):
            throttle.failed("password", user["username"], address)
            error = "Your current password is not correct."
        elif len(new) < 10:
            error = "The new password must be at least 10 characters long."
        elif new != confirm:
            error = "The two new passwords do not match."
        elif new == current:
            error = "The new password must be different from the current one."
        else:
            db.users.update_one({"_id": user["_id"]},
                                {"$set": {"password": hash_password(new),
                                          "must_change": False,
                                          "password_changed_at": now()}})
            session["user"]["must_change"] = False
            session.modified = True
            audit(user["username"], "password.changed")
            if user.get("role") == "department" and user.get("dept_code"):
                # its own password now: the Office no longer keeps the issued one
                db.departments.update_one({"dept_code": user["dept_code"]},
                                          {"$unset": {"initial_password": ""},
                                           "$set": {"password_set_by_department_at": now()}})
                try:
                    from .notify import record
                    dept = db.departments.find_one({"dept_code": user["dept_code"]}) or {"dept_code": user["dept_code"]}
                    record(dept, "password", actor=user["username"], text="The department set a new password")
                except Exception:
                    pass
            flash("Your password has been changed.", "success")
            return _home_for(session["user"])

    return render_template("change_password.html", error=error)
