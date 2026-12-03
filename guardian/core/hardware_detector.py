import platform
import os
from datetime import datetime, timezone
from collections.abc import Callable

import psutil

from guardian.adapters import windows_adapter
from guardian.models.hardware import Hardware


def read(api: Callable, *args, **kwargs):
    try:
        return api(*args, **kwargs)
    except (OSError, psutil.Error, NotImplementedError):
        return None


def iso_time(seconds: float | None = None) -> str:
    time = datetime.now(timezone.utc) if seconds is None else datetime.fromtimestamp(seconds, timezone.utc)
    return time.isoformat()


def physical_memory() -> dict:
    vm = read(psutil.virtual_memory)
    return {
        "memory_total_bytes": vm.total if vm else None,
        "memory_available_bytes": vm.available if vm else None,
        "memory_used_bytes": vm.total - vm.available if vm else None,
        "memory_percent": vm.percent if vm else None,
    }


def detect(profile: dict, nvidia_devices: list[dict] | None) -> Hardware:
    cim = windows_adapter.hardware_info()
    gpus = [
        {"gpu_name": row["gpu_name"], "gpu_vendor": "NVIDIA",
         "gpu_memory_total_bytes": row["gpu_memory_total_bytes"],
         "gpu_driver_version": row["gpu_driver_version"]}
        for row in nvidia_devices or []
    ]
    for row in cim.get("gpu") or []:
        match = next((gpu for gpu in gpus if (gpu["gpu_name"] or "").casefold() ==
                      (row.get("Name") or "").casefold()), None)
        if match:
            match["gpu_driver_version"] = match["gpu_driver_version"] or row.get("DriverVersion")
            continue
        gpus.append({"gpu_name": row.get("Name"), "gpu_vendor": row.get("AdapterCompatibility"),
                     "gpu_memory_total_bytes": None, "gpu_driver_version": row.get("DriverVersion")})
    boot = read(psutil.boot_time)
    return Hardware(
        manufacturer=cim.get("manufacturer"), model=cim.get("model"),
        system_sku=cim.get("system_sku"), system_product=cim.get("system_product"),
        motherboard=cim.get("motherboard"), bios_release_date=cim.get("bios_release_date"),
        windows_build=cim.get("windows_build"), cpu_nominal_max_clock_mhz=cim.get("cpu_nominal_max_clock_mhz"),
        cpu_base_clock_mhz=None,
        system_family=cim.get("system_family"), model_override=profile["model_override"],
        windows_version=cim.get("windows_version") or
        (platform.platform() if windows_adapter.is_windows() else None),
        bios_version=cim.get("bios_version"), boot_time=iso_time(boot) if boot is not None else None,
        ac_connected=windows_adapter.ac_connected(), memory=physical_memory(), gpu=gpus or None,
        cpu={"cpu_name": cim.get("cpu_name"),
             "cpu_physical_cores": read(psutil.cpu_count, logical=False),
             "cpu_logical_threads": read(psutil.cpu_count), "cpu_architecture": os.environ.get("PROCESSOR_ARCHITEW6432") or platform.machine() or None},
    )
