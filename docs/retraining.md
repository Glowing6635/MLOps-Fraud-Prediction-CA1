# Per-batch retraining (PBI #25)

After the batch loader (`uv run load-batch`) commits a batch, run `uv run retrain-batch BATCH_ID package.module:build_inputs`.

- Set the database and MLflow connection with the variables in `.env.example`. Use a database account that can read the loaded tables.
- The command uses the configured MLflow experiment.
- A pipeline can pass its own invocation ID with `--etl-run-id ID`, or call `run_evaluation_mode(..., etl_run_id=ID)`. The pipeline must choose a fresh ID for each invocation. Retraining uses a supplied ID as it is, and generates a UUID when no ID is given.
- Run names have the form `<model>-<batch_id>-<etl_run_id>`.

The input factory must be trusted code that Python can import. It returns `EvaluationInputs`, which holds:

- the expected engineer roster
- the candidate manifest
- the frozen validation frame from the time split
- K
- the fitted champion model and its run ID.

Use a fresh estimator factory for each manifest entry, and put its stored overrides in `ModelSpec.params`.

On `dev`, `team_evaluation_inputs` provides two recipes. One is `baseline-logistic`. The other is `boosted-trees-v2`, with country input, 14-day training recency and 30-day delayed customer history, as the decision log's joint v2 entry records. Both modes use these recipes. The shared harness supplies the features the pinned champion expects. Before reading any data, the command checks that the manifest covers everyone on the roster.

## Evaluation mode

The batch reader fetches one training snapshot that all candidates share. It selects rows with the time split's `train` SQL filter, and checks its parallel read against a snapshot of the database, as [the parallel-read decision](decision-log.md#d27-02-the-parallel-training-read-is-checked-against-a-snapshot-of-the-database) sets out.

The command counts the rows it holds back by date, including those on or after `validation_start`. Every count covers only orders with a matching label record. Invalid labels inside the training window are counted on their own and left out of fits. The "old" count is eligible orders with valid labels from other batches. The "new" count is the same for this invocation's batch. The command prints these counts and records them on every candidate run that succeeds.

Every candidate and the champion use the shared harness and top-K evaluator on the same validation frame. Each candidate run records:

- its scores
- the champion's run ID and scores
- the difference between the two
- the validation digest
- its estimator parameters.

If a candidate fails, the command reports it, still tries the other candidates, and exits 1. Evaluation runs and release runs are tagged `champion_eligible=False`, so the automatic candidate search from #161 skips them.

The target for training and logging all candidates is **85 seconds**, set by [the practice-batch time budget](decision-log.md#d27-01-wall-clock-budget-for-a-practice-batch). It includes scoring, saving models and uploading artifacts to MLflow. The command reports how long the stage took. A rehearsal with the approved inputs, and timing on the demo machine, are still to be done.

## Frozen evaluation for `run-batch`

Keep the time split's test holdout locked. Put the five settings below in the environment, or in the git-ignored `.env`, on the machine that runs the batch.

| Variable | Value |
| --- | --- |
| `RETRAIN_VALIDATION_CSV` | Local path to the approved labelled validation export |
| `RETRAIN_VALIDATION_SHA256` | Approved SHA-256 hex digest of the export file's exact bytes |
| `RETRAIN_CHAMPION_MODEL_NAME` | Registered name of the current champion in the configured tracking store |
| `RETRAIN_CHAMPION_MODEL_VERSION` | Champion's numeric registered version |
| `RETRAIN_CHAMPION_RUN_ID` | Source run ID for that version |

### Preparing the validation export

The export has the columns `country_code`, `order_id`, `customer_id`, `order_date`, `is_fraud`, `collect_type`, `payment_method`, `order_value` and `num_items_ordered`. It contains order data, so keep it outside Git.

1. Start from the original approved base extract, and call the same `training.load_window(data_dir, "validation", False)` that `champion-scores` uses.
2. Join the returned keys and features by column with `pd.concat([keys, features], axis=1)`.
3. Save it with `.to_csv(path, index=False, encoding="utf-8", lineterminator="\n")`.
4. Record its digest with the approved cohort. Share the export and digest only through the authorised data channel.
5. Before a run, compare `RETRAIN_VALIDATION_SHA256` with that recorded digest.

### Pinning the champion

Before the run, look up the current `champion` alias in the configured MLflow store. When the champion changes, update its registered name, numeric version and source run ID together.

Before it downloads the batch, the command checks:

- the file digest
- that the rows belong to the time split's validation window
- that the model version is READY, and that the version, the pinned run ID and the current alias agree.

It then loads the numeric version. A missing or invalid setting stops the command before any database write or evaluation run. A valid batch can add orders dated in the validation window to the database. Every comparison still uses the approved export. The run tag `validation_sha256` records the digest of the parsed comparison frame. That is a different digest from the file-byte digest the first check uses.

From the repository checkout, run the command with the three batch URLs:

```sh
uv run --locked run-batch "$CUSTOMERS_URL" "$ORDERS_URL" "$LABELS_URL"
```

## Released batches

Release mode is for after the team has recorded a finished [final evaluation](final-test.md) and unlocked the test holdout.

1. Use the same export and champion settings as above.
2. In `config/time_split.toml`, set `test_locked = false` and `final_evaluation_enabled = false`.
3. Supply the finished final-evaluation run ID from the same tracking store. The command reads that run and checks its status, final-test tag, window and result metrics before it fetches the batch.

```sh
uv run --locked run-batch --mode release --final-test-run-id "$FINAL_TEST_RUN_ID" \
    "$CUSTOMERS_URL" "$ORDERS_URL" "$LABELS_URL"
```

For a batch already in the database, run
`uv run retrain-batch BATCH_ID mlops_fraud_prediction_ca1.retrain_inputs:build_inputs --mode release --final-test-run-id "$FINAL_TEST_RUN_ID"`.

Release reads one repeatable-read snapshot of labelled orders, from the start of the training window onward. That includes orders dated after the frozen test window. Valid labels go into every fit. A release batch with no eligible orders stops with an error. If loading finished, the database keeps the loaded rows, and running the same batch again reuses them.

Both modes score the frozen validation export. Release logs how many of those orders were also used in training, and tags the metrics `scores_out_of_sample=False`. For history features, candidate and champion scoring use the release snapshot with the same strict date and label delay. The command only reads the final-evaluation run, the registered champion and the aliases. It never changes them.

[The released-batch decision](decision-log.md#d25-02-released-batches-use-the-finished-final-test-record) records the release checks and how the comparison works.

## Shared training harness

The command passes the two labelled windows straight to the harness, without reading the base CSV files. The harness records `data_source=labelled_windows`. It records batch and comparison details as run tags, including the mode, `batch_id`, `etl_run_id`, `champion_run_id` and `validation_sha256`. It converts decimal order values to numbers. If no seed is given, the estimator keeps its own random-state settings. A model over the batch model-size limit is reported as a failed candidate before its artifacts upload.
