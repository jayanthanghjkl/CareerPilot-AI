"""Job normalisation helpers shared by every source (FR-06).

Deduplication order (SRS §8): (source, source_job_id) first, then canonical
URL. Never merge on company+title alone.
"""

from __future__ import annotations

import hashlib
import html
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

_TRACKING_PARAMS = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "ref"}


def compute_job_content_hash(
    *, title: str, company: str, location: str, description: str, application_url: str
) -> str:
    """SHA-256 of the trimmed fields (SRS §7.3) — used for staleness."""
    payload = "\n".join(
        value.strip()
        for value in (title, company, location, description, application_url)
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def canonicalise_url(url: str) -> str:
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    scheme = (parsed.scheme or "https").lower()
    netloc = parsed.netloc.lower()
    path = parsed.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in _TRACKING_PARAMS
    ]
    query.sort()
    return urlunparse((scheme, netloc, path, "", urlencode(query), ""))


def strip_html(text: str) -> str:
    without_tags = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(without_tags)).strip()


def normalise_job(
    *,
    source: str,
    source_job_id: str,
    title: str,
    company: str = "",
    location: str = "",
    description: str = "",
    application_url: str = "",
    required_skills: list[str] | None = None,
    preferred_skills: list[str] | None = None,
    experience: str | None = None,
) -> dict:
    """Return the canonical job dict stored in the `jobs` table."""
    description = strip_html(description)
    application_url = (application_url or "").strip()
    return {
        "source": source,
        "source_job_id": str(source_job_id),
        "title": " ".join((title or "").split()),
        "company": " ".join((company or "").split()),
        "location": " ".join((location or "").split()),
        "description": description,
        "application_url": application_url,
        "canonical_url": canonicalise_url(application_url),
        "required_skills": required_skills or [],
        "preferred_skills": preferred_skills or [],
        "experience": experience,
        "content_hash": compute_job_content_hash(
            title=title or "",
            company=company or "",
            location=location or "",
            description=description,
            application_url=application_url,
        ),
    }
