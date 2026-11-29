"""Build retraining inputs from an approved validation export and registered model."""

import hashlib
import os
import re
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import mlflow.sklearn
import pandas as pd
from mlflow import MlflowClient, get_registry_uri, get_tracking_uri
from sklearn.utils.validation import check_is_fitted

from .retrain import EvaluationInputs, team_evaluation_inputs
from .splitting import split_orders
from .training import ORDER_FEATURE_COLUMNS

_ORDER_KEYS = ["country_code", "order_id"]
_TEXT_COLUMNS = [*_ORDER_KEYS, "customer_id", "order_date"]
_REQUIRED_COLUMNS = [*_TEXT_COLUMNS, "is_fraud", *ORDER_FEATURE_COLUMNS]
_PIN_SETTINGS = (
    "RETRAIN_VALIDATION_CSV",
    "RETRAIN_VALIDATION_SHA256",
    "RETRAIN_CHAMPION_MODEL_NAME",
    "RETRAIN_CHAMPION_MODEL_VERSION",
    "RETRAIN_CHAMPION_RUN_ID",
)


def _required_setting(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise ValueError(f"Set {name} for batch retraining.")
    return value


def _validation_export(path: Path, expected_sha256: str) -> pd.DataFrame:
    try:
        content = path.read_bytes()
    except OSError as error:
        raise ValueError("Could not read RETRAIN_VALIDATION_CSV.") from error
    if hashlib.sha256(content).hexdigest() != expected_sha256:
        raise ValueError(
            "Frozen validation CSV does not match RETRAIN_VALIDATION_SHA256."
        )
    try:
        rows = pd.read_csv(
            BytesIO(content),
            dtype={
                **dict.fromkeys(
                    [*_TEXT_COLUMNS, "collect_type", "payment_method"], "string"
                ),
                "order_value": "float64",
                "num_items_ordered": "float64",
            },
            keep_default_na=False,
            na_values={name: [""] for name in ORDER_FEATURE_COLUMNS},
        )
    except ValueError as error:
        raise ValueError("Could not parse RETRAIN_VALIDATION_CSV.") from error
    missing = sorted(set(_REQUIRED_COLUMNS) - set(rows.columns))
    if missing:
        raise ValueError(f"Frozen validation CSV is missing columns: {missing}.")
    rows["customer_id"] = rows["customer_id"].replace("", pd.NA)
    _, audit = split_orders(rows, purpose="validation")
    if (
        rows.empty
        or audit["excluded_rows"]
        or not rows["is_fraud"].isin([0, 1]).all()
        or rows[_ORDER_KEYS].eq("").any().any()
        or rows.duplicated(_ORDER_KEYS).any()
    ):
        raise ValueError(
            "Frozen validation CSV must contain unique labelled orders exclusively "
            "from the #6 validation window."
        )
    if not rows["is_fraud"].eq(1).any():
        raise ValueError("Frozen validation must support average precision.")
    return rows


def build_inputs(load_champion: Callable | None = None) -> EvaluationInputs:
    """Bind the assessed roster to the frozen #6 cohort and exact #15 registry version.

    `load_champion` takes the registry's model version and returns the fitted model; the
    default downloads it."""
    validation_csv, digest, model_name, model_version, run_id = map(
        _required_setting, _PIN_SETTINGS
    )
    expected_sha256 = digest.lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("RETRAIN_VALIDATION_SHA256 must be a SHA-256 hex digest.")
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+", model_name) or not re.fullmatch(
        r"[1-9][0-9]*", model_version
    ):
        raise ValueError("Supply the champion's registered name and numeric version.")
    if not re.fullmatch(r"[0-9a-f]{32}", run_id):
        raise ValueError("RETRAIN_CHAMPION_RUN_ID must be an MLflow run ID.")

    if get_registry_uri() != get_tracking_uri():
        raise ValueError(
            "The pinned champion registry must use the configured MLflow tracking URI."
        )

    validation = _validation_export(Path(validation_csv), expected_sha256)
    client = MlflowClient()
    version = client.get_model_version(model_name, model_version)
    if version.run_id != run_id:
        raise ValueError("Pinned champion version belongs to a different MLflow run.")
    if version.status != "READY":
        raise ValueError(
            "Pinned champion registration must be READY. Ask the model custodian "
            "to check the configured version before retrying."
        )
    current = client.get_model_version_by_alias(model_name, "champion")
    if str(current.version) != model_version or current.run_id != run_id:
        raise ValueError("Pinned champion does not match the current champion alias.")
    champion = (
        load_champion(version)
        if load_champion
        else mlflow.sklearn.load_model(f"models:/{model_name}/{model_version}")
    )
    check_is_fitted(champion)
    return team_evaluation_inputs(
        validation, champion_run_id=run_id, champion_model=champion
    )
