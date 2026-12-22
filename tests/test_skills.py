"""Skill mapping in the Syllabus of every department: Claude Haiku marks
each course outcome and each module phrase Employability / Entrepreneurship /
Skill Development against the course title; the department can change them;
the Word syllabus shows them. Course Revision no longer has them."""

import re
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
    long = ", ".join(f"topic {i}" for i in range(120))
    assert "".join(split_phrases(long)) == long and len(split_phrases(long)) == 80
    # a long module of 80 topics: each its own phrase, none lumped
    eighty = ", ".join(f"topic {i}" for i in range(80))
    assert len(split_phrases(eighty)) == 80


def test_tag_phrases_marks_each_phrase(app, monkeypatch):
    from app import skills
    seen = {}
    monkeypatch.setattr(skills, "_client", lambda: _fake_client("1:E\n2:-\n3:N\n4:S", seen))
    app.config["ANTHROPIC_API_KEY"] = "test-key"
    text = "Industry roles, and so on; Start-up finance. Lab practice"
    with app.app_context():
        spans = skills.tag_phrases("Accounting", text, "Module of practice")
    assert "".join(x["t"] for x in spans) == text
    # the phrase answered "-" is asked again on its own: none left blank
    assert [x["k"] for x in spans] == ["employability", "employability", "entrepreneurship", "skill_development"]
    assert seen["model"] == "claude-haiku-5-5" and seen["output_config"] == {"effort": "low"}
    assert skills.spans_tags(spans) == ["employability", "entrepreneurship", "skill_development"]
    # judged against the course title, with the module's own title
    asked = seen["messages"][0]["content"]
    assert "Course title: Accounting" in asked and "Module: Module of practice" in asked
    assert "Whole module: Industry roles" in asked
    assert "course" in seen["system"].lower() and "title" in seen["system"].lower()


def test_tag_lines_gives_each_co_one_colour(app, monkeypatch):
    from app import skills
    seen = {}
    monkeypatch.setattr(skills, "_client", lambda: _fake_client("1:S\n2:E\n3:N", seen))
    app.config["ANTHROPIC_API_KEY"] = "test-key"
    cos = ["Apply ledger rules, journals and trial balance", "Prepare for audit roles in industry",
           "Design a start-up's costing"]
    with app.app_context():
        assert skills.tag_lines("Accounting", cos) == ["skill_development", "employability", "entrepreneurship"]
    assert seen["model"] == "claude-haiku-5-5" and seen["output_config"] == {"effort": "low"}
    # whole lines: not cut at the commas
    assert "1. Apply ledger rules, journals and trial balance" in seen["messages"][0]["content"]


def test_the_route_marks_one_module(app, client, monkeypatch):
    from app import skills
    monkeypatch.setattr(skills, "_client", lambda: _fake_client("1:S\n2:N", {}))
    app.config["ANTHROPIC_API_KEY"] = "test-key"
    login(client, *_revision_dept(app))
    page = client.get("/department/stage/prog_syllabus/BCMREG").get_data(as_text=True)
    assert "/department/api/prog_syllabus/BCMREG/skills" in page
    r = client.post("/department/api/prog_syllabus/BCMREG/skills",
                    json={"course_title": "Accounting", "text": "Ledger practice, start-up costing"})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["spans"] == [{"t": "Ledger practice,", "k": "skill_development"},
                                     {"t": " start-up costing", "k": "entrepreneurship"}]
    # nothing written: a clear answer, and no call
    r = client.post("/department/api/prog_syllabus/BCMREG/skills", json={"text": " "})
    assert r.status_code == 400
    # the course outcomes, all together
    r = client.post("/department/api/prog_syllabus/BCMREG/skills",
                    json={"course_title": "Accounting", "lines": ["Apply ledger rules", "Plan a venture"]})
    assert r.status_code == 200 and r.get_json()["tags"] == ["skill_development", "entrepreneurship"]
    # Course Revision has no page of its own (nor skill highlights) now
    assert client.get("/department/stage/prog_revision/BCMREG").status_code == 302
    assert client.post("/department/api/prog_revision/BCMREG/skills", json={"text": "Ledgers"}).status_code in (404, 405)


def test_the_route_without_a_key(app, client):
    app.config["ANTHROPIC_API_KEY"] = ""
    login(client, *_revision_dept(app))
    page = client.get("/department/stage/prog_syllabus/BCMREG").get_data(as_text=True)
    assert '"ai": ""' in page                    # colours by hand, no AI check
    r = client.post("/department/api/prog_syllabus/BCMREG/skills", json={"text": "Ledgers and journals"})
    assert r.status_code == 503 and "unavailable" in r.get_json()["error"]


def test_every_department_programme_and_batch_has_the_skill_mapping(app, client):
    app.config["ANTHROPIC_API_KEY"] = "test-key"
    login(client, *_revision_dept(app, "COM"))
    for code in ("BCMREG", "MCMREG"):                    # UG and PG
        for key in ("prog_syllabus", "prog_syllabus_b2025"):
            page = client.get(f"/department/stage/{key}/{code}").get_data(as_text=True)
            assert f'skills: {{"ai": "/department/api/{key}/{code}/skills"}}' in page, (key, code)
    # the Curriculum has none
    assert "skills: null" in client.get("/department/stage/prog_curriculum/BCMREG").get_data(as_text=True)
    assert client.post("/department/api/prog_curriculum/BCMREG/skills", json={"text": "Ledgers"}).status_code == 404


def test_cos_and_phrases_are_highlighted_in_the_word_syllabus(app, client):
    import io
    from docx import Document
    from docx.enum.text import WD_COLOR_INDEX
    from app.db import get_db
    from app.docgen import revision_docx, syllabus_docx
    login(client, *_revision_dept(app))
    text = "Ledgers and journals, start-up finance. Tally lab"
    spans = [{"t": "Ledgers and journals,", "k": "employability"}, {"t": " start-up finance.", "k": "entrepreneurship"},
             {"t": " Tally lab", "k": "skill_development"}]
    cos = [{"text": "Apply ledger rules", "bloom": "3", "skill": "skill_development", "skill_text": "Apply ledger rules"},
           {"text": "Prepare for audit roles", "bloom": "3", "skill": "employability", "skill_text": "Prepare for audit roles"},
           {"text": "Edited since it was marked", "bloom": "2", "skill": "entrepreneurship", "skill_text": "Old text"}]
    course = {"course_code": "C1", "course_title": "Accounting", "semester": 1, "co_table": cos,
              "outcomes": "\n".join(c["text"] for c in cos), "modules": [
                  {"title": "Books", "hours": 10, "revised": text, "skill_spans": spans, "skills_text": text,
                   "skills": ["employability", "entrepreneurship", "skill_development"]},
                  {"title": "Later", "hours": 5, "revised": "Not marked yet"}]}
    assert client.post("/department/api/prog_syllabus/BCMREG/save", json={"courses": [course]}).get_json()["ok"]
    with app.app_context():
        out = syllabus_docx(get_db(), "TEST", app.config["ACADEMIC_YEAR"], "BCMREG")
    doc = Document(io.BytesIO(out.getvalue()))
    runs = [r for p in doc.paragraphs for r in p.runs] + \
        [r for t in doc.tables for row in t.rows for c in row.cells for p in c.paragraphs for r in p.runs]
    marks = {r.text.strip(): r.font.highlight_color for r in runs if r.font.highlight_color}
    assert marks.get("Ledgers and journals,") == WD_COLOR_INDEX.TURQUOISE
    assert marks.get("start-up finance.") == WD_COLOR_INDEX.YELLOW
    assert marks.get("Tally lab") == WD_COLOR_INDEX.BRIGHT_GREEN
    assert marks.get("Apply ledger rules") == WD_COLOR_INDEX.BRIGHT_GREEN
    assert marks.get("Prepare for audit roles") == WD_COLOR_INDEX.TURQUOISE
    assert "Not marked yet" not in marks and "Edited since it was marked" not in marks
    assert "Ledgers and journals, start-up finance. Tally lab" in "\n".join(p.text for p in doc.paragraphs)
    # the key to the colours, above the COs
    assert marks.get("Employability") == WD_COLOR_INDEX.TURQUOISE

    # the Word revision: plain, no highlights
    rev = {"courses": [{"course_code": "C1", "course_title": "Accounting", "semester": 1, "modules": [
        {"previous": "Old", "revised": text, "pct": 40, "pct_manual": True, "skill_spans": spans, "skills_text": text}]}]}
    assert client.post("/department/api/prog_revision/BCMREG/save", json=rev).get_json()["ok"]
    with app.app_context():
        out = revision_docx(get_db(), "TEST", app.config["ACADEMIC_YEAR"], "BCMREG")
    doc = Document(io.BytesIO(out.getvalue()))
    runs = [r for p in doc.paragraphs for r in p.runs] + \
        [r for t in doc.tables for row in t.rows for c in row.cells for p in c.paragraphs for r in p.runs]
    assert not any(r.font.highlight_color for r in runs)


def test_a_module_gets_its_cos_and_btl_in_the_same_call(app, monkeypatch):
    from app import skills
    seen, calls = {}, []
    def client():
        calls.append(1)
        return _fake_client("1:S\n2:E\nCOs: 1, 3, 9\nBTL: 2", seen)
    monkeypatch.setattr(skills, "_client", client)
    app.config["ANTHROPIC_API_KEY"] = "test-key"
    cos = ["Apply ledger rules", "Prepare for audit roles", "Analyse a start-up's costs"]
    with app.app_context():
        out = skills.map_module("Accounting", "Ledger practice, audit careers", "Books", cos, ["3", "2", "4"])
        # no Bloom levels on the COs: Claude's level
        plain = skills.map_module("Accounting", "Ledger practice, audit careers", "Books", cos, [])
    assert len(calls) == 2
    assert [x["k"] for x in out["spans"]] == ["skill_development", "employability"]
    assert out["cos"] == ["CO1", "CO3"]                  # CO9 does not exist
    assert out["btl"] == "BTL 4 (Analyzing)"             # the higher level of CO1 (3) and CO3 (4)
    assert plain["btl"] == "BTL 2 (Understanding)"
    asked = seen["messages"][0]["content"]
    assert "CO1: Apply ledger rules" in asked and "Course title: Accounting" in asked
    assert seen["model"] == "claude-haiku-5-5" and seen["output_config"] == {"effort": "low"}


def test_the_route_maps_a_module_to_its_cos(app, client, monkeypatch):
    from app import skills
    monkeypatch.setattr(skills, "_client", lambda: _fake_client("1:S\n2:N\nCOs: 2\nBTL: 3", {}))
    app.config["ANTHROPIC_API_KEY"] = "test-key"
    login(client, *_revision_dept(app))
    r = client.post("/department/api/prog_syllabus/BCMREG/skills",
                    json={"course_title": "Accounting", "text": "Ledger practice, start-up costing",
                          "cos": ["Apply ledger rules", "Plan a venture"], "levels": ["", ""]})
    j = r.get_json()
    assert r.status_code == 200 and j["cos"] == ["CO2"] and j["btl"] == "BTL 3 (Applying)"


def test_phrase_answers_with_markdown_or_words_are_read():
    from app.skills import parse_phrases
    assert parse_phrases("**1**: S\nPhrase 2 – E\n3) N\n- 4: S", 4) == [
        "skill_development", "employability", "entrepreneurship", ""]


def test_a_module_answered_all_blank_takes_one_skill_for_the_whole_module(app, monkeypatch):
    """The model left every phrase blank, twice: the whole module's skill is
    given to every phrase with words (as the Office's sample)."""
    from app import skills
    answers = iter(["1:-\n2:-\n3:-\nCOs: 2\nBTL: 3", "1:-", "1:S"])
    calls = []

    def create(**kw):
        calls.append(kw)
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=next(answers))], stop_reason="end_turn")
    monkeypatch.setattr(skills, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=create)))
    app.config["ANTHROPIC_API_KEY"] = "test"
    with app.app_context():
        got = skills.map_module("Event Management", "Event – Meaning – Why Event Management?",
                                "Introduction", ["Recognise events", "Employ knowledge"], ["", ""])
    assert len(calls) == 3
    assert [s["k"] for s in got["spans"]] == ["skill_development"] * 3
    assert got["cos"] == ["CO2"]
    assert calls[0]["max_tokens"] >= 2048
    assert "Whole module: Event – Meaning" in calls[0]["messages"][0]["content"]


def test_every_phrase_of_every_sample_module_is_mapped(app, monkeypatch):
    """The answer skips lines and gives "-": still every phrase of every
    Event Management module gets a skill, and no word is lost."""
    from app import skills
    from app.demo_dept import EVENT_MANAGEMENT

    def create(**kw):
        n = sum(1 for line in kw["messages"][0]["content"].splitlines() if line[:1].isdigit())
        # odd numbers marked, even ones "-", the last left out
        text = "\n".join(f"{i}:{'E' if i % 2 else '-'}" for i in range(1, n))
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn")
    monkeypatch.setattr(skills, "_client", lambda: SimpleNamespace(messages=SimpleNamespace(create=create)))
    app.config["ANTHROPIC_API_KEY"] = "test"
    with app.app_context():
        for title, text in EVENT_MANAGEMENT["modules"]:
            got = skills.map_module("Event Management", text, title)
            assert "".join(x["t"] for x in got["spans"]) == text
            assert all(x["k"] for x in got["spans"] if re.search(r"[A-Za-z]{2}", x["t"]))
        tags = skills.tag_lines("Event Management", EVENT_MANAGEMENT["outcomes"])
        assert all(tags)


def test_the_highlight_animation_is_there():
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    js = (root / "app/static/js/stage.js").read_text(encoding="utf-8")
    css = (root / "app/static/css/app.css").read_text(encoding="utf-8")
    assert "sk-anim" in js and "@keyframes sk-sweep" in css
    # off for reduced motion: some reduced-motion rule names the sweep
    blocks = css.split("prefers-reduced-motion: reduce")[1:]
    assert any(".sk-hl.sk-anim" in b.split("\n}")[0] for b in blocks)
