"""API request/response schemas (Pydantic — SRS §6)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str
    llm_provider: str
    database: str
    demo_users: int


class DemoUserOut(BaseModel):
    email: str
    display_name: str


class CreateSessionRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)

    @field_validator("email")
    @classmethod
    def _normalise_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned:
            raise ValueError("email must contain '@'")
        return cleaned


class UserOut(BaseModel):
    id: int
    email: str
    display_name: str


class SessionResponse(BaseModel):
    user: UserOut
    profile_version: int
    confirmed: bool


class OkResponse(BaseModel):
    ok: bool = True


# --- Candidate profile (FR-01–FR-03, FR-16) ---

FactTypeName = Literal["education", "skill", "project", "experience", "achievement"]


class FactOut(BaseModel):
    id: int
    fact_type: str
    content: str
    confirmed: bool
    source: str


class ProfileOut(BaseModel):
    id: int
    profile_version: int
    confirmed: bool
    consent_at: datetime | None = None
    facts: list[FactOut] = Field(default_factory=list)


class UploadProfileResponse(ProfileOut):
    extracted_count: int
    filename: str


class FactInput(BaseModel):
    id: int | None = None
    fact_type: FactTypeName
    content: str = Field(min_length=1, max_length=2000)
    confirmed: bool = True

    @field_validator("content")
    @classmethod
    def _strip_content(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("fact content must not be empty")
        return cleaned


class ConfirmProfileRequest(BaseModel):
    """Correct + confirm in one call (SRS §9 PUT /api/profile/confirm).

    `facts` carries edits/creations (id=None creates); `deleted_fact_ids`
    removes facts. Set `confirmed=False` to save corrections without
    confirming the profile.
    """

    facts: list[FactInput] = Field(default_factory=list)
    deleted_fact_ids: list[int] = Field(default_factory=list)
    confirmed: bool = True

    @model_validator(mode="after")
    def _ids_are_unique_and_disjoint(self) -> ConfirmProfileRequest:
        ids = [f.id for f in self.facts if f.id is not None]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate fact id in facts")
        if len(self.deleted_fact_ids) != len(set(self.deleted_fact_ids)):
            raise ValueError("duplicate fact id in deleted_fact_ids")
        if set(ids) & set(self.deleted_fact_ids):
            raise ValueError("a fact cannot be both edited and deleted")
        return self


class DeleteProfileResponse(BaseModel):
    ok: bool = True
    deleted_files: int = 0


# --- Jobs & matches (FR-04–FR-08) ---


class JobOut(BaseModel):
    id: int
    source: str
    source_job_id: str
    title: str
    company: str
    location: str
    description: str
    application_url: str
    is_mock: bool
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    experience: str | None = None
    discovered_at: datetime | None = None


class DraftSummaryOut(BaseModel):
    id: int
    status: str


class MatchOut(BaseModel):
    id: int
    job_id: int
    profile_version: int
    matched: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    uncertain: list[str] = Field(default_factory=list)
    eligibility: str
    explanation: str
    job: JobOut
    latest_draft: DraftSummaryOut | None = None


class PollSummaryOut(BaseModel):
    source: str
    fetched: int = 0
    imported: int = 0
    duplicates: int = 0
    changed: int = 0
    matched: int = 0
    errors: list[str] = Field(default_factory=list)


class RefreshJobsResponse(BaseModel):
    summaries: list[PollSummaryOut] = Field(default_factory=list)


# --- Resume drafts (FR-09–FR-15) ---


class ClaimOut(BaseModel):
    id: int
    claim_text: str
    source_fact_ids: list[int] = Field(default_factory=list)
    validation_status: str
    reason: str | None = None
    cited_facts: list[FactOut] = Field(default_factory=list)


class ResumeDraftOut(BaseModel):
    id: int
    user_id: int
    job_id: int
    profile_version: int
    job_content_hash: str
    pdf_hash: str | None = None
    status: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ResumeDetailOut(ResumeDraftOut):
    job_title: str = ""
    job_company: str = ""
    eligibility: str | None = None
    text_preview: str = ""
    claims: list[ClaimOut] = Field(default_factory=list)
    available_facts: list[FactOut] = Field(default_factory=list)


class EditClaimRequest(BaseModel):
    claim_text: str = Field(min_length=1, max_length=2000)
    source_fact_ids: list[int] | None = None

    @field_validator("claim_text")
    @classmethod
    def _strip_claim(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("claim_text must not be empty")
        return cleaned


class ApproveRequest(BaseModel):
    pdf_hash: str = Field(min_length=1, max_length=128)
