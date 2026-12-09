"""M8W31T1 — explanation fidelity and latency on the M3 test set, from xai.py's real output.

    python services/ml/model_v2.py train     # trained models are not in git
    python services/ml/xai_fidelity.py

Report: docs/milestones/milestone8/m8w31t1_fidelity_latency.md
"""

import os
import platform
import sys
import time
from collections import Counter

import numpy as np
import shap
import sklearn

import feature_assembly as fa
import model_v2 as v2
import xai
from xai_probe import INJECTED

# TELEMETRY has no ranking: the explanation names the rule field or the parameter that fired.
TELEMETRY_CHANGED = {"missing_reading": "sequence_number", "timestamp_stall": "timestamp_ms",
                     "out_of_range_value": "parameter_name"}
# Distance from normal (KS statistic). Measured: changed readings 0.33 or more, others 0.07 or less.
CHANGED_MIN, UNCHANGED_MAX = 0.25, 0.10
PASSES = 3


def ks_distance(a, b):
    a, b = np.sort(a), np.sort(b)
    v = np.concatenate([a, b])
    return float(np.max(np.abs(np.searchsorted(a, v, side="right") / len(a)
                               - np.searchsorted(b, v, side="right") / len(b))))


def check_changed_map():
    """INJECTED against the corpus itself -> list of disagreements (empty when it holds)."""
    wrong = []
    for stream in ("radar", "lidar"):
        d = fa.load_corpus(stream)
        normal = d["X"][d["y"] == 0]
        for kind in sorted(set(d["anomaly_type"]) - {"normal"}):
            X = d["X"][d["anomaly_type"] == kind]
            for j, name in enumerate(d["feature_names"]):
                dist = ks_distance(X[:, j], normal[:, j])
                unclear = CHANGED_MIN >= dist > UNCHANGED_MAX
                if unclear or (name in INJECTED[kind]) != (dist > CHANGED_MIN):
                    wrong.append(f"{kind} {name}: distance {dist:.2f}")
    return wrong


def chance(stream, kind):
    """A feature picked at random is a changed one this often. None for TELEMETRY."""
    if stream == "telemetry":
        return None
    return len(INJECTED[kind]) / len(fa.FEATURES[stream])


def changed_fields(stream, kind, row):
    if stream == "telemetry":
        field = TELEMETRY_CHANGED[kind]
        return {row[field] if field == "parameter_name" else field}
    return INJECTED[kind]


def load_test_set(stream):
    d = fa.load_corpus(stream)
    te = d["is_test"]
    records = fa.read_corpus(stream)
    previous = xai.previous_readings(records) if stream == "telemetry" else [None] * len(records)
    rows = [dict(r, fused_event_id=r["event_id"], fused_timestamp_ms=r["timestamp_ms"],
                 previous=p) for r, p, t in zip(records, previous, te) if t]
    scorer = v2.V2Scorer(stream)
    X = d["X"][te]
    scores = scorer.score(X, d["rule"][te] if "rule" in d else None)
    return rows, X, d["anomaly_type"][te], scorer, scores


def fidelity(stream, rows, types, scores, pairs):
    alarm = np.asarray(scores["anomaly_label"]) == 1
    alarm_rows, alarm_types = [r for r, a in zip(rows, alarm) if a], types[alarm]
    out = {}
    for kind in sorted(set(types)):
        k = np.flatnonzero(alarm_types == kind)
        res = {"in_test": int((types == kind).sum()), "explained": len(k),
               "lead": Counter(pairs[i][1]["top_features"][0] for i in k)}
        if kind == "normal":
            res["borderline"] = sum("no reading is out of range" in pairs[i][0][
                "explanation_summary"] for i in k)
        else:
            changed = [changed_fields(stream, kind, alarm_rows[i]) for i in k]
            named = [pairs[i][1]["top_features"] for i in k]
            # "Also contributing" in the text = every name after the first.
            res.update(chance=chance(stream, kind),
                       top1=sum(n[0] in c for n, c in zip(named, changed)),
                       also=sum(len(n) - 1 for n in named),
                       also_changed=sum(f in c for n, c in zip(named, changed) for f in n[1:]))
        out[kind] = res
    return out


def latency(scorer, rows, X, scores):
    """ms per alarm, one alarm per call as a live writer would; plus batch and one-time setup."""
    t0 = time.perf_counter()
    explainer = xai.Explainer(scorer)
    setup = (time.perf_counter() - t0) * 1000
    idx = np.flatnonzero(np.asarray(scores["anomaly_label"]) == 1)

    def one(i):
        part = {k: (v[i:i + 1] if isinstance(v, np.ndarray) else [v[i]])
                for k, v in scores.items()}
        explainer.explain([rows[i]], X[i:i + 1], part)

    for i in idx[:5]:                       # warm-up, not counted
        one(i)
    times = []
    for _ in range(PASSES):
        for i in idx:
            t0 = time.perf_counter()
            one(i)
            times.append((time.perf_counter() - t0) * 1000)
    t0 = time.perf_counter()
    explainer.explain(rows, X, scores)
    batch = (time.perf_counter() - t0) * 1000 / len(idx)
    t = np.array(times)
    return {"alarms": len(idx), "median": float(np.median(t)), "p95": float(np.percentile(t, 95)),
            "max": float(t.max()), "batch": batch, "setup": setup}


def pct(n, d):
    return f"{n}/{d} ({100 * n / d:5.1f}%)" if d else "—"


def main():
    wrong = check_changed_map()
    if wrong:
        print("Changed-feature list disagrees with the corpus:", *wrong, sep="\n  ")
        return 1
    results, timing = {}, {}
    for stream in fa.STREAMS:
        rows, X, types, scorer, scores = load_test_set(stream)
        pairs = xai.Explainer(scorer).explain(rows, X, scores)
        results[stream] = fidelity(stream, rows, types, scores, pairs)
        timing[stream] = latency(scorer, rows, X, scores)

    print(f"Model {v2.MODEL_VERSION}. M3 test set, synthetic anomalies. Changed-feature list "
          "checked against the corpus.\n")
    print("FIDELITY — the explanation's top feature is one the anomaly changed")
    print(f"{'stream':10s}{'anomaly type':21s}{'in test':>8s}{'explained':>10s}"
          f"{'top-1 changed':>19s}{'chance':>8s}{'also named, changed':>23s}")
    for stream, res in results.items():
        for kind, r in res.items():
            if kind == "normal":
                continue
            c = "—" if r["chance"] is None else f"{100 * r['chance']:.0f}%"
            print(f"{stream:10s}{kind:21s}{r['in_test']:8d}{r['explained']:10d}"
                  f"{pct(r['top1'], r['explained']):>19s}{c:>8s}"
                  f"{pct(r['also_changed'], r['also']):>23s}")
    print("\nTop feature named, per type")
    for stream, res in results.items():
        for kind, r in res.items():
            if kind != "normal":
                print(f"  {stream:10s}{kind:21s}{dict(r['lead'].most_common())}")

    print("\nFALSE ALARMS — alarms on normal test records (no changed feature to check)")
    for stream, res in results.items():
        r = res["normal"]
        print(f"  {stream:10s}{r['explained']:4d} alarms, read as borderline "
              f"{pct(r['borderline'], r['explained'])}")
        print(f"            lead {dict(r['lead'].most_common())}")

    print(f"\nLATENCY — xai.py only, scoring and database write excluded, "
          f"{PASSES} passes per alarm")
    print(f"  machine: {platform.system()} {platform.release()}, "
          f"{platform.processor() or platform.machine()}, {os.cpu_count()} CPUs, "
          f"Python {platform.python_version()}, shap {shap.__version__}, "
          f"scikit-learn {sklearn.__version__}")
    print(f"  {'stream':10s}{'alarms':>7s}{'median ms':>11s}{'p95 ms':>9s}{'max ms':>9s}"
          f"{'batch ms/alarm':>16s}{'setup ms':>10s}")
    for stream, t in timing.items():
        print(f"  {stream:10s}{t['alarms']:7d}{t['median']:11.2f}{t['p95']:9.2f}{t['max']:9.2f}"
              f"{t['batch']:16.2f}{t['setup']:10.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
