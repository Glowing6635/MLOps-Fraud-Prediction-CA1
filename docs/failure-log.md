# Failure log

This log records every failure the team injected or met, what the system was expected to do, what it did, and how long it took to recover. It has three parts: restart drills and rehearsals, automated failure tests, and real failures found and fixed during development.

Times are written as minutes and seconds, so 1:04 is one minute and four seconds.

## Restart drills and rehearsals

A restart drill ends and restarts the AWS sandbox, then times how long the services take to work again. `uv run restart-drill` measures it, as the runbook's "Restart drill" section describes, and logs an MLflow run named `restart-drill` with the times. Each #29 rehearsal adds a row to the summary table and a row to the table of each stage's time. This log is the one place the drills' times are recorded.

| Date | Source | Fault | Expected result | Observed result | Recovery time |
| --- | --- | --- | --- | --- | --- |
| 17 Nov 2026 | #11 restart drill, `docs/runbook.md`, MLflow run `39e1099e1d374b048c8a1d8ee4bafec9` | The sandbox session ended and was started again. RDS was not stopped. | RDS, the MLflow server and the recorded model work again, with every run and the model still there. | Ending the session terminated the MLflow server's Beanstalk instance, and Beanstalk launched a new one when the sandbox started, about a minute before the drill. RDS kept running and logged no events. The runs and the model were still there, since they live in RDS and S3, and the model reproduced its recorded predictions. | 1:04 in total |
| 26 Nov 2026 | #11 restart drill, `docs/runbook.md`, no MLflow run logged | `fraud-db` was stopped for 2:06 (16:34 to 18:40 SGT) and the laptop's public IP had changed before the drill. | After starting `fraud-db`, RDS and MLflow answer and the model check logs a drill run. | `fraud-db` took 6:13 to become available, MLflow answered 200 OK before the drill, and `uv run restart-drill` timed out at 29:58 on port 3306. Adding a `/32` rule for the changed laptop IP on the RDS security group restored access. | Timed out at 29:58 (RDS start-up wait 6:13) |
| 28 Nov 2026 | #11 restart drill, `docs/runbook.md`, MLflow run `0309c936027a46b9af6af8a9fc40f027` | The sandbox expired and was renewed; the replacement MLflow Beanstalk instance had booted before renewal and backed off into a 34-minute retry sleep (`sleep 2048`). | Once `fraud-db` is available and MLflow recovers, the drill verifies RDS, MLflow and the recorded v1 model. | Rebooting the replacement MLflow EC2 instance recovered `/health` to 200 OK in 1:35, and `uv run restart-drill` passed in 0:34. | 0:34 total (plus 1:35 EB EC2 reboot) |
| 29 Nov 2026 | #27 and #29 rehearsals on the `rehearsal` database, before any speed fix | A two-batch run of `uv run run-batch` from Richard Go's laptop, outside us-east-1, against RDS and MLflow in us-east-1. | Each batch finishes in 3:00 or less. | The batches took 9:46 and 15:55. Three causes: whole-table scans while loading (63 s), a correlated customers subquery in the training read (315 to 689 s), and MLflow running `uv export` four times per model (190 s). | 9:46 and 15:55 in total |
| 29 Nov 2026 | #27 and #29 rehearsals after indexed lookups, a flat customers join and a cached requirements list (`d57e3eb`) | The same two-batch run. | Each batch finishes in 3:00 or less. | The batches took 4:57 and 5:12. The training read still took 80 s, and training and logging took 188 s and 204 s, mostly from about 80 MLflow HTTP calls at 0.75 s each. | 4:57 and 5:12 in total |
| 29 Nov 2026 | #27 and #29 rehearsals after parallel date-range reads, one upload of the diagnostics tables and logging metrics after the model (`5492d85`) | The same run, repeated twice. | The batch finishes in 3:00 or less. | The first run's second batch took 2:21. A repeat took 3:05 for batch 1 and 2:38 for batch 2, with batch 1 over budget by 5.5 s. The training read took 35.9 s against its 15 s budget, since the reads are limited by the network to RDS. The run, `review-queue`, the #28 Prefect flow and the Step 6 scan all passed with `password_hits: 0 0`. | 2:21, then 3:05 and 2:38 in total |
| 29 Nov 2026 | #27 and #29 rehearsals after counting the training and excluded rows in one scan (`2d9d696`) | The same two-batch run, a little later, with MLflow rebooted after the sandbox was renewed. | Each batch finishes in 3:00 or less. | The batches took 2:34 and 2:16, both within budget. The training read still took 53.6 s and 35.6 s against its 15 s budget. The `review-queue` run, the #28 Prefect flow and the Step 6 scan passed again with `password_hits: 0 0`. | 2:34 and 2:16 in total |
| Not run yet | #29 release rehearsal on a mobile hotspot | Not run yet | Not run yet | Not run yet | Not run yet |

Each stage's time in a #29 rehearsal, against the budget in decision D27-01:

| Run | Fetch and validate | Clean and load | Read training data | Train and log | Report | Total |
| --- | --- | --- | --- | --- | --- | --- |
| Budget | 25 s | 30 s | 15 s | 85 s | 15 s | 180 s |
| `d57e3eb`, rehearsal 1 | 3.9 s | 16.6 s | 80.3 s | 188.3 s | 7.9 s | 297.2 s |
| `d57e3eb`, rehearsal 2 | 3.7 s | 15.3 s | 79.9 s | 204.0 s | 8.1 s | 311.5 s |
| `5492d85`, rehearsal 2 | 3.3 s | 13.4 s | 35.9 s | 80.5 s | 7.6 s | 140.9 s |
| `5492d85`, repeat, rehearsal 1 | 3.6 s | 14.7 s | 63.5 s | 95.2 s | 8.1 s | 185.5 s |
| `5492d85`, repeat, rehearsal 2 | 3.8 s | 14.2 s | 35.9 s | 95.8 s | 7.8 s | 157.8 s |
| `2d9d696`, rehearsal 1 | 3.3 s | 15.1 s | 53.6 s | 74.0 s | 8.0 s | 154.1 s |
| `2d9d696`, rehearsal 2 | 3.1 s | 14.2 s | 35.6 s | 75.6 s | 7.6 s | 136.2 s |

The first batch of the repeat on `5492d85` went over 180 s, so a run's total varies by about 45 s with the network to RDS and the load on MLflow. The two runs on `2d9d696` both met the total, but the training read is still over its own 15 s budget, and the total stays under 180 s only because the train and log stage is faster than its budget. This was measured on a laptop outside us-east-1 and its network name was not recorded, so the demo network may differ.

Each rehearsal batch held 40 customers, 120 orders and 120 labels. The 140.9 s rehearsal loaded batch 2 and showed these row counts before and after: batches 6 to 7, customers 901,512 to 901,552, orders 950,489 to 950,609 and labels 950,472 to 950,592. It logged 2 MLflow runs under the experiment `rehearsal` and printed a link filtered to the ETL run, `tags.etl_run_id = '637c325611f840bc822737344e6a81c4'`. The `review-queue` run on batch 1 queued 120 orders with the `v5` champion.

The #29 issue asked for two full rehearsals by 27 Nov, and that date was missed. The first runs inside the 3:00 total were on 29 Nov, from a laptop outside us-east-1, and none ran on the demo machine or the demo network. SpiralSky's own #28 flow has not been run in a rehearsal, so only Richard Go's flow is recorded here.

Each stage's time, from the start of the drill:

| Date | RDS start-up wait | RDS answers | MLflow answers | Model check passes | Total |
| --- | --- | --- | --- | --- | --- |
| 17 Nov 2026 | None (not stopped) | 0:06 | 0:47 | 0:58 | 1:04 |
| 26 Nov 2026 | 6:13 | Failed (port 3306 blocked for changed IP) | 200 OK before drill | Not reached | Timed out at 29:58 |
| 28 Nov 2026 | None (already `available`; EB reboot 1:35) | 0:06 | 0:07 | 0:28 | 0:34 |

So on 17 Nov RDS took 0:06, the MLflow server 0:41 more, and the model check 0:11 more, and the drill ended 0:06 after the model check. These times don't include the minute Beanstalk took to replace its instance before the drill started, or an RDS start-up wait, since RDS was not stopped. On 26 Nov, `fraud-db` took 6:13 to start from stopped before timing out on a changed laptop IP. On 28 Nov, rebooting the replacement MLflow EC2 instance cleared the post-expiry backoff in 1:35, and the drill itself finished in 0:34 from Richard Go's laptop.

The 17 Nov and 28 Nov drills ran from Richard Go's laptop, on a network that was not recorded. Future drills and #29 rehearsals should record the network name alongside the timing.

## Failure tests

Each test injects a fault and checks the result, and runs in `uv run pytest`. The database tests run only when `TEST_MYSQL_URL` points at a throwaway MySQL database, as they do in CI. A test-only failure has no recovery time, since nothing needs recovering.

| Source | Fault | Expected result | Observed result | Recovery time | Test |
| --- | --- | --- | --- | --- | --- |
| #19 | A file's download fails: the server answers 404, keeps answering 503, or stops answering. | The batch stops with `DownloadFailed`, naming the file. A 404 isn't retried, and other failures are retried at most 3 times. | As expected | Not applicable: automated test | `test_a_failed_download_stops_after_at_most_three_retries` in `test_batch_files.py` |
| #19 | A file's download fails because the server can't be reached. | The batch stops with `DownloadFailed` after 3 retries. | As expected | Not applicable: automated test | `test_an_unreachable_host_fails_after_three_retries` in `test_batch_files.py` |
| #19 | A file is not CSV text: an HTML page, binary data, JSON, or text that can't be parsed. | The batch stops with `NotCsv`, naming the file. | As expected | Not applicable: automated test | `test_a_bad_file_stops_the_batch_with_a_named_error` in `test_batch_files.py` |
| #19 | A required column is missing or renamed. | The batch stops with `MissingColumns`, naming the file. | As expected | Not applicable: automated test | `test_a_bad_file_stops_the_batch_with_a_named_error` in `test_batch_files.py` |
| #19 | A file has only a header, or is empty. | The batch stops with `NoRows`, naming the file. | As expected | Not applicable: automated test | `test_a_bad_file_stops_the_batch_with_a_named_error` in `test_batch_files.py` |
| #19 | The three file names don't share one batch suffix. | The batch stops with `BadFileNames`. | As expected | Not applicable: automated test | `test_files_must_share_one_batch_suffix` in `test_batch_files.py` |
| #19 | A file has an extra column. | A warning names the column, the column is dropped, and the batch goes on. | As expected | Not applicable: automated test | `test_an_extra_column_is_a_warning_and_is_dropped` in `test_batch_files.py` |
| #20 | Inserting into the third table, labels, fails partway through a load. | The load stops with the database's error, all three tables keep their earlier rows, and the error text shows no data rows. | As expected | Not applicable: automated test | `test_a_failure_on_the_third_table_leaves_all_three_unchanged_and_shows_no_rows` in `test_loading.py` |
| #20 | The same batch is loaded twice. | The second load adds nothing, and reports every row as already stored. | As expected | Not applicable: automated test | `test_loading_the_same_batch_twice_leaves_row_counts_unchanged` in `test_loading.py` |
| #20 | A batch with a #19 fault reaches the load command: a file that can't be read, content that is not CSV, a renamed column, a file with no rows, or file names that don't share a suffix. | The load stops before any database change, so all four tables keep their row counts. | As expected | Not applicable: automated test | `test_a_bad_batch_stops_before_any_database_change` in `test_loading.py` |
| #20 | Rows that can't be stored: blank or unknown keys, an ID over 64 characters, a value over 255 characters, copies, rows that clash on a key, and labels with no matching order or customer. | Each row is rejected and counted by reason, and the rest of the batch loads. | As expected | Not applicable: automated test | `test_rows_that_cannot_be_stored_are_rejected_and_counted_without_stopping` in `test_loading.py` |
| #25 | A candidate estimator raises during per-batch retraining (`retrain-batch` CLI). | The failing candidate is reported, the remaining candidates train and log, and the command exits 1. | As expected | Not applicable: automated test | `test_cli_trains_and_logs_real_models_after_candidate_failure` in `test_retrain.py` |
| #25 | A fitted candidate exceeds the 50,000,000-byte size cap. | `training.train` refuses the candidate before creating an MLflow run, `retrain` isolates the failure, and the command exits 1. | As expected | Not applicable: automated test | `test_shared_harness_stops_oversized_model_before_upload`, `test_artifact_limit_matches_the_champion_rule_and_rejects_52_4_mb`, and `test_candidate_size_failures_and_unique_ids` in `test_retrain.py` |
| #27 | A candidate fails during `uv run run-batch` Stage 4 (`Train and log`). | Surviving candidates still log under the same `etl_run_id`, Stage 4 prints `failed after`, the failed candidate name is reported on stderr without leaking URLs, and `run-batch` exits 1. | As expected | Not applicable: automated test | `test_run_batch_wires_retrain_offline_and_isolates_candidate_failures` in `test_batch.py` |

## Real failures

These failures showed up while the features were built, and each links to the commit that fixed it. None was measured for recovery time, since each was found and fixed before a release.

| Source | Fault | Expected result | Observed result | Fix |
| --- | --- | --- | --- | --- |
| #20 | A database error during a load. | The error text names the failure without showing data. | The error text printed the data rows the failed statement sent. | [2656580](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/265658072ec27d822cbb5c29b7e0cbb6b5b11dcc): `config.create_db_engine` sets `hide_parameters`, and `test_a_failure_on_the_third_table_leaves_all_three_unchanged_and_shows_no_rows` checks it. |
| #20 | A later batch has an ID that differs from a stored one only by trailing spaces, such as `o1 ` for `o1`. MySQL compares IDs ignoring trailing spaces. | The row counts as already stored. | The whole load stopped. | [2656580](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/265658072ec27d822cbb5c29b7e0cbb6b5b11dcc): IDs are compared without trailing spaces, and `test_a_later_batch_keeps_stored_orders_and_labels_and_adds_customer_rows` checks it. |
| #20 | A row has an ID longer than the database's 64-character limit. | The row is rejected and counted, and the rest of the batch loads. | The whole load stopped. | [2656580](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/265658072ec27d822cbb5c29b7e0cbb6b5b11dcc): such rows are rejected as "order_id longer than 64 characters", and `test_rows_that_cannot_be_stored_are_rejected_and_counted_without_stopping` checks it. |
| #13 | The training harness branch was rebased onto `dev`, whose final cleaning code replaced `load_clean_base_data` with `clean_frame`. | The harness reads and cleans each time window. | The harness broke, since it still called `load_clean_base_data`. | [0d7a7e9](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/0d7a7e999ba126759a38983cd4bcf10b20acabda): the harness reads each window with `data.load_base_data` and cleans each table with `clean_frame`. |
| #11 | `test_restart_drill.py` called `mlflow.set_tracking_uri(...)`, leaving the global tracking URI cached across pytest tests in CI. | Later tests overriding `MLFLOW_TRACKING_URI` via environment variables write to their own temporary MLflow store. | Later tests in `test_training.py` failed with missing experiment or extra run counts in CI. | [7a98377](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/7a98377fc7f7c2c5b82f27d30a5881c3e0601ae8): `test_restart_drill.py` uses `monkeypatch.setenv` and resets `_tracking_uri`, `_active_experiment_id`, and `MLFLOW_EXPERIMENT_ID`. |
| #15 | Registering an MLflow 3 logged model over REST sent its `mlflow-artifacts` path with `run_id` without passing `model_id`. | `champion-pick --register` creates a READY model version on the live MLflow server. | The team MLflow server rejected registration with `INVALID_PARAMETER_VALUE`. | [306d1f2](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/306d1f2765b859bfe602636f4b3b846074435ada): `champion.py` passes `model_id=source.logged_id` for logged models and keeps `None` for legacy run models. |
| #27 | `_load_champion` and `_register_champion` called `mlflow.set_registry_uri`, exporting `MLFLOW_REGISTRY_URI` into later tests. | Later registry tests in `test_champion.py` use their own isolated SQLite tracking and registry store. | `test_cli_registers_and_loads_only_exact_sources` failed in CI because `MLFLOW_REGISTRY_URI` still pointed at `test_batch`'s temporary database. | [9c7fa6d](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/9c7fa6d03d6706f46e47b0fb9a9c65f2290849ae): removed `mlflow.set_registry_uri` from `batch.py` and `test_batch.py`, and cleared `MLFLOW_REGISTRY_URI` in the fixture. |
