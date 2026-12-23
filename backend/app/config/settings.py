from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import (
    Field,
    RedisDsn,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_ROOT / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        env_ignore_empty=True,
        extra="ignore",
    )

    app_env: Literal["development", "test", "production"] = "development"
    app_host: str = "127.0.0.1"
    app_port: int = Field(default=8088, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    redis_url: RedisDsn = RedisDsn("redis://127.0.0.1:6382/0")

    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://127.0.0.1:5178"]
    )

    providers_enabled: bool = False
    client_requests_per_minute: int = Field(default=120, ge=1, le=10000)
    max_outbound_concurrency: int = Field(default=6, ge=1, le=6)
    request_deadline_seconds: float = Field(default=8, gt=0, le=8)
    dashboard_deadline_seconds: float = Field(default=2.5, gt=0, le=2.5)
    max_provider_attempts: int = Field(default=2, ge=1, le=2)

    nominatim_contact: str | None = None
    crossref_mailto: str | None = None

    openalex_api_key: SecretStr | None = None
    github_token: SecretStr | None = None

    @field_validator("cors_origins")
    @classmethod
    def validate_origins(cls, origins: list[str]) -> list[str]:
        for origin in origins:
            parsed = urlsplit(origin)

            if (
                "*" in origin
                or parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
            ):
                raise ValueError("Explicit HTTP(S) origins required")

            # Accessing port also validates malformed port values.
            _ = parsed.port

        return origins

    @model_validator(mode="after")
    def validate_deadlines(self) -> "Settings":
        if self.dashboard_deadline_seconds > self.request_deadline_seconds:
            raise ValueError(
                "Dashboard deadline exceeds request deadline"
            )

        return self
