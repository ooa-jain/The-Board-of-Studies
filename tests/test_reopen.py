"""Edit again: a department opens its own submitted stage — or one
programme's part — for editing, up to three times each, without asking the
Office. Not once the record is sealed."""

from test_workflow import login, make_department


def _set(app, update, code="COM"):
    from app.db import get_db
    with app.app_context():
        get_db().submissions.update_one({"dept_code": code, "academic_year": app.config["ACADEMIC_YEAR"]},
                                        {"$set": update}, upsert=True)


def _sub(app, code="COM"):
    from app.db import get_db
    with app.app_context():
        return get_db().submissions.find_one({"dept_code": code, "academic_year": app.config["ACADEMIC_YEAR"]})


def _ready(app, client):
    login(client, *make_department(app))
    client.get("/department/stage/dept_info")          # the record exists


def test_a_submitted_stage_opens_again_three_times(app, client):
    _ready(app, client)
    for n in range(1, 4):
        _set(app, {"stages.dept_info.status": "submitted"})
        page = client.get("/department/stage/dept_info").get_data(as_text=True)
        assert f"Edit again ({4 - n} of 3 left)" in page
        r = client.post("/department/api/dept_info/reopen")
        assert r.status_code == 200 and r.get_json() == {"ok": True, "left": 3 - n}
        st = _sub(app)["stages"]["dept_info"]
        assert st["status"] == "draft" and st["reopens"] == n
    # a fourth time: the Office sends it back
    _set(app, {"stages.dept_info.status": "submitted"})
    page = client.get("/department/stage/dept_info").get_data(as_text=True)
    assert "Edit again (0 of 3 left)" in page and 'id="btn-reopen"' not in page
    r = client.post("/department/api/dept_info/reopen")
    assert r.status_code == 409 and "Office" in r.get_json()["error"]
    assert _sub(app)["stages"]["dept_info"]["status"] == "submitted"


def test_only_a_submitted_stage_opens_again(app, client):
    _ready(app, client)
    _set(app, {"stages.pre_bos.status": "draft"})
    assert client.post("/department/api/pre_bos/reopen").status_code == 409
    assert "btn-reopen" not in client.get("/department/stage/pre_bos").get_data(as_text=True)


def test_a_reopen_clears_the_approvals_and_a_sealed_record_stays_shut(app, client):
    _ready(app, client)
    _set(app, {"stages.dept_info.status": "submitted",
               "approvals": {"hod": {"name": "Dr. A", "at": "x"}, "dean": {"name": "Dr. B", "at": "y"}}})
    assert client.post("/department/api/dept_info/reopen").status_code == 200
    assert not _sub(app).get("approvals")
    _set(app, {"stages.dept_info.status": "submitted", "status": "sealed"})
    assert "btn-reopen" not in client.get("/department/stage/dept_info").get_data(as_text=True)
    r = client.post("/department/api/dept_info/reopen")
    assert r.status_code == 409 and "send it back" in r.get_json()["error"]


def test_one_programmes_part_opens_on_its_own(app, client):
    _ready(app, client)
    from app.db import get_db
    from app.workflow import programmes_of
    with app.app_context():
        dept = get_db().departments.find_one({"dept_code": "COM"})
        codes = [p["programme_code"] for p in programmes_of(_sub(app), dept)]
    assert codes
    first, others = codes[0], codes[1:]
    _set(app, {f"programmes.{c}.prog_syllabus.status": "submitted" for c in codes})
    page = client.get(f"/department/stage/prog_syllabus/{first}").get_data(as_text=True)
    assert f"/department/api/prog_syllabus/{first}/reopen" in page
    r = client.post(f"/department/api/prog_syllabus/{first}/reopen")
    assert r.status_code == 200 and r.get_json()["left"] == 2
    sub = _sub(app)
    assert sub["programmes"][first]["prog_syllabus"]["status"] == "draft"
    assert all(sub["programmes"][c]["prog_syllabus"]["status"] == "submitted" for c in others)
    # a programme that is not the department's
    assert client.post("/department/api/prog_syllabus/NOPE/reopen").status_code == 404
