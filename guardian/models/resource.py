from typing import TypedDict


class GpuMemory(TypedDict):
    total_bytes: int | None
    used_bytes: int | None
    free_bytes: int | None
    reserved_bytes: int | None
    raw_used_bytes: int | None
    raw_free_bytes: int | None
    raw_total_bytes: int | None
    accounting_mode: str
    comparable: bool


class Resources(TypedDict):
    cpu: dict
    memory: dict
    gpu: dict
    disk: dict
