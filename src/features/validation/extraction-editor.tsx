"use client";

import { Pencil } from "lucide-react";
import { useState } from "react";
import type { ExtractionItem } from "@/features/extraction/types";
import { patchExtraction } from "./api";

interface ExtractionEditorProps {
  documentId: string;
  item: ExtractionItem;
  getToken: () => Promise<string | null>;
  onSaved: () => Promise<void>;
}

const EDITABLE_FIELDS = [
  { key: "invoice_number", label: "Invoice No" },
  { key: "invoice_date", label: "Date" },
  { key: "supplier_name", label: "Supplier" },
  { key: "currency", label: "Currency" },
  { key: "subtotal", label: "Subtotal" },
  { key: "tax", label: "Tax" },
  { key: "discount", label: "Discount" },
  { key: "total", label: "Total" },
] as const;

export function ExtractionEditor({ documentId, item, getToken, onSaved }: ExtractionEditorProps) {
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const eff = item.effective_data ?? {};
  const [draft, setDraft] = useState<Record<string, string>>({});

  const toggleOpen = () => {
    if (!open) {
      const next: Record<string, string> = {};
      for (const f of EDITABLE_FIELDS) {
        const val = (eff as Record<string, unknown>)[f.key];
        next[f.key] = typeof val === "string" ? val : "";
      }
      setDraft(next);
      setReason("");
      setError(null);
    }
    setOpen((prev) => !prev);
  };

  const handleSave = async () => {
    const token = await getToken();
    if (!token) return;
    if (!reason.trim()) {
      setError("Enter a short audit reason.");
      return;
    }
    const changes: Record<string, string | null> = {};
    for (const f of EDITABLE_FIELDS) {
      const oldVal = (eff as Record<string, unknown>)[f.key];
      const oldStr = typeof oldVal === "string" ? oldVal : "";
      const newStr = (draft[f.key] ?? "").trim();
      if (newStr !== oldStr) {
        changes[f.key] = newStr === "" ? null : newStr;
      }
    }
    if (Object.keys(changes).length === 0) {
      setError("No field changed.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await patchExtraction(token, documentId, item.extraction_id, changes, reason.trim());
      setOpen(false);
      await onSaved();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save edits.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-2">
      <button
        type="button"
        onClick={toggleOpen}
        className="inline-flex items-center gap-1 rounded-md border border-border-solid bg-surface px-2 py-0.5 text-[10px] font-medium text-ink hover:border-border-strong"
      >
        <Pencil className="h-3 w-3" aria-hidden="true" />
        <span>{open ? "Cancel edit" : "Edit fields"}</span>
      </button>

      {open && (
        <div className="space-y-2 rounded-lg border border-border-solid bg-canvas/50 p-3">
          <div className="grid grid-cols-1 gap-2 min-[420px]:grid-cols-2 sm:grid-cols-4">
            {EDITABLE_FIELDS.map((f) => (
              <label key={f.key} className="space-y-0.5 text-[10px] text-ink-muted">
                <span>{f.label}</span>
                <input
                  type="text"
                  value={draft[f.key] ?? ""}
                  onChange={(e) => setDraft((prev) => ({ ...prev, [f.key]: e.target.value }))}
                  className="w-full rounded-md border border-border-solid bg-surface px-2 py-1 text-xs text-ink"
                />
              </label>
            ))}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              placeholder="Audit reason (required)"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="w-full min-w-0 rounded-md border border-border-solid bg-surface px-2.5 py-1 text-xs text-ink sm:flex-1"
            />
            <button
              type="button"
              disabled={saving}
              onClick={() => void handleSave()}
              className="rounded-md bg-accent px-3 py-1 text-xs font-medium text-surface hover:bg-accent-hover disabled:opacity-60"
            >
              {saving ? "Saving..." : "Save & re-validate"}
            </button>
          </div>
          {error && <p className="text-[11px] text-danger-ink">{error}</p>}
        </div>
      )}
    </div>
  );
}
