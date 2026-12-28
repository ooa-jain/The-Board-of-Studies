"""Office of Academic Affairs administration console."""

from __future__ import annotations

import io
import re
from datetime import datetime, timezone

from flask import (Blueprint, abort, current_app, flash, jsonify, redirect,
                   render_template, request, send_file, session, url_for)

from . import ugc_rules as U
from .access import (allows, current_place, current_scope, current_user, guard_admin_request, may_see,
                     scope_q, view_scope)
from .auth import admin_required, safe_next
from .db import audit, forget_cached, get_db, issue_department_login, now, rules_doc, to_ist
from .db import settings as _dsettings
from .exporter import (department_excel, institution_excel, submission_word)
from .importer import parse_workbook
from .report import AdminLinks, ShareLinks
from .schema import STAGE_BY_KEY, STAGES, has_skill_mapping
from .skills import skill_count
from .workflow import (compute_status, department_analysis, get_or_create_submission,
                       institution_analysis, programmes_of, progress,
                       stage_analysis, return_stage, stage_board, unlock_stage, batches)

bp = Blueprint("admin", __name__)
# every admin page checks the signed-in person's sections and departments
bp.before_request(guard_admin_request)


_YEAR = re.compile(r"\d{4}-\d{2}")


def _year():
    """The academic year being looked at: the one asked for (?year=2026-27 on a
    department's page and the links from it), else the portal's current one."""
    from .db import settings
    asked = (request.args.get("year") or "").strip()
    if _YEAR.fullmatch(asked):
        return asked
    return settings().get("academic_year") or current_app.config["ACADEMIC_YEAR"]


def _years_of(dept_code):
    """Every academic year the department has a record for, and the current one, newest first."""
    from .db import settings
    now_y = settings().get("academic_year") or current_app.config["ACADEMIC_YEAR"]
    have = set(get_db().submissions.distinct("academic_year", {"dept_code": dept_code}))
    return sorted({y for y in have | {now_y} if y and _YEAR.fullmatch(str(y))}, reverse=True), now_y


def _actor():
    return session["user"]["username"]


# ---------------------------------------------------------------------------
# dashboard
# ---------------------------------------------------------------------------

def _unread_updates(dept_codes=None):
    """What each department changed since the Office last looked (its unread
    updates): how many, which stages and programme parts, since when, and
    the latest few — for the red "Updated" tags."""
    q = {"read": False, **scope_q()}
    if dept_codes is not None:
        mine = current_scope()
        q["dept_code"] = {"$in": [c for c in dept_codes if mine is None or c in mine]}
    out = {}
    for n in get_db().notifications.find(q).sort("at", -1):
        d = out.setdefault(n["dept_code"], {"count": 0, "stages": set(), "parts": set(), "since": None,
                                            "latest": n.get("at"), "notes": []})
        d["count"] += 1
        stage = n.get("stage") or ""
        parent = (STAGE_BY_KEY.get(stage) or {}).get("parent")
        if n.get("programme_code") and stage:
            d["parts"].add((n["programme_code"], stage))
        if stage:
            d["stages"].add(parent or stage)
        first = n.get("first_at") or n.get("at")
        if first and (d["since"] is None or first < d["since"]):
            d["since"] = first
        if len(d["notes"]) < 6:
            d["notes"].append(n)
    from datetime import timedelta
    for d in out.values():
        # a file is stored a moment before its update is written
        d["files_since"] = d["since"] - timedelta(minutes=5) if d["since"] else None
    return out


def _activity(db, days_back=14):
    """Updates from departments, a day at a time, for the last fortnight."""
    from datetime import timedelta
    today = to_ist(now()).replace(hour=0, minute=0, second=0, microsecond=0)     # days are Indian days
    days = [today - timedelta(days=i) for i in range(days_back - 1, -1, -1)]
    per_day = {d.date(): {"all": 0, "submitted": 0} for d in days}
    for n in db.notifications.find({"at": {"$gte": days[0].astimezone(timezone.utc).replace(tzinfo=None)}, **scope_q()},
                                   {"at": 1, "event": 1}):
        k = to_ist(n["at"]).date()
        if k in per_day:
            per_day[k]["all"] += 1
            if n.get("event") == "submitted":
                per_day[k]["submitted"] += 1
    series = [{"label": d.strftime("%a %d %b"), "day": d.strftime("%a")[:2], "date": d.strftime("%d"),
               **per_day[d.date()]} for d in days]
    peak = max([x["all"] for x in series] + [0])
    return {"series": series, "peak": peak, "total": sum(x["all"] for x in series),
            "submitted": sum(x["submitted"] for x in series)}


def _filling(r):
    """Has the department begun: "complete", "in_progress" (anything filled,
    submitted or sent back) or "not_started". Told from the work itself, so a
    department the Office filled for, that never signed in, counts as begun."""
    if r["total"] and r["done"] == r["total"]:
        return "complete"
    if r["done"] or r["half"] or r["returned"] or any(p["started"] for p in r["programmes"]):
        return "in_progress"
    return "not_started"


def _picture(db, year, report=False):
    """The whole institution in one reading — for the home and for the
    one-click analysis, so the two can never disagree. The report calls the
    Global Campus the FET Campus (the records keep the official name)."""
    departments = list(db.departments.find({"active": True, **scope_q()})
                       .sort([("place", 1), ("campus", 1), ("dept_name", 1)]))
    subs = {s["dept_code"]: s for s in db.submissions.find({"academic_year": year, **scope_q()})}
    users = {u.get("dept_code"): u for u in db.users.find({"role": "department", **scope_q()})}
    from .access import place_of
    from .workflow import programme_progress
    if report:
        for d in departments:
            d["place"] = place_of(d)                 # told from the campus as recorded
            if "jain global campus" in (d.get("campus") or "").lower():
                d["campus"] = "FET Campus"
    rows = []
    for d in departments:
        sub = subs.get(d["dept_code"])
        r = department_analysis(d, sub, users.get(d["dept_code"]))
        r["programmes"] = programme_progress(sub or {}, d)
        r["prog_done"] = sum(1 for p in r["programmes"] if p["complete"])
        r["fill"] = _filling(r)
        r["filling_now"] = [st["title"] for st in r["board"] if st["status"] in ("draft", "returned")]
        rows.append(r)
    totals = institution_analysis(rows)
    stages = stage_analysis([r["board"] for r in rows])
    for st in stages:
        st["in_progress"] = st.get("draft", 0)
        st["not_started"] = st.get("open", 0) + st.get("locked", 0)

    progs = [p for r in rows for p in r["programmes"]]
    levels = []
    for lv in ("UG", "PG"):
        mine = [p for p in progs if (p["level"] or "").upper().startswith(lv)]
        if mine:
            levels.append({"level": lv, "total": len(mine),
                           "complete": sum(1 for p in mine if p["complete"]),
                           "started": sum(1 for p in mine if p["started"])})
    revs = [p["revision"] for p in progs if p["revision"] is not None]
    programmes = {"total": len(progs), "complete": sum(1 for p in progs if p["complete"]),
                  "started": sum(1 for p in progs if p["started"]), "levels": levels,
                  "revision": round(sum(revs) / len(revs), 1) if revs else None,
                  "revised": len(revs)}

    def group(key):
        out = {}
        for r in rows:
            g = out.setdefault(r["dept"].get(key) or "—", {"name": r["dept"].get(key) or "—", "departments": 0,
                                                          "complete": 0, "done": 0, "total": 0})
            g["departments"] += 1
            g["complete"] += 1 if r["state"] == "complete" else 0
            g["done"] += r["done"]
            g["total"] += r["total"]
        for g in out.values():
            g["percent"] = round(g["done"] * 100 / g["total"]) if g["total"] else 0
        return sorted(out.values(), key=lambda g: (-g["percent"], g["name"]))

    attention = {"comments": db.comments.count_documents({"academic_year": year, "status": "open", **scope_q()}),
                 "returned": sum(r["returned"] for r in rows),
                 "bad_files": db.files.count_documents({"academic_year": year, **scope_q(), "$or": [
                     {"keyword_match.status": "miss"}, {"keyword_match.looks_like": {"$exists": True}}]})}
    attention["total"] = attention["comments"] + attention["returned"] + attention["bad_files"]
    files = db.files.count_documents({"academic_year": year, **scope_q()})
    fill = {k: [r for r in rows if r["fill"] == k] for k in ("complete", "in_progress", "not_started")}
    return {"rows": rows, "totals": totals, "stages": stages, "programmes": programmes, "fill": fill,
            "by_campus": group("campus"), "by_school": group("school"), "attention": attention,
            "files": files, "activity": _activity(db)}


_STATE_RANK = {"complete": 5, "in_progress": 4, "returned": 3, "not_started": 2, "never_in": 1, "no_login": 0}


def _ahead(r):
    """How far a department has got: stages completed, then programmes
    completed, then work begun (half-filled stages, programmes started)."""
    return (r["percent"], r["prog_done"], r["half"] + r["returned"],
            sum(1 for p in r["programmes"] if p["started"]), _STATE_RANK.get(r["state"], 0))


def _findings(pic):
    """What the numbers say, in sentences, most pressing first."""
    t, rows, out = pic["totals"], pic["rows"], []
    n = t["departments"]
    if not n:
        return ["No departments yet — import them to begin."]
    if t["complete"]:
        out.append(f"{t['complete']} department{'s have' if t['complete'] != 1 else ' has'} completed every stage.")
    idle = [r["dept"]["dept_name"] for r in rows if r["fill"] == "not_started"]
    if idle:
        names = ", ".join(idle[:4]) + (f" and {len(idle) - 4} more" if len(idle) > 4 else "")
        out.append(f"{len(idle)} department{'s' if len(idle) != 1 else ''} yet to fill: {names}.")
    if t["returned"]:
        out.append(f"{t['returned']} department{'s have' if t['returned'] != 1 else ' has'} a stage being corrected.")
    lead = max(rows, key=_ahead)
    if lead["fill"] != "not_started":
        out.append(f"Furthest ahead: {lead['dept']['dept_name']}.")
    pr = pic["programmes"]
    if pr["total"]:
        lv = " · ".join(f"{x['level']} {x['complete']} of {x['total']}" for x in pr["levels"])
        out.append(f"Programmes completed: {pr['complete']} of {pr['total']}" + (f" ({lv})." if lv else "."))
    if pr["revision"] is not None:
        out.append(f"Average syllabus change reported in Course Revision: {pr['revision']}% "
                   f"across {pr['revised']} programme{'s' if pr['revised'] != 1 else ''}.")
    camp = [c for c in pic["by_campus"] if c["name"] != "—"]          # a department with no campus set
    if len(camp) > 1 and camp[0]["percent"] != camp[-1]["percent"]:
        out.append(f"By campus, {camp[0]['name']} leads at {camp[0]['percent']}%.")
    return out


def _sources(pic, year, made):
    """Where every number on the home comes from: the rule it counts by, the
    records it reads, when — and the departments behind it, so any figure
    can be checked rather than taken on trust."""
    rows, t = pic["rows"], pic["totals"]
    scoped = current_scope() is not None
    place = current_place()
    whose = ("the departments you can see" if scoped else "every active department") + (f" in {place}" if place else "")
    when = to_ist(made).strftime("%d %b %Y, %H:%M")
    yr = str(year).replace("-", "\u2013")         # as it is printed: 2027–28

    def names(items, note=None, limit=8):
        items = list(items)
        out = [{"name": r["dept"].get("dept_name") or r["dept"]["dept_code"], "code": r["dept"]["dept_code"],
                "note": note(r) if note else ""} for r in items[:limit]]
        return {"list": out, "more": max(0, len(items) - limit)}

    by_state = lambda *st: [r for r in rows if r["state"] in st]
    progs = [(r, p) for r in rows for p in r["programmes"]]
    files_by = {}
    for f in get_db().files.find({"academic_year": year, **scope_q(), "$or": [
            {"keyword_match.status": "miss"}, {"keyword_match.looks_like": {"$exists": True}}]}, {"dept_code": 1}):
        files_by[f["dept_code"]] = files_by.get(f["dept_code"], 0) + 1
    comments_by = {}
    for c in get_db().comments.find({"academic_year": year, "status": "open", **scope_q()}, {"dept_code": 1}):
        comments_by[c["dept_code"]] = comments_by.get(c["dept_code"], 0) + 1
    att = [r for r in rows if r["returned"] or files_by.get(r["dept"]["dept_code"]) or comments_by.get(r["dept"]["dept_code"])]

    def att_note(r):
        c = r["dept"]["dept_code"]
        bits = [f"{r['returned']} sent back" if r["returned"] else "",
                f"{files_by[c]} file{'s' if files_by[c] != 1 else ''}" if files_by.get(c) else "",
                f"{comments_by[c]} comment{'s' if comments_by[c] != 1 else ''}" if comments_by.get(c) else ""]
        return ", ".join(b for b in bits if b)

    return {
        "when": when,
        "departments": {
            "rule": f"Counts {whose} in the department master (inactive ones are left out). "
                    "Completed: all stages submitted. Not started: no stage submitted or begun, or not signed in yet.",
            "reads": f"Department master · {t['departments']} record{'s' if t['departments'] != 1 else ''}",
            "behind": names(by_state("not_started", "never_in", "no_login"), lambda r: r["label"]),
            "behind_label": "Not started"},
        "stages": {
            "rule": f"Each department has {rows[0]['total'] if rows else 0} stages for {yr}. A stage counts once the "
                    "department has submitted it; a stage of programmes counts when every programme's part is submitted.",
            "reads": f"Submissions for {yr} · {t['stages_done']} of {t['stages_total']} stages",
            "behind": names(sorted(rows, key=lambda r: -r["done"]), lambda r: f"{r['done']}/{r['total']}"),
            "behind_label": "Most completed first"},
        "programmes": {
            "rule": "Programmes listed in each department's Department Information (the university catalogue until it is "
                    "saved). Completed: its Curriculum, every batch's Syllabus and its Course Revision are all submitted.",
            "reads": f"Submissions for {yr} · {pic['programmes']['total']} programme{'s' if pic['programmes']['total'] != 1 else ''}",
            "behind": {"list": [{"name": p["name"], "code": r["dept"]["dept_code"],
                                 "note": f"{p['done']}/{p['total']} steps"} for r, p in progs if p["complete"]][:8],
                       "more": max(0, sum(1 for _, p in progs if p["complete"]) - 8)},
            "behind_label": "Completed"},
        "attention": {
            "rule": "Files whose keyword check failed or that look like a different document, stages sent back for "
                    "correction, and comments still open.",
            "reads": f"Files, submissions and comments for {yr}",
            "behind": names(att, att_note), "behind_label": "Departments with something to look at"},
        "updates": {
            "rule": "Every save, upload and submission a department made in the last 14 days, as recorded when it happened. "
                    "Unread: not yet marked as seen by the Office.",
            "reads": f"Updates log · {pic['activity']['total']} in 14 days",
            "behind": None},
        "stage_chart": {"rule": "One bar per stage: how many departments have it completed, in progress, sent back or "
                                "not started.", "reads": f"Submissions for {yr}"},
        "campus_chart": {"rule": "Stages completed as a share of all stages of the campus's departments.",
                         "reads": f"Department master + submissions for {yr}"},
        "table": {"rule": "Each department's stages, progress and programmes, furthest behind first.",
                  "reads": f"Department master + submissions for {yr}"},
        "latest": {"rule": "The newest updates from departments, as they were recorded.", "reads": "Updates log"},
    }


@bp.route("/")
@admin_required
def dashboard():
    db = get_db()
    year = _year()
    pic = _picture(db, year)
    # the departments furthest behind come first: they are the ones to chase
    rows = sorted(pic["rows"], key=lambda r: (_ahead(r), r["dept"].get("dept_name", "")))
    upd = _unread_updates()
    for r in rows:
        r["updates"] = upd.get(r["dept"]["dept_code"])
    made = now()
    return render_template("admin/dashboard.html", year=year, pic=pic, rows=rows, made=made,
                           src=_sources(pic, year, made),
                           latest=list(db.notifications.find(scope_q()).sort("at", -1).limit(8)))


@bp.route("/analysis/report")
@admin_required
def analysis_report():
    """Analysis in one click: everything on one page, in charts and in
    sentences, ready to print or save as PDF."""
    ctx = _analysis_here()
    base = (current_app.config.get("PUBLIC_URL") or request.host_url).rstrip("/")
    links, unshared = [], []
    for c in ctx["places"] or [{"place": None, "n": len(ctx["pic"]["rows"])}]:
        rec = get_db().analysis_shares.find_one(_share_match(ctx["year"], c["place"]))
        if rec:
            links.append({**c, "url": base + url_for("share.analysis", token=rec["token"])})
        else:
            unshared.append(c)
    return render_template("admin/analysis_report.html", links=links, unshared=unshared, **ctx)


def _analysis_here():
    """The analysis for the signed-in person, in the place chosen (the page's
    own buttons and the top bar are the one setting)."""
    return analysis_context(_year(), place=current_place(), codes=current_scope())


def _by_place(rows):
    """Bangalore beside Kochi, counted from the same rows as the page; empty
    when the departments are all in one place."""
    from .access import place_of
    out = []
    for name in current_app.config["PLACES"]:
        mine = [r for r in rows if place_of(r["dept"]) == name]
        if mine:
            done, total = sum(r["done"] for r in mine), sum(r["total"] for r in mine)
            count = lambda k: sum(1 for r in mine if r["fill"] == k)
            out.append({"name": name, "departments": len(mine), "complete": count("complete"),
                        "in_progress": count("in_progress"), "not_started": count("not_started"),
                        "done": done, "total": total, "percent": round(done * 100 / total) if total else 0,
                        "prog_done": sum(r["prog_done"] for r in mine),
                        "prog_total": sum(len(r["programmes"]) for r in mine)})
    return out if len(out) > 1 else []


STATUS_WORDS = {"submitted": "Completed", "draft": "In progress", "returned": "Being corrected"}     # else Yet to fill
# the report is read outside the Office: it says what is still to come
REPORT_STATES = {"returned": "Being corrected", "not_started": "Yet to fill", "never_in": "Yet to sign in"}


def _details(rows, year):
    """Every department in full, by name: each stage and when it was
    submitted, its documents, and each programme part by part."""
    files = {}
    for f in get_db().files.find({"academic_year": year, **scope_q()}, {"dept_code": 1}):
        files[f["dept_code"]] = files.get(f["dept_code"], 0) + 1
    out = []
    for r in sorted(rows, key=lambda r: r["dept"].get("dept_name", "")):
        heads = {}
        for p in r["programmes"]:
            for x in p["parts"]:
                heads.setdefault(x["key"], x["label"])
        out.append({"row": r, "files": files.get(r["dept"]["dept_code"], 0), "heads": list(heads.values()),
                    "stages": [{"title": s["title"], "status": s["status"], "word": STATUS_WORDS.get(s["status"], "Yet to fill"),
                                "at": s["submitted_at"] if s["status"] == "submitted" else None} for s in r["board"]],
                    "programmes": [{**p, "cells": [
                        next(({"status": x["status"], "word": STATUS_WORDS.get(x["status"], "Yet to fill")}
                              for x in p["parts"] if x["key"] == k), None) for k in heads]}
                        for p in r["programmes"]]})
    return out


def _place_choices(codes):
    """The places to choose from and how many departments each has — none when
    the departments (codes, or all) are in one place only."""
    from .access import place_of
    q = {"active": True} if codes is None else {"active": True, "dept_code": {"$in": sorted(codes)}}
    have = [place_of(d) for d in get_db().departments.find(q, {"place": 1, "campus": 1})]
    out = [{"place": pl, "n": have.count(pl)} for pl in current_app.config["PLACES"] if pl in have]
    return [{"place": None, "n": len(have)}] + out if len(out) > 1 else []


def analysis_context(year, shared=False, place=None, codes=None):
    """What the analysis page, its share link and its PDF all show: one place
    or both. `codes`: every department the reader may choose among (None:
    all). `shared`: read from a share link, not by the Office."""
    pic = _picture(get_db(), year, report=True)
    for r in pic["rows"]:
        r["label"] = REPORT_STATES.get(r["state"], r["label"])
    ranked = sorted(pic["rows"], key=lambda r: tuple(-x for x in _ahead(r)) + (r["dept"].get("dept_name", ""),))
    for rows in pic["fill"].values():
        rows.sort(key=lambda r: (-r["percent"], r["dept"].get("dept_name", "")))
    return {"year": year, "pic": pic, "ranked": ranked, "findings": _findings(pic), "made": now(),
            "to_fill": [r for r in pic["rows"] if r["fill"] == "not_started"],
            "details": _details(pic["rows"], year),
            "place": place, "places": _place_choices(codes), "by_place": [] if place else _by_place(pic["rows"])}


def _share_match(year, place):
    """The share link of a place (None: both) for the departments this person
    may see — also one made when a place was kept as the list of its
    departments, so that it can still be copied and stopped."""
    from .access import codes_in_place
    codes = current_scope()
    within = codes
    if place:
        within = codes_in_place(place) if codes is None else codes & codes_in_place(place)
    as_list = lambda c: None if c is None else sorted(c)
    return {"year": year, "$or": [{"place": place, "codes": as_list(codes)}, {"place": None, "codes": as_list(within)}]}


@bp.post("/analysis/share")
@admin_required
def analysis_share():
    """Make a share link of the analysis for the place asked for (Bangalore,
    Kochi or both), or stop it: a stopped link opens nothing, and the next one
    made is a different link."""
    import secrets
    db, year, codes = get_db(), _year(), current_scope()
    asked = request.form.get("place") or ""
    places = [c["place"] for c in _place_choices(codes)]
    place = asked if asked in places else None
    back = redirect(url_for("admin.analysis_report") + "#share")
    if places and asked != "both" and not place:
        flash("Choose what to share: Bangalore, Kochi or both.", "error")
        return back
    match, name = _share_match(year, place), f"{place or 'both places'}" if places else "this report"
    if request.form.get("stop"):
        db.analysis_shares.delete_many(match)
        audit(_actor(), "analysis.share.stop", None, {"year": year, "place": place})
        flash(f"The share link for {name} is stopped. Anyone who opens it now sees nothing.", "success")
    elif not db.analysis_shares.find_one(match):
        db.analysis_shares.insert_one({"year": year, "place": place, "codes": None if codes is None else sorted(codes),
                                       "token": secrets.token_urlsafe(24), "by": _actor(), "at": now()})
        audit(_actor(), "analysis.share.create", None, {"year": year, "place": place})
        flash(f"Share link for {name} is ready. Copy it and send it to anyone who should see it.", "success")
    return back


@bp.route("/analysis/report.pdf")
@admin_required
def analysis_pdf():
    return analysis_pdf_response(_analysis_here()) or redirect(url_for("admin.analysis_report", print=1))


def analysis_pdf_response(ctx):
    """The analysis as a PDF download — None when the server has no PDF
    writer (reportlab not installed): the page is then printed instead."""
    try:
        from .analysis_pdf import build
    except ImportError:
        return None
    day = to_ist(ctx["made"]).strftime("%d-%b-%Y")
    where = f"{ctx['place']}-" if ctx["place"] else ""
    return send_file(build(ctx), mimetype="application/pdf", as_attachment=True,
                     download_name=f"BoS-Progress-Report-{where}{ctx['year']}-{day}.pdf")


@bp.route("/motion")
@admin_required
def motion():
    """Motion: the year so far as a short animated explainer — title, stages,
    programmes, campuses, the last fortnight, what the numbers say — to play
    here or download as a video for a meeting. Drawn from the same reading as
    the home, so the two never disagree; every scene says where it came from."""
    db = get_db()
    year = _year()
    pic = _picture(db, year)
    made = now()
    t = pic["totals"]
    scope = current_scope()
    data = {
        "year": str(year).replace("-", "\u2013"),
        "made": made.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "scope": (("All departments" if scope is None
                   else f"Your {t['departments']} department{'s' if t['departments'] != 1 else ''}")
                  + (f" · {current_place()}" if current_place() else "")),
        "totals": {k: t[k] for k in ("departments", "complete", "untouched", "stages_done", "stages_total", "percent")},
        "stages": [{"title": st["title"], "done": st["submitted"], "prog": st["in_progress"], "back": st["returned"],
                    "none": st["not_started"]} for st in pic["stages"]],
        "programmes": {"total": pic["programmes"]["total"], "complete": pic["programmes"]["complete"],
                       "levels": pic["programmes"]["levels"]},
        "campus": [{"name": c["name"], "percent": c["percent"], "done": c["done"], "total": c["total"]}
                   for c in pic["by_campus"]][:6],
        "activity": [{"day": d["day"], "date": d["date"], "all": d["all"], "submitted": d["submitted"]}
                     for d in pic["activity"]["series"]],
        "attention": pic["attention"],
        "findings": _findings(pic)[:4],
    }
    return render_template("admin/motion.html", year=year, data=data, made=made)


@bp.route("/place")
@admin_required
def set_place():
    """The place switch in the top bar: every page, count and download then
    shows that place's departments (or all of them), until it is changed."""
    to = (request.args.get("to") or "").strip()
    if to in current_app.config["PLACES"]:
        session["place"] = to
    else:
        session.pop("place", None)
    nxt = request.args.get("next") or ""
    if not safe_next(nxt):
        nxt = url_for("admin.dashboard")
    return redirect(nxt)


# ---------------------------------------------------------------------------
# analysis
# ---------------------------------------------------------------------------

@bp.route("/flow")
@admin_required
def flow():
    """How one department's data moves from stage to stage, in 3D. The
    department — and a programme of it — is chosen in the side panel."""
    departments = list(get_db().departments.find({"active": True, **scope_q()}).sort("dept_name", 1))
    return render_template("admin/flow.html", year=_year(), departments=departments)


def _flow_for(dept_code, programme_code=None):
    from .flows import flows_for
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    sub = db.submissions.find_one({"dept_code": dept_code, "academic_year": _year()}) or {}
    return dept, sub, flows_for(sub, dept, programme_code)


@bp.route("/flow.json")
@admin_required
def flow_data():
    code = request.args.get("dept") or abort(400)
    _, _, data = _flow_for(code, request.args.get("prog") or None)
    return jsonify(data)


@bp.route("/flow.xlsx")
@admin_required
def flow_excel():
    """One department's data mapping — every flow, for every programme."""
    from .exporter import flow_mapping_excel
    from .flows import flows_for
    code = request.args.get("dept") or abort(400)
    dept, sub, data = _flow_for(code)
    per_prog = [(p, flows_for(sub, dept, p["code"])["flows"]) for p in data["programmes"]]
    buf = flow_mapping_excel(data, per_prog, _year())
    return send_file(buf, as_attachment=True,
                     download_name=f"BoS-data-mapping-{code}-{_year()}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.route("/analysis")
@admin_required
def analysis():
    """Every department in one reading: done, part-done, untouched, failing.

    The Office's standing question is "who still owes me what", and it used to
    be answered by opening departments one at a time. This answers it once.
    """
    db = get_db()
    year = _year()

    # Demonstration mode. Everything it needs lives in app/demo.py; delete that
    # module and this branch and the page is live-only.
    from .db import settings as _settings
    if request.args.get("demo") == "1" and current_app.config.get("TESTING"):
        from .demo import demo_analysis
        rows, totals, stages = demo_analysis()
        return render_template("admin/analysis.html", rows=rows, totals=totals,
                               stages=stages, year=year, demo=True,
                               filters={"state": None, "q": ""})

    departments = list(db.departments.find({"active": True, **scope_q()})
                       .sort([("place", 1), ("campus", 1), ("dept_name", 1)]))
    subs = {s["dept_code"]: s for s in db.submissions.find({"academic_year": year, **scope_q()})}
    users = {u.get("dept_code"): u for u in db.users.find({"role": "department", **scope_q()})}

    rows = [department_analysis(d, subs.get(d["dept_code"]), users.get(d["dept_code"]))
            for d in departments]
    totals = institution_analysis(rows)
    stages = stage_analysis([stage_board(subs.get(d["dept_code"]) or {})
                             for d in departments])

    # filtering happens after the totals, so the summary always describes the
    # whole institution and not whatever slice is on screen
    state = request.args.get("state")
    search = (request.args.get("q") or "").strip().lower()
    if state:
        rows = [r for r in rows if r["state"] == state]
    if search:
        rows = [r for r in rows
                if search in (r["dept"].get("dept_name", "") + " "
                              + r["dept"].get("school", "") + " "
                              + r["dept"].get("dept_code", "")).lower()]

    from .notify import EVENTS
    month = _month_activity()
    # the departments the filters leave on screen
    by_day = day_by_department([r["dept"] for r in rows], month["window"])
    return render_template("admin/analysis.html", rows=rows, totals=totals,
                           stages=stages, year=year, demo=False,
                           filters={"state": state, "q": search},
                           month=month, by_day=by_day, events=EVENTS)


# ---------------------------------------------------------------------------
# department master
# ---------------------------------------------------------------------------

@bp.route("/departments")
@admin_required
def departments():
    db = get_db()
    # the person's own departments; the place is this page's own choice below
    # (it starts at the one chosen in the top bar)
    mine = current_scope()
    q = {} if mine is None else {"dept_code": {"$in": sorted(mine)}}
    place = request.args.get("place") if "place" in request.args else current_place()
    campus = request.args.get("campus")
    # an older form sent an empty place or campus as the word "None"
    place = None if place == "None" else place
    campus = None if campus in ("None", "") else campus
    school = request.args.get("school")
    search = (request.args.get("q") or "").strip()
    if place:
        from .access import codes_in_place
        here = codes_in_place(place)
        if mine is not None:
            here &= set(mine)
        q["dept_code"] = {"$in": sorted(here)}
    if campus:
        q["campus"] = campus
    # the schools on offer are those of the departments this place and
    # campus show, so a school with none here is never offered
    here_q = dict(q)
    if school:
        # spaces and capitals as typed or stored don't stop a match
        q["school"] = {"$regex": r"^\s*" + re.escape(school.strip()) + r"\s*$", "$options": "i"}
    elsewhere = 0
    if search:
        q["$or"] = [{"dept_name": {"$regex": search, "$options": "i"}},
                    {"dept_code": {"$regex": search, "$options": "i"}},
                    {"school": {"$regex": search, "$options": "i"}},
                    {"faculty": {"$regex": search, "$options": "i"}}]
    depts = list(db.departments.find(q)
                 .sort([("place", 1), ("campus", 1), ("school", 1), ("dept_name", 1)]))
    if not depts and place and (school or search):
        # none here: say how many the other places have
        wide = {k: v for k, v in q.items() if k != "dept_code"}
        if mine is not None:
            wide["dept_code"] = {"$in": sorted(mine)}
        wide.pop("campus", None)
        elsewhere = db.departments.count_documents(wide)

    # only the campuses in the city being looked at: offering Kochi Campus
    # while Bangalore is selected would be a filter that can only return none
    if place:
        from .access import codes_in_place
        in_place = set(db.departments.distinct("campus", {"dept_code": {"$in": sorted(codes_in_place(place))}}))
    campuses = [c for c in current_app.config["CAMPUSES"] if not place or c in in_place]
    return render_template("admin/departments.html", departments=depts,
                           has_online=bool(db.departments.find_one({"dept_code": JAIN_ONLINE["dept_code"]}, {"_id": 1})),
                           test_dept=db.departments.find_one({"dept_code": TEST_CODE}),
                           test_choices=list(db.departments.find(
                               {"dept_code": {"$ne": TEST_CODE}, "active": {"$ne": False}},
                               {"dept_code": 1, "dept_name": 1, "campus": 1}).sort([("dept_name", 1), ("campus", 1)])),
                           schools=sorted({x.strip() for x in db.departments.distinct("school", here_q) if x and x.strip()}
                                          | ({school.strip()} if school else set()), key=str.lower),
                           elsewhere=elsewhere,
                           campuses=campuses,
                           places=current_app.config["PLACES"],
                           total=db.departments.count_documents({} if mine is None else {"dept_code": {"$in": sorted(mine)}}),
                           filters={"place": place, "campus": campus,
                                    "school": school, "q": search})


@bp.route("/departments/new", methods=["GET", "POST"])
@bp.route("/departments/<dept_code>/edit", methods=["GET", "POST"])
@admin_required
def department_form(dept_code=None):
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) if dept_code else None
    if dept_code and not dept:
        abort(404)

    # existing values offered as suggestions, so a new department lands in an
    # existing faculty and school rather than a near-miss spelling of one
    def _form(d):
        from .schema import CREDIT_RULE_MODES, credit_mode
        from .workflow import master_programmes, workbook_programmes
        master = removed = []
        if dept:
            master = master_programmes(dept)
            have = {str(r.get("programme_code") or "").upper() for r in master}
            removed = [r for r in workbook_programmes(dept)
                       if str(r.get("programme_code") or "").upper() not in have]
        return render_template(
            "admin/department_form.html", dept=d,
            campuses=current_app.config["CAMPUSES"],
            places=current_app.config["PLACES"],
            faculties=sorted(x for x in db.departments.distinct("faculty") if x),
            schools=sorted(x for x in db.departments.distinct("school") if x),
            master=master, removed=removed, degrees=PROGRAMME_DEGREES,
            modes=CREDIT_RULE_MODES, mode=credit_mode(d) if d else "ugc",
            mode_auto=bool(d) and (d.get("credit_rules") not in CREDIT_RULE_MODES))

    if request.method == "POST":
        f = request.form
        code = (f.get("dept_code") or "").strip().upper()
        if not code:
            flash("Department code is required.", "error")
            return _form(dept or f)
        clash = db.departments.find_one({"dept_code": code})
        if clash and (not dept or clash["_id"] != dept["_id"]):
            flash(f"Department code “{code}” is already in use.", "error")
            return _form(f)

        payload = {
            "dept_code": code,
            "dept_name": (f.get("dept_name") or "").strip(),
            "faculty": (f.get("faculty") or "").strip(),
            "school": (f.get("school") or "").strip(),
            "campus": f.get("campus") or current_app.config["CAMPUSES"][0],
            "place": f.get("place") or current_app.config["PLACES"][0],
            "active": f.get("active") == "on",
            "updated_at": now(),
        }
        from .schema import CREDIT_RULE_MODES, credit_mode
        if f.get("credit_rules") in CREDIT_RULE_MODES and (
                (dept or {}).get("credit_rules") in CREDIT_RULE_MODES
                or f["credit_rules"] != credit_mode({**(dept or {}), **payload, "credit_rules": None})):
            payload["credit_rules"] = f["credit_rules"]
        if dept:
            db.departments.update_one({"_id": dept["_id"]}, {"$set": payload})
            audit(_actor(), "department.updated", code)
            # moved city (Kochi ↔ Bangalore)? its login name follows: KOC_… ↔ BNG_…
            from .db import sync_usernames
            before = dept.get("username")
            sync_usernames(db)
            after = (db.departments.find_one({"_id": dept["_id"]}, {"username": 1}) or {}).get("username")
            flash(f"{payload['dept_name']} has been updated."
                  + (f" Its login is now {after} (was {before}); the password is unchanged." if before and after != before else ""),
                  "success")
        else:
            payload["created_at"] = now()
            db.departments.insert_one(payload)
            audit(_actor(), "department.created", code)
            flash(f"{payload['dept_name']} has been added. "
                  f"Use “Issue every missing login” on the department list "
                  f"to give it one.", "success")
        return redirect(url_for("admin.departments"))

    return _form(dept)


@bp.route("/departments/<dept_code>/toggle", methods=["POST"])
@admin_required
def department_toggle(dept_code):
    db = get_db()
    d = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    new = not d.get("active", True)
    db.departments.update_one({"_id": d["_id"]}, {"$set": {"active": new}})
    db.users.update_one({"dept_code": dept_code}, {"$set": {"active": new}})
    audit(_actor(), "department.active" if new else "department.disabled", dept_code)
    flash(f"{d['dept_name']} is now {'active' if new else 'disabled'}.", "info")
    return redirect(request.referrer or url_for("admin.departments"))


# ---------------------------------------------------------------------------
# credentials
# ---------------------------------------------------------------------------

@bp.route("/departments/<dept_code>/credentials", methods=["POST"])
@admin_required
def generate_credentials(dept_code):
    """Create or reset the department login. Username is derived from the code."""
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)

    had_login = bool(dept.get("username"))
    username, password = issue_department_login(db, dept, actor=_actor())

    audit(_actor(), "credentials.reset" if had_login else "credentials.generated", dept_code)

    if request.headers.get("Accept", "").startswith("application/json"):
        return jsonify({"ok": True, "username": username, "password": password})
    flash(f"Login generated for {dept['dept_name']}.", "success")
    return redirect(url_for("admin.credential_slip", dept_code=dept_code))


JAIN_ONLINE = {"dept_code": "JOL", "dept_name": "JAIN Online", "username": "JAIN_online"}


@bp.post("/departments/jain-online")
@admin_required
def jain_online():
    """The JAIN Online login: one account with no faculty, school or
    catalogue programmes. The Office sets its UGC rule on its Edit page;
    JAIN Online enters its own programmes in Department Information."""
    db = get_db()
    code = JAIN_ONLINE["dept_code"]
    dept = db.departments.find_one({"dept_code": code})
    if dept:
        flash("JAIN Online already has a login.", "info")
        return redirect(url_for("admin.department_form", dept_code=code))
    db.departments.insert_one({
        "dept_code": code, "dept_name": JAIN_ONLINE["dept_name"], "faculty": "", "school": "",
        "campus": "JAIN Online", "place": current_app.config["PLACES"][0], "active": True,
        "online": True, "programmes_master": [], "credit_rules": "ugc",
        "username": JAIN_ONLINE["username"], "created_at": now(), "updated_at": now()})
    dept = db.departments.find_one({"dept_code": code})
    issue_department_login(db, dept, actor=_actor())
    audit(_actor(), "department.created", code, {"jain_online": True})
    flash("JAIN Online has a login. Set its UGC rule on its Edit page (Departments › JAIN Online › Edit); "
          "it adds its own programmes in Department Information.", "success")
    return redirect(url_for("admin.credential_slip", dept_code=code))


@bp.route("/departments/<dept_code>/slip")
@admin_required
def credential_slip(dept_code):
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    if not dept.get("initial_password"):
        flash("This department has already signed in, so the password is no longer visible. "
              "Reset it if they need a new one.", "info")
        return redirect(url_for("admin.departments"))
    return render_template("admin/credential_slip.html", dept=dept,
                           login_url=url_for("auth.login", _external=True), year=_year())


@bp.route("/departments/clear", methods=["POST"])
@admin_required
def departments_clear():
    """Remove every department in one go, with its login and its submissions.

    This empties the master, so it asks for the word to be typed rather than
    for a button to be clicked. It is not as final as it sounds: seed.py puts
    the whole list back from the Office of Academic Affairs workbook.
    """
    db = get_db()
    if (request.form.get("confirm") or "").strip().upper() != "REMOVE ALL":
        flash("Nothing was removed — type REMOVE ALL to confirm.", "warning")
        return redirect(url_for("admin.departments"))

    counts = {
        "departments": db.departments.count_documents({}),
        "logins": db.users.count_documents({"role": "department"}),
        "submissions": db.submissions.count_documents({}),
    }
    db.departments.delete_many({})
    db.users.delete_many({"role": "department"})
    db.submissions.delete_many({})
    audit(_actor(), "departments.cleared", detail=counts)
    flash(f"Removed {counts['departments']} department(s), "
          f"{counts['logins']} login(s) and {counts['submissions']} submission(s). "
          f"Run seed.py to put the master back from the workbook.", "success")
    return redirect(url_for("admin.departments"))


def _master_list():
    """The department master as seed.py holds it (from the Office of
    Academic Affairs workbook): (faculty, school, name, place, campus, code)."""
    import importlib.util
    from pathlib import Path
    path = Path(current_app.root_path).parent / "seed.py"
    spec = importlib.util.spec_from_file_location("bos_seed_master", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.SEED_DEPARTMENTS


@bp.post("/departments/restore")
@admin_required
def departments_restore():
    """Put back every department of the master list that is missing, and
    issue a login to every department that has none — the undo for Remove
    every department. Departments that are there are left as they are."""
    from .access import is_full
    if not is_full(current_user()):
        abort(403)
    db = get_db()
    added = 0
    for faculty, school, name, place, campus, code in _master_list():
        if db.departments.find_one({"dept_code": code}, {"_id": 1}):
            continue
        db.departments.insert_one({"dept_code": code, "faculty": faculty, "school": school, "dept_name": name,
                                   "place": place, "campus": campus, "active": True,
                                   "created_at": now(), "updated_at": now()})
        added += 1
    made = 0
    for dept in list(db.departments.find({"active": True, "username": {"$exists": False}}).sort("dept_code", 1)):
        issue_department_login(db, dept, actor=_actor())
        made += 1
    audit(_actor(), "departments.restored", detail={"added": added, "logins": made})
    flash(f"Restored {added} department(s) from the master list and issued {made} new login(s), listed below — "
          "print this sheet and give each department its slip.", "success")
    return redirect(url_for("admin.credential_sheet"))


@bp.route("/credentials/bulk", methods=["POST"])
@admin_required
def bulk_credentials():
    """Generate logins for every active department that has none."""
    db = get_db()
    made = 0
    for dept in list(db.departments.find({"active": True, "username": {"$exists": False}, **scope_q()})):
        issue_department_login(db, dept, actor=_actor())
        made += 1
    audit(_actor(), "credentials.bulk", detail={"count": made})
    if made:
        flash(f"Issued a login for {made} department(s). The passwords are on "
              f"the credential sheet until each department signs in.", "success")
    else:
        flash("Every active department already has a login.", "info")
    return redirect(url_for("admin.departments"))


@bp.route("/credentials/sheet")
@admin_required
def credential_sheet():
    """Printable sheet of every department's login: the issued password until
    the department sets its own."""
    db = get_db()
    depts = list(db.departments.find({"username": {"$exists": True}, **scope_q()})
                 .sort([("campus", 1), ("dept_name", 1)]))
    return render_template("admin/credential_sheet.html", departments=depts,
                           login_url=url_for("auth.login", _external=True), year=_year())


def _short_dept(name):
    return re.sub(r"^\s*department of\s+", "", name or "", flags=re.I)


@bp.route("/credentials/sheet.xlsx")
@admin_required
def credential_sheet_xlsx():
    """Every department's login as Excel, laid out like the Office's username
    sheet: All Departments, Bangalore and Kochi; Department, School, Campus,
    City, Username, Password (the issued one, until the department sets its own)."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from .access import place_of
    from .exporter import defuse
    db = get_db()
    depts = list(db.departments.find({"username": {"$exists": True}, **scope_q()})
                 .sort([("campus", 1), ("dept_name", 1)]))
    wb = Workbook()
    tabs = [("All Departments", depts, True),
            ("Bangalore", [d for d in depts if place_of(d) != "Kochi"], False),
            ("Kochi", [d for d in depts if place_of(d) == "Kochi"], False)]
    for i, (title, rows, with_city) in enumerate(tabs):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.title = title
        head = ["Department", "School", "Campus"] + (["City"] if with_city else []) + ["Username", "Password"]
        ws.append(head)
        for d in rows:
            city = "Kochi" if place_of(d) == "Kochi" else "Bangalore"
            ws.append([_short_dept(d.get("dept_name")), d.get("school", ""), d.get("campus", "")]
                      + ([city] if with_city else [])
                      + [d.get("username", ""), d.get("initial_password")
                         or ("Changed by the department" if d.get("password_set_by_department_at")
                             else "Not shown — press New password")])
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1F2A44")
        ws.freeze_panes = "A2"
        for col, width in zip("ABCDEF", (40, 46, 26, 12, 22, 16) if with_city else (40, 46, 26, 22, 16)):
            ws.column_dimensions[col].width = width
    buf = io.BytesIO()
    defuse(wb).save(buf)
    buf.seek(0)
    audit(_actor(), "credentials.downloaded", detail={"count": len(depts)})
    return send_file(buf, as_attachment=True, download_name=f"Department-logins-{_year()}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.post("/credentials/reissue-all")
@admin_required
def credentials_reissue_all():
    """Every department gets a new login named as the Office's username sheet
    has it, and a new password; the old logins stop working. What the
    departments have filled is kept."""
    from .access import is_full
    if not is_full(current_user()):
        abort(403)
    if (request.form.get("confirm") or "").strip().upper() != "NEW LOGINS":
        flash("Type NEW LOGINS to confirm. Nothing was changed.", "error")
        return redirect(url_for("admin.credential_sheet"))
    db = get_db()
    old = db.users.delete_many({"role": "department"}).deleted_count
    db.departments.update_many({}, {"$unset": {"username": "", "initial_password": "", "first_login_at": "",
                                               "credentials_generated_at": "", "credentials_generated_by": ""}})
    made = 0
    for dept in list(db.departments.find({"active": True}).sort("dept_code", 1)):
        issue_department_login(db, dept, actor=_actor())
        made += 1
    audit(_actor(), "credentials.reissued_all", detail={"old": old, "new": made})
    flash(f"{made} department(s) have a new login; the {old} old one(s) no longer work. "
          "Print this sheet or download it as Excel.", "success")
    return redirect(url_for("admin.credential_sheet"))


# ---------------------------------------------------------------------------
# the test login: a department for the Office to try the portal with
# ---------------------------------------------------------------------------

TEST_CODE = "TEST"
TEST_USERNAME = "BNG_ooa_test"


TEST_MODES = ("ugc", "ugc_tracks", "flow_plain", "flow")
TEST_DEFAULT_COPY = "CSE-JGC"


def _btech_programmes():
    from .workflow import workbook_programmes
    return workbook_programmes({"dept_name": "Department of Computer Science and Engineering",
                                "campus": "Jain Global Campus"})


def copy_test_department(db, copy_of, mode):
    """The test department takes on a real department's programmes (its own
    list, as the Office keeps it) and school, and the chosen mode:
    ugc (Minors), ugc_tracks (Minors and the DSE basket) or flow (No UGC,
    DSE basket only). Nothing of the real department changes. Its pages
    follow with copy_test_pages."""
    from .workflow import master_programmes
    src = db.departments.find_one({"dept_code": copy_of}) if copy_of != TEST_CODE else None
    mode = mode if mode in TEST_MODES else "flow"
    from .schema import mode_rule
    upd = {"test_mode": mode, "track_mode": mode, "credit_rules": mode_rule(mode), "updated_at": now()}
    if src:
        upd.update({"test_copy_of": src["dept_code"],
                    "school": src.get("school", ""), "faculty": src.get("faculty", ""),
                    "place": src.get("place", ""), "campus": src.get("campus", "")})
        # its programmes; a department with none listed leaves the test login's own list as it is
        progs = master_programmes(src)
        if progs:
            upd["programmes_master"] = progs
    db.departments.update_one({"dept_code": TEST_CODE}, {"$set": upd})


def _without_uploads(value):
    """A page's data without its uploaded files: a file stays in its own
    department's folder, so the test login would only show a broken link."""
    def upload(v):
        return isinstance(v, dict) and bool(v.get("stored")) and bool(v.get("name"))
    if isinstance(value, dict):
        return {k: _without_uploads(v) for k, v in value.items()
                if not upload(v) and not (isinstance(v, list) and v and all(upload(x) for x in v))}
    if isinstance(value, list):
        return [_without_uploads(v) for v in value if not upload(v)]
    return value


def copy_test_pages(db, src, year):
    """The test login's pages become the copied department's, as it has
    filled them this year: Department Information (so its programmes offered)
    and every page of every programme — Curriculum, Syllabus, earlier batches.
    All are drafts, to try on, without uploaded files. The test programme
    stays. The real department is only read. Returns how many programme pages
    were copied."""
    import copy
    from .demo_dept import TEST_DEMO
    from .workflow import programmes_of
    demo = TEST_DEMO["programme_code"]
    source = db.submissions.find_one({"dept_code": src["dept_code"], "academic_year": year}) or {}
    test = get_or_create_submission(TEST_CODE, year)
    at = now()

    def page(data):
        return {"data": _without_uploads(copy.deepcopy(data)), "status": "draft", "updated_at": at, "started_at": at}

    programmes = {}
    for code, parts in (source.get("programmes") or {}).items():
        if not isinstance(parts, dict) or str(code).upper() == demo:
            continue
        pages = {k: page(st["data"]) for k, st in parts.items()
                 if isinstance(st, dict) and isinstance(st.get("data"), dict)}
        if pages:
            programmes[code] = pages
    copied = sum(len(p) for p in programmes.values())
    if demo in (test.get("programmes") or {}):
        programmes[demo] = test["programmes"][demo]
    info = (source.get("stages") or {}).get("dept_info") or {}
    data = page(info["data"])["data"] if isinstance(info.get("data"), dict) else {}
    rows = data.get("programmes_offered")
    if not isinstance(rows, list):
        # the department has not saved its list yet: the programmes the Office keeps for it
        rows = [{"programme_code": p["programme_code"], "programme_name": p["programme_name"],
                 "degree": p.get("degree") or "UG", "source": "catalogue", "decision": "keep"}
                for p in programmes_of(source, src)]
    data["programmes_offered"] = [dict(TEST_DEMO)] + [
        r for r in rows if isinstance(r, dict) and str(r.get("programme_code") or "").strip().upper() != demo]
    db.submissions.update_one({"_id": test["_id"]}, {"$set": {
        "programmes": programmes, "stages.dept_info": page(data),
        "status": "in_progress", "updated_at": at}})
    return copied


def prepare_test_department(db):
    """Start-up: a test department nobody has set up yet copies Computer
    Science and Engineering (Jain Global Campus) on No UGC, to try the DSE
    tracks. Once the Office chooses (Departments › Test login), its choice stays."""
    dept = db.departments.find_one({"dept_code": TEST_CODE})
    if not dept or dept.get("test_mode"):
        return
    if db.departments.find_one({"dept_code": TEST_DEFAULT_COPY}):
        copy_test_department(db, TEST_DEFAULT_COPY, "flow")
        return
    # no such department (a fresh database): the B.Tech list from the workbook
    have = {r.get("programme_code") for r in dept.get("programmes_master") or [] if isinstance(r, dict)}
    add = [r for r in _btech_programmes() if r.get("programme_code") not in have]
    upd = {"$set": {"credit_rules": "flow", "test_mode": "flow", "track_mode": "flow", "updated_at": now()}}
    if add:
        upd["$push"] = {"programmes_master": {"$each": add}}
    db.departments.update_one({"_id": dept["_id"]}, upd)


@bp.post("/test-settings")
@admin_required
def test_settings():
    """Departments › Test login: which department the test login copies, and its mode."""
    db = get_db()
    if not db.departments.find_one({"dept_code": TEST_CODE}):
        flash("Create the test login first.", "error")
        return redirect(url_for("admin.departments"))
    copy_of = (request.form.get("copy_of") or "").strip()
    mode = (request.form.get("mode") or "").strip()
    if not db.departments.find_one({"dept_code": copy_of}) or copy_of == TEST_CODE or mode not in TEST_MODES:
        flash("Choose a department and a mode.", "error")
        return redirect(url_for("admin.departments"))
    copy_test_department(db, copy_of, mode)
    # its pages as the department filled them, to see them under the chosen mode
    pages = copy_test_pages(db, db.departments.find_one({"dept_code": copy_of}), _year())
    audit(_actor(), "test_login.settings", TEST_CODE, detail={"copy_of": copy_of, "mode": mode, "pages": pages})
    flash(f"The test login now copies {copy_of}, mode: {mode}, with its programmes and the "
          f"{pages} programme page{'s' if pages != 1 else ''} it has filled (as drafts, without uploads). "
          "Sign in again to see it.", "success")
    return redirect(url_for("admin.departments"))


@bp.post("/test-sample-syllabus")
@admin_required
def test_sample_syllabus():
    """Departments › Test login › Fill sample syllabus: the test department's
    first programme gets sample syllabus courses (COs and modules written),
    to try “Extract skill mapping” with."""
    from . import demo_dept
    from .workflow import get_or_create_submission, programmes_of, save_draft
    db = get_db()
    dept = db.departments.find_one({"dept_code": TEST_CODE})
    if not dept:
        flash("Create the test login first.", "error")
        return redirect(url_for("admin.departments"))
    year = _year()
    sub = get_or_create_submission(TEST_CODE, year)
    progs = programmes_of(sub, dept)
    if not progs:
        flash("The test login has no programmes to fill.", "error")
        return redirect(url_for("admin.departments"))
    # the first programme that is not the demo one (that one is filled already)
    prog = next((p for p in progs if p["programme_code"] != demo_dept.TEST_DEMO["programme_code"]), progs[0])
    code = prog["programme_code"]
    cur = ((sub.get("programmes") or {}).get(code) or {}).get("prog_curriculum", {}).get("data")
    syl, new_cur = demo_dept.sample_syllabus(prog, cur, year)
    # its courses in the Curriculum structure too, Event Management among them
    cur_data = dict(new_cur or cur or {})
    struct = [r for r in (cur_data.get("semester_structure") or []) if isinstance(r, dict)]
    if not any(str(r.get("course_code") or "").strip().upper() == demo_dept.EVENT_MANAGEMENT_ROW["course_code"]
               for r in struct):
        cur_data["semester_structure"] = struct + [dict(demo_dept.EVENT_MANAGEMENT_ROW)]
        new_cur = cur_data
    if new_cur:
        save_draft(TEST_CODE, year, "prog_curriculum", new_cur, programme_code=code)
    save_draft(TEST_CODE, year, "prog_syllabus", syl, programme_code=code)
    audit(_actor(), "test.sample", TEST_CODE, detail={"programme": code, "courses": len(syl.get("courses", []))})
    flash(f"Sample syllabus filled for {prog.get('programme_name') or code}: {len(syl.get('courses', []))} courses "
          "with COs and modules. Sign in as the test login, open its Syllabus, and use “Extract skill mapping”.",
          "success")
    return redirect(url_for("admin.departments"))


@bp.post("/test-demo-programme")
@admin_required
def test_demo_programme():
    """Departments › Test login › Add demo programme: one programme in the
    test department with every part filled — Curriculum, every batch's
    Syllabus, Course Revision and the skill mapping — to fill the test
    department's other programmes from."""
    from . import demo_dept
    if not get_db().departments.find_one({"dept_code": TEST_CODE}):
        flash("Create the test login first.", "error")
        return redirect(url_for("admin.departments"))
    prog, n = demo_dept.fill_test_demo(TEST_CODE, _year())
    from .workflow import get_or_create_submission
    get_db().submissions.update_one({"_id": get_or_create_submission(TEST_CODE, _year())["_id"]},
                                    {"$set": {"test_demo_added": True}})
    audit(_actor(), "test.demo_programme", TEST_CODE, detail={"programme": prog["programme_code"], "parts": n})
    flash(f"Demo programme {prog['programme_code']} added to the test login with all {n} parts filled. "
          "Sign in as the test login, open another programme, and use “Replicate the Curriculum”.", "success")
    return redirect(url_for("admin.departments"))


@bp.post("/test-login")
@admin_required
def test_login_create():
    """Make the test department and its login (BNG_ooa_test). It starts as a
    copy of Computer Science and Engineering on No UGC (DSE tracks); the
    Office changes which department it copies, and its mode, on the same page."""
    from .workflow import workbook_programmes
    db = get_db()
    dept = db.departments.find_one({"dept_code": TEST_CODE})
    if dept:
        prepare_test_department(db)
        dept = db.departments.find_one({"dept_code": TEST_CODE})
    if not dept:
        programmes = workbook_programmes({"dept_name": "Department of Computer Science and IT",
                                          "campus": "Jayanagar Campus"})
        have = {r.get("programme_code") for r in programmes}
        programmes += [r for r in _btech_programmes() if r.get("programme_code") not in have]
        db.departments.insert_one({
            "dept_code": TEST_CODE, "dept_name": "Test Department", "faculty": "Office of Academic Affairs",
            "school": "Office of Academic Affairs", "place": "Bangalore", "campus": "Jain Global Campus",
            "active": True, "test": True, "username": TEST_USERNAME, "programmes_master": programmes,
            "credit_rules": "flow",
            "created_at": now(), "updated_at": now()})
        prepare_test_department(db)
        dept = db.departments.find_one({"dept_code": TEST_CODE})
    username, password = issue_department_login(db, dept, actor=_actor())
    from . import demo_dept
    demo_dept.ensure_test_demo(dept, _year())
    audit(_actor(), "test_login.created", TEST_CODE)
    flash(f"Test login ready — username {username}, password {password}. Sign in with it in a private window. "
          f"Its test programme, {demo_dept.TEST_DEMO['programme_code']}, has all its data filled, "
          "to replicate the other programmes from.", "success")
    return redirect(url_for("admin.departments"))


# ---------------------------------------------------------------------------
# Excel import
# ---------------------------------------------------------------------------

@bp.route("/import", methods=["GET", "POST"])
@admin_required
def import_departments():
    if request.method == "GET":
        return render_template("admin/import.html", preview=None, meta=None)

    upload = request.files.get("workbook")
    if not upload or not upload.filename:
        flash("Choose a workbook to upload.", "error")
        return redirect(url_for("admin.import_departments"))

    data = upload.read()
    sheet = request.form.get("sheet") or None
    default_campus = (request.form.get("default_campus")
                      or current_app.config["CAMPUSES"][0])
    default_place = (request.form.get("default_place")
                     or current_app.config["PLACES"][0])
    try:
        rows, meta = parse_workbook(data, sheet, default_campus=default_campus,
                                    default_place=default_place)
    except Exception as exc:
        flash(f"That file could not be read: {exc}", "error")
        return redirect(url_for("admin.import_departments"))

    db = get_db()
    existing = {d["dept_code"] for d in db.departments.find({}, {"dept_code": 1})}
    for r in rows:
        r["exists"] = r["dept_code"] in existing

    session["import_rows"] = rows[:500]
    return render_template("admin/import.html", preview=rows, meta=meta,
                           default_campus=default_campus,
                           default_place=default_place,
                           campuses=current_app.config["CAMPUSES"],
                           places=current_app.config["PLACES"])


@bp.route("/import/commit", methods=["POST"])
@admin_required
def import_commit():
    rows = session.pop("import_rows", None)
    if not rows:
        flash("The import preview expired. Upload the workbook again.", "error")
        return redirect(url_for("admin.import_departments"))

    chosen = set(request.form.getlist("include"))
    overwrite = request.form.get("overwrite") == "on"
    make_logins = request.form.get("make_logins") == "on"

    db = get_db()
    added = updated = skipped = logins = 0
    for r in rows:
        if r["dept_code"] not in chosen:
            continue
        existing = db.departments.find_one({"dept_code": r["dept_code"]})
        payload = {k: r[k] for k in
                   ("dept_name", "school", "dept_code", "campus")}
        if r.get("place"):
            payload["place"] = r["place"]
        if r.get("faculty"):
            payload["faculty"] = r["faculty"]
        payload["active"] = True
        payload["updated_at"] = now()
        if existing and not overwrite:
            skipped += 1
            continue
        if existing:
            db.departments.update_one({"_id": existing["_id"]}, {"$set": payload})
            updated += 1
        else:
            payload["created_at"] = now()
            db.departments.insert_one(payload)
            added += 1

        if make_logins:
            dept = db.departments.find_one({"dept_code": r["dept_code"]})
            if not dept.get("username"):
                issue_department_login(db, dept, actor=_actor())
                logins += 1

    audit(_actor(), "departments.imported",
          detail={"added": added, "updated": updated, "skipped": skipped, "logins": logins})
    flash(f"Import finished — {added} added, {updated} updated, {skipped} skipped, "
          f"{logins} login(s) generated.", "success")
    return redirect(url_for("admin.departments"))


# ---------------------------------------------------------------------------
# submission monitor
# ---------------------------------------------------------------------------

@bp.route("/submissions")
@admin_required
def submissions():
    """Overview → Monitor: every department, stage by stage."""
    data = analysis_sheets(_year())
    upd = _unread_updates()
    for r in data["stages"]:
        r["updates"] = upd.get(r["dept"]["dept_code"])
    # departments with something new since the Office last looked come first
    rows = sorted(data["stages"], key=lambda r: (not r["updates"],
                                                 -sum(c["status"] == "submitted" for c in r["cells"]),
                                                 r["dept"].get("dept_name", "")))
    return render_template("admin/submissions.html", rows=rows, year=_year(), STAGES=STAGES)


@bp.route("/overview/departments")
@admin_required
def overview_departments():
    """Overview → Departments: every department with its progress, when it
    last moved, and its downloads; More opens the department's own page."""
    data = analysis_sheets(_year())
    db = get_db()
    subs = {x["dept_code"]: x for x in db.submissions.find({"academic_year": _year(), **scope_q()},
                                                            {"dept_code": 1, "updated_at": 1, "stages": 1})}
    progs = {}
    for p in data["programmes"]:
        c = progs.setdefault(p["dept"]["dept_code"], [0, 0])
        c[1] += 1
        c[0] += all(v == "submitted" for v in p["parts"].values())
    rows = []
    for r in data["stages"]:
        code = r["dept"]["dept_code"]
        done = sum(c["status"] == "submitted" for c in r["cells"])
        total = len(r["cells"])
        sub = subs.get(code) or {}
        sent = [st.get("submitted_at") for st in (sub.get("stages") or {}).values()
                if isinstance(st, dict) and st.get("submitted_at")]
        rows.append({"dept": r["dept"], "done": done, "total": total,
                     "percent": round(done * 100 / total) if total else 0,
                     "state": "complete" if done == total else "progress" if done or sub.get("updated_at") else "none",
                     "programmes": progs.get(code, [0, 0]),
                     "submitted_at": max(sent) if done == total and sent else None,
                     "updated_at": sub.get("updated_at")})
    upd = _unread_updates()
    for r in rows:
        r["updates"] = upd.get(r["dept"]["dept_code"])
    return render_template("admin/overview_departments.html", rows=rows, year=_year())


@bp.route("/overview/departments/<dept_code>")
@admin_required
def department_page(dept_code):
    """One department: when it submitted (or last edited), its stages, every
    UG and PG programme with Curriculum, Syllabus and Course Revision, and the
    changes it made, beside."""
    from .notify import describe_changes
    from .people import history
    from .workflow import parts_for, programme_stage_state, programmes_of, stage_board, stage_state, stage_timing
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    year = _year()
    sub = get_or_create_submission(dept_code, year)
    board = stage_board(sub)
    for b in board:
        b["timing"] = stage_timing(stage_state(sub, b["key"]))
    done = sum(b["status"] == "submitted" for b in board)
    sent = [stage_state(sub, b["key"]).get("submitted_at") for b in board]
    complete = done == len(board) and all(sent)
    # every programme, UG and PG, with each part (an FET department's 2023–2024 batch too)
    from .workflow import use_department
    use_department(dept)
    parts = parts_for(STAGE_BY_KEY["curriculum"])      # the department's (a programme: its own, below)
    levels = {"UG": [], "PG": []}
    for p in programmes_of(sub, dept):
        code = p["programme_code"]
        items = []
        for k in parts_for(STAGE_BY_KEY["curriculum"], programme=p):     # a PG programme's own batches
            st = programme_stage_state(sub, code, k)
            d = STAGE_BY_KEY[k]
            status = st.get("status") or ("draft" if st.get("data") else "open")
            if d.get("optional") and not st.get("data"):
                status = "optional"
            label = ("Curriculum" if k == "prog_curriculum" else "Course Revision" if k == "prog_revision"
                     else "Syllabus · Batch of " + (batches()["current"] if k == "prog_syllabus" else d.get("batch", "")))
            items.append({"key": k, "label": label, "status": status, "has": bool(st.get("data")),
                          "skills": skill_count(st.get("data")) if has_skill_mapping(k) else None,
                          "when": stage_timing(st)})
        need = [i for i in items if i["status"] != "optional"]
        levels["PG" if (p.get("level") or "") in ("PG", "PGD") else "UG"].append({
            "code": code, "name": p.get("display_name") or p.get("programme_name") or code,
            "degree": p.get("degree_label") or p.get("degree_level") or "", "parts": items,
            "done": sum(i["status"] == "submitted" for i in need), "total": len(need)})
    # what changed, newest first, each against the version before it
    rows = history(dept_code, year)
    before = {}
    for v in reversed(rows):
        k = (v["stage"], v["programme_code"])
        v["changes"] = describe_changes(v["stage"], before.get(k), v.get("data"))
        before[k] = v.get("data")
        v["title"] = STAGE_BY_KEY.get(v["stage"], {}).get("title", v["stage"])
    last = rows[0] if rows else None
    updates = _unread_updates([dept_code]).get(dept_code)
    comments = db.comments.count_documents({"dept_code": dept_code, "academic_year": year, "status": "open"})
    from .workflow import programme_list
    plist, confirmed = programme_list(sub, dept)
    from .schema import is_fet, strip_degree_tag
    if is_fet(dept):            # B.Tech: shown without "(Honours with Research)"; the saved name stays
        plist = [{**r, "shown_name": strip_degree_tag(r.get("programme_name"))} if r.get("degree") == "UG" else r
                 for r in plist]
    years, current_year = _years_of(dept_code)
    return render_template("admin/department_page.html", dept=dept, submission=sub, board=board,
                           updates=updates, open_comments=comments,
                           done=done, complete=complete,
                           submitted_at=max(x for x in sent if x) if complete else None,
                           updated_at=sub.get("updated_at"), last=last,
                           levels=levels, versions=rows[:60], year=year,
                           years=years, current_year=current_year,
                           plist=plist, plist_confirmed=confirmed, degrees=PROGRAMME_DEGREES,
                           parts=parts)


PROGRAMME_DEGREES = [("UG", "UG"), ("PG", "PG (2 years)"), ("PG-1Yr", "PG (1 year)"), ("PGD", "PG Diploma")]
_PCODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,29}")


def _office_person():
    u = session.get("user") or {}
    name = u.get("name") or u.get("username") or "Office"
    return {"name": f"{name} (Office of Academic Affairs)", "email": u.get("email") or u.get("username") or ""}


@bp.post("/departments/<dept_code>/programmes")
@admin_required
def department_programme_save(dept_code):
    """Add a programme to a department's list for the year, or change one
    (code, name, degree, category, year introduced)."""
    from . import people
    from .workflow import programme_list, save_programme_list
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    year = (request.form.get("year") or "").strip()
    year = year if _YEAR.fullmatch(year) else _year()
    back = redirect(url_for("admin.department_page", dept_code=dept_code, year=year) + "#programmes")
    f = request.form
    was = (f.get("was") or "").strip()
    code = (f.get("programme_code") or "").strip().upper()
    name = " ".join((f.get("programme_name") or "").split())
    degree = f.get("degree") if f.get("degree") in dict(PROGRAMME_DEGREES) else "UG"
    intro = (f.get("year_introduced") or "").strip()
    if not _PCODE.fullmatch(code) or not name:
        flash("A programme needs a code (letters and numbers) and a name.", "error")
        return back
    if intro and not re.fullmatch(r"\d{4}", intro):
        flash("Year introduced is a year, such as 2021.", "error")
        return back
    sub = get_or_create_submission(dept_code, year)
    rows, _ = programme_list(sub, dept)
    codes = {str(r.get("programme_code") or "").strip().upper(): i for i, r in enumerate(rows)}
    if code in codes and code != was.upper():
        flash(f"{code} is already in the list.", "error")
        return back
    if was:
        i = codes.get(was.upper())
        if i is None:
            flash("That programme is no longer in the list.", "error")
            return back
        row = rows[i]
        old_code = str(row.get("programme_code") or "").strip()
        if old_code != code:
            # its Curriculum, Syllabus and Course Revision follow it to the new code
            have = (sub.get("programmes") or {})
            if code in have:
                flash(f"There is already a record under {code}.", "error")
                return back
            if old_code in have:
                db.submissions.update_one({"_id": sub["_id"]},
                                          {"$set": {f"programmes.{code}": have[old_code]},
                                           "$unset": {f"programmes.{old_code}": ""}})
        row.update(programme_code=code, programme_name=name, degree=degree,
                   category=(f.get("category") or "").strip(), year_introduced=intro)
        what = "changed"
    else:
        rows.append({"programme_code": code, "programme_name": name, "degree": degree,
                     "category": (f.get("category") or "").strip(), "year_introduced": intro,
                     "minors": "", "source": "office", "decision": "keep"})
        what = "added"
    data = save_programme_list(dept_code, year, rows)
    people.keep(dept_code, year, "dept_info", None, data, _office_person())
    audit(_actor(), f"programme.{what}", dept_code, {"year": year, "programme": code, "was": was or None})
    flash(f"{code} · {name} {what} for {year.replace('-', '–')}.", "success")
    return back


@bp.post("/departments/<dept_code>/programmes/<programme_code>/run")
@admin_required
def department_programme_run(dept_code, programme_code):
    """Take a programme off the year's list, or put it back. Its record stays."""
    from . import people
    from .workflow import programme_list, save_programme_list
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    year = (request.form.get("year") or "").strip()
    year = year if _YEAR.fullmatch(year) else _year()
    sub = get_or_create_submission(dept_code, year)
    rows, _ = programme_list(sub, dept)
    row = next((r for r in rows if str(r.get("programme_code") or "").strip().upper() == programme_code.upper()), None)
    if row is None:
        abort(404)
    run = request.form.get("run") == "1"
    row["decision"] = "keep" if run else "remove"
    data = save_programme_list(dept_code, year, rows)
    people.keep(dept_code, year, "dept_info", None, data, _office_person())
    audit(_actor(), "programme.run" if run else "programme.removed", dept_code,
          {"year": year, "programme": programme_code})
    flash(f"{programme_code} {'is back on' if run else 'is taken off'} the list for {year.replace('-', '–')}"
          f"{'' if run else ' — its record is kept'}.", "success")
    return redirect(url_for("admin.department_page", dept_code=dept_code, year=year) + "#programmes")


@bp.post("/departments/<dept_code>/edit-as")
@admin_required
def department_act(dept_code):
    """Open the department's own pages for the year, to edit as the Office."""
    db = get_db()
    db.departments.find_one({"dept_code": dept_code}) or abort(404)
    year = (request.form.get("year") or "").strip()
    year = year if _YEAR.fullmatch(year) else _year()
    nxt = request.form.get("next") or ""
    if not re.fullmatch(r"/department/[A-Za-z0-9_/\-]*", nxt):
        nxt = url_for("dept.dashboard")
    session["act_as"] = {"dept_code": dept_code, "year": year}
    audit(_actor(), "department.edit_as", dept_code, {"year": year})
    return redirect(nxt)


@bp.route("/edit-as/stop")
@admin_required
def act_stop():
    """Back from a department's pages to its page in the Office's."""
    a = session.pop("act_as", None) or {}
    if a.get("dept_code"):
        return redirect(url_for("admin.department_page", dept_code=a["dept_code"], year=a.get("year")))
    from .access import home_url
    return redirect(home_url())


NO_FACULTY, NO_SCHOOL = "Faculty not set", "School not set"


def _sum(rows):
    """What a group of departments adds up to."""
    done, total = sum(r["done"] for r in rows), sum(r["total"] for r in rows)
    progs = [p for r in rows for p in r["programmes"]]
    return {"departments": len(rows), "done": done, "total": total,
            "percent": round(done * 100 / total) if total else 0,
            "complete": sum(1 for r in rows if r["state"] == "complete"),
            "untouched": sum(1 for r in rows if r["state"] in ("not_started", "never_in", "no_login")),
            "returned": sum(1 for r in rows if r["returned"]),
            "programmes": len(progs), "prog_done": sum(1 for p in progs if p["complete"]),
            "updates": sum((r.get("updates") or {}).get("count", 0) for r in rows)}


def _faculty_tree(rows):
    """Faculty → school → departments, each level with its totals, in name order."""
    tree = {}
    for r in rows:
        f = (r["dept"].get("faculty") or "").strip() or NO_FACULTY
        sc = (r["dept"].get("school") or "").strip() or NO_SCHOOL
        tree.setdefault(f, {}).setdefault(sc, []).append(r)
    out = []
    for f in sorted(tree, key=lambda x: (x == NO_FACULTY, x.lower())):
        schools = []
        for sc in sorted(tree[f], key=lambda x: (x == NO_SCHOOL, x.lower())):
            depts = sorted(tree[f][sc], key=lambda r: r["dept"].get("dept_name", ""))
            schools.append({"name": sc, "rows": depts, **_sum(depts)})
        every = [r for x in schools for r in x["rows"]]
        out.append({"name": f, "schools": schools, **_sum(every)})
    return out


@bp.route("/faculties")
@admin_required
def faculties():
    """Overview → Faculties: every faculty; click one for its schools, a
    school for its departments and all their data. Each level downloads as
    a ZIP of every department's Excel and Word, folder by folder."""
    db = get_db()
    year = _year()
    pic = _picture(db, year)
    upd = _unread_updates()
    for r in pic["rows"]:
        r["updates"] = upd.get(r["dept"]["dept_code"])
    tree = _faculty_tree(pic["rows"])
    fac_name, school_name = request.args.get("faculty"), request.args.get("school")
    fac = next((f for f in tree if f["name"] == fac_name), None) if fac_name else None
    school = next((x for x in fac["schools"] if x["name"] == school_name), None) if fac and school_name else None
    if (fac_name and not fac) or (school_name and not school):
        flash("That faculty or school has no departments you can see.", "info")
        return redirect(url_for("admin.faculties"))
    return render_template("admin/faculties.html", year=year, tree=tree, fac=fac, school=school,
                           STAGES=STAGES)


def _safe_name(text, limit=90):
    """A name a file or folder can carry on any computer."""
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", str(text or "")).strip(" .")
    return re.sub(r"\s+", " ", text)[:limit].strip() or "Untitled"


@bp.route("/export/group.zip")
@admin_required
def export_group():
    """A faculty or a school as a ZIP: a folder for each school, and in it each
    department's Excel and Word (or only the one asked for, kind=xlsx|docx),
    with a summary sheet for the faculty and for each school."""
    import zipfile
    db = get_db()
    year = _year()
    kind = request.args.get("kind") if request.args.get("kind") in ("xlsx", "docx") else "all"
    want_x, want_w = kind in ("all", "xlsx"), kind in ("all", "docx")
    fac_name, school_name = request.args.get("faculty") or "", request.args.get("school") or ""
    depts = list(db.departments.find({"active": True, **scope_q()}).sort("dept_name", 1))

    def fac_of(d):
        return (d.get("faculty") or "").strip() or NO_FACULTY

    def school_of(d):
        return (d.get("school") or "").strip() or NO_SCHOOL

    depts = [d for d in depts if fac_of(d) == fac_name and (not school_name or school_of(d) == school_name)]
    if not depts:
        abort(404)
    root = _safe_name(school_name or fac_name)
    schools = {}
    for d in depts:
        schools.setdefault(school_of(d), []).append(d)
    buf = io.BytesIO()
    made, failed = 0, []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if want_x:
            z.writestr(f"{root}/{root} - summary.xlsx",
                       institution_excel(year, [d["dept_code"] for d in depts], school_name or fac_name).getvalue())
        for sc in sorted(schools, key=str.lower):
            folder = root if school_name else f"{root}/{_safe_name(sc)}"
            if not school_name and want_x:
                z.writestr(f"{folder}/{_safe_name(sc)} - summary.xlsx",
                           institution_excel(year, [d["dept_code"] for d in schools[sc]], sc).getvalue())
            for d in schools[sc]:
                name = _safe_name(f"{d['dept_code']} - {d.get('dept_name') or ''}")
                links = ShareLinks(d["dept_code"], year)
                try:
                    if want_x:
                        z.writestr(f"{folder}/{name}.xlsx", department_excel(d["dept_code"], year, links).getvalue())
                    if want_w:
                        z.writestr(f"{folder}/{name}.docx", submission_word(d["dept_code"], year, links).getvalue())
                    made += 1
                except Exception as e:           # one department's trouble does not cost the rest
                    current_app.logger.exception("Export of %s failed", d["dept_code"])
                    failed.append(d["dept_code"])
                    z.writestr(f"{folder}/{name} - could not be made.txt",
                               f"The Excel and Word for {d.get('dept_name')} could not be made: {e.__class__.__name__}: {e}\n"
                               "Download them from the department's record, or tell the portal team.\n")
    buf.seek(0)
    audit(_actor(), "export.school" if school_name else "export.faculty", school_name or fac_name,
          {"departments": made, "failed": failed, "kind": kind})
    what = {"all": "", "xlsx": "-Excel", "docx": "-Word"}[kind]
    return send_file(buf, as_attachment=True, mimetype="application/zip",
                     download_name=f"BoS-{root.replace(' ', '-')}{what}-{year}.zip")


@bp.route("/submissions/<dept_code>")
@admin_required
def submission_detail(dept_code):
    db = get_db()
    year = _year()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    sub = get_or_create_submission(dept_code, year)
    # from Department Information once saved, else the catalogue it starts from
    prog_names = {p["programme_code"]: p.get("programme_name") or p["programme_code"]
                  for p in programmes_of(sub, dept)}
    updates = _unread_updates([dept_code]).get(dept_code)
    return render_template("admin/submission_detail.html", dept=dept, submission=sub,
                           prog_names=prog_names, updates=updates,
                           board=stage_board(sub), progress=progress(sub),
                           year=year, STAGE_BY_KEY=STAGE_BY_KEY,
                           documents=_documents(dept_code, sub, year),
                           batches=batches(),
                           summaries=True)


@bp.route("/submissions/<dept_code>/seen", methods=["POST"])
@admin_required
def mark_seen(dept_code):
    """The Office has looked: the department's updates are read, and the red
    tags go until it changes something again."""
    n = get_db().notifications.update_many({"dept_code": dept_code, "read": False},
                                           {"$set": {"read": True, "read_at": now()}}).modified_count
    audit(_actor(), "updates.seen", f"{dept_code}: {n}")
    return redirect(url_for("admin.submission_detail", dept_code=dept_code))


# ---------------------------------------------------------------------------
# a department's uploaded documents: view them, and a short AI summary of each PDF
# ---------------------------------------------------------------------------

def _stored_names(node, out):
    """Every uploaded file still attached somewhere in the submission."""
    if isinstance(node, dict):
        if node.get("stored") and node.get("name"):
            out.append(node["stored"])
        for v in node.values():
            _stored_names(v, out)
    elif isinstance(node, list):
        for v in node:
            _stored_names(v, out)
    return out


def _documents(dept_code, sub, year):
    from .summarise import field_label
    names = list(dict.fromkeys(_stored_names(sub.get("stages", {}), []) +
                               _stored_names(sub.get("programmes", {}), [])))
    if not names:
        return []
    recs = {r["stored_name"]: r for r in get_db().files.find(
        {"dept_code": dept_code, "stored_name": {"$in": names}})}
    groups, order = {}, []
    for n in names:
        r = recs.get(n)
        if not r:
            continue
        # an earlier batch's upload keeps its first stage in its address (app/batch_shift.py)
        stage = STAGE_BY_KEY.get(r.get("stage_now") or r.get("stage"), {})
        t, grp = stage.get("title", r.get("stage", "")), stage.get("group", "")
        title = grp if t and t in grp else " · ".join(x for x in (grp, t) if x)
        if title not in groups:
            groups[title] = []
            order.append(title)
        url = url_for("admin.document", dept_code=dept_code, stored=n)
        is_pdf = r["original_name"].lower().endswith(".pdf")
        groups[title].append({
            "name": r["original_name"], "size": r.get("size"),
            "label": field_label(r.get("stage", ""), r.get("field", "")),
            "url": url, "is_pdf": is_pdf,
            "viewable": is_pdf or r["original_name"].lower().rsplit(".", 1)[-1] in ("png", "jpg", "jpeg", "webp", "gif"),
            "thumb": url + "?thumb=1" if is_pdf else None,
            "summary": r.get("summary"), "summary_by": r.get("summary_by") or "AI",
            "uploaded_at": r.get("uploaded_at"),
            "match": r.get("keyword_match"),
        })
    return [{"title": t, "files": groups[t]} for t in order]


def _file_rec(dept_code, stored):
    from .drive_store import ensure_local
    rec = get_db().files.find_one({"dept_code": dept_code, "stored_name": stored}) or abort(404)
    return rec, ensure_local({**rec, "academic_year": rec.get("academic_year") or _year()})


@bp.route("/documents/<dept_code>/<stored>")
@admin_required
def document(dept_code, stored):
    from pathlib import Path
    from .dept import INLINE_EXT, _thumbnail
    rec, path = _file_rec(dept_code, stored)
    if not path.exists():
        abort(404)
    suffix = Path(rec["original_name"]).suffix.lower()
    if request.args.get("thumb") == "1":
        drawn = _thumbnail(path) if suffix == ".pdf" else None
        if not drawn:
            abort(404)
        return send_file(drawn, mimetype="image/png", max_age=86400)
    inline = request.args.get("inline") == "1" and suffix in INLINE_EXT
    return send_file(path, as_attachment=not inline, download_name=rec["original_name"])


@bp.post("/documents/<dept_code>/<stored>/summary")
@admin_required
def document_summary(dept_code, stored):
    from .summarise import SummaryError, summarise
    rec, path = _file_rec(dept_code, stored)
    try:
        out = summarise(rec, path, refresh=request.args.get("refresh") == "1")
    except SummaryError as e:
        return jsonify({"ok": False, "error": str(e)})
    return jsonify({"ok": True, **out})


@bp.route("/submissions/<dept_code>/<stage_key>/return", methods=["POST"])
@admin_required
def submission_return(dept_code, stage_key):
    note = (request.form.get("note") or "").strip()
    if not note:
        flash("Say what needs correcting before you send a stage back.", "error")
        return redirect(url_for("admin.submission_detail", dept_code=dept_code))
    prog = (request.form.get("programme") or "").strip()
    stage = STAGE_BY_KEY.get(stage_key) or abort(404)
    if stage.get("parent") and prog:
        # one programme's part, on its own
        path = f"programmes.{prog}.{stage_key}"
        get_db().submissions.update_one(
            {"dept_code": dept_code, "academic_year": _year()},
            {"$set": {f"{path}.status": "returned", f"{path}.returned_note": note,
                      f"{path}.returned_by": _actor(), f"{path}.returned_at": now(),
                      "status": "in_progress", "updated_at": now()}})
        target = f"{dept_code}/{prog}/{stage_key}"
    else:
        return_stage(dept_code, _year(), stage_key, note, _actor())
        target = f"{dept_code}/{stage_key}"
    audit(_actor(), "stage.returned", target, {"note": note})
    flash(f"“{stage['title']}”{' (' + prog + ')' if prog else ''} has been sent back for correction.", "info")
    return redirect(url_for("admin.submission_detail", dept_code=dept_code))


@bp.route("/submissions/<dept_code>/review/<stage_key>")
@admin_required
def submission_review(dept_code, stage_key):
    """Everything a department entered in one stage (or one programme's
    part), for the review pop-up: the form's own layout, files pointed at
    the Office's copies, how much is filled and how long it took."""
    from .workflow import stage_timing
    stage = STAGE_BY_KEY.get(stage_key) or abort(404)
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    sub = get_or_create_submission(dept_code, _year())
    prog = request.args.get("programme") or ""
    if prog:
        state = (((sub.get("programmes") or {}).get(prog) or {}).get(stage_key) or {})
        status = state.get("status") or "open"
    else:
        state = (sub.get("stages") or {}).get(stage_key) or {}
        status = compute_status(sub, stage_key)

    def point(node):
        # a file's link becomes the admin's link to the same file
        if isinstance(node, dict):
            if node.get("stored") and node.get("name"):
                node = dict(node)
                node["url"] = url_for("admin.document", dept_code=dept_code, stored=node["stored"])
                return node
            return {k: point(v) for k, v in node.items()}
        if isinstance(node, list):
            return [point(v) for v in node]
        return node

    pname = ""
    if prog:
        pname = next((p.get("programme_name", "") for p in
                      ((sub.get("stages") or {}).get("dept_info", {}).get("data", {}) or {}).get("programmes_offered", [])
                      if p.get("programme_code") == prog), "") or prog
    return jsonify({
        "stage": {"key": stage_key, "title": stage.get("title"), "sections": stage.get("sections", [])},
        "data": point(state.get("data") or {}),
        "status": status,
        "timing": stage_timing(state),
        "summary": state.get("summary") or {},
        "returned_note": state.get("returned_note") or "",
        "dept_name": dept.get("dept_name", dept_code), "dept_code": dept_code,
        "comment_url": url_for("admin.comment_add") if allows(current_user(), "comments", "edit") else "",
        "comments": [{"text": c["text"], "at": to_ist(c["at"]).strftime("%d %b %Y"), "status": c.get("status"),
                      "reply": c.get("reply", "")}
                     for c in db.comments.find({"dept_code": dept_code, "academic_year": _year(),
                                                "stage": stage_key, "programme_code": prog}).sort("at", -1)],
        "programme": prog, "programme_name": pname,
        "return_url": url_for("admin.submission_return", dept_code=dept_code, stage_key=stage_key)
        if allows(current_user(), "overview", "edit") else "",
        "unlock_url": url_for("admin.submission_unlock", dept_code=dept_code, stage_key=stage_key)
        if allows(current_user(), "overview", "edit") else "",
        # "Train" beside each file: its words, to add to its box's keywords
        "train_url": url_for("admin.keywords_train") if allows(current_user(), "settings", "edit") else "",
        "train_add_url": url_for("admin.keywords_add") if allows(current_user(), "settings", "edit") else "",
    })


@bp.route("/submissions/<dept_code>/<stage_key>/unlock", methods=["POST"])
@admin_required
def submission_unlock(dept_code, stage_key):
    unlock_stage(dept_code, _year(), stage_key, _actor())
    audit(_actor(), "stage.unlocked", f"{dept_code}/{stage_key}")
    flash(f"“{STAGE_BY_KEY[stage_key]['title']}” has been opened for this department.", "info")
    return redirect(url_for("admin.submission_detail", dept_code=dept_code))


# ---------------------------------------------------------------------------
# rule configuration
# ---------------------------------------------------------------------------

@bp.route("/rules", methods=["GET", "POST"])
@admin_required
def rules():
    db = get_db()
    doc = rules_doc()

    if request.method == "POST":
        table = []
        for row in doc.get("table2", U.DEFAULT_TABLE_2):
            key = row["key"]
            new = {"sl": row["sl"], "key": key, "label": row["label"]}
            for track in ("ug3", "ug4"):
                def val(suffix):
                    raw = request.form.get(f"{key}.{track}.{suffix}", "").strip()
                    return int(raw) if raw.isdigit() else None
                new[track] = {
                    "min": val("min") or 0,
                    "max": val("max"),
                    "applicable": request.form.get(f"{key}.{track}.applicable") == "on",
                }
            table.append(new)

        totals = {
            "ug3": int(request.form.get("total.ug3") or U.DEFAULT_TOTALS["ug3"]),
            "ug4": int(request.form.get("total.ug4") or U.DEFAULT_TOTALS["ug4"]),
        }
        other = dict(doc.get("other") or U.DEFAULT_OTHER_RULES)
        for k in ("marks_per_credit", "max_credits_per_course", "meeting_notice_days",
                  "revision_benchmark_threshold"):
            raw = request.form.get(f"other.{k}", "").strip()
            if raw.isdigit():
                other[k] = int(raw)

        db.rules.update_one({"_id": "ugc"},
                            {"$set": {"table2": table, "totals": totals, "other": other,
                                      "updated_at": now(), "updated_by": _actor()}})
        forget_cached()
        audit(_actor(), "rules.updated")
        flash("The credit rules have been updated. They apply to every validation from now on.",
              "success")
        return redirect(url_for("admin.rules"))

    return render_template("admin/rules.html", doc=doc, tracks=U.TRACKS,
                           defaults=U.DEFAULT_TABLE_2, in_lieu=U.IN_LIEU_RULE)


@bp.route("/rules/reset", methods=["POST"])
@admin_required
def rules_reset():
    get_db().rules.update_one({"_id": "ugc"},
                              {"$set": {"table2": U.DEFAULT_TABLE_2,
                                        "totals": U.DEFAULT_TOTALS,
                                        "other": U.DEFAULT_OTHER_RULES,
                                        "updated_at": now(), "updated_by": _actor()}})
    forget_cached()
    audit(_actor(), "rules.reset")
    flash("Credit rules restored to the published UGC Table 2 values.", "success")
    return redirect(url_for("admin.rules"))


# ---------------------------------------------------------------------------
# settings, audit, exports
# ---------------------------------------------------------------------------

@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def app_settings():
    db = get_db()
    if request.method == "POST":
        from .db import settings as _s
        fields = {"academic_year": (request.form.get("academic_year") or "").strip(),
                  "submissions_open": request.form.get("submissions_open") == "on",
                  "banner": (request.form.get("banner") or "").strip(),
                  "updated_at": now()}
        if "clarity_id" in request.form:
            cid = (request.form.get("clarity_id") or "").strip()
            if cid and not re.fullmatch(r"[a-z0-9]{6,20}", cid):
                flash("The Microsoft Clarity project ID is letters and numbers only, as Clarity shows it "
                      "(e.g. k3x9q2abcd). Nothing was saved.", "error")
                return redirect(url_for("admin.app_settings"))
            fields["clarity_id"] = cid
        # the batches: the current one, and the earlier ones whose syllabi
        # departments keep — "2024-2025", one per line (or comma-separated)
        if "current_batch" in request.form:
            from .schema import batch_start
            bad = []
            cur = batch_start(request.form.get("current_batch"))
            if not cur or not 2010 <= cur <= 2040:
                bad.append(request.form.get("current_batch") or "(empty)")
            else:
                fields["current_batch"] = f"{cur}-{cur + 1}"
            years = []
            for raw in re.split(r"[,\n]+", request.form.get("existing_batches") or ""):
                if not raw.strip():
                    continue
                y = batch_start(raw)
                if not y or not 2010 <= y <= 2040:
                    bad.append(raw.strip())
                elif y != cur and f"{y}-{y + 1}" not in years:
                    years.append(f"{y}-{y + 1}")
            fields["existing_batches"] = sorted(years)
            # the semesters each earlier batch uploads (5 and 6, 3 and 4 …)
            chosen = dict(_s().get("batch_semesters") or {})
            for b in batches()["existing"]:
                if f"sems_{b['start']}_shown" in request.form:
                    chosen[str(b["start"])] = sorted({int(n) for n in request.form.getlist(f"sems_{b['start']}")
                                                      if n.isdigit() and 1 <= int(n) <= 10})
            fields["batch_semesters"] = chosen
            if bad:
                flash("Not a batch year (use the form 2024-2025, from 2010 to 2040): "
                      + ", ".join(bad), "error")
                return redirect(url_for("admin.app_settings"))
        db.settings.update_one({"_id": "app"}, {"$set": fields})
        forget_cached()
        audit(_actor(), "settings.updated")
        flash("Settings saved.", "success")
        return redirect(url_for("admin.app_settings"))
    from .db import settings as s
    from .access import is_full, summary
    from .team import KOCHI, kochi_login
    kochi = kochi_login() if is_full(current_user()) else None
    if kochi:
        kochi["summary"] = summary(kochi)
    return render_template("admin/settings.html", settings=s(), batches=batches(),
                           stage_count=len(STAGES), kochi=kochi, kochi_default=KOCHI,
                           choices=_dept_choices() if is_full(current_user()) else [])


@bp.post("/settings/next-batch")
@admin_required
def next_batch():
    """Start the next batch at any time: the current batch (2027–2028) becomes
    an earlier batch and the next year (2028–2029) the current one. Each
    programme's current-batch syllabus moves, as it is, under that earlier
    batch, and the current batch starts empty."""
    from .db import settings as _s
    from .schema import batch_key, batch_label, batch_start
    db = get_db()
    b = batches()
    cur = batch_start(b["current"])
    # the form names the batch it was shown, so a second click does nothing
    if not cur or batch_start(request.form.get("from")) != cur:
        flash("The batches have already changed. Nothing was moved.", "info")
        return redirect(url_for("admin.app_settings"))
    new = cur + 1
    if new > 2040:
        flash("Batches go up to 2040–2041.", "error")
        return redirect(url_for("admin.app_settings"))
    old_key = batch_key(cur)
    moved = kept = 0
    for sub in db.submissions.find({"programmes": {"$exists": True}}, {"programmes": 1}):
        sets, unsets = {}, {}
        for code, parts in (sub.get("programmes") or {}).items():
            st = (parts or {}).get("prog_syllabus")
            if not st:
                continue
            if ((parts or {}).get(old_key) or {}).get("data"):
                kept += 1          # that earlier batch is already filled: leave both as they are
                continue
            sets[f"programmes.{code}.{old_key}"] = st
            unsets[f"programmes.{code}.prog_syllabus"] = ""
            moved += 1
        if sets:
            db.submissions.update_one({"_id": sub["_id"]}, {"$set": sets, "$unset": unsets})
    earlier = sorted({f"{y}-{y + 1}" for y in [batch_start(x["label"]) for x in b["existing"]] + [cur] if y})
    db.settings.update_one({"_id": "app"}, {"$set": {"current_batch": f"{new}-{new + 1}",
                                                     "existing_batches": earlier, "updated_at": now()}},
                           upsert=True)
    forget_cached()
    audit(_actor(), "batch.next", detail={"from": batch_label(cur), "to": batch_label(new),
                                          "moved": moved, "kept": kept})
    flash(f"The current batch is now {batch_label(new)}. Batch of {batch_label(cur)} is an earlier batch, "
          f"with {moved} programme syllabus(es) moved to it as they were."
          + (f" {kept} programme(s) already had a {batch_label(cur)} syllabus, so theirs were left in place." if kept else ""),
          "success")
    return redirect(url_for("admin.app_settings"))


@bp.route("/storage")
@admin_required
def storage():
    """Where the portal keeps what — MongoDB, Google Drive, the server — and how much."""
    from .storage_report import report, size
    return render_template("admin/storage.html", r=report(refresh=request.args.get("refresh") == "1"),
                           size=size)


@bp.route("/audit")
@admin_required
def audit_log():
    entries = list(get_db().audit.find().sort("at", -1).limit(300))
    return render_template("admin/audit.html", entries=entries)


@bp.route("/export/institution.xlsx")
@admin_required
def export_institution():
    buf = institution_excel(_year(), view_scope())
    audit(_actor(), "export.institution")
    return send_file(buf, as_attachment=True,
                     download_name=f"BoS-Repository-{_year()}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.route("/export/<dept_code>.xlsx")
@admin_required
def export_department(dept_code):
    buf = department_excel(dept_code, _year(), ShareLinks(dept_code, _year()))
    audit(_actor(), "export.department", dept_code)
    return send_file(buf, as_attachment=True,
                     download_name=f"BoS-{dept_code}-{_year()}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.route("/export/<dept_code>.zip")
@admin_required
def export_department_both(dept_code):
    """The department's Excel and Word report together, in one ZIP — with
    every programme's Curriculum, Syllabus and Course Revision, the current
    batch's and each earlier batch's."""
    import zipfile

    from .docgen import programme_files
    from .workflow import programmes_of
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    year = _year()
    sub = db.submissions.find_one({"dept_code": dept_code, "academic_year": year}) or {}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"BoS-{dept_code}-{year}.xlsx", department_excel(dept_code, year, ShareLinks(dept_code, year)).getvalue())
        z.writestr(f"BoS-Report-{dept_code}-{year}.docx", submission_word(dept_code, year, ShareLinks(dept_code, year)).getvalue())
        # each programme: the current batch and every earlier batch, Curriculum, Syllabus, Course Revision
        for p in programmes_of(sub, dept):
            for path, data in programme_files(db, dept_code, year, p["programme_code"]) or []:
                z.writestr(f"Programmes/{path}", data)
    buf.seek(0)
    audit(_actor(), "export.department", dept_code, {"kind": "both"})
    return send_file(buf, as_attachment=True, download_name=f"BoS-{dept_code}-{year}.zip", mimetype="application/zip")


@bp.route("/report/<dept_code>/<programme_code>")
@admin_required
def programme_report(dept_code, programme_code):
    """One programme's whole record as a page to read or print."""
    from .report import programme_context
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    ctx = programme_context(db, dept, _year(), programme_code, AdminLinks(dept_code, _year())) or abort(404)
    return render_template("admin/programme_report.html", **ctx,
                           zip_url=url_for("admin.programme_report_zip", dept_code=dept_code,
                                           programme_code=ctx["programme"]["programme_code"]))


@bp.route("/report/<dept_code>/<programme_code>/report.zip")
@admin_required
def programme_report_zip(dept_code, programme_code):
    """One programme's whole record in one ZIP: the current batch and each
    earlier batch, each with its Curriculum, Syllabus and Course Revision."""
    from .docgen import programme_zip
    out = programme_zip(get_db(), dept_code, _year(), programme_code) or abort(404)
    audit(_actor(), "export.programme", f"{dept_code}/{programme_code}")
    return send_file(out[0], as_attachment=True, download_name=out[1], mimetype="application/zip")


@bp.route("/export/<dept_code>/preview/<kind>")
@admin_required
def export_preview(dept_code, kind):
    """The Excel or Word download, shown in a browser tab: every sheet as a
    tab of its own, with the download beside it."""
    from .share import _docx_blocks, _xlsx_sheets
    dept = get_db().departments.find_one({"dept_code": dept_code}) or abort(404)
    links = ShareLinks(dept_code, _year())
    if kind == "xlsx":
        buf, body = department_excel(dept_code, _year(), links), None
        body = _xlsx_sheets(buf, max_rows=3000, max_cols=12)
        name, url = f"BoS-{dept_code}-{_year()}.xlsx", url_for("admin.export_department", dept_code=dept_code)
    elif kind == "docx":
        buf = submission_word(dept_code, _year(), links)
        body = _docx_blocks(buf)
        name, url = f"BoS-Report-{dept_code}-{_year()}.docx", url_for("admin.export_department_word",
                                                                      dept_code=dept_code)
    else:
        abort(404)
    rec = {"original_name": name, "dept_code": dept_code, "academic_year": _year(),
           "size": len(buf.getvalue())}
    return render_template("share/doc.html", rec=rec, dept=dept, kind=kind, body=body,
                           file_url=url, download_url=url, hide_chrome=True)


@bp.post("/departments/<dept_code>/wipe")
@admin_required
def wipe_department(dept_code):
    """Delete everything the department has entered and uploaded — every year,
    every stage, every file — keeping the department and its login."""
    import shutil
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    if (request.form.get("confirm") or "").strip().upper() != dept_code.upper():
        flash(f"Type the department code {dept_code} to confirm. Nothing was deleted.", "error")
        return redirect(_back_to(dept_code))
    from .drive_store import trash_later
    trash_later([r.get("drive_id") for r in db.files.find({"dept_code": dept_code}, {"drive_id": 1})])
    counts = {}
    for col in ("submissions", "files", "comments", "notifications", "versions"):
        counts[col] = db[col].delete_many({"dept_code": dept_code}).deleted_count
    root = current_app.config["UPLOAD_ROOT"]
    for year_dir in (root.iterdir() if root.is_dir() else []):
        folder = year_dir / dept_code
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
    audit(_actor(), "department.wiped", dept_code, counts)
    flash(f"All of {dept['dept_name']}'s data is deleted: {counts['submissions']} record(s), "
          f"{counts['files']} file(s). The department and its login are kept.", "success")
    return redirect(_back_to(dept_code))


def _back_to(dept_code):
    """Back to the department page it was asked from (More), else the full detail."""
    if request.form.get("back") == "page":
        return url_for("admin.department_page", dept_code=dept_code)
    return url_for("admin.submission_detail", dept_code=dept_code)


@bp.post("/departments/<dept_code>/delete")
@admin_required
def department_delete(dept_code):
    """Remove the department itself: its record, its login, and everything it
    entered and uploaded. Asks for the code to be typed."""
    import shutil
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    if (request.form.get("confirm") or "").strip().upper() != dept_code.upper():
        flash(f"Type the department code {dept_code} to confirm. Nothing was deleted.", "error")
        return redirect(_back_to(dept_code))
    from .drive_store import trash_later
    trash_later([r.get("drive_id") for r in db.files.find({"dept_code": dept_code}, {"drive_id": 1})])
    counts = {col: db[col].delete_many({"dept_code": dept_code}).deleted_count
              for col in ("submissions", "files", "comments", "notifications", "versions")}
    counts["logins"] = db.users.delete_many({"dept_code": dept_code, "role": "department"}).deleted_count
    db.departments.delete_one({"_id": dept["_id"]})
    root = current_app.config["UPLOAD_ROOT"]
    for year_dir in (root.iterdir() if root.is_dir() else []):
        folder = year_dir / dept_code
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
    audit(_actor(), "department.deleted", dept_code, counts)
    flash(f"{dept['dept_name']} is deleted, with its login and all its data.", "success")
    return redirect(url_for("admin.overview_departments"))


@bp.route("/report/<dept_code>/<programme_code>/<kind>.docx")
@admin_required
def programme_docx(dept_code, programme_code, kind):
    """The programme's Curriculum ("c") or Syllabus ("s") in the Office's templates."""
    from .share import DOCX, generated_docx
    if kind not in ("c", "s", "v"):
        abort(404)
    out = generated_docx(kind, dept_code, programme_code, _year()) or abort(404)
    return send_file(out[0], as_attachment=True, download_name=out[1], mimetype=DOCX)


@bp.route("/export/<dept_code>.docx")
@admin_required
def export_department_word(dept_code):
    buf = submission_word(dept_code, _year(), ShareLinks(dept_code, _year()))
    audit(_actor(), "export.word", dept_code)
    return send_file(buf, as_attachment=True,
                     download_name=f"BoS-Report-{dept_code}-{_year()}.docx",
                     mimetype="application/vnd.openxmlformats-officedocument."
                              "wordprocessingml.document")


# ---------------------------------------------------------------------------
# updates: what departments changed, as it happens
# ---------------------------------------------------------------------------

def _updates_query(args):
    q = scope_q()
    if args.get("dept"):
        q["dept_code"] = args["dept"]
    if args.get("event"):
        q["event"] = args["event"]
    if args.get("show") == "unread":
        q["read"] = False
    return q


@bp.route("/updates")
@admin_required
def updates():
    from .notify import EVENTS
    db = get_db()
    q = _updates_query(request.args)
    items = list(db.notifications.find(q).sort("at", -1).limit(300))
    days, order = {}, []
    for n in items:
        d = to_ist(n["at"]).strftime("%A, %d %B %Y")
        if d not in days:
            days[d] = []
            order.append(d)
        days[d].append(n)
    depts = sorted({(n["dept_code"], n.get("dept_name", "")) for n in
                    db.notifications.find(scope_q(), {"dept_code": 1, "dept_name": 1})}, key=lambda x: x[1])
    counts = {k: db.notifications.count_documents({"event": k, **scope_q()}) for k in EVENTS}
    return render_template("admin/updates.html", days=[(d, days[d]) for d in order],
                           events=EVENTS, depts=depts, counts=counts, args=request.args,
                           unread=db.notifications.count_documents({"read": False, **scope_q()}),
                           total=db.notifications.count_documents(scope_q()))


@bp.post("/updates/read")
@admin_required
def updates_read():
    from bson import ObjectId
    db = get_db()
    one = request.form.get("id")
    if one:
        try:
            db.notifications.update_one({"_id": ObjectId(one), **scope_q()}, {"$set": {"read": True}})
        except Exception:
            abort(400)
    else:
        db.notifications.update_many({"read": False, **scope_q()}, {"$set": {"read": True}})
    if request.accept_mimetypes.best == "application/json" or request.is_json:
        return jsonify({"ok": True})
    return redirect(request.referrer or url_for("admin.updates"))


@bp.route("/updates.json")
@admin_required
def updates_json():
    """For the bell: how many are unread, and any newer than `after`."""
    db = get_db()
    q = {"read": False, **scope_q()}
    after = request.args.get("after")
    items = []
    if after:
        try:
            since = datetime.fromisoformat(after)
            items = [{"id": str(n["_id"]), "text": n["text"], "event": n["event"],
                      "at": n["at"].isoformat(),
                      "link": url_for("admin.submission_detail", dept_code=n["dept_code"])}
                     for n in db.notifications.find({"at": {"$gt": since}, **scope_q()}).sort("at", 1).limit(5)]
        except ValueError:
            pass
    return jsonify({"unread": db.notifications.count_documents(q), "items": items,
                    "now": now().isoformat()})


# ---------------------------------------------------------------------------
# connectors: where updates are sent
# ---------------------------------------------------------------------------

def _connector_form(f):
    from .notify import EVENTS, KINDS
    kind = f.get("kind")
    if kind not in KINDS:
        return None, "Choose what kind of connector this is."
    target = (f.get("target") or "").strip()
    if kind == "email":
        emails = [e.strip() for e in target.replace(";", ",").split(",") if e.strip()]
        if not emails or not all(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", e) for e in emails):
            return None, "Give one or more email addresses, separated by commas."
        target = ", ".join(emails)
    elif not target.startswith("https://"):
        return None, "The webhook address must start with https://"
    events = [e for e in f.getlist("events") if e in EVENTS]
    if not events:
        return None, "Choose at least one kind of update to send."
    return {"kind": kind, "name": (f.get("name") or KINDS[kind]).strip()[:80], "target": target,
            "events": events, "departments": (f.get("departments") or "").strip()[:400],
            "active": True}, None


def _mask(c):
    if c["kind"] == "email":
        return c["target"]
    t = c["target"]
    return t[:28] + "…" + t[-4:] if len(t) > 40 else t


@bp.route("/connectors", methods=["GET", "POST"])
@admin_required
def connectors():
    from .notify import EVENTS, KINDS, smtp_ready
    db = get_db()
    if request.method == "POST":
        doc, err = _connector_form(request.form)
        if err:
            flash(err, "error")
        else:
            doc.update(created_at=now(), sent=0, failed=0)
            db.connectors.insert_one(doc)
            audit(_actor(), "connector.added", doc["kind"], {"name": doc["name"]})
            flash(f"{doc['name']} connected. Use “Send test” to check it.", "success")
        return redirect(url_for("admin.connectors"))
    items = list(db.connectors.find().sort("created_at", 1))
    for c in items:
        c["shown"] = _mask(c)
    return render_template("admin/connectors.html", items=items, kinds=KINDS, events=EVENTS,
                           smtp=smtp_ready())


def _connector(cid):
    from bson import ObjectId
    try:
        c = get_db().connectors.find_one({"_id": ObjectId(cid)})
    except Exception:
        c = None
    if not c:
        abort(404)
    return c


@bp.post("/connectors/<cid>/toggle")
@admin_required
def connector_toggle(cid):
    c = _connector(cid)
    get_db().connectors.update_one({"_id": c["_id"]}, {"$set": {"active": not c.get("active")}})
    audit(_actor(), "connector." + ("paused" if c.get("active") else "resumed"), c["kind"])
    return redirect(url_for("admin.connectors"))


@bp.post("/connectors/<cid>/delete")
@admin_required
def connector_delete(cid):
    c = _connector(cid)
    get_db().connectors.delete_one({"_id": c["_id"]})
    audit(_actor(), "connector.removed", c["kind"], {"name": c.get("name")})
    flash(f"{c.get('name')} removed.", "success")
    return redirect(url_for("admin.connectors"))


@bp.post("/connectors/<cid>/test")
@admin_required
def connector_test(cid):
    from .notify import send_one, test_note
    c = _connector(cid)
    ok, words = send_one(c, test_note())
    get_db().connectors.update_one({"_id": c["_id"]}, {
        "$set": {"last_at": now(), "last_ok": ok, "last_status": "Test: " + words}})
    flash(f"Test sent to {c.get('name')}." if ok else f"{c.get('name')}: the test failed — {words}",
          "success" if ok else "error")
    return redirect(url_for("admin.connectors"))


# ---------------------------------------------------------------------------
# keywords: what each upload box is checked for
# ---------------------------------------------------------------------------

@bp.route("/keywords", methods=["GET", "POST"])
@admin_required
def keywords():
    from .keyword_match import default_keywords, overrides, upload_boxes
    db = get_db()
    boxes = upload_boxes()
    if request.method == "POST":
        mine = {}
        for b in boxes:
            raw = request.form.get("kw_" + b["field"], "")
            words = list(dict.fromkeys(w.strip() for w in re.split(r"[,\n]+", raw) if w.strip()))[:30]
            if words and words != default_keywords(b["field"], b["label"]):
                mine[b["field"]] = words
        # a mandatory box switched off: departments may leave it empty and still submit
        optional = [b["field"] for b in boxes if b["required"] and not request.form.get("mand_" + b["field"])]
        db.settings.update_one({"_id": "app"}, {"$set": {"keywords": mine, "optional_uploads": optional}},
                               upsert=True)
        forget_cached()
        audit(_actor(), "keywords.updated", detail={"boxes": len(mine), "not_mandatory": optional})
        flash("Saved. Keywords apply to the next upload — use “Check all files again” for the ones "
              "already in. A box made not mandatory can be left empty from now on.", "success")
        return redirect(url_for("admin.keywords"))

    mine = overrides()
    from .keyword_match import optional_uploads
    off = optional_uploads()
    for b in boxes:
        b["mandatory"] = b["required"] and b["field"] not in off
        b["default"] = default_keywords(b["field"], b["label"])
        b["words"] = mine.get(b["field"]) or b["default"]
        b["custom"] = b["field"] in mine
        stats = {"match": 0, "weak": 0, "miss": 0, "unread": 0}
        for r in db.files.find({"field": b["field"], "academic_year": _year()}, {"keyword_match": 1}):
            s = (r.get("keyword_match") or {}).get("status")
            if s in stats:
                stats[s] += 1
        b["stats"] = stats

    status = request.args.get("status", "")
    from .keyword_match import pdf_reader_ok
    pdf_ok = pdf_reader_ok()
    q = {"academic_year": _year(), "keyword_match": {"$exists": True}, **scope_q()}
    if status:
        q["keyword_match.status"] = status
    names = {d["dept_code"]: d.get("dept_name", "") for d in db.departments.find({}, {"dept_code": 1, "dept_name": 1})}
    files = []
    for r in db.files.find(q).sort("uploaded_at", -1).limit(400):
        files.append({"dept_code": r["dept_code"], "dept_name": names.get(r["dept_code"], r["dept_code"]),
                      "name": r["original_name"], "field": r.get("field"),
                      "match": r.get("keyword_match") or {}, "at": r.get("uploaded_at"),
                      "url": url_for("admin.document", dept_code=r["dept_code"], stored=r["stored_name"])})
    totals = {k: db.files.count_documents({"academic_year": _year(), "keyword_match.status": k})
              for k in ("match", "weak", "miss", "unread")}
    unchecked = db.files.count_documents({"academic_year": _year(), "keyword_match": {"$exists": False}})
    return render_template("admin/keywords.html", boxes=boxes, files=files, totals=totals,
                           status=status, unchecked=unchecked, pdf_ok=pdf_ok)


@bp.post("/keywords/reset")
@admin_required
def keywords_reset():
    get_db().settings.update_one({"_id": "app"}, {"$set": {"keywords": {}}}, upsert=True)
    forget_cached()
    audit(_actor(), "keywords.reset")
    flash("Every box is back to its standard keywords.", "success")
    return redirect(url_for("admin.keywords"))


@bp.post("/keywords/recheck")
@admin_required
def keywords_recheck():
    """Run the check again on every file this year — for files uploaded
    before the check existed, or after the keywords changed."""
    from .keyword_match import check
    from .summarise import field_label
    db = get_db()
    from .drive_store import ensure_local
    done = gone = 0
    for r in db.files.find({"academic_year": _year()}):
        path = ensure_local({**r, "academic_year": r.get("academic_year") or _year()})
        if not path.exists():
            gone += 1
            continue
        m = check(path, r.get("field", ""), field_label(r.get("stage", ""), r.get("field", "")))
        db.files.update_one({"_id": r["_id"]}, {"$set": {"keyword_match": m}})
        done += 1
    audit(_actor(), "keywords.rechecked", detail={"files": done})
    flash(f"Checked {done} file{'s' if done != 1 else ''} again"
          + (f"; {gone} no longer on the server." if gone else "."), "success")
    return redirect(url_for("admin.keywords"))


@bp.post("/keywords/train")
@admin_required
def keywords_train():
    """Train on one department's file: the words it carries that its upload
    box's keywords do not have yet, for the Office to approve."""
    from .drive_store import ensure_local
    from .keyword_match import default_keywords, overrides, read_text, suggest, why_unread
    from .summarise import field_label
    j = request.get_json(silent=True) or {}
    db = get_db()
    rec = db.files.find_one({"dept_code": str(j.get("dept_code") or ""), "stored_name": str(j.get("stored") or "")})
    if not rec or not rec.get("field"):
        return jsonify({"ok": False, "error": "This file is not on record."}), 404
    field = rec["field"]
    label = field_label(rec.get("stage", ""), field)
    current = overrides().get(field) or default_keywords(field, label)
    path = ensure_local({**rec, "academic_year": rec.get("academic_year") or _year()})
    text = read_text(path) if path.exists() else None
    out = {"ok": True, "field": field, "label": label, "current": current,
           "found": ((rec.get("keyword_match") or {}).get("found") or [])}
    if text is None:
        return jsonify({**out, "unread": True, "why": why_unread(path) if path.exists() else "missing",
                        "suggestions": []})
    return jsonify({**out, "unread": False, "suggestions": suggest(text, current)})


@bp.post("/keywords/add")
@admin_required
def keywords_add():
    """Add the approved words to an upload box's keywords, and check the file
    they came from again."""
    from .drive_store import ensure_local
    from .keyword_match import add_keywords, check, default_keywords, overrides, upload_boxes
    from .summarise import field_label
    j = request.get_json(silent=True) or {}
    field = str(j.get("field") or "")
    box = next((b for b in upload_boxes() if b["field"] == field), None)
    words = [str(w) for w in (j.get("words") or []) if str(w).strip()][:20]
    if not box or not words:
        return jsonify({"ok": False, "error": "Choose at least one keyword."}), 400
    db = get_db()
    current = overrides().get(field) or default_keywords(field, box["label"])
    new = add_keywords(current, words)
    added = new[len(current):]
    db.settings.update_one({"_id": "app"}, {"$set": {f"keywords.{field}": new}}, upsert=True)
    forget_cached()
    audit(_actor(), "keywords.trained", detail={"field": field, "added": added,
                                                "from": f"{j.get('dept_code', '')}/{j.get('stored', '')}"})
    # the file it came from, checked with the new list
    match = None
    rec = db.files.find_one({"dept_code": str(j.get("dept_code") or ""), "stored_name": str(j.get("stored") or "")})
    if rec:
        path = ensure_local({**rec, "academic_year": rec.get("academic_year") or _year()})
        if path.exists():
            match = check(path, field, field_label(rec.get("stage", ""), field))
            db.files.update_one({"_id": rec["_id"]}, {"$set": {"keyword_match": match}})
    return jsonify({"ok": True, "added": added, "keywords": new, "match": match})


# ---------------------------------------------------------------------------
# the demo department
# ---------------------------------------------------------------------------

@bp.post("/demo-department")
@admin_required
def demo_department():
    from . import demo_dept
    from .db import settings as _ds
    if not current_app.config.get("TESTING"):
        abort(404)                    # the live portal has the test login instead
    if _ds().get("demo_hidden"):
        flash("The demo tools are hidden (Settings › Launch tools).", "info")
        return redirect(url_for("admin.departments"))
    try:
        user, pw = demo_dept.create(_year(), current_app.config["UPLOAD_ROOT"], actor=_actor())
    except Exception as e:                       # say why, rather than a bare 500
        current_app.logger.exception("Could not make the demo department")
        flash(f"The demo department could not be made — {e.__class__.__name__}: {e}"[:400], "error")
        return redirect(url_for("admin.departments"))
    audit(_actor(), "demo.created", demo_dept.CODE)
    flash(f"{demo_dept.NAME} is ready. Username {user}, password {pw} — sign in as it "
          "(in a private window) and press “Fill everything with sample data”.", "success")
    return redirect(url_for("admin.departments"))


@bp.post("/demo-department/remove")
@admin_required
def demo_department_remove():
    from . import demo_dept
    demo_dept.remove()
    audit(_actor(), "demo.removed", demo_dept.CODE)
    flash(f"{demo_dept.NAME} removed.", "success")
    return redirect(url_for("admin.departments"))


# ---------------------------------------------------------------------------
# analysis sheets: every department, stage by stage, programme by programme,
# document by document — and comments asking for a change
# ---------------------------------------------------------------------------

BOS_DOCS = [("pre_bos", "pre_bos_files", "diac_signed", "DIAC"), ("pre_bos", "pre_bos_files", "dpac_signed", "DPAC"),
            ("bos_documents", "bos_files", "bos_composition", "BoS composition"),
            ("bos_documents", "bos_files", "external_profiles", "Expert profiles"),
            ("bos_documents", "bos_files", "minutes", "MoM"),
            ("bos_documents", "bos_files", "geotagged_photos", "Photos"),
            ("bos_documents", "bos_files", "attendance", "Attendance"),
            ("bos_documents", "bos_files", "vision_mission", "Vision-Mission"),
            ("bos_documents", "bos_files", "feedback_curriculum", "Feedback"),
            ("bos_documents", "bos_files", "feedback_new_programme", "Feedback (new)")]


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _doc_state(val):
    """One upload box, in a word: '' (nothing), ok, warn or bad, and why."""
    vals = [v for v in (val if isinstance(val, list) else [val]) if isinstance(v, dict) and v.get("name")]
    if not vals:
        return "", ""
    why = []
    worst = "ok"
    for v in vals:
        m = v.get("match") or {}
        t = m.get("template") or {}
        if t and (t.get("blank") or t.get("half") or t.get("placeholders")):
            worst = "bad"
            why.append("blank: " + ", ".join(t.get("blank") or t.get("half") or ["Words only"]))
        elif m.get("looks_like"):
            worst = "bad"
            why.append("looks like " + m["looks_like"])
        elif m.get("status") == "miss":
            worst = "bad" if worst != "bad" else worst
            why.append("keywords do not match")
        elif m.get("status") == "weak" and worst == "ok":
            worst = "warn"
            why.append("few keywords")
    return worst, "; ".join(why) or f"{len(vals)} file{'s' if len(vals) != 1 else ''}"


def analysis_sheets(year):
    from .workflow import programme_stage_state, programmes_of, stage_timing
    db = get_db()
    depts = list(db.departments.find({"active": True, **scope_q()}).sort("dept_name", 1))
    subs = {s["dept_code"]: s for s in db.submissions.find({"academic_year": year, **scope_q()})}
    open_comments = {}
    for c in db.comments.find({"academic_year": year, "status": "open", **scope_q()}):
        open_comments[c["dept_code"]] = open_comments.get(c["dept_code"], 0) + 1
    from .sos import no_credit
    stages, progs, docs = [], [], []
    for d in depts:
        sub = subs.get(d["dept_code"]) or {"stages": {}, "programmes": {}}
        row = {"dept": d, "cells": [], "comments": open_comments.get(d["dept_code"], 0)}
        for s in STAGES:
            st = (sub.get("stages") or {}).get(s["key"]) or {}
            row["cells"].append({"key": s["key"], "title": s["title"],
                                 "status": compute_status(sub, s["key"]) if sub.get("_id") else "open",
                                 "timing": stage_timing(st)})
        stages.append(row)
        for p in programmes_of(sub, d) if sub.get("_id") else []:
            code = p["programme_code"]
            part = lambda k: programme_stage_state(sub, code, k)
            cur = (part("prog_curriculum").get("data") or {})
            rows = [r for r in (cur.get("semester_structure") or []) if isinstance(r, dict)]
            syl = (part("prog_syllabus").get("data") or {}).get("courses") or []
            rev = [r for r in ((part("prog_revision").get("data") or {}).get("courses") or []) if isinstance(r, dict)]
            changes = [_num(r.get("avg_change")) for r in rev if r.get("avg_change") not in (None, "")]
            progs.append({"dept": d, "code": code, "name": p.get("programme_name") or code,
                          "degree": (cur.get("details") or {}).get("degree_level") or p.get("degree", ""),
                          "courses": len(rows), "credits": int(sum(_num(r.get("credits")) for r in rows if not no_credit(r))),
                          "syllabi": len(syl), "revised": len(rev),
                          "avg_change": round(sum(changes) / len(changes), 1) if changes else None,
                          "parts": {k: part(k).get("status") or "open"
                                    for k in ("prog_curriculum", "prog_syllabus", "prog_revision")}})
        drow = {"dept": d, "cells": []}
        for stage, sec, field, label in BOS_DOCS:
            val = (((sub.get("stages") or {}).get(stage) or {}).get("data") or {}).get(sec, {})
            state, why = _doc_state((val or {}).get(field))
            drow["cells"].append({"label": label, "state": state, "why": why, "stage": stage})
        docs.append(drow)
    comments = list(db.comments.find({"academic_year": year, **scope_q()}).sort("at", -1).limit(500))
    names = {d["dept_code"]: d.get("dept_name", "") for d in depts}
    return {"stages": stages, "programmes": progs, "documents": docs, "comments": comments,
            "names": names, "doc_labels": [x[3] for x in BOS_DOCS]}


@bp.route("/sheets")
@admin_required
def sheets():
    tab = request.args.get("tab", "programmes")
    if tab not in ("programmes", "documents", "comments"):
        return redirect(url_for("admin.submissions"))
    data = analysis_sheets(_year())
    return render_template("admin/sheets.html", year=_year(), tab=tab,
                           STAGES=STAGES, STAGE_BY_KEY=STAGE_BY_KEY, **data)


@bp.route("/sheets.xlsx")
@admin_required
def sheets_excel():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    data = analysis_sheets(_year())
    wb = Workbook()
    head = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="0E2A5C")

    def sheet(ws, header, rows):
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill = head, fill
        for r in rows:
            ws.append(r)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = max(12, min(48, max(len(str(c.value or "")) for c in col) + 2))
        ws.freeze_panes = "B2"

    ws = wb.active
    ws.title = "Stages"
    sheet(ws, ["Department", "Code", "Campus"] + [f"{s['title']}" for s in STAGES] + ["Open comments"],
          [[r["dept"].get("dept_name"), r["dept"]["dept_code"], r["dept"].get("campus", "")]
           + [c["status"] + (f" ({c['timing']['took']})" if c["timing"].get("took") else "") for c in r["cells"]]
           + [r["comments"]] for r in data["stages"]])
    sheet(wb.create_sheet("Programmes"),
          ["Department", "Programme", "Code", "Degree", "Courses", "Credits", "Syllabi", "Revised courses",
           "Avg % change", "Curriculum", "Current syllabus", "Revision"],
          [[p["dept"].get("dept_name"), p["name"], p["code"], p["degree"], p["courses"], p["credits"],
            p["syllabi"], p["revised"], p["avg_change"], p["parts"]["prog_curriculum"],
            p["parts"]["prog_syllabus"], p["parts"]["prog_revision"]] for p in data["programmes"]])
    sheet(wb.create_sheet("Documents"), ["Department"] + data["doc_labels"],
          [[r["dept"].get("dept_name")] + [(c["state"] or "—") + (f": {c['why']}" if c["state"] in ("warn", "bad") else "")
                                         for c in r["cells"]] for r in data["documents"]])
    sheet(wb.create_sheet("Comments"), ["When", "Department", "Stage", "Programme", "Comment", "By", "Status", "Reply"],
          [[to_ist(c["at"]).strftime("%d %b %Y %H:%M"), data["names"].get(c["dept_code"], c["dept_code"]),
            STAGE_BY_KEY.get(c["stage"], {}).get("title", c["stage"]), c.get("programme_code", ""),
            c["text"], c.get("by", ""), c.get("status", ""), c.get("reply", "")] for c in data["comments"]])
    buf = io.BytesIO()
    from .exporter import defuse
    defuse(wb).save(buf)
    buf.seek(0)
    audit(_actor(), "export.sheets")
    return send_file(buf, as_attachment=True, download_name=f"BoS-Analysis-{_year()}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.post("/comments")
@admin_required
def comment_add():
    """A comment asking a department to change something — on a stage or
    a programme's part. If it is submitted, it can be sent back with it."""
    db = get_db()
    f = request.form
    code, stage = (f.get("dept") or "").strip(), (f.get("stage") or "").strip()
    text = (f.get("text") or "").strip()
    dept = db.departments.find_one({"dept_code": code}) if may_see(code) else None
    if not dept or stage not in STAGE_BY_KEY or not text:
        flash("Choose a department and a stage, and write the comment.", "error")
        return redirect(request.referrer or url_for("admin.sheets"))
    prog = (f.get("programme") or "").strip()
    doc = {"dept_code": code, "academic_year": _year(), "stage": stage, "programme_code": prog,
           "text": text[:2000], "by": _actor(), "at": now(), "status": "open", "reopened": False}
    if f.get("reopen") == "on" and allows(current_user(), "overview", "edit"):
        from .workflow import programme_stage_state
        sub = get_or_create_submission(code, _year())
        if prog:
            if programme_stage_state(sub, prog, stage).get("status") == "submitted":
                path = f"programmes.{prog}.{stage}"
                db.submissions.update_one({"_id": sub["_id"]}, {"$set": {
                    f"{path}.status": "returned", f"{path}.returned_note": text,
                    f"{path}.returned_by": _actor(), f"{path}.returned_at": now(), "status": "in_progress"},
                    "$unset": {"approvals": ""}})          # approved again once corrected
                doc["reopened"] = True
        elif compute_status(sub, stage) == "submitted":
            return_stage(code, _year(), stage, text, _actor())
            doc["reopened"] = True
    db.comments.insert_one(doc)
    audit(_actor(), "comment.added", f"{code}/{prog + '/' if prog else ''}{stage}", {"reopened": doc["reopened"]})
    flash(f"Comment sent to {dept.get('dept_name')}" + (" — the stage is open again for them to change it."
                                                         if doc["reopened"] else "."), "success")
    return redirect(request.referrer or url_for("admin.sheets", tab="comments"))


@bp.post("/comments/<cid>/close")
@admin_required
def comment_close(cid):
    from bson import ObjectId
    try:
        get_db().comments.update_one({"_id": ObjectId(cid), **scope_q()},
                                     {"$set": {"status": "closed", "closed_at": now()}})
    except Exception:
        abort(400)
    return redirect(request.referrer or url_for("admin.sheets", tab="comments"))


@bp.route("/comments.json")
@admin_required
def comments_json():
    q = {"academic_year": _year(), "dept_code": request.args.get("dept", "")}
    if request.args.get("stage"):
        q["stage"] = request.args["stage"]
    if request.args.get("programme") is not None:
        q["programme_code"] = request.args.get("programme", "")
    return jsonify([{"text": c["text"], "by": c.get("by"), "at": to_ist(c["at"]).strftime("%d %b %Y %H:%M"),
                     "status": c.get("status"), "reply": c.get("reply", "")}
                    for c in get_db().comments.find(q).sort("at", -1)])


# ---------------------------------------------------------------------------
# calendar: what happened on which day
# ---------------------------------------------------------------------------

def _month_activity():
    """The month the request asks for (?month=YYYY-MM, else this one), each
    day's activity counts, and the chosen day (?day=) with its IST window.
    The Calendar page and Analysis › By day both read it."""
    import calendar as cal
    from datetime import date, timedelta
    db = get_db()
    today = to_ist(now()).date()
    try:
        y, m = (int(x) for x in (request.args.get("month") or today.strftime("%Y-%m")).split("-"))
        first = date(y, m, 1)
    except (ValueError, TypeError):
        first = today.replace(day=1)
    last = first.replace(day=cal.monthrange(first.year, first.month)[1])
    # the month and its days are Indian days; stored times are UTC
    back = timedelta(hours=5, minutes=30)
    start = datetime(first.year, first.month, 1) - back
    end = datetime(last.year, last.month, last.day) + timedelta(days=1) - back

    days = {}
    for n in db.notifications.find({"at": {"$gte": start, "$lt": end}, **scope_q()}, {"at": 1, "event": 1}):
        d = days.setdefault(to_ist(n["at"]).date(), {"total": 0, "events": {}})
        d["total"] += 1
        d["events"][n["event"]] = d["events"].get(n["event"], 0) + 1
    for c in db.comments.find({"at": {"$gte": start, "$lt": end}, **scope_q()}, {"at": 1}):
        d = days.setdefault(to_ist(c["at"]).date(), {"total": 0, "events": {}})
        d["total"] += 1
        d["events"]["comment"] = d["events"].get("comment", 0) + 1

    weeks = cal.Calendar(firstweekday=0).monthdatescalendar(first.year, first.month)
    try:
        chosen = date.fromisoformat(request.args.get("day") or "")
    except ValueError:
        chosen = today if first <= today <= last else None
    window = None
    if chosen:
        a = datetime(chosen.year, chosen.month, chosen.day) - back
        window = {"$gte": a, "$lt": a + timedelta(days=1)}
    return {"weeks": weeks, "first": first, "days": days, "today": today, "chosen": chosen,
            "window": window,
            "prev_m": (first - timedelta(days=1)).strftime("%Y-%m"),
            "next_m": (last + timedelta(days=1)).strftime("%Y-%m")}


def day_by_department(departments, window):
    """Every department, with what it did in the day's window (saved,
    submitted, uploaded … per stage and programme); the ones that did
    something first, the rest after with nothing."""
    items = {}
    if window:
        for n in get_db().notifications.find({"at": window, **scope_q()}).sort("at", 1):
            items.setdefault(n.get("dept_code"), []).append(n)
    rows = [{"dept": d, "items": items.get(d["dept_code"], [])} for d in departments]
    return sorted(rows, key=lambda r: not r["items"])


@bp.route("/calendar")
@admin_required
def calendar():
    """A month of activity: a dot on each day something happened, coloured by
    what; click a day for everything done on it."""
    from .notify import EVENTS
    db = get_db()
    m = _month_activity()
    items, comments = [], []
    if m["window"]:
        items = list(db.notifications.find({"at": m["window"], **scope_q()}).sort("at", -1))
        comments = list(db.comments.find({"at": m["window"], **scope_q()}).sort("at", -1))
    names = {d["dept_code"]: d.get("dept_name", "") for d in db.departments.find({}, {"dept_code": 1, "dept_name": 1})}
    return render_template("admin/calendar.html", weeks=m["weeks"], first=m["first"], days=m["days"],
                           today=m["today"], chosen=m["chosen"], items=items, comments=comments,
                           prev_m=m["prev_m"], next_m=m["next_m"],
                           events=EVENTS, names=names, STAGE_BY_KEY=STAGE_BY_KEY)


# ---------------------------------------------------------------------------
# queries — Academics questions departments raise with the Query button
# ---------------------------------------------------------------------------

@bp.route("/queries")
@admin_required
def queries():
    show, dept, q = _query_filter()
    items = list(get_db().queries.find(q).sort("at", -1).limit(500))
    base = scope_q()
    if dept:
        base["dept_code"] = dept
    counts = {s: get_db().queries.count_documents({**base, "status": s}) for s in ("open", "resolved")}
    counts["all"] = counts["open"] + counts["resolved"]
    depts = sorted({(d.get("dept_code"), d.get("dept_name") or d.get("dept_code"))
                    for d in get_db().queries.find(scope_q(), {"dept_code": 1, "dept_name": 1})},
                   key=lambda x: str(x[1]))
    from .notify import smtp_servers
    from .queries import portal_addresses, thread
    c = current_app.config
    for t in items:
        t["thread"] = thread(t)
    names = ["SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM",
             "SMTP_FALLBACK_HOST", "SMTP_FALLBACK_USER", "SMTP_FALLBACK_PASSWORD", "SMTP_FALLBACK_FROM",
             "PUBLIC_URL"]
    # which .env lines the portal has read (names only — never a value)
    present = {n: bool(c.get(n)) for n in names}
    import os
    warnings = []
    for user, pw in (("SMTP_USER", "SMTP_PASSWORD"), ("SMTP_FALLBACK_USER", "SMTP_FALLBACK_PASSWORD")):
        if c.get(user) and not c.get(pw):
            warnings.append(f"{user} is set but {pw} is missing — the mail server will refuse the login.")
    raw = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if raw and (len(raw.split()) > 1 or "=" in raw):
        warnings.append("ANTHROPIC_API_KEY runs into another setting on the same line in .env "
                        "(e.g. QUERY_MAIL_TO) — put each setting on its own line.")
    mail = {"servers": [f"{sv['host']}:{sv['port']}" for sv in smtp_servers()], "warnings": warnings,
            "env_office": list(c.get("QUERY_MAIL_TO") or []), "portal_office": portal_addresses(),
            "portal": bool(c.get("PUBLIC_URL")), "present": present}
    return render_template("admin/queries.html", items=items, show=show, counts=counts,
                           dept=dept, depts=depts, mail=mail)


@bp.post("/queries/mail-to")
@admin_required
def query_mail_add():
    """An Office address that gets every ticket and department comment."""
    from .queries import EMAIL_RE, MAX_OFFICE_ADDRESSES, portal_addresses
    addr = (request.form.get("email") or "").strip()
    have = portal_addresses()
    if not EMAIL_RE.match(addr):
        flash("That doesn't look like an e-mail address.", "error")
    elif addr.lower() in [a.lower() for a in have]:
        flash(f"{addr} is already on the list.", "info")
    elif len(have) >= MAX_OFFICE_ADDRESSES:
        flash(f"At most {MAX_OFFICE_ADDRESSES} addresses.", "error")
    else:
        get_db().settings.update_one({"_id": "app"}, {"$set": {"query_mail_to": have + [addr]}}, upsert=True)
        forget_cached()
        audit(_actor(), "queries.mail_to_added", addr)
        flash(f"{addr} will get every query and comment.", "success")
    return redirect(request.referrer or url_for("admin.queries"))


@bp.post("/queries/mail-to/remove")
@admin_required
def query_mail_remove():
    from .queries import portal_addresses
    addr = (request.form.get("email") or "").strip().lower()
    have = portal_addresses()
    keep = [a for a in have if a.lower() != addr]
    if len(keep) != len(have):
        get_db().settings.update_one({"_id": "app"}, {"$set": {"query_mail_to": keep}}, upsert=True)
        forget_cached()
        audit(_actor(), "queries.mail_to_removed", addr)
        flash("Removed.", "success")
    return redirect(request.referrer or url_for("admin.queries"))


@bp.post("/queries/<qid>/comment")
@admin_required
def query_comment(qid):
    """The Office comments on a ticket: the department sees it and gets it by mail."""
    from bson import ObjectId
    from .queries import add_comment
    try:
        oid = ObjectId(qid)
    except Exception:
        abort(400)
    if not get_db().queries.find_one({"_id": oid, **scope_q()}, {"_id": 1}):
        abort(404)
    text = request.form.get("text", "")
    if len(text.strip()) < 2:
        flash("Write the comment first.", "error")
    elif add_comment(oid, "office", _actor(), text):
        get_db().queries.update_one({"_id": oid}, {"$set": {"office_seen": True}})
        audit(_actor(), "query.commented", qid)
        flash("Comment sent to the department.", "success")
    return redirect(request.referrer or url_for("admin.queries"))


def _query_filter():
    """?show= (open / resolved / all) and ?dept=, within the admin's place."""
    show = request.args.get("show", "open")
    if show not in ("open", "resolved", "all"):
        show = "open"
    dept = (request.args.get("dept") or "").strip()
    q = scope_q()
    if show != "all":
        q["status"] = show
    if dept:
        q["dept_code"] = dept
    return show, dept, q


QUERY_MAIL_LABEL = {"sent": "Sent", "failed": "Failed", "skipped": "Not sent"}


@bp.route("/queries/export.xlsx")
@admin_required
def query_export():
    """The query tracker as Excel: what the Queries page shows (its tab and department)."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from .exporter import defuse
    from .queries import tracker
    from datetime import timedelta
    show, dept, q = _query_filter()
    items = list(get_db().queries.find(q).sort("at", -1))
    schools = {d["dept_code"]: d.get("school", "") for d in get_db().departments.find({}, {"dept_code": 1, "school": 1})}
    ist = lambda t: (t + timedelta(hours=5, minutes=30)).strftime("%d %b %y, %I:%M %p") if t else ""
    wb = Workbook()
    ws = wb.active
    ws.title = "Query tracker"
    ws.append(["Tracker no", "Kind", "Department", "School", "Campus", "Raised by", "E-mail", "Date", "Stage",
               "Subject", "Query", "Status", "Resolved on", "Resolved by", "Reply", "Mail"])
    for t in items:
        m = t.get("mail") or {}
        ws.append([tracker(t), "Bug" if t.get("kind") == "bug" else "Query", t.get("dept_name") or t.get("dept_code", ""),
                   schools.get(t.get("dept_code"), ""), t.get("campus", ""), t.get("name", ""), t.get("email", ""),
                   ist(t.get("at")), t.get("where", ""), t.get("subject", ""), t.get("text", ""),
                   "Resolved" if t.get("status") == "resolved" else "Open", ist(t.get("resolved_at")),
                   t.get("resolved_by", ""), t.get("reply", ""),
                   (QUERY_MAIL_LABEL.get(m.get("status"), "") + (f": {m['why']}" if m.get("why") else "")) if m else ""])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F2A44")
    ws.freeze_panes = "A2"
    for col, w in zip("ABCDEFGHIJKLMNOP", (20, 8, 34, 34, 18, 22, 30, 20, 14, 30, 60, 10, 20, 16, 50, 30)):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=c.column_letter in "JKO")
    buf = io.BytesIO()
    defuse(wb).save(buf)
    buf.seek(0)
    audit(_actor(), "queries.exported", detail={"count": len(items), "show": show, "dept": dept})
    return send_file(buf, as_attachment=True, download_name=f"Query-tracker-{now():%Y-%m-%d}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.post("/queries/test-mail")
@admin_required
def query_test_mail():
    """Send one test mail now, to the Office's query addresses (or the admin's
    own), and say exactly what the mail server answered."""
    from .notify import deliver_mail, smtp_servers
    from .queries import mail_error, office_addresses
    to = office_addresses()
    one = (request.form.get("email") or "").strip().lower()
    if one:                           # the Test button beside one address: that address only
        to = [a for a in to if a.lower() == one]
    if not to:
        me = get_db().users.find_one({"username": _actor()}, {"email": 1}) or {}
        to = [me["email"]] if "@" in str(me.get("email") or "") else []
    if not smtp_servers():
        flash("Email is not set up on the server: add SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD and "
              "SMTP_FROM (or SMTP_FALLBACK_*) to .env, then restart the portal.", "error")
    elif not to:
        flash("No address to send to: add an Office e-mail address on this page first.", "error")
    else:
        try:
            deliver_mail(to, "BoS Portal: test mail", "This is a test mail from the BoS Academic Portal's "
                         "Queries page. Query tickets will be mailed the same way.")
            flash("Test mail sent to " + ", ".join(to) + ". If it doesn't arrive, check the spam folder.", "success")
        except Exception as e:
            flash("The mail server refused it — " + mail_error(e), "error")
    return redirect(url_for("admin.queries", show=request.args.get("show", "open"),
                            dept=request.args.get("dept") or None))


@bp.post("/queries/demo-mail")
@admin_required
def query_demo_mail():
    """Send each Office address a sample query mail, exactly like a real one
    (its own Queries desk link included), so they see what will arrive."""
    from .notify import deliver_mail, smtp_servers
    from .queries import mail_error, mails_for, office_addresses
    to = office_addresses()
    back = redirect(url_for("admin.queries", show=request.args.get("show", "open"),
                            dept=request.args.get("dept") or None))
    if not smtp_servers():
        flash("Email is not set up on the server: add the SMTP settings to .env, then restart the portal.", "error")
        return back
    if not to:
        flash("No Office address yet: add one on this page first.", "error")
        return back
    sample = {"ticket": "Q-DEMO", "kind": "academics", "dept_code": "", "dept_name": "Department of Commerce (demo)",
              "campus": "", "subject": "Demo — credits for a minor", "where": "Curriculum",
              "text": "This is a demo query, sent from Admin › Queries so you can see how a query mail looks. "
                      "No department raised it, and nothing needs to be done.",
              "name": "Demo department user", "email": ""}
    sent, failed = [], []
    for addr, subject, body in mails_for(sample, "raised", to, current_app.config.get("PUBLIC_URL") or ""):
        try:
            deliver_mail(addr, subject.replace("BoS Portal:", "BoS Portal (demo):", 1), body)
            sent += addr
        except Exception as e:
            failed.append(f"{', '.join(addr)}: {mail_error(e)}")
    if sent:
        flash("Demo query mail sent to " + ", ".join(sent) + ".", "success")
    if failed:
        flash("The mail server refused it — " + "; ".join(failed), "error")
    return back


def _incomplete_rows():
    """The departments (this person's own, never the test login) that submitted
    with the skill mapping or a track left, with the mail and who can get it."""
    from .access import place_of
    from .incomplete import choices, compose, gaps, is_sending
    db = get_db()
    depts = [d for d in db.departments.find({"active": True, **scope_q()}).sort("dept_name", 1) if not d.get("test")]
    subs = {s["dept_code"]: s for s in db.submissions.find({"academic_year": _year(), **scope_q()})}
    recs = {m["dept_code"]: m for m in db.mail_list.find(scope_q())}
    people = {}
    for p in db.people.find(scope_q()).sort("last_seen", -1):
        people.setdefault(p["dept_code"], []).append(p)
    out = []
    for d in depts:
        code = d["dept_code"]
        left = gaps(subs[code], d) if code in subs else None
        if not left or not (left["skills"] or left["tracks"]):
            continue
        rec = recs.get(code) or {}
        subject, body = compose(d.get("dept_name", ""), left, _portal_url())
        out.append({"dept": d, "left": left, "place": place_of(d), "people": choices(rec, people.get(code, [])),
                    "subject": subject, "body": body, "last": rec.get("last"), "sending": is_sending(rec)})
    return out


def _portal_url():
    return (current_app.config.get("PUBLIC_URL") or request.host_url).rstrip("/")


@bp.route("/incomplete-mail")
@admin_required
def incomplete_mail():
    """Who submitted with no skill mapping or no track, and a mail to them."""
    from .incomplete import KINDS
    from .notify import smtp_ready
    rows = _incomplete_rows()
    me = get_db().users.find_one({"username": _actor()}, {"email": 1}) or {}
    return render_template("admin/incomplete_mail.html", rows=rows, kinds=KINDS, ready=smtp_ready(),
                           my_email=me.get("email") or "",
                           have_list=get_db().mail_list.count_documents({"hod.0": {"$exists": True}, **scope_q()}) > 0)


@bp.post("/incomplete-mail/list")
@admin_required
def incomplete_mail_list():
    """Read the Office's mailing list (Excel); keep only names and addresses."""
    from .incomplete import read_list, save_list
    back = redirect(url_for("admin.incomplete_mail"))
    f = request.files.get("file")
    if not f or not f.filename:
        flash("Choose the Excel file first.", "error")
        return back
    try:
        found = read_list(f.read())
    except Exception:
        flash("The file could not be read. Download it from Google Sheets as Microsoft Excel (.xlsx).", "error")
        return back
    if found is None:
        flash("No mailing list found: the file needs a tab with the columns Department, Username and Email.", "error")
        return back
    depts = [d for d in get_db().departments.find({"active": True, **scope_q()}, {"dept_code": 1, "username": 1, "test": 1})
             if not d.get("test")]
    n, unknown = save_list(found, depts)
    audit(_actor(), "incomplete_mail.list", detail={"count": n})
    flash(f"Addresses read for {n} department{'' if n == 1 else 's'}.", "success")
    if unknown:
        flash("Left out, no department has this login: " + ", ".join(unknown[:15]), "info")
    return back


@bp.post("/incomplete-mail/test")
@admin_required
def incomplete_mail_test():
    """The mail for a made-up department, to the one address typed."""
    from .incomplete import sample
    from .notify import deliver_mail, smtp_ready
    from .queries import EMAIL_RE, mail_error
    to = (request.form.get("email") or "").strip()
    if not smtp_ready():
        flash("Email is not set up on the server: add the SMTP settings to .env, then restart the portal.", "error")
    elif not EMAIL_RE.match(to):
        flash("Type one e-mail address for the test.", "error")
    else:
        try:
            subject, body = sample(_portal_url())
            deliver_mail([to], subject.replace("BoS Portal:", "BoS Portal (test):", 1), body)
            flash(f"Test mail sent to {to}. No department got it. If it doesn't arrive, check the spam folder.", "success")
        except Exception as e:
            flash("The mail server refused it — " + mail_error(e), "error")
    return redirect(url_for("admin.incomplete_mail"))


@bp.post("/incomplete-mail/send")
@admin_required
def incomplete_mail_send():
    """Mail the addresses ticked ("CODE|address"), each department by what it has left now."""
    from .incomplete import send
    from .notify import smtp_ready
    from .queries import EMAIL_RE
    ticked = {tuple(v.split("|", 1)) for v in request.form.getlist("to") if "|" in v}
    mails, wrong = [], []
    for r in _incomplete_rows():
        code = r["dept"]["dept_code"]
        mine = [p for p in r["people"] if (code, p["email"]) in ticked]
        to, cc = [p["email"] for p in mine if p["kind"] != "cc"], [p["email"] for p in mine if p["kind"] == "cc"]
        for a in re.split(r"[,;\s]+", (request.form.get("extra_" + code) or "").strip())[:5]:
            if a and not EMAIL_RE.match(a):
                wrong.append(a)
            elif a and a.lower() not in [x.lower() for x in to + cc]:
                to.append(a)
        if to or cc:
            mails.append({"dept_code": code, "to": to or cc, "cc": cc if to else [], "subject": r["subject"], "body": r["body"]})
    if not smtp_ready():
        flash("Email is not set up on the server: add the SMTP settings to .env, then restart the portal.", "error")
    elif wrong:
        flash("Nothing was sent. Please correct: " + ", ".join(wrong), "error")
    elif not mails:
        flash("Tick at least one address.", "error")
    else:
        n = send(mails, _actor())
        flash(f"Sending to {n} department{'' if n == 1 else 's'}. Refresh this page to see each one's result.", "success")
    return redirect(url_for("admin.incomplete_mail"))


@bp.route("/incomplete-mail/export.xlsx")
@admin_required
def incomplete_mail_excel():
    """The list as Excel: what is left, who to write to, and the last mail."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from .exporter import defuse
    from .incomplete import KINDS
    wb = Workbook()
    ws = wb.active
    ws.title = "Incomplete"
    ws.append(["Department", "School", "Campus", "Skill mapping not done", "Track not added", *KINDS.values(), "Last mail"])
    for r in _incomplete_rows():
        d, last = r["dept"], r["last"] or {}
        ws.append([d.get("dept_name", ""), d.get("school", ""), d.get("campus", ""), "\n".join(r["left"]["skills"]),
                   "\n".join(r["left"]["tracks"]),
                   *[", ".join(p["email"] for p in r["people"] if p["kind"] == k) for k in KINDS],
                   f"{'Sent' if last['status'] == 'sent' else 'Not sent'} {to_ist(last['at']):%d %b %Y, %I:%M %p}" if last else ""])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F2A44")
    ws.freeze_panes = "A2"
    for col, w in zip("ABCDEFGHIJ", (36, 32, 18, 60, 50, 36, 40, 36, 40, 26)):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
    buf = io.BytesIO()
    defuse(wb).save(buf)
    buf.seek(0)
    audit(_actor(), "incomplete_mail.exported")
    return send_file(buf, as_attachment=True, download_name=f"Incomplete-{now():%Y-%m-%d}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@bp.route("/queries/<qid>/screenshot")
@admin_required
def query_screenshot(qid):
    """A bug report's screenshot."""
    from bson import ObjectId
    from flask import send_from_directory
    try:
        doc = get_db().queries.find_one({"_id": ObjectId(qid), **scope_q()})
    except Exception:
        abort(404)
    if not doc or not doc.get("screenshot"):
        abort(404)
    folder = current_app.config["UPLOAD_ROOT"] / "bug_reports"
    return send_from_directory(folder, doc["screenshot"], mimetype=doc.get("screenshot_type") or None)


@bp.post("/queries/<qid>/status")
@admin_required
def query_status(qid):
    from bson import ObjectId
    from .queries import set_status
    status = request.form.get("status", "resolved")
    try:
        oid = ObjectId(qid)
        set_status(oid, status, _actor(), scope_q(), reply=request.form.get("reply", ""))
    except Exception:
        abort(400)
    audit(_actor(), "query." + status, qid)
    return redirect(request.referrer or url_for("admin.queries"))


# ---------------------------------------------------------------------------
# Rules & UGC — Honours: for each department, under its school, whether its
# UG programmes offer Honours (3-year, then Honours and Honours with Research
# in semesters 7–8) or not (the 3-year degree only, semesters 1–6). UGC /
# No UGC is set on Track based rules.
# ---------------------------------------------------------------------------

HONOURS_CHOICES = {"yes": "3-year + Honours", "no": "No Honours"}


@bp.route("/rules-ugc", methods=["GET", "POST"])
@admin_required
def rules_ugc():
    from .schema import honours_on, is_fet
    db = get_db()
    q = scope_q()
    if request.method == "POST":
        changed = 0
        for d in db.departments.find(q, {"dept_code": 1, "honours": 1, "faculty": 1, "school": 1}):
            want = request.form.get("honours." + d["dept_code"])
            if is_fet(d):
                continue                    # a B.Tech is always 4 years: nothing to choose
            if want not in HONOURS_CHOICES or ("yes" if honours_on(d) else "no") == want:
                continue
            db.departments.update_one({"_id": d["_id"]}, {"$set": {"honours": want, "updated_at": now()}})
            audit(_actor(), "rules_honours." + want, d["dept_code"])
            changed += 1
        flash(f"Saved — {changed} department{'s' if changed != 1 else ''} changed." if changed
              else "Nothing changed.", "success")
        return redirect(url_for("admin.rules_ugc"))
    depts = list(db.departments.find(q, {"dept_code": 1, "dept_name": 1, "school": 1, "faculty": 1, "campus": 1,
                                         "honours": 1, "active": 1})
                 .sort([("school", 1), ("dept_name", 1)]))
    schools = {}
    for d in depts:
        d["choice"], d["fet"] = "yes" if honours_on(d) else "no", is_fet(d)
        schools.setdefault(d.get("school") or "No school given", []).append(d)
    return render_template("admin/rules_ugc.html", schools=sorted(schools.items()), choices=HONOURS_CHOICES,
                           total=len(depts), no_count=sum(1 for d in depts if d["choice"] == "no"))



# ---------------------------------------------------------------------------
# Track based rules — for each department, under its school, one of three:
# UGC — no track (Minor 1, 2 … each with its minors' courses), UGC — with
# track (Minor 1, 2 … under Professional / Entrepreneurship / Research and
# their sub-tracks) or Non-UGC — with track (Track Specialisation 1, 2 …).
# The UGC / No UGC rule follows.
# ---------------------------------------------------------------------------

@bp.route("/rules-tracks", methods=["GET", "POST"])
@admin_required
def rules_tracks():
    from .schema import TRACK_MODE_LABELS, mode_rule, track_mode
    db = get_db()
    q = scope_q()
    fields = {"dept_code": 1, "dept_name": 1, "school": 1, "faculty": 1, "campus": 1, "active": 1,
              "credit_rules": 1, "track_mode": 1, "test_mode": 1}
    if request.method == "POST":
        changed = 0
        for d in db.departments.find(q, fields):
            want = request.form.get("mode." + d["dept_code"])
            if want not in TRACK_MODE_LABELS or track_mode(d) == want:
                continue
            upd = {"track_mode": want, "credit_rules": mode_rule(want), "updated_at": now()}
            if d.get("test_mode"):
                upd["test_mode"] = want          # the test login's Mode says the same
            db.departments.update_one({"_id": d["_id"]}, {"$set": upd})
            audit(_actor(), "rules_tracks." + want, d["dept_code"])
            changed += 1
        flash(f"Saved — {changed} department{'s' if changed != 1 else ''} changed. "
              "Their curriculum pages follow at once." if changed else "Nothing changed.", "success")
        return redirect(url_for("admin.rules_tracks"))
    depts = list(db.departments.find(q, fields).sort([("school", 1), ("dept_name", 1)]))
    schools, counts = {}, {k: 0 for k in TRACK_MODE_LABELS}
    for d in depts:
        d["mode"] = track_mode(d)
        counts[d["mode"]] += 1
        schools.setdefault(d.get("school") or "No school given", []).append(d)
    return render_template("admin/rules_tracks.html", schools=sorted(schools.items()),
                           labels=TRACK_MODE_LABELS, total=len(depts), counts=counts)


# ---------------------------------------------------------------------------
# a department's own programme list (Departments › Edit): kept from year to
# year; a programme added or removed here is added or removed for good —
# for every year whose list is not yet saved, and for this year's too
# ---------------------------------------------------------------------------

def _master_change(dept, change, note):
    """Apply `change(rows)` to the department's programme list, then to this
    year's Programmes offered if the department has already saved it."""
    from . import people
    from .workflow import master_programmes, programme_list, save_programme_list
    db = get_db()
    rows = master_programmes(dept)
    year_change = change(rows)
    db.departments.update_one({"_id": dept["_id"]}, {"$set": {"programmes_master": rows, "updated_at": now()}})
    year = _year()
    sub = db.submissions.find_one({"dept_code": dept["dept_code"], "academic_year": year})
    if sub and year_change:
        plist, saved = programme_list(sub, dept)
        if saved and year_change(plist):
            data = save_programme_list(dept["dept_code"], year, plist)
            people.keep(dept["dept_code"], year, "dept_info", None, data, _office_person())
    audit(_actor(), "programme.master." + note[0], dept["dept_code"], {"programme": note[1]})


def _row_code(r):
    return str(r.get("programme_code") or "").strip().upper()


@bp.post("/departments/<dept_code>/programme-list/add")
@admin_required
def department_master_add(dept_code):
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    back = redirect(url_for("admin.department_form", dept_code=dept_code) + "#programmes")
    f = request.form
    code = (f.get("programme_code") or "").strip().upper()
    name = " ".join((f.get("programme_name") or "").split())
    degree = f.get("degree") if f.get("degree") in dict(PROGRAMME_DEGREES) else "UG"
    intro = (f.get("year_introduced") or "").strip()
    if not _PCODE.fullmatch(code) or not name:
        flash("A programme needs a code (letters and numbers) and a name.", "error")
        return back
    if intro and not re.fullmatch(r"\d{4}", intro):
        flash("Since is a year, such as 2021.", "error")
        return back
    from .workflow import master_programmes
    if code in {_row_code(r) for r in master_programmes(dept)}:
        flash(f"{code} is already in the list.", "error")
        return back
    new = {"programme_code": code, "programme_name": name, "degree": degree,
           "year_introduced": intro, "category": "", "minors": ""}

    def change(rows):
        rows.append(dict(new))

        def this_year(plist):
            row = next((r for r in plist if _row_code(r) == code), None)
            if row:
                if row.get("decision") == "keep":
                    return False
                row["decision"] = "keep"
            else:
                plist.append({**new, "source": "office", "decision": "keep"})
            return True
        return this_year
    _master_change(dept, change, ("added", code))
    flash(f"{code} · {name} added to {dept.get('dept_name')}'s programmes.", "success")
    return back


@bp.post("/departments/<dept_code>/programme-list/<programme_code>/remove")
@admin_required
def department_master_remove(dept_code, programme_code):
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    code = programme_code.strip().upper()

    def change(rows):
        rows[:] = [r for r in rows if _row_code(r) != code]

        def this_year(plist):
            row = next((r for r in plist if _row_code(r) == code), None)
            if not row or row.get("decision") == "remove":
                return False
            row["decision"] = "remove"        # its record is kept
            return True
        return this_year
    _master_change(dept, change, ("removed", code))
    flash(f"{code} removed from {dept.get('dept_name')}'s programmes — anything already filed for it is kept.",
          "success")
    return redirect(url_for("admin.department_form", dept_code=dept_code) + "#programmes")


@bp.post("/departments/<dept_code>/programme-list/<programme_code>/restore")
@admin_required
def department_master_restore(dept_code, programme_code):
    from .workflow import workbook_programmes
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}) or abort(404)
    code = programme_code.strip().upper()
    row = next((r for r in workbook_programmes(dept) if _row_code(r) == code), None) or abort(404)

    def change(rows):
        if code not in {_row_code(r) for r in rows}:
            rows.append(dict(row))

        def this_year(plist):
            have = next((r for r in plist if _row_code(r) == code), None)
            if have:
                if have.get("decision") == "keep":
                    return False
                have["decision"] = "keep"
            else:
                plist.append({**row, "source": "catalogue", "decision": "keep"})
            return True
        return this_year
    _master_change(dept, change, ("restored", code))
    flash(f"{code} is back on {dept.get('dept_name')}'s programmes.", "success")
    return redirect(url_for("admin.department_form", dept_code=dept_code) + "#programmes")


# ---------------------------------------------------------------------------
# launch tools: every programme in one list, clearing all department data,
# and removing the demo data. The deletions are for the full admin only and
# ask for a word to be typed.
# ---------------------------------------------------------------------------

def _full_admin_only():
    from .access import is_full
    if not is_full(current_user()):
        abort(403)


def _programme_rows(depts, year):
    """Each department's programmes as table rows: its list, whether it is run
    this year, and whether anything has been filled for it."""
    from .workflow import master_programmes, offered_programmes
    db = get_db()
    codes = [d["dept_code"] for d in depts]
    subs = {s["dept_code"]: s for s in db.submissions.find({"academic_year": year, "dept_code": {"$in": codes}},
                                                           {"dept_code": 1, "stages.dept_info": 1, "programmes": 1})}
    rows = []
    for dept in depts:
        sub = subs.get(dept["dept_code"]) or {}
        offered = offered_programmes(sub) if sub else None
        run = {_row_code(r) for r in offered} if offered is not None else None
        filled = {str(c).upper() for c, parts in (sub.get("programmes") or {}).items()
                  if any((p or {}).get("data") for p in (parts or {}).values() if isinstance(p, dict))}
        seen = set()
        for r in list(master_programmes(dept)) + list(offered or []):
            code = _row_code(r)
            if not code or code in seen:
                continue
            seen.add(code)
            rows.append({"dept_code": dept["dept_code"], "dept_name": dept.get("dept_name", ""),
                         "campus": dept.get("campus", ""), "school": dept.get("school", ""),
                         "code": code, "name": r.get("programme_name", ""), "degree": r.get("degree", ""),
                         "run": None if run is None else code in run, "filled": code in filled})
    return rows


_DEPT_FIELDS = {"dept_code": 1, "dept_name": 1, "campus": 1, "school": 1, "programmes_master": 1, "programmes": 1}


def _dept_choices():
    """The departments, for a picker: code and name, by name."""
    return list(get_db().departments.find({**scope_q()}, {"dept_code": 1, "dept_name": 1, "campus": 1})
                .sort([("dept_name", 1), ("dept_code", 1)]))


@bp.route("/programmes")
@admin_required
def all_programmes():
    """Every department, with how many programmes it has; one click opens
    its programmes on a page of their own, to tick and delete."""
    year = _year()
    depts = list(get_db().departments.find({**scope_q()}, _DEPT_FIELDS).sort([("dept_name", 1), ("campus", 1)]))
    rows = _programme_rows(depts, year)
    count, filled = {}, {}
    for r in rows:
        count[r["dept_code"]] = count.get(r["dept_code"], 0) + 1
        filled[r["dept_code"]] = filled.get(r["dept_code"], 0) + (1 if r["filled"] else 0)
    listing = [{"dept_code": d["dept_code"], "dept_name": d.get("dept_name", ""), "campus": d.get("campus", ""),
                "school": d.get("school", ""), "count": count.get(d["dept_code"], 0),
                "filled": filled.get(d["dept_code"], 0)} for d in depts]
    return render_template("admin/programmes.html", depts=listing, total=len(rows), year=year,
                           q=request.args.get("q", ""))


@bp.route("/programmes/open")
@admin_required
def programmes_open():
    """The department picker's Open: to that department's programmes."""
    code = (request.args.get("dept") or "").strip()
    if not code:
        flash("Choose a department first.", "error")
        return redirect(request.referrer or url_for("admin.all_programmes"))
    return redirect(url_for("admin.dept_programmes", dept_code=code))


@bp.route("/programmes/<dept_code>")
@admin_required
def dept_programmes(dept_code):
    """One department's programmes, with boxes to pick several and delete them."""
    from .access import is_full
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code}, _DEPT_FIELDS) or abort(404)
    year = _year()
    return render_template("admin/dept_programmes.html", dept=dept, rows=_programme_rows([dept], year),
                           year=year, can_delete=is_full(current_user()), choices=_dept_choices())


def _wipe_programmes(dept, codes):
    """Remove these programmes for good: from the department's list, from every
    year's Programmes offered, and everything filled and uploaded for them.
    Returns (records changed, files deleted)."""
    from .workflow import master_programmes
    db = get_db()
    dept_code = dept["dept_code"]
    codes = {c.strip().upper() for c in codes if c and c.strip()}
    master = [r for r in master_programmes(dept) if _row_code(r) not in codes]
    db.departments.update_one({"_id": dept["_id"]}, {"$set": {"programmes_master": master, "updated_at": now()}})
    stored, records = [], 0
    for sub in db.submissions.find({"dept_code": dept_code}):
        sets, unsets = {}, {}
        data = ((sub.get("stages") or {}).get("dept_info") or {}).get("data")
        if isinstance(data, dict) and isinstance(data.get("programmes_offered"), list):
            kept = [r for r in data["programmes_offered"] if not (isinstance(r, dict) and _row_code(r) in codes)]
            if len(kept) != len(data["programmes_offered"]):
                sets["stages.dept_info.data.programmes_offered"] = kept
        for key, parts in (sub.get("programmes") or {}).items():
            if str(key).upper() in codes:
                _stored_names(parts, stored)
                unsets[f"programmes.{key}"] = ""
        if sets or unsets:
            records += 1
            upd = {"$set": {**sets, "updated_at": now()}}
            if unsets:
                upd["$unset"] = unsets
            db.submissions.update_one({"_id": sub["_id"]}, upd)
    files = 0
    if stored:
        from .drive_store import trash_later
        found = list(db.files.find({"dept_code": dept_code, "stored_name": {"$in": sorted(set(stored))}}))
        trash_later([f.get("drive_id") for f in found])
        root = current_app.config["UPLOAD_ROOT"]
        for f in found:
            p = root / str(f.get("academic_year", "")) / dept_code / str(f.get("stage", "")) / f["stored_name"]
            try:
                p.unlink()
            except OSError:
                pass
        files = db.files.delete_many({"_id": {"$in": [f["_id"] for f in found]}}).deleted_count
    audit(_actor(), "programme.deleted", dept_code, {"programmes": sorted(codes), "records": records, "files": files})
    return records, files


@bp.post("/programmes/<dept_code>/<programme_code>/delete")
@admin_required
def programme_delete(dept_code, programme_code):
    """Remove one programme for good (All programmes › Delete)."""
    _full_admin_only()
    dept = get_db().departments.find_one({"dept_code": dept_code}) or abort(404)
    code = programme_code.strip().upper()
    back = redirect(url_for("admin.dept_programmes", dept_code=dept_code))
    if (request.form.get("confirm") or "").strip().upper() != code:
        flash(f"Type the programme code {code} to confirm. Nothing was deleted.", "error")
        return back
    _, files = _wipe_programmes(dept, [code])
    flash(f"{code} is deleted from {dept.get('dept_name')} for good, with everything filled for it "
          f"({files} file(s)).", "success")
    return back


@bp.post("/programmes/<dept_code>/delete-selected")
@admin_required
def programmes_delete_selected(dept_code):
    """Remove the ticked programmes of one department for good."""
    _full_admin_only()
    dept = get_db().departments.find_one({"dept_code": dept_code}) or abort(404)
    back = redirect(url_for("admin.dept_programmes", dept_code=dept_code))
    codes = sorted({c.strip().upper() for c in request.form.getlist("code") if c.strip()})
    if not codes:
        flash("Tick at least one programme. Nothing was deleted.", "error")
        return back
    if (request.form.get("confirm") or "").strip().upper() != "DELETE":
        flash("Type DELETE to confirm. Nothing was deleted.", "error")
        return back
    _, files = _wipe_programmes(dept, codes)
    flash(f"Deleted {len(codes)} programme(s) from {dept.get('dept_name')} for good: {', '.join(codes)} "
          f"({files} file(s)).", "success")
    return back


@bp.post("/settings/delete-all-data")
@admin_required
def delete_all_data():
    """Start every department afresh: delete what each has entered and
    uploaded — forms, files, comments, queries, notices — and its login, then
    issue every active department a new login (its name and campus, and a
    ten-character password). The departments and their programme lists stay."""
    import shutil
    _full_admin_only()
    db = get_db()
    if (request.form.get("confirm") or "").strip().upper() != "DELETE ALL":
        flash("Type DELETE ALL to confirm. Nothing was deleted.", "error")
        return redirect(url_for("admin.app_settings"))
    from .drive_store import trash_later
    trash_later([r.get("drive_id") for r in db.files.find({}, {"drive_id": 1})])
    counts = {col: db[col].delete_many({}).deleted_count
              for col in ("submissions", "files", "comments", "notifications", "versions", "queries", "people")}
    root = current_app.config["UPLOAD_ROOT"]
    for child in (root.iterdir() if root.is_dir() else []):
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
    # the old logins go, and with them who has signed in and agreed the terms
    counts["logins"] = db.users.delete_many({"role": "department"}).deleted_count
    db.departments.update_many({}, {"$unset": {
        "username": "", "initial_password": "", "credentials_generated_at": "", "credentials_generated_by": "",
        "first_login_at": "", "terms": "", "intro": ""}})
    made = 0
    for dept in list(db.departments.find({"active": True})):
        issue_department_login(db, dept, actor=_actor())
        made += 1
    counts["new_logins"] = made
    audit(_actor(), "data.deleted_all", detail=counts)
    flash(f"All department data is deleted ({counts['submissions']} record(s), {counts['files']} file(s), "
          f"{counts['logins']} old login(s)). {made} department(s) have a new login, listed below — "
          "print this sheet and give each department its slip.", "success")
    return redirect(url_for("admin.credential_sheet"))


@bp.post("/settings/remove-demo")
@admin_required
def remove_demo_data():
    """Remove the demo department and hide the demo tools, for going live."""
    _full_admin_only()
    from . import demo_dept
    db = get_db()
    had = bool(db.departments.find_one({"dept_code": demo_dept.CODE}))
    demo_dept.remove()
    import shutil
    root = current_app.config["UPLOAD_ROOT"]
    for year_dir in (root.iterdir() if root.is_dir() else []):
        folder = year_dir / demo_dept.CODE
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
    for col in ("comments", "versions", "queries"):
        db[col].delete_many({"dept_code": demo_dept.CODE})
    hide = request.form.get("show") != "1"
    db.settings.update_one({"_id": "app"}, {"$set": {"demo_hidden": hide}}, upsert=True)
    forget_cached()
    audit(_actor(), "demo.removed" if hide else "demo.shown", demo_dept.CODE)
    if hide:
        flash(("The demo department is removed and " if had else "") + "the demo tools are hidden.", "success")
    else:
        flash("The demo tools are shown again.", "success")
    return redirect(url_for("admin.app_settings"))
