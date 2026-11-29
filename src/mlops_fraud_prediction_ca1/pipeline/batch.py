"""The one-command batch pipeline (issue #27): load a batch, retrain and report, within 3 minutes.

`uv run run-batch <customers URL> <orders URL> <labels URL>` uses the frozen
comparison inputs configured in the environment (see docs/retraining.md).
Before any work it prints the database and MLflow experiment it will use, and a new
`etl_run_id` that tags every MLflow run it logs. It then runs five stages in order,
printing each one's wall-clock time against its budget in D27-01 of
docs/decision-log.md:

1. Fetch and validate: verify the selected mode, frozen validation export and
   champion pins, then download and check the three batch files.
2. Clean and load: count each table's rows, then `loading.load_batch`.
3. Read training data: one labelled snapshot via `rds_reads.read_training_snapshot`.
4. Train and log: every candidate in `retrain.team_evaluation_inputs`, evaluated against
   the pinned registered champion through `retrain.retrain` and `training.train`.
5. Report: each table's rows before and after, the MLflow runs logged with this
   `etl_run_id`, and a link that lists them on the MLflow server.

A failed stage stops the run with exit status 1. The load is one transaction, so a
failure before it ends leaves the database as it was. After it, the batch stays
loaded, and running the command again is safe: it adds no rows and logs new runs.
"""

import argparse
import logging
import os
import sys
import time
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from urllib.parse import quote, urlsplit

import mlflow
from mlflow.exceptions import MlflowException
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from mlops_fraud_prediction_ca1.config import (
    SettingError,
    Settings,
    create_db_engine,
    load_settings,
)
from mlops_fraud_prediction_ca1.data.batch_files import BatchError, read_batch
from mlops_fraud_prediction_ca1.data.loading import load_batch
from mlops_fraud_prediction_ca1.data.rds_reads import read_training_snapshot
from mlops_fraud_prediction_ca1.modeling.retrain import (
    PreparedRelease,
    prepare_release,
    retrain,
)
from mlops_fraud_prediction_ca1.modeling.retrain_inputs import build_inputs
from mlops_fraud_prediction_ca1.modeling.splitting import load_policy
from mlops_fraud_prediction_ca1.modeling.training import score_labelled_rows, train

# Each stage's wall-clock budget in seconds, from D27-01 of docs/decision-log.md.
# Change them only together with that entry.
_BUDGETS = {
    "Fetch and validate": 25,
    "Clean and load": 30,
    "Read training data": 15,
    "Train and log": 85,
    "Report": 15,
}
# The whole command's limit (issue #27). The 10 seconds the stages leave are for
# start-up and shutdown.
_COMMAND_LIMIT = 180
# A dead link fails after about 4 x 10 s plus 17 s of retry waits, not the
# downloader's default of about 4 x 30 s plus 17 s, so the run stops well within its limit.
_DOWNLOAD_TIMEOUT = 10
_TABLES = ("batches", "customers", "orders", "labels")


def _csv_url(value: str) -> str:
    try:
        url = urlsplit(value)
        if url.scheme in {"http", "https"} and url.hostname:
            return value
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("expected an absolute HTTP or HTTPS URL")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0], allow_abbrev=False
    )
    parser.add_argument(
        "--mode", choices=("evaluation", "release"), default="evaluation"
    )
    parser.add_argument(
        "--final-test-run-id", help="Completed #23 MLflow run for release mode"
    )
    for table in ("customers", "orders", "labels"):
        parser.add_argument(
            f"{table}_url", type=_csv_url, help=f"URL of the {table} CSV"
        )
    # parse_args would echo extra URLs and expose their signed query strings.
    args, extra = parser.parse_known_args(argv)
    if extra:
        parser.error("expected exactly three CSV URLs")
    if args.mode == "release" and not args.final_test_run_id:
        parser.error("--mode release requires --final-test-run-id")
    if args.mode == "evaluation" and args.final_test_run_id is not None:
        parser.error("--final-test-run-id requires --mode release")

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
    # MLflow prints an emoji when a run ends, which Windows cannot encode when piped.
    sys.stdout.reconfigure(errors="replace")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    started = time.perf_counter()
    engine = create_db_engine(settings)
    try:
        _run(
            engine,
            settings,
            (args.customers_url, args.orders_url, args.labels_url),
            etl_run_id,
            final_test_run_id=args.final_test_run_id,
        )
    except (BatchError, SQLAlchemyError, MlflowException, ValueError) as error:
        sys.stderr.write(f"Batch stopped: {error}\n")
        return 1
    finally:
        engine.dispose()
        seconds = time.perf_counter() - started
        over = "  OVER BUDGET" if seconds > _COMMAND_LIMIT else ""
        sys.stdout.write(f"Total: {seconds:.1f} s of {_COMMAND_LIMIT} s{over}\n")
    return 0


def _run(
    engine: Engine,
    settings: Settings,
    urls: tuple[str, str, str],
    etl_run_id: str,
    *,
    final_test_run_id: str | None = None,
) -> None:
    with _stage("Fetch and validate"):
        if mlflow.active_run() is not None or os.environ.get("MLFLOW_RUN_ID"):
            raise ValueError("Run-batch requires a fresh MLflow run for each fit.")
        mlflow.set_tracking_uri(settings.mlflow_tracking_uri)
        if final_test_run_id is None:
            if not load_policy().test_locked:
                raise ValueError(
                    "Batch evaluation requires the #6 test holdout to be locked."
                )
            inputs = build_inputs()
        else:
            inputs = prepare_release(build_inputs, final_test_run_id)
        batch = read_batch(*urls, timeout=_DOWNLOAD_TIMEOUT)
    sys.stdout.write(
        f"Batch {batch.batch_id}: {len(batch.customers)} customers,"
        f" {len(batch.orders)} orders, {len(batch.labels)} labels\n"
    )
    with _stage("Clean and load"):
        before = _count_rows(engine)
        load_batch(engine, batch)
    with _stage("Read training data"):
        train_snapshot = (
            inputs.read_snapshot(engine)
            if isinstance(inputs, PreparedRelease)
            else read_training_snapshot(engine)
        )
    with _stage("Train and log"):
        mlflow.set_experiment(settings.mlflow_experiment_name)
        # Keep the etl_run_id tag on every run: the report counts and links runs by it.
        report = retrain(
            inputs,
            batch_id=batch.batch_id,
            etl_run_id=etl_run_id,
            read_rows=lambda: train_snapshot,
            train_candidate=train,
            score_rows=score_labelled_rows,
            log=lambda message: sys.stdout.write(f"{message}\n"),
        )
        if report.exit_code:
            failed = ", ".join(sorted(report.failures))
            raise ValueError(f"Candidate retraining failed: {failed}")
    with _stage("Report"):
        after = _count_rows(engine)
        experiment = mlflow.get_experiment_by_name(settings.mlflow_experiment_name)
        run_filter = f"tags.etl_run_id = '{etl_run_id}'"
        runs = mlflow.search_runs(
            [experiment.experiment_id], run_filter, output_format="list"
        )
        sys.stdout.write("Rows per table, before and after:\n")
        for table in _TABLES:
            sys.stdout.write(f"  {table}: {before[table]} -> {after[table]}\n")
        sys.stdout.write(
            f"MLflow runs logged: {len(runs)}\n"
            f"MLflow runs: {settings.mlflow_tracking_uri.rstrip('/')}/#/experiments/"
            f"{experiment.experiment_id}?searchFilter={quote(run_filter)}\n"
        )


@contextmanager
def _stage(name: str) -> Iterator[None]:
    """Time one stage and print its time against its budget, and whether it failed."""
    start = time.perf_counter()
    outcome = "failed after "
    try:
        yield
        outcome = ""
    finally:
        seconds = time.perf_counter() - start
        over = "  OVER BUDGET" if seconds > _BUDGETS[name] else ""
        sys.stdout.write(
            f"{name}: {outcome}{seconds:.1f} s of {_BUDGETS[name]} s{over}\n"
        )


def _count_rows(engine: Engine) -> dict[str, int]:
    with engine.connect() as connection:
        return {
            table: connection.exec_driver_sql(f"SELECT COUNT(*) FROM {table}").scalar()
            for table in _TABLES
        }


if __name__ == "__main__":
    sys.exit(main())
