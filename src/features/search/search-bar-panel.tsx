"use client";

import { Search, X } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import { searchDocuments } from "./api";
import type { SearchHit, SearchMode, SearchResponse } from "./types";

interface SearchBarPanelProps {
  getToken: () => Promise<string | null>;
  onSelectDocumentId: (documentId: string) => void;
}

const MODE_OPTIONS: { value: SearchMode; label: string }[] = [
  { value: "hybrid", label: "Hybrid" },
  { value: "keyword", label: "Keyword" },
  { value: "semantic", label: "Semantic" },
  { value: "filter", label: "Filters" },
];

export function SearchBarPanel({ getToken, onSelectDocumentId }: SearchBarPanelProps) {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<SearchMode>("hybrid");
  const [currency, setCurrency] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [minTotal, setMinTotal] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SearchResponse | null>(null);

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

  return (
    <section className="data-surface rounded-2xl p-4">
      <form onSubmit={(e) => void handleSubmit(e)} className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[220px] flex-1">
          <Search
            className="pointer-events-none absolute top-2.5 left-3 h-3.5 w-3.5 text-ink-muted"
            aria-hidden="true"
          />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search invoice, supplier, or topic"
            className="w-full rounded-xl border border-border-solid bg-surface py-2 pr-3 pl-9 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
          />
        </div>
        <select
          value={mode}
          onChange={(e) => setMode(e.target.value as SearchMode)}
          aria-label="Search mode"
          className="rounded-xl border border-border-solid bg-surface px-2.5 py-2 text-xs text-ink focus:border-accent focus:outline-none"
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
          placeholder="USD / BDT"
          aria-label="Currency filter"
          className="w-24 rounded-xl border border-border-solid bg-surface px-2.5 py-2 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
        />
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Review status filter"
          className="rounded-xl border border-border-solid bg-surface px-2.5 py-2 text-xs text-ink focus:border-accent focus:outline-none"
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
          className="w-24 rounded-xl border border-border-solid bg-surface px-2.5 py-2 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none"
        />
        <button
          type="submit"
          disabled={loading}
          className="inline-flex items-center justify-center rounded-xl bg-accent px-3.5 py-2 text-xs font-medium text-surface hover:bg-accent-hover disabled:opacity-60"
        >
          {loading ? "Searching..." : "Search"}
        </button>
        {(result || error || query || currency || statusFilter || minTotal) && (
          <button
            type="button"
            onClick={handleClear}
            aria-label="Clear search"
            className="inline-flex items-center justify-center rounded-xl border border-border-solid bg-surface p-2 text-ink-muted hover:text-ink"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        )}
      </form>

      {error && (
        <div className="mt-3 flex items-center gap-2 text-xs text-danger-ink">
          <StatusBadge variant="danger" label="Search" />
          <span>{error}</span>
        </div>
      )}

      {result && (
        <div className="mt-3 space-y-2 border-t border-border-solid pt-3">
          <div className="flex items-center justify-between text-[11px] text-ink-muted">
            <span>
              {result.returned} match{result.returned === 1 ? "" : "es"} via{" "}
              <strong className="text-ink">{result.mode_used}</strong>
              {result.cached ? " (cached)" : ""}
            </span>
          </div>
          {result.items.length === 0 ? (
            <p className="text-xs text-ink-muted">No matching documents found.</p>
          ) : (
            <ul className="divide-y divide-border-solid">
              {result.items.map((hit: SearchHit) => (
                <li
                  key={
                    hit.chunk_id ??
                    hit.extraction_id ??
                    `${hit.document_id}-${hit.page_number ?? 0}-${hit.chunk_type}`
                  }
                  className="flex flex-wrap items-center justify-between gap-2 py-2"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-medium text-ink">
                        {hit.supplier || hit.invoice_number || hit.document_id}
                      </span>
                      {hit.invoice_number && (
                        <span className="rounded bg-canvas px-1.5 py-0.5 text-[10px] text-ink-muted">
                          {hit.invoice_number}
                        </span>
                      )}
                      {hit.total && (
                        <span className="text-xs font-medium text-ink">
                          {hit.total} {hit.currency ?? ""}
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 truncate text-[11px] text-ink-muted">{hit.snippet}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => onSelectDocumentId(hit.document_id)}
                    className="rounded-lg border border-border-solid bg-surface px-2.5 py-1 text-[11px] font-medium text-ink hover:border-border-strong"
                  >
                    Open
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
