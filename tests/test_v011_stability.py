import multiprocessing as mp
import subprocess
import sys
import time
from unittest.mock import Mock

import psutil

from guardian.adapters.gpu_worker import GpuWorker
from guardian.core import resource_monitor


def hung_driver(pipe):
    pipe.recv()
    time.sleep(60)


def test_hung_native_call_uses_only_owned_child():
    ctx = mp.get_context("spawn")
    worker = GpuWorker(timeout=.15)
    worker.pipe, child = ctx.Pipe()
    proc = ctx.Process(target=hung_driver, args=(child,), daemon=True)
    proc.start()
    child.close()
    worker.process = proc
    identity = proc.pid, psutil.Process(proc.pid).create_time()
    worker.identity = identity
    with worker:
        assert worker.scan()["devices"] is None
        time.sleep(.2)
        assert worker.scan()["devices"] is None
        assert worker.process is None and worker.failures == 1
    assert not psutil.pid_exists(identity[0]) or psutil.Process(identity[0]).create_time() != identity[1]


def test_resume_discards_cached_frames_and_reconnects(monkeypatch):
    clock = Mock()
    seconds = [0.]
    def advance(n):
        seconds[0] += n
    clock.monotonic.side_effect = lambda: seconds[0]
    clock.time.side_effect = lambda: seconds[0]
    clock.sleep.side_effect = advance
    monkeypatch.setattr(resource_monitor, "time", clock)
    gpu = Mock()
    gpu.scan.side_effect = lambda: {"devices": None, "sample": seconds[0]}
    from unittest.mock import MagicMock
    disk = MagicMock()
    monitor = resource_monitor.ResourceMonitor(gpu, disk, {
        f"{name}_interval_seconds": n for name, n in
        [("cpu", 1), ("memory", 2), ("gpu", 2), ("disk", 1), ("process", 3)]
    }, 10)
    for name in ("cpu", "memory", "disk", "sample_processes"):
        monkeypatch.setattr(monitor, name, lambda: {"sample": seconds[0]})
    monkeypatch.setattr(monitor, "prime", Mock())
    frames = monitor.frames()
    next(frames)
    advance(3600)
    resources, processes, _, _ = next(frames)
    assert all(group["sample"] > 3600 for group in resources.values())
    assert processes["sample"] > 3600
    gpu.reset.assert_called_once()
    disk.__exit__.assert_called_once()
    disk.__enter__.assert_called_once()


def test_consumer_closes_real_monitor_pipe(tmp_path):
    p = subprocess.Popen([sys.executable, "-m", "guardian.main", "--config-dir", str(tmp_path/"config"),
                          "monitor", "--json", "--samples", "3"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    p.stdout.read(128)
    p.stdout.close()
    code = p.wait(timeout=30)
    stderr = p.stderr.read()
    p.stderr.close()
    assert code != 0 and b"Traceback" not in stderr


def test_invalid_pdh_counter_reconnects_only_after_cooldown(monkeypatch):
    from guardian.adapters.disk_activity import DiskActivity
    counter = DiskActivity()
    counter.query = 17
    counter.counter = 42
    counter.pdh = Mock()
    counter.pdh.PdhCollectQueryData.return_value = 1
    counter.retry_at = float("inf")
    reconnect = Mock()
    monkeypatch.setattr(DiskActivity, "__enter__", reconnect)
    assert counter.read() is None
    reconnect.assert_not_called()
    counter.retry_at = 0
    assert counter.read() is None
    counter.pdh.PdhCloseQuery.assert_called_once_with(17)
    reconnect.assert_called_once()
