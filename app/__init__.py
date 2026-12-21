"""Application factory for the JAIN Office of Academic Affairs Data Portal."""

from __future__ import annotations

import logging
from pathlib import Path

from flask import Flask, abort, g, render_template, request, session

from config import Config

from . import db as database


def create_app(config_object=Config):
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.config.from_object(config_object)
    # nginx passes the scheme and host on; links written into downloads
    # (Excel, Word) must be the site's https address, not 127.0.0.1. It also
    # passes the visitor's address (behind Cloudflare, the real one: see
    # deploy/cloudflare-realip.sh), so the audit log's sign-ins show who
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    logging.basicConfig(
        level=logging.DEBUG if app.config["DEBUG"] else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s : %(message)s",
    )

    app.config["UPLOAD_ROOT"].mkdir(parents=True, exist_ok=True)

    database.init_db(app)

    from .auth import bp as auth_bp
    from .admin import bp as admin_bp
    from . import team  # noqa: F401  (Settings › Team & access, on the admin blueprint)
    from .dept import bp as dept_bp
    from .public import bp as public_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp, url_prefix="/admin")
    app.register_blueprint(dept_bp, url_prefix="/department")
    from .share import bp as share_bp
    app.register_blueprint(share_bp, url_prefix="/share")
    from .desk import bp as desk_bp               # the Office's query mail links
    app.register_blueprint(desk_bp, url_prefix="/desk")
    from .sso import bp as sso_bp                 # one login for the Office's other portals
    app.register_blueprint(sso_bp)

    # Static files are cached for 30 days (deploy/nginx.conf). Stamp every
    # static URL with the file's mtime so a deploy changes the URL and
    # browsers fetch the new CSS/JS instead of pairing new HTML with old CSS.
    @app.url_defaults
    def _bust_static_cache(endpoint, values):
        if endpoint != "static" or "v" in values:
            return
        filename = values.get("filename")
        if not filename:
            return
        try:
            values["v"] = int((Path(app.static_folder) / filename).stat().st_mtime)
        except OSError:
            pass

    @app.before_request
    def _load_user():
        g.user = session.get("user")

    # A change (a form sent, a save) must come from this site's own pages:
    # one sent from another site — a forged form, a hidden frame — is refused.
    # Browsers say where a request comes from (Origin, else Referer); a call
    # with neither (the Drive script, a test) is let through as before.
    @app.before_request
    def _same_site_only():
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return None
        from urllib.parse import urlsplit
        origin = request.headers.get("Origin")
        if not origin or origin == "null":
            origin = request.headers.get("Referer")
        if not origin:
            return None
        if (urlsplit(origin).netloc or "").lower() != (request.host or "").lower():
            app.logger.warning("Refused a %s to %s from %s", request.method, request.path, origin)
            abort(403)
        return None

    # what browsers are told not to allow: being shown inside another site,
    # guessing a file's type, sending the full address to other sites, and
    # the camera, microphone and location
    @app.after_request
    def _security_headers(resp):
        h = resp.headers
        h.setdefault("X-Frame-Options", "SAMEORIGIN")
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
        h.setdefault("Content-Security-Policy",
                     "frame-ancestors 'self'; base-uri 'self'; object-src 'none'; form-action 'self'")
        if request.is_secure:
            h.setdefault("Strict-Transport-Security", "max-age=31536000")
        return resp

    @app.template_filter("ist")
    def _ist(value):
        """A stored time as Indian time: {{ x.at|ist }}.strftime(...) — see db.to_ist."""
        return database.to_ist(value)

    from .schema import contact_hours as _contact_hours
    app.jinja_env.globals["contact_hours"] = _contact_hours
    from .schema import btl as _btl
    app.jinja_env.filters["btl"] = _btl
    from .queries import tracker as _tracker
    app.jinja_env.filters["tracker"] = _tracker

    @app.template_filter("ay")
    def _academic_year(value):
        """An academic year as it is printed: 2027–28, with an en dash."""
        return str(value or "").replace("-", "\u2013")

    @app.context_processor
    def _inject():
        from .schema import GROUP_ORDER, STAGE_BY_KEY, STAGES
        from .auth import page_user
        # in the department's pages while the Office edits it: that department
        user = page_user() or {}
        unread, batch_info, queries_open = 0, None, 0
        if user.get("role") == "admin":
            try:
                from .access import scope_q
                unread = database.get_db().notifications.count_documents({"read": False, **scope_q()})
                queries_open = database.get_db().queries.count_documents({"status": "open", **scope_q()})
                from .workflow import batches
                batch_info = batches(dept={})          # the Office: Settings' batches only
            except Exception:
                unread = 0
        dept_nav = dept_drive = None
        query_replies = 0
        if user.get("role") == "department" and user.get("dept_code"):
            # the department's menu: its stages, each with where it stands
            try:
                from .workflow import get_or_create_submission, stage_board
                sub = get_or_create_submission(user["dept_code"], user.get("year")
                                               or database.settings().get("academic_year")
                                               or app.config["ACADEMIC_YEAR"])
                dept_nav = [{"key": s["key"], "title": s["title"], "status": s["status"]}
                            for s in stage_board(sub)]
                query_replies = database.get_db().queries.count_documents(
                    {"dept_code": user["dept_code"], "reply_seen": False})
            except Exception:
                dept_nav = None
        # what is new: the pop-up on the next visits and the ✨ icon (app/news.py)
        news = None
        if user.get("role") == "department" and not user.get("acting"):
            try:
                from .news import for_user
                news = for_user(user, session, request.endpoint)
            except Exception:
                news = None
        acting_dept = None
        if user.get("acting"):
            acting_dept = database.get_db().departments.find_one({"dept_code": user["dept_code"]},
                                                                {"dept_name": 1, "dept_code": 1})
        from .access import template_helpers
        from .i18n import FONTS, LANGS, current_lang, version
        lang = current_lang(user)
        return {
            "ui_lang": lang,
            "ui_langs": LANGS,
            "ui_font": FONTS.get(lang),
            "ui_words_v": version(lang) if lang != "en" else 0,
            **template_helpers(),
            "acting_dept": acting_dept,
            "dept_nav": dept_nav,
            "dept_drive": dept_drive,
            "news": news,
            "updates_unread": unread,
            "queries_open": queries_open,
            "query_replies_n": query_replies,
            "batch_info": batch_info,
            "current_user": user or None,
            "app_settings": database.settings(),
            "STAGES": STAGES,
            "STAGE_BY_KEY": STAGE_BY_KEY,
            "GROUP_ORDER": GROUP_ORDER,
            "CAMPUSES": app.config["CAMPUSES"],
            "PLACES": app.config["PLACES"],
        }

    # Each of these says what happened in words rather than in a number, and
    # every one of them offers a way onward.
    @app.errorhandler(403)
    def _403(e):
        if (session.get("user") or {}).get("role") == "admin":
            detail = ("You are signed in, but your access does not include this page or this "
                      "department. A Full admin can widen it in Settings › Team & access.")
        else:
            detail = ("You are signed in, but this page belongs to a different "
                      "account. A department can only reach its own submission.")
        return render_template("error.html", code=403, title="That page is not yours to open",
                               detail=detail), 403

    @app.errorhandler(404)
    def _404(e):
        return render_template(
            "error.html", code=404, title="There is no page here",
            detail="The address may have been mistyped, or the page may have "
                   "moved since the link to it was made."), 404

    @app.errorhandler(413)
    def _413(e):
        mb = app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024)
        return render_template(
            "error.html", code=413, title="That file is too large",
            detail=f"The limit is {mb} MB per upload. Try a smaller scan, or "
                   f"split the document and upload it in parts."), 413

    @app.errorhandler(500)
    def _500(e):
        app.logger.exception("Unhandled error")
        # the Office sees what actually broke, so it can be reported and fixed;
        # a department never does
        why = ""
        if (session.get("user") or {}).get("role") == "admin":
            orig = getattr(e, "original_exception", None) or e
            why = f"{orig.__class__.__name__}: {orig}"[:600]
        return render_template(
            "error.html", code=500, title="Something went wrong at our end",
            detail="Nothing you had saved is lost — drafts are kept as you "
                   "type. Try again, and tell the Office of Academic Affairs if it "
                   "keeps happening.", why=why), 500

    return app
