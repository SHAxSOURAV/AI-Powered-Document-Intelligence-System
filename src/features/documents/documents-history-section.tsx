"use client";

import { useMemo } from "react";
import { SearchResultsList, SearchToolbar } from "@/features/search/search-bar-panel";
import type { useDocumentSearch } from "@/features/search/use-document-search";
import { DocumentsTable } from "./documents-table";
import type { DocumentItem } from "./types";

interface DocumentsHistorySectionProps {
  allItems: DocumentItem[];
  historyItems: DocumentItem[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
  hasPrev: boolean;
  hasMore: boolean;
  loadingPage: boolean;
  selectedId: string | null;
  busyId: string | null;
  docSearch: ReturnType<typeof useDocumentSearch>;
  onOpenDocById: (docId: string) => void;
  onPageChange: (nextPage: number) => void;
  onPageSizeChange: (nextSize: number) => void;
  onInspect: (doc: DocumentItem) => void;
  onDownload: (doc: DocumentItem) => void;
  onRetry: (doc: DocumentItem) => void;
}

export function DocumentsHistorySection({
  allItems,
  historyItems,
  total,
  page,
  pageSize,
  totalPages,
  hasPrev,
  hasMore,
  loadingPage,
  selectedId,
  busyId,
  docSearch,
  onOpenDocById,
  onPageChange,
  onPageSizeChange,
  onInspect,
  onDownload,
  onRetry,
}: DocumentsHistorySectionProps) {
  const docById = useMemo(() => new Map(allItems.map((doc) => [doc.document_id, doc])), [allItems]);
  const hasSearchActive = docSearch.result !== null || docSearch.error !== null;

  return (
    <DocumentsTable
      items={historyItems}
      total={total}
      page={page}
      pageSize={pageSize}
      totalPages={totalPages}
      hasPrev={hasPrev}
      hasMore={hasMore}
      loadingPage={loadingPage}
      selectedId={selectedId}
      busyId={busyId}
      searchCountLabel={
        docSearch.result
          ? `${docSearch.result.returned} match${docSearch.result.returned === 1 ? "" : "es"}`
          : null
      }
      searchToolbar={
        <SearchToolbar
          filters={docSearch.filters}
          advancedOpen={docSearch.advancedOpen}
          loading={docSearch.loading}
          hasActiveSearch={hasSearchActive}
          onToggleAdvanced={() => docSearch.setAdvancedOpen((prev) => !prev)}
          onChangeFilter={docSearch.updateFilter}
          onSubmit={() => void docSearch.runSearch()}
          onResetFilters={docSearch.resetFiltersOnly}
          onClearAll={docSearch.clearSearch}
        />
      }
      searchResults={
        hasSearchActive ? (
          <SearchResultsList
            result={docSearch.result}
            error={docSearch.error}
            loadingMore={docSearch.loadingMore}
            docById={docById}
            onView={onOpenDocById}
            onLoadMore={() => void docSearch.loadMore()}
            onClearSearch={docSearch.clearSearch}
          />
        ) : null
      }
      onPageChange={onPageChange}
      onPageSizeChange={onPageSizeChange}
      onInspect={onInspect}
      onDownload={onDownload}
      onRetry={onRetry}
    />
  );
}
