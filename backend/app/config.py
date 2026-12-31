"""Environment-driven settings. Secrets come from the environment only."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]


def _csv(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in value.split(",") if item.strip())


def _int(value: str, fallback: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


@dataclass
class Settings:
    app_name: str = "CareerPilot AI"
    environment: str = "development"
    database_url: str = field(
        default_factory=lambda: f"sqlite:///{ROOT_DIR / 'data' / 'careerpilot.db'}"
    )
    data_dir: Path = field(default_factory=lambda: ROOT_DIR / "data")

    # LLM: "mock" by default so the app runs/tests with no key. A real
    # provider is wired in app/llm/factory.py once its key is in .env.
    llm_provider: str = "mock"
    llm_api_key: str = ""
    llm_model: str = ""

    # Sources (SRS FR-04 / FR-05)
    mock_careers_url: str = "http://127.0.0.1:8001"
    greenhouse_base_url: str = "https://boards-api.greenhouse.io/v1"
    greenhouse_boards: tuple[str, ...] = ()
    poller_enabled: bool = False
    poll_interval_seconds: int = 15
    real_feed_interval_seconds: int = 900

    # Session cookie (SRS §9 demo session — no passwords in the MVP)
    cookie_name: str = "cp_session"
    cookie_secure: bool = False
    session_ttl_days: int = 7

    cors_origins: tuple[str, ...] = (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    )

    # FR-01 upload guardrail (enforced later, configured now)
    max_resume_bytes: int = 5 * 1024 * 1024

    @property
    def private_dir(self) -> Path:
        """Private file storage — never served at a public URL (NFR-02)."""
        return self.data_dir / "private"

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            environment=os.getenv("APP_ENV", "development"),
            database_url=os.getenv("DATABASE_URL", f"sqlite:///{ROOT_DIR / 'data' / 'careerpilot.db'}"),
            data_dir=Path(os.getenv("DATA_DIR", str(ROOT_DIR / "data"))),
            llm_provider=os.getenv("LLM_PROVIDER", "mock").strip().lower() or "mock",
            llm_api_key=(
                os.getenv("LLM_API_KEY")
                or os.getenv("OPENAI_API_KEY")
                or os.getenv("GEMINI_API_KEY")
                or os.getenv("ANTHROPIC_API_KEY")
                or os.getenv("GROQ_API_KEY")
                or ""
            ),
            llm_model=os.getenv("LLM_MODEL", ""),
            mock_careers_url=os.getenv("MOCK_CAREERS_URL", "http://127.0.0.1:8001").rstrip("/"),
            greenhouse_base_url=os.getenv(
                "GREENHOUSE_BASE_URL", "https://boards-api.greenhouse.io/v1"
            ).rstrip("/"),
            greenhouse_boards=_csv(os.getenv("GREENHOUSE_BOARDS", "")),
            poller_enabled=os.getenv("POLLER_ENABLED", "false").lower() in ("1", "true", "yes"),
            poll_interval_seconds=_int(os.getenv("POLL_INTERVAL_SECONDS", ""), 15),
            real_feed_interval_seconds=_int(os.getenv("REAL_FEED_INTERVAL_SECONDS", ""), 900),
            cookie_secure=os.getenv("COOKIE_SECURE", "false").lower() in ("1", "true", "yes"),
            cors_origins=_csv(os.getenv("CORS_ORIGINS", ""))
            or ("http://localhost:5173", "http://127.0.0.1:5173"),
            max_resume_bytes=_int(os.getenv("MAX_RESUME_BYTES", ""), 5 * 1024 * 1024),
        )
