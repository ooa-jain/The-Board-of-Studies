# BoS Academic Portal — handoff

Everything another assistant (or developer) needs to carry on with this
project. Read this first, then `RULES.md` (mistakes not to repeat) and `README.md`.

## 1. What it is

A web portal for **JAIN (Deemed-to-be University), Office of Academic Affairs**.
Each department fills its **Board of Studies (BoS)** record for an academic
year, stage by stage, and submits it. The Office (admin) watches progress,
reviews, comments, sends back, downloads Excel / Word / ZIP reports, and can
now edit any department's record itself.

- Live: `https://the-board-of-studies.juooa.cloud` (nginx → gunicorn on 127.0.0.1:8136)
- Server folder: `/var/www/jain-bos-portal`, service `jain-bos-portal` (systemd)
- Repository: `ooa-jain/The-Board-of-Studies`
- **The server runs the branch `claude/confident-johnson-z6jdy2`.** `main` is
  behind; the pull request for this branch brings `main` up to date.

### Deploy (on the server)

```
cd /var/www/jain-bos-portal
git pull --ff-only origin claude/confident-johnson-z6jdy2   # or main, once the PR is merged
./venv/bin/pip install -r requirements.txt
sudo systemctl restart jain-bos-portal
```

Use `./venv/bin/pip` / `./venv/bin/python` — system `pip` is locked on Ubuntu
("externally-managed-environment"). nginx serves `/static/` directly with
`expires 30d`; static URLs carry `?v=<mtime>` so a deploy is picked up. The workflow page is a
plain HTML file, so `/workflow` stamps its `/static/` links the same way; Bo's pictures carry
`bo.js`'s `PIC_V` (a hash that `tools/make_bo_assets.py` writes when it remakes them).

## 2. How the person works (important)

- The user writes short, informal messages, often with screenshots, and in
  capitals. Read for intent; ask a clarifying question (with options) only
  when something is genuinely ambiguous.
- Wants a **simple, clean, professional UI**. **No features they did not ask
  for.** Plain wording on the page ("Submit", "Not this year", "Edit as the
  Office"), Indian English, dates in IST.
- After every change: run the tests, check it in a browser, commit with a
  clear message, push to `claude/confident-johnson-z6jdy2`, and give them the
  four deploy lines above.
- Never paste or ask for secrets in chat. The old MongoDB user
  `jainresearch` (cluster0.9imrqqp) had its password exposed earlier and
  **should be rotated** — remind them until they confirm.

## 3. Stack

Python 3.12, Flask 3, MongoDB (pymongo), Jinja templates, plain JavaScript
(no framework), openpyxl (Excel), python-docx (Word), pypdfium2 + Pillow
(PDF previews and reading), bcrypt, gunicorn + gevent. Tests use pytest with
**mongomock** (no MongoDB needed).

Configuration comes from `.env` on the server (never committed). Names only:
`SECRET_KEY, MONGO_URI, MONGO_DB, ADMIN_USERNAME, ADMIN_PASSWORD, ADMIN_NAME,
ACADEMIC_YEAR, UPLOAD_ROOT, MAX_CONTENT_MB, FILE_STORE, DRIVE_SCRIPT_URL,
DRIVE_SCRIPT_SECRET, AI_* / XAI_*, SMTP_*, PUBLIC_URL, PORT, SESSION_DAYS,
PERSON_COOKIE_DAYS`.

## 4. Code map

```
app/__init__.py      app factory, context processor (current_user = page_user()), error pages
app/auth.py          login/logout/password; admin_required, department_required,
                     acting() + page_user() (the Office editing as a department)
app/public.py        landing / sign-in page
app/dept.py          the department's pages and JSON API (/department/...):
                     stages, autosave (api_save), submit, uploads, versions, reports, help
app/admin.py         the Office (/admin/...): dashboard, departments, overview,
                     department page, reviews, comments, exports, settings, keywords
app/share.py         shared/document views (/share/...)
app/team.py          Team & access (admin users with sections + department scope)
app/access.py        permissions: ENDPOINTS map (section, view/edit/delete), scope by
                     place/school/campus/department; every new admin route needs an entry
app/schema.py        THE FORM DEFINITIONS: stages, sections, fields, table columns,
                     rules — the page is built from this (stage.js reads it as JSON)
app/workflow.py      submissions, stage status, programmes_of, save_draft, submit_stage,
                     batches, prefill, programme_list/save_programme_list,
                     follow_outcomes (PO/PSO removal keeps mappings aligned)
app/validation.py    server checks per rule name (errors block submit, warnings don't)
app/ugc_rules.py     UGC credit tables, degree tracks (UG 3-yr, Honours, Research, PG)
app/docgen.py        Word documents in the university templates
app/exporter.py      Excel workbooks and Word exports
app/report.py        programme reports / links
app/people.py        Version History (who saved what, kept 5 days)
app/notify.py        "Updates" feed for the Office
app/catalogue.py     programme catalogue (app/data/programmes.json from the OAA workbook)
app/keyword_match.py uploaded-file keyword check (docx + PDF via pypdfium2); Train keywords
app/template_check.py  Word composition forms checked row by row
app/autofill.py, packs.py, drive_store.py   Fill from Drive / data packs, Google Drive storage
app/demo_dept.py     the demo department and its sample answers
app/static/js/stage.js   builds every stage form from the schema; autosave; tables;
                     syllabus sheets; PO/PSO lists; CA+ESE check; checks panel
app/static/js/review.js  read-only review + modal helper (window.Review.modal)
app/static/css/      app.css, shell.css (layout, sidebar), erp.css;
                     dark.css is GENERATED: python3 tools/make_dark_css.py (needs tinycss2)
app/templates/       base.html (both shells: admin sidebar / department sidebar),
                     dept/*, admin/*, share/*
tools/devserver.py   run locally with an in-memory DB:  python3 tools/devserver.py 5000
tools/help_media.py  makes the Help video + user manual PDF (see §7)
tools/copy_db.py     copy the database to another MongoDB
tests/               pytest; conftest.py patches MongoClient with mongomock
```

## 5. Data model (MongoDB collections)

- `departments` — dept_code, dept_name, faculty, school, campus, place, active, username…
- `users` — role `admin` or `department`; admins have `access` (sections) and `scope`
- `submissions` — one per (dept_code, academic_year):
  - `stages.<stage_key>` = {data, status, updated_at, submitted_at, issues, summary}
  - `programmes.<programme_code>.<part_key>` = same shape, per programme
- `versions` (Version History), `notifications`, `comments`, `settings`
  (academic_year, batches, optional uploads, dev_mode…), `rules`, `files`, `connectors`

### Stages (in order)

1. `dept_info` — Department Information (Level 0): identity (from the Office's
   record) + **Programmes offered** (`programmes_offered` rows:
   programme_code, programme_name, degree UG/PG/PG-1Yr/PGD, category,
   year_introduced, source catalogue/new/office, decision keep/remove)
2. `pre_bos` — signed DIAC and DPAC compositions, Pre-BoS minutes (uploads,
   keyword-checked)
3. `bos_documents` — BoS date and the BoS uploads
4. `curriculum` — per programme, parts:
   - `prog_curriculum` — details, profile (objective, 1.A POs, 1.B PSOs,
     regulations), semester structure (L-T-P-E, credits, CA marks, ESE marks,
     total 100, Syllabus/Revision links), credit tables (UGC)
   - `prog_syllabus` — one sheet per course: info, objectives, COs with Bloom
     levels, CO-PO-PSO mapping (1/2/3/–) + Articulation, modules, books;
     then per course (stage.js `courseSteps`): skill mapping — Extract →
     `skillReview` (edit, tick, acknowledge: row `skills_ack`) — and the
     revision — `askBand` (minor / major / new: row `rev_band`), module
     `pct` and `previous`, row `year_previous` / `prev_code` / `prev_title`
   - `prog_revision` — no page of its own now: redirects to the Syllabus;
     `workflow.revision_from_syllabus` builds it from the Syllabus rows
   - `prog_syllabus_bYYYY` — earlier batches (their own courses and syllabi)

Status values: open, draft, submitted, returned, locked, approved.

## 6. Recent work (newest first)

- **Law's LL.B.s: Clinical, and the form whatever the UGC rule** (Dec 2026). Clinical is a category of its own beside the
  Course type; the sheet's filled courses keep the sheet's category. The LL.B. form no longer needs Law to be on No UGC
  (`is_flow`, `track_mode` in `app/schema.py`), and No Honours does not cut it to six semesters.
- **Law's LL.B.s: the B.A. LL.B. Course Matrix** (Dec 2026). B.A. LL.B., B.B.A. LL.B. and LL.B., in every batch, have the
  sheet's columns and categories (`ug_structure` in `app/law.py`), a Course type, and a stream for each Honours course
  (`choice_courses[].stream`). Credits by category show courses and credits, as the sheet's Credit Summary; the report, Word
  and Excel too. `fill_law` puts the sheet's courses (`app/data/ballb_matrix.json`, 250 credits) in B.A. LL.B. as drafts:
  2027–28 all ten semesters, 2026–27 Semesters 3–4, 2025–26 Semesters 5–6, once each. Internship & Moot Court is under
  Internship, as the Credit Summary has it (the matrix page of the sheet says SEC).

- **Law: the LL.M. sheet's courses filled in** (Dec 2026). As the portal starts, `fill_law` (`app/law.py`, called in
  `db._bootstrap`) puts the sheet's courses in each LL.M. of the Department of Law (2027–28), once a programme
  (`settings.law_filled`), as a draft: all 29 in LLMCOM, 11 in each single specialisation. What was typed stays; a submitted
  Curriculum is not touched; a copy of what was there is in `law_fill_backup`. The PO wording and mapping stay for the
  department, and the button "Fill from the LL.M. matrix" no longer fills them either.

- **Law: Optional and Honours** (Dec 2026). Two course categories after the DSE, in LL.B. and LL.M., every batch
  (`law_choice` in `app/law.py`, for the page and the check). Rows are Optional 1, Honours 1 …; their courses (code, title) are
  in a pop-up and kept in `choice_courses` by `slot_id`, the School of Sciences' pop-ups with `choice.hours` off: L-T-P-E, credits
  and marks stay on the row and count once. A row may stay empty. Current batch: each course is in the PO mapping. Shown in the
  Syllabus, report, Word and Excel, with their own columns in Credits by category.

- **School of Sciences: credits and marks on the row** (Dec 2026). The pop-ups of Major (DSE), SEC (TD/PCL) and
  Multi-Disciplinary ask code, title and L-T-P-E; Credits, CA and ESE are on the row (credits worked out from the L-T-P-E,
  and can be changed). SEC (TD/PCL) in an odd semester has none (`no_credit` in `app/sos.py`; kept in `held`). The Minor
  pop-up has L-T-P-E for each course (saved only where it differs from the row) and, in the current batch, linked
  drop-downs for Track and Stream; Enter and the arrow keys move through it (`popupKeys`). Every batch.

- **Tab adds the sample wording; the batch bar has the years alone** (Dec 2026). In the Curriculum's regulations (items 5, 6,
  7, 8, 10, 11, 12) the i shows the grey wording; Tab, or "Add this wording" under the box, puts it in word by word
  (`tabFill`, `typeIn` in stage.js: saved whole first, then shown). Pedagogy in the Syllabus too, once its box is pressed.
  The batch bar (`_part_flow.html`) no longer says "Current" and "Earlier". Every department.

- **School of Sciences: tracks and pop-ups** (Dec 2026). UG programmes of the School of Sciences, both places
  (`app/sos.py`; `applies` decides, `sos_stage` changes the form for the page and the check). Current batch: Programme
  details › Name of the tracks (`details.sos_tracks`; type a name, Add, its card comes in, streams added inside it), and the Minor pop-up asks Track and Stream (`minors.track_name`,
  `minor_title`). Every batch: Major (DSE), SEC (TD/PCL) and Multi-Disciplinary open a pop-up with code, title, L-T-P-E,
  credits, CA and ESE (`choice_courses`, joined to its row by `slot_id`); all have the same credits, counted once. The row
  carries its first course's figures so that totals are right. Shown in Annexure II, Syllabus, report, Word and Excel.

- **Incomplete mail** (Dec 2026). Admin menu, below Queries (`admin.incomplete_mail`, access "comments"): departments that
  **submitted** with the skill mapping not done or no track (or a track with no courses), and a mail to the addresses the
  Office ticks: HoD, SPOC, CC (from the mailing-list Excel, kept in `mail_list`; its Password column is never read) and the
  people who filled the portal (`people`). `app/incomplete.py`: `gaps` decides who is listed, over every batch. Tracks only
  where `has_tracks` says so, and not for a batch whose semesters end before 5. A track stays optional for submitting (the
  Office's choice). `notify.deliver_mail` takes `cc`. Each mail has the department's name in its subject.

- **Interior Design (JP Nagar) has its own login** (Dec 2026). `ID-JPN`, `BNG_sdmca_id`, with BSINTD and MSINTD; Art and
  Design keeps both too (the Office's choice), so filled in both they count twice. `db._add_departments` creates it on
  the live portal at the first start, once; its password is on Departments › Credential sheet.
- **FET: semesters 1 to 10** (Dec 2026). "No Honours" cut a B.Tech's semester list at 6. `schema.honours_on` is always
  yes for FET, `schema.semester_limit` gives FET UG and Law UG 10 semesters (page and check); Rules & UGC shows "B.Tech —
  always 4 years" there. The programme list no longer shows "batch …" beside the degree.
- **Law: the Curriculum follows the School of Law's Course Matrix** (Dec 2026). LL.M. and LL.B., current batch only.
  `app/law.py` decides who gets it (`is_law`, `applies`) and `law_stage` changes the stage for both the page and the
  check. One DSE row (Honours specialisation, optional) has a course for each specialisation, its credits count once;
  category No Credit (stored as Mandatory Non-Credit / Mandatory Non-Credit Course, credits 0); CA and ESE any number
  or empty, total worked out; no hours or check columns (the Office took them out); PO mapping (`po_map` on the row,
  or on the DSE's course in `minors`) asked before submitting. A submitted Curriculum stays and is asked for it,
  without using "Edit again". "Fill from the LL.M. matrix" (`app/data/llm_matrix.json`) fills only what is empty. An
  LL.M. with no length chosen starts as 1 year. `law.matrix` gives the tables to the report, Word and Excel.

- **Test login: Copy department brings its pages** (Dec 2026). Departments › Test login › Save (`admin.test_settings`)
  now also runs `copy_test_pages`: the department's Department Information (so its programmes offered, the test
  programme TDEMOBCA kept first) and every programme page of this year (Curriculum, Syllabus, each earlier batch),
  all as drafts, without uploads (`_without_uploads`: a file stays in its own department's folder). What the test
  login had filled is replaced (Save asks first); the test programme's pages stay. The real department is only read.
  Before, only the programme list and school were copied, so a page opened empty under the chosen Mode and Honours,
  and the test login's own Department Information kept its old programmes. Tests: `tests/test_test_login.py`.
- **The batches moved up one year** (Dec 2026). Current 2027–2028; 2026–2027 (Sem 3–4); 2025–2026 (Sem 5–6); FET only,
  2024–2025 (Sem 7–8, `FACULTY_BATCHES`). `app/batch_shift.py` runs from `_bootstrap`, once: each `prog_syllabus_bYYYY`
  goes to the next year as it is, with its versions, comments, updates, query links and "where you left off"; Programme
  details › Batch goes up when it is the portal's own (2026–2029 → 2027–2030). One worker moves (a lock in `settings`),
  the others wait; each record is marked (`batch_moved`); Settings change last (`settings.batch_shift`). An error stops
  the start, on purpose; the next start goes on. Submissions as they were: collection `batch_backup_2027`. Uploads keep
  `stage` (their folder and links) and get `stage_now`. An earlier batch's save address carries `?batches=2027`; a page
  opened before the move gets "Reload this page" (`_batch_years_moved` in `app/dept.py`). `tools/batch_years.py` counts
  what each batch holds (read only). Entries below that name batch years are from before.
- **Department Information: UG and PG students apart** (Dec 2026). Four boxes (UG and PG: 1st semester, higher
  semesters) and two totals added up by `schema.add_students` and `stage.js`. The totals keep the old keys
  `students_first_year` / `students_final_semester`, so numbers saved before still show. A level with no
  programme offered may stay empty (0). A submitted Department Information stays submitted.
- **Skill mapping: needed in every Syllabus** (Dec 2026). Every department, UG and PG, current and earlier batches
  (`schema.has_skill_mapping`). The same box is at the top of a course and under its modules (`skillWords`,
  `skillActs`): extract, check, acknowledge; "Map by hand" when the AI is off. `skills.skill_gaps` (called in
  `workflow._with_revision`) stops a submit; saving is never stopped. Extracts are kept in the collection
  `skill_marks` (a hash of title + text, only the skills, no department) and used again without the AI; "Extract
  again" asks afresh. `workflow.previous_skills` shows the batch before beside the new one. A Syllabus submitted
  without it stays; Home, Progress and its page ask for it, and opening it does not use one of the three "Edit
  again". The Office sees "Skill mapping: n of m courses" on the department page and programme report.
- **FET: one category list for every batch; RULES.md** (Dec 2026). An FET (No UGC) UG programme's earlier batches
  take the current batch's course categories: `schema.batch_flow` decides, `batch_flow_stage` copies the list from
  `flow_stage`. `flow=` is passed wherever `batch_courses` is read (page, validation, submit, Word, report), so
  PCC / BSC … stay as chosen. With no tracks, DSE rows are buckets (`with_batch_slots(…, "flow_plain")`). Law,
  Allied Healthcare and Design are unchanged (the Office chose FET only). `RULES.md` lists the mistakes found, each
  with its test; `CLAUDE.md` loads it.
- **Analysis: no total number of departments** (Dec 2026). The report, share link and PDF show percentages in
  its place (`stage_bars(share=True)`); Home keeps its counts.
- **Analysis: short findings, positive words, FET Campus** (Dec 2026). The report says "Yet to fill", "Being
  corrected", "Yet to sign in" (`REPORT_STATES`, `STATUS_WORDS`, the chart macros' arguments); Home keeps its own
  words. `_picture(report=True)` shows Jain Global Campus as "FET Campus" there only; records are untouched.
  In the findings "and N more" opens every department yet to fill, each linked to its details below.
  `_findings` is also what Data Flow shows (its first four).
- **Analysis: department details** (Dec 2026). `admin._details` puts every department's stages (with the
  date submitted), documents and programmes part by part on the report, its share link and its PDF.
  `programme_progress` now also returns `parts`, courses, credits, syllabi, and lists the catalogue's
  programmes for a department that has saved nothing (they were left out of the totals before).
- **Analysis for Bangalore, Kochi or both** (Dec 2026). Buttons on the report use `set_place` (one setting
  with the top bar). `analysis_context(place, codes)` adds `places` (the buttons) and `by_place` (the
  side-by-side card and PDF table). `analysis_shares` records keep `place`: a link made on Both takes
  `?place=`; one made for a place keeps to it. Older records (a list of codes, no `place`) still open.
  **Create share link** asks which place first; each place keeps its own link, listed in the Share box.
- **Analysis report: who has started, share link, PDF** (Dec 2026). `/admin/analysis/report` lists the
  departments completed / in progress / not started (`admin._filling`, told from the work, not from
  sign-ins). "Create share link" keeps a random token in `analysis_shares` {token, year, codes, by, at};
  `/share/a/<token>` (+ `/pdf`) opens the live report without signing in, for the departments in view when
  it was made, and "Stop link" deletes it. Page and link share `admin/_analysis_body.html` (`shared` hides
  sign-ins, files to check and admin links). `app/analysis_pdf.py` draws the PDF with **reportlab (new in
  requirements.txt)**; without it the PDF button opens the print view.
- **B.Tech is always 4 years** (Dec 2026, query Q-0013). `curriculum_degree` / `apply_defaults` give an FET
  UG programme `schema.FET_UG_DEGREE` whatever semesters are filled. BTECVD is now "VLSI Technology".
- **Queries desk, branded mails, demo query** (Dec 2026). Each Office address (Admin › Queries
  E-mail, or `QUERY_MAIL_TO`) now gets its own mail with its own link to `/desk/<token>`
  (`app/desk.py`, templates `desk/`): every query, Open/Resolved/All, department filter, comment,
  resolve/reopen, screenshots — no sign-in, nothing else in the admin. The token is
  `queries.desk_token(email)` (`URLSafeTimedSerializer`, salt `query-desk-v1`); `desk_email` refuses it
  after `DESK_DAYS` (30) or once the address is off the list (410 page). The Office is also mailed when
  a ticket is resolved. `notify.deliver_mail` adds an HTML part (`html_body`/`add_html`): JAIN logo as
  an inline CID image, a line ending in a URL becomes a button. "Send demo query" (`query_demo_mail`)
  mails each address a sample query with its real desk link. Needs `PUBLIC_URL` in `.env` for links.
- **Query comments, Office mail IDs, mail check** (Dec 2026). Each ticket has `comments`
  [{by office|department, name, text, at}] (`queries.add_comment`, `thread` also shows an old
  `reply`); resolving with a reply adds an Office comment. Office comment → `reply_seen=False`
  (department bell, home card, sidebar "My queries" count) and a mail to the department; department
  comment → mail to the Office addresses and the Updates feed. Department page `dept.my_queries`
  (`/department/queries`, opening it reads the Office comments) and `dept.my_query_comment`; admin
  `query_comment`. Office addresses = `.env` QUERY_MAIL_TO + `settings.query_mail_to` set on Admin ›
  Queries (`query_mail_add` / `query_mail_remove`, `queries.office_addresses`). The E-mail box lists
  each SMTP_* / QUERY_MAIL_TO / PUBLIC_URL name as set or missing (never values) and shows the
  `.env` lines to add when mail is off.

- **Query tracker and mail status** (Dec 2026). Tickets are numbered `Q-0012-17DEC26`
  (`queries.ticket_no(n, prefix, at)`, IST day; older tickets shown the same way by the `tracker`
  filter). Each ticket keeps `mail` {status sent / failed / skipped, why, to}: `send_mail` notes
  "skipped" when `.env` has no SMTP or no address; `_deliver` (thread, app context) notes the
  result. Admin › Queries: an E-mail box (servers host:port, QUERY_MAIL_TO count) with **Send test
  mail** (`query_test_mail`, flashes the server's answer), a Department filter (`?dept=`) and
  **Export to Excel** (`query_export`, what the page shows). Tests set `QUERY_MAIL_IN_TESTS` and
  `QUERY_MAIL_SYNC` to exercise mail.

- **Syllabus: Track filter** (Dec 2026). The Syllabus course nav (`renderSheets` › `paintNav` in
  stage.js) has a "Track" select (`.syl-nav-track`) once any course has a track label
  (`trackOf`: DSE basket "Professional › Full-Stack …" or a Minor bucket's label), listing every
  track of the Syllabus and the Curriculum (`sourceAll()`). Picking one shows that track's courses
  in all semesters, plus dashed "+" cards (`.syl-course-add`) for its Curriculum courses not in the
  Syllabus yet; a click adds the course.

- **FET: no "(Honours with Research)"** (Dec 2026). For an Engineering department
  (`schema.is_fet`: faculty/school says "Engineering and Technology"), `programmes_of` gives UG
  rows `display_name` without the degree tag (`strip_degree_tag`), `degree_label` "UG - 4 Year"
  (`degree_label`), and `no_degree_tag` (so `apply_defaults` doesn't add the tag either).
  `degree_level` itself is unchanged; the templates show `degree_label or degree_level`.

- **Law and Allied Healthcare: no DSE stream** (Dec 2026). A DSE row's pop-up asks only course
  code and title (`slots.no_stream`, set by `schema.without_top_dse`, which also drops the
  `minor_title` column from "DSE — Annexure I"). Validation applies it too (`ctx["no_stream"]`;
  the validation department lookup now loads `dept_name`, which `no_top_dse` needs). The Word
  annexure heads a stream-less column "DSE". A design department's flow_plain keeps its streams.
- **Query e-mails and the Office's reply; Departments School filter; BoS Portal links file** (Dec 2026).
  - **Queries (`app/queries.py`):** raising a query or bug mails the person who raised it ("your ticket
    is raised"; else the department's `hod_email`) and every address in `QUERY_MAIL_TO` (.env,
    comma-separated). Admin › Queries › "Mark resolved" opens a reply box; the reply is stored on the
    ticket (`reply`, `reply_seen: False`), mailed to the department, shown on its home page
    ("answered your query", `#query-replies`, "Got it" → `dept.query_reply_seen`) and counted on its
    bell (`query_replies_n`). Mail goes in a background thread through `SMTP_*`; nothing is sent
    without SMTP or under TESTING. `mails_for()` builds the messages (tested).
  - **Mail servers:** `notify.smtp_servers()` tries `SMTP_*` then `SMTP_FALLBACK_*` (HOST, PORT —
    465 = SSL, USER, PASSWORD (else `SMTP_PASSWORD`), FROM); `notify.deliver_mail()` is used by
    connectors and queries. Values live only in the server `.env`.
  - **Departments filter:** the form sent an empty place as "None" (no departments matched); fixed,
    and "None" is read as empty. Schools offered follow the place/campus; "Show N in all places".
  - **docs/BoS-Portal-Links.docx:** one page, the portal address and 3 links (User Guidelines `/help`,
    User Manual PDF, Intro walkthrough video `/static/video/walkthrough-intro.mp4`).
- **Admin: Analysis › By day; Overview School filter + Edit as Office; JAIN Online login** (Dec 2026).
  - **By day:** Analysis has a month calendar (`#by-day`); click a date for every active department
    and what it filled that day (from `notifications`: saved / submitted / uploaded, stage,
    programme, time, person), workers first; "Only who worked" hides the rest. `admin._month_activity()`
    is shared with the Calendar page; `admin.day_by_department()` builds the rows.
  - **Overview › Departments:** a School select (blank school = "No school", value `-`; kept in
    `?school=`) and an **Edit as Office** button per row (POST to `department_act`).
  - **JAIN Online:** Departments › "Create JAIN Online login" (`POST /admin/departments/jain-online`,
    `admin.jain_online`) makes department `JOL` ("JAIN Online", campus "JAIN Online", no faculty or
    school, `online: True`, `programmes_master: []`, credit rule `ugc`) with login `JAIN_online` and
    shows the slip. The Office sets its UGC rule on its Edit page; it adds its own programmes in
    Department Information. `prefill_for` fills its required School as "JAIN Online".
    "JAIN Online" was added to `CAMPUSES`. Tests: `tests/test_admin_day_school_online.py`.
- **Law UG = 10 semesters; Law and Allied Healthcare: no top DSE; Batch typed** (Dec 2026).
  - **Law UG:**
    - `schema.LAW_UG = "UG - 5 Year"` (in `DEGREE_LEVELS`; `degree_years` 5; tag "5 Years").
    - `is_law_ug(programme)` matches "Bachelor of Laws" / "LL.B." in the name, or the codes
      BALLBH, BBALLB and LLBHON.
    - `programmes_of` sets the degree. `with_semesters(stage, 10)` widens every semester
      column (dept page, validation and an earlier batch's list).
    - The Settings semester boxes go 1–10; Word roman numerals go to X.
  - **Law and Allied Healthcare:** `no_top_dse(dept)` matches "law" or "allied health" in the
    department or school name.
    - `_department_track_mode` gives them "flow_plain": no Tracks and Sub-tracks, whatever
      Track based rules says.
    - `without_top_dse` hides the DSE streams box. The pop-up still adds each stream to it.
  - **Batch:** Programme details › Batch is now a text box (prefill "2026-2029", full years).
    - `schema.normalise_batch(text, years)` on save (`dept._pin_frozen`): "23-24" becomes
      "2023-2024", a year alone runs the degree's years, and anything unreadable is kept as
      typed.
    - stage.js `batchYears` lets in only digits and "-", and normalises the box on blur.
- **No UGC "with track": every programme has Tracks and Sub-tracks** (Dec 2026).
  - This reverses the BCA-only rule below, for No UGC only: `schema.NO_TRACK_MODE` is now
    `{"ugc_tracks": "ugc"}`, so `track_mode` keeps "flow" for any programme.
  - UGC "with track" stays BCA only; BCA is unchanged.
  - `workflow.basket_courses(curriculum, programme, department)` counts a basket when
    `has_tracks(department, programme)`. `course_fill_source` and `dept.py` pass the
    department.
  - Admin › Track based rules wording updated.
- **A bucket's courses reach the Syllabus and Course Revision** (Dec 2026).
  - `workflow.slot_courses(rows, minors)`: each coded pop-up course whose bucket row (by
    `slot_id`) is still in the list, labelled "Minor 1 · Data Science".
  - `course_fill_source` adds them, with the bucket row's semester, L-T-P-E, hours and marks.
    The Syllabus "fill in all", `revision_fill_source` and `previous_courses` follow from it.
  - `dept.py` `course_map` files them under the bucket row's semester and group.
  - An earlier batch (Sem 3–4): stage.js `batchCourses()` / `liveMap()` add them
    (`batchSlotCourses`).
- **Earlier batches in semester order; the Sem 3–4 batch has the Minor buckets** (Dec 2026).
  - **Order:** `workflow.batches()["existing"]` is sorted by the first chosen semester (a
    batch with none first), then year: 2025–2026 Sem 3–4 before 2024–2025 Sem 5–6 in the
    tabs, side menu and ZIP. The Course Revision's "latest first" sorts by year itself.
  - **Buckets:** `schema.with_batch_slots(stage, mode)` gives an earlier batch whose
    semesters start at or below 4 (`batch_has_slots`) the current batch's slot rows:
    - UG (mode "ugc"): a "Minor Stream" row becomes Minor 1, 2 … with its → Courses pop-up;
      a PG programme (mode "pg"): its Specialisation Elective rows.
    - The courses go in a `minors` section after `batch_courses`, "… — Annexure I · Batch of …".
    - `slots["from"] = "batch_courses"`; stage.js (`SLOT_FROM`) and `r_slot_courses`
      (`ctx["slot_from"]`) read the slot rows from it.
    - Not for a BCA programme (it has Tracks and Sub-tracks) or the Sem 5–6 batch.
  - **Word:** the batch's Curriculum adds the Annexure I table when it has slot courses.
- **A PG programme's earlier batches fit its semesters** (Dec 2026).
  - **The rule:** `workflow.programme_batches(programme)` is the batches of Admin › Settings,
    per programme:
    - A PG programme (last semester 4; 2 for PG 1 Year or PG Diploma, `programme_semesters`)
      leaves out a batch asked only for later semesters. On the live site that is
      2024–2025 · Sem 5–6.
    - It keeps a batch's semesters up to its last one.
    - A batch asked for the whole syllabus (no semesters) stays.
  - **Where it applies:** `parts_for(stage, s, programme)`, `batch_semesters(key, s,
    programme)` and every per-programme list:
    - the side menu, tabs, hub, steps, review and report groups;
    - Office progress, autofill, the ZIP and validation.
  - **The batch's page:** it is a 404 for a programme that does not have that batch.
  - **Saved data:** a hidden batch's data stays in the database, unused.
- **PG: six categories, Specialisation Elective buckets, no Fee** (Dec 2026).
  - **Categories:** Generic Elective is gone; a PG course is one of six (`PG_CATEGORIES`):
    Generic Core, Specialisation Core, Specialisation Elective, Open Elective,
    Research / Thesis / Project / Patent, Mandatory Non-Credit. A row saved as Generic
    Elective (or DSE, Minor, GEC, PEC, or any other "elective") reads as Specialisation
    Elective (`PG_ELECTIVE`). The Word file's category table has the five credit columns.
  - **Specialisation Elective is a bucket, as a DSE row is:** `slot_kind("pg")`, applied by
    `for_level` through `with_slots(s, "pg")` and `_pg_elective_list`. Choosing it makes the row
    "Specialisation Elective 1, 2 …" with a → Courses pop-up (a course for each stream).
    - Each course's stream is typed in the pop-up. `details.minor_streams` keeps them but is
      hidden: Programme details does not ask for them.
    - The courses are kept in `minors`, each with its `slot_id`, and listed in
      "Specialisation Electives — Annexure I".
    - Validation (`r_slot_courses`) uses the stage's own slot mode (`ctx["slot_mode"]`).
    - The Word file (`_pg_curriculum_docx`) adds a plain annexure page after the SUMMARY.
    - The report and the export title it "Specialisation Electives — Annexure I".
    - `category_groups` drops a PG `minors` row with no `slot_id`: an older autofill wrote
      those before PG had this annexure.
    - "Fill from Drive" (`autofill._pg_courses` / `_minors`) makes each semester's elective
      a bucket with a course for each sample stream.
  - **Slot rows with a course of their own:** a pack's elective with a course code has no
    pop-up, so `r_slot_courses` no longer asks for its courses (UG DSE / Minor too).
  - **No Fee:** the PG profile is 1–12, numbered as UG's (Assessment 10, Passing 11,
    Award 12); `PG_REGULATIONS` has no fee.
  - **"Specialisation":** the field is labelled without "(Major)" for every programme
    (`plain_specialisation`, the test department's version, is gone).
- **Tracks and Sub-tracks are for BCA programmes only** (Dec 2026).
  - **The rule:** `schema.is_bca(programme)` decides, by a code starting with BCA or a name
    "Bachelor of Computer Applications" / "BCA …". `track_mode(dept, programme)` and
    `has_tracks(dept, programme)` take the programme. In a department "with track", any
    other programme files as the same rule with no track (`NO_TRACK_MODE`):
    - UGC with track → Minor 1, 2 … with the Minors annexure
    - Non-UGC with track → DSE 1, 2 … with the DSE annexure

    Called without a programme, it is still the department's own mode, as Admin › Track
    based rules shows it; that page now says the tracks are for BCA only.
  - **Earlier batches:** a BCA programme has its tracks in every earlier batch too
    (`with_batch_tracks`). It adds a box "Tracks and Sub-tracks — Batch of …" holding the
    tree, and the annexure "DSE Tracks / Minor Tracks — Tracks and Sub-tracks · Annexure I ·
    Batch of …". The annexure is checked by the page, by validation and in the batch's
    Word document (`batch_curriculum_docx`).
  - **No Programme details or Minors in an earlier batch:** an earlier batch is just its
    Curriculum, Syllabus and Course Revision (`_batch_part`). The "Programme details — Batch
    of …" box (Specialisation (Major), Minors) and the Minors annexure are gone from every
    programme, as are their autofill and their lines in the batch's Word document. A
    specialisation or minors an older draft saved stay in the database, unused.
  - **Saved baskets of other programmes:** a basket another programme saved before is no
    longer shown, and its courses no longer count (`workflow.basket_courses(curriculum,
    programme)`).
  - **Also fixed:** a PG earlier batch's Word document uses the PG Course Matrix summary.
- **PG programmes follow the PG Course Matrix** (Dec 2026). This reverses `1640078`, for PG only.
  - **Categories:** a PG course's category is one of the template's seven and nothing else
    (`schema.PG_CATEGORIES`, labels in `PG_CATEGORY_LABELS`): Generic Core, Generic Elective,
    Specialisation Core, Specialisation Elective, Open Elective,
    Research / Thesis / Project / Patent, Mandatory Non-Credit. (Generic Elective was later
    removed: see "PG: six categories" above.)
  - **Where the list applies:** `for_level` sets it on the Curriculum's structure and on an
    earlier batch's course list.
  - **Older saved rows:** `course_category(..., pg=True)`, used through `category_groups` for
    PG, reads a row saved under a UG word as the nearest PG one:
    - Major / AEC / SEC / VAC → Generic Core
    - DSE / Minor → Generic Elective
    - Multidisciplinary → Open Elective
    - Research Project / Internship → Research …
    - 0 credits → Mandatory Non-Credit
  - **UG and No-UGC** are unchanged.
  - **On the page:** the summary table has the template's columns: the six credit
    categories, then Mandatory Non-Credit (a count of courses), then TOTAL CREDITS. A
    Mandatory Non-Credit course's worked-out credits are 0, and validation requires 0.
  - **Word document** (`_pg_curriculum_docx`), in the template's order:
    1. heading, profile 1–13 and the credits-by-category table;
    2. heading, then a table per semester, headed "Term End Examination Marks", with a bold
       "SEMESTER I" row;
    3. heading, "SUMMARY", then the credits-by-assessment table.

    The tables are plain with bold heads, as in the template.
- **The BOS mascot, one loader, and the Replicate animation** (Dec 2026):
  - **New Bo.** The navy-and-gold chat-bubble mascot replaces the orange folder in the portal
    and keeps the name Bo. `bo.js` keeps its API (`make`, `talk`, `quiet`, `wave`, `hop`,
    `say`) and draws her from `app/static/img/bo/` (`bo-jump.webp` 9 frames, `bo-still`,
    `bo-face`). Those are made by `tools/make_bo_assets.py` from `tools/brand/bo-jump.gif`.
    Her pictures are see-through (cut out of the GIF's navy ground with a watershed, a soft
    edge and only a light floor shadow kept), so she stands on any background with no tile.
    The loader, the Replicate stage, the pen's bar and the ready card are white, in the
    portal's colours (dark rules in `bos.css` for the dark theme).
  - **BOS logo.** `tools/make_bos_logo.py` makes `img/bos-logo.svg`, `bos-mark.svg` and the
    partials `_bos_logo.html` / `_bos_mark.html`. It is used on the sign-in page and the
    loader only; the menu keeps the JAIN logo.
  - **One loader** (`static/js/bos-loader.js`, `window.BOS`, styles in `static/css/bos.css`).
    `bos.css` is not run through make_dark_css; it carries its own dark rules.
    - `BOS.loader.show(msg)` → `{update, done, fail}`: the white stage, with Try again / Close
      on fail.
    - `BOS.busy(button, msg)`: dots on a button.
    - `BOS.go(url, msg)`: go to a page from code, with the stage at once.
    - Page changes show the stage only when the next page is slow (350 ms). It is carried
      onto the new page from its first paint (sessionStorage `bos.nav`, `html.bos-arriving`).
      When stage.js saves before following a link, the stage waits for the real
      `beforeunload`.
    - There are no spinners left. The old grey page skeleton, the React skill-mapping loader
      (`frontend/`, `static/dist/skill-loader.*`) and LoaderOne are gone; the skill-mapping
      extraction shows Bo hopping.
  - **Replicate animation** (`static/js/replicate-anim.js`, `window.BosReplicate`, used by
    `replicate.js`): Bo turns into a pen and writes the copy into the REAL form.
    1. Bo hops: "Preparing…", lasting exactly as long as the save and the copy.
    2. The copy is read back (`pageData()`) and put in the form (`window.__stageLoad(d)`).
       The part to be written is blanked in the page only (`state` and the autosave are
       untouched); the stage fades and Bo, on a gold pen, writes it back:
       - Curriculum: section by section (`write()`). Boxes type in, table rows appear one by
         one, a ✓ by each heading; about 20 s.
       - Syllabus: course after course (`writeCourses()`, via `window.__openSheet`). The
         first course goes at a brisk pace (about 7 s), the rest fast (about 3.5 s each).
       - A white bar at the foot: "Writing …" / "Course 4 of 39 · CODE Title", a progress
         line, Finish now (Escape), and Skip this course / Finish all now.
       - The form is `inert` while writing; a `finally` (`restoreAll`) puts every box back,
         so the page always ends exactly as served. Undo takes the whole copy back off.
    3. The pen lifts; a ready card at the foot of the page: "Your … is ready!", time saved,
       ✕. The Curriculum's card asks "Do you want to add, edit or delete anything in the
       Curriculum?": "Yes, edit the Curriculum" (the card goes, the page scrolls to its top) or
       "No, go to the Syllabus →". The Syllabus's card has "Continue with CODE →". Preview and
       Download are small links under the buttons. No yellow on the card: the portal's navy
       button (`.bos-btn-primary`), a green tick, a grey edge.
    - Preview and Download are the routes `/department/programme/<code>/<c|s>/view` and
      `/<c|s>.docx`, for the department's own programme only.
    - A fault gives "That didn't work", with the server's words and Try again.
    - kept / locked / nothing gives a kind heading with only Close.
    - Reduced motion: no hopping and no pen; the form is filled at once and the card shows.
      The `?replicated=` reload stays as the fallback.
  - **Sign out asks first** ("Are you sure you want to sign out?").
  - **Undo / Redo** on the form pages (stage.js):
    - two arrow buttons in the top bar (`.bos-undo` inside `.erp-right`, greyed out while there
      is nothing to undo or redo), plus Ctrl/Cmd+Z and Ctrl+Y / Ctrl+Shift+Z outside text boxes;
    - snapshots after 600 ms of quiet, keeping 50;
    - an undo is saved like any edit.
  - The Help video and manual were made again with the new Bo and Sonia's voice; the old
    folder Bo (`img/bo.svg`) is deleted.
- **Department Information:** "Students in the higher semester" (was "…final semester"; the
  field's key `students_final_semester` stays, so saved data is unchanged).
- **Course revision:** only "Less than 30%" or "Greater than 30%". "New course" is gone: a
  course with no previous version types it by hand; a new course that is not revised is set to
  "Revision: No" in the Programme structure (`not_revised_codes`), and is not asked. A course
  saved as "new" before is asked again (stage.js clears it on load).
- **What's new** (`app/news.py`, `templates/_news.html`, `static/js/news.js`):
  "Replicate from another programme" told to every department login, 11–25 Dec
  2026 (Indian dates). A pop-up with Bo (Skip for now / See how it works →, a
  4-step brief, a link to Help section 6) opens on up to 5 visits — a visit is
  signing in, or the first page on a new day — and stops once How it works is
  opened. A ✨ New icon beside the bell opens it any time (red dot until read).
  Not for the Office, nor while acting; never over who / terms / intro. Kept on
  `users.news.<id>` = {shown, last, visit, read, read_at}; `POST
  /department/news/<id>` with `{"do": "shown"|"read"}`. For a new announcement,
  change `NEWS` (a new `id`, dates, times) and the words in `_news.html`.
  After the end date it all goes by itself.
- **Admin → Departments → click a name**: department page with details, an
  academic-year picker (`?year=` — admin `_year()` honours it), programme list
  for that year with Add / Edit / Remove / Put back / Open
  (`admin.department_programme_save`, `department_programme_run`).
- **Edit as the Office** (`admin.department_act`, `admin.act_stop`): sets
  `session["act_as"] = {dept_code, year}`; the department's own pages then
  work for the admin (`auth.acting()`, `auth.page_user()`), any stage is
  editable, a submitted stage stays submitted, saves are recorded as
  "<admin> (Office of Academic Affairs)", an orange bar offers Back to admin.
- **CA + ESE**: TEE renamed ESE (End Semester Examination); both typed (no
  auto-fill); a pop-up when CA + ESE ≠ 100 once the pair is left; server rule
  `marks_add_up` refuses it on submit.
- **PO/PSO**: × on every item (first included); later ones move up and every
  course's mapping/articulation keys move with them (`workflow.follow_outcomes`).
- **Help page** for departments: walkthrough video (12 sections, clickable,
  Bo's voice) + user manual PDF in `app/static/help/`.
- PDF keyword check + "Train keywords" from a department's file; optional
  uploads set by the Office; view-only "See your submission" for departments;
  syllabus sheet in the university layout; PO/PSO from the Curriculum drive the
  syllabus mapping columns; UG degree worked out from the structure; earlier
  batches; programme reports; Overview › Faculties; Team & access; PWA; dark mode.

## 7. Help video and manual

`python3 tools/help_media.py --voice` records the walkthrough with Playwright on
a local devserver (`tools/devserver.py --fake-ai`, so "Extract skill mapping"
answers from keywords, with no key) and builds `app/static/help/`
(walkthrough.mp4, chapters.json, captions.vtt, poster.jpg, manual.pdf).
Sections 1–5 and 9–12 use the demo department (`/admin/demo-department`,
`/department/demo/fill-all`); 6–8 (Replicate, Syllabus, Skill mapping and
course revision) use the test login: BCACOM replicated from its test
programme TDEMOBCA. `--only 8` records one section to try a change; `--redo 12` records it again and
remakes the video and manual with the other sections of the last full run (same `HELP_WORK` folder).
Needs Playwright + Chromium and ffmpeg (a developer machine, not the server). Each recording login
has the "What's new" pop-up marked read first (`news_read()`), so it never covers the video; the
recorder's overlay lifts the Replicate pen's bar and card above the captions.

The voice uses edge-tts (`pip install edge-tts`; it reaches
`speech.platform.bing.com`). Without that host: on the **server**
`./venv/bin/pip install edge-tts && HELP_WORK=/tmp/help_work ./venv/bin/python tools/help_media.py --voice-clips`
→ `app/static/help/voice-clips.zip` → download it → on the dev machine
`python3 tools/help_media.py --use-clips voice-clips.zip` → commit the media.
"BoS" is spoken as the letters "B O S" (`_speech()`), captions keep "BoS".

**Bo, the guide.** The BOS mascot, a navy-and-gold speech bubble (`app/static/js/bo.js`, pictures
in `app/static/img/bo/*.webp`); the old orange folder Bo with a bow is gone everywhere: `Bo.make`,
`Bo.talk` (mouth), `Bo.wave`, `Bo.hop`, `Bo.say` (words type in). The voice is edge-tts
`en-GB-SoniaNeural` (`VOICE` in help_media.py), a calm, professional British woman's voice, like a
professor, used in two places only:
- the Help video: she says hi on the first card ("Hi! I'm Bo…", `start.hi`), sits beside each
  caption with her mouth moving, and says bye on the last card (`end.bye`);
- the workflow page (`/workflow`): her lines are in `app/static/workflow/lines.js`, her clips in
  `app/static/workflow/voice/` with `voice.json` (line → clip, and the words it was made from — a
  clip whose words no longer match is not played). After changing a line:
  `python3 tools/help_media.py --workflow-voice` (only the changed lines are made again).
  The page has three scenes (Curriculum: replicate or fill it yourself; Syllabus: replicate all;
  Skill mapping & revision) and a 🔊 Sound button (M), remembered in the browser.
  Her clips are levelled to −16 LUFS with a quarter-second of quiet before the words (speakers and
  Bluetooth headsets wake late), and played on ONE audio element, started on the first tap or key
  (Safari and iPhone/iPad play sound only on an element a tap has started) and fed clips loaded
  ahead as blobs; a line that cannot start within 3 s goes on as a bubble. Don't go back to a
  `new Audio()` per line: on Safari and iPhone most lines would be silent.
Inside the portal Bo is silent (the replicate guide, the big screens, the Pre-BoS upload):
no voice there, by request — `test_the_pages_carry_the_steps_and_the_bands_with_no_voice`.

## 8. Tests

```
pip install -r requirements.txt mongomock pytest
python3 -m pytest -q          # ~250 tests, about 8 minutes
```

Browser checks: run `tools/devserver.py 5000 --fake-ai`, sign in as the admin
from `.env` (or config defaults), then either POST `/admin/demo-department`,
sign in as the demo login it prints and POST `/department/demo/fill-all`; or
Departments › "Create the test login", sign in as it, and replicate a
programme (e.g. BCACOM) from its test programme TDEMOBCA — the Syllabus then
has the skill mapping (Extract → check → acknowledge) and the course revision.

## 9. Conventions

- Every new admin endpoint: add it to `access.ENDPOINTS` (or it is Full-admin only).
- Change a form → change `schema.py` (and `validation.py` rules); stage.js
  renders from it. Keep labels short and plain.
- After CSS changes: `python3 tools/make_dark_css.py`.
- Commit messages: a short title, then bullets saying what the user sees.
- Don't remove or skip tests to get green.
