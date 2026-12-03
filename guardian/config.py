import json
import math
from pathlib import Path
from typing import Any

DEFAULTS = Path(__file__).with_name("defaults")


def validate(value: Any, template: Any, key: str) -> None:
    if isinstance(template, dict):
        if not isinstance(value, dict) or value.keys() != template.keys():
            raise ValueError(f"{key}: expected keys {', '.join(template)}")
        for name, sample in template.items():
            validate(value[name], sample, f"{key}.{name}")
    elif isinstance(template, (int, float)):
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{key}: expected a finite positive number")
        if ("percent" in key and value > 100) or ("interval_seconds" in key and value < 0.1):
            raise ValueError(f"{key}: value outside supported range")
    elif value is None and template is None:
        return
    elif not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key}: expected a nonempty string")


def load_config(directory: Path) -> tuple[dict, dict, dict]:
    config = []
    for name in ("default", "hardware_profile", "thresholds"):
        template = json.loads((DEFAULTS / f"{name}.json").read_text(encoding="utf-8"))
        path = directory / f"{name}.json"
        value = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else template
        if name == "default" and isinstance(value, dict):
            value.setdefault("agent", {})
            if isinstance(value["agent"], dict):
                value["agent"] = template["agent"] | value["agent"]
            value.setdefault("gpu_worker", {})
            if isinstance(value["gpu_worker"], dict):
                value["gpu_worker"] = template["gpu_worker"] | value["gpu_worker"]
            if isinstance(value.get("history"), dict):
                value["history"] = template["history"] | value["history"]
        validate(value, template, name)
        config.append(value)
    default, profile, thresholds = config
    for group, key, cap in (("history", "capacity", 100000), ("history", "max_retries", 12),
                            ("gpu_worker", "max_restarts", 100)):
        if type(default[group][key]) is not int or default[group][key] > cap:
            raise ValueError(f"Invalid {group}.{key}")
    agent = default["agent"]
    for key, maximum in (("history_min", 100), ("history_stable", 100), ("task_retention_days", 3650)):
        if type(agent[key]) is not int or agent[key] > maximum:
            raise ValueError(f"Invalid agent.{key}")
    if agent["history_stable"] < agent["history_min"]:
        raise ValueError("agent.history_stable must be >= history_min")
    if type(default["top_limit"]) is not int:
        raise ValueError("top_limit must be an integer")
    for section, low, high in (
        ("memory", "emergency_available_gb", "critical_available_gb"),
        ("memory", "critical_available_gb", "warning_available_gb"),
        ("cpu", "warning_percent", "critical_percent"),
        ("gpu", "warning_memory_percent", "critical_memory_percent"),
        ("gpu", "warning_temperature_celsius", "critical_temperature_celsius"),
        ("commit", "warning_percent", "critical_percent"),
        ("commit", "critical_percent", "emergency_percent"),
        ("disk", "critical_free_gb", "warning_free_gb"),
        ("disk", "warning_activity_percent", "critical_activity_percent"),
    ):
        if thresholds[section][low] >= thresholds[section][high]:
            raise ValueError(f"{section}.{low} must be below {high}")
    return default, profile, thresholds
