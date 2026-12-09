"""Synthetic manuscript API tests against the local PostgreSQL and Redis services."""

import hashlib
import io
import json
import uuid
import zipfile
from dataclasses import replace

import pytest
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from fastapi.testclient import TestClient
from manuproof.config import settings
from manuproof.dependencies import get_engine
from manuproof.errors import APIError
from manuproof.ingestion import clean_filename
from manuproof.main import app
from manuproof.models import Project, User
from manuproof.routes import health as health_routes
from manuproof.routes import manuscripts as manuscript_routes
from manuproof.storage import original_path
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_headers():
    return {"X-API-Key": settings.api_key}


def make_docx() -> bytes:
    document = Document()
    document.add_heading("Synthetic research", 1)
    document.add_paragraph("This is an authorized synthetic manuscript with Unicode π.")
    document.add_table(rows=1, cols=1).cell(0, 0).text = "Synthetic table value"
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def make_docx_with_hyperlink(target: str = "https://example.org/synthetic-paper") -> bytes:
    document = Document()
    paragraph = document.add_paragraph("Reference: ")
    relationship_id = paragraph.part.relate_to(
        target, RELATIONSHIP_TYPE.HYPERLINK, is_external=True
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship_id)
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "Synthetic reference"
    run.append(text)
    hyperlink.append(run)
    paragraph._p.append(hyperlink)
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def make_pdf(text: str | None = "Synthetic research PDF") -> bytes:
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream)
    if text:
        pdf.drawString(72, 720, text)
    pdf.showPage()
    pdf.save()
    return stream.getvalue()


def make_pdf_with_open_action(action: str) -> bytes:
    writer = PdfWriter(clone_from=io.BytesIO(make_pdf()))
    if action == "destination":
        value = ArrayObject([writer.pages[0].indirect_reference, NameObject("/Fit")])
    elif action == "goto":
        value = DictionaryObject({
            NameObject("/S"): NameObject("/GoTo"),
            NameObject("/D"): ArrayObject([writer.pages[0].indirect_reference, NameObject("/Fit")]),
        })
    elif action == "goto_chain":
        value = DictionaryObject({
            NameObject("/S"): NameObject("/GoTo"),
            NameObject("/D"): ArrayObject([writer.pages[0].indirect_reference, NameObject("/Fit")]),
            NameObject("/Next"): DictionaryObject({NameObject("/S"): NameObject("/JavaScript")}),
        })
    else:
        value = DictionaryObject({
            NameObject("/S"): NameObject("/JavaScript"),
            NameObject("/JS"): TextStringObject("app.alert('test')"),
        })
    writer._root_object[NameObject("/OpenAction")] = value
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


def upload(client: TestClient, headers: dict, name: str, content: bytes, mime: str, **data):
    return client.post("/manuscripts", headers=headers, files={"file": (name, content, mime)}, data=data)


def test_health_and_openapi(client):
    root = client.get("/", follow_redirects=False)
    assert root.status_code == 307
    assert root.headers["location"] == "/docs"
    assert client.get("/health/live").json()["status"] == "ok"
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["services"] == {"postgres": "ok", "redis": "ok"}
    schema = client.get("/openapi.json").json()
    assert client.get("/docs").status_code == 200
    assert "/manuscripts" in schema["paths"]
    assert "/manuscripts/{manuscript_id}/processing" in schema["paths"]
    assert "APIKeyHeader" in schema["components"]["securitySchemes"]
    preflight = client.options(
        "/manuscripts", headers={
            "Origin": "http://127.0.0.1:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-api-key,content-type",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"


def test_docx_upload_retrieve_list_process_delete(client, auth_headers):
    content = make_docx()
    response = upload(client, auth_headers, "..\\private\\sample.docx", content, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert response.status_code == 201, response.text
    item = response.json()
    manuscript_id = item["id"]
    path = original_path(settings, uuid.UUID(manuscript_id), "docx")
    try:
        assert item["original_filename"] == "sample.docx"
        assert item["input_format"] == "docx"
        assert item["sha256"] == hashlib.sha256(content).hexdigest()
        assert item["processing_status"] == "succeeded"
        assert path.read_bytes() == content
        download = client.get(f"/manuscripts/{manuscript_id}/file", headers=auth_headers)
        assert download.status_code == 200
        assert download.content == content
        assert download.headers["content-disposition"].startswith("attachment")
        canonical = json.loads((path.parent / "canonical.json").read_text(encoding="utf-8"))
        assert canonical["format"] == "docx"
        assert any("Unicode π" in block["text"] for block in canonical["blocks"])
        assert any(block["kind"] == "table_cell" for block in canonical["blocks"])
        assert client.get(f"/manuscripts/{manuscript_id}", headers=auth_headers).json()["id"] == manuscript_id
        assert any(x["id"] == manuscript_id for x in client.get("/manuscripts", headers=auth_headers).json()["items"])
        assert client.get(f"/manuscripts/{manuscript_id}/versions", headers=auth_headers).json()[0]["version_number"] == 1
        processing = client.get(f"/manuscripts/{manuscript_id}/processing", headers=auth_headers).json()
        assert processing["kind"] == "parse" and processing["status"] == "succeeded"
    finally:
        assert client.delete(f"/manuscripts/{manuscript_id}", headers=auth_headers).status_code == 204
    assert not path.exists()
    assert client.get(f"/manuscripts/{manuscript_id}", headers=auth_headers).status_code == 404
    with Session(get_engine()) as db:
        from manuproof.models import Manuscript
        assert db.get(Manuscript, uuid.UUID(manuscript_id)) is None


def test_pdf_upload_and_scanned_rejection(client, auth_headers):
    response = upload(client, auth_headers, "sample.pdf", make_pdf(), "application/pdf")
    assert response.status_code == 201, response.text
    manuscript_id = response.json()["id"]
    try:
        path = original_path(settings, uuid.UUID(manuscript_id), "pdf")
        parsed = json.loads((path.parent / "canonical.json").read_text(encoding="utf-8"))
        preview = client.get(f"/manuscripts/{manuscript_id}/file", headers=auth_headers)
        assert preview.status_code == 200
        assert preview.content.startswith(b"%PDF-")
        assert preview.headers["content-disposition"].startswith("inline")
        assert parsed["page_count"] == 1
        assert "Synthetic research PDF" in parsed["blocks"][0]["text"]
    finally:
        assert client.delete(f"/manuscripts/{manuscript_id}", headers=auth_headers).status_code == 204
    scanned = upload(client, auth_headers, "scan.pdf", make_pdf(None), "application/pdf")
    assert scanned.status_code == 201
    assert scanned.json()["processing_status"] == "failed"
    scanned_id = scanned.json()["id"]
    try:
        processing = client.get(f"/manuscripts/{scanned_id}/processing", headers=auth_headers).json()
        assert processing["error_code"] == "ocr_required"
    finally:
        assert client.delete(f"/manuscripts/{scanned_id}", headers=auth_headers).status_code == 204


@pytest.mark.parametrize("action", ["destination", "goto"])
def test_pdf_internal_open_destination_is_allowed(client, auth_headers, action):
    response = upload(client, auth_headers, "navigation.pdf", make_pdf_with_open_action(action), "application/pdf")
    assert response.status_code == 201, response.text
    assert client.delete(f"/manuscripts/{response.json()['id']}", headers=auth_headers).status_code == 204


@pytest.mark.parametrize("action", ["script", "goto_chain"])
def test_pdf_script_open_action_is_rejected(client, auth_headers, action):
    response = upload(client, auth_headers, "script.pdf", make_pdf_with_open_action(action), "application/pdf")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "active_pdf"
    assert "opening actions" in response.json()["error"]["message"]


def test_pdf_embedded_file_is_rejected(client, auth_headers):
    writer = PdfWriter(clone_from=io.BytesIO(make_pdf()))
    writer.add_attachment("note.txt", b"synthetic attachment")
    stream = io.BytesIO()
    writer.write(stream)
    response = upload(client, auth_headers, "attachment.pdf", stream.getvalue(), "application/pdf")
    assert response.status_code == 422
    assert response.json()["error"]["message"] == "PDF embedded files are not supported"


def test_docx_with_safe_external_hyperlink_uploads(client, auth_headers):
    response = upload(client, auth_headers, "linked.docx", make_docx_with_hyperlink(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert response.status_code == 201, response.text
    manuscript_id = response.json()["id"]
    try:
        path = original_path(settings, uuid.UUID(manuscript_id), "docx")
        parsed = json.loads((path.parent / "canonical.json").read_text(encoding="utf-8"))
        assert any("Synthetic reference" in block["text"] for block in parsed["blocks"])
    finally:
        assert client.delete(f"/manuscripts/{manuscript_id}", headers=auth_headers).status_code == 204


def test_docx_with_local_file_hyperlink_rejected(client, auth_headers):
    response = upload(
        client, auth_headers, "local-link.docx", make_docx_with_hyperlink("file:///C:/private.txt"),
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "external_docx_link"


def test_invalid_uploads_leave_no_files(client, auth_headers, monkeypatch):
    before = {p.name for p in settings.storage_dir.iterdir() if p.is_dir()}
    invalid = upload(client, auth_headers, "bad.pdf", b"not a pdf", "application/pdf")
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_signature"
    mismatch = upload(client, auth_headers, "bad.docx", b"not a docx", "application/pdf")
    assert mismatch.status_code == 415
    assert mismatch.json()["error"]["code"] == "content_type_mismatch"
    monkeypatch.setattr(manuscript_routes, "settings", replace(settings, max_upload_bytes=100))
    oversized = upload(client, auth_headers, "large.docx", make_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert oversized.status_code == 413
    assert oversized.json()["error"]["code"] == "file_too_large"
    assert {p.name for p in settings.storage_dir.iterdir() if p.is_dir()} == before


def test_external_docx_relationship_rejected(client, auth_headers):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<document/>")
        archive.writestr("word/_rels/document.xml.rels", '<Relationships><Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" TargetMode="External" Target="https://example.invalid/figure.png"/></Relationships>')
    response = upload(client, auth_headers, "linked.docx", stream.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "external_docx_link"


def test_docx_archive_traversal_rejected(client, auth_headers):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<document/>")
        archive.writestr("../escape.txt", "synthetic")
    response = upload(client, auth_headers, "unsafe.docx", stream.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unsafe_docx"


def test_malformed_docx_rejected(client, auth_headers):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", "<broken")
        archive.writestr("word/_rels/document.xml.rels", "<broken")
    response = upload(client, auth_headers, "broken.docx", stream.getvalue(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_docx"


def test_authentication_and_ownership(client, auth_headers):
    assert client.get("/manuscripts").status_code == 401
    assert client.get(f"/manuscripts/{uuid.uuid4()}/file").status_code == 401
    assert client.get("/manuscripts", headers={"X-API-Key": "wrong"}).status_code == 401
    with Session(get_engine()) as db:
        foreign_user = User(email=f"foreign-{uuid.uuid4()}@example.invalid", password_hash="test-only-hash")
        db.add(foreign_user)
        db.flush()
        foreign_project = Project(owner_user_id=foreign_user.id, name="Other owner's project")
        db.add(foreign_project)
        db.commit()
        project_id = foreign_project.id
        try:
            response = upload(client, auth_headers, "sample.docx", make_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document", project_id=str(project_id))
            assert response.status_code == 404
            assert response.json()["error"]["code"] == "project_not_found"
        finally:
            db.delete(foreign_project)
            db.delete(foreign_user)
            db.commit()


def test_filename_normalization_and_rejection():
    assert clean_filename("C:\\private\\sample.DOCX") == ("sample.DOCX", "docx")
    with pytest.raises(APIError) as exc:
        clean_filename("script.exe")
    assert exc.value.code == "unsupported_format"


def test_readiness_reports_database_failure(monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError

    class BrokenDatabase:
        def execute(self, statement):
            raise SQLAlchemyError("synthetic unavailable database")

    class WorkingRedis:
        def ping(self):
            return True

        def close(self):
            pass

    monkeypatch.setattr(health_routes.redis.Redis, "from_url", lambda *args, **kwargs: WorkingRedis())
    with pytest.raises(APIError) as exc:
        health_routes.ready(BrokenDatabase())
    assert exc.value.status_code == 503
    assert exc.value.code == "dependency_unavailable"
