# Handover

This is the handover pack for the release on 30 Nov 2026, 09:00 (SGT). It lets a reviewer outside the team find and check the fraud-prediction system without asking the team. Reviewers read: they get read-only logins, and every run is shown by the team at the stakeholder demo, with the rehearsal records as proof that it works. The release checklist below lists what the pack must answer; each row's answer links to the file, commit, MLflow run or screenshot that proves it. Logins and addresses for reviewers are never in git: they are added only to the copy delivered in the release archive.

## Release checklist

A row whose proof says "pending" isn't done yet, and names the issue that finishes it.

| # | Item | Answer | Proof |
| --- | --- | --- | --- |
| 1 | How to install the code and run the checks | `uv sync`, then `uv run pytest` | [README](../README.md), "Setup" and "Checks" |
| 2 | How to run one batch end to end within 3 minutes | `uv run run-batch` with the batch's three file URLs | [README](../README.md), "Batch command"; [runbook](runbook.md), "Running a batch"; [decision log](decision-log.md), D27-01; rehearsals on 29 Nov 2026 took 136.2 to 414.7 s in total, the best two 154.1 and 136.2 s and an evening run 414.7 s when the route to AWS was congested ([failure log](failure-log.md)); hotspot and demo-machine rehearsals pending, owned by Glowing6635 and SpiralSky (#29) |
| 3 | How the database is built, and what each table and column holds | Tables from `uv run rds-schema tables`; one read-only login per engineer from `uv run rds-schema reader <name>` | [runbook](runbook.md), "RDS database"; [data dictionary](data-dictionary.md); `src/mlops_fraud_prediction_ca1/schema.sql` |
| 4 | Where MLflow keeps its runs and files, and why | Runs in RDS, files in S3, behind one Elastic Beanstalk server | [MLflow server design](mlflow-design.md); [decision log](decision-log.md), D8-01; research transcript (#8): https://claude.ai/share/02998146-af10-472d-a21f-05e215dc7623 |
| 5 | How to deploy the MLflow server, and which bundle is live | `eb deploy` from `mlflow-server/` | [deploy steps](../mlflow-server/DEPLOY.md); the live bundle in the release archive (see "Release archive"); redeployed and verified on 29 Nov 2026 with `uv run redeploy-check` ([runbook](runbook.md), "Restart drill") (#26) |
| 6 | Which models were trained, and which one is the champion | Boosted trees, Extra Trees, Random Forest, and baseline logistic compared; v2 boosted trees with country and 14-day recency is `fraud-candidate@champion` (`v5`), with v2 country-only (`v6`) as `challenger`. The combined candidate with 30-day customer history is registered as `v7` with no alias until the team agrees the final-test settings | [model review](model-review.md); [champion selection](champion.md); [second model review](model-review.md), section 6; [decision log](decision-log.md), D15-01 to D15-05, D22-01, D22-03; [champion pick evidence](evidence/15-champion-pick-k250.md); model card pending (#35) |
| 7 | How the model retrains on each new batch | `uv run run-batch` loads the batch and runs evaluation-mode retraining across `retrain.team_evaluation_inputs` against `fraud-candidate@champion` | [per-batch retraining](retraining.md); [runbook](runbook.md), "Running a batch"; [decision log](decision-log.md), D25-01; two models logged per batch in the 29 Nov 2026 rehearsals ([failure log](failure-log.md)); hotspot and demo-machine rehearsals pending, owned by Glowing6635 and SpiralSky (#29) |
| 8 | How the champion scored on the held-back test window | `uv run final-test` harness, recency refit option, and `--export-scores` ready with `v5` in `config/final_test.toml` and `final_evaluation_enabled = false` | [final test](final-test.md); [decision log](decision-log.md), D23-01; `config/final_test.toml`; `config/time_split.toml`; one-shot run and business impact pending (#23, #34) |
| 9 | Which orders analysts review first each day | `uv run review-queue` | [runbook](runbook.md), "Daily review queue"; ran on a rehearsal batch on 29 Nov 2026 and queued 120 orders |
| 10 | How the services come back after the sandbox stops, and when to start on demo day | Start at least 30 minutes before the demo (slowest measured 6:13 RDS wait + 1:35 EB reboot + 1:04 drill + 21-minute margin), or 60 minutes early when possible | [runbook](runbook.md), "Restart drill" and "Demo day"; [failure log](failure-log.md), "Restart drills and rehearsals"; SpiralSky laptop and hotspot check pending (#110) |
| 11 | How the whole system did in rehearsal, and what failed | Failure log and pre-demo checklist ready, including password-leak scan command | [failure log](failure-log.md); [runbook](runbook.md), "Pre-demo checklist"; timed rehearsals and the password scan passed on 29 Nov 2026 with `password_hits: 0 0`; hotspot and demo-machine rehearsals pending, owned by Glowing6635 and SpiralSky (#29) |
| 12 | Why the system works the way it does | One dated entry per decision, with its owner and reason | [decision log](decision-log.md) |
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

The release tag follows the contributor guide's `v<MAJOR>.<MINOR>.<RELEASE>` format and is made when the release merges into `main`. To build the archive, in Git Bash from an empty folder, with the sandbox started:

```bash
git -C <repository folder> archive --format=tar --prefix=code/ v1.0.0 | tar -x
aws elasticbeanstalk describe-environments --application-name mlflow-server --environment-names mlflow --region us-east-1 --query 'Environments[0].VersionLabel' --output text
aws elasticbeanstalk describe-application-versions --application-name mlflow-server --version-labels <version label> --region us-east-1 --query 'ApplicationVersions[0].SourceBundle.[S3Bucket,S3Key]' --output text
aws s3 cp s3://<S3Bucket>/<S3Key> mlflow-server-bundle/<version label>.zip
```

Then copy in the filled-in `handover.md` and zip `handover.md`, `code/` and `mlflow-server-bundle/` together.

## Access for reviewers

The delivered copy fills in this table. Every login only reads.

| Service | What a reviewer gets |
| --- | --- |
| RDS | Host, port, database name and a read-only login |
| MLflow | Server address and a login that can read every experiment |
| GitHub | Read access to each engineer's private repository. This repository is public |

## Checks before the release

Both are done at least 24 hours before the release, that is by 29 Nov 2026, 09:00.

| Check | Done on | From | By | Result |
| --- | --- | --- | --- | --- |
| Every login above works from a laptop outside the team | Pending | Pending | Glowing6635 | |
| The #8 research transcript link opens in a browser that isn't signed in | 27 Nov 2026, 01:55 SGT | A browser on a team laptop, not signed in to claude.ai | Glowing6635 | Passed: the shared conversation opened, starting with the question about MLflow on AWS |

## Individual packs

Each engineer owns their own pack, kept in their private repository, apart from this repository.

| Engineer | Holds | Reviewer can open the private repository |
| --- | --- | --- |
| Glowing6635 | Fraud-pattern analyses (#21), local analysis flow (#28), Prefect on AWS (#32), and cloud analysis flow (#36), complete on `main` of `Glowing6635/individual-fraud-analyses` | Pending: Glowing6635 gives reviewers read access |
| SpiralSky | SpiralSky's own work on the same four issues | Pending |

## Team check

Every teammate checks the group pack before it is delivered on 29 Nov 2026.

| Teammate | Checked on | Result |
| --- | --- | --- |
| Glowing6635 | Pending | |
| SpiralSky | Pending | |
