# Model card: fraud-candidate v7, the final candidate

Written for [#35][35] on 29 November 2026, UTC.

SpiralSky selected the combined histogram gradient boosting candidate,
`fraud-candidate` v7, for the final evaluation. Glowing6635 ran the team's
one-time final evaluation on 29 November 2026. During that evaluation, v7 had
no registry alias and v5 was `champion`. After the test, on 30 November 2026,
v7 became `champion` and v5 became `challenger`, as recorded in
[D15-08](decision-log.md#d15-08--promote-v7-to-champion-after-the-final-test).
The original validation card and the joint model review record how v7 was
selected. See [PR #166][166], [the combined candidate decision][combined] and
[#23][23].

## Intended use and evaluation period

The model ranks SP-buy orders when they are placed, for daily Trust & Safety
review before shipping. Analysts investigate the flags, decide whether fraud
happened, and decide what to do. The Product Owner assumes capacity for 250
reviews a day across all countries. Real analyst capacity is unconfirmed, so
the 500-a-day cut tests how much the result depends on that assumption. See
[the order inputs at scoring time][timing] and [the top-K decision][capacity].

The windows look back in time and use order dates. Each start is included and
each end excluded. The saved model was fitted on the training period before
validation. The final evaluation scored that fit without refitting on
validation data. Earlier exploratory analysis used the historical extract,
including the final period. The frozen split governs formal model selection
and scoring. See [the frozen windows decision][split], [the split
settings][policy] and [the frozen settings][freeze].

| Window | Start | End (exclusive) |
| --- | --- | --- |
| Training | 2022-11-12 | 2023-03-27 |
| Validation | 2023-03-27 | 2023-04-17 |
| Final evaluation | 2023-04-17 | 2023-05-11 |

The primary measure adds up the labelled fraud orders caught in each date's top
K. The maximum catchable adds up, for each date, the smaller of K and that
date's labelled fraud count. Precision is the share of flagged orders labelled
fraud. Recall is the share of labelled fraud orders caught. See [the top-K
decision][capacity] and [what the final test logs][output].

## Selection and freeze

The v7 training run in MLflow records its model artifact and training commit.
The combined recipe adds the order's country, recency weights with a 14-day
half-life on training rows only, and customer history counts. On the same
validation cohort, it caught 3,625 at K and 5,933 at 2K, with average precision
0.5367. The country-plus-recency candidate caught 3,403 and 5,550, with average
precision 0.4899. The team recorded a reproducibility check from the same
commit. v7 had no alias when it was registered. The registry review recorded
`champion` on v5 and `challenger` on v6. After the final test, on 30 November
2026, v7 became `champion` and v5 `challenger`. See [the combined candidate
decision][combined] and [the second model review][review].

The earlier validation comparison for #18 used v1. At 132 matched flags, v1
caught 102 labelled fraud orders and the proxy rule caught 73. That comparison
helped document the method before final scoring. See [the #18 validation
comparison][baseline].

The [settings freeze][freeze] pins v7, `as_trained`, K = 250, X = SGD 13.36,
and a loyalty threshold of two distinct orders on strictly earlier dates for
the same country and customer. The freeze leaves ordinary holdout reads locked
and final scoring turned off. The evaluation ran from the scoring commit
recorded in its team MLflow run. The run started at 15:57:34 UTC and finished
at 16:01:57 UTC on 29 November 2026. See [the baseline rule
decision][loyalty], [the final scoring decision][decision23] and [#23][23].

## Final evaluation

The team MLflow run recorded 124,989 orders in the final window, of which
15,584 were labelled fraud. The table totals flags and catches across the whole
window. The rule flags orders above SGD 13.36 when the account is zero calendar
days old, capped at K a day. For the equal-workload comparison, the model takes
exactly as many orders as the capped rule flags on each date. See [matching
flags per group][matched], [the proxy rule decision][proxy] and [the impact
aggregates][final-counts].

| Final evaluation selection | Total flags | Labelled fraud caught | Maximum catchable | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| v7 at K = 250/day | 6,000 | 3,199 | 6,000 | 53.3% | 20.5% |
| v7 at 2K = 500/day | 12,000 | 5,829 | 11,973 | 48.6% | 37.4% |
| Proxy rule capped at K daily | 154 | 91 | Not reported | 59.1% | 0.58% |
| v7 matched to each day's capped rule count | 154 | 112 | Not reported | 72.7% | 0.72% |

At the planning quota, v7 caught about a fifth of all labelled fraud. Doubling
the quota caught 2,630 more. Recall rose to 37.4%, 5,829 of 15,584, and
precision fell to 48.6%, 5,829 of 12,000. Average precision across the ranked
scores was 0.412. It weights precision by the gain in recall at each score
threshold. See [what the final test logs][output].

At the rule's workload, v7 caught 21 more labelled fraud orders across the same
154 total flags. The 3,199 catches use the full daily model quota. [The
criterion for reading the model-versus-rule result][impact] reads the matched
differences in fraud exposure and in distinct loyal customers wrongly flagged,
with paired 95% intervals. An interval that includes zero leaves that
difference unproven for that measure. Fraud exposure adds up the value of
flagged fraud orders and leaves out review costs. The count comparison leaves
those impact measures open. Trust & Safety decides whether to switch anything
in operation. See [the impact aggregates][final-counts].

## Limits and operating assumptions

- **Feature timing and linkage.** The model assumes that collection type,
  payment method, order value, item count and order country are available as
  recorded when the order is placed. Order values may be adjusted later. Refund
  value is kept for evaluation only, and seven unconfirmed customer fields that
  aren't keys are withheld. v7 uses counts from earlier orders and delayed
  labels. Whether new, unlabelled orders can be linked to customers is
  unconfirmed. The rule's account age and the impact comparison's loyalty
  definition also depend on customer history and linkage. See [order
  inputs][timing], [customer timing gaps][customer], [customer
  linkage][linkage], [the baseline rule decision][loyalty], [customer history
  counts][history] and [the combined candidate][combined].
- **Label meaning, coverage and delay.** The [decision index for #30][decisions]
  points to the entries on [label delay][delay] and [label meaning][labels].
  The supplied label means fraud at 1 and non-fraud at 0. An order with no
  matching label has an unknown status. Review coverage, how long labels take
  to become final, and reversals are unknown. An earlier label can enter the
  delayed history counts only if it's valid and available, and the earlier
  order's date plus the assumed 30 calendar days falls strictly before the
  scoring date. Operations hasn't confirmed that delay yet.
- **Baseline and capacity.** The rule uses the proxy X tuned on validation. The
  deployed threshold and real review capacity are unknown. The K and 2K results
  use the Product Owner's planning assumption. The matched result uses the
  proxy's lower daily workload. See [the top-K decision][capacity] and [the
  proxy rule decision][proxy].
- **Batch rehearsal and timing.** Practice batches replay labelled data after
  the historical base is rebuilt. These runs show that batches can be processed
  with supplied labels. Live arrival of orders and labels hasn't been measured.
  Published rehearsals with the combined candidate and the baseline logistic
  model logged two models per batch. The [branch assessed for #25][assessed]
  uses one training snapshot for both fits and ties evaluation to the frozen
  validation cohort. Recorded durations away from the demo site ranged from
  136.2 to 414.7 seconds. Three qualifying runs within 180 seconds on the demo
  machine and network are still an open gate. See [#24][24], [the timing
  budget][budget] and [the release handover][handover].
- **Operator and analyst work.** The batch command fetches and checks three
  inputs, cleans and loads them, reads the labelled windows, trains and logs
  candidates, and reports. An operator sets up the rehearsal target, rebuilds it
  before each qualifying run, supplies the input links, and times the run from
  start to exit. Analysts make the decisions on fraud and on what to do with
  orders. Moving or rolling back a registry alias is a separate operator
  action. See [the batch runbook][batch], [the timing budget][budget] and [the
  alias runbook][alias].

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
