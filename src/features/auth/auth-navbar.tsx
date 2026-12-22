"use client";

import { FileText, FolderKanban, GitCompareArrows, LogOut, User } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { useAuth } from "./auth-provider";
import { LogoutConfirmModal } from "./logout-confirm-modal";

function avatarInitial(name: string | null | undefined, email: string): string {
  const source = name?.trim() || email.trim();
  return source ? source[0].toUpperCase() : "U";
}

export function AuthNavbar() {
  const { user, isLoading, logout } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const [signingOut, setSigningOut] = useState(false);
  const [logoutOpen, setLogoutOpen] = useState(false);

  const handleConfirmLogout = async () => {
    setSigningOut(true);
    try {
      await logout();
      setLogoutOpen(false);
      router.push("/login");
    } finally {
      setSigningOut(false);
    }
  };

  return (
    <>
      <header className="glass-chrome sticky top-0 z-30 border-x-0 border-t-0">
        <div className="mx-auto grid h-16 max-w-5xl grid-cols-[1fr_auto_1fr] items-center gap-3 px-4 sm:px-6">
          <Link
            href={user ? "/documents" : "/"}
            className="inline-flex h-8 items-center gap-2.5 justify-self-start rounded-lg text-ink transition-opacity hover:opacity-85 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-accent text-surface shadow-xs">
              <FileText className="h-4 w-4" aria-hidden="true" />
            </span>
            <span className="text-sm font-semibold leading-none tracking-tight">DocIntel</span>
          </Link>

          <div className="justify-self-center">
            {!isLoading && user && (
              <nav
                className="flex h-9 items-center gap-1 rounded-xl border border-border-solid bg-canvas/70 p-1"
                aria-label="Primary navigation"
              >
                <Link
                  href="/documents"
                  className={`inline-flex h-7 items-center gap-1.5 rounded-lg px-3 text-xs font-medium leading-none transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
                    pathname === "/documents"
                      ? "bg-surface text-ink shadow-xs"
                      : "text-ink-muted hover:text-ink"
                  }`}
                >
                  <FolderKanban className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>Documents</span>
                </Link>
                <Link
                  href="/verify"
                  className={`inline-flex h-7 items-center gap-1.5 rounded-lg px-3 text-xs font-medium leading-none transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
                    pathname === "/verify"
                      ? "bg-surface text-ink shadow-xs"
                      : "text-ink-muted hover:text-ink"
                  }`}
                >
                  <GitCompareArrows className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>Verify</span>
                </Link>
                <Link
                  href="/"
                  className={`inline-flex h-7 items-center gap-1.5 rounded-lg px-3 text-xs font-medium leading-none transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
                    pathname === "/"
                      ? "bg-surface text-ink shadow-xs"
                      : "text-ink-muted hover:text-ink"
                  }`}
                >
                  <User className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>Account</span>
                </Link>
              </nav>
            )}
          </div>

          <div className="flex items-center gap-2 justify-self-end">
            {!isLoading && user ? (
              <>
                <Link
                  href="/"
                  className="hidden h-9 items-center gap-2 rounded-full border border-border-solid bg-surface pr-3 pl-1.5 transition-colors hover:border-border-strong md:inline-flex"
                  title={user.email}
                >
                  <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-accent/12 text-[11px] font-semibold leading-none text-accent">
                    {avatarInitial(user.full_name, user.email)}
                  </span>
                  <span className="max-w-[150px] truncate text-xs font-medium leading-none text-ink">
                    {user.full_name || user.email}
                  </span>
                </Link>
                <button
                  type="button"
                  onClick={() => setLogoutOpen(true)}
                  disabled={signingOut}
                  title="Sign out"
                  aria-label="Sign out"
                  className="inline-flex h-9 items-center gap-1.5 rounded-xl border border-border-solid bg-surface px-3 text-xs font-medium leading-none text-ink transition-colors hover:border-border-strong disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                >
                  <LogOut className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
                  <span className="hidden sm:inline">Sign out</span>
                </button>
              </>
            ) : (
              <>
                <Link
                  href="/login"
                  className={`inline-flex h-9 items-center rounded-lg px-3 text-xs font-medium leading-none transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
                    pathname === "/login"
                      ? "bg-accent/10 text-accent"
                      : "text-ink-muted hover:text-ink"
                  }`}
                >
                  Sign in
                </Link>
                <Link
                  href="/register"
                  className="inline-flex h-9 items-center rounded-xl bg-accent px-3.5 text-xs font-medium leading-none text-surface transition-colors hover:bg-accent-hover focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
                >
                  Create account
                </Link>
              </>
            )}
          </div>
        </div>
      </header>

      {user && (
        <LogoutConfirmModal
          open={logoutOpen}
          email={user.email}
          signingOut={signingOut}
          onClose={() => setLogoutOpen(false)}
          onConfirm={handleConfirmLogout}
        />
      )}
    </>
  );
}
