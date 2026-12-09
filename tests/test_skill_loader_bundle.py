"""The React loader (frontend/ → app/static/dist): the built bundle is in the
repository, the Syllabus page of the test department points to it, and the
crane loader it replaced is gone."""

import json
from pathlib import Path

from test_workflow import login

ROOT = Path(__file__).resolve().parent.parent


def test_the_built_loader_is_committed():
    js = ROOT / "app/static/dist/skill-loader.js"
    css = ROOT / "app/static/dist/skill-loader.css"
    assert js.exists() and css.exists()
    assert "SkillLoader" in js.read_text(encoding="utf-8")
    text = css.read_text(encoding="utf-8")
    # the loader's own classes are in, and no reset of the portal's page (no preflight)
    for cls in ("h-75", "bg-teal-500", "bg-background", "text-muted-foreground"):
        assert cls in text
    assert "html,:host" not in text.replace(" ", "")


def test_the_component_sits_in_components_ui():
    assert (ROOT / "frontend/src/components/ui/modern-loader.tsx").exists()
    assert (ROOT / "frontend/src/components/ui/modern-loader-utils/typeanimation.tsx").exists()
    assert json.loads((ROOT / "frontend/components.json").read_text())["aliases"]["ui"] == "@/components/ui"


def test_the_syllabus_page_points_to_the_loader(app, client):
    login(client, app.config["ADMIN_USERNAME"], app.config["ADMIN_PASSWORD"])
    client.post("/admin/test-login")
    client.post("/admin/test-sample-syllabus")
    from app.db import get_db
    with app.app_context():
        sub = get_db().submissions.find_one({"dept_code": "TEST"})
        code = next(c for c, p in sub["programmes"].items() if "prog_syllabus" in p)
    page = client.get(f"/admin/submissions/TEST").get_data(as_text=True)
    assert page  # the Office's view opens
    js = (ROOT / "app/static/js/stage.js").read_text(encoding="utf-8")
    assert "loadSkillLoader" in js and "skl-crane" not in js
    html = (ROOT / "app/templates/dept/stage.html").read_text(encoding="utf-8")
    assert "dist/skill-loader.js" in html and "dist/skill-loader.css" in html
    assert code
