import time

from guardian.models.risk import Level, Risk

GIB = 1024 ** 3


class RiskAnalyzer:
    def __init__(self, thresholds: dict) -> None:
        self.thresholds = thresholds
        self.states: dict[str, tuple[Level, list[float | None], float, float]] = {}
        self.reasons: dict[str, dict] = {}
        self.missing: set[str] = set()

    def analyze(self, resources: dict, timestamps: dict[str, str], fresh: set[str],
                timestamp: str, now: float | None = None) -> Risk:
        now = time.monotonic() if now is None else now
        t = self.thresholds
        memory = resources["memory"]
        gpu = resources["gpu"]["devices"] or []
        disk = resources["disk"]
        specs = [
            ("memory", "memory_available_bytes", memory["memory_available_bytes"],
             [-t["memory"][f"{key}_available_gb"] * GIB for key in ("warning", "critical", "emergency")],
             0, t["hysteresis"]["available_gb"] * GIB, True),
            ("memory", "commit_percent", memory["commit_percent"],
             [t["commit"][f"{key}_percent"] for key in ("warning", "critical", "emergency")],
             t["commit"]["sustained_seconds"], t["hysteresis"]["percent_points"], False),
            ("cpu", "cpu_percent", resources["cpu"]["cpu_percent"],
             [t["cpu"]["warning_percent"], t["cpu"]["critical_percent"]],
             t["cpu"]["sustained_seconds"], t["hysteresis"]["percent_points"], False),
            ("disk", "disk_activity_percent", disk["disk_activity_percent"],
             [t["disk"]["warning_activity_percent"], t["disk"]["critical_activity_percent"]],
             t["disk"]["sustained_seconds"], t["hysteresis"]["percent_points"], False),
        ]
        for group, metric, values, limits, margin, lower in (
            ("disk", "disk_free_bytes", [row["disk_free_bytes"] for row in disk["volumes"] or []],
             [-t["disk"][f"{level}_free_gb"] * GIB for level in ("warning", "critical")],
             t["hysteresis"]["available_gb"] * GIB, True),
            ("gpu", "gpu_memory_percent",
             [100 * row["memory"]["used_bytes"] / row["memory"]["total_bytes"]
              if row.get("memory", {}).get("comparable") and row["memory"]["accounting_mode"] == "TOTAL_MINUS_FREE"
              else None
              for row in gpu],
             [t["gpu"][f"{level}_memory_percent"] for level in ("warning", "critical")],
             t["hysteresis"]["percent_points"], False),
            ("gpu", "gpu_temperature_celsius", [row["gpu_temperature_celsius"] for row in gpu],
             [t["gpu"][f"{level}_temperature_celsius"] for level in ("warning", "critical")],
             t["hysteresis"]["temperature_celsius"], False),
        ):
            partial = metric + "[partial]"
            if values and any(item is None for item in values) and any(item is not None for item in values):
                self.missing.add(partial)
            else:
                self.missing.discard(partial)
            observed = [value for value in values if value is not None]
            value = (min(observed) if lower else max(observed)) if observed else None
            specs.append((group, metric, value, limits, 0, margin, lower))

        for group, metric, value, limits, duration, margin, lower in specs:
            if group not in fresh and metric in self.states:
                continue
            if value is None:
                self.states.pop(metric, None)
                self.reasons.pop(metric, None)
                self.missing.add(metric)
                continue
            self.missing.discard(metric)
            score = -value if lower else value
            active, starts, previous, last = self.states.get(
                metric, (Level.NORMAL, [None] * len(limits), score, now)
            )
            cadence = t["monitoring"][f"{group}_interval_seconds"]
            if duration and now - last > 3 * cadence:
                starts = [None] * len(limits)
                active = Level.NORMAL

            while active and score < limits[active - 1] - margin:
                active = Level(active - 1)
            for index, threshold in enumerate(limits):
                level = Level(index + 1)
                crossed = score > threshold if lower and level == Level.EMERGENCY else score >= threshold
                if metric == "commit_percent" and level == Level.EMERGENCY:
                    crossed = crossed and score > previous
                if not crossed:
                    starts[index] = None
                    continue
                if starts[index] is None:
                    starts[index] = now
                if level > active and now - starts[index] >= duration:
                    active = level
            self.states[metric] = active, starts, score, now
            if active:
                self.reasons[metric] = {
                    "metric": metric, "level": active.name, "value": value,
                    "threshold": abs(limits[active - 1]), "timestamp": timestamps[group],
                    "trend": "rising" if score > previous else "easing" if score < previous else "steady",
                    "message": f"{metric} triggered {active.name} (including recovery hysteresis)",
                }
            else:
                self.reasons.pop(metric, None)
        reasons = sorted(self.reasons.values(), key=lambda reason: -Level[reason["level"]])
        anchored = any(metric in self.states for metric in ("cpu_percent", "memory_available_bytes"))
        status = "INSUFFICIENT" if not anchored else "DEGRADED" if self.missing else "HEALTHY"
        level = reasons[0]["level"] if reasons else (Level.UNKNOWN.name if not anchored else Level.NORMAL.name)
        return Risk(level=level, assessment_status=status,
                    confidence_notes=["Unavailable: " + ", ".join(sorted(self.missing))] if self.missing else [],
                    reasons=reasons, unavailable=sorted(self.missing), timestamp=timestamp)
