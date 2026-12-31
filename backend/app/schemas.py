"""API request/response schemas (Pydantic — SRS §6)."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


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
