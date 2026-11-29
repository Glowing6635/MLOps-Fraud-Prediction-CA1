import os
import runpy
import sys
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from shutil import which
from types import ModuleType, SimpleNamespace

import mlflow
import pandas as pd
import pytest
import skops.io
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder

from . import champion, config, retrain, training
from .loading import load_files
from .retrain import EvaluationInputs, ModelSpec, validate_manifest
from .test_rds_reads import customer, order


def _candidate():
    return make_pipeline(
        ColumnTransformer(
            [("kind", OneHotEncoder(handle_unknown="ignore"), ["collect_type"])],
            remainder="drop",
        ),
        LogisticRegression(random_state=23),
    )


def _rows():
    return pd.DataFrame(
        {
            "order_id": ["a", "b", "c", "d"],
            "country_code": "MY",
            "customer_id": ["c1", "c2", "c3", "c4"],
            "order_date": ["2023-04-01"] * 4,
            "batch_id": ["base", "new", "new", "new"],
            "collect_type": ["pickup", "delivery", "pickup", "delivery"],
            "payment_method": "balance",
            "order_value": [Decimal("1.00"), Decimal("2.50"), Decimal("3.00"), None],
            "num_items_ordered": 1,
            "is_fraud": [0, 1, 0, 1],
        }
    )


@pytest.fixture
def inputs():
    validation = _rows()
    return EvaluationInputs(
        [
            ModelSpec(
                "first", "engineer-a", _candidate, {"logisticregression__C": 0.25}
            ),
            ModelSpec("last", "engineer-b", _candidate, {"logisticregression__C": 0.5}),
        ],
        ["engineer-a", "engineer-b"],
        validation,
        1,
        "champion-fixture",
        object(),
    )


def _snapshot():
    return _rows().assign(
        order_date="2023-01-01",
        order_id=["t1", "t2", "t3", "t4"],
        is_fraud=[0, 1, 0, None],
    ), {"excluded_date_rows": 3, "excluded_late_rows": 2}


@pytest.fixture
def tracker(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    monkeypatch.setenv("MLFLOW_REGISTRY_URI", uri)
    monkeypatch.setenv("MLFLOW_EXPERIMENT_NAME", "retrain-test")
    monkeypatch.setattr(mlflow.tracking._tracking_service.utils, "_tracking_uri", None)


def test_cli_trains_and_logs_real_models_after_candidate_failure(
    inputs, monkeypatch, tracker, capsys
):
    def broken():
        raise RuntimeError("candidate failed")

    champion = DummyClassifier(strategy="prior").fit([[0], [1]], [0, 1])
    manifest = replace(
        inputs,
        champion_model=champion,
        models=[
            inputs.models[0],
            ModelSpec("broken", "engineer-a", broken),
            inputs.models[1],
        ],
    )
    module = ModuleType("representative_inputs")
    module.build = lambda: manifest
    monkeypatch.setitem(sys.modules, module.__name__, module)
    monkeypatch.setattr(
        config,
        "load_settings",
        lambda: SimpleNamespace(
            mlflow_tracking_uri=os.environ["MLFLOW_TRACKING_URI"],
            mlflow_experiment_name=os.environ["MLFLOW_EXPERIMENT_NAME"],
        ),
    )
    disposed = []
    engine = SimpleNamespace(dispose=lambda: disposed.append(True))
    monkeypatch.setattr(config, "create_db_engine", lambda _: engine)
    snapshots = []

    def read(engine):
        snapshots.append(engine)
        return _snapshot()

    monkeypatch.setattr(retrain, "read_training_snapshot", read)
    cli = which("retrain-batch", path=str(Path(sys.executable).parent))
    assert cli is not None, "retrain-batch must be installed in the test environment"
    monkeypatch.setattr(
        sys,
        "argv",
        [cli, "new", "representative_inputs:build", "--etl-run-id", "invocation"],
    )
    with pytest.raises(SystemExit) as status:
        runpy.run_path(cli, run_name="__main__")
    assert status.value.code == 1
    assert snapshots == [engine]
    assert disposed == [True]
    assert "FAILED broken-new-invocation: RuntimeError: candidate failed" in (
        capsys.readouterr().out
    )

    runs = mlflow.search_runs(experiment_names=["retrain-test"], output_format="list")
    runs = {run.info.run_name: run for run in runs}
    assert set(runs) == {"first-new-invocation", "last-new-invocation"}
    for name, expected_c in (("first", "0.25"), ("last", "0.5")):
        run = runs[f"{name}-new-invocation"]
        params, metrics = run.data.params, run.data.metrics
        assert run.info.status == "FINISHED"
        assert run.data.tags["champion_eligible"] == "False"
        assert params["data_source"] == "labelled_windows"
        assert params["logisticregression__C"] == expected_c
        assert params["logisticregression__random_state"] == "23"
        assert params["k"] == "1"
        assert run.data.tags["etl_run_id"] == "invocation"
        assert run.data.tags["champion_run_id"] == "champion-fixture"
        assert len(run.data.tags["validation_sha256"]) == 64
        assert metrics["train_orders"] == 3
        assert metrics["validation_orders"] == 4
        assert metrics["train_old_rows"] == 1
        assert metrics["train_new_rows"] == 2
        assert metrics["excluded_rows"] == 4
        assert metrics["excluded_late_rows"] == 2
        assert metrics["average_precision_delta"] == 0.5
        assert 0 < metrics["model_size_bytes"] <= retrain.MAX_ARTIFACT_BYTES
        model = mlflow.sklearn.load_model(f"runs:/{run.info.run_id}/model")
        assert (
            training.score_labelled_rows(
                model, inputs.validation_rows, k=1
            ).at_k.fraud_caught
            == 1
        )


def test_shared_harness_stops_oversized_model_before_upload(inputs, tracker):
    rows, _ = _snapshot()
    with pytest.raises(ValueError, match="over the limit"):
        training.train(
            _candidate(),
            k=1,
            seed=42,
            labelled_windows=(rows.dropna(subset=["is_fraud"]), inputs.validation_rows),
            max_model_size_bytes=1,
        )

    # The size check runs before anything is logged, so no run is left behind.
    assert (
        mlflow.search_runs(experiment_names=["retrain-test"], output_format="list")
        == []
    )


def test_cap_includes_logged_model_lineage_before_upload(
    inputs, tracker, tmp_path, monkeypatch
):
    rows, _ = _snapshot()
    options = {
        "k": 1,
        "seed": 42,
        "labelled_windows": (rows.dropna(subset=["is_fraud"]), inputs.validation_rows),
    }
    run_id, fit = training.train(
        _candidate(), max_model_size_bytes=retrain.MAX_ARTIFACT_BYTES, **options
    )
    run = mlflow.get_run(run_id)
    model_id = run.outputs.model_outputs[0].model_id
    client = mlflow.MlflowClient()
    logged = client.get_logged_model(model_id)
    inventory = client.list_logged_model_artifacts(model_id)
    actual = sum(file.file_size for file in inventory if not file.is_dir)

    saved = tmp_path / "standalone"
    mlflow.sklearn.save_model(
        fit.model,
        saved,
        skops_trusted_types=skops.io.get_untrusted_types(
            data=skops.io.dumps(fit.model)
        ),
        pip_requirements=training._model_pip_requirements(),
    )
    standalone = sum(file.stat().st_size for file in saved.iterdir() if file.is_file())
    reduced_cap = (standalone + actual) // 2
    assert standalone < reduced_cap < actual

    def unexpected_upload(*args, **kwargs):
        pytest.fail("An over-limit package reached the MLflow upload API")

    monkeypatch.setattr(mlflow.MlflowClient, "log_model_artifacts", unexpected_upload)
    with pytest.raises(ValueError, match=rf"over the limit of {reduced_cap}"):
        training.train(_candidate(), max_model_size_bytes=reduced_cap, **options)

    assert run.data.metrics["model_size_bytes"] == actual
    assert {metric.key: metric.value for metric in logged.metrics}[
        "model_size_bytes"
    ] == actual
    assert logged.params["model_class"] == run.data.params["model_class"]
    assert logged.source_run_id == run_id
    assert logged.status == mlflow.entities.LoggedModelStatus.READY
    uri = f"runs:/{run_id}/model"
    assert mlflow.models.get_model_info(uri).model_id == model_id
    version = mlflow.register_model(uri, "capped-candidate")
    assert version.run_id == run_id
    assert mlflow.sklearn.load_model(f"models:/{version.name}/{version.version}")

    runs = client.search_runs([run.info.experiment_id])
    (rejected,) = [item for item in runs if item.info.run_id != run_id]
    assert rejected.info.status == "FAILED"
    assert not rejected.outputs.model_outputs
    assert client.list_artifacts(rejected.info.run_id) == []
    models = client.search_logged_models([run.info.experiment_id])
    (rejected_model,) = [model for model in models if model.model_id != model_id]
    assert rejected_model.source_run_id == rejected.info.run_id
    assert rejected_model.status == mlflow.entities.LoggedModelStatus.FAILED
    assert client.list_logged_model_artifacts(rejected_model.model_id) == []


def test_artifact_limit_matches_the_champion_rule_and_rejects_52_4_mb(
    inputs, tracker, monkeypatch
):
    assert retrain.MAX_ARTIFACT_BYTES == champion.SIZE_NOTE_BYTES == 50_000_000
    rows, _ = _snapshot()
    original = Path.stat

    class _Stat:
        st_size = 52_400_000
        st_mode = original(Path(".")).st_mode

    monkeypatch.setattr(
        training.Path, "is_file", lambda self: self.name == "model.skops"
    )
    monkeypatch.setattr(training.Path, "stat", lambda self, **kwargs: _Stat())
    with pytest.raises(ValueError, match="over the limit"):
        training.train(
            _candidate(),
            k=1,
            seed=42,
            labelled_windows=(rows.dropna(subset=["is_fraud"]), inputs.validation_rows),
            max_model_size_bytes=retrain.MAX_ARTIFACT_BYTES,
        )


def _score(caught, ap):
    return SimpleNamespace(
        at_k=SimpleNamespace(fraud_caught=caught), average_precision=ap
    )


def _score_champion(model, rows, *, k):
    assert len(rows) == 4
    assert k == 1
    return _score(0, 0.5)


def test_candidate_size_failures_and_unique_ids(inputs, monkeypatch):
    monkeypatch.setattr(retrain, "read_training_snapshot", lambda engine: _snapshot())

    def reject_oversize(estimator, *, max_model_size_bytes, **kwargs):
        assert max_model_size_bytes == 50_000_000
        raise ValueError("model exceeds size limit")

    def run():
        return retrain.run_evaluation_mode(
            None,
            inputs,
            batch_id="new",
            train_candidate=reject_oversize,
            score_rows=_score_champion,
        )

    first, second = run(), run()
    assert first.etl_run_id != second.etl_run_id
    assert not first.results
    assert first.exit_code == second.exit_code == 1
    assert set(first.failures) == {"first", "last"}
    assert all("size limit" in failure for failure in first.failures.values())


def _fake_result():
    from types import SimpleNamespace

    return SimpleNamespace(
        report=SimpleNamespace(
            at_k=SimpleNamespace(fraud_caught=1), average_precision=0.5
        ),
        fit_seconds=0.1,
    )


def test_candidates_are_trained_at_the_same_time(inputs, monkeypatch):
    import threading

    monkeypatch.setattr(retrain, "read_training_snapshot", lambda engine: _snapshot())
    both_started = threading.Barrier(len(inputs.models), timeout=10)

    def train_together(estimator, **kwargs):
        # Passes only when every candidate is inside this call at once.
        both_started.wait()
        return "run", _fake_result()

    report = retrain.run_evaluation_mode(
        None,
        inputs,
        batch_id="new",
        train_candidate=train_together,
        score_rows=_score_champion,
        parallel=True,
    )
    assert report.exit_code == 0
    assert list(report.results) == [model.name for model in inputs.models]


def test_a_candidate_that_failed_beside_the_others_gets_one_more_try(
    inputs, monkeypatch
):
    monkeypatch.setattr(retrain, "read_training_snapshot", lambda engine: _snapshot())
    calls = {}

    def fail_once(estimator, *, tags, **kwargs):
        name = tags["model"]
        calls[name] = calls.get(name, 0) + 1
        if name == inputs.models[0].name and calls[name] == 1:
            raise RuntimeError("database is locked")
        return "run", _fake_result()

    report = retrain.run_evaluation_mode(
        None,
        inputs,
        batch_id="new",
        train_candidate=fail_once,
        score_rows=_score_champion,
        parallel=True,
    )
    assert report.exit_code == 0 and not report.failures
    assert calls[inputs.models[0].name] == 2
    assert calls[inputs.models[1].name] == 1


def test_manifest_requires_every_expected_engineer(inputs):
    with pytest.raises(ValueError, match="engineer-c"):
        validate_manifest(inputs.models, [*inputs.engineers, "engineer-c"])
    with pytest.raises(ValueError, match="unique"):
        validate_manifest([inputs.models[0]] * 2, inputs.engineers)


def test_rejects_validation_outside_frozen_window(inputs):
    wrong = replace(
        inputs, validation_rows=inputs.validation_rows.assign(order_date="2023-04-20")
    )
    with pytest.raises(ValueError, match="frozen"):
        retrain.run_evaluation_mode(
            None, wrong, batch_id="new", train_candidate=None, score_rows=None
        )


def test_training_snapshot_keeps_holdout_rows_in_db(database, write_batch):
    load_files(
        database,
        *write_batch(
            "base", [customer(1)], [order("old", "2023-01-05")], ["MY,old,c1,0"]
        ),
    )
    dates = {
        "new": "2023-03-26",
        "validation": "2023-03-27",
        "test": "2023-04-20",
        "late": "2023-05-11",
        "early": "2022-11-11",
    }
    load_files(
        database,
        *write_batch(
            "new",
            [customer(2)],
            [order(key, day) for key, day in dates.items()],
            [f"MY,{key},c1,1" for key in dates],
        ),
    )
    rows, counts = retrain.read_training_snapshot(database)
    assert rows[["order_id", "batch_id"]].values.tolist() == [
        ["old", "base"],
        ["new", "new"],
    ]
    assert counts == {"excluded_date_rows": 4, "excluded_late_rows": 3}


def test_country_and_recency_spec_forward_through_retrain(inputs, tracker, monkeypatch):
    champion_model = retrain.boosted_trees_model().fit(
        training.order_features(
            inputs.validation_rows,
            columns=[*training.ORDER_FEATURE_COLUMNS, "country_code"],
        ),
        inputs.validation_rows["is_fraud"],
    )
    rows, counts = _snapshot()
    rows = rows.assign(
        country_code=["MY", "PK", "MY", "BD"],
        order_date=["2023-01-01", "2023-01-15", "2023-02-01", "2023-02-15"],
        is_fraud=[0, 1, 0, 1],
    )
    validation = inputs.validation_rows.assign(country_code=["MY", "PK", "BD", "MY"])
    manifest = retrain.team_evaluation_inputs(
        validation,
        champion_run_id="champ-v5",
        champion_model=champion_model,
        k=1,
    )
    report = retrain.retrain(
        manifest,
        batch_id="b2",
        etl_run_id="etl-country",
        read_rows=lambda: (rows, counts),
        train_candidate=training.train,
        score_rows=training.score_labelled_rows,
        log=lambda _: None,
    )
    assert report.exit_code == 0
    runs = {
        run.info.run_name: run
        for run in mlflow.search_runs(
            experiment_names=["retrain-test"], output_format="list"
        )
    }
    v2_run = runs["boosted-trees-v2-b2-etl-country"]
    base_run = runs["baseline-logistic-b2-etl-country"]
    assert v2_run.data.params["history_features"] == "True"
    assert v2_run.data.params["country_input"] == "True"
    assert float(v2_run.data.params["recency_half_life_days"]) == 14.0
    assert base_run.data.params["history_features"] == "False"
    assert base_run.data.params["country_input"] == "False"
    assert base_run.data.params["recency_half_life_days"] == "None"
    assert v2_run.data.tags["champion_eligible"] == "False"
    assert base_run.data.tags["champion_eligible"] == "False"


def test_combined_champion_receives_history_rows_during_retrain(inputs, tracker):
    rows, counts = _snapshot()
    rows = rows.assign(
        country_code=["MY", "PK", "MY", "BD"],
        order_date=["2023-01-01", "2023-01-15", "2023-02-01", "2023-02-15"],
        is_fraud=[0, 1, 0, 1],
    )
    validation = inputs.validation_rows.assign(country_code=["MY", "PK", "BD", "MY"])
    fitted = training.fit_and_score(
        retrain.boosted_trees_model(),
        k=1,
        seed=0,
        labelled_windows=(rows, validation),
        history=True,
        country_input=True,
        recency_half_life_days=14.0,
    ).model
    manifest = retrain.team_evaluation_inputs(
        validation,
        champion_run_id="champ-v7",
        champion_model=fitted,
        k=1,
    )
    report = retrain.retrain(
        manifest,
        batch_id="b3",
        etl_run_id="etl-combined",
        read_rows=lambda: (rows, counts),
        train_candidate=training.train,
        score_rows=training.score_labelled_rows,
        log=lambda _: None,
    )
    assert report.exit_code == 0
    assert report.results["boosted-trees-v2"]["fraud_caught_at_k"] >= 0


def test_candidates_are_trained_one_after_another_unless_asked_otherwise(
    inputs, monkeypatch
):
    import threading

    monkeypatch.setattr(retrain, "read_training_snapshot", lambda engine: _snapshot())
    running = []
    most = []
    guard = threading.Lock()

    def train_alone(estimator, **kwargs):
        with guard:
            running.append(1)
            most.append(len(running))
        with guard:
            running.pop()
        return "run", _fake_result()

    report = retrain.run_evaluation_mode(
        None,
        inputs,
        batch_id="new",
        train_candidate=train_alone,
        score_rows=_score_champion,
    )
    assert report.exit_code == 0 and max(most) == 1


def test_a_candidate_that_fails_without_parallel_training_is_not_retried(
    inputs, monkeypatch
):
    monkeypatch.setattr(retrain, "read_training_snapshot", lambda engine: _snapshot())
    calls = []

    def always_fail(estimator, *, tags, **kwargs):
        calls.append(tags["model"])
        raise RuntimeError("broken")

    report = retrain.run_evaluation_mode(
        None,
        inputs,
        batch_id="new",
        train_candidate=always_fail,
        score_rows=_score_champion,
    )
    assert report.exit_code == 1
    assert sorted(calls) == sorted(model.name for model in inputs.models)


def test_a_champion_report_given_in_advance_is_used_and_the_champion_is_not_scored_again(
    inputs, monkeypatch
):
    monkeypatch.setattr(retrain, "read_training_snapshot", lambda engine: _snapshot())
    ahead = _score_champion(inputs.champion_model, inputs.validation_rows, k=inputs.k)

    def must_not_score(*args, **kwargs):
        raise AssertionError("scored the champion again")

    report = retrain.retrain(
        inputs,
        batch_id="new",
        etl_run_id="etl-ahead",
        read_rows=lambda: _snapshot(),
        train_candidate=lambda estimator, **kwargs: ("run", _fake_result()),
        score_rows=must_not_score,
        log=lambda _: None,
        champion_report=ahead,
    )
    assert report.exit_code == 0 and not report.failures
