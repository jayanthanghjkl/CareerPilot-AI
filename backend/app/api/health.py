"""GET /api/health — liveness + the configured skeleton facts."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.schemas import HealthResponse
from app.seed import DEMO_EMAILS

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health(request: Request, db: Session = Depends(get_db)) -> HealthResponse:
    demo_count = db.scalar(
        select(func.count(User.id)).where(User.email.in_(DEMO_EMAILS))
    )
    return HealthResponse(
        status="ok",
        service="careerpilot-api",
        environment=request.app.state.settings.environment,
        llm_provider=request.app.state.llm_provider.name,
        database="ok",
        demo_users=int(demo_count or 0),
    )
