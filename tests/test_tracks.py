"""The test department (No UGC, AICTE-style): no Minors anywhere in a BCA
programme's Curriculum: a DSE basket of Tracks and Sub-tracks (Annexure I) in their place.
Tracks and Sub-tracks are for BCA programmes only."""

import json

from test_workflow import login, make_department


def _row(sem, cat, code, **extra):
    return {"semester": sem, "nep_category": cat, "course_code": code, "course_title": f"Course {code}",
            "l": 3, "t": 0, "p": 0, "e": 0, "credits": 3, "cia": 50, "ese": 50, "total_marks": 100, **extra}


def _stage(client, code="BCACOM"):
    page = client.get(f"/department/stage/prog_curriculum/{code}").get_data(as_text=True)
    stage = json.loads(page.split('id="stage-def" type="application/json">')[1].split("</script>")[0])
    data = json.loads(page.split('id="stage-data" type="application/json">')[1].split("</script>")[0])
    return stage, data


# Tracks and Sub-tracks are a BCA programme's only: the department offers a BCA and a B.Com
MASTER = [{"programme_code": "BCACOM", "programme_name": "Bachelor of Computer Applications", "degree": "UG"},
          {"programme_code": "BCMREG", "programme_name": "Bachelor of Commerce", "degree": "UG"}]


def _test_dept(app, mode="flow"):
    from app.db import get_db
    u, p = make_department(app, "TEST", "Department of Commerce", "Office of Academic Affairs")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "TEST"}, {"$set": {
            "test_mode": mode, "credit_rules": "flow" if mode == "flow" else "ugc", "programmes_master": MASTER}})
    return u, p


BASKET = [
    {"elective_track": "Professional", "elective_subtrack": "Full-Stack Developer", "semester": 5, "course_code": "TC501", "course_title": "Backend Programming & REST API Development",
     "credits": 3},
    {"elective_track": "Professional", "elective_subtrack": "Full-Stack Developer", "semester": 5, "course_code": "TE501",
     "course_title": "Full Stack Application & Microservices Architecture",
     "credits": 3},
    {"elective_track": "Research", "elective_subtrack": "AI & ML Research", "semester": 5, "course_code": "TR501", "course_title": "Research Methodology & Scientific Thinking",
     "credits": 3},
]
TREE = {"Professional": ["Full-Stack Developer"], "Research": ["AI & ML Research"]}
SLOTS = [_row(5, "Professional Core (PCC)", "TB1", course_title="Track Based Core Course-1", l=2, p=2),
         _row(5, "Professional Elective (PEC)", "TB2", course_title="Track Based Professional Elective-1")]


def test_no_ugc_test_department_has_a_dse_basket_in_place_of_minors(app, client):
    login(client, *_test_dept(app, "flow"))
    body = {"details": {"dse_tracks": TREE}, "semester_structure": [_row(1, "Major (Core)", "C1")] + SLOTS,
            "dse_basket": BASKET}
    client.post("/department/api/prog_curriculum/BCACOM/save", json=body)
    stage, data = _stage(client)
    assert stage.get("tracks") is True
    keys = [s["key"] for s in stage["sections"]]
    assert "minors" not in keys and "dse_basket" in keys
    sec = next(s for s in stage["sections"] if s["key"] == "dse_basket")
    assert sec["bucket_field"] == "elective_track" and sec["bucket_sub"] == "elective_subtrack"
    assert sec["buckets_in_flow"]
    names = [c["name"] for c in sec["columns"]]
    assert names[:4] == ["elective_track", "elective_subtrack", "slot", "semester"]
    assert "course_kind" not in names and "elective_option" not in names
    # no L-T-P-E in a sub-track: only its semester, code, title and credits
    assert names[3:] == ["semester", "course_code", "course_title", "credits"]
    details = next(s for s in stage["sections"] if s["key"] == "details")
    f = next(f for f in details["fields"] if f["name"] == "dse_tracks")
    assert f["type"] == "track_tree" and f["tracks"] == ["Professional", "Entrepreneurship", "Research"]
    assert "minor_streams" not in [f["name"] for f in details["fields"]]
    shown = [f.get("label", "") + str(f.get("prefill_text", "")) + str(f.get("placeholder", ""))
             for s in stage["sections"] for f in s.get("fields", [])] + \
        [s.get("title", "") for s in stage["sections"]]
    assert not [x for x in shown if "Minor" in x]
    # the tree round-trips, with all three tracks
    assert data["details"]["dse_tracks"] == {**TREE, "Entrepreneurship": []}
    assert [r["course_title"] for r in data["dse_basket"]] == [r["course_title"] for r in BASKET]
    issues = client.post("/department/api/prog_curriculum/BCACOM/validate", json=body).get_json().get("issues", [])
    assert not [i for i in issues if i.get("section") == "dse_basket"], issues


def test_ugc_with_tracks_has_minor_tracks_in_place_of_minors(app, client):
    login(client, *_test_dept(app, "ugc_tracks"))
    stage, _ = _stage(client)
    keys = [s["key"] for s in stage["sections"]]
    assert "minors" not in keys and "dse_basket" in keys
    assert not stage.get("flow")
    sec = next(s for s in stage["sections"] if s["key"] == "dse_basket")
    assert sec["title"].startswith("Minor Tracks") and "Annexure I" in sec["title"]
    names = [f["name"] for s in stage["sections"] if s["key"] == "details" for f in s["fields"]]
    assert "minor_streams" not in names and "dse_tracks" in names
    spec = [f for s in stage["sections"] if s["key"] == "details" for f in s["fields"] if f["name"] == "specialisation"]
    assert spec[0]["label"] == "Specialisation"


def test_ugc_without_tracks_is_as_before(app, client):
    login(client, *_test_dept(app, "ugc"))
    stage, _ = _stage(client)
    keys = [s["key"] for s in stage["sections"]]
    assert "minors" in keys and "dse_basket" not in keys and not stage.get("tracks")


def test_a_basket_course_must_match_the_structure_slot(app, client):
    login(client, *_test_dept(app, "flow"))
    odd = dict(BASKET[0], credits=4)
    lost = dict(BASKET[2], semester=3)
    body = {"details": {"dse_tracks": TREE}, "semester_structure": SLOTS, "dse_basket": [odd, BASKET[1], lost]}
    issues = client.post("/department/api/prog_curriculum/BCACOM/validate", json=body).get_json().get("issues", [])
    mine = [i for i in issues if i.get("section") == "dse_basket"]
    assert mine and all(i.get("level", "warning") != "error" for i in mine), mine
    text = " ".join(i.get("message", "") for i in mine)
    assert "3 credits; it has 4 credits" in text
    assert "Semester 3" in text or "no Track" in text.lower() or "no track" in text.lower()


def test_track_slots_are_the_semesters_track_courses_in_order():
    from app.schema import track_slots
    assert [r["course_code"] for r in track_slots(SLOTS, 5)] == ["TB1", "TB2"]
    assert [r["course_code"] for r in track_slots(SLOTS, "5")] == ["TB1", "TB2"]
    assert track_slots(SLOTS, 6) == []


def test_track_tree_keeps_the_three_tracks():
    from app.schema import track_tree
    empty = {"Professional": [], "Entrepreneurship": [], "Research": []}
    assert track_tree(["Professional Track"]) == empty
    assert track_tree({"Professional": ["A", " ", "B"], "Other": ["X"]}) == {**empty, "Professional": ["A", "B"]}


def test_basket_courses_are_in_syllabus_and_revision(app, client):
    from app.db import get_db
    from app.workflow import course_fill_source, revision_fill_source
    login(client, *_test_dept(app, "flow"))
    client.post("/department/api/prog_curriculum/BCACOM/save", json={
        "details": {"dse_tracks": {"Professional": ["Full-Stack Developer"]}},
        "semester_structure": [_row(1, "Major (Core)", "C1")] + SLOTS, "dse_basket": BASKET})
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": "TEST"})
        fill = {r["course_code"]: r for r in course_fill_source(sub, "BCACOM")}
        rev = {r["course_code"]: r for r in revision_fill_source(sub, "BCACOM")}
    assert fill["TC501"]["track"] == "Professional › Full-Stack Developer"
    # L-T-P-E from the Track course it stands for (TB1, 2-0-2-0); TE501, the second, from TB2
    assert fill["TC501"]["ltpe"] == "2-0-2-0" and fill["TC501"]["credits"] == 3
    assert fill["TE501"]["ltpe"] == "3-0-0-0"
    assert "TR501" not in fill            # Research is switched off
    assert "C1" in fill and not fill["C1"].get("track")
    assert rev["TE501"]["track"] == "Professional › Full-Stack Developer"
    page = client.get("/department/stage/prog_syllabus/BCACOM").get_data(as_text=True)
    assert "DSE basket \\u00b7 Professional" in page or "DSE basket · Professional" in page


def test_a_b_com_basket_reaches_its_syllabus_under_no_ugc_with_track_only(app, client):
    from app.db import get_db
    from app.workflow import course_fill_source
    login(client, *_test_dept(app, "flow"))
    body = {"details": {"dse_tracks": {"Professional": ["Full-Stack Developer"]}},
            "semester_structure": [_row(1, "Major (Core)", "C1")] + SLOTS, "dse_basket": BASKET}
    client.post("/department/api/prog_curriculum/BCMREG/save", json=body)
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": "TEST"})
        fill = {r["course_code"]: r for r in course_fill_source(sub, "BCMREG")}
        assert fill["TC501"]["track"] == "Professional › Full-Stack Developer"
        # UGC with track: a B.Com has no tracks, its old basket counts for nothing
        get_db().departments.update_one({"dept_code": "TEST"}, {"$set": {
            "test_mode": "ugc_tracks", "track_mode": "ugc_tracks", "credit_rules": "ugc"}})
        assert "TC501" not in {r["course_code"] for r in course_fill_source(sub, "BCMREG")}


def test_the_dse_basket_is_in_the_curriculum_document(app, client):
    import io
    from docx import Document
    from app.db import get_db
    login(client, *_test_dept(app, "flow"))
    client.post("/department/api/prog_curriculum/BCACOM/save", json={
        "details": {"dse_tracks": {"Professional": ["Data Engineering"]}},
        "semester_structure": [_row(1, "Major (Core)", "C1")],
        "dse_basket": [{"elective_track": "Professional", "elective_subtrack": "Data Engineering",
                        "semester": 6,
                        "course_title": "Big Data Analytics & Distributed Systems", "credits": 3}]})
    from app.docgen import curriculum_docx
    with app.app_context():
        out = curriculum_docx(get_db(), "TEST", app.config["ACADEMIC_YEAR"], "BCACOM")
    text = "\n".join(c.text for t in Document(io.BytesIO(out.getvalue())).tables
                     for row in t.rows for c in row.cells)
    assert "DSE Tracks" in text and "Big Data Analytics & Distributed Systems" in text
    assert "DATA ENGINEERING" in text and "L-T-P-E" not in text


def test_admin_chooses_what_the_test_login_copies(app, client):
    from app.db import get_db
    make_department(app, "COM", "Department of Commerce", "School of Commerce")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    client.post("/admin/test-login")
    with app.app_context():
        com = get_db().departments.find_one({"dept_code": "COM"})
    for mode, rules in (("ugc_tracks", "ugc"), ("ugc", "ugc"), ("flow", "flow")):
        r = client.post("/admin/test-settings", data={"copy_of": "COM", "mode": mode})
        assert r.status_code == 302
        with app.app_context():
            d = get_db().departments.find_one({"dept_code": "TEST"})
        assert d["test_mode"] == mode and d["credit_rules"] == rules and d["test_copy_of"] == "COM"
        assert d.get("school") == com.get("school")
    # a bad choice changes nothing
    client.post("/admin/test-settings", data={"copy_of": "NOPE", "mode": "ugc"})
    client.post("/admin/test-settings", data={"copy_of": "COM", "mode": "weird"})
    with app.app_context():
        d = get_db().departments.find_one({"dept_code": "TEST"})
        assert d["test_mode"] == "flow"
        # the real department is untouched
        assert get_db().departments.find_one({"dept_code": "COM"}).get("test_mode") is None
    page = client.get("/admin/departments").get_data(as_text=True)
    assert "test-settings" in page


def test_other_no_ugc_departments_have_dse_tracks_for_every_programme(app, client):
    from app.db import get_db
    u, p = make_department(app, "COM", "Department of Commerce", "School of Law")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "COM"}, {"$set": {"programmes_master": MASTER}})
    login(client, u, p)
    stage, _ = _stage(client)
    spec = [f for s in stage["sections"] if s["key"] == "details" for f in s["fields"] if f["name"] == "specialisation"]
    assert spec[0]["label"] == "Specialisation"
    # every No UGC department (Design aside: no track) is "Non-UGC — with track" unless the Office chooses otherwise
    assert stage.get("flow") is True and stage.get("tracks") is True
    assert stage["slots"]["label"] == "Track Specialisation"
    struct = next(s for s in stage["sections"] if s["key"] == "semester_structure")
    assert "elective_track" not in [c["name"] for c in struct["columns"]]
    # its B.Com too: No UGC with track gives every programme Tracks and Sub-tracks
    bcom, _ = _stage(client, "BCMREG")
    keys = [s["key"] for s in bcom["sections"]]
    assert bcom.get("flow") is True and bcom.get("tracks") is True and "dse_basket" in keys
    assert bcom["slots"]["label"] == "Track Specialisation" and "minors" not in keys


def test_test_login_puts_the_test_department_on_no_ugc_with_btech(app, client):
    from app.db import get_db
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    client.post("/admin/test-login")
    with app.app_context():
        d = get_db().departments.find_one({"dept_code": "TEST"})
    assert d["credit_rules"] == "flow"
    assert any(r.get("programme_code", "").startswith("BTCS") for r in d["programmes_master"])
    # pressing it again adds nothing twice
    client.post("/admin/test-login")
    with app.app_context():
        codes = [r["programme_code"] for r in get_db().departments.find_one({"dept_code": "TEST"})["programmes_master"]]
    assert len(codes) == len(set(codes))


def test_an_existing_test_department_is_brought_up_to_date(app):
    from app.admin import prepare_test_department
    from app.db import get_db, now
    with app.app_context():
        db = get_db()
        db.departments.insert_one({"dept_code": "TEST", "dept_name": "Test Department", "active": True,
                                   "programmes_master": [{"programme_code": "BCA"}], "created_at": now()})
        prepare_test_department(db)
        prepare_test_department(db)
        d = db.departments.find_one({"dept_code": "TEST"})
        codes = [r["programme_code"] for r in d["programmes_master"]]
        assert d["credit_rules"] == "flow" and "BCA" in codes and any(c.startswith("BTCS") for c in codes)
        assert len(codes) == len(set(codes))


def test_tracks_are_for_every_no_ugc_programme_and_bca_only_under_ugc():
    from app.schema import has_tracks, is_bca, track_mode
    assert is_bca({"programme_code": "BCACOM"}) and is_bca({"programme_name": "BCA - General"})
    assert is_bca({"programme_code": "TDEMOBCA", "programme_name": "Demo Programme — Bachelor of Computer Applications"})
    assert not is_bca({"programme_code": "BTCSES", "programme_name": "B.Tech Computer Science"})
    assert not is_bca({"programme_code": "MCACOM", "programme_name": "Master of Computer Applications"})
    flow, ugc = {"credit_rules": "flow", "track_mode": "flow"}, {"credit_rules": "ugc", "track_mode": "ugc_tracks"}
    assert track_mode(flow, {"programme_code": "BCACOM"}) == "flow" and has_tracks(flow, {"programme_code": "BCACOM"})
    # No UGC with track: every programme
    assert track_mode(flow, {"programme_code": "BTCVES"}) == "flow" and has_tracks(flow, {"programme_code": "BTCVES"})
    # UGC with track: BCA only
    assert not has_tracks(ugc, {"programme_code": "BCMREG"}) and has_tracks(ugc, {"programme_code": "BCAREG"})
    assert track_mode(ugc, {"programme_code": "BCMREG"}) == "ugc" and track_mode(ugc, {"programme_code": "BCAREG"}) == "ugc_tracks"
    assert track_mode(flow) == "flow"            # the department's own choice, as Admin › Track based rules shows it


def _batch_stage(client, code, key="prog_syllabus_b2025"):
    page = client.get(f"/department/stage/{key}/{code}").get_data(as_text=True)
    stage = json.loads(page.split('id="stage-def" type="application/json">')[1].split("</script>")[0])
    data = json.loads(page.split('id="stage-data" type="application/json">')[1].split("</script>")[0])
    return stage, data


def test_a_track_programme_has_its_tracks_in_every_earlier_batch(app, client):
    import io
    from docx import Document
    from app.db import get_db
    from app.docgen import batch_curriculum_docx
    for mode, word in (("flow", "DSE Tracks"), ("ugc_tracks", "Minor Tracks")):
        client.get("/logout")
        with app.app_context():
            get_db().departments.delete_many({"dept_code": "TEST"})
            get_db().users.delete_many({"username": "test"})
            get_db().submissions.delete_many({"dept_code": "TEST"})
        login(client, *_test_dept(app, mode))
        for key in ("prog_syllabus_b2026", "prog_syllabus_b2025"):
            stage, data = _batch_stage(client, "BCACOM", key)
            keys = [s["key"] for s in stage["sections"]]
            assert stage.get("tracks") is True and "dse_basket" in keys and "minors" not in keys, (mode, key)
            basket = next(s for s in stage["sections"] if s["key"] == "dse_basket")
            assert basket["title"].startswith(word) and "Annexure I · Batch of" in basket["title"]
            # its tracks only: no specialisation or minors box in an earlier batch
            details = next(s for s in stage["sections"] if s["key"] == "details")
            assert details["title"].startswith("Tracks and Sub-tracks — Batch of")
            assert [f["name"] for f in details["fields"]] == ["dse_tracks"]
            assert data["details"]["dse_tracks"] == {"Professional": [], "Entrepreneurship": [], "Research": []}
            other, _ = _batch_stage(client, "BCMREG", key)
            if mode == "flow":
                # No UGC with track: a B.Com has its tracks too
                assert other.get("tracks") is True and "dse_basket" in [s["key"] for s in other["sections"]]
            else:
                # UGC with track: a B.Com has none (the batch of semesters 3 and 4: its Minor buckets)
                assert not other.get("tracks") and [s["key"] for s in other["sections"]] == [
                    "batch_courses", *(["minors"] if key == "prog_syllabus_b2026" else []), "courses", "revision_courses"]
        # the batch's tracks are checked and kept, and its Word document lists them
        body = {"batch_courses": [_row(5, "Major (Core)", "C501")], "details": {"dse_tracks": TREE},
                "dse_basket": BASKET}
        client.post("/department/api/prog_syllabus_b2025/BCACOM/save", json=body)
        issues = client.post("/department/api/prog_syllabus_b2025/BCACOM/validate", json=body).get_json()["issues"]
        assert not [i for i in issues if i.get("section") == "dse_basket" and i.get("level") == "error"], issues
        _, data = _batch_stage(client, "BCACOM")
        assert [r["course_code"] for r in data["dse_basket"]] == ["TC501", "TE501", "TR501"]
        with app.app_context():
            out = batch_curriculum_docx(get_db(), "TEST", app.config["ACADEMIC_YEAR"], "BCACOM", "prog_syllabus_b2025")
        text = " ".join(c.text for t in Document(io.BytesIO(out.getvalue())).tables for row in t.rows for c in row.cells)
        assert "FULL-STACK DEVELOPER" in text.upper() and "TC501" in text, mode
