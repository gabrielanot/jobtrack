"""
JobTrack FastAPI Application
Main entry point for the API
"""

import logging
import sqlite3
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .ats_service import AIServiceError, has_credentials, model_problem
from .config import ALLOWED_HOSTS, FRONTEND_DIR, SETTING_WARNINGS
from .database import db
from .models import salary_fields
from .routers import ai, contacts, interviews, jobs, meta, resumes, settings, stats

API_VERSION = "1.0.0"

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.initialize_schema()
    for warning in SETTING_WARNINGS:
        logger.warning(warning)
    if problem := model_problem():
        logger.warning("%s Job tracking works as usual.", problem)
    if not has_credentials():
        logger.warning(
            "No Anthropic API key: job tracking works, but the AI features "
            "(ATS analysis, cover letters, URL import) are off until a key is added in Settings"
        )
    yield


app = FastAPI(
    title="JobTrack API",
    description="API for tracking job applications with AI-powered features",
    version=API_VERSION,
    lifespan=lifespan,
)

# The frontend is served from this app, so no cross-origin access is allowed:
# other websites open in the same browser must not read or change the data.
if ALLOWED_HOSTS:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)

# Reading methods change nothing, and without CORS other sites cannot read the reply.
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def is_cross_site(request: Request) -> bool:
    """
    Whether the browser sent this request on behalf of another website.

    Without CORS another site cannot read JobTrack's replies, but a browser
    still lets it send a form or file upload here. Browsers say where a
    request comes from: Sec-Fetch-Site in current ones, Origin in older ones.
    Requests without either (curl, scripts, tests) are not from a web page.
    """
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None:
        # "none": the user opened the URL themselves, e.g. typed or bookmarked it.
        return fetch_site not in ("same-origin", "none")
    origin = request.headers.get("origin")
    if origin is None:
        return False
    return origin == "null" or urlparse(origin).netloc != request.headers.get("host")


@app.middleware("http")
async def reject_cross_site_changes(request: Request, call_next):
    """Refuse any change that another website asks the browser to make."""
    if request.method not in SAFE_METHODS and is_cross_site(request):
        return JSONResponse(
            status_code=403, content={"detail": "Requests from other websites are not allowed."}
        )
    return await call_next(request)


for module in (jobs, interviews, contacts, stats, resumes, ai, meta, settings):
    app.include_router(module.router)


@app.exception_handler(AIServiceError)
def ai_error_handler(request: Request, exc: AIServiceError) -> JSONResponse:
    """Report a failed AI request with the status and message the error carries."""
    retry_after = getattr(exc, "retry_after", None)
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": str(exc)},
        headers={"Retry-After": str(retry_after)} if retry_after is not None else None,
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """
    FastAPI's usual 422, except that salary-range errors echo only the salary.

    The range is checked by a validator on the whole request model, so
    pydantic reports the whole body as the error's input, job description
    and all. Every other error is passed on unchanged.
    """
    errors = [
        {**error, "input": salary_fields(error.get("input"))}
        if error.get("type") == "salary_range"
        else error
        for error in exc.errors()
    ]
    return await request_validation_exception_handler(
        request, RequestValidationError(errors, body=exc.body)
    )


def is_database_busy(exc: sqlite3.OperationalError) -> bool:
    """Whether SQLite gave up waiting for another connection's lock (SQLITE_BUSY)."""
    return (
        getattr(exc, "sqlite_errorname", None) == "SQLITE_BUSY" or str(exc) == "database is locked"
    )


@app.exception_handler(sqlite3.OperationalError)
def database_busy_handler(request: Request, exc: sqlite3.OperationalError) -> JSONResponse:
    """
    Report a database that stayed locked as a temporary problem, not a crash.

    A write waits for another request's lock for Database.busy_timeout
    seconds; if that runs out, retrying later is the right answer. Any other
    OperationalError is a real fault and is re-raised as usual.
    """
    if not is_database_busy(exc):
        raise exc
    return JSONResponse(
        status_code=503,
        content={"detail": "JobTrack is busy saving other changes. Try again in a moment."},
        headers={"Retry-After": "1"},
    )


@app.get("/api")
def root():
    """Health check endpoint"""
    return {"message": "JobTrack API is running", "version": API_VERSION, "docs": "/docs"}


# Mounted only when the folder exists: an install without the frontend (such
# as a non-editable pip install) must still serve the API.
if FRONTEND_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")
else:
    logger.warning("Frontend folder %s not found: only the API is served", FRONTEND_DIR)


@app.get("/", response_class=FileResponse)
def serve_frontend():
    """Serve the frontend application"""
    return FileResponse(FRONTEND_DIR / "index.html")
