"""The test department (No UGC, AICTE-style): no Minors anywhere in the
Curriculum, and each course may name its Track and Sub-track. Other No UGC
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


def test_test_department_has_tracks_and_no_minors(app, client):
    from app.db import get_db
    u, p = make_department(app, "TEST", "Department of Commerce", "Office of Academic Affairs")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "TEST"}, {"$set": {"credit_rules": "flow"}})
    login(client, u, p)
    rows = [_row(1, "Major (Core)", "C1"),
            _row(6, "Programme Elective Course (PEC)", "PE1", elective_track="Artificial Intelligence",
                 elective_subtrack="Machine Learning")]
    client.post("/department/api/prog_curriculum/BCMREG/save", json={"semester_structure": rows})
    stage, data = _stage(client)
    assert stage.get("tracks") is True
    assert not any(s["key"] == "minors" for s in stage["sections"])
    details = next(s for s in stage["sections"] if s["key"] == "details")
    assert not any(f["name"] == "minor_streams" for f in details["fields"])
    struct = next(s for s in stage["sections"] if s["key"] == "semester_structure")
    names = [c["name"] for c in struct["columns"]]
    assert names.index("elective_track") == names.index("course_title") + 1
    assert names.index("elective_subtrack") == names.index("elective_track") + 1
    shown = [f.get("label", "") + str(f.get("prefill_text", "")) for sec in stage["sections"]
             for f in sec.get("fields", [])] + [c["label"] for c in struct["columns"]] + \
        [sec.get("title", "") for sec in stage["sections"]]
    assert not [x for x in shown if "Minor" in x]
    saved = data["semester_structure"][1]
    assert saved["elective_track"] == "Artificial Intelligence" and saved["elective_subtrack"] == "Machine Learning"
    body = client.post("/department/api/prog_curriculum/BCMREG/validate", json={"semester_structure": rows}).get_json()
    assert not [i for i in body.get("issues", []) if "track" in i.get("message", "").lower()]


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
