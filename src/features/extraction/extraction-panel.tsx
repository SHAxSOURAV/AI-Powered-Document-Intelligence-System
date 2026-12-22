"use client";

import { Sparkles } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import { AuthApiError } from "@/features/auth/types";
import { ExtractionEditor } from "@/features/validation/extraction-editor";
import { fetchExtractions, triggerExtraction } from "./api";
import type { ExtractionItem } from "./types";

interface ExtractionPanelProps {
  documentId: string;
  getToken: () => Promise<string | null>;
  refreshSession: () => Promise<string | null>;
}

function displayValue(val: string | null | undefined): string {
  return val && val.trim() !== "" ? val : "null";
}

function FieldTile({ label, value }: { label: string; value: string | null | undefined }) {
  const isMissing = !value || value.trim() === "";
  return (
    <div className="rounded-lg border border-border-solid bg-surface px-3 py-2">
      <p className="text-[10px] font-medium uppercase tracking-wide text-ink-muted">{label}</p>
      <p
        className={`mt-0.5 truncate text-xs tabular-nums ${
          isMissing ? "font-mono text-ink-muted" : "font-medium text-ink"
        }`}
      >
        {displayValue(value)}
      </p>
    </div>
  );
}

export function ExtractionPanel({ documentId, getToken, refreshSession }: ExtractionPanelProps) {
  const [items, setItems] = useState<ExtractionItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [triggering, setTriggering] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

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

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await runWithRetry((t) => fetchExtractions(t, documentId));
      if (res) {
        setItems(res.items);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load extractions.");
    } finally {
      setLoading(false);
    }
  }, [documentId, runWithRetry]);

  useEffect(() => {
    void load();
  }, [load]);

  const handleExtract = async () => {
    setTriggering(true);
    setError(null);
    setNotice(null);
    try {
      const res = await runWithRetry((t) => triggerExtraction(t, documentId));
      if (res) {
        setNotice("Extraction queued. Click Refresh after worker finishes.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not queue extraction.");
    } finally {
      setTriggering(false);
    }
  };

  return (
    <div className="space-y-3 border-t border-border-solid bg-canvas/35 px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Sparkles className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
          <h3 className="text-xs font-semibold text-ink">AI Extraction</h3>
          {items.length > 0 && (
            <span className="text-[11px] text-ink-muted tabular-nums">({items.length} units)</span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void load()}
            disabled={loading}
            className="rounded-lg border border-border-solid bg-surface px-2.5 py-1 text-[11px] text-ink hover:border-border-strong disabled:opacity-50"
          >
            Refresh
          </button>
          <button
            type="button"
            onClick={() => void handleExtract()}
            disabled={triggering}
            className="rounded-lg bg-accent px-2.5 py-1 text-[11px] font-medium text-surface hover:bg-accent-hover disabled:opacity-60"
          >
            {triggering ? "Queueing..." : "Extract fields"}
          </button>
        </div>
      </div>

      {notice && <p className="text-[11px] text-accent">{notice}</p>}
      {error && <p className="text-[11px] text-danger-ink">{error}</p>}
      {!loading && items.length === 0 && !error && (
        <p className="text-[11px] text-ink-muted">No structured extraction yet.</p>
      )}

      <div className="space-y-3">
        {items.map((item) => {
          const eff = item.effective_data ?? {};
          const lineItems = eff.line_items ?? [];
          return (
            <article
              key={item.extraction_id}
              className="space-y-2.5 rounded-xl border border-border-solid bg-surface p-3.5 text-xs"
            >
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge
                  variant={
                    item.status === "failed" ? "danger" : item.needs_review ? "warning" : "verified"
                  }
                  label={item.document_type}
                />
                <span className="text-[11px] text-ink-muted tabular-nums">
                  p.{item.start_page}-{item.end_page}
                </span>
                <span className="font-mono text-[10px] text-ink-muted">{item.model_id}</span>
                {item.escalated && <StatusBadge variant="warning" label="Escalated" />}
                {item.composite_confidence !== null && (
                  <span className="text-[11px] text-ink-muted tabular-nums">
                    Conf {(item.composite_confidence * 100).toFixed(0)}%
                  </span>
                )}
                <span className="text-[11px] text-ink-muted tabular-nums">
                  ${item.estimated_cost_usd}
                </span>
              </div>

              {item.error_code && (
                <p className="font-mono text-[11px] text-danger-ink">
                  {item.error_code}: {item.error_message}
                </p>
              )}

              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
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
                onSaved={load}
              />

              {lineItems.length > 0 && (
                <div className="overflow-x-auto rounded-lg border border-border-solid">
                  <table className="w-full border-collapse text-left text-[11px]">
                    <thead>
                      <tr className="border-b border-border-solid bg-canvas/70 font-semibold text-ink">
                        <th className="px-2.5 py-1.5">Description</th>
                        <th className="px-2.5 py-1.5">Qty</th>
                        <th className="px-2.5 py-1.5">Unit Price</th>
                        <th className="px-2.5 py-1.5">Amount</th>
                      </tr>
                    </thead>
                    <tbody>
                      {lineItems.map((row) => (
                        <tr
                          key={`${item.extraction_id}-li-${row.line_index}`}
                          className="border-b border-border-solid text-ink last:border-b-0"
                        >
                          <td className="px-2.5 py-1.5">{displayValue(row.description)}</td>
                          <td className="px-2.5 py-1.5 tabular-nums">
                            {displayValue(row.quantity ?? row.quantity_raw)}
                          </td>
                          <td className="px-2.5 py-1.5 tabular-nums">
                            {displayValue(row.unit_price ?? row.unit_price_raw)}
                          </td>
                          <td className="px-2.5 py-1.5 tabular-nums">
                            {displayValue(row.amount ?? row.amount_raw)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {item.grounding_results.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {item.grounding_results.map((ev) => (
                    <span
                      key={`${item.extraction_id}-${ev.field_name}-${ev.page_number}`}
                      className={`rounded-md border px-2 py-0.5 font-mono text-[10px] ${
                        ev.match_status === "missing"
                          ? "border-danger/35 text-danger-ink"
                          : "border-border-solid text-ink-muted"
                      }`}
                    >
                      {ev.field_name} p.{ev.page_number}: {ev.match_status}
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
