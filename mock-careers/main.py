"""Mock careers site — a genuinely separate FastAPI app (SRS §6, FR-04).

The main backend's poller fetches GET /jobs over HTTP every ~15s; a demo
judge publishes a test job with POST /jobs and it appears matched with no
manual step (AT-03). Every job here is labelled test data (NFR-07).

Run:  uvicorn main:app --host 0.0.0.0 --port 8001
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI(title="CareerPilot Mock Careers", version="0.1.0")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


class JobIn(BaseModel):
    title: str = Field(min_length=1)
    company: str = ""
    location: str = ""
    description: str = ""
    application_url: str = ""
    required_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    source_job_id: str | None = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


JOBS: list[dict] = [
    {
        "source_job_id": "mock-seed-001",
        "title": "Junior Software Engineer (Test Job)",
        "company": "Example Demo Company",
        "location": "Chennai, India",
        "description": (
            "TEST DATA — seeded mock opening. Work with Python and REST APIs, "
            "write unit tests, and support the team. Fresher-friendly."
        ),
        "application_url": "https://example.com/apply/mock-seed-001",
        "required_skills": ["Python"],
        "preferred_skills": ["SQL"],
        "experience": "0-1 years",
        "is_mock": True,
        "discovered_at": _now(),
    }
]


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "mock-careers", "jobs": len(JOBS), "is_mock_source": True}


@app.get("/jobs")
def list_jobs() -> list[dict]:
    return list(JOBS)


@app.post("/jobs", status_code=201)
def publish_job(payload: JobIn) -> dict:
    job = payload.model_dump()
    job["source_job_id"] = payload.source_job_id or f"mock-{uuid.uuid4().hex[:8]}"
    job["application_url"] = payload.application_url or (
        f"https://example.com/apply/{job['source_job_id']}"
    )
    job["is_mock"] = True
    job["discovered_at"] = _now()
    if any(j["source_job_id"] == job["source_job_id"] for j in JOBS):
        raise HTTPException(status_code=409, detail="source_job_id already exists")
    JOBS.append(job)
    return job
