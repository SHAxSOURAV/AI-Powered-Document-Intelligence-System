"use client";

import type { ReactNode } from "react";
import { DocumentMobileCards } from "./document-mobile-cards";
import {
  DocumentRowActions,
  DocumentStatusIcon,
  KindIcon,
  progressText,
} from "./document-row-cells";
import { DocumentsPagination } from "./documents-pagination";
import { formatBytes } from "./kpi-strip";
import type { DocumentItem } from "./types";

interface DocumentsTableProps {
  items: DocumentItem[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
  hasPrev: boolean;
  hasMore: boolean;
  loadingPage: boolean;
  selectedId: string | null;
  busyId: string | null;
  searchToolbar?: ReactNode;
  searchResults?: ReactNode;
  searchCountLabel?: string | null;
  onPageChange: (nextPage: number) => void;
  onPageSizeChange: (nextSize: number) => void;
  onInspect: (doc: DocumentItem) => void;
  onDownload: (doc: DocumentItem) => void;
  onRetry: (doc: DocumentItem) => void;
}

export function DocumentsTable({
  items,
  total,
  page,
  pageSize,
  totalPages,
  hasPrev,
  hasMore,
  loadingPage,
  selectedId,
  busyId,
  searchToolbar,
  searchResults,
  searchCountLabel,
  onPageChange,
  onPageSizeChange,
  onInspect,
  onDownload,
  onRetry,
}: DocumentsTableProps) {
  const showEmpty = !searchResults && items.length === 0 && total === 0;

  return (
    <section aria-label="History" className="space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-ink-muted">History</h2>
        <span className="text-xs text-ink-muted tabular-nums">
          {searchCountLabel ?? `${total} files`}
        </span>
      </div>

      <div className="data-surface overflow-hidden rounded-2xl">
        {searchToolbar}

        {searchResults ? (
          searchResults
        ) : showEmpty ? (
          <div className="px-6 py-10 text-center">
            <p className="text-sm font-medium text-ink">No documents yet</p>
            <p className="mt-1 text-xs text-ink-muted">Upload a file above to start.</p>
          </div>
        ) : (
          <>
            <DocumentMobileCards
              items={items}
              selectedId={selectedId}
              busyId={busyId}
              onInspect={onInspect}
              onDownload={onDownload}
              onRetry={onRetry}
            />
            <div className="hidden overflow-x-auto md:block">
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
            <DocumentsPagination
              page={page}
              pageSize={pageSize}
              total={total}
              totalPages={totalPages}
              hasPrev={hasPrev}
              hasMore={hasMore}
              loading={loadingPage}
              onPageChange={onPageChange}
              onPageSizeChange={onPageSizeChange}
            />
          </>
        )}
      </div>
    </section>
  );
}
