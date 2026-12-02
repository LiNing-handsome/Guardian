from typing import TypedDict


class Hardware(TypedDict):
    manufacturer: str | None
    model: str | None
    system_family: str | None
    model_override: str | None
    windows_version: str | None
    bios_version: str | None
    boot_time: str | None
    ac_connected: bool | None
    cpu: dict
    memory: dict
    gpu: list[dict] | None
