from types import SimpleNamespace
from unittest.mock import Mock

import psutil
import pytest

from guardian.core import process_analyzer as proc


@pytest.mark.parametrize("error", [psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess])
def test_process_snapshot_handles_races(monkeypatch, error):
    class Unavailable:
        def is_running(self):
            return True

        @property
        def info(self):
            raise error(2)

    def row(pid, cpu, rss):
        return SimpleNamespace(is_running=lambda: True, info={
            "pid": pid, "name": f"process-{pid}", "cpu_times": SimpleNamespace(user=cpu, system=0),
            "memory_info": SimpleNamespace(rss=rss), "status": "running", "create_time": 1,
        })

    iterator = Mock(side_effect=[
        [row(1, 5, 10), Unavailable(), row(3, 3, 100)],
        [row(1, 7, 10), row(3, 4, 100)],
    ])
    monkeypatch.setattr(proc.psutil, "process_iter", iterator)
    times = iter((100, 104))
    monkeypatch.setattr(proc.time, "monotonic", lambda: next(times))
    analyzer = proc.ProcessAnalyzer()
    analyzer.windows_counters = None
    assert analyzer.rank(analyzer.sample(), "cpu_percent", 10) is None
    rows = analyzer.sample()
    assert analyzer.rank(rows, "memory_rss_bytes", 10)[0]["pid"] == 3
    assert analyzer.rank(rows, "cpu_percent", 10)[0]["cpu_percent"] == 50
    assert "cmdline" not in iterator.call_args.args[0]
