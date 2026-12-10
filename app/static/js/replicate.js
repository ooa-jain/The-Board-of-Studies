/* Replicate from another programme, a page at a time — with the folder
   mascot, who says each line aloud (the 🔊 button turns the voice off).

   Curriculum: "Do you want to replicate the Curriculum from a previous
   programme?" — one is chosen, only the Curriculum is copied, then "Yay! You
   saved 2 minutes… please check the Curriculum suits this programme."
   Syllabus: the newly added courses, and the courses also taught in another
   programme — replicate one, or all. Then each course, step by step (its
   content, skill mapping and revision, in stage.js).

   Server: app/programme_fill.py, /department/api/programme/<code>/replicate/… */
(function () {
  "use strict";
  const CTX = window.STAGE_CTX || {};
  const R = CTX.replicate;
  const MASCOT = (CTX.urls && CTX.urls.static ? CTX.urls.static : "/static/") + "img/folder-mascot.png";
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
  const local = {
    get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private window */ } }
  };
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

  /* ---------- the voice ---------- */
  const VOICE_KEY = "bos-voice";
  const canSpeak = "speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined";
  const voiceOn = () => canSpeak && local.get(VOICE_KEY) !== "off";
  function pickVoice() {
    const all = canSpeak ? speechSynthesis.getVoices() : [];
    return all.find(v => /en[-_]IN/i.test(v.lang)) || all.find(v => /^en/i.test(v.lang)) || null;
  }
  // words a voice reads better spelt out
  const spoken = t => String(t || "").replace(/%/g, " per cent").replace(/→/g, "").replace(/·/g, ",")
    .replace(/\s+/g, " ").trim();
  function say(text, force) {
    if (!canSpeak || (!voiceOn() && !force)) return false;
    try {
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(spoken(text));
      const v = pickVoice();
      if (v) { u.voice = v; u.lang = v.lang; } else u.lang = "en-IN";
      u.rate = 1;
      speechSynthesis.speak(u);
      return true;
    } catch (e) { return false; }
  }
  // the browser lets a page speak once it has been clicked
  const mayTalk = () => !navigator.userActivation || navigator.userActivation.hasBeenActive;

  /* The mascot and what it says: a speech bubble, a 🔊 toggle, and — when
     the page has not been clicked yet, so the browser keeps it quiet — a
     "Hear it" button. */
  function guide(cls, text) {
    const box = el("section", "rp-guide " + (cls || ""));
    box.setAttribute("aria-live", "polite");
    const img = el("img", "rp-mascot");
    img.src = MASCOT; img.alt = "";
    const bubble = el("div", "rp-bubble");
    const top = el("div", "rp-bubble-top");
    const words = el("p", "rp-say", text);
    top.appendChild(words);
    const tools = el("div", "rp-tools");
    if (canSpeak) {
      const hear = el("button", "rp-icon rp-hear", "▶");
      hear.type = "button"; hear.title = "Hear it"; hear.setAttribute("aria-label", "Hear what the mascot says");
      hear.addEventListener("click", () => { say(words.textContent, true); talk(img); });
      const mute = el("button", "rp-icon rp-mute");
      mute.type = "button";
      const paintMute = () => {
        mute.textContent = voiceOn() ? "🔊" : "🔇";
        mute.title = voiceOn() ? "Voice on — click to turn it off" : "Voice off — click to turn it on";
        mute.setAttribute("aria-pressed", voiceOn() ? "true" : "false");
      };
      mute.addEventListener("click", () => {
        local.set(VOICE_KEY, voiceOn() ? "off" : "on");
        if (!voiceOn()) speechSynthesis.cancel();
        paintMute();
      });
      paintMute();
      tools.appendChild(hear); tools.appendChild(mute);
    }
    top.appendChild(tools);
    bubble.appendChild(top);
    const body = el("div", "rp-body");
    bubble.appendChild(body);
    box.appendChild(img);
    box.appendChild(bubble);
    return { box, img, words, body,
      say(t) { words.textContent = t; if (mayTalk()) { say(t); talk(img); } } };
  }
  function talk(img) {
    if (reduce || !img) return;
    img.classList.remove("is-talking"); void img.offsetWidth; img.classList.add("is-talking");
    setTimeout(() => img.classList.remove("is-talking"), 2400);
  }
  function confetti(host) {
    if (reduce) return;
    const burst = el("div", "pf-confetti rp-confetti");
    for (let i = 0; i < 40; i++) {
      const p = el("i");
      p.style.setProperty("--x", (Math.random() * 100).toFixed(1) + "%");
      p.style.setProperty("--d", (Math.random() * 0.7).toFixed(2) + "s");
      p.style.setProperty("--r", Math.round(Math.random() * 360) + "deg");
      p.style.setProperty("--c", ["#2d63c8", "#22c08a", "#fde968", "#f472b6", "#a5e4f7"][i % 5]);
      burst.appendChild(p);
    }
    host.appendChild(burst);
    setTimeout(() => burst.remove(), 4000);
  }
  // "2 minutes 10 seconds"
  function duration(sec) {
    sec = Math.max(0, Math.round(Number(sec) || 0));
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    const part = (n, w) => n ? `${n} ${w}${n === 1 ? "" : "s"}` : "";
    return [part(h, "hour"), part(m, "minute"), h ? "" : part(s, "second")].filter(Boolean).join(" ") || "a few seconds";
  }

  // the mascot's lines in stage.js (each course's steps) go through here too
  window.BosVoice = {
    say(t) { if (mayTalk()) say(t); },
    cheer(t) {
      const g = guide("rp-float", t);
      document.body.appendChild(g.box);
      requestAnimationFrame(() => g.box.classList.add("is-in"));
      confetti(g.box);
      if (mayTalk()) { say(t); talk(g.img); }
      const ok = btn("btn-gold btn-sm", "Submit the Syllabus");
      ok.addEventListener("click", () => { g.box.remove(); const b = document.getElementById("btn-submit"); if (b) b.click(); });
      const later = btn("btn-ghost btn-sm", "Later");
      later.addEventListener("click", () => g.box.remove());
      g.body.appendChild(ok); g.body.appendChild(later);
    }
  };
  if (!R || CTX.readonly) return;

  const place = document.querySelector(".pflow-row") || document.getElementById("stage-form");
  const mount = node => {
    if (place && place.parentNode) place.parentNode.insertBefore(node, place.nextSibling);
    else document.body.prepend(node);
  };

  /* ---------- after a copy: "Yay! You saved …" ---------- */
  function yay(from, saved) {
    const onCur = R.page === "prog_curriculum";
    const g = guide("rp-yay",
      `Yay! You saved ${duration(saved)} by replicating from ${from}. ` + (onCur
        ? "Now check the Curriculum: is any course missing, or one that should be added for this programme? " +
          "Add only those — then go to the Syllabus."
        : "Now each course, one by one: click Extract skill mapping, then answer its revision."));
    if (onCur) {
      const go = el("a", "btn btn-gold btn-sm", "Go to the Syllabus →");
      go.href = R.syllabus_url;
      // save what is on the page, then go — without the browser's "Leave site?"
      go.addEventListener("click", async (e) => {
        e.preventDefault();
        go.setAttribute("aria-busy", "true");
        await saveFirst();
        if (window.__stageHold) window.__stageHold();
        location.href = R.syllabus_url;
      });
      g.body.appendChild(go);
    }
    const ok = btn("btn-ghost btn-sm", "OK");
    ok.addEventListener("click", () => g.box.remove());
    g.body.appendChild(ok);
    mount(g.box);
    confetti(g.box);
    setTimeout(() => g.say(g.words.textContent), 400);
    return g;
  }
  const q = new URLSearchParams(location.search);
  if (q.has("replicated")) {
    const from = q.get("replicated"), saved = q.get("saved");
    q.delete("replicated"); q.delete("saved");
    history.replaceState(null, "", location.pathname + (q.toString() ? "?" + q : "") + location.hash);
    yay(from, saved);
    return;
  }
  if (R.locked) return;

  /* ---------- the walk: the copy filled in box by box ----------
     The page takes what the portal now holds (its own data block, read from
     the page as it would open), then the mascot goes down the form box by box,
     each box filling as it passes — about 20 seconds, or "Finish now". */
  function pageData() {
    return fetch(location.pathname, { credentials: "same-origin" }).then(r => r.text()).then(html => {
      const m = html.match(/<script id="stage-data" type="application\/json">([\s\S]*?)<\/script>/);
      return m ? JSON.parse(m[1]) : null;
    });
  }
  function walk(from) {
    return new Promise(done => {
      const root = document.getElementById("sections") || document.getElementById("stage-form");
      const boxes = root ? [...root.querySelectorAll("input, textarea, select")].filter(b =>
        b.type !== "hidden" && b.type !== "checkbox" && b.type !== "radio" && b.type !== "file" &&
        b.offsetParent !== null && String(b.value || "").trim()) : [];
      if (!boxes.length || reduce) { done(); return; }
      const values = boxes.map(b => b.value);
      boxes.forEach(b => { b.value = ""; b.classList.add("rp-blank"); });
      const walker = el("img", "rp-walker");
      walker.src = MASCOT; walker.alt = "";
      document.body.appendChild(walker);
      const bar = el("div", "rp-walkbar");
      bar.setAttribute("role", "status");
      const said = el("span", "rp-walk-say", `Filling the Curriculum from ${from}, box by box…`);
      const count = el("span", "rp-walk-count", `0 of ${boxes.length}`);
      const skip = btn("btn-ghost btn-sm", "Finish now");
      bar.appendChild(said); bar.appendChild(count); bar.appendChild(skip);
      document.body.appendChild(bar);
      const total = Math.min(22000, Math.max(6000, boxes.length * 45));
      const t0 = performance.now();
      let at = 0, stop = false;
      skip.addEventListener("click", () => { stop = true; });
      const fill = k => {
        const b = boxes[k];
        b.value = values[k];
        b.classList.remove("rp-blank");
        b.classList.add("rp-filled");
        setTimeout(() => b.classList.remove("rp-filled"), 900);
      };
      const finish = () => {
        for (; at < boxes.length; at++) fill(at);
        boxes.forEach(b => b.classList.remove("rp-blank"));
        walker.remove(); bar.remove();
        done();
      };
      const step = now => {
        if (stop) { finish(); return; }
        const want = Math.min(boxes.length, Math.ceil(boxes.length * (now - t0) / total));
        for (; at < want; at++) fill(at);
        const cur = boxes[Math.max(0, at - 1)];
        if (cur) {
          const r = cur.getBoundingClientRect();
          if (r.top < 90 || r.bottom > innerHeight - 90) cur.scrollIntoView({ block: "center" });
          const r2 = cur.getBoundingClientRect();
          walker.style.transform = `translate(${Math.max(4, Math.min(innerWidth - 70, r2.left - 58))}px, ${Math.max(4, r2.top - 20)}px)`;
        }
        count.textContent = `${at} of ${boxes.length}`;
        if (at >= boxes.length) { setTimeout(finish, 350); return; }
        requestAnimationFrame(step);
      };
      say(`Filling the Curriculum from ${from}, box by box.`);
      requestAnimationFrame(step);
    });
  }

  const NO = "rp-no:" + R.programme + ":" + R.page;

  /* ---------- Curriculum: do you want to replicate? ---------- */
  if (R.page === "prog_curriculum") {
    // after "No thanks": a small way back to the question, this visit
    const later = box => {
      const show = btn("btn-ghost btn-sm rp-show", "⇄ Replicate the Curriculum from another programme");
      show.addEventListener("click", () => { session.set(NO, ""); show.replaceWith(box); });
      mount(show);
    };
    if (!(R.sources || []).length) {
      // nothing to copy from yet: the question still comes, and says why
      const g = guide("rp-ask", "Do you want to replicate the Curriculum from a previous programme? " +
        "No other programme has its Curriculum filled yet — fill this one here" +
        (R.test_url ? ", or choose the test programme in Department Information and replicate from it." : "."));
      const acts = el("div", "rp-acts");
      if (R.test_url) {
        const t = el("a", "btn btn-gold", "Choose the test programme");
        t.href = R.test_url;
        acts.appendChild(t);
      }
      const ok = btn("btn-ghost", "Fill it here");
      ok.addEventListener("click", () => { session.set(NO, "1"); g.box.remove(); later(g.box); });
      acts.appendChild(ok);
      g.body.appendChild(acts);
      if (session.get(NO) === "1") later(g.box); else mount(g.box);
      return;
    }
    const g = guide("rp-ask", "Do you want to replicate the Curriculum from a previous programme? " +
      "Choose one — only the Curriculum is copied, and you check it after.");
    const row = el("div", "rp-row");
    const lab = el("label", "rp-pick");
    lab.appendChild(el("span", null, "From"));
    const sel = el("select", "rp-select");
    R.sources.forEach(s => {
      const o = el("option", null, `${s.code} · ${shortName(s.name)} — ${s.courses} course${s.courses === 1 ? "" : "s"}${s.submitted ? " · submitted" : ""}`);
      o.value = s.code;
      sel.appendChild(o);
    });
    lab.appendChild(sel);
    row.appendChild(lab);
    g.body.appendChild(row);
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
      g.body.appendChild(modes);
    }
    const acts = el("div", "rp-acts");
    const go = btn("btn-gold", "Replicate the Curriculum");
    const no = btn("btn-ghost", "No thanks");
    acts.appendChild(go); acts.appendChild(no);
    g.body.appendChild(acts);
    no.addEventListener("click", () => { session.set(NO, "1"); g.box.remove(); later(g.box); });
    go.addEventListener("click", async () => {
      go.disabled = no.disabled = true;
      go.textContent = "Replicating…";
      g.img.classList.add("is-working");
      await saveFirst();
      let r;
      try { r = await post(R.url, { source: sel.value, mode }); }
      catch (e) { r = { ok: false, error: "No answer from the portal. Try again." }; }
      g.img.classList.remove("is-working");
      if (r.ok && (r.result === "copied" || r.result === "merged")) {
        if (window.__stageHold) window.__stageHold();
        const from = sel.value;
        let d = null;
        try { d = window.__stageLoad ? await pageData() : null; } catch (e) { d = null; }
        if (!d) {
          location.href = location.pathname + `?replicated=${encodeURIComponent(from)}&saved=${r.seconds || 0}`;
          return;
        }
        g.box.remove();
        window.__stageLoad(d);
        window.scrollTo({ top: 0 });
        await walk(from);
        window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
        yay(from, r.seconds || 0);
        return;
      }
      g.say(r.detail || r.error || "Nothing was copied.");
      go.disabled = no.disabled = false;
      go.textContent = "Replicate the Curriculum";
    });
    if (session.get(NO) === "1") later(g.box); else mount(g.box);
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
    async function run(list, how) {
      g.box.querySelectorAll("button, select, input").forEach(b => { b.disabled = true; });
      g.img.classList.add("is-working");
      g.say(`Replicating ${list.length} course${list.length === 1 ? "" : "s"}…`);
      await saveFirst();
      let r;
      try { r = await post(R.url, { courses: list, mode: how }); }
      catch (e) { r = { ok: false, error: "No answer from the portal. Try again." }; }
      g.img.classList.remove("is-working");
      if (r.ok && r.result === "copied") {
        if (window.__stageHold) window.__stageHold();
        const from = [...new Set(list.map(x => x.source))].join(", ");
        location.href = location.pathname + `?replicated=${encodeURIComponent(from)}&saved=${r.seconds || 0}` +
          (r.courses && r.courses[0] ? "#course-" + encodeURIComponent(r.courses[0]) : "");
        return;
      }
      g.say(r.detail || r.error || "Nothing was copied.");
      g.box.querySelectorAll("button, select, input").forEach(b => { b.disabled = false; });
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
