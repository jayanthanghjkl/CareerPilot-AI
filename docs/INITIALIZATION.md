# Status — implemented vs. remaining

SRS: `docs/CareerPilot-AI-SRS-v1.0.pdf` (v1.0, 31 Dec 2026).

## Implemented and verified (SRS §10 Hours 0–5)

| Piece | Where | Notes |
|---|---|---|
| Backend app | `backend/app/main.py` | FastAPI app factory; lifespan starts the poller when `POLLER_ENABLED=true`. |
| Config | `backend/app/config.py` + `.env.example` | Env-driven; secrets only from env. Backend auto-loads a local `.env` (repo root or `backend/.env`, or `$ENV_FILE`); real env wins, blanks fall back to defaults. Copy `.env.example` to get started — never commit `.env`. |
| Database | `backend/app/models.py`, `db.py` | SQLite/SQLAlchemy; all §8 tables; state survives restarts (NFR-05). |
| Health + demo session | `GET /api/health`, `POST /api/session`, `/me`, `/logout`, `/demo-users` | Two seeded demo accounts, hashed HttpOnly cookie tokens, server-side ownership on every private route (NFR-01). |
| Profile flow (FR-01–FR-03, FR-16) | `api/profile.py`, `services/profile.py` | Consent + size/magic checks, pdfplumber extraction, facts start unconfirmed, correct/delete/add/confirm transaction, version bumps only on change-after-confirmation, private storage, delete profile. |
| Job feeds + poller (FR-04–FR-06) | `feeds/`, `poller.py`, `services/jobs.py` | Mock careers polled over HTTP (~15s); Greenhouse client normalised + deduped (source/id, then canonical URL, then content-hash update on change); import/match in the background loop. |
| Matching (FR-07/FR-08) | `services/matching.py`, `api/jobs.py` | One provider extraction per job (persisted), alias normalisation, confirmed-fact candidate skills, matched/missing/uncertain + eligibility (§7.1), coverage as a count, rematch on confirm/import; lazy ensure on read as a safety net. |
| Evidence validation (§7.2) | `services/validation.py` | Code steps 1–4 (ownership/confirmed, numbers, skills, inflated verbs) always run first; LLM meaning check last and block-only, doubt = block. |
| Resume generation + PDF (FR-09–FR-12) | `services/resumes.py`, `services/pdf.py` | Bullets cite fact IDs; unsupported bullets are kept visible with reasons but excluded from the PDF; PDF built by ReportLab only from validated bullets + confirmed facts; too few supported → `VALIDATION_FAILED`, provider/PDF errors → `FAILED`. |
| Approval lock (FR-13–FR-15) | `services/resumes.py`, `api/resumes.py` | Approve = one transaction re-checking owner/state/profile-version/job-hash/file-hash against the shown `pdf_hash`, conditional `WAITING_APPROVAL`-only update; repeat approve is idempotent (one approval row). Reject stays locked. Profile/job changes mark unrejected drafts `STALE`. Owner-only download of the finalized file. |
| LLM interface | `backend/app/llm/` | `LLMProvider` protocol + structured schemas. **Mock provider** does deterministic local heuristics for fact extraction, job-skill extraction, verbatim-fact bullet generation, and a verbatim-only meaning check — invents nothing, calls no external service. Provider failures retry once (NFR-05). |
| Mock careers app | `mock-careers/main.py` | Separate FastAPI app `GET/POST /jobs`, labelled test data (NFR-07). |
| Frontend | `frontend/` | All three screens functional: Profile (consent/upload/fact editor/delete), Jobs & matches (poll button, publish-test-job form, eligibility/coverage/chips, generate), Resume review (resume text preview, per-bullet evidence + edit/revalidate, approve/reject/download with hash display). Vite proxies keep browser calls relative. |
| Sample data | `docs/sample-resume.pdf` (+ `.txt` source) | Demo resume; also downloadable in-app at `/sample-resume.pdf`. |

### Acceptance tests (SRS §11)

Covered by automated tests: AT-01 (valid/invalid/oversized/scanned/consent),
AT-02 (unconfirmed → confirmed), AT-03 (poll → imported + matched, no manual
step), AT-04 (same job twice → one row), AT-05 (unsupported edit blocked with
reason), AT-06 (download before approval denied), AT-07 (approve → download,
hash matches), AT-08 (reject stays locked), AT-09 (profile/job change → stale,
approval refused), AT-10 (approve twice → one approval), AT-11 (second user
denied on every resume operation), AT-12 (SQLite state persists).

## Remaining — needs human inputs, not more skeleton code

1. **Real LLM provider + key** — choose one provider, implement it in
   `backend/app/llm/factory.py` against `llm/schemas.py`, put the key in
   `.env` (never in chat/git). Until then the mock provider (local
   heuristics) runs the whole flow.
2. **Greenhouse board slugs** — set `GREENHOUSE_BOARDS` to chosen company
   boards with fresher roles in the target location; the client/poller path
   is ready. Empty = mock source only (the demo-critical path).
3. **Demo-day items from the SRS plan:** hand-labelled matching evaluation
   (10–15 pairs, §11), measured timings (job discovery ≤30s, draft ≤60s —
   NFR-06), a few fresher user interviews (§1 assumptions), and the backup
   demo video (§10 Hour 6–7). These are process/measurement tasks, not code.

## Verify

```bash
cd backend && .venv/bin/python -m pytest -q   # 55 tests
cd ../mock-careers && .venv/bin/python -m pytest -q   # 2 tests
cd ../frontend && npm run build
```

Live demo (Arena preview, all three services running, poller enabled):
publish a test job from the Jobs tab → it appears matched within ~15s →
generate → try editing a bullet to claim leadership (blocked) → approve →
download the locked PDF.
