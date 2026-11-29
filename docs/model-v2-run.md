# SpiralSky v2 run: customer-history counts (issue #22)

This page is the evidence for a v2 run that can be reproduced from the package. It
follows on from [model-v2-diagnosis.md](model-v2-diagnosis.md) and from the
customer-history decision in [decision-log.md](decision-log.md). The run went to a
**local** MLflow store (SQLite, outside the repository), not to the team tracking
server. So it isn't yet the logged version that #22 needs, and it hasn't entered the
#15 review or the #25 training list.

## Reproduce

```bash
uv run train boosted-trees-v2 --data-dir data
```

`train` is `training.main`. With the team server's `MLFLOW_TRACKING_URI` set, the same
command logs there. It fits boosted trees (`models.boosted_trees_model`, frozen seed 0,
K = 250) twice on the frozen training window (#6) and scores the validation window:

- v1 uses the four order columns.
- v2 adds `n_prior_orders`, `n_prior_labelled_30d` and `n_prior_fraud_30d`
  (`training.compare_history`, `customer_history`).

Both runs are children of one parent run. The parent's description
(`mlflow.note.content`) states the weakness, the change and the change on validation.
Both children are tagged `champion_eligible=True`, so the champion selector in
`champion.py` can rank them. The selector still needs a clean working tree and the
same K. `train rerun RUN_ID` replays a child run, v2 included, since
`history_features` is a logged parameter.

## Result

The run used a clean working tree, seed 0 and 101,190 validation orders, of which
13,066 were fraud.

| Run | Fraud caught at K = 250 | Fraud caught at 2K | Average precision |
| --- | ---: | ---: | ---: |
| v1, order columns | 2,893 | 4,370 | 0.3716 |
| v2, + history counts | 3,042 | 4,996 | 0.4239 |
| Change | +149 | +626 | +0.0522 |

v1 reproduces the registered result exactly: 2,893 and 0.3716. v2 matches the
diagnosis table's "all three" row: 3,042 and 0.4239. The packaged v2 uses the rule of
strictly earlier dates with a 30-day label delay. For validation orders it reads
training labels plus earlier validation labels. 3,042 and 0.4239 are the figures of
record.

Each model took about 1.6 s to fit, and the saved model is about 1.0 MB. So the fit
alone is far inside the 85 s budget in #25. A timed run for #27 and the time to build
history at scoring time are still unmeasured.

## Logged diagnostics

Every `train` run, v1 and v2 alike, now logs the validation diagnostics through one
code path (`diagnostics.build_diagnostics` and `log_diagnostics`). They are table
artifacts under `diagnostics/`:

- `precision_recall_curve.json`: precision and recall over the whole validation
  window, thinned to 500 points.
- `confusion_matrix_at_k250.json`: selected or not selected against fraud or not
  fraud, from the same daily top-K selection as `fraud_caught_at_k`.
- `errors_by_country.json`, `errors_by_payment_method.json` and
  `errors_by_order_value_band.json`: orders, fraud, fraud rate, selected, caught,
  `missed_fraud` (fraud not selected), `false_alarms` (selected but not fraud), and
  precision and recall at K. The `caught` values of a table's slices add up to the
  run's `fraud_caught_at_k`.

The order-value bands are `[0,3)`, `[3,5)`, `[5,8)`, `[8,13)`, `[13,30)`, `[30,∞)` and
`missing`. Values are in the data's currency unit, and each band includes its lower
bound. The run tag `order_value_bands` records them.

To reproduce locally with a SQLite store and no server, run the command below. The
experiment name must be set, as in `.env.example`, or `train` raises an error.

```bash
MLFLOW_TRACKING_URI=sqlite:///$HOME/mlflow-local.db MLFLOW_EXPERIMENT_NAME=<experiment> \
  uv run train boosted-trees-v2 --data-dir data
```

Before this change, neither version logged any of these tables. v1 on the team server
has none, and the per-country, payment and band tables in the diagnosis page came from
a one-off refit. v1 runs logged earlier lack the tables. Re-log v1 to get them, which
the command above does.

### v2 slices from the local run

This run used K = 250 and 101,190 validation orders, with a local SQLite store on
`data/`, at the commit that added the logging. Its local run ID wasn't recorded.

- Fraud caught: 3,042.
- Confusion matrix at K: 3,042 caught, 2,208 false alarms, 10,024 fraud missed and
  85,916 orders that are neither fraud nor selected.

Fraud caught by country, from v1 (diagnosis page) to v2:

| Country | v1 | v2 |
| --- | ---: | ---: |
| PK | 2,080 | 1,943 |
| BD | 514 | 587 |
| PH | 83 | 131 |
| MY | 105 | 296 |
| TH | 111 | 85 |

So the gain is in MY, PH and BD. It is **not** the PK and BD pattern that the
diagnosis predicted, and PK and TH lose fraud.

Fraud caught by value band:

| Band | v1 | v2 | Change |
| --- | ---: | ---: | ---: |
| `[0,3)` | 561 | 785 | +224 |
| `[3,5)` | 522 | 684 | +162 |
| `[5,8)` | 528 | 598 | +70 |
| `[8,13)` | 502 | 420 | -82 |
| `[13,30)` | 534 | 362 | -172 |
| `[30,∞)` | 246 | 193 | -53 |

v2 **loses** fraud in the three highest bands. Its recall in the top band is 0.53. The
v1 counts come from the diagnosis page's refit, not from a logged v1 run.

## Status of the #22 acceptance criteria for SpiralSky (offline)

| Criterion | Status |
| --- | --- |
| 1. At least 2 logged versions | Partly met. v1 and v2 log under one parent run to a local store, but not yet to the team server, which needs credentials. |
| 2. Curve, confusion matrix at K, slices by country, payment and value band, with the bands stated | Met in code and tests (`test_diagnostics.py`) for v1 and v2. To be logged on the team server with criterion 1. |
| 3. Description states the weakness, the change and the change in the primary measure | Met in the parent run's description: average precision 0.3716 to 0.4239, fraud caught 2,893 to 3,042. To repeat on the team server. |
| 4. #15 review repeated, and a timed #27 run after 25 Nov | Open. Depends on #25 and Glowing6635. Unchecked. |
| 5. Second versions in the #25 training list by 25 Nov | Open. Depends on #23 and #25. Unchecked. |
