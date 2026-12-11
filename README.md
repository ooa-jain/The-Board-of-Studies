# OOA Data Portal — JAIN Office of Academics

Flask + MongoDB portal that replaces the Word/Excel template round-trip for Board of Studies
submissions. Departments log in, fill typed forms, and the portal applies the UGC credit rules
before anything is accepted.

Built from the **BOS DATA REPOSITORY** Google Sheet (Sheet1 / LINKS / Sheet3) and the UGC
Table 2 credit table.

---

## What it does

**Office of Academics (admin)**

- Department master — add, edit, disable; import the Directors/Deans/HoDs contact workbook
  with keyword-matched column mapping and a preview before commit
- Generates a login per department: username from the department code, a 12-character password
  shown once with copy buttons, a printable slip, a bulk "generate all missing", and a printable
  credential sheet. The password disappears from admin screens the moment the department signs in;
  reset regenerates it
- Submission monitor — a grid of every department against every stage
- Per-stage "return for correction" with a note, and a lock override
- Editable UGC Table 2 and the other numeric rules, with restore-to-published
- Excel export (institution-wide status + credit compliance) and per-department Excel/Word
- Audit log

**Departments**

- 13 stages that unlock in order; the next opens only when the previous is submitted clean
- Every field typed: integers reject letters at the keystroke, emails, dates, patterns for
  course codes and batch years, minimum word and line counts
- Autosave every 1.4 s and on a 25 s heartbeat
- A live checks panel: click an issue to jump to the field
- Repeating tables with minimum row counts and fixed-row tables for the approval chain and
  the twelve planning items
- File uploads for signed copies, minutes, attendance and photographs
- Own Excel and Word download

---

## The stages

| Level | Stage | What the department does |
|-------|-------|--------------------------|
| 0 | Department Information | Confirms the department record and the programmes mapped to it (UG and PG) |
| 1 | **Pre-BoS** | Uploads the signed DIAC and DPAC compositions |
| 2 | **BoS Documents** | Enters the BoS date and uploads: BoS composition · Vision, Mission and Program Overview · Minutes · Geotagged photos · External member profiles · Attendance sheet · Stakeholder feedback (curriculum, and new program if any) |
| 3 | **Curriculum** | Opens each mapped programme (UG / PG) and fills its **Curriculum** (Curriculum Matrix template) and **Syllabus** (syllabus template). In the Syllabus, course by course: the content, the **skill mapping** (Extract → check and edit → tick and acknowledge) and the **course revision** (less or greater than 30% changed, each module's % of change, the previous year / code / title). The **Course Revision** document (Course Revisions Log 2026) is made from these answers |

Auto-filled: programme code and name, degree, batch, department and BoS date are carried into
every form; credits and total marks work themselves out; the credit classification follows the
programme structure; "Fill in all courses" lists every course in the Syllabus with its title,
credits and hours; the revision log counts its major and minor revisions.

**Replicate:** a programme's Curriculum can be copied from another programme the department has
filled (a full-screen question on entering it; Bo then turns into a pen and writes the copy into
the form, section by section), then its courses in the Syllabus ("Replicate" / "Replicate all":
Bo opens each course in turn and writes it, with Skip this course and Finish all now). Each copied course gets this programme's own
Course Information; its skill mapping and revision are done afresh, and its CO-PO-PSO mapping comes
along only when both programmes have the same POs and PSOs (otherwise it is filled afresh). A course
is done when its content (COs with Bloom's levels, modules, the mapping and its Articulation), its
skill mapping (extracted, checked, acknowledged) and its revision are all in.

**Test login:** its test programme (TDEMOBCA) has every part filled, to replicate from; "Fill it
again" fills it afresh and "Delete all data" (sidebar) clears everything the test login filled.

**Bo, the guide:** the portal's orange folder mascot, a "she" with a bow (`app/static/js/bo.js`).
On the workflow page (`/workflow`) she says hi and runs through every step in her own voice, with
scenes for the Curriculum (replicate, or fill it yourself), the Syllabus (replicate all) and the
skill mapping and course revision; in the Help walkthrough video she introduces herself and speaks
every section. Inside the portal she guides without a voice. See `docs/HANDOFF.md` §7.

---

## The rules that are enforced

**UGC Table 2** (`app/ugc_rules.py`) — minimum credits per category, 3-year and 4-year columns,
ranges for Value Added Courses (6–8) and Summer Internship (2–4), Research Project not applicable
to 3-year, totals of 120 and 160, and the in-lieu rule: Honours students not undertaking research
do 3 courses for 12 credits.

**Everything else** (`app/validation.py`)

- L-T-P-E reconciles with credits (lecture and tutorial 1:1, practical and experiential 2:1)
- 1 credit = 25 marks; CIA + ESE = total marks
- Course codes unique and well formed; semester within the programme's duration
- Section B category totals equal the sum of the courses listed in Section C
- DIAC minimum 4 with an industry member and one convener; BoS composition minimums and one
  chairperson; PAC minimum 3
- Expert profiles cover every external BoS member
- Course outcomes start with a Bloom's taxonomy verb; CO-PO mapping well formed
- Revisions above 30% need benchmarking; changed courses need a justification
- All six stakeholder groups present; no future-dated feedback
- BoS notice at least 7 days before the meeting; quorum met
- Approval chain runs in order and after the meeting date

Server-side validation is the gate. The browser copy exists to give immediate feedback.

---

## Install

```bash
git clone git@github.com:ooa-jain/jain-bos-portal.git /var/www/jain-bos-portal
cd /var/www/jain-bos-portal
python3 -m venv venv && ./venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env          # MONGO_URI, SECRET_KEY, ADMIN_PASSWORD
```

```bash
sudo cp deploy/jain-bos-portal.service /etc/systemd/system/
sudo cp deploy/nginx.conf /etc/nginx/sites-available/bos.juooa.cloud
sudo ln -s /etc/nginx/sites-available/bos.juooa.cloud /etc/nginx/sites-enabled/
sudo mkdir -p /var/log/jain-bos-portal /var/www/jain-bos-portal/uploads
sudo chown -R www-data:www-data /var/log/jain-bos-portal /var/www/jain-bos-portal
sudo systemctl daemon-reload && sudo systemctl enable --now jain-bos-portal
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d bos.juooa.cloud
```

Port **8136**. Updates: `sudo bash deploy/deploy.sh`.

## First run

1. Sign in as the bootstrap admin from `.env` and change the password
2. **Departments → Import from Excel** — upload the Directors/Dy Directors/Deans/HoDs workbook.
   Tick *Generate a login for each new department*
3. **Departments → Credential sheet** — print it, hand the logins out
4. Check **Credit rules** matches the current UGC framework
5. **Settings** — set the academic year and a deadline banner

`python seed.py --logins` loads a starter department list if you would rather not import yet.

## Run locally without MongoDB

```bash
python tools/devserver.py 8102     # in-memory database, demo logins printed on startup
```

## Tests

```bash
python -m pytest tests/ -q          # 35 tests: credit engine, stage locking, auth, exports
```

---

## Layout

```
jain-bos-portal/
├── wsgi.py                 gunicorn entry point
├── config.py
├── seed.py                 starter department list
├── requirements.txt
├── .env.example
├── app/
│   ├── __init__.py         application factory
│   ├── schema.py           every template as typed field definitions  ← edit this to change forms
│   ├── ugc_rules.py        UGC Table 2 and the numeric rules
│   ├── validation.py       the validation engine
│   ├── workflow.py         stage state machine and the sequential lock
│   ├── db.py               Mongo, indexes, passwords, audit
│   ├── auth.py  admin.py  dept.py  public.py
│   ├── importer.py         contact-directory Excel → departments
│   ├── exporter.py         Excel and Word output
│   ├── templates/
│   └── static/css/app.css  static/js/stage.js
├── deploy/                 systemd unit, nginx site, deploy.sh
├── tools/devserver.py      run with an in-memory database
└── tests/
```

### Adding a field

Edit `app/schema.py`. The renderer, the validator and both exporters read it, so a new field
needs no other change. A new named rule goes in `app/validation.py` as `r_<name>` and is listed
in the section's `rules`.

---

## Notes

- Generated passwords are stored in the clear on the department record **only until first sign-in**,
  so the admin can hand them over. After that only the bcrypt hash remains. Departments should
  change their password after signing in.
- Uploads live outside the repository, under `UPLOAD_ROOT`. Back that up with the database.
- Changing the academic year in Settings starts a fresh cycle; prior years stay intact.


## Loading and the mascot (BOS loader)

Every wait in the portal uses Bo, the BOS mascot, on her navy stage — no spinners.
`app/static/js/bos-loader.js` (`window.BOS`) gives the page loader (only when a page
takes longer than 350 ms), the full-screen loader for long work, a small three-dot
bubble for busy buttons, and the "Sign out?" question. `app/static/js/replicate-anim.js`
plays Replicate: Bo becomes a pen and writes the copy into the real form, then a ready card. Styles: `app/static/css/bos.css`.
Bo's pictures and the BOS logo are made once by `tools/make_bo_assets.py` and
`tools/make_bos_logo.py` (Pillow, numpy, scipy, fontTools — build time only), and the
results are committed.
