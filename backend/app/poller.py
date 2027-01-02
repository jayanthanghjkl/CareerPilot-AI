"""Background poller (FR-04/FR-05): HTTP loop, no queue server (SRS §6).

Each cycle fetches the mock careers page (and Greenhouse boards when
configured, throttled to the real-feed interval), normalises + dedupe-
imports jobs, then matches every new/changed job for all demo users
(FR-07) — a judge publishing a mock job sees it matched with no manual
step (AT-03). Started from the app lifespan when POLLER_ENABLED=true.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

import httpx
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.feeds.greenhouse import fetch_greenhouse_jobs
from app.feeds.mock_careers import SOURCE as MOCK_SOURCE
from app.feeds.mock_careers import fetch_mock_jobs
from app.llm.base import LLMProvider
from app.services import matching
from app.services.jobs import import_normalised_job

log = logging.getLogger("careerpilot.poller")


@dataclass
class PollSummary:
    source: str
    fetched: int = 0
    imported: int = 0
    duplicates: int = 0
    changed: int = 0
    matched: int = 0
    errors: list[str] = field(default_factory=list)


def _import_all(
    session_factory: sessionmaker[Session],
    source: str,
    jobs: list[dict],
    provider: LLMProvider | None = None,
) -> PollSummary:
    summary = PollSummary(source=source, fetched=len(jobs))
    to_match: list[int] = []
    session = session_factory()
    try:
        for normalised in jobs:
            job, created, changed = import_normalised_job(session, normalised)
            if created:
                summary.imported += 1
                to_match.append(job.id)
            elif changed:
                summary.changed += 1
                to_match.append(job.id)
            else:
                summary.duplicates += 1
    finally:
        session.close()

    if provider is not None:
        for job_id in to_match:
            try:
                summary.matched += matching.match_all_users_for_job(session_factory, job_id, provider)
            except Exception as exc:  # noqa: BLE001  # one job must not kill the poller
                log.warning("matching failed job_id=%s error=%s", job_id, type(exc).__name__)
                summary.errors.append(f"matching failed for job {job_id}")
    return summary


async def poll_mock_once(
    session_factory: sessionmaker[Session],
    *,
    base_url: str,
    client: httpx.AsyncClient | None = None,
    provider: LLMProvider | None = None,
) -> PollSummary:
    try:
        jobs = await fetch_mock_jobs(base_url, client=client)
    except Exception as exc:  # noqa: BLE001  # source down != poller down
        return PollSummary(source=MOCK_SOURCE, errors=[str(exc)])
    return _import_all(session_factory, MOCK_SOURCE, jobs, provider)


async def poll_greenhouse_once(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    provider: LLMProvider | None = None,
) -> list[PollSummary]:
    summaries: list[PollSummary] = []
    for board in settings.greenhouse_boards:
        source = f"greenhouse:{board}"
        try:
            jobs = await fetch_greenhouse_jobs(board, base_url=settings.greenhouse_base_url)
        except Exception as exc:  # noqa: BLE001  # one board down != poller down
            summaries.append(PollSummary(source=source, errors=[str(exc)]))
            continue
        summaries.append(_import_all(session_factory, "greenhouse", jobs, provider))
    return summaries


async def poll_once(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    include_real_feed: bool = True,
    provider: LLMProvider | None = None,
) -> list[PollSummary]:
    summaries = [
        await poll_mock_once(
            session_factory, base_url=settings.mock_careers_url, provider=provider
        )
    ]
    if include_real_feed and settings.greenhouse_boards:
        summaries.extend(await poll_greenhouse_once(session_factory, settings, provider=provider))
    return summaries


async def run_poller(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    provider: LLMProvider | None = None,
    stop_event: asyncio.Event | None = None,
) -> None:
    """Simple asyncio loop — mock every poll_interval_seconds (~15s);
    the real feed is gate-kept by real_feed_interval_seconds (~15 min)."""
    stop_event = stop_event or asyncio.Event()
    loop = asyncio.get_running_loop()
    last_real_poll = float("-inf")  # first cycle includes the real feed
    while not stop_event.is_set():
        include_real = (loop.time() - last_real_poll) >= settings.real_feed_interval_seconds
        for summary in await poll_once(
            session_factory, settings, include_real_feed=include_real, provider=provider
        ):
            if summary.errors:
                log.warning("poll %s errors: %s", summary.source, summary.errors)
            else:
                log.info(
                    "poll %s fetched=%d imported=%d changed=%d duplicates=%d matched=%d",
                    summary.source, summary.fetched, summary.imported,
                    summary.changed, summary.duplicates, summary.matched,
                )
        if include_real:
            last_real_poll = loop.time()
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.poll_interval_seconds)
        except TimeoutError:
            continue
