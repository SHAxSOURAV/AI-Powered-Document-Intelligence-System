import { AlertCircle, AlertTriangle, CheckCircle2 } from "lucide-react";

type BadgeVariant = "verified" | "warning" | "danger";

interface StatusBadgeProps {
  variant: BadgeVariant;
  label: string;
}

const VARIANT_STYLES: Record<BadgeVariant, string> = {
  verified: "bg-success/10 text-success-ink border-success/25",
  warning: "bg-warning/10 text-warning-ink border-warning/30",
  danger: "bg-danger/10 text-danger-ink border-danger/25",
};

export function StatusBadge({ variant, label }: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[11px] font-medium leading-none ${VARIANT_STYLES[variant]}`}
    >
      {variant === "verified" && <CheckCircle2 className="h-3 w-3" aria-hidden="true" />}
      {variant === "warning" && <AlertTriangle className="h-3 w-3" aria-hidden="true" />}
      {variant === "danger" && <AlertCircle className="h-3 w-3" aria-hidden="true" />}
      <span>{label}</span>
    </span>
  );
}
