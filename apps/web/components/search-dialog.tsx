"use client";

import { useStaticSearch } from "fumadocs-core/search/client/orama-static";
import {
  SearchDialog,
  SearchDialogClose,
  SearchDialogContent,
  SearchDialogHeader,
  SearchDialogIcon,
  SearchDialogInput,
  SearchDialogList,
  SearchDialogOverlay,
  type SharedProps,
} from "fumadocs-ui/components/dialog/search";
import { useState } from "react";

import { asset } from "@/lib/asset";

// The dialog focuses its input a frame late, which loses keys typed in between.
// A microtask is early enough, and still lets it record what had focus before.
function focusInput(input: HTMLInputElement | null) {
  queueMicrotask(() => input?.focus({ preventScroll: true }));
}

/** The index is downloaded and searched in the browser. */
export default function StaticSearchDialog({
  initialSearch,
  ...props
}: SharedProps & { initialSearch: string }) {
  const [retry, setRetry] = useState(0);
  // A failed download is remembered by its URL, so a retry needs a new one.
  const search = useStaticSearch({
    from: asset("/api/search") + (retry ? `?retry=${retry}` : ""),
  });

  // Take over what was typed while this code was still downloading.
  const [started, setStarted] = useState(false);
  if (!started) {
    setStarted(true);
    search.onSearchChange(initialSearch);
  }

  function onSearchChange(value: string) {
    if (search.error && !search.isLoading) setRetry(Date.now());
    search.onSearchChange(value);
  }

  return (
    <SearchDialog {...search} onSearchChange={onSearchChange} {...props}>
      <SearchDialogOverlay />
      <SearchDialogContent>
        <SearchDialogHeader>
          <SearchDialogIcon />
          <SearchDialogInput ref={focusInput} />
          <SearchDialogClose />
        </SearchDialogHeader>
        <SearchDialogList />
      </SearchDialogContent>
    </SearchDialog>
  );
}
