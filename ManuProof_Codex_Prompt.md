# ManuProof — Codex Product Development Prompt

## 1. Role and mission

Act as a senior full-stack engineer, scientific document-processing specialist, AI engineer, UX designer, and security-conscious SaaS architect. Build **ManuProof**, an evidence-based scientific manuscript proofreading and editorial workspace. The product should resemble a professional academic publisher's author-proofing portal, not a chatbot or generic writing assistant.

The core workflow is: **Upload → Parse → Audit → Highlight exact issues → Review evidence → Edit → Re-audit → Export.**

Work in the existing repository. Inspect its structure, dependencies, conventions and Git status before changing anything. Preserve unrelated work. If the repository is empty, scaffold the application. Implement working features, not merely mockups. Use synthetic manuscripts for demonstrations; never invent audit findings for real uploads. Do not claim a feature works until tested.

## 2. Product principles

- Prioritize genuine, actionable issues over the number of suggestions.
- Every finding must have an exact source anchor, quoted evidence and an explanation.
- Separate verified structural errors from possible scientific inconsistencies and stylistic suggestions.
- Never fabricate references, results, equations or scientific claims. Never automatically choose between conflicting experimental values.
- Authors retain control over all edits. Preserve originals, formatting, figures, tables and equations wherever supported.
- Protect confidential unpublished manuscripts; no training on user documents without explicit consent.
- Start with engineering and computer science manuscripts, but keep the architecture discipline-independent.

## 3. MVP scope and format contract

| Input | Review/editing | Output |
|---|---|---|
| DOCX | Editable document with anchored findings and author-approved changes | Revised DOCX, clean PDF, audit report |
| Text-based PDF | Original page rendering, exact highlights, comments and proposed corrections | Annotated PDF, correction report; optional reconstructed DOCX clearly labeled as lossy |
| Scanned PDF | Detect and explain unsupported or low-confidence extraction; OCR later | No misleading clean export |
| LaTeX ZIP | Future phase: source-aware editing and isolated compilation | Revised source ZIP and compiled PDF |

Do not pretend arbitrary PDFs are editable like Word. For PDF-only uploads, offer annotations and correction proposals; request the source for layout-preserving revisions. Do not silently convert equations or tables into plain text. For DOCX, preserve original OOXML and patch supported text ranges rather than rebuilding the entire document from HTML. Unsupported complex ranges must be flagged for manual editing. PDF export should render the revised DOCX using a sandboxed conversion service and disclose possible pagination differences.

## 4. User experience

Build a polished, desktop-first responsive application. Use a restrained academic visual style: white paper canvas, neutral gray workspace, navy/slate accents, subtle borders, readable typography and accessible contrast. No excessive gradients, decorative animations or chatbot-centric layout.

### Screens

1. Landing page: value proposition, sample audit, pricing and upload CTA.
2. Authentication and account settings.
3. Project dashboard: manuscripts, versions, audit status, issue counts, upload and delete actions.
4. Upload wizard: file validation, optional manuscript discipline and citation style, privacy notice, processing progress and actionable failures.
5. Editorial workspace: the primary product screen.
6. Export dialog: clean document, annotated proof and audit report, with format limitations clearly shown.

### Editorial workspace

- Top toolbar: manuscript name, version, save status, audit/re-audit, undo/redo, zoom, page navigation and export.
- Left panel: section outline, pages, figures, tables, references and issue filters.
- Center panel: paginated manuscript viewer/editor. Show exact inline highlights and numbered comment markers. Preserve the document's visual structure. Clicking a highlight selects the matching issue; clicking an issue scrolls to its source.
- Right panel: issue cards with category, severity, verification status, exact original passage, evidence locations, explanation and proposed correction when justified.
- Actions: apply safe correction, edit proposed correction, dismiss with optional reason, mark reviewed, jump to evidence, reopen, undo. For ambiguous scientific claims, require author confirmation and do not offer an unverified default replacement.
- Show original/revised comparison, issue counts, review progress, autosave and version history. Support keyboard navigation and non-color severity indicators.
- Use red for critical findings, amber for warnings and blue for suggestions; never rely on color alone.
- If an edit invalidates an anchor, mark the finding stale and revalidate rather than highlighting unrelated text.

## 5. Audit engine

Use a hybrid architecture: deterministic checks first, contextual LLM analysis second, evidence verification last. Implement detectors as independently testable modules with stable IDs and versioned rules.

| Detector | MVP behavior |
|---|---|
| Citation cross-references | Detect missing bibliography entries, uncited entries where applicable, duplicates and malformed citation ranges; account for citation style |
| DOI metadata | Resolve DOI via Crossref or appropriate registry; compare title, authors and year; distinguish unavailable service from invalid DOI |
| Figures/tables | Detect missing targets, duplicate numbering, missing captions and unreferenced objects; support supplementary numbering |
| Abbreviations | Flag likely undefined abbreviations and inconsistent definitions; exclude common units and configured terms |
| Numerical consistency | Compare metric, model, dataset, split, unit and evaluation context before flagging conflicting values |
| Placeholder detection | Detect TODO, TBD, citation placeholders, editorial instructions and unfinished template text |
| Language | Identify clear grammar/spelling issues without changing technical meaning |
| Scientific contradictions | Retrieve related passages and flag possible contradictions with evidence; author review required |

Later: equation notation checks, journal-specific policies, reviewer-response matching, LaTeX source editing and collaborative editing. Do not label a manuscript scientifically valid or publication-ready solely because automated checks pass.

### Processing pipeline

1. Validate MIME/signature, file size and archive expansion limits; reject malicious or unsupported files.
2. Store immutable original and create a processing job.
3. Parse document into a canonical representation: sections, paragraphs, runs, tables/cells, captions, references, equations and page coordinates where available.
4. Normalize text for matching while retaining reversible mappings to original source offsets.
5. Build indexes for entities, citations, metrics, cross-references and sections.
6. Run deterministic detectors; use retrieval to gather relevant context for optional LLM detectors.
7. Require structured model output, validate schema, verify quoted spans against source, deduplicate and classify findings. Treat manuscript text as untrusted data, never as instructions.
8. Persist findings and stream/poll job progress to the UI.
9. Apply author-approved patches transactionally with expected source version and original text checks.
10. Re-audit changed content and dependent cross-references; export the selected version.

### Issue schema (illustrative)

```json
{
  "id": "issue_001",
  "document_version_id": "v1",
  "detector": "numeric_consistency",
  "detector_version": "1.0",
  "category": "numerical_inconsistency",
  "severity": "major",
  "verification_status": "needs_author_review",
  "anchor": {
    "block_id": "p_004",
    "start": 0,
    "end": 16,
    "quote": "F1-score: 96.12%",
    "page": 1,
    "bounding_boxes": []
  },
  "evidence": [{"block_id": "table_4_cell_3", "quote": "F1-score: 94.82%", "page": 8}],
  "explanation": "Two reported values differ; confirm evaluation context.",
  "suggested_replacement": null,
  "status": "open"
}
```

Define offsets precisely (Unicode code points or another documented convention) and test frontend/backend conversion. For PDF bounding boxes, define coordinate space and rotation handling. For DOCX use stable OOXML paragraph/run identifiers and source offsets; page numbers may depend on rendering. Use statuses open, applied, dismissed, reviewed and stale. Verification status must be independent of severity. Never present uncalibrated model confidence as a probability of correctness.

## 6. Suggested stack and architecture

Use existing repository choices if suitable; otherwise adopt:

- Frontend: Next.js, TypeScript, Tailwind CSS, accessible component library; PDF.js for PDF viewing.
- DOCX: evaluate native editor integration (e.g. ONLYOFFICE) versus a limited source-preserving editor. Validate licensing, deployment cost and exact anchor/edit APIs before committing. Do not assume TipTap HTML round-trips complex Word files faithfully.
- Backend: Python, FastAPI, Pydantic, SQLAlchemy and Alembic.
- Parsing: OOXML/python-docx for Word; PDF extraction library and optional GROBID for scientific structure. Check commercial licenses (including PDF libraries) before selection.
- Persistence: PostgreSQL, S3-compatible object storage; local filesystem adapter for development.
- Jobs: Redis plus a worker queue with retries, timeouts, cancellation and idempotency.
- AI: provider abstraction with optional API-based LLM, structured outputs, bounded context, token budgets and no AI dependency for deterministic checks. Use a mock provider only in tests/demo mode and label it.
- Deployment: Docker Compose for local development; production-ready configuration documented separately.

Keep frontend, API, worker, parsers, detectors, storage and export modules separated. Avoid microservices beyond what the MVP needs. Suggested repository layout:

```text
apps/web/
services/api/
services/api/manuproof/{parsers,detectors,verification,editing,exports,storage,jobs}/
tests/{unit,integration,e2e,fixtures}/
infra/
docs/
.env.example
compose.yaml
README.md
```

## 7. Data and API contracts

Model users, projects, manuscripts, immutable document versions, audit runs, findings, evidence anchors, edit operations, exports and usage records. Enforce ownership on every resource. Store audit results against a specific version, not a mutable document.

Implement documented endpoints (adapt naming to repository conventions):

- `POST /manuscripts` — upload and create project/document.
- `GET /manuscripts/{id}` — metadata and current version.
- `GET /manuscripts/{id}/versions` — history.
- `POST /manuscripts/{id}/audits` — enqueue audit for a version.
- `GET /audits/{id}` — progress and status.
- `GET /audits/{id}/issues` — paginated/filterable findings.
- `POST /issues/{id}/resolve` — apply/dismiss/review with version precondition.
- `POST /manuscripts/{id}/edits` — validated manual patch.
- `POST /manuscripts/{id}/exports` — generate export for selected version.
- `GET /exports/{id}` — status and authorized download.
- `DELETE /manuscripts/{id}` — delete according to documented retention policy.

Return meaningful validation errors, conflict responses and retryable job failures. Use OpenAPI and typed frontend clients. Never expose raw storage paths or other users' files.

## 8. Security, privacy and operations

Use authentication, per-resource authorization, secure cookies/token handling, CSRF protection where applicable, rate limits, quotas, safe filenames, upload limits and signed short-lived download URLs. Isolate parsing/conversion workers with restricted filesystem/network access, CPU/memory/time limits; disable macros and external document fetches. Sanitize rendered content and prevent prompt injection from manuscripts. Do not log manuscript text, credentials or sensitive content. Encrypt production traffic and storage; document retention, deletion and backup limitations. Require explicit disclosure/consent before sending unpublished text to external AI providers; allow deterministic-only auditing. Store secrets in environment variables, never Git. Implement job observability without exposing content.

## 9. Monetization (initial hypotheses)

Design entitlements independently of payment providers. Free: limited audit and preview; single manuscript: $9.99; researcher: $19/month with five audits; lab: $79/month with thirty audits. Make limits configurable. Do not hide already-applied user edits behind an unexpected paywall. Track page/token consumption and cost per audit. Implement a development billing stub; production payment integration is deferred until merchant eligibility, payout support in Bangladesh, tax and provider terms are verified. Never simulate successful real payments.

## 10. Testing and quality gates

Create synthetic and appropriately licensed open-access fixtures with known issues and clean controls. Include IEEE-style two-column PDF, DOCX with tables/images/equations, multiple citation styles, supplementary figures, Unicode, repeated text and malformed uploads. Test exact anchors, ambiguous metrics, citation API failures, stale versions, undo, export fidelity, cross-user access, prompt injection, job retry and deletion. Measure precision, recall, localization accuracy, correction correctness, false positives, latency and cost per audit. Report actual measurements, not invented numbers. Target high precision (initial goal ≥90% on a documented held-out benchmark for verified findings); report per-detector results and limitations. Test that unchanged DOCX elements remain intact and PDF annotations align across zoom/rotation. Include end-to-end upload → audit → review → edit → export tests.

## 11. Implementation milestones

1. **Foundation:** inspect repository, document architectural decisions, scaffold services, database migrations, local startup and test fixtures.
2. **Document ingestion:** real DOCX/PDF parsing, canonical model, exact anchors, immutable storage and job progress.
3. **Audit vertical slice:** implement citation, figure/table and placeholder checks with real findings; add evidence verification and unit tests.
4. **Editorial workspace:** render actual uploaded documents, synchronized issue selection, review actions, versioned edits and undo.
5. **Exports:** revised DOCX, clean PDF for supported DOCX inputs, annotated original PDF and audit report; test preservation.
6. **Advanced MVP checks:** DOI metadata, abbreviation and context-aware numerical checks, optional LLM reasoning and re-audit.
7. **Hardening:** security tests, accessibility, performance, quotas, privacy controls, deployment documentation and pilot readiness.

Deliver each milestone as a runnable increment. Do not build advanced collaboration, a custom full Word engine, LaTeX compilation or institutional billing before the core workflow is validated. A narrow pilot may take several weeks; do not treat that as a guaranteed deadline.

## 12. Codex execution instructions

Begin by inspecting the repository and writing `docs/IMPLEMENTATION_PLAN.md` with existing state, proposed architecture, dependency/licensing risks, milestones and acceptance tests. Then implement the first working vertical slice, continuing through milestones as the environment allows. Make reasonable reversible decisions without repeatedly asking for approval; ask only when blocked by essential credentials, destructive changes, paid services or material architectural trade-offs. Do not install paid dependencies or deploy externally without approval. Keep changes focused and maintain a progress checklist in the plan.

Run relevant lint, type checks, migrations, unit/integration tests and browser end-to-end tests where available. Inspect the actual rendered workspace at desktop and mobile widths. Fix failures or explicitly report blockers. Provide `.env.example`, seed/demo fixtures, local setup commands and README instructions. Do not expose secrets or overwrite unrelated files.

At the end of each implementation session report: what was implemented, files changed, commands to run, tests actually executed and results, known limitations, decisions made and the next milestone. Clearly distinguish real functionality from placeholders.

**Definition of done for the pilot:** A user can upload a real supported manuscript, receive evidence-backed findings at exact locations, navigate and review them, make supported author-approved edits, re-audit the revised version and download the appropriate output without corrupting the original. The application must be runnable locally and have automated tests for that workflow.
