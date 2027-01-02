"""Evidence validation (SRS §7.2). Code checks 1–4 run first and can
block; the LLM meaning check (step 5) runs last, can only block, and
doubt means block. It can never override steps 1–4.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.llm.base import LLMProvider
from app.models import CandidateFact
from app.services.provider_calls import ProviderCallError, call_with_retry
from app.skill_aliases import find_known_skills, normalize_skill

# Step 4: inflated-responsibility verbs blocked unless the source uses them.
_BLOCKED_WORDS = (
    "led", "managed", "architected", "scaled", "spearheaded", "orchestrated",
    "supervised", "oversaw", "directed", "mentored",
)

_NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def _numbers(text: str) -> list[str]:
    seen: list[str] = []
    for raw in _NUMBER.findall(text):
        normalized = raw.replace(",", "")
        if normalized not in seen:
            seen.append(normalized)
    return seen


@dataclass
class ValidationResult:
    supported: bool
    reason: str = ""


def validate_claim(
    *,
    claim_text: str,
    source_fact_ids: list[int],
    facts_by_id: dict[int, CandidateFact],
    provider: LLMProvider,
) -> ValidationResult:
    """facts_by_id must contain only this user's profile facts (ownership
    is enforced by the caller scoping the query to the caller's profile)."""
    reasons: list[str] = []

    # Step 1: every cited fact exists, is confirmed, belongs to this profile.
    if not source_fact_ids:
        reasons.append("Bullet cites no source facts")
    cited: list[CandidateFact] = []
    for fact_id in source_fact_ids:
        fact = facts_by_id.get(fact_id)
        if fact is None:
            reasons.append(f"Cited fact #{fact_id} does not exist on this profile")
        elif not fact.confirmed:
            reasons.append(f"Cited fact #{fact_id} is not confirmed")
        else:
            cited.append(fact)

    cited_text = "\n".join(fact.content for fact in cited)
    cited_lower = cited_text.lower()

    # Step 2: every number in the bullet appears in the cited facts.
    cited_numbers = set(_numbers(cited_text))
    missing_numbers = [n for n in _numbers(claim_text) if n not in cited_numbers]
    if missing_numbers:
        reasons.append(
            "Number(s) in bullet not present in cited facts: " + ", ".join(missing_numbers)
        )

    # Step 3: every recognised skill in the bullet appears in cited facts.
    for skill in find_known_skills(claim_text):
        if skill.lower() not in cited_lower and normalize_skill(skill).lower() not in cited_lower:
            reasons.append(f"Skill '{skill}' in bullet is not in the cited facts")

    # Step 4: inflated verbs blocked unless the source itself uses them.
    claim_words = set(re.findall(r"[a-z]+", claim_text.lower()))
    cited_words = set(re.findall(r"[a-z]+", cited_lower))
    for word in _BLOCKED_WORDS:
        if word in claim_words and word not in cited_words:
            reasons.append(f"Word '{word}' is not used in the cited facts")

    if reasons:
        return ValidationResult(supported=False, reason="; ".join(reasons))

    # Step 5: LLM meaning check — block-only, doubt means block.
    try:
        check = call_with_retry(
            "Bullet meaning check",
            lambda: provider.check_bullet_meaning(
                claim_text=claim_text,
                cited_fact_contents=[fact.content for fact in cited],
            ),
        )
    except ProviderCallError as exc:
        return ValidationResult(supported=False, reason=f"{exc} (doubt means block)")
    if not check.supported:
        return ValidationResult(
            supported=False,
            reason=check.reason or "LLM meaning check did not support this bullet",
        )
    return ValidationResult(supported=True)
