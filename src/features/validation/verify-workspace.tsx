"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/features/auth/auth-provider";
import { StatusBadge } from "@/features/auth/status-badge";
import { AuthApiError } from "@/features/auth/types";
import { listDocuments } from "@/features/documents/api";
import type { DocumentItem } from "@/features/documents/types";
import { CrossVerifyPanel } from "./cross-verify-panel";

export function VerifyWorkspace() {
  const { user, accessToken, isLoading, refreshSession } = useAuth();
  const [items, setItems] = useState<DocumentItem[]>([]);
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
        const res = await listDocuments(token);
        setItems(res.items);
      } catch (err) {
        if (err instanceof AuthApiError && err.status === 401) {
          token = await refreshSession();
          if (!token) return;
          const res = await listDocuments(token);
          setItems(res.items);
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
      <section className="glass-chrome mx-auto w-full max-w-md rounded-2xl p-6 text-center">
        <h1 className="text-lg font-semibold text-ink">Sign in required</h1>
        <p className="mt-1.5 text-xs text-ink-muted">Authenticate to compare documents.</p>
        <Link
          href="/login"
          className="mt-4 inline-flex items-center justify-center rounded-xl bg-accent px-4 py-2 text-xs font-medium text-surface hover:bg-accent-hover"
        >
          Sign in
        </Link>
      </section>
    );
  }

  return (
    <div className="w-full space-y-5 self-start">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">Verify</h1>
        <p className="text-xs text-ink-muted">Compare invoices across PDFs and sheets.</p>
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

      {!loadingList && items.length < 2 ? (
        <div className="data-surface rounded-2xl px-6 py-10 text-center">
          <p className="text-sm font-medium text-ink">Need at least two files</p>
          <p className="mt-1 text-xs text-ink-muted">
            Upload a PDF and a matching sheet or invoice to compare.
          </p>
          <Link
            href="/documents"
            className="mt-4 inline-flex items-center justify-center rounded-xl bg-accent px-4 py-2 text-xs font-medium text-surface hover:bg-accent-hover"
          >
            Go to Documents
          </Link>
        </div>
      ) : (
        <CrossVerifyPanel items={items} getToken={getToken} />
      )}
    </div>
  );
}
