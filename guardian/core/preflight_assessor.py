from datetime import datetime, timezone
from math import isfinite

from guardian.core.task_priority_engine import advice

GIB = 2**30


def fresh(value, now, max_age):
    try:
        age = (now - datetime.fromisoformat(value)).total_seconds()
        return 0 <= age <= max_age
    except (ValueError, TypeError):
        return False


def assess(profile, prediction, report, policy, *, drive=None, gpu_index=0, active_tasks=0, now=None):
    now = now or datetime.now(timezone.utc)
    resources = report.get("resources", {})
    quality = report.get("risk") or {}
    hardware = report.get("hardware_intelligence") or {}
    timestamps = report.get("sample_timestamps") or {}
    required_gpu = profile["hardware_requirements"]["gpu"]
    values = prediction["metrics"]
    comparisons = {}
    missing, reasons, confidence = [], [], []
    hard, soft = False, False

    def observed(group, key):
        return (resources.get(group) or {}).get(key) if fresh(timestamps.get(group), now, policy["fresh_seconds"]) else None

    def compare(label, actual, metric, reserve):
        nonlocal hard, soft
        band = values[metric]
        budget = max(0, actual-reserve) if type(actual) in (float, int) and isfinite(actual) else None
        row = dict(available=actual, budget=budget, reserve=reserve, unit=band["unit"],
                   p50=band["p50"], p90=band["p90"])
        comparisons[label] = row
        if budget is None or band["p90"] is None:
            missing.append(label if budget is None else f"{label}_prediction")
            return
        confidence.append(band["confidence"])
        row["p90_margin"] = budget-band["p90"]
        if budget < band["p50"]:
            hard = True
            reasons.append(f"{label}: headroom below the central planning estimate")
        elif budget < band["p90"]:
            soft = True
            reasons.append(f"{label}: headroom below the upper planning estimate")

    ram = observed("memory", "memory_available_bytes")
    compare("ram", ram/GIB if ram is not None else None, "ram_peak", policy["ram_reserve_gib"])
    cpu = observed("cpu", "cpu_percent")
    compare("cpu", 100-cpu if cpu is not None else None, "cpu_peak", policy["cpu_reserve_percent"])
    if cpu is not None and cpu >= policy["cpu_busy_percent"]:
        soft = True
        reasons.append("CPU already busy")
    volumes = observed("disk", "volumes") or []
    volume = next((v for v in volumes if (v.get("mountpoint") or "").rstrip("/\\").casefold() == drive), None)
    free = volume.get("disk_free_bytes") if volume else None
    compare("disk", free/GIB if free is not None else None, "disk_temp", policy["disk_reserve_gib"])
    comparisons["disk"]["target_volume"] = drive
    gpus = observed("gpu", "devices") or []
    gpu = gpus[gpu_index] if 0 <= gpu_index < len(gpus) else {}
    memory = gpu.get("memory") or {}
    comparisons["gpu"] = {"required": required_gpu, "target_index": gpu_index, "available": bool(gpu),
                          "utilization_percent": gpu.get("gpu_percent"), "concurrent_gpu_headroom": None}
    if required_gpu:
        vram = memory.get("free_bytes") if memory.get("comparable") is True and memory.get("accounting_mode") == "TOTAL_MINUS_FREE" else None
        compare("vram", vram/GIB if vram is not None else None, "vram_peak", policy["vram_reserve_gib"])
        util = gpu.get("gpu_percent")
        if util is None:
            missing.append("gpu_utilization")
        elif util >= policy["gpu_busy_percent"]:
            soft = True
            reasons.append("GPU already busy")
    else:
        comparisons["vram"] = {"required": False}

    if fresh(quality.get("timestamp") or report.get("timestamp"), now, policy["fresh_seconds"]):
        if quality.get("level") in ("CRITICAL", "EMERGENCY"):
            hard = True
            reasons.append("Existing system resource pressure is severe")
        elif quality.get("level") == "WARNING":
            soft = True
            reasons.append("Existing system resource warning")
        if quality.get("assessment_status") == "INSUFFICIENT" or quality.get("level") in (None, "UNKNOWN"):
            missing.append("system_risk")
        elif quality.get("assessment_status") != "HEALTHY":
            soft = True
            reasons.append("Existing resource assessment has missing inputs")
    else:
        missing.append("system_risk")
    thermal_limit = hardware.get("health", {}).get("checks", {})
    thermal_fresh = fresh(hardware.get("data_quality", {}).get("timestamp"), now, policy["fresh_seconds"])
    if thermal_fresh and (thermal_limit.get("CPU_THERMAL_STATUS") == "CRITICAL" or (
            required_gpu and thermal_limit.get("GPU_THERMAL_STATUS") == "CRITICAL")):
        hard = True
        reasons.append("Relevant hardware thermal alert")

    notes = list(prediction["confidence_notes"])
    conf = min(confidence, key=("NONE", "LOW", "MEDIUM", "HIGH").index) if confidence else "NONE"
    if notes and conf == "HIGH":
        conf = "MEDIUM"
    if missing or profile["task_type"] == "UNKNOWN":
        coverage = "INSUFFICIENT"
    elif soft or notes or conf in ("NONE", "LOW"):
        coverage = "DEGRADED"
    else:
        coverage = "HEALTHY"
    status = ("DEFER" if hard else "UNKNOWN" if coverage == "INSUFFICIENT" else
              "CAUTION" if coverage == "DEGRADED" else "READY")
    if conf in ("LOW", "NONE"):
        reasons.append("Insufficient matching historical evidence for a high-confidence decision")
    recommendations, conflicts = advice(profile, status, report, active_tasks)
    return {"status": status, "assessment_status": coverage, "prediction_confidence": conf,
            "task_type": profile["task_type"], "resource_comparison": comparisons,
            "decision_reasons": reasons + notes, "unavailable_metrics": sorted(set(missing)),
            "recommendations": recommendations, "resource_conflicts": conflicts}
