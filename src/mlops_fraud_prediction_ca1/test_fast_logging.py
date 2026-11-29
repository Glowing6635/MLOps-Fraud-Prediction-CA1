"""Tests for logging a run to a distant server in few requests, with fakes for the server."""

import threading
from pathlib import Path
from types import SimpleNamespace

import mlflow
import numpy as np
import pandas as pd
import pytest

from mlops_fraud_prediction_ca1 import fast_logging, retrain, training
from mlops_fraud_prediction_ca1.diagnostics import build_diagnostics
from mlops_fraud_prediction_ca1.test_retrain import (  # noqa: F401
    _candidate,
    _fake_result,
    _score_champion,
    _snapshot,
    inputs,
    tracker,
)

DIAGNOSTIC_FILES = {
    "precision_recall_curve.json",
    "confusion_matrix_at_k2.json",
    "errors_by_country.json",
    "errors_by_payment_method.json",
    "errors_by_order_value_band.json",
}


def _diagnostics():
    keys = pd.DataFrame(
        {
            "order_date": ["2023-03-28"] * 6,
            "country_code": ["PK", "PK", "PK", "MY", "MY", "MY"],
            "order_id": list("abcdef"),
            "is_fraud": [1, 1, 0, 0, 1, 0],
        }
    )
    features = pd.DataFrame(
        {
            "payment_method": ["cod", "cod", "card", "card", None, "cod"],
            "order_value": [1.0, 3.0, 12.99, 30.0, np.nan, 7.9],
        }
    )
    return build_diagnostics(keys, features, [0.9, 0.8, 0.7, 0.6, 0.5, 0.1], k=2)


def _run():
    return SimpleNamespace(
        info=SimpleNamespace(run_id="run-1", artifact_uri="s3://bucket/run-1")
    )


def _save_model(target: Path):
    (target / "a" / "b").mkdir(parents=True)
    (target / "MLmodel").write_text("m")
    (target / "model.skops").write_text("s")
    (target / "requirements.txt").write_text("r")
    (target / "a" / "b" / "deep.txt").write_text("d")


class _Repository:
    def __init__(self):
        self.barrier = None
        self.fail_on = None
        self.sent = []
        self.guard = threading.Lock()

    def log_artifact(self, local_file, artifact_path=None):
        if self.barrier is not None:
            self.barrier.wait()
        name = Path(local_file).name
        if name == self.fail_on:
            raise OSError("upload failed")
        with self.guard:
            self.sent.append((name, artifact_path))


class _Client:
    def __init__(self):
        self.calls = []

    def log_batch(self, run_id, metrics=(), params=(), tags=()):
        self.calls.append(
            {
                "run_id": run_id,
                "metrics": list(metrics),
                "params": list(params),
                "tags": list(tags),
            }
        )


@pytest.fixture
def fake_server(monkeypatch):
    client = _Client()
    repository = _Repository()
    monkeypatch.setattr(fast_logging, "MlflowClient", lambda: client)
    monkeypatch.setattr(fast_logging, "get_artifact_repository", lambda uri: repository)
    return client, repository


def _log(params=None, tags=None, metrics=None):
    fast_logging.log_run_together(
        _run(),
        params=params or {},
        tags=tags or {},
        metrics=metrics or {},
        diagnostics=_diagnostics(),
        save_model=_save_model,
    )


def test_files_are_uploaded_at_the_same_time_into_the_right_folders(fake_server):
    _, repository = fake_server
    # Nine files: a sequential upload never gets three callers to the barrier.
    repository.barrier = threading.Barrier(3, timeout=10)
    _log()
    expected = {(name, "diagnostics") for name in DIAGNOSTIC_FILES} | {
        ("MLmodel", "model"),
        ("model.skops", "model"),
        ("requirements.txt", "model"),
        ("deep.txt", "model/a/b"),
    }
    assert len(repository.sent) == 9
    assert set(repository.sent) == expected


def test_a_file_at_the_top_has_no_folder(tmp_path, fake_server):
    _, repository = fake_server
    (tmp_path / "top.txt").write_text("t")
    (tmp_path / "x" / "y").mkdir(parents=True)
    (tmp_path / "x" / "y" / "z.txt").write_text("z")
    fast_logging._upload_together("uri", tmp_path)
    assert sorted(repository.sent, key=str) == [("top.txt", None), ("z.txt", "x/y")]


def test_a_run_takes_two_requests_and_converts_values(fake_server):
    client, _ = fake_server
    params = {f"p{i}": i for i in range(59)} | {"none": None, "flag": True}
    tags = {f"t{i}": f"v{i}" for i in range(15)} | {"dirty": False}
    metrics = {f"m{i}": i for i in range(29)}
    _log(params=params, tags=tags, metrics=metrics)
    assert len(client.calls) == 2
    first, second = client.calls
    assert first["run_id"] == second["run_id"] == "run-1"
    assert len(first["params"]) == 61 and not first["metrics"]
    assert len(first["tags"]) == 16
    logged = {p.key: p.value for p in first["params"]}
    assert (logged["none"], logged["flag"], logged["p3"]) == ("None", "True", "3")
    assert {t.key: t.value for t in first["tags"]}["dirty"] == "False"
    assert not second["params"]
    assert {m.key for m in second["metrics"]} == set(metrics)
    assert all(isinstance(m.value, float) for m in second["metrics"])
    assert {t.key for t in second["tags"]} == {
        "mlflow.loggedArtifacts",
        "order_value_bands",
    }
    assert all(isinstance(t.value, str) for t in second["tags"])


def test_more_than_a_hundred_parameters_or_tags_are_split(fake_server):
    client, _ = fake_server
    params = {f"p{i}": i for i in range(250)}
    tags = {f"t{i}": i for i in range(130)}
    _log(params=params, tags=tags, metrics={"m": 1})
    assert all(len(c["params"]) <= 100 and len(c["tags"]) <= 100 for c in client.calls)
    before_metrics = [c for c in client.calls if c["params"] or not c["metrics"]]
    assert sorted(p.key for c in client.calls for p in c["params"]) == sorted(params)
    own_tags = [t.key for c in before_metrics for t in c["tags"]]
    assert sorted(k for k in own_tags if k.startswith("t")) == sorted(tags)
    assert [len(c["metrics"]) for c in client.calls].count(1) == 1
    assert client.calls[0]["metrics"] == []
    assert len(client.calls[0]["params"]) == 100
    assert len(client.calls[0]["tags"]) == 100


def test_a_failed_upload_propagates_before_the_metrics(fake_server):
    client, repository = fake_server
    repository.fail_on = "MLmodel"
    with pytest.raises(OSError, match="upload failed"):
        _log(params={"a": 1}, metrics={"m": 1})
    assert len(client.calls) == 1
    assert not client.calls[0]["metrics"]


def _windows(manifest):
    rows, _ = _snapshot()
    return rows.dropna(subset=["is_fraud"]), manifest.validation_rows


def test_a_run_logged_together_matches_a_normal_run_and_loads(
    inputs,  # noqa: F811
    tracker,  # noqa: F811
    monkeypatch,
):
    # A local store is not safe for concurrent uploads.
    monkeypatch.setattr(fast_logging, "_WORKERS", 1)
    windows = _windows(inputs)
    together_id, _ = training.train(
        _candidate(), k=1, seed=42, labelled_windows=windows, upload_together=True
    )
    normal_id, _ = training.train(_candidate(), k=1, seed=42, labelled_windows=windows)
    together, normal = mlflow.get_run(together_id), mlflow.get_run(normal_id)
    assert together.info.status == "FINISHED"
    assert together.data.params == normal.data.params
    assert set(together.data.metrics) == set(normal.data.metrics)
    assert together.data.metrics["average_precision"] == pytest.approx(
        normal.data.metrics["average_precision"]
    )
    # Only a logged model object adds this tag.
    ignored = {"mlflow.log-model.history"}
    assert set(together.data.tags) - ignored == set(normal.data.tags) - ignored

    client = mlflow.MlflowClient()
    model_files = {a.path for a in client.list_artifacts(together_id, "model")}
    assert {"model/MLmodel", "model/model.skops"} <= model_files
    logged = {a.path for a in client.list_artifacts(together_id, "diagnostics")}
    assert logged == {
        "diagnostics/precision_recall_curve.json",
        "diagnostics/confusion_matrix_at_k1.json",
        "diagnostics/errors_by_country.json",
        "diagnostics/errors_by_payment_method.json",
        "diagnostics/errors_by_order_value_band.json",
    }

    rows = windows[1].head(3)
    expected = mlflow.sklearn.load_model(f"runs:/{normal_id}/model")
    loaded = mlflow.sklearn.load_model(f"runs:/{together_id}/model")
    assert np.allclose(loaded.predict_proba(rows), expected.predict_proba(rows))


def _train_kwargs_seen(monkeypatch, manifest, parallel):
    monkeypatch.setattr(retrain, "read_training_snapshot", lambda engine: _snapshot())
    seen = []

    def train_candidate(estimator, **kwargs):
        seen.append(kwargs)
        return "run", _fake_result()

    report = retrain.run_evaluation_mode(
        None,
        manifest,
        batch_id="new",
        train_candidate=train_candidate,
        score_rows=_score_champion,
        parallel=parallel,
    )
    assert report.exit_code == 0
    return seen


def test_retrain_uploads_together_only_when_candidates_run_in_parallel(
    inputs,  # noqa: F811
    monkeypatch,
):
    alone = _train_kwargs_seen(monkeypatch, inputs, parallel=False)
    assert len(alone) == 2
    assert all("upload_together" not in kwargs for kwargs in alone)
    together = _train_kwargs_seen(monkeypatch, inputs, parallel=True)
    assert len(together) == 2
    assert all(kwargs["upload_together"] is True for kwargs in together)


def test_a_failed_upload_makes_retrain_report_the_candidate(
    inputs,  # noqa: F811
    monkeypatch,
    fake_server,
):
    _, repository = fake_server
    repository.fail_on = "model.skops"
    monkeypatch.setattr(retrain, "read_training_snapshot", lambda engine: _snapshot())
    monkeypatch.setattr(training, "_use_experiment", lambda: None)
    monkeypatch.setattr(mlflow, "start_run", lambda nested: _Context(_run()))
    report = retrain.run_evaluation_mode(
        None,
        inputs,
        batch_id="new",
        train_candidate=training.train,
        score_rows=_score_champion,
        parallel=True,
    )
    assert report.exit_code == 1
    assert set(report.failures) == {"first", "last"}
    assert all("upload failed" in text for text in report.failures.values())


class _Context:
    def __init__(self, run):
        self.run = run

    def __enter__(self):
        return self.run

    def __exit__(self, *exc):
        return False


def test_a_skops_file_is_rewritten_smaller_and_still_loads(tmp_path):
    import io
    import zipfile

    import skops.io
    from sklearn.linear_model import LogisticRegression

    model = LogisticRegression().fit([[0.0], [1.0], [2.0], [3.0]], [0, 0, 1, 1])
    target = tmp_path / "model" / "model.skops"
    target.parent.mkdir()
    skops.io.dump(model, target)
    before = target.stat().st_size
    assert {i.compress_type for i in zipfile.ZipFile(target).infolist()} == {
        zipfile.ZIP_STORED
    }

    fast_logging._compress_skops(tmp_path)

    kinds = {i.compress_type for i in zipfile.ZipFile(target).infolist()}
    assert kinds == {zipfile.ZIP_DEFLATED}
    assert target.stat().st_size < before
    assert not list(tmp_path.rglob("*.tmp"))
    data = target.read_bytes()
    loaded = skops.io.load(
        io.BytesIO(data), trusted=skops.io.get_untrusted_types(data=data)
    )
    assert list(loaded.predict([[0.0], [3.0]])) == list(model.predict([[0.0], [3.0]]))


def test_a_skops_file_that_cannot_be_rewritten_is_left_as_it_was(tmp_path):
    target = tmp_path / "model.skops"
    target.write_bytes(b"not a zip file")
    fast_logging._compress_skops(tmp_path)
    assert target.read_bytes() == b"not a zip file"
    assert not list(tmp_path.rglob("*.tmp"))
