"""M8W31T5 / M8W31T2 — explains model v2 alarms: one anomaly_alerts row + one xai_explanations
row each.

    scorer = v2.V2Scorer("radar")
    pairs = Explainer(scorer).explain(rows, X, scorer.score(X))

    python services/ml/xai.py ranges     # rebuilds artifacts/normal_ranges.json

Design: docs/milestones/milestone8/m8w29t1_xai_design.md.
"""

import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import shap

import feature_assembly as fa
import model_v2 as v2

RANGES_PATH = Path("services/ml/artifacts/normal_ranges.json")
MAX_TOP_FEATURES = 3
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
RULE_FIELD = {"sequence_gap": "sequence_number", "timestamp_not_advancing": "timestamp_ms"}

# How far beyond the normal minimum or maximum a reading is, as a share of the range's width.
OUT_OF_RANGE = 0.01
FAR_OUT_OF_RANGE = 0.10

# Feature or telemetry parameter -> (name an operator reads, unit).
PLAIN = {
    "range_m": ("target distance", "m"),
    "bearing_deg": ("bearing", "deg"),
    "elevation_deg": ("elevation angle", "deg"),
    "velocity_ms": ("velocity", "m/s"),
    "signal_strength_db": ("signal strength", "dB"),
    "log_point_count": ("point count", "points"),
    "centroid_x_m": ("point cloud centre x", "m"),
    "centroid_y_m": ("point cloud centre y", "m"),
    "centroid_z_m": ("point cloud centre height", "m"),
    "max_range_m": ("farthest point distance", "m"),
    "avg_intensity": ("average intensity", ""),
    "min_intensity": ("minimum intensity", ""),
    "centroid_range_ratio": ("point cloud centre distance", "times the farthest point"),
    "cpu_temp_c": ("CPU temperature", "°C"),
    "battery_pct": ("battery level", "%"),
    "voltage_v": ("voltage", "V"),
}
BORDERLINE = "Borderline alarm: about 1 in 100 normal records also raises one"


def build_ranges():
    """Minimum, middle 90% and maximum of every reading, from NORMAL TRAINING rows only."""
    columns = {}
    for stream in ("radar", "lidar"):
        d = fa.load_corpus(stream)
        normal = d["X"][~d["is_test"] & (d["y"] == 0)]
        columns.update(zip(d["feature_names"], normal.T))
    test_ids = fa.read_test_ids("telemetry")
    for r in fa.read_corpus("telemetry"):
        if r["event_id"] not in test_ids and r["label"] == 0:
            columns.setdefault(r["parameter_name"], []).append(float(r["value"]))
    keys = ("min", "p5", "median", "p95", "max")
    return {name: {k: round(float(q), 4)
                   for k, q in zip(keys, np.percentile(col, [0, 5, 50, 95, 100]))}
            for name, col in columns.items()}


def load_ranges():
    return json.loads(RANGES_PATH.read_text(encoding="utf-8"))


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


def with_unit(name, value):
    if name == "log_point_count":
        points = round(math.expm1(value))
        return f"{points} point{'' if points == 1 else 's'}"
    return f"{value:.2f} {PLAIN[name][1]}".rstrip()


def describe(name, value, r):
    """One reading against its normal data -> (level, text).

    level: "out" = outside the normal range, "edge" = inside it but outside the middle 90%,
    "usual" = inside the middle 90%. High or low comes from the median, never from direction.
    """
    label = PLAIN[name][0]
    beyond = max(value - r["max"], r["min"] - value) / (r["max"] - r["min"])
    if beyond > OUT_OF_RANGE:
        far = "far " if beyond > FAR_OUT_OF_RANGE else ""
        side = "above" if value > r["median"] else "below"
        low, high = r["min"], r["max"]
        level, start, word = "out", f"{label} is {far}{side} its normal range", "normal"
    else:
        side = "high" if value > r["median"] else "low"
        if name == "bearing_deg":
            side = "near north"         # 0 and 360 deg are the same direction, not low and high
        low, high = r["p5"], r["p95"]
        level = "usual" if low <= value <= high else "edge"
        start, word = f"{label}, {side}", "usually"
    low = with_unit(name, low).split(" ")[0]
    return level, f"{start} ({with_unit(name, value)}; {word} {low} to {with_unit(name, high)})"


def lead_sentence(name, readings, ranges):
    """First part of the text, and whether the alarm is borderline (no reading out of range).

    readings: every reading of the record, {name: value}.
    """
    levels = {n: describe(n, v, ranges[n])[0] for n, v in readings.items()}
    text = describe(name, readings[name], ranges[name])[1]
    if levels[name] == "out":
        return text, False
    start = "most unusual" if levels[name] == "edge" else "unusual combination, led by"
    if "out" in levels.values():
        return f"{start}: {text}", False
    return f"no reading is out of range. {start.capitalize()}: {text}", True


def rule_sentence(rule, row):
    prev = row["previous"]
    if rule == "sequence_gap":
        first, last = prev["sequence_number"], row["sequence_number"]
        n = last - first - 1
        return (f"{n} reading{' is' if n == 1 else 's are'} missing from device "
                f"{row['device_id']}, between number {first} and number {last}")
    if rule == "timestamp_not_advancing":
        now, before = (f"{EPOCH + timedelta(milliseconds=int(r['timestamp_ms'])):%H:%M:%S.%f}"[:-3]
                       for r in (row, prev))
        return (f"the clock of device {row['device_id']} did not advance "
                f"(this reading {now} UTC; the one before it {before} UTC)")
    raise ValueError(f"unknown telemetry rule: {rule}")


class Explainer:
    """Explains one stream's alarms with the same model that raised them."""

    def __init__(self, scorer):
        self.det = scorer.det
        self.ranges = load_ranges()
        self.is_telemetry = scorer.stream == "telemetry"
        if not self.is_telemetry:
            # TELEMETRY has one feature: TreeExplainer raises IndexError, nothing to split.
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
        lead, borderline = lead_sentence(top[0], dict(zip(names, x)), self.ranges)
        sentences = [lead]
        if len(top) > 1:
            sentences.append("Also contributing: " + ", ".join(PLAIN[n][0] for n in top[1:]))
        if "zscore" in fired:
            j = names.index(fired["zscore"])
            z = abs(x[j] - self.det.med[j]) / self.det.mad[j]
            sentences.append(f"Second check (z-score): {PLAIN[names[j]][0]} is {z:.1f} times "
                             "its normal spread from typical")
        if borderline:
            sentences.append(BORDERLINE)
        return stored, top, sentences

    def _telemetry(self, row, fired):
        name, value = row["parameter_name"], float(row["value"])
        if "rule" not in fired:
            lead, borderline = lead_sentence(name, {name: value}, self.ranges)
            return [], [name], [lead, BORDERLINE] if borderline else [lead]
        top, sentences = [RULE_FIELD[fired["rule"]]], [rule_sentence(fired["rule"], row)]
        if "isolation_forest" in fired or "zscore" in fired:
            level, text = describe(name, value, self.ranges[name])
            top.append(name)
            sentences.append(f"Also, {text}" if level == "out" else f"Also unusual: {text}")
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


def main():
    if sys.argv[1:] != ["ranges"]:
        print("usage: python services/ml/xai.py ranges")
        return 2
    RANGES_PATH.write_text(json.dumps(build_ranges(), indent=2) + "\n", encoding="utf-8",
                           newline="\n")
    print(f"wrote {RANGES_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
