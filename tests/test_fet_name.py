"""FET (Engineering): a programme's name and degree line carry no
"(Honours with Research)" — B.Tech has no Honours tracks. Others keep it."""

import json
import re

import pytest
from test_workflow import login, make_department

HWR = "UG - 4 Year (Honours with Research)"


def _setup(app, fet):
    from app.db import get_db
    from app.db import settings
    from app.workflow import save_draft
    u, p = make_department(app, "COM", "Department of Commerce", "School of Commerce")
    with app.app_context():
        if fet:
            get_db().departments.update_one({"dept_code": "COM"},
                                            {"$set": {"faculty": "Faculty of Engineering and Technology"}})
        year = settings().get("academic_year") or app.config["ACADEMIC_YEAR"]
        save_draft("COM", year, "prog_curriculum", {"details": {"degree_level": HWR}}, "BCMREG")
    return u, p


def _h1(client, url):
    body = client.get(url).get_data(as_text=True)
    return re.search(r"<h1>(.*?)</h1>", body, re.S).group(1), body


def test_helpers():
    from app.schema import is_fet, strip_degree_tag, degree_label
    assert is_fet({"faculty": "Faculty of Engineering and Technology"})
    assert not is_fet({"school": "School of Commerce"})
    assert strip_degree_tag("B.Tech (ECE) (Honours with Research)") == "B.Tech (ECE)"
    assert degree_label(HWR) == "UG - 4 Year"


def test_fet_name_has_no_honours_with_research(app, client):
    from app.schema import batch_key
    login(client, *_setup(app, fet=True))
    h1, body = _h1(client, "/department/stage/prog_curriculum/BCMREG")
    assert "Honours" not in h1
    assert '<div class="small muted mt-1">UG - 4 Year</div>' in body
    h1, _ = _h1(client, f"/department/stage/{batch_key(2023)}/BCMREG")
    assert "Honours" not in h1


def test_other_departments_keep_it(app, client):
    login(client, *_setup(app, fet=False))
    h1, body = _h1(client, "/department/stage/prog_curriculum/BCMREG")
    assert "(Honours with Research)" in h1


ROWS_1_TO_6 = [{"semester": n, "course_code": f"C{n}", "course_title": f"Course {n}"} for n in range(1, 7)]


def _rows_only(app, fet):
    """A programme whose Curriculum so far has courses in semesters 1–6 only."""
    from app.db import get_db, settings
    from app.workflow import save_draft
    u, p = make_department(app, "COM", "Department of Commerce", "School of Commerce")
    with app.app_context():
        if fet:
            get_db().departments.update_one({"dept_code": "COM"},
                                            {"$set": {"faculty": "Faculty of Engineering and Technology"}})
        year = settings().get("academic_year") or app.config["ACADEMIC_YEAR"]
        save_draft("COM", year, "prog_curriculum", {"semester_structure": ROWS_1_TO_6}, "BCMREG")
    return u, p, year


def _row(app, year):
    from app.db import get_db
    from app.workflow import get_or_create_submission, programmes_of
    with app.app_context():
        d = get_db().departments.find_one({"dept_code": "COM"})
        return next(r for r in programmes_of(get_or_create_submission("COM", year), d)
                    if r["programme_code"] == "BCMREG")


def test_a_btech_is_always_four_years(app, client):
    """Q-0013: a B.Tech with semesters 1–6 filled so far (or none) is 4 years, not 3."""
    u, p, year = _rows_only(app, fet=True)
    r = _row(app, year)
    assert r["degree_level"] == HWR and r["duration_years"] == 4 and r["semesters"] == 8
    assert r["degree_label"] == "UG - 4 Year"
    login(client, u, p)
    body = client.get("/department/stage/prog_curriculum/BCMREG").get_data(as_text=True)
    assert "UG - 4 Year" in body and "UG - 3 Year</div>" not in body
    from app.workflow import apply_defaults
    with app.test_request_context():
        from app.workflow import use_department
        use_department({"faculty": "Faculty of Engineering and Technology"})
        filed = apply_defaults("prog_curriculum", {"semester_structure": ROWS_1_TO_6}, {"level": "UG"})
    assert filed["details"]["degree_level"] == HWR


def test_other_ug_programmes_still_follow_their_semesters(app):
    _, _, year = _rows_only(app, fet=False)
    r = _row(app, year)
    assert r["degree_level"] == "UG - 3 Year" and r["duration_years"] == 3


def test_ece_catalogue_names_vlsi_technology():
    import json
    from pathlib import Path
    rows = json.loads((Path(__file__).resolve().parents[1] / "app/data/programmes.json").read_text())
    vd = next(r for r in rows if r["programme_code"] == "BTECVD")
    assert vd["programme_name"].endswith("with specialisation in VLSI Technology")


def test_the_grey_text_of_the_degree_box_has_no_tag_in_fet(app, client):
    """Box 9's grey text is written by the page: it is told FET has no tag."""
    from pathlib import Path
    u, p = _setup(app, fet=True)
    login(client, u, p)
    assert "no_degree_tag: true" in client.get("/department/stage/prog_curriculum/BCMREG").get_data(as_text=True)
    js = (Path(__file__).parent.parent / "app" / "static" / "js" / "stage.js").read_text(encoding="utf-8")
    assert "CTX.no_degree_tag" in js


def test_the_grey_text_keeps_the_tag_elsewhere(app, client):
    u, p = _setup(app, fet=False)
    login(client, u, p)
    assert "no_degree_tag: false" in client.get("/department/stage/prog_curriculum/BCMREG").get_data(as_text=True)


def test_the_office_s_department_page_has_no_tag_in_fet(app, client):
    _setup(app, fet=True)
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    from app.db import get_db
    with app.app_context():
        code = get_db().departments.find_one({})["dept_code"]
    page = client.get(f"/admin/overview/departments/{code}").get_data(as_text=True)
    import re
    row = re.search(r'<td class="mono">BCMREG</td>.*?</tr>', page, re.S).group(0)          # the programme list
    line = re.search(r'BCMREG · [^<]*', page).group(0)                                        # programme progress
    assert "Honours" not in row and "Honours" not in line and "UG - 4 Year" in line


@pytest.mark.parametrize("rules", ["flow", "ugc"])
def test_fet_offers_ten_semesters_even_with_no_honours(app, client, rules):
    """"No Honours" once cut a B.Tech's semester list at 6."""
    from app.db import get_db
    u, p = _setup(app, fet=True)
    with app.app_context():
        get_db().departments.update_one({"dept_code": "COM"}, {"$set": {"honours": "no", "credit_rules": rules}})
    login(client, u, p)
    page = client.get("/department/stage/prog_curriculum/BCMREG").get_data(as_text=True)
    stage = json.loads(page.split('id="stage-def" type="application/json">')[1].split("</script>")[0])
    sem = next(c for s in stage["sections"] if s["key"] == "semester_structure" for c in s["columns"] if c["name"] == "semester")
    assert sem["choices"] == list(range(1, 11)) and not stage.get("no_honours")
    row = {"nep_category": "Major (Core)", "course_code": "C1", "course_title": "Course", "l": 3, "t": 1, "p": 0, "e": 0,
           "credits": 4, "cia": 40, "ese": 60, "total_marks": 100}
    j = client.post("/department/api/prog_curriculum/BCMREG/validate",
                    json={"semester_structure": [{**row, "semester": n} for n in (7, 8, 10, 11)]}).get_json()
    assert {i["row"] for i in j["issues"] if i.get("field") == "semester" and i["level"] == "error"} == {3}


def test_an_mtech_keeps_its_four_semesters(app):
    from app.schema import semester_limit
    fet = {"faculty": "Faculty of Engineering and Technology"}
    assert semester_limit(fet, "PG - 2 Year") is None and semester_limit(fet, HWR) == 10
    assert semester_limit({"school": "School of Commerce"}, HWR) is None


def test_the_programme_list_does_not_show_the_batch(app, client):
    from app.db import get_db, settings
    from app.workflow import save_draft
    u, p = _setup(app, fet=True)
    with app.app_context():
        get_db().departments.update_one({"dept_code": "COM"}, {"$push": {"programmes_master": {
            "programme_code": "TWO", "degree": "UG", "programme_name": "Bachelor of Technology (Two)"}}})
        save_draft("COM", settings().get("academic_year") or app.config["ACADEMIC_YEAR"], "prog_curriculum",
                   {"details": {"degree_level": HWR, "batch": "2027-2031"}}, "BCMREG")
    login(client, u, p)
    page = client.get("/department/stage/prog_curriculum").get_data(as_text=True)
    assert 'class="prog-row' in page and "UG - 4 Year" in page and "batch 2027" not in page
