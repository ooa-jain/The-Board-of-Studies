"""Departments › Test login › Add demo programme: one programme in the test
department with every part filled, the skill mapping too — the source for
"Replicate the Curriculum"."""

from test_workflow import login


def test_the_demo_programme_has_every_part(app, client):
    from app.db import get_db
    from app.workflow import programmes_of
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    client.post("/admin/test-login")
    assert "Add demo programme" in client.get("/admin/departments").get_data(as_text=True)
    client.post("/admin/test-demo-programme")
    with app.app_context():
        db = get_db()
        sub = db.submissions.find_one({"dept_code": "TEST"})
        dept = db.departments.find_one({"dept_code": "TEST"})
        codes = [p["programme_code"] for p in programmes_of(sub, dept)]
        assert codes[0] == "TDEMOBCA" and len(codes) > 1      # the others are still there
        assert db.audit.find_one({"action": "test.demo_programme"})
    parts = sub["programmes"]["TDEMOBCA"]
    assert parts["prog_curriculum"]["data"]["semester_structure"]
    courses = parts["prog_syllabus"]["data"]["courses"]
    assert courses[0]["course_code"] == "22BMTH6D22"
    # the skill mapping done: every phrase with words coloured, every CO
    for c in courses:
        for m in c["modules"]:
            assert m["skills_text"] == m["revised"]
            assert all(s["k"] for s in m["skill_spans"] if any(ch.isalpha() for ch in s["t"]))
        assert all(x.get("skill") for x in c["co_table"] if x.get("text"))
        # checked and acknowledged, as a department does after its extract
        assert c.get("skills_ack") is True
    assert {s["k"] for c in courses for m in c["modules"] for s in m["skill_spans"]} >= {
        "employability", "entrepreneurship", "skill_development"}
    # each course's revision answered in the Syllabus, and Course Revision built from it
    rev = parts["prog_revision"]["data"]["courses"]
    assert rev and all(r["rev_band"] in ("major", "minor") and r["avg_change"] is not None for r in rev)
    revised = [c for c in courses if c.get("rev_band") in ("major", "minor")]
    # every course answers less / greater than 30%, unless its structure row says "Revision: No"
    # (Event Management, a new elective); "New course" is no longer an answer
    not_rev = {str(r.get("course_code") or "").upper() for r in parts["prog_curriculum"]["data"]["semester_structure"]
               if r.get("revision") == "No"}
    # (nor one the portal does not ask: semesters 1 and 2, which no earlier batch covers)
    from app.workflow import course_revisable, previous_courses
    with app.app_context():
        prev = previous_courses(sub, "TDEMOBCA")
    asked = [c for c in courses if course_revisable(c, prev, not_rev)]
    assert asked and all(c.get("rev_band") in ("major", "minor") for c in asked)
    assert {c.get("semester") for c in courses if c not in asked and c["course_code"].upper() not in not_rev} <= {1, 2}
    assert not any(c.get("rev_band") == "new" for c in courses)
    assert "22BMTH6D22" in not_rev
    assert revised and all(m.get("pct") is not None and m.get("previous") for c in revised for m in c["modules"])
    batch = [k for k in parts if k.startswith("prog_syllabus_b")]
    assert batch, "each earlier batch filled"
    # it is offered to fill the others from
    from app import programme_fill as PF
    other = codes[1]
    with app.app_context():
        assert PF.curriculum_sources(sub, dept, other)[0]["code"] == "TDEMOBCA"


def test_the_test_login_has_its_test_programme_filled_and_deletes_all_its_data(app, client):
    import re
    from app.db import get_db
    from app.workflow import programmes_of
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    r = client.post("/admin/test-login", follow_redirects=True).get_data(as_text=True)
    user, pw = re.search(r"username (\S+), password (\S+?)\.", r).groups()
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": "TEST"}) or {}
        assert sub["programmes"]["TDEMOBCA"]["prog_syllabus"]["data"]["courses"], "filled by itself"
    client.get("/logout")
    login(client, user, pw)
    with app.app_context():
        get_db().submissions.update_one({"dept_code": "TEST"}, {"$set": {"terms": {"accepted": True}}})
    # Department Information fills it again; the sidebar has Delete all data
    page = client.get("/department/stage/dept_info").get_data(as_text=True)
    assert "Fill it again" in page and "Delete all data" in page
    r = client.post("/department/test/programme")
    assert r.status_code == 302 and r.headers["Location"].endswith("/department/stage/prog_curriculum/TDEMOBCA")
    with app.app_context():
        db = get_db()
        sub = db.submissions.find_one({"dept_code": "TEST"})
        dept = db.departments.find_one({"dept_code": "TEST"})
        assert programmes_of(sub, dept)[0]["programme_code"] == "TDEMOBCA"
        assert sub["programmes"]["TDEMOBCA"]["prog_syllabus"]["data"]["courses"]
    page = client.get("/department/stage/dept_info").get_data(as_text=True)
    assert "Fill it again" in page
    # Delete all data: everything the login typed is gone; the test
    # programme comes back, every part filled
    with app.app_context():
        get_db().submissions.update_one({"dept_code": "TEST"}, {"$set": {
            "programmes.OTHER1.prog_curriculum": {"data": {"x": 1}, "status": "draft"}}})
    assert client.post("/department/test/clear", data={"confirm": "DELETE"}).status_code == 302
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": "TEST"}) or {}
        assert list(sub.get("programmes") or {}) == ["TDEMOBCA"]
        assert sub["programmes"]["TDEMOBCA"]["prog_syllabus"]["data"]["courses"]
        assert get_db().audit.find_one({"action": "test.cleared"})


def test_only_the_test_login_has_the_test_buttons(app, client):
    from test_workflow import make_department
    u, p = make_department(app)
    login(client, u, p)
    assert client.post("/department/test/programme").status_code == 404
    assert client.post("/department/test/clear", data={"confirm": "DELETE"}).status_code == 404
    assert "Delete all data" not in client.get("/department/stage/dept_info").get_data(as_text=True)

def test_a_curriculum_begun_is_offered_start_over_or_carry_on():
    import pathlib
    js = (pathlib.Path(__file__).parent.parent / "app/static/js/replicate.js").read_text()
    assert "already has courses. Start over, or carry on from where you left?" in js
    assert "Carry on — keep what I filled, add only the courses not here" in js
    assert "Start over — replace it with the copy" in js
