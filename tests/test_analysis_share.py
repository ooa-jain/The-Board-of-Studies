"""The Office's analysis: who has started filling, its share link and its PDF."""

import re

from test_workflow import DEPT_INFO_OK, login, make_department


def _admin(app, client):
    client.get("/logout")
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])


def _two(app, client):
    u, p = make_department(app)
    make_department(app, code="ENG", name="Department of English")
    login(client, u, p)
    client.post("/department/api/dept_info/submit", json=DEPT_INFO_OK)
    _admin(app, client)


def _link(client, place="both"):
    client.post("/admin/analysis/share", data={"place": place})
    page = client.get("/admin/analysis/report").get_data(as_text=True)
    row = f"<b>{place.capitalize()}</b>"
    return "/share/a/" + re.search(r"/share/a/([\w-]+)", page.split(row)[1] if row in page.split('id="share"')[1].split("<dialog")[0] else page).group(1)


def _column(page, key):
    return page.split(f'ar-fill-c is-{key}"')[1].split("</ul>")[0]


def test_it_says_who_has_started_and_who_has_not(app, client):
    _two(app, client)
    page = client.get("/admin/analysis/report").get_data(as_text=True)
    assert "1 department has started" in page
    assert "Department of English" in _column(page, "not_started")
    assert "Department of English" not in _column(page, "in_progress")
    assert "1/4 stages" in _column(page, "in_progress")


def test_the_share_link_opens_without_signing_in_and_can_be_stopped(app, client):
    _two(app, client)
    assert "/share/a/" not in client.get("/admin/analysis/report").get_data(as_text=True)     # none until asked for
    link = _link(client)
    assert _link(client) == link                       # pressing again keeps the one link
    client.get("/logout")
    page = client.get(link).get_data(as_text=True)
    assert "Department of English" in page and "Who has started filling" in page
    assert "/admin/" not in page and "Last signed in" not in page and "never signed in" not in page.lower()
    assert client.get("/admin/analysis/report").status_code == 302
    _admin(app, client)
    client.post("/admin/analysis/share", data={"stop": "1"})
    client.get("/logout")
    assert client.get(link).status_code == 404 and client.get(link + "/pdf").status_code == 404
    assert client.get("/share/a/nothing").status_code == 404
    assert client.post("/admin/analysis/share").status_code == 302      # not for the public


def test_the_link_keeps_to_the_departments_it_was_made_for(app, client):
    from app.db import get_db
    _two(app, client)
    link = _link(client)
    with app.app_context():
        get_db().analysis_shares.update_one({}, {"$set": {"codes": ["ENG"]}})
    client.get("/logout")
    page = client.get(link).get_data(as_text=True)
    assert "Department of English" in page and "0 departments have started" in page


def test_team_only_share_links_ask_for_a_sign_in(app, client):
    from app import db
    _two(app, client)
    link = _link(client)
    with app.app_context():
        db.get_db().settings.update_one({"_id": "app"}, {"$set": {"share_links": "team"}}, upsert=True)
        db.forget_cached()
    assert client.get(link).status_code == 200         # the admin
    client.get("/logout")
    assert client.get(link).status_code == 302


def test_the_pdf(app, client):
    import pypdfium2
    _two(app, client)
    link = _link(client)
    for url in ("/admin/analysis/report.pdf", link + "/pdf"):
        r = client.get(url)
        assert r.mimetype == "application/pdf" and ".pdf" in r.headers["Content-Disposition"]
        text = "".join(p.get_textpage().get_text_range() for p in pypdfium2.PdfDocument(r.data))
        assert "progress report" in text and "Department of English" in text and "Yet to fill" in text


# ---- Bangalore, Kochi or both

def _places(app, client):
    from app.db import get_db
    u, p = make_department(app)
    make_department(app, code="KOC", name="Department of Marine Studies")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "KOC"}, {"$set": {"place": "Kochi", "campus": "Kochi Campus"}})
        get_db().departments.update_many({"dept_code": {"$ne": "KOC"}}, {"$set": {"place": "Bangalore"}})
        home = get_db().departments.find_one({"dept_code": {"$ne": "KOC"}})["dept_name"]
    login(client, u, p)
    client.post("/department/api/dept_info/submit", json=DEPT_INFO_OK)
    _admin(app, client)
    return home, "Department of Marine Studies"


def _choose(client, place):
    client.get("/admin/place", query_string={"to": place, "next": "/admin/analysis/report"})


def _pdf_text(r):
    import pypdfium2
    return " ".join("".join(p.get_textpage().get_text_range() for p in pypdfium2.PdfDocument(r.data)).split())


def test_the_analysis_of_one_place_or_both(app, client):
    blr, koc = _places(app, client)
    page = client.get("/admin/analysis/report").get_data(as_text=True)
    assert blr in page and koc in page and "Bangalore and Kochi" in page
    kochi = page.split('id="places"')[1].split("</section>")[0].split("<h3>Kochi")[1]
    assert "0%</b> completed" in kochi and "<dt>Yet to fill</dt><dd>1</dd>" in kochi
    _choose(client, "Kochi")
    page = client.get("/admin/analysis/report").get_data(as_text=True)
    assert koc in page and blr not in page and "| Kochi |" in page and 'id="places"' not in page
    assert ">Both</a>" in page                       # the way back
    r = client.get("/admin/analysis/report.pdf")
    text = _pdf_text(r)
    assert "Report-Kochi-" in r.headers["Content-Disposition"]
    assert "progress report, Kochi" in text and koc in text and blr not in text
    _choose(client, "")
    assert "progress report, Bangalore and Kochi" in _pdf_text(client.get("/admin/analysis/report.pdf"))


def test_a_link_for_both_lets_the_reader_choose(app, client):
    blr, koc = _places(app, client)
    link = _link(client)
    client.get("/logout")
    page = client.get(link).get_data(as_text=True)
    assert blr in page and koc in page and "place=Kochi" in page
    page = client.get(link + "?place=Kochi").get_data(as_text=True)
    assert koc in page and blr not in page
    text = _pdf_text(client.get(link + "/pdf?place=Bangalore"))
    assert blr in text and koc not in text
    assert blr in client.get(link + "?place=Mars").get_data(as_text=True)


def test_a_link_for_kochi_keeps_to_kochi(app, client):
    from app.db import get_db
    blr, koc = _places(app, client)
    both = _link(client)
    link = _link(client, "Kochi")
    assert link != both
    client.get("/logout")
    for q in ("", "?place=Bangalore"):
        page = client.get(link + q).get_data(as_text=True)
        assert koc in page and blr not in page and "ar-choose" not in page
    assert blr not in _pdf_text(client.get(link + "/pdf?place=Bangalore"))
    # a department that joins Kochi later is in it
    make_department(app, code="NEW", name="Department of Ship Design")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "NEW"}, {"$set": {"place": "Kochi"}})
    assert "Department of Ship Design" in client.get(link).get_data(as_text=True)


def test_a_link_kept_the_older_way_still_opens_and_stops(app, client):
    from app.db import get_db
    blr, koc = _places(app, client)
    with app.app_context():
        get_db().analysis_shares.insert_one({"token": "older", "year": "2027-28", "codes": ["KOC"]})
    page = client.get("/share/a/older").get_data(as_text=True)
    assert koc in page and blr not in page
    _choose(client, "Kochi")
    assert "/share/a/older" in client.get("/admin/analysis/report").get_data(as_text=True)
    client.post("/admin/analysis/share", data={"stop": "1", "place": "Kochi"})
    assert client.get("/share/a/older").status_code == 404


def test_the_shared_report_gives_every_department_in_full(app, client):
    from app.workflow import save_draft
    _two(app, client)
    with app.app_context():
        save_draft("COM", "2027-28", "prog_curriculum", {"semester_structure": [
            {"semester": 1, "course_code": "C1", "course_title": "Accounts", "credits": 4},
            {"semester": 2, "course_code": "C2", "course_title": "Audit", "credits": 3}]}, "BCMREG")
    link = _link(client)
    client.get("/logout")
    page = client.get(link).get_data(as_text=True)
    com = page.split('id="details"')[1].split('<details class="ar-dept"')
    com = next(x for x in com if "<b>Department of Commerce</b>" in x)
    assert "Department Information" in com and "Pre-BoS" in com and "Completed" in com
    row = com.split("<small>BCMREG</small>")[1].split("</tr>")[0]
    assert 'data-label="Courses">2</td>' in row and 'data-label="Credits">7</td>' in row and "In progress" in row and "Yet to fill" in row
    assert "Batch 20" in com
    # a department that has saved nothing still lists its programmes
    eng = next(x for x in page.split('<details class="ar-dept"') if "<b>Department of English</b>" in x)
    assert "Yet to fill" in eng
    text = _pdf_text(client.get(link + "/pdf"))
    assert "Department details" in text and "(BCMREG)" in text and "Curriculum" in text


def test_it_asks_which_place_before_sharing(app, client):
    from app.db import get_db
    _places(app, client)
    page = client.get("/admin/analysis/report").get_data(as_text=True)
    ask = page.split('id="share-ask"')[1].split("</dialog>")[0]
    assert all(f'value="{v}"' in ask for v in ("both", "Bangalore", "Kochi"))
    r = client.post("/admin/analysis/share", follow_redirects=True)          # nothing chosen: nothing made
    assert "Choose what to share" in r.get_data(as_text=True)
    with app.app_context():
        assert get_db().analysis_shares.count_documents({}) == 0
    both, kochi = _link(client), _link(client, "Kochi")
    assert both != kochi
    ask = client.get("/admin/analysis/report").get_data(as_text=True).split('id="share-ask"')[1].split("</dialog>")[0]
    assert 'value="Bangalore"' in ask and 'value="Kochi"' not in ask        # only what has no link yet
    client.post("/admin/analysis/share", data={"stop": "1", "place": "Kochi"})
    assert client.get(kochi).status_code == 404 and client.get(both).status_code == 200


def test_the_report_is_short_and_says_what_is_to_come(app, client):
    from app.db import get_db
    _two(app, client)
    with app.app_context():
        get_db().departments.update_one({"dept_code": "ENG"}, {"$set": {"campus": "Jain Global Campus - Kanakapura"}})
    link = _link(client)
    pages = [client.get(u).get_data(as_text=True) for u in ("/admin/analysis/report", link)]
    for page in pages:
        first = page.split('class="ad-kpi"')[1]
        assert "Progress" in first and "% yet to finish" in first and " of " not in first
        assert "Furthest ahead: Department of Commerce." in page and "1 department yet to fill: Department of English." in page
        # the two spellings of the campus are one row, by its short name
        assert page.count('title="FET Campus"') == 1 and "Global Campus" not in page
    for text in pages + [_pdf_text(client.get(link + "/pdf"))]:
        body = text.split("Key findings")[1].lower()
        for word in ("filed nothing", "slowest", "trails", "needs attention", "not started", "sent back", "never signed"):
            assert word not in body, word
    with app.app_context():
        assert get_db().departments.find_one({"dept_code": "ENG"})["campus"] == "Jain Global Campus - Kanakapura"
    assert "Not started" in client.get("/admin/").get_data(as_text=True)        # Home keeps its words


def test_more_departments_yet_to_fill_open_as_a_list(app, client):
    names = [f"Department of Subject {i}" for i in range(6)]
    for i, name in enumerate(names):
        make_department(app, code=f"S{i}", name=name)
    _admin(app, client)
    link = _link(client)
    for url in ("/admin/analysis/report", link):
        page = client.get(url).get_data(as_text=True)
        more = page.split('class="ar-more"')[1].split("</details>")[0]
        assert "and 2 more</span>" in more
        for i, name in enumerate(names):
            assert f'<a href="#dept-S{i}">{name}</a>' in more and f'id="dept-S{i}"' in page
    assert "and 2 more." in _pdf_text(client.get(link + "/pdf"))


def test_the_total_number_of_departments_is_not_on_the_report(app, client):
    from app.db import get_db
    u, p = make_department(app)
    for i in range(16):
        make_department(app, code=f"T{i}", name=f"Department of Topic {chr(65 + i)}")
    with app.app_context():
        get_db().departments.update_one({"dept_code": "T0"}, {"$set": {"place": "Kochi", "campus": "Kochi Campus"}})
    login(client, u, p)
    client.post("/department/api/dept_info/submit", json=DEPT_INFO_OK)
    _admin(app, client)
    link = _link(client)
    pages = [client.get(x).get_data(as_text=True) for x in ("/admin/analysis/report", link)]
    text = _pdf_text(client.get(link + "/pdf"))
    for shown in pages + [text]:
        for total in ("17 dep", "of 17", "/17", "Overall,", "Departments completed"):
            assert total not in shown, total
        assert "16 departments yet to fill" in shown
    assert "Pre-BoS 0% 0% 0% 100%" in text
    assert '<span class="ad-kpi-l">In progress</span><b>1</b>' in pages[1] and "1 department has started" in pages[1]
    assert '<div class="cx-sval"><b>6%</b></div>' in pages[1]             # 1 of the 17
    assert "of 17" in client.get("/admin/").get_data(as_text=True)          # Home keeps its counts


def test_every_analysis_download_leaves_the_loading_screen_off():
    """A download never opens a page, so the loading screen would stay up."""
    import re
    from pathlib import Path
    pages = Path(__file__).parent.parent / "app" / "templates"
    for name in ("admin/analysis_report.html", "share/analysis.html"):
        links = re.findall(r"<a\b[^>]*analysis_pdf[^>]*>", (pages / name).read_text(encoding="utf-8"))
        assert links and all("data-no-loader" in a for a in links), name
