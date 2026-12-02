from pathlib import Path

import pytest

from guardian.config import load_config


@pytest.fixture
def thresholds():
    return load_config(Path("config"))[2]


@pytest.fixture
def resources():
    return {
        "cpu": {"cpu_percent": 30},
        "memory": {"memory_available_bytes": 10 * 1024 ** 3, "commit_percent": 40},
        "gpu": {"devices": [{"gpu_memory_used_bytes": 2, "gpu_memory_total_bytes": 8,
                             "gpu_temperature_celsius": 40}]},
        "disk": {"disk_activity_percent": 10, "volumes": [{"disk_free_bytes": 100 * 1024 ** 3}]},
    }
