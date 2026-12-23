"use client";

import { ChevronDown, ChevronRight } from "lucide-react";
import { useState } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import type { CrossVerifyPair, CrossVerifySideSummary } from "./types";
import { formatFieldLabel } from "./validation-labels";

const DIFF_STATUS_META: Record<
  string,
  { variant: "verified" | "warning" | "danger"; label: string }
> = {
  MATCH: { variant: "verified", label: "Match" },
  ROUNDING_WARNING: { variant: "warning", label: "Rounding" },
  MISMATCH: { variant: "danger", label: "Different" },
  MISSING: { variant: "warning", label: "Missing" },
};

const OUTCOME_META: Record<string, { variant: "verified" | "warning" | "danger"; label: string }> =
  {
    MATCHED: { variant: "verified", label: "Matched" },
    MISMATCH: { variant: "danger", label: "Different values" },
    INCONCLUSIVE: { variant: "warning", label: "Not enough data" },
    AMBIGUOUS_MATCH: { variant: "warning", label: "Multiple matches" },
  };

export function parsePairFallback(pairKey: string): { invoice: string; supplier: string | null } {
  const parts = pairKey
    .split("|")
    .map((p) => p.trim())
    .filter((p) => p && p !== "?");
  if (parts.length >= 2) {
    return { invoice: parts[1], supplier: parts[0] };
  }
  return { invoice: parts[0] ?? "Invoice", supplier: null };
}

export function formatInvoiceTitle(
  pair: CrossVerifyPair,
  side?: "source" | "target",
): { invoice: string; supplier: string | null } {
  const summary =
    side === "source"
      ? pair.source_summary
      : side === "target"
        ? pair.target_summary
        : (pair.source_summary ?? pair.target_summary);
  if (summary?.invoice_number || summary?.supplier_name) {
    return {
      invoice: summary.invoice_number ?? "No invoice no",
      supplier: summary.supplier_name ?? null,
    };
  }
  return parsePairFallback(pair.pair_key);
}

interface UnmatchedInvoiceCardProps {
  pair: CrossVerifyPair;
  side: "source" | "target";
}

export function UnmatchedInvoiceCard({ pair, side }: UnmatchedInvoiceCardProps) {
  const summary: CrossVerifySideSummary | null | undefined =
    side === "source" ? pair.source_summary : pair.target_summary;
  const { invoice, supplier } = formatInvoiceTitle(pair, side);
  const totalText = summary?.total
    ? `${summary.currency ? `${summary.currency} ` : ""}${summary.total}`
    : null;

  return (
    <div className="rounded-xl border border-border-solid bg-surface p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate font-mono text-xs font-semibold text-ink">{invoice}</p>
          {supplier && <p className="mt-0.5 truncate text-[11px] text-ink-muted">{supplier}</p>}
        </div>
        {totalText && (
          <span className="shrink-0 text-xs font-semibold text-ink tabular-nums">{totalText}</span>
        )}
      </div>
      {summary?.invoice_date && (
        <p className="mt-1.5 text-[11px] text-ink-muted tabular-nums">
          Date: {summary.invoice_date}
        </p>
      )}
    </div>
  );
}

interface CrossVerifyPairCardProps {
  pair: CrossVerifyPair;
  sourceName: string;
  targetName: string;
}

export function CrossVerifyPairCard({ pair, sourceName, targetName }: CrossVerifyPairCardProps) {
  const isMatched = pair.outcome === "MATCHED";
  const [expanded, setExpanded] = useState(!isMatched);
  const { invoice, supplier } = formatInvoiceTitle(pair);
  const meta = OUTCOME_META[pair.outcome] ?? {
    variant: "warning" as const,
    label: pair.outcome.toLowerCase().replaceAll("_", " "),
  };
  const diffCount = pair.field_diffs.filter(
    (d) => d.status === "MISMATCH" || d.status === "MISSING",
  ).length;
  const hasTable = pair.field_diffs.length > 0;

  return (
    <div className="overflow-hidden rounded-xl border border-border-solid bg-surface">
      <button
        type="button"
        disabled={!hasTable}
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full flex-wrap items-center justify-between gap-2 px-4 py-3 text-left transition-colors hover:bg-canvas/40 disabled:cursor-default disabled:hover:bg-surface"
      >
        <div className="flex min-w-0 items-center gap-2">
          {hasTable &&
            (expanded ? (
              <ChevronDown className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
            ))}
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <span className="truncate font-mono text-xs font-semibold text-ink">{invoice}</span>
            {supplier && (
              <span className="rounded-md bg-canvas px-1.5 py-0.5 text-[10px] text-ink-muted">
                {supplier}
              </span>
            )}
            {diffCount > 0 && (
              <span className="text-[11px] text-danger-ink tabular-nums">
                {diffCount} {diffCount === 1 ? "issue" : "issues"}
              </span>
            )}
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[11px] text-ink-muted tabular-nums">
            {(Number(pair.match_score) * 100).toFixed(0)}%
          </span>
          <StatusBadge variant={meta.variant} label={meta.label} />
        </div>
      </button>

      {hasTable && expanded && (
        <div className="border-t border-border-solid">
          <ul className="divide-y divide-border-solid sm:hidden">
            {pair.field_diffs.map((diff) => {
              const dm = DIFF_STATUS_META[diff.status] ?? {
                variant: "warning" as const,
                label: diff.status,
              };
              const rowTone =
                diff.status === "MISMATCH"
                  ? "bg-danger/5"
                  : diff.status === "MISSING" || diff.status === "ROUNDING_WARNING"
                    ? "bg-warning/5"
                    : "";
              return (
                <li
                  key={`m-${pair.pair_key}-${diff.field}`}
                  className={`space-y-1.5 p-3 text-xs ${rowTone}`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-ink">{formatFieldLabel(diff.field)}</span>
                    <StatusBadge variant={dm.variant} label={dm.label} />
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-[11px] tabular-nums">
                    <div className="min-w-0">
                      <p className="truncate text-ink-muted">{sourceName}</p>
                      <p className="truncate text-ink">{diff.source_value ?? "Not found"}</p>
                    </div>
                    <div className="min-w-0">
                      <p className="truncate text-ink-muted">{targetName}</p>
                      <p className="truncate text-ink">{diff.target_value ?? "Not found"}</p>
                    </div>
                  </div>
                  {diff.delta && (
                    <p className="text-[11px] text-ink-muted tabular-nums">Diff: {diff.delta}</p>
                  )}
                </li>
              );
            })}
          </ul>
          <div className="hidden overflow-x-auto sm:block">
            <table className="w-full min-w-[520px] border-collapse text-left text-xs">
              <thead>
                <tr className="bg-canvas/50 text-[11px] text-ink-muted">
                  <th className="px-4 py-2 font-medium">Field</th>
                  <th className="px-4 py-2 font-medium">{sourceName}</th>
                  <th className="px-4 py-2 font-medium">{targetName}</th>
                  <th className="px-4 py-2 text-right font-medium">Diff</th>
                  <th className="px-4 py-2 text-right font-medium">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-solid">
                {pair.field_diffs.map((diff) => {
                  const dm = DIFF_STATUS_META[diff.status] ?? {
                    variant: "warning" as const,
                    label: diff.status,
                  };
                  const rowTone =
                    diff.status === "MISMATCH"
                      ? "bg-danger/5"
                      : diff.status === "MISSING" || diff.status === "ROUNDING_WARNING"
                        ? "bg-warning/5"
                        : "";
                  return (
                    <tr key={`${pair.pair_key}-${diff.field}`} className={rowTone}>
                      <td className="px-4 py-2 font-medium text-ink">
                        {formatFieldLabel(diff.field)}
                      </td>
                      <td className="px-4 py-2 text-ink tabular-nums">
                        {diff.source_value ?? <span className="text-ink-muted">Not found</span>}
                      </td>
                      <td className="px-4 py-2 text-ink tabular-nums">
                        {diff.target_value ?? <span className="text-ink-muted">Not found</span>}
                      </td>
                      <td className="px-4 py-2 text-right text-ink-muted tabular-nums">
                        {diff.delta ?? "-"}
                      </td>
                      <td className="px-4 py-2 text-right">
                        <StatusBadge variant={dm.variant} label={dm.label} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
