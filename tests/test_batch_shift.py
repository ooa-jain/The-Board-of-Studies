"""The batches moved up one year (app/batch_shift.py): 2026–2027 → 2027–2028.
Everything a department entered is still there, under the batch that now has
the same semesters; it happens once; and a page left open meanwhile cannot
save one batch's courses under another."""

import copy
from datetime import datetime, timedelta

import pytest
from test_workflow import login, make_department

YEAR = "2027-28"
AT = datetime(2026, 11, 20, 10)
ENG = {"faculty": "Faculty of Engineering and Technology", "school": "School of Engineering and Technology"}


def _box(sem, code, status="draft", **more):
    return {"status": status, "submitted_at": AT if status == "submitted" else None, **more,
            "data": {"batch_courses": [{"semester": sem, "course_code": code, "course_title": "Course " + code}],
                     "courses": [{"semester": sem, "course_code": code, "course_title": "Course " + code,
                                  "modules": [{"title": "One", "skills": [{"t": "ledger", "k": "emp"}]}]}],
                     "revision_courses": [{"course_code": code, "year_previous": "2024"}]}}


def _old():
    """A programme as it was kept before: the current batch 2026–2027."""
    return {
        "prog_curriculum": {"status": "submitted", "submitted_at": AT, "data": {
            "details": {"degree_level": "UG - 3 Year", "batch": "2026-2029"},
            "semester_structure": [{"semester": 1, "course_code": "26BCM101", "course_title": "Accounts"}]}},
        "prog_syllabus": {"status": "draft", "data": {"courses": [{"course_code": "26BCM101"}]}},
        "prog_syllabus_b2025": _box(3, "25BCM301", "submitted", reopens=2),
        "prog_syllabus_b2024": _box(5, "24BCM501"),
        "prog_syllabus_b2023": _box(7, "23BCM701", "submitted"),
        "prog_syllabus_b2020": _box(1, "20BCM101"),               # a batch no longer shown
    }


def _before(d, programmes=None, **settings):
    """The database as it was: Settings on 2026–2027 and nothing moved."""
    d.settings.update_one({"_id": "app"}, {"$unset": {"batch_shift": ""}, "$set": {
        "current_batch": "2026-2027", "existing_batches": ["2024-2025", "2025-2026"],
        "batch_semesters": {"2024": [5, 6], "2025": [3, 4], "2023": [7], "2020": [1, 2]}, **settings}}, upsert=True)
    if programmes is not None:
        d.submissions.delete_many({"dept_code": "COM"})
        d.submissions.insert_one({"dept_code": "COM", "academic_year": YEAR, "status": "in_progress", "stages": {},
                                  "programmes": programmes})


def _programmes(d, year=YEAR):
    return d.submissions.find_one({"dept_code": "COM", "academic_year": year})["programmes"]


def _run(d):
    from app.batch_shift import run
    run(d, wait=0.01)


def test_every_box_is_under_its_new_year_and_unchanged(dbx):
    old = _old()
    _before(dbx, {"BCMREG": copy.deepcopy(old), "MCMREG": {"prog_syllabus_b2025": _box(3, "25MCM301")}})
    _run(dbx)
    new = _programmes(dbx)["BCMREG"]
    assert set(new) == {"prog_curriculum", "prog_syllabus", "prog_syllabus_b2026", "prog_syllabus_b2025",
                        "prog_syllabus_b2024", "prog_syllabus_b2021"}
    for was in (2025, 2024, 2023, 2020):
        assert new[f"prog_syllabus_b{was + 1}"] == old[f"prog_syllabus_b{was}"]      # status, dates, reopens, answers
    assert new["prog_syllabus"] == old["prog_syllabus"]                              # the current batch: where it was
    assert set(_programmes(dbx)["MCMREG"]) == {"prog_syllabus_b2026"}
    s = dbx.settings.find_one({"_id": "app"})
    assert s["current_batch"] == "2027-2028" and s["existing_batches"] == ["2025-2026", "2026-2027"]
    # 2024–2025's semesters are FET's own, not the 5 and 6 it had before
    assert s["batch_semesters"] == {"2025": [5, 6], "2026": [3, 4], "2021": [1, 2]}
    assert not dbx.settings.find_one({"_id": "batch_shift_lock"})


def test_a_submission_of_another_year_moves_too(dbx):
    _before(dbx, {"BCMREG": _old()})
    dbx.submissions.insert_one({"dept_code": "COM", "academic_year": "2026-27",
                                "programmes": {"BCMREG": {"prog_syllabus_b2025": _box(3, "X1")}}})
    _run(dbx)
    assert set(_programmes(dbx, "2026-27")["BCMREG"]) == {"prog_syllabus_b2026"}


def test_it_moves_once_only(dbx):
    _before(dbx, {"BCMREG": _old()})
    _run(dbx)
    once = _programmes(dbx)
    _run(dbx)                                                    # the next start
    assert _programmes(dbx) == once
    # an earlier batch filled after the move stays where it was put
    dbx.submissions.insert_one({"dept_code": "LAW", "academic_year": YEAR,
                                "programmes": {"LLB": {"prog_syllabus_b2026": _box(3, "L1")}}})
    _run(dbx)
    assert set(dbx.submissions.find_one({"dept_code": "LAW"})["programmes"]["LLB"]) == {"prog_syllabus_b2026"}


def test_a_move_that_stopped_half_way_goes_on(dbx, monkeypatch):
    from app import batch_shift
    _before(dbx, {"BCMREG": _old()})
    dbx.submissions.insert_one({"dept_code": "LAW", "academic_year": YEAR,
                                "programmes": {"LLB": {"prog_syllabus_b2025": _box(3, "L1")}}})
    real, seen = batch_shift._move_submission, []

    def stops(d, _id):
        if seen:
            raise RuntimeError("the server stopped")
        seen.append(_id)
        real(d, _id)
    monkeypatch.setattr(batch_shift, "_move_submission", stops)
    with pytest.raises(RuntimeError):
        _run(dbx)
    # Settings are last: no page shows the new years over a half-moved record
    assert dbx.settings.find_one({"_id": "app"})["current_batch"] == "2026-2027"
    monkeypatch.setattr(batch_shift, "_move_submission", real)
    _run(dbx)
    assert "prog_syllabus_b2026" in _programmes(dbx)["BCMREG"] and "prog_syllabus_b2021" in _programmes(dbx)["BCMREG"]
    assert set(dbx.submissions.find_one({"dept_code": "LAW"})["programmes"]["LLB"]) == {"prog_syllabus_b2026"}


def test_a_worker_waits_for_the_one_moving_and_takes_over_a_stopped_one(dbx):
    import threading
    from app.batch_shift import LOCK, _take_lock
    from app.db import now
    _before(dbx, {"BCMREG": _old()})
    dbx.settings.insert_one({"_id": LOCK, "by": "another", "beat": now()})
    assert _take_lock(dbx, "me") is False
    waiting = threading.Thread(target=_run, args=(dbx,))
    waiting.start()
    waiting.join(0.2)
    assert waiting.is_alive() and "prog_syllabus_b2023" in _programmes(dbx)["BCMREG"]        # nothing touched
    dbx.settings.update_one({"_id": LOCK}, {"$set": {"beat": now() - timedelta(minutes=5)}})  # it had stopped
    waiting.join(10)
    assert not waiting.is_alive() and "prog_syllabus_b2023" not in _programmes(dbx)["BCMREG"]


def test_a_portal_already_on_2027_moves_nothing(dbx):
    _before(dbx, {"BCMREG": _old()}, current_batch="2027-2028", existing_batches=["2024-2025"])
    _run(dbx)
    assert _programmes(dbx)["BCMREG"] == _old()
    s = dbx.settings.find_one({"_id": "app"})
    assert s["existing_batches"] == ["2024-2025"] and s["batch_shift"]["moved"] is False


def test_a_portal_that_never_saved_its_batches_moves(dbx):
    _before(dbx, {"BCMREG": _old()})
    dbx.settings.update_one({"_id": "app"}, {"$unset": {"current_batch": "", "existing_batches": "",
                                                        "batch_semesters": ""}})
    _run(dbx)
    assert "prog_syllabus_b2026" in _programmes(dbx)["BCMREG"]


def test_a_copy_as_it_was_is_kept(dbx):
    _before(dbx, {"BCMREG": _old()})
    _run(dbx)
    _run(dbx)
    kept = dbx.batch_backup_2027.find_one({"dept_code": "COM"})
    assert kept["programmes"]["BCMREG"] == _old()
    assert dbx.batch_backup_2027.find_one({"_id": "settings"})["current_batch"] == "2026-2027"


def test_history_comments_updates_and_last_place_follow(dbx):
    _before(dbx, {"BCMREG": _old()})
    for year in (2024, 2025):
        for col in ("versions", "comments", "files"):
            dbx[col].insert_one({"dept_code": "COM", "stage": f"prog_syllabus_b{year}", "programme_code": "BCMREG",
                                 "n": year})
    dbx.versions.insert_one({"stage": "prog_curriculum", "n": 1, "data": _old()["prog_curriculum"]["data"]})
    dbx.notifications.insert_one({
        "stage": "prog_syllabus_b2025", "stage_title": "Syllabus — Batch of 2025–2026", "text": "x: Batch of 2025–2026",
        "changes": [{"section": "Curriculum — Batch of 2025–2026", "field": "Code"}]})
    dbx.queries.insert_one({"page": "/department/stage/prog_syllabus_b2025/BCMREG", "text": "t"})
    dbx.departments.insert_one({"dept_code": "COM", "last_place": {"year": YEAR, "stage": "prog_syllabus_b2025",
                                                                    "programme_code": "BCMREG"}})
    _run(dbx)
    for col in ("versions", "comments"):
        assert {x["n"]: x["stage"] for x in dbx[col].find({"n": {"$gt": 1}})} == {
            2024: "prog_syllabus_b2025", 2025: "prog_syllabus_b2026"}, col
    # an upload keeps its address; the Office's list names it by its batch now
    f = dbx.files.find_one({"n": 2025})
    assert f["stage"] == "prog_syllabus_b2025" and f["stage_now"] == "prog_syllabus_b2026"
    assert dbx.versions.find_one({"n": 1})["data"]["details"]["batch"] == "2027-2030"
    n = dbx.notifications.find_one({})
    assert n["stage"] == "prog_syllabus_b2026" and "2026–2027" in n["stage_title"] and n["text"].endswith("2026–2027")
    assert n["changes"] == [{"section": "Curriculum — Batch of 2026–2027", "field": "Code"}]
    assert dbx.queries.find_one({})["page"].startswith("/department/stage/prog_syllabus_b2026/")
    assert dbx.departments.find_one({"dept_code": "COM"})["last_place"]["stage"] == "prog_syllabus_b2026"


@pytest.mark.parametrize("degree,typed,after", [
    ("UG - 3 Year", "2026-2029", "2027-2030"),
    ("UG - 4 Year (Honours)", "2026-2030", "2027-2031"),
    ("PG - 2 Year", "2026-2028", "2027-2029"),
    ("UG - 3 Year", "2026-2030", "2026-2030"),                   # not the portal's own: typed, so it stays
    ("UG - 3 Year", "2025-2028", "2025-2028"),
    ("UG - 3 Year", "", "")])
def test_the_batch_in_programme_details(dbx, degree, typed, after):
    prog = _old()
    prog["prog_curriculum"]["data"]["details"] = {"degree_level": degree, "batch": typed}
    _before(dbx, {"BCMREG": prog})
    _run(dbx)
    cur = _programmes(dbx)["BCMREG"]["prog_curriculum"]
    assert cur["data"]["details"] == {"degree_level": degree, "batch": after} and cur["status"] == "submitted"


SHOWN = [("2026–2027", [3, 4]), ("2025–2026", [5, 6])]


@pytest.mark.parametrize("dept,level,want", [
    ({"school": "School of Commerce", "place": "Bangalore"}, "UG - 3 Year", SHOWN),
    ({"school": "School of Commerce", "place": "Kochi"}, "UG - 3 Year", SHOWN),
    ({"school": "School of Law"}, None, SHOWN),
    ({"school": "School of Design, Media and Creative Arts"}, "UG - 4 Year (Honours)", SHOWN),
    ({"school": "School of Commerce"}, "PG - 2 Year", SHOWN[:1]),
    (ENG, "UG - 4 Year (Honours)", SHOWN + [("2024–2025", [7, 8])]),
    (ENG, "PG - 2 Year", SHOWN[:1])])
def test_the_batches_and_semesters_of_each_department(app, dept, level, want):
    from app.db import get_db
    from app.workflow import batches, programme_batches
    with app.app_context():
        for moved in (False, True):                              # a new portal, and one that moved
            if moved:
                _before(get_db())
                _run(get_db())
            assert batches(dept=dept)["current"] == "2027–2028"
            got = programme_batches({"degree_level": level} if level else {}, dept=dept)
            assert [(b["label"], b["semesters"]) for b in got] == want, moved


def test_an_fet_department_finds_its_work_and_fills_semester_8(app, client):
    from app.db import get_db
    u, p = make_department(app, "COM", "Department of Commerce", ENG["school"])
    with app.app_context():
        get_db().departments.update_one({"dept_code": "COM"}, {"$set": ENG})
        old = _old()
        old["prog_syllabus_b2023"]["status"] = "draft"
        _before(get_db(), {"BCMREG": old}, dev_mode=True)
        _run(get_db())
    login(client, u, p)
    for key, code, years in (("b2026", "25BCM301", "2026–2027"), ("b2025", "24BCM501", "2025–2026"),
                             ("b2024", "23BCM701", "2024–2025")):
        page = client.get(f"/department/stage/prog_syllabus_{key}/BCMREG").get_data(as_text=True)
        assert code in page and f"Earlier batch · {years}" in page, key
        assert "2023–2024" not in page
    body = {"batch_courses": [{"semester": n, "course_code": f"24X{n}01", "course_title": "T"} for n in (7, 8, 5)]}
    j = client.post("/department/api/prog_syllabus_b2024/BCMREG/validate?batches=2027", json=body).get_json()
    wrong = [i["message"] for i in j["issues"] if "is not one of this batch" in i["message"]]
    assert len(wrong) == 1 and "semester 5" in wrong[0] and "semesters 7 and 8" in wrong[0]


def test_a_page_left_open_cannot_save_into_another_batch(app, client):
    from app.db import get_db
    u, p = make_department(app, "COM", "Department of Commerce", "School of Commerce")
    with app.app_context():
        _before(get_db(), {"BCMREG": _old()}, dev_mode=True)
        _run(get_db())
    login(client, u, p)
    old_page = "/department/api/prog_syllabus_b2025/BCMREG"
    for what in ("save", "validate", "submit", "reopen"):
        r = client.post(f"{old_page}/{what}", json={"courses": []})
        assert r.status_code == 409 and "Reload this page" in r.get_json()["error"], what
    with app.app_context():
        assert _programmes(get_db())["BCMREG"]["prog_syllabus_b2025"] == _old()["prog_syllabus_b2024"]
    # the page opened now saves, and so does the current batch from a page opened before
    page = client.get("/department/stage/prog_syllabus_b2025/BCMREG").get_data(as_text=True)
    assert '"/department/api/prog_syllabus_b2025/BCMREG/save?batches=2027"' in page
    assert client.post(f"{old_page}/save?batches=2027", json={"courses": []}).get_json()["ok"]
    assert client.post("/department/api/prog_syllabus/BCMREG/save", json={"courses": []}).get_json()["ok"]


def test_it_runs_as_the_portal_starts(monkeypatch):
    import mongomock
    from app import create_app
    from app import db as database
    server = mongomock.MongoClient()
    monkeypatch.setattr(database, "MongoClient", lambda *a, **kw: server)
    application = create_app()
    d = server[application.config["MONGO_DB"]]
    assert d.settings.find_one({"_id": "app"})["batch_shift"]["moved"] is False      # a new portal
    _before(d, {"BCMREG": _old()})
    create_app()
    assert "prog_syllabus_b2026" in _programmes(d)["BCMREG"]
    assert d.settings.find_one({"_id": "app"})["current_batch"] == "2027-2028"
