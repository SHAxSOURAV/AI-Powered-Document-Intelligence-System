"use client";

import { ChevronLeft, ChevronRight, RotateCcw, X } from "lucide-react";
import { StatusBadge } from "@/features/auth/status-badge";
import { ExtractionPanel } from "@/features/extraction/extraction-panel";
import { ValidationPanel } from "@/features/validation/validation-panel";
import { SheetRowsTable } from "./sheet-rows-table";
import type { DocumentItem, DocumentPagesResponse } from "./types";

interface PageInspectorProps {
  doc: DocumentItem;
  data: DocumentPagesResponse | null;
  loading: boolean;
  getToken: () => Promise<string | null>;
  refreshSession: () => Promise<string | null>;
  onClose: () => void;
  onRetryPage: (pageNumber: number) => void;
  onChangePage: (page: number) => void;
}

function makeKeyedRows(table: string[][], prefix: string) {
  const rowCounts = new Map<string, number>();
  return table.slice(0, 50).map((row, rowPos) => {
    const rawRowKey = row.join("\u001f");
    const rowSeen = (rowCounts.get(rawRowKey) ?? 0) + 1;
    rowCounts.set(rawRowKey, rowSeen);
    const cellCounts = new Map<string, number>();
    const rowKey = `${prefix}-r-${rawRowKey}-${rowSeen}`;
    const cells = row.map((value) => {
      const cellSeen = (cellCounts.get(value) ?? 0) + 1;
      cellCounts.set(value, cellSeen);
      return { key: `${rowKey}-c-${value}-${cellSeen}`, value };
    });
    return { key: rowKey, isHeader: rowPos === 0, cells };
  });
}

function makeKeyedTables(tables: string[][][], pageId: string) {
  const tableCounts = new Map<string, number>();
  return tables.map((table) => {
    const signature = table
      .slice(0, 3)
      .map((row) => row.join("\u001f"))
      .join("\u001e");
    const tableSeen = (tableCounts.get(signature) ?? 0) + 1;
    tableCounts.set(signature, tableSeen);
    const tableKey = `${pageId}-t-${signature}-${tableSeen}`;
    return { key: tableKey, rows: makeKeyedRows(table, tableKey) };
  });
}

export function PageInspector({
  doc,
  data,
  loading,
  getToken,
  refreshSession,
  onClose,
  onRetryPage,
  onChangePage,
}: PageInspectorProps) {
  const currentPage = data?.page ?? 1;
  const hasPrev = currentPage > 1;
  const hasNext = Boolean(data?.has_more);

  return (
    <section className="data-surface overflow-hidden rounded-2xl">
      <div className="flex items-center justify-between gap-3 border-b border-border-solid px-5 py-3.5">
        <div className="min-w-0">
          <h2 className="truncate text-sm font-semibold text-ink">{doc.original_filename}</h2>
          <p className="font-mono text-[11px] text-ink-muted tabular-nums">{doc.document_id}</p>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close inspector"
          className="rounded-lg p-1.5 text-ink-muted hover:bg-canvas hover:text-ink"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <div className="max-h-[520px] space-y-4 overflow-y-auto p-5 text-xs">
        {loading && <p className="text-ink-muted">Loading extracted output...</p>}

        {!loading && data && data.pages.length === 0 && data.sheets.length === 0 && (
          <p className="text-ink-muted">No pages extracted yet.</p>
        )}

        {!loading &&
          data?.pages.map((page) => (
            <article key={page._id} className="space-y-3 rounded-xl border border-border-solid p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold text-ink tabular-nums">
                    Page {page.page_number}
                  </span>
                  <StatusBadge
                    variant={
                      page.status === "completed"
                        ? "verified"
                        : page.status === "failed"
                          ? "danger"
                          : "warning"
                    }
                    label={page.routing_decision}
                  />
                  <span className="text-ink-muted tabular-nums">{page.processing_ms} ms</span>
                  {page.ocr_confidence !== null && (
                    <span className="text-ink-muted tabular-nums">
                      OCR {(page.ocr_confidence * 100).toFixed(1)}%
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
                <StatusBadge
                  variant={sheet.status === "completed" ? "verified" : "warning"}
                  label={sheet.status}
                />
                <span className="text-ink-muted tabular-nums">{sheet.row_count} rows</span>
                <span className="text-ink-muted tabular-nums">{sheet.processing_ms} ms</span>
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
        getToken={getToken}
        refreshSession={refreshSession}
      />

      <ValidationPanel
        documentId={doc.document_id}
        getToken={getToken}
        refreshSession={refreshSession}
      />

      {data && data.total_pages_stored > data.page_size && (
        <div className="flex items-center justify-between border-t border-border-solid px-5 py-3 text-xs">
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
  );
}
