"""Local Redis-woken, PostgreSQL-durable extraction worker.

Each parse runs in a spawned child process so a timeout can terminate it on
Windows. Redis is only a wakeup hint; queued PostgreSQL jobs survive restarts.
"""

import logging
import multiprocessing
import os
import time
import uuid
from datetime import UTC, datetime, timedelta

import redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from manuproof.config import settings
from manuproof.database import redis_url
from manuproof.dependencies import get_engine
from manuproof.models import (
    DocumentExtraction,
    DocumentVersion,
    Manuscript,
    ProcessingJob,
)
from manuproof.parsing.jobs import WAKEUP_QUEUE, advance_job
from manuproof.parsing.orchestrator import extract_document
from manuproof.parsing.storage import save_document
from manuproof.storage import original_path

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


def parse_timeout() -> int:
    value = int(os.getenv("MANUPROOF_PARSE_TIMEOUT_SECONDS", "120"))
    return min(max(value, 10), 900)


def _fail_job(job_id: uuid.UUID, error_code: str, retryable: bool = False) -> None:
    with Session(get_engine()) as db:
        job = db.get(ProcessingJob, job_id)
        if job is None or job.status not in {"running", "queued"}:
            return
        job.error_code = error_code
        job.heartbeat_at = datetime.now(UTC)
        if retryable and job.attempt_count < MAX_ATTEMPTS:
            job.status = "queued"
            job.stage = "retry_queued"
            job.progress_percent = 0
        else:
            job.status = "failed"
            job.stage = "failed"
            job.finished_at = datetime.now(UTC)
        db.commit()


def process_job(job_id_text: str) -> None:
    """Child entrypoint; no manuscript text is logged or sent over the network."""
    job_id = uuid.UUID(job_id_text)
    try:
        with Session(get_engine()) as db:
            job = db.get(ProcessingJob, job_id)
            if job is None or job.status != "running":
                return
            version = db.get(DocumentVersion, job.document_version_id)
            manuscript = db.get(Manuscript, version.manuscript_id) if version else None
            if version is None or manuscript is None:
                _fail_job(job_id, "source_missing")
                return
            source = original_path(settings, manuscript.id, manuscript.input_format)
            advance_job(db, job, "verifying_source", 10)
            document = extract_document(source, manuscript.input_format, str(manuscript.id), str(version.id), version.sha256)
            advance_job(db, job, "extracted", 75)
            storage_key = save_document(document)
            advance_job(db, job, "persisting", 90)
            summary = {
                "pages": len(document.pages), "blocks": len(document.blocks),
                "sections": len(document.sections), "citations": len(document.citations),
                "references": len(document.bibliography), "figures": len(document.figures),
                "tables": len(document.tables), "equations": len(document.equations),
                "images": len(document.images), "warnings": len(document.warnings),
                "requires_ocr": document.quality.requires_ocr,
            }
            extraction = db.scalar(select(DocumentExtraction).where(DocumentExtraction.document_version_id == version.id))
            if extraction is None:
                extraction = DocumentExtraction(document_version_id=version.id, parser_name=document.parser_name, parser_version=document.parser_version, schema_version=document.schema_version, source_sha256=version.sha256, storage_key=storage_key, summary=summary)
                db.add(extraction)
            else:
                extraction.parser_name = document.parser_name
                extraction.parser_version = document.parser_version
                extraction.schema_version = document.schema_version
                extraction.source_sha256 = version.sha256
                extraction.storage_key = storage_key
                extraction.summary = summary
            job.status = "failed" if document.quality.requires_ocr else "succeeded"
            job.error_code = "ocr_required" if document.quality.requires_ocr else None
            job.stage = "requires_ocr" if document.quality.requires_ocr else "completed"
            job.progress_percent = 100
            job.finished_at = datetime.now(UTC)
            job.heartbeat_at = job.finished_at
            db.commit()
    except Exception as exc:  # noqa: BLE001 - worker boundary must persist all parser failures
        logger.error("parse job failed job_id=%s type=%s", job_id, type(exc).__name__)
        code = "source_checksum_mismatch" if isinstance(exc, ValueError) and "checksum" in str(exc) else "parse_failed"
        _fail_job(job_id, code)


def _claim_next_job() -> uuid.UUID | None:
    with Session(get_engine()) as db:
        job = db.scalar(
            select(ProcessingJob).where(ProcessingJob.kind == "structured_parse", ProcessingJob.status == "queued")
            .order_by(ProcessingJob.created_at, ProcessingJob.id).with_for_update(skip_locked=True).limit(1)
        )
        if job is None:
            return None
        job.status = "running"
        job.stage = "starting"
        job.progress_percent = 5
        job.attempt_count += 1
        job.started_at = datetime.now(UTC)
        job.heartbeat_at = job.started_at
        job.finished_at = None
        db.commit()
        return job.id


def reconcile_stale_jobs(job_id: uuid.UUID | None = None) -> int:
    cutoff = datetime.now(UTC) - timedelta(seconds=parse_timeout() + 30)
    recovered = 0
    with Session(get_engine()) as db:
        query = select(ProcessingJob).where(ProcessingJob.kind == "structured_parse", ProcessingJob.status == "running")
        if job_id is not None:
            query = query.where(ProcessingJob.id == job_id)
        jobs = db.scalars(query).all()
        for job in jobs:
            last_seen = job.heartbeat_at or job.started_at or job.created_at
            if last_seen < cutoff:
                job.status = "queued" if job.attempt_count < MAX_ATTEMPTS else "failed"
                job.stage = "recovered" if job.status == "queued" else "failed"
                job.error_code = "worker_interrupted"
                job.progress_percent = 0 if job.status == "queued" else job.progress_percent
                job.finished_at = datetime.now(UTC) if job.status == "failed" else None
                recovered += 1
        if recovered:
            db.commit()
    return recovered


def run_once() -> bool:
    job_id = _claim_next_job()
    if job_id is None:
        return False
    process = multiprocessing.get_context("spawn").Process(target=process_job, args=(str(job_id),))
    try:
        process.start()
    except OSError as exc:
        logger.error("parse worker child failed to start job_id=%s type=%s", job_id, type(exc).__name__)
        _fail_job(job_id, "worker_start_failed", retryable=True)
        return True
    deadline = time.monotonic() + parse_timeout()
    while process.is_alive() and time.monotonic() < deadline:
        process.join(timeout=2)
        with Session(get_engine()) as db:
            job = db.get(ProcessingJob, job_id)
            if job and job.status == "running":
                job.heartbeat_at = datetime.now(UTC)
                db.commit()
    if process.is_alive():
        process.terminate()
        process.join(timeout=5)
        _fail_job(job_id, "parse_timeout", retryable=True)
    else:
        with Session(get_engine()) as db:
            job = db.get(ProcessingJob, job_id)
            if job and job.status == "running":
                _fail_job(job_id, "worker_exit", retryable=True)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s level=%(levelname)s logger=%(name)s %(message)s")
    logger.info("structured parser worker started")
    client = redis.Redis.from_url(redis_url(), socket_connect_timeout=2, socket_timeout=3)
    try:
        while True:
            recovered = reconcile_stale_jobs()
            if recovered:
                logger.warning("recovered stale parse jobs count=%s", recovered)
            if run_once():
                continue
            try:
                client.brpop(WAKEUP_QUEUE, timeout=2)
            except redis.RedisError as exc:
                logger.warning("Redis wakeup unavailable type=%s", type(exc).__name__)
                time.sleep(2)
    except KeyboardInterrupt:
        logger.info("structured parser worker stopped")
    finally:
        client.close()


if __name__ == "__main__":
    main()
