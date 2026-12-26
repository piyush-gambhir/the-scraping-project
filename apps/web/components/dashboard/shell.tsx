"use client";

import {
  Activity,
  Boxes,
  ChartColumn,
  FileJson,
  Layers,
  ListChecks,
  Menu,
  Plus,
  ScrollText,
  Search,
  Settings,
  Webhook,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";

import { openCommandMenu } from "@/components/common/CommandK";
import { Wordmark } from "@/components/wordmark";

const GROUPS = [
  {
    label: "Extract",
    items: [
      { label: "New request", href: "/scraping", icon: Plus },
      { label: "Jobs", href: "/jobs", icon: ListChecks },
      { label: "Batches", href: "/batches", icon: Layers },
      { label: "Schemas", href: "/schemas", icon: FileJson },
    ],
  },
  {
    label: "Manage",
    items: [
      { label: "Providers", href: "/providers", icon: Boxes },
      { label: "Webhooks", href: "/webhooks", icon: Webhook },
      { label: "Usage", href: "/billing", icon: ChartColumn },
      { label: "Audit log", href: "/audit", icon: ScrollText },
      { label: "Status", href: "/status", icon: Activity },
      { label: "Settings", href: "/settings", icon: Settings },
    ],
  },
];

function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Dashboard" className="space-y-6">
      {GROUPS.map((group) => (
        <div key={group.label}>
          <p className="px-3 text-[0.8125rem] font-semibold">{group.label}</p>
          <ul className="mt-1.5 space-y-0.5">
            {group.items.map(({ label, href, icon: Icon }) => {
              const active =
                pathname === href || pathname.startsWith(`${href}/`);
              return (
                <li key={href}>
                  <Link
                    href={href}
                    onClick={onNavigate}
                    aria-current={active ? "page" : undefined}
                    className="flex h-10 items-center gap-3 rounded-lg px-3 text-[0.9375rem] text-muted-foreground transition-colors hover:bg-surface-3 hover:text-foreground focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring aria-[current]:bg-brand-soft aria-[current]:font-medium aria-[current]:text-brand"
                  >
                    <Icon className="size-[1.0625rem]" strokeWidth={1.75} />
                    {label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

export function DashboardShell({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);

  return (
    <div className="flex min-h-svh flex-1 flex-col lg:grid lg:grid-cols-[16rem_minmax(0,1fr)]">
      <aside className="sticky top-0 hidden h-svh flex-col gap-6 overflow-y-auto bg-surface-1 p-3 lg:flex">
        <Link
          href="/"
          className="focus-ring flex h-10 items-center rounded-md px-3"
        >
          <Wordmark />
        </Link>
        <Navigation />
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 bg-background/90 backdrop-blur-md">
          <div className="flex h-16 items-center gap-2 px-4 sm:px-8">
            <Link href="/" className="focus-ring rounded-md lg:hidden">
              <Wordmark />
            </Link>
            <button
              type="button"
              onClick={openCommandMenu}
              className="hidden h-10 w-72 items-center gap-2.5 rounded-lg bg-surface-2 px-3 text-[0.9375rem] text-muted-foreground transition-colors hover:bg-surface-3 focus-visible:outline-2 focus-visible:outline-ring lg:flex"
            >
              <Search className="size-4" />
              Go to a page
              <kbd className="ml-auto font-sans text-xs">Ctrl K</kbd>
            </button>
            <div className="ml-auto flex items-center gap-1">
              <Link
                href="/docs"
                className="focus-ring hidden rounded-md px-3 text-[0.9375rem] text-muted-foreground hover:text-foreground sm:block"
              >
                Docs
              </Link>
              <button
                type="button"
                aria-label={open ? "Close menu" : "Open menu"}
                aria-expanded={open}
                onClick={() => setOpen((value) => !value)}
                className="focus-ring grid size-10 place-items-center rounded-lg hover:bg-surface-3 lg:hidden"
              >
                {open ? <X className="size-5" /> : <Menu className="size-5" />}
              </button>
            </div>
          </div>
          {open ? (
            <div className="max-h-[calc(100svh-4rem)] overflow-y-auto p-4 lg:hidden">
              <Navigation onNavigate={() => setOpen(false)} />
            </div>
          ) : null}
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-8 sm:py-10">
          {children}
        </main>
      </div>
    </div>
  );
}
