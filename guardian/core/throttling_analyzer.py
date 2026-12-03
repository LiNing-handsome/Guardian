# NVIDIA NVML clock event bitmask. Idle and application/display clocks are informational.
EVENTS = {0x20: "THERMAL_THROTTLING", 0x40: "THERMAL_THROTTLING",
          0x04: "POWER_LIMIT", 0x80: "PLATFORM_LIMIT", 0x200: "PLATFORM_LIMIT", 0x400: "PLATFORM_LIMIT", 0x08: "UNKNOWN", 0x10: "PLATFORM_LIMIT"}
INFORMATIONAL = 0x01 | 0x02 | 0x100
RELIABILITY = 0x400
DETAILS = {0x80: "Hardware Power Brake", 0x200: "Board Limit", 0x400: "Reliability Policy",
           0x20: "Software Thermal Slowdown", 0x40: "Hardware Thermal Slowdown", 0x04: "Software Power Cap"}


def gpu_limits(row: dict) -> dict:
    bits = row.get("gpu_clock_event_mask")
    source = row.get("gpu_clock_event_source")
    if type(bits) is not int or bits < 0:
        return dict(name=row.get("gpu_name"), status="UNKNOWN", reasons=[], source=None,
                    reason_codes=[], active_clock_constraint=None, measured_performance_loss=None)
    reasons = list(dict.fromkeys(label for bit, label in EVENTS.items() if bits & bit))
    if bits & ~(sum(EVENTS) | INFORMATIONAL) and "UNKNOWN" not in reasons:
        reasons.append("UNKNOWN")
    return dict(reason_codes=["RELIABILITY_POLICY"] if bits & RELIABILITY else [],
                active_clock_constraint=True if any(r != "UNKNOWN" for r in reasons) else None if reasons else False, measured_performance_loss=None,
                name=row.get("gpu_name"), status=reasons[0] if reasons else "NONE_DETECTED",
                reasons=reasons, source=source, raw_mask=bits,
                details=[label for bit, label in DETAILS.items() if bits & bit], timestamp=row.get("timestamp"))


def cpu_limits(load, current, base, thermal, flags=None) -> dict:
    # V0.2 Windows collector has no verified CPU limit flags on the reference BIOS.
    priority = ("THERMAL_THROTTLING", "POWER_LIMIT", "CURRENT_LIMIT", "PLATFORM_LIMIT")
    reasons = [key for key in priority if flags and flags.get(key) is True]
    observed = flags is not None and all(type(flags.get(key)) is bool for key in priority)
    return dict(status=reasons[0] if reasons else "NONE_DETECTED" if observed else "UNKNOWN",
                reasons=reasons, source=flags.get("source") if flags else None, load_percent=load,
                current_mhz=current, base_mhz=base, temperature_celsius=thermal.get("package_celsius"),
                frequency_source="Windows processor frequency counters")
