"""Configuration loaded from the ignored local environment file."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[3]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    api_key: str
    max_upload_bytes: int
    storage_dir: Path

    @classmethod
    def from_env(cls) -> "Settings":
        api_key = os.environ.get("MANUPROOF_API_KEY", "")
        if len(api_key) < 32 or api_key.startswith("replace_"):
            raise ValueError("MANUPROOF_API_KEY must be a random value of at least 32 characters")
        max_bytes = int(os.getenv("MANUPROOF_MAX_UPLOAD_BYTES", "10485760"))
        if max_bytes <= 0:
            raise ValueError("MANUPROOF_MAX_UPLOAD_BYTES must be positive")
        storage_dir = Path(os.getenv("MANUPROOF_STORAGE_DIR", ".local-data/manuscripts"))
        if not storage_dir.is_absolute():
            storage_dir = ROOT / storage_dir
        return cls(api_key=api_key, max_upload_bytes=max_bytes, storage_dir=storage_dir.resolve())


settings = Settings.from_env()
