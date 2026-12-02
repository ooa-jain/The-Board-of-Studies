"""Add the programmes of the Office's programme list that the portal lacks.

    python3 tools/add_missing_programmes.py pgm_list.xlsx [report.xlsx]

Reads "CM and CS 2026" (Department, …, Programme Code, Year of Introduction,
Independent/Grouped/Specialised, Degrees, Programmes) and "Sheet1" (a
department heading, then the programmes it is missing), and appends to
app/data/programmes.json every programme not there yet — by code, else by
name, within the department. Each new row takes its faculty, school and
campus from the department's other programmes, so it reaches the same
department records. A programme without a code gets one made from its name
(six letters and digits, unique), marked "code_to_confirm". The report
lists what was added, and what was already there.

tools/import_programmes.py rebuilds the catalogue from the whole Office
workbook; if it is run again, run this one after it so these stay in.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

ROOT = Path(__file__).resolve().parent.parent
CATALOGUE = ROOT / "app" / "data" / "programmes.json"

# the sheet's spellings and short forms → the catalogue's department
ALIASES = {
    "civilengineeirng": "civilengineering", "cse": "computerscienceandengineering",
    "eee": "electricalandelectronicsengineering", "ece": "electronicsandcommunicationengineering",
    "me": "mechanicalengineering", "computerscienceandinformationtechnology": "computerscienceandit",
    "cersse": "cersee",
}
LITTLE = {"of", "and", "the", "in", "with", "honours", "research", "a", "an", "for", "to", "or",
          "program", "programme", "specialisation", "specialization", "minor"}


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower().replace("&", "and"))


def dept_key(s):
    k = norm(re.sub(r"^\s*department of\s+", "", str(s or ""), flags=re.I))
    return ALIASES.get(k, k)


def degree_of(given, name):
    g = str(given or "").strip().upper()
    one_year = re.search(r"one\s*year", name, re.I)
    if g in ("UG", "AEDP"):
        return "UG"
    if g == "PG":
        return "PG-1Yr" if one_year else "PG"
    if g in ("PGD", "PG-1YR"):
        return "PGD" if g == "PGD" else "PG-1Yr"
    low = name.lower()
    if low.startswith(("pgd", "post graduate diploma", "pg diploma")):
        return "PGD"
    if low.startswith(("master", "mater")):
        return "PG-1Yr" if one_year else "PG"
    return "UG"


def make_code(name, taken):
    """Six letters and digits from the name's main words: their initials, or
    for a short name the start of its last word (Bachelor of Design → BDES01)."""
    words = [w for w in re.findall(r"[A-Za-z]+", name) if w.lower() not in LITTLE]
    base = "".join(w[0] for w in words).upper()
    if len(base) < 4 and words:
        base = ("".join(w[0] for w in words[:-1]) + words[-1][:3]).upper()
    base = base[:6] if len(base) >= 6 else base
    n, code = 1, base if len(base) == 6 else f"{base}{1:0{6 - len(base)}d}"
    while code in taken:
        n += 1
        code = f"{base[:6 - len(str(n))]}{n}" if len(base) >= 6 else f"{base}{n:0{6 - len(base)}d}"
    taken.add(code)
    return code


def main(src, report_path=None):
    rows = json.loads(CATALOGUE.read_text("utf-8"))
    import importlib.util
    sys.path.insert(0, str(ROOT))
    spec = importlib.util.spec_from_file_location("seed_master", ROOT / "seed.py")
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    seed_depts = {}
    for faculty, school, name, place, campus, code in seed.SEED_DEPARTMENTS:
        seed_depts.setdefault(dept_key(name), {"department": name, "faculty": faculty, "school": school,
                                               "location": campus, "kochi": place == "Kochi"})
    all_by_code = {r["programme_code"].upper(): r for r in rows}
    all_by_name = {norm(r["programme_name"]): r for r in rows}
    by_dept = {}
    for r in rows:
        by_dept.setdefault(dept_key(r["department"]), []).append(r)
    codes = {r["programme_code"].upper() for r in rows}
    wb = load_workbook(src, read_only=True, data_only=True)

    wanted = []                       # (department as written, code, year, category, degree, name, source)
    cur = None
    for r in list(wb["CM and CS 2026"].iter_rows(values_only=True))[6:]:
        if r[1]:
            cur = r[1]
        name = r[7].strip() if isinstance(r[7], str) else ""
        if not name or not cur:
            continue
        code = str(r[3]).strip().upper() if r[3] and str(r[3]).strip() not in ("-", "") else ""
        wanted.append((cur, code, r[4], r[5], r[6], " ".join(name.split()), "CM and CS 2026"))
    cur = None
    for r in wb["Sheet1"].iter_rows(values_only=True):
        v = (r[0] or "").strip() if isinstance(r[0], str) else ""
        if not v:
            continue
        if v.lower().startswith("department"):
            cur = v
            continue
        if cur:
            wanted.append((cur, "", None, None, None, " ".join(v.split()), "Sheet1"))

    added, present, unknown = [], [], []
    for dept_name, code, year, cat, deg, name, source in wanted:
        k = dept_key(dept_name)
        siblings = by_dept.get(k)
        if not siblings and k in seed_depts:
            siblings = by_dept[k] = []
        if siblings is None:
            unknown.append((dept_name, code, name, source))
            continue
        clean = re.sub(r"\s*\((ooa website)\)\s*$", "", name, flags=re.I)
        have = next((s for s in siblings if (code and s["programme_code"].upper() == code)
                     or norm(s["programme_name"]) == norm(clean)), None)
        if not have and code and code in all_by_code and siblings:
            # the code is already the portal's, under another department: the same programme
            # (a department with no programmes at all, like CeRSSE, takes a copy of it)
            have = all_by_code[code]
        if not have and source == "Sheet1":
            # a short name ("cyber security"): the department's programmes that carry it
            hits = [s for s in siblings if norm(clean) in norm(s["programme_name"])]
            have = hits[0] if hits else None
            if not have:
                # a programme the main sheet lists for this department under its full name
                same = [w for w in wanted if dept_key(w[0]) == k and w[6] == "CM and CS 2026"
                        and norm(w[5]) == norm(clean)]
                if same:
                    continue
        if have:
            present.append(((siblings[0] if siblings else seed_depts[k])["department"], have["programme_code"],
                            have["programme_name"], source))
            continue
        elsewhere = all_by_name.get(norm(clean))
        if code and code in all_by_code:
            confirm = False          # the same programme, kept under its own code
        elif not code and elsewhere:
            # the same programme under another department keeps its code
            code, confirm = elsewhere["programme_code"], False
        else:
            confirm = not code or code in codes
            code = code if code and code not in codes else make_code(clean, codes)
        codes.add(code)
        first = siblings[0] if siblings else seed_depts[k]
        kochi = all(s.get("kochi") for s in siblings) if siblings else seed_depts[k]["kochi"]
        row = {"programme_code": code, "year_introduced": str(year or "").strip(),
               "category": str(cat or "").strip(), "degree": degree_of(deg, clean), "programme_name": clean,
               "minors": "", "department": first["department"], "faculty": first.get("faculty", ""),
               "school": first.get("school", ""), "location": first.get("location", ""), "kochi": kochi}
        if confirm:
            row["code_to_confirm"] = True
        rows.append(row)
        siblings.append(row)
        all_by_name.setdefault(norm(clean), row)
        added.append((row, source))

    CATALOGUE.write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"added {len(added)} programme(s) ({sum(1 for r, _ in added if r.get('code_to_confirm'))} with a made code); "
          f"{len(present)} already there; {len(unknown)} with no matching department")
    for d, c, n, s in unknown:
        print("  no department:", d, c, n)
    print(Counter(r["department"] for r, _ in added).most_common())

    if report_path:
        out = Workbook()
        ws = out.active
        ws.title = "Added"
        head = ["Department", "Programme code", "Code to confirm", "Programme", "Degree", "Year", "Category",
                "Campus", "Kochi", "From sheet"]
        ws.append(head)
        made = PatternFill("solid", fgColor="FFF2CC")
        for r, s in added:
            ws.append([r["department"], r["programme_code"], "Yes" if r.get("code_to_confirm") else "",
                       r["programme_name"], r["degree"], r["year_introduced"], r["category"], r["location"],
                       "Yes" if r["kochi"] else "", s])
            if r.get("code_to_confirm"):
                for c in ws[ws.max_row]:
                    c.fill = made
        ws2 = out.create_sheet("Already in the portal")
        ws2.append(["Department", "Programme code", "Programme", "From sheet"])
        for row in present:
            ws2.append(list(row))
        for sheet in (ws, ws2):
            for c in sheet[1]:
                c.font = Font(bold=True)
            sheet.freeze_panes = "A2"
            for col, width in zip("ABCDEFGHIJ", (34, 14, 10, 70, 8, 8, 12, 26, 7, 14)):
                sheet.column_dimensions[col].width = width
        out.save(report_path)
        print("report:", report_path)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
