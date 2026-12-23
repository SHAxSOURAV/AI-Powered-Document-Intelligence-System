"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";

interface DocumentsPaginationProps {
  page: number;
  pageSize: number;
  total: number;
  totalPages: number;
  hasPrev: boolean;
  hasMore: boolean;
  loading: boolean;
  onPageChange: (nextPage: number) => void;
  onPageSizeChange: (nextSize: number) => void;
}

const PAGE_SIZE_OPTIONS = [5, 10, 20];

function buildPageNumbers(current: number, totalPages: number): number[] {
  const start = Math.max(1, current - 2);
  const end = Math.min(totalPages, start + 4);
  const adjustedStart = Math.max(1, end - 4);
  const pages: number[] = [];
  for (let p = adjustedStart; p <= end; p += 1) {
    pages.push(p);
  }
  return pages;
}

export function DocumentsPagination({
  page,
  pageSize,
  total,
  totalPages,
  hasPrev,
  hasMore,
  loading,
  onPageChange,
  onPageSizeChange,
}: DocumentsPaginationProps) {
  if (total === 0) return null;

  const startItem = (page - 1) * pageSize + 1;
  const endItem = Math.min(total, page * pageSize);
  const pages = buildPageNumbers(page, totalPages);

  return (
    <div className="flex flex-col items-center justify-between gap-2.5 border-t border-border-solid bg-canvas/40 px-4 py-2.5 text-xs sm:flex-row">
      <div className="flex items-center gap-3 text-ink-muted tabular-nums">
        <span>
          {startItem}-{endItem} of {total}
        </span>
        <label className="inline-flex items-center gap-1.5">
          <span>Rows</span>
          <select
            value={pageSize}
            aria-label="Rows per page"
            disabled={loading}
            onChange={(e) => onPageSizeChange(Number(e.target.value))}
            className="rounded-lg border border-border-solid bg-surface px-2 py-1 text-[11px] text-ink focus:border-accent focus:outline-none disabled:opacity-50"
          >
            {PAGE_SIZE_OPTIONS.map((size) => (
              <option key={size} value={size}>
                {size}
              </option>
            ))}
          </select>
        </label>
      </div>

      <nav className="flex items-center gap-1" aria-label="History pagination">
        <button
          type="button"
          disabled={!hasPrev || loading}
          onClick={() => onPageChange(page - 1)}
          aria-label="Previous page"
          className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-border-solid bg-surface text-ink hover:border-border-strong disabled:opacity-45"
        >
          <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
        </button>

        {pages.map((p) => (
          <button
            key={p}
            type="button"
            disabled={loading}
            aria-current={p === page ? "page" : undefined}
            onClick={() => onPageChange(p)}
            className={`inline-flex h-7 min-w-7 items-center justify-center rounded-lg border px-2 text-[11px] font-medium tabular-nums transition-colors disabled:opacity-50 ${
              p === page
                ? "border-accent bg-accent text-surface"
                : "border-border-solid bg-surface text-ink hover:border-border-strong"
            }`}
          >
            {p}
          </button>
        ))}

        <button
          type="button"
          disabled={!hasMore || loading}
          onClick={() => onPageChange(page + 1)}
          aria-label="Next page"
          className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-border-solid bg-surface text-ink hover:border-border-strong disabled:opacity-45"
        >
          <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </nav>
    </div>
  );
}
