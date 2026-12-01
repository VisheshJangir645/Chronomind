import os
from dataclasses import dataclass, field
from typing import List, Optional


def _parse_origins(raw: str) -> List[str]:
    origins = [item.strip() for item in raw.split(",") if item.strip()]
    return origins or ["*"]


def _parse_list(raw: str) -> List[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    """Environment-driven application configuration."""

    allowed_origins: List[str] = field(
        default_factory=lambda: _parse_origins(os.getenv("ALLOWED_ORIGINS", "*"))
    )
    cache_ttl_seconds: int = int(os.getenv("CACHE_TTL_SECONDS", "1800"))
    dataset_cache_ttl_seconds: int = int(os.getenv("DATASET_CACHE_TTL_SECONDS", "7200"))
    max_cache_entries: int = int(os.getenv("MAX_CACHE_ENTRIES", "512"))
    redis_url: Optional[str] = os.getenv("REDIS_URL") or None
    max_upload_bytes: int = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
    max_dataset_rows: int = int(os.getenv("MAX_DATASET_ROWS", "5000"))
    rate_limit_requests: int = int(os.getenv("RATE_LIMIT_REQUESTS", "120"))
    rate_limit_window_seconds: int = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
    trust_x_forwarded_for: bool = os.getenv("TRUST_X_FORWARDED_FOR", "false").lower() in ("1", "true", "yes")
    trusted_proxies: List[str] = field(
        default_factory=lambda: _parse_list(os.getenv("TRUSTED_PROXIES", ""))
    )


settings = Settings()
