"""Does an uploaded file look like what its box asks for?

Right after an upload the file's text is read (a PDF's text layer, a Word
document's paragraphs, an Excel sheet's cells) and searched for the words a
document of that kind always carries — minutes say "minutes" and "resolved",
an attendance sheet says "attendance" and "signature". The answer goes back
with the upload, so the box can say at once "Keywords match" or "None of
the expected words are in this file — is it the right one?".

It is a quick check, not a verdict: nothing is refused on it.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path

# per upload box: the words a right document carries; any one is a match,
# more is better
KEYWORDS = {
    # from the university's templates: their title and categories
    "diac_signed": ["DIAC / Industry-Academia", "Dean / Director", "Head of Department / HOD",
                    "Area Chair / Area Head", "Program Head / Programme Head / Co-Ordinator",
                    "Placement", "Industry", "Alumni", "Designation"],
    "dpac_signed": ["Program Assessment Committee / Programme Assessment Committee / PAC / DPAC",
                    "Chairperson", "Co-Chairperson", "Non-Teaching", "Office of Academics / OOA",
                    "Student", "Professor", "Industry", "Alumni", "Parent", "Academic Professional / Academician"],
    # from the CS & IT department's Composition of BoS Members
    "bos_composition": ["board of studies / BoS / composition", "Category", "Role / Chairperson",
                        "Members / Name", "Dean / Director", "Head of Department / HOD",
                        "Industry", "Alumni", "Academic Professional / Academician", "Parent", "Student"],
    # from the CS & IT Vision, Mission, PEOs and POs
    "vision_mission": ["vision", "mission", "PEO / Programme Educational Objectives / Program Educational Objectives",
                       "PO / Programme Outcomes / Program Outcomes", "PSO / Programme Specific Outcomes / Program Specific Outcomes",
                       "Department"],
    # from the CS & IT Minutes of Meeting, 30.10.2025
    "minutes": ["minutes / proceedings / MoM", "Board of Studies / BOS", "meeting", "agenda",
                "members present / present / attendance", "date", "venue",
                "approved / resolved / decided / recommended", "course matrix / curriculum / syllabus",
                "observation / recommendation"],
    # the Pre-BoS meeting's own minutes
    "pre_bos_minutes": ["minutes / proceedings / MoM", "Pre-BoS / Pre BoS / pre-board / DIAC / DPAC / PAC",
                        "meeting", "agenda", "members present / present / attendance", "date",
                        "approved / resolved / decided / recommended / discussed"],
    "external_profiles": ["profile / curriculum vitae / CV / resume / biodata", "experience",
                          "qualification / Ph.D / degree / education", "designation / position / role",
                          "publications / research / projects", "email / contact / phone / mobile"],
    "attendance": ["attendance", "signature / signed", "name", "designation",
                   "S. No / Sl. No / S.No / Sl.No", "Board of Studies / BoS / meeting"],
    # from the e-mailed review of the BCA course matrix
    "feedback_curriculum": ["feedback / comments / suggestions / review", "curriculum / course matrix / syllabus",
                            "recommendation / recommend / suggest", "stakeholder / industry / alumni / employer / parent / students / faculty",
                            "survey / questionnaire / response / e-mail / email / regards"],
    "feedback_new_programme": ["feedback / comments / suggestions / review", "new programme / new program / proposed",
                               "curriculum / course matrix / syllabus", "recommendation / recommend / suggest",
                               "stakeholder / industry / alumni / employer / parent / students / faculty"],
    # from the MCA (Cybersecurity) Course Revisions Log 2026
    "revision_log": ["Course Revision Log / Revision Log / Course Revisions", "Course Code", "Course Title",
                     "Type of revision / Major / Minor", "% Change / Percentage", "rationale",
                     "Existing Content", "Proposed Content", "Stakeholder feedback", "BoS Date / BoS"],
    "course_file": ["syllabus", "course", "module / unit", "credits", "outcomes / CO", "hours"],
    # an earlier batch's syllabus, uploaded in the syllabus template
    "batch_syllabus": ["syllabus", "course code", "name of the course / course title / course name",
                       "course outcomes / outcomes / CO", "module / unit", "hours", "credits",
                       "books for reference / references / text books"],
    "document": ["curriculum", "semester", "credits", "course code", "course title / course name",
                 "programme structure / program structure / scheme"],
}

# what each document says at the top — its title. Keywords alone can be fooled
# (the minutes talk about the vision and mission); the title cannot.
LEADS = {
    "minutes": ("the Minutes of Meeting", r"minutes|proceedings"),
    # minutes either way: in this box they are this box's document
    "pre_bos_minutes": ("the Pre-BoS Minutes", r"minutes|proceedings"),
    "vision_mission": ("the Vision and Mission", r"\bvision\b|\bmission\b"),
    "bos_composition": ("the Composition of BoS Members",
                        r"composition\s+of\s+(the\s+)?(bos|board)|bos\s+members|\bcategory\b.{0,40}\brole\b.{0,40}\bmembers\b"),
    "diac_signed": ("the Composition of DIAC", r"\bdiac\b|industry[- ]academi"),
    "dpac_signed": ("the Composition of the DPAC / PAC", r"assessment\s+committee|\bd?pac\b"),
    "attendance": ("an Attendance Sheet", r"attendance"),
    "external_profiles": ("a profile / CV", r"profile|curriculum\s+vitae|\bcv\b|resume|bio-?data"),
    "feedback_curriculum": ("stakeholder feedback", r"feedback|review|survey|questionnaire|requisition"),
    "feedback_new_programme": ("stakeholder feedback", r"feedback|review|survey|questionnaire|requisition"),
    "revision_log": ("a Course Revision Log", r"revision"),
}
# titles specific enough to say “this is really X”
_TELLTALE = ("minutes", "vision_mission", "bos_composition", "diac_signed", "dpac_signed",
             "attendance", "revision_log")


def looks_like(field: str, text: str) -> str | None:
    """When a file's title is another box's document, which one."""
    head = " ".join(text[:600].split())
    # the title: the first line with words in it
    title = next((" ".join(l.split()) for l in text[:600].splitlines() if re.search(r"[A-Za-z]{3}", l)), "")[:90]
    own = LEADS.get(field)
    # the title itself names another box's document (and not this one's)
    if not (own and re.search(own[1], title, re.I)):
        for other in _TELLTALE:
            if other != field and re.search(LEADS[other][1], title, re.I) and \
                    LEADS[other][0] != (own or ("",))[0]:
                return LEADS[other][0]
    if own and re.search(own[1], head, re.I):
        return None
    best = None
    for other in _TELLTALE:
        if other == field or LEADS[other][0] == (own or ("",))[0]:
            continue
        m = re.search(LEADS[other][1], head, re.I)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), LEADS[other][0])
    return best[1] if best else None


STOP = {"the", "and", "for", "with", "from", "this", "that", "upload", "file", "files",
        "scanned", "signed", "only", "department", "documents", "document"}

READABLE = {".pdf", ".docx", ".xlsx", ".csv"}


def upload_boxes():
    """Every upload box in the forms, once each: [{field, label, where}]."""
    from .schema import BATCH_PARTS, PARTS, STAGES
    out, seen = [], set()
    for stage in STAGES + PARTS + BATCH_PARTS[:1]:
        for sec in stage.get("sections", []):
            for f in sec.get("fields", []) + sec.get("columns", []):
                if f.get("type") == "file" and f["name"] not in seen:
                    seen.add(f["name"])
                    label = f.get("label") or f["name"]
                    if f["name"] == "course_file":
                        label = "Course document (syllabus row upload)"
                    if f["name"] == "batch_syllabus":
                        label = "Syllabus of an earlier batch"
                    out.append({"field": f["name"], "label": label,
                                "where": stage.get("group") or stage.get("title", ""),
                                # mandatory as the form stands (the Office can make it not)
                                "required": bool(f.get("required"))})
    return out


def overrides() -> dict:
    """The admin's own lists, from Admin → Keywords; {} outside a request."""
    try:
        from .db import settings
        return (settings() or {}).get("keywords") or {}
    except Exception:
        return {}


def optional_uploads() -> set:
    """The upload boxes the Office has made not mandatory (Admin → Keywords)."""
    try:
        from .db import settings
        return set((settings() or {}).get("optional_uploads") or [])
    except Exception:
        return set()


def relax(stage: dict) -> dict:
    """The stage as the Office has set it: an upload box made not mandatory
    is not required — on the page, in the checks and on Submit."""
    import copy
    off = optional_uploads()
    if not stage or not off or not any(f.get("type") == "file" and f.get("name") in off and f.get("required")
                                       for sec in stage.get("sections", [])
                                       for f in sec.get("fields", []) + sec.get("columns", [])):
        return stage
    s = copy.deepcopy(stage)
    for sec in s.get("sections", []):
        for key in ("fields", "columns"):
            for f in sec.get(key, []):
                if f.get("type") == "file" and f.get("name") in off:
                    f["required"] = False
    return s


def default_keywords(field: str, label: str) -> list[str]:
    if field in KEYWORDS:
        return KEYWORDS[field]
    words = [w for w in re.findall(r"[A-Za-z]{4,}", label or "") if w.lower() not in STOP]
    return list(dict.fromkeys(words))


def keywords_for(field: str, label: str) -> list[str]:
    """The words to look for: the admin's list, else the box's own list,
    else the label's words."""
    mine = overrides().get(field)
    if mine:
        return mine
    if field in KEYWORDS:
        return KEYWORDS[field]
    words = [w for w in re.findall(r"[A-Za-z]{4,}", label or "") if w.lower() not in STOP]
    return list(dict.fromkeys(words))


def pdf_reader_ok() -> bool:
    """Can this server read a PDF's text? (pypdfium2, in requirements.txt —
    a server set up before it was added needs `pip install -r requirements.txt`.)"""
    try:
        import pypdfium2  # noqa: F401
        return True
    except Exception:
        return False


def why_unread(path: Path) -> str:
    """Why a file's text could not be read: "no_reader" (this server cannot
    read PDFs yet), "scan" (a PDF with no text layer — a scanned copy),
    "kind" (an image, a zip, an old .doc) or "unreadable"."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        if not pdf_reader_ok():
            return "no_reader"
        try:
            import pypdfium2 as pdfium
            from .pdflock import PDF_LOCK
            with PDF_LOCK:
                pdfium.PdfDocument(path).close()
            return "scan"
        except Exception:
            return "unreadable"
    return "kind" if ext not in READABLE else "unreadable"


ZIP_MAX_TOTAL = 100 * 1024 * 1024     # what a .docx/.xlsx may expand to
ZIP_MAX_MEMBER = 50 * 1024 * 1024
CSV_MAX = 2 * 1024 * 1024


def zip_ok(path: Path) -> bool:
    """A .docx or .xlsx is a zip: one that would expand to more than a real
    document ever does (a "zip bomb") is not opened at all."""
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
    except Exception:
        return False
    return (len(infos) <= 5000 and all(i.file_size <= ZIP_MAX_MEMBER for i in infos)
            and sum(i.file_size for i in infos) <= ZIP_MAX_TOTAL)


def read_text(path: Path, limit: int = 60000) -> str | None:
    """The file's text, or None for a file whose text cannot be read here
    (an image, a zip, an old .doc, a scan with no text layer — why_unread says)."""
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            import pypdfium2 as pdfium
            from .pdflock import PDF_LOCK
            with PDF_LOCK:
                doc = pdfium.PdfDocument(path)
                try:
                    out = []
                    for i in range(min(len(doc), 30)):
                        tp = doc[i].get_textpage()
                        out.append(tp.get_text_range())
                        tp.close()
                        if sum(map(len, out)) > limit:
                            break
                finally:
                    doc.close()
            text = "\n".join(out)
        elif ext in (".docx", ".xlsx") and not zip_ok(path):
            return None
        elif ext == ".docx":
            with zipfile.ZipFile(path) as z:
                xml = z.read("word/document.xml").decode("utf-8", "replace")
            text = re.sub(r"<w:p[ >]", "\n<w:p ", xml)
            text = re.sub(r"<[^>]+>", "", text)
        elif ext == ".xlsx":
            from openpyxl import load_workbook
            wb = load_workbook(path, read_only=True, data_only=True)
            cells = []
            for ws in wb.worksheets:
                for row in ws.iter_rows(values_only=True, max_row=400):
                    cells.extend(str(c) for c in row if c is not None)
            wb.close()
            text = " ".join(cells)
        elif ext == ".csv":
            with open(path, "rb") as fh:
                text = fh.read(CSV_MAX).decode("utf-8", "replace")
        else:
            return None
    except Exception:
        return None
    text = text[:limit]
    return text if len(text.strip()) >= 20 else None


def alternatives(keyword: str) -> list[str]:
    """“programme assessment / program assessment” is one keyword with two
    spellings: either one found counts."""
    return [w.strip() for w in keyword.split("/") if w.strip()] or [keyword]


def _found(word: str, text: str) -> bool:
    return any(_found_one(w, text) for w in alternatives(word))


def _found_one(word: str, text: str) -> bool:
    # short words (BoS, DIAC) must match as a whole word and in capitals
    if (len(word) <= 4 and word.isupper()) or word in ("BoS",):
        return re.search(rf"\b{re.escape(word)}\b", text) is not None
    return re.search(rf"\b{re.escape(word)}", text, re.I) is not None


# everyday words that say nothing about which document a file is
COMMON = set("""a about above after again against all also am an and any are as at be because been before
being below between both but by can could did do does doing down during each few for from further had has
have having he her here hers him his how i if in into is it its itself just me more most my no nor not now
of off on once only or other our ours out over own same she should so some such than that the their them
then there these they this those through to too under until up very was we were what when where which while
who whom why will with would you your yours shall may must per via etc also upon within without whereas
herein hereby thereof dated date page pages sl no name names total yes nil na""".split()) | STOP


def suggest(text: str, current: list[str], limit: int = 15) -> list[dict]:
    """Words and two-word phrases a file carries more than once that the
    box's keywords do not have yet — for the Office to approve ("Train").
    [{word, count}], most telling first."""
    from collections import Counter
    token = re.compile(r"[A-Za-z][A-Za-z&'-]*[A-Za-z]|[A-Z]{2,}")
    spelled = {}                              # each word as the file most often writes it
    singles, pairs = Counter(), Counter()
    useful = lambda l: len(l) >= 3 and l not in COMMON
    # a phrase is two words on one line: a PDF's table cells and wrapped lines are not one phrase
    for line in (text or "").splitlines():
        words = token.findall(line)
        low = [w.lower() for w in words]
        for w, l in zip(words, low):
            spelled.setdefault(l, Counter())[w] += 1
        singles.update(l for l in low if useful(l) and len(l) >= 4)
        pairs.update(f"{a} {b}" for a, b in zip(low, low[1:]) if useful(a) and useful(b) and a != b)
    have = [a.lower() for k in current or [] for a in alternatives(k)]
    # already a keyword, or a word of one ("board" of "board of studies")
    covered = lambda c: any(h == c or h in c.split() or (" " in h and h in c) or c in h.split() for h in have)
    often = [(p, n) for p, n in pairs.most_common() if n >= 2]
    # two cells of a table read across ("Expert External"): each word sits in a likelier pair
    across = lambda p, n: all(any(w in q.split() and q != p and m >= n for q, m in often) for w in p.split())
    out = []
    for phrase, n in often:
        if len(out) >= limit:
            break
        if not covered(phrase) and not across(phrase, n):
            out.append({"word": " ".join(spelled[p].most_common(1)[0][0] for p in phrase.split()),
                        "count": n, "score": n * 2})
    taken = {p for o in out for p in o["word"].lower().split()}
    for one, n in singles.most_common():
        if n < 2 or len(out) >= limit * 2:
            break
        if not covered(one) and one not in taken:
            out.append({"word": spelled[one].most_common(1)[0][0], "count": n, "score": n})
    out.sort(key=lambda o: -o["score"])
    return [{"word": o["word"], "count": o["count"]} for o in out[:limit]]


def add_keywords(current: list[str], words: list[str]) -> list[str]:
    """The box's keywords with these added — none twice, at most 30."""
    have = {a.lower() for k in current for a in alternatives(k)}
    out = list(current)
    for w in words:
        w = " ".join(str(w).split())[:60]
        if w and w.lower() not in have:
            out.append(w)
            have.add(w.lower())
    return out[:30]


def check(path: Path, field: str, label: str) -> dict:
    """{status, found, seen, expected, label}: status is "match", "weak",
    "miss" or "unread" (no text to check). `found` holds the keywords that
    were met (as written in the list), `seen` the spelling actually in the file."""
    words = keywords_for(field, label)
    base = {"label": label, "expected": words, "found": [], "seen": []}
    if not words:
        return {**base, "status": "unread"}
    text = read_text(path)
    if text is None:
        return {**base, "status": "unread", "why": why_unread(path)}
    found, seen = [], []
    for w in words:
        hit = next((a for a in alternatives(w) if _found_one(a, text)), None)
        if hit:
            found.append(w)
            seen.append(hit)
    status = "match" if len(found) >= 2 or (found and len(words) <= 2) else "weak" if found else "miss"
    out = {**base, "status": status, "found": found, "seen": seen}
    other = looks_like(field, text)
    if other:
        # the wrong document: none of its words count — every keyword is missing
        out.update(status="miss", looks_like=other, found=[], seen=[])
    elif field in LEADS and status == "match" and not re.search(LEADS[field][1], " ".join(text[:600].split()), re.I):
        out["status"] = "weak"           # the right words, but not under the right title
    # how much of the box's list the file carries; a file that is not accurate says all missing
    out["percent"] = round(100 * len(out["found"]) / len(words)) if words else 0
    # a box with a university template: is the form itself filled in?
    from .template_check import check as template_check
    tpl = template_check(path, field, text)
    if tpl:
        out["template"] = tpl
    return out
