"""Repeatability and failure-boundary tests for local ingestion."""

import hashlib
import io
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from docx import Document
from fastapi.testclient import TestClient
from manuproof.config import settings
from manuproof.dependencies import get_db, get_engine
from manuproof.ingestion import StagedUpload, parse_staged_file
from manuproof.main import app
from manuproof.models import Manuscript, Project, User
from manuproof.routes import manuscripts as manuscript_routes
from manuproof.storage import original_path
from reportlab.pdfgen import canvas
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session


@pytest.fixture
def auth_headers():
    return {"X-API-Key": settings.api_key}


def sample_docx() -> bytes:
    document = Document()
    document.add_paragraph("Synthetic repeatability check π")
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def sample_pdf() -> bytes:
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream)
    pdf.drawString(72, 720, "Synthetic repeatability check")
    pdf.showPage()
    pdf.save()
    return stream.getvalue()


@pytest.mark.parametrize("file_format,content_factory", [("docx", sample_docx), ("pdf", sample_pdf)])
def test_repeat_parse_is_deterministic(tmp_path, file_format, content_factory):
    content = content_factory()
    path = tmp_path / f"synthetic.{file_format}"
    path.write_bytes(content)
    staged = StagedUpload(path, path.name, file_format, len(content), hashlib.sha256(content).hexdigest())
    first = parse_staged_file(staged)
    second = parse_staged_file(staged)
    assert first == second
    assert json.dumps(first, sort_keys=True, separators=(",", ":")) == json.dumps(second, sort_keys=True, separators=(",", ":"))


def test_identical_uploads_have_same_content_but_unique_ids(auth_headers):
    content = sample_docx()
    manuscript_ids = []
    try:
        with TestClient(app) as client:
            for _ in range(2):
                response = client.post(
                    "/manuscripts", headers=auth_headers,
                    files={"file": ("repeat.docx", content, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                )
                assert response.status_code == 201
                manuscript_ids.append(response.json()["id"])
            assert manuscript_ids[0] != manuscript_ids[1]
            originals = [original_path(settings, uuid.UUID(value), "docx") for value in manuscript_ids]
            assert originals[0].read_bytes() == originals[1].read_bytes() == content
            assert (originals[0].parent / "canonical.json").read_bytes() == (originals[1].parent / "canonical.json").read_bytes()
            for manuscript_id in manuscript_ids:
                assert client.delete(f"/manuscripts/{manuscript_id}", headers=auth_headers).status_code == 204
            manuscript_ids.clear()
    finally:
        with TestClient(app) as client:
            for manuscript_id in manuscript_ids:
                client.delete(f"/manuscripts/{manuscript_id}", headers=auth_headers)


def test_concurrent_default_project_creation_uses_one_project():
    with Session(get_engine()) as db:
        user = User(email=f"parallel-{uuid.uuid4()}@example.invalid", password_hash="test-only-hash")
        db.add(user)
        db.commit()
        user_id = user.id

    barrier = Barrier(2)

    def create_project():
        with Session(get_engine()) as db:
            worker_user = db.get(User, user_id)
            barrier.wait(timeout=5)
            project = manuscript_routes._default_project(db, worker_user)
            project_id = project.id
            db.commit()
            return project_id

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: create_project(), range(2)))
        assert results[0] == results[1]
        with Session(get_engine()) as db:
            assert db.scalar(select(func.count()).select_from(Project).where(Project.owner_user_id == user_id)) == 1
    finally:
        with Session(get_engine()) as db:
            db.delete(db.get(User, user_id))
            db.commit()


class CommitFailingSession(Session):
    def commit(self):
        raise SQLAlchemyError("synthetic commit failure")


def failing_db():
    with CommitFailingSession(get_engine()) as db:
        yield db


def test_upload_commit_failure_leaves_no_record_or_file(auth_headers):
    with TestClient(app) as client:
        before = client.get("/manuscripts", headers=auth_headers).json()["total"]
    before_dirs = {p.name for p in settings.storage_dir.iterdir() if p.is_dir()}
    app.dependency_overrides[get_db] = failing_db
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post(
                "/manuscripts", headers=auth_headers,
                files={"file": ("failure.docx", sample_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            )
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "internal_error"
    finally:
        app.dependency_overrides.pop(get_db, None)
    with TestClient(app) as client:
        assert client.get("/manuscripts", headers=auth_headers).json()["total"] == before
    assert {p.name for p in settings.storage_dir.iterdir() if p.is_dir()} == before_dirs


def test_delete_commit_failure_keeps_record_and_file(auth_headers):
    with TestClient(app) as client:
        response = client.post(
            "/manuscripts", headers=auth_headers,
            files={"file": ("keep.docx", sample_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        assert response.status_code == 201
        manuscript_id = response.json()["id"]
    path = original_path(settings, uuid.UUID(manuscript_id), "docx")
    try:
        app.dependency_overrides[get_db] = failing_db
        try:
            with TestClient(app, raise_server_exceptions=False) as client:
                failed = client.delete(f"/manuscripts/{manuscript_id}", headers=auth_headers)
            assert failed.status_code == 500
        finally:
            app.dependency_overrides.pop(get_db, None)
        assert path.is_file()
        with Session(get_engine()) as db:
            assert db.get(Manuscript, uuid.UUID(manuscript_id)) is not None
    finally:
        with TestClient(app) as client:
            assert client.delete(f"/manuscripts/{manuscript_id}", headers=auth_headers).status_code == 204
