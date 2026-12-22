"""MongoDB repository for immutable extraction audit records and normalized fields."""

from datetime import UTC, datetime
from typing import Any

from bson import Decimal128, ObjectId
from pymongo import UpdateOne
from pymongo.asynchronous.collection import AsyncCollection

from app.core.database import MongoDatabaseType

EXTRACTIONS_COLLECTION = "extractions"


def _serialize_bson(value: Any) -> Any:
    if isinstance(value, Decimal128):
        return str(value.to_decimal())
    if isinstance(value, ObjectId):
        return str(value)
    if isinstance(value, dict):
        return {k: _serialize_bson(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_serialize_bson(item) for item in value]
    return value


class ExtractionRepository:
    def __init__(self, database: MongoDatabaseType) -> None:
        self._col: AsyncCollection[dict[str, Any]] = database[EXTRACTIONS_COLLECTION]

    async def ensure_indexes(self) -> None:
        await self._col.create_index(
            [("document_id", 1), ("chunk_index", 1)],
            unique=True,
            name="uq_extractions_doc_chunk",
        )
        await self._col.create_index(
            "effective_data.business_key",
            name="idx_extractions_business_key",
            partialFilterExpression={"effective_data.business_key": {"$type": "string"}},
        )
        await self._col.create_index(
            [("owner_id", 1), ("document_id", 1), ("needs_review", 1)],
            name="idx_extractions_owner_doc_review",
        )

    async def upsert_extraction(
        self, payload: dict[str, Any], *, overwrite_raw: bool = False
    ) -> None:
        """Persist extraction; keeps raw_extraction immutable once written unless forced."""
        doc_oid = ObjectId(str(payload["document_id"]))
        chunk_index = int(payload["chunk_index"])
        now = datetime.now(tz=UTC)
        body = {**payload, "document_id": doc_oid, "updated_at": now}
        raw_val = body.pop("raw_extraction", {})
        raw_llm = body.pop("raw_llm_output", "")

        update: dict[str, Any] = {
            "$set": body,
            "$setOnInsert": {"created_at": now},
        }
        if overwrite_raw:
            update["$set"]["raw_extraction"] = raw_val
            update["$set"]["raw_llm_output"] = raw_llm
        else:
            update["$setOnInsert"]["raw_extraction"] = raw_val
            update["$setOnInsert"]["raw_llm_output"] = raw_llm

        await self._col.update_one(
            {"document_id": doc_oid, "chunk_index": chunk_index},
            update,
            upsert=True,
        )

    async def upsert_many(
        self, payloads: list[dict[str, Any]], *, chunk_size: int = 200
    ) -> None:
        if not payloads:
            return
        now = datetime.now(tz=UTC)
        for start in range(0, len(payloads), chunk_size):
            batch = payloads[start : start + chunk_size]
            ops = []
            for payload in batch:
                doc_oid = ObjectId(str(payload["document_id"]))
                chunk_index = int(payload["chunk_index"])
                body = {**payload, "document_id": doc_oid, "updated_at": now}
                raw_val = body.pop("raw_extraction", {})
                raw_llm = body.pop("raw_llm_output", "")
                ops.append(
                    UpdateOne(
                        {"document_id": doc_oid, "chunk_index": chunk_index},
                        {
                            "$set": body,
                            "$setOnInsert": {
                                "created_at": now,
                                "raw_extraction": raw_val,
                                "raw_llm_output": raw_llm,
                            },
                        },
                        upsert=True,
                    )
                )
            await self._col.bulk_write(ops, ordered=False)

    async def list_paginated(
        self,
        document_id: str,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        if not ObjectId.is_valid(document_id):
            return [], 0
        query = {"document_id": ObjectId(document_id)}
        total = await self._col.count_documents(query)
        skip = max(0, (page - 1) * page_size)
        cursor = self._col.find(query).sort("chunk_index", 1).skip(skip).limit(page_size)
        items: list[dict[str, Any]] = []
        async for row in cursor:
            row["extraction_id"] = str(row.pop("_id"))
            row["document_id"] = str(row["document_id"])
            items.append(_serialize_bson(row))
        return items, total
