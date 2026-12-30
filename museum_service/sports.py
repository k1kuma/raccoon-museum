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
    """Only this combination has a synthetic statistics implementation today."""
    return sport == Sport.FOOTBALL and scoring_type == ScoringType.HEAD_TO_HEAD_POINTS
