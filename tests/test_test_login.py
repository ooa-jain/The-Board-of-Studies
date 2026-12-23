"""The test login: Departments › Test login › Copy department. The test login
takes the department's programmes and its pages as that department filled
them, with the Mode chosen there and its own Honours (Rules & UGC) — to see
a department under another rule without touching it."""

import json

from test_workflow import login, make_department

MASTER = [{"programme_code": "BSMRSC", "degree": "UG",
           "programme_name": "Bachelor of Science (Honours / Honours with Research) in Marine Science"},
          {"programme_code": "BSBIOT", "degree": "UG", "programme_name": "Bachelor of Science in Biotechnology"}]
FILE = {"name": "curriculum.pdf", "stored": "abc123-curriculum.pdf", "size": 10,
        "url": "/department/file/prog_curriculum/abc123-curriculum.pdf"}


def _row(sem, cat, code):
    return {"semester": sem, "nep_category": cat, "course_code": code, "course_title": f"Course {code}",
            "l": 4, "t": 0, "p": 0, "e": 0, "credits": 4, "cia": 50, "ese": 50, "total_marks": 100}


ROWS = [_row(1, "Major (Core)", "24BSM101"), _row(2, "Major (Core)", "24BSM201"),
        _row(3, "Minor Stream", "24BSM301")]


def _page(client, code):
    page = client.get(f"/department/stage/prog_curriculum/{code}").get_data(as_text=True)
    stage = json.loads(page.split('id="stage-def" type="application/json">')[1].split("</script>")[0])
    data = json.loads(page.split('id="stage-data" type="application/json">')[1].split("</script>")[0])
    return stage, data


def _department_with_pages(app, client):
    """Biotechnology and Genetics, its Marine Science Curriculum filled (with an upload) and submitted."""
    from app.db import get_db
    u, p = make_department(app, "BTG", "Department of Biotechnology and Genetics", "School of Sciences")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "BTG"}, {"$set": {"programmes_master": MASTER}})
    login(client, u, p)
    r = client.post("/department/api/prog_curriculum/BSMRSC/save", json={
        "details": {"degree_level": "UG - 3 Year"}, "semester_structure": ROWS,
        "curriculum_file": {"document": FILE}})
    assert r.status_code == 200
    with app.app_context():
        from app.workflow import batches
        # and each earlier batch's page, as the department filled it
        sets = {"programmes.BSMRSC.prog_curriculum.status": "submitted"}
        for b in batches()["existing"]:
            sets[f"programmes.BSMRSC.{b['key']}"] = {"data": {"batch_courses": ROWS[:1]}, "status": "submitted"}
        get_db().submissions.update_one({"dept_code": "BTG"}, {"$set": sets})
        return json.loads(json.dumps(get_db().submissions.find_one({"dept_code": "BTG"}), default=str))


def _admin_copies(app, client, copy_of, mode, honours="yes"):
    from app.db import get_db, hash_password
    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    with app.app_context():
        made = get_db().departments.find_one({"dept_code": "TEST"})
    if not made:
        client.post("/admin/test-login")
    client.post("/admin/rules-ugc", data={"honours.TEST": honours})
    r = client.post("/admin/test-settings", data={"copy_of": copy_of, "mode": mode})
    assert r.status_code == 302
    with app.app_context():
        get_db().users.update_one({"dept_code": "TEST", "role": "department"},
                                  {"$set": {"password": hash_password("TestLogin1!"), "must_change": False}})
        user = get_db().users.find_one({"dept_code": "TEST", "role": "department"})["username"]
    client.get("/logout")
    login(client, user, "TestLogin1!")


def test_the_test_login_shows_the_copied_department_s_pages_as_they_are(app, client):
    """UGC with track and No Honours on the test login: the department's Marine Science
    Curriculum opens with its courses, as the Office sees the department's own page —
    not empty."""
    from app.db import get_db
    before = _department_with_pages(app, client)
    _admin_copies(app, client, "BTG", "ugc_tracks", honours="no")

    # its programmes, not the ones the test login had before; the test programme stays
    hub = client.get("/department/stage/curriculum").get_data(as_text=True)
    assert "/department/stage/prog_curriculum/BSMRSC" in hub
    assert "/department/stage/prog_curriculum/BCACOM" not in hub
    assert "/department/stage/prog_curriculum/TDEMOBCA" in hub

    stage, data = _page(client, "BSMRSC")
    assert stage.get("no_honours") is True                 # the test login's own Honours choice
    assert [r["course_code"] for r in data["semester_structure"]] == [r["course_code"] for r in ROWS]
    assert not (data.get("curriculum_file") or {}).get("document"), "an upload stays in its own department"
    with app.app_context():
        from app.workflow import batches
        test = get_db().submissions.find_one({"dept_code": "TEST"})
        assert test["programmes"]["BSMRSC"]["prog_curriculum"]["status"] == "draft"   # to try on
        earlier = [b["key"] for b in batches()["existing"]]
        assert earlier, "the earlier batches are copied too"
        for key in earlier:
            page = test["programmes"]["BSMRSC"][key]
            assert page["status"] == "draft" and page["data"]["batch_courses"][0]["course_code"] == "24BSM101"

    # what the test login does stays in the test login
    client.post("/department/api/prog_curriculum/BSMRSC/save",
                json={"details": {"degree_level": "UG - 3 Year"}, "semester_structure": ROWS[:1]})
    with app.app_context():
        after = json.loads(json.dumps(get_db().submissions.find_one({"dept_code": "BTG"}), default=str))
        assert after == before
        assert get_db().departments.find_one({"dept_code": "BTG"}).get("test_mode") is None


def test_copying_another_department_replaces_the_test_login_s_pages(app, client):
    from app.db import get_db
    _department_with_pages(app, client)
    make_department(app, "PHY", "Department of Physics", "School of Sciences")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "PHY"}, {"$set": {"programmes_master": [
            {"programme_code": "BSPHYS", "degree": "UG", "programme_name": "Bachelor of Science in Physics"}]}})
    _admin_copies(app, client, "BTG", "ugc")
    assert _page(client, "BSMRSC")[1]["semester_structure"]
    _admin_copies(app, client, "PHY", "flow")
    hub = client.get("/department/stage/curriculum").get_data(as_text=True)
    assert "/department/stage/prog_curriculum/BSPHYS" in hub
    assert "/department/stage/prog_curriculum/BSMRSC" not in hub
    with app.app_context():
        test = get_db().submissions.find_one({"dept_code": "TEST"})
        assert "BSMRSC" not in test["programmes"] and "TDEMOBCA" in test["programmes"]
