"""Atomic local storage for versioned structured extraction JSON."""

import os
import tempfile
from pathlib import Path
from uuid import UUID

from manuproof.config import settings
from manuproof.parsing.models import StructuredDocument


def extraction_path(manuscript_id: UUID, version_id: UUID) -> Path:
    return settings.storage_dir / str(manuscript_id) / f"structured-{version_id}.json"


def save_document(document: StructuredDocument) -> str:
    destination = extraction_path(document.manuscript_id, document.document_version_id)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=destination.parent, prefix="structured-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(document.model_dump_json())
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, destination)
        destination.chmod(0o600)
        return f"{document.manuscript_id}/{destination.name}"
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_document(manuscript_id: UUID, version_id: UUID) -> StructuredDocument:
    path = extraction_path(manuscript_id, version_id)
    return StructuredDocument.model_validate_json(path.read_text(encoding="utf-8"))
