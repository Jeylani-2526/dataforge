"""M8W31T5 — tests for the explanation module. Numbers 1-6 are design note Section 11.

The database does not check what is inside shap_values, so these tests are the only guard.
shap is imported directly, not with importorskip: a skipped test here would guard nothing.
"""

import json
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
    row = {"sequence_number": 46, "timestamp_ms": 9000,
           "previous": {"sequence_number": 41, "timestamp_ms": 9000}}
    assert xai.rule_sentence("sequence_gap", row) == \
        "4 readings are missing between sequence_number 41 and 46"
    assert xai.rule_sentence("sequence_gap", dict(row, sequence_number=43)) == \
        "1 reading is missing between sequence_number 41 and 43"
    assert xai.rule_sentence("timestamp_not_advancing", row) == \
        "timestamp_ms did not advance (9000; previous reading 9000)"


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
        "RADAR alarm: velocity_ms is far above normal (1400.68 m/s; typical 100.25 m/s).")
    assert x["explanation_text"] == alert["explanation_summary"] + (
        " Also contributing: bearing_deg. "
        "z-score check: velocity_ms is 13.0 times its normal spread above typical.")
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
           if t == "velocity_spike" and "velocity_ms is far below normal" in x["explanation_text"]]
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
