"use client";

import { KeyRound, UserPlus } from "lucide-react";
import Link from "next/link";
import { GlassBadge, GlassButton, GlassCard } from "@/vendor/liquid-glass";
import { AccountPanel } from "./account-panel";
import { useAuth } from "./auth-provider";

export function AuthHome() {
  const { user, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="mx-auto max-w-md">
        <div className="data-surface rounded-2xl p-6 text-center text-sm text-ink-muted">
          Checking session...
        </div>
      </div>
    );
  }

  if (user) {
    return <AccountPanel />;
  }

  return (
    <section className="mx-auto w-full max-w-xl">
      <GlassCard
        blur={6}
        tint={0.82}
        optics={{ borderColor: "#0f172a", borderAlpha: 0.08, borderWidth: 1, bendDepth: 0.45 }}
        className="relative rounded-2xl p-6 sm:p-8"
      >
        <div className="mb-6 space-y-2.5">
          <div className="flex items-center gap-2">
            <GlassBadge className="w-14 bg-accent text-surface">JWT</GlassBadge>
            <span className="text-xs font-medium text-ink-muted">
              Bearer token + HttpOnly cookie
            </span>
          </div>
          <h1 className="text-2xl font-semibold tracking-tight text-ink">
            DocIntel authentication
          </h1>
          <p className="text-sm text-ink-muted">
            Sign in, register, rotate sessions, or delete your account safely.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <GlassButton
            asChild
            material="tinted"
            size="md"
            className="w-full rounded-xl bg-accent text-surface"
          >
            <Link href="/login">
              <KeyRound className="h-4 w-4" aria-hidden="true" />
              <span>Sign in</span>
            </Link>
          </GlassButton>
          <GlassButton asChild size="md" className="w-full rounded-xl">
            <Link href="/register">
              <UserPlus className="h-4 w-4" aria-hidden="true" />
              <span>Create account</span>
            </Link>
          </GlassButton>
        </div>
      </GlassCard>
    </section>
  );
}
