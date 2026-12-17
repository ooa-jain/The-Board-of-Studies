"""Department Information's faculty and student numbers, and the Query button:
Technical shows the Help sections, Academics raises a ticket for the Office."""

from test_workflow import DEPT_INFO_OK, login, make_department


def _admin(app, client):
    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])


def test_faculty_and_student_numbers_are_needed_to_submit(app, client):
    u, p = make_department(app)
    login(client, u, p)
    bad = {k: v for k, v in DEPT_INFO_OK.items() if k != "strength"}
    body = client.post("/department/api/dept_info/submit", json=bad).get_json()
    assert body["ok"] is False
    msgs = " ".join(i["message"] for i in body["issues"])
    assert "Number of faculty" in msgs and "Students in 1st year" in msgs
    assert "Students in the higher semester" in msgs

    neg = dict(DEPT_INFO_OK, strength={"faculty_count": -1, "students_first_year": 10,
                                       "students_final_semester": 9})
    body = client.post("/department/api/dept_info/submit", json=neg).get_json()
    assert body["ok"] is False

    assert client.post("/department/api/dept_info/submit", json=DEPT_INFO_OK).get_json()["ok"]


def test_department_page_shows_query_button(app, client):
    u, p = make_department(app)
    login(client, u, p)
    page = client.get("/department/stage/dept_info").get_data(as_text=True)
    assert 'id="query-btn"' in page and "Faculty and students" in page
    assert 'data-query-url="/department/query"' in page


def test_technical_query_lists_help_sections(app, client):
    u, p = make_department(app)
    login(client, u, p)
    d = client.get("/department/query/sections").get_json()
    assert d["help_url"].endswith("/department/help")
    if d["sections"]:
        assert d["sections"][0]["url"].endswith("/department/help#1")
        assert d["sections"][0]["title"]


def test_academic_query_becomes_a_ticket_the_office_resolves(app, client):
    from app.db import get_db
    u, p = make_department(app)
    login(client, u, p)
    r = client.post("/department/query", json={"subject": "Minor credits", "text": "x"})
    assert r.status_code == 400

    r = client.post("/department/query", json={"subject": "Minor credits", "stage": "Curriculum",
                                                "text": "How many credits for the minor?",
                                                "page": "/department/stage/curriculum"}).get_json()
    assert r["ok"] and r["ticket"] == "Q-0001"
    r2 = client.post("/department/query", json={"text": "A second question"}).get_json()
    assert r2["ticket"] == "Q-0002"

    with app.app_context():
        t = get_db().queries.find_one({"ticket": "Q-0001"})
        assert t["dept_code"] == "COM" and t["status"] == "open" and t["where"] == "Curriculum"
        assert get_db().notifications.find_one({"event": "query"})

    # a department cannot see the Office's list
    assert client.get("/admin/queries").status_code in (302, 403)

    _admin(app, client)
    page = client.get("/admin/queries").get_data(as_text=True)
    assert "Q-0001" in page and "How many credits for the minor?" in page and "about Curriculum" in page
    client.post(f"/admin/queries/{t['_id']}/status", data={"status": "resolved"})
    with app.app_context():
        assert get_db().queries.find_one({"ticket": "Q-0001"})["status"] == "resolved"
    page = client.get("/admin/queries?show=open").get_data(as_text=True)
    assert "Q-0001" not in page and "Q-0002" in page
    client.post(f"/admin/queries/{t['_id']}/status", data={"status": "open"})
    with app.app_context():
        assert get_db().queries.find_one({"ticket": "Q-0001"})["status"] == "open"


def test_help_opens_without_signing_in(client):
    """The sign-in page's Help goes to the video and the user manual, which
    need no login."""
    page = client.get("/").get_data(as_text=True)
    assert 'href="/help"' in page
    r = client.get("/help")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "How the portal works" in body and "User manual" in body
    assert "Back to sign in" in body


def test_sign_in_page_plays_the_campus_clip(app, client):
    """The campus clip (Gemini mark removed) plays muted behind the navy side;
    the Help walkthrough opens with it."""
    import json
    from pathlib import Path
    page = client.get("/").get_data(as_text=True)
    assert 'class="login-film"' in page and "video/campus.mp4" in page and "muted" in page
    static = Path(app.static_folder)
    assert (static / "video" / "campus.mp4").stat().st_size > 100_000
    chapters = json.loads((static / "help" / "chapters.json").read_text(encoding="utf-8"))
    assert chapters[0]["start"] == 0 and chapters[1]["start"] > 100      # moved on by the clip


def test_about_is_gone_and_help_is_in_the_bar(client):
    r = client.get("/about")
    assert r.status_code == 301 and r.headers["Location"].endswith("/help")
    page = client.get("/help").get_data(as_text=True)
    assert ">About<" not in page and 'class="nav-theme"' in page and 'class="theme-float"' not in page
    # the sign-in page has no bar: the switch sits in the corner
    assert 'class="theme-float"' in client.get("/").get_data(as_text=True)


_PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4"
        b"\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


def test_bug_report_needs_a_screenshot_and_reaches_the_office(app, client):
    import io
    from app.db import get_db
    u, p = make_department(app)
    login(client, u, p)
    page = client.get("/department/stage/dept_info").get_data(as_text=True)
    assert 'id="bug-btn"' in page and 'id="query-btn"' in page and "Report a bug" in page

    form = {"title": "Upload box stuck", "email": "head@example.edu", "where": "Pre-BoS",
            "text": "The DIAC file does not upload.", "page": "/department/stage/pre_bos"}
    r = client.post("/department/bug", data=form, content_type="multipart/form-data")
    assert r.status_code == 400 and "screenshot" in r.get_json()["error"]
    # not a picture
    r = client.post("/department/bug", data={**form, "screenshot": (io.BytesIO(b"hello"), "x.png", "image/png")},
                    content_type="multipart/form-data")
    assert r.status_code == 400
    r = client.post("/department/bug", data={**form, "screenshot": (io.BytesIO(_PNG), "shot.png", "image/png")},
                    content_type="multipart/form-data").get_json()
    assert r["ok"] and r["ticket"] == "B-0001"
    with app.app_context():
        t = get_db().queries.find_one({"ticket": "B-0001"})
        assert t["kind"] == "bug" and t["where"] == "Pre-BoS" and t["screenshot"]
        assert get_db().notifications.find_one({"event": "bug"})

    _admin(app, client)
    page = client.get("/admin/queries").get_data(as_text=True)
    assert "B-0001" in page and "Upload box stuck" in page and "in Pre-BoS" in page
    shot = client.get(f"/admin/queries/{t['_id']}/screenshot")
    assert shot.status_code == 200 and shot.data == _PNG


def test_query_with_a_screenshot_and_without(app, client):
    import io

    from app.db import get_db
    u, p = make_department(app)
    login(client, u, p)
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    r = client.post("/department/query", data={"stage": "Pre-BoS", "subject": "DIAC", "text": "Who signs the minutes?",
                                               "screenshot": (io.BytesIO(png), "shot.png", "image/png")},
                    content_type="multipart/form-data").get_json()
    assert r["ok"]
    r2 = client.post("/department/query", data={"stage": "Syllabus", "text": "No screenshot here"},
                     content_type="multipart/form-data").get_json()
    assert r2["ok"]
    bad = client.post("/department/query", data={"text": "A bad file", "screenshot": (io.BytesIO(b"hello"), "x.png", "image/png")},
                      content_type="multipart/form-data").get_json()
    assert bad["ok"] is False and "PNG" in bad["error"]
    with app.app_context():
        t1 = get_db().queries.find_one({"ticket": r["ticket"]})
        t2 = get_db().queries.find_one({"ticket": r2["ticket"]})
    assert t1["where"] == "Pre-BoS" and t1.get("screenshot")
    assert t2["where"] == "Syllabus" and not t2.get("screenshot")
    _admin(app, client)
    assert client.get(f"/admin/queries/{t1['_id']}/screenshot").status_code == 200


def test_the_mails_a_ticket_sends(app):
    from app.queries import mails_for
    t = {"ticket": "Q-0007", "kind": "academics", "dept_code": "COM", "dept_name": "Department of Commerce",
         "subject": "Minor credits", "text": "How many?", "where": "Curriculum",
         "name": "Asha", "email": "asha@example.edu"}
    office = ["office1@example.edu", "office2@example.edu"]
    raised = mails_for(t, "raised", office, "https://portal.example")
    assert [m[0] for m in raised] == [["asha@example.edu"], office]
    assert "Q-0007 is raised" in raised[0][1] and "new query Q-0007 from Department of Commerce" in raised[1][1]
    assert "https://portal.example/admin/queries" in raised[1][2]
    done = mails_for({**t, "reply": "Four credits."}, "resolved", office)
    assert done[0][0] == ["asha@example.edu"] and "Four credits." in done[0][2]
    # nobody to write to: no mail to the department, the Office still gets it
    with app.app_context():
        assert [m[0] for m in mails_for({**t, "email": ""}, "raised", office)] == [office]


def test_the_office_s_reply_reaches_the_department(app, client):
    from app.db import get_db
    u, p = make_department(app)
    login(client, u, p)
    client.post("/department/query", json={"subject": "Minor credits", "text": "How many credits for the minor?"})
    with app.app_context():
        t = get_db().queries.find_one({"ticket": "Q-0001"})
    _admin(app, client)
    page = client.get("/admin/queries").get_data(as_text=True)
    assert 'name="reply"' in page
    client.post(f"/admin/queries/{t['_id']}/status", data={"status": "resolved", "reply": "Four credits each."})
    page = client.get("/admin/queries?show=resolved").get_data(as_text=True)
    assert "Four credits each." in page
    # the department sees it on its home page and the bell
    client.get("/logout")
    login(client, u, p)
    page = client.get("/department/").get_data(as_text=True)
    assert 'id="query-replies"' in page and "Four credits each." in page and "Q-0001" in page
    assert "#query-replies" in page
    client.post(f"/department/query/{t['_id']}/seen")
    page = client.get("/department/").get_data(as_text=True)
    assert 'id="query-replies"' not in page
    # resolved without a reply: nothing to read
    client.post("/department/query", json={"text": "A second question"})
    with app.app_context():
        t2 = get_db().queries.find_one({"ticket": "Q-0002"})
    _admin(app, client)
    client.post(f"/admin/queries/{t2['_id']}/status", data={"status": "resolved"})
    client.get("/logout")
    login(client, u, p)
    assert 'id="query-replies"' not in client.get("/department/").get_data(as_text=True)


def test_the_fallback_mail_server_is_tried_after_the_first():
    from app.notify import smtp_servers
    c = {"SMTP_HOST": "", "SMTP_FROM": "",
         "SMTP_FALLBACK_HOST": "smtp.example.com", "SMTP_FALLBACK_PORT": 465,
         "SMTP_FALLBACK_USER": "office@example.com", "SMTP_FALLBACK_PASSWORD": "x",
         "SMTP_FALLBACK_FROM": "Office <office@example.com>"}
    s = smtp_servers(c)
    assert len(s) == 1 and s[0]["host"] == "smtp.example.com" and s[0]["ssl"] is True
    c.update(SMTP_HOST="smtp.first.example", SMTP_FROM="a@first.example", SMTP_PORT=587)
    assert [x["host"] for x in smtp_servers(c)] == ["smtp.first.example", "smtp.example.com"]
    assert smtp_servers({}) == []
