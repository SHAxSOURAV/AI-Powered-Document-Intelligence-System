import { StatusBadge } from "@/features/auth/status-badge";
import type { DocumentItem } from "./types";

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
}

export function KpiStrip({ items }: KpiStripProps) {
  const total = items.length;
  const done = items.filter((d) => d.status === "completed").length;
  const active = items.filter((d) => d.status === "queued" || d.status === "processing").length;
  const issues = items.filter(
    (d) => d.status === "failed" || d.status === "partial_failure",
  ).length;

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
          <div key={card.label} className="glass-chrome rounded-2xl px-4 py-3.5">
            <p className="text-xs font-medium text-ink-muted">{card.label}</p>
            <p className={`mt-1 text-2xl font-semibold tabular-nums ${card.tone}`}>{card.value}</p>
          </div>
        ))}
      </div>
    </section>
  );
}
