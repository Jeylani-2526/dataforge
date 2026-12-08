"""M8W31T5 / M8W31T2 — tests for the explanation module. Numbers 1-6 are design note Section 11.

The database does not check what is inside shap_values, so these tests are the only guard.
shap is imported directly, not with importorskip: a skipped test here would guard nothing.
"""

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import feature_assembly as fa  # noqa: E402
import model_v2 as v2  # noqa: E402
import xai  # noqa: E402
from xai_probe import expected_path_length  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
WORKED_EXAMPLE = "f35f7db0-6e34-4c9e-a9b7-2cdafd71db3f"
# "(99.50 %; usually 24.01 to 95.79 %)" -> value, word, low, high
NUMBERS = re.compile(r"\((-?[\d.]+)[^;]*; (normal|usually) (-?[\d.]+) to (-?[\d.]+)")


class Stream:
    """One stream's test set, scored and explained by a freshly trained model."""

    def __init__(self, name):
        d = v2.train_stream(name)[0]
        te = d["is_test"]
        records = fa.read_corpus(name)
        previous = xai.previous_readings(records) if name == "telemetry" else [None] * len(records)
        self.rows = [dict(r, fused_event_id=r["event_id"], fused_timestamp_ms=r["timestamp_ms"],
                          previous=p)
                     for r, p, t in zip(records, previous, te) if t]
        self.X, self.types = d["X"][te], d["anomaly_type"][te]
        self.scorer = v2.V2Scorer(name)
        self.scores = self.scorer.score(self.X, d["rule"][te] if "rule" in d else None)
        self.alarm = self.scores["anomaly_label"] == 1
        self.alarm_types = self.types[self.alarm]
        self.reasons = [w for w in self.scores["reason"] if w]
        self.explainer = xai.Explainer(self.scorer)
        self.pairs = self.explainer.explain(self.rows, self.X, self.scores)


@pytest.fixture(scope="module")
def streams(tmp_path_factory):
    """Trains model v2 first: the .joblib files are not in git, so CI has none to load."""
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(ROOT)
        mp.setattr(v2, "ARTIFACTS", tmp_path_factory.mktemp("models"))
        return {name: Stream(name) for name in fa.STREAMS}


@pytest.mark.parametrize("name", ["radar", "lidar"])
def test_1_pushes_add_up_to_the_shorter_path(streams, name):
    s = streams[name]
    base = float(np.ravel(s.explainer.tree.expected_value)[0])
    path = expected_path_length(s.scorer.det.forest, s.X[s.alarm])
    total = s.explainer.push(s.X[s.alarm]).sum(axis=1)
    assert np.abs(total - (base - path)).max() < 1e-6


@pytest.mark.parametrize("name", ["radar", "lidar"])
def test_2_every_alarm_is_pushed_toward_the_alarm(streams, name):
    totals = [sum(f["shap_value"] for f in x["shap_values"]) for _, x in streams[name].pairs]
    assert min(totals) > 0


@pytest.mark.parametrize("name", ["radar", "lidar"])
def test_3_stored_shape(streams, name):
    for _, x in streams[name].pairs:
        values = [f["shap_value"] for f in x["shap_values"]]
        assert sorted(f["feature"] for f in x["shap_values"]) == sorted(fa.FEATURES[name])
        assert values == sorted(values, reverse=True)
        for f in x["shap_values"]:
            assert set(f) == {"feature", "shap_value", "direction"}
            assert f["direction"] == ("positive" if f["shap_value"] > 0 else "negative")
        positive = [f["feature"] for f in x["shap_values"] if f["shap_value"] > 0]
        assert x["top_features"] == positive[:3]


def test_4_telemetry_never_calls_tree_explainer(streams, monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("TreeExplainer called for TELEMETRY")

    monkeypatch.setattr(xai.shap, "TreeExplainer", fail)
    monkeypatch.chdir(ROOT)
    s = streams["telemetry"]
    pairs = xai.Explainer(s.scorer).explain(s.rows, s.X, s.scores)
    assert pairs == s.pairs
    assert all(x["shap_values"] == [] for _, x in pairs)


def test_4_telemetry_names_the_rule_or_the_parameter(streams):
    s = streams["telemetry"]
    alarm_rows = [r for r, a in zip(s.rows, s.alarm) if a]
    seen = set()
    for row, why, (_, x) in zip(alarm_rows, s.reasons, s.pairs):
        rule = why.partition("+")[0] if why.startswith("rule:") else ""
        by_value = "isolation_forest" in why or "zscore" in why
        field = {"": [], "rule:sequence_gap": ["sequence_number"],
                 "rule:timestamp_not_advancing": ["timestamp_ms"]}[rule]
        assert x["top_features"] == field + ([row["parameter_name"]] if by_value else [])
        seen.add((rule, by_value))
    assert len(seen) == 5       # value only, each rule alone, each rule with a value


def test_4_rule_text():
    row = {"device_id": "UAV-01", "sequence_number": 46, "timestamp_ms": 1794467160123,
           "previous": {"sequence_number": 41, "timestamp_ms": 1794467160500}}
    assert xai.rule_sentence("sequence_gap", row) == \
        "4 readings are missing from device UAV-01, between number 41 and number 46"
    assert xai.rule_sentence("sequence_gap", dict(row, sequence_number=43)) == \
        "1 reading is missing from device UAV-01, between number 41 and number 43"
    assert xai.rule_sentence("timestamp_not_advancing", row) == (
        "the clock of device UAV-01 did not advance "
        "(this reading 07:06:00.123 UTC; the one before it 07:06:00.500 UTC)")


def test_5_worked_example_reproduces_exactly(streams):
    (alert, x), = [p for p in streams["radar"].pairs if p[0]["fused_event_id"] == WORKED_EXAMPLE]
    assert x["shap_values"] == [
        {"feature": "velocity_ms", "shap_value": 3.0813, "direction": "positive"},
        {"feature": "bearing_deg", "shap_value": 0.9006, "direction": "positive"},
        {"feature": "signal_strength_db", "shap_value": -0.1637, "direction": "negative"},
        {"feature": "range_m", "shap_value": -0.1682, "direction": "negative"},
        {"feature": "elevation_deg", "shap_value": -0.2504, "direction": "negative"},
    ]
    assert x["top_features"] == ["velocity_ms", "bearing_deg"]
    assert alert["explanation_summary"] == (
        "RADAR alarm: velocity is far above its normal range "
        "(1400.68 m/s; normal -100.00 to 299.99 m/s).")
    assert x["explanation_text"] == alert["explanation_summary"] + (
        " Also contributing: bearing. "
        "Second check (z-score): velocity is 13.0 times its normal spread from typical.")
    assert (alert["risk_score"], alert["confidence"]) == (1.0, 1.0)


def test_6_model_version_fits_the_column(streams):
    for s in streams.values():
        for pair in s.pairs:
            for row in pair:
                assert row["model_version"] == v2.MODEL_VERSION
                assert len(row["model_version"]) <= 20


@pytest.mark.parametrize("name", fa.STREAMS)
def test_one_pair_per_alarm_and_none_for_normal_rows(streams, name):
    s = streams[name]
    ids = [r["fused_event_id"] for r, a in zip(s.rows, s.alarm) if a]
    assert [a["fused_event_id"] for a, _ in s.pairs] == ids
    for alert, x in s.pairs:
        assert (alert["time"], alert["fused_event_id"]) == (x["time"], x["fused_event_id"])
        assert alert["source_type"] == name.upper()
        assert alert["anomaly_label"] == 1 and alert["status"] == "active"
        assert x["explanation_text"].startswith(alert["explanation_summary"])
        assert 1 <= len(x["top_features"]) <= 3


@pytest.mark.parametrize("name", fa.STREAMS)
def test_rows_hold_plain_json_values(streams, name):
    for alert, x in streams[name].pairs:
        json.dumps([x["shap_values"], x["top_features"]], allow_nan=False)
        assert type(alert["risk_score"]) is float and type(alert["confidence"]) is float


def test_no_alarm_gives_no_rows(streams):
    s = streams["radar"]
    X = s.X[~s.alarm][:5]
    assert s.explainer.explain(s.rows[:5], X, s.scorer.score(X)) == []


def test_below_normal_still_has_a_positive_direction(streams):
    """A velocity spike can be negative: the text says below, the direction stays positive."""
    s = streams["radar"]
    low = [x for (_, x), t in zip(s.pairs, s.alarm_types)
           if t == "velocity_spike" and "velocity is far below its normal" in x["explanation_text"]]
    assert low
    for x in low:
        assert x["shap_values"][0]["feature"] == "velocity_ms"
        assert x["shap_values"][0]["direction"] == "positive"


def test_event_time_keeps_its_milliseconds(streams):
    s = streams["radar"]
    row = dict(s.rows[int(np.flatnonzero(s.alarm)[0])], fused_timestamp_ms=1794467160123)
    X = s.X[s.alarm][:1]
    (alert, _), = s.explainer.explain([row], X, s.scorer.score(X))
    assert alert["time"] == datetime(2026, 11, 12, 7, 6, 0, 123000, tzinfo=timezone.utc)


def test_a_push_that_rounds_to_zero_is_not_a_top_feature():
    stored, top = xai.rank_features(["a", "b", "c"], np.array([-0.00001, 0.5, 0.00001]), {})
    assert [(f["feature"], f["direction"]) for f in stored] == \
        [("b", "positive"), ("c", "negative"), ("a", "negative")]
    assert json.dumps([f["shap_value"] for f in stored]) == "[0.5, 0.0, 0.0]"
    assert top == ["b"]


def test_z_score_feature_is_named_when_no_feature_pushes():
    _, top = xai.rank_features(["a", "b"], np.array([-0.2, -0.1]), {"zscore": "a"})
    assert top == ["a"]


# --- M8W31T2: operator text and tie-break ---

def test_injected_anomalies_read_out_of_range_and_false_alarms_do_not(streams):
    for s in streams.values():
        for (alert, x), kind, why in zip(s.pairs, s.alarm_types, s.reasons):
            if why.startswith("rule:"):
                continue
            borderline = "no reading is out of range" in alert["explanation_summary"]
            assert borderline == (kind == "normal")
            assert borderline == x["explanation_text"].endswith(f"{xai.BORDERLINE}.")


@pytest.mark.parametrize("name", fa.STREAMS)
def test_the_reading_lies_outside_the_range_shown_next_to_it(streams, name):
    checked = 0
    for alert, _ in streams[name].pairs:
        found = NUMBERS.search(alert["explanation_summary"])
        if found is None or "Unusual combination" in alert["explanation_summary"]:
            continue
        value, low, high = (float(found.group(i)) for i in (1, 3, 4))
        assert value <= low or value >= high, alert["explanation_summary"]
        checked += 1
    assert checked > 150


@pytest.mark.parametrize("name", fa.STREAMS)
def test_text_uses_plain_names_only(streams, name):
    for _, x in streams[name].pairs:
        assert "_" not in x["explanation_text"]


def test_every_reading_has_a_plain_name_and_a_normal_range(monkeypatch):
    monkeypatch.chdir(ROOT)
    expected = {*fa.FEATURES["radar"], *fa.FEATURES["lidar"], *fa.load_value_stats()}
    assert set(xai.PLAIN) == set(xai.load_ranges()) == expected


def test_committed_ranges_match_the_training_data(monkeypatch):
    monkeypatch.chdir(ROOT)
    built, committed = xai.build_ranges(), xai.load_ranges()
    for name, r in built.items():
        assert r == pytest.approx(committed[name], abs=1e-3), name


def test_levels_and_wording():
    r = {"min": 20.0, "p5": 24.0, "median": 60.0, "p95": 96.0, "max": 100.0}
    cases = {
        150.0: ("out", "battery level is far above its normal range "
                       "(150.00 %; normal 20.00 to 100.00 %)"),
        104.0: ("out", "battery level is above its normal range "
                       "(104.00 %; normal 20.00 to 100.00 %)"),
        100.5: ("edge", "battery level, high (100.50 %; usually 24.00 to 96.00 %)"),
        21.0: ("edge", "battery level, low (21.00 %; usually 24.00 to 96.00 %)"),
        90.0: ("usual", "battery level, high (90.00 %; usually 24.00 to 96.00 %)"),
    }
    for value, expected in cases.items():
        assert xai.describe("battery_pct", value, r) == expected


def test_lead_never_claims_all_readings_are_in_range_when_one_is_not():
    r = {"min": 0.0, "p5": 5.0, "median": 50.0, "p95": 95.0, "max": 100.0}
    ranges = {"velocity_ms": r, "range_m": r}
    lead = xai.lead_sentence("velocity_ms", {"velocity_ms": 99.0, "range_m": 50.0}, ranges)
    assert lead == ("no reading is out of range. Most unusual: velocity, high "
                    "(99.00 m/s; usually 5.00 to 95.00 m/s)", True)
    lead = xai.lead_sentence("velocity_ms", {"velocity_ms": 80.0, "range_m": 50.0}, ranges)
    assert lead[0].startswith("no reading is out of range. Unusual combination, led by: velocity")
    lead = xai.lead_sentence("velocity_ms", {"velocity_ms": 99.0, "range_m": 900.0}, ranges)
    assert lead == ("most unusual: velocity, high (99.00 m/s; usually 5.00 to 95.00 m/s)", False)


def test_bearing_is_near_north_not_high_or_low(streams):
    ranges = streams["radar"].explainer.ranges["bearing_deg"]
    for value in (0.49, 359.5):
        assert xai.describe("bearing_deg", value, ranges)[1].startswith("bearing, near north (")


def test_point_count_is_shown_in_points():
    r = {"min": np.log1p(10000), "p5": np.log1p(19000), "median": np.log1p(100000),
         "p95": np.log1p(190000), "max": np.log1p(200000)}
    assert xai.describe("log_point_count", np.log1p(1), r)[1] == (
        "point count is far below its normal range (1 point; normal 10000 to 200000 points)")


@pytest.mark.parametrize("name", ["radar", "lidar"])
def test_stored_shap_sum_orders_alarms_that_share_risk_1(streams, name):
    """The tie-break inside one sensor (open_items_m7.md Item 5)."""
    sums = [round(sum(f["shap_value"] for f in x["shap_values"]), 4)
            for a, x in streams[name].pairs if a["risk_score"] == 1.0]
    assert len(sums) > 250
    assert len(set(sums)) >= 0.98 * len(sums)
