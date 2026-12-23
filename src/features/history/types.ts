export interface HistoryVerificationItem {
  verification_id: string;
  mode: string;
  source_document_id: string;
  target_document_id: string;
  source_filename: string;
  target_filename: string;
  status: string;
  tolerance: string;
  match_score: string;
  summary: Record<string, number>;
  created_at: string | null;
}

export interface HistoryRevisionItem {
  revision_id: string;
  document_id: string;
  document_filename: string;
  field_path: string;
  old_value: string | null;
  new_value: string | null;
  edited_by: string;
  reason: string;
  created_at: string | null;
}

export interface HistoryJobItem {
  job_id: string;
  status: string;
  total_documents: number;
  completed_documents: number;
  failed_documents: number;
  filenames: string[];
  created_at: string | null;
  updated_at: string | null;
}

export interface HistoryResponse {
  verifications: HistoryVerificationItem[];
  revisions: HistoryRevisionItem[];
  jobs: HistoryJobItem[];
}
