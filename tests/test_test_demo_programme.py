"""Departments › Test login › Add demo programme: one programme in the test
department with every part filled, the skill mapping too — the source for
"Fill from another programme"."""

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
    assert {s["k"] for c in courses for m in c["modules"] for s in m["skill_spans"]} >= {
        "employability", "entrepreneurship", "skill_development"}
    assert parts["prog_revision"]["data"]["courses"]
    batch = [k for k in parts if k.startswith("prog_syllabus_b")]
    assert batch, "each earlier batch filled"
    # it is offered to fill the others from
    from app import programme_fill as PF
    other = codes[1]
    with app.app_context():
        assert PF.sources(sub, dept, other)[0]["code"] == "TDEMOBCA"
