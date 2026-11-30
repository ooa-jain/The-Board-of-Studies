"""Build app/data/usernames.json from the Office's username sheet.

    python3 tools/import_usernames.py Bangalore_Kochi_Department_Usernames.xlsx

The sheet ("All Departments": Department, School, Campus, City, Username)
names each department's login, e.g. BNG_sos_bag. A username the sheet gives
to more than one campus gets that campus added — BNG_cmsbs_ms_jyn — taken
from the department's code in seed.py (MS-CBS-JYN → jyn), so every login is
different. The result maps each department code to its username.
"""

import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def norm(s):
    s = re.sub(r"^\s*department of\s+", "", str(s or ""), flags=re.I)
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("&", "and"))


def campus_key(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def main(path):
    spec = importlib.util.spec_from_file_location("seed_master", ROOT / "seed.py")
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    wb = load_workbook(path, read_only=True, data_only=True)
    rows = [r for r in wb["All Departments"].iter_rows(min_row=2, values_only=True) if r and r[0]]
    repeats = Counter(str(r[4]).strip() for r in rows)
    out, missing = {}, []
    for faculty, school, name, place, campus, code in seed.SEED_DEPARTMENTS:
        hit = [r for r in rows if norm(r[0]) == norm(name) and campus_key(r[2]) == campus_key(campus)]
        if len(hit) > 1:   # two schools, one name and campus: the school decides
            hit = [r for r in hit if campus_key(r[1]) == campus_key(school)] or hit[:1]
        if not hit:
            missing.append(code)
            continue
        user = str(hit[0][4]).strip()
        if repeats[user] > 1:
            user = f"{user}_{code.rsplit('-', 1)[-1].lower()}"
        out[code] = user
    if len(set(out.values())) != len(out):
        dupes = [u for u, n in Counter(out.values()).items() if n > 1]
        sys.exit(f"still repeated: {dupes}")
    dest = ROOT / "app" / "data" / "usernames.json"
    dest.write_text(json.dumps(dict(sorted(out.items())), indent=1) + "\n", encoding="utf-8")
    print(f"wrote {dest} ({len(out)} departments)")
    if missing:
        print("not in the sheet (they get the same pattern by rule):", ", ".join(missing))


if __name__ == "__main__":
    main(sys.argv[1])
