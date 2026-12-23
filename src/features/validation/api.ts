import { AuthApiError } from "@/features/auth/types";
import { parseApiError } from "@/shared/api-error";
import type {
  CrossVerifyCandidatesResponse,
  CrossVerifyMode,
  CrossVerifyResult,
  RevisionListResponse,
  ValidationErrorItem,
  ValidationErrorListResponse,
} from "./types";

function getBaseUrl(): string {
  const url = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!url) {
    throw new AuthApiError(0, "CONFIG_ERROR", "API base URL missing.");
  }
  return url.replace(/\/+$/, "");
}

async function req<T>(path: string, token: string, init: RequestInit): Promise<T> {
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

export function runDocumentValidation(token: string, documentId: string) {
  return req<unknown>(`/documents/${documentId}/validate`, token, { method: "POST" });
}

export function fetchValidationErrors(token: string, documentId: string) {
  return req<ValidationErrorListResponse>(`/documents/${documentId}/validation-errors`, token, {
    method: "GET",
  });
}

export function resolveValidationError(
  token: string,
  documentId: string,
  errorId: string,
  action: "RESOLVED" | "DISMISSED",
  reason: string,
) {
  return req<ValidationErrorItem>(
    `/documents/${documentId}/validation-errors/${errorId}/resolve`,
    token,
    {
      method: "POST",
      body: JSON.stringify({ action, reason }),
    },
  );
}

export function patchExtraction(
  token: string,
  documentId: string,
  extractionId: string,
  changes: Record<string, string | null>,
  reason: string,
) {
  return req<unknown>(`/documents/${documentId}/extractions/${extractionId}`, token, {
    method: "PATCH",
    body: JSON.stringify({ changes, reason }),
  });
}

export function fetchRevisions(token: string, documentId: string) {
  return req<RevisionListResponse>(`/documents/${documentId}/revisions`, token, { method: "GET" });
}

export function fetchCrossVerifyCandidates(token: string) {
  return req<CrossVerifyCandidatesResponse>("/cross-verify/candidates", token, {
    method: "GET",
  });
}

export function runCrossVerify(
  token: string,
  mode: CrossVerifyMode,
  sourceDocumentId: string,
  targetDocumentId: string,
) {
  return req<CrossVerifyResult>("/cross-verify", token, {
    method: "POST",
    body: JSON.stringify({
      mode,
      source_document_id: sourceDocumentId,
      target_document_id: targetDocumentId,
      tolerance: "0.01",
    }),
  });
}
