"""One made-up department the Office can sign in as and look at from the
admin side: "Department of Demonstration Studies" (code DEMO).

Every stage and every programme part is filled in and saved, with small
PDFs and photos that carry real words — so signing in as it, you only
review and submit, stage by stage, and watch the Office's side react: the
updates feed, the keyword check, the review with its timings. Making it again wipes the old one
first. It is marked `demo: True` everywhere and named so nobody mistakes it.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from .db import get_db, issue_department_login, now
from .schema import STAGE_BY_KEY

CODE = "DEMO"
NAME = "Department of Demonstration Studies"

DEPT = {
    "dept_code": CODE, "dept_name": NAME,
    "faculty": "Faculty of Demonstration", "school": "School of Demonstration",
    "campus": "Jain Global Campus", "place": "Bangalore",
    "hod_name": "Dr. Demo Head", "hod_email": "demo.head@example.edu",
    "hod_phone": "9000000000", "hod_designation": "Head of the Department",
    "active": True, "demo": True,
}

# the programmes on the Office's list for the demo department (its own list,
# as Departments › Edit keeps it): two it runs, and one it does not this year
PROGRAMMES = [
    {"programme_code": "DEMOBBA", "programme_name": "BBA in Demonstration Management",
     "degree": "UG", "source": "catalogue", "decision": "keep"},
    {"programme_code": "DEMOBCOM", "programme_name": "B.Com in Demonstration Accounting",
     "degree": "UG", "source": "catalogue", "decision": "keep"},
]
PROGRAMMES.append(
    {"programme_code": "DEMOBCA",
     "programme_name": "Bachelor of Computer Applications (Honours / Honours with Research) with "
                       "specialisation in Artificial Intelligence and Machine Learning",
     "degree": "UG", "source": "catalogue", "decision": "keep"})
NOT_RUN = {"programme_code": "DEMOMBA", "programme_name": "MBA in Demonstration Strategy",
           "degree": "PG", "source": "catalogue", "decision": "remove"}
MASTER = [{k: p.get(k, "") for k in ("programme_code", "programme_name", "degree")}
          | {"year_introduced": "2024", "category": "", "minors": ""} for p in PROGRAMMES + [NOT_RUN]]

# file name → (stage, field, lines of text inside it); every one the right
# document for its box, so the keyword check passes throughout
DOCS = {
    "vision_mission.pdf": ("bos_documents", "vision_mission", [
        "Department Vision, Mission and Programme Overview",
        "Vision: to be a centre of excellence in management education.",
        "Mission: to develop ethical, skilled and socially responsible professionals.",
        "Programme overview: BBA and B.Com, three years, NEP 2020.",
        "Programme Educational Objectives (PEO) and Programme Specific Outcomes (PSO) attached."]),
    "minutes.pdf": ("bos_documents", "minutes", [
        "Minutes of the Board of Studies Meeting",
        "Department of Demonstration Studies, held on 12 March 2027 at 10:00 am",
        "Members present: Dr. Demo Head, Chairperson; Prof. Leela Iyer, External Member",
        "Agenda item 1: curriculum for the BBA in Demonstration Management",
        "Resolved that the BBA curriculum for 2027-28 be approved.",
        "Approved two new electives in the B.Com programme."]),
    "external_profile.pdf": ("bos_documents", "external_profiles", [
        "Profile: Prof. Leela Iyer", "Designation: Professor of Management, Demo University",
        "Qualification: Ph.D in Management", "Experience: 22 years of teaching and research",
        "Publications: 40 papers in refereed journals"]),
    "attendance.pdf": ("bos_documents", "attendance", [
        "Attendance Sheet — Board of Studies Meeting, 12 March 2027",
        "Sl. No   Name   Designation   Signature",
        "1  Dr. Demo Head  Chairperson  (signed)", "2  Prof. Leela Iyer  External Member  (signed)",
        "Members present: 6"]),
    "feedback.pdf": ("bos_documents", "feedback_curriculum", [
        "Stakeholder Feedback for Curriculum Design and Development",
        "Survey of students, alumni, employers and faculty — 212 responses",
        "Rating scale 1 to 5; average rating 4.2",
        "Feedback: more case studies and analytics in the curriculum."]),
}
# the optional ones too: a demo shows every box with a document in it
DOCS["pre_bos_minutes.pdf"] = ("pre_bos", "pre_bos_minutes", [
    "Minutes of the Pre-BoS Meeting — Department of Demonstration Studies",
    "Date: 2 March 2027. Agenda: the DIAC and DPAC recommendations on the curriculum.",
    "Members present: Dr. Demo Head, Prof. Leela Iyer, Ms. Asha Rao (Industry).",
    "Resolved and approved: the DIAC and DPAC recommendations go to the Board of Studies."])
DOCS["feedback_new_programme.pdf"] = ("bos_documents", "feedback_new_programme", [
    "Stakeholder Feedback for the New Programme",
    "Survey of employers and alumni on the proposed BBA (Business Analytics)",
    "86 responses; 91% in favour of the new programme."])
DOCS["curriculum_matrix.pdf"] = ("prog_curriculum", "document", [
    "Curriculum Matrix — Department of Demonstration Studies",
    "Semester-wise course matrix with L-T-P-E, credits and marks.",
    "Semester 1 — Course code 27BBA1C01, Course title: Principles of Management, Credits 4."])
DOCS["syllabus.pdf"] = ("prog_syllabus", "document", [
    "Syllabus — Department of Demonstration Studies",
    "Course-wise syllabus of the curriculum: outcomes, modules, activities and books.",
    "Semester 1 — Course code 27BBA1C01, Course title: Principles of Management, Credits 4."])
PHOTOS = ["meeting_photo_1.jpg", "meeting_photo_2.jpg"]

# who sits on the demo's DIAC and PAC — made up, one per category
PEOPLE = {
    "Dean of Faculty / Director of School": ("Dr. Meera Kulkarni", "Dean, Faculty of Demonstration"),
    "Head of Department": ("Dr. Demo Head", "Professor and Head"),
    "Area Chair / Area Head": ("Dr. Arun Nair", "Area Chair, Finance"),
    "Program Head / Program Co-Ordinator": ("Prof. Leela Iyer", "Programme Head, BBA"),
    "Faculty Placement Coordinators": ("Ms. Divya Rao", "Placement Coordinator"),
    "Industry Experts": ("Ms. Asha Rao", "Director, Demo Industries Ltd"),
    "Industry Expert": ("Ms. Asha Rao", "Director, Demo Industries Ltd"),
    "Alumni": ("Mr. Vikram Das", "Analyst, Demo Bank (BBA 2019)"),
    "Senior Non-Teaching Staff": ("Mr. Ravi Kumar", "Academic Administrator"),
    "Representative of the Office of Academics": ("Dr. Sunita Menon", "Deputy Director, OOA"),
    "Current Student": ("Ms. Priya Menon", "BBA, Semester 5"),
    "Professor": ("Prof. Karthik Bhat", "Professor"),
    "Associate Professor": ("Dr. Neha Shetty", "Associate Professor"),
    "Assistant Professor": ("Mr. Rahul Joshi", "Assistant Professor"),
    "Parent": ("Mr. Suresh Gowda", "Parent of a BBA student"),
    "Academic Professional": ("Prof. R. Srinivasan", "Professor (retd.), 30 years in management education"),
}

def _pdf(lines):
    """A one-page PDF with these lines in Helvetica — enough for the text
    layer to be read, with no library needed to make it."""
    def esc(s):
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    y, ops = 780, ["BT", "/F1 11 Tf"]
    for i, line in enumerate(lines):
        size = 14 if i == 0 else 11
        ops.append(f"/F1 {size} Tf 1 0 0 1 60 {y} Tm ({esc(line)}) Tj")
        y -= 24 if i == 0 else 18
    ops.append("ET")
    stream = "\n".join(ops).encode("latin-1", "replace")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n").encode()
    return bytes(out)


def remove(db=None):
    db = get_db() if db is None else db
    user = db.users.find_one({"dept_code": CODE, "role": "department"})
    for col in ("submissions", "files", "notifications"):
        db[col].delete_many({"dept_code": CODE})
    db.users.delete_many({"dept_code": CODE, "role": "department"})
    db.departments.delete_many({"dept_code": CODE})
    return user


def _photo(path, n):
    """A small picture standing in for a geotagged meeting photo."""
    try:
        from PIL import Image, ImageDraw
        img = Image.new("RGB", (640, 420), (14, 61, 124) if n == 1 else (31, 107, 68))
        d = ImageDraw.Draw(img)
        d.rectangle([20, 20, 620, 400], outline=(242, 169, 0), width=6)
        d.text((40, 40), f"BoS meeting photo {n}", fill=(255, 255, 255))
        d.text((40, 70), "Department of Demonstration Studies · 12 Mar 2027", fill=(255, 255, 255))
        d.text((40, 360), "12.9716 N, 77.5946 E", fill=(255, 255, 255))
        img.save(path, "JPEG", quality=80)
    except Exception:              # no imaging library: a 1×1 picture will do
        path.write_bytes(bytes.fromhex(
            "ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f141d1a1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101011100ffc4001f0000010501010101010100000000000000000102030405060708090a0bffc400b5100002010303020403050504040000017d01020300041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738393a434445464748494a535455565758595a636465666768696a737475767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9faffda0008010100003f00fbd3ffd9"))


# ---------------------------------------------------------------------------
# a full, valid record for every stage — what the demo login opens to
# ---------------------------------------------------------------------------

# a three-year UG programme that meets UGC Table 2: (group, credits, L, E, how many)
_PLAN = [
    ("Major (Core)", 4, 4, 0, 17),
    ("Minor Stream", 4, 4, 0, 6),
    ("Multidisciplinary", 3, 3, 0, 3),
    ("Ability Enhancement Courses (AEC)", 2, 2, 0, 4),
    ("Skill Enhancement Courses (SEC)", 3, 3, 0, 3),
    ("Value Added Courses (VAC)", 2, 2, 0, 4),
    ("Summer Internship", 2, 0, 6, 1),   # 3 experiential hours a credit
]
_TOPICS = {
    "Major (Core)": ["Principles of Management", "Financial Accounting", "Business Economics",
                     "Organisational Behaviour", "Marketing Management", "Cost Accounting",
                     "Human Resource Management", "Business Statistics", "Corporate Finance",
                     "Business Law", "Operations Management", "Management Accounting",
                     "Business Research Methods", "Strategic Management", "International Business",
                     "Entrepreneurship", "Business Analytics"],
    "Minor Stream": ["Digital Marketing", "Consumer Behaviour", "Retail Management",
                     "Services Marketing", "Brand Management", "Sales Management"],
    "Multidisciplinary": ["Environmental Studies", "Indian Economy", "Psychology at Work"],
    "Ability Enhancement Courses (AEC)": ["English Communication I", "English Communication II",
                                          "Business Communication", "Kannada / Hindi"],
    "Skill Enhancement Courses (SEC)": ["Spreadsheet Skills", "Data Visualisation", "Tally and GST"],
    "Value Added Courses (VAC)": ["Indian Constitution", "Yoga and Wellbeing", "Professional Ethics",
                                  "Design Thinking"],
    "Summer Internship": ["Summer Internship"],
}


# the BCA demo programme: the same plan, with computing courses
_TOPICS_BCA = {
    "Major (Core)": ["Programming in Python", "Discrete Mathematics", "Computer Organisation",
                     "Data Structures", "Database Management Systems", "Operating Systems",
                     "Object Oriented Programming", "Computer Networks", "Software Engineering",
                     "Web Technologies", "Design and Analysis of Algorithms", "Artificial Intelligence",
                     "Machine Learning", "Deep Learning", "Natural Language Processing",
                     "Computer Vision", "Capstone Project"],
    "Minor Stream": ["Introduction to Data Analytics", "Statistics for Data Science",
                     "Data Visualisation", "Predictive Analytics", "Big Data Technologies",
                     "Business Intelligence"],
    "Multidisciplinary": ["Environmental Studies", "Indian Economy", "Psychology at Work"],
    "Ability Enhancement Courses (AEC)": ["English Communication I", "English Communication II",
                                          "Technical Writing", "Kannada / Hindi"],
    "Skill Enhancement Courses (SEC)": ["Spreadsheet Skills", "Version Control and DevOps", "Cloud Basics"],
    "Value Added Courses (VAC)": ["Indian Constitution", "Yoga and Wellbeing", "Professional Ethics",
                                  "Design Thinking"],
    "Summer Internship": ["Summer Internship"],
}
BCA_PSOS = [
    "Design, build and test software for real problems using sound engineering practice.",
    "Apply machine learning methods to analyse data and build intelligent applications.",
    "Use databases, cloud services and web technologies to deliver working systems.",
    "Work in teams, communicate clearly and act ethically as a computing professional."]


def _is_bca(code):
    return str(code or "").upper().endswith("BCA")


def _courses(prefix, topics=None):
    topics = topics or _TOPICS
    rows, per_sem, n = [], {}, 0
    for group, credits, l, e, count in _PLAN:
        for i in range(count):
            n += 1
            sem = 6 if group == "Summer Internship" else (n - 1) % 6 + 1
            per_sem[sem] = per_sem.get(sem, 0) + 1
            rows.append({"semester": sem, "track": "All semesters", "nep_category": group,
                         "course_code": f"27{prefix}{sem}C{per_sem[sem]:02d}",
                         "course_title": topics[group][i % len(topics[group])],
                         "l": l, "t": 0, "p": 0, "e": e, "credits": credits,
                         "cia": 50, "ese": 50, "total_marks": 100})
    rows.sort(key=lambda r: (r["semester"], r["course_code"]))
    return rows


def _modules(title, previous=False, total=60, bca=False):
    out = []
    # five modules, their hours adding up to the course's contact hours
    total = int(total or 60)
    hours = [total // 5 + (1 if k < total % 5 else 0) for k in range(5)]
    for m, (name, hrs) in enumerate(zip(["Foundations", "Concepts and frameworks", "Tools and techniques",
                                         "Applications", "Contemporary issues"], hours), 1):
        cases = "with hands-on examples in Python" if bca else "with cases from Indian business"
        now_text = f"{name} ({hrs} Hrs) — {title}: {name.lower()}, {cases}."
        if previous:
            out.append({"previous": f"{name} ({hrs} Hrs) — {title}: {name.lower()}.",
                        "revised": now_text, "pct": 30 if m % 2 else 10, "pct_manual": True})
        else:
            # a syllabus module, as the sample lays it out: its title and hours, then its content
            out.append({"title": name, "hours": hrs, "previous": "", "pct": None,
                        "revised": f"{title}: {name.lower()}, {cases}.",
                        "cos": [f"CO{n}" for n in ((1,), (1, 2), (2,), (2, 3), (3,))[m - 1]]})
    return out


def _syllabus_row(c, batch_year, previous=False, objectives="", bca=False):
    from .schema import course_info
    from .workflow import complete_syllabus
    if bca:
        pedagogy = "Lectures, hands-on lab sessions, mini-projects and peer code reviews."
        outcomes = (f"Explain the key concepts of {c['course_title']}\n"
                    f"Apply them to computing problems\nDesign a small solution and present it")
        activities = "A mini-project built in a team, demonstrated and reviewed in class."
        books = ("Silberschatz, A. Database System Concepts (latest edition)\n"
                 "Sommerville, I. Software Engineering (latest edition)")
    else:
        pedagogy = "Lectures, case studies, group discussion and a field visit."
        outcomes = (f"Explain the key ideas of {c['course_title']}\n"
                    f"Apply them to business problems\nAnalyse a real case and present findings")
        activities = "A short project with a local business, presented in class."
        books = "Kotler, P. Principles (latest edition)\nRobbins, S. Management (latest edition)"
    return complete_syllabus({"course_code": c["course_code"], "course_title": c["course_title"],
            **course_info(c), "year_latest": batch_year,
            "pedagogy": pedagogy, "outcomes": outcomes,
            "modules": _modules(c["course_title"], previous, course_info(c).get("teaching_hours"), bca),
            "skill_activities": activities, "books": books},
            objectives)


# The Office's skill-mapped example (22BMTH6D22), word for word — the first
# course "Fill sample syllabus" gives the test login, its skills not yet mapped
# a new elective, taught in no earlier batch: "Revision: No" (nothing to revise)
EVENT_MANAGEMENT_ROW = {"semester": 6, "nep_category": "Discipline Specific Elective (DSE)",
                        "course_code": "22BMTH6D22", "course_title": "Event Management",
                        "l": 4, "t": 0, "p": 0, "e": 0, "credits": 4, "cia": 50, "ese": 50, "total_marks": 100,
                        "revision": "No"}
EVENT_MANAGEMENT = {
    "objectives": ("The objective is to provide students with a conceptual framework of Event Management, "
                   "Event Services, Conducting Event and Managing Public Relations."),
    "outcomes": [
        "Recognise the role of events for promotion of tourism, types and forms of events, need of event "
        "management and key factors for best event management.",
        "Employ knowledge about the events, conferences, conventions and exhibitions meticulously",
        "Infer the impacts of events on local and national communities",
        "Identify strategies for conducting corporate events.",
        "Employ skills to manage Registration, Seating Arrangements, Documentation, interpreting press relation, "
        "Computer Graphics, Teleconferencing, Recording, Publishing Proceedings, Interpretation and language.",
    ],
    "modules": [
        ("Introduction to Event Management",
         "Event – Meaning – Why Event Management? – Analysis of Event, Scope of Event, Decision Makers – Event "
         "Manager, Technical Staff – Establishing of Policies and Procedure – Developing Record Keeping Systems. "
         "Event Management Procedure."),
        ("Event Management Procedure",
         "Principles for Holding an Event, General Details, Permissions – Policies, Government and Local "
         "Authorities – Phonographic Performance, License, Utilities – Fire Brigade, Ambulance, Catering, "
         "Electricity, Water, Taxes Applicable."),
        ("Conduct of an Event",
         "Preparing a Planning Schedule, Organizing Tables, Assigning Responsibility, Communication and Budget of "
         "Event – Checklist, Computer Aided Event Management, Roles and Responsibilities of Event Managers for "
         "Different Events."),
        ("Public Relations",
         "Introduction to Public Relations – Concept – Nature – Importance – Limitations – Media – Types of Media – "
         "Media Management, Public Relation Strategy and Planning. Brainstorming Sessions – Writings for Public "
         "Relations"),
        ("Corporate Events",
         "Planning of Corporate Event, Job Responsibility of Corporate Events Organizer, Arrangements, Budgeting, "
         "Safety of Guests and Participants, Creating Blueprint, Need for Entertainment in Corporate Events and "
         "Reporting."),
    ],
    "books": [
        "Jepson A. & Clarke A. (2015). Managing and developing communities, festivals and events. Palgrave Macmillan.",
        "FenichG. G. (2014). Meetings, expositions, events and conventions: An introduction to the industry. Pearson.",
        "Allen J. (2008). Event planning: The ultimate guide to successful meetings, corporate events, fundraising "
        "galas, conferences, conventions, incentives and other special events. Wiley.",
        "Allen J. (2002). The business of event planning: Behind–the–scenes secrets of successful special events. "
        "Wiley.",
        "Hoyle, Dorf & Jones (1995). Meaning conventions & group business. Educational institute of AH & MA.",
        "Coleman, Lee & Frankle (1991). Powerhouse Conferences. Educational Institute of AH &MAKhanka, S.S, (1999). "
        "Entrepreneurial Development, S. Chand @ Company Ltd.",
        "Sharma, S.V.S, Developing Entrepreneurship: Issues and problems.",
    ],
}


def event_management_syllabus(year="2027-28"):
    """22BMTH6D22 Event Management as a syllabus course: 4 credits, 60 hours,
    five modules of 12 hours, five COs — no skill colours yet."""
    from .schema import course_info
    from .workflow import complete_syllabus
    em = EVENT_MANAGEMENT
    row = EVENT_MANAGEMENT_ROW
    return complete_syllabus({
        "course_code": row["course_code"], "course_title": row["course_title"], **course_info(row),
        "year_latest": year[:4], "objectives": em["objectives"],
        "outcomes": "\n".join(em["outcomes"]),
        "modules": [{"title": t, "revised": text, "hours": 12, "previous": "", "pct": None} for t, text in em["modules"]],
        "books": "\n".join(em["books"]),
        "pedagogy": "Lectures, case studies of events, a planned mock event and guest talks by event managers.",
        "skill_activities": "Plan and run a small campus event in teams: schedule, budget, checklist and report."})


def sample_syllabus(programme, curriculum=None, year="2027-28", limit=6):
    """Sample syllabus courses for a programme — COs and five written modules
    each, no skill colours yet — to try the skill mapping with. The first is
    the Office's example, 22BMTH6D22 Event Management. Built from
    the programme's own Curriculum courses where it has some (the first
    `limit`), else from the sample course list (the Curriculum filled too)."""
    rows = [r for r in ((curriculum or {}).get("semester_structure") or [])
            if isinstance(r, dict) and str(r.get("course_code") or "").strip()
            and str(r.get("course_title") or "").strip()]
    first = event_management_syllabus(year)
    rows = [r for r in rows if str(r["course_code"]).strip().upper() != EVENT_MANAGEMENT_ROW["course_code"]]
    if rows:
        return {"courses": [first] + [_syllabus_row(c, year[:4], bca=True) for c in rows[:limit - 1]]}, None
    cur = sample("prog_curriculum", programme, year=year)
    syl = sample("prog_syllabus", programme, year=year)
    syl["courses"] = [first] + syl["courses"]
    return syl, cur


def sample(stage_key, programme=None, files=None, year="2027-28"):
    """Sample answers for one stage or programme part, valid as they stand."""
    files = files or {}
    if stage_key == "dept_info":
        return {"identity": {"dept_name": NAME, "faculty": DEPT["faculty"], "school": DEPT["school"],
                             "campus": DEPT["campus"], "academic_year": year},
                "contact": {"office_email": "demo.office@example.edu", "faculty_count": 18},
                "strength": {"faculty_count": 18, "ug_first_semester": 90, "ug_higher_semesters": 78,
                             "pg_first_semester": 30, "pg_higher_semesters": 26,
                             "students_first_year": 120, "students_final_semester": 104},
                "programmes_offered": PROGRAMMES + [NOT_RUN]}
    if stage_key == "pre_bos":
        return {"pre_bos_files": {k: files[k] for k in ("diac_signed", "dpac_signed", "pre_bos_minutes")
                                  if k in files}}
    if stage_key == "bos_documents":
        box = {k: files[k] for k in ("bos_composition", "vision_mission", "minutes", "attendance",
                                     "feedback_new_programme") if k in files}
        for k in ("external_profiles", "geotagged_photos", "feedback_curriculum"):
            if k in files:
                box[k] = files[k] if isinstance(files[k], list) else [files[k]]
        return {"meeting": {"bos_date": "2027-03-12"}, "bos_files": box}
    if not programme:
        return {}
    code = programme["programme_code"]
    bca = _is_bca(code)
    prefix = "BCA" if bca else "BBA" if "BBA" in code else "BCM"
    courses = _courses(prefix, _TOPICS_BCA if bca else None)
    if stage_key == "prog_curriculum":
        from .autofill import PROGRAMME_OUTCOMES
        return {
            "details": {"degree_level": "UG - 3 Year",
                        "specialisation": "Artificial Intelligence and Machine Learning" if bca else "General",
                        "minor_streams": ["Data Analytics"] if bca else ["Marketing"]},
            "profile": {
                "objective": (
                    "To give students of the BCA a sound grounding in programming, data and intelligent "
                    "systems.\nTo prepare them for careers in the software industry and for higher study."
                    "\nTo build ethical values, teamwork and social responsibility.") if bca else
                f"To give students of the {programme['programme_name']} a sound grounding "
                "in business knowledge and skills.\nTo prepare them for careers in industry, "
                "for entrepreneurship and for higher study.\nTo build ethical values and "
                "social responsibility.",
                "programme_outcomes": list(PROGRAMME_OUTCOMES),
                "programme_specific_outcomes": BCA_PSOS if bca else [
                    "Apply the principles of management to business decisions.",
                    "Analyse financial and market information to support decisions.",
                    "Plan and run a business project with the tools of the trade.",
                    "Build entrepreneurial and leadership skills for business."],
                "duration_months": 36, "intake": 120,
                "eligibility": "A pass in 10+2 or equivalent from a recognised board, with at least "
                               "45% marks in aggregate (40% for reserved categories).",
                "course_specialisation": programme["programme_name"],
            },
            "semester_structure": courses,
            # Annexure I: the minor stream's courses, as the structure has them
            "minors": [{"minor_title": "Data Analytics" if bca else "Marketing", "semester": c["semester"],
                        "course_code": c["course_code"],
                        "course_title": c["course_title"], "credits": c["credits"]}
                       for c in courses if c["nep_category"] == "Minor Stream"],
            **({"curriculum_file": {"document": files["prog_curriculum.document"]}}
               if "prog_curriculum.document" in files else {}),
        }
    batch = (STAGE_BY_KEY.get(stage_key) or {}).get("batch") or ""
    # each course's Course Objectives start from the programme's Objective
    from .schema import objective_lines
    goals = "\n".join(objective_lines(sample("prog_curriculum", programme, files, year)["profile"]["objective"]))
    if stage_key.startswith("prog_syllabus_b"):
        # an earlier batch: its course list and each course's syllabus, the
        # codes carrying that batch's year
        from .workflow import batch_revision_rows, batch_semesters, in_semesters
        y = batch[:4] if batch and batch[:4].isdigit() else year[:4]
        sems = batch_semesters(stage_key, programme=programme)
        own = in_semesters([{**c, "course_code": y[2:] + c["course_code"][2:]} for c in courses], sems)
        out = {"batch_courses": own, "courses": [_syllabus_row(c, y, objectives=goals, bca=bca) for c in own]}
        out["revision_courses"] = batch_revision_rows(out, batch, year[:4], sems)
        return out
    if stage_key == "prog_syllabus":
        y = batch[:4] if batch and batch[:4].isdigit() else year[:4]
        out = {"courses": [_syllabus_row(c, y, objectives=goals, bca=bca) for c in courses]}
        if stage_key == "prog_syllabus" and "prog_syllabus.document" in files:
            out["syllabus_file"] = {"document": files["prog_syllabus.document"]}
        return out
    if stage_key == "prog_revision":
        rows = []
        for c in courses:
            mods = _modules(c["course_title"], previous=True, bca=bca)
            rows.append({"course_code": c["course_code"], "course_title": c["course_title"],
                         "semester": c["semester"], "year_previous": "2024", "year_latest": "2027",
                         "prev_code": c["course_code"].replace("27", "24", 1),
                         "prev_title": c["course_title"], "modules": mods,
                         "avg_change": round(sum(m["pct"] for m in mods) / len(mods), 1)})
        return {"courses": rows}
    return {}


def _store(db, upload_root, year, username, stage, field, name, data, t):
    from .keyword_match import check
    from .summarise import field_label
    folder = upload_root / year / CODE / stage
    folder.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex[:12]}-{name}"
    path = folder / stored
    if callable(data):
        data(path)
    else:
        path.write_bytes(data)
    match = check(path, field, field_label(stage, field))
    db.files.insert_one({"dept_code": CODE, "academic_year": year, "stage": stage,
                         "field": field, "original_name": name, "stored_name": stored,
                         "size": path.stat().st_size, "uploaded_by": username,
                         "uploaded_at": t, "keyword_match": match, "demo": True})
    val = {"name": name, "stored": stored, "size": path.stat().st_size,
           "url": f"/department/file/{stage}/{stored}", "match": match}
    if name.lower().endswith(".pdf"):
        val["thumb"] = val["url"] + "?thumb=1"
    return val


USERNAME = "demo.dept"


def _files_for(db, year):
    """The demo's uploaded files, as the form stores them."""
    files = {}
    for r in db.files.find({"dept_code": CODE, "academic_year": year}).sort("uploaded_at", 1):
        v = {"name": r["original_name"], "stored": r["stored_name"], "size": r.get("size"),
             "url": f"/department/file/{r['stage']}/{r['stored_name']}", "match": r.get("keyword_match")}
        if r["original_name"].lower().endswith(".pdf"):
            v["thumb"] = v["url"] + "?thumb=1"
        if r["field"] in ("geotagged_photos", "external_profiles", "feedback_curriculum"):
            files.setdefault(r["field"], []).append(v)
        elif r["field"] == "document":
            files[f"{r['stage']}.document"] = v
        else:
            files[r["field"]] = v
    return files


def create(year, upload_root, actor="system"):
    """Make (or remake) the demo department: its login (username demo.dept),
    and its sample documents uploaded — the forms themselves start empty.
    Signed in as it, one press of “Fill everything” fills every stage.
    Returns (username, password)."""
    db = get_db()
    remove(db)
    t = now()
    taken = db.users.find_one({"username": USERNAME})
    db.departments.insert_one({**DEPT, "created_at": t, "updated_at": t, "programmes_master": MASTER,
                               **({} if taken else {"username": USERNAME})})
    dept = db.departments.find_one({"dept_code": CODE})
    username, password = issue_department_login(db, dept, actor=actor)

    upload_samples(year, upload_root, username, db)
    return username, password


def _have(db, upload_root, year):
    """The sample files still in place, by name: a record, and the file on disk."""
    out = set()
    for r in db.files.find({"dept_code": CODE, "academic_year": year}):
        if (upload_root / year / CODE / r["stage"] / r["stored_name"]).is_file():
            out.add(r["original_name"])
        else:                                   # its file has gone: forget the record too
            db.files.delete_many({"_id": r["_id"]})
    return out


def upload_samples(year, upload_root=None, username=USERNAME, db=None):
    """Upload every sample document that is not there already — so a file
    removed from a form, or from the disk, comes back on the next fill.
    Returns how many were added."""
    from pathlib import Path

    from flask import current_app

    from .template_check import TEMPLATES, fill, make_bos_composition
    db = get_db() if db is None else db
    upload_root = Path(upload_root or current_app.config["UPLOAD_ROOT"])
    have = _have(db, upload_root, year)
    t = now()
    added = 0

    def put(stage, field, name, data):
        nonlocal added
        if name not in have:
            _store(db, upload_root, year, username, stage, field, name, data, t)
            added += 1

    for name, (stage, field, lines) in DOCS.items():
        put(stage, field, name, _pdf(lines))
    # the signed composition forms: the university's own templates, filled in
    static = Path(__file__).resolve().parent / "static"
    for field, name in (("diac_signed", "Composition_of_DIAC_signed.docx"),
                        ("dpac_signed", "Composition_of_PAC_signed.docx")):
        src = static / TEMPLATES[field]["file"]
        put("pre_bos", field, name, (lambda path, src=src, field=field: fill(src, path, field, people=PEOPLE)))
    put("bos_documents", "bos_composition", "Composition_of_BoS_Members.docx",
        (lambda path: make_bos_composition(path, PEOPLE)))
    for i, n in enumerate(PHOTOS, 1):
        put("bos_documents", "geotagged_photos", n, (lambda path, i=i: _photo(path, i)))
    return added


def fill_all(year):
    """Every stage and every programme part filled with valid sample answers
    and saved as a draft — ready to review and submit, in order. Stages
    already submitted are left alone. Returns how many were filled."""
    from .schema import PARTS, STAGE_KEYS
    from .workflow import batches, get_or_create_submission, save_draft

    db = get_db()
    upload_samples(year, db=db)
    files = _files_for(db, year)
    sub = get_or_create_submission(CODE, year)
    done = 0
    for key in STAGE_KEYS:
        if (STAGE_BY_KEY.get(key) or {}).get("parts"):
            continue
        if ((sub.get("stages") or {}).get(key) or {}).get("status") == "submitted":
            continue
        save_draft(CODE, year, key, sample(key, files=files, year=year))
        done += 1
    # the earlier batches before the current Syllabus: each course's revision
    # (answered in the Syllabus) compares it with its previous version there
    part_keys = (["prog_curriculum"] + [b["key"] for b in batches().get("existing", [])]
                 + [p["key"] for p in PARTS if p["key"] not in ("prog_curriculum", "prog_revision")])
    for prog in PROGRAMMES:
        code = prog["programme_code"]
        for key in part_keys:
            if key not in STAGE_BY_KEY:
                continue
            if (((sub.get("programmes") or {}).get(code) or {}).get(key) or {}).get("status") == "submitted":
                continue
            data = sample(key, prog, files, year)
            if key.startswith("prog_syllabus"):
                with_skill_mapping(data)
            if key == "prog_syllabus":
                with_revision(data, get_or_create_submission(CODE, year), code)
            save_draft(CODE, year, key, data, code)
            done += 1
    return done


# ---------------------------------------------------------------------------
# The test login's demo programme: one programme with every part filled —
# Curriculum, the current Syllabus (Event Management first), each earlier
# batch's Syllabus, Course Revision, and a skill mapping — to fill other
# programmes from ("Replicate").
# ---------------------------------------------------------------------------

TEST_DEMO = {"programme_code": "TDEMOBCA",
             "programme_name": "Demo Programme — Bachelor of Computer Applications (all sample data)",
             "degree": "UG", "source": "new", "decision": "keep"}

# words that mark a phrase, as the Office would colour it by hand
_SKILL_WORDS = {
    "employability": ("industry", "career", "job", "manager", "staff", "corporate", "public relation", "media",
                      "responsib", "professional", "practice", "role"),
    "entrepreneurship": ("budget", "business", "venture", "start-up", "startup", "license", "taxes", "planning",
                         "blueprint", "innovation", "product", "market"),
}


def _demo_skill(text):
    t = str(text or "").lower()
    for k, words in _SKILL_WORDS.items():
        if any(w in t for w in words):
            return k
    return "skill_development"


def with_skill_mapping(syllabus):
    """A sample syllabus with its skill mapping done: every phrase of every
    module coloured, and every CO — checked and acknowledged."""
    from .skills import split_phrases, spans_tags
    import re as _re
    for r in syllabus.get("courses") or []:
        if isinstance(r, dict) and str(r.get("course_code") or "").strip():
            r["skills_ack"] = True
        for m in r.get("modules") or []:
            text = str(m.get("revised") or "")
            spans = [{"t": p, "k": _demo_skill(p) if _re.search(r"[A-Za-z]{2}", p) else ""}
                     for p in split_phrases(text)]
            m.update(skill_spans=spans, skills_text=text, skills=spans_tags(spans))
        for c in r.get("co_table") or []:
            if str(c.get("text") or "").strip():
                c.update(skill=_demo_skill(c["text"]), skill_text=c["text"])
    return syllabus


def with_revision(syllabus, sub, code):
    """Each demo course's revision answered, as a department does it in the
    Syllabus: more or less than 30%, each module's % of change, and its
    previous text from the earlier batch."""
    from .workflow import course_revisable, not_revised_codes, previous_courses
    prev = previous_courses(sub, code)
    skip = not_revised_codes(sub, code)
    for i, c in enumerate(syllabus.get("courses") or []):
        if not isinstance(c, dict):
            continue
        if not course_revisable(c, prev, skip):
            # "Revision: No" in the structure (a new course): nothing asked
            continue
        p = prev.get(str(c.get("course_code") or "").strip().upper()) or {}
        major = c.get("rev_band") == "major" if c.get("rev_band") else i % 3 == 0
        c["rev_band"] = "major" if major else "minor"
        for k, m in enumerate(c.get("modules") or []):
            # a blank module row stays blank
            if not isinstance(m, dict) or not str(m.get("revised") or m.get("title") or "").strip():
                continue
            pm = p.get("modules") or []
            if k < len(pm) and not m.get("previous") and str(m.get("revised") or "").strip():
                m["previous"] = pm[k]
            if m.get("pct") in (None, ""):
                m["pct"] = (35 + 5 * (k % 4)) if major else (10 + 4 * (k % 4))
    return syllabus


def fill_test_demo(dept_code, year):
    """The demo programme in the test department, every part filled (drafts).
    Returns (programme, parts filled)."""
    from .schema import PARTS
    from .workflow import (batches, get_or_create_submission, offered_programmes, programmes_of,
                           save_draft, stage_state)
    db = get_db()
    dept = db.departments.find_one({"dept_code": dept_code})
    sub = get_or_create_submission(dept_code, year)
    prog = dict(TEST_DEMO)
    code = prog["programme_code"]
    # offered in Department Information, first in the list
    offered = offered_programmes(sub)
    if offered is None:
        offered = [{"programme_code": p["programme_code"], "programme_name": p["programme_name"],
                    "degree": p.get("degree") or "UG", "source": "catalogue", "decision": "keep"}
                   for p in programmes_of(sub, dept)]
    if not any(str(p.get("programme_code") or "").upper() == code for p in offered):
        info = stage_state(sub, "dept_info")
        data = dict(info.get("data") or {})
        data["programmes_offered"] = [prog] + [p for p in (data.get("programmes_offered") or offered)]
        save_draft(dept_code, year, "dept_info", data,
                   status="submitted" if info.get("status") == "submitted" else "draft")
    # the earlier batches before the current Syllabus: each course's revision
    # compares it with its previous version there. Course Revision is built
    # from the Syllabus, not filled on its own.
    part_keys = (["prog_curriculum"] + [b["key"] for b in batches().get("existing", [])]
                 + [p["key"] for p in PARTS if p["key"] not in ("prog_curriculum", "prog_revision")])
    n = 0
    for key in part_keys:
        if key not in STAGE_BY_KEY:
            continue
        data = sample(key, prog, {}, year)
        if key == "prog_curriculum":
            struct = [r for r in data.get("semester_structure") or [] if isinstance(r, dict)]
            if not any(r.get("course_code") == EVENT_MANAGEMENT_ROW["course_code"] for r in struct):
                data["semester_structure"] = struct + [dict(EVENT_MANAGEMENT_ROW)]
        if key == "prog_syllabus":
            data["courses"] = [event_management_syllabus(year)] + [
                c for c in data.get("courses") or [] if c.get("course_code") != EVENT_MANAGEMENT_ROW["course_code"]]
            with_revision(data, get_or_create_submission(dept_code, year), code)
        if key != "prog_curriculum":
            with_skill_mapping(data)               # every batch's Syllabus
        save_draft(dept_code, year, key, data, code)
        n += 1
    return prog, n


def ensure_test_demo(dept, year):
    """The test login always has its test programme, every part filled: added
    the first time its pages open each year, and again after "Delete all
    data". Department Information can fill it again any time."""
    if not dept or dept.get("dept_code") != "TEST":
        return None
    from .workflow import get_or_create_submission
    sub = get_or_create_submission("TEST", year)
    if sub.get("test_demo_added"):
        return None
    prog, _n = fill_test_demo("TEST", year)
    get_db().submissions.update_one({"_id": sub["_id"]}, {"$set": {"test_demo_added": True}})
    return prog

