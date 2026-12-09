"""
Vocabulary of the hiring process.

These enums are the single source of truth for the values the API accepts and
the options the frontend offers (served through /api/meta). Stored values are
stable identifiers: rename a label freely, but never change a value without a
data migration, or historical rows stop matching.
"""

from enum import StrEnum


class Stage(StrEnum):
    """Where a job application stands. Declared in pipeline order."""

    WISHLIST = "wishlist"
    APPLIED = "applied"
    SCREENING = "screening"
    INTERVIEWING = "interviewing"
    OFFER = "offer"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    REJECTED = "rejected"
    WITHDRAWN = "withdrawn"
    GHOSTED = "ghosted"


# The steps an application moves through on the way to a job, in order.
FUNNEL: tuple[Stage, ...] = (
    Stage.APPLIED,
    Stage.SCREENING,
    Stage.INTERVIEWING,
    Stage.OFFER,
    Stage.ACCEPTED,
)

# Stages that end an application; nothing further is expected to happen.
CLOSED_STAGES: frozenset[Stage] = frozenset(
    {Stage.ACCEPTED, Stage.DECLINED, Stage.REJECTED, Stage.WITHDRAWN, Stage.GHOSTED}
)

# Closing stages are not funnel steps themselves, but some prove a step was
# reached: an offer must exist to be declined, an application to be rejected.
# Withdrawing proves nothing, since a job can be dropped straight from the wishlist.
_IMPLIED_FUNNEL_STEP: dict[Stage, Stage] = {
    Stage.DECLINED: Stage.OFFER,
    Stage.REJECTED: Stage.APPLIED,
    Stage.GHOSTED: Stage.APPLIED,
}


def funnel_depth(status: str) -> int:
    """
    How many funnel steps a job in this status is known to have reached.

    0 means none (wishlist, withdrawn, or a value from before statuses were
    validated); 1 is applied, up to len(FUNNEL) for an accepted offer.
    """
    try:
        stage = Stage(status)
    except ValueError:
        return 0
    step = _IMPLIED_FUNNEL_STEP.get(stage, stage)
    return FUNNEL.index(step) + 1 if step in FUNNEL else 0


class InterviewType(StrEnum):
    PHONE_SCREEN = "phone_screen"
    TECHNICAL = "technical"
    BEHAVIORAL = "behavioral"
    CASE_STUDY = "case_study"
    ONSITE = "onsite"
    FINAL = "final"
    OTHER = "other"


class InterviewOutcome(StrEnum):
    PENDING = "pending"
    PASSED = "passed"
    FAILED = "failed"
    CANCELLED = "cancelled"


def label(value: str) -> str:
    """Human-readable label for a stored value: 'phone_screen' -> 'Phone screen'."""
    return value.replace("_", " ").capitalize()


def options(enum: type[StrEnum]) -> list[dict[str, str]]:
    """The members of a vocabulary as value/label pairs, in declaration order."""
    return [{"value": member.value, "label": label(member.value)} for member in enum]
