"""Background indexing helper, status sync, and search DTO mappers."""

import re
import time
from typing import Any

from bson import Decimal128
from redis.asyncio import Redis

from app.core.config import Settings
from app.features.documents.repository import DocumentRepository
from app.features.search.cache import bump_owner_cache_version
from app.features.search.chunker import build_invoice_summary_chunk, build_page_chunks
from app.features.search.embedder import Embedder
from app.features.search.repository import SearchRepository
from app.features.search.schemas import SearchHitDTO
from app.features.validation.repository import ValidationRepository


def _d128_str(val: Any) -> str | None:
    if isinstance(val, Decimal128):
        return str(val.to_decimal())
    return str(val) if val is not None else None


def _extract_highlights(meta: Any) -> list[str]:
    snippets: list[str] = []
    if not isinstance(meta, list):
        return snippets
    for entry in meta[:3]:
        parts = entry.get("texts") if isinstance(entry, dict) else None
        if isinstance(parts, list):
            joined = "".join(str(p.get("value") or "") for p in parts if isinstance(p, dict))
            if joined.strip():
                snippets.append(joined.strip()[:220])
    return snippets


def build_matched_snippet(text: str, query: str | None = None, window: int = 220) -> str:
    cleaned = text.strip()
    if len(cleaned) <= window or not query:
        return cleaned[:window]
    lower = cleaned.lower()
    terms = [t for t in re.split(r"\s+", query.strip().lower()) if len(t) >= 2]
    hit_pos = -1
    for term in terms:
        pos = lower.find(term)
        if pos != -1 and (hit_pos == -1 or pos < hit_pos):
            hit_pos = pos
    if hit_pos == -1:
        return cleaned[:window]
    start = max(0, hit_pos - 60)
    end = min(len(cleaned), start + window)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(cleaned) else ""
    return f"{prefix}{cleaned[start:end].strip()}{suffix}"


def resolve_chunk_status(doc: dict[str, Any], extraction: dict[str, Any] | None) -> str:
    if extraction is not None:
        if extraction.get("review_status"):
            return str(extraction["review_status"])
        if extraction.get("document_type") == "non_invoice":
            return "skipped_non_invoice"
        if extraction.get("needs_review"):
            return "needs_review"
    return str(doc.get("review_status") or doc.get("status") or "completed")


def chunk_to_hit(row: dict[str, Any], query: str | None = None) -> SearchHitDTO:
    score_details = row.get("scoreDetails")
    score_val = (
        float(score_details["value"])
        if isinstance(score_details, dict) and score_details.get("value") is not None
        else (float(row["score"]) if row.get("score") is not None else None)
    )
    text = str(row.get("text") or "")
    highlights = _extract_highlights(row.get("highlights_meta"))
    snippet = highlights[0] if highlights else build_matched_snippet(text, query=query)
    return SearchHitDTO(
        chunk_id=str(row["_id"]) if row.get("_id") else None,
        document_id=str(row["document_id"]),
        extraction_id=str(row["extraction_id"]) if row.get("extraction_id") else None,
        chunk_type=str(row.get("chunk_type") or "invoice_summary"),
        page_number=row.get("page_number"),
        score=round(score_val, 6) if score_val is not None else None,
        invoice_number=row.get("invoice_number"),
        supplier=row.get("supplier"),
        customer=row.get("customer"),
        currency=row.get("currency"),
        status=row.get("status"),
        document_type=row.get("document_type"),
        invoice_date=row.get("invoice_date"),
        total=_d128_str(row.get("total")),
        snippet=snippet,
        highlights=highlights,
        created_at=row.get("updated_at"),
    )


def extraction_to_hit(row: dict[str, Any]) -> SearchHitDTO:
    eff = row.get("effective_data") or {}
    inv_no = eff.get("invoice_number")
    sup = eff.get("supplier_name")
    total_str = _d128_str(eff.get("total"))
    curr = eff.get("currency")
    snippet = " | ".join(
        p for p in [sup, inv_no, f"{total_str} {curr or ''}".strip() if total_str else ""] if p
    )
    return SearchHitDTO(
        document_id=str(row["document_id"]),
        extraction_id=str(row["_id"]),
        chunk_type="invoice_summary",
        page_number=int(row.get("start_page", 1)),
        invoice_number=str(inv_no) if inv_no else None,
        supplier=str(sup) if sup else None,
        customer=str(eff.get("customer_name")) if eff.get("customer_name") else None,
        currency=str(curr) if curr else None,
        status=str(row.get("review_status") or row.get("status") or ""),
        document_type=str(row.get("document_type") or ""),
        invoice_date=str(eff.get("invoice_date")) if eff.get("invoice_date") else None,
        total=total_str,
        snippet=snippet[:220],
        created_at=row.get("created_at"),
    )


async def index_document_search(
    *,
    document_id: str,
    doc_repo: DocumentRepository,
    val_repo: ValidationRepository,
    search_repo: SearchRepository,
    embedder: Embedder,
    redis: Redis | None,
    settings: Settings,
) -> int:
    doc = await doc_repo.find_document(document_id)
    if doc is None:
        return 0
    owner_id = str(doc["owner_id"])
    version = time.time_ns()
    extractions = await val_repo.list_extractions_for_doc(owner_id, document_id)
    chunks: list[dict[str, Any]] = []
    primary_meta: dict[str, Any] = {}
    for ext in extractions:
        card = build_invoice_summary_chunk(doc=doc, extraction=ext, index_version=version)
        if card is not None:
            card["status"] = resolve_chunk_status(doc, ext)
            chunks.append(card)
            if not primary_meta:
                primary_meta = card

    pages: list[dict[str, Any]] = []
    page_num = 1
    while True:
        batch, total = await doc_repo.list_pages_paginated(
            document_id, page=page_num, page_size=100, include_blocks=False
        )
        if not batch:
            break
        pages.extend(batch)
        if (page_num * 100) >= total:
            break
        page_num += 1

    chunks.extend(
        build_page_chunks(
            doc=doc,
            pages=pages,
            index_version=version,
            primary_meta=primary_meta,
            chunk_tokens=settings.search_chunk_tokens,
            overlap_tokens=settings.search_chunk_overlap_tokens,
        )
    )
    if not chunks:
        await search_repo.delete_chunks_for_document(owner_id, document_id)
        await bump_owner_cache_version(redis, owner_id)
        return 0

    vectors = await embedder.embed_passages([c["text"] for c in chunks])
    for chunk, vec in zip(chunks, vectors, strict=True):
        chunk["embedding"] = vec
    written = await search_repo.replace_document_chunks(
        owner_id=owner_id,
        document_id=document_id,
        index_version=version,
        chunks=chunks,
    )
    await bump_owner_cache_version(redis, owner_id)
    return written
