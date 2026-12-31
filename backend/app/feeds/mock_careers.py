"""Mock careers source (FR-04): the separate FastAPI app in /mock-careers."""

from __future__ import annotations

from typing import Any

import httpx

from app.feeds.normalise import normalise_job

SOURCE = "mock_careers"


def normalise_mock_job(raw: dict[str, Any]) -> dict:
    return normalise_job(
        source=SOURCE,
        source_job_id=str(raw.get("source_job_id") or raw.get("id") or ""),
        title=str(raw.get("title") or ""),
        company=str(raw.get("company") or ""),
        location=str(raw.get("location") or ""),
        description=str(raw.get("description") or ""),
        application_url=str(raw.get("application_url") or ""),
        required_skills=list(raw.get("required_skills") or []),
        preferred_skills=list(raw.get("preferred_skills") or []),
        experience=raw.get("experience"),
    )


async def fetch_mock_jobs(
    base_url: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> list[dict]:
    async def _get(c: httpx.AsyncClient) -> list[dict]:
        response = await c.get("/jobs")
        response.raise_for_status()
        jobs = []
        for raw in response.json():
            if not (raw.get("source_job_id") or raw.get("id")):
                continue
            jobs.append(normalise_mock_job(raw))
        return jobs

    if client is not None:
        return await _get(client)
    async with httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=10.0) as owned:
        return await _get(owned)
