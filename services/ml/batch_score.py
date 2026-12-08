"""M7W28T3 / M8W31T6 — batch scoring of fused rows with model v2, and the explanation backfill.

    python services/ml/batch_score.py --since 2026-11-12T07:06:00Z [--dry-run]
    python services/ml/batch_score.py --since 2026-11-12T07:06:00Z --explain [--dry-run]

Without --explain: writes anomaly_label, risk_score, confidence to fused_events.
With --explain: changes no score. Writes one anomaly_alerts and one xai_explanations row for
each alarm already scored. Stored rows are never overwritten, so a second run adds nothing.
Rows with no staging row cannot be assembled and are skipped. Live wiring is M9.
"""

import argparse
import os
import sys
from datetime import datetime, timezone

import numpy as np

import feature_assembly as fa
import model_v2 as v2

DSN = os.environ.get("TIMESCALE_DSN",
                     "postgresql://dataforge:dataforge_dev@localhost:5433/dataforge")

# Telemetry rules compare a record with the device's previous record, so they run over the
# full stream in staging, not over fused rows only (fusion keeps a subset -> false gaps).
# Ordered by time: producer restarts reset sequence_number, which then reads as no gap.
TELEMETRY_STREAM_SQL = """
SELECT event_id::text AS event_id, device_id, sequence_number, timestamp_ms
FROM raw_sensor_events_staging
WHERE sensor_type = 'TELEMETRY' AND timestamp_ms BETWEEN %(lo)s AND %(hi)s
ORDER BY timestamp_ms, sequence_number
"""
RULE_LOOKBACK_MS = 60_000   # so the first fused record in the window has its predecessor

UPDATE_SQL = """
UPDATE fused_events AS f
SET anomaly_label = v.label, risk_score = v.risk, confidence = v.conf
FROM (VALUES %s) AS v(fused_event_id, timestamp_ms, label, risk, conf)
WHERE f.fused_event_id = v.fused_event_id::uuid AND f.timestamp_ms = v.timestamp_ms
"""

CHECK_SQL = {
    "fused rows in window": "SELECT COUNT(*) FROM fused_events WHERE timestamp_ms >= %(s)s",
    "scored rows in window":
        "SELECT COUNT(*) FROM fused_events WHERE timestamp_ms >= %(s)s "
        "AND anomaly_label IS NOT NULL",
    "anomaly_label = 1": "SELECT COUNT(*) FROM fused_events WHERE timestamp_ms >= %(s)s "
                         "AND anomaly_label = 1",
}
# The stored score is REAL, the new one is double: equal means equal at REAL precision.
SCORE_TOLERANCE = 1e-6
ALERTS_MIGRATION = "infrastructure/scripts/migrations/m8w29_alerts_xai_tables.sql"
STORED_ALARMS_SQL = """
SELECT fused_event_id::text, risk_score, confidence
FROM fused_events WHERE timestamp_ms >= %(s)s AND anomaly_label = 1
"""
ALARMS = "FROM fused_events f WHERE f.timestamp_ms >= %(s)s AND f.anomaly_label = 1"
EXPLAIN_CHECK_SQL = {
    "alarms in window": f"SELECT COUNT(*) {ALARMS}",
    "alerts for them": "SELECT COUNT(*) FROM anomaly_alerts WHERE fused_event_id IN "
                       f"(SELECT f.fused_event_id {ALARMS})",
    "explanations for them": "SELECT COUNT(*) FROM xai_explanations WHERE fused_event_id IN "
                             f"(SELECT f.fused_event_id {ALARMS})",
    "all rows in anomaly_alerts": "SELECT COUNT(*) FROM anomaly_alerts",
    "all rows in alerts_daily": "SELECT COALESCE(SUM(anomaly_count), 0) FROM alerts_daily",
}
SUMMARY_SQL = """
SELECT sensor_type, COUNT(*) AS buckets, ROUND(AVG(anomaly_rate)::numeric, 4) AS avg_rate,
       COUNT(anomaly_rate) AS buckets_with_rate
FROM summary_5min WHERE bucket >= %(s)s GROUP BY sensor_type ORDER BY 1
"""


def telemetry_rule_flags(stream_rows):
    """Staging telemetry rows in time order -> {event_id: rule name or ''}."""
    flags = fa.sequence_flags(stream_rows)
    return {r["event_id"]: (f or "") for r, f in zip(stream_rows, flags)}


def score_groups(rows, rule_by_event, value_stats, scorers):
    """Fused rows joined to staging -> ([(stream, rows, X, scores)], {why skipped: count})."""
    groups, skipped = {}, {}
    for row in rows:
        stream, feats, why = fa.assemble_scoring_row(row, value_stats)
        if feats is None:
            skipped[why] = skipped.get(why, 0) + 1
            continue
        g = groups.setdefault(stream, {"X": [], "rows": [], "rule": []})
        g["X"].append(feats)
        g["rows"].append(row)
        g["rule"].append(rule_by_event.get(str(row["staging_event_id"]), ""))

    out = []
    for stream, g in sorted(groups.items()):
        X = np.array(g["X"], dtype=float)
        rule = np.array(g["rule"]) if stream == "telemetry" else None
        out.append((stream, g["rows"], X, scorers[stream].score(X, rule)))
    return out, skipped


def score_rows(rows, rule_by_event, value_stats, scorers):
    """Fused rows joined to staging -> (updates, summary). Unassembled rows are skipped."""
    groups, skipped = score_groups(rows, rule_by_event, value_stats, scorers)
    updates, summary = [], {"skipped": skipped, "streams": {}}
    for stream, group_rows, _, out in groups:
        keys = [(str(r["fused_event_id"]), int(r["fused_timestamp_ms"])) for r in group_rows]
        sources = {}
        for w in out["reason"]:
            for part in filter(None, w.split("+")):
                key = part.split(":")[0]
                sources[key] = sources.get(key, 0) + 1
        ts = [k[1] for k in keys]
        summary["streams"][stream] = {
            "scored": len(keys), "flagged": int(out["anomaly_label"].sum()),
            "sources": sources, "first_ms": min(ts), "last_ms": max(ts),
        }
        for (fid, t), lab, risk, conf in zip(keys, out["anomaly_label"],
                                             out["risk_score"], out["confidence"]):
            updates.append((fid, t, int(lab), float(risk), float(conf)))
    return updates, summary


def explain_alarms(rows, stored, telemetry_stream, value_stats, scorers):
    """Alarms already scored -> (pairs, summary). stored: {fused_event_id: (risk, confidence)}.

    The reason for an alarm is not stored, so each one is scored again. An alarm whose new score
    differs from the stored one gets no explanation: it would explain a different score.
    """
    import xai

    previous = dict(zip((r["event_id"] for r in telemetry_stream),
                        xai.previous_readings(telemetry_stream)))
    alarms = [dict(r, previous=previous.get(str(r["staging_event_id"])))
              for r in rows if str(r["fused_event_id"]) in stored]
    groups, skipped = score_groups(alarms, telemetry_rule_flags(telemetry_stream), value_stats,
                                   scorers)
    pairs, summary = [], {"alarms": len(stored), "skipped": skipped, "differ": [], "streams": {}}
    for stream, group_rows, X, out in groups:
        same = np.zeros(len(group_rows), dtype=bool)
        for i, row in enumerate(group_rows):
            fid = str(row["fused_event_id"])
            new = (float(out["risk_score"][i]), float(out["confidence"][i]))
            same[i] = (out["anomaly_label"][i] == 1
                       and max(abs(a - b) for a, b in zip(new, stored[fid])) <= SCORE_TOLERANCE)
            if not same[i]:
                summary["differ"].append((fid, stream, stored[fid][0], new[0]))
        out = dict(out, anomaly_label=np.where(same, 1, 0))
        found = xai.Explainer(scorers[stream]).explain(group_rows, X, out)
        for alert, _ in found:      # the alert carries the score exactly as fused_events has it
            alert["risk_score"], alert["confidence"] = stored[alert["fused_event_id"]]
        pairs += found
        summary["streams"][stream] = len(found)
    return pairs, summary


def fetch_telemetry_stream(conn, rows):
    from psycopg2.extras import RealDictCursor

    tel = [int(r["timestamp_ms"]) for r in rows
           if (r["sensor_type"] or "").upper() == "TELEMETRY" and r.get("timestamp_ms")]
    if not tel:
        return []
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(TELEMETRY_STREAM_SQL, {"lo": min(tel) - RULE_LOOKBACK_MS, "hi": max(tel)})
        return cur.fetchall()


def write_scores(conn, updates):
    from psycopg2.extras import execute_values

    with conn.cursor() as cur:
        execute_values(cur, UPDATE_SQL, updates, template="(%s, %s, %s, %s, %s)",
                       page_size=1000)
    conn.commit()


def fetch_stored_alarms(conn, since_ms):
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('anomaly_alerts'), to_regclass('xai_explanations')")
        if None in cur.fetchone():
            raise SystemExit(f"anomaly_alerts / xai_explanations not found: run {ALERTS_MIGRATION}")
        cur.execute(STORED_ALARMS_SQL, {"s": since_ms})
        return {fid: (risk, conf) for fid, risk, conf in cur.fetchall()}


def write_explanations(conn, pairs):
    """Both tables in one transaction -> rows added to each. Existing rows are left alone."""
    from psycopg2.extras import Json, execute_values

    added = []
    with conn.cursor() as cur:
        for table, rows in zip(("anomaly_alerts", "xai_explanations"), zip(*pairs)):
            cols = list(rows[0])
            values = [[Json(r[c]) if isinstance(r[c], list) else r[c] for c in cols] for r in rows]
            sql = (f"INSERT INTO {table} ({', '.join(cols)}) VALUES %s "
                   "ON CONFLICT (time, fused_event_id) DO NOTHING RETURNING 1")
            added.append(len(execute_values(cur, sql, values, fetch=True)))
    conn.commit()
    return added


def refresh_and_check_alerts(dsn, since_ms):
    import psycopg2

    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            # The policy looks back 3 days only, so older alerts never reach alerts_daily.
            cur.execute("CALL refresh_continuous_aggregate('alerts_daily', NULL, NULL)")
            print("\nalerts_daily refreshed. Check:")
            for label, sql in EXPLAIN_CHECK_SQL.items():
                cur.execute(sql, {"s": since_ms})
                print(f"  {label:27s} {int(cur.fetchone()[0]):,}")
    finally:
        conn.close()


def report_explanations(pairs, summary, dry_run):
    print(f"{'DRY RUN — nothing written' if dry_run else 'WRITE'}  explanations for "
          f"{v2.MODEL_VERSION} alarms")
    print(f"alarms in window {summary['alarms']:,}   explained {len(pairs):,}   "
          f"score differs {len(summary['differ']):,}   "
          f"skipped {sum(summary['skipped'].values()):,}")
    for stream, n in summary["streams"].items():
        print(f"  {stream:10s} explained {n:5,}")
    for why, n in summary["skipped"].items():
        print(f"  skipped: {why} ({n:,})")
    for fid, stream, old, new in summary["differ"]:
        print(f"  score differs, not written: {fid} {stream} stored {old} now {new:.7f}")
    seen = set()
    for alert, x in pairs:          # one example per sensor
        if alert["source_type"] not in seen:
            seen.add(alert["source_type"])
            print(f"  e.g. {x['explanation_text']}")


def refresh_and_check(dsn, since_ms):
    import psycopg2

    conn = psycopg2.connect(dsn)
    conn.autocommit = True   # CALL refresh_continuous_aggregate cannot run in a transaction
    try:
        with conn.cursor() as cur:
            cur.execute("CALL refresh_continuous_aggregate('summary_5min', NULL, NULL)")
            print("\nsummary_5min refreshed. Check:")
            for label, sql in CHECK_SQL.items():
                cur.execute(sql, {"s": since_ms})
                print(f"  {label:24s} {cur.fetchone()[0]:,}")
            cur.execute(SUMMARY_SQL, {"s": since_ms})
            print("  summary_5min  sensor_type  buckets  avg anomaly_rate  buckets with a rate")
            for st, n, rate, with_rate in cur.fetchall():
                print(f"                {st:11s}  {n:7d}  {rate}  {with_rate:7d}")
    finally:
        conn.close()


def report(summary, n_rows, dry_run):
    def utc(ms):
        return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    total = sum(s["scored"] for s in summary["streams"].values())
    print(f"{'DRY RUN — nothing written' if dry_run else 'WRITE'}  "
          f"model {v2.MODEL_VERSION}  alarm line {v2.ALARM_LINE}")
    print(f"fused rows in window {n_rows:,}   scored {total:,}   "
          f"skipped {sum(summary['skipped'].values()):,}")
    for why, n in summary["skipped"].items():
        print(f"  skipped: {why} ({n:,})")
    for stream, s in summary["streams"].items():
        print(f"  {stream:10s} scored {s['scored']:6,}  flagged {s['flagged']:5,} "
              f"({s['flagged'] / s['scored'] * 100:5.2f}%)  {utc(s['first_ms'])} -> "
              f"{utc(s['last_ms'])} UTC  sources {s['sources']}")


def parse_since(text):
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise SystemExit("--since needs a time zone, e.g. 2026-11-12T07:06:00Z")
    return int(dt.timestamp() * 1000)


def run_explain(conn, since_ms, stats, scorers, dry_run):
    """Exit code 0 only if every alarm in the window could be explained."""
    stored = fetch_stored_alarms(conn, since_ms)
    rows = fa.fetch_scoring_rows(conn, since_ms)
    pairs, summary = explain_alarms(rows, stored, fetch_telemetry_stream(conn, rows), stats,
                                    scorers)
    report_explanations(pairs, summary, dry_run)
    if pairs and not dry_run:
        alerts, explanations = write_explanations(conn, pairs)
        print(f"\nadded {alerts:,} alerts and {explanations:,} explanations")
        refresh_and_check_alerts(DSN, since_ms)
    return 0 if len(pairs) == len(stored) else 1


def main():
    import psycopg2

    ap = argparse.ArgumentParser(description="Batch scoring and explanations with model v2")
    ap.add_argument("--since", required=True, help="fused rows from this UTC time on")
    ap.add_argument("--explain", action="store_true",
                    help="write alerts and explanations for alarms already scored")
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    args = ap.parse_args()
    since_ms = parse_since(args.since)

    stats = fa.load_value_stats()
    scorers = {s: v2.V2Scorer(s) for s in fa.STREAMS}
    with psycopg2.connect(DSN) as conn:
        if args.explain:
            return run_explain(conn, since_ms, stats, scorers, args.dry_run)
        rows = fa.fetch_scoring_rows(conn, since_ms)
        flags = telemetry_rule_flags(fetch_telemetry_stream(conn, rows))
        updates, summary = score_rows(rows, flags, stats, scorers)
        report(summary, len(rows), args.dry_run)
        if args.dry_run or not updates:
            return 0
        write_scores(conn, updates)
    print(f"\nwrote {len(updates):,} rows")
    refresh_and_check(DSN, since_ms)
    return 0


if __name__ == "__main__":
    sys.exit(main())
