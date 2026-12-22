"""MongoDB helper operations for document_sheets and spreadsheet_rows."""

from datetime import UTC, datetime
from typing import Any

from bson import ObjectId
from pymongo import UpdateOne
from pymongo.asynchronous.collection import AsyncCollection

from app.features.processing.contracts import SheetCIR, SpreadsheetRowCIR


async def upsert_sheets_bulk(
    collection: AsyncCollection[dict[str, Any]],
    sheets: list[SheetCIR],
) -> None:
    if not sheets:
        return
    now = datetime.now(tz=UTC)
    ops = []
    for sheet in sheets:
        doc_oid = ObjectId(sheet.document_id)
        body = sheet.model_dump()
        body["document_id"] = doc_oid
        body["updated_at"] = now
        ops.append(
            UpdateOne(
                {"document_id": doc_oid, "sheet_index": sheet.sheet_index},
                {"$set": body},
                upsert=True,
            )
        )
    await collection.bulk_write(ops, ordered=False)


async def upsert_rows_bulk(
    collection: AsyncCollection[dict[str, Any]],
    rows: list[SpreadsheetRowCIR],
    chunk_size: int = 500,
) -> None:
    if not rows:
        return
    for start in range(0, len(rows), chunk_size):
        batch = rows[start : start + chunk_size]
        ops = [
            UpdateOne(
                {
                    "document_id": ObjectId(row.document_id),
                    "sheet_index": row.sheet_index,
                    "row_number": row.row_number,
                },
                {
                    "$set": {
                        "document_id": ObjectId(row.document_id),
                        "sheet_index": row.sheet_index,
                        "row_number": row.row_number,
                        "data": row.data,
                    }
                },
                upsert=True,
            )
            for row in batch
        ]
        await collection.bulk_write(ops, ordered=False)


async def list_sheets(
    collection: AsyncCollection[dict[str, Any]],
    document_id: str,
) -> list[dict[str, Any]]:
    if not ObjectId.is_valid(document_id):
        return []
    cursor = collection.find({"document_id": ObjectId(document_id)}).sort("sheet_index", 1)
    items: list[dict[str, Any]] = []
    async for row in cursor:
        row["_id"] = str(row["_id"])
        row["document_id"] = str(row["document_id"])
        items.append(row)
    return items


async def find_sheet(
    collection: AsyncCollection[dict[str, Any]],
    document_id: str,
    sheet_index: int,
) -> dict[str, Any] | None:
    if not ObjectId.is_valid(document_id):
        return None
    row = await collection.find_one(
        {"document_id": ObjectId(document_id), "sheet_index": sheet_index}
    )
    if row is None:
        return None
    row["_id"] = str(row["_id"])
    row["document_id"] = str(row["document_id"])
    return row


async def list_sheet_rows_paginated(
    collection: AsyncCollection[dict[str, Any]],
    document_id: str,
    sheet_index: int,
    *,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[dict[str, Any]], int]:
    if not ObjectId.is_valid(document_id):
        return [], 0
    query = {"document_id": ObjectId(document_id), "sheet_index": sheet_index}
    total = await collection.count_documents(query)
    skip = max(0, (page - 1) * page_size)
    cursor = (
        collection.find(query, {"_id": 0, "document_id": 0})
        .sort("row_number", 1)
        .skip(skip)
        .limit(page_size)
    )
    rows = [dict(item) async for item in cursor]
    return rows, total
