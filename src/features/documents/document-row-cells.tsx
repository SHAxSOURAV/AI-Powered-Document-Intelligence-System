"use client";

import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Clock,
  ExternalLink,
  Eye,
  FileSpreadsheet,
  FileText,
  ImageIcon,
  Loader2,
  RotateCcw,
} from "lucide-react";
import type { DocumentItem } from "./types";

export function KindIcon({ kind }: { kind: string }) {
  if (kind === "xlsx" || kind === "xls" || kind === "csv") {
    return <FileSpreadsheet className="h-4 w-4 shrink-0 text-ink-muted" aria-hidden="true" />;
  }
  if (kind === "image") {
    return <ImageIcon className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />;
  }
  return <FileText className="h-4 w-4 shrink-0 text-ink-muted" aria-hidden="true" />;
}

export function DocumentStatusIcon({
  status,
  reviewStatus,
}: {
  status: string;
  reviewStatus?: string | null;
}) {
  if (status === "completed" && reviewStatus === "needs_review") {
    return (
      <span
        role="img"
        title="Needs review"
        aria-label="Needs review"
        className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-warning/35 bg-warning/15 text-warning-ink"
      >
        <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
      </span>
    );
  }
  if (status === "completed") {
    return (
      <span
        role="img"
        title="Done"
        aria-label="Done"
        className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-success/30 bg-success/15 text-success-ink"
      >
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
      </span>
    );
  }
  if (status === "partial_failure") {
    return (
      <span
        role="img"
        title="Partial"
        aria-label="Partial"
        className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-warning/35 bg-warning/15 text-warning-ink"
      >
        <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
      </span>
    );
  }
  if (status === "failed") {
    return (
      <span
        role="img"
        title="Failed"
        aria-label="Failed"
        className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-danger/30 bg-danger/12 text-danger-ink"
      >
        <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />
      </span>
    );
  }
  if (status === "processing") {
    return (
      <span
        role="img"
        title="Running"
        aria-label="Running"
        className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-accent/30 bg-accent/10 text-accent"
      >
        <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
      </span>
    );
  }
  return (
    <span
      role="img"
      title="Queued"
      aria-label="Queued"
      className="inline-flex h-7 w-7 items-center justify-center rounded-full border border-warning/35 bg-warning/15 text-warning-ink"
    >
      <Clock className="h-3.5 w-3.5" aria-hidden="true" />
    </span>
  );
}

export function progressText(doc: DocumentItem): string {
  if (doc.file_kind === "xlsx" || doc.file_kind === "xls" || doc.file_kind === "csv") {
    return doc.total_sheets > 0 ? `${doc.total_sheets} sheets` : "-";
  }
  if (doc.total_pages <= 0) return "-";
  return `${doc.processed_pages}/${doc.total_pages}`;
}

export function DocumentRowActions({
  doc,
  isBusy,
  onInspect,
  onDownload,
  onRetry,
}: {
  doc: DocumentItem;
  isBusy: boolean;
  onInspect: (doc: DocumentItem) => void;
  onDownload: (doc: DocumentItem) => void;
  onRetry: (doc: DocumentItem) => void;
}) {
  return (
    <div className="flex items-center justify-end gap-1.5">
      <button
        type="button"
        onClick={() => onInspect(doc)}
        title="View"
        aria-label={`View ${doc.original_filename}`}
        className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-border-solid bg-surface text-ink hover:border-border-strong"
      >
        <Eye className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      <button
        type="button"
        onClick={() => onDownload(doc)}
        disabled={isBusy}
        title="Open"
        aria-label={`Open ${doc.original_filename}`}
        className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-border-solid bg-surface text-ink hover:border-border-strong disabled:opacity-50"
      >
        <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
      </button>
      {(doc.status === "failed" || doc.status === "partial_failure") && (
        <button
          type="button"
          onClick={() => onRetry(doc)}
          disabled={isBusy}
          title="Retry"
          aria-label={`Retry ${doc.original_filename}`}
          className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-accent/30 bg-accent/10 text-accent hover:bg-accent/15 disabled:opacity-50"
        >
          <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
