"""Law: a UG programme runs 10 semesters; Law and Allied Healthcare have no
Tracks and Sub-tracks; Allied Healthcare has no DSE box under Programme
details (Law has its Honours specialisations: test_law_matrix.py); and
Programme details › Batch is typed in numbers, "23-24" read as 2023-2024."""

import json

from test_workflow import login, make_department

LAW = [{"programme_code": "BALLBH", "degree": "UG",
        "programme_name": "Bachelor of Arts and Bachelor of Laws (Honours) - B.A. LL.B. (Hons.)"},
       {"programme_code": "LLMCLJ", "degree": "PG",
        "programme_name": "Master of Laws - LL.M. (with specialisation in Criminal Law and Criminal Justice)"}]


def _stage(client, code):
    page = client.get(f"/department/stage/prog_curriculum/{code}").get_data(as_text=True)
    stage = json.loads(page.split('id="stage-def" type="application/json">')[1].split("</script>")[0])
    data = json.loads(page.split('id="stage-data" type="application/json">')[1].split("</script>")[0])
    return stage, data


def _law(app, client, code="LAW", name="Department of Law", school="School of Law"):
    from app.db import get_db
    u, p = make_department(app, code, name, school)
    with app.app_context():
        get_db().departments.update_one({"dept_code": code}, {"$set": {"programmes_master": LAW}})
    login(client, u, p)


def test_normalise_batch_reads_a_short_form_and_refuses_letters():
    from app.schema import normalise_batch
    assert normalise_batch("23-24") == "2023-2024"
    assert normalise_batch("2023-24") == "2023-2024"
    assert normalise_batch("2026", 3) == "2026-2029" and normalise_batch("26", 5) == "2026-2031"
    assert normalise_batch("2026–2029") == "2026-2029"
    assert normalise_batch("abc", 3) == "" and normalise_batch("2024-2023") == ""


def test_a_law_ug_programme_has_ten_semesters_and_no_tracks(app, client):
    from app.schema import LAW_UG, is_law_ug
    assert is_law_ug(LAW[0]) and not is_law_ug(LAW[1])
    _law(app, client)
    stage, data = _stage(client, "BALLBH")
    struct = next(s for s in stage["sections"] if s["key"] == "semester_structure")
    sem = next(c for c in struct["columns"] if c["name"] == "semester")
    assert sem["max"] == 10 and sem["choices"][-1] == 10
    # No UGC with no track; its Honours specialisations on top, not needed
    assert stage.get("flow") is True and not stage.get("tracks")
    details = next(s for s in stage["sections"] if s["key"] == "details")
    names = {f["name"]: f for f in details["fields"]}
    assert "dse_tracks" not in names
    assert not names["minor_streams"].get("hidden") and not names["minor_streams"].get("required")
    # the batch runs five years
    assert data["details"]["batch"].endswith(str(int(data["details"]["batch"][:4]) + 5))
    # a semester 10 course passes
    row = {"semester": 10, "nep_category": "Major (Core)", "course_code": "LW1001", "course_title": "Moot Court",
           "l": 3, "t": 0, "p": 0, "e": 0, "credits": 3, "cia": 50, "ese": 50, "total_marks": 100}
    j = client.post("/department/api/prog_curriculum/BALLBH/validate",
                    json={"semester_structure": [row]}).get_json()
    assert not [i for i in j["issues"] if "Semester 10" in i["message"] or "semester" == i.get("field")], j["issues"]
    # the LL.M. is a PG programme as before
    pg, _ = _stage(client, "LLMCLJ")
    assert pg.get("level") == "PG"
    assert LAW_UG == "UG - 5 Year"


def test_allied_healthcare_has_no_top_dse(app, client):
    from app.schema import no_top_dse
    assert no_top_dse({"dept_name": "Department of Allied Healthcare and Sciences"})
    assert not no_top_dse({"dept_name": "Department of Civil Engineering", "school": "School of Engineering"})


def test_the_batch_is_saved_as_yyyy_yyyy(app, client):
    from app.db import get_db
    _law(app, client)
    client.post("/department/api/prog_curriculum/BALLBH/save", json={"details": {"batch": "23-28"}})
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": "LAW"})
    assert sub["programmes"]["BALLBH"]["prog_curriculum"]["data"]["details"]["batch"] == "2023-2028"
    client.post("/department/api/prog_curriculum/BALLBH/save", json={"details": {"batch": "2026"}})
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": "LAW"})
    assert sub["programmes"]["BALLBH"]["prog_curriculum"]["data"]["details"]["batch"] == "2026-2031"


def _allied(app, client):
    from app.db import get_db
    u, p = make_department(app, "AHS", "Department of Allied Healthcare and Sciences", "School of Allied Healthcare")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "AHS"}, {"$set": {"credit_rules": "flow", "programmes_master": [
            {"programme_code": "BSCMLT", "degree": "UG", "programme_name": "Bachelor of Science in Medical Laboratory"}]}})
    login(client, u, p)


def test_allied_dse_courses_have_no_stream(app, client):
    _allied(app, client)
    stage, _ = _stage(client, "BSCMLT")
    assert "law" not in stage
    assert stage["slots"]["no_stream"] is True and stage["slots"]["label"] == "DSE"
    minors = next(s for s in stage["sections"] if s["key"] == "minors")
    assert "minor_title" not in [c["name"] for c in minors["columns"]] and "buckets_from" not in minors
    # a DSE row's course with no stream passes the checks
    slot = {"semester": 5, "nep_category": "Discipline Specific Elective (DSE)", "slot_id": "s1", "l": 3, "t": 0, "p": 0, "e": 0, "credits": 3,
            "cia": 50, "ese": 50, "total_marks": 100}
    course = {"course_code": "LW5001", "course_title": "Cyber Law", "semester": 5, "credits": 3,
              "slot_id": "s1", "slot": "DSE 1", "minor_title": ""}
    j = client.post("/department/api/prog_curriculum/BSCMLT/validate",
                    json={"semester_structure": [slot], "minors": [course]}).get_json()
    bad = [i for i in j["issues"] if i.get("section") == "minors" and i.get("level") == "error"]
    assert not bad, bad
    # the slot is seen as having its course (no "has no courses yet")
    assert not [i for i in j["issues"] if "has no courses yet" in i["message"]], j["issues"]


def test_a_design_department_without_tracks_keeps_its_dse_streams(app, client):
    from app.db import get_db
    u, p = make_department(app, "DES", "Department of Design", "School of Design")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "DES"}, {"$set": {"credit_rules": "flow", "programmes_master": [
            {"programme_code": "BDESGN", "degree": "UG", "programme_name": "Bachelor of Design"}]}})
    login(client, u, p)
    stage, _ = _stage(client, "BDESGN")
    if stage.get("slots", {}).get("label") == "DSE":
        assert not stage["slots"].get("no_stream")
        minors = next(s for s in stage["sections"] if s["key"] == "minors")
        assert "minor_title" in [c["name"] for c in minors["columns"]]
