from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from guardian.adapters.windows_adapter import read_cim_script
from guardian.core.performance_mode_detector import performance_mode
from guardian.core.thermal_monitor import sensors

SENSOR_QUERY = r"""
try { $battery = @(Get-CimInstance -Namespace root/wmi -Class BatteryStatus -OperationTimeoutSec 2 -ErrorAction Stop |
    Where-Object Active | Select-Object RemainingCapacity) } catch { $battery = @() }
try { $rows = @(Get-CimInstance -Namespace root/LibreHardwareMonitor -Class Sensor -OperationTimeoutSec 2 -ErrorAction Stop |
    Where-Object { $_.SensorType -in 'Temperature','Fan','Power' } |
    Select-Object Name,Identifier,SensorType,Value) } catch { $rows = @() }
@{battery=$battery; sensors=$rows} | ConvertTo-Json -Depth 4 -Compress
"""


DIAGNOSTIC_QUERY = r"""
function Describe($space, $name) {
    try {
        $class = Get-CimClass -Namespace $space -ClassName $name -OperationTimeoutSec 2 -ErrorAction Stop
        @{namespace=$space; class_name=$name; status='METADATA_VISIBLE';
          properties=@($class.CimClassProperties | Select-Object Name,@{n='type';e={$_.CimType.ToString()}});
          methods=@($class.CimClassMethods | Where-Object Name -in 'GetThermalMode','GetSmartFanMode' |
            ForEach-Object { @{name=$_.Name; parameters=@($_.Parameters |
              Select-Object Name,@{n='type';e={$_.CimType.ToString()}})} })}
    } catch {
        @{namespace=$space; class_name=$name; status='UNAVAILABLE'; error=$_.Exception.StatusCode.ToString()}
    }
}
@{gamezone=(Describe 'root/wmi' 'LENOVO_GAMEZONE_DATA');
  lhm=(Describe 'root/LibreHardwareMonitor' 'Sensor');
  acpi_zone=(Describe 'root/wmi' 'MSAcpi_ThermalZoneTemperature');
  windows_fan=(Describe 'root/cimv2' 'Win32_Fan')} | ConvertTo-Json -Depth 8 -Compress
"""


def discover_interfaces() -> dict:
    return read_cim_script(DIAGNOSTIC_QUERY, timeout=8) or {"status": "UNAVAILABLE"}


def identity(device: dict) -> dict:
    family = (device.get("system_family") or "").casefold()
    sku = (device.get("system_sku") or "").casefold()
    manufacturer = (device.get("manufacturer") or "").casefold()
    legion = manufacturer == "lenovo" and "legion" in family and "lenovo" in sku
    target = (legion and "y7000p irx10" in family and "83nn" in sku and
              device.get("system_product") == "83NN" and device.get("model") == "83NN")
    bios = device.get("bios_version")
    return device | {"legion": legion, "target_match": target,
                     "bios_compatibility": ("DISCOVERED" if bios == "S9CN13WW" else "UNVERIFIED")
                     if target else "UNSUPPORTED" if manufacturer and family and sku else "UNKNOWN"}


def read_sensors():
    payload = read_cim_script(SENSOR_QUERY, timeout=6)
    return payload, datetime.now(timezone.utc).isoformat()


class LegionAdapter:
    def __init__(self, device, manual_mode=None):
        self.device = identity(device)
        self.mode = performance_mode(self.device, manual_mode)
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="guardian-sensors")
        self.future = None
        self.payload, self.stamp = {}, None
        self.next_probe = 0

    def __enter__(self):
        self.future = self.pool.submit(read_sensors)
        return self

    def __exit__(self, *exc):
        self.pool.shutdown(wait=False, cancel_futures=True)

    def poll(self, now: datetime, monotonic: float) -> tuple[dict, list, int | None]:
        if self.future and self.future.done():
            self.payload, self.stamp = self.future.result()
            self.future = None
            self.next_probe = monotonic + 5
        if self.future is None and monotonic >= self.next_probe:
            self.future = self.pool.submit(read_sensors)
        thermal, fans = sensors(self.payload.get("sensors") or [], self.stamp, now)
        battery = self.payload.get("battery") or []
        fresh = self.stamp and 0 <= (now - datetime.fromisoformat(self.stamp)).total_seconds() <= 15
        cap = battery[0].get("RemainingCapacity") if fresh and len(battery) == 1 else None
        if not fresh and self.stamp:
            if self.payload.get("sensors"):
                prior, prior_fans = sensors(self.payload["sensors"], self.stamp, datetime.fromisoformat(self.stamp))
                if prior["status"] == "VALID":
                    thermal.update(status="STALE", source=prior["source"], timestamp=self.stamp)
                thermal["fan_status"] = "STALE" if prior_fans else "UNAVAILABLE"
        return thermal, fans, cap if type(cap) is int and 0 <= cap < 0xFFFFFFFF else None
