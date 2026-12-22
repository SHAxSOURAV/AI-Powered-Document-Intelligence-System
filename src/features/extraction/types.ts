export interface ExtractionLineItem {
  line_index: number;
  description: string | null;
  quantity_raw: string | null;
  quantity: string | null;
  unit_price_raw: string | null;
  unit_price: string | null;
  amount_raw: string | null;
  amount: string | null;
  page_number: number | null;
}

export interface ExtractionEvidence {
  field_name: string;
  page_number: number;
  source_quote: string;
  match_status: "exact" | "normalized" | "missing";
  score: number;
}

export interface ExtractionEffectiveData {
  document_type?: string;
  invoice_number?: string | null;
  invoice_date?: string | null;
  invoice_date_raw?: string | null;
  supplier_name?: string | null;
  customer_name?: string | null;
  currency?: string | null;
  subtotal?: string | null;
  tax?: string | null;
  discount?: string | null;
  total?: string | null;
  business_key?: string | null;
  line_items?: ExtractionLineItem[];
}

export interface ExtractionItem {
  extraction_id: string;
  document_id: string;
  chunk_index: number;
  start_page: number;
  end_page: number;
  document_type: string;
  status: string;
  model_id: string;
  prompt_version: string;
  escalated: boolean;
  composite_confidence: number | null;
  needs_review: boolean;
  warnings: Array<{ code?: string; [key: string]: unknown }>;
  effective_data: ExtractionEffectiveData;
  grounding_results: ExtractionEvidence[];
  uncertainty_notes: string[];
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  latency_ms: number;
  estimated_cost_usd: string;
  stop_reason: string | null;
  error_code: string | null;
  error_message: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface ExtractionListResponse {
  document_id: string;
  page: number;
  page_size: number;
  total: number;
  has_more: boolean;
  items: ExtractionItem[];
}

export interface ExtractTriggerResponse {
  document_id: string;
  status: string;
  job_id: string | null;
}
