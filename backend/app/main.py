"""
JobTrack FastAPI Application
Main entry point for the API
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from .config import FRONTEND_DIR
from .database import db
from .routers import ai, contacts, interviews, jobs, meta, resumes, stats

API_VERSION = "1.0.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.initialize_schema()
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


@app.get("/api")
def root():
    """Health check endpoint"""
    return {"message": "JobTrack API is running", "version": API_VERSION, "docs": "/docs"}


@app.get("/", response_class=FileResponse)
def serve_frontend():
    """Serve the frontend application"""
    return FileResponse(FRONTEND_DIR / "index.html")
