from typing import TypedDict


class Hardware(TypedDict):
    system_sku: str | None
    system_product: str | None
    motherboard: dict | None
    bios_release_date: str | None
    windows_build: str | None
    cpu_nominal_max_clock_mhz: int | None
    cpu_base_clock_mhz: int | None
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
