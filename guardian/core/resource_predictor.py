from math import ceil
from statistics import median

from guardian.models.resource_prediction import Estimate

# Cold-start planning assumptions at medium complexity and concurrency one.
RULES = {
    "CODE_ANALYSIS": (1.5, 2, 1), "BUILD_TEST": (2.5, 4, 5), "LOCAL_AI_INFERENCE": (3, 2, 3),
    "DATA_PROCESSING": (3, 3, 4), "BROWSER_AUTOMATION": (1.5, 2, 1), "FILE_PROCESSING": (1, 2, 3),
}
MULTIPLIERS = {"LOW": .6, "MEDIUM": 1, "HIGH": 2, "VERY_HIGH": 3.5, "UNKNOWN": 1.5}
UNITS = {"cpu_average": "%", "cpu_peak": "%", "cpu_cores": "logical_cores", "ram_added": "GiB",
         "ram_peak": "GiB", "gpu_utilization": "%", "gpu_power": "W", "vram_added": "GiB",
         "vram_peak": "GiB", "disk_temp": "GiB", "disk_io": "MiB/s", "duration": "minutes"}


def estimate(metric, values, samples, policy, limited=False) -> Estimate:
    count = len(samples)
    if count >= policy["history_min"]:
        ordered = sorted(samples)
        return Estimate(unit=UNITS[metric], p50=median(ordered), p90=ordered[ceil(count*.9)-1],
                        source="HISTORICAL", sample_count=count,
                        confidence="MEDIUM" if limited or count < policy["history_stable"] else "HIGH")
    if values is not None:
        return Estimate(unit=UNITS[metric], p50=round(values[0], 4), p90=round(values[1], 4),
                        confidence="LOW", source="HEURISTIC", sample_count=count)
    return Estimate(unit=UNITS[metric], p50=None, p90=None, confidence="NONE", source="UNKNOWN", sample_count=count)


def predict(profile, report, history, policy):
    resources = report.get("resources", {})
    cpu = resources.get("cpu") or {}
    threads = cpu.get("cpu_logical_threads")
    hw = report.get("hardware_intelligence", {})
    thermal = hw.get("thermal", {}).get("cpu", {})
    gpu_required = profile["hardware_requirements"]["gpu"]
    notes = []
    if thermal.get("status") != "VALID":
        notes.append("CPU_THERMAL_UNAVAILABLE")
    if hw.get("fan", {}).get("status") != "VALID":
        notes.append("FAN_RPM_UNAVAILABLE")
    if hw.get("performance_mode", {}).get("mode", "UNKNOWN") == "UNKNOWN":
        notes.append("PERFORMANCE_MODE_UNKNOWN")
    if not hw.get("power_state", {}).get("ac_connected"):
        notes.append("AC_UNCONFIRMED_OR_BATTERY")
    if gpu_required and not (resources.get("gpu") or {}).get("devices"):
        notes.append("GPU_UNAVAILABLE")
    if gpu_required and any("RELIABILITY_POLICY" in row.get("reason_codes", [])
                            for row in hw.get("throttling", {}).get("gpu", [])):
        notes.append("GPU_CLOCK_CONSTRAINT_EFFECT_UNMEASURED")

    rule = RULES.get(profile["task_type"])
    ranges = {}
    if rule:
        multiplier = MULTIPLIERS[profile["complexity"]] * profile["concurrency"]
        ram, cores, disk = (v * multiplier for v in rule)
        workload = profile["workload"]
        if workload.get("data_gib") and profile["task_type"] in ("DATA_PROCESSING", "FILE_PROCESSING"):
            disk = max(disk, workload["data_gib"] * profile["concurrency"])
        ranges.update(ram_added=(ram*.5, ram), ram_peak=(ram, ram*1.8), cpu_cores=(cores*.6, cores*1.6),
                      disk_temp=(disk, disk*2))
        if threads:
            ranges.update(cpu_average=(min(100, cores*.6/threads*100), min(100, cores*1.1/threads*100)),
                          cpu_peak=(min(100, cores/threads*100), min(100, cores*1.6/threads*100)))
        bits = {"FP32": 32, "FP16": 16, "BF16": 16, "INT8": 8, "INT4": 4}.get(workload["quantization"])
        if gpu_required and bits and workload["model_parameters_b"]:
            weights = workload["model_parameters_b"] * 10**9 * bits / 8 / 2**30 * profile["concurrency"]
            ranges.update(vram_added=(weights, weights*1.5), vram_peak=(weights*1.25, weights*2))
        if profile["estimated_duration_minutes"]:
            d = profile["estimated_duration_minutes"]
            ranges["duration"] = (d, d*1.5)
    metrics = {key: estimate(key, ranges.get(key), history.get(key, []), policy, bool(notes)) for key in UNITS}
    return {"task_id": profile["task_id"], "metrics": metrics, "confidence_notes": notes,
            "gpu_required": gpu_required, "sustained_cpu_load": "POSSIBLE" if rule and
            (profile["complexity"] in ("HIGH", "VERY_HIGH") or profile["concurrency"] > 1) else "UNKNOWN",
            "cold_start": not any(m["source"] == "HISTORICAL" for m in metrics.values()),
            "context": {"threads": threads, "device_sku": report.get("device", {}).get("system_sku"),
                        "power": hw.get("power_state", {}).get("source"),
                        "mode": hw.get("performance_mode", {}).get("mode")}}
