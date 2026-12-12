#!/usr/bin/env python3
"""
The department's Help, made from the portal itself: a walkthrough video,
section by section, and the user manual (PDF).

    python tools/help_media.py              # captions, no voice
    python tools/help_media.py --voice      # with a spoken voice (edge-tts;
                                            # needs speech.platform.bing.com)
    python tools/help_media.py --only 3     # one section, to try a change
    python tools/help_media.py --voice-clips
        # only the spoken lines, zipped to app/static/help/voice-clips.zip
        # (needs edge-tts and the internet, nothing else — it runs on the
        # server; bring the zip back with --use-clips FILE, then --voice)

It runs the portal with an in-memory database (tools/devserver.py), makes the
demo department, fills it with sample data and records each section with
Playwright — a pointer to follow, a ring round what is clicked, a caption for
what is said and a title card per section. Out come, in app/static/help/:

    walkthrough.mp4   the sections in one video, with chapter marks
    chapters.json     each section's title and start (the Help page lists them)
    captions.vtt      what is said, as subtitles
    poster.jpg        the video's first picture
    manual.pdf        the user manual, with pictures taken along the way

Needs Playwright with Chromium and ffmpeg (both on a developer's machine, not
the server); --voice also needs `pip install edge-tts`.
"""

import argparse
import glob
import hashlib
import html
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "app" / "static" / "help"
WORK = Path(os.environ.get("HELP_WORK") or ROOT / "uploads" / "_help_work")
VIEW = {"width": 1280, "height": 720}
PORT = int(os.environ.get("HELP_PORT") or 5399)
B = f"http://127.0.0.1:{PORT}"
VOICE = "en-GB-SoniaNeural"           # Bo's voice: a calm, professional voice, like a professor (a stock edge-tts voice)
WF_RATE = "+0%"                       # her pace on the workflow page
WF_LEAD_MS = 250                      # silence before her first word in each workflow clip
WF = ROOT / "app" / "static" / "workflow"   # the workflow page: Bo's lines (lines.js) and her clips (voice/)

# ---------------------------------------------------------------------------
# what is said, section by section (the manual's words are further down)
# ---------------------------------------------------------------------------

SECTIONS = [
    {"key": "start", "title": "Signing in and your home page", "sub": "Sign in, say who you are, find your way"},
    {"key": "dept", "title": "Department Information", "sub": "Stage 1 · the programmes you run"},
    {"key": "prebos", "title": "Pre-BoS", "sub": "Stage 2 · signed DIAC, DPAC and minutes"},
    {"key": "bosdocs", "title": "BoS Documents", "sub": "Stage 3 · the meeting and its documents"},
    {"key": "curriculum", "title": "Curriculum", "sub": "Stage 4 · a programme's Curriculum"},
    {"key": "replicate", "title": "Replicate from another programme", "sub": "Its Curriculum and its courses, copied box by box"},
    {"key": "syllabus", "title": "Syllabus", "sub": "One sheet per course"},
    {"key": "revision", "title": "Skill mapping and course revision", "sub": "Extract, check, acknowledge — then less or greater than 30%"},
    {"key": "earlier", "title": "Earlier batches", "sub": "A Curriculum and a Syllabus for each earlier batch"},
    {"key": "submit", "title": "Checking and submitting", "sub": "Autosave, the checks, Submit"},
    {"key": "reports", "title": "Reports", "sub": "See your submission"},
    {"key": "more", "title": "Version history, password and help", "sub": ""},
]

SAY = {
    "start.hi": "Hi! I'm Bo, your guide to the BoS portal. Let me run you through it, section by section.",
    "start.intro": "Welcome to the Board of Studies portal of JAIN University. This walkthrough shows how a department "
                   "fills its record, stage by stage.",
    "start.signin": "Open the portal and sign in with the username and password the Office of Academic Affairs "
                    "issued to your department.",
    "start.who": "The first time on a computer, the portal asks who you are. Your name and e-mail go with every "
                 "change you save, so the Office knows who did what.",
    "start.terms": "The first time your department signs in, read the terms of use. Above all, keep your own "
                   "backup of every file and all the data you submit. Tick the box, and enter the portal.",
    "start.home": "Your home page shows the next step, with one button to continue where you left off.",
    "start.progress": "Below it, how many stages are done, and your submissions, programme by programme.",
    "start.side": "The menu on the left takes you to every stage: Department Information, Pre-BoS, BoS Documents "
                  "and Curriculum. A blue dot means in progress; green means submitted.",
    "start.tools": "Below the stages are Version History, Help, Query, Report a bug, and Review and submit.",

    "dept.open": "Stage one is Department Information. Your department's name, faculty, school and campus come "
                 "from the Office's records.",
    "dept.numbers": "Then give the number of faculty, the students in the first year, and the students in the "
                    "higher semester.",
    "dept.progs": "Open the list and tick the programmes you run this year. Search by name or by short form, "
                  "such as B B A or M C A.",
    "dept.add": "A programme missing from the list? Type its name, such as M A English, and press Add. "
                "The cross takes off one you do not run.",
    "dept.save": "There is no save button. Every change saves itself, and the bar at the end of the page says so.",

    "prebos.open": "Stage two, Pre-BoS, collects the signed DIAC and DPAC compositions and the minutes of the "
                   "Pre-BoS meeting.",
    "prebos.template": "Download the template, fill it in, sign it, and upload it: as a Word file, or as a signed "
                       "PDF or scanned copy.",
    "prebos.upload": "Drag a file onto the box, or press Choose file.",
    "prebos.check": "Each upload is read straight away. A Word form is checked row by row, and the keywords show "
                    "whether it is the right document. It is only a guide: a scanned copy is fine to submit.",
    "prebos.card": "Open or View shows the file. Remove takes it away, so you can upload another.",

    "bosdocs.open": "Stage three, BoS Documents: the date of the Board of Studies meeting, and its documents.",
    "bosdocs.list": "The composition of BoS members, profiles of the external experts, the minutes, geotagged "
                    "photos, the attendance sheet, the vision and mission, and the stakeholder feedback, each in "
                    "its own box.",
    "bosdocs.req": "A red star marks a document you must upload. The others are optional.",

    "curriculum.list": "Stage four is the Curriculum, programme by programme. Choose UG or PG, then open a programme.",
    "curriculum.replicate": "On entering a programme, the portal asks: replicate its Curriculum from another "
                            "programme? Here we fill it ourselves. The button at the top asks again.",
    "curriculum.parts": "Each programme has two parts: its Curriculum and its Syllabus, for the current batch, and "
                        "the same for each earlier batch. The course revision is answered course by course, in "
                        "the Syllabus.",
    "curriculum.details": "Programme details come first. For a UG programme, the degree is worked out from its "
                          "programme structure.",
    "curriculum.objective": "Write the programme's objectives, one per line.",
    "curriculum.pos": "Then its Programme Outcomes, seven to twelve of them, and its Programme Specific Outcomes. "
                      "Every course's mapping takes these columns.",
    "curriculum.pso": "If PSOs do not apply to the programme, tick Not applicable. Each course then has a CO-PO "
                      "mapping.",
    "curriculum.regs": "The regulations follow. Where a box shows grey sample wording, leaving it empty accepts "
                       "that wording.",
    "curriculum.structure": "The programme structure lists every course, semester by semester, and a line marks "
                            "where each semester starts. Choose its category: Major, the Core Course, AEC with a "
                            "row for languages, and the rest.",
    "curriculum.ltpe": "Type L, T, P and E: the cursor moves on by itself, and the credits fill in. Contact hours "
                       "are the weekly L plus T plus P plus E, times fifteen.",
    "curriculum.credits": "The credit tables fill themselves from the structure. A total in red is outside the "
                          "UGC credits the Office has set. Point at it to see the rule.",

    "replicate.ask": "A programme that shares most of its courses with one you filled before need not be typed "
                     "again. On entering its Curriculum, choose the programme to replicate from.",
    "replicate.walk": "Press Replicate. A pen writes the copy into the Curriculum, box by box, so you can see "
                      "what came in.",
    "replicate.finish": "No need to wait: Finish now fills in the rest at once.",
    "replicate.done": "Done. It says how much time you have saved, and asks if you want to add, edit or delete "
                      "anything. Yes takes you back to the Curriculum to change it; No goes on to the Syllabus.",
    "replicate.syllabus": "The Syllabus offers the same: the courses also taught in other programmes, ready to "
                          "replicate, one by one or all at once.",
    "replicate.pen": "The pen writes each course into its sheet. Skip this course jumps to the next one; Finish "
                     "all now fills the rest at once.",
    "replicate.syldone": "Every shared course is filled in. Each one is then checked, course by course: its "
                         "content, its skill mapping and its revision.",
    "syllabus.open": "The Syllabus has one sheet per course. Pick a semester and a course. Its information comes "
                     "straight from the Curriculum.",
    "syllabus.steps": "At the top of each course, its three steps: the course content, the skill mapping, and the "
                      "course revision. A tick shows each one done.",
    "syllabus.objectives": "The course objectives start from the programme's objectives. Change them for the course.",
    "syllabus.cos": "Write each course outcome, CO one, CO two and so on, and choose its level of Bloom's "
                    "Taxonomy. A level is suggested from the first word.",
    "syllabus.map": "In the mapping, choose 1, 2 or 3 for each outcome against each PO and PSO, and type the "
                    "articulation figure for each column.",
    "syllabus.content": "Then the course content, module by module, with its hours, its COs and its B T L, the "
                        "Bloom's Taxonomy Level. If a module has two COs, choose the higher B T L. Then the text "
                        "books and references.",

    "revision.extract": "Once every module has a title and content, Extract skill mapping marks the course: "
                        "each course outcome, and each phrase of each module.",
    "revision.loader": "The portal reads the course outcomes, then each module in turn.",
    "revision.review": "The skill mapping opens, to check: how much of the course is Employability, "
                       "Entrepreneurship and Skill Development.",
    "revision.edit": "Not right? Click a course outcome's skill, or a coloured phrase, to change it. "
                     "It is saved as you go.",
    "revision.ack": "When it is right, tick I have checked this course's skill mapping, and press Acknowledge. "
                    "The course revision opens next.",
    "revision.ask": "The question: has the course changed less than thirty percent, or more? A new course that "
                    "is not revised is set to Revision: No in the programme structure, and is not asked.",
    "revision.previous": "More than thirty percent: the Course Revision table opens, the previous version beside "
                         "the revised one. The previous year, code and title are filled in from the earlier batch, "
                         "and can be typed when none is found.",
    "revision.pct": "Type each module's percentage of change. The average is worked out for you. Less than thirty "
                    "percent: the same boxes sit beside each module on the sheet.",
    "revision.next": "The course is done. Every course of the Syllabus is listed, done or not, and Next course "
                     "goes straight on.",
    "revision.again": "Under the modules, View skill mapping opens it again, to change it, Extract again maps it "
                      "afresh, and the course revision can be changed too.",

    "earlier.open": "Earlier batches are chosen at the top. Each has its own Curriculum and Syllabus, for the "
                    "semesters the Office has set for that batch.",
    "earlier.table": "The batch's courses are listed as in the programme structure. The arrows open a course's "
                     "syllabus.",

    "submit.save": "Everything saves as you type. Here, the objectives have been left empty.",
    "submit.end": "When a stage is complete, scroll to the end of the page and press Submit.",
    "submit.checks": "The portal checks the page first. Anything missing is listed here, and Fill them now takes "
                     "you straight to the box.",
    "submit.fix": "Fill it in, and press Submit again. Once the checks pass, the part is submitted and the next "
                  "one opens.",
    "submit.review": "A programme's last step opens a review of the whole programme: every part, and what is in it.",
    "submit.confirm": "Tick to confirm, and submit. Submitted work goes to the Office of Academic Affairs and "
                      "becomes read-only. Only the Office can send it back for correction.",
    "submit.signoff": "Before the final submit, open Review and submit. The Head of the Department approves with "
                      "their name, then the Dean. Each approval is recorded with its time, and printed in the "
                      "documents.",

    "reports.open": "Reports lists every programme, with what you have submitted.",
    "reports.view": "See your submission shows each Curriculum, Syllabus and Course Revision exactly as the "
                    "Office's Word templates lay them out. It is view only. For a copy, contact the Office of "
                    "Academic Affairs.",

    "more.versions": "Version History shows every saved version, who made it and when. A version can be restored "
                     "as a draft, as long as that part is not yet submitted.",
    "more.password": "Change Password sets a new password for your department's login.",
    "more.query": "Query: report a query to the Office, and a ticket is raised — or go through this video.",
    "more.sections": "Go through the video lists its sections. Choose one, and the video opens there.",
    "more.bug": "Report a bug sends the Office what went wrong and where, with a screenshot. You get a ticket "
                "number.",
    "more.help": "And Help brings you back to this video and to the user manual.",
    "end.bye": "That's all from me. Thank you, and bye for now!",
}

# the pointer, the spotlight, the caption and the title card, drawn over every page.
# The title card plays the campus clip behind a navy veil; its words come in one
# after the other, and a strip of the eleven sections shows where the video is.
# Bo, the guide (her drawing, mouth, wave and hop): put in each page ahead of the overlay
BO_JS = (ROOT / "app" / "static" / "js" / "bo.js").read_text(encoding="utf-8") + "\n"

OVERLAY_JS = r"""
(() => {
  if (window.__help) return;
  const css = `
  .demo-strip, #btn-sample, .demo-fill { display: none !important; }
  /* the Replicate pen's bar and its ready card: above the caption */
  .bw-bar, .bw-card { bottom: 150px !important; }
  #hx-cursor { position: fixed; left: -60px; top: -60px; width: 30px; height: 30px; z-index: 2147483647;
    pointer-events: none; filter: drop-shadow(0 3px 4px rgba(0,0,0,.35)); }
  #hx-cursor::before { content: ""; position: absolute; left: -14px; top: -14px; width: 34px; height: 34px;
    border-radius: 50%; background: radial-gradient(circle, rgba(245,158,11,.45), rgba(245,158,11,0) 70%);
    animation: hx-halo 1.6s ease-in-out infinite; }
  @keyframes hx-halo { 50% { transform: scale(1.35); opacity: .55; } }
  #hx-ring { position: fixed; z-index: 2147483646; pointer-events: none; border: 3px solid #f59e0b;
    border-radius: 14px; opacity: 0; transition: all .45s cubic-bezier(.2,.8,.2,1);
    box-shadow: 0 0 0 9999px rgba(8,18,40,.42), 0 0 0 7px rgba(245,158,11,.25), 0 0 26px rgba(245,158,11,.55); }
  #hx-ring.on { animation: hx-ringpulse 1.4s ease-in-out infinite; }
  @keyframes hx-ringpulse { 50% { box-shadow: 0 0 0 9999px rgba(8,18,40,.42), 0 0 0 12px rgba(245,158,11,.12), 0 0 34px rgba(245,158,11,.7); } }
  #hx-cap { position: fixed; left: 162px; bottom: 34px; transform: translateY(18px); width: max-content;
    max-width: 1080px; z-index: 2147483645; pointer-events: none; color: #fff;
    background: linear-gradient(135deg, rgba(14,42,92,.97), rgba(29,78,216,.95));
    font: 600 20px/1.45 Inter, "Segoe UI", system-ui, sans-serif; padding: 13px 26px; border-radius: 16px;
    box-shadow: 0 14px 34px rgba(0,0,0,.32); opacity: 0; text-align: left;
    transition: opacity .35s ease, transform .45s cubic-bezier(.2,.8,.2,1); }
  #hx-cap.on { opacity: 1; transform: none; }
  #hx-cap::before { content: ""; position: absolute; left: -9px; bottom: 22px; width: 18px; height: 18px;
    background: rgba(18,52,122,.97); transform: rotate(45deg); border-radius: 3px; }
  #hx-cap .who { display: block; font-size: 12px; letter-spacing: .14em; text-transform: uppercase; color: #fbbf24; }
  #hx-cap.right { left: auto; right: 162px; }
  #hx-cap.right::before { left: auto; right: -9px; }
  #hx-bo { position: fixed; left: 20px; bottom: 14px; width: 136px; height: 136px; z-index: 2147483647;
    pointer-events: none; opacity: 0; transform: translateY(60px) scale(.6);
    transition: opacity .35s ease, transform .5s cubic-bezier(.3,1.5,.5,1), left .7s ease, bottom .7s ease, width .7s ease, height .7s ease;
    filter: drop-shadow(0 10px 16px rgba(0,0,0,.35)); }
  #hx-bo.on { opacity: 1; transform: none; }
  #hx-bo.right { left: calc(100% - 156px); }
  #hx-bo.big { left: calc(50% - 115px); bottom: calc(100% - 300px); width: 230px; height: 230px; }
  #hx-bo .bo { width: 100%; height: 100%; --bo-limb: #1f2430; }
  #hx-card.has-big .in { margin-top: 200px; }
  #hx-card { position: fixed; inset: 0; z-index: 2147483647; display: flex; flex-direction: column;
    align-items: center; justify-content: center; text-align: center; color: #fff; opacity: 0; overflow: hidden;
    pointer-events: none; transition: opacity .5s ease; background: #081a3a;
    font-family: Inter, "Segoe UI", system-ui, sans-serif; }
  #hx-card video { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover;
    transform: scale(1.08); transition: transform 7s ease-out; }
  #hx-card.on video { transform: scale(1.0); }
  #hx-card .veil { position: absolute; inset: 0;
    background: linear-gradient(160deg, rgba(8,18,40,.93) 0%, rgba(14,42,92,.84) 55%, rgba(29,78,216,.62) 100%); }
  #hx-card .in { position: relative; display: flex; flex-direction: column; align-items: center; }
  #hx-card .no { width: 74px; height: 74px; border-radius: 50%; display: grid; place-items: center;
    font-size: 30px; font-weight: 800; background: #f59e0b; color: #0e2a5c; margin-bottom: 18px;
    box-shadow: 0 0 0 10px rgba(245,158,11,.18); }
  #hx-card .no:empty { display: none; }
  #hx-card .k { font-size: 17px; letter-spacing: .3em; text-transform: uppercase; opacity: .82; }
  #hx-card .t { font-size: 54px; font-weight: 800; margin-top: 14px; max-width: 1100px; line-height: 1.12; }
  #hx-card .s { font-size: 22px; opacity: .88; margin-top: 16px; max-width: 980px; }
  #hx-card .bar { width: 0; height: 5px; border-radius: 3px; background: #f59e0b; margin-top: 26px;
    transition: width .9s cubic-bezier(.2,.8,.2,1) .7s; }
  #hx-card.on .bar { width: 120px; }
  #hx-card .no, #hx-card .k, #hx-card .t, #hx-card .s { opacity: 0; transform: translateY(26px);
    transition: opacity .6s ease, transform .7s cubic-bezier(.2,.8,.2,1); }
  #hx-card.on .no { opacity: 1; transform: none; transition-delay: .05s; }
  #hx-card.on .k { opacity: .82; transform: none; transition-delay: .2s; }
  #hx-card.on .t { opacity: 1; transform: none; transition-delay: .35s; }
  #hx-card.on .s { opacity: .88; transform: none; transition-delay: .55s; }
  #hx-card .dots { position: absolute; bottom: 38px; left: 50%; transform: translateX(-50%); display: flex; gap: 10px; }
  #hx-card .dots i { width: 10px; height: 10px; border-radius: 50%; background: rgba(255,255,255,.28);
    transition: all .5s ease .8s; }
  #hx-card .dots i.done { background: rgba(255,255,255,.7); }
  #hx-card.on .dots i.now { background: #f59e0b; width: 34px; border-radius: 6px; }
  .hx-click { position: fixed; width: 18px; height: 18px; border-radius: 50%; border: 3px solid #f59e0b;
    z-index: 2147483646; pointer-events: none; transform: translate(-50%,-50%);
    animation: hx-pulse .7s ease-out forwards; }
  @keyframes hx-pulse { to { transform: translate(-50%,-50%) scale(4.2); opacity: 0; } }
  `;
  const arrow = '<svg viewBox="0 0 24 24" width="30" height="30"><path d="M4 2l15 11-6.5 1.2L16 21l-3 1.4-3.3-6.9L4 20z" fill="#fff" stroke="#0e2a5c" stroke-width="1.5" stroke-linejoin="round"/></svg>';
  const make = () => {
    if (document.getElementById("hx-cursor")) return;
    const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
    const c = document.createElement("div"); c.id = "hx-cursor"; c.innerHTML = arrow; document.body.appendChild(c);
    const r = document.createElement("div"); r.id = "hx-ring"; document.body.appendChild(r);
    const cap = document.createElement("div"); cap.id = "hx-cap";
    cap.innerHTML = '<span class="who">Bo</span><span class="tx"></span>';
    document.body.appendChild(cap);
    const card = document.createElement("div"); card.id = "hx-card";
    card.innerHTML = '<video muted playsinline loop src="/static/video/campus.mp4"></video><div class="veil"></div>' +
      '<div class="in"><div class="no"></div><div class="k"></div><div class="t"></div><div class="s"></div><div class="bar"></div></div>' +
      '<div class="dots"></div>';
    document.body.appendChild(card);
    // Bo, the guide (bo.js, put in ahead of this): she pops up when she talks
    const her = document.createElement("div"); her.id = "hx-bo";
    if (window.Bo) her.appendChild(window.Bo.make(0));
    document.body.appendChild(her);
  };
  const bo = () => { const h = $("hx-bo"); return h && h.querySelector(".bo"); };
  const talk = ms => { const b = bo(); if (b && window.Bo && ms > 0) window.Bo.talk(b, ms); };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", make); else make();
  const $ = id => document.getElementById(id);
  document.addEventListener("mousemove", e => {
    const c = $("hx-cursor"); if (c) { c.style.left = e.clientX + "px"; c.style.top = e.clientY + "px"; }
  }, true);
  document.addEventListener("mousedown", e => {
    const d = document.createElement("div"); d.className = "hx-click";
    d.style.left = e.clientX + "px"; d.style.top = e.clientY + "px"; document.body.appendChild(d);
    setTimeout(() => d.remove(), 800);
  }, true);
  window.__help = {
    at(x, y) { make(); const c = $("hx-cursor"); c.style.left = x + "px"; c.style.top = y + "px"; },
    // a line: the caption, Bo beside it, her mouth moving for ms
    cap(text, ms) { make(); const c = $("hx-cap"), h = $("hx-bo");
      if (text) { c.classList.remove("on"); void c.offsetWidth; c.querySelector(".tx").textContent = text; c.classList.add("on");
        if (!$("hx-card").classList.contains("on")) h.classList.remove("big");
        h.classList.add("on"); talk(ms); }
      else { c.classList.remove("on"); if (!$("hx-card").classList.contains("on")) h.classList.remove("on");
        const b = bo(); if (b && window.Bo) window.Bo.quiet(b); } },
    talk(ms) { make(); talk(ms); },
    // k: kicker, t: title, s: sub; n: section number (or 0), of: how many sections
    card(k, t, s, n, of, big) { make(); const c = $("hx-card"), h = $("hx-bo");
      h.classList.remove("right"); h.classList.toggle("big", !!big); c.classList.toggle("has-big", !!big); h.classList.add("on");
      const b = bo(); if (b && window.Bo) { if (big) window.Bo.hop(b); setTimeout(() => window.Bo.wave(b), big ? 500 : 200); }
      c.querySelector(".k").textContent = k; c.querySelector(".t").textContent = t;
      c.querySelector(".s").textContent = s || ""; c.querySelector(".no").textContent = n ? String(n) : "";
      const dots = c.querySelector(".dots"); dots.innerHTML = "";
      for (let i = 1; i <= (n ? of : 0); i++) { const d = document.createElement("i");
        d.className = i < n ? "done" : i === n ? "now" : ""; dots.appendChild(d); }
      const v = c.querySelector("video");
      try { v.currentTime = ((n || 0) * 0.83) % 9; v.play(); } catch (e) {}
      c.classList.remove("on"); void c.offsetWidth; c.style.opacity = 1;
      requestAnimationFrame(() => c.classList.add("on")); },
    uncard() { const c = $("hx-card"), h = $("hx-bo");
      if (h) { h.classList.remove("on", "big"); const b = bo(); if (b && window.Bo) window.Bo.quiet(b); }
      if (c) { c.style.opacity = 0; c.classList.remove("on");
      const v = c.querySelector("video"); if (v) setTimeout(() => v.pause(), 600); } },
    ring(x, y, w, h) { make(); const r = $("hx-ring"); Object.assign(r.style, { left: x + "px", top: y + "px",
      width: w + "px", height: h + "px", opacity: 1 }); r.classList.add("on");
      // what is pointed at is in Bo's corner: she and the caption go to the other side
      const right = x < 180 && y + h > innerHeight - 190;
      $("hx-bo").classList.toggle("right", right); $("hx-cap").classList.toggle("right", right); },
    unring() { const r = $("hx-ring"); if (r) { r.style.opacity = 0; r.classList.remove("on"); } },
    hide(on) { ["hx-cursor", "hx-ring", "hx-cap", "hx-card", "hx-bo"].forEach(id => { const n = $(id); if (n) n.style.visibility = on ? "hidden" : ""; });
      document.querySelectorAll(".toast, .toasts, [class*=toast]").forEach(t => t.style.visibility = on ? "hidden" : ""); },
  };
})();
"""


# ---------------------------------------------------------------------------
# the voice (optional)
# ---------------------------------------------------------------------------

def _speech(text):
    """What the voice reads: the caption, with BoS said letter by letter (B-O-S, not "boss")."""
    return re.sub(r"\bBoS\b", "B O S", text)


def _clip(text):
    return WORK / "voice" / (hashlib.sha1(f"{VOICE}|{_speech(text)}".encode()).hexdigest()[:16] + ".mp3")


def _duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def spoken():
    """Every line the voice says: the captions and the title cards."""
    lines = list(SAY.values())
    lines += [f"Section {n}. {s['title']}." for n, s in enumerate(SECTIONS, start=1)]
    return list(dict.fromkeys(lines))


def make_voice():
    """Every line spoken, once (kept in WORK/voice between runs)."""
    (WORK / "voice").mkdir(parents=True, exist_ok=True)
    todo = [t for t in spoken() if not _clip(t).exists() or _clip(t).stat().st_size < 1000]
    if not todo:
        return
    import asyncio
    import edge_tts
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")

    async def one(text, path):
        await edge_tts.Communicate(_speech(text), VOICE, rate="-4%", proxy=proxy).save(str(path))

    for text in todo:
        asyncio.run(one(text, _clip(text)))
        print("  voice:", text[:60])


def workflow_lines():
    """Bo's lines on the workflow page, from app/static/workflow/lines.js (JSON after "window.BO_LINES =")."""
    text = (WF / "lines.js").read_text(encoding="utf-8")
    return json.loads(text.split("=", 1)[1].strip().rstrip(";"))


def bo_speech(line):
    """What Bo says for a workflow line: its "speak", or its bubble without the marks."""
    text = line.get("speak") or line["say"]
    text = re.sub(r"[✓☑✨⇄✍→…]", " ", text).replace("—", ",")
    return _speech(" ".join(text.split()))


def make_workflow_voice():
    """Bo's voice for the workflow page: one clip per line in WF/voice, and voice.json (line → clip).
    Only the lines that changed are made again; clips of lines gone are removed."""
    import asyncio
    import edge_tts
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    out = WF / "voice"
    out.mkdir(parents=True, exist_ok=True)
    try:
        old = json.loads((out / "voice.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = {}
    lines, index = workflow_lines(), {}
    # the edge-tts silence cut, then: the level of speech on the web (-16 LUFS), and a quarter of a
    # second before her first word, so speakers and Bluetooth headsets are awake for it
    trim = "silenceremove=start_periods=1:start_threshold=-50dB"
    chain = (f"{trim},areverse,{trim},areverse,loudnorm=I=-16:TP=-1.5:LRA=11,"
             f"aresample=24000,adelay={WF_LEAD_MS}:all=1,apad=pad_dur=0.15")
    for key, line in lines.items():
        speech = bo_speech(line)
        v = hashlib.sha1(f"{VOICE}|{WF_RATE}|{chain}|64k|{speech}".encode()).hexdigest()[:10]
        clip = out / f"{key}.mp3"
        if old.get(key, {}).get("v") != v or not clip.exists() or clip.stat().st_size < 1000:
            raw = out / f"{key}.raw.mp3"
            asyncio.run(edge_tts.Communicate(speech, VOICE, rate=WF_RATE, proxy=proxy).save(str(raw)))
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af", chain,
                            "-ac", "1", "-ar", "24000", "-b:a", "64k", str(clip)], check=True)
            raw.unlink()
            print("  bo:", speech[:60])
        index[key] = {"file": clip.name, "v": v, "say": line["say"], "ms": int(_duration(clip) * 1000),
                      "lead": WF_LEAD_MS}
    for clip in out.glob("*.mp3"):
        if clip.stem not in lines:
            clip.unlink()
    (out / "voice.json").write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"made {out / 'voice.json'} ({len(index)} clips, {sum(f.stat().st_size for f in out.glob('*.mp3')) // 1024} KB)")


def pack_voice(dest):
    """The clips in one zip, to make the video on another machine."""
    import zipfile
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_STORED) as z:
        for text in spoken():
            z.write(_clip(text), _clip(text).name)
    print(f"made {dest} ({len(spoken())} clips)")


def unpack_voice(src):
    """Clips made elsewhere (see --voice-clips) into the voice cache."""
    import zipfile
    want = {_clip(t).name for t in spoken()}
    (WORK / "voice").mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(src) as z:
        names = [n for n in z.namelist() if n in want]   # only the clips, by their own names
        for n in names:
            (WORK / "voice" / n).write_bytes(z.read(n))
    missing = len(want) - len(names)
    print(f"{len(names)} clips taken from {src}" + (f"; {missing} missing" if missing else ""))


# ---------------------------------------------------------------------------
# recording one section
# ---------------------------------------------------------------------------

def settle(page, quiet=8000):
    """The page is ready: its network quiet, or — a page that streams a film (the sign-in and intro
    pages), whose network is never quiet — at least loaded."""
    try:
        page.wait_for_load_state("networkidle", timeout=quiet)
    except Exception:
        page.wait_for_load_state("load")


class Rec:
    """One section's recording: what is said when, the pictures for the manual."""

    def __init__(self, browser, key, state=None, voice=False):
        self.key, self.voice = key, voice
        self.ctx = browser.new_context(viewport=VIEW, record_video_dir=str(WORK / "raw"), record_video_size=VIEW,
                                       storage_state=state, device_scale_factor=1)
        self.ctx.add_init_script(BO_JS + OVERLAY_JS)
        self.page = self.ctx.new_page()
        self.page.set_default_timeout(15000)
        self.t0 = time.monotonic()
        self.begin = None             # where the section starts in its recording (its title card)
        self.cues = []                # (start, end, text, key)
        self.caption = ""
        self.pos = (640, 380)
        self.shots = []

    def t(self):
        return time.monotonic() - self.t0

    def wait(self, s):
        self.page.wait_for_timeout(int(s * 1000))

    def js(self, expr, arg=None):
        """The overlay, on whatever page is up (a click may just have left it)."""
        try:
            return self.page.evaluate(expr, arg)
        except Exception:
            return None

    def _restore(self):
        self.js("([x, y, c]) => { __help.at(x, y); __help.cap(c); }", [self.pos[0], self.pos[1], self.caption])

    def goto(self, path):
        self.page.goto(B + path)
        settle(self.page)
        self.wait(0.6)
        self._restore()

    def landed(self):
        """After a click that opens another page."""
        settle(self.page)
        self.wait(0.7)
        self._restore()

    def _hold(self, text):
        if self.voice and _clip(text).exists():
            return _duration(_clip(text)) + 0.45
        words = len(text.split())
        return max(2.4, words / 2.5 + 0.6)

    def card(self, kicker, title, sub="", speak=None, n=0, big=False):
        """A title card; Bo waves in the corner — or, big, in the middle (her hi, and her bye)."""
        self.js("([k, t, s, n, of, big]) => { __help.cap(''); __help.card(k, t, s, n, of, big); }",
                [kicker, title, sub, n, len(SECTIONS), big])
        if self.begin is None:
            self.begin = self.t()
        self.wait(1.1)                                 # the words come in one after another
        start = self.t()
        text = speak or title
        self.js("ms => __help.talk(ms)", int((self._hold(text) - 0.45) * 1000))
        self.wait(max(2.6, self._hold(text)))
        self.cues.append((start, self.t(), text, None))
        self.js("__help.uncard()")
        self.wait(0.6)

    def say(self, key, extra=0.0):
        text = SAY[key]
        self.caption = text
        self.js("([t, ms]) => __help.cap(t, ms)", [text, int((self._hold(text) - 0.45) * 1000)])
        start = self.t()
        self.wait(self._hold(text) + extra)
        self.cues.append((start, self.t(), text, key))
        self.quiet()

    def quiet(self):
        self.caption = ""
        self.js("__help.cap('')")

    def _box(self, loc):
        loc = self._one(loc)
        loc.wait_for(state="visible", timeout=8000)
        b = loc.bounding_box()
        return loc, b

    def _one(self, loc):
        return self.page.locator(loc).first if isinstance(loc, str) else loc

    def settle(self):
        """Wait for a smooth scroll to finish (a long page takes a while)."""
        last, still = None, 0
        for _ in range(60):
            now = self.js("() => [scrollX, scrollY]")
            still = still + 1 if now == last else 0
            if still >= 3:
                break
            last = now
            self.wait(0.1)
        self.wait(0.25)

    def scroll_to(self, loc, block="center"):
        loc = self._one(loc)
        loc.wait_for(state="attached", timeout=8000)
        loc.evaluate(f"e => e.scrollIntoView({{behavior: 'smooth', block: '{block}'}})")
        self.wait(0.3)
        self.settle()

    def scroll_by(self, dy):
        self.page.evaluate(f"window.scrollBy({{top: {dy}, behavior: 'smooth'}})")
        self.wait(0.3)
        self.settle()

    def glide(self, x, y):
        x0, y0 = self.pos
        n = max(12, int(math.hypot(x - x0, y - y0) / 18))
        for i in range(1, n + 1):
            k = i / n
            k = k * k * (3 - 2 * k)                       # ease in and out
            self.page.mouse.move(x0 + (x - x0) * k, y0 + (y - y0) * k)
            self.page.wait_for_timeout(12)
        self.pos = (x, y)

    def move(self, loc):
        loc, b = self._box(loc)
        self.glide(b["x"] + min(b["width"] / 2, 220), b["y"] + min(b["height"] / 2, 40))
        return loc, b

    def ring(self, b, pad=6):
        self.js("([x, y, w, h]) => __help.ring(x, y, w, h)",
                [b["x"] - pad, b["y"] - pad, b["width"] + 2 * pad, b["height"] + 2 * pad])

    def unring(self):
        self.js("__help.unring()")

    def point(self, loc, say=None, scroll=True, block="center"):
        try:
            if scroll:
                self.scroll_to(loc, block)
            loc, b = self.move(loc)
            self.ring(self._one(loc).bounding_box())
        except Exception as e:
            print(f"  [{self.key}] could not point at {loc}: {e.__class__.__name__}")
            if say:
                self.say(say)
            return
        if say:
            self.say(say)
        else:
            self.wait(1.0)
        self.unring()

    def click(self, loc, nav=False, scroll=True):
        if scroll:
            self.scroll_to(loc)
        loc, b = self.move(loc)
        self.ring(b)
        self.wait(0.45)
        self.unring()
        self.page.mouse.click(*self.pos)
        if nav:
            self.landed()
        else:
            self.wait(0.6)

    def type(self, loc, text, clear=True):
        self.click(loc)
        if clear:
            self.page.keyboard.press("Control+A")
        self.page.keyboard.type(text, delay=55)
        self.wait(0.4)

    def shot(self, name, loc=None, pad=12, full=False):
        """A picture for the manual, without the pointer and caption."""
        (WORK / "shots").mkdir(parents=True, exist_ok=True)
        path = WORK / "shots" / f"{name}.png"
        self.js("__help.hide(true)")
        self.wait(0.15)
        try:
            if loc is not None:
                b = self._one(loc).bounding_box()
                clip = {"x": max(0, b["x"] - pad), "y": max(0, b["y"] - pad),
                        "width": min(VIEW["width"], b["width"] + 2 * pad),
                        "height": min(VIEW["height"], b["height"] + 2 * pad)}
                self.page.screenshot(path=str(path), clip=clip)
            else:
                self.page.screenshot(path=str(path), full_page=full)
        except Exception as e:                       # a missing picture must not end the recording
            print(f"  could not take {name}: {str(e).splitlines()[0][:120]}")
            return
        finally:
            self.js("__help.hide(false)")
        self.shots.append(name)

    def close(self):
        video = self.page.video
        self.ctx.close()
        return {"key": self.key, "video": video.path(), "begin": self.begin or 0.0, "cues": self.cues,
                "end": self.t()}


# ---------------------------------------------------------------------------
# the sections
# ---------------------------------------------------------------------------

def card(r, n=None):
    # the section's number, from its place in SECTIONS
    n = n or next(k for k, x in enumerate(SECTIONS, start=1) if x["key"] == r.key)
    s = SECTIONS[n - 1]
    r.card(f"Section {n} of {len(SECTIONS)}", s["title"], s["sub"], speak=f"Section {n}. {s['title']}.", n=n)


def sec_start(r, login):
    r.goto("/")
    r.card("BoS Academic Portal · JAIN (Deemed-to-be University)", "Hi! I'm Bo", "Your guide to the BoS portal",
           speak=SAY["start.hi"], big=True)
    r.card("BoS Academic Portal · JAIN (Deemed-to-be University)", "How the portal works",
           "A walkthrough for departments · Office of Academic Affairs", speak=SAY["start.intro"])
    card(r)
    r.point(".login-box, form[action$='/login'], input[name=username]", "start.signin", scroll=False)
    r.type("input[name=username]", login[0])
    r.type("input[name=password]", login[1])
    r.shot("start_login")
    r.click(".login-go, form button[type=submit]", nav=True)
    if "/who" in r.page.url:
        r.point("form", "start.who", scroll=False)
        r.type("input[name=name]", "Dr. Asha Rao")
        r.type("input[name=email]", "asha.rao@jainuniversity.ac.in")
        r.shot("start_who")
        r.click("main form button[type=submit]", nav=True)
    if "/intro" in r.page.url:
        r.wait(3.0)                                  # a moment of the intro film, then Skip
        r.click(".intro-skip", nav=True, scroll=False)
    if "/terms" in r.page.url:
        r.point(".terms-key", "start.terms", scroll=False)
        r.shot("start_terms")
        r.click("#terms-agree", scroll=True)
        r.click("#terms-go", nav=True)
    if "/department/" not in r.page.url:
        r.goto("/department/")
    r.shot("start_home")
    r.point(".resume-card", "start.home", scroll=False)
    r.point(".home-next", None, scroll=False)
    r.point(".subs-card", "start.progress")
    r.scroll_by(-800)
    r.point(".side-nav", "start.side", scroll=False)
    r.point("#query-btn", "start.tools", scroll=False)


def sec_dept(r):
    r.goto("/department/stage/dept_info")
    card(r)
    r.point("#sec-identity", "dept.open", scroll=False)
    r.shot("dept_identity", "#sec-identity")
    r.point("#sec-strength", "dept.numbers")
    r.shot("dept_numbers", "#sec-strength")
    r.scroll_to("#sec-programmes_offered", "start")
    r.click(".pd-toggle", scroll=False)
    r.type(".pd-search", "BBA", clear=False)
    r.point(".pd-menu", "dept.progs", scroll=False)
    r.shot("dept_programmes")
    r.point(".pd-add", "dept.add", scroll=False)
    r.page.keyboard.press("Escape")
    r.wait(0.4)
    r.point(".pd-list", None, scroll=False)
    r.point(".savebar", "dept.save")


def sec_prebos(r):
    r.goto("/department/stage/pre_bos")
    card(r)
    r.point(".field[data-field=diac_signed] > label", "prebos.open", scroll=False)
    r.point(".field[data-field=diac_signed] .tpl-link", "prebos.template")
    r.point(".field[data-field=diac_signed] .upload-folder", "prebos.upload")
    r.scroll_to(".field[data-field=diac_signed] .tpl-check", "center")
    r.shot("prebos_upload", ".field[data-field=diac_signed]")
    r.point(".field[data-field=diac_signed] .tpl-check", None, scroll=False)
    r.point(".field[data-field=diac_signed] .kw-match", "prebos.check")
    r.point(".field[data-field=pre_bos_minutes] .file-preview", "prebos.card")


def sec_bosdocs(r):
    r.goto("/department/stage/bos_documents")
    card(r)
    r.point("#sec-meeting", "bosdocs.open", scroll=False)
    r.shot("bosdocs_top")
    r.point("#sec-bos_files", "bosdocs.list", block="start")
    r.point("#sec-bos_files .req", "bosdocs.req")


def no_replicate(r, say=None):
    """The "Replicate the Curriculum?" screen, if it came: filled here instead."""
    nope = r.page.locator(".rp-screen button", has_text="No, I'll fill it myself")
    try:
        nope.first.wait_for(state="visible", timeout=2500)
    except Exception:
        return
    if say:
        r.point(".rp-screen-card", say, scroll=False)
    r.click(nope.first, scroll=False)
    r.wait(0.5)


def sec_curriculum(r):
    r.goto("/department/stage/curriculum")
    card(r)
    r.point(".lvl-tabs", "curriculum.list", scroll=False)
    r.shot("curriculum_list")
    r.click("text=BBA in Demonstration Management", nav=True)
    no_replicate(r, "curriculum.replicate")
    r.point(".pflow-row", "curriculum.parts", scroll=False)
    r.point("#sec-details", "curriculum.details")
    r.point(".field[data-field=objective]", "curriculum.objective")
    r.scroll_to(".field[data-field=programme_outcomes]", "start")
    r.shot("curriculum_outcomes")
    r.point(".field[data-field=programme_outcomes] .ol-foot button", None, scroll=False)
    r.say("curriculum.pos")
    r.point(".field[data-field=pso_na]", "curriculum.pso")
    r.point(".field[data-field=selection_procedure]", "curriculum.regs")
    r.scroll_to("#sec-semester_structure", "start")
    r.shot("curriculum_structure")
    r.point("#sec-semester_structure", "curriculum.structure", scroll=False)
    # L, T, P, E typed again as they are: the cursor moves on by itself
    row = "#sec-semester_structure tbody tr[data-row='0']"
    vals = r.js(f"() => ['l','t','p','e'].map(n => (document.querySelector(\"{row} [data-field=\" + n + \"] input\") || {{}}).value || '')")
    if vals and all(v != "" for v in vals):
        r.click(f"{row} [data-field=l] input")
        r.page.keyboard.press("Control+A")
        r.ring(r._one(f"{row}").bounding_box())
        for v in vals:
            r.page.keyboard.type(v, delay=260)
            r.wait(0.35)
        r.say("curriculum.ltpe")
        r.unring()
    r.scroll_to("#sec-credit_classification", "start")
    r.shot("curriculum_credits")
    r.point("#sec-credit_classification", "curriculum.credits", scroll=False)
    r.page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
    r.wait(0.3)
    r.settle()
    r.point(".ugc-strip", None, scroll=False)


def sec_replicate(r):
    """With the test login: BCACOM's Curriculum replicated from its test programme, then its Syllabus."""
    r.goto("/department/stage/prog_curriculum/BCACOM")
    card(r)
    r.page.locator(".rp-screen .rp-select").wait_for(state="visible", timeout=8000)
    r.shot("replicate_ask", ".rp-screen-card")
    r.point(".rp-screen-card", "replicate.ask", scroll=False)
    r.page.select_option(".rp-screen .rp-select", "TDEMOBCA")
    r.wait(0.6)
    r.click(".rp-screen .rp-screen-acts .btn-gold", scroll=False)
    # Bo becomes a pen and writes the copy into the form, section by section
    r.page.locator(".bw-bar.is-on").wait_for(state="visible", timeout=60000)
    r.say("replicate.walk", extra=3.0)
    finish = r.page.locator(".bw-bar.is-on button", has_text="Finish")
    if finish.count():
        r.point(finish.first, "replicate.finish", scroll=False)
        try:
            r.click(finish.first, scroll=False)
        except Exception:
            pass                                       # it finished by itself meanwhile
    r.page.locator(".bw-card.is-on").wait_for(state="visible", timeout=120000)
    r.wait(1.2)                                        # the sparks, and Bo's hop
    r.shot("replicate_done", ".bw-card")
    r.point(".bw-card", "replicate.done", scroll=False)
    r.click(".bw-card .bos-btn-primary", nav=True, scroll=False)   # No, go to the Syllabus →
    r.page.locator(".rp-syl").wait_for(state="visible", timeout=15000)
    r.shot("replicate_syllabus", ".rp-syl")
    r.point(".rp-syl", "replicate.syllabus", scroll=False)
    r.click(".rp-syl .rp-acts .btn-gold")          # below the list of courses: scrolled to first
    r.page.locator(".bw-bar.is-on").wait_for(state="visible", timeout=60000)
    r.shot("replicate_pen")
    r.say("replicate.pen", extra=2.0)
    finish = r.page.locator(".bw-bar.is-on button", has_text="Finish")
    if finish.count():
        try:
            r.click(finish.first, scroll=False)
        except Exception:
            pass
    r.page.locator(".bw-card.is-on").wait_for(state="visible", timeout=120000)
    r.wait(1.2)
    r.point(".bw-card", "replicate.syldone", scroll=False)
    r.click(".bw-card .bos-btn-primary", nav=True, scroll=False)   # Continue with <the first course> →


def sec_syllabus(r):
    r.goto("/department/stage/prog_syllabus/BCACOM")
    card(r)
    r.point(".syl-nav", "syllabus.open")
    r.shot("syllabus_nav")
    r.point(".rv-steps", "syllabus.steps")
    r.shot("syllabus_steps", ".rv-steps")
    r.point("table.sh-info", None)
    r.shot("syllabus_info", "table.sh-info")
    r.point(".sheet-wrap:visible [data-field=objectives]", "syllabus.objectives")
    r.point("table.sh-cot", "syllabus.cos")
    r.shot("syllabus_cos", "table.sh-cot")
    r.point("table.sh-map", None)
    r.shot("syllabus_map", "table.sh-map")
    r.say("syllabus.map")
    r.point("table.sh-syl", "syllabus.content", block="start")
    r.shot("syllabus_content")


def sec_revision(r):
    """The first course of BCACOM: Extract, check, acknowledge, then its revision (more than 30%)."""
    r.goto("/department/stage/prog_syllabus/BCACOM")
    card(r)
    r.point(".sk-gen", "revision.extract")
    r.shot("revision_extract", ".sk-gen", pad=4)
    r.click(".sk-gen .sk-gen-btn")
    r.say("revision.loader")
    r.page.locator(".skr-panel").wait_for(state="visible", timeout=120000)
    r.wait(2.5)                                      # the colours sweep in
    r.shot("revision_review")
    r.point(".skr-panel .skr-tally", "revision.review", scroll=False)
    r.click(".skr-panel .skr-chip", scroll=False)
    r.click(".skr-panel .skr-mod .sk-view .sk-hl", scroll=True)
    r.say("revision.edit")
    r.click(".skr-panel .skr-tick input", scroll=False)
    r.shot("revision_ack", ".skr-panel .rv-foot", pad=0)
    r.point(".skr-panel .skr-ack", "revision.ack", scroll=False)
    r.click(".skr-panel .skr-ack", scroll=False)
    r.page.locator(".rv-ask-win").wait_for(state="visible", timeout=8000)
    r.wait(0.5)
    r.shot("revision_ask", ".rv-ask-win")
    r.point(".rv-ask-win", "revision.ask", scroll=False)
    r.click(".rv-ask-win .rv-band[data-band=major]", scroll=False)
    r.page.locator(".rv-win").wait_for(state="visible", timeout=8000)
    r.wait(0.5)
    r.shot("revision_table", ".rv-win")           # at its top: the previous year, code and title
    r.point(".rv-win .rv-prev-cell", "revision.previous", scroll=False)
    pcts = r.page.locator(".rv-win .rv-pct")
    for k in range(min(pcts.count(), 5)):
        r.type(pcts.nth(k), str(35 + 5 * (k % 3)))
    r.point(".rv-win .rv-avg", "revision.pct", scroll=True)
    r.click(".rv-win .pf-foot .btn-gold", scroll=False)
    r.page.locator(".rv-courses-win").wait_for(state="visible", timeout=10000)
    r.wait(0.6)
    r.shot("revision_next", ".rv-courses-win")
    r.point(".rv-courses-win .rv-clist", "revision.next", scroll=False)
    r.click(r.page.locator(".rv-courses-win .btn", has_text="Stay on this course"), scroll=False)
    r.point(".sk-gen", "revision.again")
    r.shot("revision_again", ".sk-gen", pad=4)


def sec_earlier(r):
    r.goto("/department/stage/prog_curriculum/DEMOBBA")
    card(r)
    no_replicate(r)
    r.click("text=2024–2025", nav=True)
    r.point(".pflow-row", "earlier.open", scroll=False)
    r.shot("earlier_batch")
    r.point("#sec-batch_courses", "earlier.table", block="start")


def sec_submit(r):
    # the B.Com programme's Curriculum, its objectives left empty
    r.goto("/department/stage/prog_curriculum/DEMOBCOM")
    card(r)
    no_replicate(r)
    box = ".field[data-field=objective] textarea"
    r.scroll_to(box)
    r.type(box, "")
    r.page.keyboard.press("Delete")
    r.point(".field[data-field=objective]", "submit.save", scroll=False)
    r.scroll_to("#btn-submit", "center")
    r.point("#btn-submit", "submit.end", scroll=False)
    r.click("#btn-submit", scroll=False)
    r.wait(2.0)
    r.shot("submit_checks")
    r.point(".rv-modal .rv-panel", "submit.checks", scroll=False)
    # "Fill them now" takes you to the box
    fill = r.page.get_by_role("button", name="Fill them now")
    if fill.count():
        r.click(fill, scroll=False)
        r.wait(1.2)
    r.type(box, "To give students a sound grounding in accounting and finance.\n"
                "To prepare them for careers in industry and for higher study.", clear=False)
    r.say("submit.fix")
    r.wait(1.0)                                      # saved
    r.click("#btn-submit")
    r.page.wait_for_url("**/prog_syllabus/**", timeout=20000)
    r.landed()
    # the programme's last step (its last earlier batch): the review of the whole programme
    r.goto("/department/stage/prog_syllabus_b2025/DEMOBCOM")
    r.scroll_to("#btn-submit", "center")
    r.click("#btn-submit", scroll=False)
    r.wait(3.0)
    r.shot("submit_review")
    r.say("submit.review")
    tick = r.page.locator(".rv-terms input").first
    if tick.count():
        r.click(tick, scroll=False)
        r.say("submit.confirm")
        go = r.page.get_by_role("button", name=re.compile(r"^Submit all"))
        if go.count():
            r.click(go, scroll=False)
            r.wait(3.0)
            r.shot("submit_done")
    else:
        r.say("submit.confirm")
    # the HoD and the Dean approve before the final submit
    r.goto("/department/?review=1")
    r.wait(2.0)
    box = ".so-box"
    if r.page.locator(box).count():
        r.scroll_to(box, "center")
        r.type(".so-row:nth-child(1) .so-name", "Dr. Anita Rao")
        r.click(".so-row:nth-child(1) button")
        r.wait(0.8)
        r.type(".so-row:nth-child(2) .so-name", "Dr. Vikram Shah")
        r.click(".so-row:nth-child(2) button")
        r.wait(0.8)
        r.point(box, "submit.signoff", scroll=False)
        r.shot("submit_signoff", box)


def sec_reports(r):
    r.goto("/department/")
    card(r)
    r.click(".side-nav a[href$='/department/reports']", nav=True, scroll=False)
    r.point(".subs-table", "reports.open", scroll=False)
    r.click("a[href*='/programme/DEMOBBA/report']", nav=True)
    r.point(".subm-docs", None, scroll=False)
    r.shot("reports_view")
    r.say("reports.view")
    r.click("a.subm-doc:has-text('Syllabus')", nav=True, scroll=False)
    r.scroll_by(420)
    r.wait(1.0)


# A pop-up opened as a modal sits above everything, the caption and the spotlight
# too: for the recording it is shown as an ordinary one, in the same place.
UNMODAL = """() => { const d = document.getElementById('query-dialog'); if (!d || !d.open) return;
  d.close(); d.show(); Object.assign(d.style, { position: 'fixed', inset: '0', margin: 'auto', zIndex: '2147483000' }); }"""


def sec_more(r):
    r.goto("/department/")
    card(r)
    r.click(".side-nav a[href$='/department/versions']", nav=True, scroll=False)
    r.point(".ver-page", "more.versions", scroll=False)
    r.shot("more_versions")
    r.click(".side-nav a[href*='password']", nav=True, scroll=False)
    r.point("form", "more.password", scroll=False)
    r.click("#query-btn", scroll=False)
    r.wait(1.0)
    r.js(UNMODAL)
    r.point(".qd-choices", "more.query", scroll=False)
    r.shot("more_query", ".query-dialog")
    r.click(r.page.locator(".qd-choice", has_text="Go through the video"), scroll=False)
    r.page.locator(".qd-sections").wait_for(state="visible", timeout=8000)
    r.point(".qd-sections", "more.sections", scroll=False)
    r.click(".qd-close", scroll=False)
    r.click("#bug-btn", scroll=False)
    r.wait(0.8)
    r.js(UNMODAL)
    r.point(".qd-form", "more.bug", scroll=False)
    r.shot("more_bug", ".query-dialog")
    r.click(".qd-close", scroll=False)
    r.click(".side-nav a[href$='/department/help']", nav=True, scroll=False)
    r.point("main, .help-watch, .help-manual", "more.help", scroll=False)
    r.card("BoS Academic Portal", "Thank you", "Questions? Write to the Office of Academic Affairs.", speak=SAY["end.bye"],
           big=True)


SECTION_RUN = {"start": sec_start, "dept": sec_dept, "prebos": sec_prebos, "bosdocs": sec_bosdocs,
               "curriculum": sec_curriculum, "replicate": sec_replicate, "syllabus": sec_syllabus,
               "revision": sec_revision,
               "earlier": sec_earlier, "submit": sec_submit, "reports": sec_reports, "more": sec_more}


# ---------------------------------------------------------------------------
# the portal, the demo department, the recordings
# ---------------------------------------------------------------------------

def start_server():
    log = open(WORK / "server.log", "w")
    # --fake-ai: "Extract skill mapping" answers by itself (no key, no internet)
    # --demo: the demo department, filled with sample data, as the tests make it
    srv = subprocess.Popen([sys.executable, "tools/devserver.py", str(PORT), "--fake-ai", "--demo"], cwd=ROOT, stdout=log,
                           stderr=subprocess.STDOUT, preexec_fn=os.setsid,
                           env={**os.environ, "UPLOAD_ROOT": str(WORK / "uploads")})
    for _ in range(80):
        try:
            urllib.request.urlopen(B + "/", timeout=1)
            return srv
        except Exception:
            time.sleep(0.5)
    raise SystemExit("the portal did not start — see " + str(WORK / "server.log"))


def admin_password():
    sys.path.insert(0, str(ROOT))
    from config import Config  # noqa: E402
    return Config.ADMIN_USERNAME, Config.ADMIN_PASSWORD


def launch(p):
    try:
        return p.chromium.launch()
    except Exception:
        exe = (glob.glob("/opt/pw-browsers/chromium-*/chrome-linux*/chrome") or [None])[0]
        return p.chromium.launch(executable_path=exe)


def sign_in(page, user, pw):
    page.goto(B + "/")
    page.fill("input[name=username]", user)
    page.fill("input[name=password]", pw)
    page.press("input[name=password]", "Enter")
    settle(page)


def enter(browser, login, who="Dr. Asha Rao", email="asha.rao@jainuniversity.ac.in"):
    """A department's own browser: signed in, past "who are you", the intro and the terms."""
    ctx = browser.new_context(viewport=VIEW)
    page = ctx.new_page()
    sign_in(page, *login)
    if "/department" not in page.url and "/who" not in page.url and "/intro" not in page.url \
            and "/terms" not in page.url:
        raise SystemExit(f"{login[0]} could not sign in")
    for _ in range(4):
        before = page.url
        if "/who" in page.url:
            page.fill("input[name=name]", who)
            page.fill("input[name=email]", email)
            page.click("form button[type=submit]")
        elif "/intro" in page.url:
            page.click(".intro-skip")
        elif "/terms" in page.url:
            page.check("#terms-agree")
            page.click("#terms-go")
        else:
            break
        # not "networkidle": the intro page streams its film, so the network is never quiet there
        page.wait_for_url(lambda u: u != before, timeout=20000)
        page.wait_for_load_state("load")
    news_read(page)
    return ctx, page


def news_read(page):
    """The "What's new" pop-up (app/news.py), while one runs, would open over the recording:
    marked read for this login, as "See how it works" does."""
    page.goto(B + "/department/")
    settle(page)
    url = page.evaluate("() => { const d = document.getElementById('news-dialog');"
                        " return d ? d.getAttribute('data-mark') : null; }")
    if url:
        page.request.post(B + url, data={"do": "read"})


# recorded with the test login (replicating, the skill mapping and the course revision): its programme
# BCACOM, replicated from the test programme TDEMOBCA
TEST_SECTIONS = ("replicate", "syllabus", "revision")


def record(only=None, voice=False):
    from playwright.sync_api import sync_playwright
    out = []
    with sync_playwright() as p:
        browser = launch(p)
        # the Office makes the demo department; the department fills it with sample data
        setup = browser.new_context(viewport=VIEW)
        page = setup.new_page()
        sign_in(page, *admin_password())
        text = html.unescape(re.sub(r"<[^>]+>", " ", page.request.post(B + "/admin/demo-department").text()))
        m = re.search(r"Username (\S+), password (\S+?) ", text)
        if not m:
            raise SystemExit("the demo department could not be made")
        login = m.groups()
        dept, dpage = enter(browser, login)
        dpage.request.post(B + "/department/demo/fill-all")
        state = dept.storage_state()
        # the test login, with its test programme filled
        text = html.unescape(re.sub(r"<[^>]+>", " ", page.request.post(B + "/admin/test-login").text()))
        m = re.search(r"username (\S+), password (\S+?)\.\s", text)
        if not m:
            raise SystemExit("the test login could not be made")
        test, tpage = enter(browser, m.groups(), who="Prof. Kiran Das", email="kiran.das@jainuniversity.ac.in")
        test_state = test.storage_state()
        wanted = [s["key"] for n, s in enumerate(SECTIONS, start=1) if not only or n in only]
        if "replicate" not in wanted and any(k in wanted for k in TEST_SECTIONS):
            # recorded on its own: BCACOM replicated first, without the film
            api = B + "/department/api/programme/BCACOM/replicate/"
            tpage.request.post(api + "curriculum", data={"source": "TDEMOBCA", "mode": "replace"})
            tpage.request.post(api + "syllabus", data={"courses": "all", "mode": "keep"})

        for n, s in enumerate(SECTIONS, start=1):
            if only and n not in only:
                continue
            if s["key"] == "reports":
                # every part of one programme submitted, so there is something to see
                items = dpage.request.get(B + "/department/api/record?programme=DEMOBBA").json()["items"]
                for it in items:
                    dpage.request.post(B + f"/department/api/{it['key']}/DEMOBBA/submit", data=it["data"])
            print(f"section {n}: {s['title']}")
            r = Rec(browser, s["key"], state=None if s["key"] == "start"
                    else test_state if s["key"] in TEST_SECTIONS else state, voice=voice)
            try:
                if s["key"] == "start":
                    sec_start(r, login)
                else:
                    SECTION_RUN[s["key"]](r)
            finally:
                rec = r.close()
            rec.update(n=n, title=s["title"], sub=s["sub"], shots=r.shots)
            out.append(rec)
        browser.close()
    return out


# ---------------------------------------------------------------------------
# one video, its chapters and captions
# ---------------------------------------------------------------------------

def ff(*args):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True)


def ts(sec, sep="."):
    h, rem = divmod(max(0.0, sec), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}".replace(".", sep)


# the campus clip the video opens with (the same one as the sign-in page)
INTRO = ROOT / "app" / "static" / "video" / "campus.mp4"


# the screen, as recorded: mostly still pages and text — tuned for that, and about a quarter
# smaller than the camera's settings, with the text as sharp
SCREEN_X264 = ("-preset", "slow", "-crf", "29", "-tune", "stillimage")


def assemble(recs, voice=False):
    OUT.mkdir(parents=True, exist_ok=True)
    parts, chapters, vtt, at = [], [], ["WEBVTT", ""], 0.0
    if INTRO.exists():
        # first, the campus, fading out into section 1 — part of section 1
        seg = WORK / "seg00-intro.mp4"
        fade = max(0.0, (_duration(INTRO) or 10.0) - 0.6)
        ff("-i", INTRO, "-vf", f"fps=25,format=yuv420p,fade=t=out:st={fade:.2f}:d=0.6",
           "-af", f"aresample=44100,aformat=channel_layouts=mono,afade=t=out:st={fade:.2f}:d=0.6",
           "-c:v", "libx264", "-preset", "medium", "-crf", "26",
           "-c:a", "aac", "-b:a", "96k" if voice else "48k", "-ar", "44100", seg)
        parts.append(seg)
        at = _duration(seg) or 10.0
    for rec in recs:
        begin = max(0.0, rec["begin"] - 0.05)
        length = rec["end"] - begin
        seg = WORK / f"seg{rec['n']:02d}.mp4"
        cues = [(a - begin, b - begin, text) for a, b, text, _key in rec["cues"]]
        inputs = ["-ss", f"{begin:.3f}", "-t", f"{length:.3f}", "-i", rec["video"]]
        if voice:
            clips = [(a, _clip(text)) for a, _b, text in cues if _clip(text).exists()]
            for _a, c in clips:
                inputs += ["-i", c]
            mix = "".join(f"[{i + 1}:a]adelay={int(a * 1000)}:all=1[a{i}];" for i, (a, _c) in enumerate(clips))
            mix += "".join(f"[a{i}]" for i in range(len(clips))) + \
                f"amix=inputs={len(clips)}:normalize=0,apad,atrim=0:{length:.3f}[aout]"
            ff(*inputs, "-filter_complex", mix, "-map", "0:v", "-map", "[aout]",
               "-vf", "fps=25,format=yuv420p", "-c:v", "libx264", *SCREEN_X264,
               "-c:a", "aac", "-b:a", "96k", "-ar", "44100", seg)
        else:
            ff(*inputs, "-f", "lavfi", "-t", f"{length:.3f}", "-i", "anullsrc=r=44100:cl=mono",
               "-map", "0:v", "-map", "1:a", "-vf", "fps=25,format=yuv420p", "-c:v", "libx264",
               *SCREEN_X264, "-c:a", "aac", "-b:a", "48k", "-shortest", seg)
        real = _duration(seg) or length
        # section 1 takes in the campus clip before it
        start = 0.0 if not chapters else at
        chapters.append({"title": rec["title"], "sub": rec["sub"], "start": round(start, 2), "end": round(at + real, 2)})
        for a, b, text in cues:
            vtt += [f"{ts(at + a)} --> {ts(at + b)}", text, ""]
        parts.append(seg)
        at += real
    lst = WORK / "parts.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    joined = WORK / "joined.mp4"
    ff("-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", joined)
    meta = WORK / "chapters.ffmeta"
    meta.write_text(";FFMETADATA1\ntitle=BoS Academic Portal — How it works\n" + "".join(
        f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={int(c['start'] * 1000)}\nEND={int(c['end'] * 1000)}\n"
        f"title={c['title']}\n" for c in chapters))
    ff("-i", joined, "-i", meta, "-map_metadata", "1", "-map_chapters", "1", "-c", "copy",
       "-movflags", "+faststart", OUT / "walkthrough.mp4")
    # the poster: the campus when the video opens with it, else the title card
    ff("-ss", "7.5" if INTRO.exists() else "1.2", "-i", OUT / "walkthrough.mp4", "-frames:v", "1", "-q:v", "3",
       OUT / "poster.jpg")
    (OUT / "chapters.json").write_text(json.dumps(chapters, indent=1, ensure_ascii=False))
    (OUT / "captions.vtt").write_text("\n".join(vtt))
    return chapters


# ---------------------------------------------------------------------------
# the user manual
# ---------------------------------------------------------------------------

MANUAL = [
    {"key": "start", "intro": "Each department signs in with the username and password the Office of Academic "
     "Affairs issued to it. The portal takes the department's record stage by stage: Department Information, "
     "Pre-BoS, BoS Documents and Curriculum.",
     "steps": ["Open the portal and enter your department's username and password, then press Sign in.",
               "The first time on a computer, give your name and e-mail. Every change you save is noted against them.",
               "The first time your department signs in, read the terms of use — above all, keep your own backup "
               "of every file and all the data you submit — tick the box and press Enter the portal.",
               "Your home page shows the next step: press Continue to carry on where you left off.",
               "Below it are how many stages are done, and your submissions, programme by programme.",
               "The menu on the left opens every stage. A blue dot means in progress; green means submitted.",
               "Below the stages: Version History, Help, Query (the video at the section you need), Report a bug, "
               "and Review & submit."],
     "tips": ["Use “Not you? Switch account” at the foot of the menu when someone else takes over on the same computer.",
              "Forgot the password, or no login yet? Write to the Office of Academic Affairs."],
     "shots": [("start_login", "Signing in"), ("start_who", "Who is filling in"), ("start_home", "The home page")]},
    {"key": "dept", "intro": "Your department's name, faculty, school and campus come from the Office's records. "
     "Here you give the faculty and student numbers and say which programmes you run this year.",
     "steps": ["Open Department Information from the menu.",
               "Check the department's details at the top. To correct them, write to the Office.",
               "Faculty and students: the number of faculty, the students in the 1st year and the students in the "
               "higher semester.",
               "Programmes offered: open the list and tick each programme you run this year. Search by name or by "
               "short form (BBA, MCA …). The × beside a chosen programme takes it off.",
               "A programme missing from the list? Type its name (for example “MA English”) under “Not in the "
               "list?”, choose UG or PG, and press Add.",
               "When the page is right, scroll to the end of the page and press Submit."],
     "tips": ["There is no Save button: every change saves itself (the note at the end of the page says when)."],
     "shots": [("dept_identity", "Department identity"), ("dept_numbers", "Faculty and students"),
               ("dept_programmes", "Programmes offered")]},
    {"key": "prebos", "intro": "Pre-BoS collects the signed composition of the Department Industry-Academia Cell "
     "(DIAC), of the Department Programme Assessment Committee (DPAC), and the minutes of the Pre-BoS meeting.",
     "steps": ["Download each template (“Download the template for reference”), fill it in and sign it.",
               "Upload it: drag the file onto its box, or press Choose file. A Word file, a signed PDF or a "
               "scanned copy are all accepted.",
               "Check what the portal read: a Word form is checked row by row; the keywords show whether it is the "
               "right document.",
               "Open or View shows the file; Remove takes it away so you can upload another."],
     "tips": ["The keyword check is a guide only. A scanned copy, or a category that does not apply, does not stop you submitting."],
     "shots": [("prebos_upload", "An uploaded composition form, with its checks")]},
    {"key": "bosdocs", "intro": "BoS Documents holds the date of the Board of Studies meeting and its documents.",
     "steps": ["Enter the date of the BoS meeting.",
               "Upload the composition of BoS members, profiles of the external experts, the minutes, geotagged "
               "photos, the attendance sheet, the vision and mission, and the stakeholder feedback.",
               "A red star marks a document you must upload; the others are optional."],
     "tips": ["Several files can go into one box (for example one profile per expert)."],
     "shots": [("bosdocs_top", "BoS Documents")]},
    {"key": "curriculum", "intro": "The Curriculum stage is filled programme by programme. Each programme has two "
     "parts — its Curriculum and its Syllabus — for the current batch, and the same for each earlier batch. Each "
     "course's revision is answered in the Syllabus, course by course.",
     "steps": ["Open Curriculum, choose UG or PG, and open a programme.",
               "On entering it, the portal asks “Replicate the Curriculum?” — to copy it from a programme you "
               "filled before (Section 6). To fill it here, press “No, I'll fill it myself”; the button "
               "“⇄ Replicate the Curriculum from another programme” at the top asks again.",
               "Programme details: the specialisation; the batch is set for you. For a UG programme the degree is "
               "worked out from its structure.",
               "1. Objective: the programme's objectives, one per line.",
               "1.A and 1.B: the Programme Outcomes (POs — 7 to 12) and Programme Specific Outcomes (PSOs). Add the "
               "next one with “+ Add PO…”; every course's mapping takes these columns. If PSOs do not apply, tick "
               "“PSOs are not applicable”: each course then has a CO-PO Mapping.",
               "Items 2 to 12, the regulations. A box showing grey sample wording may be left empty to accept it.",
               "The programme structure: every course, semester by semester (a line marks where each semester "
               "starts), with its category, L-T-P-E hours, credits and marks. Categories include Major / Core "
               "Course (CC) and AEC (Language), where one row holds a code and title for each language. Semesters "
               "7 and 8 have their own Honours and Honours with Research groups.",
               "L, T, P and E: the cursor moves on by itself, and the credits fill in (L + T + P/2 + E/3). Contact "
               "hours are (L + T + P + E) a week × 15.",
               "The credit tables fill themselves from the structure. A total in red is outside the UGC credits the "
               "Office has set; point at it to see the rule."],
     "tips": ["Submit the Curriculum, then go on to the Syllabus: the buttons at the top take you between the parts."],
     "shots": [("curriculum_list", "Programmes"), ("curriculum_outcomes", "Objective, POs and PSOs"),
               ("curriculum_structure", "The programme structure"), ("curriculum_credits", "Credits by classification")]},
    {"key": "replicate", "intro": "A programme that shares most of its courses with one you have filled need not be "
     "typed again: replicate its Curriculum, then its courses, and change only what differs.",
     "steps": ["Open the programme's Curriculum. The screen “Replicate the Curriculum?” lists the programmes whose "
               "Curriculum is filled. Choose one and press “Replicate the Curriculum”.",
               "If the Curriculum already has courses, choose “Carry on” (keep what you filled, add only the courses "
               "not here) or “Start over” (replace it with the copy).",
               "The Curriculum is copied, and Bo, as a pen, writes it into the form section by section, so you see "
               "what came in. “Finish now” on the bar at the foot fills in the rest at once.",
               "A card says “Your Curriculum is ready!” with the time you have saved, and asks “Do you want to "
               "add, edit or delete anything in the Curriculum?”. “Yes, edit the Curriculum” closes the card and "
               "takes you to the top of the Curriculum to change what differs; “No, go to the Syllabus →” goes on. "
               "Preview and Download, under them, show the copy.",
               "In the Syllabus, the courses also taught in other programmes are listed: “Replicate” one, or "
               "“Replicate all”. Each course's information stays this programme's own; its skill mapping and revision "
               "are done here, course by course. Its CO-PO-PSO Mapping comes along when the two programmes have "
               "the same POs and PSOs (as after replicating the Curriculum); otherwise it is filled here.",
               "The pen writes each course into its sheet in turn: “Skip this course” goes on to the next one, "
               "“Finish all now” fills the rest at once. The card “Your Syllabus is ready!” then opens the first "
               "course.",
               "Then check each course in turn (Sections 7 and 8)."],
     "tips": ["Only what is copied changes: a course you have already written stays, unless you choose to replace it.",
              "The test login has a test programme (TDEMOBCA) with every part filled, to replicate from. “Fill it "
              "again” fills it afresh; “Delete all data” in the menu clears everything the test login has filled."],
     "shots": [("replicate_ask", "Replicate the Curriculum?"), ("replicate_done", "Your Curriculum is ready"),
               ("replicate_syllabus", "Courses to replicate in the Syllabus"),
               ("replicate_pen", "The pen writes each course into its sheet")]},
    {"key": "syllabus", "intro": "The Syllabus has one sheet per course, laid out as the University's sample syllabus. "
     "Each course has three steps, shown at its top: its content, its skill mapping and its revision.",
     "steps": ["Choose a semester, a course category and a course (or search by code or title).",
               "Course Information — title, code, L-T-P-E, semester, contact hours, credits and CA : ESE — comes "
               "from the Curriculum; change it there.",
               "Course Objectives start from the programme's objectives: change them for the course.",
               "Course Outcomes: write each CO and choose its level of Bloom's Taxonomy (1 to 6). A level is "
               "suggested from the first word.",
               "CO-PO-PSO Mapping (CO-PO Mapping when PSOs do not apply): choose 1, 2 or 3 (or –) for each CO "
               "against each PO and PSO, and type the Articulation figure for each column.",
               "Course Content: each module with its title, hours, its COs and its BTL (Bloom's Taxonomy Level — "
               "with two COs, the higher BTL), then the Text Books, Book References and Web References."],
     "tips": ["“Fill in all courses from the Curriculum” makes a sheet for every course in the structure.",
              "The steps at the top of each course tick off as they are done: Course content, Skill mapping, Revision."],
     "shots": [("syllabus_nav", "Choosing a course"), ("syllabus_steps", "The course's three steps"),
               ("syllabus_info", "Course Information"),
               ("syllabus_cos", "Course Outcomes and Bloom's levels"), ("syllabus_map", "CO-PO-PSO Mapping"),
               ("syllabus_content", "Course Content")]},
    {"key": "revision", "intro": "Once a course's content is written, its skill mapping is extracted, checked and "
     "acknowledged; then its revision is answered against its previous version. The Course Revision document is "
     "made from these answers.",
     "steps": ["Under the modules, press “Extract skill mapping” (it is ready once every module has a title and "
               "content, and the COs are written). Each CO and each phrase of each module is marked Employability, "
               "Entrepreneurship or Skill Development.",
               "The skill mapping opens: the count of each skill, the COs and the modules in colour. Check it. To "
               "change one, click a CO's skill or a coloured phrase: it turns Employability → Entrepreneurship → "
               "Skill Development → No skill, and is saved as you go.",
               "Tick “I have checked this course's skill mapping” and press “Acknowledge ✓ & go to the course "
               "revision →”. (“Extract again” maps the course afresh; “Download PDF” prints it.)",
               "The question: “Is there any change in your course — less than 30% or greater than 30%?” Where no "
               "previous version is found in an earlier batch, choose one all the same and type the previous version "
               "by hand. A new course that is not revised is set to “Revision: No” in the programme structure, and "
               "is not asked.",
               "Greater than 30%: the Course Revision table opens — the previous version beside the revised one, "
               "every module filled in. The previous Year, Course Code and Course Title come from the earlier "
               "batch; where none is found, type them. Type each module's % of change and press Done.",
               "Less than 30%: each module takes its % of change beside it on the sheet, its previous version under "
               "it; the previous Year, Course Code and Course Title are typed in the Course revision box.",
               "The course is done: every course of the Syllabus is listed, done or what is left, and “Next course →” "
               "opens the next one. When every course is done, submit the Syllabus.",
               "“View / edit skill mapping”, “Extract again” and “Change the course revision” stay under the "
               "modules, to change them later."],
     "tips": ["Extracting again, or changing a module's text, asks for the skill mapping to be acknowledged again.",
              "A course is done when its content is complete too — the COs with their Bloom's levels, the modules "
              "and the CO-PO-PSO Mapping with its Articulation. The first step names what is left; click it to go "
              "there. If the revision is answered first, “Almost done — one more thing” takes you to it.",
              "The Course revision box under each course shows the average change; it warns when the % typed does "
              "not match the answer (less or greater than 30%)."],
     "shots": [("revision_extract", "Extract skill mapping"), ("revision_review", "Check the skill mapping"),
               ("revision_ack", "Tick and acknowledge"), ("revision_ask", "Less or greater than 30%?"),
               ("revision_table", "The Course Revision table"), ("revision_next", "All the courses — next course"),
               ("revision_again", "View, extract again, change the revision")]},
    {"key": "earlier", "intro": "Earlier batches have the same two parts — a Curriculum and a Syllabus — for the "
     "semesters the Office has set for each batch.",
     "steps": ["Choose the batch at the top of a programme's pages (Earlier · 2024–2025 …).",
               "List the batch's courses as in the programme structure; the arrows open a course's syllabus."],
     "tips": [],
     "shots": [("earlier_batch", "An earlier batch")]},
    {"key": "submit", "intro": "Everything saves as you type. When a stage or part is complete, submit it.",
     "steps": ["Scroll to the end of the page and press Submit.",
               "The page is checked first. Anything missing is listed in the Checks panel; each item takes you "
               "straight to its box. Fill it in and press Submit again.",
               "Once the checks pass, the stage or part is submitted and the next one opens.",
               "A programme's last step opens a review of the whole programme: every part, and what is in it. "
               "Tick to confirm and press Submit all.",
               "Before the final submit, open Review & submit: the Head of the Department approves (name), then "
               "the Dean. Each approval is recorded with its time and printed in the documents; the record is "
               "final once every stage is submitted and both have approved.",
               "Submitted work goes to the Office of Academic Affairs and becomes read-only. Only the Office can "
               "send it back for correction (the approvals are then given again); their comments show at the top "
               "of the page."],
     "tips": ["Nothing is lost if you stop half-way: everything you typed is saved, and Continue on the home page "
              "brings you back."],
     "shots": [("submit_checks", "The Checks panel lists what is missing"),
               ("submit_review", "Review & submit this programme"), ("submit_done", "Submitted"),
               ("submit_signoff", "HoD and Dean approval")]},
    {"key": "reports", "intro": "Reports shows what you have submitted.",
     "steps": ["Open Reports from the menu: every programme, with what is submitted.",
               "See your submission shows each Curriculum, Syllabus and Course Revision — current batch and each "
               "earlier batch — as the Office's Word templates lay them out."],
     "tips": ["It is view only. For a copy, contact the Office of Academic Affairs."],
     "shots": [("reports_view", "Your submission")]},
    {"key": "more", "intro": "",
     "steps": ["Version History shows every saved version, who made it and when; a version can be restored as a "
               "draft while that part is not yet submitted.",
               "Change Password sets a new password for your department's login.",
               "Help opens the walkthrough video, section by section, and this manual.",
               "Query: “Report a query” asks the Office (choose the stage, write the question, attach a screenshot "
               "if you like — a ticket is raised); “Go through the video” lists the video's sections — choose one "
               "and the video opens there.",
               "Report a bug: give it a name, say where it is and what went wrong, and add a screenshot (required). "
               "Your e-mail is filled in from your sign-in, and you get a ticket number (B-0001 …)."],
     "tips": [],
     "shots": [("more_versions", "Version History"), ("more_query", "Query"), ("more_bug", "Report a bug")]},
]


def manual(chapters):
    from playwright.sync_api import sync_playwright
    shots = WORK / "shots"
    secs = {s["key"]: (n, s) for n, s in enumerate(SECTIONS, start=1)}
    toc = "".join(f'<li><a href="#s{n}"><span>{n}</span>{html.escape(s["title"])}</a></li>'
                  for n, s in enumerate(SECTIONS, start=1))
    body = []
    for m in MANUAL:
        n, s = secs[m["key"]]
        pics = "".join(
            f'<figure><img src="{(shots / (name + ".png")).as_uri()}"><figcaption>{html.escape(cap)}</figcaption></figure>'
            for name, cap in m["shots"] if (shots / (name + ".png")).exists())
        steps = "".join(f"<li>{html.escape(x)}</li>" for x in m["steps"])
        tips = "".join(f"<li>{html.escape(x)}</li>" for x in m["tips"])
        start = next((c["start"] for c in chapters if c["title"] == s["title"]), None)
        video = (f'<p class="vid">In the video: section {n}, from {int(start // 60)}:{int(start % 60):02d}.</p>'
                 if start is not None else "")
        body.append(f"""
        <section id="s{n}">
          <div class="kick">Section {n}</div><h2>{html.escape(s['title'])}</h2>
          {f'<p class="lead">{html.escape(m["intro"])}</p>' if m["intro"] else ''}
          <ol class="steps">{steps}</ol>
          {f'<div class="tips"><strong>Good to know</strong><ul>{tips}</ul></div>' if tips else ''}
          {video}
          {pics}
        </section>""")
    logo = (ROOT / "app" / "static" / "img" / "jain-logo.png").as_uri()
    bo = (ROOT / "app" / "static" / "img" / "bo" / "bo-still.webp").as_uri()     # Bo, see-through, no tile
    doc = f"""<!doctype html><html><head><meta charset="utf-8"><title>BoS Academic Portal — User manual</title>
<style>
  @page {{ size: A4; margin: 18mm 16mm 18mm 16mm; }}
  body {{ font-family: Inter, "Segoe UI", Arial, sans-serif; color: #1f2937; font-size: 11pt; line-height: 1.5; }}
  .cover {{ height: 245mm; display: flex; flex-direction: column; justify-content: center; page-break-after: always;
    background: linear-gradient(160deg, #0e2a5c, #1d4ed8); color: #fff; margin: -18mm -16mm 0; padding: 0 22mm; }}
  .cover img {{ width: 150px; background: #fff; border-radius: 10px; padding: 8px 12px; }}
  .cover .k {{ margin-top: 40px; letter-spacing: .25em; text-transform: uppercase; font-size: 10pt; opacity: .8; }}
  .cover h1 {{ font-size: 34pt; margin: 10px 0 6px; line-height: 1.1; }}
  .cover p {{ font-size: 13pt; opacity: .9; max-width: 140mm; }}
  .cover .bar {{ width: 70px; height: 5px; background: #f59e0b; border-radius: 3px; margin: 22px 0; }}
  .cover .bo {{ display: flex; align-items: flex-end; gap: 14px; margin-top: 34px; }}
  .cover .bo img {{ width: 150px; background: none; padding: 0; border-radius: 0;
    filter: drop-shadow(0 8px 12px rgba(0,0,0,.3)); }}
  .cover .bo span {{ background: #fff; color: #0e2a5c; font-weight: 700; padding: 10px 14px; border-radius: 14px 14px 14px 2px;
    font-size: 11.5pt; max-width: 110mm; margin-bottom: 60px; }}
  .toc {{ page-break-after: always; }}
  .toc h2 {{ color: #0e2a5c; }}
  .toc ol {{ list-style: none; padding: 0; }}
  .toc li {{ margin: 0 0 6px; }}
  .toc a {{ display: flex; gap: 12px; align-items: center; padding: 9px 12px; border: 1px solid #dbe3ee;
    border-radius: 10px; color: #0e2a5c; text-decoration: none; font-weight: 600; }}
  .toc a span {{ width: 26px; height: 26px; border-radius: 50%; background: #0e2a5c; color: #fff; display: grid;
    place-items: center; font-size: 9pt; }}
  section {{ page-break-before: always; }}
  section:first-of-type {{ page-break-before: auto; }}
  .kick {{ color: #b45309; font-weight: 700; letter-spacing: .14em; text-transform: uppercase; font-size: 9pt; }}
  h2 {{ color: #0e2a5c; font-size: 20pt; margin: 4px 0 10px; }}
  .lead {{ font-size: 11.5pt; color: #374151; }}
  .steps {{ padding-left: 20px; }}
  .steps li {{ margin: 0 0 6px; }}
  .tips {{ border-left: 4px solid #f59e0b; background: #fff8eb; padding: 8px 12px; border-radius: 6px; margin: 10px 0; }}
  .tips ul {{ margin: 4px 0 0; padding-left: 18px; }}
  .vid {{ color: #1d4ed8; font-size: 10pt; }}
  figure {{ margin: 12px 0 16px; page-break-inside: avoid; }}
  figure img {{ width: 100%; border: 1px solid #dbe3ee; border-radius: 8px; }}
  figcaption {{ font-size: 9pt; color: #6b7280; margin-top: 4px; }}
</style></head><body>
<div class="cover"><img src="{logo}"><div class="k">JAIN (Deemed-to-be University) · Office of Academic Affairs</div>
  <h1>BoS Academic Portal<br>User manual</h1><div class="bar"></div>
  <p>How a department fills its Board of Studies record, stage by stage — with a picture of each page.
     The walkthrough video, section by section, is under Help in the portal.</p>
  <div class="bo"><img src="{bo}"><span>Hi! I'm Bo, your guide to the BoS portal. I'll be in the video too.</span></div></div>
<div class="toc"><h2>Contents</h2><ol>{toc}</ol></div>
{''.join(body)}
</body></html>"""
    page_html = WORK / "manual.html"
    page_html.write_text(doc, encoding="utf-8")
    with sync_playwright() as p:
        browser = launch(p)
        pg = browser.new_page()
        pg.goto(page_html.as_uri())
        settle(pg)
        pg.pdf(path=str(OUT / "manual.pdf"), format="A4", print_background=True, display_header_footer=True,
               header_template="<span></span>",
               footer_template='<div style="font-size:8px;color:#6b7280;width:100%;padding:0 16mm;display:flex;'
                               'justify-content:space-between"><span>BoS Academic Portal · User manual</span>'
                               '<span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>',
               margin={"top": "16mm", "bottom": "18mm", "left": "16mm", "right": "16mm"})
        browser.close()


# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--voice", action="store_true", help="speak the captions (edge-tts)")
    ap.add_argument("--only", type=int, nargs="*", help="record these sections only (no video or manual made)")
    ap.add_argument("--redo", type=int, nargs="+", metavar="N",
                    help="record these sections again, then make the video and manual with the other sections "
                         "of the last full run (kept in its work folder)")
    ap.add_argument("--voice-clips", action="store_true",
                    help="only make the spoken lines, zipped to app/static/help/voice-clips.zip")
    ap.add_argument("--use-clips", metavar="ZIP", help="take the spoken lines from a --voice-clips zip")
    ap.add_argument("--workflow-voice", action="store_true",
                    help="only make Bo's voice for the workflow page (app/static/workflow/voice)")
    args = ap.parse_args()
    if args.workflow_voice:
        make_workflow_voice()
        return
    if args.voice_clips:
        make_voice()
        pack_voice(OUT / "voice-clips.zip")
        return
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg is needed")
    keep = []
    if args.redo:
        # the last full run's other sections, still in the work folder
        try:
            keep = [r for r in json.loads((WORK / "recs.json").read_text()) if r["n"] not in args.redo]
        except (OSError, ValueError, KeyError):
            raise SystemExit("no full run to redo sections of — run it whole first")
        if any(not Path(r["video"]).exists() for r in keep):
            raise SystemExit("the last full run's videos are gone — run it whole first")
        args.only = args.redo
    elif args.only is None:                          # a fresh start, but the voice is kept
        for old in WORK.glob("*") if WORK.exists() else []:
            if old.name != "voice":
                shutil.rmtree(old, ignore_errors=True) if old.is_dir() else old.unlink()
    WORK.mkdir(parents=True, exist_ok=True)
    if args.use_clips:
        unpack_voice(args.use_clips)
        args.voice = True
    if args.voice:
        make_voice()
    srv = start_server()
    try:
        recs = record(only=set(args.only or []) or None, voice=args.voice)
    finally:
        os.killpg(os.getpgid(srv.pid), signal.SIGTERM)
    if keep:
        recs = sorted(keep + recs, key=lambda r: r["n"])
    (WORK / "recs.json").write_text(json.dumps(recs, indent=1, default=str))
    if args.only and not keep:
        print("recorded:", [r["video"] for r in recs])
        return
    chapters = assemble(recs, voice=args.voice)
    manual(chapters)
    print("made", OUT / "walkthrough.mp4", f"({sum(c['end'] - c['start'] for c in chapters):.0f} s),",
          OUT / "manual.pdf")


if __name__ == "__main__":
    main()
