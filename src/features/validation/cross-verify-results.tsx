"use client";

import { ArrowLeftRight, FileQuestion } from "lucide-react";
import { useState } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import { GlassCard } from "@/vendor/liquid-glass";
import { CrossVerifyPairCard, UnmatchedInvoiceCard } from "./cross-verify-pair-card";
import type { CrossVerifyResult } from "./types";

interface CrossVerifyResultsProps {
  result: CrossVerifyResult;
  sourceName: string;
  targetName: string;
}

function getVerdict(result: CrossVerifyResult): {
  variant: "verified" | "warning" | "danger";
  badge: string;
  title: string;
  description: string;
} {
  const matched = result.summary.matched ?? 0;
  const mismatch = result.summary.mismatch ?? 0;
  const onlySrc = result.summary.missing_in_target ?? 0;
  const onlyTgt = result.summary.missing_in_source ?? 0;
  const ambiguous = result.summary.ambiguous ?? 0;
  const unclear = result.summary.inconclusive ?? 0;

  if (result.status === "MATCHED") {
    return {
      variant: "verified",
      badge: "Match",
      title: "All invoices match",
      description: `Every compared field matches within ${result.tolerance} tolerance.`,
    };
  }
  if (result.status === "INCONCLUSIVE") {
    return {
      variant: "warning",
      badge: "Unclear",
      title: "Not enough data to compare",
      description: "No comparable invoice amounts were found in these files.",
    };
  }
  if (result.status === "PARTIAL") {
    const issues = mismatch + onlySrc + onlyTgt + ambiguous + unclear;
    return {
      variant: "warning",
      badge: "Partial",
      title: `${matched} matched, ${issues} need review`,
      description: "Some invoices matched. Review the remaining rows below.",
    };
  }
  if (mismatch === 0 && (onlySrc > 0 || onlyTgt > 0)) {
    return {
      variant: "warning",
      badge: "No overlap",
      title: "These files contain different invoices",
      description: "No shared invoice number, date, or amount matched between them.",
    };
  }
  return {
    variant: "danger",
    badge: "Different",
    title: "Values do not match",
    description: "Check the highlighted fields below for exact differences.",
  };
}

export function CrossVerifyResults({ result, sourceName, targetName }: CrossVerifyResultsProps) {
  const [showAll, setShowAll] = useState(false);
  const verdict = getVerdict(result);

  const paired = result.pairs.filter(
    (p) => p.outcome !== "MISSING_IN_TARGET" && p.outcome !== "MISSING_IN_SOURCE",
  );
  const onlyInSource = result.pairs.filter((p) => p.outcome === "MISSING_IN_TARGET");
  const onlyInTarget = result.pairs.filter((p) => p.outcome === "MISSING_IN_SOURCE");

  const stats = [
    { label: "Matched", count: result.summary.matched ?? 0, show: true },
    { label: "Different values", count: result.summary.mismatch ?? 0, show: true },
    { label: "Only in source", count: onlyInSource.length, show: true },
    { label: "Only in target", count: onlyInTarget.length, show: true },
    {
      label: "Multiple matches",
      count: result.summary.ambiguous ?? 0,
      show: (result.summary.ambiguous ?? 0) > 0,
    },
    {
      label: "Unclear",
      count: result.summary.inconclusive ?? 0,
      show: (result.summary.inconclusive ?? 0) > 0,
    },
  ].filter((s) => s.show);

  const visiblePaired = showAll ? paired : paired.slice(0, 10);
  const visibleOnlySrc = showAll ? onlyInSource : onlyInSource.slice(0, 10);
  const visibleOnlyTgt = showAll ? onlyInTarget : onlyInTarget.slice(0, 10);
  const hasHidden =
    paired.length > visiblePaired.length ||
    onlyInSource.length > visibleOnlySrc.length ||
    onlyInTarget.length > visibleOnlyTgt.length;

  return (
    <div className="space-y-4 border-t border-border-solid bg-canvas/35 p-4">
      <GlassCard
        blur={5}
        tint={0.86}
        optics={{ borderColor: "#0f172a", borderAlpha: 0.08, borderWidth: 1, bendDepth: 0.4 }}
        className="relative rounded-xl p-4"
      >
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <StatusBadge variant={verdict.variant} label={verdict.badge} />
            <h3 className="pt-0.5 text-sm font-semibold text-ink">{verdict.title}</h3>
            <p className="text-xs text-ink-muted">{verdict.description}</p>
          </div>
          <div className="text-right">
            <p className="text-2xl font-semibold leading-none text-ink tabular-nums">
              {(Number(result.match_score) * 100).toFixed(0)}%
            </p>
            <p className="mt-1 text-[11px] text-ink-muted tabular-nums">
              Match score (tol {result.tolerance})
            </p>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-border-solid pt-3 text-[11px] text-ink-muted tabular-nums">
          {stats.map((item) => (
            <span key={item.label}>
              {item.label}: <strong className="font-semibold text-ink">{item.count}</strong>
            </span>
          ))}
        </div>
      </GlassCard>

      {visiblePaired.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
            <ArrowLeftRight className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Compared invoices ({paired.length})</span>
          </div>
          <div className="space-y-2">
            {visiblePaired.map((pair) => {
              const key = `${pair.pair_key}-${pair.outcome}-${pair.source_extraction_id ?? "none"}-${pair.target_extraction_id ?? "none"}`;
              return (
                <CrossVerifyPairCard
                  key={key}
                  pair={pair}
                  sourceName={sourceName}
                  targetName={targetName}
                />
              );
            })}
          </div>
        </div>
      )}

      {(visibleOnlySrc.length > 0 || visibleOnlyTgt.length > 0) && (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
              <FileQuestion className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="truncate">Only in {sourceName}</span>
            </div>
            {visibleOnlySrc.length > 0 ? (
              <div className="space-y-2">
                {visibleOnlySrc.map((pair) => (
                  <UnmatchedInvoiceCard
                    key={`src-${pair.pair_key}-${pair.source_extraction_id ?? "none"}`}
                    pair={pair}
                    side="source"
                  />
                ))}
              </div>
            ) : (
              <p className="rounded-xl border border-border-solid bg-surface px-3 py-2.5 text-xs text-ink-muted">
                All source invoices were found in target.
              </p>
            )}
          </div>

          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
              <FileQuestion className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="truncate">Only in {targetName}</span>
            </div>
            {visibleOnlyTgt.length > 0 ? (
              <div className="space-y-2">
                {visibleOnlyTgt.map((pair) => (
                  <UnmatchedInvoiceCard
                    key={`tgt-${pair.pair_key}-${pair.target_extraction_id ?? "none"}`}
                    pair={pair}
                    side="target"
                  />
                ))}
              </div>
            ) : (
              <p className="rounded-xl border border-border-solid bg-surface px-3 py-2.5 text-xs text-ink-muted">
                All target invoices were found in source.
              </p>
            )}
          </div>
        </div>
      )}

      {hasHidden && (
        <div className="text-center">
          <button
            type="button"
            onClick={() => setShowAll(true)}
            className="text-xs font-medium text-accent hover:text-accent-hover"
          >
            Show all ({result.pairs.length})
          </button>
        </div>
      )}
    </div>
  );
}
