from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from guardian import __version__

COLORS = {"UNKNOWN": "white", "NORMAL": "green", "WARNING": "yellow", "CRITICAL": "red", "EMERGENCY": "bold white on red"}


def display(value, unit: str = "", divisor: int = 1) -> str:
    if value is None:
        return "N/A"
    if type(value) in (int, float):
        return f"{value / divisor:,.1f}{unit}"
    return str(value)


def dashboard(report: dict, rank: str | None = None) -> Group:
    dev, res, proc, risk = (report[key] for key in ("device", "resources", "processes", "risk"))
    cpu, mem, gpu, disk = (res[key] for key in ("cpu", "memory", "gpu", "disk"))
    gib, mib = 1024 ** 3, 1024 ** 2
    title = Panel(Text(f"GUARDIAN V{__version__}\nWindows Resource Awareness Foundation"))
    equipment = [
        ("Model", dev.get("model_override") or dev.get("system_family") or dev.get("model")),
        ("CPU", dev.get("cpu", {}).get("cpu_name")),
        ("GPU", ", ".join(row["gpu_name"] or "N/A" for row in dev.get("gpu") or []) or None),
        ("RAM", display(dev.get("memory", {}).get("memory_total_bytes"), " GiB", gib)),
        ("Windows", dev.get("windows_version")),
    ]
    if rank is None:
        blocks = [title, Panel(Text("\n".join(f"{key}: {display(value)}" for key, value in equipment)),
                               title="System")]
    else:
        blocks = [title]
    if cpu and risk and rank is None:
        devices = gpu["devices"] or [{}]
        lines = [
            f"CPU {display(cpu['cpu_percent'], '%')}    RAM {display(mem['memory_percent'], '%')}"
            f"    Available Memory {display(mem['memory_available_bytes'], ' GiB', gib)}"
            f"    Commit {display(mem['commit_percent'], '%')}",
        ]
        for row in devices:
            used, total = row.get("gpu_memory_used_bytes"), row.get("gpu_memory_total_bytes")
            vram = 100 * used / total if used is not None and total else None
            lines.append(f"{display(row.get('gpu_name'))} | GPU {display(row.get('gpu_percent'), '%')}"
                         f" | VRAM {display(vram, '%')} | {display(row.get('gpu_temperature_celsius'), ' C')}")
        lines.append(f"Disk I/O {display(disk['disk_activity_percent'], '%')} | "
                     f"Read {display(disk['disk_read_bytes_per_second'], ' MiB/s', mib)} | "
                     f"Write {display(disk['disk_write_bytes_per_second'], ' MiB/s', mib)}")
        blocks.append(Panel(Text("\n".join(lines)), title="Live resources"))
        details = Text(risk["level"] + " / " + risk["assessment_status"], style=COLORS[risk["level"]])
        for reason in risk["reasons"]:
            details.append(f"\n{reason['message']} | value={reason['value']:.2f} | "
                           f"threshold={reason['threshold']:.2f} | {reason['timestamp']}")
        if risk["unavailable"]:
            details.append("\nN/A: " + ", ".join(risk["unavailable"]))
        details.append("\nUpdated " + risk["timestamp"])
        if "history_status" in report:
            history = report["history_status"]
            details.append(f"\nHistory {history['status']} | pending {history.get('pending')} | dropped {history.get('dropped')}")
        blocks.append(Panel(details, title="Risk"))
    hardware = report.get("hardware_intelligence")
    if hardware and rank is None:
        power, mode, thermal, fan, limits = (hardware[k] for k in
                                              ("power_state", "performance_mode", "thermal", "fan", "throttling"))
        lines = [f"Power Source: {power['source']} | Battery: {display(power['battery_percent'], '%')}"
                 f" | Charging: {display(power['charging'])}",
                 f"Performance mode: {mode['mode']} ({mode['data_quality']})",
                 f"CPU package: {display(thermal['cpu']['package_celsius'], ' C')} | Limit: {limits['cpu']['status']}",
                 f"Fans: {fan['status']} " + ", ".join(f"{s['name']}: {s['rpm']} RPM" for s in fan["sensors"]),
                 f"Hardware health: {hardware['health']['status']} | Sensors: {hardware['data_quality']['status']}"]
        for item, limit in zip(thermal["gpu"], limits["gpu"]):
            lines.append(f"{item['name']}: {display(item['temperature_celsius'], ' C')} | Limit: {limit['status']}")
        blocks.append(Panel(Text("\n".join(lines)), title="Hardware Intelligence"))
    ranks = ("cpu", "memory") if rank is None else (rank,)
    process_tables = []
    for name in ranks:
        rows = proc[f"top_{name}"]
        if not cpu and rank is None:
            continue
        table = Table("PID", "Process", "CPU", "RSS", "Status", "Created (UTC)",
                      title=f"{name.upper()} Top {report.get('process_limit', 10)}")
        for row in rows or []:
            created = row["create_time"]
            table.add_row(str(row["pid"]), Text(display(row["name"])),
                          display(row["cpu_percent"], "%"), display(row["memory_rss_bytes"], " MiB", mib),
                          Text(display(row["status"])), created[:19] if created else "N/A")
        if rows is None:
            table.add_row("N/A", "", "", "", "", "")
        process_tables.append(table)
    if process_tables:
        from rich.columns import Columns
        blocks.append(Columns(process_tables, expand=True))
    return Group(*blocks)
