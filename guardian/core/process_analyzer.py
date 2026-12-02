import time

import psutil

from guardian.adapters.windows_adapter import ProcessCounters, is_windows
from guardian.core.hardware_detector import iso_time
from guardian.models.process import ProcessUsage

ATTRS = ("pid", "name")


class ProcessAnalyzer:
    def __init__(self) -> None:
        self.previous: dict[tuple[int, float], tuple[float, float]] = {}
        self.observed: dict[int, psutil.Process] = {}
        self.windows_counters = ProcessCounters() if is_windows() else None

    def sample(self) -> list[ProcessUsage] | None:
        now = time.monotonic()
        current = {}
        observed = {}
        rows = []
        try:
            fields = ATTRS if self.windows_counters else (*ATTRS, "cpu_times", "memory_info", "create_time")
            for process in psutil.process_iter(fields, ad_value=None):
                try:
                    if not process.is_running():
                        continue
                    data = process.info
                    pid = data["pid"]
                    if self.windows_counters:
                        created, total, rss = self.windows_counters.read(pid)
                    else:
                        created, times, memory = data["create_time"], data["cpu_times"], data["memory_info"]
                        total = times.user + times.system if times is not None else None
                        rss = memory.rss if memory else None
                    percent = None
                    if created is not None and total is not None:
                        identity = (pid, created)
                        previous = self.previous.get(identity)
                        current[identity] = total, now
                        if previous and total >= previous[0] and now > previous[1]:
                            percent = 100 * (total - previous[0]) / (now - previous[1])
                    if data["name"] is None and rss is None and percent is None:
                        continue
                    rows.append(ProcessUsage(pid=pid, name=data["name"], cpu_percent=percent,
                                             memory_rss_bytes=rss,
                                             status=None,
                                             create_time=iso_time(created) if created is not None else None))
                    observed[pid] = process
                except (psutil.Error, OSError):
                    continue
        except (psutil.Error, OSError):
            return None
        self.previous = current
        self.observed = observed
        return rows

    def add_status(self, rows: list[ProcessUsage | None]) -> None:
        for row in rows:
            if row is None or row["pid"] not in self.observed:
                continue
            process = self.observed.pop(row["pid"])
            try:
                if process.is_running():
                    row["status"] = process.status()
            except (psutil.Error, OSError):
                pass

    @staticmethod
    def rank(rows: list[ProcessUsage] | None, field: str, limit: int) -> list[ProcessUsage] | None:
        if rows is None:
            return None
        eligible = [row for row in rows if row[field] is not None]
        return sorted(eligible, key=lambda row: (-row[field], row["pid"]))[:limit] or (
            None if rows else []
        )
