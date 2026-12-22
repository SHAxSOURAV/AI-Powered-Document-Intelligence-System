import { AuthApiError } from "@/features/auth/types";
import { parseApiError } from "@/shared/api-error";
import type { ExtractionListResponse, ExtractTriggerResponse } from "./types";

function getBaseUrl(): string {
  const url = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!url) {
    throw new AuthApiError(0, "CONFIG_ERROR", "API base URL missing.");
  }
  return url.replace(/\/+$/, "");
}

async function request<T>(path: string, token: string, init: RequestInit): Promise<T> {
  const res = await fetch(`${getBaseUrl()}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    credentials: "include",
  });
  if (!res.ok) {
    throw await parseApiError(res, `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

export function triggerExtraction(token: string, documentId: string) {
  return request<ExtractTriggerResponse>(`/documents/${documentId}/extract`, token, {
    method: "POST",
  });
}

export function fetchExtractions(token: string, documentId: string, page = 1, pageSize = 20) {
  return request<ExtractionListResponse>(
    `/documents/${documentId}/extractions?page=${page}&page_size=${pageSize}`,
    token,
    { method: "GET" },
  );
}
