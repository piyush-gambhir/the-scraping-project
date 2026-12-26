"use client";

import { useMemo, useState } from "react";

import { CopyButton } from "@/components/dashboard/copy-button";
import { FieldEditor } from "@/components/dashboard/field-editor";
import { PROVIDERS } from "@/lib/providers";
import { TEMPLATES, type ExtractionSchema } from "@/lib/schemas";
import { useApiUrl, useSavedSchemas } from "@/lib/storage";

const PAGE_OPTIONS = [
  {
    key: "handle_infinite_scroll",
    label: "Scroll to load more",
    help: "For pages that add content as you scroll",
    initial: false,
  },
  {
    key: "handle_pagination",
    label: "Follow pagination",
    help: "Reads up to 3 pages",
    initial: false,
  },
  {
    key: "close_modals",
    label: "Close pop-ups",
    help: "Cookie banners and dialogs",
    initial: true,
  },
  {
    key: "take_screenshot",
    label: "Take a screenshot",
    help: "Saved with the result",
    initial: false,
  },
  {
    key: "enable_caching",
    label: "Use the cache",
    help: "Reuses a recent result for the same page and schema",
    initial: true,
  },
] as const;

type OptionKey = (typeof PAGE_OPTIONS)[number]["key"];

const quote = (value: string) => value.replaceAll("'", "'\\''");

export function RequestBuilder() {
  const apiUrl = useApiUrl();
  const saved = useSavedSchemas();
  const [mode, setMode] = useState<"single" | "batch">("single");
  const [urls, setUrls] = useState(
    "https://shop.example/kettles/enamel-camp-kettle",
  );
  const [schema, setSchema] = useState<ExtractionSchema>(TEMPLATES[0]);
  const [provider, setProvider] = useState("");
  const [timeout, setTimeout] = useState(30);
  const [webhook, setWebhook] = useState("");
  const [format, setFormat] = useState<"curl" | "json">("curl");
  const [options, setOptions] = useState(
    () =>
      Object.fromEntries(
        PAGE_OPTIONS.map(({ key, initial }) => [key, initial]),
      ) as Record<OptionKey, boolean>,
  );

  const urlList = urls
    .split(/\s+/)
    .map((url) => url.trim())
    .filter(Boolean);
  const problem =
    urlList.length === 0
      ? "Add at least one page address."
      : urlList.some((url) => !/^https?:\/\/\S+\.\S+/.test(url))
        ? "Each address must start with http:// or https://."
        : schema.fields.length === 0
          ? "Add at least one field."
          : schema.fields.some(({ name }) => !name.trim())
            ? "Every field needs a name."
            : null;

  const body = useMemo(() => {
    const changed = Object.fromEntries(
      PAGE_OPTIONS.filter(({ key, initial }) => options[key] !== initial).map(
        ({ key }) => [key, options[key]],
      ),
    );
    return JSON.stringify(
      {
        urls: mode === "single" ? urlList.slice(0, 1) : urlList,
        schema: {
          name: schema.name,
          description: schema.description,
          fields: schema.fields,
        },
        ...(provider && { preferred_provider: provider }),
        ...(timeout !== 30 && { timeout }),
        ...changed,
        ...(mode === "batch" && webhook && { webhook_url: webhook }),
      },
      null,
      2,
    );
  }, [mode, options, provider, schema, timeout, urlList, webhook]);

  const path =
    mode === "single" ? "/platform/extract" : "/platform/extract/batch";
  const curl = `curl "${apiUrl}/api/v1${path}" \\
  -H "Content-Type: application/json" \\
  -d '${quote(body)}'`;
  const output = format === "curl" ? curl : body;

  return (
    <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
      <form
        className="min-w-0 space-y-10"
        onSubmit={(event) => event.preventDefault()}
      >
        <section aria-labelledby="pages-heading">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <h2 id="pages-heading" className="text-xl font-semibold">
              Pages
            </h2>
            <div
              role="group"
              aria-label="Number of pages"
              className="flex rounded-lg bg-surface-1 p-1"
            >
              {(["single", "batch"] as const).map((item) => (
                <button
                  key={item}
                  type="button"
                  aria-pressed={mode === item}
                  onClick={() => setMode(item)}
                  className="focus-ring h-8 rounded-md px-3.5 text-sm text-muted-foreground aria-pressed:bg-surface-2 aria-pressed:font-medium aria-pressed:text-foreground aria-pressed:shadow-sm"
                >
                  {item === "single" ? "One page" : "Many pages"}
                </button>
              ))}
            </div>
          </div>
          <label htmlFor="urls" className="field-label">
            {mode === "single"
              ? "Page address"
              : "Page addresses, one per line"}
          </label>
          {mode === "single" ? (
            <input
              id="urls"
              type="url"
              value={urls.split("\n")[0]}
              onChange={(event) => setUrls(event.target.value)}
              className="field"
            />
          ) : (
            <textarea
              id="urls"
              rows={5}
              value={urls}
              onChange={(event) => setUrls(event.target.value)}
              spellCheck={false}
              className="field font-mono text-sm!"
            />
          )}
          {mode === "batch" ? (
            <div className="mt-4">
              <label htmlFor="webhook" className="field-label">
                Webhook address, optional
              </label>
              <input
                id="webhook"
                type="url"
                value={webhook}
                onChange={(event) => setWebhook(event.target.value)}
                placeholder="https://your-app.example/webhooks/scraping"
                className="field"
              />
            </div>
          ) : null}
        </section>

        <section aria-labelledby="fields-heading">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <h2 id="fields-heading" className="text-xl font-semibold">
              Fields
            </h2>
            <label className="flex items-center gap-2 text-sm">
              Start from
              <select
                value=""
                onChange={(event) => {
                  const next = [...TEMPLATES, ...saved].find(
                    ({ name }) => name === event.target.value,
                  );
                  if (next) setSchema(next);
                }}
                className="field w-auto!"
              >
                <option value="" disabled>
                  {schema.name}
                </option>
                {[...TEMPLATES, ...saved].map(({ name }) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <FieldEditor
            fields={schema.fields}
            onChange={(fields) => setSchema({ ...schema, fields })}
          />
        </section>

        <section aria-labelledby="options-heading">
          <h2 id="options-heading" className="mb-4 text-xl font-semibold">
            Options
          </h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="provider" className="field-label">
                Provider
              </label>
              <select
                id="provider"
                value={provider}
                onChange={(event) => setProvider(event.target.value)}
                className="field"
              >
                <option value="">Cheapest available</option>
                {PROVIDERS.map(({ id, name }) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="timeout" className="field-label">
                Timeout in seconds
              </label>
              <input
                id="timeout"
                type="number"
                min={5}
                max={300}
                value={timeout}
                onChange={(event) =>
                  setTimeout(
                    Math.min(300, Math.max(5, Number(event.target.value) || 5)),
                  )
                }
                className="field"
              />
            </div>
          </div>
          <ul className="mt-5 rows overflow-hidden rounded-xl">
            {PAGE_OPTIONS.map(({ key, label, help }) => (
              <li key={key}>
                <label className="flex cursor-pointer items-center justify-between gap-4 px-4 py-3">
                  <span>
                    <span className="block font-medium">{label}</span>
                    <span className="text-sm text-muted-foreground">
                      {help}
                    </span>
                  </span>
                  <input
                    type="checkbox"
                    checked={options[key]}
                    onChange={(event) =>
                      setOptions({ ...options, [key]: event.target.checked })
                    }
                    className="size-[1.125rem] shrink-0 accent-brand"
                  />
                </label>
              </li>
            ))}
          </ul>
        </section>
      </form>

      <aside className="min-w-0 xl:sticky xl:top-24 xl:self-start">
        <div className="panel overflow-hidden">
          <div className="flex items-center justify-between gap-2 px-3 py-2">
            <div role="group" aria-label="Format" className="flex">
              {(["curl", "json"] as const).map((item) => (
                <button
                  key={item}
                  type="button"
                  aria-pressed={format === item}
                  onClick={() => setFormat(item)}
                  className="focus-ring h-9 rounded-md px-3 text-sm text-muted-foreground aria-pressed:font-medium aria-pressed:text-foreground"
                >
                  {item === "curl" ? "cURL" : "JSON body"}
                </button>
              ))}
            </div>
          </div>
          <pre
            tabIndex={0}
            aria-label="Request"
            className="max-h-[min(32rem,55vh)] overflow-auto bg-surface-1 p-4 font-mono text-[0.8125rem] leading-relaxed"
          >
            {output}
          </pre>
          <div className="p-4">
            {problem ? (
              <p role="alert" className="mb-3 text-sm text-destructive">
                {problem}
              </p>
            ) : null}
            <CopyButton
              text={output}
              label="Copy request"
              className="btn btn-primary h-11 w-full"
            />
          </div>
        </div>
      </aside>
    </div>
  );
}
