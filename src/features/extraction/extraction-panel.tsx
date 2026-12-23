"use client";

import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import { AuthApiError } from "@/features/auth/types";
import { ExtractionEditor } from "@/features/validation/extraction-editor";
import { fetchExtractions, triggerExtraction } from "./api";
import { ExtractionLineItemsTable, FieldTile } from "./extraction-fields";
import type { ExtractionItem } from "./types";

const DOC_TYPE_LABELS: Record<string, string> = {
  invoice: "Invoice",
  credit_note: "Credit note",
  receipt: "Receipt",
  non_invoice: "Non-invoice",
};

function formatDocType(raw: string): string {
  return DOC_TYPE_LABELS[raw] ?? raw.replaceAll("_", " ");
}

interface ExtractionPanelProps {
  documentId: string;
  fileKind: string;
  extractionSignal: number;
  getToken: () => Promise<string | null>;
  refreshSession: () => Promise<string | null>;
  onExtractionUpdated: () => void;
}

export function ExtractionPanel({
  documentId,
  fileKind,
  extractionSignal,
  getToken,
  refreshSession,
  onExtractionUpdated,
}: ExtractionPanelProps) {
  const [items, setItems] = useState<ExtractionItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [refetching, setRefetching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const autoTriggeredRef = useRef<string | null>(null);
  const baselineCreatedRef = useRef<string | null>(null);
  const prevSignalRef = useRef(extractionSignal);

  const runWithRetry = useCallback(
    async <T,>(op: (token: string) => Promise<T>): Promise<T | null> => {
      const token = await getToken();
      if (!token) return null;
      try {
        return await op(token);
      } catch (err) {
        if (err instanceof AuthApiError && err.status === 401) {
          const fresh = await refreshSession();
          if (!fresh) return null;
          return op(fresh);
        }
        throw err;
      }
    },
    [getToken, refreshSession],
  );

  const load = useCallback(async (): Promise<ExtractionItem[] | null> => {
    setLoading(true);
    setError(null);
    try {
      const res = await runWithRetry((t) => fetchExtractions(t, documentId));
      if (res) {
        setItems(res.items);
        return res.items;
      }
      return null;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load extractions.");
      return null;
    } finally {
      setLoading(false);
    }
  }, [documentId, runWithRetry]);

  const handleRefetch = useCallback(async () => {
    baselineCreatedRef.current = items[0]?.updated_at ?? items[0]?.created_at ?? null;
    setRefetching(true);
    setError(null);
    setNotice("Re-extracting fields...");
    try {
      await runWithRetry((t) => triggerExtraction(t, documentId));
    } catch (err) {
      if (err instanceof AuthApiError && err.status === 409) {
        setNotice("Extraction already running...");
        return;
      }
      setRefetching(false);
      setNotice(null);
      setError(err instanceof Error ? err.message : "Could not queue extraction.");
    }
  }, [documentId, items, runWithRetry]);

  useEffect(() => {
    let active = true;
    void (async () => {
      const loaded = await load();
      if (!active || loaded === null) return;
      const canAutoExtract = fileKind === "pdf" || fileKind === "image";
      if (loaded.length === 0 && canAutoExtract && autoTriggeredRef.current !== documentId) {
        autoTriggeredRef.current = documentId;
        baselineCreatedRef.current = null;
        setRefetching(true);
        setNotice("Auto-extracting fields...");
        try {
          await runWithRetry((t) => triggerExtraction(t, documentId));
        } catch (err) {
          if (err instanceof AuthApiError && err.status === 409) return;
          if (!active) return;
          setRefetching(false);
          setNotice(null);
          setError(err instanceof Error ? err.message : "Could not start extraction.");
        }
      }
    })();
    return () => {
      active = false;
    };
  }, [documentId, fileKind, load, runWithRetry]);

  useEffect(() => {
    if (extractionSignal === prevSignalRef.current) return;
    prevSignalRef.current = extractionSignal;
    void (async () => {
      await load();
      setRefetching(false);
      setNotice(null);
      onExtractionUpdated();
    })();
  }, [extractionSignal, load, onExtractionUpdated]);

  useEffect(() => {
    if (!refetching) return;
    let attempts = 0;
    const timer = window.setInterval(() => {
      attempts += 1;
      if (attempts > 30) {
        window.clearInterval(timer);
        setRefetching(false);
        setNotice(null);
        return;
      }
      void (async () => {
        const res = await runWithRetry((t) => fetchExtractions(t, documentId)).catch(() => null);
        if (!res || res.items.length === 0) return;
        const latestStamp = res.items[0]?.updated_at ?? res.items[0]?.created_at ?? null;
        if (latestStamp && latestStamp !== baselineCreatedRef.current) {
          setItems(res.items);
          setRefetching(false);
          setNotice(null);
          onExtractionUpdated();
          window.clearInterval(timer);
        }
      })();
    }, 2000);
    return () => window.clearInterval(timer);
  }, [documentId, onExtractionUpdated, refetching, runWithRetry]);

  return (
    <div className="space-y-3 border-t border-border-solid bg-canvas/35 px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h3 className="text-xs font-semibold text-ink">Extracted fields</h3>
          {items.length > 1 && (
            <span className="text-[11px] text-ink-muted tabular-nums">
              {items.length} documents
            </span>
          )}
        </div>
        <button
          type="button"
          onClick={() => void handleRefetch()}
          disabled={refetching}
          className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-2.5 py-1 text-[11px] font-medium text-surface hover:bg-accent-hover disabled:opacity-60"
        >
          <RefreshCw className={`h-3 w-3 ${refetching ? "animate-spin" : ""}`} aria-hidden="true" />
          <span>{refetching ? "Refetching..." : "Refetch"}</span>
        </button>
      </div>

      {notice && <p className="text-[11px] text-accent">{notice}</p>}
      {error && <p className="text-[11px] text-danger-ink">{error}</p>}
      {!loading && !refetching && items.length === 0 && !error && (
        <p className="text-[11px] text-ink-muted">No structured extraction yet.</p>
      )}

      <div className="space-y-3">
        {items.map((item) => {
          const eff = item.effective_data ?? {};
          const isNonInvoice =
            item.document_type === "non_invoice" && !eff.invoice_number && !eff.total;
          const showPageRange = item.end_page > item.start_page;
          return (
            <article
              key={item.extraction_id}
              className="space-y-2.5 rounded-xl border border-border-solid bg-surface p-3.5 text-xs"
            >
              <div className="flex flex-wrap items-center gap-2">
                {item.status === "failed" ? (
                  <StatusBadge variant="danger" label="Failed" />
                ) : item.needs_review ? (
                  <StatusBadge variant="warning" label={formatDocType(item.document_type)} />
                ) : (
                  <span className="rounded-md border border-border-solid bg-canvas px-1.5 py-0.5 text-[10px] font-medium text-ink-muted">
                    {formatDocType(item.document_type)}
                  </span>
                )}
                {showPageRange && (
                  <span className="text-[11px] text-ink-muted tabular-nums">
                    Pages {item.start_page}-{item.end_page}
                  </span>
                )}
                {item.escalated && <StatusBadge variant="warning" label="Escalated" />}
                {item.composite_confidence !== null && item.composite_confidence < 1 && (
                  <span className="text-[11px] text-ink-muted tabular-nums">
                    Confidence {(item.composite_confidence * 100).toFixed(0)}%
                  </span>
                )}
              </div>

              {item.error_code && (
                <p className="font-mono text-[11px] text-danger-ink">
                  {item.error_code}: {item.error_message}
                </p>
              )}

              {isNonInvoice ? (
                <p className="text-[11px] text-ink-muted">
                  Not an invoice. No billing fields extracted.
                </p>
              ) : (
                <>
                  <div className="grid grid-cols-1 gap-2 min-[420px]:grid-cols-2 sm:grid-cols-3 md:grid-cols-4">
                    <FieldTile label="Invoice No" value={eff.invoice_number} />
                    <FieldTile label="Date" value={eff.invoice_date ?? eff.invoice_date_raw} />
                    <FieldTile label="Supplier" value={eff.supplier_name} />
                    <FieldTile label="Customer" value={eff.customer_name} />
                    <FieldTile label="Currency" value={eff.currency} />
                    <FieldTile label="Subtotal" value={eff.subtotal} />
                    <FieldTile label="Tax" value={eff.tax} />
                    <FieldTile label="Discount" value={eff.discount} />
                    <FieldTile label="Total" value={eff.total} />
                  </div>

                  <ExtractionEditor
                    documentId={documentId}
                    item={item}
                    getToken={getToken}
                    onSaved={async () => {
                      await load();
                    }}
                  />

                  <ExtractionLineItemsTable item={item} />
                </>
              )}

              {item.grounding_results.some((ev) => ev.match_status === "missing") && (
                <div className="flex flex-wrap gap-1.5">
                  {item.grounding_results
                    .filter((ev) => ev.match_status === "missing")
                    .map((ev) => (
                      <span
                        key={`${item.extraction_id}-${ev.field_name}-${ev.page_number}`}
                        className="rounded-md border border-danger/25 px-1.5 py-0.5 text-[10px] text-danger-ink"
                      >
                        Unverified quote: {ev.field_name}
                      </span>
                    ))}
                </div>
              )}
            </article>
          );
        })}
      </div>
    </div>
  );
}
