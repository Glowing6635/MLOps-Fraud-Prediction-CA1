"""Pure tests of the parallel read: a fake engine stands in for MySQL."""

from datetime import date

import pandas as pd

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
