# Handover

This is the handover pack for the release on 30 Nov 2026 at 09:00 SGT. It lets a reviewer outside the team find and check the fraud-prediction system without asking the team.

Reviewers only read. They get read-only logins, and the team runs everything live at the stakeholder demo, with the rehearsal records as proof that it works. The release checklist below lists what the pack must answer, and each answer links to the file, commit, MLflow run or screenshot that proves it. Logins and addresses for reviewers are never in git. They are added only to the copy delivered in the release archive.

## Release checklist

A row whose proof says "pending" isn't done yet, and names the issue that finishes it.

| # | Item | Answer | Proof |
| --- | --- | --- | --- |
| 1 | How to install the code and run the checks | `uv sync --locked`, then `uv run pytest` | [README](../README.md), "Setup" and "Checks" |
| 2 | How to run one batch end to end within 3 minutes | `uv run run-batch` with the batch's three file URLs | [README](../README.md), "Batch command". [Runbook](runbook.md), "Running a batch". The stage budgets in the [decision log](decision-log.md). Rehearsals on 29 Nov 2026 took 136.2 to 414.7 s in total. The best two took 154.1 and 136.2 s, and an evening run took 414.7 s when the route to AWS was congested ([failure log](failure-log.md)). Rehearsals on the hotspot and the demo machine are pending, owned by Glowing6635 and SpiralSky (#29). |
| 3 | How the database is built, and what each table and column holds | `uv run rds-schema tables` creates the tables, and `uv run rds-schema reader <name>` creates one read-only login per engineer | [Runbook](runbook.md), "RDS database". [Data dictionary](data-dictionary.md). `src/mlops_fraud_prediction_ca1/schema.sql` |
| 4 | Where MLflow keeps its runs and files, and why | Runs in RDS and files in S3, behind one Elastic Beanstalk server | [MLflow server design](mlflow-design.md). The decision on where the server keeps its data, in the [decision log](decision-log.md). The [research transcript](https://claude.ai/share/02998146-af10-472d-a21f-05e215dc7623) for #8. |
| 5 | How to deploy the MLflow server, and which bundle is live | `eb deploy` from `mlflow-server/` | [Deploy steps](../mlflow-server/DEPLOY.md). The live bundle is in the release archive, as "Release archive" below says. The server was redeployed and checked on 29 Nov 2026 with `uv run redeploy-check` ([runbook](runbook.md), "Restart drill") (#26). |
| 6 | Which models were trained, and which one is the champion | Boosted trees, Extra Trees, Random Forest and a baseline logistic model were compared. `fraud-candidate` v7, which adds 30-day customer history, is the `champion`, and v5, which uses the country and 14-day recency, is the `challenger`. The registry review had recorded v5 as `champion` and v6, which uses the country only, as `challenger`. The team chose v7 for the final evaluation and promoted it after the final test. | [Model review](model-review.md), [champion selection](champion.md), the decisions on the champion, its promotion to v7, customer history, and the country and recency inputs in the [decision log](decision-log.md), the [champion pick evidence](evidence/15-champion-pick-k250.md) and the [v7 model card](model-card.md). The deadline criterion in #35 is still open. The v7 run and the card's update fall on 29 Nov in UTC and 30 Nov in SGT, and #35 doesn't say which time zone counts. |
| 7 | How the model retrains on each new batch | `uv run run-batch` loads the batch, then compares the candidates in `retrain.team_evaluation_inputs` with the pinned champion on the frozen validation export from #6 | [Per-batch retraining](retraining.md). [Runbook](runbook.md), "Running a batch". The two retraining decisions in the [decision log](decision-log.md). Two models were logged per batch in the 29 Nov 2026 rehearsals ([failure log](failure-log.md)). Rehearsals on the hotspot and the demo machine are pending, owned by Glowing6635 and SpiralSky (#29). |
| 8 | How v7 scored on the held-back test window | This checkout pins v7 in [`config/final_test.toml`](../config/final_test.toml), with [`final_evaluation_enabled = false`](../config/time_split.toml). The team scored v7 once, `as_trained`, with the settings an earlier commit had frozen. MLflow marked the v7 test run `FINISHED` at 16:01:57 UTC on 29 Nov, which is 00:01:57 SGT on 30 Nov, after the #23 deadline of 28 Nov. The `champion` alias was on v5 during the scoring. After it, v7 became `champion` and v5 `challenger`, as row 6 says. | The [final test runbook](final-test.md) describes how the scoring runs. The [model card](model-card.md) records 3,199 labelled fraud orders caught at K = 250 a day. The [impact evidence for #34](evidence/34-final-impact-aggregates.md) records 112 catches by the model against 91 by the rule, at 154 matched flags. The rest of the #34 evidence covers the SGD at stake, how many distinct loyal customers were wrongly flagged, fraud that couldn't be linked to a customer, paired customer-level intervals, earlier comparisons, and the chart of capacity in orders and SGD. |
| 9 | Which orders analysts review first each day | `uv run review-queue` | [Runbook](runbook.md), "Daily review queue". It ran on a rehearsal batch on 29 Nov 2026 and queued 120 orders. |
| 10 | How the services come back after the sandbox stops, and when to start on demo day | Start at least 30 minutes before the demo, or 60 minutes early when possible. The slowest measured times were a 6:13 RDS wait, a 1:35 Elastic Beanstalk reboot and a 1:04 drill, plus a 21-minute margin. | [Runbook](runbook.md), "Restart drill" and "Demo day". [Failure log](failure-log.md), "Restart drills and rehearsals". SpiralSky's laptop and hotspot check is pending (#110). |
| 11 | How the whole system did in rehearsal, and what failed | The failure log and the pre-demo checklist are ready, with the command that scans for leaked passwords | [Failure log](failure-log.md). [Runbook](runbook.md), "Pre-demo checklist". The timed rehearsals and the password scan passed on 29 Nov 2026 with `password_hits: 0 0`. Rehearsals on the hotspot and the demo machine are pending, owned by Glowing6635 and SpiralSky (#29). |
| 12 | Why the system works the way it does | One dated entry per decision, with its owner and reason | [Decision log](decision-log.md) |
| 13 | How a reviewer reaches RDS, MLflow and GitHub | In the delivered copy only | "Access for reviewers" below |
| 14 | What each engineer delivered alone | One private repository per engineer | "Individual packs" below |

## Release archive

The archive is one zip file holding:

| Path in the archive | What it is |
| --- | --- |
| `handover.md` | This document, with "Access for reviewers" filled in. Use this copy, not the blank one under `code/docs/` |
| `code/` | The pipeline code at the release tag, `v1.0.0` on `main` |
| `code/docs/runbook.md` | The runbook |
| `mlflow-server-bundle/<version label>.zip` | The exact Elastic Beanstalk bundle the MLflow server runs |

The release tag follows the contributor guide's `v<MAJOR>.<MINOR>.<RELEASE>` format, and is made when the release merges into `main`. To build the archive, start the sandbox, then run this in Git Bash from an empty folder:

```bash
git -C <repository folder> archive --format=tar --prefix=code/ v1.0.0 | tar -x
aws elasticbeanstalk describe-environments --application-name mlflow-server --environment-names mlflow --region us-east-1 --query 'Environments[0].VersionLabel' --output text
aws elasticbeanstalk describe-application-versions --application-name mlflow-server --version-labels <version label> --region us-east-1 --query 'ApplicationVersions[0].SourceBundle.[S3Bucket,S3Key]' --output text
aws s3 cp s3://<S3Bucket>/<S3Key> mlflow-server-bundle/<version label>.zip
```

Then copy in the filled-in `handover.md`, and zip `handover.md`, `code/` and `mlflow-server-bundle/` together.

## Access for reviewers

The delivered copy fills in this table. Every login can only read.

| Service | What a reviewer gets |
| --- | --- |
| RDS | Host, port, database name and a read-only login |
| MLflow | Server address and a login that can read every experiment |
| GitHub | Read access to each engineer's private repository. This repository is public |

## Checks before the release

Both checks are due at least 24 hours before the release, so by 29 Nov 2026 at 09:00.

| Check | Done on | From | By | Result |
| --- | --- | --- | --- | --- |
| Every login above works from a laptop outside the team | Pending | Pending | Glowing6635 | |
| The research transcript link for #8 opens in a browser that isn't signed in | 27 Nov 2026, 01:55 SGT | A browser on a team laptop, not signed in to the site that hosts the transcript | Glowing6635 | Passed. The shared conversation opened, starting with the question about MLflow on AWS |

## Individual packs

Each engineer owns their own pack, kept in their private repository, apart from this repository.

| Engineer | Holds | Reviewer can open the private repository |
| --- | --- | --- |
| Glowing6635 | Fraud-pattern analyses (#21), the local analysis flow (#28), Prefect on AWS (#32) and the cloud analysis flow (#36), all finished on `main` of `Glowing6635/individual-fraud-analyses` | Pending. Glowing6635 gives reviewers read access |
| SpiralSky | SpiralSky's own work on the same four issues | Pending |

## Team check

Every teammate checks the group pack before it is delivered on 29 Nov 2026.

| Teammate | Checked on | Result |
| --- | --- | --- |
| Glowing6635 | Pending | |
| SpiralSky | Pending | |
