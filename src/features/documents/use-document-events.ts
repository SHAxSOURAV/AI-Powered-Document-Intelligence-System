"use client";

import { fetchEventSource } from "@microsoft/fetch-event-source";
import { useEffect, useRef } from "react";
import type { DocumentItem, DocumentProgressEvent, DocumentSnapshotEvent } from "./types";

export function applyProgressPatch(item: DocumentItem, patch: DocumentProgressEvent): DocumentItem {
  const nextStatus = patch.status ?? item.status;
  const isSheet = item.file_kind === "xlsx" || item.file_kind === "xls" || item.file_kind === "csv";
  const nextTotalPages =
    !isSheet && typeof patch.total_units === "number" && patch.total_units > 0
      ? patch.total_units
      : item.total_pages;
  const nextProcessedPages =
    !isSheet && typeof patch.processed_units === "number"
      ? nextStatus === "queued"
        ? patch.processed_units
        : Math.max(item.processed_pages, patch.processed_units)
      : item.processed_pages;
  const nextFailedPages =
    !isSheet && typeof patch.failed_units === "number"
      ? nextStatus === "queued"
        ? patch.failed_units
        : Math.max(item.failed_pages, patch.failed_units)
      : item.failed_pages;
  const nextTotalSheets =
    typeof patch.total_sheets === "number" && patch.total_sheets > 0
      ? patch.total_sheets
      : isSheet && typeof patch.total_units === "number" && patch.total_units > 0
        ? patch.total_units
        : item.total_sheets;
  const nextErrorCode = patch.error_code !== undefined ? patch.error_code : item.error_code;
  if (
    nextStatus === item.status &&
    nextTotalPages === item.total_pages &&
    nextProcessedPages === item.processed_pages &&
    nextFailedPages === item.failed_pages &&
    nextTotalSheets === item.total_sheets &&
    nextErrorCode === item.error_code
  ) {
    return item;
  }
  return {
    ...item,
    status: nextStatus,
    total_pages: nextTotalPages,
    processed_pages: nextProcessedPages,
    failed_pages: nextFailedPages,
    total_sheets: nextTotalSheets,
    error_code: nextErrorCode,
    updated_at: new Date().toISOString(),
  };
}

const BASE_RETRY_MS = 2000;
const MAX_RETRY_MS = 30000;
const FALLBACK_SYNC_AFTER_ERRORS = 3;

class FatalStreamError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "FatalStreamError";
  }
}

interface UseDocumentEventsOptions {
  enabled: boolean;
  getToken: () => Promise<string | null>;
  refreshSession: () => Promise<string | null>;
  onProgress: (event: DocumentProgressEvent) => void;
  onSnapshot: (items: DocumentProgressEvent[]) => void;
  onFallbackSync: () => void;
}

function getEventsUrl(): string | null {
  const base = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!base) return null;
  return `${base.replace(/\/+$/, "")}/documents/events`;
}

export function useDocumentEvents({
  enabled,
  getToken,
  refreshSession,
  onProgress,
  onSnapshot,
  onFallbackSync,
}: UseDocumentEventsOptions): void {
  const callbacksRef = useRef({
    getToken,
    refreshSession,
    onProgress,
    onSnapshot,
    onFallbackSync,
  });
  callbacksRef.current = {
    getToken,
    refreshSession,
    onProgress,
    onSnapshot,
    onFallbackSync,
  };

  useEffect(() => {
    if (!enabled) return;
    const url = getEventsUrl();
    if (!url) return;

    const controller = new AbortController();
    let cancelled = false;
    let consecutiveErrors = 0;

    const connect = async (tokenOverride?: string | null): Promise<void> => {
      let currentToken = tokenOverride ?? (await callbacksRef.current.getToken());
      if (!currentToken || cancelled || controller.signal.aborted) return;

      await fetchEventSource(url, {
        method: "GET",
        headers: {
          Authorization: `Bearer ${currentToken}`,
        },
        credentials: "include",
        signal: controller.signal,
        openWhenHidden: false,
        onopen: async (response) => {
          if (response.ok) {
            consecutiveErrors = 0;
            return;
          }
          if (response.status === 401) {
            const refreshed = await callbacksRef.current.refreshSession();
            if (!refreshed) {
              throw new FatalStreamError("Session expired.");
            }
            currentToken = refreshed;
            throw new Error("TOKEN_REFRESHED");
          }
          if (response.status === 403 || response.status === 404) {
            throw new FatalStreamError(`Stream rejected with HTTP ${response.status}`);
          }
          throw new Error(`Stream HTTP ${response.status}`);
        },
        onmessage: (ev) => {
          if (!ev.data) return;
          try {
            if (ev.event === "snapshot") {
              const parsed = JSON.parse(ev.data) as DocumentSnapshotEvent;
              if (Array.isArray(parsed.items)) {
                callbacksRef.current.onSnapshot(parsed.items);
              }
              return;
            }
            if (ev.event === "progress") {
              const parsed = JSON.parse(ev.data) as DocumentProgressEvent;
              if (parsed.document_id) {
                callbacksRef.current.onProgress(parsed);
              }
            }
          } catch {
            // Ignore malformed SSE payloads without interrupting stream.
          }
        },
        onclose: () => {
          if (!cancelled && !controller.signal.aborted) {
            throw new Error("STREAM_CLOSED");
          }
        },
        onerror: (err) => {
          if (cancelled || controller.signal.aborted || err instanceof FatalStreamError) {
            throw err;
          }
          consecutiveErrors += 1;
          if (consecutiveErrors === FALLBACK_SYNC_AFTER_ERRORS) {
            callbacksRef.current.onFallbackSync();
          }
          if (err instanceof Error && err.message === "TOKEN_REFRESHED" && currentToken) {
            void connect(currentToken);
            throw new FatalStreamError("RECONNECT_WITH_NEW_TOKEN");
          }
          const delay = Math.min(MAX_RETRY_MS, BASE_RETRY_MS * 2 ** (consecutiveErrors - 1));
          return delay;
        },
      });
    };

    void connect().catch(() => {
      // Fatal stop or reconnect handoff already handled above.
    });

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [enabled]);
}
