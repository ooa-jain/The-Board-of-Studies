"""Admin › Track based rules: each department files its curriculum in one of
three modes — UGC (no track), UGC (with track), Non-UGC (with track). A slot
row in the programme structure (Minor 1, Track Specialisation 1 …) lists its
courses in the annexure, linked by slot_id."""

import io
import json

from test_workflow import login, make_department


def _admin(app, client):
    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])


def _stage(client, code="BCACOM"):
    page = client.get(f"/department/stage/prog_curriculum/{code}").get_data(as_text=True)
    return json.loads(page.split('id="stage-def" type="application/json">')[1].split("</script>")[0])


# Tracks and Sub-tracks are a BCA programme's only: the department offers a BCA and a B.Com
MASTER = [{"programme_code": "BCACOM", "programme_name": "Bachelor of Computer Applications", "degree": "UG"},
          {"programme_code": "BCMREG", "programme_name": "Bachelor of Commerce", "degree": "UG"}]


def _set(app, code, mode):
    from app.db import get_db
    with app.app_context():
        get_db().departments.update_one({"dept_code": code}, {"$set": {
            "track_mode": mode, "credit_rules": "flow" if mode in ("flow", "flow_plain") else "ugc",
            "programmes_master": MASTER}})


def _row(sem, cat, code, title, **extra):
    return {"semester": sem, "nep_category": cat, "course_code": code, "course_title": title,
            "l": 3, "t": 0, "p": 0, "e": 0, "credits": 3, "cia": 50, "ese": 50, "total_marks": 100, **extra}


def test_mode_defaults_follow_the_ugc_rule():
    from app.schema import has_tracks, slot_kind, track_mode
    assert track_mode({"credit_rules": "ugc"}) == "ugc"
    assert track_mode({"credit_rules": "flow"}) == "flow"
    assert track_mode({"credit_rules": "ugc", "track_mode": "ugc_tracks"}) == "ugc_tracks"
    # a stored mode that contradicts the UGC rule falls back to the rule
    assert track_mode({"credit_rules": "flow", "track_mode": "ugc"}) == "flow"
    assert not has_tracks({"credit_rules": "ugc"}) and has_tracks({"credit_rules": "flow"})
    assert slot_kind("ugc")["label"] == "Minor" and not slot_kind("ugc")["tracks"]
    assert slot_kind("ugc_tracks")["label"] == "Minor" and slot_kind("ugc_tracks")["tracks"]
    assert slot_kind("flow")["label"] == "Track Specialisation"
    # School of Design: No UGC, and no tracks — DSE slots — unless the Office sets one
    design = {"credit_rules": "flow", "school": "School of Design", "faculty": "Faculty of Design"}
    assert track_mode(design) == "flow_plain"
    assert track_mode({**design, "track_mode": "flow"}) == "flow"


def test_slot_rows_are_numbered_in_order():
    from app.schema import slot_rows
    rows = [_row(5, "Minor Stream", "", "Minor 1", slot_id="a"), _row(5, "Major (Core)", "C1", "Core"),
            _row(6, "Minor Stream", "", "", slot_id="b")]
    assert [(i, label) for i, label, _ in slot_rows(rows, "ugc")] == [("a", "Minor 1"), ("b", "Minor 2")]


def test_admin_track_based_rules_lists_by_school_and_saves(app, client):
    from app.db import get_db
    make_department(app, "COM", "Department of Commerce", "School of Commerce")
    make_department(app, "ENG", "Department of English", "School of Humanities")
    _admin(app, client)
    page = client.get("/admin/rules-tracks").get_data(as_text=True)
    assert "Track based rules" in page and "School of Commerce" in page and "School of Humanities" in page
    for label in ("UGC — no track", "UGC — with track", "Non-UGC — with track"):
        assert label in page
    client.post("/admin/rules-tracks", data={"mode.COM": "ugc_tracks", "mode.ENG": "flow"})
    with app.app_context():
        com = get_db().departments.find_one({"dept_code": "COM"})
        eng = get_db().departments.find_one({"dept_code": "ENG"})
        assert com["track_mode"] == "ugc_tracks" and com["credit_rules"] == "ugc"
        assert eng["track_mode"] == "flow" and eng["credit_rules"] == "flow"
        assert get_db().audit.find_one({"action": "rules_tracks.flow"})
    # nonsense is ignored
    client.post("/admin/rules-tracks", data={"mode.COM": "nonsense"})
    with app.app_context():
        assert get_db().departments.find_one({"dept_code": "COM"})["track_mode"] == "ugc_tracks"


def test_a_department_cannot_open_track_based_rules(app, client):
    login(client, *make_department(app, "COM", "Department of Commerce", "School of Commerce"))
    r = client.get("/admin/rules-tracks")
    assert r.status_code in (302, 403)


def test_each_mode_has_its_own_annexure_and_slot(app, client):
    u, p = make_department(app, "COM", "Department of Commerce", "School of Commerce")
    expect = {"ugc": ("minors", "Minor", False), "ugc_tracks": ("dse_basket", "Minor", True),
              "flow": ("dse_basket", "Track Specialisation", True)}
    for mode, (section, label, tracks) in expect.items():
        _set(app, "COM", mode)
        client.get("/logout")
        login(client, u, p)
        stage = _stage(client)
        keys = [s["key"] for s in stage["sections"]]
        assert section in keys, mode
        assert ("minors" in keys) == (mode == "ugc"), mode
        assert stage["slots"]["label"] == label and stage["slots"]["tracks"] is tracks
        assert stage["slots"]["section"] == section
        sec = next(s for s in stage["sections"] if s["key"] == section)
        assert "slot" in [c["name"] for c in sec["columns"]]
        if mode == "ugc_tracks":
            assert sec["title"].startswith("Minor Tracks")
        if mode == "flow":
            assert sec["title"].startswith("DSE Tracks")


def test_slot_checks_by_slot_id(app, client):
    login(client, *make_department(app, "COM", "Department of Commerce", "School of Commerce"))
    _set(app, "COM", "ugc")
    body = {"semester_structure": [_row(5, "Minor Stream", "", "Minor 1", slot_id="a"),
                                   _row(6, "Minor Stream", "", "Minor 2", slot_id="b")],
            "minors": [{"minor_title": "Analytics", "course_code": "M1", "course_title": "Data", "semester": 5,
                        "credits": 4, "slot_id": "a", "slot": "Minor 1"},
                       {"minor_title": "Analytics", "course_code": "M9", "course_title": "Gone", "semester": 7,
                        "credits": 3, "slot_id": "zzz", "slot": "Minor 3"}]}
    issues = client.post("/department/api/prog_curriculum/BCACOM/validate", json=body).get_json()["issues"]
    text = " ".join(i.get("message", "") for i in issues)
    assert "Minor 2" in text and "no courses yet" in text
    assert "Gone" in text or "no longer" in text.lower()
    assert "credits" in text.lower()
    assert all(i.get("level", "warning") != "error" for i in issues if "slot" in i.get("message", "").lower())


def test_word_annexure_heading_and_slot_column_follow_the_mode(app, client):
    from docx import Document
    from app.db import get_db
    from app.docgen import curriculum_docx
    login(client, *make_department(app, "COM", "Department of Commerce", "School of Commerce"))
    _set(app, "COM", "ugc_tracks")
    client.post("/department/api/prog_curriculum/BCACOM/save", json={
        "details": {"dse_tracks": {"Professional": ["Data Engineering"]}},
        "semester_structure": [_row(5, "Minor Stream", "", "Minor 1", slot_id="a")],
        "dse_basket": [{"elective_track": "Professional", "elective_subtrack": "Data Engineering", "semester": 5,
                        "course_code": "DE1", "course_title": "Pipelines", "credits": 3,
                        "slot_id": "a", "slot": "Minor 1"}]})
    with app.app_context():
        out = curriculum_docx(get_db(), "COM", app.config["ACADEMIC_YEAR"], "BCACOM")
    text = "\n".join(c.text for t in Document(io.BytesIO(out.getvalue())).tables
                     for row in t.rows for c in row.cells)
    assert "Minor Tracks" in text and "Pipelines" in text and "Slot" in text and "Minor 1" in text


def test_non_ugc_no_track_is_dse_slots_and_a_dse_annexure(app, client):
    from app.schema import slot_kind, track_mode
    assert track_mode({"credit_rules": "flow", "track_mode": "flow_plain"}) == "flow_plain"
    assert track_mode({"credit_rules": "ugc", "track_mode": "flow_plain"}) == "ugc"
    assert slot_kind("flow_plain")["label"] == "DSE" and slot_kind("flow_plain")["section"] == "minors"
    make_department(app, "COM", "Department of Commerce", "School of Commerce")
    _admin(app, client)
    client.post("/admin/rules-tracks", data={"mode.COM": "flow_plain"})
    from app.db import get_db
    with app.app_context():
        d = get_db().departments.find_one({"dept_code": "COM"})
        assert d["track_mode"] == "flow_plain" and d["credit_rules"] == "flow"
    assert "Non-UGC — no track" in client.get("/admin/rules-tracks").get_data(as_text=True)
    client.get("/logout")
    login(client, "com", "DeptPassword1!")
    stage = _stage(client, "BCMREG")
    assert stage.get("flow") is True and not stage.get("tracks")
    assert stage["slots"]["label"] == "DSE" and stage["slots"]["section"] == "minors"
    sec = next(s for s in stage["sections"] if s["key"] == "minors")
    assert sec["title"] == "DSE — Annexure I"
    assert "dse_basket" not in [s["key"] for s in stage["sections"]]
    details = next(s for s in stage["sections"] if s["key"] == "details")
    assert next(f for f in details["fields"] if f["name"] == "minor_streams")["label"] == "DSE streams"


def test_non_ugc_no_track_word_annexure(app, client):
    from docx import Document
    from app.db import get_db
    from app.docgen import curriculum_docx
    from app.schema import DSE
    login(client, *make_department(app, "COM", "Department of Commerce", "School of Commerce"))
    _set(app, "COM", "flow_plain")
    client.post("/department/api/prog_curriculum/BCACOM/save", json={
        "details": {"minor_streams": ["Data Science"]},
        "semester_structure": [_row(5, DSE, "", "DSE 1", slot_id="a")],
        "minors": [{"minor_title": "Data Science", "course_code": "DS1", "course_title": "Learning from Data",
                    "semester": 5, "credits": 3, "slot_id": "a", "slot": "DSE 1"}]})
    with app.app_context():
        out = curriculum_docx(get_db(), "COM", app.config["ACADEMIC_YEAR"], "BCACOM")
    text = "\n".join(c.text for t in Document(io.BytesIO(out.getvalue())).tables
                     for row in t.rows for c in row.cells)
    assert "Annexure – I – DSE" in text and "Learning from Data" in text and "DSE 1" in text
