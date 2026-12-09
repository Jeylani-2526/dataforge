"""M8W31T1 — guards the list of readings each anomaly type changes (no trained model needed)."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import xai_fidelity as xf  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def test_changed_list_matches_the_corpus(monkeypatch):
    monkeypatch.chdir(ROOT)
    assert xf.check_changed_map() == []


def test_a_wrong_changed_list_is_caught(monkeypatch):
    """The list xai_probe.py had until M8W31T1: point_cloud_dropout does not move the ratio."""
    monkeypatch.chdir(ROOT)
    monkeypatch.setitem(xf.INJECTED, "point_cloud_dropout",
                        {"log_point_count", "min_intensity", "centroid_range_ratio"})
    wrong = xf.check_changed_map()
    assert [w.split(":")[0] for w in wrong] == ["point_cloud_dropout centroid_range_ratio"]


@pytest.mark.parametrize("stream, kind, level", [
    ("radar", "velocity_spike", 0.2), ("radar", "sensor_dropout", 0.2),
    ("radar", "ghost_target", 0.8), ("lidar", "point_cloud_dropout", 0.25),
    ("lidar", "ghost_point", 0.75), ("lidar", "noise_burst", 0.75),
    ("telemetry", "missing_reading", None),
])
def test_chance_level(stream, kind, level):
    assert xf.chance(stream, kind) == level
