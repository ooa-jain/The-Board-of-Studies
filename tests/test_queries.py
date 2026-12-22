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
    assert "Number of faculty" in msgs and "UG students in 1st semester" in msgs
    assert "UG students in the higher semesters" in msgs
    assert "PG students in 1st semester" in msgs and "PG students in the higher semesters" in msgs

    neg = dict(DEPT_INFO_OK, strength={"faculty_count": -1, "ug_first_semester": 10, "ug_higher_semesters": 9,
                                       "pg_first_semester": 1, "pg_higher_semesters": 1})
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
    assert r["ok"] and r["ticket"].startswith("Q-0001-")
    r2 = client.post("/department/query", json={"text": "A second question"}).get_json()
    assert r2["ticket"].startswith("Q-0002-")

    with app.app_context():
        t = get_db().queries.find_one({"ticket": {"$regex": "^Q-0001-"}})
        assert t["dept_code"] == "COM" and t["status"] == "open" and t["where"] == "Curriculum"
        assert get_db().notifications.find_one({"event": "query"})

    # a department cannot see the Office's list
    assert client.get("/admin/queries").status_code in (302, 403)

    _admin(app, client)
    page = client.get("/admin/queries").get_data(as_text=True)
    assert "Q-0001" in page and "How many credits for the minor?" in page and "about Curriculum" in page
    client.post(f"/admin/queries/{t['_id']}/status", data={"status": "resolved"})
    with app.app_context():
        assert get_db().queries.find_one({"ticket": {"$regex": "^Q-0001-"}})["status"] == "resolved"
    page = client.get("/admin/queries?show=open").get_data(as_text=True)
    assert "Q-0001" not in page and "Q-0002" in page
    client.post(f"/admin/queries/{t['_id']}/status", data={"status": "open"})
    with app.app_context():
        assert get_db().queries.find_one({"ticket": {"$regex": "^Q-0001-"}})["status"] == "open"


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
    assert r["ok"] and r["ticket"].startswith("B-0001-")
    with app.app_context():
        t = get_db().queries.find_one({"ticket": {"$regex": "^B-0001-"}})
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
    assert [m[0] for m in raised] == [["asha@example.edu"], [office[0]], [office[1]]]
    assert "Q-0007 is raised" in raised[0][1] and "new query Q-0007 from Department of Commerce" in raised[1][1]
    assert "https://portal.example/admin/queries" in raised[1][2]
    done = mails_for({**t, "reply": "Four credits."}, "resolved", office)
    assert done[0][0] == ["asha@example.edu"] and "Four credits." in done[0][2]
    # the Office hears about a resolved ticket too
    assert [m[0] for m in done[1:]] == [[office[0]], [office[1]]] and "is resolved" in done[1][1]
    # nobody to write to: no mail to the department, the Office still gets it
    with app.app_context():
        assert [m[0] for m in mails_for({**t, "email": ""}, "raised", office)] == [[office[0]], [office[1]]]


def test_the_office_s_reply_reaches_the_department(app, client):
    from app.db import get_db
    u, p = make_department(app)
    login(client, u, p)
    client.post("/department/query", json={"subject": "Minor credits", "text": "How many credits for the minor?"})
    with app.app_context():
        t = get_db().queries.find_one({"ticket": {"$regex": "^Q-0001-"}})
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
    assert "/department/queries" in page          # the bell opens My queries
    client.post(f"/department/query/{t['_id']}/seen")
    page = client.get("/department/").get_data(as_text=True)
    assert 'id="query-replies"' not in page
    # resolved without a reply: nothing to read
    client.post("/department/query", json={"text": "A second question"})
    with app.app_context():
        t2 = get_db().queries.find_one({"ticket": {"$regex": "^Q-0002-"}})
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


def test_the_tracker_number_carries_the_date():
    from datetime import datetime, timezone
    from app.queries import ticket_no, tracker
    at = datetime(2026, 12, 17, 6, 0, tzinfo=timezone.utc)
    assert ticket_no(12, "Q", at) == "Q-0012-17DEC26"
    assert ticket_no(3, "B", datetime(2026, 12, 16, 20, 0)) == "B-0003-17DEC26"     # IST is next day
    assert tracker({"ticket": "Q-0012", "number": 12, "at": at}) == "Q-0012-17DEC26"
    assert tracker({"ticket": "Q-0012-17DEC26", "number": 12, "at": at}) == "Q-0012-17DEC26"


def _mail_app(app, **cfg):
    app.config.update(QUERY_MAIL_IN_TESTS=True, QUERY_MAIL_SYNC=True, **cfg)


def test_a_ticket_keeps_what_happened_to_its_mail(app, client, monkeypatch):
    from app import notify
    from app.db import get_db
    login(client, *make_department(app))
    _mail_app(app, SMTP_HOST="", SMTP_FALLBACK_HOST="")
    client.post("/department/query", json={"subject": "A", "stage": "Curriculum", "text": "first one"})
    sent = []
    _mail_app(app, SMTP_HOST="smtp.example.com", SMTP_FROM="office@example.com",
              QUERY_MAIL_TO=["office@example.com"])
    monkeypatch.setattr(notify, "deliver_mail", lambda to, s, b, c=None: sent.append(to))
    client.post("/department/query", json={"subject": "B", "stage": "Curriculum", "text": "second two"})

    def boom(*a, **k):
        raise OSError("connection refused")
    monkeypatch.setattr(notify, "deliver_mail", boom)
    client.post("/department/query", json={"subject": "C", "stage": "Curriculum", "text": "third three"})
    with app.app_context():
        m = {t["subject"]: t.get("mail") or {} for t in get_db().queries.find()}
    assert m["A"]["status"] == "skipped" and ".env" in m["A"]["why"]
    assert m["B"]["status"] == "sent" and sent and "office@example.com" in m["B"]["to"]
    assert m["C"]["status"] == "failed" and "connection refused" in m["C"]["why"]
    _admin(app, client)
    page = client.get("/admin/queries").get_data(as_text=True)
    assert "Not mailed" in page and "Mailed" in page and "Mail failed" in page
    assert "smtp.example.com:587" in page and "Send test mail" in page


def test_the_test_mail_says_what_the_server_answered(app, client, monkeypatch):
    from app import notify
    _admin(app, client)
    app.config.update(SMTP_HOST="", SMTP_FALLBACK_HOST="")
    page = client.post("/admin/queries/test-mail", follow_redirects=True).get_data(as_text=True)
    assert "not set up on the server" in page
    app.config.update(SMTP_HOST="smtp.example.com", SMTP_FROM="office@example.com", QUERY_MAIL_TO=["o@example.com"])

    def boom(*a, **k):
        raise OSError("535 authentication failed")
    monkeypatch.setattr(notify, "deliver_mail", boom)
    page = client.post("/admin/queries/test-mail", follow_redirects=True).get_data(as_text=True)
    assert "535 authentication failed" in page
    monkeypatch.setattr(notify, "deliver_mail", lambda *a, **k: None)
    page = client.post("/admin/queries/test-mail", follow_redirects=True).get_data(as_text=True)
    assert "Test mail sent to o@example.com" in page


def test_the_tracker_filters_by_department_and_exports(app, client):
    import io
    from openpyxl import load_workbook
    login(client, *make_department(app, "COM", "Department of Commerce", "School of Commerce"))
    client.post("/department/query", json={"subject": "Commerce one", "stage": "Curriculum", "text": "commerce question"})
    client.get("/logout")
    login(client, *make_department(app, "PHY", "Department of Physics", "School of Sciences"))
    client.post("/department/query", json={"subject": "Physics one", "stage": "Curriculum", "text": "physics question"})
    _admin(app, client)
    page = client.get("/admin/queries?show=all").get_data(as_text=True)
    assert "Commerce one" in page and "Physics one" in page and 'id="q-dept"' in page
    page = client.get("/admin/queries?show=all&dept=PHY").get_data(as_text=True)
    assert "Physics one" in page and "Commerce one" not in page
    r = client.get("/admin/queries/export.xlsx?show=all&dept=PHY")
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.data)).active
    rows = list(ws.values)
    assert rows[0][:3] == ("Tracker no", "Kind", "Department") and len(rows) == 2
    assert rows[1][0].startswith("Q-") and rows[1][0].count("-") == 2 and rows[1][9] == "Physics one"


def test_the_mail_box_names_what_is_missing_without_values(app, client):
    _admin(app, client)
    app.config.update(SMTP_HOST="", SMTP_FALLBACK_HOST="", SMTP_PASSWORD="s3cret-value")
    page = client.get("/admin/queries").get_data(as_text=True)
    assert "is-missing" in page and "SMTP_HOST" in page and "/var/www/jain-bos-portal/.env" in page
    assert "s3cret-value" not in page


def test_office_addresses_set_in_the_portal(app, client):
    from app.queries import mails_for, office_addresses
    _admin(app, client)
    app.config["QUERY_MAIL_TO"] = ["env@example.com"]
    client.post("/admin/queries/mail-to", data={"email": "not-an-address"})
    client.post("/admin/queries/mail-to", data={"email": "office@jainuniversity.ac.in"})
    client.post("/admin/queries/mail-to", data={"email": "ENV@example.com"})
    with app.test_request_context():
        got = office_addresses()
        assert got == ["env@example.com", "office@jainuniversity.ac.in"]
        t = {"ticket": "Q-0001", "dept_name": "D", "text": "hello", "email": "x@example.com"}
        assert [m[0] for m in mails_for(t, "raised", got)[1:]] == [[a] for a in got]
    page = client.get("/admin/queries").get_data(as_text=True)
    assert "office@jainuniversity.ac.in" in page
    client.post("/admin/queries/mail-to/remove", data={"email": "office@jainuniversity.ac.in"})
    with app.test_request_context():
        assert office_addresses() == ["env@example.com"]


def test_the_office_and_the_department_comment_on_a_ticket(app, client, monkeypatch):
    from app import notify
    from app.db import get_db
    u, p = make_department(app)
    login(client, u, p)
    client.post("/department/query", json={"subject": "Minors", "stage": "Curriculum", "text": "How many minors?"})
    sent = []
    _mail_app(app, SMTP_HOST="smtp.example.com", SMTP_FROM="office@example.com", QUERY_MAIL_TO=["office@example.com"])
    monkeypatch.setattr(notify, "deliver_mail", lambda to, s, b, c=None: sent.append((to, s, b)))
    with app.app_context():
        t = get_db().queries.find_one()
    _admin(app, client)
    client.post(f"/admin/queries/{t['_id']}/comment", data={"text": "Two minors, please."})
    assert any("comment on your query" in s and "Two minors, please." in b for _, s, b in sent)
    page = client.get("/admin/queries").get_data(as_text=True)
    assert "Two minors, please." in page and "Add comment" in page

    client.get("/logout")
    login(client, u, p)
    home = client.get("/department/").get_data(as_text=True)
    assert "Two minors, please." in home
    mine = client.get("/department/queries").get_data(as_text=True)
    assert "Two minors, please." in mine and "How many minors?" in mine and "Send comment" in mine
    with app.app_context():
        assert get_db().queries.find_one()["reply_seen"] is True
    sent.clear()
    client.post(f"/department/queries/{t['_id']}/comment", data={"text": "Thanks, and the credits?"})
    assert sent and sent[0][0] == ["office@example.com"] and "commented on query" in sent[0][1]
    with app.app_context():
        doc = get_db().queries.find_one()
        assert [c["by"] for c in doc["comments"]] == ["office", "department"]
    _admin(app, client)
    assert "Thanks, and the credits?" in client.get("/admin/queries").get_data(as_text=True)


def test_a_missing_mail_password_and_a_joined_line_are_named(app, client, monkeypatch):
    import smtplib
    import pytest
    from app.notify import deliver_mail
    _admin(app, client)
    app.config.update(SMTP_HOST="", SMTP_FALLBACK_HOST="smtp.example.com", SMTP_FALLBACK_PORT=465,
                      SMTP_FALLBACK_USER="office@example.com", SMTP_FALLBACK_PASSWORD="",
                      SMTP_FALLBACK_FROM="office@example.com")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-abc QUERY_MAIL_TO=a@example.com")
    page = client.get("/admin/queries").get_data(as_text=True)
    assert "SMTP_FALLBACK_PASSWORD is missing" in page and "runs into another setting" in page
    assert "sk-test-abc" not in page

    def no_connect(*a, **k):
        raise AssertionError("should not connect without a password")
    monkeypatch.setattr(smtplib, "SMTP_SSL", no_connect)
    with app.app_context():
        with pytest.raises(RuntimeError, match="add SMTP_FALLBACK_PASSWORD"):
            deliver_mail(["x@example.com"], "s", "b")


def test_the_test_button_beside_one_address_mails_only_it(app, client, monkeypatch):
    from app import notify
    _admin(app, client)
    app.config.update(SMTP_HOST="smtp.example.com", SMTP_FROM="office@example.com", QUERY_MAIL_TO=[])
    client.post("/admin/queries/mail-to", data={"email": "one@example.com"})
    client.post("/admin/queries/mail-to", data={"email": "two@example.com"})
    sent = []
    monkeypatch.setattr(notify, "deliver_mail", lambda to, s, b, c=None: sent.append(to))
    page = client.post("/admin/queries/test-mail", data={"email": "two@example.com"},
                       follow_redirects=True).get_data(as_text=True)
    assert sent == [["two@example.com"]] and "Test mail sent to two@example.com" in page
    page = client.get("/admin/queries").get_data(as_text=True)
    assert ">Test</button>" in page and "Send test mail to all" in page


def _desk_link(app, email):
    from app.queries import desk_token
    with app.test_request_context():
        return "/desk/" + desk_token(email)


def test_each_office_address_gets_its_own_desk_link(app, client, monkeypatch):
    """The Office's query mails link to the Queries desk: every query, with
    comment and resolve, without signing in — for that address only."""
    from app import notify
    from app.db import get_db
    u, p = make_department(app)
    login(client, u, p)
    sent = []
    _mail_app(app, SMTP_HOST="smtp.example.com", SMTP_FROM="office@example.com", PUBLIC_URL="https://portal.example",
              QUERY_MAIL_TO=["one@example.com", "two@example.com"])
    monkeypatch.setattr(notify, "deliver_mail", lambda to, s, b, c=None: sent.append((to, s, b)))
    client.post("/department/query", json={"subject": "Minor credits", "stage": "Curriculum",
                                           "text": "How many credits for the minor?"})
    office = {to[0]: b for to, s, b in sent if to[0].endswith("@example.com") and "new query" in s}
    assert set(office) == {"one@example.com", "two@example.com"}
    link1 = office["one@example.com"].split("Open the Queries desk: https://portal.example")[1].split()[0]
    assert "/desk/" in link1 and link1 not in office["two@example.com"]

    client.get("/logout")                           # no sign-in needed
    page = client.get(link1.split("#")[0]).get_data(as_text=True)
    assert "Queries desk" in page and "How many credits for the minor?" in page and "one@example.com" in page
    with app.app_context():
        t = get_db().queries.find_one()
    base = link1.split("#")[0]
    sent.clear()
    client.post(f"{base}/{t['_id']}/comment", data={"text": "Two minors, please."})
    assert any("comment on your query" in s for _, s, _b in sent)
    sent.clear()
    client.post(f"{base}/{t['_id']}/status", data={"status": "resolved", "reply": "Done."})
    with app.app_context():
        t = get_db().queries.find_one()
    assert t["status"] == "resolved" and t["resolved_by"] == "one@example.com"
    assert any(to == ["two@example.com"] and "is resolved" in s for to, s, _b in sent)
    # nothing else in the admin opens
    assert client.get("/admin/queries").status_code in (302, 401, 403)


def test_a_desk_link_stops_when_forged_old_or_removed(app, client, monkeypatch):
    from app import queries
    app.config["QUERY_MAIL_TO"] = ["one@example.com"]
    good = _desk_link(app, "one@example.com")
    assert client.get(good).status_code == 200
    assert client.get(good + "x").status_code == 410
    assert client.get(_desk_link(app, "stranger@example.com")).status_code == 410
    monkeypatch.setattr(queries, "DESK_DAYS", -1)       # older than allowed
    assert client.get(good).status_code == 410
    monkeypatch.setattr(queries, "DESK_DAYS", 30)
    app.config["QUERY_MAIL_TO"] = []                    # address removed
    assert client.get(good).status_code == 410


def test_office_mails_are_html_with_the_logo():
    from email.message import EmailMessage
    from app.notify import add_html
    m = EmailMessage()
    body = "Dept raised query Q-1.\n\nOpen the Queries desk: https://p.example/desk/abc\n\n— BoS Academic Portal"
    m.set_content(body)
    add_html(m, "BoS Portal: new query", body)
    html = m.get_body(("html",)).get_content()
    assert 'src="cid:jain-logo"' in html and 'href="https://p.example/desk/abc"' in html
    assert ">Open the Queries desk</a>" in html
    assert any(p.get_content_type() == "image/png" for p in m.walk())


def test_the_demo_query_mail(app, client, monkeypatch):
    from app import notify
    _admin(app, client)
    sent = []
    app.config.update(SMTP_HOST="smtp.example.com", SMTP_FROM="office@example.com",
                      PUBLIC_URL="https://portal.example", QUERY_MAIL_TO=["one@example.com"])
    monkeypatch.setattr(notify, "deliver_mail", lambda to, s, b, c=None: sent.append((to, s, b)))
    r = client.post("/admin/queries/demo-mail", follow_redirects=True)
    assert "Demo query mail sent to one@example.com" in r.get_data(as_text=True)
    assert sent[0][0] == ["one@example.com"] and "(demo)" in sent[0][1] and "/desk/" in sent[0][2]


# ------------------------------------------------------------------ students, UG and PG apart

def _saved(app):
    from app.db import get_db
    with app.app_context():
        return get_db().submissions.find_one({"dept_code": "COM"})["stages"]["dept_info"]["data"]["strength"]


def test_ug_and_pg_students_are_asked_apart_and_added_up(app, client):
    u, p = make_department(app)
    login(client, u, p)
    assert client.post("/department/api/dept_info/save", json=DEPT_INFO_OK).get_json()["ok"]
    st = _saved(app)
    assert (st["students_first_year"], st["students_final_semester"]) == (120, 98)
    assert client.post("/department/api/dept_info/submit", json=DEPT_INFO_OK).get_json()["ok"]
    assert _saved(app)["students_first_year"] == 120


def test_a_level_the_department_does_not_run_may_stay_empty(app, client):
    u, p = make_department(app)
    login(client, u, p)
    only = lambda deg: [r for r in DEPT_INFO_OK["programmes_offered"] if r["degree"] == deg]
    st = {"faculty_count": 5, "ug_first_semester": 40, "ug_higher_semesters": 35}
    body = client.post("/department/api/dept_info/submit", json={**DEPT_INFO_OK, "strength": st}).get_json()
    assert not body["ok"] and any("PG students" in i["message"] for i in body["issues"])      # it runs a PG
    body = client.post("/department/api/dept_info/submit",
                       json={**DEPT_INFO_OK, "strength": st, "programmes_offered": only("UG")}).get_json()
    assert body["ok"], body["issues"]
    assert (_saved(app)["pg_first_semester"], _saved(app)["students_first_year"]) == (0, 40)


def test_a_total_saved_before_is_kept():
    from app.schema import add_students
    old = {"strength": {"faculty_count": 5, "students_first_year": 200, "students_final_semester": 150}}
    assert add_students(old)["strength"] == old["strength"]
