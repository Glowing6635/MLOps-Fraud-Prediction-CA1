# Impact on the final test window (#34)

At the same 154 order flags, v7 caught **112 labelled fraud orders** and the
rule caught **91**. The model caught 21 more fraud orders, 23.08% more, and
flagged 21 fewer orders labelled non-fraud. Three measures are still
unverified: the SGD exposure, the number of distinct loyal customers wrongly
flagged, and the customer-level intervals.

## Source and comparison

Team MLflow recorded the final-test run as `FINISHED` on 29 November 2026 at
16:01:57 UTC. It scored `fraud-candidate` v7 in `as_trained` mode, from the
scoring commit the run records. v7 has no alias, and `champion` is on v5. The
[settings freeze for the final test](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/e7fecbbb865181db6fbbd14fd2647eefd4d2b01f)
records the version, the mode, K, the rule threshold of SGD 13.36 and a minimum
of two prior orders for loyalty.
[The criterion for reading the result](../decision-log.md#d34-01--criterion-for-reading-the-model-versus-rule-result)
was [first committed](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/commit/909d2ac)
on 23 November.

The test window ran from 17 April to 10 May 2023, inclusive. It had 124,989
orders, of which 15,584 were labelled fraud, 12.47%.
[The top-K decision](../decision-log.md#d5-01-the-top-k-measure-uses-k--250-orders-a-day)
sets K at 250 orders a day across all countries, as a Product Owner assumption.
The [comparison method from #18](../baseline-rule.md#comparison-with-a-model-criteria-4-to-6)
caps the rule at K per date and selects the same number of highest-scored model
orders on each date. The rule flagged 154 orders across the whole window, so
every date had fewer than 250 rule flags. The model's results at full capacity
are shown next to the matched comparison.

| Policy | Order flags | Fraud orders caught | Flagged orders labelled non-fraud | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rule, capped at K | 154 | 91 | 63 | 59.09% | 0.58% |
| Model, matched to the rule by date | 154 | 112 | 42 | 72.73% | 0.72% |
| Model, K = 250/day | 6,000 | 3,199 | 2,801 | 53.32% | 20.53% |
| Model, 2K = 500/day | 12,000 | 5,829 | 6,171 | 48.58% | 37.40% |

Precision is fraud caught divided by flags. Recall is fraud caught divided by
the 15,584 fraud orders in the window. Flagged orders labelled non-fraud are
flags minus fraud caught. At the same review volume, matched precision rose by
13.64 percentage points.

Doubling model capacity added 6,000 flags, 2,630 fraud catches and 3,370
flagged orders labelled non-fraud. The added flags had 43.83% precision.
Overall model recall rose by 16.88 percentage points, calculated before
rounding, and precision fell by 4.74 percentage points. Model average precision
over the window was 0.4123. No date reached the rule's cap at K. So raising
that cap to 2K would leave the rule's 154 flags and 91 catches unchanged under
the frozen method.

## Interpretation and remaining acceptance evidence

The results use the supplied meaning of `is_fraud`: 1 means fraud and 0 means
non-fraud. Review coverage, reversals and when labels become final are unknown.
Missing labels are unknown. The 30-calendar-day delay before labels are used in
historical features is provisional, and Operations hasn't measured it. Review
costs are left out. Earlier exploratory analysis of the full extract included
this window. The run's own metadata doesn't show how many formal test-window
comparisons came before the final run, so that needs confirming from the run
history. See the decision log on
[label delay](../decision-log.md#d4-04--provisional-label-delay-and-strict-historical-eligibility),
[label meaning](../decision-log.md#d4-05--supplied-target-definition-versus-review-completeness)
and [the frozen windows](../decision-log.md#d6-01--frozen-retrospective-windows-and-protected-exposure).

| #34 criterion | Evidence and remaining input |
| --- | --- |
| 1. Decision before the result | The reading criterion was committed before the final-test run, separately from the settings freeze. |
| 2. Same-score comparison at equal flags | The final run records both fraud counts at 154 matched flags, with the model at K shown separately. The published #18 method defines the match per date. |
| 3. SGD exposure, distinct loyal customers and window fraud | The window has 15,584 labelled fraud orders. Exposure identified is the sum of verified SGD order values for flagged fraud. It measures neither savings nor prevented loss. Exposure by policy, and its matched difference, need the same run's flags joined to verified SGD amounts, or approved sums per policy. Distinct loyal customers wrongly flagged, and their matched difference, need deduplicated linked country and customer keys and the frozen loyalty indicator on flagged orders labelled non-fraud, or approved distinct counts. The count and SGD contribution of unlinked fraud also need linkage and flag evidence from the same run, or approved aggregates. |
| 4. Paired 95% intervals | Both model-minus-rule intervals are pending. The reading criterion specifies 1,000 paired customer-level draws with seed 34, and holds unlinked fraud exposure fixed. The calculation needs each linked customer's contribution under both policies from the same run, including customers who contribute zero, plus the fixed difference in unlinked exposure. An approved equivalent set of sufficient statistics would also do. The matched order counts alone can't settle the criterion. |
| 5. Assumptions, review costs and comparison history | The label assumptions and the exclusion of review costs are stated above. The count of earlier formal comparisons is still pending. |
| 6. Capacity chart | The table gives two model count points from the same run, and the rule's logged count at K, which also applies at 2K by the cap argument above. A count and SGD chart across capacities needs the same scores, frozen rule flags, labels and verified SGD amounts. Approved count and exposure totals for both policies at each capacity shown would also do. |

The [published impact-report command](../impact-report.md#csv-and-report) takes
an authorised scored CSV with nine per-order columns, the exact run ID of the
evaluation, the full freeze commit and a checked count of earlier comparisons.
It also has a synthetic mode for checking the command. This report uses the
final run's logged aggregates and the arithmetic above. The authorised
evaluator can use the existing export to complete the remaining measures, once
its linkage and SGD provenance are checked and the comparison history is
confirmed.
