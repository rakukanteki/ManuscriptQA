"""Parser protocol for adding new extraction engines without changing orchestration."""

from pathlib import Path
from typing import Protocol

from manuproof.parsing.models import StructuredDocument


class DocumentParser(Protocol):
    name: str
    version: str

    def parse(self, source: Path, manuscript_id: str, version_id: str, sha256: str) -> StructuredDocument: ...
