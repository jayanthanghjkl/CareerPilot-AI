"""Seeded demo users for POST /api/session (SRS §9, NFR-01).

The MVP has exactly two demo accounts and no passwords; a second account
exists so ownership checks can be proved (AT-11). Real auth is Phase 1 (§15).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import CandidateProfile, User

DEMO_USERS: tuple[tuple[str, str], ...] = (
    ("demo1@careerpilot.local", "Demo Candidate 1"),
    ("demo2@careerpilot.local", "Demo Candidate 2"),
)

DEMO_EMAILS = frozenset(email for email, _ in DEMO_USERS)


def seed_demo_users(session: Session) -> list[User]:
    users: list[User] = []
    for email, display_name in DEMO_USERS:
        user = session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, display_name=display_name)
            session.add(user)
            session.flush()
        profile = session.scalar(select(CandidateProfile).where(CandidateProfile.user_id == user.id))
        if profile is None:
            session.add(CandidateProfile(user_id=user.id, profile_version=1, confirmed=False))
        users.append(user)
    session.commit()
    return users
