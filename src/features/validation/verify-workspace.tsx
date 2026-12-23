"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/features/auth/auth-provider";
import { StatusBadge } from "@/features/auth/status-badge";
import { AuthApiError } from "@/features/auth/types";
import { GlassCard } from "@/vendor/liquid-glass";
import { fetchCrossVerifyCandidates } from "./api";
import { CrossVerifyPanel } from "./cross-verify-panel";
import type { CrossVerifyCandidate } from "./types";

export function VerifyWorkspace() {
  const { user, accessToken, isLoading, refreshSession } = useAuth();
  const [candidates, setCandidates] = useState<CrossVerifyCandidate[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loadingList, setLoadingList] = useState(false);

  const getToken = useCallback(async (): Promise<string | null> => {
    if (accessToken) return accessToken;
    return refreshSession();
  }, [accessToken, refreshSession]);

  const load = useCallback(async () => {
    setLoadingList(true);
    setError(null);
    try {
      let token = await getToken();
      if (!token) return;
      try {
        const res = await fetchCrossVerifyCandidates(token);
        setCandidates(res.items);
      } catch (err) {
        if (err instanceof AuthApiError && err.status === 401) {
          token = await refreshSession();
          if (!token) return;
          const res = await fetchCrossVerifyCandidates(token);
          setCandidates(res.items);
        } else {
          throw err;
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents.");
    } finally {
      setLoadingList(false);
    }
  }, [getToken, refreshSession]);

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
        <p className="mt-1.5 text-xs text-ink-muted">Authenticate to compare documents.</p>
        <Link
          href="/login"
          className="mt-4 inline-flex items-center justify-center rounded-xl bg-accent px-4 py-2 text-xs font-medium text-surface hover:bg-accent-hover"
        >
          Sign in
        </Link>
      </GlassCard>
    );
  }

  const readyCount = candidates.filter((c) => c.ready).length;

  return (
    <div className="w-full space-y-5 self-start">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">Verify</h1>
        <p className="text-xs text-ink-muted">Compare invoices across PDFs, images, and sheets.</p>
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

      {loadingList ? (
        <div className="data-surface rounded-2xl px-6 py-8 text-center text-xs text-ink-muted">
          Loading invoice files...
        </div>
      ) : readyCount < 2 ? (
        <div className="data-surface rounded-2xl px-6 py-10 text-center">
          <p className="text-sm font-medium text-ink">Need at least two invoice files</p>
          <p className="mt-1 text-xs text-ink-muted">
            Upload two invoices or a sheet to run cross-verification.
          </p>
          <Link
            href="/documents"
            className="mt-4 inline-flex items-center justify-center rounded-xl bg-accent px-4 py-2 text-xs font-medium text-surface hover:bg-accent-hover"
          >
            Go to Documents
          </Link>
        </div>
      ) : (
        <CrossVerifyPanel candidates={candidates} getToken={getToken} />
      )}
    </div>
  );
}
