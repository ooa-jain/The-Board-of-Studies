"""The record can go with only the finished programmes: the others stay out
of it and are submitted on their own later — even once the record is final."""

from test_workflow import approve_both, login


def _demo(app, client):
    from app import demo_dept
    from app.db import get_db
    with app.app_context():
        user, pw = demo_dept.create("2027-28", app.config["UPLOAD_ROOT"])
    login(client, user, pw)
    client.post("/department/demo/fill-all")
    with app.app_context():
        return get_db().submissions.find_one({"dept_code": "DEMO"})


def _empty_programme(app, code):
    """Clear one programme's parts, as if it had not been started."""
    from app.db import get_db
    with app.app_context():
        get_db().submissions.update_one({"dept_code": "DEMO"}, {"$unset": {f"programmes.{code}": ""}})


def test_the_record_goes_with_the_finished_programmes_only(app, client):
    from app.db import get_db
    sub = _demo(app, client)
    left = "DEMOBCA"
    _empty_programme(app, left)

    # one programme submitted on its own: the record panel appears
    j = client.post("/department/api/submit-all?programme=DEMOBBA").get_json()
    assert j["ok"], j
    page = client.get("/department/stage/dept_info").get_data(as_text=True)
    assert 'id="btn-all"' in page and "1 of 3 programmes submitted." in page
    assert "the others can be submitted on their own later" in page

    # the review lists the programme not started apart, not as a failure
    rec = client.get("/department/api/record").get_json()
    later = {i["programme"] for i in rec["items"] if i["later"]}
    assert later == {left}

    approve_both(client)
    j = client.post("/department/api/submit-all").get_json()
    assert j["ok"], j
    assert len(j["later"]) == 1
    assert not any(left in t or "BCA" in t for t in j["done"])
    with app.app_context():
        fresh = get_db().submissions.find_one({"dept_code": "DEMO"})
    assert fresh["status"] == "sealed", "final with the finished programmes"
    assert left not in (fresh.get("programmes") or {}) or not any(
        (v or {}).get("status") == "submitted" for v in fresh["programmes"][left].values())

    # the programme left out is still filled and submitted on its own
    for part in ("prog_curriculum", "prog_syllabus", "prog_revision"):
        data = sub["programmes"][left][part]["data"]
        r = client.post(f"/department/api/{part}/{left}/submit", json=data).get_json()
        assert r["ok"], (part, [i["message"] for i in r.get("issues", []) if i["level"] == "error"][:5])
    with app.app_context():
        fresh = get_db().submissions.find_one({"dept_code": "DEMO"})
    assert fresh["status"] == "sealed", "a later programme does not reopen the final record"
    assert fresh["programmes"][left]["prog_revision"]["status"] == "submitted"


def test_with_no_programme_ready_the_record_says_what_holds_it(app, client):
    _demo(app, client)
    for code in ("DEMOBBA", "DEMOBCOM", "DEMOBCA"):
        _empty_programme(app, code)
    approve_both(client)
    j = client.post("/department/api/submit-all").get_json()
    assert not j["ok"]
    assert j["failed"]["issues"][0]["message"] == "Nothing has been filled in here yet."
    page = client.get("/department/stage/dept_info").get_data(as_text=True)
    assert 'id="btn-all"' not in page
