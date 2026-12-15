"""
Pydantic models for request/response validation
"""

from datetime import date, datetime
from typing import Any, ClassVar, Self

from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime, model_validator
from pydantic_core import PydanticCustomError

from .domain import InterviewOutcome, InterviewType, Stage


class PatchModel(BaseModel):
    """
    Base for partial updates: fields left out of the request stay unchanged.

    Every field is optional in the request, but the ones listed in NOT_NULL
    may not be set to null explicitly, because their column requires a value.
    """

    NOT_NULL: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def _reject_null_for_required_fields(self) -> Self:
        nulls = sorted(
            name for name in self.model_fields_set & self.NOT_NULL if getattr(self, name) is None
        )
        if nulls:
            raise ValueError(f"{', '.join(nulls)} cannot be null")
        return self


# SQLite stores integers in 64 bits; anything larger cannot be saved.
MAX_SALARY = 2**63 - 1


# ==================== JOB MODELS ====================


def salary_range_error(salary_min: int | None, salary_max: int | None) -> str | None:
    """
    Why a salary range is invalid, in words the user can act on, or None if it is valid.

    A range with only one bound (or none) is always valid: "from" or "up to".
    """
    if salary_min is not None and salary_max is not None and salary_min > salary_max:
        return (
            f"The minimum salary ({salary_min}) cannot be higher than "
            f"the maximum salary ({salary_max})."
        )
    return None


SALARY_FIELDS = ("salary_min", "salary_max")


def salary_fields(data: Any) -> Any:
    """
    Only the salary fields of a request body, to echo back in a salary-range error.

    The rest of the request (a long job description, say) has nothing to do
    with the error. Anything that is not a dict is returned as it is.
    """
    if not isinstance(data, dict):
        return data
    return {key: data[key] for key in SALARY_FIELDS if key in data}


def _check_salary_range(salary_min: int | None, salary_max: int | None) -> None:
    error = salary_range_error(salary_min, salary_max)
    if error:
        # A custom error keeps the message as written, without pydantic's
        # "Value error, " prefix, since the frontend shows it to the user.
        raise PydanticCustomError("salary_range", error)


class JobBase(BaseModel):
    """Job fields shared by requests and responses"""

    company: str = Field(..., min_length=1, max_length=200)
    position: str = Field(..., min_length=1, max_length=200)
    location: str | None = None
    job_url: str | None = None
    salary_min: int | None = Field(None, ge=0, le=MAX_SALARY)
    salary_max: int | None = Field(None, ge=0, le=MAX_SALARY)
    notes: str | None = None
    job_description: str | None = None


class JobCreate(JobBase):
    """Model for creating a new job"""

    status: Stage = Stage.WISHLIST
    date_applied: date | None = None

    @model_validator(mode="after")
    def _salary_range_is_ordered(self) -> Self:
        _check_salary_range(self.salary_min, self.salary_max)
        return self


class JobUpdate(PatchModel):
    """Model for updating a job (all fields optional)"""

    NOT_NULL = frozenset({"company", "position", "status"})

    company: str | None = Field(None, min_length=1, max_length=200)
    position: str | None = Field(None, min_length=1, max_length=200)
    location: str | None = None
    job_url: str | None = None
    salary_min: int | None = Field(None, ge=0, le=MAX_SALARY)
    salary_max: int | None = Field(None, ge=0, le=MAX_SALARY)
    status: Stage | None = None
    date_applied: date | None = None
    notes: str | None = None
    job_description: str | None = None

    @model_validator(mode="after")
    def _salary_range_is_ordered(self) -> Self:
        # Only when both bounds are in the request; a range completed by the
        # value already saved is checked by the endpoint, which can read it.
        _check_salary_range(self.salary_min, self.salary_max)
        return self


class Job(JobBase):
    """
    Complete job model with all fields.

    Status is a plain string on output so jobs saved before statuses were
    validated can still be read.
    """

    id: int
    status: str
    date_added: date
    date_applied: date | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class StatusChange(BaseModel):
    """One entry of a job's status history"""

    id: int
    job_id: int
    from_status: str | None = None
    to_status: str
    changed_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ==================== CONTACT MODELS ====================


class ContactCreate(BaseModel):
    """A person involved in a job's hiring process (recruiter, hiring manager, ...)"""

    name: str = Field(..., min_length=1, max_length=200)
    role: str | None = Field(None, max_length=200)
    email: str | None = Field(None, max_length=320)
    phone: str | None = Field(None, max_length=50)


class ContactUpdate(PatchModel):
    """Model for updating a contact (all fields optional)"""

    NOT_NULL = frozenset({"name"})

    name: str | None = Field(None, min_length=1, max_length=200)
    role: str | None = Field(None, max_length=200)
    email: str | None = Field(None, max_length=320)
    phone: str | None = Field(None, max_length=50)


class Contact(ContactCreate):
    """Complete contact model"""

    id: int
    job_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ==================== INTERVIEW MODELS ====================


class InterviewCreate(BaseModel):
    """
    One interview round for a job.

    interview_date is the local wall-clock time of the interview, so it
    carries no timezone.
    """

    interview_date: NaiveDatetime
    interview_type: InterviewType = InterviewType.OTHER
    outcome: InterviewOutcome = InterviewOutcome.PENDING
    notes: str | None = None


class InterviewUpdate(PatchModel):
    """Model for updating an interview (all fields optional)"""

    NOT_NULL = frozenset({"interview_date", "interview_type", "outcome"})

    interview_date: NaiveDatetime | None = None
    interview_type: InterviewType | None = None
    outcome: InterviewOutcome | None = None
    notes: str | None = None


class Interview(BaseModel):
    """
    Complete interview model.

    Type and outcome are plain strings on output so rows written before the
    vocabulary was enforced can still be read.
    """

    id: int
    job_id: int
    interview_date: datetime | None = None
    interview_type: str
    outcome: str
    notes: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ScheduledInterview(Interview):
    """An interview together with the job it belongs to"""

    company: str
    position: str


class ResumeBase(BaseModel):
    """Base resume model"""

    filename: str
    file_path: str
    content: str | None = None
    file_type: str | None = None
    notes: str | None = None


class ResumeCreate(BaseModel):
    """
    Model for registering a resume by hand, without a file.

    There is deliberately no file_path: the files the app stores, and later
    deletes, are only the ones it wrote itself through /upload. A file_path
    sent by older clients is ignored.
    """

    filename: str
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
