# SpiralSky candidate: v1 diagnosis and v2 proposal (issue #22)

This page records the weakness found in SpiralSky's v1 candidate and the change
proposed for v2, with the offline evidence behind both. It was written before any v2
run was logged, so nothing here changed the shared MLflow server or the registry. The
v2 run itself is in [model-v2-run.md](model-v2-run.md).

## What was scored

- **Candidate (v1):** `HistGradientBoostingClassifier` from
  `models.boosted_trees_model()`, on the four allowed order columns
  (`collect_type`, `payment_method`, `order_value`, `num_items_ordered`), with seed 0
  and no class weighting. It is version 1 of the registered model `fraud-candidate`
  and the champion described in [champion.md](champion.md), whose validation run is in
  MLflow.
- **How it was scored:** this work had no access to the tracking server or its
  credentials. So the candidate was refitted offline from the local CSVs, with the same
  harness code (`training._load_window`, `top_k.evaluate_top_k`) and the frozen
  training and validation windows (#6). The refit reproduces the registered result
  exactly: 2893 fraud caught at K = 250 a day and average precision 0.3716, over
  101,190 labelled validation orders (13,066 fraud) from 2023-03-27 to 2023-04-16.
  The slices below come from that refit, not from a logged run. The harness now logs
  slice tables for every run ([model-v2-run.md](model-v2-run.md)).
- **K:** 250 orders a day in total, as
  [the decision that sets K](decision-log.md#d5-01-the-top-k-measure-uses-k--250-orders-a-day)
  says. The slices use the orders the model selects under that rule, so the country
  shares add up to the 5,250 selected orders.

The order-value bands are `[0,3)`, `[3,5)`, `[5,8)`, `[8,13)`, `[13,30)` and
`[30,∞)`. Order value is in the data's currency unit, with a median of 5.45 and a 99th
percentile of 30.7. Each band holds roughly 10 to 28% of orders, except the top one,
which holds 1%.

## Where v1 loses fraud

"Caught" means fraud inside the daily top 250. "Missed" means fraud in the window that
isn't selected. There are 13,066 fraud orders in all, and 5,250 selections can catch at
most 5,250 of them, so recall at K can't go above 40%.

By country:

| Country | Orders | Fraud rate | Selected | Caught | Precision at K | AP | AUC |
|---|---|---|---|---|---|---|---|
| PK | 18,196 | 38.7% | 3,059 | 2,080 | 0.68 | 0.553 | 0.652 |
| BD | 6,567 | 33.6% | 892 | 514 | 0.58 | 0.497 | 0.627 |
| PH | 32,834 | 5.9% | 649 | 83 | 0.13 | 0.079 | 0.568 |
| MY | 35,421 | 3.9% | 329 | 105 | 0.32 | 0.105 | 0.644 |
| TH | 8,172 | 6.4% | 321 | 111 | 0.35 | 0.196 | 0.678 |

By payment method, for methods with at least 1,000 orders:

| Payment method | Orders | Fraud rate | Selected | Caught | AUC |
|---|---|---|---|---|---|
| payment on delivery | 31,167 | 17.8% | 1,475 | 669 | 0.621 |
| generic creditcard | 8,181 | 32.0% | 1,256 | 803 | 0.687 |
| jazzcash wallet | 1,572 | 55.3% | 1,416 | 840 | 0.711 |
| cybersource | 13,004 | 3.2% | 114 | 44 | 0.688 |
| credit card | 12,174 | 8.1% | 194 | 148 | 0.665 |
| antfinancial gcash | 12,000 | 6.0% | 20 | 4 | 0.521 |
| online banking | 11,673 | 3.8% | 78 | 45 | 0.636 |
| antfinancial bkash | 2,032 | 30.0% | 517 | 258 | 0.660 |
| balance | 3,070 | 16.6% | 93 | 50 | 0.662 |

By order-value band:

| Band | Orders | Fraud rate | Selected | Caught | Recall at K | AUC |
|---|---|---|---|---|---|---|
| [0,3) | 22,843 | 17.6% | 1,025 | 561 | 0.14 | 0.714 |
| [3,5) | 22,165 | 12.9% | 913 | 522 | 0.18 | 0.772 |
| [5,8) | 27,971 | 9.4% | 881 | 528 | 0.20 | 0.749 |
| [8,13) | 17,165 | 10.5% | 890 | 502 | 0.28 | 0.760 |
| [13,30) | 9,950 | 13.9% | 1,037 | 534 | 0.39 | 0.770 |
| [30,∞) | 1,096 | 33.4% | 504 | 246 | 0.67 | 0.699 |

The confusion matrix at K follows from these counts. The model flags 5,250 orders, 5.2%
of the 101,190. Of those, 2,893 are fraud and 2,357 are false alarms. It misses 10,173
fraud orders.

### Reading the slices

1. **Most missed fraud is in low-value orders in two countries.** PK and BD hold 54%
   and 17% of the fraud, and 58% and 17% of the selections. Inside PK, the `[0,3)`
   band alone has 2,774 fraud orders, and only 326 of them are caught. The ranking
   gets better as value rises: PK precision is 0.49 in `[0,3)` and 0.89 in `[13,30)`.
2. **Within a country, the model separates fraud only weakly.** Country isn't a v1
   model input, so the model reaches country mostly through the payment method. The
   AUC within each country is 0.57 to 0.68, against 0.76 overall. So much of the
   apparent skill comes from differences between countries and payment methods, not
   from anything about the order itself. PH is the clearest case: 649 selections, 83
   caught.
3. **Payment on delivery loses the most fraud.** It carries 43% of the fraud, 5,550
   orders, yet only 669 are caught (AUC 0.62).
4. **The order columns have little left to give.** Offline refits on the validation
   window found nothing beyond noise:
   - Adding order value per item gave 2858 caught.
   - Adding day of week gave 2856.
   - Adding day of month gave 2846.
   - Four variants with more capacity or more regularisation gave 2853 to 2879.

   Every result is below v1's 2893, and average precision stays at 0.367 to 0.370. Fit
   time was 2 to 4 seconds. The weakness is missing information, not model capacity or
   tuning.

## Weakness stated for the run description

v1 ranks fraud mainly by how common fraud is in each country and payment method, since
the four allowed order columns carry little signal within a country. Order-only
variants, such as value per item, weekday, or deeper or more regularised trees, don't
help. So low-value payment-on-delivery orders in PK, BD and PH go uncaught.

## v2 change proposed

**Add three customer-history counts, built from order dates and delayed labels, to the
same boosted-trees model.** The customer is identified by `country_code` and
`customer_id`. For each scored order:

- `n_prior_orders` counts the customer's labelled orders with an `order_date` strictly
  before this order's date.
- `n_prior_labelled_30d` counts the customer's labelled orders dated more than 30 days
  before. The 30 days is the assumed label delay, passed as
  `ASSUMED_LABEL_DELAY_DAYS`.
- `n_prior_fraud_30d` counts how many of those were fraud.

Rows with no customer ID get zeros. The history uses only the labelled orders the
harness already loads. Each order's history comes from earlier rows only. So training
orders see history from their own past, and validation orders see history from training
and from earlier validation days.

The code applies the date rule with a running count per customer and `pd.merge_asof`
on strictly earlier dates, not with `historical_order_mask`. A test compares it with a
simple brute-force version and with `historical_order_mask`.

Offline evidence, from the same refit with the same seed and windows, on validation
only:

| Variant | Fraud caught at K | Average precision |
|---|---|---|
| v1 | 2893 | 0.3716 |
| v1 + `n_prior_orders` | 2867 | 0.3805 |
| v1 + `n_prior_labelled_30d`, `n_prior_fraud_30d` | 3042 | 0.4186 |
| v1 + all three | 3042 | 0.4239 |

So the primary measure rises by 149 caught (+5.2%), and average precision rises by
0.047 to 0.052. Only 6% of validation orders have a customer with earlier fraud whose
label has arrived, and 44% have any earlier order. The gain is concentrated there: the
repeat-fraud signal works on the part of the data where it exists.

### How to read the change in the primary measure

The primary measure is fraud caught at K = 250 a day over the whole validation window.
Ties are broken by average precision, then by run ID (#5). v2 must be compared with v1
at the same K, windows, cleaning policy and row counts, as [champion.md](champion.md)
describes.

Order-only variants moved the count by up to 50 either side of v1 (2846 to 2893). So
read a change of under about 50 as noise, and a gain of 100 or more as a clear win. Put
the run description's number next to v1's 2893 and 0.3716.

The per-country, per-payment and per-band tables above are for v1 only. v2's slices
are in [model-v2-run.md](model-v2-run.md). They don't match the prediction that the
gain would come from low-value and payment-on-delivery orders in PK and BD, with no loss
in TH, MY or the `[30,∞)` band. The gain is in MY, PH and BD. PK, TH and the `[8,13)`,
`[13,30)` and `[30,∞)` bands lose fraud caught.

## Open questions and risks

These needed a decision before the v2 run was logged on the team server.

- **Decision recorded, acceptance open.** SpiralSky owns this, with a review by
  Glowing6635. The decision log keeps `customer_id` out as a direct feature and limits
  the model to the four order columns. History counts are features derived from a
  customer link, which the decision log allows only as a disclosed experiment with an
  explicit delay. The [decision log](decision-log.md) records the new input rule for the
  history counts and the 30-day assumption, which Operations had not confirmed.
  The team had yet to accept v2 as a challenger.
- **Availability at scoring time.** The batch and database readers (#20, #25) must
  supply the same history as of the scoring date. The offline history uses only the
  labelled orders in the CSVs, so the production query must reproduce it. The packaged
  model (#16) must carry the history step or its inputs.
- **Label delay.** The 30-day delay is an assumption. A shorter real delay would only
  raise the signal, and a longer one would shrink it.
- **Validation window only.** The result tunes nothing but the feature set. It was
  measured once on validation, and must not be checked against the locked test window
  (`test_locked = true`).
- **Alternatives not pursued.** Class weighting is a separate change, owned in #17.
  Calibrating per country can't fix a lack of signal within a country.
- **Training time.** The v2 fit adds a group-by over about 820,000 rows. The offline
  prototype ran in well under a minute. It still had to be measured against the 85 s
  allowed for training and logging in #25 before v2 joined the list of models
  retraining trains.

## Not covered

- The logged v2 run, its MLflow description and its artifacts (#22).
- The Sprint 3 repeat of the #15 review and the entry in the #25 training list, due by 25 Nov.
- Glowing6635's candidate. This page covers SpiralSky's only.
- Notebook tables or charts, which need the owner's approval first.
