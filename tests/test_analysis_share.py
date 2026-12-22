"""The Office's analysis: who has started filling, its share link and its PDF."""

import re

from test_workflow import DEPT_INFO_OK, login, make_department


def _admin(app, client):
    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])


def _two(app, client):
    u, p = make_department(app)
    make_department(app, code="ENG", name="Department of English")
    login(client, u, p)
    client.post("/department/api/dept_info/submit", json=DEPT_INFO_OK)
    _admin(app, client)


def _link(client):
    client.post("/admin/analysis/share")
    page = client.get("/admin/analysis/report").get_data(as_text=True)
    return "/share/a/" + re.search(r"/share/a/([\w-]+)", page).group(1)


def _column(page, key):
    return page.split(f'ar-fill-c is-{key}"')[1].split("</ul>")[0]


def test_it_says_who_has_started_and_who_has_not(app, client):
    _two(app, client)
    page = client.get("/admin/analysis/report").get_data(as_text=True)
    assert "1 of 2 departments have started" in page
    assert "Department of English" in _column(page, "not_started")
    assert "Department of English" not in _column(page, "in_progress")
    assert "1/4 stages" in _column(page, "in_progress")


def test_the_share_link_opens_without_signing_in_and_can_be_stopped(app, client):
    _two(app, client)
    assert "/share/a/" not in client.get("/admin/analysis/report").get_data(as_text=True)     # none until asked for
    link = _link(client)
    assert _link(client) == link                       # pressing again keeps the one link
    client.get("/logout")
    page = client.get(link).get_data(as_text=True)
    assert "Department of English" in page and "Who has started filling" in page
    assert "/admin/" not in page and "Last signed in" not in page and "never signed in" not in page.lower()
    assert client.get("/admin/analysis/report").status_code == 302
    _admin(app, client)
    client.post("/admin/analysis/share", data={"stop": "1"})
    client.get("/logout")
    assert client.get(link).status_code == 404 and client.get(link + "/pdf").status_code == 404
    assert client.get("/share/a/nothing").status_code == 404
    assert client.post("/admin/analysis/share").status_code == 302      # not for the public


def test_the_link_keeps_to_the_departments_it_was_made_for(app, client):
    from app.db import get_db
    _two(app, client)
    link = _link(client)
    with app.app_context():
        get_db().analysis_shares.update_one({}, {"$set": {"codes": ["ENG"]}})
    client.get("/logout")
    page = client.get(link).get_data(as_text=True)
    assert "Department of English" in page and "0 of 1 departments have started" in page


def test_team_only_share_links_ask_for_a_sign_in(app, client):
    from app import db
    _two(app, client)
    link = _link(client)
    with app.app_context():
        db.get_db().settings.update_one({"_id": "app"}, {"$set": {"share_links": "team"}}, upsert=True)
        db.forget_cached()
    assert client.get(link).status_code == 200         # the admin
    client.get("/logout")
    assert client.get(link).status_code == 302


def test_the_pdf(app, client):
    import pypdfium2
    _two(app, client)
    link = _link(client)
    for url in ("/admin/analysis/report.pdf", link + "/pdf"):
        r = client.get(url)
        assert r.mimetype == "application/pdf" and ".pdf" in r.headers["Content-Disposition"]
        text = "".join(p.get_textpage().get_text_range() for p in pypdfium2.PdfDocument(r.data))
        assert "progress report" in text and "Department of English" in text and "Not started" in text
