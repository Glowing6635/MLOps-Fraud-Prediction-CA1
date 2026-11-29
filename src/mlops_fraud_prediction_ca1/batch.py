"""Load a batch from three CSV URLs and retrain on the locked evaluation split."""

import argparse
import logging
import sys
import uuid
from collections.abc import Sequence
from urllib.parse import urlsplit

from mlflow.exceptions import MlflowException
from sqlalchemy.exc import SQLAlchemyError

from . import config
from .batch_files import BatchError, read_batch
from .config import SettingError, load_settings
from .loading import load_batch
from .retrain import run_evaluation_mode
from .retrain_inputs import build_inputs
from .splitting import load_policy
from .training import score_labelled_rows, train


def _csv_url(value: str) -> str:
    try:
        url = urlsplit(value)
        if url.scheme in {"http", "https"} and url.hostname:
            return value
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("expected an absolute HTTP or HTTPS URL")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for table in ("customers", "orders", "labels"):
        parser.add_argument(
            f"{table}_url", type=_csv_url, help=f"URL of the {table} CSV"
        )
    # parse_args would echo extra URLs and expose their signed query strings.
    args, extra = parser.parse_known_args(argv)
    if extra:
        parser.error("expected exactly three CSV URLs")

    try:
        settings = load_settings()
    except SettingError as exc:
        sys.stderr.write(f"Configuration error: {exc}\n")
        return 1

    etl_run_id = uuid.uuid4().hex
    sys.stdout.write(
        f"Database host: {settings.db_host}\n"
        f"Database name: {settings.db_name}\n"
        f"MLflow experiment: {settings.mlflow_experiment_name}\n"
        f"ETL run ID: {etl_run_id}\n"
    )
    sys.stdout.flush()
    logging.basicConfig(level=logging.INFO)
    try:
        if not load_policy().test_locked:
            raise ValueError("run-batch requires the #6 holdout to remain locked.")
        batch = read_batch(
            args.customers_url, args.orders_url, args.labels_url, timeout=10
        )
        inputs = build_inputs()
        engine = config.create_db_engine(settings)
        try:
            loaded = load_batch(engine, batch)
            sys.stdout.write(
                f"Batch {loaded.batch_id}: loaded={loaded.loaded} "
                f"already_stored={loaded.already_stored} rejected={loaded.rejected}\n"
            )
            report = run_evaluation_mode(
                engine,
                inputs,
                batch_id=batch.batch_id,
                etl_run_id=etl_run_id,
                train_candidate=train,
                score_rows=score_labelled_rows,
            )
        finally:
            engine.dispose()
    except (
        BatchError,
        MlflowException,
        OSError,
        SQLAlchemyError,
        TypeError,
        ValueError,
    ) as exc:
        sys.stderr.write(f"Batch stopped: {exc}\n")
        return 1
    for name, result in report.results.items():
        sys.stdout.write(f"Logged {name}: {result['mlflow_run_id']}\n")
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
