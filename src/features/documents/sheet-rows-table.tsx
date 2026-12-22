"use client";

import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp } from "lucide-react";
import { useCallback, useState } from "react";
import { AuthApiError } from "@/features/auth/types";
import { fetchSheetRows } from "./api";
import type { SheetRowsResponse } from "./types";

interface SheetRowsTableProps {
  documentId: string;
  sheetIndex: number;
  columns: string[];
  rowCount: number;
  getToken: () => Promise<string | null>;
  refreshSession: () => Promise<string | null>;
}

const PAGE_SIZE = 25;

export function SheetRowsTable({
  documentId,
  sheetIndex,
  columns,
  rowCount,
  getToken,
  refreshSession,
}: SheetRowsTableProps) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<SheetRowsResponse | null>(null);

  const loadPage = useCallback(
    async (page: number) => {
      const token = await getToken();
      if (!token) return;
      setLoading(true);
      setError(null);
      try {
        const res = await fetchSheetRows(token, documentId, sheetIndex, page, PAGE_SIZE);
        setData(res);
      } catch (err) {
        if (err instanceof AuthApiError && err.status === 401) {
          const fresh = await refreshSession();
          if (fresh) {
            try {
              const res = await fetchSheetRows(fresh, documentId, sheetIndex, page, PAGE_SIZE);
              setData(res);
              return;
            } catch (retryErr) {
              setError(retryErr instanceof Error ? retryErr.message : "Failed to load rows.");
              return;
            }
          }
        }
        setError(err instanceof Error ? err.message : "Failed to load rows.");
      } finally {
        setLoading(false);
      }
    },
    [documentId, sheetIndex, getToken, refreshSession],
  );

  const handleToggle = () => {
    const next = !open;
    setOpen(next);
    if (next && !data && !loading) {
      void loadPage(1);
    }
  };

  const displayCols = data?.columns.length ? data.columns : columns;
  const currentPage = data?.page ?? 1;

  return (
    <div className="space-y-2 pt-1">
      <button
        type="button"
        onClick={handleToggle}
        className="inline-flex items-center gap-1 rounded-lg border border-border-solid bg-surface px-2.5 py-1 text-[11px] font-medium text-ink hover:border-border-strong"
      >
        {open ? (
          <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
        ) : (
          <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
        )}
        <span>{open ? "Hide rows" : `View rows (${rowCount})`}</span>
      </button>

      {open && loading && <p className="text-[11px] text-ink-muted">Loading rows...</p>}
      {open && error && <p className="text-[11px] text-danger-ink">{error}</p>}

      {open && !loading && data && (
        <div className="space-y-2">
          <div className="overflow-x-auto rounded-lg border border-border-solid bg-surface">
            <table className="w-full border-collapse text-left text-[11px]">
              <thead>
                <tr className="border-b border-border-solid bg-canvas/70 font-semibold text-ink">
                  <th className="px-2.5 py-1.5 tabular-nums">#</th>
                  {displayCols.map((col) => (
                    <th key={`${sheetIndex}-col-${col}`} className="px-2.5 py-1.5">
                      {col}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.rows.map((row) => (
                  <tr
                    key={`${sheetIndex}-row-${row.row_number}`}
                    className="border-b border-border-solid text-ink last:border-b-0"
                  >
                    <td className="px-2.5 py-1.5 text-ink-muted tabular-nums">{row.row_number}</td>
                    {displayCols.map((col) => (
                      <td
                        key={`${sheetIndex}-r-${row.row_number}-c-${col}`}
                        className="px-2.5 py-1.5 tabular-nums"
                      >
                        {row.data[col] ?? ""}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {data.total_rows > data.page_size && (
            <div className="flex items-center justify-between text-[11px]">
              <span className="text-ink-muted tabular-nums">
                Page {currentPage} ({data.total_rows} rows)
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={currentPage <= 1 || loading}
                  onClick={() => void loadPage(currentPage - 1)}
                  className="inline-flex items-center gap-1 rounded-lg border border-border-solid bg-surface px-2 py-1 text-ink hover:border-border-strong disabled:opacity-50"
                >
                  <ChevronLeft className="h-3 w-3" aria-hidden="true" />
                  <span>Prev</span>
                </button>
                <button
                  type="button"
                  disabled={!data.has_more || loading}
                  onClick={() => void loadPage(currentPage + 1)}
                  className="inline-flex items-center gap-1 rounded-lg border border-border-solid bg-surface px-2 py-1 text-ink hover:border-border-strong disabled:opacity-50"
                >
                  <span>Next</span>
                  <ChevronRight className="h-3 w-3" aria-hidden="true" />
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
