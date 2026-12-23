"""How much is filled in each batch, before and after the batches move up a
year (app/batch_shift.py). It only reads.

    cd /var/www/jain-bos-portal
    venv/bin/python tools/batch_years.py

Run it before the update and after it. Each line should be the same, one year
up: what was under 2025-2026 is under 2026-2027.
"""
import re
import sys
from collections import Counter
from pathlib import Path

from dotenv import dotenv_values
from pymongo import MongoClient


def count(d):
    """{(batch, status): boxes} and {batch: courses}, over every submission."""
    boxes, courses = Counter(), Counter()
    for sub in d.submissions.find({}, {"programmes": 1}):
        for parts in (sub.get("programmes") or {}).values():
            for key, st in (parts or {}).items() if isinstance(parts, dict) else ():
                m = re.match(r"prog_syllabus_b(\d{4})$", key)
                if not m and key not in ("prog_curriculum", "prog_syllabus"):
                    continue
                y = int(m.group(1)) if m else 0
                name = f"{y}-{y + 1}" if m else "Current"
                st = st if isinstance(st, dict) else {}
                data = st.get("data") or {}
                boxes[name, st.get("status") or "not started"] += 1
                courses[name] += sum(len(data.get(k) or []) for k in ("semester_structure", "batch_courses", "courses"))
    return boxes, courses


def main():
    env = dotenv_values(Path(__file__).resolve().parent.parent / ".env")
    if not env.get("MONGO_URI"):
        sys.exit("MONGO_URI is not in .env")
    d = MongoClient(env["MONGO_URI"], serverSelectionTimeoutMS=8000)[env.get("MONGO_DB") or "jain_bos_portal"]
    s = d.settings.find_one({"_id": "app"}) or {}
    print("Current batch:   ", s.get("current_batch") or "not saved in Settings")
    print("Earlier batches: ", ", ".join(s.get("existing_batches") or []) or "not saved in Settings")
    moved = s.get("batch_shift") or {}
    print("Moved up a year: ", "yes" if moved.get("moved") else "not needed" if moved else "not yet")
    boxes, courses = count(d)
    for name in sorted(courses, reverse=True):
        parts = ", ".join(f"{n} {st}" for (b, st), n in sorted(boxes.items()) if b == name)
        print(f"{name:<12} {courses[name]:>6} course rows   {parts}")


if __name__ == "__main__":
    main()
