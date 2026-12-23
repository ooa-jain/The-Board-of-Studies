"""An FET department (Faculty of Engineering and Technology) has an earlier
batch of its own, 2024–2025, asking for semesters 7 and 8; others do not."""

from test_workflow import login, make_department


def _fet(app, code="COM"):
    from app.db import get_db
    u, p = make_department(app, code, "Department of Commerce", "School of Commerce")
    with app.app_context():
        get_db().departments.update_one({"dept_code": code},
                                        {"$set": {"faculty": "Faculty of Engineering and Technology"}})
    return u, p


def test_faculty_batches_match_fet_only():
    from app.schema import faculty_batches
    assert faculty_batches({"faculty": "Faculty of Engineering and Technology"}) == {2024: [7, 8]}
    assert faculty_batches({"school": "faculty of engineering and technology"}) == {2024: [7, 8]}
    assert faculty_batches({"school": "School of Commerce"}) == {}


def test_fet_parts_have_2024_with_semesters_7_and_8(app):
    from app.schema import STAGE_BY_KEY, batch_key
    from app.workflow import batches, parts_for
    with app.app_context():
        fet = batches(dept={"faculty": "Faculty of Engineering and Technology"})
        b = next(x for x in fet["existing"] if x["start"] == 2024)
        assert b["key"] == batch_key(2024) and b["semesters"] == [7, 8]
        other = batches(dept={"school": "School of Commerce"})
        assert 2024 not in [x["start"] for x in other["existing"]]
        assert batch_key(2024) not in parts_for(STAGE_BY_KEY["curriculum"])


def test_fet_department_sees_and_opens_the_2024_batch(app, client):
    from app.schema import batch_key
    login(client, *_fet(app))
    page = client.get("/department/stage/prog_curriculum/BCMREG").get_data(as_text=True)
    assert f"/stage/{batch_key(2024)}/BCMREG" in page
    r = client.get(f"/department/stage/{batch_key(2024)}/BCMREG")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "2024" in body and ("semesters 7 and 8" in body.lower() or "sem 7–8" in body.lower())


def test_other_departments_do_not_see_it(app, client):
    from app.schema import batch_key
    login(client, *make_department(app, "COM", "Department of Commerce", "School of Commerce"))
    page = client.get("/department/stage/prog_curriculum/BCMREG").get_data(as_text=True)
    assert batch_key(2024) not in page
    assert client.get(f"/department/stage/{batch_key(2024)}/BCMREG").status_code in (302, 403, 404)
