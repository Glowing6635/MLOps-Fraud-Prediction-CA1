"""Read labelled orders from the team database for training, validation and analysis.

Each order comes with its label and the customer's latest row loaded at or before
the order's batch, so a customer row from a later batch never supplies values to an
earlier order (issue #20). An order whose customer has no such row gets empty
customer values.

Values come back as the driver gives them: money as `Decimal`, `order_date` as a
date, and `is_fraud` as 0, 1 or None, where None means the source label was not
0 or 1. Training code converts the types it needs and drops or handles None labels.
"Latest" follows loading order, so batches must be loaded in the order they arrived.

Windowed reads follow the #6 split policy. The release snapshot is available only
after holdout unlock. Reads return cleaned values and keep the original `raw_`
values in the database for audits.
"""

import hashlib
import json
import os
import pickle
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from functools import partial
from itertools import pairwise
from pathlib import Path

import pandas as pd
from sqlalchemy import Connection, Engine

from mlops_fraud_prediction_ca1.splitting import (
    SplitPolicy,
    load_policy,
    require_release_policy,
    sql_date_predicate,
)

_QUERY = """
SELECT
    o.country_code, o.order_id, o.batch_id, o.collect_type, o.payment_method,
    o.order_value, o.num_items_ordered, o.refund_value, o.order_date,
    l.customer_id, l.is_fraud,
    c.batch_id AS customer_batch_id, c.mobile_verified, c.num_orders_last_50days,
    c.num_cancelled_orders_last_50days, c.num_refund_orders_last_50days,
    c.total_payment_last_50days, c.num_associated_customers, c.first_order_datetime
FROM orders o
JOIN batches ob ON ob.batch_id = o.batch_id
JOIN labels l ON l.country_code = o.country_code AND l.order_id = o.order_id
LEFT JOIN customers c ON c.customer_id = l.customer_id AND c.batch_id = (
    SELECT c2.batch_id
    FROM customers c2
    JOIN batches cb ON cb.batch_id = c2.batch_id
    WHERE c2.customer_id = l.customer_id AND cb.batch_seq <= ob.batch_seq
    ORDER BY cb.batch_seq DESC
    LIMIT 1
)
WHERE {predicate}
ORDER BY o.order_date, o.country_code, o.order_id
"""
_ORDER_ONLY_QUERY = """
SELECT
    o.country_code, o.order_id, o.batch_id, o.collect_type, o.payment_method,
    o.order_value, o.num_items_ordered, o.order_date,
    l.customer_id, l.is_fraud
FROM orders o
JOIN labels l ON l.country_code = o.country_code AND l.order_id = o.order_id
WHERE {predicate}
ORDER BY o.order_date, o.country_code, o.order_id
"""


_ORDER_BY = "ORDER BY o.order_date, o.country_code, o.order_id"
_SORT_COLUMNS = ["order_date", "country_code", "order_id"]
# A checksum of one order row over every column the training reads. The snapshot
# summary adds it up in the database, and each parallel read returns it with its rows,
# so the two sums can be compared.
_ROW_CHECKSUM = """CRC32(CONCAT_WS('|',
        IFNULL(o.country_code, '~'), IFNULL(o.order_id, '~'), IFNULL(o.batch_id, '~'),
        IFNULL(o.collect_type, '~'), IFNULL(o.payment_method, '~'),
        IFNULL(o.order_value, '~'), IFNULL(o.num_items_ordered, '~'),
        IFNULL(o.order_date, '~'), IFNULL(l.customer_id, '~'), IFNULL(l.is_fraud, '~')
    ))"""
_CHECKED_QUERY = _ORDER_ONLY_QUERY.replace(
    "l.customer_id, l.is_fraud\nFROM",
    f"l.customer_id, l.is_fraud,\n    {_ROW_CHECKSUM} AS row_checksum\nFROM",
)
_SNAPSHOT_SUMMARY = f"""
SELECT
    COUNT(CASE WHEN {{predicate}} THEN 1 END),
    COUNT(CASE WHEN NOT ({{predicate}}) THEN 1 END),
    COALESCE(SUM(CASE WHEN {{predicate}} THEN l.is_fraud END), 0),
    COALESCE(SUM(CASE WHEN {{predicate}} THEN {_ROW_CHECKSUM} END), 0),
    COUNT(CASE WHEN NOT ({{predicate}}) AND o.order_date >= %s THEN 1 END)
FROM orders o
JOIN labels l ON l.country_code = o.country_code AND l.order_id = o.order_id
"""
# Connections that read one window at once; 8 read the 721,353 training rows in about
# 21 s from Singapore to us-east-1, against 80 to 156 s for one.
_READ_CONNECTIONS = {"train": 8, "validation": 2}
_WINDOW_PURPOSES = ("train", "validation")


def read_labelled_orders(
    engine: Engine,
    *,
    purpose: str = "analysis",
    config_path: str | Path | None = None,
    include_customers: bool = True,
    cache_dir: Path | None = None,
) -> pd.DataFrame:
    """Labelled orders allowed for `purpose`, with the customer values known at their batch.

    `purpose` and `config_path` mean what they mean in `splitting.split_orders`:
    "train", "validation" or "analysis", and "final_evaluation" only when the
    configuration enables it. Set `include_customers=False` for non-exploratory
    training/retraining to skip the per-row customer snapshot subquery. A "train" or
    "validation" read without customers is fetched over several connections at once
    (`read_in_parallel`), with the same rows in the same order. With `cache_dir`, such
    a read is checked against a snapshot of the database and kept there as a copy, as
    `read_training_snapshot` does for the training window, and only for the default
    configuration.
    """
    predicate, parameters = sql_date_predicate(purpose=purpose, config_path=config_path)
    if (
        cache_dir is not None
        and config_path is None
        and not include_customers
        and purpose in _WINDOW_PURPOSES
    ):
        return _read_checked_window(engine, purpose, cache_dir)[0]
    if not include_customers and purpose in _WINDOW_PURPOSES:
        start, end = _window(load_policy(config_path), purpose)
        return read_in_parallel(
            engine, predicate, parameters, start, end, chunks=_READ_CONNECTIONS[purpose]
        )
    with engine.connect() as connection:
        return _read(
            connection, predicate, parameters, include_customers=include_customers
        )


def _read(
    connection: Connection,
    predicate: str,
    parameters: tuple,
    *,
    include_customers: bool = True,
    ordered: bool = True,
    checksum: bool = False,
) -> pd.DataFrame:
    sql = _QUERY if include_customers else _ORDER_ONLY_QUERY
    if checksum and not include_customers:
        sql = _CHECKED_QUERY
    sql = sql.format(predicate=predicate)
    if not ordered:
        sql = sql.replace(_ORDER_BY, "")
    result = connection.exec_driver_sql(sql, parameters)
    return pd.DataFrame(result.fetchall(), columns=list(result.keys()))


def _window(policy, purpose: str) -> tuple[date, date]:
    if purpose == "train":
        return policy.train_start, policy.validation_start
    return policy.validation_start, policy.test_start


def chunk_edges(start: date, end: date, chunks: int) -> list[date]:
    """Cut-offs that split `[start, end)` into at most `chunks` non-empty day ranges."""
    days = (end - start).days
    chunks = max(1, min(chunks, days))
    edges = [
        start + timedelta(days=round(days * i / chunks)) for i in range(chunks + 1)
    ]
    return sorted(set(edges))


def read_in_parallel(
    engine: Engine,
    predicate: str,
    parameters: tuple,
    start: date,
    end: date,
    *,
    chunks: int = _READ_CONNECTIONS["train"],
    checksum: bool = False,
) -> pd.DataFrame:
    """The `_ORDER_ONLY_QUERY` rows in `[start, end)`, read as date ranges over parallel connections.

    The team database is often far from the laptop, where one connection's throughput
    sets the time (D27-01). The ranges don't overlap and together cover `[start, end)`,
    and the result is sorted as the query's `ORDER BY` sorts it. With `checksum`, each
    row also carries `row_checksum`, computed by the database as it read the row.
    """
    edges = chunk_edges(start, end, chunks)
    ranges = list(pairwise(edges))

    def fetch(bounds: tuple[date, date]) -> pd.DataFrame:
        clause = f"({predicate}) AND order_date >= %s AND order_date < %s"
        with engine.connect() as connection:
            return _read(
                connection,
                clause,
                (*parameters, bounds[0].isoformat(), bounds[1].isoformat()),
                include_customers=False,
                ordered=False,
                checksum=checksum,
            )

    with ThreadPoolExecutor(len(ranges)) as pool:
        frames = list(pool.map(fetch, ranges))
    rows = pd.concat(
        [f for f in frames if not f.empty] or frames[:1], ignore_index=True
    )
    return rows.sort_values(_SORT_COLUMNS, ignore_index=True)


def _summary(connection, predicate: str, parameters: tuple, validation_start: str):
    """Rows in the training window, rows outside it, the window's fraud count and a
    checksum of its rows, and the late rows outside it, as one tuple of integers."""
    row = connection.exec_driver_sql(
        _SNAPSHOT_SUMMARY.format(predicate=predicate),
        (*parameters,) * 5 + (validation_start,),
    ).one()
    return tuple(int(value) for value in row)


_CACHE_VERSION = 2
# The columns the training reads, which the row checksum covers and a saved copy holds.
_TRAINING_COLUMNS = [
    "country_code",
    "order_id",
    "batch_id",
    "collect_type",
    "payment_method",
    "order_value",
    "num_items_ordered",
    "order_date",
    "customer_id",
    "is_fraud",
]
_CACHE_NAMES = {"train": "training", "validation": "validation"}


def _cache_files(name: str) -> tuple[str, str]:
    return f"{name}_rows.pkl", f"{name}_rows.json"


def _cache_key(summary: tuple, start: date, end: date) -> dict:
    return {
        "version": _CACHE_VERSION,
        "window": [start.isoformat(), end.isoformat()],
        "columns": _TRAINING_COLUMNS,
        "rows": summary[0],
        "fraud": summary[2],
        "checksum": summary[3],
    }


def _read_cache(
    directory: Path, key: dict, name: str = "training"
) -> pd.DataFrame | None:
    """The saved rows, with their `row_checksum` column, only when they were saved for
    exactly this `key` and the file is the one that was written. Any problem reading
    the copy means there is no copy."""
    rows_file, meta_file = _cache_files(name)
    try:
        meta = json.loads((directory / meta_file).read_text(encoding="utf-8"))
        data = (directory / rows_file).read_bytes()
        if (
            meta.get("key") != key
            or meta.get("sha256") != hashlib.sha256(data).hexdigest()
        ):
            return None
        # A file this module wrote into a private folder, checked against its digest.
        rows = pickle.loads(data)
    except Exception:  # noqa: BLE001 - an unreadable copy falls back to the database
        return None
    if not isinstance(rows, pd.DataFrame) or list(rows.columns) != [
        *_TRAINING_COLUMNS,
        "row_checksum",
    ]:
        return None
    return rows


def _write_cache(
    directory: Path, key: dict, rows: pd.DataFrame, name: str = "training"
) -> None:
    """Save the rows, with their `row_checksum` column, and their key. A failure to
    save never fails the batch."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        data = pickle.dumps(rows, protocol=pickle.HIGHEST_PROTOCOL)
        meta = {"key": key, "sha256": hashlib.sha256(data).hexdigest()}
        rows_file, meta_file = _cache_files(name)
        for file_name, content in (
            (rows_file, data),
            (meta_file, json.dumps(meta).encode("utf-8")),
        ):
            temporary = directory / f"{file_name}.tmp"
            temporary.write_bytes(content)
            os.replace(temporary, directory / file_name)
    except Exception:  # noqa: BLE001 - the batch goes on without a saved copy
        return


def _read_basis(directory: Path, key: dict, name: str) -> pd.DataFrame | None:
    """The saved rows for the same window and columns, whatever summary they were saved
    for, when the file is the one that was written. They are the starting point for
    adding the rows of new batches. Any problem reading the copy means there is none."""
    rows_file, meta_file = _cache_files(name)
    try:
        meta = json.loads((directory / meta_file).read_text(encoding="utf-8"))
        saved = meta.get("key", {})
        if any(
            saved.get(item) != key[item] for item in ("version", "window", "columns")
        ):
            return None
        data = (directory / rows_file).read_bytes()
        if meta.get("sha256") != hashlib.sha256(data).hexdigest():
            return None
        rows = pickle.loads(data)
    except Exception:  # noqa: BLE001 - an unreadable copy falls back to the database
        return None
    if not isinstance(rows, pd.DataFrame) or list(rows.columns) != [
        *_TRAINING_COLUMNS,
        "row_checksum",
    ]:
        return None
    return rows


def _with_new_batches(
    engine: Engine,
    basis: pd.DataFrame,
    predicate: str,
    parameters: tuple,
    summary: tuple,
) -> pd.DataFrame | None:
    """The saved rows plus the window's rows from batches the copy has none of, but only
    when together they add up to the snapshot summary. A later batch adds orders and
    labels and never changes a stored row, so this is usually all that changed. If
    anything else changed, such as a label for a stored order or an edited value, the
    totals differ and there is no result, which means a full read."""
    known = sorted(set(basis["batch_id"].fillna("~")))
    if not known:
        return None
    clause = f"({predicate}) AND IFNULL(o.batch_id, '~') NOT IN ({', '.join(['%s'] * len(known))})"
    with engine.connect() as connection:
        new = _read(
            connection,
            clause,
            (*parameters, *known),
            include_customers=False,
            ordered=False,
            checksum=True,
        )
    # An empty frame would turn the saved columns into plain objects.
    frames = [basis] if new.empty else [basis, new]
    rows = pd.concat(frames, ignore_index=True).sort_values(
        _SORT_COLUMNS, ignore_index=True
    )
    return rows if _adds_up(rows, summary) else None


def _read_checked_window(
    engine: Engine, purpose: str, cache_dir: Path | None
) -> tuple[pd.DataFrame, tuple]:
    """The rows of the training or validation window read over parallel connections and
    checked against a snapshot summary, or taken from a saved copy that matches it.

    The snapshot starts first, before any reader, and summarises the window's rows.
    Each reader returns the checksum of every row it read, and their sum must equal
    the snapshot's (D27-02). With `cache_dir`, a copy saved for this window, these
    columns and this summary is used instead of reading, if its own rows add up to the
    summary (D27-03). Returns the rows without the checksum column, and the summary.
    """
    predicate, parameters = sql_date_predicate(purpose=purpose)
    policy = load_policy()
    window = _window(policy, purpose)
    summary_start = policy.validation_start.isoformat()
    name = _CACHE_NAMES[purpose]
    read_all = partial(
        read_in_parallel,
        engine,
        predicate,
        parameters,
        *window,
        chunks=_READ_CONNECTIONS[purpose],
        checksum=True,
    )
    rows = None
    source = "database"
    seconds = None
    with engine.connect() as conn:
        conn.execution_options(isolation_level="REPEATABLE READ")
        with conn.begin():
            conn.exec_driver_sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")
            if cache_dir is not None and (cache_dir / _cache_files(name)[1]).exists():
                started = time.perf_counter()
                before = _summary(conn, predicate, parameters, summary_start)
                seconds = time.perf_counter() - started
                key = _cache_key(before, *window)
                saved = _read_cache(cache_dir, key, name)
                if saved is not None and _adds_up(saved, before):
                    rows, source = saved, "local copy"
                else:
                    basis = _read_basis(cache_dir, key, name)
                    if basis is not None:
                        rows = _with_new_batches(
                            engine, basis, predicate, parameters, before
                        )
                        if rows is not None:
                            source = "local copy and new rows"
            if rows is None:
                with ThreadPoolExecutor(1) as pool:
                    pending = pool.submit(read_all)
                    if seconds is None:
                        started = time.perf_counter()
                        before = _summary(conn, predicate, parameters, summary_start)
                        seconds = time.perf_counter() - started
                    rows = pending.result()
    if source == "database" and not _adds_up(rows, before):
        raise ValueError(
            f"The {purpose} rows changed while they were read. Run the batch again."
        )
    if source != "local copy" and cache_dir is not None:
        _write_cache(cache_dir, _cache_key(before, *window), rows, name)
    rows = rows.drop(columns="row_checksum")
    rows.attrs["source"] = source
    rows.attrs["fingerprint_seconds"] = seconds
    return rows, before


def read_training_snapshot(
    engine: Engine,
    *,
    include_customers: bool = False,
    cache_dir: Path | None = None,
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Read training rows and aggregate date exclusions as of one database state.

    With customers, the rows and the counts come from one REPEATABLE READ snapshot.
    Without them, the rows come over parallel connections, and InnoDB cannot share
    one read view between connections. So `_read_checked_window` takes the snapshot
    first, before any reader starts, and summarises the rows: their count, fraud
    count and a checksum over every column the training reads. Each reader returns
    the same checksum for each row it read, and the sum of those must equal the
    snapshot's. If the count, the fraud count or the checksum differs, a load or an
    edit changed the rows while they were read, and the read stops. A checksum is a
    32-bit hash per row, so a change that leaves it equal would not show, which is
    very unlikely.

    With `cache_dir`, the rows of the last full read are kept there, each with the
    checksum the database computed for it, and used when they still match the
    snapshot (see `_read_checked_window`). A missing, stale or unreadable copy means
    a normal read, which saves a new copy. `rows.attrs["source"]` says which
    happened, and `rows.attrs["fingerprint_seconds"]` how long the summary took.
    """
    if not include_customers:
        rows, before = _read_checked_window(engine, "train", cache_dir)
        _, excluded, _, _, late = before
        return rows, {"excluded_date_rows": excluded, "excluded_late_rows": late}
    predicate, parameters = sql_date_predicate(purpose="train")
    validation_start = load_policy().validation_start.isoformat()
    with engine.connect() as conn:
        conn.execution_options(isolation_level="REPEATABLE READ")
        with conn.begin():
            conn.exec_driver_sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")
            rows = _read(conn, predicate, parameters, include_customers=True)
            before = _summary(conn, predicate, parameters, validation_start)
    _, excluded, _, _, late = before
    rows.attrs["source"] = "database"
    return rows, {"excluded_date_rows": excluded, "excluded_late_rows": late}


def _adds_up(rows: pd.DataFrame, summary: tuple) -> bool:
    """Whether `rows`, with their `row_checksum` column, match the snapshot summary's
    row count, fraud count and checksum."""
    in_window, _, fraud, checksum, _ = summary
    return (
        len(rows) == in_window
        and int(rows["is_fraud"].sum()) == fraud
        and int(rows["row_checksum"].sum()) == checksum
    )


def read_release_snapshot(
    engine: Engine, *, expected_policy: SplitPolicy
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Read every eligible dated order from one unlocked repeatable-read snapshot."""
    policy = require_release_policy()
    if policy != expected_policy:
        raise ValueError(
            "The split policy changed after #23 verification. Retry release."
        )
    predicate = "order_date IS NOT NULL AND order_date >= %s"
    parameters = (policy.train_start.isoformat(),)
    with engine.connect() as conn:
        conn.execution_options(isolation_level="REPEATABLE READ")
        with conn.begin():
            rows = _read(conn, predicate, parameters, include_customers=False)
            count, excluded, _, _, late = _summary(
                conn, predicate, parameters, policy.validation_start.isoformat()
            )
    if count != len(rows):
        raise ValueError("Release snapshot row count does not match its rows.")
    return rows, {"excluded_date_rows": excluded, "excluded_late_rows": late}
