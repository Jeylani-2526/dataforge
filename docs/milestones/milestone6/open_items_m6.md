# DataForge — M6 Open Items Log

**Originating Task ID:** M6W26T6 
**Owner:** Abdalla
**Milestone:** M6 · Week 26
**Status:** Open — fourteen items. Item 9 resolved (`83d9a11`, completed after M6W26T7). Item 10 closed for M7 by M6W26T5;
its residual moved to `open_items_m7.md` Item 10. Items 8 and 13 closed at M7 close (M8W29T7).
Item 2 closed as superseded (M8W29T2). Item 11 closed (M8W31T7).
Item 12 closed (M8W31T11). Items 1, 3–7 and 14 open;
Item 4 moved to M10 (M8W31T3).

**GitHub Path:** `/docs/milestones/milestone6/open_items_m6.md`

**Amendment history:**
- M6W26T6 (5 November 2026) — Document created. Items 1–7 and 13 carried from Week 23
  (`m6w23t1_live_run_verification.md`, `m6w23t2_sync_validation.md`). Items 8–12 and 14
  surfaced in Week 26 (M6W26T1–T5).
- M6W26T6 amendment (5 November 2026) — Item 9 resolved: `init-db.sql` restored on `develop` at
  `83d9a11` (PR #60), identical to `eb1b8e8`. Item 8 is unblocked.
- M6W26T7 amendment (9 November 2026) — Omer's fresh-volume build exposed two defects. Item 9
  was not fully resolved: the restored file had never started on an empty database
  (`summary_5min` policy window). Fixed. Item 11 gains a fresh-start case: fusion fails when it
  starts before the producers have created their topics.
- M8W29T7 amendment (25 November 2026) — at M7 close: Item 8 closed (result committed); Item 13
  closed (trigger met, lead's decision); Item 10's staging-retention residual missed its
  M7W27T4 target and moved to `open_items_m7.md` Item 10.
- M8W29T8 amendment (26 November 2026) — Item 11 recurrence recorded (exit code 0, checkpoint
  reset); item stays open for M8W30T3.
- M8W29T3 amendment (26 November 2026) — Item 11 extended to `spark-processor`, which failed
  the same way the same day.
- M8W29T2 amendment (26 November 2026) — Item 1 decided (adaptive threshold, `min` kept, 30 s
  warning), implementation stays M10; Item 2 closed as superseded.
- M8W31T3 amendment (8 December 2026) — Item 4 moved to M10, not measured in M8. Its method is
  corrected: the late-shift injection cannot show a wrong pair.
- M8W31T7 amendment (9 December 2026) — Item 11 closed: 30-day Kafka retention, exit code 1 with
  `restart: on-failure:3` for fusion and `spark-processor`, topics created by `kafka-init`. Each
  fault provoked once (`m8w31t7_stream_resilience.md`).

- M8W31T11 amendment (14 December 2026) — Item 12 closed: README updated with the
  spark-processor requirement, fresh-database ALICE seeding instructions and the
  warning about empty `.env` values. ALICE seeding verified on a new, empty database
  volume (68 production events). Invalid references to the uncommitted checkpoint
  restart test report corrected in both M5 documents.


---

> **Why this document exists**
> Same convention as `open_items_m4.md` and `open_items_m5.md`: every item logged with an
> honest scope, a named owner, a target milestone and a trigger for resolution. M6 closes as
> **closed-with-open-items** under the Week 26–28 plan; this log is what makes that honest.
>
> **A correction.** The Week 26–28 plan states this file was written on 2 November with
> thirteen items. It was not. Item numbers the plan cites (1, 4, 10, 13) are kept here so the
> plan's references still resolve.

---

## Item 1 — Effective Watermark 12–13 s Against a Configured 5 s

**Finding (M6W23T4):** With `WATERMARK_DELAY_SECONDS=5`, the watermark in force measured
12.4–13.5 s behind the newest event time. Two contributors: `multipleWatermarkPolicy=min`,
and batch processing lag (Item 3).

**Why it matters:** anyone reading the config concludes data later than 5 s is dropped. In
practice the threshold is ~2.5 times that, and it moves with load. For defense and industrial
sensors, "how late is too late" is a specification question.

**Owner:** Abdalla · **Target:** M8 decision, M10 implementation
**Trigger:** decide whether an adaptive lateness threshold is acceptable, and whether
`multipleWatermarkPolicy` stays at `min`. Changing it reintroduces the M5 Item 8 caveat it fixed.

**Decided (M8W29T2, 26 November 2026):** `m8w29t2_watermark_decision.md`. The adaptive threshold
is the specification — 5 s floor + slowest-stream lag + up to one batch, measured and reported;
`multipleWatermarkPolicy` stays `min`; a gap above 30 s raises a warning.
**Remaining for M10 — trigger:** the watermark gap logged per batch and the 30 s warning working.

## Item 2 — Watermark Drop Boundary Not Narrowed

**Finding (M6W23T4):** 9 s shift accepted, 30 s shift dropped (160 rows). The transition
between them was not located.

**Owner:** Abdalla · **Target:** with Item 1
**Trigger:** only meaningful once Item 1's decision is taken.

**Closed — superseded (M8W29T2, 26 November 2026):** under Item 1's adaptive specification there
is no fixed boundary to narrow; the threshold moves with stream lag. Per-batch measurement of the
watermark gap (Item 1, M10) replaces it.

## Item 3 — Batch Commit 8–10 s Against a 5 s Trigger

**Finding (M6W23T4):** `commitTimeMs` 8,033 and 9,876 ms against a 5,000 ms trigger. Feeds
both Item 1 and Item 5.

**Owner:** Abdalla · **Target:** M10
**Trigger:** the next benchmark aimed at the ≥10,000 events/sec bar. Same levers as
`open_items_m5.md` Item 1.

## Item 4 — Silent Mis-Pairing (Unquantified)

**Finding (M6W23T4):** a sensor record shifted past ±500 ms but inside the effective watermark
survives and fuses with an *older* ALICE event. Fused counts and drop counts do not reveal it.

**Correction (M6W26T3/T4):** the plan assigned detection to comparing `abs_dt_ms` with the
join window. That cannot work: the join only admits pairs within ±500 ms, so a wrong pair still
has a small `abs_dt_ms`. The M6W26T4 run had injection off, so no drift was introduced — but
that is not a measurement.

**Why it matters more now:** a mis-paired row scored in M7 gets the wrong sensor's features.

**Owner:** Abdalla · **Target:** M10 (was M8)
**M8 trigger (not run):** compare the ALICE event time with the sensor's **payload**
`timestamp_ms` (from staging) rather than its Kafka timestamp, under the M6W23T3 injection mode.

**Moved to M10 (M8W31T3, decided by Abdalla on 7 December 2026).** Moved before its 11 December
trigger, to make room for the Week 30 work carried into Week 31. It is not one of M8's success
criteria, and the M8 charter already names M10 as the fallback. Mis-pairing stays unquantified
until then.

**Method corrected.** The comparison only works if the payload and Kafka timestamps differ. The
M6W23T3 injector (`injection.py`) has two modes, and only one of them separates the two:

| Mode | Payload timestamp | Kafka timestamp | Can the comparison show a wrong pair? |
|---|---|---|---|
| Late shift (`SENSOR_LATE_*`) | Moved back | Set to the same moved value | **No** — the true time is lost, so every pair looks correct |
| Reorder buffer (`SENSOR_DISORDER_*`) | Unchanged (time of creation) | Time of release from the buffer | **Yes**, if records are held for more than 500 ms |

- **Reorder buffer:** needs no code change. M6W23T4 used a buffer of 2 (held about 400 ms) and
  noted that 8 would push records outside the window. The delay is set only indirectly, by
  fraction and buffer size, and a held record pairs with a *newer* ALICE event, not an older one.
- **New option that shifts only the Kafka timestamp:** a small producer change. It gives a known
  delay and can reproduce the *older*-event case in this item's finding.

M10 chooses between them. The late shift must be off in either case.

**M10 trigger:** with Item 1's implementation, one run with injection off and one with the chosen
mode. Report the share of fused rows where `fused_events.timestamp_ms` and the sensor's payload
`timestamp_ms` in staging are more than 500 ms apart, next to the watermark gap during the run
(`m8w29t2_watermark_decision.md` Section 5). `fused_events.timestamp_ms` is the ALICE event's Kafka
time; the ALICE payload time is the original 2010 collision time and cannot be used here.

## Item 5 — Fused-Path Latency Above the ≤500 ms Bar

**Measured (M6W26T4):** p50 16.6 s, **p95 19.3 s**, max 21.8 s, on 1,256 rows.

**Cause:** structural. A fused row is emitted only after the watermark passes (~13 s, Item 1),
plus up to 5 s trigger and batch lag. The design note already recorded that an exact
nearest-match join cannot meet ≤500 ms: it must wait at least 500 ms to know no closer event
will arrive.

**This is not the bar's quantity.** The bar describes processing latency; this figure is
event-time-to-write including a deliberate wait.

**Owner:** Abdalla · **Target:** M10
**Trigger:** the M10 framing decision (design note Section 8 options): report the floor, measure
fusion's own processing overhead separately, or adopt a non-deterministic "first match" rule.

## Item 6 — Heartbeat Contract and Semantics — Three Mismatches

| # | Mismatch | Source |
|---|---|---|
| 1 | Status vocabulary `ok/degraded/critical`; contract says `online/degraded/offline` | M6W22T5 |
| 2 | Only `alice` and `sensor` rows; contract says latest row per sensor | M6W22T5 |
| 3 | `status=critical`, `quality=0` on a run with 0.0% data loss — almost certainly reacting to Item 5's latency | M6W23T1 |

**Owner:** Beyza · **Target:** M9
**Trigger:** Fusion Monitor endpoint work. Mismatch 3 is pulled earlier if the dashboard slips —
a health endpoint that always reads critical is useless to M7 operators meanwhile.

## Item 7 — Alignment Side Table for Permanent Monitoring

**Status:** rejected for M6 — `fused_event_schema_v1` is locked and the deliverable was a
measured figure, now delivered by M6W26T3/T4 (file-based samples + `alignment_report.py`).

**Owner:** Beyza · **Target:** M9
**Trigger:** the Fusion Monitor page, which is where it would be consumed.

## Item 8 — Cross-Machine Build Not Verified

**Finding:** M6W22T8 moved `schema_versioning.py` from `/app/src/` to `/app/`. The `m6-and-above`
build has run on the lead's machine only. This is the exact gap that cost M5 a carry-in week
(M5W20T11).

**Owner:** Omer · **Target:** M6W26T7 (this week)
**Trigger:** `m6w26t7_cross_machine_build.md` committed with the result, including any failure.
Unblocked since Item 9 was resolved. A second machine starts from an empty volume, so this run
also confirms the restored `init-db.sql` end to end.

**Closed (M8W29T7, 25 November 2026):** `m6w26t7_cross_machine_build.md` committed with its
result (`f59e78b`, updated `5cbe79a`): all images built with `--no-cache`; the clean start failed
on the `summary_5min` policy window and passed after the fix (`bf19d8e`). The failure was
recorded, as the trigger required.

## Item 9 — `init-db.sql` Regression on `develop`

**Finding (5 November):** merge `4d90452` kept an older `init-db.sql`. Its message says
"keep upstream init-db.sql (Abdalla's version)", but the content kept is the older one. Lost:

| Object | Effect on a fresh database |
|---|---|
| `uq_fused_events_replay` | Every fused write fails — `ON CONFLICT (timestamp_ms, alice_event_id)` has no matching index |
| `set_integer_now_func` | The 90-day retention policy fails on the integer time column |
| `summary_5min` continuous aggregate | M6W23T7's aggregate is gone; `/summary` has no source |

Existing databases are unaffected — `init-db.sql` only runs on an empty volume.

**Restored (`83d9a11`, PR #60):** `init-db.sql` restored from `eb1b8e8`; all three objects
present on `develop`.

**Second defect, found by M6W26T7 (8 November):** the restored file had never run on an empty
volume. TimescaleDB exited during init:

```
ERROR:  policy refresh window too small
DETAIL: The start and end offsets must cover at least two buckets ...
```

`summary_5min` uses 5-minute buckets (300,000 ms). `start_offset` 600,000 and `end_offset`
300,000 leave a window of one bucket; the policy needs two. Every existing database had been
created before this policy was added, so nothing had ever run the file from empty — which is
exactly the gap M6W26T7 exists to close.

**Resolved:** `start_offset` raised to 900,000 ms, matching Omer's local workaround. The
aggregate now refreshes data between 5 and 15 minutes old.

**Owner:** Abdalla · **Target:** M6W26
**Trigger:** a fresh-volume start succeeds without local edits — re-run by Omer or the lead.

## Item 10 — Feature Access and Ground Truth for M7 — Closed for M7

**Finding (plan, M6W26T2):** `fused_event_schema_v1` carries no measurement; features are
reachable only through soft references, after a 450,000-row staging truncation.

**Measured (M6W26T2):** 100% of 34,560 fused rows resolve to staging on both references, with
feature values. But every streamed sensor record carries `label = 0`, `anomaly_type = NULL` —
a placeholder hardcoded in `spark_consumer.py`. The fused stream has no positive class.

**Resolved by M6W26T5 (signed 5 November):**
- features joined back to `raw_sensor_events_staging` at scoring time, no schema bump;
- training and evaluation on the M3 per-stream corpus, as `labeled_training_data_spec.md`
  already specified.

**Residual — staging retention rule:** nothing in the database stops a cleanup from orphaning
fused rows. **Owner:** Beyza · **Target:** M7W27T4. **Moved (M8W29T7):** not written by
M7W27T4; carried as `open_items_m7.md` Item 10, target M9.
**Trigger:** the rule "no cleanup deletes staging rows referenced by `fused_events`" is written
into the staging documentation.

## Item 11 — Fusion Checkpoint Does Not Survive a Pause Longer Than Seven Days

**Finding (M6W26T4, first run):** after the 21-day pause, fusion crashed with
`OffsetOutOfRangeException` on `sensor-lidar-0`. Kafka's default 7-day retention had deleted
the offsets the checkpoint held; `docker-compose.yml` does not override it. Recovery needed a
checkpoint reset, which silently abandons unread messages.

**Compounding finding:** the crash exited with **code 0**. `run()` catches the query exception
and exits normally, so `docker ps` shows `Exited (0)` — indistinguishable from a clean stop.

`failOnDataLoss=false` was deliberately not used: it turns a visible failure into silent loss on
a project that measures data loss.

**Fresh-start case (M6W26T7, 8 November):** on an empty Kafka, fusion failed with
`UnknownTopicOrPartitionException` and exited; a manual restart fixed it. Topics are created by
the producers on first publish, so fusion can start before they exist. Same family as above:
the query dies, and nothing restarts it.

**Owner:** Abdalla · **Target:** M8
**Trigger:** (a) set an explicit Kafka retention matched to the longest expected pause, or
document the reset as the recovery procedure; (b) a terminated query exits non-zero, so a
`restart: on-failure` policy can recover it; (c) topics exist before fusion subscribes —
pre-created at Kafka start, or fusion waits for them.

**Recurrence (M8W29T8, 26 November 2026):** on Abdalla's machine, fusion stopped with
`OffsetOutOfRangeException` on `sensor-radar-0` (checkpoint offset 4,706,503 past retention)
and exited with code 0. Recovered by the M6W21T2 checkpoint reset. Recorded in
`m8w29t8_fusion_ml_runtime.md` Section 5.2. Fix scheduled as M8W30T3.

**Also hits `spark-processor` (M8W29T3, 26 November 2026):** the same day, `spark-processor`
failed with `OffsetOutOfRangeException` on `sensor-telemetry-0` and exited with code 0 — the
same silent stop. With fusion still running, every fused row from then on had no staging row
(2,058 orphans; `open_items_m7.md` Item 2). **Scope extended:** the fix covers
`spark-processor` as well as fusion — fixing fusion alone does not prevent orphans.

**Closed (M8W31T7, 9 December 2026):** all three triggers met, for both services, and each fault
provoked once by `scripts/stream_resilience_check.sh` on a separate test stack (commit `08a2c07`,
12 of 12 checks passed). Recorded in `docs/milestones/milestone8/m8w31t7_stream_resilience.md`.

| Trigger | Fix | Proof |
|---|---|---|
| (a) Retention | `KAFKA_LOG_RETENTION_HOURS: 720` (30 days; longest pause so far 21 days). The checkpoint reset is documented as the recovery for a longer pause (Section 4 of the T7 note). | Broker reports `log.retention.hours=720`. After the 26 November fault was reproduced, the reset brought both services back. |
| (b) Non-zero exit | Both services exit with code 1 when a query fails or ends by itself; `spark-processor` stops all its queries when one dies. `restart: "on-failure:3"` on both. | Database stopped: `spark-processor` exited 1, restarted, resumed. Messages deleted: both exited 1 and gave up after 3 restarts. Clean stop: exit 0, no restart. |
| (c) Topics first | One-shot `kafka-init` service creates the four topics; both services wait for it. | Empty Kafka, no producers: both ran with 0 restarts and no `UnknownTopicOrPartition`. |

`failOnDataLoss` stays `true`: lost data still stops the services, now visibly (`Exited (1)`).

## Item 12 — Compose and Environment Operability

Five small issues, one owner:

1. **Profiles do not cascade** (M6W23T9). `--profile m6-and-above` alone starts fusion with no
   producers and no spark-processor — a silently idle stack. Plans and README must give the
   stacked form.
2. **Empty `.env` values swallow trailing comments** (M6W23T9). Fixed in `.env.example`; any
   older local `.env` still carries the bug, including `SPARK_STARTING_TIMESTAMP_MS`.
3. **spark-processor must run whenever fusion runs** (M6W26T5 condition A2). Otherwise fused rows
   reference sensor events that never reach staging. Not stated anywhere a user would see it.
4. **Two documents cited but never committed:** `m6w21t2_checkpoint_restart_test.md` (cited by
   `open_items_m5.md`) and the M6W22T7 cleanup record exists only as an edit to
   `m6w21t8_staging_review.md`.

5. **A fresh database has no ALICE records to stream** (found 5 November, preparing M6W26T7).
   `alice_producer.py` reads the 68 promoted records from `events`, which is empty on a new
   volume, so fusion receives no ALICE events and writes nothing. Seeding takes
   `staging_ingestion_script.py` on `data/synthetic/alice.jsonl`, then
   `promote_to_production.py` — documented nowhere.

**Owner:** Omer · **Target:** M8
**Trigger:** README "Running the stack" section covers 1–3 and 5; item 4 is committed or the
references are corrected.


**Closed (M8W31T11, 14 December 2026):** README updated and invalid M5 document
references corrected.

| Issue | Resolution |
|---|---|
| Profiles do not cascade | README documents the stacked Compose profiles. |
| Empty `.env` values | README warns about inline comments after empty values and recommends comparing older `.env` files with `.env.example`. |
| spark-processor dependency | README explicitly states that spark-processor must run whenever fusion runs. |
| Invalid document references | References to the uncommitted checkpoint restart test report corrected in `m5_package_cover_note.md` and `open_items_m5.md`. |
| Fresh database ALICE seeding | README documents the staging and promotion procedure, verified on a new, empty database volume. |

**Verification:** ALICE staging loaded 68 records with zero failures and zero
duplicates. Promotion inserted 68 records into `events`. Both invalid M5 references
were removed, and `git diff --check` reported no issues.


## Item 13 — Omer's Capacity

**Finding:** four commits in 60 days, last on 8 October (`9e045b2`). M6W23T3 and M6W23T9 were
absorbed by the lead.

**Owner:** Abdalla · **Target:** reviewed weekly
**Trigger:** two consecutive delivered weeks, or a formal redistribution of the 20 percent —
stated in the M7-closing advisor report, since weekly reports to Emrah are discontinued
(5 November).

**Closed (M8W29T7, 25 November 2026):** trigger met, by the lead's decision at M7 close. Omer
delivered both Week 26 tasks — M6W26T7 (`f59e78b`, `5cbe79a`) and M6W26T8 (`9f2e157`) — and held
no tasks in Weeks 27–28 under the catch-up plan. His M8 tasks are planned at the nominal 20%.

## Item 14 — Detection Is Per-Sensor, Not Cross-Sensor

**Finding (M6W26T5):** each fused row holds one ALICE event and one sensor event, paired by time
only. Anomalies are injected into each stream independently. Nothing in the data is visible only
by combining sources, so M7 delivers per-stream detection combined into one 0–1 risk score
(late fusion), not cross-sensor detection.

ALICE's role is recorded as architecture validation, not detection.

**Owner:** Abdalla · **Target:** M10
**Trigger:** Emrah's answer on whether the advisor expects cross-sensor detection for the
project's scientific claim — raised directly, not via a weekly report. If yes, M10 needs a
shared-scene generator, linked anomalies, a join on target or location, and a fused schema
change. Labels in the live stream (M6W26T5 option B2) travel with it.

---

## Descope Triggers Carried From the Week 26–28 Plan

| Candidate | Trigger date | If missed |
|---|---|---|
| M7W28T2 PyTorch deep model | Sunday 15 November — not started | Deferred to M10 |
| M7W28T3 Live inference integration | Wednesday 18 November — not working | Deferred to M8, with the SHAP work |

## Inherited Items

- `open_items_m4.md` Items 1 and 3 (zero-track ALICE events, net-momentum outlier) were deferred
  to M7 as candidate ALICE features. M6W26T5 excludes ALICE from detection, so both are closed
  as superseded in `open_items_m4.md` (M6W26T6 amendment).
- `open_items_m4.md` Item 4 (fused-event stub) was closed in practice by M6W22T2's real
  `write_fused_events()`.

---

## Summary

| Item | Status | Owner | Target | Trigger |
|---|---|---|---|---|
| 1 Effective watermark | Decided (M8W29T2); open for M10 | Abdalla | M10 | Gap logged per batch, 30 s warning |
| 2 Drop boundary | **Closed** — superseded (M8W29T2) | Abdalla | — | — |
| 3 Batch commit lag | Open | Abdalla | M10 | Next throughput benchmark |
| 4 Silent mis-pairing | Open, unquantified; moved from M8 (M8W31T3) | Abdalla | M10 | Payload-timestamp comparison, reorder buffer or Kafka-only shift |
| 5 Fused-path latency | Open, structural | Abdalla | M10 | M10 latency framing |
| 6 Heartbeat mismatches | Open | Beyza | M9 | Fusion Monitor work |
| 7 Alignment side table | Deferred | Beyza | M9 | Fusion Monitor page |
| 8 Cross-machine build | **Closed** (`f59e78b`, `5cbe79a`) | Omer | — | Result committed |
| 9 `init-db.sql` regression | **Resolved** (`83d9a11` + policy fix) | Abdalla | — | Fresh start re-run clean |
| 10 Feature access | **Closed for M7** | — | — | M6W26T5 |
| 10 residual: staging retention | **Moved** to `open_items_m7.md` Item 10 | Beyza | M9 | Rule documented |
| 11 Checkpoint, retention, topic race | **Closed** (M8W31T7) | Abdalla | — | Retention 30 days; exit 1 + restart; `kafka-init` |
| 12 Compose operability | **Closed** (M8W31T11) | Omer | — | README updated; ALICE seeding verified (68 events); invalid M5 references corrected |
| 13 Omer's capacity | **Closed** at M7 close | Abdalla | — | Trigger met (M8W29T7) |
| 14 Cross-sensor detection | Open | Abdalla | M10 | Emrah's answer |
