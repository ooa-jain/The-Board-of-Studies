"use client";
import React, { useEffect, useState } from "react";
import { cn } from "@/lib/utils";

type Speed = "slow" | "normal" | "fast" | number;

interface TypeAnimationProps {
  words: string[];
  typingSpeed?: Speed;
  deletingSpeed?: Speed;
  pauseDuration?: number;
  className?: string;
}

const MS: Record<Exclude<Speed, number>, number> = { slow: 90, normal: 55, fast: 30 };
const ms = (s: Speed) => (typeof s === "number" ? s : MS[s]);

/* Types each word, pauses, deletes it and goes on to the next, with a
   blinking caret. One word: typed once and kept. */
const TypeAnimation: React.FC<TypeAnimationProps> = ({
  words,
  typingSpeed = "normal",
  deletingSpeed = "normal",
  pauseDuration = 1500,
  className,
}) => {
  const list = words.length ? words : [""];
  const [index, setIndex] = useState(0);
  const [text, setText] = useState("");
  const [deleting, setDeleting] = useState(false);

  // new words (the loader's current step): start again from the first
  const key = list.join("\u0000");
  useEffect(() => {
    setIndex(0);
    setText("");
    setDeleting(false);
  }, [key]);

  useEffect(() => {
    const word = list[index % list.length];
    let t: ReturnType<typeof setTimeout>;
    if (!deleting && text === word) {
      if (list.length === 1) return;
      t = setTimeout(() => setDeleting(true), pauseDuration);
    } else if (deleting && text === "") {
      setDeleting(false);
      setIndex((i) => (i + 1) % list.length);
      return;
    } else {
      t = setTimeout(
        () => setText(deleting ? word.slice(0, text.length - 1) : word.slice(0, text.length + 1)),
        ms(deleting ? deletingSpeed : typingSpeed),
      );
    }
    return () => clearTimeout(t);
  }, [text, deleting, index, key, list, typingSpeed, deletingSpeed, pauseDuration]);

  return (
    <span className={cn("inline-flex items-center", className)} aria-live="polite">
      {text}
      <span className="ml-0.5 inline-block w-[1px] h-3 bg-current animate-pulse" aria-hidden="true" />
    </span>
  );
};

export default TypeAnimation;
