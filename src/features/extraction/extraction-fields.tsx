"use client";

import type { ExtractionItem } from "./types";

function displayValue(val: string | null | undefined): string {
  return val && val.trim() !== "" ? val : "null";
}

export function FieldTile({ label, value }: { label: string; value: string | null | undefined }) {
  const isMissing = !value || value.trim() === "";
  return (
    <div className="rounded-lg border border-border-solid bg-surface px-3 py-2">
      <p className="text-[10px] font-medium uppercase tracking-wide text-ink-muted">{label}</p>
      <p
        className={`mt-0.5 truncate text-xs tabular-nums ${
          isMissing ? "font-mono text-ink-muted" : "font-medium text-ink"
        }`}
      >
        {displayValue(value)}
      </p>
    </div>
  );
}

export function ExtractionLineItemsTable({ item }: { item: ExtractionItem }) {
  const lineItems = item.effective_data?.line_items ?? [];
  if (lineItems.length === 0) return null;
  return (
    <div className="overflow-x-auto rounded-lg border border-border-solid">
      <table className="w-full min-w-[440px] border-collapse text-left text-[11px]">
        <thead>
          <tr className="border-b border-border-solid bg-canvas/70 font-semibold text-ink">
            <th className="px-2.5 py-1.5">Description</th>
            <th className="px-2.5 py-1.5">Qty</th>
            <th className="px-2.5 py-1.5">Unit Price</th>
            <th className="px-2.5 py-1.5">Amount</th>
          </tr>
        </thead>
        <tbody>
          {lineItems.map((row) => (
            <tr
              key={`${item.extraction_id}-li-${row.line_index}`}
              className="border-b border-border-solid text-ink last:border-b-0"
            >
              <td className="px-2.5 py-1.5">{displayValue(row.description)}</td>
              <td className="px-2.5 py-1.5 tabular-nums">
                {displayValue(row.quantity ?? row.quantity_raw)}
              </td>
              <td className="px-2.5 py-1.5 tabular-nums">
                {displayValue(row.unit_price ?? row.unit_price_raw)}
              </td>
              <td className="px-2.5 py-1.5 tabular-nums">
                {displayValue(row.amount ?? row.amount_raw)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
