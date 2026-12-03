from statistics import mean

GIB = 2**30


def comparison(estimate, actual):
    if actual is None or estimate["p50"] is None or estimate["p90"] is None:
        return None
    p50, p90 = estimate["p50"], estimate["p90"]
    return {"actual": actual, "p50": p50, "p90": p90, "error_from_p50": actual-p50,
            "error_from_p90": actual-p90, "covered": p50 <= actual <= p90,
            "direction": "UNDERESTIMATED" if actual > p90 else "OVERESTIMATED" if actual < p50 else "WITHIN_BAND"}


def observations(session, samples):
    trees = [s["tree"] for s in samples if s.get("tree") and s["attribution"] == "VERIFIED_PROCESS_TREE"]
    cpus = [t["cpu_percent"] for t in trees if t["cpu_percent"] is not None]
    elapsed = (session["ended"] or 0)-(session["started"] or 0)
    expected = max(len(samples), 1, int(elapsed/5))
    expected_context = session["prediction"]["context"]
    comparable_environment = bool(expected_context.get("device_sku")) and all(
        all(s.get("context", {}).get(k) == expected_context.get(k)
            for k in ("power", "mode", "threads", "device_sku")) for s in samples
    )
    eligible = (comparable_environment and session["outcome"] == "COMPLETED" and session["state"] == "STOPPED"
                and session["profile"]["task_type"] != "UNKNOWN" and len(trees) >= 4
                and samples and samples[-1]["at"]-samples[0]["at"] >= 15
                and trees and len(trees) == len(samples) and len(trees)/expected >= .8)
    actual = {}
    if eligible:
        actual["ram_peak"] = max(t["uss_growth_gib"] for t in trees)
        if len(cpus) >= 3 and len(cpus)/expected >= .7:
            actual.update(cpu_peak=max(cpus), cpu_average=mean(cpus))
    system = [s["system"] for s in samples]
    def peak(key):
        return max((x[key] for x in system if x.get(key) is not None), default=None)
    target_gpu = session["prediction"].get("context", {}).get("gpu_index", 0)
    gpu = [x["gpu"][target_gpu] for x in system if len(x["gpu"]) > target_gpu]
    gpu_memory = [row["vram_used_bytes"] for row in gpu if row.get("vram_used_bytes") is not None]
    gpu_sources = {(row.get("name"), row.get("backend")) for row in gpu}
    disks = [x["disk_free_bytes"] for x in system if x.get("disk_free_bytes") is not None]
    cpu_system = [x["cpu_percent"] for x in system if x.get("cpu_percent") is not None]
    def gpu_peak(key):
        return max((row[key] for row in gpu if row.get(key) is not None), default=None) if len(gpu_sources) == 1 else None

    context = {"ram_peak_bytes": peak("ram_bytes"), "cpu_peak_percent": peak("cpu_percent"),
               "cpu_average_percent": mean(cpu_system) if cpu_system else None,
               "gpu_peak_percent": gpu_peak("utilization_percent"),
               "gpu_peak_temperature_celsius": gpu_peak("temperature_celsius"),
               "gpu_peak_watts": gpu_peak("watts"), "vram_peak_bytes": gpu_peak("vram_used_bytes"),
               "vram_growth_gib": (max(gpu_memory)-gpu_memory[0])/GIB if len(gpu_memory) >= 2 and len(gpu_sources) == 1 else None,
               "disk_free_drop_gib": (disks[0]-min(disks))/GIB if len(disks) >= 2 else None}
    return actual, {"observed": len(samples), "attributed": len(trees), "valid_rate": len(trees)/expected,
                    "observed_process_metrics": {"ram_peak": max((t["uss_growth_gib"] for t in trees), default=None),
                                                 "cpu_peak": max(cpus, default=None),
                                                 "cpu_average": mean(cpus) if cpus else None},
                    "system_only": context, "attribution": "VERIFIED_PROCESS_TREE" if trees else "SYSTEM_LEVEL_ONLY",
                    "environment_matches_prediction": comparable_environment,
                    "status": "ELIGIBLE" if eligible else "INSUFFICIENT" if samples else "NO_OBSERVATION"}


def detail(session, samples):
    actual, quality = observations(session, samples)
    metrics = session["prediction"]["metrics"]
    output = {k: comparison(metrics[k], value) for k, value in actual.items()}
    context = quality["system_only"]
    diagnostics = {k: comparison(metrics[k], context[field]) for k, field in
                   (("vram_peak", "vram_growth_gib"), ("disk_temp", "disk_free_drop_gib"))}
    return {"actual": actual, "quality": quality, "comparison": output,
            "unattributed_system_comparison_excluded_from_accuracy": diagnostics}


def matching_history(memory, profile, context):
    result = {}
    keys = ("task_type", "complexity", "workload_size", "workload", "concurrency", "hardware_requirements")
    for row in memory.sessions():
        if row["outcome"] != "COMPLETED" or row["state"] != "STOPPED":
            continue
        saved_context = row["prediction"]["context"]
        if (not context.get("device_sku") or any(saved_context.get(key) != value for key, value in context.items())
                or any(profile[k] != row["profile"][k] for k in keys)):
            continue
        actual, _ = observations(row, memory.samples(row["id"]))
        for key, value in actual.items():
            result.setdefault(key, []).append(value)
    return result
