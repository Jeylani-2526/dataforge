# M8W30T4 — Alert and XAI Write-Path Conformance

*Owner:* Beyza · *Milestone:* M8 · *Task:* M8W30T4  
*Executed:* 2026-12-07 via `docker exec dataforge-timescaledb psql`  
*Method:* INSERT inside BEGIN … ROLLBACK — no rows remain after each case.  
*Reference:* Design note Section 4 (schema), Section 7 (RADAR worked example), api_contracts_final.md Sections 7–10.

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

Indexes: `pk_xai_explanations` PRIMARY KEY (time, fused_event_id)  
Check constraints: `chk_xai_shap_values_array` (jsonb_typeof = 'array'), `chk_xai_top_features` (array length 1–3)

> **Note:** `source_type` column and `explanation_text` (renamed from `explanation_summary`) reflect schema changes applied to the live volume before this task ran. The migration file `m8w29_alerts_xai_tables.sql` does not yet include these changes — to be aligned in a follow-up migration.

---

## Case 1 — RADAR Worked Example (accepted)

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
 anomaly_label | risk_score | co