"""Environment-based configuration. Every variable is prefixed with AGENTOPS_."""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AGENTOPS_", env_file=".env", extra="ignore")

    environment: str = "development"  # development | production
    data_dir: Path = BACKEND_DIR / "data"
    database_url: str = ""  # empty means SQLite inside data_dir
    secret_key: str = ""  # required in production; generated into data_dir for development
    secret_key_previous: str = ""  # accepted for decryption only, to allow rotation

    allow_signup: bool = True
    session_hours: int = 72
    cookie_secure: bool | None = None  # None: secure in production, not in development
    cors_origins: str = ""

    allow_private_endpoints: bool = False  # needed for Ollama, vLLM and other local servers
    enable_code_evaluators: bool = False
    worker_threads: int = 4
    max_body_bytes: int = 5_000_000
    trust_proxy_headers: bool = False

    login_rate_per_minute: int = 10
    ingest_rate_per_minute: int = 1200
    execute_rate_per_minute: int = 60

    anthropic_version: str = "2026-10-21"
    log_level: str = "INFO"

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @property
    def db_url(self) -> str:
        if self.database_url:
            url = self.database_url
            for prefix in ("postgres://", "postgresql://"):
                if url.startswith(prefix):
                    return "postgresql+psycopg://" + url[len(prefix) :]
            return url
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{self.data_dir / 'agentops.db'}"

    @property
    def use_secure_cookie(self) -> bool:
        return self.is_production if self.cookie_secure is None else self.cookie_secure

    def resolve_secret_key(self) -> str:
        """Return the master secret, creating a development one (mode 0600) when none is set."""
        if self.secret_key:
            if self.is_production and len(self.secret_key) < 32:
                raise RuntimeError("AGENTOPS_SECRET_KEY must be at least 32 characters in production")
            return self.secret_key
        if self.is_production:
            raise RuntimeError("AGENTOPS_SECRET_KEY is required when AGENTOPS_ENVIRONMENT=production")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        path = self.data_dir / ".secret_key"
        if not path.exists():
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as handle:
                handle.write(secrets.token_urlsafe(48))
        return path.read_text().strip()


@lru_cache
def get_settings() -> Settings:
    return Settings()
