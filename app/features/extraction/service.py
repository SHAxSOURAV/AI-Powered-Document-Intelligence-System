"""Task 2 extraction orchestrator: boundary split, async concurrency, grounding, escalation."""

import asyncio
import tempfile
from pathlib import Path
from typing import Any

from redis.asyncio import Redis

from app.core.config import Settings
from app.core.storage import ObjectStorage
from app.features.documents.repository import DocumentRepository
from app.features.extraction.boundary_detector import DocumentUnit, split_pages_into_units
from app.features.extraction.protocol import LLMExtractor
from app.features.extraction.record_builder import (
    build_record_from_call,
    build_spreadsheet_record,
    render_low_ocr_images,
)
from app.features.extraction.repository import ExtractionRepository
from app.features.extraction.spreadsheet_mapper import (
    resolve_column_mapping,
    row_to_effective_data,
)


def _needs_vision_image(page: dict[str, Any], threshold: float) -> bool:
    if page.get("source_type") == "image":
        return True
    qm = page.get("quality_metrics") or {}
    if bool(qm.get("is_low_quality")):
        return True
    score = page.get("ocr_confidence")
    return score is not None and float(score) < threshold


class ExtractionService:
    def __init__(
        self,
        doc_repo: DocumentRepository,
        ext_repo: ExtractionRepository,
        extractor: LLMExtractor,
        settings: Settings,
        storage: ObjectStorage | None = None,
        redis: Redis | None = None,
    ) -> None:
        self._doc_repo = doc_repo
        self._ext_repo = ext_repo
        self._extractor = extractor
        self._settings = settings
        self._storage = storage
        self._redis = redis

    async def _extract_unit(
        self,
        *,
        unit: DocumentUnit,
        document_id: str,
        owner_id: str,
        file_kind: str,
        local_path: Path | None,
        sem: asyncio.Semaphore,
        running_header: str = "",
    ) -> dict[str, Any]:
        page_texts = {int(p["page_number"]): str(p.get("text") or "") for p in unit.pages}
        page_ocr = {int(p["page_number"]): p.get("ocr_confidence") for p in unit.pages}
        low_ocr_pages = [
            pnum
            for pnum, score in page_ocr.items()
            if score is not None and float(score) < self._settings.ocr_confidence_threshold
        ]
        vision_pages = [
            int(p["page_number"])
            for p in unit.pages
            if _needs_vision_image(p, self._settings.ocr_confidence_threshold)
        ]
        image_payloads: list[tuple[int, bytes]] | None = None
        if vision_pages and local_path is not None and local_path.exists():
            image_payloads = await asyncio.to_thread(
                render_low_ocr_images, local_path, file_kind, vision_pages
            )
            text_pages = [
                (p, "" if p in low_ocr_pages else page_texts[p]) for p in sorted(page_texts)
            ]
        else:
            text_pages = [(p, page_texts[p]) for p in sorted(page_texts)]

        async with sem:
            call = await self._extractor.extract_invoice(
                pages=text_pages,
                model_id=self._settings.anthropic_model,
                image_payloads=image_payloads,
                running_header=running_header,
            )
            if call.stop_reason == "max_tokens" and len(unit.pages) > 1:
                return await self._extract_unit_windowed(
                    unit=unit,
                    document_id=document_id,
                    owner_id=owner_id,
                    file_kind=file_kind,
                    local_path=local_path,
                    sem=sem,
                )

            record, critical_ungrounded = build_record_from_call(
                document_id=document_id,
                owner_id=owner_id,
                chunk_index=unit.chunk_index,
                start_page=unit.start_page,
                end_page=unit.end_page,
                call=call,
                page_texts=page_texts,
                page_ocr=page_ocr,
                escalated=False,
            )
            should_escalate = (
                bool(low_ocr_pages or critical_ungrounded)
                and record["status"] == "completed"
                and self._settings.anthropic_escalation_model != self._settings.anthropic_model
            )
            if should_escalate:
                esc_call = await self._extractor.extract_invoice(
                    pages=text_pages,
                    model_id=self._settings.anthropic_escalation_model,
                    image_payloads=image_payloads,
                    running_header=running_header,
                )
                if esc_call.parsed is not None:
                    esc_record, _ = build_record_from_call(
                        document_id=document_id,
                        owner_id=owner_id,
                        chunk_index=unit.chunk_index,
                        start_page=unit.start_page,
                        end_page=unit.end_page,
                        call=esc_call,
                        page_texts=page_texts,
                        page_ocr=page_ocr,
                        escalated=True,
                    )
                    return esc_record
            return record

    async def _extract_unit_windowed(
        self,
        *,
        unit: DocumentUnit,
        document_id: str,
        owner_id: str,
        file_kind: str,
        local_path: Path | None,
        sem: asyncio.Semaphore,
    ) -> dict[str, Any]:
        """Fallback when a multi-page invoice hits max_tokens: split and merge rows."""
        header_hint = "\n".join(str(unit.pages[0].get("text") or "").splitlines()[:20])
        merged_items: list[dict[str, Any]] = []
        base_record: dict[str, Any] | None = None
        for idx, page in enumerate(unit.pages):
            sub_unit = DocumentUnit(chunk_index=unit.chunk_index, pages=[page])
            rec = await self._extract_unit(
                unit=sub_unit,
                document_id=document_id,
                owner_id=owner_id,
                file_kind=file_kind,
                local_path=local_path,
                sem=sem,
                running_header="" if idx == 0 else header_hint,
            )
            if base_record is None:
                base_record = rec
            eff = rec.get("effective_data") or {}
            merged_items.extend(eff.get("line_items") or [])
        assert base_record is not None
        base_record["start_page"] = unit.start_page
        base_record["end_page"] = unit.end_page
        if base_record.get("effective_data"):
            base_record["effective_data"]["line_items"] = merged_items
        base_record["needs_review"] = True
        return base_record

    async def _extract_spreadsheets(self, document_id: str, owner_id: str) -> int:
        sheets = await self._doc_repo.list_sheets(document_id)
        records: list[dict[str, Any]] = []
        chunk_idx = 0
        for sheet in sheets:
            if sheet.get("status") != "completed":
                continue
            sheet_index = int(sheet["sheet_index"])
            columns = list(sheet.get("columns") or [])
            sample_docs, _ = await self._doc_repo.list_sheet_rows_paginated(
                document_id, sheet_index, page=1, page_size=5
            )
            sample_rows = [dict(r.get("data") or {}) for r in sample_docs]
            mapping, used_llm = await resolve_column_mapping(
                columns=columns,
                sample_rows=sample_rows,
                extractor=self._extractor,
                model_id=self._settings.anthropic_model,
            )
            model_used = self._settings.anthropic_model if used_llm else "deterministic"
            page = 1
            while True:
                batch_docs, total = await self._doc_repo.list_sheet_rows_paginated(
                    document_id, sheet_index, page=page, page_size=200
                )
                if not batch_docs:
                    break
                for row_doc in batch_docs:
                    raw_d, eff_d = row_to_effective_data(dict(row_doc.get("data") or {}), mapping)
                    records.append(
                        build_spreadsheet_record(
                            document_id=document_id,
                            owner_id=owner_id,
                            chunk_index=chunk_idx,
                            row_number=int(row_doc.get("row_number", 1)),
                            model_id=model_used,
                            raw_data=raw_d,
                            effective_data=eff_d,
                        )
                    )
                    chunk_idx += 1
                if (page * 200) >= total:
                    break
                page += 1
        await self._ext_repo.upsert_many(records)
        return len(records)

    async def extract_document(self, document_id: str) -> str:
        doc = await self._doc_repo.find_document(document_id)
        if doc is None:
            return "missing"
        owner_id = str(doc["owner_id"])
        file_kind = str(doc["file_kind"])

        if file_kind in ("xlsx", "xls", "csv"):
            count = await self._extract_spreadsheets(document_id, owner_id)
            return f"extracted:{count}"

        pages, _ = await self._doc_repo.list_pages_paginated(
            document_id, page=1, page_size=5000, include_blocks=False
        )
        completed_pages = [p for p in pages if p.get("status") == "completed"]
        if not completed_pages:
            return "no_pages"

        needs_file = any(
            _needs_vision_image(p, self._settings.ocr_confidence_threshold)
            for p in completed_pages
        )
        local_path: Path | None = None
        try:
            if needs_file and self._storage is not None:
                temp_dir = Path(tempfile.gettempdir()) / "docintel_extract"
                temp_dir.mkdir(parents=True, exist_ok=True)
                ext = Path(str(doc["original_filename"])).suffix.lower() or f".{file_kind}"
                local_path = temp_dir / f"{document_id}{ext}"
                await asyncio.to_thread(
                    self._storage.download_file, str(doc["storage_key"]), local_path
                )

            units = await split_pages_into_units(
                completed_pages,
                extractor=self._extractor,
                model_id=self._settings.anthropic_model,
            )
            sem = asyncio.Semaphore(max(1, self._settings.extraction_concurrency))
            records = await asyncio.gather(
                *[
                    self._extract_unit(
                        unit=unit,
                        document_id=document_id,
                        owner_id=owner_id,
                        file_kind=file_kind,
                        local_path=local_path,
                        sem=sem,
                    )
                    for unit in units
                ]
            )
            await self._ext_repo.upsert_many(list(records))
            return f"extracted:{len(records)}"
        finally:
            if local_path is not None:
                local_path.unlink(missing_ok=True)
