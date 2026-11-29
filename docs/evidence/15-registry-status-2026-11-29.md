# PBI #15 registry status on 29 November 2026

## Approved validation comparison

The [26 November comparison](15-champion-pick-k250.md) records K = 250 orders
per day, the validation ranking, artifact sizes, exact elected logged-model
URIs and Comparison ID
`81dbb7f314e29c815c09a468c85f32a8f3079a452f6d9aa5f75614f7c85eb965`.
SpiralSky, acting as the Trust & Safety analyst, approved the HistGB and Extra
Trees election on 27 November. Random Forest stays second in the validation
ranking and was passed over for the elected pair because it exceeded the
[D15-03 size limit](../decision-log.md#d15-03--register-the-best-two-ranked-models-within-50-mb).
The comparison uses legacy validation provenance. Exact scored-row identity
was unverified.

## Team MLflow readback

An authenticated read at 15:44 UTC on 29 November 2026 found the Extra Trees
source run FINISHED in `laneA-live` (experiment 2). It returned these
`fraud-candidate` version and alias bindings:

| Version | READY status | Alias | Source run |
| --- | --- | --- | --- |
| v4 | READY | None | `8af9db9f95e543cfbfebdef82545322c` |
| v5 | READY | `champion` | `b2bd3d5fa09c40eb8a0dc25494615377` |
| v6 | READY | `challenger` | `12211efba1a9439894aba6b331ac7bae` |

The v4 run ID matches the approved Extra Trees run. The approved model URI
in the comparison is `models:/m-2f7ebb90292f405c9482ef5e6e0bd90a`. The readback
records v4's run, status and aliases. Verification of its exact registered
artifact source and download URI against that model remains open. An authorized
reader can reproduce the version and alias checks using
`MlflowClient.get_model_version`, `get_model_version_by_alias` and
`get_registered_model` on the team registry. To verify the exact v4 artifact,
compare its version source and `get_model_version_download_uri` with the
approved logged model's artifact location.

SpiralSky directed the team to preserve the observed v5 and v6 aliases and
record approved Extra Trees as unaliased v4.
[D15-07](../decision-log.md#d15-07--retain-v5-and-v6-and-record-extra-trees-v4)
records the decision and scope.

## Sprint 3 assessment

The [Sprint 3 validation review](../model-review.md#6-second-review-sprint-3-29-nov-2026)
selected the combined model, run `319d13f11eb246e5b5ff625589d356fd`, registered
as READY v7 without an alias under
[D22-04](../decision-log.md#d22-04--joint-preparation-of-combined-v2-country-input-14-day-recency-and-30-day-customer-history).
The [public #23 freeze](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/e7fecbbb865181db6fbbd14fd2647eefd4d2b01f/config/final_test.toml)
pins numeric v7 in `as_trained` mode. Glowing6635 reported the one-shot
assessment as MLflow run `181b8eb55a114c9a8138301b9ad155a4`. That run used the
numeric v7 binding while v5 and v6 were the recorded alias pair.

## Acceptance evidence

| Criterion | Evidence and disposition |
| --- | --- |
| 1. Register the selected artifacts and alias the best | Partial. The comparison names both elected artifact URIs. The historical v1/v2 bindings and the new READY v4 run binding are recorded. The elected Sprint 2 pair's exact registry artifact mapping and alias evidence remain open. |
| 2. Record the comparison and reason | Complete. The validation table, ranking rule, reason for the champion, and reason for passing over Random Forest are recorded in the [comparison](15-champion-pick-k250.md) and [model review](../model-review.md). |
| 3. Choose at the first review early in Sprint 2 with the analyst | Partial. The [24 November sign-off](../model-review.md#4-criterion-3-acting-analyst-sign-off) identifies SpiralSky as acting analyst and records the selection. The 27 November approval covers the replacement challenger. Original early-Sprint-2 timing remains unverified. |
| 4. Record the previous version and demonstrate rollback | Partial. The [runbook](../runbook.md#champion-alias-move-and-rollback) describes the move and restore. The [retained-trial drill](../champion.md#verified-retained-trial-rollback) records reciprocal v1/v2 moves and previous-version tags. Rollback evidence for the elected HistGB and Extra Trees pair remains open. |
