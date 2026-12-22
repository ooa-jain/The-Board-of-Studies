"""Skill mapping in every Syllabus (each department, each batch): Claude Haiku
reads each module, phrase by phrase, and each course outcome, and says which of the three each
phrase builds — Employability (blue), Entrepreneurship (yellow), Skill
Development (green) — as the Office marks a syllabus by hand. One short call
a module, low effort. No key, or any failure: None; the department can still
set each phrase's colour by clicking it. What was extracted once is kept
(skill_marks) and used again for the same text, without asking the AI. A
Syllabus is submitted only once each course's mapping is complete and
acknowledged (skill_gaps)."""
import hashlib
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


_KINDS = (
    "E = Employability (job roles, professional and industry practice, what makes a graduate job-ready), "
    "N = Entrepreneurship (venture, innovation, business models, product or enterprise thinking), "
    "S = Skill Development (hands-on technical or practical skills, tools, labs, the course's own methods). "
    "Judge every item against what THIS course, named by its title, teaches: the course's own core content "
    "is normally S; mark E or N only when the item is really about jobs or industry, or about ventures and "
    "business. "
)
PHRASES_SYSTEM = (
    "You mark the topics of one module of a university course syllabus, as the Office highlights a syllabus. "
    "For each numbered phrase, say which it develops: " + _KINDS +
    "Read the whole module first and understand its topics; then judge each phrase within that module. "
    "Every numbered phrase is part of the module: give EVERY one exactly one letter (E, N or S) — never -, "
    "never skip a number. Reply with one line per phrase and nothing else, like:\n1:E\n2:S\n3:S"
)
LINES_SYSTEM = (
    "You mark the course outcomes (COs) of a university course syllabus, as the Office highlights a syllabus. "
    "For each numbered outcome, say which it develops: " + _KINDS +
    "Give EVERY outcome exactly one letter (E, N or S) — never -, never skip a number. Reply with one line "
    "per outcome and nothing else, like:\n1:S\n2:E"
)
MAX_PHRASES = 80
ANSWER_TOKENS = 2048   # billed as used: room enough that an answer is never cut off
PHRASE_CHARS = 300     # of each phrase's text sent
_CUT = re.compile(r"(\s[–—-]\s|[;\n]|[,.](?=\s|$))")   # not inside Node.js or 1,000


def split_phrases(text):
    """A module's topics, exactly as written: cut after each ' – ', ';', new
    line, or ',' / '.' that ends a word (not in Node.js or 1,000). Joined back, the phrases give the text unchanged."""
    text = str(text or "")
    parts, cur = [], ""
    for piece in _CUT.split(text):
        if not piece:
            continue
        if _CUT.fullmatch(piece):
            cur += piece
            parts.append(cur)
            cur = ""
        else:
            cur += piece
    if cur:
        parts.append(cur)
    # a scrap with no words joins the phrase before it
    out = []
    for p in parts:
        if out and not re.search(r"\w\w", p):
            out[-1] += p
        else:
            out.append(p)
    if len(out) > MAX_PHRASES:      # a very long module: the rest as one last phrase
        out = out[:MAX_PHRASES - 1] + ["".join(out[MAX_PHRASES - 1:])]
    return out


def parse_phrases(text, n):
    """'1:E\n2:-\n3:S' → ["employability", "", "skill_development"] for n phrases."""
    out = [""] * n
    for line in str(text or "").splitlines():
        line = re.sub(r"[*_`#>]", "", line)                       # markdown around the numbers
        line = re.sub(r"^\s*(?:phrase|item|topic|no\.?)\s*", "", line, flags=re.I)
        m = re.match(r"\s*(\d+)\s*[:.)=–—-]\s*([A-Za-z-])", line)
        if not m:
            continue
        i = int(m.group(1)) - 1
        if 0 <= i < n:
            out[i] = SKILLS.get(m.group(2).upper(), "")
    return out


def _ask(system, course_title, items, context="", raw=False, chars=PHRASE_CHARS):
    """One short Claude Haiku call: a letter for each numbered item, as tags
    (raw: the answer's text as well); None when the check cannot run."""
    if not available() or not items:
        return None
    lines = [f"Course title: {str(course_title or '').strip()[:150] or '(not given)'}"]
    if context:
        lines.append(context)
    for i, p in enumerate(items, 1):
        lines.append(f"{i}. {' '.join(str(p).split())[:chars] or '(blank)'}")
    try:
        import anthropic
        reply = _client().messages.create(
            model=MODEL,
            max_tokens=ANSWER_TOKENS,
            output_config={"effort": EFFORT},
            system=system,
            messages=[{"role": "user", "content": "\n".join(lines)}],
        )
    except ImportError:
        current_app.logger.warning("Skill tags: the anthropic package is not installed")
        return None
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
        current_app.logger.warning("Skill tags: the AI check failed: %s", type(e).__name__)
        return None
    answer = "".join(b.text for b in reply.content if getattr(b, "type", "") == "text")
    tags = parse_phrases(answer, len(items))
    if not any(tags):
        current_app.logger.warning("Skill tags: no tag read (stop %s): %r",
                                   getattr(reply, "stop_reason", ""), answer[:300])
    return (tags, answer) if raw else tags


def tag_phrases(course_title, text, module_title=""):
    """One module of a syllabus: [{"t": phrase, "k": tag or ""}, …], the
    phrases joining back to the text; None when the check cannot run."""
    phrases = split_phrases(text)
    if not any(re.search(r"\w", p) for p in phrases):
        return None
    title = str(module_title or "").strip()[:150]
    context = _module_context(title, text)
    tags = _ask(PHRASES_SYSTEM, course_title, phrases, "\n".join(context + ["Module phrases:"]))
    if tags is None:
        return None
    tags = _fill(course_title, phrases, tags, context, text)
    return [{"t": p, "k": k} for p, k in zip(phrases, tags)]


WHOLE_CHARS = 1500     # of the whole module's text sent as context


def _module_context(title, text):
    """The module as a whole, so each phrase is judged within its topic."""
    out = [f"Module: {title}"] if title else []
    whole = " ".join(str(text or "").split())[:WHOLE_CHARS]
    if whole:
        out.append(f"Whole module: {whole}")
    return out


def _wordy(p):
    return bool(re.search(r"[^\W\d_]{2}", str(p)))


def _fill(course_title, items, tags, context=(), whole_text=""):
    """No item with words left blank: the blank ones are asked again on their
    own (with the module as context); anything still blank takes the whole
    module's skill, else the most common skill among the rest, else Skill
    Development. Items with no words (bare punctuation) stay blank."""
    tags = list(tags) + [""] * (len(items) - len(tags))
    blank = [i for i, (p, k) in enumerate(zip(items, tags)) if _wordy(p) and not k]
    if not blank:
        return tags
    again = _ask(PHRASES_SYSTEM, course_title, [items[i] for i in blank],
                 "\n".join(list(context) + ["Phrases still to mark:"]))
    for i, k in zip(blank, again or []):
        if k:
            tags[i] = k
    blank = [i for i in blank if not tags[i]]
    if not blank:
        return tags
    fallback = ""
    if whole_text:
        one = _ask(LINES_SYSTEM, course_title, [str(whole_text)], "\n".join(context[:1]), chars=WHOLE_CHARS)
        fallback = one[0] if one else ""
    if not fallback:
        have = [k for k in tags if k]
        fallback = max(set(have), key=have.count) if have else "skill_development"
    for i in blank:
        tags[i] = fallback
    return tags


MAP_SYSTEM = PHRASES_SYSTEM + (
    "\nThen add two more lines: which of the course outcomes listed (CO1, CO2, …) this module builds, "
    "judged against the course title, and the Bloom's Taxonomy Level (1-6) the module reaches, like:\n"
    "COs: 1,3\nBTL: 3"
)
BTL = ["BTL 1 (Remembering)", "BTL 2 (Understanding)", "BTL 3 (Applying)",
       "BTL 4 (Analyzing)", "BTL 5 (Evaluating)", "BTL 6 (Creating)"]


def parse_map(text, n_cos):
    """'COs: 1,3' and 'BTL: 3' in an answer → (["CO1", "CO3"], 3 or None)."""
    cos, btl = [], None
    for line in str(text or "").splitlines():
        m = re.match(r"\s*COs?\s*[:=-]\s*(.*)", line, re.I)
        if m:
            nums = {int(x) for x in re.findall(r"\d+", m.group(1))}
            cos = [f"CO{k}" for k in sorted(nums) if 1 <= k <= n_cos]
        m = re.match(r"\s*BTL\s*[:=-]\s*(\d)", line, re.I)
        if m and 1 <= int(m.group(1)) <= 6:
            btl = int(m.group(1))
    return cos, btl


def map_module(course_title, text, module_title="", cos=None, levels=None):
    """One module of a syllabus, in one call: its phrases' skills, the COs it
    builds and its BTL. cos: the COs' texts; levels: each CO's Bloom level
    ("1"–"6" or ""). The BTL is the highest level of the module's COs when
    they have one (the sheet's rule), else Claude's. None when it cannot run."""
    cos = [str(c or "").strip() for c in (cos or [])][:6]
    phrases = split_phrases(text)
    if not any(re.search(r"\w", p) for p in phrases):
        return None
    title = str(module_title or "").strip()[:150]
    module = _module_context(title, text)
    context = list(module)
    if any(cos):
        context.append("Course outcomes:")
        context += [f"CO{k}: {' '.join(c.split())[:PHRASE_CHARS] or '(blank)'}" for k, c in enumerate(cos, 1)]
    context.append("Module phrases:")
    got = _ask(MAP_SYSTEM if any(cos) else PHRASES_SYSTEM, course_title, phrases, "\n".join(context), raw=True)
    if got is None:
        return None
    tags, answer = got
    tags = _fill(course_title, phrases, tags, module, text)
    out = {"spans": [{"t": p, "k": k} for p, k in zip(phrases, tags)], "cos": [], "btl": ""}
    if any(cos):
        chosen, btl = parse_map(answer, len(cos))
        out["cos"] = chosen
        levels = [str(x or "").strip() for x in (levels or [])]
        known = [int(levels[int(c[2:]) - 1]) for c in chosen
                 if int(c[2:]) <= len(levels) and levels[int(c[2:]) - 1] in ("1", "2", "3", "4", "5", "6")]
        level = max(known) if known else btl
        out["btl"] = BTL[level - 1] if level else ""
    return out


def tag_lines(course_title, lines):
    """The course outcomes, whole: one tag each, none left blank (a blank one
    is asked again, else takes the most common); None when the check cannot run."""
    lines = [str(x or "") for x in (lines or [])][:MAX_PHRASES]
    if not any(re.search(r"\w", x) for x in lines):
        return None
    tags = _ask(LINES_SYSTEM, course_title, lines)
    if tags is None:
        return None
    blank = [i for i, (x, k) in enumerate(zip(lines, tags)) if _wordy(x) and not k]
    if blank:
        again = _ask(LINES_SYSTEM, course_title, [lines[i] for i in blank]) or []
        for i, k in zip(blank, again):
            tags[i] = k
        have = [k for k in tags if k]
        common = max(set(have), key=have.count) if have else "skill_development"
        tags = [k or (common if _wordy(x) else "") for x, k in zip(lines, tags)]
    return tags


def spans_tags(spans):
    """The skills a module's highlighted phrases add up to, in the usual order."""
    have = {s.get("k") for s in spans or [] if isinstance(s, dict)}
    return [t for t in SKILLS.values() if t in have]


# ---------------------------------------------------------------------------
# What is left of a Syllabus's skill mapping — the page's own rule
# (skillReady / skillMapped / skillAcked in stage.js), checked on the server
# ---------------------------------------------------------------------------

def _text(x):
    return str(x or "").strip()


def valid_spans(m):
    """A module's coloured phrases, when they belong to its text as it stands."""
    spans = m.get("skill_spans") if isinstance(m, dict) else None
    if not isinstance(spans, list) or m.get("skills_text") != str(m.get("revised") or ""):
        return None
    return [x for x in spans if isinstance(x, dict)]


def _cos(course):
    cos = [c for c in course.get("co_table") or [] if isinstance(c, dict) and _text(c.get("text"))]
    if cos or not isinstance(course.get("outcomes"), str):
        return cos
    return [{"text": x} for x in course["outcomes"].splitlines() if x.strip()]      # typed before the CO table


def course_skills(course) -> str:
    """"" (nothing written yet), "write", "extract", "acknowledge" or "done"."""
    mods = [m for m in course.get("modules") or [] if isinstance(m, dict)
            and (_text(m.get("title")) or _text(m.get("revised")))]
    cos = _cos(course)
    if not mods and not cos:
        return ""
    if not cos or not mods or not all(_text(m.get("title")) and _text(m.get("revised")) for m in mods):
        return "write"
    for m in mods:
        spans = valid_spans(m)
        if spans is None or any(not (x.get("k") or x.get("h")) and _wordy(x.get("t") or "") for x in spans):
            return "extract"
    if any(c.get("skill_text") != c["text"] for c in cos):
        return "extract"
    return "done" if course.get("skills_ack") else "acknowledge"


def _unwritten(course) -> str:
    """What to write first: "write the content of Module 5 and the COs, then …"."""
    todo = []
    for k, m in enumerate(course.get("modules") or [], start=1):
        if not isinstance(m, dict):
            continue
        title, text = _text(m.get("title")), _text(m.get("revised"))
        if bool(title) != bool(text):
            todo.append(f"the {'content' if title else 'title'} of Module {k}")
    if not any(isinstance(m, dict) and (_text(m.get("title")) or _text(m.get("revised")))
               for m in course.get("modules") or []):
        todo.append("the modules")
    if not _cos(course):
        todo.append("the COs")
    return "write " + ", ".join(todo) + ", then extract the skill mapping."


_LEFT = {         "extract": "extract the skill mapping and acknowledge it.",
         "acknowledge": "check the skill mapping and acknowledge it."}


def _courses(data):
    return [r for r in (data or {}).get("courses") or [] if isinstance(r, dict) and _text(r.get("course_code"))]


def skill_gaps(data) -> list:
    """What each course of a Syllabus still needs, in words. (A course with
    nothing written is reported by the form's own checks.)"""
    out = []
    for r in _courses(data):
        state = course_skills(r)
        left = _unwritten(r) if state == "write" else _LEFT.get(state)
        if left:
            out.append(f"{_text(r['course_code'])} {_text(r.get('course_title'))}".strip() + f": {left}")
    return out


def skill_count(data) -> tuple:
    """(courses mapped and acknowledged, courses) of a Syllabus."""
    rows = _courses(data)
    return sum(course_skills(r) == "done" for r in rows), len(rows)


# ---------------------------------------------------------------------------
# The previous extract: the same course title and text extracted before, in
# any batch, programme or department. Only the skills are kept, never whose.
# ---------------------------------------------------------------------------

def _key(kind, *parts):
    clean = [" ".join(str(p or "").split()).lower() for p in parts]
    return kind + ":" + hashlib.sha256("\x1f".join(clean).encode("utf-8")).hexdigest()


def _co_key(cos, levels):
    return _key("map", *(cos or []), "|", *(levels or []))[4:]


def recall_module(course_title, text, module_title="", cos=None, levels=None):
    """map_module's answer from an extract made before → (answer or None,
    the skills known). With COs not seen beside this text the skills are
    known but the COs and BTL are still to ask: (None, tags)."""
    from .db import get_db
    kept = get_db().skill_marks.find_one({"_id": _key("module", course_title, module_title, text)})
    phrases = split_phrases(text)
    tags = (kept or {}).get("tags") or []
    if len(tags) != len(phrases):
        return None, None
    out = {"spans": [{"t": p, "k": k} for p, k in zip(phrases, tags)], "cos": [], "btl": ""}
    if any(_text(c) for c in cos or []):
        m = (kept.get("maps") or {}).get(_co_key(cos, levels))
        if not m:
            return None, tags
        out.update(cos=m.get("cos") or [], btl=m.get("btl") or "")
    return out, tags


def remember_module(course_title, text, module_title, cos, levels, got):
    from .db import get_db, now
    upd = {"tags": [x["k"] for x in got["spans"]], "at": now()}
    if any(_text(c) for c in cos or []):
        upd[f"maps.{_co_key(cos, levels)}"] = {"cos": got["cos"], "btl": got["btl"]}
    get_db().skill_marks.update_one({"_id": _key("module", course_title, module_title, text)},
                                    {"$set": upd}, upsert=True)


def recall_lines(course_title, lines) -> list:
    """Each CO's skill from an extract made before; None where not known."""
    from .db import get_db
    ids = [_key("co", course_title, x) for x in lines]
    kept = {d["_id"]: d.get("tag") for d in get_db().skill_marks.find({"_id": {"$in": ids}})}
    return [kept.get(i) for i in ids]


def remember_lines(course_title, lines, tags):
    from .db import get_db, now
    for x, k in zip(lines, tags):
        if k and _wordy(x):
            get_db().skill_marks.update_one({"_id": _key("co", course_title, x)},
                                            {"$set": {"tag": k, "at": now()}}, upsert=True)
