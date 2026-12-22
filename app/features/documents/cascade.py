"""Cascading delete helper with active-job guard, Redis cleanup, and R2 object removal."""

import asyncio
import logging

from bson import ObjectId
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.database import MongoDatabaseType
from app.core.storage import ObjectStorage
from app.features.documents.locks import extract_lock_key, reprocess_lock_key
from app.features.processing.progress import progress_key, progress_seq_key
from app.features.search.cache import bump_owner_cache_version

logger = logging.getLogger(__name__)
ACTIVE_STATUSES = frozenset({"queued", "processing"})

_DOC_CHILD_COLLECTIONS = (
    "document_pages",
    "document_sheets",
    "spreadsheet_rows",
    "extractions",
    "validation_errors",
    "revisions",
    "search_chunks",
)


class DocumentActiveError(Exception):
    """Raised when attempting to delete a document that is queued or processing."""


async def _cleanup_redis_keys(redis: Redis | None, document_id: str) -> None:
    if redis is None:
        return
    try:
        await redis.delete(
            progress_key(document_id),
            progress_seq_key(document_id),
            reprocess_lock_key(document_id),
            extract_lock_key(document_id),
        )
    except RedisError as exc:
        logger.warning("Failed to clear Redis keys for deleted doc %s: %s", document_id, exc)


async def cascade_delete_document(
    *,
    database: MongoDatabaseType,
    storage: ObjectStorage | None,
    redis: Redis | None,
    owner_id: str,
    document_id: str,
) -> bool:
    if not ObjectId.is_valid(document_id):
        return False
    oid = ObjectId(document_id)
    doc = await database["documents"].find_one({"_id": oid, "owner_id": owner_id})
    if doc is None:
        return False
    if str(doc.get("status") or "") in ACTIVE_STATUSES:
        raise DocumentActiveError("Cannot delete a document while it is queued or processing.")

    storage_key = doc.get("storage_key")
    for name in _DOC_CHILD_COLLECTIONS:
        await database[name].delete_many({"document_id": oid})
    await database["cross_verifications"].delete_many(
        {
            "owner_id": owner_id,
            "$or": [
                {"source_document_id": document_id},
                {"target_document_id": document_id},
            ],
        }
    )
    await database["documents"].delete_one({"_id": oid, "owner_id": owner_id})
    if storage is not None and storage_key:
        try:
            await asyncio.to_thread(storage.delete_object, str(storage_key))
        except Exception as exc:
            logger.warning("Failed to delete R2 object %s during cascade: %s", storage_key, exc)
    await _cleanup_redis_keys(redis, document_id)
    await bump_owner_cache_version(redis, owner_id)
    return True
