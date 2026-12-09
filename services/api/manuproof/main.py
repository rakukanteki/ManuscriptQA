"""FastAPI entry point for the local ManuProof backend."""

import logging
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from manuproof.errors import APIError, error_response
from manuproof.routes import health, manuscripts, parsing

logging.basicConfig(level=logging.INFO, format="%(asctime)s level=%(levelname)s logger=%(name)s %(message)s")
logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    app = FastAPI(
        title="ManuProof API",
        version="0.2.0",
        description="Local manuscript ingestion and metadata API. Audit and export workflows are not implemented yet.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:3000", "http://localhost:3000"],
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["X-API-Key", "Content-Type", "Accept"],
    )

    @app.get("/", include_in_schema=False)
    def open_docs() -> RedirectResponse:
        return RedirectResponse(url="/docs", status_code=307)

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        request.state.request_id = str(uuid.uuid4())
        start = time.monotonic()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        logger.info(
            "request_id=%s method=%s path=%s status=%s duration_ms=%.1f",
            request.state.request_id, request.method, request.url.path,
            response.status_code, (time.monotonic() - start) * 1000,
        )
        return response

    @app.exception_handler(APIError)
    async def api_error(request: Request, exc: APIError) -> JSONResponse:
        return error_response(request, exc.status_code, exc.code, exc.message)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        return error_response(request, exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [".".join(str(part) for part in error["loc"] if part not in ("body", "query", "path")) for error in exc.errors()]
        return error_response(request, 422, "validation_error", "Invalid request fields: " + ", ".join(fields))

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error("request_id=%s unhandled_type=%s", getattr(request.state, "request_id", "unknown"), type(exc).__name__)
        return error_response(request, 500, "internal_error", "An internal error occurred")

    app.include_router(health.router)
    app.include_router(manuscripts.router)
    app.include_router(parsing.router)
    return app


app = create_app()
