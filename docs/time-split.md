# Fixed time windows for reading data (issue #6)

`config/time_split.toml` holds the window dates and the access settings, under version
control. By default the code finds this file relative to the source checkout, whatever
the working directory. Code installed outside this checkout must pass `config_path`.
A missing or malformed file raises an error and never falls back to an unlocked read.

```python
from mlops_fraud_prediction_ca1.data import load_base_data, load_category_data

customers, training_orders, labels = load_base_data("data", purpose="train")
_, validation_orders, validation_labels = load_base_data("data", purpose="validation")
# Default purpose="analysis" excludes exactly the frozen test interval.
# Category spellings and blank tokens use the same protected read boundary.
categories = load_category_data("data")
print(training_orders.attrs["split_audit"])
```

Each `purpose` can read these order dates:

| Purpose | Dates it can read |
| --- | --- |
| `train` | `[2022-11-12, 2023-03-27)`, whether or not the test window is unlocked |
| `validation` | `[2023-03-27, 2023-04-17)`, whether or not the test window is unlocked |
| `analysis`, locked | From 12 Nov onwards, except `[2023-04-17, 2023-05-11)` |
| `final_evaluation` | Only `[2023-04-17, 2023-05-11)`. Needs `final_evaluation_enabled=true`. |
| `analysis`, unlocked | Every valid date from 12 Nov onwards |

The 2,341 orders on 11 May are left out of the frozen evaluation and reported
separately. General analysis includes that day and later batches, but must never be
used in place of `train`. Once the final evaluation is logged, setting
`test_locked=false` widens analysis. Train and validation stay fixed.

Training on released batches doesn't use these windows. It reads from the team
database, and refuses to start unless `test_locked = false` and
`final_evaluation_enabled = false`. See [retraining.md](retraining.md).

## Splitting rows in memory

`split_orders(frame, purpose=..., config_path=...)` in `splitting.py` is the one
function that splits rows in memory. It returns only the allowed rows, plus counts of
how many rows fell in each window or were withheld. It keeps the rows' order, index and
values, and never removes duplicate keys on its own.

It accepts the date strings that `temporal.parse_dates` reads, SQL calendar dates, and
Python or pandas datetimes without a time zone, which it reduces to the day. It
withholds dates with a time zone, missing dates, and dates it can't read. It always
withholds rows dated before the first training day.

## Reading the CSV files

The CSV files are read by private code, and callers only get the rows in their scope.
Customer and order IDs are read as text before any scoping, so `001` and `1` stay
different keys in both ordinary and literal reads.

Labels have no date, so they follow their orders:

- A label is kept when its `(country_code, order_id)`, after normalising, matches an
  allowed order.
- A customer is kept when its `(country_code, customer_id)` appears in a kept label.
- A blank or missing key can't link to anything.
- If the same order key appears on both sides of a window boundary, its labels and
  customers are withheld instead of guessed.

Other key conflicts are left to cleaning. A customer can appear in more than one
window. Customer features still need the policy from #4.

## The audit record

Every returned frame carries `attrs["split_audit"]`. It holds:

- `purpose`, `test_locked` and `final_evaluation_enabled`.
- `cutoffs`: the four dates as ISO strings (`train_start`, `validation_start`,
  `test_start`, `test_end_exclusive`).
- Counts of rows in total and in each window.

The cut-offs come from the same loaded settings that chose the orders, including a
custom file passed in. The audit never holds order IDs, linked rows or withheld rows.

Record the whole audit in your run log, with your code's revision and the revision of
the settings file you used. Equal row counts don't prove the same rows were used. The
cut-offs and lock state show which settings were applied. The loader doesn't work out
code or settings revisions, so the caller supplies them. For example:

```python
run_metadata = {
    "code_revision": code_revision,  # revision of the running consumer
    "config_revision": config_revision,  # revision of its supplied config
    "split_audit": training_orders.attrs["split_audit"],
}
```

## What the caller still has to do

These reads only control which dates a caller sees. Training code must still:

- Check labels. Zero means not fraud, and an order with no matching label stays
  unknown.
- Leave out conflicting keys.
- Use only features that were known at order time, and fit preprocessing on training
  rows only.

The evaluation looks back at past data. It doesn't prove the labels existed when a
model would have been fitted at the time. The assumed 30-day label delay applies to
which labels a customer's history may use. It isn't a guarantee that target labels are
final, and it doesn't require a gap between these windows.

## Final evaluation

Final evaluation needs both `purpose="final_evaluation"` and a settings file with
`final_evaluation_enabled=true`. The setting defaults to false and is separate from
`test_locked`, so unlocking analysis doesn't enable final evaluation. Enable it only
after the model, threshold and preprocessing are frozen.

Every final-evaluation read, in memory or through SQL, logs the test window and the
lock state at WARNING level. Loader audits also include the setting. The caller must
keep the logs and make sure everything is frozen first.

This module scores nothing. [The final test-window scoring](final-test.md) is its only
caller. The settings guard the workflow but don't control file access, and the private
reading helpers aren't for callers to use.

## SQL integration contract

```python
from mlops_fraud_prediction_ca1.splitting import sql_date_predicate

predicate, params = sql_date_predicate(
    purpose="train", config_path="config/time_split.toml"
)
# Static trusted query and fixed column name; pass params separately to DB-API.
cursor.execute("SELECT * FROM orders WHERE " + predicate, params)
```

`sql_date_predicate` returns `(predicate, parameters)`. It doesn't return an audit
record, and it doesn't make the database code enforce anything.

The database code must provide `order_date` as a checked SQL `DATE` that can be NULL,
not as raw text. Read the three known string formats explicitly while loading, and
store bad dates as NULL. Check the actual schema from #10 before relying on this. No ID
or date from a caller is pasted into the SQL. `%s` is the default placeholder for
Python database drivers.

The SQLite tests translate these placeholders and run the predicates against
separately listed expected IDs. They don't test the live RDS database. Undated labels
and customers need the same normalised composite-key scoping as the CSV reads. Any
other code that reads them must adopt and check that rule itself.

## Evidence and notebook provenance

The notebook's earlier analysis of the full extract came before the test window was
locked, so the holdout isn't untouched. Ordinary notebook reads now use the protected
loader. The tables below keep the recorded figures for the base extract. They don't
give ordinary reads access to test rows.
[The decision on frozen windows](decision-log.md#d6-01--frozen-retrospective-windows-and-protected-exposure)
records the policy and its limits.

## Frozen windows and country mix

Each window includes its first day and excludes its last. Fraud rates leave out
missing labels. Country counts include every safe order. These counts describe the
recorded base extract.

| Window | Dates | Orders | Valid labels | Fraud | Missing labels | Fraud rate |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Train | 12 Nov to 26 Mar | 721,364 | 721,354 | 75,449 | 10 | 10.4594% |
| Validation | 27 Mar to 16 Apr | 101,193 | 101,190 | 13,066 | 3 | 12.9123% |
| Test | 17 Apr to 10 May | 124,991 | 124,989 | 15,584 | 2 | 12.4683% |
| Excluded final day | 11 May | 2,341 | 2,341 | 323 | 0 | 13.7975% |

The country mix, as counts. Each row's total is that window's orders. Keep these counts
when you work out percentages, so the mix can be reproduced.

| Window | BD | MY | PH | PK | TH |
| --- | ---: | ---: | ---: | ---: | ---: |
| Train | 45,216 | 285,680 | 208,007 | 136,393 | 46,068 |
| Validation | 6,567 | 35,422 | 32,835 | 18,196 | 8,173 |
| Test | 7,598 | 38,378 | 39,592 | 30,096 | 9,327 |
| Excluded final day | 179 | 1,089 | 777 | 137 | 159 |

## Reasons and limits

- The counts add up to 949,889 orders and 949,874 valid matched labels. Fifteen
  orders have no matching label and stay unknown. The supplied field definitions say
  zero means not fraud.
- Before 13 March, training has 650,711 orders, 650,702 valid labels and 65,650 fraud
  (10.0891%). From 13 March it has 70,653 orders, 70,652 valid labels and 9,799 fraud
  (13.8694%). This rise in March is only described. No model metric was used to choose
  the windows.
- The extract covers 181 dates, 12 November to 11 May. The final day's 2,341 orders are
  left out to be safe, though data with only dates can't prove the day is incomplete.
  Ordinary analysis can include that day, since it is outside the test window.
- The earlier analysis of the full extract was disclosed. The evaluation looks back at
  past data, and nobody knows when the labels became available or how models were
  trained at the time. The 30-day assumption applies to label history, not to when
  target labels became final.
- The dates were committed on 16 November, so the 12 November deadline was missed.
  Local CSV and SQL tests don't prove the live RDS database or other code follow this
  contract.
- `test_locked=true` and `final_evaluation_enabled=false` are the defaults. Final
  evaluation access is logged, and ordinary reads stay locked. No model was trained
  and no final scoring was run to produce this evidence.
