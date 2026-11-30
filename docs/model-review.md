# Model reviews (#15)

Each review picks the top two eligible candidates and the champion. No outside
Trust & Safety analyst is available, so the owner or a teammate acts as the
analyst. K = 250 orders a day is a Product Owner assumption with no source, as
[the top-K decision](decision-log.md#d5-01-the-top-k-measure-uses-k--250-orders-a-day)
and
[the decision that the proxy rule is final](decision-log.md#d18-04--the-proxy-rule-is-final-no-deployed-threshold-or-capacity-source-exists)
record.

## 1. Candidates on the table (validation window, K = 250, seed 0)

The first review used rehearsal runs from one commit in the `laneA-live`
experiment on the team MLflow server. The last column shows which candidates
were registered for that review.

| Rank | Run | Fraud caught at K | Average precision | Registered |
|---|---|---|---|---|
| 1 | HistGradientBoostingClassifier: customer columns compared | 2893 | 0.3716 | yes |
| 2 | RandomForestClassifier: customer columns compared | 2811 | 0.3495 | yes |
| 3 | ExtraTreesClassifier: customer columns compared | 2695 | 0.3434 | no |

HistGradientBoostingClassifier caught 82 more fraud cases than Random Forest at
the same daily review capacity.
[The decision to rank for review and qualify retraining separately](decision-log.md#d15-02--rank-for-review-and-qualify-retraining-separately)
records the ranking rule.

Exploratory runs, which use customer columns, aren't eligible. Adding those
columns changed fraud caught at K by +161 for boosted trees, +14 for random
forest and -81 for extra trees, as PR #164 shows.

## 2. Rule versus model (#18, PR #157)

The final validation-tuned proxy rule flags orders above X = 13.36 SGD from
accounts aged 0 days. It flags 132 validation orders and catches 73 fraud
cases. The boosted-trees model, cut to the same 132 flags, catches 102. It has
30 false flags against the rule's 59, and 6 false flags on loyal orders against
the rule's 0. On the original grid, the result was a tie, 5 each at 7 flags.
PR #157 has the tables and limits.

## 3. Questions for the analyst

1. Is fraud caught at K the right primary measure, and is 250 flags a day a workable load?
2. Is a false flag on a loyal customer acceptable for the extra fraud caught?
   On the proxy comparison, the rank 1 model had 6 and the rule had 0.
3. Do you accept the top-ranked model as champion, with the second as challenger?

## 4. Criterion 3 acting-analyst sign-off

On 24 November 2026 at 15:45 UTC, 23:45 in Singapore, SpiralSky, the Product
Owner, acted as the Trust & Safety analyst and approved all three defaults:

1. Use fraud caught at K = 250 orders a day as the primary measure.
2. Accept the 6 loyal-customer false flags in the X = 13.36 SGD proxy
   comparison in exchange for the extra fraud caught. Monitor loyal-customer
   false flags.
3. Confirm `fraud-candidate` v1 as champion: HistGradientBoostingClassifier,
   2,893 caught, average precision 0.3716. Confirm v2 as challenger:
   RandomForestClassifier, 2,811 caught, average precision 0.3495.

On 27 November 2026, SpiralSky, again acting as the analyst, approved the
[26 November comparison](evidence/15-champion-pick-k250.md). Under
[the 50 MB rule](decision-log.md#d15-03--register-the-best-two-ranked-models-within-50-mb),
the elected pair is HistGradientBoostingClassifier as champion and
ExtraTreesClassifier, at 23,109,193 artifact bytes, as challenger. The
historical Random Forest v2 measured 187,236,750 bytes in the harness, which is
over the 50,000,000-byte limit for this election.

The dated sign-off shows who acted as analyst and what they selected. The
review records don't show that the choice was made early in Sprint 2, so that
part of criterion 3 is still open.

## 5. Sprint 2 election and team registry status

The [historical registry record](champion.md#team-registry-record) and the
[retained-trial rollback](champion.md#verified-retained-trial-rollback) cover
HistGB v1 and Random Forest v2. The later comparison keeps the raw validation
ranking and applies the 50 MB rule to the election. Two candidates were the
highest-ranked within the limit:

- HistGB, rank 1, with 2,893 caught at K and 1,032,894 artifact bytes
- Extra Trees, rank 3, with 2,695 caught and 23,109,193 artifact bytes.

Random Forest, rank 2 with 2,811 caught, measured 187,236,750 bytes in the
harness.

On 29 November, a read of the team registry found the approved Extra Trees run
registered as READY v4 without an alias. The Product Owner directed the team to
keep `champion` on v5 and `challenger` on v6, as they were found. So the
approved Sprint 2 challenger still has no alias. The
[dated evidence](evidence/15-registry-status-2026-11-29.md) records the exact
runs and the status of each criterion. See
[the decision to keep v5 and v6](decision-log.md#d15-07--retain-v5-and-v6-and-record-extra-trees-v4).

## 6. Second review (Sprint 3, 29 Nov 2026)

The second review compared the champion, `fraud-candidate` v5, with the
[combined candidate](decision-log.md#d22-04--joint-preparation-of-combined-v2-country-input-14-day-recency-and-30-day-customer-history),
on the same validation window, K = 250 and seed 0. The combined model caught
3,625 fraud orders at K against 3,403 for v5, which is 222 more. Its average
precision was 0.5367 against 0.4899, and it caught 5,933 at 2K. A read-only
`champion-pick --k 250` ranked it first.

SpiralSky chose the combined candidate on 29 November 2026. It was registered
as `fraud-candidate` v7 without an alias. The
[settings freeze for the final test](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/e7fecbbb865181db6fbbd14fd2647eefd4d2b01f/config/final_test.toml)
pins v7 by number, in `as_trained` mode, and the final test used that version.
After the final test, on 30 November 2026, v7 was promoted to `champion` with
v5 as `challenger`, as
[the decision to promote v7](decision-log.md#d15-08--promote-v7-to-champion-after-the-final-test)
records.
The [dated evidence](evidence/15-registry-status-2026-11-29.md#sprint-3-assessment)
records which run it was.

The combined model was timed with the rest of the pipeline. It is in the
training list that `run-batch` retrains, `team_evaluation_inputs` in
`retrain.py`. So the later rehearsals on 29 November trained and logged it, and
those runs took between 2:16 and 3:05 in total, as the
[failure log](failure-log.md) records. The hotspot rehearsal isn't done, so the
timing check isn't complete for the demo network.

The review was held by messages and a read-only comparison, so this repository
has no meeting minutes.
