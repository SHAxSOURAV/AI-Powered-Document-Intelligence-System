import re
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DURATION_PATTERN = re.compile(r"^(\d+)([smhd])$")
_UNIT_MAP = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}
_ENV_FILE = Path(__file__).resolve().parent.parent.parent / ".env"


def parse_duration(raw: str) -> timedelta:
    match = _DURATION_PATTERN.match(raw.strip().lower())
    if not match:
        raise ValueError(f"Invalid duration '{raw}'. Expected format like '15m', '1h', or '30d'.")
    amount, unit = int(match.group(1)), match.group(2)
    if amount <= 0:
        raise ValueError("Duration must be greater than zero.")
    return timedelta(**{_UNIT_MAP[unit]: amount})


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    node_env: str = "development"
    base_url: str = "0.0.0.0"
    port: int = 8888
    cors_origins: str = "http://localhost:3000"
    mongodb_uri: str = Field(..., min_length=1)
    db_name: str = Field(..., min_length=1)
    redis_url: str = ""
    storage_provider: str = "s3"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    aws_region: str = "auto"
    aws_s3_bucket_name: str = ""
    s3_endpoint_url: str = ""
    jwt_secret: str = Field(..., min_length=16)
    jwt_refresh_secret: str = Field(..., min_length=16)
    jwt_algorithm: str = "HS256"
    jwt_expires_in: str = "15m"
    jwt_refresh_expires_in: str = "30d"
    refresh_cookie_name: str = "refresh_token"
    cookie_secure: bool | None = None
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    max_upload_mb: int = 100
    max_files_per_batch: int = 20
    max_batch_mb: int = 250
    upload_rate_limit_per_minute: int = 30
    max_pdf_pages: int = 2000
    pdf_batch_size: int = 20
    arq_max_jobs: int = Field(default=2, ge=1, le=20)
    ocr_confidence_threshold: float = 0.72
    max_zip_uncompressed_mb: int = 200
    max_zip_ratio: int = 100
    max_zip_members: int = 2000
    max_image_pixels: int = 40_000_000
    max_tiff_frames: int = 200
    max_spreadsheet_rows: int = 50_000
    max_spreadsheet_cols: int = 200
    max_csv_field_bytes: int = 1_048_576
    presigned_url_ttl_seconds: int = 600
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-haiku-5-5"
    anthropic_escalation_model: str = "claude-sonnet-5-6"
    llm_provider: Literal["anthropic", "ollama"] = "anthropic"
    extraction_max_tokens: int = 8192
    extraction_timeout_seconds: float = 60.0
    extraction_concurrency: int = 10
    math_rounding_tolerance: str = "0.01"
    future_date_grace_days: int = 1
    high_value_review_threshold: str = "0"
    duplicate_date_window_days: int = 14
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    vision_timeout_seconds: float = 30.0
    vision_max_tokens: int = 4096
    embedding_provider: Literal["fastembed"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    fastembed_cache_path: str = ""
    search_chunk_tokens: int = 300
    search_chunk_overlap_tokens: int = 40
    search_qvec_cache_ttl: int = 3600
    search_res_cache_ttl: int = 180
    search_vector_index_name: str = "chunks_vector_index"
    search_lexical_index_name: str = "chunks_lexical_index"

    @field_validator("jwt_expires_in", "jwt_refresh_expires_in")
    @classmethod
    def validate_duration(cls, value: str) -> str:
        parse_duration(value)
        return value

    @property
    def access_token_ttl(self) -> timedelta:
        return parse_duration(self.jwt_expires_in)

    @property
    def refresh_token_ttl(self) -> timedelta:
        return parse_duration(self.jwt_refresh_expires_in)

    @property
    def is_cookie_secure(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.node_env.strip().lower() != "development"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_batch_bytes(self) -> int:
        return self.max_batch_mb * 1024 * 1024

    @property
    def max_zip_uncompressed_bytes(self) -> int:
        return self.max_zip_uncompressed_mb * 1024 * 1024

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
