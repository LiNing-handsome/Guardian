from typing import TypedDict

TASK_TYPES = ("CODE_ANALYSIS", "BUILD_TEST", "LOCAL_AI_INFERENCE", "DATA_PROCESSING",
              "BROWSER_AUTOMATION", "FILE_PROCESSING", "UNKNOWN")
COMPLEXITIES = ("LOW", "MEDIUM", "HIGH", "VERY_HIGH", "UNKNOWN")
SOURCES = ("USER_PROVIDED", "SKILL_INFERRED", "HISTORICAL_PROFILE", "HEURISTIC")


class TaskProfile(TypedDict):
    task_id: str
    task_type: str
    complexity: str
    estimated_duration_minutes: float | None
    workload_size: str
    concurrency: int
    hardware_requirements: dict[str, bool]
    priority: str
    urgency: str
    interruptibility: str
    profile_source: str
    created_at: str
    workload: dict
