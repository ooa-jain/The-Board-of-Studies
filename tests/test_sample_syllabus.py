"""Departments › Test login › Fill sample syllabus: the test department's
first programme gets syllabus courses with COs and written modules — ready
for “Generate skill mapping” — and no skill colours yet."""

from test_workflow import login


def test_fill_sample_syllabus_for_the_test_login(app, client):
    from app.db import get_db
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    client.post("/admin/test-login")
    page = client.get("/admin/departments").get_data(as_text=True)
    assert "Fill sample syllabus" in page
    client.post("/admin/test-sample-syllabus")
    with app.app_context():
        db = get_db()
        sub = db.submissions.find_one({"dept_code": "TEST"})
        assert db.audit.find_one({"action": "test.sample"})
    # the demo programme is filled already; the sample goes to the first other one
    (code, parts), = [(c, p) for c, p in sub["programmes"].items() if "prog_syllabus" in p and c != "TDEMOBCA"]
    courses = parts["prog_syllabus"]["data"]["courses"]
    assert courses
    for c in courses:
        assert c["outcomes"].strip()
        assert len(c["modules"]) == 5 and all(m["title"] and len(m["revised"]) >= 15 for m in c["modules"])
        assert not any(m.get("skill_spans") for m in c["modules"])
    # the syllabus courses are the curriculum's own
    cur = {r["course_code"] for r in parts["prog_curriculum"]["data"]["semester_structure"]}
    assert all(c["course_code"] in cur for c in courses)
    # the first is the Office's example, 22BMTH6D22 Event Management, word for word
    em = courses[0]
    assert em["course_code"] == "22BMTH6D22" and em["course_title"] == "Event Management"
    assert em["credits"] == 4 and em["teaching_hours"] == 60
    assert [m["title"] for m in em["modules"]] == ["Introduction to Event Management", "Event Management Procedure",
                                                   "Conduct of an Event", "Public Relations", "Corporate Events"]
    assert all(m["hours"] == 12 for m in em["modules"])
    assert em["modules"][2]["revised"].startswith("Preparing a Planning Schedule, Organizing Tables")
    assert len(em["co_table"]) == 5 and em["co_table"][1]["text"].startswith("Employ knowledge about the events")
    assert len(em["books"].splitlines()) == 7


def test_the_syllabus_page_offers_the_skill_mapping_button(app, client):
    """The button is drawn by the page's script; the page carries the skills
    settings it needs (the test department)."""
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    client.post("/admin/test-login")
    import re
    js = open("app/static/js/stage.js", encoding="utf-8").read()
    assert "Generate skill mapping" in js and "Download PDF" in js
    assert re.search(r"print-color-adjust:\s*exact", js)
