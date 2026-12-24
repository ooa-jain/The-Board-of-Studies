"""Progress mail: congratulations and "let's finish it" to Bangalore's
departments, addressed from the Office's two Excel files."""

import io
import smtplib

import pytest
from openpyxl import Workbook
from test_workflow import DEPT_INFO_OK, login, make_department


def _xlsx(*sheets):
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets:
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


LIST = _xlsx(("Untitled", [
    ["Sl No", "Department", "HoD Name", "Email", "CC", "Username", "Password", "Status"],
    [1, "Department of Commerce", "Dr. Asha", "asha@example.edu", "dean@example.edu , office@example.edu", "BNG_com", "s3cretpw", "Sent"],
    [2, "Department of Physics", "Dr. Ravi", "ravi@example.edu", "dean@example.edu", "BNG_phy", "s3cretpw", "Sent"],
    [3, "Department of Commerce", "Dr. Kochi", "kochi@example.edu", "", "KCH_com", "s3cretpw", "Sent"]]))
HEADS = ["Department ", "Please provide your Departmental Common Mail Id ", "Name of the Nominated SPOC 1", "Designation  SPOC 1",
         "EMail ID - SPOC 1", "Contact Number  SPOC 1", "Name of the Nominated SPOC 2", "Designation  SPOC 2",
         "EMail ID - SPOC 2", "Contact Number SPOC 2"]
SPOCS = _xlsx(
    ("Form Responses 1", [["Timestamp"] + HEADS + ["Location"]]),
    ("Pivot Table 3_Bangalore", [
        HEADS,
        ["Department of Commerce", "common@example.edu", "Dr  One ", "", "Dr One <one@example.edu>", 1, "Dr Two", "", " two@example.edu ", 2],
        [None, None, None, None, "ONE@example.edu", 1, "Dr Three", "", "three@example.edu", 3],
        ["DEPARTMENT OF PHYSICS", "", "Dr. Ravi", "", "ravi@example.edu", 1, "nil", "nil", "nil", "nil"],
        ["Department of Magic", "", "X", "", "x@example.edu", 1, "", "", "", ""]]),
    ("Pivot Table 2_Kochi", [HEADS, ["Department of Commerce", "", "K", "", "k@example.edu", 1, "", "", "", ""]]))


@pytest.fixture()
def office(app, client, monkeypatch):
    """Commerce in progress, Physics not begun, Kochi's Commerce begun; the
    Office signed in; mails caught in `client.out`."""
    from app import notify
    from app.db import get_db
    users = {}
    for code, name, user, campus in (("COM", "Department of Commerce", "BNG_com", "Jain Global Campus"),
                                     ("PHY", "Department of Physics", "BNG_phy", "Jayanagar Campus"),
                                     ("KCOM", "Department of Commerce", "KCH_com", "Kochi Campus")):
        users[code] = make_department(app, code, name)
        with app.app_context():
            get_db().departments.update_one({"dept_code": code}, {"$set": {"username": user, "campus": campus}})
    for code in ("COM", "KCOM"):
        login(client, *users[code])
        assert client.post("/department/api/dept_info/submit", json=DEPT_INFO_OK).get_json()["ok"]
        client.get("/logout")
    client.out = []
    monkeypatch.setattr(notify, "deliver_mail", lambda to, s, b, c=None, cc=(): client.out.append((to, list(cc), s, b)) or [])
    app.config.update(SMTP_HOST="smtp.example.com", SMTP_FROM="office@example.com", PUBLIC_URL="https://portal.example.com")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    return client


def _upload(client, *blobs):
    return client.post("/admin/progress-mail/list", data={"files": [(io.BytesIO(b), f"f{i}.xlsx") for i, b in enumerate(blobs)]},
                       content_type="multipart/form-data", follow_redirects=True).get_data(as_text=True)


def _records(app):
    from app.db import get_db
    with app.app_context():
        return {m["dept_code"]: m for m in get_db().mail_list.find({}, {"_id": 0})}


def test_the_two_files_are_matched_and_no_password_is_kept(app, office):
    page = _upload(office, SPOCS, LIST)
    recs = _records(app)
    assert set(recs) == {"COM", "PHY"}                                   # Bangalore only
    assert [p["email"] for p in recs["COM"]["spoc"]] == ["one@example.edu", "two@example.edu", "three@example.edu"]
    assert recs["COM"]["hod"] == [{"name": "Dr. Asha", "email": "asha@example.edu"}]
    assert recs["COM"]["cc"] == ["dean@example.edu", "office@example.edu"]
    assert "s3cretpw" not in str(recs) and "s3cretpw" not in page
    assert "Department of Magic" in page and "k@example.edu" not in str(recs)     # reported, never guessed


def test_two_departments_of_one_name_are_told_apart_by_the_mailing_list(app, office):
    make_department(app, "COM2", "Department of Commerce")
    page = _upload(office, SPOCS)                                        # the SPOC file alone cannot say which
    assert not any(r.get("spoc") for c, r in _records(app).items() if c.startswith("COM"))
    assert "more than one department has this name" in page
    _upload(office, LIST, SPOCS)                                         # only one of the two is on the mailing list
    recs = _records(app)
    assert len(recs["COM"]["spoc"]) == 3 and not recs["COM2"]["spoc"]


def test_each_department_gets_the_mail_of_where_it_stands(app, office):
    _upload(office, LIST, SPOCS)
    assert office.out == []                                              # reading the list sends nothing
    office.post("/admin/progress-mail/send", data={"dept": ["COM", "PHY", "KCOM"]})
    (to, cc, subject, body), = office.out                                # not begun: none; Kochi: none
    assert to == ["asha@example.edu", "one@example.edu", "two@example.edu", "three@example.edu"]
    assert cc == ["dean@example.edu", "office@example.edu"]
    assert "let's finish it" in subject and "Dear Dr. Asha, Dr One, Dr Two and Dr Three" in body
    assert "Congratulations on your progress" in body and "Curriculum" in body and "https://portal.example.com" in body
    page = office.get("/admin/progress-mail").get_data(as_text=True)
    assert ">Sent<" in page and "checked>" not in page                   # nothing is ticked until the Office does


def test_a_complete_department_is_congratulated(app):
    from app.progress_mail import mail_for
    row = {"fill": "complete", "percent": 100, "board": [{"title": "Curriculum", "status": "submitted"}],
           "dept": {"dept_code": "COM", "dept_name": "Department of Commerce"}}
    m = mail_for(row, {"hod": [{"name": "Dr. Asha", "email": "a@example.edu"}]}, "2027-28")
    assert m["subject"].startswith("BoS Portal: Congratulations!") and "has completed all its stages" in m["body"]
    assert "Still to complete" not in m["body"] and "finish it" not in m["body"]
    assert mail_for({**row, "fill": "not_started"}, None, "2027-28") is None


def test_the_test_mail_goes_to_the_typed_address_only(app, office):
    _upload(office, LIST, SPOCS)
    office.post("/admin/progress-mail/test", data={"email": "me@example.edu"})
    assert [o[0] for o in office.out] == [["me@example.edu"]] * 2 and not any(o[1] for o in office.out)
    assert all("(test)" in o[2] for o in office.out)
    assert not any(r.get("last") for r in _records(app).values())


def test_a_department_is_not_mailed_twice_at_once(app, office):
    from app.db import get_db, now
    _upload(office, LIST, SPOCS)
    with app.app_context():
        get_db().mail_list.update_one({"dept_code": "COM"}, {"$set": {"sending": now()}})
    office.post("/admin/progress-mail/send", data={"dept": ["COM"]})
    assert office.out == []


def test_a_refused_mailbox_is_tried_once_and_said(app, office, monkeypatch):
    from app import notify, progress_mail
    tried = []

    def refuse(to, *a, **k):
        tried.append(to)
        raise smtplib.SMTPAuthenticationError(535, b"Authentication failed")
    monkeypatch.setattr(notify, "deliver_mail", refuse)
    _upload(office, LIST, SPOCS)
    mail = {"kind": "in_progress", "percent": 40, "to": [{"name": "", "email": "a@example.edu"}], "cc": [], "subject": "s", "body": "b"}
    with app.app_context():
        assert progress_mail.send([{**mail, "dept_code": c} for c in ("COM", "PHY")], "office") == 2
    assert len(tried) == 1
    assert all("Authentication failed" in r["last"]["why"] and "sending" not in r for r in _records(app).values())


def test_cc_and_refused_addresses(app, monkeypatch):
    from app import notify
    seen = {}

    class Server:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def send_message(self, msg):
            seen["cc"] = msg["Cc"]
            return {"bad@example.edu": (550, b"no such user")}
    monkeypatch.setattr(notify.smtplib, "SMTP_SSL", Server)
    conf = {"SMTP_HOST": "h", "SMTP_FROM": "o@example.edu", "SMTP_PORT": 465}
    assert notify.deliver_mail(["bad@example.edu"], "s", "b", conf, cc=["c@example.edu"]) == ["bad@example.edu"]
    assert seen["cc"] == "c@example.edu"
