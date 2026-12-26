"use client";

import type { SharedProps } from "fumadocs-ui/components/dialog/search";
import { Search } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";

type SearchModule = typeof import("@/components/search-dialog");

// Not React.lazy: it remembers a failed download, so search would stay broken.
const loadSearch = () => import("@/components/search-dialog");

/** Downloads the search code on first use, not with every page. */
export default function LazySearchDialog(props: SharedProps) {
  const [search, setSearch] = useState<SearchModule>();
  const [query, setQuery] = useState("");

  // Start early when the pointer or focus reaches a search button.
  useEffect(() => {
    if (search) return;
    const preload = ({ target }: Event) => {
      if (
        target instanceof Element &&
        target.closest("[data-search], [data-search-full]")
      ) {
        loadSearch().then(setSearch, () => {});
      }
    };
    document.addEventListener("pointerover", preload);
    document.addEventListener("focusin", preload);
    return () => {
      document.removeEventListener("pointerover", preload);
      document.removeEventListener("focusin", preload);
    };
  }, [search]);

  if (search) return <search.default {...props} initialSearch={query} />;
  if (!props.open) return null;
  return (
    <LoadingDialog
      query={query}
      onQueryChange={setQuery}
      onLoad={setSearch}
      onClose={() => props.onOpenChange(false)}
    />
  );
}

/** Looks like the search dialog and takes typing until the real one is ready. */
function LoadingDialog({
  query,
  onQueryChange,
  onLoad,
  onClose,
}: {
  query: string;
  onQueryChange: (query: string) => void;
  onLoad: (search: SearchModule) => void;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [attempt, setAttempt] = useState(0);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    loadSearch().then(onLoad, () => setFailed(true));
  }, [attempt, onLoad]);

  // Closing hands focus back before the real dialog records where it was.
  useLayoutEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  return (
    <dialog
      ref={ref}
      aria-label="Search"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
      className="fixed left-1/2 top-4 md:top-[max(--spacing(4),calc(50%-250px))] w-[calc(100%-1rem)] max-w-screen-sm -translate-x-1/2 rounded-xl bg-fd-popover text-fd-popover-foreground shadow-2xl backdrop:bg-fd-overlay backdrop:backdrop-blur-xs"
    >
      <div className="flex items-center gap-2 p-3">
        <Search className="size-5 text-fd-muted-foreground" />
        <input
          aria-label="Search"
          placeholder="Search"
          value={query}
          onChange={(event) => {
            onQueryChange(event.target.value);
            if (failed) {
              setFailed(false);
              setAttempt(attempt + 1);
            }
          }}
          className="w-0 flex-1 bg-transparent text-lg outline-none placeholder:text-fd-muted-foreground"
        />
        <button
          type="button"
          aria-label="Close search"
          onClick={onClose}
          className="rounded-md bg-surface-3 px-2 py-1.5 font-mono text-xs text-fd-muted-foreground transition-colors hover:bg-fd-accent hover:text-fd-accent-foreground"
        >
          ESC
        </button>
      </div>
      <p
        role="status"
        className="py-12 text-center text-sm text-fd-muted-foreground"
      >
        {failed
          ? "Search failed to load. Type to try again, or reload the page."
          : "Loading search…"}
      </p>
    </dialog>
  );
}
