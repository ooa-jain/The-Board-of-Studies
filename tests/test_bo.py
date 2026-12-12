"""Bo, the guide: the BOS mascot — the navy-and-gold speech bubble — as a "she".

Her pictures (img/bo/*.webp, cut out of the jumping GIF by
tools/make_bo_assets.py, see-through so she stands on any page) and bo.js; she guides without a voice inside the portal, and with her
voice — a calm, professional voice, like a professor (edge-tts,
en-GB-SoniaNeural) — on the workflow page and in the Help walkthrough video
and manual. The old orange folder Bo (img/bo.svg) is gone everywhere."""

import inspect
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"


def test_bo_is_her_pictures_and_keeps_her_ways():
    js = (STATIC / "js" / "bo.js").read_text()
    for part in ("window.Bo = { make, talk, quiet, wave, hop, say, PIC }", "bo-face.webp", "bo-jump.webp",
                 "bo-dots", "is-talking", "is-hopping", "is-waving", "no-pic", "prefers-reduced-motion"):
        assert part in js, part
    # no voice in her: the portal stays silent
    for voice in ("speechSynthesis", "SpeechSynthesisUtterance", "Audio(", ".mp3"):
        assert voice not in js
    assert "const ART" not in js and "bo.svg" not in js          # the folder drawing is gone from the portal
    css = (STATIC / "css" / "bos.css").read_text()
    for cls in (":where(.bo)", ".bo .bo-frame", ".bo.is-talking .bo-dots i", ".bo.is-hopping .bo-jump", ".bo.no-pic"):
        assert cls in css, cls
    # the old folder Bo (eyelashes, blush, a bow) is gone, from the Help video and manual too
    assert not (STATIC / "img" / "bo.svg").exists()
    media = (ROOT / "tools" / "help_media.py").read_text()
    assert "bo.svg" not in media and '"bo" / "bo-still.webp"' in media     # the manual's cover: the new Bo


def test_her_pictures_are_see_through_with_no_navy_tile():
    """No navy square round Bo anywhere: her pictures carry their own see-through
    ground, and nothing in the portal paints a tile, a ring or a mask round her."""
    from PIL import Image
    for name in ("bo-still.webp", "bo-face.webp", "bo-jump.webp"):
        im = Image.open(STATIC / "img" / "bo" / name)
        frames = getattr(im, "n_frames", 1)
        assert frames == (9 if name == "bo-jump.webp" else 1), name
        for i in range(frames):
            im.seek(i)
            px = im.convert("RGBA")
            w, h = px.size
            # the corners and the top edge are clear; Bo herself is solid (about a fifth of the frame)
            for xy in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0)):
                assert px.getpixel(xy)[3] == 0, (name, i, xy)
            alpha = px.getchannel("A").histogram()
            assert 0.15 < alpha[255] / (w * h) < 0.35, (name, i)
            assert alpha[0] / (w * h) > 0.6, (name, i)
    css = (STATIC / "css" / "bos.css").read_text()
    assert "background: transparent; isolation: isolate;" in css
    assert "mask-image" not in css and "--bos-stage" not in css and "#091f43" not in css
    # the loader, the Replicate stage, the pen's bar and the ready card: white, as the portal
    for rule in (".bos-loader {", ".bra {", ".bw-bar {", ".bw-card {"):
        body = css[css.index(rule):]
        body = body[:body.index("}")]
        assert "#fff" in body and "var(--ink-800" in body, rule
    for spot in ("app/static/workflow/index.html", "tools/help_media.py"):
        assert "#091f43" not in (ROOT / spot).read_text(), spot
    assert ".hero .bo { width: 100%; height: 100%; filter: drop-shadow(" in (STATIC / "workflow" / "index.html").read_text()


def test_bo_guides_inside_the_portal():
    base = (ROOT / "app" / "templates" / "base.html").read_text()
    assert "js/bo.js" in base and base.index("js/bo.js") < base.index("{% block scripts %}")
    assert "css/bos.css" in base
    rep = (STATIC / "js" / "replicate.js").read_text()
    assert "window.Bo.make" in rep and "window.Bo.say" in rep and "window.Bo.wave" in rep
    assert "folder-mascot.png" not in rep and "img/bo.svg" not in rep
    stage = (STATIC / "js" / "stage.js").read_text()
    assert 'window.Bo.make(0, { cls: "upload-mascot" })' in stage and "folder-mascot.png" not in stage
    assert "img/bo.svg" not in stage
    tpl = (ROOT / "app" / "templates" / "dept" / "stage.html").read_text()
    assert "img/bo/bo-still.webp" in tpl and "img/bo.svg" not in tpl
    assert "img/bo.svg" not in (STATIC / "js" / "news.js").read_text()


def test_the_workflow_page_has_bo_her_voice_and_the_scenes(client):
    resp = client.get("/workflow")
    page = resp.get_data(as_text=True)
    assert re.search(r'<script src="/static/js/bo\.js\?v=\d+"></script>', page)
    assert re.search(r'<script src="/static/workflow/lines\.js\?v=\d+"></script>', page)
    assert 'const VOICE_DIR = "/static/workflow/voice/"' in page and 'VOICE_DIR + "voice.json"' in page
    assert 'id="sound"' in page
    # the scenes: the Curriculum two ways, the Syllabus, the skill mapping and the revision
    for words in ("Replicate the Curriculum?", "Replicate from another programme", "Fill it myself",
                  "Same course in other programmes", "Replicate all 39", "Extract skill mapping",
                  "I have checked the skill mapping", "Acknowledge", "less than 30% or greater than 30%",
                  "Previous · 2025", "Revised · 2027", "% change", "Next course"):
        assert words in page, words
    assert client.get("/static/js/bo.js").status_code == 200


def test_a_deploy_reaches_the_browser_not_last_month_s_files(client):
    """Static files are kept for 30 days (deploy/nginx.conf), so every URL to one carries
    its version: the workflow page (a plain HTML file) gets its files' dates stamped on,
    and bo.js puts the pictures' version on their URLs."""
    resp = client.get("/workflow")
    page = resp.get_data(as_text=True)
    assert resp.headers["Cache-Control"] == "no-cache"
    v = int((STATIC / "css" / "bos.css").stat().st_mtime)
    assert f'<link rel="stylesheet" href="/static/css/bos.css?v={v}">' in page
    assert not re.search(r'(?:href|src)="/static/[^"?]+"', page)        # nothing left unstamped
    # the pictures' version in bo.js is the hash of the pictures as they are now
    # (tools/make_bo_assets.py writes it; run it after changing them)
    sys.path.insert(0, str(ROOT / "tools"))
    import make_bo_assets
    js = (STATIC / "js" / "bo.js").read_text()
    assert f'const PIC_V = "{make_bo_assets.pic_version()}";' in js
    assert 'BASE + "bo-face.webp?v=" + PIC_V' in js and 'BASE + "bo-jump.webp?v=" + PIC_V' in js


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
        assert clip["lead"] == 250, key                       # a quarter-second before her first word


def test_her_voice_plays_on_one_element_a_tap_started_and_loaded_ahead():
    """Safari and iPhone/iPad play sound only on an element a tap has started: one element, reused,
    started on the first tap or key; the clips loaded ahead; a line that cannot start goes on as a bubble."""
    page = (STATIC / "workflow" / "index.html").read_text()
    assert page.count("new Audio(") == 1 and "const voiceEl = new Audio();" in page
    for part in ('addEventListener("pointerdown", unlock, true)', 'addEventListener("keydown", unlock, true)',
                 "URL.createObjectURL(b)", "setTimeout(fallBack, 3000)", "voiceEl.defaultPlaybackRate = rate",
                 'speak("back1", true)'):
        assert part in page, part
    assert "a.playbackRate = speed()" not in page               # her voice is not sped up with the show
    sys.path.insert(0, str(ROOT / "tools"))
    import help_media
    src = inspect.getsource(help_media.make_workflow_voice)
    assert "loudnorm=I=-16" in src and "adelay={WF_LEAD_MS}" in src and '"64k"' in src
    assert help_media.WF_LEAD_MS == 250


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_her_clips_are_loud_enough_and_start_with_a_moment_of_quiet():
    clip = STATIC / "workflow" / "voice" / "hi.mp3"
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(clip), "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    loud = float(re.findall(r"I:\s+(-?[\d.]+) LUFS", out)[-1])
    assert -17.5 <= loud <= -14.5, loud
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(clip), "-af", "silencedetect=n=-45dB:d=0.1",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    assert float(re.findall(r"silence_start: (-?[\d.]+)", out)[0]) <= 0.01
    assert float(re.findall(r"silence_end: ([\d.]+)", out)[0]) >= 0.2


def test_the_help_video_is_in_bos_voice_and_she_says_hi_first():
    sys.path.insert(0, str(ROOT / "tools"))
    import help_media
    assert help_media.VOICE == "en-GB-SoniaNeural"           # a professor's voice, no longer a cartoon one
    assert next(iter(help_media.SAY)) == "start.hi" and help_media.spoken()[0].startswith("Hi! I'm Bo")
    assert "bye for now" in help_media.SAY["end.bye"]
    assert "window.Bo" in help_media.BO_JS and "hx-bo" in help_media.OVERLAY_JS
    assert help_media.bo_speech({"say": "All 8 BoS documents are in ✓"}) == "All 8 B O S documents are in"
    # the recorded video: its first caption is Bo's hi, its last her bye
    captions = STATIC / "help" / "captions.vtt"
    if captions.exists():
        cues = captions.read_text().strip().split("\n\n")
        assert "Hi! I'm Bo" in cues[1] and "bye for now" in cues[-1]
