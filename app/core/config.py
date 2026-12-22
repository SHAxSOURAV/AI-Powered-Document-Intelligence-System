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
    jwt_secret: str = Field(..., min_length=16)
    jwt_refresh_secret: str = Field(..., min_length=16)
    jwt_algorithm: str = "HS256"
    jwt_expires_in: str = "15m"
    jwt_refresh_expires_in: str = "30d"
    refresh_cookie_name: str = "refresh_token"
    cookie_secure: bool | None = None
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"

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
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
