# Guardian V0.1 resource fields

- `timestamp` and `sample_timestamps` are UTC ISO 8601. The top-level time is report generation. Each sample timestamp reflects when that source completed; the groups use independent cadences.
- `device.model` holds the CIM model code. `device.system_family` holds the CIM family name. A configured `device.model_override` is a display label.
- `resources.cpu.cpu_percent` is system utilization on a 0–100 scale. The per-thread list contains one observation per logical processor. Process CPU percentages can exceed 100 because every logical thread has a 100% scale. RSS and all fields ending in `_bytes` are bytes.
- `memory_available_bytes` is physical RAM available to Windows. `commit_used_bytes` and `commit_limit_bytes` come from Windows GetPerformanceInfo and describe system commit. For memory thresholds, the GB config values use GiB (1,073,741,824 bytes).
- `resources.gpu.devices` holds NVIDIA telemetry with NVML preferred. Temperatures are Celsius and power values are watts. Calculate VRAM percentage from used divided by total when both values are usable. GPU percentages reflect driver readings.
- `resources.disk.volumes` holds local mounted volumes. Transfer rates are aggregate bytes per second. `disk_activity_percent` is derived from the Windows total physical disk idle counter.
- `processes.guardian` is the Guardian Python worker's own entry. Rankings include only readable processes and fields.
- `risk.reasons` contains current triggered metrics and their observation times. Snapshot commands cannot establish sustained pressure beyond their sampling window. A `NORMAL` result with unavailable inputs covers only the data that was readable.
- `null` denotes unavailable values, with field paths listed in `data_quality.unavailable`. A measured zero is valid. An empty list denotes a readable list with no entries.
- Continuous JSON mode emits consecutive, pretty-printed JSON objects. Use an incremental JSON decoder if collecting the stream. The history command returns one JSON object.

Schema 2 uses memory.used_bytes = total_bytes - free_bytes, including reserved space. The flat gpu_memory_used_bytes aliases the normalized value. Use only comparable=true and accounting_mode=TOTAL_MINUS_FREE for VRAM risk. raw_used_bytes retains backend semantics and reserved_bytes is diagnostic. Historical schema 1 is LEGACY_UNKNOWN.

risk.assessment_status describes evidence coverage. HEALTHY permits interpretation within the sampling window, DEGRADED requires naming limitations, and INSUFFICIENT calls for resampling before heavy work. UNKNOWN signals no supported clearance. A known warning can coexist with incomplete coverage. See history_status for persistence health separately from resource pressure.
