"use client";

import { Loader2, UploadCloud } from "lucide-react";
import { type DragEvent, useRef, useState } from "react";
import { GlassCard } from "@/vendor/liquid-glass";
import { RecentUploadsTable } from "./recent-uploads-table";
import type { DocumentItem, UploadBatchResponse } from "./types";

interface UploadZoneProps {
  uploading: boolean;
  uploadedDocs: DocumentItem[];
  lastResult: UploadBatchResponse | null;
  busyId: string | null;
  onUpload: (files: File[]) => Promise<void>;
  onUploadAgain: () => void;
  onInspect: (doc: DocumentItem) => void;
  onDownload: (doc: DocumentItem) => void;
  onRetry: (doc: DocumentItem) => void;
}

const ACCEPT_ATTR = ".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xlsm,.xls,.csv";
const FORMAT_LABELS = ["PDF", "JPG", "PNG", "TIFF", "XLSX", "XLS", "CSV"];

export function UploadZone({
  uploading,
  uploadedDocs,
  lastResult,
  busyId,
  onUpload,
  onUploadAgain,
  onInspect,
  onDownload,
  onRetry,
}: UploadZoneProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const dragDepthRef = useRef(0);
  const [dragging, setDragging] = useState(false);

  const rejected = lastResult?.rejected ?? [];

  const submitFiles = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0 || uploading) return;
    void onUpload(Array.from(fileList));
    if (inputRef.current) inputRef.current.value = "";
  };

  const handleDragEnter = (event: DragEvent<HTMLButtonElement>) => {
    event.preventDefault();
    dragDepthRef.current += 1;
    if (!dragging) setDragging(true);
  };

  const handleDragOver = (event: DragEvent<HTMLButtonElement>) => {
    event.preventDefault();
  };

  const handleDragLeave = () => {
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
    if (dragDepthRef.current === 0) setDragging(false);
  };

  const handleDrop = (event: DragEvent<HTMLButtonElement>) => {
    event.preventDefault();
    dragDepthRef.current = 0;
    setDragging(false);
    submitFiles(event.dataTransfer.files);
  };

  const openPicker = () => {
    if (!uploading) {
      inputRef.current?.click();
    }
  };

  return (
    <section aria-label="Upload documents" className="space-y-3">
      <input
        ref={inputRef}
        type="file"
        multiple
        accept={ACCEPT_ATTR}
        aria-label="Choose documents to upload"
        className="sr-only"
        onChange={(e) => submitFiles(e.target.files)}
      />

      <GlassCard
        blur={6}
        tint={0.8}
        optics={{ borderColor: "#0f172a", borderAlpha: 0.08, borderWidth: 1, bendDepth: 0.45 }}
        className="relative rounded-2xl p-2"
      >
        <button
          type="button"
          disabled={uploading}
          onClick={openPicker}
          onDragEnter={handleDragEnter}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          className={`group flex min-h-[190px] w-full flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-6 text-center transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent disabled:cursor-wait disabled:opacity-75 sm:min-h-[240px] sm:px-6 sm:py-8 ${
            dragging
              ? "border-accent bg-accent/5"
              : "border-border-strong bg-surface/55 hover:border-accent hover:bg-surface/90"
          }`}
        >
          <span
            className={`inline-flex h-14 w-14 items-center justify-center rounded-2xl transition-colors ${
              dragging
                ? "bg-accent text-surface"
                : "bg-accent/10 text-accent group-hover:bg-accent/15"
            }`}
          >
            {uploading ? (
              <Loader2 className="h-7 w-7 animate-spin" aria-hidden="true" />
            ) : (
              <UploadCloud className="h-7 w-7" aria-hidden="true" />
            )}
          </span>

          <h2 className="mt-4 text-lg font-semibold tracking-tight text-ink">
            {uploading
              ? "Uploading files..."
              : dragging
                ? "Release to upload"
                : "Drop files to upload"}
          </h2>
          <p className="mt-1 text-xs text-ink-muted">
            Click anywhere here or drag files from your device.
          </p>

          <span className="mt-5 inline-flex items-center gap-2 rounded-xl bg-accent px-5 py-2.5 text-sm font-medium text-surface transition-colors group-hover:bg-accent-hover">
            <UploadCloud className="h-4 w-4" aria-hidden="true" />
            <span>{uploading ? "Uploading..." : "Choose files"}</span>
          </span>

          <div className="mt-5 flex flex-wrap items-center justify-center gap-1.5">
            {FORMAT_LABELS.map((fmt) => (
              <span
                key={fmt}
                className="rounded-md border border-border-solid bg-surface px-2 py-0.5 text-[10px] font-medium text-ink-muted"
              >
                {fmt}
              </span>
            ))}
          </div>
          <p className="mt-2 text-[11px] text-ink-muted tabular-nums">
            Up to 20 files per batch, 100 MB each
          </p>
        </button>
      </GlassCard>

      <RecentUploadsTable
        uploadedDocs={uploadedDocs}
        rejected={rejected}
        busyId={busyId}
        onClear={onUploadAgain}
        onInspect={onInspect}
        onDownload={onDownload}
        onRetry={onRetry}
      />
    </section>
  );
}
