import { AuthApiError } from "@/features/auth/types";
import { parseApiError } from "@/shared/api-error";
import type { HistoryResponse } from "./types";

function getBaseUrl(): string {
  const url = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!url) {
    throw new AuthApiError(0, "CONFIG_ERROR", "API base URL missing.");
  }
  return url.replace(/\/+$/, "");
}

export async function fetchHistory(token: string, limit = 50): Promise<HistoryResponse> {
  const res = await fetch(`${getBaseUrl()}/history?limit=${limit}`, {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    credentials: "include",
  });
  if (!res.ok) {
    throw await parseApiError(res, `HTTP ${res.status}`);
  }
  return (await res.json()) as HistoryResponse;
}

export interface JobReprocessFailedResponse {
  job_id: string;
  status: string;
  queued_count: number;
  queued_document_ids: string[];
  skipped: Array<{ document_id: string; error_code: string; message: string }>;
}

export async function retryFailedJob(
  token: string,
  jobId: string,
): Promise<JobReprocessFailedResponse> {
  const res = await fetch(`${getBaseUrl()}/jobs/${encodeURIComponent(jobId)}/reprocess-failed`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    credentials: "include",
  });
  if (!res.ok) {
    throw await parseApiError(res, `HTTP ${res.status}`);
  }
  return (await res.json()) as JobReprocessFailedResponse;
}
