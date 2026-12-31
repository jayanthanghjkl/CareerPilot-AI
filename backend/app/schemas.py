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
