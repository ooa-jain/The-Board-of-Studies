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
