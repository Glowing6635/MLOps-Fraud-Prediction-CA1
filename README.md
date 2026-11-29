# MLOps-Fraud-Prediction-CA1

This system ranks each day's online orders by how likely they are to be fraud, so analysts can check the riskiest 250 first. Each new batch of orders is loaded into a MySQL database on AWS, the candidate models are retrained on it, and every run is logged to a shared MLflow server.

Start with the [project documentation](docs/MAIN.md). The [contributor guide](docs/contributors/README.md) covers branches and pull requests.

## Setup

1. Install `uv` 0.12, which manages Python and the packages. On Windows, run this in PowerShell, then open a new terminal: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/0.12.24/install.ps1 | iex"`
2. Run `uv sync --locked`. It creates `.venv` with Python 3.12 and every pinned package.
3. Copy `.env.example` to `.env` and fill it in, as "Settings" below says. `.env` is git-ignored, so never commit it. A variable already set in the environment wins over `.env`.
4. Put the three base CSV files in `data/`. They are git-ignored too.
5. Run `uv run pytest` to run the tests.
6. Run `uv run log-test-run` to check that your laptop can reach the MLflow server named in `.env`. `mlflow-server/README.md` says how to deploy the server.

## Settings

Every command needs these in `.env`:

- The database: `DB_HOST`, `DB_NAME`, `DB_USER` and `DB_PASSWORD`. `DB_PORT` defaults to 3306.
- MLflow: `MLFLOW_TRACKING_URI`, `MLFLOW_EXPERIMENT_NAME`, `MLFLOW_TRACKING_USERNAME` and `MLFLOW_TRACKING_PASSWORD`. The login is your own, and the admin creates it as in `mlflow-server/README.md`, "Logins".

`uv run run-batch` also needs five settings that fix what each batch is compared against. They are the validation file and its SHA-256 digest, and the champion model's name, version and MLflow run:

- `RETRAIN_VALIDATION_CSV`
- `RETRAIN_VALIDATION_SHA256`
- `RETRAIN_CHAMPION_MODEL_NAME`
- `RETRAIN_CHAMPION_MODEL_VERSION`
- `RETRAIN_CHAMPION_RUN_ID`

[Frozen evaluation for run-batch](docs/retraining.md#frozen-evaluation-for-run-batch) gives the approved values.

`TRAINING_CACHE_DIR` is optional. It names the folder where `run-batch` keeps local copies of the training rows, the validation rows and the champion. Leave it empty to use `output/training-cache/`, or set it to `off` to read everything from the database and MLflow each time.

`TEAM_DB_NAME` and `TEAM_MLFLOW_EXPERIMENT_NAME` hold the team's real database and experiment names. The rehearsal reset refuses to run against them.

## Batch command

To load a new batch and retrain on it, run `uv run run-batch` from the repository root, with a `<name>_writer` database user in `.env`. Put the URLs of the customers, orders and labels files in `CUSTOMERS_URL`, `ORDERS_URL` and `LABELS_URL`. Pass them in that order, and quote each one so its query string stays intact:

```sh
uv run run-batch "$CUSTOMERS_URL" "$ORDERS_URL" "$LABELS_URL"
```

Before a demo run, or on a new laptop, run `uv run warm-cache` once with the same `.env`. It fills the local copies, so the batch doesn't spend minutes reading from the database.

The command loads the batch, retrains the candidates, compares them with the champion and prints a report, within 3 minutes. [Running a batch](docs/runbook.md#running-a-batch) in the runbook says what it prints and how to time it. Once the team unlocks the test data, use the [released-batch command](docs/retraining.md#released-batches) with the MLflow run ID of the finished final test.

## Final test-window scoring

`uv run final-test --data-dir data` scores the final champion and the rule once on the test window, with the settings committed in `config/final_test.toml`. It refuses to run a second time. `docs/final-test.md` gives the steps before and after it.

## Checks

CI (`.github/workflows/ci.yml`) runs on every pull request. It runs `ruff check`, `ruff format --check` and `pytest`, checks the dependencies' licences and known vulnerabilities, scans the full history for secrets with gitleaks, and checks that the pull request's source and target branches follow `docs/contributors/README.md`. Run the first three locally with `uv run`.

To scan the full history of every branch for secrets yourself, run `gitleaks git --log-opts="--all"`.

Repository rules block direct pushes, force-pushes and deletion on `main`, `dev` and user branches. A pull request into `main` or `dev` needs approval from someone other than its last pusher, and every review thread resolved. It uses the merge method the contributor guide names.

## Folders

- `data/` holds the data files for training.
- `output/` holds model outputs.

[Fixed temporal reads](docs/time-split.md) covers the protected CSV reads and the SQL contract. [Deterministic cleaning](docs/cleaning.md) covers the reusable cleaning rules and the table API that keeps every row.
