"use client";

import { FileText, RefreshCw, ShieldCheck, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { GlassButton, GlassCard } from "@/vendor/liquid-glass";
import { useAuth } from "./auth-provider";
import { DeleteAccountModal } from "./delete-account-modal";
import { StatusBadge } from "./status-badge";

export function AccountPanel() {
  const { user, refreshSession, deleteAccount } = useAuth();
  const router = useRouter();
  const [refreshing, setRefreshing] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);

  if (!user) return null;

  const createdDate = new Date(user.created_at).toLocaleString("en-US", {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });

  const handleRefresh = async () => {
    setRefreshing(true);
    setStatusMessage(null);
    try {
      const token = await refreshSession();
      setStatusMessage(token ? "Session rotated via HttpOnly cookie." : "Session expired.");
      if (!token) router.push("/login");
    } finally {
      setRefreshing(false);
    }
  };

  const handleConfirmDelete = async (password: string) => {
    await deleteAccount(password);
    router.push("/register");
  };

  return (
    <div className="mx-auto w-full max-w-3xl space-y-6">
      <GlassCard
        blur={6}
        tint={0.82}
        optics={{ borderColor: "#0f172a", borderAlpha: 0.08, borderWidth: 1, bendDepth: 0.45 }}
        className="relative rounded-2xl p-6"
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-xl font-semibold tracking-tight text-ink">Account</h1>
              <StatusBadge
                variant={user.is_active ? "verified" : "warning"}
                label={user.is_active ? "Active" : "Inactive"}
              />
            </div>
            <p className="text-sm text-ink-muted">
              Access token stays in memory. Refresh token stays in an HttpOnly cookie.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <GlassButton
              asChild
              material="tinted"
              size="sm"
              className="rounded-xl bg-accent px-3.5 text-xs font-medium text-surface"
            >
              <Link href="/documents">
                <FileText className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Documents</span>
              </Link>
            </GlassButton>
            <GlassButton
              size="sm"
              onClick={handleRefresh}
              disabled={refreshing}
              className="rounded-xl px-3.5 text-xs font-medium"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
              <span>{refreshing ? "Rotating..." : "Refresh session"}</span>
            </GlassButton>
          </div>
        </div>

        {statusMessage && (
          <p className="mt-4 inline-flex items-center gap-1.5 text-xs text-accent">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{statusMessage}</span>
          </p>
        )}
      </GlassCard>

      <section className="data-surface overflow-hidden rounded-2xl">
        <div className="border-b border-border-solid px-6 py-4">
          <h2 className="text-sm font-semibold text-ink">Profile details</h2>
        </div>
        <dl className="divide-y divide-border-solid text-sm">
          <div className="grid grid-cols-1 gap-1 px-4 py-3.5 sm:grid-cols-3 sm:px-6">
            <dt className="text-xs font-medium text-ink-muted">Full name</dt>
            <dd className="text-ink sm:col-span-2">{user.full_name ?? "Not provided"}</dd>
          </div>
          <div className="grid grid-cols-1 gap-1 px-4 py-3.5 sm:grid-cols-3 sm:px-6">
            <dt className="text-xs font-medium text-ink-muted">Email</dt>
            <dd className="break-all text-ink sm:col-span-2">{user.email}</dd>
          </div>
          <div className="grid grid-cols-1 gap-1 px-4 py-3.5 sm:grid-cols-3 sm:px-6">
            <dt className="text-xs font-medium text-ink-muted">Account ID</dt>
            <dd className="break-all font-mono text-xs text-ink tabular-nums sm:col-span-2">
              {user.id}
            </dd>
          </div>
          <div className="grid grid-cols-1 gap-1 px-4 py-3.5 sm:grid-cols-3 sm:px-6">
            <dt className="text-xs font-medium text-ink-muted">Created</dt>
            <dd className="text-ink tabular-nums sm:col-span-2">{createdDate}</dd>
          </div>
        </dl>
      </section>

      <section className="data-surface flex flex-wrap items-center justify-between gap-4 rounded-2xl border-danger/30 p-6">
        <div className="space-y-1">
          <h2 className="text-sm font-semibold text-ink">Delete account</h2>
          <p className="text-xs text-ink-muted">
            Permanently remove this account and clear your refresh cookie.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setDeleteOpen(true)}
          className="inline-flex items-center gap-1.5 rounded-xl border border-danger/40 bg-danger/10 px-4 py-2 text-xs font-medium text-danger-ink transition-colors hover:bg-danger/15"
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Delete account</span>
        </button>
      </section>

      <DeleteAccountModal
        open={deleteOpen}
        email={user.email}
        onClose={() => setDeleteOpen(false)}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
