# Initialization — what was set up, what is stubbed, what is next

SRS: `docs/CareerPilot-AI-SRS-v1.0.pdf` (v1.0, 31 Dec 2026). This step is the
Hour 0–1 slice of the §10 plan: *API contract, database, UI shell, mock careers
app — both run locally.*

**Update (next-step slice):** the profile flow is now implemented —
upload → extract unconfirmed facts → correct/delete/add → confirm, with
version bumps after confirmation (FR-01–FR-03, FR-16). See the Profile row
below; matching is next.

## Initialized and working

| Piece | Where | Notes |
|---|---|---|
| Backend app | `backend/app/main.py` | FastAPI app factory `create_app(settings, llm_provider)` — tests inject a temp DB. CORS for the Vite origin. |
| Config | `backend/app/config.py` + `.env.example` | All env-driven; secrets only from env. Defaults need zero setup. |
| Database | `backend/app/models.py`, `db.py` | SQLite via SQLAlchemy; **all §8 tables** created at startup (`users`, `sessions`, `candidate_profiles`, `candidate_facts`, `jobs`, `job_matches`, `resume_drafts`, `resume_claims`, `approvals`). State survives restarts (NFR-05). |
| Health | `GET /api/health` | Reports status, LLM provider name, DB ok, seeded demo-user count. |
| Demo session | `POST /api/session`, `GET /api/session/me`, `POST /api/session/logout`, `GET /api/session/demo-users` | Two seeded accounts (`demo1@` / `demo2@careerpilot.local`), no passwords in the MVP. HttpOnly cookie; tokens hashed at rest; server-side current-user check on every private route (NFR-01). |
| LLM interface | `backend/app/llm/` | `LLMProvider` protocol + structured-output Pydantic schemas (`extract_facts`, `extract_job_skills`, `generate_resume_bullets`, `check_bullet_meaning`). The **mock** provider now does deterministic local heuristic extraction (verbatim section lines, skills split individually, contacts skipped — invents nothing) and *never* vouches for a claim (doubt = block, §7.2). Real provider plugs in via `factory.py`. |
| Skill aliases | `backend/app/skill_aliases.py` | Small alias list (`JS` → `JavaScript`) per §7.1. |
| Job feeds | `backend/app/feeds/` | Greenhouse client + normaliser (FR-05) and mock-careers client (FR-04); SHA-256 content hash (§7.3) and canonical-URL dedupe helpers. |
| Poller + import | `backend/app/poller.py`, `services/jobs.py` | Fetch → normalise → dedupe-import is real and unit-tested (AT-04 shape: same job twice → one row). The loop starts only with `POLLER_ENABLED=true`. |
| Mock careers app | `mock-careers/main.py` | Separate FastAPI app: `GET /health`, `GET /jobs`, `POST /jobs` (201, duplicate id → 409). Seed job labelled test data (NFR-07). |
| Frontend shell | `frontend/` | Vite + React + TS + Tailwind. Live health cards, demo sign-in, and the three SRS screens as tabs — **Profile is fully functional** (consent + upload, fact editor with type/confirmed/delete/add, save-vs-confirm, delete-profile, sample-resume download); Jobs & matches and Resume review are placeholders for their slices. Vite proxies `/api`→8000 and `/mock-careers`→8001 so the browser only uses relative URLs. |
| Private storage | `backend/app/storage.py`, `services/profile.py` | Uploaded resumes stored under `data/private/<user_id>/` with traversal guard (NFR-02); replaced on re-upload, removed on profile delete. Never served at a public URL. |
| Profile flow | `backend/app/api/profile.py`, `services/profile.py` | `POST /api/profile/upload` (consent required, size + `%PDF-` magic checks, pdfplumber text — scanned PDFs rejected), `GET /api/profile`, `PUT /api/profile/confirm` (correct/delete/add + confirm in one transaction; version bumps only on change-after-confirmation), `DELETE /api/profile` (facts + matches/drafts/files). Extraction failures retry once (NFR-05); resume text is never logged (NFR-04). A sample resume lives at `docs/sample-resume.pdf` (source: `.txt`). |

## Deliberately stubbed (next steps, in §10 order)

1. **Real LLM provider** — implement one provider in `backend/app/llm/factory.py`
   against the schemas in `llm/schemas.py`, key from `.env`. Retry-once on
   invalid output (NFR-05). The mock stays as the no-key fallback for tests.
2. **Matcher** (FR-07/FR-08) — skill extraction per new job, alias
   normalisation, matched/missing/uncertain + eligibility (§7.1). Coverage is
   shown as a count (“2 of 3 required”), never a hire probability.
3. **Resume generation + validation** (FR-09–FR-12, AT-05) — code checks 1–4
   of §7.2 first, LLM meaning check last and never overriding.
4. **Approval-locked PDF** (FR-13/FR-14, AT-06–AT-11) — ReportLab, single
   transaction approve with the shown `pdf_hash`, owner-only download.
5. **Greenhouse boards** — set `GREENHOUSE_BOARDS` to real fresher-role board
   slugs; at MVP scale a one-time import is an accepted cut (§10) if polling
   the real feed runs late. The mock source is the demo-critical path.

## Decisions taken at init (defaults from the SRS where it was silent)

- **LLM:** mock-first. Nothing real is called until a provider + key are set.
- **Real feed:** Greenhouse (no auth, per-company). Boards are config, empty
  until slugs are chosen — the app runs fine on the mock source alone.
- **Demo auth:** seeded emails, no passwords; sign-in restricted to the two
  seeded accounts (403 otherwise). Real auth is Phase 1 (§15).
- **Layout:** monorepo — `backend/`, `frontend/`, `mock-careers/`, `docs/`.
  Three processes in dev (8000 / 8001 / 5173), no Docker (SRS: SQLite, no setup).

## Verify

```bash
cd backend && python -m pytest -q        # health/session/schema/feed/poller/profile tests (30)
cd ../mock-careers && python -m pytest -q
cd ../frontend && npm run build           # typecheck + production build
```
