"use client";

import { LogOut, X } from "lucide-react";
import { useEffect } from "react";
import { GlassCard } from "@/vendor/liquid-glass";

interface LogoutConfirmModalProps {
  open: boolean;
  email: string;
  signingOut: boolean;
  onClose: () => void;
  onConfirm: () => Promise<void>;
}

export function LogoutConfirmModal({
  open,
  email,
  signingOut,
  onClose,
  onConfirm,
}: LogoutConfirmModalProps) {
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !signingOut) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, signingOut, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/30 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="logout-modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget && !signingOut) onClose();
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape" && !signingOut) onClose();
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
        className="relative w-full max-w-sm rounded-2xl p-5"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="space-y-1">
            <h2 id="logout-modal-title" className="text-base font-semibold text-ink">
              Sign out
            </h2>
            <p className="text-xs text-ink-muted">
              End session for <span className="font-medium text-ink">{email}</span>?
            </p>
          </div>
          <button
            type="button"
            disabled={signingOut}
            onClick={onClose}
            aria-label="Close dialog"
            className="inline-flex h-7 w-7 items-center justify-center rounded-lg border border-border-solid bg-surface text-ink-muted hover:border-border-strong hover:text-ink disabled:opacity-50"
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>

        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            disabled={signingOut}
            onClick={onClose}
            className="rounded-xl border border-border-solid bg-surface px-3.5 py-2 text-xs font-medium text-ink hover:border-border-strong disabled:opacity-60"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={signingOut}
            onClick={() => void onConfirm()}
            className="inline-flex items-center gap-1.5 rounded-xl bg-accent px-3.5 py-2 text-xs font-medium text-surface hover:bg-accent-hover disabled:opacity-60"
          >
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{signingOut ? "Signing out..." : "Sign out"}</span>
          </button>
        </div>
      </GlassCard>
    </div>
  );
}
