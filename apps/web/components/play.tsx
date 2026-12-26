"use client";

import {
  type ComponentPropsWithoutRef,
  useEffect,
  useRef,
  useState,
} from "react";

type State = "" | "play-wait" | "play-on";

/** Plays the CSS motion inside it once when it scrolls into view, and again on hover. */
export function Play({
  className = "",
  children,
  ...props
}: ComponentPropsWithoutRef<"div">) {
  const root = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<State>("");

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        setState(entry.isIntersecting ? "play-on" : "play-wait");
        if (entry.isIntersecting) observer.disconnect();
      },
      { threshold: 0.35 },
    );
    if (root.current) observer.observe(root.current);
    return () => observer.disconnect();
  }, []);

  const replay = () => {
    if (state !== "play-on") return;
    for (const motion of root.current?.getAnimations({ subtree: true }) ?? []) {
      if (motion.playState !== "finished") return;
    }
    setState("play-wait");
    requestAnimationFrame(() =>
      requestAnimationFrame(() => setState("play-on")),
    );
  };

  return (
    <div
      ref={root}
      onPointerEnter={replay}
      className={`${className} ${state}`}
      {...props}
    >
      {children}
    </div>
  );
}
