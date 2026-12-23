"use client";

import { FileText, FolderKanban, GitCompareArrows, History, LogOut, User } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { GlassButton, GlassCard, GlassLens } from "@/vendor/liquid-glass";
import { useAuth } from "./auth-provider";
import { LogoutConfirmModal } from "./logout-confirm-modal";

const NAV_ITEMS = [
  { href: "/documents", label: "Documents", Icon: FolderKanban },
  { href: "/verify", label: "Verify", Icon: GitCompareArrows },
  { href: "/history", label: "History", Icon: History },
  { href: "/", label: "Account", Icon: User },
] as const;

const NAVBAR_OPTICS = {
  borderColor: "#0f172a",
  borderAlpha: 0.08,
  borderWidth: 1,
  bendDepth: 0.55,
  saturation: 1.45,
};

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

  const activeHref = NAV_ITEMS.some((item) => item.href === pathname) ? pathname : null;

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
      <header className="sticky top-0 z-30 px-2.5 pt-2.5 sm:px-6 sm:pt-3">
        <GlassCard
          live
          blur={6}
          tint={0.76}
          optics={NAVBAR_OPTICS}
          className="relative mx-auto max-w-5xl rounded-2xl"
        >
          <div className="grid h-14 grid-cols-[auto_1fr_auto] items-center gap-2 px-2.5 sm:h-16 sm:gap-3 sm:px-5 lg:grid-cols-[1fr_auto_1fr]">
            <Link
              href={user ? "/documents" : "/"}
              aria-label="DocIntel home"
              className="inline-flex h-9 items-center gap-2.5 justify-self-start rounded-lg text-ink transition-opacity hover:opacity-85 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
            >
              <span className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-accent text-surface shadow-xs">
                <FileText className="h-4 w-4" aria-hidden="true" />
              </span>
              <span className="hidden text-sm font-semibold leading-none tracking-tight sm:inline">
                DocIntel
              </span>
            </Link>

            <div className="justify-self-center">
              {!isLoading && user && (
                <nav aria-label="Primary navigation">
                  <div
                    role="tablist"
                    data-glass-host=""
                    className="relative isolate flex h-9 items-center gap-0.5 rounded-full bg-ink/[0.06] p-1 sm:gap-1"
                  >
                    <GlassLens value={activeHref} orientation="horizontal" />
                    {NAV_ITEMS.map(({ href, label, Icon }) => {
                      const selected = pathname === href;
                      return (
                        <Link
                          key={href}
                          href={href}
                          role="tab"
                          aria-selected={selected}
                          className={`relative inline-flex h-7 cursor-pointer items-center justify-center gap-1.5 rounded-full px-2.5 text-xs font-medium leading-none whitespace-nowrap transition-colors duration-200 select-none [[data-glass-moving]_&]:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent sm:px-3 ${
                            selected
                              ? "text-ink [[data-glass-traveling]_&]:text-ink-muted"
                              : "text-ink-muted hover:text-ink"
                          }`}
                        >
                          {selected && (
                            <span
                              aria-hidden="true"
                              data-glass-highlight=""
                              className="absolute inset-0 rounded-full bg-surface shadow-xs [[data-glass-moving]_&]:opacity-0"
                            />
                          )}
                          <Icon className="relative z-20 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                          <span className="relative z-20 hidden sm:inline">{label}</span>
                        </Link>
                      );
                    })}
                  </div>
                </nav>
              )}
            </div>

            <div className="flex items-center gap-2 justify-self-end">
              {!isLoading && user ? (
                <>
                  <Link
                    href="/"
                    className="hidden h-9 items-center gap-2 rounded-full border border-border-solid bg-surface/90 pr-3 pl-1.5 transition-colors hover:border-border-strong lg:inline-flex"
                    title={user.email}
                  >
                    <span className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-accent/12 text-[11px] font-semibold leading-none text-accent">
                      {avatarInitial(user.full_name, user.email)}
                    </span>
                    <span className="max-w-[140px] truncate text-xs font-medium leading-none text-ink">
                      {user.full_name || user.email}
                    </span>
                  </Link>
                  <GlassButton
                    size="sm"
                    onClick={() => setLogoutOpen(true)}
                    disabled={signingOut}
                    title="Sign out"
                    aria-label="Sign out"
                    className="h-9 rounded-xl px-3 text-xs font-medium"
                  >
                    <LogOut className="h-3.5 w-3.5 shrink-0 text-ink-muted" aria-hidden="true" />
                    <span className="hidden sm:inline">Sign out</span>
                  </GlassButton>
                </>
              ) : (
                <>
                  <Link
                    href="/login"
                    className={`inline-flex h-9 shrink-0 items-center rounded-lg px-2.5 text-xs font-medium leading-none whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent sm:px-3 ${
                      pathname === "/login"
                        ? "bg-accent/10 text-accent"
                        : "text-ink-muted hover:text-ink"
                    }`}
                  >
                    Sign in
                  </Link>
                  <GlassButton
                    asChild
                    material="tinted"
                    size="sm"
                    className="h-9 shrink-0 rounded-xl bg-accent px-3 text-xs font-medium whitespace-nowrap text-surface sm:px-3.5"
                  >
                    <Link href="/register">Create account</Link>
                  </GlassButton>
                </>
              )}
            </div>
          </div>
        </GlassCard>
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
