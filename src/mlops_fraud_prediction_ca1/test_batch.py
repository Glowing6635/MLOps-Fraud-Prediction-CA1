import functools
import hashlib
import http.server
import re
import threading
from pathlib import Path

import mlflow
import mlflow.sklearn
import pandas as pd
import pytest
import skops.io
from mlflow import MlflowClient

from . import batch, models, retrain, retrain_inputs
from .config import SettingError, load_settings
from .training import ORDER_FEATURE_COLUMNS

URLS = [f"https://example.test/{name}?sig=private" for name in ("c", "o", "l")]


@pytest.mark.parametrize(
    "args", [URLS[:2], [*URLS, URLS[0]], ["customers.csv", *URLS[1:]]]
)
def test_bad_arguments_stop_before_configuration(args, monkeypatch, capsys):
    monkeypatch.setattr(batch, "load_settings", lambda: pytest.fail("read config"))
    with pytest.raises(SystemExit) as exc:
        batch.main(args)
    assert exc.value.code == 2
    assert "private" not in capsys.readouterr().err


def test_missing_configuration(monkeypatch, capsys):
    def missing():
        raise SettingError("Set DB_HOST")

    monkeypatch.setattr(batch, "load_settings", missing)
    assert batch.main(URLS) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "Set DB_HOST" in output.err


@pytest.fixture
def mlflow_settings(tmp_path, monkeypatch):
    """Settings for a made-up database and a throwaway MLflow store in `tmp_path`."""
    monkeypatch.chdir(tmp_path)  # MLflow stores artifacts under the working folder.
    tracking_uri = f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}"
    monkeypatch.setenv("MLFLOW_TRACKING_URI", tracking_uri)
    monkeypatch.setenv("MLFLOW_EXPERIMENT_NAME", "pipeline-test")
    monkeypatch.delenv("MLFLOW_REGISTRY_URI", raising=False)
    monkeypatch.delenv("MLFLOW_EXPERIMENT_ID", raising=False)
    monkeypatch.setattr(mlflow.tracking._tracking_service.utils, "_tracking_uri", None)
    monkeypatch.setattr(mlflow.tracking._model_registry.utils, "_registry_uri", None)
    monkeypatch.setattr(mlflow.tracking.fluent, "_active_experiment_id", None)
    settings = load_settings(
        {
            "DB_HOST": "db.example",
            "DB_NAME": "practice",
            "DB_USER": "private-db-user",
            "DB_PASSWORD": "private-db-password",
            "MLFLOW_TRACKING_URI": tracking_uri,
            "MLFLOW_EXPERIMENT_NAME": "pipeline-test",
            "MLFLOW_TRACKING_USERNAME": "private-mlflow-user",
            "MLFLOW_TRACKING_PASSWORD": "private-mlflow-password",
        }
    )
    monkeypatch.setattr(batch, "load_settings", lambda: settings)
    return settings


@pytest.fixture
def file_server(tmp_path):
    """A local web server for the files in `tmp_path`, standing in for the batch links."""
    handler = functools.partial(
        http.server.SimpleHTTPRequestHandler, directory=str(tmp_path)
    )
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def _practice_batch(write_batch):
    """60 orders: 40 in the training window and 20 in validation.

    Order o1's label is 2, which cleaning stores as missing, so 39 train the model.
    """
    customers = [
        f"MY,c{i},true,1.0,0.0,0.0,10.0,0.0,2022-10-01 10:00:00" for i in range(10)
    ]
    orders, labels = [], []
    for i in range(60):
        day = f"2023-01-{1 + i % 28:02d}" if i < 40 else f"2023-04-{1 + i % 10:02d}"
        fraud = int(i % 4 == 0 or i == 59)
        value = 100.0 if fraud else 10.0
        orders.append(f"MY,o{i},Delivery,Credit Card,{value},1.0,0.0,{day}")
        labels.append(f"MY,o{i},c{i % 10},{2 if i == 1 else fraud}")
    return write_batch("b1", customers, orders, labels)


def _without_times(text: str) -> list[str]:
    return re.sub(r"\d+\.\d s", "T s", text).splitlines()


def _register_champion(tracking_uri: str) -> str:
    """Register a tiny `fraud-candidate@champion` in the test MLflow store."""
    fit_rows = pd.DataFrame(
        {
            "payment_method": ["credit card", "balance"],
            "collect_type": ["delivery", "pickup"],
            "order_value": [10.0, 100.0],
            "num_items_ordered": [1.0, 2.0],
        }
    )[list(ORDER_FEATURE_COLUMNS)]
    champion = models.baseline_model().fit(fit_rows, [0, 1])
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment("champion-seed")
    with mlflow.start_run(run_name="champion-seed") as run:
        mlflow.sklearn.log_model(
            champion,
            name="model",
            registered_model_name="fraud-candidate",
            skops_trusted_types=skops.io.get_untrusted_types(
                data=skops.io.dumps(champion)
            ),
        )
        run_id = run.info.run_id
    MlflowClient(
        tracking_uri=tracking_uri, registry_uri=tracking_uri
    ).set_registered_model_alias("fraud-candidate", "champion", "1")
    return run_id


@pytest.fixture
def pinned_inputs(tmp_path, mlflow_settings, monkeypatch):
    champion_run_id = _register_champion(mlflow_settings.mlflow_tracking_uri)
    path = tmp_path / "frozen-validation.csv"
    rows = pd.DataFrame(
        {
            "order_id": [f"o{i}" for i in range(40, 59)],
            "country_code": "MY",
            "customer_id": [f"c{i % 10}" for i in range(40, 59)],
            "order_date": [f"2023-04-{1 + i % 10:02d}" for i in range(40, 59)],
            "collect_type": "delivery",
            "payment_method": "credit card",
            "order_value": [100.0 if i % 4 == 0 else 10.0 for i in range(40, 59)],
            "num_items_ordered": 1.0,
            "is_fraud": [int(i % 4 == 0) for i in range(40, 59)],
        }
    )
    rows.to_csv(path, index=False)
    pins = {
        "RETRAIN_VALIDATION_CSV": str(path),
        "RETRAIN_VALIDATION_SHA256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "RETRAIN_CHAMPION_MODEL_NAME": "fraud-candidate",
        "RETRAIN_CHAMPION_MODEL_VERSION": "1",
        "RETRAIN_CHAMPION_RUN_ID": champion_run_id,
    }
    for name, value in pins.items():
        monkeypatch.setenv(name, value)
    return rows, champion_run_id


@pytest.mark.parametrize(
    ("setting", "value", "error"),
    [
        ("RETRAIN_VALIDATION_CSV", None, "Set RETRAIN_VALIDATION_CSV"),
        (
            "RETRAIN_VALIDATION_SHA256",
            "0" * 64,
            "does not match RETRAIN_VALIDATION_SHA256",
        ),
        ("RETRAIN_CHAMPION_RUN_ID", "0" * 32, "belongs to a different MLflow run"),
    ],
)
def test_bad_pins_stop_before_fetch_or_load(
    pinned_inputs, setting, value, error, monkeypatch, capsys
):
    if value is None:
        monkeypatch.delenv(setting)
    else:
        monkeypatch.setenv(setting, value)
    monkeypatch.setattr(
        batch, "read_batch", lambda *args, **kwargs: pytest.fail("fetch")
    )
    monkeypatch.setattr(batch, "load_batch", lambda *args: pytest.fail("load"))

    assert batch.main(URLS) == 1

    output = capsys.readouterr()
    assert output.err.startswith("Batch stopped: ")
    assert error in output.err
    assert "Clean and load:" not in output.out
    assert mlflow.get_experiment_by_name("pipeline-test") is None


def test_frozen_export_preserves_an_order_without_a_customer(tmp_path):
    csv = tmp_path / "validation.csv"
    csv.write_text(
        "country_code,order_id,customer_id,order_date,is_fraud,collect_type,"
        "payment_method,order_value,num_items_ordered\n"
        "MY,001,,2023-04-01,1,delivery,balance,9.5,1\n"
    )
    rows = retrain_inputs._validation_export(
        csv, hashlib.sha256(csv.read_bytes()).hexdigest()
    )
    assert list(rows["order_id"]) == ["001"]
    assert rows["customer_id"].isna().all()


def test_a_stale_champion_pin_stops_before_fetch(pinned_inputs, monkeypatch, capsys):
    client = MlflowClient()
    newer = client.copy_model_version("models:/fraud-candidate/1", "fraud-candidate")
    client.set_registered_model_alias("fraud-candidate", "champion", newer.version)
    monkeypatch.setattr(
        batch, "read_batch", lambda *args, **kwargs: pytest.fail("fetch")
    )

    assert batch.main(URLS) == 1
    assert (
        "Pinned champion does not match the current champion alias"
        in capsys.readouterr().err
    )


def test_a_batch_runs_every_stage_within_its_budget_and_reports(
    database,
    write_batch,
    file_server,
    pinned_inputs,
    mlflow_settings,
    monkeypatch,
    capsys,
):
    frozen_rows, champion_run_id = pinned_inputs
    compare = []
    snapshot_calls = []
    score = batch.score_labelled_rows
    train = batch.train
    read_snapshot = batch.read_training_snapshot

    def score_champion(model, rows, **kwargs):
        compare.append(("champion", rows))
        return score(model, rows, **kwargs)

    def train_candidate(model, *, labelled_windows, tags, **kwargs):
        compare.append((tags["model"], labelled_windows[1]))
        return train(model, labelled_windows=labelled_windows, tags=tags, **kwargs)

    def read_training_snapshot(engine, **kwargs):
        snapshot_calls.append(engine)
        return read_snapshot(engine, **kwargs)

    monkeypatch.setattr(batch, "score_labelled_rows", score_champion)
    monkeypatch.setattr(batch, "train", train_candidate)
    monkeypatch.setattr(batch, "read_training_snapshot", read_training_snapshot)
    monkeypatch.setattr(batch, "create_db_engine", lambda settings: database)
    files = _practice_batch(write_batch)
    urls = [f"{file_server}/{Path(path).name}" for path in files]

    assert batch.main(urls) == 0
    assert snapshot_calls == [database]
    assert [name for name, _ in compare] == [
        "champion",
        "boosted-trees-v2",
        "baseline-logistic",
    ]
    for _, scored in compare:
        pd.testing.assert_frame_equal(scored, frozen_rows, check_dtype=False)

    experiment = mlflow.get_experiment_by_name("pipeline-test").experiment_id
    runs = mlflow.search_runs([experiment], output_format="list")
    runs = {r.data.tags["model"]: r for r in runs if "model" in r.data.tags}
    assert set(runs) == {"boosted-trees-v2", "baseline-logistic"}
    etl_run_id = runs["boosted-trees-v2"].data.tags["etl_run_id"]
    assert all(r.data.tags["batch_id"] == "b1" for r in runs.values())
    assert all(r.data.tags["champion_run_id"] == champion_run_id for r in runs.values())
    assert all(r.data.metrics["train_orders"] == 39 for r in runs.values())
    lines = _without_times(capsys.readouterr().out)
    assert "MLflow runs logged: 2" in lines
    assert (
        f"MLflow runs: {mlflow_settings.mlflow_tracking_uri}/#/experiments/"
        f"{experiment}?searchFilter=tags.etl_run_id%20%3D%20%27{etl_run_id}%27"
    ) in lines
    assert lines[-1] == "Total: T s of 180 s"


def test_run_batch_wires_retrain_offline_and_isolates_candidate_failures(
    write_batch, file_server, pinned_inputs, monkeypatch, capsys
):
    files = _practice_batch(write_batch)
    urls = [f"{file_server}/{Path(path).name}" for path in files]

    _, champion_run_id = pinned_inputs
    train_rows = pd.DataFrame(
        {
            "order_id": [f"o{i}" for i in range(40)],
            "country_code": "MY",
            "customer_id": [f"c{i % 10}" for i in range(40)],
            "order_date": [f"2023-01-{1 + i % 28:02d}" for i in range(40)],
            "batch_id": "b1",
            "collect_type": "delivery",
            "payment_method": "credit card",
            "order_value": [100.0 if i % 4 == 0 else 10.0 for i in range(40)],
            "num_items_ordered": 1,
            "is_fraud": [None if i == 1 else int(i % 4 == 0) for i in range(40)],
        }
    )

    class _FakeEngine:
        def dispose(self):
            return None

    monkeypatch.setattr(batch, "create_db_engine", lambda settings: _FakeEngine())
    monkeypatch.setattr(batch, "load_batch", lambda engine, parsed: None)
    monkeypatch.setattr(
        batch,
        "read_training_snapshot",
        lambda engine, **kwargs: (
            train_rows,
            {"excluded_date_rows": 0, "excluded_late_rows": 0},
        ),
    )
    counts_seq = iter(
        [
            {"batches": 0, "customers": 0, "orders": 0, "labels": 0},
            {"batches": 1, "customers": 10, "orders": 60, "labels": 60},
        ]
    )
    monkeypatch.setattr(batch, "_count_rows", lambda engine: next(counts_seq))

    assert batch.main(urls) == 0
    out_ok = _without_times(capsys.readouterr().out)
    assert "MLflow runs logged: 2" in out_ok
    assert "Report: T s of 15 s" in out_ok

    experiment = mlflow.get_experiment_by_name("pipeline-test").experiment_id
    runs = [
        r
        for r in mlflow.search_runs([experiment], output_format="list")
        if "model" in r.data.tags
    ]
    assert {r.data.tags["model"] for r in runs} == {
        "boosted-trees-v2",
        "baseline-logistic",
    }
    assert all(r.data.tags["champion_run_id"] == champion_run_id for r in runs)
    assert all(r.data.tags["champion_eligible"] == "False" for r in runs)

    # Candidate failure isolates one broken model, logs the survivor, and exits 1.
    def _broken_manifest(validation_rows, *, champion_run_id, champion_model, k=250):
        base = retrain.team_evaluation_inputs(
            validation_rows,
            champion_run_id=champion_run_id,
            champion_model=champion_model,
            k=k,
        )
        return retrain.EvaluationInputs(
            models=(
                base.models[0],
                retrain.ModelSpec(
                    "baseline-logistic",
                    "SpiralSky",
                    lambda: (_ for _ in ()).throw(RuntimeError("boom")),
                ),
            ),
            engineers=base.engineers,
            validation_rows=base.validation_rows,
            k=base.k,
            champion_run_id=base.champion_run_id,
            champion_model=base.champion_model,
            seed=base.seed,
        )

    monkeypatch.setattr(retrain_inputs, "team_evaluation_inputs", _broken_manifest)
    monkeypatch.setattr(
        batch,
        "_count_rows",
        lambda engine: {"batches": 1, "customers": 10, "orders": 60, "labels": 60},
    )
    assert batch.main(urls) == 1
    captured = capsys.readouterr()
    assert "Train and log: failed after" in captured.out
    assert "Candidate retraining failed: baseline-logistic" in captured.err


def test_a_failed_download_stops_the_run_at_its_stage(
    file_server, pinned_inputs, capsys
):
    tables = ("customers", "orders", "labels")
    urls = [f"{file_server}/{table}_b1.csv" for table in tables]

    assert batch.main(urls) == 1

    output = capsys.readouterr()
    assert _without_times(output.out)[4:] == [
        "Champion model from the server",
        "Fetch and validate: failed after T s of 25 s",
        "Total: T s of 180 s",
    ]
    assert "Batch stopped: Downloading customers_b1.csv failed with HTTP 404" in (
        output.err
    )


def _pinned_champion(settings):
    mlflow.set_tracking_uri(settings.mlflow_tracking_uri)
    version = mlflow.MlflowClient().get_model_version_by_alias(
        "fraud-candidate", "champion"
    )
    return version.run_id, batch._champion_loader()(version)


def test_the_champion_is_saved_locally_and_used_while_the_alias_is_unchanged(
    mlflow_settings, tmp_path, monkeypatch, capsys
):
    run_id = _register_champion(mlflow_settings.mlflow_tracking_uri)
    monkeypatch.setenv("TRAINING_CACHE_DIR", str(tmp_path))

    first_id, first = _pinned_champion(mlflow_settings)
    assert first_id == run_id
    assert "Champion model from the server" in capsys.readouterr().out
    assert (tmp_path / "champion" / "champion.json").exists()

    def no_download(*args, **kwargs):
        pytest.fail("downloaded the model again")

    load_model = mlflow.sklearn.load_model

    def only_local(uri, *args, **kwargs):
        assert not str(uri).startswith("models:/"), "loaded from the server"
        return load_model(uri, *args, **kwargs)

    monkeypatch.setattr(mlflow.artifacts, "download_artifacts", no_download)
    monkeypatch.setattr(mlflow.sklearn, "load_model", only_local)
    second_id, second = _pinned_champion(mlflow_settings)
    assert second_id == run_id
    assert "Champion model from the local copy" in capsys.readouterr().out
    rows = pd.DataFrame({name: [1.0, 2.0] for name in ORDER_FEATURE_COLUMNS})
    assert list(first.predict_proba(rows)[:, 1]) == list(
        second.predict_proba(rows)[:, 1]
    )


def test_a_changed_champion_copy_is_replaced_from_the_server(
    mlflow_settings, tmp_path, monkeypatch, capsys
):
    _register_champion(mlflow_settings.mlflow_tracking_uri)
    monkeypatch.setenv("TRAINING_CACHE_DIR", str(tmp_path))
    _pinned_champion(mlflow_settings)
    capsys.readouterr()
    saved = next((tmp_path / "champion" / "model").rglob("MLmodel"))
    saved.write_text(
        saved.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8"
    )

    _pinned_champion(mlflow_settings)
    assert "Champion model from the server" in capsys.readouterr().out
    _pinned_champion(mlflow_settings)
    assert "Champion model from the local copy" in capsys.readouterr().out


def test_warm_cache_saves_the_rows_and_the_champion_and_says_where(
    monkeypatch, tmp_path, capsys
):
    from types import SimpleNamespace

    calls = []
    rows = pd.DataFrame()
    rows.attrs["source"] = "database"
    monkeypatch.setenv("TRAINING_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(
        batch, "load_settings", lambda: SimpleNamespace(mlflow_tracking_uri="file:///x")
    )
    monkeypatch.setattr(
        batch, "create_db_engine", lambda s: SimpleNamespace(dispose=lambda: None)
    )

    def training(engine, cache_dir):
        calls.append(("train", cache_dir))
        return rows, {}

    monkeypatch.setattr(batch, "read_training_snapshot", training)
    monkeypatch.setattr(batch, "_pinned_inputs", lambda: calls.append("champion"))
    # The fake settings must not change the tracking address for later tests.
    monkeypatch.setattr(batch.mlflow, "set_tracking_uri", lambda uri: None)

    assert batch.warm_cache([]) == 0
    assert calls == [("train", tmp_path), "champion"]
    assert "Training rows from the database" in capsys.readouterr().out


def test_warm_cache_refuses_when_saved_copies_are_off(monkeypatch, capsys):
    monkeypatch.setenv("TRAINING_CACHE_DIR", "off")
    monkeypatch.setattr(batch, "load_settings", lambda: pytest.fail("read config"))
    assert batch.warm_cache([]) == 1
    assert "nothing to save" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("uri", "remote"),
    [
        ("http://mlflow.example.test", True),
        ("HTTPS://mlflow.example.test/", True),
        ("sqlite:///mlflow.db", False),
        ("file:///tmp/mlruns", False),
        ("./mlruns", False),
    ],
)
def test_candidates_are_trained_at_the_same_time_only_against_a_server(uri, remote):
    assert batch._is_remote(uri) is remote
