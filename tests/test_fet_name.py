"""FET (Engineering): a programme's name and degree line carry no
"(Honours with Research)" — B.Tech has no Honours tracks. Others keep it."""

import re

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
