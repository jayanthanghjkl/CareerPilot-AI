# CareerPilot-AI

Proactive AI career assistant that discovers jobs, matches confirmed candidate facts, and generates evidence-backed, approval-locked PDF resumes.

**Pitch:** *It finds the job and prepares a resume where every claim can be traced.*

Flow: upload resume → confirm facts → poller finds job → automatic match → generate resume → validate claims → review → approve → download PDF.

Spec: [`docs/CareerPilot-AI-SRS-v1.0.pdf`](docs/CareerPilot-AI-SRS-v1.0.pdf) (v1.0, 31 Dec 2026 — hackathon MVP, team of 2, 7 hours)

## Status: initialization complete

The runnable skeleton (SRS §10, Hour 0–1) plus the **profile slice**
(Hour 1–2) are in place: backend API + database, mock careers app, frontend
shell, demo sessions, LLM provider interface with a mock implementation, the
job poller import/dedupe path, and the full profile flow — consent-gated PDF
upload → unconfirmed fact extraction → correct/delete/add → confirm with
version bumps (FR-01–FR-03). Try it with [`docs/sample-resume.pdf`](docs/sample-resume.pdf).
Matching, resume generation/validation, and approval-locked PDF land next in
plan order — see [`docs/INITIALIZATION.md`](docs/INITIALIZATION.md) for exactly
what is real vs. stubbed.

| Service | Port | Purpose |
|---|---|---|
| Backend (FastAPI) | 8000 | API, SQLite, poller, (later) resume generation |
| Mock careers (FastAPI) | 8001 | Separate test-job source the poller genuinely polls (FR-04) |
| Frontend (Vite + React) | 5173 | Profile / Jobs & matches / Resume review screens |

## Quickstart

Prereqs: Python 3.11+, Node 18+.

```bash
cp .env.example .env   # defaults run with zero config (mock LLM, SQLite)

# 1) Backend
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000

# 2) Mock careers app (second terminal)
cd mock-careers
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m uvicorn main:app --host 0.0.0.0 --port 8001

# 3) Frontend (third terminal)
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 — health cards should show backend + mock app green.
Sign in as **Demo Candidate 1** or **Demo Candidate 2** (`demo1@careerpilot.local`
/ `demo2@careerpilot.local`, no passwords in the MVP).

## Tests

```bash
cd backend && .venv/bin/python -m pytest -q    # API, schema, feeds, poller dedupe, profile flow (30 tests)
cd mock-careers && .venv/bin/python -m pytest -q
cd frontend && npm run build                    # typecheck + production build
```

## Configuration

All settings are environment variables — see [`.env.example`](.env.example).
Highlights:

- `LLM_PROVIDER=mock` runs everything with no key. Set a real provider + `LLM_API_KEY`
  once it is wired in `backend/app/llm/factory.py` (one provider only, SRS §6).
- `GREENHOUSE_BOARDS=slug1,slug2` enables the real Greenhouse feed (FR-05);
  empty = mock source only.
- `POLLER_ENABLED=true` starts the background polling loop (mock ≈ every 15 s).
- `DATABASE_URL` / `DATA_DIR` override the default SQLite DB at `data/careerpilot.db`.
  Uploads/PDFs live under `data/private/<user_id>/` and are never public (NFR-02).

Never commit `.env` or API keys. Resume text is not logged (NFR-04); tell users
what is sent to the LLM provider.

## Repository layout

```
backend/        FastAPI app (app/main.py), SQLAlchemy models (all SRS §8 tables),
                LLM interface + mock provider, Greenhouse/mock feed clients,
                poller with dedupe import, pytest suite
mock-careers/   Separate FastAPI app: GET/POST /jobs — demo judges publish here
frontend/       React + Vite + Tailwind shell (health, demo sign-in, screen tabs)
docs/           SRS PDF + INITIALIZATION.md (status, decisions, next steps)
data/           SQLite DB + private files (gitignored)
```

## Tech stack (SRS §6)

React/Vite/Tailwind · Python FastAPI/Pydantic · SQLite · pdfplumber (read) ·
ReportLab (write) · httpx · APScheduler/asyncio polling · pytest.
PyMuPDF is avoided (AGPL/commercial licence). No Redis/Postgres/LangGraph in the MVP.

## Safety invariants (non-negotiable, even when schedule slips)

- Every private request checks ownership on the server (NFR-01; AT-11).
- Resume/job text is data to the LLM — the model can never approve or unlock (NFR-03).
- Every resume bullet cites confirmed fact IDs; unsupported claims are blocked
  with a reason (§7.2). Code checks run before — and override — the LLM check.
- Download stays locked until the exact approved PDF hash is confirmed (FR-13).
- Mock jobs are labelled test data; no unmeasured figures in the pitch (NFR-07).
