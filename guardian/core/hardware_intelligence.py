from datetime import datetime, timezone
import time

import psutil

from guardian.adapters.hardware.lenovo_legion_adapter import LegionAdapter
from guardian.adapters.power.windows_power_adapter import PowerEvents, read_power
from guardian.core.hardware_health_analyzer import health
from guardian.core.performance_baseline import Baseline
from guardian.core.thermal_monitor import gpu_thermal
from guardian.core.throttling_analyzer import cpu_limits, gpu_limits


class HardwareIntelligence(LegionAdapter):
    def __init__(self, device, manual=None, task_type="UNSPECIFIED"):
        super().__init__(device, manual)
        self.events = PowerEvents()
        self.task_type = task_type
        self.baseline = Baseline()
        self.started = time.monotonic()
        self.latest = {}
        self.snapshot = {}
        self.last_power = None
        self.last_power_at = 0
        self.last_frequency = None

    def get_device_info(self):
        return self.device

    def get_capabilities(self):
        return self.snapshot.get("capabilities", {"status": "UNKNOWN"})

    def get_performance_mode(self):
        return self.mode

    def get_power_state(self):
        return self.snapshot.get("power_state", {"status": "UNAVAILABLE"})

    def get_thermal_info(self):
        return self.snapshot.get("thermal", {"status": "UNAVAILABLE"})

    def get_fan_info(self):
        return self.snapshot.get("fan", {"status": "UNAVAILABLE", "sensors": []})

    def get_hardware_status(self):
        return self.snapshot.get("health", {"status": "UNKNOWN"})

    def sample(self, resources, fresh, record=False):
        wall, now = datetime.now(timezone.utc), time.monotonic()
        cpu, fans, capacity = self.poll(wall, now)
        event = None
        if self.last_power is None or now - self.last_power_at >= 2:
            self.last_power = read_power(capacity)
            event = self.events.update(self.last_power)
            self.last_power_at = now
        power = self.last_power | ({"event": event} if event else {})
        if "cpu" in fresh:
            try:
                self.last_frequency = psutil.cpu_freq()
            except (OSError, psutil.Error, NotImplementedError):
                self.last_frequency = None
        devices = resources["gpu"].get("devices") or []
        gpu = gpu_thermal(devices)
        cpu_limit = cpu_limits(resources["cpu"].get("cpu_percent"),
                               self.last_frequency.current if self.last_frequency else None,
                               self.device.get("cpu_base_clock_mhz"), cpu)
        cpu_limit['cim_nominal_max_mhz'] = self.device.get('cpu_nominal_max_clock_mhz')
        throttling = {"cpu": cpu_limit, "gpu": [gpu_limits(row) for row in devices]}
        fan = {"status": "VALID" if fans else cpu.get("fan_status", "UNAVAILABLE"), "detected_count": len(fans), "sensors": fans}
        capabilities = {
            "performance_mode_read": "UNAVAILABLE" if self.device["target_match"] else "UNKNOWN",
            "cpu_temperature": "SUPPORTED" if cpu["status"] == "VALID" else "UNAVAILABLE",
            "gpu_temperature": "SUPPORTED" if any(r["status"] == "VALID" for r in gpu) else "UNAVAILABLE",
            "fan_rpm": "SUPPORTED" if fans else "UNAVAILABLE",
            "power_state": "SUPPORTED" if power["status"] == "VALID" else "UNAVAILABLE",
            "throttling_detection": "PARTIAL" if any(r["source"] for r in throttling["gpu"]) else "UNAVAILABLE",
            "cpu_throttling": "UNAVAILABLE",
        }
        result = dict(task_type=self.task_type, device=self.device, power_state=power, performance_mode=self.mode,
                      thermal={"cpu": cpu, "gpu": gpu, "timestamp": wall.isoformat()}, fan=fan,
                      throttling=throttling, capabilities=capabilities, monitor_elapsed_seconds=now - self.started,
                      data_quality={"status": "DEGRADED" if any(v != "SUPPORTED" for v in capabilities.values())
                                    else "VALID", "timestamp": wall.isoformat()})
        result["health"] = health(power, self.mode, cpu, gpu, fan, throttling, capabilities)
        if record and {"cpu", "memory"} & fresh and now - self.latest.get("baseline_at", -10) >= 5:
            self.baseline.record(result, resources, now-self.started, wall)
            self.latest["baseline_at"] = now
            self.latest["baseline"] = self.baseline.summary()
        result["baseline"] = self.latest.get("baseline") or self.baseline.summary()
        self.snapshot = result
        return result
