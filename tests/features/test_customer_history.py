"""History counts follow the strict-date and 30-day label-delay rules."""

import unittest

import numpy as np
import pandas as pd

from mlops_fraud_prediction_ca1.features.customer_history import (
    HISTORY_COLUMNS,
    customer_history_features,
)
from mlops_fraud_prediction_ca1.features.leakage import (
    ORDER_FEATURE_COLUMNS,
    historical_order_mask,
)
from mlops_fraud_prediction_ca1.modeling import final_test, training
from mlops_fraud_prediction_ca1.pipeline import review_queue


def _rows(*rows):
    return pd.DataFrame(
        rows, columns=["order_date", "country_code", "customer_id", "is_fraud"]
    )


class CustomerHistoryTests(unittest.TestCase):
    def test_counts_follow_strict_date_and_delay(self):
        history = _rows(
            ("2023-01-01", "PK", "a", 1),
            ("2023-01-01", "PK", "a", 0),
            ("2023-01-20", "PK", "a", 1),
            ("2023-02-10", "PK", "a", 1),
        )
        orders = _rows(
            ("2023-01-01", "PK", "a", 0),  # same day: nothing before
            ("2023-01-20", "PK", "a", 0),  # two Jan-1 orders, too recent for labels
            ("2023-01-31", "PK", "a", 0),  # Jan 1 is exactly 30 days: not yet mature
            ("2023-02-01", "PK", "a", 0),  # Jan 1 is 31 days: 2 labelled, 1 fraud
            ("2023-03-15", "PK", "a", 0),  # all four matured, 3 fraud
        )
        out = customer_history_features(orders, history)
        self.assertEqual(list(out.columns), HISTORY_COLUMNS)
        self.assertEqual(out.n_prior_orders.tolist(), [0, 2, 3, 3, 4])
        self.assertEqual(out.n_prior_labelled_30d.tolist(), [0, 0, 0, 2, 4])
        self.assertEqual(out.n_prior_fraud_30d.tolist(), [0, 0, 0, 1, 3])

    def test_matches_historical_order_mask(self):
        history = _rows(*[(f"2023-01-{d:02d}", "PH", "c", d % 2) for d in range(1, 29)])
        orders = _rows(*[(f"2023-02-{d:02d}", "PH", "c", 0) for d in range(1, 28)])
        out = customer_history_features(orders, history)
        for i, day in enumerate(orders.order_date):
            matured = historical_order_mask(
                history.order_date, day, label_delay_days=30
            )
            self.assertEqual(out.n_prior_labelled_30d.iloc[i], matured.sum())
            self.assertEqual(
                out.n_prior_fraud_30d.iloc[i], history.is_fraud[matured].sum()
            )

    def test_matches_brute_force_with_same_day_orders_and_cutoff(self):
        days = ["2023-01-01", "2023-01-01", "2023-01-01", "2023-01-15", "2023-01-31"]
        days += ["2023-01-31", "2023-02-01", "2023-02-14", "2023-03-02", "2023-03-02"]
        history = _rows(*[(d, "PK", "a", i % 2) for i, d in enumerate(days)])
        history = pd.concat([history, _rows(("2023-01-01", "PK", "b", 1))])
        orders = _rows(
            *[(d, "PK", "a", 0) for d in [*days, "2023-03-03", "2023-04-01"]]
        )
        out = customer_history_features(orders, history)
        mine = history[history.customer_id == "a"]
        for i, day in enumerate(orders.order_date):
            before = mine.order_date < day
            cutoff = pd.Timestamp(day) - pd.Timedelta(days=30) > pd.to_datetime(
                mine.order_date
            )
            self.assertEqual(out.n_prior_orders.iloc[i], before.sum(), day)
            self.assertEqual(out.n_prior_labelled_30d.iloc[i], cutoff.sum(), day)
            self.assertEqual(
                out.n_prior_fraud_30d.iloc[i], mine.is_fraud[cutoff].sum(), day
            )
            # The delay rule agrees with leakage.historical_order_mask.
            mask = historical_order_mask(mine.order_date, day, label_delay_days=30)
            self.assertEqual(out.n_prior_labelled_30d.iloc[i], mask.sum(), day)

    def test_customers_are_separate_by_country_and_missing_ids_get_zeros(self):
        history = _rows(
            ("2022-01-01", "PK", "a", 1),
            ("2022-01-01", "BD", "a", 0),
        )
        orders = _rows(
            ("2023-01-01", "PK", "a", 0),
            ("2023-01-01", "BD", "a", 0),
            ("2023-01-01", "MY", "a", 0),
            ("2023-01-01", "PK", None, 0),
        )
        out = customer_history_features(orders, history)
        self.assertEqual(out.n_prior_fraud_30d.tolist(), [1, 0, 0, 0])
        self.assertEqual(out.n_prior_orders.tolist(), [1, 1, 0, 0])

    def test_frozen_csv_keys_match_sql_snapshot_string_keys(self):
        csv_keys = dict.fromkeys(("country_code", "customer_id"), "string")
        sql_keys = dict.fromkeys(csv_keys, "str")
        orders = _rows(
            ("2023-04-01", "MY", "001", 0),
            ("2023-04-01", "MY", None, 0),
        ).astype(csv_keys)
        history = _rows(
            ("2023-01-01", "MY", "001", 1),
            ("2023-01-01", "MY", "1", 1),
            ("2023-01-01", "TH", "001", 1),
            ("2023-04-01", "MY", "001", 1),
        ).astype(sql_keys)

        out = customer_history_features(orders, history)

        self.assertEqual(out.to_numpy().tolist(), [[1, 1, 1], [0, 0, 0]])

    def test_index_preserved_inputs_untouched_and_no_history(self):
        orders = _rows(("2023-01-01", "PK", "a", 0), ("2023-01-02", "PK", "b", 0))
        orders.index = [10, 5]
        history = _rows(("2022-01-01", "PK", "b", 1))
        before = orders.copy()
        out = customer_history_features(orders, history)
        self.assertEqual(out.index.tolist(), [10, 5])
        self.assertEqual(out.n_prior_fraud_30d.tolist(), [0, 1])
        pd.testing.assert_frame_equal(orders, before)
        empty = customer_history_features(orders, history.iloc[0:0])
        self.assertTrue((empty == 0).all().all())

    def test_bad_inputs_raise(self):
        good = _rows(("2023-01-01", "PK", "a", 0))
        bad_date = _rows(("not a date", "PK", "a", 0))
        with self.assertRaises(ValueError):
            customer_history_features(bad_date, good)
        with self.assertRaises(ValueError):
            customer_history_features(good, bad_date)
        with self.assertRaises(ValueError):
            customer_history_features(good, good, label_delay_days=-1)
        with self.assertRaises(ValueError):
            customer_history_features(good, good.drop(columns="is_fraud"))

    def test_three_scoring_paths_produce_identical_delayed_history_counts(self):
        # Prior history spanning >30d matured (Jan 1), within 30d delay (Mar 15),
        # same day (Apr 1), and future (Apr 18) across customers a and b.
        full_history = pd.DataFrame(
            [
                ("2023-01-01", "MY", "h1", "a", "delivery", "card", 10.0, 1, 1),
                ("2023-01-01", "MY", "h2", "a", "delivery", "card", 12.0, 1, 0),
                ("2023-03-15", "MY", "h3", "a", "delivery", "card", 15.0, 1, 1),
                ("2023-03-27", "MY", "o1", "a", "delivery", "card", 20.0, 1, 0),
                ("2023-04-01", "MY", "o2", "a", "delivery", "card", 25.0, 1, 1),
                ("2023-04-01", "MY", "o3", "a", "delivery", "card", 30.0, 1, 0),
                ("2023-04-05", "MY", "o4", "b", "delivery", "card", 35.0, 1, 0),
                ("2023-04-18", "MY", "f1", "a", "delivery", "card", 99.0, 1, 1),
            ],
            columns=[
                "order_date",
                "country_code",
                "order_id",
                "customer_id",
                "collect_type",
                "payment_method",
                "order_value",
                "num_items_ordered",
                "is_fraud",
            ],
        )
        prior_only = full_history.iloc[:3].copy()
        sample_orders = full_history.iloc[3:7].copy().reset_index(drop=True)
        model_cols = [*ORDER_FEATURE_COLUMNS, *HISTORY_COLUMNS, "country_code"]

        captured = []

        class _SpyModel:
            feature_names_in_ = np.array(model_cols, dtype=object)

            def predict_proba(self, features):
                captured.append(features.copy())
                return np.column_stack(
                    [np.full(len(features), 0.9), np.full(len(features), 0.1)]
                )

        # 1. Retraining / validation scorer path
        training.score_labelled_rows(
            _SpyModel(), sample_orders, k=2, history_rows=prior_only
        )
        # 2. Final test path
        final_x = final_test._features(
            sample_orders, model_cols, history_rows=full_history
        )
        # 3. Review queue path
        queue_hist = review_queue.customer_history_features(sample_orders, full_history)
        queue_in = sample_orders.copy()
        for col in HISTORY_COLUMNS:
            queue_in[col] = queue_hist[col]
        queue_x = review_queue.order_features(queue_in, model_cols)

        retrain_x = captured[0].reset_index(drop=True)
        final_x = final_x.reset_index(drop=True)
        queue_x = queue_x.reset_index(drop=True)

        pd.testing.assert_frame_equal(retrain_x, final_x)
        pd.testing.assert_frame_equal(retrain_x, queue_x)
        # Expected for (o1 Mar 27, o2 Apr 1, o3 Apr 1, o4 Apr 5 b):
        # - Mar 27 (a): 3 prior (h1,h2,h3), all >30d? Jan 1 is 85d (>30d -> 2,1 fraud); Mar 15 is 12d (excluded)
        # - Apr 1 (a): 4 prior (h1,h2,h3,o1); only Jan 1 is >30d (Mar 15 is 17d -> excluded); same-day o2/o3 excluded
        # - Apr 5 (b): 0 prior
        self.assertEqual(retrain_x["n_prior_orders"].tolist(), [3.0, 4.0, 4.0, 0.0])
        self.assertEqual(
            retrain_x["n_prior_labelled_30d"].tolist(), [2.0, 2.0, 2.0, 0.0]
        )
        self.assertEqual(retrain_x["n_prior_fraud_30d"].tolist(), [1.0, 1.0, 1.0, 0.0])


if __name__ == "__main__":
    unittest.main()
