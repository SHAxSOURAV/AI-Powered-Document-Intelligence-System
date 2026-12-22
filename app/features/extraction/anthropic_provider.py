"""AsyncAnthropic structured extractor (output_config.format, prompt cache, no deprecated args)."""

import asyncio
import base64
import logging
import time
from typing import Any, cast

from anthropic import APIConnectionError, APIStatusError, AsyncAnthropic, RateLimitError
from anthropic.types import MessageParam
from pydantic import ValidationError

from app.core.config import Settings
from app.core.error_codes import ErrorCode
from app.features.extraction.pricing import estimate_cost_usd
from app.features.extraction.prompts import (
    BOUNDARY_SYSTEM_PROMPT,
    SPREADSHEET_MAP_SYSTEM_PROMPT,
    SYSTEM_PROMPT_V2,
    build_boundary_user_prompt,
    build_pages_user_prompt,
    build_spreadsheet_map_prompt,
)
from app.features.extraction.protocol import ExtractionCallResult, TokenUsage
from app.features.extraction.schema_utils import build_strict_output_config, parse_text_to_model
from app.features.extraction.schemas import (
    BoundaryDecisionList,
    InvoiceExtractionOutput,
    SpreadsheetColumnMapping,
)

logger = logging.getLogger(__name__)
_MAX_TRANSIENT_RETRIES = 3

__all__ = ["AnthropicExtractor", "estimate_cost_usd"]


def _extract_usage(response: Any) -> TokenUsage:
    u = getattr(response, "usage", None)
    if u is None:
        return TokenUsage()
    return TokenUsage(
        input_tokens=int(getattr(u, "input_tokens", 0) or 0),
        output_tokens=int(getattr(u, "output_tokens", 0) or 0),
        cache_read_tokens=int(getattr(u, "cache_read_input_tokens", 0) or 0),
        cache_creation_tokens=int(getattr(u, "cache_creation_input_tokens", 0) or 0),
    )


def _extract_raw_text(response: Any) -> str:
    return "\n".join(
        block.text
        for block in getattr(response, "content", [])
        if getattr(block, "type", None) == "text"
    )


def _cached_system(prompt: str) -> list[dict[str, Any]]:
    return [{"type": "text", "text": prompt, "cache_control": {"type": "ephemeral", "ttl": "5m"}}]


def _err_result(
    *,
    model_id: str,
    error_code: ErrorCode,
    message: str,
    raw_text: str = "",
    stop_reason: str | None = None,
    latency_ms: int = 0,
    usage: TokenUsage | None = None,
) -> ExtractionCallResult:
    return ExtractionCallResult(
        parsed=None,
        raw_text=raw_text,
        model_id=model_id,
        stop_reason=stop_reason,
        latency_ms=latency_ms,
        usage=usage or TokenUsage(),
        error_code=error_code.value,
        error_message=message[:280],
    )


class AnthropicExtractor:
    """Async Anthropic client using GA output_config.format and ephemeral system prompt cache."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = AsyncAnthropic(
            api_key=settings.anthropic_api_key,
            timeout=settings.extraction_timeout_seconds,
        )

    async def close(self) -> None:
        await self._client.close()

    async def _call_with_backoff(self, coro_factory: Any) -> Any:
        for attempt in range(_MAX_TRANSIENT_RETRIES):
            try:
                return await coro_factory()
            except (RateLimitError, APIConnectionError) as exc:
                if attempt == _MAX_TRANSIENT_RETRIES - 1:
                    raise
                delay = (2**attempt) * 0.75 + (attempt * 0.2)
                logger.warning("Anthropic transient error (%s), retry in %.2fs", exc, delay)
                await asyncio.sleep(delay)
            except APIStatusError as exc:
                if exc.status_code >= 500 and attempt < _MAX_TRANSIENT_RETRIES - 1:
                    await asyncio.sleep((2**attempt) * 0.75)
                    continue
                raise

    async def _parse_call(
        self,
        *,
        model_id: str,
        max_tokens: int,
        system_prompt: str,
        user_content: str | list[dict[str, Any]],
        model_cls: type[Any],
    ) -> Any:
        msg = cast(MessageParam, {"role": "user", "content": user_content})
        output_cfg = cast(Any, build_strict_output_config(model_cls))
        system_blocks = cast(Any, _cached_system(system_prompt))
        return await self._call_with_backoff(
            lambda: self._client.messages.create(
                model=model_id,
                max_tokens=max_tokens,
                system=system_blocks,
                messages=[msg],
                output_config=output_cfg,
            )
        )

    async def extract_invoice(
        self,
        *,
        pages: list[tuple[int, str]],
        model_id: str,
        image_payloads: list[tuple[int, bytes]] | None = None,
        running_header: str = "",
    ) -> ExtractionCallResult:
        if not self._settings.anthropic_api_key:
            return _err_result(
                model_id=model_id,
                error_code=ErrorCode.LLM_UNAVAILABLE,
                message="ANTHROPIC_API_KEY is not configured.",
            )

        content: list[dict[str, Any]] = []
        if image_payloads:
            for page_num, img_bytes in image_payloads:
                media_type = "image/png" if img_bytes.startswith(b"\x89PNG") else "image/jpeg"
                content.append({"type": "text", "text": f"[PAGE {page_num} IMAGE]"})
                content.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": base64.b64encode(img_bytes).decode("utf-8"),
                        },
                    }
                )
        content.append(
            {"type": "text", "text": build_pages_user_prompt(pages, running_header=running_header)}
        )

        started = time.perf_counter()
        try:
            response = await self._parse_call(
                model_id=model_id,
                max_tokens=self._settings.extraction_max_tokens,
                system_prompt=SYSTEM_PROMPT_V2,
                user_content=content,
                model_cls=InvoiceExtractionOutput,
            )
        except Exception as exc:
            return _err_result(
                model_id=model_id,
                error_code=ErrorCode.LLM_UNAVAILABLE,
                message=str(exc),
                latency_ms=int((time.perf_counter() - started) * 1000),
            )

        latency_ms = int((time.perf_counter() - started) * 1000)
        usage = _extract_usage(response)
        stop_reason = getattr(response, "stop_reason", None)
        raw_text = _extract_raw_text(response)

        if stop_reason == "refusal":
            details = str(getattr(response, "stop_details", "") or "Model refused request.")
            return _err_result(
                model_id=model_id,
                error_code=ErrorCode.LLM_REFUSAL,
                message=details,
                raw_text=raw_text,
                stop_reason=stop_reason,
                latency_ms=latency_ms,
                usage=usage,
            )
        if stop_reason in ("max_tokens", "model_context_window_exceeded"):
            msg = (
                "Output truncated at max_tokens."
                if stop_reason == "max_tokens"
                else "Input exceeded context window."
            )
            return _err_result(
                model_id=model_id,
                error_code=ErrorCode.LLM_TRUNCATED,
                message=msg,
                raw_text=raw_text,
                stop_reason=stop_reason,
                latency_ms=latency_ms,
                usage=usage,
            )

        try:
            parsed = parse_text_to_model(raw_text, InvoiceExtractionOutput)
        except ValidationError as exc:
            return _err_result(
                model_id=model_id,
                error_code=ErrorCode.LLM_INVALID_SCHEMA,
                message=str(exc),
                raw_text=raw_text,
                stop_reason=stop_reason,
                latency_ms=latency_ms,
                usage=usage,
            )
        if parsed is None:
            return _err_result(
                model_id=model_id,
                error_code=ErrorCode.LLM_INVALID_SCHEMA,
                message="Structured output could not be parsed.",
                raw_text=raw_text,
                stop_reason=stop_reason,
                latency_ms=latency_ms,
                usage=usage,
            )
        return ExtractionCallResult(
            parsed=parsed,
            raw_text=raw_text,
            model_id=model_id,
            stop_reason=stop_reason,
            latency_ms=latency_ms,
            usage=usage,
        )

    async def detect_boundaries(
        self, *, summaries: list[tuple[int, str]], model_id: str
    ) -> BoundaryDecisionList | None:
        if not self._settings.anthropic_api_key or not summaries:
            return None
        try:
            response = await self._parse_call(
                model_id=model_id,
                max_tokens=1024,
                system_prompt=BOUNDARY_SYSTEM_PROMPT,
                user_content=build_boundary_user_prompt(summaries),
                model_cls=BoundaryDecisionList,
            )
            return cast(
                BoundaryDecisionList | None,
                parse_text_to_model(_extract_raw_text(response), BoundaryDecisionList),
            )
        except Exception as exc:
            logger.warning("Boundary LLM fallback failed: %s", exc)
            return None

    async def map_spreadsheet_columns(
        self, *, columns: list[str], sample_rows: list[dict[str, str | None]], model_id: str
    ) -> SpreadsheetColumnMapping | None:
        if not self._settings.anthropic_api_key or not columns:
            return None
        try:
            response = await self._parse_call(
                model_id=model_id,
                max_tokens=512,
                system_prompt=SPREADSHEET_MAP_SYSTEM_PROMPT,
                user_content=build_spreadsheet_map_prompt(columns, sample_rows),
                model_cls=SpreadsheetColumnMapping,
            )
            return cast(
                SpreadsheetColumnMapping | None,
                parse_text_to_model(_extract_raw_text(response), SpreadsheetColumnMapping),
            )
        except Exception as exc:
            logger.warning("Spreadsheet mapping LLM call failed: %s", exc)
            return None
