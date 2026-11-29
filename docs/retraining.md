# Per-batch retraining (PBI #25)

After #20 commits the batch, run `uv run retrain-batch BATCH_ID package.module:build_inputs`.
Configure the database and MLflow connection with the variables in `.env.example`
and use a database account with read access to the loaded tables. The command
uses the configured MLflow experiment. A pipeline caller can pass
`--etl-run-id ID` or call `run_evaluation_mode(..., etl_run_id=ID)` with its
invocation ID. The caller is responsible for choosing a fresh ID per invocation.
Retraining uses a supplied ID as-is and generates a UUID when the ID is omitted.
Run names have the form `<model>-<batch_id>-<etl_run_id>`.

The trusted, importable input factory returns `EvaluationInputs` with the
expected engineer roster, the candidate manifest, the frozen #6 validation
frame, K, and the fitted #15 champion and its run ID.
Use a fresh estimator factory per manifest entry and supply its stored overrides in `ModelSpec.params`.
`team_evaluation_inputs` provides the two recipes on `dev`: `baseline-logistic`
and `boosted-trees-v2` with country input, 14-day training recency and 30-day
delayed customer history (D22-04). Both modes use these same recipes and the
shared harness supplies the features expected by the pinned champion. The
command checks manifest coverage against the supplied roster before reading data.

In evaluation mode the #20/#154 reader fetches one shared training snapshot
with the #6 `train` SQL predicate and checks the parallel read against the
database snapshot (D27-02). It counts rows withheld by date, including those
on or after `validation_start`. The audit population is orders with a matching
label record. Invalid labels within the train window are counted separately and
omitted from fits. Old and new counts are eligible, valid-label orders from
other batches and the invocation's batch, respectively. The command prints
these counts and records them on every successful candidate run.

Every candidate and the champion use the shared harness and top-K evaluator
on the same validation frame. Each candidate run records its
scores, champion run ID and scores, score deltas, validation digest and
estimator parameters. The command reports a failed candidate, attempts the
remaining candidates, and exits 1 if any candidate failed. Evaluation runs
and release runs are tagged `champion_eligible=False` for #161's automatic
candidate discovery.

The shared [D27-01 train-and-log target](decision-log.md#d27-01-wall-clock-budget-for-a-practice-batch)
is **85 seconds** across all candidates, including scoring, serialization, and
MLflow artifact uploads. The command reports the stage's elapsed wall time.
A rehearsal with the approved inputs and demo-machine timing remain pending.

## Frozen evaluation for `run-batch`

Keep the #6 test holdout locked. Put the five pins below in the environment or
the git-ignored `.env` on the machine running the batch.

| Variable | Value |
| --- | --- |
| `RETRAIN_VALIDATION_CSV` | Local path to the approved labelled #6 validation export |
| `RETRAIN_VALIDATION_SHA256` | Approved SHA-256 hex digest of the export file's exact bytes |
| `RETRAIN_CHAMPION_MODEL_NAME` | Registered name of the current #15 champion in the configured tracking store |
| `RETRAIN_CHAMPION_MODEL_VERSION` | Champion's numeric registered version |
| `RETRAIN_CHAMPION_RUN_ID` | Source run ID for that version |

The export contains `country_code`, `order_id`, `customer_id`, `order_date`,
`is_fraud`, `collect_type`, `payment_method`, `order_value` and
`num_items_ordered`. Use the original approved base extract and the same
`training.load_window(data_dir, "validation", False)` used by `champion-scores`.
To prepare the file privately, concatenate the returned keys and features by
column with `pd.concat([keys, features], axis=1)` and export it with
`.to_csv(path, index=False, encoding="utf-8", lineterminator="\n")`. Record
its digest with the approved cohort and distribute the export and digest
through the authorized data channel. Compare the pin against that recorded
digest before running. The file contains order data and belongs outside Git.

Resolve the current `champion` alias in the configured MLflow store before
the run. Keep its registered name, numeric version and source run ID together
when the champion changes. Before downloading the batch, the command checks
the file digest, #6 membership and agreement between the READY numeric model
version, the pinned run ID and the current alias. It loads the numeric version.
A missing or invalid pin stops the invocation before any database writes or
evaluation runs. A valid batch can add validation-dated orders to the database.
Every comparison uses the approved export and the run tag `validation_sha256`
records the digest of the parsed comparison frame, which is distinct from the
file-byte digest used by the preflight.

Run the three-URL command from the repository checkout:

```sh
uv run --locked run-batch "$CUSTOMERS_URL" "$ORDERS_URL" "$LABELS_URL"
```

## Released batches

After the team has recorded a finished [#23 final evaluation](final-test.md)
and unlocked the #6 holdout, use the same export and champion pins. Release
requires `test_locked = false` and `final_evaluation_enabled = false` in
`config/time_split.toml`. Supply the completed #23 run ID in the same tracking
store. The command reads its metadata and verifies its status, final-test tag,
window and result metrics before it fetches the batch.

```sh
uv run --locked run-batch --mode release --final-test-run-id "$FINAL_TEST_RUN_ID" \
    "$CUSTOMERS_URL" "$ORDERS_URL" "$LABELS_URL"
```

For a batch already in the database, the equivalent command is
`uv run retrain-batch BATCH_ID mlops_fraud_prediction_ca1.modeling.retrain_inputs:build_inputs --mode release --final-test-run-id "$FINAL_TEST_RUN_ID"`.

Release reads one repeatable-read snapshot of labelled orders from the #6
training start onward, including orders dated after the frozen test window.
Valid labels enter each fit. A release batch with zero eligible orders stops
with an error. If loading completed, the database retains the loaded rows
and rerunning the same batch reuses them.

Both modes score the frozen #6 validation export. Release logs the number of
its orders also used in training and tags the metrics
`scores_out_of_sample=False`. For history features, candidate and champion
scoring use the release snapshot with the same strict date and label delay.
The #23 run, registered champion and aliases are read-only.

[D25-02](decision-log.md#d25-02-released-batches-use-the-finished-final-test-record)
records the release gates and comparison decision.

## Shared training harness

The command passes the two labelled windows directly to the harness, without
reading base CSV files. The harness records `data_source=labelled_windows`
and records batch and comparison details as run tags, including the mode,
`batch_id`, `etl_run_id`, `champion_run_id` and `validation_sha256`. It converts
decimal order values to numbers. An omitted seed preserves the estimator's
random-state settings. Models that exceed the batch model-size limit
are reported as candidate failures before artifact upload.
