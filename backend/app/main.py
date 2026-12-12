"""
JobTrack FastAPI Application
Main entry point for the API
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .ats_service import AIServiceError, is_configured
from .config import FRONTEND_DIR
from .database import db
from .routers import ai, contacts, interviews, jobs, meta, resumes, stats

API_VERSION = "1.0.0"

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.initialize_schema()
    if not is_configured():
        logger.warning(
            "ANTHROPIC_API_KEY not found: job tracking works, but the AI features "
            "(ATS analysis, cover letters, URL import) are disabled until it is set in .env"
        )
    yield


app = FastAPI(
    title="JobTrack API",
    description="API for tracking job applications with AI-powered features",
    version=API_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for module in (jobs, interviews, contacts, stats, resumes, ai, meta):
    app.include_router(module.router)


@app.exception_handler(AIServiceError)
def ai_error_handler(request: Request, exc: AIServiceError) -> JSONResponse:
    """Report a failed AI request with the status and message the error carries."""
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


@app.get("/api")
def root():
    """Health check endpoint"""
    return {"message": "JobTrack API is running", "version": API_VERSION, "docs": "/docs"}


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/", response_class=FileResponse)
def serve_frontend():
    """Serve the frontend application"""
    return FileResponse(FRONTEND_DIR / "index.html")
