"""Private local storage for immutable originals and extracted text."""

import json
import os
import shutil
from pathlib import Path
from uuid import UUID

from manuproof.config import Settings
from manuproof.ingestion import StagedUpload


def store_original(settings: Settings, manuscript_id: UUID, staged: StagedUpload, parsed: dict) -> str:
    directory = settings.storage_dir / str(manuscript_id)
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    try:
        filename = f"original.{staged.file_format}"
        destination = directory / filename
        os.replace(staged.path, destination)
        destination.chmod(0o600)
        canonical = directory / "canonical.json"
        with canonical.open("x", encoding="utf-8") as handle:
            json.dump(parsed, handle, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        canonical.chmod(0o600)
        return f"{manuscript_id}/{filename}"
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise


def delete_original(settings: Settings, manuscript_id: UUID) -> None:
    directory = settings.storage_dir / str(manuscript_id)
    if directory.is_dir():
        shutil.rmtree(directory)


def original_path(settings: Settings, manuscript_id: UUID, file_format: str) -> Path:
    """Internal-only path helper for integrity checks and later parsers."""
    return settings.storage_dir / str(manuscript_id) / f"original.{file_format}"
