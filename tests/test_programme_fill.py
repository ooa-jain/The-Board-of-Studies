"""Fill one programme from another, step by step: nothing is copied until it
is asked; each step copies one part (Curriculum, each batch's Syllabus,
Course Revision, then the skill mapping); what the programme already has
stays unless "replace" is chosen; a submitted part is never touched; the job
can stop and carry on."""

from test_workflow import login, make_department

A, B = "BCMREG", "BBAREG"


def _setup(app):
    from app.db import get_db, now
    from app.workflow import get_or_create_submission, save_draft
    u, p = make_department(app, "COM")
    with app.app_context():
        db = get_db()
        sub = get_or_create_submission("COM", _current_year(app))
        year = sub["academic_year"]
        db.submissions.update_one({"_id": sub["_id"]}, {"$set": {"stages.dept_info": {
            "status": "submitted", "updated_at": now(),
            "data": {"programmes_offered": [
                {"programme_code": A, "programme_name": "Bachelor of Commerce", "degree": "UG", "decision": "keep"},
                {"programme_code": B, "programme_name": "Bachelor of Business Administration", "degree": "UG",
                 "decision": "keep"}]}}}})
        structure = [{"semester": 1, "course_code": "26COM1C01", "course_title": "Accounting", "credits": 4,
                      "ltpe": "4-0-0-0"},
                     {"semester": 1, "course_code": "26COM1C02", "course_title": "Economics", "credits": 3,
                      "ltpe": "3-0-0-0"}]
        save_draft("COM", year, "prog_curriculum",
                   {"details": {"degree_level": "UG - 3 Year"}, "semester_structure": structure}, A)
        course = lambda code, title: {
            "course_code": code, "course_title": title, "outcomes": "CO1 text",
            "co_table": [{"text": "Apply ledger rules", "bloom": "3", "skill": "skill_development",
                          "skill_text": "Apply ledger rules"}],
            "modules": [{"title": "Ledgers", "hours": 12, "revised": "Journal, ledger, trial balance",
                         "skill_spans": [{"t": "Journal,", "k": "skill_development"},
                                         {"t": " ledger,", "k": "employability"},
                                         {"t": " trial balance", "k": "skill_development"}],
                         "skills_text": "Journal, ledger, trial balance",
                         "skills": ["employability", "skill_development"]}],
            "books": "A book"}
        save_draft("COM", year, "prog_syllabus",
                   {"courses": [course("26COM1C01", "Accounting"), course("26COM1C02", "Economics")]}, A)
        save_draft("COM", year, "prog_revision", {"courses": [{"course_code": "26COM1C01",
                                                              "course_title": "Accounting",
                                                              "modules": [{"previous": "Old", "revised": "New",
                                                                           "pct": 40}]}]}, A)
    return u, p, year


def _current_year(app):
    """The year the department's pages use (dept._year)."""
    from app.db import settings
    with app.app_context():
        return settings().get("academic_year") or app.config["ACADEMIC_YEAR"]


def _sub(app, year):
    from app.db import get_db
    with app.app_context():
        return get_db().submissions.find_one({"dept_code": "COM", "academic_year": year})


def _part(sub, code, key):
    return ((sub.get("programmes") or {}).get(code) or {}).get(key) or {}


def test_nothing_is_copied_until_asked_and_the_page_offers_it(app, client):
    u, p, year = _setup(app)
    login(client, u, p)
    page = client.get(f"/department/stage/prog_curriculum/{B}").get_data(as_text=True)
    assert "programme-fill.js" in page and f"/department/api/programme/{B}/fill" in page
    assert not _part(_sub(app, year), B, "prog_curriculum").get("data")
    info = client.get(f"/department/api/programme/{B}/fill").get_json()
    assert info["ok"] and info["source"] == A
    keys = [s["key"] for s in info["steps"]]
    assert keys[0] == "prog_curriculum" and "prog_syllabus" in keys and "prog_revision" in keys
    assert keys[-1] == "skills"
    assert all(not s["target_has"] for s in info["steps"])


def test_each_step_copies_one_part_and_the_skills_come_last(app, client):
    u, p, year = _setup(app)
    login(client, u, p)
    url = f"/department/api/programme/{B}/fill/step"
    r = client.post(url, json={"source": A, "key": "prog_curriculum", "mode": "keep"}).get_json()
    assert r["ok"] and r["result"] == "copied"
    sub = _sub(app, year)
    assert len(_part(sub, B, "prog_curriculum")["data"]["semester_structure"]) == 2
    assert not _part(sub, B, "prog_syllabus").get("data")            # one step at a time
    r = client.post(url, json={"source": A, "key": "prog_syllabus", "mode": "keep"}).get_json()
    assert r["result"] == "copied" and "2 courses" in r["detail"]
    m = _part(_sub(app, year), B, "prog_syllabus")["data"]["courses"][0]["modules"][0]
    assert m["revised"] == "Journal, ledger, trial balance" and "skill_spans" not in m
    r = client.post(url, json={"source": A, "key": "skills", "mode": "keep"}).get_json()
    assert r["result"] == "copied"
    c = _part(_sub(app, year), B, "prog_syllabus")["data"]["courses"][0]
    assert c["modules"][0]["skill_spans"][1]["k"] == "employability"
    assert c["co_table"][0]["skill"] == "skill_development"
    r = client.post(url, json={"source": A, "key": "prog_revision", "mode": "keep"}).get_json()
    assert r["result"] == "copied"
    assert _part(_sub(app, year), B, "prog_revision")["data"]["courses"][0]["modules"][0]["pct"] == 40
    # the job remembers what was done
    job = _sub(app, year)["programmes"][B]["fill_job"]
    assert job["source"] == A and set(job["done"]) >= {"prog_curriculum", "prog_syllabus", "skills"}


def test_keep_leaves_what_is_there_and_fills_only_empty_courses(app, client):
    from app.workflow import save_draft
    u, p, year = _setup(app)
    with app.app_context():
        save_draft("COM", year, "prog_syllabus", {"courses": [
            {"course_code": "26COM1C01", "course_title": "Accounting", "outcomes": "Our own",
             "modules": [{"title": "Mine", "revised": "Our own module text"}]},
            {"course_code": "26COM1C02", "course_title": "Economics", "outcomes": "", "modules": []}]}, B)
    login(client, u, p)
    info = client.get(f"/department/api/programme/{B}/fill").get_json()
    assert next(s for s in info["steps"] if s["key"] == "prog_syllabus")["target_has"]
    r = client.post(f"/department/api/programme/{B}/fill/step",
                    json={"source": A, "key": "prog_syllabus", "mode": "keep"}).get_json()
    assert r["result"] == "merged" and "1 course" in r["detail"]
    rows = _part(_sub(app, year), B, "prog_syllabus")["data"]["courses"]
    assert rows[0]["modules"][0]["revised"] == "Our own module text"      # kept
    assert rows[1]["modules"][0]["revised"] == "Journal, ledger, trial balance"   # the empty one filled
    # replace: the copy takes its place
    r = client.post(f"/department/api/programme/{B}/fill/step",
                    json={"source": A, "key": "prog_syllabus", "mode": "replace"}).get_json()
    assert r["result"] == "copied"
    rows = _part(_sub(app, year), B, "prog_syllabus")["data"]["courses"]
    assert rows[0]["modules"][0]["revised"] == "Journal, ledger, trial balance"


def test_a_submitted_part_is_never_touched(app, client):
    from app.db import get_db
    from app.workflow import save_draft
    u, p, year = _setup(app)
    with app.app_context():
        save_draft("COM", year, "prog_curriculum", {"semester_structure": []}, B, status="submitted")
    login(client, u, p)
    r = client.post(f"/department/api/programme/{B}/fill/step",
                    json={"source": A, "key": "prog_curriculum", "mode": "replace"}).get_json()
    assert r["result"] == "locked"
    assert _part(_sub(app, year), B, "prog_curriculum")["data"]["semester_structure"] == []
    # a final record: nothing at all
    with app.app_context():
        get_db().submissions.update_one({"dept_code": "COM", "academic_year": year}, {"$set": {"status": "sealed"}})
    r = client.post(f"/department/api/programme/{B}/fill/step",
                    json={"source": A, "key": "prog_syllabus", "mode": "replace"})
    assert r.status_code == 409


def test_stop_and_continue(app, client):
    u, p, year = _setup(app)
    login(client, u, p)
    base = f"/department/api/programme/{B}/fill"
    client.post(base + "/job", json={"action": "start", "source": A, "mode": "keep"})
    client.post(base + "/step", json={"source": A, "key": "prog_curriculum", "mode": "keep"})
    client.post(base + "/job", json={"action": "stop"})
    job = _sub(app, year)["programmes"][B]["fill_job"]
    assert job["stopped"] and job["done"] == ["prog_curriculum"]
    # the page carries it, so the mascot offers to carry on
    page = client.get(f"/department/stage/prog_syllabus/{B}").get_data(as_text=True)
    assert '"stopped": true' in page
    assert client.get(base).get_json()["job"]["done"] == ["prog_curriculum"]
    client.post(base + "/job", json={"action": "clear"})
    assert "fill_job" not in _sub(app, year)["programmes"][B]


def test_an_unknown_source_or_step_is_refused(app, client):
    u, p, year = _setup(app)
    login(client, u, p)
    url = f"/department/api/programme/{B}/fill/step"
    assert client.post(url, json={"source": "NOPE", "key": "prog_curriculum"}).status_code == 400
    assert client.post(url, json={"source": A, "key": "dept_info"}).status_code == 400
    assert client.post(f"/department/api/programme/NOPE/fill/step",
                       json={"source": A, "key": "prog_curriculum"}).status_code == 404


def test_each_step_names_the_page_the_walk_opens(app, client):
    u, p, year = _setup(app)
    login(client, u, p)
    info = client.get(f"/department/api/programme/{B}/fill").get_json()
    by = {s["key"]: s for s in info["steps"]}
    assert by["prog_curriculum"]["url"] == f"/department/stage/prog_curriculum/{B}"
    assert by["prog_revision"]["page"] == "prog_revision"
    # the skill mapping is shown on the current Syllabus
    assert by["skills"]["page"] == "prog_syllabus" and by["skills"]["url"].endswith(f"/prog_syllabus/{B}")
    batches = [s for s in info["steps"] if s["key"].startswith("prog_syllabus_b")]
    assert all(s["url"].endswith("?view=syllabus") for s in batches)
    for s in info["steps"]:
        assert client.get(s["url"]).status_code == 200


def test_the_walk_goes_page_by_page_to_a_congratulations():
    import pathlib
    js = (pathlib.Path(__file__).parent.parent / "app/static/js/programme-fill.js").read_text()
    css = (pathlib.Path(__file__).parent.parent / "app/static/css/app.css").read_text()
    stage = (pathlib.Path(__file__).parent.parent / "app/static/js/stage.js").read_text()
    # one click: the choice is saved and the walk goes from page to page
    assert "Fill it — one click" in js and "sessionStorage" in js and "location.href = step.url" in js
    # the mascot hops from box to box, and says where it goes next
    assert "pf-typing" in js and "pf-walker" in js and "Time to go to the next batch" in js
    # Stop, and a congratulations at the end that sends to check and edit
    assert '"Stop"' in js and 'action: "stop"' in js and "Congratulations!" in js and "Check the Curriculum" in js
    # what is typed is saved first; a copied part is not written over on the way out
    assert "window.__stageSave" in stage and "window.__stageHold" in stage and "__stageHold()" in js
    for cls in (".pf-walk", ".pf-walker", ".pf-typing", ".pf-confetti"):
        assert cls in css
    reduced = css.split("/* Fill from another programme: the walk")[1]
    assert "prefers-reduced-motion" in reduced
