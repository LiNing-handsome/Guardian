"""Bounded IPC with one owned Windows spawn process; no process lookup by PID."""
from datetime import datetime, timezone
import logging
import math
import multiprocessing as mp
import time

import psutil

from guardian.adapters.nvidia_adapter import FIELDS, Nvidia

LOG = logging.getLogger(__name__)


def collect(pipe, path):
    try:
        with Nvidia(path) as gpu:
            while pipe.recv() == "sample":
                result = gpu.scan()
                pipe.send(result)
                if not result["devices"]:
                    return  # next attempt initializes the driver again
    except (EOFError, BrokenPipeError, KeyboardInterrupt):
        return
    finally:
        pipe.close()


class GpuWorker:
    def __init__(self, path=None, timeout=3.0, cooldown=5.0, max_restarts=3):
        self.path = path
        self.timeout = timeout
        self.cooldown = cooldown
        self.max_restarts = max_restarts
        self.process = self.pipe = self.identity = None
        self.pending = None
        self.failures = 0
        self.retry_at = 0.0
        self.reason = "Starting GPU collector"

    def __enter__(self):
        return self

    def _start(self):
        ctx = mp.get_context("spawn")
        self.pipe, child = ctx.Pipe()
        try:
            process = ctx.Process(target=collect, args=(child, self.path), daemon=True)
            process.start()
            self.process = process
            self.identity = (process.pid, psutil.Process(process.pid).create_time())
        finally:
            child.close()

    def _stop(self):
        if self.pipe:
            self.pipe.close()
        process = self.process
        if process is not None:
            process.join(0.05)
            if process.is_alive():
                # Windows multiprocessing uses the original retained process HANDLE.
                process.terminate()
                process.join(0.3)
            if process.is_alive():
                raise RuntimeError("Owned GPU worker has not exited")
            process.close()
        self.process = self.pipe = self.identity = self.pending = None

    def __exit__(self, *exc):
        self._stop()

    def reset(self):
        """Invalidate the pre-resume driver session and request a fresh sample."""
        self._stop()
        self.retry_at = 0
        self.failures = 0

    def unavailable(self):
        return {"backend": None, "devices": None, "unavailable_reason": self.reason,
                "worker_identity": self.identity}

    def scan(self):
        now = time.monotonic()
        if now < self.retry_at:
            return self.unavailable()
        try:
            if self.process is None:
                self._start()
            if self.pending is None:
                self.pipe.send("sample")
                self.pending = now
            if now - self.pending > self.timeout:
                raise TimeoutError("GPU sample expired")
            # Even a wedged driver can hold the main scheduler for only this poll.
            if not self.pipe.poll(0.05):
                self.reason = "GPU request pending"
                return self.unavailable()
            result = self.pipe.recv()
            rows = result.get("devices") if isinstance(result, dict) else None
            if not isinstance(rows, list) or not rows:
                raise ValueError(str(result.get("unavailable_reason")) if isinstance(result, dict) else "Malformed GPU reply")
            for row in rows:
                if not isinstance(row, dict) or not set(FIELDS) <= row.keys() or not isinstance(row.get("memory"), dict):
                    raise ValueError("Malformed GPU row")
            for row in rows:
                memory = row["memory"]
                if type(memory.get("comparable")) is not bool or "accounting_mode" not in memory:
                    raise ValueError("Malformed memory contract")
                for key in FIELDS[2:]:
                    value = row[key]
                    if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                        raise ValueError(f"Invalid {key}")
                if memory["comparable"]:
                    total, used, free = (memory.get(k) for k in ("total_bytes", "used_bytes", "free_bytes"))
                    if (memory["accounting_mode"] != "TOTAL_MINUS_FREE" or
                            any(type(v) is not int for v in (total, used, free)) or
                            total <= 0 or not 0 <= free <= total or used != total - free):
                        raise ValueError("Inconsistent normalized memory")
                stamp = datetime.fromisoformat(row["timestamp"])
                age = (datetime.now(timezone.utc) - stamp).total_seconds()
                if not 0 <= age <= self.timeout:
                    raise ValueError("Expired GPU reply")
            self.pending = None
            self.failures = 0
            return result | {"worker_identity": self.identity}
        except (OSError, EOFError, ValueError, TypeError, KeyError, RuntimeError, psutil.Error) as error:
            self.reason = f"{type(error).__name__}: {error}"
            LOG.warning("GPU worker %s: %s", self.identity, self.reason)
            try:
                self._stop()
            except RuntimeError:
                pass  # retained handle prevents creation of a second worker
            self.failures += 1
            self.retry_at = now + self.cooldown * min(2 ** min(self.failures - 1, 6), 64)
            if self.failures >= self.max_restarts + 1:
                self.retry_at = float("inf")
            return self.unavailable()

    def initial(self):
        end = time.monotonic() + self.timeout
        result = self.scan()
        while self.pending is not None and time.monotonic() < end:
            result = self.scan()
        return result
