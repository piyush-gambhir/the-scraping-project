import type { Metadata } from "next";
import Link from "next/link";

import { PageHeader } from "@/components/dashboard/page-parts";

export const metadata: Metadata = { title: "Webhooks" };

const PAYLOAD = `{
  "event": "completed",
  "job_id": "3f0c1b9e-…",
  "status": "completed",
  "progress": 100,
  "completed_urls": 40,
  "failed_urls": 0,
  "total_cost": 0.0312,
  "timestamp": "2026-03-14T08:19:02"
}`;

export default function WebhooksPage() {
  return (
    <>
      <PageHeader
        title="Webhooks"
        description="Your app gets a POST request while a batch job runs and when it is done."
        action={
          <Link href="/docs/webhooks" className="btn btn-secondary h-11">
            Verify a signature
          </Link>
        }
      />
      <div className="grid gap-8 lg:grid-cols-2">
        <dl className="rows overflow-hidden rounded-xl">
          {[
            [
              "Set the address",
              "Webhooks are set for each job. Add webhook_url to a batch request, or fill it in on the new request page.",
            ],
            [
              "Sign the requests",
              "Set WEBHOOK_SECRET on the API. Each request then has an X-Webhook-Signature header.",
            ],
            [
              "Reply with 200",
              "If your server cannot be reached, the request is sent again after a short wait.",
            ],
          ].map(([term, detail]) => (
            <div key={term} className="py-5">
              <dt className="font-semibold">{term}</dt>
              <dd className="mt-1 text-muted-foreground">{detail}</dd>
            </div>
          ))}
        </dl>
        <div className="panel self-start overflow-hidden">
          <p className="px-4 py-3 text-sm font-medium">Example request body</p>
          <pre className="overflow-x-auto bg-surface-1 p-4 font-mono text-[0.8125rem] leading-relaxed">
            {PAYLOAD}
          </pre>
        </div>
      </div>
    </>
  );
}
