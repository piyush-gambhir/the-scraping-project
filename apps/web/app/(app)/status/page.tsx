import type { Metadata } from "next";

import { PageHeader, SampleNotice } from "@/components/dashboard/page-parts";

export const metadata: Metadata = { title: "Status" };

const PARTS = [
  { name: "API", detail: "Answers requests", ok: true },
  { name: "Workers", detail: "3 workers running", ok: true },
  { name: "Queue", detail: "Slower than usual", ok: false },
  { name: "Browsers", detail: "2 of 5 in use", ok: true },
];

export default function StatusPage() {
  return (
    <>
      <PageHeader
        title="Status"
        description={
          <>
            For live values, call{" "}
            <code className="font-mono text-sm">
              GET /api/v1/platform/health
            </code>
            .
          </>
        }
      />
      <SampleNotice />
      <ul className="panel rows">
        {PARTS.map((part) => (
          <li
            key={part.name}
            className="flex items-center justify-between gap-4 px-5 py-4"
          >
            <span>
              <span className="block font-medium">{part.name}</span>
              <span className="text-[0.9375rem] text-muted-foreground">
                {part.detail}
              </span>
            </span>
            <span
              className={`inline-flex items-center gap-2 font-medium ${
                part.ok ? "text-success" : "text-warning"
              }`}
            >
              <span className="size-2 rounded-full bg-current" />
              {part.ok ? "Working" : "Slow"}
            </span>
          </li>
        ))}
      </ul>
    </>
  );
}
