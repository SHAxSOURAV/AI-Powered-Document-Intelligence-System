"use client";

import { GitCompareArrows } from "lucide-react";
import { useState } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import type { DocumentItem } from "@/features/documents/types";
import { runCrossVerify } from "./api";
import type { CrossVerifyResult } from "./types";

interface CrossVerifyPanelProps {
  items: DocumentItem[];
  getToken: () => Promise<string | null>;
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
      setError(err instanceof Error ? err.message : "Cross-verification failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="data-surface space-y-3 rounded-2xl p-4 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <GitCompareArrows className="h-4 w-4 text-accent" aria-hidden="true" />
        <h2 className="text-sm font-semibold text-ink">Cross-Verify</h2>
      </div>

      <div className="grid grid-cols-1 gap-2 sm:grid-cols-4">
        <select
          value={mode}
          onChange={(e) => setMode(e.target.value as "PDF_TO_EXCEL" | "PDF_TO_PDF")}
          className="rounded-lg border border-border-solid bg-surface px-2.5 py-1.5 text-ink"
        >
          <option value="PDF_TO_EXCEL">PDF to Excel/CSV</option>
          <option value="PDF_TO_PDF">PDF to PDF</option>
        </select>
        <select
          value={sourceId}
          onChange={(e) => setSourceId(e.target.value)}
          className="rounded-lg border border-border-solid bg-surface px-2.5 py-1.5 text-ink"
        >
          <option value="">Source doc</option>
          {items.map((d) => (
            <option key={`src-${d.document_id}`} value={d.document_id}>
              {d.original_filename}
            </option>
          ))}
        </select>
        <select
          value={targetId}
          onChange={(e) => setTargetId(e.target.value)}
          className="rounded-lg border border-border-solid bg-surface px-2.5 py-1.5 text-ink"
        >
          <option value="">Target doc</option>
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
          className="rounded-lg bg-accent px-3 py-1.5 font-medium text-surface hover:bg-accent-hover disabled:opacity-50"
        >
          {busy ? "Checking..." : "Compare"}
        </button>
      </div>

      {error && <p className="text-danger-ink">{error}</p>}

      {result && (
        <div className="space-y-2 border-t border-border-solid pt-3">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge
              variant={result.status === "MATCHED" ? "verified" : "danger"}
              label={result.status}
            />
            <span className="text-ink-muted tabular-nums">
              Score {(Number(result.match_score) * 100).toFixed(1)}%
            </span>
            <span className="text-ink-muted tabular-nums">
              Matched {result.summary.matched ?? 0} | Mismatch {result.summary.mismatch ?? 0} |
              Missing target {result.summary.missing_in_target ?? 0} | Missing source{" "}
              {result.summary.missing_in_source ?? 0}
            </span>
          </div>
          {result.pairs.length > 0 && (
            <ul className="space-y-1 font-mono text-[11px] text-ink">
              {result.pairs.slice(0, 10).map((p) => (
                <li key={`${p.pair_key}-${p.outcome}`}>
                  {p.pair_key}: {p.outcome} ({(Number(p.match_score) * 100).toFixed(0)}%)
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
