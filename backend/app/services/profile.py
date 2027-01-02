"""Candidate profile service: upload/extract (FR-01/02), correct+confirm
(FR-03), delete (FR-16).

Rules enforced here, server-side:
- Consent is recorded on the user before any extraction (FR-01).
- Uploaded bytes are size-checked and magic-byte-checked; the PDF must
  yield extractable text (scanned-image PDFs are unsupported, §3).
- Extracted facts always start **unconfirmed** (FR-02).
- Profile version bumps once per confirm-save that *changes* something
  after the profile was already confirmed (FR-03). No-op saves don't bump.
- Resume text is never logged (NFR-04) — counts only.
- Every fact lookup is scoped to the caller's own profile (NFR-01);
  referencing another user's fact id looks like "not found".
"""

from __future__ import annotations

import io
import logging

import pdfplumber
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.llm.base import LLMProvider
from app.models import CandidateFact, CandidateProfile, ResumeDraft, User, utcnow
from app.schemas import ConfirmProfileRequest
from app.services.staleness import mark_drafts_stale_for_profile
from app.storage import private_path_for

log = logging.getLogger("careerpilot.profile")


class FileTooLargeError(ValueError):
    pass


class InvalidPdfError(ValueError):
    pass


class NoExtractableTextError(ValueError):
    pass


class NoFactsExtractedError(ValueError):
    pass


class ProviderExtractionError(RuntimeError):
    pass


class FactNotFoundError(LookupError):
    pass


class ConfirmationError(ValueError):
    pass


def get_or_create_profile(session: Session, user: User) -> CandidateProfile:
    profile = session.scalar(
        select(CandidateProfile).where(CandidateProfile.user_id == user.id)
    )
    if profile is None:
        profile = CandidateProfile(user_id=user.id, profile_version=1, confirmed=False)
        session.add(profile)
        session.flush()
    return profile


def list_facts(session: Session, profile: CandidateProfile) -> list[CandidateFact]:
    return list(
        session.scalars(
            select(CandidateFact)
            .where(CandidateFact.profile_id == profile.id)
            .order_by(CandidateFact.id)
        ).all()
    )


def extract_pdf_text(data: bytes) -> str:
    """Text-based PDFs only (SRS §3). Scanned images yield no text."""
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        pages = [page.extract_text() or "" for page in pdf.pages]
    return "\n".join(pages).strip()


def extract_facts_with_retry(provider: LLMProvider, text: str):
    """Invalid/failed LLM output is retried once, then surfaced (NFR-05)."""
    last_error: Exception | None = None
    for _attempt in range(2):
        try:
            return provider.extract_facts(text)
        except Exception as exc:  # noqa: BLE001  # provider boundary — retry then fail loudly
            last_error = exc
    raise ProviderExtractionError(f"Fact extraction failed after retry: {last_error}")


def _clear_user_files(settings: Settings, user_id: int) -> int:
    directory = settings.private_dir / str(user_id)
    if not directory.exists():
        return 0
    removed = 0
    for path in directory.iterdir():
        if path.is_file():
            path.unlink()
            removed += 1
    return removed


def apply_upload(
    session: Session,
    settings: Settings,
    user: User,
    *,
    filename: str,
    data: bytes,
    provider: LLMProvider,
) -> tuple[CandidateProfile, list[CandidateFact]]:
    """Validate + extract + replace facts (all unconfirmed) + store privately."""
    if len(data) > settings.max_resume_bytes:
        raise FileTooLargeError(
            f"Resume exceeds the {settings.max_resume_bytes}-byte limit"
        )
    if not data.startswith(b"%PDF-"):
        raise InvalidPdfError("Uploaded file is not a PDF")

    try:
        text = extract_pdf_text(data)
    except Exception as exc:
        raise InvalidPdfError("Could not read this PDF") from exc
    if not text:
        raise NoExtractableTextError(
            "No extractable text found — scanned-image PDFs are not supported"
        )

    extracted = extract_facts_with_retry(provider, text)
    fact_inputs = [f for f in extracted.facts if f.content.strip()]
    if not fact_inputs:
        raise NoFactsExtractedError(
            "No facts could be extracted from this resume — "
            "try a text-based PDF with clearly headed sections"
        )

    profile = get_or_create_profile(session, user)
    was_confirmed = profile.confirmed

    # Replace the stored resume privately, then replace facts atomically.
    _clear_user_files(settings, user.id)
    stored_path = private_path_for(settings, user.id, filename or "resume.pdf")
    stored_path.write_bytes(data)

    session.execute(delete(CandidateFact).where(CandidateFact.profile_id == profile.id))
    session.flush()
    for fact in fact_inputs:
        session.add(
            CandidateFact(
                profile_id=profile.id,
                fact_type=fact.fact_type,
                content=fact.content.strip(),
                confirmed=False,  # FR-02: always start unconfirmed
                source="resume_upload",
            )
        )
    profile.confirmed = False
    if was_confirmed:
        profile.profile_version += 1
        mark_drafts_stale_for_profile(session, user.id)  # FR-15
    if user.consent_at is None:
        user.consent_at = utcnow()
    session.commit()

    log.info("profile upload user_id=%s facts_extracted=%d bytes=%d", user.id, len(fact_inputs), len(data))
    return profile, list_facts(session, profile)


def confirm_profile(
    session: Session, user: User, payload: ConfirmProfileRequest
) -> tuple[CandidateProfile, list[CandidateFact]]:
    """Apply corrections/deletions/creations, then confirm (one transaction)."""
    profile = get_or_create_profile(session, user)
    was_confirmed = profile.confirmed
    facts = list_facts(session, profile)
    by_id = {fact.id: fact for fact in facts}

    referenced = {f.id for f in payload.facts if f.id is not None} | set(payload.deleted_fact_ids)
    if not referenced.issubset(by_id):
        raise FactNotFoundError("One or more facts do not belong to this profile")

    changed = False

    for fact_id in payload.deleted_fact_ids:
        session.delete(by_id[fact_id])
        changed = True
    session.flush()

    for item in payload.facts:
        if item.id is None:
            session.add(
                CandidateFact(
                    profile_id=profile.id,
                    fact_type=item.fact_type,
                    content=item.content,
                    confirmed=item.confirmed,
                    source="manual",
                )
            )
            changed = True
            continue
        fact = by_id[item.id]
        if (
            fact.fact_type != item.fact_type
            or fact.content != item.content
            or fact.confirmed != item.confirmed
        ):
            fact.fact_type = item.fact_type
            fact.content = item.content
            fact.confirmed = item.confirmed
            changed = True
    session.flush()

    remaining = list_facts(session, profile)
    if payload.confirmed:
        if not remaining:
            raise ConfirmationError("Cannot confirm a profile with no facts")
        if not all(fact.confirmed for fact in remaining):
            raise ConfirmationError("All facts must be confirmed before the profile is confirmed")
    profile.confirmed = bool(payload.confirmed and remaining and all(f.confirmed for f in remaining))

    if was_confirmed and changed:
        profile.profile_version += 1
        mark_drafts_stale_for_profile(session, user.id)  # FR-15
    profile.updated_at = utcnow()
    session.commit()
    return profile, list_facts(session, profile)


def delete_profile_data(session: Session, settings: Settings, user: User) -> int:
    """Delete profile, facts, matches/drafts/approvals for this user + files (FR-16)."""
    from app.models import Approval, JobMatch, ResumeClaim

    draft_ids = session.scalars(
        select(ResumeDraft.id).where(ResumeDraft.user_id == user.id)
    ).all()
    if draft_ids:
        session.execute(delete(ResumeClaim).where(ResumeClaim.draft_id.in_(draft_ids)))
        session.execute(delete(Approval).where(Approval.draft_id.in_(draft_ids)))
    session.execute(delete(ResumeDraft).where(ResumeDraft.user_id == user.id))
    session.execute(delete(JobMatch).where(JobMatch.user_id == user.id))

    profile = session.scalar(
        select(CandidateProfile).where(CandidateProfile.user_id == user.id)
    )
    if profile is not None:
        session.execute(delete(CandidateFact).where(CandidateFact.profile_id == profile.id))
        session.delete(profile)
    session.commit()

    deleted_files = _clear_user_files(settings, user.id)
    log.info("profile deleted user_id=%s files=%d", user.id, deleted_files)
    return deleted_files
