"use client";

import { ChevronLeft, ChevronRight, RotateCcw, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import { ExtractionPanel } from "@/features/extraction/extraction-panel";
import { ValidationPanel } from "@/features/validation/validation-panel";
import { GlassCard } from "@/vendor/liquid-glass";
import { formatBytes } from "./kpi-strip";
import { formatSourceLabel, makeKeyedTables } from "./page-inspector-helpers";
import { SheetRowsTable } from "./sheet-rows-table";
import type { DocumentItem, DocumentPagesResponse } from "./types";

interface PageInspectorProps {
  doc: DocumentItem;
  data: DocumentPagesResponse | null;
  loading: boolean;
  extractionSignal: number;
  getToken: () => Promise<string | null>;
  refreshSession: () => Promise<string | null>;
  onClose: () => void;
  onRetryPage: (pageNumber: number) => void;
  onChangePage: (page: number) => void;
}

export function PageInspector({
  doc,
  data,
  loading,
  extractionSignal,
  getToken,
  refreshSession,
  onClose,
  onRetryPage,
  onChangePage,
}: PageInspectorProps) {
  const [validationSignal, setValidationSignal] = useState(0);
  const bumpValidation = useCallback(() => setValidationSignal((n) => n + 1), []);
  const currentPage = data?.page ?? 1;
  const hasPrev = currentPage > 1;
  const hasNext = Boolean(data?.has_more);
  const isSheet = doc.file_kind === "xlsx" || doc.file_kind === "xls" || doc.file_kind === "csv";
  const unitLabel = isSheet
    ? `${doc.total_sheets} sheet${doc.total_sheets === 1 ? "" : "s"}`
    : `${doc.total_pages} page${doc.total_pages === 1 ? "" : "s"}`;

  useEffect(() => {
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKey);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", handleKey);
    };
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/30 p-0 backdrop-blur-xs sm:p-6"
      role="dialog"
      aria-modal="true"
      aria-labelledby="page-inspector-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") onClose();
      }}
    >
      <section className="data-surface flex h-dvh w-full max-w-4xl flex-col overflow-hidden rounded-none shadow-xl sm:h-auto sm:max-h-[90vh] sm:rounded-2xl">
        <GlassCard
          blur={5}
          tint={0.86}
          optics={{ borderColor: "#0f172a", borderAlpha: 0.08, borderWidth: 1, bendDepth: 0.35 }}
          className="relative flex shrink-0 items-center justify-between gap-3 rounded-none border-x-0 border-t-0 border-b border-border-solid px-5 py-3.5"
        >
          <div className="min-w-0">
            <h2 id="page-inspector-title" className="truncate text-sm font-semibold text-ink">
              {doc.original_filename}
            </h2>
            <p className="text-[11px] text-ink-muted tabular-nums">
              {doc.file_kind.toUpperCase()}, {formatBytes(doc.file_size_bytes)}, {unitLabel}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            title="Close"
            aria-label="Close inspector"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border-solid bg-surface text-ink-muted hover:border-border-strong hover:text-ink"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </GlassCard>

        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="space-y-4 p-5 text-xs">
            {loading && <p className="text-ink-muted">Loading extracted output...</p>}

            {!loading && data && data.pages.length === 0 && data.sheets.length === 0 && (
              <p className="text-ink-muted">No pages extracted yet.</p>
            )}

            {!loading &&
              data?.pages.map((page) => (
                <article
                  key={page._id}
                  className="space-y-3 rounded-xl border border-border-solid p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-ink tabular-nums">
                        Page {page.page_number}
                      </span>
                      {page.status === "failed" ? (
                        <StatusBadge variant="danger" label="Failed" />
                      ) : (
                        <span className="rounded-md border border-border-solid bg-canvas px-1.5 py-0.5 text-[10px] font-medium text-ink-muted">
                          {formatSourceLabel(page.routing_decision)}
                        </span>
                      )}
                      {page.ocr_confidence !== null && (
                        <span className="text-[11px] text-ink-muted tabular-nums">
                          OCR {(page.ocr_confidence * 100).toFixed(0)}%
                        </span>
                      )}
                    </div>
                    {page.status === "failed" && (
                      <button
                        type="button"
                        onClick={() => onRetryPage(page.page_number)}
                        className="inline-flex items-center gap-1 rounded-lg border border-accent/30 bg-accent/10 px-2.5 py-1 font-medium text-accent hover:bg-accent/15"
                      >
                        <RotateCcw className="h-3 w-3" aria-hidden="true" />
                        <span>Retry</span>
                      </button>
                    )}
                  </div>

                  {page.error_code && (
                    <p className="font-mono text-danger-ink">
                      {page.error_code}: {page.error_message}
                    </p>
                  )}

                  {page.text && (
                    <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-lg bg-canvas p-3 font-mono text-[11px] leading-relaxed text-ink">
                      {page.text}
                    </pre>
                  )}

                  {page.tables.length > 0 && (
                    <div className="space-y-2">
                      {makeKeyedTables(page.tables, page._id).map((table) => (
                        <div
                          key={table.key}
                          className="overflow-x-auto rounded-lg border border-border-solid bg-surface"
                        >
                          <table className="w-full border-collapse text-left text-[11px]">
                            <tbody>
                              {table.rows.map((row) => (
                                <tr
                                  key={row.key}
                                  className={
                                    row.isHeader
                                      ? "border-b border-border-solid bg-canvas/70 font-semibold text-ink"
                                      : "border-b border-border-solid last:border-b-0 text-ink"
                                  }
                                >
                                  {row.cells.map((cell) => (
                                    <td key={cell.key} className="px-2.5 py-1.5 tabular-nums">
                                      {cell.value}
                                    </td>
                                  ))}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      ))}
                    </div>
                  )}
                </article>
              ))}

            {!loading &&
              data?.sheets.map((sheet) => (
                <article
                  key={sheet._id}
                  className="space-y-2 rounded-xl border border-border-solid p-4"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-ink">{sheet.sheet_name}</span>
                    {sheet.status === "completed" ? (
                      <span className="rounded-md border border-border-solid bg-canvas px-1.5 py-0.5 text-[10px] font-medium text-ink-muted">
                        Parsed
                      </span>
                    ) : (
                      <StatusBadge variant="warning" label={sheet.status.replaceAll("_", " ")} />
                    )}
                    <span className="text-[11px] text-ink-muted tabular-nums">
                      {sheet.row_count} rows
                    </span>
                  </div>
                  {sheet.columns.length > 0 && (
                    <p className="text-ink-muted">Columns: {sheet.columns.join(", ")}</p>
                  )}
                  {sheet.warnings.length > 0 && (
                    <p className="font-mono text-warning-ink">
                      Warnings: {sheet.warnings.map((w) => String(w.code ?? "WARN")).join(", ")}
                    </p>
                  )}
                  {sheet.row_count > 0 && (
                    <SheetRowsTable
                      documentId={doc.document_id}
                      sheetIndex={sheet.sheet_index}
                      columns={sheet.columns}
                      rowCount={sheet.row_count}
                      getToken={getToken}
                      refreshSession={refreshSession}
                    />
                  )}
                </article>
              ))}
          </div>

          <ExtractionPanel
            documentId={doc.document_id}
            fileKind={doc.file_kind}
            extractionSignal={extractionSignal}
            getToken={getToken}
            refreshSession={refreshSession}
            onExtractionUpdated={bumpValidation}
          />

          <ValidationPanel
            documentId={doc.document_id}
            refreshSignal={validationSignal}
            getToken={getToken}
            refreshSession={refreshSession}
          />
        </div>

        {data && data.total_pages_stored > data.page_size && (
          <div className="flex shrink-0 items-center justify-between border-t border-border-solid px-5 py-3 text-xs">
            <span className="text-ink-muted tabular-nums">
              Batch {currentPage} ({data.total_pages_stored} pages)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={!hasPrev || loading}
                onClick={() => onChangePage(currentPage - 1)}
                className="inline-flex items-center gap-1 rounded-lg border border-border-solid bg-surface px-2.5 py-1 text-ink hover:border-border-strong disabled:opacity-50"
              >
                <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Prev</span>
              </button>
              <button
                type="button"
                disabled={!hasNext || loading}
                onClick={() => onChangePage(currentPage + 1)}
                className="inline-flex items-center gap-1 rounded-lg border border-border-solid bg-surface px-2.5 py-1 text-ink hover:border-border-strong disabled:opacity-50"
              >
                <span>Next</span>
                <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
