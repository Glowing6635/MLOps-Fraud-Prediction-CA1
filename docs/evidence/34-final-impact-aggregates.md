# PBI #34 — Impact on the final test window

At the same 154 order flags, champion v7 caught **112 labelled fraud orders** and the rule caught **91**. The model caught 21 more fraud orders (+23.08%) and flagged 21 fewer orders labelled non-fraud. The SGD exposure, number of distinct loyal customers wrongly flagged and customer-level intervals remain unverified.

## Source and comparison

Team MLflow recorded run `181b8eb55a114c9a8138301b9ad155a4` as `FINISHED` on 29 November 2026 at 16:01:57 UTC. It scored `fraud-candidate` v7 in `as_trained` mode at execution commit `34d1dbc8db282b3889a5bcdc2f693ced877842ea`. The [#23 settings freeze](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/e7fecbbb865181db6fbbd14fd2647eefd4d2b01f) records the version, mode, K, rule threshold of SGD 13.36 and a minimum of two prior orders for loyalty. The [#34 reading criterion](../decision-log.md#d34-01--criterion-for-reading-the-model-versus-rule-result) was first committed in [`909d2ac`](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/909d2ac) on 23 November.

The test window ran from 17 April through 10 May 2023 and included 124,989 orders and 15,584 labelled fraud orders (12.47%). [D5-01](../decision-log.md#d5-01-the-top-k-measure-uses-k--250-orders-a-day) sets K at 250 orders per day across all countries as a Product Owner assumption. The [#18 method](../baseline-rule.md#comparison-with-a-model-criteria-4-to-6) caps the rule at K per date and selects the same number of highest-scored model orders on each date. The rule's whole-window total was 154, so every date had fewer than 250 rule flags. The model's full-capacity results are shown alongside the matched comparison.

| Policy | Order flags | Fraud orders caught | Flagged orders labelled non-fraud | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rule, capped at K | 154 | 91 | 63 | 59.09% | 0.58% |
| Model, matched to the rule by date | 154 | 112 | 42 | 72.73% | 0.72% |
| Model, K = 250/day | 6,000 | 3,199 | 2,801 | 53.32% | 20.53% |
| Model, 2K = 500/day | 12,000 | 5,829 | 6,171 | 48.58% | 37.40% |

Precision divides fraud caught by flags. Recall divides fraud caught by the 15,584 fraud orders in the window. Flagged orders labelled non-fraud are flags minus fraud caught. Matched precision rose by 13.64 percentage points at the same review volume.

Doubling model capacity added 6,000 flags, 2,630 fraud catches and 3,370 flagged orders labelled non-fraud. The added flags had 43.83% precision. Overall model recall rose by 16.88 percentage points, calculated before rounding, and precision fell by 4.74 percentage points. Model average precision over the window was 0.4123. Since no date reached the rule's cap at K, raising that cap to 2K would leave the rule's 154 flags and 91 catches unchanged under the frozen method.

## Interpretation and remaining acceptance evidence

The results use the supplied meanings of `is_fraud`: 1 means fraud and 0 means non-fraud. Review coverage, reversals and label finalization times are unknown. Missing labels are unknown. The 30-calendar-day maturity delay used for historical label-derived features is provisional and lacks an Operations measurement. Review costs are excluded. Earlier full-extract exploratory analysis included this window. The number of formal test-window comparisons preceding the final run is unknown from the exact-run metadata and needs confirmation from the run history. [D4-04, D4-05 and D6-01](../decision-log.md)

| #34 criterion | Evidence and remaining input |
| --- | --- |
| 1. Pre-result decision | D34-01 was committed before the #23 run, separately from the #23 settings freeze. |
| 2. Same-score comparison at equal flags | The final run records both fraud counts at 154 matched flags, with the model at K shown separately. The published #18 method defines the per-date match. |
| 3. SGD exposure, distinct loyal customers and window fraud | The window contains 15,584 labelled fraud orders. Exposure identified is the sum of verified SGD order values for flagged fraud, and it measures neither savings nor prevented loss. Exposure by policy and its matched difference require same-run flags joined to verified SGD amounts, or approved policy-level sums. Distinct loyal customers wrongly flagged and their matched difference require deduplicated linked country/customer keys and the frozen loyalty indicator on flagged orders labelled non-fraud, or approved distinct counts. The count and SGD contribution of unlinked fraud also need same-run linkage and flag evidence or approved aggregates. |
| 4. Paired 95% intervals | Both model-minus-rule intervals are pending. D34-01 specifies 1,000 paired customer-level draws with seed 34 and holds unlinked fraud exposure fixed. The computation needs same-run linked customer contributions from both policies, including customers with zero contribution, plus the fixed unlinked exposure difference, or an approved equivalent set of sufficient statistics. The matched order counts alone cannot establish the criterion's outcome. |
| 5. Assumptions, review costs and comparison history | Label assumptions and the exclusion of review costs are stated above. The count of earlier formal comparisons remains pending. |
| 6. Capacity chart | The table reports two model count points from the same run and the rule's logged count at K, which also applies at 2K by the cap argument above. A count and SGD chart across capacities needs the same scores, frozen rule flags, labels and verified SGD amounts, or approved count and exposure totals for both policies at each capacity shown. |

The [published impact-report command](../impact-report.md#csv-and-report) takes an authorized scored CSV with nine per-order columns, the exact evaluation run ID, the full freeze commit and a verified prior-comparison count. It also provides a built-in synthetic mode for checking the command. This report uses the final run's logged aggregates and the arithmetic above. The authorized evaluator can use the existing export to complete the remaining measures once its linkage and SGD provenance are verified and comparison history is confirmed.
