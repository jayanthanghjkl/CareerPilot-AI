"""Demo session handling + the current-user dependency.

Every private request resolves the user on the server and checks
ownership there (NFR-01) — the frontend id alone is never trusted.
Tokens are stored hashed; the raw token lives only in the HttpOnly cookie.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, timedelta

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_db
from app.models import Session as DbSession
from app.models import User, utcnow


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(session: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    session.add(DbSession(token_hash=hash_token(token), user_id=user.id))
    session.commit()
    return token


def delete_session(session: Session, token: str) -> None:
    row = session.scalar(select(DbSession).where(DbSession.token_hash == hash_token(token)))
    if row is not None:
        session.delete(row)
        session.commit()


def _request_token(request: Request) -> str | None:
    settings: Settings = request.app.state.settings
    cookie = request.cookies.get(settings.cookie_name)
    if cookie:
        return cookie
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return request.headers.get("X-Session-Token") or None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = _request_token(request)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    row = db.scalar(select(DbSession).where(DbSession.token_hash == hash_token(token)))
    if row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session invalid or expired")
    settings: Settings = request.app.state.settings
    age_limit = utcnow() - timedelta(days=settings.session_ttl_days)
    created = row.created_at
    if created is not None and created.tzinfo is None:
        # SQLite returns naive datetimes; compare naive-to-naive.

        created = created.replace(tzinfo=UTC)
    if created is not None and created < age_limit:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session expired")
    user = db.get(User, row.user_id)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session invalid")
    return user
