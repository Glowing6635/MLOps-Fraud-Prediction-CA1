# Decision log

This log records the team's decisions: what was decided, why, who owns it, and where its setting or code lives. Entries are added and never removed. The owner field names the accountable engineer.

The wording of this log was tidied on 30 Nov 2026. No decision or result changed.

The first entries cover feature timing for #4, recorded on 15 November 2026, the time windows for #6 on 16 November, and where the MLflow server keeps its data on 18 November. The daily review capacity K for #5 is a product owner assumption, set on 23 November 2026. Operations has confirmed none of the timing assumptions, so every timing status in D4-01 to D4-05 stays unconfirmed.

Sources for the D4 entries, checked on 15 November 2026: [#4](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/4),
[#14](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/14),
[#30](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/30),
the supplied field definitions, and the extract checks run in notebook section 7.
None of them gives field timing or measured label maturity. The issue criteria
allow explicit assumptions, and allow a field to stay unconfirmed and be tested
as a group under #14.

## Where each required decision is

The topics #30 asks the log to cover, and the entries that record them.

| Topic | Entries |
| --- | --- |
| Review capacity K and how it is grouped | D5-01 |
| Rule threshold X | D18-01, D18-03, D18-04 |
| Feature timing | D4-01, D4-02, D4-03 |
| Label delay | D4-04 |
| The supplied label definition, apart from review completeness | D4-05 |
| Model-review meeting slot | D30-01 |
| Leakage | D4-01 to D4-04, D6-01 |
| Split | D6-01 |
| Metric | D5-01 |
| Loyal definition | D18-01 |
| Database schema | D10-01 |
| AWS design | D8-01 for the MLflow server, D26-01 for its deployment settings. The RDS instance's settings are in the [runbook](runbook.md), "RDS database" |
| Feature handling and class weights | D16-01, D16-02, D16-03, D16-04, D17-01 |
| Champion selection, v2 features, and registry moves | D15-01 to D15-08, D22-01, D22-02, D22-03, D22-04 |
| Rule versus model comparison | D18-02, D18-05, D18-06, D18-07, D18-08, D34-01 |
| Rehearsal environment | D24-01, D24-02 |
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
- Decision: these are **engineering assumptions**, based on #4's aim of scoring
  before shipping and on the supplied field definitions. An order is scored
  when it is placed, before it ships. `collect_type`, `payment_method`,
  `order_value` and `num_items_ordered` hold their original values from
  placement and are available then. In particular, `order_value` is assumed
  not to have been overwritten by payment or refund adjustments. Operations
  has not confirmed any of this, and the inventory stays unconfirmed.
- Reason: a first candidate needs a stated boundary that people can review.
  Stored historical values alone can't prove it. Confirm the original values
  and when they become available with Operations before treating these
  assumptions as facts.
- Setting: `leakage.ORDER_FEATURE_COLUMNS` and
  `select_feature_inputs(frame, source="orders")` select just those four.
  `order_date` is kept separately as the date used for splits, history and
  later date features. This selector doesn't pass it as a direct input.
  Keys (`country_code`, `customer_id`, `order_id`), `refund_value`, `is_fraud`
  and unknown columns are excluded, even if they turn up in the wrong source.
  The selector still excludes `country_code`, but since D22-03 the harness adds
  the order's country itself when a run asks for it.
  `refund_value` is for evaluation only, since a later refund isn't known
  before shipping. `is_fraud` is only the target for the current order.
- Code: `src/mlops_fraud_prediction_ca1/leakage.py`. The audit inventory is
  evidence, separate from the code that selects columns. Selecting columns
  doesn't clean rows, encode features or enforce a training pipeline.

## D4-02 — Individual customer timing gaps and snapshot scope

- Settled: 2026-11-15. Owner: SpiralSky. Affected PBIs: #4, #12, #14, #30.
- Decision: the historical availability of every customer field stays
  **unconfirmed**, since no supplied dated evidence shows it. When the customer
  snapshot was taken, and which order a customer row describes, are
  **unknown**, for first orders and later orders alike.
- Evidence for each field, and the follow-up it needs. Every field is
  unconfirmed. The two keys link and group only, never as features. The other
  seven form the #14 group.
  - `country_code`, a key: the country identity. Checks on the normalised
    links support historical matching only. Whether the customer record held
    this value at placement is unconfirmed. Separately, the order's own
    `country_code` is a model input where D22-03 adds it.
  - `customer_id`, a key: the customer identity. Checks on the composite key
    and the bridge through labels support historical identity only. How a new
    order maps to a customer at scoring time is unconfirmed.
  - `mobile_verified`: the verification state. No historical timestamp or
    version shows the state at placement.
  - `num_orders_last_50days`, `num_cancelled_orders_last_50days`,
    `num_refund_orders_last_50days` and `total_payment_last_50days`: an order
    count, cancellations, refund requests and total payments. For each, which
    events count or when they become available, the window's end point, and
    which snapshot or order the row describes are unknown for every order,
    later orders included.
  - `num_associated_customers`: associations. No historical record of when
    links were created dates the count.
  - `first_order_datetime`: the first-order event. The date-order test in
    section 7.2 is limited evidence for this column alone. Of 949,889 safe
    unique orders, 949,101 could be evaluated: 105 come before that calendar
    day, 14,274 fall on the same day with an unknown order within the day, and
    934,722 come later. The other 788 can't be evaluated. Even a consistent
    date doesn't show when the stored value became available. D4-03 adds
    flags.
- Reason and evidence: 154,284 of the 622,097 safely linked customers have more
  than one order, 482,059 orders in all. 319,952 orders come after their
  customer's earliest observed day, and 6,020 tie on that day. Neither the
  earliest observed order nor the arrival order of batches fixes the snapshot.
  One field can't confirm another. Get historical versions and window end
  points for each field. Don't rebuild the four 50-day fields from an extract
  whose history completeness and snapshot time are unknown.
- Handover to #14: each engineer compares models with and without **all seven**
  non-key columns, as one group, on the shared split. Results with them are
  labelled exploratory, with their cost and effect. None enters a champion
  while unconfirmed. Keys stay outside the group. The experiments and
  candidate logging belong to #14, not this audit.
- Code: `CUSTOMER_FEATURE_COLUMNS` and `select_feature_inputs` select no
  customer inputs by default. `source="customers", exploratory=True` selects
  the seven fields explicitly. New columns stay withheld. Callers must apply
  the D4-03 row handling before exploratory use, since column selection
  doesn't do it.

## D4-03 — Exceptions and customer linkage

- Settled: 2026-11-15. Owner: SpiralSky. Affected PBIs: #4, #6, #12, #14, #30.
- Decision: keep the orders. Flag the 105 inconsistent and 788 unevaluable
  customer-date rows, and withhold their customer values until this is
  resolved. Keep the 14,274 same-day flags, since those orders can't be put in
  order within the day. Under D4-02 all seven fields are already withheld from
  champion inputs on every row. In the exploratory branch, the affected
  customer values must be missing or withheld, and later missing-value
  handling must be fitted on the training partition only. Never quietly repair
  dates, or drop a whole order because it fails this date test. A missing
  value is not proof of leakage.
- Reason: the test gives limited evidence of consistency, not the truth about
  the source. `customer_timing_audit` gives each order a `date_evidence` value
  and keeps safe unique orders. Its normalised bridge from order to label to
  customer is valid for historical analysis only. Labels that contain customer
  IDs don't give the mapping needed to score a new, unlabelled order.
  Operations must supply that mapping before scoring can rely on customer data.
- Code: `customer_timing_audit`, `relationships.link_orders_customers` and
  notebook section 7.2. Later preparation work enforces the row handling and
  writes the audit output. This unit has no training or scoring harness.

## D4-04 — Provisional label delay and strict historical eligibility

- Settled: 2026-11-15. Owner: SpiralSky. Affected PBIs: #4, #6, #12, #14, #30.
- Decision: **30 calendar days**, a provisional engineering assumption for how
  long labels take to mature. Operations gave no delay, and no answer arrived
  before this work was finished. It is a round one-month planning margin,
  chosen to make the missing assumption explicit and testable. It isn't
  estimated from these files, isn't a measured percentile, and doesn't promise
  that reviews finish within 30 days. Replace it with Operations evidence when
  there is some. Neither the owner nor Operations has endorsed it.
- Reason: #4 allows a recorded assumption. Quietly using labels straight away,
  or letting a caller that uses labels fall into the no-label branch, would
  hide the leakage risk. Label-derived features stay out of the current
  four-column input policy. Later work that experiments under this assumption
  must say so and pass `ASSUMED_LABEL_DELAY_DAYS` explicitly. It is not a
  default.
- Strict rule: history without labels needs `prior order_date < current
  order_date`. History with labels needs `prior order_date + 30 days < current
  order_date` under this assumption, and a valid prior label that is actually
  available. Equal dates, same-day or future orders, and missing or invalid
  prior dates are not eligible. Any other delay must be recorded and passed
  explicitly. Use `historical_order_mask(..., label_delay_days=ASSUMED_LABEL_DELAY_DAYS)`.
  The delay argument is required, so pass zero for history without labels.
  Existing calls that pass a delay keep the same strict boundary.
- Code: `ASSUMED_LABEL_DELAY_DAYS` and `historical_order_mask` in `leakage.py`.
  The mask checks dates only. The caller validates labels, matches customers,
  and establishes what was available at the time and any window end points.
  Passing 30 days doesn't prove that an absent or unreviewed label exists.

## D4-05 — Supplied target definition versus review completeness

- Settled: 2026-11-15. Owner: SpiralSky. Affected PBIs: #4, #6, #14, #30.
- Decision: the supplied field definitions define `is_fraud=1` as fraud and
  `is_fraud=0` as **not fraud**. Keep that definition. Don't treat every zero
  as missing or unreviewed.
- A separate uncertainty: how much of the data fraud review covers, later
  reversals, when labels are finalised and how complete reviews are, are all
  unknown. The yes-or-no definition can't settle those or validate D4-04's
  delay. Keep this gap separate from what the target means, and ask
  Operations for evidence.
- Code and evidence: the supplied field definitions, the target role in
  `availability_inventory`, and notebook section 7.3. No target is relabelled
  and no source file is changed.

## Reopening and downstream ownership

Reopen an entry when there is new timing evidence or the input schema or data
changes. Record the actual evidence date, owner, reason and the code or
configuration that changed. #6 and #12 own later preparation and split work.
#14 owns the grouped model comparison and keeps unconfirmed columns out of the
champion. Operations evidence on timing and labels may replace the assumptions
once it covers specific fields. Other #30 decisions and the engineer handover
remain pending.

## D5-01: The top-K measure uses K = 250 orders a day

- Settled: 2026-11-23, as a product owner assumption. Owner: Glowing6635. Affected PBIs: #5, #13, #14, #15, #30.
- Decision: K, the daily review capacity, is 250 orders a day, one total for all countries. The evaluator picks the top 250 orders of each order date and also reports 2K = 500. Trust & Safety has given no capacity yet, so K is a product owner assumption. The #13 harness and every #14 candidate use it, and each #14 candidate run records where K comes from in its `k_status` tag.
- Reason: 250 is about 5% of daily orders, roughly the work of two or three analysts. The earlier example of 50 is about 1% of the roughly 4,800 validation orders a day, and about 8% of their roughly 620 fraud orders. That is too few for a 13% fraud rate. At 50, a good model would catch close to the most it could each day, so fraud caught would hardly separate the candidates, and average precision, the tie-breaker, would decide instead. At 250 and 500, every validation day has more fraud than K, at least 546, so the most a model can catch is always the full K. One total follows #5's default selection group of one order date. No country has a capacity of its own. Giving each country the same K wouldn't work either, since Thailand has only about 19 fraud orders a day, so any K above 19 could never be filled with fraud there.
- K was set before any model result was seen, from the daily order and fraud counts of the training and validation windows only. The team MLflow server's run list for the `fraud-prediction` experiment, checked on 25 November 2026, holds only the 17 November server tests before 23 November. The first model runs are the #14 boosted-trees runs, all from the same commit: the parent run "HistGradientBoostingClassifier: customer columns compared", started on 23 November 2026 at 15:06 UTC+8, and its two child runs at 15:09 and 15:15. A commit on 22 November at 20:51 already used K = 250 provisionally, but no model run reached the server that day.
- If Trust & Safety gives a different capacity, the candidates are rerun at the new K and the change is logged here, as #5 requires.

## D6-01 — Frozen retrospective windows and protected exposure

- Recorded: 2026-11-16. Accountable engineer: SpiralSky. Affected PBIs:
  #6, #13, #14, #21, #23, #25, #30.
- Decision: fix half-open windows in `config/time_split.toml`: train
  [2022-11-12, 2023-03-27), validation [2023-03-27, 2023-04-17), test
  [2023-04-17, 2023-05-11). New batches never move these dates.
- Reason: validation and test come after the rise in fraud seen in March, and
  training keeps 70,653 orders on or after 13 March. This is a choice for
  evaluating on past data, not a statistically proven change point. The 2,341
  orders on 11 May are left out to be safe, though low volume doesn't prove
  the day is partial. Counts, country mix and target totals are in the
  [frozen-window evidence](time-split.md#frozen-windows-and-country-mix).
- Enforcement: `split_orders` shares one policy with CSV reads and
  parameterised SQL filters. Related labels and customers are limited to the
  allowed composite keys. `test_locked=true` keeps the test interval out of
  ordinary analysis. Training and validation membership stays fixed after
  analysis is unlocked.
- Final evaluation also needs `final_evaluation_enabled=true`, which defaults
  to false and is set only after the model, threshold and preprocessing are
  frozen. Both selection and SQL-filter access log the test interval and the
  ordinary lock state. This setting doesn't unlock ordinary reads. The
  caller's run logs must keep the access record and the final results.
  Training for release is outside the current API.
- Provenance: the loader's audit records the purpose, both access settings, the
  resolved ISO cut-off dates and total membership counts. Callers keep their
  code and configuration versions with this record in their run log.
- Interpretation: keep the supplied definition that zero means not fraud.
  Labels with no matching order stay unknown. D4-04's provisional 30 days
  applies to historical label-derived features. It doesn't prove when the
  target was available in the past, and it isn't a required gap. Evaluating as
  of a date needs real label timestamps and a separate decision.
- Limits: the freeze and its code were committed on 16 November, after the
  12 November target. When training was first run outside this work is
  unverified. Exploratory analysis of the full extract came first, so the test
  window is not an untouched holdout. SQLite tests of the logic don't show that
  live RDS or downstream callers enforce it. No model or final scoring was run
  for this work.
- Code and checks: `splitting.py`, `data.py`, `test_splitting.py`,
  `test_guarded_data.py`, `test_data.py` and `test_eda_integration.py` under
  `src/mlops_fraud_prediction_ca1/`. How callers read the windows:
  [fixed temporal reads](time-split.md).

Changing a date or the interpretation needs a new decision before the next
training. Keep existing final-evaluation outputs when the policy changes.

## D8-01: The MLflow server keeps its data in RDS and S3

- Settled: 2026-11-18. Owner: Glowing6635. Affected PBIs: #7, #8, #9, #11.
- Decision: runs, models and logins live in RDS, and artifacts live in S3, reached through the server. The server runs one pinned image from ECR, reads its secrets from Parameter Store, and reaches S3 through `LabInstanceProfile`, which attaches `LabRole`.
- Reason: the sandbox replaces the server's instance on every redeploy and at the start of each new session, so anything stored on the instance is lost.
- Source: the #8 research conversation, https://claude.ai/share/02998146-af10-472d-a21f-05e215dc7623.
- [MLflow server design](mlflow-design.md) has the details, the limits found, and where the team didn't follow the advice.

## D15-01 — Approved comparison and exact registry sources

- Recorded 2026-11-25 for [PBI #15](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/15).
  Accountable engineer: SpiralSky.
- Decision: record the Comparison ID with the analyst's sign-off, and require
  it for registration. The ID binds the tracking store, the ranking and
  scores, and the exact sources of the top two. Recheck it before any write to
  the registry. A logged model is registered from its exact artifact location.
  An older run without a logged model is registered from its run artifact
  location. Reuse a version that is already ready only when its run, source
  reference and download URI match the chosen artifact.
- Reason and alternatives: repeating a search that isn't tied to the review
  can register runs that arrived after it. Saving a list of run IDs alone keeps
  the membership but can miss changed scores or a changed model. The ID checks
  the comparison without a separate snapshot file, and the sign-off still
  records who approved it. A run ID or a version tag alone can't tell apart two
  versions of different artifacts from the same run.
- Alias recovery: write `challenger` first and `champion` last, so an
  interrupted operation can be retried with the same arguments. On a reported
  error, try to restore the challenger if the visible state still matches the
  first write. MLflow sets each alias in a separate operation, so operators
  make one write at a time and check both aliases after a retry.
- Scope and open checks: the historical Lane A comparison and the acting
  analyst's sign-off stand. The installed CLI and local SQLite checks support
  checking offline. The team registry operator still needs to check the exact
  historical artifact, and to run the approved source, alias, retry and
  rollback checks on a host that can open network connections. SpiralSky owns
  the #15 work, which depends on #165.

## D15-02 — Rank for review and qualify retraining separately

- Settled 2026-11-25. Decision owner: SpiralSky, as Product Owner.
  Affected PBIs: #15 and #25.
- Decision: #15 ranks every otherwise eligible validation candidate by #5
  fraud caught at K, then average precision, then run ID in ascending order for
  exact ties. #14 exploratory runs stay out. Sizes measured above 50 MB get a
  note, and sizes that couldn't be measured show as unknown. The Comparison ID
  binds the reviewed scores, the cohort and the chosen sources. Size
  measurements are for information and may be updated without a new approval.
- Reason and alternative: applying the #25 size cap to #15 would leave out an
  otherwise eligible winner or challenger and change the validation record.
  The two decisions answer different questions: which models caught the most
  fraud, and which models the pipeline can afford to retrain within its budget.
- Impact: #25 still needs a measured list of candidates within its 50 MB limit
  and the #27 fit-time limits. The baseline logistic regression, and
  boosted-tree or light candidates that qualify, can join that list once
  measured. Oversized random forests stay out unless they are reduced and
  remeasured within the limits. The size of the saved copy from the harness or
  another fit isn't the size of the exact registry artifact. SpiralSky owns the
  #25 list and its measurements, including confirming where the cap is
  enforced for #25. The #15 display uses 50,000,000 bytes for its MB note.
- Validation evidence: average precision is undefined for a cohort with no
  fraud, as in #5. The current #13 harness records inputs, cut-offs, policy
  version and totals. Accept a comparison made wholly of older runs when its
  recorded evidence matches, and state that its scored rows can't be
  identified exactly. Reject row fingerprints that are malformed, mixed or in
  conflict. Accept matching fingerprints when present. Requiring them for every
  run now would reject the live producer's output, and filling them in from
  equal counts would invent provenance. SpiralSky and the #13 owner,
  Glowing6635, still need to agree on the producer's fingerprint format before
  it is required for new evidence on an exact cohort.
- The historical Lane A selection, its exact run references, the analyst's
  sign-off and the rollback remain the record of that review. The runbook
  describes new comparisons and the
  [operator checks](champion.md#pick-at-the-model-review).

## D15-03 — Register the best two ranked models within 50 MB

- Recorded 2026-11-25 for [PBI #15](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/15)
  after teammate review of PR #161. Accountable engineer: SpiralSky.
  SpiralSky approved applying it to the D15-04 comparison on 2026-11-27.
- Decision: keep D15-02's ranking of every eligible validation candidate, with
  size notes. The team registry gets the two best-ranked candidates whose
  model size isn't known to exceed 50,000,000 bytes. The size is the exact
  artifact size when the inventory gives it, and otherwise the harness's
  saved-copy size. Larger candidates stay in the table with their note and are
  passed over for registration. An unmeasured size shows as unknown and
  doesn't block registration. The Comparison ID binds the registered run IDs
  as well as the ranking.
- Reason: the registry holds what the team can actually retrain and serve
  under #25 and #27. A 187 MB forest as challenger, as in v2, fails that test.
  Yet dropping it from the ranking would hide the validation result that
  D15-02 keeps visible.
- Alternatives: (1) leave oversized models out of the ranking, which D15-02
  rejected. (2) Register the unfiltered top two and note the size, which was
  the state teammate review rejected. (3) Reduce and remeasure the forest. This
  is possible later, and the forest would come back in by rank once measured.
- Effect on the team registry: the recorded `fraud-candidate` v2, a random
  forest of 187,236,750 bytes in the harness, is over the limit. Under this
  rule the pair is the boosted-trees run, at 1,032,894 bytes, and the
  next-ranked run within the limit, `ExtraTreesClassifier`, at 23,109,193
  bytes. The live read-only rerun of `uv run champion-pick --k 250` in the
  `laneA-live` experiment on 2026-11-26 confirmed this. See
  [15-champion-pick-k250.md](evidence/15-champion-pick-k250.md). Both chosen
  candidates are under 50,000,000 bytes, while the top two by validation rank
  are not. Registering the chosen pair needs a live registry change with
  analyst approval, which this read-only rerun didn't make. The review
  recommends registering the chosen pair. See
  [D15-04](#d15-04--read-only-champion-rerun-and-pending-registration) for the
  rerun evidence and [D15-05](#d15-05--local-rehearsal-requires-the-original-packages)
  for the later sign-off and the open registration checks.

## D15-04 — Read-only champion rerun and pending registration

- Recorded: 2026-11-26, updated after the live rerun. Accountable engineer: SpiralSky. Affected PBI: #15.
- Decision: ran `uv run champion-pick --k 250` read-only against the team
  MLflow server, in the `laneA-live` experiment, at no AWS or MLflow cost. The
  full output, with its Comparison ID, is in
  [15-champion-pick-k250.md](evidence/15-champion-pick-k250.md):
  - Rank 1, `HistGradientBoostingClassifier`: 1,032,734 bytes in the harness
    and 1,032,894 bytes as an artifact, under 50,000,000 bytes.
  - Rank 2, `RandomForestClassifier`: 187,236,750 bytes in the harness, over
    50 MB, so passed over under D15-03.
  - Rank 3, `ExtraTreesClassifier`: 23,109,033 bytes in the harness and
    23,109,193 bytes as an artifact, under 50,000,000 bytes, and chosen as
    `challenger`.
- Reason: live read access to MLflow confirmed the exact artifact and harness
  sizes without making up values or changing the registry.
- Alternatives not taken: changing the live registry without analyst approval
  for the new Comparison ID, and making up or training an unapproved offline
  substitute.
- Impact: the chosen pair, rank 1 as champion and rank 3 as challenger, are
  both under 50,000,000 bytes. The top two by rank include the 187 MB random
  forest.
- Settled in the 26 November review of PR #171: Glowing6635 recommended going
  ahead with the chosen pair under D15-03. The alternative was to rerun a
  lighter random forest, which would need a new preview before registration.
- Status at the time of the rerun: approval and the registry change were
  pending. See [D15-05](#d15-05--local-rehearsal-requires-the-original-packages)
  for the later approval and the access step still outstanding.

## D15-05 — Local rehearsal requires the original packages

- Recorded: 2026-11-28. Accountable engineer: SpiralSky. Affected PBIs: #15, #18.
- Settled: on 2026-11-27 SpiralSky, acting as the Trust & Safety analyst,
  approved [the comparison](evidence/15-champion-pick-k250.md): histogram
  gradient boosting as champion and Extra Trees as challenger. Both are within
  the D15-03 size limit. In the PR #171 review at 12:42 UTC on 28 November,
  Glowing6635 repeated the recommendation to register Extra Trees, since the
  187 MB Random Forest exceeds that limit.
- Trial scope: at 03:58 UTC on 28 November, SpiralSky directed that the shared
  trial keep its historical HistGB v1 and Random Forest v2 aliases and its
  rollback tags 2 and 1. The trial allowed one attempt before 04:15 UTC to
  register Extra Trees without moving aliases. The 27 November sign-off
  governs the chosen challenger. Glowing6635 recommended Extra Trees for the
  team registry. The direction to keep the trial as it was came from
  SpiralSky.
- Reason and alternatives: SQLite gives a local way to rehearse registration
  and rollback, using byte-for-byte copies of the original packages. Record the
  original run and model IDs beside the local run IDs, and check the file
  digests. Team registry approval and evidence apply to the team MLflow
  service. A refit gives a different artifact even if its validation metrics
  match. A smaller Random Forest could qualify after measurement, a new
  comparison and analyst sign-off.
- Open: the team MLflow custodian controls access to the original packages, or
  to an authorised export with its source lineage and digests. The
  28 November search didn't find the packages in the local stores kept. The
  attempt through the team route stopped before login, at the network
  connection and protected configuration. SpiralSky owns arranging the
  authorised team registry change and its proof. Who will make the change, and
  a working logged-in route, are still unverified.
- Status on 28 November: registering Extra Trees as a READY version, and
  checking the team aliases and rollback for the chosen pair, were
  outstanding. See [D15-07](#d15-07--retain-v5-and-v6-and-record-extra-trees-v4)
  for the later registry readback. For an authorised write, recheck the
  Comparison ID, and record both aliases before and after, the READY versions
  and their sources, `previous_champion_version` and the rollback
  instructions. The [local alias procedure](champion.md#rehearse-the-approved-pair-in-a-local-registry)
  can exercise rollback once the originals are available.
  [D18-08](#d18-08--verify-the-registered-score-pairs-before-finalizing-18)
  records the separate #18 check that the champion's scores match.

## D15-06 — Retained-trial pair and rollback scope

- Settled: 2026-11-28 at 03:58 UTC by SpiralSky, as Product Owner, for the
  retained trial. Keep the historical HistGB v1 as `champion` and Random
  Forest v2 as `challenger` for that trial. The D15-03 rule still chooses
  HistGB and Extra Trees.
- The [retained-trial rollback](champion.md#verified-retained-trial-rollback)
  records the v1 and v2 swaps, the restored aliases and the previous-version
  tags. The drill applies to the historical pair.

## D15-07 — Retain v5 and v6 and record Extra Trees v4

- Settled: 2026-11-29 by SpiralSky, as Product Owner. Keep the team registry's
  `champion` on v5 and `challenger` on v6. Record the approved Sprint 2 Extra
  Trees run as READY `fraud-candidate` v4, with no alias. This decision allows
  no registry changes.
- Reason: the [readback](evidence/15-registry-status-2026-11-29.md) shows the
  Extra Trees version and the current aliases. The approved Sprint 2 selection
  and the team's current alias pair are separate records.
- Scope: the comparison table and reasons are complete. Still open: how the
  chosen pair maps to exact registry artifacts, the alias and rollback
  evidence, and when the review early in Sprint 2 took place. The Sprint 3
  assessment under #23 used v7, pinned separately.

## D15-08 — Promote v7 to champion after the final test

- Settled: 2026-11-30 by Glowing, as owner of the release. `fraud-candidate`
  v7 became `champion` and v5 became `challenger`. v6 keeps its registry entry
  with no alias.
- Reason: at the second review v7 caught 3,625 fraud orders at K = 250 with an
  average precision of 0.5367, against 3,403 and 0.4899 for v5, and the final
  test (D23-02) then scored v7. The brief asks for the best model to be the
  champion once newer versions are trained.
- How: one call to `champion.move_champion` against the team registry, after
  checking that v5 and v7 were READY. The readback shows `champion` on v7 and
  `challenger` on v5. v7 records `previous_champion_version` 5 and its change
  reason. The `RETRAIN_CHAMPION_MODEL_VERSION` and `RETRAIN_CHAMPION_RUN_ID`
  settings on the demo machine now name v7, and `warm-cache` saved its copy.
- Rollback: pass 5 to `move_champion`, as in
  [the rollback procedure](champion.md#move-the-alias-and-roll-back), and set
  the two settings back to v5.

## D25-01: Evaluation-mode retraining uses the protected reader and frozen validation

- Recorded: 2026-11-24. Affected PBI: #25.
- Decision: use the #20 reader and the #6 training filter on the shared RDS snapshot. Count exclusions in the database, and score all candidates and the current champion on the same frozen validation input. No window changed. Release mode follows #23.
- Reason: retraining can then run without the #24 rehearsal tooling, and the frozen test rows stay out of training.

## D25-02: Released batches use the finished final-test record

- Recorded: 2026-11-29. Affected PBI: #25. Evaluation follows D25-01 and scores
  the #6 validation export, pinned by its digest, against the pinned current
  champion.
- Decision: release mode must be asked for explicitly. It needs both the #6
  holdout unlock and a finished #23 run for the same test window (D23-01).
  Keep the one-time scoring switch off. Check both conditions before any batch
  download. Use one repeatable-read snapshot from the unchanged #6 training
  start onward, with no end date.
- Keep the supported recipes on `dev`, including combined v2 (D22-04). Compare
  on the same frozen export, log the overlap with training, and label release
  scores as in-sample and not eligible for promotion. The comparison reads the
  champion's fixed registry version and leaves the registry and the #23
  evidence unchanged.
- No evaluation-window dates or holdout settings changed in this work. The
  approved-input rehearsal and the D27-01 timing still need evidence from the
  venue.

## D27-01: Wall-clock budget for a practice batch

Recorded 2026-11-20 for [the three-minute pipeline (#27)](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/27)
and [per-batch retraining (#25)](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/25).
Use these first targets when choosing the candidate list and timing the pipeline's stages.

| Stage | Target (seconds) | Work covered |
| --- | ---: | --- |
| Fetch and validate | 25 | Download and validate all three inputs. |
| Clean and load | 30 | Clean the batch, capture starting counts and commit the database writes. |
| Read training data | 15 | Read the eligible rows from RDS once for all candidates, and from D27-06 on, load and score the champion beside the check. |
| Train and log | 85 | Fit the full candidate list, evaluate it as required and finish MLflow logging, including artifact uploads. |
| Report | 15 | Obtain final counts and print the batch summary and filtered MLflow URL. |

The five stages total 170 seconds. The other 10 seconds cover start-up,
configuration and shutdown within the command's 180-second limit. Training gets
the most time, since each extra candidate needs a fit and an upload. The
85 seconds are shared by all candidates.

For each timed rehearsal, print the elapsed wall-clock seconds beside each
stage's target, and time the whole command from start to exit. Record the row
counts of all three input files with each result, so the timing has a batch
size. These targets are planning assumptions. Checking them needs three runs on
the demo machine and network, each starting from a rebuilt rehearsal database.

The stage timing was committed on 2026-11-26 in `uv run run-batch`, which
prints each stage against these targets. The table hasn't changed since its
first commit on 2026-11-20 in `feature/spiralsky/pbi-27-stage-budget`, which a
later commit carried on 2026-11-23. All of these came after #25 started. #25
was in Sprint 2 from 15 November, and its retraining pull request, #162,
opened on 24 November, before this budget reached `dev` on 25 November. So
#27's condition, that the budget is committed before #25 starts, is not met.

## D10-01: The database's keys follow the data

- Settled: 2026-11-17, when the schema was first written on #10's branch, before #20's loading work began. It reached `user/totally_glowing` with #146 on 25 November. Owner: Glowing6635. Affected PBIs: #10, #19, #20, #21, #25, #33.
- Decision: four tables, `batches`, `customers`, `orders` and `labels`, each with a `batch_id`. Orders and labels are keyed by `country_code` and `order_id`, and customers by `customer_id` and `batch_id`. Money is `DECIMAL(30, 12)`, and every value that cleaning can change keeps its original text in a `raw_` column. Each engineer reads through their own read-only login.
- Reason and source: the [data dictionary](data-dictionary.md), "Keys" and "Cleaned and original values", based on the linkage findings of the kickoff data analysis (#3).
- Later changes: #33 added the `review_queue` table on 26 November and changed no existing table.
- Code: `src/mlops_fraud_prediction_ca1/schema.sql`.

## D30-01: Model reviews meet on Friday afternoons

- Settled: 2026-11-27, set by the product owner, Glowing6635. Owner: Glowing6635, Richard Go, the Scrum Master. Affected PBIs: #15, #22, #30.
- Decision: the model-review meeting is held on Friday afternoons.
- Reason: Friday afternoon ends the team's weekly work cycle, so both engineers have fresh logged runs to review and promote before the next week's tasks start.

## D27-02: The parallel training read is checked against a snapshot of the database

- Recorded: 2026-11-29. Owner: Glowing6635. Raised and refined by SpiralSky's review of #189. Affected PBIs: #27.
- Decision: `read_training_snapshot` reads the training rows over parallel connections. A REPEATABLE READ snapshot is opened first, with `START TRANSACTION WITH CONSISTENT SNAPSHOT`, before any reader starts. It summarises the rows in the training window: their count, their fraud count, and a checksum over the order, label, customer, value, item, date, payment and collection columns that training uses. Each reader's query also returns that checksum for every row it reads. The returned checksums must add up to the snapshot's, and the row and fraud counts must match too. Otherwise the batch stops with an error and can be run again. The checksum is dropped before the rows reach training.
- Reason: an equal row count doesn't reveal a changed label, value or date. InnoDB can't share one read view across connections, so a true snapshot needs a serial read. In one-off timings on 29 Nov from a laptop outside us-east-1, one connection took 43 to 156 s to read the training window and eight took 21 to 35 s, against 180 s for the whole run (D27-01). Those timings aren't recorded anywhere else in this repository. Checking the checksums of the rows each reader actually returned, not only the database before and after, also catches a reader that sees a value change for a moment. It needs no second scan, and the first summary runs beside the readers.
- Limit: this is a check, not a lock. The checksum is a 32-bit hash per row, so a change that left the sum equal wouldn't show, though that is very unlikely. Holding a table lock while the readers run would close that gap, but it needs `LOCK TABLES` on the writer logins, which the team hasn't granted.
- Rejected: reading the rows on one connection in one transaction, which SpiralSky first proposed as the simplest exact fix. It is exact, but it would slow the training read back to one connection's speed. An earlier version also took a second summary after the read. It was dropped, since the returned checksums make it unnecessary.

## D27-03: Local copies of the training rows, the validation rows and the champion, used only when the database and the registry still match them

- Recorded: 2026-11-29. Owner: Glowing6635. Requirements from SpiralSky. Affected PBIs: #27. Status: on its own branch, adopted only if a cold and a warm timed run on the same machine and network show it helps.
- Decision: `run-batch` keeps the rows of its last full read of the training window in `output/training-cache/`, which git ignores. Each row keeps the checksum the database worked out for it, as in D27-02. On the next run it takes the snapshot summary first. It uses the copy only when the window, the columns and the summary are unchanged, the file matches the digest saved with it, and the saved rows still add up to the summary. Then no training row is downloaded. If the copy is missing, old, unreadable or damaged, the batch reads the rows again and saves a new copy. `TRAINING_CACHE_DIR` names another folder, or is set to `off` to read every row each time. The tests always run with it off.
- The same check and copy cover the validation window, which D6-01 also freezes, in a second file beside the training copy. A new batch with rows in that window changes its summary, so the copy is read again.
- The registered champion model is kept in the same folder. The alias is always read from the server. The copy is used only when its version, source and run match what the alias points at now, and its files match the digest saved with it. A registered version never changes, so the copy can't go stale, and a problem with it just means a normal download. The batch prints whether the champion came from the server or the local copy.
- `uv run warm-cache` fills all of these before a batch and prints where each one came from, so a new laptop or an emptied folder doesn't need a slow first batch. Run it again whenever a batch says it read from the database.
- Reason: D6-01 freezes the training window, so almost every run reads the same 721,353 rows. On a slow route to us-east-1 that read took 35.6 to 208.6 s against a 15 s budget, and a cold read took 96.5 to 151.9 s in the timed runs on 29 Nov. The summary is one aggregate query, which took 21 to 31 s. Loading the champion took 13 s for 11 requests, since each request to the team server took 0.5 to 1.2 s from this laptop.
- Limit: the copy is checked against the database, not against tampering. Anyone who can write to the folder could change a value and its saved checksum. The row copies are pickles, which run code when they load, so the folder must stay local and private. A batch with rows inside the training window changes its summary, and D27-07 then adds just those rows to the copy. The copy can't help the train and log stage, which took 87 to 176.5 s on the slow route.
- Tried and not adopted: more reader connections. On the same evening, reading the training window took 131.7 s with 8 connections, 147.2 s with 16 and 71.4 s with 32. The numbers are too uneven to rely on. The instance allows only 61 connections, with 17 already in use, so 32 readers could starve the other engineers' work. The reader count stays at 8.

## D27-04: The candidates are trained and logged at the same time when MLflow is a server

- Recorded: 2026-11-29. Owner: Glowing6635. Affected PBIs: #27. Status: on the training cache branch with D27-03.
- Decision: when MLflow is a server over the network, `retrain` trains and logs the manifest's candidates at the same time, one thread each, and collects their results in manifest order. With a local store it trains them one after another. MLflow keeps a separate active run for each thread. A candidate that fails while the others run gets one more try on its own, so a clash over a shared resource doesn't fail the batch. A failure still doesn't stop the other candidates.
- Reason: in the timed runs on 29 Nov each candidate took 27 to 35 s from start to end. Fitting was only 3.5 to 8.0 s of that, and the rest was MLflow calls over a slow route. Running them at the same time cut the stage from 124 to 132 s down to 87 to 100 s.
- Limit: for a server, D27-05 now replaces the `log_model` call these threads made. The cold audit found that two `log_model` calls at once can fail on a local file store, so a local store runs them one after another. The parallel path has only been timed against the team server, where it finished every time in three timed runs. A failed first try can leave a failed run with the same `etl_run_id`, so that batch can then show more runs than candidates.

## D27-05: A run's files and values are sent to the team server at the same time

- Recorded: 2026-11-30. Owner: Glowing6635. Affected PBIs: #27. Status: on the training cache branch after D27-04.
- Decision: when MLflow is a server over the network, `train` sends a candidate's parameters and tags in one request, uploads every file of the diagnostics and the saved model at the same time, and sends the metrics and the diagnostics tags in one last request. The model is saved as the run's `model/` folder, so `runs:/<run id>/model` still loads it, but the run has no separate logged model object. A local store logs as before.
- Reason: the trace of a batch on 29 Nov showed 71 requests to the team server, each taking 0.5 to 1.2 s from this laptop. A candidate's run made about 35 of them one after another. Now it makes about 5 rounds. On a slower network each request costs more, so fewer rounds help more there.
- Limit: one connection uploaded the 1 MB boosted-trees model at about 0.6 Mbit/s, so that one file can still take about 14 s. Batch candidates aren't registered, so nothing else needs the logged model object, but the MLflow models page no longer lists them.

## D27-06: The champion is scored while the training window is checked, and the model file is compressed before upload

- Recorded: 2026-11-30. Owner: Glowing6635. Affected PBIs: #27. Status: on the training cache branch after D27-05.
- Decision: when the champion has no history features, `run-batch` loads it and scores it on the validation rows while the training window is still being checked, and `retrain` uses that score instead of scoring again. A champion with history features is still scored after the training rows arrive. For a server, each `.skops` file in a run's model folder is also rewritten with its entries compressed before the upload, and `skops.io.load` reads it the same way. If the rewrite fails, the original file is uploaded.
- Reason: in the warm timed run on 30 Nov the champion took 13.6 s to load and score before any candidate started, while the training check took 21.5 s with nothing else running. skops stores its entries uncompressed, and the registered v7 file of 1,050,407 bytes came to 265,491 bytes. Uploading that one file took 14.3 s on its own.
- Limit: the logged `model_size_bytes` is still the size before compression, so the size limit stays comparable with earlier runs.

## D27-07: A saved copy is topped up with the rows of new batches

- Recorded: 2026-11-30. Owner: Glowing6635. Affected PBIs: #27, #29. Status: on the training cache branch after D27-06.
- Decision: when a saved copy no longer matches the snapshot summary, the read tries to top it up before reading everything again. It reads the window's rows from batches that the saved rows don't include, adds them, and uses the result only if the combined row count, fraud count and checksum equal the snapshot's. Otherwise it reads the whole window as before. Either way the result is saved as the new copy. A run prints `from the local copy and new rows` when it topped the copy up.
- Reason: a new batch with orders inside the training window changes the database, so the saved copy stops matching, and the first run on that batch would read the whole window again. On 30 Nov that read took between 77 and 209 s on the home network, and `warm-cache` took 289.9 s on the phone hotspot when the rehearsal database held rows that the copy lacked. A batch from outside the team might do the same, and the run would then go over 180 s. With this change, a new batch of 120 orders inside the training window took 112.5 s on the phone hotspot, and the read took 44.8 s.
- Limit: this only helps when new batches were added. A label that arrives later for an order in a batch already saved, an edited value or a deleted row gives different totals, so the whole window is read again, which is the safe result. The check is the same sum of 32-bit row checksums as in D27-02, so it has the same small chance of missing a change that leaves the sum equal.

## D26-01 — Apply and verify the deployment settings before rollout

- Settled: 2026-11-24. Owner: SpiralSky. Affected PBI: #26.
- Decision: create the environment from a saved Elastic Beanstalk configuration
  with a unique name. Before redeploying, check that all seven #9 settings are
  in the deployed configuration, and stop if any is missing or invalid. Require
  one artifact setting in the active application environment namespace, and
  apply one offline URI check on both rollout paths. Require a literal S3 key
  prefix with no raw `?` or `#`. The check reports setting names and leaves
  configuration changes to the operator.
- Reason: the offline EB CLI 3.27.5 resolver uploads a saved configuration
  under its file name and passes `--cfg` unchanged to `CreateEnvironment`, so
  a local path selects a different name. A CNAME match alone lets an incomplete
  environment try a rollout that the container can't start.
  [DescribeConfigurationSettings](https://docs.aws.amazon.com/elasticbeanstalk/latest/api/API_DescribeConfigurationSettings.html)
  can return a draft configuration beside the active one. A URI can end in
  `/artifacts` and still have an invalid bucket name. Checking the bucket part
  against the [S3 general purpose naming rules](https://docs.aws.amazon.com/AmazonS3/latest/userguide/bucketnamingrules.html)
  in one place keeps create and redeploy consistent and allows nested key
  prefixes. MLflow 3.18.0 treats raw `?` and `#` as URI delimiters, so either
  can send artifact writes to a different key even when rollout passes.
- Alternatives: applying settings after creation leaves the first boot without
  required values. Repairing an existing configuration automatically would
  change a running environment, and would mean choosing a destination and
  secret references for the operator. A second URI rule in the AWS query could
  make create and redeploy behave differently. Percent-encoding the delimiters
  would store the escape sequences literally in the S3 key. Probing S3 would
  add a network call and test the deployer's permissions, which can differ
  from the instance role's.
- Impact: creation gets the settings at launch. Redeploy needs read access to
  the environment's configuration, and leaves an environment that doesn't
  match untouched. The URI check covers the name and path syntax only. Whether
  the bucket exists and the instance role can reach it still needs the live
  persistence check.
- Evidence: for criterion 2, the deploy guide records the
  [single-instance choice and the calculated costs while the session is stopped](../mlflow-server/DEPLOY.md#environment-type-and-cost).
  Ending the lab session and stopping RDS affect billing differently.
- Open for [#26](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/26):
  criterion 1, a first boot from a clean checkout in the sandbox, and criteria
  3 and 4, a teammate deploying unaided by following the quickstart, still need
  checking live.

## D16-01 — Skew and outlier handling for scoring inputs

- Recorded: 2026-11-23. Owner: SpiralSky. Affected PBIs: #16 (criterion 2), #119.
- Decision: the two numeric scoring inputs from D4-01, `order_value` and
  `num_items_ordered`, get a fixed signed `log1p` (`skew_outliers.transform_skewed_features`),
  added as `<feature>_log1p`. The raw cleaned values are kept. Nothing is
  capped, removed or imputed.
- Reason: notebook section 3.5.4 shows every numeric feature is right-skewed,
  with a skew of 41.04 for items ordered. The largest item count is 1,600,
  against a median of 2 and a 99th percentile of 22. There are no negative or
  infinite values. The extremes were found but not shown to be errors, and
  large orders may carry a fraud signal, so the log scale limits their pull on
  the model without discarding them.
- Fitting on training only: the transform learns nothing, so no threshold is
  fitted and a held-out row's output never depends on other rows. Missing
  values stay missing, and infinities become missing. Filling in missing
  values stays a later step, fitted on training data.
- Not transformed: `collect_type` and `payment_method`, which are categories,
  `refund_value`, which is for evaluation only under D4-01, and the customer
  fields, withheld under D4-02. `skew_outliers.TREATMENTS` holds the reason for
  each feature. This entry makes no claim about model performance, #118, #120
  or registration.

## D16-02: Feature groups and their validation comparison

- Recorded: 2026-11-24. Owner: SpiralSky. Affected PBIs: #16 (criteria 1, 3, 4).
- Groups, defined in `feature_pipeline.FEATURE_GROUPS`: `order_raw` is the four allowed order columns (D4-01). `order_log` is `order_raw` plus the signed log1p of `order_value` and `num_items_ordered` (D16-01). Customer columns stay out (D4-02).
- Comparison: baseline logistic regression, K = 250, seed 0, validation window, run through the #13 harness into a local SQLite MLflow store, not the team server.

| Group | Fraud caught at K | Average precision |
| --- | --- | --- |
| `order_raw` | 2498 | 0.3259 |
| `order_log` | 2450 | 0.3240 |

- Decision: `order_log` stays the packaging default, so a candidate using the
  default exercises the signed-log treatment end to end, including after the
  model is loaded. It keeps the original values and compresses plausible
  extremes in the added columns. For the measured logistic baseline, choose
  `order_raw` on the validation evidence. It caught 48 more frauds at K, about
  2% of the raw group's catch, and had higher average precision. Choose the
  group for each candidate from its own validation results. The local
  comparison didn't test boosted trees. A comparison on the team MLflow server
  is pending.
- Which candidates use it: `uv run train compare-feature-groups` puts it in
  front of the baseline. `uv run train baseline` and `uv run train boosted-trees`
  don't yet wrap their models in `build_pipeline`, so the models they register
  have no skew handling until a candidate is chosen from the validation
  comparison above. #16 tracks this.

## D16-03 — A local MLflow run satisfies #16 criterion 1 and #17 criterion 3

- Recorded: 2026-11-26. Accountable engineer: SpiralSky. Affected PBIs: #16, #17.
- Settled by owner ruling on 2026-11-26: a PBI is finished when every
  acceptance criterion has recorded evidence and its pull request to dev is
  open. #16 criterion 1 asks for the feature-group comparison to be logged to
  MLflow, and #17 criterion 3 for each method to be compared and logged to
  MLflow. The local MLflow runs recorded in D16-02 and D17-01 meet both.
  Logging to the team server isn't required for them.
- Reason: the criteria require logging to MLflow, not to a particular server,
  and the local runs record the comparisons and parameters. Logging to the
  team server stays an optional follow-up.
- Alternatives not taken: requiring team-server logging, which needs
  credentials and a reachable host, and running a resampling arm. Resampling
  was deliberately not compared in D17-01, and criterion 1 reads "resampling or
  class weights".
- Open: nothing for these two criteria.

## D16-04 — Registered pipeline reload on the frozen validation cohort

- Recorded: 2026-11-28. Accountable engineer: SpiralSky. Affected PBI: #16,
  criterion 4.
- Settled: use the existing `order_log` logistic baseline and training harness
  for one real local fit. The fit used seed 0 and 721,354 frozen training
  orders. Validation was [2023-03-27, 2023-04-17) with K = 250 a day. The
  test window stayed locked and final evaluation stayed off.
- Reason and alternatives: the fixture round trip covers saving and loading on
  made-up data. The real run checks the whole packaged pipeline on inputs it
  hadn't seen, including the link from the logged model to the registered one.
  This replay makes no new claim about which feature group wins.
- Evidence: a local run logged the model, using the training code at a
  recorded commit. The local version `models:/packaged-pipeline-reload/1` was
  `READY` and resolved to that model's local artifact folder. The reread
  inputs matched all 101,190 validation rows in order. Probabilities and
  classes matched exactly, with a largest probability difference of 0. The fit
  caught 2,450 fraud orders at K, with average precision 0.3239542541.
- Impact: this shows #16 criterion 4 on the local registry. The
  [replay command](feature-pipeline.md#verify-a-real-local-fit-and-reload)
  repeats the check in a new store. D15-05 governs the #15 pair.

## D17-01 — Training-only class weighting

- Recorded: 2026-11-23. Updated: 2026-11-26. Accountable engineer: SpiralSky.
  Affected PBIs: #17, #13, #5, #14.
- Decision: keep `class_weight=None` as the default, and use the final
  estimator's `class_weight="balanced"` for the opt-in comparison. All four
  candidates in `models.py` support this parameter: logistic regression,
  histogram gradient boosting, random forest and extra trees. `balanced` gives
  each class a weight of n / (2 × class count), from the training labels. The
  values in `models.py`:

  | Candidate | `class_weight` default | Opt-in value |
  | --- | --- | --- |
  | `baseline_model` (logistic regression) | `None` | `"balanced"` |
  | `boosted_trees_model` (histogram gradient boosting) | `None` | `"balanced"` |
  | `random_forest_model` | `None` | `"balanced"` |
  | `extra_trees_model` | `None` | `"balanced"` |

  The harness scores the original validation orders at their natural fraud rate.
  See [D16-03](#d16-03--a-local-mlflow-run-satisfies-16-criterion-1-and-17-criterion-3)
  for the decision on using local MLflow evidence.
- Reason: logistic regression and histogram gradient boosting gave identical
  probabilities on a synthetic fixture with native balancing and with explicit
  balanced sample weights. The harness already logs the classifier parameter,
  and restores it when it clones the saved model for a replay. Leaving out the
  weighting keeps the existing fit. Explicit unit weights were dropped, since
  supplying them can change how seeded trees bin values.
- Alternatives: resampling changes the training rows. A fit adapter adds
  weight routing and saving logic that these candidates don't need.
- Scope: the weighting for production stays open. This comparison uses the
  frozen split, seed 0, and the product owner's assumed K = 250 a day from
  D5-01. The final holdout stays locked. See
  [training invocation](training.md#comparing-training-class-weights).

### Frozen validation comparison

The training window had 75,449 fraud labels among 721,354 orders. All eight
local MLflow runs scored the same 101,190 validation orders, 13,066 of them
fraud (12.91%), with 5,250 orders selected at K. For the four logistic
regression and boosted-tree runs, loading the artifact and replaying it
matched the logged fraud caught at K and average precision exactly. The random
forest and extra trees runs from 26 November used a throwaway local MLflow
store and weren't replayed.

For #17 criterion 2, weighting changes only the fit on training labels.
Validation keeps its original labels and natural fraud rate. The D6-01 access
rules and the separate final-evaluation switch keep the test split protected.
The [historical test totals from before the lock](time-split.md#frozen-windows-and-country-mix)
are descriptive: 15,584 fraud labels among 124,989 labelled orders (12.4683%).
The fraud rate of the protected test window is still unmeasured.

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

Balancing lowered fraud caught at K and average precision for both forest
families. Extra trees caught 74 more fraud orders at 2K. These results support
keeping the unweighted default while the production weighting stays open.

## D22-01 — Customer-history counts for the v2 candidate

- Recorded: 2026-11-26. Owner: SpiralSky, with Glowing6635 to review. Affected PBIs: #22, #15, #25, #16.
- Decision: SpiralSky's v2 candidate adds three counts to the boosted-trees
  model. `customer_history.customer_history_features` builds them for each
  customer, identified by `country_code` and `customer_id`:
  - `n_prior_orders`: labelled orders dated strictly before the order.
  - `n_prior_labelled_30d`: those dated more than 30 days before.
  - `n_prior_fraud_30d`: how many of those are fraud.

  The 30-day delay is `leakage.ASSUMED_LABEL_DELAY_DAYS`, the explicit-delay
  experiment that D4-04 allows. The customer ID stays out of the model (D4-02).
  Only the derived counts go in, so these three extend D4-01's four order
  columns. Orders without a customer ID get zeros.
- Reason: v1 ranks fraud mainly by country and payment method priors, and
  variants using only order columns didn't help. Offline on the validation
  window, refitted but not logged, the three counts raised fraud caught at K
  from 2893 to 3042 and average precision from 0.3716 to 0.4239. The two
  delayed counts alone reached 3042 and 0.4186. See
  [model-v2-diagnosis.md](model-v2-diagnosis.md).
- Alternatives: class weighting (D17-01) is a separate change. Calibrating per
  country can't add signal within a country. History without the delay would
  read labels not yet known at scoring time.
- Settled: the feature definitions, the strict-date rule, the assumed 30-day
  delay and the code.
- Open:
  1. Whether the team accepts v2 as a challenger. Owner: SpiralSky with
     Glowing6635.
  2. Logging the v2 run to MLflow, repeating the #15 review and adding the
     #25 candidate entry all need the team server.
  3. Operations hasn't confirmed the delay (D4-05).
  4. Scoring-time history from the batch and RDS readers (#20, #25) and the
     packaged model (#16) aren't built.
  5. The fit time against the 85 s #25 budget is unmeasured.

### D22-01 follow-up: package run

`train boosted-trees-v2` now fits v1 and v2 under one parent run, and
reproduces the offline result through the package: fraud caught at K = 250
rose from 2893 to 3042, and average precision from 0.3716 to 0.4239
([model-v2-run.md](model-v2-run.md)). Settled: the wiring and the local result.
Still open, as listed above: the team-server log, the #15 review and the
candidate entry for #25. The fit took about 1.6 s, so open item 5 now only
needs the timed run.

### D22-02 — Diagnostics logged by the shared harness

- Recorded: 2026-11-26. Owner: SpiralSky. Affected PBIs: #22, criterion 2.
- Decision: `training.train` logs the same diagnostics for every run, v1, v2
  and all other candidates, as MLflow table artifacts under `diagnostics/`
  (`diagnostics.py`): a precision-recall curve, a confusion matrix at K, and
  errors by country, payment method and order-value band. The bands are
  `[0,3)`, `[3,5)`, `[5,8)`, `[8,13)`, `[13,30)`, `[30,∞)` and `missing`, the
  ones in model-v2-diagnosis.md, listed in the `order_value_bands` tag.
- Reason: criterion 2 needs both versions to log the same evidence, and one
  code path keeps v1 and v2 comparable. The slices use the daily top-K
  selection, so they add up to `fraud_caught_at_k`.
- Alternatives: a separate logger for v2 only, which would drift from v1, and
  PNG figures. matplotlib is only a development dependency, and tables stay
  machine-readable. Payment slices list every method, not only those with at
  least 1,000 orders.
- Impact: runs upload five small extra artifacts. The precision-recall curve
  is thinned to 500 points.
- Settled: the table form, the bands and the thinning. Open: whether the team
  wants the figures drawn in a notebook, which needs the owner's approval of a
  preview.

## D22-03 — The order's country and training-only recency weighting

- Recorded: 2026-11-26. Updated: 2026-11-28. Owner: Glowing6635, with SpiralSky to review. Affected PBIs: #22, #15,
  #25. Amends D4-01 and D4-02, which keep `country_code` as a key only.
- Decision: version 2 of the boosted-trees candidate (#14, #142) gives the
  model the order's `country_code` as a fifth input, beside D4-01's four order
  columns. It also weights training rows by recency, with 14-day exponential
  decay: `0.5 ** (age_days / 14)` from the latest training `order_date`. The
  harness adds both only when asked, through `country_input=True` and
  `recency_half_life_days=14`, which `training.compare_country` and
  `uv run train boosted-trees-country` set. So v1, the baseline and every
  other candidate keep the four columns and equal training weights, and their
  logged runs still reproduce. Validation orders are never weighted. The
  customer table's `country_code` stays a key.
- Reason:
  1. **Country input.** Like D4-01's four columns, this rests on an
     **engineering assumption**, not Operations confirmation: the order's
     country is known when the order is placed, because it is the marketplace
     the order is placed in. Without it, v1 can't tell a risky order in
     Pakistan from the same order in the Philippines. Payment method can't
     stand in for country, since payment on delivery, 42% of all fraud, and
     credit card are used in all five countries. On the validation window,
     with K = 250 a day and seed 0, the Philippines, at 5.9% fraud, took 649
     of v1's 5,250 places, and v1 caught 83 fraud with them, a precision of
     0.13. Pakistan's precision was 0.68. Two changes using only the four
     columns caught less than v1's 2,893: native category splits caught 2,884,
     and 300 trees at learning rate 0.05 caught 2,876.
  2. **Recency weighting on training only.** The kickoff exploratory analysis
     (#3) found a sharp rise in fraud from mid-March 2023, concentrated in
     Pakistan, from 21.1% before 13 March to 38.1% from 13 March inside the
     training window, and Bangladesh, from 25.6% to 37.8%. The Philippines
     fell from 9.3% to 7.3%. Equal training weights average 4.5 months
     together and give too little weight to the current pattern. The
     half-life was chosen strictly inside the training window, with an inner
     holdout by time: train `[2022-11-12, 2023-03-06)`, inner validation
     `[2023-03-06, 2023-03-27)`, K = 250. Exponential decay raised fraud
     caught on the inner validation from 2,939 with equal weights, at AP
     0.4143, to 2,990 with a 30-day half-life, 3,031 with 21 days, and 3,058
     with 14 days, 119 more, at AP 0.4297. A 14-day half-life matches the two
     weeks after the rise, while keeping enough weight on earlier months.
- Validation ablation, on the frozen validation window with K = 250 a day,
  seed 0, 101,190 orders and 13,066 fraud:

| Variant | Fraud caught at K | Fraud caught at 2K | Average precision | Saved size |
| --- | ---: | ---: | ---: | ---: |
| v1: 4 order columns, equal weights | 2,893 | 4,370 | 0.3716 | 1.03 MB |
| v2a: + `country_code`, equal weights | 3,272 (+379) | 5,476 | 0.4663 | 1.04 MB |
| v2b: + `country_code` + 14-day recency | 3,403 (+510) | 5,550 | 0.4899 | 1.04 MB |

- Cost: under one shared K (D5-01), v2b gives the Philippines 35 places
  instead of v1's 649. One shared K favours Pakistan and Bangladesh, where
  fraud is densest. Malaysia and Thailand also get fewer places, at higher
  precision. Places, fraud caught and precision for v2b, with v1 for the
  Philippines:

  | Country | Places | Fraud caught | Precision |
  | --- | ---: | ---: | ---: |
  | Philippines, v1 | 649 | 83 | 0.13 |
  | Philippines | 35 | 14 | 0.40 |
  | Pakistan | 3,639 | 2,497 | 0.69 |
  | Bangladesh | 1,260 | 720 | 0.57 |
  | Malaysia | 175 | 95 | 0.54 |
  | Thailand | 141 | 77 | 0.55 |

  A 14-day half-life adapts faster to shifts, but if a short spike reverses,
  recent weights can overshoot until new batches arrive.
- Alternatives:
  - A K per country. This is outside #22, and D5-01 rejected it.
  - Customer-history counts (D22-01). These are SpiralSky's change for his own
    candidate, and depend on the unconfirmed customer linkage and 30-day label
    delay (D4-02, D4-04).
  - Extra engineered ratios and frequency encodings on the five
    placement-time columns. An offline validation caught 3,392 with them,
    below the simpler one-hot pipeline's 3,403.
- Scoring: `training.score_labelled_rows` passes `country_code` to any model
  fitted with it, so per-batch retraining (#25) can score v2 as the champion.
  Recency weights apply only during training, so scoring needs no extra inputs
  or date logic.
- Logged evidence, in the team MLflow `fraud-prediction` experiment, from a
  clean commit (`git_dirty=False`), as three child runs under one parent run:
  - `v1 order columns`: 2,893 caught at K, 4,370 at 2K, AP 0.3716, 1,034,178 bytes.
  - `v2 country input`: 3,272 caught at K, 5,476 at 2K, AP 0.4663, fitted in 8.39 s, 1,045,485 bytes.
  - `v2 country input + 14d recency`: 3,403 caught at K, 5,550 at 2K, AP 0.4899, fitted in 7.59 s, 1,046,058 bytes.
  - All three child runs have `champion_eligible=True`, and all five `diagnostics/` tables uploaded. Rerunning the third with `uv run train rerun <run id> --data-dir data` passed (`fraud_caught_at_k=3403`, `average_precision=0.48989026476714387`, `same_commit=True`, `reproduced=True`).
- Open: the `ModelSpec` fields for `country_input` and `recency_half_life_days`, and the `retrain.py` wiring, merged with PR #187 (#27). On 28 Nov 2026, `v2 country input + 14d recency` was promoted to v5 (`champion`) and `v2 country input` to v6 (`challenger`) in `fraud-candidate`. The `move_champion` rollback, from v5 to v6 and back to v5, and reloading `models:/fraud-candidate@champion` were both checked (`sample_proba=0.609803`). Joint acceptance in D22-04 replaced this on 29 Nov 2026.

## D22-04 — Joint preparation of combined v2 (country input, 14-day recency, and 30-day customer history)

- Settled: 2026-11-29. Owners: Glowing6635 and SpiralSky. Affected PBIs: #22, #15, #25, #23, #27, #33.
- Decision: prepare and evaluate the combined candidate for the #22 review and the #27 rehearsal. It joins D22-01's history counts (`n_prior_orders`, `n_prior_labelled_30d` and `n_prior_fraud_30d`, using `ASSUMED_LABEL_DELAY_DAYS = 30`) with D22-03's `country_code` input and 14-day recency weighting on training only. Meanwhile `fraud-candidate` v5 stays untouched as `champion`, and `config/final_test.toml` stays locked at v5 until both engineers confirm the champion, the scoring mode and the freeze commit.
- Reason: in the validation ablation, on the frozen #6 windows with K = 250 a day and seed 0, fraud caught rose from 3,403, a precision at 250 of 64.8% and AP 0.4899, to 3,625, a precision at 250 of 69.0%, AP 0.5367 and 5,933 at 2K. Training and building the history took about 15 s, and the model is about 1 MB. The strict 30-day label delay holds, and no test-window rows leak.
- Wiring: these four give identical history counts on the same sample orders:
  - `training.score_labelled_rows`.
  - `retrain.py`, with `ModelSpec.history=True`, `team_evaluation_inputs`, and champion scoring with `history_rows`.
  - `review_queue.py`, which looks up the customer history from the earlier analysis window inside `write_queue`.
  - `final_test.py`, which computes history with the strict delay in `_features`.
- Live review and rerun check, on 29 Nov 2026, from a clean commit (`git_dirty=False`), in the team MLflow `fraud-prediction` experiment:
  - Parent run: `HistGradientBoostingClassifier: v2 combined country, recency and history`.
  - Baseline child, `v2 country + 14d recency`: 3,403 caught at K, 5,550 at 2K, AP 0.4899.
  - Combined child, `v2 combined country + 14d recency + 30d history`: 3,625 caught at K, 5,933 at 2K, AP 0.5367, 1,055,608 bytes in the harness and 1,055,770 bytes as an artifact.
  - Rerunning the combined child with `uv run train rerun <run id> --data-dir data` passed (`fraud_caught_at_k=3625`, `average_precision=0.536712310436131`, `same_commit=True`, `reproduced=True`).
  - A read-only `uv run champion-pick --k 250` ranked it first. `fraud-candidate@champion` stayed at v5, with v6 as `@challenger`, pending the joint review.
  - Scoring gives the same history in all three places: `training.score_labelled_rows`, `final_test._features` and `review_queue`. This was checked in `test_customer_history.py` and on 5 live validation orders dated 2023-04-09, whose non-zero 30-day counts matched exactly.
- Pick and registration, 29 Nov 2026: SpiralSky chose the combined child over v5, since it caught 222 more frauds at K and had the better AP in the same comparison. Its logged model was registered as `fraud-candidate` v7 (`READY`) with no alias, and the aliases read back unchanged: `champion` is v5 and `challenger` is v6. The scoring mode is `as_trained`, and the freeze commit is the clean commit of the rerun above. `config/final_test.toml` still names v5 and `config/time_split.toml` is still locked, so #23 waits for SpiralSky's explicit go-ahead and a commit that changes the version to `7`.
- The daily review queue never reads `is_fraud` for the order it ranks. A model that uses customer history, such as v7, also reads `is_fraud` for the same customer's earlier orders, but only labels more than 30 days older than the scored order (D22-01). So the rule that scoring never reads the order's own label still holds. The test with a login that can't read `is_fraud` covers v5, and `test_write_queue_computes_delayed_customer_history` covers the history lookup.

## D24-01: The rehearsal reset refuses by name, not by a list of team resources

- Recorded: 2026-11-24. Owner: SpiralSky. Affected PBIs: #24 (criterion 2).
- Decision: `rehearsal-reset` runs only when the database name and the MLflow experiment name, both #2 settings, start with `rehearsal` and differ from `TEAM_DB_NAME` and `TEAM_MLFLOW_EXPERIMENT_NAME` when those are set. Database names are compared ignoring case. The live wrapper runs the same check with the effective #2 settings before it opens network access or runs any SQL.
- Reason: a required prefix fails safe if the team variable is forgotten, and the team-name check catches a copy of team resources that has a rehearsal name.

## D24-02: Bind both rehearsal readers to the selected database

- Recorded 2026-11-28. Owner: SpiralSky. Affects criterion 1 of #24, on draft
  PR #160.
- Settled: keep the #2 selection of the approved RDS target and the
  `rehearsal` schema, together with the `rehearsal` MLflow experiment that the
  process selects. Keep the saved team MLflow selection. Use the two existing
  personal read-only receipts, from logins that can only run SELECT, as
  evidence for that database.
- Provenance: an earlier draft recorded the dated effective configuration, but
  left open which endpoint the second receipt was bound to. The verified
  original relay from the owner supplied the endpoint, and it matched that #2
  host in a local comparison. The RDS match at 00:24 UTC, the 27 November port
  inventory and the logged-in lookup of the active experiment at 17:19 UTC
  still supply the infrastructure evidence. The
  [evidence map for rehearsal access](rehearsal-batches.md#ac1--rehearsal-configuration-and-reader-access)
  records the receipt and processing times separately.
- Alternatives and impact: asking the teammate to confirm the endpoint again,
  or to repeat the SELECT, would duplicate evidence for this target. Waiting
  for a fresh RDS lookup would delay the correction after the earlier attempt
  exited with code 254. The dated evidence supports the recorded target and
  the historical reader access. Changing the target would mean binding both
  readers to the newly selected database.
- Owner decision: no new target or credential choice is pending. The draft
  still needs its feature review.

## D34-01 — Criterion for reading the model-versus-rule result

- Recorded: 2026-11-23, before any #34 comparison or formal scoring on the test
  window. Accountable engineer: SpiralSky. Affected PBIs: #34 (first checklist
  item), #18, #23, #5, #30. Status: **a reading rule decided before the
  result, not a finding.** It claims no result and picks no champion.
- Chronology: the test window is not an untouched holdout. The notebook's
  exploratory analysis covered the whole extract before the test lock, so
  test-window rows were seen then
  ([D6-01](#d6-01--frozen-retrospective-windows-and-protected-exposure),
  [time-split.md](time-split.md#evidence-and-notebook-provenance)). The claim
  here is narrower: no model or rule had been formally scored on the test
  window for #34. This entry doesn't say whether any earlier comparison
  exists. The run records must show the earlier comparisons, and the report
  states how many there were from those records.
- Scope: this entry fixes how the #34 numbers will be read. It is separate
  from the #23 commit that freezes K, X and the loyal definition, and from
  #23's record of whether the champion is used as trained or refit. Neither is
  decided here. The comparison method, K and the loyal definition come from
  #18, #5 and #23.
- Measures read: the two differences in #34, model minus rule, each taken at a
  matched number of flags per #5 selection group. The matched number is the
  rule's count where the rule flags fewer than K, and K otherwise, as #18
  defines.
  1. **Fraud exposure identified, in SGD**: the sum of `order_value` over
     flagged fraud orders. It is not savings or prevented loss.
  2. **Distinct loyal customers wrongly flagged**: customers, not orders.
     Within one bootstrap draw, a customer counts once however many of their
     orders were flagged. See Intervals for customers drawn more than once.

  The number of fraud orders in the window is reported beside them as context.
  It is not a third difference.
- Favourable direction: the model is favourable when exposure identified is
  higher and loyal customers wrongly flagged is lower. So a favourable first
  difference is positive and a favourable second difference is negative. The
  two are never added up or converted into each other.
- Intervals: each difference gets a 95% interval from 1,000 bootstrap
  resamples of customers, with the seed logged in the run record as #34
  requires. The interval runs from the 2.5th to the 97.5th percentile of the
  resampled differences, an assumption, since the issue doesn't name the
  interval type. Resampling is over customers, with the flagged selection held
  fixed, so one customer's orders stay together. A customer drawn m times
  counts m times on both measures: their exposure m times, and, if they are a
  loyal customer the policy flagged, once per draw. Each resample is applied
  to both the rule and the model, so both differences use the same draws.

  Worked example by hand, with made-up numbers: four customers, A, B, C and D.
  Under the rule, A has 2 flagged orders with fraud exposure of SGD 100 and is
  loyal and flagged, and B is loyal and flagged with exposure 0. Under the
  model, A is loyal and flagged with exposure 0, and B has exposure of SGD 50
  and is not a loyal customer flagged. C and D are never flagged. Draw A, A,
  B, B. Rule exposure is 200 and model exposure 100, a difference of -100.
  Rule loyal flagged is 2 + 2 = 4 and model 2, a difference of -2. Counting
  distinct customers over the whole resample would give 2 and 1, a difference
  of -1, which is not used. An interval that includes 0 is reported as "no
  difference was shown on that measure", never as "equal" or "no effect".
- Interval assumption for the mock stage, set on 2026-11-24 before final
  scoring: linked customers are keyed by country code and customer ID.
  Flagged fraud without a linked customer still adds its full order value to
  exposure. Its contribution is shown separately and held fixed in the
  resamples, since how it clusters by customer is unknown. So the interval
  doesn't measure uncertainty from unlinked orders. Don't count unlinked
  orders as distinct loyal customers. With no linked customers, report the
  point estimates without a bootstrap interval. Confirm this treatment with
  the #34 reviewer before the final report. Synthetic checks are not final
  comparison runs.
- Reading the outcomes:
  - Both differences favourable, and both intervals exclude 0: the model is
    shown to be better on both measures in this window.
  - One favourable with its interval excluding 0, and the other including 0:
    report a gain on one measure and no difference shown on the other. Don't
    describe this as an overall improvement.
  - Any interval that excludes 0 in the unfavourable direction: report it as a
    cost of the model on that measure, whatever the other measure shows.
  - Both intervals include 0: no difference was shown on either measure.
  - One favourable and one unfavourable, both excluding 0: a trade-off. The
    report states both and gives no combined verdict. No SGD value is put on a
    loyal customer or on a review.
- Context kept out of the decision: the model at K, shown where the rule flags
  fewer than K, is displayed beside the matched comparison. It informs, and no
  verdict is drawn from it. The capacity chart, showing fraud caught by count
  and by SGD exposure across capacities, is also context. Only the matched
  differences above are read against this rule.
- Reason: a reading rule written before the result stops the reading being
  chosen to suit it. Reporting the two measures separately answers the
  analyst's question about money and loyal customers, without inventing an
  exchange rate nobody has supplied. Treating an interval that includes 0 as
  "no difference shown" follows #34 and avoids claiming equivalence.
- Alternatives considered:
  - A single combined SGD score. Rejected, since the cost of wrongly flagging
    a loyal customer isn't supplied.
  - A minimum worthwhile difference. Rejected for the same reason, so no
    margin is set.
  - Adjusting the two intervals for testing two measures. Not applied, since
    #34 asks for each 95% interval as stated. The report will note that two
    measures are read.
  - Recommending a switch based on the result. Rejected, since the decision
    stays with the Trust & Safety analyst, and this report only informs it.
- Implications: the result can't be read as savings, as a count of orders
  instead of customers, or as a champion choice. The report also states the
  #30 assumptions on label meaning, completeness and delay, that review costs
  are left out, and how many test-window comparisons were made before the
  final one, taken from the run records. Those statements belong to the
  report, not to this entry.
- Reproduction convention, recorded before final scoring: seed 34, chosen in
  advance from the PBI number, with 1,000 paired draws of customers. The
  report and the receipt log it. Keep both with the authorised run record.
- Score export contract: the SGD measure needs a checked, finite order amount
  for every order, since different capacities can select different orders. A
  genuine zero is valid. The [CSV contract](impact-report.md#csv-and-report)
  records the amount and provenance checks for the scored export from #23.
- Open question: whether the rule or the loyal definition changes. Trust &
  Safety owns X, and the product owner owns the assumptions. A change reopens
  #23's freeze and #18's comparison, and this rule is read again then.
- Sources: [#34](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/34),
  [#18](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/18),
  [#23](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/23),
  [#5](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/5),
  [#30](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/30),
  [D6-01](#d6-01--frozen-retrospective-windows-and-protected-exposure) and
  [time-split.md](time-split.md), checked 2026-11-23. No code was added or
  run, and no test-window data was read for this entry.

## D18-01 — Baseline rule, account age, loyalty and the threshold selection procedure

- Recorded: 2026-11-23. Accountable engineer: SpiralSky. Affected PBIs: #18
  (criteria 1 to 3), with inputs to #5, #15 and #125. No value was fitted, no
  order value was examined, and no model or rule was scored for this entry.
- Settled:
  1. The rule is `order_value > X`, strictly, and an account age under one
     day, that is, age 0. Unusable inputs never flag, and are counted by
     status.
  2. Account age is the number of calendar days between `order_date` and the
     date part of `first_order_datetime`. This is an exception to D4-02, since
     today's rule already uses that field.
  3. A loyal order has at least 2 distinct orders from the same country and
     customer on strictly earlier calendar dates. `unknown` is kept separate
     from `not_loyal`, and loyalty is used only for reporting.
  4. X is chosen by the procedure set in advance in
     [the threshold protocol](baseline-rule.md#threshold-x-candidate-grid-and-selection-protocol):
     a grid of 50, 100, 200, 500, 1000 and 2000 SGD, fitted on the frozen
     D6-01 validation window only, with the objective and tie-breaks written
     there.
- Source of X: line 135 of `spec.txt` gives only the symbol X. D18-04 records
  why the deployed value is unavailable and why the reported X is a proxy
  tuned on validation.
- Provenance: using `first_order_datetime` for age only, and not for loyalty,
  was fixed in the commit that froze the definitions, before any result.
- Reason: fixing the grid, the objective and the loyal count before any
  results stops the baseline or the loyal group being tuned after seeing
  outcomes. The age and loyalty definitions follow the data limits in D4-02 to
  D4-04.
- Alternatives not taken:
  - Age in elapsed hours, since clock times are unconfirmed.
  - `num_orders_last_50days` or `first_order_datetime` as evidence of
    loyalty, since D4-02 withholds both.
  - A loyal count of 1, since a single earlier order could be a failed first
    attempt.
  - A grid or X chosen after seeing results.
- Impact: the rule is a labelled proxy baseline. Loyalty is cut off at the
  start of the history on 2022-11-12, which is a stated limit. The loyal count
  of 2 is a project assumption, which Operations may replace with a new dated
  entry before results.
- Capacity and grouping: D5-01 fixes K = 250 orders a day as a product owner
  assumption. The #148 evaluator also supports groups by day and country, for
  capacities per country.
- Outcome: the earlier coarse grid, set in advance, selected X = 50 SGD, with a
  5 to 5 tie at 7 matched flags. D18-03 records the run. D18-04 adopts the
  later result from training quantiles as the #18 baseline. There was no
  final-test evaluation for this decision. Champion selection stays under #15.
- Code and checks: `rules.py`, `loyalty.py`, `test_rules.py`, `test_loyalty.py`.
  The rule and loyalty reference is in [baseline-rule.md](baseline-rule.md).

## D18-02 — Matching rule and model flags per group

- Recorded: 2026-11-24. Accountable engineer: SpiralSky. Affected PBIs: #18
  (criteria 4 to 6). No real data was scored for this entry.
- Settled: in each #5 selection group, the rule's flags are ranked by
  `order_value`, with ties broken by `country_code` and then `order_id`, and
  cut at K. The model is cut to the rule's resulting count and also shown at
  K. "Beats the rule" means strictly more fraud caught at the matched count. X
  is fitted on the D6-01 validation window with the D18-01 grid and objective.
  K is 250 a day (D5-01), so if K changes the comparison is rerun. A group with
  no rule flags gets no matched model flags.
- Code and checks: `rule_comparison.py`, `test_rule_comparison.py`.

## D18-03 — Post-hoc replacement grid for the proxy threshold X

- Recorded: 2026-11-24, **after** the first real comparison and before any
  rerun. Accountable engineer: SpiralSky. Approved by the owner as option B.
  The owner is also asking Trust & Safety for the real X. Affected PBI: #18
  criterion 1.
- Why: the D18-01 grid of 50 to 2000 SGD was fixed before any order value was
  examined. The first real run, on the validation window with K = 250 and the
  #152 boosted-trees scores, showed that the grid sits almost entirely above
  the order values. The rule flagged 7 orders at X = 50 and none at X = 100 or
  more, and the matched comparison was a 5 to 5 tie at 7 flags. That result is
  kept and reported as the original.
- Settled: the second grid is the training window's `order_value` quantiles
  0.90, 0.95, 0.99, 0.995, 0.999 and 0.9999. They are computed on the training
  window `[2022-11-12, 2023-03-27)` only, from all its cleaned orders with no
  labels and no validation rows, rounded to 2 decimals with duplicates
  removed. Selection is unchanged: the D18-01 objective and tie-breaks, fitted
  on the validation window, with K = 250 from D5-01. The grid rule was written
  here before the values were computed, so the quantile list isn't tuned to
  results.
- Outcome: the **post-hoc proxy, tuned on validation**, selected
  X = 13.36 SGD. At 132 matched flags, the rule caught 73 fraud orders and the
  #152 boosted-trees candidate caught 102. D18-04 adopts the proxy. The
  earlier D18-01 coarse-grid result stays in the record.
- Limit: this grid was still chosen after seeing the first one fail, and it is
  fitted on the same validation window that scores the comparison. So it
  favours the rule, and a model win would be conservative.

## D18-04 — The proxy rule is final: no deployed threshold or capacity source exists

- Recorded: 2026-11-24. Accountable engineer: SpiralSky. The product owner
  clarified where the threshold and capacity come from. Affected PBIs: #18
  (criterion 1), and #5 and D5-01 for K.
- Settled: Trust & Safety is a role described in the project brief, not a team
  that can be asked, so the deployed X and the real review capacity can't be
  obtained. The active #18 rule uses the D18-03 proxy X = 13.36 SGD, tuned on
  validation. At 132 matched flags, the rule caught 73 fraud orders and the
  #152 boosted-trees candidate caught 102.
  K = 250 orders a day (D5-01) stays a product owner assumption.
- Replaces: the earlier expectation of a confirmed deployed threshold or
  review capacity. D18-01 keeps the earlier coarse-grid result, set in
  advance, at X = 50 SGD, with a 5 to 5 tie at 7 matched flags.

## D18-05 — Report input handling and champion evidence

- Recorded: 2026-11-24. Accountable engineer: SpiralSky. Affected PBI: #18.
- Settled: the report parses customers' first-order timestamps with the
  existing parser, which handles bad rows safely. It keeps the original text
  for telling links apart and for age diagnostics. Keys in the score CSV are
  read as plain text, and matched scores are checked separately as finite
  numbers. An empty labelled validation cohort stops the report before any
  threshold fit or verdict, even when X is supplied.
- Reason and alternatives: guessing nulls in score keys would drop literal IDs
  such as `NA`. Dropping customers whose dates fall outside the parser's range
  would also throw away link and loyalty evidence. Changing the shared cleaner
  would affect other PBIs. Reporting a comparison on zero labelled rows would
  produce a threshold or verdict with no observations behind it.
- Impact: the affected dates give unusable ages in #18, and the orders can
  still be evaluated for model scoring. The protected D6-01 windows, the
  D18-01 age and loyalty rules, the D5-01 product owner K and both frozen
  grids stay in force. The standalone report names the D18-01 grid set in
  advance and the post-hoc D18-03 grid adopted in D18-04.
- Follow-up: [D18-08](#d18-08--verify-the-registered-score-pairs-before-finalizing-18)
  traces the validation scores to the pinned champion in the protected team
  registry for criteria 4 to 6. The #152 candidate results document the proxy
  comparison. The report uses the shared #5 selector from #168 for the rule
  cut, the matched model cut and the model at K.
- The #5 owner owns the change to the public selector. The recorded delivery
  order was to route #157 after #165, and to keep `user/spiralsky` for #99
  until that delivery cleared. SpiralSky is responsible for routing #157.

## D18-06 — Champion validation scores are an offline re-score

- Recorded: 2026-11-26. Accountable engineer: SpiralSky. Affected PBI: #18
  (criteria 4 to 6).
- Settled: no row-level score file from the champion's run exists in the local
  MLflow store, since `mlruns` holds only two test models, and the team server
  can't be reached offline. So `uv run champion-scores` refits the champion's
  `boosted_trees_model` recipe, with seed 0, K = 250 and the frozen windows,
  on the local base CSVs, and scores the validation window. It is a
  **re-score, not the original artifact**. Each row carries
  `artifact_kind = re-score`, the champion run ID, `fraud-candidate` v1, the
  three dataset hashes and the code commit. It reproduces the champion record
  exactly: 2893 fraud caught at K and AP 0.3716, over 101190 validation
  orders. A second run gives a byte-identical file.
- Evidence: the file `output/champion-validation-scores.csv`, which is
  untracked and derived from the data. `rule-report --scores` reads it
  unchanged with `--k 250 --grid training-quantiles`. The rule, at
  X = 13.36 SGD, caught 73 in 132 flags. The model caught 102 at the matched
  132 flags, and 2893 at K.
- Alternatives: keep criteria 4 to 6 pending until the registered model or its
  original scores are pulled from the team server. Reproducing the totals was
  judged enough to trace the scores, with the limit stated here.
- At the time of the re-score, the #15 owner was responsible for checking,
  with the team registry operator, that the rows match the registry, using
  X = 13.36 and K = 250. See the 28 November follow-up in
  [D18-07](#d18-07--18-outcome-criteria-status-and-score-file-key-check).

## D18-07 — #18 outcome, criteria status and score-file key check

- Recorded: 2026-11-26. Accountable engineer: SpiralSky. Affected PBI: #18.
- Settled: the #18 comparison on the champion re-score (D18-06) is reported in
  [baseline-rule.md](baseline-rule.md#result-rule-versus-the-15-champion-re-score-validation-window).
  At 132 matched flags the model caught 102 fraud orders against the rule's
  73, so the target of criterion 6 is met. The report also states that the
  rule identified more fraud exposure, 1,646.24 against 625.36 SGD, and that
  the model had 6 false flags on loyal orders against 0 for the rule. The
  evidence for each criterion is in [baseline-rule.md](baseline-rule.md).
  `rule-report` now stops with a clear message when the scores file repeats a
  `(country_code, order_id)` key, instead of failing with a pandas merge error.
- Reason: reporting exposure and loyal flags next to the win keeps the "model
  is better" claim honest. Failing early on duplicate keys stops an ambiguous
  score being picked without notice.
- Alternatives not taken: dropping duplicate keys, which hides a defect in the
  input, and claiming the exposure result as a model win.
- Follow-up on 2026-11-28 ([PR #171](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/pull/171)):
  the protected replay matched all 101,190 ordered scores and 15 aggregate
  values. A later lookup in the shared trial couldn't resolve the required
  binding at the time. D18-08 records the rebind in the retained trial and the
  team metadata readback that confirmed the historical v1 binding.
- Accepted on 2026-11-28 by the product owner: use the proxy X = 13.36 SGD,
  which is explicitly tuned on validation, and the assumed daily K = 250 for
  criteria 1 and 4. The deployed threshold and capacity were unavailable
  (D18-04). The registered score evidence and the current team binding are in
  [D18-08](#d18-08--verify-the-registered-score-pairs-before-finalizing-18).

## D18-08 — Verify the registered score pairs before finalizing #18

- Recorded: 2026-11-27. Accountable engineer: SpiralSky. Affected PBI: #18
  (criteria 4 to 6).
- Settled: compare the original D18-06 re-score with validation scores from
  the exact registered artifact. Use the literal `(country_code, order_id)`
  keys, the same export order, and the absolute tolerance already used for
  probability checks (`atol=1e-12`, `rtol=0`). The
  [read-only recipe](baseline-rule.md#verify-the-exact-registered-champions-validation-scores)
  records file digests, counts and the result without publishing rows.
- Reason and alternatives: matching totals can hide changed keys or scores.
  Comparing raw CSV bytes alone would also reject a different number format or
  provenance column. Loading the saved champion without refitting ties the
  comparison to the deployed model's parameters, while a fresh fit would only
  show that the recipe can be reproduced. Keyed scores plus a replay of the
  report at a fixed X test both the scorer and the result at the selection
  cut-off.
- Evidence on 2026-11-28: the fixed-X replay at the reviewed commit reproduced
  all 15 D18-07 values. The frozen snapshot and the D18-06 digests matched. The
  original re-score covered exactly 101,190 unique validation keys in export
  order, all with finite scores.
- Protected registry replay on 2026-11-28 from 02:55 to 02:57 UTC: the
  authorised read-only proxy to the team registry resolved READY
  `fraud-candidate` v1 (`champion`), through the champion run's
  `runs:/.../model` source, to that run's only logged model, in experiment 2.
  The worker downloaded the pinned bundle and scored it locally without a
  refit. The source run's parameters, the frozen input digests, the artifact
  manifest and the alias recheck passed. The locked verifier passed for all
  101,190 unique literal keys in their original order, with exactly equal
  probabilities on every row, a largest absolute difference of 0. The locked
  replay of the registered scores at SGD 13.36 and K = 250 reproduced all 15
  D18-07 comparison values on the frozen validation window.
- Approved trial registry replay on 2026-11-28 at 05:03:37Z: registration
  recorded READY `fraud-candidate` v1 as `champion`, from the champion's
  source run. Scoring the downloaded numeric v1 package matched all 101,190
  finite probabilities exactly on the same ordered literal keys, a largest
  absolute difference of 0. The registered-score export had the same SHA-256
  digest as the protected replay above. The fixed-X report finished and
  reproduced all 15 values in the
  [comparison table](baseline-rule.md#result-rule-versus-the-15-champion-re-score-validation-window).
- Earlier trial provenance: in the first replay, the final rebind of source
  and package was refused a connection after the report, as the tunnel closed.
  A separate read at 05:04:21Z confirmed the aliases and tags.
- Retained trial registry rebind on 2026-11-28 from 05:28 to 05:31 UTC: both
  downloads of the numeric `fraud-candidate` v1, before scoring and after the
  report, matched all five approved files (1,032,894 bytes) and loaded the
  pipeline. Logged-in reads in experiment 2 tied the registry run to the
  trial's logged model, by matching both the registry source and the download
  URI to the model's exact artifact URI. The optional registry `model_id` was
  absent. The logged-in readback also confirmed the pinned champion source run
  and source logged model recorded above. Both checks confirmed READY
  `champion` v1 and READY `challenger` v2, with `previous` tags 2 and 1.
- Retained trial parity: all 101,190 ordered D18-06 keys and scores matched,
  with a largest absolute difference of 0. The registered-score export matched
  the protected replay's SHA-256 digest above. The report reproduced all 15
  D18-07 aggregate values with the frozen X = 13.36 SGD and K = 250 orders a
  day across all countries.
- Retained team metadata from 2026-11-28 at 15:50:26 UTC: the logged-in
  readback in `laneA-live`, experiment 2, confirmed `fraud-candidate`
  `champion` v1 as READY, with the champion's source run and its historical
  `runs:/.../model` registry source. That run's exact logged model was
  `LOGGED_MODEL_READY`. For historical v1, the registry source and download
  pair didn't meet the newer test for an exact logged model. The readback
  checked metadata only. Artifact and scoring evidence for the same
  historical binding comes from the protected replay at 02:55 to 02:57 UTC.
- Decision update on 2026-11-28, accountable engineer SpiralSky: use the
  approved Sprint 2 HistGB champion for #18. The team metadata matches the
  version, run and historical source used in the protected replay, which
  matched all 101,190 ordered probabilities exactly and reproduced all 15
  aggregate values. #22's possible successor belongs to a separate model
  review.
- Impact and limits: the readback settles the open check of the current
  binding for criterion 4. The replay and report support criteria 4 to 6 on
  the frozen validation window, at the labelled proxy X = 13.36 SGD and the
  assumed K = 250 a day accepted in
  [D18-07](#d18-07--18-outcome-criteria-status-and-score-file-key-check).
  Criterion 3 uses observed orders on earlier dates and customer linkage
  worked out after the fact. Whether the linkage is available at scoring time
  stays unconfirmed
  ([D4-02](#d4-02--individual-customer-timing-gaps-and-snapshot-scope)).
  This update covers validation only. The holdout stayed locked. Release and
  the separate [#15 registry workflow](#d15-05--local-rehearsal-requires-the-original-packages)
  still need their own evidence and review.
- Alternative if the accepted champion binding changes: pin the accepted
  artifact, and repeat the score parity check and the report for criteria 4
  to 6. Regenerate the report if the loyalty definition changes.

## D23-01: The final test-window scoring is frozen by a commit and runs once

- Recorded: 2026-11-26. Accountable engineer: Glowing6635. Affected PBIs: #23,
  #25 (release mode). No test-window row was read for this entry.
- Decision: `uv run final-test` scores the model version and rule settings in
  `config/final_test.toml` on the D6-01 test window. That file holds K, X, the
  loyal count, and whether the model is scored as trained or refit on training
  plus validation rows. It runs only from a clean git tree, with K and the
  loyal count equal to the code's, and with `final_evaluation_enabled = true`.
  Test rows come from the base CSV files through the `final_evaluation` route.
  Every check that reads no test row runs first. The run tagged
  `final_test = true` is created just before the first test row is read. Any
  earlier run with that tag in the MLflow store, in any experiment, failed or
  deleted runs included, stops a second attempt.
- Reason: a commit records the frozen values and the as-trained or refit
  choice before any test result exists. Counting a failed attempt stops a
  crash after the test rows were seen from turning into a quiet second try.
  Creating the tagged run late lets a mistake found before then be fixed. The
  CSV files are what the champion and the rule were fitted on, and the rule
  needs customers' first-order dates and loyalty history.
- Alternatives not taken:
  - Reading test rows from RDS, which needs the live server and adds a second
    source.
  - Using the moving `champion` alias, since the file names a version.
  - An override flag for a second run. A rerun needs a new entry here saying
    why, and then the old run's `final_test` tag changed by hand.
- Limit: "once" holds within one MLflow store, so the real run goes only to
  the team's server ([final-test.md](final-test.md)).

## D23-02: v7 was scored once on the test window

- Recorded: 2026-11-30. The run finished at 16:01:57 UTC on 29 Nov, which is 00:01:57 SGT on 30 Nov. Accountable engineer: Glowing6635, with SpiralSky's go-ahead. Affected PBIs: #23, #25, #34.
- Decision: `fraud-candidate` v7 was scored once, as trained, on the test window from 2023-04-17 to 2023-05-11, with K = 250 and the rule threshold X = 13.36 SGD. It ran from a commit that only turns on `final_evaluation_enabled`, on top of the freeze commit. The freeze commit's only change was the pinned model version in `config/final_test.toml`, from v5 to v7. The logged run is the only run tagged `final_test` in the team store. The next commit turns the setting off again, so ordinary reads leave the test window out.
- Result: at K the model caught 3,199 of the 15,584 fraud orders among 124,989 orders, with precision 0.533 and recall 0.205. At 2K it caught 5,829, and the average precision over the window was 0.412. The rule flagged 154 orders and caught 91. The model at the same number of flags caught 112, so it beat the rule. These are the numbers to report, and scoring again needs a new entry here that says why.
- Reason: the model, the mode, K and X were frozen in the freeze commit before the run, and nothing was changed after the result.
- The scores for #34 were exported to a private folder outside the repository, and the run records the file's SHA-256 digest. The file stays out of the repository. The `champion` alias is still on v5 and v7 has no alias, so the registry didn't change.
