import re
"""End-to-end: login, the sequential lock, submitting Pre-BoS, exports."""

import json
from pathlib import Path


def approve_both(client, hod="Dr. Head Of Department", dean="Dr. Dean Of School"):
    """The HoD, then the Dean, approves the record (before the final submit)."""
    assert client.post("/department/api/approve", json={"role": "hod", "name": hod}).get_json()["ok"]
    assert client.post("/department/api/approve", json={"role": "dean", "name": dean}).get_json()["ok"]


def login(client, username, password):
    return client.post("/login", data={"username": username, "password": password},
                       follow_redirects=False)


def make_department(app, code="COM", name="Department of Commerce",
                    school="School of Commerce"):
    from app.db import generate_password, get_db, hash_password, now
    with app.app_context():
        db = get_db()
        db.departments.insert_one({
            "dept_code": code, "dept_name": name, "school": school,
            "campus": "Jain Global Campus", "hod_name": "Test Head",
            "hod_email": "head@example.edu", "hod_phone": "9999999999",
            "hod_designation": "Head of the Department",
            "active": True, "created_at": now(), "updated_at": now(),
        })
        pw = "DeptPassword1!"
        db.users.insert_one({
            "username": code.lower(), "password": hash_password(pw), "role": "department",
            "name": name, "dept_code": code, "active": True, "must_change": False,
            "created_at": now(),
        })
        return code.lower(), pw


# Department Information → Programmes offered: one kept from the workbook,
# one dropped, one the department added.
PROGRAMMES_OK = [
    {"programme_code": "BCMREG", "programme_name": "Bachelor of Commerce", "degree": "UG",
     "source": "catalogue", "decision": "keep"},
    {"programme_code": "BCHCOF", "programme_name": "B.Com in Corporate Finance",
     "degree": "UG", "source": "catalogue", "decision": "remove",
     "removal_reason": "Programme discontinued"},
    {"programme_code": "MCMNEW", "programme_name": "Master of Commerce", "degree": "PG",
     "source": "new", "decision": "keep"},
]


# --------------------------------------------------------------------------

def test_landing_page_does_not_name_the_campuses(client):
    """The home page speaks for the university, not for one campus or two."""
    r = client.get("/")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "Kochi" not in body
    assert "Bengaluru" not in body
    assert "Bangalore" not in body
    # but it still explains what the portal is for
    assert "Board of Studies" in body
    # the credit-rules showcase was taken off the home page
    assert "The checking" not in body and "UGC Table 2" not in body


def test_seed_list_is_usable_as_a_department_master(app):
    """A submission hangs off the code, so no two records may share one."""
    from seed import SEED_DEPARTMENTS
    codes = [c for *_, c in SEED_DEPARTMENTS]

    assert len(codes) == len(set(codes)), "duplicate department code"
    assert all(codes), "every department needs a code"
    for faculty, school, name, place, campus, code in SEED_DEPARTMENTS:
        assert faculty and school and name and place and campus, code
        # the same department at a second campus is a second record, and the
        # pair is what has to be unique, not the name
        assert campus.strip() == campus

    # a department can sit under two schools at one campus (Management Studies
    # does), so the triple is what has to be unique, not the pair
    triples = [(n, s, c) for _, s, n, _, c, _ in SEED_DEPARTMENTS]
    assert len(triples) == len(set(triples)), "the same record twice"


def test_seed_matches_the_workbook(app):
    """The counts the workbook actually contains, so a bad edit is caught."""
    from seed import SEED_DEPARTMENTS
    # 54 in the workbook; three listed twice are one department each (CB, CSE, HSS),
    # and Bengaluru Management Studies is one UG and one PG department
    assert len(SEED_DEPARTMENTS) == 49        # with Interior Design (JP Nagar)
    assert len({d for _, _, d, _, _, _ in SEED_DEPARTMENTS}) == 34        # SSER, MS (UG), MS (PG)
    assert len({s for _, s, _, _, _, _ in SEED_DEPARTMENTS}) == 12        # SAAM's programmes are under MS
    assert len({f for f, _, _, _, _, _ in SEED_DEPARTMENTS}) == 6
    assert {p for _, _, _, p, _, _ in SEED_DEPARTMENTS} == {"Bangalore", "Kochi"}
    # nothing about a person belongs in the department master
    flat = " ".join(" ".join(r) for r in SEED_DEPARTMENTS).lower()
    for word in ("dr.", "director", "hod", "dean", "@"):
        assert word not in flat, f"{word!r} leaked into the department list"


def test_admin_can_sign_in_and_reach_the_dashboard(app, client):
    r = login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    assert r.status_code == 302
    assert client.get("/admin/").status_code == 200


def test_bad_password_is_rejected(app, client):
    """The form is on the home page, so the refusal goes back to it."""
    r = client.post("/login", data={"username": app.config["ADMIN_USERNAME"],
                                    "password": "wrong"})
    assert r.status_code == 302 and r.headers["Location"].endswith("#signin")
    assert "do not match" in client.get("/").get_data(as_text=True)


def test_there_is_no_separate_login_page(app, client):
    """A GET lands on the form rather than on a second copy of it."""
    r = client.get("/login")
    assert r.status_code == 302
    assert r.headers["Location"].endswith("#signin")

    # and being sent here by a guard keeps where you were going
    r = client.get("/department/", follow_redirects=False)
    assert "/login?next=/department/" in r.headers["Location"]
    r = client.get(r.headers["Location"], follow_redirects=False)
    assert "next=/department/" in r.headers["Location"]
    assert 'name="next" value="/department/"' in client.get(
        r.headers["Location"]).get_data(as_text=True)


def test_signing_in_lands_where_you_were_going(app, client):
    u, p = make_department(app)
    r = client.post("/login", data={"username": u, "password": p,
                                    "next": "/department/stage/dept_info"})
    assert r.headers["Location"].endswith("/department/stage/dept_info")


def test_department_cannot_reach_the_admin_console(app, client):
    u, p = make_department(app)
    login(client, u, p)
    assert client.get("/admin/").status_code == 403


def test_credentials_are_generated_and_shown_once(app, client):
    make_department(app, "BBA", "Department of Business Administration")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])

    r = client.post("/admin/departments/BBA/credentials",
                    headers={"Accept": "application/json"})
    payload = r.get_json()
    assert payload["ok"] and payload["username"] and re.fullmatch(r"[a-z0-9]{10}", payload["password"])

    # visible on the slip before first sign-in
    slip = client.get("/admin/departments/BBA/slip")
    assert payload["password"] in slip.get_data(as_text=True)

    # and the generated password actually works
    client.get("/logout")
    r = login(client, payload["username"], payload["password"])
    assert r.status_code == 302

    # signed in, it is still shown to the Office (and exported) …
    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    listing = client.get("/admin/departments").get_data(as_text=True)
    assert payload["password"] in listing and "Export logins (Excel)" in listing
    import io
    from openpyxl import load_workbook
    rows = list(load_workbook(io.BytesIO(client.get("/admin/credentials/sheet.xlsx").data))
                ["All Departments"].iter_rows(min_row=2, values_only=True))
    assert [r[4:] for r in rows if r[4] == payload["username"]] == [(payload["username"], payload["password"])]

    # … until the department sets its own password
    client.get("/logout")
    login(client, payload["username"], payload["password"])
    client.post("/change-password", data={"current": payload["password"], "new": "OurOwnPassword9",
                                          "confirm": "OurOwnPassword9"})
    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    listing = client.get("/admin/departments").get_data(as_text=True)
    assert payload["password"] not in listing and "Own password" in listing
    rows = list(load_workbook(io.BytesIO(client.get("/admin/credentials/sheet.xlsx").data))
                ["All Departments"].iter_rows(min_row=2, values_only=True))
    assert [r[5] for r in rows if r[4] == payload["username"]] == ["Changed by the department"]


def test_login_is_city_school_and_department(app, client):
    """No person's details are involved: the city, the school and the
    department decide the login; the password is ten letters and digits."""
    import re

    make_department(app, "BBA-JYN", "Department of Business Administration")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    r = client.post("/admin/departments/BBA-JYN/credentials",
                    headers={"Accept": "application/json"})
    username = r.get_json()["username"]
    assert username == "BNG_sc_ba", username
    assert re.fullmatch(r"[a-z0-9]{10}", r.get_json()["password"])


def test_two_campuses_of_one_department_get_different_logins(app, client):
    from app.db import get_db
    school = "School of Computer Science and Engineering"
    make_department(app, "CSE-JGC", "Department of Computer Science and Engineering", school)
    make_department(app, "CSE-KCH", "Department of Computer Science and Engineering", school)
    with app.app_context():
        get_db().departments.update_one({"dept_code": "CSE-KCH"}, {"$set": {"campus": "Kochi Campus"}})
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    client.post("/admin/credentials/bulk")
    with app.app_context():
        names = [d["username"] for d in get_db().departments.find(
            {"dept_code": {"$in": ["CSE-JGC", "CSE-KCH"]}})]
    assert len(names) == 2 and names[0] != names[1], names
    assert sorted(names) == ["BNG_fet_cse", "KOC_scse_cse"], names


def test_bulk_and_single_issue_the_same_shape_of_login(app, client):
    make_department(app, "ECO", "Department of Economics")
    make_department(app, "PSY", "Department of Psychology")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])

    single = client.post("/admin/departments/ECO/credentials",
                         headers={"Accept": "application/json"}).get_json()
    client.post("/admin/credentials/bulk")

    from app.db import get_db
    with app.app_context():
        psy = get_db().departments.find_one({"dept_code": "PSY"})
        eco = get_db().departments.find_one({"dept_code": "ECO"})

    import re

    assert eco["username"] == single["username"]
    for d in (eco, psy):
        assert re.fullmatch(r"(BNG|KOC)_[a-z0-9]+_[a-z0-9]+", d["username"]), d["username"]
    # both routes leave the password in the clear for the slip, and a user row
    assert re.fullmatch(r"[a-z0-9]{10}", psy["initial_password"])
    with app.app_context():
        assert get_db().users.find_one({"username": psy["username"],
                                        "role": "department"})

    # the bulk-issued password works
    client.get("/logout")
    assert login(client, psy["username"], psy["initial_password"]).status_code == 302


def test_a_department_record_holds_no_personal_details(app, client):
    make_department(app, "LAW", "Department of Law")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    page = client.get("/admin/departments").get_data(as_text=True)
    assert "HoD" not in page
    form = client.get("/admin/departments/LAW/edit").get_data(as_text=True)
    for field in ("hod_name", "hod_email", "hod_phone", "hod_designation"):
        assert field not in form


def test_every_stage_opens_from_the_start(app, client):
    """No locks: any stage can be opened and filled in any order."""
    from app.schema import STAGE_KEYS
    u, p = make_department(app)
    login(client, u, p)
    for key in STAGE_KEYS:
        r = client.get("/department/stage/" + key, follow_redirects=True)
        assert r.status_code == 200
        assert "opens once you have submitted" not in r.get_data(as_text=True), key


def test_a_stage_submits_only_once_everything_is_filled(app):
    """Opening is free; submitting still needs every required item."""
    from app.workflow import submit_stage
    make_department(app)
    with app.app_context():
        _, summary, status = submit_stage("COM", app.config["ACADEMIC_YEAR"], "pre_bos", {})
    assert summary["errors"] > 0 and status == "draft"


def test_submitting_department_information_unlocks_pre_bos(app, client):
    u, p = make_department(app)
    login(client, u, p)

    payload = {
        "identity": {"dept_name": "Department of Commerce", "school": "School of Commerce",
                     "dept_code": "COM", "campus": "Jain Global Campus"},
        "hod": {"hod_name": "Test Head", "hod_designation": "Professor",
                "hod_email": "head@example.edu", "hod_phone": "9999999999"},
        "contact": {"office_email": "office@example.edu", "faculty_count": 24},
        "strength": {"faculty_count": 24, "ug_first_semester": 100, "ug_higher_semesters": 80, "pg_first_semester": 20, "pg_higher_semesters": 18},
        "programmes_offered": PROGRAMMES_OK,
    }
    r = client.post("/department/api/dept_info/submit", json=payload)
    body = r.get_json()
    assert body["ok"] is True, body["issues"]
    assert body["next"]["key"] == "pre_bos"

    assert client.get("/department/stage/pre_bos").status_code == 200


def test_an_invalid_submission_is_refused_with_reasons(app, client):
    u, p = make_department(app)
    login(client, u, p)
    r = client.post("/department/api/dept_info/submit",
                    json={"identity": {"dept_name": ""}, "programmes_offered": []})
    body = r.get_json()
    assert body["ok"] is False
    msgs = [i["message"] for i in body["issues"]]
    assert any("at least one programme" in m for m in msgs)
    # the identity is the Office's record: a blank sent from the page is not
    # an error, it is simply replaced by the record
    assert not any(i.get("section") == "identity" for i in body["issues"])


DEPT_INFO_OK = {
    "identity": {"dept_name": "Department of Commerce", "school": "School of Commerce",
                 "dept_code": "COM", "campus": "Jain Global Campus"},
    "contact": {"office_email": "office@example.edu", "faculty_count": 24},
    "strength": {"faculty_count": 24, "ug_first_semester": 100, "ug_higher_semesters": 80, "pg_first_semester": 20, "pg_higher_semesters": 18},
    "programmes_offered": PROGRAMMES_OK,
}


def _file(name):
    return {"name": name, "stored": "x-" + name, "size": 1024}


PRE_BOS_FILES_OK = {
    "pre_bos_files": {"diac_signed": _file("diac.pdf"), "dpac_signed": _file("dpac.pdf"),
                      "pre_bos_minutes": _file("minutes.pdf")},
}

BOS_DOCS_OK = {
    "meeting": {"bos_date": "2026-03-12"},
    "bos_files": {
        "bos_composition": _file("bos.pdf"), "vision_mission": _file("vm.pdf"),
        "minutes": _file("minutes.pdf"), "geotagged_photos": [_file("a.jpg"), _file("b.jpg")],
        "external_profiles": [_file("p1.pdf")], "attendance": _file("att.pdf"),
        "feedback_curriculum": [_file("fb.pdf")],
    },
}


def test_pre_bos_requires_diac_and_dpac(app, client):
    u, p = make_department(app)
    login(client, u, p)
    assert client.post("/department/api/dept_info/submit",
                       json=DEPT_INFO_OK).get_json()["ok"]

    r = client.post("/department/api/pre_bos/validate", json={})
    msgs = [i["message"] for i in r.get_json()["issues"]]
    assert any("Department Industry-Academia Cell" in m for m in msgs)
    assert any("Programme Assessment Committee (DPAC)" in m for m in msgs)
    assert any("Minutes of the Meeting (Pre-BoS)" in m for m in msgs)

    partial = {"pre_bos_files": {"diac_signed": _file("diac.pdf")}}
    assert not client.post("/department/api/pre_bos/submit", json=partial).get_json()["ok"]

    body = client.post("/department/api/pre_bos/submit", json=PRE_BOS_FILES_OK).get_json()
    assert body["ok"] and body["next"]["key"] == "bos_documents"


def test_the_four_stages_in_order(app):
    from app.schema import STAGE_BY_KEY, STAGE_KEYS
    assert STAGE_KEYS == ["dept_info", "pre_bos", "bos_documents", "curriculum"]
    files = [f["name"] for s in STAGE_BY_KEY["pre_bos"]["sections"]
             for f in s["fields"] if f["type"] == "file"]
    assert files == ["diac_signed", "dpac_signed", "pre_bos_minutes"]
    # Course Revision is answered in the Syllabus, a course at a time: no step of its own
    assert STAGE_BY_KEY["curriculum"]["parts"] == ["prog_curriculum", "prog_syllabus"]


def _through_bos_documents(app, client):
    u, p = make_department(app)
    login(client, u, p)
    assert client.post("/department/api/dept_info/submit", json=DEPT_INFO_OK).get_json()["ok"]
    assert client.post("/department/api/pre_bos/submit", json=PRE_BOS_FILES_OK).get_json()["ok"]
    body = client.post("/department/api/bos_documents/submit", json=BOS_DOCS_OK).get_json()
    assert body["ok"], body["issues"]
    assert body["next"]["key"] == "curriculum"
    return u, p


def test_bos_documents_needs_every_upload_but_the_new_programme_feedback(app, client):
    u, p = make_department(app)
    login(client, u, p)
    client.post("/department/api/dept_info/submit", json=DEPT_INFO_OK)
    client.post("/department/api/pre_bos/submit", json=PRE_BOS_FILES_OK)
    msgs = [i["message"] for i in
            client.post("/department/api/bos_documents/validate", json={}).get_json()["issues"]]
    for label in ("Composition of BoS Members", "Minutes of Meeting",
                  "Geotagged photos", "Profiles of External Experts", "Scanned Attendance Sheet",
                  "Stakeholder Feedback (For Curriculum Design and Development)"):
        assert any(label in m for m in msgs), label
    assert not any("New Programme" in m for m in msgs)


def test_curriculum_lists_the_programmes_kept_under_ug_and_pg(app, client):
    _through_bos_documents(app, client)
    page = client.get("/department/stage/curriculum").get_data(as_text=True)
    # two tabs, UG open first; a line per programme that opens it
    assert "UG programmes" in page and "PG programmes" in page
    assert "Bachelor of Commerce" in page and "Master of Commerce" not in page
    assert "/department/stage/prog_curriculum/BCMREG" in page
    pg = client.get("/department/stage/curriculum?level=PG").get_data(as_text=True)
    assert "Master of Commerce" in pg and "Bachelor of Commerce" not in pg
    # the programme removed in Department Information is not offered
    assert "BCHCOF" not in page and "BCHCOF" not in pg


def _stage_data(body):
    return json.loads(body.split('id="stage-data" type="application/json">')[1]
                      .split("</script>")[0])


def test_a_pg_programme_chooses_from_the_pg_course_matrix_s_six_categories(app, client):
    """PG: the Course category list is the PG Course Matrix's six (no Generic Elective) and only
    these; a course saved earlier as Major reads as Generic Core; the summary
    table has the template's columns. UG keeps its own list."""
    _through_bos_documents(app, client)
    client.post("/department/api/prog_curriculum/MCMNEW/save", json={
        "details": {"degree_level": "PG - 2 Year", "batch": "2026-28"},
        "semester_structure": [{"semester": 1, "nep_category": "Major (Core)", "course_code": "26MCM1C01",
                                "course_title": "Corporate Finance", "l": 4, "t": 0, "p": 0, "e": 0,
                                "credits": 4, "cia": 60, "ese": 40, "total_marks": 100}]})
    body = client.get("/department/stage/prog_curriculum/MCMNEW").get_data(as_text=True)
    stage = json.loads(body.split('id="stage-def" type="application/json">')[1].split("</script>")[0])
    struct = next(s for s in stage["sections"] if s["key"] == "semester_structure")
    cat = next(c for c in struct["columns"] if c["name"] == "nep_category")
    assert stage["level"] == "PG" and cat["options"] == [
        "Generic Core", "Specialisation Core", "Specialisation Elective", "Open Elective",
        "Research / Thesis / Project / Patent", "Mandatory Non-Credit"]
    assert _stage_data(body)["semester_structure"][0]["nep_category"] == "Generic Core"
    # the page's summary: the template's columns, Mandatory Non-Credit before TOTAL CREDITS
    js = (Path(app.root_path) / "static" / "js" / "stage.js").read_text()
    assert '["Research / Thesis / Project / Patent", "RESEARCH / THESIS / PROJECT / PATENT"]' in js
    assert '"Mandatory Non-Credit", "TOTAL CREDITS"' in js
    # a UG programme still chooses from the UG list
    ug = client.get("/department/stage/prog_curriculum/BCMREG").get_data(as_text=True)
    ust = json.loads(ug.split('id="stage-def" type="application/json">')[1].split("</script>")[0])
    ucat = next(c for c in next(s for s in ust["sections"] if s["key"] == "semester_structure")["columns"]
                if c["name"] == "nep_category")
    assert ucat["options"][0] == "Major (Core)" and "Generic Core" not in ucat["options"]


def test_a_pg_specialisation_elective_is_a_bucket_as_a_dse_row_is(app, client):
    """PG: a Specialisation Elective row is a slot (Specialisation Elective 1 …)
    whose courses, one for each stream, are entered in its pop-up and listed in
    "Specialisation Electives — Annexure I": the page, its checks and the Word
    file. An empty slot is pointed out; a row with a course of its own is not."""
    import io
    from docx import Document
    from app.db import get_db
    from app.docgen import curriculum_docx
    _through_bos_documents(app, client)
    row = {"l": 4, "t": 0, "p": 0, "e": 0, "credits": 4, "cia": 60, "ese": 40, "total_marks": 100}
    data = {
        "details": {"degree_level": "PG - 2 Year", "batch": "2026-28", "minor_streams": ["Finance", "Marketing"]},
        "semester_structure": [
            {"semester": 1, "nep_category": "Generic Core", "course_code": "26MCM1C01",
             "course_title": "Corporate Finance", **row},
            {"semester": 3, "nep_category": "Specialisation Elective", "slot_id": "s1", "course_code": "",
             "course_title": "Specialisation Elective 1", **row},
            {"semester": 3, "nep_category": "Specialisation Elective", "slot_id": "s2", "course_code": "",
             "course_title": "Specialisation Elective 2", **row},
            {"semester": 4, "nep_category": "Specialisation Elective", "slot_id": "s3", "course_code": "26MCM4E01",
             "course_title": "Strategic Management", **row}],
        "minors": [
            {"minor_title": "Finance", "semester": 3, "course_code": "26MCM3F01", "course_title": "Investment Analysis",
             "credits": 4, "slot_id": "s1", "slot": "Specialisation Elective 1"},
            {"minor_title": "Marketing", "semester": 3, "course_code": "26MCM3M01", "course_title": "Brand Management",
             "credits": 4, "slot_id": "s1", "slot": "Specialisation Elective 1"},
            # filled before a PG programme had this annexure: not one of its slots' courses
            {"minor_title": "Discipline electives (Honours basket)", "semester": 2, "course_code": "OLD1",
             "course_title": "Old Elective", "credits": 4}]}
    client.post("/department/api/prog_curriculum/MCMNEW/save", json=data)
    body = client.get("/department/stage/prog_curriculum/MCMNEW").get_data(as_text=True)
    stage = json.loads(body.split('id="stage-def" type="application/json">')[1].split("</script>")[0])
    assert stage["slots"]["category"] == "Specialisation Elective" and stage["slots"]["label"] == "Specialisation Elective"
    annex = next(s for s in stage["sections"] if s["key"] == "minors")
    assert annex["title"] == "Specialisation Electives — Annexure I" and "slot_courses" in annex["rules"]
    details = next(s for s in stage["sections"] if s["key"] == "details")
    names = {f["name"]: f["label"] for f in details["fields"]}
    assert names["specialisation"] == "Specialisation"
    # the streams are not asked under Programme details: they are typed in each pop-up
    assert next(f for f in details["fields"] if f["name"] == "minor_streams").get("hidden") is True
    assert [m["course_code"] for m in _stage_data(body)["minors"]] == ["26MCM3F01", "26MCM3M01"]
    # the checks: the empty slot is pointed out; the one with a course of its own is not
    issues = client.post("/department/api/prog_curriculum/MCMNEW/validate", json=data).get_json()["issues"]
    msgs = [i["message"] for i in issues]
    assert any(m.startswith("Specialisation Elective 2 (semester 3) has no courses yet") for m in msgs), msgs
    assert not any("Specialisation Elective 1 " in m or "Specialisation Elective 3" in m for m in msgs), msgs
    # the Word file: the annexure after the SUMMARY, a column for each stream
    with app.app_context():
        out = curriculum_docx(get_db(), "COM", app.config["ACADEMIC_YEAR"], "MCMNEW")
    doc = Document(io.BytesIO(out.getvalue()))
    annex = next(t for t in doc.tables if "Annexure" in t.rows[0].cells[0].text)
    assert annex.rows[0].cells[0].text == "Annexure – I – Specialisation Electives"
    cells = [c.text for r in annex.rows for c in r.cells]
    assert "FINANCE" in cells and "MARKETING" in cells and "Investment Analysis" in cells
    assert "Brand Management" in cells and "Old Elective" not in cells
    # the PG profile has no Fee item
    assert not any(c.text.strip() == "Fee" for t in doc.tables for r in t.rows for c in r.cells)


def test_a_pg_earlier_batch_document_has_the_pg_course_matrix_summary(app, client):
    import io
    from docx import Document
    from app.db import get_db
    from app.docgen import batch_curriculum_docx
    _through_bos_documents(app, client)
    client.post("/department/api/prog_curriculum/MCMNEW/save", json={"details": {"degree_level": "PG - 2 Year"}})
    client.post("/department/api/prog_syllabus_b2026/MCMNEW/save", json={"batch_courses": [
        {"semester": 3, "nep_category": "Major (Core)", "course_code": "25MCM3C01", "course_title": "Corporate Finance",
         "l": 4, "t": 0, "p": 0, "e": 0, "credits": 4, "cia": 60, "ese": 40, "total_marks": 100}]})
    with app.app_context():
        out = batch_curriculum_docx(get_db(), "COM", app.config["ACADEMIC_YEAR"], "MCMNEW", "prog_syllabus_b2026")
    doc = Document(io.BytesIO(out.getvalue()))
    heads = [c.text for c in doc.tables[0].rows[0].cells]
    assert heads[1] == "Generic Core" and heads[-1] == "TOTAL CREDITS"
    assert doc.tables[0].rows[1].cells[1].text == "4"        # the course saved as Major counts as Generic Core


def test_programme_parts_are_prefilled(app, client):
    _through_bos_documents(app, client)
    data = _stage_data(client.get("/department/stage/prog_curriculum/MCMNEW")
                       .get_data(as_text=True))
    assert data["details"]["programme_name"] == "Master of Commerce"
    assert data["details"]["degree_level"] == "PG - 2 Year"
    # standard wording is a placeholder now, not a value the box opens with
    assert not (data.get("profile") or {}).get("medium")

    client.post("/department/api/prog_curriculum/BCMREG/save", json={
        "details": {"degree_level": "UG - 3 Year", "batch": "2026-29"},
        "semester_structure": [{"semester": 1, "nep_category": "Major (Core)",
                                "course_code": "26BCC1C01",
                                "course_title": "Basics of Financial Accounting",
                                "l": 4, "t": 0, "p": 0, "e": 0, "credits": 4,
                                "cia": 50, "ese": 50, "total_marks": 100}]})

    syl = client.get("/department/stage/prog_syllabus/BCMREG").get_data(as_text=True)
    fill = json.loads(syl.split("fill: ")[1].split(",\n")[0])
    assert fill == [{"course_code": "26BCC1C01", "course_title": "Basics of Financial Accounting",
                     "semester": 1, "credits": 4, "year_latest": "2026", "ltpe": "4-0-0-0",
                     "hours_per_week": 4, "teaching_hours": 60, "ca_ese": "50:50"}]
    # the syllabus is the template sheet only: no Programme / Batch header
    assert "header" not in _stage_data(syl)

    # Course Revision has no page of its own now: its old address opens the Syllabus
    revp = client.get("/department/stage/prog_revision/BCMREG")
    assert revp.status_code == 302 and revp.headers["Location"].endswith("/department/stage/prog_syllabus/BCMREG")


def test_submitting_every_part_completes_and_seals(app, client, monkeypatch):
    from app import workflow
    _through_bos_documents(app, client)

    # every part validates clean — the parts' own checks are covered elsewhere
    monkeypatch.setattr(workflow, "validate_stage",
                        lambda *a, **k: ([], {"errors": 0, "warnings": 0}))
    # the current batch's two steps, then the earlier batches — required too
    order = [(code, part) for code in ("BCMREG", "MCMNEW")
             for part in ("prog_curriculum", "prog_syllabus",
                          "prog_syllabus_b2026", "prog_syllabus_b2025")
             if (code, part) != ("MCMNEW", "prog_syllabus_b2025")]      # a PG programme has no semesters 5 and 6
    for n, (code, part) in enumerate(order):
        body = client.post(f"/department/api/{part}/{code}/submit", json={}).get_json()
        assert body["ok"]
        # on to the programme's next step, then the next programme; after the
        # last, back to Curriculum
        if n + 1 < len(order):
            nc, np_ = order[n + 1]
            assert body["redirect"].endswith(f"/department/stage/{np_}/{nc}"), body["redirect"]
        else:
            assert body["redirect"].endswith("/department/stage/curriculum")

    # a submitted part is read only
    assert client.post("/department/api/prog_syllabus/MCMNEW/save", json={}).status_code == 409

    from app.db import get_db
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": "COM"})
        # every stage in, but final only once the HoD and the Dean approve
        assert sub["status"] != "sealed"
        assert workflow.compute_status(sub, "curriculum") == "submitted"
    approve_both(client)
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": "COM"})
        assert sub["status"] == "sealed"


def test_returning_the_curriculum_sends_every_part_back(app, client, monkeypatch):
    from app import workflow
    u, p = _through_bos_documents(app, client)
    monkeypatch.setattr(workflow, "validate_stage",
                        lambda *a, **k: ([], {"errors": 0, "warnings": 0}))
    client.post("/department/api/prog_syllabus/BCMREG/submit", json={})
    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    client.post("/admin/submissions/COM/curriculum/return", data={"note": "Fix the books."})
    client.get("/logout")
    login(client, u, p)
    page = client.get("/department/stage/curriculum").get_data(as_text=True)
    assert "Returned: Fix the books." in page


def test_submitting_a_stage_carries_you_into_the_next_one(app, client):
    """The point of the automation: no going back to the list to find it."""
    u, p = make_department(app)
    login(client, u, p)
    r = client.post("/department/api/dept_info/submit", json=DEPT_INFO_OK).get_json()
    assert r["ok"]
    assert r["next"]["key"] == "pre_bos"
    assert r["redirect"].endswith("/department/stage/pre_bos")

    # and the next one carries on from there
    r = client.post("/department/api/pre_bos/submit", json=PRE_BOS_FILES_OK).get_json()
    assert r["ok"]
    assert r["redirect"].endswith(f"/department/stage/{r['next']['key']}")


def test_the_dashboard_names_the_next_step(app, client):
    u, p = make_department(app)
    login(client, u, p)
    body = client.get("/department/").get_data(as_text=True)
    assert "Next step" in body and 'class="resume-card"' in body
    assert "Department Information" in body

    client.post("/department/api/dept_info/submit", json=DEPT_INFO_OK)
    body = client.get("/department/").get_data(as_text=True)
    assert "Pre-BoS" in body


def test_the_dashboard_continues_where_you_left_off(app, client):
    """The big Continue goes back to the last stage opened — not the first."""
    u, p = make_department(app)
    login(client, u, p)
    client.get("/department/stage/bos_documents")
    body = client.get("/department/").get_data(as_text=True)
    card = body.split('class="resume-card"')[1].split("</a>")[0]
    assert "/department/stage/bos_documents" in card and "where you left off" in card
    # Versions and Password live in the menu only
    head = body.split('class="page-head')[1].split("</div>\n</div>")[0]
    assert ">Versions</a>" not in head and ">Password</a>" not in head


def test_next_action_prefers_a_returned_stage(app):
    """A stage sent back for correction outranks anything merely open."""
    from app.workflow import next_action, get_or_create_submission
    from app.db import get_db
    make_department(app)
    with app.app_context():
        sub = get_or_create_submission("COM", app.config["ACADEMIC_YEAR"])
        get_db().submissions.update_one({"_id": sub["_id"]}, {"$set": {
            "stages.dept_info.status": "submitted",
            "stages.pre_bos.status": "draft",
            "stages.bos_documents.status": "returned",
        }})
        sub = get_or_create_submission("COM", app.config["ACADEMIC_YEAR"])
        nxt = next_action(sub)
        assert nxt["key"] == "bos_documents"
        assert nxt["status"] == "returned"


def test_next_action_is_none_once_everything_is_submitted(app):
    from app.workflow import next_action, get_or_create_submission
    from app.db import get_db
    from app.schema import STAGE_KEYS
    make_department(app)
    with app.app_context():
        sub = get_or_create_submission("COM", app.config["ACADEMIC_YEAR"])
        # the Curriculum is done when every part of every programme is
        update = {f"stages.{k}.status": "submitted" for k in STAGE_KEYS[:-1]}
        update["stages.dept_info.data"] = {"programmes_offered": PROGRAMMES_OK}
        for code in ("BCMREG", "MCMNEW"):
            for part in ("prog_curriculum", "prog_syllabus", "prog_revision"):
                update[f"programmes.{code}.{part}.status"] = "submitted"
        get_db().submissions.update_one({"_id": sub["_id"]}, {"$set": update})
        sub = get_or_create_submission("COM", app.config["ACADEMIC_YEAR"])
        assert next_action(sub) is None


def test_autosave_keeps_a_draft(app, client):
    u, p = make_department(app)
    login(client, u, p)
    client.post("/department/api/dept_info/save", json={"programmes_offered": [
        {"programme_code": "", "programme_name": "Half filled programme", "degree": "UG",
         "source": "new", "decision": "keep"}]})
    r = client.get("/department/stage/dept_info")
    assert "Half filled programme" in r.get_data(as_text=True)


def test_the_department_identity_is_frozen(app, client):
    from app.db import get_db
    u, p = make_department(app)
    login(client, u, p)
    client.post("/department/api/dept_info/save",
                json={"identity": {"dept_name": "Renamed by the department", "campus": "Elsewhere"}})
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": "COM"})
    ident = sub["stages"]["dept_info"]["data"]["identity"]
    assert ident["dept_name"] == "Department of Commerce"
    assert ident["campus"] == "Jain Global Campus"
    html = client.get("/department/stage/dept_info").get_data(as_text=True)
    assert "Renamed by the department" not in html


def test_a_department_has_no_report_download(app, client):
    """Reports are view only for a department: a copy comes from the Office."""
    from app.db import get_db
    u, p = make_department(app)
    login(client, u, p)
    with app.app_context():
        get_db().submissions.update_one({"dept_code": "COM"}, {"$set": {"status": "sealed"}}, upsert=True)
    body = client.get("/department/").get_data(as_text=True)
    assert "export.xlsx" not in body and "export.docx" not in body
    assert client.get("/department/export.xlsx").status_code == 404
    assert client.get("/department/export.docx").status_code == 404


def test_admin_can_edit_the_credit_rules(app, client):
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    assert client.get("/admin/rules").status_code == 200

    form = {"total.ug3": "120", "total.ug4": "160",
            "other.marks_per_credit": "25", "other.max_credits_per_course": "8",
            "other.meeting_notice_days": "7", "other.revision_benchmark_threshold": "30"}
    for key, ug3, ug4 in [("major_core", 62, 80), ("minor_stream", 24, 32),
                          ("multidisciplinary", 9, 9), ("aec", 8, 8), ("sec", 9, 9),
                          ("vac", 6, 6), ("internship", 2, 2), ("research", 0, 12)]:
        form[f"{key}.ug3.min"] = str(ug3)
        form[f"{key}.ug4.min"] = str(ug4)
        if key != "research":
            form[f"{key}.ug3.applicable"] = "on"
        form[f"{key}.ug4.applicable"] = "on"

    r = client.post("/admin/rules", data=form, follow_redirects=True)
    assert r.status_code == 200

    from app.db import rules_doc
    with app.app_context():
        doc = rules_doc()
        major = next(x for x in doc["table2"] if x["key"] == "major_core")
        assert major["ug3"]["min"] == 62


def test_admin_can_return_a_stage_for_correction(app, client):
    u, p = make_department(app)
    login(client, u, p)
    client.post("/department/api/dept_info/submit", json={
        "identity": {"dept_name": "D", "school": "S", "dept_code": "COM",
                     "campus": "Jain Global Campus"},
        "hod": {"hod_name": "Test Head", "hod_designation": "Professor",
                "hod_email": "head@example.edu", "hod_phone": "9999999999"},
        "contact": {"office_email": "office@example.edu", "faculty_count": 1},
        "strength": {"faculty_count": 1, "ug_first_semester": 20, "ug_higher_semesters": 18, "pg_first_semester": 10, "pg_higher_semesters": 10},
        "programmes_offered": PROGRAMMES_OK})
    client.get("/logout")

    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    r = client.post("/admin/submissions/COM/dept_info/return",
                    data={"note": "Campus address is incomplete."}, follow_redirects=True)
    assert r.status_code == 200
    client.get("/logout")

    login(client, u, p)
    dash = client.get("/department/").get_data(as_text=True)
    assert "Campus address is incomplete." in dash


def test_department_cannot_touch_another_departments_stage(app, client):
    u, p = make_department(app, "COM")
    make_department(app, "ENG", "Department of English")
    login(client, u, p)
    # the department blueprint always scopes to the signed-in department,
    # so there is no route that accepts another department's code
    r = client.get("/department/")
    assert "Department of English" not in r.get_data(as_text=True)


def test_the_stages_are_in_the_left_menu_only(app, client):
    """The left menu lists the stages, the one being filled is marked, and
    the stage page no longer repeats them in a tree on the right."""
    from html import escape

    from app.schema import STAGES
    u, p = make_department(app)
    login(client, u, p)
    body = client.get("/department/stage/dept_info").get_data(as_text=True)
    for s in STAGES:
        if not s.get("parent") and not s.get("container_child"):
            assert escape(s["title"]) in body, s["title"]
    assert "data-branch" not in body and 'class="branch-label"' not in body
    assert re.search(r'class="side-link is-on" href="/department/stage/dept_info"', body)
    # the page has no right-hand column; the whole-record submit waits at
    # the bottom until every Course Revision is in
    assert 'class="stage-side"' not in body
    assert 'id="btn-all"' not in body


def test_grouped_board_counts_each_group(app):
    from app.db import get_db
    from app.workflow import get_or_create_submission, grouped_board, stage_board
    make_department(app)
    with app.app_context():
        sub = get_or_create_submission("COM", app.config["ACADEMIC_YEAR"])
        get_db().submissions.update_one({"_id": sub["_id"]}, {"$set": {
            "stages.dept_info.status": "submitted"}})
        sub = get_or_create_submission("COM", app.config["ACADEMIC_YEAR"])

        groups = grouped_board(stage_board(sub))
        assert [g["name"] for g in groups][0] == "Level 0 · Department"
        assert groups[0]["done"] == groups[0]["total"] and groups[0]["complete"]
        assert groups[1]["done"] == 0 and not groups[1]["complete"]
        assert sum(g["total"] for g in groups) == len(stage_board(sub))


def test_the_home_page_is_the_sign_in_page(client):
    """The home page is the sign-in page — no loading curtain, no hand, no
    top bar, and no animated scene any more."""
    body = client.get("/").get_data(as_text=True)
    assert 'id="signin"' in body and 'name="username"' in body and 'name="password"' in body
    assert "js/login-scene.js" not in body and 'id="pw-toggle"' in body
    assert "preload-canvas" not in body and "intro-hand" not in body
    assert 'class="topbar' not in body


def test_the_portal_is_named_ooa_data_portal(client):
    body = client.get("/").get_data(as_text=True)
    assert "BoS Academic Portal" in body
    assert "BoS Data Repository" not in body


def test_admin_can_filter_departments_by_city(app, client):
    from app.db import get_db, now
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    with app.app_context():
        get_db().departments.insert_many([
            {"dept_code": "AAA", "dept_name": "Alpha", "school": "School of A",
             "place": "Bangalore", "campus": "Jayanagar Campus", "active": True,
             "created_at": now(), "updated_at": now()},
            {"dept_code": "BBB", "dept_name": "Beta", "school": "School of B",
             "place": "Kochi", "campus": "Kochi Campus", "active": True,
             "created_at": now(), "updated_at": now()},
        ])

    both = client.get("/admin/departments").get_data(as_text=True)
    assert "Alpha" in both and "Beta" in both

    blr = client.get("/admin/departments?place=Bangalore").get_data(as_text=True)
    assert "Alpha" in blr and "Beta" not in blr
    # and the campus row only offers campuses that city has
    assert "Jayanagar Campus" in blr and "Kochi Campus" not in blr

    kochi = client.get("/admin/departments?place=Kochi").get_data(as_text=True)
    assert "Beta" in kochi and "Alpha" not in kochi


def test_clearing_the_master_needs_the_words(app, client):
    from app.db import get_db
    u, p = make_department(app)
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])

    # a bare post does nothing
    client.post("/admin/departments/clear", data={"confirm": "yes"})
    with app.app_context():
        assert get_db().departments.count_documents({}) == 1

    client.post("/admin/departments/clear", data={"confirm": "remove all"})
    with app.app_context():
        db = get_db()
        assert db.departments.count_documents({}) == 0
        assert db.users.count_documents({"role": "department"}) == 0
        # the admin is not a department, and stays
        assert db.users.count_documents({"role": "admin"}) == 1


def test_the_not_found_page_offers_a_way_onward(client):
    r = client.get("/no-such-page")
    assert r.status_code == 404
    body = r.get_data(as_text=True)
    assert "There is no page here" in body
    assert "Help — video and user manual" in body and "The home page" in body and "About the portal" not in body


def _tiny_pdf():
    """A valid one-page PDF, built here so the test needs no fixture file."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            "/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"]
    stream = "BT /F1 24 Tf 60 760 Td (DIAC Composition) Tj ET\n"
    objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}endstream")
    objs.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _upload(client, name, data):
    import io
    return client.post("/department/api/upload", data={
        "file": (io.BytesIO(data), name), "stage": "pre_bos", "field": "diac_file",
    }, content_type="multipart/form-data").get_json()


def test_a_pdf_upload_is_given_a_picture_of_its_first_page(app, client):
    u, p = make_department(app)
    login(client, u, p)

    j = _upload(client, "diac.pdf", _tiny_pdf())
    assert j["ok"] and j["thumb"], j
    r = client.get(j["thumb"])
    assert r.status_code == 200
    assert r.headers["Content-Type"] == "image/png"
    assert r.get_data()[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"

    # drawn once, then kept: the second request is served from the same file
    assert client.get(j["thumb"]).status_code == 200


def test_a_word_upload_has_no_picture_and_does_not_pretend_to(app, client):
    u, p = make_department(app)
    login(client, u, p)

    j = _upload(client, "minutes.docx", b"PK\x03\x04 not really a docx")
    assert j["ok"]
    assert j["thumb"] is None, "only a PDF can be drawn"
    assert client.get(j["url"] + "?thumb=1").status_code == 404


def test_files_download_unless_the_page_asks_to_show_them(app, client):
    u, p = make_department(app)
    login(client, u, p)
    j = _upload(client, "diac.pdf", _tiny_pdf())

    plain = client.get(j["url"])
    assert "attachment" in plain.headers["Content-Disposition"]

    shown = client.get(j["url"] + "?inline=1")
    assert "attachment" not in shown.headers.get("Content-Disposition", "")

    # a Word file is never handed over to be displayed: the browser would only
    # offer to download it again, under a worse name
    w = _upload(client, "minutes.docx", b"PK\x03\x04")
    assert "attachment" in client.get(w["url"] + "?inline=1").headers["Content-Disposition"]


def test_a_signed_in_department_is_not_asked_to_sign_in_again(app, client):
    """Their home is the submission page."""
    u, p = make_department(app)
    login(client, u, p)
    r = client.get("/")
    assert r.status_code == 302 and r.headers["Location"].endswith("/department/")
    body = client.get("/", follow_redirects=True).get_data(as_text=True)

    assert 'name="password"' not in body, "the home page still asks for a password"
    assert "Sign out" in body
    assert ">Home</a>" in body or ">Home</span></a>" in body, "no way back to the home page from the menu"
    assert "Department Information" in body


def test_the_admin_gets_the_console_not_a_department_panel(app, client):
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    r = client.get("/")
    assert r.status_code == 302 and r.headers["Location"].endswith("/admin/")
    body = client.get("/", follow_redirects=True).get_data(as_text=True)
    assert 'name="password"' not in body
    assert "Board of Studies" in body and "Latest from departments" in body
    # not a department's home: no Continue card, no stage-by-stage form list
    assert 'class="resume-card"' not in body and "stages-table" not in body


def test_the_analysis_tells_each_department_apart(app, client):
    """Six states, and they must not be confused with one another."""
    from app.db import get_db, now
    from app.schema import STAGE_KEYS

    make_department(app, "AAA", "Alpha")          # login, never signed in
    make_department(app, "BBB", "Beta")           # will sign in and file
    make_department(app, "CCC", "Gamma")          # login, signed in, nothing filed
    with app.app_context():
        db = get_db()
        db.departments.insert_one({"dept_code": "DDD", "dept_name": "Delta",
                                   "school": "School of D", "campus": "Kochi Campus",
                                   "active": True, "created_at": now(),
                                   "updated_at": now()})   # no login at all
        db.users.update_one({"username": "ccc"}, {"$set": {"last_login": now()}})

    u, p = "bbb", "DeptPassword1!"
    login(client, u, p)
    client.post("/department/api/dept_info/submit", json=DEPT_INFO_OK)
    client.get("/logout")

    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    body = client.get("/admin/analysis").get_data(as_text=True)

    assert "No login issued" in body      # Delta
    assert "Never signed in" in body      # Alpha
    assert "In progress" in body          # Beta
    assert "Signed in, nothing filed" in body   # Gamma

    # and the filters cut it down without changing the totals
    only = client.get("/admin/analysis?state=never_in").get_data(as_text=True)
    assert "Alpha" in only and "Beta" not in only


def test_the_analysis_counts_the_whole_institution(app):
    from app.workflow import (department_analysis, get_or_create_submission,
                              institution_analysis)
    from app.db import get_db, now
    make_department(app, "AAA", "Alpha")
    make_department(app, "BBB", "Beta")
    with app.app_context():
        db = get_db()
        year = app.config["ACADEMIC_YEAR"]
        sub = get_or_create_submission("AAA", year)
        db.submissions.update_one({"_id": sub["_id"]}, {"$set": {
            "stages.dept_info.status": "submitted",
            "stages.pre_bos.status": "draft",
            "stages.pre_bos.summary": {"errors": 2, "warnings": 1},
        }})
        db.users.update_one({"username": "aaa"}, {"$set": {"last_login": now()}})

        rows = []
        for code in ("AAA", "BBB"):
            d = db.departments.find_one({"dept_code": code})
            rows.append(department_analysis(
                d, get_or_create_submission(code, year),
                db.users.find_one({"dept_code": code})))

    alpha = next(r for r in rows if r["dept"]["dept_code"] == "AAA")
    assert alpha["done"] == 1 and alpha["half"] == 1 and alpha["errors"] == 2
    assert alpha["state"] == "in_progress"
    assert alpha["next"]["key"] == "pre_bos", "the half-filled stage is what is next"

    totals = institution_analysis(rows)
    assert totals["departments"] == 2
    assert totals["stages_done"] == 1
    assert totals["half_filled"] == 1
    assert totals["errors"] == 2
    assert totals["with_errors"] == 1
    assert totals["never_in"] == 1, "Beta has a login but has never used it"


def test_the_demo_tab_is_made_up_and_says_so(app, client):
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])

    live = client.get("/admin/analysis").get_data(as_text=True)
    assert "made-up departments" not in live, "the live tab must never carry the banner"

    demo = client.get("/admin/analysis?demo=1").get_data(as_text=True)
    assert "These are made-up departments" in demo
    assert "Switch to live data" in demo
    # it fills the screen, and nothing it shows came from the database
    assert demo.count('class="an-') > 10
    with_db = client.get("/admin/analysis").get_data(as_text=True)
    assert "Department of Computer Science and Engineering" not in with_db


def test_the_demo_numbers_do_not_move_between_refreshes(app):
    """A demonstration that changes its figures on a reload is not a
    demonstration. Same seed, same story."""
    from app.demo import demo_analysis
    with app.app_context():
        a_rows, a_totals, a_stages = demo_analysis()
        b_rows, b_totals, b_stages = demo_analysis()
    assert a_totals == b_totals
    assert [r["done"] for r in a_rows] == [r["done"] for r in b_rows]
    assert [s["submitted"] for s in a_stages] == [s["submitted"] for s in b_stages]
    assert all(r["demo"] for r in a_rows)
    assert a_totals["departments"] == len(a_rows)


def test_every_stage_row_adds_up_to_the_department_count(app):
    """A table whose rows do not sum invites doubt about all of it."""
    from app.demo import demo_analysis
    with app.app_context():
        rows, totals, stages = demo_analysis()
    for s in stages:
        counted = s["submitted"] + s["draft"] + s["returned"] + s["open"] + s["locked"]
        assert counted == totals["departments"], (s["title"], counted)


# ---------------------------------------------------------- developer mode

def set_dev_mode(app, on):
    from app.db import get_db
    with app.app_context():
        get_db().settings.update_one({"_id": "app"}, {"$set": {"dev_mode": on}},
                                     upsert=True)


def test_developer_mode_does_not_rewrite_what_is_already_filed(app):
    """It is a view of the data, not a change to it.

    A stage that was submitted stays submitted, and one that was sent back
    stays sent back — the switch only ever turns `locked` into `open`.
    """
    from app.workflow import compute_status, get_or_create_submission, stage_board
    from app.db import get_db
    from app.schema import STAGE_KEYS

    with app.app_context():
        sub = get_or_create_submission("COM", "2027-28")
        get_db().submissions.update_one({"_id": sub["_id"]}, {"$set": {
            "stages." + STAGE_KEYS[0]: {"status": "submitted"},
            "stages." + STAGE_KEYS[1]: {"status": "returned"},
        }})
        sub = get_db().submissions.find_one({"_id": sub["_id"]})

        off = {s["key"]: s["status"] for s in stage_board(sub, dev=False)}
        on = {s["key"]: s["status"] for s in stage_board(sub, dev=True)}

        assert off[STAGE_KEYS[0]] == on[STAGE_KEYS[0]] == "submitted"
        assert off[STAGE_KEYS[1]] == on[STAGE_KEYS[1]] == "returned"
        # every difference between the two is a lock that was lifted
        for key in off:
            if off[key] != on[key]:
                assert (off[key], on[key]) == ("locked", "open"), key
        assert "locked" not in on.values()
        assert compute_status(sub, STAGE_KEYS[-1], dev=True) == "open"


def test_review_and_submit_is_in_every_department_menu(app, client):
    """What Developer Preview offered is now part of the ordinary menu, with
    no developer wording and no switch to turn it on."""
    u, p = make_department(app)
    login(client, u, p)
    for path in ("/department/", "/department/stage/dept_info"):
        body = client.get(path).get_data(as_text=True)
        assert 'class="side-dev"' in body and "Review &amp; submit all stages" in body, path
        assert "Developer Preview" not in body and "dev-banner" not in body, path


def test_settings_no_longer_carry_a_developer_switch(app, client):
    from app.db import get_db
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    page = client.get("/admin/settings").get_data(as_text=True)
    assert 'name="dev_mode"' not in page and "Developer mode" not in page
    # the admin's own menu has no Review & submit item: it is the department's
    assert 'class="side-dev"' not in page
    client.post("/admin/settings", data={"academic_year": "2027-28", "banner": ""})
    with app.app_context():
        assert get_db().audit.find_one({"action": "settings.updated"})


def test_a_department_still_cannot_reach_the_switch(app, client):
    """Developer mode unlocks stages, not the admin console."""
    u, p = make_department(app)
    login(client, u, p)
    set_dev_mode(app, True)
    assert client.get("/admin/settings").status_code == 403
    assert client.post("/admin/settings", data={"dev_mode": "on"}).status_code == 403


# --------------------------------------------------------------------------
# Department Information: identity cards and the programme list

def test_department_information_lists_the_workbook_programmes(app, client):
    u, p = make_department(app, code="COMM-JYN")
    with app.app_context():
        from app.db import get_db
        get_db().departments.update_one({"dept_code": "COMM-JYN"},
                                        {"$set": {"campus": "Jayanagar Campus"}})
    login(client, u, p)
    body = client.get("/department/stage/dept_info").get_data(as_text=True)
    data = json.loads(body.split('id="stage-data" type="application/json">')[1]
                      .split("</script>")[0])
    codes = [r["programme_code"] for r in data["programmes_offered"]]
    assert "BCMREG" in codes and "BCHCOF" in codes
    # none is offered until the department ticks it
    assert all(r["decision"] == "remove" for r in data["programmes_offered"])
    assert "magic-bento.js" in body


def test_programme_list_must_keep_one_and_new_rows_need_details(app, client):
    u, p = make_department(app)
    login(client, u, p)
    bad = dict(DEPT_INFO_OK, programmes_offered=[
        {"programme_code": "BCMREG", "programme_name": "B.Com", "source": "catalogue",
         "decision": "remove"},
        {"programme_code": "", "programme_name": "", "source": "new", "decision": "keep"},
    ])
    body = client.post("/department/api/dept_info/submit", json=bad).get_json()
    assert body["ok"] is False
    msgs = " ".join(i["message"] for i in body["issues"])
    assert "needs a name" in msgs and "needs a code" in msgs and "UG, PG" in msgs


def test_one_ticked_programme_is_enough_and_the_rest_need_no_reason(app, client):
    u, p = make_department(app)
    login(client, u, p)
    one = [{"programme_code": "BCMREG", "programme_name": "Bachelor of Commerce", "degree": "UG",
            "source": "catalogue", "decision": "keep"},
           {"programme_code": "BCHCOF", "programme_name": "B.Com in Corporate Finance", "degree": "UG",
            "source": "catalogue", "decision": "remove"},
           {"programme_code": "MCMREG", "programme_name": "Master of Commerce", "degree": "PG",
            "source": "catalogue", "decision": "remove"}]
    # none ticked is refused, in the words of the tick
    none = [dict(r, decision="remove") for r in one]
    body = client.post("/department/api/dept_info/submit",
                       json=dict(DEPT_INFO_OK, programmes_offered=none)).get_json()
    assert body["ok"] is False
    assert any("Tick at least one programme" in i["message"] for i in body["issues"])

    # one is enough, and the others need no reason
    assert client.post("/department/api/dept_info/submit",
                       json=dict(DEPT_INFO_OK, programmes_offered=one)).get_json()["ok"]
    with app.app_context():
        from app.db import get_db
        from app.workflow import programmes_of
        sub = get_db().submissions.find_one({})
        assert [x["programme_code"] for x in programmes_of(sub)] == ["BCMREG"]




def test_flow_maps_one_departments_data_between_stages(app, client):
    _through_bos_documents(app, client)
    client.post("/department/api/prog_curriculum/BCMREG/save", json={
        "details": {"degree_level": "UG - 3 Year", "batch": "2026-29"},
        "semester_structure": [{"semester": 1, "nep_category": "Major (Core)",
                                "course_code": "26BCC1C01", "course_title": "Accounting",
                                "l": 4, "t": 0, "p": 0, "e": 0, "credits": 4,
                                "cia": 50, "ese": 50, "total_marks": 100}]})
    client.post("/department/api/prog_syllabus/BCMREG/save", json={"courses": [{
        "course_code": "26BCC1C01", "course_title": "Accounting", "semester": 1,
        "prev_code": "16BBA1C03", "prev_title": "Business Management", "year_previous": "2020",
        "avg_change": 57.15}]})
    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])

    page = client.get("/admin/flow").get_data(as_text=True)
    assert "Choose a department" in page and 'value="COM"' in page
    assert client.get("/admin/flow.json").status_code == 400      # one department at a time

    data = client.get("/admin/flow.json?dept=COM&prog=BCMREG").get_json()
    flows = {f["id"]: f for f in data["flows"]}
    assert flows["bos_date"]["value"] == "2026-03-12"
    assert flows["bos_date"]["to"] == ["prog_syllabus"]
    assert flows["courses"]["to"] == ["prog_syllabus", "prog_revision"]
    assert flows["batch"]["value"] == "2026-2029"          # typed 2026-29: kept as YYYY-YYYY
    assert flows["credits"]["value"] == "4 credits"
    assert "syllabus_change" not in flows

    x = client.get("/admin/flow.xlsx?dept=COM")
    assert x.status_code == 200 and x.data[:2] == b"PK"
    import io
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(x.data))
    assert wb.sheetnames == ["Data mapping", "By programme"]


def test_an_empty_box_takes_the_standard_wording_when_checked():
    from app.schema import DEFAULT_REGULATIONS
    from app.workflow import apply_defaults
    out = apply_defaults("prog_curriculum", {
        "details": {"programme_name": "Bachelor of Arts", "specialisation": "Economics"},
        "profile": {"medium": "", "assessment": "Our own wording"}})
    assert out["profile"]["medium"] == DEFAULT_REGULATIONS["medium"]
    assert out["profile"]["assessment"] == "Our own wording"
    assert out["profile"]["passing"] == DEFAULT_REGULATIONS["passing"]
    assert out["profile"]["course_specialisation"] == "Bachelor of Arts — Economics"


def test_batches_come_from_settings_and_show_as_parts(app, client):
    from app.db import get_db
    from app.workflow import batches
    with app.app_context():
        b = batches()
        assert b["current"] == "2027–2028"
        assert [(x["label"], x["semesters"]) for x in b["existing"]] == [("2026–2027", [3, 4]), ("2025–2026", [5, 6])]
        get_db().settings.update_one({"_id": "app"}, {"$set": {
            "current_batch": "2027-2028", "existing_batches": ["2023-24", "2025-2026", "2027-2028"]}},
            upsert=True)
        b = batches()
        assert b["current"] == "2027–2028"
        # the current batch is not also an earlier one
        assert [x["key"] for x in b["existing"]] == ["prog_syllabus_b2023", "prog_syllabus_b2025"]


def test_an_earlier_batch_syllabus_opens_and_does_not_hold_up_the_stage(app, client):
    _through_bos_documents(app, client)
    page = client.get("/department/stage/prog_syllabus_b2025/BCMREG").get_data(as_text=True)
    # an earlier batch is named by its years: its Curriculum, Syllabus and Course Revision
    assert "Earlier batch · 2025–2026" in page
    from app.schema import STAGE_BY_KEY as SBK
    # no Programme details (specialisation, minors) and no Minors annexure in an earlier batch
    assert [x["title"] for x in SBK["prog_syllabus_b2025"]["sections"]] == [
        "Curriculum — Batch of 2025–2026", "Syllabus — Batch of 2025–2026", "Course Revision — Batch of 2025–2026"]
    assert "Programme details — Batch of" not in page and "Annexure I · Batch of" not in page
    cur = client.get("/department/stage/prog_syllabus/BCMREG").get_data(as_text=True)
    assert "Syllabus — Batch of 2027–2028" in cur and "current batch" in cur
    assert "Current Batch" not in cur and "Existing Batch" not in cur
    # the menu lists the earlier batches under the programme
    assert "/department/stage/prog_syllabus_b2025/BCMREG" in cur
    from app.schema import STAGE_BY_KEY
    assert "prog_syllabus_b2025" not in STAGE_BY_KEY["curriculum"]["parts"]


def test_course_revision_is_the_revision_template(app, client):
    from app.schema import STAGE_BY_KEY
    rev = STAGE_BY_KEY["prog_revision"]
    assert [x["key"] for x in rev["sections"]] == ["header", "revision_summary", "courses"]
    cols = [c["name"] for x in rev["sections"] if x["key"] == "courses" for c in x["columns"]]
    for want in ("course_code", "course_title", "semester", "year_previous", "year_latest",
                 "prev_code", "prev_title", "modules", "avg_change"):
        assert want in cols

    # filled from the syllabi: revised from the current batch, previous from the latest earlier one
    _through_bos_documents(app, client)
    with app.app_context():
        from app.db import get_db
        get_db().settings.update_one({"_id": "app"}, {"$set": {"dev_mode": True}}, upsert=True)
    client.post("/department/api/prog_syllabus_b2025/BCMREG/save", json={"courses": [{
        "course_code": "26BCC1C01", "course_title": "Basics of Accounting",
        "modules": [{"title": "Introduction", "hours": 10, "revised": "Meaning of accounting"}]}]})
    # answered in the Syllabus; Course Revision is built from it on every save
    client.post("/department/api/prog_syllabus/BCMREG/save", json={"courses": [{
        "course_code": "26BCC1C01", "course_title": "Financial Accounting", "semester": 1, "rev_band": "major",
        "modules": [{"title": "Introduction", "hours": 12, "revised": "Meaning and scope of accounting",
                     "pct": 40}]}]})
    with app.app_context():
        from app.db import get_db
        rev = get_db().submissions.find_one({})["programmes"]["BCMREG"]["prog_revision"]
    row = rev["data"]["courses"][0]
    assert row["rev_band"] == "major" and row["avg_change"] == 40.0
    assert row["course_code"] == "26BCC1C01" and row["prev_title"] == "Basics of Accounting"
    assert row["year_previous"] == "2025"
    assert row["modules"][0]["revised"].startswith("Introduction (12 Hrs)")
    assert row["modules"][0]["previous"].startswith("Introduction (10 Hrs)")
def test_batch_is_worked_out_until_typed_as_yyyy_yyyy(app, client):
    _through_bos_documents(app, client)
    client.post("/department/api/prog_curriculum/BCMREG/save",
                json={"details": {"degree_level": "UG - 3 Year", "batch": "23-26"}})
    page = client.get("/department/stage/prog_curriculum/BCMREG").get_data(as_text=True)
    assert _stage_data(page)["details"]["batch"] == "2023-2026"       # typed short: read as full years
    client.post("/department/api/prog_curriculum/MCMNEW/save",
                json={"details": {"degree_level": "PG Diploma - 1 Year"}})
    page = client.get("/department/stage/prog_curriculum/MCMNEW").get_data(as_text=True)
    assert _stage_data(page)["details"]["batch"] == "2027-2028"


def test_signing_in_goes_straight_to_the_department_home(app, client):
    """The scene is the sign-in page now; nothing is shown again after it."""
    u, p = make_department(app)
    login(client, u, p)
    first = client.get("/department/", follow_redirects=True).get_data(as_text=True)
    assert 'id="intro"' not in first and 'id="login-scene"' not in first


def test_the_office_never_gets_the_welcome_scene(app, client):
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    page = client.get("/admin/", follow_redirects=True).get_data(as_text=True)
    assert 'id="intro"' not in page
