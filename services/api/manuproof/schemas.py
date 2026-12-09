"""Typed public responses. Internal storage paths never appear here."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    status: str
    services: dict[str, str] | None = None


class ManuscriptResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    project_id: UUID
    original_filename: str
    input_format: str
    created_at: datetime
    current_version_id: UUID
    version_number: int
    sha256: str
    processing_status: str
    processing_job_id: UUID | None


class ManuscriptListResponse(BaseModel):
    items: list[ManuscriptResponse]
    total: int
    limit: int
    offset: int


class VersionResponse(BaseModel):
    id: UUID
    version_number: int
    sha256: str
    created_at: datetime


class ProcessingResponse(BaseModel):
    job_id: UUID
    kind: str
    status: str
    attempt_count: int
    error_code: str | None
    finished_at: datetime | None


class ParseJobResponse(BaseModel):
    job_id: UUID | None
    status: str
    stage: str | None = None
    progress_percent: int = 0
    attempt_count: int = 0
    error_code: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    extraction_available: bool = False


class ExtractionSummaryResponse(BaseModel):
    document_version_id: UUID
    parser_name: str
    parser_version: str
    schema_version: str
    summary: dict
