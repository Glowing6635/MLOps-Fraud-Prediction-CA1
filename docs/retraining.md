# Per-batch retraining (PBI #25)

Run from the repository root with the locked uv environment, the three HTTP(S)
batch CSV URLs, an account that can load and read the configured database, and
write access to the configured MLflow experiment:

```sh
uv run --locked run-batch "$CUSTOMERS_URL" "$ORDERS_URL" "$LABELS_URL"
```

The command validates the CSVs, resolves the pinned evaluation inputs, commits
the batch through #20, then retrains in evaluation mode. After a candidate
failure, the batch stays loaded. A retry of the same batch skips already stored
rows and uses a new invocation ID. If #20 already committed the batch, the
standalone command uses the same evaluation inputs and model roster:

```sh
uv run --locked retrain-batch BATCH_ID mlops_fraud_prediction_ca1.retrain_inputs:build_inputs
```

Configure the database and MLflow connection with the variables in `.env.example`.
The standalone evaluation command needs read access to the loaded tables. Both
commands use the configured MLflow experiment and the following environment or
`.env` settings:

| Setting | Value |
| --- | --- |
| `RETRAIN_VALIDATION_CSV` | Trusted, cleaned, labelled, validation-only CSV fixed for the comparison. Required columns are `order_date`, `country_code`, `order_id`, `customer_id`, `is_fraud`, `collect_type`, `payment_method`, `order_value`, and `num_items_ordered`. |
| `RETRAIN_VALIDATION_SHA256` | SHA-256 of the approved CSV bytes, recorded when the export is frozen. The same file and row order must be supplied for repeats. |
| `RETRAIN_CHAMPION_MODEL_NAME`, `RETRAIN_CHAMPION_MODEL_VERSION` | Trusted #15 registry name and exact numeric version, resolved during approval. |
| `RETRAIN_CHAMPION_RUN_ID` | Exact MLflow source run ID for that version. The factory checks that the version belongs to the specified run and has registry status `READY` before loading and checking the fitted artifact. |
| `RETRAIN_ROSTER_TOML` | Optional path to a trusted roster TOML for a local synthetic rehearsal. Unset selects the default four-model roster. |

Use an approved export matching the champion comparison cohort. The #20 reader
with `purpose="validation"` can supply cleaned rows for an export where the
approved cohort is in the database. Keep only valid labels. Record the source,
cohort and digest before rehearsal. The factory has no path that exports data
or scores the holdout. It verifies the file digest and rejects duplicate order
keys or rows outside the #6 validation window. The harness logs the SHA-256 of
the parsed validation frame serialized as CSV, which can differ from the byte
digest pinned for the original file.

`run-batch` prints its targets and generates an `etl_run_id` before fetching
the CSVs. A missing or non-`READY` registry status stops the batch before
artifact download or opening the rehearsal database. Ask the #15 model
custodian to verify the pinned version before retrying.

The standalone command generates an `etl_run_id` unless given
`--etl-run-id ID`. A pipeline caller can supply its own fresh ID to
`run_evaluation_mode`.
Run names have the form `<model>-<batch_id>-<etl_run_id>`.

The factory returns `EvaluationInputs` with the selected TOML roster,
the frozen #6 validation frame, D5-01's K = 250 and the fitted #15 champion and
run ID. A fitted champion can take the four order features and the order's
country when present in its fitted feature names. A champion needing customer
history requires a separately qualified scoring input. The command checks
manifest coverage against the supplied roster before reading training data.

The #20/#154 reader fetches order records once with the #6 `train` SQL
predicate. An aggregate query in the same repeatable-read transaction counts
rows withheld by date, including a separate count for rows on or after
`validation_start`. The audit population is orders with a matching label
record. Invalid labels within the train window are counted separately and
omitted from fits. Old and new counts are eligible, valid-label orders from
other batches and the invocation's batch, respectively. The command prints
these counts and records them on every successful candidate run.

Every candidate and the champion use the shared top-K evaluator on the same
unweighted validation frame. Each candidate run records its scores, champion
run ID and scores, score deltas, validation digest and estimator and recipe
parameters. The command reports a failed candidate, attempts the
remaining candidates, and exits 1 if any candidate failed. Evaluation runs
are tagged `champion_eligible=False` for #161's automatic candidate discovery.

The shared [D27-01 train-and-log target](decision-log.md#d27-01-wall-clock-budget-for-a-practice-batch)
is **85 seconds** across all candidates, including scoring, serialization, and
MLflow artifact uploads. The command reports the stage's elapsed wall time.
The earlier [live synthetic rehearsal](#earlier-live-synthetic-rehearsal)
measured this stage at **64.81 seconds** for two provisional candidates.
Full #27 demo-machine timing is pending.

## Roster and release mode

`config/retrain_roster.toml` is the roster for both commands. Factories resolve
to `*_model` functions in `models.py`. The provisional roster carried over in
`1e8c675` keeps its model names and account keys. The 29 November integration
adds two stored recipes with seed 0, using the same categorical imputation
and one-hot encoding as the existing boosted-trees factory.

| Roster model | Account key | Recipe |
| --- | --- | --- |
| `baseline` | `spiralsky` | Existing logistic regression on the four order features. PR #189 calls this recipe `baseline-logistic` under `SpiralSky`. |
| `boosted-trees` | `glowing6635` | Existing uniform-weight, four-order-feature boosted trees. D22-03 cites v1 run `6df17fe9a7264709a77dcf8e9bafe09a`. |
| `boosted-trees-v2` | `glowing6635` | Order country and 14-day recency. PR #189 uses the same model name under `Glowing6635`. D22-03 cites run `b2bd3d5fa09c40eb8a0dc25494615377`, historically reported as `fraud-candidate` v5. |
| `boosted-trees-v2-country-only` | `glowing6635` | Order country with uniform weights. D22-03 cites run `12211efba1a9439894aba6b331ac7bae`, historically reported as `fraud-candidate` v6. PR #189's two-entry batch manifest omits this separately logged variant. |

The country and recency recipes come from Glowing6635's D22-03 and training
commit [`7311e9c4`](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/7311e9c4a372b3663148899a4225ad7db3adafa6),
as recorded in [PR #189 at `adc3b297`](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/tree/adc3b2971fe5e7dffffb9a6b45f82ba2681a2d04).
D22-03 reports 3,403 fraud caught at K, 7.59 s fit time and 1,046,058 saved
bytes for the recency run. For the country-only run it reports 3,272 caught,
8.39 s fit time and 1,045,485 bytes. These are historical per-model results.
In the supported recipe, every eligible training row is passed to the fit.
The recency variant passes weights of `0.5 ** (age_in_days / 14)` to the
classifier, measured back from the latest eligible training order. Country is
categorical. D22-03 assumes the order's marketplace is known at placement.
Customer country and identifiers stay out of the inputs.

The disposable run exercises both recipes. Actual v6 artifact binding to the
approved champion comparison, formal #15 review and a timed #27 rehearsal
covering the late entry are still open. Team confirmation of the complete
engineer and #22 model roster remains open.

Before using release mode, record #23's final evaluation and obtain approval
for the #6 holdout switch. The reader enforces `test_locked = false`; verifying
#23 evidence is an operator prerequisite. After those gates,
`uv run --locked retrain-batch BATCH_ID module:factory --mode release` reads
labelled orders dated on or after `train_start` in `config/time_split.toml`,
including later batches. Release runs are tagged `retrain_mode=release`
and `champion_eligible=False`. Because release training permits the validation
window, its runs carry `scores_out_of_sample=False`. Each run reads the pinned
champion for its comparison on the frozen validation rows and leaves the #23
results and registry state intact. The comparison cannot support promotion. The run stops if the
requested batch has no eligible rows. See [D25-02](decision-log.md#d25-02-release-mode-retraining-and-its-in-sample-scores).

## Dated D22-01 rehearsal roster

With disposable synthetic database and MLflow settings, a pinned READY local
champion, and the synthetic validation CSV and its digest configured, run:

```sh
RETRAIN_ROSTER_TOML=config/retrain_roster_rehearsal_2026-11-29.toml \
  uv run --locked --offline run-batch "$CUSTOMERS_URL" "$ORDERS_URL" "$LABELS_URL"
```

This roster records a 29 November 2026 local entry under
`spiralsky-boosted-trees-delayed-history`. It repeats the default four recipes
and adds SpiralSky's D22-01 using `boosted_trees_model()`, seed 0, unweighted fit
and the four order inputs plus three history counts. Glowing6635's two D22-03
variants keep their own names and recipes. See [D25-05](decision-log.md#d25-05-local-rehearsal-of-spiralskys-delayed-history-recipe)
for the source commits and historical run evidence.

The shared snapshot supplies one cleaned, validly dated and labelled row per
`(country_code, order_id)` in the #6 training window. D22-01 groups rows by
`(country_code, customer_id)`. For each order, `n_prior_orders` counts eligible
history orders strictly before its calendar date. `n_prior_labelled_30d` counts
those strictly more than 30 days earlier and `n_prior_fraud_30d` counts the fraud
labels among those. Missing customer IDs yield zeros in the feature calculation.
The ordinary loader and validation export still enforce their own key checks.
Dates and identifiers stay out of the fitted feature columns.

Fit history comes only from the prevalidation snapshot. Validation history
uses that same snapshot plus strictly earlier orders in the approved frozen
validation export, with the same delay for labels. This reproduces the D22-01
retrospective rule over available labelled orders. It assumes a 30-day label
delay and does not establish real label arrival times, complete placement-time
order history or point-in-time identity linkage. The holdout stays locked,
and this recipe is limited to evaluation mode.

To replay the saved model offline, call
`score_labelled_rows(model, frozen_rows, k=250, training_history=eligible_rows)`
with the original eligible training rows and the complete frozen validation
cohort. The replay uses the same feature calculation. The standalone
`train rerun` command handles base-file runs and cannot reconstruct an earlier
batch snapshot. In evaluation mode, the champion comparison supplies the same
labelled snapshot when the pinned artifact expects the three history columns.

## Dated D22-04 combined rehearsal roster

Use the same disposable settings and opt-in entry point for the six-model run:

```sh
RETRAIN_ROSTER_TOML=config/retrain_roster_rehearsal_combined_2026-11-29.toml \
  uv run --locked --offline run-batch "$CUSTOMERS_URL" "$ORDERS_URL" "$LABELS_URL"
```

This roster keeps the five recipes above and adds Glowing6635's
`boosted-trees-v2-combined`. It uses `boosted_trees_model()` with seed 0,
the four order inputs followed by the three delayed-history counts and
`country_code`, and training-only recency weights with a 14-day half-life.
Both history recipes share the same prevalidation snapshot and frozen
validation cohort. Both require evaluation mode.

D22-04 identifies validation run `319d13f11eb246e5b5ff625589d356fd` from
clean recipe commit `aeb5f6c31f90650c1f460f8e36a507da696e8893`. The
published decision keeps the team champion at v5 and the final-test freeze
locked pending joint confirmation of the champion, scoring mode and freeze
commit. The opt-in roster is for synthetic rehearsal. A full live roster run
and the team's review and freeze remain separate delivery gates.
[Published D22-04 decision](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/f036be671b052a5d015ec1e4da41315b543c8e1d/docs/decision-log.md#d22-04--joint-preparation-of-combined-v2-country-input-14-day-recency-and-30-day-customer-history).

## Shared training harness

The command passes the two labelled windows directly to the harness, without
reading base CSV files. The harness records `data_source=labelled_windows`
and records `batch_id`, `etl_run_id`, `champion_run_id`, `validation_sha256`,
`model` and `owner` as run tags. The run name uses `mlflow.runName`, candidate
overrides use `model_params`, and counts and comparisons are metrics. The
harness converts decimal order values to numbers, preserves a stored
estimator random state when the seed is omitted, and logs `country_input`
and `recency_half_life_days` as recipe parameters. A delayed-history run also
logs `history_features=True` and the shared label-delay setting. The harness
reports models over 50,000,000 bytes as candidate failures before artifact upload.

## Offline rehearsal

The fixture uses 12 old orders, 8 new orders dated 2023-03-26 and 3 new
orders dated 2025-01-06 as exclusion controls. A separate six-order
synthetic validation CSV uses 2023-04-01. The order IDs repeat across MY
and TH to exercise composite keys. The fixture is independent of #24.

From the repository root, set up the disposable SQLite stores. The setup
loads the old batch, fits a synthetic champion with the country input,
and pins its local registry version, source run and validation export.
The offline launcher serves the incoming CSVs on loopback and invokes the
installed `run-batch` entry point with the SQLite database adapter.

```sh
practice_dir=$(mktemp -d)
UV_OFFLINE=1 uv run --locked python scripts/p25_practice.py --out "$practice_dir" \
  --prepare-offline --defer-incoming
UV_OFFLINE=1 uv run --locked python scripts/p25_practice.py --out "$practice_dir" \
  --run-offline
UV_OFFLINE=1 uv run --locked python scripts/p25_practice.py --out "$practice_dir" \
  --run-offline --fail-baseline
```

The first invocation loads 11 rows per table and exits 0. The second skips
those already stored rows, logs the three remaining candidates and exits 1
after the injected baseline failure. Each invocation prints one
`SQLite fixture training snapshots=1` and a fresh ETL run ID. Each successful
run in the local `p25-offline-retrain` experiment should show
`train_orders=20`, `train_old_rows=12`, `train_new_rows=8`, `excluded_rows=3`,
`excluded_late_rows=3` and `excluded_invalid_label_rows=0`. Compare run names,
the pinned synthetic champion run ID, shared validation digest, recipe
parameters, saved model sizes and per-fit times. Reload the saved models to
check their fitted features and validation scores.

You can exercise the standalone command on the same stores after the batch
load. It uses the generated settings and the explicit fixture factory.

```sh
UV_OFFLINE=1 PYTHONPATH=scripts uv run --locked --env-file "$practice_dir/offline.env" \
  retrain-batch p25-practice p25_practice:build_inputs
```

Appending `--mode release` must be refused with the #6 holdout locked. Keep
it locked for the exercise. The fixture uses genuinely new order keys. A first
valid label on an older order can contribute training data but is counted as
old. With only such contributions, the release guard would reject the batch.
Production attribution still needs agreement with the #20 owner. The adapter
runs the application loader and training SELECTs with adapted schema and SQL
parameters. MySQL strict mode, collation and isolation and RDS/S3 timings lie
outside the SQLite exercise. Remove the disposable directory after inspection.

## Earlier live synthetic rehearsal

The [28 November source-branch record](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/661954f47cb501d57f6be434cce375a863aaf193/docs/retraining.md#live-synthetic-rehearsal)
describes a successful synthetic MySQL/RDS and MLflow/S3 rehearsal at
`4f414a2936cb49b6895773ac5dffed0bc0e8131a`. Both provisional candidates
used the same snapshot of 12 old and 8 new orders, excluded 3 late orders,
and logged comparisons on synthetic validation in 64.81 seconds. That timing
applies to the source-branch rehearsal.

## Acceptance status

The offline exercise covers the shared snapshot, row counts, recipe logging
and reloads, failure isolation, invocation identities and comparison with a
fitted country-aware synthetic champion. Evaluation and release runs are
ineligible for automatic champion selection. The offline exercise leaves the
registry aliases and the #6 holdout settings intact.

The confirmed engineer and #22 roster, official frozen #6 validation export
and approved champion binding, qualifying RDS/team MLflow rehearsal, #23
final-evaluation evidence, authorized holdout switch, post-#23 release proof
and #27 demo-machine timings are pending.
