"""Skill tags for a course's revised modules (Course Revision, the test
department): Claude Haiku reads each module and says which of the three it
builds — Employability, Entrepreneurship, Skill Development. One short call
a course, low effort. No key, or any failure: None, and the page says the
check is unavailable; the department can still set the tags by hand."""
import re

from flask import current_app

# the tags, as stored on a module, and the letter Claude answers with
SKILLS = {"E": "employability", "N": "entrepreneurship", "S": "skill_development"}
LABELS = {"employability": "Employability", "entrepreneurship": "Entrepreneurship",
          "skill_development": "Skill Development"}
# the colours the Office uses: blue, yellow, green
COLOURS = {"employability": "1D4ED8", "entrepreneurship": "B45309", "skill_development": "15803D"}
HIGHLIGHT = {"employability": "BLUE", "entrepreneurship": "YELLOW", "skill_development": "GREEN"}

SYSTEM = (
    "You tag the modules of a university course syllabus. For each numbered module, say which of these it "
    "develops: E = Employability (job-ready knowledge and professional practice), N = Entrepreneurship "
    "(venture, innovation, business, product thinking), S = Skill Development (hands-on technical or practical "
    "skills). A module can have one, two or all three; give at least one. Reply with one line per module and "
    "nothing else, like:\n1:E,S\n2:S"
)
MAX_CHARS = 400        # of each module's text sent
# fixed on purpose: Claude Haiku at low effort, the cheapest — never another model
MODEL = "claude-haiku-5-5"
EFFORT = "low"


def available() -> bool:
    return bool(current_app.config.get("ANTHROPIC_API_KEY"))


def _client():
    import anthropic
    return anthropic.Anthropic(api_key=current_app.config["ANTHROPIC_API_KEY"], timeout=30, max_retries=1)


def parse(text, n):
    """'1:E,S\\n2:S' → [["employability", "skill_development"], ["skill_development"]]
    for n modules; a module with no line gets []."""
    out = [[] for _ in range(n)]
    for line in str(text or "").splitlines():
        m = re.match(r"\s*(\d+)\s*[:.)-]\s*(.+)", line)
        if not m:
            continue
        i = int(m.group(1)) - 1
        if not 0 <= i < n:
            continue
        tags = [SKILLS[c] for c in re.findall(r"\b([ENS])\b", m.group(2).upper()) if c in SKILLS]
        out[i] = [t for t in SKILLS.values() if t in tags]
    return out


def tag_modules(course_title, modules):
    """modules: the text of each revised module. Returns a list of tag lists,
    one a module, or None when the check cannot run."""
    if not available() or not modules:
        return None
    lines = [f"Course: {str(course_title or '').strip()[:150]}"]
    for i, t in enumerate(modules, 1):
        text = " ".join(str(t or "").split())[:MAX_CHARS] or "(empty)"
        lines.append(f"{i}. {text}")
    try:
        import anthropic
        reply = _client().messages.create(
            model=MODEL,
            max_tokens=min(1024, 300 + 12 * len(modules)),
            output_config={"effort": EFFORT},
            system=SYSTEM,
            messages=[{"role": "user", "content": "\n".join(lines)}],
        )
    except ImportError:
        current_app.logger.warning("Skill tags: the anthropic package is not installed")
        return None
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
        current_app.logger.warning("Skill tags: the AI check failed: %s", type(e).__name__)
        return None
    text = "".join(b.text for b in reply.content if getattr(b, "type", "") == "text")
    return parse(text, len(modules))
