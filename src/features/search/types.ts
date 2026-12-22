export type SearchMode = "hybrid" | "keyword" | "semantic" | "filter";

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
  minTotal?: string;
  maxTotal?: string;
  limit?: number;
}
