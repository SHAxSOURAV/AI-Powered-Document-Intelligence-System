"use client";

import {
  DocumentRowActions,
  DocumentStatusIcon,
  KindIcon,
  progressText,
} from "./document-row-cells";
import { formatBytes } from "./kpi-strip";
import type { DocumentItem } from "./types";

interface DocumentsTableProps {
  items: DocumentItem[];
  selectedId: string | null;
  busyId: string | null;
  onInspect: (doc: DocumentItem) => void;
  onDownload: (doc: DocumentItem) => void;
  onRetry: (doc: DocumentItem) => void;
}

export function DocumentsTable({
  items,
  selectedId,
  busyId,
  onInspect,
  onDownload,
  onRetry,
}: DocumentsTableProps) {
  return (
    <section aria-label="History" className="space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-ink-muted">History</h2>
        <span className="text-xs text-ink-muted tabular-nums">{items.length} files</span>
      </div>

      {items.length === 0 ? (
        <div className="data-surface rounded-2xl px-6 py-10 text-center">
          <p className="text-sm font-medium text-ink">No documents yet</p>
          <p className="mt-1 text-xs text-ink-muted">Upload a file above to start.</p>
        </div>
      ) : (
        <div className="data-surface overflow-x-auto rounded-2xl">
          <table className="w-full min-w-[600px] border-collapse text-left text-xs">
            <thead className="border-b border-border-solid bg-canvas/60 text-ink-muted">
              <tr>
                <th className="px-4 py-3 font-medium">File</th>
                <th className="px-4 py-3 font-medium">Type</th>
                <th className="px-4 py-3 font-medium">Size</th>
                <th className="px-4 py-3 font-medium">Progress</th>
                <th className="px-4 py-3 text-center font-medium">Status</th>
                <th className="px-4 py-3 text-right font-medium">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-solid">
              {items.map((doc) => {
                const isSelected = selectedId === doc.document_id;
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
                        <span
                          className="truncate font-medium text-ink"
                          title={doc.original_filename}
                        >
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
                    <td className="px-4 py-3 text-center">
                      <DocumentStatusIcon status={doc.status} reviewStatus={doc.review_status} />
                    </td>
                    <td className="px-4 py-3">
                      <DocumentRowActions
                        doc={doc}
                        isBusy={busyId === doc.document_id}
                        onInspect={onInspect}
                        onDownload={onDownload}
                        onRetry={onRetry}
                      />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
