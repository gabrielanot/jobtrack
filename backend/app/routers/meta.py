"""Reference data: the vocabularies the frontend builds its options from."""

from fastapi import APIRouter

from ..domain import InterviewOutcome, InterviewType, options

router = APIRouter(prefix="/api/meta", tags=["meta"])


@router.get("")
def get_meta():
    """Get the allowed values and labels for every enumerated field"""
    return {
        "interview_types": options(InterviewType),
        "interview_outcomes": options(InterviewOutcome),
    }
