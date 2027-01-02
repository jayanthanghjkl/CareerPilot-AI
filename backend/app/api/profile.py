"""Profile endpoints (SRS §9): upload+extract, read, correct+confirm, delete.

All routes resolve the owner from the server-side session (NFR-01); there
is deliberately no user_id in any path or payload to trust.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import CandidateProfile, User
from app.schemas import (
    ConfirmProfileRequest,
    DeleteProfileResponse,
    FactOut,
    ProfileOut,
    UploadProfileResponse,
)
from app.security import get_current_user
from app.services import matching
from app.services import profile as profile_service

router = APIRouter(tags=["profile"])


def _profile_out(user: User, profile: CandidateProfile, facts) -> ProfileOut:
    return ProfileOut(
        id=profile.id,
        profile_version=profile.profile_version,
        confirmed=profile.confirmed,
        consent_at=user.consent_at,
        facts=[
            FactOut(
                id=fact.id,
                fact_type=fact.fact_type,
                content=fact.content,
                confirmed=fact.confirmed,
                source=fact.source,
            )
            for fact in facts
        ],
    )


@router.get("", response_model=ProfileOut)
def read_profile(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> ProfileOut:
    profile = profile_service.get_or_create_profile(db, user)
    db.commit()  # persist the defensive create, if any
    return _profile_out(user, profile, profile_service.list_facts(db, profile))


@router.post("/upload", response_model=UploadProfileResponse)
async def upload_resume(
    request: Request,
    file: UploadFile = File(...),
    consent: bool = Form(False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> UploadProfileResponse:
    if not consent:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Consent is required before uploading a resume (FR-01)",
        )
    settings = request.app.state.settings
    # Read at most limit+1 bytes so an oversized upload fails fast.
    data = await file.read(settings.max_resume_bytes + 1)
    try:
        profile, facts = profile_service.apply_upload(
            db,
            settings,
            user,
            filename=file.filename or "resume.pdf",
            data=data,
            provider=request.app.state.llm_provider,
        )
    except profile_service.FileTooLargeError as exc:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, str(exc)) from exc
    except profile_service.InvalidPdfError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except (
        profile_service.NoExtractableTextError,
        profile_service.NoFactsExtractedError,
    ) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    except profile_service.ProviderExtractionError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc

    out = _profile_out(user, profile, facts)
    return UploadProfileResponse(
        **out.model_dump(), extracted_count=len(facts), filename=file.filename or "resume.pdf"
    )


@router.put("/confirm", response_model=ProfileOut)
def confirm_profile(
    payload: ConfirmProfileRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ProfileOut:
    try:
        profile, facts = profile_service.confirm_profile(db, user, payload)
        if profile.confirmed:
            # FR-07: rematch stored jobs against the newly confirmed profile.
            matching.match_all_jobs_for_user(db, user, request.app.state.llm_provider)
    except profile_service.FactNotFoundError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except profile_service.ConfirmationError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return _profile_out(user, profile, facts)


@router.delete("", response_model=DeleteProfileResponse)
def delete_profile(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DeleteProfileResponse:
    deleted_files = profile_service.delete_profile_data(db, request.app.state.settings, user)
    return DeleteProfileResponse(ok=True, deleted_files=deleted_files)
