"use client";

import { useState } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import type { DocumentItem } from "@/features/documents/types";
import { runCrossVerify } from "./api";
import type { CrossVerifyResult } from "./types";
import { formatFieldLabel } from "./validation-labels";

interface CrossVerifyPanelProps {
  items: DocumentItem[];
  getToken: () => Promise<string | null>;
}

const OUTCOME_LABELS: Record<string, string> = {
  MATCHED: "Matched",
  MISMATCH: "Mismatch",
  PARTIAL: "Partial",
  INCONCLUSIVE: "Unclear",
  MISSING_IN_TARGET: "Missing in target",
  MISSING_IN_SOURCE: "Missing in source",
  AMBIGUOUS_MATCH: "Multiple matches",
};

function formatStatus(code: string): string {
  return OUTCOME_LABELS[code] ?? code.toLowerCase().replaceAll("_", " ");
}

function formatPairParts(pairKey: string): { primary: string; secondary: string | null } {
  const parts = pairKey
    .split("|")
    .map((p) => p.trim())
    .filter(Boolean);
  if (parts.length >= 2) {
    return { primary: parts[1], secondary: parts[0] };
  }
  return { primary: parts[0] ?? "Document", secondary: null };
}

export function CrossVerifyPanel({ items, getToken }: CrossVerifyPanelProps) {
  const [sourceId, setSourceId] = useState("");
  const [targetId, setTargetId] = useState("");
  const [mode, setMode] = useState<"PDF_TO_EXCEL" | "PDF_TO_PDF">("PDF_TO_EXCEL");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<CrossVerifyResult | null>(null);

  if (items.length < 2) {
    return null;
  }

  const handleRun = async () => {
    const token = await getToken();
    if (!token || !sourceId || !targetId) return;
    setBusy(true);
    setError(null);
    try {
      const res = await runCrossVerify(token, mode, sourceId, targetId);
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed.");
    } finally {
      setBusy(false);
    }
  };

  const summaryItems = result
    ? [
        { label: "Matched", count: result.summary.matched ?? 0 },
        { label: "Mismatch", count: result.summary.mismatch ?? 0 },
        { label: "No target", count: result.summary.missing_in_target ?? 0 },
        { label: "No source", count: result.summary.missing_in_source ?? 0 },
      ]
    : [];

  return (
    <section aria-label="Cross-verify" className="space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-ink-muted">
          Cross-verify
        </h2>
        {result && (
          <span className="text-xs text-ink-muted tabular-nums">
            {(Number(result.match_score) * 100).toFixed(0)}% match
          </span>
        )}
      </div>

      <div className="data-surface overflow-hidden rounded-2xl text-xs">
        <div className="grid grid-cols-1 gap-2 p-4 sm:grid-cols-[150px_1fr_1fr_auto]">
          <select
            value={mode}
            aria-label="Comparison mode"
            onChange={(e) => setMode(e.target.value as "PDF_TO_EXCEL" | "PDF_TO_PDF")}
            className="rounded-xl border border-border-solid bg-surface px-2.5 py-2 text-xs text-ink focus:border-accent focus:outline-none"
          >
            <option value="PDF_TO_EXCEL">PDF vs Sheet</option>
            <option value="PDF_TO_PDF">PDF vs PDF</option>
          </select>
          <select
            value={sourceId}
            aria-label="Source document"
            onChange={(e) => setSourceId(e.target.value)}
            className="min-w-0 rounded-xl border border-border-solid bg-surface px-2.5 py-2 text-xs text-ink focus:border-accent focus:outline-none"
          >
            <option value="">Source file</option>
            {items.map((d) => (
              <option key={`src-${d.document_id}`} value={d.document_id}>
                {d.original_filename}
              </option>
            ))}
          </select>
          <select
            value={targetId}
            aria-label="Target document"
            onChange={(e) => setTargetId(e.target.value)}
            className="min-w-0 rounded-xl border border-border-solid bg-surface px-2.5 py-2 text-xs text-ink focus:border-accent focus:outline-none"
          >
            <option value="">Target file</option>
            {items.map((d) => (
              <option key={`tgt-${d.document_id}`} value={d.document_id}>
                {d.original_filename}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={busy || !sourceId || !targetId || sourceId === targetId}
            onClick={() => void handleRun()}
            className="rounded-xl bg-accent px-4 py-2 text-xs font-medium text-surface hover:bg-accent-hover disabled:opacity-50"
          >
            {busy ? "Checking..." : "Compare"}
          </button>
        </div>

        {error && (
          <p className="border-t border-border-solid px-4 py-3 text-xs text-danger-ink">{error}</p>
        )}

        {result && (
          <div className="border-t border-border-solid">
            <div className="flex flex-wrap items-center justify-between gap-2 bg-canvas/40 px-4 py-2.5">
              <StatusBadge
                variant={
                  result.status === "MATCHED"
                    ? "verified"
                    : result.status === "PARTIAL"
                      ? "warning"
                      : "danger"
                }
                label={formatStatus(result.status)}
              />
              <div className="flex flex-wrap items-center gap-3 text-[11px] text-ink-muted tabular-nums">
                {summaryItems.map((item) => (
                  <span key={item.label}>
                    {item.label}: <strong className="font-semibold text-ink">{item.count}</strong>
                  </span>
                ))}
              </div>
            </div>

            {result.pairs.length > 0 && (
              <ul className="divide-y divide-border-solid">
                {result.pairs.slice(0, 10).map((pair) => {
                  const { primary, secondary } = formatPairParts(pair.pair_key);
                  const badDiffs = pair.field_diffs.filter((d) => d.status !== "MATCH");
                  return (
                    <li key={`${pair.pair_key}-${pair.outcome}`} className="space-y-1.5 px-4 py-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex min-w-0 flex-wrap items-center gap-2">
                          <span className="truncate text-xs font-medium text-ink">{primary}</span>
                          {secondary && (
                            <span className="rounded-md bg-canvas px-1.5 py-0.5 text-[10px] capitalize text-ink-muted">
                              {secondary}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2">
                          <span className="text-[11px] text-ink-muted tabular-nums">
                            {(Number(pair.match_score) * 100).toFixed(0)}%
                          </span>
                          <StatusBadge
                            variant={
                              pair.outcome === "MATCHED"
                                ? "verified"
                                : pair.outcome === "AMBIGUOUS_MATCH"
                                  ? "warning"
                                  : "danger"
                            }
                            label={formatStatus(pair.outcome)}
                          />
                        </div>
                      </div>

                      {badDiffs.length > 0 && (
                        <div className="flex flex-wrap gap-1.5">
                          {badDiffs.map((diff) => (
                            <span
                              key={`${pair.pair_key}-${diff.field}`}
                              className="rounded-md border border-border-solid bg-canvas/60 px-2 py-0.5 text-[10px] text-ink-muted tabular-nums"
                            >
                              {formatFieldLabel(diff.field)}: {diff.source_value ?? "missing"} vs{" "}
                              {diff.target_value ?? "missing"}
                              {diff.delta ? ` (diff ${diff.delta})` : ""}
                            </span>
                          ))}
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
