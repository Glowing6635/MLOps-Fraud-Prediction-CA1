# Reproduce the SGD impact report (PBI #34)

The [final-run aggregate report](evidence/34-final-impact-aggregates.md) gives
the verified count comparison, the effects of doubling capacity and the
remaining evidence needed for the SGD and customer measures.

## Synthetic run (no data files)

From the project root, with the repository's locked development environment:

```sh
uv run --locked impact-report \
  --synthetic --k 2 --capacities 1 2 3 --output-dir /tmp/pbi34-synthetic
```

Choose a new output directory each time. The command writes `report.md`,
`capacity.csv`, `capacity.png` and `receipt.json`. The report labels the run
synthetic. The receipt records K, chart capacities, the input SHA-256 and the
fixed bootstrap seed and draw count; the report includes the seed as well.
Two runs with the same code, locked environment and inputs reproduce the
aggregate report and capacity values. No per-order values go in the outputs.

## Final run: authorized #23 export only

Do not unlock or score the final window to run this command. It does not
train, score, query a database or compute rule or loyalty flags. The
authorized evaluator supplies **one already-scored #23 export** after the
freeze and may run the command in their authorized environment. It must come
from the recorded final champion and the frozen #18 policy. Keep the export
out of Git and do not share it with reviewers.

### Amount check before the #23 claim

The #18 baseline leaves unusable amounts unflagged, while model selection can
still catch fraud on those orders. An unknown amount contributes nothing to
the #18 validation sum, so a zero sum can hide incomplete exposure. #34
requires a finite numeric SGD amount for every aligned order, including
currently unflagged orders that could be selected at another review capacity.
A recorded zero passes.

The data custodian can run the preflight locally, before the protected claim,
using two files already approved for this use. If either file is unavailable,
the provenance is unknown, or the inventory can only be obtained from the
amount file or a protected read, **stop before the claim**. Use the existing
authorization process for access to the files.

- The amounts CSV has exactly `country_code,order_id,order_value,currency`.
  Supply cleaned eligible orders from a source the custodian has verified as
  reporting amounts in SGD. Every amount row must explicitly say `SGD`.
- The eligible inventory CSV has exactly `country_code,order_id` from a
  separately approved inventory of the intended #23 eligible scoring cohort.
  It must be established independently of the amount file.

Use UTF-8 CSVs with headers. The command compares literal composite keys in
both directions. Keep leading zeros, case and any surrounding spaces exactly
as supplied. Both files must be nonempty, with complete and unique keys.

```sh
uv run --locked impact-preflight \
  --amounts-csv "$APPROVED_AMOUNTS" \
  --eligible-keys-csv "$APPROVED_ELIGIBLE_KEYS" \
  --amount-source "$APPROVED_SGD_SOURCE_REF" --currency SGD
```

Use a non-sensitive source reference that the custodian can resolve in the
approval record, such as a ledger or manifest reference. A pass prints one
JSON summary with the aligned order count,
the declared source and currency, and the SHA-256 of each supplied file's exact
bytes. Exit 2 prints an aggregate error. Stop on failure and have the custodian
check the inventory, source amounts and cleaning, preserving the eligible
cohort and using verified source values. The command performs zero currency
conversions and writes only to the terminal. Keep the files and any retained
summaries for real inputs in the authorized environment.

The custodian must attest to the source, each input's authorization, the
inventory's independence and completeness, and the SGD provenance. The #23
owner must attest that the actual frozen scoring cohort and the cleaned amounts
used in the comparison and export match the preflight inputs by composite key.
Record that linkage with the two preflight digests, the freeze commit and the
eventual #23 run ID. After scoring, verify the private scored export's SHA-256
against the `export_sha256` tag and the report for that same #23 run, then
check the #34 report's `input_sha256` against that digest. Retain the private
export with its authorized run record so report retries can reuse the same
scores. The existing #23 lock and window eligibility checks remain required.

The current #23 scorer loads test inputs after claiming the window and checks
amounts when building the optional private export. This standalone preflight
uses only the two explicitly supplied local CSVs. It has no access to the
#23 claim, freeze, or MLflow state. A pass establishes the contract for the
supplied files. The actual #23 run and linkage require the authorized
attestations above.

#### Rehearse with generated rows

```sh
mock_dir=$(mktemp -d)
printf '%s\n' 'country_code,order_id,order_value,currency' \
  'SG,001,0,SGD' 'MY,001,12.5,SGD' 'SG,NA,4,SGD' > "$mock_dir/amounts.csv"
printf '%s\n' 'country_code,order_id' 'SG,NA' 'SG,001' 'MY,001' > "$mock_dir/keys.csv"
printf '%s\n' 'country_code,order_id,order_value,currency' \
  'SG,001,0,SGD' 'MY,001,12.5,MYR' 'SG,NA,4,SGD' > "$mock_dir/invalid.csv"

uv run --locked impact-preflight --amounts-csv "$mock_dir/amounts.csv" \
  --eligible-keys-csv "$mock_dir/keys.csv" --amount-source mock-ledger-v1 --currency SGD
uv run --locked impact-preflight --amounts-csv "$mock_dir/invalid.csv" \
  --eligible-keys-csv "$mock_dir/keys.csv" --amount-source mock-ledger-v1 --currency SGD
```

The first call reports `"aligned_orders": 3` and `"status": "passed"`.
The second exits 2 with `1 of 3 rows lack an explicit SGD currency.`

### CSV and report

Required CSV columns (one row per uniquely keyed order):

- `order_date`, `country_code`, `order_id`: #5 selection date and order key.
- `customer_id`: customer key within the country, blank if unlinked.
- `order_value`: finite SGD amount. The nine-column export has no currency
  field, so the producer must verify the SGD provenance. `score`: finite
  champion score.
- `is_fraud`: supplied binary label (0 or 1, never a missing label).
- `loyal`, `rule_flag`: precomputed frozen booleans, before the rule's K cut.
  Use `true`/`false` or `1`/`0`.

The K below is the current 250/day assumption; substitute the frozen K and
record the capacities used. Supply the published #23 MLflow run ID, the
full freeze commit, and the prior formal test-window comparison count
verified in the run records. Do not infer that count from earlier EDA or
treat an unknown count as zero.

```sh
uv run --locked impact-report \
  --scored-csv "$APPROVED_SCORED_EXPORT" --evaluation-run-id "$FINAL_RUN_ID" \
  --freeze-commit "$FREEZE_COMMIT" --prior-comparisons "$PRIOR_COMPARISONS" \
  --k 250 --capacities 50 100 250 500 --output-dir /tmp/pbi34-final
```

Retain the receipt and aggregate artifacts with the authorized final run
record, including seed 34 and the commit that produced the report. The
command does not upload anything to MLflow. Verify artifact identity, freeze
and comparison history before running. Match the receipt's input SHA-256
against the recorded export digest. The receipt records supplied provenance
without independently authenticating it.

See [D34-01](decision-log.md#d34-01--criterion-for-reading-the-model-versus-rule-result)
for the paired bootstrap and limits. Unlinked fraud is counted in exposure
and shown separately. The interval holds its contribution fixed and does
not quantify uncertainty from unlinked orders; if there are no linked
customers, there is no customer bootstrap interval.
