"use client";

import { FileText, LogOut } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "./auth-provider";

export function AuthNavbar() {
  const { user, isLoading, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [signingOut, setSigningOut] = useState(false);

  const handleLogout = async () => {
    setSigningOut(true);
    try {
      await logout();
      router.push("/login");
    } finally {
      setSigningOut(false);
    }
  };

  return (
    <header className="glass-chrome sticky top-0 z-30 border-x-0 border-t-0">
      <div className="mx-auto flex h-16 max-w-5xl items-center justify-between px-4 sm:px-6">
        <Link
          href="/"
          className="inline-flex items-center gap-2.5 rounded-lg text-ink transition-opacity hover:opacity-85 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        >
          <span className="inline-flex h-8 w-8 items-center justify-center rounded-lg bg-accent text-surface">
            <FileText className="h-4 w-4" aria-hidden="true" />
          </span>
          <span className="text-sm font-semibold tracking-tight">DocIntel</span>
        </Link>

        <nav className="flex items-center gap-2" aria-label="Authentication navigation">
          {!isLoading && user ? (
            <>
              <Link
                href="/documents"
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
                  pathname === "/documents"
                    ? "bg-accent/10 text-accent"
                    : "text-ink-muted hover:text-ink"
                }`}
              >
                Documents
              </Link>
              <Link
                href="/"
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
                  pathname === "/" ? "bg-accent/10 text-accent" : "text-ink-muted hover:text-ink"
                }`}
              >
                Account
              </Link>
              <span className="hidden text-xs text-ink-muted sm:inline">{user.email}</span>
              <button
                type="button"
                onClick={handleLogout}
                disabled={signingOut}
                className="inline-flex items-center gap-1.5 rounded-lg border border-border-solid bg-surface px-3 py-1.5 text-xs font-medium text-ink transition-colors hover:border-border-strong disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              >
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                <span>{signingOut ? "Signing out..." : "Sign out"}</span>
              </button>
            </>
          ) : (
            <>
              <Link
                href="/login"
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
                  pathname === "/login"
                    ? "bg-accent/10 text-accent"
                    : "text-ink-muted hover:text-ink"
                }`}
              >
                Sign in
              </Link>
              <Link
                href="/register"
                className="rounded-lg bg-accent px-3.5 py-1.5 text-xs font-medium text-surface transition-colors hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
              >
                Create account
              </Link>
            </>
          )}
        </nav>
      </div>
    </header>
  );
}
