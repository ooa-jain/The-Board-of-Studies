"""The BOS look for waiting: Bo, the mascot, as the one loader everywhere.

- the page loader on every page (sign-in too), shown only when a page is slow,
  and the grey page skeleton gone;
- Bo's pictures and the BOS logo (made once by tools/, committed);
- the loader on the real work (submit, check, skill mapping, Edit again),
  with no spinner left;
- "Sign out?" before signing out; Undo / Redo on the form pages;
- the Replicate result's Preview and Download of the programme's own
  Curriculum and Syllabus."""

from pathlib import Path

from PIL import Image

from test_replicate import A, B, _setup
from test_workflow import login

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_every_page_has_the_loader_and_no_skeleton(app, client):
    page = client.get("/").get_data(as_text=True)                  # sign-in
    for part in ('id="bos-loader"', 'class="bos-loader-bo"', "img/bo/bo-jump.webp", "img/bo/bo-still.webp",
                 "js/bos-loader.js", "css/bos.css", 'class="bos-loader-brand"'):
        assert part in page, part
    assert "page-skeleton" not in page
    # the sign-in: the BOS logo on the navy side, and the words while it signs in
    assert 'class="login-bos"' in page and 'class="bos-logo' in page and 'aria-label="Board of Studies' in page
    assert 'data-loading="Signing you in…"' in page
    base = _read("app/templates/base.html")
    # a page left with the loader showing opens with it, until it is ready
    assert 'sessionStorage.getItem("bos.nav")' in base and "bos-arriving" in base
    assert base.index('id="bos-loader"') < base.index("{% block content %}")
    for f in ("app/static/css/app.css", "app/static/css/shell.css", "app/static/css/dark.css"):
        assert ".page-skeleton" not in _read(f), f


def test_bo_pictures_and_the_logo_are_there_and_small():
    jump = STATIC / "img/bo/bo-jump.webp"
    with Image.open(jump) as im:
        assert getattr(im, "n_frames", 1) == 9 and im.info.get("loop", 0) == 0
    total = sum((STATIC / "img/bo" / n).stat().st_size for n in ("bo-jump.webp", "bo-still.webp", "bo-face.webp"))
    assert total < 150_000, total
    for n in ("bos-logo.svg", "bos-mark.svg"):
        svg = (STATIC / "img" / n).read_text()
        assert svg.startswith("<svg") and "<text" not in svg      # the words are drawn, no font needed
    for n in ("_bos_logo.html", "_bos_mark.html"):
        part = _read("app/templates/" + n)
        assert "var(--bos-logo-ink" in part and "var(--bos-logo-gold" in part and 'role="img"' in part
    assert (ROOT / "tools/make_bo_assets.py").exists() and (ROOT / "tools/make_bos_logo.py").exists()
    assert (ROOT / "tools/brand/bo-jump.gif").exists()


def test_the_loader_shows_only_when_slow_and_never_stacks():
    js = _read("app/static/js/bos-loader.js")
    assert "const DELAY = 350;" in js
    assert "waits.push(w)" in js                                   # one stage, the waits share it
    assert "This is taking longer than usual…" in js and "That didn't work" in js and "Try again" in js
    # not for a download, a new tab, or a place on the same page
    assert 'a.hasAttribute("download")' in js and 'a.target === "_blank"' in js
    assert "url.pathname === location.pathname && url.search === location.search" in js
    # a "Leave site?" that stays: no stage left over; back / forward: none either
    assert 'addEventListener("beforeunload", onLeave)' in js and 'addEventListener("pageshow"' in js
    assert "busy, track, go, reduce" in js
    css = _read("app/static/css/bos.css")
    assert "prefers-reduced-motion: reduce" in css and "@media print" in css


def test_sign_out_asks_first_and_saves_what_is_typed():
    js = _read("app/static/js/bos-loader.js")
    assert "Are you sure you want to sign out? What you typed is saved first." in js
    assert '"Stay"' in js and '"Sign out"' in js
    assert "/\\/logout\\/?$/.test(url.pathname)" in js and "e.preventDefault();\n    askSignOut(a.href);" in js
    assert "window.__stageSave" in js and 'go(href, "Signing you out…")' in js


def test_undo_and_redo_on_the_form_pages():
    js = _read("app/static/js/stage.js")
    for part in ("function undo()", "function redo()", "function travel(snap, said)", '"Undo"', '"Redo"',
                 '"Control+Z"', '"Control+Y Control+Shift+Z"', "const UNDO_MAX = 50", "remember();", "stamp();"):
        assert part in js, part
    # one step per pause in typing; nothing to undo when the page is read-only
    assert "undoTimer = setTimeout(commit, 600);" in js and "if (restoring || CTX.readonly) return;" in js
    # a text box keeps the browser's own undo; not under a dialog or the Replicate animation
    assert 't.tagName === "TEXTAREA"' in js and 'document.querySelector("dialog[open], .bra,' in js
    # a Replicate can be undone
    load = js[js.index("window.__stageLoad = d => {"):]
    assert "stamp();" in load[:load.index("};")]
    css = _read("app/static/css/bos.css")
    assert ".bos-undo" in css


def test_undo_and_redo_are_two_arrows_in_the_top_bar():
    js = _read("app/static/js/stage.js")
    paint = js[js.index("function paintUndo() {"):]
    paint = paint[:paint.index("\n  }\n")]
    # placed in the bar at the top, at the start of its right side; nowhere else
    assert 'document.querySelector(".erp-right")' in paint and "top.insertBefore(undoBar, top.firstChild);" in paint
    assert "document.body.appendChild" not in paint
    # only the arrow: the words are the tooltip and what a screen reader says
    assert "b.innerHTML = ARROW[kind];" in paint and 'b.setAttribute("aria-label", label);' in paint
    assert "bos-undo-sep" not in js and "bos-undo-sep" not in _read("app/static/css/bos.css")
    assert "undoBtn.disabled = !past.length;" in paint and "redoBtn.disabled = !future.length;" in paint
    # there from the start, greyed out until something is changed
    opened = "current = CTX.readonly ? null : snapshot();"
    assert "paintUndo();" in js[js.index(opened):js.index(opened) + 200]
    # out of reach while the Replicate pen writes
    assert 'document.documentElement.classList.contains("bw-writing")' in js
    assert "html.bw-writing .bos-undo { visibility: hidden; }" in _read("app/static/css/bos.css")
    # the bar is in every signed-in page
    assert 'class="erp-right"' in _read("app/templates/base.html")


def test_the_real_work_waits_with_bo_and_no_spinner():
    stage = _read("app/static/js/stage.js")
    assert "function working(btn, text)" in stage and 'working(btn, "Checking…")' in stage
    assert "window.BOS.loader.show(`Submitting ${" in stage and 'wait.fail("Could not reach the server' in stage
    assert 'window.BOS.loader.show("Opening this stage for editing…")' in stage
    # the skill mapping: Bo jumps, saying the step in hand; the React loader is gone
    assert 'window.Bo.make(0, { cls: "skl-mascot", still: true })' in stage and "window.Bo.hop(her)" in stage
    for gone in ("loadSkillLoader", "SkillLoader", "skill_loader", "loader-one"):
        assert gone not in stage, gone
    assert "skill-loader" not in _read("app/templates/dept/stage.html")
    assert not (STATIC / "dist").exists() and not (ROOT / "frontend/package.json").exists()
    for f in ("app/static/js/submit-all.js", "app/static/js/query.js"):
        assert "bos-dots" in _read(f) and "loader-one" not in _read(f), f
    css = _read("app/static/css/app.css") + _read("app/static/css/shell.css")
    for spin in ("skl-spin", "fx-spin", ".loader-one"):
        assert spin not in css, spin
    assert 'class="bos-dots"' in _read("app/templates/admin/faculties.html")


def test_the_replicate_result_can_be_previewed_and_downloaded(app, client):
    u, p, _year = _setup(app, with_b_curriculum=True)
    login(client, u, p)
    r = client.get(f"/department/programme/{A}/c.docx")
    assert r.status_code == 200 and r.data[:2] == b"PK"
    assert "attachment" in r.headers.get("Content-Disposition", "")
    r = client.get(f"/department/programme/{A}/s.docx")
    assert r.status_code == 200 and r.data[:2] == b"PK"
    page = client.get(f"/department/programme/{A}/s/view")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Accounting" in html and f"/department/programme/{A}/s.docx" in html
    # not another kind, nor a programme that is not this department's
    assert client.get(f"/department/programme/{A}/x.docx").status_code == 404
    assert client.get(f"/department/programme/{A}/x/view").status_code == 404
    assert client.get("/department/programme/NOSUCH/c.docx").status_code == 404
    # the stage gives them to the Replicate animation
    stage = client.get(f"/department/stage/prog_curriculum/{B}").get_data(as_text=True)
    assert f"/department/programme/{B}/c/view" in stage and f"/department/programme/{B}/c.docx" in stage
    assert "js/replicate-anim.js" in stage


def test_signed_out_the_files_are_not_given(client):
    assert client.get(f"/department/programme/{A}/c.docx").status_code in (302, 401, 403)
