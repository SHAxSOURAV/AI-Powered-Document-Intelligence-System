"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/features/auth/auth-provider";
import { StatusBadge } from "@/features/auth/status-badge";
import { AuthApiError } from "@/features/auth/types";
import { SearchBarPanel } from "@/features/search/search-bar-panel";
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
import type {
  DocumentItem,
  DocumentPagesResponse,
  DocumentProgressEvent,
  UploadBatchResponse,
} from "./types";
import { UploadZone } from "./upload-zone";
import { applyProgressPatch, useDocumentEvents } from "./use-document-events";

export function DocumentsWorkspace() {
  const { user, accessToken, isLoading, refreshSession } = useAuth();
  const [items, setItems] = useState<DocumentItem[]>([]);
  const [uploading, setUploading] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<UploadBatchResponse | null>(null);
  const [recentUploadIds, setRecentUploadIds] = useState<string[]>([]);
  const [selectedDoc, setSelectedDoc] = useState<DocumentItem | null>(null);
  const [pagesData, setPagesData] = useState<DocumentPagesResponse | null>(null);
  const [loadingPages, setLoadingPages] = useState(false);
  const [extractionSignal, setExtractionSignal] = useState(0);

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
    setError(null);
    try {
      const res = await withAuthRetry((token) => listDocuments(token));
      if (res) {
        setItems(res.items);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents.");
    }
  }, [withAuthRetry]);

  useEffect(() => {
    if (!isLoading && user) {
      void loadList();
    }
  }, [isLoading, user, loadList]);

  const hasActive = items.some((d) => d.status === "queued" || d.status === "processing");

  const handleProgressEvent = useCallback(
    (patch: DocumentProgressEvent) => {
      setItems((prev) =>
        prev.map((item) =>
          item.document_id === patch.document_id ? applyProgressPatch(item, patch) : item,
        ),
      );
      if (
        patch.document_id === selectedDoc?.document_id &&
        (patch.extraction_status === "completed" || patch.extraction_status === "dead_letter")
      ) {
        setExtractionSignal((n) => n + 1);
      }
    },
    [selectedDoc?.document_id],
  );

  const handleSnapshotEvent = useCallback((patches: DocumentProgressEvent[]) => {
    const byId = new Map(patches.map((p) => [p.document_id, p]));
    setItems((prev) =>
      prev.map((item) => {
        const patch = byId.get(item.document_id);
        return patch ? applyProgressPatch(item, patch) : item;
      }),
    );
  }, []);

  useDocumentEvents({
    enabled: Boolean(user) && !isLoading && (hasActive || selectedDoc !== null),
    getToken,
    refreshSession,
    onProgress: handleProgressEvent,
    onSnapshot: handleSnapshotEvent,
    onFallbackSync: () => {
      void loadList();
    },
  });

  const handleUpload = async (files: File[]) => {
    setUploading(true);
    setError(null);
    try {
      const result = await withAuthRetry((token) => uploadDocuments(token, files));
      if (result) {
        setLastResult(result);
        const newIds = result.documents.map((d) => d.document_id);
        setRecentUploadIds((prev) => Array.from(new Set([...prev, ...newIds])));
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

  const recentIdSet = new Set(recentUploadIds);
  const recentDocs = items.filter((d) => recentIdSet.has(d.document_id));
  const historyDocs = items.filter((d) => !recentIdSet.has(d.document_id));

  const handleUploadAgain = () => {
    setRecentUploadIds([]);
    setLastResult(null);
  };

  return (
    <div className="w-full space-y-5 self-start">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-ink">Documents</h1>
          <p className="text-xs text-ink-muted">Upload, track, and inspect parsed output.</p>
        </div>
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
        uploadedDocs={recentDocs}
        lastResult={lastResult}
        busyId={busyId}
        onUpload={handleUpload}
        onUploadAgain={handleUploadAgain}
        onInspect={(doc) => void handleInspect(doc)}
        onDownload={(doc) => void handleDownload(doc)}
        onRetry={(doc) => void handleRetry(doc)}
      />
      <SearchBarPanel
        documents={items}
        getToken={getToken}
        onSelectDocumentId={(docId) => {
          const match = items.find((d) => d.document_id === docId);
          if (match) return void handleInspect(match);
          void withAuthRetry((token) => fetchDocumentStatus(token, docId))
            .then((fetched) => (fetched ? handleInspect(fetched) : undefined))
            .catch((err) =>
              setError(err instanceof Error ? err.message : "Could not open document."),
            );
        }}
      />
      <DocumentsTable
        items={historyDocs}
        selectedId={selectedDoc?.document_id ?? null}
        busyId={busyId}
        onInspect={(doc) => void handleInspect(doc)}
        onDownload={(doc) => void handleDownload(doc)}
        onRetry={(doc) => void handleRetry(doc)}
      />
      {selectedDoc && (
        <PageInspector
          doc={selectedDoc}
          data={pagesData}
          loading={loadingPages}
          extractionSignal={extractionSignal}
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
