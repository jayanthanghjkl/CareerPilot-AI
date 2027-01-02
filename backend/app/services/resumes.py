"""Resume drafts: generation (FR-09), validation (FR-10/11), PDF (FR-12),
approval lock (FR-13/14) and staleness (FR-15) — SRS §7.2/§7.3.

Approval is a single transaction: re-check owner, state, profile version,
job hash and the on-disk file hash against what the user was shown, then
conditionally update only a still-WAITING_APPROVAL row. A second approve
of the same unchanged draft returns the existing approval (processed once).
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.llm.base import LLMProvider
from app.models import (
    Approval,
    CandidateProfile,
    DraftStatus,
    Job,
    JobMatch,
    ResumeClaim,
    ResumeDraft,
    User,
    ValidationStatus,
    utcnow,
)
from app.services import matching
from app.services.pdf import build_resume_pdf
from app.services.profile import get_or_create_profile, list_facts
from app.services.provider_calls import ProviderCallError, call_with_retry
from app.services.validation import validate_claim
from app.storage import private_path_for

log = logging.getLogger("careerpilot.resumes")

MIN_SUPPORTED_BULLETS = 2


class ProfileNotConfirmedError(RuntimeError):
    pass


class DraftNotFoundError(LookupError):
    pass


class ClaimNotFoundError(LookupError):
    pass


class DraftLockedError(RuntimeError):
    pass


class StaleDraftError(DraftLockedError):
    pass


class PdfHashMismatchError(DraftLockedError):
    pass


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _file_hash(path: str | None) -> str | None:
    if not path:
        return None
    file_path = Path(path)
    if not file_path.exists():
        return None
    return _sha256(file_path.read_bytes())


def build_sections(
    session: Session,
    user: User,
    profile: CandidateProfile,
    draft: ResumeDraft,
) -> list[tuple[str, list[str]]]:
    """Skills/education from confirmed facts; bullets from supported claims."""
    facts = [f for f in list_facts(session, profile) if f.confirmed]
    claims = session.scalars(
        select(ResumeClaim)
        .where(
            ResumeClaim.draft_id == draft.id,
            ResumeClaim.validation_status == ValidationStatus.SUPPORTED.value,
        )
        .order_by(ResumeClaim.id)
    ).all()
    bullet_texts = [claim.claim_text for claim in claims]

    sections: list[tuple[str, list[str]]] = []
    skills = [f.content for f in facts if f.fact_type == "skill"]
    if skills:
        sections.append(("Skills", [", ".join(skills)]))
    if bullet_texts:
        sections.append(("Experience & Projects", bullet_texts))
    education = [f.content for f in facts if f.fact_type == "education"]
    if education:
        sections.append(("Education", education))
    achievements = [
        f.content for f in facts
        if f.fact_type == "achievement" and f.content not in bullet_texts
    ]
    if achievements:
        sections.append(("Achievements", achievements))
    return sections


def resume_text_preview(sections: list[tuple[str, list[str]]]) -> str:
    lines: list[str] = []
    for heading, items in sections:
        lines.append(heading.upper())
        lines.extend(f"- {item}" for item in items)
        lines.append("")
    return "\n".join(lines).strip()


def _store_pdf(
    session: Session,
    settings: Settings,
    user: User,
    draft: ResumeDraft,
    job: Job,
    profile: CandidateProfile,
    data: bytes,
) -> None:
    old_path = draft.pdf_path
    stored = private_path_for(settings, user.id, f"resume-{job.id}-v{profile.profile_version}.pdf")
    stored.write_bytes(data)
    draft.pdf_path = str(stored)
    draft.pdf_hash = _sha256(data)
    if old_path and old_path != draft.pdf_path:
        try:
            Path(old_path).unlink(missing_ok=True)
        except OSError:
            pass


def _rebuild_pdf(
    session: Session,
    settings: Settings,
    user: User,
    draft: ResumeDraft,
    job: Job,
    profile: CandidateProfile,
) -> None:
    """(Re)build the PDF from supported claims; update status accordingly."""
    supported_count = len(
        session.scalars(
            select(ResumeClaim.id).where(
                ResumeClaim.draft_id == draft.id,
                ResumeClaim.validation_status == ValidationStatus.SUPPORTED.value,
            )
        ).all()
    )
    if supported_count < MIN_SUPPORTED_BULLETS:
        draft.status = DraftStatus.VALIDATION_FAILED.value
        draft.pdf_hash = None
        draft.pdf_path = None
        return

    sections = build_sections(session, user, profile, draft)
    data = build_resume_pdf(
        display_name=user.display_name or "Candidate",
        target=f"{job.title} — {job.company}".strip(" —"),
        sections=sections,
        footer_note=(
            f"Generated from confirmed profile v{profile.profile_version} · "
            f"job content hash {_short(draft.job_content_hash)}"
        ),
    )
    _store_pdf(session, settings, user, draft, job, profile, data)
    draft.status = DraftStatus.WAITING_APPROVAL.value


def _short(value: str | None) -> str:
    return (value or "")[:12]


def get_owned_draft(session: Session, user: User, draft_id: int) -> ResumeDraft:
    draft = session.scalar(
        select(ResumeDraft).where(ResumeDraft.id == draft_id, ResumeDraft.user_id == user.id)
    )
    if draft is None:
        raise DraftNotFoundError("Draft not found")
    return draft


def generate_resume(
    session: Session,
    settings: Settings,
    user: User,
    match: JobMatch,
    provider: LLMProvider,
) -> ResumeDraft:
    profile = get_or_create_profile(session, user)
    session.flush()
    if not profile.confirmed:
        raise ProfileNotConfirmedError("Confirm your profile facts before generating a resume")

    job = session.get(Job, match.job_id)
    if job is None:
        raise DraftNotFoundError("Job not found")

    # Reuse an existing live/terminal draft for this exact profile+job content.
    existing = session.scalars(
        select(ResumeDraft)
        .where(
            ResumeDraft.user_id == user.id,
            ResumeDraft.job_id == job.id,
            ResumeDraft.profile_version == profile.profile_version,
            ResumeDraft.job_content_hash == job.content_hash,
            ResumeDraft.status.in_(
                (
                    DraftStatus.WAITING_APPROVAL.value,
                    DraftStatus.FINALIZED.value,
                    DraftStatus.REJECTED.value,
                )
            ),
        )
        .order_by(ResumeDraft.id.desc())
    ).first()
    if existing is not None:
        return existing

    draft = ResumeDraft(
        user_id=user.id,
        job_id=job.id,
        profile_version=profile.profile_version,
        job_content_hash=job.content_hash,
        status=DraftStatus.GENERATING.value,
    )
    session.add(draft)
    session.commit()
    session.refresh(draft)

    confirmed_facts = [
        {"id": f.id, "fact_type": f.fact_type, "content": f.content, "confirmed": True}
        for f in list_facts(session, profile)
        if f.confirmed
    ]
    facts_by_id = {f.id: f for f in list_facts(session, profile)}

    try:
        generated = call_with_retry(
            "Resume bullet generation",
            lambda: provider.generate_resume_bullets(
                job_text=matching.job_text(job), confirmed_facts=confirmed_facts
            ),
        )
    except ProviderCallError:
        draft.status = DraftStatus.FAILED.value
        session.commit()
        session.refresh(draft)
        return draft

    for bullet in generated.bullets:
        result = validate_claim(
            claim_text=bullet.claim_text,
            source_fact_ids=list(bullet.source_fact_ids),
            facts_by_id=facts_by_id,
            provider=provider,
        )
        session.add(
            ResumeClaim(
                draft_id=draft.id,
                claim_text=bullet.claim_text,
                source_fact_ids=list(bullet.source_fact_ids),
                validation_status=(
                    ValidationStatus.SUPPORTED.value if result.supported else ValidationStatus.UNSUPPORTED.value
                ),
                reason=None if result.supported else result.reason,
            )
        )
    session.flush()

    try:
        _rebuild_pdf(session, settings, user, draft, job, profile)
    except (ProviderCallError, OSError, ValueError) as exc:
        log.warning("draft pdf build failed draft_id=%s error=%s", draft.id, type(exc).__name__)
        draft.status = DraftStatus.FAILED.value
    draft.updated_at = utcnow()
    session.commit()
    session.refresh(draft)
    log.info(
        "draft generated user_id=%s draft_id=%s status=%s claims=%d",
        user.id, draft.id, draft.status, len(generated.bullets),
    )
    return draft


def edit_and_revalidate_claim(
    session: Session,
    settings: Settings,
    user: User,
    draft_id: int,
    claim_id: int,
    *,
    claim_text: str,
    source_fact_ids: list[int] | None,
    provider: LLMProvider,
) -> ResumeDraft:
    draft = get_owned_draft(session, user, draft_id)
    if draft.status in (DraftStatus.FINALIZED.value, DraftStatus.REJECTED.value, DraftStatus.STALE.value):
        raise DraftLockedError(f"Draft is {draft.status} and can no longer be edited")

    profile = get_or_create_profile(session, user)
    session.flush()
    if draft.profile_version != profile.profile_version:
        draft.status = DraftStatus.STALE.value
        session.commit()
        raise StaleDraftError("Profile changed since this draft was generated; draft is stale")

    claim = session.scalar(
        select(ResumeClaim).where(ResumeClaim.id == claim_id, ResumeClaim.draft_id == draft.id)
    )
    if claim is None:
        raise ClaimNotFoundError("Claim not found on this draft")

    fact_ids = list(source_fact_ids) if source_fact_ids is not None else list(claim.source_fact_ids or [])
    facts_by_id = {f.id: f for f in list_facts(session, profile)}
    if any(fid not in facts_by_id for fid in fact_ids):
        raise ClaimNotFoundError("One or more cited facts do not belong to this profile")

    result = validate_claim(
        claim_text=claim_text,
        source_fact_ids=fact_ids,
        facts_by_id=facts_by_id,
        provider=provider,
    )
    claim.claim_text = claim_text
    claim.source_fact_ids = fact_ids
    claim.validation_status = (
        ValidationStatus.SUPPORTED.value if result.supported else ValidationStatus.UNSUPPORTED.value
    )
    claim.reason = None if result.supported else result.reason
    claim.updated_at = utcnow()
    session.flush()

    job = session.get(Job, draft.job_id)
    if job is None:
        raise DraftNotFoundError("Job not found")
    try:
        _rebuild_pdf(session, settings, user, draft, job, profile)
    except (OSError, ValueError):
        draft.status = DraftStatus.FAILED.value
    draft.updated_at = utcnow()
    session.commit()
    session.refresh(draft)
    return draft


def _check_not_stale(session: Session, user: User, draft: ResumeDraft) -> None:
    profile = get_or_create_profile(session, user)
    session.flush()
    job = session.get(Job, draft.job_id)
    if draft.profile_version != profile.profile_version or job is None or draft.job_content_hash != job.content_hash:
        if draft.status == DraftStatus.WAITING_APPROVAL.value:
            draft.status = DraftStatus.STALE.value
            session.commit()
        raise StaleDraftError("Profile or job changed since this draft was generated; approval refused as stale")


def approve_draft(session: Session, user: User, draft_id: int, *, pdf_hash: str) -> ResumeDraft:
    draft = get_owned_draft(session, user, draft_id)

    # Idempotent second approve of the same unchanged file (AT-10).
    if draft.status == DraftStatus.FINALIZED.value:
        approval = session.scalar(select(Approval).where(Approval.draft_id == draft.id))
        if approval is not None and approval.pdf_hash == pdf_hash and approval.pdf_hash == draft.pdf_hash:
            return draft
        session.rollback()
        raise PdfHashMismatchError("Draft already finalized with a different PDF hash")

    if draft.status == DraftStatus.STALE.value:
        raise StaleDraftError("Draft is stale")
    if draft.status != DraftStatus.WAITING_APPROVAL.value:
        raise DraftLockedError(f"Draft in state {draft.status} cannot be approved")

    _check_not_stale(session, user, draft)

    if not draft.pdf_hash or pdf_hash != draft.pdf_hash:
        session.rollback()
        raise PdfHashMismatchError("pdf_hash does not match the draft shown for approval")
    if _file_hash(draft.pdf_path) != draft.pdf_hash:
        session.rollback()
        raise PdfHashMismatchError("Draft PDF file no longer matches its recorded hash")

    job = session.get(Job, draft.job_id)
    result = session.execute(
        update(ResumeDraft)
        .where(
            ResumeDraft.id == draft.id,
            ResumeDraft.user_id == user.id,
            ResumeDraft.status == DraftStatus.WAITING_APPROVAL.value,
        )
        .values(status=DraftStatus.FINALIZED.value, updated_at=utcnow())
    )
    if result.rowcount != 1:
        session.rollback()
        raise DraftLockedError("Draft state changed concurrently; approval not applied")
    assert job is not None
    session.add(
        Approval(
            draft_id=draft.id,
            user_id=user.id,
            decision="approved",
            profile_version=draft.profile_version,
            job_content_hash=draft.job_content_hash,
            pdf_hash=draft.pdf_hash,
        )
    )
    session.commit()
    session.refresh(draft)
    return draft


def reject_draft(session: Session, user: User, draft_id: int) -> ResumeDraft:
    draft = get_owned_draft(session, user, draft_id)
    if draft.status == DraftStatus.REJECTED.value:
        return draft
    if draft.status != DraftStatus.WAITING_APPROVAL.value:
        raise DraftLockedError(f"Draft in state {draft.status} cannot be rejected")
    result = session.execute(
        update(ResumeDraft)
        .where(
            ResumeDraft.id == draft.id,
            ResumeDraft.user_id == user.id,
            ResumeDraft.status == DraftStatus.WAITING_APPROVAL.value,
        )
        .values(status=DraftStatus.REJECTED.value, updated_at=utcnow())
    )
    if result.rowcount != 1:
        session.rollback()
        raise DraftLockedError("Draft state changed concurrently; rejection not applied")
    session.add(
        Approval(
            draft_id=draft.id,
            user_id=user.id,
            decision="rejected",
            profile_version=draft.profile_version,
            job_content_hash=draft.job_content_hash,
            pdf_hash=draft.pdf_hash,
        )
    )
    session.commit()
    session.refresh(draft)
    return draft


def downloadable_pdf(session: Session, user: User, draft_id: int) -> tuple[Path, str]:
    draft = get_owned_draft(session, user, draft_id)
    if draft.status != DraftStatus.FINALIZED.value:
        raise DraftLockedError("Download is locked until this exact draft is approved")
    approval = session.scalar(select(Approval).where(Approval.draft_id == draft.id))
    if approval is None or approval.decision != "approved" or approval.pdf_hash != draft.pdf_hash:
        raise DraftLockedError("No matching approval for this draft")
    if not draft.pdf_path or _file_hash(draft.pdf_path) != draft.pdf_hash:
        raise PdfHashMismatchError("Draft PDF file is missing or corrupted")
    return Path(draft.pdf_path), f"careerpilot-resume-{draft.id}.pdf"
