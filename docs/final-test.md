# Final test-window scoring (#23)

The final candidate and today's rule are scored once on the test window
`[2023-04-17, 2023-05-11)`, which no training or model choice has used. The
result is the estimate shown to the Trust & Safety analyst.
[The decision to freeze the final scoring by a commit and run it once](decision-log.md#d23-01-the-final-test-window-scoring-is-frozen-by-a-commit-and-runs-once)
records the design.

This has been done. On 29 November 2026 the run scored `fraud-candidate` v7
once, as trained, and
[the decision log](decision-log.md#d23-02-v7-was-scored-once-on-the-test-window)
records the result.

## Before the run

Check these in order, and stop at the first one that fails.

1. Both engineers have written in the decision log which registered version,
   which mode and which freeze commit to use. For the
   [combined candidate](decision-log.md#d22-04--joint-preparation-of-combined-v2-country-input-14-day-recency-and-30-day-customer-history),
   that is `fraud-candidate` `v7`, `as_trained`.
2. The runner's own MLflow login works against the team server, and `.env`
   points at it. A login that can't read the experiment fails after the
   settings freeze, which wastes a commit.
3. If scores go to the impact report for #34, the export path is outside the
   repository, and the key and amount columns of the private nine-column
   export have been checked first.
4. Nobody else will start the command, and the runner knows that a failure
   after the tagged run exists uses up the attempt.

## Run it

1. Set `config/final_test.toml`:
   - `model_name` and `model_version`: the registered final candidate. Use the
     version number, since an alias can move.
   - `mode`: `as_trained` scores the model as it was trained, on rows before
     the validation window. `refit` first fits a fresh copy on the training and
     validation rows, with the same hyperparameters. That includes the seed its
     training run set as `random_state`, and any logged
     `recency_half_life_days` exponential decay weights. The test window is
     read only after the refit.
   - `k` and `loyal_min_prior_orders`: must equal the code's K and loyal
     count, or the command stops. The
     [top-K decision](decision-log.md#d5-01-the-top-k-measure-uses-k--250-orders-a-day)
     sets K and the
     [baseline rule decision](decision-log.md#d18-01--baseline-rule-account-age-loyalty-and-the-threshold-selection-procedure)
     sets the loyal count.
   - `threshold_x`: the rule's threshold X in SGD, from
     [the decision that the proxy rule is final](decision-log.md#d18-04--the-proxy-rule-is-final-no-deployed-threshold-or-capacity-source-exists).
2. Set `final_evaluation_enabled = true` in `config/time_split.toml`. Leave
   `test_locked = true`, so ordinary reads still leave the test window out.
3. Commit both files. This commit freezes K, X, the loyal count and the mode.
4. One named person, agreed beforehand so that two people can't start it at
   once, runs the command below. `.env` must point at the team's MLflow server
   and nowhere else. To hand row-level scores to the impact report, also pass
   `--export-scores <private-path>` with a path outside the repository.

       uv run final-test --data-dir data

5. Commit `final_evaluation_enabled = false` again, and record the result in
   the decision log.

## What stops it

The command stops before it creates a run or reads a test row when:

- the git tree has uncommitted changes to tracked files, so the run wouldn't
  match a commit exactly
- the settings file is missing a setting, has an unknown one or an unknown
  `mode`, or isn't committed
- `k` or `loyal_min_prior_orders` differs from the code
- `final_evaluation_enabled` is false
- the model version can't be loaded, or the base files lack a column the model
  was trained on, as listed in its `feature_names_in_`
- a run tagged `final_test = true` already exists anywhere in the MLflow store.
  That covers every experiment, deleted ones too, and runs in any state,
  including failed and deleted runs.

Two commands started at the same time are also stopped. The last check above
runs before the data loads, so it can't see a command that hasn't created its
run yet. So after creating its tagged run, and before reading any test row,
each command looks for any other run tagged `final_test = 'true'`. If it finds
one, it changes its own tag to `duplicate_aborted`, which doesn't use up the
attempt, and stops. When two commands overlap, at least one sees the other. So
at most one carries on, and both may stop. The one that carries on is then the
only tagged run. This is a check and not a lock. It stops a second scoring from
reading the test window, but it can't stop two commands from loading the
earlier windows and fitting at the same time.

A failure before the tagged run exists can be fixed and run again. The tagged
run is created just before the first test row is read. From then on the attempt
is used up, even if it fails, and the command has no option to run again.

A second scoring needs two steps. First, a new decision-log entry says why.
Then someone changes the old run's tag by hand, with
`MlflowClient().set_tag("<run ID>", "final_test", "superseded")`. The refusal
message names the run ID. Purging deleted runs with `mlflow gc` also removes
them from the check, so a purged final-test run no longer blocks a second
scoring.

"Once" holds within one MLflow store, since a run against another tracking
server wouldn't see the first. So the real run goes to the team's server only.

## What it logs

One MLflow run named `final test`, in the `MLFLOW_EXPERIMENT_NAME` experiment:

| Kind | Recorded |
| --- | --- |
| Tags | `final_test`, `mode`, `model_name`, `model_version`, `source_run_id` for the model's training run, `git_commit`, `freeze_commit` for the last commit of the settings file, and `export_sha256` when `--export-scores` writes a private file |
| Parameters | `k`, `threshold_x`, `loyal_min_prior_orders`, `test_start`, `test_end_exclusive`, `recency_half_life_days` when a refit's source run sets it, and the SHA-256 of each base file |
| Model metrics | The primary measure `fraud_caught_at_k`, with `precision_at_k` and `recall_at_k`, the same at 2K, `fraud_catchable_at_k`, `selected_at_k`, `total_fraud_at_k` and `average_precision` |
| Rule metrics | `rule_selected_at_k`, `rule_fraud_caught_at_k`, `rule_precision_at_k` and `rule_recall_at_k`. These use the rule's flags, cut to each day's K highest-value orders, as in [the comparison](baseline-rule.md#comparison-with-a-model-criteria-4-to-6). |
| Other metrics | `model_fraud_caught_at_rule_flags` and `beats_rule`, which measure the model at the rule's count, `test_orders`, and `refit_train_orders` for a refit |
| Artifacts | `final_test.txt`, the top-K report and the rule comparison, plus `refit_model` for a refit |

A precision or recall is left out when no orders were selected or there was no
fraud.

The test rows come from the base CSV files through `data.load_base_data` with
`purpose="final_evaluation"`, as in [fixed temporal reads](time-split.md).
These are the same files the model and the rule were fitted on. Account age
and loyalty follow [the rule's definitions](baseline-rule.md). Loyalty counts
earlier orders from the training, validation and test windows.
