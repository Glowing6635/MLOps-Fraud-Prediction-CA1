# Fixed-rule cleaning (issue #12)

`clean_frame` takes one table and returns its cleaned columns, plus the original values
in `raw_<column>` columns. It keeps every row and its original index. The rules use a
fixed list of allowed values and explicit formats. They learn nothing from the data,
join nothing, fill no gaps, scale nothing and reject no rows.

```python
from mlops_fraud_prediction_ca1.cleaning import clean_frame

cleaned_orders = clean_frame(orders)
# order_value is numeric; raw_order_value preserves the supplied value.
```

If a generated `raw_` name matches an existing input column, or two input columns share
a name, `clean_frame` raises an error instead of overwriting data. IDs stay as text,
so `001` and `1` are different. When you load more than one table, keep track of each
row's source and batch yourself. Choosing which features are allowed, and fitting any
transformation on training rows only, is up to the caller.

## Rules and numeric types

| Fields | Cleaned value | When the value is unknown |
| --- | --- | --- |
| Country codes | Upper case, with spaces at either end removed | Missing, blank or unlisted values become unknown |
| Collection and payment categories | Lower case, with spaces at either end removed | Missing, blank or unlisted values become unknown |
| Mobile verification | Nullable `boolean` (`True`, `False` or `pd.NA`) | `yes`, blanks and missing values stay unknown |
| Order dates | Parsed `datetime64[ns]` | Invalid values or unsupported formats become `NaT` |
| First-order timestamps | Parsed `datetime64[ns]` | Invalid values or unsupported formats become `NaT` |
| The eight amount and count fields | Nullable `Float64` | Invalid, true/false, infinite or too-large values become unknown |
| `is_fraud` | Nullable `Int8`, only 0 or 1 | Other labels, true/false and missing values become unknown |
| IDs and other columns | The original values | Not converted |

Numeric fields are converted a whole column at a time. Negative numbers, fractions,
outliers and refunds are kept, as long as they are finite and in range. Values of
`2**53` or more, either side of zero, become unknown, so large whole numbers are never
rounded silently in model inputs. Their exact originals are still kept. This limit is
the same for every batch.

Nullable numeric columns can be turned into model arrays with an explicit rule for
missing values. Any missing-value handling that is learned from data must still be
fitted on training rows only.

Order dates can be `YYYY/MM/DD`, `YYYY-MM-DD` or `YYYY/Mon/DD`, where the English month
abbreviation can be in any case. Customer timestamps must be `YYYY-MM-DD HH:MM:SS`.
Dates with padding spaces, and date objects passed straight from a database, aren't
supported. Database code must convert dates to the documented text formats and check
what its driver returns.

## Versioned list of allowed values

`CLEANING_POLICY_VERSION = "pbi12-v3"` names the fixed policy. It covers the numeric
types for models, how too-precise values are handled, the 0 or 1 labels, and the
nullable true/false mobile verification. Category values are normalised with
`standardise_categories`.

The allowed values come from the supplied field definitions and examples, and from the
category inventory made in issue #3. The [category decisions](category-standardisation.md)
describe spellings that are still unresolved. That earlier analysis looked at the full
extract, including what later became the test window. So reusing it doesn't give a list
built from training data only, or a holdout nobody has seen. No incoming batch adds to
the list on its own.

- Country: `MY`, `PH`, `PK`, `TH`, `BD`.
- Collection: `delivery`, `pickup`, `self-pick-up`. The last two stay separate.
- Payment: `payment on delivery`, `cybersource`, `online banking`, `credit card`,
  `antfinancial gcash`, `generic creditcard`, `balance`, `antfinancial bkash`,
  `antfinancial truemoney`, `boost wallet`, `jazzcash wallet`, `invoice`,
  `adyen hpp molpay`, `no payment`, `cybersource applepay`, `paypal`,
  `xendit directdebit`.
- Verification: `true`, `false`. `yes` and `on Delivery` stay unknown.

Any future change to the list needs a new version, a source and a reason. Callers
should log the policy version. Labels never choose cleaning rules.

## Protected base reads and counts

Load only the rows you are allowed to see, then clean customers, orders and labels
separately with `clean_frame`. In ordinary reads, the protected reader withholds the
test rows. Cleaning keeps every row it receives and keeps the reader's `split_audit`
record. Keep track of each row's source and batch yourself. Check that keys are present
and unique before any join, and don't join on unknown keys.

```python
from mlops_fraud_prediction_ca1.data import load_base_data

customers, orders, labels = load_base_data(
    data_dir, purpose="analysis", raw_strings=True
)
cleaned_customers = clean_frame(customers)
cleaned_orders = clean_frame(orders)
cleaned_labels = clean_frame(labels)
```

The notebook works out row counts before and after cleaning. It counts unknown cells
with `isna()` on the cleaned fields only, so `raw_` columns and untouched fields don't
add to the unknown counts. No rows are rejected. For the recorded base files, read in
the protected analysis scope, the reference counts are:

| Table | Before | After | Rejected | Unknown cells |
| --- | ---: | ---: | ---: | --- |
| Customers | 554,509 | 554,509 | 0 | 102 mobile verification + 416 first-order dates |
| Orders | 824,898 | 824,898 | 0 | 17,009 payment methods |
| Labels | 824,885 | 824,885 | 0 | 0 |

The reader separately withholds 124,991 orders in the test window. Analysis includes
the 2,341 orders on 11 May, which fall outside the frozen evaluation window. The unknown
counts are cells, not distinct rows. The original CSV files are never changed.

Use the same policy for incoming tables. Database code must supply the documented text
formats. Choosing features and fitting any learned preprocessing is still up to the
caller.

The tests sit next to the package code. Run `uv run pytest` from the repository root.
They cover keeping rows, keeping originals, duplicate indexes, numeric types, precision,
repeatable results, the fixed lists, unknown values and the protected reader. The
reader tests put marker values in test-window rows and check that none come through.
