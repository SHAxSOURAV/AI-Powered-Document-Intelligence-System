"use client";

import { StatusBadge } from "@/features/auth/status-badge";
import { DocumentMobileCards } from "./document-mobile-cards";
import {
  DocumentRowActions,
  DocumentStatusIcon,
  KindIcon,
  progressText,
} from "./document-row-cells";
import { formatBytes } from "./kpi-strip";
import type { DocumentItem, RejectedDocument } from "./types";

interface RecentUploadsTableProps {
  uploadedDocs: DocumentItem[];
  rejected: RejectedDocument[];
  busyId: string | null;
  onClear: () => void;
  onInspect: (doc: DocumentItem) => void;
  onDownload: (doc: DocumentItem) => void;
  onRetry: (doc: DocumentItem) => void;
}

export function RecentUploadsTable({
  uploadedDocs,
  rejected,
  busyId,
  onClear,
  onInspect,
  onDownload,
  onRetry,
}: RecentUploadsTableProps) {
  if (uploadedDocs.length === 0 && rejected.length === 0) {
    return null;
  }

  return (
    <section aria-label="Uploaded files" className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs font-semibold uppercase tracking-wide text-ink-muted">
          Recent uploads ({uploadedDocs.length})
        </p>
        <button
          type="button"
          onClick={onClear}
          className="text-xs font-medium text-ink-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        >
          Clear list
        </button>
      </div>

      <div className="data-surface overflow-hidden rounded-2xl">
        {uploadedDocs.length > 0 && (
          <>
            <DocumentMobileCards
              items={uploadedDocs}
              busyId={busyId}
              onInspect={onInspect}
              onDownload={onDownload}
              onRetry={onRetry}
            />
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full min-w-[600px] border-collapse text-left text-xs">
                <tbody className="divide-y divide-border-solid">
                  {uploadedDocs.map((doc) => {
                    const pct =
                      doc.total_pages > 0
                        ? Math.min(100, Math.round((doc.processed_pages / doc.total_pages) * 100))
                        : 0;
                    return (
                      <tr key={doc.document_id} className="hover:bg-canvas/40">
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
                          <DocumentStatusIcon
                            status={doc.status}
                            reviewStatus={doc.review_status}
                          />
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
          </>
        )}

        {rejected.length > 0 && (
          <div className="space-y-1.5 border-t border-border-solid px-4 py-3 text-xs">
            <StatusBadge variant="danger" label={`${rejected.length} rejected`} />
            <ul className="space-y-1 text-danger-ink">
              {rejected.map((rej) => (
                <li key={`${rej.original_filename}-${rej.error_code}`}>
                  <span className="font-medium">{rej.original_filename}</span>:{" "}
                  <span className="font-mono">{rej.error_code}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}
