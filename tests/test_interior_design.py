"""Interior Design (JP Nagar): a department with its own login, added to a
portal already in use. Art and Design keeps the two programmes too."""

from test_workflow import DEPT_INFO_OK, login

CODE, USER = "ID-JPN", "BNG_sdmca_id"


def _codes(db, dept_code):
    from app.workflow import workbook_programmes
    return [r["programme_code"] for r in workbook_programmes(db.departments.find_one({"dept_code": dept_code}))]


def _live(db):
    """A portal in use: the master list without Interior Design."""
    from app.db import now
    from seed import SEED_DEPARTMENTS
    db.departments.insert_many([
        {"dept_code": c, "faculty": f, "school": s, "dept_name": n, "place": p, "campus": k, "active": True,
         "created_at": now()} for f, s, n, p, k, c in SEED_DEPARTMENTS if c != CODE])


def test_a_live_portal_gets_the_login_once(app, dbx):
    from app.db import _add_departments
    _add_departments(dbx)                                   # an empty portal: nothing is made
    assert dbx.departments.count_documents({}) == 0
    _live(dbx)
    before = {c: _codes(dbx, c) for c in ("AD-YLH", "AD-KCH", "DESI-YLH")}
    _add_departments(dbx)
    d = dbx.departments.find_one({"dept_code": CODE})
    assert (d["dept_name"], d["campus"], d["place"]) == ("Department of Interior Design", "JP Nagar Campus", "Bangalore")
    assert d["faculty"] == "Faculty of Creativity and Design" and d["username"] == USER and d["initial_password"]
    assert _codes(dbx, CODE) == ["BSINTD", "MSINTD"]
    # the other Design departments are as they were, Interior Design's programmes too
    assert before == {c: _codes(dbx, c) for c in before}
    assert {"BSINTD", "MSINTD"} <= set(before["AD-YLH"]) and "BSINTD" in before["AD-KCH"]
    # a restart, or a second worker, changes nothing: the password stays
    _add_departments(dbx)
    assert dbx.departments.find_one({"dept_code": CODE})["initial_password"] == d["initial_password"]
    assert dbx.departments.count_documents({"dept_name": d["dept_name"]}) == 1
    assert dbx.users.count_documents({"dept_code": CODE}) == 1


def test_removed_by_the_office_it_does_not_come_back(app, dbx):
    from app.db import _add_departments
    _live(dbx)
    _add_departments(dbx)
    dbx.departments.delete_one({"dept_code": CODE})
    dbx.users.delete_many({"dept_code": CODE})
    _add_departments(dbx)
    assert not dbx.departments.find_one({"dept_code": CODE})


def test_one_the_office_already_typed_is_left_alone(app, dbx):
    from app.db import _add_departments
    _live(dbx)
    dbx.departments.insert_one({"dept_code": "INTD", "dept_name": "Department of Interior Design",
                                "campus": "JP Nagar Campus", "place": "Bangalore", "active": True})
    _add_departments(dbx)
    assert not dbx.departments.find_one({"dept_code": CODE})


def test_a_failure_is_tried_again_at_the_next_start(app, dbx, monkeypatch):
    import pytest
    from app import admin
    from app.db import _add_departments
    _live(dbx)
    good = admin._master_list
    monkeypatch.setattr(admin, "_master_list", lambda: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        _add_departments(dbx)
    monkeypatch.setattr(admin, "_master_list", good)
    _add_departments(dbx)
    assert dbx.departments.find_one({"dept_code": CODE})["username"] == USER


def test_it_signs_in_fills_and_the_office_sees_it(app, client):
    from app.db import _add_departments, get_db
    with app.app_context():
        _live(get_db())
        _add_departments(get_db())
        pw = get_db().departments.find_one({"dept_code": CODE})["initial_password"]
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    sheet = client.get("/admin/credentials/sheet").get_data(as_text=True)
    assert USER in sheet and pw in sheet
    client.get("/logout")
    r = login(client, USER, pw)
    assert r.status_code == 302 and "/department" in r.headers["Location"]
    page = client.get("/department/stage/dept_info").get_data(as_text=True)
    assert "BSINTD" in page and "MSINTD" in page and "BAHDCD" not in page
    with app.app_context():
        from app.workflow import catalogue_rows
        rows = catalogue_rows(get_db().departments.find_one({"dept_code": CODE}), offered=True)
    r = client.post("/department/api/dept_info/submit", json={**DEPT_INFO_OK, "programmes_offered": rows})
    assert r.status_code == 200, r.get_json()
    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    page = client.get(f"/admin/overview/departments/{CODE}").get_data(as_text=True)
    assert "Department of Interior Design" in page and "BSINTD" in page and "MSINTD" in page
    assert "Interior Design" in client.get("/admin/departments?school=School+of+Design%2C+Media+and+Creative+Arts").get_data(as_text=True)


def test_it_is_made_when_the_portal_itself_starts(app, monkeypatch):
    """The start-up the server runs, not the function alone."""
    import mongomock
    from app import create_app
    from app import db as database
    server = mongomock.MongoClient()
    monkeypatch.setattr(database, "MongoClient", lambda *a, **kw: server)
    create_app()                                            # a portal, then its departments
    with app.app_context():
        db = database.get_db()
        assert not db.departments.find_one({"dept_code": CODE})
        _live(db)
    create_app()                                            # the deploy
    d = database.get_db().departments.find_one({"dept_code": CODE})
    assert d["username"] == USER and d["initial_password"]
    create_app()                                            # the next restart
    assert database.get_db().departments.find_one({"dept_code": CODE})["initial_password"] == d["initial_password"]
