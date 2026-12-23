"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/features/auth/auth-provider";
import { StatusBadge } from "@/features/auth/status-badge";
import { AuthApiError } from "@/features/auth/types";
import { GlassCard, GlassLens } from "@/vendor/liquid-glass";
import { fetchHistory, retryFailedJob } from "./api";
import { JobsHistoryList, RevisionsHistoryList, VerificationsHistoryList } from "./history-lists";
import type { HistoryResponse } from "./types";

type HistoryTab = "verifications" | "revisions" | "jobs";

export function HistoryWorkspace() {
  const { user, accessToken, isLoading, refreshSession } = useAuth();
  const [tab, setTab] = useState<HistoryTab>("verifications");
  const [data, setData] = useState<HistoryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [retryingJobId, setRetryingJobId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      let token = accessToken || (await refreshSession());
      if (!token) return;
      try {
        setData(await fetchHistory(token));
      } catch (err) {
        if (err instanceof AuthApiError && err.status === 401) {
          token = await refreshSession();
          if (!token) return;
          setData(await fetchHistory(token));
        } else {
          throw err;
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load history.");
    } finally {
      setLoading(false);
    }
  }, [accessToken, refreshSession]);

  const handleRetryFailed = useCallback(
    async (jobId: string) => {
      setRetryingJobId(jobId);
      setError(null);
      setNotice(null);
      try {
        let token = accessToken || (await refreshSession());
        if (!token) return;
        let result: Awaited<ReturnType<typeof retryFailedJob>>;
        try {
          result = await retryFailedJob(token, jobId);
        } catch (err) {
          if (err instanceof AuthApiError && err.status === 401) {
            token = await refreshSession();
            if (!token) return;
            result = await retryFailedJob(token, jobId);
          } else {
            throw err;
          }
        }
        if (result.queued_count > 0) {
          setNotice(`Queued ${result.queued_count} failed document(s) for retry.`);
        } else if (result.skipped.length > 0) {
          setNotice("No documents queued. Active jobs were skipped.");
        } else {
          setNotice("No failed documents found in this job.");
        }
        await load();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to retry job.");
      } finally {
        setRetryingJobId(null);
      }
    },
    [accessToken, refreshSession, load],
  );

  useEffect(() => {
    if (!isLoading && user) {
      void load();
    }
  }, [isLoading, user, load]);

  if (isLoading) {
    return (
      <div className="data-surface mx-auto max-w-md rounded-2xl p-6 text-center text-sm text-ink-muted">
        Checking session...
      </div>
    );
  }

  if (!user) {
    return (
      <GlassCard
        blur={6}
        tint={0.82}
        optics={{ borderColor: "#0f172a", borderAlpha: 0.08, borderWidth: 1, bendDepth: 0.45 }}
        className="relative mx-auto w-full max-w-md rounded-2xl p-6 text-center"
      >
        <h1 className="text-lg font-semibold text-ink">Sign in required</h1>
        <p className="mt-1.5 text-xs text-ink-muted">Authenticate to view activity history.</p>
        <Link
          href="/login"
          className="mt-4 inline-flex items-center justify-center rounded-xl bg-accent px-4 py-2 text-xs font-medium text-surface hover:bg-accent-hover"
        >
          Sign in
        </Link>
      </GlassCard>
    );
  }

  const tabs: Array<{ id: HistoryTab; label: string; count: number }> = [
    { id: "verifications", label: "Cross-checks", count: data?.verifications.length ?? 0 },
    { id: "revisions", label: "Edits", count: data?.revisions.length ?? 0 },
    { id: "jobs", label: "Upload jobs", count: data?.jobs.length ?? 0 },
  ];

  return (
    <div className="w-full space-y-5 self-start">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">History</h1>
        <p className="text-xs text-ink-muted">Past cross-checks, manual edits, and upload jobs.</p>
      </div>

      {error && (
        <div
          role="alert"
          className="data-surface flex items-center gap-2 rounded-xl border-danger/35 px-4 py-2.5"
        >
          <StatusBadge variant="danger" label="Error" />
          <span className="text-xs text-danger-ink">{error}</span>
        </div>
      )}

      {notice && (
        <div
          role="status"
          className="data-surface flex items-center gap-2 rounded-xl border-verified/35 px-4 py-2.5"
        >
          <StatusBadge variant="verified" label="Queued" />
          <span className="text-xs text-ink">{notice}</span>
        </div>
      )}

      <div className="max-w-full overflow-x-auto">
        <div
          role="tablist"
          data-glass-host=""
          aria-label="History sections"
          className="relative isolate inline-flex flex-nowrap items-center gap-1 rounded-full bg-ink/[0.06] p-1"
        >
          <GlassLens value={tab} orientation="horizontal" />
          {tabs.map((item) => {
            const selected = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={selected}
                onClick={() => setTab(item.id)}
                className={`relative inline-flex h-8 shrink-0 cursor-pointer items-center gap-1.5 rounded-full px-2.5 text-xs font-medium whitespace-nowrap transition-colors select-none [[data-glass-moving]_&]:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent sm:px-3 ${
                  selected
                    ? "text-ink [[data-glass-traveling]_&]:text-ink-muted"
                    : "text-ink-muted hover:text-ink"
                }`}
              >
                {selected && (
                  <span
                    aria-hidden="true"
                    data-glass-highlight=""
                    className="absolute inset-0 rounded-full bg-surface shadow-xs [[data-glass-moving]_&]:opacity-0"
                  />
                )}
                <span className="relative z-20">{item.label}</span>
                <span className="relative z-20 rounded-md bg-canvas px-1.5 py-0.5 text-[10px] text-ink-muted tabular-nums">
                  {item.count}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <section aria-label="History records" className="data-surface overflow-hidden rounded-2xl">
        {loading && !data ? (
          <div className="px-6 py-10 text-center text-xs text-ink-muted">Loading history...</div>
        ) : tab === "verifications" ? (
          <VerificationsHistoryList items={data?.verifications ?? []} />
        ) : tab === "revisions" ? (
          <RevisionsHistoryList items={data?.revisions ?? []} />
        ) : (
          <JobsHistoryList
            items={data?.jobs ?? []}
            retryingJobId={retryingJobId}
            onRetryFailed={(id) => void handleRetryFailed(id)}
          />
        )}
      </section>
    </div>
  );
}
