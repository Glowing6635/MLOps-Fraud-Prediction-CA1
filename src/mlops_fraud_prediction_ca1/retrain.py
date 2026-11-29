"""Guarded per-batch retraining (PBI #25)."""

import argparse
import hashlib
import math
import os
import re
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from importlib import import_module

import pandas as pd
from mlflow import MlflowClient, active_run, get_tracking_uri, set_tracking_uri
from mlflow.exceptions import MlflowException

from .champion import SIZE_NOTE_BYTES
from .customer_history import HISTORY_COLUMNS
from .models import baseline_model, boosted_trees_model
from .rds_reads import read_release_snapshot, read_training_snapshot
from .splitting import SplitPolicy, calendar_dates, require_release_policy, split_orders
from .top_k import K

TRAIN_AND_LOG_SECONDS = 85
MAX_ARTIFACT_BYTES = SIZE_NOTE_BYTES  # 50,000,000 bytes, as in D15-03


@dataclass(frozen=True)
class ModelSpec:
    name: str
    owner: str
    build: Callable[[], object]
    params: Mapping[str, object] = field(default_factory=dict)
    history: bool = False
    country_input: bool = False
    recency_half_life_days: float | None = None


def team_evaluation_inputs(
    validation_rows: pd.DataFrame,
    *,
    champion_run_id: str,
    champion_model: object,
    k: int = K,
    seed: int | None = 0,
) -> "EvaluationInputs":
    """Build the team candidate manifest: Glowing6635 combined v2 boosted trees and SpiralSky baseline."""
    return EvaluationInputs(
        models=(
            ModelSpec(
                "boosted-trees-v2",
                "Glowing6635",
                boosted_trees_model,
                history=True,
                country_input=True,
                recency_half_life_days=14.0,
            ),
            ModelSpec("baseline-logistic", "SpiralSky", baseline_model),
        ),
        engineers=("Glowing6635", "SpiralSky"),
        validation_rows=validation_rows,
        k=k,
        champion_run_id=champion_run_id,
        champion_model=champion_model,
        seed=seed,
    )


@dataclass(frozen=True)
class EvaluationInputs:
    models: Sequence[ModelSpec]
    engineers: Sequence[str]
    validation_rows: pd.DataFrame
    k: int
    champion_run_id: str
    champion_model: object
    seed: int | None = None


@dataclass(frozen=True)
class PreparedRelease:
    inputs: EvaluationInputs
    policy: SplitPolicy
    final_test_run_id: str

    def read_snapshot(self, engine) -> tuple[pd.DataFrame, dict[str, int]]:
        return read_release_snapshot(engine, expected_policy=self.policy)


@dataclass
class RetrainReport:
    etl_run_id: str
    batch_id: str
    counts: dict[str, int]
    results: dict[str, dict] = field(default_factory=dict)
    failures: dict[str, str] = field(default_factory=dict)

    @property
    def exit_code(self) -> int:
        return int(bool(self.failures))


def validate_manifest(models: Sequence[ModelSpec], engineers: Sequence[str]) -> None:
    names = [model.name for model in models]
    if not names or len(set(names)) != len(names) or not all(names):
        raise ValueError("The manifest needs nonempty, unique model names.")
    roster = set(engineers)
    if not roster or "" in roster:
        raise ValueError("Supply the expected engineer roster.")
    owners = {model.owner for model in models}
    if roster != owners:
        raise ValueError(
            f"Manifest owners differ from roster: missing={sorted(roster - owners)}, "
            f"unexpected={sorted(owners - roster)}."
        )


def champion_needs_history(champion_model: object) -> bool:
    """Whether scoring the champion needs the training rows, as its history features do."""
    features = set(getattr(champion_model, "feature_names_in_", ()))
    return bool(features & set(HISTORY_COLUMNS))


def retrain(
    inputs: EvaluationInputs | PreparedRelease,
    *,
    batch_id: str,
    etl_run_id: str,
    read_rows: Callable[[], tuple[pd.DataFrame, dict[str, int]]],
    train_candidate: Callable,
    score_rows: Callable,
    log: Callable[[str], None],
    parallel: bool = False,
    champion_report=None,
) -> RetrainReport:
    """Fit candidates and score the frozen validation window in the prepared mode."""
    release = isinstance(inputs, PreparedRelease)
    final_test_run_id = None
    if release:
        final_test_run_id = inputs.final_test_run_id
        inputs = inputs.inputs
    mode = "release" if release else "evaluation"
    validate_manifest(inputs.models, inputs.engineers)
    validation, split = split_orders(inputs.validation_rows, purpose="validation")
    if (
        split["test_locked"] == release
        or not inputs.champion_run_id
        or validation.empty
        or split["excluded_rows"]
        or not validation["is_fraud"].isin([0, 1]).all()
    ):
        raise ValueError("Supply a labelled frozen #6 validation window and champion.")
    rows, exclusions = read_rows()
    train_rows = rows.loc[rows["is_fraud"].isin([0, 1])]
    new_rows = int(train_rows["batch_id"].eq(batch_id).sum())
    if release and not new_rows:
        raise ValueError(
            f"Release mode found no eligible labelled rows for batch {batch_id}; "
            "check its dates and labels."
        )
    counts = {
        **exclusions,
        "train_old_rows": len(train_rows) - new_rows,
        "train_new_rows": new_rows,
        "excluded_invalid_label_rows": len(rows) - len(train_rows),
        "excluded_rows": exclusions["excluded_date_rows"] + len(rows) - len(train_rows),
    }
    if release:
        counts["validation_orders_in_training"] = _release_validation_overlap(
            train_rows, validation
        )
        log(
            "Release comparison scores are reported as in-sample and ineligible for promotion."
        )
    report = RetrainReport(
        etl_run_id, batch_id, {**counts, "train_orders": len(train_rows)}
    )
    log(f"mode={mode} etl_run_id={etl_run_id} batch_id={batch_id} {counts}")
    started = time.perf_counter()
    validation_hash = hashlib.sha256(
        validation.to_csv(index=False).encode()
    ).hexdigest()
    history_kwargs = {"history_from_training_only": True} if release else {}
    if champion_report is not None and not release:
        champion = champion_report
    else:
        champion_history = (
            {"history_rows": train_rows, **history_kwargs}
            if champion_needs_history(inputs.champion_model)
            else {}
        )
        champion = score_rows(
            inputs.champion_model, validation, k=inputs.k, **champion_history
        )
    champion_caught = champion.at_k.fraud_caught
    champion_ap = champion.average_precision
    if champion_ap is None:
        raise ValueError("Frozen validation must support average precision.")

    def comparison(result):
        caught = result.report.at_k.fraud_caught
        ap = result.report.average_precision
        return {
            # The harness logs train_orders itself, with the same count.
            **{name: value for name, value in counts.items() if name != "train_orders"},
            "champion_fraud_caught_at_k": champion_caught,
            "champion_average_precision": champion_ap,
            "fraud_caught_at_k_delta": caught - champion_caught,
            "average_precision_delta": ap - champion_ap,
            "beats_champion": int((caught, ap) > (champion_caught, champion_ap)),
        }

    mode_tags = {
        "retrain_mode": mode,
        "scores_out_of_sample": str(not release),
    }
    if release:
        mode_tags["final_test_run_id"] = final_test_run_id

    def run_candidate(spec: ModelSpec) -> tuple[dict | None, str | None]:
        name = f"{spec.name}-{batch_id}-{etl_run_id}"
        try:
            estimator = spec.build().set_params(**spec.params)
            extra_train_kwargs = {"upload_together": True} if parallel else {}
            if spec.history:
                extra_train_kwargs.update(history=True, **history_kwargs)
            if spec.country_input:
                extra_train_kwargs["country_input"] = True
            if spec.recency_half_life_days is not None:
                extra_train_kwargs["recency_half_life_days"] = (
                    spec.recency_half_life_days
                )
            run_id, result = train_candidate(
                estimator,
                k=inputs.k,
                seed=inputs.seed,
                labelled_windows=(train_rows, validation),
                max_model_size_bytes=MAX_ARTIFACT_BYTES,
                extra_metrics=comparison,
                tags={
                    "mlflow.runName": name,
                    "champion_eligible": "False",
                    **mode_tags,
                    "model": spec.name,
                    "owner": spec.owner,
                    "etl_run_id": etl_run_id,
                    "batch_id": batch_id,
                    "champion_run_id": inputs.champion_run_id,
                    "validation_sha256": validation_hash,
                },
                **extra_train_kwargs,
            )
            return {
                **comparison(result),
                "fraud_caught_at_k": result.report.at_k.fraud_caught,
                "average_precision": result.report.average_precision,
                "fit_seconds": result.fit_seconds,
                "mlflow_run_id": run_id,
                "scores_out_of_sample": not release,
            }, None
        except Exception as error:  # noqa: BLE001 - isolate each candidate failure
            return None, f"{type(error).__name__}: {error}"

    if parallel:
        # Each candidate mostly waits on a distant MLflow server, so they run at the
        # same time. MLflow keeps the active run per thread, and the results are
        # collected in manifest order.
        with ThreadPoolExecutor(len(inputs.models)) as pool:
            outcomes = list(pool.map(run_candidate, inputs.models))
        # A candidate that failed while the others ran gets one more try on its own,
        # since a clash over a shared resource looks like a failure but is not one.
        outcomes = [
            (result, error) if error is None else run_candidate(spec)
            for spec, (result, error) in zip(inputs.models, outcomes, strict=True)
        ]
    else:
        outcomes = [run_candidate(spec) for spec in inputs.models]
    for spec, (result, error) in zip(inputs.models, outcomes, strict=True):
        if error is None:
            report.results[spec.name] = result
        else:
            report.failures[spec.name] = error
            log(f"FAILED {spec.name}-{batch_id}-{etl_run_id}: {error}")
    log(
        f"Train and log: {time.perf_counter() - started:.2f}s / {TRAIN_AND_LOG_SECONDS}s"
    )
    return report


def _release_validation_overlap(rows: pd.DataFrame, validation: pd.DataFrame) -> int:
    """Find shared orders and rule out contradictory versions of their history."""
    order_keys = ["country_code", "order_id"]
    history_fields = ["order_date", "customer_id", "is_fraud"]
    columns = order_keys + history_fields
    overlap = validation[columns].merge(
        rows[columns],
        on=order_keys,
        suffixes=("_frozen", "_snapshot"),
        validate="one_to_one",
    )
    frozen = overlap[[f"{name}_frozen" for name in history_fields]].set_axis(
        history_fields, axis=1
    )
    snapshot = overlap[[f"{name}_snapshot" for name in history_fields]].set_axis(
        history_fields, axis=1
    )
    # SQL DATE and exported ISO text can represent the same day.
    for frame in (frozen, snapshot):
        frame["order_date"] = calendar_dates(frame["order_date"])
    same = frozen.eq(snapshot) | (frozen.isna() & snapshot.isna())
    if not same.fillna(False).to_numpy().all():
        raise ValueError("Release snapshot disagrees with frozen validation history.")
    return len(overlap)


def run_evaluation_mode(
    engine,
    inputs,
    *,
    batch_id,
    train_candidate,
    score_rows,
    etl_run_id=None,
    log=print,
    parallel=False,
) -> RetrainReport:
    """Read the #154 training snapshot once and share it across all candidates."""
    return retrain(
        inputs,
        batch_id=batch_id,
        etl_run_id=uuid.uuid4().hex if etl_run_id is None else etl_run_id,
        read_rows=lambda: read_training_snapshot(engine),
        train_candidate=train_candidate,
        score_rows=score_rows,
        log=log,
        parallel=parallel,
    )


def _require_final_test(run_id: str, policy: SplitPolicy) -> None:
    """Read only the metadata of the pinned #23 run in the current tracking store."""
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        raise ValueError("Supply a valid #23 MLflow run ID with --final-test-run-id.")
    try:
        run = MlflowClient().get_run(run_id)
    except MlflowException as error:
        raise ValueError(
            "Could not verify the #23 run in this MLflow store."
        ) from error
    metrics = run.data.metrics
    test_orders = metrics.get("test_orders", 0)
    result_metrics = (
        "fraud_caught_at_k",
        "precision_at_k",
        "recall_at_k",
        "rule_fraud_caught_at_k",
    )
    if (
        run.info.status != "FINISHED"
        or run.info.lifecycle_stage != "active"
        or run.data.tags.get("final_test") != "true"
        or run.data.params.get("test_start") != policy.test_start.isoformat()
        or run.data.params.get("test_end_exclusive")
        != policy.test_end_exclusive.isoformat()
        or not math.isfinite(test_orders)
        or test_orders <= 0
        or any(
            not math.isfinite(metrics.get(name, math.nan)) for name in result_metrics
        )
    ):
        raise ValueError(
            "Release mode requires a completed #23 run for the configured test window."
        )


def prepare_release(
    build_inputs: Callable[[], EvaluationInputs], final_test_run_id: str
) -> PreparedRelease:
    """Verify the release gates before building inputs or doing batch work."""
    policy = require_release_policy()
    tracking_uri = get_tracking_uri()
    _require_final_test(final_test_run_id, policy)
    inputs = build_inputs()
    if get_tracking_uri() != tracking_uri:
        raise ValueError("The input factory changed the MLflow tracking store.")
    return PreparedRelease(inputs, policy, final_test_run_id)


def run_release_mode(
    engine,
    build_inputs: Callable[[], EvaluationInputs],
    *,
    batch_id,
    final_test_run_id: str,
    train_candidate,
    score_rows,
    etl_run_id=None,
    log=print,
) -> RetrainReport:
    """Run release on a batch that has already been loaded."""
    release = prepare_release(build_inputs, final_test_run_id)
    return retrain(
        release,
        batch_id=batch_id,
        etl_run_id=uuid.uuid4().hex if etl_run_id is None else etl_run_id,
        read_rows=lambda: release.read_snapshot(engine),
        train_candidate=train_candidate,
        score_rows=score_rows,
        log=log,
    )


def main(argv=None) -> int:
    from .config import create_db_engine, load_settings

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch_id")
    parser.add_argument(
        "inputs", help="Trusted module:factory returning EvaluationInputs"
    )
    parser.add_argument("--etl-run-id")
    parser.add_argument(
        "--mode", choices=("evaluation", "release"), default="evaluation"
    )
    parser.add_argument(
        "--final-test-run-id", help="Completed #23 MLflow run for release mode"
    )
    args = parser.parse_args(argv)
    module, separator, factory = args.inputs.partition(":")
    if not separator or not module or not factory:
        parser.error("inputs must be module:factory")
    release = args.mode == "release"
    if release:
        try:
            require_release_policy()
        except ValueError as error:
            parser.error(str(error))
        if not args.final_test_run_id:
            parser.error("--mode release requires --final-test-run-id")
    elif args.final_test_run_id is not None:
        parser.error("--final-test-run-id requires --mode release")

    from .training import score_labelled_rows, train

    settings = load_settings()
    set_tracking_uri(settings.mlflow_tracking_uri)

    def build_inputs():
        inputs = getattr(import_module(module), factory)()
        if get_tracking_uri() != settings.mlflow_tracking_uri:
            raise ValueError("The input factory changed the MLflow tracking store.")
        # The shared training harness selects this experiment by name for every fit.
        if os.environ.get("MLFLOW_EXPERIMENT_NAME") != settings.mlflow_experiment_name:
            raise ValueError("The input factory changed the MLflow experiment name.")
        if active_run() is not None or os.environ.get("MLFLOW_RUN_ID"):
            raise ValueError("Retrain-batch requires a fresh MLflow run for each fit.")
        return inputs

    # Release defers the factory until both gates pass.
    try:
        inputs = None if release else build_inputs()
    except (ValueError, MlflowException) as error:
        parser.error(str(error))
    engine = create_db_engine(settings)
    kwargs = {
        "batch_id": args.batch_id,
        "etl_run_id": args.etl_run_id,
        "train_candidate": train,
        "score_rows": score_labelled_rows,
    }
    try:
        if release:
            try:
                report = run_release_mode(
                    engine,
                    build_inputs,
                    final_test_run_id=args.final_test_run_id,
                    **kwargs,
                )
            except (ValueError, MlflowException) as error:
                parser.error(str(error))
        else:
            report = run_evaluation_mode(engine, inputs, **kwargs)
    finally:
        engine.dispose()
    return report.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
