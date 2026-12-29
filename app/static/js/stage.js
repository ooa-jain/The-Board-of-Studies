/* ==========================================================================
   Stage form renderer + live validator.

   Builds the whole form from the stage definition emitted by app/schema.py,
   keeps a single `state` object in memory, autosaves it, and mirrors the
   server's validation rules closely enough to catch mistakes at the keystroke.
   The server re-validates everything on submit — this is convenience, not
   the gate.
   ========================================================================== */

(function () {
  "use strict";

  const STAGE = JSON.parse(document.getElementById("stage-def").textContent);
  // the box above that names the tracks: an earlier batch has only its "Tracks and Sub-tracks"
  const DETAILS_BOX = STAGE.existing_batch ? "Tracks and Sub-tracks" : "Programme details";
  const CREDIT = JSON.parse(document.getElementById("credit-def").textContent || "{}");
  const CTX = window.STAGE_CTX;
  // the AEC category for language courses: one row, a code and title per language
  const AEC_LANGUAGE = "Ability Enhancement Courses (AEC) - Language";

  // A new programme's name in proper form, and a code made from it the way
  // the catalogue's codes are: the degree (MSC, BCA, MBA…) then the initials
  // of the specialisation (FSD for Full Stack Development), or REG.
  const ProgName = (() => {
    const SMALL = new Set(["of", "in", "and", "with", "for", "the", "a", "an", "on", "to", "&"]);
    // misspellings and short forms at the start of a name
    const LEAD = [
      [/^(masters?|mastr|mster|maste)\b/i, "Master"],
      [/^(bachelors?|bachlors?|bacholors?|bachelor|bachelr|bachalor)\b/i, "Bachelor"],
      [/^m\.?\s?sc\b/i, "Master of Science"], [/^b\.?\s?sc\b/i, "Bachelor of Science"],
      [/^m\.?\s?c\.?\s?a\b/i, "Master of Computer Applications"],
      [/^b\.?\s?c\.?\s?a\b/i, "Bachelor of Computer Applications"],
      [/^m\.?\s?b\.?\s?a\b/i, "Master of Business Administration"],
      [/^b\.?\s?b\.?\s?a\b/i, "Bachelor of Business Administration"],
      [/^m\.?\s?com\b/i, "Master of Commerce"], [/^b\.?\s?com\b/i, "Bachelor of Commerce"],
      [/^m\.?\s?tech\b/i, "Master of Technology"], [/^b\.?\s?tech\b/i, "Bachelor of Technology"],
      [/^m\.?\s?a\b/i, "Master of Arts"], [/^b\.?\s?a\b/i, "Bachelor of Arts"],
    ];
    const KEEP_UPPER = /^(AI|ML|IT|IOT|AR|VR|UI|UX|HR|CA|ACCA|CMA|CS|ERP|SAP|AWS|BFSI|ESG|II|III|IV)$/i;
    const DEGREE = [
      [/^master of science\b/i, "MSC"], [/^bachelor of science\b/i, "BSC"],
      [/^master of computer applications\b/i, "MCA"], [/^bachelor of computer applications\b/i, "BCA"],
      [/^master of business administration\b/i, "MBA"], [/^bachelor of business administration\b/i, "BBA"],
      [/^master of commerce\b/i, "MCM"], [/^bachelor of commerce\b/i, "BCM"],
      [/^master of technology\b/i, "MTE"], [/^bachelor of technology\b/i, "BTE"],
      [/^master of arts\b/i, "MA"], [/^bachelor of arts\b/i, "BA"],
    ];
    function tidy(raw) {
      let t = String(raw || "").replace(/\s+/g, " ").trim();
      if (!t) return t;
      for (const [re, word] of LEAD) {
        if (!re.test(t)) continue;
        t = t.replace(re, word);
        // a short form (MSc Data Science) gets its "in"
        if (/ of /.test(word)) {
          const rest = t.slice(word.length).trim();
          if (rest && !/^(in|with|\(|honours|hons)\b/i.test(rest)) t = word + " in " + rest;
        }
        break;
      }
      return t.split(" ").map((w, i) => {
        const bare = w.replace(/[^A-Za-z&]/g, "");
        if (KEEP_UPPER.test(bare)) return w.toUpperCase();
        if (i > 0 && SMALL.has(w.toLowerCase())) return w.toLowerCase();
        return w.charAt(0).toUpperCase() + w.slice(1).toLowerCase();
      }).join(" ").replace(/\(([a-z])/g, (m, c) => "(" + c.toUpperCase());
    }
    function level(name) {
      if (/^master\b/i.test(name)) return "PG";
      if (/^bachelor\b/i.test(name)) return "UG";
      return "";
    }
    function code(name, taken) {
      if (!name) return "";
      let deg = "";
      for (const [re, c] of DEGREE) {
        if (re.test(name)) { deg = c; break; }
      }
      if (!deg) {
        // any other degree: M or B, then the initials of what it is of —
        // Master of Computer Science -> MCS, Bachelor of Fine Arts -> BFA
        const m = name.match(/^(master|bachelor)\s+of\s+(.+?)(?:\s+(?:in|with)\s+|\s*\(|$)/i);
        if (m) deg = (m[1][0] + m[2].split(/\s+/).filter(w => w && !SMALL.has(w.toLowerCase()))
                                   .map(w => /^[A-Z]{2,4}$/.test(w) ? w : w[0]).join("").slice(0, 3)).toUpperCase();
      }
      if (!deg) deg = name.split(" ").filter(w => !SMALL.has(w.toLowerCase())).slice(0, 3)
                          .map(w => w[0]).join("").toUpperCase();
      const spec = (name.match(/\b(?:specialisation|specialization)\s+in\s+(.+)$/i) ||
                    name.match(/\s(?:in|with)\s+(.+)$/i) || [])[1] || "";
      let tail = spec ? spec.replace(/\(.*?\)/g, " ").split(/\s+/)
                           .filter(w => w && !SMALL.has(w.toLowerCase()))
                           .map(w => KEEP_UPPER.test(w) ? w.toUpperCase() : w[0].toUpperCase()).join("").slice(0, 4)
                      : "REG";
      let out = (deg + tail).replace(/[^A-Z0-9]/g, "");
      if (taken && taken.has(out)) {
        let n = 2;
        while (taken.has(out + n)) n++;
        out = out + n;
      }
      return out;
    }
    // the name as it is usually said: "BCA · Cyber Security", "MCA"
    const SHORT = [
      [/^bachelor of computer applications?\b/i, "BCA"], [/^master of computer applications?\b/i, "MCA"],
      [/^bachelor of business administration\b/i, "BBA"], [/^master of business administration\b/i, "MBA"],
      [/^bachelor of commerce\b/i, "B.Com"], [/^master of commerce\b/i, "M.Com"],
      [/^bachelor of science\b/i, "B.Sc"], [/^master of science\b/i, "M.Sc"],
      [/^bachelor of technology\b/i, "B.Tech"], [/^master of technology\b/i, "M.Tech"],
      [/^bachelor of design\b/i, "B.Des"], [/^master of design\b/i, "M.Des"],
      [/^bachelor of arts\b/i, "BA"], [/^master of arts\b/i, "MA"],
    ];
    function short(name) {
      const n = String(name || "").trim();
      for (const [re, ab] of SHORT) {
        if (!re.test(n)) continue;
        const spec = n.replace(re, "")
          .replace(/\((?:[^()]*hon(?:ou)?rs[^()]*)\)/ig, " ")
          .replace(/^[\s(]*(?:with\s+)?(?:speciali[sz]ation\s+in|in)\s+/i, "")
          .replace(/^\(\s*with\s+speciali[sz]ation\s+in\s+/i, "")
          .replace(/[()]/g, " ").replace(/\s+/g, " ").trim();
        return spec ? `${ab} · ${spec}` : ab;
      }
      return "";
    }
    // the same programme, however it is written: "MCA", "Master of Computer
    // Application", "Bachelor of Computer Applications (Honours / …)"
    function same(a, b) {
      const norm = x => String(x || "").toLowerCase()
        .replace(/\((?:[^()]*hon(?:ou)?rs[^()]*)\)/g, " ").replace(/applications\b/g, "application")
        .replace(/[^a-z0-9]+/g, " ").trim();
      return !!a && !!b && norm(tidy(a)) === norm(tidy(b));
    }
    return { tidy, code, level, short, same };
  })();
  // run after every change: counts that follow a table, and the like
  const refreshers = [];
  // course groups that carry no credits
  const NON_CREDIT = ["Mandatory Non-Credit Course", "Mandatory Non-Credit Audit Course",   // an older draft's
                      "Mandatory Non-Credit"];                                             // a PG programme's
  let state = JSON.parse(document.getElementById("stage-data").textContent || "{}");

  const root = document.getElementById("sections");
  const issuesBox = document.getElementById("issues");
  const countsBox = document.getElementById("issue-counts");
  const saveNote = document.getElementById("save-note");

  const el = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  };

  // a note saying something fills itself in carries the yellow highlighter
  const AUTO_RE = /automatically|worked out from|filled (in|into) .*automatically|populated/i;
  function autoNote(node) {
    const t = node.textContent;
    if (!AUTO_RE.test(t)) return node;
    node.textContent = "";
    node.appendChild(el("span", "hl-auto", t));
    return node;
  }

  // ---------------------------------------------------------------- helpers

  function get(sectionKey) {
    return state[sectionKey];
  }

  function setVal(sectionKey, field, value) {
    state[sectionKey] = state[sectionKey] || {};
    state[sectionKey][field] = value;
    touch();
  }

  function rows(sectionKey) {
    if (!Array.isArray(state[sectionKey])) state[sectionKey] = [];
    return state[sectionKey];
  }

  function words(s) {
    return String(s || "").trim().split(/\s+/).filter(Boolean).length;
  }

  function lines(s) {
    return String(s || "").split("\n").map(x => x.trim()).filter(Boolean);
  }

  // ------------------------------------------------- keystroke-level typing

  // Integer fields accept digits only; name-like fields reject digits; etc.
  function constrain(input, def) {
    const t = def.type;
    input.addEventListener("keypress", (e) => {
      if (e.ctrlKey || e.metaKey || e.key.length > 1) return;
      if (t === "integer" && !/[0-9]/.test(e.key)) { e.preventDefault(); flash(input); }
      if (t === "number" && !/[0-9.\-]/.test(e.key)) { e.preventDefault(); flash(input); }
      if (t === "phone" && !/[0-9+ ]/.test(e.key)) { e.preventDefault(); flash(input); }
    });
    input.addEventListener("paste", (e) => {
      if (t !== "integer" && t !== "number") return;
      const text = (e.clipboardData || window.clipboardData).getData("text");
      if (!/^-?[0-9.]+$/.test(text.trim())) { e.preventDefault(); flash(input); }
    });
  }

  function flash(input) {
    input.style.borderColor = "var(--err)";
    clearTimeout(input._flashTimer);
    input._flashTimer = setTimeout(() => { input.style.borderColor = ""; }, 380);
  }

  // Mirror of validation.validate_field, for immediate feedback only.
  function checkField(def, value) {
    const label = def.label || def.name;
    if (def.type === "readonly") return null;

    const blank = value === null || value === undefined || value === "" ||
                  (Array.isArray(value) && !value.length);
    if (blank) return null; // "required" is reported on check/submit, not while typing

    if (def.type === "integer" || def.type === "number") {
      const n = Number(value);
      if (Number.isNaN(n)) return `${label} must be a number.`;
      if (def.type === "integer" && !Number.isInteger(n)) return `${label} must be a whole number.`;
      if (def.min !== undefined && def.min !== null && n < def.min)
        return `${label} cannot be less than ${def.min}. You typed ${value}.`;
      if (def.max !== undefined && def.max !== null && n > def.max)
        return `${label} cannot be more than ${def.max}. You typed ${value}.`;
      return null;
    }
    if (def.type === "email") {
      if (!/^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$/.test(String(value).trim()))
        return `${label} is not a valid email address.`;
      return null;
    }
    if (def.pattern) {
      let re;
      try { re = new RegExp(def.pattern); } catch (_) { re = null; }
      if (re && !re.test(String(value)))
        return `${label} is not in the expected format.${def.help ? " " + def.help : ""}`;
    }
    if (def.min_words && words(value) < def.min_words)
      return `${label} needs at least ${def.min_words} words. You have ${words(value)}.`;
    if (def.min_items && lines(value).length < def.min_items)
      return `${label} needs at least ${def.min_items} entries, one per line. You have ${lines(value).length}.`;
    return null;
  }

  let errSeq = 0;

  function attachLiveCheck(input, def, wrap) {
    const show = () => {
      const msg = checkField(def, readInput(input, def));
      wrap.querySelectorAll(":scope > .field-error").forEach(n => n.remove());
      input.classList.toggle("is-bad", !!msg);
      if (msg) {
        if (!input.id) input.id = `fld-${++errSeq}`;
        const errId = `${input.id}-error`;
        const node = el("span", "field-error", msg);
        node.id = errId;
        wrap.appendChild(node);
        input.setAttribute("aria-invalid", "true");
        describe(input, errId);
      } else {
        input.removeAttribute("aria-invalid");
        undescribe(input, `${input.id}-error`);
      }
    };
    // leaving a field with a wrong entry raises an alert as well as the
    // note under it
    const leave = () => {
      show();
      const msg = checkField(def, readInput(input, def));
      if (msg && window.Toast) {
        window.Toast.warning(msg, { title: def.label || "Check this entry",
                                    onClick: () => input.focus() });
      }
    };
    input.addEventListener("blur", leave);
    input.addEventListener("input", () => {
      if (input.classList.contains("is-bad")) show();
      touch();
    });
    input.addEventListener("change", show);
  }

  /** aria-describedby is a token list — add and remove without clobbering it. */
  function describe(input, id) {
    const ids = (input.getAttribute("aria-describedby") || "").split(/\s+/).filter(Boolean);
    if (!ids.includes(id)) ids.push(id);
    input.setAttribute("aria-describedby", ids.join(" "));
  }

  function undescribe(input, id) {
    const ids = (input.getAttribute("aria-describedby") || "")
      .split(/\s+/).filter(Boolean).filter(x => x !== id);
    if (ids.length) input.setAttribute("aria-describedby", ids.join(" "));
    else input.removeAttribute("aria-describedby");
  }

  function readInput(input, def) {
    if (def.type === "checkbox") return input.checked;
    return input.value;
  }

  // ------------------------------------------------------------- widgets

  // ---------------------------------------------- fixed text and module revision

  /** A block the university fixes, shown as the template shows it. */
  function fixedBlock(def) {
    const box = el("div", "fixed-block" + (def.office_filled ? " is-greyed" : ""));
    // filled in already by the Office (4. Reservation): said so on top, the whole block greyed out
    if (def.office_filled) box.appendChild(el("div", "fixed-by", "✓ Filled by the Office of Academic Affairs"));
    (def.fixed_table || []).forEach(part => {
      const row = el("div", "fixed-part");
      row.appendChild(el("div", "fixed-head", part.head));
      const body = el("div", "fixed-body");
      const items = el("div", "fixed-items");
      (part.items || []).forEach(t => items.appendChild(el("span", "fixed-item", t)));
      body.appendChild(items);
      if (part.note) body.appendChild(el("div", "fixed-note", part.note));
      row.appendChild(body);
      box.appendChild(row);
    });
    return box;
  }

  const ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X",
                 "XI", "XII", "XIII", "XIV", "XV"];

  function averageChange(mods) {
    const v = (Array.isArray(mods) ? mods : [])
      .filter(m => m && String(m.revised || "").trim())
      .map(m => num(m.pct)).filter(x => x !== null);
    if (!v.length) return null;
    return Math.round(v.reduce((a, b) => a + b, 0) / v.length * 100) / 100;
  }

  /** A list of names with "+ Add minor" and × on each: the programme's
      minors. Each is a list of courses in Annexure I (def.renames): renaming
      one renames its courses' minor, removing one removes its courses. */
  function nameList(def, value, onChange) {
    const word = def.item || "item";
    const items = (Array.isArray(value) ? value : []).map(x => String(x ?? ""));
    if (!items.length) items.push("");
    const R = def.renames;
    const box = el("div", "nl-box");
    const list = el("div", "nl-list");
    const foot = el("div", "nl-foot");
    box.appendChild(list);
    box.appendChild(foot);
    const changed = () => {
      onChange(items.slice());
      window.dispatchEvent(new CustomEvent("stage:buckets"));
    };
    const linked = name => R && name.trim()
      ? rows(R.section).filter(r => r && String(r[R.field] || "").trim() === name.trim()) : [];
    function draw() {
      list.textContent = "";
      foot.textContent = "";
      items.forEach((t, i) => {
        const row = el("div", "nl-item");
        row.appendChild(el("span", "nl-num", String(i + 1)));
        const input = el("input");
        input.type = "text";
        input.value = t;
        input.placeholder = def.placeholder || "";
        input.setAttribute("aria-label", `${word[0].toUpperCase() + word.slice(1)} ${i + 1}`);
        input.disabled = !!CTX.readonly;
        let before = t;
        input.addEventListener("input", () => {
          // its courses follow the new name
          linked(before).forEach(r => { r[R.field] = input.value.trim(); });
          items[i] = input.value;
          before = input.value;
          changed();
        });
        row.appendChild(input);
        if (!CTX.readonly && (items.length > 1 || t.trim())) {
          const x = el("button", "ol-x", "×");
          x.type = "button";
          x.title = `Remove ${t.trim() || word}`;
          x.setAttribute("aria-label", x.title);
          x.addEventListener("click", () => {
            const n = linked(items[i]).length;
            if (n && !window.confirm(`Remove the ${word} “${items[i].trim()}”? Its ${n} course${n === 1 ? "" : "s"} in Annexure I go too.`)) return;
            if (n) {
              const all = rows(R.section);
              for (let k = all.length - 1; k >= 0; k--) {
                if (all[k] && String(all[k][R.field] || "").trim() === items[i].trim()) all.splice(k, 1);
              }
            }
            items.splice(i, 1);
            if (!items.length) items.push("");
            draw();
            changed();
          });
          row.appendChild(x);
        }
        list.appendChild(row);
      });
      if (!CTX.readonly && items.length < (def.max_items || 20)) {
        const add = el("button", "btn btn-ghost btn-sm", `+ Add ${word}`);
        add.type = "button";
        add.addEventListener("click", () => {
          items.push("");
          draw();
          const last = list.querySelector(".nl-item:last-child input");
          if (last) last.focus();
        });
        foot.appendChild(add);
      }
    }
    draw();
    return box;
  }

  /** The DSE basket's tracks (Programme details): the three tracks side by
      side, each a column of its sub-tracks with "+ Add sub-track". A track
      is offered when it has a sub-track. Each sub-track is a list of
      courses in the basket below (def.renames): renaming one renames its
      courses' sub-track; removing one removes its courses.
      The value: {Professional: [...], Entrepreneurship: [...], Research: [...]}. */
  function trackTree(def, value, onChange) {
    const TR = def.tracks || ["Professional", "Entrepreneurship", "Research"];
    const R = def.renames;
    const tree = {};
    const v = (value && typeof value === "object" && !Array.isArray(value)) ? value : {};
    TR.forEach(t => {
      tree[t] = (Array.isArray(v[t]) ? v[t] : []).map(x => String(x ?? ""));
      if (!tree[t].length) tree[t].push("");
    });
    const out = () => Object.fromEntries(TR.map(t => [t, tree[t].slice()]));
    const changed = () => {
      onChange(out());
      window.dispatchEvent(new CustomEvent("stage:buckets"));
    };
    const match = (r, t, s) => r && String(r[R.field] || "").trim() === t &&
      String(r[R.sub] || "").trim() === String(s).trim();
    const linked = (t, s) => R && String(s).trim() ? rows(R.section).filter(r => match(r, t, s)) : [];
    const drop = (t, s) => {
      if (!R) return;
      const all = rows(R.section);
      for (let k = all.length - 1; k >= 0; k--) if (match(all[k], t, s)) all.splice(k, 1);
    };
    const box = el("div", "dse-tt-box");
    function draw() {
      box.textContent = "";
      TR.forEach(t => {
        const subs = tree[t];
        const col = el("div", "dse-tt-col" + (subs.some(x => x.trim()) ? " is-on" : ""));
        col.appendChild(el("div", "dse-tt-head", `${t} track`));
        const list = el("div", "dse-tt-list");
        subs.forEach((sv, i) => {
          const row = el("div", "dse-tt-item");
          row.appendChild(el("span", "nl-num", String(i + 1)));
          const input = el("input");
          input.type = "text";
          input.value = sv;
          input.placeholder = "Sub-track";
          input.setAttribute("aria-label", `${t} sub-track ${i + 1}`);
          input.disabled = !!CTX.readonly;
          let before = sv;
          input.addEventListener("input", () => {
            if (before.trim()) linked(t, before).forEach(r => { r[R.sub] = input.value.trim(); });
            subs[i] = input.value;
            before = input.value;
            col.classList.toggle("is-on", subs.some(x => x.trim()));
            changed();
          });
          row.appendChild(input);
          if (!CTX.readonly && (subs.length > 1 || sv.trim())) {
            const x = el("button", "ol-x", "×");
            x.type = "button";
            x.title = `Remove ${sv.trim() || "sub-track"}`;
            x.setAttribute("aria-label", x.title);
            x.addEventListener("click", () => {
              const n = linked(t, subs[i]).length;
              if (n && !window.confirm(`Remove the sub-track “${subs[i].trim()}”? Its ${n} course${n === 1 ? "" : "s"} in the DSE basket go too.`)) return;
              if (n) drop(t, subs[i]);
              subs.splice(i, 1);
              if (!subs.length) subs.push("");
              draw();
              changed();
            });
            row.appendChild(x);
          }
          list.appendChild(row);
        });
        col.appendChild(list);
        if (!CTX.readonly && subs.length < (def.max_items || 15)) {
          const add = el("button", "btn btn-ghost btn-sm", "+ Add sub-track");
          add.type = "button";
          add.addEventListener("click", () => {
            subs.push("");
            draw();
            const inputs = box.querySelectorAll(`input[aria-label^="${t} sub-track"]`);
            if (inputs.length) inputs[inputs.length - 1].focus();
          });
          col.appendChild(add);
        }
        box.appendChild(col);
      });
    }
    draw();
    return box;
  }

  /* Slot rows (Admin › Track based rules): in the programme structure the
     slot category — Minor, or DSE (Non-UGC) — makes a row "Minor 1",
     "Track Specialisation 1" …; its courses are entered in a pop-up and
     listed in the annexure (STAGE.slots.section), each carrying the row's
     slot_id, its label, semester and (Minors) credits. */
  const SLOTS = STAGE.slots || null;
  // Law's own Curriculum (app/law.py): its DSE specialisations, free marks and PO mapping
  const LAW = STAGE.law || null;
  // Law's LL.B.s, every batch: a course whose Course type is Non Credit carries no credits (no_credit in app/law.py)
  const nonCreditType = r => !!r && String(r.course_type || "") === "Non Credit (C.C)";
  // the list the slot rows are in: the programme structure, or an earlier batch's course list
  const SLOT_FROM = (SLOTS && SLOTS.from) || "semester_structure";
  const SLOT_NAME = /^(Minor|Track Specialisation|DSE|Specialisation Elective)[\s-]*\d+$/i;
  const isSlot = r => !!(SLOTS && r && r.nep_category === SLOTS.category);
  // a slot row shows its label, not a course of its own — unless it already had one
  const slotFresh = r => !String(r.course_code || "").trim() &&
    (!String(r.course_title || "").trim() || SLOT_NAME.test(String(r.course_title).trim()));
  function slotList() {
    const seen = new Set();
    return rows(SLOT_FROM).filter(r => {
      if (!isSlot(r)) return false;
      if (!r.slot_id) r.slot_id = "s" + Math.random().toString(36).slice(2, 10);
      if (seen.has(r.slot_id)) return false;      // Honours and Honours with Research list one row twice
      seen.add(r.slot_id);
      return true;
    });
  }
  const slotLabel = r => `${SLOTS.label} ${Math.max(0, slotList().findIndex(x => x.slot_id === r.slot_id)) + 1}`;
  const slotCourses = r => rows(SLOTS.section).filter(x => x && x.slot_id && x.slot_id === r.slot_id);
  // labels, semesters and credits follow the structure; true when anything changed
  function syncSlots() {
    if (!SLOTS) return false;
    let changed = false;
    const set = (o, k, v) => { if (v !== undefined && o[k] !== v) { o[k] = v; changed = true; } };
    const list = slotList();
    list.forEach((r, k) => {
      const label = `${SLOTS.label} ${k + 1}`;
      rows(SLOT_FROM).filter(x => x.slot_id === r.slot_id).forEach(x => {
        if (slotFresh(x)) { set(x, "course_title", label); set(x, "course_code", ""); }
      });
      slotCourses(r).forEach(c => {
        set(c, "slot", label);
        if (r.semester !== "" && r.semester != null) set(c, "semester", r.semester);
        if (num(r.credits) !== null) set(c, "credits", num(r.credits));
      });
    });
    return changed;
  }
  function slotButton(r) {
    const n = slotCourses(r).length;
    const b = el("button", "btn btn-ghost btn-sm slot-open", `→ Courses (${n})`);
    b.type = "button";
    b.title = `The courses offered in ${slotLabel(r)}`;
    b.addEventListener("click", () => slotPopup(r));
    if (!LAW) return b;
    // Law: the DSE's course for each specialisation, listed under its button
    const box = el("div", "law-kids");
    box.appendChild(b);
    slotCourses(r).forEach(c => {
      const line = el("div", "law-kid-line");
      line.appendChild(lawSpec(c.minor_title));
      line.appendChild(el("span", null, [c.course_code, c.course_title].filter(Boolean).join(" · ")));
      box.appendChild(line);
    });
    if (!n) box.appendChild(el("span", "small muted", "Honours specialisation — optional, may stay empty"));
    return box;
  }
  /* The School of Sciences (app/sos.py): Major (DSE), SEC (TD/PCL) and
     Multi-Disciplinary rows hold only a semester and a category; their
     courses, each with its own L-T-P-E, are typed in a pop-up and kept in
     STAGE.choice.section by the row's slot_id. Credits, CA and ESE are the
     row's: a student takes one course, so they count once. The row carries
     the first course's L-T-P-E, from which its credits are worked out.
     Law's Optional and Honours rows (app/law.py) work the same way, but their
     L-T-P-E stay on the row (no STAGE.choice.hours) and they may stay empty. */
  const CHOICE = STAGE.choice || null;
  const SOS = CHOICE && CHOICE.hours ? CHOICE : null;
  const CHOICE_ROW = CHOICE && new RegExp(`^(${Object.values(CHOICE.labels).map(x => x.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&")).join("|")}) \\d+$`);
  const LTPE = ["l", "t", "p", "e"];
  const FIGURES = ["credits", "cia", "ese", "total_marks"];
  const choiceCat = r => !!(CHOICE && r && CHOICE.labels[r.nep_category]);
  // a course typed on the row itself, before the pop-ups, stays there until it is moved
  const isChoice = r => choiceCat(r) && !String(r.course_code || "").trim() &&
    (!String(r.course_title || "").trim() || CHOICE_ROW.test(String(r.course_title).trim()));
  const choiceCourses = r => r.slot_id ? rows(CHOICE.section).filter(c => c && c.slot_id === r.slot_id) : [];
  function choiceList() {
    const seen = new Set(), n = {};
    return rows(CHOICE.from).filter(isChoice).filter(r => {
      if (!r.slot_id) r.slot_id = "c" + Math.random().toString(36).slice(2, 10);
      if (seen.has(r.slot_id)) return false;       // Honours and Honours with Research list one row twice
      seen.add(r.slot_id);
      return true;
    }).map(r => ({ row: r, label: `${CHOICE.labels[r.nep_category]} ${n[r.nep_category] = (n[r.nep_category] || 0) + 1}` }));
  }
  const choiceLabel = r => (choiceList().find(x => x.row.slot_id === r.slot_id) || {}).label || CHOICE.labels[r.nep_category];
  // SEC (TD/PCL) in an odd semester: no credits and no marks (no_credit in app/sos.py)
  const noCredit = r => choiceCat(r) && CHOICE.labels[r.nep_category] === "SEC (TD/PCL)" && num(r.semester) !== null && num(r.semester) % 2 === 1;
  // what was typed there is kept in "held", and comes back in an even semester
  function holdFigures(r) {
    const empty = k => r[k] === "" || r[k] == null;
    if (noCredit(r)) {
      const had = FIGURES.filter(k => !empty(k));
      if (!had.length) return false;
      r.held = Object.assign({}, r.held, Object.fromEntries(had.map(k => [k, r[k]])));
      had.forEach(k => { r[k] = ""; });
      return true;
    }
    if (!r.held) return false;
    FIGURES.forEach(k => { if (empty(k) && r.held[k] != null) r[k] = r.held[k]; });
    delete r.held;
    return true;
  }
  // the credits an L-T-P-E works out to; null when it is not whole
  const ltpeCredits = d => {
    const w = (CTX.calc || {}).weights || {}, h = LTPE.map(k => num(d[k]));
    return h.some(x => x === null) ? null
      : Math.round((h[0] * w.lecture + h[1] * w.tutorial + h[2] * w.practical + h[3] * w.experiential) * 100) / 100;
  };
  // a pop-up's table by keyboard: Enter goes to the next box, up and down to the line above or below
  function popupKeys(tb, last) {
    tb.addEventListener("keydown", e => {
      const at = e.target.closest("input, select");
      if (!at || e.isComposing || e.altKey || e.ctrlKey || e.metaKey) return;
      const go = x => { e.preventDefault(); if (x) { x.focus(); if (x.select) x.select(); } };
      if (e.key === "Enter") {
        const all = [...tb.querySelectorAll("input:not(:disabled), select:not(:disabled)")];
        go(all[all.indexOf(at) + 1] || last());
      } else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && at.tagName === "INPUT") {
        const tr = at.closest("tr"), to = e.key === "ArrowDown" ? tr.nextElementSibling : tr.previousElementSibling;
        if (to) go(to.children[[...tr.children].indexOf(at.closest("td"))].querySelector("input, select"));
      }
    });
  }
  // the four boxes L, T, P, E of a pop-up's line
  const ltpeBoxes = (d, k, ro) => LTPE.map(name => {
    const box = el("input", "num-cell choice-num");
    box.type = "text";
    box.inputMode = "numeric";
    box.value = d[name] == null ? "" : String(d[name]);
    box.setAttribute("aria-label", `${name.toUpperCase()}, course ${k + 1}`);
    box.disabled = ro;
    box.addEventListener("input", () => { d[name] = box.value.trim() !== "" && num(box.value) !== null ? num(box.value) : box.value; });
    return box;
  });
  // names, semesters and the carried L-T-P-E follow; true when anything changed
  function syncChoice() {
    if (!CHOICE || CTX.readonly) return false;
    let changed = false;
    const set = (o, k, v) => { if (o[k] !== v) { o[k] = v; changed = true; } };
    choiceList().forEach(({ row, label }) => {
      const mine = choiceCourses(row);
      rows(CHOICE.from).filter(x => x && x.slot_id === row.slot_id && isChoice(x)).forEach(x => {
        set(x, "course_title", label);
        if (SOS && mine.length) LTPE.forEach(k => { if (mine[0][k] !== undefined) set(x, k, mine[0][k]); });
        if (holdFigures(x)) changed = true;
      });
      mine.forEach(c => { set(c, "slot", label); if (row.semester != null && row.semester !== "") set(c, "semester", row.semester); });
    });
    return changed;
  }
  // a course typed on the row goes into the row's pop-up ("A1 / A2" is two courses)
  function choiceMoveIn(row) {
    const codes = String(row.course_code || "").split("/").map(x => x.trim()).filter(Boolean);
    let titles = String(row.course_title || "").split(" / ").map(x => x.trim());
    if (titles.length !== Math.max(1, codes.length)) titles = (codes.length ? codes : [""]).map(() => String(row.course_title || "").trim());
    const had = codes.length || titles[0];
    row.course_code = "";
    row.course_title = "";
    if (!row.slot_id) row.slot_id = "c" + Math.random().toString(36).slice(2, 10);
    if (had) titles.forEach((title, k) => rows(CHOICE.section).push(Object.assign({ course_code: codes[k] || "", course_title: title,
      semester: row.semester, slot_id: row.slot_id }, SOS ? Object.fromEntries(LTPE.map(k2 => [k2, row[k2] ?? ""]))
      : row.po_map ? { po_map: Object.assign({}, row.po_map) } : {})));
    if (!SOS) delete row.po_map;                 // each course keeps its own PO mapping
    syncChoice();
  }
  function choiceDrop(slotId, except) {
    if (rows(CHOICE.from).some(r => r && r !== except && r.slot_id === slotId)) return;
    const all = rows(CHOICE.section);
    for (let k = all.length - 1; k >= 0; k--) if (all[k] && all[k].slot_id === slotId) all.splice(k, 1);
  }
  function choiceButton(r) {
    const n = choiceCourses(r).length;
    const b = el("button", "btn btn-ghost btn-sm slot-open", `→ Courses (${n})`);
    b.type = "button";
    b.title = `The courses offered in ${choiceLabel(r)}`;
    b.addEventListener("click", () => choicePopup(r));
    if (SOS) return b;
    // Law: the row's courses, listed under its button
    const box = el("div", "law-kids");
    box.appendChild(b);
    choiceCourses(r).forEach(c => {
      const line = el("div", "law-kid-line", [c.course_code, c.course_title].filter(Boolean).join(" · "));
      if (tidy(c.stream)) line.appendChild(streamChip(c.stream));
      box.appendChild(line);
    });
    if (!n) box.appendChild(el("span", "small muted", "May stay empty"));
    return box;
  }
  // Law's LL.B.s: the stream an Honours course runs in, by its short name (stream_short in app/law.py)
  function streamChip(name) {
    const b = el("span", "law-sp law-sp-own", ((CHOICE.streams || []).find(x => x[0] === tidy(name)) || [])[1] || tidy(name));
    b.title = tidy(name);
    return b;
  }
  function choicePopup(r) {
    const streams = CHOICE.streams && CHOICE.streams_for === r.nep_category ? CHOICE.streams.map(x => x[0]) : null;
    const label = choiceLabel(r);
    const ro = !!CTX.readonly;
    const blank = from => Object.assign({ course_code: "", course_title: "" },
      SOS ? Object.fromEntries(LTPE.map(k => [k, (from || {})[k] ?? ""])) : {});
    const draft = choiceCourses(r).map(c => Object.assign({}, c));
    if (!draft.length) draft.push(blank(r));
    const body = el("div", "slot-body");
    body.appendChild(el("p", "slot-help", !SOS ? `Each course offered in ${label}. A student takes one of them, so the credits count once. ` +
      "L-T-P-E, credits, CA and ESE are filled on the row, in the list of courses." : `Each course offered in ${label}, with its own L-T-P-E. A student takes one of them. ` +
      (noCredit(r) ? "This is an odd semester, so it has no credits or marks." : "Credits, CA and ESE are filled on the row, in the list of courses.")));
    const t = el("table", "rt slot-table choice-table");
    const heads = ["#", "Course code", "Course title *"].concat(SOS ? ["L", "T", "P", "E"] : [], streams ? ["Stream"] : [], "");
    if (streams) {
      const dl = el("datalist");
      dl.id = "law-streams";
      streams.forEach(x => { const o = el("option"); o.value = x; dl.appendChild(o); });
      body.appendChild(dl);
    }
    const hr = el("tr");
    heads.forEach(h => hr.appendChild(el("th", null, h)));
    const thead = el("thead");
    thead.appendChild(hr);
    t.appendChild(thead);
    const tb = el("tbody");
    t.appendChild(tb);
    body.appendChild(t);
    const say = el("p", "choice-say");
    say.setAttribute("role", "alert");
    say.hidden = true;
    const draw = () => {
      tb.textContent = "";
      draft.forEach((d, k) => {
        const tr = el("tr");
        tr.appendChild(el("td", "rt-idx", String(k + 1)));
        const text = (name, ph, cls) => {
          const box = el("input", cls);
          box.type = "text";
          box.placeholder = ph;
          box.value = d[name] == null ? "" : String(d[name]);
          box.setAttribute("aria-label", `${ph}, course ${k + 1}`);
          box.disabled = ro;
          box.addEventListener("input", () => { d[name] = box.value; });
          return box;
        };
        [text("course_code", "Course code", "slot-code"), text("course_title", "Course title", "slot-title")]
          .concat(SOS ? ltpeBoxes(d, k, ro) : [], streams ? [text("stream", "Stream (optional)", "slot-stream")] : []).forEach((box, i) => {
            if (box.classList.contains("slot-stream")) box.setAttribute("list", "law-streams");
            const td = el("td");
            td.dataset.label = heads[i + 1].replace(" *", "");
            td.appendChild(box);
            tr.appendChild(td);
          });
        const td = el("td", "choice-x");
        if (!ro) {
          const x = el("button", "ol-x", "×");
          x.type = "button";
          x.title = `Remove course ${k + 1}`;
          x.setAttribute("aria-label", x.title);
          x.addEventListener("click", () => { draft.splice(k, 1); draw(); });
          td.appendChild(x);
        }
        tr.appendChild(td);
        tb.appendChild(tr);
      });
    };
    draw();
    const foot = el("div", "slot-foot");
    let ctl = null;
    if (!ro) {
      const add = el("button", "btn btn-ghost btn-sm pop-add", "+ Add a course");
      add.type = "button";
      add.addEventListener("click", () => {
        const last = draft[draft.length - 1];       // the same L-T-P-E, to change if it differs
        draft.push(blank(last || r));
        draw();
        const box = tb.querySelector("tr:last-child input");
        if (box) box.focus();
      });
      body.appendChild(add);
      body.appendChild(say);
      body.addEventListener("input", () => { say.hidden = true; });
      const cancel = el("button", "btn btn-ghost", "Cancel");
      cancel.type = "button";
      cancel.addEventListener("click", () => ctl.close());
      const ok = el("button", "btn btn-gold", "Save courses");
      ok.type = "button";
      ok.addEventListener("click", () => {
        const tx = x => String(x == null ? "" : x).trim();
        const keep = draft.filter(d => tx(d.course_code) || tx(d.course_title));
        const stop = msg => { say.textContent = msg; say.hidden = false; };
        if (keep.some(d => !tx(d.course_title))) return stop("Give each course its title, or remove the line.");
        const bad = keep.find(d => LTPE.some(n => tx(d[n]) && num(d[n]) === null));
        if (bad) return stop(`${tx(bad.course_title)}: L, T, P and E are numbers only.`);
        const cr = keep.map(ltpeCredits).filter((x, i, a) => x !== null && a.indexOf(x) === i);
        if (SOS && cr.length > 1 && CHOICE.labels[r.nep_category] !== "SEC (TD/PCL)")
          return stop(`A student takes one of these courses, so the L-T-P-E of each must work out to the same credits. Now: ${cr.join(", ")}.`);
        const all = rows(CHOICE.section);
        for (let k = all.length - 1; k >= 0; k--) if (all[k] && all[k].slot_id === r.slot_id) all.splice(k, 1);
        keep.forEach(d => all.push(Object.assign({}, d, { course_code: tx(d.course_code), course_title: tx(d.course_title),
          semester: r.semester, slot_id: r.slot_id, slot: label }, streams ? { stream: tx(d.stream) } : {})));
        // the row's credits follow the new L-T-P-E, unless the department typed its own
        if (SOS) rows(CHOICE.from).filter(x => x && x.slot_id === r.slot_id).forEach(x => {
          const was = ltpeCredits(x);
          if (!keep.length) LTPE.forEach(n => { x[n] = ""; });
          if (num(x.credits) === null || (was !== null && num(x.credits) === was)) {
            x._auto = [...new Set([...(x._auto || []), "credits"])];
            x._manual = (x._manual || []).filter(n => n !== "credits");
            if (!keep.length) x.credits = "";
          }
        });
        syncChoice();
        touch();
        ctl.close();
        slotRedraw();
      });
      foot.appendChild(cancel);
      foot.appendChild(ok);
    }
    ctl = Review.modal({ title: `${label} — courses`, sub: r.semester ? `Semester ${r.semester}` : "", body, foot: ro ? null : foot });
    ctl.panel.classList.add("slot-panel");
    if (SOS || streams) ctl.panel.classList.add("is-wide");
    popupKeys(tb, () => body.querySelector(".pop-add"));
    const first = body.querySelector("input");
    if (first && !ro) first.focus();
  }
  // the annexure: a short card, and every pop-up row's courses in one window
  function renderChoiceCard(section, host) {
    const card = el("div", "sg-summary");
    host.appendChild(card);
    const list = choiceList();
    const n = list.reduce((a, x) => a + choiceCourses(x.row).length, 0);
    const words = el("div", "sg-sum-words");
    words.appendChild(el("strong", null, section.title.replace(/ · .*$/, "")));
    words.appendChild(el("span", "small muted", list.length
      ? `${n} course${n === 1 ? "" : "s"} in ${list.length} row${list.length === 1 ? "" : "s"} (${list.map(x => x.label).join(", ")})`
      : `No pop-up rows yet: choose ${Object.values(CHOICE.labels).join(", ").replace(/, ([^,]*)$/, " or $1")} as a course category.`));
    card.appendChild(words);
    if (!list.length) return;
    const go = el("button", "btn btn-gold btn-sm sg-view", "View annexure →");
    go.type = "button";
    go.addEventListener("click", () => {
      let ctl = null;
      const box = el("div", "sg-box");
      const wrap = el("div", "sg-scroll");
      const t = el("table", "sg-table");
      const hr = el("tr");
      ["Row", "Sem", "Course code", "Course title"].concat(SOS ? "L-T-P-E" : []).forEach((h, i) => hr.appendChild(el("th", i < 2 ? "sg-key" : "sg-name", h)));
      t.appendChild(hr);
      choiceList().forEach(({ row, label }) => {
        const mine = choiceCourses(row);
        (mine.length ? mine : [null]).forEach((c, k) => {
          const tr = el("tr");
          if (!k) {
            const td = el("td", "sg-slot");
            td.rowSpan = mine.length || 1;
            const b = el("button", "sg-go", `${label} →`);
            b.type = "button";
            b.addEventListener("click", () => { ctl.close(); choicePopup(row); });
            td.appendChild(b);
            tr.appendChild(td);
            const sem = el("td", "sg-sem", String(row.semester || "—"));
            sem.rowSpan = mine.length || 1;
            tr.appendChild(sem);
          }
          (c ? [c.course_code, c.course_title, ["l", "t", "p", "e"].map(x => c[x] === "" || c[x] == null ? "–" : c[x]).join("-")]
            : ["—", "No courses yet", ""]).slice(0, SOS ? 3 : 2).forEach(v => tr.appendChild(el("td", null, v == null ? "" : String(v))));
          if (c && tidy(c.stream)) { tr.lastChild.appendChild(document.createTextNode(" ")); tr.lastChild.appendChild(streamChip(c.stream)); }
          t.appendChild(tr);
        });
      });
      wrap.appendChild(t);
      box.appendChild(wrap);
      ctl = Review.modal({ title: section.title, sub: "Open a row (→) to change its courses.", body: box });
      ctl.panel.classList.add("slot-panel", "is-wide");
    });
    card.appendChild(go);
  }

  /* Tracks and streams (Programme details), typed by the department:
     [{name, streams: [...]}]. A Minor's course carries its track (track_name)
     and stream (minor_title), so a new name is carried to them. The streams
     by themselves stay in details.minor_streams; one with no track — a minor
     named before the tracks — waits under "Track not chosen yet". */
  const tidy = x => String(x == null ? "" : x).trim();
  const sosTree = () => (Array.isArray((state.details || {}).sos_tracks) ? state.details.sos_tracks : [])
    .filter(t => t && typeof t === "object")
    .map(t => ({ name: String(t.name || ""), streams: (Array.isArray(t.streams) ? t.streams : []).map(x => String(x || "")) }));
  function sosLoose() {
    const under = new Set(sosTree().flatMap(t => t.streams.map(tidy)));
    const all = ((state.details || {}).minor_streams || []).map(tidy)
      .concat(rows("minors").filter(c => c && !tidy(c.track_name)).map(c => tidy(c.minor_title)));
    return all.filter((x, i, a) => x && !under.has(x) && a.indexOf(x) === i);
  }
  function sosStore(tree, loose) {
    if (!state.details || typeof state.details !== "object") state.details = {};
    state.details.sos_tracks = tree.map(t => ({ name: t.name, streams: t.streams.slice() }));
    state.details.minor_streams = tree.flatMap(t => t.streams.map(tidy)).concat(loose)
      .filter((x, i, a) => x && a.indexOf(x) === i);
  }
  const sosPlace = (stream, track) => rows("minors").forEach(c => {
    if (c && tidy(c.minor_title) === stream && !tidy(c.track_name)) c.track_name = track;
  });
  function sosTracks(def, value, onChange) {
    // kept as objects while on the page, so that a card or a line can be added
    // or taken away without drawing the others again
    const tree = sosTree().map(t => ({ name: t.name, streams: t.streams.filter(tidy).map(name => ({ name })) }))
      .filter(t => tidy(t.name) || t.streams.length);
    let loose = sosLoose();
    const ro = !!CTX.readonly;
    const max = def.max_items || 12;
    const box = el("div", "st-box");
    const grid = el("div", "st-grid");
    const looseBox = el("div", "st-loose-box");
    const changed = () => {
      sosStore(tree.map(t => ({ name: t.name, streams: t.streams.map(x => x.name) })), loose);
      onChange(state.details.sos_tracks);
      window.dispatchEvent(new CustomEvent("stage:buckets"));
    };
    const mine = (track, stream) => rows("minors").filter(c => c && tidy(track) && tidy(c.track_name) === tidy(track) &&
      (stream === undefined || (tidy(stream) && tidy(c.minor_title) === tidy(stream))));
    const remove = (what, name, list) => {
      const n = list.length;
      if (n && !window.confirm(`Remove the ${what} “${tidy(name)}”? Its ${n} course${n === 1 ? "" : "s"} in the Minors go too.`)) return false;
      const all = rows("minors");
      list.forEach(c => all.splice(all.indexOf(c), 1));
      return true;
    };
    const field = (v, ph, onIn) => {
      const i = el("input");
      i.type = "text";
      i.value = v;
      i.placeholder = ph;
      i.setAttribute("aria-label", ph);
      i.disabled = ro;
      i.addEventListener("input", () => onIn(i.value));
      return i;
    };
    const cross = (what, name, go) => {
      const x = el("button", "ol-x", "×");
      x.type = "button";
      x.title = `Remove ${what}`;
      x.setAttribute("aria-label", `Remove ${tidy(name) || what}`);
      x.addEventListener("click", go);
      return x;
    };
    // the new ones come in one after the other; the others stay still
    const enter = (node, n) => {
      node.classList.add("is-new");
      node.style.animationDelay = `${n * 90}ms`;
      node.addEventListener("animationend", () => node.classList.remove("is-new"), { once: true });
    };
    const leave = node => {
      node.classList.add("is-out");
      setTimeout(() => node.remove(), 200);
    };
    const flash = node => {
      node.classList.remove("is-hit");
      void node.offsetWidth;
      node.classList.add("is-hit");
    };
    /* A box to type names in, and its Add button. Enter adds too, commas part
       several names, and a name still in the box when it is left is added. */
    function adder(what, list, room, add) {
      const wrap = el("div", "st-add-wrap");
      const line = el("div", "st-add");
      const i = el("input");
      i.type = "text";
      i.placeholder = `Type a ${what} name`;
      i.setAttribute("aria-label", `Type a ${what} name`);
      const b = el("button", what === "track" ? "btn btn-primary btn-sm" : "btn btn-ghost btn-sm", "Add");
      b.type = "button";
      b.setAttribute("aria-label", `Add the ${what}`);
      const say = el("span", "st-say");
      say.setAttribute("role", "status");
      const go = () => {
        if (!box.isConnected) return;        // the page was drawn again
        const names = i.value.split(",").map(tidy).filter(Boolean);
        i.value = "";
        say.textContent = "";
        const twice = [], over = [];
        let n = 0;
        names.forEach(name => {
          const there = list().find(x => tidy(x.name).toLowerCase() === name.toLowerCase());
          if (there) { twice.push(name); flash(there.node); return; }
          if (list().length >= room) { over.push(name); return; }
          add(name, n);
          n += 1;
        });
        if (over.length) { i.value = over.join(", "); say.textContent = `Only ${room} can be added`; }
        else if (twice.length) say.textContent = `Already added: ${twice.join(", ")}`;
        if (n) { drawLoose(); changed(); }
      };
      b.addEventListener("click", () => { go(); i.focus(); });
      // the button takes no focus from the box, so its click is the one that adds
      b.addEventListener("mousedown", ev => ev.preventDefault());
      i.addEventListener("keydown", ev => {
        if (ev.key !== "Enter" || ev.isComposing) return;
        ev.preventDefault();
        go();
      });
      i.addEventListener("input", () => { say.textContent = ""; });
      i.addEventListener("blur", go);
      line.appendChild(i);
      line.appendChild(b);
      wrap.appendChild(line);
      wrap.appendChild(say);
      return wrap;
    }
    const number = () => tree.forEach((t, i) => { t.num.textContent = String(i + 1); });

    function addStream(t, x, n) {
      const line = el("div", "st-stream");
      x.node = line;
      line.appendChild(field(x.name, "Stream name", v => {
        mine(t.name, x.name).forEach(c => { c.minor_title = tidy(v); });
        x.name = v;
        changed();
      }));
      if (!ro) line.appendChild(cross("this stream", x.name, () => {
        if (!t.streams.includes(x) || !remove("stream", x.name, mine(t.name, x.name))) return;
        t.streams.splice(t.streams.indexOf(x), 1);
        leave(line);
        changed();
      }));
      t.list.appendChild(line);
      if (n !== undefined) enter(line, n);
    }
    function addCard(t, n) {
      const card = el("div", "st-card");
      t.node = card;
      t.num = el("span", "nl-num");
      t.list = el("div", "st-streams");
      const head = el("div", "st-head");
      head.appendChild(t.num);
      head.appendChild(field(t.name, "Track name", v => {
        mine(t.name).forEach(c => { c.track_name = tidy(v); });
        t.name = v;
        drawLoose();
        changed();
      }));
      if (!ro) head.appendChild(cross("this track", t.name, () => {
        if (!tree.includes(t) || !remove("track", t.name, mine(t.name))) return;
        tree.splice(tree.indexOf(t), 1);
        leave(card);
        number();
        drawLoose();
        changed();
      }));
      card.appendChild(head);
      card.appendChild(t.list);
      t.streams.forEach(x => addStream(t, x));
      if (!ro) card.appendChild(adder("stream", () => t.streams, 40, (name, k) => {
        const x = { name };
        t.streams.push(x);
        addStream(t, x, k);
      }));
      grid.appendChild(card);
      if (n !== undefined) enter(card, n);
    }
    // the minors named before the tracks, each to be put under one
    function drawLoose() {
      looseBox.textContent = "";
      if (!loose.length) return;
      const card = el("div", "st-loose");
      card.appendChild(el("strong", null, "Track not chosen yet"));
      loose.forEach(s => {
        const line = el("div", "st-loose-row");
        line.appendChild(el("span", null, s));
        const named = tree.filter(t => tidy(t.name));
        if (!ro && named.length) {
          const sel = el("select");
          sel.setAttribute("aria-label", `Track of ${s}`);
          sel.appendChild(new Option("Choose its track", ""));
          named.forEach(t => sel.appendChild(new Option(tidy(t.name), String(tree.indexOf(t)))));
          sel.addEventListener("change", () => {
            const t = tree[Number(sel.value)];
            if (sel.value === "" || !t) return;
            loose = loose.filter(x => x !== s);
            sosPlace(s, tidy(t.name));
            if (!t.streams.some(x => tidy(x.name) === s)) {
              const x = { name: s };
              t.streams.push(x);
              addStream(t, x, 0);
            }
            drawLoose();
            changed();
          });
          line.appendChild(sel);
        }
        card.appendChild(line);
      });
      looseBox.appendChild(card);
    }

    if (!ro) box.appendChild(adder("track", () => tree, max, (name, n) => {
      const t = { name, streams: [] };
      tree.push(t);
      addCard(t, n);
      number();
    }));
    else if (!tree.length) box.appendChild(el("p", "small muted", "No tracks entered."));
    tree.forEach(t => addCard(t));
    number();
    box.appendChild(grid);
    box.appendChild(looseBox);
    drawLoose();
    return box;
  }
  /* A Minor's pop-up in the School of Sciences: each course with its own
     L-T-P-E (the row's to begin with). In the current batch its track and
     stream are chosen from Programme details › Name of the tracks — a stream
     brings its track; an earlier batch has no tracks, and types the minor. */
  function sosMinorTable(r, label, body, ro, inp, xBtn, close) {
    const TREE = CHOICE.tracks ? sosTree().map(t => ({ name: tidy(t.name), streams: t.streams.map(tidy).filter(Boolean) })).filter(t => t.name) : [];
    const loose = CHOICE.tracks ? sosLoose() : [];
    const named = CHOICE.tracks ? [] : ((state.details || {}).minor_streams || []).map(tidy).filter(Boolean);
    const line = (track, stream, c) => {
      const d = { src: c || {}, track, stream, code: (c || {}).course_code || "", title: (c || {}).course_title || "" };
      const own = c && LTPE.some(k => tidy(c[k]) !== "");
      LTPE.forEach(k => { d[k] = (own ? c : r)[k] ?? ""; });
      return d;
    };
    const draft = slotCourses(r).map(c => line(tidy(c.track_name), tidy(c.minor_title), c));
    // a line ready for every stream (and for a track with no stream), or for every minor
    TREE.forEach(t => (t.streams.length ? t.streams : [""]).forEach(s => {
      if (!draft.some(d => d.track === t.name && (!s || d.stream === s))) draft.push(line(t.name, s));
    }));
    loose.concat(named).forEach(s => { if (!draft.some(d => d.stream === s)) draft.push(line("", s)); });
    if (CHOICE.tracks && !draft.length) {
      body.appendChild(el("p", "slot-help", "No tracks yet. Add them at the top of the page, in Programme details › Name of the tracks; then choose them here."));
      if (!ro) {
        const go = el("button", "btn btn-ghost btn-sm", "Go to Name of the tracks");
        go.type = "button";
        go.addEventListener("click", () => {
          close();
          const to = document.querySelector(".st-box");
          if (!to) return;
          to.scrollIntoView({ block: "center" });
          const box = to.querySelector("input");
          if (box) box.focus({ preventScroll: true });
        });
        body.appendChild(go);
      }
      return () => true;
    }
    if (!draft.length) draft.push(line("", ""));
    body.appendChild(el("p", "slot-help", CHOICE.tracks
      ? `The course each track and stream offers in ${label}. Choose the stream and its track is filled in. Semester and credits are the row's. ` +
        "New tracks and streams are added in Programme details › Name of the tracks."
      : `Each minor's course in ${label}, with its L-T-P-E. Semester and credits are the row's.`));
    const t = el("table", "rt slot-table sos-table");
    const heads = ["#"].concat(CHOICE.tracks ? ["Track", "Stream"] : ["Minor *"], ["Course code", "Course title *", "L", "T", "P", "E", ""]);
    const hr = el("tr");
    heads.forEach(h => hr.appendChild(el("th", null, h)));
    const thead = el("thead");
    thead.appendChild(hr);
    t.appendChild(thead);
    const tb = el("tbody");
    t.appendChild(tb);
    body.appendChild(t);
    if (named.length) {
      const dl = el("datalist");
      dl.id = "sos-minors";
      named.forEach(n => dl.appendChild(el("option", null, n)));
      body.appendChild(dl);
    }
    // a line's two lists, each kept to what the other allows
    const picks = (d, k) => {
      const make = (what) => {
        const s = el("select", "slot-pick");
        s.disabled = ro;
        s.setAttribute("aria-label", `${what}, course ${k + 1}`);
        return s;
      };
      const trk = make("Track"), str = make("Stream");
      const opt = (sel, value, text, on) => {
        const o = el("option", null, text);
        o.value = value;
        o.selected = !!on;
        sel.appendChild(o);
      };
      const owner = s => TREE.filter(x => x.streams.includes(s)).map(x => x.name);
      let list = [];                                // [track, stream] of each line of the stream list
      const paint = () => {
        trk.textContent = str.textContent = "";
        opt(trk, "", "Choose the track", !d.track);
        TREE.map(x => x.name).concat(d.track && !TREE.some(x => x.name === d.track) ? [d.track] : [])
          .forEach(n => opt(trk, n, n, n === d.track));
        list = TREE.filter(x => !d.track || x.name === d.track).flatMap(x => x.streams.map(s => [x.name, s]));
        loose.forEach(s => { if (!d.track || s === d.stream) list.push([d.track, s]); });
        if (d.stream && !list.some(x => x[1] === d.stream)) list.push([d.track, d.stream]);
        opt(str, "", list.length ? "Choose the stream" : "No streams", !d.stream);
        list.forEach(([n, s], i) => opt(str, String(i), !d.track && n ? `${s} (${n})` : s, s === d.stream));
      };
      trk.addEventListener("change", () => {
        d.track = trk.value;
        const mine = (TREE.find(x => x.name === d.track) || { streams: [] }).streams;
        // the stream stays when it is this track's (or has no track yet); a track's one stream is chosen
        if (d.track && !mine.includes(d.stream) && !loose.includes(d.stream)) d.stream = mine.length === 1 ? mine[0] : "";
        else if (!d.track && owner(d.stream).length) d.stream = "";
        paint();
      });
      str.addEventListener("change", () => {
        const x = str.value === "" ? ["", ""] : list[Number(str.value)];
        d.stream = x[1];
        if (x[0]) d.track = x[0];
        paint();
      });
      paint();
      return [trk, str];
    };
    const draw = () => {
      tb.textContent = "";
      draft.forEach((d, k) => {
        const tr = el("tr");
        tr.appendChild(el("td", "rt-idx", String(k + 1)));
        let who;
        if (CHOICE.tracks) who = picks(d, k);
        else {
          who = [inp(d.stream, "Minor (e.g. Data Science)", "slot-minor", v => { d.stream = v; })];
          if (named.length) who[0].setAttribute("list", "sos-minors");
        }
        who.concat([inp(d.code, "Course code", "slot-code", v => { d.code = v; }), inp(d.title, "Course title", "slot-title", v => { d.title = v; })],
          ltpeBoxes(d, k, ro))
          .forEach((x, i) => { const td = el("td"); td.dataset.label = heads[i + 1].replace(" *", ""); td.appendChild(x); tr.appendChild(td); });
        const td = el("td", "choice-x");
        if (!ro) td.appendChild(xBtn(`Remove row ${k + 1}`, () => { draft.splice(k, 1); draw(); }));
        tr.appendChild(td);
        tb.appendChild(tr);
      });
    };
    draw();
    popupKeys(tb, () => body.querySelector(".pop-add"));
    const say = el("p", "choice-say");
    say.setAttribute("role", "alert");
    say.hidden = true;
    if (!ro) {
      const add = el("button", "btn btn-ghost btn-sm pop-add", "+ Add a course");
      add.type = "button";
      add.addEventListener("click", () => {
        const last = draft[draft.length - 1];
        draft.push(line(CHOICE.tracks && last ? last.track : "", ""));      // the track of the line above
        draw();
        const boxes = tb.querySelectorAll("tr:last-child select, tr:last-child input");
        const box = boxes[CHOICE.tracks && last && last.track ? 1 : 0];
        if (box) box.focus();
      });
      body.appendChild(add);
      body.appendChild(say);
      ["input", "change"].forEach(x => body.addEventListener(x, () => { say.hidden = true; }));
    }
    return () => {
      const stop = msg => { say.textContent = msg; say.hidden = false; return false; };
      const keep = draft.filter(d => tidy(d.code) || tidy(d.title));
      if (keep.some(d => !tidy(d.title))) return stop("Give each course its title, or clear its code.");
      if (keep.some(d => !tidy(d.track) && !tidy(d.stream)))
        return stop(CHOICE.tracks ? "Choose the track or stream of each course." : "Give each course its minor.");
      const rowCr = num(r.credits);
      for (const d of keep) {
        const got = LTPE.filter(k => tidy(d[k]) !== "");
        if (got.some(k => num(d[k]) === null)) return stop(`${tidy(d.title)}: L, T, P and E are numbers only.`);
        if (got.length && got.length < 4) return stop(`${tidy(d.title)}: fill L, T, P and E, or leave all four empty to use the row's.`);
        const cr = ltpeCredits(d);
        if (got.length && rowCr && cr !== rowCr && !same(d))
          return stop(`${tidy(d.title)}: L-T-P-E works out to ${cr} credits, but ${label} has ${rowCr}.`);
      }
      const all = rows(SLOTS.section);
      for (let k = all.length - 1; k >= 0; k--) if (all[k] && all[k].slot_id === r.slot_id) all.splice(k, 1);
      const tree = sosTree();
      let left = loose.slice();
      keep.forEach(d => {
        const track = tidy(d.track), stream = tidy(d.stream);
        const c = Object.assign({}, d.src, { minor_title: stream, course_code: tidy(d.code), course_title: tidy(d.title),
          semester: r.semester, credits: rowCr, slot_id: r.slot_id, slot: label });
        if (CHOICE.tracks) c.track_name = track;
        // its own L-T-P-E is kept only where it differs, so that the rest follow the row
        LTPE.forEach(k => { if (same(d) || tidy(d[k]) === "") delete c[k]; else c[k] = num(d[k]); });
        all.push(c);
        if (!track) return;
        // a stream that had no track has one now
        const to = tree.find(x => tidy(x.name) === track);
        if (to && stream && left.includes(stream)) {
          to.streams = to.streams.filter(tidy).concat([stream]);
          left = left.filter(x => x !== stream);
          sosPlace(stream, track);
        }
      });
      if (CHOICE.tracks) sosStore(tree, left);
      else {
        if (!state.details || typeof state.details !== "object") state.details = {};
        const fresh = keep.map(d => tidy(d.stream)).filter((m, i, a) => !named.includes(m) && a.indexOf(m) === i);
        if (fresh.length) state.details.minor_streams = named.concat(fresh);
      }
      return true;
    };
    function same(d) { return LTPE.every(k => num(d[k]) === num(r[k])); }
  }
  // after a pop-up: the whole page again, where it was
  function slotRedraw() {
    const y = window.scrollY;
    render();
    window.scrollTo(0, y);
  }
  function slotPopup(r) {
    if (!SLOTS) return;
    slotList();
    const label = slotLabel(r);
    const ltpe = ["l", "t", "p", "e"].map(k => r[k]).every(v => v !== "" && v != null)
      ? ["l", "t", "p", "e"].map(k => r[k]).join("-") : "";
    const sub = [r.semester ? `Semester ${r.semester}` : "", ltpe ? `L-T-P-E ${ltpe}` : "",
                 num(r.credits) !== null ? `${num(r.credits)} credits` : ""].filter(Boolean).join(" · ");
    const ro = !!CTX.readonly;
    const body = el("div", "slot-body");
    const foot = el("div", "slot-foot");
    let ctl = null;
    const inp = (v, ph, cls, onIn, type) => {
      const i = el("input", cls);
      i.type = type || "text";
      i.value = v == null ? "" : String(v);
      i.placeholder = ph;
      i.setAttribute("aria-label", ph);
      i.disabled = ro;
      i.addEventListener("input", () => onIn(i.value));
      return i;
    };
    const xBtn = (title, onClick) => {
      const x = el("button", "ol-x", "×");
      x.type = "button";
      x.title = title;
      x.setAttribute("aria-label", title);
      x.addEventListener("click", onClick);
      return x;
    };
    let save;
    if (SOS) {
      save = sosMinorTable(r, label, body, ro, inp, xBtn, () => ctl.close());
    } else if (!SLOTS.tracks) {
      // each minor's (or DSE stream's) course for this slot
      const W = SLOTS.word || "Minor";
      // Law and Allied Healthcare: no DSE stream, just each course's code and title
      const NS = !!SLOTS.no_stream;
      const minors = () => NS ? [] : ((state.details || {}).minor_streams || []).map(x => String(x || "").trim()).filter(Boolean);
      const draft = slotCourses(r).map(c => ({ minor: c.minor_title || "", code: c.course_code || "", title: c.course_title || "", fixed: true, po: c.po_map }));
      // a row ready for every minor of the programme
      minors().forEach(m => { if (!draft.some(d => d.minor.trim() === m)) draft.push({ minor: m, code: "", title: "", fixed: true }); });
      if (!draft.length) draft.push({ minor: "", code: "", title: "" });
      const dl = el("datalist");
      dl.id = "slot-minors";
      minors().forEach(m => dl.appendChild(el("option", null, m)));
      body.appendChild(el("p", "slot-help", LAW
        ? `Optional. ${label}'s course for each specialisation: a student takes one, so its credits count once. Leave a line empty if there is no course for it. A course with no specialisation is for every student.`
        : NS
        ? `Each course offered in ${label}: its course code and title. Semester, L-T-P-E and credits are fixed — this row's.`
        : `Each ${W.toLowerCase()}'s course in ${label}: its course code and title. Semester, L-T-P-E and credits are fixed — this row's.`));
      const t = el("table", "rt slot-table");
      const hr = el("tr");
      (NS ? ["#", "Course code", "Course title *", ""] : ["#", LAW ? W : `${W} *`, "Course code", "Course title *", ""])
        .forEach(h => hr.appendChild(el("th", null, h)));
      const thead = el("thead");
      thead.appendChild(hr);
      t.appendChild(thead);
      const tb = el("tbody");
      t.appendChild(tb);
      body.appendChild(dl);
      body.appendChild(t);
      const draw = () => {
        tb.textContent = "";
        draft.forEach((d, k) => {
          const tr = el("tr");
          tr.appendChild(el("td", "rt-idx", String(k + 1)));
          let m;
          if (d.fixed && d.minor.trim()) m = el("span", "slot-fixed", d.minor);
          else {
            m = inp(d.minor, `${W} (e.g. ${LAW ? "Criminal Law" : "Data Science"})`, "slot-minor", v => { d.minor = v; });
            m.setAttribute("list", "slot-minors");
          }
          [NS ? null : m, inp(d.code, "Course code", "slot-code", v => { d.code = v; }),
           inp(d.title, "Course title", "slot-title", v => { d.title = v; })].filter(Boolean).forEach(x => {
            const td = el("td");
            td.appendChild(x);
            tr.appendChild(td);
          });
          const td = el("td");
          if (!ro) td.appendChild(xBtn(`Remove row ${k + 1}`, () => { draft.splice(k, 1); draw(); }));
          tr.appendChild(td);
          tb.appendChild(tr);
        });
      };
      draw();
      if (!ro) {
        const add = el("button", "btn btn-ghost btn-sm", NS || LAW ? "+ Add a course" : `+ Add a ${W.toLowerCase()}'s course`);
        add.type = "button";
        add.addEventListener("click", () => {
          draft.push({ minor: "", code: "", title: "" });
          draw();
          const last = tb.querySelector("tr:last-child input");
          if (last) last.focus();
        });
        body.appendChild(add);
      }
      save = () => {
        const keep = draft.filter(d => (!LAW && d.minor.trim()) || d.code.trim() || d.title.trim());
        if (keep.some(d => (!NS && !LAW && !d.minor.trim()) || !d.title.trim())) {
          window.alert(NS || LAW ? "Give each course its title, or remove the row."
            : `Give each course its ${W.toLowerCase()} and its title, or remove the row.`);
          return false;
        }
        const all = rows(SLOTS.section);
        for (let k = all.length - 1; k >= 0; k--) if (all[k] && all[k].slot_id === r.slot_id) all.splice(k, 1);
        keep.forEach(d => all.push({ minor_title: NS ? "" : d.minor.trim(), course_code: d.code.trim(), course_title: d.title.trim(),
          semester: r.semester, credits: num(r.credits), slot_id: r.slot_id, slot: label,
          ...(d.po ? { po_map: d.po } : {}) }));
        // a minor named here for the first time joins Programme details › Minors
        if (!state.details || typeof state.details !== "object") state.details = {};
        const have = minors();
        const fresh = keep.map(d => d.minor.trim()).filter((m, i, a) => m && !have.includes(m) && a.indexOf(m) === i);
        if (fresh.length) state.details.minor_streams = have.concat(fresh);
        return true;
      };
    } else {
      // Professional / Entrepreneurship / Research › sub-tracks › this slot's courses
      if (!state.details || typeof state.details !== "object") state.details = {};
      const TR = ["Professional", "Entrepreneurship", "Research"];
      const given = state.details.dse_tracks && typeof state.details.dse_tracks === "object" ? state.details.dse_tracks : {};
      const tree = Object.fromEntries(TR.map(t => [t, (Array.isArray(given[t]) ? given[t] : [])
        .map(x => String(x || "").trim()).filter(Boolean).map(x => ({ name: x, was: x }))]));
      const subFor = (t, name) => {
        name = String(name || "").trim();
        if (!TR.includes(t) || !name) return null;
        let so = tree[t].find(x => x.was === name);
        if (!so) { so = { name, was: name }; tree[t].push(so); }
        return so;
      };
      const cr = num(r.credits);
      const draft = slotCourses(r).map(c => ({ track: c.elective_track, so: subFor(c.elective_track, c.elective_subtrack),
        code: c.course_code || "", title: c.course_title || "" })).filter(d => d.so);
      // a course line ready under every sub-track
      const ready = () => TR.forEach(t => tree[t].forEach(so => {
        if (!draft.some(d => d.so === so)) draft.push({ track: t, so, code: "", title: "" });
      }));
      ready();
      const removed = [];                    // [track, sub-track] taken away, with their courses in every slot
      body.appendChild(el("p", "slot-help",
        `${label}: the course each sub-track offers in this slot — code and title. Semester ${r.semester || "—"}` +
        `${cr !== null ? `, ${cr} credits` : ""} and L-T-P-E are fixed — this row's. Sub-tracks named once stay the same in every ${SLOTS.label}.`));
      const grid = el("div", "slot-grid");
      body.appendChild(grid);
      const draw = () => {
        grid.textContent = "";
        TR.forEach(t => {
          const col = el("div", "slot-col");
          col.appendChild(el("div", "slot-col-head", `${t} track`));
          if (!tree[t].length) col.appendChild(el("p", "slot-none", "No sub-tracks yet."));
          tree[t].forEach((so, si) => {
            const box = el("div", "slot-sub");
            const head = el("div", "slot-sub-head");
            let name = null;
            if (so.was) {
              head.appendChild(el("span", "slot-sub-fixed", so.name));
            } else {
              name = inp(so.name, `Name the new ${t} sub-track`, "slot-sub-name", v => { so.name = v; });
              head.appendChild(name);
            }
            if (!ro) head.appendChild(xBtn(`Remove the sub-track ${so.name.trim() || si + 1}`, () => {
              const elsewhere = so.was ? rows(SLOTS.section).filter(c => c && c.elective_track === t &&
                String(c.elective_subtrack || "").trim() === so.was && c.slot_id !== r.slot_id).length : 0;
              if (so.was && !window.confirm(`Remove the sub-track “${so.was}” from every ${SLOTS.label}?` +
                (elsewhere ? ` Its ${elsewhere} course${elsewhere === 1 ? "" : "s"} in other slots go too.` : ""))) return;
              if (so.was) removed.push([t, so.was]);
              for (let k = draft.length - 1; k >= 0; k--) if (draft[k].so === so) draft.splice(k, 1);
              tree[t].splice(si, 1);
              draw();
            }));
            box.appendChild(head);
            draft.forEach((d, k) => {
              if (d.so !== so) return;
              const line = el("div", "slot-course");
              line.appendChild(inp(d.code, "Code", "slot-code", v => { d.code = v; }));
              line.appendChild(inp(d.title, "Course title", "slot-title", v => { d.title = v; }));
              if (!ro && draft.filter(x => x.so === so).length > 1)
                line.appendChild(xBtn("Remove this course", () => { draft.splice(k, 1); draw(); }));
              box.appendChild(line);
            });
            if (!ro) {
              const add = el("button", "slot-more", "+ another course");
              add.type = "button";
              add.addEventListener("click", () => {
                draft.push({ track: t, so, code: "", title: "" });
                draw();
                const boxes = grid.querySelectorAll(".slot-col")[TR.indexOf(t)].querySelectorAll(".slot-sub")[si]
                  .querySelectorAll(".slot-course .slot-code");
                if (boxes.length) boxes[boxes.length - 1].focus();
              });
              box.appendChild(add);
            }
            col.appendChild(box);
          });
          if (!ro) {
            const add = el("button", "btn btn-ghost btn-sm slot-add-sub", "+ Add sub-track");
            add.type = "button";
            add.addEventListener("click", () => {
              tree[t].push({ name: "", was: "" });
              ready();
              draw();
              const names = grid.querySelectorAll(".slot-col")[TR.indexOf(t)].querySelectorAll(".slot-sub-name");
              if (names.length) names[names.length - 1].focus();
            });
            col.appendChild(add);
          }
          grid.appendChild(col);
        });
      };
      draw();
      save = () => {
        for (const t of TR) {
          if (tree[t].some(so => !so.name.trim())) { window.alert(`Name the new ${t} sub-track, or remove it.`); return false; }
          const names = tree[t].map(so => so.name.trim().toLowerCase());
          if (new Set(names).size !== names.length) {
            window.alert(`Two ${t} sub-tracks have the same name — give each its own.`);
            return false;
          }
        }
        const keep = draft.filter(d => d.code.trim() || d.title.trim());
        if (keep.some(d => !d.title.trim())) { window.alert("Give each course its title, or clear its code."); return false; }
        const all = rows(SLOTS.section);
        for (let k = all.length - 1; k >= 0; k--) {
          const c = all[k];
          if (!c) continue;
          if (c.slot_id === r.slot_id || removed.some(([t, n]) => c.elective_track === t && String(c.elective_subtrack || "").trim() === n))
            all.splice(k, 1);
        }
        keep.forEach(d => all.push({ elective_track: d.track, elective_subtrack: d.so.name.trim(), course_code: d.code.trim(),
          course_title: d.title.trim(), credits: cr, semester: r.semester, slot_id: r.slot_id, slot: label }));
        state.details.dse_tracks = Object.fromEntries(TR.map(t => [t, tree[t].map(so => so.name.trim())]));
        return true;
      };
    }
    if (!ro) {
      const ok = el("button", "btn btn-gold", "Save courses");
      ok.type = "button";
      ok.addEventListener("click", () => {
        if (!save()) return;
        syncSlots();
        touch();
        ctl.close();
        slotRedraw();
      });
      const cancel = el("button", "btn btn-ghost", "Cancel");
      cancel.type = "button";
      cancel.addEventListener("click", () => ctl.close());
      foot.appendChild(cancel);
      foot.appendChild(ok);
    }
    ctl = Review.modal({ title: `${label} — courses`, sub, body, foot: ro ? null : foot });
    ctl.panel.classList.add("slot-panel");
    if (LAW) ctl.panel.classList.add("is-law");
    if (SOS) ctl.panel.classList.add("is-wide");
    if (SLOTS.tracks) ctl.panel.classList.add("is-wide");
    const first = body.querySelector(SOS ? "input, select" : "input");
    if (first && !ro) first.focus();
  }

  /** The slot annexure (Minors, Minor Tracks, DSE Tracks): filled from the
      structure's pop-ups and shown as the Course Matrix lays it out — a row
      for each slot, a column for each minor (or each track's sub-tracks).
      Nothing is typed here: → on a row opens that slot's pop-up. */
  function renderSlotGrid(section, host) {
    // on the page: a short card; the grid itself opens in a pop-up
    const card = el("div", "sg-summary");
    host.appendChild(card);
    let box = null;
    let ctl = null;
    function summary() {
      card.textContent = "";
      const list = slotList();
      const ids = new Set(list.map(r => r.slot_id));
      const all = rows(section.key).filter(Boolean);
      const n = all.filter(c => ids.has(c.slot_id)).length;
      const loose = all.length - n;
      const words = el("div", "sg-sum-words");
      words.appendChild(el("strong", null, section.title.replace(/ · .*$/, "")));
      words.appendChild(el("span", "small muted", list.length
        ? `${n} course${n === 1 ? "" : "s"} in ${list.length} ${SLOTS.label} slot${list.length === 1 ? "" : "s"}` +
          ` (${list.map(r => slotLabel(r)).join(", ")})`
        : `No ${SLOTS.label} rows yet — choose “${SLOTS.category_label || SLOTS.category}” as a course category in the programme structure.`));
      if (loose) words.appendChild(el("span", "sg-sum-warn", `${loose} course${loose === 1 ? "" : "s"} not in any ${SLOTS.label} — open the annexure to remove ${loose === 1 ? "it" : "them"}.`));
      card.appendChild(words);
      const go = el("button", "btn btn-gold btn-sm sg-view", "View annexure →");
      go.type = "button";
      go.addEventListener("click", open);
      card.appendChild(go);
    }
    function open() {
      box = el("div", "sg-box");
      draw();
      ctl = Review.modal({ title: section.title, sub: "Filled from the programme structure — open a slot (→) to change its courses.",
        body: box, onClose: () => { box = null; ctl = null; } });
      ctl.panel.classList.add("slot-panel");
      ctl.panel.classList.add("is-wide");
    }
    const TR = ["Professional", "Entrepreneurship", "Research"];
    const t = x => String(x == null ? "" : x).trim();
    const course = c => [t(c.course_title), t(c.course_code) ? `(${t(c.course_code)})` : ""].filter(Boolean).join(" ");
    function draw() {
      summary();
      if (!box) return;
      box.textContent = "";
      const list = slotList();
      const all = rows(section.key);
      const ids = new Set(list.map(r => r.slot_id));
      if (!list.length) box.appendChild(el("p", "sg-help", `No ${SLOTS.label} rows yet — in the programme structure above, choose “${SLOTS.category_label || SLOTS.category}” as a row's course category, and enter its courses in the pop-up.`));
      const cell = (tr, txt, cls) => { const td = el("td", cls, txt); tr.appendChild(td); return td; };
      // one table: Slot · Sem · a column for each name, the slot's courses in it
      const grid = (title, cls, names, pickRow) => {
        const card = el("div", "sg-card " + cls);
        const tbl = el("table", "sg-table");
        const head = el("thead");
        const band = el("tr");
        const th = el("th", "sg-band", title);
        th.colSpan = 2 + names.length;
        band.appendChild(th);
        head.appendChild(band);
        const hr = el("tr");
        ["Slot", "Sem"].concat(names).forEach((h, i) => hr.appendChild(el("th", i < 2 ? "sg-key" : "sg-name", h)));
        head.appendChild(hr);
        tbl.appendChild(head);
        const body = el("tbody");
        list.forEach(r => {
          const mine = slotCourses(r);
          const tr = el("tr");
          const sc = el("td", "sg-slot");
          const go = el("button", "sg-go", `${slotLabel(r)} →`);
          go.type = "button";
          go.title = `Open ${slotLabel(r)}'s courses`;
          go.addEventListener("click", () => { if (ctl) ctl.close(); slotPopup(r); });
          sc.appendChild(go);
          tr.appendChild(sc);
          cell(tr, t(r.semester) || "—", "sg-sem");
          names.forEach(n => {
            const cs = mine.filter(c => pickRow(c, n));
            const td = cell(tr, "", cs.length ? "" : "sg-none");
            if (!cs.length) td.textContent = "—";
            cs.forEach(c => td.appendChild(el("div", "sg-course", course(c))));
          });
          body.appendChild(tr);
        });
        tbl.appendChild(body);
        const wrap = el("div", "sg-scroll");
        wrap.appendChild(tbl);
        card.appendChild(wrap);
        box.appendChild(card);
      };
      if (list.length) {
        if (!SLOTS.tracks) {
          // the School of Sciences: a column for each track and stream with a course
          const name = c => CHOICE && CHOICE.tracks ? [t(c.track_name), t(c.minor_title)].filter(Boolean).join(" › ") : t(c.minor_title);
          const named = CHOICE && CHOICE.tracks ? [] : ((state.details || {}).minor_streams || []).map(t).filter(Boolean);
          all.forEach(c => { if (c && ids.has(c.slot_id) && name(c) && !named.includes(name(c))) named.push(name(c)); });
          // Law: a DSE course with no specialisation is for every student
          if (LAW && named.length && all.some(c => c && ids.has(c.slot_id) && !t(c.minor_title))) named.push("Common");
          grid(`Annexure I — ${SLOTS.label}`, "sg-minor", named.length ? named : [SLOTS.word || "Minor"], (c, n) => name(c) === n || (!named.length) || (LAW && n === "Common" && !t(c.minor_title)));
        } else {
          const tree = (state.details || {}).dse_tracks || {};
          TR.forEach((tk, i) => {
            const subs = (Array.isArray(tree[tk]) ? tree[tk] : []).map(t).filter(Boolean);
            all.forEach(c => { if (c && ids.has(c.slot_id) && c.elective_track === tk && t(c.elective_subtrack) && !subs.includes(t(c.elective_subtrack))) subs.push(t(c.elective_subtrack)); });
            if (!subs.length) return;
            grid(`${tk} track`, "sg-t" + i, subs, (c, n) => c.elective_track === tk && t(c.elective_subtrack) === n);
          });
          if (!box.querySelector(".sg-card"))
            box.appendChild(el("p", "bk-empty", `No sub-tracks yet — open a ${SLOTS.label} (→ Courses in the programme structure) and add them.`));
        }
      }
      // courses typed here before the slots: not in any slot — remove them
      const loose = all.filter(c => c && !ids.has(c.slot_id));
      if (loose.length) {
        const card = el("div", "sg-card sg-loose");
        card.appendChild(el("strong", null, `Not in any ${SLOTS.label} (${loose.length})`));
        card.appendChild(el("p", "sg-help", `Entered earlier, or their ${SLOTS.label} row was removed. Enter them again in a ${SLOTS.label}'s pop-up, and remove them here.`));
        loose.forEach(c => {
          const line = el("div", "sg-loose-row");
          line.appendChild(el("span", null, [SLOTS.tracks ? [c.elective_track, c.elective_subtrack].map(t).filter(Boolean).join(" › ") : t(c.minor_title),
            t(c.semester) ? `Sem ${t(c.semester)}` : "", course(c)].filter(Boolean).join(" · ") || "(empty row)"));
          if (!CTX.readonly) {
            const x = el("button", "ol-x", "×");
            x.type = "button";
            x.title = "Remove this course";
            x.setAttribute("aria-label", "Remove this course");
            x.addEventListener("click", () => {
              const k = all.indexOf(c);
              if (k >= 0) all.splice(k, 1);
              touch();
              draw();
            });
            line.appendChild(x);
          }
          card.appendChild(line);
        });
        box.appendChild(card);
      }
    }
    draw();
    window.addEventListener("stage:buckets", draw);
  }

  /** Annexure I: a list of courses for each minor named in Programme
      details (section.buckets_from), each with its own "+ Add a course".
      The rows stay one list, each carrying its minor (section.bucket_field). */
  function renderBuckets(section, host) {
    const [bsec, bname] = section.buckets_from.split(".");
    const BF = section.bucket_field;
    // what each list is: a Minor, or (AICTE) a DSE Track
    const WORD = section.bucket_label || "Minor";
    const word = WORD.toLowerCase();
    // the DSE basket: each track's sub-tracks, a list of courses each
    const BS = section.bucket_sub;
    const cols = section.columns.filter(c => c.name !== BF && c.name !== BS);
    const uniq = a => a.map(x => String(x || "").trim()).filter(Boolean).filter((x, i, b) => b.indexOf(x) === i);
    const tree = () => {
      const v = (state[bsec] || {})[bname];
      return (v && typeof v === "object" && !Array.isArray(v)) ? v : {};
    };
    const names = () => {
      // the DSE basket: the tracks with a sub-track, in their fixed order
      if (BS) return Object.keys(tree()).filter(t => subsOf(t).length);
      const v = (state[bsec] || {})[bname];
      return uniq(Array.isArray(v) ? v : []);
    };
    const subsOf = t => uniq(Array.isArray(tree()[t]) ? tree()[t] : []);
    const trimmed = (r, f) => String((r || {})[f] || "").trim();
    // a basket course takes L-T-P-E and credits from its slot in the
    // programme structure: that semester's Track core / Track elective row
    function trackSlot(row) {
      const sem = num(row.semester);
      if (sem === null) return null;
      const slots = rows("semester_structure").filter(r => r && num(r.semester) === sem).filter(r => {
        const t = String(r.course_title || "").toLowerCase();
        const cat = String(r.nep_category || "");
        return t.includes("track") || cat.toLowerCase().includes("elective") || cat.includes("(DSE)") || cat.includes("(PEC)");
      });
      // a sub-track's first course in the semester: the first Track course; its second: the next
      const mates = rows(section.key).filter(r => r && trimmed(r, BF) === trimmed(row, BF) &&
        trimmed(r, BS) === trimmed(row, BS) && num(r.semester) === sem);
      const k = Math.max(0, mates.indexOf(row));
      return slots[k] || slots[slots.length - 1] || null;
    }
    function fillFromSlot(row) {
      const slot = trackSlot(row);
      if (!slot) return false;
      if (num(slot.credits) !== null) row.credits = num(slot.credits);
      return true;
    }
    const box = el("div", "bk-box");
    host.appendChild(box);
    function cell(c, row) {
      const td = el("td");
      const holder = el("div");
      holder.dataset.field = c.name;
      holder.appendChild(makeInput(c, row[c.name], v => {
        row[c.name] = v;
        // a semester chosen: its credits follow the structure
        const filled = BS && c.name === "semester" && fillFromSlot(row);
        touch();
        if (filled) draw(); else counts();
      }));
      td.appendChild(holder);
      return td;
    }
    function table(list, opts) {
      const all = rows(section.key);
      const wrap = el("div", "rt-wrap");
      const t = el("table", "rt");
      const htr = el("tr");
      htr.appendChild(el("th", null, "#"));
      if (opts.pick) htr.appendChild(el("th", null, WORD + " *"));
      if (opts.pick && BS) htr.appendChild(el("th", null, "Sub-track *"));
      cols.forEach(c => {
        const th = el("th", null, (c.short || c.label) + (c.required ? " *" : ""));
        if (c.type === "integer") th.className = "num-col";
        else if (c.width) th.style.width = c.width;
        htr.appendChild(th);
      });
      if (!CTX.readonly) htr.appendChild(el("th"));
      const thead = el("thead");
      thead.appendChild(htr);
      t.appendChild(thead);
      const tb = el("tbody");
      list.forEach((row, n) => {
        const tr = el("tr");
        tr.dataset.row = all.indexOf(row);
        tr.appendChild(el("td", "rt-idx", String(n + 1)));
        if (opts.pick) {
          const c = { name: BF, label: WORD, type: "select", required: true, options: names() };
          const td = el("td");
          const holder = el("div");
          holder.dataset.field = BF;
          holder.appendChild(makeInput(c, row[BF], v => { row[BF] = v; touch(); draw(); }));
          td.appendChild(holder);
          tr.appendChild(td);
          if (BS) {
            const sc = { name: BS, label: "Sub-track", type: "select", required: true, options: subsOf(trimmed(row, BF)) };
            const td2 = el("td");
            const h2 = el("div");
            h2.dataset.field = BS;
            h2.appendChild(makeInput(sc, row[BS], v => { row[BS] = v; touch(); draw(); }));
            td2.appendChild(h2);
            tr.appendChild(td2);
          }
        }
        cols.forEach(c => tr.appendChild(cell(c, row)));
        if (!CTX.readonly) {
          const td = el("td", "rt-del");
          const x = el("button", null, "×");
          x.type = "button";
          x.title = "Remove this row";
          x.setAttribute("aria-label", "Remove this row");
          x.addEventListener("click", () => {
            const k = all.indexOf(row);
            if (k >= 0) all.splice(k, 1);
            touch();
            draw();
          });
          td.appendChild(x);
          tr.appendChild(td);
        }
        tb.appendChild(tr);
      });
      t.appendChild(tb);
      wrap.appendChild(t);
      return wrap;
    }
    // each minor's "6 courses · 24 credits", kept up to date as credits are typed
    const heads = [];
    function counts() {
      const all = rows(section.key);
      heads.forEach(([keep, span]) => {
        const list = all.filter(keep);
        const cr = list.reduce((a, r) => a + (num(r.credits) || 0), 0);
        span.textContent = `${list.length} course${list.length === 1 ? "" : "s"} · ${cr} credits`;
      });
    }
    function draw() {
      box.textContent = "";
      heads.length = 0;
      const all = rows(section.key);
      const ns = names();
      if (!ns.length) {
        box.appendChild(el("p", "bk-empty", BS
          ? `Switch on a track under ${DETAILS_BOX} (above) and name its sub-tracks — each sub-track gets its list of courses here.`
          : WORD === "Minor"
          ? "Name the minors under Programme details › Minors (above) — each one gets its list of courses here."
          : `Name the ${word}s under Programme details (above) — each one gets its list of courses here.`));
      }
      // the "+ Add a course" button: a fresh row in that list, shown and focused
      function addButton(label, preset) {
        const add = el("button", "btn btn-ghost btn-sm", label);
        add.type = "button";
        add.addEventListener("click", () => {
          const row = Object.assign(freshRow(section), preset);
          all.push(row);
          touch();
          draw();
          const tr = box.querySelector(`tr[data-row="${all.length - 1}"]`);
          if (tr) {
            tr.scrollIntoView({ behavior: "smooth", block: "center" });
            tr.classList.add("rt-new");
            setTimeout(() => tr.classList.remove("rt-new"), 1600);
            const f = tr.querySelector("select, input");
            if (f) f.focus({ preventScroll: true });
          }
        });
        return add;
      }
      if (BS) {
        ns.forEach(t => {
          const card = el("div", "bk-card");
          const head = el("div", "bk-head");
          head.appendChild(el("span", "bk-tag", WORD));
          head.appendChild(el("strong", null, t));
          const cnt = el("span", "bk-count");
          head.appendChild(cnt);
          heads.push([r => trimmed(r, BF) === t, cnt]);
          card.appendChild(head);
          const subs = subsOf(t);
          if (!subs.length) {
            card.appendChild(el("p", "bk-empty", `Name the ${t} track's sub-tracks under ${DETAILS_BOX} (above) — each one gets its list of courses here.`));
          }
          subs.forEach(sub => {
            const keep = r => r && trimmed(r, BF) === t && trimmed(r, BS) === sub;
            const list = all.filter(keep);
            const blk = el("div", "bk-sub");
            const sh = el("div", "bk-head");
            sh.appendChild(el("span", "bk-tag bk-tag-sub", "Sub-track"));
            sh.appendChild(el("strong", null, sub));
            const sc = el("span", "bk-count");
            sh.appendChild(sc);
            heads.push([keep, sc]);
            blk.appendChild(sh);
            if (list.length) blk.appendChild(table(list, {}));
            if (!CTX.readonly) blk.appendChild(addButton(`+ Add a course to ${sub}`, { [BF]: t, [BS]: sub }));
            card.appendChild(blk);
          });
          box.appendChild(card);
        });
      }
      if (!BS) ns.forEach(n => {
        const list = all.filter(r => r && String(r[BF] || "").trim() === n);
        const card = el("div", "bk-card");
        const head = el("div", "bk-head");
        head.appendChild(el("span", "bk-tag", WORD));
        head.appendChild(el("strong", null, n));
        const cnt = el("span", "bk-count");
        head.appendChild(cnt);
        heads.push([r => r && trimmed(r, BF) === n, cnt]);
        card.appendChild(head);
        if (list.length) card.appendChild(table(list, {}));
        if (!CTX.readonly) card.appendChild(addButton(`+ Add a course to ${n}`, { [BF]: n }));
        box.appendChild(card);
      });
      counts();
      // courses whose minor is no longer in the list: choose one for each
      const loose = all.filter(r => r && (!ns.includes(trimmed(r, BF)) ||
        (BS && !subsOf(trimmed(r, BF)).includes(trimmed(r, BS)))));
      if (loose.length) {
        const card = el("div", "bk-card bk-loose");
        const head = el("div", "bk-head");
        head.appendChild(el("strong", null, `Not under any ${word}`));
        head.appendChild(el("span", "bk-count", `Choose the ${word} for each, or remove it.`));
        card.appendChild(head);
        card.appendChild(table(loose, { pick: true }));
        box.appendChild(card);
      }
    }
    draw();
    window.addEventListener("stage:buckets", draw);
  }

  /** A programme's POs (or PSOs): PO1 open to describe, "+ Add PO2" for the
      next, × on each to take it away — the ones after it move up (PO2
      becomes PO1), and every course's CO-PO-PSO Mapping moves with them. */
  function outcomeList(def, value, onChange) {
    const prefix = def.prefix || "";
    const items = (Array.isArray(value) ? value : [])
      .map(x => String((x && typeof x === "object" ? x.text : x) ?? ""));
    if (!items.length) items.push("");
    const box = el("div", "ol-box");
    const list = el("div", "ol-list");
    const foot = el("div", "ol-foot");
    box.appendChild(list);
    box.appendChild(foot);
    const emit = () => onChange(items.slice());
    function draw() {
      list.textContent = "";
      foot.textContent = "";
      items.forEach((t, i) => {
        const name = prefix + (i + 1);
        const row = el("div", "ol-item");
        row.appendChild(el("span", "ol-name", name));
        const ta = el("textarea");
        ta.rows = 2;
        ta.value = t;
        ta.placeholder = `Describe ${name}`;
        ta.setAttribute("aria-label", name);
        ta.disabled = !!CTX.readonly;
        ta.addEventListener("input", () => { items[i] = ta.value; emit(); });
        row.appendChild(ta);
        // any one comes away, the first too; with only one left, × empties it
        if (!CTX.readonly && (items.length > 1 || t.trim())) {
          const x = el("button", "ol-x", "×");
          x.type = "button";
          x.title = `Remove ${name}`;
          x.setAttribute("aria-label", `Remove ${name}`);
          x.addEventListener("click", () => {
            const later = i < items.length - 1
              ? ` ${prefix}${i + 2} becomes ${name}, and so on — every course's mapping moves with them.`
              : " Its column goes from every course's mapping.";
            if (items[i].trim() && !window.confirm(`Remove ${name}?${later}`)) return;
            items.splice(i, 1);
            if (!items.length) items.push("");
            if (LAW && prefix === "PO") lawPoGone(i + 1);
            draw();
            emit();
          });
          row.appendChild(x);
        }
        list.appendChild(row);
      });
      if (!CTX.readonly && items.length < (def.max_items || 20)) {
        const add = el("button", "btn btn-ghost btn-sm", `+ Add ${prefix}${items.length + 1}`);
        add.type = "button";
        add.addEventListener("click", () => {
          items.push("");
          draw();
          emit();
          const last = list.querySelector(".ol-item:last-child textarea");
          if (last) last.focus();
        });
        foot.appendChild(add);
      }
    }
    draw();
    return box;
  }

  /** Module by module: the previous syllabus beside the revised one, and the
      % change between them, typed by the department. */
  function moduleCompare(def, value, onChange) {
    const mods = (Array.isArray(value) ? value : []).map(m => Object.assign({}, m));
    if (!mods.length && !CTX.readonly) mods.push({});
    const box = el("div", "mc-box");
    const list = el("div", "mc-list");
    const foot = el("div", "mc-foot");
    const avg = el("span", "mc-avg");
    box.appendChild(list);
    box.appendChild(foot);

    const emit = () => {
      const a = averageChange(mods);
      avg.textContent = a === null ? "" : `Average change across modules: ${fmt(a)}%`;
      onChange(mods.map(m => Object.assign({}, m)));
    };

    function draw() {
      list.textContent = "";
      mods.forEach((m, i) => {
        const card = el("div", "mc-item");
        const head = el("div", "mc-head");
        head.appendChild(el("strong", null, `Module ${ROMAN[i] || i + 1}`));
        head.appendChild(el("span", "spacer"));
        const pctWrap = el("label", "mc-pct");
        pctWrap.appendChild(el("span", null, "% change"));
        const pct = el("input");
        pct.type = "text";
        pct.inputMode = "decimal";
        // typed by the department, never worked out for it
        if (!m.pct_manual) m.pct = null;
        pct.value = m.pct ?? "";
        pct.placeholder = "Enter";
        pct.title = "Type the percentage of change in this module";
        pct.addEventListener("input", () => {
          const v = pct.value.trim();
          m.pct = v === "" ? null : Number(v);
          m.pct_manual = v !== "";
          emit();
        });
        pctWrap.appendChild(pct);
        pctWrap.appendChild(el("span", null, "%"));
        head.appendChild(pctWrap);
        if (!CTX.readonly) {
          const rm = el("button", "btn btn-ghost btn-sm", "Remove");
          rm.type = "button";
          rm.setAttribute("aria-label", `Remove module ${i + 1}`);
          rm.addEventListener("click", () => { mods.splice(i, 1); draw(); emit(); });
          head.appendChild(rm);
        }
        card.appendChild(head);

        const cols = el("div", "mc-cols");
        [["previous", "Previous syllabus", "Leave empty for a new module"],
         ["revised", "Revised syllabus", "Module title (hours) — content"]].forEach(([k, label, ph]) => {
          const f = el("label", "mc-col");
          f.appendChild(el("span", "mc-col-label", label));
          const t = el("textarea");
          t.rows = 5;
          t.placeholder = ph;
          t.value = m[k] || "";
          if (CTX.readonly) t.disabled = true;
          t.addEventListener("input", () => {
            m[k] = t.value;
            emit();
          });
          f.appendChild(t);
          cols.appendChild(f);
        });
        card.appendChild(cols);
        if (CTX.readonly) pct.disabled = true;
        list.appendChild(card);
      });
    }


    if (!CTX.readonly) {
      const add = el("button", "btn btn-ghost btn-sm", "+ Add module");
      add.type = "button";
      add.addEventListener("click", () => { mods.push({}); draw(); emit(); });
      foot.appendChild(add);
    }
    foot.appendChild(avg);
    draw();
    const a = averageChange(mods);
    avg.textContent = a === null ? "" : `Average change across modules: ${fmt(a)}%`;
    return box;
  }

  /** One course's revision, laid out as the syllabus revision document lays
      it out: the previous and latest year, title and code side by side, then
      each module previous-beside-revised with its % change, and the average. */
  /* One module as the syllabus template sets it out: "Module No. N:" its
     title, its hours, and the content under them. */
  function moduleBlock(m, changed, i) {
    const wrapB = el("div", "mod-block");
    const top = el("div", "mod-top");
    top.appendChild(el("span", "mod-no", `Module No. ${i + 1}:`));
    const title = el("input", "mod-title");
    title.type = "text";
    title.placeholder = "Title of the module";
    title.value = m.title ?? "";
    const hrs = el("input", "mod-hours");
    hrs.type = "text";
    hrs.inputMode = "numeric";
    hrs.placeholder = "Hrs";
    hrs.value = m.hours ?? "";
    hrs.title = "Hours for this module";
    const content = el("textarea", "mod-content");
    content.rows = 5;
    content.placeholder = "Content of the module";
    content.value = m.revised ?? "";
    if (CTX.readonly) { title.disabled = hrs.disabled = content.disabled = true; }
    title.addEventListener("input", () => { m.title = title.value; changed(); });
    hrs.addEventListener("input", () => {
      hrs.value = hrs.value.replace(/[^0-9]/g, "");
      m.hours = hrs.value === "" ? "" : Number(hrs.value);
      changed();
      wrapB.dispatchEvent(new CustomEvent("mod:hours", { bubbles: true }));
    });
    content.addEventListener("input", () => { m.revised = content.value; changed(); });
    top.appendChild(title);
    const hw = el("span", "mod-hours-w");
    hw.appendChild(el("span", null, "Hours"));
    hw.appendChild(hrs);
    top.appendChild(hw);
    wrapB.appendChild(top);
    wrapB.appendChild(content);
    return wrapB;
  }

  // the modules' hours against the course's total teaching hours
  function hoursRow(mods, row, span) {
    const tr = el("tr", "mod-sum");
    const td = el("td");
    td.colSpan = span;
    const paint = () => {
      const sum = mods.reduce((a, m) => a + (num(m.hours) || 0), 0);
      const want = num(row.teaching_hours);
      td.textContent = "";
      td.appendChild(el("span", null, `Total hours of the modules: ${sum}`));
      if (want !== null) {
        const ok = sum === want;
        td.appendChild(el("span", "mod-sum-note" + (ok ? " is-ok" : " is-off"),
          ok ? ` — matches the ${want} teaching hours` : ` — the course has ${want} teaching hours`));
      }
    };
    paint();
    tr.addEventListener("mod:hours", paint);
    setTimeout(() => tr.closest("table")?.addEventListener("mod:hours", paint), 0);
    return tr;
  }

  /** An earlier batch's syllabus: the template's modules, no comparison. */
  function plainModules(def, row, commit) {
    if (!Array.isArray(row[def.name])) row[def.name] = [];
    const mods = row[def.name];
    if (!mods.length && !CTX.readonly) mods.push({});
    const wrap = el("div", "rt-wrap rv-wrap mod-wrap");
    const table = el("table", "rv-table mod-table");
    const head = el("thead");
    const hr = el("tr");
    const th = el("th", null, "Syllabus");
    th.colSpan = 2;
    hr.appendChild(th);
    head.appendChild(hr);
    table.appendChild(head);
    const body = el("tbody");
    table.appendChild(body);
    wrap.appendChild(table);
    function draw() {
      body.textContent = "";
      mods.forEach((m, i) => {
        const tr = el("tr", "rv-module");
        const td = el("td");
        td.colSpan = 2;
        td.appendChild(moduleBlock(m, commit, i));
        if (!CTX.readonly) {
          const rm = el("button", "rv-remove", "Remove");
          rm.type = "button";
          rm.setAttribute("aria-label", `Remove module ${i + 1}`);
          rm.addEventListener("click", () => { mods.splice(i, 1); draw(); commit(); });
          td.appendChild(rm);
        }
        tr.appendChild(td);
        body.appendChild(tr);
      });
      if (!CTX.readonly) {
        const tr = el("tr", "rv-add");
        const td = el("td");
        td.colSpan = 2;
        const add = el("button", "btn btn-ghost btn-sm", "+ Add module");
        add.type = "button";
        add.addEventListener("click", () => { mods.push({}); draw(); commit(); });
        td.appendChild(add);
        tr.appendChild(td);
        body.appendChild(tr);
      }
      body.appendChild(hoursRow(mods, row, 2));
    }
    draw();
    return wrap;
  }

  /* Skill highlights in the Syllabus (the test department), as the
     Office marks a syllabus by hand: each course outcome, and each phrase of a module, in
     blue (Employability), yellow (Entrepreneurship) or green (Skill
     Development). Claude Haiku marks a module on its own once it is written
     (on leaving the box, or a moment after typing stops); a click on a
     phrase changes its colour. Saved on the module: skill_spans [{t, k}],
     skills_text (the text they belong to) and skills (the tags in it). */
  const SKILLS = [["employability", "Employability"], ["entrepreneurship", "Entrepreneurship"],
                  ["skill_development", "Skill Development"]];
  const SKILL_CYCLE = ["employability", "entrepreneurship", "skill_development", ""];
  const SKILL_LABEL = Object.fromEntries(SKILLS);
  // a module's topics, exactly as written (app/skills.py split_phrases)
  function splitPhrases(text) {
    const parts = [];
    let cur = "";
    String(text || "").split(/(\s[–—-]\s|[;\n]|[,.](?=\s|$))/).forEach(piece => {
      if (!piece) return;
      if (/^(\s[–—-]\s|[;\n]|[,.])$/.test(piece)) { parts.push(cur + piece); cur = ""; }
      else cur += piece;
    });
    if (cur) parts.push(cur);
    const out = [];
    parts.forEach(p => { if (out.length && !/\w\w/.test(p)) out[out.length - 1] += p; else out.push(p); });
    return out;
  }
  const skillTags = spans => SKILL_CYCLE.filter(k => k && (spans || []).some(x => x && x.k === k));
  // one check at a time on the page
  let skillQueue = Promise.resolve();
  const skillBusy = new WeakSet();
  const skillErrors = new WeakMap();      // module → why it could not be mapped just now
  const skillReused = new WeakSet();      // a module filled from an extract made before, without the AI
  const skillFreshRun = new WeakSet();    // a course just mapped: its result plays the highlight animation
  // a phrase with words (bare punctuation needs no colour)
  const wordy = t => /[^\W\d_]{2}/u.test(String(t || ""));
  // every phrase with words coloured (or set to "No skill" by hand), for the text as it stands
  const fullyMarked = m => m.skills_text === String(m.revised || "") && Array.isArray(m.skill_spans) &&
    m.skill_spans.every(x => x && (x.k || x.h || !wordy(x.t)));
  const ANIM_STEP = 35, ANIM_CAP = 60;    // ms between phrases; the last phrases start together
  // the highlighter sweep on one phrase, the n-th of the run
  const animate = (sp, n) => { sp.classList.add("sk-anim"); sp.style.setProperty("--d", Math.min(n, ANIM_CAP) * ANIM_STEP + "ms"); };
  // opts (the Syllabus's modules): extra() adds the COs to the check,
  // needed() asks for a check the text alone would not, onResult(j) uses the COs and BTL found
  function skillView(m, row, commit, opts) {
    opts = opts || {};
    const box = el("div", "sk-view");
    const note = el("div", "sk-note");
    note.setAttribute("role", "status");
    const text = () => String(m.revised || "");
    const fresh = () => Array.isArray(m.skill_spans) && m.skills_text === text();
    // what to show: the checked phrases, or (text changed since) the new
    // phrases, keeping the colour of any phrase that is still the same
    const current = () => {
      if (fresh()) return m.skill_spans;
      const known = {};
      (Array.isArray(m.skill_spans) ? m.skill_spans : []).forEach(x => { if (x && x.k) known[String(x.t).trim()] = x.k; });
      return splitPhrases(text()).map(t => ({ t, k: known[t.trim()] || "" }));
    };
    function paint(anim) {
      box.textContent = "";
      if (!text().trim() || (opts.onlyMapped && !fresh())) { box.hidden = true; return; }
      box.hidden = false;
      box.classList.toggle("is-stale", !fresh());
      const spans = current();
      spans.forEach((x, n) => {
        const sp = el("span", "sk-hl" + (x.k ? " sk-" + x.k : ""), x.t);
        if (anim === true && x.k) animate(sp, n);
        if (!CTX.readonly) {
          sp.tabIndex = 0;
          sp.setAttribute("role", "button");
          sp.title = (x.k ? SKILL_LABEL[x.k] : "No skill") + " — click to change";
          const turn = () => {
            const list = current().map(y => Object.assign({}, y));
            list[n].k = SKILL_CYCLE[(SKILL_CYCLE.indexOf(list[n].k || "") + 1) % SKILL_CYCLE.length];
            list[n].h = 1;               // set by hand — "No skill" included
            // the department's choice: kept as the colours of this text
            m.skill_spans = list;
            m.skills_text = text();
            m.skills = skillTags(list);
            commit();
            paint();
          };
          sp.addEventListener("click", turn);
          sp.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); turn(); } });
        }
        box.appendChild(sp);
      });
      box.appendChild(note);
    }
    function check(again) {
      const t = text();
      if (CTX.readonly || !CTX.skills.ai || t.trim().length < 3 || skillBusy.has(m)) return skillQueue;
      // marked for this text with at least one colour: nothing to ask (all blank: asked again)
      const marked = fullyMarked(m);
      if (marked && !(opts.needed && opts.needed())) return Promise.resolve();
      skillBusy.add(m);
      note.textContent = "Checking skills…";
      return skillQueue = skillQueue.then(() => fetch(CTX.skills.ai, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.assign({ course_title: row.course_title || "", module_title: m.title || "", text: t, again: again === true },
                                           opts.extra ? opts.extra() : {}))
      }).then(r => r.json()).then(j => {
        note.textContent = "";
        if (!j.ok) { note.textContent = j.error || "The AI check is unavailable just now."; skillErrors.set(m, note.textContent); return; }
        skillErrors.delete(m);
        if (j.previous) skillReused.add(m); else skillReused.delete(m);
        if (text() !== t) return;            // changed meanwhile: checked again when it settles
        // a colour set by hand for this text stays
        if (m.skills_text !== t || !fullyMarked(m)) {
          m.skill_spans = j.spans;
          m.skills_text = t;
          m.skills = skillTags(j.spans);
        }
        if (opts.onResult) opts.onResult(j, t);
        commit();
        paint(true);
        document.dispatchEvent(new Event("skills:changed"));
      }).catch(() => {
        note.textContent = "The AI check is unavailable just now. Click a phrase to set its colour.";
        skillErrors.set(m, "The AI check did not answer.");
      }).finally(() => { skillBusy.delete(m); }));
    }
    let wait = null;
    paint();
    return {
      box,
      paint,
      typed() { paint(); clearTimeout(wait); wait = setTimeout(check, 2000); },
      left() { clearTimeout(wait); check(); },
      check
    };
  }
  function skillBar() {
    const bar = el("div", "sk-bar");
    const legend = el("div", "sk-legend");
    legend.appendChild(el("span", "sk-legend-label", "Skills:"));
    SKILLS.forEach(([k, label]) => legend.appendChild(el("span", `sk-hl sk-${k} sk-static`, label)));
    bar.appendChild(legend);
    bar.appendChild(el("span", "sk-note", CTX.readonly ? "" : CTX.skills.ai
      ? "Once every module is written, “Extract skill mapping” marks the COs and modules — click a colour to change it."
      : "AI check unavailable — click a phrase to set its colour."));
    return bar;
  }

  function revisionTable(def, row, commit) {
    if (def.compare === false) return plainModules(def, row, commit);
    if (!Array.isArray(row[def.name])) row[def.name] = [];
    const mods = row[def.name];
    if (!mods.length && !CTX.readonly) mods.push({});

    const wrap = el("div", "rt-wrap rv-wrap");
    const table = el("table", "rv-table");
    wrap.appendChild(table);

    const avgCell = el("td", "rv-pct rv-avg");
    function setAvg() {
      const a = averageChange(mods);
      row.avg_change = a === null ? "" : a;
      avgCell.textContent = a === null ? "—" : `${fmt(a)}%`;
    }
    const changed = () => { setAvg(); commit(); };

    function box(value, onInput, opts) {
      const o = opts || {};
      const t = el(o.multi ? "textarea" : "input");
      if (o.multi) t.rows = 5; else t.type = "text";
      t.value = value ?? "";
      if (o.placeholder) t.placeholder = o.placeholder;
      if (o.readonly) { t.readOnly = true; t.classList.add("is-auto"); t.tabIndex = -1; }
      if (CTX.readonly) t.disabled = true;
      if (!o.readonly) t.addEventListener("input", () => onInput(t.value));
      return t;
    }
    function cell(node, field) {
      const td = el("td");
      if (field) td.dataset.field = field;
      if (node) td.appendChild(node);
      return td;
    }

    const head = el("thead");
    const hr = el("tr");
    ["", "Year of previous revision in a subject / course",
     "Year of latest revision of a subject / course", "Percentage of change"]
      .forEach(x => hr.appendChild(el("th", null, x)));
    head.appendChild(hr);
    table.appendChild(head);
    const body = el("tbody");
    table.appendChild(body);

    function draw() {
      body.textContent = "";
      const line = (label, a, b) => {
        const tr = el("tr", "rv-meta");
        tr.appendChild(el("th", null, label));
        tr.appendChild(a);
        tr.appendChild(b);
        tr.appendChild(el("td", "rv-pct"));
        body.appendChild(tr);
      };
      line("Year",
        cell(box(row.year_previous, v => { row.year_previous = v; commit(); },
                 { placeholder: "e.g. 2020" }), "year_previous"),
        cell(box(row.year_latest, v => { row.year_latest = v; commit(); },
                 { placeholder: "e.g. 2026" }), "year_latest"));
      line("Subject / course title",
        cell(box(row.prev_title, v => { row.prev_title = v; commit(); },
                 { placeholder: "Previous title" }), "prev_title"),
        cell(box(row.course_title, null, { readonly: true })));
      line("Subject code",
        cell(box(row.prev_code, v => { row.prev_code = v; commit(); },
                 { placeholder: "Previous code" }), "prev_code"),
        cell(box(row.course_code, null, { readonly: true })));

      mods.forEach((m, i) => {
        const tr = el("tr", "rv-module");
        const th = el("th");
        th.appendChild(el("span", null, `Module ${ROMAN[i] || i + 1}`));
        if (!CTX.readonly) {
          const rm = el("button", "rv-remove", "Remove");
          rm.type = "button";
          rm.setAttribute("aria-label", `Remove module ${i + 1}`);
          rm.addEventListener("click", () => { mods.splice(i, 1); draw(); changed(); });
          th.appendChild(rm);
        }
        tr.appendChild(th);
        const pct = el("input");
        pct.type = "text";
        pct.inputMode = "decimal";
        // typed by the department, never worked out for it
        if (!m.pct_manual) m.pct = null;
        pct.value = m.pct ?? "";
        pct.placeholder = "Enter";
        pct.title = "Type the percentage of change in this module";
        if (CTX.readonly) pct.disabled = true;
        tr.appendChild(cell(box(m.previous, v => { m.previous = v; changed(); },
                                { multi: true, placeholder: "Leave empty for a new module" })));
        tr.appendChild(cell(box(m.revised, v => { m.revised = v; changed(); },
                                { multi: true, placeholder: "Module title (hours) — content" })));
        pct.addEventListener("input", () => {
          const v = pct.value.trim();
          m.pct = v === "" ? null : Number(v);
          m.pct_manual = v !== "";
          changed();
        });
        const pc = el("td", "rv-pct");
        const pw = el("span", "rv-pct-in");
        pw.appendChild(pct);
        pw.appendChild(el("span", null, "%"));
        pc.appendChild(pw);
        tr.appendChild(pc);
        body.appendChild(tr);
      });

      if (!CTX.readonly) {
        const tr = el("tr", "rv-add");
        const td = el("td");
        td.colSpan = 4;
        const add = el("button", "btn btn-ghost btn-sm", "+ Add module");
        add.type = "button";
        add.addEventListener("click", () => { mods.push({}); draw(); changed(); });
        td.appendChild(add);
        tr.appendChild(td);
        body.appendChild(tr);
      }
      body.appendChild(hoursRow(mods, row, 4));
      const tr = el("tr", "rv-total");
      tr.appendChild(el("td"));
      const lab = el("td", null, "Average percentage on revision considering all modules");
      lab.colSpan = 2;
      tr.appendChild(lab);
      tr.appendChild(avgCell);
      body.appendChild(tr);
      setAvg();
    }
    draw();
    return wrap;
  }

  /** Programme-wide: (A)-(D) and the course-wise change for every semester. */
  function renderRevisionSummary(section, host) {
    const box = el("div", "cd-box");
    host.appendChild(box);
    const T = section.threshold ?? 30;
    function paint() {
      box.textContent = "";
      const courses = rows(section.source || "courses").filter(r => r && r.course_code);
      if (!courses.length) {
        box.appendChild(el("p", "pl-empty", "Add courses above and this summary fills itself."));
        return;
      }
      const avgOf = r => num(r.avg_change) ?? averageChange(r.modules);
      const A = courses.length;
      const B = courses.filter(r => (avgOf(r) ?? 0) > T).length;
      const C = A ? Math.round(B / A * 10000) / 100 : 0;
      const known = courses.map(avgOf).filter(x => x !== null);
      const D = known.length ? Math.round(known.reduce((a, b) => a + b, 0) / known.length * 100) / 100 : null;
      const t = el("table", "cd-table");
      const tb = el("tbody");
      [["(A)", "Total number of courses", String(A)],
       ["(B)", `Number of courses with syllabus revision above ${T}%`, String(B)],
       ["(C)", "Percentage of courses revised — (B / A) × 100", fmt(C)],
       ["(D)", "Average percentage of syllabus revised, across all courses",
        D === null ? "—" : fmt(D) + "%"]].forEach(([k, label, v]) => {
        const tr = el("tr");
        tr.appendChild(el("td", null, k));
        tr.appendChild(el("td", null, label));
        tr.appendChild(el("td", "num cd-strong", v));
        tb.appendChild(tr);
      });
      t.appendChild(tb);
      const w = el("div", "rt-wrap");
      w.appendChild(t);
      box.appendChild(w);

      box.appendChild(el("h4", "cd-head", "Percentage of change in syllabus — course-wise, by semester"));
      const t2 = el("table", "cd-table");
      const h = el("tr");
      ["SL", "Course code", "Course title", "Percentage of change in syllabus"].forEach(
        (x, n) => h.appendChild(el("th", n === 3 ? "num" : null, x)));
      const th = el("thead");
      th.appendChild(h);
      t2.appendChild(th);
      const b2 = el("tbody");
      const sems = Array.from(new Set(courses.map(r => num(r.semester)))).sort((a, b) =>
        (a ?? 99) - (b ?? 99));
      sems.forEach(sem => {
        const band = el("tr", "cd-band");
        const td = el("td", null, sem === null ? "Semester not given" : `Semester ${ROMAN[sem - 1] || sem}`);
        td.colSpan = 4;
        band.appendChild(td);
        b2.appendChild(band);
        courses.filter(r => num(r.semester) === sem).forEach((r, i) => {
          const tr = el("tr");
          tr.appendChild(el("td", null, String(i + 1)));
          tr.appendChild(el("td", null, r.course_code || ""));
          tr.appendChild(el("td", null, r.course_title || ""));
          const v = avgOf(r);
          tr.appendChild(el("td", "num", v === null ? "—" : fmt(v) + "%"));
          b2.appendChild(tr);
        });
      });
      t2.appendChild(b2);
      const w2 = el("div", "rt-wrap");
      w2.appendChild(t2);
      box.appendChild(w2);
    }
    refreshers.push(paint);
    paint();
  }

  /* Programme details › Batch: numbers only, written YYYY-YYYY — "23-24" is
     2023-2024, a year alone runs to the end of the degree (as the server's
     normalise_batch). */
  function normaliseBatch(text, years) {
    const nums = String(text || "").match(/\d+/g) || [];
    const full = n => n.length === 2 ? 2000 + +n : n.length === 4 ? +n : null;
    if (!nums.length || nums.length > 2) return "";
    const start = full(nums[0]);
    if (!start || start < 1990 || start > 2099) return "";
    let end = null;
    if (nums.length === 2) {
      end = full(nums[1]);
      if (end === null && nums[1].length === 1) { end = start - start % 10 + +nums[1]; if (end <= start) end += 10; }
    } else if (years) end = start + years;
    return end && end > start ? `${start}-${end}` : "";
  }
  function batchYears(input, onChange, def) {
    input.inputMode = "numeric";
    input.maxLength = 9;
    input.addEventListener("keydown", e => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.key.length > 1) return;   // arrows, Backspace, Tab …
      if (!/[0-9-]/.test(e.key)) e.preventDefault();                        // no letters
    });
    input.addEventListener("input", () => {
      const clean = input.value.replace(/[^0-9-]/g, "");
      if (clean !== input.value) input.value = clean;                       // a paste with letters
    });
    input.addEventListener("blur", () => {
      const years = typeof def.batch_years === "number" ? def.batch_years : null;   // the degree's duration
      const fixed = normaliseBatch(input.value, years);
      if (fixed && fixed !== input.value) { input.value = fixed; onChange(fixed); }
    });
  }

  function makeInput(def, value, onChange) {
    let input;
    if (def.type === "fixed") return fixedBlock(def);
    if (def.type === "module_compare") return moduleCompare(def, value, onChange);
    if (def.type === "outcome_list") return outcomeList(def, value, onChange);
    if (def.type === "name_list") return nameList(def, value, onChange);
    if (def.type === "track_tree") return trackTree(def, value, onChange);
    if (def.type === "sos_tracks") return sosTracks(def, value, onChange);
    if (def.type === "textarea") {
      input = el("textarea");
      input.rows = def.rows || 3;
      input.value = value ?? "";
    } else if (def.type === "select" || def.choices) {
      // a select, or a number picked from a short list (semester 1–8)
      input = el("select");
      input.appendChild(new Option(def.choices ? "—" : def.required ? "Choose…" : "—", ""));
      // a list can name its choices otherwise than it stores them (def.option_labels)
      (def.options || def.choices || []).forEach(o =>
        input.appendChild(new Option(String((def.option_labels || {})[o] || o), String(o))));
      input.value = value == null ? "" : String(value);
    } else if (def.type === "checkbox") {
      input = el("input");
      input.type = "checkbox";
      input.checked = !!value;
    } else if (def.type === "file") {
      input = el("input");
      input.type = "file";
      if (def.accept) input.accept = def.accept;
      if (def.multiple) input.multiple = true;
    } else if (def.type === "readonly") {
      input = el("input");
      input.type = "text";
      input.readOnly = true;
      input.value = value ?? "";
    } else {
      input = el("input");
      input.type = { integer: "text", number: "text", email: "email",
                     date: "date", phone: "tel" }[def.type] || "text";
      if (def.type === "integer" || def.type === "number") input.inputMode = "numeric";
      input.value = value ?? "";
    }

    if (def.placeholder) input.placeholder = def.placeholder;
    if (def.required) input.setAttribute("aria-required", "true");
    if (CTX.readonly) { input.disabled = true; }
    constrain(input, def);
    if (def.batch_years) batchYears(input, onChange, def);

    if (def.type === "file") {
      input.className = "sr-only";
      input.addEventListener("change", () => {
        uploadFile(input, Array.from(input.files || []), def, onChange);
        input.value = "";   // choosing the same file again still uploads it
      });
    } else {
      input.addEventListener("input", () => onChange(readInput(input, def)));
      input.addEventListener("change", () => onChange(readInput(input, def)));
    }
    return input;
  }

  /* ---------------------------------------------------------------- preview
     A file that has just been uploaded should be visible without leaving the
     form: the wrong scan is otherwise found weeks later by somebody else.

     A PDF previews for real — browsers render one natively, so a scaled-down
     frame of the first page is the actual document. So does an image. A Word
     or Excel file cannot be rendered in a browser without shipping a
     converter, so it gets a page-shaped card carrying its type, its name and
     its size, and opens in one click. */

  const IMAGE = /\.(png|jpe?g|webp|gif)$/i;

  function fileKind(name) {
    const ext = (String(name).match(/\.([a-z0-9]+)$/i) || [, ""])[1].toLowerCase();
    if (ext === "pdf") return { ext, kind: "pdf", label: "PDF" };
    if (IMAGE.test("." + ext)) return { ext, kind: "image", label: ext.toUpperCase() };
    if (ext === "doc" || ext === "docx") return { ext, kind: "doc", label: "WORD" };
    if (ext === "xls" || ext === "xlsx" || ext === "csv")
      return { ext, kind: "sheet", label: ext === "csv" ? "CSV" : "EXCEL" };
    return { ext, kind: "other", label: (ext || "file").toUpperCase() };
  }

  function sizeLabel(bytes) {
    if (!bytes && bytes !== 0) return "";
    return bytes >= 1048576
      ? (bytes / 1048576).toFixed(1) + " MB"
      : Math.max(1, Math.round(bytes / 1024)) + " KB";
  }

  function canView(info) { return info.kind === "pdf" || info.kind === "image"; }
  function inlineUrl(val) { return val.url + (val.url.includes("?") ? "&" : "?") + "inline=1"; }

  function filePreview(host, val, onRemove) {
    const old = host.querySelector(".file-preview");
    if (old) old.remove();
    if (!val || !val.name) return;

    const info = fileKind(val.name);
    const card = el("div", "file-preview kind-" + info.kind);

    const thumb = el(val.url && canView(info) ? "button" : "div", "file-thumb");
    if (thumb.tagName === "BUTTON") {
      thumb.type = "button";
      thumb.title = "View " + val.name;
      thumb.addEventListener("click", () => openViewer(val));
    }

    // the card that stands in when the real thing cannot be shown: a page
    // with its corner turned, carrying the file's type
    function drawnPage() {
      const d = el("span", "file-drawn");
      d.appendChild(el("span", "file-ext", info.label));
      return d;
    }

    if (val.thumb || (val.url && info.kind === "image")) {
      /* A picture of the first page, drawn by the server. If it never
         arrives — no renderer on the server, an encrypted file — the card
         takes its place. */
      const img = document.createElement("img");
      img.src = val.thumb || inlineUrl(val);
      img.alt = info.kind === "pdf"
        ? "First page of " + val.name : "Preview of " + val.name;
      img.loading = "lazy";
      img.addEventListener("load", () => thumb.classList.add("is-loaded"));
      img.addEventListener("error", function () {
        img.remove();
        thumb.classList.add("is-drawn");
        thumb.appendChild(drawnPage());
      });
      thumb.appendChild(img);
    } else {
      thumb.classList.add("is-drawn");
      thumb.appendChild(drawnPage());
    }
    card.appendChild(thumb);

    const meta = el("div", "file-meta");
    meta.appendChild(el("strong", "file-name", val.name));
    const facts = el("span", "file-facts");
    facts.textContent = [info.label, sizeLabel(val.size)].filter(Boolean).join(" · ");
    meta.appendChild(facts);

    const acts = el("div", "file-acts");
    if (val.url && canView(info)) {
      const view = el("button", "file-act is-view", "View");
      view.type = "button";
      view.addEventListener("click", () => openViewer(val));
      acts.appendChild(view);
    }
    if (val.url) {
      const open = el("a", "file-act", canView(info) ? "New tab" : "Open");
      open.href = canView(info) ? inlineUrl(val) : val.url;
      open.target = "_blank";
      open.rel = "noopener";
      acts.appendChild(open);
    }
    let sumBtn = null;
    if (val.url && info.kind === "pdf" && CTX.summaries) {
      sumBtn = el("button", "file-act is-ai", "✦ Summary");
      sumBtn.type = "button";
      sumBtn.title = "A short summary of this PDF";
      acts.appendChild(sumBtn);
    }
    if (onRemove && !CTX.readonly) {
      const rm = el("button", "file-act is-remove", "Remove");
      rm.type = "button";
      rm.setAttribute("aria-label", "Remove " + val.name);
      rm.addEventListener("click", onRemove);
      acts.appendChild(rm);
    }
    meta.appendChild(acts);
    const tl = templateLine(val);
    if (tl) meta.appendChild(tl);
    const kw = matchLine(val);
    if (kw) meta.appendChild(kw);
    if (val.url && (info.kind === "doc" || info.kind === "sheet")) {
      meta.appendChild(el("span", "file-note",
        "Word and Excel files cannot be shown in a browser — open it to check it."));
    }
    card.appendChild(meta);
    host.appendChild(card);
    if (sumBtn) {
      sumBtn.addEventListener("click", () => {
        const open = host.querySelector(".file-summary");
        if (open && !open.classList.contains("is-bad")) { open.remove(); host.classList.remove("has-summary"); return; }
        loadSummary(host, val, false);
      });
      // a PDF just uploaded is read straight away
      if (freshUploads.delete(val.url)) loadSummary(host, val, false);
    }
  }

  /* ------------------------------------------------------------- summaries
     The AI reads the PDF (pictures of its pages, for a scan) and says in a few
     lines what it is and whether it looks like the right document for the
     box. Made once per file on the server and kept. */
  const freshUploads = new Set();
  function loadSummary(host, val, refresh) {
    window.PortalSummary.load(host, val.url + "/summary", refresh);
  }

  /** One preview, or a row of them for a box that takes several files. */
  function showFiles(host, val, onRemove) {
    const oldList = host.querySelector(".file-previews");
    if (oldList) oldList.remove();
    const old = host.querySelector(":scope > .file-preview");
    if (old) old.remove();
    const list = el("div", "file-previews");
    const vals = (Array.isArray(val) ? val : [val]).filter(v => v && v.name);
    vals.forEach((v, i) => {
      const slot = el("div");
      filePreview(slot, v, onRemove ? () => onRemove(i) : null);
      list.appendChild(slot);
    });
    if (!vals.length) return;
    // under the box and its note, above the help line
    const anchor = host.querySelector(":scope > .upload-note") || host.querySelector(":scope > .upload-folder");
    if (anchor) anchor.after(list); else host.appendChild(list);
  }

  function fileNames(val) {
    return (Array.isArray(val) ? val : [val]).filter(v => v && v.name).map(v => v.name);
  }

  /* ---------------------------------------------------------------- viewer
     Every PDF and picture uploaded on the page, in one viewer: the whole
     document, all its pages, without leaving the form. Arrows step through
     the other uploads. */
  let viewer = null;
  function allViewable() {
    const out = [];
    document.querySelectorAll("#sections .field[data-field]").forEach(f => {
      (f._files ? f._files() : []).forEach(v => {
        if (v && v.url && canView(fileKind(v.name)) && !out.some(o => o.url === v.url)) out.push(v);
      });
    });
    return out;
  }
  function buildViewer() {
    const d = el("div", "file-viewer");
    d.hidden = true;
    d.setAttribute("role", "dialog");
    d.setAttribute("aria-modal", "true");
    d.setAttribute("aria-label", "Document viewer");
    d.innerHTML =
      '<div class="fv-backdrop" data-close></div>' +
      '<div class="fv-panel">' +
      '  <div class="fv-head">' +
      '    <button type="button" class="fv-nav" data-step="-1" aria-label="Previous document">‹</button>' +
      '    <div class="fv-title"><strong></strong><span></span></div>' +
      '    <button type="button" class="fv-nav" data-step="1" aria-label="Next document">›</button>' +
      '    <a class="fv-btn" target="_blank" rel="noopener" data-newtab>New tab</a>' +
      '    <a class="fv-btn" data-download>Download</a>' +
      '    <button type="button" class="fv-close" data-close aria-label="Close viewer">×</button>' +
      '  </div>' +
      '  <div class="fv-body"><span class="sk fv-sk"></span></div>' +
      '</div>';
    document.body.appendChild(d);
    d.addEventListener("click", e => {
      if (e.target.closest("[data-close]")) closeViewer();
      const step = e.target.closest("[data-step]");
      if (step) stepViewer(+step.dataset.step);
    });
    document.addEventListener("keydown", e => {
      if (d.hidden) return;
      if (e.key === "Escape") closeViewer();
      if (e.key === "ArrowRight") stepViewer(1);
      if (e.key === "ArrowLeft") stepViewer(-1);
    });
    return d;
  }
  let viewList = [], viewAt = 0, viewFrom = null;
  function openViewer(val) {
    viewer = viewer || buildViewer();
    viewFrom = document.activeElement;
    viewList = allViewable();
    viewAt = viewList.findIndex(v => v.url === val.url);
    // a file outside the upload boxes (a table row's) opens first
    if (viewAt < 0) { viewList.unshift(val); viewAt = 0; }
    showInViewer();
    viewer.hidden = false;
    document.body.classList.add("fv-open");
    viewer.querySelector(".fv-close").focus();
  }
  function stepViewer(n) {
    if (viewList.length < 2) return;
    viewAt = (viewAt + n + viewList.length) % viewList.length;
    showInViewer();
  }
  function showInViewer() {
    const v = viewList[viewAt];
    const info = fileKind(v.name);
    viewer.querySelector(".fv-title strong").textContent = v.name;
    viewer.querySelector(".fv-title span").textContent =
      [info.label, sizeLabel(v.size), viewList.length > 1 ? `${viewAt + 1} of ${viewList.length}` : ""]
        .filter(Boolean).join(" · ");
    viewer.querySelectorAll(".fv-nav").forEach(b => { b.hidden = viewList.length < 2; });
    viewer.querySelector("[data-newtab]").href = inlineUrl(v);
    viewer.querySelector("[data-download]").href = v.url;
    const body = viewer.querySelector(".fv-body");
    body.innerHTML = '<span class="sk fv-sk"></span>';
    const doc = info.kind === "pdf" ? document.createElement("iframe") : document.createElement("img");
    doc.className = "fv-doc";
    if (info.kind === "pdf") {
      doc.title = v.name;
      doc.src = inlineUrl(v) + "#view=FitH";
    } else {
      doc.alt = v.name;
      doc.src = inlineUrl(v);
    }
    doc.addEventListener("load", () => { const sk = body.querySelector(".fv-sk"); if (sk) sk.remove(); });
    body.appendChild(doc);
  }
  function closeViewer() {
    if (!viewer) return;
    viewer.hidden = true;
    viewer.querySelector(".fv-body").innerHTML = "";
    document.body.classList.remove("fv-open");
    if (viewFrom && viewFrom.focus) viewFrom.focus();
  }

  function uploadOne(file, def) {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("stage", CTX.key);
    fd.append("field", def.name);
    return fetch(CTX.urls.upload, { method: "POST", body: fd })
      .then(r => r.json())
      .then(j => {
        if (!j.ok) throw new Error(j.error || `Upload of ${file.name} failed.`);
        // thumb comes along too, or the preview has no picture to show
        const v = { name: j.name, stored: j.stored, size: j.size,
                    url: j.url, thumb: j.thumb || null };
        if (j.match) v.match = j.match;
        matchToast(v);
        return v;
      });
  }

  /* --------------------------------------------------------- keyword match
     The server reads an upload and looks for the words a document for its box
     always carries; the answer shows as a line on the file and, when nothing
     matches, as a warning straight away. */
  const MATCH_WORDS = { match: "Keywords match", weak: "Few keywords match",
                        miss: "No expected keywords found", unread: "Keywords not checked" };
  /* A signed composition form: is every category filled in? */
  function templateLine(val) {
    const t = val && val.match && val.match.template;
    if (!t) return null;
    const bad = (t.blank || []).length || (t.half || []).length || t.placeholders;
    const line = el("div", "tpl-check " + (bad ? "is-bad" : "is-ok"));
    line.appendChild(el("span", "kw-icon", bad ? "!" : "✓"));
    line.appendChild(el("strong", null, bad ? `Blank in the ${t.template} — check it`
                                            : `${t.template}: every category filled (${t.filled} of ${t.total})`));
    if (bad) {
      const ul = el("ul");
      if ((t.blank || []).length) ul.appendChild(el("li", null, "No name yet: " + t.blank.join(", ")));
      if ((t.half || []).length) ul.appendChild(el("li", null, "Designation missing: " + t.half.join(", ")));
      if (t.placeholders) ul.appendChild(el("li", null, `“Words only” still written in ${t.placeholders} place${t.placeholders === 1 ? "" : "s"}`));
      line.appendChild(ul);
      line.appendChild(el("span", "kw-sub", "Fill any that apply and upload it again — a category that does not apply can stay empty; it does not stop Submit."));
    }
    return line;
  }

  function matchLine(val) {
    const m = val && val.match;
    if (!m || !m.status) return null;
    const line = el("div", "kw-match is-" + m.status);
    line.appendChild(el("span", "kw-icon", m.status === "match" ? "✓" : m.status === "unread" ? "–" : "!"));
    // the share of the box's keywords the file carries; a miss or a wrong document: all missing
    const total = (m.expected || []).length, got = (m.found || []).length;
    const pct = m.status === "unread" || !total ? null : (m.percent !== undefined ? m.percent : Math.round(100 * got / total));
    const allMissing = m.status === "miss" && total;
    line.appendChild(el("strong", null, m.looks_like ? "Wrong document — this looks like " + m.looks_like
                                                     : allMissing ? "All keywords missing" : (MATCH_WORDS[m.status] || "")));
    if (pct !== null) {
      const chip = el("span", "kw-pct", `${pct}%`);
      chip.title = allMissing ? `None of the ${total} keywords are in the file` : `${got} of ${total} keywords found`;
      line.appendChild(chip);
    }
    if (m.status === "unread") {
      line.appendChild(el("span", "kw-sub", m.why === "no_reader"
        ? "PDF keywords are not checked yet — fine to submit; open it to check"
        : "this file has no text to read (a scan, image or zip) — fine to submit; open it to check"));
    } else {
      const tags = el("span", "kw-tags");
      (m.expected || []).forEach(w => {
        const at = (m.found || []).indexOf(w), hit = at >= 0;
        const shown = hit && m.seen && m.seen[at] ? m.seen[at] : w.split("/")[0].trim();
        const t = el("span", "kw-tag" + (hit ? " is-hit" : ""), shown);
        t.title = (hit ? "Found in the file" : "Not found in the file") + (w.includes("/") ? " — any of: " + w : "");
        tags.appendChild(t);
      });
      line.appendChild(tags);
      if (m.looks_like) line.appendChild(el("span", "kw-sub", `All keywords missing. This looks like ${m.looks_like}, not the “${m.label}” — check you chose the right box.`));
      else if (m.status === "miss") line.appendChild(el("span", "kw-sub", "make sure this is the right file for “" + m.label + "”"));
    }
    return line;
  }
  function matchToast(v) {
    const m = v.match;
    if (!m || !window.Toast) return;
    if (m.looks_like) {
      window.Toast.warning(`${v.name} looks like ${m.looks_like}, not the ${m.label}. Check you chose the right box.`,
                           { title: "Wrong document?", timeout: 12000 });
      return;
    }
    const t = m.template;
    if (t && ((t.blank || []).length || (t.half || []).length || t.placeholders)) {
      const what = (t.blank || []).length ? t.blank.join(", ") : (t.half || []).length ? "designation for " + t.half.join(", ") : "the “Words only” places";
      window.Toast.warning(`${v.name}: blank — ${what}. Fill any that apply; one that does not can stay empty.`,
                           { title: "Blank in the form", timeout: 12000 });
      return;
    }
    if (t) { window.Toast.success(`${v.name}: every category in the ${t.template} is filled.`, { title: "Form complete" }); return; }
    if (m.status === "miss") {
      window.Toast.warning(`None of the words a “${m.label}” carries (${(m.expected || []).slice(0, 4).join(", ")}…) are in ${v.name}. Check it is the right file.`,
                           { title: "Keywords do not match" });
    } else if (m.status === "match") {
      window.Toast.success(`${v.name} carries ${(m.seen || m.found).slice(0, 4).join(", ")}.`, { title: "Keywords match" });
    }
  }

  // the types a box takes, from its accept list — a dropped file skips the
  // browser's own picker, so the check happens here
  function accepts(def, file) {
    if (!def.accept) return true;
    const name = file.name.toLowerCase();
    return def.accept.split(",").map(a => a.trim().toLowerCase()).some(a =>
      a.startsWith(".") ? name.endsWith(a) : a.endsWith("/*")
        ? (file.type || "").startsWith(a.slice(0, -1)) : file.type === a);
  }

  function uploadFile(input, files, def, onChange) {
    const wrap = input.closest(".field");
    if (!files.length) return;
    const note = wrap.querySelector(".upload-note") ||
                 wrap.querySelector(".upload-folder").insertAdjacentElement("afterend", el("span", "help upload-note"));
    note.className = "help upload-note";
    note.setAttribute("role", "status");
    const bad = files.filter(f => !accepts(def, f));
    files = files.filter(f => accepts(def, f));
    if (!def.multiple) files = files.slice(0, 1);
    if (!files.length) {
      note.textContent = `${bad.map(f => f.name).join(", ")} — this box takes ${def.accept} only.`;
      note.className = "help upload-note is-bad-text";
      return;
    }
    const zone = wrap.querySelector(".upload-folder");
    zone.classList.add("is-busy");
    note.textContent = files.length > 1 ? `Uploading ${files.length} files…` : `Uploading ${files[0].name}…`;
    // one after another, so a slow connection is not flooded
    files.reduce((chain, f) => chain.then(done => uploadOne(f, def).then(v => done.concat([v]))),
                 Promise.resolve([]))
      .then(done => {
        done.forEach(v => { if (CTX.summaries && fileKind(v.name).kind === "pdf") freshUploads.add(v.url); });
        const had = wrap._files ? wrap._files() : [];
        const val = def.multiple ? had.concat(done) : done[0];
        note.textContent = (done.length > 1
          ? `Uploaded ${done.length} files`
          : "✓ Uploaded") +
          (bad.length ? ` · skipped ${bad.map(f => f.name).join(", ")} (not ${def.accept})` : "");
        note.className = "help upload-note is-ok";
        wrap._set(val);
        onChange(val);
      })
      .catch(e => {
        note.textContent = (e && e.message) ||
          "Upload failed — check your connection and choose the file again.";
        note.className = "help upload-note is-bad-text";
      })
      .finally(() => zone.classList.remove("is-busy"));
  }

  /* The upload box: a folder that opens when a file is dragged over it or
     the pointer rests on it, and takes a click, a keypress or a drop. */
  function uploadBox(def, input, value, onChange) {
    const zone = el("div", "upload-folder");
    const folder = el("div", "folder");
    folder.setAttribute("aria-hidden", "true");
    const front = el("div", "front-side");
    front.appendChild(el("div", "tip"));
    front.appendChild(el("div", "cover"));
    folder.appendChild(front);
    folder.appendChild(el("div", "back-side cover"));
    zone.appendChild(folder);

    const lab = el("label", "custom-file-upload");
    lab.setAttribute("for", input.id);
    lab.appendChild(input);
    const txt = el("span", "cfu-text");
    txt.appendChild(el("strong", null, CTX.readonly ? "Uploads are locked"
      : def.multiple ? "Drag files here to upload" : "Drag a file here to upload"));
    if (def.accept) txt.appendChild(el("span", "cfu-types",
      def.accept.replace(/\./g, "").toUpperCase().split(",").join(" · ") + (def.multiple ? " · several at once" : "")));
    lab.appendChild(txt);
    if (!CTX.readonly) lab.appendChild(el("span", "cfu-btn", def.multiple ? "Choose files" : "Choose file"));
    zone.appendChild(lab);
    if (CTX.readonly) { zone.classList.add("is-locked"); return zone; }

    let depth = 0;
    zone.addEventListener("dragenter", e => { e.preventDefault(); depth++; zone.classList.add("is-over"); });
    zone.addEventListener("dragover", e => { e.preventDefault(); e.dataTransfer.dropEffect = "copy"; });
    zone.addEventListener("dragleave", () => { if (--depth <= 0) { depth = 0; zone.classList.remove("is-over"); } });
    zone.addEventListener("drop", e => {
      e.preventDefault();
      depth = 0;
      zone.classList.remove("is-over");
      uploadFile(input, Array.from(e.dataTransfer.files || []), def, onChange);
    });
    return zone;
  }

  /* The University's wording put into its box: saved whole first, so that
     leaving the page midway loses nothing, then shown word by word. A key, a
     press or leaving the box shows the rest at once. */
  function typeIn(input, text) {
    input.value = text;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    if (input.tagName === "TEXTAREA" && input.scrollHeight > input.clientHeight) input.style.height = `${input.scrollHeight + 4}px`;
    const words = text.match(/\s*\S+/g) || [];
    if (words.length < 2 || (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches)) return;
    let n = 0, timer = null;
    const ends = ["keydown", "pointerdown", "blur"];
    const finish = () => {
      clearInterval(timer);
      input.value = text;
      input.classList.remove("is-typing");
      ends.forEach(e => input.removeEventListener(e, finish, true));
    };
    input.classList.add("is-typing");
    input.value = "";
    timer = setInterval(() => {
      n += 1;
      if (n >= words.length || !input.isConnected) { finish(); return; }
      input.value = words.slice(0, n).join("");
    }, Math.max(18, Math.min(90, 2200 / words.length)));
    ends.forEach(e => input.addEventListener(e, finish, true));
  }
  /** Tab, or the small button under the box (a phone has no Tab key), puts the
      grey wording in. Only in an empty box, while `showing` says so: otherwise
      Tab goes to the next box and nothing comes in by mistake. */
  function tabFill(input, wording, showing, byKey) {
    const btn = el("button", "tab-fill");
    btn.type = "button";
    btn.appendChild(el("kbd", null, "Tab ⇥"));
    btn.appendChild(el("span", null, "Add this wording"));
    const can = () => !input.disabled && !input.readOnly && !input.value.trim() && showing();
    const paint = () => { btn.hidden = !can(); };
    const go = () => typeIn(input, wording());        // its input event hides the button
    btn.addEventListener("mousedown", e => e.preventDefault());
    btn.addEventListener("click", () => { if (can()) go(); });
    input.addEventListener("keydown", e => {
      if (e.key !== "Tab" || e.shiftKey || e.ctrlKey || e.altKey || e.metaKey || !can() || (byKey && !byKey())) return;
      e.preventDefault();
      go();
    });
    input.addEventListener("input", paint);
    paint();
    return { btn, paint };
  }
  const plainSample = t => String(t || "").replace(/^\s*For example:\s*/i, "").replace(/\s*…\s*$/, "").trim();

  /** A small "i" by a label whose box shows grey wording: hover or press it, or
      click into the box, and the whole wording is read in a card beside it. */
  // The sample wording stays out of the box until the "i" is clicked; then it
  // shows faintly as the placeholder, and a second click hides it again.
  function addHint(wrap, lab, input, def) {
    // the wording can depend on the page (item 12 names the programme): read it when shown
    const wording = () => String(def.placeholder_fn ? def.placeholder_fn() : (def.placeholder || "")).trim();
    const text = wording();
    if (!text || def.type === "file" || !input || !("placeholder" in input)) return;
    const btn = el("button", "hint-i", "i");
    btn.type = "button";
    btn.title = "Show sample wording";
    btn.setAttribute("aria-label", "Show sample wording");
    btn.setAttribute("aria-pressed", "false");
    const quiet = "Click ⓘ to see sample wording";
    input.placeholder = quiet;
    lab.appendChild(btn);
    // the University's own wording can be put in; an example of a name cannot
    const fill = !CTX.readonly && (def.prefill_text || def.tab_fill)
      ? tabFill(input, () => def.prefill_text ? wording() : plainSample(wording()), () => btn.getAttribute("aria-pressed") === "true") : null;
    if (fill) wrap.appendChild(fill.btn);
    btn.addEventListener("click", e => {
      e.preventDefault();
      const on = btn.getAttribute("aria-pressed") !== "true";
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.title = on ? "Hide sample wording" : "Show sample wording";
      input.placeholder = on ? wording() : quiet;
      if (!fill) return;
      fill.paint();
      // ready for Tab; on a phone this would only bring the keyboard up
      if (on && window.matchMedia && window.matchMedia("(hover: hover)").matches) input.focus({ preventScroll: true });
    });
  }

  /** Item 12 for this programme: "in the programme" becomes the programme with
      its major specialisation in brackets — Computer Applications (Artificial Intelligence …). */
  function programmeField(name) {
    return String(name || "").replace(/\([^)]*\)/g, " ").split(/\bwith\s+specialisation\b/i)[0]
      .replace(/^\s*(Bachelor|Master)s?\s+(of|in)\s+/i, "").replace(/\s+/g, " ").replace(/^[\s\-,.]+|[\s\-,.]+$/g, "");
  }
  function awardWording(text) {
    const d = state.details || {};
    const field = programmeField(d.programme_name);
    if (!field) return text;
    const spec = String(d.specialisation || "").replace(/\s+/g, " ").trim();
    return String(text).split("in the programme").join("in " + field + (spec ? ` (${spec})` : ""));
  }

  function fieldBlock(def, value, onChange) {
    const wrap = el("div", "field" + (def.type === "textarea" || def.wide ? " wide" : ""));
    wrap.dataset.field = def.name;

    if (def.type === "checkbox") {
      const lab = el("label", "check");
      const input = makeInput(def, value, onChange);
      input.id = `f-${def.name}`;
      lab.appendChild(input);
      lab.appendChild(el("span", null, def.label + (def.required ? " *" : "")));
      wrap.appendChild(lab);
      if (def.help) {
        const help = autoNote(el("span", "help", def.help));
        help.id = `f-${def.name}-help`;
        wrap.appendChild(help);
        describe(input, help.id);
      }
      return wrap;
    }

    const lab = el("label", null, def.label);
    lab.setAttribute("for", `f-${def.name}`);
    if (def.required) {
      const star = el("span", "req");
      star.setAttribute("aria-hidden", "true");
      star.textContent = "*";
      lab.appendChild(star);
      lab.appendChild(el("span", "sr-only", " (required)"));
    }
    wrap.appendChild(lab);

    const input = makeInput(def, value, onChange);
    input.id = `f-${def.name}`;
    if (def.type === "file") {
      let current = value && typeof value === "object" ? value : (def.multiple ? [] : null);
      const list = () => (Array.isArray(current) ? current : [current]).filter(v => v && v.name);
      wrap._files = list;
      wrap._set = v => {
        current = v;
        showFiles(wrap, current, i => {
          const next = def.multiple ? list().filter((_, j) => j !== i) : null;
          const note = wrap.querySelector(".upload-note");
          if (note) { note.textContent = "Removed — upload again if that was a mistake."; note.className = "help upload-note"; }
          wrap._set(next);
          onChange(def.multiple ? next : "");
        });
      };
      if (def.template) {
        const t = el("a", "tpl-link", "⤓ Download the template for reference (Word)");
        t.href = CTX.urls.static + def.template;
        t.setAttribute("download", "");
        wrap.appendChild(t);
      }
      wrap.appendChild(uploadBox(def, input, value, onChange));
      // the file card under the box already names what is uploaded
      wrap._set(current);
    } else {
      wrap.appendChild(input);
    }
    wrap._input = input;
    addHint(wrap, lab, input, def);
    if (def.help) {
      const help = autoNote(el("span", "help", def.help));
      help.id = `f-${def.name}-help`;
      wrap.appendChild(help);
      describe(input, help.id);
    }
    attachLiveCheck(input, def, wrap);
    return wrap;
  }

  // ------------------------------------------------------ hints and sums
  /* A small card that opens beside a field on hover or focus, saying what
     the field should hold and offering to fill it. One element serves the
     whole page. */

  const hintPop = el("div", "hint-pop");
  hintPop.hidden = true;
  hintPop.setAttribute("role", "tooltip");
  document.body.appendChild(hintPop);
  let hintTimer = null;

  function showHint(anchor, build) {
    clearTimeout(hintTimer);
    hintPop.textContent = "";
    build(hintPop);
    if (!hintPop.childNodes.length) { hintPop.hidden = true; return; }
    hintPop.hidden = false;
    const r = anchor.getBoundingClientRect();
    const w = hintPop.offsetWidth;
    const left = Math.max(8, Math.min(r.left, window.innerWidth - w - 8));
    hintPop.style.left = left + window.scrollX + "px";
    hintPop.style.top = r.bottom + window.scrollY + 6 + "px";
  }
  function hideHint() {
    clearTimeout(hintTimer);
    hintTimer = setTimeout(() => { hintPop.hidden = true; }, 200);
  }
  hintPop.addEventListener("mouseenter", () => clearTimeout(hintTimer));
  hintPop.addEventListener("mouseleave", hideHint);
  // the "Use" button must not steal focus and close the card before it is clicked
  hintPop.addEventListener("mousedown", e => e.preventDefault());

  function hintOn(holder, build) {
    holder.addEventListener("mouseenter", () => showHint(holder, build));
    holder.addEventListener("mouseleave", hideHint);
    holder.addEventListener("focusin", () => showHint(holder, build));
    holder.addEventListener("focusout", hideHint);
  }

  function hintCard(pop, title, lines, suggestion, current, apply) {
    pop.appendChild(el("strong", "hint-title", title));
    lines.filter(Boolean).forEach(t => pop.appendChild(el("span", "hint-line", t)));
    if (suggestion === null || suggestion === undefined || CTX.readonly) return;
    if (String(current ?? "") === String(suggestion)) {
      pop.appendChild(el("span", "hint-ok", "✓ Matches"));
      return;
    }
    const b = el("button", "hint-use", `Use ${suggestion}`);
    b.type = "button";
    b.addEventListener("click", () => { apply(); hintPop.hidden = true; });
    pop.appendChild(b);
  }

  // a DSE basket course's "Professional › Full-Stack" (the test department)
  const trackOf = r => {
    const k = String((r && r.course_code) || "").trim().toUpperCase();
    return (r && r.track) || ((CTX.course_map || {})[k] || {}).track ||
      ((CTX.fill || []).find(f => String(f.course_code || "").toUpperCase() === k) || {}).track || "";
  };
  const num = v => (v === null || v === undefined || String(v).trim() === "" ||
                    Number.isNaN(Number(v))) ? null : Number(v);
  const fmt = n => String(Math.round(n * 100) / 100);
  // a weight as people write it: ½ and ⅓ rather than 0.5 and 0.3333…
  const frac = n => ({ 0.5: "½", 0.25: "¼", 0.75: "¾" })[n] ||
    (Math.abs(n - 1 / 3) < 1e-9 ? "⅓" : Math.abs(n - 2 / 3) < 1e-9 ? "⅔" : fmt(n));

  // Fields a table can work out for itself, from the columns it has.
  function derivedRules(section) {
    const has = n => (section.columns || []).some(c => c.name === n);
    const C = CTX.calc || {};
    const w = C.weights || {};
    const out = [];
    // "UG - 3 Year" → 3 years → 6 semesters
    const yearsOf = r => {
      const m = /(\d+)\s*Year/i.exec(String(r.degree_level || ""));
      return m ? Number(m[1]) : null;
    };
    if (has("degree_level") && has("duration_years")) {
      out.push({
        field: "duration_years", title: "Duration from the degree",
        calc: yearsOf,
        explain: r => [`“${r.degree_level}” runs for ${yearsOf(r)} year${yearsOf(r) === 1 ? "" : "s"}.`],
        empty: "Choose the degree / duration and this fills itself.",
      });
    }
    if (has("duration_years") && has("semesters")) {
      out.push({
        field: "semesters", title: "Semesters from the duration",
        calc: r => num(r.duration_years) === null ? null : num(r.duration_years) * 2,
        explain: r => [`${r.duration_years} year${num(r.duration_years) === 1 ? "" : "s"} × 2 semesters a year`],
        empty: "Enter the duration and the semesters fill themselves.",
      });
    }
    if (has("credits") && ["l", "t", "p", "e"].every(has)) {
      out.push({
        field: "credits", title: "Credits from contact hours",
        calc: r => {
          if (NON_CREDIT.includes(r.nep_category) || nonCreditType(r)) return 0;
          const [l, t, p, e] = ["l", "t", "p", "e"].map(k => num(r[k]));
          if ([l, t, p, e].some(x => x === null)) return null;
          return l * w.lecture + t * w.tutorial + p * w.practical + e * w.experiential;
        },
        explain: r => [
          `L ${r.l ?? "–"} × ${frac(w.lecture)} + T ${r.t ?? "–"} × ${frac(w.tutorial)} + ` +
          `P ${r.p ?? "–"} × ${frac(w.practical)} + E ${r.e ?? "–"} × ${frac(w.experiential)}`,
          `A course may carry at most ${C.max_per_course} credits.`,
        ],
        empty: "Fill L, T, P and E and the credits fill themselves.",
      });
    }
    if (has("avg_change") && has("modules")) {
      out.push({
        field: "avg_change", title: "Average percentage on revision",
        calc: r => averageChange(r.modules),
        explain: r => ["The average of the modules' % change."],
        empty: "Fill in the modules and the average works itself out.",
      });
    }
    const fixedTotal = (section.columns || []).some(c => c.name === "total_marks" && (c.fixed_value != null || c.calc));
    if (has("total_marks") && has("cia") && has("ese") && !fixedTotal) {
      out.push({
        field: "total_marks", title: "Total marks",
        calc: r => num(r.cia) === null || num(r.ese) === null ? null : num(r.cia) + num(r.ese),
        explain: r => [`Continuous Assessment ${r.cia ?? "–"} + End Semester Examination ${r.ese ?? "–"}`],
        empty: "Enter both marks and the total fills itself.",
      });
    }
    if (has("total_credits") && has("degree_level")) {
      const totals = C.degree_totals || {};
      out.push({
        field: "total_credits", title: "Credits from UGC Table 2",
        calc: r => totals[r.degree_level] ?? null,
        explain: r => [`UGC Table 2 asks for at least ${totals[r.degree_level]} credits ` +
                       `for “${r.degree_level}”.`],
        empty: "Choose a UG degree and the UGC minimum fills in; enter a PG programme's own total.",
      });
    }
    return out;
  }

  function markManual(row, field, cells) {
    row._auto = (row._auto || []).filter(f => f !== field);
    row._manual = Array.from(new Set([...(row._manual || []), field]));
    if (cells[field]) cells[field].classList.remove("is-auto");
  }

  // Fill every derived field that is blank or was filled by us before.
  // A value the department typed itself is never overwritten.
  function derive(rules, row, cells) {
    if (CTX.readonly || noCredit(row)) return false;
    let changed = false;
    rules.forEach(rule => {
      const v = rule.calc(row);
      if (v === null) return;
      const blank = num(row[rule.field]) === null;
      const ours = (row._auto || []).includes(rule.field);
      const theirs = (row._manual || []).includes(rule.field);
      if (!(ours || (blank && !theirs))) return;
      const val = fmt(v);
      if (String(row[rule.field] ?? "") === val && ours) return;
      row[rule.field] = Number(val);
      row._auto = Array.from(new Set([...(row._auto || []), rule.field]));
      if (cells[rule.field]) {
        cells[rule.field].value = val;
        cells[rule.field].classList.add("is-auto");
      }
      changed = true;
    });
    return changed;
  }

  function derivedHint(pop, rule, row, cells, rules, after) {
    const v = rule.calc(row);
    const auto = (row._auto || []).includes(rule.field);
    hintCard(pop, rule.title,
      v === null ? [rule.empty] : [...rule.explain(row), `Suggested: ${fmt(v)}` +
                                   (auto ? " — filled in for you" : "")],
      v === null ? null : fmt(v), row[rule.field],
      () => {
        row._manual = (row._manual || []).filter(f => f !== rule.field);
        row._auto = (row._auto || []).filter(f => f !== rule.field);
        row[rule.field] = "";
        derive(rules, row, cells);
        touch();
        if (after) after();
      });
  }

  // Running totals under any table with credit columns.
  function renderTotals(section, data, box) {
    const creditCols = (section.columns || []).filter(c => /credits$/.test(c.name));
    box.textContent = "";
    if (!creditCols.length || !data.length) return;
    const sum = name => data.reduce((a, r) => a + (num(r[name]) || 0), 0);

    if (section.key === "semester_structure") {
      data = data.filter(rowCounts);
      const bySem = {};
      data.forEach(r => {
        const sem = num(r.semester);
        if (sem === null) return;
        bySem[sem] = (bySem[sem] || 0) + (num(r.credits) || 0);
      });
      const total = sum("credits");
      const need = (CTX.calc || {}).required_total;
      const head = el("div", "tot-main");
      head.appendChild(el("span", "tot-label", "Total credits"));
      head.appendChild(el("span", "tot-num", fmt(total)));
      if (need) {
        const gap = need - total;
        head.appendChild(el("span", gap > 0 ? "tot-short" : "tot-met",
          gap > 0 ? `${fmt(gap)} short of ${need}` : gap < 0 ? `${fmt(-gap)} over ${need}` :
                    `meets the ${need} required`));
      }
      box.appendChild(head);
      const chips = el("div", "tot-chips");
      Object.keys(bySem).sort((a, b) => a - b).forEach(k => {
        chips.appendChild(el("span", "tot-chip", `Sem ${k} · ${fmt(bySem[k])}`));
      });
      box.appendChild(chips);
      return;
    }

    const head = el("div", "tot-main");
    creditCols.forEach(c => {
      head.appendChild(el("span", "tot-label", c.label.replace(/^Total /, "")));
      head.appendChild(el("span", "tot-num", fmt(sum(c.name))));
    });
    if (creditCols.length === 2) {
      const d = sum(creditCols[1].name) - sum(creditCols[0].name);
      head.appendChild(el("span", d === 0 ? "tot-met" : "tot-short",
                          d === 0 ? "no change" : `${d > 0 ? "+" : ""}${fmt(d)} credits`));
    }
    box.appendChild(head);
  }

  // ---------------------------------------------------------- repeating table

  // a number box as wide as its value, never under two digits
  const FIELD_SIZING = window.CSS && CSS.supports && CSS.supports("field-sizing", "content");
  function fitNum(input) {
    if (FIELD_SIZING) return;
    input.style.width = `calc(${Math.max(2, String(input.value || "").length)}ch + 20px)`;
  }
  // derived values (credits, total) are written by code, not typed
  refreshers.push(() => document.querySelectorAll("input.num-cell").forEach(fitNum));

  /* A file for one row of a table: an Upload button, then the file's name
     (opening it, or the viewer for a PDF) and × to take it off. */
  /* A curriculum row's syllabus: found by course code in the current batch's
     syllabus (then the earlier batches'), and the title compared. The chip
     says how well they match and opens that syllabus at that course. */
  const norm = v => String(v || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  /* Programme structure: does this course have a syllabus? Yes / No.
     Yes (the default) shows a link to its syllabus in the current batch —
     the course is added there if it is not yet; No leaves it out. */
  /* Syllabus and Revision, on each course row: Yes or No, and with Yes a
     small → that opens this course there. In the Curriculum, Syllabus opens
     the current batch's syllabus; on an earlier batch's Curriculum, that
     batch's own Syllabus page. Revision opens the course in Course Revision.
     Each link says where it was clicked, so the page it opens leads back. */
  const IS_BATCH = !!STAGE.existing_batch;
  // the semesters Settings asks an earlier batch for (none set: all), and the
  // page of it the address asks for: curriculum, syllabus or revision
  const BATCH_SEMS = (STAGE.batch_semesters || []).map(Number);
  const START_VIEW = new URLSearchParams(location.search).get("view") || "";
  const FROM = "?from=" + encodeURIComponent(CTX.key);
  const currentSyllabus = () => ((CTX.syllabi || []).find(x => x.current) || {}).url;
  const COURSE_LINKS = {
    syllabus_link: { field: "syllabus", word: "Syllabus", all: "All syllabi",
                     targets: code => IS_BATCH
                       ? [{ href: "?view=syllabus#course-" + encodeURIComponent(code), here: code }]
                       : currentSyllabus() ? [{ href: currentSyllabus() + FROM + "#course-" + encodeURIComponent(code) }] : [],
                     allHref: () => IS_BATCH ? "?view=syllabus" : currentSyllabus(),
                     off: "The syllabus is not open yet",
                     title: "Open this course's syllabus",
                     allTitle: "Open the syllabus — pick a semester, a course category or search",
                     aria: "Syllabus for this course" },
    revision_link: { field: "revision", word: "Revision", all: "All revisions",
                     // an earlier batch revises its own courses, on its own Course Revision page
                     targets: code => IS_BATCH
                       ? [{ href: "?view=revision#course-" + encodeURIComponent(code), here: code, view: "revision" }]
                       : CTX.revision_url ? [{ href: CTX.revision_url + FROM + "#course-" + encodeURIComponent(code) }] : [],
                     allHref: () => IS_BATCH ? "?view=revision" : CTX.revision_url ? CTX.revision_url + FROM : "",
                     off: IS_BATCH ? "Course Revision is not open yet" : "The Syllabus is not open yet",
                     title: IS_BATCH ? "Open this course in Course Revision (added there if it is not yet)"
                       : "Open this course's revision, in its Syllabus",
                     allTitle: IS_BATCH ? "Open Course Revision — every revised course"
                       : "Open the Syllabus — each course's revision is answered there",
                     aria: "Is this course revised in this BoS?" },
  };

  /* The same course across batches: the same code, the same code without
     its year (25BCA1C01 and 26BCA1C01), or the same title. */
  const noYear = c => String(c || "").trim().toUpperCase().replace(/^\d{2}/, "");
  function sameCourse(list, code, title) {
    code = String(code || "").trim().toUpperCase();
    const t = String(title || "").trim().toLowerCase();
    return list.find(p => String(p.course_code || "").trim().toUpperCase() === code)
      || list.find(p => noYear(p.course_code) === noYear(code))
      || (t ? list.find(p => String(p.course_title || "").trim().toLowerCase() === t) : undefined);
  }

  /* An earlier batch's own courses, as the syllabus sheets take them: from
     the course list on the same page, as it stands (saved or not). */
  /* A course's Course Information, from its line of the Curriculum table —
     semester, credits, L-T-P-E, contact hours ((L + T + P + E) × 15) and
     CA : ESE — as the server's course_info works it out. */
  function courseInfo(r) {
    const out = {};
    if (r.semester !== undefined && r.semester !== null && r.semester !== "") out.semester = r.semester;
    const h = ["l", "t", "p", "e"].map(k => num(r[k]));
    if (h.every(x => x !== null)) { out.ltpe = h.join("-"); out.hours_per_week = h.reduce((a, b) => a + b, 0); }
    const cr = num(r.credits);
    if (cr !== null) out.credits = cr;
    // contact hours: (L + T + P + E) a week × 15 weeks — 2-0-0-3 is 30 + 45 = 75
    if (out.hours_per_week !== undefined) out.teaching_hours = Math.round(out.hours_per_week * 15);
    else if (cr !== null) out.teaching_hours = Math.round(cr * 15);
    const ca = num(r.cia), es = num(r.ese);
    if (ca !== null && es !== null) out.ca_ese = `${ca}:${es}`;
    if (noCredit(r)) Object.assign(out, { credits: 0, ca_ese: "" });
    return out;
  }

  function batchCourses() {
    const out = [];
    const year = String(STAGE.batch || "").slice(0, 4);
    (Array.isArray(state.batch_courses) ? state.batch_courses : []).forEach(r => {
      if (!r) return;
      const codes = String(r.course_code || "").split("/").map(x => x.trim()).filter(Boolean);
      let titles = String(r.course_title || "").split(" / ").map(x => x.trim());
      if (titles.length !== codes.length) titles = codes.map(() => String(r.course_title || "").trim());
      codes.forEach((code, i) => {
        const p = Object.assign({ course_code: code, course_title: titles[i] }, courseInfo(r));
        if (/^\d{4}$/.test(year)) p.year_latest = year;
        out.push(p);
      });
    });
    // each bucket's courses (Minor 1 …), typed in its pop-up: the bucket row's semester and L-T-P-E
    batchSlotCourses().forEach(([c, slot, label]) => {
      const p = Object.assign({ course_code: String(c.course_code).trim(), course_title: String(c.course_title || "").trim() },
        courseInfo(Object.assign({}, slot, num(c.credits) !== null && !choiceCat(slot) ? { credits: c.credits } : {})), { track: label });
      if (/^\d{4}$/.test(year)) p.year_latest = year;
      out.push(p);
    });
    return out;
  }
  // [course, its bucket row, "Minor 1 · Data Science"] — an earlier batch's bucket courses
  function batchSlotCourses() {
    const slots = {};
    (Array.isArray(state.batch_courses) ? state.batch_courses : []).forEach(r => {
      if (r && r.slot_id && !String(r.course_code || "").trim() && !slots[r.slot_id]) slots[r.slot_id] = r;
    });
    return ["minors", "choice_courses"].flatMap(k => Array.isArray(state[k]) ? state[k] : [])
      .filter(c => c && String(c.course_code || "").trim() && slots[c.slot_id])
      // a School of Sciences course has its own L-T-P-E; credits and marks are its row's
      .map(c => [c, Object.assign({}, slots[c.slot_id], Object.fromEntries(LTPE
        .filter(f => c[f] != null && c[f] !== "").map(f => [f, c[f]]))), [c.slot || slots[c.slot_id].course_title, c.minor_title]
        .map(x => String(x || "").trim()).filter(Boolean).join(" · ")]);
  }

  /* The current batch's semester 1 and 2 courses always have a syllabus and
     a revision: their Yes cannot be changed. An earlier batch has no Yes / No
     at all — each of its courses is typed in its Syllabus page. */
  const MUST_HAVE = [1, 2];
  const mustHave = row => !IS_BATCH && MUST_HAVE.includes(num(row.semester));

  // a syllabus sheet with its outcomes and a module in: its Course Revision can go on from it
  const sheetFilled = r => !!(r && String(r.outcomes || "").trim() &&
    (r.modules || []).some(m => m && String(m.revised || m.title || "").trim()));
  // this course's syllabus — the batch's own on an earlier batch, else the current batch's
  function syllabusFilled(code) {
    code = String(code || "").toUpperCase();
    if (IS_BATCH) {
      return sheetFilled((Array.isArray(state.courses) ? state.courses : [])
        .find(c => c && String(c.course_code || "").trim().toUpperCase() === code));
    }
    const cur = (CTX.syllabi || []).find(x => x.current) || {};
    return !!((cur.courses || []).find(x => String(x.code).toUpperCase() === code) || {}).filled;
  }
  // where a course's syllabus is filled in: its batch's Syllabus page, at the course
  function toSyllabus(code) {
    if (IS_BATCH && window.__batchView) window.__batchView("syllabus", code);
    else if (currentSyllabus()) window.location.href = currentSyllabus() + FROM + "#course-" + encodeURIComponent(code);
  }

  function courseLink(type, row) {
    const K = COURSE_LINKS[type];
    const wrap = el("span", "syl-yn");
    if (!IS_BATCH) {
      const locked = mustHave(row);
      if (locked) row[K.field] = "Yes";
      const sel = el("select", "syl-sel");
      sel.setAttribute("aria-label", K.aria);
      ["Yes", "No"].forEach(v => { const o = el("option", null, v); o.value = v; sel.appendChild(o); });
      sel.value = row[K.field] === "No" ? "No" : "Yes";
      sel.disabled = !!CTX.readonly || locked;
      if (locked) sel.title = "A semester 1 or 2 course always has a " + K.word.toLowerCase();
      sel.addEventListener("change", () => {
        row[K.field] = sel.value;
        touch();
        wrap.replaceWith(courseLink(type, row));
      });
      wrap.appendChild(sel);
      if (sel.value === "No") return wrap;
    }
    const code = String(row.course_code || "").split("/")[0].trim().toUpperCase();
    const targets = code ? K.targets(code, row) : [];
    // a small → beside the Yes (alone on an earlier batch): the column's heading says where it goes
    if (!targets.length) {
      const hint = el("span", "syl-go is-off", "→");
      hint.title = code ? K.off : "Enter the course code first";
      hint.setAttribute("aria-hidden", "true");
      wrap.appendChild(hint);
      return wrap;
    }
    const t = targets[0];
    const go = el("a", "syl-go", "→");
    go.href = t.href;
    go.title = K.title;
    go.setAttribute("aria-label", `${K.word} of ${code}`);
    if (t.here) go.addEventListener("click", e => {
      // the batch's Syllabus or Course Revision page: shown in place, at this course
      if (window.__batchView) { e.preventDefault(); window.__batchView(t.view || "syllabus", t.here); }
    });
    wrap.appendChild(go);
    return wrap;
  }


  function rowFile(def, row, changed) {
    const box = el("div", "row-file");
    const input = el("input");
    input.type = "file";
    if (def.accept) input.accept = def.accept;
    input.className = "sr-only";
    input.tabIndex = -1;
    function paint(note) {
      box.textContent = "";
      const v = row[def.name];
      if (v && v.name) {
        const info = fileKind(v.name);
        const a = el(canView(info) ? "button" : "a", "row-file-name", v.name);
        a.title = v.name;
        if (canView(info)) { a.type = "button"; a.addEventListener("click", () => openViewer(v)); }
        else { a.href = v.url; a.target = "_blank"; a.rel = "noopener"; }
        box.appendChild(el("span", "row-file-ext", info.label));
        box.appendChild(a);
        if (v.match && v.match.status && v.match.status !== "unread") {
          const ok = v.match.status === "match";
          const mk = el("span", "row-file-kw " + (ok ? "is-match" : "is-" + v.match.status), ok ? "✓" : "!");
          mk.title = ok ? "Keywords match: " + v.match.found.join(", ")
                        : v.match.status === "weak" ? "Few keywords match: " + v.match.found.join(", ")
                        : "No expected keywords found — check this is the right file";
          box.appendChild(mk);
        }
        if (!CTX.readonly) {
          const x = el("button", "row-file-x", "×");
          x.type = "button";
          x.title = "Remove this file";
          x.setAttribute("aria-label", `Remove ${v.name}`);
          x.addEventListener("click", () => { row[def.name] = ""; changed(); paint(); });
          box.appendChild(x);
        }
      } else if (!CTX.readonly) {
        const b = el("button", "row-file-up");
        b.type = "button";
        b.innerHTML = '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M12 16V4M7 9l5-5 5 5M5 20h14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
        b.appendChild(el("span", null, note || "Upload"));
        b.title = def.help || "Upload a file";
        b.disabled = note === "Uploading…";
        b.addEventListener("click", () => input.click());
        box.appendChild(b);
      } else {
        box.appendChild(el("span", "muted", "—"));
      }
      box.appendChild(input);
    }
    input.addEventListener("change", () => {
      const f = input.files && input.files[0];
      input.value = "";
      if (!f) return;
      const ok = !def.accept || def.accept.split(",").some(a => f.name.toLowerCase().endsWith(a.trim()));
      if (!ok) { paint("PDF, Word or Excel"); return; }
      paint("Uploading…");
      uploadOne(f, def)
        .then(v => { row[def.name] = v; changed(); paint(); })
        .catch(() => paint("Failed — retry"));
    });
    paint();
    return box;
  }

  function renderTable(section, host) {
    if (SLOTS && section.key === SLOTS.section) return renderSlotGrid(section, host);
    if (CHOICE && section.key === CHOICE.section) return renderChoiceCard(section, host);
    if (section.buckets_from && (!FLOW || section.buckets_in_flow)) return renderBuckets(section, host);
    // Programme Information takes its rows from Department Information:
    // no adding or removing here, and code and name are not retyped.
    const synced = !!(section.synced_from && CTX.synced);
    const fixed = !!section.fixed_rows || synced;
    const LOCKED_COLS = ["programme_code", "programme_name"];
    const RULES = derivedRules(section);
    const DERIVED = Object.fromEntries(RULES.map(r => [r.field, r]));
    // a UG programme structure lists semesters 1–6 once, then semesters 7–8
    // for Honours and again for Honours with Research, each with its own add
    const GROUPS = (section.key === "semester_structure" && CTX.key === "prog_curriculum" && !IS_PG && !FLOW)
      ? [{ track: "All semesters", label: "3-Year UG", sub: "Semesters 1 – 6", sems: [1, 2, 3, 4, 5, 6] },
         { track: "Honours", label: "4-Year UG (Honours)", sub: "Semesters 7 – 8", sems: [7, 8], optional: true },
         { track: "Honours with Research", label: "4-Year UG (Honours with Research)",
           sub: "Semesters 7 – 8", sems: [7, 8], optional: true }]
        // no Honours (Admin › Rules & UGC): the 3-year degree only
        .filter((g, i) => !STAGE.no_honours || i === 0)
      : null;
    if (GROUPS && splitHonours(rows(section.key)) && !CTX.readonly) touch();
    if (synced) {
      const note = el("div", "sync-note");
      note.appendChild(el("span", null,
        "These programmes come from Department Information. To change which are offered, "));
      const a = el("a", null, "change the list there");
      a.href = CTX.urls.dept_info;
      note.appendChild(a);
      note.appendChild(el("span", null, "."));
      host.appendChild(note);
    }
    const wrap = el("div", "rt-wrap");
    const table = el("table", "rt" + (LAW && section.key === "semester_structure" ? " is-law" + (LAW.ug ? " is-ug" : "") : ""));
    const thead = el("thead");
    const htr = el("tr");
    htr.appendChild(el("th", null, "#"));
    section.columns.forEach(c => {
      // a long label can carry a short heading; the full one is its tooltip
      const th = el("th", null, (c.short || c.label) + (c.required || c.starred ? " *" : ""));
      if (c.short) th.title = c.label;
      if (c.calc) th.className = "law-auto";
      if (COURSE_LINKS[c.type]) {
        // one way into all the syllabi / the whole Course Revision for the
        // table; each row says Yes or No, and opens that course
        const K = COURSE_LINKS[c.type], url = K.allHref();
        th.textContent = "";
        th.className = "rt-syl-head";
        if (url) {
          const all = el("a", "syl-all", K.all + " →");
          all.href = url;
          all.title = K.allTitle;
          th.appendChild(all);
        } else th.textContent = c.label;
        htr.appendChild(th);
        return;
      }
      if (c.type === "integer") th.className = "num-col";
      else if (c.width) th.style.width = c.width;
      if (c.help) th.title = c.help;
      else if (c.short) th.title = c.label;
      htr.appendChild(th);
    });
    if (!fixed && !CTX.readonly) {
      const actions = el("th");
      actions.appendChild(el("span", "sr-only", "Remove row"));
      htr.appendChild(actions);
    }
    thead.appendChild(htr);
    table.appendChild(thead);

    const tbody = el("tbody");
    table.appendChild(tbody);
    wrap.appendChild(table);
    if (LAW && section.key === "semester_structure") lawTop(host);
    host.appendChild(wrap);
    const foot = el("div", "rt-foot");
    const count = el("span", "rt-count");
    // Row-count problems belong next to the table, not in a modal dialog.
    const rowNote = el("span", "rt-note");
    rowNote.setAttribute("role", "status");
    if (!fixed && !CTX.readonly && !GROUPS) {
      const add = el("button", "btn btn-ghost btn-sm", "+ Add row");
      add.type = "button";
      add.addEventListener("click", () => {
        const data = rows(section.key);
        const row = freshRow(section);
        data.push(row);
        const tr = drawRow(row, data.length - 1, data.length, null);
        tbody.appendChild(tr);
        rowsChanged();
        touch();
        bringIn(tr);
      });
      foot.appendChild(add);
    }
    foot.appendChild(count);
    foot.appendChild(rowNote);
    host.appendChild(foot);
    const totalsBox = el("div", "rt-totals");
    totalsBox.setAttribute("aria-live", "polite");
    host.appendChild(totalsBox);
    // the totals, and the credit tables that follow this one, are worked
    // out once typing pauses, not on every key
    let totalsTimer = 0;
    function showTotals(now) {
      clearTimeout(totalsTimer);
      const paint = () => {
        renderTotals(section, rows(section.key), totalsBox);
        window.dispatchEvent(new CustomEvent("stage:rows", { detail: section.key }));
      };
      if (now === true) paint();
      else totalsTimer = setTimeout(paint, 150);
    }

    /* Each row's Syllabus / Revision link is made again only when the row's
       code, title or Yes / No changes, not on every key pressed anywhere. */
    let links = [];
    function paintLink(L) {
      const key = [L.row.course_code, L.row.course_title, L.row.semester,
                   L.row[COURSE_LINKS[L.type].field]].join("\u0001");
      if (key === L.key) return;
      L.key = key;
      L.holder.textContent = "";
      L.holder.appendChild(courseLink(L.type, L.row));
    }
    refreshers.push(() => links.forEach(paintLink));

    // seed fixed rows
    if (section.fixed_rows) {
      const data = rows(section.key);
      section.fixed_rows.forEach((label, i) => {
        data[i] = data[i] || {};
        const firstCol = section.columns[0].name;
        data[i][firstCol] = label;
      });
      data.length = section.fixed_rows.length;
    } else {
      const data = rows(section.key);
      while (data.length < (section.min_rows || 0)) data.push({});
    }

    const FIXED = section.columns.filter(c => c.fixed_value != null);
    const PAIRS = section.columns.filter(c => c.sums_with);
    const OUT_OF = (FIXED.find(c => c.name === "total_marks") || {}).fixed_value ?? 100;
    function settle(row) {
      let changed = false;
      FIXED.forEach(c => { if (row[c.name] !== c.fixed_value) { row[c.name] = c.fixed_value; changed = true; } });
      if (LAW && section.key === "semester_structure" && lawSettle(row)) changed = true;
      if (!LAW && nonCreditType(row) && noCredits(row)) changed = true;
      return changed;
    }
    /* CA and ESE are both typed; once both are in, they must make 100
       (0 + 0, 20 + 70 will not do). A pop-up says so, and the box is
       marked until it is put right. */
    const pairTouched = new WeakSet();
    function checkPair(row, cells, from) {
      const first = PAIRS[0];
      if (!first) return;
      const other = first.sums_with;
      const a = num(row[first.name]), b = num(row[other]);
      const wrong = a !== null && b !== null && a + b !== OUT_OF;
      [first.name, other].forEach(n => cells[n] && cells[n].classList.toggle("is-sum-off", wrong));
      if (!wrong || !from || document.querySelector(".rv-modal.is-sum")) return;
      const short = c => String(c.short || c.label).replace(/ marks$/i, "");
      const second = section.columns.find(c => c.name === other) || {};
      const course = [row.course_code, row.course_title].filter(Boolean).join(" · ");
      const body = el("div");
      body.appendChild(el("p", null, `${course ? course + ": " : ""}${short(first)} ${a} + ${short(second)} ${b} = ${a + b}.`));
      body.appendChild(el("p", null, `${short(first)} + ${short(second)} must total ${OUT_OF} — for example 20 + 80, 40 + 60 or 50 + 50.`));
      const ok = el("button", "btn", "OK, I'll correct it");
      ok.type = "button";
      const show = window.Review && window.Review.modal;
      if (!show) { window.alert(`${short(first)} + ${short(second)} must total ${OUT_OF}. Now ${a} + ${b} = ${a + b}.`); from.focus(); return; }
      const m = show({ title: `The total should be ${OUT_OF}`, body, foot: ok, onClose: () => from.focus() });
      m.el.classList.add("is-sum");
      m.panel.classList.add("rv-panel-sm");
      ok.addEventListener("click", m.close);
      ok.focus();
    }

    const SPAN = section.columns.length + 1 + (!fixed && !CTX.readonly ? 1 : 0);
    const groupOf = row => (GROUPS.find(g => g.track === row.track) || GROUPS[0]);
    let settled = false;

    // a line wherever the semester changes, so each semester reads as its own block
    function markSems() {
      if (!section.columns.some(c => c.name === "semester")) return;
      let prev = null;
      tbody.querySelectorAll("tr").forEach(tr => {
        if (!tr._row) { prev = null; return; }          // a group's heading starts afresh
        const sem = String(tr._row.semester ?? "");
        tr.classList.toggle("rt-sem-start", prev !== null && sem !== prev);
        prev = sem;
      });
    }
    refreshers.push(markSems);

    // after a row is added or taken off: the count and the totals
    function rowsChanged() {
      markSems();
      const data = rows(section.key);
      const min = section.min_rows || 0;
      count.textContent = `${data.length} row${data.length === 1 ? "" : "s"}`;
      count.style.color = data.length < min ? "var(--err)" : "";
      showTotals();
    }

    // each row's number (counted within its group), and the index the checks
    // use to find it, follow the list as it now is
    function renumber() {
      const data = rows(section.key);
      let n = 0;
      tbody.querySelectorAll("tr").forEach(tr => {
        if (tr.classList.contains("rt-group")) { n = 0; return; }
        if (!tr._row) return;
        const i = data.indexOf(tr._row);
        tr.dataset.row = i;
        tr.firstChild.textContent = String(++n);
        tr.querySelectorAll("td[data-auto-index]").forEach(td => {
          tr._row[td.dataset.autoIndex] = i + 1;
          td.textContent = String(i + 1);
        });
        const del = tr.querySelector(".rt-del button");
        if (del) del.setAttribute("aria-label", `Remove row ${n}`);
      });
    }

    function draw() {
      tbody.innerHTML = "";
      links = [];
      const data = rows(section.key);
      settled = false;
      if (!GROUPS) {
        data.forEach((row, i) => tbody.appendChild(drawRow(row, i, i + 1, null)));
      } else {
        GROUPS.forEach(g => {
          const head = el("tr", "rt-group");
          const th = el("td");
          th.colSpan = SPAN;
          th.appendChild(el("strong", null, g.label));
          th.appendChild(el("span", "rt-group-sub", g.sub));
          head.appendChild(th);
          tbody.appendChild(head);
          let n = 0;
          data.forEach((row, i) => { if (groupOf(row) === g) tbody.appendChild(drawRow(row, i, ++n, g)); });
          if (!n && CTX.readonly) {
            const tr = el("tr", "rt-group-empty");
            const td = el("td", null, "No courses listed.");
            td.colSpan = SPAN;
            tr.appendChild(td);
            tbody.appendChild(tr);
          }
          if (!CTX.readonly) {
            const tr = el("tr", "rt-group-add");
            const td = el("td");
            td.colSpan = SPAN;
            const add = el("button", "rt-add", `+ Add a course · ${g.label}`);
            add.type = "button";
            add.addEventListener("click", () => {
              // the new row goes in at the end of its group; nothing else is drawn again
              const row = Object.assign(freshRow(section), { track: g.track });
              data.push(row);
              const tr = drawRow(row, data.length - 1, 0, g);
              tbody.insertBefore(tr, add.closest("tr"));
              renumber();
              rowsChanged();
              touch();
              bringIn(tr);
            });
            td.appendChild(add);
            tr.appendChild(td);
            tbody.appendChild(tr);
          }
        });
      }
      if (settled) touch();
      showTotals(true);
      rowsChanged();
    }

    // a new row: the page moves to it, marked for a moment, the cursor in its first box
    function bringIn(tr) {
      tr.scrollIntoView({ behavior: "smooth", block: "center" });
      tr.classList.add("rt-new");
      setTimeout(() => tr.classList.remove("rt-new"), 1600);
      const first = tr.querySelector("select, input, textarea");
      if (first) first.focus({ preventScroll: true });
    }

    /* AEC (Language): one row, many languages — a course code and title for
       each (Kannada, Hindi, French…), one L-T-P-E, credits and marks for
       all. Stored as "C1 / C2" and "Title 1 / Title 2", as an elective pair
       is, so each language has its own syllabus. */
    const LANG_OK = ["nep_category", "course_code", "course_title"]
      .every(n => section.columns.some(c => c.name === n));
    const isLang = row => row.nep_category === AEC_LANGUAGE;
    function langEditor(row, changed) {
      const split = (v, sep) => String(v || "").split(sep).map(x => x.trim());
      const codes = split(row.course_code, "/");
      const titles = split(row.course_title, " / ");
      const n = Math.max(codes.length, titles.length, 1);
      const pairs = Array.from({ length: n }, (_, k) => ({ code: codes[k] || "", title: titles[k] || "" }));
      const codeBox = el("div", "lang-list");
      const titleBox = el("div", "lang-list");
      function write() {
        const kept = pairs.filter(p => p.code.trim() || p.title.trim());
        row.course_code = kept.map(p => p.code.trim()).join(" / ");
        row.course_title = kept.map(p => p.title.trim()).join(" / ");
        changed();
      }
      function paint(focusAt) {
        codeBox.textContent = "";
        titleBox.textContent = "";
        pairs.forEach((p, k) => {
          const ci = el("input", "lang-in");
          ci.type = "text"; ci.value = p.code; ci.placeholder = "Code";
          ci.setAttribute("aria-label", `Language ${k + 1} course code`);
          ci.readOnly = !!CTX.readonly;
          ci.addEventListener("input", () => { p.code = ci.value; write(); });
          codeBox.appendChild(ci);
          const line = el("div", "lang-line");
          const ti = el("input", "lang-in");
          ti.type = "text"; ti.value = p.title; ti.placeholder = k ? "e.g. Hindi" : "e.g. Kannada";
          ti.setAttribute("aria-label", `Language ${k + 1} course title`);
          ti.readOnly = !!CTX.readonly;
          ti.addEventListener("input", () => { p.title = ti.value; write(); });
          line.appendChild(ti);
          if (!CTX.readonly && pairs.length > 1) {
            const x = el("button", "lang-del", "×");
            x.type = "button";
            x.title = "Remove this language";
            x.setAttribute("aria-label", `Remove language ${k + 1}`);
            x.addEventListener("click", () => { pairs.splice(k, 1); write(); paint(Math.max(0, k - 1)); });
            line.appendChild(x);
          }
          titleBox.appendChild(line);
          if (focusAt === k) setTimeout(() => ci.focus(), 0);
        });
        if (!CTX.readonly) {
          const add = el("button", "lang-add", "+ Add a language");
          add.type = "button";
          add.addEventListener("click", () => { pairs.push({ code: "", title: "" }); paint(pairs.length - 1); });
          titleBox.appendChild(add);
        }
      }
      paint();
      return { codes: codeBox, titles: titleBox };
    }

    function drawRow(row, i, shown, g) {
      if (!CTX.readonly && settle(row)) settled = true;
      const lang = LANG_OK && isLang(row) ? langEditor(row, () => { touch(); showTotals(); }) : null;
      // a slot row (Minor 1, Track Specialisation 1 …): its label and its courses' pop-up
      const slot = section.key === SLOT_FROM && isSlot(row) ? (syncSlots() && touch(), row) : null;
      // the School of Sciences: a pop-up row (Major (DSE) 1 …)
      const popup = CHOICE && section.key === CHOICE.from && isChoice(row) ? (syncChoice() && touch(), row) : null;
      const tr = el("tr");
      tr.dataset.row = i;
      tr._row = row;
      const cells = {}, calcs = [];
      tr.appendChild(el("td", "rt-idx", String(shown)));

      section.columns.forEach(c => {
        // within a group, the semester is one of that group's
        if (g && c.name === "semester") c = Object.assign({}, c, { choices: g.sems, max: Math.max(...g.sems) });
        const td = el("td");
        if (c.auto_index) {
          row[c.name] = i + 1;
          td.className = "rt-idx";
          td.dataset.autoIndex = c.name;
          td.textContent = String(i + 1);
          tr.appendChild(td);
          return;
        }
        const holder = el("div");
        holder.dataset.field = c.name;
        if (c.calc) {
          // Law: worked out from what is typed, never typed
          const show = () => { holder.textContent = ""; holder.appendChild(lawCalc(c.calc, row)); };
          show();
          calcs.push(show);
          td.className = "law-auto";
          td.appendChild(holder);
          tr.appendChild(td);
          return;
        }
        if (slot && slotFresh(row) && (c.name === "course_code" || c.name === "course_title")) {
          td.className = "rt-slot";
          holder.appendChild(c.name === "course_code" ? el("span", "slot-chip", slotLabel(row)) : slotButton(row));
          td.appendChild(holder);
          tr.appendChild(td);
          return;
        }
        if (popup && (c.name === "course_code" || c.name === "course_title" || (SOS && LTPE.includes(c.name)) || (FIGURES.includes(c.name) && noCredit(row)))) {
          td.className = "rt-slot";
          holder.appendChild(c.name === "course_code" ? el("span", "slot-chip", choiceLabel(row))
            : c.name === "course_title" ? choiceButton(row)
            : el("span", "choice-in", LTPE.includes(c.name) ? "" : "—"));
          if (FIGURES.includes(c.name)) holder.title = "SEC (TD/PCL) has no credits or marks in an odd semester";
          td.appendChild(holder);
          tr.appendChild(td);
          return;
        }
        if (lang && (c.name === "course_code" || c.name === "course_title")) {
          td.className = "rt-lang";
          holder.appendChild(c.name === "course_code" ? lang.codes : lang.titles);
          td.appendChild(holder);
          tr.appendChild(td);
          return;
        }
        if (COURSE_LINKS[c.type]) {
          const L = { type: c.type, row: row, holder: holder, key: null };
          links.push(L);
          paintLink(L);
          td.className = "rt-syl";
          td.appendChild(holder);
          tr.appendChild(td);
          return;
        }
        if (c.type === "file") {
          holder.appendChild(rowFile(c, row, () => { touch(); }));
          td.className = "rt-file";
          td.appendChild(holder);
          tr.appendChild(td);
          return;
        }
        const input = makeInput(c, row[c.name], (v) => {
          const wasLang = LANG_OK && isLang(row);
          const wasSlot = isSlot(row);
          const wasPop = c.name === "nep_category" && CHOICE && section.key === CHOICE.from && isChoice(row);
          const was = row[c.name], hadNone = noCredit(row);
          row[c.name] = v;
          if (popup && c.name === "semester") {
            syncChoice();
            if (hadNone !== noCredit(row)) {
              // SEC (TD/PCL) moved between an odd and an even semester: its boxes go or come
              const now = drawRow(row, rows(section.key).indexOf(row), shown, g);
              links = links.filter(L => L.row !== row || now.contains(L.holder));
              tr.replaceWith(now);
              renumber();
              touch();
              showTotals();
              const sel = now.querySelector('[data-field="semester"] select, [data-field="semester"] input');
              if (sel) sel.focus();
              return;
            }
          }
          if (wasPop && !choiceCat(row)) {
            // no longer a pop-up row: its one course comes back to the row, more of them go after asking
            const mine = choiceCourses(row);
            if (mine.length > 1 && !window.confirm(`The ${mine.length} courses in this row's pop-up go. Go on?`)) {
              row[c.name] = was;
              input.value = was;
              return;
            }
            const one = mine.length === 1 ? mine[0] : null;
            choiceDrop(row.slot_id, row);
            delete row.slot_id;
            holdFigures(row);
            row.course_code = one ? one.course_code : "";
            row.course_title = one ? one.course_title : "";
            if (one && one.po_map) row.po_map = one.po_map;
            if (!isSlot(row)) { syncChoice(); touch(); slotRedraw(); return; }
          } else if (c.name === "nep_category" && CHOICE && section.key === CHOICE.from && choiceCat(row)) {
            if (was === v) return;             // the list tells of one choice twice
            // chosen just now: what is typed on the row goes into its pop-up
            if (wasSlot) {
              const mine = rows(SLOTS.section).filter(x => x && x.slot_id && x.slot_id === row.slot_id);
              if (mine.length && !window.confirm(`This row's ${mine.length} course${mine.length === 1 ? "" : "s"} in the annexure go too. Go on?`)) {
                row[c.name] = was;
                input.value = was;
                return;
              }
              const all = rows(SLOTS.section);
              mine.forEach(x => all.splice(all.indexOf(x), 1));
              if (SLOT_NAME.test(tidy(row.course_title))) row.course_title = "";
              delete row.slot_id;
              syncSlots();
            }
            if (!isChoice(row)) choiceMoveIn(row);
            syncChoice();
            touch();
            slotRedraw();
            setTimeout(() => choicePopup(row), 50);
            return;
          }
          if (c.name === "nep_category" && SLOTS && wasSlot !== isSlot(row)) {
            if (wasSlot) {
              // no longer a slot: its courses go, after asking
              const mine = rows(SLOTS.section).filter(x => x && x.slot_id && x.slot_id === row.slot_id);
              if (mine.length && !window.confirm(`This row's ${mine.length} course${mine.length === 1 ? "" : "s"} in the annexure go too. Go on?`)) {
                row[c.name] = SLOTS.category;
                input.value = SLOTS.category;
                return;
              }
              const all = rows(SLOTS.section);
              for (let k = all.length - 1; k >= 0; k--) if (all[k] && all[k].slot_id === row.slot_id) all.splice(k, 1);
              if (SLOT_NAME.test(String(row.course_title || "").trim())) row.course_title = "";
              delete row.slot_id;
            } else {
              slotList();
              if (!String(row.course_code || "").trim()) row.course_title = slotLabel(row);
            }
            syncSlots();
            touch();
            slotRedraw();
            // a new slot: its pop-up opens at once
            if (isSlot(row)) setTimeout(() => slotPopup(row), 50);
            return;
          }
          if (c.name === "nep_category" && LANG_OK && wasLang !== isLang(row)) {
            // the row changes shape: one code and title, or a list of languages
            const now = drawRow(row, rows(section.key).indexOf(row), shown, g);
            links = links.filter(L => L.row !== row || now.contains(L.holder));
            tr.replaceWith(now);
            renumber();
            touch();
            showTotals();
            const sel = now.querySelector('[data-field="nep_category"] select');
            if (sel) sel.focus();
            return;
          }
          if (DERIVED[c.name]) markManual(row, c.name, cells);
          derive(RULES, row, cells);
          if (LAW || c.name === "course_type") {
            if (settle(row) && cells.credits) cells.credits.value = row.credits ?? "";
            calcs.forEach(f => f());
          }
          touch();
          showTotals();
        });
        cells[c.name] = input;
        if (c.sums_with) {
          // checked once the pair is left: typing CA, then ESE, says nothing in between
          input.addEventListener("change", () => { pairTouched.add(row); checkPair(row, cells, null); });
          input.addEventListener("focusout", () => setTimeout(() => {
            const now = document.activeElement;
            if (now === cells[c.name] || now === cells[c.sums_with] || !pairTouched.has(row)) return;
            pairTouched.delete(row);
            checkPair(row, cells, input);
          }, 0));
        }
        if (DERIVED[c.name]) {
          if ((row._auto || []).includes(c.name)) input.classList.add("is-auto");
          hintOn(holder, pop => derivedHint(pop, DERIVED[c.name], row, cells, RULES, showTotals));
        }
        if (c.type === "integer" && !c.choices) {
          // two digits wide, growing with what is typed
          input.classList.add("num-cell");
          fitNum(input);
          input.addEventListener("input", () => fitNum(input));
        } else if (c.width) input.style.minWidth = c.width;
        if (c.fixed_value != null) {
          input.readOnly = true;
          input.classList.add("is-fixed");
          input.title = `Every course is out of ${c.fixed_value}`;
        }
        if (c.type === "readonly" || (synced && LOCKED_COLS.includes(c.name))) {
          input.readOnly = true;
        }
        holder.appendChild(input);
        if (c.name === "course_title" && CHOICE && section.key === CHOICE.from && choiceCat(row) && !CTX.readonly) {
          // typed on the row before the pop-ups: it stays, and can be moved
          const mv = el("button", "btn btn-ghost btn-sm slot-open choice-move", "Move into pop-up →");
          mv.type = "button";
          mv.title = "Keep this course and add more beside it, in a pop-up";
          mv.addEventListener("click", () => { choiceMoveIn(row); touch(); slotRedraw(); setTimeout(() => choicePopup(row), 50); });
          holder.appendChild(mv);
        }
        attachLiveCheck(input, c, holder);
        td.appendChild(holder);
        tr.appendChild(td);
      });

      if (!fixed && !CTX.readonly) {
        const td = el("td", "rt-del");
        const b = el("button", null, "×");
        b.type = "button";
        b.title = "Remove this row";
        b.setAttribute("aria-label", `Remove row ${shown}`);
        b.addEventListener("click", () => {
          const data = rows(section.key);
          if (data.length <= (section.min_rows || 0)) {
            rowNote.textContent =
              `This table has to keep at least ${section.min_rows} row` +
              `${section.min_rows === 1 ? "" : "s"}.`;
            return;
          }
          const at = data.indexOf(row);
          if (at < 0) return;
          if (popup) {
            const n = choiceCourses(row).length;
            if (n && !window.confirm(`Remove ${choiceLabel(row)}? Its ${n} course${n === 1 ? "" : "s"} go too.`)) return;
            data.splice(at, 1);
            choiceDrop(row.slot_id, row);
            syncChoice();
            touch();
            slotRedraw();                       // the rows after it are numbered again
            return;
          }
          data.splice(at, 1);
          rowNote.textContent = "";
          // only this row goes; the rest stay as they are, renumbered
          const near = [tr.nextElementSibling, tr.previousElementSibling].find(x => x && x._row);
          const after = tr.nextElementSibling;
          tr.remove();
          links = links.filter(L => L.row !== row);
          renumber();
          rowsChanged();
          touch();
          // The row under the caret is gone — put focus somewhere sensible.
          const target = (near || after || foot).querySelector("input, select, textarea, button");
          if (target) target.focus({ preventScroll: true });
        });
        td.appendChild(b);
        tr.appendChild(td);
      }
      // L, T, P, E: once the number cannot grow (a 2 in L, a 5 in P, or two
      // digits), the cursor goes on to the next box, and from E to Credits
      if (!CTX.readonly) {
        const HOP = ["l", "t", "p", "e", "credits"];
        HOP.slice(0, 4).forEach((name, k) => {
          const box = cells[name];
          const col = section.columns.find(c => c.name === name);
          if (!box || box.tagName !== "INPUT" || !col) return;
          const max = Number(col.max) || 9;
          box.addEventListener("input", e => {
            if (e.inputType && !e.inputType.startsWith("insert")) return;    // deleting stays put
            const v = box.value.trim();
            // 0, or a digit no second one could follow (3 in L, which stops at 10), or two digits
            if (!/^\d+$/.test(v) || (v.length < 2 && v !== "0" && Number(v) * 10 <= max)) return;
            const next = HOP.slice(k + 1).map(n => cells[n]).find(x => x && !x.readOnly && !x.disabled);
            if (next) { next.focus(); if (next.select) next.select(); }
          });
        });
      }
      if (!CTX.readonly && derive(RULES, row, cells)) { calcs.forEach(f => f()); touch(); }
      checkPair(row, cells, null);                  // marked, without the pop-up, as the page opens
      return tr;
    }
    draw();
  }

  // Semesters 7–8 courses marked for all semesters are listed under Honours
  // and again under Honours with Research (a research project only there),
  // so every total stays as it was. True when anything moved.
  function splitHonours(data) {
    const out = [];
    let moved = false;
    data.forEach(r => {
      const t = r && (r.track || "All semesters");
      if (r && num(r.semester) > 6 && t === "All semesters") {
        moved = true;
        if (r.nep_category !== "Research Project / Dissertation") out.push(Object.assign({}, r, { track: "Honours" }));
        out.push(Object.assign({}, r, { track: "Honours with Research" }));
      } else out.push(r);
    });
    if (moved) data.splice(0, data.length, ...out);
    return moved;
  }

  // ------------------------------------------------------------ row cards
  /* Programme Information, one programme at a time. Every programme sits
     in a strip of chips at the top — code, name and how complete it is —
     and the one clicked opens below in a framed card (navy for UG, orange
     for PG) with two tabs: its details, and its vision, mission and
     outcomes. Outcomes can be copied from another programme or handed to
     all of them at once. */

  function renderRowCards(section, host) {
    const synced = !!(section.synced_from && CTX.synced);
    const LOCKED_COLS = ["programme_code", "programme_name"];
    const RULES = derivedRules(section);
    const DERIVED = Object.fromEntries(RULES.map(r => [r.field, r]));
    const data = rows(section.key);
    const cols = section.columns.filter(c => !c.auto_index);
    // what a card is: a programme by default, or whatever the section says
    const CARD = Object.assign({ code: "programme_code", name: "programme_name",
                                 noun: "programme" }, section.card || {});
    const K = CARD.code, N = CARD.name, NOUN = CARD.noun;
    const TABS = section.tabs || [{ key: "details", label: "Details" }];
    const tabOf = c => c.tab || TABS[0].key;
    const OUT = cols.filter(c => tabOf(c) === "outcomes");
    const colourOf = r => /^PG/.test(r.degree_level || "") ? "orange" : "navy";
    const blank = v => v === undefined || v === null || String(v).trim() === "";
    const isBlankRow = r => cols.every(c => blank(r[c.name]) || c.type === "checkbox");
    const hasOutcomes = r => OUT.some(c => !blank(r[c.name]));
    let sel = 0;
    let tab = (section.tabs || [{ key: "details" }])[0].key;

    // Vision and mission used to be one block for the whole department. A
    // draft that still has it hands it to every programme that has none.
    if (state.vision && typeof state.vision === "object" && !CTX.readonly) {
      data.forEach(r => OUT.forEach(c => {
        if (blank(r[c.name]) && !blank(state.vision[c.name])) r[c.name] = state.vision[c.name];
      }));
    }

    const wrap = el("div", "rc-wrap");
    host.appendChild(wrap);

    if (synced) {
      const note = el("div", "sync-note");
      note.appendChild(el("span", null,
        "These programmes come from Department Information. To change which are offered, "));
      const a = el("a", null, "change the list there");
      a.href = CTX.urls.dept_info;
      note.appendChild(a);
      note.appendChild(el("span", null, "."));
      wrap.appendChild(note);
    }

    // --- the strip of every programme
    const strip = el("div", "rc-strip");
    const stripHead = el("div", "rc-strip-head");
    const stripCount = el("span", "rc-strip-count");
    stripHead.appendChild(stripCount);
    let fillBtn = null;
    if (!CTX.readonly && !synced && (CTX.fill || []).length) {
      fillBtn = el("button", "rc-fill");
      fillBtn.type = "button";
      fillBtn.addEventListener("click", fillAll);
      stripHead.appendChild(fillBtn);
    }
    strip.appendChild(stripHead);
    const chips = el("div", "rc-chips");
    chips.setAttribute("role", "tablist");
    chips.setAttribute("aria-label", "Programmes");
    strip.appendChild(chips);
    wrap.appendChild(strip);

    const note = el("p", "rc-note");
    note.setAttribute("role", "status");
    wrap.appendChild(note);

    const stage = el("div", "rc-stage");
    wrap.appendChild(stage);

    while (data.length < (section.min_rows || 0)) data.push({});

    wrap.showRow = (i, field) => {
      if (!data[i]) return;
      sel = i;
      const c = cols.find(x => x.name === field);
      if (c) tab = tabOf(c);
      draw();
    };

    function say(text) { note.textContent = text; }

    function missing() {
      const have = new Set(data.map(r => String(r[K] || "").trim().toUpperCase()));
      return (CTX.fill || []).filter(p => !have.has(String(p[K]).toUpperCase()));
    }

    function fillAll() {
      const add = missing();
      if (!add.length) return;
      for (let k = data.length - 1; k >= 0; k--) if (isBlankRow(data[k])) data.splice(k, 1);
      const first = data.length;
      add.forEach(p => data.push(Object.assign({}, p)));
      sel = first;
      tab = TABS[0].key;
      draw();
      touch();
      say(`Added ${add.length} ${NOUN}${add.length === 1 ? "" : "s"}. Click each one to fill it in.`);
    }

    // The part of a name that tells programmes apart: most share their first
    // words ("Bachelor of Technology (Computer Science and Engineering) with
    // specialisation in …"), so a chip shows what follows the last "in".
    function shortName(n) {
      let t = String(n || "").replace(/\s+/g, " ").trim();
      const spec = t.match(/speciali[sz]ation in\s+(.+)$/i);
      if (spec) return spec[1];
      // drop the degree ("Bachelor of Technology", "Master of Commerce (Honours …)")
      t = t.replace(/^(Bachelor|Master|Doctor|Post ?Graduate Diploma|PG Diploma|Diploma)\s+of\s+[A-Za-z ]+?(?=\s*\(|\s+in\s|$)/i, "")
           .replace(/\(Honours[^)]*\)/i, "")
           .replace(/^\s*in\s+/i, "")
           .replace(/[()<>]/g, " ").replace(/\s+/g, " ").trim();
      return t || String(n || "");
    }

    function removeAt(i) {
      const r = data[i];
      if (data.length <= (section.min_rows || 0)) {
        say(`Keep at least ${section.min_rows} ${NOUN}${section.min_rows === 1 ? "" : "s"}.`);
        return;
      }
      if (!isBlankRow(r) &&
          !window.confirm(`Remove ${r[K] || "this " + NOUN} and everything ` +
                          "filled in for it?")) return;
      data.splice(i, 1);
      if (sel > i || sel >= data.length) sel = Math.max(0, sel - 1);
      draw();
      touch();
      say(`${r[K] || "The " + NOUN} removed.`);
      chips.querySelector(".rc-chip.is-sel .rc-chip-open")?.focus();
    }

    function completeness(r) {
      const req = cols.filter(c => c.required);
      const done = req.filter(c => !blank(r[c.name])).length;
      return done === req.length ? "full" : done ? "part" : "none";
    }

    function drawStrip() {
      chips.textContent = "";
      data.forEach((r, i) => {
        const chip = el("span", `rc-chip is-${completeness(r)}` +
                                (colourOf(r) === "orange" ? " is-pg" : "") +
                                (i === sel ? " is-sel" : ""));
        const b = el("button", "rc-chip-open");
        b.type = "button";
        b.setAttribute("role", "tab");
        b.setAttribute("aria-selected", i === sel ? "true" : "false");
        b.appendChild(el("span", "rc-chip-dot"));
        b.appendChild(el("span", "rc-chip-code", r[K] || `#${i + 1}`));
        b.appendChild(el("span", "rc-chip-name",
          (NOUN === "programme" ? shortName(r[N]) : r[N]) || `New ${NOUN}`));
        b.title = `${r[K] || "No code yet"} — ${r[N] || "no name yet"}`;
        b.addEventListener("click", () => { sel = i; draw(); });
        chip.appendChild(b);
        if (!synced && !CTX.readonly) {
          const x = el("button", "rc-chip-x", "×");
          x.type = "button";
          x.title = `Remove ${r[K] || "this " + NOUN}`;
          x.setAttribute("aria-label", `Remove ${r[K] || NOUN + " " + (i + 1)}`);
          x.addEventListener("click", () => removeAt(i));
          chip.appendChild(x);
        }
        chips.appendChild(chip);
      });
      if (!synced && !CTX.readonly) {
        const add = el("button", "rc-chip rc-chip-add");
        add.type = "button";
        add.innerHTML = ICON.plus;
        add.appendChild(el("span", null, `Add ${NOUN}`));
        add.addEventListener("click", () => {
          data.push(freshRow(section));
          sel = data.length - 1;
          tab = TABS[0].key;
          draw();
          touch();
          stage.querySelector("input:not([readonly]), select")?.focus();
        });
        chips.appendChild(add);
      }
      const full = data.filter(r => completeness(r) === "full").length;
      stripCount.textContent = `${data.length} ${NOUN}${data.length === 1 ? "" : "s"} · ` +
                               `${full} complete`;
      if (fillBtn) {
        const left = missing().length;
        fillBtn.disabled = !left;
        fillBtn.innerHTML = left ? ICON.plus : "";
        fillBtn.appendChild(el("span", null,
          left ? `Fill in all ${NOUN}s (${left})` : `All ${(CTX.fill || []).length} ${NOUN}s are in`));
      }
    }

    function field(row, c, cells, repaint) {
      const holder = el("div", "field" +
        (c.name === N || c.type === "textarea" || c.wide ? " wide" : ""));
      holder.dataset.field = c.name;
      if (c.type === "module_compare") {
        holder.appendChild(revisionTable(c, row, () => { repaint(c.name); touch(); }));
        if (c.help) holder.appendChild(el("span", "help", c.help));
        return holder;
      }
      const id = `rc-${section.key}-${c.name}`;
      if (c.type === "checkbox") {
        const lab = el("label", "check");
        const input = makeInput(c, row[c.name], v => { row[c.name] = v; touch(); });
        input.id = id;
        lab.appendChild(input);
        lab.appendChild(el("span", null, c.label));
        holder.appendChild(lab);
        return holder;
      }
      const lab = el("label", null, c.label);
      lab.setAttribute("for", id);
      if (c.required) {
        const star = el("span", "req", "*");
        star.setAttribute("aria-hidden", "true");
        lab.appendChild(star);
      }
      holder.appendChild(lab);
      const input = makeInput(c, row[c.name], v => {
        row[c.name] = v;
        if (DERIVED[c.name]) markManual(row, c.name, cells);
        derive(RULES, row, cells);
        repaint(c.name);
        touch();
      });
      input.id = id;
      if (c.type === "readonly" || (synced && LOCKED_COLS.includes(c.name))) input.readOnly = true;
      cells[c.name] = input;
      holder.appendChild(input);
      if (c.help) holder.appendChild(el("span", "help", c.help));
      if (DERIVED[c.name]) {
        if ((row._auto || []).includes(c.name)) input.classList.add("is-auto");
        hintOn(holder, pop => derivedHint(pop, DERIVED[c.name], row, cells, RULES,
                                          () => repaint(c.name)));
      }
      attachLiveCheck(input, c, holder);
      return holder;
    }

    // outcomes: take them from another programme, or give these to all
    function outcomeTools(row, i) {
      if (data.length < 2) return null;
      const box = el("div", "rc-copy");
      box.appendChild(el("span", "rc-copy-label", "Same as another programme?"));
      const pick = el("select", "rc-copy-pick");
      pick.setAttribute("aria-label", "Programme to copy from");
      // listed fresh each time, since any programme may have gained some
      const refill = () => {
        const keep = pick.value;
        pick.textContent = "";
        const others = data.map((r, k) => [r, k]).filter(([r, k]) => k !== i && hasOutcomes(r));
        if (!others.length) pick.appendChild(new Option("No other programme has any yet", ""));
        others.forEach(([r, k]) => pick.appendChild(
          new Option(`${r.programme_code || "#" + (k + 1)} — ${r.programme_name || ""}`, k)));
        if ([...pick.options].some(o => o.value === keep)) pick.value = keep;
      };
      refill();
      pick.addEventListener("focus", refill);
      pick.addEventListener("mousedown", refill);
      const go = el("button", "btn btn-ghost btn-sm", "Copy");
      go.type = "button";
      go.addEventListener("click", () => {
        refill();
        if (pick.value === "") { say("No other programme has a vision or mission to copy yet."); return; }
        const src = data[+pick.value];
        if (hasOutcomes(row) &&
            !window.confirm("Replace this programme's vision, mission and outcomes?")) return;
        OUT.forEach(c => { row[c.name] = src[c.name] ?? ""; });
        draw();
        touch();
        say(`Copied from ${src.programme_code || "the other programme"}. Change anything that differs.`);
      });
      const all = el("button", "btn btn-ghost btn-sm", "Use for all programmes");
      all.type = "button";
      all.title = "Copy these to every programme that has none of its own yet";
      all.addEventListener("click", () => {
        if (!hasOutcomes(row)) { say("Fill in this programme's vision and mission first."); return; }
        let given = 0, kept = 0;
        data.forEach((r, k) => {
          if (k === i) return;
          if (hasOutcomes(r)) { kept++; return; }
          OUT.forEach(c => { r[c.name] = row[c.name] ?? ""; });
          given++;
        });
        drawStrip();
        touch();
        say(`Copied to ${given} programme${given === 1 ? "" : "s"}` +
            (kept ? `; ${kept} already had their own and were left as they were.` : "."));
      });
      box.appendChild(pick);
      box.appendChild(go);
      box.appendChild(all);
      return box;
    }

    function drawCard() {
      stage.textContent = "";
      if (!data.length) {
        stage.appendChild(el("p", "pl-empty",
          fillBtn ? `No ${NOUN}s yet. Use “Fill in all ${NOUN}s” or “Add ${NOUN}” above.` : `No ${NOUN}s yet. Use “Add ${NOUN}” above.`));
        return;
      }
      sel = Math.min(sel, data.length - 1);
      const i = sel;
      const row = data[i];
      const card = el("div", `frame frame-${colourOf(row)} rc-card`);
      card.dataset.row = i;
      const tabLabel = el("span", "frame-tab");
      const title = el("div", "rc-title");
      const repaint = name => {
        const orange = colourOf(row) === "orange";
        card.classList.toggle("frame-orange", orange);
        card.classList.toggle("frame-navy", !orange);
        tabLabel.textContent = `${String(i + 1).padStart(2, "0")} · ` + (row[K] || `New ${NOUN}`);
        title.textContent = row[N] || `${NOUN[0].toUpperCase() + NOUN.slice(1)} name not given yet`;
        title.classList.toggle("is-empty", !row[N]);
        if (!name || [K, N, "degree_level"].includes(name) ||
            cols.some(c => c.name === name && c.required)) drawStrip();
      };
      card.appendChild(tabLabel);

      const head = el("div", "rc-head");
      head.appendChild(title);
      card.appendChild(head);

      const tabs = el("div", "rc-tabs");
      tabs.setAttribute("role", "tablist");
      TABS.forEach(t => {
        const b = el("button", "rc-tab", t.label);
        b.type = "button";
        b.setAttribute("role", "tab");
        b.setAttribute("aria-selected", t.key === tab ? "true" : "false");
        b.addEventListener("click", () => { tab = t.key; drawCard(); });
        tabs.appendChild(b);
      });
      // one tab is no choice at all, so it is not shown
      if (TABS.length > 1) card.appendChild(tabs);

      if (tab === "outcomes" && OUT.length && !CTX.readonly) {
        const tools = outcomeTools(row, i);
        if (tools) card.appendChild(tools);
      }

      const grid = el("div", "fields-grid rc-grid" + (tab === "outcomes" ? " is-outcomes" : ""));
      const cells = {};
      // columns drawn inside the revision table are not drawn a second time
      cols.filter(c => tabOf(c) === tab && !c.in_table)
        .forEach(c => grid.appendChild(field(row, c, cells, repaint)));
      section.columns.forEach(c => { if (c.auto_index) row[c.name] = i + 1; });
      card.appendChild(grid);

      // prev / next, so a long list can be walked without scrolling up
      const nav = el("div", "rc-nav");
      if (i > 0) {
        const prev = el("button", "btn btn-ghost btn-sm", "← Previous");
        prev.type = "button";
        prev.addEventListener("click", () => { sel = i - 1; draw(); });
        nav.appendChild(prev);
      }
      const t = TABS.findIndex(x => x.key === tab);
      if (t < TABS.length - 1) {
        const on = el("button", "btn btn-sm", `${TABS[t + 1].label} →`);
        on.type = "button";
        on.addEventListener("click", () => { tab = TABS[t + 1].key; drawCard(); });
        nav.appendChild(on);
      } else if (i < data.length - 1) {
        const next = el("button", "btn btn-sm", `Next ${NOUN} →`);
        next.type = "button";
        next.addEventListener("click", () => { sel = i + 1; tab = TABS[0].key; draw(); });
        nav.appendChild(next);
      }
      card.appendChild(nav);

      stage.appendChild(card);
      repaint();
      if (!CTX.readonly && derive(RULES, row, cells)) touch();
    }

    function draw() {
      drawStrip();
      drawCard();
    }
    draw();
  }

  // --------------------------------------------------- credit distribution
  /* The template's two generated tables, worked out from the programme
     structure as it is typed: "Classification of Credits" (credits per
     semester in each group) and "Summary" (100% continuous-assessment
     credits against term-end credits, and marks). Semesters 7 and 8 of a
     4-year programme get an Honours block and an Honours with Research
     block, as in the template. */

  // Does a programme-structure row count for this programme's track?
  function rowCounts(r) {
    const t = r.track || "All semesters";
    const mine = (CTX.calc || {}).track;
    if (t === "Honours") return mine === "honours";
    if (t === "Honours with Research") return mine === "research";
    return true;
  }

  // a PG programme fills the PG Course Matrix (STAGE.level is "PG")
  const IS_PG = STAGE.level === "PG";
  // a "No UGC" department (Admin › Rules & UGC): one flow, semesters 1 to 8,
  // no Honours blocks and no UGC Table 2 — the tables total what is entered
  const FLOW = !!STAGE.flow;
  const ONE_LIST = IS_PG || FLOW;
  const freshRow = section => (IS_PG && !LAW && section && section.key === "semester_structure")
    ? { cia: 60, ese: 40, total_marks: 100 } : {};
  // the columns of the template's "Classification of Credits" table
  const DIST_GROUPS = LAW ? LAW.columns : IS_PG ? [
    // the PG Course Matrix's own categories (its Mandatory Non-Credit
    // column counts courses, after these)
    ["Generic Core", "Generic Core"],
    ["Specialisation Core", "Specialisation Core"],
    ["Specialisation Elective", "Specialisation Elective"],
    ["Open Elective", "Open Elective"],
    ["Research / Thesis / Project / Patent", "RESEARCH / THESIS / PROJECT / PATENT"],
  ] : FLOW ? [
    // a No UGC department: its own categories (CC, PCC, BSC … as the
    // schools' course matrices use them); the language course counts in AEC
    ["Major (Core)", "CC"],
    ["Programme Core Course (PCC)", "PCC"],
    ["Basic Science Course (BSC)", "BSC"],
    ["Engineering Science Course (ESC)", "ESC"],
    ["Humanities, Social Sciences and Management Course (HSMC)", "HSMC"],
    ["Discipline Specific Elective (DSE)", "DSE"],
    ["Programme Elective Course (PEC)", "PEC"],
    ["Multidisciplinary", "OE"],
    ["Open Elective Course (OEC)", "OEC"],
    ["Generic Elective Course (GEC)", "GEC"],
    ["Ability Enhancement Courses (AEC)", "AEC"],
    ["Skill Enhancement Courses (SEC)", "SEC"],
    ["Value Added Courses (VAC)", "VAC"],
    ["Summer Internship", "Internship / INT"],
    ["Project (PROJ)", "Project / PROJ"],
    ["Research Project / Dissertation", "Dissertation / Project"],
  ] : [
    ["Major (Core)", "Major"],
    ["Minor Stream", "Minor"],
    ["Multidisciplinary", "Multi-Disciplinary / OE"],
    ["Ability Enhancement Courses (AEC)", "Ability Enhancement / AEC"],
    ["Skill Enhancement Courses (SEC)", "Skill Enhancement / SEC"],
    ["Value Added Courses (VAC)", "Common Value Added / VAC"],
    ["Summer Internship", "Summer Internship / INTERNSHIP"],
    ["Research Project / Dissertation", "Research Project / Dissertation / PROJECT"],
  ];
  // a discipline elective sits in the Major column, as UGC Table 2 counts it
  const inGroup = (r, cat) => r.nep_category === cat ||
    (!FLOW && cat === "Major (Core)" && r.nep_category === "Discipline Specific Elective (DSE)") ||
    (cat === "Skill Enhancement Courses (SEC)" && r.nep_category === "SEC (TD/PCL)") ||
    (cat === "Ability Enhancement Courses (AEC)" && r.nep_category === AEC_LANGUAGE);
  const NC_COURSE = "Mandatory Non-Credit Course";
  const NC_AUDIT = "Mandatory Non-Credit Audit Course";
  const PG_NC = "Mandatory Non-Credit";

  /* UG credit totals by programme type: semesters 1–6 are the 3-year
     degree; 4-year Honours adds its own semesters 7–8, and Honours with
     Research its own (a semester 7–8 course not marked for either counts in
     both, a research project only with research). */
  const DEGREE = () => String((state.details || {}).degree_level || "");
  const TRACKED = r => r.track === "Honours" || r.track === "Honours with Research";
  function typeTotals(all) {
    // one flow (PG, or a "No UGC" department): every semester in one list
    const upto6 = ONE_LIST ? all.slice() : all.filter(r => num(r.semester) <= 6 && !TRACKED(r));
    const researchOnly = r => r.track === "Honours with Research" ||
      (num(r.semester) > 6 && !TRACKED(r) && r.nep_category === "Research Project / Dissertation");
    const honoursOnly = r => r.track === "Honours";
    const honLater = all.filter(r => !upto6.includes(r) && !researchOnly(r));
    const resLater = all.filter(r => !upto6.includes(r) && !honoursOnly(r));
    return { upto6, honLater, resLater,
             fourYear: !ONE_LIST && (honLater.length + resLater.length > 0 || (DEGREE() && DEGREE() !== "UG - 3 Year")),
             honours: upto6.concat(honLater), research: upto6.concat(resLater) };
  }

  function renderCreditDistribution(section, host) {
    const box = el("div", "cd-box");
    host.appendChild(box);
    // the template puts the classification before the programme structure and
    // the summary after it; one section can show either, or both
    const SHOW = section.show || "all";
    const wants = k => SHOW === "all" || SHOW === k;

    function paint() {
      box.textContent = "";
      const all = (Array.isArray(state.semester_structure) ? state.semester_structure : [])
        .filter(r => num(r.semester) !== null);
      if (!all.length) {
        // the section's own line already says the table fills itself; no second bar
        if (SHOW !== "classification") box.appendChild(autoNote(el("p", "pl-empty",
          "The Credit table will be automatically populated based on the courses added to the programme structure above.")));
        return;
      }
      const sems = rows => Array.from(new Set(rows.map(r => num(r.semester)))).sort((a, b) => a - b);

      const sumBy = (rows, fn) => rows.reduce((a, r) => a + (fn(r) || 0), 0);
      // a No UGC programme: a column for each category it uses, not all sixteen
      const COLS = FLOW || LAW ? (DIST_GROUPS.filter(([cat]) => all.some(r => inGroup(r, cat))).length
        ? DIST_GROUPS.filter(([cat]) => all.some(r => inGroup(r, cat))) : DIST_GROUPS.slice(0, 1)) : DIST_GROUPS;
      const nc = LAW ? rows => rows.filter(r => r.nep_category === LAW.no_credit).length || ""
        : rows => rows.filter(r => r.nep_category === NC_COURSE || r.nep_category === PG_NC ||
        (num(r.credits) === 0 && r.nep_category !== NC_AUDIT)).length || "";
      const audit = rows => rows.filter(r => r.nep_category === NC_AUDIT).length || "";
      // the PG Course Matrix: Mandatory Non-Credit (a count) before TOTAL CREDITS,
      // and no separate non-credit and audit columns

      // --- classification of credits (a PG programme's too: the same columns, its own semesters)
      if (wants("classification")) {
      if (LAW && LAW.ug) box.appendChild(lawSummary(all, COLS, sems(all)));
      else {
      const t1 = el("table", "cd-table" + (LAW ? " is-law" : ""));
      const h = el("tr");
      (IS_PG || LAW ? ["Semester", ...COLS.map(g => g[1]), LAW ? "No Credit courses" : "Mandatory Non-Credit", "TOTAL CREDITS"]
        : ["Semester", ...COLS.map(g => g[1]), "Total Credits",
           "No. of Mandatory Non-Credit Course/s", "No. of Mandatory Non-Credit Audit Course"])
        .forEach(x => h.appendChild(el("th", x === "Semester" ? null : "num", x)));
      const thead = el("thead");
      thead.appendChild(h);
      t1.appendChild(thead);
      const b1 = el("tbody");
      const semRow = (sem, from) => {
        const rows = from.filter(r => num(r.semester) === sem);
        const tr = el("tr");
        tr.appendChild(el("td", null, String(sem)));
        COLS.forEach(([cat]) => tr.appendChild(el("td", "num",
          fmt(sumBy(rows.filter(r => inGroup(r, cat)), r => num(r.credits))))));
        if (IS_PG || LAW) tr.appendChild(el("td", "num", String(nc(rows))));
        tr.appendChild(el("td", "num cd-strong", fmt(sumBy(rows, r => num(r.credits)))));
        if (!IS_PG && !LAW) {
          tr.appendChild(el("td", "num", String(nc(rows))));
          tr.appendChild(el("td", "num", String(audit(rows))));
        }
        b1.appendChild(tr);
      };
      // a total checked against UGC Table 2 as the Office set it: red when it
      // is below the minimum, above the maximum, or there when it does not apply
      const UGC = (CTX.calc || {}).ugc_table;
      const ugcMark = (td, got, deg, key) => {
        if (ONE_LIST || !UGC || !deg) return;
        const track = (UGC.tracks || {})[deg];
        if (!track) return;
        let lo, hi, applies = true, what;
        if (key === "total") {
          lo = (UGC.totals || {})[track]; hi = null; what = "Total credits";
        } else {
          const row = (UGC.rows || []).find(x => x.key === key);
          if (!row) return;
          const spec = row[track] || {};
          applies = !!spec.applicable && !(key === "research" && deg === UGC.honours_no_research);
          lo = spec.min; hi = spec.max; what = row.label;
          // Honours without research: 12 credits in lieu, not a research project
          if (key === "research" && deg === UGC.honours_no_research) return;
        }
        let why = "";
        if (!applies) { if (got) why = `${what} does not apply here (UGC Table 2)`; }
        else if (lo != null && got < lo) why = `${what}: ${fmt(got)} is below the UGC minimum of ${lo}`;
        else if (hi != null && got > hi) why = `${what}: ${fmt(got)} is above the UGC maximum of ${hi}`;
        if (why) {
          td.classList.add("cd-off");
          td.title = why + " (Admin › UGC Table 2 credits)";
        } else if (lo != null && applies) {
          td.classList.add("cd-ok");
          td.title = `${what}: UGC ${hi != null ? lo + "–" + hi : "minimum " + lo} — met`;
        }
      };
      const nepKey = (CTX.calc || {}).nep_to_key || {};
      const totRow = (label, counted, deg) => {
        const tot = el("tr", "total cd-type" + (deg && deg === DEGREE() ? " is-chosen" : ""));
        tot.appendChild(el("td", null, label));
        COLS.forEach(([cat]) => {
          const got = sumBy(counted.filter(r => inGroup(r, cat)), r => num(r.credits));
          const td = el("td", "num", fmt(got));
          ugcMark(td, got, deg, nepKey[cat]);
          tot.appendChild(td);
        });
        const all = sumBy(counted, r => num(r.credits));
        const totTd = el("td", "num", fmt(all));
        ugcMark(totTd, all, deg, "total");
        if (IS_PG || LAW) tot.appendChild(el("td", "num", String(nc(counted))));
        tot.appendChild(totTd);
        if (!IS_PG && !LAW) {
          tot.appendChild(el("td", "num", String(nc(counted))));
          tot.appendChild(el("td", "num", String(audit(counted))));
        }
        b1.appendChild(tot);
      };
      const band = (label, cols) => {
        const tr = el("tr", "cd-band");
        const td = el("td", null, label);
        td.colSpan = cols;
        tr.appendChild(td);
        return tr;
      };
      const T = typeTotals(all);
      const COLS1 = COLS.length + (IS_PG ? 3 : 4);
      sems(T.upto6).forEach(sem => semRow(sem, T.upto6));
      totRow(ONE_LIST ? "TOTAL" : "3-Year UG", T.upto6, ONE_LIST ? null : "UG - 3 Year");
      if (T.fourYear) {
        b1.appendChild(band("Honours", COLS1));
        sems(T.honLater).forEach(sem => semRow(sem, T.honLater));
        totRow("4-Year UG (Honours)", T.honours, "UG - 4 Year (Honours)");
        b1.appendChild(band("Honours with Research", COLS1));
        sems(T.resLater).forEach(sem => semRow(sem, T.resLater));
        totRow("4-Year UG (Honours with Research)", T.research, "UG - 4 Year (Honours with Research)");
      }
      t1.appendChild(b1);
      const w1 = el("div", "rt-wrap");
      w1.appendChild(t1);
      box.appendChild(w1);
      if (t1.querySelector(".cd-off")) {
        box.appendChild(el("p", "cd-off-note",
          "Totals in red are outside the UGC Table 2 credits set by the Office — point at one to see the rule."));
      }
      }
      }
      // Law: one student's credits, by specialisation
      if (LAW && wants("classification")) lawCredits(box, all);
      // the UGC Table 2 check: a button at the top of the Classification of Credits
      if (wants("classification")) ugcCheck(all);
      if (!wants("summary")) return;

      // --- summary
      const t2 = el("table", "cd-table");
      const h2 = el("tr");
      ["Semester", "100% Continuous Assessment credits", "Term End (University) Examination credits",
       "Total credits", "Total marks"].forEach(x => h2.appendChild(el("th", x === "Semester" ? null : "num", x)));
      const th2 = el("thead");
      th2.appendChild(h2);
      t2.appendChild(th2);
      const b2 = el("tbody");
      const caOnly = r => num(r.ese) === 0 && num(r.cia) !== null;
      const line = (label, rows, cls) => {
        const tr = el("tr", cls || "");
        tr.appendChild(el("td", null, label));
        tr.appendChild(el("td", "num", fmt(sumBy(rows.filter(caOnly), r => num(r.credits)))));
        tr.appendChild(el("td", "num", fmt(sumBy(rows.filter(r => !caOnly(r)), r => num(r.credits)))));
        tr.appendChild(el("td", "num", fmt(sumBy(rows, r => num(r.credits)))));
        tr.appendChild(el("td", "num", fmt(sumBy(rows, r => num(r.total_marks)))));
        b2.appendChild(tr);
      };
      const T2 = typeTotals(all);
      const chosen = deg => "total cd-type" + (deg === DEGREE() ? " is-chosen" : "");
      const inSem = (rows, sem) => rows.filter(r => num(r.semester) === sem);
      sems(T2.upto6).forEach(sem => line(String(sem), inSem(T2.upto6, sem)));
      line(ONE_LIST ? "TOTAL" : "3-Year UG", T2.upto6, ONE_LIST ? "total cd-type" : chosen("UG - 3 Year"));
      if (T2.fourYear) {
        const band2 = label => { const tr = el("tr", "cd-band"); const td = el("td", null, label);
                                 td.colSpan = 5; tr.appendChild(td); b2.appendChild(tr); };
        band2("Honours");
        sems(T2.honLater).forEach(sem => line(String(sem), inSem(T2.honLater, sem)));
        line("4-Year UG (Honours)", T2.honours, chosen("UG - 4 Year (Honours)"));
        band2("Honours with Research");
        sems(T2.resLater).forEach(sem => line(String(sem), inSem(T2.resLater, sem)));
        line("4-Year UG (Honours with Research)", T2.research, chosen("UG - 4 Year (Honours with Research)"));
      }
      t2.appendChild(b2);
      const w2 = el("div", "rt-wrap");
      w2.appendChild(t2);
      if (SHOW === "all") box.appendChild(el("h4", "cd-head", "Summary"));
      box.appendChild(w2);
    }

    // --- UGC Table 2, from the same courses (only this programme's track)
    function ugcCheck(all) {
      if (ONE_LIST) return;           // UGC Table 2 is for UG programmes under UGC rules
      const side = document.getElementById("credit-tally");
      if (!CREDIT || !CREDIT.rows || !CREDIT.rows.length) {
        box.appendChild(el("p", "small muted",
          "UGC Table 2 applies to 3-year and 4-year UG programmes only."));
        return;
      }
      const map = (CTX.calc || {}).nep_to_key || {};
      const by = {};
      all.filter(rowCounts).forEach(r => {
        const k = map[r.nep_category];
        if (k) by[k] = (by[k] || 0) + (num(r.credits) || 0);
      });
      const t3 = el("table", "cd-table");
      const h3 = el("tr");
      ["Category", `UGC minimum (${CREDIT.track_label})`, "Your credits", ""].forEach(
        (x, n) => h3.appendChild(el("th", n ? "num" : null, x)));
      const th3 = el("thead");
      th3.appendChild(h3);
      t3.appendChild(th3);
      const b3 = el("tbody");
      let total = 0;
      CREDIT.rows.forEach(r => {
        if (!r.applicable) return;
        const got = by[r.key] || 0;
        total += got;
        const ok = got >= r.min && (r.max === null || r.max === undefined || got <= r.max);
        const tr = el("tr");
        tr.appendChild(el("td", null, r.label));
        tr.appendChild(el("td", "num", r.max ? `${r.min} – ${r.max}` : String(r.min)));
        tr.appendChild(el("td", "num cd-strong", fmt(got)));
        tr.appendChild(el("td", "num " + (ok ? "ok-tick" : "bad-tick"), ok ? "✓" : "✗"));
        b3.appendChild(tr);
      });
      const need = CREDIT.total;
      const tr = el("tr", "total");
      tr.appendChild(el("td", null, "Total"));
      tr.appendChild(el("td", "num", String(need ?? "—")));
      tr.appendChild(el("td", "num", fmt(total)));
      tr.appendChild(el("td", "num " + (need && total < need ? "bad-tick" : "ok-tick"),
                        need && total < need ? "✗" : "✓"));
      b3.appendChild(tr);
      t3.appendChild(b3);
      const w3 = el("div", "rt-wrap");
      w3.appendChild(t3);
      // a button at the top of the Classification of Credits; the check opens as a pop-up
      const bad = !!t3.querySelector(".bad-tick");
      const open = el("button", "btn btn-sm ugc-open" + (bad ? " is-bad" : " is-ok"),
                      "Click here to check against UGC Table 2");
      open.type = "button";
      open.appendChild(el("span", "ugc-open-mark", bad ? " · not met" : " · met"));
      open.addEventListener("click", () => {
        const d = document.createElement("dialog");
        d.className = "query-dialog ugc-dialog";
        d.setAttribute("aria-label", "Check against UGC Table 2");
        const head = el("div", "qd-head");
        head.appendChild(el("h2", "qd-title", "Check against UGC Table 2"));
        const x = el("button", "qd-close", "×");
        x.type = "button";
        x.setAttribute("aria-label", "Close");
        head.appendChild(x);
        const body = el("div", "qd-body");
        body.appendChild(el("p", "qd-note", `The credits in the programme structure against the UGC minimum for ${CREDIT.track_label}.`));
        body.appendChild(w3);
        d.appendChild(head);
        d.appendChild(body);
        document.body.appendChild(d);
        const shut = () => { d.close(); d.remove(); };
        x.addEventListener("click", shut);
        d.addEventListener("click", e => { if (e.target === d) shut(); });
        d.addEventListener("cancel", () => setTimeout(() => d.remove(), 0));
        d.showModal();
      });
      box.insertBefore(open, box.firstChild);

      if (side && need) {
        const short = need - total;
        side.textContent = "";
        side.appendChild(el("span", short > 0 ? "tally-short" : "tally-met",
          short > 0 ? `${fmt(short)} credit${short === 1 ? "" : "s"} short` : "Total requirement met"));
        side.appendChild(el("div", "muted",
          short > 0 ? `${fmt(total)} entered of ${need} required` : `${fmt(total)} credits entered`));
      }
    }

    window.addEventListener("stage:rows", e => {
      if (e.detail === "semester_structure") paint();
    });
    paint();
  }

  // ------------------------------------------------------------------- Law
  /* Law only (app/law.py): the Curriculum as the School of Law's Course
     Matrix has it. What is worked out here — the total marks, each
     specialisation's credits — is worked out the same way there. */

  const lawTxt = v => String(v == null ? "" : v).trim();
  const lawSpecs = () => ((state.details || {}).minor_streams || []).map(lawTxt).filter(Boolean);
  // (no_credit in app/law.py; change both together)
  const lawNoCredit = r => r.nep_category === LAW.no_credit || nonCreditType(r);
  // 0 credits, worked out: they come back from the L-T-P-E when the course carries credits again
  function noCredits(row) {
    if (row.credits === 0) return false;
    row.credits = 0;
    row._auto = [...new Set([...(row._auto || []), "credits"])];
    row._manual = (row._manual || []).filter(n => n !== "credits");
    return true;
  }
  function lawShort(name) {
    const hit = Object.keys(LAW.short).find(k => k.toLowerCase() === lawTxt(name).toLowerCase());
    if (hit) return LAW.short[hit];
    const w = (lawTxt(name).match(/[\p{L}]+/gu) || []).filter(x => !["and", "of", "the", "in", "for", "law"].includes(x.toLowerCase()));
    return w.slice(0, 3).map(x => x[0]).join("").toUpperCase() || lawTxt(name).slice(0, 3);
  }
  function lawSpec(name) {
    const s = lawTxt(name) ? lawShort(name) : "Common";
    const known = ["Common", "Cl", "IP", "CC", "CA"].includes(s);
    const b = el("span", "law-sp law-sp-" + (known ? s : "own"), s);
    b.title = lawTxt(name) || "Every student";
    return b;
  }
  // Total = CA + ESE (empty when both are); a No Credit course has 0 credits
  function lawSettle(row) {
    const ca = num(row.cia), ese = num(row.ese);
    const total = ca === null && ese === null ? "" : (ca || 0) + (ese || 0);
    let changed = false;
    if ((row.total_marks ?? "") !== total) { row.total_marks = total; changed = true; }
    if (lawNoCredit(row) && noCredits(row)) changed = true;
    return changed;
  }
  function lawCalc(kind, r) {
    if (kind === "total") return el("span", null, r.total_marks === "" || r.total_marks == null ? "–" : String(r.total_marks));
    if (CHOICE && isChoice(r)) {
      const k = choiceCourses(r).length;
      return k ? el("span", "small muted", `${k} course${k === 1 ? "" : "s"}`) : lawSpec("");
    }
    if (!isSlot(r) || !slotFresh(r)) return lawSpec("");
    const n = slotCourses(r).length;
    return el("span", "small muted", n ? `${n} course${n === 1 ? "" : "s"}` : "Optional");
  }
  // over the structure: the specialisations' short names, and the fill button
  function lawTop(host) {
    const bar = el("div", "law-top");
    const key = el("div", "law-key");
    lawSpecs().forEach(n => {
      const x = el("span");
      x.appendChild(lawSpec(n));
      x.appendChild(document.createTextNode(" " + n));
      key.appendChild(x);
    });
    bar.appendChild(key);
    if (LAW.fill && !CTX.readonly) {
      const b = el("button", "btn btn-ghost btn-sm law-fill", `Fill from the ${LAW.fill.name}`);
      b.type = "button";
      b.title = "Puts in the courses of the School of Law's Course Matrix. What you typed stays; the POs and their mapping are yours to fill.";
      b.addEventListener("click", LAW.ug ? lawFillUg : lawFill);
      bar.appendChild(b);
    }
    if (bar.lastChild !== key || key.childNodes.length) host.appendChild(bar);
  }
  // fills only what is empty: a course already entered keeps what is typed in it. The POs and
  // their mapping are the department's to fill (fill_curriculum in app/law.py; change both together)
  function lawFill() {
    const F = LAW.fill, S = rows("semester_structure"), K = rows("minors");
    const blank = v => v === "" || v == null;
    const typed = S.filter(r => lawTxt(r.course_title) || lawTxt(r.course_code) || lawTxt(r.nep_category));
    if (typed.length && !window.confirm(`Your ${typed.length} course row${typed.length === 1 ? " stays" : "s stay"} as typed. Courses of the LL.M. matrix that are not in your list are added, and only empty boxes are filled. Go on?`)) return;
    S.splice(0, S.length, ...typed);
    if (!state.details || typeof state.details !== "object") state.details = {};
    const have = lawSpecs();
    state.details.minor_streams = have.concat(F.specs.filter(x => !have.some(h => h.toLowerCase() === x.toLowerCase())));
    const same = (r, c) => (lawTxt(r.course_code) && lawTxt(r.course_code).toUpperCase() === c.code.toUpperCase()) ||
      lawTxt(r.course_title).toLowerCase() === c.title.toLowerCase();
    let added = 0;
    const put = (r, c) => {
      ["semester", "l", "t", "p", "e", "credits"].forEach(k => { if (blank(r[k])) r[k] = c[k]; });
      if (blank(r.cia) && blank(r.ese)) { r.cia = c.cia; r.ese = c.ese; }
      if (blank(r.nep_category)) r.nep_category = c.category;
    };
    const groups = {};
    F.courses.forEach(c => {
      if (CHOICE && rows(CHOICE.section).some(x => x && same(x, c))) return;      // in an Optional or Honours pop-up
      if (!c.dse) {
        let r = S.find(x => same(x, c));
        if (!r) { r = { course_code: c.code, course_title: c.title }; S.push(r); added++; }
        if (blank(r.course_code)) r.course_code = c.code;
        put(r, c);
        return;
      }
      if (S.some(x => same(x, c))) return;            // entered as a row of its own
      if (!groups[c.dse]) {
        // this DSE's row: the one that has one of its courses, or the same one of that semester
        const nth = new Set(F.courses.filter(x => x.dse && x.semester === c.semester && x.dse < c.dse).map(x => x.dse)).size;
        const inSem = S.filter(x => isSlot(x) && slotFresh(x) && num(x.semester) === c.semester);
        const kin = F.courses.filter(x => x.dse === c.dse);
        let r = S.find(x => isSlot(x) && x.slot_id && K.some(k => k.slot_id === x.slot_id && kin.some(y => same(k, y)))) || inSem[nth];
        if (!r) { r = { nep_category: SLOTS.category }; S.push(r); }
        if (!r.slot_id) r.slot_id = "s" + Math.random().toString(36).slice(2, 10);
        put(r, c);
        groups[c.dse] = r;
      }
      const r = groups[c.dse], kids = K.filter(k => k.slot_id === r.slot_id);
      const k = kids.find(x => same(x, c));
      if (!k && kids.some(x => lawTxt(x.minor_title).toLowerCase() === c.spec.toLowerCase())) return;   // the department's own course
      if (!k) {
        K.push({ minor_title: c.spec, course_code: c.code, course_title: c.title, slot_id: r.slot_id });
        added++;
      }
    });
    S.forEach(lawSettle);
    syncSlots();
    touch();
    slotRedraw();
    if (window.Toast) window.Toast.success(`${added} course${added === 1 ? "" : "s"} of the LL.M. matrix added. Check them; Undo takes them back.`, { title: "Filled" });
  }

  // the same for the B.A. LL.B.: its courses, and those of each Optional and Honours row
  // (fill_curriculum_ug in app/law.py; change both together)
  function lawFillUg() {
    const F = LAW.fill, S = rows("semester_structure"), K = rows(CHOICE.section), M = rows("minors");
    const blank = v => v === "" || v == null;
    const typed = S.filter(r => lawTxt(r.course_title) || lawTxt(r.course_code) || lawTxt(r.nep_category));
    if (typed.length && !window.confirm(`Your ${typed.length} course row${typed.length === 1 ? " stays" : "s stay"} as typed. Courses of the ${F.name} that are not in your list are added, and only empty boxes are filled. Go on?`)) return;
    S.splice(0, S.length, ...typed);
    const same = (r, c) => !!r && ((lawTxt(r.course_code) && lawTxt(r.course_code).toUpperCase() === c.code.toUpperCase()) ||
      (lawTxt(r.course_title).replace(/\s+/g, " ").toLowerCase() === c.title.toLowerCase() &&
        (!c.twice || num(r.semester) === null || num(r.semester) === c.semester)));
    let added = 0;
    const put = (r, c) => {
      ["semester", "l", "t", "p", "e", "credits"].forEach(k => { if (blank(r[k])) r[k] = c[k]; });
      if (blank(r.cia) && blank(r.ese)) { r.cia = c.cia; r.ese = c.ese; }
      if (blank(r.nep_category)) r.nep_category = c.category;
      if (blank(r.course_type)) r.course_type = c.type;
    };
    const groups = {};
    F.courses.forEach(c => {
      if (M.some(x => same(x, c))) return;              // in a pop-up of the older form
      let r = S.find(x => same(x, c));
      if (!c.group) {
        if (K.some(x => same(x, c))) return;
        if (!r) { r = { course_code: c.code, course_title: c.title }; S.push(r); added++; }
        if (blank(r.course_code)) r.course_code = c.code;
        put(r, c);
        return;
      }
      if (r) return;                                    // entered as a row of its own
      if (!groups[c.group]) {
        // this group's row: the one that has one of its courses, or the same one of that semester
        const kin = F.courses.filter(x => x.group === c.group);
        const pops = S.filter(x => x.nep_category === c.category && isChoice(x));
        const nth = new Set(F.courses.filter(x => x.category === c.category && x.semester === c.semester && x.group && x.group < c.group).map(x => x.group)).size;
        let g = pops.find(x => x.slot_id && K.some(k => k && k.slot_id === x.slot_id && kin.some(y => same(k, y)))) ||
          pops.filter(x => num(x.semester) === c.semester)[nth];
        if (!g) { g = { nep_category: c.category }; S.push(g); }
        if (!g.slot_id) g.slot_id = "c" + Math.random().toString(36).slice(2, 10);
        put(g, c);
        groups[c.group] = g;
      }
      const sid = groups[c.group].slot_id;
      if (K.some(x => same(x, c)) || (c.stream && K.some(x => x && x.slot_id === sid && lawTxt(x.stream).toLowerCase() === c.stream.toLowerCase()))) return;
      K.push({ course_code: c.code, course_title: c.title, stream: c.stream, slot_id: sid });
      added++;
    });
    S.forEach(lawSettle);
    syncChoice();
    touch();
    slotRedraw();
    if (window.Toast) window.Toast.success(`${added} course${added === 1 ? "" : "s"} of the ${F.name} added. Check them; Undo takes them back.`, { title: "Filled" });
  }

  // --- the PO mapping: [["PO1", its words]] for each PO described under 1.A
  function lawPos() {
    const v = (state.profile || {}).programme_outcomes;
    const items = Array.isArray(v) ? v.map(x => lawTxt(x && typeof x === "object" ? x.text : x)) : lawTxt(v) ? lawTxt(v).split("\n").map(lawTxt).filter(Boolean) : [];
    return items.map((t, i) => [`PO${i + 1}`, t]).filter(p => p[1]);
  }
  // each course entered, with the row that keeps its mapping
  function lawCourses() {
    const out = [];
    rows("semester_structure").forEach(r => {
      if (!r) return;
      if (isSlot(r) && !lawTxt(r.course_code)) slotCourses(r).filter(c => lawTxt(c.course_title) || lawTxt(c.course_code)).forEach(c => out.push([c, c.minor_title]));
      else if (CHOICE && isChoice(r)) choiceCourses(r).filter(c => lawTxt(c.course_title) || lawTxt(c.course_code)).forEach(c => out.push([c, c.stream || ""]));
      else if (lawTxt(r.course_title) || lawTxt(r.course_code)) out.push([r, ""]);
    });
    return out;
  }
  // a PO taken out: the ones after it move up in every course's mapping
  function lawPoGone(n) {
    rows("semester_structure").concat(rows("minors"), CHOICE ? rows(CHOICE.section) : []).forEach(r => {
      if (!r || !r.po_map) return;
      const now = {};
      Object.keys(r.po_map).forEach(k => {
        const i = Number(k.slice(2));
        if (i !== n) now[`PO${i > n ? i - 1 : i}`] = r.po_map[k];
      });
      r.po_map = now;
    });
  }
  function renderLawPo(section, host) {
    const LV = [["", "·"], ["H", "H"], ["M", "M"], ["L", "L"], ["-", "–"]];
    const box = el("div", "law-po-box");
    host.appendChild(box);
    const paintSel = s => { s.className = "law-lv law-lv-" + (s.value === "-" ? "none" : s.value || "todo"); };
    let seen = null;
    function draw() {
      const pos = lawPos(), list = lawCourses();
      const key = JSON.stringify([pos, list.map(([r, s]) => [r.course_code, r.course_title, s])]);
      if (key === seen) return;
      seen = key;
      box.textContent = "";
      if (!pos.length || !list.length) {
        box.appendChild(el("p", "pl-empty", !pos.length ? "Add the POs under 1.A first; each becomes a column here."
          : "Add the courses in the programme structure first; each becomes a row here."));
        return;
      }
      const left = el("span", "law-po-left");
      const counts = {};
      const count = () => {
        const n = list.filter(([r]) => pos.some(([k]) => !(r.po_map || {})[k])).length;
        left.textContent = n ? `${n} of ${list.length} courses yet to be mapped` : `All ${list.length} courses are mapped`;
        left.classList.toggle("is-ok", !n);
        const rest = box.querySelector(".law-rest");
        if (rest) rest.hidden = !n;
        LV.slice(1).forEach(([v]) => pos.forEach(([k]) => { counts[v + k].textContent = String(list.filter(([r]) => (r.po_map || {})[k] === v).length); }));
      };
      const bar = el("div", "law-top");
      bar.appendChild(left);
      if (!CTX.readonly) {
        const rest = el("button", "btn btn-ghost btn-sm law-rest", "Mark the empty ones –");
        rest.type = "button";
        rest.title = "Every box still empty becomes “–”, no mapping";
        rest.addEventListener("click", () => {
          list.forEach(([r]) => pos.forEach(([k]) => { r.po_map = r.po_map || {}; if (!r.po_map[k]) r.po_map[k] = "-"; }));
          seen = null;
          touch();
        });
        bar.appendChild(rest);
      }
      box.appendChild(bar);
      const t = el("table", "cd-table law-po");
      const hr = el("tr");
      hr.appendChild(el("th", null, "Course"));
      hr.appendChild(el("th", null, "For"));
      pos.forEach(([k, words]) => { const th = el("th", "num", k); th.title = words; hr.appendChild(th); });
      const head = el("thead");
      head.appendChild(hr);
      t.appendChild(head);
      const tb = el("tbody");
      list.forEach(([r, spec]) => {
        const tr = el("tr");
        const c = el("td", "law-po-course");
        c.appendChild(el("strong", null, lawTxt(r.course_code)));
        c.appendChild(document.createTextNode(" " + lawTxt(r.course_title)));
        tr.appendChild(c);
        const f = el("td");
        f.appendChild(lawSpec(spec));
        tr.appendChild(f);
        pos.forEach(([k]) => {
          const td = el("td", "num");
          const s = el("select");
          LV.forEach(([v, n]) => s.appendChild(new Option(n, v)));
          s.value = (r.po_map || {})[k] || "";
          s.disabled = !!CTX.readonly;
          s.setAttribute("aria-label", `${lawTxt(r.course_code) || lawTxt(r.course_title)}, ${k}`);
          paintSel(s);
          s.addEventListener("change", () => {
            r.po_map = Object.assign({}, r.po_map, { [k]: s.value });
            if (!s.value) delete r.po_map[k];
            paintSel(s);
            count();
            touch();
          });
          td.appendChild(s);
          tr.appendChild(td);
        });
        tb.appendChild(tr);
      });
      [["H", "High"], ["M", "Medium"], ["L", "Low"], ["-", "No mapping"]].forEach(([v, name]) => {
        const tr = el("tr", "total");
        const td = el("td", null, name);
        td.colSpan = 2;
        tr.appendChild(td);
        pos.forEach(([k]) => { counts[v + k] = el("td", "num"); tr.appendChild(counts[v + k]); });
        tb.appendChild(tr);
      });
      t.appendChild(tb);
      const w = el("div", "rt-wrap");
      w.appendChild(t);
      box.appendChild(w);
      count();
    }
    draw();
    refreshers.push(draw);
  }

  // an LL.B.'s credits as the Course Matrix's Credit Summary: courses and credits, category by category
  function lawSummary(all, cols, sems) {
    const groups = cols.map(([cat, name]) => [name, r => r.nep_category === cat]);
    if (all.some(r => r.nep_category === LAW.no_credit)) groups.push(["No Credit", r => r.nep_category === LAW.no_credit]);
    groups.push(["Total", () => true]);
    const t = el("table", "cd-table is-law law-sum");
    const head = el("thead"), h1 = el("tr"), h2 = el("tr");
    const s = el("th", null, "Semester");
    s.rowSpan = 2;
    h1.appendChild(s);
    groups.forEach(([name]) => {
      const th = el("th", "num", name);
      th.colSpan = 2;
      h1.appendChild(th);
      h2.appendChild(el("th", "num", "Courses"));
      h2.appendChild(el("th", "num", "Credits"));
    });
    head.appendChild(h1);
    head.appendChild(h2);
    t.appendChild(head);
    const tb = el("tbody");
    const line = (label, list, cls) => {
      const tr = el("tr", cls || "");
      tr.appendChild(el("td", null, String(label)));
      groups.forEach(([name, mine]) => {
        const some = list.filter(mine), strong = name === "Total" ? " cd-strong" : "";
        tr.appendChild(el("td", "num" + strong, String(some.length || "–")));
        tr.appendChild(el("td", "num" + strong, some.length ? fmt(some.reduce((a, r) => a + (num(r.credits) || 0), 0)) : "–"));
      });
      tb.appendChild(tr);
    };
    sems.forEach(n => line(n, all.filter(r => num(r.semester) === n)));
    line("TOTAL", all, "total cd-type");
    t.appendChild(tb);
    const w = el("div", "rt-wrap");
    w.appendChild(t);
    return w;
  }

  function lawCredits(box, all) {
    const names = lawSpecs();
    rows("minors").forEach(c => { const n = lawTxt(c && c.minor_title); if (n && !names.includes(n)) names.push(n); });
    if (!names.length) return;
    const t = el("table", "cd-table is-law");
    const hr = el("tr");
    [["Specialisation", ""], ["Credits", "num"]].forEach(([h, c]) => hr.appendChild(el("th", c, h)));
    const head = el("thead");
    head.appendChild(hr);
    t.appendChild(head);
    const tb = el("tbody");
    names.forEach(n => {
      // the common courses, and each DSE that has a course for it
      const own = all.filter(r => {
        const kids = isSlot(r) && slotFresh(r) ? slotCourses(r) : [];
        return !kids.length || kids.some(k => [n, ""].includes(lawTxt(k.minor_title)));
      });
      const tr = el("tr");
      const td = el("td");
      td.appendChild(lawSpec(n));
      td.appendChild(document.createTextNode(" " + n));
      tr.appendChild(td);
      tr.appendChild(el("td", "num cd-strong", fmt(own.reduce((a, r) => a + (num(r.credits) || 0), 0))));
      tb.appendChild(tr);
    });
    t.appendChild(tb);
    const w = el("div", "rt-wrap law-credits-wrap");
    w.appendChild(t);
    box.appendChild(w);
  }

  // ------------------------------------------------------------ credit matrix

  function renderCreditMatrix(section, host) {
    if (!CREDIT || !CREDIT.rows) {
      host.appendChild(el("p", "small muted",
        "This programme is not a three-year or four-year UG programme, so UGC Table 2 " +
        "does not apply. Enter the credits your regulations require."));
    }
    state[section.key] = state[section.key] || {};
    const data = state[section.key];

    const table = el("table", "credits");
    const thead = el("thead");
    // Built as nodes, not markup: track_label comes from the editable credit
    // rules, so it must never be parsed as HTML.
    const headRow = el("tr");
    [["S. No.", "44px", false],
     ["Broad Category of Course", null, false],
     [`UGC minimum (${CREDIT.track_label || "—"})`, "150px", true],
     ["Your credits", "130px", true]].forEach(([label, width, num]) => {
      const th = el("th", num ? "num" : null, label);
      th.scope = "col";
      if (width) th.style.width = width;
      headRow.appendChild(th);
    });
    const tickHead = el("th", "num");
    tickHead.scope = "col";
    tickHead.style.width = "70px";
    tickHead.appendChild(el("span", "sr-only", "Meets the minimum"));
    headRow.appendChild(tickHead);
    thead.appendChild(headRow);
    table.appendChild(thead);
    const tbody = el("tbody");
    table.appendChild(tbody);

    const totalRow = el("tr", "total");
    const inputs = {};
    const fromEls = {};

    // Which values the form filled from Section C, and which were typed.
    // Kept beside the sections, not in them, so they are never validated.
    function marks(kind) {
      state.__auto = state.__auto || {};
      const k = `${section.key}.${kind}`;
      return (state.__auto[k] = state.__auto[k] || []);
    }
    function mark(key, kind) {
      const other = kind === "auto" ? "manual" : "auto";
      const rest = marks(other).filter(x => x !== key);
      state.__auto[`${section.key}.${other}`] = rest;
      if (!marks(kind).includes(key)) marks(kind).push(key);
      if (inputs[key]) inputs[key].classList.toggle("is-auto", kind === "auto");
    }
    function courseSums() {
      const map = (CTX.calc || {}).nep_to_key || {};
      const out = {};
      (Array.isArray(state.semester_structure) ? state.semester_structure : []).forEach(r => {
        if (!rowCounts(r)) return;
        const key = map[r.nep_category];
        const c = num(r.credits);
        if (key && c !== null) out[key] = (out[key] || 0) + c;
      });
      return out;
    }
    // Section B follows the courses in Section C until the department types
    // its own figure into a category.
    function followCourses() {
      if (CTX.readonly) return;
      const sums = courseSums();
      let changed = false;
      Object.keys(inputs).forEach(key => {
        const s = sums[key];
        fromEls[key].textContent = s !== undefined ? `courses: ${fmt(s)}` : "";
        if (s === undefined) return;
        const ours = marks("auto").includes(key);
        const theirs = marks("manual").includes(key);
        const blank = num(data[key]) === null;
        if (!(ours || (blank && !theirs)) || num(data[key]) === s) return;
        data[key] = s;
        inputs[key].value = fmt(s);
        mark(key, "auto");
        changed = true;
      });
      if (changed) { tally(); touch(); }
    }
    window.addEventListener("stage:rows", e => {
      if (e.detail === "semester_structure") followCourses();
    });

    (CREDIT.rows || []).forEach(r => {
      const tr = el("tr", r.applicable ? "" : "na");
      tr.dataset.field = r.key;
      tr.appendChild(el("td", "num", String(r.sl)));
      tr.appendChild(el("td", null, r.label));

      const range = r.max ? `${pad(r.min)} – ${pad(r.max)}` : (r.applicable ? pad(r.min) : "—");
      const minTd = el("td", "num minmax", range);
      tr.appendChild(minTd);

      const td = el("td", "num");
      if (r.applicable) {
        const input = el("input");
        input.type = "text";
        input.inputMode = "numeric";
        input.value = data[r.key] ?? "";
        input.addEventListener("keypress", e => {
          if (e.key.length === 1 && !/[0-9]/.test(e.key)) { e.preventDefault(); flash(input); }
        });
        input.addEventListener("input", () => {
          data[r.key] = input.value === "" ? null : Number(input.value);
          mark(r.key, "manual");
          tally();
          touch();
        });
        if (CTX.readonly) input.disabled = true;
        if ((state.__auto || {})[`${section.key}.auto`]?.includes(r.key)) {
          input.classList.add("is-auto");
        }
        inputs[r.key] = input;
        td.appendChild(input);
        const from = el("span", "cm-from");
        fromEls[r.key] = from;
        td.appendChild(from);
        hintOn(td, pop => {
          const sums = courseSums();
          const range = r.max ? `${r.min} to ${r.max}` : `at least ${r.min}`;
          hintCard(pop, r.label,
            [`UGC Table 2: ${range} credits.`,
             sums[r.key] !== undefined
               ? `Your courses in Section C add up to ${fmt(sums[r.key])}.`
               : "No course in Section C is in this category yet."],
            sums[r.key] !== undefined ? fmt(sums[r.key]) : null, data[r.key],
            () => {
              data[r.key] = sums[r.key];
              input.value = fmt(sums[r.key]);
              mark(r.key, "auto");
              tally();
              touch();
            });
        });
      } else {
        td.appendChild(el("span", "muted", "Not applicable"));
      }
      tr.appendChild(td);
      tr.appendChild(el("td", "num tick"));
      tbody.appendChild(tr);
    });

    if (CREDIT.needs_in_lieu) {
      const note = inLieuRow("8a", "In lieu of research — courses",
                             `(${CREDIT.in_lieu.courses} required)`, CREDIT.in_lieu.courses);
      const ci = el("input");
      ci.type = "text"; ci.inputMode = "numeric";
      ci.value = data.in_lieu_courses ?? "";
      ci.addEventListener("input", () => { data.in_lieu_courses = Number(ci.value) || null; tally(); touch(); });
      if (CTX.readonly) ci.disabled = true;
      note.children[3].appendChild(ci);
      tbody.appendChild(note);

      const note2 = inLieuRow("8b", "In lieu of research — credits", null, CREDIT.in_lieu.credits);
      const cr = el("input");
      cr.type = "text"; cr.inputMode = "numeric";
      cr.value = data.in_lieu_credits ?? "";
      cr.addEventListener("input", () => { data.in_lieu_credits = Number(cr.value) || null; tally(); touch(); });
      if (CTX.readonly) cr.disabled = true;
      note2.children[3].appendChild(cr);
      tbody.appendChild(note2);
    }

    totalRow.appendChild(el("td"));
    totalRow.appendChild(el("td", null, "Total"));
    totalRow.appendChild(el("td", "num minmax", String(CREDIT.total ?? "—")));
    const totalCell = el("td", "num", "0");
    totalCell.id = "credit-total";
    totalRow.appendChild(totalCell);
    totalRow.appendChild(el("td", "num tick"));
    tbody.appendChild(totalRow);

    // Five columns will not fit a phone, so the table gets the same scrolling
    // box as the repeating tables — and a keyboard user can reach the scroll.
    const wrap = el("div", "rt-wrap");
    wrap.tabIndex = 0;
    wrap.setAttribute("role", "region");
    wrap.setAttribute("aria-label", "UGC Table 2 credit matrix");
    wrap.appendChild(table);
    host.appendChild(wrap);

    if (CREDIT.needs_in_lieu) {
      const p = el("p", "small muted");
      p.style.marginTop = "10px";
      p.textContent = CREDIT.in_lieu.note;
      host.appendChild(p);
    }

    function pad(n) { return String(n).padStart(2, "0"); }

    function inLieuRow(sl, label, hint, minimum) {
      const tr = el("tr");
      tr.appendChild(el("td", "num", sl));
      const labelCell = el("td", null, label);
      if (hint) {
        labelCell.appendChild(document.createTextNode(" "));
        labelCell.appendChild(el("span", "muted small", hint));
      }
      tr.appendChild(labelCell);
      tr.appendChild(el("td", "num minmax", String(minimum)));
      tr.appendChild(el("td", "num"));
      tr.appendChild(el("td", "num tick"));
      return tr;
    }

    function tally() {
      let sum = 0;
      (CREDIT.rows || []).forEach(r => {
        const v = Number(data[r.key]);
        if (!Number.isNaN(v)) sum += v || 0;
        const tr = tbody.querySelector(`tr[data-field="${r.key}"]`);
        if (!tr) return;
        const tick = tr.querySelector(".tick");
        if (!r.applicable || data[r.key] === null || data[r.key] === undefined || data[r.key] === "") {
          tick.textContent = "";
          return;
        }
        const ok = v >= r.min && (r.max === null || r.max === undefined || v <= r.max);
        tick.textContent = ok ? "✓" : "✗";
        tick.className = "num tick " + (ok ? "ok-tick" : "bad-tick");
      });
      if (data.in_lieu_credits) sum += Number(data.in_lieu_credits) || 0;
      data.total = sum;
      const cell = document.getElementById("credit-total");
      if (cell) {
        cell.textContent = String(sum);
        cell.className = "num " + (CREDIT.total && sum < CREDIT.total ? "bad-tick" : "ok-tick");
      }
      const side = document.getElementById("credit-tally");
      if (side && CREDIT.total) {
        const short = CREDIT.total - sum;
        side.textContent = "";
        const head = el("span", short > 0 ? "tally-short" : "tally-met",
                        short > 0
                          ? `${short} credit${short === 1 ? "" : "s"} short`
                          : "Total requirement met");
        side.appendChild(head);
        side.appendChild(el("div", "muted",
          short > 0 ? `${sum} entered of ${CREDIT.total} required`
                    : `${sum} credits entered`));
      }
    }
    tally();
    // the course table may already have rendered above this one
    followCourses();
  }

  // --------------------------------------------------------------- cards
  /* A section the department mostly confirms rather than types: each value
     is a card, and a pencil opens the ordinary fields to change them. */

  const PENCIL = '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">' +
    '<path d="M4 20h4L19 9l-4-4L4 16v4z" fill="none" stroke="currentColor" ' +
    'stroke-width="1.8" stroke-linejoin="round"/><path d="M13.5 6.5l4 4" ' +
    'stroke="currentColor" stroke-width="1.8"/></svg>';

  const LOCK = '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">' +
    '<rect x="5" y="11" width="14" height="9" rx="2" fill="none" stroke="currentColor" stroke-width="1.8"/>' +
    '<path d="M8 11V8a4 4 0 0 1 8 0v3" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>';

  /* The department's identity as a profile card (after Uiverse.io,
     Smit-Prajapati). It is the Office's record, so nothing is edited here.
     At rest a large monogram fills the card with the name on a strip at the
     foot; as the card scrolls into view the strip rises over it and the
     monogram shrinks into a round badge — scrolling drives it, no click. */
  function renderProfileCard(section, block) {
    const v = state[section.key] || {};
    const name = String(v.dept_name || CTX.dept_name || "Department").trim();
    const words = name.replace(/^Department of\s+/i, "").split(/\s+/).filter(w => /^[A-Z]/.test(w) && !/^(and|of|the)$/i.test(w));
    const mono = (words.slice(0, 2).map(w => w[0]).join("") || name[0] || "D").toUpperCase();
    const card = el("div", "pcard");
    card.setAttribute("aria-label", `${name} — department identity`);
    const pic = el("div", "pcard-pic");
    pic.setAttribute("aria-hidden", "true");
    pic.innerHTML =
      '<svg viewBox="0 0 400 240" preserveAspectRatio="xMidYMid slice">' +
      '<defs><pattern id="pcard-dots" width="18" height="18" patternUnits="userSpaceOnUse">' +
      '<circle cx="2" cy="2" r="1.6" fill="#6b7280" opacity=".35"/></pattern></defs>' +
      '<rect width="400" height="240" fill="#f4f5f7"/><rect width="400" height="240" fill="url(#pcard-dots)"/>' +
      '<circle cx="330" cy="40" r="70" fill="#d0d5dd" opacity=".7"/>' +
      '<circle cx="60" cy="210" r="56" fill="#e4e7ec" opacity=".55"/></svg>';
    pic.appendChild(el("span", "pcard-mono", mono));
    card.appendChild(pic);

    const lock = el("span", "pcard-lock");
    lock.innerHTML = LOCK;
    lock.title = "From the Office of Academic Affairs record";
    card.appendChild(lock);

    const bottom = el("div", "pcard-bottom");
    const content = el("div", "pcard-content");
    content.appendChild(el("span", "pcard-name", name));
    const facts = el("dl", "pcard-facts");
    section.fields.filter(f => f.name !== "dept_name").forEach(f => {
      const val = v[f.name];
      const d = el("div", "pcard-fact");
      d.appendChild(el("dt", null, f.label));
      d.appendChild(el("dd", null, val == null || String(val).trim() === "" ? "—" : String(val)));
      facts.appendChild(d);
    });
    content.appendChild(facts);
    bottom.appendChild(content);
    card.appendChild(bottom);
    block.appendChild(card);

    // open while the card is well in view, close as it leaves
    const still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (still || !("IntersectionObserver" in window)) { card.classList.add("is-open"); return; }
    new IntersectionObserver(entries => entries.forEach(e => {
      card.classList.toggle("is-open", e.intersectionRatio >= 0.6);
    }), { threshold: [0, 0.6, 1] }).observe(card);
  }

  function renderCards(section, block) {
    if (section.frozen) return renderProfileCard(section, block);
    state[section.key] = state[section.key] || {};
    const vals = () => state[section.key];

    const grid = el("div", "bento");
    const form = el("div", "bento-form");
    form.hidden = true;
    const fieldsGrid = el("div", "fields-grid");
    section.fields.forEach(f => {
      fieldsGrid.appendChild(fieldBlock(f, vals()[f.name], v => setVal(section.key, f.name, v)));
    });
    form.appendChild(fieldsGrid);
    const done = el("button", "btn btn-ghost btn-sm", "Done");
    done.type = "button";
    form.appendChild(done);

    // one box holding every value, with a single pencil for the lot
    function paint() {
      grid.textContent = "";
      const card = el("div", "bento-card bento-single");
      const list = el("dl", "bento-items");
      section.fields.forEach((f, i) => {
        const v = vals()[f.name];
        const empty = v === undefined || v === null || String(v).trim() === "";
        const item = el("div", "bento-item" + (i === 0 ? " is-wide" : "") +
                               (empty && f.required ? " is-missing" : ""));
        item.appendChild(el("dt", "bento-label", f.label));
        item.appendChild(el("dd", "bento-value" + (empty ? " is-empty" : ""),
                            empty ? (f.required ? "Not given yet" : "—") : String(v)));
        list.appendChild(item);
      });
      card.appendChild(list);
      if (section.frozen) {
        // the Office's record: shown, never edited here
      } else if (!CTX.readonly) {
        const pen = el("button", "bento-edit");
        pen.type = "button";
        pen.innerHTML = PENCIL;
        pen.title = `Edit ${section.title.toLowerCase()}`;
        pen.setAttribute("aria-label", `Edit ${section.title}`);
        pen.addEventListener("click", () => openForm());
        card.appendChild(pen);
      }
      grid.appendChild(card);
      if (window.MagicBento) window.MagicBento.attach(grid);
    }

    function openForm(fieldName) {
      grid.hidden = true;
      form.hidden = false;
      const target = fieldName && form.querySelector(`[data-field="${fieldName}"] input, ` +
        `[data-field="${fieldName}"] select, [data-field="${fieldName}"] textarea`);
      (target || form.querySelector("input:not([readonly]), select"))?.focus();
    }
    form.openForm = openForm;

    done.addEventListener("click", () => {
      form.hidden = true;
      grid.hidden = false;
      paint();
      grid.querySelector(".bento-edit")?.focus();
    });

    block.appendChild(grid);
    block.appendChild(form);
    paint();
  }

  // ------------------------------------------------------- programme list
  /* The department's programmes from the Office of Academic Affairs workbook, in a
     UG tab and a PG tab. Each starts unticked: the department ticks the ones
     it runs (one is enough), and the plus adds one the workbook does not
     have. An unticked programme stays in the list, so a slip is one click to
     undo. */

  const ICON = {
    plus: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
    minus: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M5 12h14" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
    x: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>',
  };

  // an icon and a word: "− Remove", "+ Keep", "+ Add"
  function labelButton(cls, icon, text, label) {
    const b = iconButton(cls + " pl-btn", icon, label || text);
    b.appendChild(el("span", null, text));
    return b;
  }

  function iconButton(cls, icon, label) {
    const b = el("button", cls);
    b.type = "button";
    b.innerHTML = ICON[icon];
    b.title = label;
    b.setAttribute("aria-label", label);
    return b;
  }

  /* Programmes offered: one multi-choice dropdown of the department's
     programmes (UG and PG), and below it the ones chosen. A programme not
     in the list is typed in (MA English, BA, M.Com…) and added; its name and
     UG / PG can be changed afterwards. The rows keep their old shape:
     decision "keep" is chosen, "remove" is not, source "new" was typed in. */
  function renderProgrammeList(section, host) {
    const data = rows(section.key);
    const tabs = section.tabs || [{ key: "all", label: "Programmes", degrees: null }];
    const tabOf = row => (tabs.find(t => t.degrees && t.degrees.includes(row.degree)) ||
                          tabs[0]).key;
    const levels = tabs.map(t => t.key).filter(k => k !== "all");
    const firstDegree = key => ((tabs.find(t => t.key === key) || {}).degrees || [key])[0];
    const label = r => r.programme_name || r.programme_code || "Programme";

    const wrap = el("div", "pd-wrap");
    host.appendChild(wrap);

    // submitted: the list can still change — reopen it to add or remove
    if (CTX.readonly && CTX.key === "dept_info" && !CTX.sealed && CTX.urls.edit_programmes) {
      const re = el("div", "pl-reopen");
      re.appendChild(el("span", null, "Submitted. Need to change the programmes?"));
      const a = el("a", "btn btn-sm", "Change the programmes");
      a.href = CTX.urls.edit_programmes;
      re.appendChild(a);
      wrap.appendChild(re);
    }

    // ---- the dropdown
    const pick = el("div", "pd-pick");
    const toggle = el("button", "pd-toggle");
    toggle.type = "button";
    toggle.setAttribute("aria-haspopup", "true");
    toggle.setAttribute("aria-expanded", "false");
    const toggleText = el("span", "pd-toggle-text");
    toggle.appendChild(toggleText);
    toggle.appendChild(el("span", "pd-caret", "▾"));
    const menu = el("div", "pd-menu");
    menu.hidden = true;
    const search = el("input", "pd-search");
    search.type = "search";
    search.placeholder = "Find a programme";
    search.setAttribute("aria-label", "Find a programme");
    menu.appendChild(search);
    const options = el("div", "pd-options");
    menu.appendChild(options);

    // not in the list: type it in
    const addRow = el("div", "pd-add");
    addRow.appendChild(el("div", "pd-add-h", "Not in the list? Type it in"));
    const addLine = el("div", "pd-add-line");
    const addName = el("input", "pd-add-name");
    addName.type = "text";
    addName.placeholder = "Programme name, e.g. MA English";
    addName.setAttribute("aria-label", "New programme name");
    const addLevel = el("select", "pd-add-level");
    addLevel.setAttribute("aria-label", "UG or PG");
    levels.forEach(k => addLevel.appendChild(new Option(k, k)));
    const addBtn = el("button", "btn btn-sm pd-add-btn", "Add");
    addBtn.type = "button";
    addLine.appendChild(addName);
    if (levels.length > 1) addLine.appendChild(addLevel);
    addLine.appendChild(addBtn);
    addRow.appendChild(addLine);
    menu.appendChild(addRow);

    pick.appendChild(toggle);
    pick.appendChild(menu);
    if (!CTX.readonly) wrap.appendChild(pick);

    // ---- the chosen ones
    const chosenHead = el("div", "pd-chosen-h");
    wrap.appendChild(chosenHead);
    const list = el("ol", "pd-list");
    wrap.appendChild(list);

    const open = on => {
      menu.hidden = !on;
      toggle.setAttribute("aria-expanded", on ? "true" : "false");
      if (on) { drawOptions(); search.focus(); }
    };
    toggle.addEventListener("click", () => open(menu.hidden));
    document.addEventListener("click", e => { if (!pick.contains(e.target)) open(false); });
    pick.addEventListener("keydown", e => { if (e.key === "Escape") { open(false); toggle.focus(); } });
    search.addEventListener("input", drawOptions);
    // typing a level-word picks the level: "MA…" is PG, "BA…" is UG
    addName.addEventListener("input", () => {
      const lv = ProgName.level(ProgName.tidy(addName.value));
      if (lv && levels.includes(lv)) addLevel.value = lv;
    });
    const addTyped = () => {
      const name = ProgName.tidy(addName.value);
      if (!name) { addName.focus(); return; }
      const lvl = levels.length > 1 ? addLevel.value : (levels[0] || "");
      const same = data.find(r => String(r.programme_name || "").trim().toLowerCase() === name.toLowerCase())
        || data.find(r => ProgName.same(r.programme_name, name));
      if (same) {
        same.decision = "keep";
      } else {
        const taken = new Set(data.map(r => String(r.programme_code || "").toUpperCase()));
        data.push({ source: "new", decision: "keep", programme_name: name,
                    programme_code: ProgName.code(name, taken), degree: firstDegree(lvl),
                    year_introduced: String(Math.min(2027, Math.max(2024, new Date().getFullYear()))) });
      }
      addName.value = "";
      draw(); touch();
      addName.focus();
    };
    addBtn.addEventListener("click", addTyped);
    addName.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); addTyped(); } });

    function drawOptions() {
      const q = search.value.trim().toLowerCase();
      options.textContent = "";
      let shown = 0;
      tabs.forEach(t => {
        const words = q.split(/\s+/).filter(Boolean);
        const hay = r => `${r.programme_code} ${r.programme_name} ${ProgName.short(r.programme_name)} ` +
                         ProgName.tidy(String(r.programme_name || "")).toLowerCase();
        const mine = data.map((r, i) => [r, i])
          .filter(([r]) => r.source !== "new" && tabOf(r) === t.key)
          .filter(([r]) => !words.length || words.every(w => hay(r).toLowerCase().includes(w)));
        if (!mine.length) return;
        if (tabs.length > 1) options.appendChild(el("div", "pd-group", t.label));
        mine.forEach(([r]) => {
          shown++;
          const opt = el("label", "pd-opt");
          const box = el("input");
          box.type = "checkbox";
          box.checked = r.decision !== "remove";
          box.addEventListener("change", () => {
            r.decision = box.checked ? "keep" : "remove";
            drawChosen(); touch();
          });
          opt.appendChild(box);
          const txt = el("span", "pd-opt-t");
          const sh = ProgName.short(r.programme_name);
          txt.appendChild(el("span", null, sh || label(r)));
          const meta = [sh && label(r), r.degree, r.year_introduced && `since ${r.year_introduced}`]
            .filter(Boolean).join(" · ");
          if (meta) txt.appendChild(el("small", null, meta));
          opt.appendChild(txt);
          // a pencil: the programme's name, level and year in a pop-up
          const pen = el("button", "pd-edit");
          pen.type = "button";
          pen.innerHTML = PENCIL;
          pen.title = `Edit ${sh || label(r)}`;
          pen.setAttribute("aria-label", `Edit ${sh || label(r)}`);
          pen.addEventListener("click", e => { e.preventDefault(); e.stopPropagation(); editProgramme(r); });
          opt.appendChild(pen);
          options.appendChild(opt);
        });
      });
      if (!shown) options.appendChild(el("div", "pd-none",
        q ? "Nothing matches. Type it in below." : "No programmes on record. Type each one in below."));
    }

    /* The pencil beside a programme in the list: a pop-up with its name, level
      and the year it began; "Save changes" keeps what is shown. */
    function editProgramme(row) {
      const dlg = document.createElement("dialog");
      dlg.className = "query-dialog pd-dialog";
      dlg.setAttribute("aria-label", "Edit programme");
      const head = el("div", "qd-head");
      head.appendChild(el("h2", "qd-title", "Edit programme"));
      const x = el("button", "qd-close", "×");
      x.type = "button";
      x.setAttribute("aria-label", "Close");
      head.appendChild(x);
      const body = el("div", "qd-body");
      const form = el("form", "qd-form");
      form.appendChild(el("p", "qd-note", "Please edit the programme details as per the BoS."));
      const name = el("input");
      name.type = "text"; name.maxLength = 300; name.required = true;
      name.value = row.programme_name || "";
      const wName = el("label", "qd-field"); wName.appendChild(el("span", null, "Programme name")); wName.appendChild(name);
      const level = el("select");
      const degs = Array.from(new Set(tabs.flatMap(t => t.degrees || []).concat(row.degree ? [row.degree] : [])));
      degs.forEach(d => level.appendChild(new Option(d, d)));
      level.value = row.degree || degs[0] || "";
      const wLevel = el("label", "qd-field"); wLevel.appendChild(el("span", null, "Level")); wLevel.appendChild(level);
      const year = el("input");
      year.type = "text"; year.inputMode = "numeric"; year.maxLength = 4; year.placeholder = "e.g. 2020";
      year.value = row.year_introduced || "";
      const wYear = el("label", "qd-field"); wYear.appendChild(el("span", null, "Since (year)")); wYear.appendChild(year);
      const err = el("p", "qd-err"); err.hidden = true;
      const ok = el("button", "btn qd-send", "Save changes");
      ok.type = "submit";
      [wName, wLevel, wYear, err, ok].forEach(n => form.appendChild(n));
      body.appendChild(form);
      dlg.appendChild(head); dlg.appendChild(body);
      document.body.appendChild(dlg);
      const shut = () => { if (dlg.open) dlg.close(); dlg.remove(); };
      x.addEventListener("click", shut);
      dlg.addEventListener("click", e => { if (e.target === dlg) shut(); });
      dlg.addEventListener("cancel", () => setTimeout(() => dlg.remove(), 0));
      form.addEventListener("submit", e => {
        e.preventDefault();
        const nm = name.value.trim(), yr = year.value.trim();
        if (!nm) { err.textContent = "Give the programme a name."; err.hidden = false; return; }
        if (yr && !/^(19|20)\d{2}$/.test(yr)) { err.textContent = "Give the year as four digits, e.g. 2020."; err.hidden = false; return; }
        row.programme_name = nm;
        row.degree = level.value;
        row.year_introduced = yr;
        shut();
        draw(); touch();
      });
      dlg.showModal();
      name.focus();
    }

    function field(row, name, def) {
      const holder = el("div", "pl-in pd-in pl-in-" + name);
      holder.dataset.field = name;
      const i = makeInput(def, row[name], v => {
        row[name] = v; touch();
        if (name === "degree") drawChosen();
      });
      i.setAttribute("aria-label", def.label);
      if (name === "programme_name") {
        // tidied ("ma english" -> "Master of Arts in English"); the code follows the name
        i.addEventListener("change", () => {
          const tidy = ProgName.tidy(i.value);
          if (tidy !== i.value) { i.value = tidy; row.programme_name = tidy; }
          const taken = new Set(data.filter(r => r !== row).map(r => String(r.programme_code || "").toUpperCase()));
          if (tidy && !row._codeByHand) row.programme_code = ProgName.code(tidy, taken);
          touch();
        });
      }
      holder.appendChild(i);
      attachLiveCheck(i, def, holder);
      return holder;
    }

    function drawChosen() {
      const chosen = data.map((r, i) => [r, i]).filter(([r]) => r.decision !== "remove");
      // grouped UG first, then PG
      chosen.sort((a, b) => tabs.findIndex(t => t.key === tabOf(a[0])) - tabs.findIndex(t => t.key === tabOf(b[0])));
      const counts = levels.map(k => `${chosen.filter(([r]) => tabOf(r) === k).length} ${k}`).join(" · ");
      toggleText.textContent = chosen.length
        ? `${chosen.length} programme${chosen.length === 1 ? "" : "s"} chosen — add or change`
        : "Choose your programmes";
      chosenHead.textContent = "";
      chosenHead.appendChild(el("strong", null, `Programmes you run this year: ${chosen.length}`));
      if (chosen.length && counts) chosenHead.appendChild(el("span", "pd-counts", counts));
      list.textContent = "";
      if (!chosen.length) {
        list.appendChild(el("li", "pd-empty", CTX.readonly ? "No programmes chosen."
          : "None chosen yet. Open the list above and tick the programmes you run."));
      }
      chosen.forEach(([row, i], n) => {
        const li = el("li", "pd-row" + (row.source === "new" ? " is-new" : ""));
        li.dataset.row = i;
        li.appendChild(el("span", "pd-num", String(n + 1).padStart(2, "0")));
        const body = el("div", "pd-body");
        if (row.source === "new" && !CTX.readonly) {
          // typed in: name and UG / PG can be changed here
          const degs = (tabs.find(t => t.key === tabOf(row)) || {}).degrees || section.degrees || [];
          const allDegs = tabs.flatMap(t => t.degrees || []);
          body.appendChild(field(row, "programme_name",
            { name: "programme_name", label: "Programme name", type: "text", required: true }));
          body.appendChild(field(row, "degree",
            { name: "degree", label: "Degree", type: "select", required: true,
              options: allDegs.length ? allDegs : degs }));
          // the code is made from the name and kept in the record, not shown
          const code = el("div", "pl-in-programme_code");
          code.dataset.field = "programme_code";
          code.hidden = true;
          body.appendChild(code);
        } else {
          const sh = ProgName.short(row.programme_name);
          const nm = el("span", "pd-name", sh || label(row));
          if (sh) nm.title = label(row);
          body.appendChild(nm);
          const meta = [sh && label(row), row.degree, row.year_introduced && `since ${row.year_introduced}`]
            .filter(Boolean).join(" · ");
          if (meta) body.appendChild(el("span", "pd-meta", meta));
        }
        li.appendChild(body);
        if (!CTX.readonly) {
          const del = iconButton("pd-del", "x", `Remove ${label(row)}`);
          del.addEventListener("click", () => {
            if (row.source === "new") data.splice(i, 1);
            else row.decision = "remove";
            draw(); touch();
          });
          li.appendChild(del);
        }
        list.appendChild(li);
      });
    }

    function draw() {
      drawChosen();
      if (!menu.hidden) drawOptions();
    }

    // every chosen row is on screen; kept for focusIssue
    wrap.showRow = () => draw();
    draw();

    // arriving from Curriculum's "add a new UG / PG programme": open the type-in
    if (CTX.add_level && !CTX.readonly) {
      const want = tabs.find(t => t.key === CTX.add_level) ||
                   tabs.find(t => t.degrees && t.degrees.includes(CTX.add_level));
      if (want && levels.includes(want.key)) addLevel.value = want.key;
      open(true);
      addName.focus();
    }
  }

  // ------------------------------------------------------------- template sheets
  /* A syllabus, laid out as the syllabus template is: one bordered sheet
     per course, with nothing on it but the template's own headings —
     Name of the Program, Course Code, Name of the Course, credits and
     hours, Pedagogy, Course Outcomes, the modules with their hours, Skill
     Development Activities and Books for reference. */
  function renderSheets(section, host) {
    const data = rows(section.key);
    if (!data.length && !CTX.readonly && section.min_rows !== 0) data.push({});
    // where a course's code, title, credits and hours come from: the
    // programme structure — or, on an earlier batch, that batch's own list
    const sourceAll = () => IS_BATCH ? batchCourses() : (CTX.fill || []);
    const sourceOne = code => (IS_BATCH ? sameCourse(batchCourses(), code) : undefined)
      || (CTX.fill || []).find(p => String(p.course_code).toUpperCase() === code);
    const hashCode = location.hash.startsWith("#course-") && !(IS_BATCH && START_VIEW === "revision")
      ? decodeURIComponent(location.hash.slice(8)).toUpperCase() : "";
    // the course the link meant, as this page names it
    const arrived = hashCode ? String((sourceOne(hashCode) || {}).course_code || hashCode).toUpperCase() : "";
    const C = Object.fromEntries(section.columns.map(c => [c.name, c]));

    /* The current batch's Syllabus, course by course: its content, its skill
       mapping, then its revision against its previous version (the latest
       earlier batch's) — changed more or less than 30% — then the next
       course. Submit once every course is done. (Course Revision is built
       from this; it has no page of its own.) */
    const REV = CTX.key === "prog_syllabus";
    // "New course" is no longer an answer (a new course is "Revision: No" in the
    // Programme structure): one saved before is asked again, less or greater than 30%
    if (REV) data.forEach(r => { if (r && r.rev_band === "new") delete r.rev_band; });
    const PREV = CTX.prev_courses || {};
    const NOT_REV = new Set((CTX.not_revised || []).map(x => String(x).toUpperCase()));
    const codeOf = r => String((r && r.course_code) || "").trim().toUpperCase();
    const prevOf = r => PREV[codeOf(r)] || null;
    const modWritten = m => !!(m && String(m.revised || m.title || "").trim());
    const pctOk = v => v !== "" && v != null && !isNaN(Number(v));
    // every course is asked its revision, unless the structure says "Revision: No"
    const askable = r => REV && !NOT_REV.has(codeOf(r));
    // a previous version: from an earlier batch, or typed in by hand
    const hasPrev = r => !!prevOf(r) || (r.modules || []).some(m => m && String(m.previous || "").trim());
    const revisable = r => askable(r) && (hasPrev(r) || ["major", "minor"].includes(r.rev_band));
    // answered: less / greater than 30%, with each module's % of change
    const revDone = r => !askable(r) || (["major", "minor"].includes(r.rev_band) && (r.modules || []).filter(modWritten).every(m => pctOk(m.pct)));
    // what a course's content still needs, as Submit checks it: its COs (each with its Bloom's level),
    // its modules, and its CO-PO-PSO Mapping with the Articulation of each column mapped
    const MAP_NAME = (() => {
      const cols = (CTX.outcome_cols || []).map(([c]) => c);
      return cols.length && !cols.some(c => c.startsWith("PSO")) ? "CO-PO Mapping" : "CO-PO-PSO Mapping";
    })();
    const strong = v => ["1", "2", "3"].includes(String(v ?? "").trim());
    function contentLeft(r) {
      const left = [];
      const cos = Array.isArray(r.co_table) ? r.co_table.filter(c => c && String(c.text || "").trim()) : [];
      if (!String(r.outcomes || "").trim() && !cos.length) left.push("COs");
      else if (!Array.isArray(r.co_table) ||
               cos.some(c => !["1", "2", "3", "4", "5", "6"].includes(String(c.bloom || "")))) left.push("Bloom's levels");
      const mods = r.modules || [];
      if (!mods.length || !mods.every(m => m && String(m.title || "").trim() && String(m.revised || "").trim()))
        left.push("modules");
      const cols = (CTX.outcome_cols || []).map(([c]) => c);
      if (cos.length && cols.length) {
        const rows = (Array.isArray(r.co_po) ? r.co_po : []).slice(0, cos.length).map(m => m && typeof m === "object" ? m : {});
        if (!rows.some(m => cols.some(c => strong(m[c])))) left.push(MAP_NAME);
        else {
          const art = r.articulation && typeof r.articulation === "object" ? r.articulation : {};
          if (cols.some(c => rows.some(m => strong(m[c])) && !String(art[c] ?? "").trim())) left.push("Articulation");
        }
      }
      return left;
    }
    const contentDone = r => !contentLeft(r).length;
    // the skill mapping extracted, checked and acknowledged by the department
    const skillAcked = r => skillMapped(r) && !!r.skills_ack;
    const skillDone = r => !CTX.skills || skillAcked(r);
    // what is left of a course's skill mapping, in words
    const skillLeft = r => skillMapped(r) ? "acknowledge the skill mapping" : "skill mapping";
    const courseDone = r => contentDone(r) && skillDone(r) && revDone(r);
    const realCourses = () => data.filter(r => codeOf(r));
    // "Module 1 title (12 Hrs) — content", as the Course Revision document has it
    const moduleText = m => {
      const head = String((m && m.title) || "").trim(), hrs = String((m && m.hours) ?? "").trim();
      const body = String((m && m.revised) || "").trim();
      return [head + (head && hrs ? ` (${hrs} Hrs)` : ""), body].filter(Boolean).join(" — ");
    };
    // the previous version's text, years and code, where the course has none typed yet
    function fillPrevious(r) {
      const p = prevOf(r);
      if (!r.year_latest && CTX.revision_year) r.year_latest = String(CTX.revision_year);
      if (!p) return;
      (r.modules || []).forEach((m, k) => {
        // only beside a module's content: previous text alone is refused on submit
        if (m && String(m.revised || "").trim() && !String(m.previous || "").trim() && p.modules[k]) m.previous = p.modules[k];
      });
      if (!r.year_previous && p.year) r.year_previous = p.year;
      if (!r.prev_code && p.code) r.prev_code = p.code;
      if (!r.prev_title && p.title) r.prev_title = p.title;
    }
    const PREV_FIELDS = [["year_previous", "Year", "e.g. 2024", 6], ["prev_code", "Course Code", "e.g. 24BCA1C01", 12],
                         ["prev_title", "Course Title", "The course title as the previous batch had it", 0]];
    function prevInput(row, name, label, hint, after) {
      const inp = el("input", "rv-prev-in rv-prev-" + name);
      inp.type = "text";
      inp.value = row[name] ?? "";
      inp.placeholder = hint;
      inp.setAttribute("aria-label", "Previous version: " + label);
      if (name === "year_previous") { inp.inputMode = "numeric"; inp.maxLength = 4; }
      inp.addEventListener("input", () => {
        if (name === "year_previous") inp.value = inp.value.replace(/[^0-9]/g, "");
        if (name === "prev_code") inp.value = inp.value.toUpperCase();
        row[name] = inp.value.trim();
        touch();
        if (after) after();
      });
      if (CTX.readonly) inp.disabled = true;
      return inp;
    }
    const average = r => {
      const v = (r.modules || []).filter(m => modWritten(m) && pctOk(m.pct)).map(m => Number(m.pct));
      return v.length ? Math.round(100 * v.reduce((a, b) => a + b, 0) / v.length) / 100 : null;
    };
    // (objectives as the programme's Objective put them in are not the course's own yet)
    const blank = r => Object.keys(r).filter(k => !k.startsWith("_"))
      .every(k => r[k] === "" || r[k] == null || (k === "objectives" && r[k] === CTX.programme_objectives)
        || (Array.isArray(r[k]) && !r[k].some(m => m && (m.title || m.revised || m.hours || m.text))));

    const top = el("div", "sheet-bar");
    const note = el("span", "sheet-note");
    note.setAttribute("role", "status");
    host.appendChild(top);
    const list = el("div", "sheets");
    host.appendChild(list);

    // arriving from the programme structure for a course not here yet: add it
    if (!CTX.readonly && arrived) {
      const want = arrived;
      const have = new Set(data.map(r => String(r.course_code || "").trim().toUpperCase()));
      const src = sourceOne(hashCode);
      if (want && src && !have.has(want)) {
        for (let k = data.length - 1; k >= 0; k--) if (blank(data[k])) data.splice(k, 1);
        data.push(Object.assign({}, src));
        setTimeout(() => { touch(); note.textContent = `Added ${src.course_code} — fill in its syllabus below.`; }, 0);
      }
    }

    if (!CTX.readonly && (IS_BATCH || (CTX.fill || []).length)) {
      const fb = el("button", "btn btn-ghost btn-sm",
        IS_BATCH ? "Fill in all courses from this batch's Curriculum" : "Fill in all courses from the Curriculum");
      fb.type = "button";
      fb.addEventListener("click", () => {
        const have = new Set(data.map(r => String(r.course_code || "").trim().toUpperCase()));
        const add = sourceAll().filter(p => !have.has(String(p.course_code).toUpperCase()));
        if (!add.length) {
          note.textContent = IS_BATCH && !batchCourses().length ? "List this batch's courses in its Curriculum first."
            : IS_BATCH ? "Every course of the list is already here." : "Every course of the Curriculum is already here.";
          return;
        }
        for (let k = data.length - 1; k >= 0; k--) if (blank(data[k])) data.splice(k, 1);
        add.forEach(p => data.push(Object.assign({}, p)));
        draw(); touch();
        note.textContent = `Added ${add.length} course${add.length === 1 ? "" : "s"} — code, name, credits and hours are in.`;
      });
      top.appendChild(fb);
    }
    top.appendChild(note);

    function field(row, i, name, extra) {
      const c = Object.assign({}, C[name], extra || {});
      const holder = el("div", "sh-in");
      holder.dataset.field = name;
      holder.dataset.row = i;
      const input = makeInput(c, row[name], v => { row[name] = v; touch(); });
      input.setAttribute("aria-label", c.label);
      if (c.placeholder) input.placeholder = c.placeholder;
      holder.appendChild(input);
      attachLiveCheck(input, c, holder);
      return holder;
    }
    const cell = (tag, cls, kids, span) => {
      const t = el(tag, cls);
      if (span) t.colSpan = span;
      (kids || []).forEach(k => t.appendChild(typeof k === "string" ? el("span", null, k) : k));
      return t;
    };
    const label = (txt, node) => {
      const d = el("div", "sh-line");
      d.appendChild(el("strong", "sh-lab", txt));
      d.appendChild(node);
      return d;
    };

    /* The course outcomes a module serves: any of CO1–CO6, chosen from a
       drop-down of ticks; the chosen ones show on top. */
    function coPick(m) {
      if (!Array.isArray(m.cos)) m.cos = [];
      const box = el("details", "co-pick");
      const sum = el("summary", "co-sum");
      const paint = () => {
        sum.textContent = "";
        const chosen = ["CO1", "CO2", "CO3", "CO4", "CO5", "CO6"].filter(c => m.cos.includes(c));
        if (!chosen.length) sum.appendChild(el("span", "co-none", CTX.readonly ? "—" : "Choose"));
        chosen.forEach(c => sum.appendChild(el("span", "co-chip", c)));
        box.classList.toggle("is-auto", !!m.cos_auto && chosen.length > 0);
        box.title = m.cos_auto ? "Suggested by AI from the module and the COs — change it if needed" : "";
      };
      paint();
      box.appendChild(sum);
      const menu = el("div", "co-menu");
      ["CO1", "CO2", "CO3", "CO4", "CO5", "CO6"].forEach(c => {
        const lab = el("label", "co-opt");
        const cb = el("input");
        cb.type = "checkbox";
        cb.checked = m.cos.includes(c);
        cb.disabled = !!CTX.readonly;
        cb.addEventListener("change", () => {
          m.cos = cb.checked ? [...new Set([...m.cos, c])] : m.cos.filter(x => x !== c);
          delete m.cos_auto;
          paint(); touch();
        });
        lab.appendChild(cb);
        lab.appendChild(el("span", null, c));
        menu.appendChild(lab);
      });
      box.appendChild(menu);
      if (CTX.readonly) box.addEventListener("toggle", () => { box.open = false; });
      return box;
    }

    /* The Bloom's Taxonomy Level (BTL) a module reaches: BTL 1 – BTL 6. A
       syllabus saved earlier says "BTA 3 (Applying)"; it reads as BTL 3. */
    const BTL = ["BTL 1 (Remembering)", "BTL 2 (Understanding)", "BTL 3 (Applying)",
                 "BTL 4 (Analyzing)", "BTL 5 (Evaluating)", "BTL 6 (Creating)"];
    function btaPick(m) {
      const sel = el("select", "bta-sel");
      sel.setAttribute("aria-label", "Bloom's Taxonomy Level (BTL)");
      sel.appendChild(new Option(CTX.readonly ? "—" : "Choose", ""));
      BTL.forEach(b => sel.appendChild(new Option(b, b)));
      if (/^BTA /.test(m.bta || "")) {
        m.bta = m.bta.replace(/^BTA /, "BTL ");
        if (!CTX.readonly) setTimeout(touch, 0);
      }
      sel.value = BTL.includes(m.bta) ? m.bta : "";
      sel.disabled = !!CTX.readonly;
      sel.classList.toggle("is-empty", !sel.value);
      sel.classList.toggle("is-auto", !!m.bta_auto && !!sel.value);
      sel.title = m.bta_auto && sel.value ? "Suggested by AI: the highest level of the module's COs — change it if needed" : "";
      sel.addEventListener("change", () => {
        m.bta = sel.value;
        delete m.bta_auto;
        sel.classList.toggle("is-empty", !sel.value);
        sel.classList.remove("is-auto");
        sel.title = "";
        touch();
      });
      return sel;
    }

    /* Skill mapping, in every batch's Syllabus and needed to submit it
       (app/skills.py skill_gaps is the same rule): once every module of a
       course and its COs are written, one button marks them all — the
       phrases of each module coloured, the COs tagged, the COs and BTL of
       each module filled — and shows the result, to save as a PDF. */
    const modText = m => String((m && m.revised) || "").trim();
    function skillReady(row) {
      // (a module row still wholly blank is not a module yet)
      const mods = (Array.isArray(row.modules) ? row.modules : []).filter(m => modText(m) || String((m && m.title) || "").trim());
      const cos = Array.isArray(row.co_table) ? row.co_table : [];
      return mods.length > 0 && mods.every(m => String(m.title || "").trim() && modText(m)) &&
        cos.some(c => String((c && c.text) || "").trim());
    }
    const skillTops = new WeakMap();
    // each course's bar under its modules, repainted once the mapping is extracted
    const genPainters = new WeakMap();
    const repaintSkills = row => { paintSkillTop(row); (genPainters.get(row) || (() => {}))(); };
    /* Where a course's skill mapping stands: the words and the buttons, the
       same at the top of the course and below its modules. */
    function skillWords(row) {
      const list = Array.isArray(row.modules) ? row.modules : [];
      const done = list.filter(m => String((m && m.title) || "").trim() && modText(m)).length;
      const ready = skillReady(row), mapped = skillMapped(row), acked = mapped && !!row.skills_ack;
      const title = acked ? "✓ Skill mapping acknowledged"
        : mapped ? "Skill mapping extracted — view it and acknowledge it"
          : ready ? "Extract the skill mapping" : `Skill mapping — ${done} of ${list.length} modules complete`;
      const text = acked ? (askable(row) ? (row.rev_band ? "The course revision is answered, below."
          : "Now the course revision: less or greater than 30% changed?")
          : REV ? "Not revised in this BoS (Revision: No) — on to the next course." : "This course's skill mapping is done.")
        : mapped ? "Check each CO and phrase, change what is not right, tick and acknowledge."
          : ready ? "Every module has a title and content. The Syllabus is submitted once every course is mapped."
            : "Give every module a title and content, and write the COs. It is needed to submit the Syllabus.";
      return { list, done, ready, mapped, acked, title, text };
    }
    function skillActs(row, w) {
      const acts = el("div", "sk-gen-acts");
      const btn = (cls, text, go) => {
        const b = el("button", "btn " + cls, text);
        b.type = "button";
        b.addEventListener("click", () => go(b));
        acts.appendChild(b);
      };
      if (w.mapped) btn((w.acked || CTX.readonly ? "btn-ghost" : "btn-gold") + " sk-view-btn",
        CTX.readonly ? "View skill mapping" : w.acked ? "View / edit skill mapping" : "View, edit & acknowledge →",
        () => skillReview(row, false));
      if (CTX.readonly || !(w.ready || w.mapped)) return acts;
      if (CTX.skills.ai) btn((w.mapped ? "btn-ghost" : "btn-gold") + " sk-gen-btn", w.mapped ? "Extract again" : "Extract skill mapping", b => {
        if (w.mapped && !confirm("Extract the skill mapping again? The skills you set by hand for this course are cleared.")) return;
        generateSkills(row, b, w.mapped);
      });
      // no AI, or it did not answer: the department chooses each skill itself
      if (!w.mapped && (!CTX.skills.ai || w.list.some(m => skillErrors.has(m)))) btn((CTX.skills.ai ? "btn-ghost" : "btn-gold") + " sk-hand-btn",
        "Map by hand", () => skillReview(row, false));
      // acknowledged: the course revision, from right here
      if (w.acked && askable(row)) btn((row.rev_band ? "btn-ghost" : "btn-gold") + " rv-go-here",
        row.rev_band ? "Change the course revision" : "Go to the course revision →", () => askBand(row));
      return acts;
    }
    function paintSkillTop(row) {
      const top = skillTops.get(row);
      if (!top) return;
      top.textContent = "";
      const w = skillWords(row), of = Math.max(w.list.length, 1);
      top.className = "sk-top" + (w.acked ? " is-mapped" : w.ready ? " is-ready" : "");
      const icon = el("div", "sk-top-icon");
      icon.setAttribute("aria-hidden", "true");
      ["S", "K", "I", "L", "L", "S"].forEach((ch, k) =>
        icon.appendChild(el("span", "sk-top-block" + (w.mapped || k < Math.round(6 * w.done / of) ? " is-on" : ""), ch)));
      top.appendChild(icon);
      const words = el("div", "sk-top-words");
      words.appendChild(el("strong", null, w.title));
      words.appendChild(el("span", null, w.text));
      const bar = el("div", "sk-top-bar");
      const fill = el("i");
      fill.style.width = (w.mapped ? 100 : Math.round(100 * w.done / of)) + "%";
      bar.appendChild(fill);
      words.appendChild(bar);
      top.appendChild(words);
      top.appendChild(skillActs(row, w));
    }

    /* While the skills are mapped: Bo jumps (bo.js — the BOS loader), saying
       the step in hand; under her a percentage and bar, and each step — the
       COs, then every module — ticked as it is done. */
    function skillLoader(row, steps) {
      const body = el("div", "skl");
      const host = el("div", "skl-bo");
      host.setAttribute("aria-hidden", "true");
      const her = window.Bo ? window.Bo.make(0, { cls: "skl-mascot", still: true }) : el("span", "bos-dots");
      if (!window.Bo) her.innerHTML = "<i></i><i></i><i></i>";
      host.appendChild(her);
      const said = el("p", "skl-say");
      host.appendChild(said);
      body.appendChild(host);
      let current = steps[0] ? "Reading the course outcomes…" : "Getting ready…";
      said.textContent = current;
      let hopping = !(window.BOS && window.BOS.reduce);
      (async () => { while (hopping && window.Bo) { await window.Bo.hop(her); if (!her.isConnected) break; } })();
      const status = el("div", "skl-status");
      const pct = el("strong", "skl-pct", "0%");
      const now = el("span", "skl-now", "Getting ready…");
      status.appendChild(pct);
      status.appendChild(now);
      body.appendChild(status);
      const bar = el("div", "skl-bar");
      const fill = el("i");
      bar.appendChild(fill);
      body.appendChild(bar);
      const list = el("ol", "skl-steps");
      const lis = steps.map(t => { const li = el("li", "skl-step"); li.appendChild(el("span", "skl-tick")); li.appendChild(el("span", null, t)); list.appendChild(li); return li; });
      body.appendChild(list);
      const legend = el("div", "skl-legend");
      SKILLS.forEach(([k, label]) => legend.appendChild(el("span", `sk-hl sk-${k} sk-static`, label)));
      body.appendChild(legend);
      const name = [row.course_code, row.course_title].filter(Boolean).join(" — ") || "Course";
      const ctl = Review.modal({ title: "Extracting the skill mapping…", sub: name, body,
        onClose: () => { hopping = false; } });
      ctl.panel.classList.add("skl-panel");
      // the words the loader types: the step in hand
      const typed = k => k === 0 ? "Reading the course outcomes…"
        : k < steps.length - 1 ? `Mapping ${steps[k].split(" — ")[0]}…`
          : k === steps.length - 1 ? "Putting the skill mapping together…" : "Done";
      const set = (done, label) => {
        const p = Math.round(100 * done / steps.length);
        pct.textContent = p + "%";
        fill.style.width = p + "%";
        lis.forEach((li, k) => {
          li.classList.toggle("is-done", k < done);
          li.classList.toggle("is-now", k === done);
        });
        if (label) now.textContent = label;
        current = typed(done);
        said.textContent = current;
        if (done >= steps.length) { hopping = false; if (window.Bo) window.Bo.talk(her, 1600); }
      };
      set(0, steps[0] ? "Working on: " + steps[0] : "");
      return { set, close: ctl.close, panel: ctl.panel };
    }

    function generateSkills(row, btn, again) {
      const views = moduleChecks.get(row) || [];
      const co = coChecks.get(row);
      if (CTX.readonly || !CTX.skills.ai) { skillReview(row, false); return; }
      // extracted (again): checked and acknowledged again
      delete row.skills_ack;
      if (again) {
        // mapped again from the start: the colours set for each text are cleared
        (row.modules || []).forEach(m => { delete m.skills_text; });
        (row.co_table || []).forEach(c => { delete c.skill_text; });
      }
      const mods = Array.isArray(row.modules) ? row.modules : [];
      const steps = ["Course outcomes — skill of each CO"]
        .concat(views.map((v, k) => `Module ${k + 1}${mods[k] && mods[k].title ? ": " + mods[k].title : ""} — phrases, COs and BTL`))
        .concat(["Putting the skill mapping together"]);
      const ld = skillLoader(row, steps);
      btn.disabled = true;
      let done = 0;
      const step = f => () => Promise.resolve(f()).catch(() => {}).then(() => {
        done += 1;
        ld.set(done, steps[done] ? "Working on: " + steps[done] : "Done");
      });
      let chain = Promise.resolve().then(step(() => co ? co.check(again) : null));
      views.forEach(v => { chain = chain.then(step(() => v.check(again))); });
      chain = chain.then(() => skillQueue).then(step(() => new Promise(r => setTimeout(r, 500))));
      chain.then(() => {
        btn.disabled = false;
        views.forEach(v => v.paint());
        touch();
        setTimeout(() => {
          ld.close();
          repaintSkills(row);
          document.dispatchEvent(new Event("skills:changed"));
          skillFreshRun.add(row);
          skillReview(row, true);
        }, 450);
      });
    }
    // a module's phrases with their colours (none for text changed since it was marked)
    const phrasesOf = m => (Array.isArray(m.skill_spans) && m.skills_text === String(m.revised || ""))
      ? m.skill_spans : splitPhrases(String(m.revised || "")).map(t => ({ t, k: "" }));
    function skillReportBody(row) {
      // just mapped: the colours sweep in, the counts run up (once)
      const anim = skillFreshRun.has(row);
      skillFreshRun.delete(row);
      const body = el("div", "skr" + (anim ? " is-fresh-run" : ""));
      let seq = 0;
      const legend = el("div", "skr-legend");
      SKILLS.forEach(([k, label]) => legend.appendChild(el("span", `sk-hl sk-${k} sk-static`, label)));
      legend.appendChild(el("span", "sk-hl sk-static skr-none", "No skill"));
      body.appendChild(legend);
      // totals: how much of the course is each skill
      const count = { employability: 0, entrepreneurship: 0, skill_development: 0 };
      const mods = Array.isArray(row.modules) ? row.modules : [];
      mods.forEach(m => phrasesOf(m).forEach(x => { if (x.k in count) count[x.k] += 1; }));
      const cos = (Array.isArray(row.co_table) ? row.co_table : []).filter(c => String((c && c.text) || "").trim());
      cos.forEach(c => { const k = c.skill_text === c.text ? c.skill : ""; if (k in count) count[k] += 1; });
      const tally = el("div", "skr-tally");
      SKILLS.forEach(([k, label]) => {
        const t = el("div", `skr-count sk-${k}`);
        const num = el("strong", null, anim ? "0" : String(count[k]));
        if (anim && count[k]) {
          const t0 = performance.now(), dur = 900;
          const run = now => {
            const f = Math.min(1, (now - t0) / dur);
            num.textContent = String(Math.round(count[k] * (1 - Math.pow(1 - f, 3))));
            if (f < 1) requestAnimationFrame(run);
          };
          requestAnimationFrame(run);
        }
        t.appendChild(num);
        t.appendChild(el("span", null, label));
        tally.appendChild(t);
      });
      body.appendChild(tally);

      body.appendChild(el("h4", "skr-h", "Course Outcomes"));
      const ct = el("table", "skr-table");
      const ch = el("tr");
      ["CO", "Description", "BTL", "Skill"].forEach(x => ch.appendChild(el("th", null, x)));
      ct.appendChild(ch);
      cos.forEach((c, k) => {
        const tr = el("tr", anim ? "skr-rise" : null);
        if (anim) tr.style.setProperty("--d", k * 90 + "ms");
        const tag = c.skill_text === c.text ? (c.skill || "") : "";
        tr.appendChild(el("td", "skr-co", `CO ${k + 1}`));
        tr.appendChild(el("td", tag ? `skr-co-text sk-co-${tag}` : "skr-co-text", c.text));
        tr.appendChild(el("td", null, c.bloom ? `BTL ${c.bloom}` : "—"));
        const td = el("td");
        td.appendChild(el("span", "sk-hl sk-static" + (tag ? " sk-" + tag : " skr-none"), tag ? SKILL_LABEL[tag] : "No skill"));
        tr.appendChild(td);
        ct.appendChild(tr);
      });
      body.appendChild(ct);

      body.appendChild(el("h4", "skr-h", "Course Content"));
      mods.forEach((m, k) => {
        const box = el("div", "skr-mod" + (anim ? " skr-shine" : ""));
        if (anim) box.style.setProperty("--d", Math.min(seq, ANIM_CAP) * ANIM_STEP + "ms");
        const head = el("div", "skr-mod-head");
        head.appendChild(el("strong", null, `Module ${k + 1}: ${m.title || ""}`));
        const meta = [];
        if ((m.cos || []).length) meta.push(m.cos.join(", "));
        if (m.bta) meta.push(String(m.bta).replace(/\s*\(.*\)$/, ""));
        if (m.hours !== undefined && m.hours !== "") meta.push(`${m.hours} hours`);
        head.appendChild(el("span", "skr-meta", meta.join(" · ")));
        box.appendChild(head);
        const p = el("p", "skr-text");
        phrasesOf(m).forEach(x => {
          const sp = el("span", "sk-hl" + (x.k ? " sk-" + x.k : ""), x.t);
          if (anim && x.k) animate(sp, seq++);
          p.appendChild(sp);
        });
        box.appendChild(p);
        const fresh = fullyMarked(m);
        const err = skillErrors.get(m);
        if (!fresh || err) {
          box.classList.add("is-unmapped");
          box.appendChild(el("div", "skr-tags skr-warn",
            `Not mapped${err ? " — " + err.replace(/[.\s]+$/, "") : ""}. Click “Extract again” to map this module.`));
        } else {
          box.appendChild(el("div", "skr-tags", (m.skills || []).length
            ? "Skills: " + m.skills.map(k => SKILL_LABEL[k]).join(", ") : "Skills: no skill found in this module"));
        }
        body.appendChild(box);
      });
      return body;
    }
    // a course whose every module (and CO) is marked for its text as it stands
    function skillMapped(row) {
      const mods = (Array.isArray(row.modules) ? row.modules : []).filter(m => modText(m));
      const cos = (Array.isArray(row.co_table) ? row.co_table : []).filter(c => String((c && c.text) || "").trim());
      return skillReady(row) && mods.every(fullyMarked) &&
        cos.every(c => c.skill_text === c.text);
    }
    function skillReportAll(rows) {
      const body = el("div", "skr-all");
      rows.forEach(r => {
        const sec = el("section", "skr-course");
        sec.appendChild(el("h3", "skr-course-h", [r.course_code, r.course_title].filter(Boolean).join(" — ") || "Course"));
        sec.appendChild(skillReportBody(r));
        body.appendChild(sec);
      });
      const foot = el("div", "rv-actions");
      foot.appendChild(el("span", "small muted", `${rows.length} course${rows.length === 1 ? "" : "s"} — every module and CO marked.`));
      foot.appendChild(el("span", "spacer"));
      const pdf = el("button", "btn btn-gold", "Download PDF");
      pdf.type = "button";
      pdf.addEventListener("click", () => skillPdf("Skill mapping — all courses", rows));
      foot.appendChild(pdf);
      Review.modal({ title: "Skill mapping — all courses", sub: PAGE_SUB(), body, foot });
    }
    /* The Syllabus: the skill mapping just extracted (or opened again), to
       view and edit — click a CO's skill or a coloured phrase to change it —
       then "I have checked it", Acknowledge, and on to the course revision.
       Extract again and the PDF from here too. */
    function skillReview(row, fresh) {
      const name = [row.course_code, row.course_title].filter(Boolean).join(" — ") || "Course";
      const anim = fresh && skillFreshRun.has(row);
      skillFreshRun.delete(row);
      const ro = !!CTX.readonly;
      const body = el("div", "skr skr-edit" + (anim ? " is-fresh-run" : ""));
      const legend = el("div", "skr-legend");
      SKILLS.forEach(([k, label]) => legend.appendChild(el("span", `sk-hl sk-${k} sk-static`, label)));
      legend.appendChild(el("span", "sk-hl sk-static skr-none", "No skill"));
      body.appendChild(legend);
      const tally = el("div", "skr-tally");
      body.appendChild(tally);
      const mods = Array.isArray(row.modules) ? row.modules : [];
      const cos = (Array.isArray(row.co_table) ? row.co_table : []).filter(c => String((c && c.text) || "").trim());
      const paintTally = () => {
        const count = { employability: 0, entrepreneurship: 0, skill_development: 0 };
        mods.forEach(m => phrasesOf(m).forEach(x => { if (x.k in count) count[x.k] += 1; }));
        cos.forEach(c => { const k = c.skill_text === c.text ? c.skill : ""; if (k in count) count[k] += 1; });
        tally.textContent = "";
        SKILLS.forEach(([k, label]) => {
          const t = el("div", `skr-count sk-${k}`);
          t.appendChild(el("strong", null, String(count[k])));
          t.appendChild(el("span", null, label));
          tally.appendChild(t);
        });
      };
      paintTally();
      if (!ro && !skillMapped(row)) delete row.skills_ack;      // text changed since: acknowledged again
      // the previous extract: this course's mapping in the batch before, beside this one
      const was = (CTX.prev_skills || {})[codeOf(row)] || null;
      const wasWord = was ? `Batch of ${was.year}` : "";
      const prevBox = el("div", "skr-prev" + (was ? "" : " is-none"));
      if (was) {
        prevBox.appendChild(el("strong", null, `Previous extract — ${wasWord}${was.code ? " · " + was.code : ""}`));
        const n = { employability: 0, entrepreneurship: 0, skill_development: 0 };
        was.modules.forEach(m => m.spans.forEach(x => { if (x.k in n) n[x.k] += 1; }));
        was.cos.forEach(c => { if (c.skill in n) n[c.skill] += 1; });
        SKILLS.forEach(([k, label]) => prevBox.appendChild(el("span", `sk-hl sk-${k} sk-static`, `${label}: ${n[k]}`)));
      } else prevBox.appendChild(el("span", null, "No earlier extract for this course."));
      body.appendChild(prevBox);
      let paintAck = () => {};
      if (!ro) {
        const how = el("p", "skr-how");
        how.appendChild(el("strong", null, "Check it, change what is not right: "));
        how.appendChild(document.createTextNode("click a CO’s skill or a coloured phrase — it turns Employability → " +
          "Entrepreneurship → Skill Development → No skill. Your changes are saved as you go."));
        body.appendChild(how);
      }
      // a change here: saved, counted, and the course below follows
      const changed = () => {
        touch();
        paintTally();
        paintAck();
        (moduleChecks.get(row) || []).forEach(v => v.paint());
        (coChecks.get(row) || { typed() {} }).typed();
        document.dispatchEvent(new Event("skills:changed"));
      };

      body.appendChild(el("h4", "skr-h", "Course Outcomes"));
      const ct = el("table", "skr-table");
      const ch = el("tr");
      ["CO", "Description", "BTL", "Skill"].concat(was ? [wasWord] : []).forEach(x => ch.appendChild(el("th", null, x)));
      ct.appendChild(ch);
      cos.forEach((c, k) => {
        const tr = el("tr", anim ? "skr-rise" : null);
        if (anim) tr.style.setProperty("--d", k * 90 + "ms");
        tr.appendChild(el("td", "skr-co", `CO ${k + 1}`));
        const text = el("td", "skr-co-text", c.text);
        tr.appendChild(text);
        tr.appendChild(el("td", null, c.bloom ? `BTL ${c.bloom}` : "—"));
        const td = el("td");
        const chip = el("button", "sk-hl skr-chip");
        chip.type = "button";
        chip.disabled = ro;
        const paint = () => {
          const tag = c.skill_text === c.text ? (c.skill || "") : "";
          text.className = tag ? `skr-co-text sk-co-${tag}` : "skr-co-text";
          chip.className = "sk-hl skr-chip" + (tag ? " sk-" + tag : " skr-none");
          chip.textContent = tag ? SKILL_LABEL[tag] : c.skill_text === c.text || ro ? "No skill" : "Choose a skill";
          chip.title = ro ? "" : "Click to change this CO's skill";
        };
        chip.addEventListener("click", () => {
          const now = c.skill_text === c.text ? (c.skill || "") : "";
          c.skill = SKILL_CYCLE[(SKILL_CYCLE.indexOf(now) + 1) % SKILL_CYCLE.length];
          c.skill_text = c.text;
          paint();
          changed();
        });
        paint();
        td.appendChild(chip);
        tr.appendChild(td);
        if (was) {
          const p = was.cos[k], pd = el("td", "skr-prev-co");
          pd.dataset.label = wasWord;
          const pk = p && p.skill;
          const pc = el("span", "sk-hl sk-static" + (pk ? " sk-" + pk : " skr-none"), pk ? SKILL_LABEL[pk] : "—");
          if (p) pc.title = p.text;
          pd.appendChild(pc);
          tr.appendChild(pd);
        }
        ct.appendChild(tr);
      });
      body.appendChild(ct);

      body.appendChild(el("h4", "skr-h", "Course Content"));
      mods.forEach((m, k) => {
        if (!m || !(modText(m) || String(m.title || "").trim())) return;
        const box = el("div", "skr-mod");
        const head = el("div", "skr-mod-head");
        head.appendChild(el("strong", null, `Module ${k + 1}: ${m.title || ""}`));
        const meta = [];
        if ((m.cos || []).length) meta.push(m.cos.join(", "));
        if (m.bta) meta.push(String(m.bta).replace(/\s*\(.*\)$/, ""));
        if (m.hours !== undefined && m.hours !== "") meta.push(`${m.hours} hours`);
        head.appendChild(el("span", "skr-meta", meta.join(" · ")));
        box.appendChild(head);
        const tags = el("div", "skr-tags");
        // the phrases with no skill yet, all at once
        const all = el("div", "skr-all-one");
        if (!ro) {
          all.appendChild(el("span", null, "Give the phrases left:"));
          SKILLS.forEach(([k, label]) => {
            const b = el("button", `sk-hl sk-${k}`, label);
            b.type = "button";
            b.addEventListener("click", () => {
              const list = phrasesOf(m).map(x => Object.assign({}, x, x.k || x.h || !wordy(x.t) ? {} : { k, h: 1 }));
              m.skill_spans = list;
              m.skills_text = String(m.revised || "");
              m.skills = skillTags(list);
              skillErrors.delete(m);
              sv.paint(); paintTags(); changed();
            });
            all.appendChild(b);
          });
        }
        const paintTags = () => {
          const err = skillErrors.get(m);
          const ok = fullyMarked(m) && !err;
          box.classList.toggle("is-unmapped", !ok);
          tags.className = "skr-tags" + (ok ? "" : " skr-warn");
          tags.textContent = !ok ? `Not mapped${err ? " — " + err.replace(/[.\s]+$/, "") : ""}. ` +
              "Click each phrase to give it a skill, or “Extract again”."
            : ((m.skills || []).length ? "Skills: " + m.skills.map(x => SKILL_LABEL[x]).join(", ")
              : "Skills: no skill found in this module") + (skillReused.has(m) ? " · Filled from a previous extract" : "");
          all.hidden = ok;
        };
        const sv = skillView(m, row, () => { paintTags(); changed(); }, {});
        sv.box.classList.add("skr-text", "skr-edit-text");
        if (anim) sv.paint(true);
        const pm = was && was.modules[k];
        if (pm) {
          const pair = el("div", "skr-pair");
          const now = el("div", "skr-side"), before = el("div", "skr-side is-prev");
          now.appendChild(el("span", "skr-side-k", "This batch"));
          now.appendChild(sv.box);
          before.appendChild(el("span", "skr-side-k", wasWord + (pm.title ? " · " + pm.title : "")));
          const pt = el("p", "skr-text");
          if (pm.spans.length) pm.spans.forEach(x => pt.appendChild(el("span", "sk-hl sk-static" + (x.k ? " sk-" + x.k : ""), x.t)));
          else pt.textContent = "Not mapped in that batch.";
          before.appendChild(pt);
          pair.appendChild(now); pair.appendChild(before);
          box.appendChild(pair);
        } else box.appendChild(sv.box);
        box.appendChild(tags);
        if (!ro) box.appendChild(all);
        paintTags();
        body.appendChild(box);
      });

      const foot = el("div", "rv-actions skr-foot");
      let ctl = null;
      const askNext = askable(row) && !row.rev_band;
      if (!ro) {
        const tick = el("label", "skr-tick");
        const cb = el("input");
        cb.type = "checkbox";
        cb.checked = !!row.skills_ack;
        tick.appendChild(cb);
        tick.appendChild(el("span", null, "I have checked this course’s skill mapping"));
        foot.appendChild(tick);
        foot.appendChild(el("span", "spacer"));
        const again = el("button", "btn btn-ghost skr-again", "Extract again");
        again.type = "button";
        if (!CTX.skills.ai) again.hidden = true;
        again.addEventListener("click", () => {
          if (!confirm("Extract the skill mapping again? The skills you set by hand for this course are cleared.")) return;
          ctl.close();
          generateSkills(row, again, true);
        });
        foot.appendChild(again);
        const pdf = el("button", "btn btn-ghost", "Download PDF");
        pdf.type = "button";
        pdf.addEventListener("click", () => skillPdf(`Skill mapping — ${name}`, [row]));
        foot.appendChild(pdf);
        const ack = el("button", "btn btn-gold skr-ack");
        ack.type = "button";
        paintAck = () => {
          const all = skillMapped(row);
          cb.disabled = !all;
          if (!all) { cb.checked = false; delete row.skills_ack; }
          ack.disabled = !cb.checked;
          ack.textContent = !all ? "Give every CO and phrase a skill first" : row.skills_ack && cb.checked
            ? (askNext ? "Go to the course revision →" : "Done ✓")
            : (askNext ? "Acknowledge ✓ & go to the course revision →" : "Acknowledge ✓");
          tick.classList.toggle("is-on", cb.checked);
        };
        cb.addEventListener("change", () => {
          if (!cb.checked && row.skills_ack) { delete row.skills_ack; touch(); }
          paintAck();
        });
        ack.addEventListener("click", () => {
          if (!cb.checked || !skillMapped(row)) return;
          row.skills_ack = true;
          touch();
          ctl.close();
          if (askNext) askBand(row);
          else doneCheck(row);
        });
        paintAck();
        foot.appendChild(ack);
      } else {
        foot.appendChild(el("span", "spacer"));
        const pdf = el("button", "btn btn-gold", "Download PDF");
        pdf.type = "button";
        pdf.addEventListener("click", () => skillPdf(`Skill mapping — ${name}`, [row]));
        foot.appendChild(pdf);
      }
      ctl = Review.modal({
        title: ro ? `Skill mapping — ${name}` : fresh ? "Skill mapping extracted — check and acknowledge it"
          : `Skill mapping — ${name}`,
        sub: (fresh && !ro ? name + " · " : "") + [CTX.programme, "Syllabus"].filter(Boolean).join(" · "),
        body, foot,
        onClose: () => {
          repaintSkills(row);
        }
      });
      ctl.panel.classList.add("skr-panel");
      return ctl;
    }
    const PAGE_SUB = () => [CTX.programme_name || CTX.programme, "Syllabus"].filter(Boolean).join(" · ");
    /* The PDF, laid out as the Office's skill-mapped syllabus (22BMTH6D22):
       Course Name, Code, Credits and classes; Objectives; the COs, each in its
       skill's colour; Part A, each module with its hours, title and coloured
       phrases; Part B, the reference books. Word's highlight colours —
       turquoise Employability, yellow Entrepreneurship, bright green Skill
       Development. A print-ready page; the browser's "Save as PDF" makes the file. */
    function skillPdf(title, rows) {
      const w = window.open("", "_blank");
      if (!w) { window.print(); return; }
      const css = `@page{size:A4;margin:18mm 16mm}
        body{font:12pt/1.45 "Times New Roman",Times,serif;color:#000;margin:0;
          -webkit-print-color-adjust:exact;print-color-adjust:exact}
        .course{page-break-after:always;padding:6px 0} .course:last-child{page-break-after:auto}
        p{margin:0 0 6px} .lab{font-weight:bold} .line{display:flex;justify-content:space-between;gap:20px}
        h3{font-size:12pt;margin:12px 0 4px} .part{text-align:center;font-weight:bold;margin:14px 0 6px}
        .mod-head{display:flex;justify-content:space-between;font-weight:bold;margin:10px 0 2px}
        .mod-title{font-weight:bold;margin:0 0 3px} .mod-text{text-align:justify}
        .co{margin:0 0 4px;text-align:justify} ol{margin:0;padding-left:22px} li{margin:0 0 3px}
        .hl-employability{background:#00FFFF} .hl-entrepreneurship{background:#FFFF00} .hl-skill_development{background:#00FF00}
        .legend{font:9pt Arial,sans-serif;color:#333;margin:0 0 12px;display:flex;gap:10px;align-items:center}
        .legend span{padding:1px 6px} .foot{font:8pt Arial,sans-serif;color:#666;margin-top:16px}`;
      w.document.write(`<!doctype html><html><head><meta charset="utf-8"><title></title><style>${css}</style></head><body></body></html>`);
      w.document.close();
      w.document.title = title;
      const D = w.document;
      const mk = (tag, cls, text) => { const e = D.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
      const lines = v => String(v || "").split("\n").map(x => x.trim()).filter(Boolean);
      const two = n => (n === undefined || n === null || n === "") ? "—" : String(n).padStart(2, "0");
      rows.forEach(row => {
        const c = mk("section", "course");
        const legend = mk("div", "legend");
        legend.appendChild(mk("strong", null, "Skills:"));
        SKILLS.forEach(([k, label]) => legend.appendChild(mk("span", "hl-" + k, label)));
        c.appendChild(legend);
        const labelled = (lab, val) => { const p = mk("p"); p.appendChild(mk("span", "lab", lab + " ")); p.appendChild(D.createTextNode(val)); return p; };
        c.appendChild(labelled("Course Name:", String(row.course_title || "").toUpperCase()));
        c.appendChild(labelled("Course Code:", String(row.course_code || "")));
        const cr = mk("p", "line");
        const a = mk("span"); a.appendChild(mk("span", "lab", "Syllabus with Credits: ")); a.appendChild(D.createTextNode(two(row.credits)));
        cr.appendChild(a);
        cr.appendChild(mk("span", "lab", `Total No of classes – ${row.teaching_hours || "—"} Hrs.`));
        c.appendChild(cr);
        c.appendChild(mk("h3", null, "Course Objectives:"));
        lines(row.objectives).forEach(t => c.appendChild(mk("p", "mod-text", t)));
        c.appendChild(mk("h3", null, "Course Outcomes (COs)"));
        (Array.isArray(row.co_table) ? row.co_table : []).filter(x => String((x && x.text) || "").trim()).forEach((co, k) => {
          const p = mk("p", "co");
          const tag = co.skill_text === co.text ? (co.skill || "") : "";
          const span = mk("span", tag ? "hl-" + tag : null, `CO${k + 1}: ${co.text}`);
          p.appendChild(span);
          c.appendChild(p);
        });
        c.appendChild(mk("p", "part", "Part A"));
        (Array.isArray(row.modules) ? row.modules : []).forEach((m, k) => {
          const h = mk("div", "mod-head");
          h.appendChild(mk("span", null, `Module - ${k + 1}`));
          h.appendChild(mk("span", null, m.hours !== undefined && m.hours !== "" ? `${m.hours} Hours` : ""));
          c.appendChild(h);
          if (String(m.title || "").trim()) c.appendChild(mk("p", "mod-title", m.title));
          const p = mk("p", "mod-text");
          phrasesOf(m).forEach(x => p.appendChild(mk("span", x.k ? "hl-" + x.k : null, x.t)));
          c.appendChild(p);
        });
        c.appendChild(mk("p", "part", "Part B"));
        c.appendChild(mk("h3", null, "Reference Books:"));
        const ol = mk("ol");
        lines(row.books || row.text_books).forEach(b => ol.appendChild(mk("li", null, b)));
        c.appendChild(ol);
        c.appendChild(mk("p", "foot", `BoS Academic Portal · JAIN (Deemed-to-be University) · skill mapping · printed ${new Date().toLocaleString()}`));
        D.body.appendChild(c);
      });
      w.focus();
      setTimeout(() => w.print(), 300);
    }

    function modulesRows(row, i, tbody) {
      if (!Array.isArray(row.modules)) row.modules = [];
      const mods = row.modules;
      let paintGen = () => {};
      if (!mods.length && !CTX.readonly) mods.push({});
      // changed less than 30%: each module's % of change beside it, its previous version under it
      const SIDE = revisable(row) && row.rev_band === "minor";
      const NCOL = SIDE ? 5 : 4;
      const prevYear = row.year_previous || (prevOf(row) || {}).year || "";
      const head = el("tr", "sh-syl-head");
      head.appendChild(cell("th", "sh-left", ["Course Content:"]));
      head.appendChild(cell("th", "sh-cos", ["COs"]));
      const btl = cell("th", "sh-bta", ["BTL"]);
      btl.title = "Bloom's Taxonomy Level. If a module has two COs, enter the higher BTL of the two.";
      head.appendChild(btl);
      head.appendChild(cell("th", "sh-hours", ["Hours"]));
      if (SIDE) {
        const pc = cell("th", "sh-pct", ["% change"]);
        pc.title = "How much this module changed from its previous version, in per cent";
        head.appendChild(pc);
      }
      tbody.appendChild(head);
      const sum = el("span");
      const paintSum = () => {
        const total = mods.reduce((a, m) => a + (num(m.hours) || 0), 0);
        const want = num(row.teaching_hours);
        sum.textContent = `Total ${total} hours` + (want === null ? "" :
          total === want ? ` — matches the ${want} contact hours` : ` — the course has ${want} contact hours`);
        sum.className = want === null ? "" : total === want ? "is-ok" : "is-off";
      };
      mods.forEach((m, k) => {
        const tr = el("tr", "sh-mod");
        const t = el("input", "sh-mod-title");
        t.type = "text"; t.value = m.title ?? ""; t.placeholder = "Title of the module";
        t.addEventListener("input", () => { m.title = t.value; touch(); paintGen(); });
        const lab = el("div", "sh-mod-line");
        lab.appendChild(el("strong", null, `Module ${k + 1}:`));
        lab.appendChild(t);
        if (!CTX.readonly && mods.length > 1) {
          const rm = el("button", "sh-x", "×");
          rm.type = "button"; rm.title = `Remove module ${k + 1}`;
          rm.addEventListener("click", () => { mods.splice(k, 1); draw(); touch(); });
          lab.appendChild(rm);
        }
        tr.appendChild(cell("td", "sh-left", [lab]));
        const coTd = cell("td", "sh-cos", [coPick(m)]);
        const btTd = cell("td", "sh-bta", [btaPick(m)]);
        tr.appendChild(coTd);
        tr.appendChild(btTd);
        const h = el("input", "sh-mod-hours");
        h.type = "text"; h.inputMode = "numeric"; h.value = m.hours ?? ""; h.placeholder = "—";
        h.addEventListener("input", () => {
          h.value = h.value.replace(/[^0-9]/g, "");
          m.hours = h.value === "" ? "" : Number(h.value);
          paintSum(); touch();
        });
        tr.appendChild(cell("td", "sh-hours", [h]));
        if (SIDE) {
          const pc = el("input", "sh-mod-pct rv-pct");
          pc.type = "text"; pc.inputMode = "decimal"; pc.value = m.pct ?? ""; pc.placeholder = "%";
          pc.setAttribute("aria-label", `Module ${k + 1}: % of change`);
          pc.addEventListener("input", () => {
            pc.value = pc.value.replace(/[^0-9.]/g, "");
            const v = pc.value === "" ? "" : Math.min(100, Number(pc.value));
            m.pct = v === "" || isNaN(v) ? "" : v;
            touch();
          });
          if (CTX.readonly) pc.disabled = true;
          tr.appendChild(cell("td", "sh-pct", [pc]));
        }
        tbody.appendChild(tr);
        const tr2 = el("tr", "sh-mod-body");
        const ta = el("textarea", "sh-mod-content");
        ta.rows = 4; ta.value = m.revised ?? ""; ta.placeholder = "Content of the module";
        let sv = null;
        ta.addEventListener("input", () => { m.revised = ta.value; touch(); if (sv) sv.paint(); paintGen(); });
        if (CTX.readonly) t.disabled = h.disabled = ta.disabled = true;
        const td2 = cell("td", null, [ta], NCOL);
        if (SIDE) {
          const pw = el("label", "rv-prev");
          pw.appendChild(el("span", "rv-prev-k", `Previous version${prevYear ? " · Batch of " + prevYear : ""}`));
          const pt = el("textarea", "rv-prev-text");
          pt.rows = 2; pt.value = m.previous ?? ""; pt.placeholder = "This module as the previous batch had it";
          pt.addEventListener("input", () => { m.previous = pt.value; touch(); });
          if (CTX.readonly) pt.disabled = true;
          pw.appendChild(pt);
          td2.appendChild(pw);
        }
        if (CTX.skills) {
          const coTexts = () => (Array.isArray(row.co_table) ? row.co_table : []).map(c => String((c && c.text) || ""));
          sv = skillView(m, row, touch, {
            onlyMapped: true,            // the coloured text shows once mapped, not a grey copy before
            extra: () => ({ cos: coTexts(), levels: (row.co_table || []).map(c => String((c && c.bloom) || "")) }),
            // the COs and BTL not yet found for this text, and COs to find them from
            needed: () => m.map_text !== String(m.revised || "") && coTexts().some(x => x.trim()),
            onResult: (j, t) => {
              if (!coTexts().some(x => x.trim())) return;
              m.map_text = t;
              // what the department chose by hand stays
              if (Array.isArray(j.cos) && j.cos.length && (!(m.cos || []).length || m.cos_auto)) {
                m.cos = j.cos; m.cos_auto = true;
                coTd.replaceChildren(coPick(m));
              }
              if (j.btl && (!m.bta || m.bta_auto)) {
                m.bta = j.btl; m.bta_auto = true;
                btTd.replaceChildren(btaPick(m));
              }
            }
          });
          td2.appendChild(sv.box);
          // marked by "Extract skill mapping", once every module has a title and content
          ta.addEventListener("blur", () => paintGen());
          if (k === 0) moduleChecks.set(row, []);
          moduleChecks.get(row).push(sv);
        }
        tr2.appendChild(td2);
        tbody.appendChild(tr2);
      });
      const foot = el("tr", "sh-mod-foot");
      const td = cell("td", null, [], NCOL);
      if (!CTX.readonly) {
        const add = el("button", "btn btn-ghost btn-sm", "+ Add module");
        add.type = "button";
        add.addEventListener("click", () => { mods.push({}); draw(); touch(); });
        td.appendChild(add);
      }
      // the skill mapping, once every module of the course is written
      const gen = el("div", "sk-gen");
      if (CTX.skills) td.appendChild(gen);
      paintGen = () => {
        if (!CTX.skills) return;
        paintSkillTop(row);
        gen.textContent = "";
        // extract → view, edit and acknowledge → the course revision
        const w = skillWords(row);
        gen.className = "sk-gen" + (w.mapped ? " is-mapped" : w.ready ? " is-ready" : "") +
          (w.acked ? " is-acked" : w.mapped ? " is-review" : "");
        const msg = el("div", "sk-gen-msg");
        msg.appendChild(el("strong", null, w.title));
        msg.appendChild(el("span", null, w.text));
        gen.appendChild(msg);
        gen.appendChild(skillActs(row, w));
      };
      genPainters.set(row, paintGen);
      paintGen();
      td.appendChild(sum);
      foot.appendChild(td);
      tbody.appendChild(foot);
      paintSum();
    }

    const ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"];
    // a fixed-layout table takes its column widths from its first row: name them
    const colWidths = (t, widths) => {
      const cg = el("colgroup");
      widths.forEach(w => { const c = el("col"); if (w) c.style.width = w; cg.appendChild(c); });
      t.insertBefore(cg, t.firstChild);
    };
    const INFO = ["semester", "credits", "ltpe", "hours_per_week", "teaching_hours", "ca_ese"];
    // the course's line of the Curriculum table — this batch's own on an earlier batch
    const infoSource = code => IS_BATCH ? sameCourse(batchCourses(), code)
      : (CTX.fill || []).find(p => String(p.course_code).toUpperCase() === code);
    // its Course Information kept in step with that line; false when there is none
    function syncInfo(row) {
      const code = String(row.course_code || "").trim().toUpperCase();
      const src = code ? infoSource(code) : null;
      if (!src) return false;
      if (CTX.readonly) return true;
      let changed = false;
      INFO.forEach(k => {
        if (src[k] !== undefined && String(row[k] ?? "") !== String(src[k])) { row[k] = src[k]; changed = true; }
      });
      if (changed) setTimeout(touch, 0);
      return true;
    }

    /* Course Outcomes: CO 1, CO 2 … each with what the learner will be able to
       do and the level of Bloom's Taxonomy it reaches (1–6) — suggested from
       its opening verb until one is chosen. "outcomes" keeps the same, one
       per line, for the checks and the documents. */
    const BLOOM = ["Remembering", "Understanding", "Applying", "Analyzing", "Evaluating", "Creating"];
    const suggestLevel = text => {
      const w = String(text || "").trim().split(/\s+/)[0] || "";
      const n = (CTX.bloom_verbs || {})[w.toLowerCase().replace(/[.,:;]+$/, "")];
      return n ? String(n) : "";
    };
    function coRows(row) {
      if (!Array.isArray(row.co_table)) {
        row.co_table = String(row.outcomes || "").split("\n")
          .map(x => x.replace(/^\s*(CO\s*\d+|[a-z]\)|\d+[.)])\s*[:.\-–]?\s*/i, "").trim()).filter(Boolean)
          .map(text => ({ text: text, bloom: suggestLevel(text), auto: true }));
      }
      return row.co_table;
    }
    const syncOutcomes = row => {
      row.outcomes = row.co_table.map(c => String((c && c.text) || "").trim()).filter(Boolean).join("\n");
    };
    /* Each CO's skill colour (the test department): c.skill, with
       c.skill_text the text it was given for. Claude Haiku marks all the
       COs together once they are written, against the course title; a click
       on a CO's chip changes its colour, and that choice is kept until the
       CO is edited. */
    // each course's module checks: run again once its COs are written
    const moduleChecks = new WeakMap();
    // each course's CO marking, for the same button
    const coChecks = new WeakMap();
    function coSkills(row, cos) {
      const painters = [];
      const stale = c => !!String(c.text || "").trim() && c.skill_text !== c.text;
      function check(again) {
        if (CTX.readonly || !CTX.skills.ai || !cos.some(stale) || skillBusy.has(cos)) return skillQueue;
        const sent = cos.map(c => String(c.text || ""));
        skillBusy.add(cos);
        return skillQueue = skillQueue.then(() => fetch(CTX.skills.ai, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ course_title: row.course_title || "", lines: sent, again: again === true })
        }).then(r => r.json()).then(j => {
          if (!j.ok || !Array.isArray(j.tags)) return;
          let any = false;
          cos.forEach((c, k) => {
            // only a CO still as sent, and not set by hand since
            if (sent[k] !== String(c.text || "") || !stale(c)) return;
            c.skill = j.tags[k] || "";
            c.skill_text = c.text;
            any = true;
          });
          if (any) { touch(); painters.forEach(p => p()); document.dispatchEvent(new Event("skills:changed")); }
        }).catch(() => {}).finally(() => { skillBusy.delete(cos); }));
      }
      // marked by "Extract skill mapping", with the modules
      const api = {
        check,
        attach(c, td) {
          const chip = el("button", "sk-co-chip");
          chip.type = "button";
          chip.disabled = !!CTX.readonly;
          const paint = () => {
            const k = c.skill_text === c.text ? (c.skill || "") : "";
            td.className = "sh-co-desc" + (k ? " sk-co sk-co-" + k : "");
            chip.className = "sk-co-chip sk-hl" + (k ? " sk-" + k : "");
            chip.textContent = k ? SKILL_LABEL[k] : (stale(c) && CTX.skills.ai ? "Skill…" : "No skill");
            chip.title = "Click to change this CO's skill";
          };
          chip.addEventListener("click", () => {
            const now = c.skill_text === c.text ? (c.skill || "") : "";
            c.skill = SKILL_CYCLE[(SKILL_CYCLE.indexOf(now) + 1) % SKILL_CYCLE.length];
            c.skill_text = c.text;
            touch();
            paint();
          });
          painters.push(paint);
          paint();
          td.appendChild(chip);
        },
        typed() { painters.forEach(p => p()); },
        left() {}
      };
      coChecks.set(row, api);
      return api;
    }

    function coBlock(row, i, part) {
      const cos = coRows(row);
      if (!cos.length && !CTX.readonly) for (let k = 0; k < 3; k++) cos.push({ text: "", bloom: "" });
      if (!Array.isArray(row.co_po)) row.co_po = [];
      const trs = [];
      const coSkill = CTX.skills ? coSkills(row, cos) : null;
      const h = el("tr", "sh-cot-head");
      ["Course Outcome", "Description", "Bloom’s Taxonomy Level"].forEach(x => h.appendChild(cell("th", null, [x])));
      trs.push(h);
      cos.forEach((c, k) => {
        const tr = el("tr");
        tr.appendChild(cell("td", "sh-con", [`CO ${k + 1}`]));
        const ta = el("textarea", "sh-co-text");
        ta.rows = 2;
        ta.value = c.text || "";
        ta.placeholder = k ? "Analyse … / Evaluate … / Design …" : "Apply … — begin with what the learner will do";
        ta.disabled = !!CTX.readonly;
        const sel = el("select", "sh-co-level");
        sel.setAttribute("aria-label", `Bloom's Taxonomy level of CO ${k + 1}`);
        sel.appendChild(new Option(CTX.readonly ? "—" : "Choose", ""));
        BLOOM.forEach((b, n) => sel.appendChild(new Option(`${n + 1} – ${b}`, String(n + 1))));
        sel.value = c.bloom || "";
        sel.disabled = !!CTX.readonly;
        sel.classList.toggle("is-auto", !!c.auto && !!c.bloom);
        sel.title = c.auto && c.bloom ? "Suggested from the opening verb — change it if needed" : "";
        ta.addEventListener("input", () => {
          c.text = ta.value;
          if (!c.bloom || c.auto) {
            const n = suggestLevel(ta.value);
            if (n) { c.bloom = n; c.auto = true; sel.value = n; sel.classList.add("is-auto"); }
          }
          syncOutcomes(row);
          touch();
          if (coSkill) coSkill.typed();
        });
        sel.addEventListener("change", () => {
          c.bloom = sel.value;
          delete c.auto;
          sel.classList.remove("is-auto");
          sel.title = "";
          touch();
        });
        const tdText = cell("td", "sh-co-desc", [ta]);
        if (coSkill) {
          coSkill.attach(c, tdText);
          ta.addEventListener("blur", () => coSkill.left());
        }
        const tdLevel = cell("td", "sh-co-lv", [sel]);
        if (!CTX.readonly && cos.length > 1) {
          const rm = el("button", "sh-x", "×");
          rm.type = "button";
          rm.title = `Remove CO ${k + 1}`;
          rm.addEventListener("click", () => {
            cos.splice(k, 1);
            row.co_po.splice(k, 1);
            syncOutcomes(row);
            draw(); touch();
          });
          tdLevel.appendChild(rm);
        }
        tr.appendChild(tdText);
        tr.appendChild(tdLevel);
        trs.push(tr);
      });
      if (!CTX.readonly) {
        const tr = el("tr", "sh-mod-foot");
        const td = cell("td", null, [], 3);
        const add = el("button", "btn btn-ghost btn-sm", "+ Add a course outcome");
        add.type = "button";
        add.addEventListener("click", () => { cos.push({ text: "", bloom: "" }); row.co_po.push({}); draw(); touch(); });
        td.appendChild(add);
        tr.appendChild(td);
        trs.push(tr);
      }
      const tb = part("Course Outcomes (COs):", [], "sh-cot");
      const lead = el("tr");
      lead.appendChild(cell("td", "sh-lead", ["At the end of the course, the learner will be able to:"], 3));
      if (coSkill) lead.firstChild.appendChild(skillBar());
      tb.appendChild(lead);
      trs.forEach(tr => tb.appendChild(tr));
      tb.closest("table").dataset.field = "outcomes";
      tb.closest("table").dataset.row = i;
      colWidths(tb.closest("table"), ["92px", "", "240px"]);
    }

    /* CO-PO-PSO Mapping: each CO against the programme's POs and PSOs — the
       ones its Curriculum describes — chosen as 1, 2 or 3 (– for none), and
       the Articulation row, which the department types in itself. */
    function mapBlock(row, i, part) {
      // the Curriculum's POs and PSOs, one column for each box it has: [["PO1", "its description"], …]
      const defs = (CTX.outcome_cols || []).length ? CTX.outcome_cols : [["PO1", ""], ["PSO1", ""]];
      const pos = defs.filter(([c]) => c.startsWith("PO")).map(([c]) => c);
      const psos = defs.filter(([c]) => c.startsWith("PSO")).map(([c]) => c);
      const about = Object.fromEntries(defs);
      const cols = [...pos, ...psos];
      const cos = row.co_table || [];
      if (!Array.isArray(row.co_po)) row.co_po = [];
      while (row.co_po.length < cos.length) row.co_po.push({});
      const edit = !CTX.readonly;
      const trs = [];
      const h = el("tr");
      h.appendChild(cell("th", "sh-map-co", ["CO"]));
      cols.forEach(c => {
        const th = cell("th", "sh-map-h", [c]);
        if (about[c]) th.title = `${c}: ${about[c]}`;      // its description, on hover
        h.appendChild(th);
      });
      trs.push(h);
      const fill = (tr, make) => cols.forEach(c => tr.appendChild(make(c)));
      cos.forEach((_, k) => {
        const m = row.co_po[k] && typeof row.co_po[k] === "object" ? row.co_po[k] : (row.co_po[k] = {});
        const tr = el("tr");
        tr.appendChild(cell("td", "sh-map-co", [`CO${k + 1}`]));
        fill(tr, c => {
          // 1 Low, 2 Medium, 3 High, or – for none
          const sel = el("select", "sh-map-sel");
          sel.setAttribute("aria-label", `CO${k + 1} to ${c}`);
          [["1", "1"], ["2", "2"], ["3", "3"], ["", "–"]].forEach(([v, t]) => sel.appendChild(new Option(t, v)));
          const was = String(m[c] ?? "").trim();
          // a value typed in before the list (2.5, 4 …) stays shown until it is changed
          if (was && !["1", "2", "3", "-", "–"].includes(was)) sel.appendChild(new Option(was, was));
          sel.value = ["-", "–"].includes(was) ? "" : was;
          sel.disabled = !edit;
          sel.addEventListener("change", () => { m[c] = sel.value || "-"; touch(); });
          return cell("td", "sh-map-v", [sel]);
        });
        trs.push(tr);
      });
      // the Articulation of each column, as the department works it out
      if (!row.articulation || typeof row.articulation !== "object" || Array.isArray(row.articulation)) row.articulation = {};
      const at = el("tr", "sh-map-avg");
      at.appendChild(cell("th", "sh-map-co", ["Articulation"]));
      fill(at, c => {
        const box = el("input", "sh-map-in");
        box.type = "text";
        box.inputMode = "decimal";
        box.placeholder = "–";
        box.setAttribute("aria-label", `Articulation of ${c}`);
        box.value = String(row.articulation[c] ?? "");
        box.disabled = !edit;
        box.addEventListener("input", () => {
          const clean = box.value.replace(/[^0-9.]/g, "").replace(/(\..*)\./g, "$1");
          if (clean !== box.value) box.value = clean;
          if (clean === "" || clean === ".") delete row.articulation[c]; else row.articulation[c] = clean;
          touch();
        });
        return cell("td", "sh-map-v", [box]);
      });
      trs.push(at);
      const legend = el("tr");
      legend.appendChild(cell("td", "sh-legend", ["3-High, 2-Medium, 1-Low"], cols.length + 1));
      trs.push(legend);
      if (edit && CTX.outcomes_url) {
        // the columns are the Curriculum's: more (or fewer) are added there
        const described = defs.some(([, t]) => String(t || "").trim());
        const tr = el("tr");
        const td = cell("td", described ? "sh-map-from" : "sh-missing", [], cols.length + 1);
        td.appendChild(el("span", null, described
          ? "The columns are the POs and PSOs of the Curriculum (1.A and 1.B). To add or remove one, do it there. "
          : "Describe the POs and PSOs in the Curriculum (1.A and 1.B) — this mapping has a column for each. "));
        const a = el("a", "btn btn-ghost btn-sm", "POs and PSOs in the Curriculum →");
        a.href = CTX.outcomes_url;
        td.appendChild(a);
        tr.appendChild(td);
        trs.push(tr);
      }
      // CO-PO Mapping when the programme has no PSOs
      const title = defs.some(([n]) => /^PSO/.test(n)) ? "CO-PO-PSO Mapping:" : "CO-PO Mapping:";
      const tb = part(title, trs, "sh-map");
      tb.closest("table").dataset.field = "outcomes";
    }

    function sheet(row, i) {
      // the current Syllabus: the skill mapping is extracted, not shown here
      const wrap = el("section", "sheet-wrap" + (REV ? " rv-mode" : ""));
      wrap.dataset.row = i;
      if (row.course_code) wrap.id = "course-" + String(row.course_code).trim().toUpperCase();
      const cap = el("div", "sheet-cap");
      cap.appendChild(el("span", null, `Course ${i + 1}${row.course_code ? " · " + row.course_code : ""}`));
      if (!CTX.readonly && data.length > 1) {
        const rm = el("button", "btn btn-ghost btn-sm", "Remove");
        rm.type = "button";
        rm.addEventListener("click", () => {
          if (!blank(row) && !window.confirm(`Remove ${row.course_code || "this course"} and its syllabus?`)) return;
          data.splice(i, 1); draw(); touch();
        });
        cap.appendChild(rm);
      }
      wrap.appendChild(cap);
      // the course's steps: content, skill mapping, revision
      if (REV) wrap.appendChild(courseSteps(row));
      if (CTX.skills) {
        // skill mapping, at the top of the course as well as under its modules
        const top = el("div", "sk-top");
        skillTops.set(row, top);
        wrap.appendChild(top);
        paintSkillTop(row);
      }

      const stack = el("div", "sh-stack");
      wrap.appendChild(stack);
      // a heading, then its own bordered box
      const part = (title, kids, cls) => {
        if (title) stack.appendChild(el("p", "sh-part", title));
        const t = el("table", "sheet" + (cls ? " " + cls : ""));
        const tb = el("tbody");
        t.appendChild(tb);
        (kids || []).forEach(k => tb.appendChild(k));
        stack.appendChild(t);
        return tb;
      };
      const block = (lab, name, opt) => {
        const tr = el("tr");
        const td = cell("td", "sh-block", []);
        const head = el("strong", "sh-lab", lab);
        if (opt) head.appendChild(el("span", "sh-opt", " (optional)"));
        td.appendChild(head);
        const box = field(row, i, name);
        td.appendChild(box);
        // its grey wording always shows, so Tab adds it only once the box is pressed
        const def = section.columns.find(c => c.name === name), inp = box.querySelector("textarea") || (box.matches("textarea") ? box : null);
        if (def && def.tab_fill && inp && !CTX.readonly) {
          let pressed = false;
          inp.addEventListener("pointerdown", () => { pressed = true; });
          inp.addEventListener("blur", () => { pressed = false; });
          td.appendChild(tabFill(inp, () => plainSample(def.placeholder), () => true, () => pressed).btn);
        }
        tr.appendChild(td);
        return tr;
      };

      // Course Information: from the course's line of the Curriculum table
      const found = syncInfo(row);
      const auto = (name, text) => {
        const d = el("div", "sh-auto");
        d.dataset.field = name;
        d.dataset.row = i;
        d.textContent = text === undefined || text === null || text === "" ? "—" : String(text);
        d.title = "From the Curriculum table — change it there";
        return d;
      };
      const kv = (...pairs) => {
        const tr = el("tr");
        pairs.forEach(([k, v, span]) => { tr.appendChild(cell("th", "sh-k", [k])); tr.appendChild(cell("td", "sh-v", [v], span)); });
        return tr;
      };
      const codeBox = field(row, i, "course_code");
      const codeIn = codeBox.querySelector("input");
      if (codeIn) codeIn.addEventListener("change", () => draw());       // another course: its information follows
      const rowsInfo = [
        kv(["Course Title", field(row, i, "course_title"), 3]),
        kv(["Course Code", codeBox], ["L-T-P-E", auto("ltpe", row.ltpe)]),
        kv(["Semester", auto("semester", ROMAN[num(row.semester) - 1] || row.semester)],
           ["Contact Hours", auto("teaching_hours", row.teaching_hours)]),
        kv(["Credits", auto("credits", row.credits)], ["CA : ESE", auto("ca_ese", row.ca_ese)]),
      ];
      if (!found && !CTX.readonly) {
        const tr = el("tr");
        const td = cell("td", "sh-missing", [], 4);
        td.appendChild(el("span", null, "Not in the Curriculum table yet — add this course there, and its semester, credits, " +
                                        "L-T-P-E, contact hours and CA : ESE come in by themselves. "));
        td.appendChild(backToTable());
        tr.appendChild(td);
        rowsInfo.push(tr);
      }
      colWidths(part("Course Information:", rowsInfo, "sh-info").closest("table"), ["18%", "32%", "18%", "32%"]);
      // Course Objectives are the programme's Objective (and follow it) until the course writes its own
      const goals = CTX.programme_objectives;
      if (goals && !CTX.readonly && row.objectives !== goals &&
          (row.objectives == null || String(row.objectives).trim() === "" || row.objectives === row._objectives_auto)) {
        row.objectives = row._objectives_auto = goals;
        setTimeout(touch, 0);
      }
      part("", [block("Course Objectives:", "objectives")]);
      coBlock(row, i, part);
      mapBlock(row, i, part);
      // the modules sit in a table of their own
      const mt = el("table", "sheet sh-syl");
      const mtb = el("tbody");
      mt.appendChild(mtb);
      modulesRows(row, i, mtb);
      stack.appendChild(mt);
      if (REV) stack.appendChild(revisionBox(row));
      part("", [block("Text Books:", "text_books"), block("Book References:", "books"),
                block("Web References:", "web_references", true)]);
      part("", [block("Pedagogy:", "pedagogy", true), block("Skill Development Activities:", "skill_activities", true)]);
      if (REV && !CTX.readonly) wrap.appendChild(nextCourseBar(row, i));
      else if (focus && String(row.course_code || "").trim().toUpperCase() === focus) wrap.appendChild(nextBar(row));
      return wrap;
    }

    /* The course's steps, at its top: what is done, what is next. */
    const stepPainters = new Set();
    function courseSteps(row) {
      const box = el("ol", "rv-steps");
      box.setAttribute("aria-label", "This course, step by step");
      const paint = () => {
        box.textContent = "";
        const cl = contentLeft(row);
        const steps = [["Course content", !cl.length, cl.length ? "To do: " + cl.join(", ")
          : `COs, ${MAP_NAME}, modules, books`, cl.length ? contentGo(cl) : null]];
        if (CTX.skills) steps.push(["Skill mapping", skillDone(row), skillDone(row) ? "Acknowledged — view it or extract it again below"
          : skillMapped(row) ? "Extracted — view it, edit it and acknowledge it" : "Extract it, view it and acknowledge it"]);
        steps.push(["Revision", revDone(row), !askable(row) ? "Not revised in this BoS"
          : row.rev_band ? (REVISION_WORDS[row.rev_band] || "") : "Less or greater than 30% changed?"]);
        let current = steps.findIndex(x => !x[1]);
        steps.forEach(([t, ok, hint, go], k) => {
          const li = el("li", "rv-step" + (ok ? " is-done" : k === current ? " is-now" : "") + (go ? " is-go" : ""));
          if (go) {
            // a click takes you to what is left
            li.tabIndex = 0;
            li.setAttribute("role", "button");
            li.title = "Go to it";
            li.addEventListener("click", go);
            li.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
          }
          li.appendChild(el("span", "rv-step-n", ok ? "✓" : String(k + 1)));
          const w = el("span", "rv-step-w");
          w.appendChild(el("strong", null, t));
          w.appendChild(el("span", null, hint));
          li.appendChild(w);
          box.appendChild(li);
        });
      };
      stepPainters.add(paint);
      paint();
      return box;
    }
    const REVISION_WORDS = { major: "Changed more than 30%", minor: "Changed less than 30%" };

    /* Revision, after the skill mapping. Under the modules: "Go to the
       course revision" — greyed out until the skill mapping is extracted. It
       asks: is the change in the course less or greater than 30%? Greater:
       the whole Course Revision table pops up, every module filled in. Less:
       each module takes its % of change beside it, its previous version
       under it. */
    const revBoxes = new WeakMap();
    const mappedOk = r => !CTX.skills || skillAcked(r);
    // less or greater than 30%? — then the revision opens the matching way
    function setBand(row, v) {
      row.rev_band = v;
      fillPrevious(row);
      touch();
      if (v === "major") { openRevision(row); return; }
      draw();
      setTimeout(() => {
        const first = document.querySelector(".sheet-wrap .rv-pct");
        if (first) { first.scrollIntoView({ block: "center", behavior: "smooth" }); first.focus({ preventScroll: true }); }
      }, 50);
    }
    function askBand(row) {
      const shade = el("div", "pf-shade rv-shade");
      const win = el("div", "pf-win rv-ask-win");
      win.setAttribute("role", "dialog");
      win.setAttribute("aria-modal", "true");
      win.setAttribute("aria-label", "Course revision");
      win.appendChild(el("p", "rv-ask-kicker", `Course revision · ${row.course_code || ""} ${row.course_title || ""}`.trim()));
      win.appendChild(el("h3", "rv-ask-q", "Is there any change in your course — less than 30% or greater than 30%?"));
      const p = prevOf(row), none = !hasPrev(row);
      if (none) win.appendChild(el("p", "rv-ask-prev", "No previous version of this course was found in an earlier batch. " +
        "Choose less or greater than 30%, then type its previous version by hand under the modules. " +
        "A new course that is not revised: set Revision: No for it in the Programme structure."));
      if (p) win.appendChild(el("p", "rv-ask-prev", (`Compared with ${p.code || ""} ${p.title || ""}, Batch of ${p.year}` +
        (p.programme ? ` (in ${p.programme})` : "")).replace(/\s+/g, " ")));
      const picks = el("div", "rv-ask-picks");
      [["minor", "Less than 30%", "The modules open: type each module's % of change beside it — its previous version is under it"],
       ["major", "Greater than 30%", "The Course Revision table pops up with every module — previous and revised side by side"]]
        .forEach(([v, t, hint]) => {
          const b = el("button", "rv-band" + (row.rev_band === v ? " is-on" : ""));
          b.type = "button";
          b.dataset.band = v;
          b.appendChild(el("strong", null, t));
          b.appendChild(el("span", null, hint));
          b.addEventListener("click", () => { shut(); setBand(row, v); });
          picks.appendChild(b);
        });
      win.appendChild(picks);
      const cancel = el("button", "btn btn-ghost btn-sm rv-ask-cancel", "Cancel");
      cancel.type = "button";
      win.appendChild(cancel);
      shade.appendChild(win);
      document.body.appendChild(shade);
      requestAnimationFrame(() => shade.classList.add("is-in"));
      setTimeout(() => { const f = picks.querySelector("button"); if (f) f.focus(); }, 120);
      function shut() {
        shade.classList.remove("is-in");
        setTimeout(() => shade.remove(), 250);
        document.removeEventListener("keydown", esc);
      }
      const esc = e => { if (e.key === "Escape") shut(); };
      document.addEventListener("keydown", esc);
      cancel.addEventListener("click", shut);
      shade.addEventListener("click", e => { if (e.target === shade) shut(); });
    }
    function revisionBox(row) {
      const box = el("div", "rv-box");
      revBoxes.set(row, box);
      // repainted as the course changes; the previous version's year, code
      // and title stay put (typed in, they keep the cursor)
      const dyn = el("div", "rv-dyn");
      const prevLine = el("div", "rv-prev-line");
      prevLine.appendChild(el("span", "rv-prev-k", "Previous version"));
      const prevIns = PREV_FIELDS.map(([name, label, hint, size]) => {
        const f = el("label", "rv-prev-f" + (size ? "" : " is-wide"));
        f.appendChild(el("span", null, label));
        const inp = prevInput(row, name, label, hint);
        if (size) inp.size = size;
        f.appendChild(inp);
        prevLine.appendChild(f);
        return [name, inp];
      });
      box.appendChild(dyn);
      box.appendChild(prevLine);
      const paint = () => {
        dyn.textContent = "";
        prevLine.hidden = !(askable(row) && ["major", "minor"].includes(row.rev_band));
        prevIns.forEach(([name, inp]) => { if (document.activeElement !== inp) inp.value = row[name] ?? ""; });
        const p = prevOf(row);
        if (!askable(row)) {
          box.className = "rv-box is-new";
          dyn.appendChild(el("strong", "rv-title", "Course revision"));
          dyn.appendChild(el("span", "rv-say", "The Programme structure says this course is not revised in this BoS (Revision: No)."));
          return;
        }
        const open = mappedOk(row);
        box.className = "rv-box" + (row.rev_band ? " is-" + row.rev_band : "") + (revDone(row) ? " is-done" : "") +
          (open ? "" : " is-locked");
        const head = el("div", "rv-head");
        head.appendChild(el("strong", "rv-title", "Course revision"));
        const yl = row.year_latest || CTX.revision_year || "";
        head.appendChild(el("span", "rv-meta",
          (p ? `Previous version: ${p.code || ""} ${p.title || ""}, Batch of ${p.year}` + (p.programme ? ` (in ${p.programme})` : "")
            : (row.prev_code || row.prev_title) ? `Previous version (typed in): ${row.prev_code || ""} ${row.prev_title || ""}`.trim() +
              (row.year_previous ? `, ${row.year_previous}` : "")
              : hasPrev(row) ? "Previous version typed in by hand" : "No previous version found in an earlier batch" +
                (["major", "minor"].includes(row.rev_band) ? " — type it below" : "")) +
          (yl ? ` · Year of latest revision: ${yl}` : "")));
        dyn.appendChild(head);
        if (!row.rev_band) {
          const acts = el("div", "rv-acts");
          if (!CTX.readonly) {
            const go = el("button", "btn btn-gold rv-go", "Go to the course revision →");
            go.type = "button";
            if (!open) go.disabled = true;
            go.addEventListener("click", () => askBand(row));
            acts.appendChild(go);
          }
          acts.appendChild(el("span", "rv-say", CTX.readonly ? "Not answered yet."
            : open ? "Skill mapping acknowledged — click to answer the revision."
              : CTX.skills && skillMapped(row) ? "View the skill mapping above and acknowledge it first — then this opens."
                : "Extract the skill mapping above, then view and acknowledge it — then this opens."));
          dyn.appendChild(acts);
          return;
        }
        const sum = el("div", "rv-sum");
        sum.appendChild(el("strong", "rv-chip", REVISION_WORDS[row.rev_band] || ""));
        const avg = average(row);
        const n = (row.modules || []).filter(modWritten).length;
        const typed = (row.modules || []).filter(m => modWritten(m) && pctOk(m.pct)).length;
        sum.appendChild(el("span", null, avg === null ? `No module's % of change yet (${n} module${n === 1 ? "" : "s"})`
          : `Average change ${avg}% · ${typed} of ${n} modules`));
        if (avg !== null && ((row.rev_band === "major" && avg <= 30) || (row.rev_band === "minor" && avg > 30))) {
          sum.appendChild(el("span", "rv-warn", row.rev_band === "major"
            ? " — that looks less than 30%: check the answer" : " — that looks more than 30%: check the answer"));
        }
        if (row.rev_band === "major") {
          const t = el("button", "btn btn-gold btn-sm", CTX.readonly ? "View the revision table" : "Open the revision table");
          t.type = "button";
          t.addEventListener("click", () => openRevision(row));
          sum.appendChild(t);
        }
        if (!CTX.readonly) {
          const ch = el("button", "btn btn-ghost btn-sm rv-change", "Change the answer");
          ch.type = "button";
          ch.addEventListener("click", () => askBand(row));
          sum.appendChild(ch);
        }
        dyn.appendChild(sum);
      };
      stepPainters.add(paint);
      paint();
      return box;
    }

    /* Changed more than 30%: the course's Course Revision table, as its own
       page had it — previous and revised side by side, every module filled
       in, the year of latest revision the Syllabus's. */
    function openRevision(row) {
      fillPrevious(row);
      const shade = el("div", "pf-shade rv-shade");
      const win = el("div", "pf-win rv-win");
      win.setAttribute("role", "dialog");
      win.setAttribute("aria-modal", "true");
      win.setAttribute("aria-label", `Course Revision of ${row.course_code || "this course"}`);
      const x = el("button", "pf-x", "×");
      x.type = "button"; x.setAttribute("aria-label", "Close");
      win.appendChild(x);
      win.appendChild(el("h3", "pf-title", `Course Revision — ${row.course_code || ""} ${row.course_title || ""}`));
      win.appendChild(el("p", "rv-pop-say", "Changed more than 30%. Every module is filled in: its previous version and " +
        "this Syllabus's. Check (or type) the previous year, code, title and text, and type each module's % of change."));
      const t = el("table", "rv-table");
      const tb = el("tbody");
      t.appendChild(tb);
      const tr = (...cells) => { const r = el("tr"); cells.forEach(c => r.appendChild(c)); tb.appendChild(r); return r; };
      const th = (txt) => el("th", null, txt);
      const td = (kid, cls) => { const c = el("td", cls || null); if (typeof kid === "string") c.textContent = kid; else if (kid) c.appendChild(kid); return c; };
      const prevHead = th("");
      const paintHead = () => { prevHead.textContent = `Previous${row.year_previous ? " · " + row.year_previous : ""}`; };
      paintHead();
      tr(th(""), prevHead, th(`Revised · ${row.year_latest || CTX.revision_year || "this BoS"}`), th("% change"));
      const now = { year_previous: row.year_latest || CTX.revision_year || "—", prev_code: row.course_code || "—",
                    prev_title: row.course_title || "—" };
      PREV_FIELDS.forEach(([name, label, hint]) =>
        tr(td(label, "rv-k"), td(prevInput(row, name, label, hint, paintHead), "rv-prev-cell"), td(String(now[name])), td("")));
      const avgCell = td("", "rv-avg");
      const paintAvg = () => { const a = average(row); avgCell.textContent = a === null ? "—" : a + "%"; };
      (row.modules || []).forEach((m, k) => {
        if (!m) return;
        const pt = el("textarea", "rv-prev-text");
        pt.rows = 3; pt.value = m.previous ?? ""; pt.placeholder = "The module as the previous batch had it";
        pt.addEventListener("input", () => { m.previous = pt.value; touch(); });
        const pc = el("input", "rv-pct");
        pc.type = "text"; pc.inputMode = "decimal"; pc.value = m.pct ?? ""; pc.placeholder = "%";
        pc.setAttribute("aria-label", `Module ${k + 1}: % of change`);
        pc.addEventListener("input", () => {
          pc.value = pc.value.replace(/[^0-9.]/g, "");
          const v = pc.value === "" ? "" : Math.min(100, Number(pc.value));
          m.pct = v === "" || isNaN(v) ? "" : v;
          touch(); paintAvg();
        });
        if (CTX.readonly) pt.disabled = pc.disabled = true;
        tr(td(`Module ${k + 1}`, "rv-k"), td(pt), td(moduleText(m) || "—", "rv-now"), td(pc));
      });
      tr(td("Average percentage on revision", "rv-k"), td(""), td(""), avgCell);
      paintAvg();
      const scroll = el("div", "rv-scroll");
      scroll.appendChild(t);
      win.appendChild(scroll);
      const foot = el("div", "pf-foot");
      foot.appendChild(el("span", "spacer"));
      const done = el("button", "btn btn-gold", "Done");
      done.type = "button";
      foot.appendChild(done);
      win.appendChild(foot);
      shade.appendChild(win);
      document.body.appendChild(shade);
      requestAnimationFrame(() => shade.classList.add("is-in"));
      // the first box to type: the previous version's year, code or title if blank, else a % of change
      const first = [...win.querySelectorAll(".rv-prev-in")].find(x => !x.value) || win.querySelector(".rv-pct");
      if (first && !CTX.readonly) setTimeout(() => first.focus({ preventScroll: true }), 300);
      const shut = () => {
        shade.classList.remove("is-in");
        setTimeout(() => shade.remove(), 250);
        document.removeEventListener("keydown", esc);
        draw();
        doneCheck(row);
      };
      const esc = e => { if (e.key === "Escape") shut(); };
      document.addEventListener("keydown", esc);
      x.addEventListener("click", shut);
      done.addEventListener("click", shut);
      shade.addEventListener("click", e => { if (e.target === shade) shut(); });
    }

    /* Under each course: done, and on to the next — or what is left. */
    const nextIdx = from => {
      for (let k = 1; k <= data.length; k++) {
        const j = (from + k) % data.length;
        if (codeOf(data[j]) && !courseDone(data[j])) return j;
      }
      return -1;
    };
    function goCourse(j) {
      pick.idx = j; pick.sem = ""; pick.group = ""; query = "";
      draw();
      list.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    /* A course finished (content, skill mapping, revision): every course of
       the Syllabus, done or not, and on to the next one. */
    const shownDone = new WeakSet();
    const shownAlmost = new WeakSet();
    function doneCheck(row) {
      if (!CTX.readonly && REV && !courseDone(row) && skillDone(row) && revDone(row) && !shownAlmost.has(row)) {
        // the skill mapping and the revision answered — the content still lacks something
        shownAlmost.add(row);
        setTimeout(() => { if (!courseDone(row) && !document.querySelector(".pf-shade, .rp-screen")) almostPopup(row); }, 450);
        return;
      }
      if (CTX.readonly || !REV || !courseDone(row) || shownDone.has(row)) return;
      shownDone.add(row);
      setTimeout(() => {
        if (courseDone(row) && !document.querySelector(".pf-shade, .rp-screen")) coursesPopup(row);
      }, 450);
    }
    // where what is left of a course's content is: the CO-PO-PSO Mapping first
    function contentGo(left) {
      const sel = left.includes(MAP_NAME) || left.includes("Articulation") ? "table.sh-map"
        : left.includes("COs") || left.includes("Bloom's levels") ? "table.sh-cot" : "table.sh-syl";
      return () => {
        const t = document.querySelector(".sheet-wrap " + sel) || document.querySelector(sel);
        if (!t) return;
        t.scrollIntoView({ behavior: "smooth", block: "center" });
        t.classList.remove("rv-flash"); void t.offsetWidth; t.classList.add("rv-flash");
        const first = left.includes("Articulation") ? t.querySelector(".sh-map-in") : t.querySelector("select, input, textarea");
        if (first) setTimeout(() => first.focus({ preventScroll: true }), 400);
      };
    }
    function almostPopup(row) {
      const left = contentLeft(row);
      const shade = el("div", "pf-shade rv-shade");
      const win = el("div", "pf-win rv-ask-win rv-almost-win");
      win.setAttribute("role", "dialog");
      win.setAttribute("aria-modal", "true");
      win.setAttribute("aria-label", "One more thing in this course");
      win.appendChild(el("p", "rv-ask-kicker", `${row.course_code || ""} ${row.course_title || ""}`.trim()));
      win.appendChild(el("h3", "rv-ask-q", "Almost done — one more thing."));
      win.appendChild(el("p", "rv-ask-prev", "Skill mapping acknowledged ✓ and revision answered ✓. Still to fill in this course: "
        + left.join(", ") + "."));
      const acts = el("div", "rv-acts rv-acts-c");
      const go = el("button", "btn btn-gold btn-lg", `Fill the ${left[0]} →`);
      go.type = "button";
      go.addEventListener("click", () => { shut(); contentGo(left)(); });
      const later = el("button", "btn btn-ghost btn-lg", "Later");
      later.type = "button";
      later.addEventListener("click", () => shut());
      acts.appendChild(go); acts.appendChild(later);
      win.appendChild(acts);
      shade.appendChild(win);
      document.body.appendChild(shade);
      requestAnimationFrame(() => shade.classList.add("is-in"));
      setTimeout(() => go.focus(), 120);
      function shut() {
        shade.classList.remove("is-in");
        setTimeout(() => shade.remove(), 250);
        document.removeEventListener("keydown", esc);
      }
      const esc = e => { if (e.key === "Escape") shut(); };
      document.addEventListener("keydown", esc);
    }
    function coursesPopup(row) {
      const all = realCourses(), done = all.filter(courseDone).length;
      const i = data.indexOf(row), j = nextIdx(i);
      const shade = el("div", "pf-shade rv-shade");
      const win = el("div", "pf-win rv-ask-win rv-courses-win");
      win.setAttribute("role", "dialog");
      win.setAttribute("aria-modal", "true");
      win.setAttribute("aria-label", "All the courses");
      win.appendChild(el("div", "rv-done-tick", "✓"));
      win.appendChild(el("p", "rv-ask-kicker", `${row.course_code || ""} ${row.course_title || ""}`.trim()));
      win.appendChild(el("h3", "rv-ask-q", "This course is done."));
      win.appendChild(el("p", "rv-ask-prev", done === all.length ? `All ${all.length} courses are done.`
        : `${done} of ${all.length} courses done — on to the next one.`));
      const ul = el("ul", "rv-clist");
      all.forEach(r => {
        const ok = courseDone(r), k = data.indexOf(r);
        const li = el("li");
        const b = el("button", "rv-citem" + (ok ? " is-done" : "") + (r === row ? " is-here" : "") + (k === j ? " is-next" : ""));
        b.type = "button";
        b.appendChild(el("span", "rv-cdot", ok ? "✓" : "○"));
        b.appendChild(el("span", "rp-code", r.course_code || ""));
        b.appendChild(el("span", "rp-name", r.course_title || ""));
        const left = [];
        if (!contentDone(r)) left.push(...contentLeft(r));
        if (!skillDone(r)) left.push(skillLeft(r));
        if (!revDone(r)) left.push("revision");
        b.appendChild(el("span", "rv-cstate", ok ? "Done" : k === j ? "Next" : "To do: " + left.join(", ")));
        b.addEventListener("click", () => { shut(); goCourse(k); });
        li.appendChild(b);
        ul.appendChild(li);
      });
      win.appendChild(ul);
      const acts = el("div", "rv-acts rv-acts-c");
      if (j >= 0) {
        const go = el("button", "btn btn-gold btn-lg rv-next-go", `Next course → ${data[j].course_title || data[j].course_code}`);
        go.type = "button";
        go.addEventListener("click", () => { shut(); goCourse(j); });
        acts.appendChild(go);
      } else {
        cheered = true;
        const sub = el("button", "btn btn-gold btn-lg", "All courses done — Submit the Syllabus");
        sub.type = "button";
        sub.addEventListener("click", () => { shut(); const b = document.getElementById("btn-submit"); if (b) b.click(); });
        acts.appendChild(sub);
      }
      const stay = el("button", "btn btn-ghost btn-lg", "Stay on this course");
      stay.type = "button";
      stay.addEventListener("click", () => shut());
      acts.appendChild(stay);
      win.appendChild(acts);
      shade.appendChild(win);
      document.body.appendChild(shade);
      requestAnimationFrame(() => shade.classList.add("is-in"));
      const first = acts.querySelector(".btn-gold");
      setTimeout(() => { if (first) first.focus(); }, 120);
      const here = ul.querySelector(".is-next");
      if (here) setTimeout(() => here.scrollIntoView({ block: "nearest" }), 150);
      function shut() {
        shade.classList.remove("is-in");
        setTimeout(() => shade.remove(), 250);
        document.removeEventListener("keydown", esc);
      }
      const esc = e => { if (e.key === "Escape") shut(); };
      document.addEventListener("keydown", esc);
    }
    function nextCourseBar(row, i) {
      const bar = el("div", "rv-next");
      const paint = () => {
        bar.textContent = "";
        const ok = courseDone(row);
        const all = realCourses(), done = all.filter(courseDone).length;
        const left = [];
        if (!contentDone(row)) left.push(...contentLeft(row));
        if (!skillDone(row)) left.push(skillLeft(row));
        if (!revDone(row)) left.push("revision");
        bar.className = "rv-next" + (ok ? " is-done" : "");
        bar.appendChild(el("span", "rv-next-say", ok ? `This course is done ✓ · ${done} of ${all.length} courses done`
          : `Still to do here: ${left.join(", ")} · ${done} of ${all.length} courses done`));
        const j = nextIdx(i);
        if (j < 0 && ok) {
          const sub = el("button", "btn btn-gold", "All courses done — Submit the Syllabus");
          sub.type = "button";
          sub.addEventListener("click", () => { const b = document.getElementById("btn-submit"); if (b) b.click(); });
          bar.appendChild(sub);
        } else if (j >= 0) {
          const nx = data[j];
          const go = el("button", "btn " + (ok ? "btn-gold" : "btn-ghost"), `Next course → ${nx.course_title || nx.course_code}`);
          go.type = "button";
          go.addEventListener("click", () => goCourse(j));
          bar.appendChild(go);
        }
      };
      stepPainters.add(paint);
      paint();
      return bar;
    }

    // what is typed: the course's steps, its revision and the counts follow
    let lastDone = -1, rq = 0, cheered = false, wasOk = null;
    const wasDone = new WeakMap();
    function repaintSteps() {
      stepPainters.forEach(fn => { try { fn(); } catch (_) { /* a removed course */ } });
      const all = realCourses(), done = all.filter(courseDone).length;
      // a course just finished here (its last % of change typed, say)
      all.forEach(r => {
        const now = courseDone(r);
        if (wasDone.get(r) === false && now) doneCheck(r);
        wasDone.set(r, now);
      });
      if (done !== lastDone) {
        lastDone = done;
        if (!nav.contains(document.activeElement)) paintNav();
      }
      holdSubmit(all, done);
    }
    const soon = () => { if (!rq) rq = requestAnimationFrame(() => { rq = 0; repaintSteps(); }); };
    if (REV) {
      list.addEventListener("input", soon);
      list.addEventListener("change", soon);
      list.addEventListener("click", soon);
      document.addEventListener("skills:changed", soon);
    }
    // Submit once every course is done; before that it says which is left
    function holdSubmit(all, done) {
      const b = document.getElementById("btn-submit");
      if (!b || !REV || CTX.readonly) return;
      const ok = all.length > 0 && done === all.length;
      b.classList.toggle("rv-wait", !ok);
      b.classList.toggle("rv-ready", ok);
      b.title = ok ? "" : `Finish every course first — ${done} of ${all.length} done`;
      // the last course finished here: a cheer (not on opening a page already done)
      if (ok && wasOk === false && !cheered) {
        cheered = true;
        if (window.BosScreen) window.BosScreen.allDone();
      }
      wasOk = ok;
    }
    if (REV && !CTX.readonly) {
      const b = document.getElementById("btn-submit");
      if (b) b.addEventListener("click", e => {
        const all = realCourses();
        const j = all.length ? nextIdx(-1) : -1;
        if (j < 0) return;
        e.preventDefault();
        e.stopImmediatePropagation();
        const left = all.filter(r => !courseDone(r)).length;
        const r = data[j];
        if (window.Toast) window.Toast.info(`${left} course${left === 1 ? "" : "s"} still to finish. Opening ${r.course_title || r.course_code}.`,
          { title: "Not yet" });
        goCourse(j);
      }, true);
    }

    /* Opened from a course of the Curriculum table: when its syllabus is in,
       on to that course's Course Revision — or back to the table. */
    function nextBar(row) {
      const code = String(row.course_code || "").trim().toUpperCase();
      const bar = el("div", "sheet-next");
      bar.appendChild(backToTable());
      // (the current batch revises each course on this page, under its modules)
      if (!CTX.readonly && IS_BATCH) {
        // named by the course's title (its code when it has none yet)
        const name = String(row.course_title || "").trim() || code;
        const on = el("a", "btn btn-gold btn-sm", `Course Revision of ${name} →`);
        on.title = `Course Revision of ${code}`;
        on.href = IS_BATCH ? "?view=revision#course-" + encodeURIComponent(code)
          : CTX.revision_url + FROM + "#course-" + encodeURIComponent(code);
        on.addEventListener("click", e => {
          if (IS_BATCH && window.__batchView) { e.preventDefault(); window.__batchView("revision", code); }
        });
        bar.appendChild(on);
      }
      return bar;
    }

    /* Semester → course group → course: pick one and only its sheet shows. */
    const MAP = CTX.course_map || {};
    const USE_NAV = String(CTX.key).startsWith("prog_syllabus");
    // an earlier batch's course list, as it stands, says each course's semester and group
    const liveMap = () => {
      const m = {};
      if (IS_BATCH) (state.batch_courses || []).forEach(r => {
        String((r && r.course_code) || "").split("/").map(x => x.trim().toUpperCase()).filter(Boolean)
          .forEach(code => { if (!m[code]) m[code] = { semester: r.semester, group: r.nep_category || "" }; });
      });
      if (IS_BATCH) batchSlotCourses().forEach(([c, slot]) => {
        const code = String(c.course_code).trim().toUpperCase();
        if (!m[code]) m[code] = { semester: slot.semester, group: slot.nep_category || "" };
      });
      return m;
    };
    const nav = el("div", "syl-nav");
    host.insertBefore(nav, list);
    const info = r => {
      const k = String(r.course_code || "").trim().toUpperCase();
      const m = liveMap()[k] || MAP[k] || {};
      return { sem: String(r.semester || m.semester || ""), group: m.group || "Other courses" };
    };
    const isFilled = r => !!(String(r.outcomes || "").trim() && (r.modules || []).some(m => m && String(m.revised || m.title || "").trim()));
    // an earlier batch shows only the semesters Settings asks it for
    const inBatch = r => !IS_BATCH || !BATCH_SEMS.length || BATCH_SEMS.includes(+info(r).sem);
    let pick = { sem: "", group: "", track: "", idx: -1 };
    const wanted = arrived;
    const hit = wanted ? data.findIndex(r => String(r.course_code || "").trim().toUpperCase() === wanted) : -1;
    const first = data.findIndex(inBatch);
    if (hit >= 0) pick = { sem: info(data[hit]).sem, group: info(data[hit]).group, idx: hit };
    else if (first >= 0) pick = { sem: info(data[first]).sem, group: "", idx: first };

    let query = "";
    // the course opened from the Curriculum table, if one was
    let focus = arrived;
    const inPick = (r) => inBatch(r) && (!pick.sem || info(r).sem === pick.sem) && (!pick.group || info(r).group === pick.group) &&
      (!pick.track || trackOf(r) === pick.track) &&
      (!query || `${r.course_code || ""} ${r.course_title || ""}`.toLowerCase().includes(query));
    function paintNav() {
      nav.textContent = "";
      if (!USE_NAV || data.length < 2) { nav.hidden = true; return; }
      nav.hidden = false;
      const row1 = el("div", "syl-nav-row");
      const sems = IS_BATCH && BATCH_SEMS.length ? BATCH_SEMS.map(String)
        : [...new Set(data.map(r => info(r).sem).filter(Boolean))].sort((a, b) => +a - +b);
      const semSel = el("select");
      semSel.setAttribute("aria-label", "Semester");
      semSel.appendChild(new Option("All semesters", ""));
      sems.forEach(x => semSel.appendChild(new Option("Semester " + x, x)));
      semSel.value = pick.sem;
      const groups = [...new Set(data.filter(r => inBatch(r) && (!pick.sem || info(r).sem === pick.sem)).map(r => info(r).group))];
      const grpSel = el("select");
      grpSel.setAttribute("aria-label", "Course category");
      grpSel.appendChild(new Option("All course categories", ""));
      const CAT_LABEL = Object.fromEntries(DIST_GROUPS);
      groups.forEach(g => grpSel.appendChild(new Option(CAT_LABEL[g] || g, g)));
      grpSel.value = groups.includes(pick.group) ? pick.group : "";
      const lab = (t, sel) => { const w = el("label", "syl-nav-field"); w.appendChild(el("span", null, t)); w.appendChild(sel); return w; };
      row1.appendChild(lab("Semester", semSel));
      row1.appendChild(lab("Course category", grpSel));
      // a Track (Professional › Full-Stack …) or a Minor's stream: its courses only
      const tracks = [...new Set(data.filter(inBatch).concat(sourceAll()).map(trackOf).filter(Boolean))].sort();
      let trkSel = null;
      if (tracks.length || pick.track) {
        trkSel = el("select", "syl-nav-track");
        trkSel.setAttribute("aria-label", "Track");
        trkSel.appendChild(new Option("All tracks", ""));
        tracks.forEach(x => trkSel.appendChild(new Option(x, x)));
        trkSel.value = tracks.includes(pick.track) ? pick.track : "";
        row1.appendChild(lab("Track", trkSel));
      }
      const find = el("input", "syl-nav-search");
      find.type = "search";
      find.placeholder = "Search code or title";
      find.value = query;
      find.setAttribute("aria-label", "Search courses by code or title");
      row1.appendChild(lab("Search", find));
      const shown = data.filter(inBatch);
      row1.appendChild(el("span", "syl-nav-count" + (REV && shown.length && shown.every(courseDone) ? " is-done" : ""),
        REV ? `${shown.filter(courseDone).length} of ${shown.length} courses done`
          : `${shown.filter(isFilled).length} of ${shown.length} courses filled`));
      if (CTX.skills) {
        // every course's skill mapping done: check them all in one place
        const mapped = shown.filter(skillAcked);
        const allDone = shown.length > 0 && mapped.length === shown.length;
        row1.appendChild(el("span", "syl-nav-count sk-nav-count" + (allDone ? " is-done" : ""),
          `${mapped.length} of ${shown.length} skill mapping acknowledged`));
        if (allDone) {
          const all = el("button", "btn btn-gold btn-sm", "Check all courses’ skill mapping");
          all.type = "button";
          all.addEventListener("click", () => skillReportAll(shown));
          row1.appendChild(all);
        }
      }
      const structure = document.querySelector(".back-link");
      if (IS_BATCH) {
        const go = el("a", "btn btn-ghost btn-sm", "Check / add in this batch's Curriculum →");
        go.href = "?view=curriculum#sec-batch_courses";
        row1.appendChild(go);
      } else if (structure) {
        const go = el("a", "btn btn-ghost btn-sm", "Check / add in the Programme structure →");
        go.href = structure.href;
        row1.appendChild(go);
      }
      nav.appendChild(row1);
      const choose = () => {
        const first = data.findIndex(inPick);
        pick.idx = first;
        draw();
      };
      semSel.addEventListener("change", () => { pick.sem = semSel.value; pick.group = ""; choose(); });
      find.addEventListener("input", () => {
        query = find.value.trim().toLowerCase();
        if (query) { pick.sem = ""; pick.group = ""; pick.track = ""; }
        const first = data.findIndex(inPick);
        pick.idx = first;
        draw();
        const again = nav.querySelector(".syl-nav-search");
        if (again) { again.focus(); again.setSelectionRange(again.value.length, again.value.length); }
      });
      grpSel.addEventListener("change", () => { pick.group = grpSel.value; choose(); });
      if (trkSel) trkSel.addEventListener("change", () => {
        pick.track = trkSel.value;
        if (pick.track) { pick.sem = ""; pick.group = ""; }   // a track's courses, in every semester
        choose();
      });

      const chips = el("div", "syl-courses");
      data.forEach((r, i) => {
        if (!inPick(r)) return;
        // the current Syllabus: ✓ once the course's content, skill mapping and revision are done
        const ok = REV ? courseDone(r) : isFilled(r) && skillDone(r);
        const b = el("button", "syl-course" + (i === pick.idx ? " is-on" : "") + (ok ? " is-filled" : ""));
        b.type = "button";
        if (REV) b.title = ok ? "Done — content, skill mapping and revision" : "Not done yet";
        b.appendChild(el("span", "syl-course-dot", ok ? "✓" : String(i + 1)));
        if (CTX.skills) {
          // a dot at the top once the course's skill mapping is done
          const done = skillAcked(r);
          const sd = el("span", "sk-course-dot" + (done ? " is-done" : ""));
          sd.title = done ? "Skill mapping done" : "Skill mapping not done yet";
          b.appendChild(sd);
        }
        const t = el("span", "syl-course-text");
        t.appendChild(el("strong", null, r.course_title || "Untitled course"));
        t.appendChild(el("span", null, (r.course_code || "no code") + " · " + info(r).group));
        const trk = trackOf(r);
        if (trk) t.appendChild(el("span", "track-tag", trk));
        b.appendChild(t);
        b.addEventListener("click", () => { pick.idx = i; draw(); list.scrollIntoView({ behavior: "smooth", block: "start" }); });
        chips.appendChild(b);
      });
      // the Track's courses of the Curriculum not in the Syllabus yet: click one to add it
      if (pick.track && !CTX.readonly) {
        const have = new Set(data.map(r => String(r.course_code || "").trim().toUpperCase()));
        sourceAll().filter(p => trackOf(p) === pick.track && !have.has(String(p.course_code || "").toUpperCase()))
          .forEach(p => {
            const b = el("button", "syl-course syl-course-add");
            b.type = "button";
            b.title = "Add this course to the Syllabus";
            b.appendChild(el("span", "syl-course-dot", "+"));
            const t = el("span", "syl-course-text");
            t.appendChild(el("strong", null, p.course_title || "Untitled course"));
            t.appendChild(el("span", null, (p.course_code || "no code") + " · add its syllabus"));
            b.appendChild(t);
            b.addEventListener("click", () => {
              for (let k = data.length - 1; k >= 0; k--) if (blank(data[k])) data.splice(k, 1);
              data.push(Object.assign({}, p));
              pick.idx = data.length - 1;
              draw(); touch();
              list.scrollIntoView({ behavior: "smooth", block: "start" });
            });
            chips.appendChild(b);
          });
      }
      if (!chips.childElementCount) chips.appendChild(el("p", "small muted", "No courses here."));
      nav.appendChild(chips);
    }

    function draw() {
      list.textContent = "";
      stepPainters.clear();
      paintNav();
      if (REV) soon();
      data.forEach((row, i) => {
        // with the picker, only the chosen course's sheet shows
        if (USE_NAV && data.length >= 2 && i !== pick.idx) return;
        list.appendChild(sheet(row, i));
      });
      if (!CTX.readonly) {
        const add = el("button", "btn btn-ghost sheet-add", "+ Add another course");
        add.type = "button";
        add.addEventListener("click", () => {
          data.push({});
          pick = { sem: "", group: "", idx: data.length - 1 };
          draw(); touch();
          list.scrollIntoView({ behavior: "smooth", block: "start" });
        });
        list.appendChild(add);
      }
    }
    host.showRow = () => draw();
    // a module or CO marked: the dots and the count at the top follow
    if (CTX.skills) document.addEventListener("skills:changed", () => {
      if (!nav.contains(document.activeElement)) paintNav();
    });
    if (arrived) host.dataset.arrived = arrived;
    // open one course here — from a course list's Syllabus → on this page:
    // added from the list if it is not here yet, chosen, and scrolled to
    window.__openSheet = code => {
      code = String(code || "").toUpperCase();
      focus = code;
      let i = data.findIndex(r => String(r.course_code || "").trim().toUpperCase() === code);
      if (i < 0) {
        const src = sourceOne(code);
        if (!src || CTX.readonly) return;
        for (let k = data.length - 1; k >= 0; k--) if (blank(data[k])) data.splice(k, 1);
        data.push(Object.assign({}, src));
        i = data.length - 1;
        touch();
        note.textContent = `Added ${src.course_code} — fill in its syllabus below.`;
      }
      pick = { sem: info(data[i]).sem, group: info(data[i]).group, idx: i };
      query = "";
      draw();
      const target = document.getElementById("course-" + code) || list;
      window.scrollTo({ top: target.getBoundingClientRect().top + window.scrollY - 90, behavior: "smooth" });
      target.classList.add("is-flash");
      setTimeout(() => target.classList.remove("is-flash"), 1900);
    };
    draw();
  }

  // -------------------------------------------------------- revision tables
  /* Course Revision as the syllabus revision document has it: one
     module-wise table per course — year, title and code before and after,
     each module's previous and revised text with its % change, and the
     average. "Fill in all courses" brings every course of the current batch
     syllabus with its modules, and the previous ones from the latest earlier
     batch, so the percentages work themselves out. */
  // back to the Curriculum table a course was opened from
  function backToTable() {
    const a = el("a", "btn btn-ghost btn-sm", "← Back to the Curriculum table");
    a.href = IS_BATCH ? "?view=curriculum#sec-batch_courses"
      : (document.querySelector(".back-link") || {}).href || CTX.urls.dept_info || "#";
    return a;
  }

  // a syllabus module as the revision table shows it: "Title (12 Hrs) — content"
  const moduleText = m => {
    const head = String(m.title || "").trim(), hrs = String(m.hours ?? "").trim();
    const first = head + (hrs ? ` (${hrs} Hrs)` : "");
    return [first, String(m.revised || "").trim()].filter(Boolean).join(" — ");
  };
  /* An earlier batch's courses for its own Course Revision: each course of
     its Syllabus (then any of its Curriculum not there yet), in its
     semesters, with the modules as the batch studied them on both sides to
     start — the department changes the revised side. */
  function batchRevisionRows() {
    const year = String(STAGE.batch || "").slice(0, 4);
    const semOf = code => ((batchCourses().find(p => String(p.course_code).toUpperCase() === code) || {}).semester);
    const out = [], seen = new Set();
    const add = (c, mods) => {
      const code = String(c.course_code || "").trim().toUpperCase();
      if (!code || seen.has(code)) return;
      const sem = c.semester || semOf(code);
      if (BATCH_SEMS.length && sem && !BATCH_SEMS.includes(num(sem))) return;
      seen.add(code);
      const row = { course_code: c.course_code, course_title: c.course_title || "",
                    prev_code: c.course_code, prev_title: c.course_title || "" };
      if (sem) row.semester = sem;
      if (/^\d{4}$/.test(year)) row.year_previous = year;
      if (CTX.revision_year) row.year_latest = CTX.revision_year;
      const texts = (mods || []).filter(Boolean).map(moduleText).filter(Boolean);
      if (texts.length) row.modules = texts.map(t => ({ previous: t, revised: t }));
      out.push(row);
    };
    (Array.isArray(state.courses) ? state.courses : []).forEach(c => c && add(c, c.modules));
    batchCourses().forEach(c => add(c, []));
    return out;
  }

  function renderRevisionCourses(section, host) {
    const data = rows(section.key);
    if (!data.length && !CTX.readonly && !IS_BATCH) data.push({});
    // where its courses come from: the syllabi — or, on an earlier batch, that batch's own
    const fillRows = () => IS_BATCH ? batchRevisionRows() : (CTX.fill || []);
    const C = Object.fromEntries(section.columns.map(c => [c.name, c]));
    const blank = r => !String(r.course_code || "").trim() && !String(r.course_title || "").trim()
      && !(r.modules || []).some(m => m && (m.previous || m.revised));
    const top = el("div", "sheet-bar");
    const note = el("span", "sheet-note");
    note.setAttribute("role", "status");
    host.appendChild(top);
    const list = el("div", "rv-list");
    host.appendChild(list);

    // arriving from a course row's "Revision →": add that course if it is not here yet
    // (an earlier batch opens it in place, below)
    // the course opened from the Curriculum table (or its syllabus), if one was
    let focus = !IS_BATCH && location.hash.startsWith("#course-") ? decodeURIComponent(location.hash.slice(8)).toUpperCase() : "";
    const srcFor = want => {
      const m = (CTX.course_map || {})[want];
      return fillRows().find(p => String(p.course_code).toUpperCase() === want)
        || (m ? { course_code: want, course_title: m.title || "", semester: m.semester || "" } : null);
    };
    if (!CTX.readonly && !IS_BATCH && location.hash.startsWith("#course-")) {
      const want = decodeURIComponent(location.hash.slice(8)).toUpperCase();
      const have = new Set(data.map(r => String(r.course_code || "").trim().toUpperCase()));
      const src = srcFor(want);
      if (want && src && !have.has(want)) {
        for (let k = data.length - 1; k >= 0; k--) if (blank(data[k])) data.splice(k, 1);
        data.push(JSON.parse(JSON.stringify(src)));
        setTimeout(() => { touch(); note.textContent = `Added ${src.course_code} — enter the % change for each module.`; }, 0);
      }
    }
    if (!CTX.readonly && (IS_BATCH || (CTX.fill || []).length)) {
      const fb = el("button", "btn btn-ghost btn-sm",
        IS_BATCH ? "Fill in all courses from this batch's Syllabus" : "Fill in all courses from the syllabi");
      fb.type = "button";
      fb.title = IS_BATCH ? "Every course of this batch, its modules as the batch studied them — then change the revised side"
        : "Revised modules from the current batch syllabus, previous ones from the latest earlier batch";
      fb.addEventListener("click", () => {
        const have = new Set(data.map(r => String(r.course_code || "").trim().toUpperCase()));
        const add = fillRows().filter(p => !have.has(String(p.course_code).toUpperCase()));
        if (!add.length) {
          note.textContent = IS_BATCH && !fillRows().length ? "List this batch's courses in its Curriculum first."
            : "Every course is already here.";
          return;
        }
        for (let k = data.length - 1; k >= 0; k--) if (blank(data[k])) data.splice(k, 1);
        add.forEach(p => data.push(JSON.parse(JSON.stringify(p))));
        draw(); touch();
        note.textContent = `Added ${add.length} course${add.length === 1 ? "" : "s"} — enter the % change for each module.`;
      });
      top.appendChild(fb);
    }
    top.appendChild(note);

    function input(row, name) {
      const c = C[name];
      const holder = el("label", "rv-in");
      holder.dataset.field = name;
      holder.appendChild(el("span", null, c.label));
      const i = makeInput(c, row[name], v => { row[name] = v; touch(); });
      holder.appendChild(i);
      attachLiveCheck(i, c, holder);
      return [holder, i];
    }

    function course(row, i) {
      const wrap = el("section", "rv-course");
      wrap.dataset.row = i;
      // an earlier batch's page holds its syllabus sheets too: their ids stay theirs
      if (row.course_code) wrap.id = (IS_BATCH ? "revision-" : "course-") + String(row.course_code).trim().toUpperCase();
      const head = el("div", "rv-course-head");
      head.appendChild(el("span", "rv-course-no", String(i + 1).padStart(2, "0")));
      const [hc, ic] = input(row, "course_code");
      const [ht, it] = input(row, "course_title");
      const [hs] = input(row, "semester");
      head.appendChild(hc); head.appendChild(ht); head.appendChild(hs);
      const trk = trackOf(row);
      if (trk) head.appendChild(el("span", "track-tag", trk));
      if (!CTX.readonly && data.length > 1) {
        const rm = el("button", "btn btn-ghost btn-sm", "Remove");
        rm.type = "button";
        rm.addEventListener("click", () => {
          if (!blank(row) && !window.confirm(`Remove ${row.course_code || "this course"} from the revision?`)) return;
          data.splice(i, 1); draw(); touch();
        });
        head.appendChild(rm);
      }
      wrap.appendChild(head);
      let table = revisionTable(C.modules, row, () => touch());
      wrap.appendChild(table);
      // the revised side of the table shows the course's code and title
      const redraw = () => {
        const t = revisionTable(C.modules, row, () => touch());
        table.replaceWith(t); table = t;
      };
      ic.addEventListener("change", redraw);
      it.addEventListener("change", redraw);
      if (focus && String(row.course_code || "").trim().toUpperCase() === focus) {
        if (!CTX.readonly && !syllabusFilled(focus)) {
          // it can be revised now, but its syllabus is still to add
          const warn = el("div", "rv-nosyl");
          warn.setAttribute("role", "status");
          warn.appendChild(el("span", null, "Syllabus not added yet. Add the syllabus and proceed with the revision."));
          const go = el("a", null, "Add its syllabus →");
          go.href = IS_BATCH ? "?view=syllabus#course-" + encodeURIComponent(focus)
            : (currentSyllabus() || "#") + "?from=" + encodeURIComponent(CTX.key) + "#course-" + encodeURIComponent(focus);
          go.addEventListener("click", e => { if (IS_BATCH) { e.preventDefault(); toSyllabus(focus); } });
          warn.appendChild(go);
          wrap.insertBefore(warn, head.nextSibling);
        }
        const bar = el("div", "sheet-next");
        bar.appendChild(backToTable());
        wrap.appendChild(bar);
      }
      return wrap;
    }

    function draw() {
      list.textContent = "";
      data.forEach((row, i) => list.appendChild(course(row, i)));
      if (!CTX.readonly) {
        const add = el("button", "btn btn-ghost sheet-add", "+ Add another course");
        add.type = "button";
        add.addEventListener("click", () => { data.push({}); draw(); touch(); });
        list.appendChild(add);
      }
      refresh();
    }
    host.showRow = () => draw();
    // arriving for a course whose syllabus is not added yet: an alert at the top
    const tellNoSyllabus = code => {
      if (CTX.readonly || !code || syllabusFilled(code) || !window.Toast) return;
      const row = data.find(r => String(r.course_code || "").trim().toUpperCase() === code) || {};
      window.Toast.warning(`${row.course_title || code}: add the syllabus and proceed with the revision.`,
                           { title: "Syllabus not added yet", timeout: 10000, onClick: () => toSyllabus(code) });
    };
    if (focus) setTimeout(() => tellNoSyllabus(focus), 500);
    // open one course here — from a course list's Revision → on an earlier
    // batch: added from its Syllabus if it is not here yet, and scrolled to
    window.__openRevision = code => {
      code = String(code || "").toUpperCase();
      focus = code;
      let i = data.findIndex(r => String(r.course_code || "").trim().toUpperCase() === code);
      if (i < 0) {
        const src = srcFor(code);
        if (!src || CTX.readonly) return;
        for (let k = data.length - 1; k >= 0; k--) if (blank(data[k])) data.splice(k, 1);
        data.push(JSON.parse(JSON.stringify(src)));
        touch();
        note.textContent = `Added ${src.course_code} — change its revised modules below.`;
      }
      draw();
      const target = document.getElementById("revision-" + code) || document.getElementById("course-" + code) || list;
      window.scrollTo({ top: target.getBoundingClientRect().top + window.scrollY - 90, behavior: "smooth" });
      tellNoSyllabus(code);
      target.classList.add("is-flash");
      setTimeout(() => target.classList.remove("is-flash"), 1900);
    };
    draw();
  }

  // ------------------------------------------------------------------ expand
  /* A wide table is easier to fill in on the whole screen. Expand lifts the
     section itself into a large pop-up — the same inputs, still saving as
     you type — and Close (or Esc) puts it back where it was. */
  const WIDE_SECTIONS = ["table", "law_po", "credit_distribution", "credit_matrix", "revision_summary"];
  let expanded = null;

  function expandable(block, heading, title) {
    heading.classList.add("has-expand");
    const btn = el("button", "btn btn-ghost btn-sm sec-expand");
    btn.type = "button";
    btn.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
    btn.appendChild(el("span", null, "Expand"));
    btn.setAttribute("aria-label", `Expand ${title}`);
    btn.addEventListener("click", () => (expanded ? collapse() : expand(block, title, btn)));
    heading.appendChild(btn);
  }

  function expand(block, title, btn) {
    const holder = el("div", "sec-holder");
    block.replaceWith(holder);
    const pop = el("div", "sec-pop");
    pop.setAttribute("role", "dialog");
    pop.setAttribute("aria-modal", "true");
    pop.setAttribute("aria-label", title);
    const panel = el("div", "sec-pop-panel");
    const head = el("div", "sec-pop-head");
    head.appendChild(el("strong", null, title));
    head.appendChild(el("span", "sec-pop-hint", "Changes save as you type · Esc to close"));
    const close = el("button", "btn btn-gold btn-sm", "Close");
    close.type = "button";
    close.addEventListener("click", collapse);
    head.appendChild(close);
    const body = el("div", "sec-pop-body");
    body.appendChild(block);
    panel.appendChild(head);
    panel.appendChild(body);
    pop.appendChild(el("div", "sec-pop-backdrop"));
    pop.appendChild(panel);
    document.body.appendChild(pop);
    document.body.classList.add("fv-open");
    btn.querySelector("span").textContent = "Collapse";
    expanded = { block, holder, pop, btn };
    close.focus();
  }

  function collapse() {
    if (!expanded) return;
    const { block, holder, pop, btn } = expanded;
    holder.replaceWith(block);
    pop.remove();
    document.body.classList.remove("fv-open");
    btn.querySelector("span").textContent = "Expand";
    expanded = null;
    btn.focus();
  }

  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && expanded && !document.querySelector(".file-viewer:not([hidden])")) collapse();
  });

  // ------------------------------------------------------------------ render

  /* One row per document, in order, each opened with a click to upload.
     Closed, a row still says where it stands: not uploaded, uploaded (how
     many), the keyword check, a form with blanks. The first required one
     still missing is opened for you. */
  function docStatus(f, v) {
    const vals = (Array.isArray(v) ? v : [v]).filter(x => x && x.name);
    if (!vals.length) return f.required ? ["is-todo", "Not uploaded"] : ["is-opt", "Optional"];
    const bad = vals.find(x => x.match && x.match.template &&
      ((x.match.template.blank || []).length || (x.match.template.half || []).length || x.match.template.placeholders));
    if (bad) return ["is-warn", "Uploaded · some categories blank"];
    const wrong = vals.find(x => x.match && x.match.looks_like);
    if (wrong) return ["is-bad", "Looks like " + wrong.match.looks_like];
    const miss = vals.find(x => x.match && x.match.status === "miss");
    if (miss) return ["is-warn", "Keywords do not match"];
    const weak = vals.find(x => x.match && x.match.status === "weak");
    const n = vals.length > 1 ? ` (${vals.length} files)` : "";
    if (weak) return ["is-warn", "Uploaded" + n + " · few keywords"];
    return ["is-ok", "Uploaded" + n + " ✓"];
  }

  function accordion(section, grid, made) {
    grid.classList.add("acc");
    let opened = false;
    made.forEach(([f, b], i) => {
      const d = el("details", "acc-item");
      const sum = el("summary", "acc-head");
      sum.appendChild(el("span", "acc-n", String(i + 1)));
      const t = el("span", "acc-title", f.label);
      if (f.required) t.appendChild(el("span", "req", " *"));
      sum.appendChild(t);
      if (f.template) {
        // the reference template, right on the row, without opening it
        const tpl = el("a", "acc-tpl", "⤓ Template");
        tpl.href = CTX.urls.static + f.template;
        tpl.setAttribute("download", "");
        tpl.title = "Download the template for reference (Word)";
        tpl.addEventListener("click", e => e.stopPropagation());
        sum.appendChild(tpl);
      }
      const chip = el("span", "acc-chip");
      sum.appendChild(chip);
      sum.appendChild(el("span", "acc-caret", "›"));
      d.appendChild(sum);
      const body = el("div", "acc-body");
      // the row's own "Template" button is enough: no second link inside
      if (f.template) b.querySelectorAll(".tpl-link").forEach(x => x.remove());
      b.replaceWith(d);
      body.appendChild(b);
      d.appendChild(body);
      const paint = () => {
        const [cls, words] = docStatus(f, (state[section.key] || {})[f.name]);
        chip.className = "acc-chip " + cls;
        chip.textContent = words;
        d.classList.toggle("is-done", cls === "is-ok");
      };
      paint();
      refreshers.push(paint);
      if (!opened && !CTX.readonly && f.required && chip.classList.contains("is-todo")) { d.open = true; opened = true; }
    });
  }

  function render() {
    root.textContent = "";
    if (!STAGE.sections || !STAGE.sections.length) {
      const note = el("div", "alert alert-warning");
      note.appendChild(el("div", null,
        "This stage has no fields to fill in. Tell the Office of Academic Affairs if that looks wrong."));
      root.appendChild(note);
      return;
    }
    STAGE.sections.forEach(section => {
      if (section.hidden) return;        // filled from elsewhere on the page
      const block = el("div", "section-block");
      block.id = `sec-${section.key}`;
      const h = el("h3", null, section.title);
      if (section.title) block.appendChild(h);
      if (WIDE_SECTIONS.includes(section.type) && !["cards", "sheet"].includes(section.display) && section.title) expandable(block, h, section.title);
      if (section.help) {
        const help = autoNote(el("div", "section-help", section.help));
        // Pre-BoS and BoS Documents: Bo, the portal's mascot, beside the uploads, waving
        if (window.Bo && ["pre_bos", "bos_documents"].includes(CTX.key) && (section.fields || []).some(f => f.type === "file")
            && !document.querySelector(".upload-mascot")) {
          help.classList.add("has-mascot");
          const img = window.Bo.make(0, { cls: "upload-mascot" });
          setTimeout(() => window.Bo.wave(img), 600);
          help.appendChild(img);
        }
        block.appendChild(help);
      }
      (section.links || []).forEach(l => {
        const a = el("a", "section-link", `${l.label} →`);
        a.href = CTX.urls.stage.replace("__stage__", l.stage);
        block.appendChild(a);
      });

      if (section.type === "table" && section.display === "sheet") {
        renderSheets(section, block);
      } else if (section.type === "table" && section.display === "revision") {
        renderRevisionCourses(section, block);
      } else if (section.type === "table" && section.display === "cards") {
        renderRowCards(section, block);
      } else if (section.type === "table") {
        renderTable(section, block);
      } else if (section.type === "credit_matrix") {
        renderCreditMatrix(section, block);
      } else if (section.type === "revision_summary") {
        renderRevisionSummary(section, block);
      } else if (section.type === "credit_distribution") {
        renderCreditDistribution(section, block);
      } else if (section.type === "law_po") {
        renderLawPo(section, block);
      } else if (section.type === "programme_list") {
        renderProgrammeList(section, block);
      } else if (section.display === "cards") {
        renderCards(section, block);
      } else {
        const grid = el("div", "fields-grid");
        const made = [];
        state[section.key] = state[section.key] || {};
        section.fields.forEach(f => {
          if (f.hidden) return;              // kept in the record, not shown
          // a UG programme's degree is not asked: unless it has one, its structure
          // says — courses in semesters 7–8 make it 4-year, else 3-year
          if (f.name === "degree_level" && CTX.key === "prog_curriculum" && !IS_PG) {
            const d = state[section.key];
            // one flow: no 3-year / Honours degree is worked out from it
            if (FLOW) {
              if (!CTX.readonly && d._degree_auto && d.degree_level) { d._degree_auto = false; setVal(section.key, "degree_level", ""); }
              return;
            }
            const sems = (state.semester_structure || []).filter(r => r && num(r.semester) !== null);
            if (!CTX.readonly && sems.length && (!d.degree_level || d._degree_auto)) {
              const want = sems.some(r => num(r.semester) > 6) ? "UG - 4 Year (Honours with Research)" : "UG - 3 Year";
              if (d.degree_level !== want || !d._degree_auto) {
                d._degree_auto = true;
                setVal(section.key, "degree_level", want);
              }
            }
            return;
          }
          // standard wording is the placeholder: an empty box means "use it".
          // Wording the department put in (Tab) is its own text, and stays.
          if (f.prefill_text && f.type !== "fixed") {
            // never "required" on the page: empty is a valid answer here
            f = Object.assign({}, f, { placeholder: f.prefill_text, required: false });
            if (f.name === "award" && /in the programme/.test(f.prefill_text)) {
              f.placeholder_fn = () => awardWording(f.prefill_text);
              f.placeholder = f.placeholder_fn();
            }
            // item 12 of an old draft, before it named the programme: the grey text does
            if (!CTX.readonly && f.placeholder !== f.prefill_text && String(state[section.key][f.name] || "").trim() === f.prefill_text.trim()) {
              state[section.key][f.name] = "";
            }
          }
          if (f.derive_from) f = Object.assign({}, f, { required: false });
          const b = fieldBlock(f, state[section.key][f.name], v => {
            setVal(section.key, f.name, v);
            // the credit check follows the degree: save, then reopen with it
            if (f.reload_on_change) { reloadAfterSave = true; clearTimeout(saveTimer); save(); }
          });
          if (f.derive_from && b._input) {
            // filled from other fields on the page (item 9 from the programme
            // name and specialisation) until the department types its own
            const TAGS = { "UG - 3 Year": "3 Years", "UG - 4 Year (Honours)": "Honours",
                           "UG - 4 Year (Honours with Research)": "Honours with Research" };
            const read = ref => {
              const [sec, name] = ref.split(".");
              const raw = (state[sec] || {})[name];
              if (Array.isArray(raw)) {
                const ns = raw.map(x => String(x || "").trim()).filter(Boolean);
                return ns.length && !LAW ? "Minors: " + ns.join(" / ") : "";
              }
              const v = String(raw || "").trim();
              const tag = CTX.no_degree_tag ? "" : TAGS[(state.details || {}).degree_level];   // FET: no Honours with Research
              // the programme carries the degree chosen after semester 6
              return name === "programme_name" && tag
                ? v.replace(/\s*\((?:[^()]*hon(?:ou)?r?s[^()]*|\s*\d\s*years?\s*)\)\s*$/i, "") + ` (${tag})` : v;
            };
            const make = () => f.derive_from.map(read).filter(Boolean).join(" — ");
            const example = f.placeholder || "";
            // worked out from the programme, shown as the placeholder; a value
            // that is just the worked-out text is cleared back to placeholder
            const cur0 = String(state[section.key][f.name] || "").trim();
            if (!CTX.readonly && cur0 && cur0 === make()) { state[section.key][f.name] = ""; b._input.value = ""; }
            refreshers.push(() => {
              b._input.placeholder = make() || example;
            });
          }
          if (f.count && b._input) {
            // "No. of courses with major revisions" and the like count themselves
            const c = f.count;
            refreshers.push(() => {
              const n = rows(c.section).filter(r => r && r[c.field] === c.value).length;
              state[section.key][f.name] = n;
              b._input.value = String(n);
            });
          }
          if (f.unless) {
            // shown only while the box it depends on is not ticked (PSOs not applicable)
            const on = v => v === true || v === "true" || v === "on" || v === 1 || v === "1" || v === "Yes";
            const sync = () => { b.hidden = on((state[section.key] || {})[f.unless]); };
            sync();
            refreshers.push(sync);
          }
          grid.appendChild(b);
          made.push([f, b]);
        });
        block.appendChild(grid);
        if (section.display === "accordion") accordion(section, grid, made);
      }
      root.appendChild(block);
    });
  }

  // ------------------------------------------------------- save / check / submit

  let saveTimer = null;
  let dirty = false;
  let reloadAfterSave = false;
  // every change counts up; a save that comes back clears "unsaved" only if
  // nothing changed while it was on its way
  let edits = 0;
  let saving = null;
  let leftWith = -1;

  /* What is not saved yet is also kept in this tab as the page goes: a quick
     reload (or Back) can open the page before that save is in, and then
     takes it from here and saves it again. */
  const COPY = "bos-unsaved:" + ((CTX.urls || {}).save || location.pathname);
  function keepCopy() {
    try { sessionStorage.setItem(COPY, JSON.stringify({ at: Date.now(), state: state })); } catch (_) { /* full or blocked */ }
  }
  function dropCopy() {
    try { sessionStorage.removeItem(COPY); } catch (_) { /* fine */ }
  }

  function refresh() {
    refreshers.forEach(fn => { try { fn(); } catch (_) { /* never block typing */ } });
  }

  function touch() {
    refresh();
    dirty = true;
    edits++;
    saveNote.textContent = "Unsaved changes";
    saveNote.className = "save-note";
    clearTimeout(saveTimer);
    saveTimer = setTimeout(save, 800);
    remember();
  }

  /* Undo / Redo: the page as it was a moment after each change (one step per
     pause in typing, the last 50). Going back or forward puts that page back
     in place and saves it, like any other change. Two arrows in the bar at
     the top (greyed out while there is nothing to undo or redo); Ctrl+Z, and Ctrl+Y or
     Ctrl+Shift+Z, do the same outside a text box (a text box keeps the
     browser's own undo of what is typed in it). A Replicate or the sample
     data can be undone too. */
  const UNDO_MAX = 50, UNDO_CHARS = 12e6;
  const MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");
  let past = [], future = [], current = null, undoTimer = null, restoring = false, undoBar = null;
  const snapshot = () => { try { return JSON.stringify(state); } catch (_) { return null; } };
  function commit() {
    clearTimeout(undoTimer);
    undoTimer = null;
    const now = snapshot();
    if (now === null || now === current) return;
    if (current !== null) {
      past.push(current);
      let size = past.reduce((n, x) => n + x.length, 0);
      while (past.length > UNDO_MAX || (past.length > 1 && size > UNDO_CHARS)) size -= past.shift().length;
    }
    current = now;
    future = [];
    paintUndo();
  }
  // a change: one step once the typing pauses
  function remember() {
    if (restoring || CTX.readonly) return;
    clearTimeout(undoTimer);
    undoTimer = setTimeout(commit, 600);
  }
  // a big change all at once (sample data, a copy): its own step, now
  function stamp() { if (!restoring && !CTX.readonly) commit(); }
  function travel(snap, said) {
    const y = window.scrollY;
    const shown = document.querySelector(".sheet-wrap[id^='course-']");
    const code = shown ? shown.id.slice(7) : "";
    const hid = [...document.querySelectorAll(".section-block[hidden]")].map(b => b.id);
    clearTimeout(saveTimer);
    restoring = true;
    let opened = false;
    try {
      Object.keys(state).forEach(k => delete state[k]);
      Object.assign(state, JSON.parse(snap));
      render();
      hid.forEach(id => { const b = document.getElementById(id); if (b) b.hidden = true; });
      refresh();
      // the course that was open stays open, if it is still there
      const esc = code.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      if (code && !document.getElementById("course-" + code) && window.__openSheet &&
          new RegExp('"course_code"\\s*:\\s*"\\s*' + esc + '\\s*"', "i").test(snap)) {
        window.__openSheet(code);
        opened = true;
      }
    } finally { restoring = false; }
    if (!opened) { window.scrollTo(0, y); requestAnimationFrame(() => window.scrollTo(0, y)); }
    dirty = true;
    edits++;
    saveNote.textContent = said + " · saving…";
    saveNote.className = "save-note";
    saveTimer = setTimeout(save, 500);
  }
  function undo() {
    if (undoTimer) commit();
    if (!past.length) return;
    future.push(current);
    current = past.pop();
    travel(current, "Undone");
    paintUndo();
  }
  function redo() {
    if (undoTimer) commit();
    if (!future.length) return;
    past.push(current);
    current = future.pop();
    travel(current, "Redone");
    paintUndo();
  }
  const ARROW = {
    undo: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/></svg>',
    redo: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 14 5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/></svg>'
  };
  let undoBtn = null, redoBtn = null;
  // the two arrows, at the start of the bar's right side (where there is no bar: the keys alone)
  function paintUndo() {
    if (CTX.readonly) return;
    if (!undoBar) {
      const top = document.querySelector(".erp-right");
      if (!top) return;
      undoBar = el("div", "bos-undo");
      undoBar.setAttribute("role", "toolbar");
      undoBar.setAttribute("aria-label", "Undo and redo");
      const key = MAC ? "⌘" : "Ctrl+";
      const make = (kind, label, keys, aria, fn) => {
        const b = el("button", "bos-undo-" + kind);
        b.type = "button";
        b.innerHTML = ARROW[kind];
        b.title = `${label} (${keys})`;
        b.setAttribute("aria-label", label);
        b.setAttribute("aria-keyshortcuts", aria);
        b.addEventListener("click", fn);
        return b;
      };
      undoBtn = make("undo", "Undo", key + "Z", MAC ? "Meta+Z" : "Control+Z", undo);
      redoBtn = make("redo", "Redo", MAC ? "⇧⌘Z" : "Ctrl+Y", MAC ? "Meta+Shift+Z" : "Control+Y Control+Shift+Z", redo);
      undoBar.appendChild(undoBtn);
      undoBar.appendChild(redoBtn);
      top.insertBefore(undoBar, top.firstChild);
    }
    undoBtn.disabled = !past.length;
    redoBtn.disabled = !future.length;
  }
  if (!CTX.readonly) document.addEventListener("keydown", e => {
    if (!(e.ctrlKey || e.metaKey) || e.altKey || e.defaultPrevented) return;
    const k = (e.key || "").toLowerCase();
    const back = k === "z" && !e.shiftKey, fwd = k === "y" || (k === "z" && e.shiftKey);
    if (!back && !fwd) return;
    const t = e.target;
    const typing = t && (t.isContentEditable || t.tagName === "TEXTAREA" || (t.tagName === "INPUT" &&
      /^(text|number|email|url|search|tel|password|date|time|month|week|datetime-local)$/i.test(t.type || "text")));
    if (typing) return;
    // not under a dialog, a pop-up or the Replicate animation (nor while its pen writes)
    if (document.querySelector("dialog[open], .bra, .rv-modal, .sec-pop, .file-viewer, .rp-screen, .pf-shade")) return;
    if (document.documentElement.classList.contains("bw-writing")) return;
    e.preventDefault();
    if (back) undo(); else redo();
  });

  /* Saved on its own, a moment after each change. One save at a time: what
     changes while one is on its way goes with the next. Leaving the page,
     the save is sent so that it still arrives as the page closes. Resolves
     true once everything is saved. */
  function save(leaving) {
    if (CTX.readonly) return Promise.resolve(true);
    if (saving && leaving !== true) return saving.then(() => save());
    if (!dirty) return Promise.resolve(true);
    if (leaving === true && leftWith === edits) return saving || Promise.resolve(true);   // sent already
    if (leaving === true) { leftWith = edits; keepCopy(); }
    clearTimeout(saveTimer);
    const sent = edits;
    const body = JSON.stringify(state);
    const keepalive = leaving === true && new Blob([body]).size < 60000;
    saveNote.textContent = "Saving…";
    saveNote.className = "save-note saving";
    const p = fetch(CTX.urls.save, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: body,
      keepalive: keepalive
    }).then(r => r.json()).then(j => {
      if (j.ok) {
        if (edits === sent) {
          dirty = false;
          // the copy left on the way out stays: the page may already be
          // opening again with what was there before this save was in
          if (leftWith !== sent) dropCopy();
          saveNote.textContent = "All changes saved · " + new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
          saveNote.className = "save-note saved";
        }
        if (reloadAfterSave) { reloadAfterSave = false; window.location.reload(); }
        return true;
      }
      saveNote.textContent = j.error || "Could not save";
      saveNote.className = "save-note";
      return false;
    }).catch(() => {
      saveNote.textContent = "Could not reach the server — your work is still in this tab";
      saveNote.className = "save-note";
      return false;
    }).finally(() => { if (saving === p) saving = null; });
    saving = p;
    return p;
  }

  const checksCard = document.getElementById("checks-card");
  const checksClose = document.getElementById("checks-close");
  function showChecks() { if (checksCard) checksCard.hidden = false; }
  if (checksClose) checksClose.addEventListener("click", () => { checksCard.hidden = true; });

  function paintIssues(issues, summary) {
    showChecks();
    issuesBox.textContent = "";
    document.querySelectorAll(".is-bad").forEach(n => {
      n.classList.remove("is-bad");
      n.removeAttribute("aria-invalid");
    });

    if (!issues.length) {
      issuesBox.appendChild(el("p", "small issue-clear",
        "Everything checks out. You can submit this stage."));
      countsBox.textContent = "";
      countsBox.appendChild(pill("pill-ok", "Clear"));
      return;
    }

    countsBox.textContent = "";
    if (summary.errors) countsBox.appendChild(pill("pill-err", `${summary.errors} to fix`));
    if (summary.warnings) countsBox.appendChild(pill("pill-warn", `${summary.warnings} to check`));

    issues.forEach(iss => {
      // A button, not a clickable div: this is the fastest route to a bad
      // field and it has to be reachable from the keyboard.
      const d = el("button", "issue " + iss.level);
      d.type = "button";
      d.appendChild(el("span", null, iss.message));
      const sec = STAGE.sections.find(s => s.key === iss.section);
      const where = [sec ? sec.title : null,
                     iss.row !== null && iss.row !== undefined ? `row ${iss.row + 1}` : null]
                    .filter(Boolean).join(" · ");
      if (where) d.appendChild(el("span", "where", where));
      d.setAttribute("aria-label",
        `${iss.level === "error" ? "Error" : "Check"}: ${iss.message}${where ? " — " + where : ""}. Go to the field.`);
      d.addEventListener("click", () => focusIssue(iss));
      issuesBox.appendChild(d);

      const target = locate(iss);
      if (target && iss.level === "error") {
        const input = target.querySelector("input, select, textarea");
        if (input) {
          input.classList.add("is-bad");
          input.setAttribute("aria-invalid", "true");
        }
      }
    });
  }

  function pill(cls, text) {
    return el("span", "pill " + cls, text);
  }

  function locate(iss) {
    const block = document.getElementById(`sec-${iss.section}`);
    if (!block) return null;
    if (iss.row !== null && iss.row !== undefined) {
      const tr = block.querySelector(`[data-row="${iss.row}"]`);
      if (!tr) return block;
      return iss.field ? (tr.querySelector(`[data-field="${iss.field}"]`) || tr) : tr;
    }
    if (iss.field) {
      return block.querySelector(`[data-field="${iss.field}"]`) || block;
    }
    return block;
  }

  function focusIssue(iss) {
    const target = locate(iss);
    if (!target) return;
    const blk = target.closest ? target.closest(".section-block") : null;
    if (blk && blk.hidden && window.__showSection) window.__showSection(blk.id);
    // a field behind the cards has to be brought out before it can be fixed
    const behind = target.closest ? target.closest(".bento-form") : null;
    if (behind && behind.hidden && behind.openForm) behind.openForm(iss.field);
    // a programme that is not the one on screen (or a row in the other panel)
    const plWrap = document.querySelector(`#sec-${iss.section} .pl-wrap, #sec-${iss.section} .pd-wrap, ` +
                                          `#sec-${iss.section} .rc-wrap`);
    if (plWrap && !iss._shown && iss.row !== null && iss.row !== undefined) {
      const want = `[data-row="${iss.row}"]` + (iss.field ? ` [data-field="${iss.field}"]` : "");
      if (!plWrap.querySelector(want)) {
        plWrap.showRow(iss.row, iss.field);
        return focusIssue(Object.assign({}, iss, { _shown: true }));
      }
    }
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    const input = target.querySelector("input, select, textarea");
    if (input) { input.focus(); input.classList.add("is-bad"); }
  }

  /** Placeholder issue lines while the checks run. */
  function checksLoading() {
    showChecks();
    issuesBox.textContent = "";
    const wrap = el("div");
    wrap.setAttribute("aria-busy", "true");
    ["w-90", "w-70", "w-90", "w-50"].forEach(w => {
      const row = el("div", "sk-row");
      row.style.margin = "10px 0";
      row.appendChild(el("span", "sk sk-dot"));
      row.lastChild.style.cssText = "width:10px;height:10px;border-radius:50%";
      const g = el("div", "sk-grow");
      g.appendChild(el("span", "sk sk-line " + w));
      row.appendChild(g);
      wrap.appendChild(row);
    });
    issuesBox.appendChild(wrap);
  }

  function check(cb) {
    // a submitted (read-only) stage has nothing to check
    if (CTX.readonly) return;
    const btn = document.getElementById("btn-check");
    if (btn) working(btn, "Checking…");
    checksLoading();
    const done = () => {
      if (btn) submitLabel(btn, "Check now");
    };
    fetch(CTX.urls.validate, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(state)
    }).then(r => r.json()).then(j => {
      done();
      if (j.ok) paintIssues(j.issues, j.summary);
      else showPanelMessage(j.error || "The checks could not be run. Try again in a moment.");
      if (cb) cb(j);
    }).catch(() => {
      // Silence here used to look exactly like "no problems found".
      done();
      showPanelMessage("Could not reach the server to run the checks. Your answers are still in this tab.");
      if (cb) cb({ ok: false });
    });
  }

  /** A message in the Checks panel, for when we have no issue list to show. */
  function showPanelMessage(text) {
    showChecks();
    issuesBox.textContent = "";
    issuesBox.appendChild(el("p", "small issue-note", text));
    countsBox.textContent = "";
  }

  /* Submitting is two steps. First the checks run; if anything must be
     fixed, it is listed as before. If all is well, the review opens:
     everything entered, files as links (open, or remove), a Change link per
     section, and a confirmation to tick — once submitted the stage is
     locked until the Office sends it back. After it goes through, the same
     review can be downloaded as a copy. */
  const SUBMIT_LABEL = (document.getElementById("btn-submit") || {}).textContent || "Submit";
  function submitLabel(btn, text) {
    btn.disabled = false;
    btn.classList.remove("is-bos-busy");
    btn.removeAttribute("aria-busy");
    btn.textContent = text || SUBMIT_LABEL.trim();
  }
  // a button at work: Bo's three-dot bubble and the words (bos.css)
  function working(btn, text) {
    btn.disabled = true;
    btn.classList.add("is-bos-busy");
    btn.setAttribute("aria-busy", "true");
    btn.innerHTML = '<span class="bos-dots" aria-hidden="true"><i></i><i></i><i></i></span>';
    btn.appendChild(document.createTextNode(text));
  }

  function submit() {
    const btn = document.getElementById("btn-submit");
    working(btn, "Checking…");
    save();
    fetch(CTX.urls.validate, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(state)
    }).then(r => r.json()).then(j => {
      const errs = (j.issues || []).filter(i => i.level === "error");
      // a programme's last step: every step of it is checked before its review
      if (j.ok && CTX.programme_review) { paintIssues(j.issues || [], j.summary || { errors: 0, warnings: 0 }); programmeCheck(btn, errs); return; }
      if (!j.ok || errs.length) { notSubmitted(btn, j); return; }
      paintIssues(j.issues || [], j.summary || { errors: 0, warnings: 0 });
      // the step that completes the record opens the review of everything
      if (CTX.final) { submitLabel(btn); openAll(); }
      else if (CTX.programme_review) { submitLabel(btn); openProgramme(); }
      else submitAndGo(btn);
    }).catch(() => unreachable(btn));
  }

  /* An intermediate stage: submitted as soon as the checks pass, then on
     to the next one. */
  function openAll() {
    window.SubmitAll.open({ record: CTX.urls.record, submit: CTX.urls.submit_all, beforeOpen: () => save() });
  }

  /* The programme's last step: its own review — Curriculum, Current Batch,
     the earlier batches begun, Course Revision — submitted together, then on
     to the next programme. */
  function openProgramme() {
    const q = "?programme=" + encodeURIComponent(CTX.programme);
    window.SubmitAll.open({ record: CTX.urls.record + q, submit: CTX.urls.submit_all + q,
                            title: "Review & submit this programme", beforeOpen: () => save() });
  }

  /* submitted, then on to the next stage: the BOS loader while it goes */
  function submitAndGo(btn) {
    working(btn, "Submitting…");
    const wait = window.BOS ? window.BOS.loader.show(`Submitting ${CTX.title || STAGE.title || "this stage"}…`) : null;
    fetch(CTX.urls.submit, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(state)
    }).then(r => r.json()).then(j => {
      if (!j.ok) { if (wait) wait.done(); notSubmitted(btn, j); return; }
      dirty = false;
      btn.classList.remove("is-bos-busy");
      btn.textContent = "Submitted ✓";
      const to = j.redirect || CTX.urls.dashboard;
      if (window.BOS && window.BOS.go) { window.BOS.go(to, "Submitted ✓ — opening the next step…"); if (wait) wait.done(); }
      else window.location = to;
    }).catch(() => {
      unreachable(btn);
      if (wait) wait.fail("Could not reach the server — nothing was submitted. Try again in a moment.",
        { title: "Not submitted", retry: () => submitAndGo(btn), onClose: () => submitLabel(btn) });
    });
  }

  function recordBlock() {
    const box = el("section", "rv-sec rv-record");
    const h = el("div", "rv-sec-head");
    h.appendChild(el("h4", null, "Your whole record"));
    box.appendChild(h);
    const ul = el("ul", "rv-record-list");
    (CTX.record || []).forEach(r => {
      const li = el("li", "is-" + r.status);
      li.appendChild(el("span", "rv-rec-dot", r.status === "submitted" ? "✓" : r.status === "now" ? "→" : "!"));
      li.appendChild(el("span", "rv-rec-title", r.title));
      li.appendChild(el("span", "rv-rec-at", r.status === "now" ? "this one — below" : r.status === "submitted" ? (r.at ? "submitted " + r.at : "submitted") : r.status));
      ul.appendChild(li);
    });
    box.appendChild(ul);
    return box;
  }

  function notSubmitted(btn, j) {
    paintIssues(j.issues || [], j.summary || { errors: 0, warnings: 0 });
    submitLabel(btn);
    saveNote.textContent = "Not submitted — there are answers still to fix";
    saveNote.className = "save-note save-note-bad";
    const errs = (j.issues || []).filter(i => i.level === "error");
    if (errs.length && window.Review) { missingDialog(errs); return; }
    alertIssues(j.issues || [], j.summary || {}, j.error);
    const first = errs[0];
    if (first) focusIssue(first);
    else issuesBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  /* The programme's last step: what is still blank in each of its steps.
     All filled: its review opens. Otherwise the list, each step a link, and
     no going on to the next programme until it is done. */
  function programmeCheck(btn, hereErrs) {
    const toHere = () => { if (hereErrs && hereErrs[0]) focusIssue(hereErrs[0]); else issuesBox.scrollIntoView({ behavior: "smooth", block: "nearest" }); };
    save().then(() => fetch(CTX.urls.programme_check + "?programme=" + encodeURIComponent(CTX.programme), { method: "POST" }))
      .then(r => r.json()).then(j => {
        submitLabel(btn);
        if (!j.ok) { unreachable(btn); return; }
        if (!(j.parts || []).length) { openProgramme(); return; }
        saveNote.textContent = "Not submitted — some steps of this programme are still to fill";
        saveNote.className = "save-note save-note-bad";
        const n = j.parts.reduce((a, p) => a + p.missing.length + (p.more || 0), 0);
        const body = el("div", "miss");
        body.appendChild(el("p", "miss-lede",
          "This programme is not submitted yet. Please fill in the following in each step, then submit again:"));
        let ctl = null;
        j.parts.forEach(p => {
          const here = p.url === location.pathname;
          const head = el("div", "miss-part");
          head.appendChild(el("strong", null, p.title));
          const go = el("a", "miss-part-go", here ? "This page" : "Go to this step →");
          go.href = p.url;
          if (here) go.addEventListener("click", e => {
            e.preventDefault(); ctl.close(); toHere();
          });
          head.appendChild(go);
          body.appendChild(head);
          const ul = el("ul", "miss-list");
          p.missing.forEach(m => {
            const li = el("li");
            const a = el("a", "miss-go", m);
            a.href = p.url;
            if (here) a.addEventListener("click", e => { e.preventDefault(); go.click(); });
            li.appendChild(a);
            ul.appendChild(li);
          });
          body.appendChild(ul);
          if (p.more) body.appendChild(el("p", "miss-more", `…and ${p.more} more on that step.`));
        });
        const foot = el("div", "rv-actions");
        const draft = el("button", "btn btn-ghost", "Save draft");
        draft.type = "button";
        draft.addEventListener("click", () => {
          dirty = true;
          save().then(() => {
            ctl.close();
            if (window.Toast) window.Toast.success("Your draft is saved. Fill the steps listed, then submit.", { title: "Draft saved" });
          });
        });
        const fill = el("button", "btn btn-gold", "Fill them now");
        fill.type = "button";
        foot.appendChild(el("span", "spacer"));
        foot.appendChild(draft);
        foot.appendChild(fill);
        ctl = Review.modal({ title: `${n} thing${n === 1 ? "" : "s"} still to fill`, sub: reviewTitle(), body, foot });
        fill.addEventListener("click", () => {
          const first = j.parts[0];
          if (first.url === location.pathname) { ctl.close(); toHere(); } else window.location = first.url;
        });
      }).catch(() => unreachable(btn));
  }

  /* Submit found gaps: list them, each a link to its box. The department
     fills them now, or keeps this stage as a draft and goes on to the next —
     it is listed as still to submit there, with a link back. */
  function missingDialog(errs) {
    const body = el("div", "miss");
    body.appendChild(el("p", "miss-lede",
      "This stage is not submitted yet. Please fill in the following, then submit again:"));
    const ul = el("ul", "miss-list");
    let ctl = null;
    errs.slice(0, 12).forEach(i => {
      const li = el("li");
      const a = el("button", "miss-go", i.message);
      a.type = "button";
      a.addEventListener("click", () => { ctl.close(); focusIssue(i); });
      li.appendChild(a);
      ul.appendChild(li);
    });
    body.appendChild(ul);
    if (errs.length > 12) body.appendChild(el("p", "miss-more", `…and ${errs.length - 12} more in the Checks panel.`));
    const foot = el("div", "rv-actions");
    const fill = el("button", "btn btn-gold", "Fill them now");
    fill.type = "button";
    foot.appendChild(el("span", "spacer"));
    if (CTX.skip_to && CTX.skip_to.url && !CTX.programme_review) {
      const skip = el("button", "btn btn-ghost", `Save draft & go to ${CTX.skip_to.label || "the next stage"} →`);
      skip.type = "button";
      skip.addEventListener("click", () => {
        skip.disabled = true;
        dirty = true;
        // remembered for this browser tab: the reminder on the next pages
        try {
          const list = JSON.parse(sessionStorage.getItem("bos-skipped") || "[]").filter(u => u !== location.pathname);
          list.push(location.pathname);
          sessionStorage.setItem("bos-skipped", JSON.stringify(list));
        } catch (_) { /* no storage: no reminder */ }
        save().then(() => { dirty = false; window.location = CTX.skip_to.url; });
      });
      foot.appendChild(skip);
    }
    foot.appendChild(fill);
    ctl = Review.modal({
      title: `${errs.length} thing${errs.length === 1 ? "" : "s"} still to fill`,
      sub: reviewTitle(),
      body, foot
    });
    fill.addEventListener("click", () => { ctl.close(); focusIssue(errs[0]); });
  }

  function unreachable(btn) {
    submitLabel(btn);
    saveNote.textContent = "Could not reach the server — nothing was submitted. Try again in a moment.";
    saveNote.className = "save-note save-note-bad";
    if (window.Toast) window.Toast.error("Could not reach the server — nothing was submitted. Try again in a moment.",
                                         { title: "Not submitted" });
  }

  function reviewTitle() {
    return (CTX.programme_name ? CTX.programme_name + " · " : "") + (CTX.title || STAGE.title || "This stage");
  }

  function removeAt(path) {
    // path: [section, field] or [section, field, i] or [section, row, column] …
    let node = state;
    for (let i = 0; i < path.length - 1; i++) {
      if (node == null) return;
      node = node[path[i]];
    }
    const last = path[path.length - 1];
    if (Array.isArray(node) && typeof last === "number") node.splice(last, 1);
    else if (node) node[last] = "";
    render();
    refresh();
    dirty = true;
    save();
    stamp();
  }

  function statsBar(st, warnings) {
    const bar = el("div", "rv-stats");
    const ring = el("div", "rv-ring");
    ring.style.setProperty("--p", st.percent);
    ring.appendChild(el("strong", null, st.percent + "%"));
    bar.appendChild(ring);
    const words = el("div", "rv-stats-words");
    words.appendChild(el("strong", null, `${st.filled} of ${st.total} filled`));
    words.appendChild(el("span", null, st.missing.length
      ? "Empty: " + st.missing.slice(0, 4).join(", ") + (st.missing.length > 4 ? "…" : "")
      : "Everything asked for is filled in."));
    if (warnings) words.appendChild(el("span", "rv-warn", `${warnings} thing${warnings === 1 ? "" : "s"} to double-check — see the Checks panel.`));
    bar.appendChild(words);
    return bar;
  }

  function openReview(issues) {
    const warnings = (issues || []).filter(i => i.level !== "error").length;
    let ctl = null;
    const draw = () => { const wrap = el("div"); if (CTX.final && (CTX.record || []).length) wrap.appendChild(recordBlock());
      wrap.appendChild(Review.build(STAGE, state, {
      viewFile: v => openViewer(v),
      removeFile: path => {
        if (!window.confirm("Remove this file? You will need to upload it again to submit.")) return;
        removeAt(path);
        ctl.body.textContent = "";
        ctl.body.appendChild(draw());
        ctl.panel.querySelector(".rv-stats").replaceWith(statsBar(Review.stats(STAGE, state), warnings));
      },
      edit: key => {
        ctl.close();
        if (window.__showSection) window.__showSection("sec-" + key);
        const sec = document.getElementById("sec-" + key);
        if (sec) { sec.scrollIntoView({ behavior: "smooth", block: "start" }); sec.classList.add("is-flash"); setTimeout(() => sec.classList.remove("is-flash"), 1600); }
      }
    })); return wrap; };

    const foot = el("div", "rv-foot-in");
    const terms = el("label", "rv-terms");
    const tick = el("input");
    tick.type = "checkbox";
    terms.appendChild(tick);
    terms.appendChild(el("span", null,
      "I have checked everything above. I understand that once submitted, the whole Board of Studies " +
      "record goes to the Office of Academic Affairs and is locked — only the Office can send a part back for correction."));
    foot.appendChild(terms);
    const row = el("div", "rv-actions");
    const backBtn = el("button", "btn btn-ghost", "Back to editing");
    backBtn.type = "button";
    const go = el("button", "btn btn-gold", "Submit now");
    go.type = "button";
    go.disabled = true;
    row.appendChild(el("span", "spacer"));
    row.appendChild(backBtn);
    row.appendChild(go);
    foot.appendChild(row);
    tick.addEventListener("change", () => { go.disabled = !tick.checked; });

    ctl = Review.modal({
      title: "Final submission — review everything",
      sub: reviewTitle() + " — " + CTX.dept_name,
      top: statsBar(Review.stats(STAGE, state), warnings),
      body: draw(),
      foot
    });
    backBtn.addEventListener("click", () => ctl.close());
    go.addEventListener("click", () => reallySubmit(ctl, go));
  }

  function reallySubmit(ctl, go) {
    const btn = document.getElementById("btn-submit");
    working(go, "Submitting…");
    save();
    fetch(CTX.urls.submit, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(state)
    }).then(r => r.json()).then(j => {
      if (j.ok) {
        dirty = false;
        btn.disabled = true;
        btn.textContent = "Submitted";
        // the review becomes the receipt: the copy to keep, then onward
        ctl.panel.querySelector(".rv-head h3").textContent = "Submitted";
        ctl.panel.querySelector(".rv-sub").textContent = reviewTitle() + " — " + CTX.dept_name + " · " + new Date().toLocaleString();
        ctl.panel.querySelectorAll(".rv-edit, .rv-file-rm").forEach(b => b.remove());
        ctl.panel.querySelectorAll(".rv-record-list li.is-now").forEach(li => {
          li.className = "is-submitted";
          li.querySelector(".rv-rec-dot").textContent = "✓";
          li.querySelector(".rv-rec-at").textContent = "submitted now";
        });
        const done = el("div", "rv-done");
        done.appendChild(el("span", "rv-done-tick", "✓"));
        const w = el("div");
        w.appendChild(el("strong", null, "Submitted to the Office of Academic Affairs."));
        w.appendChild(el("span", null, (j.next ? `Next: ${j.next.title}. ` : "") +
          "See what you sent any time under Reports — view only; for a copy, contact the Office of Academic Affairs."));
        done.appendChild(w);
        ctl.panel.querySelector(".rv-stats").replaceWith(done);
        const foot = ctl.panel.querySelector(".rv-foot");
        foot.textContent = "";
        const row = el("div", "rv-actions");
        // what was sent, as the Office's template lays it out — to see
        if (CTX.submission_url) {
          const see = el("a", "btn btn-ghost", "See your submission");
          see.href = CTX.submission_url;
          row.appendChild(see);
        }
        const on = el("a", "btn btn-gold", j.next ? "Continue to " + j.next.title : "Done");
        on.href = j.redirect || CTX.urls.dashboard;
        row.appendChild(el("span", "spacer"));
        row.appendChild(on);
        foot.appendChild(row);
        return;
      }
      ctl.close();
      notSubmitted(btn, j);
    }).catch(() => { ctl.close(); unreachable(btn); });
  }

  /* A submission that did not go through: one alert saying so, then one per
     problem (the first few), each taking you to its field when clicked. */
  function alertIssues(issues, summary, error) {
    if (!window.Toast) return;
    const errs = issues.filter(i => i.level === "error");
    const warns = issues.filter(i => i.level !== "error");
    if (!errs.length && error) { window.Toast.error(error, { title: "Not submitted" }); return; }
    window.Toast.error(
      `${errs.length} thing${errs.length === 1 ? "" : "s"} to fix` +
      (warns.length ? ` and ${warns.length} to check` : "") + " — the list is in the Checks panel.",
      { title: "Not submitted" });
    errs.slice(0, 3).forEach(i => window.Toast.error(i.message, { onClick: () => focusIssue(i), timeout: 11000 }));
    if (errs.length > 3) window.Toast.info(`…and ${errs.length - 3} more in the Checks panel.`);
  }

  // ------------------------------------------------------------------- boot

  // a copy left by a quick reload, from before its save was in: taken up again
  let fromCopy = false;
  if (!CTX.readonly) {
    let kept = null;
    try { kept = JSON.parse(sessionStorage.getItem(COPY) || "null"); } catch (_) { kept = null; }
    const nav = (performance.getEntriesByType && performance.getEntriesByType("navigation")[0]) || {};
    if (kept && kept.state && Date.now() - kept.at < 120000 && (nav.type === "reload" || nav.type === "back_forward")) {
      Object.keys(state).forEach(k => delete state[k]);
      Object.assign(state, kept.state);
      fromCopy = true;
    } else dropCopy();
  }
  render();
  refresh();
  if (fromCopy) { dirty = true; edits++; save(); }
  current = CTX.readonly ? null : snapshot();      // Undo goes back no further than the page as it opened
  paintUndo();                                     // the two arrows in the top bar, greyed out for now
  /* An earlier batch is three pages of one part, as the current batch is:
     its Curriculum (the courses it studied), its Syllabus and its Course
     Revision. Moving between them happens in place — the address follows
     (?view=…), the steps at the top follow, and nothing typed is lost. */
  if (IS_BATCH) {
    const VIEW_OF = { batch_courses: "curriculum", details: "curriculum", minors: "curriculum",
                      courses: "syllabus", revision_courses: "revision" };
    const setView = (v, push) => {
      v = ["syllabus", "revision"].includes(v) ? v : "curriculum";
      document.querySelectorAll(".section-block").forEach(b => {
        const key = (b.id || "").replace(/^sec-/, "");
        if (VIEW_OF[key]) b.hidden = VIEW_OF[key] !== v;
      });
      document.querySelectorAll(".pflow-simple .pmap-node").forEach(li => {
        const on = li.dataset.view === v;
        li.classList.toggle("is-here", on);
        const a = li.querySelector("a");
        if (a) { if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }
      });
      // the way back to the batch's Curriculum shows on its Syllabus and Course Revision pages
      document.querySelectorAll(".back-bar").forEach(b => { b.hidden = v === "curriculum"; });
      if (push) {
        const url = new URL(location.href);
        url.searchParams.set("view", v);
        url.searchParams.delete("from");
        history.pushState({ view: v }, "", url.pathname + url.search);
      }
      window.scrollTo({ top: 0 });
    };
    window.__batchView = (v, code) => {
      setView(v, true);
      const open = v === "revision" ? window.__openRevision : window.__openSheet;
      if (code && open) open(code);
    };
    // a section the page needs to show (a check's "fix it", the review's "edit")
    window.__showSection = id => {
      const key = String(id || "").replace(/^sec-/, "");
      if (VIEW_OF[key]) setView(VIEW_OF[key], true);
    };
    const arrival = location.hash.startsWith("#course-") ? decodeURIComponent(location.hash.slice(8)) : "";
    setView(START_VIEW === "revision" ? "revision"
      : START_VIEW === "syllabus" || arrival ? "syllabus" : "curriculum", false);
    if (START_VIEW === "revision" && arrival && window.__openRevision) {
      // after the browser's own jump to the address's #course-…, which is not this page's
      const go = () => setTimeout(() => window.__openRevision(arrival), 150);
      if (document.readyState === "complete") go(); else window.addEventListener("load", go, { once: true });
    }
    window.addEventListener("popstate", () => setView(new URLSearchParams(location.search).get("view"), false));
    // links to the other page of this batch: in place, too
    document.addEventListener("click", e => {
      const a = e.target.closest && e.target.closest("a[href]");
      if (!a || e.defaultPrevented || e.metaKey || e.ctrlKey) return;
      const url = new URL(a.getAttribute("href"), location.href);
      if (url.pathname !== location.pathname || !url.searchParams.get("view")) return;
      e.preventDefault();
      setView(url.searchParams.get("view"), true);
      const target = url.hash && document.getElementById(url.hash.slice(1));
      if (target) setTimeout(() => window.scrollTo({ top: target.getBoundingClientRect().top + window.scrollY - 90, behavior: "smooth" }), 50);
    });
  }

  // going to another page from here: what was typed is saved first (after
  // the handlers above, so a link that switches the view in place is theirs)
  if (!CTX.readonly) document.addEventListener("click", e => {
    if (!dirty && !saving) return;
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    if ((a.target && a.target !== "_self") || a.hasAttribute("download")) return;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin || !/^https?:$/.test(url.protocol)) return;
    if (url.pathname === location.pathname && url.search === location.search) return;   // a place on this page
    e.preventDefault();
    save().then(ok => {
      if (ok) window.location.href = a.href;
      else if (window.Toast) window.Toast.error("Your last changes are not saved yet. Check the connection, then try again.",
                                                { title: "Not saved" });
    });
  });

  // opened from a curriculum row: that course is already chosen — start at
  // the semester / course group / search bar above it, where the department
  // can move on to any other course
  if (location.hash.startsWith("#course-") && !(IS_BATCH && START_VIEW === "revision")) {
    setTimeout(() => {
      const named = document.querySelector("[data-arrived]");
      const target = (named && document.getElementById("course-" + named.dataset.arrived))
        || document.getElementById(decodeURIComponent(location.hash.slice(1)));
      const nav = document.querySelector(".syl-nav:not([hidden])");
      if (nav) window.scrollTo({ top: nav.getBoundingClientRect().top + window.scrollY - 110 });
      else if (target) window.scrollTo({ top: target.getBoundingClientRect().top + window.scrollY - 90, behavior: "smooth" });
      if (target) target.classList.add("is-flash");
    }, 400);
  }
  // stages left as a draft with "Save draft & go": a reminder on the pages
  // after, each a link back, until it is submitted
  if (!CTX.readonly && window.Toast) {
    let skipped = [];
    try { skipped = JSON.parse(sessionStorage.getItem("bos-skipped") || "[]"); } catch (_) { skipped = []; }
    const rec = CTX.record || [];
    const left = rec.filter(r => r.url && skipped.includes(r.url) && r.status !== "submitted" && r.status !== "now");
    try {
      sessionStorage.setItem("bos-skipped", JSON.stringify(skipped.filter(u =>
        !rec.some(r => r.url === u && r.status === "submitted"))));
    } catch (_) { /* fine */ }
    if (left.length) {
      window.Toast.warning(`Please fill and submit ${left.length === 1 ? "this stage" : "these stages"} — click to go there.`,
                           { title: "Still to submit", timeout: 12000 });
      left.slice(0, 4).forEach(r => window.Toast.warning(`${r.title} — click here to go`,
        { onClick: () => { window.location = r.url; }, timeout: 12000 }));
    }
  }
  // a CO drop-down closes when the click is elsewhere
  document.addEventListener("click", e => {
    document.querySelectorAll("details.co-pick[open]").forEach(d => { if (!d.contains(e.target)) d.open = false; });
  });
  // programme steps: Syllabus opens into its current and earlier batches
  document.querySelectorAll(".pmap-syl > button").forEach(b => b.addEventListener("click", () => {
    const li = b.parentElement;
    const open = !li.classList.contains("is-open");
    li.classList.toggle("is-open", open);
    b.setAttribute("aria-expanded", open ? "true" : "false");
  }));
  const allBtn = document.getElementById("btn-all");
  if (allBtn) allBtn.addEventListener("click", () => openAll());

  if (!CTX.readonly) {
    document.getElementById("btn-submit").addEventListener("click", submit);
    const sampleBtn = document.getElementById("btn-sample");
    if (sampleBtn) sampleBtn.addEventListener("click", () => {
      const label = sampleBtn.textContent;
      const back = () => { submitLabel(sampleBtn, label); };
      working(sampleBtn, "Filling…");
      fetch(CTX.urls.sample, { method: "POST" }).then(r => r.json()).then(j => {
        back();
        if (!j.ok) { if (window.Toast) window.Toast.error(j.error || "The sample data could not be filled in."); return; }
        Object.keys(state).forEach(k => delete state[k]);
        Object.assign(state, j.data);
        render();
        refresh();
        dirty = true;
        save();
        stamp();
        if (window.Toast) window.Toast.success("Every box is filled with sample data. Press Submit to review it.", { title: "Filled" });
      }).catch(() => { back(); if (window.Toast) window.Toast.error("Could not reach the server — try again in a moment."); });
    });
    // closing the tab, reloading, or the phone putting the page away: what is
    // not saved yet is sent on the way out. Only a page too big to be sure of
    // that way (a long syllabus) has the browser ask first.
    window.addEventListener("beforeunload", (e) => {
      if (!dirty) return;
      save(true);
      if (new Blob([JSON.stringify(state)]).size >= 60000) { e.preventDefault(); e.returnValue = ""; }
    });
    window.addEventListener("pagehide", () => { if (dirty) save(true); });
    // programme-fill.js: what is typed is saved before a programme is filled from another
    window.__stageSave = () => (dirty ? save() : Promise.resolve(true));
    // …and, once a part is copied into this page's record, nothing on this
    // page is sent on the way out, so the copy is not written over
    window.__stageHold = () => { clearTimeout(saveTimer); dirty = false; dropCopy(); };
    // replicate.js: what the portal now holds for this page (a copy just
    // made), shown in place — saved already, so nothing is sent again
    window.__stageLoad = d => {
      clearTimeout(saveTimer);
      if (undoTimer) commit();
      Object.keys(state).forEach(k => delete state[k]);
      Object.assign(state, d || {});
      render();
      refresh();
      dirty = false;
      dropCopy();
      stamp();          // Undo can take the copy back off
    };
    // Department Information: the student totals, UG + PG, as they are typed
    // (the server adds them too: schema.add_students)
    if (CTX.key === "dept_info") {
      const box = n => document.querySelector(`#sections .field[data-field="${n}"] input`);
      const TOTALS = { students_first_year: ["ug_first_semester", "pg_first_semester"],
        students_final_semester: ["ug_higher_semesters", "pg_higher_semesters"] };
      const add = () => Object.entries(TOTALS).forEach(([total, parts]) => {
        const out = box(total), nums = parts.map(n => (box(n) ? box(n).value.trim() : ""));
        if (!out || !nums.some(Boolean) || nums.some(n => n && !/^\d+$/.test(n))) return;
        out.value = nums.reduce((a, n) => a + Number(n || 0), 0);
        if (state.strength) state.strength[total] = Number(out.value);
      });
      document.addEventListener("input", add);
      add();
    }
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden" && dirty) save(true);
    });
    setInterval(() => { if (dirty) save(); }, 20000);
  } else {
    check();
    const show = () => Review.build(STAGE, state, { viewFile: v => openViewer(v) });
    // Edit again: the department opens its submitted stage for editing (three times each)
    const ro = document.getElementById("btn-reopen");
    if (ro) ro.addEventListener("click", () => {
      // to add the skill mapping: not one of the three times
      const free = ro.dataset.skills !== "0";
      const left = Number(ro.dataset.left) - 1;
      const msg = (free ? `Open this submitted ${LAW ? "Curriculum to add its PO" : "Syllabus to add its skill"} mapping? Submit it again when you are done.\n\n`
        : "Open this submitted stage for editing again? Submit it again when you are done.\n\n") +
        (free ? "This does not use one of your three “Edit again” times." : left > 0 ? `You can do this ${left} more time${left === 1 ? "" : "s"} after this.`
                  : "This is the last time you can open it yourself — after that, ask the Office of Academic Affairs.") +
        "\n\nThe HoD's and the Dean's approvals are cleared, to approve the corrected record again.";
      if (!window.confirm(msg)) return;
      ro.disabled = true;
      const wait = window.BOS ? window.BOS.loader.show("Opening this stage for editing…") : null;
      const fail = text => {
        ro.disabled = false;
        if (wait) wait.fail(text, { title: "Not opened" }); else window.alert(text);
      };
      fetch(ro.dataset.url, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" })
        .then(r => r.json())
        .then(j => {
          if (j.ok) {
            if (window.BOS && window.BOS.go) { window.BOS.go(location.href, "Opening this stage for editing…"); if (wait) wait.done(); }
            else window.location.reload();
            return;
          }
          fail(j.error || "This stage could not be opened again.");
        })
        .catch(() => fail("Could not reach the portal — try again."));
    });
    const rv = document.getElementById("btn-review");
    if (rv) rv.addEventListener("click", () => {
      Review.modal({ title: "What was submitted", sub: reviewTitle() + " — " + CTX.dept_name +
                     (CTX.submitted_at ? " · submitted " + CTX.submitted_at : ""),
                     top: statsBar(Review.stats(STAGE, state), 0), body: show() });
    });
  }
})();
