"""`.env` loading for Settings.from_env (the copied .env.example must work)."""

from __future__ import annotations

from app.config import ROOT_DIR, Settings, _load_dotenv_file

_ENV_KEYS = [
    "APP_ENV", "DATABASE_URL", "DATA_DIR", "LLM_PROVIDER", "LLM_API_KEY",
    "LLM_MODEL", "MOCK_CAREERS_URL", "GREENHOUSE_BOARDS", "GREENHOUSE_BASE_URL",
    "POLLER_ENABLED", "POLL_INTERVAL_SECONDS", "REAL_FEED_INTERVAL_SECONDS",
    "COOKIE_SECURE", "CORS_ORIGINS", "MAX_RESUME_BYTES", "ENV_FILE",
]


def _clear_env(monkeypatch):
    for key in _ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def test_load_dotenv_file_parses_and_never_overrides_real_env(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment line\n"
        "CP_TEST_PLAIN=hello\n"
        "export CP_TEST_EXPORTED=world\n"
        'CP_TEST_QUOTED="with # hash inside"\n'
        "CP_TEST_INLINE=value # trailing comment\n"
        "CP_TEST_BLANK=\n"
        "not a valid line\n"
        "1BAD=nope\n",
        encoding="utf-8",
    )
    for key in ["CP_TEST_PLAIN", "CP_TEST_EXPORTED", "CP_TEST_QUOTED", "CP_TEST_INLINE", "CP_TEST_BLANK"]:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CP_TEST_PLAIN", "real-env-wins")

    _load_dotenv_file(env_file)

    import os

    assert os.environ["CP_TEST_PLAIN"] == "real-env-wins"
    assert os.environ["CP_TEST_EXPORTED"] == "world"
    assert os.environ["CP_TEST_QUOTED"] == "with # hash inside"
    assert os.environ["CP_TEST_INLINE"] == "value"
    assert os.environ["CP_TEST_BLANK"] == ""


def test_from_env_reads_env_file_and_blank_means_default(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    env_file = tmp_path / "my.env"
    env_file.write_text(
        "LLM_PROVIDER=Mock\n"
        "POLLER_ENABLED=true\n"
        "DATABASE_URL=\n"
        "DATA_DIR=\n"
        "MOCK_CAREERS_URL=\n"
        "GREENHOUSE_BOARDS=acme, globex # boards\n"
        "POLL_INTERVAL_SECONDS=not-a-number\n"
        "MAX_RESUME_BYTES=1024\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ENV_FILE", str(env_file))

    settings = Settings.from_env()

    assert settings.llm_provider == "mock"
    assert settings.poller_enabled is True
    # blank values in .env.example must fall back to working defaults
    assert settings.database_url == f"sqlite:///{ROOT_DIR / 'data' / 'careerpilot.db'}"
    assert str(settings.data_dir).endswith("data")
    assert settings.mock_careers_url == "http://127.0.0.1:8001"
    assert settings.greenhouse_boards == ("acme", "globex")
    assert settings.poll_interval_seconds == 15
    assert settings.max_resume_bytes == 1024


def test_real_env_wins_over_env_file(tmp_path, monkeypatch):
    _clear_env(monkeypatch)
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_PROVIDER=mock\nPOLLER_ENABLED=false\n", encoding="utf-8")
    monkeypatch.setenv("ENV_FILE", str(env_file))
    monkeypatch.setenv("LLM_PROVIDER", "OpenAI")
    monkeypatch.setenv("POLLER_ENABLED", "true")

    settings = Settings.from_env()
    assert settings.llm_provider == "openai"
    assert settings.poller_enabled is True
