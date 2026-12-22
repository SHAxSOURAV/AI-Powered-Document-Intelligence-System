import { AuthApiError } from "@/features/auth/types";
import type { ExtractionListResponse, ExtractTriggerResponse } from "./types";

function getBaseUrl(): string {
  const url = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!url) {
    throw new AuthApiError(0, "CONFIG_ERROR", "API base URL missing.");
  }
  return url.replace(/\/+$/, "");
}

async function parseError(response: Response): Promise<AuthApiError> {
  let code = "REQUEST_FAILED";
  let message = `HTTP ${response.status}`;
  try {
    const body = (await response.json()) as {
      detail?: { error_code?: string; message?: string } | string;
    };
    if (body.detail && typeof body.detail === "object") {
      if (body.detail.error_code) code = body.detail.error_code;
      if (body.detail.message) message = body.detail.message;
    } else if (typeof body.detail === "string") {
      message = body.detail;
    }
  } catch {
    // Fallback to HTTP status message.
  }
  return new AuthApiError(response.status, code, message);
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
    throw await parseError(res);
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
