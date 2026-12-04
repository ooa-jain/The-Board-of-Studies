"""The Semester Readiness portal checks BoS department logins (app/sso.py)."""

KEY = "test-shared-key-0123456789"


def _dept(app, active=True):
    from app.db import get_db, hash_password, now
    with app.app_context():
        db = get_db()
        db.departments.insert_one({"dept_code": "CSE-JGC", "dept_name": "Department of Computer Science and Engineering",
                                   "campus": "Jain Global Campus", "place": "Bangalore", "active": True,
                                   "username": "BNG_fet_cse", "created_at": now()})
        db.users.insert_one({"username": "BNG_fet_cse", "password": hash_password("k7m2x9p4qa"),
                             "role": "department", "dept_code": "CSE-JGC", "active": active})


def _check(client, username, password, key=KEY):
    headers = {"X-SSO-Key": key} if key is not None else {}
    return client.post("/api/sso/check", json={"username": username, "password": password}, headers=headers)


def test_without_the_key_nothing_is_answered(app, client):
    _dept(app)
    assert _check(client, "BNG_fet_cse", "k7m2x9p4qa").status_code == 403      # no key set at all
    app.config["SSO_SHARED_KEY"] = KEY
    assert _check(client, "BNG_fet_cse", "k7m2x9p4qa", key=None).status_code == 403
    assert _check(client, "BNG_fet_cse", "k7m2x9p4qa", key="wrong").status_code == 403


def test_the_right_password_gives_the_department(app, client):
    _dept(app)
    app.config["SSO_SHARED_KEY"] = KEY
    r = _check(client, "bng_FET_cse", "k7m2x9p4qa")
    body = r.get_json()
    assert r.status_code == 200 and body["ok"] is True
    assert body["username"] == "BNG_fet_cse" and body["dept_code"] == "CSE-JGC"
    assert body["dept_name"] == "Department of Computer Science and Engineering"
    assert body["place"] == "Bangalore" and "password" not in body
    assert _check(client, "BNG_fet_cse", "wrong-one").get_json() == {"ok": False}
    assert _check(client, "nobody", "k7m2x9p4qa").get_json() == {"ok": False}


def test_a_switched_off_login_and_the_admin_do_not_pass(app, client):
    _dept(app, active=False)
    app.config["SSO_SHARED_KEY"] = KEY
    assert _check(client, "BNG_fet_cse", "k7m2x9p4qa").get_json()["ok"] is False
    assert _check(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"]).get_json()["ok"] is False


def test_ten_wrong_passwords_and_it_waits(app, client):
    _dept(app)
    app.config["SSO_SHARED_KEY"] = KEY
    for _ in range(10):
        _check(client, "BNG_fet_cse", "wrong-one")
    r = _check(client, "BNG_fet_cse", "k7m2x9p4qa")
    assert r.status_code == 429 and r.get_json()["ok"] is False
