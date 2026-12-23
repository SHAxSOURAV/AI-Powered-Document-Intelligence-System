"use client";

import { Eye, EyeOff, Trash2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { GlassCard } from "@/vendor/liquid-glass";
import { StatusBadge } from "./status-badge";

interface DeleteAccountModalProps {
  open: boolean;
  email: string;
  onClose: () => void;
  onConfirm: (password: string) => Promise<void>;
}

export function DeleteAccountModal({ open, email, onClose, onConfirm }: DeleteAccountModalProps) {
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !deleting) {
        setPassword("");
        setError(null);
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, deleting, onClose]);

  if (!open) return null;

  const canDelete = password.length > 0 && !deleting;

  const handleClose = () => {
    setPassword("");
    setShowPassword(false);
    setError(null);
    onClose();
  };

  const handleDelete = async () => {
    setError(null);
    setDeleting(true);
    try {
      await onConfirm(password);
      handleClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete account.");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/30 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="delete-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget && !deleting) handleClose();
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape" && !deleting) handleClose();
      }}
    >
      <GlassCard
        blur={10}
        tint={0.92}
        optics={{
          tintColor: "#ffffff",
          borderColor: "#0f172a",
          borderAlpha: 0.08,
          borderWidth: 1,
          bendDepth: 0.45,
        }}
        className="relative w-full max-w-md rounded-2xl p-6"
      >
        <div className="mb-4 flex items-start justify-between gap-4">
          <div className="space-y-2">
            <StatusBadge variant="danger" label="Permanent action" />
            <h2 id="delete-modal-title" className="text-lg font-semibold text-ink">
              Delete account
            </h2>
          </div>
          <button
            type="button"
            disabled={deleting}
            onClick={handleClose}
            aria-label="Close dialog"
            className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-border-solid bg-surface text-ink-muted hover:border-border-strong hover:text-ink disabled:opacity-50"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <p className="mb-4 text-sm text-ink-muted">
          Enter your password to permanently remove{" "}
          <span className="font-medium text-ink">{email}</span>.
        </p>

        {error && (
          <div
            role="alert"
            className="mb-4 rounded-xl border border-danger/35 bg-danger/5 p-3 text-xs text-danger-ink"
          >
            {error}
          </div>
        )}

        <label
          htmlFor="confirm-delete-password"
          className="mb-1.5 block text-xs font-medium text-ink"
        >
          Current password
        </label>
        <div className="relative mb-5">
          <input
            id="confirm-delete-password"
            type={showPassword ? "text" : "password"}
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="Enter password"
            className="w-full rounded-xl border border-border-solid bg-surface py-2 pr-10 pl-3 text-sm text-ink placeholder:text-ink-muted/60 focus:border-danger focus:outline-2 focus:outline-danger/20"
          />
          <button
            type="button"
            onClick={() => setShowPassword((prev) => !prev)}
            aria-label={showPassword ? "Hide password" : "Show password"}
            className="absolute top-2.5 right-3 text-ink-muted hover:text-ink"
          >
            {showPassword ? (
              <EyeOff className="h-4 w-4" aria-hidden="true" />
            ) : (
              <Eye className="h-4 w-4" aria-hidden="true" />
            )}
          </button>
        </div>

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
            onClick={() => void handleDelete()}
            disabled={!canDelete}
            className="inline-flex items-center gap-1.5 rounded-xl bg-danger px-4 py-2 text-xs font-medium text-surface transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{deleting ? "Deleting..." : "Delete account"}</span>
          </button>
        </div>
      </GlassCard>
    </div>
  );
}
