"""Job import with deduplication (FR-06, SRS §8) and change handling (FR-15).

Order: unique (source, source_job_id), then canonical application URL.
A re-seen job keeps its first row unless its content hash changed — then
the row is updated, its drafts go STALE, and its matches are dropped so
they are recomputed (the poller rematches right after import).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Job
from app.services.matching import delete_matches_for_job
from app.services.staleness import mark_drafts_stale_for_job

_FIELDS = (
    "title", "company", "location", "description", "application_url",
    "canonical_url", "required_skills", "preferred_skills", "experience",
    "content_hash",
)


def import_normalised_job(session: Session, normalised: dict) -> tuple[Job, bool, bool]:
    """Returns (job, created, changed). Commits its own transaction."""
    existing = session.scalar(
        select(Job).where(
            Job.source == normalised["source"],
            Job.source_job_id == normalised["source_job_id"],
        )
    )
    if existing is None and normalised.get("canonical_url"):
        existing = session.scalar(
            select(Job).where(Job.canonical_url == normalised["canonical_url"])
        )
    if existing is not None:
        if existing.source != normalised["source"]:
            return existing, False, False  # canonical-URL duplicate from another source
        changed = any(getattr(existing, f) != normalised.get(f) for f in _FIELDS)
        if not changed:
            return existing, False, False
        for field_name in _FIELDS:
            setattr(existing, field_name, normalised.get(field_name))
        mark_drafts_stale_for_job(session, existing.id)
        delete_matches_for_job(session, existing.id)
        session.commit()
        session.refresh(existing)
        return existing, False, True

    job = Job(**normalised)
    session.add(job)
    session.commit()
    session.refresh(job)
    return job, True, False
