"""API routers. Skeleton implements health + session; profile/jobs/
matches/resumes routers land per the §10 hour plan without changing
this aggregation pattern."""

from fastapi import APIRouter

from app.api import health, profile, session

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(session.router, prefix="/session")
api_router.include_router(profile.router, prefix="/profile")
