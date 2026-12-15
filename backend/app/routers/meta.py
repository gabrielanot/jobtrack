"""Reference data: the vocabularies the frontend builds its options from."""

from fastapi import APIRouter

from ..ats_service import setup_problem, setup_problem_code
from ..domain import CLOSED_STAGES, InterviewOutcome, InterviewType, Stage, options

router = APIRouter(prefix="/api/meta", tags=["meta"])


@router.get("")
def get_meta():
    """Get the allowed values and labels for every enumerated field"""
    problem = setup_problem()
    return {
        "stages": [
            {**option, "closed": option["value"] in CLOSED_STAGES} for option in options(Stage)
        ],
        "interview_types": options(InterviewType),
        "interview_outcomes": options(InterviewOutcome),
        # Lets the UI explain up front why the AI features are off (no API
        # key, or an unsupported model), instead of letting the user fill a
        # form only to get a 503. Both problem fields are None when AI is on.
        "ai_enabled": problem is None,
        "ai_problem": problem,
        "ai_problem_code": setup_problem_code(),
    }
