def advice(profile, status, report, active_tasks=0):
    actions = {
        "READY": ["Proceed within the evaluated concurrency and monitor for load changes."],
        "CAUTION": ["Consider staged execution or fewer concurrent workers; reassess between stages."],
        "DEFER": ["Consider delaying or freeing resources yourself, then take a fresh snapshot."],
        "UNKNOWN": ["Refresh missing measurements or provide workload and target-device details."],
    }[status].copy()
    if profile["priority"] in ("CRITICAL", "HIGH") or profile["urgency"] in ("IMMEDIATE", "URGENT"):
        actions.append("For urgent work, consider a smaller first stage and coordinate with concurrent tasks.")
    if profile["interruptibility"] == "NON_INTERRUPTIBLE":
        actions.append("Check sustained headroom before starting a non-interruptible stage.")
    if active_tasks or profile["concurrency"] > 1:
        actions.append("Account for overlapping task demand before starting additional workers.")
    processes = report.get("processes", {})
    allowed = ("pid", "name", "cpu_percent", "memory_rss_bytes")
    consumers = {key: [{field: row[field] for field in allowed if field in row} for row in (processes.get(key) or [])[:3]]
                 for key in ("top_cpu", "top_memory")}
    return actions, {"observed_tasks": active_tasks, "process_consumers": consumers,
                     "gpu_process_attribution": "UNAVAILABLE"}
