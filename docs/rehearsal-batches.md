# Rehearsal reset and practice batches (PBI #24)

`mlops_fraud_prediction_ca1.pipeline.rehearsal` generates fully synthetic practice
batches in the base file format. Values come from seeded random generators, so
no real order, customer or label is read or copied. Nothing is committed: the
CSVs are written on demand to a directory you choose.

```bash
uv run python -m mlops_fraud_prediction_ca1.pipeline.rehearsal --out output/rehearsal
```

Each batch is a directory whose three files share the suffix that #20 uses as
`batch_id`, with the base-file columns:

| Batch | Files | Purpose |
| --- | --- | --- |
| `rehearsal_a`, `rehearsal_b` | `customers_<id>.csv`, `orders_<id>.csv`, `labels_<id>.csv` | Valid, distinct (disjoint IDs and values), 40 customers and 120 labelled orders each |
| `rehearsal_edge` | same | Small: one unseen payment method on an otherwise valid row, and rows flagged for rejection |

Edge batch cases (identifiers all start with `SYN-EDGE-`):

- **Unseen category:** the first order has payment method
  `synthetic unseen wallet`. Per #19 it must not stop the batch; it goes to
  cleaning (unknown).
- **Label whose order is missing:** `SYN-EDGE-ORPHAN-ORDER-01` and `-02` have
  labels but no orders row. #20: rejected and counted, no abort.
- **Label whose customer is missing:** order `SYN-EDGE-O-NOCUST` is labelled
  to `SYN-EDGE-C-ABSENT`, which has no customers row. #20 names this case too.

These flags record what #20 says should happen. The loader (`uv run load-batch`)
loaded these batches during the rehearsal. See the observed counts under AC3.

## Rebuilding the rehearsal environment (reset command)

`uv run rehearsal-reset --data-dir data` drops `review_queue` if present
before dropping its parent tables, `orders` and `batches`. It rebuilds the
rehearsal schema with `rds_schema.create_tables`, loads the three base CSV
files with the #20 loader and marks the runs in the rehearsal MLflow experiment
as deleted. Their files stay in the artifact bucket until the MLflow server's
garbage collection.

- **Selection:** Set `DB_NAME`, `MLFLOW_TRACKING_URI` and
  `MLFLOW_EXPERIMENT_NAME` in the environment or your git-ignored `.env`
  using [the #2 settings template](../.env.example). Use the `READERS` option
  below to give existing read-only users rehearsal access. Keep their existing
  passwords and team access when setting up rehearsal.
- **Refusal:** before touching anything, both names must start with `rehearsal`, and
  neither may equal `TEAM_DB_NAME` / `TEAM_MLFLOW_EXPERIMENT_NAME` when set. Set those
  two to the team names in the operator's `.env` for a second line of defence.
  Database-name comparisons ignore case. Use `uv run rehearsal-reset --check-target`
  to validate the effective names without connecting.
- **Practice batches:** `uv run rehearsal-reset --presign <bucket>` requires a
  dedicated bucket with all four S3 Block Public Access settings enabled. It checks
  them before uploading synthetic objects under `rehearsal/` and signing GET URLs
  (default one hour). The sandbox session supplies temporary credentials through
  boto3's credential chain. The offline S3 tests use moto to exercise the S3 calls
  and inspect generated signatures and object ACLs without contacting AWS.

### One-command live run

`scripts/rehearsal-live.sh run` uses the authorized sandbox settings, the
three base CSVs under `data/`, and the AWS CLI, Bash, curl and uv. Run it
from the repository root. Both `run` and `cleanup` require `SG_ID` and
`BUCKET` in the environment. Set them to the authorized rehearsal RDS security
group ID and a dedicated, unused `rehearsal-…` bucket name. Replace the example
values before running the command.

```bash
SG_ID=sg-0123456789abcdef0 BUCKET=rehearsal-example scripts/rehearsal-live.sh run
```

Run one operator session at a time against the selected schema and bucket.

The script preflights both effective #2 target names and requires the bucket
lookup to report absence. It adds temporary TCP/3306 ingress, creates the
`rehearsal` schema if needed, grants `SELECT` to any existing users named by
`READERS="name1 name2"`, and runs the reset. It leaves reader passwords and
existing team grants intact. It creates and tags a private bucket
(`created-by=rehearsal-live`), enables all four public-access blocks and
prints the signed links.

On success the bucket, objects and schema stay available. The requested
`PRESIGN_EXPIRES` TTL defaults to 3600 seconds and starts at signing.
The signing credentials can expire sooner. Consume the links in the same
sandbox session, then use the printed cleanup command with the same security
group and bucket. With the example values above, it would read:

```bash
SG_ID=sg-0123456789abcdef0 BUCKET=rehearsal-example scripts/rehearsal-live.sh cleanup
```

Default cleanup removes objects under `rehearsal/` only and deletes
the tagged bucket if empty. An absent bucket, absent tag set or different
owner tag is a successful skip. Other lookup errors stop bucket deletion.

The script revokes only the ingress rule it acquired, by rule ID. Failed
runs roll back confirmed creations and report failed cleanup steps while
preserving the original failure status. If bucket tagging could not be
confirmed, verify ownership before any manual removal. Default cleanup
preserves the schema for personal reader checks. Set `KEEP_SCHEMA=0` to
request a schema drop as well, or `KEEP_BUCKET=1 KEEP_SCHEMA=0` for
schema-only cleanup. Schema cleanup uses the same target preflight and
requires authorized temporary ingress. Standalone cleanup exits nonzero
if any requested step or its ingress revocation fails.

## Acceptance evidence for #24

### AC1 · Rehearsal configuration and reader access

On 28 November 2026 at 17:29 UTC, the #2 `load_settings()` from draft head
`43e274e1` resolved a scoped rehearsal configuration on the authorized host.
The private database settings selected the `rehearsal` schema. An authenticated
RDS check at 00:24 UTC had matched the saved endpoint to the authorized
instance. The loader's default MySQL port, `3306`, matched the 27 November RDS inventory.

The saved MLflow configuration selects the team experiment.
A process-scoped `MLFLOW_EXPERIMENT_NAME=rehearsal` took precedence over
that fallback. The effective tracking service and experiment name matched
the 17:19 UTC authenticated lookup through the protected AWS Systems Manager
route. The lookup returned the exact experiment as active. The saved team
configuration was preserved. The [reset refusal rules](decision-log.md#d24-01-the-rehearsal-reset-refuses-by-name-not-by-a-list-of-team-resources)
apply to the selected names.

| Reader | Redacted evidence from 28 November 2026 |
| --- | --- |
| SpiralSky | The 07:34 UTC receipt for draft head `4602406e` records a personal SELECT-only login, visibility of all four rehearsal tables and a successful read from `batches`. Its instance identifier and temporary ingress record tie the read to the authorized database. |
| Glowing6635 | The owner relayed a separate SELECT-only login, a successful `uv run rds-schema check` and SELECT, and visibility of all four tables on the reported instance and schema. The reported counts were 1 batch and 949,889 orders. The original relay included the connection endpoint. |

The original owner message was received at `2026-11-28T14:58:49.699Z`.
The prior draft's 15:01 UTC timestamp records processing of the relay. The engineer's
SQL execution time and source commit were unrecorded. The original message
was verified against its recorded text SHA-256 in the private evidence, and
its endpoint was compared locally with the effective #2 host. They matched,
binding the second reader's `rehearsal` schema to the same approved RDS target
as the first reader's receipt.

The port is corroborated by the loader's default and the dated RDS inventory.
The teammate's SQL output did not report a port or an account-scoped immutable
RDS identity. An earlier attempt to refresh the RDS lookup exited with
status 254. This correction relies on the dated approved RDS and authenticated
MLflow records above and reuses the two historical SELECT receipts. It adds
no fresh AWS or SQL observations. See [decision D24-02](decision-log.md#d24-02-bind-both-rehearsal-readers-to-the-selected-database).

| Criterion | Evidence disposition for draft #160 |
| --- | --- |
| AC1 · Configured database, experiment and reader access | Supported by the dated #2 RDS and active MLflow matches above and by both distinct SELECT-only receipts. |
| AC2 · Guarded rebuild | Supported by the verified historical rebuild receipt and the exact-head offline refusal checks below. Current teardown status is unknown. |
| AC3 · Synthetic practice batches | Supported by the historical loads of two regular batches and the edge batch below. |
| AC4 · Same-session private S3 delivery | Supported by the historical same-session run and private S3 verification below. The later cleanup changes retain their offline coverage. |

The candidate integrates draft #160 on dev after #186. All four PBI #24 checklist items remain open pending review.

### AC2–AC4 · Reset, synthetic batches and private delivery

- **AC2 live rebuild.** On 26 November 2026 (14:24–14:53 UTC),
  `uv run rehearsal-reset --data-dir data` exited 0 against the rehearsal
  database and MLflow experiment. It rebuilt the four tables from the three
  base CSVs and loaded 901,312 customers, 949,889 orders and 949,872 labels.
  It rejected 444 labels with no matching order and two with no matching
  customer. It deleted zero MLflow runs. The source for receipt 5 is
  `8f09a4802b23667eb3ac0ee051e9a1ec04252b54:docs/evidence/24-live-evidence.md`.
  Its file SHA-256 matched the recovered receipt.
- **AC2 cleanup follow-up.** The later 26 November cleanup rebuild lost its
  MySQL connection, and the subsequent AWS cleanup calls failed after session
  credentials expired. On 27 November the follow-up rebuild exited 0 with
  the same counts, and the removal of the runner ingress rules was verified.
  RDS was observed in `stopping`. Current teardown status is unknown.
  The follow-up source is
  `d81a156fd1da2a2a0ccf0be75b79fb6eeb5c8f05:docs/evidence/24-live-evidence.md`.
- **AC2 offline refusal.** At draft #160 head
  `6688380d53379023a16c4578f604af3265cdfff9`, five regression cases passed in
  [`test_rehearsal_reset.py`](../tests/pipeline/test_rehearsal_reset.py).
  The cases cover rejection of both team target names, including configured
  names with a rehearsal prefix. A rebuild with a team database name made
  no database or MLflow calls.
- **AC3.** The 26 November live loader accepted 40 customers, 120 orders and
  120 labels from each of the two regular synthetic batches. The edge batch
  included the unseen payment category and loaded 4 customers, 11 orders and
  10 labels. It rejected one label for a missing customer and two for
  missing orders.
- **AC4.** The 26 November rehearsal generated and consumed all nine CSV
  links in the same sandbox session and removed the temporary bucket afterward.
  The separate 27 November verification (receipt `da6b9ad8`, source
  `29d27a0`) confirmed all four S3 public-access blocks, nine signed GETs
  returning HTTP 200 and all nine unsigned GETs returning HTTP 403. The signed
  links had a five-minute TTL, and cleanup verified bucket removal and
  unchanged ingress. Boto3 used the sandbox's temporary AWS session credentials.
  These are historical results. The live check used the recorded source, and
  the later draft has offline coverage for the revised cleanup logic.
