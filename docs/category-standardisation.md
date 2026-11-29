# Category standardisation

`standardise_categories` in `mlops_fraud_prediction_ca1.categories` returns a report:
the original values, the proposed values, how often each appears, and a status. It
doesn't change the Series you pass in. You read the report and decide which proposed
values to use. The function never applies them to its input.

## Formatting the data supports

Looking at the raw CSV files found the same values in different cases:

| Field            | Evidence                                                                                          | Proposed formatting |
| ---------------- | ------------------------------------------------------------------------------------------------- | ------------------- |
| Customer country | `pk` (225), `my` (165), alongside uppercase codes                                                 | Uppercase           |
| Label country    | `ph` (180), `my` (121), alongside uppercase codes                                                 | Uppercase           |
| Collection type  | `delivery` (85), alongside `Delivery`                                                             | Lowercase           |
| Payment method   | `Online Banking` (103), `payment on delivery` (20), alongside differently capitalised equivalents | Lowercase           |

The counts describe the current local base CSV files. Update them when the inputs
change. Two values that match after changing case are only likely to be the same. That
doesn't prove the business treats them as the same, and fixing case doesn't define
which values are allowed.

## Safeguards

- Spaces at either end are removed by default, as a precaution. The inspection above
  didn't find any such spaces in these fields.
- Missing values stay missing. Empty strings show as `blank`, and are never silently
  replaced or put in another category.
- If you pass a list of allowed values, each proposed value that isn't blank is marked
  `allowed` or `unexpected`. Without a list, it is marked `unchecked`. Unexpected
  values are kept.
- Each original spelling keeps its own row and count in the report, even when two
  spellings have the same proposed value. No rows are dropped.
- Alias keys, alias targets and allowed values must already follow the chosen
  formatting rules. If they don't, the function raises an error.
- Read category columns as raw strings to keep the CSV spelling. The function can't
  recover spellings that pandas already changed while guessing column types on import.

## Changes of meaning need confirmation

`mobile_verified` contains `yes` (165), `True` and `False`. Mapping `yes` to `true`
changes what the value means, so it needs confirmation. It isn't a case fix. In the
same way, `on Delivery` (160) must not become `payment on delivery` automatically.

This function turns on no aliases or allowed lists for this dataset. Aliases must be
given explicitly, and each is applied once, never chained.

```python
import pandas as pd

from mlops_fraud_prediction_ca1.categories import standardise_categories

raw_country_codes: pd.Series = pd.Series(["MY", "my", " PK "], dtype="string")
preview: pd.DataFrame = standardise_categories(raw_country_codes, case="upper")
```

The report keeps the original spellings next to the proposed values. Callers apply the
proposals they choose, explicitly, in their own preparation code.
