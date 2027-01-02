"""CareerPilot AI backend — FastAPI app factory.

Run (from backend/):  uvicorn app.main:app --host 0.0.0.0 --port 8000
Architecture (SRS §7): React UI <-> FastAPI <-> DB, with poller importing
jobs from the mock careers app and Greenhouse into SQLite.

With POLLER_ENABLED=true the background poller runs for the app's
lifetime (mock careers every ~15s, real feed ~15min — FR-04/FR-05).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_router
from app.config import Settings
from app.db import init_db, make_engine, make_session_factory
from app.llm import get_llm_provider
from app.llm.base import LLMProvider
from app.poller import run_poller
from app.seed import seed_demo_users

log = logging.getLogger("careerpilot.main")


def create_app(settings: Settings | None = None, llm_provider: LLMProvider | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    provider = llm_provider or get_llm_provider(settings)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.private_dir.mkdir(parents=True, exist_ok=True)
    if settings.database_url.startswith("sqlite:///"):
        db_path = settings.database_url.removeprefix("sqlite:///")
        if db_path and db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    engine = make_engine(settings.database_url)
    init_db(engine)
    session_factory = make_session_factory(engine)

    session = session_factory()
    try:
        seed_demo_users(session)
    finally:
        session.close()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        poller_task: asyncio.Task[None] | None = None
        if settings.poller_enabled:
            poller_task = asyncio.create_task(
                run_poller(session_factory, settings, provider=provider),
                name="careerpilot-poller",
            )
            app.state.poller_task = poller_task
            log.info("background poller started (mock every %ss)", settings.poll_interval_seconds)
        try:
            yield
        finally:
            if poller_task is not None:
                poller_task.cancel()
                try:
                    await poller_task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(title="CareerPilot AI", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.llm_provider = provider
    app.state.poller_task = None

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
            "poller_enabled": settings.poller_enabled,
        }

    return app


app = create_app()
