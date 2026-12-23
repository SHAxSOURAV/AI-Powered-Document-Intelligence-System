"use client";

import { RotateCcw } from "lucide-react";
import { GlassButton, GlassSelect } from "@/vendor/liquid-glass";
import type { SearchFiltersState, SearchMode, SearchSortField } from "./types";

interface AdvancedSearchFieldsProps {
  filters: SearchFiltersState;
  loading: boolean;
  onChange: <K extends keyof SearchFiltersState>(key: K, value: SearchFiltersState[K]) => void;
  onReset: () => void;
  onApply: () => void;
}

const MODE_OPTIONS = [
  { value: "hybrid", label: "Hybrid" },
  { value: "keyword", label: "Keyword" },
  { value: "semantic", label: "Semantic" },
  { value: "filter", label: "Filters only" },
];

const SORT_OPTIONS = [
  { value: "relevance", label: "Relevance" },
  { value: "invoice_date", label: "Invoice date" },
  { value: "total", label: "Total amount" },
  { value: "created_at", label: "Upload date" },
];

const INPUT_CLASS =
  "h-9 w-full rounded-lg border border-border-solid bg-surface px-2.5 text-xs text-ink placeholder:text-ink-muted focus:border-accent focus:outline-none";

const LABEL_CLASS = "mb-1 block text-[11px] font-medium text-ink-muted";

export function AdvancedSearchFields({
  filters,
  loading,
  onChange,
  onReset,
  onApply,
}: AdvancedSearchFieldsProps) {
  return (
    <div className="space-y-3 border-t border-border-solid bg-canvas/45 p-4">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <span className={LABEL_CLASS}>Search mode</span>
          <GlassSelect
            label="Search mode"
            hideLabel
            value={filters.mode}
            options={MODE_OPTIONS}
            onValueChange={(next) => {
              if (next) onChange("mode", next as SearchMode);
            }}
            triggerClassName="w-full rounded-lg px-2.5"
          />
        </div>

        <div>
          <span className={LABEL_CLASS}>Sort by</span>
          <GlassSelect
            label="Sort by"
            hideLabel
            value={filters.sortBy}
            options={SORT_OPTIONS}
            onValueChange={(next) => {
              if (next) onChange("sortBy", next as SearchSortField);
            }}
            triggerClassName="w-full rounded-lg px-2.5"
          />
        </div>

        <div>
          <label htmlFor="adv-doc-type" className={LABEL_CLASS}>
            Document type
          </label>
          <select
            id="adv-doc-type"
            value={filters.documentType}
            onChange={(e) => onChange("documentType", e.target.value)}
            className={INPUT_CLASS}
          >
            <option value="">All types</option>
            <option value="invoice">Invoice</option>
            <option value="receipt">Receipt</option>
            <option value="credit_note">Credit note</option>
            <option value="non_invoice">Non-invoice</option>
          </select>
        </div>

        <div>
          <label htmlFor="adv-status" className={LABEL_CLASS}>
            Review status
          </label>
          <select
            id="adv-status"
            value={filters.status}
            onChange={(e) => onChange("status", e.target.value)}
            className={INPUT_CLASS}
          >
            <option value="">All statuses</option>
            <option value="verified">Verified</option>
            <option value="needs_review">Needs review</option>
            <option value="resolved">Resolved</option>
            <option value="skipped_non_invoice">Skipped</option>
          </select>
        </div>

        <div>
          <label htmlFor="adv-supplier" className={LABEL_CLASS}>
            Supplier
          </label>
          <input
            id="adv-supplier"
            type="text"
            value={filters.supplier}
            onChange={(e) => onChange("supplier", e.target.value)}
            placeholder="e.g. Star Tech"
            className={INPUT_CLASS}
          />
        </div>

        <div>
          <label htmlFor="adv-currency" className={LABEL_CLASS}>
            Currency
          </label>
          <input
            id="adv-currency"
            type="text"
            maxLength={8}
            value={filters.currency}
            onChange={(e) => onChange("currency", e.target.value)}
            placeholder="e.g. BDT"
            className={INPUT_CLASS}
          />
        </div>

        <div>
          <label htmlFor="adv-date-from" className={LABEL_CLASS}>
            Date from
          </label>
          <input
            id="adv-date-from"
            type="date"
            value={filters.dateFrom}
            onChange={(e) => onChange("dateFrom", e.target.value)}
            className={`${INPUT_CLASS} tabular-nums`}
          />
        </div>

        <div>
          <label htmlFor="adv-date-to" className={LABEL_CLASS}>
            Date to
          </label>
          <input
            id="adv-date-to"
            type="date"
            value={filters.dateTo}
            onChange={(e) => onChange("dateTo", e.target.value)}
            className={`${INPUT_CLASS} tabular-nums`}
          />
        </div>

        <div>
          <label htmlFor="adv-min-total" className={LABEL_CLASS}>
            Min total
          </label>
          <input
            id="adv-min-total"
            type="text"
            value={filters.minTotal}
            onChange={(e) => onChange("minTotal", e.target.value)}
            placeholder="0.00"
            className={`${INPUT_CLASS} tabular-nums`}
          />
        </div>

        <div>
          <label htmlFor="adv-max-total" className={LABEL_CLASS}>
            Max total
          </label>
          <input
            id="adv-max-total"
            type="text"
            value={filters.maxTotal}
            onChange={(e) => onChange("maxTotal", e.target.value)}
            placeholder="10000.00"
            className={`${INPUT_CLASS} tabular-nums`}
          />
        </div>

        <div>
          <label htmlFor="adv-limit" className={LABEL_CLASS}>
            Max results
          </label>
          <select
            id="adv-limit"
            value={filters.limit}
            onChange={(e) => onChange("limit", Number(e.target.value))}
            className={`${INPUT_CLASS} tabular-nums`}
          >
            <option value={10}>10</option>
            <option value={20}>20</option>
            <option value={50}>50</option>
          </select>
        </div>

        <label
          htmlFor="adv-dedupe"
          className="flex h-9 cursor-pointer items-center gap-2 self-end rounded-lg border border-border-solid bg-surface px-2.5 text-xs text-ink select-none"
        >
          <input
            id="adv-dedupe"
            type="checkbox"
            checked={filters.dedupeByDocument}
            onChange={(e) => onChange("dedupeByDocument", e.target.checked)}
            className="h-3.5 w-3.5 accent-accent"
          />
          <span>One hit per file</span>
        </label>
      </div>

      <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
        <button
          type="button"
          onClick={onReset}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border-solid bg-surface px-3 text-xs font-medium text-ink-muted hover:border-border-strong hover:text-ink"
        >
          <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Reset filters</span>
        </button>
        <GlassButton
          type="button"
          material="tinted"
          size="sm"
          disabled={loading}
          onClick={onApply}
          className="rounded-lg bg-accent px-3.5 text-xs font-medium text-surface"
        >
          {loading ? "Applying..." : "Apply filters"}
        </GlassButton>
      </div>
    </div>
  );
}
