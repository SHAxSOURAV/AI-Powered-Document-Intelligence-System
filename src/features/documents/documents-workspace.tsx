"use client";

import { RefreshCw } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/features/auth/auth-provider";
import { StatusBadge } from "@/features/auth/status-badge";
import { AuthApiError } from "@/features/auth/types";
import { SearchBarPanel } from "@/features/search/search-bar-panel";
import { CrossVerifyPanel } from "@/features/validation/cross-verify-panel";
import {
  fetchDocumentPages,
  fetchDocumentStatus,
  fetchDownloadUrl,
  listDocuments,
  reprocessDocument,
  uploadDocuments,
} from "./api";
import { DocumentsTable } from "./documents-table";
import { KpiStrip } from "./kpi-strip";
import { PageInspector } from "./page-inspector";
import type { DocumentItem, DocumentPagesResponse, UploadBatchResponse } from "./types";
import { UploadZone } from "./upload-zone";

export function DocumentsWorkspace() {
  const { user, accessToken, isLoading, refreshSession } = useAuth();
  const [items, setItems] = useState<DocumentItem[]>([]);
  const [fetching, setFetching] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<UploadBatchResponse | null>(null);
  const [selectedDoc, setSelectedDoc] = useState<DocumentItem | null>(null);
  const [pagesData, setPagesData] = useState<DocumentPagesResponse | null>(null);
  const [loadingPages, setLoadingPages] = useState(false);

  const getToken = useCallback(async (): Promise<string | null> => {
    if (accessToken) return accessToken;
    return refreshSession();
  }, [accessToken, refreshSession]);

  const withAuthRetry = useCallback(
    async <T,>(operation: (token: string) => Promise<T>): Promise<T | null> => {
      const token = await getToken();
      if (!token) return null;
      try {
        return await operation(token);
      } catch (err) {
        if (err instanceof AuthApiError && err.status === 401) {
          const fresh = await refreshSession();
          if (!fresh) return null;
          return operation(fresh);
        }
        throw err;
      }
    },
    [getToken, refreshSession],
  );

  const loadList = useCallback(async () => {
    setFetching(true);
    setError(null);
    try {
      const res = await withAuthRetry((token) => listDocuments(token));
      if (res) {
        setItems(res.items);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents.");
    } finally {
      setFetching(false);
    }
  }, [withAuthRetry]);

  useEffect(() => {
    if (!isLoading && user) {
      void loadList();
    }
  }, [isLoading, user, loadList]);

  useEffect(() => {
    const hasActive = items.some((d) => d.status === "queued" || d.status === "processing");
    if (!hasActive || !user) return;
    const timer = window.setInterval(() => {
      void loadList();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [items, user, loadList]);

  const handleUpload = async (files: File[]) => {
    setUploading(true);
    setError(null);
    try {
      const result = await withAuthRetry((token) => uploadDocuments(token, files));
      if (result) {
        setLastResult(result);
        await loadList();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleInspect = async (doc: DocumentItem, page = 1) => {
    setSelectedDoc(doc);
    setLoadingPages(true);
    if (page === 1) setPagesData(null);
    try {
      const data = await withAuthRetry((token) =>
        fetchDocumentPages(token, doc.document_id, page, 20),
      );
      if (data) {
        setPagesData(data);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load pages.");
    } finally {
      setLoadingPages(false);
    }
  };

  const handleDownload = async (doc: DocumentItem) => {
    setBusyId(doc.document_id);
    try {
      const res = await withAuthRetry((token) => fetchDownloadUrl(token, doc.document_id));
      if (res) {
        window.open(res.url, "_blank", "noopener,noreferrer");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open file.");
    } finally {
      setBusyId(null);
    }
  };

  const handleRetry = async (doc: DocumentItem, pageNumbers?: number[]) => {
    setBusyId(doc.document_id);
    try {
      const res = await withAuthRetry((token) =>
        reprocessDocument(token, doc.document_id, pageNumbers),
      );
      if (res) {
        await loadList();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Retry failed.");
    } finally {
      setBusyId(null);
    }
  };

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
        <p className="mt-1.5 text-xs text-ink-muted">Authenticate to upload and inspect files.</p>
        <Link
          href="/login"
          className="mt-4 inline-flex items-center justify-center rounded-xl bg-accent px-4 py-2 text-xs font-medium text-surface hover:bg-accent-hover"
        >
          Sign in
        </Link>
      </section>
    );
  }

  const activeAcceptedCount = lastResult
    ? items.filter(
        (d) =>
          d.job_id === lastResult.job_id && (d.status === "queued" || d.status === "processing"),
      ).length
    : 0;

  return (
    <div className="w-full space-y-5 self-start">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">Documents</h1>
          <p className="text-xs text-ink-muted">Upload, track, and inspect parsed output.</p>
        </div>
        <button
          type="button"
          onClick={() => void loadList()}
          disabled={fetching}
          className="inline-flex items-center gap-1.5 rounded-xl border border-border-solid bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:border-border-strong disabled:opacity-60"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${fetching ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          <span>Refresh</span>
        </button>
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

      <KpiStrip items={items} />
      <UploadZone
        uploading={uploading}
        lastResult={lastResult}
        activeAcceptedCount={activeAcceptedCount}
        onUpload={handleUpload}
        onDismissResult={() => setLastResult(null)}
      />
      <SearchBarPanel
        getToken={getToken}
        onSelectDocumentId={(docId) => {
          const match = items.find((d) => d.document_id === docId);
          if (match) {
            void handleInspect(match);
            return;
          }
          void (async () => {
            try {
              const fetched = await withAuthRetry((token) => fetchDocumentStatus(token, docId));
              if (fetched) await handleInspect(fetched);
            } catch (err) {
              setError(err instanceof Error ? err.message : "Could not open document.");
            }
          })();
        }}
      />
      <DocumentsTable
        items={items}
        selectedId={selectedDoc?.document_id ?? null}
        busyId={busyId}
        onInspect={(doc) => void handleInspect(doc)}
        onDownload={(doc) => void handleDownload(doc)}
        onRetry={(doc) => void handleRetry(doc)}
      />
      <CrossVerifyPanel items={items} getToken={getToken} />
      {selectedDoc && (
        <PageInspector
          doc={selectedDoc}
          data={pagesData}
          loading={loadingPages}
          getToken={getToken}
          refreshSession={refreshSession}
          onClose={() => setSelectedDoc(null)}
          onRetryPage={(pageNum) => void handleRetry(selectedDoc, [pageNum])}
          onChangePage={(nextPage) => void handleInspect(selectedDoc, nextPage)}
        />
      )}
    </div>
  );
}
