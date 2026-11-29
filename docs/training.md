# Training harness

`src/mlops_fraud_prediction_ca1/training.py` fits a model on the training window,
scores the validation window with the top-K evaluator and logs the run to MLflow. Every
candidate model uses it, so all runs record the same facts and can be re-run.

## Running it

Set `MLFLOW_TRACKING_URI` to the MLflow server and `MLFLOW_EXPERIMENT_NAME` to the
experiment, in the environment or in `.env`. Put the three base CSV files in `data/`,
or pass another folder with `--data-dir`.

```
uv run train baseline --seed 0
uv run train boosted-trees
uv run train random-forest --seed 0
uv run train extra-trees --seed 0
uv run train compare-feature-groups
uv run train boosted-trees-country
uv run train rerun <run ID>
```

`baseline` trains the baseline model, a logistic regression on the order columns. It
prints the top-K report and the run ID. Add `--exploratory` to include the seven
unconfirmed customer columns.

`--k` is the daily review capacity, in orders per day. It defaults to `top_k.K`, 250
orders a day. That is a product owner assumption, recorded in
[the decision that sets K](decision-log.md#d5-01-the-top-k-measure-uses-k--250-orders-a-day),
and it holds until Trust & Safety gives a real capacity. Every candidate must use the
same K, or the runs can't be compared.

The candidate commands are:

- `boosted-trees`: histogram gradient-boosted trees.
- `random-forest`: 100 trees, each capped at 2,400 leaves so the model fits the
  retraining size limit (#25).
- `extra-trees`: extremely randomised trees, 200 of them.

Both forests need at least 50 training samples per leaf. The models are in
`src/mlops_fraud_prediction_ca1/models.py`.

Each candidate command trains twice, without and with the seven unconfirmed customer
columns. The two runs are children of one parent run, as "Comparing the customer
columns" explains, and the command prints both children's run IDs. `--tag KEY=VALUE`,
which can be repeated, adds a tag to all three runs.

`--k-status` says where K comes from and is tagged `k_status` on all three runs. It
defaults to `D5-01: product owner assumption, K = 250`. If you pass another `--k`, the
command stops unless `--k-status` says where that K comes from, such as
`provisional: <reason>`.

`compare-feature-groups` fits and logs the baseline once for each
[order feature group](feature-pipeline.md), then prints the validation results and run
IDs.

Three more commands log the boosted-trees candidate's version 2 comparisons:

- `boosted-trees-v2` adds the customer-history counts. See
  [model-v2-run.md](model-v2-run.md).
- `boosted-trees-country` adds the order's country and recency weighting. See
  "Version 2: country input and recency weighting" below.
- `boosted-trees-combined` trains country plus recency, then the same with the
  history counts added. `--recency-half-life <days>` sets the half-life.

These three tag `k_status` only when `--k` is 250.

A candidate model can call the harness from Python with any scikit-learn classifier or
pipeline that has `predict_proba`:

```python
from mlops_fraud_prediction_ca1.top_k import K
from mlops_fraud_prediction_ca1.training import compare_customer_columns, train

run_id, result = train(my_pipeline, "data", k=K, seed=0)
parent_id, (without_id, without), (with_id, with_columns) = compare_customer_columns(
    my_pipeline, "data", k=K, seed=0, tags={"k_status": "<where K comes from>"}
)
```

`train` adds any `tags` it is given to the run's tags. A run started while another run
is active is logged as its child.

The model receives a DataFrame of the feature columns. Numbers and true/false values
are floats, text is a Python string, and every missing value is NaN. A step fitted
inside the pipeline must fill the missing values, so that only the training window is
used.

## Comparing training class weights

By default every fitting command uses the estimator's unweighted fit. That covers
`baseline`, the three candidate commands, `compare-feature-groups` and the three
version 2 commands. Each accepts `--weighting balanced`. For
`compare-feature-groups`, the option applies to every feature group.

In Python, pass `class_weight="balanced"` to `baseline_model()`,
`boosted_trees_model()`, `random_forest_model()` or `extra_trees_model()` before
calling `train()`. To compare the two methods without the exploratory customer
columns, call `train()` twice for each candidate: first without `class_weight`, then
with `"balanced"`. Use the frozen split, `k=250` and `seed=0` for both calls.

The classifier works out the weights from the training labels while it fits. The
validation report uses the original orders and fraud rate. MLflow records the final
classifier's `class_weight` parameter, and a re-run restores it from the logged model.
[The class-weighting decision](decision-log.md#d17-01--training-only-class-weighting)
has the measured validation results, including random forest and extra trees.

## What each run records

| Kind | Recorded |
| --- | --- |
| Parameters | The model's simple parameters and class name, `k`, `seed`, `exploratory`, `history_features`, `country_input`, `recency_half_life_days`, `label_delay_days`, `cleaning_policy_version`, the four cut-off dates from `config/time_split.toml`, and the dataset version: `dataset_sha256_customers`, `dataset_sha256_orders` and `dataset_sha256_labels`, or `data_source` set to `labelled_windows` for a run on rows passed in. A run that reads history from training rows only also records `history_from_training_only`. |
| Metrics at K and 2K | Fraud caught, fraud catchable, orders selected, total fraud, precision and recall |
| Other metrics | Average precision, `validation_customer_overlap`, `fit_seconds`, `model_size_bytes`, `train_orders`, `validation_orders`, and any metrics from `extra_metrics` |
| Tags | `git_commit`, `git_dirty`, `author` (git's `user.name`, or `unknown` when none is set) and any `tags` the caller gives. The tag `mlflow.runName` sets the run name. |
| Diagnostics | Tables under `diagnostics/`, described in [model-v2-run.md](model-v2-run.md): `precision_recall_curve.json` (thinned to 500 points), `confusion_matrix_at_k<K>.json`, `errors_by_country.json`, `errors_by_payment_method.json` and `errors_by_order_value_band.json`. The tag `order_value_bands` states the bands. |
| Model | The fitted model, under the name `model` |

The dataset version is the SHA-256 of each input file. A run on rows passed in has no
files to hash, so its caller tags it with where the rows came from, such as the batch
ID. [Per-batch retraining](retraining.md) logs the batch ID and the validation export's
digest the same way.

`validation_customer_overlap` is the share of validation orders whose customer also
has an order in the training window. A high share means the validation score partly
measures customers the model has already seen.

For a run with a size cap, `model_size_bytes` counts every file in the uploaded model
package, including MLflow's lineage metadata. For other runs it measures the saved copy
on its own. Precision and recall are logged only when they are defined.

A run from a working tree with uncommitted changes is still logged. It gets
`git_dirty` set to true and a warning, since the commit alone doesn't hold its code.
The harness sets `git_commit`, `git_dirty` and `author` itself and ignores any values a
caller gives for them.

## Comparing the customer columns

Seven customer columns are unconfirmed: nobody has shown that their values were known
when the order was placed. [The decision log](decision-log.md) records this gap.
Until they are confirmed, each candidate model is logged with
`compare_customer_columns`.

The parent run is named after the model's class, such as
`HistGradientBoostingClassifier: customer columns compared`, and carries the `author`
and `git_commit` tags. It has two children: `without customer columns` and
`with customer columns (exploratory)`. Only a run without the columns can be a
champion, so each child has the tag `champion_eligible`, `True` or `False`. The
exploratory run shows what leaving the columns out costs.

The with-columns run adds seven columns. One of them is the customer's first order date,
given as `days_since_first_order`. Their values are NaN for orders whose customer dates
fail the customer date checks. A pipeline that picks columns by type, as the models in
`models.py` do, handles them. A pipeline that names its columns must name these too.

The parent logs the with-columns result minus the without result as
`fraud_caught_at_k_difference`, `fraud_caught_at_2k_difference` and
`average_precision_difference`. The parent holds no model, so re-run a child by its own
run ID.

## Version 2: country input and recency weighting

`uv run train boosted-trees-country` logs the boosted-trees candidate's ablation ladder
under one parent run,
`HistGradientBoostingClassifier: v2 country input and recency weighting compared`. It
has three children:

- `v1 order columns`: the four order columns.
- `v2 country input`: adds the order's `country_code`.
- `v2 country input + 14d recency`: also weights training rows by recency, with
  weights that halve every 14 days. See
  [the decision on country and recency weighting](decision-log.md#d22-03--the-orders-country-and-training-only-recency-weighting).

Pass `--recency-half-life <days>` to change the half-life, or `--no-recency-weighting`
to log only the first two children. Every child is tagged `champion_eligible` `True` and
logs the diagnostics tables.

The parent's description (`mlflow.note.content`) states the weaknesses, the changes,
and the ablation in fraud caught at K and average precision. It also names the country
with v1's lowest precision at K and says how many places the final version gives it. A
country that v1 gave no place has no precision, so it is never the one named. The parent
logs `fraud_caught_at_k_difference` and `average_precision_difference`. With recency
weighting on, it also logs `country_only_fraud_caught_at_k_difference` and
`recency_fraud_caught_at_k_difference`.

From Python, pass `country_input=True`, and optionally `recency_half_life_days=14`, to
`train` or `fit_and_score`. The weights decay from the latest training `order_date`.
They apply to training rows only, and validation rows are never weighted. Both options
also work for rows passed in, since every row carries its `country_code` and
`order_date`.

A model fitted with the country input needs that column whenever it scores.
`score_labelled_rows` adds the country column, and the history counts, for any model
that was fitted with them. Per-batch retraining can therefore score a version 2 model
as the champion. It can also train one as a candidate: `retrain.ModelSpec` has
`history`, `country_input` and `recency_half_life_days` fields, and the team's
candidate list trains boosted trees with all three.

## Training on rows passed in

A caller that has already read labelled orders passes them in instead of a data folder.
Per-batch retraining from the team database (issue #25) does this:

```python
from mlops_fraud_prediction_ca1.training import score_labelled_rows, train

run_id, result = train(
    my_pipeline,
    k=K,
    seed=None,
    labelled_windows=(train_rows, validation_rows),
    tags={
        "mlflow.runName": "<model>-<batch ID>-<ETL run ID>",
        "batch_id": "<batch ID>",
    },
    extra_metrics=lambda result: {"fraud_caught_at_k_delta": ...},
    max_model_size_bytes=50_000_000,
)
report = score_labelled_rows(champion_model, validation_rows, k=K)
```

Each row is one order with a valid label. It has the columns `order_date`,
`country_code`, `order_id`, `customer_id` and `is_fraud`, and the four order feature
columns, as `rds_reads.read_labelled_orders` returns them. Other columns are ignored.
That reader also returns orders whose `is_fraud` is None, meaning the source label was
not 0 or 1, so drop those first. Money that the database returns as `Decimal` is
converted to numbers. A run on rows passed in can't be exploratory, since the customer
date checks need the base files.

`seed=None` keeps the model's own `random_state`, such as a stored candidate's.
`extra_metrics` turns the result into more metrics for the run, such as the difference
from the champion.

`train` raises `ValueError` in two cases:

- One of the extra metrics has the name of a harness metric, such as `train_orders`.
- The complete model package is larger than `max_model_size_bytes`. A size rejection
  uploads no model files. If MLflow has already given the model its lineage IDs, which
  happens when the final package has to be measured, the run and the model are recorded
  as failed.

`score_labelled_rows` scores a model fitted elsewhere, such as the champion, on the
same features, and returns its top-K report.

## Re-running a run

`uv run train rerun <run ID>` builds an unfitted copy of the logged model, with the
same parameters. It fits it again with the logged seed, K and feature choices, including
the history, country and recency settings. It stops if an input file's SHA-256 differs
from the logged one. It can't re-run a run on rows passed in.

It prints both results, and `reproduced: True` when fraud caught at K is within 1% of
the logged count and average precision is within 0.005. `same_commit` shows whether the
code is at the logged commit.

## How the data is kept safe

- Data is read only through the protected reader, `data.load_base_data`: once for the
  training window and once for the validation window. Each table is cleaned with
  `cleaning.clean_frame`. The test window is never loaded. Rows passed in skip this
  reader, so the caller must read them the same safe way. `rds_reads` applies the same
  holdout setting in the database.
- Labels join orders by country and order ID. Orders without a valid label are left
  out of both fitting and scoring.
- The features are the four order columns that `leakage.select_feature_inputs` allows,
  as [the decision log](decision-log.md) records. A run with the country input also
  gets the order's `country_code`. A run with history features also gets the three
  customer-history counts.
- An exploratory run adds the seven customer columns. It withholds them for orders
  whose customer dates are inconsistent or can't be checked. The
  customer's first order date becomes `days_since_first_order`, the whole days from it
  to the order, since the models drop date columns. An exploratory model is never a
  champion.
- Before fitting, `check_feature_columns` stops the run if a column's name contains
  `is_fraud`, `refund_value`, `order_id`, `customer_id` or `batch_id`.
- A label is usable in a customer's history only when its order date plus the 30-day
  label delay the team assumes is before the scored order's date. `check_label_history` checks
  this rule. The customer-history counts don't call it. They apply the same rule in
  `customer_history.py`, and a test checks them against `leakage.historical_order_mask`.
