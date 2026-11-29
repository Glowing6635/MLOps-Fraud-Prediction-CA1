"""Pure tests of the parallel read: a fake engine stands in for MySQL."""

from contextlib import contextmanager
from datetime import date

import pandas as pd
import pytest

from mlops_fraud_prediction_ca1 import rds_reads
from mlops_fraud_prediction_ca1.rds_reads import chunk_edges, read_in_parallel

COLUMNS = ["country_code", "order_id", "order_date"]
ROWS = [
    ("PK", "b", date(2023, 1, 3)),
    ("MY", "z", date(2023, 1, 1)),
    ("MY", "a", date(2023, 1, 1)),
    ("PK", "c", date(2023, 1, 9)),
    ("TH", "d", date(2023, 1, 10)),
]


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def keys(self):
        return COLUMNS

    def fetchall(self):
        return self._rows


class FakeConnection:
    def __init__(self, log):
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def exec_driver_sql(self, sql, parameters):
        self.log.append((sql, parameters))
        low, high = (
            date.fromisoformat(parameters[-2]),
            date.fromisoformat(parameters[-1]),
        )
        return FakeResult([r for r in ROWS if low <= r[2] < high])


class FakeEngine:
    def __init__(self):
        self.log = []

    def connect(self):
        return FakeConnection(self.log)


def test_chunk_edges_cover_the_window_without_gaps_or_empty_ranges():
    edges = chunk_edges(date(2023, 1, 1), date(2023, 1, 11), 4)
    assert edges[0] == date(2023, 1, 1) and edges[-1] == date(2023, 1, 11)
    assert edges == sorted(set(edges))
    assert len(edges) == 5


def test_chunk_edges_never_make_more_ranges_than_days():
    assert chunk_edges(date(2023, 1, 1), date(2023, 1, 3), 8) == [
        date(2023, 1, 1),
        date(2023, 1, 2),
        date(2023, 1, 3),
    ]


def test_parallel_read_returns_every_row_once_in_the_orderings_order():
    engine = FakeEngine()
    rows = read_in_parallel(
        engine,
        "order_date IS NOT NULL",
        (),
        date(2023, 1, 1),
        date(2023, 1, 11),
        chunks=4,
    )
    expected = pd.DataFrame(ROWS, columns=COLUMNS).sort_values(
        ["order_date", "country_code", "order_id"], ignore_index=True
    )
    pd.testing.assert_frame_equal(rows, expected)
    assert len(engine.log) == 4
    assert all("ORDER BY" not in sql for sql, _ in engine.log)
    assert all("order_date >= %s AND order_date < %s" in sql for sql, _ in engine.log)


def test_parallel_read_of_an_empty_window_keeps_the_columns():
    rows = read_in_parallel(
        FakeEngine(), "order_date IS NOT NULL", (), date(2024, 1, 1), date(2024, 1, 5)
    )
    assert rows.empty and list(rows.columns) == COLUMNS


def test_unordered_reads_drop_only_the_order_by():
    assert rds_reads._ORDER_BY in rds_reads._ORDER_ONLY_QUERY


SNAPSHOT_COLUMNS = ["country_code", "order_id", "order_date", "is_fraud"]
SNAPSHOT_ROWS = [
    ("PK", "b", date(2023, 1, 3), 0),
    ("MY", "a", date(2023, 1, 1), 1),
    ("TH", "d", date(2023, 1, 10), 0),
]


class SnapshotResult:
    def __init__(self, rows):
        self._rows = rows

    def keys(self):
        return SNAPSHOT_COLUMNS

    def fetchall(self):
        return self._rows

    def one(self):
        return self._rows


class SnapshotConnection:
    """A connection that records the order of statements, and serves summaries."""

    def __init__(self, engine):
        self.engine = engine

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execution_options(self, **options):
        self.engine.log.append(("options", options))
        return self

    @contextmanager
    def begin(self):
        yield

    def exec_driver_sql(self, sql, parameters=()):
        if sql.startswith("START TRANSACTION WITH CONSISTENT SNAPSHOT"):
            self.engine.log.append(("snapshot", None))
            return SnapshotResult([])
        if "CRC32(" in sql:
            self.engine.log.append(("summary", None))
            self.engine.summaries += 1
            return SnapshotResult(self.engine.next_summary())
        low, high = (
            date.fromisoformat(parameters[-2]),
            date.fromisoformat(parameters[-1]),
        )
        self.engine.log.append(("read", None))
        return SnapshotResult([r for r in SNAPSHOT_ROWS if low <= r[2] < high])


class SnapshotEngine:
    def __init__(self, before, after):
        self.log = []
        self.summaries = 0
        self._summaries = [before, after]

    def next_summary(self):
        return self._summaries[self.summaries - 1]

    def connect(self):
        return SnapshotConnection(self)


# (rows in the window, rows outside it, fraud in the window, checksum, late rows outside it)
SUMMARY = (3, 7, 1, 123456, 4)


def test_snapshot_starts_before_any_reader_and_returns_rows_and_counts():
    engine = SnapshotEngine(SUMMARY, SUMMARY)
    rows, counts = rds_reads.read_training_snapshot(engine)

    assert sorted(rows["order_id"]) == ["a", "b", "d"]
    assert counts == {"excluded_date_rows": 7, "excluded_late_rows": 4}
    steps = [step for step, _ in engine.log]
    assert steps.index("snapshot") < steps.index("read")
    assert ("options", {"isolation_level": "REPEATABLE READ"}) in engine.log
    assert engine.summaries == 2


def test_snapshot_stops_when_a_label_changed_while_the_rows_were_read():
    changed = (3, 7, 2, 123999, 4)
    with pytest.raises(ValueError, match="changed while they were read"):
        rds_reads.read_training_snapshot(SnapshotEngine(SUMMARY, changed))


def test_snapshot_stops_when_the_rows_read_do_not_match_the_summary():
    short = (4, 7, 1, 123456, 4)
    with pytest.raises(ValueError, match="changed while they were read"):
        rds_reads.read_training_snapshot(SnapshotEngine(short, short))
    wrong_fraud = (3, 7, 5, 123456, 4)
    with pytest.raises(ValueError, match="changed while they were read"):
        rds_reads.read_training_snapshot(SnapshotEngine(wrong_fraud, wrong_fraud))
