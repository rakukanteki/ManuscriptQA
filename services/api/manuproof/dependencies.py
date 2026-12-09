"""Request-scoped database session and development actor."""

import secrets
import uuid
from collections.abc import Generator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from fastapi.security import APIKeyHeader
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from manuproof.config import settings
from manuproof.database import make_engine
from manuproof.errors import APIError
from manuproof.models import User

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
LOCAL_EMAIL = "local@manuproof.invalid"


@lru_cache
def get_engine():
    return make_engine()


def get_db() -> Generator[Session, None, None]:
    with Session(get_engine()) as session:
        yield session


def get_current_user(
    db: Annotated[Session, Depends(get_db)],
    api_key: Annotated[str | None, Depends(api_key_header)],
) -> User:
    if not api_key or not secrets.compare_digest(api_key, settings.api_key):
        raise APIError(401, "unauthorized", "A valid X-API-Key header is required")
    user = db.scalar(select(User).where(User.email == LOCAL_EMAIL))
    if user is None:
        db.execute(
            pg_insert(User).values(
                id=uuid.uuid4(), email=LOCAL_EMAIL,
                password_hash="!local-api-key-only", is_active=True,
            ).on_conflict_do_nothing(index_elements=[User.email])
        )
        db.commit()
        user = db.scalar(select(User).where(User.email == LOCAL_EMAIL))
    if user is None:
        raise APIError(503, "local_user_unavailable", "The local API user could not be initialized")
    if not user.is_active:
        raise APIError(403, "user_inactive", "The local API user is inactive")
    return user
