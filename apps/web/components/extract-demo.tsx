"use client";

import Image from "next/image";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { asset } from "@/lib/asset";

type Value = string | number | string[];

type Example = {
  label: string;
  url: string;
  schema: string;
  data: Record<string, Value>;
  page: (mark: Mark) => ReactNode;
};

type Mark = (
  field: string,
  children: ReactNode,
  className?: string,
) => ReactNode;

const EXAMPLES: Example[] = [
  {
    label: "Product page",
    url: "https://shop.example/seating/ash-counter-stool",
    schema: "ecommerce_product",
    data: {
      title: "Ash counter stool, 65 cm",
      brand: "Fernway",
      price: 140,
      original_price: 165,
      availability: "in_stock",
      rating: 4.7,
      review_count: 218,
    },
    page: (mark) => (
      <div className="grid gap-6 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
        <Image
          src={asset("/stool.jpg")}
          alt=""
          width={800}
          height={900}
          sizes="(min-width: 640px) 280px, 90vw"
          className="aspect-[4/3] w-full rounded-md object-cover sm:aspect-[8/9]"
        />
        <div className="flex flex-col items-start gap-3">
          {mark("brand", "Fernway", "text-sm text-[#6b6b6b]")}
          {mark(
            "title",
            "Ash counter stool, 65\u00a0cm",
            "text-2xl font-semibold leading-tight tracking-[-0.02em]",
          )}
          <div className="flex flex-wrap items-center gap-4 text-sm">
            {mark("rating", "★ 4.7 out of 5")}
            {mark("review_count", "218 reviews", "underline")}
          </div>
          <div className="mt-1 flex items-baseline gap-5">
            {mark("price", "$140.00", "text-2xl font-semibold")}
            {mark(
              "original_price",
              "$165.00",
              "text-base text-[#6b6b6b] line-through",
            )}
          </div>
          {mark(
            "availability",
            "In stock, ships tomorrow",
            "text-sm text-[#6b6b6b]",
          )}
          <span className="mt-2 rounded-md bg-[#171717] px-5 py-2.5 text-sm font-medium text-white">
            Add to basket
          </span>
        </div>
      </div>
    ),
  },
  {
    label: "News article",
    url: "https://news.example/science/tide-clock",
    schema: "news_article",
    data: {
      headline: "A harbour town rebuilds its 1880s tide clock",
      author: "Ines Okafor",
      publish_date: "2026-03-14",
      category: "Science",
      summary:
        "Volunteers spent two winters recutting the gears by hand from the original drawings.",
      tags: ["tides", "engineering", "restoration"],
    },
    page: (mark) => (
      <article className="mx-auto flex max-w-xl flex-col items-start gap-4">
        {mark("category", "Science", "text-sm font-medium text-[#6b6b6b]")}
        {mark(
          "headline",
          "A harbour town rebuilds its 1880s tide clock",
          "font-serif text-3xl leading-[1.12] tracking-[-0.01em] sm:text-4xl",
        )}
        {mark(
          "summary",
          "Volunteers spent two winters recutting the gears by hand from the original drawings.",
          "text-lg leading-snug text-[#6b6b6b]",
        )}
        <div className="flex flex-wrap items-center gap-4 text-sm">
          {mark("author", "By Ines Okafor", "font-medium")}
          {mark("publish_date", "14 March 2026", "text-[#6b6b6b]")}
        </div>
        <div className="w-full space-y-2.5 pt-3">
          {[100, 96, 98, 62].map((width) => (
            <div
              key={width}
              style={{ width: `${width}%` }}
              className="h-2.5 rounded-sm bg-[#eeeeee]"
            />
          ))}
        </div>
        {mark(
          "tags",
          "Tides · Engineering · Restoration",
          "text-sm text-[#6b6b6b]",
        )}
      </article>
    ),
  },
  {
    label: "Job listing",
    url: "https://careers.example/jobs/data-engineer",
    schema: "job_listing",
    data: {
      title: "Data engineer",
      company: "Northlight Maps",
      location: "Lisbon or remote",
      salary_min: 62000,
      salary_max: 78000,
      job_type: "Full-time",
      requirements: ["Python", "PostgreSQL", "Geospatial data"],
    },
    page: (mark) => (
      <div className="mx-auto flex max-w-xl flex-col items-start gap-4">
        {mark("company", "Northlight Maps", "font-medium text-[#6b6b6b]")}
        {mark(
          "title",
          "Data engineer",
          "text-3xl font-semibold tracking-[-0.025em] sm:text-4xl",
        )}
        <div className="flex flex-wrap gap-4 text-[0.9375rem] text-[#6b6b6b]">
          {mark("location", "Lisbon or remote")}
          {mark("job_type", "Full-time")}
        </div>
        <p className="flex flex-wrap items-baseline gap-2.5 text-lg font-medium">
          {mark("salary_min", "€62,000")}
          to
          {mark("salary_max", "€78,000")}
        </p>
        <div className="w-full pt-3">
          <p className="mb-2 font-semibold">What you bring</p>
          {mark(
            "requirements",
            <span className="block space-y-1.5">
              {["Python", "PostgreSQL", "Geospatial data"].map((item) => (
                <span key={item} className="block">
                  – {item}
                </span>
              ))}
            </span>,
            "block w-full",
          )}
        </div>
      </div>
    ),
  },
];

export function ExtractDemo() {
  const [index, setIndex] = useState(0);
  const [active, setActive] = useState("title");
  const [touched, setTouched] = useState(false);
  const [visible, setVisible] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const example = EXAMPLES[index];
  const entries = Object.entries(example.data);

  useEffect(() => {
    const observer = new IntersectionObserver(
      ([entry]) => setVisible(entry.isIntersecting),
      { threshold: 0.35 },
    );
    if (root.current) observer.observe(root.current);
    return () => observer.disconnect();
  }, []);

  // Walks through every field, then moves to the next page.
  useEffect(() => {
    if (touched || !visible) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const timer = setTimeout(() => {
      const fields = Object.keys(EXAMPLES[index].data);
      const next = fields.indexOf(active) + 1;
      if (next < fields.length) {
        setActive(fields[next]);
        return;
      }
      const nextIndex = (index + 1) % EXAMPLES.length;
      setIndex(nextIndex);
      setActive(Object.keys(EXAMPLES[nextIndex].data)[0]);
    }, 1100);
    return () => clearTimeout(timer);
  }, [active, index, touched, visible]);

  // The value lifts off the page and lands in the JSON.
  useEffect(() => {
    if (!visible || !window.matchMedia("(min-width: 64rem)").matches) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const find = (side: string) =>
      root.current?.querySelector<HTMLElement>(`[data-${side}="${active}"]`);
    const from = find("from");
    const to = find("to");
    if (!root.current || !from || !to) return;
    const base = root.current.getBoundingClientRect();
    const start = from.getBoundingClientRect();
    const end = to.getBoundingClientRect();
    const chip = document.createElement("span");
    chip.className = "flying-value";
    chip.setAttribute("aria-hidden", "true");
    chip.textContent = from.textContent;
    chip.style.left = `${start.left - base.left}px`;
    chip.style.top = `${start.top - base.top}px`;
    root.current.append(chip);
    const x = end.left - start.left + 8;
    const y = end.top - start.top;
    const flight = chip.animate(
      [
        { transform: "none", opacity: 1 },
        {
          transform: `translate(${x / 2}px, ${y / 2 - 28}px) scale(1.06)`,
          opacity: 1,
          offset: 0.5,
        },
        { transform: `translate(${x}px, ${y}px) scale(0.8)`, opacity: 0 },
      ],
      { duration: 720, easing: "cubic-bezier(0.4, 0, 0.2, 1)" },
    );
    flight.onfinish = () => chip.remove();
    return () => {
      flight.cancel();
      chip.remove();
    };
  }, [active, index, visible]);

  const choose = (field: string) => {
    setTouched(true);
    setActive(field);
  };

  const mark: Mark = (field, children, className = "") => (
    <button
      type="button"
      data-from={field}
      aria-label={`Show ${field} in the result`}
      onMouseEnter={() => choose(field)}
      onFocus={() => choose(field)}
      onClick={() => choose(field)}
      className={`-mx-1.5 cursor-pointer rounded px-1.5 py-0.5 text-left outline-[1.5px] transition-[background-color,outline-color] duration-200 ${
        active === field
          ? "bg-[#dcf5e6] outline-[#2a9462]"
          : "outline-transparent hover:bg-[#f0f9f4]"
      } ${className}`}
    >
      {children}
    </button>
  );

  return (
    <div ref={root} className="frame relative">
      <div
        role="group"
        aria-label="Example page"
        className="scroll-none flex gap-1 overflow-x-auto px-3 py-2.5"
      >
        {EXAMPLES.map((item, itemIndex) => (
          <button
            key={item.label}
            type="button"
            aria-pressed={itemIndex === index}
            onClick={() => {
              setIndex(itemIndex);
              choose(Object.keys(item.data)[0]);
            }}
            className="segment"
          >
            {item.label}
          </button>
        ))}
      </div>

      <div className="grid lg:grid-cols-2">
        <div className="flex min-w-0 flex-col bg-white text-[#171717]">
          <p className="truncate bg-[#f4f4f2] px-5 py-3 font-mono text-xs text-[#6b6b6b]">
            {example.url}
          </p>
          <div className="flex min-h-[23rem] flex-1 flex-col justify-center p-5 sm:p-8 lg:h-[26rem]">
            {example.page(mark)}
          </div>
        </div>

        <div className="flex min-w-0 flex-col bg-surface-1">
          <p className="px-5 py-3 font-mono text-xs text-muted-foreground">
            {example.schema}.json
          </p>
          <div className="flex flex-1 flex-col justify-center px-3 py-5 font-mono text-[0.8125rem] leading-relaxed">
            <p className="px-2 text-muted-foreground">{"{"}</p>
            {entries.map(([field, value], entryIndex) => (
              <button
                key={field}
                type="button"
                data-to={field}
                aria-label={`Show ${field} on the page`}
                onMouseEnter={() => choose(field)}
                onFocus={() => choose(field)}
                onClick={() => choose(field)}
                className={`block w-full cursor-pointer rounded-md py-1.5 pr-2 pl-6 text-left break-words transition-colors duration-200 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring ${
                  active === field ? "bg-brand-soft" : ""
                }`}
              >
                <span className="text-muted-foreground">
                  &quot;{field}&quot;:
                </span>{" "}
                <span className={typeof value === "number" ? "text-brand" : ""}>
                  {Array.isArray(value)
                    ? `[${value.map((item) => JSON.stringify(item)).join(", ")}]`
                    : JSON.stringify(value)}
                </span>
                {entryIndex < entries.length - 1 ? "," : ""}
              </button>
            ))}
            <p className="px-2 text-muted-foreground">{"}"}</p>
          </div>
        </div>
      </div>
    </div>
  );
}
