"use client";

import { useCallback, useState } from "react";
import { searchDocuments } from "./api";
import { DEFAULT_SEARCH_FILTERS, type SearchFiltersState, type SearchResponse } from "./types";

export function useDocumentSearch(getToken: () => Promise<string | null>) {
  const [filters, setFilters] = useState<SearchFiltersState>(DEFAULT_SEARCH_FILTERS);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SearchResponse | null>(null);

  const updateFilter = useCallback(
    <K extends keyof SearchFiltersState>(key: K, value: SearchFiltersState[K]) => {
      setFilters((prev) => ({ ...prev, [key]: value }));
    },
    [],
  );

  const runSearch = useCallback(
    async (override?: Partial<SearchFiltersState>) => {
      const next = override ? { ...filters, ...override } : filters;
      if (override) setFilters(next);
      setLoading(true);
      setError(null);
      try {
        const token = await getToken();
        if (!token) {
          setError("Session expired. Sign in again.");
          return;
        }
        const data = await searchDocuments(token, {
          q: next.mode === "filter" ? undefined : next.q,
          mode: next.mode,
          status: next.status || undefined,
          currency: next.currency,
          supplier: next.supplier,
          documentType: next.documentType || undefined,
          dateFrom: next.dateFrom || undefined,
          dateTo: next.dateTo || undefined,
          minTotal: next.minTotal,
          maxTotal: next.maxTotal,
          sortBy: next.sortBy,
          dedupeByDocument: next.dedupeByDocument,
          limit: next.limit,
        });
        setResult(data);
        setAdvancedOpen(true);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Search failed.");
        setAdvancedOpen(true);
      } finally {
        setLoading(false);
      }
    },
    [filters, getToken],
  );

  const loadMore = useCallback(async () => {
    if (!result?.next_cursor || loadingMore) return;
    setLoadingMore(true);
    setError(null);
    try {
      const token = await getToken();
      if (!token) {
        setError("Session expired. Sign in again.");
        return;
      }
      const nextPage = await searchDocuments(token, {
        q: filters.mode === "filter" ? undefined : filters.q,
        mode: filters.mode,
        status: filters.status || undefined,
        currency: filters.currency,
        supplier: filters.supplier,
        documentType: filters.documentType || undefined,
        dateFrom: filters.dateFrom || undefined,
        dateTo: filters.dateTo || undefined,
        minTotal: filters.minTotal,
        maxTotal: filters.maxTotal,
        sortBy: filters.sortBy,
        cursor: result.next_cursor,
        dedupeByDocument: filters.dedupeByDocument,
        limit: filters.limit,
      });
      setResult((prev) =>
        prev
          ? {
              ...nextPage,
              items: [...prev.items, ...nextPage.items],
              returned: prev.items.length + nextPage.items.length,
            }
          : nextPage,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load more results.");
    } finally {
      setLoadingMore(false);
    }
  }, [filters, getToken, loadingMore, result]);

  const resetFiltersOnly = useCallback(() => {
    setFilters((prev) => ({ ...DEFAULT_SEARCH_FILTERS, q: prev.q }));
  }, []);

  const clearSearch = useCallback(() => {
    setFilters(DEFAULT_SEARCH_FILTERS);
    setAdvancedOpen(false);
    setResult(null);
    setError(null);
  }, []);

  return {
    filters,
    advancedOpen,
    setAdvancedOpen,
    loading,
    loadingMore,
    error,
    result,
    updateFilter,
    runSearch,
    loadMore,
    resetFiltersOnly,
    clearSearch,
  };
}
