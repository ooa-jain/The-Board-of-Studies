/* Replicate from another programme, a page at a time — text only, no voice.
   Bo (bo.js), the BOS mascot, is the guide: her words type in while the dots
   on her face bounce, and she waves on the big screens. Silent.

   Curriculum: on entering, a big screen asks "Replicate the Curriculum?" — a
   programme filled before is chosen, and only its Curriculum is copied.
   Syllabus: the newly added courses, and the courses also taught in another
   programme — replicate one, or all. Then each course, step by step (its
   content, Extract skill mapping, then Go to the course revision — stage.js).

   The copy itself plays in the Replicate animation (replicate-anim.js): Bo
   jumps while the portal copies; the copy is read back and put in the form,
   then Bo becomes a pen and writes it into this very page — the Curriculum
   section by section, the Syllabus course by course — and a card says "Your
   curriculum is ready!" and asks "Do you want to add, edit or delete anything
   in the Curriculum?": Yes, edit the Curriculum (the card goes, the page
   goes back to its top) or No, go to the Syllabus →; Preview and Download are
   small links under them. If the copy cannot be
   read back, the page reloads and the big screen says it ("The Curriculum
   has been filled…").

   Server: app/programme_fill.py, /department/api/programme/<code>/replicate/… */
(function () {
  "use strict";
  const CTX = window.STAGE_CTX || {};
  const R = CTX.replicate;
  const STATIC = CTX.urls && CTX.urls.static ? CTX.urls.static : "/static/";
  // Bo (bo.js), or her picture if bo.js is missing
  const bo = (size, cls) => {
    if (window.Bo) { const b = window.Bo.make(size, { cls }); return b; }
    const img = el("img", cls); img.src = STATIC + "img/bo/bo-still.webp"; img.alt = ""; return img;
  };
  const boSay = (who, node, text) => (window.Bo ? window.Bo.say(who, node, text) : (node.textContent = text, Promise.resolve()));
  const reduce = !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }
  const btn = (cls, text) => { const b = el("button", "btn " + cls, text); b.type = "button"; return b; };
  const post = (url, body) => fetch(url, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {})
  }).then(r => r.json());
  const session = {
    get(k) { try { return sessionStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { sessionStorage.setItem(k, v); } catch (e) { /* blocked */ } }
  };
  // save what is typed first — but never wait more than 4 seconds for it
  const saveFirst = () => window.__stageSave
    ? Promise.race([Promise.resolve().then(() => window.__stageSave()).catch(() => null),
        new Promise(ok => setTimeout(ok, 4000))])
    : Promise.resolve();
  const shortName = n => String(n || "").replace(/\s*\(.*$/, "").slice(0, 70);

  /* Bo and her words (the Syllabus panel): a speech bubble, text only. The words
     type in while her mouth moves; a screen reader gets them whole, at once. */
  function guide(cls, text) {
    const box = el("section", "rp-guide " + (cls || ""));
    const img = bo(0, "rp-mascot");
    const bubble = el("div", "rp-bubble");
    const words = el("p", "rp-say");
    words.setAttribute("aria-hidden", "true");
    const heard = el("p", "sr-only");
    heard.setAttribute("aria-live", "polite");
    bubble.appendChild(words);
    bubble.appendChild(heard);
    const body = el("div", "rp-body");
    bubble.appendChild(body);
    box.appendChild(img);
    box.appendChild(bubble);
    const say = t => { heard.textContent = t; return boSay(img, words, t); };
    say(text);
    if (window.Bo) setTimeout(() => window.Bo.wave(img), 300);
    return { box, img, words, body, say };
  }
  // "2 minutes 10 seconds"
  function duration(sec) {
    sec = Math.max(0, Math.round(Number(sec) || 0));
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    const part = (n, w) => n ? `${n} ${w}${n === 1 ? "" : "s"}` : "";
    return [part(h, "hour"), part(m, "minute"), h ? "" : part(s, "second")].filter(Boolean).join(" ") || "a few seconds";
  }

  /* The big screen: the whole window, a few large words and the buttons —
     the replicate question, "The Curriculum has been filled…", and the end
     of the Syllabus. Text only. */
  function screen(o) {
    const shade = el("div", "rp-screen");
    const card = el("div", "rp-screen-card");
    card.setAttribute("role", "dialog");
    card.setAttribute("aria-modal", "true");
    card.setAttribute("aria-label", o.title);
    // Bo waves (and hops, when something is done) above the words
    const her = bo(0, "rp-screen-mascot");
    if (o.tick) {
      const top = el("div", "rp-screen-top");
      top.appendChild(her);
      top.appendChild(el("div", "rp-screen-tick", "✓"));
      card.appendChild(top);
    } else card.appendChild(her);
    if (window.Bo) setTimeout(() => { if (o.tick) window.Bo.hop(her); window.Bo.wave(her); }, 280);
    card.appendChild(el("h2", "rp-screen-title", o.title));
    (o.lines || []).forEach(([cls, t]) => card.appendChild(el("p", "rp-screen-line " + (cls || ""), t)));
    const body = el("div", "rp-screen-body");
    card.appendChild(body);
    const note = el("p", "rp-screen-note");
    note.setAttribute("role", "status");
    card.appendChild(note);
    const acts = el("div", "rp-screen-acts");
    card.appendChild(acts);
    shade.appendChild(card);
    document.body.appendChild(shade);
    document.documentElement.classList.add("rp-screen-open");
    requestAnimationFrame(() => shade.classList.add("is-in"));
    const close = () => {
      shade.classList.remove("is-in");
      document.documentElement.classList.remove("rp-screen-open");
      setTimeout(() => shade.remove(), reduce ? 0 : 250);
      document.removeEventListener("keydown", esc);
    };
    const esc = e => { if (e.key === "Escape" && o.escape) { close(); o.escape(); } };
    document.addEventListener("keydown", esc);
    return { shade, card, body, note, acts, close };
  }

  // the last course of the Syllabus done (stage.js)
  window.BosScreen = {
    allDone() {
      const s = screen({ tick: true, title: "Every course is done.",
        lines: [["is-big", "Each course has its content, skill mapping and revision."],
                ["", "Now submit the Syllabus."]], escape: () => {} });
      const ok = btn("btn-gold btn-lg", "Submit the Syllabus");
      ok.addEventListener("click", () => { s.close(); const b = document.getElementById("btn-submit"); if (b) b.click(); });
      const later = btn("btn-ghost btn-lg", "Later");
      later.addEventListener("click", s.close);
      s.acts.appendChild(ok); s.acts.appendChild(later);
      setTimeout(() => ok.focus(), 60);
    }
  };
  if (!R || CTX.readonly) return;

  const place = document.querySelector(".pflow-row") || document.getElementById("stage-form");
  const mount = node => {
    if (place && place.parentNode) place.parentNode.insertBefore(node, place.nextSibling);
    else document.body.prepend(node);
  };

  /* ---------- after a copy: the big screen, "… has been filled" ---------- */
  function yay(from, saved, n, map = true) {
    const onCur = R.page === "prog_curriculum";
    if (onCur) session.set("rp-no:" + R.programme + ":" + R.page, "1");
    const s = onCur
      ? screen({ tick: true, title: "The Curriculum has been filled.",
          lines: [["is-big", `You have saved ${duration(saved)}.`],
                  ["", `Copied from ${from}. Please check the Curriculum if you need to edit, add or delete some of the courses.`]],
          escape: () => {} })
      : screen({ tick: true, title: `${n ? n + " course" + (n === "1" ? " has" : "s have") : "The courses have"} been filled.`,
          lines: [["is-big", `You have saved ${duration(saved)}.`],
                  ["", `Copied from ${from}. Now each course, one by one: check its modules, click Extract skill mapping ` +
                       "at the bottom of the modules, then Go to the course revision."],
                  ...(map ? [] : [["rp-screen-warn", `${from} has other POs and PSOs than this programme, so each ` +
                       "course's CO-PO-PSO Mapping is left for you to fill in."]])],
          escape: () => {} });
    const ok = btn(onCur ? "btn-ghost btn-lg" : "btn-gold btn-lg", onCur ? "Check the Curriculum" : "OK");
    ok.addEventListener("click", s.close);
    s.acts.appendChild(ok);
    if (onCur) {
      const go = el("a", "btn btn-gold btn-lg", "Go to the Syllabus →");
      go.href = R.syllabus_url;
      // save what is on the page, then go — without the browser's "Leave site?"
      go.addEventListener("click", async (e) => {
        e.preventDefault();
        go.setAttribute("aria-busy", "true");
        await saveFirst();
        if (window.__stageHold) window.__stageHold();
        location.href = R.syllabus_url;
      });
      s.acts.appendChild(go);
    }
    setTimeout(() => ok.focus(), 60);
    return s;
  }
  const q = new URLSearchParams(location.search);
  if (q.has("replicated")) {
    const from = q.get("replicated"), saved = q.get("saved"), n = q.get("n"), map = q.get("map") !== "0";
    q.delete("replicated"); q.delete("saved"); q.delete("n"); q.delete("map");
    history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : "") + location.hash);
    yay(from, saved, n, map);
    return;
  }
  if (R.locked) return;

  /* ---------- the copy, read back: what the page would open with ----------
     (its own data block, read from the page as the portal now serves it) */
  function pageData() {
    return fetch(location.pathname, { credentials: "same-origin" }).then(r => r.text()).then(html => {
      const m = html.match(/<script id="stage-data" type="application\/json">([\s\S]*?)<\/script>/);
      return m ? JSON.parse(m[1]) : null;
    });
  }
  const ICON = {
    eye: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>',
    down: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 21h14"/></svg>',
    pen: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>'
  };
  const ctxFor = () => ({ programme: R.programme, name: R.name, dept_name: R.dept_name });
  // the animation, if replicate-anim.js is on the page
  const anim = kind => (window.BosReplicate ? window.BosReplicate.start(kind, {}) : null);
  // go on from the big screen: the loader while the next page comes
  // the server's answer when nothing was copied (all there already, the page
  // submitted, nothing filled in the other programme) is not a fault: said
  // kindly, with no "Try again" — only a failure to copy can be tried again
  const ANSWER = { kept: "Nothing new to copy", locked: "This page is submitted", nothing: "Nothing to copy" };
  const failWith = (a, r, retry, onClose) => {
    const title = ANSWER[r && r.result];
    a.fail((r && (r.detail || r.error)) || "Nothing was copied.", title ? { title, onClose } : { retry, onClose });
  };
  const goTo = (url, msg) => (window.BOS && window.BOS.go ? window.BOS.go(url, msg) : (location.href = url));

  const NO = "rp-no:" + R.programme + ":" + R.page;

  /* ---------- Curriculum: the big screen, "Replicate the Curriculum?" ----------
     It comes on entering the page (not again this visit after "No" or a
     copy); the small button above the form brings it back. */
  if (R.page === "prog_curriculum") {
    const reopen = btn("btn-ghost btn-sm rp-show", "⇄ Replicate the Curriculum from another programme");
    reopen.addEventListener("click", () => ask());
    mount(reopen);
    const no = () => session.set(NO, "1");
    function ask() {
      const sources = R.sources || [];
      if (!sources.length) {
        // nothing to copy from yet: the question still comes, and says why
        const s = screen({ title: "Replicate the Curriculum?",
          lines: [["is-big", "No other programme has its Curriculum filled yet."],
                  ["", R.test_url ? "Fill this one here — or choose the test programme in Department Information, then replicate from it."
                                  : "Fill this one here — once another programme's Curriculum is filled, you can replicate from it."]],
          escape: no });
        if (R.test_url) {
          const t = el("a", "btn btn-gold btn-lg", "Choose the test programme");
          t.href = R.test_url;
          s.acts.appendChild(t);
        }
        const ok = btn("btn-ghost btn-lg", "Fill it here");
        ok.addEventListener("click", () => { no(); s.close(); });
        s.acts.appendChild(ok);
        return;
      }
      const s = screen({ title: "Replicate the Curriculum?",
        lines: [["is-big", "Choose a programme you filled before — its Curriculum is copied here, box by box."],
                ["", "Only the Curriculum is copied. You check it after, and change only what differs."]],
        escape: no });
      const lab = el("label", "rp-screen-pick");
      lab.appendChild(el("span", null, "Replicate from"));
      const sel = el("select", "rp-select");
      sources.forEach(x => {
        const o = el("option", null, `${x.code} · ${shortName(x.name)} — ${x.courses} course${x.courses === 1 ? "" : "s"}${x.submitted ? " · submitted" : ""}`);
        o.value = x.code;
        sel.appendChild(o);
      });
      lab.appendChild(sel);
      s.body.appendChild(lab);
      let mode = "keep";
      if (R.has) {
        const modes = el("div", "rp-modes");
        modes.appendChild(el("p", "rp-mode-q", `${R.programme}'s Curriculum already has courses. Start over, or carry on from where you left?`));
        [["keep", "Carry on — keep what I filled, add only the courses not here"], ["replace", "Start over — replace it with the copy"]]
          .forEach(([v, t]) => {
            const l = el("label", "rp-mode");
            const r = el("input"); r.type = "radio"; r.name = "rp-mode"; r.value = v; r.checked = v === mode;
            r.addEventListener("change", () => { mode = v; });
            l.appendChild(r); l.appendChild(el("span", null, t));
            modes.appendChild(l);
          });
        s.body.appendChild(modes);
      }
      const go = btn("btn-gold btn-lg", "Replicate the Curriculum");
      const nope = btn("btn-ghost btn-lg", "No, I'll fill it myself");
      s.acts.appendChild(go); s.acts.appendChild(nope);
      setTimeout(() => sel.focus(), 60);
      nope.addEventListener("click", () => { no(); s.close(); });
      go.addEventListener("click", () => {
        if (!window.BosReplicate) { plain(); return; }
        s.close();
        copyCurriculum(sel.value, mode);
      });
      // without the animation: the words on the big screen, then the reload
      async function plain() {
        go.disabled = nope.disabled = sel.disabled = true;
        go.textContent = "Replicating…";
        s.note.textContent = "";
        await saveFirst();
        let r;
        try { r = await post(R.url, { source: sel.value, mode }); }
        catch (e) { r = { ok: false, error: "No answer from the portal. Try again." }; }
        if (r.ok && (r.result === "copied" || r.result === "merged")) {
          if (window.__stageHold) window.__stageHold();
          location.href = location.pathname + `?replicated=${encodeURIComponent(sel.value)}&saved=${r.seconds || 0}`;
          return;
        }
        s.note.textContent = r.detail || r.error || "Nothing was copied.";
        go.disabled = nope.disabled = sel.disabled = false;
        go.textContent = "Replicate the Curriculum";
      }
    }
    /* the copy, in the Replicate animation: Bo jumps while it is made; the
       copy is read back and put in the form, and the page fills with it */
    async function copyCurriculum(from, mode) {
      const a = anim("c");
      await saveFirst();
      let r;
      try { r = await post(R.url, { source: from, mode }); }
      catch (e) { r = { ok: false, error: "No answer from the portal. Try again." }; }
      if (!(r.ok && (r.result === "copied" || r.result === "merged"))) {
        failWith(a, r, () => copyCurriculum(from, mode), () => ask());
        return;
      }
      if (window.__stageHold) window.__stageHold();
      let d = null;
      try { d = window.__stageLoad ? await pageData() : null; } catch (e) { d = null; }
      if (!d) {
        location.href = location.pathname + `?replicated=${encodeURIComponent(from)}&saved=${r.seconds || 0}`;
        return;
      }
      window.__stageLoad(d);              // the form behind is filled now
      session.set(NO, "1");
      // Bo becomes a pen and writes it into this page, section by section
      await a.write({ root: document.getElementById("sections") });
      const toForm = () => {
        const f = document.querySelector("#sections input:not([type=hidden]), #sections textarea, #sections select");
        if (f) try { f.focus({ preventScroll: true }); } catch (e) { /* fine */ }
      };
      // to edit: back to the top of the Curriculum, its first box ready to type in
      const toEdit = () => {
        const top = document.getElementById("sections");
        if (top) top.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
        toForm();
      };
      // done: it asks whether anything is to be added, edited or deleted — edit here, or go on
      a.ready({ seconds: r.seconds || 0, from, onClose: toForm,
        question: "Do you want to add, edit or delete anything in the Curriculum?",
        actions: [
          { label: "Yes, edit the Curriculum", icon: ICON.pen, closes: true, run: toEdit },
          { label: "No, go to the Syllabus →", kind: "primary", run: async (e) => {
            const b = e.currentTarget;
            b.setAttribute("aria-busy", "true");
            await saveFirst();
            if (window.__stageHold) window.__stageHold();
            goTo(R.syllabus_url, "Opening the Syllabus…");
          } }
        ],
        links: [
          { label: "Preview", icon: ICON.eye, href: R.view_url, blank: true },
          { label: "Download", icon: ICON.down, href: R.docx_url, download: true }
        ] });
    }
    if (session.get(NO) !== "1") ask();
    return;
  }

  /* ---------- Syllabus: new courses, and the same course elsewhere ---------- */
  if (R.page === "prog_syllabus") {
    const shared = R.shared || [], fresh = R.new || [];
    if (!shared.length && !fresh.length) return;
    const toDo = shared.filter(c => !c.filled);
    const g = guide("rp-ask rp-syl", toDo.length
      ? `${shared.length} of this programme's courses are also taught in other programmes — replicate them? ` +
        `${fresh.length} ${fresh.length === 1 ? "is" : "are"} newly added: write ${fresh.length === 1 ? "it" : "them"} here.`
      : `Every course shared with another programme is written here. ${fresh.length} newly added course${fresh.length === 1 ? "" : "s"} to write.`);
    const cols = el("div", "rp-cols");
    // newly added courses
    const left = el("div", "rp-col");
    left.appendChild(el("h4", "rp-h", `Newly added courses (${fresh.length})`));
    const ul = el("ul", "rp-list");
    fresh.forEach(c => {
      const li = el("li", "rp-item" + (c.filled ? " is-filled" : ""));
      li.appendChild(el("span", "rp-dot", c.filled ? "✓" : "＋"));
      li.appendChild(el("span", "rp-code", c.course_code));
      li.appendChild(el("span", "rp-name", c.course_title || ""));
      ul.appendChild(li);
    });
    if (!fresh.length) ul.appendChild(el("li", "rp-none", "None — every course is in another programme too."));
    left.appendChild(ul);
    // the same course in other programmes
    const right = el("div", "rp-col");
    right.appendChild(el("h4", "rp-h", `Same course in other programmes (${shared.length})`));
    const ul2 = el("ul", "rp-list");
    const picks = new Map();
    shared.forEach(c => {
      const li = el("li", "rp-item" + (c.filled ? " is-filled" : ""));
      li.appendChild(el("span", "rp-dot", c.filled ? "✓" : "⇄"));
      li.appendChild(el("span", "rp-code", c.course_code));
      li.appendChild(el("span", "rp-name", c.course_title || ""));
      let source = c.from[0].code;
      if (c.from.length > 1) {
        const s = el("select", "rp-from");
        s.setAttribute("aria-label", `Replicate ${c.course_code} from`);
        c.from.forEach(f => { const o = el("option", null, "from " + f.code); o.value = f.code; s.appendChild(o); });
        s.addEventListener("change", () => { source = s.value; picks.set(c.course_code, source); });
        li.appendChild(s);
      } else {
        li.appendChild(el("span", "rp-from-one", "from " + source));
      }
      picks.set(c.course_code, source);
      const one = btn("btn-ghost btn-sm rp-one", c.filled ? "Replace" : "Replicate");
      one.addEventListener("click", () => run([{ course_code: c.course_code, source: picks.get(c.course_code) }],
        c.filled ? "replace" : "keep"));
      li.appendChild(one);
      ul2.appendChild(li);
    });
    if (!shared.length) ul2.appendChild(el("li", "rp-none", "No course of this programme is in another programme."));
    right.appendChild(ul2);
    cols.appendChild(left); cols.appendChild(right);
    g.body.appendChild(cols);
    const acts = el("div", "rp-acts");
    let mode = "keep";
    if (shared.some(c => c.filled) && toDo.length) {
      const m = el("label", "rp-mode");
      const r = el("input"); r.type = "checkbox";
      r.addEventListener("change", () => { mode = r.checked ? "replace" : "keep"; });
      m.appendChild(r);
      m.appendChild(el("span", null, "Start over — replace the courses already written here too"));
      acts.appendChild(m);
    }
    const all = btn("btn-gold", toDo.length ? `Replicate all ${toDo.length}` : "Replicate all again");
    if (!shared.length) all.hidden = true;
    const hide = btn("btn-ghost", "Hide");
    acts.appendChild(all); acts.appendChild(hide);
    g.body.appendChild(acts);
    hide.addEventListener("click", () => { session.set(NO, "1"); g.box.remove(); });
    all.addEventListener("click", () => run(shared.map(c => ({ course_code: c.course_code, source: picks.get(c.course_code) })),
      toDo.length ? mode : "replace"));
    /* the copy: in the Replicate animation (Bo jumps while it is made, then
       the page fills with the courses as copied); then the page opens again
       with them. Without the animation: the reload and the big screen. */
    async function run(list, how) {
      const lock = on => g.box.querySelectorAll("button, select, input").forEach(b => { b.disabled = on; });
      lock(true);
      const a = anim("s");
      if (!a) {
        g.img.classList.add("is-working");
        g.say(`Replicating ${list.length} course${list.length === 1 ? "" : "s"}…`);
      }
      await saveFirst();
      let r;
      try { r = await post(R.url, { courses: list, mode: how }); }
      catch (e) { r = { ok: false, error: "No answer from the portal. Try again." }; }
      g.img.classList.remove("is-working");
      if (!(r.ok && r.result === "copied")) {
        const why = r.detail || r.error || "Nothing was copied.";
        lock(false);
        if (a) failWith(a, r, () => run(list, how)); else g.say(why);
        return;
      }
      if (window.__stageHold) window.__stageHold();
      const from = [...new Set(list.map(x => x.source))].join(", ");
      const codes = r.courses && r.courses.length ? r.courses : list.map(x => x.course_code);
      const first = codes[0] ? "#course-" + encodeURIComponent(codes[0]) : "";
      let d = null;
      if (a && window.__stageLoad) { try { d = await pageData(); } catch (e) { d = null; } }
      if (!a || !d) {
        location.href = location.pathname + `?replicated=${encodeURIComponent(from)}&saved=${r.seconds || 0}` +
          `&n=${codes.length}` + (r.mapping === false ? "&map=0" : "") + first;
        return;
      }
      session.set(NO, "1");
      window.__stageLoad(d);              // the courses are in the page now
      // Bo becomes a pen and writes each course in turn, part by part
      const titles = {};
      shared.concat(fresh).forEach(c => { titles[c.course_code] = c.course_title || ""; });
      const last = await a.writeCourses(codes, { titles });
      const here = location.pathname + location.search;
      const at = code => here + (code ? "#course-" + encodeURIComponent(code) : "");
      // the page opens again at the course, so the list above shows what was copied
      a.ready({ seconds: r.seconds || 0, from, count: codes.length, mapping: r.mapping,
        onClose: () => goTo(at(last || codes[0]), "Opening the courses…"), actions: [
        { label: codes[0] ? `Continue with ${codes[0]} →` : "Continue →", kind: "primary",
          run: () => goTo(at(codes[0]), codes[0] ? `Opening ${codes[0]}…` : "Opening the courses…") }
      ], links: [
        { label: "Preview", icon: ICON.eye, href: R.view_url, blank: true },
        { label: "Download", icon: ICON.down, href: R.docx_url, download: true }
      ] });
    }
    if (session.get(NO) === "1") {
      // hidden this visit: a small way back to it
      const show = btn("btn-ghost btn-sm rp-show", "⇄ Replicate courses from other programmes");
      show.addEventListener("click", () => { show.replaceWith(g.box); });
      mount(show);
    } else {
      mount(g.box);
    }
  }
})();
