# Picking the champion and rolling back

`champion-pick` picks the `champion` and `challenger` versions of the
`fraud-candidate` model, for #15. It ranks finished runs from the training harness
that are tagged `champion_eligible=True`, `exploratory=False` and
`git_dirty=False`, at the requested daily K. The order, set in
[#5](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/5), is:

1. most fraud caught at K
2. then higher average precision over the full validation window
3. then run ID, in ascending order.

The table shows fraud catchable at K when the harness recorded it. Average
precision must be present for a cohort with labelled fraud, and shows as N/A
when there is no fraud.

Candidates must match on input SHA-256 hashes, validation start and end, where
the end is the test start, cleaning policy version, and validation order and
fraud counts. If any run records `validation_rows_sha256`, every candidate must
record the same valid fingerprint. Invalid or conflicting evidence stops
selection. If no run has the fingerprint, the current harness's input and
aggregate records support a comparison labelled as legacy. Equal counts alone
can't prove the same rows were scored. When a producer starts logging
fingerprints, use a separate experiment that holds the complete comparable
cohort.

The table reports the saved-copy size the harness measured, when there is one.
The preview reports the exact elected artifact's size in bytes when its file
list gives it. A missing measurement shows as `unknown`. The note `>50 MB` means
more than 50,000,000 bytes. Size is for information when ranking and approving
registration. The size and fit-time limits decide which models are retrained
under #25, as
[the decision to rank and qualify retraining separately](decision-log.md#d15-02--rank-for-review-and-qualify-retraining-separately)
sets out.

## Pick at the model review

Copy `.env.example` to `.env`. Set `MLFLOW_TRACKING_URI` to the MLflow server
you mean to use, and `MLFLOW_EXPERIMENT_NAME` to the existing experiment that
holds the validation runs. Add the server credentials if it needs them. From the
repository root, print the comparison and the elected artifact IDs for the Trust
& Safety analyst to review:

```sh
uv run champion-pick --k 250
```

Keep the comparison and its printed Comparison ID with the analyst's sign-off.
Once the analyst approves and you are authorised to write to the registry, pass
the ID from that review:

```sh
uv run champion-pick --k 250 --register fraud-candidate --approve-comparison APPROVED_ID
```

Before writing to the registry, the command checks the tracking store, the
order of the ranking, the scores, the validation provenance and the two
resolved artifact identities against the approved ID. If an eligible run
arrives, the comparison changes, or the ID is in an older format, print a new
comparison and get approval for it. A size measurement can be added or
corrected without changing the ID. The sign-off records the analyst's approval.

For each of the top two runs, the selector needs one model named `model` with
an `MLmodel` manifest. It can be in the MLflow 3 logged-model layout or the
older run-artifact layout. A run with both layouts, or with several logged
models, needs investigating before registration. Each registry version records
`source_run_id`, the logical `artifact` (`runs:/<run>/model`), the
`resolved_artifact` location, `k` and its metrics. A version is reused only for
the same run, with the verified registry source and download location.

The best two ranked runs whose model is within 50 MB take `champion` and
`challenger`, under
[the decision to register the best two within 50 MB](decision-log.md#d15-03--register-the-best-two-ranked-models-within-50-mb).
A run known to be larger stays in the table and is passed over. The comparison
shows the validation rank and names the elected champion separately. A
displaced version keeps its registry entry. A new champion records the earlier
version in `previous_champion_version`.

## Move the alias and roll back

```python
from mlops_fraud_prediction_ca1 import champion

# Use an MlflowClient configured for the target registry.
champion.move_champion(client, "fraud-candidate", "<version>", "reason")
```

Before moving, record both alias targets. Check that the numeric versions are
READY and resolve to the model sources you expect.

The move records `previous_champion_version` and `champion_change_reason` on
the new champion, and gives the old champion the `challenger` alias. Promoting
the current challenger swaps the aliases. Promoting a third version displaces
the current challenger, whose version stays registered.

To roll back, read the champion's `previous_champion_version` tag and pass that
version and a rollback reason to `move_champion`. The version you roll back
from becomes the challenger. To restore an earlier challenger as well, record
its version before the move and set its alias again by hand after the rollback.

Run registry operations one at a time. The command writes `challenger` first
and `champion` last, so a failed write can leave a half-changed alias pair.
Retry the same authorised registration with its approved ID, or repeat the same
move with its destination and reason. Read both aliases after a failed write.
After each successful move, check both alias targets and their sources, and the
new champion's previous-version tag and change reason. If a registration retry
reports a changed comparison, stop for a review of the new comparison, and
check the current alias pair before another move.

## Rehearse the approved pair in a local registry

Use an empty private directory for the SQLite tracking and registry database,
with a separate local artifact folder inside it. Point both the tracking and
the registry URIs at that database before creating any runs or versions. Leave
the folders in place while versions refer to their file URIs.

1. Get the two retained model directories from an authorised reader of
   `laneA-live`, experiment 2. Match both original run IDs and logged-model
   URIs to the [approved comparison](evidence/15-champion-pick-k250.md).
   Require the `MLmodel` manifest and the complete list of artifact files.
   Check the export against the reader's SHA-256 list of relative paths and
   bytes. The Comparison ID ties the ranking to the artifact references.
2. In the local tracking store, create a separate local run for each package,
   and copy its files byte for byte with `MlflowClient.log_artifacts` under
   `model`. Keep the original run ID, the original logged-model URI, the
   Comparison ID and the source inventory digest in local run and version
   tags. Use the new local run ID as the registry version's `run_id`, and its
   local artifact directory as its source. The copied manifest keeps its
   original identity.
3. Register the two packages under a local `fraud-candidate`. Check that each
   version is `READY`, that its download URI resolves to the right local
   artifact directory, that the local files and SHA-256 values match the
   export, and that `mlflow.sklearn.load_model("models:/fraud-candidate/<version>")`
   loads the original package. Load with the approved source revision and
   locked dependencies. Then set `champion` to histogram gradient boosting and
   `challenger` to Extra Trees.
4. Record the starting alias pair. Call `move_champion` as above with the
   verified Extra Trees version. Read both aliases with
   `get_model_version_by_alias`. Check that they swapped, and that the new
   champion's `previous_champion_version` matches the starting champion. Pass
   that tag to the same function to restore the original champion. Check both
   aliases, and that the restored champion's new `previous_champion_version`
   tag names Extra Trees.

If the authorised export isn't available, stop before registration and record
which source couldn't be read. The
[packaged-pipeline replay](feature-pipeline.md#verify-a-real-local-fit-and-reload)
uses a separate model name and a fresh fit.
[The decision that local rehearsal needs the original packages](decision-log.md#d15-05--local-rehearsal-requires-the-original-packages)
sets the scope and who may read what.

## Team registry record

The Product Owner asked for the alias to be set and for rollback to be tried.

The source was the `laneA-live` rehearsal experiment, ID `2`, on the team
MLflow server. Its three eligible runs from #14 came from the same commit, with
seed 0 and the same validation window, at K = 250 orders a day. The separate
`fraud-prediction` experiment had one eligible run at this K. The three
exploratory runs with customer columns were left out.

| Rank | Model | Fraud caught at K | Average precision | `fraud-candidate` version | Final alias |
| --- | --- | --- | --- | --- | --- |
| 1 | HistGradientBoostingClassifier | 2893 | 0.3716 | 1 | `champion` |
| 2 | RandomForestClassifier | 2811 | 0.3495 | 2 | `challenger` |
| 3 | ExtraTreesClassifier | 2695 | 0.3434 | Not registered | None |

The first-ranked run caught 82 more fraud cases than the second at the same
daily review capacity. The live rollback check moved `champion` from version 1
to version 2, then back to version 1. After each move, both aliases resolved to
the expected READY versions and source runs, and the destination version
recorded the previous champion version.

See the [acting analyst's sign-off](model-review.md#4-criterion-3-acting-analyst-sign-off),
which applies to the recorded pair. Historical version 2, the random forest, is
187,236,750 bytes in the harness. That is over 50 MB, so it no longer qualifies
as challenger under the 50 MB rule.

After [PR #165](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/pull/165)
was merged, a live read-only rerun of `uv run champion-pick --k 250` against
`laneA-live` finished on 26 November 2026. The
[rerun evidence](evidence/15-champion-pick-k250.md) records its Comparison ID
and these sizes:

| Rank | Model | Harness size (bytes) | Artifact size (bytes) | Result |
| --- | --- | ---: | ---: | --- |
| 1 | HistGradientBoostingClassifier | 1,032,734 | 1,032,894 | Under 50,000,000 bytes. Elected `champion`. |
| 2 | RandomForestClassifier | 187,236,750 | Not shown | Over 50 MB. Passed over. |
| 3 | ExtraTreesClassifier | 23,109,033 | 23,109,193 | Under 50,000,000 bytes. Elected `challenger`. |

Both elected candidates, `champion` at rank 1 and `challenger` at rank 3, are
strictly under 50,000,000 bytes. By raw validation rank, the top two don't both
meet the limit.

### Verified retained-trial rollback

On 28 November 2026, the retained trial rehearsed rollback on the historical
HistGB and Random Forest pair.
[The decision on the retained-trial pair](decision-log.md#d15-06--retained-trial-pair-and-rollback-scope)
records what SpiralSky approved. The table summarises the states in SpiralSky's
rollback guide.

| Readback | `champion` | `challenger` | `previous_champion_version` on champion |
| --- | --- | --- | --- |
| Baseline | v1 | v2 | 2 |
| After promoting challenger | v2 | v1 | 1 |
| After restoring champion | v1 | v2 | 2 |

Both numeric versions read back READY, with unchanged sources, throughout the
drill. The promotion and the restore each recorded their change reason. This
drill covers only the historical pair in the retained trial.

### Team registry readback on 29 November 2026

The [dated readback](evidence/15-registry-status-2026-11-29.md) records READY
Extra Trees v4 from the approved Sprint 2 run. It shows `champion` on v5 and
`challenger` on v6 in the team registry. SpiralSky directed that v5 and v6 keep
their aliases and that v4 stay without one, as
[the decision to keep v5 and v6](decision-log.md#d15-07--retain-v5-and-v6-and-record-extra-trees-v4)
records. The registration command above writes both aliases, so any future use
against the team registry needs a new authorised operation.

The historical rollback drill and the Sprint 3 drill on v5 and v6, recorded in
[the decision on country and recency weighting](decision-log.md#d22-03--the-orders-country-and-training-only-recency-weighting),
each cover their own pair. There is still no evidence of rollback between the
HistGB and Extra Trees versions elected under the 50 MB rule.

### Promotion of v7 on 30 November 2026

After the final test, the alias moved from v5 to v7 with `move_champion`. The
readback shows `champion` on v7 and `challenger` on v5, both READY, and v7
records `previous_champion_version` 5 and its change reason. v6 keeps its entry
with no alias. See
[the decision to promote v7](decision-log.md#d15-08--promote-v7-to-champion-after-the-final-test).
