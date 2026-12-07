"""Tests for the hiring-process vocabulary."""

import pytest

from backend.app.domain import FUNNEL, Stage, funnel_depth, label


@pytest.mark.parametrize(
    ("status", "depth"),
    [
        ("wishlist", 0),
        ("applied", 1),
        ("screening", 2),
        ("interviewing", 3),
        ("offer", 4),
        ("accepted", 5),
        ("declined", 4),  # an offer was made
        ("rejected", 1),  # at least applied
        ("ghosted", 1),
        ("withdrawn", 0),  # may never have applied
        ("not a stage", 0),
    ],
)
def test_funnel_depth(status, depth):
    assert funnel_depth(status) == depth


def test_every_stage_has_a_defined_depth():
    assert all(0 <= funnel_depth(stage) <= len(FUNNEL) for stage in Stage)


def test_label():
    assert label("phone_screen") == "Phone screen"
    assert label(Stage.INTERVIEWING) == "Interviewing"
