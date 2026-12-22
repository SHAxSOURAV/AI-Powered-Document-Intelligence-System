"use client";

import { ExternalLink, Eye, FileSpreadsheet, FileText, ImageIcon, RotateCcw } from "lucide-react";
import { DocumentStatusBadge, formatBytes } from "./kpi-strip";
import type { DocumentItem } from "./types";

interface DocumentsTableProps {
  items: DocumentItem[];
  selectedId: string | null;
  busyId: string | null;
  onInspect: (doc: DocumentItem) => void;
  onDownload: (doc: DocumentItem) => void;
  onRetry: (doc: DocumentItem) => void;
}

function KindIcon({ kind }: { kind: string }) {
  if (kind === "xlsx" || kind === "xls" || kind === "csv") {
    return <FileSpreadsheet className="h-4 w-4 text-accent-teal" aria-hidden="true" />;
  }
  if (kind === "image") {
    return <ImageIcon className="h-4 w-4 text-accent" aria-hidden="true" />;
  }
  return <FileText className="h-4 w-4 text-ink-muted" aria-hidden="true" />;
}

function progressText(doc: DocumentItem): string {
  if (doc.file_kind === "xlsx" || doc.file_kind === "xls" || doc.file_kind === "csv") {
    return doc.total_sheets > 0 ? `${doc.total_sheets} sheets` : "-";
  }
  if (doc.total_pages <= 0) return "-";
  return `${doc.processed_pages}/${doc.total_pages}`;
}

export function DocumentsTable({
  items,
  selectedId,
  busyId,
  onInspect,
  onDownload,
  onRetry,
}: DocumentsTableProps) {
  if (items.length === 0) {
    return (
      <div className="data-surface rounded-2xl px-6 py-10 text-center">
        <p className="text-sm font-medium text-ink">No documents yet</p>
        <p className="mt-1 text-xs text-ink-muted">Upload a file above to start.</p>
      </div>
    );
  }

  return (
    <div className="data-surface overflow-x-auto rounded-2xl">
      <table className="w-full min-w-[640px] border-collapse text-left text-xs">
        <thead className="border-b border-border-solid bg-canvas/60 text-ink-muted">
          <tr>
            <th className="px-4 py-3 font-medium">File</th>
            <th className="px-4 py-3 font-medium">Type</th>
            <th className="px-4 py-3 font-medium">Size</th>
            <th className="px-4 py-3 font-medium">Progress</th>
            <th className="px-4 py-3 font-medium">Status</th>
            <th className="px-4 py-3 text-right font-medium">Actions</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-border-solid">
          {items.map((doc) => {
            const isSelected = selectedId === doc.document_id;
            const isBusy = busyId === doc.document_id;
            const pct =
              doc.total_pages > 0
                ? Math.min(100, Math.round((doc.processed_pages / doc.total_pages) * 100))
                : 0;
            return (
              <tr
                key={doc.document_id}
                className={isSelected ? "bg-accent/5" : "hover:bg-canvas/40"}
              >
                <td className="max-w-[260px] px-4 py-3">
                  <div className="flex items-center gap-2">
                    <KindIcon kind={doc.file_kind} />
                    <span className="truncate font-medium text-ink" title={doc.original_filename}>
                      {doc.original_filename}
                    </span>
                  </div>
                  {doc.error_code && (
                    <span className="mt-0.5 block font-mono text-[11px] text-danger-ink">
                      {doc.error_code}
                    </span>
                  )}
                </td>
                <td className="px-4 py-3 uppercase text-ink-muted">{doc.file_kind}</td>
                <td className="px-4 py-3 text-ink tabular-nums">
                  {formatBytes(doc.file_size_bytes)}
                </td>
                <td className="px-4 py-3">
                  <div className="flex items-center gap-2">
                    <span className="w-16 text-ink tabular-nums">{progressText(doc)}</span>
                    {doc.total_pages > 0 && (
                      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-border-solid">
                        <div
                          className="h-full rounded-full bg-accent transition-all"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    )}
                  </div>
                </td>
                <td className="px-4 py-3">
                  <DocumentStatusBadge status={doc.status} />
                </td>
                <td className="px-4 py-3">
                  <div className="flex items-center justify-end gap-1.5">
                    <button
                      type="button"
                      onClick={() => onInspect(doc)}
                      className="inline-flex items-center gap-1 rounded-lg border border-border-solid bg-surface px-2.5 py-1 text-ink hover:border-border-strong"
                    >
                      <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>View</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => onDownload(doc)}
                      disabled={isBusy}
                      className="inline-flex items-center gap-1 rounded-lg border border-border-solid bg-surface px-2.5 py-1 text-ink hover:border-border-strong disabled:opacity-50"
                    >
                      <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Open</span>
                    </button>
                    {(doc.status === "failed" || doc.status === "partial_failure") && (
                      <button
                        type="button"
                        onClick={() => onRetry(doc)}
                        disabled={isBusy}
                        className="inline-flex items-center gap-1 rounded-lg border border-accent/30 bg-accent/10 px-2.5 py-1 font-medium text-accent hover:bg-accent/15 disabled:opacity-50"
                      >
                        <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                        <span>Retry</span>
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
