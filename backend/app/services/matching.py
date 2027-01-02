"""Rule-based matching (FR-07/FR-08, SRS §7.1).

- Job skills come from one provider extraction per job (persisted on the
  job row); sources that already carry skills (mock careers) are used as-is.
- Candidate skills are the confirmed skill facts plus known skills
  mentioned inside any confirmed fact (a project that "uses Python" counts).
- Eligibility: a clearly unmet required skill/experience -> not_eligible;
  anything unclear (unconfirmed profile, unparseable experience, unknown
  extraction) -> uncertain; otherwise likely_eligible.
- Coverage is always reported as a count ("2 of 3 required skills"),
  never as a probability of being hired.
"""

from __future__ import annotations

import re

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.llm.base import LLMProvider
from app.llm.schemas import JobSkillExtractionOutput
from app.models import CandidateProfile, Eligibility, Job, JobMatch, User
from app.services.profile import get_or_create_profile, list_facts
from app.services.provider_calls import ProviderCallError, call_with_retry
from app.skill_aliases import find_known_skills, normalize_skill, normalize_skills

_YEARS_RANGE = re.compile(r"(\d+)\s*[-–]\s*(\d+)\s*years?", re.IGNORECASE)
_YEARS_SINGLE = re.compile(r"(\d+)\s*(\+)?\s*years?", re.IGNORECASE)


def job_text(job: Job) -> str:
    parts = [job.title, job.company, job.location, job.experience or "", job.description]
    return "\n".join(part for part in parts if part).strip()


def ensure_job_skills(session: Session, job: Job, provider: LLMProvider) -> JobSkillExtractionOutput:
    """Extract once and persist when the source carried no skills."""
    if job.required_skills or job.preferred_skills or job.experience:
        return JobSkillExtractionOutput(
            required_skills=list(job.required_skills or []),
            preferred_skills=list(job.preferred_skills or []),
            experience=job.experience,
        )
    try:
        extracted = call_with_retry(
            "Job skill extraction", lambda: provider.extract_job_skills(job_text(job))
        )
    except ProviderCallError:
        return JobSkillExtractionOutput(
            unclear_requirements=["Job skill extraction failed; requirements are unclear"]
        )
    if extracted.required_skills or extracted.preferred_skills or extracted.experience:
        job.required_skills = normalize_skills(extracted.required_skills)
        job.preferred_skills = normalize_skills(extracted.preferred_skills)
        job.experience = extracted.experience
        session.commit()
    return extracted


def candidate_skills(session: Session, profile: CandidateProfile) -> list[str]:
    skills: list[str] = []
    for fact in list_facts(session, profile):
        if not fact.confirmed:
            continue
        if fact.fact_type == "skill":
            for token in re.split(r"[,;|]", fact.content):
                token = token.strip().rstrip(".")
                if token:
                    skills.append(normalize_skill(token))
        skills.extend(find_known_skills(fact.content))
    return normalize_skills(skills)


def _candidate_years(session: Session, profile: CandidateProfile) -> int | None:
    """Best explicit years signal from confirmed experience/project facts."""
    best: int | None = None
    for fact in list_facts(session, profile):
        if not fact.confirmed or fact.fact_type not in ("experience", "project", "achievement"):
            continue
        text = fact.content
        range_match = _YEARS_RANGE.search(text)
        if range_match:
            value = int(range_match.group(2))
            best = value if best is None else max(best, value)
            continue
        single = _YEARS_SINGLE.search(text)
        if single:
            value = int(single.group(1))
            best = value if best is None else max(best, value)
        elif re.search(r"\b(intern|fresher|entry[- ]level)\b", text, re.IGNORECASE):
            best = 0 if best is None else best
    return best


def match_job_for_user(
    session: Session,
    user: User,
    job: Job,
    provider: LLMProvider,
    *,
    force: bool = False,
) -> JobMatch:
    profile = get_or_create_profile(session, user)
    session.flush()
    existing = session.scalar(
        select(JobMatch).where(
            JobMatch.user_id == user.id,
            JobMatch.job_id == job.id,
            JobMatch.profile_version == profile.profile_version,
        )
    )
    if existing is not None and not force:
        return existing

    extracted = ensure_job_skills(session, job, provider)
    required = normalize_skills(list(job.required_skills or extracted.required_skills))
    preferred = normalize_skills(list(job.preferred_skills or extracted.preferred_skills))
    candidate = {skill.lower(): skill for skill in candidate_skills(session, profile)}

    matched_required = [skill for skill in required if skill.lower() in candidate]
    missing_required = [skill for skill in required if skill.lower() not in candidate]
    matched_preferred = [skill for skill in preferred if skill.lower() in candidate]
    missing_preferred = [skill for skill in preferred if skill.lower() not in candidate]

    uncertain: list[str] = list(extracted.unclear_requirements)
    experience_missing: str | None = None
    if job.experience:
        req_range = _YEARS_RANGE.search(job.experience)
        req_single = _YEARS_SINGLE.search(job.experience)
        required_min: int | None = None
        if req_range:
            required_min = int(req_range.group(1))
        elif req_single:
            required_min = int(req_single.group(1))
        if required_min is not None:
            candidate_years = _candidate_years(session, profile)
            if candidate_years is None:
                uncertain.append(
                    f"Experience requirement ({job.experience}) could not be verified from profile facts"
                )
            elif candidate_years < required_min:
                experience_missing = f"Experience: job asks {job.experience}, profile shows about {candidate_years} year(s)"
    if not profile.confirmed:
        uncertain.append("Candidate profile is not confirmed yet — confirm your facts for a reliable match")

    if not profile.confirmed:
        eligibility = Eligibility.UNCERTAIN.value
    elif missing_required or experience_missing:
        eligibility = Eligibility.NOT_ELIGIBLE.value
    elif uncertain:
        eligibility = Eligibility.UNCERTAIN.value
    else:
        eligibility = Eligibility.LIKELY_ELIGIBLE.value

    if required:
        coverage = f"covers {len(matched_required)} of {len(required)} required skills"
    else:
        coverage = "lists no recognizable required skills"
    parts = [f"Confirmed profile v{profile.profile_version} {coverage}"]
    if matched_required:
        parts.append("matched required: " + ", ".join(matched_required))
    if missing_required:
        parts.append("missing required: " + ", ".join(missing_required))
    if experience_missing:
        parts.append(experience_missing)
    if preferred:
        pref_bits = []
        if matched_preferred:
            pref_bits.append("matched preferred: " + ", ".join(matched_preferred))
        if missing_preferred:
            pref_bits.append("missing preferred: " + ", ".join(missing_preferred))
        if pref_bits:
            parts.append("; ".join(pref_bits))
    if uncertain:
        parts.append("uncertain: " + "; ".join(uncertain))
    explanation = ". ".join(parts) + "."

    matched = matched_required + matched_preferred
    missing = missing_required + ([experience_missing] if experience_missing else [])

    if existing is None:
        existing = JobMatch(
            user_id=user.id,
            job_id=job.id,
            profile_version=profile.profile_version,
        )
        session.add(existing)
    existing.matched = matched
    existing.missing = missing
    existing.uncertain = uncertain
    existing.eligibility = eligibility
    existing.explanation = explanation
    session.commit()
    session.refresh(existing)
    return existing


def match_all_jobs_for_user(session: Session, user: User, provider: LLMProvider) -> list[JobMatch]:
    jobs = session.scalars(select(Job).order_by(Job.discovered_at.desc(), Job.id.desc())).all()
    return [match_job_for_user(session, user, job, provider) for job in jobs]


def match_all_users_for_job(session_factory: sessionmaker[Session], job_id: int, provider: LLMProvider) -> int:
    session = session_factory()
    try:
        job = session.get(Job, job_id)
        if job is None:
            return 0
        users = session.scalars(select(User)).all()
        for user in users:
            match_job_for_user(session, user, job, provider)
        return len(users)
    finally:
        session.close()


def delete_matches_for_job(session: Session, job_id: int) -> None:
    session.execute(delete(JobMatch).where(JobMatch.job_id == job_id))
    session.flush()
