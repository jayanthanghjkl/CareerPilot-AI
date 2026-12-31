"""Job import with deduplication (FR-06, SRS §8).

Order: unique (source, source_job_id), then canonical application URL.
A re-seen job keeps its first row; content changes are Hour-2 work
(update + hash compare + staleness, FR-15).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Job


def import_normalised_job(session: Session, normalised: dict) -> tuple[Job, bool]:
    """Insert unless duplicate. Returns (job, created)."""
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
        return existing, False

    job = Job(**normalised)
    session.add(job)
    session.commit()
    session.refresh(job)
    return job, True
