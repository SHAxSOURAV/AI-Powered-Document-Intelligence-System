"""Paginated document list query and owner-wide status summary helpers."""

from typing import Any

from pymongo.asynchronous.collection import AsyncCollection


async def list_documents_paginated(
    collection: AsyncCollection[dict[str, Any]],
    owner_id: str,
    *,
    page: int = 1,
    page_size: int = 10,
) -> tuple[list[dict[str, Any]], int]:
    """Return one deterministic page of documents sorted newest-first plus total count."""
    query: dict[str, Any] = {"owner_id": owner_id}
    total = await collection.count_documents(query)
    skip = max(0, (page - 1) * page_size)
    cursor = (
        collection.find(query)
        .sort([("created_at", -1), ("_id", -1)])
        .skip(skip)
        .limit(page_size)
    )
    items = [doc async for doc in cursor]
    return items, total


async def summarize_documents_for_owner(
    collection: AsyncCollection[dict[str, Any]],
    owner_id: str,
) -> dict[str, int]:
    """Compute exact owner-wide Analytics counters across all pages in one aggregation."""
    pipeline: list[dict[str, Any]] = [
        {"$match": {"owner_id": owner_id}},
        {
            "$group": {
                "_id": None,
                "total": {"$sum": 1},
                "done": {"$sum": {"$cond": [{"$eq": ["$status", "completed"]}, 1, 0]}},
                "active": {
                    "$sum": {
                        "$cond": [{"$in": ["$status", ["queued", "processing"]]}, 1, 0]
                    }
                },
                "issues": {
                    "$sum": {
                        "$cond": [{"$in": ["$status", ["failed", "partial_failure"]]}, 1, 0]
                    }
                },
            }
        },
    ]
    cursor = await collection.aggregate(pipeline)
    rows = [row async for row in cursor]
    if not rows:
        return {"total": 0, "done": 0, "active": 0, "issues": 0}
    row = rows[0]
    return {
        "total": int(row.get("total", 0)),
        "done": int(row.get("done", 0)),
        "active": int(row.get("active", 0)),
        "issues": int(row.get("issues", 0)),
    }
