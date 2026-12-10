/* Bo — the portal's guide: the orange folder mascot, as a "she", with a bow.

   Bo.make(size)      an element holding her drawing (inline SVG), so her
                      mouth, arms, eyes and legs can move
   Bo.talk(el, ms)    her mouth moves (for ms, or until Bo.quiet(el))
   Bo.quiet(el)       her mouth stops
   Bo.wave(el)        she waves her right hand
   Bo.hop(el)         she hops
   Bo.say(el, node, text)  the words type into node while her mouth moves

   No voice here: the portal itself stays silent. Her voice is only in the
   workflow page (/workflow) and in the Help walkthrough video, made ahead
   with tools/help_media.py. Her drawing is also app/static/img/bo.svg —
   the same markup as ART below (tests/test_bo.py keeps the two the same). */
(function () {
  "use strict";
  if (window.Bo) return;
  const still = !!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches);

  const LIMB = "var(--bo-limb,#1f2430)";
  const ART = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="-2 4 124 124" class="bo-art" aria-hidden="true">
<g class="bo-leg-l"><path d="M46 101 L44 119" fill="none" stroke-width="4" stroke-linecap="round" style="stroke:${LIMB}"/><ellipse cx="42.5" cy="122" rx="6.6" ry="3.7" style="fill:${LIMB}"/></g>
<g class="bo-leg-r"><path d="M74 101 L76 119" fill="none" stroke-width="4" stroke-linecap="round" style="stroke:${LIMB}"/><ellipse cx="77.5" cy="122" rx="6.6" ry="3.7" style="fill:${LIMB}"/></g>
<g class="bo-body">
<g class="bo-arm-l"><path d="M13 70 Q3 78 5 89" fill="none" stroke-width="4" stroke-linecap="round" style="stroke:${LIMB}"/><circle cx="5" cy="91.5" r="4.6" style="fill:${LIMB}"/></g>
<path d="M16 40 a5 5 0 0 1 5 -5 h22 a4 4 0 0 1 3.2 1.6 l3.6 4.4 h48 a5 5 0 0 1 5 5 v50 H16 z" fill="#da7525"/>
<g transform="rotate(-12 34 40)"><rect x="20" y="14" width="30" height="40" rx="3" fill="#fff" stroke="#cfd6e0"/><path d="M25 22h20M25 28h20M25 34h16M25 40h20" fill="none" stroke="#8fb7d9" stroke-width="2.2" stroke-linecap="round"/></g>
<g transform="rotate(-2 58 34)"><rect x="44" y="12" width="30" height="34" rx="3" fill="#fff" stroke="#cfd6e0"/><rect x="47" y="15" width="24" height="22" rx="2" fill="#b5e5fa"/><circle cx="65" cy="21" r="3" fill="#ffd34d"/><path d="M47 37 l8 -9 6 6 4 -4 6 7 z" fill="#4caf6a"/></g>
<g transform="rotate(9 84 36)"><rect x="70" y="16" width="28" height="30" rx="3" fill="#f2553e"/><path d="M80 24 v14 l11 -7 z" fill="#fff"/></g>
<path d="M11 50 h98 a5 5 0 0 1 5 5.5 l-4.2 40 a7 7 0 0 1 -7 6.5 h-85.6 a7 7 0 0 1 -7 -6.5 l-4.2 -40 a5 5 0 0 1 5 -5.5 z" fill="#f9a11c"/>
<path d="M11 50 h98 a5 5 0 0 1 5 5.5 l-.3 3 h-107.4 l-.3 -3 a5 5 0 0 1 5 -5.5 z" fill="#fbb83d"/>
<ellipse cx="38" cy="80" rx="5" ry="3.2" fill="#ff8fab" opacity=".75"/><ellipse cx="82" cy="80" rx="5" ry="3.2" fill="#ff8fab" opacity=".75"/>
<g class="bo-eyes"><ellipse cx="47" cy="70" rx="4.4" ry="5.8" fill="#1d1a24"/><circle cx="48.4" cy="68" r="1.6" fill="#fff"/><ellipse cx="73" cy="70" rx="4.4" ry="5.8" fill="#1d1a24"/><circle cx="74.4" cy="68" r="1.6" fill="#fff"/><path d="M43.6 66.4 l-3.4 -2.2 M44.6 64.9 l-2.4 -3 M46.6 64.3 l-1 -3.4 M76.4 66.4 l3.4 -2.2 M75.4 64.9 l2.4 -3 M73.4 64.3 l1 -3.4" fill="none" stroke="#1d1a24" stroke-width="1.6" stroke-linecap="round"/></g>
<g class="bo-m-smile"><path d="M50.5 77.5 Q60 93 69.5 77.5 Q60 81.5 50.5 77.5 Z" fill="#7a1f2b"/><path d="M55 84.2 Q60 89.4 65 84.2 Q60 82 55 84.2 Z" fill="#ff7b93"/></g>
<g class="bo-m-open"><ellipse cx="60" cy="83" rx="5.6" ry="6.4" fill="#7a1f2b"/><ellipse cx="60" cy="86.6" rx="3.6" ry="2.4" fill="#ff7b93"/></g>
<g class="bo-m-o"><ellipse cx="60" cy="82.5" rx="3.4" ry="3.8" fill="#7a1f2b"/></g>
<g class="bo-m-sad"><path d="M53 86 Q60 79 67 86" fill="none" stroke="#7a1f2b" stroke-width="2.6" stroke-linecap="round"/></g>
<g class="bo-bow" transform="rotate(-18 24 50)"><path d="M24 50 C17 40 8 44 10 52 C11.5 58 18 57 24 50 Z" fill="#ff5c9a"/><path d="M24 50 C31 40 40 44 38 52 C36.5 58 30 57 24 50 Z" fill="#ff5c9a"/><path d="M21 48.6 C17.6 45 13.6 46 13.6 50 M27 48.6 C30.4 45 34.4 46 34.4 50" fill="none" stroke="#ffb3d0" stroke-width="1.6" stroke-linecap="round"/><path d="M22.5 52 l-3 8 3 -1.4 1.6 2.4 z M25.5 52 l3 8 -3 -1.4 -1.6 2.4 z" fill="#e83e83"/><circle cx="24" cy="50" r="3.6" fill="#e83e83"/></g>
<g class="bo-arm-r"><path d="M107 70 Q118 64 116 51" fill="none" stroke-width="4" stroke-linecap="round" style="stroke:${LIMB}"/><circle cx="116" cy="47.5" r="4.6" style="fill:${LIMB}"/><path d="M113.4 44 l-1.4 -3.2 M116.3 43 l.2 -3.6 M119 44.2 l1.8 -2.8" fill="none" stroke-width="2" stroke-linecap="round" style="stroke:${LIMB}"/></g>
</g>
</svg>`;

  const CSS = `
.bo { display: inline-block; line-height: 0; flex: none; }
.bo svg { width: 100%; height: 100%; overflow: visible; display: block; }
.bo .bo-body { transform-origin: 60px 124px; }
.bo.bo-bob .bo-body { animation: bo-bob 2.6s ease-in-out infinite; }
@keyframes bo-bob { 50% { transform: translateY(-2.5px) scaleY(1.015); } }
.bo .bo-eyes { transform-box: fill-box; transform-origin: 50% 60%; animation: bo-blink 4.6s infinite; }
@keyframes bo-blink { 0%, 93%, 100% { transform: scaleY(1); } 96% { transform: scaleY(.12); } }
.bo .bo-m-open, .bo .bo-m-o, .bo .bo-m-sad { display: none; }
.bo.m-open .bo-m-smile, .bo.m-o .bo-m-smile, .bo.is-sad .bo-m-smile { display: none; }
.bo.m-open .bo-m-open, .bo.m-o .bo-m-o, .bo.is-sad:not(.m-open):not(.m-o) .bo-m-sad { display: inline; }
.bo .bo-arm-r { transform-origin: 107px 70px; }
.bo.is-waving .bo-arm-r { animation: bo-wave .42s ease-in-out 6 alternate; }
@keyframes bo-wave { from { transform: rotate(10deg); } to { transform: rotate(-24deg); } }
.bo .bo-bow { transform-box: fill-box; transform-origin: 50% 50%; }
.bo.is-waving .bo-bow, .bo.is-hopping .bo-bow { animation: bo-bow .5s ease-in-out 2; }
@keyframes bo-bow { 50% { transform: rotate(-18deg) scale(1.12); } }
.bo.is-hopping svg { animation: bo-hop .8s cubic-bezier(.3, .7, .4, 1); transform-origin: 50% 100%; }
@keyframes bo-hop { 0% { transform: translateY(0) scale(1.06, .92); } 35% { transform: translateY(-20%) scale(.95, 1.06); }
  70% { transform: translateY(0) scale(1.05, .94); } 100% { transform: translateY(0) scale(1); } }
@media (prefers-reduced-motion: reduce) { .bo *, .bo svg { animation: none !important; } }`;

  function addCss() {
    if (document.getElementById("bo-css")) return;
    const s = document.createElement("style");
    s.id = "bo-css";
    s.textContent = CSS;
    (document.head || document.documentElement).appendChild(s);
  }

  const timers = new WeakMap();   // el → the mouth's timer
  const typing = new WeakMap();   // node → the typing timer

  function make(size, opts) {
    addCss();
    opts = opts || {};
    const box = document.createElement("span");
    box.className = "bo" + (opts.still ? "" : " bo-bob") + (opts.cls ? " " + opts.cls : "");
    box.setAttribute("aria-hidden", "true");
    if (size) { box.style.width = size + "px"; box.style.height = size + "px"; }
    box.innerHTML = ART;
    return box;
  }

  function quiet(el) {
    if (!el) return;
    clearTimeout(timers.get(el));
    timers.delete(el);
    el.classList.remove("m-open", "m-o");
  }

  // the mouth: open, round, open, shut … a little at random, so it reads as speech
  function talk(el, ms) {
    if (!el) return () => {};
    quiet(el);
    if (still) return () => {};
    const end = ms ? performance.now() + ms : Infinity;
    const shapes = ["m-open", "m-o", "m-open", "", "m-open", "m-o", ""];
    let k = 0;
    const tick = () => {
      el.classList.remove("m-open", "m-o");
      if (performance.now() >= end) { timers.delete(el); return; }
      const s = shapes[(k++ + (Math.random() < .3 ? 1 : 0)) % shapes.length];
      if (s) el.classList.add(s);
      timers.set(el, setTimeout(tick, 85 + Math.random() * 70));
    };
    tick();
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
  const wave = el => once(el, "is-waving", 2600);
  const hop = el => once(el, "is-hopping", 820);

  // the words type in while her mouth moves; a promise for the end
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

  window.Bo = { make, talk, quiet, wave, hop, say, ART };
})();
