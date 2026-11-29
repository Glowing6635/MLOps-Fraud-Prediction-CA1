import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

import mlflow.sklearn
import pytest

from . import batch
from .config import SettingError, load_settings
from .retrain_inputs import _validation_export
from .training import score_labelled_rows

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


@pytest.mark.parametrize("invalid_csv", [True, False])
def test_preflight_order_and_output(monkeypatch, capsys, invalid_csv):
    settings = load_settings(
        {
            "DB_HOST": "db.example",
            "DB_NAME": "practice",
            "DB_USER": "private-db-user",
            "DB_PASSWORD": "private-db-password",
            "MLFLOW_TRACKING_URI": "https://private-mlflow.example",
            "MLFLOW_EXPERIMENT_NAME": "rehearsal",
            "MLFLOW_TRACKING_USERNAME": "private-mlflow-user",
            "MLFLOW_TRACKING_PASSWORD": "private-mlflow-password",
        }
    )
    monkeypatch.setattr(batch, "load_settings", lambda: settings)

    def fetch(*urls, timeout):
        target, name, experiment, invocation = capsys.readouterr().out.splitlines()
        assert target == "Database host: db.example"
        assert name == "Database name: practice"
        assert experiment == "MLflow experiment: rehearsal"
        assert re.fullmatch(r"ETL run ID: [0-9a-f]{32}", invocation)
        assert list(urls) == URLS
        assert timeout == 10
        if invalid_csv:
            raise batch.BatchError("bad CSV")

    def build_inputs():
        assert not invalid_csv, "Invalid CSV must stop input construction"
        raise ValueError("Pinned champion registration must be READY.")

    monkeypatch.setattr(batch, "read_batch", fetch)
    monkeypatch.setattr(batch, "build_inputs", build_inputs)
    monkeypatch.setattr(
        batch.config, "create_db_engine", lambda _: pytest.fail("opened database")
    )
    assert batch.main(URLS) == 1
    error = "bad CSV" if invalid_csv else "Pinned champion registration must be READY."
    assert capsys.readouterr().err == f"Batch stopped: {error}\n"


def test_missing_configuration(monkeypatch, capsys):
    def missing():
        raise SettingError("Set DB_HOST")

    monkeypatch.setattr(batch, "load_settings", missing)
    assert batch.main(URLS) == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "Set DB_HOST" in output.err


def test_run_batch_wires_retrain_offline_and_isolates_candidate_failures(tmp_path):
    script = Path(__file__).resolve().parents[2] / "scripts" / "p25_practice.py"

    def practice(*args):
        return subprocess.run(
            [sys.executable, str(script), "--out", str(tmp_path), *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=90,
            env={**os.environ, "OMP_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "2"},
        )

    prepared = practice("--prepare-offline", "--defer-incoming")
    assert prepared.returncode == 0, prepared.stderr

    uri = f"sqlite:///{tmp_path / 'mlflow.db'}"
    client = mlflow.MlflowClient(tracking_uri=uri, registry_uri=uri)
    champion = client.get_model_version("p25-offline-champion", "1")
    aliases_before = client.get_registered_model("p25-offline-champion").aliases
    experiment = client.get_experiment_by_name("p25-offline-retrain")
    normal = practice("--run-offline")
    assert normal.returncode == 0, normal.stderr
    broken = practice("--run-offline", "--fail-baseline")
    assert broken.returncode == 1, broken.stderr
    assert "Injected offline baseline failure" in broken.stdout
    assert "loaded={'customers': 11, 'orders': 11, 'labels': 11}" in normal.stdout
    assert (
        "already_stored={'customers': 11, 'orders': 11, 'labels': 11}" in broken.stdout
    )

    invocation_ids = set()
    digests = set()
    recipes = {
        "baseline": ("spiralsky", "False", "None"),
        "boosted-trees": ("glowing6635", "False", "None"),
        "boosted-trees-v2": ("glowing6635", "True", "14.0"),
        "boosted-trees-v2-country-only": ("glowing6635", "True", "None"),
    }
    pinned = client.get_run(champion.run_id)
    assert pinned.data.params["country_input"] == "True"
    assert client.get_registered_model("p25-offline-champion").aliases == aliases_before
    assert (
        client.get_model_version("p25-offline-champion", "1").run_id == champion.run_id
    )
    assert [model.name for model in client.search_registered_models()] == [
        "p25-offline-champion"
    ]

    path = tmp_path / "validation.csv"
    validation = _validation_export(path, hashlib.sha256(path.read_bytes()).hexdigest())
    assert validation.order_id.duplicated().any()
    assert not validation.duplicated(["country_code", "order_id"]).any()

    for trial, names in ((normal, set(recipes)), (broken, set(recipes) - {"baseline"})):
        assert trial.stderr.count("SQLite fixture training snapshots=1") == 1
        assert "SQLite fixture training snapshots=2" not in trial.stderr
        assert "Final-evaluation access" not in trial.stderr
        invocation = re.search(r"ETL run ID: ([0-9a-f]{32})", trial.stdout)[1]
        invocation_ids.add(invocation)
        runs = client.search_runs(
            [experiment.experiment_id], f"tags.etl_run_id = '{invocation}'"
        )
        assert len(runs) == len(names)
        assert {run.data.tags["model"] for run in runs} == names
        for run in runs:
            tags, params, metrics = run.data.tags, run.data.params, run.data.metrics
            owner, country, half_life = recipes[tags["model"]]
            assert run.info.run_name == f"{tags['model']}-p25-practice-{invocation}"
            assert tags["owner"] == owner
            assert tags["batch_id"] == "p25-practice"
            assert tags["retrain_mode"] == "evaluation"
            assert tags["scores_out_of_sample"] == "True"
            assert tags["champion_eligible"] == "False"
            assert tags["champion_run_id"] == champion.run_id
            assert params["data_source"] == "labelled_windows"
            assert params["country_input"] == country
            assert params["recency_half_life_days"] == half_life
            if country == "True":
                assert params["histgradientboostingclassifier__random_state"] == "0"
            digests.add(tags["validation_sha256"])
            assert metrics["train_orders"] == 20
            assert metrics["train_old_rows"] == 12
            assert metrics["train_new_rows"] == 8
            assert metrics["excluded_rows"] == metrics["excluded_late_rows"] == 3
            assert metrics["excluded_invalid_label_rows"] == 0
            assert metrics["validation_orders"] == 6
            assert (
                metrics["champion_average_precision"]
                == pinned.data.metrics["average_precision"]
            )
            assert metrics["model_size_bytes"] > 0
            if trial is normal:
                (logged_model,) = client.search_logged_models(
                    [experiment.experiment_id],
                    filter_string=f"source_run_id = '{run.info.run_id}'",
                )
                model = mlflow.sklearn.load_model(logged_model.artifact_location)
                assert ("country_code" in model.feature_names_in_) == (
                    country == "True"
                )
                report = score_labelled_rows(model, validation, k=250)
                assert report.average_precision == metrics["average_precision"]
    assert len(invocation_ids) == 2
    assert len(digests) == 1
