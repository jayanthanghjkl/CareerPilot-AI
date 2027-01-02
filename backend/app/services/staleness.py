"""Draft staleness (FR-15, SRS §7.3).

"Any unrejected draft" goes STALE when the profile or the job changes.
FINALIZED drafts are immutable approved files and REJECTED drafts are
terminal decisions, so neither is rewritten; FAILED is a terminal error
state. Callers own the surrounding transaction (flush only here).
"""

from __future__ import annotations

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import DraftStatus, ResumeDraft

_STALEABLE = (
    DraftStatus.GENERATING.value,
    DraftStatus.WAITING_APPROVAL.value,
    DraftStatus.VALIDATION_FAILED.value,
)


def mark_drafts_stale_for_profile(session: Session, user_id: int) -> int:
    result = session.execute(
        update(ResumeDraft)
        .where(ResumeDraft.user_id == user_id, ResumeDraft.status.in_(_STALEABLE))
        .values(status=DraftStatus.STALE.value)
    )
    return int(result.rowcount or 0)


def mark_drafts_stale_for_job(session: Session, job_id: int) -> int:
    result = session.execute(
        update(ResumeDraft)
        .where(ResumeDraft.job_id == job_id, ResumeDraft.status.in_(_STALEABLE))
        .values(status=DraftStatus.STALE.value)
    )
    return int(result.rowcount or 0)
