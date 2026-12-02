"""Launch tools: every programme in one list (with Delete for good), deleting
all department data, removing the demo data, and the favicon."""

from test_workflow import login, make_department


def _admin(app, client):
    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])


def _offer(app, code, prog="BCA1"):
    from app.db import get_db
    from app.workflow import get_or_create_submission
    with app.app_context():
        db = get_db()
        db.departments.update_one({"dept_code": code}, {"$set": {"programmes_master": [
            {"programme_code": prog, "programme_name": "BCA One", "degree": "UG"},
            {"programme_code": "KEEP1", "programme_name": "Keep me", "degree": "UG"}]}})
        year = db.settings.find_one({"_id": "app"}).get("academic_year") or app.config["ACADEMIC_YEAR"]
        sub = get_or_create_submission(code, year)
        db.submissions.update_one({"_id": sub["_id"]}, {"$set": {
            "stages.dept_info.data": {"programmes_offered": [
                {"programme_code": prog, "programme_name": "BCA One", "decision": "keep"},
                {"programme_code": "KEEP1", "programme_name": "Keep me", "decision": "keep"}]},
            f"programmes.{prog}.prog_curriculum": {"data": {"doc": [{"stored": "abcdef012345-plan.pdf", "name": "plan.pdf"}], "x": "y"}},
            "programmes.KEEP1.prog_curriculum": {"data": {"x": "z"}}}})
        db.files.insert_one({"dept_code": code, "academic_year": year, "stage": "prog_curriculum",
                             "stored_name": "abcdef012345-plan.pdf", "original_name": "plan.pdf"})
        return year


def test_all_programmes_lists_and_deletes_for_good(app, client):
    u, p = make_department(app)
    from app.db import get_db
    with app.app_context():
        code = get_db().users.find_one({"username": u})["dept_code"]
    year = _offer(app, code)
    _admin(app, client)
    page = client.get("/admin/programmes").get_data(as_text=True)
    # a list of departments, each opening its own programmes
    assert "All programmes" in page and f'href="/admin/programmes/{code}"' in page and "BCA1" not in page
    dpage = client.get(f"/admin/programmes/{code}").get_data(as_text=True)
    assert "BCA1" in dpage and "KEEP1" in dpage
    assert 'href="/admin/programmes"' in client.get("/admin/settings").get_data(as_text=True)
    # the wrong code deletes nothing
    client.post(f"/admin/programmes/{code}/BCA1/delete", data={"confirm": "nope"})
    with app.app_context():
        assert "BCA1" in get_db().submissions.find_one({"dept_code": code})["programmes"]
    client.post(f"/admin/programmes/{code}/BCA1/delete", data={"confirm": "bca1"})
    with app.app_context():
        db = get_db()
        sub = db.submissions.find_one({"dept_code": code, "academic_year": year})
        assert "BCA1" not in sub["programmes"] and "KEEP1" in sub["programmes"]
        assert [r["programme_code"] for r in sub["stages"]["dept_info"]["data"]["programmes_offered"]] == ["KEEP1"]
        assert [r["programme_code"] for r in db.departments.find_one({"dept_code": code})["programmes_master"]] == ["KEEP1"]
        assert db.files.count_documents({"dept_code": code}) == 0
    assert '<td class="mono">BCA1</td>' not in client.get(f"/admin/programmes/{code}").get_data(as_text=True)


def test_delete_all_data_resets_logins_with_short_name_campus_city(app, client):
    import re
    u, p = make_department(app)
    from app.db import get_db
    with app.app_context():
        code = get_db().users.find_one({"username": u})["dept_code"]
    _offer(app, code)
    # the department is signed in elsewhere when the Office resets everything
    other = app.test_client()
    login(other, u, p)
    assert other.get("/department/").status_code == 200
    _admin(app, client)
    client.post("/admin/settings/delete-all-data", data={"confirm": "delete"})
    with app.app_context():
        assert get_db().submissions.count_documents({}) > 0
    r = client.post("/admin/settings/delete-all-data", data={"confirm": "DELETE ALL"})
    assert r.headers["Location"].endswith("/admin/credentials/sheet")
    with app.app_context():
        db = get_db()
        assert db.submissions.count_documents({}) == 0 and db.files.count_documents({}) == 0
        assert not db.users.find_one({"username": u})                       # the old login is gone
        dept = db.departments.find_one({"dept_code": code})
        assert [r["programme_code"] for r in dept["programmes_master"]]      # the programme list stays
        assert dept["username"] == "BNG_sc_comme", dept["username"]
        assert re.fullmatch(r"[a-z0-9]{10}", dept["initial_password"]), dept["initial_password"]
        new_u, new_p = dept["username"], dept["initial_password"]
    # the old session is signed out at its next click; the new login works
    assert other.get("/department/").status_code == 302
    client.get("/logout")
    assert login(client, u, p).status_code != 302 or "/department" not in login(client, u, p).headers.get("Location", "")
    client.get("/logout")
    r = login(client, new_u, new_p)
    assert r.status_code == 302


def test_the_test_login_at_the_top_of_departments(app, client):
    import re
    from app.db import get_db
    _admin(app, client)
    page = client.get("/admin/departments").get_data(as_text=True)
    assert "Create the test login" in page
    assert "Make the demo department" not in page and "Load from Drive" not in page
    client.post("/admin/test-login")
    with app.app_context():
        dept = get_db().departments.find_one({"dept_code": "TEST"})
        assert dept["username"] == "BNG_ooa_test" and re.fullmatch(r"[a-z0-9]{10}", dept["initial_password"])
        assert dept["programmes_master"]                      # programmes to try every stage on
        pw = dept["initial_password"]
    page = client.get("/admin/departments").get_data(as_text=True)
    assert page.index("Test login") < page.index("filter-bar") and "BNG_ooa_test" in page and pw in page
    client.get("/logout")
    r = login(client, "BNG_ooa_test", pw)
    assert r.status_code == 302 and "/department" in r.headers["Location"]
    dash = client.get("/department/").get_data(as_text=True)
    assert "Sync from Drive" not in dash and "Fill everything with sample data" not in dash


def test_logins_take_the_sheets_names_at_start_and_keep_their_password(app, client):
    from app.db import _remove_demo, _rename_to_sheet, get_db, hash_password, now
    with app.app_context():
        db = get_db()
        db.departments.insert_one({"dept_code": "CSE-JGC", "dept_name": "Department of Computer Science and Engineering",
                                   "campus": "Jain Global Campus", "active": True, "username": "cse.jain.bang",
                                   "initial_password": "k7m2x9p4qa", "created_at": now()})
        db.users.insert_one({"username": "cse.jain.bang", "password": hash_password("k7m2x9p4qa"),
                             "role": "department", "dept_code": "CSE-JGC", "active": True})
        db.departments.insert_one({"dept_code": "DEMO", "dept_name": "Department of Demonstration Studies",
                                   "active": True, "created_at": now()})
        db.users.insert_one({"username": "demo.dept", "password": hash_password("x"), "role": "department",
                             "dept_code": "DEMO", "active": True})
        # UG and PG each hold the other's name: both move, no clash
        for code, campus, uname in (("MS-LBG", "Lalbagh Campus", "BNG_cms_mspg"),
                                    ("MS-CBS-SHR", "Sheshadri Road Campus", "BNG_cms_msug")):
            db.departments.insert_one({"dept_code": code, "dept_name": "Department of Management Studies",
                                       "campus": campus, "place": "Bangalore", "active": True, "username": uname,
                                       "created_at": now()})
            db.users.insert_one({"username": uname, "password": hash_password("x"),
                                 "role": "department", "dept_code": code, "active": True})
        _rename_to_sheet(db)
        _rename_to_sheet(db)                                  # twice: nothing more happens
        assert db.departments.find_one({"dept_code": "MS-LBG"})["username"] == "BNG_cms_msug"
        assert db.users.find_one({"username": "BNG_cms_mspg"})["dept_code"] == "MS-CBS-SHR"
        _remove_demo(db)
        assert db.departments.find_one({"dept_code": "CSE-JGC"})["username"] == "BNG_fet_cse"
        assert not db.users.find_one({"username": "cse.jain.bang"})
        assert not db.departments.find_one({"dept_code": "DEMO"}) and not db.users.find_one({"username": "demo.dept"})
    r = login(client, "BNG_fet_cse", "k7m2x9p4qa")
    assert r.status_code == 302 and "/department" in r.headers["Location"]


def test_favicon_everywhere(client):
    r = client.get("/favicon.ico")
    assert r.status_code == 200 and r.data[:4] == b"\x00\x00\x01\x00"
    assert "favicon.ico" in client.get("/workflow").get_data(as_text=True)


def test_pick_a_department_then_tick_and_delete_its_programmes(app, client):
    u, p = make_department(app)
    from app.db import get_db
    with app.app_context():
        code = get_db().users.find_one({"username": u})["dept_code"]
    year = _offer(app, code)
    _admin(app, client)
    settings = client.get("/admin/settings").get_data(as_text=True)
    assert 'action="/admin/programmes/open"' in settings and f'value="{code}"' in settings
    r = client.get(f"/admin/programmes/open?dept={code}")
    assert r.status_code == 302 and r.headers["Location"].endswith(f"/admin/programmes/{code}")
    page = client.get(f"/admin/programmes/{code}").get_data(as_text=True)
    assert 'name="code" value="BCA1"' in page and 'name="code" value="KEEP1"' in page and "Delete selected" in page
    # nothing ticked, or the word not typed: nothing goes
    client.post(f"/admin/programmes/{code}/delete-selected", data={"confirm": "DELETE"})
    client.post(f"/admin/programmes/{code}/delete-selected", data={"code": ["BCA1"], "confirm": "no"})
    with app.app_context():
        assert "BCA1" in get_db().submissions.find_one({"dept_code": code})["programmes"]
    client.post(f"/admin/programmes/{code}/delete-selected", data={"code": ["BCA1", "KEEP1"], "confirm": "delete"})
    with app.app_context():
        db = get_db()
        sub = db.submissions.find_one({"dept_code": code, "academic_year": year})
        assert not sub.get("programmes") and sub["stages"]["dept_info"]["data"]["programmes_offered"] == []
        assert db.departments.find_one({"dept_code": code})["programmes_master"] == []
        assert db.files.count_documents({"dept_code": code}) == 0
    assert "This department has no programmes." in client.get(f"/admin/programmes/{code}").get_data(as_text=True)


def test_same_name_same_campus_gets_the_school_added(app):
    from app.db import department_username, get_db, issue_department_login
    make_department(app, "MGT-A", "Department of Management", "School of Commerce")
    make_department(app, "MGT-B", "Department of Management", "School of Business")
    with app.app_context():
        db = get_db()
        db.users.delete_many({"dept_code": {"$in": ["MGT-A", "MGT-B"]}})
        a, _ = issue_department_login(db, db.departments.find_one({"dept_code": "MGT-A"}))
        b, _ = issue_department_login(db, db.departments.find_one({"dept_code": "MGT-B"}))
    assert a == "BNG_sc_manag" and b == "BNG_sb_manag", (a, b)



def test_restore_every_department_after_removing_them(app, client):
    import re
    from app.db import get_db
    _admin(app, client)
    client.post("/admin/departments/clear", data={"confirm": "REMOVE ALL"})
    with app.app_context():
        assert get_db().departments.count_documents({}) == 0
    page = client.get("/admin/departments").get_data(as_text=True)
    assert "There are no departments." in page and 'action="/admin/departments/restore"' in page
    r = client.post("/admin/departments/restore")
    assert r.headers["Location"].endswith("/admin/credentials/sheet")
    with app.app_context():
        db = get_db()
        n = db.departments.count_documents({})
        assert n == 48
        cse = db.departments.find_one({"dept_code": "CSE-JGC"})
        assert cse["username"] == "BNG_fet_cse" and re.fullmatch(r"[a-z0-9]{10}", cse["initial_password"])
        assert db.departments.find_one({"dept_code": "CSE-KCH"})["username"] == "KOC_scse_cse"
        assert db.departments.find_one({"dept_code": "BG-JCR"})["username"] == "BNG_sos_btg"
        assert db.departments.find_one({"dept_code": "MS-LBG"})["username"] == "BNG_cms_msug"
        assert db.users.count_documents({"role": "department"}) == n
        names = [d["username"] for d in db.departments.find({})]
        assert len(names) == len(set(names))
    # a second press adds nothing and keeps the logins
    client.post("/admin/departments/restore")
    with app.app_context():
        assert get_db().departments.count_documents({}) == n
        assert get_db().departments.find_one({"dept_code": "CSE-JGC"})["username"] == "BNG_fet_cse"



def test_usernames_follow_the_offices_sheet():
    import json
    from pathlib import Path
    names = json.loads((Path(__file__).parent.parent / "app" / "data" / "usernames.json").read_text())
    assert len(names) == 48 and len(set(names.values())) == 48
    assert names["BG-JCR"] == "BNG_sos_btg" and names["CSE-KCH"] == "KOC_scse_cse"
    # three parts always; the sheet's repeats get a number, in the sheet's order
    assert all(u.count("_") == 2 for u in names.values())
    # Bengaluru Management Studies: one UG, one PG login
    assert [names["MS-LBG"], names["MS-CBS-SHR"]] == ["BNG_cms_msug", "BNG_cms_mspg"]
    assert not {"MS-CBS-JYN", "MS-SAA-JYN", "MS-SAA-SHR"} & set(names)
    assert names["CB-JCR"] == "BNG_sos_cb" and "CB-JGC" not in names
    assert names["AHS-TSS"] == "BNG_sssr_ahs"
    assert [names["PAS-JCR"], names["PAS-KCH"]] == ["BNG_sos_psy", "KOC_sos_psy"]


def test_signing_in_ignores_capitals(app, client):
    from app.db import get_db, hash_password, now
    with app.app_context():
        get_db().departments.insert_one({"dept_code": "BG-JCR", "dept_name": "Department of Biotechnology and Genetics",
                                         "campus": "JC Road Campus", "active": True, "created_at": now()})
        get_db().users.insert_one({"username": "BNG_sos_btg", "password": hash_password("k7m2x9p4qa"),
                                   "role": "department", "dept_code": "BG-JCR", "active": True})
    for typed in ("BNG_sos_btg", "bng_sos_btg", "Bng_Sos_Btg"):
        client.get("/logout")
        r = login(client, typed, "k7m2x9p4qa")
        assert r.status_code == 302 and "/department" in r.headers["Location"], typed


def test_credentials_excel_and_new_logins_for_everyone(app, client):
    import io
    from openpyxl import load_workbook
    from app.db import get_db
    _admin(app, client)
    client.post("/admin/departments/clear", data={"confirm": "REMOVE ALL"})
    client.post("/admin/departments/restore")
    r = client.get("/admin/credentials/sheet.xlsx")
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.data))
    assert wb.sheetnames == ["All Departments", "Bangalore", "Kochi"]
    head = [c.value for c in wb["All Departments"][1]]
    assert head == ["Department", "School", "Campus", "City", "Username", "Password"]
    users = {row[4] for row in wb["All Departments"].iter_rows(min_row=2, values_only=True)}
    assert "BNG_sos_btg" in users and "KOC_scse_cse" in users
    kochi = {row[3] for row in wb["Kochi"].iter_rows(min_row=2, values_only=True)}
    assert "KOC_scse_cse" in kochi and not any(u.startswith("BNG_") for u in kochi)
    assert "Download Excel" in client.get("/admin/credentials/sheet").get_data(as_text=True)
    with app.app_context():
        before = get_db().departments.find_one({"dept_code": "CSE-JGC"})["initial_password"]
    client.post("/admin/credentials/reissue-all", data={"confirm": "no"})
    with app.app_context():
        assert get_db().departments.find_one({"dept_code": "CSE-JGC"})["initial_password"] == before
    client.post("/admin/credentials/reissue-all", data={"confirm": "NEW LOGINS"})
    with app.app_context():
        d = get_db().departments.find_one({"dept_code": "CSE-JGC"})
        assert d["username"] == "BNG_fet_cse" and d["initial_password"] != before
        assert get_db().users.count_documents({"role": "department"}) == get_db().departments.count_documents({"active": True})


def test_the_programme_list_was_added():
    import json
    from collections import Counter
    from pathlib import Path
    rows = json.loads((Path(__file__).parent.parent / "app" / "data" / "programmes.json").read_text())
    have = {(r["department"], r["programme_name"]) for r in rows}
    assert ("Department of Economics",
            "Bachelor of Arts (Honours / Honours with Research) in Economics and Public Policy") in have
    assert ("Department of Art and Design", "Bachelor of Design") in have
    codes = {r["programme_code"]: r for r in rows}
    assert codes["MDHUCD"]["department"] in ("Department of Design", "Department of Art and Design")
    assert any(r["department"] == "CeRSSE" for r in rows)
    # one code per programme within a department
    per = Counter((r["department"], r["programme_code"]) for r in rows)
    assert not [k for k, n in per.items() if n > 1 and k[1] != "BSHPSY"]



def test_a_department_moved_to_bangalore_gets_a_bng_login(app, client):
    """CeRSSE once had KOC_sdmca_cerse; moved to JP Nagar, Bangalore,
    its login is BNG_shss_cerse, password unchanged."""
    from app.db import get_db, hash_password, now, sync_usernames
    with app.app_context():
        db = get_db()
        db.departments.insert_one({"dept_code": "CERS-KCH", "dept_name": "CeRSSE", "campus": "JP Nagar Campus",
                                   "place": "Bangalore", "active": True, "username": "KOC_sdmca_cerse",
                                   "initial_password": "k7m2x9p4qa", "created_at": now()})
        db.users.insert_one({"username": "KOC_sdmca_cerse", "password": hash_password("k7m2x9p4qa"),
                             "role": "department", "dept_code": "CERS-KCH", "active": True})
        sync_usernames(db)
        assert db.departments.find_one({"dept_code": "CERS-KCH"})["username"] == "BNG_shss_cerse"
        assert db.users.find_one({"username": "BNG_shss_cerse"})["dept_code"] == "CERS-KCH"
    r = login(client, "BNG_shss_cerse", "k7m2x9p4qa")
    assert r.status_code == 302 and "/department" in r.headers["Location"]



def test_repeated_departments_are_one_and_sser_is_named(app, client):
    from app.db import _apply_master_changes, get_db, now
    from app.workflow import workbook_programmes
    with app.app_context():
        db = get_db()
        for code, name, campus in (("CSE-JGC", "Department of Computer Science and Engineering", "Jain Global Campus"),
                                   ("CSE-JYN", "Department of Computer Science and Engineering", "Jayanagar Campus"),
                                   ("AHS-TSS", "Department of Allied Healthcare and Sciences", "The Sports School")):
            db.departments.insert_one({"dept_code": code, "dept_name": name, "campus": campus, "place": "Bangalore",
                                       "active": True, "created_at": now()})
        db.users.insert_one({"username": "BNG_fet_cse2", "password": "x", "role": "department",
                             "dept_code": "CSE-JYN", "active": True})
        _apply_master_changes(db)
        assert not db.departments.find_one({"dept_code": "CSE-JYN"}) and not db.users.find_one({"dept_code": "CSE-JYN"})
        assert db.departments.find_one({"dept_code": "AHS-TSS"})["dept_name"] == "SSER"
        # CSE at Jain Global now has the Jayanagar programme as well
        cse = db.departments.find_one({"dept_code": "CSE-JGC"})
        codes = {r["programme_code"] for r in workbook_programmes(cse)}
        assert "MTCYSE" in codes and "BTCSCS" in codes
        # SSER keeps the Sports School programmes
        assert len(workbook_programmes(db.departments.find_one({"dept_code": "AHS-TSS"}))) == 4



def test_management_studies_is_one_ug_and_one_pg_department(app):
    from app.db import _apply_master_changes, get_db, now
    from app.workflow import workbook_programmes
    with app.app_context():
        db = get_db()
        for code, campus in (("MS-LBG", "Lalbagh Campus"), ("MS-CBS-SHR", "Sheshadri Road Campus"),
                             ("MS-SAA-JYN", "Jayanagar Campus")):
            db.departments.insert_one({"dept_code": code, "dept_name": "Department of Management Studies",
                                       "campus": campus, "place": "Bangalore", "active": True, "created_at": now()})
        _apply_master_changes(db)
        assert not db.departments.find_one({"dept_code": "MS-SAA-JYN"})
        ug = db.departments.find_one({"dept_code": "MS-LBG"})
        pg = db.departments.find_one({"dept_code": "MS-CBS-SHR"})
        assert ug["dept_name"].endswith("(UG)") and pg["dept_name"].endswith("(PG)")
        ug_rows, pg_rows = workbook_programmes(ug), workbook_programmes(pg)
        assert ug_rows and all(r["degree"] == "UG" for r in ug_rows)
        assert pg_rows and all(r["degree"] != "UG" for r in pg_rows)
        names = " ".join(r["programme_name"] for r in ug_rows + pg_rows)
        assert "Aviation" in names                              # SAAM's programmes are kept


def test_usernames_are_the_offices_final_mailing_list():
    import json
    from pathlib import Path
    names = json.loads((Path(__file__).parent.parent / "app" / "data" / "usernames.json").read_text())
    assert names["AE-JGC"] == "BNG_fet_ae" and names["ISE-JGC"] == "BNG_fet_ise"
    assert names["CSI-JYN"] == "BNG_scsit_csit" and names["MS-KCH"] == "KOC_cms_ms"
    assert names["CERS-KCH"] == "BNG_shss_cerse" and names["JAIN-KCH"] == "BNG_sdmca_jain"


def test_jainology_moves_to_lalbagh_and_keeps_its_password(app, client):
    from app.db import _apply_master_changes, _rename_to_sheet, get_db, hash_password, now
    with app.app_context():
        db = get_db()
        db.departments.insert_one({"dept_code": "JAIN-KCH", "dept_name": "Jainology", "campus": "Kochi Campus",
                                   "place": "Kochi", "active": True, "username": "KOC_sdmca_jain",
                                   "initial_password": "k7m2x9p4qa", "created_at": now()})
        db.users.insert_one({"username": "KOC_sdmca_jain", "password": hash_password("k7m2x9p4qa"),
                             "role": "department", "dept_code": "JAIN-KCH", "active": True})
        _apply_master_changes(db)
        _rename_to_sheet(db)
        d = db.departments.find_one({"dept_code": "JAIN-KCH"})
        assert (d["place"], d["campus"], d["username"]) == ("Bangalore", "Lalbagh Campus", "BNG_sdmca_jain")
    r = login(client, "BNG_sdmca_jain", "k7m2x9p4qa")
    assert r.status_code == 302 and "/department" in r.headers["Location"]


def test_cersee_is_renamed_cersse_and_keeps_its_login(app):
    from app.db import _apply_master_changes, get_db, now
    with app.app_context():
        db = get_db()
        db.departments.insert_one({"dept_code": "CERS-KCH", "dept_name": "CeRSee", "campus": "JP Nagar Campus",
                                   "place": "Bangalore", "active": True, "username": "BNG_shss_cerse",
                                   "created_at": now()})
        _apply_master_changes(db)
        d = db.departments.find_one({"dept_code": "CERS-KCH"})
        assert (d["dept_name"], d["username"]) == ("CeRSSE", "BNG_shss_cerse")
