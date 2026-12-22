"""Parallel ARQ fan-out and race-free MongoDB finalization for multi-batch PDFs."""

import asyncio
import tempfile
from pathlib import Path
from typing import Any
from uuid import uuid4

from arq.connections import ArqRedis
from redis.asyncio import Redis

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.storage import ObjectStorage
from app.features.documents.repository import DocumentRepository
from app.features.processing.pdf.batch_runner import process_pdf_page_range
from app.features.processing.progress import increment_progress


def build_page_ranges(total_pages: int, batch_size: int) -> list[tuple[int, int]]:
    size = max(1, batch_size)
    return [
        (start, min(total_pages, start + size - 1)) for start in range(1, total_pages + 1, size)
    ]


def derive_status(processed: int, failed: int) -> str:
    if failed == 0 and processed > 0:
        return "completed"
    if failed > 0 and processed > 0:
        return "partial_failure"
    return "failed"


async def finalize_pdf_status(
    *,
    document_id: str,
    job_id: Any,
    total_pages: int,
    repo: DocumentRepository,
    redis: Redis | None,
    owner_id: str | None = None,
) -> str | None:
    """Derive final document status from exact MongoDB counts (race-free across workers)."""
    completed, failed = await repo.count_pages_by_status(document_id)
    if (completed + failed) < total_pages:
        await repo.update_document(
            document_id,
            {"processed_pages": completed, "failed_pages": failed},
        )
        return None
    final_status = derive_status(completed, failed)
    error_code = (
        ErrorCode.PARTIAL_PAGE_CORRUPTION.value
        if final_status == "partial_failure"
        else (ErrorCode.EMPTY_DOCUMENT.value if final_status == "failed" else None)
    )
    await repo.update_document(
        document_id,
        {
            "status": final_status,
            "current_stage": final_status,
            "processed_pages": completed,
            "failed_pages": failed,
            "error_code": error_code,
        },
    )
    await repo.close_latest_history_attempt(document_id, final_status, error_code)
    if redis is not None:
        await increment_progress(
            redis, document_id, owner_id=owner_id, status=final_status, current_stage=final_status
        )
    await repo.refresh_job_status(job_id)
    return final_status


async def dispatch_pdf_batches(
    *,
    arq_pool: ArqRedis,
    document_id: str,
    ranges: list[tuple[int, int]],
    enable_ocr: bool,
    only_pages: list[int] | None,
) -> int:
    """Enqueue each 20-page chunk as a unique ARQ job (run_id avoids result-key collisions)."""
    run_id = uuid4().hex[:8]
    dispatched = 0
    for start, end in ranges:
        await arq_pool.enqueue_job(
            "process_pdf_batch_job",
            document_id,
            start,
            end,
            enable_ocr=enable_ocr,
            only_pages=only_pages,
            _job_id=f"batch:{document_id}:{run_id}:{start}:{end}",
        )
        dispatched += 1
    return dispatched


async def process_pdf_batch_pipeline(
    *,
    document_id: str,
    start_page: int,
    end_page: int,
    repo: DocumentRepository,
    storage: ObjectStorage,
    redis: Redis | None,
    settings: Settings,
    arq_pool: ArqRedis | None = None,
    enable_ocr: bool = True,
    only_pages: list[int] | None = None,
) -> str:
    """Execute one PDF page-range chunk independently on any ARQ worker slot."""
    doc = await repo.find_document(document_id)
    if doc is None:
        return "missing"

    temp_dir = Path(tempfile.gettempdir()) / "docintel_worker"
    temp_dir.mkdir(parents=True, exist_ok=True)
    local_path = temp_dir / f"{document_id}_{start_page}_{end_page}_{uuid4().hex[:6]}.pdf"
    try:
        await asyncio.to_thread(storage.download_file, str(doc["storage_key"]), local_path)
        completed_pages = await repo.get_completed_page_numbers(document_id)
        if only_pages is not None:
            completed_pages -= set(only_pages)
        skip = set(completed_pages)
        if only_pages is not None:
            only_set = set(only_pages)
            skip |= {p for p in range(start_page, end_page + 1) if p not in only_set}

        batch = await asyncio.to_thread(
            process_pdf_page_range,
            local_path,
            document_id,
            start_page,
            end_page,
            settings,
            skip_pages=skip,
            enable_ocr=enable_ocr,
        )
        await repo.upsert_pages_bulk(batch)
        ok_count = sum(1 for item in batch if item.status == "completed")
        err_count = sum(1 for item in batch if item.status == "failed")
        owner_id = str(doc["owner_id"]) if doc.get("owner_id") else None
        if redis is not None and (ok_count or err_count):
            await increment_progress(
                redis,
                document_id,
                owner_id=owner_id,
                processed_delta=ok_count,
                failed_delta=err_count,
            )
        final_status = await finalize_pdf_status(
            document_id=document_id,
            job_id=doc["job_id"],
            total_pages=int(doc.get("total_pages", end_page)),
            repo=repo,
            redis=redis,
            owner_id=owner_id,
        )
        if final_status in ("completed", "partial_failure") and arq_pool is not None:
            from app.features.processing.auto_extract import maybe_enqueue_auto_extraction

            await maybe_enqueue_auto_extraction(
                document_id=document_id,
                owner_id=owner_id,
                file_kind=str(doc.get("file_kind") or "pdf"),
                final_status=final_status,
                repo=repo,
                arq_pool=arq_pool,
                redis=redis,
                settings=settings,
            )
        return final_status or "batch_completed"
    finally:
        local_path.unlink(missing_ok=True)
