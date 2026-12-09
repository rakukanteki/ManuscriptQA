# ManuProof implementation plan

## Existing state

The repository initially contained only `ManuProof_Codex_Prompt.md` and a Python `.gitignore`. There was no application, database schema, test suite, or deployment configuration.

## Architecture

- Local infrastructure: PostgreSQL 17 and Redis 7 in Docker Compose, with named volumes, health checks, and localhost port bindings.
- Backend foundation: Python package in `services/api/manuproof`, SQLAlchemy 2 ORM, Alembic migrations, psycopg 3, and modular FastAPI routes. Redis connectivity uses redis-py.
- Ingestion: bounded multipart upload, PDF/DOCX structural validation, basic text extraction, private local originals and canonical JSON, metadata and parse-job persistence, ownership-filtered listing/retrieval, and hard deletion.
- Frontend foundation: Next.js App Router in `apps/web`, TypeScript, Tailwind CSS, shadcn-style Radix components, Lucide, TanStack Query, and PDF.js. A local server-side proxy keeps the development API key out of browser JavaScript.
- Data model: users, projects, manuscripts, immutable document versions, processing jobs, audit runs, findings, evidence anchors, edit operations, exports, and usage records. Audit runs refer to versions, and finding severity is separate from verification status.
- Future modules: API, document parsing, deterministic detectors, verification, editing, jobs, storage, and exports. Authorization will require ownership checks through project and manuscript relationships.

## Decisions and risks

- The database stores storage keys and metadata, not document contents. Originals and extracted text are kept in ignored local files. The local development key maps to one user; production authentication and authorization are still required.
- Structured text anchors use Unicode code point offsets in immutable source blocks. PDF anchors include top-left coordinates after page rotation, page dimensions, boxes, and line IDs; DOCX anchors use deterministic OOXML structural paths and run indexes. Changes to originals are detected by SHA-256 when extraction and anchors are requested.
- Redis authentication uses a local development password from `.env`. Compose environment variables and container process metadata are accessible to local Docker administrators. Production deployment needs a secret manager, TLS, restricted networking, backup/restore procedures, and a Redis license review.
- Compose images are pinned by digest under the requested PostgreSQL 17 and Redis 7 tags, and Python dependencies are locked in `uv.lock`. Upgrades require refreshing the pins and rerunning ingestion tests. No paid dependency is installed.
- The web dependency tree is locked in `apps/web/package-lock.json`. Direct dependency license metadata was reviewed: MIT, Apache 2.0, ISC, and BSD 2-Clause. The locally served PDF.js worker includes its Apache 2.0 license. Review transitive packages and notices before redistribution.
- Both servers bind to loopback for local use. Next.js proxies only manuscript and health routes to a configured local API origin, and FastAPI permits only local port-3000 CORS origins. A shared development API key is not browser authentication; do not expose this app publicly before proper sessions, authorization, CSRF protection, rate limiting, and operational controls exist.
- `password_hash` is only a schema field; authentication and password hashing are not implemented yet. Synthetic tests use an explicit test-only value.
- The upload's original processing status means synchronous basic extraction only. A separate `structured_parse` job runs in a spawned child process; its success means structured extraction, never an audit. Image-only PDFs are accepted and explicitly marked `ocr_required`; encrypted PDFs remain rejected.
- Upload validation checks size, extension, MIME, signatures, PDF actions/page count, DOCX archive limits, macros, and external relationships. Safe web/email DOCX hyperlinks are accepted without fetching their targets; linked images, templates, and local-file relationships remain rejected. Structured parsing has a process timeout and restart recovery, but no hard memory/CPU quota, upload rate limits, or malware scanner yet.
- Deletion commits the database row removal before local file cleanup. A database failure leaves the file available; a crash or cleanup failure after commit can leave an orphan. Add a durable deletion outbox and reconciliation job in hardening.

## Progress

- [x] Inspect repository and prompt.
- [x] Add Compose services, private local credentials, volumes, and health checks.
- [x] Define ORM entities and apply initial Alembic migration.
- [x] Add integration tests for connections, schema, record graph, and a database constraint.
- [x] Implement authenticated local upload, immutable original storage, basic PDF/DOCX extraction, metadata, and processing status.
- [x] Add retrieval, pagination, version listing, deletion, health endpoints, OpenAPI docs, and structured errors/logging.
- [x] Pin local dependency/container versions and test deterministic extraction, concurrent default project creation, and database failure boundaries.
- [x] Build responsive manuscript dashboard and three-panel detail foundation with actual API records, upload, progress, deletion confirmation, PDF preview, and DOCX download.
- [x] Add original-file API streaming, local CORS, server-side web proxy, typed API client, structured connection failures, and browser/web smoke tests.
- [x] Implement versioned structured extraction, DOCX run paths, PDF page/word coordinates, background jobs, API retrieval, and PDF source highlights for representative synthetic documents.
- [ ] Broaden layout benchmarks and manually verify PDF highlight alignment across rotated, cropped, and publisher-specific PDFs.
- [ ] Implement audit job queue and first deterministic detector.
- [ ] Implement evidence-backed API and interactive issue review in the prepared editorial UI.
- [ ] Implement versioned editing, re-audit, and exports.
- [ ] Add security, fidelity, accessibility, and end-to-end quality gates.

## Phase 3 structured parsing (2026-12-09)

### Architecture and persistence

- `services/api/manuproof/parsing` contains the parser protocol, independent PDF/OOXML readers, normalization with source offset maps, section/citation/reference/caption/equation detectors, source anchor construction, invariant validation, orchestration, atomic JSON sidecar storage, durable job logic, and a worker. The schema contract is version `1.0`; the parser version is `1.0.0`.
- The existing eleven domain tables remain. Alembic revision `9f29c8b12025` adds one `document_extractions` table (one row per immutable document version, with parser/schema/checksum/storage key/JSONB summary) and processing job stage/progress/timestamps plus the `structured_parse` kind. Large block content stays in ignored local JSON sidecars, not duplicated into PostgreSQL. Originals remain byte-for-byte unchanged.
- PostgreSQL owns job state. Redis provides a wakeup hint; the worker polls queued rows if Redis is unavailable. `FOR UPDATE SKIP LOCKED` prevents two workers claiming one row. A version/parser idempotency key prevents duplicate jobs. A spawned child isolates a parse from the API thread; timeout, child-exit retry (up to three attempts), stale-job reconciliation, and manual retry are supported. Progress values correspond to durable stages (`queued`, `starting`, `verifying_source`, `extracted`, `persisting`, `completed`). A sudden machine power loss can require recovery after the timeout window.
- PDF extraction uses pdfplumber/pdfminer for layout, font/word/line boxes, pypdf for metadata, and a conservative double-column rule. DOCX uses direct, defused OOXML XML inspection and deterministic body/table/cell/run paths; python-docx is used in synthetic fixture generation. No external document resource is fetched. Optional GROBID was deferred: no comparative test has yet demonstrated a gain that justifies a Java service and its operational/license review.
- Section and bibliography parsing are rule-based. Only reliable titles/authors/years/DOIs are emitted; the raw reference is retained. PDF equation regions are candidates, not a formula recognizer. DOCX pagination and boxes are omitted. Unhandled charts/content controls are reported as warnings. OCR is deliberately absent and image-only PDFs are marked `ocr_required`.

### API and user interface

- Added authenticated `POST /manuscripts/{id}/parse` and `/parse/retry`; `GET /parse`, `/extraction`, `/extraction/summary`, `/extraction/sections`, `/extraction/citations`, `/extraction/references`, `/extraction/warnings`, and `/extraction/anchor?block_id=&start=&end=`. OpenAPI exposes typed responses. The anchor endpoint rechecks the original checksum before serving an anchor.
- Kept the existing three-panel design. The left panel starts/retries a job and lists real sections and citation locations; the right panel shows actual counts/warnings; PDF.js uses returned page boxes to highlight selected text. DOCX sections are listed but not represented as page navigation. Issue detection remains visibly unavailable.
- Local startup sequence: `docker compose up -d --wait`; `.venv\Scripts\alembic.exe upgrade head`; `.venv\Scripts\uvicorn.exe manuproof.main:app --app-dir services/api --host 127.0.0.1 --port 8000 --no-access-log`; in a second terminal `.venv\Scripts\python.exe -m manuproof.parsing.worker`; in a third `cd apps/web; npm run dev`.

### Verification scope and remaining work

- Synthetic ground truth includes a two-column academic PDF with 16 ordered column markers, numerical range/group and author-year citations, multiline bibliography/DOI, a rotated PDF, an image-only PDF, and a DOCX with headings, formatted runs, table, embedded image, OMML equation, and bibliography. Real uploads were not used as fixtures.
- Benchmark via `.venv\Scripts\python.exe -m scripts.benchmark_parsing`: two-column PDF 94.5 ms, 2.76 MiB peak Python allocations; DOCX 15.8 ms, 1.21 MiB. Both synthetic fixtures scored 1.0 on token precision/recall/F1, section and citation precision/recall, and anchor quote/box or structural-path checks; the PDF's 120 ordered marker pairs scored 1.0. These are narrow synthetic measurements, not general scientific manuscript accuracy or process-wide peak RSS. Repeat runs will vary in latency/memory.
- Final full suite: **40 passed**, one third-party TestClient deprecation warning. Ruff, frontend lint, TypeScript and a sequential production build passed; `alembic check` found no model drift. A transient Windows `.next/types` permission error occurred in an earlier parallel build; the clean sequential rerun passed.
- Live Next.js proxy + FastAPI + worker: synthetic PDF upload succeeded, the job completed, sections/citations/anchor endpoints returned real structured data, and a headless Edge PDF.js check clicked `[1, 3-4]`. The rendered highlight matched the citation text and remained within the 612×792 canvas. The temporary manuscript was deleted (204, then 404).
- Still needed: real-document evaluation with permission, representative heading/column/crop/rotation edge cases, visual PDF overlay validation against the live viewer, durable deletion reconciliation, memory quotas, richer DOCX unsupported-element coverage, OCR, and production authentication. Do not treat benchmark scores as publisher-wide accuracy.

## Database foundation acceptance tests

1. `docker compose up -d --wait` reports both services healthy.
2. `alembic upgrade head` creates all eleven domain tables; `alembic check` finds no model drift.
3. PostgreSQL accepts authenticated SQL, Redis accepts authenticated `PING` and a short-lived value, and ORM insert/query works across all core entities.
4. The database rejects an unsupported manuscript format.
5. `.env` remains ignored by Git, and ports bind only to `127.0.0.1`.

## Ingestion increment results (2026-12-08)

- `docker compose up -d --wait`: PostgreSQL 17 and Redis 7 healthy on localhost.
- `pytest -q`: **16 passed**, one Starlette deprecation warning from the current FastAPI TestClient/httpx combination. Tests include public health checks, OpenAPI, synthetic DOCX/PDF upload and extraction, metadata/list/version/status/delete flow, invalid signatures, mismatched MIME, size limit, scanned PDF, malformed DOCX, safe DOCX hyperlinks, rejected external DOCX images and local-file hyperlinks, archive traversal, ownership, and a simulated database outage.
- Real localhost Uvicorn smoke test with a synthetic DOCX: `/health/live` 200, `/health/ready` 200, `/docs` 200, upload 201, retrieve 200, processing `succeeded`, delete 204. The temporary API server was stopped afterward.
- `alembic check`: no new upgrade operations; existing schema supports this increment, so no migration was added.
- `ruff check services/api/manuproof tests`: passed.
- `python -m compileall -q services/api tests migrations`: passed.
- At this earlier increment, no browser UI existed. The HTTP workflow was verified with FastAPI TestClient and a temporary live Uvicorn server against PostgreSQL and Redis containers.

## Phase 2.5 frontend foundation results (2026-12-08)

- Verified existing live `/manuscripts`, detail, versions, processing, health, and OpenAPI endpoints before frontend work. The existing PostgreSQL schema supported this phase; no Alembic migration was needed.
- Added a professional, responsive local workspace with sidebar and top navigation, real library data, upload states, processing labels, PDF.js preview, DOCX metadata/download, and confirmation before permanent deletion. The three-panel detail layout identifies document navigation and detected issues as unavailable until source anchors and audits exist.
- Added authenticated original-file streaming to FastAPI and a bounded local CORS allowlist. Next.js server-side routes read the root API key privately, proxy only known health/manuscript paths, and return structured 503 errors when the API is unavailable.
- `npm run lint`, `npm run typecheck`, and `npm run build`: passed. The build script uses Next.js webpack mode because Turbopack's PostCSS worker could not open its loopback socket in this Windows environment. `pytest -q`: **22 passed** with one third-party Starlette TestClient deprecation warning. Ruff passed. `alembic check` found no schema drift.
- Live `scripts/smoke_web.py`: synthetic PDF and DOCX uploads returned 201; listing, detail, processing, versions and original-file retrieval returned 200; PostgreSQL version SHA-256 values matched source bytes; malformed PDF returned 422; both synthetic records deleted with 204, then 404 on retrieval, and the list count was restored.
- Browser verification: desktop and mobile layouts loaded real records, PDF.js rendered an actual PDF page, browser upload controls accepted synthetic PDF and DOCX and refreshed the library, DOCX detail clearly described the preview limit, and deletion opened a confirmation dialog. The two browser test manuscripts were removed through the local API afterward; the original six records remained.
- Failure test: a separate local web process pointed at an unused API port returned `backend_unavailable` 503 for health and list requests.
- Remaining limits: no per-user auth, audit engine, exact source anchors, lossless DOCX renderer, production file lifecycle/backup, or operational abuse controls. Upload and parse are synchronous; the browser progress bar reaches 100% transfer before server validation finishes.

## PDF opening-destination correction (2026-12-09)

- A reported PDF upload returned `active_pdf` because the parser treated every `/OpenAction` as executable. The PDF specification also uses `/OpenAction` for an internal opening destination. The validator now accepts direct page destinations and a standalone `/GoTo` action, while rejecting other opening actions, chained actions, catalog JavaScript, embedded files, and document-level additional actions. Rejection messages now name the detected category.
- Synthetic integration tests cover accepted destination arrays and `/GoTo` dictionaries, rejected JavaScript and chained actions, and rejected embedded files. The full suite passed **27 tests** with one third-party TestClient deprecation warning; Ruff and Python compilation passed. The user's actual PDF was not available for inspection, so its specific PDF feature and retry outcome remain unverified. The running Uvicorn process must be restarted to load this change.

## Recommended next milestone

Evaluate the parser on permissioned real manuscripts with annotated ground truth, fix confirmed reading-order/anchor gaps, then implement the first deterministic, evidence-backed scientific detector and show its findings in the prepared editorial panel. Add full user authentication and production controls before exposing either server beyond localhost.

## Reliability review (2026-12-08)

- Three existing uploaded manuscripts: original files present, SHA-256 matched PostgreSQL, saved canonical JSON matched fresh parsing, and parse jobs remained `succeeded`. No unreferenced storage directories were found.
- Pinned the already running PostgreSQL and Redis image digests, recreated both containers with their existing volumes, and confirmed the same three records remained consistent.
- `uv sync --extra test --locked` completed from `uv.lock`; `pytest -q` passed **22 tests** with one third-party Starlette TestClient deprecation warning. Ruff, Python compilation, and `alembic check` passed with no schema drift.
- Corrected upload response/commit ordering, moved file removal after database deletion commit, made local-user and default-project initialization safe for concurrent first requests, and serialized canonical JSON in a stable key order.
- Remaining limits: local files and PostgreSQL are not one atomic transaction; crash recovery and reconciliation require an outbox/worker. Repeated uploads intentionally create new IDs. Parser output can change when pinned versions are intentionally upgraded, and there is no claim of scientific audit correctness yet.
