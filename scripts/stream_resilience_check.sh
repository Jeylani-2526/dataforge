#!/usr/bin/env bash
# M8W31T7 — provokes each open_items_m6 Item 11 fault once, on a separate test stack.
#
#     bash scripts/stream_resilience_check.sh
#
# Your main stack's containers must be removed first; the script prints the command if not.
#
# Uses its own Compose project (dataforge-t7): own Kafka, database and checkpoints. Your main
# volumes are never touched. Takes about 15-20 minutes. --keep leaves the test stack running.

set -u
cd "$(dirname "$0")/.." || exit 1   # repository root, wherever the script is started from
export MSYS_NO_PATHCONV=1      # Git Bash: keep /tmp paths inside docker exec as they are

P=dataforge-t7
FUSION=dataforge-fusion
SPARK=dataforge-spark
DB=dataforge-timescaledb
KAFKA=dataforge-kafka
INIT=dataforge-kafka-init
PASSED=0
FAILED=0
before=0

# -f: always this repository's file, never COMPOSE_FILE or an override file on the machine.
dc() { docker compose -p "$P" -f docker-compose.yml "$@"; }
step() { printf '\n=== %s  (%s)\n' "$1" "$(date +%H:%M:%S)"; }
show() { docker inspect -f '{{.Name}} {{.State.Status}} exit={{.State.ExitCode}} restarts={{.RestartCount}}' "$1" 2>/dev/null | tr -d '\r' | sed 's/^/    /'; }

# Docker output, with any Windows carriage return removed.
field() { docker inspect -f "$2" "$1" 2>/dev/null | tr -d '\r'; }
status_is() { [[ "$(field "$1" '{{.State.Status}}')" == "$2" ]]; }
restarts() { field "$1" '{{.RestartCount}}'; }
exit_code() { field "$1" '{{.State.ExitCode}}'; }
logs_have() { docker logs "$1" 2>&1 | grep -qE -- "$2"; }
staged() {
    docker exec "$DB" psql -U dataforge -d dataforge -Atc "SELECT COUNT(*) FROM raw_sensor_events_staging" \
        2>/dev/null | tr -d '\r' | grep -E '^[0-9]+$' || echo 0
}

check() {
    if "${@:2}"; then echo "  PASS  $1"; PASSED=$((PASSED + 1)); else echo "  FAIL  $1"; FAILED=$((FAILED + 1)); fi
}

wait_for() {   # wait_for <seconds> <what> <command...>
    local limit=$1 what=$2 t=0
    shift 2
    until "$@" >/dev/null 2>&1; do
        if ((t >= limit)); then echo "    timed out after ${limit}s: $what"; return 1; fi
        sleep 5
        t=$((t + 5))
    done
    echo "    ok after ${t}s: $what"
}

# Conditions, each a plain function so wait_for and check can call them.
both_processing() { logs_have "$FUSION" "micro-batch" && logs_have "$SPARK" "micro-batch"; }
both_running() { status_is "$FUSION" running && status_is "$SPARK" running; }
both_running_no_restart() { both_running && [[ "$(restarts "$FUSION")$(restarts "$SPARK")" == 00 ]]; }
no_unknown_topic() { ! logs_have "$FUSION" UnknownTopicOrPartition && ! logs_have "$SPARK" UnknownTopicOrPartition; }
init_exit_0() { [[ "$(exit_code "$INIT")" == 0 ]]; }
staged_more_than() { (($(staged) > $1)); }
spark_restarted() { [[ "$(restarts "$SPARK")" =~ ^[1-9] ]]; }
db_ready() { docker exec "$DB" pg_isready -U dataforge >/dev/null 2>&1; }
spark_back() { status_is "$SPARK" running && staged_more_than "$before"; }
spark_restarted_and_running() { spark_restarted && status_is "$SPARK" running; }
both_exit_0() { [[ "$(exit_code "$FUSION")$(exit_code "$SPARK")" == 00 ]]; }
gave_up() { [[ "$(field "$1" '{{.State.Status}} {{.State.ExitCode}} {{.RestartCount}}')" == "exited 1 3" ]]; }
both_gave_up() { gave_up "$FUSION" && gave_up "$SPARK"; }
both_name_lost_data() { logs_have "$FUSION" 'lost|OffsetOutOfRange' && logs_have "$SPARK" 'lost|OffsetOutOfRange'; }

# --- Guard: the fixed container names must not belong to the main stack -------------------
other=$(docker ps -a --filter name=dataforge- --format '{{.Names}} {{.Label "com.docker.compose.project"}}' \
    | tr -d '\r' | awk -v p="$P" '$2 != p')
if [[ -n "$other" ]]; then
    echo "These containers belong to another Compose project:"
    echo "$other"
    echo "Remove the containers (your volumes stay), then run this again:"
    echo "  docker rm -f $(echo "$other" | awk '{print $1}' | tr '\n' ' ')"
    exit 2
fi

echo "M8W31T7 resilience check — commit $(git rev-parse --short HEAD 2>/dev/null), $(docker --version)"

step "0. Build the images with the new code"
dc build fusion-engine spark-processor sensor-generators >/dev/null || { echo "build failed"; exit 1; }
echo "    built"

step "1. Retention: Kafka keeps messages 30 days"
dc up -d --wait kafka >/dev/null 2>&1
retention=$(docker exec "$KAFKA" kafka-configs --bootstrap-server localhost:9092 --entity-type brokers \
    --entity-name 1 --describe --all 2>/dev/null | grep -o 'log.retention.hours=[0-9]*' | head -1)
echo "    broker: $retention"
check "broker retention is 720 hours" test "$retention" = "log.retention.hours=720"

step "2. Fresh Kafka: topics exist before fusion and spark-processor subscribe (no producers yet)"
dc up -d fusion-engine spark-processor >/dev/null 2>&1
wait_for 420 "both services process micro-batches" both_processing
sleep 30
docker logs "$INIT" 2>&1 | tr -d '\r' | grep -E '^Created topic|Topic: ' | cut -c1-100 | sed 's/^/    /'
show "$INIT"; show "$FUSION"; show "$SPARK"
check "kafka-init created the topics and exited 0" init_exit_0
check "both services running, no restart" both_running_no_restart
check "no UnknownTopicOrPartition in either log" no_unknown_topic

step "3. Start the sensor producers and wait for staged rows"
dc up -d sensor-generators >/dev/null 2>&1
wait_for 300 "sensor rows in staging" staged_more_than 0
sleep 30
before=$(staged)
echo "    staged sensor rows: $before"

step "4. Transient fault: database down, spark-processor exits 1, restarts and resumes"
docker stop "$DB" >/dev/null
wait_for 180 "spark-processor restarted once" spark_restarted
docker start "$DB" >/dev/null
wait_for 120 "database back" db_ready
wait_for 420 "spark-processor running and staging rows growing" spark_back
show "$SPARK"
docker logs "$SPARK" 2>&1 | tr -d '\r' | grep -m2 'exiting with code 1' | cut -c1-170 | sed 's/^/    /'
echo "    staged sensor rows: $(staged)"
check "spark-processor logged 'exiting with code 1'" logs_have "$SPARK" "exiting with code 1"
check "spark-processor restarted and is running" spark_restarted_and_running
check "staging resumed after the restart" staged_more_than "$before"

step "5. Clean stop: exit code 0, no restart"
dc stop fusion-engine spark-processor >/dev/null 2>&1
show "$FUSION"; show "$SPARK"
check "both stopped with exit code 0" both_exit_0

step "6. The 26 November fault: messages deleted during a pause"
sleep 20
docker exec "$KAFKA" bash -c 'printf "%s" "{\"partitions\":[{\"topic\":\"sensor-telemetry\",\"partition\":0,\"offset\":-1}],\"version\":1}" > /tmp/t7-delete.json && kafka-delete-records --bootstrap-server localhost:9092 --offset-json-file /tmp/t7-delete.json' \
    2>&1 | tr -d '\r' | grep -iE 'partition|low_watermark|error' | sed 's/^/    /'
dc up -d --no-deps --force-recreate fusion-engine spark-processor >/dev/null 2>&1
wait_for 900 "both exited after 3 restarts" both_gave_up
show "$FUSION"; show "$SPARK"
docker logs "$SPARK" 2>&1 | tr -d '\r' | grep -m1 -E 'lost|OffsetOutOfRange' | cut -c1-170 | sed 's/^/    /'
check "fusion: exit code 1 after 3 restarts" gave_up "$FUSION"
check "spark-processor: exit code 1 after 3 restarts" gave_up "$SPARK"
check "logs name the lost data" both_name_lost_data

step "7. Recovery: the checkpoint reset"
dc rm -sf fusion-engine spark-processor >/dev/null 2>&1
docker volume rm "${P}_fusion-checkpoints" "${P}_spark-checkpoints" | tr -d '\r' | sed 's/^/    removed /'
before=$(staged)
dc up -d --no-deps fusion-engine spark-processor >/dev/null 2>&1
wait_for 420 "both services process micro-batches" both_processing
wait_for 180 "staging rows growing" staged_more_than "$before"
show "$FUSION"; show "$SPARK"
check "both running again after the reset" both_running

step "Result: $PASSED passed, $FAILED failed"
if [[ "${1:-}" == "--keep" ]]; then
    echo "Test stack kept. Remove it later with: docker compose -p $P down -v --rmi local"
else
    dc down -v --rmi local >/dev/null 2>&1
    echo "Test stack and its volumes removed. Your main volumes were not touched."
fi
echo "Next for the main stack: docker compose build fusion-engine spark-processor"
((FAILED == 0))
