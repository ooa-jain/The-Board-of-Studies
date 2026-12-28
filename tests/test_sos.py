"""The School of Sciences' own Curriculum (app/sos.py): tracks and streams in
the current batch only, and Major (DSE), SEC (TD/PCL) and Multi-Disciplinary
courses typed in a pop-up, in every batch. Nobody else gets it, and what was
saved before stays as it was."""

import io
import json

import pytest
from test_workflow import login, make_department

DSE, SEC_TD, OPEN = "Discipline Specific Elective (DSE)", "SEC (TD/PCL)", "Multidisciplinary"
CODE = "BSBIOT"
BATCHES = ("prog_syllabus_b2025", "prog_syllabus_b2026")
PAGES = [("prog_curriculum", "semester_structure", 5), ("prog_syllabus_b2025", "batch_courses", 5),
         ("prog_syllabus_b2026", "batch_courses", 3)]


def _dept(app, client, school="School of Sciences", degree="UG", name="Bachelor of Science in Biotechnology", **fields):
    from app.db import get_db
    from app.workflow import save_programme_list
    u, p = make_department(app, "BGX", "Department of Biotechnology and Genetics", school)
    with app.app_context():
        get_db().departments.update_one({"dept_code": "BGX"}, {"$set": {"faculty": "Faculty of Basic and Applied Sciences",
                                                                        **fields}})
        get_db().settings.update_one({"_id": "app"}, {"$set": {
            "current_batch": "2027-2028", "existing_batches": ["2025-2026", "2026-2027"],
            "batch_semesters": {"2025": [5, 6], "2026": [3, 4]}}}, upsert=True)
        save_programme_list("BGX", "2027-28", [{"programme_code": CODE, "programme_name": name, "degree": degree,
                                                "source": "catalogue", "decision": "keep"}])
    login(client, u, p)


def _open(client, key):
    r = client.get(f"/department/stage/{key}/{CODE}")
    assert r.status_code == 200, key
    page = r.get_data(as_text=True)

    def read(i):
        return json.loads(page.split(f'id="{i}" type="application/json">')[1].split("</script>")[0])
    return read("stage-def"), read("stage-data")


def _options(stage, section):
    sec = next(s for s in stage["sections"] if s["key"] == section)
    return next(c for c in sec["columns"] if c["name"] == "nep_category")["options"]


def _row(sem, cat, code="", title="", **more):
    return {"semester": sem, "nep_category": cat, "course_code": code, "course_title": title,
            "l": 3, "t": 1, "p": 0, "e": 0, "credits": 4, "cia": 40, "ese": 60, "total_marks": 100, **more}


def _kid(sid, code, title, sem=5, **more):
    return {"slot_id": sid, "slot": "", "semester": sem, "course_code": code, "course_title": title,
            "l": 3, "t": 0, "p": 2, "e": 0, "credits": 4, "cia": 50, "ese": 50, **more}


def _filled(section, sem):
    return {section: [_row(sem, "Major (Core)", "27BT501", "Genetics"),
                      _row(sem, DSE, title="Major (DSE) 1", slot_id="d1"),
                      _row(sem, SEC_TD, title="SEC (TD/PCL) 1", slot_id="s1"),
                      _row(sem, OPEN, title="Multi-Disciplinary 1", slot_id="m1")],
            "choice_courses": [_kid("d1", "27BT5A1", "Immunology", sem), _kid("d1", "27BT5A2", "Virology", sem, l=4, p=0),
                               _kid("s1", "27BT5S1", "Lab Skills", sem), _kid("m1", "27BT5M1", "Food Science", sem)]}


def _save(client, key, data):
    r = client.post(f"/department/api/{key}/{CODE}/save", json=data)
    assert r.status_code == 200, r.get_data(as_text=True)[:300]


def _issues(app, key, data, sos=True):
    from app.validation import validate_stage
    with app.app_context():
        return [i["message"] for i in validate_stage(key, data, {"sos": sos, "degree_level": "UG - 3 Year"})[0]]


# ---------------------------------------------------------------- who gets it

def test_every_batch_of_a_sciences_ug_programme_has_the_pop_ups(app, client):
    _dept(app, client)
    for key, section, _ in PAGES:
        stage, _d = _open(client, key)
        got = _options(stage, section)
        assert DSE in got and SEC_TD in got and OPEN in got and "Skill Enhancement Courses (SEC)" in got, key
        assert stage["choice"]["from"] == section
        assert "choice_courses" in [s["key"] for s in stage["sections"]]


def test_tracks_are_for_the_current_batch_only(app, client):
    _dept(app, client)
    stage, _d = _open(client, "prog_curriculum")
    fields = {f["name"]: f for f in next(s for s in stage["sections"] if s["key"] == "details")["fields"]}
    assert "sos_tracks" in fields and fields["minor_streams"]["hidden"] and stage["choice"]["tracks"]
    assert fields["sos_tracks"]["label"] == "Name of the tracks" and "click Add" in fields["sos_tracks"]["help"]
    for key in BATCHES:
        stage, _d = _open(client, key)
        assert not stage["choice"]["tracks"] and "sos_tracks" not in json.dumps(stage["sections"]), key


@pytest.mark.parametrize("other", [
    {"school": "School of Commerce"}, {"school": "School of Allied Healthcare and Sciences"},
    {"degree": "PG", "name": "Master of Science in Biotechnology"}, {"credit_rules": "flow"}])
def test_nobody_else_gets_it(app, client, other):
    _dept(app, client, **other)
    for key, section, _ in PAGES[:1] if other.get("degree") == "PG" else PAGES:
        stage, _d = _open(client, key)
        assert "choice" not in stage and SEC_TD not in _options(stage, section), key
        assert "sos_tracks" not in json.dumps(stage)


# ---------------------------------------------------------------- what is saved stays

@pytest.mark.parametrize("key,section,sem", PAGES)
def test_the_pop_up_categories_and_courses_stay_as_saved(app, client, key, section, sem):
    from app.db import get_db
    _dept(app, client)
    data = _filled(section, sem)
    _save(client, key, data)
    _s, shown = _open(client, key)
    assert [r["nep_category"] for r in shown[section]] == ["Major (Core)", DSE, SEC_TD, OPEN]
    assert shown["choice_courses"] == data["choice_courses"]
    client.post(f"/department/api/{key}/{CODE}/validate", json=shown)
    client.post(f"/department/api/{key}/{CODE}/submit", json=shown)
    with app.app_context():
        kept = get_db().submissions.find_one({"dept_code": "BGX"})["programmes"][CODE][key]["data"]
        assert [r["nep_category"] for r in kept[section]] == ["Major (Core)", DSE, SEC_TD, OPEN]
        assert [c["course_code"] for c in kept["choice_courses"]] == ["27BT5A1", "27BT5A2", "27BT5S1", "27BT5M1"]


def test_a_course_typed_on_its_row_before_stays_there(app, client):
    from app.sos import is_choice
    old = _row(3, OPEN, "26OE301", "Environmental Studies")
    assert not is_choice(old)
    _dept(app, client)
    _save(client, "prog_curriculum", {"semester_structure": [old]})
    assert _open(client, "prog_curriculum")[1]["semester_structure"][0] == old
    assert not [m for m in _issues(app, "prog_curriculum", {"semester_structure": [old]}) if "pop-up" in m or "no courses yet" in m]


def test_minors_named_before_the_tracks_are_kept(app, client):
    _dept(app, client)
    data = {"details": {"minor_streams": ["Genetics"]},
            "minors": [{"minor_title": "Genetics", "course_title": "Human Genetics", "slot_id": "x"}]}
    _save(client, "prog_curriculum", data)
    _s, shown = _open(client, "prog_curriculum")
    assert shown["details"]["minor_streams"] == ["Genetics"] and shown["minors"] == data["minors"]


# ---------------------------------------------------------------- the checks

def test_a_filled_pop_up_has_nothing_to_correct(app):
    for key, section, sem in PAGES:
        got = [m for m in _issues(app, key, _filled(section, sem)) if "Major (DSE)" in m or "SEC (TD" in m or "Multi-D" in m]
        assert not got, (key, got)


def test_what_a_pop_up_still_needs_is_said(app):
    data = _filled("semester_structure", 5)
    data["semester_structure"][2].update(semester=6, cia=20, ese=70)
    data["choice_courses"] = [_kid("d1", "A1", "One"), _kid("d1", "A2", "Two", l=2), _kid("s1", "A3", "Three")]
    got = "\n".join(_issues(app, "prog_curriculum", data))
    assert "Major (DSE) 1 (semester 5), A2: L-T-P-E works out to 3 credits, but the row has 4" in got
    assert "A1: L-T-P-E" not in got
    assert "CA 20 + ESE 70 = 90" in got
    assert "Multi-Disciplinary 1 (semester 5) has no courses yet" in got


def test_an_empty_pop_up_gives_one_line_not_seven(app):
    blank = {"semester": 5, "nep_category": DSE, "slot_id": "z", "course_title": "Major (DSE) 1"}
    got = [i for i in _issues(app, "prog_curriculum", {"semester_structure": [_row(5, "Major (Core)", "C1", "Core"), blank]})]
    assert sum("Major (DSE) 1" in m for m in got) == 1
    assert not [m for m in got if m.startswith(("L ", "T ", "P ", "E ", "Credits "))], got


def test_the_credits_count_once_as_major_and_skill(app):
    from app.validation import _category_credits
    got = _category_credits(_filled("semester_structure", 5), {"degree_level": "UG - 3 Year"})
    assert got == {"major_core": 8, "sec": 4, "multidisciplinary": 4}


# ---------------------------------------------------------------- credits and marks on the row

def _odd_even(section="semester_structure", odd=5):
    """The odd semester's SEC (TD/PCL) as an old draft had it, with credits, and the even one's."""
    data = _filled(section, odd)
    data[section].append(_row(odd + 1, SEC_TD, title="SEC (TD/PCL) 2", slot_id="s2"))
    data["choice_courses"].append(_kid("s2", "27BT6S1", "Project Skills", odd + 1, l=1, p=0))
    return data


@pytest.mark.parametrize("key,section,sem", PAGES)
def test_the_pop_ups_ask_no_credits_or_marks(app, client, key, section, sem):
    _dept(app, client)
    stage, _d = _open(client, key)
    cols = {s["key"]: [c["name"] for c in s["columns"]] for s in stage["sections"] if s.get("columns")}
    assert not {"credits", "cia", "ese"} & set(cols["choice_courses"]) and {"credits", "cia", "ese"} <= set(cols[section])
    if "minors" in cols:
        assert {"l", "t", "p", "e"} <= set(cols["minors"])
        assert ("track_name" in cols["minors"]) == (key == "prog_curriculum")


@pytest.mark.parametrize("key,section,sem", PAGES)
def test_td_pcl_has_no_credits_in_an_odd_semester(app, client, key, section, sem):
    from app.db import get_db
    _dept(app, client)
    data = _odd_even(section, sem)
    _save(client, key, data)
    _s, shown = _open(client, key)
    odd, even = shown[section][2], shown[section][4]
    assert [odd[k] for k in ("credits", "cia", "ese", "total_marks")] == [""] * 4
    assert odd["held"] == {"credits": 4, "cia": 40, "ese": 60, "total_marks": 100}       # kept, to come back
    assert even["credits"] == 4 and "held" not in even
    # nothing is asked for it, opened or as it was saved
    for d in (shown, data):
        got = [m for m in _issues(app, key, d) if m.startswith(("Credits", "Continuous", "End Sem", "Total marks")) or "TD/PCL" in m]
        assert not got, got
    client.post(f"/department/api/{key}/{CODE}/validate", json=shown)
    client.post(f"/department/api/{key}/{CODE}/submit", json=shown)
    with app.app_context():
        kept = get_db().submissions.find_one({"dept_code": "BGX"})["programmes"][CODE][key]["data"]
        assert kept[section][2]["held"]["credits"] == 4 and kept[section][4]["credits"] == 4


def test_the_row_is_asked_its_credits_and_marks(app):
    data = _odd_even()
    for i in (1, 4):
        data["semester_structure"][i].update(credits="", cia="", ese="")
    got = _issues(app, "prog_curriculum", data)
    assert sum(m.startswith("Credits is required") for m in got) == 2, got


def test_td_pcl_credits_are_counted_in_the_even_semester_alone(app, client):
    from app.db import get_db
    from app.schema import category_groups
    from app.validation import _category_credits
    from app.workflow import course_fill_source, programme_progress
    data = _odd_even()
    assert _category_credits(category_groups(data, "UG - 3 Year", sos=True), {"degree_level": "UG - 3 Year"})["sec"] == 4
    _dept(app, client)
    _save(client, "prog_curriculum", data)
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": "BGX"})
        fill = {r["course_code"]: r for r in course_fill_source(sub, CODE)}
        dept = get_db().departments.find_one({"dept_code": "BGX"})
        assert next(p for p in programme_progress(sub, dept) if p["code"] == CODE)["credits"] == 16
    # its Syllabus shows 0, which the Syllabus page takes; the hours are its own
    assert fill["27BT5S1"]["credits"] == 0 and fill["27BT5S1"]["ca_ese"] == "" and fill["27BT5S1"]["ltpe"] == "3-0-2-0"
    assert fill["27BT6S1"]["credits"] == 4 and fill["27BT6S1"]["ca_ese"] == "40:60"
    from app.validation import validate_field
    from app.schema import STAGE_BY_KEY
    col = next(c for s in STAGE_BY_KEY["prog_syllabus"]["sections"] for c in s.get("columns", []) if c["name"] == "credits")
    assert not validate_field(col, 0, "courses", 0)


def test_a_minor_course_has_its_own_ltpe(app, client):
    from app.db import get_db
    from app.workflow import course_fill_source
    data = _with_tracks()
    data["minors"][0].update(l=2, t=0, p=4, e=0)
    data["minors"].append({**data["minors"][0], "minor_title": "Marine", "course_code": "27BT5N2", "course_title": "Marine Life"})
    for k in "ltpe":
        data["minors"][1].pop(k)                      # typed before: it follows its row, 3-1-0-0
    _dept(app, client)

    def said():
        r = client.post(f"/department/api/prog_curriculum/{CODE}/validate", json=data)
        assert r.status_code == 200
        return [i["message"] for i in r.get_json()["issues"] if "Minor 1" in i["message"]]
    assert not said()
    _save(client, "prog_curriculum", data)
    assert _open(client, "prog_curriculum")[1]["minors"] == data["minors"]
    with app.app_context():
        fill = {r["course_code"]: r for r in course_fill_source(get_db().submissions.find_one({"dept_code": "BGX"}), CODE)}
    assert fill["27BT5N1"]["ltpe"] == "2-0-4-0" and fill["27BT5N2"]["ltpe"] == "3-1-0-0"
    data["minors"][0]["l"] = 1
    assert "“Food Safety” (Minor 1): L-T-P-E works out to 3 credits, but Minor 1 has 4." in said()


def test_the_same_track_or_stream_twice_is_said(app):
    data = {"details": {"sos_tracks": [{"name": "Analytical", "streams": ["Organic", "organic"]},
                                       {"name": "analytical", "streams": []}]}}
    got = "\n".join(_issues(app, "prog_curriculum", data))
    assert "listed twice under Analytical" in got and "track “analytical” is listed twice" in got


# ---------------------------------------------------------------- the outputs

def test_each_pop_up_course_gets_its_own_syllabus(app, client):
    from app.db import get_db
    from app.workflow import course_fill_source
    _dept(app, client)
    _save(client, "prog_curriculum", _filled("semester_structure", 5))
    with app.app_context():
        got = {r["course_code"]: r for r in course_fill_source(get_db().submissions.find_one({"dept_code": "BGX"}), CODE)}
    assert set(got) == {"27BT501", "27BT5A1", "27BT5A2", "27BT5S1", "27BT5M1"}
    assert got["27BT5A1"]["ltpe"] == "3-0-2-0" and got["27BT5A2"]["ltpe"] == "4-0-0-0"
    assert got["27BT5A1"]["ca_ese"] == "40:60" and got["27BT5A1"]["track"] == "Major (DSE) 1"


def _with_tracks():
    data = _filled("semester_structure", 5)
    data["semester_structure"].append(_row(5, "Minor Stream", title="Minor 1", slot_id="n1"))
    data["details"] = {"sos_tracks": [{"name": "Applied", "streams": ["Food", "Marine"]}], "minor_streams": ["Food", "Marine"]}
    data["semester_structure"].append(_row(6, SEC_TD, title="SEC (TD/PCL) 2", slot_id="s2"))
    data["choice_courses"].append(_kid("s2", "27BT6S1", "Project Skills", 6))
    data["minors"] = [{"slot_id": "n1", "slot": "Minor 1", "semester": 5, "credits": 4, "track_name": "Applied",
                       "minor_title": "Food", "course_code": "27BT5N1", "course_title": "Food Safety"}]
    return data


def rows_of(ctx, sem):
    return {r["course_title"]: r for r in dict(ctx["semesters"])[sem]}


def test_word_report_and_excel_show_the_courses_and_the_tracks(app, client):
    from docx import Document
    from app.db import get_db
    from app.docgen import batch_curriculum_docx, curriculum_docx
    _dept(app, client)
    _save(client, "prog_curriculum", _with_tracks())
    _save(client, "prog_syllabus_b2026", _filled("batch_courses", 3))

    def words(blob):
        d = Document(io.BytesIO(blob.read()))
        return "\n".join([p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])
    with app.test_request_context():
        now = words(curriculum_docx(get_db(), "BGX", "2027-28", CODE))
        old = words(batch_curriculum_docx(get_db(), "BGX", "2027-28", CODE, "prog_syllabus_b2026"))
    for text in (now, old):
        assert "Virology" in text and "Lab Skills" in text and "Food Science" in text
    assert "Applied: Food, Marine" in now and "APPLIED › FOOD" in now.upper()

    with app.test_request_context():
        from flask import render_template

        from app.exporter import _NoLinks
        from app.report import programme_context
        dept = get_db().departments.find_one({"dept_code": "BGX"})
        ctx = programme_context(get_db(), dept, "2027-28", CODE, _NoLinks())
        page = render_template("admin/_programme_body.html", **ctx)
        from openpyxl import load_workbook

        from app.exporter import department_excel
        book = load_workbook(department_excel("BGX", "2027-28"))
    cells = {c.value for ws in book for r in ws.iter_rows() for c in r}
    assert {"– Virology", "– Food Science", "Applied › Food"} <= cells
    assert "16 credits" in page and "Total: 20 credits" in page and "3-1-0-0" in page and "3-1-0-0" in cells
    assert rows_of(ctx, 5)["SEC (TD/PCL) 1"]["credits"] == "" and rows_of(ctx, 6)["SEC (TD/PCL) 2"]["credits"] == 4
    assert "Virology" in page and "2 courses, any one" in page and "Applied › Food" in page
    rows = dict(ctx["semesters"])[5]
    assert [k["course_title"] for k in rows[1]["kids"]] == ["Immunology", "Virology"]
    assert ("Tracks and streams", "Applied: Food, Marine") in ctx["profile"]
    assert ctx["minors"][0]["minor_title"] == "Applied › Food"


def test_submitting_does_not_ask_for_a_track(app, client):
    from app.incomplete import track_gap
    data = _filled("semester_structure", 5)
    assert not [m for m in _issues(app, "prog_curriculum", data) if "track" in m.lower()]
    with app.app_context():
        assert not track_gap("prog_curriculum", data, {"programme_code": CODE, "sos": True}, {"school": "School of Sciences"})
