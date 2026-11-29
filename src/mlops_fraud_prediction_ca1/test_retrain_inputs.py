import hashlib
from types import SimpleNamespace

import pytest
from sklearn.dummy import DummyClassifier

from . import retrain_inputs

_VALIDATION = (
    "country_code,order_id,customer_id,order_date,is_fraud,"
    "collect_type,payment_method,order_value,num_items_ordered\n"
    "MY,001,009,2023-03-27,0,delivery,credit card,15.00,1\n"
    "MY,002,008,2023-04-16,1,delivery,credit card,,2\n"
)
_RUN_ID = "0123456789abcdef" * 2


@pytest.fixture
def validation(tmp_path, monkeypatch):
    path = tmp_path / "validation.csv"
    path.write_text(_VALIDATION, encoding="utf-8")
    for name, value in {
        "RETRAIN_VALIDATION_CSV": str(path),
        "RETRAIN_VALIDATION_SHA256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "RETRAIN_CHAMPION_MODEL_NAME": "fraud-candidate",
        "RETRAIN_CHAMPION_MODEL_VERSION": "1",
        "RETRAIN_CHAMPION_RUN_ID": _RUN_ID,
    }.items():
        monkeypatch.setenv(name, value)
    return path


@pytest.mark.parametrize(
    ("change", "update_digest", "error"),
    [
        ("2023-03-27", False, "does not match"),
        ("2023-03-27", True, "exclusively from"),
        ("MY,002", True, "unique labelled orders"),
    ],
)
def test_factory_rejects_invalid_validation_before_registry_lookup(
    validation, monkeypatch, change, update_digest, error
):
    replacement = "MY,001" if change.startswith("MY") else "2025-01-06"
    validation.write_text(_VALIDATION.replace(change, replacement), encoding="utf-8")
    if update_digest:
        monkeypatch.setenv(
            "RETRAIN_VALIDATION_SHA256",
            hashlib.sha256(validation.read_bytes()).hexdigest(),
        )

    def unreachable():
        pytest.fail("Validation rejection must precede registry access")

    monkeypatch.setattr(retrain_inputs, "MlflowClient", unreachable)
    with pytest.raises(ValueError, match=error):
        retrain_inputs.build_inputs()


def test_factory_rejects_champion_version_from_another_run(validation, monkeypatch):
    def get_model_version(name, version):
        assert (name, version) == ("fraud-candidate", "1")
        return SimpleNamespace(run_id="f" * 32, status="READY")

    monkeypatch.setattr(
        retrain_inputs,
        "MlflowClient",
        lambda: SimpleNamespace(get_model_version=get_model_version),
    )
    with pytest.raises(ValueError, match="different MLflow run"):
        retrain_inputs.build_inputs()


@pytest.mark.parametrize(
    "registry_fields",
    [
        {},
        {"status": None},
        {"status": "PENDING_REGISTRATION"},
        {"status": "FAILED_REGISTRATION"},
        {"status": "unexpected private registry value"},
    ],
)
def test_factory_rejects_non_ready_champion_before_download(
    validation, monkeypatch, registry_fields
):
    version = SimpleNamespace(run_id=_RUN_ID, **registry_fields)
    monkeypatch.setattr(
        retrain_inputs,
        "MlflowClient",
        lambda: SimpleNamespace(get_model_version=lambda *_: version),
    )
    monkeypatch.setattr(
        retrain_inputs.mlflow.sklearn,
        "load_model",
        lambda _: pytest.fail("Non-READY model must not be downloaded"),
    )

    with pytest.raises(ValueError) as exc:
        retrain_inputs.build_inputs()
    assert str(exc.value) == (
        "Pinned champion registration must be READY. Ask the model custodian "
        "to check the configured version before retrying."
    )


def test_factory_binds_ready_champion_by_numeric_version(validation, monkeypatch):
    champion = DummyClassifier().fit([[0], [1]], [0, 1])
    monkeypatch.setenv("RETRAIN_CHAMPION_MODEL_VERSION", "12")

    def get_model_version(name, version):
        assert (name, version) == ("fraud-candidate", "12")
        return SimpleNamespace(run_id=_RUN_ID, status="READY")

    def load_model(uri):
        assert uri == "models:/fraud-candidate/12"
        return champion

    monkeypatch.setattr(
        retrain_inputs,
        "MlflowClient",
        lambda: SimpleNamespace(get_model_version=get_model_version),
    )
    monkeypatch.setattr(retrain_inputs.mlflow.sklearn, "load_model", load_model)

    inputs = retrain_inputs.build_inputs()
    assert inputs.champion_run_id == _RUN_ID
    assert inputs.champion_model is champion


def test_dated_rehearsal_roster_extends_frozen_recipes(validation, monkeypatch):
    from mlops_fraud_prediction_ca1.retrain_roster import DEFAULT_PATH, load_roster

    champion = DummyClassifier().fit([[0], [1]], [0, 1])
    version = SimpleNamespace(run_id=_RUN_ID, status="READY")
    monkeypatch.setattr(
        retrain_inputs,
        "MlflowClient",
        lambda: SimpleNamespace(get_model_version=lambda *_: version),
    )
    monkeypatch.setattr(retrain_inputs.mlflow.sklearn, "load_model", lambda _: champion)
    monkeypatch.delenv("RETRAIN_ROSTER_TOML", raising=False)

    default = retrain_inputs.build_inputs()
    rehearsal_path = DEFAULT_PATH.with_name("retrain_roster_rehearsal_2026-11-29.toml")
    monkeypatch.setenv("RETRAIN_ROSTER_TOML", str(rehearsal_path))
    rehearsal = retrain_inputs.build_inputs()

    assert (default.engineers, default.models) == load_roster()
    assert rehearsal.engineers == default.engineers
    assert rehearsal.models[:-1] == default.models
    recipe = rehearsal.models[-1]
    assert recipe.name == "spiralsky-boosted-trees-delayed-history"
    assert recipe.owner == "spiralsky"
    assert recipe.history_features
    assert recipe.country_input is False
    assert recipe.recency_half_life_days is None
    assert recipe.build().set_params(**recipe.params)[-1].random_state == 0
    assert rehearsal.champion_model is default.champion_model

    combined_path = DEFAULT_PATH.with_name(
        "retrain_roster_rehearsal_combined_2026-11-29.toml"
    )
    monkeypatch.setenv("RETRAIN_ROSTER_TOML", str(combined_path))
    combined = retrain_inputs.build_inputs()
    assert combined.engineers == rehearsal.engineers
    assert combined.models[:-1] == rehearsal.models
    recipe = combined.models[-1]
    assert recipe.name == "boosted-trees-v2-combined"
    assert recipe.owner == "glowing6635"
    assert recipe.history_features
    assert recipe.country_input is True
    assert recipe.recency_half_life_days == 14.0
    assert recipe.build().set_params(**recipe.params)[-1].random_state == 0
    assert combined.champion_model is default.champion_model
