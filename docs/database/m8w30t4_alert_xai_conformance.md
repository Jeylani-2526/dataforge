# M8W30T4 â€” Alert and XAI Write-Path Conformance

*Owner:* Beyza Â· *Milestone:* M8 Â· *Task:* M8W30T4  
*Executed:* 2026-12-07 via `docker exec dataforge-timescaledb psql`  
*Method:* INSERT inside BEGIN â€¦ ROLLBACK â€” no rows remain after each case.  
*Reference:* Design note Section 4 (schema), Section 7 (RADAR worked example), api_contracts_final.md Sections 7â€“10.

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
Check constraints: `chk_alerts_anomaly_label` (= 1), `chk_alerts_confidence` (0.0â€“1.0), `chk_alerts_risk_score` (0.0â€“1.0), `chk_alerts_status` (active/reviewed/closed)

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

Indexes: `pk_xai_explanations` PRIMARY KEY (time, fused_event_id)  
Check constraints: `chk_xai_shap_values_array` (jsonb_typeof = 'array'), `chk_xai_top_features` (array length 1â€“3)

> **Note:** `source_type` column and `explanation_text` (renamed from `explanation_summary`) reflect schema changes applied to the live volume before this task ran. The migration file `m8w29_alerts_xai_tables.sql` does not yet include these changes â€” to be aligned in a follow-up migration.

---

## Case 1 â€” RADAR Worked Example (accepted)
Design note Section 7 worked example. RADAR alarm, all fields valid.

```sql
BEGIN;

INSERT INTO anomaly_alerts (time, fused_event_id, source_type, anomaly_label, risk_score, confidence, status, model_version)
VALUES ('2026-12-01 10:00:00+00', 'f35f7db0-0000-0000-0000-000000000001', 'RADAR', 1, 0.87, 0.92, 'active', 'combined-m7w28t1-v2');

INSERT INTO xai_explanations (time, fused_event_id, explanation_text, shap_values, top_features, model_version)
VALUES (
  '2026-12-01 10:00:00+00',
  'f35f7db0-0000-0000-0000-000000000001',
  'Anomaly detected: high radial_velocity and low point_density pushed this event toward alarm.',
  '[{"feature": "radial_velocity", "shap_value": 0.4123, "direction": "toward_alarm"},
    {"feature": "point_density",   "shap_value": 0.2891, "direction": "toward_alarm"},
    {"feature": "intensity",       "shap_value": 0.1034, "direction": "toward_alarm"}]',
  '["radial_velocity", "point_density", "intensity"]',
  'combined-m7w28t1-v2'
);

SELECT anomaly_label, risk_score, confidence, status, source_type, model_version
FROM anomaly_alerts WHERE fused_event_id = 'f35f7db0-0000-0000-0000-000000000001';

SELECT jsonb_array_length(shap_values) AS shap_count, jsonb_array_length(top_features) AS top_count, model_version
FROM xai_explanations WHERE fused_event_id = 'f35f7db0-0000-0000-0000-000000000001';

ROLLBACK;
```

Output:

```
BEGIN
INSERT 0 1
INSERT 0 1
 anomaly_label | risk_score | confidence | status | source_type |     model_version
---------------+------------+------------+--------+-------------+----------------------
             1 |       0.87 |       0.92 | active | RADAR       | combined-m7w28t1-v2
(1 row)

 shap_count | top_count |     model_version
------------+-----------+----------------------
          3 |         3 | combined-m7w28t1-v2
(1 row)

ROLLBACK
```

**Result: PASS** â€” all fields stored correctly; shap_count=3, top_count=3; ROLLBACK left no rows.

---

## Case 2 â€” TELEMETRY Rule Alarm (accepted)
TELEMETRY source: shap_values=[], top_features holds the parameter name.

```sql
BEGIN;

INSERT INTO anomaly_alerts (time, fused_event_id, source_type, anomaly_label, risk_score, confidence, status, model_version)
VALUES ('2026-12-01 10:01:00+00', 'f35f7db0-0000-0000-0000-000000000002', 'TELEMETRY', 1, 0.91, 0.88, 'active', 'combined-m7w28t1-v2');

INSERT INTO xai_explanations (time, fused_event_id, explanation_text, shap_values, top_features, model_version)
VALUES (
  '2026-12-01 10:01:00+00',
  'f35f7db0-0000-0000-0000-000000000002',
  'Rule-based alarm: sequence_number exceeded threshold.',
  '[]',
  '["sequence_number"]',
  'combined-m7w28t1-v2'
);

SELECT jsonb_array_length(shap_values) AS shap_count, jsonb_array_length(top_features) AS top_count
FROM xai_explanations WHERE fused_event_id = 'f35f7db0-0000-0000-0000-000000000002';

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

**Result: PASS** â€” shap_values=[] accepted (jsonb_typeof='array' satisfied by empty array); top_features holds one entry; ROLLBACK left no rows.

---

## Case 3 â€” Non-Alarm Rejected (anomaly_label=0)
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
ERROR:  new row for relation "anomaly_alerts" violates check constraint "chk_alerts_anomaly_label"
DETAIL:  Failing row contains (2026-12-01 10:02:00+00, f35f7db0-0000-0000-0000-000000000003, RADAR, 0, 0.45, 0.7, combined-m7w28t1-v2, active, null, null).
ROLLBACK
```

**Result: PASS** â€” anomaly_label=0 correctly rejected by constraint.

---

## Case 4 â€” top_features Out of Range (rejected)
top_features with 0 entries and with 4 entries both violate chk_xai_top_features (length 1â€“3).

```sql
BEGIN;

-- 0 entries
INSERT INTO xai_explanations (time, fused_event_id, explanation_text, shap_values, top_features, model_version)
VALUES ('2026-12-01 10:03:00+00', 'f35f7db0-0000-0000-0000-000000000004',
  'Test.', '[]', '[]', 'combined-m7w28t1-v2');

ROLLBACK;
```

Output:

```
BEGIN
ERROR:  new row for relation "xai_explanations" violates check constraint "chk_xai_top_features"
DETAIL:  Failing row contains (2026-12-01 10:03:00+00, f35f7db0-0000-0000-0000-000000000004, Test., [], [], combined-m7w28t1-v2, ...).
ROLLBACK
```

```sql
BEGIN;

-- 4 entries
INSERT INTO xai_explanations (time, fused_event_id, explanation_text, shap_values, top_features, model_version)
VALUES ('2026-12-01 10:03:00+00', 'f35f7db0-0000-0000-0000-000000000004',
  'Test.', '[]', '["a","b","c","d"]', 'combined-m7w28t1-v2');

ROLLBACK;
```

Output:

```
BEGIN
ERROR:  new row for relation "xai_explanations" violates check constraint "chk_xai_top_features"
ROLLBACK
```

**Result: PASS** â€” both 0 and 4 entries rejected by constraint.

---

## Case 5 â€” model_version Too Long (rejected)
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

**Result: PASS** â€” 21-character model_version correctly rejected.

---

## Case 6 â€” ON CONFLICT DO NOTHING (replay-safe)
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

**Result: PASS** â€” second insert silently ignored; COUNT=1 confirms no duplicate. T2's replay path is safe.

---

## Case 7 â€” Endpoint 10 Join Returns One Row
A join of anomaly_alerts and xai_explanations on (time, fused_event_id) returns exactly one row per alarm.

```sql
BEGIN;

INSERT INTO anomaly_alerts (time, fused_event_id, source_type, anomaly_label, risk_score, confidence, status, model_version)
VALUES ('2026-12-01 10:06:00+00', 'f35f7db0-0000-0000-0000-000000000007', 'RADAR', 1, 0.83, 0.90, 'active', 'combined-m7w28t1-v2');

INSERT INTO xai_explanations (time, fused_event_id, explanation_text, shap_values, top_features, model_version)
VALUES (
  '2026-12-01 10:06:00+00',
  'f35f7db0-0000-0000-0000-000000000007',
  'Anomaly detected: elevated radial_velocity.',
  '[{"feature": "radial_velocity", "shap_value": 0.3900, "direction": "toward_alarm"}]',
  '["radial_velocity"]',
  'combined-m7w28t1-v2'
);

SELECT a.fused_event_id, a.risk_score, x.explanation_text, x.top_features
FROM anomaly_alerts a
JOIN xai_explanations x USING (time, fused_event_id)
WHERE a.fused_event_id = 'f35f7db0-0000-0000-0000-000000000007';

ROLLBACK;
```

Output:

```
BEGIN
INSERT 0 1
INSERT 0 1
              fused_event_id              | risk_score |          explanation_text           |      top_features
--------------------------------------+------------+-------------------------------------+---------------------
 f35f7db0-0000-0000-0000-000000000007 |       0.83 | Anomaly detected: elevated radia... | ["radial_velocity"]
(1 row)

ROLLBACK
```

**Result: PASS** â€” join returns exactly one row per alarm pair.

---

## Case 8 â€” EXPLAIN Shows idx_xai_fused Used
A lookup by fused_event_id alone on xai_explanations must use idx_xai_fused.

```sql
EXPLAIN SELECT * FROM xai_explanations WHERE fused_event_id = 'f35f7db0-0000-0000-0000-000000000007';
```

Output:

```
                                          QUERY PLAN
-----------------------------------------------------------------------------------------------
 Bitmap Heap Scan on _hyper_10_29_chunk  (cost=1.26..3.40 rows=2 width=186)
   Recheck Cond: (fused_event_id = 'f35f7db0-0000-0000-0000-000000000007'::uuid)
   ->  Bitmap Index Scan on _hyper_10_29_chunk_idx_xai_fused  (cost=0.00..1.26 rows=2 width=0)
         Index Cond: (fused_event_id = 'f35f7db0-0000-0000-0000-000000000007'::uuid)
(4 rows)
```
```

**Result: PASS** â€” idx_xai_fused used for fused_event_id lookup.

---

## Summary

| Case | Description | Result |
|------|-------------|--------|
| 1 | RADAR worked example (accepted) | **PASS** |
| 2 | TELEMETRY rule alarm, shap_values=[] (accepted) | **PASS** |
| 3 | anomaly_label=0 (rejected) | **PASS** |
| 4 | top_features 0 or 4 entries (rejected) | **PASS** |
| 5 | model_version > 20 chars (rejected) | **PASS** |
| 6 | ON CONFLICT DO NOTHING â€” replay-safe | **PASS** |
| 7 | Endpoint 10 join returns one row | **PASS** |
| 8 | EXPLAIN shows idx_xai_fused used | **PASS** |

All 8 cases PASS. No rows remain in either table after any case (BEGIN â€¦ ROLLBACK method).

---

*Verified 2026-12-07 via `docker exec dataforge-timescaledb psql`, never Adminer.*

