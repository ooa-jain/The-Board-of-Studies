"""Microsoft Clarity: off until the Office sets its project ID; then on the
public and department pages, never on the Office's own."""

from test_workflow import login, make_department


def _admin(app, client):
    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])


def test_clarity_is_off_until_set_then_public_and_department_pages_only(app, client):
    assert "clarity.ms" not in client.get("/").get_data(as_text=True)
    _admin(app, client)
    year = client.get("/admin/settings").get_data(as_text=True)
    assert 'name="clarity_id"' in year
    from app.db import get_db
    with app.app_context():
        ay = get_db().settings.find_one({"_id": "app"}).get("academic_year") or app.config["ACADEMIC_YEAR"]
    # a bad ID is refused
    client.post("/admin/settings", data={"academic_year": ay, "clarity_id": "bad id<script>"})
    with app.app_context():
        assert not get_db().settings.find_one({"_id": "app"}).get("clarity_id")
    client.post("/admin/settings", data={"academic_year": ay, "clarity_id": "k3x9q2abcd"})
    assert "clarity.ms" not in client.get("/admin/settings").get_data(as_text=True)   # not the Office's pages
    client.get("/logout")
    page = client.get("/").get_data(as_text=True)
    assert "https://www.clarity.ms/tag/" in page and '"k3x9q2abcd"' in page
    u, p = make_department(app)
    login(client, u, p)
    dept = client.get("/department/").get_data(as_text=True)
    assert "clarity.ms" in dept and 'window.clarity("set", "department"' in dept
