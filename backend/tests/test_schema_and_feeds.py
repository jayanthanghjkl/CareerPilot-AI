"""§8 schema presence, job hash/canonical URL, Greenhouse normalisation,
mock poller dedupe (FR-06 / AT-04 shape), and honest mock-LLM behaviour."""

from __future__ import annotations

import asyncio

import httpx
from sqlalchemy import select

from app.feeds.greenhouse import normalise_greenhouse_job
from app.feeds.normalise import canonicalise_url, compute_job_content_hash
from app.llm.mock import MockLLMProvider
from app.models import Base, Job
from app.poller import poll_mock_once

EXPECTED_TABLES = {
    "users",
    "candidate_profiles",
    "candidate_facts",
    "jobs",
    "job_matches",
    "resume_drafts",
    "resume_claims",
    "approvals",
    "sessions",
}


def test_all_srs_tables_exist():
    assert EXPECTED_TABLES.issubset(set(Base.metadata.tables))


def test_job_content_hash_uses_trimmed_fields():
    a = compute_job_content_hash(
        title=" Dev ", company="Acme", location="Chennai",
        description="Build things", application_url="https://acme.example/j/1",
    )
    b = compute_job_content_hash(
        title="Dev", company=" Acme ", location="Chennai",
        description="Build things\n", application_url=" https://acme.example/j/1 ",
    )
    assert a == b
    assert len(a) == 64


def test_canonical_url_strips_tracking_and_fragment():
    url = canonicalise_url("HTTPS://Example.com/jobs/1/?utm_source=x&id=7#apply")
    assert url == "https://example.com/jobs/1?id=7"


def test_greenhouse_normalisation():
    raw = {
        "id": 123,
        "title": "Junior Developer",
        "company_name": "Acme",
        "location": {"name": "Chennai, India"},
        "content": "<p>Build &amp; ship</p>",
        "absolute_url": "https://acme.example/jobs/123?utm_source=board",
    }
    job = normalise_greenhouse_job(raw, "acme")
    assert job["source"] == "greenhouse"
    assert job["source_job_id"] == "123"
    assert job["company"] == "Acme"
    assert job["location"] == "Chennai, India"
    assert job["description"] == "Build & ship"
    assert "utm_source" not in job["canonical_url"]
    assert job["content_hash"]


def test_mock_llm_never_vouches_for_a_claim():
    provider = MockLLMProvider()
    check = provider.check_bullet_meaning(claim_text="Led a team", cited_fact_contents=["Helped"])
    assert check.supported is False
    assert provider.extract_facts("anything").facts == []


MOCK_JOB = {
    "source_job_id": "mock-001",
    "title": "Junior Software Engineer",
    "company": "Example Demo Company",
    "location": "Chennai, India",
    "description": "Test role using Python.",
    "application_url": "https://example.com/apply/mock-001",
    "is_mock": True,
}


def test_poll_mock_twice_imports_once(app):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/jobs"
        return httpx.Response(200, json=[MOCK_JOB])

    transport = httpx.MockTransport(handler)

    async def run_twice():
        async with httpx.AsyncClient(
            base_url="http://mock.test", transport=transport
        ) as http_client:
            first = await poll_mock_once(
                app.state.session_factory, base_url="http://mock.test", client=http_client
            )
            second = await poll_mock_once(
                app.state.session_factory, base_url="http://mock.test", client=http_client
            )
        return first, second

    first, second = asyncio.run(run_twice())
    assert (first.fetched, first.imported, first.duplicates) == (1, 1, 0)
    assert (second.fetched, second.imported, second.duplicates) == (1, 0, 1)

    session = app.state.session_factory()
    try:
        jobs = session.scalars(select(Job)).all()
        assert len(jobs) == 1
        assert jobs[0].source == "mock_careers"
    finally:
        session.close()
