import { AlertCircle, AlertTriangle, CheckCircle2 } from "lucide-react";

type BadgeVariant = "verified" | "warning" | "danger";

interface StatusBadgeProps {
  variant: BadgeVariant;
  label: string;
}

const VARIANT_STYLES: Record<BadgeVariant, string> = {
  verified: "bg-success/15 text-success-ink border-success/30",
  warning: "bg-warning/15 text-warning-ink border-warning/35",
  danger: "bg-danger/12 text-danger-ink border-danger/30",
};

export function StatusBadge({ variant, label }: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${VARIANT_STYLES[variant]}`}
    >
      {variant === "verified" && <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />}
      {variant === "warning" && <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />}
      {variant === "danger" && <AlertCircle className="h-3.5 w-3.5" aria-hidden="true" />}
      <span>{label}</span>
    </span>
  );
}
