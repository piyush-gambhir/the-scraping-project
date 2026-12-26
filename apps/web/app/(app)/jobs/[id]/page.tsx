import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { CopyButton } from "@/components/dashboard/copy-button";
import {
  PageHeader,
  Progress,
  SampleNotice,
  Status,
} from "@/components/dashboard/page-parts";
import { SAMPLE_JOBS } from "@/lib/sample-data";

const EXPORTS = ["results", "results.csv", "results.ndjson", "results.zip"];

type Props = { params: Promise<{ id: string }> };

export function generateStaticParams() {
  return SAMPLE_JOBS.map(({ id }) => ({ id }));
}

async function findJob(params: Props["params"]) {
  const { id } = await params;
  return SAMPLE_JOBS.find((job) => job.id === id);
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: (await findJob(params))?.name ?? "Job" };
}

export default async function JobPage({ params }: Props) {
  const job = await findJob(params);
  if (!job) notFound();
  const done = job.completed_urls + job.failed_urls;

  return (
    <>
      <PageHeader
        title={job.name}
        description={
          <span className="font-mono text-sm">
            {job.id}, {job.schema}
          </span>
        }
        action={<Status status={job.status} />}
      />
      <SampleNotice />

      <section className="panel p-5 sm:p-6">
        <div className="mb-3 flex justify-between gap-4 tabular-nums">
          <span className="font-medium">
            {done} of {job.total_urls} pages
          </span>
          <span className="text-muted-foreground">
            {job.failed_urls} failed
          </span>
        </div>
        <Progress
          value={Math.round((done / job.total_urls) * 100)}
          label="Pages processed"
          failed={job.status === "failed"}
        />
        <dl className="mt-6 grid gap-5 sm:grid-cols-3">
          {[
            ["Created", job.created_at],
            ["Tokens", job.total_tokens.toLocaleString("en-US")],
            ["Estimated cost", `$${job.total_cost.toFixed(4)}`],
          ].map(([term, value]) => (
            <div key={term}>
              <dt className="text-sm text-muted-foreground">{term}</dt>
              <dd className="mt-1 text-lg font-medium tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
      </section>

      <h2 className="mt-10 mb-4 text-xl font-semibold">Results</h2>
      <ul className="panel rows">
        {job.results.map((result) => (
          <li
            key={result.url}
            className="grid gap-3 p-5 md:grid-cols-[minmax(0,1fr)_auto]"
          >
            <p className="font-mono text-[0.8125rem] break-all">{result.url}</p>
            <Status status={result.status} />
            {result.data ? (
              <pre className="overflow-x-auto rounded-lg bg-surface-1 p-4 font-mono text-[0.8125rem] leading-relaxed md:col-span-2">
                {JSON.stringify(result.data, null, 2)}
              </pre>
            ) : (
              <p className="text-destructive md:col-span-2">
                {result.error_message}
              </p>
            )}
          </li>
        ))}
      </ul>
      {job.results.length < job.total_urls ? (
        <p className="mt-3 text-sm text-muted-foreground">
          The sample shows {job.results.length} of {job.total_urls} results.
        </p>
      ) : null}

      <h2 className="mt-10 mb-2 text-xl font-semibold">Export</h2>
      <p className="mb-4 text-muted-foreground">
        Copy a path and request it from your API.
      </p>
      <div className="flex flex-wrap gap-2">
        {EXPORTS.map((file) => (
          <CopyButton
            key={file}
            label={file}
            text={`/api/v1/platform/jobs/${job.id}/${file}`}
          />
        ))}
      </div>
    </>
  );
}
