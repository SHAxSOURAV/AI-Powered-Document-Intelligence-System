"""MongoDB repository for search_chunks, ESR filter queries, and Atlas hybrid search."""

from decimal import Decimal
from typing import Any

from bson import ObjectId
from pymongo import UpdateOne
from pymongo.asynchronous.collection import AsyncCollection
from pymongo.errors import OperationFailure

from app.core.database import MongoDatabaseType
from app.features.search.cursors import build_keyset_clause, decode_cursor, encode_cursor
from app.features.search.pipelines import (
    build_hybrid_pipeline,
    build_keyword_pipeline,
    build_range_post_match,
    build_semantic_pipeline,
)
from app.features.search.schemas import SearchSortField
from app.shared.normalization import normalize_supplier_name, to_decimal128

SEARCH_CHUNKS_COLLECTION = "search_chunks"
EXTRACTIONS_COLLECTION = "extractions"
OLD_CHUNKS_INDEX_NAME = "idx_search_chunks_doc_type_page"
UNIQUE_CHUNKS_INDEX_NAME = "uq_search_chunks_doc_type_page"
_INDEX_ERROR_CODES = frozenset({31082, 6047401, 40324})
_INDEX_ERROR_SUBSTRINGS = (
    "index not found",
    "no such index",
    "index is building",
    "cannot find index",
)


class SearchIndexNotReadyError(Exception):
    """Raised when Atlas Search or Vector Search index is missing or still building."""


def is_index_not_ready_error(exc: OperationFailure) -> bool:
    """Match only genuine missing/building Atlas index errors, never query syntax bugs."""
    code = getattr(exc, "code", None)
    if code in _INDEX_ERROR_CODES:
        return True
    msg = str(exc).lower()
    return any(tok in msg for tok in _INDEX_ERROR_SUBSTRINGS)


class SearchRepository:
    def __init__(self, database: MongoDatabaseType) -> None:
        self._chunks: AsyncCollection[dict[str, Any]] = database[SEARCH_CHUNKS_COLLECTION]
        self._extractions: AsyncCollection[dict[str, Any]] = database[EXTRACTIONS_COLLECTION]

    async def ensure_indexes(self) -> None:
        existing = await self._chunks.index_information()
        if OLD_CHUNKS_INDEX_NAME in existing and not existing[OLD_CHUNKS_INDEX_NAME].get("unique"):
            await self._chunks.drop_index(OLD_CHUNKS_INDEX_NAME)
        await self._chunks.create_index(
            [("document_id", 1), ("chunk_type", 1), ("page_number", 1), ("chunk_order", 1)],
            unique=True,
            name=UNIQUE_CHUNKS_INDEX_NAME,
        )
        await self._chunks.create_index(
            [("owner_id", 1), ("document_id", 1), ("index_version", 1)],
            name="idx_search_chunks_owner_doc_ver",
        )
        await self._extractions.create_index(
            [("owner_id", 1), ("review_status", 1), ("effective_data.invoice_date", -1)],
            name="idx_extractions_owner_status_date",
        )
        await self._extractions.create_index(
            [("owner_id", 1), ("effective_data.currency", 1), ("effective_data.total", 1)],
            name="idx_extractions_owner_curr_total",
        )

    async def replace_document_chunks(
        self,
        *,
        owner_id: str,
        document_id: str,
        index_version: int,
        chunks: list[dict[str, Any]],
        batch_size: int = 64,
    ) -> int:
        if not ObjectId.is_valid(document_id):
            return 0
        doc_oid = ObjectId(document_id)
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            ops = [
                UpdateOne(
                    {
                        "document_id": doc_oid,
                        "chunk_type": c["chunk_type"],
                        "page_number": c.get("page_number"),
                        "chunk_order": c.get("chunk_order", 0),
                    },
                    {"$set": c},
                    upsert=True,
                )
                for c in batch
            ]
            await self._chunks.bulk_write(ops, ordered=False)
        await self._chunks.delete_many(
            {
                "owner_id": owner_id,
                "document_id": doc_oid,
                "index_version": {"$lt": index_version},
            }
        )
        return len(chunks)

    async def delete_chunks_for_document(self, owner_id: str, document_id: str) -> None:
        if not ObjectId.is_valid(document_id):
            return
        await self._chunks.delete_many({"owner_id": owner_id, "document_id": ObjectId(document_id)})

    def build_range_match(
        self,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
        min_total: Decimal | None = None,
        max_total: Decimal | None = None,
    ) -> dict[str, Any] | None:
        return build_range_post_match(
            date_from=date_from,
            date_to=date_to,
            min_total=min_total,
            max_total=max_total,
        )

    async def search_filter_only(
        self,
        *,
        owner_id: str,
        status: str | None,
        currency: str | None,
        supplier: str | None,
        document_type: str | None,
        date_from: str | None,
        date_to: str | None,
        min_total: Decimal | None,
        max_total: Decimal | None,
        sort_by: SearchSortField,
        cursor: str | None,
        limit: int,
    ) -> tuple[list[dict[str, Any]], str | None]:
        query: dict[str, Any] = {"owner_id": owner_id}
        if status:
            query["review_status"] = status
        if currency:
            query["effective_data.currency"] = currency.upper()
        if supplier:
            norm = normalize_supplier_name(supplier)
            if norm:
                query["effective_data.normalized_supplier_name"] = norm
        if document_type:
            query["document_type"] = document_type
        if date_from or date_to:
            d_q: dict[str, Any] = {}
            if date_from:
                d_q["$gte"] = date_from
            if date_to:
                d_q["$lte"] = date_to
            query["effective_data.invoice_date"] = d_q
        if min_total is not None or max_total is not None:
            t_q: dict[str, Any] = {}
            if min_total is not None:
                t_q["$gte"] = to_decimal128(min_total)
            if max_total is not None:
                t_q["$lte"] = to_decimal128(max_total)
            query["effective_data.total"] = t_q

        sort_field = {
            "invoice_date": "effective_data.invoice_date",
            "total": "effective_data.total",
            "created_at": "created_at",
            "relevance": "created_at",
        }[sort_by]
        last_s, last_id = decode_cursor(cursor)
        if last_id is not None:
            keyset = build_keyset_clause(sort_field=sort_field, last_s=last_s, last_id=last_id)
            query.setdefault("$and", []).append(keyset)

        db_cursor = (
            self._extractions.find(query)
            .sort([(sort_field, -1), ("_id", -1)])
            .limit(limit + 1)
        )
        rows = [doc async for doc in db_cursor]
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = None
        if has_more and rows:
            tail = rows[-1]
            eff = tail.get("effective_data") or {}
            if sort_field == "created_at":
                tail_val = tail.get("created_at")
            elif sort_field == "effective_data.invoice_date":
                tail_val = eff.get("invoice_date")
            else:
                tail_val = eff.get("total")
            next_cursor = encode_cursor(tail_val, tail["_id"])
        return rows, next_cursor

    async def _run_chunk_pipeline(self, pipeline: list[dict[str, Any]]) -> list[dict[str, Any]]:
        try:
            cur = await self._chunks.aggregate(pipeline)
            return [doc async for doc in cur]
        except OperationFailure as exc:
            if is_index_not_ready_error(exc):
                raise SearchIndexNotReadyError(str(exc)) from exc
            raise

    async def search_keyword(
        self,
        *,
        owner_id: str,
        query: str,
        lexical_index: str,
        limit: int,
        filters: dict[str, Any],
        range_match: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        return await self._run_chunk_pipeline(
            build_keyword_pipeline(
                owner_id=owner_id,
                query=query,
                lexical_index=lexical_index,
                limit=limit,
                filters=filters,
                range_match=range_match,
            )
        )

    async def search_semantic(
        self,
        *,
        owner_id: str,
        query_vector: list[float],
        vector_index: str,
        limit: int,
        filters: dict[str, Any],
        range_match: dict[str, Any] | None,
    ) -> list[dict[str, Any]]:
        return await self._run_chunk_pipeline(
            build_semantic_pipeline(
                owner_id=owner_id,
                query_vector=query_vector,
                vector_index=vector_index,
                limit=limit,
                filters=filters,
                range_match=range_match,
            )
        )

    async def search_hybrid(
        self,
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
        return await self._run_chunk_pipeline(
            build_hybrid_pipeline(
                owner_id=owner_id,
                query=query,
                query_vector=query_vector,
                vector_index=vector_index,
                lexical_index=lexical_index,
                limit=limit,
                filters=filters,
                range_match=range_match,
            )
        )
