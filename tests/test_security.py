"""The security assessment's findings, kept fixed: the login waits after too
many wrong passwords, changes must come from the portal's own pages, the
browser is told the safe headers, ?next= stays on this site, one department
cannot open another's files, nothing typed runs as an Excel formula, and a
"zip bomb" upload is not opened."""

import io
import zipfile

from test_workflow import login, make_department


def _signed_in(client):
    return client.get("/department/").status_code == 200


def test_ten_wrong_passwords_then_a_wait(app, client):
    u, p = make_department(app)
    for _ in range(10):
        r = login(client, u, "wrong-password")
        assert r.status_code == 302
    # the right password, but too soon: not signed in, told to wait
    r = login(client, u, p)
    assert not _signed_in(client)
    page = client.get("/").get_data(as_text=True)
    assert "Too many attempts" in page
    # a made-up username is treated the same way (no hint which exist)
    for _ in range(10):
        login(client, "nobody.here", "x")
    login(client, "nobody.here", "x")
    assert "Too many attempts" in client.get("/").get_data(as_text=True)
    # another department is not held up
    u2, p2 = make_department(app, "ECO", "Department of Economics")
    login(client, u2, p2)
    assert _signed_in(client)
    # after the wait, the first one signs in again
    from datetime import timedelta
    from app.db import get_db
    with app.app_context():
        for d in get_db().throttle.find({}):
            get_db().throttle.update_one({"_id": d["_id"]}, {"$set": {"at": d["at"] - timedelta(minutes=16)}})
    client.get("/logout")
    login(client, u, p)
    assert _signed_in(client)


def test_changes_from_another_site_are_refused(app, client):
    u, p = make_department(app)
    r = client.post("/login", data={"username": u, "password": p}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    r = client.post("/login", data={"username": u, "password": p}, headers={"Referer": "https://evil.example/x"})
    assert r.status_code == 403
    # from the portal itself, or with no Origin at all: as before
    r = client.post("/login", data={"username": u, "password": p}, headers={"Origin": "http://localhost"})
    assert r.status_code == 302 and _signed_in(client)


def test_security_headers(client):
    h = client.get("/").headers
    assert h["X-Frame-Options"] == "SAMEORIGIN"
    assert h["X-Content-Type-Options"] == "nosniff"
    assert h["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "frame-ancestors 'self'" in h["Content-Security-Policy"]
    assert "camera=()" in h["Permissions-Policy"]
    assert client.get("/", base_url="https://localhost").headers["Strict-Transport-Security"].startswith("max-age=")


def test_next_stays_on_this_site(app, client):
    from app.auth import safe_next
    for bad in ("//evil.com", "/\\evil.com", "https://evil.com", "http:/evil.com", "/\\/evil.com", "", None,
                "/ok\r\nSet-Cookie: x=1"):
        assert safe_next(bad) is None, bad
    assert safe_next("/department/") == "/department/"
    u, p = make_department(app)
    r = client.post("/login", data={"username": u, "password": p, "next": "//evil.com"})
    assert r.status_code == 302 and "evil.com" not in r.headers["Location"]
    assert "evil.com" not in client.get("/?next=//evil.com").get_data(as_text=True)


def test_one_department_cannot_open_anothers_file(app, client):
    from app.db import get_db, now
    u, p = make_department(app)
    make_department(app, "ECO", "Department of Economics")
    with app.app_context():
        year = (get_db().settings.find_one({"_id": "app"}) or {}).get("academic_year") or app.config["ACADEMIC_YEAR"]
        get_db().files.insert_one({"dept_code": "ECO", "academic_year": year, "stage": "pre_bos",
                                   "field": "diac", "stored_name": "abcdef012345-secret.pdf",
                                   "original_name": "secret.pdf", "uploaded_at": now()})
    login(client, u, p)
    assert client.get("/department/file/pre_bos/abcdef012345-secret.pdf").status_code == 404
    # nor another department's admin pages
    assert client.get("/admin/submissions/ECO").status_code in (302, 403)


def test_nothing_typed_runs_as_an_excel_formula():
    from openpyxl import Workbook, load_workbook
    from app.exporter import defuse
    wb = Workbook()
    ws = wb.active
    ws["A1"] = '=HYPERLINK("http://evil.example","Click")'
    ws["A2"] = "=cmd|' /C calc'!A0"
    ws["A3"] = "Plain text"
    buf = io.BytesIO()
    defuse(wb).save(buf)
    back = load_workbook(io.BytesIO(buf.getvalue()))
    for cell in ("A1", "A2"):
        c = back.active[cell]
        assert c.data_type == "s" or not str(c.value).startswith("=") or c.data_type != "f", cell
    xml = zipfile.ZipFile(io.BytesIO(buf.getvalue())).read("xl/worksheets/sheet1.xml").decode()
    assert "<f>" not in xml                         # no formula is stored at all
    assert back.active["A3"].value == "Plain text"


def test_a_zip_bomb_upload_is_not_opened(tmp_path):
    from app.keyword_match import read_text, zip_ok
    bomb = tmp_path / "bomb.docx"
    with zipfile.ZipFile(bomb, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"\0" * (120 * 1024 * 1024))
    assert bomb.stat().st_size < 2 * 1024 * 1024
    assert not zip_ok(bomb)
    assert read_text(bomb) is None
