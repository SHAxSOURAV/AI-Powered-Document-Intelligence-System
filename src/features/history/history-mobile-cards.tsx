"use client";

import { ArrowRight, RotateCcw } from "lucide-react";
import { StatusBadge } from "@/features/auth/status-badge";
import { formatFieldLabel } from "@/features/validation/validation-labels";
import type { HistoryJobItem, HistoryRevisionItem, HistoryVerificationItem } from "./types";

interface BadgeInfo {
  variant: "verified" | "warning" | "danger";
  label: string;
}

export function VerificationsMobileCards({
  items,
  modeLabels,
  formatDateTime,
  getBadge,
}: {
  items: HistoryVerificationItem[];
  modeLabels: Record<string, string>;
  formatDateTime: (raw: string | null) => string;
  getBadge: (item: HistoryVerificationItem) => BadgeInfo;
}) {
  return (
    <ul className="divide-y divide-border-solid md:hidden">
      {items.map((item) => {
        const badge = getBadge(item);
        return (
          <li key={item.verification_id} className="space-y-2 p-3.5 text-xs">
            <div className="flex flex-wrap items-center gap-1.5 text-ink">
              <span className="max-w-full truncate font-medium" title={item.source_filename}>
                {item.source_filename}
              </span>
              <ArrowRight className="h-3 w-3 shrink-0 text-ink-muted" aria-hidden="true" />
              <span className="max-w-full truncate font-medium" title={item.target_filename}>
                {item.target_filename}
              </span>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-ink-muted tabular-nums">
                <span>{modeLabels[item.mode] ?? item.mode}</span>
                <span>·</span>
                <span className="font-medium text-ink">
                  {(Number(item.match_score) * 100).toFixed(0)}%
                </span>
                <span>·</span>
                <span>{formatDateTime(item.created_at)}</span>
              </div>
              <StatusBadge variant={badge.variant} label={badge.label} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function RevisionsMobileCards({
  items,
  formatDateTime,
}: {
  items: HistoryRevisionItem[];
  formatDateTime: (raw: string | null) => string;
}) {
  return (
    <ul className="divide-y divide-border-solid md:hidden">
      {items.map((rev) => (
        <li key={rev.revision_id} className="space-y-1.5 p-3.5 text-xs">
          <div className="flex items-start justify-between gap-2">
            <span className="min-w-0 truncate font-medium text-ink">{rev.document_filename}</span>
            <span className="shrink-0 text-[11px] text-ink-muted tabular-nums">
              {formatDateTime(rev.created_at)}
            </span>
          </div>
          <p className="text-[11px] text-ink-muted">
            {formatFieldLabel(rev.field_path)}:{" "}
            <span className="tabular-nums">{rev.old_value ?? "empty"}</span>
            <span className="mx-1">-&gt;</span>
            <span className="font-medium text-ink tabular-nums">{rev.new_value ?? "empty"}</span>
          </p>
          <p className="text-[11px] text-ink-muted">
            {rev.reason} · <span className="break-all">{rev.edited_by}</span>
          </p>
        </li>
      ))}
    </ul>
  );
}

export function JobsMobileCards({
  items,
  formatDateTime,
  getBadge,
  retryingJobId,
  onRetryFailed,
}: {
  items: HistoryJobItem[];
  formatDateTime: (raw: string | null) => string;
  getBadge: (status: string) => BadgeInfo;
  retryingJobId: string | null;
  onRetryFailed: (jobId: string) => void;
}) {
  return (
    <ul className="divide-y divide-border-solid md:hidden">
      {items.map((job) => {
        const badge = getBadge(job.status);
        const label =
          job.filenames.length > 0 ? job.filenames.join(", ") : `${job.total_documents} file(s)`;
        const canRetry =
          job.failed_documents > 0 || job.status === "failed" || job.status === "partial_failure";
        const busy = retryingJobId === job.job_id;
        return (
          <li key={job.job_id} className="space-y-2 p-3.5 text-xs">
            <p className="truncate font-medium text-ink" title={label}>
              {label}
            </p>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-2 text-[11px] text-ink-muted tabular-nums">
                <span>
                  Done {job.completed_documents}/{job.total_documents}
                </span>
                <span>·</span>
                <span>Failed {job.failed_documents}</span>
                <span>·</span>
                <span>{formatDateTime(job.created_at)}</span>
              </div>
              <div className="flex items-center gap-2">
                {canRetry && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => onRetryFailed(job.job_id)}
                    className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-border-solid bg-surface px-2 py-1 text-[11px] font-medium text-ink hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-60"
                  >
                    <RotateCcw className="h-3 w-3" aria-hidden="true" />
                    <span>{busy ? "Retrying..." : "Retry failed"}</span>
                  </button>
                )}
                <StatusBadge variant={badge.variant} label={badge.label} />
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}
