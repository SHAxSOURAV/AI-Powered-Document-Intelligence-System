"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { listDocuments } from "./api";
import type { DocumentItem, DocumentSummary } from "./types";

interface UseDocumentsListOptions {
  enabled: boolean;
  withAuthRetry: <T>(operation: (token: string) => Promise<T>) => Promise<T | null>;
  onError: (message: string | null) => void;
}

export function useDocumentsList({ enabled, withAuthRetry, onError }: UseDocumentsListOptions) {
  const [items, setItems] = useState<DocumentItem[]>([]);
  const [summary, setSummary] = useState<DocumentSummary | null>(null);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(5);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const [hasPrev, setHasPrev] = useState(false);
  const [loadingPage, setLoadingPage] = useState(false);
  const pageStateRef = useRef({ page: 1, pageSize: 5 });

  const loadList = useCallback(
    async (targetPage?: number, targetSize?: number) => {
      const nextPage = targetPage ?? pageStateRef.current.page;
      const nextSize = targetSize ?? pageStateRef.current.pageSize;
      setLoadingPage(true);
      onError(null);
      try {
        const res = await withAuthRetry((token) => listDocuments(token, nextPage, nextSize));
        if (res) {
          pageStateRef.current = { page: res.page, pageSize: res.page_size };
          setItems(res.items);
          setSummary(res.summary);
          setTotal(res.total);
          setPage(res.page);
          setPageSize(res.page_size);
          setTotalPages(res.total_pages);
          setHasMore(res.has_more);
          setHasPrev(res.has_prev);
        }
      } catch (err) {
        onError(err instanceof Error ? err.message : "Failed to load documents.");
      } finally {
        setLoadingPage(false);
      }
    },
    [onError, withAuthRetry],
  );

  useEffect(() => {
    if (enabled) {
      void loadList(1, pageStateRef.current.pageSize);
    }
  }, [enabled, loadList]);

  return {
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
  };
}
