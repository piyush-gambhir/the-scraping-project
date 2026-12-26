"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

const ITEMS = [
  { label: "New request", href: "/scraping" },
  { label: "Jobs", href: "/jobs" },
  { label: "Batches", href: "/batches" },
  { label: "Schemas", href: "/schemas" },
  { label: "New schema", href: "/schemas/new" },
  { label: "Providers", href: "/providers" },
  { label: "Webhooks", href: "/webhooks" },
  { label: "Usage", href: "/billing" },
  { label: "Audit log", href: "/audit" },
  { label: "Status", href: "/status" },
  { label: "Settings", href: "/settings" },
  { label: "Docs", href: "/docs" },
  { label: "API reference", href: "/docs/api-reference" },
];

const OPEN_EVENT = "scraping-everything:command-menu";

export function openCommandMenu() {
  window.dispatchEvent(new Event(OPEN_EVENT));
}

export function CommandK() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const router = useRouter();

  useEffect(() => {
    const open = () => {
      setQuery("");
      if (!dialog.current?.open) dialog.current?.showModal();
    };
    // Capture runs before the docs search, which uses the same shortcut.
    const onKeydown = (event: KeyboardEvent) => {
      if (
        !(event.metaKey || event.ctrlKey) ||
        event.key.toLowerCase() !== "k"
      ) {
        return;
      }
      event.preventDefault();
      event.stopImmediatePropagation();
      if (dialog.current?.open) dialog.current.close();
      else open();
    };
    window.addEventListener("keydown", onKeydown, { capture: true });
    window.addEventListener(OPEN_EVENT, open);
    return () => {
      window.removeEventListener("keydown", onKeydown, { capture: true });
      window.removeEventListener(OPEN_EVENT, open);
    };
  }, []);

  const results = useMemo(() => {
    const needle = query.toLowerCase().trim();
    return ITEMS.filter((item) => item.label.toLowerCase().includes(needle));
  }, [query]);

  const go = (href: string) => {
    dialog.current?.close();
    router.push(href);
  };

  return (
    <dialog
      ref={dialog}
      aria-label="Go to a page"
      onClick={(event) => {
        if (event.target === dialog.current) dialog.current?.close();
      }}
      className="mx-auto mt-[12vh] w-[min(34rem,calc(100vw-2rem))] rounded-xl bg-popover p-2 text-popover-foreground shadow-2xl backdrop:bg-black/40"
    >
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (results[0]) go(results[0].href);
        }}
      >
        <input
          autoFocus
          aria-label="Page name"
          placeholder="Go to a page"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          className="h-12 w-full bg-transparent px-3 text-base outline-none placeholder:text-muted-foreground"
        />
      </form>
      <ul className="max-h-80 overflow-y-auto pt-2">
        {results.map((item) => (
          <li key={item.href}>
            <button
              type="button"
              onClick={() => go(item.href)}
              className="w-full rounded-lg px-3 py-2.5 text-left hover:bg-surface-3 focus-visible:bg-surface-3 focus-visible:outline-none"
            >
              {item.label}
            </button>
          </li>
        ))}
        {results.length === 0 ? (
          <li className="px-3 py-6 text-center text-muted-foreground">
            No page matches “{query}”
          </li>
        ) : null}
      </ul>
    </dialog>
  );
}
