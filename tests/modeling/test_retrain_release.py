"""Guarded release regression tests with fabricated dates, orders and MLflow runs."""

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import mlflow
import pytest

from mlops_fraud_prediction_ca1 import config
from mlops_fraud_prediction_ca1.data import rds_reads
from mlops_fraud_prediction_ca1.modeling import retrain, splitting, training
from mlops_fraud_prediction_ca1.pipeline import batch
from tests.modeling.test_retrain import _rows


def _unexpected(*args, **kwargs):
    pytest.fail("Unexpected access before the release gate")


@pytest.fixture
def release_policy(tmp_path, monkeypatch):
    path = tmp_path / "fabricated_split.toml"
    path.write_text(
        'train_start = "2040-01-01"\n'
        'validation_start = "2040-03-01"\n'
        'test_start = "2040-04-01"\n'
        'test_end_exclusive = "2040-04-21"\n'
        "test_locked = false\n"
        "final_evaluation_enabled = false\n"
    )
    load_policy = splitting.load_policy
    policy = load_policy(path)

    def load_test_policy(config_path=None):
        return load_policy(path if config_path is None else config_path)

    monkeypatch.setattr(splitting, "load_policy", load_test_policy)
    monkeypatch.setattr(rds_reads, "load_policy", load_test_policy)
    monkeypatch.setattr(training, "load_policy", load_test_policy)
    return policy


@pytest.fixture
def local_tracker(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for key, value in {
        "MLFLOW_TRACKING_URI": f"sqlite:///{tmp_path / 'tracking.db'}",
        "MLFLOW_EXPERIMENT_NAME": "fabricated-release",
        "MLFLOW_TRACKING_USERNAME": "fixture",
        "MLFLOW_TRACKING_PASSWORD": "fixture",
        "DB_HOST": "localhost",
        "DB_NAME": "fixture",
        "DB_USER": "fixture",
        "DB_PASSWORD": "fixture",
    }.items():
        monkeypatch.setenv(key, value)
    for key in ("MLFLOW_REGISTRY_URI", "MLFLOW_EXPERIMENT_ID", "MLFLOW_RUN_ID"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(mlflow.tracking._tracking_service.utils, "_tracking_uri", None)
    monkeypatch.setattr(mlflow.tracking._model_registry.utils, "_registry_uri", None)
    monkeypatch.setattr(mlflow.tracking.fluent, "_active_experiment_id", None)
    client = mlflow.MlflowClient()
    experiment_id = client.create_experiment("fabricated-release")
    return client, experiment_id


def _final_test_run(client, experiment_id, policy, *, status="FINISHED", complete=True):
    run_id = client.create_run(experiment_id, tags={"final_test": "true"}).info.run_id
    client.log_param(run_id, "test_start", policy.test_start.isoformat())
    client.log_param(
        run_id, "test_end_exclusive", policy.test_end_exclusive.isoformat()
    )
    if complete:
        client.log_metric(run_id, "test_orders", 2)
        client.log_metric(run_id, "fraud_caught_at_k", 0)
        client.log_metric(run_id, "precision_at_k", 0)
        client.log_metric(run_id, "recall_at_k", 0)
        client.log_metric(run_id, "rule_fraud_caught_at_k", 0)
        client.log_text(run_id, "Fabricated test report.", "final_test.txt")
    if status != "RUNNING":
        client.set_terminated(run_id, status=status)
    return run_id


def test_locked_cli_and_reader_refuse_before_settings_factory_or_sql(
    monkeypatch, capsys
):
    monkeypatch.setattr(config, "load_settings", _unexpected)
    monkeypatch.setattr(retrain, "import_module", _unexpected)
    monkeypatch.setattr(retrain, "MlflowClient", _unexpected)
    with pytest.raises(SystemExit) as stopped:
        retrain.main(["new", "sentinel:unreachable", "--mode", "release"])
    assert stopped.value.code == 2
    assert "holdout setting off" in capsys.readouterr().err
    with pytest.raises(ValueError, match="holdout setting off"):
        rds_reads.read_release_snapshot(None, expected_policy=splitting.load_policy())


def test_release_requires_completed_current_window_run(
    release_policy, local_tracker, monkeypatch, capsys
):
    client, experiment_id = local_tracker

    def make_run(policy=release_policy, **kwargs):
        return _final_test_run(client, experiment_id, policy, **kwargs)

    deleted = make_run()
    client.delete_run(deleted)
    superseded = make_run()
    client.set_tag(superseded, "final_test", "superseded")
    wrong_window = make_run(
        policy=replace(
            release_policy, test_start=release_policy.test_start + timedelta(days=1)
        )
    )
    monkeypatch.setattr(
        config, "create_db_engine", lambda _: SimpleNamespace(dispose=lambda: None)
    )
    monkeypatch.setattr(retrain, "import_module", _unexpected)
    monkeypatch.setattr(retrain, "read_release_snapshot", _unexpected)
    args = ["new", "sentinel:unreachable", "--mode", "release"]
    rejected = [
        ([], "requires --final-test-run-id"),
        (["--final-test-run-id", "nonsense"], "valid #23 MLflow run ID"),
        (["--final-test-run-id", "a" * 32], "Could not verify"),
    ]
    for run_id in [
        make_run(status="RUNNING"),
        make_run(status="FAILED"),
        make_run(complete=False),
        deleted,
        superseded,
        wrong_window,
    ]:
        rejected.append(
            (["--final-test-run-id", run_id], "requires a completed #23 run")
        )
    for options, message in rejected:
        with pytest.raises(SystemExit) as stopped:
            retrain.main([*args, *options])
        assert stopped.value.code == 2
        assert message in capsys.readouterr().err


@pytest.fixture
def no_batch_effects(monkeypatch):
    for name in ("read_batch", "load_batch", "_count_rows", "train"):
        monkeypatch.setattr(batch, name, _unexpected)
    monkeypatch.setattr(mlflow, "set_experiment", _unexpected)


def _batch_release_args(run_id):
    urls = [
        f"https://example.test/{table}_late.csv"
        for table in ("customers", "orders", "labels")
    ]
    return [*urls, "--mode", "release", "--final-test-run-id", run_id]


def test_three_url_release_respects_lock_before_receipt_or_batch_work(
    local_tracker, no_batch_effects, monkeypatch, capsys
):
    monkeypatch.setattr(retrain, "MlflowClient", _unexpected)
    monkeypatch.setattr(batch, "build_inputs", _unexpected)
    assert batch.main(_batch_release_args("a" * 32)) == 1
    assert "holdout setting off" in capsys.readouterr().err


def test_three_url_release_verifies_receipt_before_pins_or_batch_work(
    release_policy, local_tracker, no_batch_effects, monkeypatch, capsys
):
    client, experiment_id = local_tracker
    wrong_window = replace(
        release_policy, test_start=release_policy.test_start + timedelta(days=1)
    )
    wrong_id = _final_test_run(client, experiment_id, wrong_window)
    monkeypatch.setattr(batch, "build_inputs", _unexpected)
    for run_id, message in (
        ("a" * 32, "Could not verify the #23 run in this MLflow store"),
        (wrong_id, "requires a completed #23 run for the configured test window"),
    ):
        assert batch.main(_batch_release_args(run_id)) == 1
        assert message in capsys.readouterr().err


def test_three_url_release_requires_explicit_pins(
    release_policy, local_tracker, no_batch_effects, monkeypatch, capsys
):
    client, experiment_id = local_tracker
    run_id = _final_test_run(client, experiment_id, release_policy)
    monkeypatch.delenv("RETRAIN_VALIDATION_CSV", raising=False)
    assert batch.main(_batch_release_args(run_id)) == 1
    assert "Set RETRAIN_VALIDATION_CSV" in capsys.readouterr().err


def test_release_refuses_input_factory_tracking_store_change(
    release_policy, local_tracker, tmp_path
):
    client, experiment_id = local_tracker
    run_id = _final_test_run(client, experiment_id, release_policy)

    def build():
        mlflow.set_tracking_uri(f"sqlite:///{tmp_path / 'other.db'}")

    with pytest.raises(ValueError, match="changed the MLflow tracking store"):
        retrain.run_release_mode(
            None,
            build,
            batch_id="late",
            final_test_run_id=run_id,
            train_candidate=_unexpected,
            score_rows=_unexpected,
        )


def test_release_reader_refuses_policy_drift_before_sql(release_policy):
    previous = replace(
        release_policy, train_start=release_policy.train_start - timedelta(days=1)
    )
    with pytest.raises(ValueError, match="split policy changed"):
        rds_reads.read_release_snapshot(None, expected_policy=previous)


def test_release_rejects_inconsistent_validation_history():
    frozen = _rows().assign(customer_id="c1")
    shifted = frozen.copy()
    shifted.loc[0, "order_date"] = "2023-01-01"
    with pytest.raises(ValueError, match="disagrees with frozen validation"):
        retrain._release_validation_overlap(shifted, frozen)


def test_release_refuses_batch_without_eligible_labelled_orders(
    release_policy, local_tracker, monkeypatch
):
    client, experiment_id = local_tracker
    run_id = _final_test_run(client, experiment_id, release_policy)
    validation = _rows().assign(order_date="2040-03-01")
    inputs = retrain.team_evaluation_inputs(
        validation, champion_run_id="fabricated-champion", champion_model=None
    )
    monkeypatch.setattr(
        retrain,
        "read_release_snapshot",
        lambda _, **kwargs: (
            validation.assign(batch_id="base"),
            {"excluded_date_rows": 0},
        ),
    )
    with pytest.raises(ValueError, match="no eligible labelled rows for batch absent"):
        retrain.run_release_mode(
            None,
            lambda: inputs,
            batch_id="absent",
            final_test_run_id=run_id,
            train_candidate=_unexpected,
            score_rows=_unexpected,
        )


def test_release_refuses_while_final_test_is_enabled(release_policy, monkeypatch):
    policy = replace(release_policy, final_evaluation_enabled=True)
    monkeypatch.setattr(splitting, "load_policy", lambda: policy)
    with pytest.raises(ValueError, match="final_evaluation_enabled=false"):
        rds_reads.read_release_snapshot(None, expected_policy=policy)


def test_three_url_evaluation_with_unlocked_holdout_stops_before_batch_work(
    release_policy, local_tracker, no_batch_effects, monkeypatch, capsys
):
    monkeypatch.setattr(batch, "load_policy", lambda: release_policy)
    monkeypatch.setattr(batch, "build_inputs", _unexpected)
    assert batch.main(_batch_release_args("a" * 32)[:3]) == 1
    assert (
        "evaluation requires the #6 test holdout to be locked"
        in capsys.readouterr().err
    )
