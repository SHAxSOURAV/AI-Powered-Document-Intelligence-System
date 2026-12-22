"""Unit tests for Task 5 cursors, pipelines, error classification, and delete guards."""

from typing import Any

import pytest
from bson import Decimal128, ObjectId
from pymongo.errors import OperationFailure

from app.core.config import Settings
from app.features.documents.cascade import DocumentActiveError, cascade_delete_document
from app.features.search.chunker import (
    build_invoice_summary_chunk,
    build_page_chunks,
    split_tokens_with_overlap,
)
from app.features.search.cursors import build_keyset_clause, decode_cursor, encode_cursor
from app.features.search.indexer import build_matched_snippet, resolve_chunk_status
from app.features.search.pipelines import (
    build_hybrid_pipeline,
    build_keyword_pipeline,
    build_semantic_pipeline,
    filter_hybrid_rows_by_lexical_gate,
)
from app.features.search.repository import is_index_not_ready_error


class _MemRedis:
    def __init__(self) -> None:
        self.kv: dict[str, str] = {}
        self.deleted: list[str] = []

    async def get(self, key: str) -> str | None:
        return self.kv.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        self.kv[key] = value
        return True

    async def delete(self, *keys: str) -> int:
        self.deleted.extend(keys)
        return len(keys)

    def pipeline(self, transaction: bool = True) -> Any:
        store = self.kv

        class _Pipe:
            def __init__(self) -> None:
                self.ops: list[tuple[str, str]] = []

            async def __aenter__(self) -> "_Pipe":
                return self

            async def __aexit__(self, *_: Any) -> None:
                return None

            def incr(self, k: str) -> None:
                self.ops.append(("incr", k))

            def expire(self, k: str, s: int) -> None:
                self.ops.append(("expire", k))

            async def execute(self) -> list[int]:
                out: list[int] = []
                for op, k in self.ops:
                    if op == "incr":
                        v = int(store.get(k, "0")) + 1
                        store[k] = str(v)
                        out.append(v)
                    else:
                        out.append(1)
                return out

        return _Pipe()


def test_chunk_defaults_and_snippet_matching() -> None:
    s = Settings(
        mongodb_uri="mongodb://localhost:27017",
        db_name="AI_Task_Test",
        jwt_secret="unit-test-access-secret-key-0123456789abcdef",
        jwt_refresh_secret="unit-test-refresh-secret-key-fedcba9876543210",
    )
    assert s.search_chunk_tokens == 300
    assert s.search_chunk_overlap_tokens == 40

    body = ("alpha " * 60) + "target invoice INV-9999 amount 500 " + ("omega " * 60)
    snip = build_matched_snippet(body, query="INV-9999", window=120)
    assert "INV-9999" in snip
    assert resolve_chunk_status({"status": "completed"}, {"document_type": "non_invoice"}) == (
        "skipped_non_invoice"
    )


def test_chunker_builds_summary_and_overlapping_page_chunks() -> None:
    doc = {
        "_id": ObjectId(),
        "owner_id": "u1",
        "original_filename": "inv.pdf",
        "status": "completed",
        "review_status": "verified",
    }
    ext = {
        "_id": ObjectId(),
        "chunk_index": 0,
        "start_page": 1,
        "document_type": "invoice",
        "review_status": "verified",
        "effective_data": {
            "invoice_number": "INV-99",
            "supplier_name": "PotakaIT",
            "customer_name": "Sadim Hasan",
            "currency": "BDT",
            "invoice_date": "2024-11-20",
            "total": Decimal128("1500.00"),
            "line_items": [{"description": "Cloud Server"}],
        },
    }
    card = build_invoice_summary_chunk(doc=doc, extraction=ext, index_version=1)
    assert card is not None and card["chunk_type"] == "invoice_summary"
    assert isinstance(card["total"], Decimal128)
    long_text = " ".join(f"w{i}" for i in range(100))
    assert len(split_tokens_with_overlap(long_text, chunk_tokens=40, overlap_tokens=10)) == 3
    page_chunks = build_page_chunks(
        doc=doc,
        pages=[{"page_number": 1, "status": "completed", "text": long_text}],
        index_version=1,
        primary_meta=card,
        chunk_tokens=40,
        overlap_tokens=10,
    )
    assert len(page_chunks) == 3 and page_chunks[0]["owner_id"] == "u1"


def test_keyset_cursor_handles_total_and_date_ties() -> None:
    oid = ObjectId()
    cur = encode_cursor(Decimal128("1200.50"), oid)
    val_s, dec_oid = decode_cursor(cur)
    assert val_s == "1200.50" and dec_oid == oid
    clause_total = build_keyset_clause(
        sort_field="effective_data.total", last_s=val_s, last_id=oid
    )
    assert clause_total["$or"][0]["effective_data.total"]["$lt"] == Decimal128("1200.50")
    assert clause_total["$or"][1]["_id"] == {"$lt": oid}

    clause_date = build_keyset_clause(
        sort_field="effective_data.invoice_date", last_s="2026-03-01", last_id=oid
    )
    assert clause_date["$or"][0]["effective_data.invoice_date"]["$lt"] == "2026-03-01"


def test_pipelines_boost_exact_invoice_and_filter_inside_rankfusion() -> None:
    filters = {"status": "verified", "currency": "USD", "supplier": "Acme", "document_type": None}
    rng = {"total": {"$gte": Decimal128("500")}}
    kw = build_keyword_pipeline(
        owner_id="u1",
        query="INV-1001",
        lexical_index="chunks_lexical_index",
        limit=10,
        filters=filters,
        range_match=rng,
    )
    should_clauses = kw[0]["$search"]["compound"]["should"]
    assert should_clauses[0]["text"]["path"] == "invoice_number"
    assert "fuzzy" not in should_clauses[0]["text"]
    assert kw[2]["$project"]["embedding"] == 0

    hyb = build_hybrid_pipeline(
        owner_id="u1",
        query="INV-1001",
        query_vector=[0.1, 0.2],
        vector_index="chunks_vector_index",
        lexical_index="chunks_lexical_index",
        limit=10,
        filters=filters,
        range_match=rng,
    )
    vec_branch = hyb[0]["$rankFusion"]["input"]["pipelines"]["vector"]
    assert vec_branch[1] == {"$match": rng}
    assert hyb[1]["$project"]["embedding"] == 0

    gated = filter_hybrid_rows_by_lexical_gate(
        [
            {
                "_id": "a",
                "scoreDetails": {"details": [{"inputPipelineName": "lexical", "value": 0.8}]},
            },
            {
                "_id": "b",
                "scoreDetails": {
                    "details": [
                        {"inputPipelineName": "lexical", "value": 0.0},
                        {"inputPipelineName": "vector", "value": 0.79},
                    ]
                },
            },
        ]
    )
    assert [r["_id"] for r in gated] == ["a"]

    sem = build_semantic_pipeline(
        owner_id="u1",
        query_vector=[0.1, 0.2],
        vector_index="chunks_vector_index",
        limit=10,
        filters=filters,
        range_match=rng,
    )
    assert sem[1]["$project"]["embedding"] == 0


def test_is_index_not_ready_ignores_syntax_and_strict_errors() -> None:
    assert is_index_not_ready_error(OperationFailure("index not found", code=31082)) is True
    assert is_index_not_ready_error(OperationFailure("bad rankFusion", code=9191100)) is False
    assert is_index_not_ready_error(OperationFailure("apiStrict", code=323)) is False


async def test_cascade_delete_blocks_active_and_cleans_redis() -> None:
    doc_oid = ObjectId()
    deleted_calls: list[str] = []

    class _Col:
        def __init__(self, name: str, status_val: str) -> None:
            self.name = name
            self.status_val = status_val

        async def find_one(self, q: dict[str, Any]) -> dict[str, Any] | None:
            return {"_id": doc_oid, "owner_id": "u1", "status": self.status_val, "storage_key": "k"}

        async def delete_many(self, q: dict[str, Any]) -> None:
            deleted_calls.append(self.name)

        async def delete_one(self, q: dict[str, Any]) -> None:
            deleted_calls.append(self.name)

    class _DB:
        def __init__(self, status_val: str) -> None:
            self.status_val = status_val

        def __getitem__(self, name: str) -> _Col:
            return _Col(name, self.status_val)

    with pytest.raises(DocumentActiveError):
        await cascade_delete_document(
            database=_DB("processing"),  # type: ignore[arg-type]
            storage=None,
            redis=None,
            owner_id="u1",
            document_id=str(doc_oid),
        )

    redis = _MemRedis()
    removed = await cascade_delete_document(
        database=_DB("completed"),  # type: ignore[arg-type]
        storage=None,
        redis=redis,  # type: ignore[arg-type]
        owner_id="u1",
        document_id=str(doc_oid),
    )
    assert removed is True
    assert {"search_chunks", "document_pages", "extractions", "documents"} <= set(deleted_calls)
    assert redis.kv.get("docintel:search:ver:u1") == "1"
    assert any("progress:" in k for k in redis.deleted)
