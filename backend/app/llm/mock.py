"""Deterministic stand-in LLM so the app runs/tests with no API key.

``extract_facts`` is a *local heuristic*, not an LLM call: it copies
section lines (Education / Skills / Projects / Experience / Achievements)
out of the resume text verbatim — comma-separated skills become individual
facts — and skips name/contact header lines. It invents nothing, which is
exactly why its output is safe to show as *unconfirmed* facts for the
candidate to correct (FR-02/FR-03). When the real provider is wired in
``factory.py``, only this class changes; the interface stays the contract.

Extraction/generation never approves anything: ``check_bullet_meaning``
always blocks (doubt means block, §7.2), and the mock draft bullet carries
no supporting fact IDs, so code validation steps 1–4 would block it too.
"""

from __future__ import annotations

import re

from app.llm.schemas import (
    BulletMeaningCheckOutput,
    ExtractedFact,
    FactExtractionOutput,
    JobSkillExtractionOutput,
    ResumeBulletOutput,
    ResumeDraftOutput,
)

_NOT_WIRED = "Mock provider: no real LLM configured (set LLM_PROVIDER + key in .env)."

_MAX_FACTS = 100

# Heading (normalised: lower-case, punctuation removed) -> fact type.
# Sections mapped to None are skipped (summary/contact headers).
_HEADINGS: dict[str, str | None] = {
    "education": "education",
    "academic background": "education",
    "qualifications": "education",
    "skills": "skill",
    "technical skills": "skill",
    "core skills": "skill",
    "competencies": "skill",
    "technical competencies": "skill",
    "projects": "project",
    "personal projects": "project",
    "project experience": "project",
    "experience": "experience",
    "work experience": "experience",
    "professional experience": "experience",
    "employment history": "experience",
    "work history": "experience",
    "internships": "experience",
    "achievements": "achievement",
    "accomplishments": "achievement",
    "awards": "achievement",
    "highlights": "achievement",
    "summary": None,
    "objective": None,
    "profile": None,
    "contact": None,
}

_EMAIL_OR_URL = re.compile(r"(@|www\.|https?://|\.[a-z]{2,3}($|\s))", re.IGNORECASE)
_PHONE_ONLY = re.compile(r"^\+?[\d\s().-]{7,}$")
_PAGE_NUMBER = re.compile(r"^(page\s*)?\d{1,3}$", re.IGNORECASE)


def _clean_line(raw: str) -> str:
    line = " ".join(raw.replace("\u2022", " ").split())
    return line.lstrip("-*–— ").strip()


def _heading_key(line: str) -> str:
    return re.sub(r"[^a-z ]", "", line.rstrip(":").strip().lower()).strip()


def _is_heading(line: str) -> tuple[bool, str | None]:
    """Return (is_heading, fact_type_or_None_for_skip_sections)."""
    if len(line) > 40:
        return False, None
    key = _heading_key(line)
    if key in _HEADINGS:
        return True, _HEADINGS[key]
    return False, None


def _fallback_type(line: str) -> str | None:
    """Classify an unsectioned line by keywords (conservative)."""
    low = line.lower()
    if any(word in low for word in ("b.e.", "b.tech", "m.tech", "bachelor", "master", "university", "college", "cgpa", "gpa")):
        return "education"
    if any(word in low for word in ("award", "won ", "winner", "achieved", "certified", "ranked", "prize")):
        return "achievement"
    if "project" in low:
        return "project"
    if any(word in low for word in ("intern", "worked at", "software engineer", "developer at")):
        return "experience"
    return None


def heuristic_extract_facts(resume_text: str) -> list[ExtractedFact]:
    """Section-aware verbatim extraction used by the mock provider."""
    facts: list[ExtractedFact] = []
    seen: set[tuple[str, str]] = set()

    def add(fact_type: str, content: str) -> None:
        content = content.strip().rstrip(",;")
        key = (fact_type, content.lower())
        if not content or key in seen or len(facts) >= _MAX_FACTS:
            return
        seen.add(key)
        facts.append(ExtractedFact(fact_type=fact_type, content=content))  # type: ignore[arg-type]

    def add_line(fact_type: str, line: str) -> None:
        if fact_type == "skill":
            for token in re.split(r"[,;|]", line):
                token = _clean_line(token)
                if 0 < len(token) <= 60:
                    add("skill", token)
        else:
            add(fact_type, line)

    current: str | None = None
    saw_heading = False
    pending: list[str] = []  # remembered for the no-headings fallback

    for raw_line in resume_text.splitlines():
        line = _clean_line(raw_line)
        if not line or re.fullmatch(r"[-=_*]{3,}", line):
            continue
        is_heading, heading_type = _is_heading(line)
        if is_heading:
            saw_heading = True
            current = heading_type  # None means "skip section"
            continue
        if _PAGE_NUMBER.match(line) or _PHONE_ONLY.match(line):
            continue
        if not saw_heading:
            pending.append(line)
            continue
        if current is None:  # summary/contact section — not facts
            continue
        if _EMAIL_OR_URL.search(line) and len(line) < 80 and current != "education":
            continue  # contact/link lines inside sections
        add_line(current, line)

    if not saw_heading:
        for line in pending:
            if _EMAIL_OR_URL.search(line) or _PHONE_ONLY.match(line):
                continue
            fact_type = _fallback_type(line)
            if fact_type == "skill":
                add_line("skill", line)
            elif fact_type:
                add(fact_type, line)
            elif "," in line and len(line) <= 120:
                # Short comma list with no other classification: likely skills.
                parts = [p.strip() for p in line.split(",") if p.strip()]
                if 2 <= len(parts) <= 8 and all(len(p) <= 40 for p in parts):
                    add_line("skill", line)

    return facts


class MockLLMProvider:
    name = "mock"

    def extract_facts(self, resume_text: str) -> FactExtractionOutput:
        return FactExtractionOutput(facts=heuristic_extract_facts(resume_text))

    def extract_job_skills(self, job_text: str) -> JobSkillExtractionOutput:
        return JobSkillExtractionOutput(unclear_requirements=[_NOT_WIRED])

    def generate_resume_bullets(
        self, *, job_text: str, confirmed_facts: list[dict]
    ) -> ResumeDraftOutput:
        return ResumeDraftOutput(
            bullets=[ResumeBulletOutput(claim_text=_NOT_WIRED, source_fact_ids=[])]
        )

    def check_bullet_meaning(
        self, *, claim_text: str, cited_fact_contents: list[str]
    ) -> BulletMeaningCheckOutput:
        # Doubt means block (§7.2) — the mock never approves a claim.
        return BulletMeaningCheckOutput(
            supported=False,
            reason="Mock LLM cannot verify meaning; configure a real provider.",
        )
