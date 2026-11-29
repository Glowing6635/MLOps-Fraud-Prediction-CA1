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


SNAPSHOT_COLUMNS = [*rds_reads._TRAINING_COLUMNS, "row_checksum"]
SNAPSHOT_ROWS = [
    ("PK", "b", date(2023, 1, 3), 0, 100000),
    ("MY", "a", date(2023, 1, 1), 1, 20000),
    ("TH", "d", date(2023, 1, 10), 0, 3456),
]


def _full(row):
    """A short test row (country, order, date, fraud, checksum, batch) as a full read row.
    The batch is `base` when the row has none."""
    country, order, day, fraud, checksum, *batch = row
    return (
        country,
        order,
        batch[0] if batch else "base",
        "pickup",
        "balance",
        5,
        1,
        day,
        "c1",
        fraud,
        checksum,
    )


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
    """A connection that records the order of statements, and serves the summary."""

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
        if "COUNT(CASE" in sql:
            self.engine.log.append(("summary", None))
            return SnapshotResult(self.engine.summary)
        if "NOT IN" in sql:
            # The rows of batches whose IDs are among the parameters are left out.
            self.engine.log.append(("delta", sql))
            known = set(parameters)
            return SnapshotResult(
                [_full(r) for r in self.engine.rows if _full(r)[2] not in known]
            )
        low, high = (
            date.fromisoformat(parameters[-2]),
            date.fromisoformat(parameters[-1]),
        )
        self.engine.log.append(("read", sql))
        rows = [_full(r) for r in self.engine.rows if low <= r[2] < high]
        return SnapshotResult(rows)


class SnapshotEngine:
    def __init__(self, summary, rows=SNAPSHOT_ROWS):
        self.log = []
        self.summary = summary
        self.rows = rows

    def connect(self):
        return SnapshotConnection(self)


# (rows in the window, rows outside it, fraud in the window, checksum, late rows outside it)
SUMMARY = (3, 7, 1, 123456, 4)


def test_snapshot_starts_before_any_reader_and_returns_rows_without_the_checksum():
    engine = SnapshotEngine(SUMMARY)
    rows, counts = rds_reads.read_training_snapshot(engine)

    assert sorted(rows["order_id"]) == ["a", "b", "d"]
    assert "row_checksum" not in rows.columns
    assert counts == {"excluded_date_rows": 7, "excluded_late_rows": 4}
    steps = [step for step, _ in engine.log]
    assert steps.index("snapshot") < steps.index("read")
    assert steps.count("summary") == 1
    assert ("options", {"isolation_level": "REPEATABLE READ"}) in engine.log
    assert all("AS row_checksum" in sql for step, sql in engine.log if step == "read")


def test_snapshot_stops_when_a_returned_order_value_differs_from_the_snapshot():
    # The database's own summary is the same before and after, but one reader saw a
    # temporarily changed order value, so its row checksum is not the snapshot's.
    changed_value = [
        row[:4] + (row[4] + 1 if row[1] == "b" else row[4],) for row in SNAPSHOT_ROWS
    ]
    with pytest.raises(ValueError, match="changed while they were read"):
        rds_reads.read_training_snapshot(SnapshotEngine(SUMMARY, changed_value))


def test_snapshot_stops_when_the_rows_read_do_not_match_the_summary():
    with pytest.raises(ValueError, match="changed while they were read"):
        rds_reads.read_training_snapshot(SnapshotEngine((4, 7, 1, 123456, 4)))
    with pytest.raises(ValueError, match="changed while they were read"):
        rds_reads.read_training_snapshot(SnapshotEngine((3, 7, 5, 123456, 4)))


def _reads(engine):
    return [step for step, _ in engine.log].count("read")


def test_the_saved_rows_are_used_only_for_the_summary_they_were_saved_for(tmp_path):
    first = SnapshotEngine(SUMMARY)
    rows, _ = rds_reads.read_training_snapshot(first, cache_dir=tmp_path)
    assert rows.attrs["source"] == "database" and _reads(first) > 0

    again = SnapshotEngine(SUMMARY)
    cached, counts = rds_reads.read_training_snapshot(again, cache_dir=tmp_path)
    assert cached.attrs["source"] == "local copy"
    assert _reads(again) == 0
    pd.testing.assert_frame_equal(cached, rows, check_like=False)
    assert counts == {"excluded_date_rows": 7, "excluded_late_rows": 4}

    # The database now holds different rows: same count and fraud, other checksum.
    moved = (3, 7, 1, 123999, 4)
    changed = [r[:4] + (r[4] + (543 if r[1] == "b" else 0),) for r in SNAPSHOT_ROWS]
    other = SnapshotEngine(moved, changed)
    fresh, _ = rds_reads.read_training_snapshot(other, cache_dir=tmp_path)
    assert fresh.attrs["source"] == "database" and _reads(other) > 0

    # The copy was saved again for the new summary, and the old summary no longer hits.
    old_again = SnapshotEngine(SUMMARY)
    rds_reads.read_training_snapshot(old_again, cache_dir=tmp_path)
    assert _reads(old_again) > 0


def test_a_damaged_saved_copy_is_ignored(tmp_path):
    rds_reads.read_training_snapshot(SnapshotEngine(SUMMARY), cache_dir=tmp_path)
    with (tmp_path / "training_rows.pkl").open("ab") as file:
        file.write(b"damage")

    engine = SnapshotEngine(SUMMARY)
    rows, _ = rds_reads.read_training_snapshot(engine, cache_dir=tmp_path)
    assert rows.attrs["source"] == "database" and _reads(engine) > 0


def test_a_saved_copy_that_does_not_match_its_summary_is_cleared_and_read_again(
    tmp_path,
):
    policy = rds_reads.load_policy()
    key = rds_reads._cache_key(SUMMARY, policy.train_start, policy.validation_start)
    short = pd.DataFrame(
        [_full(r) for r in SNAPSHOT_ROWS[:2]], columns=SNAPSHOT_COLUMNS
    )
    rds_reads._write_cache(tmp_path, key, short)

    engine = SnapshotEngine(SUMMARY)
    rows, _ = rds_reads.read_training_snapshot(engine, cache_dir=tmp_path)
    assert len(rows) == 3 and rows.attrs["source"] == "database"
    assert _reads(engine) > 0


def test_no_folder_means_no_saved_copy(tmp_path):
    rds_reads.read_training_snapshot(SnapshotEngine(SUMMARY))
    assert list(tmp_path.iterdir()) == []


def test_a_copy_whose_row_checksums_do_not_add_up_is_not_used(tmp_path):
    # Saved for this exact summary and with a valid digest, but one row's checksum
    # differs, as if the copy held a value the database no longer has.
    policy = rds_reads.load_policy()
    key = rds_reads._cache_key(SUMMARY, policy.train_start, policy.validation_start)
    rows = [_full(r) for r in SNAPSHOT_ROWS]
    rows[0] = rows[0][:-1] + (rows[0][-1] + 7,)
    rds_reads._write_cache(tmp_path, key, pd.DataFrame(rows, columns=SNAPSHOT_COLUMNS))

    engine = SnapshotEngine(SUMMARY)
    fresh, _ = rds_reads.read_training_snapshot(engine, cache_dir=tmp_path)
    assert fresh.attrs["source"] == "database" and _reads(engine) > 0
    # The read saved a good copy in its place.
    again = SnapshotEngine(SUMMARY)
    rds_reads.read_training_snapshot(again, cache_dir=tmp_path)
    assert _reads(again) == 0


def test_a_copy_that_cannot_be_unpickled_is_ignored(tmp_path):
    import hashlib
    import json

    policy = rds_reads.load_policy()
    key = rds_reads._cache_key(SUMMARY, policy.train_start, policy.validation_start)
    data = b"not a pickle"
    (tmp_path / "training_rows.pkl").write_bytes(data)
    (tmp_path / "training_rows.json").write_text(
        json.dumps({"key": key, "sha256": hashlib.sha256(data).hexdigest()})
    )
    engine = SnapshotEngine(SUMMARY)
    rows, _ = rds_reads.read_training_snapshot(engine, cache_dir=tmp_path)
    assert rows.attrs["source"] == "database" and _reads(engine) > 0


VALIDATION_ROWS = [
    ("PK", "v1", date(2023, 4, 1), 0, 100),
    ("MY", "v2", date(2023, 4, 5), 1, 200),
]


def test_the_validation_window_is_checked_and_saved_beside_the_training_window(
    tmp_path,
):
    summary = (2, 5, 1, 300, 0)

    def read(engine):
        return rds_reads.read_labelled_orders(
            engine, purpose="validation", include_customers=False, cache_dir=tmp_path
        )

    first = SnapshotEngine(summary, VALIDATION_ROWS)
    rows = read(first)
    assert rows.attrs["source"] == "database" and _reads(first) > 0
    assert "row_checksum" not in rows.columns
    assert (tmp_path / "validation_rows.pkl").exists()

    # The training copy lives beside it and does not clash.
    rds_reads.read_training_snapshot(SnapshotEngine(SUMMARY), cache_dir=tmp_path)
    assert (tmp_path / "training_rows.pkl").exists()

    again = SnapshotEngine(summary, VALIDATION_ROWS)
    cached = read(again)
    assert cached.attrs["source"] == "local copy" and _reads(again) == 0
    pd.testing.assert_frame_equal(cached, rows)

    changed = [r[:4] + (r[4] + (5 if r[1] == "v1" else 0),) for r in VALIDATION_ROWS]
    # With no saved copy to use, rows whose checksums differ from the summary are refused.
    with pytest.raises(ValueError, match="validation rows changed"):
        rds_reads.read_labelled_orders(
            SnapshotEngine(summary, changed),
            purpose="validation",
            include_customers=False,
            cache_dir=tmp_path / "empty",
        )


NEW_BATCH_ROWS = [
    ("PK", "n1", date(2023, 1, 5), 1, 777, "new"),
    ("MY", "n2", date(2023, 1, 6), 0, 888, "new"),
]
WITH_NEW_BATCH = (3 + 2, 7, 1 + 1, 123456 + 777 + 888, 4)


def _delta_reads(engine):
    return [step for step, _ in engine.log].count("delta")


def test_the_rows_of_a_new_batch_are_added_to_the_saved_rows_without_a_full_read(
    tmp_path,
):
    rds_reads.read_training_snapshot(SnapshotEngine(SUMMARY), cache_dir=tmp_path)

    grown = SnapshotEngine(WITH_NEW_BATCH, SNAPSHOT_ROWS + NEW_BATCH_ROWS)
    rows, _ = rds_reads.read_training_snapshot(grown, cache_dir=tmp_path)
    assert rows.attrs["source"] == "local copy and new rows"
    assert _reads(grown) == 0 and _delta_reads(grown) == 1
    assert "row_checksum" not in rows.columns

    fresh, _ = rds_reads.read_training_snapshot(
        SnapshotEngine(WITH_NEW_BATCH, SNAPSHOT_ROWS + NEW_BATCH_ROWS)
    )
    pd.testing.assert_frame_equal(rows, fresh)

    # The copy was saved again for the larger window, so the next run needs nothing.
    again = SnapshotEngine(WITH_NEW_BATCH, SNAPSHOT_ROWS + NEW_BATCH_ROWS)
    cached, _ = rds_reads.read_training_snapshot(again, cache_dir=tmp_path)
    assert cached.attrs["source"] == "local copy"
    assert _reads(again) == 0 and _delta_reads(again) == 0


def test_an_edited_stored_row_is_not_hidden_by_adding_new_batch_rows(tmp_path):
    rds_reads.read_training_snapshot(SnapshotEngine(SUMMARY), cache_dir=tmp_path)

    edited = [r[:4] + (r[4] + (543 if r[1] == "b" else 0),) for r in SNAPSHOT_ROWS]
    summary = (3 + 2, 7, 1 + 1, 123456 + 543 + 777 + 888, 4)
    engine = SnapshotEngine(summary, edited + NEW_BATCH_ROWS)
    rows, _ = rds_reads.read_training_snapshot(engine, cache_dir=tmp_path)
    assert rows.attrs["source"] == "database" and _reads(engine) > 0
    assert sorted(rows["order_id"]) == ["a", "b", "d", "n1", "n2"]


def test_a_label_that_arrives_late_for_a_stored_batch_means_a_full_read(tmp_path):
    rds_reads.read_training_snapshot(SnapshotEngine(SUMMARY), cache_dir=tmp_path)

    late = ("PK", "late1", date(2023, 1, 7), 1, 999)
    summary = (3 + 1, 7, 1 + 1, 123456 + 999, 4)
    engine = SnapshotEngine(summary, SNAPSHOT_ROWS + [late])
    rows, _ = rds_reads.read_training_snapshot(engine, cache_dir=tmp_path)
    assert rows.attrs["source"] == "database" and _reads(engine) > 0
    assert "late1" in set(rows["order_id"])


def test_saved_rows_for_another_window_are_not_a_starting_point(tmp_path):
    rds_reads.read_training_snapshot(SnapshotEngine(SUMMARY), cache_dir=tmp_path)
    meta = tmp_path / "training_rows.json"
    text = meta.read_text(encoding="utf-8").replace("2022-11-12", "2022-11-13")
    meta.write_text(text, encoding="utf-8")

    grown = SnapshotEngine(WITH_NEW_BATCH, SNAPSHOT_ROWS + NEW_BATCH_ROWS)
    rows, _ = rds_reads.read_training_snapshot(grown, cache_dir=tmp_path)
    assert rows.attrs["source"] == "database"
    assert _delta_reads(grown) == 0
