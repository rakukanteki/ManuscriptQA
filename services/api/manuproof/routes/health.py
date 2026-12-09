"""Liveness and dependency readiness probes."""

import logging
from typing import Annotated

import redis
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from manuproof.database import redis_url
from manuproof.dependencies import get_db
from manuproof.errors import APIError
from manuproof.schemas import HealthResponse

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)


@router.get("/health/live", response_model=HealthResponse)
def live():
    return HealthResponse(status="ok")


@router.get("/health/ready", response_model=HealthResponse)
def ready(db: Annotated[Session, Depends(get_db)]):
    services = {"postgres": "unavailable", "redis": "unavailable"}
    try:
        db.execute(text("SELECT 1"))
        services["postgres"] = "ok"
    except SQLAlchemyError as exc:
        logger.warning("postgres readiness failed type=%s", type(exc).__name__)
    client = None
    try:
        client = redis.Redis.from_url(redis_url(), socket_connect_timeout=2, socket_timeout=2)
        if client.ping():
            services["redis"] = "ok"
    except redis.RedisError as exc:
        logger.warning("redis readiness failed type=%s", type(exc).__name__)
    finally:
        if client is not None:
            client.close()
    if any(value != "ok" for value in services.values()):
        raise APIError(503, "dependency_unavailable", "One or more required services are unavailable")
    return HealthResponse(status="ok", services=services)
