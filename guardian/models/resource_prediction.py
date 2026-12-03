from typing import TypedDict


class Estimate(TypedDict):
    unit: str
    p50: float | None
    p90: float | None
    confidence: str
    source: str
    sample_count: int
