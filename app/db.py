"""MongoDB access layer, indexes and first-run bootstrap."""

from __future__ import annotations

import copy
import secrets
import string
from datetime import datetime, timezone, timedelta

import bcrypt
from pymongo import ASCENDING, MongoClient

from . import ugc_rules as U

_client: MongoClient | None = None
_db = None


# ---------------------------------------------------------------------------
# connection
# ---------------------------------------------------------------------------

def init_db(app):
    global _client, _db
    _client = MongoClient(app.config["MONGO_URI"], serverSelectionTimeoutMS=8000, tz_aware=True)
    _db = _client[app.config["MONGO_DB"]]
    _ensure_indexes()
    _bootstrap(app)
    return _db


def get_db():
    if _db is None:
        raise RuntimeError("Database not initialised. Call init_db(app) first.")
    return _db


def now():
    return datetime.now(timezone.utc)


# Times are stored in UTC and shown in Indian Standard Time (UTC+5:30).
IST = timezone(timedelta(hours=5, minutes=30), "IST")


def to_ist(dt):
    """A stored time as Indian time (a time with no zone is taken as UTC)."""
    if not isinstance(dt, datetime):
        return dt
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST)


def now_ist():
    return datetime.now(IST)


def _ensure_indexes():
    d = _db
    d.users.create_index([("username", ASCENDING)], unique=True)
    d.departments.create_index([("dept_code", ASCENDING)], unique=True)
    d.departments.create_index([("campus", ASCENDING)])
    d.departments.create_index([("school", ASCENDING)])
    d.submissions.create_index([("dept_code", ASCENDING), ("academic_year", ASCENDING)], unique=True)
    d.audit.create_index([("at", ASCENDING)])
    d.files.create_index([("dept_code", ASCENDING), ("stage", ASCENDING)])
    # for many departments at once: what each page looks up by department and year, or by date
    d.files.create_index([("dept_code", ASCENDING), ("academic_year", ASCENDING)])
    d.submissions.create_index([("academic_year", ASCENDING)])
    for col in ("notifications", "comments", "versions", "queries"):
        d[col].create_index([("dept_code", ASCENDING), ("academic_year", ASCENDING)])
        d[col].create_index([("at", ASCENDING)])
    d.queries.create_index([("academic_year", ASCENDING), ("status", ASCENDING)])
    # wrong passwords, kept 15 minutes (app/throttle.py)
    d.throttle.create_index([("key", ASCENDING), ("at", ASCENDING)])
    d.throttle.create_index([("at", ASCENDING)], expireAfterSeconds=15 * 60)


# ---------------------------------------------------------------------------
# passwords
# ---------------------------------------------------------------------------

_PW_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
_PW_SYMBOLS = "@#$%&*"


def hash_password(raw: str) -> str:
    return bcrypt.hashpw(raw.encode(), bcrypt.gensalt(rounds=12)).decode()


def check_password(raw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(raw.encode(), hashed.encode())
    except (ValueError, AttributeError):
        return False


def generate_password(length: int = 12) -> str:
    """Readable but strong: no look-alike characters, one symbol, one digit."""
    body = "".join(secrets.choice(_PW_ALPHABET) for _ in range(length - 2))
    return body + secrets.choice(string.digits) + secrets.choice(_PW_SYMBOLS)


def slugify_username(dept_code: str, dept_name: str = "") -> str:
    """A login name derived from the department code — never from a person."""
    base = (dept_code or dept_name or "dept").strip().lower()
    base = "".join(ch if ch.isalnum() else "." for ch in base)
    while ".." in base:
        base = base.replace("..", ".")
    return base.strip(".")[:40]


_GRAMMAR = {"of", "and", "the", "for", "in"}


def _initials(text: str, keep: int = 4, drop=frozenset()) -> str:
    """Initials of a name, ignoring the grammar between the words.

    A single-word name has no initials worth the name, so the first few
    letters stand in: "Commerce" gives "comm", not "c".
    """
    words = [w for w in "".join(ch if ch.isalpha() else " " for ch in text).split()
             if w.lower() not in _GRAMMAR and w.lower() not in drop]
    if not words:
        return "dept"
    if len(words) == 1:
        return words[0][:keep].lower()
    return "".join(w[0] for w in words)[:keep].lower()


def _letters(text: str, drop=frozenset()) -> str:
    """The words of a name run together, small letters and digits only,
    without the little words: "Computer Science and Engineering" gives
    "computerscienceengineering"."""
    words = ["".join(ch for ch in w if ch.isalnum()) for w in (text or "").lower().split()]
    return "".join(w for w in words if w and w not in _GRAMMAR and w not in drop)


def _short(text: str, keep: int, drop=frozenset()) -> str:
    """A short form of a name: the initials when it has several words
    (Computer Science and Engineering → cse), else its first letters
    (Management → manag, Lalbagh → lalb)."""
    words = [w for w in "".join(ch if ch.isalnum() else " " for ch in (text or "").lower()).split()
             if w not in _GRAMMAR and w not in drop]
    if not words:
        return ""
    if len(words) == 1:
        return words[0][:keep]
    return "".join(w[0] for w in words)[:keep]


_SHEET_NAMES = None


def sheet_usernames() -> dict:
    """The Office's username sheet: department code → username
    (app/data/usernames.json, made by tools/import_usernames.py)."""
    global _SHEET_NAMES
    if _SHEET_NAMES is None:
        import json
        from pathlib import Path
        try:
            _SHEET_NAMES = json.loads((Path(__file__).parent / "data" / "usernames.json").read_text("utf-8"))
        except (OSError, ValueError):
            _SHEET_NAMES = {}
    return _SHEET_NAMES


def _city(dept) -> str:
    """BNG or KOC: the city the department is in now (its place, else its campus)."""
    place = (dept.get("place") or "").lower()
    if not place:
        place = "kochi" if "kochi" in (dept.get("campus") or "").lower() else "bangalore"
    return "KOC" if place.startswith("koch") else "BNG"


def sheet_name_for(dept) -> str | None:
    """The sheet's username for the department, with the city it is in now:
    a department moved from Kochi to Bangalore (CeRSSE) reads BNG_…, not KOC_…."""
    listed = sheet_usernames().get(dept.get("dept_code"))
    if listed and listed[:4] in ("BNG_", "KOC_"):
        listed = _city(dept) + listed[3:]
    return listed


def department_username(db, dept) -> str:
    """The department's login, as the Office's username sheet names it:
    city, school and department — ``BNG_sos_btg``, ``KOC_scse_cse``; where
    the sheet gives one name to two campuses, the second gets a number
    (``BNG_cms_ms2``). A department the sheet does not list gets the
    same pattern by rule. Nothing about a person appears in it; if the name
    is taken, a number is added (three parts always).
    """
    def free(candidate):
        clash = db.users.find_one({"username": candidate})
        return not clash or clash.get("dept_code") == dept.get("dept_code")

    listed = sheet_name_for(dept)
    if listed and free(listed):
        return listed
    city = _city(dept)
    school = _short(dept.get("school") or "", 6) or "dept"
    first = _short(dept.get("dept_name") or "", 5, drop={"department"}) or \
        slugify_username(dept["dept_code"]).replace(".", "")
    stem = listed or f"{city}_{school}_{first}"
    if free(stem):
        return stem
    for n in range(2, 100):                 # always three parts: a number, never the campus
        if free(f"{stem}{n}"):
            return f"{stem}{n}"
    return slugify_username(dept["dept_code"])


_DEPT_PW = "abcdefghjkmnpqrstuvwxyz23456789"      # no look-alikes: 0/o, 1/l/i


def generate_pin(length: int = 10) -> str:
    """A department's password: ten small letters and digits, easy to read
    out (no 0/o or 1/l/i). Only its hash is stored; the clear one is shown
    on the credential sheet until the department first signs in."""
    while True:
        pw = "".join(secrets.choice(_DEPT_PW) for _ in range(length))
        if any(c.isdigit() for c in pw) and any(c.isalpha() for c in pw):
            return pw


def issue_department_login(db, dept, actor="system", reset=False):
    """Create or reset one department's login and return (username, password).

    Both halves are generated: the username as the Office's username sheet
    names it (BNG_sos_btg), the password ten letters and digits freshly
    drawn (stored only as a hash). Single, bulk, seed and
    import all call this, so a login issued one way is identical to one
    issued another, and nobody has to key one in by hand.

    A department that already has a username keeps it — reissuing is about
    the password, and changing someone's username along with it would lock
    them out of a name they have already been told.
    """
    dept_code = dept["dept_code"]
    username = dept.get("username") or department_username(db, dept)

    password = generate_pin()
    db.users.update_one(
        {"username": username},
        {"$set": {"username": username,
                  "password": hash_password(password),
                  "role": "department",
                  "name": dept.get("dept_name", dept_code),
                  "dept_code": dept_code,
                  "active": dept.get("active", True),
                  "must_change": False,
                  "updated_at": now()},
         "$setOnInsert": {"created_at": now()}},
        upsert=True)

    db.departments.update_one(
        {"_id": dept["_id"]},
        {"$set": {"username": username,
                  "initial_password": password,
                  "credentials_generated_at": now(),
                  "credentials_generated_by": actor},
         "$unset": {"first_login_at": ""}})

    return username, password


# ---------------------------------------------------------------------------
# bootstrap
# ---------------------------------------------------------------------------

def sync_usernames(d=None):
    """Bring every department's login name in line with the sheet and its
    city now (after a department's campus is changed, say)."""
    _rename_to_sheet(d if d is not None else get_db())


def _rename_to_sheet(d):
    """Departments whose login is not yet named as the Office's username
    sheet has it (BNG_sos_btg …) take that name; the password is kept, so
    nothing else changes for them. Runs at every start and does nothing once
    all match. Names that move between departments (BNG_sos_cb from one
    campus to another) go through a temporary name first, so no two logins
    ever share one."""
    todo = []
    for code in sheet_usernames():
        dept = d.departments.find_one({"dept_code": code}, {"dept_code": 1, "username": 1, "place": 1, "campus": 1})
        old = (dept or {}).get("username")
        wanted = sheet_name_for(dept or {})
        if old and wanted and old != wanted:
            todo.append((code, old, wanted))
    if not todo:
        return
    moving = {code for code, _, _ in todo}
    for code, old, _ in todo:                       # 1. out of the way
        tmp = f"~moving~{code}"
        d.users.update_one({"username": old, "role": "department"}, {"$set": {"username": tmp}})
        d.departments.update_one({"dept_code": code}, {"$set": {"username": tmp}})
    for code, old, wanted in todo:                  # 2. into the sheet's name
        tmp = f"~moving~{code}"
        clash = d.users.find_one({"username": wanted})
        if clash and clash.get("dept_code") not in moving | {code}:
            wanted = old                            # held by a department outside the sheet: keep the old one
        d.users.update_one({"username": tmp, "role": "department"}, {"$set": {"username": wanted}})
        d.departments.update_one({"dept_code": code}, {"$set": {"username": wanted}})


def _remove_demo(d):
    """The practice department is gone from the live portal (the Office has
    the test login instead): its record, login and data are removed."""
    if not d.departments.find_one({"dept_code": "DEMO"}, {"_id": 1}):
        return
    for col in ("submissions", "files", "notifications", "comments", "versions", "queries", "people"):
        d[col].delete_many({"dept_code": "DEMO"})
    d.users.delete_many({"dept_code": "DEMO", "role": "department"})
    d.departments.delete_many({"dept_code": "DEMO"})


# Office decisions on the department master, applied to the live portal once:
# a department listed twice is one department (the repeat goes, the kept one
# takes its programmes); the Sports School department is SSER.
MERGED_AWAY = ("CB-JGC", "CSE-JYN", "HSS-LBJ",      # → CB-JCR, CSE-JGC, HSS-JYN
               "MS-CBS-JYN", "MS-SAA-JYN", "MS-SAA-SHR")   # → Management Studies UG / PG
RENAMED_DEPTS = {"AHS-TSS": ("Department of Allied Healthcare and Sciences", "SSER"),
                 "MS-LBG": ("Department of Management Studies", "Department of Management Studies (UG)"),
                 "MS-CBS-SHR": ("Department of Management Studies", "Department of Management Studies (PG)"),
                 "CERS-KCH": ("CeRSee", "CeRSSE")}
# departments that moved city: (from place, to place, to campus)
MOVED_DEPTS = {"JAIN-KCH": ("Kochi", "Bangalore", "Lalbagh Campus")}


def _apply_master_changes(d):
    for code in MERGED_AWAY:
        if not d.departments.find_one({"dept_code": code}, {"_id": 1}):
            continue
        for col in ("submissions", "files", "notifications", "comments", "versions", "queries", "people"):
            d[col].delete_many({"dept_code": code})
        d.users.delete_many({"dept_code": code, "role": "department"})
        d.departments.delete_many({"dept_code": code})
    for code, (old, new) in RENAMED_DEPTS.items():
        d.departments.update_one({"dept_code": code, "dept_name": old}, {"$set": {"dept_name": new}})
    for code, (old, place, campus) in MOVED_DEPTS.items():
        d.departments.update_one({"dept_code": code, "place": old}, {"$set": {"place": place, "campus": campus}})


# departments the Office added to the master list after the portal went live
ADDED_DEPTS = ("ID-JPN",)


def _add_departments(d):
    """A department new on the master list reaches a portal already in use,
    with its login: once only, whichever worker starts first, and never again
    if the Office removes it. A new, empty portal gets it from the master
    list like every other department."""
    if not d.departments.find_one({"test": {"$ne": True}}, {"_id": 1}):
        return
    for code in ADDED_DEPTS:
        if not d.settings.update_one({"_id": "app", "added_depts": {"$ne": code}},
                                     {"$addToSet": {"added_depts": code}}).modified_count:
            continue                            # done before, or by another worker
        try:
            from .admin import _master_list
            faculty, school, name, place, campus, _ = next(r for r in _master_list() if r[5] == code)
            # already there, perhaps typed by the Office under a code of its own
            if d.departments.find_one({"$or": [{"dept_code": code}, {"dept_name": name, "campus": campus}]}, {"_id": 1}):
                continue
            t = now()
            d.departments.insert_one({"dept_code": code, "faculty": faculty, "school": school, "dept_name": name,
                                      "place": place, "campus": campus, "active": True,
                                      "created_at": t, "updated_at": t})
        except Exception:
            d.settings.update_one({"_id": "app"}, {"$pull": {"added_depts": code}})      # the next start tries again
            raise
        issue_department_login(d, d.departments.find_one({"dept_code": code}))


def _bootstrap(app):
    d = _db
    if not d.settings.find_one({"_id": "app"}, {"_id": 1}):
        first = {"academic_year": app.config["ACADEMIC_YEAR"], "submissions_open": True,
                 "banner": "", "updated_at": now()}
        if not d.submissions.find_one({}, {"_id": 1}):      # a new portal: its batches are this year's already
            from .batch_shift import TO
            first["batch_shift"] = {"to": TO, "moved": False, "at": now()}
        d.settings.update_one({"_id": "app"}, {"$setOnInsert": first}, upsert=True)
    # the batches move up to 2027–2028, once, before anything reads or fills one.
    # An error here does stop the portal: half-moved batches must not be opened
    # (the next start goes on from where this one stopped)
    from .batch_shift import run as move_batches
    move_batches(d)
    if not app.config.get("TESTING"):
        try:
            _apply_master_changes(d)
            _rename_to_sheet(d)
            _remove_demo(d)
            from .admin import prepare_test_department     # No UGC + B.Tech, to try tracks
            prepare_test_department(d)
            with app.app_context():
                _add_departments(d)
                from .law import fill_law              # the LL.M. sheet's courses, once
                fill_law(d)
        except Exception:                 # never stop the portal from starting
            app.logger.exception("Could not bring the logins up to date")
    # the first admin — not a team member the Office added later
    if not d.users.find_one({"role": "admin", "team": {"$ne": True}}):
        d.users.insert_one({
            "username": app.config["ADMIN_USERNAME"],
            "password": hash_password(app.config["ADMIN_PASSWORD"]),
            "role": "admin",
            "name": app.config["ADMIN_NAME"],
            "active": True,
            "must_change": True,
            "created_at": now(),
        })
        app.logger.info("Bootstrap admin created: %s", app.config["ADMIN_USERNAME"])
    # the Office was renamed: an admin still carrying the old default name follows
    d.users.update_many({"role": "admin", "name": "Office of Academics"},
                        {"$set": {"name": app.config["ADMIN_NAME"]}})

    if not d.rules.find_one({"_id": "ugc"}):
        d.rules.insert_one({
            "_id": "ugc",
            "table2": U.DEFAULT_TABLE_2,
            "totals": U.DEFAULT_TOTALS,
            "in_lieu": U.IN_LIEU_RULE,
            "other": U.DEFAULT_OTHER_RULES,
            "updated_at": now(),
            "updated_by": "system",
        })


# ---------------------------------------------------------------------------
# convenience accessors
# ---------------------------------------------------------------------------

def _once_per_request(key, load):
    """A small document a page asks for many times (the settings, nineteen
    times for one programme page), read from the database once per request
    and handed out as a copy, so no caller changes it for the next."""
    from flask import has_request_context, request
    if not has_request_context():
        return load()
    env = request.environ
    if key not in env:
        env[key] = load()
    return copy.deepcopy(env[key])


def forget_cached():
    """After writing the settings or the rules: read them afresh."""
    from flask import has_request_context, request
    if has_request_context():
        request.environ.pop("bos.settings", None)
        request.environ.pop("bos.rules", None)


def settings():
    return _once_per_request("bos.settings", lambda: get_db().settings.find_one({"_id": "app"}) or {})


def rules_doc():
    return _once_per_request("bos.rules", lambda: get_db().rules.find_one({"_id": "ugc"}) or {})


def audit(actor: str, action: str, target: str = "", detail=None):
    get_db().audit.insert_one({
        "actor": actor, "action": action, "target": target,
        "detail": detail or {}, "at": now(),
    })
