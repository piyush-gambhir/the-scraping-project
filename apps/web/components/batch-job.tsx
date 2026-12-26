"use client";

import { useEffect, useRef, useState } from "react";

const TOTAL = 120;
const RESTING = 87;
const ROWS = [
  { path: "/seating/ash-counter-stool", at: 0, tokens: "1,284" },
  { path: "/seating/folding-chair", at: 24, tokens: "1,102" },
  { path: "/tables/oak-side-table", at: 48, tokens: "1,391" },
  { path: "/lighting/paper-pendant", at: 71, failed: "price: required" },
  { path: "/storage/wall-shelf", at: 96, tokens: "1,167" },
];

/** A batch job of 120 pages that fills up while it is on screen. */
export function BatchJob() {
  const [done, setDone] = useState(RESTING);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let timer: ReturnType<typeof setInterval> | undefined;
    const observer = new IntersectionObserver(
      ([entry]) => {
        clearInterval(timer);
        if (!entry.isIntersecting) return;
        // Counting past the end holds the finished job on screen for a while.
        timer = setInterval(
          () => setDone((value) => (value > TOTAL + 50 ? 0 : value + 1)),
          90,
        );
      },
      { threshold: 0.4 },
    );
    if (root.current) observer.observe(root.current);
    return () => {
      clearInterval(timer);
      observer.disconnect();
    };
  }, []);

  const finished = Math.min(done, TOTAL);

  return (
    <div ref={root} className="frame text-sm">
      <div className="p-5">
        <div className="flex justify-between gap-4">
          <p className="font-medium">Furniture catalogue</p>
          <p className="text-muted-foreground tabular-nums">
            {finished} of {TOTAL} pages
          </p>
        </div>
        <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-surface-3">
          <div
            className="h-full rounded-full bg-brand transition-[width] duration-100"
            style={{ width: `${(finished / TOTAL) * 100}%` }}
          />
        </div>
      </div>
      <ul>
        {ROWS.map((row) => {
          const ready = finished > row.at;
          return (
            <li
              key={row.path}
              className="flex items-center justify-between gap-4 px-5 py-3.5 odd:bg-surface-1/60"
            >
              <span className="truncate font-mono text-xs">{row.path}</span>
              <span
                className={`shrink-0 ${
                  ready && row.failed
                    ? "text-destructive"
                    : "text-muted-foreground"
                }`}
              >
                {!ready
                  ? "Waiting"
                  : row.failed
                    ? `Failed, ${row.failed}`
                    : `${row.tokens} tokens`}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
