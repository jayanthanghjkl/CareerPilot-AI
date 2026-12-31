"""Job sources: Greenhouse (real, FR-05) and the mock careers app (FR-04)."""

from app.feeds.greenhouse import fetch_greenhouse_jobs, normalise_greenhouse_job
from app.feeds.mock_careers import SOURCE as MOCK_SOURCE
from app.feeds.mock_careers import fetch_mock_jobs, normalise_mock_job
from app.feeds.normalise import canonicalise_url, compute_job_content_hash, normalise_job

__all__ = [
    "MOCK_SOURCE",
    "canonicalise_url",
    "compute_job_content_hash",
    "fetch_greenhouse_jobs",
    "fetch_mock_jobs",
    "normalise_greenhouse_job",
    "normalise_job",
    "normalise_mock_job",
]
