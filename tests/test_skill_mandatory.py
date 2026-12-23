"""The skill mapping is needed to submit a Syllabus — of any department,
programme and batch: every course extracted (or mapped by hand), checked and
acknowledged. What was extracted before is used again for the same text and
shown beside the new one. A Syllabus submitted without it stays submitted and
the department is asked to add it."""

import copy
import re
from types import SimpleNamespace

import pytest
from test_workflow import login, make_department

BATCHES = ("prog_syllabus", "prog_syllabus_b2026", "prog_syllabus_b2025")
TEXT = "Ledger practice, start-up costing"


def _course(code="25BCM301", text=TEXT):
    return {"course_code": code, "course_title": "Accounting", "semester": 3,
            "outcomes": "Apply ledger rules\nPlan a venture\nPrepare accounts",
            "co_table": [{"text": t, "bloom": "3"} for t in ("Apply ledger rules", "Plan a venture", "Prepare accounts")],
            "modules": [{"title": "Basics", "hours": 9, "revised": text}]}


def _mapped(course, ack=True):
    from app.demo_dept import with_skill_mapping
    c = with_skill_mapping({"courses": [copy.deepcopy(course)]})["courses"][0]
    if not ack:
        del c["skills_ack"]
    return c


def _dept(app, client, code="COM", **fields):
    from app.db import get_db
    u, p = make_department(app, code)
    with app.app_context():
        if fields:
            get_db().departments.update_one({"dept_code": code}, {"$set": fields})
    login(client, u, p)
    client.get("/department/stage/dept_info")


def _skill_issues(client, key, courses, code="BCMREG"):
    j = client.post(f"/department/api/{key}/{code}/validate", json={"courses": courses}).get_json()
    return [i["message"] for i in j["issues"] if "skill mapping" in i["message"]]


def _state(app, key, dept="COM", code="BCMREG"):
    from app.db import get_db
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": dept, "academic_year": app.config["ACADEMIC_YEAR"]})
        return sub["programmes"][code][key], sub


def _set(app, key, value, code="COM", **top):
    from app.db import get_db
    with app.app_context():
        get_db().submissions.update_one({"dept_code": code, "academic_year": app.config["ACADEMIC_YEAR"]},
                                        {"$set": {f"programmes.BCMREG.{key}": value, **top}}, upsert=True)


@pytest.mark.parametrize("fields", [
    {}, {"faculty": "Faculty of Engineering and Technology", "school": "School of Engineering and Technology"},
    {"school": "School of Law"}])
def test_submit_needs_it_in_every_batch(app, client, fields):
    _dept(app, client, **fields)
    for key in BATCHES:
        c = _course()
        assert _skill_issues(client, key, [c]) == ["25BCM301 Accounting: extract the skill mapping and acknowledge it."], key
        assert _skill_issues(client, key, [_mapped(c, ack=False)]) == \
            ["25BCM301 Accounting: check the skill mapping and acknowledge it."]
        assert _skill_issues(client, key, [_mapped(c)]) == []
        # a module, or a CO, changed since
        for change in (lambda x: x["modules"][0].update(revised="Something else now"),
                       lambda x: x["co_table"][0].update(text="Explain ledgers")):
            old = _mapped(c)
            change(old)
            assert "extract the skill mapping" in _skill_issues(client, key, [old])[0]
        # a module not written yet
        half = _mapped(c)
        half["modules"].append({"title": "Later", "revised": ""})
        assert _skill_issues(client, key, [half]) == \
            ["25BCM301 Accounting: write the content of Module 2, then extract the skill mapping."]
        # really refused, and kept as a draft; saving is never refused
        assert client.post(f"/department/api/{key}/BCMREG/save", json={"courses": [c]}).get_json()["ok"]
        j = client.post(f"/department/api/{key}/BCMREG/submit", json={"courses": [c]}).get_json()
        assert not j["ok"] and _state(app, key)[0]["status"] == "draft"


def test_a_pg_programme_needs_it_too(app, client):
    _dept(app, client)
    assert _skill_issues(client, "prog_syllabus", [_course()], "MCMREG")


def test_a_blank_row_or_punctuation_does_not_hold_it_up():
    from app.skills import course_skills
    c = _mapped(_course(text="Ledgers"))
    c["modules"].append({"title": "", "revised": ""})
    assert course_skills(c) == "done"
    c["modules"][0].update(revised="Ledgers -", skills_text="Ledgers -",
                           skill_spans=[{"t": "Ledgers", "k": "employability"}, {"t": " -", "k": ""}])
    assert course_skills(c) == "done"
    # "No skill" chosen by hand counts; left blank does not
    c["modules"][0]["skill_spans"] = [{"t": "Ledgers -", "k": "", "h": 1}]
    assert course_skills(c) == "done"
    c["modules"][0]["skill_spans"] = [{"t": "Ledgers -", "k": ""}]
    assert course_skills(c) == "extract"


# ------------------------------------------------------------------ the previous extract

def _ai(app, monkeypatch, answer="1:S\n2:N\nCOs: 1\nBTL: 3"):
    from app import skills
    calls = []

    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=answer)])
    monkeypatch.setattr(skills, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=create)))
    app.config["ANTHROPIC_API_KEY"] = "test-key"
    return calls


BODY = {"course_title": "Accounting", "module_title": "Basics", "text": TEXT,
        "cos": ["Apply ledger rules", "Plan a venture"], "levels": ["3", "5"]}


def test_the_same_text_is_answered_from_the_previous_extract(app, client, monkeypatch):
    calls = _ai(app, monkeypatch)
    _dept(app, client)
    first = client.post("/department/api/prog_syllabus/BCMREG/skills", json=BODY).get_json()
    assert first["ok"] and "previous" not in first and len(calls) == 1
    # another batch, another programme, another department: no AI call
    j = client.post("/department/api/prog_syllabus_b2026/MCMREG/skills", json=BODY).get_json()
    assert j["ok"] and j["previous"] is True and len(calls) == 1
    other = app.test_client()
    u, p = make_department(app, "BBA", "Department of Management", "School of Management")
    login(other, u, p)
    other.get("/department/stage/dept_info")
    from app.db import get_db
    with app.app_context():
        get_db().submissions.update_one({"dept_code": "BBA"}, {"$set": {"stages.dept_info.data.programmes_offered": [
            {"programme_code": "BCMREG", "programme_name": "Bachelor of Commerce", "degree": "UG", "decision": "keep"}]}})
    app.config["ANTHROPIC_API_KEY"] = ""                 # nor is a key needed
    j = other.post("/department/api/prog_syllabus_b2026/BCMREG/skills", json=BODY).get_json()
    assert j["ok"] and j["previous"] is True and len(calls) == 1
    assert (j["spans"], j["cos"], j["btl"]) == (first["spans"], first["cos"], first["btl"])
    app.config["ANTHROPIC_API_KEY"] = "test-key"
    # changed text, or "Extract again": the AI is asked
    j = client.post("/department/api/prog_syllabus/BCMREG/skills", json={**BODY, "text": "Audit practice, taxes"}).get_json()
    assert j["ok"] and "previous" not in j, j
    assert len(calls) == 2
    j = client.post("/department/api/prog_syllabus/BCMREG/skills", json={**BODY, "again": True}).get_json()
    assert len(calls) == 3 and "previous" not in j
    # nothing of whose it was is kept
    with app.app_context():
        assert {k for d in get_db().skill_marks.find() for k in d} <= {"_id", "tags", "maps", "at", "tag"}


def test_new_cos_keep_the_skills_and_ask_only_the_cos(app, client, monkeypatch):
    calls = _ai(app, monkeypatch)
    _dept(app, client)
    first = client.post("/department/api/prog_syllabus/BCMREG/skills", json=BODY).get_json()
    calls2 = _ai(app, monkeypatch, "1:E\n2:E\nCOs: 2\nBTL: 5")
    j = client.post("/department/api/prog_syllabus/BCMREG/skills", json={**BODY, "cos": ["New one", "Plan it"]}).get_json()
    assert len(calls) == 1 and len(calls2) == 1
    assert j["spans"] == first["spans"] and j["cos"] == ["CO2"]


def test_known_cos_are_not_asked_again(app, client, monkeypatch):
    calls = _ai(app, monkeypatch, "1:S\n2:N")
    _dept(app, client)
    url = "/department/api/prog_syllabus/BCMREG/skills"
    lines = ["Apply ledger rules", "Plan a venture"]
    assert client.post(url, json={"course_title": "Accounting", "lines": lines}).get_json()["tags"] == \
        ["skill_development", "entrepreneurship"]
    j = client.post(url, json={"course_title": "Accounting", "lines": lines[::-1]}).get_json()
    assert j["tags"] == ["entrepreneurship", "skill_development"] and j["previous"] and len(calls) == 1
    # one new CO: only it is asked
    client.post(url, json={"course_title": "Accounting", "lines": lines + ["Prepare accounts"]})
    asked = calls[-1]["messages"][0]["content"]
    assert "Prepare accounts" in asked and "Plan a venture" not in asked


def test_the_test_login_s_samples_are_not_kept_for_others(app, client, monkeypatch):
    _ai(app, monkeypatch)
    _dept(app, client, "TEST")
    assert client.post("/department/api/prog_syllabus/BCMREG/skills", json=BODY).get_json()["ok"]
    from app.db import get_db
    with app.app_context():
        assert get_db().skill_marks.count_documents({}) == 0


def test_the_batch_before_is_shown_beside_it(app, client):
    _dept(app, client)
    _set(app, "prog_syllabus_b2025", {"status": "draft", "data": {"courses": [_mapped(_course("24BCM301"))]}})
    _set(app, "prog_syllabus_b2026", {"status": "draft", "data": {"courses": [_course("25BCM301")]}})
    _set(app, "prog_syllabus", {"status": "draft", "data": {"courses": [_course("26BCM301")]}})
    was = lambda key: re.search(r"prev_skills: (.*),\n", client.get(
        f"/department/stage/{key}/BCMREG").get_data(as_text=True)).group(1)
    for key, code in (("prog_syllabus", "26BCM301"), ("prog_syllabus_b2026", "25BCM301")):
        assert f'"{code}"' in was(key) and "24BCM301" in was(key) and "2025" in was(key)
    assert was("prog_syllabus_b2025") == "{}"            # none before it


# ------------------------------------------------------------------ submitted without it

def _submitted(app, **more):
    _set(app, "prog_syllabus_b2025", {"status": "submitted", "data": {"courses": [_course()]}, **more})


def test_a_submitted_syllabus_stays_and_asks_for_it(app, client):
    _dept(app, client)
    _submitted(app, reopens=3)                           # even with no "Edit again" left
    for url in ("/department/", "/department/progress"):
        page = client.get(url).get_data(as_text=True)
        assert "Add the skill mapping" in page and "1 course yet to be mapped" in page
    page = client.get("/department/stage/prog_syllabus_b2025/BCMREG").get_data(as_text=True)
    assert 'id="btn-reopen"' in page and 'data-skills="1"' in page
    assert _state(app, "prog_syllabus_b2025")[0]["status"] == "submitted"
    j = client.post("/department/api/prog_syllabus_b2025/BCMREG/reopen").get_json()
    st = _state(app, "prog_syllabus_b2025")[0]
    assert j["ok"] and st["status"] == "draft" and st["reopens"] == 3


def test_once_mapped_there_is_no_reminder_and_edit_again_counts(app, client):
    _dept(app, client)
    _set(app, "prog_syllabus_b2025", {"status": "submitted", "data": {"courses": [_mapped(_course())]}})
    assert "Add the skill mapping" not in client.get("/department/").get_data(as_text=True)
    client.post("/department/api/prog_syllabus_b2025/BCMREG/reopen")
    assert _state(app, "prog_syllabus_b2025")[0]["reopens"] == 1


def test_a_final_record_is_not_opened(app, client):
    _dept(app, client)
    _submitted(app)
    _set(app, "x", {}, status="sealed")
    assert "Add the skill mapping" not in client.get("/department/").get_data(as_text=True)
    assert client.post("/department/api/prog_syllabus_b2025/BCMREG/reopen").status_code == 409


def test_the_office_sees_how_far_it_is(app, client):
    _dept(app, client)
    _set(app, "prog_syllabus", {"status": "submitted", "data": {"courses": [_mapped(_course()), _course("25BCM302")]}})
    office = app.test_client()
    login(office, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    page = office.get("/admin/report/COM/BCMREG").get_data(as_text=True)
    assert "Skill mapping: 1 of 2 courses" in page and "asked to add the rest" in page
    page = office.get("/admin/overview/departments/COM").get_data(as_text=True)
    assert "Skill mapping: 1 of 2 courses" in page
