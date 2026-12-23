"use client";

import { StatusBadge } from "@/features/auth/status-badge";
import { GlassCard } from "@/vendor/liquid-glass";
import type { DocumentItem, DocumentSummary } from "./types";

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function DocumentStatusBadge({ status }: { status: string }) {
  if (status === "completed") return <StatusBadge variant="verified" label="Done" />;
  if (status === "partial_failure") return <StatusBadge variant="warning" label="Partial" />;
  if (status === "failed") return <StatusBadge variant="danger" label="Failed" />;
  if (status === "processing") return <StatusBadge variant="warning" label="Running" />;
  return <StatusBadge variant="warning" label="Queued" />;
}

interface KpiStripProps {
  items: DocumentItem[];
  summary?: DocumentSummary | null;
}

export function KpiStrip({ items, summary }: KpiStripProps) {
  const total = summary ? summary.total : items.length;
  const done = summary ? summary.done : items.filter((d) => d.status === "completed").length;
  const active = summary
    ? summary.active
    : items.filter((d) => d.status === "queued" || d.status === "processing").length;
  const issues = summary
    ? summary.issues
    : items.filter((d) => d.status === "failed" || d.status === "partial_failure").length;

  const cards = [
    { label: "Total", value: total, tone: "text-ink" },
    { label: "Done", value: done, tone: "text-success-ink" },
    { label: "Active", value: active, tone: "text-accent" },
    { label: "Issues", value: issues, tone: "text-danger-ink" },
  ];

  return (
    <section aria-label="Analytics" className="space-y-2.5">
      <h2 className="text-xs font-semibold uppercase tracking-wide text-ink-muted">Analytics</h2>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {cards.map((card) => (
          <GlassCard
            key={card.label}
            blur={5}
            tint={0.84}
            optics={{ borderColor: "#0f172a", borderAlpha: 0.08, borderWidth: 1, bendDepth: 0.4 }}
            className="relative rounded-2xl px-4 py-3.5"
          >
            <p className="text-xs font-medium text-ink-muted">{card.label}</p>
            <p className={`mt-1 text-2xl font-semibold tabular-nums ${card.tone}`}>{card.value}</p>
          </GlassCard>
        ))}
      </div>
    </section>
  );
}
