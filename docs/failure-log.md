# Failure log

This log records every failure the team injected or met, what the system was expected to do, what it did, and how long it took to recover. It has three parts: restart drills and rehearsals, automated failure tests, and real failures found and fixed during development.

Times are written as minutes and seconds, so 1:04 is one minute and four seconds.

## Restart drills and rehearsals

A restart drill ends and restarts the AWS sandbox, then times how long the services take to work again. `uv run restart-drill` measures it, as the runbook's "Restart drill" section describes, and logs an MLflow run named `restart-drill` with the times. Each #29 rehearsal adds a row to the summary table and a row to the table of stage times. This log is the one place where the drills' times are recorded.

| Date | Source | Fault | Expected result | Observed result | Recovery time |
| --- | --- | --- | --- | --- | --- |
| 17 Nov 2026 | Restart drill for #11, in `docs/runbook.md`, with its MLflow run logged | The sandbox session ended and was started again. RDS was not stopped. | RDS, the MLflow server and the recorded model work again, with every run and the model still there. | Ending the session terminated the MLflow server's Beanstalk instance. Beanstalk launched a new one when the sandbox started, about a minute before the drill. RDS kept running and logged no events. The runs and the model were still there, since they live in RDS and S3, and the model gave its recorded predictions. | 1:04 in total |
| 26 Nov 2026 | Restart drill for #11, in `docs/runbook.md`, with no MLflow run logged | `fraud-db` was stopped for 2:06 (16:34 to 18:40 SGT), and the laptop's public address had changed before the drill. | After `fraud-db` starts, RDS and MLflow answer, and the model check logs a drill run. | `fraud-db` took 6:13 to become available. MLflow answered 200 OK before the drill. `uv run restart-drill` timed out at 29:58 on port 3306. Adding a `/32` rule for the laptop's new address to the RDS security group brought access back. | Timed out at 29:58, after an RDS start-up wait of 6:13 |
| 28 Nov 2026 | Restart drill for #11, in `docs/runbook.md`, with its MLflow run logged | The sandbox expired and was renewed. The replacement MLflow Beanstalk instance had booted before the renewal, and had gone into a 34-minute wait before retrying (`sleep 2048`). | Once `fraud-db` is available and MLflow recovers, the drill checks RDS, MLflow and the recorded v1 model. | Rebooting the replacement MLflow EC2 instance brought `/health` back to 200 OK in 1:35, and `uv run restart-drill` passed in 0:34. | 0:34 in total, plus 1:35 for the Beanstalk EC2 reboot |
| 29 Nov 2026 | Rehearsals for #27 and #29 on the `rehearsal` database, before any speed fix | A two-batch run of `uv run run-batch` from Richard Go's laptop, outside us-east-1, against RDS and MLflow in us-east-1. | Each batch finishes in 3:00 or less. | The batches took 9:46 and 15:55. There were three causes: scans of whole tables while loading (63 s), a customers subquery that ran once per row in the training read (315 to 689 s), and MLflow running `uv export` four times per model (190 s). | 9:46 and 15:55 in total |
| 29 Nov 2026 | Rehearsals for #27 and #29 after indexed lookups, a flat customers join and a cached requirements list | The same two-batch run. | Each batch finishes in 3:00 or less. | The batches took 4:57 and 5:12. The training read still took 80 s. Training and logging took 188 s and 204 s, mostly from about 80 MLflow HTTP calls at 0.75 s each. | 4:57 and 5:12 in total |
| 29 Nov 2026 | Rehearsals for #27 and #29 after reading date ranges in parallel, uploading the diagnostics tables once, and logging metrics after the model | The same run, repeated twice. | The batch finishes in 3:00 or less. | The first run's second batch took 2:21. A repeat took 3:05 for batch 1 and 2:38 for batch 2, so batch 1 was 5.5 s over budget. The training read took 35.9 s against its 15 s budget, since the network to RDS limits the reads. The run, `review-queue`, the Prefect flow from #28 and the password scan in step 6 of the pre-demo checklist all passed with `password_hits: 0 0`. | 2:21, then 3:05 and 2:38 in total |
| 29 Nov 2026 | Rehearsals for #27 and #29 after counting the training rows and the excluded rows in one scan | The same two-batch run, a little later, with MLflow rebooted after the sandbox was renewed. | Each batch finishes in 3:00 or less. | The batches took 2:34 and 2:16, both within budget. The training read still took 53.6 s and 35.6 s against its 15 s budget. The `review-queue` run, the Prefect flow from #28 and the password scan passed again with `password_hits: 0 0`. | 2:34 and 2:16 in total |
| 29 Nov 2026 | Timed rehearsal for #27, after a full rebuild of the rehearsal database with `rehearsal-reset`, which took about 50 minutes | One practice batch (`rehearsal_a`, 40 customers, 120 orders, 120 labels) with the combined v7 model and the baseline logistic model, from Richard Go's laptop in the evening. Windows and the internet provider of the laptop's address both reported the home fibre network. Richard Go believed he was on his phone for part of the session. | The batch finishes in 3:00 or less. | The run exited 0 but took 6:55 (414.7 s). The training read took 208.6 s, and train and log took 176.5 s. The database was healthy: CPU, CPU credits and storage were normal. A direct test of the laptop's route to S3 in us-east-1 gave 0.6 Mbit/s on one stream, 5.2 Mbit/s over eight, and 3.9 Mbit/s uploading. A speed test to another host on the same laptop gave about 100 Mbit/s. So transfers to AWS in the US were slow. The same read path had taken 2:16 to 2:34 earlier that day, and the database held the same 721,353 training rows as before. The test measured S3, not the database, so it is an inference that the same route slowed the database read. | 6:55 in total |
| 30 Nov 2026 | Timed runs for #27 with the saved copies empty and then filled, after the speed-ups that the decision log records that day | The same batch run on the rehearsal database, from Richard Go's laptop. Windows and the provider lookup named the home fibre network, which may not have been the network in use. | Each batch finishes in 3:00 or less. | With the saved copies filled, the run took 96.4 s. With them empty it took 254.9 s, since the training read took 191.2 s. Earlier stages of the same work gave 145.8 s and 220.7 s, and then 117.9 s and 171.5 s. | Not applicable |
| 30 Nov 2026 | Timed runs for #27 and #29 on a phone hotspot (Samsung Galaxy Note20 Ultra, Singtel Mobile) from Richard Go's laptop, which is the demo laptop, on the rehearsal database with its own saved copies | The demo-day order from the runbook: open port 3306, run `warm-cache`, then run `run-batch`. The second part ran a new batch with 120 orders inside the training window. | Each batch finishes in 3:00 or less. | `run-batch` took 102.5 s with the saved copies filled. `warm-cache` took 289.9 s, since the rehearsal database held rows that the copy lacked, so the training rows were read from the database over mobile data. The new batch took 112.5 s on its first run, which added its 120 rows to the copy, and 94.5 s on its second. | Not applicable |
| Not run yet | Release rehearsal for #29 on a mobile hotspot | Not run yet | Not run yet | Not run yet | Not run yet |

Each stage's time in a #29 rehearsal, against the stage budgets in the [decision log](decision-log.md):

| Run | Fetch and validate | Clean and load | Read training data | Train and log | Report | Total |
| --- | --- | --- | --- | --- | --- | --- |
| Budget | 25 s | 30 s | 15 s | 85 s | 15 s | 180 s |
| After indexed lookups, rehearsal 1 | 3.9 s | 16.6 s | 80.3 s | 188.3 s | 7.9 s | 297.2 s |
| After indexed lookups, rehearsal 2 | 3.7 s | 15.3 s | 79.9 s | 204.0 s | 8.1 s | 311.5 s |
| After parallel reads, rehearsal 2 | 3.3 s | 13.4 s | 35.9 s | 80.5 s | 7.6 s | 140.9 s |
| After parallel reads, repeat, rehearsal 1 | 3.6 s | 14.7 s | 63.5 s | 95.2 s | 8.1 s | 185.5 s |
| After parallel reads, repeat, rehearsal 2 | 3.8 s | 14.2 s | 35.9 s | 95.8 s | 7.8 s | 157.8 s |
| After the one-scan count, rehearsal 1 | 3.3 s | 15.1 s | 53.6 s | 74.0 s | 8.0 s | 154.1 s |
| After the one-scan count, rehearsal 2 | 3.1 s | 14.2 s | 35.6 s | 75.6 s | 7.6 s | 136.2 s |
| One batch after a database rebuild, evening | 6.5 s | 14.8 s | 208.6 s | 176.5 s | 8.1 s | 414.7 s |
| After saving the validation rows and training candidates together, saved copies empty | 2.6 s | 12.5 s | 96.5 s | 100.1 s | 8.8 s | 220.7 s |
| After saving the validation rows and training candidates together, saved copies filled | 3.5 s | 12.2 s | 24.7 s | 97.3 s | 7.8 s | 145.8 s |
| After sending a run's files and values together, saved copies empty | 3.5 s | 14.7 s | 76.7 s | 64.4 s | 11.9 s | 171.5 s |
| After sending a run's files and values together, saved copies filled | 3.2 s | 12.6 s | 25.1 s | 66.0 s | 10.8 s | 117.9 s |
| After scoring the champion early, saved copies empty | 2.7 s | 12.4 s | 191.2 s | 40.3 s | 7.6 s | 254.9 s |
| After scoring the champion early, saved copies filled | 3.7 s | 12.8 s | 35.2 s | 37.1 s | 7.3 s | 96.4 s |
| On the phone hotspot, saved copies filled | 2.8 s | 13.3 s | 34.6 s | 44.1 s | 7.7 s | 102.5 s |
| On the phone hotspot, new batch of 120 orders in the window, first run | 3.0 s | 15.2 s | 44.8 s | 41.3 s | 8.1 s | 112.5 s |
| On the phone hotspot, the same batch again | 2.6 s | 12.5 s | 33.4 s | 38.5 s | 7.2 s | 94.5 s |

From the "scoring the champion early" rows on, the "Read training data" time also includes loading and scoring the champion, which earlier code did in "Train and log". The "Total" in these rows is the command's own total, so it differs a little from the wall time of the whole process.

The training read from the database took between 76.7 and 208.6 s across the runs on 29 and 30 Nov. So a run with empty saved copies can go over 180 s on this laptop's route to us-east-1. The saved copies are the fix, and `uv run warm-cache` fills them before a demo. In the runs with filled copies, the slowest part is now the check that the database still matches the copy, which took 21.5 to 26.4 s on the server.

The first batch of the repeat after parallel reads went over 180 s, so a run's total varies by about 45 s with the network to RDS and the load on MLflow. The two runs after the one-scan count both met the total. But the training read was still over its own 15 s budget, and the total stayed under 180 s only because train and log was faster than its budget. The evening run came when transfers from the laptop to AWS in the US were slow (see the database rebuild row in the first table). Its training read took 208.6 s against 35.6 s in the best run, and train and log took 176.5 s against 74.0 s. So the total depends more on the route to us-east-1 than on the code. The earlier runs were measured on a laptop outside us-east-1, and their network's name wasn't recorded, so the demo network may differ.

Each rehearsal batch held 40 customers, 120 orders and 120 labels. The 140.9 s rehearsal loaded batch 2 and showed these row counts before and after:

- batches: 6 to 7
- customers: 901,512 to 901,552
- orders: 950,489 to 950,609
- labels: 950,472 to 950,592

It logged 2 MLflow runs under the experiment `rehearsal`, and printed a link that lists the runs tagged with that batch's `etl_run_id`. The `review-queue` run on batch 1 queued 120 orders with the `v5` champion.

The first runs inside the 3:00 total were on 29 Nov, from a laptop outside us-east-1. None ran on the demo machine or the demo network. SpiralSky's own flow for #28 hasn't been run in a rehearsal, so only Richard Go's flow is recorded here.

Each stage's time, from the start of the drill:

| Date | RDS start-up wait | RDS answers | MLflow answers | Model check passes | Total |
| --- | --- | --- | --- | --- | --- |
| 17 Nov 2026 | None, since RDS wasn't stopped | 0:06 | 0:47 | 0:58 | 1:04 |
| 26 Nov 2026 | 6:13 | Failed, since port 3306 was blocked for the changed address | 200 OK before the drill | Not reached | Timed out at 29:58 |
| 28 Nov 2026 | None, already `available`. The Beanstalk reboot took 1:35 | 0:06 | 0:07 | 0:28 | 0:34 |

- On 17 Nov, RDS took 0:06, the MLflow server 0:41 more, and the model check 0:11 more. The drill ended 0:06 after the model check. These times leave out the minute Beanstalk took to replace its instance before the drill started. There was no RDS start-up wait, since RDS wasn't stopped.
- On 26 Nov, `fraud-db` took 6:13 to start from stopped, and the drill then timed out because the laptop's address had changed.
- On 28 Nov, rebooting the replacement MLflow EC2 instance ended its wait after the sandbox expired, in 1:35. The drill itself finished in 0:34 from Richard Go's laptop.

The 17 Nov and 28 Nov drills ran from Richard Go's laptop, on a network that wasn't recorded. Future drills and #29 rehearsals should record the network's name with the timing.

## Failure tests

Each test injects a fault and checks the result, and runs in `uv run pytest`. The database tests run only when `TEST_MYSQL_URL` points at a throwaway MySQL database, as it does in CI. A failure in a test has no recovery time, since nothing needs recovering.

| Source | Fault | Expected result | Observed result | Recovery time | Test |
| --- | --- | --- | --- | --- | --- |
| #19 | A file's download fails: the server answers 404, keeps answering 503, or stops answering. | The batch stops with `DownloadFailed`, naming the file. A 404 isn't retried, and other failures are retried at most 3 times. | As expected | Not applicable: automated test | `test_a_failed_download_stops_after_at_most_three_retries` in `test_batch_files.py` |
| #19 | A file's download fails because the server can't be reached. | The batch stops with `DownloadFailed` after 3 retries. | As expected | Not applicable: automated test | `test_an_unreachable_host_fails_after_three_retries` in `test_batch_files.py` |
| #19 | A file is not CSV text. It is an HTML page, binary data, JSON, or text that can't be parsed. | The batch stops with `NotCsv`, naming the file. | As expected | Not applicable: automated test | `test_a_bad_file_stops_the_batch_with_a_named_error` in `test_batch_files.py` |
| #19 | A required column is missing or renamed. | The batch stops with `MissingColumns`, naming the file. | As expected | Not applicable: automated test | `test_a_bad_file_stops_the_batch_with_a_named_error` in `test_batch_files.py` |
| #19 | A file has only a header, or is empty. | The batch stops with `NoRows`, naming the file. | As expected | Not applicable: automated test | `test_a_bad_file_stops_the_batch_with_a_named_error` in `test_batch_files.py` |
| #19 | The three file names don't share one batch suffix. | The batch stops with `BadFileNames`. | As expected | Not applicable: automated test | `test_files_must_share_one_batch_suffix` in `test_batch_files.py` |
| #19 | A file has an extra column. | A warning names the column, the column is dropped, and the batch goes on. | As expected | Not applicable: automated test | `test_an_extra_column_is_a_warning_and_is_dropped` in `test_batch_files.py` |
| #20 | Inserting into the third table, labels, fails partway through a load. | The load stops with the database's error. All three tables keep their earlier rows, and the error text shows no data rows. | As expected | Not applicable: automated test | `test_a_failure_on_the_third_table_leaves_all_three_unchanged_and_shows_no_rows` in `test_loading.py` |
| #20 | The same batch is loaded twice. | The second load adds nothing, and reports every row as already stored. | As expected | Not applicable: automated test | `test_loading_the_same_batch_twice_leaves_row_counts_unchanged` in `test_loading.py` |
| #20 | A batch with one of the #19 faults reaches the load command: a file that can't be read, content that is not CSV, a renamed column, a file with no rows, or file names that don't share a suffix. | The load stops before any database change, so all four tables keep their row counts. | As expected | Not applicable: automated test | `test_a_bad_batch_stops_before_any_database_change` in `test_loading.py` |
| #20 | Rows that can't be stored: blank or unknown keys, an ID over 64 characters, a value over 255 characters, copies, rows that clash on a key, and labels with no matching order or customer. | Each row is rejected and counted by reason, and the rest of the batch loads. | As expected | Not applicable: automated test | `test_rows_that_cannot_be_stored_are_rejected_and_counted_without_stopping` in `test_loading.py` |
| #25 | A candidate model raises an error during per-batch retraining with the `retrain-batch` command. | The failing candidate is reported, the other candidates train and log, and the command exits 1. | As expected | Not applicable: automated test | `test_cli_trains_and_logs_real_models_after_candidate_failure` in `test_retrain.py` |
| #25 | A fitted candidate is over the 50,000,000-byte size limit. | `training.train` refuses the candidate before creating an MLflow run, `retrain` keeps the failure to that candidate, and the command exits 1. | As expected | Not applicable: automated test | `test_shared_harness_stops_oversized_model_before_upload`, `test_artifact_limit_matches_the_champion_rule_and_rejects_52_4_mb`, and `test_candidate_size_failures_and_unique_ids` in `test_retrain.py` |
| #27 | A candidate fails in stage 4 of `uv run run-batch` (`Train and log`). | The other candidates still log under the same `etl_run_id`. Stage 4 prints `failed after`, the failed candidate's name is reported on stderr without showing any URL, and `run-batch` exits 1. | As expected | Not applicable: automated test | `test_run_batch_wires_retrain_offline_and_isolates_candidate_failures` in `test_batch.py` |

## Real failures

These failures showed up while the features were built, and each links to the commit that fixed it. None was measured for recovery time, since each was found and fixed before a release.

| Source | Fault | Expected result | Observed result | Fix |
| --- | --- | --- | --- | --- |
| #20 | A database error during a load. | The error text names the failure without showing data. | The error text printed the data rows the failed statement sent. | [The fix](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/265658072ec27d822cbb5c29b7e0cbb6b5b11dcc): `config.create_db_engine` sets `hide_parameters`, and `test_a_failure_on_the_third_table_leaves_all_three_unchanged_and_shows_no_rows` checks it. |
| #20 | A later batch has an ID that differs from a stored one only by trailing spaces, such as `o1 ` for `o1`. MySQL ignores trailing spaces when it compares IDs. | The row counts as already stored. | The whole load stopped. | [The same fix](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/265658072ec27d822cbb5c29b7e0cbb6b5b11dcc): IDs are compared without trailing spaces, and `test_a_later_batch_keeps_stored_orders_and_labels_and_adds_customer_rows` checks it. |
| #20 | A row has an ID longer than the database's 64-character limit. | The row is rejected and counted, and the rest of the batch loads. | The whole load stopped. | [The same fix](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/265658072ec27d822cbb5c29b7e0cbb6b5b11dcc): such rows are rejected as "order_id longer than 64 characters", and `test_rows_that_cannot_be_stored_are_rejected_and_counted_without_stopping` checks it. |
| #13 | The training harness branch was rebased onto `dev`, where the final cleaning code had replaced `load_clean_base_data` with `clean_frame`. | The harness reads and cleans each time window. | The harness broke, since it still called `load_clean_base_data`. | [The fix](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/0d7a7e999ba126759a38983cd4bcf10b20acabda): the harness reads each window with `data.load_base_data` and cleans each table with `clean_frame`. |
| #11 | `test_restart_drill.py` called `mlflow.set_tracking_uri(...)`, which left the global tracking URI set for later pytest tests in CI. | Later tests that set `MLFLOW_TRACKING_URI` in the environment write to their own temporary MLflow store. | Later tests in `test_training.py` failed in CI, with a missing experiment or too many runs. | [The fix](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/7a98377fc7f7c2c5b82f27d30a5881c3e0601ae8): `test_restart_drill.py` uses `monkeypatch.setenv`, and resets `_tracking_uri`, `_active_experiment_id` and `MLFLOW_EXPERIMENT_ID`. |
| #15 | Registering an MLflow 3 logged model over REST sent its `mlflow-artifacts` path with `run_id`, but without `model_id`. | `champion-pick --register` creates a READY model version on the live MLflow server. | The team MLflow server refused the registration with `INVALID_PARAMETER_VALUE`. | [The fix](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/306d1f2765b859bfe602636f4b3b846074435ada): `champion.py` passes `model_id=source.logged_id` for logged models, and keeps `None` for older models logged with a run. |
| #27 | `_load_champion` and `_register_champion` called `mlflow.set_registry_uri`, which left `MLFLOW_REGISTRY_URI` set for later tests. | Later registry tests in `test_champion.py` use their own separate SQLite tracking and registry store. | `test_cli_registers_and_loads_only_exact_sources` failed in CI, because `MLFLOW_REGISTRY_URI` still pointed at the temporary database from `test_batch`. | [The fix](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/9c7fa6d03d6706f46e47b0fb9a9c65f2290849ae): `mlflow.set_registry_uri` was removed from `batch.py` and `test_batch.py`, and the test fixture clears `MLFLOW_REGISTRY_URI`. |
