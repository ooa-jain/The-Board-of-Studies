"""Law only: the Curriculum as the School of Law's Course Matrix has it — one
DSE (the Honours specialisation, optional) with a course for each
specialisation, No Credit courses, any marks, and each course mapped to the POs. Optional and Honours rows, with their
courses in a pop-up, are in every batch of Law. Every other department is as it was."""

import io
import json

import pytest
from test_law import LAW, _stage
from test_workflow import login, make_department

GROUPED = {"programme_code": "LLMCOM", "degree": "PG", "programme_name":
           "Master of Laws - LL.M. with specialisation in 1. Criminal Law and Criminal Justice; 2. Intellectual property "
           "Law and Development; 3. Corporate and Commercial Law; 4. Constitutional Law and Administrative Law"}
SEC = "Skill Enhancement Courses (SEC)"
UG_NC, PG_NC = "Mandatory Non-Credit Course", "Mandatory Non-Credit"
UG_DSE, PG_DSE = "Discipline Specific Elective (DSE)", "Specialisation Elective"


@pytest.fixture
def law(app, client):
    from app.db import get_db
    u, p = make_department(app, "LAW", "Department of Law", "School of Law")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "LAW"}, {"$set": {"programmes_master": LAW + [GROUPED]}})
    login(client, u, p)
    return client


def _filled(name=GROUPED["programme_name"]):
    """The LL.M. as the sheet has it, its POs and PO mapping typed by the department, as the page saves it."""
    from app.law import _sheet, fill_data
    f = fill_data(name)
    f["po"] = [f"{p['t']}: {p['s']}" for p in _sheet()["po"]]
    maps = {c["code"]: dict(zip([p["k"] for p in _sheet()["po"]], c["po"])) for c in _sheet()["courses"]}
    f["courses"] = [{**c, "po_map": maps[c["code"]]} for c in f["courses"]]
    rows, kids, slots = [], [], {}
    for c in f["courses"]:
        base = {k: c[k] for k in ("semester", "l", "t", "p", "e", "credits", "cia", "ese")}
        if not c["dse"]:
            rows.append({**base, "nep_category": c["category"], "course_code": c["code"], "course_title": c["title"],
                         "po_map": c["po_map"]})
            continue
        if c["dse"] not in slots:
            slots[c["dse"]] = f"s{len(slots) + 1}"
            rows.append({**base, "nep_category": c["category"], "slot_id": slots[c["dse"]], "course_title": f"DSE {len(slots)}"})
        kids.append({"minor_title": c["spec"], "course_code": c["code"], "course_title": c["title"],
                     "semester": c["semester"], "credits": c["credits"], "slot_id": slots[c["dse"]], "po_map": c["po_map"]})
    return {"details": {"degree_level": "PG - 1 Year", "minor_streams": f["specs"], "batch": "2027-2028"},
            "profile": {"objective": "Train legal researchers\nServe justice", "course_specialisation": "LL.M.", "programme_outcomes": f["po"], "pso_na": True,
                        "duration_months": 12, "intake": 60, "eligibility": "LL.B. with 50% marks"},
            "semester_structure": rows, "minors": kids}


def _ug(rows, minors=(), **more):
    return {"details": {"batch": "2027-2032", **more},
            "profile": {"objective": "Train advocates\nServe justice", "course_specialisation": "B.A. LL.B.", "programme_outcomes": ["Know the law"], "pso_na": True,
                        "duration_months": 60, "intake": 60, "eligibility": "Pass in 10+2"},
            "semester_structure": list(rows), "minors": list(minors)}


def _row(**k):
    return {"semester": 1, "nep_category": "Major (Core)", "course_code": "LW101", "course_title": "Law of Contracts",
            "l": 3, "t": 1, "p": 0, "e": 0, "credits": 4, "cia": 50, "ese": 50, "po_map": {"PO1": "H"}, **k}


def _submit(client, code, data):
    j = client.post(f"/department/api/prog_curriculum/{code}/submit", json=data).get_json()
    return [i for i in j["issues"] if i["level"] == "error"], j


def _stored(app, code, key="prog_curriculum"):
    from app.db import get_db
    with app.app_context():
        return get_db().submissions.find_one({"dept_code": "LAW"})["programmes"][code][key]


# --- which department -------------------------------------------------------

def test_only_law_has_it():
    from app.law import applies, is_law
    assert is_law({"dept_name": "Department of Law"})
    for name in ("Department of Allied Healthcare and Sciences", "Department of Commerce", "Lawn Management",
                 "Department of Computer Science and Engineering", "Department of Design"):
        assert not is_law({"dept_name": name}), name
        assert not applies({"dept_name": name, "credit_rules": "flow"}, "PG - 2 Year")


@pytest.mark.parametrize("code,name,school,deg", [
    ("COM", "Department of Commerce", "School of Commerce", "PG"),
    ("AHS", "Department of Allied Healthcare and Sciences", "School of Allied Healthcare", "UG"),
    ("DES", "Department of Design", "School of Design", "UG")])
def test_other_departments_are_as_they_were(app, client, code, name, school, deg):
    from app.db import get_db
    u, p = make_department(app, code, name, school)
    with app.app_context():
        get_db().departments.update_one({"dept_code": code}, {"$set": {"programmes_master": [
            {"programme_code": code + "1", "degree": deg, "programme_name": "A programme"}]}})
    login(client, u, p)
    stage, _ = _stage(client, code + "1")
    assert "law" not in stage and "po_mapping" not in [s["key"] for s in stage["sections"]]
    cols = {c["name"]: c for s in stage["sections"] if s["key"] == "semester_structure" for c in s["columns"]}
    assert cols["cia"]["max"] == 100 and cols["cia"]["sums_with"] == "ese" and cols["total_marks"]["fixed_value"] == 100
    assert "No Credit" not in cols["nep_category"]["option_labels"].values()
    # 23 + 21 is still told to make 100
    j = client.post(f"/department/api/prog_curriculum/{code}1/validate", json={"semester_structure": [
        _row(nep_category="Generic Core" if deg == "PG" else "Major (Core)", cia=23, ese=21, total_marks=100)]}).get_json()
    assert [i for i in j["issues"] if "must total 100" in i["message"]], code


def test_law_s_earlier_batches_do_not_change(law):
    """The LL.M.'s old list, and Optional and Honours alone added to it."""
    from app.schema import LAW_CHOICE, PG_CATEGORIES
    for code, cats in (("LLMCOM", PG_CATEGORIES),):
        r = law.get(f"/department/stage/prog_syllabus_b2026/{code}?view=curriculum")
        assert r.status_code == 200, code
        stage = json.loads(r.get_data(as_text=True).split('id="stage-def" type="application/json">')[1].split("</script>")[0])
        assert "law" not in stage
        cols = {c["name"]: c for s in stage["sections"] if s["key"] == "batch_courses" for c in s["columns"]}
        assert [x for x in cols["nep_category"]["options"] if x not in LAW_CHOICE] == list(cats) and cols["cia"]["sums_with"] == "ese"


# --- the LL.M. as the sheet -------------------------------------------------

def test_the_llm_page_asks_what_the_sheet_has(law):
    stage, data = _stage(law, "LLMCOM")
    cols = {c["name"]: c for s in stage["sections"] if s["key"] == "semester_structure" for c in s["columns"]}
    cat = cols["nep_category"]
    assert [cat["option_labels"][o] for o in cat["options"]] == [
        "Core", "DSE — Honours specialisation", "Optional", "Honours", "SEC — Skill Enhancement Course", "Research Projects / Dissertation", "No Credit"]
    for k in ("cia", "ese"):
        assert "max" not in cols[k] and "sums_with" not in cols[k] and not cols[k]["required"]
    assert cols["total_marks"]["calc"] == "total" and "fixed_value" not in cols["total_marks"]
    keys = [s["key"] for s in stage["sections"]]
    assert keys.index("po_mapping") == keys.index("semester_structure") + 1
    assert stage["slots"]["label"] == "DSE" and data["details"]["degree_level"] == "PG - 1 Year"


def test_the_totals_are_the_sheet_s():
    from app.law import matrix
    m = matrix(_filled(), True)
    assert [s["credits"] for s in m["semesters"]] == [24, 18] and m["credits"] == 42      # a DSE counts once
    assert [(s["short"], s["credits"]) for s in m["specs"]] == [(x, 42) for x in ("Cl", "IP", "CC", "CA")]
    assert dict(m["po"]["counts"]) == {"High": [27, 7, 9, 16, 16, 5, 6], "Medium": [2, 22, 15, 10, 13, 19, 4],
                                       "Low": [0, 0, 5, 3, 0, 5, 19], "No mapping": [0] * 7}
    assert m["by_category"]["heads"] == ["Core", "DSE", "SEC", "Research / Dissertation"]


def test_one_specialisation_shows_only_its_own():
    from app.law import fill_data, programme_specs
    f = fill_data(LAW[1]["programme_name"])
    assert f["specs"] == ["Criminal Law and Criminal Justice"]
    assert {c["spec"] for c in f["courses"]} == {"", f["specs"][0]} and len(f["courses"]) == 11
    assert len(fill_data(GROUPED["programme_name"])["courses"]) == 29
    assert programme_specs("Master of Law (Constitutional Law and Administrative Law)") == ["CA"]


def test_the_filled_llm_submits_and_keeps_what_was_saved(app, law):
    data = _filled()
    errors, _ = _submit(law, "LLMCOM", data)
    assert not errors, errors
    kept = _stored(app, "LLMCOM")
    assert kept["status"] == "submitted"
    rows = kept["data"]["semester_structure"]
    assert [r["nep_category"] for r in rows] == [r["nep_category"] for r in data["semester_structure"]]
    assert SEC in [r["nep_category"] for r in rows]                          # not turned into Generic Core
    assert [r["total_marks"] for r in rows] == [100] * 9 + [150, 50]
    _, shown = _stage(law, "LLMCOM")
    assert [r["nep_category"] for r in shown["semester_structure"]] == [r["nep_category"] for r in rows]
    assert shown["minors"][0]["po_map"] == data["minors"][0]["po_map"]
    # its Syllabus lists every specialisation's course
    page = law.get("/department/stage/prog_syllabus/LLMCOM").get_data(as_text=True)
    assert "24LLCL101" in page and "DSE 1 · Criminal Law and Criminal Justice" in page.replace("\\u00b7", "·")


def test_a_chosen_length_stays_and_a_later_semester_makes_two_years():
    from app.workflow import curriculum_degree
    d = {"dept_name": "Department of Law"}
    assert curriculum_degree({}, "PG", d) == "PG - 1 Year"
    assert curriculum_degree({"details": {"degree_level": "PG - 2 Year"}}, "PG", d) == "PG - 2 Year"
    assert curriculum_degree({"semester_structure": [{"semester": 3}]}, "PG", d) == "PG - 2 Year"
    assert curriculum_degree({}, "PG", {"dept_name": "Department of Commerce"}) == "PG - 2 Year"


# --- marks, No Credit, the optional DSE --------------------------------------

@pytest.mark.parametrize("code,core,extra", [("BALLBH", "Major (Core)", {}), ("LLMCOM", "Generic Core", {})])
@pytest.mark.parametrize("ca,ese,total", [(23, 21, 44), (150, 0, 150), (0, 0, 0), ("", "", ""), (None, None, ""), (40, "", 40)])
def test_marks_are_any_number_or_none(app, law, code, core, extra, ca, ese, total):
    data = _ug([_row(nep_category=core, cia=ca, ese=ese, total_marks=100)])
    if code == "LLMCOM":
        data["details"]["degree_level"] = "PG - 1 Year"
    errors, _ = _submit(law, code, data)
    assert not errors, errors
    r = _stored(app, code)["data"]["semester_structure"][0]
    assert (r["cia"], r["ese"], r["total_marks"]) == (ca, ese, total)
    _, shown = _stage(law, code)
    assert (shown["semester_structure"][0]["cia"], shown["semester_structure"][0]["total_marks"]) == (ca, total)


def test_marks_below_nil_are_refused(law):
    errors, _ = _submit(law, "BALLBH", _ug([_row(cia=-1)]))
    assert [e for e in errors if e.get("field") == "cia"]


@pytest.mark.parametrize("code,nc,core", [("BALLBH", UG_NC, "Major (Core)"), ("LLMCOM", PG_NC, "Generic Core")])
def test_no_credit_stays_and_adds_nothing(app, law, code, nc, core):
    from app.law import matrix
    empty = dict(l="", t="", p="", e="", credits="", cia="", ese="", course_code="LW102", course_title="Moot Court")
    data = _ug([_row(nep_category=core), _row(nep_category=nc, **empty),
                _row(nep_category=nc, **{**empty, "l": 2, "course_code": "LW103", "course_title": "Yoga"})])
    if code == "LLMCOM":
        data["details"]["degree_level"] = "PG - 1 Year"
    errors, _ = _submit(law, code, data)
    assert not errors, errors
    kept = _stored(app, code)["data"]
    assert [r["nep_category"] for r in kept["semester_structure"]] == [core, nc, nc]
    assert [r["credits"] for r in kept["semester_structure"]] == [4, 0, 0]
    _, shown = _stage(law, code)
    assert shown["semester_structure"][1]["nep_category"] == nc
    m = matrix(kept, code == "LLMCOM")
    assert m["credits"] == 4 and m["by_category"]["total"]["no_credit"] == 2
    # a course with credits is still asked its hours
    errors, _ = _submit(law, code.replace("LLMCOM", "LLMCLJ").replace("BALLBH", "LLMCLJ"),
                        {**data, "details": {"degree_level": "PG - 1 Year", "batch": "2027-2028"},
                         "semester_structure": [_row(nep_category="Generic Core", l="")]})
    assert [e for e in errors if "enter L" in e["message"]]


@pytest.mark.parametrize("kids", [0, 1, 2])
def test_the_honours_specialisation_may_stay_empty(law, kids):
    slot = _row(nep_category=UG_DSE, course_code="", course_title="DSE 1", slot_id="s1", semester=7, po_map=None)
    names = ["Criminal Law", "Corporate Law"]
    minors = [{"minor_title": n, "course_code": f"LW70{i}", "course_title": f"Course {i}", "semester": 7, "credits": 4,
               "slot_id": "s1", "slot": "DSE 1", "po_map": {"PO1": "M"}} for i, n in enumerate(names[:kids])]
    errors, j = _submit(law, "BALLBH", _ug([_row(), slot], minors, minor_streams=names))
    assert not errors, errors
    assert not [i for i in j["issues"] if "no courses yet" in i["message"]]


def test_a_wrong_hours_split_is_a_note_in_the_llb(law):
    errors, j = _submit(law, "BALLBH", _ug([_row(l=1)]))
    assert not errors and [i for i in j["issues"] if "works out to 2 credits" in i["message"]]


# --- the PO mapping -----------------------------------------------------------

def test_the_po_mapping_is_asked_before_submitting(app, law):
    errors, _ = _submit(law, "BALLBH", _ug([_row(po_map={})]))
    assert [e for e in errors if "PO mapping" in e["message"] and e["section"] == "po_mapping"]
    assert _stored(app, "BALLBH")["status"] == "draft"


def test_a_submitted_curriculum_stays_and_asks_for_the_mapping(app, law):
    from app.db import get_db
    assert not _submit(law, "BALLBH", _ug([_row()]))[0]
    with app.app_context():
        get_db().submissions.update_one({"dept_code": "LAW"}, {"$unset": {
            "programmes.BALLBH.prog_curriculum.data.semester_structure.0.po_map": ""}, "$set": {
            "programmes.BALLBH.prog_curriculum.reopens": 3}})
    assert "Add the PO mapping" in law.get("/department/").get_data(as_text=True)
    page = law.get("/department/stage/prog_curriculum/BALLBH").get_data(as_text=True)
    assert "Add the PO mapping" in page and _stored(app, "BALLBH")["status"] == "submitted"
    # opened to add it, though the three times are used
    j = law.post("/department/api/prog_curriculum/BALLBH/reopen", json={}).get_json()
    assert j["ok"], j
    assert _stored(app, "BALLBH")["reopens"] == 3
    assert not _submit(law, "BALLBH", _ug([_row()]))[0]
    assert "Add the PO mapping" not in law.get("/department/").get_data(as_text=True)


# --- the documents --------------------------------------------------------------

def _words(data):
    from docx import Document
    d = Document(io.BytesIO(data))
    return "\n".join([p.text for p in d.paragraphs] + [" | ".join(c.text for c in r.cells) for t in d.tables for r in t.rows])


def test_the_report_word_and_excel_show_the_same(app, law):
    from openpyxl import load_workbook

    from app.db import get_db
    from app.docgen import curriculum_docx
    from app.exporter import _NoLinks, department_excel, submission_word
    from app.report import programme_context
    data = _filled()
    data["semester_structure"].append(_row(nep_category=PG_NC, course_code="LLNC1", course_title="Moot Court", l="", t="", p="",
                                           e="", credits="", cia="", ese="", po_map=data["semester_structure"][0]["po_map"]))
    assert not _submit(law, "LLMCOM", data)[0]
    with app.test_request_context():
        db = get_db()
        dept, year = db.departments.find_one({"dept_code": "LAW"}), db.submissions.find_one({"dept_code": "LAW"})["academic_year"]
        m = programme_context(db, dept, year, "LLMCOM", _NoLinks())["law"]
        word = _words(curriculum_docx(db, "LAW", year, "LLMCOM").getvalue())
        book = load_workbook(department_excel("LAW", year))
        report = _words(submission_word("LAW", year).getvalue())
    assert m["credits"] == 42 and m["specs"][0]["credits"] == 42
    cells = [str(c.value) for r in book["Programmes"].iter_rows() for c in r if c.value is not None]
    for text in ("Transnational Organized Crimes", "Criminal Law and Criminal Justice", "No Credit", "Moot Court", "Credits by specialisation", "Dissertation"):
        assert text in word and text in report and any(text in c for c in cells), text
    assert "SEMESTER II" in word and "PO7" in word and "PO7" in cells
    # the page the Office and the shared link open
    page = law.get("/department/programme/LLMCOM/report")
    assert page.status_code == 200


def test_the_office_s_report_shows_the_matrix(app, law):
    assert not _submit(law, "LLMCOM", _filled())[0]
    from flask import render_template

    from app.db import get_db
    from app.exporter import _NoLinks
    from app.report import programme_context
    with app.test_request_context():
        db = get_db()
        dept, year = db.departments.find_one({"dept_code": "LAW"}), db.submissions.find_one({"dept_code": "LAW"})["academic_year"]
        html = render_template("admin/_programme_body.html", **programme_context(db, dept, year, "LLMCOM", _NoLinks()))
    for text in ("Total — Semester II", "Credits by specialisation", "PO mapping of the courses", "26LLCA101"):
        assert text in html, text
    assert "Specialisation Electives — Annexure I" not in html


@pytest.mark.parametrize("code", ["LLMCOM", "BALLBH"])
def test_no_hours_or_check_columns_anywhere(app, law, code):
    """The Office took out Hrs / Week, Hrs / Sem and Check: page, report, Word and Excel."""
    from flask import render_template
    from openpyxl import load_workbook

    from app.db import get_db
    from app.docgen import curriculum_docx
    from app.exporter import _NoLinks, department_excel, submission_word
    from app.report import programme_context
    slot = _row(nep_category=UG_DSE, course_code="", course_title="DSE 1", slot_id="s1", po_map=None)
    kid = {"minor_title": "Criminal Law", "course_code": "LW701", "course_title": "Evidence", "semester": 1, "credits": 4,
           "slot_id": "s1", "slot": "DSE 1", "po_map": {"PO1": "M"}}
    data = _filled() if code == "LLMCOM" else _ug([_row(), slot], [kid], minor_streams=["Criminal Law"])
    assert not _submit(law, code, data)[0]
    stage, _ = _stage(law, code)
    cols = [c for s in stage["sections"] if s["key"] == "semester_structure" for c in s["columns"]]
    assert {"l", "t", "p", "e", "credits", "cia", "ese", "_spec"} <= {c["name"] for c in cols}
    assert ("total_marks" in {c["name"] for c in cols}) == (code == "LLMCOM")       # the B.A. LL.B. sheet has none
    with app.test_request_context():
        db = get_db()
        dept, year = db.departments.find_one({"dept_code": "LAW"}), db.submissions.find_one({"dept_code": "LAW"})["academic_year"]
        html = render_template("admin/_law_matrix.html", law=programme_context(db, dept, year, code, _NoLinks())["law"])
        sheet = load_workbook(department_excel("LAW", year))["Programmes"]
        shown = {"page": " | ".join(c["label"] for c in cols), "report": html,
                 "Word": _words(curriculum_docx(db, "LAW", year, code).getvalue()),
                 "department Word": _words(submission_word("LAW", year).getvalue()),
                 "Excel": " | ".join(str(c.value) for r in sheet.iter_rows() for c in r if c.value is not None)}
    for where, text in shown.items():
        assert "Credits" in text, where
        for gone in ("Hrs", "Check", "Notional"):
            assert gone not in text, (where, gone)


# --- Optional and Honours ------------------------------------------------------

def _pop(cat, sid, sem=1, **k):
    return _row(nep_category=cat, course_code="", course_title=f"{cat} 1", slot_id=sid, semester=sem, po_map=None, **k)


def _kid(sid, code, title, **k):
    return {"slot_id": sid, "course_code": code, "course_title": title, "semester": 1, "po_map": {"PO1": "M"}, **k}


def _with_choice(code, *kids, **row):
    data = _ug([_row(), _pop("Optional", "c1", **row), _pop("Honours", "c2", **row)])
    if code.startswith("LLM"):
        data["details"]["degree_level"] = "PG - 1 Year"
        data["semester_structure"][0]["nep_category"] = "Generic Core"
    data["choice_courses"] = list(kids)
    return data


KIDS = [_kid("c1", "LW201", "Media Law"), _kid("c1", "LW202", "Sports Law"), _kid("c2", "LW301", "Air and Space Law")]


def _cats(client, stage_key, code, section):
    html = client.get(f"/department/stage/{stage_key}/{code}?view=curriculum").get_data(as_text=True)
    stage = json.loads(html.split('id="stage-def" type="application/json">')[1].split("</script>")[0])
    data = json.loads(html.split('id="stage-data" type="application/json">')[1].split("</script>")[0])
    col = next(c for s in stage["sections"] if s["key"] == section for c in s["columns"] if c["name"] == "nep_category")
    return stage, data, col["options"]


@pytest.mark.parametrize("code", [p["programme_code"] for p in LAW + [GROUPED]])
def test_every_law_programme_and_batch_has_optional_and_honours(app, law, code):
    from app.db import get_db
    from app.workflow import programme_batches
    with app.app_context():
        prog = next(p for p in get_db().departments.find_one({"dept_code": "LAW"})["programmes_master"] if p["programme_code"] == code)
        keys = [b["key"] for b in programme_batches({**prog, "degree_level": "PG - 2 Year" if prog["degree"] == "PG" else "UG - Law"})]
    assert keys
    for key, section in [("prog_curriculum", "semester_structure")] + [(k, "batch_courses") for k in keys]:
        r = law.get(f"/department/stage/{key}/{code}?view=curriculum")
        if r.status_code != 200:
            continue                      # a batch this programme does not have
        stage, _, options = _cats(law, key, code, section)
        assert "Optional" in options and options.index("Honours") == options.index("Optional") + 1, (code, key)
        assert stage["choice"]["from"] == section and not stage["choice"]["hours"]
        assert "choice_courses" in [s["key"] for s in stage["sections"]]


@pytest.mark.parametrize("code", ["BALLBH", "LLMCLJ"])
def test_optional_and_honours_stay_as_chosen_and_count_once(app, law, code):
    from app.law import matrix
    errors, _ = _submit(law, code, _with_choice(code, *KIDS))
    assert not errors, errors
    kept = _stored(app, code)["data"]
    assert [r["nep_category"] for r in kept["semester_structure"]][1:] == ["Optional", "Honours"]
    assert [c["course_code"] for c in kept["choice_courses"]] == ["LW201", "LW202", "LW301"]
    _, shown, _ = _cats(law, "prog_curriculum", code, "semester_structure")
    assert [r["nep_category"] for r in shown["semester_structure"]][1:] == ["Optional", "Honours"]
    m = matrix(kept, code.startswith("LLM"))
    assert m["credits"] == 12 and m["by_category"]["heads"][1:] == ["Optional", "Honours"]
    assert m["by_category"]["total"]["values"] == [4, 4, 4]
    assert [(x["title"], [k["code"] for k in x["kids"]]) for x in m["semesters"][0]["lines"]][1:] == [
        ("Optional 1", ["LW201", "LW202"]), ("Honours 1", ["LW301"])]
    assert [r["code"] for r in m["po"]["rows"]] == ["LW101", "LW201", "LW202", "LW301"]


@pytest.mark.parametrize("code", ["BALLBH", "LLMCLJ"])
def test_optional_and_honours_may_stay_empty(law, code):
    errors, j = _submit(law, code, _with_choice(code, cia="", ese=""))
    assert not errors, errors
    assert not [i for i in j["issues"] if "no courses yet" in i["message"]]


def test_a_course_of_a_pop_up_needs_its_title_po_mapping_and_own_code(law):
    bad = [_kid("c1", "LW201", ""), _kid("c1", "LW201", "Sports Law"), _kid("c2", "LW301", "Air Law", po_map={})]
    said = " | ".join(e["message"] for e in _submit(law, "BALLBH", _with_choice("BALLBH", *bad))[0])
    assert "used twice" in said and "Course title" in said and "for LW301" in said


@pytest.mark.parametrize("code,core", [("BALLBH", "Major (Core)"), ("LLMCLJ", "Generic Core")])
def test_an_earlier_batch_keeps_optional_and_honours(app, law, code, core):
    from docx import Document
    from app.db import get_db
    from app.docgen import batch_curriculum_docx
    key = "prog_syllabus_b2026"
    rows = [_row(nep_category=core, semester=3, total_marks=100), _pop("Optional", "c1", 3, total_marks=100),
            _pop("Honours", "c2", 3, total_marks=100)]
    data = {"batch_courses": rows, "choice_courses": KIDS}
    j = law.post(f"/department/api/{key}/{code}/validate", json=data).get_json()
    assert not [i for i in j["issues"] if i["level"] == "error" and i.get("section") in ("batch_courses", "choice_courses")], j["issues"]
    # the marks rule of an earlier batch stays
    wrong = {**data, "batch_courses": [rows[0], {**rows[1], "cia": 20}]}
    j = law.post(f"/department/api/{key}/{code}/validate", json=wrong).get_json()
    assert [i for i in j["issues"] if "must total 100" in i["message"]]
    assert law.post(f"/department/api/{key}/{code}/save", json=data).status_code == 200
    _, shown, _ = _cats(law, key, code, "batch_courses")
    assert [r["nep_category"] for r in shown["batch_courses"]] == [core, "Optional", "Honours"]
    with app.app_context():
        db = get_db()
        sub = db.submissions.find_one({"dept_code": "LAW"})
        doc = Document(batch_curriculum_docx(db, "LAW", sub["academic_year"], code, key))
    text = "\n".join(c.text for t in doc.tables for r in t.rows for c in r.cells)
    for word in ("Optional 1", "Honours 1", "Media Law", "Sports Law", "Air and Space Law", "Optional", "Honours"):
        assert word in text, word


def test_each_optional_and_honours_course_has_a_syllabus_report_word_and_excel(app, law):
    from docx import Document
    from app.db import get_db
    from app.docgen import curriculum_docx
    from app.workflow import course_fill_source
    assert not _submit(law, "BALLBH", _with_choice("BALLBH", *KIDS))[0]
    with app.app_context():
        db = get_db()
        sub = db.submissions.find_one({"dept_code": "LAW"})
        fill = {c["course_code"]: c for c in course_fill_source(sub, "BALLBH")}
        doc = Document(curriculum_docx(db, "LAW", sub["academic_year"], "BALLBH"))
    assert set(fill) == {"LW101", "LW201", "LW202", "LW301"}
    assert fill["LW202"]["credits"] == 4 and fill["LW202"]["ltpe"] == "3-1-0-0" and fill["LW202"]["track"] == "Optional 1"
    with app.app_context():
        db = get_db()
        from flask import render_template
        from openpyxl import load_workbook
        from app.exporter import _NoLinks, department_excel, submission_word
        from app.report import programme_context
        dept, year = db.departments.find_one({"dept_code": "LAW"}), sub["academic_year"]
        with app.test_request_context():
            html = render_template("admin/_law_matrix.html", law=programme_context(db, dept, year, "BALLBH", _NoLinks())["law"])
        sheet = load_workbook(department_excel("LAW", year))["Programmes"]
        cells = [str(c) for r in sheet.iter_rows(values_only=True) for c in r if c is not None]
        report = _words(submission_word("LAW", year).getvalue())
    for word in ("Optional 1", "Honours 1", "Media Law", "Sports Law", "Air and Space Law"):
        assert word in html and word in cells and word in report, word
    text = "\n".join(c.text for t in doc.tables for r in t.rows for c in r.cells)
    for word in ("Optional 1 — choose one course", "Honours 1", "Sports Law", "Air and Space Law"):
        assert word in text, word


def test_nobody_else_has_optional_and_honours():
    from app.schema import course_category
    for flow in (False, True):
        assert course_category("Optional", flow=flow) == course_category("Honours", flow=flow) == "Major (Core)"
    assert course_category("Honours", pg=True) == "Generic Core"
    # an earlier batch of Law keeps only these two; its SEC and No Credit are read as before
    for pg in (False, True):
        assert course_category("Honours", pg=pg, law="earlier") == "Honours"
        assert course_category(SEC, pg=pg, law="earlier") == course_category(SEC, pg=pg)


# --- the LL.M. sheet's courses, filled in once for the department ---------------

LLMS = {"LLMCOM": 29, "LLMCLJ": 11, "LLMIPL": 11, "LLMCCL": 11, "LLMCAL": 11, "MLCLAL": 11}


@pytest.fixture
def all_llm(app, client):
    """The Department of Law with the programmes the University's list gives it."""
    from pathlib import Path

    from app.db import get_db
    listed = [{k: p[k] for k in ("programme_code", "programme_name", "degree")}
              for p in json.loads((Path(__file__).parents[1] / "app/data/programmes.json").read_text(encoding="utf-8"))
              if p.get("department") == "Department of Law"]
    u, p = make_department(app, "LAW", "Department of Law", "School of Law")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "LAW"}, {"$set": {"programmes_master": listed}})
    login(client, u, p)
    return client


def _fill(app):
    from app.db import get_db
    from app.law import fill_law
    with app.app_context():
        fill_law(get_db())


def _codes(data):
    return [r["course_code"] for r in data["semester_structure"] if r.get("course_code")] + [k["course_code"] for k in data["minors"]]


@pytest.mark.parametrize("code", LLMS)
def test_each_llm_has_the_sheet_s_courses_and_no_po(app, all_llm, code):
    from app.law import _sheet, matrix, po_columns
    _fill(app)
    st = _stored(app, code)
    data, sheet = st["data"], {c["code"]: c for c in _sheet()["courses"]}
    assert st["status"] == "draft" and len(set(_codes(data))) == len(_codes(data)) == LLMS[code]
    slots = {r["slot_id"]: r for r in data["semester_structure"] if r.get("slot_id")}
    assert [r["course_title"] for r in slots.values()] == [f"DSE {n}" for n in range(1, 7)]
    for r in data["semester_structure"] + data["minors"]:
        if not r.get("course_code"):
            continue
        c, row = sheet[r["course_code"]], slots.get(r.get("slot_id"), r)
        assert r["course_title"] == c["title"] and r["semester"] == c["sem"]
        assert [row[k] for k in ("l", "t", "p", "e", "credits", "cia", "ese")] == [c[k] for k in ("l", "t", "p", "e", "cr", "ca", "ese")]
    m = matrix(data, True)
    assert [s["credits"] for s in m["semesters"]] == [24, 18] and {s["credits"] for s in m["specs"]} == {42}
    # the POs and their mapping are the department's to fill
    assert not po_columns(data) and not [r for r in data["semester_structure"] + data["minors"] if r.get("po_map")]
    _, shown = _stage(all_llm, code)
    assert _codes(shown) == _codes(data)


def test_a_filled_page_opens_with_the_same_details_as_an_empty_one(app, all_llm):
    _, before = _stage(all_llm, "LLMCLJ")
    _fill(app)
    _, after = _stage(all_llm, "LLMCLJ")
    drop = lambda d: {k: v for k, v in d["details"].items() if k != "minor_streams" and v not in ("", None, [])}
    assert drop(before) == drop(after) and after["details"]["degree_level"] == "PG - 1 Year"
    assert after["profile"] == before["profile"]


def test_the_filled_llm_submits_once_law_fills_its_pos(app, all_llm):
    _fill(app)
    data = {**_stored(app, "LLMCLJ")["data"], "profile": _filled()["profile"]}
    data["details"] = {**data["details"], "batch": "2027-2028"}
    errors, _ = _submit(all_llm, "LLMCLJ", data)
    assert len([e for e in errors if "PO mapping" in e["message"]]) == len(errors) == 11
    for r in data["semester_structure"] + data["minors"]:
        if r.get("course_code"):
            r["po_map"] = {f"PO{i}": "M" for i in range(1, 8)}
    assert not _submit(all_llm, "LLMCLJ", data)[0]


def test_what_law_typed_stays_and_nothing_comes_twice(app, all_llm):
    typed = {"details": {"minor_streams": ["Criminal Law and Criminal Justice"]}, "profile": {"programme_outcomes": ["Our own PO"]},
             "choice_courses": [{"slot_id": "c1", "course_code": "24LLCL203", "course_title": "Crime"}],
             "minors": [{"minor_title": "Criminal Law and Criminal Justice", "course_code": "OWN1", "course_title": "Our course", "slot_id": "s1"}],
             "semester_structure": [
                 {"semester": 1, "nep_category": "Generic Core", "course_code": "24LLMC101", "course_title": "Our title", "credits": 5, "po_map": {"PO1": "H"}},
                 {"semester": 1, "nep_category": PG_DSE, "course_title": "DSE 1", "slot_id": "s1", "l": 4},
                 {"semester": 2, "nep_category": "Optional", "course_title": "Optional 1", "slot_id": "c1"}]}
    assert all_llm.post("/department/api/prog_curriculum/LLMCOM/save", json=typed).status_code == 200
    _fill(app)
    data = _stored(app, "LLMCOM")["data"]
    first = data["semester_structure"][0]
    assert (first["course_title"], first["credits"], first["cia"], first["l"], first["po_map"]) == ("Our title", 5, 50, 2, {"PO1": "H"})
    dse = data["semester_structure"][1]
    assert dse["l"] == 4 and dse["t"] == 1 and dse["slot_id"] == "s1"
    mine = [k["course_code"] for k in data["minors"] if k["slot_id"] == "s1"]
    assert mine == ["OWN1", "24LLIP101", "24LLCC101", "26LLCA101"]                     # its own criminal law course stays
    assert "24LLCL203" not in _codes(data) and _codes(data).count("24LLMC101") == 1
    assert data["profile"]["programme_outcomes"] == ["Our own PO"]
    assert data["choice_courses"] == typed["choice_courses"]
    from app.db import get_db
    with app.app_context():                                                              # and a copy of what was there
        kept = get_db().law_fill_backup.find_one({"_id": "LAW:LLMCOM"})["state"]["data"]
    assert len(kept["semester_structure"]) == 3 and len(kept["minors"]) == 1


def test_it_is_done_once_and_a_course_taken_out_stays_out(app, all_llm):
    _fill(app)
    data = _stored(app, "LLMCLJ")["data"]
    data["semester_structure"] = data["semester_structure"][1:]
    all_llm.post("/department/api/prog_curriculum/LLMCLJ/save", json=data)
    _fill(app)
    assert "24LLMC101" not in _codes(_stored(app, "LLMCLJ")["data"])


def test_filling_leaves_submitted_pages_other_llbs_and_other_departments(app, all_llm):
    from app.db import get_db
    from app.law import fill_law
    from app.workflow import get_or_create_submission
    make_department(app, "AHS", "Department of Allied Healthcare and Sciences", "School of Allied Healthcare")
    own = {"semester_structure": [_row(nep_category="Generic Core")]}
    with app.app_context():
        d = get_db()
        d.departments.update_one({"dept_code": "AHS"}, {"$set": {"programmes_master": [
            {"programme_code": "AHSM", "degree": "PG", "programme_name": "Master of Laws - LL.M."}]}})
        year = d.settings.find_one({"_id": "app"})["academic_year"]
        for code in ("LAW", "AHS"):
            get_or_create_submission(code, year)
        for page in ("LLMCOM.prog_curriculum", "BALLBH.prog_curriculum", "BALLBH.prog_syllabus_b2026"):
            d.submissions.update_one({"dept_code": "LAW"}, {"$set": {f"programmes.{page}": {"status": "submitted", "data": own}}})
        fill_law(d)
        law, ahs = d.submissions.find_one({"dept_code": "LAW"}), d.submissions.find_one({"dept_code": "AHS"})
    assert law["programmes"]["LLMCOM"]["prog_curriculum"] == {"status": "submitted", "data": own}
    ug = law["programmes"].pop("BALLBH")
    assert ug["prog_curriculum"] == ug["prog_syllabus_b2026"] == {"status": "submitted", "data": own}
    assert set(law["programmes"]) == set(LLMS) and not ahs.get("programmes")             # B.B.A. LL.B. and LL.B. too
    assert all(set(p) == {"prog_curriculum"} for p in law["programmes"].values())        # no earlier batch of an LL.M.


# --- the LL.B.s: the B.A. LL.B. Course Matrix ----------------------------------

UGS = {"BALLBH": "Core (BA)", "BBALLB": "Core (BBA)", "LLBHON": None}
UG_PAGES = [("prog_curriculum", "semester_structure"), ("prog_syllabus_b2026", "batch_courses"), ("prog_syllabus_b2025", "batch_courses")]
AEC = "Ability Enhancement Courses (AEC)"
NC_TYPE = "Non Credit (C.C)"


def _names(stage, section):
    return next([c["name"] for c in s["columns"]] for s in stage["sections"] if s["key"] == section)


@pytest.mark.parametrize("key,section", UG_PAGES)
@pytest.mark.parametrize("code", UGS)
def test_every_llb_and_batch_has_the_sheet_s_structure(all_llm, code, key, section):
    stage, _, options = _cats(all_llm, key, code, section)
    col = next(c for s in stage["sections"] if s["key"] == section for c in s["columns"] if c["name"] == "nep_category")
    assert [col["option_labels"][o] for o in options] == ["Core (Law)", *([UGS[code]] if UGS[code] else []),
                                                          "AEC", "SEC", "Internship", "Clinical", "Optional", "Honours", "No Credit"]
    cols = _names(stage, section)
    assert cols[:12] == ["course_code", "course_title", "nep_category", "course_type", "semester", "cia", "ese",
                         "l", "t", "p", "e", "credits"]
    assert "_spec" not in cols and ("total_marks" in cols) == (key != "prog_curriculum")
    # no DSE or Minor annexure, and a stream for the Honours courses
    assert "minors" not in [s["key"] for s in stage["sections"]] and "slots" not in stage
    assert stage["choice"]["streams_for"] == "Honours" and [x[0] for x in stage["choice"]["streams"]] == [
        "IPR", "Public / Constitutional Law", "Criminal Law", "Corporate / Business Law"]
    assert "stream" in _names(stage, "choice_courses")
    assert bool((stage.get("law") or {}).get("fill")) == (code == "BALLBH" and key == "prog_curriculum")


def test_the_llm_has_no_course_type_or_stream(all_llm):
    for key, section in UG_PAGES[:2]:
        stage, _, options = _cats(all_llm, key, "LLMCLJ", section)
        assert "course_type" not in _names(stage, section) and "streams" not in stage["choice"] and "Core (BA)" not in options


@pytest.mark.parametrize("key,section", UG_PAGES[:2])
def test_what_an_llb_saved_before_stays(app, all_llm, key, section):
    """A category that is not on the sheet, and a DSE (or an earlier batch's Minor) with its courses."""
    sem, current = (1, True) if key == "prog_curriculum" else (3, False)
    old, slot = ("Basic Science Course (BSC)", UG_DSE) if current else ("Value Added Courses (VAC)", "Minor Stream")
    data = {section: [_row(semester=sem, nep_category=old), _row(semester=sem, nep_category=slot, course_code="", course_title="", slot_id="s1")],
            "minors": [{"slot_id": "s1", "course_code": "LW9", "course_title": "Evidence", "minor_title": "Criminal Law", "semester": sem, "credits": 4}]}
    assert all_llm.post(f"/department/api/{key}/BALLBH/save", json=data).status_code == 200
    stage, shown, options = _cats(all_llm, key, "BALLBH", section)
    assert [r["nep_category"] for r in shown[section]] == [old, slot] and {old, slot} <= set(options)
    assert stage["slots"]["category"] == slot and "minors" in [s["key"] for s in stage["sections"]]
    j = all_llm.post(f"/department/api/{key}/BALLBH/validate", json=data).get_json()
    assert not [i for i in j["issues"] if i.get("field") == "nep_category"]


@pytest.mark.parametrize("key,section", UG_PAGES[:2])
def test_core_ba_course_type_and_stream_stay_as_chosen(app, all_llm, key, section):
    sem = 1 if key == "prog_curriculum" else 3
    rows = [_row(semester=sem, nep_category="Core (BA)", course_type="Theory"),
            _row(semester=sem, nep_category=SEC, course_type=NC_TYPE, course_code="LW102", course_title="IT for Lawyers", l="", t="", p="",
                 e="", credits=4, cia="", ese=""),
            _row(semester=sem, nep_category=UG_NC, course_code="LW103", course_title="Kannada", l="", t="", p="", e="", credits="", cia="", ese=""),
            _pop("Honours", "c1", sem, course_type="Theory")]
    data = {section: rows, "choice_courses": [_kid("c1", "LW201", "Space Law", stream="IPR"), _kid("c1", "LW202", "Air Law", stream="Our stream")]}
    j = all_llm.post(f"/department/api/{key}/BALLBH/validate", json=data).get_json()
    # no hours, credits or marks are asked of a course that carries no credits
    assert not [i for i in j["issues"] if i["level"] == "error" and i.get("section") in (section, "choice_courses")
                and i.get("field") != "total_marks"], j["issues"]
    all_llm.post(f"/department/api/{key}/BALLBH/save", json=data)
    _, shown, _ = _cats(all_llm, key, "BALLBH", section)
    assert [(r["nep_category"], r.get("course_type")) for r in shown[section]] == [
        ("Core (BA)", "Theory"), (SEC, NC_TYPE), (UG_NC, None), ("Honours", "Theory")]
    assert [r["credits"] for r in shown[section]] == [4, 0, 0, 4]
    assert [c["stream"] for c in shown["choice_courses"]] == ["IPR", "Our stream"]


def test_the_credits_are_the_sheet_s_credit_summary(app, all_llm):
    from app.law import _sheet_ug, matrix
    _fill(app)
    data = _stored(app, "BALLBH")["data"]
    m = matrix(data, False)
    assert [s["credits"] for s in m["semesters"]] == [24, 26, 24, 24, 24, 28, 28, 24, 24, 24] and m["credits"] == 250
    c = m["by_category"]
    assert c["heads"] == ["Core (Law)", "Core (BA)", "AEC", "SEC", "Internship", "Optional", "Honours"]
    assert list(zip(c["total"]["counts"], c["total"]["values"])) == [
        (28, 112), (12, 48), (4, 10), (7, 20), (1, 4), (6, 24), (8, 32)] and c["total"]["courses"] == 66
    assert [x["courses"] for x in c["rows"]] == [8, 8, 6, 6, 6, 7, 7, 6, 6, 6]
    # every course as the sheet has it, each Honours course with its stream; no PO
    sheet = {x["code"]: x for x in _sheet_ug()["courses"]}
    slots = {r["slot_id"]: r for r in data["semester_structure"] if r.get("slot_id")}
    seen = [r for r in data["semester_structure"] + data["choice_courses"] if r.get("course_code")]
    assert sorted(r["course_code"] for r in seen) == sorted(sheet) and len(slots) == 14
    for r in seen:
        x, row = sheet[r["course_code"]], slots.get(r.get("slot_id"), r)
        assert r["course_title"] == x["title"] and r["semester"] == x["sem"] and (r.get("stream") or "") == x["stream"]
        assert [row[k] for k in ("course_type", "l", "t", "p", "e", "credits", "cia", "ese")] == [
            x[k] for k in ("type", "l", "t", "p", "e", "cr", "ca", "ese")]
        assert not r.get("po_map")
    assert not (data.get("profile") or {}).get("programme_outcomes")


def test_each_earlier_batch_has_its_own_semesters(app, all_llm):
    _fill(app)
    for key, sems, n, pops in (("prog_syllabus_b2026", {3, 4}, 12, []), ("prog_syllabus_b2025", {5, 6}, 13, ["Optional 1", "Honours 1", "Honours 2", "Optional 2"])):
        data = _stored(app, "BALLBH", key)["data"]
        assert {r["semester"] for r in data["batch_courses"]} == sems and len(data["batch_courses"]) == n
        assert [r["course_title"] for r in data["batch_courses"] if r.get("slot_id")] == pops
        assert "semester_structure" not in data
        j = all_llm.post(f"/department/api/{key}/BALLBH/validate", json=data).get_json()
        assert not [i for i in j["issues"] if i["level"] == "error" and i.get("section") in ("batch_courses", "choice_courses")], j["issues"]


def test_the_filled_llb_opens_as_an_empty_one_and_submits_once_its_pos_are_filled(app, all_llm):
    _, before = _stage(all_llm, "BALLBH")
    _fill(app)
    _, after = _stage(all_llm, "BALLBH")
    assert after["details"] == before["details"] and after["profile"] == before["profile"]
    data = {**after, "profile": _ug([])["profile"]}
    errors, _ = _submit(all_llm, "BALLBH", data)
    assert len([e for e in errors if "PO mapping" in e["message"]]) == len(errors) == 96, errors[:3]
    for r in data["semester_structure"] + data["choice_courses"]:
        if r.get("course_code"):
            r["po_map"] = {"PO1": "H"}
    assert not _submit(all_llm, "BALLBH", data)[0]


def test_what_the_llb_typed_stays_and_nothing_comes_twice(app, all_llm):
    typed = {"semester_structure": [
                 _row(course_code="25ulaw304", course_title="Our title", semester=3, credits=5, cia="", ese="", po_map={"PO1": "H"}),
                 _row(course_code="OWN2", course_title="Mind Management  and Human Values", semester=1, nep_category=SEC),
                 _row(course_code="OWN3", course_title="Administrative Law", semester=9),
                 _row(course_code="25ULAW506B", course_title="Law and Medicine", semester=5, nep_category=SEC),
                 _pop("Honours", "c1", 6, course_type="Practical")],
             "choice_courses": [_kid("c1", "OWN1", "Our IPR course", stream="IPR")]}
    assert all_llm.post("/department/api/prog_curriculum/BALLBH/save", json=typed).status_code == 200
    _fill(app)
    data = _stored(app, "BALLBH")["data"]
    first, codes = data["semester_structure"][0], [r["course_code"] for r in data["semester_structure"] + data["choice_courses"] if r["course_code"]]
    assert (first["course_title"], first["credits"], first["cia"], first["course_type"], first["po_map"]) == ("Our title", 5, 50, "Theory", {"PO1": "H"})
    assert "25ULAW304" not in codes and "25ULAW603" not in codes and codes.count("25ULAW506B") == 1
    assert "26MMHV1VE" not in codes and "26MMHV2VE" in codes                     # one title, a course in each semester
    pop = data["semester_structure"][4]
    assert pop["slot_id"] == "c1" and pop["course_type"] == "Practical" and pop["course_title"] == "Honours 1"
    assert [c["course_code"] for c in data["choice_courses"] if c["slot_id"] == "c1"] == ["OWN1", "25ULAW604B", "25ULAW604C", "25ULAW604D"]
    _fill(app)
    assert _stored(app, "BALLBH")["data"] == data                               # done once


def test_the_llb_s_report_word_and_excel_have_the_sheet_s_columns(app, all_llm):
    from flask import render_template
    from openpyxl import load_workbook

    from app.db import get_db
    from app.docgen import batch_curriculum_docx, curriculum_docx
    from app.exporter import _NoLinks, department_excel, submission_word
    from app.report import programme_context
    _fill(app)
    with app.test_request_context():
        db = get_db()
        dept, year = db.departments.find_one({"dept_code": "LAW"}), db.submissions.find_one({"dept_code": "LAW"})["academic_year"]
        html = render_template("admin/_law_matrix.html", law=programme_context(db, dept, year, "BALLBH", _NoLinks())["law"])
        sheet = load_workbook(department_excel("LAW", year))["Programmes"]
        shown = {"report": html, "Word": _words(curriculum_docx(db, "LAW", year, "BALLBH").getvalue()),
                 "department Word": _words(submission_word("LAW", year).getvalue()),
                 "Excel": " | ".join(str(c.value) for r in sheet.iter_rows() for c in r if c.value is not None)}
        early = _words(batch_curriculum_docx(db, "LAW", year, "BALLBH", "prog_syllabus_b2025").getvalue())
    for where, text in shown.items():
        for word in ("Core (BA)", "Core (Law)", "Internship", NC_TYPE, "Clinical", "Honours 8", "Optional 6", "Corporate / Business Law", "250"):
            assert word in text, (where, word)
    for word in ("SEMESTER VI", "Core (BA)", "Honours 2", "COPYRIGHT", "Criminal Law", "28"):
        assert word in early, word
    assert "SPACE LAW" in early and "MARITIME LAW" not in early


def test_nobody_else_keeps_core_ba():
    from app.schema import course_category
    assert course_category("Core (BA)") == "Major (Core)" and course_category("Core (BA)", pg=True, law=True) == "Generic Core"
    for law in (True, "earlier"):
        assert course_category("Core (BA)", law=law) == "Core (BA)" and course_category(UG_NC, law=law) == UG_NC


@pytest.mark.parametrize("key,section", UG_PAGES)
def test_clinical_stays_as_chosen_and_counts(app, all_llm, key, section):
    from app.law import matrix
    sem = {"prog_curriculum": 7, "prog_syllabus_b2026": 3, "prog_syllabus_b2025": 5}[key]
    data = {section: [_row(semester=sem, nep_category="Clinical", course_type="Clinical", course_code="LW707", course_title="ADR")]}
    j = all_llm.post(f"/department/api/{key}/LLBHON/validate", json=data).get_json()
    assert not [i for i in j["issues"] if i.get("field") == "nep_category"], j["issues"]
    all_llm.post(f"/department/api/{key}/LLBHON/save", json=data)
    _, shown, _ = _cats(all_llm, key, "LLBHON", section)
    assert (shown[section][0]["nep_category"], shown[section][0]["credits"]) == ("Clinical", 4)
    c = matrix({"semester_structure": shown[section]}, False)["by_category"]
    assert c["heads"] == ["Clinical"] and c["total"]["values"] == [4]
    from app.db import get_db
    from app.docgen import batch_curriculum_docx, curriculum_docx
    with app.test_request_context():
        db = get_db()
        year = db.submissions.find_one({"dept_code": "LAW"})["academic_year"]
        word = curriculum_docx(db, "LAW", year, "LLBHON") if key == "prog_curriculum" else batch_curriculum_docx(db, "LAW", year, "LLBHON", key)
    assert "LW707 | ADR | Clinical | Clinical" in _words(word.getvalue())


def test_clinical_submits_and_is_law_s_llb_alone(app, all_llm):
    from app.schema import course_category
    row = _row(nep_category="Clinical", course_type="Clinical")
    assert not _submit(all_llm, "BALLBH", _ug([row]))[0]
    assert _stored(app, "BALLBH")["data"]["semester_structure"][0]["nep_category"] == "Clinical"
    assert "Clinical" not in _cats(all_llm, "prog_curriculum", "LLMCLJ", "semester_structure")[2]
    assert course_category("Clinical") != "Clinical" and course_category("Clinical", pg=True, law=True) != "Clinical"


@pytest.mark.parametrize("rule", [{"credit_rules": "ugc"}, {"credit_rules": "ugc", "track_mode": "ugc_tracks"},
                                  {"credit_rules": "flow", "track_mode": "flow"}, {"honours": "no"}])
def test_the_llb_form_shows_whatever_the_office_s_rule(app, all_llm, rule):
    from app.db import get_db
    from app.schema import track_mode
    before = [_stage(all_llm, c, )[0]["sections"] for c in UGS]
    with app.app_context():
        get_db().departments.update_one({"dept_code": "LAW"}, {"$set": rule})
        assert "track_mode" not in rule or rule["track_mode"] == "flow" or \
            track_mode(get_db().departments.find_one({"dept_code": "LAW"})) == rule["track_mode"]      # the Office's choice shows as chosen
    assert [_stage(all_llm, c)[0]["sections"] for c in UGS] == before
    _fill(app)
    data = _stored(app, "BALLBH")["data"]
    assert len(data["semester_structure"]) == 66 and "batch_courses" in _stored(app, "BALLBH", "prog_syllabus_b2026")["data"]
    shown = {**_stage(all_llm, "BALLBH")[1], "profile": _ug([])["profile"]}
    assert {"Optional", "Honours", "Core (BA)"} <= {r["nep_category"] for r in shown["semester_structure"]}
    for r in shown["semester_structure"] + shown["choice_courses"]:
        if r.get("course_code"):
            r["po_map"] = {"PO1": "H"}
    assert not _submit(all_llm, "BALLBH", shown)[0]


def test_another_department_on_ugc_is_as_before():
    from app.schema import is_flow, track_mode
    for name in ("Department of Commerce", "Department of Allied Healthcare and Sciences"):
        d = {"dept_name": name, "credit_rules": "ugc"}
        assert not is_flow(d) and track_mode(d, {"programme_name": "Bachelor of Commerce"}) == "ugc"
