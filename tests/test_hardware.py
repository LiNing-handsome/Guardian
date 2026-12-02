from guardian.adapters import windows_adapter
from guardian.core.hardware_detector import detect


def test_hardware_uses_cim_and_nvml(monkeypatch):
    monkeypatch.setattr(windows_adapter, "hardware_info", lambda: {
        "manufacturer": "LENOVO", "model": "83NN", "system_family": "Legion Y7000P IRX10",
        "cpu_name": "CPU from CIM", "gpu": [{"Name": "Second GPU", "DriverVersion": "1"}],
    })
    result = detect({"model_override": "Friendly name"}, [
        {"gpu_name": "GPU from NVML", "gpu_memory_total_bytes": 8 * 1024 ** 3,
         "gpu_driver_version": "2"},
    ])
    assert result["cpu"]["cpu_name"] == "CPU from CIM"
    assert result["cpu"]["cpu_logical_threads"] > 0
    assert result["memory"]["memory_total_bytes"] > 0
    assert result["model"] == "83NN"
    assert result["system_family"] == "Legion Y7000P IRX10"
    assert result["model_override"] == "Friendly name"
    assert result["gpu"][1]["gpu_memory_total_bytes"] is None


def test_live_windows_hardware():
    result = detect({"model_override": None}, None)
    assert result["cpu"]["cpu_name"]
    assert result["memory"]["memory_total_bytes"] > 0
    if windows_adapter.is_windows():
        assert result["windows_version"]
