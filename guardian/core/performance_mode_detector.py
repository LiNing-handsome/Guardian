from datetime import datetime, timezone

MODES = ("QUIET", "BALANCED", "PERFORMANCE", "CUSTOM")


def performance_mode(device: dict, manual: str | None = None, *, observation: dict | None = None,
                     now: datetime | None = None) -> dict:
    """Accept an observation only from a verified reader injected by an adapter."""
    now = now or datetime.now(timezone.utc)
    stamp = now.isoformat()
    failure = "PERMISSION_DENIED" if device["bios_compatibility"] == "DISCOVERED" else "BIOS_UNVERIFIED"
    if observation and device["bios_compatibility"] == "DISCOVERED":
        failure = observation.get("status") or "INVALID_OBSERVATION"
        if (failure == "VALID" and observation.get("verified") is True
                and observation.get("bios") == device.get("bios_version")
                and observation.get("sku") == device.get("system_sku")
                and isinstance(observation.get("source"), str) and observation["source"].strip()
                and observation.get("mode") in MODES):
            try:
                age = (now - datetime.fromisoformat(observation["timestamp"])).total_seconds()
            except (ValueError, TypeError, KeyError):
                failure = "INVALID_TIMESTAMP"
            else:
                if 0 <= age <= 15:
                    return dict(mode=observation["mode"], source=observation["source"],
                                confidence="VERIFIED", verification="AUTO_VERIFIED",
                                timestamp=observation["timestamp"], data_quality="VALID")
                failure = "STALE"
        elif failure == "VALID":
            failure = "UNVERIFIED_SOURCE"
    if manual in MODES:
        return dict(mode=manual, source="MANUAL_CONFIRMED", confidence="USER_REPORTED",
                    verification="MANUAL_CONFIRMED", timestamp=stamp, data_quality="VALID")
    return dict(mode="UNKNOWN", source=None, confidence="NONE", verification="UNKNOWN",
                timestamp=stamp, data_quality="STALE" if failure == "STALE" else "UNAVAILABLE",
                reason=failure)
