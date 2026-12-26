import type { Metadata } from "next";

import { PageHeader, SampleNotice } from "@/components/dashboard/page-parts";
import { SAMPLE_EVENTS } from "@/lib/sample-data";

export const metadata: Metadata = { title: "Audit log" };

export default function AuditPage() {
  return (
    <>
      <PageHeader
        title="Audit log"
        description="What the service did, newest first."
      />
      <SampleNotice />
      <ol className="panel rows">
        {SAMPLE_EVENTS.map((item) => (
          <li
            key={item.time}
            className="grid gap-x-6 gap-y-1 px-5 py-4 sm:grid-cols-[10rem_11rem_minmax(0,1fr)]"
          >
            <time className="text-muted-foreground">{item.time}</time>
            <span className="font-medium">{item.event}</span>
            <span className="text-muted-foreground">{item.detail}</span>
          </li>
        ))}
      </ol>
    </>
  );
}
