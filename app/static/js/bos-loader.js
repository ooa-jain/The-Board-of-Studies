/* The BOS loader — one way to wait, everywhere in the portal (styles: bos.css).

   BOS.loader.show(msg, {delay})   the white stage with Bo jumping and the words;
                                   it shows only if the work takes longer than
                                   `delay` ms (350). Returns {update(msg), done(),
                                   fail(msg, {retry, title})}. There is only ever
                                   one stage: more waits share it, and it goes
                                   when the last one is done.
   BOS.busy(button, msg)           the button shows Bo's three-dot bubble and the
                                   words, and cannot be pressed twice. Returns
                                   {done(), fail(msg)}; fail shows the error as a toast.
   BOS.track(promise, opts)        either of the two around a promise:
                                   {msg, button} → busy; otherwise the stage.
   BOS.go(url, msg)                go to a page with the stage up at once (and
                                   on the next page until it is ready); the
                                   same page again with a new #hash reloads it.

   Page changes: a click on a link to another page of the portal, or a form
   sent, shows the stage if the next page has not come in 350 ms. The words:
   the link's or form's data-loading, else "Opening <link text>…", "Saving…"
   (a form that posts) or "Loading…". If the stage was showing as the page
   left, the next page opens with it (the head script in base.html) and lets
   it go once that page is ready.

   Sign out: every link to /logout asks "Sign out?" first, and saves what is
   typed on the page before going. */
(function () {
  "use strict";
  if (window.BOS && window.BOS.loader) return;
  const reduce = !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  const KEY = "bos.nav";
  const DELAY = 350;
  const $ = id => document.getElementById(id);

  /* ---------------------------------------------------------- the stage */
  const waits = [];          // the waits sharing the stage, newest last
  let onStage = false, slowTimer = null, failed = false;

  function parts() {
    const root = $("bos-loader");
    if (!root) return null;
    return { root, title: root.querySelector(".bos-loader-title"), msg: root.querySelector(".bos-loader-msg"),
      acts: root.querySelector(".bos-loader-acts") };
  }
  function words(text) {
    const p = parts();
    if (p) p.msg.textContent = text || "Loading…";
  }
  function slow(on) {
    clearTimeout(slowTimer);
    if (!on) return;
    slowTimer = setTimeout(() => {
      const p = parts();
      if (!p || failed) return;
      p.title.textContent = "";
      words("This is taking longer than usual…");
      buttons([["Close", "ghost", () => closeAll()]]);
    }, 12000);
  }
  function buttons(list) {
    const p = parts();
    if (!p) return;
    p.acts.textContent = "";
    (list || []).forEach(([label, kind, fn]) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "bos-btn bos-btn-" + kind;
      b.textContent = label;
      b.addEventListener("click", fn);
      p.acts.appendChild(b);
    });
    p.acts.hidden = !(list && list.length);
    if (list && list.length) setTimeout(() => { const f = p.acts.querySelector("button"); if (f) f.focus(); }, 30);
  }
  function open() {
    const p = parts();
    if (!p) return;
    if (!onStage) {
      onStage = true;
      p.root.classList.remove("is-error", "is-calm");
      p.title.textContent = "";
      buttons(null);
      p.root.setAttribute("aria-hidden", "false");
      p.root.classList.add("is-on");
      document.documentElement.classList.add("bos-loading");
      document.body.setAttribute("aria-busy", "true");
      slow(true);
    }
  }
  function close() {
    const p = parts();
    onStage = false;
    failed = false;
    slow(false);
    document.documentElement.classList.remove("bos-loading", "bos-arriving");
    if (document.body) document.body.removeAttribute("aria-busy");
    if (!p) return;
    p.root.classList.remove("is-on", "is-error", "is-calm");
    p.root.setAttribute("aria-hidden", "true");
    buttons(null);
  }
  function closeAll() {
    waits.splice(0).forEach(w => { w.over = true; clearTimeout(w.timer); });
    close();
  }
  function settle() {
    const live = waits.filter(w => !w.over);
    if (!live.length) { close(); return; }
    const top = live[live.length - 1];
    if (onStage && !failed) words(top.msg);
  }

  function show(msg, opts) {
    const o = opts || {};
    const w = { msg: msg || "Loading…", over: false, timer: null };
    waits.push(w);
    const go = () => {
      if (w.over) return;
      if (!onStage) open();
      if (!failed) words(w.msg);
      if (o.onShow) o.onShow();
    };
    const delay = o.delay === undefined ? DELAY : o.delay;
    if (onStage || delay <= 0) go(); else w.timer = setTimeout(go, delay);
    return {
      update(m) { w.msg = m || w.msg; if (onStage && !failed && waits[waits.length - 1] === w) words(w.msg); },
      done() {
        if (w.over) return;
        w.over = true;
        clearTimeout(w.timer);
        waits.splice(waits.indexOf(w), 1);
        if (!failed) settle();
      },
      /* the stage says it did not work: the words, Try again (if it can) and Close */
      fail(m, f) {
        const fo = f || {};
        w.over = true;
        clearTimeout(w.timer);
        waits.splice(waits.indexOf(w), 1);
        open();
        failed = true;
        slow(false);
        const p = parts();
        p.root.classList.add("is-error");
        p.title.textContent = fo.title || "That didn't work";
        words(m || "Something went wrong. Please try again.");
        const list = [];
        if (fo.retry) list.push(["Try again", "gold", () => { failed = false; close(); fo.retry(); }]);
        list.push(["Close", "ghost", () => { closeAll(); if (fo.onClose) fo.onClose(); }]);
        buttons(list);
      }
    };
  }

  /* --------------------------------------------------- a busy button */
  function busy(btn, msg) {
    if (!btn) return { done() {}, fail(m) { if (m && window.Toast) window.Toast.error(m); } };
    const was = { html: btn.innerHTML, disabled: btn.disabled, minWidth: btn.style.minWidth };
    btn.style.minWidth = btn.offsetWidth ? btn.offsetWidth + "px" : "";
    btn.classList.add("is-bos-busy");
    btn.setAttribute("aria-busy", "true");
    if (btn.tagName === "BUTTON" || btn.tagName === "INPUT") btn.disabled = true;
    else btn.setAttribute("aria-disabled", "true");
    btn.textContent = "";
    const dots = document.createElement("span");
    dots.className = "bos-dots";
    dots.setAttribute("aria-hidden", "true");
    dots.innerHTML = "<i></i><i></i><i></i>";
    btn.appendChild(dots);
    btn.appendChild(document.createTextNode(msg || "Working…"));
    let over = false;
    const back = () => {
      if (over) return;
      over = true;
      btn.innerHTML = was.html;
      btn.disabled = was.disabled;
      btn.style.minWidth = was.minWidth;
      btn.classList.remove("is-bos-busy");
      btn.removeAttribute("aria-busy");
      btn.removeAttribute("aria-disabled");
    };
    return { done: back, fail(m) { back(); if (m && window.Toast) window.Toast.error(m); } };
  }

  function track(promise, opts) {
    const o = opts || {};
    const h = o.button ? busy(o.button, o.msg) : show(o.msg, o);
    return Promise.resolve(promise).then(v => { h.done(); return v; },
      e => { h.fail(o.error || (e && e.message) || "Something went wrong."); throw e; });
  }

  /* ------------------------------------------------------ page changes */
  const FILE = /(\.xlsx|\.docx|\.pdf|\.zip)(\?|$)|\/file(\/|$)|\/export|thumb=|inline=/i;
  const VERB = /^(open|go|back|view|see|continue|next|previous|start|sign|log|review|submit|return|take|fill|choose|add)\b/i;
  function label(a) {
    const t = (a.getAttribute("aria-label") || a.textContent || "").replace(/[→←›‹»«⟶✓↗]/g, " ")
      .replace(/\s+/g, " ").trim();
    if (!t) return "Loading…";
    const s = t.length > 48 ? t.slice(0, 46).trim() + "…" : t;
    return VERB.test(s) ? s.replace(/[.…]+$/, "") + "…" : `Opening ${s}…`;
  }
  let leaving = null, armed = null;
  function leave(e, msg) {
    // after every handler of this click or submit has had its say
    setTimeout(() => {
      // the page took it over (saves first, then goes — or changes a view in
      // place): the wait starts only once the browser really leaves
      if (e && e.defaultPrevented) { armed = { msg, until: Date.now() + 10000 }; return; }
      wait(msg);
    }, 0);
  }
  function wait(msg) {
    if (leaving) leaving.done();
    leaving = show(msg, {
      onShow() { try { sessionStorage.setItem(KEY, JSON.stringify({ at: Date.now(), msg })); } catch (_) { /* fine */ } }
    });
    // a page that asks "Leave site?" and stays: no stage
    window.addEventListener("beforeunload", onLeave);
  }
  function onLeave(e) {
    window.removeEventListener("beforeunload", onLeave);
    if (e.defaultPrevented || e.returnValue) setTimeout(() => { if (leaving) { leaving.done(); leaving = null; } }, 0);
  }
  window.addEventListener("beforeunload", e => {
    if (!armed || Date.now() > armed.until || onStage) { armed = null; return; }
    const msg = armed.msg;
    armed = null;
    // (a "Leave site?" answered Stay: no stage)
    setTimeout(() => { if (!e.defaultPrevented && !e.returnValue) wait(msg); }, 0);
  });
  document.addEventListener("click", e => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a || a.target === "_blank" || a.hasAttribute("download") || a.dataset.noLoader !== undefined) return;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin || FILE.test(url.pathname + url.search)) return;
    if (url.pathname === location.pathname && url.search === location.search) return;
    if (/^(mailto|tel|javascript):/i.test(a.getAttribute("href") || "")) return;
    leave(e, a.dataset.loading || label(a));
  });
  document.addEventListener("submit", e => {
    const f = e.target;
    if (e.defaultPrevented || f.target === "_blank" || f.dataset.noLoader !== undefined) return;
    if (FILE.test(f.getAttribute("action") || "")) return;
    const post = (f.getAttribute("method") || "get").toLowerCase() === "post";
    leave(e, f.dataset.loading || (post ? "Saving…" : "Loading…"));
  });

  /* arriving: the stage from the page before stays until this page is ready */
  function arrived() {
    try { sessionStorage.removeItem(KEY); } catch (_) { /* fine */ }
    const html = document.documentElement;
    if (!html.classList.contains("bos-arriving")) return;
    const p = parts();
    if (p) { p.root.classList.add("is-on"); p.root.setAttribute("aria-hidden", "false"); }
    html.classList.remove("bos-arriving");
    let gone = false;
    const go = () => { if (gone || onStage) return; gone = true; if (p) { p.root.classList.remove("is-on"); p.root.setAttribute("aria-hidden", "true"); } };
    if (document.readyState === "complete") requestAnimationFrame(go);
    else { window.addEventListener("load", go); setTimeout(go, 2000); }
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", arrived); else arrived();
  // back / forward from the browser's memory: no stage left over
  window.addEventListener("pageshow", e => { if (e.persisted) { leaving = null; armed = null; closeAll(); } });

  /* go to a page from code: the stage at once, and kept on the next page */
  function go(url, msg) {
    const m = msg || "Loading…";
    show(m, { delay: 0 });
    try { sessionStorage.setItem(KEY, JSON.stringify({ at: Date.now(), msg: m })); } catch (_) { /* fine */ }
    const to = new URL(url, location.href);
    if (to.pathname === location.pathname && to.search === location.search) {
      // only the #hash differs: the browser would not load the page again
      history.replaceState(null, "", to.pathname + to.search + to.hash);
      location.reload();
    } else {
      location.href = to.href;
    }
  }

  /* --------------------------------------------------------- sign out */
  function askSignOut(href) {
    const d = document.createElement("dialog");
    d.className = "bos-ask";
    d.setAttribute("aria-labelledby", "bos-ask-h");
    const top = document.createElement("div");
    top.className = "bos-ask-top";
    if (window.Bo) top.appendChild(window.Bo.make(64, {}));
    const h = document.createElement("h2");
    h.id = "bos-ask-h";
    h.textContent = "Sign out?";
    top.appendChild(h);
    const p = document.createElement("p");
    p.textContent = "Are you sure you want to sign out? What you typed is saved first.";
    const acts = document.createElement("div");
    acts.className = "bos-ask-acts";
    const stay = document.createElement("button");
    stay.type = "button"; stay.className = "btn btn-ghost"; stay.textContent = "Stay";
    const out = document.createElement("button");
    out.type = "button"; out.className = "btn btn-primary"; out.textContent = "Sign out";
    acts.appendChild(stay); acts.appendChild(out);
    d.appendChild(top); d.appendChild(p); d.appendChild(acts);
    document.body.appendChild(d);
    const shut = () => { if (d.open) d.close(); d.remove(); };
    stay.addEventListener("click", shut);
    d.addEventListener("cancel", e => { e.preventDefault(); shut(); });
    d.addEventListener("click", e => { if (e.target === d) shut(); });
    out.addEventListener("click", () => {
      const b = busy(out, "Signing out…");
      stay.disabled = true;
      const save = window.__stageSave ? Promise.race([Promise.resolve().then(() => window.__stageSave()).catch(() => null),
        new Promise(ok => setTimeout(ok, 4000))]) : Promise.resolve();
      save.then(() => {
        if (window.__stageHold) window.__stageHold();
        shut();
        b.done();
        go(href, "Signing you out…");
      });
    });
    if (d.showModal) d.showModal(); else d.setAttribute("open", "");
    setTimeout(() => out.focus(), 30);
  }
  document.addEventListener("click", e => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest && e.target.closest("a[href]");
    if (!a) return;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin || !/\/logout\/?$/.test(url.pathname)) return;
    e.preventDefault();
    askSignOut(a.href);
  }, true);

  window.BOS = Object.assign(window.BOS || {}, {
    loader: { show, closeAll },
    busy, track, go, reduce
  });
})();
