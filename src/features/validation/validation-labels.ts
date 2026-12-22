import type { ValidationErrorItem } from "./types";

const RULE_LABELS: Record<string, string> = {
  MISSING_REQUIRED_FIELD: "Missing field",
  INVALID_NUMERIC_VALUE: "Invalid number",
  INVALID_DATE_FORMAT: "Invalid date",
  LINE_ITEM_MATH_MISMATCH: "Line math",
  SUBTOTAL_MISMATCH: "Subtotal mismatch",
  TOTAL_MISMATCH: "Total mismatch",
  ROUNDING_VARIANCE: "Rounding drift",
  DUPLICATE_INVOICE: "Duplicate",
  DUPLICATE_CONFLICT: "Duplicate conflict",
  DUPLICATE_INVOICE_SUSPECTED: "Possible duplicate",
  DUPLICATE_FILE_HASH: "Duplicate file",
  CROSS_VERIFY_MISMATCH: "Verify mismatch",
  MISSING_COUNTERPART: "No match",
  AMBIGUOUS_MATCH: "Ambiguous match",
  HIGH_VALUE_REVIEW: "High value",
  SUPPLIER_CUSTOMER_CONFLICT: "Same party",
  GROUNDING_MISMATCH: "Unverified quote",
  LOW_OCR_CONFIDENCE: "Low OCR",
  LOW_IMAGE_QUALITY: "Low quality",
  AMBIGUOUS_DATE_FORMAT: "Unclear date",
};

const FIELD_LABELS: Record<string, string> = {
  invoice_number: "Invoice no",
  invoice_date: "Date",
  supplier_name: "Supplier",
  customer_name: "Customer",
  currency: "Currency",
  subtotal: "Subtotal",
  tax: "Tax",
  discount: "Discount",
  total: "Total",
  sha256_hash: "File hash",
};

export function formatRuleLabel(code: string): string {
  return RULE_LABELS[code] ?? code.toLowerCase().replaceAll("_", " ");
}

export function formatFieldLabel(field: string | null): string | null {
  if (!field) return null;
  if (FIELD_LABELS[field]) return FIELD_LABELS[field];
  const lineMatch = field.match(/^line_items\.(\d+)\.(.+)$/);
  if (lineMatch) {
    const rowNum = Number(lineMatch[1]) + 1;
    const col = lineMatch[2].replaceAll("_", " ");
    return `Row ${rowNum} ${col}`;
  }
  return field.replaceAll("_", " ");
}

export function formatIssueMessage(item: ValidationErrorItem): string {
  const fieldLabel = formatFieldLabel(item.field);
  if (item.rule_code === "MISSING_REQUIRED_FIELD" && fieldLabel) {
    return `${fieldLabel} not found.`;
  }
  if (item.rule_code === "GROUNDING_MISMATCH" && fieldLabel) {
    return `${fieldLabel} quote not found in text.`;
  }
  if (item.rule_code === "DUPLICATE_INVOICE") {
    return "Matches an existing invoice.";
  }
  if (item.rule_code === "DUPLICATE_INVOICE_SUSPECTED") {
    return "Looks similar to an existing invoice.";
  }
  if (item.rule_code === "ROUNDING_VARIANCE" && item.delta) {
    return `Small rounding diff (${item.delta}).`;
  }
  if (item.rule_code === "TOTAL_MISMATCH" && item.expected && item.actual) {
    return `Expected ${item.expected}, got ${item.actual}.`;
  }
  if (item.rule_code === "SUBTOTAL_MISMATCH" && item.expected && item.actual) {
    return `Items sum ${item.expected}, got ${item.actual}.`;
  }
  if (item.rule_code === "LINE_ITEM_MATH_MISMATCH" && item.expected && item.actual) {
    return `Expected ${item.expected}, got ${item.actual}.`;
  }
  if (item.rule_code === "SUPPLIER_CUSTOMER_CONFLICT") {
    return "Supplier and customer look the same.";
  }
  if (item.rule_code === "INVALID_DATE_FORMAT" && item.actual) {
    return `Invalid date: ${item.actual}.`;
  }
  return item.message;
}
