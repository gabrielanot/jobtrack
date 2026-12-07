"""
Vocabulary of the hiring process.

These enums are the single source of truth for the values the API accepts and
the options the frontend offers (served through /api/meta). Stored values are
stable identifiers: rename a label freely, but never change a value without a
data migration, or historical rows stop matching.
"""

from enum import StrEnum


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
