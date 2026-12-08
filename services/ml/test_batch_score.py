"""M7W28T3 / M8W31T6 — tests for batch scoring and the explanation backfill (no database)."""

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("sklearn")

sys.path.insert(0, str(Path(__file__).resolve().parent))

import batch_score as bs  # noqa: E402
import feature_assembly as fa  # noqa: E402
import model_v2 as v2  # noqa: E402


def _tel_stream(n, device="UAV-01", start_seq=1, start_ms=0):
    return [{"event_id": f"{device}-{start_seq + i}-{start_ms}", "device_id": device,
             "sequence_number": start_seq + i, "timestamp_ms": start_ms + i * 200}
            for i in range(n)]


def test_rules_on_full_stream_do_not_flag_the_fused_subset():
    stream = _tel_stream(30)
    flags = bs.telemetry_rule_flags(stream)
    fused_ids = [r["event_id"] for r in stream[::3]]       # fusion keeps every third
    assert all(flags[e] == "" for e in fused_ids)
    # The same rule over the fused subset alone would flag almost every row.
    naive = fa.sequence_flags(stream[::3])
    assert sum(f == "sequence_gap" for f in naive) == len(naive) - 1


def test_producer_restart_is_not_a_gap():
    stream = _tel_stream(10) + _tel_stream(10, start_ms=10 * 200)   # counter restarts at 1
    assert set(bs.telemetry_rule_flags(stream).values()) == {""}


def test_missing_record_in_staging_is_flagged():
    stream = _tel_stream(10)
    del stream[5]
    flags = bs.telemetry_rule_flags(stream)
    assert flags[stream[5]["event_id"]] == "sequence_gap"


def test_parse_since_needs_a_time_zone():
    assert bs.parse_since("2026-11-12T07:06:00Z") == 1794467160000
    with pytest.raises(SystemExit):
        bs.parse_since("2026-11-12T07:06:00")


class _FakeScorer:
    def score(self, X, rule=None):
        n = len(X)
        risk = np.linspace(0.0, 1.0, n)
        if rule is not None:
            risk = np.where(rule != "", 1.0, risk)
        label, risk, conf = v2.decide(risk, np.zeros(n))
        return {"anomaly_label": label, "risk_score": risk, "confidence": conf,
                "reason": ["rule:x" if r else "" for r in (rule if rule is not None else [""] * n)]}


def _row(i, sensor_type, staging=True, **feats):
    row = {"fused_event_id": f"f{i}", "fused_timestamp_ms": 1000 + i, "sensor_type": sensor_type,
           "staging_event_id": f"s{i}" if staging else None}
    row.update(feats)
    return row


def test_unassembled_rows_are_skipped_and_updates_are_plain_python():
    radar = dict(range_m=1000.0, bearing_deg=10.0, elevation_deg=5.0, velocity_ms=50.0,
                 signal_strength_db=-50.0)
    rows = [_row(i, "RADAR", **radar) for i in range(4)] + [_row(9, "RADAR", staging=False)]
    updates, summary = bs.score_rows(rows, {}, {}, {"radar": _FakeScorer()})
    assert summary["skipped"] == {"no staging row": 1}
    assert len(updates) == 4 and "f9" not in {u[0] for u in updates}
    for fid, ts, lab, risk, conf in updates:
        assert type(lab) is int and type(risk) is float and type(conf) is float
        assert lab in (0, 1) and 0.0 <= risk <= 1.0 and 0.0 <= conf <= 1.0


def test_telemetry_rule_result_reaches_the_scorer():
    stats = {"temperature": {"mean": 20.0, "std": 5.0}}
    tel = dict(device_id="UAV-01", parameter_name="temperature", value=21.0, sequence_number=1,
               timestamp_ms=0)
    rows = [_row(i, "TELEMETRY", **tel) for i in range(3)]
    updates, _ = bs.score_rows(rows, {"s1": "sequence_gap"}, stats,
                               {"telemetry": _FakeScorer()})
    by_id = {u[0]: u for u in updates}
    assert by_id["f1"][2:4] == (1, 1.0)


# --- M8W31T6: explanation backfill ---

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def scored(tmp_path_factory):
    """6,000 corpus records per stream as fused rows, with their scores stored as REAL."""
    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(ROOT)
        mp.setattr(v2, "ARTIFACTS", tmp_path_factory.mktemp("models"))
        stats, scorers, rows, stream = fa.load_value_stats(), {}, [], []
        for name in ("radar", "telemetry"):
            v2.train_stream(name)
            scorers[name] = v2.V2Scorer(name)
            records = fa.read_corpus(name)[:6000]
            rows += [dict(r, fused_event_id=f"f-{r['event_id']}", staging_event_id=r["event_id"],
                          fused_timestamp_ms=r["timestamp_ms"] + 40) for r in records]
            if name == "telemetry":
                stream = records
        updates, _ = bs.score_rows(rows, bs.telemetry_rule_flags(stream), stats, scorers)
        stored = {fid: (float(np.float32(risk)), float(np.float32(conf)))
                  for fid, _, label, risk, conf in updates if label == 1}
        yield {"rows": rows, "stored": stored, "stream": stream, "stats": stats,
               "scorers": scorers, "doubles": {u[0]: u[3] for u in updates}}


def _explain(s, **changes):
    s = {**s, **changes}
    return bs.explain_alarms(s["rows"], s["stored"], s["stream"], s["stats"], s["scorers"])


def test_every_stored_alarm_gets_one_pair_with_the_stored_score(scored):
    pairs, summary = _explain(scored)
    assert len(pairs) > 300 and summary["differ"] == [] and summary["skipped"] == {}
    assert {a["fused_event_id"] for a, _ in pairs} == set(scored["stored"])
    for alert, x in pairs:
        assert alert["fused_event_id"] == x["fused_event_id"] and alert["time"] == x["time"]
        assert (alert["risk_score"], alert["confidence"]) == scored["stored"][x["fused_event_id"]]
    # Storing as REAL changed some scores slightly. That must not count as a difference.
    assert any(scored["doubles"][f] != risk for f, (risk, _) in scored["stored"].items())


def test_rule_alarm_is_explained_from_the_full_stream(scored):
    texts = [x["explanation_text"] for _, x in _explain(scored)[0]]
    assert any("missing from device" in t for t in texts)
    assert any("did not advance" in t for t in texts)


def test_alarm_with_a_different_score_is_reported_and_not_written(scored):
    fid = next(f for f, (risk, _) in scored["stored"].items() if risk < 1.0)
    risk, conf = scored["stored"][fid]
    pairs, summary = _explain(scored, stored={**scored["stored"], fid: (risk - 1e-4, conf)})
    assert fid not in {a["fused_event_id"] for a, _ in pairs}
    assert len(pairs) == len(scored["stored"]) - 1
    assert [d[0] for d in summary["differ"]] == [fid]


def test_stored_alarm_that_no_longer_alarms_is_not_written(scored):
    normal = next(f"f-{r['event_id']}" for r in scored["stream"]
                  if f"f-{r['event_id']}" not in scored["stored"])
    pairs, summary = _explain(scored, stored={normal: (0.999, 0.8)})
    assert pairs == [] and [d[0] for d in summary["differ"]] == [normal]


def test_alarm_without_a_staging_row_is_skipped_and_counted(scored):
    fid = next(iter(scored["stored"]))
    rows = [dict(r, staging_event_id=None) if r["fused_event_id"] == fid else r
            for r in scored["rows"]]
    pairs, summary = _explain(scored, rows=rows)
    assert summary["skipped"] == {"no staging row": 1}
    assert len(pairs) == len(scored["stored"]) - 1
