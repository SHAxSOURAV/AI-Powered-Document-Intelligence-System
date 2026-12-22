"""Task 1 pipeline orchestrator routing PDF chunks, images/TIFFs, and spreadsheets."""

import asyncio
import logging
import tempfile
from pathlib import Path
from uuid import uuid4

import pymupdf
from arq.connections import ArqRedis
from redis.asyncio import Redis

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.core.storage import ObjectStorage
from app.features.documents.repository import DocumentRepository
from app.features.processing.auto_extract import maybe_enqueue_auto_extraction
from app.features.processing.image_runner import process_image_file
from app.features.processing.pdf.batch_runner import process_pdf_page_range
from app.features.processing.pdf_fanout import (
    build_page_ranges,
    derive_status,
    dispatch_pdf_batches,
    finalize_pdf_status,
)
from app.features.processing.progress import increment_progress, init_progress, update_stage
from app.features.processing.spreadsheets.csv_parser import parse_csv_file
from app.features.processing.spreadsheets.excel_parser import parse_excel_workbook

logger = logging.getLogger(__name__)


def _count_pdf_pages(pdf_path: Path) -> int:
    doc = pymupdf.open(str(pdf_path))  # type: ignore[no-untyped-call]
    try:
        return len(doc)
    finally:
        doc.close()  # type: ignore[no-untyped-call]


async def process_document_pipeline(
    *,
    document_id: str,
    repo: DocumentRepository,
    storage: ObjectStorage,
    redis: Redis | None,
    settings: Settings,
    arq_pool: ArqRedis | None = None,
    enable_ocr: bool = True,
    only_pages: list[int] | None = None,
) -> str:
    doc = await repo.find_document(document_id)
    if doc is None:
        return "missing"

    file_kind: str = doc["file_kind"]
    owner_id = str(doc["owner_id"]) if doc.get("owner_id") else None
    ext = Path(str(doc["original_filename"])).suffix.lower() or f".{file_kind}"
    temp_dir = Path(tempfile.gettempdir()) / "docintel_worker"
    temp_dir.mkdir(parents=True, exist_ok=True)
    local_path = temp_dir / f"{document_id}_{uuid4().hex[:6]}{ext}"

    await repo.update_document(
        document_id, {"status": "processing", "current_stage": "parsing", "error_code": None}
    )
    if redis is not None:
        await update_stage(redis, document_id, "parsing", owner_id=owner_id)
    try:
        await asyncio.to_thread(storage.download_file, str(doc["storage_key"]), local_path)
        completed_pages = await repo.get_completed_page_numbers(document_id)
        if only_pages is not None:
            completed_pages -= set(only_pages)

        if file_kind == "pdf":
            total_pages = await asyncio.to_thread(_count_pdf_pages, local_path)
            await repo.update_document(document_id, {"total_pages": total_pages})
            if redis is not None:
                await init_progress(
                    redis,
                    document_id,
                    total_pages,
                    owner_id=owner_id,
                    already_processed=len(completed_pages),
                )

            ranges = build_page_ranges(total_pages, settings.pdf_batch_size)
            if arq_pool is not None and len(ranges) > 1:
                await dispatch_pdf_batches(
                    arq_pool=arq_pool,
                    document_id=document_id,
                    ranges=ranges,
                    enable_ocr=enable_ocr,
                    only_pages=only_pages,
                )
                return "dispatched"

            only_set = set(only_pages) if only_pages is not None else None
            for start, end in ranges:
                skip = set(completed_pages)
                if only_set is not None:
                    skip |= {p for p in range(start, end + 1) if p not in only_set}
                batch = await asyncio.to_thread(
                    process_pdf_page_range,
                    local_path,
                    document_id,
                    start,
                    end,
                    settings,
                    skip_pages=skip,
                    enable_ocr=enable_ocr,
                )
                await repo.upsert_pages_bulk(batch)
                ok_count = sum(1 for item in batch if item.status == "completed")
                err_count = sum(1 for item in batch if item.status == "failed")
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
                total_pages=total_pages,
                repo=repo,
                redis=redis,
                owner_id=owner_id,
            )
            await maybe_enqueue_auto_extraction(
                document_id=document_id,
                owner_id=owner_id,
                file_kind=file_kind,
                final_status=final_status,
                repo=repo,
                arq_pool=arq_pool,
                redis=redis,
                settings=settings,
            )
            return final_status or "processing"

        if file_kind == "image":
            only_set = set(only_pages) if only_pages is not None else None
            pages = await asyncio.to_thread(
                process_image_file, local_path, document_id, settings, only_set, completed_pages
            )
            await repo.upsert_pages_bulk(pages)
            ok_count = sum(1 for p in pages if p.status == "completed")
            err_count = sum(1 for p in pages if p.status == "failed")
            final_status = derive_status(ok_count + len(completed_pages), err_count)
            await repo.update_document(
                document_id,
                {
                    "status": final_status,
                    "total_pages": max(
                        int(doc.get("total_pages", 0)), len(pages) + len(completed_pages)
                    ),
                    "processed_pages": ok_count + len(completed_pages),
                    "failed_pages": err_count,
                },
            )
            if redis is not None:
                await increment_progress(
                    redis,
                    document_id,
                    owner_id=owner_id,
                    processed_delta=ok_count,
                    failed_delta=err_count,
                    status=final_status,
                    current_stage="completed" if final_status == "completed" else final_status,
                )
            await repo.close_latest_history_attempt(
                document_id,
                final_status,
                None if final_status == "completed" else ErrorCode.OCR_FAILED.value,
            )
            await repo.refresh_job_status(doc["job_id"])
            await maybe_enqueue_auto_extraction(
                document_id=document_id,
                owner_id=owner_id,
                file_kind=file_kind,
                final_status=final_status,
                repo=repo,
                arq_pool=arq_pool,
                redis=redis,
                settings=settings,
            )
            return final_status

        if file_kind in ("xlsx", "xls"):
            sheets, rows = await asyncio.to_thread(
                parse_excel_workbook,
                local_path,
                document_id,
                max_rows=settings.max_spreadsheet_rows,
                max_cols=settings.max_spreadsheet_cols,
            )
        else:
            sheet, rows = await asyncio.to_thread(
                parse_csv_file,
                local_path,
                document_id,
                max_rows=settings.max_spreadsheet_rows,
                max_cols=settings.max_spreadsheet_cols,
                max_field_bytes=settings.max_csv_field_bytes,
            )
            sheets = [sheet]

        await repo.upsert_sheets_bulk(sheets)
        await repo.upsert_rows_bulk(rows)
        has_data = any(s.status == "completed" for s in sheets)
        final_status = "completed" if has_data else "failed"
        await repo.update_document(
            document_id,
            {
                "status": final_status,
                "total_sheets": len(sheets),
                "error_code": None if has_data else ErrorCode.EMPTY_DOCUMENT.value,
            },
        )
        if redis is not None:
            await increment_progress(
                redis,
                document_id,
                owner_id=owner_id,
                processed_delta=len(sheets),
                status=final_status,
                current_stage="completed" if final_status == "completed" else final_status,
            )
        await repo.close_latest_history_attempt(
            document_id,
            final_status,
            None if has_data else ErrorCode.EMPTY_DOCUMENT.value,
        )
        await repo.refresh_job_status(doc["job_id"])
        return final_status
    except Exception:
        logger.exception("Processing pipeline failed for document_id=%s", document_id)
        await repo.update_document(
            document_id,
            {
                "status": "failed",
                "current_stage": "failed",
                "error_code": ErrorCode.CORRUPTED_CONTAINER.value,
                "error_message": "Document processing failed due to a container or parser error.",
            },
        )
        await repo.close_latest_history_attempt(
            document_id, "failed", ErrorCode.CORRUPTED_CONTAINER.value
        )
        if redis is not None:
            await increment_progress(
                redis,
                document_id,
                owner_id=owner_id,
                failed_delta=1,
                status="failed",
                current_stage="failed",
            )
        await repo.refresh_job_status(doc["job_id"])
        return "failed"
    finally:
        local_path.unlink(missing_ok=True)
