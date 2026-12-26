"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Menu, X } from "lucide-react";

import { Wordmark } from "@/components/wordmark";
import { site } from "@/lib/site";

const navLink =
  "focus-ring focus-visible:-outline-offset-2! flex min-h-9 items-center rounded-full px-3.5 text-sm font-medium transition-colors hover:bg-foreground/5";
const iconButton =
  "focus-ring focus-visible:-outline-offset-2! size-9 cursor-pointer place-items-center rounded-full transition-colors hover:bg-foreground/5";

export function SiteHeader() {
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLElement>(null);

  useEffect(() => {
    const close = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (menu.current?.contains(document.activeElement))
        toggle.current?.focus();
      setOpen(false);
    };
    const scroll = () => setScrolled(window.scrollY > 8);
    scroll();
    window.addEventListener("keydown", close);
    window.addEventListener("scroll", scroll, { passive: true });
    return () => {
      window.removeEventListener("keydown", close);
      window.removeEventListener("scroll", scroll);
    };
  }, []);

  return (
    <header
      className={`sticky top-0 z-50 transition-colors duration-200 ${
        open
          ? "bg-background"
          : scrolled
            ? "bg-background/85 backdrop-blur-md"
            : ""
      }`}
    >
      <div className="site-container flex h-16 items-center justify-between gap-4 md:grid md:grid-cols-[1fr_auto_1fr]">
        <Link
          href="/"
          aria-label={`${site.name} home`}
          className="focus-ring flex min-h-9 items-center justify-self-start rounded-md"
        >
          <Wordmark />
        </Link>

        <nav aria-label="Main" className="hidden items-center md:flex">
          {site.nav.map(({ label, href }) => (
            <Link key={label} href={href} className={navLink}>
              {label}
            </Link>
          ))}
        </nav>

        <div className="flex items-center justify-end gap-1">
          <a href={site.repository} className={`${navLink} hidden sm:flex`}>
            GitHub
          </a>
          <Link
            href={site.action.href}
            className="btn btn-primary ml-2 hidden min-h-9 px-3.5 text-sm sm:inline-flex"
          >
            {site.action.label}
          </Link>
          <button
            ref={toggle}
            type="button"
            aria-label={open ? "Close menu" : "Open menu"}
            aria-expanded={open}
            aria-controls="mobile-menu"
            onClick={() => setOpen((value) => !value)}
            className={`${iconButton} grid size-11 md:hidden`}
          >
            {open ? <X className="size-5" /> : <Menu className="size-5" />}
          </button>
        </div>
      </div>

      {open ? (
        <nav
          ref={menu}
          id="mobile-menu"
          aria-label="Mobile"
          className="absolute inset-x-0 top-full max-h-[calc(100dvh-4rem)] overflow-y-auto bg-background pt-2 pb-5 md:hidden"
        >
          <div className="site-container flex flex-col">
            {[...site.nav, { label: "GitHub", href: site.repository }].map(
              ({ label, href }) => (
                <Link
                  key={label}
                  href={href}
                  onClick={() => setOpen(false)}
                  className="focus-ring rounded-md py-3 font-medium"
                >
                  {label}
                </Link>
              ),
            )}
            <Link
              href={site.action.href}
              className="btn btn-primary mt-3 sm:hidden"
            >
              {site.action.label}
            </Link>
          </div>
        </nav>
      ) : null}
    </header>
  );
}
