"""Deterministic fake LLM so the skeleton runs/tests with no API key.

Deliberately honest: it extracts/generates *nothing* and refuses to vouch
for bullet meaning. Feature steps replace its internals with the one real
provider (see factory.py) — the interface is the contract, not this stub.
"""

from __future__ import annotations

from app.llm.schemas import (
    BulletMeaningCheckOutput,
    FactExtractionOutput,
    JobSkillExtractionOutput,
    ResumeBulletOutput,
    ResumeDraftOutput,
)

_NOT_WIRED = "Mock provider: no real LLM configured (set LLM_PROVIDER + key in .env)."


class MockLLMProvider:
    name = "mock"

    def extract_facts(self, resume_text: str) -> FactExtractionOutput:
        return FactExtractionOutput(facts=[])

    def extract_job_skills(self, job_text: str) -> JobSkillExtractionOutput:
        return JobSkillExtractionOutput(
            unclear_requirements=[_NOT_WIRED]
        )

    def generate_resume_bullets(
        self, *, job_text: str, confirmed_facts: list[dict]
    ) -> ResumeDraftOutput:
        return ResumeDraftOutput(
            bullets=[
                ResumeBulletOutput(claim_text=_NOT_WIRED, source_fact_ids=[])
            ]
        )

    def check_bullet_meaning(
        self, *, claim_text: str, cited_fact_contents: list[str]
    ) -> BulletMeaningCheckOutput:
        # Doubt means block (§7.2) — the mock never approves a claim.
        return BulletMeaningCheckOutput(
            supported=False,
            reason="Mock LLM cannot verify meaning; configure a real provider.",
        )
