export interface AcceptedDocument {
  document_id: string;
  original_filename: string;
  file_kind: string;
  status: string;
  duplicate_of_document_id: string | null;
  warnings: string[];
}

export interface RejectedDocument {
  original_filename: string;
  error_code: string;
  message: string;
}

export interface UploadBatchResponse {
  job_id: string;
  status: string;
  accepted_count: number;
  rejected_count: number;
  documents: AcceptedDocument[];
  rejected: RejectedDocument[];
}

export interface DocumentItem {
  document_id: string;
  job_id: string;
  original_filename: string;
  file_kind: string;
  file_size_bytes: number;
  status: string;
  total_pages: number;
  processed_pages: number;
  failed_pages: number;
  total_sheets: number;
  warnings: string[];
  error_code: string | null;
  review_status?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentSummary {
  total: number;
  done: number;
  active: number;
  issues: number;
}

export interface DocumentListResponse {
  items: DocumentItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  has_more: boolean;
  has_prev: boolean;
  summary: DocumentSummary;
}

export interface PageWarning {
  code?: string;
  [key: string]: unknown;
}

export interface DocumentPageItem {
  _id: string;
  document_id: string;
  page_number: number;
  source_type: string;
  routing_decision: string;
  status: string;
  text: string;
  tables: string[][][];
  ocr_confidence: number | null;
  quality_metrics: {
    blur_score: number;
    skew_angle: number;
    is_low_quality: boolean;
    preprocessing_applied: string[];
  } | null;
  warnings: PageWarning[];
  error_code: string | null;
  error_message: string | null;
  processing_ms: number;
}

export interface DocumentSheetItem {
  _id: string;
  document_id: string;
  sheet_index: number;
  sheet_name: string;
  status: string;
  is_hidden: boolean;
  detected_header_row: number | null;
  columns: string[];
  row_count: number;
  encoding: string | null;
  delimiter: string | null;
  warnings: PageWarning[];
  error_code: string | null;
  processing_ms: number;
}

export interface DocumentPagesResponse {
  document_id: string;
  page: number;
  page_size: number;
  total_pages_stored: number;
  has_more: boolean;
  pages: DocumentPageItem[];
  sheets: DocumentSheetItem[];
}

export interface DownloadUrlResponse {
  document_id: string;
  url: string;
  expires_in: number;
}

export interface ReprocessResponse {
  document_id: string;
  status: string;
  queued_pages: number[] | null;
  job_id: string | null;
}

export interface SheetRowItem {
  sheet_index: number;
  row_number: number;
  data: Record<string, string | null>;
}

export interface SheetRowsResponse {
  document_id: string;
  sheet_index: number;
  sheet_name: string;
  columns: string[];
  page: number;
  page_size: number;
  total_rows: number;
  has_more: boolean;
  rows: SheetRowItem[];
}

export interface DocumentProgressEvent {
  document_id: string;
  status?: string;
  current_stage?: string | null;
  extraction_status?: string | null;
  total_units?: number;
  processed_units?: number;
  failed_units?: number;
  total_sheets?: number;
  error_code?: string | null;
}

export interface DocumentSnapshotEvent {
  items: DocumentProgressEvent[];
}
