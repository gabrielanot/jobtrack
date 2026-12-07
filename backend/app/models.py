"""
Pydantic models for request/response validation
"""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class JobBase(BaseModel):
    """Base job model with common fields"""

    company: str = Field(..., min_length=1, max_length=200)
    position: str = Field(..., min_length=1, max_length=200)
    location: str | None = None
    job_url: str | None = None
    salary_min: int | None = Field(None, ge=0)
    salary_max: int | None = Field(None, ge=0)
    status: str = Field(default="wishlist")
    notes: str | None = None
    job_description: str | None = None  # Added missing field


class JobCreate(JobBase):
    """Model for creating a new job"""


class JobUpdate(BaseModel):
    """Model for updating a job (all fields optional)"""

    company: str | None = None
    position: str | None = None
    location: str | None = None
    job_url: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    status: str | None = None
    date_applied: date | None = None
    notes: str | None = None
    job_description: str | None = None  # Added missing field


class Job(JobBase):
    """Complete job model with all fields"""

    id: int
    date_added: date
    date_applied: date | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ContactBase(BaseModel):
    """Base contact model"""

    job_id: int
    name: str
    role: str | None = None
    email: str | None = None
    phone: str | None = None


class ContactCreate(ContactBase):
    """Model for creating a contact"""


class Contact(ContactBase):
    """Complete contact model"""

    id: int

    model_config = ConfigDict(from_attributes=True)


class InterviewBase(BaseModel):
    """Base interview model"""

    job_id: int
    interview_date: datetime
    interview_type: str | None = None
    notes: str | None = None


class InterviewCreate(InterviewBase):
    """Model for creating an interview"""


class Interview(InterviewBase):
    """Complete interview model"""

    id: int

    model_config = ConfigDict(from_attributes=True)


class ResumeBase(BaseModel):
    """Base resume model"""

    filename: str
    file_path: str
    content: str | None = None
    file_type: str | None = None
    notes: str | None = None


class ResumeCreate(BaseModel):
    """Model for creating a resume (manual entry)"""

    filename: str
    file_path: str
    content: str | None = None
    file_type: str | None = None
    notes: str | None = None


class ResumeUpdate(BaseModel):
    """Model for updating resume info"""

    ats_score: int | None = Field(None, ge=0, le=100)
    ats_analysis: str | None = None
    notes: str | None = None


class Resume(ResumeBase):
    """Complete resume model"""

    id: int
    upload_date: datetime
    ats_score: int | None = None
    ats_analysis: str | None = None

    model_config = ConfigDict(from_attributes=True)


# ATS Analysis Models
class ATSAnalysisRequest(BaseModel):
    """Request for ATS analysis"""

    resume_text: str
    job_description: str
    resume_id: int | None = None


class ATSAnalysisResponse(BaseModel):
    """Response from ATS analysis"""

    success: bool
    score: int
    missing_keywords: list[str]
    suggestions: list[str]
    summary: str


class CoverLetterRequest(BaseModel):
    """Request for cover letter generation"""

    resume_text: str
    job_description: str
    company_name: str
    tone: str = "professional"


class CoverLetterResponse(BaseModel):
    """Response with generated cover letter"""

    success: bool
    cover_letter: str


# ==================== JOB EXTRACTION MODELS ====================


class JobExtractRequest(BaseModel):
    """Request model for extracting job details from description"""

    job_description: str


class JobExtractFromURLRequest(BaseModel):
    """Request model for extracting job details from URL"""

    url: str


class JobExtractResponse(BaseModel):
    """Response model for extracted job details"""

    company: str | None = None
    position: str | None = None
    location: str | None = None
    salary_min: int | None = None
    salary_max: int | None = None
    job_description: str | None = None
