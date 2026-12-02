import json
from typing import Any

from guardian import __version__
from guardian.core.hardware_detector import iso_time


def envelope(**values: Any) -> dict:
    report = {
        "guardian_version": __version__, "timestamp": iso_time(),
        "device": {}, "resources": {"cpu": {}, "memory": {}, "gpu": {}, "disk": {}},
        "processes": {"top_cpu": None, "top_memory": None}, "schema_version": 2, "risk": {"level": "UNKNOWN", "assessment_status": "INSUFFICIENT",
            "reasons": [], "unavailable": ["resource_assessment"], "confidence_notes": ["No resource assessment requested"],
            "timestamp": iso_time()},
    } | values
    quality: dict[str, list[str]] = {"available": [], "unavailable": []}

    def walk(value: Any, path: str) -> None:
        if isinstance(value, dict) and value:
            for key, item in value.items():
                walk(item, f"{path}.{key}" if path else key)
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            for index, item in enumerate(value):
                walk(item, f"{path}[{index}]")
        else:
            quality["unavailable" if value is None or value == {} else "available"].append(path)

    for key in ("device", "resources", "processes", "risk"):
        walk(report[key], key)
    return report | {"data_quality": quality}


def emit(report: dict) -> None:
    print(json.dumps(report, ensure_ascii=True, allow_nan=False, indent=2), flush=True)
