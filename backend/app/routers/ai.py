"""AI-powered endpoints: ATS analysis, cover letters and job extraction."""

import json

from anthropic import APIError
from fastapi import APIRouter, HTTPException

from ..ats_service import (
    analyze_resume_ats,
    extract_job_details,
    fetch_and_extract_from_url,
    generate_cover_letter,
)
from ..database import DbConn
from ..models import (
    ATSAnalysisRequest,
    ATSAnalysisResponse,
    CoverLetterRequest,
    CoverLetterResponse,
    JobExtractFromURLRequest,
    JobExtractRequest,
    JobExtractResponse,
)

router = APIRouter(prefix="/api", tags=["ai"])


@router.post("/analyze-ats", response_model=ATSAnalysisResponse)
def analyze_ats(request: ATSAnalysisRequest, conn: DbConn):
    """Analyze resume against job description for ATS compatibility"""
    try:
        result = analyze_resume_ats(
            resume_text=request.resume_text, job_description=request.job_description
        )
    except (RuntimeError, APIError) as e:
        raise HTTPException(status_code=500, detail=f"ATS analysis failed: {e!s}") from e

    # Keep the latest analysis on the resume record when one was named.
    if request.resume_id:
        with conn:
            conn.execute(
                "UPDATE resumes SET ats_score = ?, ats_analysis = ? WHERE id = ?",
                (result["score"], json.dumps(result), request.resume_id),
            )

    return {"success": True, **result}


@router.post("/generate-cover-letter", response_model=CoverLetterResponse)
def create_cover_letter(request: CoverLetterRequest):
    """Generate a personalized cover letter using AI"""
    try:
        cover_letter = generate_cover_letter(
            resume_text=request.resume_text,
            job_description=request.job_description,
            company_name=request.company_name,
            tone=request.tone,
        )
    except (RuntimeError, APIError) as e:
        raise HTTPException(status_code=500, detail=f"Cover letter generation failed: {e!s}") from e

    return {"success": True, "cover_letter": cover_letter}


@router.post("/ats/extract-job", response_model=JobExtractResponse)
def extract_job(request: JobExtractRequest):
    """Extract job details from a job description using AI"""
    return extract_job_details(request.job_description)


@router.post("/ats/extract-from-url")
def extract_from_url(request: JobExtractFromURLRequest):
    """Fetch a job posting from URL and extract details"""
    result = fetch_and_extract_from_url(request.url)

    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])

    return result
