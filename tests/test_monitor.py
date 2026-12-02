import subprocess
from types import SimpleNamespace

import pytest

from guardian.adapters import nvidia_adapter as nvidia
from guardian.adapters import windows_adapter
from guardian.core.resource_monitor import ResourceMonitor


@pytest.mark.parametrize("failure", [FileNotFoundError, subprocess.TimeoutExpired, subprocess.CalledProcessError])
def test_gpu_failure_preserves_cpu_and_memory(monkeypatch, thresholds, failure, tmp_path):
    def no_nvml():
        raise nvidia.nv.NVMLError(nvidia.nv.NVML_ERROR_DRIVER_NOT_LOADED)

    def no_smi(*args, **kwargs):
        if failure is subprocess.TimeoutExpired:
            raise failure("nvidia-smi", 2)
        if failure is subprocess.CalledProcessError:
            raise failure(1, "nvidia-smi")
        raise failure()

    monkeypatch.setattr(nvidia.nv, "nvmlInit", no_nvml)
    monkeypatch.setattr(nvidia.subprocess, "run", no_smi)
    monkeypatch.setattr(windows_adapter, "commit_memory", lambda: (50, 200))
    exe = tmp_path / 'nvidia-smi.exe'
    exe.touch(mode=0o755)
    with nvidia.Nvidia(str(exe)) as gpu:
        monitor = ResourceMonitor(gpu, None, thresholds["monitoring"], 10)
        assert gpu.scan()["devices"] is None
        assert monitor.cpu()["cpu_percent"] is not None
        assert monitor.memory()["commit_percent"] == 25
        assert monitor.memory()["memory_available_bytes"] > 0


def test_smi_units_and_missing_fields(monkeypatch, tmp_path):
    monkeypatch.setattr(nvidia.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        stdout="GPU, 123.45, 0, 8192, 2048, 6144, 42, N/A, 90"
    ))
    exe = tmp_path / 'nvidia-smi.exe'
    exe.touch(mode=0o755)
    result = nvidia.Nvidia(str(exe)).scan()
    gpu = result["devices"][0]
    assert result["backend"] == "nvidia-smi"
    assert gpu["gpu_percent"] == 0
    assert gpu["gpu_memory_used_bytes"] == 2048 * 1024 ** 2
    assert gpu["gpu_power_watts"] is None
