"use client";

import { Eye, FileSpreadsheet, FileText, ImageIcon } from "lucide-react";
import type { DocumentItem } from "@/features/documents/types";
import type { SearchHit } from "./types";

interface SearchHitRowProps {
  hit: SearchHit;
  doc?: DocumentItem;
  onView: (documentId: string) => void;
}

function ResultIcon({ kind }: { kind?: string }) {
  if (kind === "xlsx" || kind === "xls" || kind === "csv") {
    return <FileSpreadsheet className="h-4 w-4 shrink-0 text-ink-muted" aria-hidden="true" />;
  }
  if (kind === "image") {
    return <ImageIcon className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />;
  }
  return <FileText className="h-4 w-4 shrink-0 text-ink-muted" aria-hidden="true" />;
}

function filenameFromSnippet(snippet: string): string | null {
  const docMatch = snippet.match(/^Document:\s*([^.]+\.[a-z0-9]{2,5})\./i);
  if (docMatch?.[1]) return docMatch[1].trim();
  const leadMatch = snippet.match(/^([^.]+\.[a-z0-9]{2,5})\./i);
  if (leadMatch?.[1]) return leadMatch[1].trim();
  return null;
}

function formatSnippet(snippet: string, filename: string | null): string {
  let clean = snippet.trim();
  if (filename) {
    const escaped = filename.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    clean = clean
      .replace(new RegExp(`^Document:\\s*${escaped}\\.\\s*`, "i"), "")
      .replace(new RegExp(`^${escaped}\\.\\s*`, "i"), "");
  }
  return clean || snippet.trim();
}

export function SearchHitRow({ hit, doc, onView }: SearchHitRowProps) {
  const filename = doc?.original_filename ?? filenameFromSnippet(hit.snippet);
  const title = hit.supplier || filename || hit.invoice_number || "Untitled document";
  const snippet = formatSnippet(hit.snippet, filename);
  const showInvoicePill = Boolean(hit.invoice_number) && hit.invoice_number !== title;

  return (
    <li className="flex flex-col gap-2 px-4 py-3 transition-colors hover:bg-canvas/40 sm:flex-row sm:items-start sm:justify-between sm:gap-4">
      <div className="flex min-w-0 flex-1 items-start gap-2.5">
        <span className="mt-0.5">
          <ResultIcon kind={doc?.file_kind} />
        </span>
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="truncate text-xs font-semibold text-ink">{title}</span>
            {showInvoicePill && (
              <span className="rounded-md border border-border-solid bg-canvas px-1.5 py-0.5 font-mono text-[10px] text-ink-muted">
                {hit.invoice_number}
              </span>
            )}
            {hit.document_type && (
              <span className="rounded-md bg-canvas px-1.5 py-0.5 text-[10px] capitalize text-ink-muted">
                {hit.document_type.replaceAll("_", " ")}
              </span>
            )}
            {hit.invoice_date && (
              <span className="text-[10px] text-ink-muted tabular-nums">{hit.invoice_date}</span>
            )}
            {hit.page_number !== null && hit.page_number > 0 && (
              <span className="text-[10px] text-ink-muted tabular-nums">p.{hit.page_number}</span>
            )}
          </div>
          {snippet && (
            <p className="line-clamp-2 text-[11px] leading-relaxed text-ink-muted">{snippet}</p>
          )}
        </div>
      </div>

      <div className="flex shrink-0 items-center gap-2.5">
        {hit.total && (
          <span className="text-xs font-semibold text-ink tabular-nums">
            {hit.total} {hit.currency ?? ""}
          </span>
        )}
        <button
          type="button"
          onClick={() => onView(hit.document_id)}
          title="View"
          aria-label={`View ${title}`}
          className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-border-solid bg-surface text-ink hover:border-border-strong"
        >
          <Eye className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </li>
  );
}
