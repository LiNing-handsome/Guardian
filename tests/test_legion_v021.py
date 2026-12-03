from datetime import datetime, timedelta, timezone

import pytest

from guardian.adapters.hardware.lenovo_legion_adapter import LegionAdapter, DIAGNOSTIC_QUERY
from guardian.adapters.power.windows_power_adapter import decode, PowerEvents
from guardian.core.performance_mode_detector import performance_mode
from guardian.core.throttling_analyzer import gpu_limits
from guardian.core.performance_baseline import Baseline

NOW = datetime.now(timezone.utc)
DEVICE = {"bios_compatibility": "DISCOVERED", "bios_version": "S9CN13WW", "system_sku": "fixture"}


@pytest.mark.parametrize("mode", ["QUIET", "BALANCED", "PERFORMANCE", "CUSTOM"])
def test_verified_mode_contract(mode):
    reading = dict(status="VALID", verified=True, source="fixture-only", mode=mode,
                   timestamp=NOW.isoformat(), sku="fixture", bios="S9CN13WW")
    output = performance_mode(DEVICE, observation=reading, now=NOW)
    assert output["mode"] == mode and output["verification"] == "AUTO_VERIFIED"


@pytest.mark.parametrize("changes,reason", [
    ({"status": "PERMISSION_DENIED"}, "PERMISSION_DENIED"),
    ({"bios": "S9CN19WW"}, "UNVERIFIED_SOURCE"),
    ({"verified": False}, "UNVERIFIED_SOURCE"),
    ({"timestamp": (NOW-timedelta(seconds=16)).isoformat()}, "STALE"),
])
def test_mode_rejects_unverified_and_stale(changes, reason):
    reading = dict(status="VALID", verified=True, source="fixture", mode="QUIET",
                   timestamp=NOW.isoformat(), sku="fixture", bios="S9CN13WW")
    result = performance_mode(DEVICE, observation=reading | changes, now=NOW)
    assert result["mode"] == "UNKNOWN" and result["reason"] == reason
    assert performance_mode(DEVICE, "BALANCED", observation=reading | changes, now=NOW)["verification"] == "MANUAL_CONFIRMED"


@pytest.mark.parametrize("fan_count", [0, 1, 2])
def test_fans_and_cpu_discard_expired_values(fan_count):
    def row(name, kind, value, path):
        return {"Name": name, "SensorType": kind, "Value": value, "Identifier": path}
    adapter = LegionAdapter({})
    try:
        adapter.stamp = NOW.isoformat()
        adapter.next_probe = float("inf")
        adapter.payload = {"sensors": [row("CPU Package","Temperature",45,"/intelcpu/0/temperature/0"),
                                      row("CPU Core #1","Temperature",46,"/intelcpu/0/temperature/1"),
                                      row("CPU Core #2","Temperature",48,"/intelcpu/0/temperature/2")]
                           + [row(f"Fan #{i}", "Fan", 1300+i, f"/lpc/0/fan/{i}") for i in range(fan_count)]}
        cpu, fan, _ = adapter.poll(NOW, 0)
        assert cpu["package_celsius"] == 45 and cpu["max_core_celsius"] == 48 and len(cpu["cores"]) == 2
        assert len(fan) == fan_count and all(f["sensor_type"] == "Fan" for f in fan)
        cpu, fan, _ = adapter.poll(NOW+timedelta(seconds=16), 1)
        assert cpu["status"] == "STALE" and cpu["package_celsius"] is None and not fan
        assert cpu["fan_status"] == ("STALE" if fan_count else "UNAVAILABLE")
    finally:
        adapter.__exit__()


def test_provider_timeout(monkeypatch):
    from concurrent.futures import Future
    from guardian.adapters.hardware import lenovo_legion_adapter as module
    monkeypatch.setattr(module, "read_cim_script", lambda *args, **kwargs: {})
    adapter = LegionAdapter({})
    try:
        future = Future()
        future.set_result(module.read_sensors())
        adapter.future = future
        cpu, fans, cap = adapter.poll(NOW + timedelta(seconds=1), 0)
        assert cpu["status"] == "UNAVAILABLE" and not fans and cap is None
    finally:
        adapter.__exit__()


def test_reliability_policy_is_not_a_benchmark():
    result = gpu_limits({"gpu_clock_event_mask": 0x400, "gpu_clock_event_source": "NVML"})
    assert result["status"] == "PLATFORM_LIMIT"
    assert result["reason_codes"] == ["RELIABILITY_POLICY"]
    assert result["active_clock_constraint"] and result["measured_performance_loss"] is None
    assert gpu_limits({"gpu_clock_event_mask": 0})["active_clock_constraint"] is False


def test_power_disconnect_and_recovery_window():
    events = PowerEvents()
    stamps = [(NOW + timedelta(seconds=i)).isoformat() for i in (0, 2, 4)]
    assert events.update(decode(1,0,98,None,stamps[0])) is None
    removed = events.update(decode(0,0,98,None,stamps[1]))
    restored = events.update(decode(1,8,97,None,stamps[2]))
    assert removed["to"]["source"] == "BATTERY" and removed["previous_observation_timestamp"] == stamps[0]
    assert restored["to"]["charging"] is True and restored["previous_observation_timestamp"] == stamps[1]
    assert removed["observation_interval_seconds"] == restored["observation_interval_seconds"] == 2


def test_baseline_records_opportunities_and_task_identity():
    b = Baseline()
    h = {"device": {}, "power_state":{"source":"BATTERY"}, "performance_mode":{"mode":"UNKNOWN"},
         "task_type":"compile", "thermal":{"cpu":{"package_sensor":None, "package_celsius":None,
                                                "power_sensor":None,"power_watts":None}},
         "throttling":{"cpu":{"current_mhz":None}}}
    r = {"cpu":{"cpu_percent":20}, "memory":{}, "gpu":{}}
    b.record(h, r, 0, NOW)
    b.record(h, {"cpu":{}, "memory":{}, "gpu":{}}, 1, NOW+timedelta(seconds=5))
    b.record(h | {"task_type":"inference"}, r, 2, NOW+timedelta(seconds=10))
    first, second = b.summary()["groups"]
    assert first["mode"] == "UNKNOWN" and first["task_type"] == "compile"
    assert first["metrics"][0]["valid_rate"] == .5 and first["baseline_status"] == "INSUFFICIENT"
    assert second["task_type"] == "inference"
    assert any(r["metric"] == "cpu_package_celsius" and r["valid_rate"] == 0 for r in first["coverage"])


def test_diagnostics_uses_class_metadata_only():
    assert "Get-CimClass" in DIAGNOSTIC_QUERY
    assert all(x not in DIAGNOSTIC_QUERY for x in ("Get-CimInstance", "Invoke-CimMethod", "Set-CimInstance", "RunAs"))
