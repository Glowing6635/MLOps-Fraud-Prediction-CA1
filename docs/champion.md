# Champion pick and rollback (PBI #15)

The selector ranks finished #13 harness runs tagged `champion_eligible=True`
with `exploratory=False` and `git_dirty=False` at the requested daily K. The
order follows [#5](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/5):
most fraud caught at K, then higher average precision over the full validation
window, then ascending run ID. The table shows fraud catchable at K when the
harness recorded it. Average precision must be present for a cohort with
labelled fraud and is undefined (N/A) when there is no fraud.

Compare candidates with matching input SHA-256 hashes, validation start and end
(the test start), cleaning policy version, and validation order and fraud counts.
If any run records `validation_rows_sha256`, every candidate must record the
same valid fingerprint. Invalid or conflicting evidence stops selection.
If all runs lack the fingerprint, the current harness's input and aggregate
records support a legacy comparison that is labelled as such. Equal counts
alone cannot establish scored-row identity. Use a separate experiment containing
the complete comparable cohort when a producer starts logging fingerprints.

The table reports the harness's measured saved-copy size when available. The
preview reports the exact elected artifact's byte size when its file inventory
provides it. An unavailable measurement is shown as `unknown`. The size note
`>50 MB` means more than 50,000,000 bytes. Size is informational for ranking
and registration approval. The size and fit-time limits govern the #25
retraining roster under [D15-02](decision-log.md#d15-02--rank-for-review-and-qualify-retraining-separately).

## Pick at the model review

Copy `.env.example` to `.env` and set `MLFLOW_TRACKING_URI` to the intended MLflow
server and `MLFLOW_EXPERIMENT_NAME` to the existing experiment containing the
validation runs. Supply the server credentials if required. From the repository
root, print the comparison and elected artifact IDs for the Trust & Safety
analyst to review:

```sh
uv run champion-pick --k 250
```

Keep the comparison and its printed Comparison ID with the analyst's sign-off.
After approval and authorization to write to the intended registry, pass the ID
from that review:

```sh
uv run champion-pick --k 250 --register fraud-candidate --approve-comparison APPROVED_ID
```

The command checks the tracking store, ordered ranking, scores, validation
provenance and two resolved artifact identities against the approved ID before
writing to the registry. If an eligible run arrives, the comparison changes,
or the ID predates this format, print a new comparison and obtain approval for
that result. A size measurement can be added or corrected without changing the
ID. The sign-off records the analyst's approval.

For each of the top two runs, the selector requires one model named `model`
with an `MLmodel` manifest, in either the MLflow 3 logged-model layout or the
legacy run-artifact layout. A run with both layouts or multiple logged models
requires investigation before registration. Each registry version records
`source_run_id`, the logical `artifact` (`runs:/<run>/model`), the
`resolved_artifact` location, `k` and its metrics. Reuse requires the same run
and the verified registry source and download location.

The best two ranked runs whose model is within 50 MB take `champion` and
`challenger` ([D15-03](decision-log.md#d15-03--register-the-best-two-ranked-models-within-50-mb)).
A run known to be larger stays in the table and is passed over. The comparison
shows the validation rank and identifies the elected champion separately. Any displaced
version keeps its registry entry. A new champion records the prior version in
`previous_champion_version`.

## Move the alias and roll back

```python
from mlops_fraud_prediction_ca1.modeling import champion

# Use an MlflowClient configured for the target registry.
champion.move_champion(client, "fraud-candidate", "<version>", "reason")
```

Before moving, record both alias targets and verify the numeric versions are
READY and resolve to their intended model sources. The move records
`previous_champion_version` and `champion_change_reason` on the new champion
and gives the old champion the `challenger` alias. Promoting the current
challenger swaps the aliases. Promoting a third version displaces the existing
challenger, whose version remains registered. To roll back the champion, read
its `previous_champion_version` tag and pass that version and a rollback
reason to `move_champion`. The version you roll back from becomes the challenger. To restore an earlier
challenger as well, record its version before the move and reassign its alias
explicitly after rollback.

Serialize registry operations. The command writes `challenger` first and
`champion` last. A failed write can leave an intermediate alias pair. Retry
the same authorized registration with its approved ID or repeat the same move
with its destination and reason. Read both aliases after a failed write. After
each successful move, verify both alias targets and their source bindings, plus
the new champion's previous-version tag and change reason.
If a registration retry reports a changed comparison, pause for review of the
new comparison and inspect the current alias pair before another move.

## Rehearse the approved pair in a local registry

Use an empty private directory for the SQLite tracking and registry database
and a separate local artifact folder inside it. Set both the tracking and
registry URIs to that database before creating any runs or versions. Keep the
folders available in place while versions reference their file URIs.

1. Obtain the two retained model directories from an authorized reader of
   `laneA-live`, experiment 2. Match both original run IDs and logged-model
   URIs to the [approved comparison](evidence/15-champion-pick-k250.md).
   Require the `MLmodel` manifest and the complete artifact inventory. Verify
   the export against the reader's SHA-256 inventory of relative paths and
   bytes. The Comparison ID binds the ranking and artifact references.
2. In the local tracking store, create a distinct local run for each package
   and copy its files byte-for-byte with `MlflowClient.log_artifacts` under
   `model`. Keep the original run ID, original logged-model URI, Comparison
   ID and source inventory digest in local run and version tags. Use the new
   local run ID in the registry version's `run_id` and the corresponding local
   artifact directory as its source. The copied manifest retains its original
   identity.
3. Register the two packages under local `fraud-candidate`. Verify that each
   version is `READY`, its download URI resolves to the intended local
   artifact directory, the local file inventory and SHA-256 values match the
   export, and `mlflow.sklearn.load_model("models:/fraud-candidate/<version>")`
   loads the original package. Use the approved source revision and locked
   dependencies when loading. Then set `champion` to histogram gradient
   boosting and `challenger` to Extra Trees.
4. Record the starting alias pair. Call `move_champion` as above with the
   verified Extra Trees version. Read both aliases through
   `get_model_version_by_alias`. Check that they swapped and that the new
   champion's `previous_champion_version` matches the starting champion.
   Pass that tag to the same entry point to restore the original champion.
   Verify both aliases and the restored champion's new
   `previous_champion_version` tag, which must identify Extra Trees.

If the authorized export is unavailable, stop before registration and record
which source could not be read. The [packaged-pipeline replay](feature-pipeline.md#verify-a-real-local-fit-and-reload)
uses a separate model name and a fresh fit. See
[D15-05](decision-log.md#d15-05--local-rehearsal-requires-the-original-packages)
for the scope and access decision.

## Team registry record

The Product Owner requested setting the alias and exercising rollback.

The source was the `laneA-live` rehearsal experiment (ID `2`) on the team MLflow
server. Its three eligible #14 runs used commit `77837c6`, seed 0, and the
same validation window at K = 250 orders per day (D5-01). The separate
`fraud-prediction` experiment had one eligible run at this K. The three
exploratory runs with customer columns were excluded.

| Rank | Model | Validation run ID | Fraud caught at K | Average precision | `fraud-candidate` version | Final alias |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | HistGradientBoostingClassifier | `9c3a59771cf8499d92972f5c7873e280` | 2893 | 0.3716 | 1 | `champion` |
| 2 | RandomForestClassifier | `9a40f8f5e35a48ddb39a97f9f052dcad` | 2811 | 0.3495 | 2 | `challenger` |
| 3 | ExtraTreesClassifier | `8af9db9f95e543cfbfebdef82545322c` | 2695 | 0.3434 | — | — |

The first-ranked run caught 82 more fraud cases than the second at the same
daily review capacity. The live rollback check moved `champion` from version 1
to version 2 and restored it to version 1. Both aliases resolved to the expected
ready versions and source runs after each move. The destination version recorded
the previous champion version on each move.

See the [acting-analyst sign-off](model-review.md#4-criterion-3-acting-analyst-sign-off).
Historical version 2 (random forest, `9a40f8f5e35a48ddb39a97f9f052dcad`) is
`187,236,750` bytes in the harness (`> 50 MB`), so it no longer qualifies as
challenger under D15-03. The historical sign-off applies to the recorded pair.
[PR #165](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/pull/165)
is merged, and the live read-only `uv run champion-pick --k 250` rerun against
`laneA-live` (experiment ID `2`) was completed on `2026-11-26` (see
[15-champion-pick-k250.md](evidence/15-champion-pick-k250.md), Comparison ID
`81dbb7f314e29c815c09a468c85f32a8f3079a452f6d9aa5f75614f7c85eb965`):

- Rank 1 (`HistGradientBoostingClassifier`, `9c3a59771cf8499d92972f5c7873e280`):
  `1,032,734` bytes (harness) / `1,032,894` bytes (artifact) — under 50,000,000
  bytes, elected `champion`.
- Rank 2 (`RandomForestClassifier`, `9a40f8f5e35a48ddb39a97f9f052dcad`):
  `187,236,750` bytes (harness, `> 50 MB`) — passed over under D15-03.
- Rank 3 (`ExtraTreesClassifier`, `8af9db9f95e543cfbfebdef82545322c`):
  `23,109,033` bytes (harness) / `23,109,193` bytes (artifact) — under
  50,000,000 bytes, elected `challenger` under D15-03.

Under [D15-03](decision-log.md#d15-03--register-the-best-two-ranked-models-within-50-mb),
the two elected candidates (`champion` rank 1 and `challenger` rank 3) are both
strictly under 50,000,000 bytes; by raw validation rank, the top two do not both
satisfy `< 50 MB`.

### Verified retained-trial rollback

On 28 November 2026, the retained trial rehearsed rollback on the historical
HistGB and Random Forest pair.
[D15-06](decision-log.md#d15-06--retained-trial-pair-and-rollback-scope) records
the scope of SpiralSky's approval. The state transitions below summarize
SpiralSky's rollback guide at commit `1a0f1fc`.

| Readback | `champion` | `challenger` | `previous_champion_version` on champion |
| --- | --- | --- | --- |
| Baseline | v1 | v2 | 2 |
| After promoting challenger | v2 | v1 | 1 |
| After restoring champion | v1 | v2 | 2 |

Both numeric versions read back READY with stable source bindings throughout
the drill. The promotion and restore recorded their respective change
reasons. This drill covers the historical pair in the retained trial.

### Team registry readback on 29 November 2026

The [dated readback](evidence/15-registry-status-2026-11-29.md) records READY
Extra Trees v4 from the approved Sprint 2 run and shows `champion` v5 and
`challenger` v6 on the team registry. Under
[D15-07](decision-log.md#d15-07--retain-v5-and-v6-and-record-extra-trees-v4),
SpiralSky directed that v5 and v6 retain their aliases and that v4 stay
unaliased. The generic registration command above writes both aliases. Any
future use against the team registry requires a new authorized operation.

The historical rollback drill and the Sprint 3 v5/v6 drill in
[D22-03](decision-log.md#d22-03--the-orders-country-and-training-only-recency-weighting)
cover their respective pairs. Evidence of rollback between the D15-03 elected HistGB and
Extra Trees versions remains outstanding.
