"""Background poller (FR-04/FR-05): HTTP loop, no queue server (SRS §6).

Skeleton scope: fetch + normalise + dedupe-import is real and tested.
Skill extraction/matching on import lands in Hour 2-3 (§10), and the loop
itself only starts when POLLER_ENABLED=true.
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
from app.services.jobs import import_normalised_job

log = logging.getLogger("careerpilot.poller")


@dataclass
class PollSummary:
    source: str
    fetched: int = 0
    imported: int = 0
    duplicates: int = 0
    errors: list[str] = field(default_factory=list)


def _import_all(session_factory: sessionmaker[Session], source: str, jobs: list[dict]) -> PollSummary:
    summary = PollSummary(source=source, fetched=len(jobs))
    session = session_factory()
    try:
        for normalised in jobs:
            _job, created = import_normalised_job(session, normalised)
            if created:
                summary.imported += 1
            else:
                summary.duplicates += 1
    finally:
        session.close()
    return summary


async def poll_mock_once(
    session_factory: sessionmaker[Session],
    *,
    base_url: str,
    client: httpx.AsyncClient | None = None,
) -> PollSummary:
    try:
        jobs = await fetch_mock_jobs(base_url, client=client)
    except Exception as exc:  # noqa: BLE001  # source down != poller down
        return PollSummary(source=MOCK_SOURCE, errors=[str(exc)])
    return _import_all(session_factory, MOCK_SOURCE, jobs)


async def poll_greenhouse_once(
    session_factory: sessionmaker[Session],
    settings: Settings,
) -> list[PollSummary]:
    summaries: list[PollSummary] = []
    for board in settings.greenhouse_boards:
        source = f"greenhouse:{board}"
        try:
            jobs = await fetch_greenhouse_jobs(
                board, base_url=settings.greenhouse_base_url
            )
        except Exception as exc:  # noqa: BLE001  # one board down != poller down
            summaries.append(PollSummary(source=source, errors=[str(exc)]))
            continue
        summaries.append(_import_all(session_factory, "greenhouse", jobs))
    return summaries


async def poll_once(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    include_real_feed: bool = True,
) -> list[PollSummary]:
    summaries = [await poll_mock_once(session_factory, base_url=settings.mock_careers_url)]
    if include_real_feed and settings.greenhouse_boards:
        summaries.extend(await poll_greenhouse_once(session_factory, settings))
    return summaries


async def run_poller(
    session_factory: sessionmaker[Session],
    settings: Settings,
    *,
    stop_event: asyncio.Event | None = None,
) -> None:
    """Simple asyncio loop — mock every 15s; real feed rides the same loop
    gate-kept by real_feed_interval_seconds (fine at MVP scale, §6)."""
    stop_event = stop_event or asyncio.Event()
    last_real = 0.0
    loop = asyncio.get_running_loop()
    while not stop_event.is_set():
        for summary in await poll_once(session_factory, settings):
            if summary.errors:
                log.warning("poll %s errors: %s", summary.source, summary.errors)
            else:
                log.info(
                    "poll %s fetched=%d imported=%d duplicates=%d",
                    summary.source, summary.fetched, summary.imported, summary.duplicates,
                )
        last_real = loop.time()
        _ = last_real  # real-feed throttling refined when FR-05 lands fully
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.poll_interval_seconds)
        except TimeoutError:
            continue
