import json
import sqlite3
import time
from contextlib import closing

import pytest

from guardian.core.hardware_detector import iso_time
from guardian.core.history_manager import History


def wait_for(check):
    until = time.monotonic() + 5
    while not check():
        if time.monotonic() > until:
            pytest.fail("History writer did not reach expected state")
        time.sleep(.01)


@pytest.mark.parametrize("fault", ["lock", "reject"])
def test_bounded_recovery_and_deduplication(tmp_path, fault):
    path = tmp_path / "data.db"
    h = History(path, 7, .02, capacity=3, max_retries=2, retry_seconds=.02, recovery_seconds=.1)
    with h:
        pass
    with closing(sqlite3.connect(path, isolation_level=None)) as db:
        if fault == "lock":
            db.execute("BEGIN EXCLUSIVE")
        else:
            db.execute("CREATE TRIGGER fail BEFORE INSERT ON samples BEGIN SELECT RAISE(ABORT,'no'); END")
        with h.recording() as w:
            stamp = iso_time()
            for _ in range(10):
                w.add(stamp, {}, "NORMAL")
            wait_for(lambda: w.status()["retries"] == 2)
            assert w.status()["dropped"] == 7 and w.status()["pending"] == 3
            db.execute("ROLLBACK" if fault == "lock" else "DROP TRIGGER fail")
            wait_for(lambda: w.status()["pending"] == 0)
            assert w.status()["status"] == "ACTIVE"
            w.add(iso_time(), {}, "WARNING")
        assert db.execute("select count(*) from samples").fetchone()[0] == 2
    assert all(row["schema_version"] == 2 for row in h.query(15))


def test_failure_at_exit_reports_unsaved(tmp_path, caplog):
    parent = tmp_path / "not-a-directory"
    parent.touch()
    with pytest.raises(KeyboardInterrupt):
        with History(parent / "x", 7, 15).recording() as w:
            w.add(iso_time(), {}, "NORMAL")
            raise KeyboardInterrupt
    assert w.status()["pending"] == 1
    assert "unsaved=1" in caplog.text


def test_read_legacy_without_mutation(tmp_path):
    path = tmp_path / "history.sqlite3"
    stamp = iso_time()
    payload = json.dumps({"timestamp": stamp, "resources": {"gpu": {"old": 123}}, "level": "NORMAL"})
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("create table samples(epoch real,level text,payload text)")
        db.execute("insert into samples values (?,?,?)", (time.time(), "NORMAL", payload))
    before = path.read_bytes()
    row = History(path, 7, 1).query(15)[0]
    assert row["schema_version"] == 1 and row["accounting_mode"] == "LEGACY_UNKNOWN"
    assert row["resources"]["gpu"]["old"] == 123 and path.read_bytes() == before
