"""Exercise the joined-row fit and replay boundary for the D22-01 recipe."""

import numpy as np
import pandas as pd
import pytest

from mlops_fraud_prediction_ca1 import retrain, retrain_roster
from mlops_fraud_prediction_ca1.customer_history import HISTORY_COLUMNS
from mlops_fraud_prediction_ca1.training import (
    ORDER_FEATURE_COLUMNS,
    fit_and_score,
    score_labelled_rows,
)


def _orders(specs):
    return pd.DataFrame(
        specs, columns=["order_date", "country_code", "customer_id", "is_fraud"]
    ).assign(
        order_id=[str(i) for i in range(len(specs))],
        collect_type="delivery",
        payment_method="credit card",
        order_value=[float(i + 1) for i in range(len(specs))],
        num_items_ordered=1,
    )


class _RecordingModel:
    def fit(self, features, labels, *, sample_weight=None):
        self.weights = sample_weight
        self.fit_rows = features.copy()
        self.fit_labels = labels.tolist()
        self.feature_names_in_ = features.columns.to_numpy()

    def predict_proba(self, features):
        self.score_rows = features.copy()
        positive = features["n_prior_fraud_30d"].to_numpy() / 10
        return np.column_stack((1 - positive, positive))


def test_history_fit_and_replay_preserve_identity_and_isolate_windows():
    train = _orders(
        [
            ("2023-02-25", "MY", "a", 1),
            ("2023-02-24", "MY", "a", 1),
            ("2023-02-24", "TH", "a", 0),
            ("2023-02-24", "MY", "", 1),
            ("2023-03-26", "MY", "a", 0),
            ("2023-03-26", "MY", None, 0),
        ]
    )
    train.index = [9, 4, 8, 2, 7, 7]
    validation = _orders(
        [
            ("2023-03-28", "MY", "a", 0),
            ("2023-03-27", "MY", "a", 1),
            ("2023-03-27", "MY", "a", 0),
            ("2023-03-28", "TH", "a", 1),
            ("2023-03-28", "MY", "", 0),
        ]
    ).astype({"country_code": "string", "customer_id": "string"})
    validation.index = [6, 5, 1, 3, 2]
    model = _RecordingModel()
    fit = fit_and_score(
        model, k=1, seed=None, labelled_windows=(train, validation), history=True
    )

    assert model.fit_labels == train["is_fraud"].tolist()
    assert list(model.fit_rows) == [*ORDER_FEATURE_COLUMNS, *HISTORY_COLUMNS]
    assert model.fit_rows["order_value"].tolist() == train["order_value"].tolist()
    assert model.fit_rows[HISTORY_COLUMNS].to_numpy().tolist() == [
        [1, 0, 0],
        [0, 0, 0],
        [0, 0, 0],
        [0, 0, 0],
        [2, 0, 0],
        [0, 0, 0],
    ]
    assert (
        model.score_rows["order_value"].tolist() == validation["order_value"].tolist()
    )
    assert model.score_rows[HISTORY_COLUMNS].to_numpy().tolist() == [
        [5, 2, 2],
        [3, 1, 1],
        [3, 1, 1],
        [1, 1, 0],
        [0, 0, 0],
    ]

    fitted_validation = model.score_rows.copy()
    with pytest.raises(ValueError, match="n_prior_orders"):
        score_labelled_rows(model, validation, k=1)
    replay = score_labelled_rows(model, validation, k=1, training_history=train)
    pd.testing.assert_frame_equal(model.score_rows, fitted_validation)
    assert replay.at_k == fit.report.at_k
    assert replay.average_precision == fit.report.average_precision


def test_combined_fit_and_champion_comparison_share_the_scoring_contract():
    train = _orders(
        [
            ("2023-02-24", "MY", "a", 1),
            ("2023-02-24", "TH", "a", 0),
            ("2023-02-25", "MY", "a", 1),
            ("2023-03-24", "MY", "a", 0),
        ]
    ).assign(batch_id=["base", "base", "base", "new"])
    train.index = [2, 1, 2, 0]
    validation = _orders(
        [
            ("2023-03-27", "TH", "a", 1),
            ("2023-03-27", "MY", "a", 0),
            ("2023-03-28", "MY", "a", 1),
        ]
    )
    validation["order_id"] = ["shared", "shared", "later"]
    validation.index = [4, 4, 0]
    champion = _RecordingModel()
    fit = fit_and_score(
        champion,
        k=1,
        seed=None,
        labelled_windows=(train, validation),
        country_input=True,
        recency_half_life_days=14,
        history=True,
    )
    assert list(champion.fit_rows) == [
        *ORDER_FEATURE_COLUMNS,
        *HISTORY_COLUMNS,
        "country_code",
    ]
    assert champion.fit_rows["country_code"].tolist() == ["MY", "TH", "MY", "MY"]
    np.testing.assert_array_equal(champion.weights, [0.25, 0.25, 0.5 ** (27 / 14), 1])
    fitted_validation = champion.score_rows.copy()
    assert fitted_validation[["country_code", *HISTORY_COLUMNS]].values.tolist() == [
        ["TH", 1, 1, 0],
        ["MY", 3, 1, 1],
        ["MY", 4, 2, 2],
    ]
    assert fitted_validation["order_value"].tolist() == [1, 2, 3]

    path = retrain_roster.DEFAULT_PATH.with_name(
        "retrain_roster_rehearsal_combined_2026-11-29.toml"
    )
    _, models = retrain_roster.load_roster(path)
    recipe = models[-1]
    inputs = retrain.EvaluationInputs(
        [recipe], [recipe.owner], validation, 1, "local-champion", champion
    )
    snapshots = []

    def snapshot():
        snapshots.append(train)
        return train, {"excluded_date_rows": 0, "excluded_late_rows": 0}

    def candidate_train(_estimator, *, labelled_windows, **kwargs):
        pd.testing.assert_frame_equal(labelled_windows[0], train)
        pd.testing.assert_frame_equal(labelled_windows[1], validation)
        assert kwargs["country_input"] is True
        assert kwargs["recency_half_life_days"] == 14
        assert kwargs["history"] is True
        return "candidate-run", fit

    options = {
        "batch_id": "new",
        "etl_run_id": "etl",
        "read_rows": snapshot,
        "train_candidate": candidate_train,
        "score_rows": score_labelled_rows,
        "log": lambda _: None,
    }
    report = retrain.retrain(inputs, **options)
    assert len(snapshots) == 1
    assert report.exit_code == 0
    assert report.results[recipe.name]["average_precision_delta"] == 0
    pd.testing.assert_frame_equal(champion.score_rows, fitted_validation)
    with pytest.raises(ValueError, match="rehearsal recipes require evaluation mode"):
        retrain.retrain(inputs, mode="release", **options)
    assert len(snapshots) == 1
