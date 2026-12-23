"use client";

import { Search, SlidersHorizontal, X } from "lucide-react";
import type { SubmitEvent } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import type { DocumentItem } from "@/features/documents/types";
import { GlassButton } from "@/vendor/liquid-glass";
import { AdvancedSearchFields } from "./advanced-search-fields";
import { SearchHitRow } from "./search-hit-row";
import {
  countActiveAdvancedFilters,
  type SearchFiltersState,
  type SearchHit,
  type SearchResponse,
} from "./types";

interface SearchToolbarProps {
  filters: SearchFiltersState;
  advancedOpen: boolean;
  loading: boolean;
  hasActiveSearch: boolean;
  onToggleAdvanced: () => void;
  onChangeFilter: <K extends keyof SearchFiltersState>(
    key: K,
    value: SearchFiltersState[K],
  ) => void;
  onSubmit: () => void;
  onResetFilters: () => void;
  onClearAll: () => void;
}

export function SearchToolbar({
  filters,
  advancedOpen,
  loading,
  hasActiveSearch,
  onToggleAdvanced,
  onChangeFilter,
  onSubmit,
  onResetFilters,
  onClearAll,
}: SearchToolbarProps) {
  const activeAdvCount = countActiveAdvancedFilters(filters);
  const showClear = hasActiveSearch || Boolean(filters.q.trim()) || activeAdvCount > 0;

  const handleSubmit = (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSubmit();
  };

  return (
    <div className="border-b border-border-solid">
      <form
        onSubmit={handleSubmit}
        className="flex flex-wrap items-center justify-end gap-2 p-3 sm:flex-nowrap sm:justify-start sm:p-4"
      >
        <div className="relative w-full min-w-0 sm:w-auto sm:flex-1">
          <Search
            className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-ink-muted"
            aria-hidden="true"
          />
          <input
            type="text"
            value={filters.q}
            onChange={(e) => onChangeFilter("q", e.target.value)}
            placeholder="Search invoice, supplier, or text"
            aria-label="Search documents"
            className="h-9 w-full rounded-xl border border-border-solid bg-canvas/45 pr-3 pl-9 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:bg-surface focus:outline-none"
          />
        </div>

        <button
          type="button"
          onClick={onToggleAdvanced}
          aria-expanded={advancedOpen}
          className={`inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl border px-3 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
            advancedOpen || activeAdvCount > 0
              ? "border-accent/40 bg-accent/10 text-accent"
              : "border-border-solid bg-surface text-ink-muted hover:border-border-strong hover:text-ink"
          }`}
        >
          <SlidersHorizontal className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Advanced</span>
          {activeAdvCount > 0 && (
            <span className="rounded-md bg-accent px-1.5 py-0.5 text-[10px] leading-none text-surface tabular-nums">
              {activeAdvCount}
            </span>
          )}
        </button>

        {showClear && (
          <button
            type="button"
            onClick={onClearAll}
            title="Clear search"
            aria-label="Clear search"
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-border-solid bg-surface text-ink-muted hover:border-border-strong hover:text-ink"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        )}

        <GlassButton
          type="submit"
          material="tinted"
          size="sm"
          disabled={loading}
          className="h-9 rounded-xl bg-accent px-4 text-xs font-medium text-surface"
        >
          {loading ? "Searching..." : "Search"}
        </GlassButton>
      </form>

      {advancedOpen && (
        <AdvancedSearchFields
          filters={filters}
          loading={loading}
          onChange={onChangeFilter}
          onReset={onResetFilters}
          onApply={onSubmit}
        />
      )}
    </div>
  );
}

interface SearchResultsListProps {
  result: SearchResponse | null;
  error: string | null;
  loadingMore: boolean;
  docById: Map<string, DocumentItem>;
  onView: (documentId: string) => void;
  onLoadMore: () => void;
  onClearSearch: () => void;
}

export function SearchResultsList({
  result,
  error,
  loadingMore,
  docById,
  onView,
  onLoadMore,
  onClearSearch,
}: SearchResultsListProps) {
  return (
    <div>
      {error && (
        <div className="flex items-center gap-2 border-b border-border-solid px-4 py-3 text-xs text-danger-ink">
          <StatusBadge variant="danger" label="Search" />
          <span>{error}</span>
        </div>
      )}

      {result && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-solid bg-canvas/40 px-4 py-2 text-[11px] text-ink-muted tabular-nums">
            <span>
              {result.returned} match{result.returned === 1 ? "" : "es"} via {result.mode_used}
              {result.cached ? " (cached)" : ""}
            </span>
            <button
              type="button"
              onClick={onClearSearch}
              className="font-medium text-accent hover:text-accent-hover"
            >
              Back to all files
            </button>
          </div>

          {result.items.length === 0 ? (
            <div className="px-6 py-10 text-center">
              <p className="text-sm font-medium text-ink">No matching documents</p>
              <p className="mt-1 text-xs text-ink-muted">
                Adjust your query or filters and search again.
              </p>
            </div>
          ) : (
            <ul className="divide-y divide-border-solid">
              {result.items.map((hit: SearchHit) => (
                <SearchHitRow
                  key={
                    hit.chunk_id ??
                    hit.extraction_id ??
                    `${hit.document_id}-${hit.page_number ?? 0}-${hit.chunk_type}`
                  }
                  hit={hit}
                  doc={docById.get(hit.document_id)}
                  onView={onView}
                />
              ))}
            </ul>
          )}

          {result.next_cursor && (
            <div className="border-t border-border-solid px-4 py-2.5 text-center">
              <button
                type="button"
                disabled={loadingMore}
                onClick={onLoadMore}
                className="text-xs font-medium text-accent hover:text-accent-hover disabled:opacity-60"
              >
                {loadingMore ? "Loading..." : "Load more results"}
              </button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
