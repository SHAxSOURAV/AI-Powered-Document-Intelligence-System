"use client";

import { UploadCloud, X } from "lucide-react";
import { type DragEvent, useRef, useState } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import type { UploadBatchResponse } from "./types";

interface UploadZoneProps {
  uploading: boolean;
  lastResult: UploadBatchResponse | null;
  activeAcceptedCount: number;
  onUpload: (files: File[]) => Promise<void>;
  onDismissResult: () => void;
}

const ACCEPT_ATTR = ".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xlsm,.xls,.csv";

export function UploadZone({
  uploading,
  lastResult,
  activeAcceptedCount,
  onUpload,
  onDismissResult,
}: UploadZoneProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);

  const submitFiles = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0 || uploading) return;
    void onUpload(Array.from(fileList));
    if (inputRef.current) inputRef.current.value = "";
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    submitFiles(event.dataTransfer.files);
  };

  return (
    <div className="space-y-3">
      <section
        aria-label="File upload dropzone"
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`glass-chrome rounded-2xl border-dashed p-5 transition-colors ${
          dragging ? "border-accent bg-accent/5" : "border-border-strong"
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT_ATTR}
          className="hidden"
          onChange={(e) => submitFiles(e.target.files)}
        />
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <span className="inline-flex h-10 w-10 items-center justify-center rounded-xl bg-accent/10 text-accent">
              <UploadCloud className="h-5 w-5" aria-hidden="true" />
            </span>
            <div>
              <p className="text-sm font-medium text-ink">Drop files here</p>
              <p className="text-xs text-ink-muted">PDF, JPG, PNG, TIFF, XLSX, XLS, CSV</p>
            </div>
          </div>

          <button
            type="button"
            disabled={uploading}
            onClick={() => inputRef.current?.click()}
            className="inline-flex items-center gap-2 rounded-xl bg-accent px-4 py-2 text-xs font-medium text-surface transition-colors hover:bg-accent-hover disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            <UploadCloud className="h-4 w-4" aria-hidden="true" />
            <span>{uploading ? "Uploading..." : "Select files"}</span>
          </button>
        </div>
      </section>

      {lastResult && (activeAcceptedCount > 0 || lastResult.rejected_count > 0) && (
        <div className="data-surface space-y-2 rounded-xl px-4 py-3 text-xs">
          <div className="flex items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {activeAcceptedCount > 0 && (
                <StatusBadge variant="verified" label={`${activeAcceptedCount} queued`} />
              )}
              {lastResult.rejected_count > 0 && (
                <StatusBadge variant="danger" label={`${lastResult.rejected_count} rejected`} />
              )}
            </div>
            <button
              type="button"
              onClick={onDismissResult}
              aria-label="Dismiss upload summary"
              className="rounded-md p-1 text-ink-muted hover:text-ink"
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
          {lastResult.rejected.length > 0 && (
            <ul className="space-y-1 text-danger-ink">
              {lastResult.rejected.map((rej) => (
                <li key={`${rej.original_filename}-${rej.error_code}`}>
                  <span className="font-medium">{rej.original_filename}</span>:{" "}
                  <span className="font-mono">{rej.error_code}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
