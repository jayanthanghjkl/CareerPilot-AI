from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402

client = TestClient(app)


def test_health_and_seed_job_are_labelled_mock():
    assert client.get("/health").json()["is_mock_source"] is True
    jobs = client.get("/jobs").json()
    assert jobs and all(job["is_mock"] for job in jobs)


def test_publish_job_then_list():
    payload = {
        "title": "Frontend Intern (Test)",
        "company": "Example Demo Company",
        "location": "Remote",
        "description": "Build UI with React.",
        "source_job_id": "mock-test-001",
    }
    created = client.post("/jobs", json=payload)
    assert created.status_code == 201
    assert created.json()["is_mock"] is True

    titles = [j["title"] for j in client.get("/jobs").json()]
    assert "Frontend Intern (Test)" in titles

    duplicate = client.post("/jobs", json=payload)
    assert duplicate.status_code == 409
