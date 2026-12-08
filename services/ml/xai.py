"""M8W31T5 — explains model v2 alarms: one anomaly_alerts row + one xai_explanations row each.

    scorer = v2.V2Scorer("radar")
    pairs = Explainer(scorer).explain(rows, X, scorer.score(X))

Design: docs/milestones/milestone8/m8w29t1_xai_design.md. Text wording is a draft until M8W31T2.
"""

from datetime import datetime, timedelta, timezone

import numpy as np
import shap

import feature_assembly as fa
import model_v2 as v2

MAX_TOP_FEATURES = 3
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
RULE_FIELD = {"sequence_gap": "sequence_number", "timestamp_not_advancing": "timestamp_ms"}
UNITS = {
    "range_m": " m", "bearing_deg": " deg", "elevation_deg": " deg", "velocity_ms": " m/s",
    "signal_strength_db": " dB", "centroid_x_m": " m", "centroid_y_m": " m",
    "centroid_z_m": " m", "max_range_m": " m",
    "cpu_temp_c": " °C", "battery_pct": " %", "voltage_v": " V",
}


def previous_readings(records):
    """Telemetry records in arrival order -> each one's previous record on the same device."""
    last, out = {}, []
    for rec in records:
        out.append(last.get(rec["device_id"]))
        last[rec["device_id"]] = rec
    return out


def rank_features(names, push, fired):
    """One alarm's pushes -> (shap_values, top_features) as stored."""
    stored = []
    for j in np.argsort(-push, kind="stable"):
        value = round(float(push[j]), 4) + 0.0      # + 0.0 turns -0.0 into 0.0
        stored.append({"feature": names[j], "shap_value": value,
                       "direction": "positive" if value > 0 else "negative"})
    top = [s["feature"] for s in stored if s["shap_value"] > 0][:MAX_TOP_FEATURES]
    # No positive feature means the forest saw nothing unusual, so the z-score check fired.
    return stored, top or [fired["zscore"]]


def side(value, typical):
    """Above or below normal. Not the same as direction, which is toward or away from the alarm."""
    return "above" if value > typical else "below"


def value_sentence(name, value, typical):
    unit = UNITS.get(name, "")
    return (f"{name} is far {side(value, typical)} normal "
            f"({value:.2f}{unit}; typical {typical:.2f}{unit})")


def rule_sentence(rule, row):
    prev = row["previous"]
    if rule == "sequence_gap":
        first, last = prev["sequence_number"], row["sequence_number"]
        n = last - first - 1
        return (f"{n} reading{' is' if n == 1 else 's are'} missing between "
                f"sequence_number {first} and {last}")
    if rule == "timestamp_not_advancing":
        return (f"timestamp_ms did not advance ({row['timestamp_ms']}; "
                f"previous reading {prev['timestamp_ms']})")
    raise ValueError(f"unknown telemetry rule: {rule}")


class Explainer:
    """Explains one stream's alarms with the same model that raised them."""

    def __init__(self, scorer, value_stats=None):
        self.det = scorer.det
        self.is_telemetry = scorer.stream == "telemetry"
        if self.is_telemetry:
            # One feature only: TreeExplainer raises IndexError, and there is nothing to split.
            self.value_stats = value_stats or fa.load_value_stats()
        else:
            self.tree = shap.TreeExplainer(self.det.forest)

    def push(self, X):
        """-SHAP per feature, in tree splits. Positive = pushes toward the alarm."""
        return -self.tree.shap_values(np.asarray(X, dtype=float))

    def explain(self, rows, X, scores):
        """Returns [(alert, explanation)] for the alarms only, as dicts keyed by column name.

        rows: one dict per row of X, as feature_assembly.fetch_scoring_rows() returns them.
              Rule alarms also need row["previous"], from previous_readings().
        scores: what V2Scorer.score() returned for X.
        """
        X = np.asarray(X, dtype=float)
        alarms = np.flatnonzero(np.asarray(scores["anomaly_label"]) == 1)
        if len(alarms) == 0:
            return []
        push = None if self.is_telemetry else self.push(X[alarms])

        pairs = []
        for k, i in enumerate(alarms):
            # "isolation_forest+zscore:velocity_ms" -> {"isolation_forest": "", "zscore": ...}
            fired = dict(p.partition(":")[::2] for p in scores["reason"][i].split("+"))
            if self.is_telemetry:
                stored, top, sentences = self._telemetry(rows[i], fired)
            else:
                stored, top, sentences = self._radar_lidar(X[i], push[k], fired)
            pairs.append(self._rows(rows[i], float(scores["risk_score"][i]),
                                    float(scores["confidence"][i]), stored, top, sentences))
        return pairs

    def _radar_lidar(self, x, push, fired):
        names = self.det.feature_names
        stored, top = rank_features(names, push, fired)
        lead = names.index(top[0])
        sentences = [value_sentence(top[0], x[lead], self.det.med[lead])]
        if len(top) > 1:
            sentences.append("Also contributing: " + ", ".join(top[1:]))
        if "zscore" in fired:
            j = names.index(fired["zscore"])
            z = abs(x[j] - self.det.med[j]) / self.det.mad[j]
            sentences.append(f"z-score check: {names[j]} is {z:.1f} times its normal spread "
                             f"{side(x[j], self.det.med[j])} typical")
        return stored, top, sentences

    def _telemetry(self, row, fired):
        top, sentences = [], []
        if "rule" in fired:
            top.append(RULE_FIELD[fired["rule"]])
            sentences.append(rule_sentence(fired["rule"], row))
        if "isolation_forest" in fired or "zscore" in fired:
            name = row["parameter_name"]
            text = value_sentence(name, float(row["value"]), self.value_stats[name]["mean"])
            top.append(name)
            sentences.append(f"Also, {text}" if sentences else text)
        return [], top, sentences

    @staticmethod
    def _rows(row, risk, confidence, shap_values, top, sentences):
        sentences = [f"{s}." for s in sentences]
        sentences[0] = f"{row['sensor_type']} alarm: {sentences[0]}"
        # Both tables share this key, so the pair can always be joined.
        key = {"time": EPOCH + timedelta(milliseconds=int(row["fused_timestamp_ms"])),
               "fused_event_id": str(row["fused_event_id"]),
               "model_version": v2.MODEL_VERSION}
        alert = {**key, "source_type": row["sensor_type"], "anomaly_label": 1,
                 "risk_score": risk, "confidence": confidence, "status": "active",
                 "explanation_summary": sentences[0]}
        explanation = {**key, "explanation_text": " ".join(sentences),
                       "shap_values": shap_values, "top_features": top}
        return alert, explanation
