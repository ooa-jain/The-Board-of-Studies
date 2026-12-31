"""
Server-side validation engine.

Nothing is trusted from the browser.  Every stage submission is re-validated
here against three layers:

  1. Field-level typing  — the `type`, `pattern`, `min`, `max`, `min_words`,
     `min_items` declarations in app/schema.py.
  2. Named rules         — the `rules` list on each section, dispatched to the
     RULES registry below.
  3. UGC Table 2         — the credit engine in app/ugc_rules.py.

Every issue is a dict:
    {level, section, row, field, message}
`level` is "error" (blocks submission) or "warning" (shown, does not block).
"""

from __future__ import annotations

import re
from datetime import date, datetime

from . import ugc_rules as U
from .schema import NON_CREDIT_GROUPS, STAGE_BY_KEY, mapping_title, mapping_value, programme_columns

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")

BLOOM_VERBS = {
    "remember", "recall", "define", "list", "identify", "name", "state", "describe",
    "understand", "explain", "summarise", "summarize", "interpret", "classify", "discuss",
    "apply", "demonstrate", "implement", "use", "solve", "compute", "execute", "illustrate",
    "analyse", "analyze", "differentiate", "compare", "examine", "investigate", "distinguish",
    "evaluate", "assess", "justify", "critique", "appraise", "judge", "recommend",
    "create", "design", "develop", "formulate", "construct", "compose", "build", "produce",
}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def issue(level, message, section=None, row=None, field=None):
    return {"level": level, "message": message, "section": section, "row": row, "field": field}


def err(message, **kw):
    return issue("error", message, **kw)


def warn(message, **kw):
    return issue("warning", message, **kw)


def _is_blank(v):
    return v is None or (isinstance(v, str) and not v.strip()) or v == []


def _num(v):
    if _is_blank(v):
        return None
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def _int(v):
    n = _num(v)
    return int(n) if n is not None and float(n).is_integer() else None


def _lines(v):
    if _is_blank(v):
        return []
    return [ln.strip() for ln in str(v).splitlines() if ln.strip()]


def _words(v):
    return len(str(v or "").split())


def _parse_date(v):
    if _is_blank(v):
        return None
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(v).strip(), fmt).date()
        except ValueError:
            continue
    return None


def _label(fdef):
    return fdef.get("label") or fdef.get("name")


# ---------------------------------------------------------------------------
# Layer 1 — field typing
# ---------------------------------------------------------------------------

def validate_field(fdef, value, section_key=None, row=None):
    """Validate one value against one field definition."""
    out = []
    name = fdef.get("name")
    label = _label(fdef)
    ftype = fdef.get("type", "text")
    where = {"section": section_key, "row": row, "field": name}

    if ftype in ("readonly", "fixed"):
        return out

    if ftype == "module_compare":
        # [{previous, revised, pct}, ...] — one entry per module
        mods = [m for m in (value or []) if isinstance(m, dict)] if isinstance(value, list) else []
        filled = [m for m in mods if str(m.get("revised") or "").strip()]
        if fdef.get("required") and not filled:
            out.append(err(f"{label} needs at least one module with its content.", **where))
        for k, m in enumerate(mods, start=1):
            if not str(m.get("revised") or "").strip() and str(m.get("previous") or "").strip():
                out.append(err(f"Module {k}: enter the module's content (or remove the module).",
                               **where))
            hrs = _num(m.get("hours"))
            if m.get("hours") not in (None, "") and (hrs is None or hrs < 0 or hrs > 200):
                out.append(err(f"Module {k}: hours must be a number of hours.", **where))
            pct = _num(m.get("pct"))
            if m.get("pct") not in (None, "") and (pct is None or pct < 0 or pct > 100):
                out.append(err(f"Module {k}: the % change must be between 0 and 100.", **where))
        return out

    if ftype == "name_list":
        # a programme's minors: names, each once
        items = value if isinstance(value, list) else []
        names = [str(x or "").strip() for x in items]
        seen = set()
        for n in names:
            if n and n.lower() in seen:
                out.append(err(f"{label}: “{n}” is listed twice.", **where))
            seen.add(n.lower())
        if fdef.get("required") and not any(names):
            out.append(err(f"{label}: add at least one.", **where))
        return out

    if ftype == "sos_tracks":
        # the School of Sciences: tracks, each with its streams; none is needed for submitting
        from .sos import tracks
        seen = set()
        for t in tracks(value):
            if not t["name"]:
                out.append(err(f"Name the track that has the streams {', '.join(t['streams'])}.", **where))
            for what, names in (("track", [t["name"]]), ("stream", t["streams"])):
                for n in names:
                    key = (what, "" if what == "track" else t["name"].lower(), n.lower())
                    if n and key in seen:
                        out.append(err(f"The {what} “{n}” is listed twice" + (f" under {t['name']}." if what == "stream" else "."),
                                       **where))
                    seen.add(key)
        return out

    if ftype == "track_tree":
        # the DSE basket: each track's sub-tracks, each named once; at least one in all
        tree = value if isinstance(value, dict) else {}
        named = 0
        for track, subs in tree.items():
            names = [str(x or "").strip() for x in (subs if isinstance(subs, list) else [])]
            named += sum(1 for n in names if n)
            seen = set()
            for n in names:
                if n and n.lower() in seen:
                    out.append(err(f"{track} track: the sub-track “{n}” is listed twice.", **where))
                seen.add(n.lower())
        if not named:
            out.append(warn("DSE basket: name at least one sub-track under Professional, Entrepreneurship "
                            "or Research.", **where))
        return out

    if ftype == "outcome_list":
        # a programme's POs (or PSOs): each one described, PO1 at least
        prefix = fdef.get("prefix") or ""
        items = value if isinstance(value, list) else []
        texts = [str((x.get("text") if isinstance(x, dict) else x) or "").strip() for x in items]
        if fdef.get("required") and not any(texts):
            out.append(err(f"{label}: describe {prefix}1.", **where))
        elif len(texts) > 1:
            for n, t in enumerate(texts, start=1):
                if not t:
                    out.append(err(f"{label}: describe {prefix}{n}, or remove it.", **where))
        if fdef.get("max_items") and len(texts) > fdef["max_items"]:
            out.append(err(f"{label}: at most {fdef['max_items']}.", **where))
        given = sum(1 for t in texts if t)
        if fdef.get("min_warn") and 0 < given < fdef["min_warn"]:
            out.append(warn(f"{label}: {given} given — the University's guidelines ask for "
                            f"{fdef['min_warn']} to {fdef.get('max_items') or fdef['min_warn']}.", **where))
        return out

    if _is_blank(value):
        if fdef.get("required") and not fdef.get("auto_index"):
            if ftype == "checkbox":
                out.append(err(f"{label} must be ticked.", **where))
            else:
                out.append(err(f"{label} is required.", **where))
        return out

    if ftype == "checkbox":
        if fdef.get("required") and value not in (True, "true", "on", 1, "1", "Yes"):
            out.append(err(f"{label} must be ticked.", **where))
        return out

    if ftype in ("integer", "number"):
        n = _num(value)
        if n is None:
            out.append(err(f"{label} must be a number. You typed “{value}”.", **where))
            return out
        if ftype == "integer" and not float(n).is_integer():
            out.append(err(f"{label} must be a whole number, not {value}.", **where))
            return out
        if fdef.get("min") is not None and n < fdef["min"]:
            out.append(err(f"{label} cannot be less than {fdef['min']}. You typed {value}.", **where))
        if fdef.get("max") is not None and n > fdef["max"]:
            out.append(err(f"{label} cannot be more than {fdef['max']}. You typed {value}.", **where))
        return out

    if ftype == "email":
        if not EMAIL_RE.match(str(value).strip()):
            out.append(err(f"{label} is not a valid email address. You typed “{value}”.", **where))
        return out

    if ftype == "date":
        if _parse_date(value) is None:
            out.append(err(f"{label} is not a valid date.", **where))
        return out

    if ftype == "select":
        opts = fdef.get("options") or []
        if opts and str(value) not in opts:
            out.append(err(f"{label} must be one of the listed choices. You chose “{value}”.", **where))
        return out

    if ftype == "file":
        return out

    # text / textarea / phone
    text = str(value).strip()
    pattern = fdef.get("pattern")
    if pattern and not re.match(pattern, text):
        hint = fdef.get("help") or ""
        out.append(err(f"{label} is not in the expected format. {hint}".strip(), **where))
    if fdef.get("min_words") and _words(text) < fdef["min_words"]:
        out.append(err(
            f"{label} needs at least {fdef['min_words']} words. You wrote {_words(text)}.", **where))
    if fdef.get("min_items"):
        n = len(_lines(text))
        if n < fdef["min_items"]:
            out.append(err(
                f"{label} needs at least {fdef['min_items']} entries, one per line. You gave {n}.",
                **where))
    return out


# ---------------------------------------------------------------------------
# Layer 2 — named section rules
# ---------------------------------------------------------------------------

def _rows(data, section_key):
    rows = (data or {}).get(section_key) or []
    return rows if isinstance(rows, list) else []


def _vals(data, section_key):
    v = (data or {}).get(section_key) or {}
    return v if isinstance(v, dict) else {}










def _unique_emails(rows, sk, message):
    seen, out = {}, []
    for i, r in enumerate(rows):
        e = str(r.get("email", "")).strip().lower()
        if not e:
            continue
        if e in seen:
            out.append(err(f"{message}. “{e}” appears in rows {seen[e] + 1} and {i + 1}.",
                           section=sk, row=i, field="email"))
        else:
            seen[e] = i
    return out


def r_experts_unique_emails(data, ctx, sk):
    return _unique_emails(_rows(data, sk), sk, "No two experts may share an email address")



def r_programme_duration_semesters(data, ctx, sk):
    out = []
    for i, r in enumerate(_rows(data, sk)):
        # semesters are no longer asked for; an older row may still carry them
        yrs, sems = _int(r.get("duration_years")), _int(r.get("semesters"))
        if yrs and sems and sems != yrs * 2:
            out.append(err(f"A {yrs}-year programme has {yrs * 2} semesters, not {sems}.",
                           section=sk, row=i, field="semesters"))
        deg = r.get("degree_level") or ""
        if deg.startswith("UG - 3 Year") and yrs != 3:
            out.append(err(f"“{deg}” must have a duration of 3 years.", section=sk, row=i,
                           field="duration_years"))
        if deg.startswith("UG - 4 Year") and yrs != 4:
            out.append(err(f"“{deg}” must have a duration of 4 years.", section=sk, row=i,
                           field="duration_years"))
    return out


def r_programme_unique_codes(data, ctx, sk):
    seen, out = {}, []
    for i, r in enumerate(_rows(data, sk)):
        c = str(r.get("programme_code", "")).strip().upper()
        if not c:
            continue
        if c in seen:
            out.append(err(f"Programme code “{c}” is used twice, in rows {seen[c] + 1} and {i + 1}.",
                           section=sk, row=i, field="programme_code"))
        else:
            seen[c] = i
    return out


def r_programmes_offered_valid(data, ctx, sk):
    """Department Information → Programmes offered.

    The department ticks the programmes it runs — one is enough, and the rest
    need no reason. A row the department added needs a code, a name and a
    degree, and no code may appear twice. At least one programme has to be
    ticked, because every later stage is filed per programme.
    """
    rows = _rows(data, sk)
    out, seen = [], {}
    for i, r in enumerate(rows):
        if r.get("source") == "new":
            if _is_blank(r.get("programme_name")):
                out.append(err(f"Programme {i + 1}: the new programme needs a name.",
                               section=sk, row=i, field="programme_name"))
            code = str(r.get("programme_code") or "").strip()
            if not code:
                out.append(err(f"Programme {i + 1}: the new programme needs a code.",
                               section=sk, row=i, field="programme_code"))
            elif not re.fullmatch(r"[A-Za-z0-9\-]{2,20}", code):
                out.append(err(f"Programme code “{code}” may use only letters, numbers and "
                               f"hyphens (2–20 characters).",
                               section=sk, row=i, field="programme_code"))
            if _is_blank(r.get("degree")):
                out.append(err(f"Programme {i + 1}: choose UG, PG or another degree level.",
                               section=sk, row=i, field="degree"))
        c = str(r.get("programme_code") or "").strip().upper()
        if c:
            if c in seen:
                out.append(err(f"Programme code “{c}” is listed twice.",
                               section=sk, row=i, field="programme_code"))
            seen.setdefault(c, i)
    if not any(r.get("decision") != "remove" for r in rows):
        out.append(err("Tick at least one programme — every later stage is filed "
                       "per programme.", section=sk))
    return out


# ---- credit engine --------------------------------------------------------

def _category_credits(data, ctx):
    """Credits per UGC Table 2 category, added up from the programme
    structure — only the courses on this programme's track count. An older
    draft that still holds a typed-in matrix is read as it was."""
    typed = _vals(data, "credit_summary")
    if typed and not _rows(data, "semester_structure"):
        return typed
    track = U.honours_track(ctx.get("degree_level"))
    out = {}
    for r in _rows(data, "semester_structure"):
        if not U.row_counts_for(r, track):
            continue
        key = U.NEP_CATEGORY_TO_KEY.get(r.get("nep_category"))
        cr = _num(r.get("credits"))
        if key and cr is not None:
            out[key] = out.get(key, 0) + cr
    return out


def r_ugc_table2_minimums(data, ctx, sk):
    """Check the credits in each category against UGC Table 2."""
    if ctx.get("flow"):
        return []                       # a "No UGC" department: nothing to match
    matrix = _category_credits(data, ctx)
    track = ctx.get("track")
    degree = ctx.get("degree_level")
    table = ctx.get("table2") or U.DEFAULT_TABLE_2
    if not track:
        return [warn("This programme is not a 3-year or 4-year UG programme, so UGC Table 2 "
                     "minimums were not applied.", section=sk)]
    out = []
    for row in table:
        spec = row.get(track) or {}
        key, label = row["key"], row["label"]
        entered = _num(matrix.get(key))
        applicable = bool(spec.get("applicable"))

        if key == "research" and degree == U.HONOURS_NO_RESEARCH:
            continue  # handled by r_ugc_research_or_lieu

        if not applicable:
            if entered:
                out.append(err(f"{label} does not apply to a {U.TRACKS[track]} programme, "
                               f"but you entered {int(entered)} credits.", section=sk, field=key))
            continue

        if entered is None:
            entered = 0

        lo, hi = spec.get("min"), spec.get("max")
        if lo is not None and entered < lo:
            out.append(err(f"{label}: {int(entered)} credits is below the UGC minimum of {lo} "
                           f"for a {U.TRACKS[track]} programme.", section=sk, field=key))
        if hi is not None and entered > hi:
            out.append(err(f"{label}: the UGC range is {lo} to {hi} credits. "
                           f"You entered {int(entered)}.", section=sk, field=key))
    return out


def r_ugc_total_credits(data, ctx, sk):
    if ctx.get("flow"):
        return []
    matrix = _category_credits(data, ctx)
    track = ctx.get("track")
    if not track:
        return []
    totals = ctx.get("totals") or U.DEFAULT_TOTALS
    required = totals.get(track)
    entered = sum(_num(v) or 0 for k, v in matrix.items() if k != "total")
    out = []
    if entered < required:
        out.append(err(f"Total credits come to {int(entered)}. A {U.TRACKS[track]} programme must "
                       f"award at least {required} credits — you are short by "
                       f"{int(required - entered)}.", section=sk, field="total"))
    elif entered > required * 1.15:
        out.append(warn(f"Total credits come to {int(entered)}, well above the {required} required "
                        f"for a {U.TRACKS[track]} programme. Confirm this is intended.",
                        section=sk, field="total"))
    return out


def r_ugc_research_or_lieu(data, ctx, sk):
    """Honours without research: 3 courses / 12 credits in lieu."""
    degree = ctx.get("degree_level")
    if degree != U.HONOURS_NO_RESEARCH or ctx.get("flow"):
        return []
    matrix = _vals(data, sk)
    lieu_credits = _num(matrix.get("in_lieu_credits"))
    lieu_courses = _int(matrix.get("in_lieu_courses"))
    rule = U.IN_LIEU_RULE
    out = []
    if lieu_credits != rule["credits"]:
        out.append(err(f"{rule['note']} Enter {rule['credits']} credits in lieu — "
                       f"you entered {'nothing' if lieu_credits is None else int(lieu_credits)}.",
                       section=sk, field="in_lieu_credits"))
    if lieu_courses != rule["courses"]:
        out.append(err(f"{rule['note']} Enter {rule['courses']} courses in lieu — "
                       f"you entered {'nothing' if lieu_courses is None else lieu_courses}.",
                       section=sk, field="in_lieu_courses"))
    return out


LONG_COURSES = ("Research Project / Dissertation", "Summer Internship", "Research / Thesis / Project / Patent")


def r_ltpe_credit_arithmetic(data, ctx, sk):
    if ctx.get("flow"):
        return []                 # a No UGC department: no credit rule, the tables add up what is entered
    cfg = U.DEFAULT_OTHER_RULES
    w = cfg["credit_from_hours"]
    tol = cfg["credit_arithmetic_tolerance"]
    out = []
    for i, r in enumerate(_rows(data, sk)):
        if _in_popup(r, ctx):
            continue
        if r.get("nep_category") in NON_CREDIT_GROUPS:
            # a non-credit course has contact hours but carries no credits
            if (_num(r.get("credits")) or 0) != 0:
                out.append(err(f"Course {r.get('course_code') or f'in row {i + 1}'} is a "
                               f"non-credit course, so its credits must be 0.",
                               section=sk, row=i, field="credits"))
            continue
        l, t, p, e = (_num(r.get(k)) for k in ("l", "t", "p", "e"))
        cr = _num(r.get("credits"))
        if None in (l, t, p, e) or cr is None:
            continue
        if cr == 0:
            continue        # no credits: a non-credit course, whose contact hours carry none
        expected = l * w["lecture"] + t * w["tutorial"] + p * w["practical"] + e * w["experiential"]
        if abs(expected - cr) > tol:
            out.append(err(
                f"Course {r.get('course_code') or f'in row {i + 1}'}: L-T-P-E of "
                f"{int(l)}-{int(t)}-{int(p)}-{int(e)} works out to {expected:g} credits, "
                f"but you entered {cr:g}.", section=sk, row=i, field="credits"))
        # a project, dissertation or internship is one course worth more than a taught course
        if cr > cfg["max_credits_per_course"] and r.get("nep_category") not in LONG_COURSES:
            out.append(err(f"Course {r.get('course_code') or f'in row {i + 1}'}: "
                           f"{cr:g} credits exceeds the {cfg['max_credits_per_course']}-credit "
                           f"ceiling for a single course.", section=sk, row=i, field="credits"))
    return out


def r_credit_marks_ratio(data, ctx, sk):
    """1 credit = 25 marks is the guideline, not a hard rule: the university's
    own curriculum sample gives 3-credit courses 100 marks. So it warns."""
    per = U.DEFAULT_OTHER_RULES["marks_per_credit"]
    out = []
    for i, r in enumerate(_rows(data, sk)):
        cr, tot = _num(r.get("credits")), _num(r.get("total_marks"))
        if not cr or tot is None:
            continue
        expected = cr * per
        if abs(expected - tot) > 0.01:
            out.append(warn(
                f"Course {r.get('course_code') or f'in row {i + 1}'}: {cr:g} credits would "
                f"usually carry {expected:g} marks (1 credit = {per} marks); this has {tot:g}.",
                section=sk, row=i, field="total_marks"))
    return out


def r_marks_add_up(data, ctx, sk):
    out = []
    for i, r in enumerate(_rows(data, sk)):
        cia, ese, tot = (_num(r.get(k)) for k in ("cia", "ese", "total_marks"))
        if _in_popup(r, ctx):
            tot = 100                 # its label is the row's title: "Major (DSE) 1"
        if None in (cia, ese, tot):
            continue
        if abs((cia + ese) - tot) > 0.01:
            out.append(err(
                f"Course {r.get('course_code') or f'in row {i + 1}'}: CA {cia:g} + ESE {ese:g} "
                f"= {cia + ese:g} — CA and ESE must total {tot:g}.",
                section=sk, row=i, field="total_marks"))
    return out


def r_semester_within_duration(data, ctx, sk):
    sems = ctx.get("semesters")
    if not sems or ctx.get("flow") or ctx.get("semester_limit"):       # the semesters the column allows
        return []
    out = []
    for i, r in enumerate(_rows(data, sk)):
        s = _int(r.get("semester"))
        # semesters 7-8 listed for Honours or Honours with Research are the
        # 4-year options of a UG programme
        if r.get("track") in ("Honours", "Honours with Research") and s and s <= 8:
            continue
        if s and s > sems:
            out.append(err(f"Semester {s} is outside this programme, which has {sems} semesters.",
                           section=sk, row=i, field="semester"))
    return out


def r_first_year_has_syllabus_and_revision(data, ctx, sk):
    """A semester 1 or 2 course always has a syllabus and a revision: neither
    can be marked No."""
    out = []
    for i, r in enumerate(_rows(data, sk)):
        if _int(r.get("semester")) not in (1, 2):
            continue
        for field, word in (("syllabus", "a syllabus"), ("revision", "a revision")):
            if r.get(field) == "No":
                out.append(err(f"{r.get('course_code') or f'Row {i + 1}'}: a semester 1 or 2 course "
                               f"always has {word} — set it to Yes.", section=sk, row=i, field=field))
    return out


def r_semester_within_batch(data, ctx, sk):
    """An earlier batch lists only the semesters Settings asks it for."""
    from .workflow import programme_batches, semester_words
    # a PG programme's semesters stop at its last (4)
    prog = {"degree_level": ctx.get("degree_level")} if ctx.get("degree_level") else None
    b = next((x for x in programme_batches(prog) if x["key"] == ctx.get("stage_key")), None)
    sems = (b or {}).get("semesters") or []
    if not sems:
        return []
    out = []
    for i, r in enumerate(_rows(data, sk)):
        s = _int(r.get("semester"))
        if s is not None and s not in sems:
            out.append(err(f"{r.get('course_code') or f'Row {i + 1}'}: semester {s} is not one of this "
                           f"batch's — it covers {semester_words(sems)}.", section=sk, row=i, field="semester"))
    return out


def r_unique_course_codes(data, ctx, sk):
    """A code may appear once per track: semester 7 of Honours and of
    Honours with Research often share courses."""
    seen, out = {}, []
    for i, r in enumerate(_rows(data, sk)):
        # an elective pair "A1 / A2" is two courses; each code counts
        for c in str(r.get("course_code") or "").upper().split("/"):
            c = c.strip()
            if not c:
                continue
            key = (c, str(r.get("track") or "All semesters"))
            if key in seen:
                out.append(err(f"Course code “{c}” is used twice, in rows {seen[key] + 1} and "
                               f"{i + 1}.", section=sk, row=i, field="course_code"))
            else:
                seen[key] = i
    return out


def r_category_totals_match_summary(data, ctx, sk):
    """Credits in the course grid must add up to the credit matrix in Section B."""
    matrix = _vals(data, "credit_summary")
    if not matrix:
        return []
    tally = {}
    track = U.honours_track(ctx.get("degree_level"))
    for r in _rows(data, sk):
        if not U.row_counts_for(r, track):
            continue
        key = U.NEP_CATEGORY_TO_KEY.get(r.get("nep_category"))
        cr = _num(r.get("credits"))
        if key and cr is not None:
            tally[key] = tally.get(key, 0) + cr
    out = []
    for key, declared in matrix.items():
        if key.startswith("in_lieu") or key == "total":
            continue
        d = _num(declared)
        if d is None:
            continue
        got = tally.get(key, 0)
        if abs(got - d) > 0.01:
            label = next((r["label"] for r in U.DEFAULT_TABLE_2 if r["key"] == key), key)
            out.append(err(
                f"{label}: Section B declares {d:g} credits but the courses you listed in "
                f"Section C add up to {got:g}.", section=sk, field=key))
    return out


def r_course_codes_known(data, ctx, sk):
    known = ctx.get("known_course_codes") or set()
    if not known:
        return []
    out = []
    for i, r in enumerate(_rows(data, sk)):
        c = str(r.get("course_code", "")).strip().upper()
        if c and c not in known:
            out.append(err(f"Course code “{c}” does not appear in the programme structure you "
                           f"saved in this programme's Curriculum.",
                           section=sk, row=i, field="course_code"))
    return out


def r_bloom_verbs_present(data, ctx, sk):
    out = []
    for i, r in enumerate(_rows(data, sk)):
        for j, line in enumerate(_lines(r.get("outcomes"))):
            first = re.sub(r"^(CO\s*\d+\s*[:.\-]?\s*)", "", line, flags=re.I).strip().split(" ")[0]
            if first.lower().strip(".,:") not in BLOOM_VERBS:
                out.append(warn(
                    f"Course {r.get('course_code') or f'row {i + 1}'}, outcome {j + 1} starts with "
                    f"“{first}”, which is not a Bloom's taxonomy action verb.",
                    section=sk, row=i, field="outcomes"))
    return out


def _course_name(r, i):
    return r.get("course_code") or r.get("course_title") or f"row {i + 1}"


def r_outcomes_have_bloom_levels(data, ctx, sk):
    """Every course outcome names the level of Bloom's Taxonomy it reaches (1-6)."""
    out = []
    for i, r in enumerate(_rows(data, sk)):
        cos = r.get("co_table")
        if not isinstance(cos, list):
            if _lines(r.get("outcomes")):        # an older sheet: the levels are still to choose
                out.append(err(f"Course {_course_name(r, i)}: choose each course outcome's Bloom's "
                               f"Taxonomy level.", section=sk, row=i, field="outcomes"))
            continue
        for n, c in enumerate(cos, 1):
            if not isinstance(c, dict) or not str(c.get("text") or "").strip():
                continue
            if str(c.get("bloom") or "") not in {"1", "2", "3", "4", "5", "6"}:
                out.append(err(f"Course {_course_name(r, i)}, CO {n}: choose its Bloom's Taxonomy level (1–6).",
                               section=sk, row=i, field="outcomes"))
    return out


def r_co_po_mapping_valid(data, ctx, sk):
    """The CO-PO-PSO Mapping holds 1, 2, 3 or – in each cell, every course
    outcome is mapped to at least one PO or PSO, and each mapped column has
    its Articulation, a number the department enters."""
    out = []
    for i, r in enumerate(_rows(data, sk)):
        cos = [c for c in (r.get("co_table") or []) if isinstance(c, dict) and str(c.get("text") or "").strip()] \
            if isinstance(r.get("co_table"), list) else []
        if not cos:
            continue
        rows = r.get("co_po") if isinstance(r.get("co_po"), list) else []
        # the programme's POs and PSOs, as its Curriculum has them
        cols = ctx.get("outcome_cols") or [n for n, _ in programme_columns({})]
        mapped = 0
        for n in range(1, len(cos) + 1):
            m = rows[n - 1] if n - 1 < len(rows) and isinstance(rows[n - 1], dict) else {}
            m = {k: m.get(k, "") for k in cols}
            bad = [k for k, v in m.items() if str(v).strip() not in ("", "-", "–", "1", "2", "3")]
            if bad:
                out.append(err(f"Course {_course_name(r, i)}, CO{n}: the mapping to {', '.join(bad)} must be "
                               f"1, 2, 3 or –.", section=sk, row=i, field="outcomes"))
            if any(str(v).strip() in ("1", "2", "3") for v in m.values()):
                mapped += 1
            else:
                out.append(warn(f"Course {_course_name(r, i)}, CO{n} is not mapped to any PO or PSO.",
                                section=sk, row=i, field="outcomes"))
        if not mapped:
            out.append(err(f"Course {_course_name(r, i)}: fill in its {mapping_title(cols)}.",
                           section=sk, row=i, field="outcomes"))
            continue
        # the Articulation row: a number for each column something is mapped to
        art = r.get("articulation") if isinstance(r.get("articulation"), dict) else {}
        used = [k for k in cols if any(isinstance(m, dict) and str(m.get(k) or "").strip() in ("1", "2", "3")
                                       for m in rows[:len(cos)])]
        missing = [k for k in used if not str(art.get(k) or "").strip()]
        if missing:
            out.append(err(f"Course {_course_name(r, i)}: enter the Articulation of {', '.join(missing)}.",
                           section=sk, row=i, field="outcomes"))
        wrong = [k for k in cols if str(art.get(k) or "").strip() and mapping_value(art.get(k)) is None]
        if wrong:
            out.append(err(f"Course {_course_name(r, i)}: the Articulation of {', '.join(wrong)} must be a number.",
                           section=sk, row=i, field="outcomes"))
    return out


def r_co_po_wellformed(data, ctx, sk):
    pat = re.compile(r"^(CO\d+\s*-\s*(PO|PSO)\d+\s*\([123]\)\s*,?\s*)+$", re.I)
    out = []
    for i, r in enumerate(_rows(data, sk)):
        v = str(r.get("co_po_map", "")).strip()
        if v and not pat.match(v):
            out.append(err(
                f"Course {r.get('course_code') or f'row {i + 1}'}: CO-PO mapping must look like "
                f"“CO1-PO1(3), CO2-PSO1(2)”. Strength must be 1, 2 or 3.",
                section=sk, row=i, field="co_po_map"))
    return out


def r_revision_change_needs_justification(data, ctx, sk):
    out = []
    for i, r in enumerate(_rows(data, sk)):
        changed = (str(r.get("existing_title", "")).strip() != str(r.get("revised_title", "")).strip()
                   or _num(r.get("existing_credits")) != _num(r.get("revised_credits")))
        if changed and _words(r.get("justification")) < 10:
            out.append(err(f"Row {i + 1}: this course changed, so the justification must be at "
                           f"least 10 words.", section=sk, row=i, field="justification"))
    return out


def r_revision_percent_threshold(data, ctx, sk):
    thr = U.DEFAULT_OTHER_RULES["revision_benchmark_threshold"]
    out = []
    for i, r in enumerate(_rows(data, sk)):
        p = _num(r.get("percent_changed"))
        if p is not None and p >= thr and _is_blank(r.get("benchmark")):
            out.append(err(f"Row {i + 1}: a revision of {p:g}% needs benchmarking evidence "
                           f"(anything at or above {thr}%).", section=sk, row=i, field="benchmark"))
    return out


def r_all_stakeholder_groups_present(data, ctx, sk):
    need = {"Faculty", "Student", "Alumni", "Employer", "Industry", "Academic Peer"}
    have = {r.get("source") for r in _rows(data, sk)}
    missing = sorted(need - have)
    if missing:
        return [err("Feedback is missing from these stakeholder groups: " + ", ".join(missing),
                    section=sk)]
    return []


def r_feedback_date_within_year(data, ctx, sk):
    out = []
    today = date.today()
    for i, r in enumerate(_rows(data, sk)):
        d = _parse_date(r.get("collected_on"))
        if d and d > today:
            out.append(err(f"Row {i + 1}: feedback cannot be collected on a future date.",
                           section=sk, row=i, field="collected_on"))
        elif d and (today - d).days > 730:
            out.append(warn(f"Row {i + 1}: this feedback is more than two years old.",
                            section=sk, row=i, field="collected_on"))
    return out


def r_notice_seven_days(data, ctx, sk):
    v = _vals(data, sk)
    days = U.DEFAULT_OTHER_RULES["meeting_notice_days"]
    nd, md = _parse_date(v.get("notice_date")), _parse_date(v.get("meeting_date"))
    if nd and md:
        gap = (md - nd).days
        if gap < days:
            return [err(f"The notice must be circulated at least {days} days before the meeting. "
                        f"Yours went out {gap} day(s) before.", section=sk, field="notice_date")]
    return []


def r_quorum_met(data, ctx, sk):
    v = _vals(data, sk)
    present, absent = _int(v.get("members_present")), _int(v.get("members_absent"))
    if present is None or absent is None:
        return []
    total = present + absent
    if total and present / total < U.DEFAULT_OTHER_RULES["quorum_fraction"]:
        return [err(f"Quorum was not met: {present} of {total} members attended. "
                    f"More than half must be present.", section=sk, field="members_present")]
    return []


def r_approval_chain_order(data, ctx, sk):
    rows = _rows(data, sk)
    out, prev_d, prev_l = [], None, None
    for i, r in enumerate(rows):
        d = _parse_date(r.get("approved_on"))
        if d and prev_d and d < prev_d:
            out.append(err(f"“{r.get('level')}” is dated {d}, before “{prev_l}” on {prev_d}. "
                           f"Approvals must run in order.", section=sk, row=i, field="approved_on"))
        if d:
            prev_d, prev_l = d, r.get("level")
    return out


def r_approval_after_meeting(data, ctx, sk):
    md = _parse_date(((ctx.get("prior") or {}).get("meeting_docs") or {})
                     .get("meeting", {}).get("meeting_date"))
    if not md:
        return []
    out = []
    for i, r in enumerate(_rows(data, sk)):
        d = _parse_date(r.get("approved_on"))
        if d and d < md:
            out.append(err(f"“{r.get('level')}” is dated {d}, before the Board of Studies meeting "
                           f"on {md}.", section=sk, row=i, field="approved_on"))
    return out


def r_plan_applicable_needs_detail(data, ctx, sk):
    out = []
    for i, r in enumerate(_rows(data, sk)):
        if r.get("applicable") == "Yes":
            if _is_blank(r.get("owner")):
                out.append(err(f"“{r.get('item')}” is marked applicable, so it needs an owner.",
                               section=sk, row=i, field="owner"))
            if _is_blank(r.get("target_date")):
                out.append(err(f"“{r.get('item')}” is marked applicable, so it needs a target date.",
                               section=sk, row=i, field="target_date"))
    return out


def r_batch_has_courses(data, ctx, sk):
    """An earlier batch lists at least one of its courses."""
    if not _rows(data, sk):
        return [err("List this batch's courses — at least one row.", section=sk)]
    return []


def r_dse_basket_matches_structure(data, ctx, sk):
    """Each DSE basket course stands for a Track course of the programme
    structure in its semester (a sub-track's k-th course there, the k-th
    Track course), and carries the same credits."""
    from .schema import track_slots
    structure = _rows(data, "semester_structure")
    out, seen = [], {}
    for i, r in enumerate(_rows(data, sk)):
        if not r.get("semester") or r.get("slot_id"):
            continue                       # a slot's course: checked against its slot (slot_courses)
        name = r.get("course_title") or r.get("course_code") or f"row {i + 1}"
        group = (str(r.get("elective_track") or "").strip(), str(r.get("elective_subtrack") or "").strip(),
                 _num(r.get("semester")))
        k = seen[group] = seen.get(group, -1) + 1
        slots = track_slots(structure, r.get("semester"))
        if not slots:
            out.append(warn(f"DSE basket: “{name}” is in semester {r['semester']}, but the programme structure "
                            f"has no Track course in that semester.", section=sk, row=i, field="semester"))
            continue
        mine = _num(r.get("credits"))
        wants = [_num(s.get("credits")) for s in slots]
        slot, want = (slots[k], wants[k]) if k < len(slots) else (slots[-1], wants[-1])
        if want is None or mine == want or (k >= len(slots) and mine in wants):
            continue
        fmt = lambda v: f"{'?' if v is None else f'{v:g}'} credits"
        out.append(warn(f"DSE basket: “{name}” should match “{slot.get('course_title')}” in the programme "
                        f"structure — {fmt(want)}; it has {fmt(mine)}.", section=sk, row=i, field="credits"))
    return out


def r_no_honours_semesters(data, ctx, sk):
    """A department with no Honours (Admin › Rules & UGC): semesters 1 to 6 only."""
    out = []
    for i, r in enumerate(data.get(sk) or []):
        if not isinstance(r, dict):
            continue
        try:
            sem = int(float(r.get("semester")))
        except (TypeError, ValueError):
            continue
        if sem > 6:
            out.append(issue("error", f"No Honours: semesters 1 – 6 only — “{r.get('course_title') or r.get('course_code') or 'this course'}” "
                                      f"is in semester {sem}.", section=sk, row=i, field="semester"))
    return out


def r_slot_courses(data, ctx, sk):
    """Each slot of the programme structure (Minor 1, Track Specialisation 1 …)
    has its courses in this annexure; each course here belongs to a slot that
    is still there, and (Minors) carries its credits."""
    from .schema import slot_kind, slot_rows
    mode = ctx.get("slot_mode") or ctx.get("track_mode")     # a PG programme's: "pg"
    if not mode:
        return []
    structure = ctx.get("slot_from") or "semester_structure"         # an earlier batch's: batch_courses
    slots = slot_rows(_rows(data, structure), mode)
    by_id = {sid: (label, row) for sid, label, row in slots}
    rows = _rows(data, sk)
    out = []
    for i, r in enumerate(rows):
        sid = str(r.get("slot_id") or "")
        if not sid:
            continue
        name = r.get("course_title") or r.get("course_code") or f"row {i + 1}"
        if sid not in by_id:
            out.append(warn(f"“{name}” was offered in a slot the programme structure no longer has — "
                            f"remove it, or choose its slot again.", section=sk, row=i, field="slot"))
            continue
        label, slot = by_id[sid]
        if not slot_kind(mode)["tracks"] and _num(slot.get("credits")) is not None \
                and _num(r.get("credits")) != _num(slot.get("credits")):
            out.append(warn(f"“{name}” ({label}) should carry the {_num(slot.get('credits')):g} credits "
                            f"of {label} in the programme structure.", section=sk, row=i, field="credits"))
        # the School of Sciences: a Minor's course with its own L-T-P-E carries its row's credits
        due, cr = _due_credits(r) if ctx.get("sos") else None, _num(slot.get("credits"))
        if due is not None and cr and abs(due - cr) > U.DEFAULT_OTHER_RULES["credit_arithmetic_tolerance"]:
            out.append(err(f"“{name}” ({label}): L-T-P-E works out to {due:g} credits, but {label} has {cr:g}.",
                           section=sk, row=i, field="e"))
    have = {str(r.get("slot_id") or "") for r in rows}
    for sid, label, slot in slots:
        # a row with a course of its own (a pack's elective) is that course: it has no pop-up
        # (Law's DSE, the Honours specialisation, may stay empty)
        if ctx.get("law"):
            continue
        if sid not in have and not str(slot.get("course_code") or "").strip():
            out.append(warn(f"{label} (semester {slot.get('semester') or '?'}) has no courses yet — "
                            f"open it from the programme structure (→ Courses) and add them.",
                            section=structure, row=None))
    return out


def _in_popup(row, ctx):
    """A School of Sciences row whose courses are typed in its pop-up."""
    if not ctx.get("sos"):
        return False
    from .sos import is_choice
    return is_choice(row)


def _popup_asks(row, data, ctx):
    """What a pop-up row itself is asked: its semester and category and, once
    it has courses, its credits and marks — none in an odd semester of
    SEC (TD/PCL). None for any other row."""
    if not _in_popup(row, ctx):
        return None
    from .sos import courses_of, no_credit
    asks = ("semester", "nep_category")
    return asks if no_credit(row) or not courses_of(data, row.get("slot_id")) else asks + ("credits", "cia", "ese")


def _due_credits(row):
    """The credits a course's own L-T-P-E works out to; None when it is not whole."""
    w = U.DEFAULT_OTHER_RULES["credit_from_hours"]
    hours = [_num(row.get(k)) for k in ("l", "t", "p", "e")]
    return None if None in hours else sum(
        h * w[k] for h, k in zip(hours, ("lecture", "tutorial", "practical", "experiential")))


def r_choice_courses(data, ctx, sk):
    """Law: an Optional or Honours row may stay empty, and its L-T-P-E, credits
    and marks are checked on the row. The School of Sciences: each Major (DSE), SEC (TD/PCL) and
    Multi-Disciplinary row has its courses. The credits are the row's (a
    student takes one course), and each course's L-T-P-E works out to them —
    but for SEC (TD/PCL), whose even semester may carry the credits of both."""
    from .law import CHOICE as LAW_ROWS
    from .sos import CHOICE, SEC_TD, choice_rows, courses_of
    law = bool(ctx.get("law"))
    source = "semester_structure" if ctx.get("stage_key") == "prog_curriculum" else "batch_courses"
    cfg = U.DEFAULT_OTHER_RULES
    all_, out = _rows(data, sk), []
    for sid, label, row in choice_rows(_rows(data, source), LAW_ROWS if law else CHOICE):
        where = f"{label} (semester {row.get('semester') or '?'})"
        at = next((i for i, r in enumerate(_rows(data, source)) if r is row), None)
        courses = courses_of(data, sid)
        if not courses and law:
            continue
        if not courses:
            out.append(err(f"{where} has no courses yet — open it (→ Courses) and add them.",
                           section=source, row=at, field="course_title"))
            continue
        cr = _num(row.get("credits"))
        if not law and cr is not None and cr > cfg["max_credits_per_course"]:
            out.append(err(f"{where}: {cr:g} credits exceeds the {cfg['max_credits_per_course']}-credit "
                           "ceiling for a single course.", section=source, row=at, field="credits"))
        seen = set()
        for c in courses:
            i = next(k for k, x in enumerate(all_) if x is c)
            name = c.get("course_code") or c.get("course_title") or "a course"
            code = str(c.get("course_code") or "").strip().upper()
            if code and code in seen:
                out.append(err(f"{where}: course code “{code}” is used twice.", section=sk, row=i, field="course_code"))
            seen.add(code)
            due = None if law else _due_credits(c)
            if due is not None and cr and row.get("nep_category") != SEC_TD \
                    and abs(due - cr) > cfg["credit_arithmetic_tolerance"]:
                out.append(err(f"{where}, {name}: L-T-P-E works out to {due:g} credits, but the row has {cr:g}.",
                               section=sk, row=i, field="e"))
    return out


def r_law_courses(data, ctx, sk):
    """Law: a course's hours and credits are asked, unless it is a No Credit
    course; a wrong hours split in the LL.B. is a note, not a stop."""
    from .law import no_credit
    w = U.DEFAULT_OTHER_RULES["credit_from_hours"]
    out = []
    for i, r in enumerate(_rows(data, sk)):
        if no_credit(r):
            continue
        name = r.get("course_code") or r.get("course_title") or f"in row {i + 1}"
        left = [k.upper() if len(k) == 1 else "Credits" for k in ("l", "t", "p", "e", "credits") if _num(r.get(k)) is None]
        if left:
            out.append(err(f"Course {name}: enter {', '.join(left)} — or choose No Credit if it carries none.",
                           section=sk, row=i, field="l" if left[0] != "Credits" else "credits"))
        elif ctx.get("flow"):
            due = sum(_num(r.get(k)) * w[n] for k, n in (("l", "lecture"), ("t", "tutorial"), ("p", "practical"),
                                                         ("e", "experiential")))
            if abs(due - _num(r.get("credits"))) >= 0.01:
                out.append(warn(f"Course {name}: L-T-P-E works out to {due:.3g} credits, and {_num(r.get('credits')):g} "
                                f"is entered. You can still submit.", section=sk, row=i, field="credits"))
    return out


def r_law_po_map(data, ctx, sk):
    """Law: each course entered is mapped to each programme outcome."""
    from .law import po_gaps
    return [err(m, section=sk) for m in po_gaps(data, not ctx.get("flow"))]


RULES = {name[2:]: fn for name, fn in list(globals().items())
         if name.startswith("r_") and callable(fn)}


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------

def validate_stage(stage_key: str, data: dict, ctx: dict | None = None):
    """Validate one stage payload. Returns (issues, summary)."""
    ctx = {**(ctx or {}), "stage_key": stage_key}
    stage = STAGE_BY_KEY.get(stage_key)
    if not stage:
        return [err(f"Unknown stage “{stage_key}”.")], {"errors": 1, "warnings": 0}

    issues = []
    data = data or {}
    # a PG programme's Curriculum is the PG Course Matrix: its own course groups
    from .schema import for_level, category_groups
    deg = ((data.get("details") or {}) if isinstance(data.get("details"), dict) else {}).get("degree_level") \
        or ctx.get("degree_level")
    stage = for_level(stage, deg)
    # a No UGC department: one flow, its own course categories, no credit rule
    flow = bool(ctx.get("flow")) and stage_key == "prog_curriculum"
    if flow:
        from .schema import flow_stage
        stage = flow_stage(stage)
    # an FET department's earlier batch: the current batch's course categories
    as_current = bool(ctx.get("batch_flow")) and bool(stage.get("existing_batch"))
    if as_current:
        from .schema import batch_flow_stage
        stage = batch_flow_stage(stage)
    from .schema import LAW_UG, with_semesters
    if stage_key == "prog_curriculum" and stage.get("level") != "PG" and (deg == LAW_UG or ctx.get("semester_limit")):
        stage = with_semesters(stage, 10)        # a Law UG or an FET UG programme: semesters 1 to 10
    if ctx.get("tracks") and stage_key == "prog_curriculum":
        # Tracks and Sub-tracks (Admin › Track based rules)
        from .schema import with_dse_basket
        stage = with_dse_basket(stage, ctx.get("track_mode") or "flow")
    elif ctx.get("tracks") and stage.get("existing_batch"):
        # a BCA programme's earlier batch: its tracks too
        from .schema import with_batch_tracks
        stage = with_batch_tracks(stage, ctx.get("track_mode") or "flow")
    if stage_key == "prog_curriculum" and ctx.get("track_mode"):
        from .schema import with_slots
        stage = with_slots(stage, ctx["track_mode"])
    law = bool(ctx.get("law")) and stage_key == "prog_curriculum"
    if stage_key == "prog_curriculum" and ctx.get("no_stream") and not law:
        from .schema import without_top_dse
        stage = without_top_dse(stage)
    if stage_key == "prog_curriculum" and ctx.get("no_honours"):
        from .schema import without_honours
        stage = without_honours(stage)
    if stage.get("existing_batch") and not ctx.get("tracks"):
        # an earlier batch of Sem 3–4: the Minor buckets (a PG programme's Specialisation Electives)
        from .schema import batch_has_slots, is_pg, with_batch_slots
        from .workflow import programme_batches
        b = next((x for x in programme_batches({"degree_level": deg, "batch_semesters": ctx.get("batch_semesters")} if deg else None)
                  if x["key"] == stage_key), None)
        if b and batch_has_slots(b["semesters"]):
            stage = with_batch_slots(stage, "pg" if is_pg(deg) else "flow_plain" if as_current else "ugc")
    if law:
        from .law import law_stage
        stage = law_stage(stage, data, {k: ctx.get(k) for k in ("programme_name", "programme_code", "degree_level")})
    elif ctx.get("law") and stage.get("existing_batch"):
        from .law import law_choice
        stage = law_choice(stage, data, {"degree_level": deg, **{k: ctx.get(k) for k in ("programme_name", "programme_code")}})
    sos = bool(ctx.get("sos"))
    if sos:
        from .sos import FIGURES, no_credit, sos_stage
        stage = sos_stage(stage)
    if stage.get("slots"):
        # whose slot rows these are: the department's mode, or a PG programme's own
        ctx["slot_mode"] = stage["slots"].get("mode")
        ctx["slot_from"] = stage["slots"].get("from") or "semester_structure"
    # an upload box the Office has made not mandatory
    from .keyword_match import relax
    stage = relax(stage)
    if stage_key == "prog_curriculum":
        data = category_groups(data, deg, flow=flow, law=law, sos=sos)
    elif stage.get("existing_batch"):
        data = category_groups(data, deg, "batch_courses", flow=as_current, sos=sos,
                               law="earlier" if ctx.get("law") else False)

    for section in stage.get("sections", []):
        sk = section["key"]
        stype = section.get("type", "fields")
        if section.get("frozen"):
            # the Office's own record, not the department's to correct
            continue

        if stype == "table":
            rows = _rows(data, sk)
            min_rows = section.get("min_rows", 0)
            if len(rows) < min_rows:
                issues.append(err(
                    f"{section['title']} needs at least {min_rows} row(s). You have {len(rows)}.",
                    section=sk))
            for i, row in enumerate(rows):
                popup = _popup_asks(row, data, ctx)
                if ctx.get("law") and stage.get("existing_batch") and sk == "batch_courses":
                    from .law import no_credit as law_no_credit
                    if law_no_credit(row):          # no hours, credits or marks to ask
                        popup = ("semester", "nep_category", "course_code", "course_title", "course_type")
                for col in section.get("columns", []):
                    if popup and col["name"] not in popup:
                        continue          # its courses are checked in their pop-up (choice_courses)
                    if sos and col["name"] in FIGURES and no_credit(row):
                        continue
                    issues += validate_field(col, row.get(col["name"]), sk, i)

        elif stype == "credit_matrix":
            pass  # handled entirely by the named UGC rules below

        elif stype == "programme_list":
            pass  # rows are checked by the section's rule

        else:
            vals = _vals(data, sk)
            for f in section.get("fields", []):
                # a field the department has said does not apply (PSOs not applicable)
                if f.get("unless") and vals.get(f["unless"]) in (True, "true", "on", 1, "1", "Yes"):
                    continue
                issues += validate_field(f, vals.get(f["name"]), sk, None)

        for rule_name in section.get("rules", []) or []:
            fn = RULES.get(rule_name)
            if fn:
                try:
                    issues += fn(data, ctx, sk) or []
                except Exception as exc:  # a rule must never take the page down
                    issues.append(warn(f"Rule “{rule_name}” could not be evaluated: {exc}",
                                       section=sk))

    summary = {
        "errors": sum(1 for i in issues if i["level"] == "error"),
        "warnings": sum(1 for i in issues if i["level"] == "warning"),
    }
    return issues, summary


def build_context(submission: dict, programme: dict | None = None, rules_doc: dict | None = None):
    """Assemble the context a stage validation needs from the stored submission."""
    ctx = {
        "prior": {k: v.get("data", {}) for k, v in (submission.get("stages") or {}).items()},
        "table2": (rules_doc or {}).get("table2") or U.DEFAULT_TABLE_2,
        "totals": (rules_doc or {}).get("totals") or U.DEFAULT_TOTALS,
    }
    if programme:
        deg = programme.get("degree_level")
        ctx["degree_level"] = deg
        ctx["sos"] = bool(programme.get("sos"))
        ctx["law"], ctx["programme_name"] = bool(programme.get("law")), programme.get("programme_name")
        ctx["batch_semesters"] = programme.get("batch_semesters")
        # a "No UGC" department's UG programme: one flow, no UGC Table 2
        try:
            from .db import get_db
            from .schema import batch_flow, is_flow, is_pg
            dept = get_db().departments.find_one({"dept_code": submission.get("dept_code")},
                                                 {"credit_rules": 1, "school": 1, "faculty": 1, "dept_code": 1, "test_mode": 1,
                                                  "track_mode": 1, "honours": 1, "dept_name": 1}) \
                if submission.get("dept_code") else None
            ctx["flow"] = is_flow(dept) and not is_pg(deg)
            ctx["batch_flow"] = batch_flow(dept, deg)
            from .schema import has_tracks, track_mode
            # Tracks and Sub-tracks: a BCA programme's only
            ctx["tracks"] = has_tracks(dept, programme) and not is_pg(deg)
            ctx["track_mode"] = track_mode(dept, programme) if not is_pg(deg) else None
            from .schema import honours_on, semester_limit
            ctx["semester_limit"] = semester_limit(dept, deg)
            ctx["no_honours"] = not honours_on(dept) and not is_pg(deg) and not ctx["law"]     # an LL.B. runs five years
            from .schema import no_top_dse
            ctx["no_stream"] = no_top_dse(dept) and not is_pg(deg)     # Law and Allied Healthcare
        except Exception:
            ctx["flow"] = False
        ctx["track"] = U.get_track(deg)
        yrs = _int(programme.get("duration_years"))
        ctx["semesters"] = _int(programme.get("semesters")) or (yrs * 2 if yrs else None)
        ctx["programme_code"] = programme.get("programme_code")

        curric = ((submission.get("programmes") or {})
                  .get(programme.get("programme_code"), {})
                  .get("prog_curriculum", {}).get("data", {}))
        # an elective pair "A1 / A2" in the structure is two courses
        # the CO-PO-PSO Mapping's columns: the programme's POs and PSOs
        ctx["outcome_cols"] = [n for n, _ in programme_columns(curric.get("profile") or {})]
        ctx["known_course_codes"] = {
            code.strip().upper()
            for r in (curric.get("semester_structure") or [])
            for code in str(r.get("course_code") or "").split("/")
            if code.strip()
        }
        if ctx["known_course_codes"]:
            from .workflow import popup_courses      # the courses typed in the pop-ups too
            ctx["known_course_codes"] |= {str(c.get("course_code") or "").strip().upper()
                                          for c in popup_courses(curric) if isinstance(c, dict)} - {""}
    return ctx
