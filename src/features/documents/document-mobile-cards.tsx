"use client";

import {
  DocumentRowActions,
  DocumentStatusIcon,
  KindIcon,
  progressText,
} from "./document-row-cells";
import { formatBytes } from "./kpi-strip";
import type { DocumentItem } from "./types";

interface DocumentMobileCardsProps {
  items: DocumentItem[];
  selectedId?: string | null;
  busyId: string | null;
  onInspect: (doc: DocumentItem) => void;
  onDownload: (doc: DocumentItem) => void;
  onRetry: (doc: DocumentItem) => void;
}

export function DocumentMobileCards({
  items,
  selectedId = null,
  busyId,
  onInspect,
  onDownload,
  onRetry,
}: DocumentMobileCardsProps) {
  return (
    <ul className="divide-y divide-border-solid md:hidden">
      {items.map((doc) => {
        const isSelected = selectedId === doc.document_id;
        const pct =
          doc.total_pages > 0
            ? Math.min(100, Math.round((doc.processed_pages / doc.total_pages) * 100))
            : 0;
        return (
          <li
            key={doc.document_id}
            className={`space-y-2.5 p-3.5 text-xs ${isSelected ? "bg-accent/5" : ""}`}
          >
            <div className="flex items-start justify-between gap-2.5">
              <div className="flex min-w-0 flex-1 items-start gap-2">
                <span className="mt-0.5 shrink-0">
                  <KindIcon kind={doc.file_kind} />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium text-ink" title={doc.original_filename}>
                    {doc.original_filename}
                  </p>
                  <p className="mt-0.5 text-[11px] uppercase text-ink-muted tabular-nums">
                    {doc.file_kind} · {formatBytes(doc.file_size_bytes)}
                  </p>
                  {doc.error_code && (
                    <span className="mt-0.5 block font-mono text-[11px] text-danger-ink">
                      {doc.error_code}
                    </span>
                  )}
                </div>
              </div>
              <DocumentStatusIcon status={doc.status} reviewStatus={doc.review_status} />
            </div>

            <div className="flex items-center justify-between gap-3">
              <div className="flex min-w-0 flex-1 items-center gap-2">
                <span className="shrink-0 text-[11px] text-ink-muted tabular-nums">
                  {progressText(doc)}
                </span>
                {doc.total_pages > 0 && (
                  <div className="h-1.5 w-full max-w-[110px] overflow-hidden rounded-full bg-border-solid">
                    <div
                      className="h-full rounded-full bg-accent transition-all"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                )}
              </div>
              <DocumentRowActions
                doc={doc}
                isBusy={busyId === doc.document_id}
                onInspect={onInspect}
                onDownload={onDownload}
                onRetry={onRetry}
              />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
