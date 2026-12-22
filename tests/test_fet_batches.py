"""An Engineering (FET) programme's earlier batches take the same course
categories as its current batch (CC, PCC, BSC, ESC, DSE …), and a category
saved there stays as chosen. Other departments are as they were. And
RULES.md, the list of mistakes found, names tests that exist."""

import io
import json
import re
from pathlib import Path

import pytest
from test_workflow import login, make_department

ROOT = Path(__file__).parent.parent
FET = {"faculty": "Faculty of Engineering and Technology", "school": "School of Engineering and Technology"}
PCC, BSC = "Programme Core Course (PCC)", "Basic Science Course (BSC)"
DSE = "Discipline Specific Elective (DSE)"
BATCHES = ("prog_syllabus_b2023", "prog_syllabus_b2024", "prog_syllabus_b2025")


def _dept(app, client, **fields):
    from app.db import get_db
    u, p = make_department(app, "COM", "Department of Commerce", "School of Commerce")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "COM"}, {"$set": fields})
        get_db().settings.update_one({"_id": "app"}, {"$set": {
            "current_batch": "2026-2027", "existing_batches": ["2024-2025", "2025-2026"],
            "batch_semesters": {"2024": [5, 6], "2025": [3, 4]}}}, upsert=True)
    login(client, u, p)


def _open(client, key):
    r = client.get(f"/department/stage/{key}/BCMREG")
    assert r.status_code == 200, key
    page = r.get_data(as_text=True)

    def read(i):
        return json.loads(page.split(f'id="{i}" type="application/json">')[1].split("</script>")[0])
    return read("stage-def"), read("stage-data")


def _category(stage, section):
    sec = next(s for s in stage["sections"] if s["key"] == section)
    return next(c for c in sec["columns"] if c["name"] == "nep_category")


def _row(sem, cat, code, title, **more):
    return {"semester": sem, "nep_category": cat, "course_code": code, "course_title": title,
            "l": 3, "t": 1, "p": 0, "e": 0, "credits": 4, "cia": 40, "ese": 60, "total_marks": 100, **more}


@pytest.mark.parametrize("mode", ["flow", "flow_plain"])
def test_every_fet_batch_offers_the_current_batch_s_categories(app, client, mode):
    _dept(app, client, **FET, track_mode=mode)
    now = _category(_open(client, "prog_curriculum")[0], "semester_structure")
    assert PCC in now["options"] and "Minor Stream" not in now["options"]
    for key in BATCHES:
        cat = _category(_open(client, key)[0], "batch_courses")
        assert cat["options"] == now["options"] and cat["option_labels"] == now["option_labels"], key


def test_a_fet_batch_added_later_has_them_too(app, client):
    from app.db import get_db
    _dept(app, client, **FET)
    with app.app_context():
        get_db().settings.update_one({"_id": "app"}, {"$set": {
            "current_batch": "2027-2028", "existing_batches": ["2025-2026", "2026-2027"]}})
    now = _category(_open(client, "prog_curriculum")[0], "semester_structure")
    assert _category(_open(client, "prog_syllabus_b2026")[0], "batch_courses")["options"] == now["options"]


def test_a_category_saved_on_a_fet_batch_stays_as_chosen(app, client):
    from docx import Document

    from app.db import get_db
    from app.docgen import batch_curriculum_docx
    _dept(app, client, **FET)
    key = "prog_syllabus_b2024"
    data = {"batch_courses": [_row(5, PCC, "24PC501", "Signals"), _row(5, BSC, "24BS501", "Physics")]}
    api = f"/department/api/{key}/BCMREG"

    def saved():
        with app.app_context():
            rec = get_db().submissions.find_one({"dept_code": "COM"})["programmes"]["BCMREG"][key]["data"]
        return [r["nep_category"] for r in rec["batch_courses"]]

    client.post(f"{api}/save", json=data)
    assert [r["nep_category"] for r in _open(client, key)[1]["batch_courses"]] == [PCC, BSC]       # opened
    issues = client.post(f"{api}/validate", json=data).get_json()["issues"]                         # checked
    assert not [i for i in issues if i.get("section") == "batch_courses" and "choices" in i["message"]], issues
    client.post(f"{api}/submit", json=data)                                                         # submitted
    assert saved() == [PCC, BSC]
    with app.app_context():                                                                         # downloaded
        doc = Document(io.BytesIO(batch_curriculum_docx(
            get_db(), "COM", app.config["ACADEMIC_YEAR"], "BCMREG", key).read()))
    cells = {c.text.strip() for t in doc.tables for row in t.rows for c in row.cells}
    assert {"PCC", "BSC", "Category"} <= cells and "Major / Minor" not in cells


def test_a_fet_batch_with_no_track_has_dse_buckets(app, client):
    _dept(app, client, **FET, track_mode="flow_plain")
    stage, _ = _open(client, "prog_syllabus_b2025")
    assert stage["slots"]["category"] == DSE and stage["slots"]["label"] == "DSE"
    annex = next(s for s in stage["sections"] if s["key"] == "minors")
    assert annex["title"].startswith("DSE — Annexure I")
    row = _row(3, DSE, "", "DSE 1", slot_id="d1")
    api = "/department/api/prog_syllabus_b2025/BCMREG/validate"
    j = client.post(api, json={"batch_courses": [row], "minors": []}).get_json()
    assert any("DSE 1" in i["message"] and "no courses yet" in i["message"] for i in j["issues"])
    j = client.post(api, json={"batch_courses": [row], "minors": [
        {"slot_id": "d1", "slot": "DSE 1", "minor_title": "VLSI", "semester": 3, "course_code": "25DS301",
         "course_title": "Chip Design", "credits": 4}]}).get_json()
    assert not any("no courses yet" in i["message"] for i in j["issues"])


@pytest.mark.parametrize("fields", [
    {**FET, "credit_rules": "ugc"},                       # an FET department the Office put on UGC
    {"school": "School of Law"},
    {"school": "School of Design, Media and Creative Arts"},
    {"school": "School of Commerce"}])
def test_other_departments_earlier_batches_are_as_they_were(app, client, fields):
    from app.schema import CATEGORY_LABELS, NEP_CATEGORIES
    _dept(app, client, **fields)
    cat = _category(_open(client, "prog_syllabus_b2024")[0], "batch_courses")
    assert cat["options"] == NEP_CATEGORIES and cat["option_labels"] == CATEGORY_LABELS


def test_a_fet_pg_programme_keeps_the_pg_categories():
    from app.schema import batch_flow
    dept = {**FET, "dept_name": "Electronics"}
    assert batch_flow(dept, "UG - 4 Year (Honours with Research)") and batch_flow(dept, None)
    assert not batch_flow(dept, "PG - 2 Year")


def test_rules_md_is_read_first_and_names_tests_that_exist():
    rules = (ROOT / "RULES.md").read_text(encoding="utf-8")
    assert "@RULES.md" in (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    named = re.findall(r"`(test_\w+\.py)::(test_\w+)`", rules)
    assert len(named) >= 8
    for file, test in named:
        path = ROOT / "tests" / file
        assert path.exists() and f"def {test}(" in path.read_text(encoding="utf-8"), f"{file}::{test}"
