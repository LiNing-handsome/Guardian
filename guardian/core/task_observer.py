from datetime import datetime
import logging
import sqlite3
import threading
import time
from uuid import uuid4

import psutil

LOG = logging.getLogger(__name__)
GIB = 2**30
INTERVAL = 5
MAX_TREE = 256


def process_identity(pid):
    try:
        return psutil.Process(pid).create_time()
    except (psutil.Error, OSError):
        raise ValueError("Process identity unavailable") from None


def process_tree(pid, born):
    try:
        anchor = psutil.Process(pid)
        if anchor.create_time() != born or not anchor.is_running():
            return None
        processes = [anchor, *anchor.children(recursive=True)]
        if len(processes) > MAX_TREE:
            return None
        result = {}
        for proc in processes:
            created = proc.create_time()
            if created < born or not proc.is_running():
                return None
            times = proc.cpu_times()
            memory = proc.memory_full_info().uss
            if not proc.is_running():
                return None
            result[(proc.pid, created)] = (times.user + times.system, memory)
        return result if anchor.is_running() else None
    except (psutil.Error, OSError, AttributeError, NotImplementedError):
        return None


class TaskSampler:
    def __init__(self):
        self.previous = {}
        self.initial_uss = {}

    def measure(self, session, report, at):
        r, h = report["resources"], report.get("hardware_intelligence", {})
        stamps = report.get("sample_timestamps", {})
        def current(group, key):
            try:
                age = at - datetime.fromisoformat(stamps[group]).timestamp()
                if 0 <= age <= 15:
                    return r[group].get(key)
            except (ValueError, TypeError, KeyError, OSError):
                pass
            return None

        devices = current("gpu", "devices") or []
        volumes = current("disk", "volumes") or []
        disk = next((v.get("disk_free_bytes") for v in volumes
                     if v["mountpoint"].rstrip("/\\").casefold() == session["drive"]), None)
        cpu_thermal = h.get("thermal", {}).get("cpu", {})
        sample = {"attribution": "SYSTEM_LEVEL_ONLY", "risk": report["risk"]["level"],
                  "hardware_quality": h.get("data_quality", {}).get("status"),
                  "context": {"power": h.get("power_state", {}).get("source"),
                              "mode": h.get("performance_mode", {}).get("mode"),
                              "threads": current("cpu", "cpu_logical_threads"),
                              "device_sku": report.get("device", {}).get("system_sku")},
                  "system": {"cpu_percent": current("cpu", "cpu_percent"), "ram_bytes": current("memory", "memory_used_bytes"),
                             "disk_free_bytes": disk, "cpu_temperature_celsius": cpu_thermal.get("package_celsius"),
                             "cpu_watts": cpu_thermal.get("power_watts"),
                             "gpu": [{"index": i, "backend": row.get("backend"), "name": row.get("gpu_name"),
                                      "utilization_percent": row.get("gpu_percent"),
                                      "temperature_celsius": row.get("gpu_temperature_celsius"), "watts": row.get("gpu_power_watts"),
                                      "vram_used_bytes": row["memory"]["used_bytes"] if row.get("memory", {}).get("comparable") else None}
                                     for i, row in enumerate(devices)]},
                  "tree": None}
        if session["pid"] is None:
            return sample
        identity = session["task_id"]
        tree = process_tree(session["pid"], session["born"])
        if not tree:
            self.previous.pop(identity, None)
            return sample | {"attribution": "PROCESS_IDENTITY_UNAVAILABLE"}
        uss = sum(item[1] for item in tree.values())
        minimum = self.initial_uss.setdefault(identity, uss)
        previous = self.previous.get(identity)
        self.previous[identity] = at, tree
        percent = None
        if previous:
            then, last = previous
            # A missing child means some of its interval CPU time could be absent.
            if 0 < at-then <= 2.5*INTERVAL and last.keys() == tree.keys():
                delta = sum(tree[key][0]-last[key][0] for key in tree)
                threads = current("cpu", "cpu_logical_threads")
                if threads and delta >= 0:
                    percent = min(100, 100*delta/(at-then)/threads)
        sample.update(attribution="VERIFIED_PROCESS_TREE",
                      tree={"process_count": len(tree), "uss_bytes": uss,
                            "uss_growth_gib": max(0, uss-minimum)/GIB, "cpu_percent": percent})
        return sample


class TaskObserver:
    """Single latest-frame mailbox. SQLite and process inspection run off the sampling thread."""
    def __init__(self, memory):
        self.memory = memory
        self.owner = str(uuid4())
        self.latest = None
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.run, name="guardian-task-observer", daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.stop.set()
        self.thread.join(3)

    def submit(self, report):
        self.latest = report

    def run(self):
        sampler = TaskSampler()
        last_frame = None
        owned = False
        try:
            while not self.stop.wait(.5 if last_frame is None else INTERVAL):
                report = self.latest
                if report is None:
                    continue
                try:
                    current = datetime.fromisoformat(report["timestamp"]).timestamp()
                    if not 0 <= time.time()-current <= 2*INTERVAL or current == last_frame:
                        self.stop.wait(INTERVAL)
                        continue
                    last_frame = current
                    sessions = self.memory.heartbeat(self.owner)
                    if sessions is None:
                        continue
                    owned = True
                    active = {row["task_id"] for row in sessions}
                    sampler.previous = {key: value for key, value in sampler.previous.items() if key in active}
                    sampler.initial_uss = {key: value for key, value in sampler.initial_uss.items() if key in active}
                    batch = [(session["task_id"], current, sampler.measure(session, report, current))
                             for session in sessions if session["started"] <= current]
                    self.memory.append(self.owner, batch)
                except (sqlite3.Error, OSError, ValueError) as error:
                    # A transaction failure does not interrupt resource sampling.
                    LOG.warning("Task observer skipped a sample: %s", type(error).__name__)
        finally:
            if owned:
                try:
                    self.memory.close_monitor(self.owner)
                except (sqlite3.Error, OSError, ValueError) as error:
                    LOG.warning("Task observer lease will expire: %s", type(error).__name__)
