"""
Declarative field schema for the OOA Data Portal.

Every Word/Excel template in the "BOS DATA REPOSITORY" sheet is expressed here as
typed fields instead of a document to download, fill offline and re-upload.
The renderer (app/static/js/stage.js) and the server-side validator
(app/validation.py) both read this single source of truth.

FIELD TYPES
    text | textarea | integer | number | email | phone | date | select |
    multiselect | checkbox | file | readonly

SECTION TYPES
    fields  -> a flat block of fields
    table   -> a repeating grid; `columns` are field definitions, rows are
               added/removed by the user
"""
import re

# --------------------------------------------------------------------------
# Shared option lists
# --------------------------------------------------------------------------

# The campus list lives in the configuration, where the admin screens read it
# from too; a second copy here would drift the moment a campus is added.
from config import Config as _Config  # noqa: E402

CAMPUSES = list(_Config.CAMPUSES)

DEGREE_LEVELS = [
    "UG - 3 Year",
    "UG - 4 Year (Honours)",
    "UG - 4 Year (Honours with Research)",
    "UG - 5 Year",
    "PG - 1 Year",
    "PG - 2 Year",
    "PG Diploma - 1 Year",
]

# every course in the programme structure is marked out of this
MARKS_TOTAL = 100

# teaching weeks in a semester: contact hours are the weekly L + T + P + E × this
TEACHING_WEEKS = 15


def contact_hours(c: dict):
    """A course's contact hours: (L + T + P + E) a week × 15 weeks, from its
    L-T-P-E; a course with none keeps what it holds."""
    try:
        h = float(c.get("hours_per_week"))
        if str(c.get("ltpe") or "").strip():
            return int(round(h * TEACHING_WEEKS))
    except (TypeError, ValueError):
        pass
    try:
        parts = [float(x) for x in str(c.get("ltpe") or "").split("-")]
        if len(parts) == 4:
            return int(round(sum(parts) * TEACHING_WEEKS))
    except ValueError:
        pass
    return c.get("teaching_hours")

# the semesters a course can sit in — picked from a list, never typed
SEMESTERS = list(range(1, 9))

NEP_CATEGORIES = [
    "Major (Core)",
    "Minor Stream",
    "Multidisciplinary",
    "Ability Enhancement Courses (AEC)",
    "Ability Enhancement Courses (AEC) - Language",
    "Skill Enhancement Courses (SEC)",
    "Value Added Courses (VAC)",
    "Summer Internship",
    "Research Project / Dissertation",
]

# Bloom's Taxonomy: the level a course outcome reaches (1-6), and the verbs a
# CO usually opens with at each level — a suggestion; the department chooses
BLOOM_LEVELS = ["Remembering", "Understanding", "Applying", "Analyzing", "Evaluating", "Creating"]
BLOOM_VERB_LEVEL = {v: n for n, verbs in enumerate((
    "remember recall define list identify name state recognise recognize label match memorise memorize "
    "record repeat",
    "understand explain describe discuss summarise summarize interpret classify paraphrase infer outline "
    "translate express report review",
    "apply use demonstrate solve prepare compute calculate implement execute illustrate operate employ "
    "perform determine practise practice show",
    "analyse analyze examine compare contrast differentiate distinguish reconcile investigate categorise "
    "categorize organise organize attribute deconstruct",
    "evaluate assess critique justify judge appraise defend argue recommend prioritise prioritize verify "
    "validate",
    "create design develop formulate construct compose plan produce generate propose devise build invent "
    "integrate",
), start=1) for v in verbs.split()}


def bloom_level(text):
    """The level a course outcome's opening verb usually stands for, or None."""
    words = str(text or "").strip().split()
    return BLOOM_VERB_LEVEL.get(words[0].lower().strip(".,:;")) if words else None


# the columns of the sample syllabus's CO-PO-PSO Mapping (the sample sheets use them)
OUTCOME_COLUMNS = [f"PO{n}" for n in range(1, 10)] + [f"PSO{n}" for n in range(1, 5)]
# the University's guideline: a programme has 7 to 12 POs
PO_MIN, PO_MAX, PSO_MAX = 7, 12, 8


def mapping_value(v):
    """A CO-PO-PSO Mapping cell as a number (3 High, 2 Medium, 1 Low …), or
    None when it is empty, "–" or not a number."""
    try:
        n = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return n if n >= 0 and n == n and n != float("inf") else None


def outcome_texts(v):
    """A programme's POs (or PSOs) as the Curriculum holds them: each one's
    description, in order (one per line, when typed as text)."""
    if isinstance(v, str):
        texts = [x.strip() for x in v.splitlines()]
    elif isinstance(v, list):
        texts = [str((x.get("text") if isinstance(x, dict) else x) or "").strip() for x in v]
    else:
        texts = []
    while texts and not texts[-1]:
        texts.pop()
    return texts


def outcome_items(v):
    """A programme's POs (or PSOs) as the Curriculum shows them: one per box,
    described or not — and PO1 alone, open, while none is added."""
    if isinstance(v, str):
        items = [x.strip() for x in v.splitlines() if x.strip()]
    elif isinstance(v, list):
        items = [str((x.get("text") if isinstance(x, dict) else x) or "").strip() for x in v]
    else:
        items = []
    return items or [""]


def pso_na(profile) -> bool:
    """Has the programme said its PSOs are not applicable?"""
    return (profile or {}).get("pso_na") in (True, "true", "on", 1, "1", "Yes")


def programme_columns(profile):
    """The CO-PO-PSO Mapping's columns: the POs, then the PSOs, the programme's
    Curriculum has a box for — each with its description: [("PO1", "…"), …].
    A programme whose PSOs are not applicable has the POs alone."""
    out = []
    keys = (("programme_outcomes", "PO"),) if pso_na(profile) else \
        (("programme_outcomes", "PO"), ("programme_specific_outcomes", "PSO"))
    for key, prefix in keys:
        out += [(f"{prefix}{n}", t) for n, t in enumerate(outcome_items((profile or {}).get(key)), start=1)]
    return out


def mapping_title(cols) -> str:
    """CO-PO-PSO Mapping, or CO-PO Mapping when there are no PSO columns."""
    names = [c[0] if isinstance(c, (list, tuple)) else c for c in cols or []]
    return "CO-PO Mapping" if names and not any(str(n).startswith("PSO") for n in names) else "CO-PO-PSO Mapping"


def objective_lines(text):
    """The programme's Objective, one per line, without the numbering it was
    typed with — each course's Course Objectives starts from it."""
    lines = (re.sub(r"^\s*(\d+|[a-zA-Z]|[ivxIVX]+)[.)]\s+|^\s*[-•*]\s*", "", x).strip()
             for x in str(text or "").splitlines())
    return [x for x in lines if x]


def course_info(r):
    """A course's Course Information, from its line of the Curriculum table:
    semester, credits, L-T-P-E, contact hours (15 for every credit) and
    CA : ESE — so the syllabus never asks for them again."""
    def num(k):
        try:
            v = float(str(r.get(k)).strip())
        except (TypeError, ValueError):
            return None
        return int(v) if v == int(v) else v
    out = {}
    if r.get("semester") not in (None, ""):
        out["semester"] = r["semester"]
    hours = [num(k) for k in ("l", "t", "p", "e")]
    if all(h is not None for h in hours):
        out["ltpe"] = "-".join(str(h) for h in hours)
        out["hours_per_week"] = sum(hours)
    credits = num("credits")
    if credits is not None:
        out["credits"] = credits
    # contact hours: every hour of L, T, P and E a week, over 15 weeks —
    # 2-0-0-3 is 2 × 15 + 3 × 15 = 75 (without L-T-P-E: 15 for every credit)
    if "hours_per_week" in out:
        out["teaching_hours"] = int(round(out["hours_per_week"] * TEACHING_WEEKS))
    elif credits is not None:
        out["teaching_hours"] = int(round(credits * TEACHING_WEEKS))
    cia, ese = num("cia"), num("ese")
    if cia is not None and ese is not None:
        out["ca_ese"] = f"{cia}:{ese}"
    from .sos import no_credit
    if no_credit(r):
        out.update(credits=0, ca_ese="")      # SEC (TD/PCL) in an odd semester
    return out


# what each is called in the Course category list: the credit table's own headings
CATEGORY_LABELS = {
    "Major (Core)": "Major / Core Course (CC)",
    "Minor Stream": "Minor",
    "Multidisciplinary": "Multi-Disciplinary / OE",
    "Ability Enhancement Courses (AEC)": "Ability Enhancement / AEC",
    "Ability Enhancement Courses (AEC) - Language": "Ability Enhancement / AEC (Language)",
    "Skill Enhancement Courses (SEC)": "Skill Enhancement / SEC",
    "Value Added Courses (VAC)": "Common Value Added / VAC",
    "Summer Internship": "Summer Internship / INTERNSHIP",
    "Research Project / Dissertation": "Research Project / Dissertation / PROJECT",
}

# AEC (Language): one row in the structure, a course code and title for each
# language ("K1 / H1", "Kannada / Hindi"), one L-T-P-E, credits and marks
AEC_LANGUAGE = "Ability Enhancement Courses (AEC) - Language"

# what an older draft (or a pack) called a course group, read as the category it stands for
_OLDER_GROUPS = {
    "Discipline Specific Elective (DSE)": "Major (Core)",
    "Mandatory Non-Credit Course": "Major (Core)",
    "Mandatory Non-Credit Audit Course": "Major (Core)",
    "Mandatory Non-Credit": "Major (Core)",
    "Generic Core": "Major (Core)",
    "Specialisation Core": "Major (Core)",
    "Generic Elective": "Major (Core)",
    "Specialisation Elective": "Major (Core)",
    "Open Elective": "Multidisciplinary",
    "Research / Thesis / Project / Patent": "Research Project / Dissertation",
}


# a PG programme's course categories: the PG Course Matrix's own, and only these
PG_CATEGORIES = [
    "Generic Core",
    "Specialisation Core",
    "Specialisation Elective",
    "Open Elective",
    "Research / Thesis / Project / Patent",
    "Mandatory Non-Credit",
]
# as the PG Course Matrix heads its columns
PG_CATEGORY_LABELS = {
    "Generic Core": "Generic Core",
    "Specialisation Core": "Specialisation Core",
    "Specialisation Elective": "Specialisation Elective",
    "Open Elective": "Open Elective",
    "Research / Thesis / Project / Patent": "RESEARCH / THESIS / PROJECT / PATENT",
    "Mandatory Non-Credit": "Mandatory Non-Credit",
}
PG_NON_CREDIT = "Mandatory Non-Credit"
PG_RESEARCH = "Research / Thesis / Project / Patent"
PG_ELECTIVE = "Specialisation Elective"

# what a PG course saved under a UG (or older) category is read as
_PG_FROM = {
    "Major (Core)": "Generic Core",
    "Ability Enhancement Courses (AEC)": "Generic Core",
    "Ability Enhancement Courses (AEC) - Language": "Generic Core",
    "Skill Enhancement Courses (SEC)": "Generic Core",
    "Value Added Courses (VAC)": "Generic Core",
    "Programme Core Course (PCC)": "Generic Core",
    # no Generic Elective (taken off the list): an elective is a Specialisation Elective
    "Generic Elective": PG_ELECTIVE,
    "Discipline Specific Elective (DSE)": PG_ELECTIVE,
    "Minor Stream": PG_ELECTIVE,
    "Generic Elective Course (GEC)": PG_ELECTIVE,
    "Programme Elective Course (PEC)": PG_ELECTIVE,
    "Multidisciplinary": "Open Elective",
    "Open Elective Course (OEC)": "Open Elective",
    "Research Project / Dissertation": PG_RESEARCH,
    "Summer Internship": PG_RESEARCH,
    "Project (PROJ)": PG_RESEARCH,
    "Mandatory Non-Credit Course": PG_NON_CREDIT,
    "Mandatory Non-Credit Audit Course": PG_NON_CREDIT,
}


def _pg_category(value, credits=None, title=""):
    """A PG course's category as one of the PG Course Matrix's six."""
    v = str(value or "").strip()
    if v in PG_CATEGORIES:
        return v
    try:
        zero = credits not in (None, "") and float(credits) == 0
    except (TypeError, ValueError):
        zero = False
    if zero and v:
        return PG_NON_CREDIT          # no credits: a non-credit course
    if v in _PG_FROM:
        return _PG_FROM[v]
    low = (v or str(title or "")).lower()
    if "non-credit" in low or "non credit" in low:
        return PG_NON_CREDIT
    if any(w in low for w in ("research", "thesis", "dissertation", "project", "patent", "internship")):
        return PG_RESEARCH
    if not v:
        return ""
    if "special" in low:
        return "Specialisation Elective" if "elective" in low else "Specialisation Core"
    if "open" in low or "multi" in low:
        return "Open Elective"
    if "elective" in low or "minor" in low:
        return PG_ELECTIVE
    return "Generic Core"


# the School of Sciences' second SEC, beside Skill Enhancement (app/sos.py)
SEC_TD = "SEC (TD/PCL)"
# Law's own pop-up categories, in every batch: rows Optional 1, Honours 1 … (app/law.py)
LAW_CHOICE = ("Optional", "Honours")
# the second Core of Law's five-year programmes, beside Core (Law), which is Major (Core)
LAW_CORE = ("Core (BA)", "Core (BBA)")
# a clinical paper of Law's LL.B.s (its Course type may say Clinical too)
LAW_CLINICAL = "Clinical"


def course_category(value, credits=None, title="", flow=False, pg=False, law=False, sos=False):
    """A course group as one of the course categories: a group already one of
    them stays; any other word (an older draft's, a pack's own) becomes the
    category it stands for. A course with no credits is counted as non-credit
    by its zero, whichever category it sits in. A PG programme's course is
    one of the PG Course Matrix's six categories (PG_CATEGORIES). Law keeps
    Optional and Honours in every batch, its LL.B. also Core (BA), Core (BBA),
    Clinical and No Credit, and the current LL.M. (law=True, not "earlier") SEC (app/law.py); the School of
    Sciences keeps Major (DSE) and SEC (TD/PCL) (app/sos.py)."""
    if law and str(value or "").strip() in LAW_CHOICE:
        return str(value).strip()
    if law and not pg and str(value or "").strip() in LAW_CORE + (LAW_CLINICAL, "Mandatory Non-Credit Course"):
        return str(value).strip()
    if law is True and pg and str(value or "").strip() == "Skill Enhancement Courses (SEC)":
        return str(value).strip()
    if pg:
        return _pg_category(value, credits, title)
    v = str(value or "").strip()
    if v in NEP_CATEGORIES or v == SEC_TD:
        return v
    if sos and v == "Discipline Specific Elective (DSE)":
        return v
    if flow and v in FLOW_CATEGORIES:
        return v                       # a No UGC department keeps its own categories (DSE, PCC, BSC …)
    if v in _OLDER_GROUPS:
        return _OLDER_GROUPS[v]
    # the group's own words decide; a course's title only when it has no group
    low = (v or str(title or "")).lower()
    if any(w in low for w in ("research", "thesis", "dissertation", "project", "patent")):
        return "Research Project / Dissertation"
    if "internship" in low:
        return "Summer Internship"
    if not v:
        return ""
    if "minor" in low:
        return "Minor Stream"
    if "open" in low or "multi" in low:
        return "Multidisciplinary"
    if "skill" in low:
        return "Skill Enhancement Courses (SEC)"
    if "ability" in low or "language" in low:
        return "Ability Enhancement Courses (AEC)"
    if "value" in low:
        return "Value Added Courses (VAC)"
    return "Major (Core)"


# course groups that carry no credits; counted in their own columns
NON_CREDIT_GROUPS = ["Mandatory Non-Credit Course", "Mandatory Non-Credit Audit Course", "Mandatory Non-Credit"]

COURSE_TYPES = ["Theory", "Practical", "Theory + Practical", "Project", "Internship", "Seminar"]

FEEDBACK_SOURCES = ["Faculty", "Student", "Alumni", "Employer", "Industry", "Parent", "Academic Peer"]

APPROVAL_LEVELS = [
    "Head of the Department",
    "Dean / Director",
    "Office of Academics Verification",
    "Academic Council",
    "Board of Management",
]


# --------------------------------------------------------------------------
# Stage 1 — Department Information
# --------------------------------------------------------------------------

DEPARTMENT_INFORMATION = {
    "key": "dept_info",
    "group": "Level 0 · Department",
    "title": "Department Information",
    "blurb": "",
    "sections": [
        {
            "key": "identity",
            "title": "Department identity",
            "type": "fields",
            "display": "cards",
            # copied from the Office of Academics record on every open; the
            # department cannot change it — the Office corrects the record
            "frozen": True,
            "fields": [
                {"name": "dept_name", "label": "Department name", "type": "text", "required": True,
                 "prefill": "dept_name", "help": "Exactly as it appears on official university records."},
                {"name": "faculty", "label": "Faculty", "type": "text", "prefill": "faculty"},
                {"name": "school", "label": "School", "type": "text", "required": True,
                 "prefill": "school"},
                {"name": "campus", "label": "Campus", "type": "select", "required": True,
                 "options": CAMPUSES, "prefill": "campus"},
                {"name": "academic_year", "label": "Academic year", "type": "readonly", "prefill": "academic_year"},
            ],
        },
        {
            "key": "strength",
            "title": "Faculty and students",
            "type": "fields",
            "fields": [
                {"name": "faculty_count", "label": "Number of faculty", "type": "integer",
                 "required": True, "min": 0, "max": 5000},
                # UG and PG apart; a level the department does not run may stay empty (0)
                *[{"name": f"{lv}_{when}", "label": f"{lv.upper()} students in {words}", "type": "integer",
                   "required": True, "min": 0, "max": 100000}
                  for lv in ("ug", "pg")
                  for when, words in (("first_semester", "1st semester"), ("higher_semesters", "the higher semesters"))],
                # UG + PG, added up (add_students); the keys stay as they were saved
                # when the two were not asked apart, so those numbers still show
                {"name": "students_first_year", "label": "Total in 1st semester (UG + PG)", "type": "readonly"},
                {"name": "students_final_semester", "label": "Total in the higher semesters (UG + PG)",
                 "type": "readonly"},
            ],
        },
        {
            "key": "programmes_offered",
            "title": "Programmes offered",
            "help": "Choose the programmes you run this year from the list. Not in the list? Type its name and add it.",
            "type": "programme_list",
            "degrees": ["UG", "PG", "PG-1Yr", "PGD"],
            # the tabs the list is split into, by the workbook's Degree column
            "tabs": [{"key": "UG", "label": "UG programmes", "degrees": ["UG"]},
                     {"key": "PG", "label": "PG programmes",
                      "degrees": ["PG", "PG-1Yr", "PGD"]}],
            "rules": ["programmes_offered_valid"],
            # what the Excel and Word exports print for each programme
            "columns": [
                {"name": "programme_code", "label": "Code"},
                {"name": "programme_name", "label": "Programme"},
                {"name": "degree", "label": "Degree"},
                {"name": "source", "label": "From"},
                {"name": "decision", "label": "Offered / not offered"},
            ],
        },
    ],
}



# --------------------------------------------------------------------------
# Curriculum Matrix wording
# --------------------------------------------------------------------------

NEP_FRAMEWORKS = ["NEP 2020", "CBCS", "Outcome Based Education", "Other"]

TRACKS = ["All semesters", "Honours", "Honours with Research"]

# the university-wide wording from the sample curriculum
DEFAULT_REGULATIONS = {
    "reservation_policy": "Reservation Policy as prescribed by Central Government and UGC "
                          "Guidelines",
    "selection_procedure": "Jain Entrance Test (JET) / Personal Interview. The selection "
                           "procedure for the Multiple Entry would be as per the University's "
                           "Lateral Entry Rules.",
    "medium": "English",
    "pattern": "Semester Model",
    "assessment": "The courses will have 50% Continuous Assessment and 50% Term End "
                  "(University) examination. However, some courses (not more than 10% of the "
                  "total programme credits) may have 100% Continuous Assessment.",
    "passing": "The assessment of the student for each examination is done based on relevant "
               "performance. Maximum Grade Point (GP) is 10 corresponding to O (Outstanding). "
               "For all courses, a student is required to secure a minimum of 35% marks "
               "separately in ESE and 40% in aggregate in a course to secure a pass grade. "
               "(The Percentage Weightage of CA to ESE is 50:50 for theory courses.) A “R” "
               "(Reappear) Grade will be awarded for his/her unsatisfactory performance, i.e. if "
               "the score is less than 40% aggregate.\n"
               "Students should pass in each semester separately by securing a minimum Semester "
               "Grade Point Average (SGPA) of 4.0 on a 10-point scale. For successful completion "
               "of a programme, the student should secure a minimum Cumulative Grade Point Average "
               "(CGPA) of 4.0 at the end of the year. The University awards a Certificate / "
               "Diploma / Degree / Honours to the student.",
    "award": "Under Graduate Certificate will be awarded at the end of semester 2 by taking into "
             "consideration the performance of all semester examinations, subject to obtaining a "
             "minimum 4.00 CGPA and the successful completion of the 04-credit Vocational Course "
             "in the summer. The qualification shall correspond to NCrF Level 4.5.\n"
             "Under Graduate Diploma will be awarded at the end of semester 4 by taking into "
             "consideration the performance of all semester examinations, subject to obtaining a "
             "minimum 4.00 CGPA and the successful completion of the 04-credit Vocational Course "
             "in the summer. The qualification shall correspond to NCrF Level 5.0.\n"
             "The Bachelor's degree in the programme, with the applicable Minor, will be awarded "
             "at the end of semester VI by taking into consideration the performance of all "
             "semester examinations, subject to obtaining a minimum 4.00 CGPA. The qualification "
             "shall correspond to NCrF Level 5.5.\n"
             "The Bachelor's degree (Honours) in the programme, with the applicable Minor, will be "
             "awarded at the end of semester VIII by taking into consideration the performance of "
             "all semester examinations, subject to obtaining a minimum 4.00 CGPA. The "
             "qualification shall correspond to NCrF Level 6.0.\n"
             "The Bachelor's degree (Honours with Research) in the programme, with the applicable "
             "Minor, will be awarded at the end of semester VIII by taking into consideration the "
             "performance of all semester examinations, subject to obtaining a minimum 4.00 CGPA. "
             "The qualification shall correspond to NCrF Level 6.0.",
}



def programme_field(name) -> str:
    """The subject of a programme from its catalogue name: "Bachelor of Computer
    Applications (Honours / Honours with Research) with specialisation in …"
    gives "Computer Applications"."""
    n = re.sub(r"\([^)]*\)", " ", str(name or ""))
    n = re.split(r"\bwith\s+specialisation\b", n, maxsplit=1, flags=re.I)[0]
    n = re.sub(r"^\s*(Bachelor|Master)s?\s+(of|in)\s+", "", n, flags=re.I)
    return " ".join(n.split()).strip(" -,.")


def award_wording(text, programme_name, specialisation="") -> str:
    """Item 12's wording for this programme: "in the programme" becomes the
    programme with its major specialisation in brackets, as in
    "The Bachelor's degree in Computer Applications (Artificial Intelligence and Machine Learning)"."""
    field = programme_field(programme_name)
    if not field:
        return text
    spec = " ".join(str(specialisation or "").split())
    named = f"in {field}" + (f" ({spec})" if spec else "")
    return str(text).replace("in the programme", named)


# the PG Course Matrix's own wording where it differs from the UG template
PG_REGULATIONS = {
    "selection_procedure": "Jain Entrance Test (JET) / Personal Interview.",
    "pattern": "Semester",
    "assessment": "The courses will have 60% Continuous Assessment and 40% Term End (University) "
                  "examination. However, some courses (not more than 10% of the total programme "
                  "credits) may have 100% Continuous Assessment.",
    "passing": "The assessment of the student for each examination is done based on performance. "
               "Maximum Grade Point (GP) is 10 corresponding to O (Outstanding). For all courses, a "
               "student is required to pass both Continuous Assessment and Term End examinations "
               "separately with a minimum Grade Point corresponding to Grade P. Students securing "
               "less than the minimum marks in any head of passing will be declared FAIL. The "
               "University awards the degree to the student who has achieved the minimum CGPA, out "
               "of a maximum of 10 CGPA, for the Programme.",
    "award": "The Master's degree will be awarded at the end of the final semester examination, "
             "taking into consideration the performance in all semester examinations, after "
             "obtaining a minimum of 4.00 CGPA out of 10 CGPA.",
}


# --------------------------------------------------------------------------
# Stage 1 — Pre-BoS  (DIAC and DPAC only)
# --------------------------------------------------------------------------

PRE_BOS = {
    "key": "pre_bos",
    "group": "Stage 1 · Pre-BoS",
    "title": "Pre-BoS",
    "blurb": "Upload the signed DIAC and DPAC composition documents.",
    "source_templates": [
        "[Template] Composition of DIAC.docx",
        "[Template] Composition of the Program Assessment Committee Template.docx",
    ],
    "sections": [
        {
            "key": "pre_bos_files",
            "title": "Signed composition documents",
            "help": "Please fill in and upload the DIAC, DPAC, and Pre-BoS templates in the respective sections.",
            "type": "fields",
            "fields": [
                {"name": "diac_signed",
                 "label": "Composition of the Department Industry-Academia Cell (DIAC)",
                 "type": "file", "required": True, "wide": True, "accept": ".pdf,.docx,.doc",
                 "template": "templates/Composition_of_DIAC.docx",
                 "help": "The filled form — Word, or the signed PDF / scanned copy. A Word file is "
                         "checked row by row and any blank category is listed as a reminder."},
                {"name": "dpac_signed",
                 "label": "Composition of the Department Programme Assessment Committee (DPAC)",
                 "type": "file", "required": True, "wide": True, "accept": ".pdf,.docx,.doc",
                 "template": "templates/Composition_of_PAC.docx",
                 "help": "The filled form — Word, or the signed PDF / scanned copy. A Word file is "
                         "checked row by row and any blank category is listed as a reminder."},
                {"name": "pre_bos_minutes", "label": "Minutes of the Meeting (Pre-BoS)",
                 "type": "file", "required": True, "wide": True, "accept": ".pdf,.docx,.doc",
                 "template": "templates/Minutes_of_Pre-BoS_Meeting.docx",
                 "help": "The minutes of the Pre-BoS meeting, signed — PDF or Word."},
                {"name": "notes", "label": "Note to the Office of Academic Affairs", "type": "textarea",
                 "rows": 2, "wide": True, "help": "Optional."},
            ],
        },
    ],
}


# --------------------------------------------------------------------------
# Stage 2 — BoS Documents  (upload folder)
# --------------------------------------------------------------------------

BOS_DOCUMENTS = {
    "key": "bos_documents",
    "group": "Stage 2 · BoS Documents",
    "title": "BoS Documents",
    "blurb": "",
    "sections": [
        {
            "key": "meeting",
            "title": "BoS meeting",
            "type": "fields",
            "fields": [
                {"name": "bos_date", "label": "Date of the BoS meeting", "type": "date", "required": True,
                 "help": "Filled into every Course Revision Log automatically."},
            ],
        },
        {
            "key": "bos_files",
            "title": "BoS documents",
            # one row per document, opened with a click to upload
            "display": "accordion",
            "help": "Kindly select and upload the relevant document.",
            "type": "fields",
            "fields": [
                {"name": "bos_composition", "label": "Composition of BoS Members", "type": "file", "template": "templates/Composition_of_BoS_Members.docx",
                 "required": True, "wide": True, "accept": ".pdf,.docx,.doc",
                 "help": "The table of categories, roles and members — Word, or the signed PDF / scanned "
                         "copy. A Word file is checked row by row and any category with no member is listed "
                         "as a reminder."},
                {"name": "external_profiles", "label": "Profiles of External Experts", "type": "file", "template": "templates/Profile_of_External_Expert.docx",
                 "required": True, "wide": True, "multiple": True, "accept": ".pdf,.docx,.doc,.zip",
                 "help": "One file per expert, or all of them at once."},
                {"name": "minutes", "label": "Minutes of Meeting (MoM)", "type": "file", "template": "templates/Minutes_of_BoS_Meeting.docx",
                 "required": True, "wide": True, "accept": ".pdf,.docx,.doc"},
                {"name": "geotagged_photos", "label": "Geotagged photos of the meeting", "type": "file",
                 "required": True, "wide": True, "multiple": True,
                 "accept": ".jpg,.jpeg,.png,.pdf,.zip"},
                {"name": "attendance", "label": "Scanned Attendance Sheet", "type": "file", "template": "templates/Attendance_Sheet_BoS.docx",
                 "required": True, "wide": True, "accept": ".pdf,.jpg,.jpeg,.png"},
                {"name": "vision_mission",
                 "label": "Department Vision, Mission, PEOs and POs", "type": "file", "template": "templates/Vision_Mission_PEOs_POs.docx",
                 "required": True, "wide": True, "accept": ".pdf,.docx,.doc"},
                {"name": "feedback_curriculum",
                 "label": "Stakeholder Feedback (For Curriculum Design and Development)",
                 "type": "file", "template": "templates/Stakeholder_Feedback_Curriculum.docx", "required": True, "wide": True, "multiple": True,
                 "accept": ".pdf,.docx,.xlsx",
                 "help": "The responses or the e-mails from industry experts, alumni, employers "
                         "and others reviewing the curriculum."},
                {"name": "feedback_new_programme", "label": "Stakeholder Feedback (New Programme)",
                 "type": "file", "template": "templates/Stakeholder_Feedback_New_Programme.docx", "wide": True, "multiple": True, "accept": ".pdf,.docx,.xlsx",
                 "help": "Only if the department is proposing a new programme."},
            ],
        },
    ],
}


# --------------------------------------------------------------------------
# Stage 3 — Curriculum: per programme, Curriculum · Syllabus · Course Revision
# --------------------------------------------------------------------------

PROGRAMME_CURRICULUM = {
    "key": "prog_curriculum",
    "parent": "curriculum",
    "group": "Stage 3 · Curriculum",
    "title": "Curriculum",
    "blurb": "",
    "per_programme": True,
    "sections": [
        {
            "key": "details",
            "title": "Programme details",
            "type": "fields",
            "fields": [
                # code and name come from Department Information and head the
                # page already — kept for the record, not shown or asked again
                {"name": "programme_code", "label": "Programme code", "type": "readonly",
                 "prefill": "programme_code", "hidden": True},
                {"name": "programme_name", "label": "Programme", "type": "readonly",
                 "prefill": "programme_name", "wide": True, "hidden": True},
                # asked of a PG programme only (for_level); a UG programme's degree is
                # worked out from its structure (workflow.curriculum_degree)
                {"name": "degree_level", "label": "Degree / Duration", "type": "select",
                 "required": False, "options": DEGREE_LEVELS, "prefill": "degree_level",
                 "reload_on_change": True},
                # the specialisation (Corporate Finance), then the minors on offer —
                # each minor is a bucket of courses in Annexure I below
                {"name": "specialisation", "label": "Specialisation", "type": "text",
                 "placeholder": "For example: Corporate Finance"},
                {"name": "minor_streams", "label": "Minors", "type": "name_list", "wide": True,
                 "item": "minor", "max_items": 12,
                 # renaming or removing a minor carries over to its courses
                 "renames": {"section": "minors", "field": "minor_title"},
                 "placeholder": "For example: Analytics",
                 "help": "Each minor the programme offers — Analytics, Digital Marketing, Logistics and Supply Chain "
                         "Management … Each one gets its own list of courses in Annexure I below."},
                # the current batch's first year to the year the programme ends
                # (2026-2029 for a 3-year UG), until the department types its own:
                # numbers only, "23-24" read as 2023-2024 (normalise_batch)
                {"name": "batch", "label": "Batch", "type": "text", "prefill": "batch_auto",
                 "placeholder": "2026-2029", "inputmode": "numeric", "batch_years": True,
                 "help": "Type the years in numbers only, as 2026-2029. A short form is understood: "
                         "23-24 becomes 2023-2024; 2026 alone runs to the end of the degree."},
            ],
        },
        {
            "key": "profile",
            "title": "Regulations — programme profile",
            "help": "Please provide the relevant details for all 12 sections as requested.",
            "type": "fields",
            "fields": [
                {"name": "objective", "label": "1. Objective", "type": "textarea", "required": True,
                 "rows": 5, "min_items": 2, "wide": True,
                 "help": "Please provide 2–6 learning objectives, aligned with Bloom’s Taxonomy."},
                # the programme's outcomes, side by side, one box each: every course's
                # CO-PO-PSO Mapping in the Syllabus has a column for each
                {"name": "programme_outcomes", "label": "1.A Programme Outcomes (POs)", "type": "outcome_list",
                 "prefix": "PO", "required": True, "max_items": PO_MAX, "min_warn": PO_MIN,
                 "help": "7 to 12 POs, as the University's guidelines say. PO1 is open — add PO2, PO3 …; × removes one. Each is a column of every course's CO-PO-PSO Mapping."},
                # the PSOs sit to the right of the POs, on the same line
                {"name": "programme_specific_outcomes", "label": "1.B Programme Specific Outcomes (PSOs)",
                 "type": "outcome_list", "prefix": "PSO", "required": True, "max_items": PSO_MAX,
                 "unless": "pso_na",
                 "help": "PSO1 is open — add PSO2, PSO3 …; × removes one. Each is a column of every course's CO-PO-PSO Mapping."},
                # PSOs do not apply to every programme (BBA has none): then none is
                # asked, and each course's mapping is a CO-PO Mapping
                {"name": "pso_na", "label": "PSOs are not applicable to this programme", "type": "checkbox",
                 "wide": True},
                {"name": "duration_months", "label": "2. Duration (in months)", "type": "integer",
                 "required": True, "min": 6, "max": 72},
                {"name": "intake", "label": "3. Student Intake", "type": "integer", "required": True,
                 "min": 1, "max": 2000},
                {"name": "reservation_policy", "label": "4. Reservation", "type": "fixed", "wide": True,
                 "prefill_text": DEFAULT_REGULATIONS["reservation_policy"],
                 "fixed_table": [
                     {"head": "I. Within the sanctioned Student Intake",
                      "items": ["a) SC (In Percentage)", "b) ST (In Percentage)",
                                "c) Differently abled (In Percentage)",
                                "d) Defence (In Percentage)"],
                      "note": DEFAULT_REGULATIONS["reservation_policy"]},
                     {"head": "II. Over and above the sanctioned Student Intake",
                      "items": ["a) Kashmiri Migrants (In Seats)",
                                "International Students (In Percentage)"],
                      "note": DEFAULT_REGULATIONS["reservation_policy"]},
                 ],
                 "office_filled": True,
                 "help": "Already filled by the Office of Academic Affairs; nothing to fill in."},
                {"name": "eligibility", "label": "5. Eligibility", "type": "textarea",
                 "required": True, "rows": 3, "wide": True,
                 "placeholder": "For example: A student who has passed Level 4 / Class 12 "
                                "schooling or its equivalent shall be eligible …", "tab_fill": True},
                {"name": "selection_procedure", "label": "6. Selection procedure", "type": "textarea",
                 "required": True, "rows": 2, "wide": True,
                 "prefill_text": DEFAULT_REGULATIONS["selection_procedure"]},
                {"name": "medium", "label": "7. Medium of instruction", "type": "text",
                 "required": True, "prefill_text": DEFAULT_REGULATIONS["medium"]},
                {"name": "pattern", "label": "8. Programme pattern", "type": "text",
                 "required": True, "prefill_text": DEFAULT_REGULATIONS["pattern"]},
                {"name": "course_specialisation", "label": "9. Course & specialisation",
                 "type": "text", "required": True, "wide": True,
                 "derive_from": ["details.programme_name", "details.specialisation", "details.minor_streams"],
                 "placeholder": "For example: BCom (Corporate Finance) Honours / Honours with "
                                "Research — minors as per Annexure I"},
                {"name": "assessment", "label": "10. Assessment", "type": "textarea",
                 "required": True, "rows": 3, "wide": True,
                 "prefill_text": DEFAULT_REGULATIONS["assessment"]},
                {"name": "passing", "label": "11. Standard of passing", "type": "textarea",
                 "required": True, "rows": 5, "wide": True,
                 "prefill_text": DEFAULT_REGULATIONS["passing"]},
                {"name": "award", "label": "12. Award of degree / diploma / certificate",
                 "type": "textarea", "required": True, "rows": 5, "wide": True,
                 "prefill_text": DEFAULT_REGULATIONS["award"]},
            ],
        },
        {
            "key": "credit_classification",
            "title": "Classification of Credits and Number of Non-Credit Courses",
            "help": "The Credit table will be automatically populated based on the courses added to the programme structure below.",
            "type": "credit_distribution",
            "show": "classification",
        },
        {
            "key": "semester_structure",
            "title": "Programme structure — semester scheme",
            "help": "Enter one course per row. Semesters 1 – 6 make the 3-year degree; semesters 7 and 8 under Honours and under Honours with Research are optional — fill them only if the programme offers them.",
            "type": "table",
            "min_rows": 1,
            "columns": [
                {"name": "semester", "label": "Semester", "type": "integer", "required": True,
                 "min": 1, "max": 8, "choices": SEMESTERS, "width": "64px"},
                {"name": "nep_category", "label": "Course category", "type": "select", "required": True,
                 "options": NEP_CATEGORIES, "option_labels": CATEGORY_LABELS},
                {"name": "course_code", "label": "Course code", "type": "text",
                 "pattern": "^[A-Za-z0-9][A-Za-z0-9 /\\-.]{1,60}$", "width": "110px",
                 "help": "For example 26BCC1C01."},
                {"name": "course_title", "label": "Course title", "type": "text", "required": True},
                {"name": "l", "label": "L", "type": "integer", "required": True, "min": 0, "max": 10,
                 "width": "56px", "help": "Lecture hours"},
                {"name": "t", "label": "T", "type": "integer", "required": True, "min": 0, "max": 10,
                 "width": "56px", "help": "Tutorial hours"},
                {"name": "p", "label": "P", "type": "integer", "required": True, "min": 0, "max": 20,
                 "width": "56px", "help": "Practical hours"},
                {"name": "e", "label": "E", "type": "integer", "required": True, "min": 0, "max": 20,
                 "width": "56px", "help": "Experiential hours"},
                {"name": "credits", "label": "Credits", "type": "integer", "required": True,
                 "min": 0, "max": 20, "width": "76px"},
                # every course is out of 100: both marks are typed, and CA + ESE
                # must make 100 (20 + 80, 50 + 50) — the page says so if not
                {"name": "cia", "label": "Continuous Assessment marks", "short": "CA marks", "type": "integer",
                 "required": True, "min": 0, "max": MARKS_TOTAL, "sums_with": "ese"},
                {"name": "ese", "label": "End Semester Examination marks", "short": "ESE marks", "type": "integer",
                 "required": True, "min": 0, "max": MARKS_TOTAL, "sums_with": "cia"},
                {"name": "total_marks", "label": "Total marks", "type": "integer", "required": True,
                 "min": MARKS_TOTAL, "max": MARKS_TOTAL, "fixed_value": MARKS_TOTAL},
                {"name": "syllabus", "label": "Syllabus", "type": "syllabus_link",
                 "help": "Yes: this course has a syllabus — the link opens it in the current batch. No: it has none. "
                         "Always Yes in semesters 1 and 2."},
                {"name": "revision", "label": "Revision", "type": "revision_link",
                 "help": "Yes: this course is revised in this BoS — the link opens it in the Syllabus, where its revision "
                         "is answered. No: it is not. "
                         "Always Yes in semesters 1 and 2."},
            ],
            "rules": [
                "ltpe_credit_arithmetic",
                "marks_add_up",
                "semester_within_duration",
                "unique_course_codes",
                "first_year_has_syllabus_and_revision",
            ],
        },
        {
            "key": "credit_distribution",
            "title": "Summary",
            "help": "Worked out from the programme structure, checked against UGC Table 2.",
            "type": "credit_distribution",
            "show": "summary",
            "rules": ["ugc_table2_minimums", "ugc_total_credits"],
        },
        {
            "key": "minors",
            "title": "Minor / Honours — Annexure I",
            "help": "One list for each minor named under Programme details › Minors: its courses, "
                    "semester by semester.",
            # the rows are grouped by minor, one list each (stage.js)
            "buckets_from": "details.minor_streams", "bucket_field": "minor_title",
            "type": "table",
            "min_rows": 0,
            "columns": [
                {"name": "minor_title", "label": "Minor", "type": "text", "required": True,
                 "help": "One of the minors under Programme details › Minors."},
                {"name": "semester", "label": "Semester", "type": "integer", "required": True,
                 "min": 1, "max": 8, "choices": SEMESTERS, "width": "84px"},
                {"name": "course_code", "label": "Course code", "type": "text", "width": "130px"},
                {"name": "course_title", "label": "Course title", "type": "text", "required": True},
                {"name": "credits", "label": "Credits", "type": "integer", "required": True,
                 "min": 0, "max": 20, "width": "76px"},
            ],
        },
        {
            "key": "curriculum_file",
            "title": "Curriculum document",
            # not shown on its own: the file is uploaded with the Upload button
            # over the programme structure table
            "hidden": True,
            "type": "fields",
            "fields": [
                {"name": "document", "label": "Curriculum Matrix (PDF, Word or Excel)", "type": "file",
                 "wide": True, "accept": ".pdf,.docx,.doc,.xlsx,.xls,.csv"},
            ],
        },
    ],
}




PROGRAMME_SYLLABUS = {
    "key": "prog_syllabus",
    "parent": "curriculum",
    "group": "Stage 3 · Curriculum",
    "title": "Syllabus — current batch",
    # shows the current batch (Admin > Settings) beside the title
    "batch": "current",
    "blurb": "",
    "per_programme": True,
    "sections": [
        {
            # one sheet per course, laid out as the syllabus template is —
            # nothing on the page but the template's own content
            "key": "courses",
            "title": "",
            "type": "table",
            "min_rows": 1,
            "display": "sheet",
            "card": {"code": "course_code", "name": "course_title", "noun": "course"},
            "columns": [
                # Course Information: the course's own line of the Curriculum table —
                # its semester, credits, L-T-P-E and CA : ESE come from there, not typed again
                {"name": "course_title", "label": "Course Title", "type": "text", "required": True},
                {"name": "course_code", "label": "Course Code", "type": "text", "required": True},
                {"name": "semester", "label": "Semester", "type": "integer", "min": 1, "max": 10,
                 "hidden": True},
                {"name": "ltpe", "label": "L-T-P-E", "type": "readonly", "hidden": True},
                {"name": "credits", "label": "Credits", "type": "number", "required": True,
                 "min": 0, "max": 20},
                {"name": "hours_per_week", "label": "Hours per week", "type": "integer",
                 "min": 0, "max": 40, "hidden": True},
                # contact hours: (L + T + P + E) a week × 15 weeks
                {"name": "teaching_hours", "label": "Contact Hours", "type": "integer",
                 "required": True, "min": 0, "max": 600},
                {"name": "ca_ese", "label": "CA : ESE", "type": "readonly", "hidden": True},
                {"name": "objectives", "label": "Course Objectives", "type": "textarea", "required": True,
                 "rows": 5, "min_items": 1,
                 "placeholder": "To explain …\nTo develop …  — one per line"},
                # the Course Outcomes, each with its Bloom's Taxonomy level ([{text, bloom}]);
                # "outcomes" is the same, one per line, for the checks and the exports
                {"name": "co_table", "label": "Course Outcomes and Bloom's levels", "type": "readonly",
                 "hidden": True},
                {"name": "outcomes", "label": "Course Outcomes", "type": "textarea", "required": True,
                 "rows": 5, "min_items": 3},
                # CO-PO-PSO Mapping: one row a CO, {"PO1": "3", …, "PSO4": "-"}
                {"name": "co_po", "label": "CO-PO-PSO Mapping", "type": "readonly", "hidden": True},
                # its Articulation row, each column's figure as the department enters it
                {"name": "articulation", "label": "Articulation", "type": "readonly", "hidden": True},
                {"name": "modules", "label": "Course Content", "type": "module_compare", "compare": False,
                 "required": True},
                {"name": "text_books", "label": "Text Books", "type": "textarea", "required": True,
                 "rows": 4, "min_items": 1,
                 "placeholder": "Author (Year). Title (edition). Publisher.  — one per line"},
                {"name": "books", "label": "Book References", "type": "textarea", "required": True,
                 "rows": 4, "min_items": 1,
                 "placeholder": "Author: Year, Title, Publisher  — one per line"},
                {"name": "web_references", "label": "Web References", "type": "textarea", "rows": 3,
                 "placeholder": "Name of the site  https://…  — one per line"},
                # kept from the earlier template, now optional
                {"name": "pedagogy", "label": "Pedagogy", "type": "textarea",
                 "rows": 2, "placeholder": "Classrooms lecture, Case studies, Tutorial Classes, "
                                           "Group discussion, Seminar & field work etc.,",
                 "tab_fill": True},
                {"name": "skill_activities", "label": "Skill Development Activities", "type": "textarea",
                 "rows": 4, "placeholder": "1. …\n2. …  — one per line"},
            ],
            "rules": ["course_codes_known", "bloom_verbs_present", "outcomes_have_bloom_levels",
                      "co_po_mapping_valid"],
        },
    ],
}


REVISION_TYPES = ["Major Revision", "Minor Revision"]

def _plain_syllabus(key: str, title: str, blurb: str) -> dict:
    """The syllabus template, as another form: Course Revision and the
    earlier batches use the very same sheet."""
    import copy
    part = copy.deepcopy(PROGRAMME_SYLLABUS)
    part.pop("batch", None)
    part.update({"key": key, "title": title, "blurb": blurb})
    for sec in part["sections"]:
        if sec["key"] == "courses":
            sec["rules"] = ["bloom_verbs_present"]
    return part


# Course Revision, as the syllabus revision document lays it out (BBA
# Syllabus Revision 2024): who and when, the (A)–(D) summary with the
# course-wise % change by semester, then one module-wise table per course —
# the previous syllabus beside the revised one, % change per module and the
# average. Filled from the syllabi: revised from the current batch, previous
# from the latest earlier batch.
PROGRAMME_REVISION = {
    "key": "prog_revision",
    "parent": "curriculum",
    "group": "Stage 3 · Curriculum",
    "title": "Course Revision",
    "blurb": "",
    "per_programme": True,
    "sections": [
        {
            "key": "header",
            "title": "Percentage of change in syllabus revision for",
            "type": "fields",
            "fields": [
                {"name": "programme_name", "label": "Name of the programme", "type": "readonly",
                 "prefill": "programme_name", "wide": True},
                {"name": "programme_code", "label": "Programme code", "type": "readonly",
                 "prefill": "programme_code"},
                {"name": "department", "label": "Name of the department", "type": "readonly",
                 "prefill": "dept_name"},
                {"name": "revision_year", "label": "Year of revision", "type": "readonly",
                 "prefill": "revision_year"},
            ],
        },
        {
            "key": "revision_summary",
            "title": "Summary",
            "type": "revision_summary",
            "source": "courses",
            "threshold": 30,
        },
        {
            "key": "courses",
            "title": "Percentage of change in syllabus — module-wise for all courses",
            "type": "table",
            "min_rows": 1,
            "display": "revision",
            "columns": [
                {"name": "course_code", "label": "Subject code", "type": "text", "required": True},
                {"name": "course_title", "label": "Subject / course title", "type": "text",
                 "required": True},
                {"name": "semester", "label": "Semester", "type": "integer", "min": 1, "max": 8,
                 "choices": SEMESTERS},
                {"name": "year_previous", "label": "Year of previous revision", "type": "text",
                 "pattern": "^[0-9]{4}$"},
                {"name": "year_latest", "label": "Year of latest revision", "type": "text",
                 "pattern": "^[0-9]{4}$"},
                {"name": "prev_code", "label": "Previous subject code", "type": "text"},
                {"name": "prev_title", "label": "Previous subject / course title", "type": "text"},
                {"name": "modules", "label": "Modules", "type": "module_compare", "required": True},
                {"name": "avg_change", "label": "Average percentage on revision", "type": "readonly"},
            ],
        },
    ],
}


PARTS = [PROGRAMME_CURRICULUM, PROGRAMME_SYLLABUS, PROGRAMME_REVISION]


# --------------------------------------------------------------------------
# Syllabi of earlier batches — the same template, one form per batch year.
# Which years are shown is set in Admin > Settings; a form exists for every
# year from 2010 so a year can be added without a code change. They are a
# record, not part of the gate: the Curriculum stage completes without them.
# --------------------------------------------------------------------------

def batch_label(start: int) -> str:
    return f"{start}–{start + 1}"


def batch_key(start: int) -> str:
    return f"prog_syllabus_b{start}"


def normalise_batch(text, years=None) -> str:
    """A batch typed in Programme details as "YYYY-YYYY": numbers only;
    "23-24" or "2023-24" becomes 2023-2024, and a year alone runs `years` on
    (2026 for a 3-year degree: 2026-2029). "" when it cannot be read."""
    nums = re.findall(r"\d+", str(text or ""))
    def full(n):
        if len(n) == 2:
            return 2000 + int(n)
        return int(n) if len(n) == 4 else None
    if not nums or len(nums) > 2:
        return ""
    start = full(nums[0])
    if not start or not 1990 <= start <= 2099:
        return ""
    if len(nums) == 2:
        end = full(nums[1])
        if end is None and len(nums[1]) == 1:
            end = start - start % 10 + int(nums[1])
            if end <= start:
                end += 10
    else:
        end = start + int(years) if years else None
    if not end or end <= start:
        return ""
    return f"{start}-{end}"


def batch_start(label) -> int | None:
    """2024 from "2024-2025", "2024–25", "2024 to 2025" or 2024."""
    import re
    m = re.match(r"\s*((?:19|20)\d{2})", str(label or ""))
    return int(m.group(1)) if m else None


def _batch_courses_columns():
    """The programme structure's columns, for an earlier batch's courses —
    with the same Syllabus and Revision links (a → into that batch's own
    Syllabus page and into Course Revision)."""
    import copy
    sec = next(x for x in PROGRAMME_CURRICULUM["sections"] if x["key"] == "semester_structure")
    cols = [copy.deepcopy(c) for c in sec["columns"]]
    for c in cols:
        # no Yes / No on an earlier batch: each course's syllabus is typed in its Syllabus page
        if c["name"] == "syllabus":
            c["help"] = "Opens this course's syllabus in this batch's Syllabus page."
        elif c["name"] == "revision":
            c["help"] = "Opens this course on this batch's Course Revision page."
    return cols


def _batch_part(start: int) -> dict:
    """An earlier batch's syllabus, as the current batch's is: the courses
    the batch studied (the programme structure's columns, with Syllabus and
    Revision on each row), and below them each course's syllabus — the same
    sheet as the current batch, in the syllabus template."""
    import copy
    label = batch_label(start)
    sheet = copy.deepcopy(next(x for x in PROGRAMME_SYLLABUS["sections"] if x["key"] == "courses"))
    # Course Revision for this batch's courses: the same module-by-module table
    revision = copy.deepcopy(next(x for x in PROGRAMME_REVISION["sections"] if x["key"] == "courses"))
    revision.update({
        "key": "revision_courses",
        "title": f"Course Revision — Batch of {label}",
        "help": "Each course's modules as the batch studied them beside the revised ones, with the "
                "% change. Revision → on a course of this batch's Curriculum opens it here; or fill in "
                "all its courses at once from this batch's Syllabus.",
        "min_rows": 0,
    })
    sheet.update({
        "title": f"Syllabus — Batch of {label}",
        "help": "Each course's syllabus for this batch. Syllabus → on a course of this batch's Curriculum "
                "opens it here; or fill in all its courses at once.",
        "min_rows": 0,
        # its courses are this batch's own, not the current programme structure's
        "rules": ["bloom_verbs_present", "outcomes_have_bloom_levels", "co_po_mapping_valid"],
    })
    return {
        "key": batch_key(start),
        "parent": "curriculum",
        "group": "Stage 3 · Curriculum",
        "title": f"Syllabus — Batch of {label}",
        "blurb": "",
        "per_programme": True,
        "batch": label, "existing_batch": True, "optional": False,
        "sections": [{
            "key": "batch_courses",
            "title": f"Curriculum — Batch of {label}",
            "help": "The courses this batch studied, one per row, as in the programme structure. "
                    "Syllabus → opens the course on this batch's Syllabus page; Revision → opens it on its Course Revision page.",
            "type": "table",
            "min_rows": 0,
            "columns": _batch_courses_columns(),
            "rules": ["ltpe_credit_arithmetic", "marks_add_up", "unique_course_codes", "batch_has_courses",
                      "semester_within_batch"],
        }, sheet, revision],
        # no Programme details (specialisation, minors) and no Minors annexure: an earlier
        # batch is its courses, their syllabi and their revision — a BCA programme adds its
        # Tracks and Sub-tracks (with_batch_tracks)
    }


def without_minors(stage: dict) -> dict:
    """A form with no minors: no Minors list and no Annexure I."""
    import copy
    s = copy.deepcopy(stage)
    s["sections"] = [sec for sec in s["sections"] if sec["key"] != "minors"]
    for sec in s["sections"]:
        if sec["key"] == "details":
            sec["fields"] = [f for f in sec["fields"] if f["name"] != "minor_streams"]
    return s


BATCH_PARTS = [_batch_part(y) for y in range(2010, 2041)]
# (changing these years moves no data: see app/batch_shift.py)
DEFAULT_CURRENT_BATCH = "2027-2028"
DEFAULT_EXISTING_BATCHES = ["2025-2026", "2026-2027"]
DEFAULT_BATCH_SEMESTERS = {"2025": [5, 6], "2026": [3, 4]}
# earlier batches only some faculties are asked for: {faculty: {first year: [semesters]}}
FACULTY_BATCHES = {"Faculty of Engineering and Technology": {2024: [7, 8]}}


def faculty_batches(department) -> dict:
    """{2024: [7, 8]} for an FET department — its faculty's own earlier batches
    (matched on its faculty, else its school); {} for every other one."""
    d = department or {}
    where = " ".join(str(d.get(k) or "") for k in ("faculty", "school")).lower()
    out = {}
    for name, years in FACULTY_BATCHES.items():
        if name.lower() in where:
            out.update(years)
    return out

CURRICULUM = {
    "key": "curriculum",
    "group": "Stage 3 · Curriculum",
    "title": "Curriculum",
    "blurb": "Every programme mapped to the department, UG and PG. Open a programme to fill its "
             "Curriculum and Syllabus (each course's revision is done in the Syllabus).",
    "per_programme": True,
    # Course Revision is no longer a page of its own: each course's revision
    # is done in the Syllabus, and prog_revision is built from it for reports
    "parts": [p["key"] for p in PARTS if p["key"] != "prog_revision"],
    "sections": [],
}


# --------------------------------------------------------------------------
# Ordered stage list  — this order IS the lock order
# --------------------------------------------------------------------------

STAGES = [
    DEPARTMENT_INFORMATION,
    PRE_BOS,
    BOS_DOCUMENTS,
    CURRICULUM,
]

STAGE_KEYS = [s["key"] for s in STAGES]
# every form that can be opened, the per-programme parts included
STAGE_BY_KEY = {s["key"]: s for s in STAGES + PARTS + BATCH_PARTS}


# every upload box takes several files (a signed copy in parts, an annexure …);
# a box that held one file before shows it as the first of its list
for _st in STAGE_BY_KEY.values():
    for _sec in _st.get("sections", []):
        for _f in _sec.get("fields", []) or []:
            if _f.get("type") == "file":
                _f["multiple"] = True
PART_KEYS = [p["key"] for p in PARTS]

GROUP_ORDER = [s["group"] for s in STAGES]


def is_pg(degree_level) -> bool:
    """PG and PG Diploma programmes fill the PG Course Matrix."""
    return programme_level(degree_level) in ("PG", "PGD") if degree_level else False


def ug_degree(rows):
    """A UG programme's degree as its structure shows it: 4-year (Honours with
    Research) once it has courses in semesters 7–8, else 3-year."""
    for r in rows or []:
        try:
            if isinstance(r, dict) and float(r.get("semester")) > 6:
                return "UG - 4 Year (Honours with Research)"
        except (TypeError, ValueError):
            continue
    return "UG - 3 Year"


def for_level(stage: dict, degree_level) -> dict:
    """The Curriculum form as a programme of this level fills it. A PG
    programme has no Honours tracks or minors, opens with the
    PG wording, and chooses a course's category from the PG Course Matrix's
    six (PG_CATEGORIES); a UG programme is as it was."""
    import copy
    if stage and stage.get("existing_batch"):
        # an earlier batch's course list follows the programme's level too
        if degree_level == LAW_UG:
            return with_semesters(stage, 10)
        if not (is_pg(degree_level) or degree_level == "UG - 3 Year"):
            return stage
        # a PG programme has no minors
        s = without_minors(stage) if is_pg(degree_level) else copy.deepcopy(stage)
        for sec in s["sections"]:
            if sec["key"] != "batch_courses":
                continue
            sec["columns"] = [dict(c) for c in sec["columns"]]
            for c in sec["columns"]:
                if c["name"] == "semester":
                    n = 4 if is_pg(degree_level) else 8
                    c["max"], c["choices"] = n, list(range(1, n + 1))
                if c["name"] == "nep_category" and is_pg(degree_level):
                    c["options"], c["option_labels"] = list(PG_CATEGORIES), dict(PG_CATEGORY_LABELS)
        return s
    if not stage or stage.get("key") != "prog_curriculum":
        return stage
    if degree_level == "UG - 3 Year":
        # a 3-year degree: semesters 1 – 6, with 7 and 8 open for the Honours
        # year (a No Honours department keeps 1 – 6: without_honours)
        return stage
    if not is_pg(degree_level):
        return stage
    s = without_minors(stage)               # a PG programme has no minors
    s["level"] = "PG"
    for sec in s["sections"]:
        if sec["key"] == "details":
            # a PG programme chooses its degree; a UG one's comes from its structure
            sec["fields"] = [dict(f, required=True) if f["name"] == "degree_level" else f for f in sec["fields"]]
        if sec["key"] == "semester_structure":
            sec["columns"] = [dict(c) for c in sec["columns"]]
            for c in sec["columns"]:
                if c["name"] == "semester":
                    c["max"], c["choices"] = 4, [1, 2, 3, 4]
                if c["name"] == "nep_category":
                    # the PG Course Matrix's six categories, and only these
                    c["options"], c["option_labels"] = list(PG_CATEGORIES), dict(PG_CATEGORY_LABELS)
            sec["help"] = ("One row per course, with its course category. A Specialisation Elective row is "
                           "a bucket of electives, as a DSE row is: it becomes Specialisation Elective 1, 2 …, "
                           "and the courses a student may choose in it are entered in its pop-up (→ Courses).")
        elif sec["key"] == "credit_classification":
            sec["title"] = "Summary — credits by classification"
            sec["help"] = "The Credit table will be automatically populated based on the courses added to the programme structure below."
        elif sec["key"] == "credit_distribution":
            sec["title"] = "Credits by assessment"
            sec["help"] = "Worked out from the programme structure."
            sec["rules"] = [r for r in sec.get("rules", []) if not r.startswith("ugc_")]
        elif sec["key"] == "profile":
            fields = []
            for f in sec["fields"]:
                if f["name"] in PG_REGULATIONS:
                    f["prefill_text"] = PG_REGULATIONS[f["name"]]
                if f["name"] == "eligibility":
                    f["placeholder"] = ("For example: A bachelor's degree in the discipline or an allied "
                                        "one, with a minimum of 50% marks, from a recognised university.")
                # no Fee item: the profile's 12, numbered as a UG programme's
                fields.append(f)
            sec["fields"] = fields
    # a Specialisation Elective row is a bucket, as a DSE row is (with_slots)
    return with_slots(s, "pg")


def category_groups(data: dict, degree_level, key="semester_structure", flow=False, law=False,
                    sos=False) -> dict:
    """A programme's structure (or an earlier batch's course list, with
    key="batch_courses") with every course group one of the course categories
    (an older draft's Discipline Specific Elective and the like are read as the
    category they stand for). A PG programme's are the PG Course Matrix's six
    (a course saved as Major reads as Generic Core …), and it has no tracks."""
    if not isinstance(data, dict):
        return data
    rows = data.get(key)
    if not isinstance(rows, list):
        return data
    pg = is_pg(degree_level)
    out = []
    for r in rows:
        if isinstance(r, dict):
            r = dict(r)
            r["nep_category"] = course_category(r.get("nep_category"), r.get("credits"), r.get("course_title"),
                                                flow=flow and not pg, pg=pg, law=law, sos=sos)
            if pg:
                r.pop("track", None)
            if sos:
                from .sos import blank_figures
                r = blank_figures(r)          # SEC (TD/PCL) in an odd semester
            if law and not pg:
                from .law import no_credit
                if no_credit(r):
                    r["credits"] = 0          # a No Credit course of Law's LL.B.
        out.append(r)
    data = {**data, key: out}
    if pg and key == "semester_structure" and isinstance(data.get("minors"), list):
        # its Specialisation Electives' courses, each in its slot; a list filled
        # before a PG programme had this annexure is not one of them
        data["minors"] = [m for m in data["minors"] if isinstance(m, dict) and m.get("slot_id")]
    return data


def programme_level(degree_level: str) -> str:
    """UG / PG / PGD, from the degree level."""
    d = str(degree_level or "")
    if d.startswith("PG Diploma"):
        return "PGD"
    return "PG" if d.startswith("PG") else "UG"


def degree_tag(degree_level) -> str:
    """What a UG programme's name carries: (3 Years), (Honours) or (Honours with Research)."""
    return {"UG - 3 Year": "3 Years", "UG - 4 Year (Honours)": "Honours",
            "UG - 4 Year (Honours with Research)": "Honours with Research",
            LAW_UG: "5 Years"}.get(degree_level or "", "")


# "(Honours)", "(3 Years)" — or one typed without its closing bracket
_DEGREE_SUFFIX = re.compile(r"\s*\((?:[^()]*hon(?:ou)?r?s[^()]*|\s*\d\s*years?\s*)\)?\s*$", re.I)


def is_fet(department) -> bool:
    """An Engineering (FET) department: B.Tech has no Honours tracks, so its
    programme names and degree line carry no "(Honours with Research)"."""
    d = department or {}
    where = " ".join(str(d.get(k) or "") for k in ("faculty", "school")).lower()
    return "engineering and technology" in where


# a B.Tech (FET UG) programme: always four years, eight semesters
FET_UG_DEGREE = "UG - 4 Year (Honours with Research)"


def strip_degree_tag(name) -> str:
    """A programme name without its (3 Years) / (Honours …) ending."""
    name = _DEGREE_SUFFIX.sub("", str(name or "").strip())
    return name + ")" if name.count("(") > name.count(")") else name


def degree_label(degree_level) -> str:
    """"UG - 4 Year (Honours with Research)" shown as "UG - 4 Year"."""
    return re.sub(r"\s*\(.*\)\s*$", "", str(degree_level or "")).strip()


def degree_name(name, degree_level) -> str:
    """A UG programme's name with the degree chosen for it: any Honours /
    years ending it already has gives way to (3 Years), (Honours) or
    (Honours with Research)."""
    tag = degree_tag(degree_level)
    name = str(name or "").strip()
    if not tag:
        # a bracket left open is closed
        return name + ")" if name.count("(") > name.count(")") else name
    return f"{_DEGREE_SUFFIX.sub('', name)} ({tag})"


# a Law UG programme (B.A. LL.B., B.B.A. LL.B., LL.B. (Hons)): 10 semesters in one flow
LAW_UG = "UG - 5 Year"


def is_law_ug(programme) -> bool:
    """A UG programme of Law: a Bachelor of Laws (LL.B.) name, or its code."""
    p = programme if isinstance(programme, dict) else {}
    if str(p.get("degree") or p.get("level") or "UG").upper() not in ("UG", ""):
        return False
    if str(p.get("degree_level") or "").startswith("PG"):
        return False
    code = str(p.get("programme_code") or "").strip().upper()
    names = " ".join(str(p.get(k) or "") for k in ("programme_name", "display_name", "name"))
    return code in ("BALLBH", "BBALLB", "LLBHON") or bool(
        re.search(r"\bbachelor\s+of\s+laws\b|\bLL\.?\s?B\b", names, re.I))


def with_semesters(stage: dict, n: int) -> dict:
    """Every semester column of the form offers semesters 1 to n (a Law UG
    programme: 10); the help that says "1 to 8" says so too."""
    import copy
    if not stage or n == 8:
        return stage
    s = copy.deepcopy(stage)
    for sec in s.get("sections", []):
        for c in sec.get("columns") or []:
            if c.get("name") == "semester" and c.get("max") in (6, 8, 10):
                c["max"], c["choices"] = n, list(range(1, n + 1))
        if sec.get("help"):
            sec["help"] = sec["help"].replace("semesters 1 to 8", f"semesters 1 to {n}")
    s["semesters"] = n
    return s


def degree_years(degree_level: str):
    m = {"UG - 3 Year": 3, "UG - 4 Year (Honours)": 4, "UG - 4 Year (Honours with Research)": 4, LAW_UG: 5,
         "PG - 1 Year": 1, "PG - 2 Year": 2, "PG Diploma - 1 Year": 1}
    return m.get(degree_level)


def stage_index(key: str) -> int:
    return STAGE_KEYS.index(key) if key in STAGE_KEYS else -1


def previous_stage(key: str):
    i = stage_index(key)
    return STAGE_KEYS[i - 1] if i > 0 else None


def next_stage(key: str):
    i = stage_index(key)
    return STAGE_KEYS[i + 1] if 0 <= i < len(STAGE_KEYS) - 1 else None


def all_fields(stage: dict):
    """Yield (section, field) for every field in a stage, tables included."""
    for section in stage.get("sections", []):
        if section.get("type") == "table":
            for col in section.get("columns", []):
                yield section, col
        elif section.get("type") == "fields":
            for f in section.get("fields", []):
                yield section, f


# --------------------------------------------------------------------------
# Rules & UGC: a department the Office marks "No UGC" files a UG programme's
# structure as one flow, semesters 1 to 8, with no Honours or Honours with
# Research blocks and no UGC Table 2 check — the credit tables are worked
# out from whatever it enters.
# --------------------------------------------------------------------------

CREDIT_RULE_MODES = {
    "ugc": "UGC — 3-year, Honours, Honours with Research",
    "flow": "No UGC — semesters 1 to 8 in one flow",
}


# schools and faculties on No UGC unless the Office says otherwise: Design,
# Allied Healthcare, every Engineering school or faculty, and Law
_FLOW_BY_DEFAULT = re.compile(r"design|allied\s+health|engineering|\blaw\b", re.I)


def default_flow(department) -> bool:
    d = department or {}
    return bool(_FLOW_BY_DEFAULT.search(" ".join(str(d.get(k) or "") for k in ("school", "faculty"))))


def credit_mode(department) -> str:
    """"flow" (No UGC) or "ugc": the Office's choice, or else by its school."""
    v = (department or {}).get("credit_rules")
    if v in CREDIT_RULE_MODES:
        return v
    return "flow" if default_flow(department) else "ugc"


def is_law_department(department) -> bool:
    """The Department of Law (not Allied Healthcare, which shares its No UGC rule)."""
    name = str((department or {}).get("dept_name") or "")
    return bool(re.search(r"\blaw\b", name, re.I)) and not re.search(r"allied\s+health", name, re.I)


def is_flow(department) -> bool:
    """One flow, no UGC Table 2: the Office's rule — and always the Department of
    Law, whose LL.B.s follow their Course Matrix (app/law.py)."""
    return credit_mode(department) == "flow" or is_law_department(department)


# a No UGC department's course categories: no Minor; Major as CC / Core,
# DSE on its own, and Multidisciplinary as GEC / OE / MDC; the rest as they are
DSE = "Discipline Specific Elective (DSE)"
# the categories the No UGC schools' course matrices use (Law, FET, Allied
# Health, Design): CC, PCC, BSC, ESC, HSMC, DSE, PEC, OE, OEC, GEC, AEC, SEC,
# VAC, Internship, Project and Dissertation; the language course as in UGC
FLOW_CATEGORIES = ["Major (Core)", "Programme Core Course (PCC)", "Basic Science Course (BSC)",
                   "Engineering Science Course (ESC)",
                   "Humanities, Social Sciences and Management Course (HSMC)", DSE,
                   "Programme Elective Course (PEC)", "Multidisciplinary", "Open Elective Course (OEC)",
                   "Generic Elective Course (GEC)", "Ability Enhancement Courses (AEC)", AEC_LANGUAGE,
                   "Skill Enhancement Courses (SEC)", "Value Added Courses (VAC)", "Summer Internship",
                   "Project (PROJ)", "Research Project / Dissertation"]
# the short name of each: the Classification of Credits column, and the
# structure's Category column in the Word file
FLOW_SHORT = {"Major (Core)": "CC", "Programme Core Course (PCC)": "PCC", "Basic Science Course (BSC)": "BSC",
              "Engineering Science Course (ESC)": "ESC",
              "Humanities, Social Sciences and Management Course (HSMC)": "HSMC", DSE: "DSE",
              "Programme Elective Course (PEC)": "PEC", "Multidisciplinary": "OE",
              "Open Elective Course (OEC)": "OEC", "Generic Elective Course (GEC)": "GEC",
              "Ability Enhancement Courses (AEC)": "AEC", AEC_LANGUAGE: "AEC",
              "Skill Enhancement Courses (SEC)": "SEC", "Value Added Courses (VAC)": "VAC",
              "Summer Internship": "Internship / INT", "Project (PROJ)": "Project / PROJ",
              "Research Project / Dissertation": "Dissertation / Project"}
FLOW_LABELS = {**CATEGORY_LABELS,
               "Major (Core)": "CC — Core Course",
               "Programme Core Course (PCC)": "PCC — Programme Core Course",
               "Basic Science Course (BSC)": "BSC — Basic Science Course",
               "Engineering Science Course (ESC)": "ESC — Engineering Science Course",
               "Humanities, Social Sciences and Management Course (HSMC)":
                   "HSMC — Humanities, Social Sciences and Management Course",
               DSE: "DSE — Discipline Specific Elective",
               "Programme Elective Course (PEC)": "PEC — Programme Elective Course",
               "Multidisciplinary": "OE — Open Elective",
               "Open Elective Course (OEC)": "OEC — Open Elective Course",
               "Generic Elective Course (GEC)": "GEC — Generic Elective Course",
               "Ability Enhancement Courses (AEC)": "AEC — Ability Enhancement Course",
               "Skill Enhancement Courses (SEC)": "SEC — Skill Enhancement Course",
               "Value Added Courses (VAC)": "VAC — Value Added Course",
               "Summer Internship": "Internship / INT",
               "Project (PROJ)": "Project / PROJ",
               "Research Project / Dissertation": "Dissertation / Project"}


# The DSE basket (AICTE programmes, B.Tech …): a programme's electives (DSE /
# PEC) sit under three Tracks — Professional, Entrepreneurship and Research —
# each with Sub-tracks (Full-Stack Developer, Data Engineering …), and each
# sub-track with its track core and track elective courses, as the B.Tech
# CSE Course Matrix (sheet 3, Track Based Courses) lays them out.
# For now only the test department sees it, as the Office sets it up
# (Departments › Test login): "ugc_tracks" keeps the Minors and adds the
# basket; "flow" (No UGC) has the basket in place of the Minors.
# The three ways a UG curriculum is filed, chosen for each department in
# Admin › Track based rules: the slot category in the programme structure
# (Minor / DSE) becomes "Minor 1", "Track Specialisation 1" …, each slot's
# courses entered in a pop-up and listed in its annexure.
TRACK_MODE_LABELS = {"ugc": "UGC — no track", "ugc_tracks": "UGC — with track",
                     "flow_plain": "Non-UGC — no track", "flow": "Non-UGC — with track"}
TRACK_MODES_ALL = tuple(TRACK_MODE_LABELS)
TRACK_MODES = ("ugc_tracks", "flow")                   # the modes with Tracks and Sub-tracks
FLOW_MODES = ("flow_plain", "flow")                    # the modes under the No UGC rule


def mode_rule(mode) -> str:
    """The UGC / No UGC rule a mode belongs to: "flow" or "ugc"."""
    return "flow" if mode in FLOW_MODES else "ugc"
DSE_TRACKS = ["Professional", "Entrepreneurship", "Research"]
DSE_TRACKS_FIELD = {
    "name": "dse_tracks", "label": "DSE basket — Tracks and Sub-tracks", "type": "track_tree", "wide": True,
    "tracks": DSE_TRACKS, "max_items": 15,
    # renaming or removing a sub-track carries over to its courses
    "renames": {"section": "dse_basket", "field": "elective_track", "sub": "elective_subtrack"},
    "placeholder": "For example: Full-Stack Developer",
    "help": "Switch on each track the programme offers from Semester 5, then name its sub-tracks — "
            "Full-Stack Developer, Data Engineering … under Professional; the research or venture areas "
            "under the others. Each sub-track gets its own list of courses in the DSE basket below.",
}
DSE_BASKET = {
    "key": "dse_basket",
    "title": "DSE Basket — Tracks and Sub-tracks · Annexure I",
    "help": "Under each track, each sub-track's courses, semester by semester. Choose the semester and its "
            "credits come from that semester's Track course in the programme structure (the first "
            "course of a sub-track in a semester takes the first Track course, the second the next).",
    "buckets_from": "details.dse_tracks", "bucket_field": "elective_track", "bucket_sub": "elective_subtrack",
    "bucket_label": "Track", "buckets_in_flow": True,
    "type": "table",
    "min_rows": 0,
    "rules": ["dse_basket_matches_structure"],
    "columns": [
        {"name": "elective_track", "label": "Track", "type": "select", "required": True, "options": DSE_TRACKS},
        {"name": "elective_subtrack", "label": "Sub-track", "type": "text", "required": True, "width": "170px"},
        {"name": "semester", "label": "Semester", "type": "integer", "required": True,
         "min": 1, "max": 8, "choices": SEMESTERS, "width": "90px"},
        {"name": "course_code", "label": "Course code", "type": "text", "width": "120px"},
        {"name": "course_title", "label": "Course title", "type": "text", "required": True},
        {"name": "credits", "label": "Credits", "type": "integer", "required": True,
         "min": 0, "max": 20, "width": "90px"},
    ],
}


STUDENT_TOTALS = {"students_first_year": ("ug_first_semester", "pg_first_semester"),
                  "students_final_semester": ("ug_higher_semesters", "pg_higher_semesters")}


def add_students(data, fill=False):
    """Department Information's student totals, UG + PG. A total saved before
    UG and PG were asked apart stays until they are filled. fill (checking and
    submitting): a level with no programme offered counts as 0."""
    st = data.get("strength") if isinstance(data, dict) else None
    if not isinstance(st, dict):
        return data
    st = dict(st)
    rows = data.get("programmes_offered")
    if fill and isinstance(rows, list):
        runs = {"ug" if r.get("degree") == "UG" else "pg" for r in rows
                if isinstance(r, dict) and r.get("decision") != "remove"}
        for lv in {"ug", "pg"} - runs if runs else ():
            for when in ("first_semester", "higher_semesters"):
                if str(st.get(f"{lv}_{when}") if st.get(f"{lv}_{when}") is not None else "").strip() == "":
                    st[f"{lv}_{when}"] = 0
    for total, parts in STUDENT_TOTALS.items():
        nums = [str(st.get(p) if st.get(p) is not None else "").strip() for p in parts]
        if any(nums) and all(n.isdigit() or not n for n in nums):
            st[total] = sum(int(n or 0) for n in nums)
    return {**data, "strength": st}


def has_skill_mapping(stage_key) -> bool:
    """The skill mapping (Employability, Entrepreneurship, Skill Development)
    belongs to every Syllabus: the current batch's and each earlier batch's,
    in every department and programme."""
    return stage_key == "prog_syllabus" or bool((STAGE_BY_KEY.get(stage_key) or {}).get("existing_batch"))


def basket_title(department, programme=None) -> str:
    """The track annexure's name in the department's mode."""
    return ("Minor Tracks" if track_mode(department, programme) == "ugc_tracks" else "DSE Tracks") \
        + " — Tracks and Sub-tracks"


def is_bca(programme) -> bool:
    """A BCA programme (Bachelor of Computer Applications): the only kind
    that has Tracks and Sub-tracks. `programme` is the programme record, or
    a Curriculum's details (its programme_name)."""
    p = programme if isinstance(programme, dict) else {}
    code = str(p.get("programme_code") or "").strip().upper()
    names = " ".join(str(p.get(k) or "") for k in ("programme_name", "display_name", "name"))
    return code.startswith("BCA") or bool(re.search(r"\bbachelor\s+of\s+computer\s+applications?\b", names, re.I)) \
        or bool(re.match(r"\s*BCA\b", names))


# a mode with Tracks and Sub-tracks, as a programme that has none files it: UGC with
# track is for BCA programmes only; No UGC with track ("flow") is for every programme
NO_TRACK_MODE = {"ugc_tracks": "ugc"}


def track_mode(department, programme=None) -> str:
    """"ugc", "ugc_tracks" or "flow": the Office's choice for the department
    (Track based rules; the test login's Mode), kept in step with its UGC /
    No UGC rule — or else that rule's own mode. Given a programme: under UGC
    with track, Tracks and Sub-tracks are for BCA programmes only (any other
    programme files as UGC); No UGC with track gives every programme them."""
    mode = _department_track_mode(department)
    if programme is not None and is_law_department(department):
        return "flow_plain"            # Law's form, whatever the Office's rule (is_flow)
    if programme is not None and mode in NO_TRACK_MODE and not is_bca(programme):
        return NO_TRACK_MODE[mode]
    return mode


def no_top_dse(department) -> bool:
    """Law and Allied Healthcare: No UGC with no Tracks and Sub-tracks, and no
    DSE box under Programme details (each DSE course is typed in its DSE
    row's pop-up)."""
    d = department or {}
    return bool(re.search(r"\blaw\b|allied\s+health", str(d.get("dept_name") or ""), re.I))


def without_top_dse(stage: dict) -> dict:
    """Law and Allied Healthcare: Programme details without the DSE streams
    box (kept, hidden), and no DSE stream for a DSE row's courses — each is
    just its course code and title."""
    import copy
    if not stage:
        return stage
    s = copy.deepcopy(stage)
    for sec in s.get("sections", []):
        if sec.get("key") == "details":
            for f in sec.get("fields") or []:
                if f.get("name") == "minor_streams":
                    f["hidden"] = True
        if sec.get("key") == "minors" and s.get("slots", {}).get("section") == "minors":
            sec["columns"] = [c for c in sec.get("columns", []) if c.get("name") != "minor_title"]
            sec.pop("buckets_from", None)
            sec.pop("bucket_field", None)
    if isinstance(s.get("slots"), dict):
        s["slots"] = {**s["slots"], "no_stream": True}
    return s


def _department_track_mode(department) -> str:
    d = department or {}
    rule = credit_mode(d)
    if rule == "flow" and no_top_dse(d):
        return "flow_plain"            # Law and Allied Healthcare: no Tracks and Sub-tracks
    v = d.get("track_mode") or d.get("test_mode")
    if v in TRACK_MODES_ALL and mode_rule(v) == ("flow" if rule == "flow" else "ugc"):
        return v
    if rule == "flow":
        # Design: Non-UGC with no tracks, unless the Office chooses otherwise
        where = " ".join(str(d.get(k) or "") for k in ("school", "faculty"))
        return "flow_plain" if re.search(r"design", where, re.I) else "flow"
    return "ugc"


def honours_on(department) -> bool:
    """Admin › Rules & UGC: does the department's UG offer Honours (semesters
    7–8, Honours and Honours with Research)? Yes unless the Office says No.
    A B.Tech is always 4 years: No Honours never cuts an FET department to 6 semesters."""
    return is_fet(department) or (department or {}).get("honours") != "no"


def semester_limit(department, degree_level):
    """The semesters a UG Curriculum offers when not 8: 10 for Law and for
    Engineering (FET). None: as the form has it."""
    if is_pg(degree_level):
        return None
    return 10 if degree_level == LAW_UG or is_fet(department) else None


def without_honours(stage: dict) -> dict:
    """A UG Curriculum with no Honours: the 3-year degree only, semesters 1 to 6."""
    import copy
    if not stage or stage.get("key") != "prog_curriculum" or stage.get("level") == "PG":
        return stage
    s = copy.deepcopy(stage)
    s["no_honours"] = True
    for sec in s["sections"]:
        for c in sec.get("columns") or []:
            if c.get("name") == "semester":
                c["max"], c["choices"] = 6, [n for n in (c.get("choices") or SEMESTERS) if int(n) <= 6]
        for f in sec.get("fields") or []:
            if f.get("name") == "degree_level" and isinstance(f.get("options"), list):
                f["options"] = [o for o in f["options"] if o == "UG - 3 Year" or not str(o).startswith("UG")]
        if sec["key"] == "semester_structure":
            sec["help"] = ("Enter one course per row. Semesters 1 – 6 make the 3-year degree "
                           "(this department offers no Honours).")
            if "no_honours_semesters" not in sec.get("rules", []):
                sec["rules"] = list(sec.get("rules", [])) + ["no_honours_semesters"]
    return s


def has_tracks(department, programme=None) -> bool:
    """Tracks and Sub-tracks: Non-UGC with track (every programme), or UGC
    with track (given a programme, only a BCA programme)."""
    return track_mode(department, programme) in TRACK_MODES


def slot_kind(mode) -> dict:
    """The programme structure's slot rows in a mode: the category that makes
    one, its label ("Minor 1"), the annexure its courses go to, and whether
    they sit under Tracks and Sub-tracks. "pg" is a PG programme's: its
    Specialisation Elective rows are buckets, as DSE rows are."""
    if mode == "pg":
        return {"category": PG_ELECTIVE, "label": "Specialisation Elective", "section": "minors", "tracks": False,
                "word": "Stream"}
    if mode == "law_pg":               # Law's LL.M.: the sheet's DSE 1, 2 … (app/law.py)
        return {"category": PG_ELECTIVE, "label": "DSE", "section": "minors", "tracks": False, "word": "Specialisation"}
    if mode == "flow":
        return {"category": DSE, "label": "Track Specialisation", "section": "dse_basket", "tracks": True,
                "word": "Track"}
    if mode == "flow_plain":
        return {"category": DSE, "label": "DSE", "section": "minors", "tracks": False, "word": "DSE stream"}
    return {"category": "Minor Stream", "label": "Minor", "tracks": mode == "ugc_tracks",
            "section": "dse_basket" if mode == "ugc_tracks" else "minors", "word": "Minor"}


def slot_rows(structure, mode):
    """[(slot_id, "Minor 1", row)] — the structure's (or an earlier batch's
    course list's) slot rows, numbered in order."""
    kind = slot_kind(mode)
    out = []
    for r in structure or []:
        if isinstance(r, dict) and r.get("nep_category") == kind["category"] and r.get("slot_id"):
            out.append((str(r["slot_id"]), f"{kind['label']} {len(out) + 1}", r))
    return out


def track_tree(value) -> dict:
    """details.dse_tracks as {track: [sub-tracks]}: the three tracks, each
    with its named sub-tracks (a track with none is not offered)."""
    v = value if isinstance(value, dict) else {}
    out = {}
    for t in DSE_TRACKS:
        subs = v.get(t) if isinstance(v.get(t), list) else []
        out[t] = [str(x).strip() for x in subs if str(x or "").strip()]
    return out


def with_dse_basket(stage: dict, mode: str = "flow") -> dict:
    """A UG Curriculum with Tracks and Sub-tracks: the tracks in Programme
    details, and their courses as an annexure in place of the Minors —
    "Minor Tracks" (UGC with track) or "DSE Tracks" (Non-UGC, where no
    wording speaks of a Minor)."""
    import copy
    if not stage or stage.get("key") != "prog_curriculum" or stage.get("level") == "PG":
        return stage
    keep_minors = mode == "ugc_tracks"          # the Minor wording stays; their annexure is the tracks
    s = copy.deepcopy(stage)
    s["tracks"] = True
    s["sections"] = [sec for sec in s["sections"] if sec["key"] != "minors"]
    for sec in s["sections"]:
        if sec["key"] == "details":
            fs = sec["fields"]
            at = next((i for i, f in enumerate(fs) if f["name"] == "minor_streams"), None)
            if at is None:
                fs.insert(next((i for i, f in enumerate(fs) if f["name"] == "batch"), len(fs)),
                          copy.deepcopy(DSE_TRACKS_FIELD))
            else:
                fs[at:at + 1] = [copy.deepcopy(DSE_TRACKS_FIELD)]
            if keep_minors:
                tf = next(f for f in fs if f["name"] == "dse_tracks")
                tf["label"] = "Minor tracks — Tracks and Sub-tracks"
                tf["help"] = tf["help"].replace("from Semester 5", "for its Minors") \
                                       .replace("DSE basket", "Minor Tracks annexure")
            if sec.get("help") and not keep_minors:
                sec["help"] = sec["help"].replace("the minors on offer", "the DSE tracks on offer") \
                                         .replace("minors", "DSE tracks")
        if keep_minors:
            continue
        for f in sec.get("fields") or []:    # the wording: no Minor either
            for k in ("prefill_text", "placeholder", "help"):
                if isinstance(f.get(k), str):
                    f[k] = f[k].replace(", with the applicable Minor,", "") \
                               .replace(" — minors as per Annexure I", " — DSE tracks as per Annexure I")
            if f.get("name") == "course_specialisation":
                f["derive_from"] = ["details.programme_name", "details.specialisation"]
    keys = [sec["key"] for sec in s["sections"]]
    at = keys.index("minors") + 1 if "minors" in keys else \
        (keys.index("curriculum_file") if "curriculum_file" in keys else len(keys))
    basket = copy.deepcopy(DSE_BASKET)
    basket["title"] = ("Minor Tracks" if keep_minors else "DSE Tracks") + " — Tracks and Sub-tracks · Annexure I"
    s["sections"].insert(at, basket)
    return s


def with_batch_tracks(stage: dict, mode: str = "flow") -> dict:
    """An earlier batch of a programme with Tracks and Sub-tracks (BCA): as
    its current batch, the tracks it was offered (its sub-tracks named under
    each) and their courses as Annexure I — for the batch's own courses."""
    import copy
    if not stage or not stage.get("existing_batch") or stage.get("level") == "PG":
        return stage
    keep_minors = mode == "ugc_tracks"
    label = stage.get("batch") or ""
    s = copy.deepcopy(stage)
    s["tracks"] = True
    s["sections"] = [sec for sec in s["sections"] if sec["key"] not in ("minors", "details")]
    tf = copy.deepcopy(DSE_TRACKS_FIELD)
    if keep_minors:
        tf["label"] = "Minor tracks — Tracks and Sub-tracks"
    tf["help"] = (f"Under each track the Batch of {label} was offered, name its sub-tracks. "
                  "Each sub-track gets its own list of courses in the annexure below.")
    keys = [sec["key"] for sec in s["sections"]]
    at = keys.index("batch_courses") + 1 if "batch_courses" in keys else 0
    s["sections"].insert(at, {
        "key": "details",                      # kept as details.dse_tracks, as the current batch keeps it
        "title": f"Tracks and Sub-tracks — Batch of {label}",
        "help": "The tracks this batch was offered, and the sub-tracks under each.",
        "type": "fields",
        "fields": [tf],
    })
    keys = [sec["key"] for sec in s["sections"]]
    basket = copy.deepcopy(DSE_BASKET)
    basket["title"] = (("Minor Tracks" if keep_minors else "DSE Tracks")
                       + f" — Tracks and Sub-tracks · Annexure I · Batch of {label}")
    basket["help"] = ("Under each track, each sub-track's courses this batch was offered, semester by "
                      "semester, with their credits.")
    basket["rules"] = []                       # no programme structure to match: the batch's own list
    s["sections"].insert(keys.index("details") + 1 if "details" in keys else 1, basket)
    return s


def with_slots(stage: dict, mode: str) -> dict:
    """A Curriculum's slot rows (Minor 1, Track Specialisation 1, DSE 1 …, and
    a PG programme's Specialisation Elective 1 … with mode "pg"): the page is
    told which category makes one and where its courses go, and the annexure
    shows each course's slot."""
    import copy
    if not stage or stage.get("key") != "prog_curriculum" or (stage.get("level") == "PG") != (mode == "pg"):
        return stage
    kind = slot_kind(mode)
    s = copy.deepcopy(stage)
    if mode == "flow_plain":
        _dse_list(s)
    elif mode == "pg":
        _pg_elective_list(s)
    if kind["section"] not in [sec["key"] for sec in s["sections"]]:
        return s
    s["slots"] = {**kind, "mode": mode}
    for sec in s["sections"]:
        if sec["key"] == kind["section"]:
            # filled from the structure's pop-ups; nothing is typed in the annexure itself
            sec["help"] = (f"Filled automatically from the programme structure: choose “{kind['category']}” as a "
                           f"row's course category, and that row becomes {kind['label']} 1, {kind['label']} 2 …; "
                           "enter its courses in the pop-up (→ Courses). Semester, L-T-P-E and credits are the row's.")
        if sec["key"] == kind["section"] and "slot_courses" not in sec.get("rules", []):
            sec["rules"] = list(sec.get("rules", [])) + ["slot_courses"]
        if sec["key"] == kind["section"] and not any(c["name"] == "slot" for c in sec["columns"]):
            at = next((i for i, c in enumerate(sec["columns"]) if c["name"] == "semester"), 0)
            sec["columns"].insert(at, {"name": "slot", "label": "Slot", "type": "readonly", "width": "150px",
                                       "help": "The programme structure's row these courses are offered in."})
    return s


def _dse_list(s: dict) -> None:
    """Non-UGC — no track: the Minors annexure comes back as the DSE list —
    its streams under Programme details, a column each in "DSE — Annexure I"."""
    import copy
    base = STAGE_BY_KEY["prog_curriculum"]
    keys = [sec["key"] for sec in s["sections"]]
    if "minors" not in keys:
        sec = copy.deepcopy(next(x for x in base["sections"] if x["key"] == "minors"))
        at = keys.index("curriculum_file") if "curriculum_file" in keys else len(keys)
        s["sections"].insert(at, sec)
    for sec in s["sections"]:
        if sec["key"] == "minors":
            sec["title"] = "DSE — Annexure I"
            for c in sec["columns"]:
                if c["name"] == "minor_title":
                    c["label"], c["help"] = "DSE stream", "One of the DSE streams under Programme details."
        elif sec["key"] == "details":
            fs = sec["fields"]
            f = next((x for x in fs if x["name"] == "minor_streams"), None)
            if f is None:
                f = copy.deepcopy(next(x for x in next(y for y in base["sections"] if y["key"] == "details")["fields"]
                                       if x["name"] == "minor_streams"))
                fs.insert(next((i for i, x in enumerate(fs) if x["name"] == "batch"), len(fs)), f)
            f.update({"label": "DSE streams", "item": "DSE stream", "placeholder": "For example: Data Science",
                      "help": "Each DSE stream the programme offers. Each DSE row in the programme structure "
                              "(DSE 1, DSE 2 …) lists a course for each stream in DSE — Annexure I."})


def batch_has_slots(semesters) -> bool:
    """An earlier batch with the bucket rows: one asked for semesters up to
    the 4th (Sem 3–4), or for its whole syllabus — not one of Sem 5–6 only."""
    sems = [int(n) for n in semesters or []]
    return not sems or min(sems) <= 4


def with_batch_slots(stage: dict, mode: str) -> dict:
    """An earlier batch's course list with the bucket rows of the current
    batch: a Minor Stream row (mode "ugc"; a PG programme's Specialisation
    Elective, mode "pg"; an FET programme's DSE, mode "flow_plain") becomes
    Minor 1, 2 … with its courses in a pop-up, listed in the batch's own
    Annexure I."""
    import copy
    if not stage or not stage.get("existing_batch") or stage.get("slots"):
        return stage
    kind = slot_kind(mode)
    label = stage.get("batch") or ""
    s = copy.deepcopy(stage)
    s["slots"] = {**kind, "mode": mode, "from": "batch_courses"}
    annex = copy.deepcopy(next(x for x in PROGRAMME_CURRICULUM["sections"] if x["key"] == "minors"))
    word = {"pg": "Specialisation Electives", "flow_plain": "DSE"}.get(mode, "Minor / Honours")
    annex.update({
        "title": f"{word} — Annexure I · Batch of {label}",
        "help": (f"Filled from the course list above: choose “{kind['category']}” as a row's course category, "
                 f"and that row becomes {kind['label']} 1, {kind['label']} 2 …; enter its courses in the pop-up "
                 "(→ Courses). Semester, L-T-P-E and credits are the row's."),
        "rules": ["slot_courses"]})
    annex.pop("buckets_from", None)
    for c in annex["columns"]:
        if c["name"] == "minor_title" and mode == "pg":
            c["label"], c["help"] = "Stream", "The stream this course is offered in, typed in its pop-up."
        if c["name"] == "minor_title" and mode == "flow_plain":
            c["label"], c["help"] = "DSE stream", "The DSE stream this course is offered in, typed in its pop-up."
        if c["name"] == "semester" and mode == "pg":
            c["max"], c["choices"] = 4, [1, 2, 3, 4]
    at = next((i for i, c in enumerate(annex["columns"]) if c["name"] == "semester"), 0)
    annex["columns"].insert(at, {"name": "slot", "label": "Slot", "type": "readonly", "width": "150px",
                                 "help": "The course list's row these courses are offered in."})
    keys = [x["key"] for x in s["sections"]]
    s["sections"].insert(keys.index("batch_courses") + 1 if "batch_courses" in keys else 0, annex)
    return s


def _pg_elective_list(s: dict) -> None:
    """A PG programme's Specialisation Electives, as the DSE list: their
    streams under Programme details, a column each in "Specialisation
    Electives — Annexure I", semesters 1 to 4."""
    import copy
    base = STAGE_BY_KEY["prog_curriculum"]
    keys = [sec["key"] for sec in s["sections"]]
    if "minors" not in keys:
        sec = copy.deepcopy(next(x for x in base["sections"] if x["key"] == "minors"))
        at = keys.index("curriculum_file") if "curriculum_file" in keys else len(keys)
        s["sections"].insert(at, sec)
    for sec in s["sections"]:
        if sec["key"] == "minors":
            sec["title"] = "Specialisation Electives — Annexure I"
            for c in sec["columns"]:
                if c["name"] == "minor_title":
                    c["label"], c["help"] = "Stream", "The stream this course is offered in, typed in its Specialisation Elective's pop-up."
                elif c["name"] == "semester":
                    c["max"], c["choices"] = 4, [1, 2, 3, 4]
        elif sec["key"] == "details":
            fs = sec["fields"]
            f = next((x for x in fs if x["name"] == "minor_streams"), None)
            if f is None:
                f = copy.deepcopy(next(x for x in next(y for y in base["sections"] if y["key"] == "details")["fields"]
                                       if x["name"] == "minor_streams"))
                fs.insert(next((i for i, x in enumerate(fs) if x["name"] == "batch"), len(fs)), f)
            # not asked under Programme details: each course's stream is typed in its
            # Specialisation Elective's pop-up, and kept here (hidden) from there
            f.update({"label": "Specialisation Elective streams", "item": "stream", "placeholder": "For example: Finance",
                      "hidden": True,
                      "help": "Each stream the programme's Specialisation Electives are offered in. Each "
                              "Specialisation Elective row in the programme structure (Specialisation Elective 1, "
                              "2 …) lists a course for each stream in Specialisation Electives — Annexure I."})


def _num_or_none(v):
    try:
        f = float(v)
        return int(f) if f == int(f) else f
    except (TypeError, ValueError):
        return None


def track_slots(structure, semester):
    """The Track courses of the programme structure in a semester — a DSE /
    PEC / elective row, or one titled "Track …" — in the structure's order.
    A sub-track's first basket course in that semester stands for the first
    of them, its second for the next."""
    sem = _num_or_none(semester)

    def is_track(r):
        t = str(r.get("course_title") or "").lower()
        cat = str(r.get("nep_category") or "")
        return "track" in t or "elective" in cat.lower() or "(DSE)" in cat or "(PEC)" in cat

    return [r for r in (structure or []) if isinstance(r, dict)
            and _num_or_none(r.get("semester")) == sem and is_track(r)]


def flow_stage(stage: dict) -> dict:
    """A UG programme's Curriculum for a "No UGC" department: one flow,
    semesters 1 to 8, its own categories, no credit rule and no Minors."""
    import copy
    if not stage or stage.get("key") != "prog_curriculum" or stage.get("level") == "PG":
        return stage
    s = copy.deepcopy(stage)
    s["flow"] = True
    # no Minor: its annexure goes too
    s["sections"] = [sec for sec in s["sections"] if sec["key"] != "minors"]
    for sec in s["sections"]:
        if sec["key"] == "semester_structure":
            for c in sec["columns"]:
                if c["name"] == "semester":
                    c["max"], c["choices"] = 8, list(SEMESTERS)
                elif c["name"] == "nep_category":
                    c["options"], c["option_labels"] = list(FLOW_CATEGORIES), dict(FLOW_LABELS)
            sec["help"] = ("Enter one course per row, semesters 1 to 8 in one list — "
                           "only the semesters the programme has. No credit rule applies: "
                           "the tables add up what is entered.")
            # no credit rule: L-T-P-E suggests the credits, nothing checks them
            sec["rules"] = [r for r in sec.get("rules", []) if r != "ltpe_credit_arithmetic"]
        elif sec["key"] == "credit_distribution":
            sec["help"] = "Worked out from the programme structure."
            sec["rules"] = [r for r in sec.get("rules", []) if not r.startswith("ugc_")]
    return s


def batch_flow(department, degree_level) -> bool:
    """Do a programme's earlier batches take the No UGC categories (CC, PCC,
    BSC, ESC, DSE …), as its current batch does? An Engineering (FET)
    department's UG programmes, while the department is No UGC. The Office
    chose FET only: Law, Allied Healthcare and Design keep the UGC list."""
    return is_fet(department) and is_flow(department) and not is_pg(degree_level)


def batch_flow_stage(stage: dict) -> dict:
    """An earlier batch with its current batch's course categories: taken from
    flow_stage itself, so the two lists can never differ."""
    import copy
    if not stage or not stage.get("existing_batch"):
        return stage
    now_ = next(sec for sec in flow_stage(STAGE_BY_KEY["prog_curriculum"])["sections"]
                if sec["key"] == "semester_structure")
    cat = next(c for c in now_["columns"] if c["name"] == "nep_category")
    s = copy.deepcopy(stage)
    s["flow"] = True
    for sec in s["sections"]:
        if sec["key"] == "batch_courses":
            for c in sec["columns"]:
                if c["name"] == "nep_category":
                    c["options"], c["option_labels"] = list(cat["options"]), dict(cat["option_labels"])
            # no credit rule, as on the current batch
            sec["rules"] = [r for r in sec.get("rules", []) if r != "ltpe_credit_arithmetic"]
    return s


def flow_rows(data: dict, key="semester_structure") -> dict:
    """One flow: no row is kept for Honours or Honours with Research only.
    A course listed under both (as the split form shows semesters 7-8) is
    kept once."""
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        return data
    out, seen = [], set()
    for r in data[key]:
        if isinstance(r, dict) and r.get("track") in ("Honours", "Honours with Research"):
            sig = (str(r.get("semester")), str(r.get("course_code") or "").strip().upper(),
                   str(r.get("course_title") or "").strip().lower())
            if sig in seen:
                continue
            seen.add(sig)
            r = {k: v for k, v in r.items() if k != "track"}
        elif isinstance(r, dict):
            r = {k: v for k, v in r.items() if k != "track"}
        out.append(r)
    return {**data, key: out}


def btl(value) -> str:
    """A module's Bloom's Taxonomy Level as it is printed: BTL 3 (Applying).
    A syllabus saved before the rename says BTA 3; it reads as BTL 3."""
    v = str(value or "").strip()
    return "BTL " + v[4:] if v.startswith("BTA ") else v
