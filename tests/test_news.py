"""What is new: "Replicate from another programme" told to every department on
its next visits (app/news.py) — a pop-up on up to 5 visits while it is
skipped, stopped once How it works is opened; a ✨ icon beside the bell with a
dot until then; only between 11 and 25 Dec 2026; never for the Office."""
from datetime import date

import pytest

from test_workflow import login, make_department

ID = "replicate-2026-12"
MARK = f"/department/news/{ID}"


@pytest.fixture()
def in_window(monkeypatch):
    from app import news
    monkeypatch.setattr(news, "today", lambda: date(2026, 12, 12))
    return news


def _page(client):
    return client.get("/department/").get_data(as_text=True)


def _new_visit(client):
    with client.session_transaction() as s:
        s.pop("news_visit", None)


def test_a_department_sees_the_news_and_the_icon(app, client, in_window):
    u, p = make_department(app)
    login(client, u, p)
    page = _page(client)
    assert 'id="news-dialog"' in page and 'data-popup="1"' in page and 'data-unread="1"' in page
    assert 'class="erp-news is-unread"' in page and "New: Replicate from another programme" in page
    for words in ("Replicate from another programme", "Skip for now", "See how it works",
                  "Replicate the Curriculum?", "Same course in other programmes", "Replicate all",
                  "nothing is submitted", "/department/help#6", "js/news.js"):
        assert words in page, words
    assert client.get("/static/js/news.js").status_code == 200


def test_it_pops_up_once_a_visit_and_on_five_visits_at_most(app, client, in_window):
    from app.db import get_db
    u, p = make_department(app)
    login(client, u, p)
    for visit in range(1, 6):
        assert 'data-popup="1"' in _page(client), visit
        assert client.post(MARK, json={"do": "shown"}).get_json()["ok"]
        assert 'data-popup="0"' in _page(client), visit        # not again on the same visit
        _new_visit(client)
    with app.app_context():
        assert get_db().users.find_one({"username": u})["news"][ID]["shown"] == 5
    page = _page(client)
    assert 'data-popup="0"' in page and "erp-news is-unread" in page   # skipped 5 times: the icon stays


def test_a_visit_counts_once_and_a_new_day_is_a_new_visit(app, client, in_window, monkeypatch):
    from app.db import get_db
    u, p = make_department(app)
    login(client, u, p)
    client.post(MARK, json={"do": "shown"})
    client.post(MARK, json={"do": "shown"})        # the page left as it opened: sent again
    with app.app_context():
        assert get_db().users.find_one({"username": u})["news"][ID]["shown"] == 1
    assert 'data-popup="0"' in _page(client)
    monkeypatch.setattr(in_window, "today", lambda: date(2026, 12, 13))   # still signed in, the next day
    assert 'data-popup="1"' in _page(client)


def test_how_it_works_opened_stops_it_and_the_dot(app, client, in_window):
    u, p = make_department(app)
    login(client, u, p)
    assert client.post(MARK, json={"do": "read"}).get_json()["ok"]
    _new_visit(client)
    page = _page(client)
    assert 'data-popup="0"' in page and 'data-unread="0"' in page
    assert 'class="erp-news"' in page and "erp-news is-unread" not in page   # the icon, no dot


def test_it_does_not_open_over_who_is_working_the_terms_or_the_intro(app, client, in_window):
    app.config["ASK_PERSON"] = True
    u, p = make_department(app)
    login(client, u, p)
    page = client.get("/department/who").get_data(as_text=True)
    assert 'data-popup="0"' in page and 'id="news-btn"' in page          # the icon, not the pop-up
    client.post("/department/who", data={"name": "Asha Rao", "email": "asha@jain.ac.in", "next": "/department/"})
    assert 'data-popup="1"' in _page(client)


def test_signing_in_again_is_a_new_visit(app, client, in_window):
    u, p = make_department(app)
    login(client, u, p)
    client.post(MARK, json={"do": "shown"})
    assert 'data-popup="0"' in _page(client)
    client.get("/logout")
    login(client, u, p)
    assert 'data-popup="1"' in _page(client)


def test_only_between_the_11th_and_the_25th(app, client, monkeypatch):
    from app import news
    u, p = make_department(app)
    login(client, u, p)
    for day, on in ((date(2026, 12, 10), False), (date(2026, 12, 11), True), (date(2026, 12, 25), True),
                    (date(2026, 12, 26), False)):
        monkeypatch.setattr(news, "today", lambda d=day: d)
        page = _page(client)
        assert ('id="news-dialog"' in page) is on and ('id="news-btn"' in page) is on, day
    assert client.post(MARK, json={"do": "read"}).status_code == 404     # over: nothing to mark


def test_never_for_the_office(app, client, in_window):
    from app.db import get_db
    make_department(app)
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    assert 'id="news-btn"' not in client.get("/admin/").get_data(as_text=True)
    # the Office editing the department: no pop-up, no icon, nothing kept
    client.post("/admin/departments/COM/edit-as", data={"next": "/department/"})
    page = _page(client)
    assert 'id="news-dialog"' not in page and 'id="news-btn"' not in page
    assert client.post(MARK, json={"do": "read"}).get_json()["ok"]
    with app.app_context():
        assert not any("news" in x for x in get_db().users.find())


def test_unknown_news_or_action(app, client, in_window):
    u, p = make_department(app)
    login(client, u, p)
    assert client.post("/department/news/something-else", json={"do": "read"}).status_code == 404
    assert client.post(MARK, json={"do": "delete"}).status_code == 400
