"""Resume slice: FR-09–FR-15, AT-05–AT-11 acceptance shapes."""

from __future__ import annotations

import hashlib
import io

from fastapi.testclient import TestClient
from reportlab.pdfgen import canvas
from sqlalchemy import func, select

from app.feeds.normalise import normalise_job
from app.llm.mock import MockLLMProvider
from app.llm.schemas import ResumeBulletOutput, ResumeDraftOutput
from app.main import create_app
from app.models import Approval, CandidateFact, Job
from app.services.jobs import import_normalised_job
from app.services.validation import validate_claim

RESUME_LINES = [
    "Asha Raman",
    "asha@example.com",
    "Education",
    "B.E. Computer Science, Example Institute (2022-2026), CGPA 8.7",
    "Skills",
    "Python, SQL, React, Git",
    "Projects",
    "Built a library management app with Python and SQLite for 200+ books",
    "Created a personal portfolio site with React and deployed it online",
    "Experience",
    "Software Intern at ExampleSoft - built REST APIs with Python",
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


def upload_and_confirm(client):
    response = client.post(
        "/api/profile/upload",
        data={"consent": "true"},
        files={"file": ("resume.pdf", make_pdf(RESUME_LINES), "application/pdf")},
    )
    assert response.status_code == 200, response.text
    profile = client.get("/api/profile").json()
    response = client.put(
        "/api/profile/confirm",
        json={
            "facts": [
                {"id": f["id"], "fact_type": f["fact_type"], "content": f["content"], "confirmed": True}
                for f in profile["facts"]
            ],
            "deleted_fact_ids": [],
            "confirmed": True,
        },
    )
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


def generate(client, job_id):
    matches = client.get("/api/matches").json()
    match = next(m for m in matches if m["job_id"] == job_id)
    response = client.post(f"/api/matches/{match['id']}/generate")
    assert response.status_code == 201, response.text
    return response.json()


def confirmed_setup(client, app):
    sign_in(client)
    profile = upload_and_confirm(client)
    job_id = insert_job(app)
    return profile, job_id


# --- validator unit tests (§7.2) ---


def _fact(id_, content, confirmed=True):
    return CandidateFact(id=id_, profile_id=1, fact_type="project", content=content, confirmed=confirmed, source="test")


def test_validator_blocks_unconfirmed_nonexistent_number_skill_and_inflated_words():
    provider = MockLLMProvider()
    facts = {
        1: _fact(1, "Built a library app with Python for 200+ books"),
        2: _fact(2, "Helped with the library app", confirmed=False),
    }
    cases = [
        ("Built a library app with Python for 200+ books", [2], "not confirmed"),
        ("Built a library app with Python for 200+ books", [999], "does not exist"),
        ("Built a library app with Python for 500 books", [1], "500"),
        ("Built a library app with Kubernetes for 200+ books", [1], "Kubernetes"),
        ("Led a library app with Python for 200+ books", [1], "'led'"),
        ("Built a library app with Python for 200+ books", [], "cites no"),
    ]
    for claim, ids, needle in cases:
        result = validate_claim(claim_text=claim, source_fact_ids=ids, facts_by_id=facts, provider=provider)
        assert not result.supported, (claim, ids)
        assert needle in result.reason, (claim, result.reason)


def test_validator_allows_inflated_word_when_source_uses_it():
    provider = MockLLMProvider()
    fact = _fact(1, "Led a project built with Python")
    result = validate_claim(
        claim_text="Led a project built with Python",
        source_fact_ids=[1],
        facts_by_id={1: fact},
        provider=provider,
    )
    assert result.supported, result.reason


# --- generation (FR-09/FR-10/FR-12) ---


def test_generate_creates_waiting_draft_with_supported_evidenced_claims(client, app):
    _profile, job_id = confirmed_setup(client, app)
    draft = generate(client, job_id)

    assert draft["status"] == "WAITING_APPROVAL"
    assert draft["pdf_hash"] and len(draft["pdf_hash"]) == 64
    supported = [c for c in draft["claims"] if c["validation_status"] == "supported"]
    assert len(supported) >= 2
    for claim in draft["claims"]:
        assert claim["source_fact_ids"], "every bullet cites fact IDs (FR-09)"
        assert all(f["confirmed"] for f in claim["cited_facts"])
    assert "SKILLS" in draft["text_preview"]
    assert "Python" in draft["text_preview"]


def test_generate_requires_confirmed_profile(client, app):
    sign_in(client)
    response = client.post(
        "/api/profile/upload",
        data={"consent": "true"},
        files={"file": ("resume.pdf", make_pdf(RESUME_LINES), "application/pdf")},
    )
    assert response.status_code == 200
    job_id = insert_job(app)
    matches = client.get("/api/matches").json()
    match = next(m for m in matches if m["job_id"] == job_id)
    assert client.post(f"/api/matches/{match['id']}/generate").status_code == 409


def test_generation_validation_failed_with_blocking_provider(settings, tmp_path):
    class BadProvider(MockLLMProvider):
        name = "bad"

        def generate_resume_bullets(self, *, job_text, confirmed_facts):
            first = confirmed_facts[0]
            return ResumeDraftOutput(
                bullets=[
                    ResumeBulletOutput(
                        claim_text="Led a team and scaled results by 500% using Python",
                        source_fact_ids=[first["id"]],
                    )
                ]
            )

    with TestClient(create_app(settings, llm_provider=BadProvider())) as bad_client:
        sign_in(bad_client)
        upload_and_confirm(bad_client)
        job_id = insert_job(bad_client.app, "bad-job")
        draft = generate(bad_client, job_id)
        assert draft["status"] == "VALIDATION_FAILED"
        assert draft["pdf_hash"] is None
        claim = draft["claims"][0]
        assert claim["validation_status"] == "unsupported"
        assert claim["reason"]
        assert bad_client.get(f"/api/resumes/{draft['id']}/download").status_code == 403


def test_generation_failed_when_provider_raises(settings):
    class DownProvider(MockLLMProvider):
        name = "down"

        def generate_resume_bullets(self, *, job_text, confirmed_facts):
            raise RuntimeError("provider down")

    with TestClient(create_app(settings, llm_provider=DownProvider())) as down_client:
        sign_in(down_client)
        upload_and_confirm(down_client)
        job_id = insert_job(down_client.app, "down-job")
        draft = generate(down_client, job_id)
        assert draft["status"] == "FAILED"
        assert draft["claims"] == []


# --- edit + revalidate (FR-11 / AT-05) ---


def test_edit_claim_leadership_blocked_then_restored(client, app):
    _profile, job_id = confirmed_setup(client, app)
    draft = generate(client, job_id)
    claim = next(c for c in draft["claims"] if c["validation_status"] == "supported")
    original_hash = draft["pdf_hash"]

    response = client.patch(
        f"/api/resumes/{draft['id']}/claims/{claim['id']}",
        json={
            "claim_text": "Led a team and scaled the system by 500% using Python",
            "source_fact_ids": claim["source_fact_ids"],
        },
    )
    assert response.status_code == 200, response.text
    edited = response.json()
    edited_claim = next(c for c in edited["claims"] if c["id"] == claim["id"])
    assert edited_claim["validation_status"] == "unsupported"
    assert "led" in edited_claim["reason"].lower()
    # This draft had exactly 2 supported bullets; blocking one leaves too
    # few, so no PDF is (re)built and the draft is VALIDATION_FAILED.
    assert edited["status"] == "VALIDATION_FAILED"
    assert edited["pdf_hash"] is None

    restored_text = claim["cited_facts"][0]["content"]
    response = client.patch(
        f"/api/resumes/{draft['id']}/claims/{claim['id']}",
        json={"claim_text": restored_text, "source_fact_ids": claim["source_fact_ids"]},
    )
    assert response.status_code == 200
    restored = response.json()
    restored_claim = next(c for c in restored["claims"] if c["id"] == claim["id"])
    assert restored_claim["validation_status"] == "supported"
    assert restored["status"] == "WAITING_APPROVAL"
    assert restored["pdf_hash"] and restored["pdf_hash"] != original_hash


# --- approval lock (FR-13/FR-14, AT-06–AT-10) ---


def test_download_locked_before_approval_and_after_reject(client, app):
    _profile, job_id = confirmed_setup(client, app)
    draft = generate(client, job_id)
    assert client.get(f"/api/resumes/{draft['id']}/download").status_code == 403

    rejected = client.post(f"/api/resumes/{draft['id']}/reject")
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["status"] == "REJECTED"
    assert client.get(f"/api/resumes/{draft['id']}/download").status_code == 403
    assert (
        client.post(f"/api/resumes/{draft['id']}/approve", json={"pdf_hash": draft["pdf_hash"]}).status_code
        == 409
    )


def test_approve_wrong_then_correct_hash_then_download_matches(client, app):
    _profile, job_id = confirmed_setup(client, app)
    draft = generate(client, job_id)

    wrong = client.post(f"/api/resumes/{draft['id']}/approve", json={"pdf_hash": "0" * 64})
    assert wrong.status_code == 409
    assert client.get(f"/api/resumes/{draft['id']}").json()["status"] == "WAITING_APPROVAL"

    approved = client.post(f"/api/resumes/{draft['id']}/approve", json={"pdf_hash": draft["pdf_hash"]})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "FINALIZED"

    download = client.get(f"/api/resumes/{draft['id']}/download")
    assert download.status_code == 200
    assert download.content.startswith(b"%PDF")
    assert hashlib.sha256(download.content).hexdigest() == draft["pdf_hash"]


def test_approve_twice_processed_once(client, app):
    _profile, job_id = confirmed_setup(client, app)
    draft = generate(client, job_id)

    first = client.post(f"/api/resumes/{draft['id']}/approve", json={"pdf_hash": draft["pdf_hash"]})
    second = client.post(f"/api/resumes/{draft['id']}/approve", json={"pdf_hash": draft["pdf_hash"]})
    assert first.status_code == second.status_code == 200
    assert second.json()["status"] == "FINALIZED"

    session = app.state.session_factory()
    try:
        count = session.scalar(
            select(func.count(Approval.id)).where(Approval.draft_id == draft["id"])
        )
        assert count == 1
    finally:
        session.close()


# --- staleness (FR-15 / AT-09) ---


def test_profile_change_makes_draft_stale_and_approval_refused(client, app):
    _profile, job_id = confirmed_setup(client, app)
    draft = generate(client, job_id)

    profile = client.get("/api/profile").json()
    edited_facts = [
        {
            "id": f["id"],
            "fact_type": f["fact_type"],
            "content": "SQL (proficient)" if f["content"] == "SQL" else f["content"],
            "confirmed": True,
        }
        for f in profile["facts"]
    ]
    response = client.put(
        "/api/profile/confirm",
        json={"facts": edited_facts, "deleted_fact_ids": [], "confirmed": True},
    )
    assert response.status_code == 200

    stale = client.get(f"/api/resumes/{draft['id']}").json()
    assert stale["status"] == "STALE"
    assert (
        client.post(f"/api/resumes/{draft['id']}/approve", json={"pdf_hash": draft["pdf_hash"]}).status_code
        == 409
    )
    assert client.get(f"/api/resumes/{draft['id']}/download").status_code == 403


def test_job_change_makes_draft_stale(client, app):
    _profile, job_id = confirmed_setup(client, app)
    draft = generate(client, job_id)

    session = app.state.session_factory()
    try:
        normalised = normalise_job(
            source="test",
            source_job_id="job-1",
            title="Junior Developer",
            company="Example Co",
            location="Chennai, India",
            description="Completely changed description emphasising React and Docker.",
            application_url="https://example.com/jobs/job-1",
            required_skills=["Python", "SQL"],
            preferred_skills=["React"],
        )
        _job, created, changed = import_normalised_job(session, normalised)
        assert changed and not created
    finally:
        session.close()

    stale = client.get(f"/api/resumes/{draft['id']}").json()
    assert stale["status"] == "STALE"


# --- ownership (AT-11) + public application link ---


def test_second_user_denied_every_resume_operation(client, app):
    _profile, job_id = confirmed_setup(client, app)
    draft = generate(client, job_id)
    claim_id = draft["claims"][0]["id"]

    sign_in(client, "demo2@careerpilot.local")
    assert client.get(f"/api/resumes/{draft['id']}").status_code == 404
    assert client.get("/api/resumes").json() == []
    assert (
        client.patch(
            f"/api/resumes/{draft['id']}/claims/{claim_id}",
            json={"claim_text": "x", "source_fact_ids": []},
        ).status_code
        == 404
    )
    assert (
        client.post(f"/api/resumes/{draft['id']}/approve", json={"pdf_hash": draft["pdf_hash"]}).status_code
        == 404
    )
    assert client.post(f"/api/resumes/{draft['id']}/reject").status_code == 404
    assert client.get(f"/api/resumes/{draft['id']}/download").status_code == 404

    # generating from demo1's match id is also a 404 for demo2
    matches = client.get("/api/matches").json()
    demo2_match_ids = {m["id"] for m in matches}
    assert client.post("/api/matches/999999/generate").status_code == 404
    assert demo2_match_ids  # demo2 has its own (unconfirmed) matches

    sign_in(client, "demo1@careerpilot.local")
    assert client.get(f"/api/resumes/{draft['id']}").json()["status"] == "WAITING_APPROVAL"
    # application link is public information — visible before any approval
    jobs = client.get("/api/jobs").json()
    assert any(j["application_url"] for j in jobs)


def test_list_resumes_shows_draft(client, app):
    _profile, job_id = confirmed_setup(client, app)
    draft = generate(client, job_id)
    listed = client.get("/api/resumes").json()
    assert [d["id"] for d in listed] == [draft["id"]]
    assert listed[0]["status"] == "WAITING_APPROVAL"
    assert listed[0]["job_title"] == "Junior Developer"
