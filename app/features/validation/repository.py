"""MongoDB repository for validation_errors, revisions, and cross_verifications."""

from datetime import UTC, datetime, timedelta
from typing import Any

from bson import ObjectId
from pymongo.asynchronous.collection import AsyncCollection

from app.core.database import MongoDatabaseType
from app.features.validation.schemas import ValidationIssue
from app.features.validation.serializer import serialize_bson

VALIDATION_ERRORS_COLLECTION = "validation_errors"
REVISIONS_COLLECTION = "revisions"
CROSS_VERIFICATIONS_COLLECTION = "cross_verifications"
EXTRACTIONS_COLLECTION = "extractions"


class ValidationRepository:
    def __init__(self, database: MongoDatabaseType) -> None:
        self._errors: AsyncCollection[dict[str, Any]] = database[VALIDATION_ERRORS_COLLECTION]
        self._revisions: AsyncCollection[dict[str, Any]] = database[REVISIONS_COLLECTION]
        self._cross: AsyncCollection[dict[str, Any]] = database[CROSS_VERIFICATIONS_COLLECTION]
        self._extractions: AsyncCollection[dict[str, Any]] = database[EXTRACTIONS_COLLECTION]

    async def ensure_indexes(self) -> None:
        await self._errors.create_index(
            [("owner_id", 1), ("document_id", 1), ("extraction_id", 1), ("resolution_status", 1)],
            name="idx_val_errors_owner_doc_ext",
        )
        await self._revisions.create_index(
            [("owner_id", 1), ("extraction_id", 1), ("created_at", -1)],
            name="idx_revisions_owner_ext_created",
        )
        await self._cross.create_index(
            [
                ("owner_id", 1),
                ("source_document_id", 1),
                ("target_document_id", 1),
                ("created_at", -1),
            ],
            name="idx_cross_verify_owner_pair",
        )
        await self._extractions.create_index(
            [
                ("owner_id", 1),
                ("effective_data.normalized_supplier_name", 1),
                ("effective_data.normalized_invoice_number", 1),
            ],
            name="idx_extractions_dedup_exact",
        )
        await self._extractions.create_index(
            [("owner_id", 1), ("effective_data.invoice_date", -1)],
            name="idx_extractions_owner_date",
        )

    async def find_duplicate_candidates(
        self,
        *,
        owner_id: str,
        exclude_extraction_id: str,
        norm_supplier: str | None,
        norm_invoice_no: str | None,
        iso_date: str | None,
        date_window_days: int = 14,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        """Bounded, deterministically sorted owner-scoped candidate query."""
        or_clauses: list[dict[str, Any]] = []
        if norm_supplier and norm_invoice_no:
            or_clauses.append(
                {
                    "effective_data.normalized_supplier_name": norm_supplier,
                    "effective_data.normalized_invoice_number": norm_invoice_no,
                }
            )
        if iso_date:
            try:
                center = datetime.strptime(iso_date[:10], "%Y-%m-%d")
                lo = (center - timedelta(days=date_window_days)).strftime("%Y-%m-%d")
                hi = (center + timedelta(days=date_window_days)).strftime("%Y-%m-%d")
                or_clauses.append({"effective_data.invoice_date": {"$gte": lo, "$lte": hi}})
            except ValueError:
                pass
        elif norm_supplier:
            or_clauses.append({"effective_data.normalized_supplier_name": norm_supplier})
        if not or_clauses:
            return []

        query: dict[str, Any] = {"owner_id": owner_id, "$or": or_clauses}
        if ObjectId.is_valid(exclude_extraction_id):
            query["_id"] = {"$ne": ObjectId(exclude_extraction_id)}
        cursor = self._extractions.find(query).sort("updated_at", -1).limit(limit)
        return [doc async for doc in cursor]

    async def replace_open_errors(
        self,
        *,
        owner_id: str,
        document_id: str,
        extraction_id: str,
        issues: list[ValidationIssue],
    ) -> None:
        """Insert replacement OPEN issues first, then prune prior OPEN rows (no empty window)."""
        if not (ObjectId.is_valid(document_id) and ObjectId.is_valid(extraction_id)):
            return
        doc_oid = ObjectId(document_id)
        ext_oid = ObjectId(extraction_id)
        keep_ids: list[ObjectId] = []
        if issues:
            now = datetime.now(tz=UTC)
            docs = [
                {
                    "owner_id": owner_id,
                    "document_id": doc_oid,
                    "extraction_id": ext_oid,
                    "rule_code": issue.rule_code,
                    "severity": issue.severity,
                    "field": issue.field,
                    "expected": issue.expected,
                    "actual": issue.actual,
                    "delta": issue.delta,
                    "candidate_doc_ids": issue.candidate_doc_ids,
                    "message": issue.message,
                    "auto_review": issue.auto_review,
                    "resolution_status": "OPEN",
                    "resolved_by": None,
                    "resolution_reason": None,
                    "created_at": now,
                    "resolved_at": None,
                }
                for issue in issues
            ]
            inserted = await self._errors.insert_many(docs)
            keep_ids = list(inserted.inserted_ids)

        prune_query: dict[str, Any] = {
            "owner_id": owner_id,
            "document_id": doc_oid,
            "extraction_id": ext_oid,
            "resolution_status": "OPEN",
        }
        if keep_ids:
            prune_query["_id"] = {"$nin": keep_ids}
        await self._errors.delete_many(prune_query)

    async def list_errors(self, owner_id: str, document_id: str) -> list[dict[str, Any]]:
        if not ObjectId.is_valid(document_id):
            return []
        cursor = self._errors.find(
            {"owner_id": owner_id, "document_id": ObjectId(document_id)}
        ).sort("created_at", -1)
        items: list[dict[str, Any]] = []
        async for row in cursor:
            row["error_id"] = str(row.pop("_id"))
            row["document_id"] = str(row["document_id"])
            row["extraction_id"] = str(row["extraction_id"]) if row.get("extraction_id") else None
            row.setdefault("auto_review", row.get("severity") == "ERROR")
            items.append(serialize_bson(row))
        return items

    async def resolve_error(
        self,
        *,
        owner_id: str,
        error_id: str,
        action: str,
        resolved_by: str,
        reason: str,
    ) -> dict[str, Any] | None:
        if not ObjectId.is_valid(error_id):
            return None
        now = datetime.now(tz=UTC)
        doc = await self._errors.find_one_and_update(
            {"_id": ObjectId(error_id), "owner_id": owner_id},
            {
                "$set": {
                    "resolution_status": action,
                    "resolved_by": resolved_by,
                    "resolution_reason": reason,
                    "resolved_at": now,
                }
            },
            return_document=True,
        )
        if doc is None:
            return None
        doc["error_id"] = str(doc.pop("_id"))
        doc["document_id"] = str(doc["document_id"])
        doc["extraction_id"] = str(doc["extraction_id"]) if doc.get("extraction_id") else None
        doc.setdefault("auto_review", doc.get("severity") == "ERROR")
        serialized: dict[str, Any] = serialize_bson(doc)
        return serialized

    async def count_open_errors_for_extraction(
        self, owner_id: str, extraction_id: str
    ) -> tuple[int, int]:
        """Return (blocking_open_count, open_warning_count) matching validation engine rules."""
        if not ObjectId.is_valid(extraction_id):
            return 0, 0
        oid = ObjectId(extraction_id)
        base = {"owner_id": owner_id, "extraction_id": oid, "resolution_status": "OPEN"}
        blocking = await self._errors.count_documents(
            {**base, "$or": [{"severity": "ERROR"}, {"auto_review": True}]}
        )
        warns = await self._errors.count_documents({**base, "severity": "WARNING"})
        return blocking, warns

    async def find_extraction(
        self, owner_id: str, document_id: str, extraction_id: str
    ) -> dict[str, Any] | None:
        if not (ObjectId.is_valid(document_id) and ObjectId.is_valid(extraction_id)):
            return None
        return await self._extractions.find_one(
            {
                "_id": ObjectId(extraction_id),
                "document_id": ObjectId(document_id),
                "owner_id": owner_id,
            }
        )

    async def update_extraction_effective(
        self, extraction_id: str, updates: dict[str, Any]
    ) -> None:
        """Update effective_data and review flags without touching raw_extraction."""
        if not ObjectId.is_valid(extraction_id):
            return
        updates["updated_at"] = datetime.now(tz=UTC)
        await self._extractions.update_one({"_id": ObjectId(extraction_id)}, {"$set": updates})

    async def compare_and_update_extraction(
        self,
        extraction_id: str,
        updates: dict[str, Any],
        *,
        expected_version: int | None = None,
    ) -> dict[str, Any] | None:
        """Optimistically update extraction and bump version integer."""
        if not ObjectId.is_valid(extraction_id):
            return None
        query: dict[str, Any] = {"_id": ObjectId(extraction_id)}
        if expected_version is not None:
            if expected_version <= 1:
                query["$or"] = [{"version": 1}, {"version": {"$exists": False}}]
            else:
                query["version"] = expected_version
        set_doc = {**updates, "updated_at": datetime.now(tz=UTC)}
        return await self._extractions.find_one_and_update(
            query,
            {"$set": set_doc, "$inc": {"version": 1}},
            return_document=True,
        )

    async def list_extractions_for_doc(
        self, owner_id: str, document_id: str
    ) -> list[dict[str, Any]]:
        if not ObjectId.is_valid(document_id):
            return []
        cursor = self._extractions.find(
            {"owner_id": owner_id, "document_id": ObjectId(document_id)}
        ).sort("chunk_index", 1)
        return [doc async for doc in cursor]

    async def append_revisions(self, entries: list[dict[str, Any]]) -> None:
        if entries:
            await self._revisions.insert_many(entries)

    async def list_revisions(self, owner_id: str, document_id: str) -> list[dict[str, Any]]:
        if not ObjectId.is_valid(document_id):
            return []
        cursor = self._revisions.find(
            {"owner_id": owner_id, "document_id": ObjectId(document_id)}
        ).sort("created_at", -1)
        items: list[dict[str, Any]] = []
        async for row in cursor:
            row["revision_id"] = str(row.pop("_id"))
            row["document_id"] = str(row["document_id"])
            row["extraction_id"] = str(row["extraction_id"])
            items.append(serialize_bson(row))
        return items

    async def save_cross_verification(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(tz=UTC)
        doc = {**payload, "created_at": now}
        res = await self._cross.insert_one(doc)
        doc["verification_id"] = str(res.inserted_id)
        doc.pop("_id", None)
        serialized: dict[str, Any] = serialize_bson(doc)
        return serialized

    async def list_cross_verifications(
        self, owner_id: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        cursor = self._cross.find({"owner_id": owner_id}).sort("created_at", -1).limit(limit)
        rows = await cursor.to_list()
        items: list[dict[str, Any]] = []
        for row in rows:
            row["verification_id"] = str(row.pop("_id"))
            items.append(serialize_bson(row))
        return items
