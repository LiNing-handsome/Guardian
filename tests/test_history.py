import time

from guardian.core.hardware_detector import iso_time
from guardian.core.history_manager import History


def test_history_retention_windows_events_and_final_flush(tmp_path):
    path = tmp_path / "guardian.sqlite3"
    now = time.time()
    with History(path, 7, 15) as history:
        for age, level in [(0, "NORMAL"), (30 * 60, "WARNING"), (70 * 60, "CRITICAL"),
                           (2 * 86400, "CRITICAL"), (8 * 86400, "EMERGENCY")]:
            history.add(iso_time(now - age), {"cpu": {"cpu_percent": 30}}, level)
    with History(path, 7, 15) as history:
        assert [row["level"] for row in history.query(15)] == ["NORMAL"]
        assert [row["level"] for row in history.query(60, events=True)] == ["WARNING"]
        assert len(history.query(1440)) == 3
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 4
