import pytest

from guardian.core.risk_analyzer import GIB, RiskAnalyzer


def sample(analyzer, resources, now, fresh=None):
    return analyzer.analyze(resources, dict.fromkeys(resources, str(now)),
                            set(resources) if fresh is None else fresh, str(now), now)


@pytest.mark.parametrize(("available", "level"), [(10, "NORMAL"), (6, "WARNING"), (5, "WARNING"),
                          (4, "CRITICAL"), (3, "CRITICAL"), (2, "CRITICAL"), (1, "EMERGENCY")])
def test_memory_levels(thresholds, resources, available, level):
    resources["memory"]["memory_available_bytes"] = available * GIB
    assert sample(RiskAnalyzer(thresholds), resources, 0)["level"] == level


def test_cpu_duration_hysteresis_and_stale_samples(thresholds, resources):
    analyzer = RiskAnalyzer(thresholds)
    assert sample(analyzer, resources, 0)["level"] == "NORMAL"
    resources["cpu"]["cpu_percent"] = 85
    assert sample(analyzer, resources, 1)["level"] == "NORMAL"
    for now in range(3, 31, 2):
        assert sample(analyzer, resources, now)["level"] == "NORMAL"
    assert sample(analyzer, resources, 31)["level"] == "WARNING"
    resources["cpu"]["cpu_percent"] = 95
    for now in range(32, 62, 2):
        assert sample(analyzer, resources, now)["level"] == "WARNING"
    assert sample(analyzer, resources, 62, {"disk"})["level"] == "WARNING"
    assert sample(analyzer, resources, 62)["level"] == "CRITICAL"
    resources["cpu"]["cpu_percent"] = 93
    assert sample(analyzer, resources, 64)["level"] == "CRITICAL"
    resources["cpu"]["cpu_percent"] = 80
    assert sample(analyzer, resources, 66)["level"] == "NORMAL"


def test_cpu_sampling_gap_restarts_sustained_window(thresholds, resources):
    analyzer = RiskAnalyzer(thresholds)
    resources["cpu"]["cpu_percent"] = 99
    sample(analyzer, resources, 0)
    sample(analyzer, resources, 2)
    assert sample(analyzer, resources, 60)["level"] == "NORMAL"


def test_commit_growth_and_independent_reasons(thresholds, resources):
    analyzer = RiskAnalyzer(thresholds)
    resources["memory"].update(memory_available_bytes=3 * GIB, commit_percent=98.0)
    for second in range(13):
        resources["memory"]["commit_percent"] += 0.1
        result = sample(analyzer, resources, second)
    assert result["level"] == "EMERGENCY"
    assert {item["metric"] for item in result["reasons"]} == {"memory_available_bytes", "commit_percent"}
    resources["gpu"]["devices"] = None
    resources["memory"]["commit_percent"] = None
    result = sample(analyzer, resources, 14)
    assert result["level"] == "CRITICAL"
    assert {"commit_percent", "gpu_memory_percent", "gpu_temperature_celsius"} <= set(result["unavailable"])
