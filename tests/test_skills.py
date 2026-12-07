"""Skill tags on Course Revision modules (the test department): Claude Haiku
suggests Employability / Entrepreneurship / Skill Development for each
revised module; the department can change them; the Word revision shows them."""

from types import SimpleNamespace

from test_workflow import login, make_department


def test_parse_reads_one_line_a_module():
    from app.skills import parse
    assert parse("1:E,S\n2: N\n3 - s, e, n\nnoise\n9:E", 3) == [
        ["employability", "skill_development"], ["entrepreneurship"],
        ["employability", "entrepreneurship", "skill_development"]]
    assert parse("", 2) == [[], []]


def _fake_client(text, seen):
    def create(**kw):
        seen.update(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking=""),
                                        SimpleNamespace(type="text", text=text)])
    return SimpleNamespace(messages=SimpleNamespace(create=create))


def test_tag_modules_asks_haiku_with_few_tokens(app, monkeypatch):
    from app import skills
    seen = {}
    monkeypatch.setattr(skills, "_client", lambda: _fake_client("1:E\n2:N,S", seen))
    app.config["ANTHROPIC_API_KEY"] = "test-key"
    with app.app_context():
        out = skills.tag_modules("Web Development", ["HTML and CSS " * 100, "Start-up product design"])
    assert out == [["employability"], ["entrepreneurship", "skill_development"]]
    assert seen["model"] == "claude-haiku-5-5"
    # nothing in the settings can change it
    app.config["SKILL_MODEL"] = "claude-opus-5-5"
    with app.app_context():
        skills.tag_modules("X", ["a"])
    assert seen["model"] == "claude-haiku-5-5" and seen["output_config"] == {"effort": "low"}
    assert seen["output_config"] == {"effort": "low"}
    assert seen["max_tokens"] <= 1024
    assert "temperature" not in seen
    # each module's text is cut short
    assert len(seen["messages"][0]["content"]) < 1000


def test_no_key_means_no_check(app):
    from app import skills
    app.config["ANTHROPIC_API_KEY"] = ""
    with app.app_context():
        assert skills.tag_modules("X", ["a"]) is None


def _revision_dept(app, code="TEST"):
    from app.db import get_db
    u, p = make_department(app, code, "Department of Commerce", "Office of Academic Affairs")
    with app.app_context():
        get_db().departments.update_one({"dept_code": code}, {"$set": {"test_mode": "flow", "credit_rules": "flow"}})
    return u, p


def test_split_phrases_keeps_the_text_exactly():
    from app.skills import split_phrases
    t = ("Event – Meaning – Why Event Management? – Analysis of Event, Scope of Event. "
         "Establishing of Policies; Record Keeping Systems.\nComputer Aided Event Management")
    ps = split_phrases(t)
    assert "".join(ps) == t and len(ps) >= 7
    assert ps[0] == "Event – " and ps[-1] == "Computer Aided Event Management"
    long = ", ".join(f"topic {i}" for i in range(80))
    assert "".join(split_phrases(long)) == long and len(split_phrases(long)) == 40


def test_tag_phrases_marks_each_phrase(app, monkeypatch):
    from app import skills
    seen = {}
    monkeypatch.setattr(skills, "_client", lambda: _fake_client("1:E\n2:-\n3:N\n4:S", seen))
    app.config["ANTHROPIC_API_KEY"] = "test-key"
    text = "Industry roles, and so on; Start-up finance. Lab practice"
    with app.app_context():
        spans = skills.tag_phrases("Accounting", text)
    assert "".join(x["t"] for x in spans) == text
    assert [x["k"] for x in spans] == ["employability", "", "entrepreneurship", "skill_development"]
    assert seen["model"] == "claude-haiku-5-5" and seen["output_config"] == {"effort": "low"}
    assert skills.spans_tags(spans) == ["employability", "entrepreneurship", "skill_development"]


def test_the_route_marks_one_module(app, client, monkeypatch):
    from app import skills
    monkeypatch.setattr(skills, "_client", lambda: _fake_client("1:S\n2:N", {}))
    app.config["ANTHROPIC_API_KEY"] = "test-key"
    login(client, *_revision_dept(app))
    page = client.get("/department/stage/prog_revision/BCMREG").get_data(as_text=True)
    assert "/department/api/prog_revision/BCMREG/skills" in page
    r = client.post("/department/api/prog_revision/BCMREG/skills",
                    json={"course_title": "Accounting", "text": "Ledger practice, start-up costing"})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["spans"] == [{"t": "Ledger practice,", "k": "skill_development"},
                                     {"t": " start-up costing", "k": "entrepreneurship"}]
    # nothing written: a clear answer, and no call
    r = client.post("/department/api/prog_revision/BCMREG/skills", json={"text": " "})
    assert r.status_code == 400


def test_the_route_without_a_key(app, client):
    app.config["ANTHROPIC_API_KEY"] = ""
    login(client, *_revision_dept(app))
    page = client.get("/department/stage/prog_revision/BCMREG").get_data(as_text=True)
    assert '"ai": ""' in page                    # colours by hand, no AI check
    r = client.post("/department/api/prog_revision/BCMREG/skills", json={"text": "Ledgers and journals"})
    assert r.status_code == 503 and "unavailable" in r.get_json()["error"]


def test_other_departments_get_no_skill_tags(app, client):
    app.config["ANTHROPIC_API_KEY"] = "test-key"
    login(client, *_revision_dept(app, "COM"))
    page = client.get("/department/stage/prog_revision/BCMREG").get_data(as_text=True)
    assert "skills: null" in page
    r = client.post("/department/api/prog_revision/BCMREG/skills", json={"text": "Ledgers and journals"})
    assert r.status_code == 403


def test_phrases_are_highlighted_in_the_word_revision(app, client):
    import io
    from docx import Document
    from docx.enum.text import WD_COLOR_INDEX
    from app.db import get_db
    from app.docgen import revision_docx
    login(client, *_revision_dept(app))
    text = "Ledgers and journals, start-up finance. Tally lab"
    spans = [{"t": "Ledgers and journals,", "k": "employability"}, {"t": " start-up finance.", "k": "entrepreneurship"},
             {"t": " Tally lab", "k": "skill_development"}]
    body = {"courses": [{"course_code": "C1", "course_title": "Accounting", "semester": 1, "modules": [
        {"previous": "Old", "revised": text, "pct": 40, "pct_manual": True, "skill_spans": spans,
         "skills_text": text, "skills": ["employability", "entrepreneurship", "skill_development"]},
        {"previous": "", "revised": "Not marked yet", "pct": 100, "pct_manual": True}]}]}
    assert client.post("/department/api/prog_revision/BCMREG/save", json=body).get_json()["ok"]
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": "TEST"})
        mods = sub["programmes"]["BCMREG"]["prog_revision"]["data"]["courses"][0]["modules"]
        assert mods[0]["skill_spans"] == spans
        out = revision_docx(get_db(), "TEST", app.config["ACADEMIC_YEAR"], "BCMREG")
    doc = Document(io.BytesIO(out.getvalue()))
    runs = [r for t in doc.tables for row in t.rows for c in row.cells for p in c.paragraphs for r in p.runs]
    marks = {r.text.strip(): r.font.highlight_color for r in runs if r.font.highlight_color}
    assert marks.get("Ledgers and journals,") == WD_COLOR_INDEX.TURQUOISE
    assert marks.get("start-up finance.") == WD_COLOR_INDEX.YELLOW
    assert marks.get("Tally lab") == WD_COLOR_INDEX.BRIGHT_GREEN
    assert "Not marked yet" not in marks
    # the key to the colours, above the course
    legend = {r.text.strip(): r.font.highlight_color for p in doc.paragraphs for r in p.runs if r.font.highlight_color}
    assert legend.get("Employability") == WD_COLOR_INDEX.TURQUOISE
