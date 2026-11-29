from types import SimpleNamespace
from unittest.mock import MagicMock

from sqlalchemy import inspect

from mlops_fraud_prediction_ca1.pipeline.rehearsal import build_valid_batch, write_batch
from mlops_fraud_prediction_ca1.pipeline.rehearsal_reset import rebuild

# The review_queue definition from #189, with both incoming foreign keys.
_REVIEW_QUEUE_DDL = """
CREATE TABLE IF NOT EXISTS review_queue (
    batch_id VARCHAR(64) COLLATE utf8mb4_bin NOT NULL,
    model_version INT UNSIGNED NOT NULL,
    country_code CHAR(2) NOT NULL,
    order_id VARCHAR(64) COLLATE utf8mb4_bin NOT NULL,
    order_date DATE NOT NULL,
    score DOUBLE NOT NULL,
    PRIMARY KEY (batch_id, model_version, country_code, order_id),
    KEY review_queue_order (country_code, order_id),
    CONSTRAINT review_queue_batch FOREIGN KEY (batch_id) REFERENCES batches (batch_id),
    CONSTRAINT review_queue_order FOREIGN KEY (country_code, order_id)
        REFERENCES orders (country_code, order_id)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4
"""


def test_rebuild_drops_populated_review_queue_before_its_parent_tables(
    database, tmp_path
):
    batch = build_valid_batch("rehearsal_a")
    folder = write_batch(batch, tmp_path / "generated")
    for table in ("customers", "orders", "labels"):
        (folder / f"{table}_{batch.batch_id}.csv").rename(
            tmp_path / f"{table}_base.csv"
        )

    queue_in_schema = inspect(database).has_table("review_queue")
    with database.begin() as connection:
        connection.exec_driver_sql(_REVIEW_QUEUE_DDL)
        connection.exec_driver_sql("INSERT INTO batches (batch_id) VALUES ('old')")
        connection.exec_driver_sql(
            "INSERT INTO orders (country_code, order_id, batch_id) "
            "VALUES ('MY', 'old-order', 'old')"
        )
        connection.exec_driver_sql(
            "INSERT INTO review_queue "
            "(batch_id, model_version, country_code, order_id, order_date, score) "
            "VALUES ('old', 1, 'MY', 'old-order', '2025-01-06', 0.75)"
        )

    client = MagicMock()
    client.get_experiment_by_name.return_value = SimpleNamespace(experiment_id="1")
    client.search_runs.return_value = []
    settings = SimpleNamespace(
        db_name="rehearsal_db", mlflow_experiment_name="rehearsal-exp"
    )
    result = rebuild(settings, {}, tmp_path, engine=database, client=client)

    assert result["loaded"] == {
        "customers": len(batch.customers),
        "orders": len(batch.orders),
        "labels": len(batch.labels),
    }
    assert result["rejected"] == {}
    assert inspect(database).has_table("review_queue") == queue_in_schema
    with database.connect() as connection:
        batches = connection.exec_driver_sql("SELECT batch_id FROM batches").scalars()
        assert list(batches) == ["base"]
        if queue_in_schema:
            assert (
                connection.exec_driver_sql(
                    "SELECT COUNT(*) FROM review_queue"
                ).scalar_one()
                == 0
            )
