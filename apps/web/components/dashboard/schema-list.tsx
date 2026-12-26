"use client";

import Link from "next/link";

import { TEMPLATES, type ExtractionSchema } from "@/lib/schemas";
import { useSavedSchemas } from "@/lib/storage";

function Rows({
  schemas,
  path,
}: {
  schemas: ExtractionSchema[];
  path: string;
}) {
  return (
    <ul className="panel rows">
      {schemas.map((schema) => (
        <li key={schema.name}>
          <Link
            href={`${path}${encodeURIComponent(schema.name)}`}
            className="grid gap-x-8 gap-y-2 p-5 transition-colors hover:bg-surface-1 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]"
          >
            <span>
              <span className="block font-mono text-[0.9375rem] font-medium break-all">
                {schema.name}
              </span>
              <span className="mt-1 block text-[0.9375rem] text-muted-foreground">
                {schema.description}
              </span>
            </span>
            <span className="self-center font-mono text-[0.8125rem] leading-relaxed text-muted-foreground">
              {schema.fields.map(({ name }) => name).join(", ")}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

export function SchemaList() {
  const saved = useSavedSchemas();
  return (
    <div className="space-y-10">
      {saved.length > 0 ? (
        <section>
          <h2 className="mb-4 text-xl font-semibold">Your schemas</h2>
          <Rows schemas={saved} path="/schemas/saved?name=" />
        </section>
      ) : null}
      <section>
        <h2 className="mb-4 text-xl font-semibold">Templates</h2>
        <Rows schemas={TEMPLATES} path="/schemas/" />
      </section>
    </div>
  );
}
