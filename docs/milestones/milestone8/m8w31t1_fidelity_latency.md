# M8W31T1 — Explanation Fidelity and Latency

**Owner:** Abdalla
**Milestone:** M8 · Week 31 · Task M8W31T1
**Date:** 9 December 2026
**Code:** `services/ml/xai_fidelity.py`, `services/ml/test_xai_fidelity.py`
**Model:** `combined-m7w28t1-v2`, explanations from `services/ml/xai.py` (M8W31T5, M8W31T2)
**Input for:** M8W32T1 (M8 XAI evaluation report)
**Result:** On the M3 test set, the top feature of every explanation is one the anomaly really
changed, for all nine anomaly types (887 of 887 alarms). This is a strong result for the three
types where a random guess is right only 20–25% of the time, and a weak one where it is right
75–80% of the time. All anomalies are synthetic. One explanation takes about 2 ms.

---

## 1. Method

1. **Data:** the M3 test set, which is never used for training. Every anomaly in it is
   **synthetic**, made by `scripts/generators/anomaly_injection.py`.
2. **Explanations:** model v2 scores the test set, and `xai.py` explains every alarm, exactly as
   the backfill (M8W31T6) does. Only alarms get an explanation, so an anomaly the model missed is
   not counted here. Detection is M7's measure.
3. **Ground truth — the readings each type changes**, read from the generator and mapped onto
   model features (`point_count` → `log_point_count`; a changed centre or farthest point →
   `centroid_range_ratio`):

   | Stream | Type | Changed readings | Changed of all |
   |---|---|---|---|
   | RADAR | `velocity_spike` | velocity | 1 of 5 |
   | RADAR | `sensor_dropout` | signal strength | 1 of 5 |
   | RADAR | `ghost_target` | distance, bearing, elevation, signal strength | 4 of 5 |
   | LIDAR | `point_cloud_dropout` | point count, minimum intensity | 2 of 8 |
   | LIDAR | `ghost_point` | point count, centre x, y, z, farthest point, centre distance | 6 of 8 |
   | LIDAR | `noise_burst` | both intensities, centre x, y, z, centre distance | 6 of 8 |
   | TELEMETRY | `missing_reading` | sequence number | — |
   | TELEMETRY | `timestamp_stall` | timestamp | — |
   | TELEMETRY | `out_of_range_value` | the parameter's value | — |

   **Checked against the data, not only the code.** For every type, each changed reading's values
   are far from normal (KS distance 0.33 or more), and each unchanged one's are not (0.07 or less).
   `xai_fidelity.py` stops if this ever stops being true, and `test_xai_fidelity.py` runs the
   check in CI.
4. **Fidelity:** an alarm counts as correct when the first name in `top_features` is a changed
   reading. For TELEMETRY it must be the rule's field for a rule anomaly, and the parameter for
   `out_of_range_value`.
5. **Chance level:** how often one reading picked at random would be a changed one, i.e. changed
   readings ÷ all readings. TELEMETRY has none: it ranks nothing, and names the detector that
   fired.
6. **Latency:** time for `Explainer.explain()` on **one alarm per call**, as a live writer would
   call it, after 5 warm-up calls; every alarm 3 times. Scoring and the database write are not
   included.

---

## 2. Fidelity — the top feature is one the anomaly changed

| Stream | Type | In test | Explained | Top feature changed | Chance |
|---|---|---|---|---|---|
| RADAR | `velocity_spike` | 94 | 94 | **94 (100%)** | 20% |
| RADAR | `sensor_dropout` | 100 | 100 | **100 (100%)** | 20% |
| LIDAR | `point_cloud_dropout` | 97 | 97 | **97 (100%)** | 25% |
| RADAR | `ghost_target` | 103 | 103 | 103 (100%) | 80% |
| LIDAR | `ghost_point` | 100 | 100 | 100 (100%) | 75% |
| LIDAR | `noise_burst` | 100 | 100 | 100 (100%) | 75% |
| TELEMETRY | `missing_reading` | 93 | 93 | 93 (100%) | — |
| TELEMETRY | `timestamp_stall` | 104 | 101 | 101 (100%) | — |
| TELEMETRY | `out_of_range_value` | 99 | 99 | 99 (100%) | — |
| **Total** | | **890** | **887** | **887 (100%)** | |

**Reading it:**
- **The first three rows are the real test.** Only one or two readings changed, and a guess would
  be right 20–25% of the time. The explanation named the right one every time.
- **The next three prove little.** When 4 of 5 or 6 of 8 readings changed, a guess is already
  right 75–80% of the time, so 100% there is expected.
- **TELEMETRY checks the detector, not a ranking.** The rule anomalies were all named by their
  rule's field, and every out-of-range value by its parameter.
- 3 `timestamp_stall` anomalies raised no alarm, so they have no explanation.

**Which feature came first:**

| Type | Top feature |
|---|---|
| `velocity_spike` | velocity 94 |
| `sensor_dropout` | signal strength 100 |
| `point_cloud_dropout` | point count 97 |
| `ghost_target` | signal strength 70, distance 30, elevation 3 |
| `ghost_point` | centre distance 99, point count 1 |
| `noise_burst` | average intensity 74, minimum intensity 21, centre distance 5 |
| `out_of_range_value` | CPU temperature 41, voltage 33, battery level 25 |

### 2.1 "Also contributing" does not mean "also changed"

The text names up to two more features after the first ("Also contributing: …"). Checked the
same way:

| Type | Also named | Of those, changed |
|---|---|---|
| `velocity_spike` | 128 | **0** |
| `sensor_dropout` | 136 | **0** |
| `point_cloud_dropout` | 182 | 97 (minimum intensity, every time) |
| `ghost_target` | 206 | 206 |
| `ghost_point` | 200 | 200 |
| `noise_burst` | 200 | 199 |

When one reading changed, the other names cannot be changed ones. They are readings the model
also leaned on, usually because the record was a little unusual there anyway. In the worked
example (design note Section 7), a velocity spike also names bearing, which the anomaly did not
touch. **An operator should read "also contributing" as "the model also used", not as "also
faulty".** The text is accurate as written; M8W32T1 states this limit.

---

## 3. False alarms — reported separately

The test set has 256 alarms on **normal** records. Nothing was changed in them, so there is no
right answer to check. What they show:

| Stream | False alarms | Read as borderline | Top feature |
|---|---|---|---|
| RADAR | 91 | 91 (100%) | distance 36, bearing 31, signal strength 21, elevation 3 |
| LIDAR | 78 | 78 (100%) | centre distance 77, point count 1 |
| TELEMETRY | 87 | 87 (100%) | battery level 44, voltage 27, CPU temperature 16 |

- Every false alarm says "no reading is out of range" and "Borderline alarm" (M8W31T2). None of
  the 887 true alarms does.
- 77 of 78 LIDAR false alarms are led by the centre-distance ratio: the generator makes "normal"
  scans whose centre lies beyond their farthest point (design note Section 9).
- Bearing leads 31 RADAR false alarms. The model reads 0° and 360° as opposite ends of a scale
  (design note Section 9).

---

## 4. Latency — time to explain one alarm

Cloud test machine: Linux, x86-64, 2 CPUs, Python 3.11.18, shap 0.51.0, scikit-learn 1.7.2.
Two runs of `xai_fidelity.py`:

| Stream | Alarms | Median | p95 | Max | In a batch, per alarm |
|---|---|---|---|---|---|
| RADAR | 388 | 1.72–1.94 ms | 2.53–2.66 ms | 3.2–6.0 ms | 1.2–1.6 ms |
| LIDAR | 375 | 1.66–1.82 ms | 2.03–2.70 ms | 4.9–5.2 ms | 1.4–1.6 ms |
| TELEMETRY | 380 | 0.01 ms | 0.02 ms | 0.2–0.5 ms | 0.01 ms |

- **One-time setup:** building the explainer takes 0.26–0.48 s per sensor, once per process. A
  live writer must build it at start, not per batch.
- **TELEMETRY** is nearly free: it runs no SHAP.
- **For scale:** at the ≥ 10,000 events/s bar and the 1% alarm rate, about 100 alarms arrive per
  second. At about 2 ms each, that is at most about 0.2 s of one CPU core per second.
- **Not the time an operator waits.** A fused row is written about 16 s after its event
  (`open_items_m6.md` Item 5), because of the watermark. Explaining adds about 2 ms to that.

---

## 5. What these figures do not show

- **Real faults.** Every anomaly is synthetic and far outside normal by construction, which
  makes the right feature easy to find. Real faults will be subtler, and fidelity will be lower.
- **Missed anomalies.** Only alarms are explained.
- **The physical cause.** The top feature says what made the record unusual to the model, not
  why the sensor produced it.
- **Cross-sensor faults.** Each explanation covers one sensor record (`open_items_m6.md` Item 14).
- **Latency on the team's machines or inside the fusion container.** Measured on a 2-CPU cloud
  machine; the M9 live wiring measures it where it runs.

---

## 6. Correction made in this task

`services/ml/xai_probe.py` (M8W29T1) listed the centre-distance ratio as changed by
`point_cloud_dropout`. The generator changes neither the centre nor the farthest point, and the
data agrees (KS distance 0.04). Corrected. The design note Section 8 counts do not change: all 97
`point_cloud_dropout` alarms are still led by point count. Only the chance level changes, from
37.5% to 25%.

---

## 7. Reproduce

```bash
python services/ml/model_v2.py train
python services/ml/xai_fidelity.py
```

Fidelity is the same on every run. Latency is not, so it is given as a range.
