"""POST /api/session — sign in as a seeded demo user (SRS §9).

No passwords in the MVP: only the two seeded demo emails may sign in,
which is exactly what the AT-11 ownership proof needs. Real auth is
Phase 1 (§15). The session token goes in an HttpOnly cookie.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import CandidateProfile, User
from app.schemas import CreateSessionRequest, DemoUserOut, OkResponse, SessionResponse, UserOut
from app.security import create_session, delete_session, get_current_user
from app.seed import DEMO_EMAILS

router = APIRouter(tags=["session"])


def _session_response(db: Session, user: User) -> SessionResponse:
    profile = db.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
    return SessionResponse(
        user=UserOut(id=user.id, email=user.email, display_name=user.display_name),
        profile_version=profile.profile_version if profile else 1,
        confirmed=profile.confirmed if profile else False,
    )


@router.get("/demo-users", response_model=list[DemoUserOut])
def list_demo_users(db: Session = Depends(get_db)) -> list[DemoUserOut]:
    users = db.scalars(select(User).where(User.email.in_(DEMO_EMAILS)).order_by(User.email)).all()
    return [DemoUserOut(email=u.email, display_name=u.display_name) for u in users]


@router.post("", response_model=SessionResponse)
def sign_in(
    payload: CreateSessionRequest,
    response: Response,
    request: Request,
    db: Session = Depends(get_db),
) -> SessionResponse:
    if payload.email not in DEMO_EMAILS:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Only seeded demo users can sign in during the hackathon MVP",
        )
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None:  # seed runs at startup; defence in depth
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Demo user not seeded")

    token = create_session(db, user)
    settings = request.app.state.settings
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
        max_age=settings.session_ttl_days * 24 * 3600,
    )
    return _session_response(db, user)


@router.get("/me", response_model=SessionResponse)
def me(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> SessionResponse:
    return _session_response(db, user)


@router.post("/logout", response_model=OkResponse)
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> OkResponse:
    settings = request.app.state.settings
    token = request.cookies.get(settings.cookie_name)
    if token:
        delete_session(db, token)
    response.delete_cookie(key=settings.cookie_name, path="/")
    return OkResponse()
