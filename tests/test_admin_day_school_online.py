"""Admin: Analysis › By day (click a date: what every department filled),
Overview › Departments by school with Edit as Office, and the JAIN Online
login (no faculty, school or programmes; it enters its own)."""

from datetime import datetime, timedelta

from test_workflow import login, make_department


def _admin(app, client):
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])


def _two(app):
    make_department(app, "COM", "Department of Commerce", "School of Commerce")
    make_department(app, "ENG", "Department of English", "School of Humanities")


def test_analysis_by_day_lists_every_department_with_what_it_filled(app, client):
    from app.db import get_db
    _two(app)
    day = datetime(2026, 3, 10, 6, 0)          # 11:30 in India
    with app.app_context():
        get_db().notifications.insert_one({
            "dept_code": "COM", "dept_name": "Department of Commerce", "event": "submitted",
            "stage": "dept_info", "stage_title": "Department Information", "programme_code": "",
            "person": "Asha", "changes": [], "at": day, "read": False})
    _admin(app, client)
    page = client.get("/admin/analysis?month=2026-03&day=2026-03-10").get_data(as_text=True)
    assert 'id="by-day"' in page and "Tuesday, 10 March 2026" in page
    assert "1 of 2 departments filled something" in page
    part = page.split('class="an-table an-day-table"')[1].split("</table>")[0]
    # the one that worked comes first, with what it did; the other shows nothing
    assert part.index("Department of Commerce") < part.index("Department of English")
    assert "Department Information" in part and "by Asha" in part and "11:30" in part
    assert 'class="is-idle"' in part
    # another day: nobody
    page = client.get("/admin/analysis?month=2026-03&day=2026-03-11").get_data(as_text=True)
    assert "0 of 2 departments filled something" in page
    # the Calendar page still works from the same helper
    assert client.get("/admin/calendar?month=2026-03&day=2026-03-10").status_code == 200


def test_overview_departments_filters_by_school_and_edits_as_office(app, client):
    _two(app)
    _admin(app, client)
    page = client.get("/admin/overview/departments").get_data(as_text=True)
    assert 'id="od-school"' in page
    assert '<option value="School of Commerce"' in page and '<option value="School of Humanities"' in page
    assert 'data-school="School of Commerce"' in page
    assert 'action="/admin/departments/COM/edit-as"' in page and "Edit as Office" in page
    # the button opens the department's own pages as the Office
    r = client.post("/admin/departments/COM/edit-as", data={"year": ""})
    assert r.status_code == 302 and "/department" in r.headers["Location"]


def test_jain_online_is_one_blank_login_that_adds_its_own_programmes(app, client):
    from app.db import get_db
    _admin(app, client)
    assert "Create JAIN Online login" in client.get("/admin/departments").get_data(as_text=True)
    r = client.post("/admin/departments/jain-online")
    assert r.status_code == 302 and "/slip" in r.headers["Location"]
    with app.app_context():
        db = get_db()
        d = db.departments.find_one({"dept_code": "JOL"})
        assert d["dept_name"] == "JAIN Online" and d["programmes_master"] == []
        assert not d["school"] and not d["faculty"] and d["credit_rules"] == "ugc"
        u = db.users.find_one({"dept_code": "JOL"})
        assert u["username"] == "JAIN_online"
        password = d["initial_password"]
    # once made, the button goes and a second press makes no second one
    assert "Create JAIN Online login" not in client.get("/admin/departments").get_data(as_text=True)
    client.post("/admin/departments/jain-online")
    with app.app_context():
        assert get_db().departments.count_documents({"dept_code": "JOL"}) == 1
    # the Office sets its rule on the Edit page
    client.post("/admin/departments/JOL/edit", data={
        "dept_code": "JOL", "dept_name": "JAIN Online", "campus": "JAIN Online", "place": "Bangalore",
        "active": "on", "credit_rules": "flow"})
    with app.app_context():
        d = get_db().departments.find_one({"dept_code": "JOL"})
        assert d["credit_rules"] == "flow" and d.get("username") == "JAIN_online"
    # it signs in and starts with no programmes of the catalogue
    client.get("/logout")
    r = login(client, "JAIN_online", password)
    assert r.status_code == 302 and "login" not in r.headers["Location"]
    from app.workflow import master_programmes
    with app.app_context():
        assert master_programmes(get_db().departments.find_one({"dept_code": "JOL"})) == []
    page = client.get("/department/stage/dept_info").get_data(as_text=True)
    # Department Information asks for a school: it reads JAIN Online
    import json
    data = json.loads(page.split('id="stage-data" type="application/json">')[1].split("</script>")[0])
    assert data["identity"]["school"] == "JAIN Online"
    assert not data.get("programmes_offered")


def test_the_departments_school_filter_finds_its_departments(app, client):
    from app.db import get_db
    make_department(app, "SPS", "Department of Sports Science", "School of Sports Science & Research ")
    make_department(app, "KCS", "Department of Kochi Studies", "School of Kochi")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "KCS"}, {"$set": {"place": "Kochi", "campus": "Kochi Campus"}})
    _admin(app, client)
    # a stray space in the stored name doesn't hide it
    page = client.get("/admin/departments?place=&school=School+of+Sports+Science+%26+Research").get_data(as_text=True)
    assert "Department of Sports Science" in page and "No departments match" not in page
    # looking at Bangalore, a Kochi school isn't offered; asked for anyway, it says where they are
    page = client.get("/admin/departments?place=Bangalore").get_data(as_text=True)
    assert '<option value="School of Kochi"' not in page
    page = client.get("/admin/departments?place=Bangalore&school=School+of+Kochi").get_data(as_text=True)
    assert "No departments match in Bangalore" in page and "Show 1 in all places" in page


def test_the_departments_filter_form_sends_no_none(app, client):
    make_department(app, "SPS", "Department of Sports Science", "School of Sports Science & Research")
    _admin(app, client)
    page = client.get("/admin/departments?place=").get_data(as_text=True)
    assert 'value="None"' not in page
    # a link saved from the old form still finds them
    page = client.get("/admin/departments?place=None&campus=None&q=&school=School+of+Sports+Science+%26+Research"
                      ).get_data(as_text=True)
    assert "Department of Sports Science" in page and "No departments match" not in page
