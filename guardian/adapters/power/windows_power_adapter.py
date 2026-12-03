import ctypes
from datetime import datetime, timezone

from guardian.adapters.windows_adapter import PowerStatus
from guardian.utils.platform_check import is_windows


def decode(ac: int, flags: int, percent: int, capacity: int | None, stamp: str) -> dict:
    present = None if flags == 255 else not bool(flags & 128)
    return {"source": {0: "BATTERY", 1: "AC_CONNECTED"}.get(ac, "UNKNOWN"),
            "ac_connected": bool(ac) if ac in (0, 1) else None,
            "battery_present": present, "charging": bool(flags & 8) if present else None,
            "battery_percent": percent if present is not False and 0 <= percent <= 100 else None,
            "remaining_capacity_mwh": capacity if present is True else None,
            "adapter_watts": None, "timestamp": stamp, "sensor": "GetSystemPowerStatus",
            "status": "VALID" if ac in (0, 1) else "DEGRADED" if present is not None or percent <= 100 else "UNAVAILABLE"}


def read_power(capacity: int | None = None) -> dict:
    stamp = datetime.now(timezone.utc).isoformat()
    if is_windows():
        data = PowerStatus()
        try:
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(data)):
                return decode(data.ACLineStatus, data.BatteryFlag, data.BatteryLifePercent, capacity, stamp)
        except OSError:
            pass
    return decode(255, 255, 255, None, stamp)


class PowerEvents:
    def __init__(self):
        self.previous = None
        self.previous_stamp = None

    def update(self, power: dict) -> dict | None:
        state = {key: power[key] for key in ("source", "charging", "battery_present")}
        previous, self.previous = self.previous, state
        last, self.previous_stamp = self.previous_stamp, power["timestamp"]
        if previous is not None and state != previous:
            interval = None
            try:
                delta = (datetime.fromisoformat(power["timestamp"]) - datetime.fromisoformat(last)).total_seconds()
                if delta >= 0 and "UNKNOWN" not in (previous["source"], state["source"]):
                    interval = delta
            except (TypeError, ValueError):
                pass
            return {"from": previous, "to": state, "timestamp": power["timestamp"],
                    "previous_observation_timestamp": last, "observation_interval_seconds": interval}
        return None
