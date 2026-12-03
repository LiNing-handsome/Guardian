import math
import re
from datetime import datetime


def sensors(rows: list[dict], stamp: str | None, now: datetime) -> tuple[dict, list]:
    cpu = dict(status="UNAVAILABLE", package_celsius=None, package_sensor=None, max_core_celsius=None,
               cores=[], motherboard=[], power_watts=None, power_sensor=None, source=None, timestamp=None)
    fans = []
    if not stamp or not 0 <= (now - datetime.fromisoformat(stamp)).total_seconds() <= 15:
        return cpu, fans
    for row in rows:
        name, path, kind, v = (row.get(k) for k in ("Name", "Identifier", "SensorType", "Value"))
        if not isinstance(name, str) or not isinstance(path, str) or type(v) not in (int, float) or not math.isfinite(v):
            continue
        unit = row.get("Unit")
        standard = {"Temperature": "C", "Fan": "RPM", "Power": "W"}
        if unit is not None and unit != standard.get(kind):
            continue
        segment = path.split("/")[1:2]
        cpu_path = segment in (["intelcpu"], ["amdcpu"])
        sensor = dict(name=name, identifier=path, source="LibreHardwareMonitor.WMI", timestamp=stamp,
                      status="VALID", sensor_type=kind, unit=standard[kind] if kind in standard else None)
        if kind == "Temperature" and -30 <= v <= 125:
            if cpu_path and name == "CPU Package":
                cpu.update(package_celsius=v, package_sensor=sensor)
            elif cpu_path and re.fullmatch(r"CPU Core #\d+(?: \(.*\))?", name):
                cpu["cores"].append(sensor | {"celsius": v})
            elif not cpu_path and segment in (["lpc"], ["motherboard"]):
                cpu["motherboard"].append(sensor | {"celsius": v})
        elif kind == "Fan" and 0 <= v <= 25000:
            fans.append(sensor | {"rpm": v})
        elif kind == "Power" and cpu_path and name == "CPU Package" and 0 <= v <= 500:
            cpu.update(power_watts=v, power_sensor=sensor)
    if cpu["cores"]:
        cpu["max_core_celsius"] = max(core["celsius"] for core in cpu["cores"])
    if cpu["package_sensor"] or cpu["cores"]:
        cpu.update(status="VALID", source="LibreHardwareMonitor.WMI", timestamp=stamp)
    return cpu, fans


def gpu_thermal(rows: list) -> list:
    return [dict(name=r.get("gpu_name"), source=r.get("backend"), timestamp=r.get("timestamp"),
                 sensor_name="GPU die temperature", temperature_celsius=r.get("gpu_temperature_celsius"),
                 slowdown_threshold_celsius=r.get("gpu_slowdown_temperature_celsius"),
                 power_watts=r.get("gpu_power_watts"), core_clock_mhz=r.get("gpu_core_clock_mhz"),
                 memory_clock_mhz=r.get("gpu_memory_clock_mhz"), utilization_percent=r.get("gpu_percent"),
                 status="VALID" if r.get("gpu_temperature_celsius") is not None else "UNAVAILABLE")
            for r in rows]
