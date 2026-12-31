"""Shared identifiers for league sport and scoring, independent of provider IDs."""
from enum import Enum


class Sport(str, Enum):
    FOOTBALL = "football"
    BASKETBALL = "basketball"
    BASEBALL = "baseball"
    HOCKEY = "hockey"


class ScoringType(str, Enum):
    HEAD_TO_HEAD_POINTS = "head_to_head_points"
    HEAD_TO_HEAD_CATEGORIES = "head_to_head_categories"
    ROTISSERIE = "rotisserie"


def supports_demo_build(sport: str, scoring_type: str) -> bool:
    """Return whether the local service has a fictional example for this format."""
    if scoring_type == ScoringType.HEAD_TO_HEAD_POINTS:
        return sport in (Sport.FOOTBALL, Sport.BASKETBALL)
    return sport in (Sport.BASKETBALL, Sport.BASEBALL, Sport.HOCKEY) and scoring_type in (
        ScoringType.HEAD_TO_HEAD_CATEGORIES, ScoringType.ROTISSERIE)
