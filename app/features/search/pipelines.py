"""Pure MongoDB Atlas pipeline builders for $search, $vectorSearch, and $rankFusion."""

from decimal import Decimal
from typing import Any

from app.shared.normalization import normalize_supplier_name, to_decimal128


def build_vector_filter(
    *,
    owner_id: str,
    status: str | None = None,
    currency: str | None = None,
    supplier: str | None = None,
    document_type: str | None = None,
) -> dict[str, Any]:
    clauses: list[dict[str, Any]] = [{"owner_id": {"$eq": owner_id}}]
    if status:
        clauses.append({"status": {"$eq": status}})
    if currency:
        clauses.append({"currency": {"$eq": currency.upper()}})
    if supplier:
        norm = normalize_supplier_name(supplier)
        if norm:
            clauses.append({"normalized_supplier": {"$eq": norm}})
    if document_type:
        clauses.append({"document_type": {"$eq": document_type}})
    return clauses[0] if len(clauses) == 1 else {"$and": clauses}


def build_lexical_filters(
    *,
    owner_id: str,
    status: str | None = None,
    currency: str | None = None,
    supplier: str | None = None,
    document_type: str | None = None,
) -> list[dict[str, Any]]:
    filters: list[dict[str, Any]] = [{"equals": {"path": "owner_id", "value": owner_id}}]
    if status:
        filters.append({"equals": {"path": "status", "value": status}})
    if currency:
        filters.append({"equals": {"path": "currency", "value": currency.upper()}})
    if supplier:
        norm = normalize_supplier_name(supplier)
        if norm:
            filters.append({"equals": {"path": "normalized_supplier", "value": norm}})
    if document_type:
        filters.append({"equals": {"path": "document_type", "value": document_type}})
    return filters


def build_range_post_match(
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    min_total: Decimal | None = None,
    max_total: Decimal | None = None,
) -> dict[str, Any] | None:
    match: dict[str, Any] = {}
    if date_from or date_to:
        d_q: dict[str, Any] = {}
        if date_from:
            d_q["$gte"] = date_from
        if date_to:
            d_q["$lte"] = date_to
        match["invoice_date"] = d_q
    if min_total is not None or max_total is not None:
        t_q: dict[str, Any] = {}
        if min_total is not None:
            t_q["$gte"] = to_decimal128(min_total)
        if max_total is not None:
            t_q["$lte"] = to_decimal128(max_total)
        match["total"] = t_q
    return match or None


def build_lexical_compound(
    *,
    owner_id: str,
    query: str,
    filters: dict[str, Any],
) -> dict[str, Any]:
    """Boost exact un-fuzzed invoice_number matches above fuzzy text/supplier matches."""
    return {
        "filter": build_lexical_filters(owner_id=owner_id, **filters),
        "should": [
            {
                "text": {
                    "query": query,
                    "path": "invoice_number",
                    "score": {"boost": {"value": 5.0}},
                }
            },
            {
                "text": {
                    "query": query,
                    "path": ["text", "supplier", "customer"],
                    "fuzzy": {"maxEdits": 1},
                }
            },
            {
                "text": {
                    "query": query,
                    "path": "invoice_number",
                    "fuzzy": {"maxEdits": 1},
                    "score": {"boost": {"value": 0.5}},
                }
            },
        ],
        "minimumShouldMatch": 1,
    }


def build_keyword_pipeline(
    *,
    owner_id: str,
    query: str,
    lexical_index: str,
    limit: int,
    filters: dict[str, Any],
    range_match: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    candidate_limit = min(200, max(limit * 8, 80)) if range_match else limit
    pipeline: list[dict[str, Any]] = [
        {
            "$search": {
                "index": lexical_index,
                "compound": build_lexical_compound(
                    owner_id=owner_id, query=query, filters=filters
                ),
                "highlight": {"path": ["text", "invoice_number", "supplier", "customer"]},
            }
        },
        {"$limit": candidate_limit},
        {
            "$project": {
                "embedding": 0,
                "score": {"$meta": "searchScore"},
                "highlights_meta": {"$meta": "searchHighlights"},
            }
        },
    ]
    if range_match:
        pipeline.append({"$match": range_match})
        pipeline.append({"$limit": limit})
    return pipeline


def build_semantic_pipeline(
    *,
    owner_id: str,
    query_vector: list[float],
    vector_index: str,
    limit: int,
    filters: dict[str, Any],
    range_match: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    candidate_limit = min(200, max(limit * 8, 80)) if range_match else limit
    pipeline: list[dict[str, Any]] = [
        {
            "$vectorSearch": {
                "index": vector_index,
                "path": "embedding",
                "queryVector": query_vector,
                "filter": build_vector_filter(owner_id=owner_id, **filters),
                "numCandidates": max(100, candidate_limit * 10),
                "limit": candidate_limit,
            }
        },
        {"$project": {"embedding": 0, "score": {"$meta": "vectorSearchScore"}}},
    ]
    if range_match:
        pipeline.append({"$match": range_match})
        pipeline.append({"$limit": limit})
    return pipeline


def build_hybrid_pipeline(
    *,
    owner_id: str,
    query: str,
    query_vector: list[float],
    vector_index: str,
    lexical_index: str,
    limit: int,
    filters: dict[str, Any],
    range_match: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    branch_limit = min(120, max(limit * 4, 40)) if range_match else min(60, max(limit * 3, 30))
    vec_branch: list[dict[str, Any]] = [
        {
            "$vectorSearch": {
                "index": vector_index,
                "path": "embedding",
                "queryVector": query_vector,
                "filter": build_vector_filter(owner_id=owner_id, **filters),
                "numCandidates": max(60, branch_limit * 6),
                "limit": branch_limit,
            }
        }
    ]
    lex_branch: list[dict[str, Any]] = [
        {
            "$search": {
                "index": lexical_index,
                "compound": build_lexical_compound(
                    owner_id=owner_id, query=query, filters=filters
                ),
            }
        },
        {"$limit": branch_limit},
    ]
    if range_match:
        vec_branch.append({"$match": range_match})
        vec_branch.append({"$limit": limit * 2})
        lex_branch.append({"$match": range_match})
        lex_branch.append({"$limit": limit * 2})
    return [
        {
            "$rankFusion": {
                "input": {"pipelines": {"vector": vec_branch, "lexical": lex_branch}},
                "combination": {"weights": {"vector": 0.5, "lexical": 0.5}},
                "scoreDetails": True,
            }
        },
        {"$project": {"embedding": 0, "scoreDetails": {"$meta": "scoreDetails"}}},
        {"$limit": limit},
    ]


def filter_hybrid_rows_by_lexical_gate(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep only lexical-matched rows in hybrid mode to drop noisy vector-only hits."""
    gated: list[dict[str, Any]] = []
    for row in rows:
        sd = row.get("scoreDetails")
        details = sd.get("details") if isinstance(sd, dict) else None
        if not isinstance(details, list):
            gated.append(row)
            continue
        lex_score = 0.0
        for entry in details:
            if isinstance(entry, dict) and entry.get("inputPipelineName") == "lexical":
                raw_val = entry.get("value")
                lex_score = float(raw_val) if raw_val is not None else 0.0
                break
        if lex_score > 0.0:
            gated.append(row)
    return gated
