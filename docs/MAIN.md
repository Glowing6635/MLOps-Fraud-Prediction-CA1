# Project Documentation

## Working on the project

- [Contributor guide](contributors/README.md): the Git workflow, pull requests, reviews, keeping branches up to date, and releases.
- [Decision log](decision-log.md): the major decisions, with their dates, owners and reasons.

## Running the system

- [Runbook](runbook.md): how to create the cloud services, bring them back after the sandbox stops, and the checks to repeat before the demo.
- [Failure log](failure-log.md): every failure the team injected or met, what was expected, what happened and how long recovery took.
- [Rehearsal batches and reset](rehearsal-batches.md): practice batches with made-up data, the guarded rehearsal reset, and the one-command live run.
- [Handover](handover.md): the release checklist, the release archive, and what reviewers need to check the release.

## Data and infrastructure

- [Data dictionary](data-dictionary.md): every table and column in the team database.
- [MLflow server design](mlflow-design.md): why the server keeps its data in RDS and S3, and the limits of the first set-up.

## Models

- [Feature pipeline](feature-pipeline.md): the feature groups, and how to load a logged or registered pipeline.
- [Training harness](training.md): how to train and re-run a model, and what each MLflow run records.
- [Per-batch retraining](retraining.md): the command for evaluation mode, its inputs and counts, and what it records in MLflow.
- [Champion selection and rollback](champion.md): how to compare validation runs, register the top two and manage aliases.
- [Final test-window scoring](final-test.md): how the final champion and the rule are scored once on the test window, and what the run logs.

## The baseline rule

- [Baseline rule inputs](baseline-rule.md): account age for the hard-coded rule, and how missing or negative ages are handled.
- [Baseline rule and model comparison](baseline-rule.md): account age, past loyalty, and the stand-in rule's current threshold, X = 13.36 SGD, tuned on validation data for #18.

At K = 250 orders a day and 132 matched flags, the rule caught 73 fraud orders. A fresh fit of the boosted-trees candidate from #152 caught 102. An earlier, coarser grid chose X = 50 SGD, which tied 5 to 5 with that candidate at 7 matched flags. A protected replay of the pinned champion from the team registry gave the same 102 to 73 result and matched every validation score. [The check of the registered scores](decision-log.md#d18-08--verify-the-registered-score-pairs-before-finalizing-18) records that replay. It also records a signed-in read of the team's records at 15:50 UTC on 2026-11-28, which confirmed the same past champion. The Product Owner accepted the tuned threshold and the assumed K, as [the outcome entry for #18](decision-log.md#d18-07--18-outcome-criteria-status-and-score-file-key-check) records.
