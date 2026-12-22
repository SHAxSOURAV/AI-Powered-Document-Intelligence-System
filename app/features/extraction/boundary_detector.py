"""Logical document boundary detector for multi-page / 1,000-page PDF bundles."""

import re
from dataclasses import dataclass
from typing import Any

from app.features.extraction.protocol import LLMExtractor

_PAGE_RESET_RE = re.compile(r"\bpage\s+1\s+(?:of|/)\s+\d+", re.IGNORECASE)
_INVOICE_HEADER_RE = re.compile(
    r"\b(?:tax\s+invoice|invoice\s*(?:no|number|#)|credit\s+note|sales\s+receipt)\b",
    re.IGNORECASE,
)
_INVOICE_ID_RE = re.compile(
    r"\b(?:invoice|inv|bill|receipt)[ \t]*(?:no\.?|number|#|:)[ \t]*([A-Z0-9][A-Z0-9\-/]{1,24})",
    re.IGNORECASE,
)
_CONT_CUE_RE = re.compile(
    r"\b(?:continued|brought\s+forward|carried\s+forward|page\s+[2-9]\s+(?:of|/))\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DocumentUnit:
    chunk_index: int
    pages: list[dict[str, Any]]

    @property
    def start_page(self) -> int:
        return int(self.pages[0]["page_number"])

    @property
    def end_page(self) -> int:
        return int(self.pages[-1]["page_number"])


def _extract_invoice_token(text: str) -> str | None:
    match = _INVOICE_ID_RE.search(text[:1200])
    if not match:
        return None
    token = match.group(1).strip().upper()
    if not any(ch.isdigit() for ch in token):
        return None
    if token.isdigit() and len(token) < 3:
        return None
    return token


def _top_signature(text: str) -> str:
    for line in text.splitlines()[:4]:
        cleaned = re.sub(r"\s+", " ", line).strip().lower()
        if len(cleaned) >= 4:
            return cleaned[:60]
    return ""


def _page_summary(text: str) -> str:
    lines = text.splitlines()
    head = lines[:15]
    tail = lines[-5:] if len(lines) > 20 else []
    return "\n".join(head + (["..."] + tail if tail else []))[:1200]


def split_pages_deterministic(pages: list[dict[str, Any]]) -> tuple[list[DocumentUnit], list[int]]:
    """Fast deterministic pass over sorted page dicts. Returns (units, ambiguous_page_nums)."""
    if not pages:
        return [], []
    sorted_pages = sorted(pages, key=lambda p: int(p["page_number"]))
    units: list[DocumentUnit] = []
    ambiguous: list[int] = []
    current: list[dict[str, Any]] = [sorted_pages[0]]
    prev_token = _extract_invoice_token(str(sorted_pages[0].get("text") or ""))
    prev_top = _top_signature(str(sorted_pages[0].get("text") or ""))

    for page in sorted_pages[1:]:
        pnum = int(page["page_number"])
        text = str(page.get("text") or "")
        head = text[:800]
        cur_token = _extract_invoice_token(text)
        cur_top = _top_signature(text)

        is_cont = bool(_CONT_CUE_RE.search(head))
        has_reset = bool(_PAGE_RESET_RE.search(head))
        token_changed = bool(cur_token and prev_token and cur_token != prev_token)
        header_changed = bool(
            _INVOICE_HEADER_RE.search(head) and not is_cont and cur_top and cur_top != prev_top
        )
        starts_new = has_reset or token_changed or header_changed
        if not starts_new and not is_cont and cur_token and not prev_token:
            ambiguous.append(pnum)

        if starts_new:
            units.append(DocumentUnit(chunk_index=len(units), pages=current))
            current = [page]
            prev_token = cur_token
            prev_top = cur_top
        else:
            current.append(page)
            if cur_token:
                prev_token = cur_token
            if cur_top and not prev_top:
                prev_top = cur_top

    units.append(DocumentUnit(chunk_index=len(units), pages=current))
    return units, ambiguous


async def split_pages_into_units(
    pages: list[dict[str, Any]],
    *,
    extractor: LLMExtractor | None = None,
    model_id: str = "claude-haiku-5-5",
    window_size: int = 8,
) -> list[DocumentUnit]:
    """Split pages deterministically and invoke lightweight LLM window only if ambiguous."""
    units, ambiguous = split_pages_deterministic(pages)
    if not ambiguous or extractor is None or len(pages) <= 1:
        return units

    sorted_pages = sorted(pages, key=lambda p: int(p["page_number"]))
    by_num = {int(p["page_number"]): p for p in sorted_pages}
    llm_starts: set[int] = set()
    for i in range(0, len(ambiguous), window_size):
        chunk_nums = ambiguous[i : i + window_size]
        summaries = [
            (num, _page_summary(str(by_num[num].get("text") or "")))
            for num in chunk_nums
            if num in by_num
        ]
        decision = await extractor.detect_boundaries(summaries=summaries, model_id=model_id)
        if decision:
            for item in decision.decisions:
                if item.starts_new_document:
                    llm_starts.add(item.page_number)

    if not llm_starts:
        return units

    refined: list[DocumentUnit] = []
    for unit in units:
        buf: list[dict[str, Any]] = []
        for page in unit.pages:
            pnum = int(page["page_number"])
            if buf and pnum in llm_starts:
                refined.append(DocumentUnit(chunk_index=len(refined), pages=buf))
                buf = [page]
            else:
                buf.append(page)
        if buf:
            refined.append(DocumentUnit(chunk_index=len(refined), pages=buf))
    return refined
