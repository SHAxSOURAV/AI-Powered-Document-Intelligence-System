"use client";

import { ArrowRight, RotateCcw } from "lucide-react";
import { StatusBadge } from "@/features/auth/status-badge";
import { formatFieldLabel } from "@/features/validation/validation-labels";
import {
  JobsMobileCards,
  RevisionsMobileCards,
  VerificationsMobileCards,
} from "./history-mobile-cards";
import type { HistoryJobItem, HistoryRevisionItem, HistoryVerificationItem } from "./types";

const MODE_LABELS: Record<string, string> = {
  PDF_TO_PDF: "PDF vs PDF",
  PDF_TO_EXCEL: "PDF vs Sheet",
  DOC_TO_DOC: "Doc vs Doc",
  DOC_TO_SHEET: "Doc vs Sheet",
};

function formatDateTime(raw: string | null): string {
  if (!raw) return "-";
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return "-";
  return d.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function verificationBadge(item: HistoryVerificationItem): {
  variant: "verified" | "warning" | "danger";
  label: string;
} {
  if (item.status === "MATCHED") return { variant: "verified", label: "Match" };
  if (item.status === "PARTIAL") return { variant: "warning", label: "Partial" };
  if (item.status === "INCONCLUSIVE") return { variant: "warning", label: "Unclear" };
  const mismatch = item.summary.mismatch ?? 0;
  if (
    mismatch === 0 &&
    ((item.summary.missing_in_target ?? 0) > 0 || (item.summary.missing_in_source ?? 0) > 0)
  ) {
    return { variant: "warning", label: "No overlap" };
  }
  return { variant: "danger", label: "Different" };
}

function jobBadge(status: string): {
  variant: "verified" | "warning" | "danger";
  label: string;
} {
  if (status === "completed") return { variant: "verified", label: "Done" };
  if (status === "failed") return { variant: "danger", label: "Failed" };
  if (status === "partial_failure") return { variant: "warning", label: "Partial" };
  if (status === "running" || status === "processing") {
    return { variant: "warning", label: "Running" };
  }
  return { variant: "warning", label: "Queued" };
}

export function VerificationsHistoryList({ items }: { items: HistoryVerificationItem[] }) {
  if (items.length === 0) {
    return (
      <div className="px-6 py-10 text-center text-xs text-ink-muted">No cross-checks yet.</div>
    );
  }
  return (
    <>
      <VerificationsMobileCards
        items={items}
        modeLabels={MODE_LABELS}
        formatDateTime={formatDateTime}
        getBadge={verificationBadge}
      />
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full min-w-[640px] border-collapse text-left text-xs">
          <thead>
            <tr className="bg-canvas/50 text-[11px] text-ink-muted">
              <th className="px-4 py-2.5 font-medium">Files compared</th>
              <th className="px-4 py-2.5 font-medium">Mode</th>
              <th className="px-4 py-2.5 text-right font-medium">Score</th>
              <th className="px-4 py-2.5 font-medium">Status</th>
              <th className="px-4 py-2.5 text-right font-medium">Date</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border-solid">
            {items.map((item) => {
              const badge = verificationBadge(item);
              return (
                <tr key={item.verification_id} className="hover:bg-canvas/35">
                  <td className="max-w-[300px] px-4 py-3">
                    <div className="flex items-center gap-1.5 text-ink">
                      <span className="truncate font-medium" title={item.source_filename}>
                        {item.source_filename}
                      </span>
                      <ArrowRight className="h-3 w-3 shrink-0 text-ink-muted" aria-hidden="true" />
                      <span className="truncate font-medium" title={item.target_filename}>
                        {item.target_filename}
                      </span>
                    </div>
                  </td>
                  <td className="px-4 py-3 text-ink-muted">
                    {MODE_LABELS[item.mode] ?? item.mode}
                  </td>
                  <td className="px-4 py-3 text-right font-medium text-ink tabular-nums">
                    {(Number(item.match_score) * 100).toFixed(0)}%
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge variant={badge.variant} label={badge.label} />
                  </td>
                  <td className="px-4 py-3 text-right text-ink-muted tabular-nums">
                    {formatDateTime(item.created_at)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function RevisionsHistoryList({ items }: { items: HistoryRevisionItem[] }) {
  if (items.length === 0) {
    return (
      <div className="px-6 py-10 text-center text-xs text-ink-muted">No manual edits yet.</div>
    );
  }
  return (
    <>
      <RevisionsMobileCards items={items} formatDateTime={formatDateTime} />
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full min-w-[640px] border-collapse text-left text-xs">
          <thead>
            <tr className="bg-canvas/50 text-[11px] text-ink-muted">
              <th className="px-4 py-2.5 font-medium">Document</th>
              <th className="px-4 py-2.5 font-medium">Field</th>
              <th className="px-4 py-2.5 font-medium">Change</th>
              <th className="px-4 py-2.5 font-medium">Reason</th>
              <th className="px-4 py-2.5 font-medium">Edited by</th>
              <th className="px-4 py-2.5 text-right font-medium">Date</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border-solid">
            {items.map((rev) => (
              <tr key={rev.revision_id} className="hover:bg-canvas/35">
                <td className="max-w-[180px] truncate px-4 py-3 font-medium text-ink">
                  {rev.document_filename}
                </td>
                <td className="px-4 py-3 text-ink-muted">{formatFieldLabel(rev.field_path)}</td>
                <td className="px-4 py-3 tabular-nums">
                  <span className="text-ink-muted">{rev.old_value ?? "empty"}</span>
                  <span className="mx-1.5 text-ink-muted">-&gt;</span>
                  <span className="font-medium text-ink">{rev.new_value ?? "empty"}</span>
                </td>
                <td className="max-w-[180px] truncate px-4 py-3 text-ink-muted" title={rev.reason}>
                  {rev.reason}
                </td>
                <td className="px-4 py-3 text-ink-muted">{rev.edited_by}</td>
                <td className="px-4 py-3 text-right text-ink-muted tabular-nums">
                  {formatDateTime(rev.created_at)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export function JobsHistoryList({
  items,
  retryingJobId,
  onRetryFailed,
}: {
  items: HistoryJobItem[];
  retryingJobId: string | null;
  onRetryFailed: (jobId: string) => void;
}) {
  if (items.length === 0) {
    return <div className="px-6 py-10 text-center text-xs text-ink-muted">No upload jobs yet.</div>;
  }
  return (
    <>
      <JobsMobileCards
        items={items}
        formatDateTime={formatDateTime}
        getBadge={jobBadge}
        retryingJobId={retryingJobId}
        onRetryFailed={onRetryFailed}
      />
      <div className="hidden overflow-x-auto md:block">
        <table className="w-full min-w-[680px] border-collapse text-left text-xs">
          <thead>
            <tr className="bg-canvas/50 text-[11px] text-ink-muted">
              <th className="px-4 py-2.5 font-medium">Files</th>
              <th className="px-4 py-2.5 text-right font-medium">Done</th>
              <th className="px-4 py-2.5 text-right font-medium">Failed</th>
              <th className="px-4 py-2.5 font-medium">Status</th>
              <th className="px-4 py-2.5 text-right font-medium">Started</th>
              <th className="px-4 py-2.5 text-right font-medium">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border-solid">
            {items.map((job) => {
              const badge = jobBadge(job.status);
              const label =
                job.filenames.length > 0
                  ? job.filenames.join(", ")
                  : `${job.total_documents} file(s)`;
              const canRetry =
                job.failed_documents > 0 ||
                job.status === "failed" ||
                job.status === "partial_failure";
              const busy = retryingJobId === job.job_id;
              return (
                <tr key={job.job_id} className="hover:bg-canvas/35">
                  <td
                    className="max-w-[300px] truncate px-4 py-3 font-medium text-ink"
                    title={label}
                  >
                    {label}
                  </td>
                  <td className="px-4 py-3 text-right text-ink tabular-nums">
                    {job.completed_documents}/{job.total_documents}
                  </td>
                  <td className="px-4 py-3 text-right text-ink tabular-nums">
                    {job.failed_documents}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge variant={badge.variant} label={badge.label} />
                  </td>
                  <td className="px-4 py-3 text-right text-ink-muted tabular-nums">
                    {formatDateTime(job.created_at)}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {canRetry ? (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => onRetryFailed(job.job_id)}
                        className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-border-solid bg-surface px-2.5 py-1 text-[11px] font-medium text-ink hover:bg-canvas disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        <RotateCcw className="h-3 w-3" aria-hidden="true" />
                        <span>{busy ? "Retrying..." : "Retry failed"}</span>
                      </button>
                    ) : (
                      <span className="text-[11px] text-ink-muted">-</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
