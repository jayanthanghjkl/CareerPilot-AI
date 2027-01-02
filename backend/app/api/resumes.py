"""Resume draft endpoints (SRS §9): detail, edit+revalidate a claim,
approve (with the shown pdf_hash), reject, and the owner-only locked
download. Every route is scoped to the calling user — another user's
draft id is a 404 (NFR-01 / AT-11).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import (
    CandidateFact,
    Job,
    JobMatch,
    ResumeClaim,
    ResumeDraft,
    User,
)
from app.schemas import (
    ApproveRequest,
    ClaimOut,
    EditClaimRequest,
    FactOut,
    ResumeDetailOut,
)
from app.security import get_current_user
from app.services import resumes as resume_service
from app.services.profile import get_or_create_profile, list_facts

router = APIRouter(tags=["resumes"])


def _fact_out(fact: CandidateFact) -> FactOut:
    return FactOut(
        id=fact.id,
        fact_type=fact.fact_type,
        content=fact.content,
        confirmed=fact.confirmed,
        source=fact.source,
    )


def detail_out(session: Session, user: User, draft: ResumeDraft) -> ResumeDetailOut:
    job = session.get(Job, draft.job_id)
    profile = get_or_create_profile(session, user)
    session.flush()
    all_facts = list_facts(session, profile)
    facts_by_id = {f.id: f for f in all_facts}
    confirmed_facts = [f for f in all_facts if f.confirmed]

    claims = session.scalars(
        select(ResumeClaim).where(ResumeClaim.draft_id == draft.id).order_by(ResumeClaim.id)
    ).all()
    match = session.scalar(
        select(JobMatch).where(
            JobMatch.user_id == user.id,
            JobMatch.job_id == draft.job_id,
            JobMatch.profile_version == draft.profile_version,
        )
    )
    sections = resume_service.build_sections(session, user, profile, draft)

    return ResumeDetailOut(
        id=draft.id,
        user_id=draft.user_id,
        job_id=draft.job_id,
        profile_version=draft.profile_version,
        job_content_hash=draft.job_content_hash,
        pdf_hash=draft.pdf_hash,
        status=draft.status,
        created_at=draft.created_at,
        updated_at=draft.updated_at,
        job_title=job.title if job else "",
        job_company=job.company if job else "",
        eligibility=match.eligibility if match else None,
        text_preview=resume_service.resume_text_preview(sections),
        claims=[
            ClaimOut(
                id=claim.id,
                claim_text=claim.claim_text,
                source_fact_ids=list(claim.source_fact_ids or []),
                validation_status=claim.validation_status,
                reason=claim.reason,
                cited_facts=[
                    _fact_out(facts_by_id[fid])
                    for fid in (claim.source_fact_ids or [])
                    if fid in facts_by_id
                ],
            )
            for claim in claims
        ],
        available_facts=[_fact_out(f) for f in confirmed_facts],
    )


def _get_draft_or_404(session: Session, user: User, draft_id: int) -> ResumeDraft:
    try:
        return resume_service.get_owned_draft(session, user, draft_id)
    except resume_service.DraftNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("", response_model=list[ResumeDetailOut])
def list_resumes(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[ResumeDetailOut]:
    drafts = db.scalars(
        select(ResumeDraft)
        .where(ResumeDraft.user_id == user.id)
        .order_by(ResumeDraft.updated_at.desc(), ResumeDraft.id.desc())
    ).all()
    return [detail_out(db, user, d) for d in drafts]


@router.get("/{draft_id}", response_model=ResumeDetailOut)
def get_resume(
    draft_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ResumeDetailOut:
    return detail_out(db, user, _get_draft_or_404(db, user, draft_id))


@router.patch("/{draft_id}/claims/{claim_id}", response_model=ResumeDetailOut)
def edit_claim(
    draft_id: int,
    claim_id: int,
    payload: EditClaimRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ResumeDetailOut:
    try:
        draft = resume_service.edit_and_revalidate_claim(
            db,
            request.app.state.settings,
            user,
            draft_id,
            claim_id,
            claim_text=payload.claim_text,
            source_fact_ids=payload.source_fact_ids,
            provider=request.app.state.llm_provider,
        )
    except resume_service.ClaimNotFoundError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except resume_service.DraftNotFoundError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except resume_service.StaleDraftError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except resume_service.DraftLockedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return detail_out(db, user, draft)


@router.post("/{draft_id}/approve", response_model=ResumeDetailOut)
def approve_resume(
    draft_id: int,
    payload: ApproveRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ResumeDetailOut:
    try:
        draft = resume_service.approve_draft(db, user, draft_id, pdf_hash=payload.pdf_hash)
    except resume_service.DraftNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except resume_service.StaleDraftError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except resume_service.PdfHashMismatchError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except resume_service.DraftLockedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return detail_out(db, user, draft)


@router.post("/{draft_id}/reject", response_model=ResumeDetailOut)
def reject_resume(
    draft_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ResumeDetailOut:
    try:
        draft = resume_service.reject_draft(db, user, draft_id)
    except resume_service.DraftNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except resume_service.DraftLockedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return detail_out(db, user, draft)


@router.get("/{draft_id}/download")
def download_resume(
    draft_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FileResponse:
    try:
        path, filename = resume_service.downloadable_pdf(db, user, draft_id)
    except resume_service.DraftNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except resume_service.PdfHashMismatchError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except resume_service.DraftLockedError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    return FileResponse(path, media_type="application/pdf", filename=filename)
