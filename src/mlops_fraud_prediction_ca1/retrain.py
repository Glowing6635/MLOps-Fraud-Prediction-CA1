"""Per-batch evaluation-mode retraining (PBI #25)."""

import argparse
import hashlib
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from importlib import import_module

import pandas as pd

from .champion import SIZE_NOTE_BYTES
from .customer_history import HISTORY_COLUMNS
from .models import baseline_model, boosted_trees_model
from .rds_reads import read_training_snapshot
from .splitting import split_orders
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
    inputs: EvaluationInputs,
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
    validate_manifest(inputs.models, inputs.engineers)
    validation, split = split_orders(inputs.validation_rows, purpose="validation")
    if (
        not split["test_locked"]
        or not inputs.champion_run_id
        or validation.empty
        or split["excluded_rows"]
        or not validation["is_fraud"].isin([0, 1]).all()
    ):
        raise ValueError("Supply a labelled frozen #6 validation window and champion.")
    rows, exclusions = read_rows()
    train_rows = rows.loc[rows["is_fraud"].isin([0, 1])]
    new_rows = int(train_rows["batch_id"].eq(batch_id).sum())
    counts = {
        **exclusions,
        "train_old_rows": len(train_rows) - new_rows,
        "train_new_rows": new_rows,
        "excluded_invalid_label_rows": len(rows) - len(train_rows),
        "excluded_rows": exclusions["excluded_date_rows"] + len(rows) - len(train_rows),
    }
    report = RetrainReport(
        etl_run_id, batch_id, {**counts, "train_orders": len(train_rows)}
    )
    log(f"etl_run_id={etl_run_id} batch_id={batch_id} {counts}")
    started = time.perf_counter()
    validation_hash = hashlib.sha256(
        validation.to_csv(index=False).encode()
    ).hexdigest()
    if champion_report is not None:
        champion = champion_report
    elif champion_needs_history(inputs.champion_model):
        champion = score_rows(
            inputs.champion_model, validation, k=inputs.k, history_rows=train_rows
        )
    else:
        champion = score_rows(inputs.champion_model, validation, k=inputs.k)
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

    def run_candidate(spec: ModelSpec) -> tuple[dict | None, str | None]:
        name = f"{spec.name}-{batch_id}-{etl_run_id}"
        try:
            estimator = spec.build().set_params(**spec.params)
            extra_train_kwargs = {"upload_together": True} if parallel else {}
            if spec.history:
                extra_train_kwargs["history"] = True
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


def main(argv=None) -> int:
    from .config import create_db_engine, load_settings

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch_id")
    parser.add_argument(
        "inputs", help="Trusted module:factory returning EvaluationInputs"
    )
    parser.add_argument("--etl-run-id")
    args = parser.parse_args(argv)
    module, separator, factory = args.inputs.partition(":")
    if not separator or not module or not factory:
        parser.error("inputs must be module:factory")
    from .training import score_labelled_rows, train

    settings = load_settings()
    inputs = getattr(import_module(module), factory)()
    engine = create_db_engine(settings)
    try:
        report = run_evaluation_mode(
            engine,
            inputs,
            batch_id=args.batch_id,
            etl_run_id=args.etl_run_id,
            train_candidate=train,
            score_rows=score_labelled_rows,
        )
    finally:
        engine.dispose()
    return report.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
