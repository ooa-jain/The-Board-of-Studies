"""The University's wording: put into its box by Tab (or the button under it),
it is the department's own text and stays. And the batch bar names the batches
by their years alone, for every department."""

import re

import pytest
from test_fet_batches import BATCHES
from test_workflow import login, make_department

SCHOOLS = [("School of Commerce", "Faculty of Commerce"), ("School of Law", "Faculty of Law"),
           ("School of Sciences", "Faculty of Sciences"), ("School of Design", "Faculty of Design"),
           ("School of Computer Science and Engineering", "Faculty of Engineering and Technology")]


def _dept(app, client, school="School of Commerce", faculty=None):
    from app.db import get_db
    u, p = make_department(app, "COM", "Department of Commerce", school)
    if faculty:
        with app.app_context():
            get_db().departments.update_one({"dept_code": "COM"}, {"$set": {"faculty": faculty}})
    login(client, u, p)


def _wording():
    from app.schema import STAGE_BY_KEY
    return {f["name"]: f for f in next(s for s in STAGE_BY_KEY["prog_curriculum"]["sections"] if s["key"] == "profile")["fields"]}


@pytest.mark.parametrize("school,faculty", SCHOOLS)
def test_the_batch_bar_has_the_years_alone(app, client, school, faculty):
    _dept(app, client, school, faculty)
    keys = ["prog_curriculum", *BATCHES]
    if "Engineering" not in faculty:
        keys = [k for k in keys if not k.endswith("b2024")]        # semesters 7 and 8 are FET's only
    for key in keys:
        page = client.get(f"/department/stage/{key}/BCMREG").get_data(as_text=True)
        bar = re.search(r'<nav class="pflow-batches".*?</nav>', page, re.S)
        assert bar, (school, key)
        words = " ".join(re.sub(r"<[^>]+>", " ", bar.group(0)).split())
        assert "Current" not in words and "Earlier" not in words
        assert words.startswith("Batch 20") and words.count("Sem") >= 2


def test_the_wording_can_be_put_in_where_it_is_whole(app):
    fields = _wording()
    takes = {n for n, f in fields.items() if f.get("tab_fill") or (f.get("prefill_text") and f["type"] != "fixed")}
    assert takes == {"eligibility", "selection_procedure", "medium", "pattern", "assessment", "passing", "award"}


def test_the_wording_put_in_stays_as_the_department_s_own(app, client):
    from app.db import get_db
    _dept(app, client)
    text = _wording()["passing"]["prefill_text"]
    data = {"profile": {"passing": text, "eligibility": "A student who has passed Level 4"}}
    assert client.post("/department/api/prog_curriculum/BCMREG/save", json=data).status_code == 200
    client.get("/department/stage/prog_curriculum/BCMREG")
    client.post("/department/api/prog_curriculum/BCMREG/validate", json=data)
    with app.app_context():
        kept = get_db().submissions.find_one({"dept_code": "COM"})["programmes"]["BCMREG"]["prog_curriculum"]["data"]
    assert kept["profile"]["passing"] == text
    # the page does not empty a box because its text is the University's: only
    # item 12's old wording, from before it named the programme
    js = (app.static_folder + "/js/stage.js")
    src = open(js, encoding="utf-8").read()
    i = src.index("=== f.prefill_text.trim()")
    assert "f.placeholder !== f.prefill_text" in src[src.rindex("if (", 0, i):i]
