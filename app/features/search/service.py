"""Task 5 search service: validation, mode routing, document dedup, and Redis caching."""

from decimal import Decimal
from typing import Any

from redis.asyncio import Redis

from app.core.config import Settings
from app.features.search.cache import (
    get_cached_query_vector,
    get_cached_search_response,
    set_cached_query_vector,
    set_cached_search_response,
)
from app.features.search.embedder import Embedder
from app.features.search.indexer import chunk_to_hit, extraction_to_hit
from app.features.search.pipelines import filter_hybrid_rows_by_lexical_gate
from app.features.search.repository import SearchRepository
from app.features.search.schemas import (
    PaginatedSearchResponse,
    SearchHitDTO,
    SearchMode,
    SearchSortField,
)
from app.shared.normalization import parse_decimal_money


class SearchValidationError(ValueError):
    """Raised on invalid numeric or date filter parameters."""


def _parse_money_param(raw: str | None, name: str) -> Decimal | None:
    if raw is None or not raw.strip():
        return None
    parsed = parse_decimal_money(raw)
    if parsed is None:
        raise SearchValidationError(f"Invalid numeric value for '{name}'.")
    return parsed


def _dedupe_hits(hits: list[SearchHitDTO], limit: int) -> list[SearchHitDTO]:
    seen: set[str] = set()
    unique: list[SearchHitDTO] = []
    for hit in hits:
        if hit.document_id in seen:
            continue
        seen.add(hit.document_id)
        unique.append(hit)
        if len(unique) >= limit:
            break
    return unique


class SearchService:
    def __init__(
        self,
        *,
        search_repo: SearchRepository,
        embedder: Embedder,
        redis: Redis | None,
        settings: Settings,
    ) -> None:
        self._repo = search_repo
        self._embedder = embedder
        self._redis = redis
        self._settings = settings

    async def _embed_query_cached(self, query: str) -> list[float]:
        cached = await get_cached_query_vector(self._redis, self._settings.embedding_model, query)
        if cached is not None:
            return cached
        vec = await self._embedder.embed_query(query)
        await set_cached_query_vector(
            self._redis,
            self._settings.embedding_model,
            query,
            vec,
            ttl_seconds=self._settings.search_qvec_cache_ttl,
        )
        return vec

    async def search(
        self,
        *,
        owner_id: str,
        q: str | None = None,
        mode: SearchMode = "hybrid",
        status: str | None = None,
        currency: str | None = None,
        supplier: str | None = None,
        document_type: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        min_total: str | None = None,
        max_total: str | None = None,
        sort_by: SearchSortField = "relevance",
        cursor: str | None = None,
        dedupe_by_document: bool = True,
        limit: int = 20,
    ) -> PaginatedSearchResponse:
        min_d = _parse_money_param(min_total, "min_total")
        max_d = _parse_money_param(max_total, "max_total")
        if min_d is not None and max_d is not None and min_d > max_d:
            raise SearchValidationError("'min_total' cannot be greater than 'max_total'.")
        if date_from and date_to and date_from > date_to:
            raise SearchValidationError("'date_from' cannot be after 'date_to'.")

        clean_q = q.strip() if q else ""
        effective_mode: SearchMode = "filter" if not clean_q else mode
        cache_params: dict[str, Any] = {
            "v": 2,
            "q": clean_q.lower(),
            "mode": effective_mode,
            "status": status,
            "currency": currency,
            "supplier": supplier,
            "document_type": document_type,
            "date_from": date_from,
            "date_to": date_to,
            "min_total": str(min_d) if min_d is not None else None,
            "max_total": str(max_d) if max_d is not None else None,
            "sort_by": sort_by,
            "cursor": cursor,
            "dedupe": dedupe_by_document,
            "limit": limit,
        }
        cached_res = await get_cached_search_response(self._redis, owner_id, cache_params)
        if cached_res is not None:
            return PaginatedSearchResponse(**{**cached_res, "cached": True})

        if effective_mode == "filter":
            rows, next_cursor = await self._repo.search_filter_only(
                owner_id=owner_id,
                status=status,
                currency=currency,
                supplier=supplier,
                document_type=document_type,
                date_from=date_from,
                date_to=date_to,
                min_total=min_d,
                max_total=max_d,
                sort_by=sort_by,
                cursor=cursor,
                limit=limit,
            )
            hits = [extraction_to_hit(r) for r in rows]
            response = PaginatedSearchResponse(
                items=hits,
                mode_used="filter",
                index_status="not_required",
                next_cursor=next_cursor,
                returned=len(hits),
            )
        else:
            fetch_limit = min(50, limit * 3) if dedupe_by_document else limit
            filters = {
                "status": status,
                "currency": currency,
                "supplier": supplier,
                "document_type": document_type,
            }
            range_match = self._repo.build_range_match(
                date_from=date_from, date_to=date_to, min_total=min_d, max_total=max_d
            )
            if effective_mode == "keyword":
                rows = await self._repo.search_keyword(
                    owner_id=owner_id,
                    query=clean_q,
                    lexical_index=self._settings.search_lexical_index_name,
                    limit=fetch_limit,
                    filters=filters,
                    range_match=range_match,
                )
            elif effective_mode == "semantic":
                qvec = await self._embed_query_cached(clean_q)
                rows = await self._repo.search_semantic(
                    owner_id=owner_id,
                    query_vector=qvec,
                    vector_index=self._settings.search_vector_index_name,
                    limit=fetch_limit,
                    filters=filters,
                    range_match=range_match,
                )
            else:
                qvec = await self._embed_query_cached(clean_q)
                rows = await self._repo.search_hybrid(
                    owner_id=owner_id,
                    query=clean_q,
                    query_vector=qvec,
                    vector_index=self._settings.search_vector_index_name,
                    lexical_index=self._settings.search_lexical_index_name,
                    limit=fetch_limit,
                    filters=filters,
                    range_match=range_match,
                )
                rows = filter_hybrid_rows_by_lexical_gate(rows)
            raw_hits = [chunk_to_hit(r, query=clean_q) for r in rows]
            hits = _dedupe_hits(raw_hits, limit) if dedupe_by_document else raw_hits[:limit]
            response = PaginatedSearchResponse(
                items=hits,
                mode_used=effective_mode,
                index_status="ready",
                next_cursor=None,
                returned=len(hits),
            )

        await set_cached_search_response(
            self._redis,
            owner_id,
            cache_params,
            response.model_dump(mode="json"),
            ttl_seconds=self._settings.search_res_cache_ttl,
        )
        return response
