"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";

import { CopyButton } from "@/components/dashboard/copy-button";
import { FieldEditor } from "@/components/dashboard/field-editor";
import { PageHeader } from "@/components/dashboard/page-parts";
import { TEMPLATES, type ExtractionSchema } from "@/lib/schemas";
import { deleteSchema, saveSchema, useSavedSchemas } from "@/lib/storage";

const EMPTY: ExtractionSchema = {
  name: "",
  description: "",
  fields: [{ name: "title", type: "string", description: "", required: true }],
};

/** Saved schemas are only known to the browser, so the name is in the query. */
export function SavedSchemaEditor() {
  return <SchemaEditor name={useSearchParams().get("name") ?? undefined} />;
}

export function SchemaEditor({ name }: { name?: string }) {
  const saved = useSavedSchemas().find((schema) => schema.name === name);
  const template = TEMPLATES.find((schema) => schema.name === name);
  const initial = saved ?? template;

  if (name && !initial) {
    return (
      <PageHeader
        title="Schema not found"
        description="It may have been saved in another browser, or deleted."
      />
    );
  }
  // A new key resets the form when the stored schema loads.
  return (
    <EditorForm
      key={saved ? `saved-${name}` : (name ?? "new")}
      initial={initial ?? EMPTY}
      kind={saved ? "saved" : template ? "template" : "new"}
    />
  );
}

function EditorForm({
  initial,
  kind,
}: {
  initial: ExtractionSchema;
  kind: "saved" | "template" | "new";
}) {
  const router = useRouter();
  const [schema, setSchema] = useState<ExtractionSchema>(
    kind === "template" ? { ...initial, name: `my_${initial.name}` } : initial,
  );
  const [error, setError] = useState<string | null>(null);

  const save = (event: FormEvent) => {
    event.preventDefault();
    const name = schema.name.trim();
    const names = schema.fields.map((field) => field.name.trim());
    if (!/^[a-z][a-z0-9_]*$/i.test(name)) {
      setError("The name can use letters, numbers and underscores.");
    } else if (TEMPLATES.some((item) => item.name === name)) {
      setError("A template already uses that name.");
    } else if (names.length === 0 || names.some((item) => !item)) {
      setError("Add at least one field, and name every field.");
    } else if (new Set(names).size !== names.length) {
      setError("Two fields have the same name.");
    } else {
      saveSchema(
        { ...schema, name },
        kind === "saved" ? initial.name : undefined,
      );
      router.push("/schemas");
    }
  };

  return (
    <>
      <PageHeader
        title={kind === "new" ? "New schema" : initial.name}
        description={
          kind === "template"
            ? "This is a template. Saving creates your own copy."
            : "Saved in this browser."
        }
      />
      <form
        onSubmit={save}
        className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_minmax(0,24rem)]"
      >
        <div className="min-w-0 space-y-6">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="schema-name" className="field-label">
                Name
              </label>
              <input
                id="schema-name"
                value={schema.name}
                onChange={(event) =>
                  setSchema({ ...schema, name: event.target.value })
                }
                placeholder="product"
                spellCheck={false}
                className="field font-mono text-sm!"
              />
            </div>
            <div>
              <label htmlFor="schema-description" className="field-label">
                Description
              </label>
              <input
                id="schema-description"
                value={schema.description}
                onChange={(event) =>
                  setSchema({ ...schema, description: event.target.value })
                }
                placeholder="A product page"
                className="field"
              />
            </div>
          </div>
          <div>
            <h2 className="mb-3 text-xl font-semibold">Fields</h2>
            <FieldEditor
              fields={schema.fields}
              onChange={(fields) => setSchema({ ...schema, fields })}
            />
          </div>
        </div>
        <aside className="min-w-0 xl:sticky xl:top-24 xl:self-start">
          <div className="panel overflow-hidden">
            <pre
              tabIndex={0}
              aria-label="Schema as JSON"
              className="max-h-[50vh] overflow-auto bg-surface-1 p-4 font-mono text-[0.8125rem] leading-relaxed"
            >
              {JSON.stringify(schema, null, 2)}
            </pre>
            <div className="space-y-3 p-4">
              {error ? (
                <p role="alert" className="text-sm text-destructive">
                  {error}
                </p>
              ) : null}
              <div className="flex flex-wrap gap-2">
                <button type="submit" className="btn btn-primary h-10">
                  {kind === "template" ? "Save a copy" : "Save schema"}
                </button>
                <CopyButton
                  text={JSON.stringify(schema, null, 2)}
                  label="Copy JSON"
                />
                {kind === "saved" ? (
                  <button
                    type="button"
                    onClick={() => {
                      router.push("/schemas");
                      deleteSchema(initial.name);
                    }}
                    className="btn h-10 text-destructive hover:bg-destructive/10"
                  >
                    Delete
                  </button>
                ) : null}
              </div>
            </div>
          </div>
        </aside>
      </form>
    </>
  );
}
