# Decision log

This log records the feature-timing assumptions and handling for PBI #4, the temporal policy for PBI #6,
the daily review capacity K for PBI #5 (D5-01), where the MLflow server keeps its data (D8-01),
and the champion registry workflow for PBI #15 (D15-01).
No Operations confirmation has been received, so every timing status in D4-01 to D4-05 remains
unconfirmed. K is a product owner assumption, set on 23 November 2026. Feature-timing decisions were
recorded on 15 November 2026, temporal windows on 16 November and the MLflow server's storage
on 18 November. Owner identifies the accountable engineer.

Sources: [live #4](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/4),
[#14](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/14), and
[#30](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/30), checked
15 November 2026; the supplied field definitions; notebook section 7's executed extract
checks. None supplies field timing or
measured label maturity; the issue criteria permit explicit assumptions
and the unconfirmed/#14 fallback.

## Where each required decision is

The topics #30 asks the log to cover, and the entries that record them.

| Topic | Entries |
| --- | --- |
| Review capacity K and how it is grouped | D5-01 |
| Rule threshold X | D18-04 |
| Feature timing | D4-01, D4-02, D4-03 |
| Label delay | D4-04 |
| The supplied label definition, apart from review completeness | D4-05 |
| Model-review meeting slot | D30-01 |
| Leakage | D4-01 to D4-04, D6-01 |
| Split | D6-01 |
| Metric | D5-01 |
| Loyal definition | D18-01 |
| Database schema | D10-01 |
| AWS design | D8-01 for the MLflow server; the RDS instance's settings are in the [runbook](runbook.md), "RDS database" |
| Champion selection, v2 features, and registry moves | D15-01 to D15-07, D22-01, D22-03, D22-04 |
| Per-batch retraining, deployment settings, and stage budget | D25-01, D25-02, D26-01, D27-01, D27-02, D27-03, D27-04, D27-05, D27-06, D27-07 |
| Final test-window evaluation | D23-01, D23-02 |

## Handover check

Each engineer explains every entry without looking at the log: its reason, and where its setting or code lives. An entry they can't explain is retested, and the retest is recorded here. Due 29 Nov 2026.

| Engineer | Checked on | Entries not explained | Retest |
| --- | --- | --- | --- |
| Glowing6635 | Pending | | |
| SpiralSky | Pending | | |

## D4-01 — Scoring boundary and order inputs

- Settled: 2026-11-15. Owner: SpiralSky. Affected PBIs: #4, #6, #12, #14, #30.
- Decision/source: **engineering assumptions**, based on #4's pre-shipping
  objective and the supplied field definitions: score at order placement, before shipping;
  `collect_type`, `payment_method`, `order_value`, and `num_items_ordered` are
  the original placement-time values, available then. In particular, assume
  `order_value` has not been overwritten by payment/refund adjustments. These
  statements are not Operations confirmation. The inventory stays unconfirmed.
- Reason: a stated, reviewable boundary is needed for an initial candidate;
  stored historical values alone cannot prove it. Confirm original versions
  and availability with Operations before treating these assumptions as facts.
- Consumer setting: `leakage.ORDER_FEATURE_COLUMNS` and
  `select_feature_inputs(frame, source="orders")` select just those four.
  Keep `order_date` separately as temporal context for splits/history and later
  date derivations; it is not a direct input from this selector.
  Keys (`country_code`, `customer_id`, `order_id`), `refund_value`, `is_fraud`,
  and unknown columns are excluded, even if present in the wrong source.
  The selector still excludes `country_code`; since D22-03 the harness adds the
  order's country itself for a run that asks for it.
  `refund_value` is evaluation-only, because a later refund is not established
  pre-shipping information. `is_fraud` is target-only for the current order.
- Code: `src/mlops_fraud_prediction_ca1/leakage.py`; audit inventory remains
  evidence, distinct from the executable column-selection policy. Selection
  does not clean rows, encode features or enforce a training pipeline.

## D4-02 — Individual customer timing gaps and snapshot scope

- Settled: 2026-11-15. Owner: SpiralSky. Affected PBIs: #4, #12, #14, #30.
- Decision: every customer field's historical availability remains
  **unconfirmed**. No supplied dated evidence establishes its historical
  availability. The snapshot anchor and which order the row describes are
  **unknown**, for both initial and later observed orders.
- Per-field evidence and required follow-up:
  - `country_code`: The supplied field definitions describe country identity; normalized linkage checks
    support historical matching only. Placement-time customer record/version
    remains unconfirmed. Link/group only, never a feature. Separately, the order's own
    `country_code` is a model input where D22-03 adds it.
  - `customer_id`: The supplied field definitions describe customer identity; composite-key/label-bridge
    checks support historical identity only. The scoring-time order-to-customer
    mapping is unconfirmed. Link/group only, never a feature.
  - `mobile_verified`: The supplied field definitions describe verification state; no historical verification
    timestamp/version establishes the state at placement. Unconfirmed; #14 group.
  - `num_orders_last_50days`: The supplied field definitions describe an order count; window endpoint,
    event inclusion, and snapshot/order scope are unknown for every order,
    including later orders. Unconfirmed; #14 group.
  - `num_cancelled_orders_last_50days`: The supplied field definitions describe cancellations; cancellation
    event availability, window endpoint, and snapshot/order scope are unknown,
    including for later orders. Unconfirmed; #14 group.
  - `num_refund_orders_last_50days`: The supplied field definitions describe refund-request counts;
    request-event availability, window endpoint, and snapshot/order scope are
    unknown, including for later orders. Unconfirmed; #14 group.
  - `total_payment_last_50days`: The supplied field definitions describe total payments; payment-event
    availability, window endpoint, and snapshot/order scope are unknown,
    including for later orders. Unconfirmed; #14 group.
  - `num_associated_customers`: The supplied field definitions describe associations; no historical edge
    creation/version evidence dates the recorded count. Unconfirmed; #14 group.
  - `first_order_datetime`: The supplied field definitions describe the first-order event. The date-order
    test in section 7.2 is limited evidence for this column alone: 105 orders
    precede that calendar day, 14,274 are same-day with unknown intraday order,
    934,722 are later, and 788 are unevaluable (949,889 safe unique orders,
    949,101 evaluable). Even a consistent date does not establish when the
    stored value became available. Unconfirmed; #14 group and D4-03 flags.
- Reason/evidence: 154,284 of 622,097 safely linked observed customers have
  multiple orders, accounting for 482,059 orders. There are 319,952 orders after
  their customer's earliest observed day and 6,020 earliest-day ties. Earliest
  observed order and batch arrival order do not anchor a snapshot. No field's
  consistency can confirm another field. Obtain field-specific historical
  versions/window endpoints; do not reconstruct the four 50-day fields from an
  extract with unknown history completeness or anchor.
- #14 handover: each engineer compares models with and without **all seven**
  non-key columns above as one group on the shared downstream split. Label
  with-column results exploratory and report their cost/effect; none of these
  columns enters a champion while unconfirmed. Keys stay outside that group.
  Actual experiments and candidate logging belong to #14, not this audit.
- Code: `CUSTOMER_FEATURE_COLUMNS` and `select_feature_inputs` default to no
  customer inputs; `source="customers", exploratory=True` explicitly selects
  the seven fields present. New columns remain withheld. Consumers must apply
  D4-03 row handling before exploratory use; column selection does not do it.

## D4-03 — Exceptions and customer linkage

- Settled: 2026-11-15. Owner: SpiralSky. Affected PBIs: #4, #6, #12, #14, #30.
- Decision/source: retain orders, flag the 105 inconsistent and 788 unevaluable
  customer-date rows, and withhold their customer values pending resolution.
  Preserve the 14,274 same-day uncertainty flags; they cannot establish an
  intraday ordering. All seven fields are already withheld from champion inputs
  on all rows under D4-02. In the exploratory branch, affected customer values
  must be missing/withheld; downstream missing-value handling must fit on the
  training partition. Never silently repair dates or drop an entire order
  because this date test fails. Missingness is not proof of leakage.
- Reason: the test identifies limited consistency evidence, not source truth.
  `customer_timing_audit` exposes per-order `date_evidence` and retains safe
  unique orders. Its normalized order → label → customer bridge is valid for
  historical analysis only. Labels containing customer IDs do not establish
  the mapping needed to score a new, unlabelled order. Operations must supply
  that mapping before customer-based scoring can rely on it.
- Code: `customer_timing_audit`, `relationships.link_orders_customers`, and
  notebook section 7.2. Later preparation owns row enforcement and audit output;
  this unit does not implement a training or scoring harness.

## D4-04 — Provisional label delay and strict historical eligibility

- Settled: 2026-11-15. Owner: SpiralSky. Affected PBIs: #4, #6, #12, #14, #30.
- Decision/source: **30 calendar days**, an explicit provisional engineering
  assumption for label maturity. No Operations delay or subsequent answer was
  supplied during completion. This is a round one-month planning margin,
  chosen to make the missing maturity assumption explicit and testable; it is
  not estimated from these files, a measured percentile, or a guarantee that
  reviews finish within 30 days. Operations evidence must replace it when
  available. No owner/Operations endorsement is implied.
- Reason: #4 permits a recorded assumption; silently using immediate labels or
  leaving a label-based caller to take the no-label branch hides leakage risk.
  Keep label-derived features out of the current four-column input policy.
  Later consumers experimenting under this assumption must disclose it and
  explicitly pass `ASSUMED_LABEL_DELAY_DAYS`; it is not an automatic default.
- Strict contract: no-label history requires `prior order_date < current
  order_date`. Label history requires `prior order_date + 30 days < current
  order_date` under this assumption, plus an actually available valid prior
  label. Equality, same-day/future orders, and missing/invalid prior dates are
  ineligible. A different supported delay must be explicitly recorded/passed.
  Use `historical_order_mask(..., label_delay_days=ASSUMED_LABEL_DELAY_DAYS)`.
  The delay argument is required; pass zero explicitly for unlabelled history.
  Existing explicit-delay calls retain the same strict boundary.
- Code: `ASSUMED_LABEL_DELAY_DAYS` and `historical_order_mask` in `leakage.py`.
  The mask checks temporal eligibility only: the consumer separately validates
  labels, matches customers, establishes as-of availability and any window
  endpoints. Passing 30 days does not prove an absent or unreviewed label exists.

## D4-05 — Supplied target definition versus review completeness

- Settled: 2026-11-15. Owner: SpiralSky. Affected PBIs: #4, #6, #14, #30.
- Source/decision: The supplied field definitions explicitly define `is_fraud=1` as fraud and `is_fraud=0`
  as **not fraud**. Preserve that supplied definition. Do not reinterpret every
  zero as missing or unreviewed.
- Separate uncertainty/reason: fraud-review coverage, subsequent reversals,
  finalization timestamps and the completeness of reviews are unknown. The
  binary definition alone cannot establish those properties or validate D4-04's
  delay. Keep this gap separate from target meaning and seek Operations evidence.
- Code/evidence: the supplied field definitions, `availability_inventory` target role and notebook
  section 7.3. No target relabelling or source-file changes are introduced.

## Reopening and downstream ownership

Reopen the relevant entry on new timing evidence or changed input schema/data;
record the actual evidence date, owner, reason and changed code/configuration.
#6/#12 own later preparation/split integration; #14 owns the grouped model
comparison and champion enforcement. Operations timing and label evidence may
replace assumptions when field-specific evidence becomes available.
Other #30 decisions and its engineer handover remain pending.

## D5-01: The top-K measure uses K = 250 orders a day

- Settled: 2026-11-23, as a product owner assumption. Owner: Glowing6635. Affected PBIs: #5, #13, #14, #15, #30.
- Decision: K, the daily review capacity, is 250 orders a day, one total for all countries, so the evaluator selects the top 250 orders of each order date and also reports 2K = 500. It is a product owner assumption, since Trust & Safety has given no capacity yet. The #13 harness and every #14 candidate use it, and each #14 candidate run records where K comes from in its `k_status` tag.
- Reason: 250 is about 5% of daily orders, roughly two or three analysts' work. 50, the earlier example, is about 1% of the roughly 4,800 validation orders a day and about 8% of their roughly 620 fraud, which is too few for a 13% fraud rate. At 50, a good model would catch close to the most it can each day, so fraud caught would hardly separate candidates and average precision, the tie-breaker, would decide instead. At 250 and 500, every validation day has more fraud than K (at least 546), so the most catchable is always the full K. One total, not a K per country, follows #5's default selection group of one order date; no country has a capacity of its own, and a single K applied to every country wouldn't work, since Thailand has only about 19 fraud a day, so any K above 19 could never be filled with fraud there.
- Set before any model result was seen, from the training and validation windows' daily order and fraud counts only. The team MLflow server's run list for the experiment `fraud-prediction` (checked on 25 November 2026) shows that before 23 November it holds only the 17 November server tests. The first model runs are the #14 boosted-trees runs, all tagged `git_commit` 83d2fea: the parent run, "HistGradientBoostingClassifier: customer columns compared" (`7d57012eafcc4f278070bd4368eba4a4`), started on 23 November 2026 at 15:06 (UTC+8), and its two child runs at 15:09 and 15:15. Commit fa0a687 (22 November, 20:51) already used K = 250 provisionally, but no model run reached the server that day.
- If Trust & Safety gives a capacity that differs, the candidates are re-run at the new K and the change is logged here, as #5 says.

## D6-01 — Frozen retrospective windows and protected exposure

- Recorded: 2026-11-16. Accountable engineer: SpiralSky. Affected PBIs:
  #6, #13, #14, #21, #23, #25, #30.
- Decision: freeze half-open windows in `config/time_split.toml`: train
  [2022-11-12, 2023-03-27), validation [2023-03-27, 2023-04-17), test
  [2023-04-17, 2023-05-11). Incoming batches never move these dates.
- Reason: validation and test follow the descriptive March elevation; training
  retains 70,653 orders on/after 13 March. This is a retrospective evaluation
  choice, not a statistically established change point. The 2,341 orders on
  11 May are excluded conservatively; low volume does not prove a partial day.
  Counts, country mix and target denominators appear in the
  [frozen-window evidence](time-split.md#frozen-windows-and-country-mix).
- Enforcement: `split_orders` shares one policy with CSV reads and parameterized
  SQL predicates. Related labels/customers are scoped by allowed composite keys.
  `test_locked=true` withholds the test interval from ordinary analysis. Train
  and validation membership remains fixed after an analysis unlock.
- Final-evaluation access additionally requires
  `final_evaluation_enabled=true`, default false, after model, threshold and
  preprocessing freeze. Both selection and SQL-predicate access log the test
  interval and ordinary lock state. The setting does not unlock ordinary reads.
  Caller-owned run logs must retain access and final results. Release training
  is outside the current API.
- Provenance: loader audits record purpose, both access settings, resolved ISO
  cutoffs and aggregate membership counts. Consumers retain their code and
  configuration revisions with this metadata in their run log.
- Interpretation: preserve the supplied zero = not fraud definition; unmatched labels remain
  unknown. D4-04's provisional 30 days applies to historical label-derived
  features, not proof of historical target availability or a required gap.
  As-of evaluation requires actual label timestamps and a separate decision.
- Limitations: freeze and implementation were committed on 16 November, after
  the 12 November target. External first-training chronology is unverified.
  Earlier full-extract EDA means this is not an untouched holdout. SQLite
  semantic tests do not establish live RDS or downstream consumer enforcement.
  No model or final scoring was run for this implementation.
- Code and checks: `splitting.py`, `data.py`, `test_splitting.py`,
  `test_guarded_data.py`, `test_data.py` and `test_eda_integration.py` under
  `src/mlops_fraud_prediction_ca1/`. Consumer contract:
  [fixed temporal reads](time-split.md).

Date or interpretation changes require a new decision before subsequent
training. Preserve existing final-evaluation artifacts when policy changes.

## D8-01: The MLflow server keeps its data in RDS and S3

- Settled: 2026-11-18. Owner: Glowing6635. Affected PBIs: #7, #8, #9, #11.
- Decision: runs, models and logins live in RDS, and artifacts in S3 through the server. The server runs one pinned image from ECR, reads its secrets from Parameter Store, and reaches S3 through `LabInstanceProfile`, which attaches `LabRole`.
- Reason: the sandbox replaces the server's instance on every redeploy and at the start of a new session, so anything stored on it is lost.
- Source: the #8 research conversation, https://claude.ai/share/02998146-af10-472d-a21f-05e215dc7623.
- Details, the limits found and where we didn't follow the advice: [MLflow server design](mlflow-design.md).

## D15-01 — Approved comparison and exact registry sources

- Recorded 2026-11-25 for [PBI #15](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/15).
  Accountable engineer: SpiralSky.
- Decision: record the Comparison ID with the analyst's sign-off and require
  it for registration. It binds the tracking store, ranking and scores, and
  the resolved top two sources. Recheck it before any registry writes. A
  logged model uses its exact artifact location. A legacy run uses its run
  artifact location. Reuse a ready version only when the run, source reference
  and download URI match the elected artifact.
- Rationale and alternatives: repeating an unbound search can register late
  runs that were absent at the review. Saving a roster of run IDs alone
  preserves membership but can miss changes in scores or model identity.
  The ID checks the comparison without a separate snapshot file. The sign-off
  still documents who approved it. A run ID or a version tag alone cannot
  distinguish two versions of different artifacts from the same run.
- Alias recovery: write challenger first and champion last so an interrupted
  operation can be retried using the same arguments. Attempt to restore the
  challenger on a reported error when the visible state still matches the
  first write. MLflow provides separate alias operations. Operators serialize
  writes and verify both aliases after retry.
- Scope and open verification: the historical Lane A comparison and acting-analyst
  sign-off stand. The installed CLI and local SQLite checks support offline
  verification. The team registry operator needs to verify the exact historical
  artifact and run the approved source, alias, retry and rollback checks on a
  socket-capable host. SpiralSky owns #15 integration, which depends on #165.

## D15-02 — Rank for review and qualify retraining separately

- Settled 2026-11-25. Decision owner: SpiralSky (Product Owner).
  Affected PBIs: #15 and #25.
- Decision: #15 ranks every otherwise eligible validation candidate by #5
  fraud caught at K, then average precision, then ascending run ID for exact
  ties. Keep #14 exploratory runs out. Annotate measured sizes above 50 MB
  and report unavailable measurements as unknown. The Comparison ID binds the
  reviewed scores, cohort and elected sources. Size measurements are
  informational and may be updated without a new approval.
- Rationale and alternative: applying the #25 cap to #15 would omit an
  otherwise eligible winner or challenger and change the validation record.
  The two decisions answer different questions: which models caught most
  fraud, and which models the pipeline can afford to retrain within its budget.
- Impact: #25 still needs a measured roster within its 50 MB and #27 fit-time
  limits. Baseline logistic regression and qualifying boosted-tree or light
  candidates can enter that roster once measured. Oversized random-forest
  artifacts stay out unless reduced and remeasured within the limits. The
  saved-copy measurement from the harness or another fit does not measure the
  exact registry artifact. SpiralSky owns the #25 roster and its measured
  evidence, including confirmation of the cap's implementation boundary for
  #25. The #15 display uses 50,000,000 bytes for its MB note.
- Validation evidence: AP is undefined for fraud-free cohorts, as in #5.
  The current #13 harness records inputs, cutoffs, policy version and totals.
  Accept wholly legacy comparisons with matching recorded evidence and an
  explicit scored-row identity limitation. Reject malformed, mixed or
  conflicting row fingerprints. Accept matching fingerprints when present.
  Requiring them for every run now would reject the live producer's output.
  Backfilling them from equal counts would invent provenance. SpiralSky and
  the #13 owner (Glowing6635) still need to agree on the producer's fingerprint
  contract before requiring it for fresh exact-cohort evidence.
- The historical Lane A selection, exact run references, analyst sign-off
  and rollback remain the record of that review. The runbook describes new
  comparisons and the [operator checks](champion.md#pick-at-the-model-review).

## D15-03 — Register the best two ranked models within 50 MB

- Recorded 2026-11-25 for [PBI #15](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/15)
  after teammate review of PR #161. Accountable engineer: SpiralSky.
  SpiralSky approved its application to the D15-04 comparison on 2026-11-27.
- Decision: keep D15-02's ranking of every eligible validation candidate, with
  size notes. The team registry gets the best two ranked candidates whose
  model size is not known to exceed 50,000,000 bytes (exact artifact size when
  the inventory gives it, otherwise the harness's saved-copy size). Larger
  candidates stay in the table with their note and are passed over
  for registration. An unmeasured size shows as unknown and does not block it. The Comparison ID binds the registered run IDs as well as
  the ranking.
- Rationale: the registry holds what the team can actually retrain and serve
  under #25 and #27. A 187 MB forest as challenger (v2) fails that, yet
  dropping it from the ranking would hide the validation result that D15-02
  keeps visible.
- Alternatives: (1) exclude oversized models from the ranking: rejected by
  D15-02. (2) Register the unfiltered top two and note the size: this was
  the state teammate review rejected. (3) Reduce and remeasure the forest:
  possible later, and it would re-enter by rank once measured.
- Effect on the team registry: the recorded `fraud-candidate` v2 (random
  forest, `187,236,750` bytes in the harness) is not within the limit. Under
  this rule the pair is the boosted-trees run (`9c3a59771cf8499d92972f5c7873e280`,
  `1,032,894` bytes) and the next-ranked within-limit run (`ExtraTreesClassifier`,
  `8af9db9f95e543cfbfebdef82545322c`, `23,109,193` bytes), confirmed by the
  `2026-11-26` live `uv run champion-pick --k 250` rerun (`laneA-live`,
  experiment ID `2`, Comparison ID
  `81dbb7f314e29c815c09a468c85f32a8f3079a452f6d9aa5f75614f7c85eb965`; see
  [15-champion-pick-k250.md](evidence/15-champion-pick-k250.md)). Both elected
  candidates are strictly `< 50,000,000` bytes, while the raw top two by
  validation rank are not. Registering the elected pair needs a live registry
  operation with analyst approval, which this read-only rerun did not perform.
  The review recommends registering the elected pair. See
  [D15-04](#d15-04--read-only-champion-rerun-and-pending-registration) for the
  rerun evidence and [D15-05](#d15-05--local-rehearsal-requires-the-original-packages)
  for the subsequent sign-off and open registration checks.

## D15-04 — Read-only champion rerun and pending registration

- Recorded: 2026-11-26 (updated after live rerun). Accountable engineer: SpiralSky. Affected PBI: #15.
- Decision: executed `uv run champion-pick --k 250` read-only against team
  MLflow (`laneA-live`, experiment ID `2`; AWS/MLflow spend: `$0`). Recorded full
  output in [15-champion-pick-k250.md](evidence/15-champion-pick-k250.md)
  (Comparison ID `81dbb7f314e29c815c09a468c85f32a8f3079a452f6d9aa5f75614f7c85eb965`):
  - Rank 1 (`HistGradientBoostingClassifier`, `9c3a59771cf8499d92972f5c7873e280`):
    `1,032,734` bytes (harness) / `1,032,894` bytes (artifact) — `< 50,000,000` bytes.
  - Rank 2 (`RandomForestClassifier`, `9a40f8f5e35a48ddb39a97f9f052dcad`):
    `187,236,750` bytes (harness, `> 50 MB`) — passed over under D15-03.
  - Rank 3 (`ExtraTreesClassifier`, `8af9db9f95e543cfbfebdef82545322c`):
    `23,109,033` bytes (harness) / `23,109,193` bytes (artifact) — `< 50,000,000` bytes (elected `challenger`).
- Rationale: live MLflow read access confirmed exact artifact and harness sizes
  without fabricating values or mutating the registry.
- Alternatives not taken: mutating the live registry without analyst approval
  for the new Comparison ID; fabricating or training an unapproved offline
  substitute.
- Impact: the elected pair (rank 1 champion and rank 3 challenger) are both
  under 50,000,000 bytes. The raw top two include the 187 MB random forest.
- Settled in the 26 November PR #171 review: Glowing6635 recommended proceeding
  with the elected pair under D15-03. A lighter random forest rerun was the
  alternative and would require a new preview before registration.
- Status at the time of the rerun: approval and the registry change were
  pending. See [D15-05](#d15-05--local-rehearsal-requires-the-original-packages)
  for the subsequent approval and remaining access gate.

## D15-05 — Local rehearsal requires the original packages

- Recorded: 2026-11-28. Accountable engineer: SpiralSky. Affected PBIs: #15, #18.
- Settled: on 2026-11-27, SpiralSky, acting as the Trust & Safety analyst,
  approved [comparison `81dbb7f3`](evidence/15-champion-pick-k250.md):
  histogram gradient boosting (`9c3a5977`) as champion and Extra Trees
  (`8af9db9f`) as challenger. Both are within the D15-03 size limit. In the
  12:42 UTC PR #171 review on 28 November, Glowing6635 reiterated the
  recommendation to register Extra Trees because the 187 MB Random Forest
  exceeds that limit.
- Trial scope: at 03:58 UTC on 28 November, SpiralSky directed that the
  shared trial retain its historical HistGB v1 and Random Forest v2 aliases and
  rollback tags 2/1. The trial permitted one attempt before 04:15 UTC to
  register Extra Trees without moving aliases. The 27 November sign-off
  governs the elected challenger. Glowing6635 recommended Extra Trees for the
  team registry. The trial retention direction came from SpiralSky.
- Rationale and alternatives: SQLite provides a local rehearsal method for
  registration and rollback using byte-for-byte copies of the original
  packages. Record the original run and model IDs alongside the local run IDs
  and verify the file digests. Team registry approval and evidence apply to
  the team MLflow service. A refit produces a different artifact even if its
  aggregate validation metrics match. A smaller Random Forest could qualify
  after measurement, a new comparison and analyst sign-off.
- Open: the team MLflow custodian controls access to the original packages or
  an authorized export with source lineage and digests. The 28 November
  search did not find the packages in retained local stores, and the attempted
  team route stopped before login at transport and protected configuration.
  SpiralSky owns coordinating the authorized team registry operation and its
  proof. The operator and usable authenticated route remain unverified.
- Status on 28 November: READY registration of Extra Trees and team alias
  and rollback verification for the elected pair were outstanding. See
  [D15-07](#d15-07--retain-v5-and-v6-and-record-extra-trees-v4) for the
  subsequent registry readback. For an authorized write, recheck the
  Comparison ID and capture both aliases before and after,
  the READY versions and their sources, `previous_champion_version` and
  rollback instructions. The [local alias procedure](champion.md#rehearse-the-approved-pair-in-a-local-registry)
  can exercise rollback once the originals are available.
  [D18-08](#d18-08--verify-the-registered-score-pairs-before-finalizing-18)
  records the separate #18 champion parity check.

## D15-06 — Retained-trial pair and rollback scope

- Settled: 2026-11-28 at 03:58 UTC by SpiralSky (Product Owner) for the
  retained trial. Keep the historical HistGB v1 as `champion` and Random
  Forest v2 as `challenger` for that trial. The D15-03 election still
  selects HistGB and Extra Trees.
- The [retained-trial rollback](champion.md#verified-retained-trial-rollback)
  records the v1/v2 swaps, restored aliases and previous-version tags. The
  drill applies to the historical pair.

## D15-07 — Retain v5 and v6 and record Extra Trees v4

- Settled: 2026-11-29 by SpiralSky (Product Owner). Keep the team registry's
  `champion` on v5 and `challenger` on v6. Record the approved Sprint 2 Extra
  Trees run `8af9db9f95e543cfbfebdef82545322c` as READY `fraud-candidate` v4,
  without an alias. This decision authorizes no registry changes.
- Rationale: the [readback](evidence/15-registry-status-2026-11-29.md) establishes
  the Extra Trees version and the current aliases. The approved Sprint 2
  selection and the team's current alias pair are separate records.
- Scope: the comparison table and reasons are complete. The elected pair's
  exact registry artifact mapping and alias and rollback evidence remain
  open, as does original early-Sprint-2 review timing. The Sprint 3 #23
  assessment used the separately pinned v7.

## D25-01: Evaluation-mode retraining uses the protected reader and frozen validation

- Recorded: 2026-11-24. Affected PBI: #25.
- Decision: use the #20 reader and #6 train predicate for the shared RDS snapshot. Count exclusions in the database and score all candidates and the current champion on the same frozen validation input. No window changed. Release mode follows #23.
- Reason: this lets retraining run independently of the #24 rehearsal tooling and keeps the frozen test rows out of the training process.

## D25-02: Released batches use the finished final-test record

- Recorded: 2026-11-29. Affected PBI: #25. Evaluation follows D25-01 and scores
  the digest-pinned #6 validation export against the pinned current champion.
- Decision: Release is explicit and requires both the #6 holdout unlock and a
  finished #23 run for the same test window (D23-01). Keep the one-shot scoring
  switch off. Validate both gates before batch downloads. Use one repeatable-read
  snapshot from the unchanged #6 training start onward, with no upper date bound.
- Keep the supported recipes on `dev`, including combined v2 (D22-04). Compare
  on the same frozen export, log overlap with training and label release scores
  in-sample and ineligible for promotion. The comparison reads the champion's
  fixed registry version and leaves the registry and #23 evidence unchanged.
- No evaluation-window dates or holdout settings changed in this integration.
  The approved-input rehearsal and the D27-01 timing still need venue evidence.

## D27-01: Wall-clock budget for a practice batch

Recorded 2026-11-20 for [the three-minute pipeline (#27)](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/27)
and [per-batch retraining (#25)](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/25).
Use these initial targets when choosing the candidate list and instrumenting the pipeline.

| Stage | Target (seconds) | Work covered |
| --- | ---: | --- |
| Fetch and validate | 25 | Download and validate all three inputs. |
| Clean and load | 30 | Clean the batch, capture starting counts and commit the database writes. |
| Read training data | 15 | Read the eligible rows from RDS once for all candidates, and from D27-06 on, load and score the champion beside the check. |
| Train and log | 85 | Fit the full candidate list, evaluate it as required and finish MLflow logging, including artifact uploads. |
| Report | 15 | Obtain final counts and print the batch summary and filtered MLflow URL. |

The five stages have 170 seconds in total. The remaining 10 seconds cover process
startup, configuration and shutdown within the 180-second command limit. Training
gets the largest allocation because each additional candidate requires a fit and
an upload. The 85 seconds are shared across all candidates.

For each timed rehearsal, print elapsed wall-clock seconds alongside each stage
target and measure the whole command from invocation to exit. Record the input
row counts for all three files with each result so the timing has a batch size.
These allocations are planning assumptions. Verification requires three runs on
the demo machine and network, each starting from a rebuilt rehearsal database.

Committed 2026-11-26 with the stage timing in `uv run run-batch`, which prints each
stage against these targets. The table is unchanged from its first commit, 214d4bf
on 2026-11-20 in `feature/spiralsky/pbi-27-stage-budget`, which c6a8bc9 carried on
2026-11-23. All of these come after #25 started: #25 was in Sprint 2 from
15 November, and its retraining pull request, #162, opened on 24 November, before
this budget reached `dev` on 25 November. So #27's condition that the budget is committed before #25 starts is
not met.

## D10-01: The database's keys follow the data

- Settled: 2026-11-17, when the schema was first written on #10's branch before #20's loading began. It reached `user/totally_glowing` with #146 (`e9d0237`) on 25 November. Owner: Glowing6635. Affected PBIs: #10, #19, #20, #21, #25, #33.
- Decision: four tables, `batches`, `customers`, `orders` and `labels`, each with a `batch_id`. Orders and labels are keyed by `country_code` and `order_id`, and customers by `customer_id` and `batch_id`. Money is `DECIMAL(30, 12)`, and each value cleaning can change keeps its original text in a `raw_` column. Each engineer reads through their own read-only login.
- Reason and source: the [data dictionary](data-dictionary.md), "Keys" and "Cleaned and original values", from the kickoff data analysis's (#3) linkage findings.
- Later changes: #33 added the `review_queue` table on 26 November (056d6e5) and changed no existing table.
- Code: `src/mlops_fraud_prediction_ca1/schema.sql`.

## D30-01: Model reviews meet on Friday afternoons

- Settled: 2026-11-27, set by the product owner (Glowing6635). Owner: Glowing6635 (Richard Go), Scrum Master. Affected PBIs: #15, #22, #30.
- Decision: the model-review meeting is held on Friday afternoons.
- Reason: Friday afternoons sit at the end of the team's weekly work cycle so both engineers have fresh logged runs ready to review and promote before the next week's tasks start.

## D27-02: The parallel training read is checked against a snapshot of the database

- Recorded: 2026-11-29. Owner: Glowing6635. Raised and refined by SpiralSky's review of #189. Affected PBIs: #27.
- Decision: `read_training_snapshot` reads the training rows over parallel connections. A REPEATABLE READ snapshot starts first with `START TRANSACTION WITH CONSISTENT SNAPSHOT`, before any reader starts, and summarises the rows in the training window: their count, their fraud count and a checksum over the order, label, customer, value, item, date, payment and collection columns the training uses. Each reader's own query also returns that checksum for every row it reads. The sum of the returned checksums must equal the snapshot's, together with the row count and the fraud count, or the batch stops with an error and can be run again. The checksum is dropped before the rows reach the training.
- Reason: an equal row count does not show a changed label, value or date, and InnoDB cannot share one read view across connections, so a true snapshot needs a serial read. In one-off timings on 29 Nov, from a laptop outside us-east-1, one connection took 43 to 156 s for the training window and eight took 21 to 35 s, against a budget of 180 s for the whole run (D27-01). Those timings are not recorded elsewhere in this repository. Checking the checksum of the rows each reader actually returned, and not only the database before and after, also catches a reader that sees a value changed for a moment. It needs no second scan, and the first summary runs beside the readers.
- Limit: it is a check, not a lock, and the checksum is a 32-bit hash per row, so a change that leaves the sum equal would not show, which is very unlikely. A table lock held while the readers run would remove that gap, but needs `LOCK TABLES` on the writer logins, which the team has not granted.
- Rejected: reading the rows on one connection in one transaction, which SpiralSky first proposed as the simplest exact fix. It is exact, but it would take the training read back to one connection's speed. A second summary taken after the read, which an earlier version used, was dropped since the returned checksums make it unnecessary.

## D27-03: Local copies of the training rows, the validation rows and the champion, used only when the database and the registry still match them

- Recorded: 2026-11-29. Owner: Glowing6635. Requirements from SpiralSky. Affected PBIs: #27. Status: on its own branch, adopted only if a cold and a warm timed run on the same machine and network show it helps.
- Decision: `run-batch` keeps the rows of its last full read of the training window in `output/training-cache/`, which git ignores, and each row has the checksum the database worked out for it, as in D27-02. On the next run it takes the snapshot summary first. It only uses the copy when the window, the columns and the summary are the same, the file matches the digest saved with it, and the saved rows still add up to the summary. Then no training row is downloaded. If the copy is missing, old, unreadable or damaged, the batch reads the rows again and saves a new copy. `TRAINING_CACHE_DIR` names another folder, or `off` to read every row each time, and the tests always run with it off.
- The same check and copy cover the validation window, which is frozen too under D6-01, in a second file beside the training copy. A new batch whose rows fall in that window changes its summary, so the copy is read again.
- The registered champion model is kept in the same folder. The alias is always read from the server, and the copy is only used when its version, source and run match what the alias points at now and its files match the digest saved with it. A registered version never changes, so the copy can't go stale, and a problem with it just means a normal download. The batch prints whether the champion came from the server or the local copy.
- `uv run warm-cache` fills all of these before a batch and prints where each one came from. A new laptop or an emptied folder then doesn't need a slow first batch. Run it again whenever a batch says it read from the database.
- Reason: the training window is frozen under D6-01, so almost every run reads the same 721,353 rows. On a slow route to us-east-1 that read took 35.6 to 208.6 s against a 15 s budget, and a cold read took 96.5 to 151.9 s in the timed runs on 29 Nov. The summary is one aggregate query, which took 21 to 31 s. Loading the champion took 13 s for 11 requests, since each request to the team server took 0.5 to 1.2 s from this laptop.
- Limit: the copy is checked against the database, not against tampering. Anyone who can write to the folder could change a value and its saved checksum, and the row copies are pickles, which run code when they load, so the folder must stay local and private. A batch whose rows fall inside the training window changes its summary, and D27-07 then adds just those rows to the copy. The copy also can't help the train and log stage, which took 87 to 176.5 s on the slow route.
- Tried and not adopted: more reader connections. Reading the training window took 131.7 s with 8 connections, 147.2 s with 16 and 71.4 s with 32 on the same evening. The numbers are too uneven to rely on, and the instance allows only 61 connections, with 17 already in use, so 32 readers could starve the other engineers' work. The reader count stays at 8.

## D27-04: The candidates are trained and logged at the same time when MLflow is a server

- Recorded: 2026-11-29. Owner: Glowing6635. Affected PBIs: #27. Status: on the training cache branch with D27-03.
- Decision: when MLflow is a server over the network, `retrain` trains and logs the manifest's candidates at the same time, one thread each, and collects their results in manifest order. A local store trains them one after another. MLflow keeps the active run for each thread. A candidate that fails while the others run gets one more try on its own, so a clash over a shared resource doesn't fail the batch. A failure still doesn't stop the other candidates.
- Reason: in the timed runs on 29 Nov each candidate took 27 to 35 s from start to end, and fitting was only 3.5 to 8.0 s of that, since the rest was MLflow calls over a slow route. Running them at the same time brought the stage down from 124 to 132 s to 87 to 100 s.
- Limit: for a server, D27-05 now replaces the `log_model` call these threads made. The cold audit found that two `log_model` calls at once can fail on a local file store, so a local store runs them one after another. The parallel path has only been timed against the team server, where it finished every time in three timed runs. A failed first try can also leave a failed run with the same `etl_run_id`, so the run count for that batch can then be higher than the number of candidates.

## D27-05: A run's files and values are sent to the team server at the same time

- Recorded: 2026-11-30. Owner: Glowing6635. Affected PBIs: #27. Status: on the training cache branch after D27-04.
- Decision: when MLflow is a server over the network, `train` sends a candidate's parameters and tags in one request, uploads every file of the diagnostics and of the saved model at the same time, and sends the metrics and the diagnostics tags in one last request. The model is saved as the run's `model/` folder, so `runs:/<run id>/model` still loads it, but the run has no separate logged model object. A local store logs the way it did before.
- Reason: the trace of a batch on 29 Nov showed 71 requests to the team server, and each took 0.5 to 1.2 s from this laptop. A candidate's run made about 35 of them one after another, and now it makes about 5 rounds. A slower network makes every request cost more, so fewer rounds help more there.
- Limit: one connection uploaded the 1 MB boosted-trees model at about 0.6 Mbit/s, so that one file can still take about 14 s. Batch candidates are not registered, so nothing else needs the logged model object, but the MLflow models page no longer lists them.

## D27-06: The champion is scored while the training window is checked, and the model file is compressed before upload

- Recorded: 2026-11-30. Owner: Glowing6635. Affected PBIs: #27. Status: on the training cache branch after D27-05.
- Decision: when the champion has no history features, `run-batch` loads it and scores it on the validation rows while the training window is still being checked, and `retrain` takes that score instead of scoring again. A champion with history features is still scored once the training rows have arrived. For a server, each `.skops` file in a run's model folder is also rewritten with its entries compressed before the upload, which `skops.io.load` reads the same way. If the rewrite fails, the original file is uploaded.
- Reason: in the warm timed run on 30 Nov the champion took 13.6 s to load and score before any candidate started, while the training check took 21.5 s with nothing else running. skops stores its entries uncompressed, and the registered v7 file of 1,050,407 bytes came to 265,491 bytes. Uploading that one file took 14.3 s on its own.
- Limit: the logged `model_size_bytes` is still the size before compression, so the size limit stays comparable with earlier runs.

## D27-07: A saved copy is topped up with the rows of new batches

- Recorded: 2026-11-30. Owner: Glowing6635. Affected PBIs: #27, #29. Status: on the training cache branch after D27-06.
- Decision: when a saved copy no longer matches the snapshot summary, the read tries to top it up before it reads everything again. It reads the window's rows from batches that the saved rows have none of, adds them, and uses the result only if the combined row count, fraud count and checksum equal the snapshot's. Otherwise it reads the whole window as before. Either way the result is saved as the new copy. A run prints `from the local copy and new rows` when it topped the copy up.
- Reason: a new batch with orders inside the training window changes the database, so the saved copy stops matching and the first run on that batch would read the whole window again. On 30 Nov that read took between 77 and 209 s on the home network, and `warm-cache` took 289.9 s on the phone hotspot when the rehearsal database held rows that the copy lacked. The tutor's batch might do the same, and the run would go over 180 s. With this change, a new batch of 120 orders inside the training window took 112.5 s on the phone hotspot, and the read took 44.8 s.
- Limit: this only helps when new batches were added. A label that arrives later for an order in a batch that is already saved, an edited value or a deleted row gives different totals, so the whole window is read again, which is the safe result. The check is the same sum of 32-bit row checksums as in D27-02, so it has the same small chance of missing a change that leaves the sum equal.

## D26-01 — Apply and verify the deployment settings before rollout

- Settled: 2026-11-24. Owner: SpiralSky. Affected PBI: #26.
- Decision: use a uniquely named EB saved configuration for creation. Check all
  seven #9 settings in the deployed configuration before redeploying and stop
  if any are missing or invalid. Require one artifact setting in the active
  application environment namespace and apply one offline URI check on both
  rollout paths. Require a literal S3 key prefix without raw `?` or `#`.
  The check reports setting names and leaves configuration changes to the
  operator.
- Rationale: the offline EB CLI 3.27.5 resolver uploads a saved configuration
  under its basename and passes `--cfg` verbatim to `CreateEnvironment`. A
  local path therefore selects a different name. A CNAME match alone lets an
  incomplete environment attempt a rollout that the container cannot start.
  [DescribeConfigurationSettings](https://docs.aws.amazon.com/elasticbeanstalk/latest/api/API_DescribeConfigurationSettings.html)
  can include a draft configuration alongside the active one. A URI can end in
  `/artifacts` and still have an invalid bucket name. Validating the bucket
  component against the [S3 general purpose naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html)
  in one place keeps create and redeploy consistent and allows nested key
  prefixes. MLflow 3.18.0 treats raw `?` and `#` as URI delimiters, so either
  can redirect artifact writes to a different key even when rollout passes.
- Alternatives: applying settings after creation leaves first boot without
  required values. Automatically repairing an existing configuration would
  change a running environment and require selecting a destination and secret
  references on the operator's behalf. Keeping a second URI rule in the AWS
  query can lead to different behavior on create and redeploy. Percent-encoding
  the delimiters would store the escape sequences literally in the S3 key.
  Probing S3 would add a network call and test the deployer's permissions, which can
  differ from the instance role's.
- Impact: creation receives the settings at launch. Redeploy requires read
  access to the environment's configuration and leaves a mismatched
  environment untouched. The URI check verifies the name and path syntax.
  Bucket existence and instance-role access still require the live persistence
  check.
- Evidence: the deploy guide records the [single-instance choice and calculated
  stopped-session costs](../mlflow-server/DEPLOY.md#environment-type-and-cost)
  for criterion 2. Ending the lab session and stopping RDS have different
  billing effects.
- Open: for [#26](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/26),
  a clean-checkout first boot in the sandbox (criterion 1) and an unaided
  teammate deployment following the quickstart (criteria 3 and 4) still need
  live verification.

## D16-01 — Skew and outlier handling for scoring inputs

- Recorded: 2026-11-23. Owner: SpiralSky. Affected PBIs: #16 (criterion 2), #119.
- Decision: the two numeric scoring inputs from D4-01, `order_value` and
  `num_items_ordered`, receive a fixed signed `log1p` (`skew_outliers.transform_skewed_features`),
  appended as `<feature>_log1p`. Raw cleaned values are kept; nothing is capped, removed or imputed.
- Reason: notebook section 3.5.4 shows every numeric feature right-skewed (items ordered
  41.04), with a largest item count of 1,600 against a median of 2 and P99 of 22, and no
  negative or infinite values. The extremes are located but not established as errors, and
  large orders may carry fraud signal, so the log scale limits leverage without discarding them.
- Training-only fitting: the transform learns nothing, so no threshold is fitted and a
  held-out row's output never depends on other rows. Missing values stay missing;
  infinities become missing. Missing-value imputation remains a later, train-fitted step.
- Not transformed: `collect_type`/`payment_method` (categorical), `refund_value`
  (evaluation-only, D4-01) and the customer fields (withheld, D4-02). `skew_outliers.TREATMENTS`
  holds the per-feature reasons. This does not claim model performance, #118/#120 or registration.

## D16-02: Feature groups and their validation comparison

- Recorded: 2026-11-24. Owner: SpiralSky. Affected PBIs: #16 (criteria 1, 3, 4).
- Groups (`feature_pipeline.FEATURE_GROUPS`): `order_raw`, the four allowed order columns (D4-01); `order_log`, `order_raw` plus signed log1p of `order_value` and `num_items_ordered` (D16-01). Customer columns stay out (D4-02).
- Comparison: baseline logistic regression, K = 250, seed 0, validation window, run through the #13 harness into a local SQLite MLflow store (not the team server).

| Group | Fraud caught at K | Average precision |
| --- | --- | --- |
| `order_raw` | 2498 | 0.3259 |
| `order_log` | 2450 | 0.3240 |

- Decision: `order_log` stays the packaging default so a candidate using the default
  exercises the signed-log treatment end to end, including after model loading. It
  keeps the original values available and compresses plausible extremes in the added
  columns. For the measured logistic baseline, choose `order_raw` on validation
  evidence. It caught 48 more frauds at K (about 2% of the raw group's catch) and had
  higher average precision. Choose the group for each candidate using its validation
  results. The local comparison did not test boosted-tree performance. A comparison
  against the team MLflow server is pending.
- Which candidates use it: `uv run train compare-feature-groups` puts it in front of the
  baseline. `uv run train baseline` and `uv run train boosted-trees` do not yet wrap
  their models in `build_pipeline`, so models they register have no skew handling until a
  candidate is chosen using the validation comparison above (tracked in #16).

## D16-03 — A local MLflow run satisfies #16 criterion 1 and #17 criterion 3

- Recorded: 2026-11-26. Accountable engineer: SpiralSky. Affected PBIs: #16, #17.
- Settled (owner ruling, 2026-11-26): a PBI is finished when every acceptance
  criterion has recorded evidence and its dev PR is open. For #16 criterion 1
  (feature-group comparison logged to MLflow) and #17 criterion 3 (each method compared
  and logged to MLflow), the local MLflow runs recorded in D16-02 and D17-01 satisfy
  the criterion; logging to the team server is not required for them.
- Rationale: the criteria require logging to MLflow, not a particular server, and the
  local runs record the comparisons and parameters. Team-server logging
  remains an optional follow-up.
- Alternatives not taken: require team-server logging (needs credentials and a
  reachable host); run a resampling arm (resampling was deliberately not compared in
  D17-01, and criterion 1 reads "resampling or class weights").
- Open: none for these two criteria.

## D16-04 — Registered pipeline reload on the frozen validation cohort

- Recorded: 2026-11-28. Accountable engineer: SpiralSky. Affected PBI: #16,
  criterion 4.
- Settled: use the existing `order_log` logistic baseline and training harness
  for one real local fit. The fit used seed 0 and 721,354 frozen training
  orders. Validation was [2023-03-27, 2023-04-17) with K = 250 per day. The
  test window stayed locked and final evaluation stayed disabled.
- Rationale and alternatives: the fixture round trip covers serialization on
  made-up data. The real run checks the whole packaged pipeline on previously
  unseen inputs, including the logged-to-registered source binding. This
  replay makes no new claim about which feature group wins the comparison.
- Evidence: local run `5bd17fe2ac494ffba350bcd8431741d0` logged
  `models:/m-6b10f3c7e0c84b898cd68ba4460fddae` using the training code at
  `29a931d789241581409762dee5febe81f80fd85f`. The local version
  `models:/packaged-pipeline-reload/1` was `READY` and resolved to that
  model's local artifact directory. The reread inputs matched all 101,190
  validation rows in order. Probabilities and classes matched exactly with a
  maximum probability difference of 0. The fit caught 2,450 fraud orders at K
  and reached average precision 0.3239542541.
- Impact: this demonstrates #16 criterion 4 on the local registry. The
  [replay command](feature-pipeline.md#verify-a-real-local-fit-and-reload)
  recreates the check in a new store. The #15 pair is governed by D15-05.

## D17-01 — Training-only class weighting

- Recorded: 2026-11-23. Updated: 2026-11-26. Accountable engineer: SpiralSky.
  Affected PBIs: #17, #13, #5, #14.
- Decision: Keep `class_weight=None` as the default and use the final
  estimator's `class_weight="balanced"` for the opt-in comparison. All four
  candidates in `models.py` (logistic regression, histogram gradient boosting,
  random forest and extra trees) support this parameter. `balanced` computes a weight
  of n / (2 × class count) from the training labels. Values in `models.py`:

  | Candidate | `class_weight` default | Opt-in value |
  | --- | --- | --- |
  | `baseline_model` (logistic regression) | `None` | `"balanced"` |
  | `boosted_trees_model` (histogram gradient boosting) | `None` | `"balanced"` |
  | `random_forest_model` | `None` | `"balanced"` |
  | `extra_trees_model` | `None` | `"balanced"` |

  The harness scores the original validation orders at their natural fraud rate.
  See [D16-03](#d16-03--a-local-mlflow-run-satisfies-16-criterion-1-and-17-criterion-3)
  for the decision on using local MLflow evidence.
- Reason: Logistic regression and histogram gradient boosting produced identical
  probabilities on a synthetic fixture with native balancing and with
  explicit balanced sample weights. The harness already logs the classifier parameter and restores
  it when it clones the saved model for replay. Omitted weighting keeps
  the existing estimator fit. Explicit unit weights were dropped because
  supplying them can change seeded tree binning.
- Alternatives: Resampling changes the training rows. A fit adapter adds
  weight routing and serialization handling that these candidates do not need.
- Scope: The production weighting decision stays open. This comparison uses
  the frozen split, seed 0, and the product owner's K=250/day assumption
  in D5-01. The final holdout stays locked. See
  [training invocation](training.md#comparing-training-class-weights).

### Frozen validation comparison

The training window had 75,449 fraud labels across 721,354 orders. All eight
local MLflow runs scored the same 101,190 validation orders, including 13,066
fraud cases (12.91%), with 5,250 orders selected at K. For the four logistic
regression and boosted-tree runs, artifact loading and replay exactly matched
the logged fraud caught at K and average precision. The random forest and extra
trees runs from 26 November used a throwaway local MLflow store and were not
replayed.

For #17 criterion 2, weighting changes only the fit on training labels.
Validation keeps its original labels and natural fraud rate. The D6-01
access boundary and separate final-evaluation gate preserve the test split.
The [historical pre-lock test aggregate](time-split.md#frozen-windows-and-country-mix)
is descriptive: 15,584 fraud labels across 124,989 labelled orders (12.4683%).
The current protected test fraud rate remains unmeasured.

| Candidate | Class weight | Fraud caught at K | Fraud caught at 2K | Average precision |
| --- | --- | ---: | ---: | ---: |
| Logistic regression | `None` | 2,498 | 3,985 | 0.325879 |
| Logistic regression | `balanced` | 2,479 | 3,933 | 0.322586 |
| Boosted trees | `None` | 2,893 | 4,370 | 0.371637 |
| Boosted trees | `balanced` | 2,856 | 4,395 | 0.371064 |
| Random forest | `None` | 2,813 | 4,288 | 0.357147 |
| Random forest | `balanced` | 2,662 | 4,273 | 0.354187 |
| Extra trees | `None` | 2,695 | 4,220 | 0.343432 |
| Extra trees | `balanced` | 2,589 | 4,294 | 0.341215 |

Balancing reduced fraud caught at K and average precision for both forest
families. Extra trees caught 74 more fraud orders at 2K. These results support
keeping the unweighted default while production weighting remains open.

## D22-01 — Customer-history counts for the v2 candidate

- Recorded: 2026-11-26. Owner: SpiralSky (Glowing6635 to review). Affected PBIs: #22, #15, #25, #16.
- Decision: The SpiralSky v2 candidate adds three counts to the boosted-trees model, built by
  `customer_history.customer_history_features` for the customer `country_code` + `customer_id`:
  `n_prior_orders` (labelled orders dated strictly before the order), `n_prior_labelled_30d` (those
  dated more than 30 days before) and `n_prior_fraud_30d` (how many of those are fraud). The 30-day
  delay is `leakage.ASSUMED_LABEL_DELAY_DAYS`, the explicit-delay experiment D4-04 allows. The
  customer ID stays out of the model (D4-02); only the derived counts enter, so D4-01's four order
  columns are extended by these three. Orders without a customer ID get zeros.
- Reason: v1 ranks fraud mainly by country and payment prior, and order-only variants did not
  help. Offline on the validation window (refit, not logged) the three counts raised fraud
  caught at K from 2893 to 3042 and average precision from 0.3716 to 0.4239 (the two delayed
  counts alone reached 3042 and 0.4186). See
  [model-v2-diagnosis.md](model-v2-diagnosis.md).
- Alternatives: Class weighting (D17-01) is a separate change. Per-country calibration cannot add
  within-country signal. History without the delay would read labels not yet known at scoring.
- Settled: the feature definitions, the strict-date rule, the 30-day assumed delay and the code.
- Open: (1) whether the team accepts v2 as a challenger (owner: SpiralSky with Glowing6635);
  (2) logging the v2 run to MLflow, repeating the #15 review and the #25 roster entry need the
  team server; (3) the delay is unconfirmed with Operations (D4-05); (4) scoring-time history from
  the batch and RDS readers (#20, #25) and the packaged model (#16) are not built; (5) the fit
  time against the 85 s #25 budget is unmeasured.

### D22-01 follow-up: package run

`train boosted-trees-v2` now fits v1 and v2 under one parent run and reproduces the
offline result through the package: 2893 to 3042 fraud caught at K = 250, average
precision 0.3716 to 0.4239 ([model-v2-run.md](model-v2-run.md)). Settled: the wiring and the
local result. Still open as listed above: the team-server log, the #15 review and the
#25 roster entry. The fit took about 1.6 s, which narrows open item (5) to the timed run.

### D22-02 — Diagnostics logged by the shared harness

- Recorded: 2026-11-26. Owner: SpiralSky. Affected PBIs: #22 (AC2).
- Decision: `training.train` logs, for every run (v1, v2 and all other candidates), a
  precision-recall curve, a confusion matrix at K and errors by country, payment method and
  order-value band as MLflow table artifacts under `diagnostics/`
  (`diagnostics.py`). Bands are `[0,3)`, `[3,5)`, `[5,8)`, `[8,13)`, `[13,30)`, `[30,∞)` and
  `missing`, the ones in model-v2-diagnosis.md, stated in the `order_value_bands` tag.
- Reason: AC2 needs both versions to log the same evidence; one code path keeps v1 and v2
  comparable. Slices use the daily top-K selection, so they add up to `fraud_caught_at_k`.
- Alternatives: a separate v2-only logger (drifts from v1); PNG figures (matplotlib is a dev
  dependency only, and tables stay machine-readable). Payment slices list every method, not
  only those with at least 1,000 orders.
- Impact: runs upload five small extra artifacts; the PR curve is thinned to 500 points.
- Settled: table form, bands, thinning. Open: whether the team wants a figure rendering in a
  notebook (needs the owner's preview approval).

## D22-03 — The order's country and training-only recency weighting

- Recorded: 2026-11-26. Updated: 2026-11-28. Owner: Glowing6635 (SpiralSky to review). Affected PBIs: #22, #15,
  #25. Amends D4-01 and D4-02, which keep `country_code` as a key only.
- Decision: version 2 of the boosted-trees candidate (#14, #142) gives the model the order's
  `country_code` as a fifth input, beside D4-01's four order columns, and applies training-only
  14-day exponential recency decay weights (`0.5 ** (age_days / 14)` from the latest training
  `order_date`). The harness adds both only when requested (`country_input=True`,
  `recency_half_life_days=14`, via `training.compare_country` and `uv run train
  boosted-trees-country`), so v1, the baseline and every other candidate keep the four columns
  and uniform training weights, and their logged runs still reproduce. Validation orders are
  never weighted. The customer table's `country_code` stays a key.
- Reason:
  1. **Country input.** Like D4-01's four columns, this rests on an **engineering assumption**,
     not Operations confirmation: the order's country is known when the order is placed, because
     it is the marketplace the order is placed in. Without it, v1 can't tell a risky order in
     Pakistan from the same order in the Philippines, and payment method can't stand in for
     country: payment on delivery (42% of all fraud) and credit card are used in all five
     countries. On the validation window (K = 250 a day, seed 0), the Philippines (5.9% fraud)
     took 649 of v1's 5,250 places and v1 caught 83 fraud with them, precision 0.13; Pakistan's
     precision was 0.68. Two changes on the four columns caught less than v1: native category
     splits 2,884 and 300 trees at learning rate 0.05 2,876, against v1's 2,893.
  2. **Training-only recency weighting.** Kickoff EDA (#3) found a sharp fraud surge from mid-March
     2023 onward, concentrated in Pakistan (21.1% before 13 March to 38.1% from 13 March inside
     the training window) and Bangladesh (25.6% to 37.8%), while the Philippines fell (9.3% to
     7.3%). Uniform training weights average 4.5 months together and under-weight the current
     regime. Chosen strictly inside the training window using an inner temporal holdout
     (train `[2022-11-12, 2023-03-06)` -> inner validation `[2023-03-06, 2023-03-27)`, K = 250),
     exponential decay raised inner-validation fraud caught from 2,939 (uniform, AP 0.4143) to
     2,990 (30-day half-life), 3,031 (21-day) and 3,058 (14-day, +119, AP 0.4297). A 14-day
     half-life matches the two-week post-surge horizon while keeping enough effective sample
     weight across earlier months.
- Validation ablation (frozen validation window, K = 250 a day, seed 0, 101,190 orders, 13,066 fraud):

| Variant | Fraud caught at K | Fraud caught at 2K | Average precision | Saved size |
| --- | ---: | ---: | ---: | ---: |
| v1: 4 order columns, uniform | 2,893 | 4,370 | 0.3716 | 1.03 MB |
| v2a: + `country_code`, uniform | 3,272 (+379) | 5,476 | 0.4663 | 1.04 MB |
| v2b: + `country_code` + 14-day recency | 3,403 (+510) | 5,550 | 0.4899 | 1.04 MB |

- Cost: under one shared K (D5-01), v2b gives the Philippines 35 places (14 fraud caught,
  precision 0.40) instead of v1's 649 (83 caught, precision 0.13), because one shared K favours
  Pakistan (3,639 places, 2,497 caught, precision 0.69) and Bangladesh (1,260 places, 720 caught,
  precision 0.57), where fraud is densest. Malaysia (175 places, 95 caught, precision 0.54) and
  Thailand (141 places, 77 caught, precision 0.55) also get fewer but higher-precision places.
  A 14-day half-life adapts faster to shifts, but if a short spike reverses, recent weights can
  overshoot until new batches arrive.
- Alternatives: a K per country (outside #22; D5-01 rejected it); customer-history counts
  (D22-01), which are SpiralSky's change for his own candidate and depend on unconfirmed
  customer linkage and 30-day label delay (D4-02, D4-04); extra engineered ratios and frequency
  encodings on the five placement-time columns (offline validation caught 3,392, below the
  simpler one-hot pipeline's 3,403).
- Scoring: `training.score_labelled_rows` gives `country_code` to any model fitted with it,
  so per-batch retraining (#25) can score v2 as the champion. Recency weights apply during
  training only, so scoring needs no extra inputs or date logic.
- Logged evidence (commit `7311e9c4a372b3663148899a4225ad7db3adafa6`, `git_dirty=False`, team MLflow `fraud-prediction` experiment):
  - Parent run: `40595dfd5d4c464288338d95ec2312cf`
  - `v1 order columns`: `6df17fe9a7264709a77dcf8e9bafe09a` (`2,893` caught at K, `4,370` at 2K, AP `0.3716`, `1,034,178` bytes)
  - `v2 country input`: `12211efba1a9439894aba6b331ac7bae` (`3,272` caught at K, `5,476` at 2K, AP `0.4663`, `8.39` s fit, `1,045,485` bytes)
  - `v2 country input + 14d recency`: `b2bd3d5fa09c40eb8a0dc25494615377` (`3,403` caught at K, `5,550` at 2K, AP `0.4899`, `7.59` s fit, `1,046,058` bytes)
  - All three children have `champion_eligible=True` and all five `diagnostics/` tables uploaded. `uv run train rerun b2bd3d5fa09c40eb8a0dc25494615377 --data-dir data` passed (`fraud_caught_at_k=3403`, `average_precision=0.48989026476714387`, `same_commit=True`, `reproduced=True`).
- Open: `ModelSpec` fields for `country_input` and `recency_half_life_days` and `retrain.py` wiring merged with PR #187 (#27). On 28 Nov 2026, `v2 country input + 14d recency` (`b2bd3d5fa09c40eb8a0dc25494615377`) was promoted to `v5` (`champion`) and `v2 country input` (`12211efba1a9439894aba6b331ac7bae`) to `v6` (`challenger`) in `fraud-candidate`, with `move_champion` rollback (`v5` to `v6` to `v5`) and `models:/fraud-candidate@champion` reload verified (`sample_proba=0.609803`). Superseded on 29 Nov 2026 by joint acceptance in `D22-04`.

## D22-04 — Joint preparation of combined v2 (country input, 14-day recency, and 30-day customer history)

- Settled: 2026-11-29. Owners: Glowing6635 and SpiralSky. Affected PBIs: #22, #15, #25, #23, #27, #33.
- Decision: prepare and evaluate the combined candidate pairing D22-01 (`n_prior_orders`, `n_prior_labelled_30d`, `n_prior_fraud_30d` using `ASSUMED_LABEL_DELAY_DAYS = 30`) with D22-03 (`country_code` + training-only 14-day exponential recency decay) for `#22` review and `#27` rehearsal, while keeping `fraud-candidate` `v5` untouched as `champion` and `config/final_test.toml` locked at `v5` until both engineers confirm the champion, scoring mode, and freeze commit.
- Reason: validation ablation (frozen `#6` windows, K = 250/day, seed 0) raised fraud caught from `3,403` (`64.8%` P@250, AP `0.4899`) to `3,625` (`69.0%` P@250, AP `0.5367`, `5,933` at 2K) with ~15s training+history build and ~1 MB model size, while preserving strict 30-day label delay and zero test-window leakage.
- Wiring: `training.score_labelled_rows`, `retrain.py` (`ModelSpec.history=True`, `team_evaluation_inputs`, champion scoring with `history_rows`), `review_queue.py` (prior analysis-window customer history lookup inside `write_queue`), and `final_test.py` (strictly delayed prior-history computation in `_features`) produce identical history counts on the same sample orders.
- Live review & rerun verification (29 Nov 2026, clean commit `aeb5f6c31f90650c1f460f8e36a507da696e8893`, `git_dirty=False`, team MLflow `fraud-prediction` experiment):
  - Parent run: `e9ad83378d174999a9b132fa2a44c7f6` (`HistGradientBoostingClassifier: v2 combined country, recency and history`)
  - Baseline child (`v2 country + 14d recency`): `88a2a587ffe34d5980c739f6d10f57a9` (`3,403` caught at K, `5,550` at 2K, AP `0.4899`)
  - Combined child (`v2 combined country + 14d recency + 30d history`): `319d13f11eb246e5b5ff625589d356fd` (`3,625` caught at K, `5,933` at 2K, AP `0.5367`, `1,055,608` harness bytes, `1,055,770` artifact bytes, `models:/m-0fd928a247ea4369a3feb9d16215bbcd`)
  - `uv run train rerun 319d13f11eb246e5b5ff625589d356fd --data-dir data`: passed (`fraud_caught_at_k=3625`, `average_precision=0.536712310436131`, `same_commit=True`, `reproduced=True`).
  - Read-only `uv run champion-pick --k 250` Comparison ID: `b41f2824370818b2b5316674c8994ddeddfd6d79c659f230d11bc4e4c63586a9` (ranked `#1`; `fraud-candidate@champion` kept untouched at `v5` with `v6` as `@challenger` pending joint review).
  - Three-way scoring parity verified across `training.score_labelled_rows`, `final_test._features`, and `review_queue` both in `test_customer_history.py` and across 5 live validation orders (`order_date = 2023-04-09`, non-zero 30-day counts matching identically).
- Pick and registration (29 Nov 2026): SpiralSky chose the combined child `319d13f11eb246e5b5ff625589d356fd` over `v5`, since it caught 222 more frauds at K and had the better AP on the same comparison. Its logged model was registered as `fraud-candidate` `v7` (`READY`, source `models:/m-0fd928a247ea4369a3feb9d16215bbcd`) with no alias, and the aliases read back unchanged: `champion` is `v5` and `challenger` is `v6`. The scoring mode is `as_trained`, and the freeze commit is `aeb5f6c31f90650c1f460f8e36a507da696e8893`. `config/final_test.toml` still names `v5` and `config/time_split.toml` is still locked, so #23 waits for SpiralSky's explicit go-ahead and a commit that changes the version to `7`. The daily review queue never reads `is_fraud` of the order it ranks. A model that uses customer history, such as `v7`, also reads `is_fraud` for the same customer's earlier orders, but only labels more than 30 days older than the scored order (D22-01), so the rule that scoring never reads the order's own label still holds. The test with a login that cannot read `is_fraud` covers `v5`, and `test_write_queue_computes_delayed_customer_history` covers the history lookup.

## D24-01: The rehearsal reset refuses by name, not by a list of team resources

- Recorded: 2026-11-24. Owner: SpiralSky. Affected PBIs: #24 (criterion 2).
- Decision: `rehearsal-reset` runs only when the database name and MLflow experiment name (#2 settings) both start with `rehearsal` and differ from `TEAM_DB_NAME` / `TEAM_MLFLOW_EXPERIMENT_NAME` when those are set. Database-name comparisons ignore case. The live wrapper uses the same preflight with the effective #2 settings before opening ingress or running SQL.
- Reason: a required prefix fails safe if the team variable is forgotten, and the team-name check catches a rehearsal-named copy of team resources.

## D24-02: Bind both rehearsal readers to the selected database

- Recorded 2026-11-28. Owner SpiralSky. Affects #24 AC1 on draft #160.
- Settled. Keep the scoped #2 selection of the approved RDS target and
  `rehearsal` schema, together with the process-selected `rehearsal` MLflow
  experiment. Preserve the saved team MLflow selection. Use the two existing
  personal SELECT-only receipts as evidence for that database.
- Provenance. The earlier draft at `c6427a3` established the dated effective
  configuration but held the second receipt's endpoint binding open. The
  verified original owner relay supplied the endpoint and matched that #2
  host in a local comparison. The 00:24 UTC RDS match, 27 November port
  inventory and 17:19 UTC authenticated active-experiment lookup still
  supply the infrastructure evidence. The
  [AC1 evidence map](rehearsal-batches.md#ac1--rehearsal-configuration-and-reader-access)
  records the receipt and processing times separately.
- Alternatives and impact. Asking the teammate to confirm the endpoint again
  or repeat the SELECT would duplicate evidence for this target. Waiting for
  a fresh RDS lookup would delay the correction after the prior attempt
  exited 254. The dated evidence supports the recorded target and historical
  reader access. A change to that target would require binding both readers
  to the newly selected database.
- Owner decision. No new target or credential choice is pending. Feature
  review is still due on the draft.

## D34-01 — Criterion for reading the model-versus-rule result

- Recorded: 2026-11-23, before any #34 comparison or formal test-window
  scoring. Accountable engineer: SpiralSky. Affected PBIs: #34 (first
  checklist item), #18, #23, #5, #30. Status: **decided as a pre-result reading
  rule, not a finding.** It claims no result and picks no champion.
- Chronology: this is not an untouched holdout. The notebook's full-extract EDA
  predates the test lock and covered the whole extract, so test-window rows were
  seen at that stage ([D6-01](#d6-01--frozen-retrospective-windows-and-protected-exposure),
  [time-split.md](time-split.md#evidence-and-notebook-provenance)). The
  claim here is narrower: no model or rule has been formally scored on the test
  window for #34. Whether any earlier comparison exists is not asserted in this
  entry; the run records must establish the prior comparisons, and the report
  states their number from those records.
- Scope: this entry fixes how the #34 numbers will be read. It is separate from
  the #23 commit that freezes K, X and the loyal definition, and from #23's
  record of whether the champion is trained or refit. Neither is decided here.
  Comparison method, K and the loyal definition come from #18, #5 and #23.
- Measures read: the two model-minus-rule differences in #34, each taken at a
  matched number of flags per #5 selection group (the rule's count where the rule
  flags fewer than K, K otherwise, as #18 defines).
  1. **Fraud exposure identified, in SGD**: the sum of `order_value` over flagged
     fraud orders. It is not savings or prevented loss.
  2. **Distinct loyal customers wrongly flagged**: customers, not orders. One
     customer counts once within one bootstrap draw however many orders were
     flagged (see Intervals for repeated draws).
  The number of fraud orders in the window is reported beside them as context.
  It is not a third difference.
- Favourable direction: the model is favourable when exposure identified is
  higher and loyal customers wrongly flagged is lower, so the differences are
  read as positive and negative respectively. The two are never added up or
  converted into one another.
- Intervals: each difference gets a 95% interval from 1,000 customer-level
  bootstrap resamples, with the seed logged in the run record as #34 requires.
  The interval is the 2.5th to 97.5th percentile of the resampled differences
  (an assumption; the issue does not name the interval type). Resampling is over
  customers, with the flagged selection held fixed, so orders from one customer
  stay together. A customer drawn m times in a resample keeps that multiplicity
  on both measures: their exposure is counted m times, and, if they are a loyal
  customer flagged by the policy, they count once per draw, so m times in all.
  Each resample is drawn once and applied to the rule and the model alike, so
  both policies and both differences are computed on identical draws.
  Worked example (hand-calculated, illustrative numbers only, not data): four
  customers A, B, C, D. Rule: A has 2 flagged orders, fraud exposure SGD 100,
  loyal and flagged; B is loyal and flagged, exposure 0. Model: A is loyal and
  flagged, exposure 0; B has exposure SGD 50, not a loyal customer flagged.
  C and D are never flagged. Draw A, A, B, B: rule exposure 200, model 100,
  difference -100; rule loyal flagged 2+2 = 4, model 2, difference -2. Counting
  distinct customers over the whole resample would give 2 and 1, difference -1,
  which is not used. An interval that includes 0 is reported as "no difference was
  shown on that measure". It is not reported as "equal" or "no effect".
- Mock-stage interval assumption (2026-11-24, before final scoring): linked
  customers are keyed by country code and customer ID. Flagged fraud without
  a linked customer still contributes its full order value to exposure. Its
  contribution is shown separately and held fixed in the resamples because
  its customer clustering is unknown. The interval is conditional on that
  contribution; it does not measure uncertainty from unlinked orders. Do not
  count unlinked orders as distinct loyal customers. If no linked customers
  are available, report the point estimates but no customer bootstrap interval.
  Confirm this treatment with the #34 reviewer before using it for the final
  report. Synthetic checks are not final comparison runs.
- Reading the outcomes:
  - Both differences favourable, both intervals exclude 0: the model is shown to
    be better on both measures in this window.
  - One favourable with its interval excluding 0, the other including 0: report
    a gain on one measure and no difference shown on the other. Do not describe
    this as an overall improvement.
  - Any interval that excludes 0 in the unfavourable direction: report it as a
    cost of the model on that measure, whatever the other measure shows.
  - Both intervals include 0: no difference was shown on either measure.
  - One favourable, one unfavourable, both excluding 0: a trade-off. The report
    states both and gives no combined verdict. No SGD value is put on a loyal
    customer or on a review.
- Context kept out of the decision: the model at K (shown where the rule flags
  fewer than K) is displayed beside the matched comparison. It informs, and no
  verdict is drawn from it. The capacity chart (fraud caught by count and SGD
  exposure across capacities) is also context. Only the matched differences above
  are read against this criterion.
- Reason: a reading rule written before the result stops the interpretation
  being chosen to suit it. Reporting two measures separately matches the
  analyst's question (money and loyal customers) without inventing a financial
  exchange rate that nobody has supplied. Treating an interval that includes 0 as
  "no difference shown" follows #34 and avoids claiming equivalence.
- Alternatives considered: (a) a single combined SGD score, rejected because the
  cost of a wrongly flagged loyal customer is not supplied; (b) a minimum
  worthwhile difference, rejected for the same reason, so no margin is set;
  (c) adjusting the two intervals for testing two measures, not applied because
  #34 asks for each 95% interval as stated, and the report will note that two
  measures are read; (d) recommending a switch from the result, rejected: the
  decision stays with the Trust & Safety analyst, and this report only informs it.
- Implications: the result cannot be read as savings, as a count of orders in
  place of customers, or as a champion choice. The report also states the #30
  label meaning, completeness and delay assumptions, that review costs are
  excluded, and the number of test-window comparisons made before the final one, taken from the
  run records.
  Those statements belong to the report, not to this entry.
- Reproduction convention (recorded before final scoring): seed 34,
  predeclared from the PBI number, with 1,000 paired customer-level draws.
  The report and receipt log it. Retain both with the authorized run record.
- Score export contract: the SGD measure requires verified finite order
  amounts for all orders because different capacities can select different
  orders. A genuine zero is valid. The
  [CSV contract](impact-report.md#csv-and-report) records the amount and
  provenance checks for the #23 scored export.
- Open question: whether the rule or loyal definition changes (owner: Trust
  & Safety for X; PO for assumptions). A change reopens #23's freeze and
  #18's comparison, and this criterion is reread then.
- Sources: [#34](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/34),
  [#18](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/18),
  [#23](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/23),
  [#5](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/5),
  [#30](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/30),
  [D6-01](#d6-01--frozen-retrospective-windows-and-protected-exposure),
  [time-split.md](time-split.md), checked 2026-11-23. No code is added or run;
  no test-window data was read for this entry.

## D18-01 — Baseline rule, account age, loyalty and the threshold selection procedure

- Recorded: 2026-11-23. Accountable engineer: SpiralSky. Affected PBIs: #18
  (criteria 1–3), with inputs to #5, #15 and #125. No value was fitted, no
  order value was examined and no model or rule was scored for this entry.
- Settled: (a) the rule is `order_value > X` strictly and account age under one
  day (age 0), unusable inputs never flag and are counted by status; (b) account
  age is calendar days between `order_date` and the date part of
  `first_order_datetime`, an exception to D4-02 because today's rule already
  uses that field; (c) a loyal order has at least 2 distinct orders of the
  same (country, customer) on strictly earlier calendar dates, with `unknown`
  kept separate from `not_loyal` and loyalty used for reporting only; (d) X is
  chosen by the predeclared procedure in
  [the threshold protocol](baseline-rule.md#threshold-x-candidate-grid-and-selection-protocol):
  grid 50, 100, 200, 500, 1000, 2000 SGD, fitted on the frozen D6-01 validation
  window only, objective and tie-breaks as written there.
- Source of X: `spec.txt:135` gives only the symbol X. D18-04 records why
  the deployed value is unavailable and the reported X is a validation-tuned
  proxy.
- Provenance: the age-only use of `first_order_datetime` (excluded from loyalty)
  is anchored at the definition freeze 466f080, before any result.
- Rationale: fixing the grid, the objective and the loyal count before results
  prevents tuning the baseline or the loyal group after seeing outcomes. The
  age and loyalty definitions follow the data limits in D4-02 to D4-04.
- Alternatives not taken: age in elapsed hours (clock times are unconfirmed);
  `num_orders_last_50days` or `first_order_datetime` as loyalty evidence
  (both withheld, D4-02); a loyal count of 1 (a single earlier order could be a
  failed first attempt); a grid or X chosen after seeing results.
- Impact: the rule is a labelled proxy baseline; loyalty left-censoring from the
  2022-11-12 history start is a stated limit; the loyal count of 2 is a project
  assumption Operations may replace by a new dated entry before results.
- Capacity and grouping: D5-01 fixes K = 250 orders per day as a Product
  Owner assumption. The #148 evaluator also supports day/country groups for
  per-country capacities.
- Outcome: the earlier predeclared coarse grid selected X = 50 SGD, with a
  5–5 tie at 7 matched flags. D18-03 records the run. D18-04 adopts the later
  training-quantile result as the #18 baseline. There was no final-test
  evaluation for this decision. Champion selection remains under #15.
- Code and checks: `rules.py`, `loyalty.py`, `test_rules.py`, `test_loyalty.py`;
  rule and loyalty reference in [baseline-rule.md](baseline-rule.md).


## D18-02 — Matching rule and model flags per group

- Recorded: 2026-11-24. Accountable engineer: SpiralSky. Affected PBIs: #18
  (criteria 4 to 6). No real data was scored for this entry.
- Settled: per #5 selection group the rule's flags are ranked by `order_value`
  (ties by `country_code`, `order_id`) and cut at K; the model is cut to the
  rule's resulting count and also shown at K. "Beats the rule" means strictly more
  fraud caught at the matched count. X is fitted on the D6-01 validation window with the
  D18-01 grid and objective; K is 250 a day (D5-01), so if K changes the comparison
  is rerun. A group with no rule flags gets no matched model flags.
- Code and checks: `rule_comparison.py`, `test_rule_comparison.py`.

## D18-03 — Post-hoc replacement grid for the proxy threshold X

- Recorded: 2026-11-24, **after** the first real comparison and before any rerun.
  Accountable engineer: SpiralSky; approved by the owner (option B), who is also
  asking Trust & Safety for the real X. Affected PBI: #18 criterion 1.
- Why: the D18-01 grid (50 to 2000 SGD) was fixed before any order value was
  examined. The first real run (validation window, K = 250, #152 boosted-trees
  scores, `a410f31`) showed it sits almost entirely above the order values: the
  rule flagged 7 orders at X = 50 and none at X = 100 or more, and the matched
  comparison was a 5-5 tie at 7 flags. That result is kept and reported as the
  original.
- Settled: the second grid is the training window's `order_value` quantiles
  0.90, 0.95, 0.99, 0.995, 0.999 and 0.9999, computed on the training window
  `[2022-11-12, 2023-03-27)` only (all its cleaned orders, no labels, no
  validation rows), rounded to 2 decimals and de-duplicated. Selection is
  unchanged (D18-01 objective and tie-breaks, fitted on the validation window,
  K = 250 from D5-01). The grid rule was written here before the values were
  computed, so the quantile list is not tuned to results.
- Outcome: the **post-hoc, validation-tuned proxy** selected X = 13.36 SGD.
  At 132 matched flags, the rule caught 73 fraud orders and the #152
  boosted-trees candidate caught 102. D18-04 adopts the proxy. The earlier
  D18-01 coarse-grid result remains in the record.
- Limit: the grid is still chosen after seeing that the first grid failed, and
  it is fitted on the same validation window that scores the comparison, so it
  favours the rule and a model win would be conservative.

## D18-04 — The proxy rule is final: no deployed threshold or capacity source exists

- Recorded: 2026-11-24. Accountable engineer: SpiralSky. The Product Owner
  clarified the source of the threshold and capacity. Affected PBIs: #18
  (criterion 1), #5/D5-01 (K).
- Settled: Trust & Safety is a persona in the course brief, not a team that can be
  asked, so the deployed X and the real review capacity cannot be obtained. The
  active #18 rule uses the D18-03 validation-tuned proxy X = 13.36 SGD. At
  132 matched flags, the rule caught 73 fraud orders and the #152 boosted-trees
  candidate caught 102.
  K = 250 orders a day (D5-01) stays a Product Owner assumption.
- Replaces: the earlier expectation of a confirmed deployed threshold or review
  capacity. D18-01 retains the earlier predeclared coarse-grid result at
  X = 50 SGD, with a 5–5 tie at 7 matched flags.

## D18-05 — Report input handling and champion evidence

- Recorded: 2026-11-24. Accountable engineer: SpiralSky. Affected PBI: #18.
- Settled: the report parses customer first-order timestamps with the existing
  row-safe parser. It retains the original text for link disambiguation and
  age diagnostics. Score CSV keys are opaque text and matched scores are
  validated separately as finite numbers. An empty labelled validation cohort
  stops before any threshold fit or verdict, even when X is supplied.
- Rationale and alternatives: inferring nulls in score keys drops literal IDs
  such as `NA`. Dropping customers with dates outside the parser range would
  also discard link and loyalty evidence. Changing the shared cleaner would
  affect other PBIs. Reporting a comparison on zero labelled rows would
  manufacture a threshold or verdict without observations.
- Impact: affected dates produce unusable ages in #18 and the orders remain
  evaluable for model scoring. The protected D6-01 windows, D18-01 age and
  loyalty rules, D5-01 Product Owner K and both frozen grids stay in force.
  The standalone report identifies the predeclared D18-01 grid and the
  post-hoc D18-03 grid adopted in D18-04.
- Follow-up: [D18-08](#d18-08--verify-the-registered-score-pairs-before-finalizing-18)
  traces validation scores to the pinned champion in the protected team
  registry for criteria 4–6. The #152 candidate results document the proxy
  comparison. The report uses the shared #5 selector from #168 for the rule
  cut, matched model cut, and model at K.
- The #5 owner owns the public selector change. The recorded delivery order
  was to route #157 after #165 and reserve `user/spiralsky` for #99 until that
  delivery cleared. SpiralSky is responsible for routing #157.

## D18-06 — Champion validation scores are an offline re-score

- Recorded: 2026-11-26. Accountable engineer: SpiralSky. Affected PBI: #18
  (criteria 4–6).
- Settled: no row-level score artifact from run `9c3a59771cf8499d92972f5c7873e280`
  exists in the local MLflow store (`mlruns` holds only two test models), and the
  team server is not reachable offline. `uv run champion-scores` therefore refits
  the champion's `boosted_trees_model` recipe (seed 0, K = 250, frozen windows) on
  the local base CSVs and scores the validation window. It is a **re-score, not
  the original artifact**: each row carries `artifact_kind = re-score`, the
  champion run ID, `fraud-candidate` v1, the three dataset hashes, and the code
  commit. It reproduces the champion record exactly: 2893 fraud caught at K, AP
  0.3716, over 101190 validation orders. A second run is byte-identical.
- Evidence: artifact `output/champion-validation-scores.csv` (untracked,
  data-derived), sha256
  `caa580e6638b1ed76fd8a06aed1e54d7f70feebd3ca4510761494a4c33d2c095`, generated at
  code commit `e24e8b9`, data hashes customers `501c0699…`, orders `934d9143…`,
  labels `cde4cc62…`. `rule-report --scores` consumes it unchanged with
  `--k 250 --grid training-quantiles`: the rule (X = 13.36 SGD) caught 73 of 132
  flags; the model at the matched 132 flags caught 102; the model at K caught
  2893.
- Alternatives: keep AC4–6 pending until the registered model or its original
  scores are pulled from the team server; reproduction of the aggregate was
  judged sufficient to trace the scores, with the limit stated here.
- At the time of the re-score, the #15 owner was responsible for verifying
  row-level parity with the team registry operator using X = 13.36 and
  K = 250. See the 28 November follow-up in
  [D18-07](#d18-07--18-outcome-criteria-status-and-score-file-key-check).

## D18-07 — #18 outcome, criteria status and score-file key check

- Recorded: 2026-11-26. Accountable engineer: SpiralSky. Affected PBI: #18.
- Settled: the #18 comparison on the champion re-score (D18-06) is reported in
  [baseline-rule.md](baseline-rule.md#result-rule-versus-the-15-champion-re-score-validation-window):
  matched 132 flags, model 102 fraud caught against the rule's 73, so the target
  of criterion 6 is met; the report also states the rule identified more fraud
  exposure (1,646.24 against 625.36 SGD) and the model had 6 false flags on
  loyal orders against 0 for the rule. The per-criterion evidence map is in
  [baseline-rule.md](baseline-rule.md).
  `rule-report` now stops with a clear message when the scores file repeats a
  `(country_code, order_id)` key, instead of a pandas merge error.
- Rationale: reporting exposure and loyal flags next to the win keeps the
  "model is better" claim honest; failing early on duplicate keys avoids an
  ambiguous score being picked silently.
- Alternatives not taken: dropping duplicate keys (hides an input defect);
  claiming the exposure result as a model win.
- Follow-up (2026-11-28, [PR #171](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/pull/171)):
  the protected replay matched all 101,190 ordered scores and 15 aggregates.
  A later shared-trial lookup could not resolve the required binding at the
  time. D18-08 records the retained trial rebind and the team
  metadata readback that confirmed the historical v1 binding.
- Accepted on 2026-11-28 by the Product Owner (request `agile-mlops-20261128-6`):
  use the explicitly validation-tuned proxy X = 13.36 SGD and assumed daily
  K = 250 for criteria 1 and 4. The deployed threshold and capacity were
  unavailable (D18-04). The registered score evidence and current team
  binding are in
  [D18-08](#d18-08--verify-the-registered-score-pairs-before-finalizing-18).

## D18-08 — Verify the registered score pairs before finalizing #18

- Recorded: 2026-11-27. Accountable engineer: SpiralSky. Affected PBI: #18
  (criteria 4–6).
- Settled: compare the original D18-06 re-score against validation scores from
  the exact registered artifact using the literal `(country_code, order_id)`
  keys, the same export order and the absolute tolerance already used for
  probability checks (`atol=1e-12`, `rtol=0`). The
  [read-only recipe](baseline-rule.md#verify-the-exact-registered-champions-validation-scores)
  records file digests, counts and the result without publishing rows.
- Rationale and alternatives: matching aggregate metrics can mask changed keys
  or scores. Comparing raw CSV bytes alone would also reject a different
  number format or provenance column. Loading the saved champion without
  refitting binds the comparison to the deployed model parameters. A fresh fit
  would establish recipe reproducibility only. Keyed scores plus a replay of
  the fixed-X report test both the scorer and the result at the selection cutoff.
- Evidence on 2026-11-28: the fixed-X replay at reviewed commit `d75f998`
  reproduced all 15 D18-07 values (aggregate evidence SHA-256
  `d0a1f8d553dbd16ab4c40744af98c95ef62979bafed3db4b6ed2be5fe2e1ebf1`).
  The frozen snapshot and D18-06 digests matched. The original re-score covered
  exactly 101,190 unique validation keys in export order with finite scores.
- Protected registry replay on 2026-11-28 at 02:55–02:57 UTC: the authorized
  read-only team registry proxy resolved READY `fraud-candidate` v1
  (`champion`) via `runs:/9c3a59771cf8499d92972f5c7873e280/model` to its sole
  logged model `m-34712ed5add845fe838835bd2107ec47` in experiment `2`.
  The worker downloaded the pinned bundle and scored locally without a refit.
  The source-run parameters, frozen input
  digests, artifact manifest, and alias recheck passed. The locked verifier
  passed for all 101,190 unique literal keys in original order, with exactly
  equal probabilities on every row (maximum absolute difference 0).
  Registered-score CSV SHA-256:
  `b9974cb122aff2024eff4d4fdcad82e66278b886fe79892c09726d1a6df8ed41`.
  The locked registered-score replay at SGD 13.36 and K = 250 reproduced all
  15 D18-07 comparison values on the frozen validation window.
- Approved trial registry replay on 2026-11-28 at 05:03:37Z: registration
  recorded READY `fraud-candidate` v1 as `champion` from source run
  `9c3a59771cf8499d92972f5c7873e280`. Scoring the downloaded numeric v1
  package matched all 101,190 finite probabilities exactly on the same
  ordered literal keys (maximum absolute delta 0). The registered-score
  export had the same SHA-256 as the protected replay above. The fixed-X
  report finished and reproduced all 15 values in the
  [comparison table](baseline-rule.md#result-rule-versus-the-15-champion-re-score-validation-window).
  Raw parity log SHA-256:
  `96d929050f6977d038162b95159293f066fe5e959095e2c706b739e1cc59126c`.
- Earlier trial provenance: the first replay's trailing source and package
  rebind received a connection refusal after the report as the tunnel closed.
  A separate 05:04:21Z read confirmed the aliases and tags (metadata log
  SHA-256 `b19a794996f5d554cd1b2a4f0f6af1a095fb3e71afbd3bfefd621a2bd4d44f33`).
- Retained trial registry rebind on 2026-11-28 at 05:28–05:31 UTC: both
  numeric `fraud-candidate` v1 downloads, before scoring and after the report,
  matched all five approved files (1,032,894 bytes) and loaded the pipeline.
  Package inventory SHA-256:
  `8b160d12614689ad532211b2638107a0178f0bd7c88980149e416de893c61dbc`.
  Authenticated reads in experiment `2` bound registry run
  `f6599bbb797e4a69b55ea7919dd74ac2` to trial logged model
  `m-93b4a7cf3a0145879b1bebe233016ec5` by matching both the registry source
  and download URI to the model's exact artifact URI
  `mlflow-artifacts:/2/models/m-93b4a7cf3a0145879b1bebe233016ec5/artifacts`.
  The optional registry `model_id` was absent. The authenticated readback
  also confirmed the pinned champion source run and source logged model
  recorded above. Both checks confirmed READY `champion` v1 and READY
  `challenger` v2 with `previous` tags 2 and 1 respectively.
- Retained trial parity: all 101,190 ordered D18-06 keys and scores matched
  with maximum absolute delta 0. The registered-score export matched the
  protected replay's SHA-256 above. The report reproduced all 15 D18-07
  aggregates with frozen X = 13.36 SGD and K = 250 orders per day across all
  countries. Retained trial run log SHA-256:
  `36d4c15ca4612240e1e9c3f050b6b539e95da4c5a37f5b5d39fa87688d9828b6`.
- Retained team metadata from 2026-11-28 at 15:50:26 UTC: the authenticated
  readback in `laneA-live` (experiment `2`) confirmed `fraud-candidate`
  `champion` v1 READY, source run `9c3a59771cf8499d92972f5c7873e280`,
  and the historical registry source
  `runs:/9c3a59771cf8499d92972f5c7873e280/model`. The exact logged model
  `m-34712ed5add845fe838835bd2107ec47` from that run was
  `LOGGED_MODEL_READY`. The registry source/download pair did not satisfy
  the modern exact logged-model predicate for historical v1. The readback
  verified metadata only. Artifact and scoring evidence for the same
  historical binding comes from the 02:55–02:57 UTC protected replay.
- Decision update on 2026-11-28 (accountable engineer: SpiralSky): use the
  approved Sprint 2 HistGB champion for #18. The team metadata matches the
  version, run and historical source exercised in the protected replay,
  which matched all 101,190 ordered probabilities exactly and reproduced
  all 15 aggregates. #22's prospective successor belongs to a separate
  model review.
- Impact and limits: the readback resolves the open current-binding check
  for criterion 4. The replay and report support criteria 4–6 on the frozen
  validation window at the labelled proxy X = 13.36 SGD and assumed
  K = 250/day accepted in
  [D18-07](#d18-07--18-outcome-criteria-status-and-score-file-key-check).
  Criterion 3 uses observed prior-date orders and retrospective customer
  linkage. Scoring-time availability of the linkage remains unconfirmed
  ([D4-02](#d4-02--individual-customer-timing-gaps-and-snapshot-scope)).
  This update covers validation only. The holdout stayed locked. Release
  and the separate [#15 registry workflow](#d15-05--local-rehearsal-requires-the-original-packages)
  still require their own evidence and review.
- Alternative if the accepted champion binding changes: pin the accepted
  artifact and repeat score parity and the report for criteria 4–6.
  Regenerate the report if the loyalty definition changes.

## D23-01: The final test-window scoring is frozen by a commit and runs once

- Recorded: 2026-11-26. Accountable engineer: Glowing6635. Affected PBIs: #23,
  #25 (release mode). No test-window row was read for this entry.
- Decision: `uv run final-test` scores the model version and the rule set in
  `config/final_test.toml` on the D6-01 test window. That file holds K, X, the
  loyal count and whether the model is scored as trained or refit on training
  plus validation rows. It runs only from a clean git tree, with K and the loyal
  count equal to the code's and `final_evaluation_enabled = true`. Test rows come
  from the base CSV files through the `final_evaluation` route. Every check that
  reads no test row runs first; the run tagged `final_test = true` is created
  just before the first test row is read, and any earlier such run in the
  MLflow store, in any experiment and failed or deleted included, stops a
  second attempt.
- Reason: a commit records the frozen values and the as-trained or refit choice
  before any test result exists. Counting a failed attempt keeps a crash after
  the test rows were seen from turning into a quiet second try, and creating the
  tagged run late lets a mistake found before then be fixed. The CSV files are
  what the champion and the rule were fitted on, and the rule needs customers'
  first-order dates and loyalty history.
- Alternatives not taken: reading test rows from RDS (needs the live server and
  adds a second source); the moving `champion` alias (the file names a version);
  an override flag for a second run (a rerun needs a new entry here saying
  why, and then the old run's `final_test` tag changed by hand).
- Limit: "once" holds within one MLflow store, so the real run goes to the
  team's server only ([final-test.md](final-test.md)).

## D23-02: v7 was scored once on the test window

- Recorded: 2026-11-30. The run finished at 16:01:57 UTC on 29 Nov, which is 00:01:57 SGT on 30 Nov. Accountable engineer: Glowing6635, with SpiralSky's go-ahead. Affected PBIs: #23, #25, #34.
- Decision: `fraud-candidate` v7 was scored once, as trained, on the test window from 2023-04-17 to 2023-05-11, with K = 250 and the rule threshold X = 13.36 SGD. It ran from commit `34d1dbc8db282b3889a5bcdc2f693ced877842ea`, which only turns on `final_evaluation_enabled` on top of the freeze commit `e7fecbbb865181db6fbbd14fd2647eefd4d2b01f`. The freeze commit's only change was the pinned model version in `config/final_test.toml`, from v5 to v7. The logged run is `181b8eb55a114c9a8138301b9ad155a4`, and it is the only run tagged `final_test` in the team store. The next commit turns the setting off again, so ordinary reads leave the test window out.
- Result: at K the model caught 3,199 of the 15,584 fraud orders among 124,989 orders, with precision 0.533 and recall 0.205. At 2K it caught 5,829, and the average precision over the window was 0.412. The rule flagged 154 orders and caught 91. The model at the same number of flags caught 112, so it beat the rule. These are the numbers to report, and scoring again needs a new entry here that says why.
- Reason: the model, the mode, K and X were frozen in `e7fecbb` before the run, and nothing was changed after the result.
- The scores for #34 were exported to a private folder outside the repository, and the run records the file's SHA-256, `6d7f2c5c8339531f0373baff6c6da71d81e328835be994e6cc86b2acd9476d50`. The file stays out of the repository. The `champion` alias is still on v5 and v7 has no alias, so the registry did not change.
