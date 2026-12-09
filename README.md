# ManuProof local workspace

This repository provides local PostgreSQL and Redis services, SQLAlchemy models, Alembic migrations, a FastAPI manuscript API, a Redis-woken parsing worker, and a Next.js editorial workspace. Upload preserves original PDF and DOCX files, creates basic canonical text, and records metadata. A separate background job produces a versioned structured extraction with PDF source boxes or DOCX structural paths, sections, citations, references, and extraction warnings. The web app displays real records and parsing results. Audit, editing, and export workflows remain future milestones; see [the implementation plan](docs/IMPLEMENTATION_PLAN.md).

## Prerequisites

- Docker Desktop running with Linux containers and Docker Compose.
- Python 3.11 or newer and `uv` (or `pip`).
- Node.js 20.9 or newer and npm for the Next.js web app.
- Free localhost ports 5432 and 6379, or change the port values in `.env`.

## Start locally

1. Copy `.env.example` to `.env`. Replace the PostgreSQL, Redis, and API-key placeholders with independent, long random values. `.env` is ignored by Git. This local setup already has random credentials in its `.env`.
2. Run `docker compose up -d --wait`. Compose automatically pulls the pinned PostgreSQL 17 and Redis 7 images if needed, while named volumes preserve data.
3. Install the exact tested Python dependency versions from `uv.lock`:

   ```powershell
   uv sync --extra test --locked
   ```

4. Apply migrations and start the API:

   ```powershell
   .venv\Scripts\alembic.exe upgrade head
   .venv\Scripts\uvicorn.exe manuproof.main:app --app-dir services/api --host 127.0.0.1 --port 8000 --no-access-log
   ```

5. In a **second terminal** at the repository root, start the background parser worker:

   ```powershell
   .venv\Scripts\python.exe -m manuproof.parsing.worker
   ```

   Keep this terminal open. `MANUPROOF_PARSE_TIMEOUT_SECONDS` in the worker environment defaults to 120 seconds and is clamped to 10–900 seconds. Each parse runs in a separate spawned process; the worker recovers queued jobs after a restart.

6. In a **third terminal**, install and start the web app:

   ```powershell
   cd apps/web
   npm ci
   Copy-Item .env.local.example .env.local
   npm run dev
   ```

   Open [the local workspace](http://127.0.0.1:3000/). Keep FastAPI and Docker running. The web app reads the API key from the repository root `.env` **server-side** and sends requests to FastAPI through its own `/api` routes. Do not put the API key in a `NEXT_PUBLIC_` variable. `MANUPROOF_API_URL` in `apps/web/.env.local` selects the local backend; only `http://127.0.0.1` and `http://localhost` are accepted. Run the Next commands from `apps/web` so the root `.env` is found. The upload limit shown in the UI comes from `MANUPROOF_MAX_UPLOAD_BYTES` in the root `.env`; FastAPI enforces it.

   [The local API address](http://127.0.0.1:8000/) redirects to Swagger UI at `/docs`. For direct API use, select **Authorize** and enter `MANUPROOF_API_KEY` from `.env` as the `X-API-Key` value. Health endpoints are public: `/health/live` checks the API process, while `/health/ready` checks PostgreSQL and Redis.

7. In another terminal, run checks:

   ```powershell
   .venv\Scripts\alembic.exe check
   .venv\Scripts\pytest.exe -q
   .venv\Scripts\ruff.exe check services tests scripts
   .venv\Scripts\python.exe -m scripts.benchmark_parsing
   .venv\Scripts\python.exe scripts/smoke_web.py
   ```

   Run the web checks from `apps/web`:

   ```powershell
   npm run lint
   npm run typecheck
   npm run build
   npm run start -- --port 3000
   ```

   The smoke script requires the web app at `127.0.0.1:3000` and the live API. It uploads two synthetic files through Next.js, checks PostgreSQL and the returned originals, then deletes its test records.

8. Check service status with `docker compose ps`. Stop them with `docker compose down`. Named volumes retain data across stops and container recreation. `docker compose down -v` **deletes local database and Redis data**.

The Python package loads `.env` from the repository root and constructs local connection URLs. Uploaded originals and extracted text are stored under `.local-data/manuscripts` by default; this directory is ignored by Git. Never commit `.env` or place real manuscript data in test fixtures.

## Manuscript API

| Endpoint | Purpose |
| --- | --- |
| `POST /manuscripts` | Multipart upload in field `file`; optional `project_id`. Creates a local default project when omitted. |
| `GET /manuscripts?limit=20&offset=0` | List the local API user's manuscripts. |
| `GET /manuscripts/{id}` | Retrieve metadata and current version. |
| `GET /manuscripts/{id}/versions` | List immutable versions. |
| `GET /manuscripts/{id}/processing` | Read the initial parse job's final status. |
| `GET /manuscripts/{id}/file` | Stream the original PDF inline or DOCX as an attachment; add `?download=true` to download either format. |
| `DELETE /manuscripts/{id}` | Permanently delete local files and manuscript/version/job database rows. |
| `POST /manuscripts/{id}/parse` | Start or return the version's idempotent structured parse job (202). |
| `POST /manuscripts/{id}/parse/retry` | Requeue a failed structured parse job (202). |
| `GET /manuscripts/{id}/parse` | Durable structured job status, stage, progress and error code. |
| `GET /manuscripts/{id}/extraction` | Complete versioned structured document JSON. |
| `GET /manuscripts/{id}/extraction/summary` | Stored extraction counts and quality summary. |
| `GET /manuscripts/{id}/extraction/sections` | Detected section hierarchy. |
| `GET /manuscripts/{id}/extraction/citations` | Citation occurrences and source anchors. |
| `GET /manuscripts/{id}/extraction/references` | Raw and conservatively parsed bibliography entries. |
| `GET /manuscripts/{id}/extraction/warnings` | Extraction limitations and OCR notices. |
| `GET /manuscripts/{id}/extraction/anchor?block_id=...&start=0&end=10` | Revalidate and locate a source span in the current version. |

All manuscript endpoints require `X-API-Key`. For a command-line upload with PowerShell and `curl.exe`:

```powershell
$apiKey = ((Get-Content .env | Where-Object { $_ -like 'MANUPROOF_API_KEY=*' }) -split '=', 2)[1]
curl.exe -H "X-API-Key: $apiKey" -F "file=@C:\path\to\sample.docx" http://127.0.0.1:8000/manuscripts
```

Successful uploads return HTTP 201 with manuscript ID, version ID, SHA-256 checksum, and the **basic ingestion** processing status. This synchronous first pass is separate from the optional structured parse job; neither runs a scientific audit. Image-only PDFs are accepted with `processing_status: failed` and `ocr_required`; structured parsing persists the same limitation and a warning. `MANUPROOF_MAX_UPLOAD_BYTES` defaults to 10 MiB. Files are streamed to private staging and rejected if oversized, empty, mismatched with their extension/content type, malformed, or unsafe. DOCX archive expansion, macros, and embedded executable content are limited or rejected. Ordinary HTTP(S) and email hyperlinks are accepted without fetching them; other external relationships, such as linked images or templates, are rejected. PDFs may specify an internal opening page destination; other catalog-level opening actions, additional actions, scripts, and embedded files remain unsupported. Encrypted PDFs and those over 200 pages are rejected. Error responses contain a stable code, message, and request ID. Request logs exclude manuscript contents and credentials.

Authentication is a single local development API key and a local user record. Structured parsing retains PDF page/line/word boxes, rotation and original offsets; DOCX uses deterministic OOXML paths and run offsets without invented pagination. Reading order and scientific structure are heuristic, especially for irregular layouts. The worker retries timeout/child-exit failures up to three attempts and supports manual retries. File removal and database deletion are not yet coordinated by a durable transaction; a crash during deletion may require manual reconciliation. Uploaded files are local and have no backup or encryption-at-rest policy yet.

## Web workspace and limits

The Next.js app uses TypeScript, Tailwind CSS, shadcn-style local UI components built on Radix, Lucide icons, TanStack Query, and PDF.js. The dashboard supports drag-and-drop or file selection, upload progress, real backend listing, status, and a deletion confirmation. The three-panel detail page starts and tracks structured parsing, lists detected sections and citations, shows counts/warnings, and uses PDF source boxes for selection highlights. DOCX shows metadata, structural sections and original download; there is no claim of faithful Word rendering or DOCX page highlights. Scientific findings and corrections are explicitly unavailable.

The app is **local development only**. Its server holds the shared API key; there are no user accounts, per-user browser sessions, CSRF protection, upload rate limits, or production access controls. Bind both servers to loopback and do not deploy or expose port 3000 publicly. FastAPI CORS allows the two local port-3000 origins for direct development calls. The same-origin Next.js proxy normally makes CORS unnecessary for the browser. The `pdfjs-dist` worker is served locally under `apps/web/public`; its Apache 2.0 license is included beside it.

Direct frontend dependencies were reviewed from their installed package metadata on 2026-12-08: Next.js, React, Tailwind CSS, TanStack Query, and Radix use MIT; PDF.js and class-variance-authority use Apache 2.0; Lucide uses ISC; dotenv uses BSD 2-Clause. The UI components are local code following the shadcn/ui pattern, not a hosted component service. Recheck transitive dependencies before redistribution.

On 2026-12-08, `npm run lint`, `npm run typecheck`, and `npm run build` passed. The build uses webpack mode because Turbopack's PostCSS worker could not open its loopback socket in this Windows environment. The backend suite passed **22 tests** (one third-party TestClient deprecation warning), Ruff passed, and Alembic reported no schema drift. The live web smoke test uploaded synthetic PDF and DOCX files (201), retrieved metadata, versions, status and original bytes (200), checked the PostgreSQL checksum, rejected a malformed PDF (422), and deleted both files (204 with subsequent 404); the list count returned to its starting value. Browser checks confirmed responsive dashboard/detail layouts, a rendered PDF page, both upload flows and DOCX download messaging. A second web process aimed at an unavailable local API returned structured 503 responses. These results cover the current local environment, not production security or arbitrary document formats.

## Consistency and repeatability

The same file bytes produce the same SHA-256 and canonical extracted text with the locked parser versions. Each upload still receives a new UUID and creation time; repeated requests create separate manuscripts. The upload response is built before the database commit, and a failed commit cleans up the uncommitted file when the database confirms no record was created. Deletion commits the database change before removing local files so a failed commit leaves the original available. A crash or failed file cleanup after deletion can leave an orphaned local directory; there is no durable deletion outbox or automatic repair yet. Check backups and retention before production use.

On 2026-12-08, the three user-uploaded manuscripts each matched their recorded SHA-256 and saved text extraction after the pinned containers were recreated; no unreferenced storage directory was found. The full suite passed 22 tests, with one third-party TestClient deprecation warning. This verifies the current local state, not arbitrary future files or parser upgrades.

## DBeaver PostgreSQL connection

| Setting | Value |
| --- | --- |
| Driver | PostgreSQL |
| Host | `127.0.0.1` |
| Port | `5432` (or `POSTGRES_PORT` in `.env`) |
| Database | `manuproof` (or `POSTGRES_DB` in `.env`) |
| Username | `manuproof` (or `POSTGRES_USER` in `.env`) |
| Password | `POSTGRES_PASSWORD` value in your local `.env` |
| SSL | Disabled for this localhost-only development connection |

Use **Test Connection** in DBeaver after `docker compose up -d --wait`. The local password is deliberately omitted from this document. PostgreSQL initialization variables apply only when its data volume is first created; changing `.env` later does not rotate an existing database password.

Redis listens on `127.0.0.1:6379` (or `REDIS_PORT`) and requires `REDIS_PASSWORD` from `.env`.

## Phase 3 verification and limitations (2026-12-09)

The structured parser uses `pdfplumber`/`pdfminer.six` for layout and word coordinates, `pypdf` for PDF metadata, and defused OOXML inspection for DOCX. `python-docx` is available for DOCX tooling and synthetic fixtures. The installed licenses were reviewed for commercial SaaS suitability: [pdfplumber](https://github.com/jsvine/pdfplumber), [pdfminer.six](https://github.com/pdfminer/pdfminer.six/blob/master/pyproject.toml), and [python-docx](https://pypi.org/project/python-docx/) are MIT; [pypdf](https://pypi.org/project/pypdf/6.15.0/) is BSD 3-Clause; [pypdfium2](https://pypi.org/project/pypdfium2/) offers Apache 2.0 or BSD 3-Clause. Keep license notices and review the full transitive dependency set before distribution. [PyMuPDF](https://pymupdf.io/licensing) was not selected because its licensing is AGPL or commercial. [GROBID](https://github.com/grobidOrg/grobid/blob/master/Readme.md) was evaluated as an optional Apache 2.0 service but deferred pending a demonstrated extraction gain, Java infrastructure justification, and review of its [pdfalto dependency](https://grobid.readthedocs.io/en/latest/Frequently-asked-questions/). [RQ](https://python-rq.org/docs/workers/) was not selected because its Windows SimpleWorker lacks subprocess isolation and periodic execution heartbeats; this project uses the existing PostgreSQL/Redis stack with a small spawned-process worker instead.

Final local checks: **40 backend tests passed** with one third-party Starlette TestClient deprecation warning; `alembic check` found no schema drift; Ruff, frontend lint, TypeScript, and production build passed. A temporary synthetic PDF uploaded through the running Next.js proxy, completed in the live worker, returned two sections and two citations, and resolved a numerical citation source anchor. Headless Edge rendered the original with PDF.js and displayed the citation highlight over `[1, 3-4]`; the overlay stayed inside the 612×792 canvas. The temporary record was deleted (204, then 404). An earlier parallel build attempt hit a transient Windows `.next/types` `EPERM`; a clean sequential build passed.

The reproducible synthetic benchmark (`python -m scripts.benchmark_parsing`) measured a 94.5 ms two-column PDF parse with 2.76 MiB peak Python allocations, and a 15.8 ms DOCX parse with 1.21 MiB. On these narrow fixtures, token precision/recall/F1, section and citation precision/recall, and anchor quote/localization checks were 1.0; all 120 two-column marker pairs were in expected order. These scores do **not** establish accuracy for real publisher PDFs. `tracemalloc` excludes native allocations and process-wide peak RSS. Further work needs permissioned real-document ground truth, rotated/cropped and irregular-layout viewer checks, memory quotas, OCR, richer unsupported-element reporting, and production security controls. Scientific issue detection remains a separate milestone.
