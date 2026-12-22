"""Replicate from another programme, a page at a time, and each course's
revision done in the Syllabus:

- Curriculum: "Do you want to replicate?" — only the Curriculum is copied,
  keep or start over, with the seconds it saved;
- Syllabus: the newly added courses, and the same course in other
  programmes, to replicate one or all (the course keeps its own Course
  Information; its CO-PO mapping comes along only when the POs and PSOs are the same);
- each course's revision (more or less than 30%, each module's % of
  change) is done in the Syllabus; Course Revision is built from it and has
  no page of its own; the Syllabus is not submitted until every course's
  revision is answered."""

from test_workflow import login, make_department

A, B = "BCMREG", "BBAREG"


def _year(app):
    from app.db import settings
    with app.app_context():
        return settings().get("academic_year") or app.config["ACADEMIC_YEAR"]


def _course(code, title, text="Journal, ledger, trial balance"):
    return {"course_code": code, "course_title": title, "outcomes": "CO1 text",
            "objectives": "To explain", "co_table": [{"text": "Apply ledger rules", "bloom": "3"}],
            "co_po": [{"PO1": "3"}], "articulation": {"PO1": "3"},
            "modules": [{"title": "Ledgers", "hours": 12, "revised": text},
                        {"title": "Balances", "hours": 12, "revised": text + " again"}],
            "books": "A book", "text_books": "A text"}


def _setup(app, with_b_curriculum=False):
    from app.db import get_db, now
    from app.workflow import batches, get_or_create_submission, save_draft
    u, p = make_department(app, "COM")
    year = _year(app)
    with app.app_context():
        db = get_db()
        sub = get_or_create_submission("COM", year)
        db.submissions.update_one({"_id": sub["_id"]}, {"$set": {"stages.dept_info": {
            "status": "submitted", "updated_at": now(),
            "data": {"programmes_offered": [
                {"programme_code": A, "programme_name": "Bachelor of Commerce", "degree": "UG", "decision": "keep"},
                {"programme_code": B, "programme_name": "Bachelor of Business Administration", "degree": "UG",
                 "decision": "keep"}]}}}})
        structure = [{"semester": 1, "course_code": "26COM1C01", "course_title": "Accounting", "credits": 4,
                      "ltpe": "4-0-0-0"},
                     {"semester": 1, "course_code": "26COM1C02", "course_title": "Economics", "credits": 3,
                      "ltpe": "3-0-0-0"}]
        save_draft("COM", year, "prog_curriculum",
                   {"details": {"degree_level": "UG - 3 Year"}, "semester_structure": structure}, A)
        if with_b_curriculum:
            # B teaches Accounting too (another year's code), and a course of its own, with other credits
            save_draft("COM", year, "prog_curriculum",
                       {"details": {"degree_level": "UG - 3 Year"}, "semester_structure": [
                           {"semester": 2, "course_code": "27COM1C01", "course_title": "Accounting", "credits": 5,
                            "l": 5, "t": 0, "p": 0, "e": 0},
                           {"semester": 1, "course_code": "26BBA1C09", "course_title": "Marketing", "credits": 3,
                            "ltpe": "3-0-0-0"}]}, B)
        save_draft("COM", year, "prog_syllabus",
                   {"courses": [_course("26COM1C01", "Accounting"), _course("26COM1C02", "Economics")]}, A)
        # B's earlier batch had Accounting (its previous version)
        old = batches()["existing"]
        if old and with_b_curriculum:
            save_draft("COM", year, old[-1]["key"],
                       {"courses": [_course("25COM1C01", "Accounting", "Old ledger text")]}, B)
    return u, p, year


def _sub(app, year):
    from app.db import get_db
    with app.app_context():
        return get_db().submissions.find_one({"dept_code": "COM", "academic_year": year})


def _part(sub, code, key):
    return ((sub.get("programmes") or {}).get(code) or {}).get(key) or {}


def test_curriculum_asks_to_replicate_and_copies_only_the_curriculum(app, client):
    u, p, year = _setup(app)
    login(client, u, p)
    page = client.get(f"/department/stage/prog_curriculum/{B}").get_data(as_text=True)
    assert "replicate.js" in page and f"/department/api/programme/{B}/replicate/curriculum" in page
    assert not _part(_sub(app, year), B, "prog_curriculum").get("data")
    r = client.post(f"/department/api/programme/{B}/replicate/curriculum", json={"source": A}).get_json()
    assert r["ok"] and r["result"] == "copied" and r["seconds"] > 0 and "2 courses" in r["detail"]
    sub = _sub(app, year)
    cur = _part(sub, B, "prog_curriculum")["data"]
    assert [x["course_code"] for x in cur["semester_structure"]] == ["26COM1C01", "26COM1C02"]
    # only the Curriculum
    assert not _part(sub, B, "prog_syllabus").get("data")
    with app.app_context():
        from app.db import get_db
        assert get_db().audit.find_one({"action": "programme.replicate"})


def test_curriculum_keep_adds_only_what_is_missing_and_start_over_replaces(app, client):
    u, p, year = _setup(app, with_b_curriculum=True)
    login(client, u, p)
    url = f"/department/api/programme/{B}/replicate/curriculum"
    r = client.post(url, json={"source": A, "mode": "keep"}).get_json()
    assert r["result"] == "merged" and "1 course added" in r["detail"]
    codes = [x["course_code"] for x in _part(_sub(app, year), B, "prog_curriculum")["data"]["semester_structure"]]
    assert codes == ["27COM1C01", "26BBA1C09", "26COM1C02"]      # its own stay; Accounting already there
    r = client.post(url, json={"source": A, "mode": "keep"}).get_json()
    assert r["result"] == "kept" and r["seconds"] == 0
    r = client.post(url, json={"source": A, "mode": "replace"}).get_json()
    assert r["result"] == "copied"
    codes = [x["course_code"] for x in _part(_sub(app, year), B, "prog_curriculum")["data"]["semester_structure"]]
    assert codes == ["26COM1C01", "26COM1C02"]


def test_a_submitted_curriculum_or_an_unknown_source_is_refused(app, client):
    from app.db import get_db
    u, p, year = _setup(app, with_b_curriculum=True)
    login(client, u, p)
    url = f"/department/api/programme/{B}/replicate/curriculum"
    assert client.post(url, json={"source": "NOPE"}).status_code == 400
    with app.app_context():
        get_db().submissions.update_one({"dept_code": "COM"},
                                        {"$set": {f"programmes.{B}.prog_curriculum.status": "submitted"}})
    r = client.post(url, json={"source": A, "mode": "replace"}).get_json()
    assert r["result"] == "locked" and not r["ok"]


def test_syllabus_lists_new_and_shared_courses_and_replicates_them(app, client):
    u, p, year = _setup(app, with_b_curriculum=True)
    login(client, u, p)
    from app import programme_fill as PF
    from app.db import get_db
    with app.app_context():
        sub = _sub(app, year)
        m = PF.syllabus_matches(sub, get_db().departments.find_one({"dept_code": "COM"}), B)
    # Accounting (27COM1C01) is taught in A as 26COM1C01: the same course; Marketing is new
    assert [c["course_code"] for c in m["shared"]] == ["27COM1C01"]
    assert m["shared"][0]["from"][0]["code"] == A
    assert [c["course_code"] for c in m["new"]] == ["26BBA1C09"]
    page = client.get(f"/department/stage/prog_syllabus/{B}").get_data(as_text=True)
    # (drawn by replicate.js — the What's-new pop-up, app/news.py, only quotes it)
    assert "Same course in other programmes" not in page.split('<dialog id="news-dialog"')[0]
    assert f"/department/api/programme/{B}/replicate/syllabus" in page
    with app.app_context():   # A answered its own revision of Accounting
        get_db().submissions.update_one({"dept_code": "COM"}, {"$set": {
            f"programmes.{A}.prog_syllabus.data.courses.0.rev_band": "major",
            f"programmes.{A}.prog_syllabus.data.courses.0.modules.0.pct": 50,
            f"programmes.{A}.prog_syllabus.data.courses.0.skills_ack": True,
            f"programmes.{A}.prog_syllabus.data.courses.0.modules.0.skills_text": "Journal",
            f"programmes.{A}.prog_syllabus.data.courses.0.co_table.0.skill_text": "Apply ledger rules"}})
    r = client.post(f"/department/api/programme/{B}/replicate/syllabus",
                    json={"courses": "all"}).get_json()
    assert r["ok"] and r["result"] == "copied" and r["courses"] == ["27COM1C01"] and r["seconds"] > 0
    assert r["mapping"] is False                     # no POs written in either: the mapping is B's to fill
    courses = _part(_sub(app, year), B, "prog_syllabus")["data"]["courses"]
    acc = next(c for c in courses if c["course_code"] == "27COM1C01")
    # the content copied; its own Course Information; its CO-PO mapping its own to do
    assert acc["modules"][0]["revised"] == "Journal, ledger, trial balance"
    assert acc["credits"] == 5 and acc["ltpe"] == "5-0-0-0" and acc["semester"] == 2
    assert "co_po" not in acc and "articulation" not in acc
    # its revision is this programme's to answer: no band, no % of change copied
    assert "rev_band" not in acc and all("pct" not in m for m in acc["modules"])
    # and its skill mapping is extracted here (that opens its revision)
    assert not any(k.startswith("skill") for m in acc["modules"] + acc["co_table"] for k in m)
    # and checked and acknowledged here, after its extract
    assert "skills_ack" not in acc
    # a course already written is kept, unless start over
    r = client.post(f"/department/api/programme/{B}/replicate/syllabus",
                    json={"courses": [{"course_code": "27COM1C01", "source": A}]}).get_json()
    assert r["result"] == "kept"
    with app.app_context():
        assert get_db().audit.find_one({"action": "programme.replicate"})


def test_course_revision_is_done_in_the_syllabus(app, client):
    from app.db import get_db
    from app.workflow import batches
    u, p, year = _setup(app, with_b_curriculum=True)
    with app.app_context():
        assert batches()["existing"], "an earlier batch to revise against"
    login(client, u, p)
    client.post(f"/department/api/programme/{B}/replicate/syllabus", json={"courses": "all"})
    page = client.get(f"/department/stage/prog_syllabus/{B}").get_data(as_text=True)
    # each course's previous version, for its revision on this page
    assert "Old ledger text" in page
    # no Course Revision page: its old address opens the Syllabus
    r = client.get(f"/department/stage/prog_revision/{B}")
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/department/stage/prog_syllabus/{B}")
    syl = _part(_sub(app, year), B, "prog_syllabus")["data"]
    acc = next(c for c in syl["courses"] if c["course_code"] == "27COM1C01")
    # not answered yet: the Syllabus is not submitted, and says which course
    chk = client.post(f"/department/api/prog_syllabus/{B}/validate", json=syl).get_json()
    msgs = [i["message"] for i in chk["issues"] if i["level"] == "error"]
    assert any("27COM1C01" in m and "30%" in m for m in msgs)
    # answered: changed more than 30%, each module's % of change
    acc["rev_band"] = "major"
    for k, m in enumerate(acc["modules"]):
        m["pct"] = 40 + k * 10
    client.post(f"/department/api/prog_syllabus/{B}/save", json=syl)
    rev = _part(_sub(app, year), B, "prog_revision")["data"]["courses"]
    row = next(r for r in rev if r["course_code"] == "27COM1C01")
    assert row["rev_band"] == "major" and row["avg_change"] == 45.0
    assert row["modules"][0]["previous"].startswith("Ledgers (12 Hrs) — Old ledger text")
    assert row["modules"][0]["revised"].startswith("Ledgers (12 Hrs) — Journal")
    assert row["year_previous"] and row["prev_code"] == "25COM1C01"
    # Marketing is a new course: no revision asked, none built
    assert all(r["course_code"] != "26BBA1C09" for r in rev)
    chk = client.post(f"/department/api/prog_syllabus/{B}/validate", json=syl).get_json()
    assert not any("27COM1C01" in i["message"] and "30%" in i["message"]
                   for i in chk["issues"] if i["level"] == "error")
    with app.app_context():
        assert get_db().submissions.find_one({"dept_code": "COM"})["programmes"][B]["prog_revision"]["status"] \
            == "draft"


def test_a_course_with_no_earlier_batch_here_takes_its_version_in_another_programme(app):
    """A has no earlier batch, but B taught Accounting in its earlier batch:
    A's Accounting is revised against that version; Economics, taught
    nowhere before, is a new course."""
    from app.workflow import batches, previous_courses
    u, p, year = _setup(app, with_b_curriculum=True)
    with app.app_context():
        if not batches()["existing"]:
            return
        prev = previous_courses(_sub(app, year), A)
    assert prev["26COM1C01"]["programme"] == B and prev["26COM1C01"]["code"] == "25COM1C01"
    assert prev["26COM1C01"]["modules"][0].startswith("Ledgers (12 Hrs) — Old ledger text")
    assert "26COM1C02" not in prev


def test_a_course_with_no_previous_version_is_asked_less_or_greater_too():
    """Only two answers: less or greater than 30%. No previous version
    anywhere: the course is still asked, and its previous version is typed
    by hand; a new course that is not revised is "Revision: No" in the
    Programme structure. "New course" is no longer an answer."""
    import pathlib
    from app.workflow import REVISION_BANDS, course_revisable
    assert set(REVISION_BANDS) == {"major", "minor"}
    row = {"course_code": "X1", "modules": [{"title": "M", "revised": "Text"}]}
    assert not course_revisable(row, {}, set())
    assert course_revisable({**row, "rev_band": "minor"}, {}, set())
    assert not course_revisable({**row, "rev_band": "minor"}, {}, {"X1"})
    stage = (pathlib.Path(__file__).parent.parent / "app/static/js/stage.js").read_text()
    assert '["new", "New course"' not in stage and 'new: "New course' not in stage and "is-three" not in stage
    assert '["minor", "Less than 30%"' in stage and '["major", "Greater than 30%"' in stage
    assert "type its previous version by hand under the modules" in stage
    assert "set Revision: No for it in the Programme structure" in stage
    # one saved as "New course" before is asked again
    assert 'if (REV) data.forEach(r => { if (r && r.rev_band === "new") delete r.rev_band; });' in stage
    assert "const askable = r => REV && !NOT_REV.has(codeOf(r));" in stage
    # a course done: every course, and on to the next one
    assert "This course is done." in stage and "Stay on this course" in stage and "function coursesPopup" in stage


def test_course_revision_is_no_longer_a_step():
    from app.schema import STAGE_BY_KEY
    from app.workflow import parts_for
    stage = next(s for s in STAGE_BY_KEY.values() if s.get("parts"))
    keys = parts_for(stage)
    assert "prog_revision" not in keys and keys[:2] == ["prog_curriculum", "prog_syllabus"]
    assert STAGE_BY_KEY["prog_revision"]["sections"][1]["threshold"] == 30


def test_the_pages_carry_the_steps_and_the_bands_with_no_voice():
    import pathlib
    root = pathlib.Path(__file__).parent.parent
    js = (root / "app/static/js/replicate.js").read_text()
    stage = (root / "app/static/js/stage.js").read_text()
    css = (root / "app/static/css/app.css").read_text()
    assert not (root / "app/static/js/programme-fill.js").exists()
    # the big screen asks; text only — no voice anywhere
    assert "Replicate the Curriculum?" in js and "Go to the Syllabus" in js
    bo = (root / "app/static/js/bo.js").read_text()      # Bo, the guide: silent in the portal too
    for voice in ("speechSynthesis", "SpeechSynthesisUtterance", "bos-voice", "BosVoice", "rp-hear", "rp-mute", "Audio("):
        assert voice not in js and voice not in stage and voice not in css and voice not in bo
    assert "Newly added courses" in js and "Same course in other programmes" in js and "Replicate all" in js
    # each course: content, skill mapping, revision, next
    assert "Changed more than 30%" in stage and "Changed less than 30%" in stage
    assert "function openRevision" in stage and "% change" in stage and "Next course →" in stage
    assert "All courses done — Submit the Syllabus" in stage and "window.BosScreen" in stage
    assert "Every course is done." in js
    for cls in (".rp-guide", ".rv-steps", ".rv-band", ".rv-table", ".rv-pct", ".rp-screen", ".rv-ask-win"):
        assert cls in css
    assert "prefers-reduced-motion" in css.split("/* Replicate from another programme, with Bo (bo.js), the folder mascot")[1]


def test_the_ask_always_comes_and_the_syllabus_only_extracts_the_skill_mapping():
    import pathlib
    root = pathlib.Path(__file__).parent.parent
    js = (root / "app/static/js/replicate.js").read_text()
    stage = (root / "app/static/js/stage.js").read_text()
    css = (root / "app/static/css/app.css").read_text()
    # asked on any programme: with nothing to copy from yet, it says why; after
    # "No thanks", a way back to the question
    assert "No other programme has its Curriculum filled yet" in js and "Choose the test programme" in js
    assert "⇄ Replicate the Curriculum from another programme" in js
    assert "No, I'll fill it myself" in js
    # the Syllabus: the skill mapping extracted (at the bottom of the modules),
    # not shown; it opens "Go to the course revision", which asks less or
    # greater than 30%
    assert '"sheet-wrap" + (REV ? " rv-mode" : "")' in stage
    assert "Go to the course revision →" in stage
    assert "if (!open) go.disabled = true;" in stage
    assert "Extract the skill mapping above, then view and acknowledge it — then this opens." in stage
    assert "Is there any change in your course — less than 30% or greater than 30%?" in stage
    assert "Less than 30%" in stage and "Greater than 30%" in stage
    assert 'if (v === "major") { openRevision(row); return; }' in stage
    # extracted: the skill mapping opens to check, edit and acknowledge
    # (in every batch's Syllabus)
    assert "skillFreshRun.add(row);\n          skillReview(row, true);" in stage
    assert '" rv-go-here"' in stage and "askBand(row)" in stage
    assert ".sheet-wrap.rv-mode .sk-view" in css


def test_the_skill_mapping_is_checked_edited_and_acknowledged_before_the_revision():
    import pathlib
    root = pathlib.Path(__file__).parent.parent
    stage = (root / "app/static/js/stage.js").read_text()
    css = (root / "app/static/css/app.css").read_text()
    # the review: counts, COs and modules to click, a tick, then Acknowledge
    assert "function skillReview(row, fresh)" in stage
    assert "Skill mapping extracted — check and acknowledge it" in stage
    assert "I have checked this course’s skill mapping" in stage
    assert "Acknowledge ✓ & go to the course revision →" in stage
    assert "ack.disabled = !cb.checked;" in stage and "row.skills_ack = true;" in stage
    # done only once acknowledged; extracting again asks again
    assert "const skillAcked = r => skillMapped(r) && !!r.skills_ack;" in stage
    assert "checked and acknowledged again\n      delete row.skills_ack;" in stage
    assert "const mappedOk = r => !CTX.skills || skillAcked(r);" in stage
    # it stays in the course: view / edit, extract again, change the revision
    assert "View / edit skill mapping" in stage and "View, edit & acknowledge →" in stage
    assert "Change the course revision" in stage and "Extract again" in stage
    # a phrase set to "No skill" by hand still counts as mapped
    assert "x.k || x.h || !wordy(x.t)" in stage and "list[n].h = 1;" in stage
    for cls in (".skr-tick", ".skr-ack", ".skr-chip", ".sk-gen.is-acked", ".sk-gen.is-review"):
        assert cls in css


def test_the_previous_year_code_and_title_can_be_typed():
    import pathlib
    root = pathlib.Path(__file__).parent.parent
    stage = (root / "app/static/js/stage.js").read_text()
    css = (root / "app/static/css/app.css").read_text()
    assert 'PREV_FIELDS = [["year_previous", "Year"' in stage
    assert '["prev_code", "Course Code"' in stage and '["prev_title", "Course Title"' in stage
    # in the table (more than 30%) and in the box under the course (both)
    assert "td(prevInput(row, name, label, hint, paintHead), \"rv-prev-cell\")" in stage
    assert 'el("div", "rv-prev-line")' in stage
    assert ".rv-prev-line" in css and ".rv-prev-in" in css


def test_typed_previous_version_goes_into_the_course_revision(app):
    from app.workflow import revision_from_syllabus
    with app.app_context():
        syl = {"courses": [{"course_code": "27NEW1C01", "course_title": "New Course", "rev_band": "major",
                            "year_previous": "2023", "prev_code": "23OLD1C01", "prev_title": "Old Course",
                            "modules": [{"title": "One", "revised": "Now", "previous": "Then", "pct": 40}]}]}
        out = revision_from_syllabus({"dept_code": "COM", "programmes": {}}, "BCOM", syl)
    c = next(x for x in out["courses"] if x["course_code"] == "27NEW1C01")
    assert (c.get("year_previous"), c.get("prev_code"), c.get("prev_title")) == ("2023", "23OLD1C01", "Old Course")


def test_the_test_login_is_sent_to_choose_its_test_programme(app):
    from app.dept import replicate_ctx
    sub = {"programmes": {}}
    with app.test_request_context():
        r = replicate_ctx(sub, {"dept_code": "TEST", "programmes_master": []},
                          {"programme_code": "BCACOM", "programme_name": "BCA"}, "prog_curriculum")
        assert r["test_url"].endswith("/department/stage/dept_info")
        r = replicate_ctx(sub, {"dept_code": "COM", "programmes_master": []},
                          {"programme_code": "BCACOM", "programme_name": "BCA"}, "prog_curriculum")
        assert "test_url" not in r


def test_bo_turns_into_a_pen_and_writes_the_copy_into_the_real_form():
    """Replicate (replicate-anim.js): Bo hops while the portal copies; the copy is read back
    from the page as the portal now serves it and put in the form (no reload); then Bo becomes
    a pen and writes it into the real page, section by section (the Curriculum) or course by
    course (the Syllabus); then a ready card at the foot of the page. No separate paper."""
    import pathlib
    root = pathlib.Path(__file__).parent.parent
    js = (root / "app/static/js/replicate.js").read_text()
    anim = (root / "app/static/js/replicate-anim.js").read_text()
    stage = (root / "app/static/js/stage.js").read_text()
    css = (root / "app/static/css/bos.css").read_text()
    # the copy put in place (no reload), from what the page would open with
    assert "window.__stageLoad = d =>" in stage and "window.__openSheet" in stage
    assert 'id="stage-data"' in js and "window.__stageLoad(d);" in js
    assert "function walk(" not in js                                      # the old box-by-box walk is gone
    # every step follows a real state: start, the copy, read back, in the form, written, ready
    cur = js.index("async function copyCurriculum")
    assert js.index('const a = anim("c");', cur) < js.index("await post(R.url, { source: from, mode })", cur) \
        < js.index("pageData()", cur) < js.index("window.__stageLoad(d);", cur) \
        < js.index('await a.write({ root: document.getElementById("sections") });', cur) < js.index("a.ready(", cur)
    syl = js.index("async function run(list, how)")
    assert js.index('const a = anim("s");', syl) < js.index("await post(R.url, { courses: list, mode: how })", syl) \
        < js.index("pageData()", syl) < js.index("window.__stageLoad(d);", syl) \
        < js.index("await a.writeCourses(codes, { titles })", syl) < js.index("a.ready(", syl)
    assert "failWith(a, r, () => copyCurriculum(from, mode)" in js and "a.fail((r && (r.detail || r.error))" in js
    # nothing copied because all is there, the page is submitted, or nothing is filled: said kindly, no "Try again"
    assert 'kept: "Nothing new to copy"' in js and 'title ? { title, onClose } : { retry, onClose }' in js
    # the Curriculum's ready card asks what next: edit it here (the card goes, the page goes back
    # to its top), or go on to the Syllabus; Preview and Download are small links under them
    for part in ('question: "Do you want to add, edit or delete anything in the Curriculum?"',
                 '{ label: "Yes, edit the Curriculum", icon: ICON.pen, closes: true, run: toEdit }',
                 '{ label: "No, go to the Syllabus →", kind: "primary"', "goTo(R.syllabus_url, \"Opening the Syllabus…\")",
                 'top.scrollIntoView(', 'label: "Preview"', 'label: "Download"', "R.view_url", "R.docx_url",
                 "Continue with ${codes[0]} →"):
        assert part in js, part
    assert js.count("links: [") == 2 and 'kind: "gold"' not in js + anim
    for part in ('if (r.question) body.appendChild(el("p", "bw-card-q", r.question));',
                 "b.closes", "{ shut(); if (b.run) b.run(e); }", '"bw-card-links"', '"bw-card-link"'):
        assert part in anim, part
    # no yellow on the card: the portal's navy button, a green tick, a grey edge, a blue burst
    for rule in (".bos-btn-primary { background: #0e2a5c; color: #fff; }", ".bw-card-q {", ".bw-card-link {",
                 "background: var(--ok, #1d6b3e); color: #fff;", "0 0 0 1px var(--line, #e4e7ec);",
                 ".bw-card .bra-sparks i {", 'html[data-theme="dark"] .bos-btn-primary { background: #1e55b8;'):
        assert rule in css, rule
    card = css[css.index(".bw-card {"):css.index(".bw-card-warn {")]
    assert "bos-gold" not in card and ".bos-btn-gold" not in css
    # the pen: Bo's face on it, the bar's words and buttons, the card
    for words in ("Preparing your ${what}…", 'cls: "bw-pen-bo"', "Writing ${g.label}", "Section ${i + 1} of ${n}",
                  "Course ${i + 1} of ${n}", "Finish now", "Skip this course", "Finish all now",
                  "Your ${what} is ready!", "You saved ${duration(r.seconds)}", "Try again", "prefers-reduced-motion"):
        assert words in anim, words
    # written in the page only: the form cannot be typed into meanwhile, and whatever happens
    # every box gets its copy back (a finally puts back what was blanked)
    assert "inert = true" in anim and "finally" in anim and "restoreAll(undo);" in anim
    assert "async write(" in anim and "async writeCourses(" in anim and "window.__openSheet(c)" in anim
    # reduced motion: no pen, the page is filled at once
    assert "if (reduce || !region) { close(); return; }" in anim
    for cls in (".bra", ".bra-sparks", ".bw-pen", ".bw-bar", ".bw-card", ".bw-on", ".bw-tick",
                "tr.bw-row-hide", ".bw-veil", ".bw-typing", "html.bw-writing .bos-undo"):
        assert cls in css, cls
    # the white paper is gone
    for old in ("bra-paper", "bra-scan", "bra-wait", "Filling your", "a.build(", "curriculumBlocks", "syllabusBlocks"):
        assert old not in anim + js + css, old
    # still, if the copy cannot be read back: the reload and the big screen
    assert "The Curriculum has been filled." in js and "You have saved ${duration(saved)}." in js
    assert "Please check the Curriculum if you need to edit, add or delete some of the courses." in js
    page = (root / "app/templates/dept/stage.html").read_text()
    assert page.index("js/replicate-anim.js") < page.index("js/replicate.js")


def _pos(app, year, code, pos, psos):
    from app.db import get_db
    with app.app_context():
        get_db().submissions.update_one({"dept_code": "COM", "academic_year": year}, {"$set": {
            f"programmes.{code}.prog_curriculum.data.profile": {
                "programme_outcomes": [{"text": t} for t in pos],
                "programme_specific_outcomes": [{"text": t} for t in psos]}}})


def test_the_mapping_comes_along_when_the_pos_and_psos_are_the_same(app, client):
    """After "Replicate the Curriculum" the POs and PSOs are the same: each course's CO-PO-PSO
    Mapping means the same here, so it is copied; other POs, and it is left to fill."""
    u, p, year = _setup(app, with_b_curriculum=True)
    login(client, u, p)
    same = (["Apply accounting knowledge", "Communicate  effectively"], ["Use accounting software"])
    _pos(app, year, A, *same)
    _pos(app, year, B, ["Apply accounting knowledge", "communicate effectively"], same[1])   # spacing, case
    r = client.post(f"/department/api/programme/{B}/replicate/syllabus", json={"courses": "all"}).get_json()
    assert r["result"] == "copied" and r["mapping"] is True
    acc = next(c for c in _part(_sub(app, year), B, "prog_syllabus")["data"]["courses"]
               if c["course_code"] == "27COM1C01")
    assert acc["co_po"] == [{"PO1": "3"}] and acc["articulation"] == {"PO1": "3"}
    # its revision and skill mapping are still this programme's to answer
    assert "rev_band" not in acc and "skills_ack" not in acc
    # B's POs differ: replicated again, the mapping is left to fill
    _pos(app, year, B, ["Analyse business problems"], same[1])
    r = client.post(f"/department/api/programme/{B}/replicate/syllabus",
                    json={"courses": "all", "mode": "replace"}).get_json()
    assert r["result"] == "copied" and r["mapping"] is False
    acc = next(c for c in _part(_sub(app, year), B, "prog_syllabus")["data"]["courses"]
               if c["course_code"] == "27COM1C01")
    assert "co_po" not in acc and "articulation" not in acc


def test_a_course_is_not_done_until_its_mapping_is_filled():
    """The course's first step checks what Submit checks: the COs and their Bloom's levels, the
    modules, the CO-PO-PSO Mapping and its Articulation — named, and a click away."""
    import pathlib
    root = pathlib.Path(__file__).parent.parent
    js = (root / "app/static/js/stage.js").read_text()
    assert "function contentLeft(r)" in js and "const contentDone = r => !contentLeft(r).length;" in js
    assert 'left.push(MAP_NAME)' in js and 'left.push("Articulation")' in js and 'left.push("Bloom\'s levels")' in js
    # the step says what is left and goes there
    assert '"To do: " + cl.join(", ")' in js and "contentGo(cl)" in js and '" is-go"' in js
    # revision answered, mapping not: "Almost done — one more thing", and on to the mapping
    assert "function almostPopup(row)" in js and "Almost done — one more thing." in js
    assert "Fill the ${left[0]} →" in js
    rp = (root / "app/static/js/replicate.js").read_text()
    assert 'r.mapping === false ? "&map=0"' in rp and "CO-PO-PSO Mapping is left for you to fill in." in rp
