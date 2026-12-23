import { AuthApiError } from "@/features/auth/types";
import { parseApiError } from "@/shared/api-error";
import type {
  DocumentItem,
  DocumentListResponse,
  DocumentPagesResponse,
  DownloadUrlResponse,
  ReprocessResponse,
  SheetRowsResponse,
  UploadBatchResponse,
} from "./types";

function getBaseUrl(): string {
  const url = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!url) {
    throw new AuthApiError(0, "CONFIG_ERROR", "API base URL missing.");
  }
  return url.replace(/\/+$/, "");
}

async function apiRequest<T>(path: string, token: string, options: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
    ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
  };
  const response = await fetch(`${getBaseUrl()}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });
  if (!response.ok) {
    throw await parseApiError(response, `HTTP ${response.status}`);
  }
  return (await response.json()) as T;
}

export function listDocuments(
  token: string,
  page = 1,
  pageSize = 5,
): Promise<DocumentListResponse> {
  return apiRequest<DocumentListResponse>(`/documents?page=${page}&page_size=${pageSize}`, token, {
    method: "GET",
  });
}

export function uploadDocuments(token: string, files: File[]): Promise<UploadBatchResponse> {
  const form = new FormData();
  for (const file of files) {
    form.append("files", file);
  }
  return apiRequest<UploadBatchResponse>("/documents/upload", token, {
    method: "POST",
    body: form,
  });
}

export function fetchDocumentPages(
  token: string,
  documentId: string,
  page = 1,
  pageSize = 20,
): Promise<DocumentPagesResponse> {
  return apiRequest<DocumentPagesResponse>(
    `/documents/${documentId}/pages?page=${page}&page_size=${pageSize}&include_blocks=false`,
    token,
    { method: "GET" },
  );
}

export function fetchDownloadUrl(token: string, documentId: string): Promise<DownloadUrlResponse> {
  return apiRequest<DownloadUrlResponse>(`/documents/${documentId}/download-url`, token, {
    method: "GET",
  });
}

export function reprocessDocument(
  token: string,
  documentId: string,
  pageNumbers?: number[],
): Promise<ReprocessResponse> {
  return apiRequest<ReprocessResponse>(`/documents/${documentId}/reprocess`, token, {
    method: "POST",
    body: JSON.stringify({ page_numbers: pageNumbers ?? null, enable_ocr: true }),
  });
}

export function fetchDocumentStatus(token: string, documentId: string): Promise<DocumentItem> {
  return apiRequest<DocumentItem>(`/documents/${documentId}/status`, token, { method: "GET" });
}

export function fetchSheetRows(
  token: string,
  documentId: string,
  sheetIndex: number,
  page = 1,
  pageSize = 25,
): Promise<SheetRowsResponse> {
  return apiRequest<SheetRowsResponse>(
    `/documents/${documentId}/sheets/${sheetIndex}/rows?page=${page}&page_size=${pageSize}`,
    token,
    { method: "GET" },
  );
}
