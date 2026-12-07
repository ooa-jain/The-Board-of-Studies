"""The test department (No UGC, AICTE-style): no Minors anywhere in the
Curriculum: a DSE basket of Tracks and Sub-tracks (Annexure I) in their place. Other No UGC
departments are unchanged for now."""

import json

from test_workflow import login, make_department


def _row(sem, cat, code, **extra):
    return {"semester": sem, "nep_category": cat, "course_code": code, "course_title": f"Course {code}",
            "l": 3, "t": 0, "p": 0, "e": 0, "credits": 3, "cia": 50, "ese": 50, "total_marks": 100, **extra}


def _stage(client, code="BCMREG"):
    page = client.get(f"/department/stage/prog_curriculum/{code}").get_data(as_text=True)
    stage = json.loads(page.split('id="stage-def" type="application/json">')[1].split("</script>")[0])
    data = json.loads(page.split('id="stage-data" type="application/json">')[1].split("</script>")[0])
    return stage, data


def test_test_department_has_a_dse_basket_in_place_of_minors(app, client):
    from app.db import get_db
    u, p = make_department(app, "TEST", "Department of Commerce", "Office of Academic Affairs")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "TEST"}, {"$set": {"credit_rules": "flow"}})
    login(client, u, p)
    basket = [
        {"elective_track": "Professional Track", "elective_subtrack": "Full-Stack Developer",
         "course_kind": "Track core", "semester": 5, "course_title": "Backend Programming & REST API Development",
         "credits": 3},
        {"elective_track": "Professional Track", "elective_subtrack": "Full-Stack Developer",
         "course_kind": "Track elective", "semester": 5, "elective_option": "A",
         "course_title": "Full Stack Application & Microservices Architecture", "credits": 3},
        {"elective_track": "Research Track", "elective_subtrack": "AI & ML Research",
         "course_kind": "Track core", "semester": 5, "course_title": "Research Methodology & Scientific Thinking",
         "credits": 3},
    ]
    body = {"details": {"dse_tracks": ["Professional Track", "Research Track"]},
            "semester_structure": [_row(1, "Major (Core)", "C1")], "dse_basket": basket}
    client.post("/department/api/prog_curriculum/BCMREG/save", json=body)
    stage, data = _stage(client)
    assert stage.get("tracks") is True
    keys = [s["key"] for s in stage["sections"]]
    assert "minors" not in keys and "dse_basket" in keys
    sec = next(s for s in stage["sections"] if s["key"] == "dse_basket")
    assert sec["bucket_field"] == "elective_track" and sec["buckets_in_flow"]
    assert [c["name"] for c in sec["columns"]][:3] == ["elective_track", "elective_subtrack", "course_kind"]
    details = next(s for s in stage["sections"] if s["key"] == "details")
    names = [f["name"] for f in details["fields"]]
    assert "minor_streams" not in names and "dse_tracks" in names
    # the course table itself is as before: no track columns
    struct = next(s for s in stage["sections"] if s["key"] == "semester_structure")
    assert "elective_track" not in [c["name"] for c in struct["columns"]]
    shown = [f.get("label", "") + str(f.get("prefill_text", "")) + str(f.get("placeholder", ""))
             for s in stage["sections"] for f in s.get("fields", [])] + \
        [s.get("title", "") for s in stage["sections"]]
    assert not [x for x in shown if "Minor" in x]
    assert data["details"]["dse_tracks"] == ["Professional Track", "Research Track"]
    assert [r["course_title"] for r in data["dse_basket"]] == [r["course_title"] for r in basket]
    issues = client.post("/department/api/prog_curriculum/BCMREG/validate", json=body).get_json().get("issues", [])
    assert not [i for i in issues if i.get("section") == "dse_basket"], issues


def test_the_dse_basket_is_in_the_curriculum_document(app, client):
    import io
    from docx import Document
    from app.db import get_db
    u, p = make_department(app, "TEST", "Department of Commerce", "Office of Academic Affairs")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "TEST"}, {"$set": {"credit_rules": "flow"}})
    login(client, u, p)
    client.post("/department/api/prog_curriculum/BCMREG/save", json={
        "details": {"dse_tracks": ["Professional Track"]},
        "semester_structure": [_row(1, "Major (Core)", "C1")],
        "dse_basket": [{"elective_track": "Professional Track", "elective_subtrack": "Data Engineering",
                        "course_kind": "Track core", "semester": 6,
                        "course_title": "Big Data Analytics & Distributed Systems", "credits": 3}]})
    from app.docgen import curriculum_docx
    with app.app_context():
        out = curriculum_docx(get_db(), "TEST", app.config["ACADEMIC_YEAR"], "BCMREG")
    text = "\n".join(c.text for t in Document(io.BytesIO(out.getvalue())).tables
                     for row in t.rows for c in row.cells)
    assert "DSE Basket" in text and "Big Data Analytics & Distributed Systems" in text and "Data Engineering" in text


def test_other_no_ugc_departments_are_unchanged(app, client):
    u, p = make_department(app, "COM", "Department of Commerce", "School of Design, Media and Creative Arts")
    login(client, u, p)
    stage, _ = _stage(client)
    assert stage.get("flow") is True and not stage.get("tracks")
    struct = next(s for s in stage["sections"] if s["key"] == "semester_structure")
    assert "elective_track" not in [c["name"] for c in struct["columns"]]


def test_test_login_puts_the_test_department_on_no_ugc_with_btech(app, client):
    from app.db import get_db
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    client.post("/admin/test-login")
    with app.app_context():
        d = get_db().departments.find_one({"dept_code": "TEST"})
    assert d["credit_rules"] == "flow"
    assert any(r.get("programme_code", "").startswith("BTCS") for r in d["programmes_master"])
    # pressing it again adds nothing twice
    client.post("/admin/test-login")
    with app.app_context():
        codes = [r["programme_code"] for r in get_db().departments.find_one({"dept_code": "TEST"})["programmes_master"]]
    assert len(codes) == len(set(codes))


def test_an_existing_test_department_is_brought_up_to_date(app):
    from app.admin import prepare_test_department
    from app.db import get_db, now
    with app.app_context():
        db = get_db()
        db.departments.insert_one({"dept_code": "TEST", "dept_name": "Test Department", "active": True,
                                   "programmes_master": [{"programme_code": "BCA"}], "created_at": now()})
        prepare_test_department(db)
        prepare_test_department(db)
        d = db.departments.find_one({"dept_code": "TEST"})
        codes = [r["programme_code"] for r in d["programmes_master"]]
        assert d["credit_rules"] == "flow" and "BCA" in codes and any(c.startswith("BTCS") for c in codes)
        assert len(codes) == len(set(codes))
