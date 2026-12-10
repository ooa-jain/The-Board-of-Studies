/* Fill one programme from another, in one click, on the pages themselves.
   A department fills one programme fully, then opens the next: the folder
   mascot offers to fill it from a programme already done. Nothing is copied
   until it is asked; if the programme has something already, the department
   chooses to replace it or keep it. Then the mascot walks the programme:
   each part is copied (Curriculum, the current Syllabus, each earlier
   batch's Syllabus, Course Revision, the skill mapping), its page opens, and
   the mascot hops from box to box as each is filled — "Time to go to the
   next batch!" — to a "Congratulations" at the end. Stop at any time;
   Continue later from where it stopped.
   Server: app/programme_fill.py, /department/api/programme/<code>/fill… */
(function () {
  "use strict";
  const CTX = window.STAGE_CTX || {};
  const F = CTX.fill_from;
  if (!F || !F.sources) return;
  const MASCOT = (CTX.urls && CTX.urls.static ? CTX.urls.static : "/static/") + "img/folder-mascot.png";
  const reduce = !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  const TOUR = "pf-tour:" + F.programme;          // the walk in progress, across page loads
  const DISMISS = "pf-not-now:" + F.programme;
  const MAX_BOXES = 14;                            // boxes the mascot visits on one page
  const HOP = reduce ? 120 : 480;                  // ms per box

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
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const nameOf = code => ((F.sources || []).find(s => s.code === code) || {}).name || code;
  const shortName = n => String(n || "").replace(/\s*\(.*$/, "").slice(0, 60);
  const short = label => String(label || "").replace(/ — .*/, "");
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private window */ } }
  };
  const tour = {
    get() { try { return JSON.parse(sessionStorage.getItem(TOUR) || "null"); } catch (e) { return null; } },
    set(v) { try { sessionStorage.setItem(TOUR, JSON.stringify(v)); } catch (e) { /* blocked */ } },
    clear() { try { sessionStorage.removeItem(TOUR); } catch (e) { /* fine */ } }
  };

  /* ---------- the mascot's question, at the corner of the page ---------- */
  function ask(text, actions) {
    const old = document.querySelector(".pf-ask");
    if (old) old.remove();
    const box = el("div", "pf-ask");
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", "Fill this programme from another");
    const img = el("img", "pf-mascot");
    img.src = MASCOT; img.alt = "";
    const bubble = el("div", "pf-bubble");
    bubble.appendChild(el("p", "pf-say", text));
    const row = el("div", "pf-ask-actions");
    actions.forEach(([label, cls, fn]) => {
      const b = btn(cls, label);
      b.addEventListener("click", () => { box.classList.add("is-leaving"); setTimeout(() => box.remove(), 250); fn(); });
      row.appendChild(b);
    });
    bubble.appendChild(row);
    box.appendChild(bubble);
    box.appendChild(img);
    document.body.appendChild(box);
    requestAnimationFrame(() => box.classList.add("is-in"));
  }

  /* ---------- choose where from, and keep or replace ---------- */
  function open(opts) {
    opts = opts || {};
    let source = opts.source || (F.job && F.job.source) || (F.sources[0] || {}).code;
    let mode = opts.mode || (F.job && F.job.mode) || "keep";
    let steps = [];
    let done = new Set(opts.resume && F.job ? F.job.done || [] : []);

    const shade = el("div", "pf-shade");
    const win = el("div", "pf-win");
    win.setAttribute("role", "dialog");
    win.setAttribute("aria-modal", "true");
    const close = el("button", "pf-x", "×");
    close.type = "button"; close.setAttribute("aria-label", "Close");
    win.appendChild(close);

    const head = el("div", "pf-head");
    head.appendChild(el("h3", "pf-title", `Fill ${F.programme} · ${shortName(F.name)} from another programme`));
    const pick = el("label", "pf-pick");
    pick.appendChild(el("span", null, "From"));
    const sel = el("select", "pf-select");
    F.sources.forEach(s => {
      const o = el("option", null, `${s.code} · ${shortName(s.name)} — ${s.done ? s.done + " submitted, " : ""}${s.filled} part${s.filled === 1 ? "" : "s"} filled`);
      o.value = s.code;
      sel.appendChild(o);
    });
    pick.appendChild(sel);
    head.appendChild(pick);

    const guide = el("div", "pf-guide");
    const mascot = el("img", "pf-mascot pf-mascot-big");
    mascot.src = MASCOT; mascot.alt = "";
    const bubble = el("div", "pf-bubble pf-bubble-big");
    const say = el("p", "pf-say pf-say-big", "");
    bubble.appendChild(say);
    guide.appendChild(mascot);
    guide.appendChild(bubble);

    const scene = el("div", "pf-scene");
    const from = el("div", "pf-folder pf-from");
    from.appendChild(el("span", "pf-folder-tab"));
    const fromLabel = el("span", "pf-folder-label", "From");
    const fromName = el("strong", null, "");
    from.appendChild(fromLabel); from.appendChild(fromName);
    const lane = el("div", "pf-lane");
    for (let i = 0; i < 5; i++) { const sh = el("i", "pf-sheet"); sh.style.setProperty("--n", i); lane.appendChild(sh); }
    const to = el("div", "pf-folder pf-to");
    to.appendChild(el("span", "pf-folder-tab"));
    to.appendChild(el("span", "pf-folder-label", "To · " + F.programme));
    to.appendChild(el("strong", null, shortName(F.name)));
    scene.appendChild(from); scene.appendChild(lane); scene.appendChild(to);
    scene.classList.add("is-flying");

    const modes = el("div", "pf-modes");
    modes.hidden = true;
    const modeQ = el("p", "pf-mode-q", "");
    modes.appendChild(modeQ);
    [["keep", "Carry on from where I left — keep what I filled or edited, fill only what is empty"],
      ["replace", "Start over — replace everything with the copy"]].forEach(([v, text]) => {
      const lab = el("label", "pf-mode");
      const r = el("input");
      r.type = "radio"; r.name = "pf-mode"; r.value = v;
      r.addEventListener("change", () => { mode = v; paint(); });
      lab.appendChild(r);
      lab.appendChild(el("span", null, text));
      modes.appendChild(lab);
    });
    const list = el("ol", "pf-steps");
    const foot = el("div", "pf-foot");
    const go = btn("btn-gold pf-go", "Fill it — one click");
    foot.appendChild(el("span", "pf-note small muted", "I walk each page and fill it box by box. You can stop at any step."));
    foot.appendChild(el("span", "spacer"));
    foot.appendChild(go);

    [head, guide, scene, modes, list, foot].forEach(x => win.appendChild(x));
    shade.appendChild(win);
    document.body.appendChild(shade);
    requestAnimationFrame(() => shade.classList.add("is-in"));
    const shut = () => { shade.classList.remove("is-in"); setTimeout(() => shade.remove(), 250); };
    close.addEventListener("click", shut);
    shade.addEventListener("click", e => { if (e.target === shade) shut(); });
    document.addEventListener("keydown", function esc(e) {
      if (!document.body.contains(shade)) { document.removeEventListener("keydown", esc); return; }
      if (e.key === "Escape") shut();
    });

    let entered = false;
    function paint() {
      list.textContent = "";
      const enter = !entered && steps.length;
      if (enter) entered = true;
      steps.forEach((s, i) => {
        const li = el("li", "pf-step" + (enter ? " pf-step-in" : "") + (done.has(s.key) ? " is-done" : !s.source_has || s.locked ? " is-skip" : ""));
        li.style.setProperty("--i", i);
        li.appendChild(el("span", "pf-tick"));
        const text = el("div", "pf-step-text");
        text.appendChild(el("strong", null, s.label));
        text.appendChild(el("span", "pf-step-sub", done.has(s.key) ? "Done before"
          : !s.source_has ? "Nothing in the source — skipped"
            : s.locked ? "Submitted here — left as it is"
              : s.target_has ? (mode === "replace" ? "Has something — will be replaced" : "Has something — kept, empty courses filled")
                : "Empty — will be filled"));
        li.appendChild(text);
        list.appendChild(li);
      });
    }
    function load() {
      go.disabled = true;
      say.textContent = "Let me look at both programmes…";
      return fetch(F.urls.info + "?source=" + encodeURIComponent(source)).then(r => r.json()).then(j => {
        if (!j.ok) { say.textContent = j.error || "Could not read the programmes."; return; }
        source = j.source; sel.value = source;
        fromLabel.textContent = "From · " + source;
        fromName.textContent = shortName(nameOf(source));
        steps = j.steps;
        if (!opts.resume || !F.job || F.job.source !== source) done = new Set();
        const clash = steps.filter(s => s.target_has && s.source_has && !s.locked && !done.has(s.key));
        modes.hidden = !clash.length;
        if (clash.length) {
          modeQ.textContent = `${F.programme} already has ${[...new Set(clash.map(s => short(s.label)))].join(", ")} filled. Start over, or carry on from where you left?`;
          const r = modes.querySelector(`input[value="${mode}"]`);
          if (r) r.checked = true;
        }
        const left = steps.filter(s => !done.has(s.key));
        say.textContent = done.size
          ? `We stopped after ${done.size} of ${steps.length} steps. Shall I carry on with the other ${left.length}?`
          : `I'll walk ${F.programme} page by page and fill every box from ${source}: ${[...new Set(steps.map(s => short(s.label)))].join(" → ")}.`;
        go.textContent = done.size ? "Continue filling" : "Fill it — one click";
        go.disabled = !left.length;
        paint();
      });
    }
    sel.addEventListener("change", () => { source = sel.value; done = new Set(); load(); });
    go.addEventListener("click", async () => {
      go.disabled = true;
      say.textContent = "Here we go!";
      // anything typed on this page is saved first, so nothing is lost
      if (window.__stageSave) { try { await window.__stageSave(); } catch (e) { /* carry on */ } }
      if (!done.size) await post(F.urls.job, { action: "start", source, mode });
      tour.set({ source, mode, steps, i: 0, done: [...done], results: {}, phase: "copy" });
      shut();
      setTimeout(run, 300);
    });
    load();
  }

  /* ---------- the walk ---------- */
  let guide = null;                                  // the mascot that walks the page
  let stopAsked = false;
  function companion() {
    if (guide) return guide;
    const wrap = el("div", "pf-walk");
    wrap.setAttribute("role", "status");
    wrap.setAttribute("aria-live", "polite");
    const img = el("img", "pf-walker");
    img.src = MASCOT; img.alt = "";
    const card = el("div", "pf-walk-card");
    const say = el("p", "pf-walk-say", "");
    const meta = el("div", "pf-walk-meta");
    const count = el("span", "pf-walk-count", "");
    const bar = el("div", "pf-walk-bar");
    const fill = el("i");
    bar.appendChild(fill);
    const stop = btn("btn-ghost btn-sm pf-walk-stop", "Stop");
    meta.appendChild(count); meta.appendChild(bar); meta.appendChild(stop);
    card.appendChild(say); card.appendChild(meta);
    wrap.appendChild(card);
    document.body.appendChild(wrap);
    document.body.appendChild(img);
    requestAnimationFrame(() => wrap.classList.add("is-in"));
    stop.addEventListener("click", () => { stopAsked = true; stop.disabled = true; say.textContent = "Stopping…"; });
    guide = { wrap, img, say, count, fill, stop };
    parkWalker();
    return guide;
  }
  function parkWalker() {
    if (!guide) return;
    const r = guide.wrap.getBoundingClientRect();
    moveWalker(r.left + 6, r.top - 70);
  }
  function moveWalker(x, y) {
    if (!guide) return;
    guide.img.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px)`;
    guide.img.classList.remove("is-hop"); void guide.img.offsetWidth; guide.img.classList.add("is-hop");
  }
  function progress(st) {
    const c = companion();
    const n = st.steps.length;
    const at = Math.min(st.i, n);
    c.count.textContent = `Step ${Math.min(at + 1, n)} of ${n}`;
    c.fill.style.width = Math.round(100 * at / Math.max(1, n)) + "%";
  }

  // the boxes on this page with something in them, a handful spread over the page, in order
  function boxes() {
    const form = document.getElementById("stage-form") || document.body;
    const all = [...form.querySelectorAll("input:not([type=hidden]):not([type=radio]):not([type=checkbox]):not([type=file]):not([type=search]), textarea, select")]
      .filter(n => n.offsetParent !== null && !n.closest(".pf-win, .pf-walk, .syl-nav")
        && String(n.value || "").trim());
    if (all.length <= MAX_BOXES) return all;
    const out = [];
    for (let k = 0; k < MAX_BOXES; k++) out.push(all[Math.round(k * (all.length - 1) / (MAX_BOXES - 1))]);
    return [...new Set(out)];
  }
  async function walkPage(step) {
    const c = companion();
    const list = boxes();
    c.say.textContent = list.length ? `Filling ${step.label}… box by box.` : `${step.label} is filled.`;
    for (const n of list) {
      if (stopAsked) return false;
      n.scrollIntoView({ block: "center", behavior: reduce ? "auto" : "smooth" });
      await wait(reduce ? 60 : 260);
      const r = n.getBoundingClientRect();
      moveWalker(Math.min(window.innerWidth - 84, r.right + 4), Math.max(8, r.top - 34));
      n.classList.add("pf-typing");
      await wait(HOP);
      n.classList.remove("pf-typing");
      n.classList.add("pf-filled");
    }
    const chips = [...document.querySelectorAll(".syl-course")];
    if (chips.length) {
      (chips[0].closest(".syl-courses") || chips[0]).scrollIntoView({ block: "center", behavior: reduce ? "auto" : "smooth" });
      await wait(reduce ? 60 : 350);
      c.say.textContent = `Every course of ${short(step.label)} — ${chips.length} of them — filled.`;
      for (const ch of chips.slice(0, 12)) {
        if (stopAsked) return false;
        const r = ch.getBoundingClientRect();
        moveWalker(r.left + r.width / 2 - 34, Math.max(8, r.top - 58));
        ch.classList.add("pf-filled");
        await wait(reduce ? 40 : 160);
      }
    }
    return true;
  }
  function nextWords(step, next) {
    if (/earlier batch/.test(next.label)) return `${short(step.label)} done! Time to go to the next batch — ${next.label.replace(/.*earlier batch /, "")}!`;
    if (next.key === "skills") return `${short(step.label)} done! Now the skill mapping — the colours on every module.`;
    return `${short(step.label)} done! Time to go to the ${short(next.label)}.`;
  }

  async function run() {
    const st = tour.get();
    if (!st) return;
    const c = companion();
    stopAsked = false;
    c.stop.disabled = false;
    while (st.i < st.steps.length) {
      progress(st);
      const step = st.steps[st.i];
      if (st.phase === "copy") {
        if (stopAsked) return stopped(st);
        if (st.done.includes(step.key)) { st.i += 1; tour.set(st); continue; }
        if (!step.source_has || step.locked) {
          c.say.textContent = !step.source_has ? `${step.label}: nothing in ${st.source} — skipping.` : `${step.label} is submitted here — left as it is.`;
          await wait(reduce ? 300 : 1100);
          st.done.push(step.key); st.i += 1; tour.set(st);
          continue;
        }
        c.say.textContent = `Copying ${step.label} from ${st.source}…`;
        c.img.classList.add("is-working");
        let r;
        try { r = await post(F.urls.step, { source: st.source, key: step.key, mode: st.mode }); }
        catch (e) { r = { ok: false, error: "No answer from the portal." }; }
        c.img.classList.remove("is-working");
        if (!r.ok) { c.say.textContent = r.error || "Could not copy this step."; return stopped(st, true); }
        st.results[step.key] = r.detail || r.result;
        st.done.push(step.key);
        st.phase = "walk";
        tour.set(st);
        // its page opens with what was copied, and the walk goes on there
        c.say.textContent = `${step.label}: ${r.detail || r.result}. Opening it…`;
        await wait(reduce ? 200 : 700);
        if (window.__stageHold) window.__stageHold();
        location.href = step.url;
        return;
      }
      // phase "walk": this page shows the step just copied
      const ok = await walkPage(step);
      if (!ok) { st.i += 1; st.phase = "copy"; tour.set(st); return stopped(st); }
      const next = st.steps.slice(st.i + 1).find(s => s.source_has && !s.locked && !st.done.includes(s.key));
      st.i += 1; st.phase = "copy"; tour.set(st);
      progress(st);
      if (next) {
        c.say.textContent = nextWords(step, next);
        c.wrap.classList.add("is-cheer");
        await wait(reduce ? 500 : 1600);
        c.wrap.classList.remove("is-cheer");
      }
    }
    finish(st);
  }
  async function stopped(st, failed) {
    tour.clear();
    try { await post(F.urls.job, { action: "stop" }); } catch (e) { /* the job keeps its steps */ }
    const c = companion();
    if (!failed) c.say.textContent = `Stopped after ${st.done.length} of ${st.steps.length} steps. Use “Fill from another programme” to continue any time.`;
    c.stop.textContent = "Close";
    c.stop.disabled = false;
    c.stop.onclick = () => { c.wrap.remove(); c.img.remove(); guide = null; };
  }
  async function finish(st) {
    tour.clear();
    try { await post(F.urls.job, { action: "clear" }); } catch (e) { /* nothing left to do */ }
    if (guide) { guide.wrap.remove(); guide.img.remove(); guide = null; }
    const shade = el("div", "pf-shade pf-congrats-shade");
    const box = el("div", "pf-win pf-congrats");
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    if (!reduce) {
      const burst = el("div", "pf-confetti");
      for (let i = 0; i < 36; i++) {
        const p = el("i");
        p.style.setProperty("--x", (Math.random() * 100).toFixed(1) + "%");
        p.style.setProperty("--d", (Math.random() * 0.7).toFixed(2) + "s");
        p.style.setProperty("--r", Math.round(Math.random() * 360) + "deg");
        p.style.setProperty("--c", ["#2d63c8", "#22c08a", "#fde968", "#f472b6", "#a5e4f7"][i % 5]);
        burst.appendChild(p);
      }
      box.appendChild(burst);
    }
    const img = el("img", "pf-mascot pf-mascot-big pf-cheer");
    img.src = MASCOT; img.alt = "";
    box.appendChild(img);
    box.appendChild(el("h3", "pf-title", "Congratulations!"));
    box.appendChild(el("p", "pf-congrats-text",
      `${F.programme} is filled from ${st.source} — every part, in one click. Now check each part and edit it for this programme: its own semesters, credits, course codes and CO-PO mapping.`));
    const ul = el("ul", "pf-congrats-list");
    st.steps.forEach(s => { if (st.results[s.key]) ul.appendChild(el("li", null, `${s.label} — ${st.results[s.key]}`)); });
    box.appendChild(ul);
    const row = el("div", "pf-foot");
    row.appendChild(el("span", "spacer"));
    const ok = btn("btn-ghost", "Close");
    ok.addEventListener("click", () => { shade.classList.remove("is-in"); setTimeout(() => shade.remove(), 250); });
    const check = btn("btn-gold", "Check the Curriculum");
    check.addEventListener("click", () => { location.href = st.steps[0].url; });
    row.appendChild(ok); row.appendChild(check);
    box.appendChild(row);
    shade.appendChild(box);
    document.body.appendChild(shade);
    requestAnimationFrame(() => shade.classList.add("is-in"));
  }

  /* ---------- the direct button beside the programme's parts ---------- */
  const row = document.querySelector(".pflow-row");
  if (row && !CTX.readonly) {
    const b = el("button", "pf-launch");
    b.type = "button";
    const i = el("img"); i.src = MASCOT; i.alt = "";
    b.appendChild(i);
    b.appendChild(el("span", null, "Fill from another programme"));
    b.addEventListener("click", () => open({ resume: !!(F.job && (F.job.done || []).length) }));
    row.appendChild(b);
  }

  /* ---------- on this page: a walk going on, or the mascot asks ---------- */
  if (tour.get()) {
    setTimeout(run, 500);
    return;
  }
  const best = F.sources[0];
  const j = F.job;
  // a programme already begun is asked once each time the portal is opened
  const ASKED = "pf-asked:" + F.programme;
  const asked = {
    get() { try { return sessionStorage.getItem(ASKED) === "1"; } catch (e) { return false; } },
    set() { try { sessionStorage.setItem(ASKED, "1"); } catch (e) { /* fine */ } }
  };
  setTimeout(() => {
    if (CTX.readonly) return;
    if (j && (j.done || []).length) {
      ask(`We were filling ${F.programme} from ${j.source} and stopped after ${(j.done || []).length} step${(j.done || []).length === 1 ? "" : "s"}. Carry on from where we stopped, or start over?`, [
        ["Continue", "btn-gold", () => open({ resume: true, source: j.source })],
        ["Start over", "btn-ghost", () => open({ source: j.source, mode: "replace" })],
        ["Not now", "btn-ghost", () => {}],
      ]);
    } else if (best && F.begun && !asked.get()) {
      ask(`You have started filling ${F.programme}. Shall I help? I can copy from a programme you filled before — ${best.code} (${shortName(best.name)}) or any other you choose. You decide: start over, or carry on from where you left and keep what you edited.`, [
        ["Help me fill it", "btn-gold", () => { asked.set(); open({ source: best.code }); }],
        ["Not now", "btn-ghost", () => asked.set()],
      ]);
    } else if (best && !F.begun && store.get(DISMISS) !== "1") {
      ask(`Hi! ${best.code} (${shortName(best.name)}) is already filled. Shall I fill ${F.programme} from it — Curriculum, every batch's Syllabus, Course Revision and the skill mapping — in one click?`, [
        ["Yes, fill it", "btn-gold", () => open({ source: best.code })],
        ["Not now", "btn-ghost", () => store.set(DISMISS, "1")],
      ]);
    }
  }, 900);
})();
