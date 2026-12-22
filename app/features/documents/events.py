"""Native FastAPI SSE event generator backed by Redis Pub/Sub with MongoDB snapshot."""

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterable
from typing import Any

from fastapi import Request
from fastapi.sse import ServerSentEvent
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.features.documents.repository import DocumentRepository
from app.features.processing.progress import (
    owner_events_channel,
    progress_channel,
    read_progress,
)

logger = logging.getLogger(__name__)
TERMINAL_STATUSES = frozenset({"completed", "partial_failure", "failed", "rejected"})
POLL_INTERVAL_SECONDS = 1.5
FALLBACK_POLL_SECONDS = 5.0
MAX_STREAM_SECONDS = 600.0


def _build_snapshot(
    document_id: str,
    doc: dict[str, Any],
    live: dict[str, str],
) -> dict[str, Any]:
    total = int(live.get("total_units") or doc.get("total_pages") or doc.get("total_sheets") or 0)
    processed = int(live.get("processed_units") or doc.get("processed_pages") or 0)
    failed = int(live.get("failed_units") or doc.get("failed_pages") or 0)
    status_val = str(doc.get("status") or live.get("status") or "queued")
    if status_val in TERMINAL_STATUSES:
        live_status = status_val
    else:
        live_status = str(live.get("status") or status_val)
    return {
        "document_id": document_id,
        "status": live_status,
        "current_stage": live.get("current_stage") or doc.get("current_stage"),
        "total_units": total,
        "processed_units": processed,
        "failed_units": failed,
        "error_code": doc.get("error_code"),
    }


async def stream_document_events(
    *,
    request: Request,
    document_id: str,
    owner_id: str,
    doc: dict[str, Any],
    repo: DocumentRepository,
    redis: Redis | None,
    last_event_id: str | None = None,
) -> AsyncIterable[ServerSentEvent]:
    """Yield ServerSentEvent progress snapshots until terminal state or disconnect."""
    seq = int(last_event_id) + 1 if (last_event_id and last_event_id.isdigit()) else 1
    live = await read_progress(redis, document_id) if redis is not None else {}
    snap = _build_snapshot(document_id, doc, live)
    yield ServerSentEvent(data=snap, event="progress", id=str(seq), retry=3000)
    if snap["status"] in TERMINAL_STATUSES:
        return

    loop = asyncio.get_running_loop()
    deadline = loop.time() + MAX_STREAM_SECONDS
    pubsub = None
    try:
        if redis is not None:
            pubsub = redis.pubsub()
            await pubsub.subscribe(progress_channel(document_id))

        while loop.time() < deadline:
            if await request.is_disconnected():
                return
            if pubsub is not None:
                try:
                    message = await pubsub.get_message(
                        ignore_subscribe_messages=True,
                        timeout=POLL_INTERVAL_SECONDS,
                    )
                except RedisError as exc:
                    logger.warning("SSE Pub/Sub read failed for %s: %s", document_id, exc)
                    pubsub = None
                    message = None
                if message and message.get("type") == "message":
                    raw = message.get("data")
                    try:
                        payload = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
                    except (ValueError, TypeError):
                        payload = {}
                    ev_id = str(payload.get("event_id") or seq + 1)
                    seq = int(ev_id) if ev_id.isdigit() else seq + 1
                    latest_doc = await repo.find_document(document_id, owner_id=owner_id) or doc
                    snap = _build_snapshot(document_id, latest_doc, {
                        k: str(v) for k, v in payload.items() if v is not None
                    })
                    yield ServerSentEvent(data=snap, event="progress", id=str(seq))
                    if snap["status"] in TERMINAL_STATUSES:
                        return
                    continue
            else:
                await asyncio.sleep(POLL_INTERVAL_SECONDS)

            polled_doc = await repo.find_document(document_id, owner_id=owner_id)
            if polled_doc is None:
                return
            live = await read_progress(redis, document_id) if redis is not None else {}
            new_snap = _build_snapshot(document_id, polled_doc, live)
            if new_snap != snap:
                seq += 1
                snap = new_snap
                yield ServerSentEvent(data=snap, event="progress", id=str(seq))
                if snap["status"] in TERMINAL_STATUSES:
                    return
    finally:
        if pubsub is not None:
            try:
                await pubsub.unsubscribe(progress_channel(document_id))
                await pubsub.aclose()  # type: ignore[no-untyped-call]
            except Exception:
                pass


def _owner_snapshot_items(docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "document_id": str(doc["_id"]),
            "status": str(doc.get("status") or "queued"),
            "current_stage": doc.get("current_stage"),
            "total_units": int(doc.get("total_pages") or doc.get("total_sheets") or 0),
            "processed_units": int(doc.get("processed_pages") or 0),
            "failed_units": int(doc.get("failed_pages") or 0),
            "total_sheets": int(doc.get("total_sheets") or 0),
            "extraction_status": doc.get("extraction_status"),
            "error_code": doc.get("error_code"),
        }
        for doc in docs
    ]


async def stream_owner_events(
    *,
    request: Request,
    owner_id: str,
    repo: DocumentRepository,
    redis: Redis | None,
    last_event_id: str | None = None,
) -> AsyncIterable[ServerSentEvent]:
    """Multiplex all document status/progress updates for one owner over a single SSE stream."""
    seq = int(last_event_id) + 1 if (last_event_id and last_event_id.isdigit()) else 1
    docs = await repo.list_documents(owner_id=owner_id, limit=50)
    snap_items = _owner_snapshot_items(docs)
    yield ServerSentEvent(
        data={"items": snap_items},
        event="snapshot",
        id=str(seq),
        retry=3000,
    )

    loop = asyncio.get_running_loop()
    deadline = loop.time() + MAX_STREAM_SECONDS
    last_fallback_poll = loop.time()
    channel = owner_events_channel(owner_id)
    pubsub = None
    try:
        if redis is not None:
            pubsub = redis.pubsub()
            await pubsub.subscribe(channel)

        while loop.time() < deadline:
            if await request.is_disconnected():
                return
            if pubsub is not None:
                try:
                    message = await pubsub.get_message(
                        ignore_subscribe_messages=True,
                        timeout=POLL_INTERVAL_SECONDS,
                    )
                except RedisError as exc:
                    logger.warning("Owner SSE Pub/Sub failed for %s: %s", owner_id, exc)
                    with contextlib.suppress(Exception):
                        await pubsub.aclose()  # type: ignore[no-untyped-call]
                    pubsub = None
                    message = None
                if message and message.get("type") == "message":
                    raw = message.get("data")
                    try:
                        payload = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
                    except (ValueError, TypeError):
                        continue
                    if not payload.get("document_id"):
                        continue
                    seq += 1
                    yield ServerSentEvent(data=payload, event="progress", id=str(seq))
                continue

            await asyncio.sleep(POLL_INTERVAL_SECONDS)
            if (loop.time() - last_fallback_poll) >= FALLBACK_POLL_SECONDS:
                last_fallback_poll = loop.time()
                fresh = _owner_snapshot_items(
                    await repo.list_documents(owner_id=owner_id, limit=50)
                )
                if fresh != snap_items:
                    snap_items = fresh
                    seq += 1
                    yield ServerSentEvent(
                        data={"items": snap_items},
                        event="snapshot",
                        id=str(seq),
                    )
    finally:
        if pubsub is not None:
            try:
                await pubsub.unsubscribe(channel)
                await pubsub.aclose()  # type: ignore[no-untyped-call]
            except Exception:
                pass
