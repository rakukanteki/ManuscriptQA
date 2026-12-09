"""Authenticated manuscript metadata and upload endpoints."""

import logging
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from manuproof.config import settings
from manuproof.dependencies import get_current_user, get_db, get_engine
from manuproof.errors import APIError
from manuproof.ingestion import parse_staged_file, stage_upload
from manuproof.models import DocumentVersion, Manuscript, ProcessingJob, Project, User
from manuproof.schemas import (
    ManuscriptListResponse,
    ManuscriptResponse,
    ProcessingResponse,
    VersionResponse,
)
from manuproof.storage import delete_original, original_path, store_original

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/manuscripts", tags=["manuscripts"])
AuthUser = Annotated[User, Depends(get_current_user)]
DbSession = Annotated[Session, Depends(get_db)]


def _owned_manuscript(db: Session, user: User, manuscript_id: uuid.UUID) -> Manuscript:
    manuscript = db.scalar(
        select(Manuscript).join(Project).where(
            Manuscript.id == manuscript_id,
            Project.owner_user_id == user.id,
            Manuscript.deleted_at.is_(None),
        )
    )
    if manuscript is None:
        raise APIError(404, "manuscript_not_found", "Manuscript not found")
    return manuscript


def _response(db: Session, manuscript: Manuscript) -> ManuscriptResponse:
    version = db.scalar(
        select(DocumentVersion).where(DocumentVersion.manuscript_id == manuscript.id)
        .order_by(DocumentVersion.version_number.desc()).limit(1)
    )
    if version is None:
        raise APIError(500, "missing_version", "Manuscript metadata is incomplete")
    job = db.scalar(
        select(ProcessingJob).where(ProcessingJob.document_version_id == version.id, ProcessingJob.kind == "parse")
        .order_by(ProcessingJob.created_at.desc(), ProcessingJob.id.desc()).limit(1)
    )
    return ManuscriptResponse(
        id=manuscript.id, project_id=manuscript.project_id,
        original_filename=manuscript.original_filename, input_format=manuscript.input_format,
        created_at=manuscript.created_at, current_version_id=version.id,
        version_number=version.version_number, sha256=version.sha256,
        processing_status=job.status if job else "not_started",
        processing_job_id=job.id if job else None,
    )


def _default_project(db: Session, user: User) -> Project:
    project = db.scalar(select(Project).where(Project.owner_user_id == user.id).order_by(Project.created_at, Project.id).limit(1))
    if project is not None:
        return project
    project_id = uuid.uuid5(uuid.NAMESPACE_URL, f"manuproof:default-project:{user.id}")
    db.execute(
        pg_insert(Project).values(id=project_id, owner_user_id=user.id, name="My manuscripts")
        .on_conflict_do_nothing(index_elements=[Project.id])
    )
    project = db.get(Project, project_id)
    if project is None:
        raise APIError(500, "project_initialization_failed", "Default project initialization failed")
    return project


def _committed_manuscript_exists(manuscript_id: uuid.UUID) -> bool | None:
    try:
        with Session(get_engine()) as check_db:
            return check_db.get(Manuscript, manuscript_id) is not None
    except SQLAlchemyError:
        return None


@router.post("", response_model=ManuscriptResponse, status_code=201, summary="Upload a PDF or DOCX manuscript")
async def upload_manuscript(
    user: AuthUser,
    db: DbSession,
    file: Annotated[UploadFile, File(description="Text-based PDF or DOCX, up to the configured size limit")],
    project_id: Annotated[uuid.UUID | None, Form()] = None,
):
    if project_id is not None:
        project = db.scalar(select(Project).where(Project.id == project_id, Project.owner_user_id == user.id))
        if project is None:
            raise APIError(404, "project_not_found", "Project not found")
    else:
        project = None

    staged = await stage_upload(file, settings)
    manuscript_id = uuid.uuid4()
    stored = False
    commit_attempted = False
    try:
        parsed = await run_in_threadpool(parse_staged_file, staged)
        storage_key = await run_in_threadpool(store_original, settings, manuscript_id, staged, parsed)
        stored = True
        if project is None:
            project = _default_project(db, user)
        manuscript = Manuscript(
            id=manuscript_id, project_id=project.id,
            original_filename=staged.filename, input_format=staged.file_format,
            original_storage_key=storage_key,
        )
        db.add(manuscript)
        db.flush()
        version = DocumentVersion(
            manuscript_id=manuscript_id, version_number=1, created_by_user_id=user.id,
            storage_key=storage_key, sha256=staged.sha256,
        )
        db.add(version)
        db.flush()
        job = ProcessingJob(
            document_version_id=version.id, kind="parse", status="failed" if parsed.get("requires_ocr") else "succeeded",
            attempt_count=1, idempotency_key=f"initial-parse:{version.id}",
            error_code="ocr_required" if parsed.get("requires_ocr") else None,
            finished_at=datetime.now(UTC),
        )
        db.add(job)
        db.flush()
        response = _response(db, manuscript)
        commit_attempted = True
        db.commit()
    except Exception:
        db.rollback()
        if stored:
            exists = _committed_manuscript_exists(manuscript_id) if commit_attempted else False
            if exists is False:
                try:
                    await run_in_threadpool(delete_original, settings, manuscript_id)
                except OSError:
                    logger.error("Failed to clean up uncommitted upload id=%s", manuscript_id)
            else:
                logger.warning("Upload outcome uncertain; retained original id=%s", manuscript_id)
        raise
    finally:
        staged.path.unlink(missing_ok=True)
    logger.info("Manuscript ingested id=%s format=%s size=%s", manuscript_id, staged.file_format, staged.size_bytes)
    return response


@router.get("", response_model=ManuscriptListResponse, summary="List your manuscripts")
def list_manuscripts(
    user: AuthUser,
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    predicate = (Project.owner_user_id == user.id, Manuscript.deleted_at.is_(None))
    total = db.scalar(select(func.count()).select_from(Manuscript).join(Project).where(*predicate)) or 0
    manuscripts = db.scalars(
        select(Manuscript).join(Project).where(*predicate)
        .order_by(Manuscript.created_at.desc(), Manuscript.id.desc())
        .limit(limit).offset(offset)
    ).all()
    return ManuscriptListResponse(items=[_response(db, item) for item in manuscripts], total=total, limit=limit, offset=offset)


@router.get("/{manuscript_id}", response_model=ManuscriptResponse, summary="Retrieve manuscript metadata")
def get_manuscript(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    return _response(db, _owned_manuscript(db, user, manuscript_id))


@router.get("/{manuscript_id}/versions", response_model=list[VersionResponse], summary="List immutable versions")
def list_versions(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    _owned_manuscript(db, user, manuscript_id)
    versions = db.scalars(select(DocumentVersion).where(DocumentVersion.manuscript_id == manuscript_id).order_by(DocumentVersion.version_number)).all()
    return [VersionResponse(id=v.id, version_number=v.version_number, sha256=v.sha256, created_at=v.created_at) for v in versions]


@router.get("/{manuscript_id}/processing", response_model=ProcessingResponse, summary="Get ingestion processing status")
def get_processing(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    response = _response(db, manuscript)
    if response.processing_job_id is None:
        raise APIError(404, "processing_not_found", "Processing job not found")
    job = db.get(ProcessingJob, response.processing_job_id)
    return ProcessingResponse(job_id=job.id, kind=job.kind, status=job.status, attempt_count=job.attempt_count, error_code=job.error_code, finished_at=job.finished_at)


@router.get("/{manuscript_id}/file", summary="View or download the immutable original")
def get_original_file(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession, download: bool = False):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    path = original_path(settings, manuscript.id, manuscript.input_format)
    if not path.is_file():
        raise APIError(503, "original_unavailable", "The stored original is unavailable")
    media_type = "application/pdf" if manuscript.input_format == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    disposition = "attachment" if download or manuscript.input_format == "docx" else "inline"
    response = FileResponse(path, media_type=media_type, filename=manuscript.original_filename, content_disposition_type=disposition)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@router.delete("/{manuscript_id}", status_code=204, summary="Delete a manuscript and its local files")
def delete_manuscript(manuscript_id: uuid.UUID, user: AuthUser, db: DbSession):
    manuscript = _owned_manuscript(db, user, manuscript_id)
    # Commit first so a database failure cannot leave a visible record without
    # its original. A crash after commit can leave an orphan for reconciliation.
    db.delete(manuscript)
    db.commit()
    try:
        delete_original(settings, manuscript_id)
    except OSError as exc:
        logger.error("Local cleanup failed after deletion id=%s type=%s", manuscript_id, type(exc).__name__)
        raise APIError(500, "storage_cleanup_failed", "Metadata was deleted, but local file cleanup failed") from exc
    logger.info("Manuscript deleted id=%s", manuscript_id)
