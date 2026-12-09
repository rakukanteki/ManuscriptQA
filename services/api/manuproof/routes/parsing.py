"""Owned, version-scoped structured parsing endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from manuproof.config import settings
from manuproof.dependencies import get_current_user, get_db
from manuproof.errors import APIError
from manuproof.models import (
    DocumentExtraction,
    DocumentVersion,
    Manuscript,
    ProcessingJob,
    User,
)
from manuproof.parsing.anchors import anchor_for
from manuproof.parsing.jobs import create_parse_job, get_parse_job, retry_parse_job
from manuproof.parsing.models import (
    BibliographyEntry,
    Citation,
    ExtractionWarning,
    Section,
    SourceAnchor,
    StructuredDocument,
)
from manuproof.parsing.orchestrator import source_checksum
from manuproof.parsing.storage import load_document
from manuproof.routes.manuscripts import _owned_manuscript
from manuproof.schemas import ExtractionSummaryResponse, ParseJobResponse
from manuproof.storage import original_path

router = APIRouter(prefix="/manuscripts/{manuscript_id}", tags=["structured parsing"])
AuthUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[Session, Depends(get_db)]


def _version(db: Session, manuscript: Manuscript) -> DocumentVersion:
    version = db.scalar(select(DocumentVersion).where(DocumentVersion.manuscript_id == manuscript.id).order_by(DocumentVersion.version_number.desc()).limit(1))
    if version is None:
        raise APIError(500, "missing_version", "Manuscript version is unavailable")
    return version


def _extraction(db: Session, version: DocumentVersion) -> DocumentExtraction | None:
    return db.scalar(select(DocumentExtraction).where(DocumentExtraction.document_version_id == version.id))


def _job_response(job: ProcessingJob | None, extraction: DocumentExtraction | None) -> ParseJobResponse:
    if job is None:
        return ParseJobResponse(job_id=None, status="not_started", extraction_available=extraction is not None)
    return ParseJobResponse(
        job_id=job.id, status=job.status, stage=job.stage,
        progress_percent=job.progress_percent, attempt_count=job.attempt_count,
        error_code=job.error_code, started_at=job.started_at, finished_at=job.finished_at,
        extraction_available=extraction is not None,
    )


def _document(db: Session, manuscript: Manuscript, version: DocumentVersion):
    extraction = _extraction(db, version)
    if extraction is None:
        raise APIError(404, "extraction_not_found", "Structured extraction has not been produced")
    if extraction.source_sha256 != version.sha256:
        raise APIError(409, "stale_extraction", "Extraction does not match the current document version")
    try:
        if source_checksum(original_path(settings, manuscript.id, manuscript.input_format)) != version.sha256:
            raise APIError(409, "stale_source", "The stored original has changed; source anchors need revalidation")
    except OSError:
        raise APIError(503, "original_unavailable", "The stored original is unavailable") from None
    try:
        document = load_document(manuscript.id, version.id)
    except (OSError, ValueError):
        raise APIError(503, "extraction_unavailable", "Stored structured extraction is unavailable") from None
    if document.source_sha256 != version.sha256 or document.document_version_id != version.id:
        raise APIError(409, "stale_extraction", "Extraction does not match the current document version")
    return document


@router.post("/parse", response_model=ParseJobResponse, status_code=202, summary="Start structured parsing")
def start_parsing(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    version = _version(db, manuscript)
    job = get_parse_job(db, version.id)
    if job and job.status == "failed":
        raise APIError(409, "parse_retry_required", "Parsing failed; use the retry endpoint")
    job = create_parse_job(db, version.id)
    return _job_response(job, _extraction(db, version))


@router.post("/parse/retry", response_model=ParseJobResponse, status_code=202, summary="Retry a failed structured parse")
def retry_parsing(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    version = _version(db, manuscript)
    job = get_parse_job(db, version.id)
    if job is None or job.status != "failed":
        raise APIError(409, "parse_not_failed", "Only a failed parsing job can be retried")
    return _job_response(retry_parse_job(db, job), _extraction(db, version))


@router.get("/parse", response_model=ParseJobResponse, summary="Get structured parsing status")
def parse_status(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    version = _version(db, manuscript)
    return _job_response(get_parse_job(db, version.id), _extraction(db, version))


@router.get("/extraction", response_model=StructuredDocument, summary="Get the structured document")
def get_extraction(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    return _document(db, manuscript, _version(db, manuscript))


@router.get("/extraction/summary", response_model=ExtractionSummaryResponse, summary="Get extraction statistics")
def extraction_summary(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    version = _version(db, manuscript)
    extraction = _extraction(db, version)
    if extraction is None:
        raise APIError(404, "extraction_not_found", "Structured extraction has not been produced")
    return ExtractionSummaryResponse(document_version_id=version.id, parser_name=extraction.parser_name, parser_version=extraction.parser_version, schema_version=extraction.schema_version, summary=extraction.summary)


@router.get("/extraction/sections", response_model=list[Section], summary="Get detected sections")
def extraction_sections(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    return _document(db, manuscript, _version(db, manuscript)).sections


@router.get("/extraction/citations", response_model=list[Citation], summary="Get citation occurrences")
def extraction_citations(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    return _document(db, manuscript, _version(db, manuscript)).citations


@router.get("/extraction/references", response_model=list[BibliographyEntry], summary="Get bibliography entries")
def extraction_references(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    return _document(db, manuscript, _version(db, manuscript)).bibliography


@router.get("/extraction/warnings", response_model=list[ExtractionWarning], summary="Get extraction warnings")
def extraction_warnings(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    return _document(db, manuscript, _version(db, manuscript)).warnings


@router.get("/extraction/anchor", response_model=SourceAnchor, summary="Resolve an exact source span")
def extraction_anchor(
    manuscript_id: uuid.UUID, user: AuthUser, db: DbSession,
    block_id: Annotated[str, Query(min_length=1, max_length=128)],
    start: Annotated[int, Query(ge=0)], end: Annotated[int, Query(gt=0)],
):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    document = _document(db, manuscript, _version(db, manuscript))
    block = next((item for item in document.blocks if item.id == block_id), None)
    if block is None:
        raise APIError(404, "block_not_found", "Source block was not found")
    try:
        return anchor_for(block, start, end)
    except ValueError:
        raise APIError(422, "invalid_anchor_span", "Source offsets are outside the selected block") from None
