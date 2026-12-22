"""Provider-agnostic LLM extraction protocol (Anthropic default, optional Ollama)."""

from dataclasses import dataclass, field
from typing import Protocol

from app.features.extraction.schemas import (
    BoundaryDecisionList,
    InvoiceExtractionOutput,
    SpreadsheetColumnMapping,
)


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0


@dataclass(frozen=True)
class ExtractionCallResult:
    parsed: InvoiceExtractionOutput | None
    raw_text: str
    model_id: str
    stop_reason: str | None
    latency_ms: int
    usage: TokenUsage = field(default_factory=TokenUsage)
    error_code: str | None = None
    error_message: str | None = None


class LLMExtractor(Protocol):
    async def extract_invoice(
        self,
        *,
        pages: list[tuple[int, str]],
        model_id: str,
        image_payloads: list[tuple[int, bytes]] | None = None,
        running_header: str = "",
    ) -> ExtractionCallResult: ...

    async def detect_boundaries(
        self,
        *,
        summaries: list[tuple[int, str]],
        model_id: str,
    ) -> BoundaryDecisionList | None: ...

    async def map_spreadsheet_columns(
        self,
        *,
        columns: list[str],
        sample_rows: list[dict[str, str | None]],
        model_id: str,
    ) -> SpreadsheetColumnMapping | None: ...
