"use client";

import { Eye, EyeOff, Lock, Mail, User, UserPlus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type SyntheticEvent, useState } from "react";
import { GlassCard } from "@/vendor/liquid-glass";
import { normalizeEmail } from "./api";
import { useAuth } from "./auth-provider";
import { StatusBadge } from "./status-badge";
import { AuthApiError } from "./types";

export function RegisterForm() {
  const { register } = useAuth();
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<{ code: string; message: string } | null>(null);

  const handleSubmit = async (event: SyntheticEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await register({
        email: normalizeEmail(email),
        password,
        ...(fullName.trim() ? { full_name: fullName.trim() } : {}),
      });
      router.push("/documents");
    } catch (err) {
      if (err instanceof AuthApiError) {
        setError({ code: err.errorCode, message: err.message });
      } else {
        setError({ code: "NETWORK_ERROR", message: "Could not reach the authentication server." });
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="mx-auto w-full max-w-md">
      <GlassCard
        blur={6}
        tint={0.82}
        optics={{ borderColor: "#0f172a", borderAlpha: 0.08, borderWidth: 1, bendDepth: 0.45 }}
        className="relative rounded-2xl p-6 sm:p-8"
      >
        <div className="mb-6 space-y-2">
          <h1 className="text-xl font-semibold tracking-tight text-ink">Create account</h1>
          <p className="text-sm text-ink-muted">Register to manage your DocIntel workspace.</p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {error && (
            <div role="alert" className="data-surface space-y-1.5 rounded-xl border-danger/35 p-3">
              <StatusBadge variant="danger" label={error.code} />
              <p className="text-xs text-danger-ink">{error.message}</p>
            </div>
          )}

          <div className="space-y-1.5">
            <label htmlFor="register-name" className="block text-xs font-medium text-ink">
              Full name
            </label>
            <div className="relative">
              <User
                className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-ink-muted"
                aria-hidden="true"
              />
              <input
                id="register-name"
                type="text"
                autoComplete="name"
                maxLength={120}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Your full name"
                className="w-full rounded-xl border border-border-solid bg-surface py-2.5 pr-3 pl-9 text-sm text-ink placeholder:text-ink-muted/70 focus:border-accent focus:outline-2 focus:outline-accent/25"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="register-email" className="block text-xs font-medium text-ink">
              Email address
            </label>
            <div className="relative">
              <Mail
                className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-ink-muted"
                aria-hidden="true"
              />
              <input
                id="register-email"
                type="email"
                autoComplete="email"
                autoCapitalize="none"
                autoCorrect="off"
                spellCheck={false}
                required
                value={email}
                onChange={(e) => setEmail(e.target.value.replace(/\s+/g, ""))}
                placeholder="name@company.com"
                className="w-full rounded-xl border border-border-solid bg-surface py-2.5 pr-3 pl-9 text-sm text-ink placeholder:text-ink-muted/70 focus:border-accent focus:outline-2 focus:outline-accent/25"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="register-password" className="block text-xs font-medium text-ink">
              Password
            </label>
            <div className="relative">
              <Lock
                className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-ink-muted"
                aria-hidden="true"
              />
              <input
                id="register-password"
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                required
                minLength={8}
                maxLength={128}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="At least 8 characters"
                className="w-full rounded-xl border border-border-solid bg-surface py-2.5 pr-10 pl-9 text-sm text-ink placeholder:text-ink-muted/70 focus:border-accent focus:outline-2 focus:outline-accent/25"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? "Hide password" : "Show password"}
                className="absolute top-1/2 right-2.5 -translate-y-1/2 rounded-md p-1 text-ink-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-accent"
              >
                {showPassword ? (
                  <EyeOff className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Eye className="h-4 w-4" aria-hidden="true" />
                )}
              </button>
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-accent px-4 py-2.5 text-sm font-medium text-surface transition-colors hover:bg-accent-hover disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
          >
            <UserPlus className="h-4 w-4" aria-hidden="true" />
            <span>{submitting ? "Creating account..." : "Create account"}</span>
          </button>
        </form>

        <p className="mt-6 text-center text-xs text-ink-muted">
          Already registered?{" "}
          <Link href="/login" className="font-medium text-accent hover:underline">
            Sign in
          </Link>
        </p>
      </GlassCard>
    </section>
  );
}
