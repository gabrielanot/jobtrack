"""Reference data: the vocabularies the frontend builds its options from."""

from fastapi import APIRouter

from ..domain import CLOSED_STAGES, InterviewOutcome, InterviewType, Stage, options

router = APIRouter(prefix="/api/meta", tags=["meta"])


@router.get("")
def get_meta():
    """Get the allowed values and labels for every enumerated field"""
    return {
        "stages": [
            {**option, "closed": option["value"] in CLOSED_STAGES} for option in options(Stage)
        ],
        "interview_types": options(InterviewType),
        "interview_outcomes": options(InterviewOutcome),
    }
