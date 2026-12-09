"""M8W31T7 — fusion exits with code 1 when its query ends by itself (open_items_m6 Item 11).

The last test runs a real local Spark query that fails, without Kafka or a database.
"""

import os
import sys
import threading

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import fusion_engine as fe  # noqa: E402


class FakeQuery:
    """Each awaitTermination() call takes one step: False = running, True = ended,
    "stop" = a stop request arrives, an exception = the query failed."""

    def __init__(self, *steps):
        self.steps = list(steps)

    def awaitTermination(self, timeout):
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        if step == "stop":
            fe._stop_requested.set()
            return False
        return step


@pytest.fixture(autouse=True)
def fresh_stop_flag(monkeypatch):
    monkeypatch.setattr(fe, "_stop_requested", threading.Event())


def test_failed_query_returns_1():
    assert fe.wait_for_query(FakeQuery(False, False, RuntimeError("OffsetOutOfRange"))) == 1


def test_query_that_ends_by_itself_returns_1():
    assert fe.wait_for_query(FakeQuery(False, True)) == 1


def test_stop_request_returns_0():
    assert fe.wait_for_query(FakeQuery(False, "stop")) == 0


def test_stop_request_before_start_returns_0():
    fe._stop_requested.set()
    assert fe.wait_for_query(FakeQuery()) == 0


def test_real_failing_query_returns_1(tmp_path):
    from pyspark.sql import SparkSession

    spark = SparkSession.builder.master("local[2]").getOrCreate()

    def fail(batch_df, batch_id):
        raise RuntimeError("write failed")

    query = (spark.readStream.format("rate").option("rowsPerSecond", 5).load()
             .writeStream.foreachBatch(fail)
             .option("checkpointLocation", str(tmp_path / "cp"))
             .trigger(processingTime="1 second").start())
    result = []
    waiter = threading.Thread(target=lambda: result.append(fe.wait_for_query(query)))
    try:
        waiter.start()
        waiter.join(60)
        assert result == [1]
        assert not query.isActive
    finally:
        query.stop()
        waiter.join(30)
