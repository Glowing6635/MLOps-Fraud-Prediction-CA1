# Champion fraud model card

[PBI #35][35] · 29 November 2026 (UTC)

SpiralSky selected the combined histogram gradient boosting candidate
`fraud-candidate` v7 for final evaluation. Glowing6635 ran the team's
one-shot evaluation. The original validation card and the joint model review
record the selection history. [PR #166][166], [D22-04][combined], [PBI #23][23].

## Intended use and evaluation period

Rank SP-buy orders at placement for daily Trust & Safety review before
shipping. Analysts investigate flags, determine whether fraud occurred and
decide what action to take. The Product Owner assumes capacity for 250
reviews per day across all countries. Actual analyst capacity remains
unconfirmed. The 500/day cut tests sensitivity to that assumption.
[D4-01][timing], [D5-01][capacity].

The retrospective windows use order dates, with inclusive starts and
exclusive ends. The saved fit used the training period before validation.
The one-shot run scored that fit without refitting on validation data.
Earlier exploratory analysis used the historical extract, including the
final period. The frozen split governs formal model selection and scoring.
[D6-01][split], [split policy][policy], [frozen settings][freeze].

| Window | Start | End (exclusive) |
| --- | --- | --- |
| Training | 2022-11-12 | 2023-03-27 |
| Validation | 2023-03-27 | 2023-04-17 |
| Final evaluation | 2023-04-17 | 2023-05-11 |

The primary measure sums the labelled fraud orders caught in each date's
top K. The maximum catchable sums the smaller of K and the labelled fraud
count on each date. Precision is the fraction of flagged orders labelled
fraud. Recall is the fraction of labelled fraud orders caught.
[D5-01][capacity], [#23 output contract][output].

## Selection and freeze

The training run `319d13f11eb246e5b5ff625589d356fd` produced artifact
`models:/m-0fd928a247ea4369a3feb9d16215bbcd` at training commit
`aeb5f6c31f90650c1f460f8e36a507da696e8893`. The combined recipe adds order
country, training-only recency weights with a 14-day half-life, and customer
history counts. On the same validation cohort, it caught 3,625 at K and
5,933 at 2K, with average precision 0.5367. The country-plus-recency
candidate caught 3,403 and 5,550, with average precision 0.4899. The team
recorded a same-commit reproducibility check. At registration v7 had no
alias. The registry review recorded v5 as `champion` and v6 as
`challenger`. [D22-04][combined], [second model review][review].

The earlier #18 comparison on validation used v1. At 132 matched flags,
v1 caught 102 labelled fraud orders and the proxy rule caught 73.
That comparison helped document the method before final scoring.
[#18 validation comparison][baseline].

The settings freeze at [`e7fecbbb`][freeze] pins v7, `as_trained`,
K = 250, X = SGD 13.36 and a loyalty threshold of two distinct orders on
strictly earlier dates for the same country and customer. The freeze leaves
ordinary holdout reads locked and final scoring disabled. The evaluation
used scoring commit `34d1dbc8db282b3889a5bcdc2f693ced877842ea` as
recorded in team MLflow run `181b8eb55a114c9a8138301b9ad155a4`. The run
started at 15:57:34 UTC and finished at 16:01:57 UTC on 29 November 2026.
[D18-01][loyalty], [D23-01][decision23], [PBI #23][23].

## Final evaluation

The team MLflow run recorded 124,989 orders in the final window, of which
15,584 were labelled fraud. The table totals flags and catches across the
whole window. The rule flags orders above SGD 13.36 when account age is
zero calendar days, capped at K per day. For the equal-workload comparison,
the model takes exactly the number of orders that the capped rule flags on
each date.
[D18-02][matched], [D18-04][proxy], [#34 aggregate report][final-counts].

| Final evaluation selection | Total flags | Labelled fraud caught | Maximum catchable | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| v7 at K = 250/day | 6,000 | 3,199 | 6,000 | 53.3% | 20.5% |
| v7 at 2K = 500/day | 12,000 | 5,829 | 11,973 | 48.6% | 37.4% |
| Proxy rule capped at K daily | 154 | 91 | — | 59.1% | 0.58% |
| v7 matched to each day's capped rule count | 154 | 112 | — | 72.7% | 0.72% |

At the planning quota, v7 caught about one fifth of all labelled fraud.
Doubling the quota caught 2,630 more, increasing recall to 37.4%
(5,829 of 15,584) and lowering precision to 48.6% (5,829 of 12,000).
Average precision was 0.412 across the ranked scores. It weights precision
by the increase in recall at each score threshold.
[#23 output contract][output].

At the rule's workload, v7 caught 21 more labelled fraud orders across
the same 154 total flags. The 3,199 catches use the full daily model quota.
D34-01 reads the matched differences in fraud exposure and distinct loyal
customers wrongly flagged with paired 95% intervals. An interval that
includes zero leaves a difference undemonstrated for that measure. Fraud
exposure sums flagged fraud order value and excludes review costs. The
count comparison leaves those impact measures open. Trust & Safety owns
any operational switch. [D34-01][impact], [#34 aggregate report][final-counts].

## Limits and operating assumptions

- **Feature timing and linkage.** The model assumes that collection type,
  payment method, order value, item count and order country are available
  as recorded at placement. Later order-value adjustments are possible.
  Refund value is reserved for evaluation and seven unconfirmed non-key
  customer fields are withheld. V7 uses counts from prior orders and delayed
  labels. Customer linkage for unlabelled new orders remains unconfirmed.
  The rule's account age and the impact comparison's loyalty definition
  also depend on customer history and linkage.
  [D4-01][timing], [D4-02][customer], [D4-03][linkage], [D18-01][loyalty],
  [D22-01][history], [D22-04][combined].
- **Label meaning, coverage and delay.** The #30 decision index points to
  D4-04 and D4-05. The supplied label means fraud at 1 and non-fraud at 0.
  An unmatched label leaves the order's status unknown. Review coverage,
  finalization times and reversals remain unknown. A prior label can enter
  the delayed history counts only if it is valid and available and the
  prior order date plus the assumed 30 calendar days falls strictly before
  the scoring date. Operations has yet to confirm that delay.
  [#30 decision index][decisions], [D4-04][delay], [D4-05][labels].
- **Baseline and capacity.** The rule uses the validation-tuned proxy X.
  The deployed threshold and actual review capacity are unknown. The daily
  K and twice-K results use the Product Owner's planning assumption. The
  matched result uses the proxy's lower daily workload.
  [D5-01][capacity], [D18-04][proxy].
- **Batch rehearsal and timing.** Practice batches replay labelled data
  after a historical-base rebuild. These runs provide evidence for batch
  processing with supplied labels. Live order and label arrival remains
  unmeasured. Published rehearsals with the combined candidate and baseline
  logistic logged two models per batch. The assessed #25 branch specifies
  one training snapshot for both fits and binds evaluation to the frozen
  validation cohort. Recorded off-site durations ranged from 136.2 to
  414.7 seconds. Three qualifying runs within 180 seconds on the demo
  machine and network remain an open gate.
  [PBI #24][24], [assessed #25 branch][assessed], [#27 timing budget][budget],
  [release handover][handover].
- **Operator and analyst work.** The batch command fetches and validates
  three inputs, cleans and loads them, reads the labelled windows, trains
  and logs candidates, and reports. An operator provisions the rehearsal
  target, rebuilds it before each qualifying run, supplies the input links
  and times invocation to exit. Analysts make fraud and order-action
  decisions. Registry alias promotion and rollback require a separate
  operator action.
  [Batch runbook][batch], [D27-01][budget], [alias runbook][alias].

[23]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/23
[24]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/24
[35]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/issues/35
[166]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/pull/166
[freeze]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/e7fecbbb865181db6fbbd14fd2647eefd4d2b01f
[impact]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/6cc7481af3b57aed5490850f7bfe3dd1f8d7c337/docs/decision-log.md#d34-01--criterion-for-reading-the-model-versus-rule-result
[final-counts]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/6cc7481af3b57aed5490850f7bfe3dd1f8d7c337/docs/evidence/34-final-impact-aggregates.md
[decisions]: decision-log.md#where-each-required-decision-is
[timing]: decision-log.md#d4-01--scoring-boundary-and-order-inputs
[customer]: decision-log.md#d4-02--individual-customer-timing-gaps-and-snapshot-scope
[linkage]: decision-log.md#d4-03--exceptions-and-customer-linkage
[delay]: decision-log.md#d4-04--provisional-label-delay-and-strict-historical-eligibility
[labels]: decision-log.md#d4-05--supplied-target-definition-versus-review-completeness
[capacity]: decision-log.md#d5-01-the-top-k-measure-uses-k--250-orders-a-day
[split]: decision-log.md#d6-01--frozen-retrospective-windows-and-protected-exposure
[budget]: decision-log.md#d27-01-wall-clock-budget-for-a-practice-batch
[history]: decision-log.md#d22-01--customer-history-counts-for-the-v2-candidate
[combined]: decision-log.md#d22-04--joint-preparation-of-combined-v2-country-input-14-day-recency-and-30-day-customer-history
[loyalty]: decision-log.md#d18-01--baseline-rule-account-age-loyalty-and-the-threshold-selection-procedure
[matched]: decision-log.md#d18-02--matching-rule-and-model-flags-per-group
[proxy]: decision-log.md#d18-04--the-proxy-rule-is-final-no-deployed-threshold-or-capacity-source-exists
[decision23]: decision-log.md#d23-01-the-final-test-window-scoring-is-frozen-by-a-commit-and-runs-once
[policy]: ../config/time_split.toml
[review]: model-review.md#6-second-review-sprint-3-29-nov-2026
[output]: final-test.md#what-it-logs
[batch]: runbook.md#running-a-batch
[alias]: runbook.md#champion-alias-move-and-rollback
[baseline]: baseline-rule.md#result-rule-versus-the-15-champion-re-score-validation-window
[assessed]: https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/0d408c963794e0a112792e2b6790fdb015e74e73
[handover]: handover.md#release-checklist
