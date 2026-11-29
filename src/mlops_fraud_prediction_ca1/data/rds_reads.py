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

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path

import pandas as pd
from sqlalchemy import Connection, Engine

from mlops_fraud_prediction_ca1.modeling.splitting import (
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
) -> pd.DataFrame:
    """Labelled orders allowed for `purpose`, with the customer values known at their batch.

    `purpose` and `config_path` mean what they mean in `splitting.split_orders`:
    "train", "validation" or "analysis", and "final_evaluation" only when the
    configuration enables it. Set `include_customers=False` for non-exploratory
    training/retraining to skip the per-row customer snapshot subquery. A "train" or
    "validation" read without customers is fetched over several connections at once
    (`read_in_parallel`), with the same rows in the same order.
    """
    predicate, parameters = sql_date_predicate(purpose=purpose, config_path=config_path)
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


def read_training_snapshot(
    engine: Engine, *, include_customers: bool = False
) -> tuple[pd.DataFrame, dict[str, int]]:
    """Read training rows and aggregate date exclusions as of one database state.

    With customers, the rows and the counts come from one REPEATABLE READ snapshot.
    Without them, the rows come over parallel connections, and InnoDB cannot share
    one read view between connections. So the snapshot is taken first, before any
    reader starts, and it summarises the rows: their count, fraud count and a
    checksum over every column the training reads. Each reader returns the same
    checksum for each row it read, and the sum of those must equal the snapshot's.
    If the count, the fraud count or the checksum differs, a load or an edit changed
    the rows while they were read, and the read stops. A checksum is a 32-bit hash
    per row, so a change that leaves it equal would not show, which is very unlikely.
    """
    predicate, parameters = sql_date_predicate(purpose="train")
    policy = load_policy()
    validation_start = policy.validation_start.isoformat()
    with engine.connect() as conn:
        conn.execution_options(isolation_level="REPEATABLE READ")
        with conn.begin():
            conn.exec_driver_sql("START TRANSACTION WITH CONSISTENT SNAPSHOT")
            if include_customers:
                rows = _read(conn, predicate, parameters, include_customers=True)
                before = _summary(conn, predicate, parameters, validation_start)
            else:
                with ThreadPoolExecutor(1) as pool:
                    pending = pool.submit(
                        read_in_parallel,
                        engine,
                        predicate,
                        parameters,
                        policy.train_start,
                        policy.validation_start,
                        checksum=True,
                    )
                    before = _summary(conn, predicate, parameters, validation_start)
                    rows = pending.result()
    in_window, excluded, fraud, fingerprint, late = before
    if not include_customers:
        read_checksum = int(rows["row_checksum"].sum())
        rows = rows.drop(columns="row_checksum")
        if (
            in_window != len(rows)
            or fraud != int(rows["is_fraud"].sum())
            or fingerprint != read_checksum
        ):
            raise ValueError(
                "The training rows changed while they were read. Run the batch again."
            )
    return rows, {"excluded_date_rows": excluded, "excluded_late_rows": late}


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
