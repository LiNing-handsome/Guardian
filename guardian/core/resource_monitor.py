import logging
import os
import time
from collections.abc import Callable, Iterator
from copy import deepcopy

import psutil

from guardian.adapters import windows_adapter
from guardian.adapters.disk_activity import DiskActivity
from guardian.adapters.gpu_worker import GpuWorker
from guardian.core.hardware_detector import iso_time, physical_memory, read
from guardian.core.process_analyzer import ProcessAnalyzer
from guardian.models.resource import Resources

LOG = logging.getLogger(__name__)


class ResourceMonitor:
    def __init__(self, nvidia: GpuWorker, activity: DiskActivity, intervals: dict, limit: int) -> None:
        self.nvidia = nvidia
        self.activity = activity
        self.processes = ProcessAnalyzer()
        self.intervals = intervals
        self.limit = limit
        self.pid = os.getpid()
        self.io_previous = None
        self.values: dict = {}
        self.timestamps: dict[str, str] = {}

    def prime(self) -> None:
        read(psutil.cpu_percent, percpu=True)
        self.processes.sample()
        self.io_previous = (time.monotonic(), read(psutil.disk_io_counters))
        LOG.info("CPU temperature unavailable: no supported reliable Windows source")

    def cpu(self) -> dict:
        percentages = read(psutil.cpu_percent, percpu=True)
        return {
            "cpu_percent": sum(percentages) / len(percentages) if percentages else None,
            "cpu_per_logical_thread_percent": percentages or None,
            "cpu_physical_cores": read(psutil.cpu_count, logical=False),
            "cpu_logical_threads": read(psutil.cpu_count),
            "cpu_temperature_celsius": None,
            "temperature_unavailable_reason": "No supported reliable CPU temperature source",
        }

    def memory(self) -> dict:
        total, limit = windows_adapter.commit_memory()
        return physical_memory() | {
            "commit_used_bytes": total, "commit_limit_bytes": limit,
            "commit_percent": 100 * total / limit if total is not None and limit else None,
        }

    def disk(self) -> dict:
        partitions = read(psutil.disk_partitions)
        volumes = [] if partitions is not None else None
        for partition in partitions or []:
            usage = read(psutil.disk_usage, partition.mountpoint)
            volumes.append({
                "mountpoint": partition.mountpoint,
                "disk_total_bytes": usage.total if usage else None,
                "disk_used_bytes": usage.used if usage else None,
                "disk_free_bytes": usage.free if usage else None,
            })
        now, current = time.monotonic(), read(psutil.disk_io_counters)
        then, previous = self.io_previous
        self.io_previous = now, current
        rates = {}
        for field in ("read_bytes", "write_bytes"):
            delta = getattr(current, field) - getattr(previous, field) if current and previous else -1
            rates[f"disk_{field}_per_second"] = delta / (now - then) if delta >= 0 and now > then else None
        return {"volumes": volumes, "disk_activity_percent": self.activity.read()} | rates

    def sample_processes(self) -> dict:
        rows = self.processes.sample()
        cpu = self.processes.rank(rows, "cpu_percent", self.limit)
        memory = self.processes.rank(rows, "memory_rss_bytes", self.limit)
        own = next((row for row in rows or [] if row["pid"] == self.pid), None)
        self.processes.add_status([*(cpu or []), *(memory or []), own])
        return {"top_cpu": cpu, "top_memory": memory, "guardian": own}

    def frames(self, initial_gpu: tuple[dict, str] | None = None) -> Iterator[tuple[Resources, dict, dict, set[str]]]:
        readers: dict[str, Callable] = {
            "cpu": self.cpu, "memory": self.memory, "disk": self.disk,
            "gpu": self.nvidia.scan, "process": self.sample_processes,
        }
        start = time.monotonic()
        due = {name: start + self.intervals[f"{name}_interval_seconds"] for name in readers}
        if initial_gpu is not None:
            self.values["gpu"], self.timestamps["gpu"] = initial_gpu
        since_yield: set[str] = set()
        previous_wall = time.time()
        while True:
            delay = min(due.values()) - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            wall = time.time()
            gap = wall - previous_wall
            previous_wall = wall
            if gap < 0 or gap > 3 * min(self.intervals.values()):
                # Retire pre-resume baselines and cached samples before publishing.
                self.values.clear()
                self.timestamps.clear()
                self.processes = ProcessAnalyzer()
                self.nvidia.reset()
                self.activity.__exit__()
                self.activity.__enter__()
                self.prime()
                now = time.monotonic()
                due = {key: now + self.intervals[f"{key}_interval_seconds"] for key in readers}
                since_yield.clear()
                continue
            cutoff = time.monotonic() + 0.01
            for name, sampler in readers.items():
                if due[name] <= cutoff:
                    self.values[name] = sampler()
                    self.timestamps[name] = iso_time()
                    if name == "gpu" and self.values[name].get("devices"):
                        self.timestamps[name] = min(row["timestamp"] for row in self.values[name]["devices"])
                    since_yield.add(name)
                    period = self.intervals[f"{name}_interval_seconds"]
                    completed = time.monotonic()
                    due[name] += period
                    if due[name] <= completed:
                        due[name] = completed + period
            if self.values.keys() >= readers.keys():
                processes = self.values["process"]
                resources = {key: self.values[key] for key in ("cpu", "memory", "gpu", "disk")}
                fresh, since_yield = since_yield, set()
                yield deepcopy(resources), processes, self.timestamps.copy(), fresh
