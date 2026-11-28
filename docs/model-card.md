# Champion fraud model card

**Provisional card for [PBI #35][35], due 29 November 2026.**
This card contains aggregate validation results and no individual records.
Final champion and acceptance evidence remain pending. The team registry
record shows that the rollback check restored `fraud-candidate` version 1
(histogram gradient boosting) as champion. The registered artifact points to
MLflow run `9c3a59771cf8499d92972f5c7873e280`
(`runs:/9c3a59771cf8499d92972f5c7873e280/model`). That run caught
2,893 labelled fraud orders at K = 250/day, with average precision 0.3716
on validation. The 26 November read-only rerun elected the same run and
identified its logged model as `models:/m-34712ed5add845fe838835bd2107ec47`.
The rerun left the existing aliases in place. The #22 review can confirm or
replace this validation champion. #23 will identify the exact artifact scored
and whether it was refit.
[Team registry record][registry], [26 November rerun][rerun],
[PBI #22][22], [PBI #23][23].

## Intended use

Use the score to rank SP-buy orders for Trust & Safety review between order
placement and shipping. Flag only as many orders as analysts can review each
day. Analysts investigate the flags, determine whether fraud occurred and
decide whether to act on an order. [D4-01][timing], [D5-01][capacity].

## Data period and primary measure

The frozen retrospective windows use order dates. Each start date is
inclusive and each end date is exclusive. Replaying batches leaves those
boundaries fixed. The final champion's observed training period and whether
it was refit on training plus validation remain pending. [D6-01][split],
[time-split policy][policy], [PBI #23][23].

| Window | Start | End (exclusive) |
| --- | --- | --- |
| Training | 2022-11-12 | 2023-03-27 |
| Validation | 2023-03-27 | 2023-04-17 |
| Final evaluation | 2023-04-17 | 2023-05-11 |

The primary measure is the total number of labelled fraud orders caught in
the top K, summed over order dates. Each date has one shared quota across
countries. Report the maximum catchable at K alongside it by summing the
smaller of K and the labelled fraud count on each date. Precision@K is the
share of flagged orders that are labelled fraud. Recall@K is the share of
labelled fraud orders caught. Report both with the flag count so the review
load is visible. [D5-01][capacity], [PBI #5][5], [PBI #23][23].

**Provisional validation comparison.** The table reports flag and
fraud counts from the #18 offline re-score of the boosted-trees recipe with
seed 0. D18-07 records that a protected replay of historical v1 matched
all 101,190 validation scores with a maximum difference of zero, and all 15
comparison aggregates. A later shared-trial lookup could not resolve the
required binding. Acceptance for the team binding remains pending review in
PR #186. The proxy flags orders above SGD 13.36 when account age is zero
days. X was tuned on the same validation window, and the course's Trust &
Safety persona has no deployed X to supply. [#18 comparison][comparison],
[D18-04][proxy], [D18-06][rescore], [D18-07][parity], [PR #186][186].

| Validation selection at K = 250/day | Orders flagged | Labelled fraud caught |
| --- | ---: | ---: |
| Model at K | 5,250 | 2,893 |
| Rule capped at K per date | 132 | 73 |
| Model at the rule's flag count per date | 132 | 102 |

The model's precision at K on validation was 55.1% (2,893 of 5,250
flags). Every validation date had at least K labelled fraud orders, so
5,250 was also the maximum catchable at K. [26 November rerun][rerun],
[D5-01][capacity].

The like-for-like result is 102 against 73 at 132 flags each. For each
order date, cap the rule at K and use its resulting flag count for the
matched model cut, including zero when the rule flags nothing. Report
the model at K separately to show what it catches with the full quota.
[D18-02][matched], [#18 comparison][comparison].

**Final result against the rule at K is pending.** #23 will supply the
aggregate result for the frozen final window and the version actually
scored. #34 will supply the final matched comparison using the same
scores and frozen rule flags. [PBI #23][23], [PBI #34][34].

## Limitations

- **What the model knows at review time.** The model assumes collection
  type, payment method, order value and item count reflect the original
  order, including that later adjustments did not overwrite order value.
  We have not verified this. The model excludes refund value and seven
  unconfirmed customer fields. The files do not reliably identify the
  customer for a new order before its fraud label arrives. The comparison
  rule still uses the customer's first-order date to calculate account age,
  although its availability at placement is also unconfirmed.
  Loyalty counts rely on retrospective order-to-customer linkage. They
  describe the evaluation cohort, with scoring-time availability still
  unconfirmed. [D4-01][timing], [D4-02][customer], [D4-03][linkage],
  [D18-04][proxy], [#18 comparison][comparison].
- **What the labels tell us.** The dataset uses 1 for fraud and 0 for not
  fraud. An order without a matched label is unknown, not cleared. We do
  not know how many orders were reviewed, when reviews finished, or
  whether decisions later changed. The current inputs use no label-derived
  history. For experiments using past labels, the provisional engineering
  assumption requires a valid, available label and more than 30 calendar
  days between the prior order and the order being scored. Operations has
  supplied neither a measured delay nor evidence of review completeness.
  D4-04 and D4-05 are the existing #4 entries on dev. The teammate's #30
  decision-log PR #180 indexes those entries and records the review meeting
  slot in D30-01.
  Final #30 acceptance and any Operations confirmation remain pending.
  [D4-04][delay], [D4-05][labels], [D6-01][split], [PBI #30][30],
  [PR #180 decision index][180].
- **How many orders get flagged.** K = 250 reviews per day across all
  countries is the Product Owner's planning assumption, not measured
  analyst capacity. The course has no operational capacity figure to
  verify it against. Show the 2K sensitivity (500/day under the current
  assumption). If Trust & Safety supplies a different capacity, record it
  and rerun candidate comparisons at that capacity under D5-01.
  [D5-01][capacity], [D18-04][proxy], [PBI #5][5].
- **How to read the final evaluation.** Earlier exploratory analysis
  covered the full historical file, including the period reserved for
  final scoring. The final score is retrospective evidence, not
  evidence from a period the team never saw. Count earlier formal
  comparisons from run records, not from that exploratory work.
  [D6-01][split], [PBI #34][34].
- **What batch rehearsal shows.** Retrospective evaluation replays orders
  with supplied labels. Rehearsal starts from a rebuild of the historical
  base and uses synthetic practice batches in the same format. Neither
  demonstrates a live incoming-order feed or live label arrival.
  [D6-01][split], [PBI #24][24], [D27-01][budget].
- **What remains manual.** An operator starts the batch command and supplies
  three input links. On pinned dev, `run-batch` validates the URL arguments,
  prints the configured targets and stops before fetching. Draft #175
  exercises stage orchestration with fakes. PR #187 proposes wiring #25
  retraining and #22 candidate specifications. Accepted #22/#25 integration
  and measured #27 stage coverage remain pending. Analysts decide what to do
  with flags, and updating the registry alias requires separate approval
  and execution. [Dev preflight][preflight], [#175 orchestration][175],
  [#187 integration][187], [PBI #27][27], [Team registry record][registry].
- **What the impact figures mean.** Fraud exposure is the order value of
  flagged orders labelled as fraud, not money saved. The comparison
  excludes review costs and counts distinct loyal customers wrongly flagged
  at matched flag counts. If a 95% interval includes zero, the report
  says it did not show a difference on that measure. [D34-01][impact].

## Final evaluation status

- **Champion and fit provenance.** Link the #22 selection record and #23
  pre-score freeze commit. Record the selected version/run, exact scored
  artifact, fit mode, observed fit dates and frozen evaluation bounds.
  [PBI #22][22], [PBI #23][23].
- **Final comparison at K.** Link the #23 run and #34 report. Record the
  frozen K, X and loyal definition, model at K, capped rule and model at the
  rule's per-date count. Include flags, fraud caught, maximum catchable at K,
  precision and recall, and link the capacity sensitivity.
  [PBI #23][23], [PBI #34][34].
- **Impact at matched review load.** Link the #34 final report and run receipt
  for fraud exposure in SGD, distinct loyal customers wrongly flagged, both
  model-minus-rule differences and 95% intervals, bootstrap seed and prior
  formal test-window comparison count. Apply D34-01 and leave any switch
  decision with Trust & Safety. [PBI #34][34], [D34-01][impact].
- **Rehearsal automation.** Link the #27 procedure and timed run receipts to
  identify which stages actually ran, including accepted #22/#25 integration,
  and what still needs an operator. Record input row counts, per-stage times,
  and invocation-to-exit times for three practice runs on the #11 demo
  machine and demo-site network. Each run must finish within 180 seconds
  with the rehearsal database rebuilt beforehand. [PBI #22][22],
  [PBI #25][25], [PBI #27][27], [D27-01][budget].
- **Label meaning, completeness and delay.** Check the accepted #30 record
  for any changes to the supplied target definition or provisional delay.
  Carry forward the explicit assumptions while Operations evidence is
  unavailable. [PBI #30][30], [D4-04][delay], [D4-05][labels].

[timing]: decision-log.md#d4-01--scoring-boundary-and-order-inputs
[customer]: decision-log.md#d4-02--individual-customer-timing-gaps-and-snapshot-scope
[linkage]: decision-log.md#d4-03--exceptions-and-customer-linkage
[delay]: decision-log.md#d4-04--provisional-label-delay-and-strict-historical-eligibility
[labels]: decision-log.md#d4-05--supplied-target-definition-versus-review-completeness
[split]: decision-log.md#d6-01--frozen-retrospective-windows-and-protected-exposure
[policy]: ../config/time_split.toml
[5]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/5
[22]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/22
[23]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/23
[24]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/24
[25]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/25
[27]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/27
[30]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/30
[34]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/34
[35]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/35
[preflight]: ../src/mlops_fraud_prediction_ca1/batch.py
[175]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/c5f7c22cf0aad820fe3aa6ad6a6aa53d2d4d2bca/src/mlops_fraud_prediction_ca1/batch.py
[180]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/e8c77e03b808ad5ff239153bb0e2183cc681b312/docs/decision-log.md#where-each-required-decision-is
[186]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/pull/186
[187]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/1f9195252a42a12e0dec638523c8898eaf64d0e0/src/mlops_fraud_prediction_ca1/batch.py
[matched]: decision-log.md#d18-02--matching-rule-and-model-flags-per-group
[comparison]: baseline-rule.md#result-rule-versus-the-15-champion-re-score-validation-window
[registry]: champion.md#team-registry-record
[rerun]: evidence/15-champion-pick-k250.md
[capacity]: decision-log.md#d5-01-the-top-k-measure-uses-k--250-orders-a-day
[budget]: decision-log.md#d27-01-wall-clock-budget-for-a-practice-batch
[impact]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/2b0bbf2b9bbf9f3434f88872c741e9367fb4c42d/docs/decision-log.md#d34-01--criterion-for-reading-the-model-versus-rule-result
[proxy]: decision-log.md#d18-04--the-proxy-rule-is-final-no-deployed-threshold-or-capacity-source-exists
[rescore]: decision-log.md#d18-06--champion-validation-scores-are-an-offline-re-score
[parity]: decision-log.md#d18-07--18-outcome-criteria-status-and-score-file-key-check
