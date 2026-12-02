from enum import IntEnum
from typing import TypedDict


class Level(IntEnum):
    UNKNOWN = -1
    NORMAL = 0
    WARNING = 1
    CRITICAL = 2
    EMERGENCY = 3


class Risk(TypedDict):
    level: str
    assessment_status: str
    confidence_notes: list[str]
    reasons: list[dict]
    unavailable: list[str]
    timestamp: str
