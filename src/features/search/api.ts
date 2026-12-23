import { parseApiError } from "@/shared/api-error";
import type { SearchQueryInput, SearchResponse } from "./types";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8888/api/v1";
const API_KEY = process.env.NEXT_PUBLIC_API_KEY;

export async function searchDocuments(
  accessToken: string,
  input: SearchQueryInput,
): Promise<SearchResponse> {
  const params = new URLSearchParams();
  if (input.q?.trim()) params.set("q", input.q.trim());
  if (input.mode) params.set("mode", input.mode);
  if (input.status) params.set("status", input.status);
  if (input.currency?.trim()) params.set("currency", input.currency.trim().toUpperCase());
  if (input.supplier?.trim()) params.set("supplier", input.supplier.trim());
  if (input.documentType) params.set("document_type", input.documentType);
  if (input.dateFrom) params.set("date_from", input.dateFrom);
  if (input.dateTo) params.set("date_to", input.dateTo);
  if (input.minTotal?.trim()) params.set("min_total", input.minTotal.trim());
  if (input.maxTotal?.trim()) params.set("max_total", input.maxTotal.trim());
  if (input.sortBy) params.set("sort_by", input.sortBy);
  if (input.cursor) params.set("cursor", input.cursor);
  if (input.dedupeByDocument !== undefined) {
    params.set("dedupe_by_document", String(input.dedupeByDocument));
  }
  params.set("limit", String(input.limit ?? 20));

  const headers: Record<string, string> = { Authorization: `Bearer ${accessToken}` };
  if (API_KEY) headers["X-API-Key"] = API_KEY;
  const res = await fetch(`${API_BASE_URL}/documents/search?${params.toString()}`, {
    method: "GET",
    headers,
  });
  if (!res.ok) throw await parseApiError(res, "Search request failed.");
  return (await res.json()) as SearchResponse;
}
