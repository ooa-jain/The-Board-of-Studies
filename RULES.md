# Rules — mistakes found, and how not to repeat them

Read this before changing anything. When a mistake is found and fixed, add it here in the same change:
what went wrong, the rule, and the test that guards it. Never put passwords, keys, email addresses or
share links in this file.

## 1. Course categories and batches

**1.1 Every FET batch has the same category list.**
- What went wrong: in Engineering (FET) the current batch had CC, PCC, BSC, ESC, DSE …, but the earlier batches
  still had Major, Minor, Multi-Disciplinary.
- Rule: an earlier batch takes its list from the current batch (`batch_flow_stage` in `app/schema.py`). Never type
  the list a second time. A change to the current batch must be checked on every earlier batch.
- Test: `test_fet_batches.py::test_every_fet_batch_offers_the_current_batch_s_categories`

**1.2 Never change what a department saved.**
- What went wrong: a course saved as PCC or BSC in an earlier batch became Major when the page was opened or checked.
- Rule: whatever reads categories (page, check, submit, Word file, report) must be told the department's rule
  (`flow=`). Test the save by opening, checking, submitting and downloading.
- Test: `test_fet_batches.py::test_a_category_saved_on_a_fet_batch_stays_as_chosen`

**1.3 This is for FET only.**
- Rule: Law, Allied Healthcare and Design keep the old list in their earlier batches, as the Office chose
  (December 2026). PG programmes and FET departments set to the UGC rule are not changed either. `batch_flow` is the
  one place that decides it.
- Test: `test_fet_batches.py::test_other_departments_earlier_batches_are_as_they_were`

**1.4 Earlier batches have elective buckets too.**
- What went wrong: Minor buckets were added to the current batch only.
- Rule: a new feature in the Curriculum must be checked on the earlier batches.
- Test: `test_earlier_batches.py::test_the_earlier_batch_of_semesters_3_and_4_has_the_minor_buckets`

**1.5 When a batch year changes, its data must move with it, by semester.**
- What could go wrong: an earlier batch is kept under its year (`prog_syllabus_b2025`). Changing only the year in Settings
  shows Semester 3–4 courses as Semester 5–6 and leaves the new year empty.
- Rule: the batches are 2027–28 (current), 2026–27 (Sem 3–4), 2025–26 (Sem 5–6) and, for FET only, 2024–25 (Sem 7–8).
  To change them again, move the data first, as `app/batch_shift.py` does: a copy kept, once only, Settings last. Course
  codes and years typed by a department are never changed.
- Test: `test_batch_shift.py::test_every_box_is_under_its_new_year_and_unchanged`
- Test: `test_batch_shift.py::test_the_batches_and_semesters_of_each_department`

**1.6 A page left open must not save into the wrong batch.**
- Rule: a new save address for a batch goes in `_WRITES` in `app/dept.py`.
- Test: `test_batch_shift.py::test_a_page_left_open_cannot_save_into_another_batch`

## 2. FET programmes

**2.1 A B.Tech is always 4 years.**
- What went wrong: it showed as 3 years when only semesters 1 to 6 were filled.
- Test: `test_fet_name.py::test_a_btech_is_always_four_years`

**2.2 No "Honours with Research" in FET.** Other faculties keep it.
- What went wrong: it was removed from the name, but stayed in the grey text of box 9 (Course & specialisation). When a
  word is removed, look for it in every box, the grey text too.
- Test: `test_fet_name.py::test_fet_name_has_no_honours_with_research`
- Test: `test_fet_name.py::test_the_grey_text_of_the_degree_box_has_no_tag_in_fet`
- It also stayed on the Office's department page. Test: `test_fet_name.py::test_the_office_s_department_page_has_no_tag_in_fet`

**2.3 Programme names come from the University's present list.**
- What went wrong: ECE's VLSI programme had its old name.
- Test: `test_fet_name.py::test_ece_catalogue_names_vlsi_technology`

**2.4 FET fills semesters 1 to 10, whatever is set for Honours.**
- What went wrong: "No Honours" (Rules & UGC) stopped the semester list of a B.Tech at 6.
- Rule: `honours_on` and `semester_limit` in `app/schema.py` decide it, for the page and the check. M.Tech stays at 4.
- Test: `test_fet_name.py::test_fet_offers_ten_semesters_even_with_no_honours`

## 3. Analysis report, share link and PDF

**3.1 No total number of departments, on the page or in the PDF.** Show percentages.
- What went wrong: it was removed from the page but stayed in the PDF. Check both every time.
- Test: `test_analysis_share.py::test_the_total_number_of_departments_is_not_on_the_report`

**3.2 Short findings and positive words.** Say "Yet to fill", never "nothing filed". Say "FET Campus" on the report.
- Test: `test_analysis_share.py::test_the_report_is_short_and_says_what_is_to_come`

**3.3 "And 12 more" must open the full list.**
- Test: `test_analysis_share.py::test_more_departments_yet_to_fill_open_as_a_list`

**3.4 Ask Bangalore, Kochi or both before sharing; a link shows only the place it was made for.**
- Test: `test_analysis_share.py::test_it_asks_which_place_before_sharing`
- Test: `test_analysis_share.py::test_a_link_for_kochi_keeps_to_kochi`

**3.5 A download must not leave the loading screen on.** Put `data-no-loader` on the link.
- Test: `test_analysis_share.py::test_every_analysis_download_leaves_the_loading_screen_off`

**3.6 Look at the PDF and the phone view.** Words were cut in the middle in PDF headings, and phone tables had no
headings (every cell needs `data-label`). Check by eye.

**3.7 Leave out blank groups.** A department with no campus once made the finding "— trails at 0%".

## 4. Queries and mail

**4.1 When mail fails, say why, without showing any password.**
- What went wrong: mails were not going and nobody could see the reason (the mailbox password was refused).
- Test: `test_queries.py::test_the_test_mail_says_what_the_server_answered`
- Test: `test_queries.py::test_the_mail_box_names_what_is_missing_without_values`

**4.2 A mail link to the query page must stop when it is old, forged or its address is removed.**
- Test: `test_queries.py::test_a_desk_link_stops_when_forged_old_or_removed`

**4.3 Incomplete mail speaks only of what is submitted and really left.**
- Rule: `gaps` in `app/incomplete.py` decides it, for every batch. A programme with no tracks (PG, Law, Allied Healthcare,
  Design, UGC without track) and a batch before Semester 5 are never asked for a track. A mail never opens or changes a
  submitted page, and goes only to the addresses ticked. The Password column of the mailing list is never read.
- Test: `test_incomplete_mail.py::test_a_programme_with_no_tracks_is_never_asked_for_one`
- Test: `test_incomplete_mail.py::test_earlier_batches_are_looked_at_and_one_before_semester_5_has_no_track`
- Test: `test_incomplete_mail.py::test_only_the_ticked_addresses_get_it`
- Test: `test_incomplete_mail.py::test_the_list_keeps_addresses_and_never_a_password`

## 5. Skill mapping

**5.1 A feature is for every department, programme and batch, not the Test login alone.**
- What went wrong: skill mapping worked only for the Test login, and only on the current batch.
- Rule: `has_skill_mapping` in `app/schema.py` decides it (every Syllabus). Check UG, PG and each earlier batch.
- Test: `test_skills.py::test_every_department_programme_and_batch_has_the_skill_mapping`

**5.2 What the page calls needed must also be checked on the server.**
- What went wrong: a Syllabus could be submitted without its skill mapping.
- Rule: `skill_gaps` in `app/skills.py` and `skillMapped` in `stage.js` are the same rule; change both together.
- Test: `test_skill_mandatory.py::test_submit_needs_it_in_every_batch`

**5.3 A new rule must not undo what is already submitted.** Ask the department to add it, without using "Edit again".
- Test: `test_skill_mandatory.py::test_a_submitted_syllabus_stays_and_asks_for_it`

## 6. The test login and new departments

**6.1 Copy department brings the department's pages, not only its programme list.**
- What went wrong: with the test login copying a department on UGC with track and No Honours, its Curriculum opened
  empty, while the department's own page in the admin showed its courses. Only the programme list and school were
  copied, and the test login's old Department Information kept its old programmes.
- Rule: `copy_test_pages` in `app/admin.py` copies Department Information and every programme page (current and
  earlier batches) as drafts, without uploads; the test programme stays. The real department is only read.
- Test: `test_test_login.py::test_the_test_login_shows_the_copied_department_s_pages_as_they_are`
- Test: `test_test_login.py::test_copying_another_department_replaces_the_test_login_s_pages`

**6.2 A department added to the master list must also reach the live portal.**
- What could go wrong: `seed.py` is run by hand, so a new department stays in the code only. And made at every start, it
  would come back after the Office removes it.
- Rule: add its code to `ADDED_DEPTS` in `app/db.py`, its login name to `usernames.json`, its programmes to
  `programmes.json`. It is made once, with a login. Never write its password anywhere.
- Test: `test_interior_design.py::test_a_live_portal_gets_the_login_once`
- Test: `test_interior_design.py::test_removed_by_the_office_it_does_not_come_back`

## 7. Law

**7.1 Law has its own Curriculum; no other department gets it.** `is_law` and `applies` in `app/law.py` are the one
place that decides it. It is for the current batch, LL.M. and LL.B. Allied Healthcare is not Law. The LL.M.'s earlier batches
keep their old form; only Optional and Honours (7.6) are added to them. The LL.B.s' follow 7.8.
- Test: `test_law_matrix.py::test_other_departments_are_as_they_were`
- Test: `test_law_matrix.py::test_law_s_earlier_batches_do_not_change`

**7.2 The DSE is the Honours specialisation and is optional.** Never make it needed for submitting. An LL.B. shows it only
where the department has used it (7.8).
- Test: `test_law_matrix.py::test_the_honours_specialisation_may_stay_empty`

**7.3 CA and ESE in Law are any number, or empty.** They need not make 100. Other departments keep the 100 rule.
- Test: `test_law_matrix.py::test_marks_are_any_number_or_none`

**7.4 No Credit and SEC must stay as chosen.**
- What could go wrong: read without `law=`, a saved No Credit or SEC turns into a Core course.
- Rule: whatever reads Law's categories passes `law=` (as `flow=` in 1.2).
- Test: `test_law_matrix.py::test_no_credit_stays_and_adds_nothing`
- Test: `test_law_matrix.py::test_the_filled_llm_submits_and_keeps_what_was_saved`

**7.5 No Hrs / Week, Hrs / Sem or Check columns in Law, and no notional hours.** The Office took them out (December 2026).
- Rule: a column taken out goes from the page, the report, Word and Excel together.
- Test: `test_law_matrix.py::test_no_hours_or_check_columns_anywhere`

**7.6 Optional and Honours are in every Law programme and every batch, and may stay empty.**
- What went wrong: the form had the DSE only, so Optional 1 and Honours 1 could not be entered.
- What could go wrong: read without `law=`, a saved Optional or Honours turns into a Core course.
- Rule: whatever reads an earlier batch of Law passes `law="earlier"` (these two alone are kept); the current batch passes
  `law=True`. A row's credits count once, and L-T-P-E, credits and marks are the row's.
- Test: `test_law_matrix.py::test_every_law_programme_and_batch_has_optional_and_honours`
- Test: `test_law_matrix.py::test_optional_and_honours_stay_as_chosen_and_count_once`
- Test: `test_law_matrix.py::test_an_earlier_batch_keeps_optional_and_honours`
- Test: `test_law_matrix.py::test_optional_and_honours_may_stay_empty`

**7.7 Filling in the LL.M. sheet never fills a PO, never changes what Law typed, and is done once.**
- What went wrong: the button filled the PO wording and the H / M / L mapping, which are for the department to decide.
- What could go wrong: details put in from outside stop the page's own defaults: the page sets Degree / Duration only when
  the details are empty, so a filled Curriculum could not be submitted.
- Rule: `fill_curriculum` in `app/law.py` (once, as the portal starts) and `lawFill` in `stage.js` (the button) are the same
  rule; change both together. A submitted Curriculum is never touched. Once a programme is filled, a course Law takes out
  does not come back.
- Test: `test_law_matrix.py::test_each_llm_has_the_sheet_s_courses_and_no_po`
- Test: `test_law_matrix.py::test_a_filled_page_opens_with_the_same_details_as_an_empty_one`
- Test: `test_law_matrix.py::test_what_law_typed_stays_and_nothing_comes_twice`
- Test: `test_law_matrix.py::test_it_is_done_once_and_a_course_taken_out_stays_out`
- Test: `test_law_matrix.py::test_filling_leaves_submitted_pages_other_llbs_and_other_departments`

**7.8 The LL.B.s (B.A. LL.B., B.B.A. LL.B., LL.B.) follow the B.A. LL.B. Course Matrix, in every batch.**
- What went wrong: the LL.M. sheet's structure (DSE, specialisations) was given to the UG programmes too.
- Rule: `ug_structure` in `app/law.py` decides the columns and the categories (Core (Law), Core (BA) or Core (BBA), AEC, SEC,
  Internship, Clinical, Optional, Honours, No Credit), for the page and the check. An old category, a DSE or a Minor is offered only
  where a row was saved with it.
- Test: `test_law_matrix.py::test_every_llb_and_batch_has_the_sheet_s_structure`
- Test: `test_law_matrix.py::test_what_an_llb_saved_before_stays`
- What could go wrong: read without `law=`, a saved Core (BA) turns into Core (Law); a Non Credit course typed as SEC adds
  credits; a list sent to the page as a dict comes out in alphabetical order.
- Rule: a course carries no credits by its category or by its Course type: `no_credit` in `app/law.py` and `lawNoCredit` in
  `stage.js`; change both together.
- Test: `test_law_matrix.py::test_core_ba_course_type_and_stream_stay_as_chosen`
- Test: `test_law_matrix.py::test_clinical_stays_as_chosen_and_counts`
- What could go wrong: with Law on a UGC rule, or on No Honours, in the Office's rules, an LL.B. opens the ordinary form:
  no Optional, no Clinical, no filled courses.
- Rule: `is_flow` and `track_mode` in `app/schema.py` are always No UGC for the Department of Law; whatever reads the
  department for them reads `dept_name` too.
- Test: `test_law_matrix.py::test_the_llb_form_shows_whatever_the_office_s_rule`

**7.9 The B.A. LL.B. sheet's courses are filled as 7.7: once, a batch at a time, no PO, what Law typed stays.**
- Rule: `fill_curriculum_ug` and `lawFillUg` are the same rule. An earlier batch gets only its own semesters. One title may be
  two courses (Mind Management, Semesters 1 and 2): `twice` tells them apart by semester.
- Test: `test_law_matrix.py::test_the_credits_are_the_sheet_s_credit_summary`
- Test: `test_law_matrix.py::test_each_earlier_batch_has_its_own_semesters`
- Test: `test_law_matrix.py::test_what_the_llb_typed_stays_and_nothing_comes_twice`

## 8. School of Sciences

**8.1 It has its own UG Curriculum; no other department gets it.** `applies` in `app/sos.py` is the one place that decides
it. PG programmes, Allied Healthcare and Sciences, and a department set to No UGC keep their form.
- Test: `test_sos.py::test_nobody_else_gets_it`

**8.2 Tracks and streams are for the current batch only, and are optional for submitting.** The pop-ups (Major (DSE),
SEC (TD/PCL), Multi-Disciplinary) are for every batch.
- Test: `test_sos.py::test_tracks_are_for_the_current_batch_only`
- Test: `test_sos.py::test_every_batch_of_a_sciences_ug_programme_has_the_pop_ups`
- Test: `test_sos.py::test_submitting_does_not_ask_for_a_track`

**8.3 Major (DSE) and SEC (TD/PCL) must stay as chosen.**
- What could go wrong: read without `sos=`, a saved Major (DSE) turns into Major (Core).
- Rule: whatever reads these categories passes `sos=` (as `flow=` in 1.2 and `law=` in 7.4).
- Test: `test_sos.py::test_the_pop_up_categories_and_courses_stay_as_saved`

**8.4 The credits of a pop-up count once,** as a student takes one of its courses.
- Test: `test_sos.py::test_the_credits_count_once_as_major_and_skill`
- Rule: Credits, CA and ESE are the row's, never asked in a pop-up; each course has its own L-T-P-E (a Minor's too).
- Test: `test_sos.py::test_the_pop_ups_ask_no_credits_or_marks`
- Test: `test_sos.py::test_a_minor_course_has_its_own_ltpe`

**8.5 What was filled before stays where it was typed.** A Multi-Disciplinary course on its row, and a Minor without a track,
move only when the department asks.
- Test: `test_sos.py::test_a_course_typed_on_its_row_before_stays_there`
- Test: `test_sos.py::test_minors_named_before_the_tracks_are_kept`

**8.6 SEC (TD/PCL) has no credits and no marks in an odd semester.**
- What could go wrong: a new total or report reads the credits an old draft still holds, or the Syllabus of such a course asks
  for credits and cannot be submitted.
- Rule: `no_credit` in `app/sos.py` (`noCredit` in `stage.js`) decides it; change both together. What was typed is kept in
  `held` and comes back in an even semester. Whatever adds up credits from what is saved, without `category_groups`, asks
  `no_credit` first.
- Test: `test_sos.py::test_td_pcl_has_no_credits_in_an_odd_semester`
- Test: `test_sos.py::test_td_pcl_credits_are_counted_in_the_even_semester_alone`

## 9. Sample wording

**9.1 Wording a department puts in with Tab is its own text, and stays.**
- What went wrong: a box holding the University's wording word for word was emptied each time the page opened, so text
  added with Tab would have gone on the next visit.
- Rule: only item 12's old wording (from before it named the programme) is taken out. An empty box still means "use the
  University's wording". Tab fills a box only when its grey wording shows and it is empty; never a box whose grey text is
  an example of a name or a format (`tab_fill` or `prefill_text` says which can).
- Test: `test_tab_wording.py::test_the_wording_put_in_stays_as_the_department_s_own`
- Test: `test_tab_wording.py::test_the_wording_can_be_put_in_where_it_is_whole`

## 10. Secrets

- Passwords and keys live only in the server's `.env`. Never in the code, tests, documents, commits or chat.
- If one is shared by mistake, change it on the server.

## 11. Code

- `none` is a reserved word in Jinja: do not use it as a macro argument or a loop variable.
- A new admin page must be added to `access.ENDPOINTS`.
- When a script edits a file, look at `git diff --stat` after it: the script that edits `stage.js` once did nothing, and the
  server tests passed all the same. Open the page before saying it works.
- After a CSS change, run `python3 tools/make_dark_css.py`.
- Look at the indentation after adding lines inside an `if`: lines below can move into the wrong block.
- When words on a page change, change the tests that read them in the same commit.

## 12. Finishing a change

1. Run the nearest tests, then the full suite. Never skip or remove a test to make it pass.
2. Open the page in a browser as the person who uses it, on a computer and on a phone.
3. If a form changed, check: current batch, each earlier batch, UG, PG, FET, Law, Design, UGC.
4. Add a line to `docs/HANDOFF.md` §6, and any new mistake to this file.
5. Push to the working branch and to `main`, then give the deploy commands.
