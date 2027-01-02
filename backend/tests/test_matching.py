"""Matching slice: FR-07/FR-08 + §7.1 eligibility, AT-03 shape."""

from __future__ import annotations

import asyncio
import io

import httpx
from reportlab.pdfgen import canvas

from app.feeds.normalise import normalise_job
from app.llm.mock import MockLLMProvider
from app.models import Job
from app.poller import poll_mock_once

RESUME_LINES = [
    "Asha Raman",
    "asha@example.com",
    "Education",
    "B.E. Computer Science, Example Institute (2022-2026), CGPA 8.7",
    "Skills",
    "Python, SQL, React, Git",
    "Projects",
    "Built a library management app with Python and SQLite",
    "Experience",
    "Software Intern at ExampleSoft - built REST APIs",
    "Achievements",
    "Won first prize at college hackathon 2025",
]


def make_pdf(lines: list[str]) -> bytes:
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer)
    y = 800
    for line in lines:
        pdf.drawString(72, y, line)
        y -= 18
    pdf.save()
    return buffer.getvalue()


def sign_in(client, email="demo1@careerpilot.local"):
    assert client.post("/api/session", json={"email": email}).status_code == 200


def upload(client, lines=RESUME_LINES):
    response = client.post(
        "/api/profile/upload",
        data={"consent": "true"},
        files={"file": ("resume.pdf", make_pdf(lines), "application/pdf")},
    )
    assert response.status_code == 200, response.text
    return response.json()


def confirm_all(client, profile=None):
    profile = profile or client.get("/api/profile").json()
    payload = {
        "facts": [
            {
                "id": f["id"],
                "fact_type": f["fact_type"],
                "content": f["content"],
                "confirmed": True,
            }
            for f in profile["facts"]
        ],
        "deleted_fact_ids": [],
        "confirmed": True,
    }
    response = client.put("/api/profile/confirm", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def insert_job(app, source_job_id="job-1", **overrides):
    data = {
        "source": "test",
        "source_job_id": source_job_id,
        "title": "Junior Developer",
        "company": "Example Co",
        "location": "Chennai, India",
        "description": "Build backend services with Python and SQL.",
        "application_url": f"https://example.com/jobs/{source_job_id}",
        "required_skills": ["Python", "SQL"],
        "preferred_skills": ["React"],
    }
    data.update(overrides)
    normalised = normalise_job(**data)
    session = app.state.session_factory()
    try:
        job = Job(**normalised)
        session.add(job)
        session.commit()
        session.refresh(job)
        return job.id
    finally:
        session.close()


def match_for(client, job_id):
    matches = client.get("/api/matches").json()
    return next(m for m in matches if m["job_id"] == job_id)


def test_mock_job_skill_extraction_required_preferred_experience():
    out = MockLLMProvider().extract_job_skills(
        "Required skills: Python, SQL. Preferred: Docker. Fresher friendly, 0-1 years."
    )
    assert out.required_skills == ["Python", "SQL"]
    assert out.preferred_skills == ["Docker"]
    assert out.experience == "0-1 years"


def test_likely_eligible_with_coverage_count(client, app):
    job_id = insert_job(app)
    sign_in(client)
    upload(client)
    confirm_all(client)

    match = match_for(client, job_id)
    assert match["eligibility"] == "likely_eligible"
    assert set(match["matched"]) >= {"Python", "SQL", "React"}
    assert match["missing"] == []
    assert "2 of 2 required skills" in match["explanation"]  # count, never a probability
    assert match["job"]["application_url"]


def test_missing_required_skill_not_eligible(client, app):
    job_id = insert_job(app, required_skills=["Python", "Docker"], preferred_skills=[])
    sign_in(client)
    upload(client)
    confirm_all(client)

    match = match_for(client, job_id)
    assert match["eligibility"] == "not_eligible"
    assert match["missing"] == ["Docker"]
    assert "1 of 2 required skills" in match["explanation"]


def test_uncertain_when_profile_not_confirmed(client, app):
    job_id = insert_job(app)
    sign_in(client)
    upload(client)  # not confirmed

    match = match_for(client, job_id)
    assert match["eligibility"] == "uncertain"
    assert any("not confirmed" in item for item in match["uncertain"])


def test_uncertain_when_no_recognizable_skills(client, app):
    job_id = insert_job(
        app,
        description="General office administration role supporting the wider team.",
        required_skills=[],
        preferred_skills=[],
        experience=None,
    )
    sign_in(client)
    upload(client)
    confirm_all(client)

    match = match_for(client, job_id)
    assert match["eligibility"] == "uncertain"
    assert any("No recognizable" in item for item in match["uncertain"])


def test_alias_js_matches_javascript_requirement(client, app):
    job_id = insert_job(app, required_skills=["JavaScript"], preferred_skills=[])
    sign_in(client)
    lines = [line if line != "Python, SQL, React, Git" else "JS, Python" for line in RESUME_LINES]
    upload(client, lines)
    confirm_all(client)

    match = match_for(client, job_id)
    assert match["eligibility"] == "likely_eligible"
    assert "JavaScript" in match["matched"]


def test_rematch_when_profile_changes_after_confirmation(client, app):
    job_id = insert_job(app, required_skills=["Python", "SQL"], preferred_skills=[])
    sign_in(client)
    lines = [line if line != "Python, SQL, React, Git" else "Python" for line in RESUME_LINES]
    upload(client, lines)
    confirmed = confirm_all(client)
    assert match_for(client, job_id)["eligibility"] == "not_eligible"

    # add SQL to the confirmed profile -> version bumps, matches recompute
    payload = {
        "facts": [
            {"id": f["id"], "fact_type": f["fact_type"], "content": f["content"], "confirmed": True}
            for f in confirmed["facts"]
        ]
        + [{"fact_type": "skill", "content": "SQL", "confirmed": True}],
        "deleted_fact_ids": [],
        "confirmed": True,
    }
    updated = client.put("/api/profile/confirm", json=payload).json()
    assert updated["profile_version"] == confirmed["profile_version"] + 1

    match = match_for(client, job_id)
    assert match["profile_version"] == updated["profile_version"]
    assert match["eligibility"] == "likely_eligible"


def test_experience_requirement_missing_and_unverifiable(client, app):
    sign_in(client)
    upload(client)
    confirm_all(client)

    senior_job = insert_job(
        app, "exp-job", required_skills=["Python"], preferred_skills=[], experience="3+ years"
    )
    match = match_for(client, senior_job)
    assert match["eligibility"] == "not_eligible"
    assert any(item.startswith("Experience:") for item in match["missing"])


def test_experience_unverifiable_without_years_in_profile(client, app):
    job_id = insert_job(
        app, "exp-job-2", required_skills=["Python"], preferred_skills=[], experience="2 years"
    )
    sign_in(client)
    lines = [
        "Asha Raman",
        "Education",
        "B.E. Computer Science, Example Institute (2022-2026)",
        "Skills",
        "Python, SQL",
    ]
    upload(client, lines)
    confirm_all(client)

    match = match_for(client, job_id)
    assert match["eligibility"] == "uncertain"
    assert any("could not be verified" in item for item in match["uncertain"])


def test_poller_import_matches_automatically(client, app):
    """AT-03 shape: publish via poll -> imported job already matched."""
    sign_in(client)
    upload(client)
    confirm_all(client)

    payload = [{
        "source_job_id": "mock-auto-1",
        "title": "Python Intern (Test)",
        "company": "Example Demo Company",
        "location": "Chennai, India",
        "description": "Test role using Python and SQL.",
        "application_url": "https://example.com/apply/mock-auto-1",
        "required_skills": ["Python", "SQL"],
        "preferred_skills": [],
        "is_mock": True,
    }]

    def handler(request):
        return httpx.Response(200, json=payload)

    transport = httpx.MockTransport(handler)

    async def run():
        async with httpx.AsyncClient(base_url="http://mock.test", transport=transport) as http_client:
            return await poll_mock_once(
                app.state.session_factory,
                base_url="http://mock.test",
                client=http_client,
                provider=app.state.llm_provider,
            )

    summary = asyncio.run(run())
    assert summary.imported == 1
    assert summary.matched >= 1

    matches = client.get("/api/matches").json()
    mine = [m for m in matches if m["job"]["source_job_id"] == "mock-auto-1"]
    assert mine and mine[0]["eligibility"] == "likely_eligible"


def test_jobs_endpoints_auth_and_detail(client, app):
    assert client.get("/api/jobs").status_code == 401
    assert client.get("/api/matches").status_code == 401

    job_id = insert_job(app)
    sign_in(client)
    upload(client)
    confirm_all(client)

    detail = client.get(f"/api/jobs/{job_id}")
    assert detail.status_code == 200
    assert detail.json()["job"]["id"] == job_id
    assert detail.json()["eligibility"] == "likely_eligible"
    assert client.get("/api/jobs/999999").status_code == 404
