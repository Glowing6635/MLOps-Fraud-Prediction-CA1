# Reproduce the impact report in SGD (#34)

The [final aggregate report](evidence/34-final-impact-aggregates.md) gives the
checked count comparison, the effect of doubling capacity, and the evidence
still needed for the SGD and customer measures.

## Synthetic run, with no data files

From the project root, with the repository's locked development environment:

```sh
output_root=$(mktemp -d)
uv run --locked impact-report \
  --synthetic --k 2 --capacities 1 2 3 --output-dir "$output_root/synthetic"
```

Use a new output directory each time. The command writes `report.md`,
`capacity.csv`, `capacity.png` and `receipt.json`. The report labels the run as
synthetic. The receipt records K, the chart capacities, the input's SHA-256,
and the fixed bootstrap seed and number of draws. The report includes the seed
too. Two runs with the same code, locked environment and inputs produce the
same aggregate report and capacity values. The outputs hold no per-order
values.

## Final run: from the authorised final-test export only

Don't unlock or score the final window to run this command. It doesn't train,
score, query a database, or compute rule or loyalty flags. After the freeze,
the authorised evaluator supplies **one export that the final test already
scored**, and may run the command in their authorised environment. The
export must come from v7, the final candidate as recorded, with the frozen rule
from #18. Keep the export out of Git and don't share it with reviewers.

### CSV and report

The CSV needs these columns, with one row per uniquely keyed order:

- `order_date`, `country_code`, `order_id`: the selection date from #5 and the
  order key.
- `customer_id`: the customer key within the country, blank if unlinked.
- `order_value`: a finite SGD amount. The nine-column export has no currency
  field, so the data custodian must check the SGD source and that the amounts
  line up with the frozen order cohort. A recorded zero is valid.
- `score`: the finite model score.
- `is_fraud`: the supplied label, 0 or 1, never missing.
- `loyal`, `rule_flag`: the frozen true or false values, computed beforehand
  and before the rule's K cut. Use `true`/`false` or `1`/`0`.

The K below is the current assumption of 250 a day. Put in the frozen K and
record the capacities used. Also supply:

- the published ID of the final-test run in MLflow, the run tagged
  `final_test = true`
- the full freeze commit, which that run records as `freeze_commit`
- the number of earlier formal comparisons on the test window, as checked in
  the run records. Don't infer that count from earlier exploratory analysis,
  and don't treat an unknown count as zero.

```sh
output_root=$(mktemp -d)
uv run --locked impact-report \
  --scored-csv "$APPROVED_SCORED_EXPORT" --evaluation-run-id "$FINAL_RUN_ID" \
  --freeze-commit "$FREEZE_COMMIT" --prior-comparisons "$PRIOR_COMPARISONS" \
  --k 250 --capacities 50 100 250 500 --output-dir "$output_root/final"
```

Before running, check the artifact's identity, the freeze and the comparison
history. Check that the receipt's input SHA-256 matches the export's recorded
digest. The receipt records the provenance you supply, but doesn't check it
independently. The command uploads nothing to MLflow. Keep the receipt and the
aggregate artifacts with the authorised final run record, including seed 34
and the commit that produced the report.

See
[the criterion for reading the model-versus-rule result](decision-log.md#d34-01--criterion-for-reading-the-model-versus-rule-result)
for the paired bootstrap and its limits. Unlinked fraud is counted in exposure
and shown separately. The interval holds its contribution fixed, so it doesn't
measure uncertainty from unlinked orders. If there are no linked customers,
there is no customer bootstrap interval.
