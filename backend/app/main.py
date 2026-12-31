"""CareerPilot AI backend — FastAPI app factory.

Run (from backend/):  uvicorn app.main:app --host 0.0.0.0 --port 8000
Architecture (SRS §7): React UI <-> FastAPI <-> DB, with poller importing
jobs from the mock careers app and Greenhouse into SQLite.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.config import Settings
from app.db import init_db, make_engine, make_session_factory
from app.llm import get_llm_provider
from app.llm.base import LLMProvider
from app.seed import seed_demo_users


def create_app(settings: Settings | None = None, llm_provider: LLMProvider | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.private_dir.mkdir(parents=True, exist_ok=True)
    if settings.database_url.startswith("sqlite:///"):
        db_path = settings.database_url.removeprefix("sqlite:///")
        if db_path and db_path != ":memory:":
            from pathlib import Path

            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    engine = make_engine(settings.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)

    session = session_factory()
    try:
        seed_demo_users(session)
    finally:
        session.close()

    app = FastAPI(title="CareerPilot AI", version="0.1.0")
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.llm_provider = llm_provider or get_llm_provider(settings)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router, prefix="/api")

    @app.get("/", tags=["root"])
    def root() -> dict:
        return {
            "service": "careerpilot-api",
            "docs": "/docs",
            "health": "/api/health",
            "llm_provider": app.state.llm_provider.name,
        }

    return app


app = create_app()
