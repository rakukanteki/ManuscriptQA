"""Exercise the local Next.js proxy against the live API and PostgreSQL.

Only synthetic manuscripts are created, and they are deleted in a finally block.
"""

import hashlib
import io
import sys
import uuid
from pathlib import Path

import httpx
from docx import Document
from reportlab.pdfgen import canvas
from sqlalchemy import select
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "api"))

from manuproof.dependencies import get_engine
from manuproof.models import DocumentVersion, Manuscript

WEB_URL = "http://127.0.0.1:3000"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def synthetic_pdf() -> bytes:
    stream = io.BytesIO()
    document = canvas.Canvas(stream)
    document.drawString(72, 720, "Synthetic ManuProof frontend PDF smoke test")
    document.showPage()
    document.save()
    return stream.getvalue()


def synthetic_docx() -> bytes:
    stream = io.BytesIO()
    document = Document()
    document.add_heading("Synthetic ManuProof frontend test", 1)
    document.add_paragraph("Authorized local smoke test document.")
    document.save(stream)
    return stream.getvalue()


def main() -> None:
    created: list[str] = []
    marker = uuid.uuid4().hex[:8]
    with httpx.Client(base_url=WEB_URL, timeout=45) as client:
        try:
            health = client.get("/api/health")
            assert health.status_code == 200, health.text
            assert health.json()["services"] == {"postgres": "ok", "redis": "ok"}
            initial = client.get("/api/manuscripts").json()["total"]

            for extension, mime, body in [
                ("pdf", "application/pdf", synthetic_pdf()),
                ("docx", DOCX_MIME, synthetic_docx()),
            ]:
                name = f"synthetic-web-{marker}.{extension}"
                uploaded = client.post("/api/manuscripts", files={"file": (name, body, mime)})
                assert uploaded.status_code == 201, uploaded.text
                item = uploaded.json()
                manuscript_id = item["id"]
                created.append(manuscript_id)
                assert item["original_filename"] == name
                assert item["sha256"] == hashlib.sha256(body).hexdigest()
                assert item["processing_status"] == "succeeded"

                detail = client.get(f"/api/manuscripts/{manuscript_id}")
                assert detail.status_code == 200 and detail.json()["id"] == manuscript_id
                processing = client.get(f"/api/manuscripts/{manuscript_id}/processing")
                assert processing.status_code == 200 and processing.json()["status"] == "succeeded"
                versions = client.get(f"/api/manuscripts/{manuscript_id}/versions")
                assert versions.status_code == 200 and len(versions.json()) == 1
                original = client.get(f"/api/manuscripts/{manuscript_id}/file?download=1")
                assert original.status_code == 200 and original.content == body
                assert "attachment" in original.headers["content-disposition"]

                with Session(get_engine()) as db:
                    row = db.get(Manuscript, uuid.UUID(manuscript_id))
                    assert row is not None and row.original_filename == name
                    version = db.scalar(select(DocumentVersion).where(DocumentVersion.manuscript_id == row.id))
                    assert version is not None and version.sha256 == hashlib.sha256(body).hexdigest()
                print(f"{extension.upper()}: upload 201, detail/list/status/version/file 200, PostgreSQL SHA-256 verified")

            listing = client.get("/api/manuscripts")
            assert listing.status_code == 200 and listing.json()["total"] == initial + 2
            assert {item["id"] for item in listing.json()["items"]}.issuperset(created)

            invalid = client.post("/api/manuscripts", files={"file": (f"invalid-{marker}.pdf", b"not a pdf", "application/pdf")})
            assert invalid.status_code == 422, invalid.text
            assert "error" in invalid.json()
            print("Invalid PDF: 422 structured error; no manuscript created")
        finally:
            for manuscript_id in created:
                deleted = client.delete(f"/api/manuscripts/{manuscript_id}")
                assert deleted.status_code == 204, deleted.text
                assert client.get(f"/api/manuscripts/{manuscript_id}").status_code == 404
                with Session(get_engine()) as db:
                    assert db.get(Manuscript, uuid.UUID(manuscript_id)) is None
            if created:
                assert client.get("/api/manuscripts").json()["total"] == initial
                print(f"Deleted {len(created)} synthetic manuscripts: API 204/404, PostgreSQL rows removed, list count restored")


if __name__ == "__main__":
    main()
