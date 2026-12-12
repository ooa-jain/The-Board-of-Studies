/* The Replicate animation (replicate.js uses it; styles in bos.css).

   Every step follows what really happens — nothing "done" shows before the
   portal has copied and the copy has been read back:

     const a = BosReplicate.start("c" | "s", {from})
         the white stage at once: Bo jumps, "Preparing your curriculum…"
         (while the page saves and the copy is made)
     a.fail(message, {retry, onClose, title})
         it did not copy: the portal's own words, Try again, Close
     await a.write({root})
         the copy is in the form already (stage.js __stageLoad); the stage
         lifts, Bo becomes a pen and writes it into the REAL page, section by
         section: words type in, table rows come one by one. Finish now ends it.
     await a.writeCourses(codes, {titles})
         the Syllabus: each copied course opened in turn (__openSheet) and
         written part by part — the first at full pace, the rest quicker.
         Skip this course / Finish all now.
     a.ready({seconds, from, count, mapping, question, actions, links, onClose})
         the pen lifts; a card at the foot of the page: a burst, Bo hops,
         "Your curriculum is ready!", the question and its answers (one that
         `closes` puts the card away first), and small links under them

   The writing only changes what the boxes SHOW (their values are blanked and
   typed back); what the page holds and saves is never touched, and whatever
   happens, every box ends up as it was loaded (restoreAll, in a finally).

   With reduced motion: no pen, no typing — the filled page shows at once. */
(function () {
  "use strict";
  if (window.BosReplicate) return;
  const reduce = !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }
  const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const sleep = ms => new Promise(ok => setTimeout(ok, ms));
  const frame = () => new Promise(ok => requestAnimationFrame(() => ok()));
  function duration(sec) {
    sec = Math.max(0, Math.round(Number(sec) || 0));
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    const part = (n, w) => n ? plural(n, w) : "";
    return [part(h, "hour"), part(m, "minute"), h ? "" : part(s, "second")].filter(Boolean).join(" ") || "a few seconds";
  }
  function fillButtons(box, list) {
    box.textContent = "";
    (list || []).forEach(b => {
      const n = b.href ? el("a", "bos-btn bos-btn-" + (b.kind || "ghost"), b.label) : el("button", "bos-btn bos-btn-" + (b.kind || "ghost"), b.label);
      if (b.href) { n.href = b.href; if (b.download) n.setAttribute("download", ""); if (b.blank) { n.target = "_blank"; n.rel = "noopener"; } }
      else n.type = "button";
      if (b.icon) n.insertAdjacentHTML("afterbegin", b.icon);
      if (b.run) n.addEventListener("click", e => { if (!b.href) e.preventDefault(); b.run(e); });
      box.appendChild(n);
    });
  }
  function sparksAround(host, n, far) {
    if (reduce) return;
    const sparks = el("div", "bra-sparks");
    sparks.setAttribute("aria-hidden", "true");
    for (let i = 0; i < n; i++) {
      const s = el("i");
      const a = (Math.PI * 2 * i) / n + Math.random() * .3, dist = far * (.55 + Math.random() * .7);
      s.style.setProperty("--dx", `${Math.cos(a) * dist}px`);
      s.style.setProperty("--dy", `${Math.sin(a) * dist}px`);
      s.style.animationDelay = `${Math.random() * 120}ms`;
      sparks.appendChild(s);
    }
    host.appendChild(sparks);
    setTimeout(() => sparks.remove(), 1600);
  }

  /* ------------------------------------------- what is written, in order
     The Curriculum: its sections. A syllabus course: each part (the table
     under a heading). In each: a text box is typed in; a select or a value
     from the Curriculum comes in; a row of a big table (more than 3 boxes —
     the semester scheme, the CO-PO mapping) comes in whole. */
  const BOXES = "input, textarea, select";
  const isBox = b => !["hidden", "checkbox", "radio", "file", "button", "submit", "image", "reset"].includes(b.type) &&
    b.offsetParent !== null;
  const hasValue = b => String(b.value == null ? "" : b.value).trim() !== "";
  function unitsOf(g) {
    const big = new Set();
    g.querySelectorAll("tr").forEach(tr => { if ([...tr.querySelectorAll(BOXES)].filter(isBox).length > 3) big.add(tr); });
    const out = [];
    const walk = n => {
      for (const c of n.children) {
        if (big.has(c)) { if ([...c.querySelectorAll(BOXES)].some(b => isBox(b) && hasValue(b))) out.push({ k: "row", el: c }); continue; }
        if (c.matches("input, textarea")) { if (isBox(c) && hasValue(c)) out.push({ k: "type", el: c, v: c.value }); continue; }
        if (c.matches("select")) { if (isBox(c) && hasValue(c)) out.push({ k: "show", el: c }); continue; }
        if (c.matches(".sh-auto")) { const t = c.textContent.trim(); if (t && t !== "—") out.push({ k: "show", el: c }); continue; }
        walk(c);
      }
    };
    walk(g);
    return out;
  }
  const clean = t => String(t || "").replace(/\b(Expand|Collapse)\b/g, "").replace(/\(optional\)/i, "").replace(/:\s*$/, "").replace(/\s+/g, " ").trim();
  function partLabel(t) {
    const lab = t.querySelector(".sh-lab");
    const s = clean(lab ? lab.textContent : "");
    if (/^Module/i.test(s)) return "Modules";
    if (/^Text Books/i.test(s)) return "Books and references";
    return s || "This part";
  }
  function groupsOf(root) {
    let parts = [];
    if (root.matches(".sheet-wrap")) {
      const stack = root.querySelector(".sh-stack") || root;
      let label = "", head = null;
      [...stack.children].forEach(c => {
        if (c.matches(".sh-part")) { label = clean(c.textContent); head = c; return; }
        if (!c.matches("table")) return;
        // no heading above: its title is the table's own first label (Course Objectives:)
        parts.push({ el: c, label: label || partLabel(c), head: head || c.querySelector(".sh-lab, h3, th") || c });
        label = ""; head = null;
      });
    } else {
      parts = [...root.querySelectorAll(".section-block")].filter(b => !b.hidden && b.offsetParent !== null).map(b => {
        const h = b.querySelector("h3");
        // its title only — not the words of the buttons beside it (Expand)
        const t = h ? h.cloneNode(true) : null;
        if (t) t.querySelectorAll("button, a, .bw-tick").forEach(x => x.remove());
        return { el: b, label: clean(t ? t.textContent : ""), head: h || b };
      });
    }
    parts.forEach(p => {
      p.units = unitsOf(p.el);
      // a section with no boxes (the credit summaries, worked out from the
      // rest) comes in whole when the pen gets to it
      p.whole = !p.units.length && p.el.matches(".section-block") &&
        p.el.textContent.replace(/\s+/g, "").length > p.label.replace(/\s+/g, "").length + 8;
    });
    return parts.filter(p => p.units.length || p.whole);
  }
  // blank what shows; every change has its way back
  function veil(groups, undo) {
    groups.forEach(g => {
      if (g.whole) { g.el.classList.add("bw-veil"); undo.push(() => g.el.classList.remove("bw-veil")); }
      g.units.forEach(u => {
        if (u.k === "type") {
          u.el.value = "";
          u.el.classList.add("bw-blank");
          undo.push(() => {
            if (u.el.value !== u.v) u.el.value = u.v;
            if (u.el.tagName === "TEXTAREA") u.el.scrollTop = 0;
            u.el.classList.remove("bw-blank", "bw-typing");
          });
        } else {
          const cls = u.k === "row" ? "bw-row-hide" : "bw-hide";
          u.el.classList.add(cls);
          undo.push(() => u.el.classList.remove(cls));
        }
      });
    });
  }
  function restoreAll(undo) {
    undo.splice(0).forEach(fn => { try { fn(); } catch (_) { /* a box no longer there */ } });
  }
  const inked = n => { n.classList.add("bw-inked"); setTimeout(() => n.classList.remove("bw-inked", "bw-row-in"), 900); };

  /* -------------------------------------------- scrolling, and Bo the pen */
  function glide(y, ms) {
    y = Math.max(0, Math.min(y, document.documentElement.scrollHeight - innerHeight));
    if (reduce || ms <= 0 || Math.abs(y - scrollY) < 2) { window.scrollTo({ top: y, behavior: "instant" }); return Promise.resolve(); }
    const y0 = scrollY, t0 = performance.now();
    return new Promise(ok => {
      const f = now => {
        const p = Math.min(1, (now - t0) / ms), e = 1 - Math.pow(1 - p, 3);
        window.scrollTo({ top: y0 + (y - y0) * e, behavior: "instant" });
        if (p < 1) requestAnimationFrame(f); else ok();
      };
      requestAnimationFrame(f);
    });
  }
  // brought into view, above the bar at the foot
  function into(n, ms) {
    const r = n.getBoundingClientRect();
    const top = 96, foot = 170;
    if (r.top >= top && r.top + Math.min(r.height, 160) <= innerHeight - foot) return Promise.resolve();
    return glide(scrollY + r.top - Math.max(top, innerHeight * .32), ms);
  }

  // the pen: gold barrel, navy grip, its nib at (9, 111) of its 120 × 120 box
  const PEN = '<svg class="bw-pen-svg" viewBox="0 0 120 120" aria-hidden="true">' +
    '<g transform="translate(9 111) rotate(45)">' +
    '<path d="M0 0 L-6.5 -17 L6.5 -17 Z" fill="#f7ead0"/>' +
    '<path d="M0 0 L-2.4 -6.2 L2.4 -6.2 Z" fill="#0b2147"/>' +
    '<path d="M0 -6 L0 -15" stroke="#0b2147" stroke-width="1.2" stroke-linecap="round"/>' +
    '<rect x="-7.6" y="-35" width="15.2" height="19" rx="3" fill="#0b2147"/>' +
    '<rect x="-8.6" y="-102" width="17.2" height="70" rx="8.6" fill="#f5b31f"/>' +
    '<rect x="-8.6" y="-102" width="6" height="70" rx="3" fill="#ffd977" opacity=".6"/>' +
    '<rect x="4.4" y="-94" width="3.2" height="36" rx="1.6" fill="#0b2147"/>' +
    '</g></svg>';
  function makePen() {
    const pen = el("div", "bw-pen");
    pen.setAttribute("aria-hidden", "true");
    const inner = el("div", "bw-pen-in");
    inner.innerHTML = PEN;
    const face = window.Bo ? window.Bo.make(0, { cls: "bw-pen-bo", still: true }) : el("span", "bw-pen-bo");
    inner.appendChild(face);
    pen.appendChild(inner);
    document.body.appendChild(pen);
    const to = (x, y, ms) => {
      x = clamp(x, 10, innerWidth - 124);
      y = clamp(y, 118, innerHeight - 96);
      pen.style.transitionDuration = `${ms || 0}ms`;
      pen.style.transform = `translate(${Math.round(x - 9)}px, ${Math.round(y - 111)}px)`;
    };
    // where the nib goes on a box: along the words being typed
    const at = (n, p, ms) => {
      const r = n.getBoundingClientRect();
      if (n.tagName === "TEXTAREA") {
        const w = Math.max(40, Math.min(r.width - 28, 520));
        to(r.left + 14 + ((p || 0) * 3 % 1) * w, r.top + 18 + (p || 0) * Math.max(0, Math.min(r.height - 26, 110)), ms);
      } else if (n.tagName === "INPUT") {
        const len = String(n.value || "").length;
        to(r.left + 12 + Math.min(r.width - 24, len * 7.4), r.top + r.height * .62, ms);
      } else if (n.tagName === "TR") {
        to(r.left + 16, r.top + r.height * .55, ms);
      } else {
        to(r.left + 12, r.top + Math.min(r.height, 40) * .6, ms);
      }
    };
    return {
      el: pen, face, to, at,
      show() { pen.classList.add("is-on"); },
      writing(on) {
        pen.classList.toggle("is-writing", !!on);
        if (window.Bo && face.classList.contains("bo")) { if (on) window.Bo.talk(face); else window.Bo.quiet(face); }
      },
      leave() {
        pen.classList.add("is-leaving");
        setTimeout(() => pen.remove(), reduce ? 0 : 420);
      }
    };
  }

  // the bar at the foot while Bo writes
  function makeBar() {
    const bar = el("div", "bw-bar");
    const face = window.Bo ? window.Bo.make(0, { cls: "bw-bar-bo", still: true }) : el("span", "bw-bar-bo");
    const words = el("div", "bw-bar-words");
    const t = el("strong", "bw-bar-t");
    const s = el("span", "bw-bar-s");
    t.setAttribute("role", "status");
    t.setAttribute("aria-live", "polite");
    words.appendChild(t); words.appendChild(s);
    const prog = el("div", "bw-bar-prog");
    const fill = el("i");
    prog.appendChild(fill);
    words.appendChild(prog);
    const acts = el("div", "bw-bar-acts");
    bar.appendChild(face); bar.appendChild(words); bar.appendChild(acts);
    document.body.appendChild(bar);
    return {
      el: bar,
      show() { requestAnimationFrame(() => bar.classList.add("is-on")); },
      set(title, sub, frac) {
        if (title !== undefined && t.textContent !== title) t.textContent = title;
        if (sub !== undefined) s.textContent = sub;
        if (frac !== undefined) fill.style.transform = `scaleX(${clamp(frac, 0, 1)})`;
      },
      buttons(list) { fillButtons(acts, list); },
      remove() { bar.classList.remove("is-on"); setTimeout(() => bar.remove(), reduce ? 0 : 300); }
    };
  }

  /* ------------------------------------------------------------ the stage */
  function start(kind, opts) {
    const o = opts || {};
    const what = kind === "c" ? "curriculum" : "syllabus";
    const prevFocus = document.activeElement;
    // one at a time: one still fading out (Try again) goes now
    document.querySelectorAll(".bra, .bw-card, .bw-bar, .bw-pen").forEach(n => n.remove());
    const root = el("div", "bra is-prep");
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-modal", "true");
    root.setAttribute("aria-labelledby", "bra-h");
    const stage = el("div", "bra-stage");
    const boSpot = el("div", "bra-bo-spot");
    const bo = window.Bo ? window.Bo.make(0, { cls: "bra-bo", still: true }) : el("span", "bra-bo");
    boSpot.appendChild(bo);
    const words = el("div", "bra-words");
    const h = el("h2", "bra-h2", `Preparing your ${what}…`);
    h.id = "bra-h";
    const sub = el("p", "bra-sub", o.from ? `Copying from ${o.from}` : "");
    sub.setAttribute("role", "status");
    sub.setAttribute("aria-live", "polite");
    const acts = el("div", "bra-acts");
    const line = el("div", "bos-loader-line");
    line.setAttribute("aria-hidden", "true");
    words.appendChild(h); words.appendChild(sub); words.appendChild(line);
    stage.appendChild(boSpot); stage.appendChild(words); stage.appendChild(acts);
    root.appendChild(stage);
    document.body.appendChild(root);
    document.documentElement.classList.add("bos-loading");
    requestAnimationFrame(() => root.classList.add("is-in"));

    let phase = "prep", onEsc = null;
    // Bo jumps while the copy is being made
    (async function jumping() {
      if (reduce || !window.Bo) return;
      while (phase === "prep" && root.isConnected) await window.Bo.hop(bo);
    })();
    const key = e => { if (e.key === "Escape" && onEsc) { e.preventDefault(); onEsc(); } };
    document.addEventListener("keydown", key);

    function close() {
      phase = "closed";
      boSpot.style.viewTransitionName = "none";
      document.removeEventListener("keydown", key);
      root.classList.remove("is-in");
      document.documentElement.classList.remove("bos-loading");
      setTimeout(() => root.remove(), reduce ? 0 : 260);
      if (prevFocus && prevFocus.focus && prevFocus.isConnected) try { prevFocus.focus(); } catch (_) { /* fine */ }
    }

    /* ---- writing on the page */
    const ctl = { stop: false, skip: false };
    let pen = null, bar = null, form = null;
    // the stage lifts, and Bo — from the middle — becomes the pen on the page
    function lift(first) {
      phase = "write";
      document.documentElement.classList.add("bw-writing");
      form = document.getElementById("stage-form") || document.getElementById("sections");
      if (form) form.inert = true;
      pen = makePen();
      bar = makeBar();
      if (first) pen.at(first, 0, 0);
      const swap = () => {
        boSpot.style.viewTransitionName = "none";
        pen.face.style.viewTransitionName = "bra-bo";
        root.remove();
        document.documentElement.classList.remove("bos-loading");
        pen.show();
        bar.el.classList.add("is-on");
      };
      if (reduce || !document.startViewTransition) {
        root.classList.remove("is-in");
        document.documentElement.classList.remove("bos-loading");
        setTimeout(() => root.remove(), 260);
        pen.show(); bar.show();
        return sleep(reduce ? 0 : 300);
      }
      const t = document.startViewTransition(swap);
      [t.ready, t.updateCallbackDone].forEach(x => x && x.catch(() => {}));
      return t.finished.catch(() => {}).then(() => { pen.face.style.viewTransitionName = ""; });
    }
    function settle() {
      document.documentElement.classList.remove("bw-writing");
      if (form) form.inert = false;
      if (pen) { pen.writing(false); pen.leave(); pen = null; }
      if (bar) { bar.remove(); bar = null; }
      onEsc = null;
    }
    // what is on the page: blanked now, before the stage lifts — so nothing
    // copied shows until the pen gets to it
    function prepare(region) {
      const undo = [];
      const groups = region ? groupsOf(region) : [];
      veil(groups, undo);
      return { groups, undo };
    }
    // how quickly the pen writes: "full" (the Curriculum), "brisk" (the first course),
    // "fast" (the courses after it: long text comes in whole)
    const PACE = {
      full:  { fast: false, look: 320, rest: 260, whole: 420, rows: 2800, rowMin: 40, rowMax: 100, go: 240, pre: 120, post: 40, show: 160, budget: 6500, perJob: false },
      brisk: { fast: false, look: 220, rest: 150, whole: 240, rows: 1500, rowMin: 26, rowMax: 70, go: 160, pre: 50, post: 16, show: 80, budget: 4200, perJob: true },
      fast:  { fast: true, look: 140, rest: 150, whole: 80, rows: 1100, rowMin: 16, rowMax: 50, go: 100, pre: 0, post: 32, show: 26, budget: 0, perJob: false }
    };
    const typeMs = u => clamp(u.v.length * 10, 150, 520);
    const typingOf = list => list.filter(u => u.k === "type").reduce((n, u) => n + typeMs(u) + 160, 0);
    // writes what prepare() blanked; returns when done or stopped
    async function writeOut(job, how, say) {
      const P = PACE[how] || PACE.full, fast = P.fast;
      const { groups, undo } = job;
      const units = groups.reduce((n, g) => n + g.units.length, 0) || 1;
      // a long course is typed quicker, so the whole of it stays short
      const jobK = P.perJob ? clamp(P.budget / Math.max(1, typingOf([].concat(...groups.map(g => g.units)))), .18, 1) : 1;
      let done = 0;
      try {
        for (let gi = 0; gi < groups.length; gi++) {
          if (ctl.stop || ctl.skip) break;
          const g = groups[gi];
          say(g, gi, groups.length, done / units);
          g.el.classList.add("bw-on");
          await into(g.units.length ? g.units[0].el : g.head, P.look);
          pen.at(g.units.length ? g.units[0].el : g.head, 0, P.look + 20);
          await sleep(P.rest);
          if (g.whole) {
            g.el.classList.remove("bw-veil");
            g.el.classList.add("bw-in");
            setTimeout(() => g.el.classList.remove("bw-in"), 700);
            await sleep(P.whole);
          }
          const rows = g.units.filter(u => u.k === "row").length || 1;
          const rowMs = clamp(P.rows / rows, P.rowMin, P.rowMax);
          // a section with many boxes to type goes quicker, so none takes too long
          const k = P.perJob ? jobK : clamp(P.budget / Math.max(1, typingOf(g.units)), .4, 1);
          for (const u of g.units) {
            if (ctl.stop || ctl.skip) break;
            if (u.k === "type") {
              await into(u.el, P.go);
              u.el.classList.remove("bw-blank");
              if (fast) {
                u.el.value = u.v;
                pen.at(u.el, 1, 90);
                inked(u.el);
                await sleep(P.post);
              } else {
                pen.at(u.el, 0, Math.round(P.go * .75));
                await sleep(Math.round(P.pre * k));
                u.el.classList.add("bw-typing");
                pen.writing(true);
                const ms = typeMs(u) * k, t0 = performance.now();
                for (;;) {
                  await frame();
                  if (ctl.stop || ctl.skip) break;
                  const p = Math.min(1, (performance.now() - t0) / ms);
                  u.el.value = u.v.slice(0, Math.ceil(u.v.length * p));
                  if (u.el.tagName === "TEXTAREA") u.el.scrollTop = u.el.scrollHeight;
                  pen.at(u.el, p, 70);
                  if (p >= 1) break;
                }
                pen.writing(false);
                u.el.value = u.v;
                if (u.el.tagName === "TEXTAREA") u.el.scrollTop = 0;
                u.el.classList.remove("bw-typing");
                inked(u.el);
                await sleep(P.post);
              }
            } else if (u.k === "show") {
              await into(u.el, P.go);
              pen.at(u.el, 0, Math.round(P.go * .8));
              u.el.classList.remove("bw-hide");
              inked(u.el);
              await sleep(P.show);
            } else {
              await into(u.el, Math.min(P.go, 150));
              pen.at(u.el, 0, Math.min(rowMs, 90));
              u.el.classList.remove("bw-row-hide");
              u.el.classList.add("bw-row-in");
              inked(u.el);
              await sleep(rowMs);
            }
            done++;
            if (bar) bar.set(undefined, undefined, done / units);
          }
          g.el.classList.remove("bw-on");
          if (!(ctl.stop || ctl.skip) && g.head) {
            const tick = el("span", "bw-tick", "✓");
            tick.setAttribute("aria-hidden", "true");
            // beside its title (before any button on the heading's line)
            const lead = g.head.firstChild;
            if (lead && lead.nodeType === 3) g.head.insertBefore(tick, lead.nextSibling); else g.head.appendChild(tick);
            setTimeout(() => tick.remove(), 1700);
          }
        }
      } finally {
        groups.forEach(g => g.el.classList.remove("bw-on"));
        if (pen) pen.writing(false);
        restoreAll(undo);           // whatever was not written yet comes in at once
      }
    }

    return {
      root,
      close,
      fail(msg, f) {
        const fo = f || {};
        phase = "error";
        bo.classList.remove("is-hopping");          // Bo stands still: no jumping on bad news
        root.classList.remove("is-prep");
        root.classList.add("is-error");
        h.textContent = fo.title || "That didn't work";
        sub.textContent = msg || "Nothing was copied.";
        const list = [];
        if (fo.retry) list.push({ label: "Try again", kind: "primary", run: () => { close(); fo.retry(); } });
        list.push({ label: "Close", kind: "ghost", run: () => { close(); if (fo.onClose) fo.onClose(); } });
        fillButtons(acts, list);
        onEsc = () => { close(); if (fo.onClose) fo.onClose(); };
        setTimeout(() => { const b = acts.querySelector("button"); if (b) b.focus(); }, 40);
      },
      // the Curriculum (or any page): written section by section
      async write(w) {
        const region = (w && w.root) || document.getElementById("sections");
        if (reduce || !region) { close(); return; }
        window.scrollTo({ top: 0, behavior: "instant" });
        const job = prepare(region);
        const first = job.groups[0];
        if (first) await into(first.head, 0);
        await lift(first ? first.head : null);
        bar.buttons([{ label: "Finish now", run: () => { ctl.stop = true; } }]);
        onEsc = () => { ctl.stop = true; };
        try {
          await writeOut(job, "full", (g, i, n, frac) => bar.set(`Writing ${g.label}`, `Section ${i + 1} of ${n}`, frac));
        } finally { settle(); }
      },
      // the Syllabus: each course opened and written in turn; returns the last code shown
      async writeCourses(codes, w) {
        const ws = w || {};
        const list = (codes || []).filter(Boolean);
        const open = c => { if (window.__openSheet) window.__openSheet(c); return document.getElementById("course-" + String(c).toUpperCase()); };
        if (!list.length) { close(); return ""; }
        if (reduce || !window.__openSheet) { open(list[0]); close(); return list[0]; }
        let last = list[0];
        let sheet = open(list[0]);
        let job = prepare(sheet);
        const first = job.groups[0];
        if (first) await into(first.head, 0);
        await lift(first ? first.head : (sheet || null));
        onEsc = () => { ctl.stop = true; };
        const n = list.length;
        bar.buttons(n > 1 ? [{ label: "Skip this course", run: () => { ctl.skip = true; } },
                             { label: "Finish all now", run: () => { ctl.stop = true; } }]
                          : [{ label: "Finish now", run: () => { ctl.stop = true; } }]);
        try {
          for (let i = 0; i < n; i++) {
            if (ctl.stop) break;
            ctl.skip = false;
            const code = list[i];
            last = code;
            if (i > 0) { sheet = open(code); job = prepare(sheet); }      // blanked in the same moment it is drawn
            if (!sheet) continue;
            const title = (ws.titles && ws.titles[code]) || "";
            const head = `Course ${i + 1} of ${n} · ${code}${title ? " " + title : ""}`;
            await writeOut(job, i > 0 || ws.firstFull === false ? "fast" : "brisk", (g, gi, gn, frac) =>
              bar.set(head, `Writing ${g.label}`, (i + frac) / n));
            if (!ctl.stop && i < n - 1) await sleep(260);
          }
        } finally { settle(); }
        return last;
      },
      // done: a card at the foot of the page
      ready(r) {
        phase = "ready";
        settle();
        if (root.isConnected) close();
        document.addEventListener("keydown", key);
        const card = el("section", "bw-card");
        card.setAttribute("role", "region");
        card.setAttribute("aria-label", `Your ${what} is ready`);
        const spot = el("div", "bw-card-bo");
        const cbo = window.Bo ? window.Bo.make(0, { cls: "bw-card-mascot", still: true }) : el("span", "bw-card-mascot");
        spot.appendChild(cbo);
        const body = el("div", "bw-card-words");
        const ch = el("h2", "bw-card-h", `Your ${what} is ready!`);
        const bits = [];
        if (kind === "s" && r.count) bits.push(`${plural(Number(r.count), "course")} filled`);
        if (r.seconds) bits.push(`You saved ${duration(r.seconds)}`);
        const cs = el("p", "bw-card-s", bits.join(" · ") + (bits.length ? "." : ""));
        cs.setAttribute("role", "status");
        body.appendChild(ch); body.appendChild(cs);
        if (r.from) body.appendChild(el("p", "bw-card-note", `Copied from ${r.from}. ` + (kind === "c"
          ? "Please check it, and change what differs for this programme."
          : "Now each course: check its units, click Extract skill mapping, then go to the course revision.")));
        if (r.mapping === false) body.appendChild(el("p", "bw-card-warn", `${r.from} has other POs and PSOs than this programme, ` +
          "so each course's CO-PO-PSO Mapping is left for you to fill in."));
        const shut = () => {
          document.removeEventListener("keydown", key);
          onEsc = null;
          card.classList.remove("is-on");
          setTimeout(() => card.remove(), reduce ? 0 : 280);
        };
        const closeIt = () => { shut(); if (r.onClose) r.onClose(); };
        // what next: a question, and its answers (an answer that `closes` puts the card away first)
        if (r.question) body.appendChild(el("p", "bw-card-q", r.question));
        const cacts = el("div", "bw-card-acts");
        fillButtons(cacts, (r.actions || []).map(b => b.closes
          ? Object.assign({}, b, { run: e => { shut(); if (b.run) b.run(e); } }) : b));
        body.appendChild(cacts);
        // Preview, Download: small links under the answers
        if (r.links && r.links.length) {
          const lk = el("div", "bw-card-links");
          r.links.forEach(l => {
            const a = el("a", "bw-card-link", l.label);
            a.href = l.href;
            if (l.download) a.setAttribute("download", "");
            if (l.blank) { a.target = "_blank"; a.rel = "noopener"; }
            if (l.icon) a.insertAdjacentHTML("afterbegin", l.icon);
            lk.appendChild(a);
          });
          body.appendChild(lk);
        }
        const x = el("button", "bw-card-x", "×");
        x.type = "button";
        x.setAttribute("aria-label", "Close");
        card.appendChild(spot); card.appendChild(body); card.appendChild(x);
        document.body.appendChild(card);
        x.addEventListener("click", closeIt);
        onEsc = closeIt;
        requestAnimationFrame(() => card.classList.add("is-on"));
        if (!reduce) setTimeout(() => {
          sparksAround(spot, 22, 120);
          if (window.Bo) window.Bo.hop(cbo);
        }, 260);
        setTimeout(() => { const g = cacts.querySelector(".bos-btn-primary") || cacts.querySelector("a, button"); if (g) try { g.focus({ preventScroll: true }); } catch (_) { /* fine */ } }, 80);
        return { close: shut, el: card };
      }
    };
  }

  window.BosReplicate = { start };
})();
