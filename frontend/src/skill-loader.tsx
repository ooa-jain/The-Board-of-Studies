/* The bundle the portal loads (app/static/dist/skill-loader.js): it puts
   window.SkillLoader on the page, and stage.js mounts the React loader with
   it while the skill mapping is extracted. */
import React from "react";
import { createRoot, type Root } from "react-dom/client";
import ModernLoader from "@/components/ui/modern-loader";
import "./index.css";

type Opts = { words?: string[] };
const roots = new WeakMap<Element, Root>();

function render(el: Element, opts: Opts) {
  let root = roots.get(el);
  if (!root) {
    el.classList.add("bos-tw");
    root = createRoot(el);
    roots.set(el, root);
  }
  root.render(<ModernLoader words={opts.words && opts.words.length ? opts.words : undefined} />);
}

const api = {
  mount: (el: Element, opts: Opts = {}) => render(el, opts),
  update: (el: Element, opts: Opts = {}) => render(el, opts),
  unmount: (el: Element) => {
    const root = roots.get(el);
    if (root) { root.unmount(); roots.delete(el); }
  },
};

declare global { interface Window { SkillLoader: typeof api } }
window.SkillLoader = api;
