# Per-batch retraining (PBI #25)

After #20 commits the batch, run from the repository root:

```sh
uv run --locked retrain-batch BATCH_ID mlops_fraud_prediction_ca1.retrain_inputs:build_inputs
```

Configure the database and MLflow connection with the variables in `.env.example`
and use a database account with read access to the loaded tables. The command
uses the configured MLflow experiment. The checked-in factory also reads these
settings from the process environment or the same local `.env`:

| Setting | Value |
| --- | --- |
| `RETRAIN_VALIDATION_CSV` | Trusted, cleaned, labelled, validation-only CSV fixed for the comparison. Required columns are `order_date`, `country_code`, `order_id`, `customer_id`, `is_fraud`, `collect_type`, `payment_method`, `order_value`, and `num_items_ordered`. |
| `RETRAIN_VALIDATION_SHA256` | SHA-256 of the approved CSV bytes, recorded when the export is frozen. The same file and row order must be supplied for repeats. |
| `RETRAIN_CHAMPION_MODEL_NAME`, `RETRAIN_CHAMPION_MODEL_VERSION` | Trusted #15 registry name and exact numeric version, resolved during approval. |
| `RETRAIN_CHAMPION_RUN_ID` | Exact MLflow source run ID for that version. The factory checks the version belongs to the specified run and loads the fitted artifact. |

Use an approved export matching the champion comparison cohort. The #20 reader
with `purpose="validation"` can supply cleaned rows for an export where the
approved cohort is in the database. Keep only valid labels. Record the source,
cohort and digest before rehearsal. The factory has no path that exports data
or scores the holdout. It verifies the file digest and rejects duplicate order
keys or rows outside the #6 validation window. The harness logs the SHA-256 of
the parsed validation frame serialized as CSV, which can differ from the byte
digest pinned for the original file.

A pipeline caller can pass
`--etl-run-id ID` or call `run_evaluation_mode(..., etl_run_id=ID)` with its
invocation ID. Supply a fresh ID per invocation. The command generates one when
omitted. Run names have the form `<model>-<batch_id>-<etl_run_id>`.

The factory returns `EvaluationInputs` with the result of `load_roster()`,
the frozen #6 validation frame, D5-01's K = 250 and the fitted #15 champion and
run ID. Both the champion and candidates must accept the same four order
features. The command checks manifest coverage against the supplied roster
before reading data.

The #20/#154 reader fetches order records once with the #6 `train` SQL
predicate. An aggregate query in the same repeatable-read transaction counts
rows withheld by date, including a separate count for rows on or after
`validation_start`. The audit population is orders with a matching label
record. Invalid labels within the train window are counted separately and
omitted from fits. Old and new counts are eligible, valid-label orders from
other batches and the invocation's batch, respectively. The command prints
these counts and records them on every successful candidate run.

Every candidate and the champion use the shared harness's order features and
top-K evaluator on the same validation frame. Each candidate run records its
scores, champion run ID and scores, score deltas, validation digest and
estimator parameters. The command reports a failed candidate, attempts the
remaining candidates, and exits 1 if any candidate failed. Evaluation runs
are tagged `champion_eligible=False` for #161's automatic candidate discovery.

The shared [D27-01 train-and-log target](decision-log.md#d27-01-wall-clock-budget-for-a-practice-batch)
is **85 seconds** across all candidates, including scoring, serialization, and
MLflow artifact uploads. The command reports the stage's elapsed wall time.
The earlier [live synthetic rehearsal](#earlier-live-synthetic-rehearsal)
measured this stage at **64.81 seconds** for two provisional candidates.
Full #27 demo-machine timing is pending.

## Roster and release mode

`config/retrain_roster.toml` lists the expected engineers and the stored candidate
list; `retrain_roster.load_roster()` returns them and checks every engineer has a
model. Factories resolve only to `*_model` functions in `models.py`. The owners
are provisional until the team confirms the roster; add each logged #22 version as
its own entry.

Before using release mode, record #23's final evaluation and obtain approval
for the #6 holdout switch. The reader enforces `test_locked = false`; verifying
#23 evidence is an operator prerequisite. After those gates,
`uv run --locked retrain-batch BATCH_ID module:factory --mode release` reads
labelled orders dated on or after `train_start` in `config/time_split.toml`,
including later batches. It never touches #23 results or the champion
artifact; runs are tagged `retrain_mode=release`, `champion_eligible=False`.
Because release training permits the validation window, its runs carry
`scores_out_of_sample=False`. Each run still logs the
comparison against the current champion on the frozen validation rows for the
record. The comparison cannot support promotion. The run stops if the
requested batch has no eligible rows. See [D25-02](decision-log.md#d25-02-release-mode-retraining-and-its-in-sample-scores).

## Shared training harness

The command passes the two labelled windows directly to the harness, without
reading base CSV files. The harness records `data_source=labelled_windows`
and records `batch_id`, `etl_run_id`, `champion_run_id`, `validation_sha256`,
`model` and `owner` as run tags. The run name uses `mlflow.runName`, candidate
overrides use `model_params`, and counts and comparisons are metrics. The
harness converts decimal order values to numbers and preserves the estimator's
random state when the seed is omitted. It reports models over 50,000,000 bytes
as candidate failures before artifact upload.

## Offline rehearsal

The fixture uses 12 old orders, 8 new orders dated 2023-03-26 and 3 new orders
dated 2025-01-06 as exclusion controls. A separate six-order synthetic validation
CSV uses 2023-04-01. The fixture is independent of #24.

From the repository root with the locked uv environment available, create a
disposable directory. The setup uses the #20 loader on SQLite, fits a synthetic
champion on the old rows and pins its local registry version and validation
export in `offline.env`. The second command runs the installed CLI.

```sh
practice_dir=$(mktemp -d)
UV_OFFLINE=1 uv run --locked python scripts/p25_practice.py --out "$practice_dir" --prepare-offline
UV_OFFLINE=1 PYTHONPATH=scripts uv run --locked --env-file "$practice_dir/offline.env" \
  retrain-batch p25-practice p25_practice:build_inputs
```

Look for one `SQLite fixture training snapshots=1` and the printed counts.
In the local `p25-offline-retrain` MLflow experiment both roster runs should
have `train_orders=20`, `train_old_rows=12`, `train_new_rows=8`,
`excluded_rows=3`, `excluded_late_rows=3`, and
`excluded_invalid_label_rows=0`. Compare their run names, shared
`validation_sha256`, champion run ID, `model_size_bytes` and `fit_seconds`.
The adapter runs the application's loader and training SELECTs on SQLite
with adapted schema and bound parameters. MySQL strict mode, collation,
isolation semantics and RDS or S3 timings are outside the scope of the SQLite
exercise.

Adding `--mode release` must be refused with the #6 holdout locked.
Keep it locked for this exercise. The offline proof uses genuinely new order
keys. A first valid label on an older order can contribute training data but
is counted as old. With only such contributions, the release guard would reject
the batch. Production attribution still needs agreement with the #20 owner. Remove the disposable directory after inspecting the runs.

## Earlier live synthetic rehearsal

The [28 November source-branch record](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/661954f47cb501d57f6be434cce375a863aaf193/docs/retraining.md#live-synthetic-rehearsal)
describes a successful synthetic MySQL/RDS and MLflow/S3 rehearsal at
`4f414a2936cb49b6895773ac5dffed0bc0e8131a`. Both provisional candidates
used the same snapshot of 12 old and 8 new orders, excluded 3 late orders,
and logged comparisons on synthetic validation in 64.81 seconds. That timing
applies to the source-branch rehearsal.

## Acceptance status

The offline exercise covers the shared snapshot dispatch, counts, candidate
artifact logging, per-invocation run names and the comparison with a fitted
synthetic champion. The CLI tests exercise failure isolation and the locked
release guard. Both evaluation and release runs are ineligible for automatic
champion selection.

The confirmed engineer roster and #22 logged versions, official frozen #6
validation export and approved champion binding, #23 final-evaluation evidence,
authorized holdout switch, post-#23 release proof and #27 demo-machine timings
are pending.
