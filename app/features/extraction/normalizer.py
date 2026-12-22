"""Task 2 extraction normalizer delegating shared cleaners to app.shared.normalization."""

from typing import Any

from app.core.error_codes import ErrorCode
from app.features.extraction.schemas import InvoiceExtractionOutput
from app.shared.normalization import (
    build_business_key,
    normalize_currency,
    normalize_date,
    normalize_invoice_number,
    normalize_supplier_name,
    parse_decimal_money,
    to_decimal128,
)

__all__ = [
    "build_business_key",
    "normalize_currency",
    "normalize_date",
    "normalize_extraction",
    "normalize_invoice_number",
    "normalize_supplier_name",
    "parse_decimal_money",
    "to_decimal128",
]


def normalize_extraction(
    output: InvoiceExtractionOutput,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Convert raw LLM extraction strings into typed MongoDB-ready effective_data."""
    warnings: list[dict[str, Any]] = []
    iso_date, ambiguous_date = normalize_date(output.invoice_date)
    if ambiguous_date:
        warnings.append(
            {
                "code": ErrorCode.AMBIGUOUS_DATE_FORMAT.value,
                "raw_date": output.invoice_date,
                "parsed_as_dd_mm": iso_date,
            }
        )
    currency = normalize_currency(output.currency)
    subtotal = parse_decimal_money(output.subtotal)
    tax = parse_decimal_money(output.tax)
    discount = parse_decimal_money(output.discount)
    total = parse_decimal_money(output.total)
    norm_supplier = normalize_supplier_name(output.supplier_name)
    norm_inv = normalize_invoice_number(output.invoice_number)
    biz_key = build_business_key(norm_supplier, norm_inv, iso_date, total)

    items: list[dict[str, Any]] = []
    for idx, item in enumerate(output.line_items):
        items.append(
            {
                "line_index": idx,
                "description": item.description,
                "quantity_raw": item.quantity,
                "quantity": to_decimal128(parse_decimal_money(item.quantity)),
                "unit_price_raw": item.unit_price,
                "unit_price": to_decimal128(parse_decimal_money(item.unit_price)),
                "amount_raw": item.amount,
                "amount": to_decimal128(parse_decimal_money(item.amount)),
                "page_number": item.page_number,
            }
        )

    effective: dict[str, Any] = {
        "document_type": output.document_type,
        "invoice_number": output.invoice_number,
        "normalized_invoice_number": norm_inv,
        "invoice_date_raw": output.invoice_date,
        "invoice_date": iso_date,
        "supplier_name": output.supplier_name,
        "normalized_supplier_name": norm_supplier,
        "customer_name": output.customer_name,
        "currency_raw": output.currency,
        "currency": currency,
        "subtotal_raw": output.subtotal,
        "subtotal": to_decimal128(subtotal),
        "tax_raw": output.tax,
        "tax": to_decimal128(tax),
        "discount_raw": output.discount,
        "discount": to_decimal128(discount),
        "total_raw": output.total,
        "total": to_decimal128(total),
        "business_key": biz_key,
        "line_items": items,
    }
    return effective, warnings
