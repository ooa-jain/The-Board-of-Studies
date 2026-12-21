"""
The Queries desk — the page the Office's query mails link to.

Each address on Admin › Queries › E-mail (or QUERY_MAIL_TO in .env) gets
its own link in every query mail. The link opens every query without
signing in, where that person can comment and mark a ticket resolved or
reopen it. Nothing else in the admin opens from it.

A link is signed with the portal's SECRET_KEY and names one address. It
stops working after queries.DESK_DAYS days, or as soon as the address is
removed from the Office's list; each new mail brings a fresh one.

    /desk/<token>                    every query: Open / Resolved / All, by department
    /desk/<token>/<qid>/comment      a comment, as that address
    /desk/<token>/<qid>/status       resolve (with a reply) or reopen
    /desk/<token>/<qid>/screenshot   a bug report's screenshot
"""

from __future__ import annotations

from bson import ObjectId
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_from_directory, url_for

from .db import get_db
from . import queries as Q

bp = Blueprint("desk", __name__)


def _who(token):
    email = Q.desk_email(token)
    if not email:
        abort(_expired())
    return email


def _expired():
    from flask import make_response
    return make_response(render_template("desk/expired.html", hide_chrome=True), 410)


def _ticket(qid):
    try:
        doc = get_db().queries.find_one({"_id": ObjectId(qid)})
    except Exception:
        doc = None
    if not doc:
        abort(404)
    return doc


@bp.after_request
def _private(resp):
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    return resp


@bp.route("/<token>")
def desk(token):
    email = _who(token)
    show = request.args.get("show", "open")
    dept = (request.args.get("dept") or "").strip()
    q = {}
    if show in ("open", "resolved"):
        q["status"] = show
    if dept:
        q["dept_code"] = dept
    items = list(get_db().queries.find(q).sort("at", -1).limit(300))
    for t in items:
        t["thread"] = Q.thread(t)
    base = {"dept_code": dept} if dept else {}
    counts = {s: get_db().queries.count_documents({**base, "status": s}) for s in ("open", "resolved")}
    counts["all"] = counts["open"] + counts["resolved"]
    depts = sorted({(d.get("dept_code"), d.get("dept_name") or d.get("dept_code"))
                    for d in get_db().queries.find({}, {"dept_code": 1, "dept_name": 1}) if d.get("dept_code")},
                   key=lambda x: x[1] or "")
    return render_template("desk/queries.html", token=token, email=email, items=items, show=show,
                           dept=dept, depts=depts, counts=counts, days=Q.DESK_DAYS,
                           hide_chrome=True)


def _back(token, qid=None):
    return redirect(url_for("desk.desk", token=token, show=request.args.get("show", "open"),
                            dept=request.args.get("dept") or None) + (f"#q-{qid}" if qid else ""))


@bp.post("/<token>/<qid>/comment")
def comment(token, qid):
    email = _who(token)
    t = _ticket(qid)
    text = (request.form.get("text") or "").strip()
    if not text:
        flash("Write a comment first.", "error")
    elif Q.add_comment(t["_id"], "office", email, text):
        get_db().queries.update_one({"_id": t["_id"]}, {"$set": {"office_seen": True}})
        flash(f"Comment sent on {Q.tracker(t)}. The department gets it by e-mail.", "success")
    return _back(token, qid)


@bp.post("/<token>/<qid>/status")
def status(token, qid):
    email = _who(token)
    t = _ticket(qid)
    st = request.form.get("status", "resolved")
    if st not in ("open", "resolved"):
        abort(400)
    Q.set_status(t["_id"], st, email, reply=request.form.get("reply", ""))
    flash(f"{Q.tracker(t)} is {'resolved' if st == 'resolved' else 'open again'}.", "success")
    return _back(token, qid)


@bp.route("/<token>/<qid>/screenshot")
def screenshot(token, qid):
    _who(token)
    t = _ticket(qid)
    if not t.get("screenshot"):
        abort(404)
    folder = current_app.config["UPLOAD_ROOT"] / "bug_reports"
    return send_from_directory(folder, t["screenshot"], mimetype=t.get("screenshot_type") or None)
