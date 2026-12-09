"""PostgreSQL-owned structured-parse jobs with Redis wakeup hints."""

import logging
import uuid
from datetime import UTC, datetime

import redis
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from manuproof.database import redis_url
from manuproof.models import ProcessingJob
from manuproof.parsing import PARSER_VERSION

logger = logging.getLogger(__name__)
WAKEUP_QUEUE = "manuproof:structured-parse:wakeup"


def job_key(version_id: uuid.UUID) -> str:
    return f"structured-parse:{version_id}:{PARSER_VERSION}"


def get_parse_job(db: Session, version_id: uuid.UUID) -> ProcessingJob | None:
    return db.scalar(select(ProcessingJob).where(ProcessingJob.idempotency_key == job_key(version_id)))


def create_parse_job(db: Session, version_id: uuid.UUID) -> ProcessingJob:
    job = get_parse_job(db, version_id)
    if job is not None:
        return job
    result = db.execute(
        pg_insert(ProcessingJob).values(
            id=uuid.uuid4(), document_version_id=version_id, kind="structured_parse",
            status="queued", attempt_count=0, idempotency_key=job_key(version_id),
            stage="queued", progress_percent=0,
        ).on_conflict_do_nothing(index_elements=[ProcessingJob.idempotency_key])
    )
    db.commit()
    job = get_parse_job(db, version_id)
    if job is None:
        raise RuntimeError("Parse job could not be created")
    if result.rowcount:
        wake_worker(job.id)
    return job


def retry_parse_job(db: Session, job: ProcessingJob) -> ProcessingJob:
    if job.status != "failed":
        return job
    job.status = "queued"
    job.stage = "queued"
    job.progress_percent = 0
    job.attempt_count = 0
    job.error_code = None
    job.finished_at = None
    job.started_at = None
    job.heartbeat_at = None
    db.commit()
    db.refresh(job)
    wake_worker(job.id)
    return job


def wake_worker(job_id: uuid.UUID) -> None:
    try:
        client = redis.Redis.from_url(redis_url(), socket_connect_timeout=1, socket_timeout=1)
        try:
            client.lpush(WAKEUP_QUEUE, str(job_id))
        finally:
            client.close()
    except redis.RedisError as exc:
        # The committed PostgreSQL row is the durable queue; a worker also polls it.
        logger.warning("parse wakeup unavailable job_id=%s error_type=%s", job_id, type(exc).__name__)


def advance_job(db: Session, job: ProcessingJob, stage: str, progress: int) -> None:
    job.stage = stage
    job.progress_percent = progress
    job.heartbeat_at = datetime.now(UTC)
    db.commit()
