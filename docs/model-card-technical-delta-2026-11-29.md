# PBI #35 technical facts and citation sheet — 29 November 2026

For SpiralSky’s update to the [aggregate-only provisional card][card]. The
Steward GitHub snapshot generated at 10:51 UTC on 29 November shows #18 closed
and #15, #22, #23, #27, #29, #30, #34 and #35 open. Glowing6635’s published
PR #189 head `9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0` records the selection,
registration and repeat timings. The measurements below cover validation and
rehearsal. [PR #189][189], [D22-04][combined], [rehearsal log][rehearsal].

## Status correction and model identity

- **#18 closure and historical binding.** The pending-review text at card
  lines 52–54 in local draft `04d2b02` is stale. PR #186 merged into dev at
  `ab1ad26e`. The closure receipt records SpiralSky’s confirmation of the
  Sprint 2 HistGB v1 for #18 on 29 November and completed closure at
  04:49:43 UTC. The current issue has all six criteria checked, including AC4,
  and #123–#125 are closed.
  D18-08 records exact parity on all 101,190 ordered validation scores and
  reproduction of all 15 aggregates. A separate team-registry metadata
  readback at 15:50:26 UTC on 28 November confirmed READY v1 and its historical
  source. That readback covered metadata only, and the historical URI failed
  the newer exact logged-model source/download check. The protected replay
  supplied the scoring evidence for the historical binding.
  [Local draft][card], [merge][merge], [D18-08][d18], [#18][18].
- **Historical v1.** The Sprint 2 histogram gradient boosting artifact
  `fraud-candidate` v1 came from run `9c3a59771cf8499d92972f5c7873e280`,
  historical source `runs:/9c3a59771cf8499d92972f5c7873e280/model` and
  logged model `m-34712ed5add845fe838835bd2107ec47`. The 26 November
  read-only #15 rerun elected that run on validation. The 27 November
  acting-analyst approval named Extra Trees as challenger under the D15-03
  size ceiling. Team registry and rollback evidence for that elected pair
  remains outstanding in the #15 review record. [Run comparison][rerun],
  [model review][review], [D18-08][d18], [#15][15].
- **Historical v5 promotion.** D22-03 records that on 28 November the v2 recipe
  with order country and a 14-day training-weight half-life was promoted to
  `fraud-candidate` v5 from run `b2bd3d5fa09c40eb8a0dc25494615377`, fitted at
  commit `7311e9c4a372b3663148899a4225ad7db3adafa6`. It caught 3,403 at K and
  5,550 at 2K, with average precision (AP) 0.4899 on validation. The report
  records v6 as challenger and a rollback to v5 with a verified reload.
  [D22-03 recipe and results][d22], [registry report][v5].
- **D22-04 combined validation comparison.** The 29 November comparison used
  the frozen #6 validation window at K = 250/day and seed 0, at clean
  commit `aeb5f6c31f90650c1f460f8e36a507da696e8893` under team MLflow parent
  `e9ad83378d174999a9b132fa2a44c7f6`. Its country-plus-recency baseline child
  `88a2a587ffe34d5980c739f6d10f57a9` is a separate run from the v5 source
  and reports the same 3,403 at K, 5,550 at 2K and AP 0.4899. The combined
  child `319d13f11eb246e5b5ff625589d356fd` adds customer-history counts
  and reports 3,625 at K, 5,933 at 2K and AP 0.5367. Its logged model
  is `m-0fd928a247ea4369a3feb9d16215bbcd`. D22-04 records a
  successful same-commit rerun and first place in a read-only validation
  ranking. The combined child caught 222 more at K and 383 more at 2K than
  the baseline in that comparison. [D22-04][combined], [#22][22].
- **Selected and registered v7.** D22-04 records SpiralSky’s 29 November
  selection of the combined child. It reports registration as unaliased
  `fraud-candidate` v7, status `READY`, with source
  `models:/m-0fd928a247ea4369a3feb9d16215bbcd`. It names `as_trained` and
  freeze commit `aeb5f6c31f90650c1f460f8e36a507da696e8893`, the same commit
  used for the validation run. The published registration entry reports an
  unchanged alias readback of `champion` at v5 and `challenger` at v6.
  Current live metadata and artifact loading remain unverified here.
  [D22-04 pick and registration][pick], [freeze commit][freeze], [PR #189][189].
- **Frozen holdout and final comparison pending.** In the same published
  tree, `config/final_test.toml` still names v5 with `as_trained`, K = 250,
  X = SGD 13.36 and two prior orders. The time-split setting keeps the test
  lock on and the final evaluation route disabled. #23 awaits SpiralSky’s
  explicit go-ahead and a committed switch to numeric v7 with the final
  evaluation settings frozen before the one-shot run. Its run must identify
  the artifact actually scored and the effective settings freeze. The
  same-run #34 comparison and impact results follow #23.
  [D22-04 pick and registration][pick], [current settings][settings],
  [test lock][lock], [D23-01][d23], [#23 run procedure][procedure], [#34][34].

## Intended use, period and validation (AC1)

Rank SP-buy orders at placement for manual Trust & Safety review before
shipping, with a single daily quota shared across countries. The primary
measure sums labelled fraud orders caught in each date’s top K. Maximum
catchable at K sums the smaller of daily K and that date’s labelled fraud
count. Precision uses flags as the denominator and recall uses labelled fraud.
[D4-01][timing], [D5-01][capacity], [card][card].

D6-01 fixes the half-open order-date windows: training
`[2022-11-12, 2023-03-27)`, validation `[2023-03-27, 2023-04-17)` and
final evaluation `[2023-04-17, 2023-05-11)`. Under the selected
`as_trained` mode, v7 is to be scored using its fit from before the validation
window. The actual fit span and split provenance still need to be verified
for the artifact used in #23. [D6-01][split], [D22-04 pick and registration][pick],
[#23 run procedure][procedure].

| Historical v1 validation selection at K = 250/day | Flags | Labelled fraud caught | Fraud exposure identified (SGD) |
| --- | ---: | ---: | ---: |
| Proxy rule capped daily | 132 | 73 | 1,646.24 |
| Model matched to each day’s capped rule flag count | 132 | 102 | 625.36 |
| Model at full K | 5,250 | 2,893 | 33,650.06 |

The full-K model had 55.1% precision and 5,250 was the maximum catchable.
The historical run’s average precision was 0.3716. [Run comparison][rerun].
At the same review load it caught 29 more fraud orders and identified SGD
1,020.88 less exposure. That exposure measures order value flagged among
labelled fraud, with no evidence of savings. X = SGD 13.36 was tuned on this
same validation window. The proxy requires order value strictly above X and
account age zero calendar days. The approved notebook table gives the fresh-fit
comparison. The later D18-08 evidence establishes historical v1 exact score
parity for those figures. [Approved PR #166 validation table][approved],
[merged aggregate report][validation], [D18-04][proxy], [D18-08][d18],
[D5-01][capacity].

## Limits and sources (AC2–3)

- **Feature timing and linkage.** D4-01 (15 Nov) assumes collection type,
  payment method, order value and item count are available at placement in
  their original form, including order value before any later adjustment.
  Refund value is evaluation-only and the seven non-key customer fields are
  withheld from champion inputs under D4-02. D4-03 permits retrospective
  order-to-label-to-customer linkage. A new unlabelled order has no confirmed
  equivalent bridge. The rule uses the unconfirmed first-order date for
  account age. Loyalty uses at least two distinct prior-date orders for the
  same country and customer, with incomplete earlier history and unknown
  linkage affecting the cohort. D22-03 (26 Nov, updated 28 Nov) separately
  assumes placement-time availability of the order’s country for the
  reported v5 recipe. Its recency weighting is for fitting only. D22-04
  combines those inputs in v7 with D22-01’s prior-order and delayed-label
  counts, which depend on retrospective customer linkage. Scoring-time linkage
  on new unlabelled orders remains unconfirmed. D22-04’s scoring parity check
  covers five validation orders with non-zero history counts.
  [D4-01][timing], [D4-02][customers], [D4-03][linkage], [D18-01][loyalty],
  [D22-03][d22], [D22-01][history], [D22-04][combined], [v7 selection][pick].
- **Label meaning.** D4-05 (15 Nov) preserves the supplied definition:
  `is_fraud=1` means fraud and `is_fraud=0` means not fraud. An order
  without a matched label is unknown. [D4-05][meaning], [D6-01][split].
- **Label completeness and delay.** Review coverage, finalization times,
  reversals and completeness are unknown under D4-05. D4-04 (15 Nov) gives an
  unmeasured engineering assumption for historical label-derived inputs:
  use a valid, actually available prior label only when the prior order plus
  30 calendar days is strictly earlier than the scoring order date. The v1
  and v5 recipes use no label-derived history. The selected v7 recipe uses
  delayed-label history under that assumption.
  [D4-05][meaning], [D4-04][delay], [D22-04][combined].
- **#30 decision-log disposition.** The index points to the existing feature
  timing and label decisions. D30-01 at the pinned #189 head names
  Glowing6635 as Scrum Master and owner, and records why the Product Owner
  chose Friday afternoons. Both engineers can bring fresh logged runs at the
  end of their weekly work cycle before the next week starts. #30 remains
  open, and the review-thread disposition and Operations confirmation remain
  unverified.
  [#30 decision index][index], [D30-01][meeting], [#30][30].
- **Capacity.** D5-01 (23 Nov) records the Product Owner’s assumed 250 daily
  reviews across countries and the 500/day sensitivity. Actual capacity is
  unconfirmed. Historical validation ranks orders at the assumed K, and the
  rehearsal below measures pipeline elapsed time for two models. Analyst
  throughput remains unmeasured. A different confirmed K calls for rerunning
  candidate comparisons at that capacity. [D5-01][capacity], [rehearsal log][rehearsal].
- **Labelled replay.** This is retrospective evaluation on supplied labels.
  Practice batches are synthetic replays. The rehearsal procedure calls for
  rebuilding the rehearsal database.
  These exercises provide no demonstration of live order or label arrival.
  Earlier full-extract EDA included the final scoring period, so describe it
  as retrospectively frozen and source any prior formal comparison count from
  run records. [D6-01][split], [#24][24], [#27 runbook][batch],
  [D34-01][impact].
- **Manual work and demonstrated scope.** Pinned dev preflights three URLs and
  prints the configured targets, then exits before fetching. Draft #175
  exercises stage orchestration with fakes. PR #189 documents the teammate’s
  integrated five-stage command to fetch/validate, clean/load, read labelled
  windows, train/log and report. In that procedure the operator prepares the
  target, rebuilds the rehearsal database before each timing run, supplies the
  three links, starts the command and times invocation to exit externally
  because the internal timer excludes startup. Analysts investigate flags and
  decide any action. Registry moves are separately reviewed and executed.
  [Dev preflight][preflight], [#175 fake-stage tests][175], [#27 runbook][batch],
  [registry report][v5], [model review][review].
- **#27 and #29 two-model rehearsal timing.** The latest two batches on
  29 November at `2d9d696` had reported totals of 154.1 and 136.2 seconds,
  25.9 and 43.8 seconds under 180. RDS training reads took 53.6 and 35.6
  seconds against a 15-second budget, overrunning by 38.6 and 20.6 seconds.
  Train and log took 74.0 and 75.6 seconds against 85, and the other stages
  also had room in their budgets. At the earlier `5492d85`, rehearsal 2
  took 140.9 seconds, then a repeat took 185.5 and 157.8 seconds. The
  185.5-second batch exceeded 180 by 5.5 seconds. These totals describe a
  two-model workload. Timing with a larger roster remains unmeasured.
  [Glowing6635’s rehearsal log][rehearsal], [earlier measured commit][speedup],
  [latest measured commit][latest], [two-model handover][handover],
  [#27 runbook][batch].
- **On-site timing still open.** D27-01 budgets 25/30/15/85/15 seconds for the
  five stages, plus 10 seconds for overhead. The history identifies a laptop
  outside the AWS region. The timing write-up leaves its network name,
  per-run rebuilds, external invocation-to-exit measurements and input row
  counts unconfirmed. #27 still requires three successful invocation-to-exit
  runs of 180 seconds or less, with input counts and stage timings, each
  after rebuilding the rehearsal database on the #11 demo machine and
  demo-site network. The #29 backup hotspot rehearsal is outstanding, and
  the release-mode run still depends on #23.
  [Rehearsal log][rehearsal], [D27-01][budget], [demo setup][demo], [#27][27], [#29][29].
- **Impact scope.** D34-01 defines exposure as summed flagged fraud order
  value and counts distinct loyal customers wrongly flagged at matched daily
  load. A final impact statement needs the same-run #34 results and paired
  95% intervals. An interval spanning zero leaves the difference
  undemonstrated on that measure. [D34-01][impact], [#34][34].

## Open fields for the owner’s update

| #35 criterion | Evidence still needed |
| --- | --- |
| AC1 — final period and comparison | Use the documented v7 selection and `as_trained` mode. From #23, record the run ID, scoring date, observed fit span, frozen evaluation bounds and effective settings freeze for K, X and loyalty. Give the model at full K, the capped rule at K and the model matched to the rule’s daily counts, including flags, fraud caught, catchable fraud, precision and recall for full K and 2K sensitivity where logged. A bound #23 aggregate can supply the at-K fields before #34 bootstrap. [D22-04 pick and registration][pick], [#23 output contract][output] |
| AC2 — final-model limits | Carry forward v7’s placement and history-linkage assumptions, label limits, assumed K, the measured two-model rehearsal scope and the remaining operator steps. Verify the feature manifest of the artifact used for #23. Update timing or availability claims when Operations or qualifying rehearsal evidence supports them. [D4-01][timing], [D22-04][combined], [rehearsal log][rehearsal], [#30][30], [#27][27], [#29][29] |
| AC3 — evidence for each limit | Cite D22-04 for validation and reported registration, the failure log for measured timing, and the dated decisions for assumptions. Link the actual #23 MLflow run for final scoring claims and the same-run #34 report for measured impact claims. [D22-04][combined], [rehearsal log][rehearsal], [#23 output contract][output], [D34-01][impact] |
| AC4 — final champion and actual update date | Carry forward the documented v7 version, source run, logged-model URI, selected mode and freeze commit. Record remaining #22 roster and #15 review evidence, then verify the exact v7 artifact binding to #23 and its committed settings. Record the date SpiralSky updates the aggregate-only card. [D22-04 pick and registration][pick], [#22][22], [#15][15], [model review][review], [#23][23], [#35][35] |

[card]: model-card.md
[merge]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/ab1ad26e59930db79a79a547d8067384567a3c07
[d18]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/docs/decision-log.md#L785-L882
[rerun]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/641debfb6494ae2480f65e7c49774da74489ee64/docs/evidence/15-champion-pick-k250.md#L3-L23
[d22]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/adc3b2971fe5e7dffffb9a6b45f82ba2681a2d04/docs/decision-log.md#L710-L770
[v5]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/adc3b2971fe5e7dffffb9a6b45f82ba2681a2d04/docs/decision-log.md#L765-L771
[combined]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/decision-log.md#L773-L786
[pick]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/decision-log.md#L786
[freeze]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/aeb5f6c31f90650c1f460f8e36a507da696e8893
[procedure]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/final-test.md#L7-L33
[history]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/decision-log.md#L661-L683
[settings]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/config/final_test.toml#L1-L13
[lock]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/config/time_split.toml#L1-L9
[d23]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/decision-log.md#L1067-L1092
[timing]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/docs/decision-log.md#L19-L41
[capacity]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/docs/decision-log.md#L167-L173
[split]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/docs/decision-log.md#L175-L213
[approved]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/f68d86448a1de5aa20842a79af8efd4628cf165a/notebooks/data_analysis.py#L1860-L1870
[validation]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/docs/baseline-rule.md#L297-L345
[proxy]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/docs/decision-log.md#L685-L698
[customers]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/docs/decision-log.md#L43-L94
[linkage]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/docs/decision-log.md#L96-L115
[loyalty]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/docs/decision-log.md#L605-L645
[meaning]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/docs/decision-log.md#L145-L156
[delay]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/docs/decision-log.md#L117-L143
[index]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/decision-log.md#L19-L39
[meeting]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/decision-log.md#L470-L474
[batch]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/runbook.md#L99-L119
[rehearsal]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/failure-log.md#L16-L35
[speedup]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/5492d85899e6b2f813ff210d7c5cb843dae41ddc
[latest]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/2d9d696bbf2ea97a0f40edf6b721cc20df02aef9
[handover]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/handover.md#L12-L18
[impact]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/2b0bbf2b9bbf9f3434f88872c741e9367fb4c42d/docs/decision-log.md#L251-L312
[preflight]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/src/mlops_fraud_prediction_ca1/batch.py#L21-L45
[review]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/ab1ad26e59930db79a79a547d8067384567a3c07/docs/model-review.md#L42-L80
[budget]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/decision-log.md#L429-L452
[demo]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/runbook.md#L7-L15
[output]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/9ebe8bc641476e5f7540c699d5b3f0b0c244cbc0/docs/final-test.md#L65-L78
[18]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/18
[22]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/22
[23]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/23
[24]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/24
[27]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/27
[29]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/29
[30]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/30
[34]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/34
[35]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/35
[175]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/c5f7c22cf0aad820fe3aa6ad6a6aa53d2d4d2bca/src/mlops_fraud_prediction_ca1/test_stages.py#L29-L112
[189]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/pull/189
[15]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/15
