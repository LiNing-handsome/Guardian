from typing import TypedDict


class ProcessUsage(TypedDict):
    pid: int
    name: str | None
    cpu_percent: float | None
    memory_rss_bytes: int | None
    status: str | None
    create_time: str | None
