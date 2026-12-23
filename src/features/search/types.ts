export type SearchMode = "hybrid" | "keyword" | "semantic" | "filter";
export type SearchSortField = "relevance" | "invoice_date" | "total" | "created_at";

export interface SearchHit {
  chunk_id: string | null;
  document_id: string;
  extraction_id: string | null;
  chunk_type: string;
  page_number: number | null;
  score: number | null;
  invoice_number: string | null;
  supplier: string | null;
  customer: string | null;
  currency: string | null;
  status: string | null;
  document_type: string | null;
  invoice_date: string | null;
  total: string | null;
  snippet: string;
  highlights: string[];
  created_at: string | null;
}

export interface SearchResponse {
  items: SearchHit[];
  mode_used: SearchMode;
  cached: boolean;
  index_status: "ready" | "not_required" | "not_ready";
  next_cursor: string | null;
  returned: number;
}

export interface SearchQueryInput {
  q?: string;
  mode?: SearchMode;
  status?: string;
  currency?: string;
  supplier?: string;
  documentType?: string;
  dateFrom?: string;
  dateTo?: string;
  minTotal?: string;
  maxTotal?: string;
  sortBy?: SearchSortField;
  cursor?: string | null;
  dedupeByDocument?: boolean;
  limit?: number;
}

export interface SearchFiltersState {
  q: string;
  mode: SearchMode;
  status: string;
  currency: string;
  supplier: string;
  documentType: string;
  dateFrom: string;
  dateTo: string;
  minTotal: string;
  maxTotal: string;
  sortBy: SearchSortField;
  dedupeByDocument: boolean;
  limit: number;
}

export const DEFAULT_SEARCH_FILTERS: SearchFiltersState = {
  q: "",
  mode: "hybrid",
  status: "",
  currency: "",
  supplier: "",
  documentType: "",
  dateFrom: "",
  dateTo: "",
  minTotal: "",
  maxTotal: "",
  sortBy: "relevance",
  dedupeByDocument: true,
  limit: 20,
};

export function countActiveAdvancedFilters(f: SearchFiltersState): number {
  let count = 0;
  if (f.mode !== "hybrid") count += 1;
  if (f.status) count += 1;
  if (f.currency.trim()) count += 1;
  if (f.supplier.trim()) count += 1;
  if (f.documentType) count += 1;
  if (f.dateFrom) count += 1;
  if (f.dateTo) count += 1;
  if (f.minTotal.trim()) count += 1;
  if (f.maxTotal.trim()) count += 1;
  if (f.sortBy !== "relevance") count += 1;
  if (!f.dedupeByDocument) count += 1;
  if (f.limit !== 20) count += 1;
  return count;
}
