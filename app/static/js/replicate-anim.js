/* The Replicate animation (replicate.js uses it; styles in bos.css).

   Every step follows what really happens — nothing "done" shows before the
   portal has copied and the copy has been read back:

     const a = BosReplicate.start("c" | "s", {from})
         the navy stage at once: Bo jumps, "Preparing your curriculum…"
         (while the page saves and the copy is made)
     a.fail(message, {retry, onClose, title})
         it did not copy: the portal's own words, Try again, Close
     await a.build({data, codes})
         the copy read back: a page comes out of Bo and fills from top to
         bottom with what was copied — only that, nothing made up. Skip ends it.
     a.ready({seconds, from, count, mapping, actions})
         a gold burst, Bo hops: "Your syllabus is ready!", and the page as a
         preview with Preview, Edit, Download and Continue

   With reduced motion: no jumps, no burst, no moving line — the filled page
   shows once the copy is in. */
(function () {
  "use strict";
  if (window.BosReplicate) return;
  const reduce = !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  const UNI = "JAIN (Deemed-to-be University), Bangalore";

  function el(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }
  const lines = v => (Array.isArray(v) ? v : String(v == null ? "" : v).split(/\r?\n/))
    .map(x => (x && typeof x === "object" ? (x.text || x.outcome || x.value || "") : String(x || "")))
    .map(x => x.replace(/^\s*(?:[-•*]|\d+[.)])\s*/, "").trim()).filter(Boolean);
  const cut = (t, n) => { t = String(t || "").replace(/\s+/g, " ").trim(); return t.length > n ? t.slice(0, n - 1).trim() + "…" : t; };
  const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  function duration(sec) {
    sec = Math.max(0, Math.round(Number(sec) || 0));
    const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
    const part = (n, w) => n ? plural(n, w) : "";
    return [part(h, "hour"), part(m, "minute"), h ? "" : part(s, "second")].filter(Boolean).join(" ") || "a few seconds";
  }

  /* ---------------- what goes on the page: the copied content, in order */
  function curriculumBlocks(d, ctx) {
    const out = [];
    const det = d.details || {}, pro = d.profile || {};
    out.push(["uni", UNI]);
    if (ctx.dept_name) out.push(["dept", `Board of Studies — ${ctx.dept_name}`]);
    out.push(["title", ctx.name || det.programme_name || ctx.programme]);
    const meta = [ctx.programme, det.degree_level, det.specialisation && det.specialisation !== "General" ? det.specialisation : ""]
      .filter(Boolean).join(" · ");
    if (meta) out.push(["meta", meta]);
    const obj = lines(pro.objective);
    if (obj.length) { out.push(["h", "Programme objectives"]); obj.forEach(t => out.push(["li", t])); }
    const pos = lines(pro.programme_outcomes);
    if (pos.length) { out.push(["h", "Programme Outcomes"]); pos.forEach((t, i) => out.push(["li", t, `PO${i + 1}`])); }
    const psos = pro.pso_na ? [] : lines(pro.programme_specific_outcomes);
    if (psos.length) { out.push(["h", "Programme Specific Outcomes"]); psos.forEach((t, i) => out.push(["li", t, `PSO${i + 1}`])); }
    const reg = [];
    if (pro.duration_months) reg.push(["Duration", `${pro.duration_months} months`]);
    if (pro.intake) reg.push(["Intake", String(pro.intake)]);
    if (pro.medium) reg.push(["Medium of instruction", String(pro.medium)]);
    if (pro.pattern) reg.push(["Pattern", String(pro.pattern)]);
    if (pro.eligibility) reg.push(["Eligibility", cut(pro.eligibility, 220)]);
    if (reg.length) { out.push(["h", "Regulations"]); reg.forEach(([k, v]) => out.push(["kv", v, k])); }
    const rows = (d.semester_structure || []).filter(r => r && (r.course_code || r.course_title));
    if (rows.length) {
      out.push(["h", "Programme structure"]);
      const SHOW = 12;
      let sem = null;
      rows.slice(0, SHOW).forEach(r => {
        if (String(r.semester || "") !== sem) { sem = String(r.semester || ""); if (sem) out.push(["sem", `Semester ${sem}`]); }
        out.push(["row", r.course_title || "", r.course_code || "", r.credits !== undefined && r.credits !== "" ? `${r.credits} cr` : ""]);
      });
      if (rows.length > SHOW) {
        const sems = new Set(rows.slice(SHOW).map(r => r.semester)).size;
        out.push(["more", `+ ${plural(rows.length - SHOW, "more course")}${sems > 1 ? ` in ${sems} semesters` : ""}`]);
      }
    }
    return out;
  }

  function syllabusBlocks(d, ctx, codes) {
    const out = [];
    const want = new Set((codes || []).map(c => String(c).toUpperCase()));
    const all = (d.courses || []).filter(c => c && c.course_code);
    const courses = want.size ? all.filter(c => want.has(String(c.course_code).toUpperCase())) : all;
    out.push(["uni", UNI]);
    if (ctx.dept_name) out.push(["dept", `Board of Studies — ${ctx.dept_name}`]);
    out.push(["title", `Syllabus — ${ctx.name || ctx.programme}`]);
    out.push(["meta", `${ctx.programme} · ${plural(courses.length, "course")} replicated`]);
    const full = courses.length <= 2 ? courses.length : 1;
    courses.forEach((c, k) => {
      if (k < full) {
        out.push(["course", c.course_title || "", c.course_code]);
        const meta = [c.credits !== undefined && c.credits !== "" ? `Credits ${c.credits}` : "",
          c.teaching_hours ? `Contact hours ${c.teaching_hours}` : ""].filter(Boolean).join(" · ");
        if (meta) out.push(["meta", meta]);
        const obj = lines(c.objectives);
        if (obj.length) { out.push(["h", "Course Objectives"]); obj.forEach(t => out.push(["li", t])); }
        const cos = Array.isArray(c.co_table) && c.co_table.some(x => x && x.text)
          ? c.co_table.filter(x => x && x.text).map((x, i) => [x.text, `CO${i + 1}`, x.bloom ? `BTL ${x.bloom}` : ""])
          : lines(c.outcomes).map((t, i) => [t, `CO${i + 1}`, ""]);
        if (cos.length) { out.push(["h", "Course Outcomes"]); cos.forEach(([t, n, b]) => out.push(["li", t, n, b])); }
        const mods = (c.modules || []).filter(m => m && (m.title || m.revised));
        if (mods.length) {
          out.push(["h", "Course Content"]);
          mods.forEach((m, i) => {
            out.push(["unit", m.title || "", `Unit ${i + 1}`, m.hours ? `${m.hours} hours` : ""]);
            if (m.revised) out.push(["p", cut(m.revised, 240)]);
          });
        }
        [["Text Books", c.text_books], ["Book References", c.books], ["Web References", c.web_references]].forEach(([h, v]) => {
          const ls = lines(v);
          if (ls.length) { out.push(["h", h]); ls.slice(0, 4).forEach(t => out.push(["li", cut(t, 160)])); }
        });
      } else {
        const units = (c.modules || []).filter(m => m && (m.title || m.revised)).length;
        const cos = (Array.isArray(c.co_table) && c.co_table.length) ? c.co_table.length : lines(c.outcomes).length;
        out.push(["brief", c.course_title || "", c.course_code,
          [units ? plural(units, "unit") : "", cos ? plural(cos, "outcome") : ""].filter(Boolean).join(" · ")]);
      }
    });
    return out;
  }

  function node(b) {
    const [kind, a, x, y] = b;
    let n;
    switch (kind) {
      case "uni": n = el("p", "bra-uni", a); break;
      case "dept": n = el("p", "bra-dept", a); break;
      case "title": n = el("h3", "bra-title", a); break;
      case "meta": n = el("p", "bra-meta", a); break;
      case "h": n = el("h4", "bra-h", a); break;
      case "li": n = el("p", "bra-li" + (x ? "" : " is-dot")); if (x) n.appendChild(el("b", "bra-n", x));
        n.appendChild(el("span", null, a));
        if (y) n.appendChild(el("i", "bra-tag", y)); break;
      case "kv": n = el("p", "bra-kv"); n.appendChild(el("b", null, x)); n.appendChild(el("span", null, a)); break;
      case "sem": n = el("p", "bra-sem", a); break;
      case "row": n = el("p", "bra-row"); n.appendChild(el("code", null, x)); n.appendChild(el("span", null, a));
        n.appendChild(el("i", null, y)); break;
      case "more": n = el("p", "bra-more", a); break;
      case "course": n = el("h3", "bra-course"); n.appendChild(el("code", null, x)); n.appendChild(el("span", null, a)); break;
      case "unit": n = el("p", "bra-unit"); n.appendChild(el("b", null, x)); n.appendChild(el("span", null, a));
        if (y) n.appendChild(el("i", null, y)); break;
      case "p": n = el("p", "bra-p", a); break;
      case "brief": n = el("p", "bra-brief"); n.appendChild(el("code", null, x)); n.appendChild(el("span", null, a));
        if (y) n.appendChild(el("i", null, y)); break;
      default: n = el("p", null, a);
    }
    return n;
  }

  /* ------------------------------------------------------------ the stage */
  function start(kind, opts) {
    const o = opts || {};
    const what = kind === "c" ? "curriculum" : "syllabus";
    const prevFocus = document.activeElement;
    // one at a time: one still fading out (Try again) goes now
    document.querySelectorAll(".bra").forEach(n => n.remove());
    const root = el("div", "bra is-prep");
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-modal", "true");
    root.setAttribute("aria-labelledby", "bra-h");
    const stage = el("div", "bra-stage");
    const boSpot = el("div", "bra-bo-spot");
    const bo = window.Bo ? window.Bo.make(0, { cls: "bra-bo", still: true }) : el("span", "bra-bo");
    boSpot.appendChild(bo);
    const paperWrap = el("div", "bra-paper-wrap");
    const paper = el("article", "bra-paper");
    paper.setAttribute("aria-label", `The ${what}, as copied`);
    const scan = el("div", "bra-scan");
    scan.setAttribute("aria-hidden", "true");
    paperWrap.appendChild(paper);
    paperWrap.appendChild(scan);
    const words = el("div", "bra-words");
    const h = el("h2", "bra-h2", `Preparing your ${what}…`);
    h.id = "bra-h";
    const sub = el("p", "bra-sub", o.from ? `Copying from ${o.from}` : "");
    sub.setAttribute("role", "status");
    sub.setAttribute("aria-live", "polite");
    const notes = el("div", "bra-notes");
    const acts = el("div", "bra-acts");
    const line = el("div", "bos-loader-line");
    line.setAttribute("aria-hidden", "true");
    words.appendChild(h); words.appendChild(sub); words.appendChild(line); words.appendChild(notes);
    stage.appendChild(boSpot); stage.appendChild(paperWrap); stage.appendChild(words); stage.appendChild(acts);
    root.appendChild(stage);
    document.body.appendChild(root);
    document.documentElement.classList.add("bos-loading");
    requestAnimationFrame(() => root.classList.add("is-in"));

    let phase = "prep", skip = false, onEsc = null;
    // Bo glides from the middle to beside the page (where the browser can)
    const shift = fn => {
      if (reduce || !document.startViewTransition) { fn(); return; }
      const t = document.startViewTransition(fn);
      // a transition the browser cannot make is skipped; the change is made all the same
      [t.ready, t.finished, t.updateCallbackDone].forEach(x => x && x.catch(() => {}));
    };
    // Bo jumps while the copy is being made
    (async function jumping() {
      if (reduce || !window.Bo) return;
      while (phase === "prep" && root.isConnected) await window.Bo.hop(bo);
    })();
    const key = e => { if (e.key === "Escape" && onEsc) { e.preventDefault(); onEsc(); } };
    document.addEventListener("keydown", key);

    function buttons(list) {
      acts.textContent = "";
      list.forEach(b => {
        const n = b.href ? el("a", "bos-btn bos-btn-" + (b.kind || "ghost"), b.label) : el("button", "bos-btn bos-btn-" + (b.kind || "ghost"), b.label);
        if (b.href) { n.href = b.href; if (b.download) n.setAttribute("download", ""); if (b.blank) { n.target = "_blank"; n.rel = "noopener"; } }
        else n.type = "button";
        if (b.icon) n.insertAdjacentHTML("afterbegin", b.icon);
        if (b.run) n.addEventListener("click", e => { if (!b.href) e.preventDefault(); b.run(e); });
        acts.appendChild(n);
      });
    }
    function close() {
      phase = "closed";
      boSpot.style.viewTransitionName = "none";
      document.removeEventListener("keydown", key);
      root.classList.remove("is-in");
      document.documentElement.classList.remove("bos-loading");
      setTimeout(() => root.remove(), reduce ? 0 : 260);
      if (prevFocus && prevFocus.focus && prevFocus.isConnected) try { prevFocus.focus(); } catch (_) { /* fine */ }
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
        if (fo.retry) list.push({ label: "Try again", kind: "gold", run: () => { close(); fo.retry(); } });
        list.push({ label: "Close", kind: "ghost", run: () => { close(); if (fo.onClose) fo.onClose(); } });
        buttons(list);
        onEsc = () => { close(); if (fo.onClose) fo.onClose(); };
        setTimeout(() => { const b = acts.querySelector("button"); if (b) b.focus(); }, 40);
      },
      build(b) {
        phase = "doc";
        const blocks = kind === "c" ? curriculumBlocks(b.data || {}, b.ctx || {}) : syllabusBlocks(b.data || {}, b.ctx || {}, b.codes);
        const nodes = blocks.map(node);
        nodes.forEach(n => { n.classList.add("bra-wait"); paper.appendChild(n); });
        shift(() => { root.classList.remove("is-prep"); root.classList.add("is-doc"); });
        h.textContent = `Filling your ${what}…`;
        sub.textContent = "";
        buttons([{ label: "Skip", kind: "ghost", run: () => { skip = true; } }]);
        onEsc = () => { skip = true; };
        if (window.Bo) window.Bo.talk(bo);
        const total = Math.min(9000, Math.max(4000, nodes.length * 110));
        const per = total / Math.max(1, nodes.length);
        return new Promise(done => {
          const finish = () => {
            nodes.forEach(n => { n.classList.remove("bra-wait"); n.classList.add("bra-in"); });
            if (window.Bo) window.Bo.quiet(bo);
            root.classList.add("is-filled");
            sub.textContent = `${plural(nodes.length, "line")} filled`;
            done();
          };
          if (reduce) { finish(); return; }
          // the page grows out of Bo first, then the lines come in, top to bottom
          setTimeout(() => {
            let k = 0;
            const t0 = performance.now();
            const tick = now => {
              if (phase !== "doc") return;
              if (skip) { finish(); return; }
              const want = Math.min(nodes.length, Math.floor((now - t0) / per) + 1);
              for (; k < want; k++) { nodes[k].classList.remove("bra-wait"); nodes[k].classList.add("bra-in"); }
              const last = nodes[Math.max(0, k - 1)];
              if (last) {
                const y = last.offsetTop + last.offsetHeight;
                scan.style.transform = `translateY(${Math.min(y - paper.scrollTop, paper.clientHeight) + 6}px)`;
                const room = paper.clientHeight * 0.72;
                if (y - paper.scrollTop > room) paper.scrollTop = y - room;
              }
              sub.textContent = `${Math.min(k, nodes.length)} of ${nodes.length} lines`;
              if (k >= nodes.length) { setTimeout(finish, 300); return; }
              requestAnimationFrame(tick);
            };
            requestAnimationFrame(tick);
          }, 650);
        });
      },
      ready(r) {
        phase = "ready";
        root.classList.remove("is-doc");
        root.classList.add("is-ready");
        paper.scrollTop = 0;
        h.textContent = `Your ${what} is ready!`;
        const bits = [];
        if (kind === "s" && r.count) bits.push(`${plural(Number(r.count), "course")} filled`);
        if (r.seconds) bits.push(`You saved ${duration(r.seconds)}`);
        sub.textContent = bits.join(" · ") + (bits.length ? "." : "");
        notes.textContent = "";
        if (r.from) notes.appendChild(el("p", "bra-note", `Copied from ${r.from}. ` + (kind === "c"
          ? "Please check it, and change what differs for this programme."
          : "Now each course, one by one: check its units, click Extract skill mapping, then Go to the course revision.")));
        if (r.mapping === false) notes.appendChild(el("p", "bra-warn", `${r.from} has other POs and PSOs than this programme, ` +
          "so each course's CO-PO-PSO Mapping is left for you to fill in."));
        buttons(r.actions || []);
        onEsc = r.onEsc || null;
        if (!reduce) {
          const sparks = el("div", "bra-sparks");
          sparks.setAttribute("aria-hidden", "true");
          // around Bo, on the navy, where the gold shows
          for (let i = 0; i < 24; i++) {
            const s = el("i");
            const a = (Math.PI * 2 * i) / 24 + Math.random() * .3, dist = 70 + Math.random() * 110;
            s.style.setProperty("--dx", `${Math.cos(a) * dist}px`);
            s.style.setProperty("--dy", `${Math.sin(a) * dist}px`);
            s.style.animationDelay = `${Math.random() * 120}ms`;
            sparks.appendChild(s);
          }
          boSpot.appendChild(sparks);
          setTimeout(() => sparks.remove(), 1600);
          if (window.Bo) window.Bo.hop(bo);
        }
        setTimeout(() => { const g = acts.querySelector(".bos-btn-gold") || acts.querySelector("a, button"); if (g) g.focus(); }, 60);
      }
    };
  }

  window.BosReplicate = { start, curriculumBlocks, syllabusBlocks };
})();
