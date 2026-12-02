from types import SimpleNamespace
from unittest.mock import Mock
import subprocess

import pytest

from guardian.adapters import nvidia_adapter as api
from guardian.adapters.gpu_worker import GpuWorker
from guardian.core.risk_analyzer import RiskAnalyzer
from guardian.core.resource_monitor import ResourceMonitor


@pytest.mark.parametrize("version", ["split", "inclusive", "legacy", "missing"])
def test_nvml_contract(monkeypatch, version):
    total, free = 1024, 700
    def memory(handle, *args):
        if args and version in ("legacy", "missing"):
            raise api.nv.NVMLError(api.nv.NVML_ERROR_NOT_SUPPORTED)
        return SimpleNamespace(total=total, free=None if version == "missing" else free,
                               used=300 if version == "split" else 324, reserved=24 if args else None)
    for name, value in {
        "nvmlDeviceGetCount": 1, "nvmlSystemGetDriverVersion": "test",
        "nvmlDeviceGetHandleByIndex": 1, "nvmlDeviceGetName": "GPU",
        "nvmlDeviceGetTemperature": 40, "nvmlDeviceGetPowerUsage": None,
        "nvmlDeviceGetEnforcedPowerLimit": None, "nvmlDeviceGetUtilizationRates": None,
    }.items():
        monkeypatch.setattr(api.nv, name, Mock(return_value=value))
    monkeypatch.setattr(api.nv, "nvmlDeviceGetMemoryInfo", memory)
    m = api.Nvidia().read_nvml()[0]["memory"]
    assert m["raw_used_bytes"] == (300 if version == "split" else 324)
    assert m["reserved_bytes"] == (24 if version in ("split", "inclusive") else None)
    assert m["comparable"] == (version != "missing")
    assert m["used_bytes"] == (None if version == "missing" else total - free)


def test_smi_with_and_without_reserved(monkeypatch, tmp_path):
    exe = tmp_path / "nvidia-smi.exe"
    exe.touch()
    gpu = api.Nvidia(str(exe))
    legacy = "GPU, 621, 0, 8192, 1500, 6400, 42, N/A, 90"
    call = Mock(side_effect=[SimpleNamespace(stdout=legacy+", 292"),
                             subprocess.CalledProcessError(1, "smi"), SimpleNamespace(stdout=legacy)])
    monkeypatch.setattr(api.subprocess, "run", call)
    for reserved in (292 * api.MIB, None):
        row = gpu.read_smi()[0][0]
        assert row["memory"]["reserved_bytes"] == reserved
        assert row["memory"]["raw_used_bytes"] == 1500 * api.MIB
        assert row["gpu_memory_used_bytes"] == 1792 * api.MIB
    assert all(c.args[0][0] == str(exe.resolve()) for c in call.call_args_list)


def test_cwd_executable_excluded(tmp_path, monkeypatch):
    (tmp_path / "nvidia-smi.exe").touch()
    monkeypatch.chdir(tmp_path)
    assert api.trusted_smi("nvidia-smi.exe") != tmp_path / "nvidia-smi.exe"


def test_backend_switch_and_incomparable(thresholds, resources):
    analyzer = RiskAnalyzer(thresholds)
    row = resources["gpu"]["devices"][0]
    for name, raw in [("nvml-v1", 960), ("nvml-v2", 900), ("nvidia-smi", 900)]:
        row.update(gpu_memory_total_bytes=1000, gpu_memory_free_bytes=40, gpu_memory_used_bytes=raw)
        row.update(api.contract(row, name))
        r = analyzer.analyze(resources, dict.fromkeys(resources, "now"), set(resources), "now")
        assert r["level"] == "CRITICAL" and r["assessment_status"] == "HEALTHY"
    row["memory"]["comparable"] = False
    r = analyzer.analyze(resources, dict.fromkeys(resources, "now"), set(resources), "now")
    assert r["level"] == "NORMAL" and r["assessment_status"] == "DEGRADED"
    assert "gpu_memory_percent" in r["unavailable"]


def test_insufficient(resources, thresholds):
    resources["gpu"]["devices"] = None
    resources["disk"].update(volumes=[], disk_activity_percent=None)
    resources["memory"].update(memory_available_bytes=None, commit_percent=None)
    resources["cpu"]["cpu_percent"] = None
    result = RiskAnalyzer(thresholds).analyze(resources, {}, set(resources), "now")
    assert (result["level"], result["assessment_status"], result["reasons"]) == ("UNKNOWN", "INSUFFICIENT", [])
    assert len(result["unavailable"]) == 7 and result["confidence_notes"]


@pytest.mark.parametrize("failure", ["timeout", "crash", "malformed", "start"])
def test_worker_failure_is_local_and_bounded(failure, monkeypatch, thresholds):
    worker = GpuWorker(timeout=1, cooldown=.01, max_restarts=1)
    if failure == "start":
        monkeypatch.setattr(worker, "_start", Mock(side_effect=OSError("start refused")))
    else:
        worker.process = Mock()
        worker.process.is_alive.return_value = False
        worker.pipe = Mock()
        if failure == "timeout":
            worker.pending = -10000
        elif failure == "crash":
            worker.pipe.recv.side_effect = EOFError
        else:
            worker.pipe.recv.return_value = {"devices": [{}]}
    assert worker.scan()["devices"] is None and worker.failures == 1
    assert worker.scan()["devices"] is None and worker.failures == 1
    monitor = ResourceMonitor(worker, Mock(), thresholds["monitoring"], 10)
    monitor.prime()
    assert monitor.cpu()["cpu_percent"] is not None
    assert monitor.memory()["memory_total_bytes"] > 0
    assert monitor.disk()["volumes"]
    worker.retry_at = 0
    monkeypatch.setattr(worker, "_start", Mock(side_effect=OSError("retry failed")))
    assert worker.scan()["devices"] is None and worker.retry_at == float("inf")


def test_worker_recovery(monkeypatch):
    worker = GpuWorker(cooldown=.01)
    real_start = worker._start
    monkeypatch.setattr(worker, "_start", Mock(side_effect=OSError("transient")))
    assert worker.scan()["devices"] is None
    worker.retry_at = 0
    monkeypatch.setattr(worker, "_start", real_start)
    with worker:
        result = worker.initial()
        if not result["devices"]:
            # No physical GPU required: validate recovery separately with a valid IPC response.
            from datetime import datetime, timezone
            worker.retry_at = 0
            def start():
                worker.process = Mock()
                worker.process.is_alive.return_value = False
                worker.pipe = Mock()
                row = dict.fromkeys(api.FIELDS)
                row.update(memory={"comparable": False, "accounting_mode": "UNKNOWN"}, timestamp=datetime.now(timezone.utc).isoformat())
                worker.pipe.recv.return_value = {"devices": [row]}
            monkeypatch.setattr(worker, "_start", start)
            result = worker.initial()
        assert result["devices"] and worker.failures == 0
