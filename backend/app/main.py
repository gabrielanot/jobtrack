"""
JobTrack FastAPI Application
Main entry point for the API
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse

from .ats_service import AIServiceError, is_configured
from .config import ALLOWED_HOSTS, FRONTEND_DIR
from .database import db
from .routers import ai, contacts, interviews, jobs, meta, resumes, settings, stats

API_VERSION = "1.0.0"

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.initialize_schema()
    if not is_configured():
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

for module in (jobs, interviews, contacts, stats, resumes, ai, meta, settings):
    app.include_router(module.router)


@app.exception_handler(AIServiceError)
def ai_error_handler(request: Request, exc: AIServiceError) -> JSONResponse:
    """Report a failed AI request with the status and message the error carries."""
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


@app.get("/api")
def root():
    """Health check endpoint"""
    return {"message": "JobTrack API is running", "version": API_VERSION, "docs": "/docs"}


@app.get("/", response_class=FileResponse)
def serve_frontend():
    """Serve the frontend application"""
    return FileResponse(FRONTEND_DIR / "index.html")
