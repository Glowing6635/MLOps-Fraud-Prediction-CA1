"""Exercise the joined-row fit and replay boundary for the D22-01 recipe."""

import numpy as np
import pandas as pd
import pytest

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
    def fit(self, features, labels):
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
