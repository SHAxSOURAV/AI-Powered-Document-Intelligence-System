"""MongoDB repository for jobs, documents, pages, sheets, and spreadsheet rows."""

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo import UpdateOne
from pymongo.asynchronous.collection import AsyncCollection

from app.core.database import MongoDatabaseType
from app.features.documents import list_repo, spreadsheet_repo
from app.features.processing.contracts import PageCIR, SheetCIR, SpreadsheetRowCIR

JOBS_COLLECTION = "processing_jobs"
DOCS_COLLECTION = "documents"
PAGES_COLLECTION = "document_pages"
SHEETS_COLLECTION = "document_sheets"
ROWS_COLLECTION = "spreadsheet_rows"


class DocumentRepository:
    def __init__(self, database: MongoDatabaseType) -> None:
        self._jobs: AsyncCollection[dict[str, Any]] = database[JOBS_COLLECTION]
        self._docs: AsyncCollection[dict[str, Any]] = database[DOCS_COLLECTION]
        self._pages: AsyncCollection[dict[str, Any]] = database[PAGES_COLLECTION]
        self._sheets: AsyncCollection[dict[str, Any]] = database[SHEETS_COLLECTION]
        self._rows: AsyncCollection[dict[str, Any]] = database[ROWS_COLLECTION]

    async def ensure_indexes(self) -> None:
        await self._docs.create_index("sha256_hash", name="idx_documents_sha256")
        await self._docs.create_index(
            [("owner_id", 1), ("created_at", -1)], name="idx_documents_owner"
        )
        await self._pages.create_index(
            [("document_id", 1), ("page_number", 1)],
            unique=True,
            name="uq_document_pages_doc_page",
        )
        await self._pages.create_index(
            [("document_id", 1), ("status", 1)], name="idx_pages_doc_status"
        )
        await self._sheets.create_index(
            [("document_id", 1), ("sheet_index", 1)],
            unique=True,
            name="uq_document_sheets_doc_idx",
        )
        await self._rows.create_index(
            [("document_id", 1), ("sheet_index", 1), ("row_number", 1)],
            unique=True,
            name="uq_spreadsheet_rows_doc_sheet_row",
        )

    async def create_job(self, owner_id: str, total_documents: int) -> dict[str, Any]:
        now = datetime.now(tz=UTC)
        doc: dict[str, Any] = {
            "owner_id": owner_id,
            "status": "queued",
            "total_documents": total_documents,
            "completed_documents": 0,
            "failed_documents": 0,
            "created_at": now,
            "updated_at": now,
        }
        result = await self._jobs.insert_one(doc)
        doc["_id"] = result.inserted_id
        return doc

    async def update_job_status(
        self, job_id: ObjectId, status_value: str, *, total_documents: int | None = None
    ) -> None:
        updates: dict[str, Any] = {"status": status_value, "updated_at": datetime.now(tz=UTC)}
        if total_documents is not None:
            updates["total_documents"] = total_documents
        await self._jobs.update_one({"_id": job_id}, {"$set": updates})

    async def refresh_job_status(self, job_id: ObjectId) -> str:
        total = await self._docs.count_documents({"job_id": job_id})
        if total == 0:
            await self.update_job_status(job_id, "rejected", total_documents=0)
            return "rejected"
        completed = await self._docs.count_documents({"job_id": job_id, "status": "completed"})
        partial = await self._docs.count_documents({"job_id": job_id, "status": "partial_failure"})
        failed = await self._docs.count_documents({"job_id": job_id, "status": "failed"})
        if (completed + partial + failed) < total:
            job_status = "running"
        elif failed == 0 and partial == 0 and completed > 0:
            job_status = "completed"
        elif completed > 0 or partial > 0:
            job_status = "partial_failure"
        else:
            job_status = "failed"
        await self._jobs.update_one(
            {"_id": job_id},
            {
                "$set": {
                    "status": job_status,
                    "completed_documents": completed + partial,
                    "failed_documents": failed,
                    "updated_at": datetime.now(tz=UTC),
                }
            },
        )
        return job_status

    async def find_duplicate_by_sha256(
        self, sha256_hash: str, owner_id: str
    ) -> dict[str, Any] | None:
        return await self._docs.find_one(
            {"sha256_hash": sha256_hash, "owner_id": owner_id},
            sort=[("created_at", 1)],
        )

    async def create_document(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = datetime.now(tz=UTC)
        doc = {**payload, "created_at": now, "updated_at": now}
        result = await self._docs.insert_one(doc)
        doc["_id"] = result.inserted_id
        return doc

    async def find_document(
        self, document_id: str, owner_id: str | None = None
    ) -> dict[str, Any] | None:
        if not ObjectId.is_valid(document_id):
            return None
        query: dict[str, Any] = {"_id": ObjectId(document_id)}
        if owner_id is not None:
            query["owner_id"] = owner_id
        return await self._docs.find_one(query)

    async def list_documents(self, owner_id: str, limit: int = 50) -> list[dict[str, Any]]:
        cursor = (
            self._docs.find({"owner_id": owner_id})
            .sort([("created_at", -1), ("_id", -1)])
            .limit(limit)
        )
        return [doc async for doc in cursor]

    async def list_documents_paginated(
        self, owner_id: str, *, page: int = 1, page_size: int = 10
    ) -> tuple[list[dict[str, Any]], int]:
        return await list_repo.list_documents_paginated(
            self._docs, owner_id, page=page, page_size=page_size
        )

    async def summarize_documents(self, owner_id: str) -> dict[str, int]:
        return await list_repo.summarize_documents_for_owner(self._docs, owner_id)

    async def update_document(self, document_id: str, updates: dict[str, Any]) -> None:
        if not ObjectId.is_valid(document_id):
            return
        updates["updated_at"] = datetime.now(tz=UTC)
        await self._docs.update_one({"_id": ObjectId(document_id)}, {"$set": updates})

    async def get_completed_page_numbers(self, document_id: str) -> set[int]:
        if not ObjectId.is_valid(document_id):
            return set()
        cursor = self._pages.find(
            {"document_id": ObjectId(document_id), "status": "completed"},
            {"page_number": 1, "_id": 0},
        )
        return {int(row["page_number"]) async for row in cursor}

    async def count_pages_by_status(self, document_id: str) -> tuple[int, int]:
        """Return exact (completed_count, failed_count) for race-free fan-out finalization."""
        if not ObjectId.is_valid(document_id):
            return 0, 0
        oid = ObjectId(document_id)
        completed = await self._pages.count_documents({"document_id": oid, "status": "completed"})
        failed = await self._pages.count_documents({"document_id": oid, "status": "failed"})
        return completed, failed

    async def upsert_pages_bulk(self, pages: list[PageCIR]) -> None:
        if not pages:
            return
        now = datetime.now(tz=UTC)
        ops = []
        for page in pages:
            doc_oid = ObjectId(page.document_id)
            body = page.model_dump()
            body["document_id"] = doc_oid
            body["updated_at"] = now
            ops.append(
                UpdateOne(
                    {"document_id": doc_oid, "page_number": page.page_number},
                    {"$set": body},
                    upsert=True,
                )
            )
        await self._pages.bulk_write(ops, ordered=False)

    async def append_processing_history(
        self, document_id: str, entry: dict[str, Any]
    ) -> None:
        if not ObjectId.is_valid(document_id):
            return
        await self._docs.update_one(
            {"_id": ObjectId(document_id)},
            {
                "$push": {"processing_history": {"$each": [entry], "$slice": -20}},
                "$set": {"updated_at": datetime.now(tz=UTC)},
            },
        )

    async def close_latest_history_attempt(
        self,
        document_id: str,
        status_value: str,
        error_code: str | None = None,
    ) -> None:
        if not ObjectId.is_valid(document_id):
            return
        doc = await self._docs.find_one(
            {"_id": ObjectId(document_id)}, {"processing_history": 1}
        )
        history = list((doc or {}).get("processing_history") or [])
        if not history:
            return
        idx = len(history) - 1
        if history[idx].get("ended_at") is not None:
            return
        await self._docs.update_one(
            {"_id": ObjectId(document_id)},
            {
                "$set": {
                    f"processing_history.{idx}.ended_at": datetime.now(tz=UTC).isoformat(),
                    f"processing_history.{idx}.status": status_value,
                    f"processing_history.{idx}.error_code": error_code,
                }
            },
        )

    async def reset_pages_for_reprocess(
        self,
        document_id: str,
        page_numbers: list[int] | None = None,
        *,
        force_all: bool = False,
    ) -> None:
        if not ObjectId.is_valid(document_id):
            return
        query: dict[str, Any] = {"document_id": ObjectId(document_id)}
        if page_numbers:
            query["page_number"] = {"$in": page_numbers}
        elif not force_all:
            query["status"] = {"$in": ["failed", "pending"]}
        await self._pages.update_many(
            query,
            {"$set": {"status": "pending", "error_code": None, "error_message": None}},
        )

    async def list_pages_paginated(
        self,
        document_id: str,
        *,
        page: int = 1,
        page_size: int = 20,
        include_blocks: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        if not ObjectId.is_valid(document_id):
            return [], 0
        query = {"document_id": ObjectId(document_id)}
        total = await self._pages.count_documents(query)
        projection = None if include_blocks else {"blocks": 0}
        skip = max(0, (page - 1) * page_size)
        cursor = (
            self._pages.find(query, projection)
            .sort("page_number", 1)
            .skip(skip)
            .limit(page_size)
        )
        items: list[dict[str, Any]] = []
        async for row in cursor:
            row["_id"] = str(row["_id"])
            row["document_id"] = str(row["document_id"])
            items.append(row)
        return items, total

    async def upsert_sheets_bulk(self, sheets: list[SheetCIR]) -> None:
        await spreadsheet_repo.upsert_sheets_bulk(self._sheets, sheets)

    async def upsert_rows_bulk(self, rows: list[SpreadsheetRowCIR], chunk_size: int = 500) -> None:
        await spreadsheet_repo.upsert_rows_bulk(self._rows, rows, chunk_size=chunk_size)

    async def list_sheets(self, document_id: str) -> list[dict[str, Any]]:
        return await spreadsheet_repo.list_sheets(self._sheets, document_id)

    async def find_sheet(self, document_id: str, sheet_index: int) -> dict[str, Any] | None:
        return await spreadsheet_repo.find_sheet(self._sheets, document_id, sheet_index)

    async def list_sheet_rows_paginated(
        self,
        document_id: str,
        sheet_index: int,
        *,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        return await spreadsheet_repo.list_sheet_rows_paginated(
            self._rows, document_id, sheet_index, page=page, page_size=page_size
        )
