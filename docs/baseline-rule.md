# Baseline rule and model comparison

This page defines today's fraud rule, the account age and loyal-customer
definitions it depends on, and how the rule is compared with a model for #18.

Lines 134 to 137 of the specification, `spec.txt`, describe today's rule as
"flag if order value > $X and account is less than 1 day old". Nobody knows
the X the deployed rule uses, so the comparison uses a proxy X tuned on the
validation window. See [Threshold X](#threshold-x-candidate-grid-and-selection-protocol).
Account age is acceptance criterion 2 and the
[loyal-customer definition](#loyal-customer-criterion-3) is criterion 3.

## Rule function

`rules.baseline_rule_flags(order_value, account_age, threshold)` takes three
inputs:

- the cleaned `order_value`, in SGD, as line 521 of `spec.txt` states
- the `account_age_days` column from `account_age_days(...)`
- one threshold in SGD, which must be finite and at least 0.

It flags a row only when the amount is **strictly greater than** the threshold
and the account is **less than one day old**. With whole-day ages, that means
age 0. An amount equal to X isn't flagged, and nor is age 1. It returns
`rule_flag` and `rule_status`, on the input's index and in its row order.

Unusable inputs never flag. A missing, non-numeric or non-finite amount gives
`unusable_amount`. A missing age gives `unusable_age`, whether the age is
missing, unusable, unavailable or negative under the
[table below](#missing-unusable-and-negative-ages). When both fail, the amount
status wins. These rows count as unflagged, so reports must give the count for
each status.

## Account age

`rules.account_age_days(order_date, first_order_datetime)` returns two values
for each row: `account_age_days`, a nullable integer, and `account_age_status`.
Age is `order_date` minus the **date part** of `first_order_datetime`, in whole
calendar days. Clock times are ignored. An order on the same day as the first
order has age 0, whether the first order was at 00:00:00 or 23:59:59. A first
order at 23:59:59 the day before gives age 1.

The input can be raw text in the explicit formats of `temporal.parse_dates`, or
the datetimes that `clean_frame` produces. Both give the same results for valid
dates. Ages use calendar day numbers, so the whole parser range, 1677-09-21 to
2262-04-11, is safe. That includes a first order at 12:00:00 on the earliest
day. A well-formed date beyond that range, such as 9999-12-31, can't be
represented. That row alone gets `unusable_order_date` or
`unusable_first_order`, as an impossible date, and the other rows are
calculated as usual. Cleaning, and which rows a model may score, are unchanged.

## Exception to the timing decisions

`first_order_datetime` is unconfirmed, and
[the decision on customer timing gaps](decision-log.md#d4-02--individual-customer-timing-gaps-and-snapshot-scope)
withholds it from model inputs. The baseline rule uses it anyway, since today's
rule does, so the comparison is with the rule as it really runs. This applies
to the rule only. It doesn't make the field eligible for any model, and reports
must say the rule uses it.

The field is read for account age alone. That limit dates from the commit that
froze the loyal-customer definition before any results, under #18 and #123. It kept
`first_order_datetime` out of loyalty. Later edits to this page correct wording
and checks, and don't widen its use.

## Missing, unusable and negative ages

| Status | Meaning | `account_age_days` |
|---|---|---|
| `valid` | both dates usable, age >= 0 | the whole-day age |
| `missing_order_date`, `missing_first_order` | value absent | NA |
| `unusable_order_date`, `unusable_first_order` | unrecognised format or impossible date | NA |
| `unavailable_order_date`, `unavailable_first_order` | cleaned datetime is NaT and the reason is unknown | NA |
| `negative` | first order dated after the order | NA |

An age is never imputed, set to 0 or clipped. This is a judgement that follows
[the decision on exceptions and customer linkage](decision-log.md#d4-03--exceptions-and-customer-linkage),
which withholds inconsistent customer dates instead of repairing them. Negative
ages are withheld and counted under their own status. When both dates fail, a
missing order date takes precedence over a missing first order.

A missing age can't satisfy "younger than N days", so **the rule doesn't flag
those rows**. They count as unflagged, and they could include fraud the rule
would have caught with complete data. The comparison report should give the
count of each status so this limit stays visible. Such rows exist: in the full
data, 105 orders come before their customer's first-order day and 788 can't be
evaluated, as the decision on customer timing gaps records.

### Cleaned input loses the reason

`clean_frame` turns missing, unrecognised and impossible dates into the same
NaT, so a cleaned datetime alone can't say which it was. Without more
information, a NaT gets `unavailable_order_date` or `unavailable_first_order`.
That means no age, and no claim that the value was truly missing.

`clean_frame` also keeps the exact input in `raw_order_date` and
`raw_first_order_datetime`. Pass them as `raw_order_date=` and
`raw_first_order_datetime=` to restore `missing_*` or `unusable_*` for each
row, the same as calling the function on raw text. A NaT whose raw value should
have parsed stays `unavailable`. So status counts from cleaned input without
the raw columns must not be read as missing counts.

## Loyal customer (criterion 3)

Status: **project assumption**, recorded on 23 November 2026, before the first
recorded comparison that used loyalty. SP-buy gave no definition. The
specification only says the rule "flags loyal customers for no good reason" and
sets no threshold. Issues #18, #123, #124 and #125 contain none, and nor do the
decision log's entries on customer timing, linkage, label delay and the frozen
windows. Operations or the owner can replace it. Change it only with a new
dated entry, made before anyone looks at results.

### Definition

An order is from a loyal customer if the same customer has at least **2
distinct orders in the observed history whose `order_date` falls on a strictly
earlier calendar date** than this order's `order_date`. Otherwise it isn't
loyal. It is either `not_loyal`, with fewer than 2 such orders and a known
identity, or `unknown`, as described below.

The specification gives no number, so the cut is a project assumption. It is
the smallest count that, by judgement, shows repeat buying across separate
days. One earlier order could be a failed first attempt, but two on earlier
days is a pattern. How many customers or orders it covers is **unknown** and
isn't inferred here. The decision on customer timing gaps counts customers with
more than one order, 154,284 of 622,097 linked, but that says nothing about how
many have two orders on strictly earlier dates. The count isn't fitted, tuned
or chosen from outcome distributions.

### Which history is observable

Only orders in the supplied extract count, dated on or after the frozen
training start of 2022-11-12
([the frozen windows decision](decision-log.md#d6-01--frozen-retrospective-windows-and-protected-exposure)).
Earlier activity isn't observed. So a long-standing customer whose history
began before that date can be undercounted, most of all for orders early in the
window. Reports must state this known limit, called left-censoring.

History is read only through the protected loaders, so for an order outside the
locked test interval it never includes that interval. It uses only dates
strictly before the order, so no later order can make an earlier one loyal. It
uses no fraud labels, so the
[30-day label delay](decision-log.md#d4-04--provisional-label-delay-and-strict-historical-eligibility)
doesn't apply, and a prior order counts whether or not it was later labelled
fraud.

### Identity linkage

A customer is the safe pair of `country_code` and `customer_id`. The order
reaches it through the label bridge of `relationships.link_orders_customers`,
following the decision on exceptions and customer linkage. The bridge is called
with `normalize_country=True`, so country formatting matches on every side of
the link. A bare `customer_id` isn't enough. This holds for historical analysis
only, since the mapping at scoring time is unconfirmed. Prior orders are
counted through the same link.

`first_order_datetime` and `num_orders_last_50days` are **not** used. Both are
unconfirmed and withheld under the decision on customer timing gaps, and the
50-day field isn't a lifetime count.

### Duplicates

Orders are counted by distinct `country_code` and `order_id`, using the safe
records that `relationships.unique_records` returns through
`link_orders_customers`. Identical records collapse to one order, which counts
once. That includes rows that become identical after country normalisation.

Only a key shared by *different* records, a conflict, is excluded. All its rows
are dropped and none is picked, so that key neither counts as a prior order nor
can be `loyal` itself. The bridge's label and customer records get the same
collapse and exclusion, so a conflicting label gives no customer link and the
order is `unknown`.

### Same-day orders

Orders on the same calendar date as the current order are never prior. The
order of purchases within a day isn't used, since it's unknown. Two orders
placed on one earlier day count as two.

### Unavailable evidence

The order is `unknown` when its own `order_date` is missing or unusable, or its
customer isn't linked. A prior order isn't counted when its date is missing,
unusable, or on or after the current date, or when it has no safe key.

`unknown` orders are **not loyal**, and they never count as loyal customers.
The report gives their count separately from the not-loyal count, since an
unlinked loyal customer would look new.

| Case, for a current order on 2023-04-01 | Prior orders, same customer | Result |
|---|---|---|
| Exactly the threshold | one on 2023-03-10 and one on 2023-03-31 | `loyal`, 2 prior |
| One short | one on 2023-03-31 | `not_loyal`, 1 prior |
| Same-day only | two others on 2023-04-01 | `not_loyal`, 0 prior |
| One earlier day, two orders | two on 2023-03-31 | `loyal`, 2 prior |
| Exact copy plus another order | the same record, with the same country, order ID and fields, twice on 2023-03-30, plus a different order on 2023-03-31 | `loyal`, 2 prior. The copies collapse to one order. |
| Exact copy only | the same record twice on 2023-03-30 | `not_loyal`, 1 prior |
| Conflicting key | two different records sharing one country and order ID, dated 2023-03-30, plus a different order on 2023-03-31 | `not_loyal`, 1 prior. The conflicting key is excluded. |
| Unknown identity | `customer_id` missing or no safe link | `unknown`, not loyal |
| Unusable prior date | one on 2023-03-31, one with an unparseable date | `not_loyal`, 1 prior |

### Loyalty is not a false positive

Loyalty is a property of the customer's history. It is set before, and
independently of, any rule or model output. A *false flag* is a flagged order
with `is_fraud = 0`. A *false flag on a loyal customer* is a false flag on a
`loyal` order. Loyal customers can commit fraud, and a flag on a loyal customer
can be right, so loyalty never decides the label or makes a flag wrong. Neither
the rule nor any model gets it as an input.

### Evidence on timing

When the definition was frozen, the repository and issue history held no
recorded comparison of a model or the rule against loyal customers. The frozen
windows decision records earlier exploratory analysis of customer fields on the
full extract. That analysis didn't look at loyalty.

### Calculation

`loyalty.loyalty_status(history, comparison, labels, customers)` applies the
definition to frames already limited to the right windows. It returns one row
per comparison row, with the same index and order. Each row holds
`customer_id`, `prior_order_count`, `loyalty_status` and, for `unknown`, a
`reason`: `unsafe_order_key`, `no_label_link`, `no_customer_link` or
`order_date_unavailable`. Prior orders start at the frozen training start in
`config/time_split.toml`. The threshold of 2 is fixed and isn't a parameter.

An order key is unsafe when its records differ. Within one input, records are
compared on all that input's columns, even when the other input lacks one.
Between the two inputs, they are compared on the shared columns. An unsafe key
is unsafe across both inputs. It counts as no order's prior, and its comparison
rows are `unknown` with reason `unsafe_order_key`. Identical overlaps stay
valid.

Country spelling is normalised first and `clean_frame`'s `raw_country_code` is
ignored, so copies that differ only in country format collapse to one order,
before and after cleaning. A date outside the parser range makes only that row
unusable. The comparison uses the result to count false flags on loyal
customers.

## Threshold X: candidate grid and selection protocol

The original grid and objective were fixed before anyone examined order values.
[The decision on the replacement grid](decision-log.md#d18-03--post-hoc-replacement-grid-for-the-proxy-threshold-x)
records the first validation comparison and the later grid built from training
quantiles.
[The decision that the proxy rule is final](decision-log.md#d18-04--the-proxy-rule-is-final-no-deployed-threshold-or-capacity-source-exists)
adopts the training-quantile result as the baseline. The deployed threshold is
unknown.

### Units

`order_value` is in SGD. The rule compares cleaned order values with a strict
`>`.

### Candidate grids

[The baseline rule decision](decision-log.md#d18-01--baseline-rule-account-age-loyalty-and-the-threshold-selection-procedure)
fixed the coarse grid of 50, 100, 200, 500, 1000 and 2000 SGD before order
values were examined. After that first run, the replacement grid decision
recorded a second grid before its rerun. It uses the 0.90, 0.95, 0.99, 0.995,
0.999 and 0.9999 quantiles of cleaned training order values, rounded to two
decimal places with duplicates removed.

### Fitting data

Both grids select X on the frozen validation window `[2023-03-27, 2023-04-17)`,
set in `config/time_split.toml` under the frozen windows decision. The training
window supplies only the quantile candidates. The protected test window
`[2023-04-17, 2023-05-11)` is left out.

### Selection objective

The objective is the same as the main measure from #5, so the rule and the
model are compared on the same footing. It uses the shared #5 evaluator and
selection group: one `order_date`, or `order_date` and country if K is set per
country. K is fixed before results are seen.

1. For each candidate X, compute the rule's flags on the validation window.
   Where a group has more than K flags, rank them by `order_value` from
   highest, break ties by `country_code` then `order_id`, and cut at K. This is
   #18 criterion 4.
2. The primary measure is total labelled fraud caught across all groups after
   the cut. Higher is better.
3. Break ties first by fewer total flags after the cut, then by the larger X.
   Fewer flags means less review work for the same labelled fraud caught. It
   doesn't mean fewer false flags, since an unlabelled flagged order isn't
   known to be non-fraud. The final rule picks exactly one X.

The comparison reports performance at the matched count and at K. Rows with
unusable amounts or ages are unflagged and stay in the denominators, and their
counts are reported.

### The validation-tuned proxy in use

The replacement grid decision selected X = 13.36 SGD from the training-quantile
grid, which was built after the first results. It used K = 250 orders a day,
a Product Owner assumption
([the top-K decision](decision-log.md#d5-01-the-top-k-measure-uses-k--250-orders-a-day)).
The rule caught 73 fraud orders at 132 flags. A fresh fit of the
[boosted-trees candidate from PR #152](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/pull/152)
caught 102 at the same number of flags. The decision that the proxy rule is
final adopts this proxy as the baseline. Selection and comparison used the same
validation window. No final-test scoring was run for this comparison.

### Earlier result on the coarse grid

The coarse grid selected X = 50 SGD. The rule and the same boosted-trees
candidate each caught 5 fraud orders at 7 matched flags. The rule flagged no
orders at X = 100 SGD or higher.

| Criterion | Evidence |
|---|---|
| 1. Rule and threshold | The specification gives the rule and leaves the deployed X unknown. The candidate grids above record the validation tuning. The Product Owner accepted the labelled proxy X = 13.36 SGD and assumed K = 250 a day in [the record of the outcome and criteria status](decision-log.md#d18-07--18-outcome-criteria-status-and-score-file-key-check). |
| 2. Account age | [Account age](#account-age) defines whole calendar days. Only the rule uses the unconfirmed first-order date. Missing or negative ages are unflagged, with status counts and tests. |
| 3. Loyalty | The [definition](#loyal-customer-criterion-3) was frozen before the first recorded comparison using loyalty. It needs at least two distinct orders, each dated before the current order. The report links orders to customers through the label bridge, looking back, and whether that link exists at scoring time is unconfirmed. |
| 4. Matched selection | The shared #5 evaluator caps the rule at K by amount, matches each group's rule count with the [champion picked under #15](https://github.com/Glowing6635/MLOps-Fraud-Prediction-CA1/pull/161), and also reports that champion at K. [The decision to verify the registered score pairs](decision-log.md#d18-08--verify-the-registered-score-pairs-before-finalizing-18) ties those validation scores to READY HistGB v1, through the protected replay and a signed-in read of the team registry's metadata. |
| 5. Report measures | The [validation result](#result-rule-versus-the-15-champion-re-score-validation-window) reports, for all three selections, fraud caught, the SGD sum of flagged fraud order values, false flags, and false flags on loyal orders. |
| 6. Target | The champion caught 102 fraud orders against 73 for the rule, at 132 flags each. |

These figures apply to the pinned v1 package and the frozen validation window.
The final holdout stayed locked.

## Comparison with a model (criteria 4 to 6)

`rule_comparison.py` applies the protocol above to the #5 evaluator's groups in
`top_k`: one `order_date`, or `order_date` and `country_code` when K is per
country. K is 250 a day, a Product Owner assumption and not a Trust & Safety
figure.

- `select_threshold(orders, account_age, k)` fits X on the supplied validation
  window over the supplied candidate grid. It returns the chosen X and the
  candidate table. The result is a **validation-tuned proxy**.
- `compare(...)` cuts the rule's flags to K per group by `order_value`, cuts
  the model to the rule's count per group, and also reports the model at K. For
  each it gives flags, fraud caught, fraud exposure, false flags and false
  flags on loyal orders. Fraud exposure is the sum of `order_value` over
  flagged fraud. It also gives the rule status counts, the loyalty counts, and
  whether the model caught strictly more fraud.
- Account age comes from `account_age_days` and loyalty from `loyalty_status`.
  The report prints the doubt about `first_order_datetime`, the left-censoring
  of loyalty history, and the candidate table when it fits a threshold.

The shared #5 evaluator supplies the flag and fraud counts. The report uses its
`select_top_k` row masks for the rule cut, the matched model cut and the model
at K. It computes exposure and loyal false flags from the selected rows.

Run the report with the base CSVs and a score for every labelled validation
order. The scores file has `country_code`, `order_id` and `score` columns.
Order IDs are matched as literal text, including `NA` and leading zeros. Each
matched score must be a finite number.

```sh
uv run rule-report --data-dir data --scores scores.csv --k 250 --grid training-quantiles
```

Use `--grid original` for the earlier coarse-grid comparison. The report reads
training history and validation through the protected loader from #6. A linked
first-order timestamp outside the parser's range counts as an unusable age, and
the order stays in the comparison. If the validation window has no labelled
orders, the report exits with an error before it fits a threshold or gives a
verdict. That holds even when a threshold is supplied.

## Result: rule versus the #15 champion re-score (validation window)

The test-window result, scored once at the frozen X, is in
[the final test-window scoring](final-test.md).

This result was run on 26 November 2026. The scores came from
`uv run champion-scores`, saved to `output/champion-validation-scores.csv`
([the offline re-score decision](decision-log.md#d18-06--champion-validation-scores-are-an-offline-re-score)).
The report came from
`rule-report --scores … --k 250 --grid training-quantiles`. The rule is
`order_value > 13.36 SGD` with account age 0 days, a **validation-tuned
proxy**.

These candidate X values were tested on validation:

| X (SGD) | Flags | Fraud caught |
|---:|---:|---:|
| 13.36 | 132 | 73 |
| 17.72 | 64 | 34 |
| 31.14 | 19 | 11 |
| 38.78 | 11 | 7 |
| 61.32 | 2 | 2 |
| 119.41 | 0 | 0 |

On 28 November 2026, between 05:28 and 05:31 UTC, the registry replay in the
retained trial matched all 101,190 validation keys and scores from the offline
re-score exactly, in order. The largest absolute difference was 0. The report
then ran with the frozen X = 13.36 SGD and K = 250 a day across all countries.
It applied each day's rule flag count to the matched model selection and
reported the model at K separately. The table below is that trial report. It
reproduced all 15 earlier values.

| Flags | Count | Fraud caught | Fraud exposure (SGD) | False flags | False flags, loyal |
|---|---:|---:|---:|---:|---:|
| Rule | 132 | 73 | 1,646.24 | 59 | 0 |
| Champion, matched to the rule's count | 132 | 102 | 625.36 | 30 | 6 |
| Champion at K (250 a day) | 5,250 | 2,893 | 33,650.06 | 2,357 | 663 |

An offline replay also reproduced all 15 values on the same 101,190 labelled
validation orders. It used the offline re-score with
`--k 250 --threshold 13.36 --threshold-source 'D18-04 validation-tuned proxy (frozen)'`.
The decision to verify the registered score pairs records the evidence digests
and the checks on the registered package.

The population was 101,190 labelled validation orders:

- account-age status: `valid` 101,109, `unusable_first_order` 71, `negative` 10
- rule status: `flagged` 132, `not_flagged` 100,977, `unusable_age` 81
- loyalty: `not_loyal` 74,686, `loyal` 26,504.

### Verdict

The model beat the rule on fraud caught at the same number of flags, 102
against 73. Two limits matter:

- The rule identified more **fraud exposure**, 1,646.24 SGD against 625.36. The
  rule targets large orders from new accounts, and the model catches more but
  smaller orders. So the model wins on count, which is the #18 target, and not
  on value.
- The model's matched flags include 6 false flags on loyal orders, against 0
  for the rule.

X was selected on the same validation window, which favours the rule.

### Registry checks

On 28 November 2026, between 02:55 and 02:57 UTC, a protected replay from the
team registry matched every key and score, in order, on the 101,190 frozen
validation orders. Using the saved champion at the same proxy threshold and K,
it reproduced all 15 values. At 15:50:26 UTC the same day, a signed-in read of
the metadata in `laneA-live`, experiment `2`, confirmed v1's historical
run-relative source and the READY logged model from that run. Historical v1
didn't pass the newer exact check on its source and download location. The
read didn't download the artifact or replay scores.

The retained trial's rebind checked two downloads of numeric v1, one before
scoring and one after the report. Both matched the five approved files and
loaded the pipeline. The signed-in metadata tied both downloads to the trial's
logged model and run. It matched the registry source and download URI to the
logged model's exact artifact URI. The optional registry `model_id` was
missing. The aliases stayed at READY `champion` v1 and READY `challenger` v2,
with `previous` tags 2 and 1. These downloads came from the retained trial
registry.

Regenerate the report if the loyalty definition in criterion 3 changes. If a
later review accepts a new champion on the team server, including a possible
successor from #22, repeat score parity and the report against its pinned
artifact.

## Verify the exact registered champion's validation scores

Use the authorised read route to the team registry, with redirects turned off.
The `champion` alias must be READY `fraud-candidate` v1 from run
`9c3a59771cf8499d92972f5c7873e280`. During the protected replay, the alias
source and the version's download URI both returned the run-relative form
`runs:/<run ID>/model`. For that form, check that:

- the run's `model` artifact directory has no legacy files
- the run lists the pinned model as its only model output
- a paged search of logged models for name `model` and that source run returns
  exactly `m-34712ed5add845fe838835bd2107ec47`
- that logged artifact is READY and points back to the run.

Stop the pinned replay if the alias has moved, the run-relative source is
ambiguous, or the artifact is incompatible. If a new binding is accepted, or
the reviewer asks for a fresh read, the owner of #18 and an authorised team
registry reader must check the binding. For a changed binding, pin the new run
and artifact, and repeat score parity and the fixed-X report before using it in
the comparison.

Check that the source run is in experiment `2` at commit
`77837c6f1d3dc73b55b24c50479c0065b97511eb` and records:

- K = 250 and seed 0
- `exploratory=False`
- the current cleaning policy
- matching base CSV digests
- validation from 2023-03-27 to 2023-04-17, end excluded
- 101,190 validation orders.

Download only the pinned artifact, from the authorised proxy with redirects
turned off, into a private directory. Check the run and model identifiers in
its `MLmodel` manifest against the pinned values, then check the alias again.

Set `D18_MODEL_DIR` to that private model bundle, `APPROVED_DATA_DIR` to the
approved frozen snapshot, and `D18_REFERENCE_CSV` to the original private
offline re-score export. Run from the checkout that contains the verifier, with
dependencies installed by `uv sync --locked`. The commands score locally
through the guarded validation loader, then delete the temporary score CSV.

```bash
(
  set -eu
  umask 077
  score_dir=$(mktemp -d)
  export REGISTERED_SCORES="$score_dir/registered.csv"
  trap 'if [ -f "$REGISTERED_SCORES" ]; then rm -- "$REGISTERED_SCORES"; fi; rmdir -- "$score_dir"' EXIT
  uv run --locked --offline python - <<'PY'
import os
from hashlib import sha256
from pathlib import Path

import mlflow.sklearn

from mlops_fraud_prediction_ca1.training import load_window


def require(condition, message):
    if not condition:
        raise SystemExit(message)


reference = Path(os.environ["D18_REFERENCE_CSV"])
require(
    sha256(reference.read_bytes()).hexdigest()
    == "caa580e6638b1ed76fd8a06aed1e54d7f70feebd3ca4510761494a4c33d2c095",
    "Reference SHA-256 differs from D18-06.",
)
keys, features = load_window(os.environ["APPROVED_DATA_DIR"], "validation", False)
require(len(keys) == 101190, "Validation row count differs from D18-06.")
model = mlflow.sklearn.load_model(os.environ["D18_MODEL_DIR"])
require(list(model.classes_) == [0, 1], "Unexpected probability class order.")
rows = keys[["country_code", "order_id"]].astype(str)
rows["score"] = model.predict_proba(features)[:, 1]
rows.sort_values(["country_code", "order_id"], kind="stable").to_csv(
    os.environ["REGISTERED_SCORES"], index=False, float_format="%.17g", lineterminator="\n"
)
PY

  date -u +%Y-%m-%dT%H:%M:%SZ
  uv run --locked --offline python -m mlops_fraud_prediction_ca1.verify_registered_scores \
    "$D18_REFERENCE_CSV" "$REGISTERED_SCORES"

  uv run --locked --offline rule-report --data-dir "$APPROVED_DATA_DIR" \
    --scores "$REGISTERED_SCORES" --k 250 --threshold 13.36 \
    --threshold-source 'D18-04 validation-tuned proxy (frozen)'
)
```

Publish only the UTC time of the check, the artifact identity, the key columns,
both score files' SHA-256 digests and counts, and the match result or the
aggregate reason it failed. If the provenance can't be established or the
artifact can't be read, this attempt leaves parity unverified for that target.
Keep CSVs, individual keys and scores, local paths and credentials private.

The verifier compares the literal `country_code` and `order_id` keys in their
exported order. It needs finite scores within an absolute tolerance of `1e-12`
and zero relative tolerance. A match at that tolerance can still change a tie
at a selection cut-off. So confirm the comparison is unchanged with the
aggregate `rule-report` output before treating criteria 4 to 6 as evidenced for
the exact registered artifact. If the score check fails, keep the earlier
result as provisional and send the aggregate failure to the coordinator, as
their request of 26 November asks.
