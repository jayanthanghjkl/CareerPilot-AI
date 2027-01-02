"""Environment-driven settings. Secrets come from the environment only.

Settings are read from real environment variables first; missing values
fall back to a local ``.env`` file (repo root ``.env`` or ``backend/.env``
— copy ``.env.example`` to create one; ``.env`` is gitignored and must
never be committed) and finally to the defaults below. An explicit
``ENV_FILE`` path overrides the search. Blank values count as unset.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]

_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _load_dotenv_file(path: Path) -> None:
    """Load KEY=value lines into os.environ without overriding real env vars."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if not _KEY_RE.match(key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].rstrip()
        os.environ.setdefault(key, value)


def load_env_files() -> None:
    """Load ENV_FILE if set, else <repo>/.env then backend/.env (first wins)."""
    explicit = os.getenv("ENV_FILE")
    if explicit:
        _load_dotenv_file(Path(explicit))
        return
    _load_dotenv_file(ROOT_DIR / ".env")
    _load_dotenv_file(BACKEND_DIR / ".env")


def _env(name: str, fallback: str) -> str:
    """Env var with blank treated as unset."""
    return os.getenv(name) or fallback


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

    # FR-01 upload guardrail
    max_resume_bytes: int = 5 * 1024 * 1024

    @property
    def private_dir(self) -> Path:
        """Private file storage — never served at a public URL (NFR-02)."""
        return self.data_dir / "private"

    @classmethod
    def from_env(cls) -> Settings:
        load_env_files()
        return cls(
            environment=_env("APP_ENV", "development"),
            database_url=_env(
                "DATABASE_URL", f"sqlite:///{ROOT_DIR / 'data' / 'careerpilot.db'}"
            ),
            data_dir=Path(_env("DATA_DIR", str(ROOT_DIR / "data"))),
            llm_provider=_env("LLM_PROVIDER", "mock").strip().lower(),
            llm_api_key=(
                os.getenv("LLM_API_KEY")
                or os.getenv("OPENAI_API_KEY")
                or os.getenv("GEMINI_API_KEY")
                or os.getenv("ANTHROPIC_API_KEY")
                or os.getenv("GROQ_API_KEY")
                or ""
            ),
            llm_model=os.getenv("LLM_MODEL", ""),
            mock_careers_url=_env("MOCK_CAREERS_URL", "http://127.0.0.1:8001").rstrip("/"),
            greenhouse_base_url=_env(
                "GREENHOUSE_BASE_URL", "https://boards-api.greenhouse.io/v1"
            ).rstrip("/"),
            greenhouse_boards=_csv(os.getenv("GREENHOUSE_BOARDS", "")),
            poller_enabled=_env("POLLER_ENABLED", "false").lower() in ("1", "true", "yes"),
            poll_interval_seconds=_int(os.getenv("POLL_INTERVAL_SECONDS", ""), 15),
            real_feed_interval_seconds=_int(os.getenv("REAL_FEED_INTERVAL_SECONDS", ""), 900),
            cookie_secure=_env("COOKIE_SECURE", "false").lower() in ("1", "true", "yes"),
            cors_origins=_csv(os.getenv("CORS_ORIGINS", ""))
            or ("http://localhost:5173", "http://127.0.0.1:5173"),
            max_resume_bytes=_int(os.getenv("MAX_RESUME_BYTES", ""), 5 * 1024 * 1024),
        )
