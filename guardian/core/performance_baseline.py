from collections import deque
from statistics import mean, median
from math import ceil, isfinite


class Baseline:
    def __init__(self):
        self.groups = {}
        self.opportunities = {}

    def record(self, report, resources, elapsed, stamp):
        mode, power = report["performance_mode"], report["power_state"]
        group = (mode["mode"], power["source"], report.get("task_type", "UNSPECIFIED"),
                 mode.get("verification", "UNKNOWN"), mode.get("source"))
        cpu = report["thermal"]["cpu"]
        device = report["device"]
        identity = (device.get("system_sku"), device.get("bios_version"))
        values = [
            ("cpu_percent", "psutil", resources["cpu"].get("cpu_percent")),
            ("cpu_mhz", "Windows", report["throttling"]["cpu"]["current_mhz"]),
            ("cpu_package_celsius", (cpu["package_sensor"] or {}).get("identifier"), cpu["package_celsius"]),
            ("cpu_watts", (cpu["power_sensor"] or {}).get("identifier"), cpu["power_watts"]),
            ("ram_used_bytes", "Windows", resources["memory"].get("memory_used_bytes")),
            ("monitor_elapsed_seconds", "monotonic", elapsed),
        ]
        gpus = resources["gpu"].get("devices") or [{}]
        for i, row in enumerate(gpus):
            source = (i, row.get("gpu_name"), row.get("backend"))
            for key in ("gpu_percent", "gpu_core_clock_mhz", "gpu_temperature_celsius", "gpu_power_watts"):
                values.append((key, source, row.get(key)))
            memory = row.get("memory") or {}
            values.append(("gpu_memory_used_bytes", source,
                           memory.get("used_bytes") if memory.get("comparable") else None))
        window = self.opportunities.setdefault(group, deque(maxlen=360))
        if window and stamp <= window[-1]:
            return
        window.append(stamp)
        if group not in self.groups:
            self.groups[group] = {}
        for name, source, value in values:
            key = (name, str(source or "UNAVAILABLE"), identity)
            series = self.groups[group].setdefault(key, deque(maxlen=360))
            if type(value) in (int, float) and isfinite(value) and source is not None:
                series.append((stamp, value))

    def summary(self):
        groups = []
        for group, metrics in self.groups.items():
            mode, power, task, verification, provenance = group
            window = self.opportunities[group]
            for key, series in list(metrics.items()):
                while series and series[0][0] < window[0]:
                    series.popleft()
            stats, coverage = [], []
            for (metric, source, identity), series in metrics.items():
                count = len(series)
                row = dict(metric=metric, source=source, device_sku=identity[0], bios=identity[1],
                           count=count, start=series[0][0] if count else None,
                           end=series[-1][0] if count else None, opportunities=len(window),
                           valid_rate=count / len(window))
                coverage.append({"metric": metric, "source": source, "count": count,
                                 "opportunities": len(window), "valid_rate": count / len(window)})
                if not count:
                    continue
                if count >= 30 and (series[-1][0] - series[0][0]).total_seconds() >= 120:
                    values = sorted(value for _, value in series)
                    row.update(status="OBSERVED", mean=mean(values), median=median(values),
                               p95=values[ceil(count * .95) - 1], max=values[-1])
                else:
                    row["status"] = "INSUFFICIENT"
                if count:
                    row["start"], row["end"] = row["start"].isoformat(), row["end"].isoformat()
                stats.append(row)
            groups.append({"mode": mode, "power": power, "task_type": task, "mode_verification": verification,
                           "mode_source": provenance, "metrics": stats, "coverage": coverage,
                           "window_start": window[0].isoformat(), "window_end": window[-1].isoformat(),
                           "baseline_status": "OBSERVED" if any(s["status"] == "OBSERVED" for s in stats)
                           else "INSUFFICIENT"})
        return {"groups": groups, "minimum_samples": 30, "minimum_seconds": 120,
                "baseline_status": "OBSERVED" if any(g["baseline_status"] == "OBSERVED" for g in groups)
                else "INSUFFICIENT",
                "scope": "CURRENT_SESSION"}
