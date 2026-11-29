# First model review (PBI #15)

The review picks the top 2 eligible candidates and the champion. The owner or a
teammate acts as the Trust & Safety analyst: Trust & Safety is a persona in the
course brief, so no outside analyst is available, and K = 250 orders a day is a
Product Owner assumption with no source (D5-01, D18-04).

## 1. Candidates on the table (validation window, K = 250, seed 0)

The first review used rehearsal runs from commit `77837c6` in the
`laneA-live` experiment on the team MLflow server. The registration column
records which candidates were registered for that review.

| Rank | Run | Fraud caught at K | Average precision | Registered |
|---|---|---|---|---|
| 1 | HistGradientBoostingClassifier: customer columns compared (9c3a59771cf8499d92972f5c7873e280) | 2893 | 0.3716 | yes |
| 2 | RandomForestClassifier: customer columns compared (9a40f8f5e35a48ddb39a97f9f052dcad) | 2811 | 0.3495 | yes |
| 3 | ExtraTreesClassifier: customer columns compared (8af9db9f95e543cfbfebdef82545322c) | 2695 | 0.3434 | no |

HistGradientBoostingClassifier caught 82 more fraud cases than Random Forest
at the same daily review capacity. [D15-02](decision-log.md#d15-02--rank-for-review-and-qualify-retraining-separately)
records the ranking rule.

Exploratory (with-customer-columns) runs are not eligible. Differences with and
without those columns: boosted trees +161, random forest +14, extra trees -81 fraud
caught at K (PR #164).

## 2. Rule versus model (#18, PR #157)

The final #18 validation-tuned proxy rule flags orders above X = 13.36 SGD
from accounts aged 0 days. It flags 132 validation orders and catches 73 fraud
cases. The boosted-trees model cut to the same 132 flags catches 102, with 30
false flags (rule: 59) and 6 false flags on loyal orders (rule: 0). The
original-grid result was a 5-5 tie at 7 flags. See PR #157 for the tables and
limits.

## 3. Questions for the analyst

1. Is fraud caught at K the right primary measure, and is 250 flags a day a workable load?
2. Is a false flag on a loyal customer (rank 1 model: 6 vs the rule's 0 on the proxy
   comparison) acceptable for the extra fraud caught?
3. Do you accept the top-ranked model as champion, with the second as challenger?

## 4. Criterion 3 acting-analyst sign-off

On 2026-11-24 at 15:45 UTC (23:45 SGT), SpiralSky (Product Owner) acted as the
Trust & Safety analyst (course persona per D18-04) and approved all three
defaults:

1. Use fraud caught at K = 250 orders per day as the primary measure (D5-01).
2. Accept the 6 loyal-customer false flags in the X = 13.36 SGD proxy comparison
   in exchange for the extra fraud caught. Monitor loyal-customer false flags.
3. Confirm `fraud-candidate` v1 (HistGradientBoostingClassifier, run
   `9c3a59771cf8499d92972f5c7873e280`, 2,893 caught, AP 0.3716) as champion and
   v2 (RandomForestClassifier, run `9a40f8f5e35a48ddb39a97f9f052dcad`, 2,811
   caught, AP 0.3495) as challenger.

On 2026-11-27, SpiralSky, acting as the Trust & Safety analyst, approved
[comparison `81dbb7f3`](evidence/15-champion-pick-k250.md). Under D15-03, the
elected pair is HistGradientBoostingClassifier (`9c3a5977`) as champion and
ExtraTreesClassifier (`8af9db9f`, 23,109,193 artifact bytes) as challenger.
The historical Random Forest v2 measured 187,236,750 bytes in the harness and
exceeds the 50,000,000-byte limit for this election.

The dated sign-off establishes the acting analyst and the selections. The
available review records do not establish that the choice was made early in
Sprint 2. That part of criterion 3 remains open.

## 5. Sprint 2 election and team registry status

The [historical registry record](champion.md#team-registry-record) and
[retained-trial rollback](champion.md#verified-retained-trial-rollback) cover
HistGB v1 and Random Forest v2. The later comparison preserves the raw
validation ranking and applies the
[D15-03 size rule](decision-log.md#d15-03--register-the-best-two-ranked-models-within-50-mb)
to the election. HistGB (rank 1, 2,893 caught at K, 1,032,894 artifact bytes)
and Extra Trees (rank 3, 2,695 caught, 23,109,193 artifact bytes) were the two
highest-ranked candidates within the limit. Random Forest (rank 2, 2,811 caught)
measured 187,236,750 bytes in the harness.

On 29 November, the team registry readback found the approved Extra Trees run
registered as READY v4 without an alias. The Product Owner directed the team to
retain the observed `champion` v5 and `challenger` v6 bindings. The approved
Sprint 2 challenger therefore remains unaliased. The
[dated evidence](evidence/15-registry-status-2026-11-29.md) records the exact run
IDs and criterion status. See
[D15-07](decision-log.md#d15-07--retain-v5-and-v6-and-record-extra-trees-v4).

## 6. Second review (Sprint 3, 29 Nov 2026)

The second review compared the champion, `fraud-candidate` `v5`, with the combined candidate from [D22-04](decision-log.md), using the same validation window, K = 250 and seed 0. The combined model caught 3,625 frauds at K against 3,403 for `v5`, which is 222 more, and its average precision was 0.5367 against 0.4899. It caught 5,933 at 2K. A read-only `champion-pick --k 250` ranked it first.

SpiralSky chose the combined candidate on 29 November 2026. It was registered
as `fraud-candidate` v7 without an alias. The
[#23 freeze](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/blob/e7fecbbb865181db6fbbd14fd2647eefd4d2b01f/config/final_test.toml)
pins numeric v7 in `as_trained` mode. The reported assessment used that
binding. The [dated evidence](evidence/15-registry-status-2026-11-29.md#sprint-3-assessment)
records the run identity.

The combined model was timed with the rest of the pipeline. The training list that `run-batch` retrains includes it (`team_evaluation_inputs` in `retrain.py`), so the later rehearsals on 29 Nov trained and logged it, and those runs took between 2:16 and 3:05 in total ([failure log](failure-log.md)). The hotspot rehearsal is not done, so the timed check is not complete for the demo network.

The review was made by messages and a read-only comparison, so this repository holds no minutes of a meeting.
