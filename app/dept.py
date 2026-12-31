"""Department-facing workflow: dashboard, stages, saving, validating, submitting."""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, send_file, session, url_for)
from werkzeug.utils import secure_filename

from . import ugc_rules as U
from .auth import acting, department_required, page_user, safe_next
from .db import audit, get_db, now, rules_doc, settings, to_ist
from .db import settings as app_settings_doc
from .schema import BLOOM_VERB_LEVEL, STAGE_BY_KEY, STAGE_KEYS, course_category, has_skill_mapping
from . import people
from .notify import describe_changes
from .notify import record as notify_record
from .workflow import (OPENABLE, compute_status, get_or_create_submission,
                       grouped_board, next_action,
                       course_fill_source, course_options, form_data, part_status, prefill_for,
                       programme_fill_source, programme_stage_state, programmes_of,
                       progress, save_draft, stage_board, stage_state,
                       submit_stage, validate_only, batches, parts_for, programme_batches, revision_fill_source,
                       apply_defaults, revision_year, semester_short, previous_courses, previous_skills,
                       not_revised_codes)

bp = Blueprint("dept", __name__)


def _me():
    # the department — or, while the Office edits it here, the department with the Office's name
    return page_user()


def _year():
    a = acting()
    if a and a.get("year"):
        return a["year"]
    return settings().get("academic_year") or current_app.config["ACADEMIC_YEAR"]


def _dept():
    d = get_db().departments.find_one({"dept_code": _me()["dept_code"]})
    if not d or (not d.get("active", True) and not acting()):
        abort(403)
    return d


# ---------------------------------------------------------------------------
# who is working on the shared login
# ---------------------------------------------------------------------------

_NO_ASK = {"dept.who", "dept.versions", "dept.version_restore"}
PERSON_COOKIE = "bos_person"


def _person_signer():
    from itsdangerous import URLSafeTimedSerializer
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt="bos-person-v1")


def _remembered_person(dept_code):
    """The person this browser said it was, for this department, if it
    said so recently enough."""
    raw = request.cookies.get(PERSON_COOKIE)
    if not raw:
        return None
    try:
        days = current_app.config.get("PERSON_COOKIE_DAYS", 180)
        v = _person_signer().loads(raw, max_age=days * 86400)
    except Exception:
        return None
    if v.get("d") != dept_code or not v.get("n") or not v.get("e"):
        return None
    return {"name": v["n"], "email": v["e"]}


def _remember_person(resp, dept_code, person):
    days = current_app.config.get("PERSON_COOKIE_DAYS", 180)
    resp.set_cookie(PERSON_COOKIE, _person_signer().dumps({"d": dept_code, "n": person["name"],
                                                            "e": person["email"]}),
                    max_age=days * 86400, httponly=True, samesite="Lax",
                    secure=current_app.config.get("SESSION_COOKIE_SECURE", False))
    return resp


def _batch_semesters(stage, programme=None):
    """An earlier batch's page, naming the semesters Settings asks for — and
    offering only those (a PG programme's up to its last semester)."""
    import copy
    from .workflow import semester_words
    b = next((x for x in programme_batches(programme) if x["key"] == stage["key"]), None)
    words = semester_words((b or {}).get("semesters"))
    if not words:
        return stage
    s = copy.deepcopy(stage)
    s["batch_semesters"] = list(b["semesters"])
    named = f" · {words[0].upper()}{words[1:]}"
    for sec in s["sections"]:
        if sec["key"] in ("courses", "batch_courses", "revision_courses"):
            sec["title"] += named
        if sec["key"] == "batch_courses":
            sec["help"] = (f"The courses the Batch of {b['label']} studied in {words}, one per row, as in the "
                           "programme structure. Syllabus → opens the course on this batch's Syllabus page; "
                           "Revision → opens it on its Course Revision page.")
        if sec["key"] in ("batch_courses", "revision_courses"):
            # only the semesters Settings asks this batch for
            for c in sec["columns"]:
                if c["name"] == "semester":
                    c["choices"], c["min"], c["max"] = list(b["semesters"]), min(b["semesters"]), max(b["semesters"])
    return s


@bp.before_request
def _batch_department():
    """The earlier batches on these pages are the department's own."""
    u = _me() or {}
    if u.get("dept_code"):
        from .workflow import use_department
        use_department(get_db().departments.find_one({"dept_code": u["dept_code"]}))


# what a page writes to: its address says which years' batches the page was
# opened with, so that one left open while the batches moved up a year
# (app/batch_shift.py) cannot save one batch's courses under another
_WRITES = {"dept." + x for x in ("api_save", "api_validate", "api_submit", "api_sample", "api_skills", "api_reopen")}


def _earlier(values):
    return bool((STAGE_BY_KEY.get((values or {}).get("stage_key")) or {}).get("existing_batch"))


@bp.app_url_defaults
def _stamp_batch(endpoint, values):
    if endpoint in _WRITES and _earlier(values):
        from .batch_shift import page_stamp
        stamp = page_stamp()
        if stamp:
            values.setdefault("batches", stamp)


@bp.before_request
def _batch_years_moved():
    if request.endpoint in _WRITES and _earlier(request.view_args):
        from .batch_shift import page_stamp
        if request.args.get("batches", "") != page_stamp():
            return jsonify({"ok": False, "error": "The batch years have changed. Reload this page."}), 409
    return None


@bp.before_request
def _ask_who():
    """A department's login is shared, so each person says who they are once
    a session; their saves are kept under their name."""
    u = session.get("user") or {}
    if u.get("role") != "department":
        return None
    # the login was removed or switched off (Settings › Delete all department
    # data, or the department turned off): signed out at the next click
    if not get_db().users.find_one({"username": u.get("username"), "role": "department", "active": True},
                                   {"_id": 1}):
        session.pop("user", None)
        flash("This login is no longer valid. Sign in with the login issued to your department.", "error")
        return redirect(url_for("public.landing"))
    p = u.get("person")
    if not p:
        # this browser has said who it is before: no need to ask again
        p = _remembered_person(u.get("dept_code"))
        if p:
            u["person"] = p
            session["user"] = u
            session.modified = True
    if p:
        people.seen(u["dept_code"], p)
        return _ask_terms(u)
    if (not current_app.config.get("ASK_PERSON", True) or request.endpoint in _NO_ASK
            or request.method != "GET" or "/api/" in request.path):
        return _ask_terms(u)
    return redirect(url_for("dept.who", next=request.full_path.rstrip("?")))


# ---------------------------------------------------------------------------
# the terms of use, agreed once per department login (and again when they change)
# ---------------------------------------------------------------------------

TERMS_VERSION = "2026-11"


# the intro film, shown once per department login before the terms
INTRO_VERSION = "2026-11b"


def _ask_terms(u):
    """The first time a department's login is used, the intro film plays
    (with Skip), then the terms of use come before anything else; once
    seen and agreed, never again (until either changes)."""
    if (acting() or request.endpoint in ("dept.terms", "dept.who", "dept.intro", "dept.intro_seen")
            or request.method != "GET" or "/api/" in request.path):
        return None
    want_intro = current_app.config.get("ASK_INTRO", True) and u.get("intro") != INTRO_VERSION
    want_terms = current_app.config.get("ASK_TERMS", True) and u.get("terms") != TERMS_VERSION
    if not (want_intro or want_terms):
        return None
    d = get_db().departments.find_one({"dept_code": u.get("dept_code")}, {"terms": 1, "intro": 1}) or {}
    nxt = request.full_path.rstrip("?")
    if want_intro:
        if (d.get("intro") or {}).get("version") == INTRO_VERSION:
            u["intro"] = INTRO_VERSION
            session["user"] = u
            session.modified = True
        else:
            return redirect(url_for("dept.intro", next=nxt))
    if not want_terms:
        return None
    if (d.get("terms") or {}).get("version") == TERMS_VERSION:
        u["terms"] = TERMS_VERSION
        session["user"] = u
        session.modified = True
        return None
    return redirect(url_for("dept.terms", next=request.full_path.rstrip("?")))


@bp.route("/intro")
@department_required
def intro():
    """The first sign-in: the BoS intro film, full screen, with Skip."""
    nxt = request.args.get("next") or ""
    if not safe_next(nxt):
        nxt = url_for("dept.dashboard")
    from .public import intro_media
    intro = intro_media()
    if not intro:
        return redirect(nxt)
    return render_template("dept/intro.html", dept=_dept(), nxt=nxt, intro=intro, hide_chrome=True)


@bp.post("/intro/seen")
@department_required
def intro_seen():
    """Watched or skipped: not shown again on this login."""
    nxt = request.form.get("next") or ""
    if not safe_next(nxt):
        nxt = url_for("dept.dashboard")
    me = _me()
    if not acting():
        dept = _dept()
        how = "skipped" if request.form.get("how") == "skipped" else "watched"
        get_db().departments.update_one({"_id": dept["_id"]}, {"$set": {"intro": {
            "version": INTRO_VERSION, "at": now(), "how": how,
            "name": (me.get("person") or {}).get("name", "")}}})
        audit(me["username"], f"intro.{how}", dept["dept_code"])
    me["intro"] = INTRO_VERSION
    session["user"] = me
    session.modified = True
    return redirect(nxt)


@bp.route("/terms", methods=["GET", "POST"])
@department_required
def terms():
    if acting():
        return redirect(url_for("dept.dashboard"))
    dept = _dept()
    me = _me()
    nxt = request.values.get("next") or ""
    if not safe_next(nxt):
        nxt = url_for("dept.dashboard")
    error = None
    if request.method == "POST":
        if request.form.get("agree") != "on":
            error = "Tick the box to say you have read the terms and will keep a backup."
        else:
            person = me.get("person") or {}
            get_db().departments.update_one({"_id": dept["_id"]}, {"$set": {"terms": {
                "version": TERMS_VERSION, "at": now(), "name": person.get("name", ""),
                "email": person.get("email", ""), "username": me["username"]}}})
            me["terms"] = TERMS_VERSION
            session["user"] = me
            session.modified = True
            audit(me["username"], "terms.accepted", f"{dept['dept_code']} {TERMS_VERSION}")
            return redirect(nxt)
    return render_template("dept/terms.html", dept=dept, nxt=nxt, error=error, hide_chrome=True)


@bp.route("/who", methods=["GET", "POST"])
@department_required
def who():
    if acting():                                     # the Office's name is on its saves already
        return redirect(url_for("dept.dashboard"))
    dept = _dept()
    me = _me()
    nxt = request.values.get("next") or ""
    if not safe_next(nxt):
        nxt = url_for("dept.dashboard")
    error = None
    if request.method == "POST":
        name = " ".join((request.form.get("name") or "").split())[:80]
        email = (request.form.get("email") or "").strip().lower()[:120]
        if len(name) < 2:
            error = "Please give your name."
        elif "@" not in email or "." not in email.split("@")[-1] or " " in email:
            error = "Please give a working e-mail address."
        else:
            person = {"name": name, "email": email}
            me["person"] = person
            session["user"] = me
            session.modified = True
            people.seen(dept["dept_code"], person)
            audit(me["username"], "person.set", f"{name} <{email}>")
            return _remember_person(redirect(nxt), dept["dept_code"], person)
    return render_template("dept/who.html", dept=dept, nxt=nxt, error=error,
                           person=me.get("person"),
                           others=people.others_active(dept["dept_code"], me.get("person")),
                           known=people.known(dept["dept_code"]))


@bp.route("/help")
@department_required
def help_page():
    """How the portal works: the walkthrough video, section by section, and
    the user manual (made by tools/help_media.py into static/help/)."""
    from .public import help_media
    chapters, files = help_media()
    return render_template("dept/help.html", dept=_dept(), chapters=chapters, files=files)


@bp.post("/news/<news_id>")
@department_required
def news_mark(news_id):
    """What is new (app/news.py): body {"do": "shown"} as the pop-up opens on a
    visit, {"do": "read"} as "See how it works" is opened. Nothing is kept
    while the Office edits a department."""
    from . import news
    item = news.current()
    if not item or item["id"] != news_id:
        abort(404)
    what = (request.get_json(silent=True) or {}).get("do")
    if what not in ("shown", "read"):
        return jsonify({"ok": False, "error": "Unknown action."}), 400
    if acting():
        return jsonify({"ok": True})
    news.mark(session["user"]["username"], news_id, what, news.visit_key(session))
    return jsonify({"ok": True})


@bp.route("/query/sections")
@department_required
def query_sections():
    """Technical query: the sections of the Help walkthrough, each a link to it."""
    from .queries import help_sections
    return jsonify(sections=[dict(s, url=url_for("dept.help_page") + f"#{s['n']}")
                             for s in help_sections(current_app.static_folder)],
                   help_url=url_for("dept.help_page"))


@bp.post("/query")
@department_required
def query_raise():
    """Academics query: raised as a ticket for the Office of Academic Affairs."""
    from .queries import raise_ticket
    if acting():
        return jsonify(ok=False, error="The Office cannot raise a query for a department."), 400
    # a form (with a screenshot, if one is attached) or JSON
    body = request.get_json(silent=True) or request.form.to_dict() or {}
    shot = request.files.get("screenshot")
    shot_bytes, shot_type = None, None
    if shot and shot.filename:
        shot_bytes, shot_type, problem = _screenshot(shot)
        if problem:
            return jsonify(ok=False, error=problem), 400
    subject = " ".join(str(body.get("subject") or "").split())
    text = str(body.get("text") or "").strip()
    if len(text) < 5:
        return jsonify(ok=False, error="Please write your question."), 400
    dept = _dept()
    me = _me()
    person = me.get("person") or {}
    page = str(body.get("page") or "")
    if not page.startswith("/"):
        page = ""
    where = " ".join(str(body.get("stage") or "").split())
    t = raise_ticket(dept, subject=subject, text=text, person=person, page=page,
                     year=_year(), actor=me["username"], where=where, shot_bytes=shot_bytes,
                     shot_type=shot_type, upload_root=current_app.config["UPLOAD_ROOT"])
    notify_record(dept, "query", text=f"{t['ticket']}: {subject or text[:80]}",
                  actor=me["username"], person=person.get("name", ""))
    audit(me["username"], "query.raised", f"{dept['dept_code']} {t['ticket']}")
    return jsonify(ok=True, ticket=t["ticket"])


@bp.route("/queries")
@department_required
def my_queries():
    """The department's tickets, each with its conversation with the Office."""
    from .queries import thread
    dept = _dept()
    items = list(get_db().queries.find({"dept_code": dept["dept_code"]}).sort("at", -1).limit(200))
    for q in items:
        q["thread"] = thread(q)
    page = render_template("dept/queries.html", dept=dept, items=items, acting=acting())
    if not acting():                  # opening it reads the Office's comments
        get_db().queries.update_many({"dept_code": dept["dept_code"], "reply_seen": False},
                                     {"$set": {"reply_seen": True}})
    return page


@bp.post("/queries/<qid>/comment")
@department_required
def my_query_comment(qid):
    """The department answers on its ticket's thread."""
    from bson import ObjectId
    from .queries import add_comment
    if acting():
        flash("The Office can't comment as the department — comment from Admin › Queries.", "error")
        return redirect(url_for("dept.my_queries"))
    try:
        oid = ObjectId(qid)
    except Exception:
        abort(404)
    dept, me = _dept(), _me()
    if not get_db().queries.find_one({"_id": oid, "dept_code": dept["dept_code"]}, {"_id": 1}):
        abort(404)
    text = request.form.get("text", "")
    if len(text.strip()) < 2:
        flash("Write your comment first.", "error")
    else:
        person = me.get("person") or {}
        t = add_comment(oid, "department", person.get("name") or dept.get("dept_name", ""), text)
        if t:
            notify_record(dept, "query", text=f"Comment on {t['ticket']}: {text.strip()[:80]}",
                          actor=me["username"], person=person.get("name", ""))
            audit(me["username"], "query.commented", f"{dept['dept_code']} {t['ticket']}")
            flash("Comment sent to the Office of Academic Affairs.", "success")
    return redirect(url_for("dept.my_queries") + f"#q-{qid}")


@bp.post("/query/<qid>/seen")
@department_required
def query_reply_seen(qid):
    """The department has read the Office's reply to its ticket."""
    from bson import ObjectId
    from .queries import mark_reply_seen
    try:
        oid = ObjectId(qid)
    except Exception:
        abort(404)
    if not acting():                  # the Office looking in doesn't read it for them
        mark_reply_seen(oid, _dept()["dept_code"])
    return redirect(url_for("dept.dashboard"))


def _screenshot(shot):
    """A screenshot's bytes and type, or why it cannot be taken."""
    from .queries import SHOT_MAX, SHOT_TYPES
    data = shot.read(SHOT_MAX + 1)
    kind = (shot.mimetype or "").lower()
    if kind not in SHOT_TYPES or not (data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff"
                                      or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")):
        return None, None, "The screenshot must be a PNG, JPG or WebP picture."
    if len(data) > SHOT_MAX:
        return None, None, "The screenshot is over 5 MB."
    return data, kind, ""


@bp.post("/bug")
@department_required
def bug_report():
    """Report a bug: its name, the e-mail (from the sign-in), where it is, what
    went wrong, and a screenshot (required). Sent to the Office as a ticket."""
    from .queries import report_bug
    if acting():
        return jsonify(ok=False, error="The Office cannot report a bug for a department."), 400
    f = request.form
    title = " ".join(str(f.get("title") or "").split())
    text = str(f.get("text") or "").strip()
    where = " ".join(str(f.get("where") or "").split()) or "Somewhere else"
    me = _me()
    person = me.get("person") or {}
    email = (person.get("email") or f.get("email") or "").strip().lower()
    shot = request.files.get("screenshot")
    if len(title) < 3:
        return jsonify(ok=False, error="Give the bug a name."), 400
    if "@" not in email or "." not in email.split("@")[-1]:
        return jsonify(ok=False, error="Give a working e-mail."), 400
    if len(text) < 5:
        return jsonify(ok=False, error="Say what the issue is."), 400
    if not shot or not shot.filename:
        return jsonify(ok=False, error="Add a screenshot — it is required."), 400
    data, kind, problem = _screenshot(shot)
    if problem:
        return jsonify(ok=False, error=problem), 400
    dept = _dept()
    page = str(f.get("page") or "")
    t = report_bug(dept, title=title, text=text, where=where, email=email, person=person,
                   shot_bytes=data, shot_type=kind, upload_root=current_app.config["UPLOAD_ROOT"],
                   page=page if page.startswith("/") else "", year=_year(), actor=me["username"])
    notify_record(dept, "bug", text=f"{t['ticket']}: {title} ({where})",
                  actor=me["username"], person=person.get("name", ""))
    audit(me["username"], "bug.reported", f"{dept['dept_code']} {t['ticket']}")
    return jsonify(ok=True, ticket=t["ticket"])


@bp.route("/versions")
@department_required
def versions():
    dept = _dept()
    sub = get_or_create_submission(dept["dept_code"], _year())
    rows = people.history(dept["dept_code"], _year())
    # what each version changed, against the one before it on the same stage
    by_part = {}
    for v in reversed(rows):
        k = (v["stage"], v["programme_code"])
        v["changes"] = describe_changes(v["stage"], by_part.get(k), v.get("data"))
        by_part[k] = v.get("data")
        v["title"] = STAGE_BY_KEY.get(v["stage"], {}).get("title", v["stage"])
        v["url"] = (url_for("dept.stage", stage_key=v["stage"], programme_code=v["programme_code"])
                    if v["programme_code"] else url_for("dept.stage", stage_key=v["stage"]))
        st = _part(sub, v["stage"], v["programme_code"]).get("status")
        v["locked"] = st in ("submitted", "approved")
        v["latest"] = False
    for k in by_part:
        newest = next(v for v in rows if (v["stage"], v["programme_code"]) == k)
        newest["latest"] = True
    return render_template("dept/versions.html", dept=dept, rows=rows, keep_days=people.KEEP_DAYS,
                           person=_person(), stage=request.args.get("stage"))


@bp.post("/versions/<vid>/restore")
@department_required
def version_restore(vid):
    from bson import ObjectId
    from bson.errors import InvalidId
    dept = _dept()
    try:
        v = get_db().versions.find_one({"_id": ObjectId(vid), "dept_code": dept["dept_code"],
                                        "academic_year": _year()})
    except InvalidId:
        v = None
    if not v:
        abort(404)
    sub = get_or_create_submission(dept["dept_code"], _year())
    code = v["programme_code"] or None
    was = _part(sub, v["stage"], code).get("status")
    locked = was in ("submitted", "approved")
    if locked and not acting():                      # the Office may restore one, and it stays as it was
        flash("That stage is submitted, so it cannot be changed. Ask the Office of Academic Affairs "
              "to send it back first.", "error")
        return redirect(url_for("dept.versions"))
    programme = None
    if code:
        programme = next((p for p in programmes_of(sub, dept) if p.get("programme_code") == code), None)
    before = _stored_data(sub, v["stage"], code)
    save_draft(dept["dept_code"], _year(), v["stage"], v.get("data") or {}, code,
               status=was if locked else "draft")
    who_was = v.get("name") or "someone"
    people.keep(dept["dept_code"], _year(), v["stage"], code, v.get("data") or {}, _person(), kind="restore")
    _tell(dept, "saved", v["stage"], programme,
          changes=describe_changes(v["stage"], before, v.get("data") or {}))
    audit(_me()["username"], "version.restore", f"{v['stage']} {code or ''} from {v['at']}")
    flash(f"Restored the version {who_was} saved on {to_ist(v['at']).strftime('%d %b, %H:%M')}.", "success")
    return redirect(url_for("dept.stage", stage_key=v["stage"], programme_code=code) if code
                    else url_for("dept.stage", stage_key=v["stage"]))


def _part(sub, stage_key, programme_code=None):
    if programme_code:
        return ((sub.get("programmes") or {}).get(programme_code) or {}).get(stage_key) or {}
    return (sub.get("stages") or {}).get(stage_key) or {}


# ---------------------------------------------------------------------------
# dashboard
# ---------------------------------------------------------------------------

@bp.route("/")
@department_required
def dashboard():
    return render_template("dept/dashboard.html", **_dashboard_ctx())


@bp.route("/progress")
@department_required
def progress_page():
    """Every stage and programme, with what is done and what is left."""
    return render_template("dept/progress.html", **_dashboard_ctx())


def _dashboard_ctx():
    dept = _dept()
    # the test login: its test programme, every part filled, to replicate from
    from . import demo_dept
    demo_dept.ensure_test_demo(dept, _year())
    sub = get_or_create_submission(dept["dept_code"], _year())
    open_comments = list(get_db().comments.find({"dept_code": dept["dept_code"], "academic_year": _year(),
                                                 "status": "open"}).sort("at", -1))
    for c in open_comments:
        c["url"] = (url_for("dept.stage", stage_key=c["stage"], programme_code=c["programme_code"])
                    if c.get("programme_code") else url_for("dept.stage", stage_key=c["stage"]))
        c["where"] = STAGE_BY_KEY.get(c["stage"], {}).get("title", c["stage"]) + \
            (f" · {c['programme_code']}" if c.get("programme_code") else "")
    from .queries import unseen_replies
    query_replies = unseen_replies(dept["dept_code"])
    from .workflow import po_to_add, skills_to_add
    po_todo = [{**t, "url": url_for("dept.stage", stage_key=t["key"], programme_code=t["code"])}
               for t in po_to_add(sub, dept)]
    skill_todo = [{**t, "url": url_for("dept.stage", stage_key=t["key"], programme_code=t["code"])}
                  for t in skills_to_add(sub, dept)]
    drive = None                      # no Drive import on the live portal
    # each programme's steps as a row of dots
    prog_rows, prog_heads = [], []
    for p in programmes_of(sub, dept):
        steps = _programme_steps(sub, p["programme_code"])
        prog_heads = prog_heads or [st["label"] + (" · current" if st["key"] == "prog_syllabus" else "")
                                    for st in steps]
        # an earlier batch not begun is optional, not overdue
        shown = [{**st, "status": "optional" if st["optional"] and st["status"] == "open" else st["status"]}
                 for st in steps]
        needed = [st for st in steps if not st["optional"]]
        prog_rows.append({"code": p["programme_code"], "name": p["programme_name"], "level": p.get("level") or "",
                          "steps": shown, "url": steps[0]["url"] if steps else "#",
                          "done": all(st["status"] == "submitted" for st in needed),
                          "submitted": sum(st["status"] == "submitted" for st in needed), "parts": len(needed)})
    return dict(dept=dept, submission=sub, open_comments=open_comments, query_replies=query_replies,
                person=_person(), skill_todo=skill_todo, po_todo=po_todo,
                           prog_rows=prog_rows, prog_heads=prog_heads,
                           drive=drive and {"title": drive["title"],
                                            "folder": (drive.get("source") or {}).get("folder"),
                                            "done": bool(sub.get("autofilled"))},
                           board=stage_board(sub), progress=progress(sub),
                           programmes=programmes_of(sub, dept), year=_year(),
                           next_step=next_action(sub), resume=_resume(sub, dept),
                           programmes_done=_programmes_done(sub, dept),
                           level_counts=_level_counts(prog_rows))


# ---------------------------------------------------------------------------
# a stage
# ---------------------------------------------------------------------------

@bp.route("/stage/<stage_key>")
@bp.route("/stage/<stage_key>/<programme_code>")
@department_required
def stage(stage_key, programme_code=None):
    stage_def = STAGE_BY_KEY.get(stage_key) or abort(404)
    if stage_key == "prog_revision":
        # Course Revision is done in the Syllabus now, course by course
        return redirect(url_for("dept.stage", stage_key="prog_syllabus", programme_code=programme_code)
                        if programme_code else url_for("dept.stage", stage_key="curriculum"))
    dept = _dept()
    # an earlier batch the department is not asked for (Settings, or its faculty's own)
    if stage_def.get("existing_batch") and stage_key not in [b["key"] for b in batches(dept=dept)["existing"]]:
        abort(404)
    sub = get_or_create_submission(dept["dept_code"], _year())

    top_key = stage_def.get("parent") or stage_key
    status = compute_status(sub, stage_key)
    if status == "locked" and acting():
        status = "open"
    if status == "locked":
        prev = STAGE_BY_KEY[STAGE_KEYS[STAGE_KEYS.index(top_key) - 1]]["title"]
        flash(f"“{STAGE_BY_KEY[top_key]['title']}” opens once you have submitted “{prev}”.",
              "info")
        return redirect(url_for("dept.dashboard"))

    programme = None
    if stage_def.get("per_programme"):
        programmes = programmes_of(sub, dept)
        if not programmes:
            flash("Keep at least one programme in Department Information first.", "info")
            return redirect(url_for("dept.dashboard"))
        if stage_def.get("parts") or not programme_code:
            return _programme_hub(STAGE_BY_KEY[top_key], programmes, sub, dept)
        programme = next((p for p in programmes
                          if p.get("programme_code") == programme_code), None) or abort(404)
        if stage_def.get("existing_batch") and stage_key not in [b["key"] for b in programme_batches(programme)]:
            abort(404)                 # a PG programme has no batch asked only for semesters 5 and 6
        state = programme_stage_state(sub, programme_code, stage_key)
        status = part_status(sub, programme_code, stage_key)
    else:
        state = stage_state(sub, stage_key)

    synced = False
    if programme:
        data = dict(state.get("data") or {})
        if status in OPENABLE:
            # a section the draft has never held opens with its prefill
            for key, value in prefill_for(stage_key, dept, _year(), programme, sub).items():
                data.setdefault(key, value)
                # a box left empty (Programme details › Batch) opens with its worked-out value
                if isinstance(value, dict) and isinstance(data.get(key), dict) and key == "details" \
                        and not str(data[key].get("batch") or "").strip() and value.get("batch"):
                    data[key] = {**data[key], "batch": value["batch"]}
        # read-only values follow the record they are copied from
        for key, vals in prefill_for(stage_key, dept, _year(), programme, sub,
                                     readonly_only=True).items():
            if isinstance(data.get(key), dict):
                data[key] = {**data[key], **vals}
    else:
        data, synced = form_data(stage_key, sub, dept, _year(), status in OPENABLE)

    credit_matrix = None
    if any(s.get("type") in ("credit_matrix", "credit_distribution")
           for s in stage_def["sections"]):
        doc = rules_doc()
        track = U.get_track((programme or {}).get("degree_level"))
        credit_matrix = {
            "track": track,
            "track_label": U.TRACKS.get(track, "Not a UG programme"),
            "rows": U.blank_credit_matrix(doc.get("table2") or U.DEFAULT_TABLE_2,
                                          track or "ug3",
                                          (programme or {}).get("degree_level")),
            "total": (doc.get("totals") or U.DEFAULT_TOTALS).get(track or "ug3"),
            "in_lieu": U.IN_LIEU_RULE,
            "needs_in_lieu": (programme or {}).get("degree_level") == U.HONOURS_NO_RESEARCH,
        }

    # the arithmetic the form fills in by itself — the same figures the
    # server checks against
    other = U.DEFAULT_OTHER_RULES
    calc = {
        "weights": other["credit_from_hours"],
        "marks_per_credit": other["marks_per_credit"],
        "max_per_course": other["max_credits_per_course"],
        "nep_to_key": U.NEP_CATEGORY_TO_KEY,
        "required_total": (credit_matrix or {}).get("total"),
        # which semester 7-8 courses count: "honours", "research" or None
        "track": U.honours_track((programme or {}).get("degree_level")),
        # the UGC total for each degree, for Programme Information's credits
        "degree_totals": {d: (rules_doc().get("totals") or U.DEFAULT_TOTALS).get(t)
                          for d, t in U.DEGREE_TO_TRACK.items() if t},
        # UGC Table 2 as the Office set it (Admin › UGC Table 2 credits): each
        # category's minimum and maximum for 3-year and 4-year, and the totals
        # — the Classification of Credits marks a total that falls outside in red
        "ugc_table": {
            "rows": [{"key": r["key"], "label": r["label"],
                      **{t: {k: (r.get(t) or {}).get(k) for k in ("min", "max", "applicable")}
                         for t in ("ug3", "ug4")}}
                     for r in (rules_doc().get("table2") or U.DEFAULT_TABLE_2)],
            "totals": rules_doc().get("totals") or U.DEFAULT_TOTALS,
            "tracks": dict(U.DEGREE_TO_TRACK),
            "honours_no_research": U.HONOURS_NO_RESEARCH,
        },
    }

    fill = []
    if status in OPENABLE:
        if stage_key.startswith("prog_syllabus") and programme:
            fill = course_fill_source(sub, programme["programme_code"])
        elif stage_key == "prog_revision" and programme:
            fill = revision_fill_source(sub, programme["programme_code"])

    linked = stage_key == "prog_curriculum" or bool(stage_def.get("existing_batch"))
    # (Course Revision too: it says when a course's syllabus is not added yet)
    syllabi = _syllabus_index(sub, stage_key, programme) if linked or stage_key == "prog_revision" else []
    # where each course's Revision link goes
    # (each course's revision is done in the current batch's Syllabus)
    revision_url = (url_for("dept.stage", stage_key="prog_syllabus", programme_code=programme["programme_code"])
                    if linked and not stage_def.get("existing_batch") and programme else "")
    course_map, back, back_label, structure_courses = {}, None, "", {}
    if programme and (stage_key.startswith("prog_syllabus") or stage_key == "prog_revision"):
        # each course's semester and course group: an earlier batch's own
        # course list first, then the programme structure
        cur = programme_stage_state(sub, programme["programme_code"], "prog_curriculum").get("data") or {}
        # a PG programme's courses are in the PG Course Matrix's categories
        from .schema import is_pg
        course_deg = (cur.get("details") or {}).get("degree_level") or programme.get("degree_level")
        pg = is_pg(course_deg)
        from .schema import batch_flow
        own_groups = batch_flow(dept, course_deg)          # FET: PCC, BSC … are shown as chosen
        # Law's current batch: its own list too (an earlier batch of Law keeps the old one)
        law_own = bool(programme.get("law")) and not stage_def.get("existing_batch")
        law_cats = law_own or ("earlier" if programme.get("law") else False)
        own = (data.get("batch_courses") or []) if stage_def.get("existing_batch") and isinstance(data, dict) else []
        # the programme structure's own courses, code → title, to match an
        # earlier batch's course to the current one of the same name
        for r in cur.get("semester_structure") or []:
            for code, title in course_options((r or {}).get("course_code"), (r or {}).get("course_title")):
                structure_courses.setdefault(code.upper(), title)
        for r in list(own) + list(cur.get("semester_structure") or []):
            r = r or {}
            for code, title in course_options(r.get("course_code"), r.get("course_title")):
                if code.upper() not in course_map:
                    course_map[code.upper()] = {"semester": r.get("semester"),
                                                "group": course_category(r.get("nep_category"), r.get("credits"),
                                                                         flow=own_groups or law_own, pg=pg, law=law_cats,
                                                                         sos=bool(programme.get("sos"))),
                                                "title": title}
        # the DSE basket's courses (the test department): grouped by track
        from .workflow import basket_courses
        for r, label in basket_courses(cur, programme, dept):
            for code, title in course_options(r.get("course_code"), r.get("course_title")):
                if code.upper() not in course_map:
                    course_map[code.upper()] = {"semester": r.get("semester"),
                                                "group": "DSE basket · " + label.split(" › ")[0],
                                                "title": title, "track": label}
        # each bucket's courses (Minor 1 …): its row's semester and group; an earlier batch's own first
        from .workflow import popup_courses, slot_courses
        for rows_, minors_ in ((own, popup_courses(data) if stage_def.get("existing_batch") else None),
                               (cur.get("semester_structure"), popup_courses(cur))):
            for c, slot, label in slot_courses(rows_, minors_):
                for code, title in course_options(c.get("course_code"), c.get("course_title")):
                    if code.upper() not in course_map:
                        course_map[code.upper()] = {"semester": slot.get("semester"),
                                                    "group": course_category(slot.get("nep_category"),
                                                                             slot.get("credits"), flow=own_groups or law_own, pg=pg, law=law_cats,
                                                                         sos=bool(programme.get("sos"))),
                                                    "title": title, "track": label}
        # back to where the course link was clicked: the programme structure,
        # or an earlier batch's curriculum (its course list)
        came = request.args.get("from") or ""
        came_def = STAGE_BY_KEY.get(came) or {}
        if stage_def.get("existing_batch"):
            # shown on the batch's Syllabus page (the page script hides it on its Curriculum)
            back = url_for("dept.stage", stage_key=stage_key, programme_code=programme["programme_code"],
                           view="curriculum") + "#sec-batch_courses"
            back_label = f"Curriculum · Batch of {stage_def.get('batch', '')}"
        elif came_def.get("existing_batch"):
            back = url_for("dept.stage", stage_key=came, programme_code=programme["programme_code"],
                           view="curriculum") + "#sec-batch_courses"
            back_label = f"Curriculum · Batch of {came_def.get('batch', '')}"
        else:
            back = url_for("dept.stage", stage_key="prog_curriculum",
                           programme_code=programme["programme_code"]) + "#sec-semester_structure"
            back_label = "Programme structure — semester scheme"
    # a syllabus: the programme's Objective, which each course's Course Objectives starts from
    # and its POs and PSOs, the columns of every course's CO-PO-PSO Mapping
    programme_objectives, outcome_cols, outcomes_url = "", [], ""
    if programme and stage_key.startswith("prog_syllabus"):
        from .schema import objective_lines, programme_columns
        profile = ((programme_stage_state(sub, programme["programme_code"], "prog_curriculum").get("data") or {})
                   .get("profile") or {})
        programme_objectives = "\n".join(objective_lines(profile.get("objective")))
        outcome_cols = programme_columns(profile)
        outcomes_url = url_for("dept.stage", stage_key="prog_curriculum",
                               programme_code=programme["programme_code"]) + "#f-programme_outcomes"
    comments = list(get_db().comments.find({
        "dept_code": dept["dept_code"], "academic_year": _year(), "stage": stage_key,
        "programme_code": (programme or {}).get("programme_code", ""),
        "status": {"$in": ["open", "done"]}}).sort("at", -1))
    board = stage_board(sub)
    final, record = _final_step(sub, dept, stage_key, (programme or {}).get("programme_code"))
    step = next_step = None
    steps = []
    last_step = False
    if programme and stage_def.get("parent"):
        steps = _programme_steps(sub, programme["programme_code"])
        keys = [st["key"] for st in steps]
        if stage_key in keys:
            i = keys.index(stage_key)
            step = steps[i]
            next_step = steps[i + 1] if i + 1 < len(steps) else None
            last_step = next_step is None
            if last_step:
                np_ = _next_programme(sub, dept, programme["programme_code"])
                next_step = np_ and {**np_, "label": "the next programme"}
    _note_place(dept, stage_key, (programme or {}).get("programme_code"))
    # every part of the programme submitted: its report, as the Office sees it, under the page
    # every part of the programme submitted: its submission, to see
    programme_done = bool(steps) and all(st["status"] == "submitted" for st in steps if not st["optional"])
    # this page's own document in "Your submission"
    my_doc = None
    if programme and stage_def.get("parent"):
        if stage_def.get("existing_batch"):
            my_doc = {"batch": stage_key, "doc": {"syllabus": "s", "revision": "v"}.get(request.args.get("view"), "c")}
        elif stage_key in ("prog_curriculum", "prog_syllabus", "prog_revision"):
            my_doc = {"batch": "current", "doc": {v: k for k, v in CURRENT_PART.items()}[stage_key]}
    # a PG programme fills the PG Course Matrix: its own course groups and wording
    from .schema import for_level, category_groups
    deg = ((data.get("details") or {}) if isinstance(data, dict) and isinstance(data.get("details"), dict)
           else {}).get("degree_level") or (programme or {}).get("degree_level")
    # a degree worked out from the structure does not narrow the form: semesters 7–8 stay open to add
    worked_out = isinstance(data, dict) and isinstance(data.get("details"), dict) \
        and data["details"].get("_degree_auto")
    page_stage = for_level(stage_def, None if worked_out else deg)
    # an upload box the Office has made not mandatory
    from .keyword_match import relax
    page_stage = relax(page_stage)
    if stage_def.get("existing_batch"):
        page_stage = _batch_semesters(page_stage, programme)
    # an FET department's earlier batch: the current batch's course categories
    from .schema import batch_flow, batch_flow_stage
    as_current = bool(stage_def.get("existing_batch")) and batch_flow(dept, deg)
    if as_current:
        page_stage = batch_flow_stage(page_stage)
    # a "No UGC" department: a UG structure is one flow, semesters 1 to 8
    from .schema import flow_rows, flow_stage, has_tracks, is_flow, semester_limit, with_semesters
    flow = stage_key == "prog_curriculum" and is_flow(dept) and page_stage.get("level") != "PG"
    if flow:
        page_stage = flow_stage(page_stage)
    if stage_key == "prog_curriculum" and page_stage.get("level") != "PG" and semester_limit(dept, deg):
        # a Law UG or an FET UG programme: semesters 1 to 10
        page_stage = with_semesters(page_stage, semester_limit(dept, deg))
    if stage_key == "prog_curriculum":
        # Programme details › Batch: a year typed alone runs to the end of the degree
        from .schema import degree_years
        yrs = degree_years((programme or {}).get("degree_level") or deg)
        if yrs:
            import copy
            page_stage = copy.deepcopy(page_stage)
            for sec in page_stage["sections"]:
                for f in sec.get("fields") or []:
                    if f.get("name") == "batch":
                        f["batch_years"] = yrs
        calc = {**calc, "flow": True, "track": None, "required_total": None}
        credit_matrix = None
    # Tracks and Sub-tracks, and the structure's slot rows, as Admin › Track based rules sets the
    # department — Tracks and Sub-tracks for a BCA programme only, in every batch
    from .schema import track_mode, with_slots
    mode = track_mode(dept, programme or {})
    tracked = has_tracks(dept, programme or {}) and page_stage.get("level") != "PG"
    if tracked and (stage_key == "prog_curriculum" or stage_def.get("existing_batch")):
        from .schema import track_tree, with_batch_tracks, with_dse_basket
        page_stage = with_dse_basket(page_stage, mode) if stage_key == "prog_curriculum" \
            else with_batch_tracks(page_stage, mode)
        if isinstance(data, dict):
            if not isinstance(data.get("details"), dict):
                data["details"] = {}
            data["details"]["dse_tracks"] = track_tree(data["details"].get("dse_tracks"))
    if stage_def.get("existing_batch") and not tracked:
        # an earlier batch of Sem 3–4 (not of Sem 5–6): the Minor buckets, as the current batch
        from .schema import batch_has_slots, is_pg, with_batch_slots
        b = next((x for x in programme_batches(programme) if x["key"] == stage_key), None)
        if b and batch_has_slots(b["semesters"]):
            page_stage = with_batch_slots(page_stage, "pg" if is_pg(deg) else "flow_plain" if as_current else "ugc")
    if stage_key == "prog_curriculum" and page_stage.get("level") != "PG":
        page_stage = with_slots(page_stage, mode)
        from .schema import no_top_dse, without_top_dse
        if no_top_dse(dept) and not (programme or {}).get("law"):
            page_stage = without_top_dse(page_stage)    # Law and Allied Healthcare: no DSE box on top
        # Admin › Rules & UGC: no Honours — the 3-year degree only
        from .schema import honours_on, without_honours
        if not honours_on(dept) and not (programme or {}).get("law"):       # an LL.B. runs five years
            page_stage = without_honours(page_stage)
    if (programme or {}).get("sos"):
        # the School of Sciences: tracks and streams, and the pop-up categories, in every batch
        from .sos import sos_stage
        page_stage = sos_stage(page_stage)
    if stage_key == "prog_curriculum":
        law = bool((programme or {}).get("law"))
        data = category_groups(data, deg, flow=flow, law=law, sos=bool((programme or {}).get("sos")))
        if law:
            from .law import law_stage, rows_ready
            page_stage = law_stage(page_stage, data, programme)
            data = rows_ready(data)
        if flow:
            data = flow_rows(data)
    elif stage_def.get("existing_batch"):
        law = "earlier" if (programme or {}).get("law") else False
        data = category_groups(data, deg, "batch_courses", flow=as_current, law=law, sos=bool((programme or {}).get("sos")))
        if law:
            from .law import law_choice
            page_stage = law_choice(page_stage, data, {**programme, "degree_level": deg})
    elif stage_key == "prog_syllabus" and programme and isinstance(data, dict):
        # each course's revision answers, as typed before on the Course Revision page
        from .workflow import adopt_revision
        data = adopt_revision(sub, programme["programme_code"], data)
    # where "go to the next stage" leads when this one is left as a draft
    if next_step and next_step.get("url"):
        skip_to = {"url": next_step["url"], "label": next_step.get("label") or next_step.get("title") or ""}
    elif not stage_def.get("parent"):
        later = [k for k in STAGE_KEYS[STAGE_KEYS.index(stage_key) + 1:]
                 if not STAGE_BY_KEY[k].get("parent")] if stage_key in STAGE_KEYS else []
        skip_to = ({"url": url_for("dept.stage", stage_key=later[0]), "label": STAGE_BY_KEY[later[0]]["title"]}
                   if later else None)
    else:
        skip_to = None
    return render_template("dept/stage.html", calc=calc, fill=fill, stage=page_stage, dept=dept, submission=sub,
                           skip_to=skip_to,
                           final=final, record=record, syllabi=syllabi, revision_url=revision_url, comments=comments,
                           step=step, next_step=next_step, last_step=last_step, prog_steps=steps,
                           course_map=course_map, back_to_structure=back, back_label=back_label,
                           structure_courses=structure_courses, revision_year=revision_year(sub),
                           programme_objectives=programme_objectives, outcome_cols=outcome_cols,
                           outcomes_url=outcomes_url,
                           programme_done=programme_done, my_doc=my_doc,
                           bloom_verbs=BLOOM_VERB_LEVEL,
                           add_level=(request.args.get("add") if request.args.get("add") in ("UG", "PG")
                                      and stage_key == "dept_info" else ""),
                           back_to=(url_for("dept.stage", stage_key="curriculum")
                                    if request.args.get("back") == "curriculum"
                                    and stage_key == "dept_info" else ""),
                           state=state, data=data, status=status, programme=programme,
                           reopen=_reopen_info(sub, stage_def, state, status, programme),
                           credit_matrix=credit_matrix, year=_year(),
                           readonly=(status == "submitted" and not acting()), synced=synced,
                           batch_tag=(batches()["current"] if stage_def.get("batch") == "current"
                                      else stage_def.get("batch") or ""),
                           parts=_parts_nav(sub, stage_def, programme),
                           prog_tree=_programme_tree(sub, dept, programme),
                           programmes_done=_programmes_done(sub, dept),
                           suggest_phrases=_suggest_phrases(sub, dept),
                           skill_tags=_skill_tags(stage_key, programme),
                           prev_skills=(previous_skills(sub, programme["programme_code"], stage_key)
                                        if programme and has_skill_mapping(stage_key) else {}),
                           replicate=replicate_ctx(sub, dept, programme, stage_key),
                           prev_courses=(previous_courses(sub, programme["programme_code"])
                                         if programme and stage_key == "prog_syllabus" else {}),
                           not_revised=(sorted(not_revised_codes(sub, programme["programme_code"]))
                                        if programme and stage_key == "prog_syllabus" else []),
                           board=board, groups=grouped_board(board))


@bp.route("/programmes/add")
@department_required
def add_programme():
    """From Curriculum: "add a new UG / PG programme". Department Information
    holds the programme list, so go there — reopened if it was already
    submitted — with a new row started, and come back to Curriculum after."""
    # no level: reopened only to change the list (tick or add), from the
    # submitted Department Information page itself
    level = {"PG": "PG", "UG": "UG"}.get(request.args.get("level"), "")
    dept = _dept()
    sub = get_or_create_submission(dept["dept_code"], _year())
    if sub.get("status") == "sealed":
        flash("This record is complete and sealed. Ask the Office of Academic Affairs to reopen "
              "Department Information before adding a programme.", "error")
        return redirect(url_for("dept.stage", stage_key="curriculum" if level else "dept_info"))
    if stage_state(sub, "dept_info").get("status") == "submitted":
        get_db().submissions.update_one(
            {"dept_code": dept["dept_code"], "academic_year": _year()},
            {"$set": {"stages.dept_info.status": "draft", "updated_at": now()},
             "$unset": {"stages.dept_info.returned_note": ""}})
        audit(_me()["username"], "stage.reopened", f"{dept['dept_code']}/dept_info",
              {"why": f"add a new {level} programme" if level else "change the programmes"})
    if not level:
        flash("Department Information is open again: change the programmes, then submit it again.", "info")
        return redirect(url_for("dept.stage", stage_key="dept_info"))
    return redirect(url_for("dept.stage", stage_key="dept_info", add=level, back="curriculum"))


def _programme_of(sub, code):
    """A programme's record (its level and degree), from its code."""
    return next((p for p in programmes_of(sub, _dept()) if p.get("programme_code") == code), None) or {}


def _part_item(sub, code, k, s=None, programme=None):
    """One part of a programme as the menus show it, with its batch tag (a
    PG programme's semesters up to its last)."""
    d = STAGE_BY_KEY[k]
    tag = ""
    if d.get("batch") == "current":
        tag = batches(s)["current"]
    elif d.get("existing_batch"):
        tag = d["batch"]
    sems = ""
    if d.get("existing_batch"):
        b = next((x for x in programme_batches(programme, s) if x["key"] == k), None)
        sems = semester_short((b or {}).get("semesters"))
    return {"key": k, "title": d["title"], "tag": tag, "sems": sems,
            "existing": bool(d.get("existing_batch")), "optional": bool(d.get("optional")),
            "status": part_status(sub, code, k)}


def _programme_tree(sub, dept, current=None):
    """The side menu's Curriculum branch: UG / PG, each programme, its parts."""
    stage_def = next((s for s in STAGE_BY_KEY.values() if s.get("parts")), None)
    if not stage_def:
        return []
    here = (current or {}).get("programme_code")
    cfg = app_settings_doc()
    levels = {"UG": [], "PG": []}
    for p in programmes_of(sub, dept):
        levels["PG" if p["level"] in ("PG", "PGD") else "UG"].append({
            "code": p["programme_code"], "name": p["programme_name"],
            "here": p["programme_code"] == here,
            "parts": [_part_item(sub, p["programme_code"], k, cfg, p) for k in parts_for(stage_def, cfg, p)],
        })
    tree = []
    for name, progs in levels.items():
        if progs:
            tree.append({"name": name, "programmes": progs,
                         "here": any(x["here"] for x in progs),
                         "done": sum(1 for x in progs
                                     if all(pt["status"] == "submitted" for pt in x["parts"]
                                            if not pt["optional"]))})
    return tree


def _parts_nav(sub, stage_def, programme):
    """Curriculum · Syllabus · Course Revision, as tabs across one programme."""
    if not programme or not stage_def.get("parent"):
        return []
    parent = STAGE_BY_KEY[stage_def["parent"]]
    cfg = app_settings_doc()
    return [dict(_part_item(sub, programme["programme_code"], k, cfg, programme), here=k == stage_def["key"])
            for k in parts_for(parent, cfg, programme)]


def _programme_hub(stage_def, programmes, sub, dept):
    """The Curriculum stage: the mapped programmes, UG and PG, three parts each."""
    groups = {}
    for p in programmes:
        p = dict(p)
        p["parts"] = []
        cfg = app_settings_doc()
        for k in parts_for(stage_def, cfg, p):
            st = programme_stage_state(sub, p["programme_code"], k)
            p["parts"].append(dict(_part_item(sub, p["programme_code"], k, cfg, p),
                                   errors=(st.get("summary") or {}).get("errors", 0),
                                   note=st.get("returned_note")))
        # the parts that count: the current batch (earlier batches are optional records)
        counted = [x for x in p["parts"] if not x["optional"]]
        p["done"] = sum(1 for x in counted if x["status"] == "submitted")
        p["total"] = len(counted)
        p["state"] = ("done" if p["done"] == p["total"] else
                      "returned" if any(x["status"] == "returned" for x in counted) else
                      "progress" if any(x["status"] in ("draft", "submitted") for x in counted) else "new")
        p["filled"] = sum(1 for x in counted if x["status"] in ("draft", "submitted"))
        p["url"] = url_for("dept.stage", stage_key=counted[0]["key"], programme_code=p["programme_code"])
        groups.setdefault("PG" if p["level"] in ("PG", "PGD") else "UG", []).append(p)
    board = stage_board(sub)
    level = request.args.get("level", "").upper()
    if level not in groups:
        level = "UG" if "UG" in groups else "PG"
    return render_template("dept/choose_programme.html", stage=stage_def, groups=groups, level=level,
                           submission=sub, dept=dept, board=board,
                           groups_board=grouped_board(board),
                           status=compute_status(sub, stage_def["key"]))


# ---------------------------------------------------------------------------
# JSON endpoints used by the form renderer
# ---------------------------------------------------------------------------

def _guard(stage_key, programme_code=None, light=False):
    """light: what a save needs of the record — every stage, and only this
    programme of all of them (each programme's answers can run long; an
    autosave every few seconds should not fetch them all)."""
    dept = _dept()
    sub = None
    if light and (not programme_code or re.fullmatch(r"[A-Za-z0-9_-]+", programme_code)):
        fields = {"dept_code": 1, "academic_year": 1, "status": 1, "stages": 1}
        if programme_code:
            fields[f"programmes.{programme_code}"] = 1
        sub = get_db().submissions.find_one({"dept_code": dept["dept_code"], "academic_year": _year()}, fields)
    sub = sub or get_or_create_submission(dept["dept_code"], _year())
    stage_def = STAGE_BY_KEY.get(stage_key)
    closed = (jsonify({"ok": False, "error": "This stage is not open for editing."}), 409)
    if not stage_def or stage_def.get("parts"):
        return None, None, None, closed
    if acting():
        pass                                         # the Office edits any stage, submitted or not
    elif stage_def.get("parent"):
        if (not programme_code or compute_status(sub, stage_key) == "locked"
                or part_status(sub, programme_code, stage_key) == "submitted"):
            return None, None, None, closed
    elif compute_status(sub, stage_key) not in OPENABLE:
        return None, None, None, closed
    programme = None
    if programme_code:
        programme = next((p for p in programmes_of(sub, dept)
                          if p.get("programme_code") == programme_code), None)
        if not programme:
            return None, None, None, (jsonify({"ok": False,
                                               "error": "Unknown programme."}), 404)
    return dept, sub, programme, None


def _sheet_filled(r):
    """A course's syllabus sheet has its outcomes and at least one module."""
    return bool(str(r.get("outcomes") or "").strip()
                and any(isinstance(m, dict) and str(m.get("revised") or m.get("title") or "").strip()
                        for m in r.get("modules") or []))


def _syllabus_index(sub, stage_key, programme):
    """For a programme's Curriculum: every syllabus it has — the current
    batch's and each earlier batch's — with its courses' codes and titles,
    so each course row can say whether its syllabus is there and open it."""
    from .workflow import programme_stage_state
    if not programme:
        return []
    code = programme["programme_code"]
    out = []
    keys = [k for k in parts_for(STAGE_BY_KEY["curriculum"], programme=programme) if k.startswith("prog_syllabus")]
    for k in keys:
        sd = STAGE_BY_KEY[k]
        data = programme_stage_state(sub, code, k).get("data") or {}
        courses = [{"code": str(r.get("course_code") or "").strip(),
                    "title": str(r.get("course_title") or "").strip(),
                    # its outcomes and a module are in: Course Revision can go on from it
                    "filled": _sheet_filled(r)}
                   for r in (data.get("courses") or []) if isinstance(r, dict) and r.get("course_code")]
        out.append({"key": k, "current": k == "prog_syllabus",
                    "label": "Batch of " + batches()["current"] + " (current)" if k == "prog_syllabus"
                             else "Batch of " + (sd.get("batch") or ""),
                    "url": url_for("dept.stage", stage_key=k, programme_code=code),
                    "courses": courses})
    return out


def _final_step(sub, dept, stage_key, programme_code=None):
    """Whether submitting this stage completes the whole record — the one
    submit that opens the review — and the record, stage by stage and part
    by part, for that review."""
    from .workflow import programme_stage_state
    record, final = [], True
    progs = programmes_of(sub, dept)
    for k in STAGE_KEYS:
        sd = STAGE_BY_KEY[k]
        if sd.get("parts"):
            for p in progs:
                for part in sd["parts"]:
                    st = programme_stage_state(sub, p["programme_code"], part)
                    here = part == stage_key and p["programme_code"] == programme_code
                    record.append({"title": f"{p.get('programme_name') or p['programme_code']} · "
                                            f"{STAGE_BY_KEY[part]['title']}",
                                   "status": "now" if here else (st.get("status") or "open"),
                                   "url": url_for("dept.stage", stage_key=part,
                                                  programme_code=p["programme_code"]),
                                   "at": to_ist(st["submitted_at"]).strftime("%d %b %Y") if st.get("submitted_at") else ""})
                    if not here and st.get("status") != "submitted":
                        final = False
            if not progs:
                final = False
            continue
        st = (sub.get("stages") or {}).get(k) or {}
        here = k == stage_key
        status = compute_status(sub, k)
        record.append({"title": sd["title"], "status": "now" if here else status,
                       "url": url_for("dept.stage", stage_key=k),
                       "at": to_ist(st["submitted_at"]).strftime("%d %b %Y") if st.get("submitted_at") else ""})
        if not here and status != "submitted":
            final = False
    # an optional part (an earlier batch's syllabus) is never the final step
    if (STAGE_BY_KEY.get(stage_key) or {}).get("optional"):
        final = False
    return final, record


def _pin_frozen(stage_key, data, dept, sub, programme):
    """A frozen section is whatever the Office's record says, whatever the
    page sent."""
    stage_def = STAGE_BY_KEY.get(stage_key) or {}
    # Programme details › Batch: "YYYY-YYYY" in numbers, whatever was typed ("23-24": 2023-2024)
    details = data.get("details") if stage_key == "prog_curriculum" else None
    if isinstance(details, dict) and str(details.get("batch") or "").strip():
        from .schema import degree_years, normalise_batch
        fixed = normalise_batch(details["batch"], degree_years((programme or {}).get("degree_level")))
        if fixed:
            data["details"] = {**details, "batch": fixed}
    frozen = [s["key"] for s in stage_def.get("sections", []) if s.get("frozen")]
    if frozen:
        pinned = prefill_for(stage_key, dept, _year(), programme, sub, readonly_only=True)
        for key in frozen:
            data[key] = pinned.get(key, {})
    if stage_key == "dept_info":
        from .schema import add_students
        data = add_students(data)
    return data


@bp.post("/api/<stage_key>/save")
@bp.post("/api/<stage_key>/<programme_code>/save")
@department_required
def api_save(stage_key, programme_code=None):
    dept, sub, programme, bad = _guard(stage_key, programme_code, light=True)
    if bad:
        return bad
    data = _pin_frozen(stage_key, request.get_json(silent=True) or {}, dept, sub, programme)
    before = _stored_data(sub, stage_key, programme_code)
    # the Office correcting a submitted stage leaves it submitted
    keep = acting() and _stored_status(sub, stage_key, programme_code) == "submitted"
    save_draft(dept["dept_code"], _year(), stage_key, data, programme_code,
               status="submitted" if keep else "draft")
    people.keep(dept["dept_code"], _year(), stage_key, programme_code, data, _person())
    _tell(dept, "saved", stage_key, programme, changes=describe_changes(stage_key, before, data))
    return jsonify({"ok": True, "saved_at": now().isoformat()})


# ---------------------------------------------------------------------------
# Replicate from another programme, a page at a time (app/programme_fill.py)
# ---------------------------------------------------------------------------

def _replicate_guard(programme_code):
    dept = _dept()
    sub = get_or_create_submission(dept["dept_code"], _year())
    programme = next((p for p in programmes_of(sub, dept) if p.get("programme_code") == programme_code), None)
    if not programme:
        return None, None, None, (jsonify({"ok": False, "error": "Unknown programme."}), 404)
    if sub.get("status") == "sealed" and not acting():
        return None, None, None, (jsonify({"ok": False, "error": "The record is final."}), 409)
    return dept, sub, programme, None


def replicate_ctx(sub, dept, programme, stage_key):
    """What the Curriculum or the current Syllabus page needs to offer
    replicating from another programme."""
    from . import programme_fill as PF
    if not programme or stage_key not in ("prog_curriculum", "prog_syllabus"):
        return None
    code = programme["programme_code"]
    out = {"programme": code, "name": programme.get("programme_name") or code, "page": stage_key,
           "locked": PF.locked(sub, code, stage_key, acting()),
           "syllabus_url": url_for("dept.stage", stage_key="prog_syllabus", programme_code=code),
           "url": url_for("dept.api_replicate", programme_code=code,
                          what="curriculum" if stage_key == "prog_curriculum" else "syllabus"),
           # the result's Preview and Download: this page's document in the Office's template
           "view_url": url_for("dept.programme_doc_view", programme_code=code,
                               kind="c" if stage_key == "prog_curriculum" else "s"),
           "docx_url": url_for("dept.programme_doc_file", programme_code=code,
                               kind="c" if stage_key == "prog_curriculum" else "s"),
           "dept_name": (dept or {}).get("dept_name") or ""}
    if stage_key == "prog_curriculum":
        out["sources"] = PF.curriculum_sources(sub, dept, code)
        out["has"] = PF.curriculum_filled(PF._data(sub, code, "prog_curriculum"))
        # the test login, with nothing to replicate from yet: where its test programme is chosen
        if (dept or {}).get("dept_code") == TEST_CODE:
            out["test_url"] = url_for("dept.stage", stage_key="dept_info")
    else:
        out.update(PF.syllabus_matches(sub, dept, code))
    return out


# ---------------------------------------------------------------------------
# The test login only: add the test programme (every part filled), and
# delete everything it has filled in, to start again.
# ---------------------------------------------------------------------------

TEST_CODE = "TEST"


def _test_dept():
    dept = _dept()
    if (dept or {}).get("dept_code") != TEST_CODE:
        abort(404)
    return dept


@bp.post("/test/programme")
@department_required
def test_programme():
    """Department Information (test login): the test programme added, with
    its Curriculum, every batch's Syllabus, each course's revision and skill
    mapping filled."""
    from . import demo_dept
    _test_dept()
    year = _year()
    prog, n = demo_dept.fill_test_demo(TEST_CODE, year)
    get_db().submissions.update_one({"dept_code": TEST_CODE, "academic_year": year},
                                    {"$set": {"test_demo_added": True}})
    audit(_me()["username"], "test.programme", f"{TEST_CODE} {prog['programme_code']} {n} parts")
    flash(f"Test programme {prog['programme_code']} added — every part filled. "
          "Open another programme to replicate from it.", "success")
    return redirect(url_for("dept.stage", stage_key="prog_curriculum", programme_code=prog["programme_code"]))


@bp.post("/test/clear")
@department_required
def test_clear():
    """Sidebar (test login): delete everything this login has filled in and
    uploaded, every year — the department and its login are kept."""
    import shutil
    _test_dept()
    if (request.form.get("confirm") or "").strip().upper() != "DELETE":
        flash("Nothing was deleted.", "error")
        return redirect(url_for("dept.dashboard"))
    db = get_db()
    from .drive_store import trash_later
    trash_later([r.get("drive_id") for r in db.files.find({"dept_code": TEST_CODE}, {"drive_id": 1})])
    counts = {col: db[col].delete_many({"dept_code": TEST_CODE}).deleted_count
              for col in ("submissions", "files", "comments", "notifications", "versions")}
    root = Path(current_app.config["UPLOAD_ROOT"])
    for year_dir in (root.iterdir() if root.is_dir() else []):
        if (year_dir / TEST_CODE).is_dir():
            shutil.rmtree(year_dir / TEST_CODE, ignore_errors=True)
    # the test programme comes back, every part filled, as the pages open
    from . import demo_dept
    demo_dept.ensure_test_demo(_dept(), _year())
    audit(_me()["username"], "test.cleared", TEST_CODE, counts)
    flash(f"All the test login's data is deleted ({counts['submissions']} record(s), {counts['files']} file(s)). "
          "The test programme is filled again — start again from there.", "success")
    return redirect(url_for("dept.dashboard"))


@bp.post("/api/programme/<programme_code>/replicate/<what>")
@department_required
def api_replicate(programme_code, what):
    """Curriculum: body {source, mode}. Syllabus: body {courses: [{course_code, source}] | "all", mode}."""
    from . import programme_fill as PF
    dept, sub, programme, bad = _replicate_guard(programme_code)
    if bad:
        return bad
    body = request.get_json(silent=True) or {}
    mode = "replace" if body.get("mode") == "replace" else "keep"
    if what == "curriculum":
        source = body.get("source")
        names = {s["code"]: s["name"] for s in PF.curriculum_sources(sub, dept, programme_code)}
        if source not in names:
            return jsonify({"ok": False, "error": "Choose a programme whose Curriculum is filled."}), 400
        got = PF.replicate_curriculum(dept, _year(), sub, source, programme_code, mode, programme,
                                      office=acting())
        key, came = "prog_curriculum", names[source]
    elif what == "syllabus":
        picks = body.get("courses")
        if picks != "all" and not isinstance(picks, list):
            return jsonify({"ok": False, "error": "Choose the courses to replicate."}), 400
        got = PF.replicate_syllabus(dept, _year(), sub, programme_code, picks, mode, programme,
                                    office=acting())
        key, came = "prog_syllabus", "other programmes"
    else:
        return jsonify({"ok": False, "error": "Unknown page."}), 404
    if got["result"] in ("copied", "merged"):
        audit(_me()["username"], "programme.replicate", f"{dept['dept_code']} {programme_code} {key} from {came}")
        _tell(dept, "saved", key, programme,
              changes=[{"section": _step_label(key), "field": "Replicated from another programme",
                        "before": "", "after": came}])
    return jsonify({"ok": got["result"] not in ("locked",), **got})


def _stored_status(sub, stage_key, programme_code=None):
    if programme_code:
        return (((sub.get("programmes") or {}).get(programme_code) or {}).get(stage_key) or {}).get("status")
    return ((sub.get("stages") or {}).get(stage_key) or {}).get("status")


def _stored_data(sub, stage_key, programme_code=None):
    if programme_code:
        return (((sub.get("programmes") or {}).get(programme_code) or {}).get(stage_key) or {}).get("data") or {}
    return ((sub.get("stages") or {}).get(stage_key) or {}).get("data") or {}


def _person():
    return (_me() or {}).get("person")


def _tell(dept, event, stage_key=None, programme=None, **kw):
    """An update for the Office; never in the way of the department's work.
    (None for the Office's own edits.)"""
    if acting():
        return
    p = _person()
    try:
        notify_record(dept, event, stage_key=stage_key, programme=programme,
                      actor=_me()["username"], person=(p or {}).get("name", ""), **kw)
    except Exception:
        current_app.logger.exception("Could not record an update")


def _reopen_info(sub, stage_def, state, status, programme):
    """The submitted page's "Edit again" button: where it posts and how many
    times are left; None where it does not show (not submitted, a container
    stage, or a sealed record)."""
    from .workflow import REOPEN_LIMIT, open_for_po, open_for_skills, reopens_left
    if status != "submitted" or stage_def.get("parts") or (sub or {}).get("status") == "sealed":
        return None
    if stage_def.get("parent") and not programme:
        return None
    kw = {"stage_key": stage_def["key"]}
    if programme and stage_def.get("parent"):
        kw["programme_code"] = programme["programme_code"]
    return {"url": url_for("dept.api_reopen", **kw), "left": reopens_left(state), "limit": REOPEN_LIMIT,
            # submitted without its skill mapping: opened to add it, not one of the three
            "skills": len(open_for_skills(stage_def["key"], state)),
            # Law: submitted before the PO mapping was asked
            "po": len(open_for_po(stage_def["key"], state, programme))}


def _skill_tags(stage_key, programme):
    """The Syllabus's skill mapping, in every batch: where Claude Haiku's
    check is (only when the Office has set its key)."""
    if not programme or not has_skill_mapping(stage_key):
        return None
    from . import skills
    return {"ai": url_for("dept.api_skills", stage_key=stage_key, programme_code=programme["programme_code"])
            if skills.available() else ""}


@bp.post("/api/<stage_key>/<programme_code>/skills")
@department_required
def api_skills(stage_key, programme_code):
    """A Syllabus, of any batch: a module's phrases, or the course outcomes,
    marked Employability / Entrepreneurship / Skill Development, judged
    against the course title. The same text extracted before is answered from
    that extract ("previous": true); Claude Haiku is asked for the rest, or
    for all of it with "again".
    Body: {"course_title", "text", "module_title", "cos": [CO text …], "levels": [Bloom …], "again"}
    → {"ok", "spans": [{"t", "k"} …], "cos": ["CO1" …], "btl": "BTL 3 (Applying)"},
    or {"course_title", "lines": [CO …]} → {"ok", "tags": [tag or "" …]}.
    Asked by "Extract skill mapping": 600 in 15 minutes."""
    from . import skills, throttle
    if not has_skill_mapping(stage_key):
        abort(404)
    dept, sub, programme, bad = _guard(stage_key, programme_code, light=True)
    if bad:
        return bad
    body = request.get_json(silent=True) or {}
    lines = body.get("lines")
    lines = [str(x or "")[:400] for x in lines[:40]] if isinstance(lines, list) else None
    text = str(body.get("text") or "")[:6000]
    if (lines is None and len(text.strip()) < 3) or (lines is not None and not any(x.strip() for x in lines)):
        return jsonify({"ok": False, "error": "Write the module or the course outcomes first."}), 400
    title, module_title, again = str(body.get("course_title") or ""), str(body.get("module_title") or ""), body.get("again")
    cos = body.get("cos") if isinstance(body.get("cos"), list) else []
    levels = body.get("levels") if isinstance(body.get("levels"), list) else []
    cos, levels = [str(c or "")[:400] for c in cos[:6]], [str(x or "")[:2] for x in levels[:6]]
    # the previous extract of the same text
    known = None
    if lines is not None:
        known = [None] * len(lines) if again else skills.recall_lines(title, lines)
        ask = [i for i, (x, k) in enumerate(zip(lines, known)) if not k and x.strip()]
        if not ask:
            return jsonify({"ok": True, "tags": [k or "" for k in known], "previous": True})
    elif not again:
        got, known = skills.recall_module(title, text, module_title, cos, levels)
        if got:
            return jsonify({"ok": True, **got, "previous": True})
    if not skills.available():
        return jsonify({"ok": False, "error": "The AI check is unavailable: the Office has not set it up yet."}), 503
    who, address = dept["dept_code"], request.remote_addr or ""
    if throttle.blocked("skills", who, address, limit=SKILL_CHECKS):
        return jsonify({"ok": False, "error": "Too many AI checks just now — try again in a few minutes."}), 429
    throttle.failed("skills", who, address)          # counts each check
    # the test login's and the demo's samples are not kept for others
    keep = dept.get("dept_code") != "TEST" and not dept.get("demo")
    if lines is not None:
        tags = skills.tag_lines(title, [lines[i] for i in ask])
        if tags is None:
            return jsonify({"ok": False, "error": "The AI check is unavailable just now. Click a colour to set it."}), 503
        for i, k in zip(ask, tags):
            known[i] = k
        if keep and any(tags):
            skills.remember_lines(title, [lines[i] for i in ask], tags)
        return jsonify({"ok": True, "tags": [k or "" for k in known]})
    got = skills.map_module(title, text, module_title, cos, levels)
    if got is None:
        return jsonify({"ok": False, "error": "The AI check is unavailable just now. Click a phrase to set its colour."}), 503
    if known and len(known) == len(got["spans"]):
        got["spans"] = [{**x, "k": k} for x, k in zip(got["spans"], known)]       # its skills stay; only the COs were asked
    if keep:
        skills.remember_module(title, text, module_title, cos, levels, got)
    return jsonify({"ok": True, **got})


SKILL_CHECKS = 600          # skill checks a department may make in 15 minutes (a course is 1 + one a module)


@bp.post("/api/<stage_key>/sample")
@bp.post("/api/<stage_key>/<programme_code>/sample")
@department_required
def api_sample(stage_key, programme_code=None):
    """The demo department only: the sample answers for this stage."""
    from . import demo_dept
    dept, sub, programme, bad = _guard(stage_key, programme_code)
    if bad:
        return bad
    if not dept.get("demo"):
        abort(404)
    demo_dept.upload_samples(_year())          # anything removed comes back
    files = demo_dept._files_for(get_db(), _year())
    data = demo_dept.sample(stage_key, programme, files, _year())
    return jsonify({"ok": True, "data": _pin_frozen(stage_key, data, dept, sub, programme)})


@bp.post("/comments/<cid>/done")
@department_required
def comment_done(cid):
    """The department marks a comment from the Office as done, with a reply."""
    from bson import ObjectId
    dept = _dept()
    try:
        c = get_db().comments.find_one({"_id": ObjectId(cid), "dept_code": dept["dept_code"]})
    except Exception:
        c = None
    if not c:
        abort(404)
    reply = (request.form.get("reply") or "").strip()[:1000]
    get_db().comments.update_one({"_id": c["_id"]}, {"$set": {"status": "done", "reply": reply, "done_at": now()}})
    _tell(dept, "saved", c["stage"], None, changes=[{"section": "Comment from the Office", "field": c["text"][:60],
                                                     "before": "open", "after": "done" + (f": {reply[:60]}" if reply else "")}])
    flash("Thank you — the Office of Academic Affairs sees it is done.", "success")
    return redirect(request.referrer or url_for("dept.dashboard"))


@bp.post("/drive/fill")
@department_required
def drive_fill():
    """A department with a Drive data pack: fill every stage from it, and
    whatever the Drive folder did not cover with entries that suit."""
    from .autofill import fill_from_drive, pack_for
    if not current_app.config.get("TESTING"):
        abort(404)                    # the live portal does not load Drive samples
    dept = _dept()
    if not pack_for(get_db(), dept):
        abort(404)
    done = fill_from_drive(dept, _year(), (_person() or {}).get("name") or dept["dept_code"])
    sub = get_or_create_submission(dept["dept_code"], _year())
    for key, part in (sub.get("stages") or {}).items():
        if part.get("data"):
            people.keep(dept["dept_code"], _year(), key, None, part["data"], _person())
    # the Office sees it as an update, one per stage (the programmes under Curriculum)
    name = (_person() or {}).get("name", "")
    for key in STAGE_KEYS:
        parts = [d for d in done if d.startswith(STAGE_BY_KEY[key]["title"])] if key != "curriculum" \
            else [d for d in done if " · " in d]
        if parts:
            notify_record(dept, "saved", stage_key=key, person=name, actor=_me()["username"],
                          changes=[{"section": "Drive folder", "field": "Imported",
                                    "before": "", "after": f"{len(parts)} part{'s' if len(parts) != 1 else ''} filled from the Drive folder"}])
    flash(f"Data imported from your Drive folder into {len(done)} stages and programme parts. "
          "Anything the folder did not have is marked “to be confirmed” — add it manually during "
          "the relevant stage.", "success")
    return redirect(url_for("dept.dashboard"))


@bp.post("/demo/fill-all")
@department_required
def demo_fill_all():
    """The demo department only: every stage filled with sample answers."""
    from . import demo_dept
    if not current_app.config.get("TESTING"):
        abort(404)
    dept = _dept()
    if not dept.get("demo"):
        abort(404)
    n = demo_dept.fill_all(_year())
    sub = get_or_create_submission(dept["dept_code"], _year())
    for key, part in (sub.get("stages") or {}).items():
        if part.get("data"):
            people.keep(dept["dept_code"], _year(), key, None, part["data"], _person())
    for code, parts in (sub.get("programmes") or {}).items():
        for key, part in (parts or {}).items():
            if isinstance(part, dict) and part.get("data"):
                people.keep(dept["dept_code"], _year(), key, code, part["data"], _person())
    flash(f"Filled {n} stage{'s' if n != 1 else ''} and programme parts with sample data. "
          "Open each in turn, press Submit, review and confirm.", "success")
    return redirect(url_for("dept.dashboard"))


def _template_issues(dept, stage_key, data):
    """A signed composition form with categories left blank: one reminder
    per form, naming what is blank. Not every category applies to every
    department, and a scanned copy cannot be read row by row — so it is a
    warning, never a block."""
    from .template_check import TEMPLATES, problems
    stage = STAGE_BY_KEY.get(stage_key) or {}
    out = []
    for sec in stage.get("sections", []):
        for f in sec.get("fields", []):
            if f.get("name") not in TEMPLATES:
                continue
            v = ((data or {}).get(sec["key"]) or {}).get(f["name"])
            # one file or several: each is checked against the template
            for one in (v if isinstance(v, list) else [v]):
                if not isinstance(one, dict) or not one.get("stored"):
                    continue
                rec = get_db().files.find_one({"dept_code": dept["dept_code"], "stored_name": one["stored"]})
                tpl = ((rec or {}).get("keyword_match") or {}).get("template")
                for msg in problems(tpl):
                    out.append({"level": "warning", "section": sec["key"], "field": f["name"],
                                "message": f"{f.get('label', f['name'])}: {msg} — check it; a category "
                                           "that does not apply can stay empty."})
    return out


@bp.post("/api/<stage_key>/validate")
@bp.post("/api/<stage_key>/<programme_code>/validate")
@department_required
def api_validate(stage_key, programme_code=None):
    dept, sub, programme, bad = _guard(stage_key, programme_code)
    if bad:
        return bad
    data = request.get_json(silent=True) or {}
    issues, summary = validate_only(sub, stage_key, data, programme)
    extra = _template_issues(dept, stage_key, data)
    if extra:
        issues = extra + issues
        summary = {**summary, "warnings": summary.get("warnings", 0) + len(extra)}
    return jsonify({"ok": True, "issues": issues, "summary": summary})


@bp.post("/api/<stage_key>/submit")
@bp.post("/api/<stage_key>/<programme_code>/submit")
@department_required
def api_submit(stage_key, programme_code=None):
    dept, sub, programme, bad = _guard(stage_key, programme_code)
    if bad:
        return bad
    data = request.get_json(silent=True) or {}
    res = _submit_one(dept, sub, stage_key, programme, data)
    if not res["ok"]:
        return jsonify(res)
    if programme:
        nxt = _next_part(dept, stage_key, programme_code)
        flash(f"{programme['programme_name']}: “{STAGE_BY_KEY[stage_key]['title']}” is submitted."
              + (f" Next: {nxt['title']}." if nxt else ""), "success")
        return jsonify({**res, "next": nxt,
                        "redirect": nxt["url"] if nxt else
                        url_for("dept.stage", stage_key=STAGE_BY_KEY[stage_key]["parent"])})
    stage_title = STAGE_BY_KEY[stage_key]["title"]
    if stage_key == "dept_info" and request.args.get("back") == "curriculum":
        flash(f"“{stage_title}” is submitted. The programme list is updated — "
              "your new programme is in Curriculum.", "success")
        return jsonify({**res, "next": None, "redirect": url_for("dept.stage", stage_key="curriculum")})
    nxt = next_action(get_or_create_submission(dept["dept_code"], _year()))
    if nxt:
        flash(f"“{stage_title}” is submitted. Next: “{nxt['title']}”.", "success")
        target = url_for("dept.stage", stage_key=nxt["key"])
    else:
        flash(f"“{stage_title}” is submitted. Your Board of Studies record is complete.", "success")
        target = url_for("dept.dashboard")
    return jsonify({**res, "next": {"key": nxt["key"], "title": nxt["title"]} if nxt else None,
                    "redirect": target})


@bp.post("/api/<stage_key>/reopen")
@bp.post("/api/<stage_key>/<programme_code>/reopen")
@department_required
def api_reopen(stage_key, programme_code=None):
    """Edit again: the department opens its own submitted stage (or one
    programme's part) for editing — up to three times each."""
    from .workflow import REOPEN_LIMIT, reopen_by_department
    dept = _dept()
    if programme_code:
        sub = get_or_create_submission(dept["dept_code"], _year())
        if not any(p.get("programme_code") == programme_code for p in programmes_of(sub, dept)):
            return jsonify({"ok": False, "error": "Unknown programme."}), 404
    left, why = reopen_by_department(dept["dept_code"], _year(), stage_key, programme_code, _me()["username"])
    if why:
        return jsonify({"ok": False, "error": why}), 409
    title = STAGE_BY_KEY[stage_key]["title"]
    audit(_me()["username"], "stage.reopened",
          f"{dept['dept_code']}/{programme_code + '/' if programme_code else ''}{stage_key}",
          {"why": f"by the department ({REOPEN_LIMIT - left} of {REOPEN_LIMIT})"})
    flash(f"“{title}” is open for editing again. Submit it again when you are done"
          + (f" — you can open it again {left} more time{'s' if left != 1 else ''}." if left else
             " — this was the last time you can open it yourself."), "info")
    return jsonify({"ok": True, "left": left})


def _submit_one(dept, sub, stage_key, programme, data):
    """Submit one stage or programme part: the form checks first, then
    submitted, told to the Office, logged. (A signed form's blanks are only
    a reminder in the checks: they do not hold the submission up.)"""
    programme_code = (programme or {}).get("programme_code")
    data = _pin_frozen(stage_key, data or {}, dept, sub, programme)
    before = _stored_data(sub, stage_key, programme_code)
    issues, summary, status = submit_stage(dept["dept_code"], _year(), stage_key, data,
                                           programme, _me()["username"])
    if status != "submitted":
        return {"ok": False, "status": status, "issues": issues, "summary": summary}
    from .workflow import _flow_for
    filed = apply_defaults(stage_key, data, programme, _flow_for(sub, stage_key, programme))
    _tell(dept, "submitted", stage_key, programme, changes=describe_changes(stage_key, before, filed))
    people.keep(dept["dept_code"], _year(), stage_key, programme_code, filed, _person(), kind="submit")
    audit(_me()["username"], "stage.submitted",
          f"{dept['dept_code']}/{programme_code + '/' if programme_code else ''}{stage_key}")
    return {"ok": True, "status": status, "issues": issues, "summary": summary}


def _level_counts(rows):
    """UG and PG: how many programmes, how many complete."""
    out = []
    for lv in ("UG", "PG"):
        mine = [r for r in rows if (r["level"] or "").upper().startswith(lv)]
        if mine:
            out.append({"level": lv, "total": len(mine), "done": sum(1 for r in mine if r["done"])})
    return out


def _suggest_phrases(sub, dept):
    """Whole titles to offer while typing: every programme in the university's
    catalogue, and the course titles this department has already used."""
    from . import catalogue
    from .workflow import programme_stage_state
    out = [r.get("programme_name") for r in catalogue.load()]
    for p in programmes_of(sub, dept):
        code = p["programme_code"]
        out.append(p.get("programme_name"))
        cur = programme_stage_state(sub, code, "prog_curriculum").get("data") or {}
        out += [(r or {}).get("course_title") for r in cur.get("semester_structure") or [] if isinstance(r, dict)]
        syl = programme_stage_state(sub, code, "prog_syllabus").get("data") or {}
        out += [(r or {}).get("course_title") for r in syl.get("courses") or [] if isinstance(r, dict)]
    seen, phrases = set(), []
    for t in out:
        t = " ".join(str(t or "").split())
        # a cell may hold several titles: "Python / Python Lab"
        for one in [x.strip() for x in t.split(" / ")] if " / " in t else [t]:
            if 3 < len(one) < 200 and one.lower() not in seen:
                seen.add(one.lower())
                phrases.append(one)
    return phrases[:3000]


def _note_place(dept, stage_key, programme_code=None):
    """Where the department was last working, so its home can take it back
    there."""
    get_db().departments.update_one({"dept_code": dept["dept_code"]}, {"$set": {"last_place": {
        "year": _year(), "stage": stage_key, "programme_code": programme_code or "",
        "at": now(), "name": (_person() or {}).get("name", "")}}})


def _resume(sub, dept):
    """The place to continue from: where the department last was, or, if
    that is submitted, the next thing after it; with nowhere recorded, the
    next stage that needs work."""
    place = dept.get("last_place") or {}
    if place.get("year") == _year() and place.get("stage") in STAGE_BY_KEY:
        key, code = place["stage"], place.get("programme_code") or ""
        d = STAGE_BY_KEY[key]
        if code and d.get("parent"):
            label = f"{STAGE_BY_KEY[d['parent']]['title']} · {code} · {_step_label(key)}"
            if part_status(sub, code, key) == "submitted":
                nxt = _next_part(dept, key, code)
                if nxt:
                    return {"url": nxt["url"], "title": nxt["title"], "where": "next after " + label, "stage": d["parent"],
                            "at": place.get("at"), "name": place.get("name")}
            else:
                return {"url": url_for("dept.stage", stage_key=key, programme_code=code),
                        "title": label, "where": "where you left off", "stage": d["parent"],
                        "at": place.get("at"), "name": place.get("name")}
        elif not code and compute_status(sub, key) != "submitted":
            return {"url": url_for("dept.stage", stage_key=key), "title": d["title"], "stage": key,
                    "where": "where you left off", "at": place.get("at"), "name": place.get("name")}
    nxt = next_action(sub)
    if nxt:
        return {"url": url_for("dept.stage", stage_key=nxt["key"]), "title": nxt["title"], "stage": nxt["key"],
                "where": "next to do", "at": None, "name": ""}
    return None


def _programmes_done(sub, dept):
    """(finished, total) programmes. The whole record can be reviewed and
    submitted once one programme is finished; the others go on their own."""
    from .workflow import finished_programmes
    progs = programmes_of(sub, dept)
    return len(finished_programmes(sub, dept)), len(progs)


def _step_label(key, cfg=None):
    """A programme step as the buttons name it."""
    d = STAGE_BY_KEY[key]
    if key == "prog_curriculum":
        return "Curriculum"
    if key == "prog_syllabus":
        return "Syllabus"
    if d.get("existing_batch"):
        return f"Earlier batch {d.get('batch', '')}".strip()
    if key == "prog_revision":
        return "Course Revision"
    return d["title"]


def _programme_steps(sub, code):
    """One programme's steps, in order: Curriculum, Current Batch, each
    earlier batch, Course Revision — with where each stands."""
    stage_def = next(s for s in STAGE_BY_KEY.values() if s.get("parts"))
    cfg = app_settings_doc()
    prog = _programme_of(sub, code)
    return [{"key": k, "label": _step_label(k, cfg), "status": part_status(sub, code, k),
             "optional": bool(STAGE_BY_KEY[k].get("optional")),
             # the earlier batches are listed apart, by their years
             "earlier": bool(STAGE_BY_KEY[k].get("existing_batch")),
             "short": STAGE_BY_KEY[k].get("batch", "") if STAGE_BY_KEY[k].get("existing_batch") else "",
             "sems": _part_item(sub, code, k, cfg, prog)["sems"],
             # the current batch's year, for the heading over its steps
             "batch": "" if STAGE_BY_KEY[k].get("existing_batch") else batches(cfg)["current"],
             "url": url_for("dept.stage", stage_key=k, programme_code=code)}
            for k in parts_for(stage_def, cfg, prog)]


def _next_programme(sub, dept, code):
    """The programme after this one that still has something to submit."""
    progs = [p["programme_code"] for p in programmes_of(sub, dept)]
    here = progs.index(code) if code in progs else -1
    for c in progs[here + 1:] + progs[:max(here, 0)]:
        for st in _programme_steps(sub, c):
            if st["status"] != "submitted" and not st["optional"]:
                return st
    return None


def _next_part(dept, stage_key, programme_code):
    """After a programme part: the next step of the same programme not yet
    submitted (Curriculum → Current Batch → an earlier batch it has begun →
    Revision), then the programmes after it, then any left before it."""
    sub = get_or_create_submission(dept["dept_code"], _year())
    steps = _programme_steps(sub, programme_code)
    keys = [st["key"] for st in steps]
    here = keys.index(stage_key) if stage_key in keys else -1
    for st in steps[here + 1:]:
        if st["status"] != "submitted":
            return {"key": st["key"], "title": st["label"], "url": st["url"]}
    nxt = _next_programme(sub, dept, programme_code)
    if nxt:
        return {"key": nxt["key"], "title": nxt["label"], "url": nxt["url"]}
    return None


def _record_items(sub, dept):
    """Every stage and programme part, in the order they are filled, with
    what is in it — for the review of the whole record."""
    from .workflow import programme_stage_state
    items = []
    for k in STAGE_KEYS:
        sd = STAGE_BY_KEY[k]
        if sd.get("parts"):
            for p in programmes_of(sub, dept):
                code = p["programme_code"]
                for part in parts_for(sd, programme=p):
                    pd = STAGE_BY_KEY[part]
                    st = programme_stage_state(sub, code, part)
                    optional = bool(pd.get("optional"))
                    if optional and not st.get("data"):
                        continue
                    title = pd["title"]
                    items.append({"key": part, "programme": code,
                                  "title": f"{p.get('programme_name') or code} · {title}",
                                  "group": sd.get("group", ""), "optional": optional,
                                  "status": st.get("status") or "open",
                                  "url": url_for("dept.stage", stage_key=part, programme_code=code),
                                  "stage": {"title": pd["title"], "sections": pd.get("sections", [])},
                                  "data": st.get("data") or {}})
            continue
        st = (sub.get("stages") or {}).get(k) or {}
        items.append({"key": k, "programme": "", "title": sd["title"], "group": sd.get("group", ""),
                      "optional": False, "status": compute_status(sub, k),
                      "url": url_for("dept.stage", stage_key=k),
                      "stage": {"title": sd["title"], "sections": sd.get("sections", [])},
                      "data": st.get("data") or {}})
    return items


@bp.route("/api/record")
@department_required
def api_record():
    """The whole record, for “Review & submit all”."""
    dept = _dept()
    sub = get_or_create_submission(dept["dept_code"], _year())
    items = _record_items(sub, dept)
    only = request.args.get("programme")
    name = dept.get("dept_name", "")
    if only:
        # one programme's own review: its parts, earlier batches it has begun included
        items = [{**i, "title": _step_label(i["key"])} for i in items if i["programme"] == only]
        name = next((p.get("programme_name") for p in programmes_of(sub, dept)
                     if p["programme_code"] == only), only)
        return jsonify({"ok": True, "dept_name": name, "items": items})
    from .workflow import finished_programmes
    ready = set(finished_programmes(sub, dept))
    empty = {i["programme"] for i in items if i["programme"] and not i["optional"] and not i["data"]}
    for i in items:
        # a programme not finished, with parts still empty, goes on its own later
        i["later"] = bool(i["programme"]) and i["programme"] not in ready and i["programme"] in empty
    return jsonify({"ok": True, "dept_name": name, "items": items, "signoff": _signoff(sub, dept)})


def _signoff(sub, dept):
    """The HoD / Dean sign-off, for the Review & submit panel."""
    from .workflow import APPROVERS, approvals
    a = approvals(sub)
    out = []
    for k, label in APPROVERS:
        v = a.get(k)
        out.append({"role": k, "label": label,
                    "name": (v or {}).get("name") or (dept.get("hod_name") if k == "hod" else "") or "",
                    "approved": bool(v),
                    "at": to_ist(v["at"]).strftime("%d %b %Y, %I:%M %p") if v and v.get("at") else ""})
    return {"approvers": out, "sealed": sub.get("status") == "sealed", "acting": bool(acting()),
            "approve_url": url_for("dept.api_approve"), "withdraw_url": url_for("dept.api_withdraw")}


@bp.post("/api/approve")
@department_required
def api_approve():
    """The HoD, then the Dean, approves the record before the final submit."""
    from .workflow import approve
    if acting():
        return jsonify(ok=False, error="The Office cannot approve for the department."), 400
    body = request.get_json(silent=True) or {}
    role = body.get("role")
    name = " ".join(str(body.get("name") or "").split())[:80]
    if len(name) < 3:
        return jsonify(ok=False, error="Type the name of the person approving."), 400
    dept = _dept()
    sub = get_or_create_submission(dept["dept_code"], _year())
    if sub.get("status") == "sealed":
        return jsonify(ok=False, error="The record is already final."), 400
    try:
        approve(dept["dept_code"], _year(), role, name, (_me().get("person") or {}))
    except ValueError as e:
        return jsonify(ok=False, error=str(e) if "first" in str(e) else "Unknown approval."), 400
    audit(_me()["username"], f"signoff.{role}", f"{dept['dept_code']} {name}")
    sub = get_or_create_submission(dept["dept_code"], _year())
    return jsonify(ok=True, signoff=_signoff(sub, dept))


@bp.post("/api/approve/withdraw")
@department_required
def api_withdraw():
    from .workflow import withdraw_approval
    if acting():
        return jsonify(ok=False, error="The Office cannot change the department's approvals."), 400
    body = request.get_json(silent=True) or {}
    role = body.get("role")
    dept = _dept()
    sub = get_or_create_submission(dept["dept_code"], _year())
    if sub.get("status") == "sealed":
        return jsonify(ok=False, error="The record is already final."), 400
    if role not in ("hod", "dean"):
        return jsonify(ok=False, error="Unknown approval."), 400
    withdraw_approval(dept["dept_code"], _year(), role)
    audit(_me()["username"], f"signoff.{role}.withdrawn", dept["dept_code"])
    sub = get_or_create_submission(dept["dept_code"], _year())
    return jsonify(ok=True, signoff=_signoff(sub, dept))


@bp.post("/api/programme-check")
@department_required
def api_programme_check():
    """One programme's steps not yet submitted, each with what is still to
    fill — for the last step's Submit, before its review opens."""
    dept = _dept()
    sub = get_or_create_submission(dept["dept_code"], _year())
    code = request.args.get("programme") or ""
    programme = next((p for p in programmes_of(sub, dept) if p.get("programme_code") == code), None)
    if not programme:
        return jsonify({"ok": False, "error": "Unknown programme."}), 404
    parts = []
    for item in _record_items(sub, dept):
        if item["programme"] != code or item["status"] == "submitted":
            continue
        issues, _ = validate_only(sub, item["key"], item["data"], programme)
        errs = [i["message"] for i in issues if i.get("level") == "error"]
        if not item["data"]:
            errs = errs or ["Nothing has been filled in here yet."]
        if errs:
            parts.append({"title": _step_label(item["key"]), "url": item["url"], "missing": errs[:8],
                          "more": max(0, len(errs) - 8)})
    return jsonify({"ok": True, "parts": parts})


@bp.post("/api/submit-all")
@department_required
def api_submit_all():
    """Submit every stage and programme part not yet submitted, in order,
    as saved. Stops at the first that cannot go, and says which and why."""
    dept = _dept()
    done = []
    only = request.args.get("programme")
    sub = get_or_create_submission(dept["dept_code"], _year())
    if not only and not acting():
        from .workflow import approved
        if not approved(sub):
            return jsonify({"ok": False, "done": [],
                            "failed": {"title": "Approval", "url": "",
                                       "issues": [{"level": "error", "message":
                                                   "The Head of the Department and the Dean approve the record "
                                                   "before it is submitted."}]}})
    skipped, first_fail = {}, None
    for item in _record_items(sub, dept):
        if only and item["programme"] != only:
            continue
        if item["programme"] in skipped:
            continue
        if item["status"] == "submitted":
            continue
        sub = get_or_create_submission(dept["dept_code"], _year())
        programme = None
        if item["programme"]:
            programme = next((p for p in programmes_of(sub, dept)
                              if p.get("programme_code") == item["programme"]), None)
        fail = None
        if not item["data"]:
            fail = [{"level": "error", "message": "Nothing has been filled in here yet."}]
        elif compute_status(sub, item["key"] if not item["programme"] else STAGE_BY_KEY[item["key"]]["parent"]) == "locked":
            fail = [{"level": "error", "message": "This stage is still locked."}]
        else:
            res = _submit_one(dept, sub, item["key"], programme, item["data"])
            if not res["ok"]:
                fail = [i for i in res.get("issues", []) if i.get("level") == "error"][:8]
        if fail is not None:
            failed = {"title": item["title"], "url": item["url"], "issues": fail}
            if only or not item["programme"]:
                return jsonify({"ok": False, "done": done, "failed": failed})
            # the whole record: a programme not ready stays out of it, to be
            # submitted on its own later
            skipped[item["programme"]] = (programme or {}).get("programme_name") or item["programme"]
            first_fail = first_fail or failed
            continue
        done.append(item["title"])
    if not only and skipped:
        from .workflow import finished_programmes
        sub = get_or_create_submission(dept["dept_code"], _year())
        if not finished_programmes(sub, dept):
            # not one programme is ready: say what holds the first one back
            return jsonify({"ok": False, "done": done, "failed": first_fail})
    if only:
        sub = get_or_create_submission(dept["dept_code"], _year())
        nxt = _next_programme(sub, dept, only)
        if done:
            flash(f"This programme is submitted — {len(done)} part{'s' if len(done) != 1 else ''}."
                  + (" On to the next programme." if nxt else ""), "success")
        return jsonify({"ok": True, "done": done,
                        "redirect": nxt["url"] if nxt else url_for("dept.stage", stage_key="curriculum")})
    if done:
        flash(f"Submitted {len(done)} stage{'s' if len(done) != 1 else ''} and parts. "
              "Your Board of Studies record is with the Office of Academic Affairs."
              + (f" Not included yet: {', '.join(skipped.values())} — submit each on its own when ready."
                 if skipped else ""), "success")
    return jsonify({"ok": True, "done": done, "later": list(skipped.values()),
                    "redirect": url_for("dept.dashboard")})


@bp.post("/api/upload")
@department_required
def api_upload():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify({"ok": False, "error": "No file was received."}), 400

    ext = Path(f.filename).suffix.lower()
    if ext not in current_app.config["ALLOWED_UPLOAD_EXT"]:
        allowed = ", ".join(sorted(current_app.config["ALLOWED_UPLOAD_EXT"]))
        return jsonify({"ok": False,
                        "error": f"“{ext or 'that file type'}” is not accepted. "
                                 f"Allowed: {allowed}"}), 400

    dept = _dept()
    stage_key = request.form.get("stage") or "misc"
    field = request.form.get("field") or "file"

    folder = current_app.config["UPLOAD_ROOT"] / _year() / dept["dept_code"] / stage_key
    folder.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex[:12]}-{secure_filename(f.filename)}"
    f.save(folder / stored)
    size = (folder / stored).stat().st_size

    # does it carry the words a document for this box always has?
    from .keyword_match import check as keyword_check
    from .summarise import field_label
    match = keyword_check(folder / stored, field, field_label(stage_key, field))

    rec = {"dept_code": dept["dept_code"], "academic_year": _year(), "stage": stage_key,
           "field": field, "original_name": f.filename, "stored_name": stored,
           "size": size, "uploaded_by": _me()["username"], "uploaded_at": now(),
           "keyword_match": match}
    from .drive_store import push_later
    push_later(get_db().files.insert_one(rec).inserted_id)
    words = {"match": "keywords match", "weak": "few keywords match",
             "miss": "no expected keywords found", "unread": "no text to check"}[match["status"]]
    _tell(dept, "keyword_miss" if match["status"] == "miss" else "uploaded", stage_key,
          text=f"“{f.filename}” for {match['label']} — {words}"
               + (f" ({', '.join(match.get('seen') or match['found'])})" if match["found"] else ""))

    url = url_for("dept.download", stage_key=stage_key, stored=stored)
    return jsonify({
        "ok": True, "name": f.filename, "stored": stored, "size": size, "url": url,
        # drawn on the first request for it, then kept; the page falls back to
        # a card if it never arrives
        "thumb": url + "?thumb=1" if ext == ".pdf" else None,
        "match": match,
    })


# The browser renders a PDF or an image itself, but only if it is handed one
# inline; as an attachment it downloads instead. Anything else stays an
# attachment, because a browser asked to display a .docx offers to download
# it anyway — with a worse filename.
INLINE_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif"}
THUMB_MAX = (420, 560)


def _thumbnail(source: Path) -> Path | None:
    """Draw the first page of a PDF, once, and keep it beside the file.

    Returns the image's path, or None if it cannot be drawn — an encrypted
    PDF, a damaged one, or a deployment without the renderer installed. The
    caller falls back to the drawn card, so a failure here costs a picture
    and nothing else.
    """
    thumb = source.with_suffix(source.suffix + ".thumb.png")
    if thumb.exists():
        return thumb
    try:
        import pypdfium2 as pdfium
    except ImportError:          # renderer not installed on this deployment
        current_app.logger.info("No PDF renderer; previews fall back to a card.")
        return None
    from .pdflock import PDF_LOCK
    try:
        with PDF_LOCK:
            if thumb.exists():           # drawn by another request meanwhile
                return thumb
            doc = pdfium.PdfDocument(source)
            try:
                image = doc[0].render(scale=1.4).to_pil()
            finally:
                doc.close()
            image.thumbnail(THUMB_MAX)
            image.save(thumb, "PNG", optimize=True)
        return thumb
    except Exception:
        current_app.logger.warning("Could not draw a preview of %s", source.name)
        return None


@bp.route("/file/<stage_key>/<stored>")
@department_required
def download(stage_key, stored):
    dept = _dept()
    rec = get_db().files.find_one({"dept_code": dept["dept_code"], "stored_name": stored})
    if not rec:
        abort(404)
    from .drive_store import ensure_local
    path = ensure_local(rec)
    if not path.exists():
        abort(404)
    suffix = Path(rec["original_name"]).suffix.lower()

    if request.args.get("thumb") == "1":
        if suffix != ".pdf":
            abort(404)
        drawn = _thumbnail(path)
        if not drawn:
            abort(404)
        return send_file(drawn, mimetype="image/png", max_age=86400)

    inline = request.args.get("inline") == "1" and suffix in INLINE_EXT
    return send_file(path, as_attachment=not inline,
                     download_name=rec["original_name"])


@bp.post("/file/<stage_key>/<stored>/summary")
@department_required
def file_summary(stage_key, stored):
    """A short AI summary of an uploaded PDF, made once and kept."""
    from .summarise import SummaryError, summarise
    dept = _dept()
    rec = get_db().files.find_one({"dept_code": dept["dept_code"], "stored_name": stored})
    if not rec:
        return jsonify({"ok": False, "error": "That file was not found."}), 404
    from .drive_store import ensure_local
    path = ensure_local(rec)
    try:
        out = summarise(rec, path, refresh=request.args.get("refresh") == "1")
    except SummaryError as e:
        return jsonify({"ok": False, "error": str(e)})
    return jsonify({"ok": True, **out})


# ---------------------------------------------------------------------------
# department's own exports
# ---------------------------------------------------------------------------

DOCS = (("c", "Curriculum"), ("s", "Syllabus"), ("v", "Course Revision"))
# which part a current-batch document is submitted with
CURRENT_PART = {"c": "prog_curriculum", "s": "prog_syllabus", "v": "prog_revision"}


def _submission_docs(sub, code):
    """A programme's documents, batch by batch — the current batch's
    Curriculum, Syllabus and Course Revision, then each earlier batch's —
    each marked with whether it is submitted."""
    b = batches()
    url = lambda batch, doc: url_for("dept.programme_report", programme_code=code, batch=batch, doc=doc)
    groups = [{"label": f"Current batch · {b['current']}", "batch": "current",
               "docs": [{"doc": d, "title": t, "batch": "current", "url": url("current", d),
                         "submitted": part_status(sub, code, CURRENT_PART[d]) == "submitted"} for d, t in DOCS]}]
    for e in programme_batches(_programme_of(sub, code)):
        done = part_status(sub, code, e["key"]) == "submitted"
        sems = semester_short(e["semesters"])
        groups.append({"label": f"Earlier batch · {e['label']}" + (f" · {sems}" if sems else ""), "batch": e["key"],
                       "docs": [{"doc": d, "title": t, "batch": e["key"], "url": url(e["key"], d),
                                 "submitted": done} for d, t in DOCS]})
    return groups


def _submission_view(dept, code, pick):
    """The picked document as its Word template lays it out (None if it cannot be made)."""
    from .docgen import batch_curriculum_docx, curriculum_docx, revision_docx, syllabus_docx, to_view
    db, year, part = get_db(), _year(), pick["batch"]
    if part == "current":
        make = {"c": curriculum_docx, "s": syllabus_docx, "v": revision_docx}[pick["doc"]]
        kw = {}
    else:
        make = {"c": batch_curriculum_docx, "s": syllabus_docx, "v": revision_docx}[pick["doc"]]
        kw = {"part": part}
    try:
        buf = make(db, dept["dept_code"], year, code, **kw)
        return to_view(buf) if buf is not None else None
    except Exception:
        current_app.logger.exception("could not show %s %s %s", code, part, pick["doc"])
        return None


@bp.route("/reports")
@department_required
def reports():
    """Every programme's submission, to see — not to download."""
    dept = _dept()
    sub = get_or_create_submission(dept["dept_code"], _year())
    rows = []
    for p in programmes_of(sub, dept):
        docs = [d for g in _submission_docs(sub, p["programme_code"]) for d in g["docs"]]
        rows.append({"code": p["programme_code"], "name": p["programme_name"],
                     "submitted": sum(d["submitted"] for d in docs), "total": len(docs),
                     "url": url_for("dept.programme_report", programme_code=p["programme_code"])})
    return render_template("dept/reports.html", dept=dept, rows=rows, year=_year())


@bp.route("/programme/<programme_code>/report")
@department_required
def programme_report(programme_code):
    """Your submission: one programme's submitted documents, each as the
    Office's Word template lays it out — to read; a copy comes from the
    Office of Academic Affairs."""
    dept = _dept()
    sub = get_or_create_submission(dept["dept_code"], _year())
    programme = next((p for p in programmes_of(sub, dept) if p["programme_code"] == programme_code), None) \
        or abort(404)
    groups = _submission_docs(sub, programme_code)
    docs = [d for g in groups for d in g["docs"] if d["submitted"]]
    want = (request.args.get("batch") or "current", request.args.get("doc") or "")
    pick = next((d for d in docs if (d["batch"], d["doc"]) == want), None) or (docs[0] if docs else None)
    view = _submission_view(dept, programme_code, pick) if pick else None
    return render_template("dept/submission.html", dept=dept, programme=programme, groups=groups,
                           pick=pick, view=view, year=_year())


def _own_programme(programme_code):
    """This department's programme by its code, or 404."""
    dept = _dept()
    sub = get_or_create_submission(dept["dept_code"], _year())
    programme = next((p for p in programmes_of(sub, dept) if p["programme_code"] == programme_code), None) \
        or abort(404)
    return dept, programme


@bp.route("/programme/<programme_code>/<kind>.docx")
@department_required
def programme_doc_file(programme_code, kind):
    """The programme's Curriculum ("c") or Syllabus ("s") in the Office's Word
    template, as saved now — a draft too (the Replicate result's Download)."""
    from .share import DOCX, generated_docx
    if kind not in ("c", "s"):
        abort(404)
    dept, _programme = _own_programme(programme_code)
    out = generated_docx(kind, dept["dept_code"], programme_code, _year()) or abort(404)
    return send_file(out[0], as_attachment=True, download_name=out[1], mimetype=DOCX)


@bp.route("/programme/<programme_code>/<kind>/view")
@department_required
def programme_doc_view(programme_code, kind):
    """The same document on a page, as the Word file lays it out, with its
    Download button (the Replicate result's Preview)."""
    from .docgen import to_view
    from .share import GENERATED, generated_docx
    if kind not in ("c", "s"):
        abort(404)
    dept, _programme = _own_programme(programme_code)
    out = generated_docx(kind, dept["dept_code"], programme_code, _year()) or abort(404)
    return render_template("share/generated.html", view=to_view(out[0]), dept=dept, year=_year(),
                           title=GENERATED[kind], programme_code=programme_code, file_name=out[1],
                           download_url=url_for("dept.programme_doc_file", programme_code=programme_code, kind=kind),
                           hide_chrome=True)
