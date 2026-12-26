"""Build app/data/usernames.json from the Office's username sheet.

    python3 tools/import_usernames.py Bangalore_Kochi_Department_Usernames.xlsx

The sheet ("All Departments": Department, School, Campus, City, Username)
names each department's login, e.g. BNG_sos_btg — always three parts. A
username the sheet gives to more than one campus stays as it is for the
first campus in the sheet, and the others get a number on the last part
(BNG_cms_ms, BNG_cms_ms2, BNG_cms_ms3), so every login is different.
CORRECTIONS holds the Office's later changes to the sheet. The result maps
each department code to its username.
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


# the Office's corrections to the sheet: its username → the one to use
CORRECTIONS = {"BNG_sos_pas": "BNG_sos_psy", "KOC_sos_pas": "KOC_sos_psy"}
# by department code: Management Studies is one UG (Lalbagh) and one PG (Sheshadri Road) login
# and the Office's final mailing list (December 2026), which renamed these logins
BY_CODE = {"MS-LBG": "BNG_cms_msug", "MS-CBS-SHR": "BNG_cms_mspg", "MS-KCH": "KOC_cms_ms",
           "AE-JGC": "BNG_fet_ae", "CE-JGC": "BNG_fet_ce", "EEE-JGC": "BNG_fet_eee",
           "ECE-JGC": "BNG_fet_ece", "FT-JGC": "BNG_fet_ft", "ME-JGC": "BNG_fet_me",
           "CSE-JGC": "BNG_fet_cse", "ISE-JGC": "BNG_fet_ise",
           "BG-JCR": "BNG_sos_btg", "BG-KCH": "KOC_sos_btg", "CSI-JYN": "BNG_scsit_csit",
           "DESI-YLH": "BNG_sdmca_des", "ECON-JYN": "BNG_shss_eco",
           "CERS-KCH": "BNG_shss_cerse", "JAIN-KCH": "BNG_sdmca_jain",
           "ID-JPN": "BNG_sdmca_id"}              # not in the sheet: added by the Office, December 2026


# departments the portal now names differently from the sheet
RENAMED = {"sser": "alliedhealthcareandsciences",      # The Sports School
           "managementstudiesug": "managementstudies", "managementstudiespg": "managementstudies",
           "cersse": "cersee"}


def norm(s):
    s = re.sub(r"^\s*department of\s+", "", str(s or ""), flags=re.I)
    s = re.sub(r"[^a-z0-9]", "", s.lower().replace("&", "and"))
    return RENAMED.get(s, s)


def campus_key(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def main(path):
    spec = importlib.util.spec_from_file_location("seed_master", ROOT / "seed.py")
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    wb = load_workbook(path, read_only=True, data_only=True)
    rows = [r for r in wb["All Departments"].iter_rows(min_row=2, values_only=True) if r and r[0]]
    picked, missing = {}, []                    # code → index of its row in the sheet
    for faculty, school, name, place, campus, code in seed.SEED_DEPARTMENTS:
        hit = [i for i, r in enumerate(rows)
               if norm(r[0]) == norm(name) and campus_key(r[2]) == campus_key(campus)]
        if not hit:        # a department that moved campus (CeRSSE): its name alone, if only one
            same = [i for i, r in enumerate(rows) if norm(r[0]) == norm(name)]
            hit = same if len(same) == 1 else []
        if len(hit) > 1:   # two schools, one name and campus: the school decides
            hit = [i for i in hit if campus_key(rows[i][1]) == campus_key(school)] or hit[:1]
        if hit:
            picked[code] = hit[0]
        else:
            missing.append(code)
    out, seen = {}, Counter()
    for code, i in sorted(picked.items(), key=lambda kv: kv[1]):      # in the sheet's order
        user = str(rows[i][4]).strip()
        user = CORRECTIONS.get(user, user)
        seen[user] += 1
        out[code] = BY_CODE.get(code) or (user if seen[user] == 1 else f"{user}{seen[user]}")
    out.update({code: BY_CODE[code] for code in missing if code in BY_CODE})
    missing = [code for code in missing if code not in BY_CODE]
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
