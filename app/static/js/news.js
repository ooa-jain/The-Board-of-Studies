/* What is new (app/news.py, templates/_news.html): on a department's next
   visits the pop-up opens by itself — Bo with the news, Skip or See how it
   works; the ✨ icon beside the bell opens How it works any time. Opening the
   pop-up is counted ("shown"), and How it works marks it read, so it stops.
   Bo has no voice here: the portal stays silent. */
(function () {
  "use strict";
  var d = document.getElementById("news-dialog");
  if (!d) return;
  var url = d.getAttribute("data-mark"), icon = document.getElementById("news-btn");
  var hello = d.querySelector(".news-hello"), steps = d.querySelector(".news-steps");
  var typed = d.querySelector(".news-typed"), line = typed ? typed.textContent.trim() : "";
  var still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var read = d.getAttribute("data-unread") !== "1", bo = null;

  function mark(what) {
    if (!url || !window.fetch) return;
    fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
                 body: JSON.stringify({ do: what }) }).catch(function () {});
  }
  // Bo, in the corner of the pop-up, on her navy tile (her standing picture if bo.js is not there)
  function placeBo() {
    if (bo) return bo;
    var spot = d.querySelector(".news-bo");
    if (window.Bo) bo = window.Bo.make(0, { cls: "news-bo-svg" });
    else {
      bo = document.createElement("img");
      bo.src = "/static/img/bo/bo-still.webp"; bo.alt = ""; bo.className = "news-bo-svg";
    }
    spot.appendChild(bo);
    return bo;
  }
  function show(view) {
    hello.hidden = view !== "hello";
    steps.hidden = view !== "steps";
    if (!d.open) {
      if (d.showModal) d.showModal(); else d.setAttribute("open", "");
    }
    placeBo();
    if (window.Bo && !still) window.Bo.wave(bo);
    if (view === "hello" && window.Bo && typed) window.Bo.say(bo, typed, line);
    if (view === "steps" && !read) {
      read = true;
      mark("read");
      if (icon) {
        icon.classList.remove("is-unread");
        icon.setAttribute("aria-label", icon.getAttribute("title") || "");
      }
    }
    var first = d.querySelector(view === "steps" ? ".news-done" : ".news-how");
    if (first) first.focus();
  }
  function close() {
    if (bo && window.Bo) window.Bo.quiet(bo);
    if (d.close) d.close(); else d.removeAttribute("open");
  }

  d.querySelector(".news-how").addEventListener("click", function () { show("steps"); });
  d.querySelector(".news-skip").addEventListener("click", close);
  d.querySelector(".news-done").addEventListener("click", close);
  d.querySelector(".news-x").addEventListener("click", close);
  d.querySelector(".news-watch").addEventListener("click", close);
  d.addEventListener("click", function (e) { if (e.target === d) close(); });   // outside the card
  if (icon) icon.addEventListener("click", function () { show("steps"); });

  // a visit it is due on: it opens by itself, after the page's own messages
  if (d.getAttribute("data-popup") === "1") {
    setTimeout(function () {
      if (d.open) return;
      show("hello");
      mark("shown");
    }, 700);
  }
})();
