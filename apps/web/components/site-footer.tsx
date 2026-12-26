import Link from "next/link";

import { Wordmark } from "@/components/wordmark";
import { site } from "@/lib/site";

const linkClass =
  "focus-ring flex min-h-9 items-center rounded-md text-sm transition-opacity hover:opacity-70";

export function SiteFooter() {
  return (
    <footer className="site-footer">
      <div className="site-container flex flex-col gap-8 py-10 md:flex-row md:items-start md:justify-between">
        <div>
          <Wordmark />
          <p className="mt-3 text-sm">{site.footnote}</p>
        </div>
        <nav aria-label="Footer" className="flex flex-wrap gap-x-6">
          {site.footer.map(({ label, href }) =>
            href.startsWith("/") ? (
              <Link key={label} href={href} className={linkClass}>
                {label}
              </Link>
            ) : (
              <a key={label} href={href} className={linkClass}>
                {label}
              </a>
            ),
          )}
        </nav>
      </div>
      <p aria-hidden className="footer-name" style={{ fontSize: "10.9vw" }}>
        {site.name}
      </p>
    </footer>
  );
}
