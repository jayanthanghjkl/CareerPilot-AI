"""Provider interface — exactly one real provider gets wired in (SRS §6)."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from app.llm.schemas import (
    BulletMeaningCheckOutput,
    FactExtractionOutput,
    JobSkillExtractionOutput,
    ResumeDraftOutput,
)


class ProviderUnavailableError(RuntimeError):
    """Raised when a real provider is selected but not yet wired / no key."""


@runtime_checkable
class LLMProvider(Protocol):
    name: str

    def extract_facts(self, resume_text: str) -> FactExtractionOutput:
        """FR-02: facts as individual items, initially unconfirmed."""
        ...

    def extract_job_skills(self, job_text: str) -> JobSkillExtractionOutput:
        """§7.1: one validated call per new/changed job."""
        ...

    def generate_resume_bullets(
        self, *, job_text: str, confirmed_facts: list[dict]
    ) -> ResumeDraftOutput:
        """FR-09: every bullet must cite source fact IDs."""
        ...

    def check_bullet_meaning(
        self, *, claim_text: str, cited_fact_contents: list[str]
    ) -> BulletMeaningCheckOutput:
        """§7.2 step 5: semantic check only — cannot override code checks."""
        ...
