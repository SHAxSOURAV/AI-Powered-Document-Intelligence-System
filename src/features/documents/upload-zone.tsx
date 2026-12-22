"use client";

import { UploadCloud } from "lucide-react";
import { type DragEvent, useRef, useState } from "react";
import { StatusBadge } from "@/features/auth/status-badge";
import {
  DocumentRowActions,
  DocumentStatusIcon,
  KindIcon,
  progressText,
} from "./document-row-cells";
import { formatBytes } from "./kpi-strip";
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
  const [dragging, setDragging] = useState(false);

  const rejected = lastResult?.rejected ?? [];
  const hasSessionRows = uploadedDocs.length > 0 || rejected.length > 0;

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
    <div className="space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-ink-muted">Upload</h2>
        {hasSessionRows && (
          <button
            type="button"
            onClick={onUploadAgain}
            className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-1 text-[11px] font-medium text-surface hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            <UploadCloud className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Upload again</span>
          </button>
        )}
      </div>

      {!hasSessionRows ? (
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
      ) : (
        <section aria-label="Uploaded files" className="data-surface overflow-x-auto rounded-2xl">
          {uploadedDocs.length > 0 && (
            <table className="w-full min-w-[600px] border-collapse text-left text-xs">
              <tbody className="divide-y divide-border-solid">
                {uploadedDocs.map((doc) => {
                  const pct =
                    doc.total_pages > 0
                      ? Math.min(100, Math.round((doc.processed_pages / doc.total_pages) * 100))
                      : 0;
                  return (
                    <tr key={doc.document_id} className="hover:bg-canvas/40">
                      <td className="max-w-[260px] px-4 py-3">
                        <div className="flex items-center gap-2">
                          <KindIcon kind={doc.file_kind} />
                          <span
                            className="truncate font-medium text-ink"
                            title={doc.original_filename}
                          >
                            {doc.original_filename}
                          </span>
                        </div>
                        {doc.error_code && (
                          <span className="mt-0.5 block font-mono text-[11px] text-danger-ink">
                            {doc.error_code}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 uppercase text-ink-muted">{doc.file_kind}</td>
                      <td className="px-4 py-3 text-ink tabular-nums">
                        {formatBytes(doc.file_size_bytes)}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <span className="w-16 text-ink tabular-nums">{progressText(doc)}</span>
                          {doc.total_pages > 0 && (
                            <div className="h-1.5 w-20 overflow-hidden rounded-full bg-border-solid">
                              <div
                                className="h-full rounded-full bg-accent transition-all"
                                style={{ width: `${pct}%` }}
                              />
                            </div>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-center">
                        <DocumentStatusIcon status={doc.status} reviewStatus={doc.review_status} />
                      </td>
                      <td className="px-4 py-3">
                        <DocumentRowActions
                          doc={doc}
                          isBusy={busyId === doc.document_id}
                          onInspect={onInspect}
                          onDownload={onDownload}
                          onRetry={onRetry}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}

          {rejected.length > 0 && (
            <div className="space-y-1.5 border-t border-border-solid px-4 py-3 text-xs">
              <StatusBadge variant="danger" label={`${rejected.length} rejected`} />
              <ul className="space-y-1 text-danger-ink">
                {rejected.map((rej) => (
                  <li key={`${rej.original_filename}-${rej.error_code}`}>
                    <span className="font-medium">{rej.original_filename}</span>:{" "}
                    <span className="font-mono">{rej.error_code}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
