# M8W31T7 — Stream Resilience for Fusion and spark-processor

**Owner:** Abdalla
**Milestone:** M8 · Week 31 · Task M8W31T7 (carry-in M8W30T3)
**Date:** 9 December 2026
**Code:** `docker-compose.yml`, `services/fusion/fusion_engine.py`,
`services/streaming/spark/src/spark_consumer.py`, tests next to both
**Check:** `scripts/stream_resilience_check.sh`, run on commit `08a2c07`
**Closes:** `open_items_m6.md` Item 11
**Result:** All three faults of Item 11 are fixed in both services, and each was provoked once on a
separate test stack: 12 of 12 checks passed. A crash now exits with code 1 and the container
restarts, up to three times. A fresh Kafka gets its topics before either service subscribes.
Kafka keeps messages for 30 days. When messages are lost anyway, both services stop visibly with
code 1, and the checkpoint reset in Section 4 brings them back.

---

## 1. The Problem

Item 11 has three faults. Together they stopped both services on 26 November, and nobody could see
it.

| Fault | What happened | First seen |
|---|---|---|
| (a) Retention too short | Kafka's default 7-day retention deleted messages during a 21-day pause. On start, the checkpoint pointed at offsets that no longer existed (`OffsetOutOfRangeException`). | M6W26T4 |
| (b) Silent exit | The crash exited with **code 0**, like a clean stop, so nothing restarted it. `spark-processor` also kept running when only one of its queries died, so a dead staging write looked healthy. | M6W26T4, M8W29T3 |
| (c) Topic race | On an empty Kafka, both services started before the producers had created the topics (`UnknownTopicOrPartitionException`). | M6W26T7 |

On 26 November, `spark-processor` stopped this way while fusion kept running. Every fused row from
then on had no staging row: 2,058 orphans (`open_items_m7.md` Item 2).

---

## 2. What Changed

| Fault | Fix | Where |
|---|---|---|
| (a) | `KAFKA_LOG_RETENTION_HOURS: 720` (30 days). The longest pause so far is 21 days. | `docker-compose.yml`, `kafka` |
| (b) | Fusion: `wait_for_query()` returns 1 when the query fails or ends by itself, and 0 only on a stop request. spark-processor: `await_queries()` returns 1 as soon as **any** query ends, and stops the others with it. Both entry points call `sys.exit(run())`. | `fusion_engine.py`, `spark_consumer.py` |
| (b) | `restart: "on-failure:3"` on both services. | `docker-compose.yml` |
| (c) | New one-shot service `kafka-init` creates the four topics (`--if-not-exists`, 1 partition, replication 1) and exits 0. Both services wait for it (`service_completed_successfully`). | `docker-compose.yml` |

**Why three restarts, not unlimited.** A restart cures a short fault, such as the database
restarting. It cannot bring back messages Kafka has deleted: the service would fail the same way
forever. After three tries the container stays `Exited (1)`, which is visible in `docker ps`, and
the reset in Section 4 is the fix.

**Kept on purpose:**
- `failOnDataLoss` stays at its default (`true`). Setting it to `false` would turn a visible failure
  into silent data loss, on a project that measures data loss.
- `startingOffsets` stays `latest`.
- Topic auto-creation stays on for the producers. `kafka-init` only removes the race.
- Existing topics are left as they are. `kafka-init` creates only the missing ones.

**Also in this change:**
- `.gitattributes` keeps `*.sh` files at LF line endings. Without it, a Windows clone gets CRLF,
  and bash fails on the script.
- New tests: 5 in `test_fusion_engine.py` and 4 in `test_spark_consumer.py`. Each file includes one
  test with a real local Spark query that fails. In spark-processor's test, the healthy query must
  stop when the dead one does.

---

## 3. Proof — Each Fault Provoked Once

**Setup:** `scripts/stream_resilience_check.sh` on Abdalla's laptop (Windows, Git Bash,
Docker 29.6.2), commit `08a2c07`, 9 December 2026, 13:19–13:40. The script uses its own Compose
project (`dataforge-t7`), with its own Kafka, database and checkpoints, and removes it at the end.
The main stack's volumes were not touched.

**Result: 12 passed, 0 failed.**

| Step | What was done | Observed | Checks |
|---|---|---|---|
| 1. Retention | Read the broker's setting | `log.retention.hours=720` | 1 PASS |
| 2. Fresh Kafka | Started both services on an empty Kafka, **no producers** | `kafka-init` created all four topics and exited 0. Both services processed micro-batches after 75 s, with 0 restarts and no `UnknownTopicOrPartition` in either log. | 3 PASS |
| 3. Producers | Started the sensor generators (setup) | 190 rows in staging | — |
| 4. Short fault | Stopped the database | spark-processor logged `A streaming query failed — exiting with code 1`, restarted once within 10 s, and resumed when the database was back (190 → 215 staged rows). | 3 PASS |
| 5. Clean stop | `docker compose stop` | Both exited with code 0 and did not restart. | 1 PASS |
| 6. The 26 November fault | With both stopped, deleted all messages on `sensor-telemetry-0` (low watermark 186), then started both | Both failed on the lost data, restarted 3 times, and stopped at `Exited (1)` after 220 s. Log: `Some data may have been lost because they are not available in Kafka any more`. | 3 PASS |
| 7. Recovery | The Section 4 reset | Both processed micro-batches again after 100 s, with 0 restarts, and staging grew. | 1 PASS |

**Step 6 stands in for the 21-day pause.** Deleting the records moves Kafka's earliest offset past
the checkpoint, which is what retention did on 26 November. A real 30-day wait cannot be tested.
Before this fix, the same fault ended in `Exited (0)` with no restart.

**Fusion and the short fault (step 4).** Fusion did not fail when the database stopped. The test
stack runs no ALICE producer, so fusion had no pairs and wrote nothing. Its exit path is proven by
step 6 and by its tests.

The full output is in the Appendix.

---

## 4. Checkpoint Reset Procedure

`spark_consumer.py` and `docker-compose.yml` point here. A checkpoint is the service's bookmark in
Kafka. The reset throws the bookmark away, and the service starts again from the newest message.

**Use it when:**
1. a service is `Exited (1)` after 3 restarts **and** its log names lost data
   (`Some data may have been lost` or `OffsetOutOfRange`); or
2. you change a value that is locked into the checkpoint: `SPARK_SHUFFLE_PARTITIONS`, or
   `FUSION_SHUFFLE_PARTITIONS` (fusion design note Section 11).

**Do not use it for any other failure.** If the database or Kafka was down, fix that first, then
run `docker compose -f docker-compose.yml up -d fusion-engine spark-processor`. The checkpoint
keeps the position, so nothing is lost.

**What it costs.** Messages that Kafka deleted are gone. Because the service starts from `latest`,
messages that are still in Kafka from before the reset are skipped as well. Record both.

**Steps** (Git Bash, in the repository folder):

1. **Confirm the cause:**
   ```bash
   docker inspect -f '{{.Name}} {{.State.Status}} exit={{.State.ExitCode}} restarts={{.RestartCount}}' dataforge-fusion dataforge-spark
   docker logs dataforge-fusion 2>&1 | grep -m1 -E "lost|OffsetOutOfRange"
   docker logs dataforge-spark 2>&1 | grep -m1 -E "lost|OffsetOutOfRange"
   ```
   Reset only the service whose log shows the lost data. After a long pause, this is usually both.
2. **Find the volume names.** They start with the Compose project name, which comes from the folder
   name. On Abdalla's machine they are `dataforgerepo_fusion-checkpoints` and
   `dataforgerepo_spark-checkpoints`.
   ```bash
   docker volume ls --filter name=checkpoints
   ```
3. **Remove the container, then its checkpoint volume** (here, both):
   ```bash
   docker compose -f docker-compose.yml rm -sf fusion-engine spark-processor
   docker volume rm dataforgerepo_fusion-checkpoints dataforgerepo_spark-checkpoints
   ```
   Never delete `kafka-data` or `timescaledb-data`.
4. **Start again.** Named services start whatever their profile, and Compose creates empty
   checkpoint volumes:
   ```bash
   docker compose -f docker-compose.yml up -d fusion-engine spark-processor
   ```
5. **Verify.** The logs show micro-batches, and the staging count grows between two runs a minute
   apart:
   ```bash
   docker logs --tail 20 dataforge-spark
   docker exec dataforge-timescaledb psql -U dataforge -d dataforge -Atc "SELECT COUNT(*) FROM raw_sensor_events_staging"
   ```
6. **Record it:** the date, the service, the partition and the low watermark, as
   `m8w29t8_fusion_ml_runtime.md` Section 5.2 did.

---

## 5. Limits and Not Done Here

- **30 days is a choice, not a guarantee.** A pause longer than 30 days hits fault (a) again. The
  difference is that it now stops visibly with code 1, and Section 4 recovers it.
- **Disk.** Kafka now keeps up to 30 days of messages on `kafka-data`. This was not measured here.
- **No alert.** When a service gives up after three restarts, only `docker ps` shows it. While
  spark-processor is down and fusion runs, orphans still appear (`open_items_m7.md` Item 2). An
  alert belongs with the M9 monitoring work.
- **Fusion's short fault was not provoked live** (step 4 above).

---

## 6. Reproduce

Stop the main stack's containers first. The script prints the exact command if any are left.

```bash
bash scripts/stream_resilience_check.sh 2>&1 | tee ~/t7_check.txt
```

It takes about 20 minutes, 5 of them for the build. `--keep` leaves the test stack running for
inspection.

---

## Appendix — Run Output, 9 December 2026

```text
M8W31T7 resilience check — commit 08a2c07, Docker version 29.6.2, build dfc4efb

=== 0. Build the images with the new code  (13:19:03)
time="2026-12-09T13:19:04+03:00" level=warning msg="C:\\Users\\Jeylani\\Dataseed Projects\\DataForge\\dataforge repo\\docker-compose.yml: the attribute `version` is obsolete, it will be ignored, please remove it to avoid potential confusion"
 Image dataforge-t7-spark-processor Building
 Image dataforge-t7-sensor-generators Building
 Image dataforge-t7-fusion-engine Building
 Image dataforge-t7-spark-processor Built
 Image dataforge-t7-sensor-generators Built
 Image dataforge-t7-fusion-engine Built
    built

=== 1. Retention: Kafka keeps messages 30 days  (13:24:11)
    broker: log.retention.hours=720
  PASS  broker retention is 720 hours

=== 2. Fresh Kafka: topics exist before fusion and spark-processor subscribe (no producers yet)  (13:25:04)
    ok after 75s: both services process micro-batches
    Created topic alice-events.
    Created topic sensor-radar.
    Created topic sensor-lidar.
    Created topic sensor-telemetry.
    Topic: sensor-radar TopicId: XxXhtVEwT8-WDqfHgway9w PartitionCount: 1       ReplicationFactor: 1    Configs:
        Topic: sensor-radar     Partition: 0    Leader: 1       Replicas: 1     Isr: 1
    Topic: sensor-telemetry     TopicId: JlOunFikQ9m8xQRf3qMScg PartitionCount: 1       ReplicationFactor: 1    Confi
        Topic: sensor-telemetry Partition: 0    Leader: 1       Replicas: 1     Isr: 1
    Topic: alice-events TopicId: 1fo1uisGRPi5HzdYZJ5egg PartitionCount: 1       ReplicationFactor: 1    Configs:
        Topic: alice-events     Partition: 0    Leader: 1       Replicas: 1     Isr: 1
    Topic: sensor-lidar TopicId: zQeE8iraSTu3CYqJnIEi1A PartitionCount: 1       ReplicationFactor: 1    Configs:
        Topic: sensor-lidar     Partition: 0    Leader: 1       Replicas: 1     Isr: 1
    /dataforge-kafka-init exited exit=0 restarts=0
    /dataforge-fusion running exit=0 restarts=0
    /dataforge-spark running exit=0 restarts=0
  PASS  kafka-init created the topics and exited 0
  PASS  both services running, no restart
  PASS  no UnknownTopicOrPartition in either log

=== 3. Start the sensor producers and wait for staged rows  (13:27:37)
    ok after 10s: sensor rows in staging
    staged sensor rows: 190

=== 4. Transient fault: database down, spark-processor exits 1, restarts and resumes  (13:28:26)
    ok after 10s: spark-processor restarted once
    ok after 0s: database back
    ok after 0s: spark-processor running and staging rows growing
    /dataforge-spark running exit=0 restarts=1
    2026-12-09 10:28:36,092  ERROR  A streaming query failed — exiting with code 1: [STREAM_FAILED] Query [id = 6918c9ce-3813-4051-bef6-7560e9234062, runId = c89ef7a2-e0f8-
    staged sensor rows: 215
  PASS  spark-processor logged 'exiting with code 1'
  PASS  spark-processor restarted and is running
  PASS  staging resumed after the restart

=== 5. Clean stop: exit code 0, no restart  (13:28:53)
    /dataforge-fusion exited exit=0 restarts=0
    /dataforge-spark exited exit=0 restarts=1
  PASS  both stopped with exit code 0

=== 6. The 26 November fault: messages deleted during a pause  (13:29:16)
    partition: sensor-telemetry-0       low_watermark: 186
    ok after 220s: both exited after 3 restarts
    /dataforge-fusion exited exit=1 restarts=3
    /dataforge-spark exited exit=1 restarts=3
    Some data may have been lost because they are not available in Kafka any more; either the
  PASS  fusion: exit code 1 after 3 restarts
  PASS  spark-processor: exit code 1 after 3 restarts
  PASS  logs name the lost data

=== 7. Recovery: the checkpoint reset  (13:37:29)
    removed dataforge-t7_fusion-checkpoints
    removed dataforge-t7_spark-checkpoints
    ok after 100s: both services process micro-batches
    ok after 0s: staging rows growing
    /dataforge-fusion running exit=0 restarts=0
    /dataforge-spark running exit=0 restarts=0
  PASS  both running again after the reset

=== Result: 12 passed, 0 failed  (13:40:04)
Test stack and its volumes removed. Your main volumes were not touched.
Next for the main stack: docker compose build fusion-engine spark-processor
```

The `version` warning comes from the first line of `docker-compose.yml` and does not affect the
run.
