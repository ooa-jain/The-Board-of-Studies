"""Incomplete mail (admin): who submitted with the skill mapping or a track
left, and a mail to the addresses the Office ticks."""

import copy
import io
import smtplib

import pytest
from openpyxl import Workbook, load_workbook
from test_skill_mandatory import _course, _mapped
from test_workflow import login, make_department

URL = "/admin/incomplete-mail"
FET = {"faculty": "Faculty of Engineering and Technology", "school": "School of Engineering and Technology",
       "credit_rules": "flow"}
UG = [{"programme_code": "BT", "programme_name": "Bachelor of Technology", "degree": "UG"},
      {"programme_code": "MT", "programme_name": "Master of Technology", "degree": "PG"}]
TREE = {"Professional": ["Full-Stack"]}
BASKET = [{"elective_track": "Professional", "elective_subtrack": "Full-Stack", "semester": 5, "course_code": "T1",
           "course_title": "Backend", "credits": 3}]


def _xlsx(**tabs):
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in tabs.items():
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


MAIN = [["Sl No", "Department", "HoD Name", "Email", "CC", "Username", "Password"],
        [1, "Department of ECE", "Dr. Asha", "asha@example.edu", "old@example.edu", "BNG_ece", "s3cretpw"],
        [2, "Department of Magic", "Dr. X", "x@example.edu", "", "BNG_magic", "s3cretpw"]]
BOS = [["Send", "Department", "School", "To", "CC", "Completed mail sent", "Note", "Username"],
       [False, "Department of ECE", "S", "asha@example.edu, one@example.edu, two@example.edu", "dean@example.edu", "", "", "BNG_ece"],
       [False, "TEST 1", "", "tester@example.edu", "", "", "", ""]]


def _db():
    from app.db import get_db
    return get_db()


def _put(app, code, prog, **parts):
    """The department's parts, as submitted (or (status, data))."""
    with app.app_context():
        put = {}
        for key, v in parts.items():
            status, data = v if isinstance(v, tuple) else ("submitted", v)
            put[f"programmes.{prog}.{key}"] = {"status": status, "data": data}
        _db().submissions.update_one({"dept_code": code, "academic_year": app.config["ACADEMIC_YEAR"]}, {"$set": put}, upsert=True)


def _make(app, code, name, master=UG, **fields):
    make_department(app, code, name)
    with app.app_context():
        _db().departments.update_one({"dept_code": code}, {"$set": {
            "username": "BNG_" + code.lower(), "campus": "Jain Global Campus", "programmes_master": master, **fields}})


def _gaps(app, code):
    from app.incomplete import gaps
    with app.test_request_context():
        d = _db().departments.find_one({"dept_code": code})
        return gaps(_db().submissions.find_one({"dept_code": code}), d)


@pytest.fixture()
def office(app, client, monkeypatch):
    from app import notify
    _make(app, "ECE", "Department of ECE", **FET)
    _put(app, "ECE", "BT", prog_curriculum={"details": {}}, prog_syllabus={"courses": [_course(), _mapped(_course("25BCM302"))]})
    with app.app_context():
        _db().people.insert_one({"dept_code": "ECE", "name": "Filler", "email": "fill@example.edu"})
    client.out = []
    monkeypatch.setattr(notify, "deliver_mail", lambda to, s, b, c=None, cc=(): client.out.append((to, list(cc), s, b)) or [])
    app.config.update(SMTP_HOST="smtp.example.com", SMTP_FROM="office@example.com", PUBLIC_URL="https://portal.example.com")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    return client


def _upload(client, blob):
    return client.post(URL + "/list", data={"file": (io.BytesIO(blob), "f.xlsx")}, content_type="multipart/form-data",
                       follow_redirects=True).get_data(as_text=True)


# ---- what is left ----------------------------------------------------------

def test_only_what_is_submitted_and_left_is_listed(app):
    _make(app, "ECE", "Department of ECE", **FET)
    _put(app, "ECE", "BT", prog_curriculum={"details": {}}, prog_syllabus={"courses": [_course(), _mapped(_course("25BCM302"))]})
    left = _gaps(app, "ECE")
    assert left["skills"] == ["Bachelor of Technology, Syllabus, Batch 2027–2028: 1 of 2 courses left"]
    assert len(left["skills"]) == 1 and left["tracks"] == ["Bachelor of Technology, Curriculum: no track added"]
    # drafts are not spoken of
    _put(app, "ECE", "BT", prog_curriculum=("draft", {"details": {}}), prog_syllabus=("draft", {"courses": [_course()]}))
    assert _gaps(app, "ECE") == {"skills": [], "tracks": []}


def test_a_complete_page_is_not_listed(app):
    _make(app, "ECE", "Department of ECE", **FET)
    done = {"details": {"dse_tracks": TREE}, "dse_basket": BASKET}
    _put(app, "ECE", "BT", prog_curriculum=done, prog_syllabus={"courses": [_mapped(_course())]})
    assert _gaps(app, "ECE") == {"skills": [], "tracks": []}
    _put(app, "ECE", "BT", prog_curriculum={**done, "dse_basket": []})
    assert _gaps(app, "ECE")["tracks"] == ["Bachelor of Technology, Curriculum: track named, no courses added"]


@pytest.mark.parametrize("fields", [
    {"credit_rules": "ugc"}, {"credit_rules": "ugc", "track_mode": "ugc_tracks"}, {"credit_rules": "flow", "track_mode": "flow_plain"},
    {"credit_rules": "flow", "dept_name": "Department of Law"}, {"credit_rules": "flow", "school": "School of Design"}])
def test_a_programme_with_no_tracks_is_never_asked_for_one(app, fields):
    _make(app, "XX", "Department of Commerce", **fields)
    _put(app, "XX", "BT", prog_curriculum={"details": {}}, prog_syllabus_b2025={"courses": []})
    assert _gaps(app, "XX")["tracks"] == []


def test_a_pg_programme_is_asked_for_the_skill_mapping_only(app):
    _make(app, "ECE", "Department of ECE", **FET)
    _put(app, "ECE", "MT", prog_curriculum={"details": {}}, prog_syllabus={"courses": [_course()]})
    left = _gaps(app, "ECE")
    assert left["tracks"] == [] and len(left["skills"]) == 1


def test_earlier_batches_are_looked_at_and_one_before_semester_5_has_no_track(app):
    _make(app, "ECE", "Department of ECE", **FET)
    empty = {"courses": [_course()]}
    _put(app, "ECE", "BT", prog_syllabus_b2026=empty, prog_syllabus_b2025=empty, prog_syllabus_b2024=empty)
    left = _gaps(app, "ECE")
    assert len(left["skills"]) == 3
    assert len(left["tracks"]) == 2 and not any("2026–2027" in x for x in left["tracks"])       # Sem 3–4: no tracks yet


# ---- the addresses ---------------------------------------------------------

def test_the_list_keeps_addresses_and_never_a_password(app, office):
    page = _upload(office, _xlsx(Untitled=MAIN, **{"BoS Mail": BOS}))
    assert "Department of Magic (bng_magic)" in page and "s3cretpw" not in page
    with app.app_context():
        rec, = _db().mail_list.find({}, {"_id": 0})
    assert "s3cretpw" not in str(rec) and "tester@" not in str(rec)
    assert rec["hod"] == [{"name": "Dr. Asha", "email": "asha@example.edu"}]
    assert [p["email"] for p in rec["spoc"]] == ["one@example.edu", "two@example.edu"]
    assert rec["cc"] == ["dean@example.edu"]                       # as the Office has it in "BoS Mail"
    for a in ("asha", "one", "two", "fill", "dean"):
        assert f'value="ECE|{a}@example.edu"' in page
    assert " checked" not in page.split('id="im-send"')[1].split("<script>")[0]      # nothing is ticked at first


def test_a_file_that_is_not_the_list_is_said(office):
    assert "could not be read" in _upload(office, b"not excel")
    assert "No mailing list found" in _upload(office, _xlsx(A=[["x"], [1]]))


# ---- sending ---------------------------------------------------------------

def test_only_the_ticked_addresses_get_it(app, office):
    _upload(office, _xlsx(Untitled=MAIN, **{"BoS Mail": BOS}))
    with app.app_context():
        before = copy.deepcopy(_db().submissions.find_one({"dept_code": "ECE"}))
    office.post(URL + "/send", data={"to": ["ECE|one@example.edu", "ECE|dean@example.edu", "ECE|stranger@example.edu", "NONE|a@b.cd"],
                                     "extra_ECE": "more@example.edu"})
    (to, cc, subject, body), = office.out
    assert to == ["one@example.edu", "more@example.edu"] and cc == ["dean@example.edu"]
    assert subject == "BoS Portal: Skill mapping and track to be completed | Department of ECE"
    assert "1 of 2 courses left" in body and "no track added" in body and "https://portal.example.com" in body
    with app.app_context():
        assert _db().submissions.find_one({"dept_code": "ECE"}) == before          # nothing of theirs changes
    assert ">Sent<" in office.get(URL).get_data(as_text=True)


def test_the_mail_speaks_only_of_what_is_left():
    from app.incomplete import compose
    s, b = compose("D", {"skills": ["x"], "tracks": []})
    assert s.startswith("BoS Portal: Skill mapping to be completed") and "rack" not in b
    s, b = compose("D", {"skills": [], "tracks": ["x"]})
    assert s.startswith("BoS Portal: Track to be completed") and "kill" not in b


def test_nothing_goes_out_with_a_wrong_address_or_none(office):
    page = office.post(URL + "/send", data={"extra_ECE": "good@example.edu, wrong@"}, follow_redirects=True).get_data(as_text=True)
    assert "Please correct: wrong@" in page
    assert "Tick at least one address" in office.post(URL + "/send", data={}, follow_redirects=True).get_data(as_text=True)
    assert office.out == []


def test_a_department_is_not_mailed_twice_at_once(app, office):
    from app.db import now
    with app.app_context():
        _db().mail_list.insert_one({"dept_code": "ECE", "sending": now()})
    office.post(URL + "/send", data={"to": ["ECE|fill@example.edu"]})
    assert office.out == []


def test_a_refused_mailbox_is_said_and_tried_once(app, office, monkeypatch):
    from app import incomplete, notify
    tried = []

    def refuse(to, *a, **k):
        tried.append(to)
        raise smtplib.SMTPAuthenticationError(535, b"Authentication failed")
    monkeypatch.setattr(notify, "deliver_mail", refuse)
    m = {"to": ["a@example.edu"], "cc": [], "subject": "s", "body": "b"}
    with app.app_context():
        assert incomplete.send([{**m, "dept_code": c} for c in ("ECE", "PHY")], "office") == 2
    assert len(tried) == 1
    page = office.get(URL).get_data(as_text=True)
    assert "Not sent" in page and "Authentication failed" in page


def test_the_test_mail_goes_to_one_address(office):
    office.post(URL + "/test", data={"email": "me@example.edu"})
    (to, cc, subject, _), = office.out
    assert to == ["me@example.edu"] and not cc and "(test)" in subject


def test_cc_goes_in_the_mail(monkeypatch):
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


# ---- who may see and send --------------------------------------------------

def test_the_test_login_is_not_listed_and_the_excel_has_the_list(app, office):
    _make(app, "TST", "Test login department", test=True, **FET)
    _put(app, "TST", "BT", prog_curriculum={"details": {}})
    assert "Test login department" not in office.get(URL).get_data(as_text=True)
    ws = load_workbook(io.BytesIO(office.get(URL + "/export.xlsx").data)).active
    rows = list(ws.iter_rows(values_only=True))
    assert len(rows) == 2 and rows[1][0] == "Department of ECE" and "fill@example.edu" in rows[1]


def test_view_only_cannot_send_and_sees_its_own_departments(app, office):
    from app.db import hash_password
    _make(app, "PHY", "Department of Physics", **FET)
    _put(app, "PHY", "BT", prog_curriculum={"details": {}})
    with app.app_context():
        _db().users.insert_one({"username": "viewer", "role": "admin", "team": True, "active": True, "password": hash_password("Viewer-pass-1!"),
                                "access": {"sections": {"comments": "view", "home": "view"}}, "scope": {"all": False, "codes": ["PHY"]}})
    office.get("/logout")
    login(office, "viewer", "Viewer-pass-1!")
    r = office.get(URL)
    assert r.status_code == 200
    page = r.get_data(as_text=True)
    assert "Department of ECE" not in page and 'name="to"' not in page
    assert office.post(URL + "/send", data={"to": ["ECE|fill@example.edu"]}).status_code == 403
    assert office.out == []
