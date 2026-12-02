import ast
from pathlib import Path
from unittest.mock import Mock

import psutil
import pytest

from guardian.adapters import nvidia_adapter, windows_adapter
from guardian.core.process_analyzer import ProcessAnalyzer


def test_process_mutators_remain_unused(monkeypatch):
    blocked = Mock(side_effect=AssertionError("process mutation attempted"))
    for name in ("kill", "terminate", "suspend", "resume", "nice", "cpu_affinity"):
        monkeypatch.setattr(psutil.Process, name, blocked, raising=False)
    ProcessAnalyzer().sample()
    blocked.assert_not_called()


@pytest.mark.skipif(not windows_adapter.is_windows(), reason="Windows child process flags")
def test_read_only_subprocess_allowlist(monkeypatch, tmp_path):
    mock = Mock()
    mock.side_effect = [
        Mock(stdout='{"manufacturer":"LENOVO"}'), Mock(stdout=""),
    ]
    monkeypatch.setattr(windows_adapter.subprocess, "run", mock)
    assert windows_adapter.hardware_info()["manufacturer"] == "LENOVO"
    exe = tmp_path / 'nvidia-smi.exe'
    exe.touch(mode=0o755)
    nvidia_adapter.Nvidia(str(exe)).read_smi()
    cim, smi = [call.args[0] for call in mock.call_args_list]
    assert Path(cim[0]).name.lower() == "powershell.exe"
    assert cim[1:4] == ["-NoProfile", "-NonInteractive", "-Command"]
    assert "Get-CimInstance" in cim[4]
    assert all(name not in cim[4].lower() for name in
               ("start-process", "stop-process", "runas", "powercfg", "reg add", "set-ciminstance"))
    assert Path(smi[0]).is_absolute() and Path(smi[0]).name.lower() == "nvidia-smi.exe"
    assert smi == [str(exe.resolve()), f"--query-gpu={nvidia_adapter.QUERY}", "--format=csv,noheader,nounits"]
    assert all(not call.kwargs.get("shell") for call in mock.call_args_list)


def test_native_process_query_requests_read_only_rights_and_closes_handle():
    counters = object.__new__(windows_adapter.ProcessCounters)
    counters.kernel = Mock()
    counters.kernel.OpenProcess.return_value = 42
    counters.kernel.GetProcessTimes.return_value = False
    counters.kernel.K32GetProcessMemoryInfo.return_value = False
    assert counters.read(123) == (None, None, None)
    counters.kernel.OpenProcess.assert_called_once_with(0x1000, False, 123)
    counters.kernel.GetProcessTimes.assert_called_once()
    counters.kernel.K32GetProcessMemoryInfo.assert_called_once()
    counters.kernel.CloseHandle.assert_called_once_with(42)


def test_no_mutation_entrypoints():
    denied = {
        "kill", "terminate", "suspend", "resume", "nice", "cpu_affinity", "cmdline",
        "SetValue", "SetValueEx", "CreateKey", "ShellExecuteW", "SetThreadPriority",
        "PowerSetActiveScheme", "nvmlDeviceSetPowerManagementLimit",
    }
    for file in Path("guardian").rglob("*.py"):
        syntax = ast.parse(file.read_text(encoding="utf-8"))
        for node in ast.walk(syntax):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if file.name == "gpu_worker.py" and node.func.attr == "terminate":
                    assert ast.unparse(node.func.value) == "process"
                    owner = next(fn for fn in ast.walk(syntax) if isinstance(fn, ast.FunctionDef)
                                 and fn.name == "_stop")
                    assert node in ast.walk(owner)
                    assert "process = self.process" in ast.unparse(owner)
                else:
                    assert node.func.attr not in denied, str(file)
