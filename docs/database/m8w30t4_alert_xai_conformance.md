# M8W30T4 — Alert and XAI Write-Path Conformance

_Owner:_ Beyza · _Milestone:_ M8 · _Task:_ M8W30T4  
_Executed:_ 2026-12-07 via `docker exec dataforge-timescaledb psql`; Cases 1, 3, 4, 7, 8 re-run 2026-12-09, Case 2 and the row counts 2026-12-14 after review  
_Method:_ INSERT inside BEGIN … ROLLBACK — no rows remain after each case.  
_Reference:_ Design note Section 4 (schema), Section 7 (RADAR worked example), api_contracts_final.md Sections 7–10.

---

## Schema (live, verified 2026-12-07)

### anomaly_alerts

```
       Column        |           Type           | Nullable |           Default
---------------------+--------------------------+----------+-----------------------------
 time                | timestamp with time zone | not null |
 fused_event_id      | uuid                     | not null |
 source_type         | character varying(20)    | not null |
 anomaly_label       | bigint                   | not null |
 risk_score          | real                     | not null |
 confidence          | real                     | not null |
 model_version       | character varying(20)    | not null |
 status              | character varying(20)    | not null | 'active'::character varying
 status_updated_at   | timestamp with time zone |          |
 explanation_summary | text                     |          |
```

Indexes: `pk_anomaly_alerts` PRIMARY KEY (time, fused_event_id), `idx_alerts_fused_risk` (fused_event_id, risk_score DESC)  
Check constraints: `chk_alerts_anomaly_label` (= 1), `chk_alerts_confidence` (0.0–1.0), `chk_alerts_risk_score` (0.0–1.0), `chk_alerts_status` (active/reviewed/closed)

### xai_explanations

```
      Column      |           Type           | Nullable | Default
------------------+--------------------------+----------+---------
 time             | timestamp with time zone | not null |
 fused_event_id   | uuid                     | not null |
 explanation_text | text                     | not null |
 shap_values      | jsonb                    | not null |
 top_features     | jsonb                    | not null |
 model_version    | character varying(20)    | not null |
 generated_at     | timestamp with time zone | not null | now()
```

Indexes: `pk_xai_explanations` PRIMARY KEY (time, fused_event_id), `idx_xai_fused` (fused_event_id)  
Check constraints: `chk_xai_shap_values_array` (jsonb_typeof = 'array'), `chk_xai_top_features` (array length 1–3)

---

## Case 1 — RADAR Worked Example (accepted)

Design note Section 7 worked example: RADAR `velocity_spike`, five features, two push toward the alarm.

```sql
BEGIN;

INSERT INTO anomaly_alerts (time, fused_event_id, source_type, anomaly_label, risk_score, confidence, status, model_version)
VALUES ('2026-12-01 10:00:00+00', 'f35f7db0-0000-0000-0000-000000000001', 'RADAR', 1, 1.0, 1.0, 'active', 'combined-m7w28t1-v2');

INSERT INTO xai_explanations (time, fused_event_id, explanation_text, shap_values, top_features, model_version)
VALUES ('2026-12-01 10:00:00+00', 'f35f7db0-0000-0000-0000-000000000001',
  'RADAR alarm: velocity_ms is far above normal (1400.68 m/s; typical 100.25 m/s). Also contributing: bearing_deg.',
  '[{"feature":"velocity_ms","shap_value":3.0813,"direction":"positive"},{"feature":"bearing_deg","shap_value":0.9006,"direction":"positive"},{"feature":"signal_strength_db","shap_value":-0.1637,"direction":"negative"},{"feature":"range_m","shap_value":-0.1682,"direction":"negative"},{"feature":"elevation_deg","shap_value":-0.2504,"direction":"negative"}]',
  '["velocity_ms","bearing_deg"]', 'combined-m7w28t1-v2');

SELECT anomaly_label, risk_score, confidence, status, source_type, model_version FROM anomaly_alerts WHERE fused_event_id = 'f35f7db0-0000-0000-0000-000000000001';

SELECT jsonb_array_length(shap_values) AS shap_count, jsonb_array_length(top_features) AS top_count, model_version FROM xai_explanations WHERE fused_event_id = 'f35f7db0-0000-0000-0000-000000000001';

ROLLBACK;
```

Output:

```
BEGIN
INSERT 0 1
INSERT 0 1
 anomaly_label | risk_score | confidence | status | source_type |    model_version
---------------+------------+------------+--------+-------------+---------------------
             1 |          1 |          1 | active | RADAR       | combined-m7w28t1-v2
(1 row)

 shap_count | top_count |    model_version
------------+-----------+---------------------
          5 |         2 | combined-m7w28t1-v2
(1 row)

ROLLBACK
```

**Result: PASS** — all fields stored correctly; shap_count=5, top_count=2; ROLLBACK left no rows.

---

## Case 2 — TELEMETRY Rule Alarm (accepted)

Design note Section 5.2: a `rule:sequence_gap` alarm has shap_values=[] and top_features=["sequence_number"]. The risk is 1.0, as the model assigns to rule alarms.

```sql
BEGIN;

INSERT INTO anomaly_alerts (time, fused_event_id, source_type, anomaly_label, risk_score, confidence, status, model_version)
VALUES ('2026-12-01 10:01:00+00', 'f35f7db0-0000-0000-0000-000000000002', 'TELEMETRY', 1, 1.0, 1.0, 'active', 'combined-m7w28t1-v2');

INSERT INTO xai_explanations (time, fused_event_id, explanation_text, shap_values, top_features, model_version)
VALUES ('2026-12-01 10:01:00+00', 'f35f7db0-0000-0000-0000-000000000002',
  'TELEMETRY alarm: sequence_gap. 3 readings missing from SENSOR-UNIT-01 between sequence numbers 41 and 45.',
  '[]', '["sequence_number"]', 'combined-m7w28t1-v2');

SELECT jsonb_array_length(shap_values) AS shap_count, jsonb_array_length(top_features) AS top_count FROM xai_explanations WHERE fused_event_id = 'f35f7db0-0000-0000-0000-000000000002';

ROLLBACK;
```

Output:

```
BEGIN
INSERT 0 1
INSERT 0 1
 shap_count | top_count
------------+-----------
          0 |         1
(1 row)

ROLLBACK
```

**Result: PASS** — shap_values=[] accepted (jsonb_typeof='array' satisfied by empty array); top_features holds one entry; ROLLBACK left no rows.

---

## Case 3 — Non-Alarm Rejected (anomaly_label=0)

anomaly_label=0 must violate chk_alerts_anomaly_label (which requires =1).

```sql
BEGIN;

INSERT INTO anomaly_alerts (time, fused_event_id, source_type, anomaly_label, risk_score, confidence, status, model_version)
VALUES ('2026-12-01 10:02:00+00', 'f35f7db0-0000-0000-0000-000000000003', 'RADAR', 0, 0.45, 0.70, 'active', 'combined-m7w28t1-v2');

ROLLBACK;
```

Output:

```
BEGIN
ERROR:  new row for relation "_hyper_5_48_chunk" violates check constraint "chk_alerts_anomaly_label"
DETAIL:  Failing row contains (2026-12-01 10:02:00+00, f35f7db0-0000-0000-0000-000000000003, RADAR, 0, 0.45, 0.7, combined-m7w28t1-v2, active, null, null).
ROLLBACK
```

**Result: PASS** — anomaly_label=0 correctly rejected by constraint. TimescaleDB reports the chunk (`_hyper_5_48_chunk`) of the hypertable, not `anomaly_alerts`.

---

## Case 4 — top_features Out of Range (rejected)

top_features with 0 entries and with 4 entries both violate chk_xai_top_features (length 1–3).

### 4a — 0 entries

```sql
BEGIN;

INSERT INTO xai_explanations (time, fused_event_id, explanation_text, shap_values, top_features, model_version)
VALUES ('2026-12-01 10:03:00+00', 'f35f7db0-0000-0000-0000-000000000004', 'Test.', '[]', '[]', 'combined-m7w28t1-v2');

ROLLBACK;
```

Output:

```
BEGIN
ERROR:  new row for relation "_hyper_10_41_chunk" violates check constraint "chk_xai_top_features"
DETAIL:  Failing row contains (2026-12-01 10:03:00+00, f35f7db0-0000-0000-0000-000000000004, Test., [], [], combined-m7w28t1-v2, 2026-12-09 10:08:49.937593+00).
ROLLBACK
```

### 4b — 4 entries

```sql
BEGIN;

INSERT INTO xai_explanations (time, fused_event_id, explanation_text, shap_values, top_features, model_version)
VALUES ('2026-12-01 10:03:00+00', 'f35f7db0-0000-0000-0000-000000000004', 'Test.', '[]', '["a","b","c","d"]', 'combined-m7w28t1-v2');

ROLLBACK;
```

Output:

```
BEGIN
ERROR:  new row for relation "_hyper_10_42_chunk" violates check constraint "chk_xai_top_features"
DETAIL:  Failing row contains (2026-12-01 10:03:00+00, f35f7db0-0000-0000-0000-000000000004, Test., [], ["a", "b", "c", "d"], combined-m7w28t1-v2, 2026-12-09 10:08:51.840006+00).
ROLLBACK
```

**Result: PASS** — both 0 and 4 entries rejected by constraint.

---

## Case 5 — model_version Too Long (rejected)

model_version is varchar(20); a 21-character value must be rejected.

```sql
BEGIN;

INSERT INTO anomaly_alerts (time, fused_event_id, source_type, anomaly_label, risk_score, confidence, status, model_version)
VALUES ('2026-12-01 10:04:00+00', 'f35f7db0-0000-0000-0000-000000000005', 'RADAR', 1, 0.80, 0.85, 'active', 'combined-m7w28t1-v2-x');

ROLLBACK;
```

Output:

```
BEGIN
ERROR:  value too long for type character varying(20)
ROLLBACK
```

**Result: PASS** — 21-character model_version correctly rejected.

---

## Case 6 — ON CONFLICT DO NOTHING (replay-safe)

Inserting the same (time, fused_event_id) twice must silently ignore the second insert.

```sql
BEGIN;

INSERT INTO anomaly_alerts (time, fused_event_id, source_type, anomaly_label, risk_score, confidence, status, model_version)
VALUES ('2026-12-01 10:05:00+00', 'f35f7db0-0000-0000-0000-000000000006', 'LIDAR', 1, 0.75, 0.80, 'active', 'combined-m7w28t1-v2');

INSERT INTO anomaly_alerts (time, fused_event_id, source_type, anomaly_label, risk_score, confidence, status, model_version)
VALUES ('2026-12-01 10:05:00+00', 'f35f7db0-0000-0000-0000-000000000006', 'LIDAR', 1, 0.75, 0.80, 'active', 'combined-m7w28t1-v2')
ON CONFLICT DO NOTHING;

SELECT COUNT(*) FROM anomaly_alerts WHERE fused_event_id = 'f35f7db0-0000-0000-0000-000000000006';

ROLLBACK;
```

Output:

```
BEGIN
INSERT 0 1
INSERT 0 0
 count
-------
     1
(1 row)

ROLLBACK
```

**Result: PASS** — second insert silently ignored; COUNT=1 confirms no duplicate. T2's replay path is safe.

---

## Case 7 — Endpoint 10 Join Returns One Row

A join of anomaly_alerts and xai_explanations on (time, fused_event_id) returns exactly one row per alarm.

```sql
BEGIN;

INSERT INTO anomaly_alerts (time, fused_event_id, source_type, anomaly_label, risk_score, confidence, status, model_version)
VALUES ('2026-12-01 10:06:00+00', 'f35f7db0-0000-0000-0000-000000000007', 'RADAR', 1, 0.83, 0.90, 'active', 'combined-m7w28t1-v2');

INSERT INTO xai_explanations (time, fused_event_id, explanation_text, shap_values, top_features, model_version)
VALUES ('2026-12-01 10:06:00+00', 'f35f7db0-0000-0000-0000-000000000007',
  'RADAR alarm: velocity_ms is far above normal.',
  '[{"feature":"velocity_ms","shap_value":0.39,"direction":"positive"}]', '["velocity_ms"]', 'combined-m7w28t1-v2');

SELECT a.fused_event_id, a.risk_score, x.explanation_text, x.top_features FROM anomaly_alerts a JOIN xai_explanations x USING (time, fused_event_id) WHERE a.fused_event_id = 'f35f7db0-0000-0000-0000-000000000007';

ROLLBACK;
```

Output:

```
BEGIN
INSERT 0 1
INSERT 0 1
            fused_event_id            | risk_score |               explanation_text                |  top_features
--------------------------------------+------------+-----------------------------------------------+-----------------
 f35f7db0-0000-0000-0000-000000000007 |       0.83 | RADAR alarm: velocity_ms is far above normal. | ["velocity_ms"]
(1 row)

ROLLBACK
```

**Result: PASS** — join returns exactly one row per alarm pair.

---

## Case 8 — EXPLAIN Shows idx_xai_fused Used

A lookup by fused_event_id alone on xai_explanations must use idx_xai_fused. The row is inserted inside the transaction so the planner has a row to plan for.

```sql
BEGIN;

INSERT INTO xai_explanations (time, fused_event_id, explanation_text, shap_values, top_features, model_version)
VALUES ('2026-12-01 10:06:00+00', 'f35f7db0-0000-0000-0000-000000000007', 'x', '[]', '["velocity_ms"]', 'combined-m7w28t1-v2');

EXPLAIN SELECT * FROM xai_explanations WHERE fused_event_id = 'f35f7db0-0000-0000-0000-000000000007';

ROLLBACK;
```

Output:

```
BEGIN
INSERT 0 1
                                          QUERY PLAN
-----------------------------------------------------------------------------------------------
 Bitmap Heap Scan on _hyper_10_45_chunk  (cost=1.26..3.40 rows=2 width=186)
   Recheck Cond: (fused_event_id = 'f35f7db0-0000-0000-0000-000000000007'::uuid)
   ->  Bitmap Index Scan on _hyper_10_45_chunk_idx_xai_fused  (cost=0.00..1.26 rows=2 width=0)
         Index Cond: (fused_event_id = 'f35f7db0-0000-0000-0000-000000000007'::uuid)
(4 rows)

ROLLBACK
```

**Result: PASS** — idx_xai_fused used. TimescaleDB creates the index on each chunk and names it with the chunk prefix (`_hyper_10_45_chunk_idx_xai_fused`).

---

## No Rows Remain

```sql
SELECT COUNT(*) AS anomaly_alerts_rows FROM anomaly_alerts;
SELECT COUNT(*) AS xai_explanations_rows FROM xai_explanations;
```

Output:

```
 anomaly_alerts_rows
---------------------
                   0
(1 row)

 xai_explanations_rows
-----------------------
                     0
(1 row)
```

---

## Summary

| Case | Description                                     | Result   |
| ---- | ----------------------------------------------- | -------- |
| 1    | RADAR worked example (accepted)                 | **PASS** |
| 2    | TELEMETRY rule alarm, shap_values=[] (accepted) | **PASS** |
| 3    | anomaly_label=0 (rejected)                      | **PASS** |
| 4    | top_features 0 or 4 entries (rejected)          | **PASS** |
| 5    | model_version > 20 chars (rejected)             | **PASS** |
| 6    | ON CONFLICT DO NOTHING — replay-safe            | **PASS** |
| 7    | Endpoint 10 join returns one row                | **PASS** |
| 8    | EXPLAIN shows idx_xai_fused used                | **PASS** |

All 8 cases PASS. Both tables hold 0 rows afterwards (BEGIN … ROLLBACK method).

---

_Verified 2026-12-07, 2026-12-09 and 2026-12-14 via `docker exec dataforge-timescaledb psql`, never Adminer._
