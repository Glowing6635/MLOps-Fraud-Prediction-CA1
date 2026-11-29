"""The one-command batch pipeline (issue #27): load a batch, retrain and report, within 3 minutes.

`uv run run-batch <customers URL> <orders URL> <labels URL>` needs no other input.
Before any work it prints the database and MLflow experiment it will use, and a new
`etl_run_id` that tags every MLflow run it logs. It then runs five stages in order,
printing each one's wall-clock time against its budget in D27-01 of
docs/decision-log.md:

1. Fetch and validate: `batch_files.read_batch`.
2. Clean and load: count each table's rows, then `loading.load_batch`.
3. Read training data: the labelled training snapshot and validation window,
   through `rds_reads.read_training_snapshot` and `rds_reads.read_labelled_orders`.
4. Train and log: every candidate in `retrain.team_evaluation_inputs`, evaluated against
   the registered `fraud-candidate@champion` through `retrain.retrain` and `training.train`.
5. Report: each table's rows before and after, the MLflow runs logged with this
   `etl_run_id`, and a link that lists them on the MLflow server.

A failed stage stops the run with exit status 1. The load is one transaction, so a
failure before it ends leaves the database as it was. After it, the batch stays
loaded, and running the command again is safe: it adds no rows and logs new runs.
"""

import argparse
import hashlib
import json
import logging
import os
import shutil
import sys
import time
import uuid
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit

import mlflow
import mlflow.artifacts
import mlflow.sklearn
import pandas as pd
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from .batch_files import BatchError, read_batch
from .config import SettingError, Settings, create_db_engine, load_settings
from .loading import load_batch
from .rds_reads import read_labelled_orders, read_training_snapshot
from .retrain import champion_needs_history, retrain, team_evaluation_inputs
from .splitting import split_orders
from .top_k import K
from .training import score_labelled_rows, train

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
# Where the last full read of the training rows is kept (D27-02). The folder is under
# output/, which git ignores. TRAINING_CACHE_DIR names another folder, or "off".
_DEFAULT_CACHE_DIR = Path(__file__).resolve().parents[2] / "output" / "training-cache"


def _training_cache_dir() -> Path | None:
    value = (os.environ.get("TRAINING_CACHE_DIR") or "").strip()
    if value.lower() == "off":
        return None
    return Path(value) if value else _DEFAULT_CACHE_DIR


def _csv_url(value: str) -> str:
    try:
        url = urlsplit(value)
        if url.scheme in {"http", "https"} and url.hostname:
            return value
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("expected an absolute HTTP or HTTPS URL")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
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


def warm_cache(argv: Sequence[str] | None = None) -> int:
    """Save the training rows, the validation rows and the champion model on this computer.

    A batch run then reads them from the saved copies, which are checked against the
    database and the registry each time. Run it again whenever a batch run says it read
    from the database, or on a new computer.
    """
    argparse.ArgumentParser(
        description=(warm_cache.__doc__ or "").splitlines()[0]
    ).parse_args(argv)
    cache_dir = _training_cache_dir()
    if cache_dir is None:
        sys.stderr.write("TRAINING_CACHE_DIR is off, so there is nothing to save.\n")
        return 1
    try:
        settings = load_settings()
    except SettingError as exc:
        sys.stderr.write(f"Configuration error: {exc}\n")
        return 1
    sys.stdout.reconfigure(errors="replace")
    engine = create_db_engine(settings)
    try:
        rows, _ = read_training_snapshot(engine, cache_dir=cache_dir)
        sys.stdout.write(f"Training rows from the {rows.attrs['source']}\n")
        _labelled_orders(engine, "validation")
        _load_champion(settings)
    except (SQLAlchemyError, MlflowException, ValueError) as error:
        sys.stderr.write(f"Warm-up stopped: {error}\n")
        return 1
    finally:
        engine.dispose()
    sys.stdout.write(f"Saved copies are in {cache_dir}\n")
    return 0


def _run(
    engine: Engine, settings: Settings, urls: tuple[str, str, str], etl_run_id: str
) -> None:
    with _stage("Fetch and validate"):
        batch = read_batch(*urls, timeout=_DOWNLOAD_TIMEOUT)
    sys.stdout.write(
        f"Batch {batch.batch_id}: {len(batch.customers)} customers,"
        f" {len(batch.orders)} orders, {len(batch.labels)} labels\n"
    )
    with _stage("Clean and load"):
        before = _count_rows(engine)
        load_batch(engine, batch)
    # The reads are independent, and each waits mostly on the network. The champion
    # needs only the validation rows when it has no history features, so it is loaded
    # and scored while the training window is still being checked.
    with _stage("Read training data"), ThreadPoolExecutor(3) as pool:
        training_read = pool.submit(
            read_training_snapshot, engine, cache_dir=_training_cache_dir()
        )
        validation_read = pool.submit(_labelled_orders, engine, "validation")
        champion_load = pool.submit(_load_champion, settings)
        validation_rows = validation_read.result()
        champion_run_id, champion_model = champion_load.result()
        champion_report = None
        if not champion_needs_history(champion_model):
            champion_report = _score_champion_early(champion_model, validation_rows)
        train_snapshot = training_read.result()
    source = train_snapshot[0].attrs.get("source")
    if source:
        seconds = train_snapshot[0].attrs.get("fingerprint_seconds")
        timing = "" if seconds is None else f", fingerprint {seconds:.1f} s"
        sys.stdout.write(f"Training rows from the {source}{timing}\n")
    with _stage("Train and log"):
        inputs = team_evaluation_inputs(
            validation_rows,
            champion_run_id=champion_run_id,
            champion_model=champion_model,
            k=K,
        )
        # Keep the etl_run_id tag on every run: the report counts and links runs by it.
        report = retrain(
            inputs,
            batch_id=batch.batch_id,
            etl_run_id=etl_run_id,
            read_rows=lambda: train_snapshot,
            train_candidate=train,
            score_rows=score_labelled_rows,
            log=lambda message: sys.stdout.write(f"{message}\n"),
            parallel=_is_remote(settings.mlflow_tracking_uri),
            champion_report=champion_report,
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


def _score_champion_early(champion_model: object, validation_rows: pd.DataFrame):
    """Score the champion on the validation rows exactly as `retrain` would."""
    validation, _ = split_orders(validation_rows, purpose="validation")
    return score_labelled_rows(champion_model, validation, k=K)


def _is_remote(tracking_uri: str) -> bool:
    """Whether MLflow is a server over the network, where the candidates are trained at
    the same time. A local store is not safe for that, and has no delay to hide."""
    return tracking_uri.lower().startswith(("http://", "https://"))


def _load_champion(settings: Settings) -> tuple[str, object]:
    """Load `fraud-candidate@champion` and its source run ID from the configured server.

    The alias is always read from the server. A saved copy of the model is used only
    when its version, source and run still match what the alias points at now, and
    its files still match the digest saved with it. Otherwise the model is downloaded,
    and the copy is replaced. A registered version never changes, so the copy cannot
    go stale, and a problem with it only means a normal download.
    """
    mlflow.set_tracking_uri(settings.mlflow_tracking_uri)
    mlflow.set_experiment(settings.mlflow_experiment_name)
    version = MlflowClient().get_model_version_by_alias("fraud-candidate", "champion")
    model, source = _champion_model(version, _training_cache_dir())
    sys.stdout.write(f"Champion model from the {source}\n")
    return version.run_id or f"fraud-candidate-v{version.version}", model


def _folder_digest(folder: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        digest.update(path.relative_to(folder).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _champion_model(version, cache_dir: Path | None) -> tuple[object, str]:
    uri = f"models:/fraud-candidate/{version.version}"
    if cache_dir is None:
        return mlflow.sklearn.load_model(uri), "server"
    folder = cache_dir / "champion"
    key = {
        "version": str(version.version),
        "run_id": version.run_id,
        "source": version.source,
    }
    try:
        meta = json.loads((folder / "champion.json").read_text(encoding="utf-8"))
        if meta["key"] == key and meta["sha256"] == _folder_digest(folder / "model"):
            return mlflow.sklearn.load_model(str(folder / "model")), "local copy"
    except Exception:  # noqa: BLE001, S110 - an unusable copy means a download
        pass
    try:
        shutil.rmtree(folder, ignore_errors=True)
        (folder / "model").mkdir(parents=True)
        mlflow.artifacts.download_artifacts(
            artifact_uri=uri, dst_path=str(folder / "model")
        )
        meta = {"key": key, "sha256": _folder_digest(folder / "model")}
        (folder / "champion.json").write_text(json.dumps(meta), encoding="utf-8")
        return mlflow.sklearn.load_model(str(folder / "model")), "server"
    except Exception:  # noqa: BLE001 - the batch goes on without a saved copy
        shutil.rmtree(folder, ignore_errors=True)
        return mlflow.sklearn.load_model(uri), "server"


def _labelled_orders(engine: Engine, purpose: str) -> pd.DataFrame:
    rows = read_labelled_orders(
        engine,
        purpose=purpose,
        include_customers=False,
        cache_dir=_training_cache_dir(),
    )
    source = rows.attrs.get("source")
    if source:
        sys.stdout.write(f"{purpose.capitalize()} rows from the {source}\n")
    # The harness needs a 0 or 1 label; None means the source label was neither.
    return rows[rows["is_fraud"].notna()]


if __name__ == "__main__":
    sys.exit(main())
