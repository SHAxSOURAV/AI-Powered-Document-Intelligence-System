"use client";

import { CheckCircle2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import { AuthApiError } from "@/features/auth/types";
import {
  fetchRevisions,
  fetchValidationErrors,
  resolveValidationError,
  runDocumentValidation,
} from "./api";
import type { RevisionItem, ValidationErrorItem } from "./types";
import { formatFieldLabel, formatIssueMessage, formatRuleLabel } from "./validation-labels";

interface ValidationPanelProps {
  documentId: string;
  refreshSignal?: number;
  getToken: () => Promise<string | null>;
  refreshSession: () => Promise<string | null>;
}

export function ValidationPanel({
  documentId,
  refreshSignal = 0,
  getToken,
  refreshSession,
}: ValidationPanelProps) {
  const [errors, setErrors] = useState<ValidationErrorItem[]>([]);
  const [revisions, setRevisions] = useState<RevisionItem[]>([]);
  const [status, setStatus] = useState("verified");
  const [loading, setLoading] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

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
    try {
      const [errRes, revRes] = await Promise.all([
        runWithRetry((t) => fetchValidationErrors(t, documentId)),
        runWithRetry((t) => fetchRevisions(t, documentId)),
      ]);
      if (errRes) {
        setErrors(errRes.items);
        setStatus(errRes.review_status);
      }
      if (revRes) {
        setRevisions(revRes.items);
      }
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Failed to load validation.");
    } finally {
      setLoading(false);
    }
  }, [documentId, runWithRetry]);

  useEffect(() => {
    void refreshSignal;
    void load();
  }, [load, refreshSignal]);

  const handleValidate = async () => {
    setLoading(true);
    setMsg(null);
    try {
      await runWithRetry((t) => runDocumentValidation(t, documentId));
      await load();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Validation failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleDismiss = async (errorId: string) => {
    setMsg(null);
    try {
      await runWithRetry((t) =>
        resolveValidationError(t, documentId, errorId, "DISMISSED", "Reviewed and dismissed"),
      );
      await load();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Could not dismiss error.");
    }
  };

  return (
    <div className="space-y-3 border-t border-border-solid bg-surface px-5 py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h3 className="text-xs font-semibold text-ink">Checks</h3>
          {status === "needs_review" ? (
            <StatusBadge variant="danger" label="Needs review" />
          ) : (
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-success-ink">
              <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
              <span>Passed</span>
            </span>
          )}
        </div>
        <button
          type="button"
          disabled={loading}
          onClick={() => void handleValidate()}
          className="rounded-lg border border-border-solid bg-surface px-2.5 py-1 text-[11px] font-medium text-ink hover:border-border-strong disabled:opacity-50"
        >
          {loading ? "Checking..." : "Recheck"}
        </button>
      </div>

      {msg && <p className="text-[11px] text-danger-ink">{msg}</p>}

      {errors.length === 0 && !loading && (
        <p className="text-[11px] text-ink-muted">All checks passed.</p>
      )}

      {errors.length > 0 && (
        <ul className="space-y-1.5 text-[11px]">
          {errors.map((item) => {
            const fieldLabel = formatFieldLabel(item.field);
            return (
              <li
                key={item.error_id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border-solid bg-canvas/40 px-3 py-2"
              >
                <div className="space-y-0.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge
                      variant={
                        item.resolution_status !== "OPEN"
                          ? "verified"
                          : item.severity === "ERROR"
                            ? "danger"
                            : "warning"
                      }
                      label={formatRuleLabel(item.rule_code)}
                    />
                    {fieldLabel && (
                      <span className="text-[11px] font-medium text-ink-muted">{fieldLabel}</span>
                    )}
                    {item.delta && (
                      <span className="text-[11px] text-danger-ink tabular-nums">
                        diff {item.delta}
                      </span>
                    )}
                  </div>
                  <p className="text-ink">{formatIssueMessage(item)}</p>
                </div>
                {item.resolution_status === "OPEN" && (
                  <button
                    type="button"
                    onClick={() => void handleDismiss(item.error_id)}
                    className="rounded-md border border-border-solid bg-surface px-2 py-0.5 text-[10px] text-ink hover:border-border-strong"
                  >
                    Dismiss
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {revisions.length > 0 && (
        <div className="space-y-1 pt-1">
          <p className="text-[10px] font-semibold uppercase tracking-wide text-ink-muted">
            Revisions ({revisions.length})
          </p>
          <ul className="space-y-1 font-mono text-[10px] text-ink-muted">
            {revisions.slice(0, 5).map((rev) => (
              <li key={rev.revision_id}>
                {rev.field_path}: {rev.old_value ?? "null"} -&gt; {rev.new_value ?? "null"} (
                {rev.edited_by})
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
