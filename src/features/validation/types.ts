export interface ValidationErrorItem {
  error_id: string;
  document_id: string;
  extraction_id: string | null;
  rule_code: string;
  severity: "ERROR" | "WARNING" | "INFO";
  field: string | null;
  expected: string | null;
  actual: string | null;
  delta: string | null;
  candidate_doc_ids: string[];
  message: string;
  resolution_status: "OPEN" | "RESOLVED" | "DISMISSED";
  resolved_by: string | null;
  resolution_reason: string | null;
}

export interface ValidationErrorListResponse {
  document_id: string;
  review_status: string;
  needs_review: boolean;
  open_errors: number;
  open_warnings: number;
  items: ValidationErrorItem[];
}

export interface RevisionItem {
  revision_id: string;
  extraction_id: string;
  field_path: string;
  old_value: string | null;
  new_value: string | null;
  edited_by: string;
  reason: string;
  created_at: string | null;
}

export interface RevisionListResponse {
  document_id: string;
  items: RevisionItem[];
}

export type CrossVerifyMode = "PDF_TO_PDF" | "PDF_TO_EXCEL" | "DOC_TO_DOC" | "DOC_TO_SHEET";

export interface CrossVerifyCandidate {
  document_id: string;
  original_filename: string;
  file_kind: string;
  status: string;
  review_status: string | null;
  extraction_count: number;
  invoice_count: number;
  document_group: "document" | "sheet";
  ready: boolean;
}

export interface CrossVerifyCandidatesResponse {
  items: CrossVerifyCandidate[];
}

export interface CrossVerifySideSummary {
  invoice_number: string | null;
  supplier_name: string | null;
  invoice_date: string | null;
  currency: string | null;
  total: string | null;
}

export interface CrossVerifyPair {
  pair_key: string;
  outcome: string;
  source_extraction_id?: string | null;
  target_extraction_id?: string | null;
  source_summary?: CrossVerifySideSummary | null;
  target_summary?: CrossVerifySideSummary | null;
  match_score: string;
  field_diffs: Array<{
    field: string;
    source_value: string | null;
    target_value: string | null;
    delta: string | null;
    status: string;
  }>;
}

export interface CrossVerifyResult {
  verification_id: string;
  mode: CrossVerifyMode;
  source_document_id: string;
  target_document_id: string;
  status: string;
  tolerance: string;
  match_score: string;
  summary: Record<string, number>;
  pairs: CrossVerifyPair[];
}
