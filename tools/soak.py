"""Opt-in Windows end-to-end stability test. Run from the project root."""
import argparse
import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path

import psutil

CTRL_C = """
import ctypes, sys, time
k = ctypes.windll.kernel32
k.FreeConsole()
assert k.AttachConsole(int(sys.argv[1]))
assert k.SetConsoleCtrlHandler(None, True)
assert k.GenerateConsoleCtrlEvent(0, 0)
time.sleep(.25)
k.FreeConsole()
"""


def run(seconds: int, slow: float) -> None:
    with tempfile.TemporaryDirectory(prefix="guardian-soak-") as folder:
        root = Path(folder)
        config = root / "config"
        config.mkdir()
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        with (root / "errors.log").open("w+b") as errors:
            process = subprocess.Popen(
                [sys.executable, "-m", "guardian.main", "--config-dir", str(config), "monitor", "--json"],
                stdout=subprocess.PIPE, stderr=errors, text=True, encoding="ascii",
                startupinfo=info, creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
            counts = {"reports": 0, "valid_gpu": 0, "partial": False}
            failures = []
            workers = set()
            pending, dropped = [], []
            baseline_groups = []
            def consume():
                block = []
                try:
                    for line in process.stdout:
                        block.append(line)
                        if line.rstrip() == "}":
                            report = json.loads("".join(block))
                            assert report["risk"]["assessment_status"]
                            assert report["resources"]["cpu"]["cpu_percent"] is not None
                            counts["reports"] += 1
                            counts["valid_gpu"] += bool(report["resources"]["gpu"]["devices"])
                            identity = report["resources"]["gpu"].get("worker_identity")
                            if identity:
                                workers.add(tuple(identity))
                            history = report.get("history_status", {})
                            pending.append(history.get("pending", 0) or 0)
                            dropped.append(history.get("dropped", 0) or 0)
                            baseline_groups[:] = report.get("hardware_intelligence", {}).get("baseline", {}).get("groups", [])
                            block.clear()
                            time.sleep(slow)
                    counts["partial"] = bool(block)
                except Exception as error:
                    failures.append(str(error))
            reader = threading.Thread(target=consume, daemon=True)
            reader.start()
            cpu_samples, rss_samples = [], []
            previous = {}
            start = last = time.monotonic()
            try:
                while process.poll() is None and time.monotonic() - start < seconds:
                    time.sleep(1)
                    parent = psutil.Process(process.pid)
                    values, rss = {}, 0
                    for member in [parent, *parent.children(recursive=True)]:
                        try:
                            if member.name().lower() not in ("python.exe", "pythonw.exe"):
                                continue
                            times = member.cpu_times()
                            values[(member.pid, member.create_time())] = times.user + times.system
                            rss += member.memory_info().rss
                        except psutil.Error:
                            continue
                    now = time.monotonic()
                    if counts["reports"] >= 2:
                        cpu_samples.append(sum(max(0, value - previous.get(key, value))
                                               for key, value in values.items()) * 100 /
                                           ((now-last) * psutil.cpu_count()))
                        rss_samples.append(rss / 2**20)
                    previous, last = values, now
            finally:
                if process.poll() is None:
                    subprocess.run([sys.executable, "-c", CTRL_C, str(process.pid)], check=True, timeout=8)
                code = process.wait(timeout=15)
                reader.join(15)
                process.stdout.close()
            errors.seek(0)
            diagnostics = errors.read().decode(errors="replace")
        with closing(sqlite3.connect(root / "data/guardian.sqlite3")) as db:
            rows = db.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
            integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        surviving = []
        for pid, created in workers:
            try:
                if psutil.Process(pid).create_time() == created:
                    surviving.append(pid)
            except psutil.NoSuchProcess:
                pass
        print(json.dumps(dict(worker_identities=len(workers), surviving_workers=surviving,
                              peak_pending=max(pending, default=0), minimum_pending=min(pending, default=0),
                              max_dropped=max(dropped, default=0),
                              rss_first_mib=rss_samples[0], rss_last_mib=rss_samples[-1],
                              baseline=[(g["mode"], g["power"], g.get("baseline_status")) for g in baseline_groups],
                              seconds=round(time.monotonic()-start, 1), exit=code, **counts,
                              history_rows=rows, integrity=integrity, stderr=diagnostics,
                              average_cpu_system_percent=sum(cpu_samples)/len(cpu_samples),
                              peak_cpu_system_percent=max(cpu_samples),
                              mean_python_tree_rss_mib=sum(rss_samples)/len(rss_samples),
                              peak_python_tree_rss_mib=max(rss_samples)), indent=2))
        assert code == 0 and not surviving and not failures and not reader.is_alive() and integrity == "ok"
        assert 0 < counts["reports"] <= rows <= counts["reports"] + 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--minutes", type=int, choices=[10, 60, 240], default=10)
    parser.add_argument("--smoke-seconds", type=int)
    parser.add_argument("--slow-reader", type=float, default=0)
    args = parser.parse_args()
    run(args.smoke_seconds or args.minutes * 60, args.slow_reader)
