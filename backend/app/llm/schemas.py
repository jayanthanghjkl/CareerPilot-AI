"""Structured-output schemas every LLM provider must return (SRS §6).

Invalid LLM output is retried once, then shown as an error (NFR-05) —
callers validate with these models, never trust raw model text.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FactTypeName = Literal["education", "skill", "project", "experience", "achievement"]


class ExtractedFact(BaseModel):
    fact_type: FactTypeName
    content: str = Field(min_length=1)


class FactExtractionOutput(BaseModel):
    facts: list[ExtractedFact] = Field(default_factory=list)


class JobSkillExtractionOutput(BaseModel):
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    experience: str | None = None
    # Requirements the job text leaves genuinely unclear (→ "uncertain", §7.1)
    unclear_requirements: list[str] = Field(default_factory=list)


class ResumeBulletOutput(BaseModel):
    claim_text: str = Field(min_length=1)
    source_fact_ids: list[int] = Field(default_factory=list)


class ResumeDraftOutput(BaseModel):
    bullets: list[ResumeBulletOutput] = Field(default_factory=list)


class BulletMeaningCheckOutput(BaseModel):
    """Step 5 of §7.2. The LLM may only ever *block*; code checks 1-4 win."""

    supported: bool
    reason: str = ""
