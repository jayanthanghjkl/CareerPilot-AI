"""Deterministic stand-in LLM so the app runs/tests with no API key.

``extract_facts`` is a *local heuristic*, not an LLM call: it copies
section lines (Education / Skills / Projects / Experience / Achievements)
out of the resume text verbatim — comma-separated skills become individual
facts — and skips name/contact header lines. It invents nothing, which is
exactly why its output is safe to show as *unconfirmed* facts for the
candidate to correct (FR-02/FR-03). When the real provider is wired in
``factory.py``, only this class changes; the interface stays the contract.

Job-skill extraction and bullet generation are likewise local heuristics
over the supplied text/facts only. The semantic check is verbatim-only:
paraphrases are blocked (doubt means block, §7.2) until a real provider
is wired in.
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
from app.skill_aliases import _ALIAS_PATTERNS, _LOOKUP, find_known_skills, normalize_skills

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


_PREFERRED_MARKERS = ("preferred", "nice to have", "bonus", "good to have", "advantageous", "plus:")
_REQUIRED_MARKERS = (
    "required", "requirements", "must have", "must-have", "qualifications",
    "essential", "you'll need", "you will need", "looking for", "skills:",
)
_STOPWORDS = {
    "the", "and", "with", "for", "was", "were", "are", "our", "you", "your",
    "this", "that", "from", "into", "over", "under", "built", "used", "using",
}


def heuristic_extract_job_skills(job_text: str) -> JobSkillExtractionOutput:
    """Known-skill scan with required/preferred context markers."""
    occurrences: dict[str, list[int]] = {}
    for alias, pattern in _ALIAS_PATTERNS:
        canonical = _LOOKUP[alias]
        for match in pattern.finditer(job_text):
            occurrences.setdefault(canonical, []).append(match.start())

    required: list[str] = []
    preferred: list[str] = []
    lower_text = job_text.lower()
    for canonical, starts in occurrences.items():
        seen_required = False
        seen_preferred = False
        for start in starts:
            window_start = max(lower_text.rfind("\n", 0, start), lower_text.rfind(". ", 0, start) + 1)
            prefix = lower_text[window_start:start]
            pref_at = max((prefix.rfind(m) for m in _PREFERRED_MARKERS), default=-1)
            req_at = max((prefix.rfind(m) for m in _REQUIRED_MARKERS), default=-1)
            if pref_at > req_at and pref_at >= 0:
                seen_preferred = True
            elif req_at >= 0:
                seen_required = True
        if seen_required or not seen_preferred:
            # Neutral mentions ("work with Python") are treated as required —
            # this is a heuristic stand-in until a real provider is wired in.
            required.append(canonical)
        else:
            preferred.append(canonical)

    experience: str | None = None
    range_match = re.search(r"(\d+)\s*[-\u2013]\s*(\d+)\s*years?", job_text, re.IGNORECASE)
    single_match = re.search(r"(\d+)\s*(\+)?\s*years?", job_text, re.IGNORECASE)
    if range_match:
        experience = f"{range_match.group(1)}-{range_match.group(2)} years"
    elif single_match:
        experience = f"{single_match.group(1)}+ years" if single_match.group(2) else f"{single_match.group(1)} years"
    elif re.search(r"fresher|entry[- ]level|graduate", job_text, re.IGNORECASE):
        experience = "0-1 years"

    unclear: list[str] = []
    if not required and not preferred:
        unclear.append("No recognizable required skills were found in the job text")
    elif "years of experience" in lower_text and experience is None:
        unclear.append("Job mentions years of experience without a clear range")

    return JobSkillExtractionOutput(
        required_skills=normalize_skills(required),
        preferred_skills=normalize_skills(preferred),
        experience=experience,
        unclear_requirements=unclear,
    )


def heuristic_generate_bullets(job_text: str, confirmed_facts: list[dict]) -> ResumeDraftOutput:
    """Verbatim fact wording, ranked by overlap with the job — invents nothing."""
    job_skills = {
        skill.lower()
        for skill in (
            heuristic_extract_job_skills(job_text).required_skills
            + heuristic_extract_job_skills(job_text).preferred_skills
        )
    }
    job_lower = job_text.lower()
    priority = {"project": 0, "experience": 1, "achievement": 2}

    scored: list[tuple[int, int, int, dict]] = []
    for index, fact in enumerate(confirmed_facts):
        if fact.get("confirmed") is False:
            continue
        fact_type = str(fact.get("fact_type", ""))
        if fact_type not in priority:
            continue
        content = str(fact.get("content", "")).strip()
        if not content:
            continue
        overlap = len({s.lower() for s in find_known_skills(content)} & job_skills)
        keywords = {
            token
            for token in re.findall(r"[a-z][a-z0-9+#.]*", content.lower())
            if len(token) > 2 and token not in _STOPWORDS
        }
        keyword_overlap = sum(1 for token in keywords if token in job_lower)
        score = overlap * 3 + keyword_overlap
        scored.append((-score, priority[fact_type], index, fact))

    scored.sort(key=lambda item: item[:3])
    chosen: list[dict] = [fact for neg_score, *_rest, fact in [(s[0], s[3]) for s in scored] if neg_score < 0][:5]
    if len(chosen) < 2:
        for _neg, _pri, _idx, fact in scored:
            if fact not in chosen:
                chosen.append(fact)
            if len(chosen) >= 2:
                break

    bullets = []
    for fact in chosen:
        fact_id = fact.get("id")
        bullets.append(
            ResumeBulletOutput(
                claim_text=str(fact["content"]).strip(),
                source_fact_ids=[int(fact_id)] if fact_id is not None else [],
            )
        )
    return ResumeDraftOutput(bullets=bullets)


class MockLLMProvider:
    name = "mock"

    def extract_facts(self, resume_text: str) -> FactExtractionOutput:
        return FactExtractionOutput(facts=heuristic_extract_facts(resume_text))

    def extract_job_skills(self, job_text: str) -> JobSkillExtractionOutput:
        return heuristic_extract_job_skills(job_text)

    def generate_resume_bullets(
        self, *, job_text: str, confirmed_facts: list[dict]
    ) -> ResumeDraftOutput:
        return heuristic_generate_bullets(job_text, confirmed_facts)

    def check_bullet_meaning(
        self, *, claim_text: str, cited_fact_contents: list[str]
    ) -> BulletMeaningCheckOutput:
        # Verbatim-only semantic check for the mock: paraphrases are blocked
        # (doubt means block, §7.2). A real provider replaces this in the
        # Hour 3-4 step; generated mock bullets use verbatim fact wording.
        claim_norm = " ".join(claim_text.strip().rstrip(".").lower().split())
        cited_norm = " ".join(" ".join(facts.split()).lower() for facts in cited_fact_contents)
        if claim_norm and claim_norm in cited_norm:
            return BulletMeaningCheckOutput(
                supported=True,
                reason="Mock checker: claim wording appears verbatim in cited facts.",
            )
        return BulletMeaningCheckOutput(
            supported=False,
            reason=(
                "Mock semantic check requires verbatim wording from the cited "
                "facts (doubt means block); configure a real LLM provider."
            ),
        )
