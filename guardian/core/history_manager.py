import json
import logging
import sqlite3
import time
import threading
from collections import deque
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

LOG = logging.getLogger(__name__)


def encode_sample(stamp: str, resources: dict, level: str, hardware: dict | None = None) -> tuple[float, str, str]:
    record = {"schema_version": 2, "timestamp": stamp, "resources": resources, "level": level}
    if hardware is not None:
        record["hardware_intelligence"] = {key: value for key, value in hardware.items()
                                          if key not in ("baseline", "device")}
        record["hardware_intelligence"]["device"] = {
            key: hardware["device"].get(key) for key in ("system_sku", "bios_version", "model")
        }
    payload = json.dumps(record, allow_nan=False, sort_keys=True)
    return datetime.fromisoformat(stamp).timestamp(), level, payload


class History:
    def __init__(self, path: Path, retention_days: float, flush_seconds: float, capacity: int = 256,
                 max_retries: int = 4, retry_seconds: float = 0.5, recovery_seconds: float = 60) -> None:
        self.capacity = capacity
        self.max_retries = max_retries
        self.retry_seconds = retry_seconds
        self.recovery_seconds = recovery_seconds
        self.path = path
        self.retention = retention_days * 86400
        self.flush_seconds = flush_seconds
        self.pending: list[tuple] = []
        self.last_flush = time.monotonic()

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=0.15)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS samples (
                epoch REAL NOT NULL, level TEXT NOT NULL, payload TEXT NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS samples_epoch ON samples(epoch)")
        self.flush()
        return self

    def __exit__(self, *exc) -> None:
        if self.pending:
            self.flush()

    @contextmanager
    def recording(self):
        writer = Recorder(self)
        writer.thread.start()
        try:
            yield writer
        finally:
            writer.close()

    def add(self, stamp: str, resources: dict, level: str) -> None:
        self.pending.append(encode_sample(stamp, resources, level))
        if len(self.pending) >= 100 or time.monotonic() - self.last_flush >= self.flush_seconds:
            self.flush()

    def flush(self) -> None:
        with closing(sqlite3.connect(self.path, timeout=0.15)) as db, db:
            db.executemany("INSERT INTO samples SELECT ?, ?, ? WHERE NOT EXISTS "
                           "(SELECT 1 FROM samples WHERE epoch = ? AND payload = ?)",
                           [(epoch, level, payload, epoch, payload) for epoch, level, payload in self.pending])
            db.execute("DELETE FROM samples WHERE epoch < ?", (time.time() - self.retention,))
        self.pending.clear()
        self.last_flush = time.monotonic()

    def query(self, minutes: int, events: bool = False) -> list[dict]:
        if minutes not in (15, 60, 1440):
            raise ValueError("history windows are 15, 60 or 1440 minutes")
        if self.pending:
            self.flush()
        if not self.path.exists():
            return []
        uri = self.path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.15)) as db:
            rows = db.execute(
                """SELECT payload FROM samples
                   WHERE epoch >= ? AND (? = 0 OR level != 'NORMAL')
                   ORDER BY epoch, rowid""",
                (time.time() - minutes * 60, int(events)),
            )
            result = []
            for (payload,) in rows:
                record = json.loads(payload)
                if "schema_version" not in record:
                    record.update(schema_version=1, accounting_mode="LEGACY_UNKNOWN")
                result.append(record)
            return result


class Recorder:
    """One writer owns SQLite. Producers never wait for disk or for a retry."""
    def __init__(self, history: History):
        self.history = history
        self.queue = deque()
        self.condition = threading.Condition()
        self.thread = threading.Thread(target=self.run, name="Guardian history", daemon=True)
        self.stopping = False
        self.dropped = self.retries = 0
        self.error = None

    def status(self):
        with self.condition:
            state = "ACTIVE"
            if self.error:
                state = "COOLDOWN" if self.retries == self.history.max_retries else "RETRYING"
            return dict(status=state, pending=len(self.queue),
                        dropped=self.dropped, retries=self.retries, last_error=self.error)

    def add(self, stamp, resources, level, hardware=None):
        with self.condition:
            if len(self.queue) >= self.history.capacity:
                self.dropped += 1
            else:
                self.queue.append((stamp, resources, level, hardware))
            self.condition.notify()

    def close(self):
        with self.condition:
            self.stopping = True
            self.condition.notify()
        self.thread.join(3)
        status = self.status()
        if status["pending"] or status["dropped"]:
            LOG.warning("History exit: unsaved=%s dropped=%s", status["pending"], status["dropped"])

    def run(self):
        history = self.history
        deadline = time.monotonic() + history.flush_seconds
        ready = False
        while True:
            with self.condition:
                while not self.stopping:
                    if not self.queue:
                        self.condition.wait()
                        continue
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or (not self.error and len(self.queue) >= min(100, history.capacity)):
                        break
                    self.condition.wait(remaining)
                batch = list(self.queue)
                if not batch and self.stopping:
                    return
            try:
                history.pending.clear()
                if not ready:
                    history.__enter__()
                    ready = True
                history.pending.extend(encode_sample(*sample) for sample in batch)
                history.flush()
            except (sqlite3.Error, OSError, ValueError) as error:
                with self.condition:
                    self.error = str(error)
                    self.retries = min(self.retries + 1, history.max_retries)
                    # Once the burst is exhausted, probe at the capped recovery interval.
                    delay = history.retry_seconds * 2 ** (self.retries - 1)
                    if self.retries == history.max_retries:
                        delay = history.recovery_seconds
                    deadline = time.monotonic() + delay
                    ready = False
                    if self.stopping:
                        return
            else:
                with self.condition:
                    for _ in batch:
                        self.queue.popleft()
                    self.error = None
                    self.retries = 0
                    deadline = time.monotonic() + history.flush_seconds
