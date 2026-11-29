# Registry status on 29 November 2026 (#15)

## Approved validation comparison

The [26 November comparison](15-champion-pick-k250.md) records K = 250 orders a
day, the validation ranking, the artifact sizes, the exact URIs of the elected
logged models, and the Comparison ID. SpiralSky, acting as the Trust & Safety
analyst, approved electing HistGB and Extra Trees on 27 November. Random Forest
stays second in the validation ranking. It was passed over for the elected pair
because it was over
[the 50 MB limit](../decision-log.md#d15-03--register-the-best-two-ranked-models-within-50-mb).
The comparison uses legacy validation provenance, so it wasn't checked that the
candidates scored exactly the same rows.

## Team MLflow readback

A signed-in read at 15:44 UTC on 29 November 2026 found the Extra Trees source
run FINISHED in `laneA-live`, experiment 2. It returned these
`fraud-candidate` versions and aliases:

| Version | Status | Alias | Source run |
| --- | --- | --- | --- |
| v4 | READY | None | the approved Extra Trees run |
| v5 | READY | `champion` | the `v2 country input + 14d recency` run |
| v6 | READY | `challenger` | the `v2 country input` run |

The approved model's URI is
the challenger artifact in the
[comparison output](15-champion-pick-k250.md#output-as-printed). The read
records v4's run, status and aliases. It is still open whether v4's exact
registered artifact source and download URI match that model.

An authorised reader can repeat the version and alias checks with
`MlflowClient.get_model_version`, `get_model_version_by_alias` and
`get_registered_model` on the team registry. To check the exact v4 artifact,
compare its version source and `get_model_version_download_uri` with the
approved logged model's artifact location.

SpiralSky directed the team to keep the v5 and v6 aliases as they were found,
and to record the approved Extra Trees as v4 without an alias.
[The decision to keep v5 and v6](../decision-log.md#d15-07--retain-v5-and-v6-and-record-extra-trees-v4)
records the decision and its scope.

## Sprint 3 assessment

The
[Sprint 3 validation review](../model-review.md#6-second-review-sprint-3-29-nov-2026)
selected the combined model. It was registered as READY v7 without an alias,
under
[the combined candidate decision](../decision-log.md#d22-04--joint-preparation-of-combined-v2-country-input-14-day-recency-and-30-day-customer-history).
The
[settings freeze for the final test](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/e7fecbbb865181db6fbbd14fd2647eefd4d2b01f/config/final_test.toml)
pins v7 by number, in `as_trained` mode. Glowing6635 reported the one-time
final test as a run in team MLflow. That run used v7 by number, while v5 and v6
held the recorded `champion` and `challenger` aliases.

## Acceptance evidence

| Criterion | Evidence and status |
| --- | --- |
| 1. Register the selected artifacts and alias the best | Partial. The comparison names both elected artifact URIs. The historical v1 and v2 versions and the new READY v4 version are recorded with their runs. The exact registry artifacts and the alias evidence for the elected Sprint 2 pair are still open. |
| 2. Record the comparison and reason | Complete. The validation table, the ranking rule, the reason for the champion and the reason for passing over Random Forest are in the [comparison](15-champion-pick-k250.md) and the [model review](../model-review.md). |
| 3. Choose at the first review early in Sprint 2 with the analyst | Partial. The [24 November sign-off](../model-review.md#4-criterion-3-acting-analyst-sign-off) names SpiralSky as the acting analyst and records the selection. The 27 November approval covers the replacement challenger. Whether the choice was made early in Sprint 2 is still unverified. |
| 4. Record the previous version and demonstrate rollback | Partial. The [runbook](../runbook.md#champion-alias-move-and-rollback) describes the move and restore. The [retained-trial drill](../champion.md#verified-retained-trial-rollback) records moves from v1 to v2 and back, with previous-version tags. Rollback evidence for the elected HistGB and Extra Trees pair is still open. |
