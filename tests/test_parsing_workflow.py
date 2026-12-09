"""Live PostgreSQL/Redis integration for durable asynchronous extraction."""

import hashlib
import io
import time
import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from manuproof.config import settings
from manuproof.dependencies import get_engine
from manuproof.main import app
from manuproof.models import DocumentExtraction, DocumentVersion, ProcessingJob
from manuproof.parsing import worker
from manuproof.parsing.worker import run_once
from manuproof.storage import original_path
from reportlab.pdfgen import canvas
from sqlalchemy import select
from sqlalchemy.orm import Session

from tests.test_parsing import structured_docx, two_column_pdf

HEADERS = {"X-API-Key": settings.api_key}


def _upload(client: TestClient, name: str, data: bytes, mime: str) -> str:
    response = client.post("/manuscripts", headers=HEADERS, files={"file": (name, data, mime)})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _await_parse(client: TestClient, manuscript_id: str) -> dict:
    # An independently running development worker may claim the job first.
    run_once()
    for _ in range(40):
        response = client.get(f"/manuscripts/{manuscript_id}/parse", headers=HEADERS)
        assert response.status_code == 200
        status = response.json()
        if status["status"] in {"succeeded", "failed"}:
            return status
        time.sleep(0.25)
    raise AssertionError("Structured parse job did not complete")


def test_pdf_parse_job_api_and_persistence():
    data = two_column_pdf()
    with TestClient(app) as client:
        manuscript_id = _upload(client, "structured.pdf", data, "application/pdf")
        try:
            start = client.post(f"/manuscripts/{manuscript_id}/parse", headers=HEADERS)
            assert start.status_code == 202, start.text
            job_id = start.json()["job_id"]
            duplicate = client.post(f"/manuscripts/{manuscript_id}/parse", headers=HEADERS)
            assert duplicate.status_code == 202 and duplicate.json()["job_id"] == job_id
            assert client.get(f"/manuscripts/{manuscript_id}/parse", headers=HEADERS).json()["status"] in {"queued", "running", "succeeded"}
            _await_parse(client, manuscript_id)
            status = client.get(f"/manuscripts/{manuscript_id}/parse", headers=HEADERS)
            assert status.status_code == 200 and status.json()["status"] == "succeeded", status.text
            assert status.json()["progress_percent"] == 100
            result = client.get(f"/manuscripts/{manuscript_id}/extraction", headers=HEADERS)
            assert result.status_code == 200, result.text
            document = result.json()
            assert document["schema_version"] == "1.0"
            assert document["source_sha256"] == hashlib.sha256(data).hexdigest()
            assert document["quality"]["detected_double_column_pages"] == 1
            assert client.get(f"/manuscripts/{manuscript_id}/extraction/sections", headers=HEADERS).status_code == 200
            assert client.get(f"/manuscripts/{manuscript_id}/extraction/citations", headers=HEADERS).status_code == 200
            assert client.get(f"/manuscripts/{manuscript_id}/extraction/references", headers=HEADERS).status_code == 200
            assert client.get(f"/manuscripts/{manuscript_id}/extraction/summary", headers=HEADERS).json()["summary"]["citations"] >= 2
            citation = document["citations"][0]
            anchor = citation["anchor"]
            resolved = client.get(f"/manuscripts/{manuscript_id}/extraction/anchor", headers=HEADERS, params={"block_id": anchor["block_id"], "start": anchor["start_offset"], "end": anchor["end_offset"]})
            assert resolved.status_code == 200 and resolved.json()["quote"] == anchor["quote"]
            source = original_path(settings, uuid.UUID(manuscript_id), "pdf")
            source.write_bytes(data + b"\n")
            try:
                stale = client.get(f"/manuscripts/{manuscript_id}/extraction/anchor", headers=HEADERS, params={"block_id": anchor["block_id"], "start": anchor["start_offset"], "end": anchor["end_offset"]})
                assert stale.status_code == 409 and stale.json()["error"]["code"] == "stale_source"
            finally:
                source.write_bytes(data)
            with Session(get_engine()) as db:
                version_id = uuid.UUID(document["document_version_id"])
                record = db.scalar(select(DocumentExtraction).where(DocumentExtraction.document_version_id == version_id))
                assert record is not None and record.summary["sections"] >= 2
            assert original_path(settings, uuid.UUID(manuscript_id), "pdf").read_bytes() == data
        finally:
            assert client.delete(f"/manuscripts/{manuscript_id}", headers=HEADERS).status_code == 204


def test_failed_parse_can_retry_after_source_metadata_repair():
    data = structured_docx()
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    with TestClient(app) as client:
        manuscript_id = _upload(client, "retry.docx", data, mime)
        try:
            with Session(get_engine()) as db:
                version = db.scalar(select(DocumentVersion).where(DocumentVersion.manuscript_id == uuid.UUID(manuscript_id)))
                original_sha = version.sha256
                version.sha256 = "0" * 64
                db.commit()
            assert client.post(f"/manuscripts/{manuscript_id}/parse", headers=HEADERS).status_code == 202
            failed = _await_parse(client, manuscript_id)
            assert failed["status"] == "failed" and failed["error_code"] == "source_checksum_mismatch"
            with Session(get_engine()) as db:
                version = db.scalar(select(DocumentVersion).where(DocumentVersion.manuscript_id == uuid.UUID(manuscript_id)))
                version.sha256 = original_sha
                db.commit()
            retry = client.post(f"/manuscripts/{manuscript_id}/parse/retry", headers=HEADERS)
            assert retry.status_code == 202 and retry.json()["status"] in {"queued", "running", "succeeded"}
            _await_parse(client, manuscript_id)
            assert client.get(f"/manuscripts/{manuscript_id}/parse", headers=HEADERS).json()["status"] == "succeeded"
        finally:
            assert client.delete(f"/manuscripts/{manuscript_id}", headers=HEADERS).status_code == 204


def test_scanned_pdf_reports_ocr_required_with_persisted_warning():
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream)
    pdf.rect(30, 30, 100, 100)
    pdf.showPage()
    pdf.save()
    with TestClient(app) as client:
        manuscript_id = _upload(client, "image-only.pdf", stream.getvalue(), "application/pdf")
        try:
            assert client.post(f"/manuscripts/{manuscript_id}/parse", headers=HEADERS).status_code == 202
            status = _await_parse(client, manuscript_id)
            assert status["status"] == "failed" and status["error_code"] == "ocr_required"
            assert status["extraction_available"] is True
            extraction = client.get(f"/manuscripts/{manuscript_id}/extraction", headers=HEADERS).json()
            assert extraction["quality"]["requires_ocr"] is True
            assert any(item["code"] == "ocr_required" for item in extraction["warnings"])
        finally:
            assert client.delete(f"/manuscripts/{manuscript_id}", headers=HEADERS).status_code == 204


def test_timeout_retries_and_stale_job_recovery(monkeypatch):
    with TestClient(app) as client:
        manuscript_id = _upload(client, "recovery.pdf", two_column_pdf(), "application/pdf")
        try:
            with Session(get_engine()) as db:
                version = db.scalar(select(DocumentVersion).where(DocumentVersion.manuscript_id == uuid.UUID(manuscript_id)))
                job = ProcessingJob(
                    document_version_id=version.id, kind="structured_parse", status="running",
                    attempt_count=1, idempotency_key=f"recovery-test:{uuid.uuid4()}",
                    stage="extracting", progress_percent=50,
                    started_at=datetime.now(UTC) - timedelta(hours=1),
                    heartbeat_at=datetime.now(UTC) - timedelta(hours=1),
                )
                db.add(job)
                db.commit()
                job_id = job.id
            assert worker.reconcile_stale_jobs(job_id) == 1
            with Session(get_engine()) as db:
                job = db.get(ProcessingJob, job_id)
                assert job.status == "queued" and job.error_code == "worker_interrupted"
                job.status = "running"
                job.attempt_count = 2
                db.commit()

            class TimedOutProcess:
                def start(self):
                    pass

                def is_alive(self):
                    return True

                def terminate(self):
                    pass

                def join(self, timeout=None):
                    pass

            class FakeContext:
                def Process(self, target, args):
                    return TimedOutProcess()

            monkeypatch.setattr(worker, "_claim_next_job", lambda: job_id)
            monkeypatch.setattr(worker, "parse_timeout", lambda: 0)
            monkeypatch.setattr(worker.multiprocessing, "get_context", lambda _: FakeContext())
            assert worker.run_once() is True
            with Session(get_engine()) as db:
                job = db.get(ProcessingJob, job_id)
                assert job.status == "queued" and job.error_code == "parse_timeout"
                job.status = "running"
                job.attempt_count = 3
                db.commit()
            assert worker.run_once() is True
            with Session(get_engine()) as db:
                job = db.get(ProcessingJob, job_id)
                assert job.status == "failed" and job.error_code == "parse_timeout"
                job.status = "running"
                job.attempt_count = 1
                db.commit()

            class StartFailure:
                def start(self):
                    raise OSError("synthetic process creation failure")

            class StartFailureContext:
                def Process(self, target, args):
                    return StartFailure()

            monkeypatch.setattr(worker.multiprocessing, "get_context", lambda _: StartFailureContext())
            assert worker.run_once() is True
            with Session(get_engine()) as db:
                job = db.get(ProcessingJob, job_id)
                assert job.status == "queued" and job.error_code == "worker_start_failed"
        finally:
            assert client.delete(f"/manuscripts/{manuscript_id}", headers=HEADERS).status_code == 204
