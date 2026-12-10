"""
Run the portal with an in-memory database — no MongoDB needed.

    python tools/devserver.py [port] [--fake-ai] [--demo]

Everything is wiped when the process stops. Useful for demoing the flow or
checking a template change before deploying. Logins printed on startup.

--fake-ai: "Extract skill mapping" answers by itself, from keywords, with no
AI key and no internet (tools/help_media.py records the skill mapping with it).
--demo: the demo department (POST /admin/demo-department) and its "fill all"
(POST /department/demo/fill-all), which the live portal does not have.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import mongomock  # noqa: E402

from app import db as database  # noqa: E402

database.MongoClient = lambda *a, **kw: mongomock.MongoClient()

from app import create_app  # noqa: E402
from app.db import (generate_password, get_db, hash_password,  # noqa: E402
                    now, slugify_username)

DEMO = [
    ("School of Commerce and Management", "Department of Commerce", "COM", "Bengaluru"),
    ("School of Commerce and Management", "Department of Business Administration", "BBA", "Bengaluru"),
    ("Faculty of Engineering and Technology", "Department of Computer Science and Engineering",
     "CSE", "Bengaluru"),
    ("School of Sciences", "Department of Physics", "PHY", "Bengaluru"),
    ("School of Humanities and Social Sciences", "Department of English", "ENG", "Bengaluru"),
    ("School of Commerce and Management", "Department of Commerce", "COM-KC", "Kochi"),
    ("School of Sciences", "Department of Computer Science", "CSC-KC", "Kochi"),
]


def fake_ai(app):
    """A stand-in for Claude Haiku: each phrase tagged from its words —
    Employability, Entrepreneurship, else Skill Development — and the COs
    and BTL of a module answered as 1, 2 and level 3."""
    import re
    from types import SimpleNamespace
    from app import skills
    app.config["ANTHROPIC_API_KEY"] = "local-fake"

    def create(**kw):
        msg = kw["messages"][0]["content"]
        lines = [x.split(". ", 1)[1] for x in msg.splitlines() if re.match(r"\d+\. ", x)]
        out = []
        for i, line in enumerate(lines, 1):
            t, tag = line.lower(), "S"
            if any(w in t for w in ("industry", "career", "job", "manager", "communicat", "team", "profession",
                                    "media", "responsib", "ethic")):
                tag = "E"
            if any(w in t for w in ("budget", "business", "market", "venture", "startup", "innovat", "plan")):
                tag = "N"
            out.append(f"{i}:{tag}")
        if "Course outcomes:" in msg:
            out += ["COs: 1,2", "BTL: 3"]
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="\n".join(out))], stop_reason="end_turn")

    skills._client = lambda: SimpleNamespace(messages=SimpleNamespace(create=create))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    app = create_app()
    app.config["SESSION_COOKIE_SECURE"] = False
    port = int(args[0]) if args else 8102
    if "--fake-ai" in sys.argv:
        fake_ai(app)
    if "--demo" in sys.argv:
        app.config["TESTING"] = True        # what opens the demo department's routes

    with app.app_context():
        db = get_db()
        print("\n  Demo logins")
        print("  " + "-" * 52)
        for school, name, code, campus in DEMO:
            db.departments.insert_one({
                "dept_code": code, "dept_name": name, "school": school, "campus": campus,
                "hod_name": "Dr. " + name.split()[-1] + " Head",
                "hod_designation": "Head of the Department",
                "hod_email": f"{code.lower()}.hod@jainuniversity.ac.in",
                "hod_phone": "9900000000",
                "active": True, "created_at": now(), "updated_at": now(),
            })
            username = slugify_username(code, name)
            password = generate_password()
            db.users.insert_one({
                "username": username, "password": hash_password(password),
                "role": "department", "name": name, "dept_code": code,
                "active": True, "must_change": False, "created_at": now(),
            })
            db.departments.update_one({"dept_code": code},
                                      {"$set": {"username": username,
                                                "initial_password": password,
                                                "credentials_generated_at": now(),
                                                "credentials_generated_by": "devserver"}})
            print(f"  {username:12} {password:16} {name}")
        print(f"\n  admin: {app.config['ADMIN_USERNAME']} / {app.config['ADMIN_PASSWORD']}")
        print(f"  http://127.0.0.1:{port}\n")

    app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
