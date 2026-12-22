"""Dual-chunk builder: structured invoice_summary cards + overlapping page_chunks."""

import re
from datetime import UTC, datetime
from typing import Any

from bson import Decimal128, ObjectId

from app.shared.normalization import (
    normalize_supplier_name,
    parse_decimal_money,
    to_decimal128,
)

_WHITESPACE_RE = re.compile(r"\s+")
MAX_SUMMARY_ITEMS = 40


def _clean_text(raw: str) -> str:
    return _WHITESPACE_RE.sub(" ", raw or "").strip()


def _to_decimal128_safe(value: Any) -> Decimal128 | None:
    if isinstance(value, Decimal128):
        return value
    return to_decimal128(parse_decimal_money(value))


def split_tokens_with_overlap(
    text: str,
    *,
    chunk_tokens: int = 450,
    overlap_tokens: int = 50,
) -> list[str]:
    cleaned = _clean_text(text)
    if not cleaned:
        return []
    words = cleaned.split(" ")
    if len(words) <= chunk_tokens:
        return [cleaned]
    step = max(1, chunk_tokens - max(0, overlap_tokens))
    chunks: list[str] = []
    start = 0
    while start < len(words):
        end = min(len(words), start + chunk_tokens)
        segment = " ".join(words[start:end]).strip()
        if segment:
            chunks.append(segment)
        if end >= len(words):
            break
        start += step
    return chunks


def build_invoice_summary_chunk(
    *,
    doc: dict[str, Any],
    extraction: dict[str, Any],
    index_version: int,
) -> dict[str, Any] | None:
    eff = extraction.get("effective_data") or {}
    doc_type = str(extraction.get("document_type") or eff.get("document_type") or "invoice")
    inv_no = eff.get("invoice_number")
    supplier = eff.get("supplier_name")
    customer = eff.get("customer_name")
    currency = eff.get("currency")
    inv_date = eff.get("invoice_date")
    total_raw = eff.get("total_raw")
    total_d128 = _to_decimal128_safe(eff.get("total") or total_raw)
    total_str = str(total_d128.to_decimal()) if total_d128 is not None else (
        str(total_raw) if total_raw else None
    )

    parts: list[str] = [f"Document: {doc.get('original_filename', '')}"]
    if doc_type:
        parts.append(f"Type: {doc_type}")
    if inv_no:
        parts.append(f"Invoice: {inv_no}")
    if supplier:
        parts.append(f"Supplier: {supplier}")
    if customer:
        parts.append(f"Customer: {customer}")
    if inv_date:
        parts.append(f"Date: {inv_date}")
    if total_str:
        parts.append(f"Total: {total_str} {currency or ''}".strip())

    line_items = list(eff.get("line_items") or [])
    item_texts = [
        _clean_text(str(item.get("description") or ""))
        for item in line_items[:MAX_SUMMARY_ITEMS]
        if item.get("description")
    ]
    if item_texts:
        parts.append("Items: " + "; ".join(item_texts))

    summary_text = _clean_text(". ".join(parts))
    if not summary_text:
        return None

    norm_sup = eff.get("normalized_supplier_name") or normalize_supplier_name(supplier)
    status_val = str(extraction.get("review_status") or doc.get("review_status") or doc["status"])
    return {
        "owner_id": str(doc["owner_id"]),
        "document_id": ObjectId(str(doc["_id"])),
        "extraction_id": ObjectId(str(extraction["_id"])) if extraction.get("_id") else None,
        "chunk_type": "invoice_summary",
        "page_number": int(extraction.get("start_page", 1)),
        "chunk_order": int(extraction.get("chunk_index", 0)),
        "index_version": index_version,
        "text": summary_text,
        "invoice_number": str(inv_no) if inv_no else None,
        "supplier": str(supplier) if supplier else None,
        "normalized_supplier": norm_sup,
        "customer": str(customer) if customer else None,
        "currency": str(currency) if currency else None,
        "status": status_val,
        "document_type": doc_type,
        "invoice_date": str(inv_date) if inv_date else None,
        "total": total_d128,
        "schema_version": 1,
        "updated_at": datetime.now(tz=UTC),
    }


def build_page_chunks(
    *,
    doc: dict[str, Any],
    pages: list[dict[str, Any]],
    index_version: int,
    primary_meta: dict[str, Any] | None = None,
    chunk_tokens: int = 450,
    overlap_tokens: int = 50,
) -> list[dict[str, Any]]:
    meta = primary_meta or {}
    chunks: list[dict[str, Any]] = []
    header_prefix = _clean_text(
        " | ".join(
            p
            for p in [
                str(doc.get("original_filename") or ""),
                f"Supplier: {meta['supplier']}" if meta.get("supplier") else "",
                f"Invoice: {meta['invoice_number']}" if meta.get("invoice_number") else "",
            ]
            if p
        )
    )
    status_val = str(doc.get("review_status") or doc.get("status") or "completed")
    for page in pages:
        if page.get("status") != "completed":
            continue
        raw_text = str(page.get("text") or "")
        page_num = int(page.get("page_number", 1))
        for order, body in enumerate(
            split_tokens_with_overlap(
                raw_text, chunk_tokens=chunk_tokens, overlap_tokens=overlap_tokens
            )
        ):
            full_text = f"{header_prefix}. {body}" if header_prefix else body
            chunks.append(
                {
                    "owner_id": str(doc["owner_id"]),
                    "document_id": ObjectId(str(doc["_id"])),
                    "extraction_id": None,
                    "chunk_type": "page_chunk",
                    "page_number": page_num,
                    "chunk_order": order,
                    "index_version": index_version,
                    "text": full_text,
                    "invoice_number": meta.get("invoice_number"),
                    "supplier": meta.get("supplier"),
                    "normalized_supplier": meta.get("normalized_supplier"),
                    "customer": meta.get("customer"),
                    "currency": meta.get("currency"),
                    "status": status_val,
                    "document_type": meta.get("document_type"),
                    "invoice_date": meta.get("invoice_date"),
                    "total": meta.get("total"),
                    "schema_version": 1,
                    "updated_at": datetime.now(tz=UTC),
                }
            )
    return chunks
