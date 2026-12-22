"use client";

import { Search, X } from "lucide-react";
import { type SubmitEvent, useMemo, useState } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import type { DocumentItem } from "@/features/documents/types";
import { searchDocuments } from "./api";
import { SearchHitRow } from "./search-hit-row";
import type { SearchHit, SearchMode, SearchResponse } from "./types";

interface SearchBarPanelProps {
  documents: DocumentItem[];
  getToken: () => Promise<string | null>;
  onSelectDocumentId: (documentId: string) => void;
}

const MODE_OPTIONS: { value: SearchMode; label: string }[] = [
  { value: "hybrid", label: "Hybrid" },
  { value: "keyword", label: "Keyword" },
  { value: "semantic", label: "Semantic" },
  { value: "filter", label: "Filters" },
];

export function SearchBarPanel({ documents, getToken, onSelectDocumentId }: SearchBarPanelProps) {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<SearchMode>("hybrid");
  const [currency, setCurrency] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [minTotal, setMinTotal] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SearchResponse | null>(null);

  const docById = useMemo(
    () => new Map(documents.map((doc) => [doc.document_id, doc])),
    [documents],
  );

  const handleSubmit = async (event: SubmitEvent<HTMLFormElement>) => {
    event.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const token = await getToken();
      if (!token) {
        setError("Session expired. Sign in again.");
        return;
      }
      const data = await searchDocuments(token, {
        q: mode === "filter" ? undefined : query,
        mode,
        currency,
        status: statusFilter || undefined,
        minTotal,
      });
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleClear = () => {
    setQuery("");
    setCurrency("");
    setStatusFilter("");
    setMinTotal("");
    setResult(null);
    setError(null);
  };

  const hasFilters = Boolean(result || error || query || currency || statusFilter || minTotal);

  return (
    <section aria-label="Search" className="space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-ink-muted">Search</h2>
        {result && (
          <span className="text-xs text-ink-muted tabular-nums">
            {result.returned} match{result.returned === 1 ? "" : "es"} via {result.mode_used}
            {result.cached ? " (cached)" : ""}
          </span>
        )}
      </div>

      <div className="data-surface overflow-hidden rounded-2xl">
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3 p-4">
          <div className="flex items-center gap-2">
            <div className="relative min-w-0 flex-1">
              <Search
                className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-ink-muted"
                aria-hidden="true"
              />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search invoice, supplier, or text"
                className="w-full rounded-xl border border-border-solid bg-canvas/40 py-2 pr-3 pl-9 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:bg-surface focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="inline-flex shrink-0 items-center justify-center rounded-xl bg-accent px-4 py-2 text-xs font-medium text-surface hover:bg-accent-hover disabled:opacity-60"
            >
              {loading ? "Searching..." : "Search"}
            </button>
            {hasFilters && (
              <button
                type="button"
                onClick={handleClear}
                title="Clear"
                aria-label="Clear search"
                className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-border-solid bg-surface text-ink-muted hover:border-border-strong hover:text-ink"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              value={mode}
              onChange={(e) => setMode(e.target.value as SearchMode)}
              aria-label="Search mode"
              className="rounded-lg border border-border-solid bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none"
            >
              {MODE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
            <input
              type="text"
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
              placeholder="Currency (BDT)"
              aria-label="Currency filter"
              className="w-28 rounded-lg border border-border-solid bg-surface px-2.5 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
            />
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              aria-label="Review status filter"
              className="rounded-lg border border-border-solid bg-surface px-2.5 py-1.5 text-xs text-ink focus:border-accent focus:outline-none"
            >
              <option value="">All statuses</option>
              <option value="verified">Verified</option>
              <option value="needs_review">Needs review</option>
              <option value="resolved">Resolved</option>
            </select>
            <input
              type="text"
              value={minTotal}
              onChange={(e) => setMinTotal(e.target.value)}
              placeholder="Min total"
              aria-label="Minimum total"
              className="w-24 rounded-lg border border-border-solid bg-surface px-2.5 py-1.5 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
            />
          </div>
        </form>

        {error && (
          <div className="flex items-center gap-2 border-t border-border-solid px-4 py-3 text-xs text-danger-ink">
            <StatusBadge variant="danger" label="Search" />
            <span>{error}</span>
          </div>
        )}

        {result && (
          <div className="border-t border-border-solid">
            {result.items.length === 0 ? (
              <p className="px-4 py-6 text-center text-xs text-ink-muted">
                No matching documents found.
              </p>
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
                    onView={onSelectDocumentId}
                  />
                ))}
              </ul>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
