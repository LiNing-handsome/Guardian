import json
from pathlib import Path

import pytest

from guardian.config import load_config


@pytest.mark.parametrize("interval", [0, -1, True, float("nan"), "abc"])
def test_reject_invalid_intervals(tmp_path, thresholds, interval):
    thresholds["monitoring"]["cpu_interval_seconds"] = interval
    (tmp_path / "thresholds.json").write_text(json.dumps(thresholds))
    with pytest.raises(ValueError, match="cpu_interval_seconds"):
        load_config(tmp_path)
