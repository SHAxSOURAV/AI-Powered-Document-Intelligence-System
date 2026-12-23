"use client";

import { useMemo, useState } from "react";
import { GlassSelect } from "@/vendor/liquid-glass";
import { runCrossVerify } from "./api";
import { CrossVerifyResults } from "./cross-verify-results";
import type { CrossVerifyCandidate, CrossVerifyMode, CrossVerifyResult } from "./types";

interface CrossVerifyPanelProps {
  candidates: CrossVerifyCandidate[];
  getToken: () => Promise<string | null>;
}

const MODE_OPTIONS: Array<{ value: CrossVerifyMode; label: string }> = [
  { value: "PDF_TO_PDF", label: "PDF vs PDF" },
  { value: "PDF_TO_EXCEL", label: "PDF vs Sheet" },
  { value: "DOC_TO_DOC", label: "Doc vs Doc" },
  { value: "DOC_TO_SHEET", label: "Doc vs Sheet" },
];

const KIND_TAGS: Record<string, string> = {
  pdf: "PDF",
  image: "IMG",
  xlsx: "XLSX",
  xls: "XLS",
  csv: "CSV",
};

function filterByMode(
  candidates: CrossVerifyCandidate[],
  mode: CrossVerifyMode,
  side: "source" | "target",
): CrossVerifyCandidate[] {
  return candidates.filter((c) => {
    if (!c.ready) return false;
    if (mode === "PDF_TO_PDF") return c.file_kind === "pdf";
    if (mode === "PDF_TO_EXCEL") {
      return side === "source" ? c.file_kind === "pdf" : c.document_group === "sheet";
    }
    if (mode === "DOC_TO_DOC") return c.document_group === "document";
    return side === "source" ? c.document_group === "document" : c.document_group === "sheet";
  });
}

function pickInitialMode(candidates: CrossVerifyCandidate[]): CrossVerifyMode {
  const readyPdf = candidates.filter((c) => c.ready && c.file_kind === "pdf").length;
  const readyDoc = candidates.filter((c) => c.ready && c.document_group === "document").length;
  const readySheet = candidates.filter((c) => c.ready && c.document_group === "sheet").length;
  if (readyPdf >= 2) return "PDF_TO_PDF";
  if (readyPdf >= 1 && readySheet >= 1) return "PDF_TO_EXCEL";
  if (readyDoc >= 2) return "DOC_TO_DOC";
  if (readyDoc >= 1 && readySheet >= 1) return "DOC_TO_SHEET";
  return "PDF_TO_PDF";
}

function formatOptionLabel(c: CrossVerifyCandidate): string {
  const tag = KIND_TAGS[c.file_kind] ?? c.file_kind.toUpperCase();
  if (c.document_group === "sheet") {
    return `${c.original_filename} (${tag})`;
  }
  return `${c.original_filename} (${tag}, ${c.invoice_count} inv)`;
}

function emptyModeHint(mode: CrossVerifyMode): string | null {
  if (mode === "PDF_TO_PDF") return "Need two invoice PDFs. Try Doc vs Doc for scanned images.";
  if (mode === "PDF_TO_EXCEL") return "Need an invoice PDF and a completed sheet.";
  if (mode === "DOC_TO_SHEET") return "Need an invoice file and a completed sheet.";
  return "Need two invoice PDF or image files.";
}

export function CrossVerifyPanel({ candidates, getToken }: CrossVerifyPanelProps) {
  const [mode, setMode] = useState<CrossVerifyMode>(() => pickInitialMode(candidates));
  const [sourceId, setSourceId] = useState("");
  const [targetId, setTargetId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<CrossVerifyResult | null>(null);
  const [comparedNames, setComparedNames] = useState<{ source: string; target: string }>({
    source: "Source",
    target: "Target",
  });

  const sourceOptions = useMemo(
    () => filterByMode(candidates, mode, "source").filter((c) => c.document_id !== targetId),
    [candidates, mode, targetId],
  );
  const targetOptions = useMemo(
    () => filterByMode(candidates, mode, "target").filter((c) => c.document_id !== sourceId),
    [candidates, mode, sourceId],
  );

  const totalSource = useMemo(
    () => filterByMode(candidates, mode, "source").length,
    [candidates, mode],
  );
  const totalTarget = useMemo(
    () => filterByMode(candidates, mode, "target").length,
    [candidates, mode],
  );
  const missingEligible =
    mode === "PDF_TO_PDF" || mode === "DOC_TO_DOC"
      ? totalSource < 2
      : totalSource < 1 || totalTarget < 1;

  const handleModeChange = (nextMode: CrossVerifyMode) => {
    setMode(nextMode);
    setSourceId("");
    setTargetId("");
    setResult(null);
    setError(null);
  };

  const handleRun = async () => {
    const token = await getToken();
    if (!token || !sourceId || !targetId) return;
    const srcName =
      candidates.find((c) => c.document_id === sourceId)?.original_filename ?? "Source";
    const tgtName =
      candidates.find((c) => c.document_id === targetId)?.original_filename ?? "Target";
    setBusy(true);
    setError(null);
    try {
      const res = await runCrossVerify(token, mode, sourceId, targetId);
      setComparedNames({ source: srcName, target: tgtName });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-label="Cross-verify" className="space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-ink-muted">
          Cross-verify
        </h2>
      </div>

      <div className="data-surface overflow-hidden rounded-2xl text-xs">
        <div className="grid grid-cols-1 gap-2 p-3.5 sm:grid-cols-2 sm:p-4 lg:grid-cols-[150px_minmax(0,1fr)_minmax(0,1fr)_auto]">
          <GlassSelect
            label="Comparison mode"
            hideLabel
            value={mode}
            options={MODE_OPTIONS}
            onValueChange={(next) => {
              if (next) handleModeChange(next as CrossVerifyMode);
            }}
            className="sm:col-span-2 lg:col-span-1"
            triggerClassName="w-full"
          />
          <select
            value={sourceId}
            aria-label="Source document"
            disabled={sourceOptions.length === 0}
            onChange={(e) => setSourceId(e.target.value)}
            className="min-w-0 rounded-xl border border-border-solid bg-surface px-2.5 py-2 text-xs text-ink focus:border-accent focus:outline-none disabled:opacity-60"
          >
            <option value="">Source file</option>
            {sourceOptions.map((d) => (
              <option key={`src-${d.document_id}`} value={d.document_id}>
                {formatOptionLabel(d)}
              </option>
            ))}
          </select>
          <select
            value={targetId}
            aria-label="Target document"
            disabled={targetOptions.length === 0}
            onChange={(e) => setTargetId(e.target.value)}
            className="min-w-0 rounded-xl border border-border-solid bg-surface px-2.5 py-2 text-xs text-ink focus:border-accent focus:outline-none disabled:opacity-60"
          >
            <option value="">Target file</option>
            {targetOptions.map((d) => (
              <option key={`tgt-${d.document_id}`} value={d.document_id}>
                {formatOptionLabel(d)}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={busy || !sourceId || !targetId || sourceId === targetId}
            onClick={() => void handleRun()}
            className="h-9 rounded-xl bg-accent px-4 text-xs font-medium text-surface hover:bg-accent-hover disabled:opacity-50 sm:col-span-2 lg:col-span-1"
          >
            {busy ? "Checking..." : "Compare"}
          </button>
        </div>

        {missingEligible && (
          <p className="border-t border-border-solid px-4 py-2.5 text-xs text-ink-muted">
            {emptyModeHint(mode)}
          </p>
        )}

        {error && (
          <p className="border-t border-border-solid px-4 py-3 text-xs text-danger-ink">{error}</p>
        )}

        {result && (
          <CrossVerifyResults
            result={result}
            sourceName={comparedNames.source}
            targetName={comparedNames.target}
          />
        )}
      </div>
    </section>
  );
}
