# Rehearsal reset and practice batches (PBI #24)

`mlops_fraud_prediction_ca1.rehearsal` makes practice batches in the base file format. The data is fully synthetic. Values come from seeded random generators, so no real order, customer or label is read or copied. Nothing is committed. The CSVs are written when you ask, to a folder you choose.

```bash
uv run python -m mlops_fraud_prediction_ca1.rehearsal --out output/rehearsal
```

Each batch is a folder of three files with the base-file columns. The three file names share a suffix, which the batch loader uses as `batch_id`.

| Batch | Files | Purpose |
| --- | --- | --- |
| `rehearsal_a`, `rehearsal_b` | `customers_<id>.csv`, `orders_<id>.csv`, `labels_<id>.csv` | Valid and distinct, with no shared IDs or values. Each has 40 customers and 120 labelled orders. |
| `rehearsal_edge` | same | Small. One valid row has a payment method the model hasn't seen, and some rows should be rejected. |

Every identifier in the edge batch starts with `SYN-EDGE-`. It covers three cases:

- **Unseen category.** The first order's payment method is `synthetic unseen wallet`. Issue #19 says this must not stop the batch. Cleaning marks it as unknown.
- **Label with no order.** `SYN-EDGE-ORPHAN-ORDER-01` and `-02` have labels but no row in orders. The loader rejects and counts them, and carries on.
- **Label with no customer.** Order `SYN-EDGE-O-NOCUST` is labelled to `SYN-EDGE-C-ABSENT`, which has no row in customers. Issue #20 names this case too.

These cases record what issue #20 says the loader should do. The loader, `uv run load-batch`, loaded these batches during the rehearsal. The counts it reported are under [Reset, synthetic batches and private delivery](#reset-synthetic-batches-and-private-delivery).

## Rebuilding the rehearsal environment (reset command)

`uv run rehearsal-reset --data-dir data` rebuilds the rehearsal database and clears the rehearsal experiment:

1. It drops `review_queue` if it exists, then its parent tables, `orders` and `batches`.
2. It rebuilds the rehearsal schema with `rds_schema.create_tables`.
3. It loads the three base CSV files with the batch loader.
4. It marks the runs in the rehearsal MLflow experiment as deleted. Their files stay in the artifact bucket until the MLflow server's garbage collection removes them.

### Choosing the target

Set `DB_NAME`, `MLFLOW_TRACKING_URI` and `MLFLOW_EXPERIMENT_NAME` in the environment or in your git-ignored `.env`. [The settings template](../.env.example) lists them. To give existing read-only users access to the rehearsal database, use the `READERS` option below. Their passwords and team access stay as they are.

### What the reset refuses

Before it touches anything, the reset checks two things:

- Both names must start with `rehearsal`.
- Neither may equal `TEAM_DB_NAME` or `TEAM_MLFLOW_EXPERIMENT_NAME`, when those are set. Set them to the team names in the operator's `.env` as a second line of defence.

Database names are compared without regard to case. To check the names without connecting, run `uv run rehearsal-reset --check-target`.

### Practice batches in S3

`uv run rehearsal-reset --presign <bucket>` needs its own bucket with all four S3 Block Public Access settings on. It checks them, uploads the synthetic files under `rehearsal/`, and signs GET links, which last one hour by default. The sandbox session supplies temporary credentials through boto3's usual credential lookup. The offline S3 tests use moto to run the S3 calls and inspect the signatures and object permissions without contacting AWS.

### One-command live run

`scripts/rehearsal-live.sh run` does the whole rehearsal in one command. It needs:

- the approved sandbox settings
- the three base CSVs under `data/`
- the AWS CLI, Bash, curl and uv.

Run it from the repository root. Both `run` and `cleanup` need `SG_ID` and `BUCKET` in the environment. Set `SG_ID` to the approved rehearsal RDS security group, and `BUCKET` to a new, unused bucket name starting with `rehearsal-`. Replace the example values in this command before running it:

```bash
SG_ID=sg-0123456789abcdef0 BUCKET=rehearsal-example scripts/rehearsal-live.sh run
```

Only one operator session at a time may use the chosen schema and bucket.

The script does these steps in order:

1. It checks both target names, as the reset does, and checks that the bucket doesn't exist yet.
2. It opens temporary access to the database on TCP port 3306.
3. It creates the `rehearsal` schema if needed.
4. It grants `SELECT` to any existing users named in `READERS="name1 name2"`. Their passwords and existing team grants stay unchanged.
5. It runs the reset.
6. It creates a private bucket and tags it `created-by=rehearsal-live`, turns on all four public-access blocks, and prints the signed links.

On success the bucket, files and schema stay in place. The links last for `PRESIGN_EXPIRES` seconds from signing, 3600 by default. The signing credentials can expire sooner, so use the links in the same sandbox session. Then run the cleanup command the script prints, with the same security group and bucket. With the example values above, it reads:

```bash
SG_ID=sg-0123456789abcdef0 BUCKET=rehearsal-example scripts/rehearsal-live.sh cleanup
```

Cleanup works like this:

- By default it removes only the files under `rehearsal/`, and deletes the tagged bucket if it's empty.
- A missing bucket, a missing tag set or a different owner tag counts as a successful skip. Any other lookup error stops the bucket deletion.
- It removes only the database access rule it added, by that rule's ID.
- If a run fails, the script undoes what it confirmed it created. It reports any undo step that failed, and still exits with the original error.
- If the script couldn't confirm the bucket tag, check who owns the bucket before removing anything by hand.
- By default the schema stays, so readers can still check their access. Set `KEEP_SCHEMA=0` to drop the schema as well, or `KEEP_BUCKET=1 KEEP_SCHEMA=0` to drop only the schema. Dropping the schema uses the same target checks and needs approved temporary database access.
- Run on its own, cleanup exits with an error if any step you asked for fails, or if removing its database access fails.

## Acceptance evidence for #24

This version brings draft #160 onto `dev`, after #186. All four checklist items on PBI #24 stay open until review.

| What was checked | Evidence |
| --- | --- |
| The configured database, experiment and reader access | The dated RDS and MLflow matches below, and both separate SELECT-only receipts. |
| The guarded rebuild | The checked rebuild receipt from 26 November, and the offline refusal tests run at the draft's exact head, below. Whether the environment is torn down now is unknown. |
| The synthetic practice batches | The loads of the two regular batches and the edge batch below. |
| Private S3 delivery within one session | The same-session run and private S3 check below. The later cleanup changes are covered by offline tests. |

### AC1 · Rehearsal configuration and reader access

At 17:29 UTC on 28 November 2026, the settings loader, `load_settings()`, resolved a rehearsal configuration on the approved host. It ran from the draft's head at that time. The private database settings chose the `rehearsal` schema. An authenticated RDS check at 00:24 UTC had already matched the saved endpoint to the approved instance. The loader's default MySQL port, `3306`, matched the RDS inventory from 27 November.

The saved MLflow configuration points at the team experiment. Setting `MLFLOW_EXPERIMENT_NAME=rehearsal` for the process overrode it. The tracking server and experiment name in use matched a lookup at 17:19 UTC, made with a login through the protected AWS Systems Manager route. The lookup found the experiment and showed it as active. The saved team configuration was left unchanged. [The reset's refusal rules](decision-log.md#d24-01-the-rehearsal-reset-refuses-by-name-not-by-a-list-of-team-resources) apply to the chosen names.

| Reader | Evidence from 28 November 2026, with private details removed |
| --- | --- |
| SpiralSky | A receipt at 07:34 UTC, from an earlier draft head, records a personal SELECT-only login. The login could see all four rehearsal tables and read from `batches`. The receipt's instance name and temporary access rule tie the read to the approved database. |
| Glowing6635 | The owner passed on a separate SELECT-only login. It ran `uv run rds-schema check` and a SELECT, and could see all four tables on the reported instance and schema. It reported 1 batch and 949,889 orders. The original message included the connection endpoint. |

The owner's original message arrived at `2026-11-28T14:58:49.699Z`. The earlier draft's 15:01 UTC time is when that message was processed. The engineer's SQL run time and source commit weren't recorded. The message was checked against the digest of its text kept in the private evidence. Its endpoint was compared locally with the host the settings loader chose, and they matched. So the second reader's `rehearsal` schema is on the same approved RDS instance as the first reader's.

The port is backed by the loader's default and the dated RDS inventory. The teammate's SQL output didn't report a port or an RDS identity tied to the account. An earlier try at refreshing the RDS lookup exited with status 254. This correction relies on the dated RDS and MLflow records above, and reuses the two earlier SELECT receipts. It adds no new AWS or SQL checks. [The decision to tie both readers to the chosen database](decision-log.md#d24-02-bind-both-rehearsal-readers-to-the-selected-database) explains why.

### Reset, synthetic batches and private delivery

These are past results. The live checks ran on the source recorded at the time. The later draft has offline tests for the revised cleanup.

- **Live rebuild.** On 26 November 2026, from 14:24 to 14:53 UTC, `uv run rehearsal-reset --data-dir data` exited 0 against the rehearsal database and MLflow experiment. It rebuilt the four tables from the three base CSVs. It loaded 901,312 customers, 949,889 orders and 949,872 labels. It rejected 444 labels with no matching order and two with no matching customer. It deleted no MLflow runs. This is receipt 5, kept in `docs/evidence/24-live-evidence.md` in the commit that recorded it. That file's digest matched the recovered receipt.
- **Cleanup follow-up.** A later cleanup rebuild on 26 November lost its MySQL connection. The AWS cleanup calls after it failed once the session credentials expired. On 27 November the follow-up rebuild exited 0 with the same counts, and the runner's database access rules were confirmed removed. RDS was seen in `stopping`. Whether the environment is torn down now is unknown. The follow-up is kept in a later version of `docs/evidence/24-live-evidence.md`.
- **Offline refusal.** At the head of draft #160, five regression tests passed in [`test_rehearsal_reset.py`](../src/mlops_fraud_prediction_ca1/test_rehearsal_reset.py). They check that the reset rejects both team target names, including team names that start with `rehearsal`. A rebuild given the team database name made no database or MLflow calls.
- **Synthetic batches.** On 26 November the live loader accepted 40 customers, 120 orders and 120 labels from each regular batch. The edge batch had the unseen payment method. It loaded 4 customers, 11 orders and 10 labels. It rejected one label for a missing customer and two for missing orders.
- **Private delivery.** On 26 November the rehearsal made all nine CSV links and used them in the same sandbox session, then removed the temporary bucket. A separate check on 27 November confirmed all four S3 public-access blocks. All nine signed GETs returned HTTP 200, and all nine unsigned GETs returned HTTP 403. The signed links lasted five minutes. Cleanup confirmed the bucket was gone and the database access rules were unchanged. Boto3 used the sandbox's temporary AWS session credentials.
