"""Tests against the running local Compose services."""

import uuid
from decimal import Decimal

import pytest
import redis
from manuproof.database import make_engine, redis_url
from manuproof.models import (
    AuditRun,
    DocumentVersion,
    EditOperation,
    EvidenceAnchor,
    Export,
    Finding,
    Manuscript,
    ProcessingJob,
    Project,
    UsageRecord,
    User,
)
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session


@pytest.fixture(scope="module")
def engine():
    engine = make_engine()
    yield engine
    engine.dispose()


def test_postgres_connection_and_migration(engine):
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT 1")) == 1
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "9f29c8b12025"
        assert connection.scalar(text("SHOW server_version")).startswith("17.")
    assert len(inspect(engine).get_table_names()) == 13  # 11 core tables + extraction + Alembic


def test_redis_authenticated_connection():
    client = redis.Redis.from_url(redis_url(), decode_responses=True)
    key = f"manuproof:test:{uuid.uuid4()}"
    try:
        assert client.ping() is True
        assert client.info("server")["redis_version"].startswith("7.")
        assert client.set(key, "connected", ex=30) is True
        assert client.get(key) == "connected"
    finally:
        client.delete(key)
        client.close()


def test_editorial_record_graph(engine):
    # Roll back synthetic data so local development stays clean.
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            with Session(connection) as session:
                user = User(email=f"test-{uuid.uuid4()}@example.invalid", password_hash="test-only-hash")
                session.add(user)
                session.flush()
                project = Project(owner_user_id=user.id, name="Synthetic paper")
                session.add(project)
                session.flush()
                manuscript = Manuscript(project_id=project.id, original_filename="sample.docx", input_format="docx", original_storage_key="originals/sample.docx")
                session.add(manuscript)
                session.flush()
                version = DocumentVersion(manuscript_id=manuscript.id, version_number=1, created_by_user_id=user.id, storage_key="versions/sample-v1.docx", sha256="0" * 64)
                session.add(version)
                session.flush()
                job = ProcessingJob(document_version_id=version.id, kind="audit", idempotency_key=str(uuid.uuid4()))
                session.add(job)
                session.flush()
                audit = AuditRun(document_version_id=version.id, job_id=job.id, rule_set_version="1.0")
                session.add(audit)
                session.flush()
                finding = Finding(audit_run_id=audit.id, detector="placeholder", detector_version="1.0", category="unfinished_text", severity="minor", verification_status="verified", explanation="A TODO marker remains.")
                session.add(finding)
                session.flush()
                anchor = EvidenceAnchor(finding_id=finding.id, role="source", ordinal=0, block_id="p_001", start_offset=0, end_offset=4, quote="TODO", page_number=1, bounding_boxes=[])
                edit = EditOperation(manuscript_id=manuscript.id, source_version_id=version.id, author_user_id=user.id, finding_id=finding.id, block_id="p_001", start_offset=0, end_offset=4, expected_text="TODO", replacement_text="Done")
                export = Export(document_version_id=version.id, requested_by_user_id=user.id, kind="audit_report")
                usage = UsageRecord(user_id=user.id, audit_run_id=audit.id, metric="pages_audited", quantity=Decimal(1), unit="page")
                session.add_all([anchor, edit, export, usage])
                session.flush()
                assert session.scalar(select(Finding).where(Finding.id == finding.id)).status == "open"
                assert session.scalar(select(EvidenceAnchor).where(EvidenceAnchor.finding_id == finding.id)).quote == "TODO"
                assert session.scalar(select(UsageRecord).where(UsageRecord.user_id == user.id)).quantity == Decimal("1.0000")
        finally:
            transaction.rollback()


def test_database_rejects_invalid_format(engine):
    with engine.connect() as connection:
        transaction = connection.begin()
        try:
            with Session(connection) as session:
                user = User(email=f"test-{uuid.uuid4()}@example.invalid", password_hash="test-only-hash")
                session.add(user)
                session.flush()
                project = Project(owner_user_id=user.id, name="Invalid format check")
                session.add(project)
                session.flush()
                savepoint = session.begin_nested()
                session.add(Manuscript(project_id=project.id, original_filename="bad.exe", input_format="exe", original_storage_key="none"))
                with pytest.raises(IntegrityError):
                    session.flush()
                savepoint.rollback()
        finally:
            transaction.rollback()
