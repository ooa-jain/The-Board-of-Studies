"""Bo, the guide: the portal's folder mascot as a "she" with a bow.

Her drawing is in bo.js (and the same in bo.svg); she guides without a voice
inside the portal, and with her voice (edge-tts, en-US-AnaNeural) on the
workflow page and in the Help walkthrough video."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"


def test_bo_is_drawn_once_and_the_picture_is_the_same():
    js = (STATIC / "js" / "bo.js").read_text()
    for part in ("window.Bo = { make, talk, quiet, wave, hop, say, ART }", "bo-bow", "bo-m-open", "bo-m-o",
                 "bo-arm-r", "bo-leg-l", "bo-eyes", "prefers-reduced-motion"):
        assert part in js
    # no voice in her: the portal stays silent
    for voice in ("speechSynthesis", "SpeechSynthesisUtterance", "Audio(", ".mp3"):
        assert voice not in js
    art = re.search(r"const ART = `(.*?)`;", js, re.S).group(1).replace("${LIMB}", "var(--bo-limb,#1f2430)")
    assert (STATIC / "img" / "bo.svg").read_text().strip() == art.strip()


def test_bo_guides_inside_the_portal():
    base = (ROOT / "app" / "templates" / "base.html").read_text()
    assert "js/bo.js" in base and base.index("js/bo.js") < base.index("{% block scripts %}")
    rep = (STATIC / "js" / "replicate.js").read_text()
    assert "window.Bo.make" in rep and "window.Bo.say" in rep and "window.Bo.wave" in rep
    assert "folder-mascot.png" not in rep
    stage = (STATIC / "js" / "stage.js").read_text()
    assert 'window.Bo.make(0, { cls: "upload-mascot" })' in stage and "folder-mascot.png" not in stage
    assert "img/bo.svg" in (ROOT / "app" / "templates" / "dept" / "stage.html").read_text()


def test_the_workflow_page_has_bo_her_voice_and_the_scenes(client):
    page = client.get("/workflow").get_data(as_text=True)
    assert '<script src="/static/js/bo.js"></script>' in page and '<script src="/static/workflow/lines.js"></script>' in page
    assert "/static/workflow/voice/voice.json" in page and 'id="sound"' in page
    # the scenes: the Curriculum two ways, the Syllabus, the skill mapping and the revision
    for words in ("Replicate the Curriculum?", "Replicate from another programme", "Fill it myself",
                  "Same course in other programmes", "Replicate all 39", "Extract skill mapping",
                  "I have checked the skill mapping", "Acknowledge", "less than 30% or greater than 30%",
                  "Previous · 2025", "Revised · 2027", "% change", "Next course"):
        assert words in page, words
    assert client.get("/static/js/bo.js").status_code == 200


def test_every_line_bo_says_on_the_workflow_page_has_its_clip():
    text = (STATIC / "workflow" / "lines.js").read_text()
    assert text.startswith("window.BO_LINES = ")
    lines = json.loads(text.split("=", 1)[1].strip().rstrip(";"))
    assert lines["hi"]["say"].startswith("Hi! I'm Bo") and "Bye for now" in lines["bye"]["say"]
    page = (STATIC / "workflow" / "index.html").read_text()
    for key in re.findall(r'line: "(\w+)"', page) + re.findall(r'R\.say\("(\w+)"', page):
        assert key in lines, key
    voice = json.loads((STATIC / "workflow" / "voice" / "voice.json").read_text())
    assert set(voice) == set(lines)
    for key, clip in voice.items():
        assert clip["say"] == lines[key]["say"], key          # made from the words on the page
        f = STATIC / "workflow" / "voice" / clip["file"]
        assert f.exists() and f.stat().st_size > 1000 and clip["ms"] > 500


def test_the_help_video_is_in_bos_voice_and_she_says_hi_first():
    sys.path.insert(0, str(ROOT / "tools"))
    import help_media
    assert help_media.VOICE == "en-US-AnaNeural"
    assert next(iter(help_media.SAY)) == "start.hi" and help_media.spoken()[0].startswith("Hi! I'm Bo")
    assert "bye for now" in help_media.SAY["end.bye"]
    assert "window.Bo" in help_media.BO_JS and "hx-bo" in help_media.OVERLAY_JS
    assert help_media.bo_speech({"say": "All 8 BoS documents are in ✓"}) == "All 8 B O S documents are in"
    # the recorded video: its first caption is Bo's hi, its last her bye
    captions = STATIC / "help" / "captions.vtt"
    if captions.exists():
        cues = captions.read_text().strip().split("\n\n")
        assert "Hi! I'm Bo" in cues[1] and "bye for now" in cues[-1]
