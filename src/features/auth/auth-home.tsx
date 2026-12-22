"use client";

import { KeyRound, ShieldCheck, UserPlus } from "lucide-react";
import Link from "next/link";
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
      <div className="glass-chrome rounded-2xl p-6 sm:p-8">
        <div className="mb-6 space-y-2.5">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-accent/20 bg-accent/10 px-3 py-1 text-xs font-medium text-accent">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            <span>JWT Bearer + HttpOnly Cookie</span>
          </span>
          <h1 className="text-2xl font-semibold tracking-tight text-ink">
            DocIntel authentication
          </h1>
          <p className="text-sm text-ink-muted">
            Sign in, register, rotate sessions, or delete your account safely.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Link
            href="/login"
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-accent px-4 py-2.5 text-sm font-medium text-surface transition-colors hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            <KeyRound className="h-4 w-4" aria-hidden="true" />
            <span>Sign in</span>
          </Link>
          <Link
            href="/register"
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-border-solid bg-surface px-4 py-2.5 text-sm font-medium text-ink transition-colors hover:border-border-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            <UserPlus className="h-4 w-4" aria-hidden="true" />
            <span>Create account</span>
          </Link>
        </div>
      </div>
    </section>
  );
}
