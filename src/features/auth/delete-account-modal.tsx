"use client";

import { Trash2, X } from "lucide-react";
import { useState } from "react";
import { StatusBadge } from "./status-badge";

interface DeleteAccountModalProps {
  open: boolean;
  email: string;
  onClose: () => void;
  onConfirm: () => Promise<void>;
}

export function DeleteAccountModal({ open, email, onClose, onConfirm }: DeleteAccountModalProps) {
  const [confirmText, setConfirmText] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!open) return null;

  const canDelete = confirmText.trim().toUpperCase() === "DELETE" && !deleting;

  const handleClose = () => {
    setConfirmText("");
    setError(null);
    onClose();
  };

  const handleDelete = async () => {
    setError(null);
    setDeleting(true);
    try {
      await onConfirm();
      handleClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete account.");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/25 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="delete-modal-title"
    >
      <div className="glass-chrome w-full max-w-md rounded-2xl p-6 shadow-lg">
        <div className="mb-4 flex items-start justify-between gap-4">
          <div className="space-y-2">
            <StatusBadge variant="danger" label="Permanent Action" />
            <h2 id="delete-modal-title" className="text-lg font-semibold text-ink">
              Delete account
            </h2>
          </div>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Close dialog"
            className="rounded-lg p-1 text-ink-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-accent"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <p className="mb-4 text-sm text-ink-muted">
          This permanently removes <span className="font-medium text-ink">{email}</span> and ends
          your session.
        </p>

        {error && (
          <div
            role="alert"
            className="data-surface mb-4 rounded-xl border-danger/35 p-3 text-xs text-danger-ink"
          >
            {error}
          </div>
        )}

        <label htmlFor="confirm-delete-input" className="mb-1.5 block text-xs font-medium text-ink">
          Type DELETE to confirm
        </label>
        <input
          id="confirm-delete-input"
          type="text"
          value={confirmText}
          onChange={(e) => setConfirmText(e.target.value)}
          placeholder="DELETE"
          className="mb-5 w-full rounded-xl border border-border-solid bg-surface px-3 py-2 text-sm text-ink placeholder:text-ink-muted/60 focus:border-danger focus:outline-2 focus:outline-danger/20"
        />

        <div className="flex justify-end gap-2.5">
          <button
            type="button"
            onClick={handleClose}
            disabled={deleting}
            className="rounded-xl border border-border-solid bg-surface px-4 py-2 text-xs font-medium text-ink hover:border-border-strong disabled:opacity-60"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={handleDelete}
            disabled={!canDelete}
            className="inline-flex items-center gap-1.5 rounded-xl bg-danger px-4 py-2 text-xs font-medium text-surface transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{deleting ? "Deleting..." : "Delete account"}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
