/* Fill one programme from another, step by step.
   A department fills one programme fully, then opens the next: the folder
   mascot offers to fill it from the programme already done. Nothing is
   copied until it is asked; if the programme has something already, the
   department chooses to replace it or keep it. Then each part is filled in
   turn — Curriculum, each batch's Syllabus, Course Revision, the skill
   mapping — with Stop, and Continue later from where it stopped.
   Server: app/programme_fill.py, /department/api/programme/<code>/fill… */
(function () {
  "use strict";
  const CTX = window.STAGE_CTX || {};
  const F = CTX.fill_from;
  if (!F || !F.sources) return;
  const MASCOT = (CTX.urls && CTX.urls.static ? CTX.urls.static : "/static/") + "img/folder-mascot.png";
  const csrf = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  const reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const PACE = reduce ? 150 : 900;           // ms a step stays on screen at least, so it can be seen

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }
  const btn = (cls, text) => { const b = el("button", "btn " + cls, text); b.type = "button"; return b; };
  const post = (url, body) => fetch(url, {
    method: "POST", headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
    body: JSON.stringify(body || {})
  }).then(r => r.json());
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const nameOf = code => ((F.sources || []).find(s => s.code === code) || {}).name || code;
  const shortName = n => String(n || "").replace(/\s*\(.*$/, "").slice(0, 60);
  const store = {
    get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private window */ } }
  };
  const DISMISS = "pf-not-now:" + F.programme;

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

  /* ---------- the fill window ---------- */
  function open(opts) {
    opts = opts || {};
    let source = opts.source || (F.job && F.job.source) || (F.sources[0] || {}).code;
    let mode = (F.job && F.job.mode) || "keep";
    let steps = [], stopAsked = false, running = false;
    let done = new Set(opts.resume && F.job ? F.job.done || [] : []);

    const shade = el("div", "pf-shade");
    const win = el("div", "pf-win");
    win.setAttribute("role", "dialog");
    win.setAttribute("aria-modal", "true");
    const close = el("button", "pf-x", "×");
    close.type = "button"; close.setAttribute("aria-label", "Close");
    win.appendChild(close);

    // the stage: two folders, papers flying from one to the other
    const scene = el("div", "pf-scene");
    const from = el("div", "pf-folder pf-from");
    const fromName = el("strong", null, "");
    from.appendChild(el("span", "pf-folder-tab"));
    const fromLabel = el("span", "pf-folder-label", "From");
    from.appendChild(fromLabel);
    from.appendChild(fromName);
    const lane = el("div", "pf-lane");
    for (let i = 0; i < 5; i++) {
      const sheet = el("i", "pf-sheet");
      sheet.style.setProperty("--n", i);
      lane.appendChild(sheet);
    }
    const to = el("div", "pf-folder pf-to");
    to.appendChild(el("span", "pf-folder-tab"));
    to.appendChild(el("span", "pf-folder-label", "To · " + F.programme));
    to.appendChild(el("strong", null, shortName(F.name)));
    scene.appendChild(from); scene.appendChild(lane); scene.appendChild(to);
    const guide = el("div", "pf-guide");
    const mascot = el("img", "pf-mascot pf-mascot-big");
    mascot.src = MASCOT; mascot.alt = "";
    const say = el("p", "pf-say pf-say-big", "");
    guide.appendChild(mascot);
    const bubble = el("div", "pf-bubble pf-bubble-big");
    bubble.appendChild(say);
    guide.appendChild(bubble);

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

    const modes = el("div", "pf-modes");
    modes.hidden = true;
    const modeQ = el("p", "pf-mode-q", "");
    modes.appendChild(modeQ);
    [["keep", "Keep what is there — fill only what is empty"], ["replace", "Replace what is there with the copy"]].forEach(([v, text]) => {
      const lab = el("label", "pf-mode");
      const r = el("input");
      r.type = "radio"; r.name = "pf-mode"; r.value = v;
      r.addEventListener("change", () => { mode = v; paintSteps(); });
      lab.appendChild(r);
      lab.appendChild(el("span", null, text));
      modes.appendChild(lab);
    });

    const list = el("ol", "pf-steps");
    const bar = el("div", "pf-bar");
    const fill = el("i");
    bar.appendChild(fill);
    const foot = el("div", "pf-foot");
    const note = el("span", "pf-note small muted", "");
    const stop = btn("btn-ghost pf-stop", "Stop");
    const go = btn("btn-gold pf-go", "Start filling");
    stop.hidden = true;
    foot.appendChild(note);
    foot.appendChild(el("span", "spacer"));
    foot.appendChild(stop);
    foot.appendChild(go);

    win.appendChild(head);
    win.appendChild(guide);
    win.appendChild(scene);
    win.appendChild(modes);
    win.appendChild(list);
    win.appendChild(bar);
    win.appendChild(foot);
    shade.appendChild(win);
    document.body.appendChild(shade);
    requestAnimationFrame(() => shade.classList.add("is-in"));

    let changed = false;
    function shut() {
      if (running) { stopAsked = true; return; }
      shade.classList.remove("is-in");
      setTimeout(() => shade.remove(), 250);
      if (changed) location.reload();          // the page shows what was filled
    }
    close.addEventListener("click", shut);
    shade.addEventListener("click", e => { if (e.target === shade) shut(); });
    document.addEventListener("keydown", function esc(e) {
      if (e.key === "Escape" && document.body.contains(shade)) { shut(); }
      if (!document.body.contains(shade)) document.removeEventListener("keydown", esc);
    });

    const result = {};                         // key → {result, detail}
    let entered = false;                       // the rows rise in once, not at every repaint
    function paintSteps(now) {
      list.textContent = "";
      const enter = !entered && steps.length;
      if (enter) entered = true;
      steps.forEach((s, i) => {
        const li = el("li", "pf-step" + (enter ? " pf-step-in" : ""));
        li.style.setProperty("--i", i);
        const r = result[s.key];
        const state = r ? (r.result === "copied" || r.result === "merged" ? "is-done"
          : r.result === "error" ? "is-error" : "is-skip")
          : s.key === now ? "is-now" : done.has(s.key) ? "is-done" : "";
        if (state) li.classList.add(state);
        li.appendChild(el("span", "pf-tick"));
        const text = el("div", "pf-step-text");
        text.appendChild(el("strong", null, s.label));
        let sub = r ? r.detail
          : done.has(s.key) ? "Done before"
            : !s.source_has ? "Nothing in the source — skipped"
              : s.locked ? "Submitted here — left as it is"
                : s.target_has ? (mode === "replace" ? "Has something — will be replaced" : "Has something — kept, empty courses filled")
                  : "Empty — will be filled";
        text.appendChild(el("span", "pf-step-sub", sub));
        li.appendChild(text);
        list.appendChild(li);
      });
      const n = steps.filter(s => done.has(s.key) || result[s.key]).length;
      fill.style.width = steps.length ? Math.round(100 * n / steps.length) + "%" : "0";
    }

    function load() {
      go.disabled = true;
      say.textContent = "Let me look at both programmes…";
      return fetch(F.urls.info + "?source=" + encodeURIComponent(source)).then(r => r.json()).then(j => {
        if (!j.ok) { say.textContent = j.error || "Could not read the programmes."; return; }
        source = j.source;
        sel.value = source;
        fromName.textContent = shortName(nameOf(source));
        fromLabel.textContent = "From · " + source;
        steps = j.steps;
        if (!opts.resume || !F.job || F.job.source !== source) done = new Set();
        const clash = steps.filter(s => s.target_has && s.source_has && !s.locked && !done.has(s.key));
        modes.hidden = !clash.length;
        if (clash.length) {
          modeQ.textContent = `${shortName(F.name)} already has ${clash.map(s => s.label.replace(/ — .*/, "")).filter((x, i, a) => a.indexOf(x) === i).join(", ")}. Do you want to replace it?`;
          const r = modes.querySelector(`input[value="${mode}"]`);
          if (r) r.checked = true;
        }
        const left = steps.filter(s => !done.has(s.key)).length;
        say.textContent = done.size
          ? `We stopped after ${done.size} of ${steps.length} steps. Shall I carry on with the other ${left}?`
          : `I'll fill ${F.programme} from ${source} (${shortName(nameOf(source))}), one step at a time: ${steps.map(s => s.label.replace(/ — .*/, "")).filter((x, i, a) => a.indexOf(x) === i).join(" → ")}. You can stop me at any step.`;
        go.textContent = done.size ? "Continue" : "Start filling";
        go.disabled = !left;
        paintSteps();
      });
    }
    sel.addEventListener("change", () => { source = sel.value; done = new Set(); Object.keys(result).forEach(k => delete result[k]); load(); });

    async function run() {
      running = true;
      stopAsked = false;
      go.hidden = true; stop.hidden = false; stop.disabled = false; sel.disabled = true;
      modes.querySelectorAll("input").forEach(r => { r.disabled = true; });
      win.classList.add("is-running");
      if (!done.size) await post(F.urls.job, { action: "start", source, mode });
      for (const s of steps) {
        if (done.has(s.key) || result[s.key]) continue;
        if (stopAsked) break;
        paintSteps(s.key);
        say.textContent = `Copying ${s.label}…`;
        scene.classList.add("is-flying");
        const t0 = Date.now();
        let r;
        try {
          r = await post(F.urls.step, { source, key: s.key, mode });
        } catch (e) {
          r = { ok: false, error: "No answer from the portal." };
        }
        await wait(Math.max(0, PACE - (Date.now() - t0)));
        scene.classList.remove("is-flying");
        if (!r.ok) {
          result[s.key] = { result: "error", detail: r.error || "Could not copy this step." };
          paintSteps();
          stopAsked = true;
          break;
        }
        result[s.key] = { result: r.result, detail: r.detail };
        done.add(s.key);
        if (r.result === "copied" || r.result === "merged") {
          changed = true;
          to.classList.remove("is-got"); void to.offsetWidth; to.classList.add("is-got");
        }
        paintSteps();
      }
      running = false;
      win.classList.remove("is-running");
      stop.hidden = true;
      const left = steps.filter(s => !done.has(s.key)).length;
      if (left) {
        await post(F.urls.job, { action: "stop" });
        say.textContent = `Stopped. ${steps.length - left} of ${steps.length} steps done — open this again any time and press Continue.`;
        go.textContent = "Continue"; go.hidden = false; sel.disabled = false;
        note.textContent = "";
      } else {
        await post(F.urls.job, { action: "clear" });
        win.classList.add("is-finished");
        say.textContent = `All done! ${F.programme} is filled from ${source}. Check each part — its own semester, credits and CO-PO mapping — and save.`;
        go.textContent = "See it"; go.hidden = false;
        go.onclick = () => shut();
        note.textContent = "";
      }
    }
    go.addEventListener("click", () => { if (!running && go.textContent !== "See it") run(); });
    stop.addEventListener("click", () => {
      stopAsked = true;
      stop.disabled = true;
      say.textContent = "Stopping after this step…";
    });
    load();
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

  /* ---------- the mascot asks, on its own ---------- */
  const best = F.sources[0];
  const j = F.job;
  setTimeout(() => {
    if (CTX.readonly) return;
    if (j && (j.done || []).length) {
      ask(`We were filling ${shortName(F.name)} from ${shortName(nameOf(j.source))} and stopped after ${(j.done || []).length} step${(j.done || []).length === 1 ? "" : "s"}. Shall I carry on?`, [
        ["Continue", "btn-gold", () => open({ resume: true, source: j.source })],
        ["Not now", "btn-ghost", () => {}],
      ]);
    } else if (best && !F.begun && store.get(DISMISS) !== "1") {
      ask(`Hi! ${best.code} (${shortName(best.name)}) is already filled. Shall I fill ${F.programme} from it — Curriculum, every batch's Syllabus, Course Revision and the skill mapping — step by step?`, [
        ["Yes, fill it", "btn-gold", () => open({ source: best.code })],
        ["Not now", "btn-ghost", () => store.set(DISMISS, "1")],
      ]);
    }
  }, 900);
})();
