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
| 6 | Which models were trained, and which one is the champion | Boosted trees, Extra Trees, Random Forest and baseline logistic were compared. The registry review recorded `fraud-candidate` v5 (country plus 14-day recency) as `champion` and v6 (country only) as `challenger`. The team selected v7, which adds 30-day customer history, for the final assessment. | [Model review](model-review.md), [champion selection](champion.md), [decision log](decision-log.md) (D15-01 to D15-05, D22-01, D22-03), [champion pick evidence](evidence/15-champion-pick-k250.md) and [final v7 model card](model-card.md). The #35 deadline criterion remains open. The v7 run and card update date to 29 Nov UTC and 30 Nov SGT. #35 leaves the controlling timezone unspecified. |
| 7 | How the model retrains on each new batch | `uv run run-batch` loads the batch and compares `retrain.team_evaluation_inputs` with the pinned champion on the frozen #6 export | [per-batch retraining](retraining.md); [runbook](runbook.md), "Running a batch"; [decision log](decision-log.md), D25-01 and D25-02; two models logged per batch in the 29 Nov 2026 rehearsals ([failure log](failure-log.md)); hotspot and demo-machine rehearsals pending, owned by Glowing6635 and SpiralSky (#29) |
| 8 | How v7 scored on the held-back test window | This checkout pins v7 in [`config/final_test.toml`](../config/final_test.toml) with [`final_evaluation_enabled = false`](../config/time_split.toml). The team scored v7 once, `as_trained`, at `34d1dbc8` using the settings frozen at `e7fecbbb`. MLflow recorded run `181b8eb55a114c9a8138301b9ad155a4` as `FINISHED` at 16:01:57 UTC on 29 Nov, which is 00:01:57 SGT on 30 Nov, after the #23 deadline of 28 Nov. The `champion` alias stays on v5, and v7 has no alias. | The [final test runbook](final-test.md) describes the harness. The [model card](model-card.md) records 3,199 labelled fraud orders caught at K = 250/day. The [#34 impact evidence](evidence/34-final-impact-aggregates.md) records 112 model catches versus 91 rule catches at 154 matched flags. The remaining #34 evidence includes SGD exposure, distinct loyal customers wrongly flagged, unlinked fraud contributions, paired customer-level intervals, earlier comparison history and the count-and-SGD capacity chart. |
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
