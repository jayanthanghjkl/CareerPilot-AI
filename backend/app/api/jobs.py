"""Jobs & matches endpoints (SRS §9): list/view jobs, list matches,
generate a draft from a match. Job listings are public data, but every
route still requires a signed-in demo session and matches are always
scoped to the caller (NFR-01). The application URL stays visible to
everyone — approval only ever locks the resume PDF.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Job, JobMatch, ResumeDraft, User
from app.poller import poll_once
from app.schemas import DraftSummaryOut, JobOut, MatchOut, PollSummaryOut, RefreshJobsResponse
from app.security import get_current_user
from app.services import matching
from app.services import resumes as resume_service
from app.services.profile import get_or_create_profile

log = logging.getLogger("careerpilot.jobs")

router = APIRouter(tags=["jobs"])


def job_out(job: Job) -> JobOut:
    return JobOut(
        id=job.id,
        source=job.source,
        source_job_id=job.source_job_id,
        title=job.title,
        company=job.company,
        location=job.location,
        description=job.description,
        application_url=job.application_url,
        is_mock=job.source == "mock_careers",
        required_skills=list(job.required_skills or []),
        preferred_skills=list(job.preferred_skills or []),
        experience=job.experience,
        discovered_at=job.discovered_at,
    )


def match_out(session: Session, user: User, match: JobMatch) -> MatchOut:
    job = session.get(Job, match.job_id)
    latest = session.scalars(
        select(ResumeDraft)
        .where(ResumeDraft.user_id == user.id, ResumeDraft.job_id == match.job_id)
        .order_by(ResumeDraft.id.desc())
    ).first()
    return MatchOut(
        id=match.id,
        job_id=match.job_id,
        profile_version=match.profile_version,
        matched=list(match.matched or []),
        missing=list(match.missing or []),
        uncertain=list(match.uncertain or []),
        eligibility=match.eligibility,
        explanation=match.explanation,
        job=job_out(job) if job else JobOut(id=match.job_id, source="", source_job_id="", title="(job removed)", company="", location="", description="", application_url="", is_mock=False),
        latest_draft=(
            DraftSummaryOut(id=latest.id, status=latest.status) if latest else None
        ),
    )


def _ensure_matches(request: Request, db: Session, user: User) -> list[JobMatch]:
    get_or_create_profile(db, user)
    db.commit()
    return matching.match_all_jobs_for_user(db, user, request.app.state.llm_provider)


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[JobOut]:
    matches = _ensure_matches(request, db, user)
    jobs_by_id = {m.job_id: db.get(Job, m.job_id) for m in matches}
    return [job_out(jobs_by_id[m.job_id]) for m in matches if jobs_by_id[m.job_id] is not None]


@router.get("/jobs/{job_id}", response_model=MatchOut)
def view_job(
    job_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MatchOut:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    match = matching.match_job_for_user(db, user, job, request.app.state.llm_provider)
    return match_out(db, user, match)


@router.get("/matches", response_model=list[MatchOut])
def list_matches(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[MatchOut]:
    return [match_out(db, user, m) for m in _ensure_matches(request, db, user)]


@router.post("/jobs/refresh", response_model=RefreshJobsResponse)
async def refresh_jobs(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> RefreshJobsResponse:
    """Trigger one poll cycle now (the background loop does this every
    ~15s when POLLER_ENABLED=true). Returns per-source counts."""
    _ = user  # any signed-in demo user may refresh the shared job pool
    settings = request.app.state.settings
    summaries = await poll_once(
        request.app.state.session_factory,
        settings,
        include_real_feed=True,
        provider=request.app.state.llm_provider,
    )
    return RefreshJobsResponse(
        summaries=[
            PollSummaryOut(
                source=s.source,
                fetched=s.fetched,
                imported=s.imported,
                duplicates=s.duplicates,
                changed=s.changed,
                matched=s.matched,
                errors=s.errors,
            )
            for s in summaries
        ]
    )


@router.post("/matches/{match_id}/generate", status_code=status.HTTP_201_CREATED)
def generate_from_match(
    match_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from app.api.resumes import detail_out

    match = db.scalar(
        select(JobMatch).where(JobMatch.id == match_id, JobMatch.user_id == user.id)
    )
    if match is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Match not found")

    profile = get_or_create_profile(db, user)
    db.commit()
    if match.profile_version != profile.profile_version:
        job = db.get(Job, match.job_id)
        if job is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
        match = matching.match_job_for_user(
            db, user, job, request.app.state.llm_provider, force=True
        )

    try:
        draft = resume_service.generate_resume(
            db,
            request.app.state.settings,
            user,
            match,
            request.app.state.llm_provider,
        )
    except resume_service.ProfileNotConfirmedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except resume_service.DraftNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return detail_out(db, user, draft)
