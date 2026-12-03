import argparse
import logging
import sqlite3
from contextlib import ExitStack
from pathlib import Path

from rich.console import Console
from rich.live import Live

from guardian import __version__
from guardian.adapters.disk_activity import DiskActivity
from guardian.adapters.gpu_worker import GpuWorker as Nvidia
from guardian.config import load_config
from guardian.core.hardware_detector import detect, iso_time
from guardian.core.history_manager import History
from guardian.core.hardware_intelligence import HardwareIntelligence
from guardian.adapters.hardware.lenovo_legion_adapter import discover_interfaces
from guardian.core.performance_mode_detector import MODES
from guardian.core.resource_monitor import ResourceMonitor
from guardian.core.risk_analyzer import RiskAnalyzer
from guardian.interfaces.cli import dashboard
from guardian.interfaces import task_cli
from guardian.core.task_resource_memory import TaskMemory
from guardian.core.task_observer import TaskObserver
from guardian.interfaces.json_output import emit, envelope
from guardian.utils.logger import configure_logging

LOG = logging.getLogger(__name__)
HARDWARE_COMMANDS = {"thermal": "thermal", "power": "power_state", "performance-mode": "performance_mode",
                     "throttling": "throttling", "hardware-health": "health", "legion-diagnostics": "diagnostics"}


def positive(raw: str) -> int:
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return value


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="guardian")
    parser.add_argument("--config-dir", type=Path, default=Path("config"))
    parser.add_argument("--confirmed-mode", choices=MODES, help="mode you manually confirmed for this run")
    parser.add_argument("--task-type", choices=("compile", "inference", "gaming", "general"), default="UNSPECIFIED")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("hardware", "status", "monitor", "processes", "risk", "report", "version", "history", *HARDWARE_COMMANDS):
        command = commands.add_parser(name)
        command.add_argument("--json", action="store_true")
        if name == "hardware":
            command.add_argument("--detail", action="store_true")
        if name == "processes":
            command.add_argument("--sort", choices=("cpu", "memory"), default="memory")
            command.add_argument("--limit", type=positive)
        elif name == "monitor":
            command.add_argument("--samples", type=positive, help="stop after this many updates")
        elif name == "history":
            command.add_argument("--minutes", type=int, choices=(15, 60, 1440), default=15)
            command.add_argument("--events", action="store_true")
    task_cli.register(commands)
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> int:
    if args.command == "version":
        if args.json:
            emit(envelope())
        else:
            print(__version__)
        return 0

    default, profile, thresholds = load_config(args.config_dir)
    history_settings = default["history"]
    history = History(args.config_dir.resolve().parent / history_settings["path"],
                      history_settings["retention_days"], history_settings["flush_seconds"],
                      history_settings["capacity"], history_settings["max_retries"], history_settings["retry_seconds"],
                      history_settings["recovery_seconds"])
    policy = default["agent"]
    memory = TaskMemory(history.path, policy)
    if args.command == "task" and args.task_action not in ("predict", "preflight"):
        task_cli.execute(args, memory, policy)
        return 0
    console = Console()
    if args.command == "history":
        emit(envelope(history=history.query(args.minutes, args.events)))
        return 0

    limit = getattr(args, "limit", None) or default["top_limit"]
    with Nvidia(**default["gpu_worker"]) as nvidia:
        initial_gpu = nvidia.initial()
        gpu_timestamp = iso_time()
        device = detect(profile, initial_gpu["devices"])
        if args.command == "hardware" and not args.detail:
            report = envelope(device=device)
            if args.json:
                emit(report)
            else:
                console.print_json(data=device)
            return 0

        with DiskActivity() as activity, HardwareIntelligence(device, args.confirmed_mode, args.task_type) as intelligence:
            monitor = ResourceMonitor(nvidia, activity, thresholds["monitoring"], limit)
            monitor.prime()
            analyzer = RiskAnalyzer(thresholds)
            frames = monitor.frames((initial_gpu, gpu_timestamp))

            def reports():
                for resources, processes, timestamps, fresh in frames:
                    timestamp = iso_time()
                    risk = analyzer.analyze(resources, timestamps, fresh, timestamp)
                    hardware = intelligence.sample(resources, fresh, args.command == "monitor")
                    yield envelope(timestamp=timestamp, device=device, resources=resources,
                                   hardware_intelligence=hardware,
                                   processes=processes, risk=risk, sample_timestamps=timestamps,
                                   process_limit=limit)

            if args.command == "monitor":
                with ExitStack() as stack:
                    observer = stack.enter_context(TaskObserver(memory))
                    try:
                        storage = stack.enter_context(history.recording())
                    except (OSError, sqlite3.Error) as error:
                        LOG.warning("History recording unavailable: %s", error)
                        storage = None
                    live = None if args.json else stack.enter_context(
                        Live(dashboard(envelope(device=device)), console=console,
                             auto_refresh=False, vertical_overflow="visible")
                    )
                    for index, report in enumerate(reports(), 1):
                        observer.submit(report)
                        if storage is not None:
                            try:
                                storage.add(report["timestamp"], report["resources"], report["risk"]["level"],
                                            report["hardware_intelligence"])
                            except (OSError, sqlite3.Error) as error:
                                LOG.warning("History recording stopped: %s", error)
                                storage = None
                        report["history_status"] = storage.status() if storage else {"status": "UNAVAILABLE"}
                        if live is None:
                            emit(report)
                        else:
                            live.update(dashboard(report), refresh=True)
                        if index == args.samples:
                            break
                return 0

            report = next(reports())
            if args.command == "task":
                task_cli.execute(args, memory, policy, report)
                return 0
            if args.command == "legion-diagnostics":
                hw = report["hardware_intelligence"]
                hw["diagnostics"] = {"interfaces": discover_interfaces(), "device": hw["device"],
                                     "power_state": hw["power_state"], "performance_mode": hw["performance_mode"],
                                     "thermal": hw["thermal"], "fan": hw["fan"], "throttling": hw["throttling"],
                                     "data_quality": hw["data_quality"], "capabilities": hw["capabilities"],
                                     "unverified_capabilities": [key for key, value in hw["capabilities"].items()
                                                                 if value != "SUPPORTED"]}
                report["hardware_intelligence"] = hw
            if args.json:
                emit(report)
            elif args.command in HARDWARE_COMMANDS or args.command == "hardware":
                hardware = report["hardware_intelligence"]
                console.print_json(data=hardware if args.command == "hardware" else
                                   hardware[HARDWARE_COMMANDS[args.command]])
            elif args.command == "risk":
                console.print_json(data=report["risk"])
            else:
                console.print(dashboard(report, args.sort if args.command == "processes" else None))
    return 0


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    try:
        return run(parse(argv))
    except KeyboardInterrupt:
        return 0
    except (ValueError, OSError) as error:
        LOG.error("%s", error)
        return 1
    except sqlite3.Error as error:
        LOG.error("Guardian history: %s", error)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
