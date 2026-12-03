import csv
import ctypes
import os
import subprocess
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

import pynvml as nv

from guardian.models.resource import GpuMemory

FIELDS = (
    "gpu_name", "gpu_driver_version", "gpu_percent", "gpu_memory_total_bytes",
    "gpu_memory_used_bytes", "gpu_memory_free_bytes", "gpu_temperature_celsius",
    "gpu_power_watts", "gpu_power_limit_watts",
)
QUERY = "name,driver_version,utilization.gpu,memory.total,memory.used,memory.free,temperature.gpu,power.draw,power.limit,memory.reserved"
MIB = 1024 ** 2


def optional(read: Callable, *args):
    try:
        value = read(*args)
        return value.decode(errors="replace") if isinstance(value, bytes) else value
    except nv.NVMLError:
        return None


def watts(value: int | None) -> float | None:
    return value / 1000 if value is not None else None


def number(raw: str, factor: int = 1) -> float | int | None:
    try:
        value = float(raw)
        if not 0 <= value < float("inf"):
            return None
        return int(value * factor) if factor != 1 else value
    except ValueError:
        return None


def trusted_smi(configured: str | None = None) -> Path | None:
    candidates = []
    if configured:
        candidates.append(Path(configured))
    if os.name == "nt":
        buffer = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.kernel32.GetSystemDirectoryW(buffer, len(buffer)):
            candidates.append(Path(buffer.value) / "nvidia-smi.exe")
        # CSIDL_PROGRAM_FILES; avoids PATH and the working directory.
        if ctypes.windll.shell32.SHGetFolderPathW(None, 38, None, 0, buffer) == 0:
            candidates.append(Path(buffer.value) / "NVIDIA Corporation/NVSMI/nvidia-smi.exe")
    for path in candidates:
        if path.is_absolute() and path.name.lower() == "nvidia-smi.exe" and path.is_file() and os.access(path, os.X_OK):
            resolved = path.resolve()
            if resolved == path:
                return resolved
    return None


def contract(row: dict, source: str, reserved: int | None = None) -> dict:
    total, used, free = (row[f"gpu_memory_{key}_bytes"] for key in ("total", "used", "free"))
    valid = type(total) is int and type(free) is int and total > 0 and 0 <= free <= total
    memory = GpuMemory(total_bytes=total if type(total) is int and total > 0 else None,
                       free_bytes=free if valid else None, used_bytes=total - free if valid else None,
                  reserved_bytes=reserved, raw_used_bytes=used, raw_total_bytes=total, raw_free_bytes=free,
                  accounting_mode="TOTAL_MINUS_FREE" if valid else "UNKNOWN", comparable=valid)
    return row | {"memory": memory, "gpu_memory_total_bytes": memory["total_bytes"],
                  "gpu_memory_free_bytes": memory["free_bytes"], "gpu_memory_used_bytes": memory["used_bytes"], "backend": source, "backend_version": None,
                  "timestamp": datetime.now(timezone.utc).isoformat(),
                  "data_quality": {"status": "VALID" if valid else "DEGRADED",
                                   "warnings": [] if valid else ["Invalid total/free memory"]}}


class Nvidia:
    def __init__(self, smi_path: str | None = None) -> None:
        self.smi_path = trusted_smi(smi_path)
        self.initialized = False

    def __enter__(self):
        try:
            nv.nvmlInit()
            self.initialized = True
        except nv.NVMLError:
            pass
        return self

    def __exit__(self, *exc) -> None:
        if self.initialized:
            optional(nv.nvmlShutdown)
            self.initialized = False

    def scan(self) -> dict:
        devices = self.read_nvml() if self.initialized else []
        if devices and all(row['gpu_name'] is not None and row['gpu_percent'] is not None
                           and row['gpu_memory_total_bytes'] is not None
                           and row['gpu_memory_used_bytes'] is not None for row in devices):
            return {"backend": "nvml", "devices": devices, "unavailable_reason": None}
        fallback, reason = self.read_smi()
        if devices and fallback:
            for row in devices:
                matches = [item for item in fallback if item["gpu_name"] == row["gpu_name"]]
                if len(matches) != 1 or sum(item["gpu_name"] == row["gpu_name"] for item in devices) != 1:
                    continue
                extra = matches[0]
                if not row["memory"]["comparable"] and extra["memory"]["comparable"]:
                    # Replace the whole memory observation, never combine two samples' total/free.
                    for key in ("memory", "backend", "backend_version", "timestamp", "data_quality",
                                "gpu_memory_used_bytes", "gpu_memory_free_bytes", "gpu_memory_total_bytes"):
                        row[key] = extra[key]
                for key in ("gpu_percent", "gpu_temperature_celsius", "gpu_power_watts", "gpu_power_limit_watts"):
                    if row[key] is None:
                        row[key] = extra[key]
            return {"backend": "nvml+nvidia-smi", "devices": devices, "unavailable_reason": None,
                    "executable": str(self.smi_path)}
        if fallback:
            return {"backend": "nvidia-smi", "devices": fallback, "unavailable_reason": None,
                    "executable": str(self.smi_path)}
        return {"backend": "nvml" if devices else None, "devices": devices or None, "unavailable_reason": reason}

    def read_nvml(self) -> list[dict]:
        count = optional(nv.nvmlDeviceGetCount)
        driver = optional(nv.nvmlSystemGetDriverVersion)
        backend_version = optional(nv.nvmlSystemGetNVMLVersion)
        devices = []
        for index in range(count or 0):
            handle = optional(nv.nvmlDeviceGetHandleByIndex, index)
            if handle is None:
                continue
            version = getattr(nv, "nvmlMemory_v2", None)
            memory = optional(nv.nvmlDeviceGetMemoryInfo, handle, version) if version else None
            source = "nvml-v2" if memory is not None else "nvml-v1"
            if memory is None:
                memory = optional(nv.nvmlDeviceGetMemoryInfo, handle)
            util = optional(nv.nvmlDeviceGetUtilizationRates, handle)
            event_mask = optional(nv.nvmlDeviceGetCurrentClocksEventReasons, handle) if hasattr(
                nv, "nvmlDeviceGetCurrentClocksEventReasons") else None
            event_source = "NVML.CurrentClocksEventReasons"
            if event_mask is None:
                event_mask = optional(nv.nvmlDeviceGetCurrentClocksThrottleReasons, handle)
                event_source = "NVML.CurrentClocksThrottleReasons"
            extra = {"gpu_clock_event_mask": event_mask, "gpu_clock_event_source": event_source if event_mask is not None else None,
                     "gpu_core_clock_mhz": optional(nv.nvmlDeviceGetClockInfo, handle, nv.NVML_CLOCK_GRAPHICS),
                     "gpu_memory_clock_mhz": optional(nv.nvmlDeviceGetClockInfo, handle, nv.NVML_CLOCK_MEM),
                     "gpu_slowdown_temperature_celsius": optional(nv.nvmlDeviceGetTemperatureThreshold,
                                                                    handle, nv.NVML_TEMPERATURE_THRESHOLD_SLOWDOWN)}
            devices.append(contract(dict(zip(FIELDS, (
                optional(nv.nvmlDeviceGetName, handle), driver, getattr(util, "gpu", None),
                getattr(memory, "total", None), getattr(memory, "used", None),
                getattr(memory, "free", None),
                optional(nv.nvmlDeviceGetTemperature, handle, nv.NVML_TEMPERATURE_GPU),
                watts(optional(nv.nvmlDeviceGetPowerUsage, handle)),
                watts(optional(nv.nvmlDeviceGetEnforcedPowerLimit, handle)),
            ), strict=True)), source, getattr(memory, 'reserved', None)) | {"backend_version": backend_version} | extra)
        return devices

    def read_smi(self) -> tuple[list[dict], str | None]:
        if self.smi_path is None:
            return [], 'Trusted nvidia-smi.exe unavailable'
        for query in (QUERY, QUERY.removesuffix(",memory.reserved")):
            try:
                result = subprocess.run(
                    [str(self.smi_path), f"--query-gpu={query}", "--format=csv,noheader,nounits"],
                    capture_output=True, encoding="utf-8", errors="replace", timeout=2, check=True,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                break
            except subprocess.CalledProcessError:
                if query == QUERY:
                    continue
                return [], "NVIDIA query unsupported"
            except (OSError, subprocess.TimeoutExpired) as error:
                return [], f"NVIDIA telemetry unavailable ({type(error).__name__})"
        rows = []
        for row in csv.reader(result.stdout.splitlines(), skipinitialspace=True):
            if len(row) in (len(FIELDS), len(FIELDS) + 1):
                values = [row[0] or None, row[1] or None]
                values.extend(number(item, MIB if 3 <= index <= 5 else 1)
                              for index, item in enumerate(row[2:len(FIELDS)], start=2))
                rows.append(contract(dict(zip(FIELDS, values, strict=True)), 'nvidia-smi',
                                     number(row[-1], MIB) if len(row) > len(FIELDS) else None))
        return rows, None if rows else "No NVIDIA devices reported"
