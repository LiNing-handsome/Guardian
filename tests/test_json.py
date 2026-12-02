import json
from unittest.mock import Mock

from guardian import main
from guardian.interfaces.json_output import envelope


def test_null_blank_and_zero_are_distinct():
    report = envelope(resources={"cpu": {"cpu_percent": 0, "cpu_temperature_celsius": None}})
    assert "resources.cpu.cpu_percent" in report["data_quality"]["available"]
    assert "resources.cpu.cpu_temperature_celsius" in report["data_quality"]["unavailable"]
    assert report["resources"]["cpu"]["cpu_percent"] == 0


def test_complete_report_and_interrupt(monkeypatch, capsys, tmp_path, resources):
    monkeypatch.setattr(main, "detect", lambda *args: {"model": "test"})
    monkeypatch.setattr(main.Nvidia, "__enter__", lambda self: self)
    monkeypatch.setattr(main.Nvidia, "scan", lambda self: resources["gpu"])
    monkeypatch.setattr(main.DiskActivity, "__enter__", lambda self: self)
    monkeypatch.setattr(main.DiskActivity, "__exit__", Mock())
    monkeypatch.setattr(main.ResourceMonitor, "prime", lambda self: None)

    def frames(*args):
        yield resources, {"top_cpu": [], "top_memory": []}, dict.fromkeys(resources, "sample"), set(resources)
        raise KeyboardInterrupt

    monkeypatch.setattr(main.ResourceMonitor, "frames", frames)
    config = str(tmp_path / "config")
    assert main.main(["--config-dir", config, "report", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["device"]["model"] == "test"
    assert result["resources"]["cpu"]["cpu_percent"] == 30
    assert result["processes"]["top_cpu"] == []
    assert result["risk"]["level"] == "NORMAL"
    assert main.main(["--config-dir", config, "monitor", "--json"]) == 0
    capsys.readouterr()
    assert main.main(["--config-dir", config, "history", "--json"]) == 0
    assert len(json.loads(capsys.readouterr().out)["history"]) == 1
