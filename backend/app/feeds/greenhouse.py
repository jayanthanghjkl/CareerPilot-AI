"""Greenhouse Job Board API client (FR-05, SRS §14).

Unauthenticated per-company endpoint:
    GET https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true
Boards are configured with GREENHOUSE_BOARDS (comma-separated slugs).
Skill extraction (§7.1) happens later in the import pipeline — this module
only fetches + normalises, so required/preferred skills start empty.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from app.feeds.normalise import normalise_job


def _location_name(raw: dict[str, Any]) -> str:
    location = raw.get("location") or {}
    if isinstance(location, dict):
        return str(location.get("name") or "")
    return str(location)


def normalise_greenhouse_job(raw: dict[str, Any], board: str) -> dict:
    return normalise_job(
        source="greenhouse",
        source_job_id=str(raw.get("id") or ""),
        title=str(raw.get("title") or ""),
        company=str(raw.get("company_name") or board),
        location=_location_name(raw),
        description=str(raw.get("content") or raw.get("description") or ""),
        application_url=str(raw.get("absolute_url") or ""),
    )


async def fetch_greenhouse_jobs(
    board: str,
    *,
    base_url: str = "https://boards-api.greenhouse.io/v1",
    client: httpx.AsyncClient | None = None,
) -> list[dict]:
    """Fetch + normalise one board's jobs. Jobs without an id/url are skipped."""
    url = f"{base_url.rstrip('/')}/boards/{quote(board, safe='')}/jobs"
    params = {"content": "true"}

    async def _get(c: httpx.AsyncClient) -> list[dict]:
        response = await c.get(url, params=params)
        response.raise_for_status()
        payload = response.json()
        jobs = []
        for raw in payload.get("jobs", []):
            if not raw.get("id") or not raw.get("absolute_url"):
                continue
            jobs.append(normalise_greenhouse_job(raw, board))
        return jobs

    if client is not None:
        return await _get(client)
    async with httpx.AsyncClient(timeout=20.0) as owned:
        return await _get(owned)
