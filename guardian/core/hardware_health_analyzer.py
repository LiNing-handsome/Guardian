def health(power, mode, cpu, gpu, fan, throttling, capabilities) -> dict:
    thermal_gpu = [item for item in gpu if item["status"] == "VALID"]
    hot = any(item["slowdown_threshold_celsius"] is not None and
              item["temperature_celsius"] >= item["slowdown_threshold_celsius"] for item in thermal_gpu)
    limits = [throttling["cpu"], *throttling["gpu"]]
    cpu_temps = [temp for temp in (cpu.get("package_celsius"), cpu.get("max_core_celsius")) if temp is not None]
    hottest_cpu = max(cpu_temps, default=None)
    cpu_status = ("UNAVAILABLE" if hottest_cpu is None else "CRITICAL" if hottest_cpu >= 100
                  else "WARNING" if hottest_cpu >= 90 else "VALID")
    thermal_limit = any("THERMAL_THROTTLING" in item["reasons"] for item in limits)
    limited = any(item["status"] in ("POWER_LIMIT", "PLATFORM_LIMIT", "CURRENT_LIMIT") for item in limits)
    complete = (cpu["status"] == "VALID" and power["status"] == "VALID" and mode["mode"] != "UNKNOWN"
                and fan["status"] == "VALID" and gpu and len(thermal_gpu) == len(gpu)
                and all(item["status"] != "UNKNOWN" for item in limits))
    return {"status": "CRITICAL" if hot or thermal_limit or cpu_status == "CRITICAL" else
            "WARNING" if limited or cpu_status == "WARNING" else
            "NORMAL" if complete else "UNKNOWN",
            "checks": {"POWER_STATUS": power["status"], "PERFORMANCE_MODE": mode["mode"],
                       "CPU_THERMAL_STATUS": cpu_status,
                       "GPU_THERMAL_STATUS": "CRITICAL" if hot else "VALID" if thermal_gpu else "UNAVAILABLE",
                       "FAN_STATUS": fan["status"], "CPU_THROTTLING": throttling["cpu"]["status"],
                       "GPU_THROTTLING": [item["status"] for item in limits[1:]],
                       "SENSOR_AVAILABILITY": capabilities}}
