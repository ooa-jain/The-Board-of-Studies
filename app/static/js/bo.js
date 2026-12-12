/* Bo — the portal's guide: the navy-and-gold speech bubble with gloves and
   sneakers. Her pictures are see-through, so she stands on whatever is behind
   her (img/bo/, cut out of the jumping GIF by tools/make_bo_assets.py; her
   styles: css/bos.css).

   Bo.make(size, {still, cls})  an element with Bo standing in it (no tile);
                                 she bobs a little unless `still`
   Bo.talk(el, ms)    the three dots on her face bounce, like typing (for ms,
                      or until Bo.quiet(el))
   Bo.quiet(el)       the dots stop
   Bo.wave(el)        a happy wiggle
   Bo.hop(el)         she jumps — her real jump, once (1.44 s)
   Bo.say(el, node, text)  the words type into node while her dots bounce;
                      a promise for the end

   No voice here: the portal itself stays silent. Her voice is only on the
   workflow page (/workflow) and in the Help video, made ahead with
   tools/help_media.py. With reduced motion she stands still and words come
   whole. Without her pictures, her face alone shows: the three-dot bubble. */
(function () {
  "use strict";
  if (window.Bo) return;
  const still = !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);
  const BASE = (function () {
    const s = document.currentScript && document.currentScript.src;
    return s && /js\/bo\.js/.test(s) ? s.replace(/js\/bo\.js.*$/, "img/bo/") : "/static/img/bo/";
  })();
  // the pictures' version (tools/make_bo_assets.py writes it when it makes them): new pictures
  // are new URLs, so no browser keeps the old ones (static files are kept for 30 days)
  const PIC_V = "caf886de";
  const PIC = { face: BASE + "bo-face.webp?v=" + PIC_V, still: BASE + "bo-still.webp?v=" + PIC_V,
                jump: BASE + "bo-jump.webp?v=" + PIC_V, jumpMs: 1440 };

  const timers = new WeakMap();   // el → the talking timer
  const typing = new WeakMap();   // node → the typing timer

  function make(size, opts) {
    opts = opts || {};
    const box = document.createElement("span");
    box.className = "bo" + (opts.still ? "" : " bo-bob") + (opts.cls ? " " + opts.cls : "");
    box.setAttribute("aria-hidden", "true");
    if (size) { box.style.width = size + "px"; box.style.height = size + "px"; }
    const frame = document.createElement("span");
    frame.className = "bo-frame";
    const face = new Image();
    face.className = "bo-face";
    face.alt = "";
    face.decoding = "async";
    face.addEventListener("error", () => box.classList.add("no-pic"));
    face.src = PIC.face;
    const dots = document.createElement("span");
    dots.className = "bo-dots";
    dots.innerHTML = "<i></i><i></i><i></i>";
    frame.appendChild(face);
    frame.appendChild(dots);
    box.appendChild(frame);
    return box;
  }

  function quiet(el) {
    if (!el) return;
    clearTimeout(timers.get(el));
    timers.delete(el);
    el.classList.remove("is-talking");
  }

  function talk(el, ms) {
    if (!el) return () => {};
    quiet(el);
    if (still) return () => {};
    el.classList.add("is-talking");
    if (ms) timers.set(el, setTimeout(() => quiet(el), ms));
    return () => quiet(el);
  }

  function once(el, cls, ms) {
    if (!el || still) return;
    el.classList.remove(cls);
    void el.offsetWidth;
    el.classList.add(cls);
    clearTimeout(el["_bo_" + cls]);
    el["_bo_" + cls] = setTimeout(() => el.classList.remove(cls), ms);
  }
  const wave = el => once(el, "is-waving", 1000);

  /* her jump: the same picture plays from its first frame each time only as
     a new picture, so each hop gets its own copy (a blob URL) of it */
  let jumpBlob = null;
  const jumpData = () => jumpBlob || (jumpBlob = fetch(PIC.jump).then(r => r.ok ? r.blob() : null).catch(() => null));
  function hop(el) {
    if (!el || still || el.classList.contains("no-pic")) return Promise.resolve();
    const frame = el.querySelector(".bo-frame");
    if (!frame) return Promise.resolve();
    return jumpData().then(blob => new Promise(done => {
      if (!blob) { once(el, "is-waving", 1000); done(); return; }
      const url = URL.createObjectURL(blob);
      const img = new Image();
      img.className = "bo-jump";
      img.alt = "";
      img.onload = () => {
        el.classList.add("is-hopping");
        setTimeout(() => {
          el.classList.remove("is-hopping");
          img.remove();
          URL.revokeObjectURL(url);
          done();
        }, PIC.jumpMs);
      };
      img.onerror = () => { URL.revokeObjectURL(url); done(); };
      frame.querySelectorAll(".bo-jump").forEach(j => j.remove());
      frame.appendChild(img);
      img.src = url;
    }));
  }

  // the words type in while her dots bounce; a promise for the end
  function say(el, node, text) {
    text = String(text == null ? "" : text);
    clearInterval(typing.get(node));
    if (still || !text) { node.textContent = text; quiet(el); return Promise.resolve(); }
    const per = Math.max(12, Math.min(30, 1500 / text.length));
    talk(el);
    let n = 0;
    node.textContent = "";
    return new Promise(done => {
      const t = setInterval(() => {
        n = Math.min(text.length, n + 1 + (text[n] === " " ? 1 : 0));
        node.textContent = text.slice(0, n);
        if (n >= text.length) { clearInterval(t); typing.delete(node); quiet(el); done(); }
      }, per);
      typing.set(node, t);
    });
  }

  window.Bo = { make, talk, quiet, wave, hop, say, PIC };
})();
