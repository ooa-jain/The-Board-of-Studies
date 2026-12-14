"""An earlier batch is three pages, as the current batch is — its Curriculum,
Syllabus and Course Revision — in only the semesters Settings asks it for;
and a programme's whole record, every batch, downloads as one ZIP for the
Office (the department sees it, without a download)."""

import io
import zipfile

from test_workflow import login


def _semesters(app, by_year):
    from app.db import get_db
    with app.app_context():
        get_db().settings.update_one({"_id": "app"}, {"$set": {
            "current_batch": "2026-2027", "existing_batches": ["2024-2025", "2025-2026"],
            "batch_semesters": by_year}}, upsert=True)


def _demo(app, client):
    from app import demo_dept
    with app.app_context():
        user, pw = demo_dept.create(app.config["ACADEMIC_YEAR"], app.config["UPLOAD_ROOT"])
    login(client, user, pw)
    client.post("/department/demo/fill-all")
    return "DEMOBBA"


def test_an_earlier_batch_revision_starts_from_its_own_syllabus():
    from app.workflow import batch_revision_rows
    data = {"courses": [
        {"course_code": "24BBA5C01", "course_title": "Strategy", "semester": 5,
         "modules": [{"title": "Basics", "hours": 9, "revised": "What a strategy is"}]},
        {"course_code": "24BBA3C01", "course_title": "Costing", "semester": 3, "modules": []},
    ]}
    rows = batch_revision_rows(data, "2024–2025", "2026", [5, 6])
    assert [r["course_code"] for r in rows] == ["24BBA5C01"]           # only the batch's semesters
    r = rows[0]
    assert r["year_previous"] == "2024" and r["year_latest"] == "2026" and r["prev_code"] == "24BBA5C01"
    assert r["modules"] == [{"previous": "Basics (9 Hrs) — What a strategy is",
                             "revised": "Basics (9 Hrs) — What a strategy is"}]


def test_an_earlier_batch_offers_only_its_semesters(app, client):
    _semesters(app, {"2024": [5, 6], "2025": [3, 4]})
    code = _demo(app, client)
    page = client.get(f"/department/stage/prog_syllabus_b2024/{code}").get_data(as_text=True)
    assert "revision_courses" in page and "Semesters 5 and 6" in page       # its three pages, its semesters
    assert '"batch_semesters": [5, 6]' in page
    assert "Sem 5–6" in page and "Sem 3–4" in page                       # the side menu and the batch switch
    # the side menu heads the current batch's steps with its year, as it does the earlier batches
    assert "Current batch · 2026–2027" in page and "Earlier batches" in page
    # its sample data sits in those semesters, and has its Course Revision
    from app.db import get_db
    with app.app_context():
        data = get_db().submissions.find_one({"dept_code": "DEMO"})["programmes"][code]["prog_syllabus_b2024"]["data"]
    assert data["batch_courses"] and {int(r["semester"]) for r in data["batch_courses"]} <= {5, 6}
    assert data["revision_courses"] and {int(r["semester"]) for r in data["revision_courses"]} <= {5, 6}
    # a course outside them is refused
    bad = dict(data, batch_courses=[dict(data["batch_courses"][0], semester=1)])
    j = client.post(f"/department/api/prog_syllabus_b2024/{code}/validate", json=bad).get_json()
    assert any("semester 1 is not one of this batch's" in i["message"] for i in j["issues"])
    j = client.post(f"/department/api/prog_syllabus_b2024/{code}/validate", json=data).get_json()
    assert not [i for i in j["issues"] if i["level"] == "error"], j["issues"]


def test_a_programme_downloads_every_batch_in_one_zip(app, client):
    _semesters(app, {"2024": [5, 6], "2025": [3, 4]})
    code = _demo(app, client)
    # the department has no download: a copy comes from the Office
    j = client.get(f"/department/api/record?programme={code}").get_json()
    assert "zip" not in j
    assert client.get(f"/department/programme/{code}/report.zip").status_code == 404
    # a submitted part offers "See your submission" beside Review — to see, not to download
    client.post(f"/department/api/prog_syllabus_b2024/{code}/submit", json=next(i for i in j["items"] if i["key"] == "prog_syllabus_b2024")["data"])
    page = client.get(f"/department/stage/prog_syllabus_b2024/{code}").get_data(as_text=True)
    assert "See your submission" in page and "report.zip" not in page and "Download a copy" not in page
    seen = client.get(f"/department/programme/{code}/report?batch=prog_syllabus_b2024&doc=c").get_data(as_text=True)
    assert 'class="gen-doc' in seen and "Curriculum — Batch of 2024–2025" in seen
    assert "Download" not in seen.split("<script")[0]

    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    r = client.get(f"/admin/report/DEMO/{code}/report.zip")
    assert r.status_code == 200 and r.mimetype == "application/zip"
    names = zipfile.ZipFile(io.BytesIO(r.data)).namelist()
    folders = sorted({n.split("/")[1] for n in names})
    # the earlier batches in semester order: Sem 3–4, then Sem 5–6
    assert folders == ["1 Current batch 2026-2027", "2 Earlier batch 2025-2026 (Sem 3-4)",
                       "3 Earlier batch 2024-2025 (Sem 5-6)"]
    for f in folders:
        for doc in ("Curriculum", "Syllabus", "Course Revision"):
            assert any(n.endswith(f"/{f}/{doc}.docx") for n in names), (f, doc)
    # an earlier batch's documents say which batch and semesters, and hold its courses
    from docx import Document
    z = zipfile.ZipFile(io.BytesIO(r.data))
    text = lambda n: "\n".join(p.text for p in Document(io.BytesIO(z.read(n))).paragraphs) + " ".join(
        c.text for t in Document(io.BytesIO(z.read(n))).tables for row in t.rows for c in row.cells)
    cur = next(n for n in names if "3 Earlier batch" in n and n.endswith("Curriculum.docx"))
    assert "Curriculum — Batch of 2024–2025 · Semesters 5 and 6" in text(cur) and "24" in text(cur)
    rev = next(n for n in names if "3 Earlier batch" in n and n.endswith("Course Revision.docx"))
    assert "Batch of 2024–2025" in text(rev)

    # the Office's page offers the download, and the department's ZIP holds every programme's
    page = client.get(f"/admin/report/DEMO/{code}").get_data(as_text=True)
    assert "Download all (ZIP)" in page and "Earlier batch 2024–2025 · Sem 5–6" in page
    r = client.get(f"/admin/report/DEMO/{code}/report.zip")
    assert r.status_code == 200 and len(zipfile.ZipFile(io.BytesIO(r.data)).namelist()) == 9
    r = client.get("/admin/export/DEMO.zip")
    names = zipfile.ZipFile(io.BytesIO(r.data)).namelist()
    assert any(n.startswith(f"Programmes/{code} - ") and n.endswith("Course Revision.docx") for n in names)


def test_a_pg_programme_has_only_the_earlier_batches_within_its_four_semesters(app):
    from app.workflow import programme_batches
    _semesters(app, {"2024": [5, 6], "2025": [3, 4]})
    with app.app_context():
        ug = programme_batches({"level": "UG", "degree_level": "UG - 3 Year"})
        pg = programme_batches({"level": "PG", "degree_level": "PG - 2 Year"})
        one = programme_batches({"level": "PG", "degree_level": "PG - 1 Year"})
    # in semester order: the batch of Sem 3–4 first
    assert [(b["label"], b["semesters"]) for b in ug] == [("2025–2026", [3, 4]), ("2024–2025", [5, 6])]
    assert [(b["label"], b["semesters"]) for b in pg] == [("2025–2026", [3, 4])]
    assert one == []                                   # a 1-year PG: semesters 1 and 2 only


def test_a_pg_programme_s_pages_leave_out_a_batch_of_semesters_5_and_6(app, client):
    from test_workflow import _through_bos_documents
    _through_bos_documents(app, client)
    _semesters(app, {"2024": [5, 6], "2025": [3, 4]})
    client.post("/department/api/prog_curriculum/MCMNEW/save", json={"details": {"degree_level": "PG - 2 Year"}})
    page = client.get("/department/stage/prog_curriculum/MCMNEW").get_data(as_text=True)
    assert "prog_syllabus_b2025/MCMNEW" in page and "prog_syllabus_b2024/MCMNEW" not in page
    assert client.get("/department/stage/prog_syllabus_b2024/MCMNEW").status_code == 404
    b25 = client.get("/department/stage/prog_syllabus_b2025/MCMNEW").get_data(as_text=True)
    assert "Semesters 3 and 4" in b25
    # a UG programme keeps both
    ug = client.get("/department/stage/prog_curriculum/BCMREG").get_data(as_text=True)
    assert "prog_syllabus_b2024/BCMREG" in ug and "prog_syllabus_b2025/BCMREG" in ug


def test_the_earlier_batch_of_semesters_3_and_4_has_the_minor_buckets(app, client):
    _semesters(app, {"2024": [5, 6], "2025": [3, 4]})
    code = _demo(app, client)
    b25 = client.get(f"/department/stage/prog_syllabus_b2025/{code}").get_data(as_text=True)
    b24 = client.get(f"/department/stage/prog_syllabus_b2024/{code}").get_data(as_text=True)
    # Sem 3–4: a Minor Stream row is Minor 1, 2 … with its courses in Annexure I
    assert '"from": "batch_courses"' in b25 and '"key": "minors"' in b25
    assert "Minor / Honours \\u2014 Annexure I \\u00b7 Batch of 2025\\u20132026" in b25
    # Sem 5–6: as it was
    assert '"from": "batch_courses"' not in b24 and '"key": "minors"' not in b24
    # the tabs: Sem 3–4 before Sem 5–6
    assert b25.index("prog_syllabus_b2025/" + code) < b25.index("prog_syllabus_b2024/" + code)

    from app.db import get_db
    with app.app_context():
        data = get_db().submissions.find_one({"dept_code": "DEMO"})["programmes"][code]["prog_syllabus_b2025"]["data"]
    slot = {"semester": 3, "nep_category": "Minor Stream", "course_title": "Minor 1", "slot_id": "m1",
            "l": 3, "t": 1, "p": 0, "e": 0, "credits": 4, "cia": 40, "ese": 60, "total_marks": 100}
    bare = dict(data, batch_courses=list(data["batch_courses"]) + [slot], minors=[])
    j = client.post(f"/department/api/prog_syllabus_b2025/{code}/validate", json=bare).get_json()
    assert any("Minor 1" in i["message"] for i in j["issues"]), j["issues"]    # no courses in it yet
    full = dict(bare, minors=[{"slot_id": "m1", "slot": "Minor 1", "minor_title": "Analytics", "semester": 3,
                               "course_code": "25MN301", "course_title": "Data Analytics", "credits": 4}])
    j = client.post(f"/department/api/prog_syllabus_b2025/{code}/validate", json=full).get_json()
    assert not [i for i in j["issues"] if "Minor 1" in i["message"]], j["issues"]
    assert not [i for i in j["issues"] if i["level"] == "error"], j["issues"]

    # its Curriculum (Word) carries the Annexure
    client.post(f"/department/api/prog_syllabus_b2025/{code}/save", json=full)
    from app.docgen import batch_curriculum_docx
    from docx import Document
    with app.app_context():
        raw = batch_curriculum_docx(get_db(), "DEMO", app.config["ACADEMIC_YEAR"], code, "prog_syllabus_b2025")
    doc = Document(raw)
    text = " ".join(c.text for t in doc.tables for row in t.rows for c in row.cells)
    assert "Annexure – I – Minor" in text and "Data Analytics" in text


def test_a_bucket_s_courses_reach_the_syllabus_and_course_revision(app):
    from app.workflow import course_fill_source, revision_fill_source
    slot = {"semester": 3, "nep_category": "Minor Stream", "course_title": "Minor 1", "slot_id": "m1",
            "l": 3, "t": 1, "p": 0, "e": 0, "credits": 4, "cia": 40, "ese": 60, "total_marks": 100}
    core = {"semester": 3, "nep_category": "Major (Core)", "course_code": "26BC301", "course_title": "Costing",
            "l": 3, "t": 0, "p": 0, "e": 0, "credits": 3, "cia": 40, "ese": 60, "total_marks": 100}
    minors = [{"slot_id": "m1", "slot": "Minor 1", "minor_title": "Data Science", "semester": 3,
               "course_code": "26MN301", "course_title": "Data Analytics", "credits": 4},
              {"slot_id": "m1", "slot": "Minor 1", "minor_title": "Finance", "semester": 3,
               "course_code": "26MN302", "course_title": "Markets", "credits": 4},
              # its bucket row is gone: not a course any more
              {"slot_id": "gone", "slot": "Minor 2", "minor_title": "Finance", "semester": 4,
               "course_code": "26MN401", "course_title": "Old one", "credits": 4}]
    sub = {"programmes": {"BCMX": {"prog_curriculum": {"data": {
        "semester_structure": [core, slot], "minors": minors}}}}}
    with app.app_context():
        fill = {r["course_code"]: r for r in course_fill_source(sub, "BCMX")}
        rev = {r["course_code"]: r for r in revision_fill_source(sub, "BCMX")}
    assert set(fill) == {"26BC301", "26MN301", "26MN302"}
    m = fill["26MN301"]
    assert m["course_title"] == "Data Analytics" and m["track"] == "Minor 1 · Data Science"
    assert str(m["semester"]) == "3" and m["credits"] == 4
    assert {"26MN301", "26MN302"} <= set(rev) and rev["26MN302"]["track"] == "Minor 1 · Finance"

    # a PG programme's Specialisation Elective: the same
    pg = dict(slot, nep_category="Specialisation Elective", course_title="Specialisation Elective 1")
    sub["programmes"]["BCMX"]["prog_curriculum"]["data"]["semester_structure"] = [pg]
    for c in minors:
        c["slot"] = "Specialisation Elective 1"
    with app.app_context():
        fill = {r["course_code"]: r for r in course_fill_source(sub, "BCMX")}
    assert set(fill) == {"26MN301", "26MN302"}
    assert fill["26MN301"]["track"] == "Specialisation Elective 1 · Data Science"
