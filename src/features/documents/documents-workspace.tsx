"use client";

import Link from "next/link";
import { useCallback, useState } from "react";
import { useAuth } from "@/features/auth/auth-provider";
import { StatusBadge } from "@/features/auth/status-badge";
import { AuthApiError } from "@/features/auth/types";
import { useDocumentSearch } from "@/features/search/use-document-search";
import { GlassCard } from "@/vendor/liquid-glass";
import {
  fetchDocumentPages,
  fetchDocumentStatus,
  fetchDownloadUrl,
  reprocessDocument,
  uploadDocuments,
} from "./api";
import { DocumentsHistorySection } from "./documents-history-section";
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
import { useDocumentsList } from "./use-documents-list";

export function DocumentsWorkspace() {
  const { user, accessToken, isLoading, refreshSession } = useAuth();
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

  const docSearch = useDocumentSearch(getToken);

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

  const {
    items,
    setItems,
    summary,
    page,
    pageSize,
    total,
    totalPages,
    hasMore,
    hasPrev,
    loadingPage,
    loadList,
  } = useDocumentsList({
    enabled: !isLoading && Boolean(user),
    withAuthRetry,
    onError: setError,
  });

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
    [selectedDoc?.document_id, setItems],
  );

  const handleSnapshotEvent = useCallback(
    (patches: DocumentProgressEvent[]) => {
      const byId = new Map(patches.map((p) => [p.document_id, p]));
      setItems((prev) =>
        prev.map((item) => {
          const patch = byId.get(item.document_id);
          return patch ? applyProgressPatch(item, patch) : item;
        }),
      );
    },
    [setItems],
  );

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
        await loadList(1, pageSize);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleInspect = async (doc: DocumentItem, targetPage = 1) => {
    setSelectedDoc(doc);
    setLoadingPages(true);
    if (targetPage === 1) setPagesData(null);
    try {
      const data = await withAuthRetry((token) =>
        fetchDocumentPages(token, doc.document_id, targetPage, 20),
      );
      if (data) setPagesData(data);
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
      if (res) window.open(res.url, "_blank", "noopener,noreferrer");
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
      if (res) await loadList();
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
      <GlassCard
        blur={6}
        tint={0.82}
        optics={{ borderColor: "#0f172a", borderAlpha: 0.08, borderWidth: 1, bendDepth: 0.45 }}
        className="relative mx-auto w-full max-w-md rounded-2xl p-6 text-center"
      >
        <h1 className="text-lg font-semibold text-ink">Sign in required</h1>
        <p className="mt-1.5 text-xs text-ink-muted">Authenticate to upload and inspect files.</p>
        <Link
          href="/login"
          className="mt-4 inline-flex items-center justify-center rounded-xl bg-accent px-4 py-2 text-xs font-medium text-surface hover:bg-accent-hover"
        >
          Sign in
        </Link>
      </GlassCard>
    );
  }

  const recentIdSet = new Set(recentUploadIds);
  const recentDocs = items.filter((d) => recentIdSet.has(d.document_id));
  const historyDocs = items.filter((d) => !recentIdSet.has(d.document_id));
  const openDocById = (docId: string) => {
    const match = items.find((d) => d.document_id === docId);
    if (match) return void handleInspect(match);
    void withAuthRetry((token) => fetchDocumentStatus(token, docId))
      .then((fetched) => (fetched ? handleInspect(fetched) : undefined))
      .catch((err) => setError(err instanceof Error ? err.message : "Could not open document."));
  };

  return (
    <div className="w-full space-y-5 self-start">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">Documents</h1>
        <p className="text-xs text-ink-muted">Upload, track, and inspect parsed output.</p>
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

      <UploadZone
        uploading={uploading}
        uploadedDocs={recentDocs}
        lastResult={lastResult}
        busyId={busyId}
        onUpload={handleUpload}
        onUploadAgain={() => {
          setRecentUploadIds([]);
          setLastResult(null);
        }}
        onInspect={(doc) => void handleInspect(doc)}
        onDownload={(doc) => void handleDownload(doc)}
        onRetry={(doc) => void handleRetry(doc)}
      />
      <KpiStrip items={items} summary={summary} />
      <DocumentsHistorySection
        allItems={items}
        historyItems={historyDocs}
        total={total}
        page={page}
        pageSize={pageSize}
        totalPages={totalPages}
        hasPrev={hasPrev}
        hasMore={hasMore}
        loadingPage={loadingPage}
        selectedId={selectedDoc?.document_id ?? null}
        busyId={busyId}
        docSearch={docSearch}
        onOpenDocById={openDocById}
        onPageChange={(nextPage) => void loadList(nextPage, pageSize)}
        onPageSizeChange={(nextSize) => void loadList(1, nextSize)}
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
