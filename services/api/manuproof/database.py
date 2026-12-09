"""Local database and Redis connection settings."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[3]
load_dotenv(ROOT / ".env")


def database_url() -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
        host="127.0.0.1",
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        database=os.environ["POSTGRES_DB"],
        query={"connect_timeout": "3"},
    )


def redis_url() -> str:
    from urllib.parse import quote

    password = quote(os.environ["REDIS_PASSWORD"], safe="")
    port = int(os.getenv("REDIS_PORT", "6379"))
    return f"redis://:{password}@127.0.0.1:{port}/0"


def make_engine():
    return create_engine(database_url(), pool_pre_ping=True)


def make_session_factory():
    return sessionmaker(bind=make_engine(), expire_on_commit=False)
