from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from guardian.adapters.hardware.lenovo_legion_adapter import identity, SENSOR_QUERY
from guardian.adapters.power.windows_power_adapter import decode, PowerEvents
from guardian.core.performance_mode_detector import performance_mode
from guardian.core.thermal_monitor import sensors, gpu_thermal
from guardian.core.throttling_analyzer import cpu_limits, gpu_limits
from guardian.core.performance_baseline import Baseline
from guardian.core.hardware_health_analyzer import health


def device():
    return dict(manufacturer="LENOVO", model="83NN", system_sku="LENOVO_MT_83NN",
                system_product="83NN", system_family="Legion Y7000P IRX10", bios_version="S9CN13WW")


def test_identity_and_bios():
    assert identity(device())["bios_compatibility"] == "DISCOVERED"
    assert identity(device() | {"bios_version":"S9CN19WW"})["bios_compatibility"] == "UNVERIFIED"
    assert not identity(device() | {"manufacturer":"Other"})["legion"]
    assert not identity(device() | {"system_product":"Other"})["target_match"]
    assert identity({})["bios_compatibility"] == "UNKNOWN"


@pytest.mark.parametrize("mode", ["QUIET", "BALANCED", "PERFORMANCE", "CUSTOM"])
def test_manual_modes(mode):
    assert performance_mode(identity(device()), mode)["mode"] == mode
    assert performance_mode(identity(device()), mode)["source"] == "MANUAL_CONFIRMED"


def test_mode_unknown_without_verified_read():
    for d in (device(), {}, device() | {"bios_version":"OTHER"}):
        assert performance_mode(identity(d))["mode"] == "UNKNOWN"


def test_power_and_transitions():
    a = decode(1, 8, 78, 1234, "a")
    b = decode(0, 0, 77, 1220, "b")
    c = decode(255, 255, 255, None, "c")
    assert a["charging"] and a["source"] == "AC_CONNECTED" and a["remaining_capacity_mwh"] == 1234
    assert not b["charging"] and b["source"] == "BATTERY"
    assert c["battery_percent"] is None and c["charging"] is None and c["status"] == "UNAVAILABLE"
    events = PowerEvents()
    assert events.update(a) is None
    assert events.update(b)["from"]["source"] == "AC_CONNECTED"
    assert events.update(b) is None


def sensor(name, kind, value, path="/intelcpu/0/temperature/0", **kw):
    return dict(Name=name, SensorType=kind, Value=value, Identifier=path, **kw)


def test_thermal_freshness_units_and_source():
    now = datetime.now(timezone.utc)
    rows = [sensor("CPU Package", "Temperature", 70), sensor("CPU Core #1", "Temperature", 75),
            sensor("CPU Core #2", "Temperature", 80, Unit="F"),
            sensor("CPU Package", "Temperature", 95, "/lpc/0/temperature/0"),
            sensor("Fan #1", "Fan", 2100, "/lpc/0/fan/0"),
            sensor("CPU Core Forecast", "Temperature", 99)]
    cpu, fans = sensors(rows, now.isoformat(), now)
    assert cpu["package_celsius"] == 70 and cpu["max_core_celsius"] == 75
    assert cpu["motherboard"][0]["celsius"] == 95 and fans[0]["rpm"] == 2100
    assert sensors(rows, now.isoformat(), now + timedelta(seconds=16))[0]["status"] == "UNAVAILABLE"
    assert gpu_thermal([{"gpu_temperature_celsius": 55}])[0]["status"] == "VALID"


@pytest.mark.parametrize("mask,result", [(32, "THERMAL_THROTTLING"), (4, "POWER_LIMIT"),
                                         (128, "PLATFORM_LIMIT"), (1, "NONE_DETECTED"),
                                         (8, "UNKNOWN"), (None, "UNKNOWN"), (512, "PLATFORM_LIMIT"), (1024, "PLATFORM_LIMIT"), (2048, "UNKNOWN")])
def test_gpu_flags(mask, result):
    assert gpu_limits({"gpu_clock_event_mask": mask})["status"] == result


@pytest.mark.parametrize("flag", ["POWER_LIMIT", "THERMAL_THROTTLING", "CURRENT_LIMIT"])
def test_cpu_flags(flag):
    assert cpu_limits(80, 400, 2400, {}, {flag: True, "source":"test"})["status"] == flag
    assert cpu_limits(80, 400, 2400, {})["status"] == "UNKNOWN"


def test_baseline_groups_and_sample_gate():
    baseline = Baseline()
    now = datetime.now(timezone.utc)
    h = dict(device=device(), performance_mode={"mode":"QUIET"}, power_state={"source":"AC_CONNECTED"},
             thermal={"cpu":{"package_sensor":None, "package_celsius":None, "power_sensor":None,
                             "power_watts":None}}, throttling={"cpu":{"current_mhz":None}})
    r = dict(cpu={"cpu_percent":20}, memory={}, gpu={})
    baseline.record(h, r, 0, now)
    assert baseline.summary()["groups"][0]["metrics"][0]["status"] == "INSUFFICIENT"
    for i in range(1, 30):
        baseline.record(h, r, i*5, now+timedelta(seconds=i*5))
    baseline.record(h | {"power_state":{"source":"BATTERY"}}, r, 150, now+timedelta(seconds=150))
    baseline.record(h | {"performance_mode":{"mode":"BALANCED"}}, r, 155, now+timedelta(seconds=155))
    groups = baseline.summary()["groups"]
    assert len(groups) == 3 and groups[0]["metrics"][0]["p95"] == 20
    assert all(m["metric"] != "cpu_package_celsius" for m in groups[0]["metrics"])


def test_missing_thermal_is_not_healthy():
    report = health({"status":"VALID"}, {"mode":"UNKNOWN"}, {"status":"UNAVAILABLE"}, [],
                    {"status":"UNAVAILABLE"}, {"cpu":{"status":"UNKNOWN","reasons":[]}, "gpu":[]}, {})
    assert report["status"] == "UNKNOWN"
    assert report["checks"]["CPU_THERMAL_STATUS"] == "UNAVAILABLE"


def test_new_queries_have_no_hardware_mutation():
    from guardian.adapters.windows_adapter import CIM_QUERY
    for script in (CIM_QUERY, SENSOR_QUERY):
        assert not any(term in script.lower() for term in (
            "invoke-cimmethod", "set-ciminstance", "powercfg", "runas", "setsmartfan", "setthermal"))
    assert "terminate(" not in Path("guardian/core/hardware_intelligence.py").read_text()
