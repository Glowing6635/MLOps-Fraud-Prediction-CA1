# Feature pipeline (PBI #16)

Pass an unfitted candidate pipeline to `feature_pipeline.build_pipeline(candidate, group)`.
The returned scikit-learn pipeline applies `FeatureGroup` first and passes the resulting
DataFrame to the candidate's own preprocessing and classifier. Existing columns retain
their dtypes. The training harness logs the whole pipeline as one MLflow model, so
loading a run or registered version applies the same steps to order inputs.

```python
from mlops_fraud_prediction_ca1.features.feature_pipeline import build_pipeline
from mlops_fraud_prediction_ca1.modeling.training import baseline_model

pipeline = build_pipeline(baseline_model(), group="order_log")
```

The candidates in `models.py` supply `models.boosted_trees_model()` with the same DataFrame
input contract. It handles missing numeric values in the classifier and encodes text
in its own preprocessor. Use the harness's input convention (floats for numbers,
object columns for text, and NaN for missing values) when scoring outside the harness.

- **Fitted on training rows only:** `Pipeline.fit` runs inside the harness on the training
  window. `FeatureGroup` is stateless (signed `log1p` from `skew_outliers`, reasons per
  feature in `skew_outliers.TREATMENTS`), so no later row can influence it.
- **Imported by the pipeline:** candidates import `build_pipeline`; nothing is re-coded.
- **Comparing groups:** `uv run train compare-feature-groups --k 250` trains the baseline
  logistic regression on each group, one MLflow run each, scored on the validation window. Use the
  same CSV files and MLflow settings as the [training harness](training.md).

Results and the decision are in D16-02 in [the decision log](decision-log.md).

## Load a logged or registered model

The serialized pipeline imports `FeatureGroup` from this project. The model's
generated `requirements.txt` lists third-party dependencies, so the consumer
also needs the project installed. In a checkout of this repository, use the
source run's `git_commit` tag as `RUN_COMMIT` and sync its locked environment:

```bash
git checkout --detach "$RUN_COMMIT"
uv sync --locked
```

Set `MLFLOW_TRACKING_URI` to the server that holds the run and configure access
to its artifacts. For a registered version, use the source run linked from that
version to obtain the tag. From the synced checkout, load with:

```bash
uv run python -c 'import sys; import mlflow.sklearn; model = mlflow.sklearn.load_model(sys.argv[1])' "$MODEL_URI"
```

Set `MODEL_URI` to `runs:/<run-id>/model` or `models:/<registered-name>/<version>`.
For a serving image, install the project from the same run commit into the
serving environment. A run tagged `git_dirty=true` may also depend on local
changes beyond that commit.

## Verify a real local fit and reload

From a locked project checkout, point `APPROVED_DATA_DIR` at the three private
base CSVs and choose a new path under a private directory for `LOCAL_REGISTRY_DIR`.
The locked Python environment must be available in the `uv` cache.

```sh
umask 077
export MLFLOW_DISABLE_TELEMETRY=true
uv run --locked --offline python -m mlops_fraud_prediction_ca1.modeling.verify_packaged_pipeline \
  --data-dir "$APPROVED_DATA_DIR" --registry-dir "$LOCAL_REGISTRY_DIR"
```

The command creates an isolated SQLite registry and local artifact root. It
fits one `order_log` logistic regression with the training harness, looks up
the exact logged model from that run, and loads the `READY` registered version.
It checks that the reread validation keys and model inputs match in order,
then compares probabilities and predicted classes for every row. The model
receives the four order inputs before feature engineering. Output includes
the run, model and version sources and aggregate checks. Keep the registry and
artifact directory private and in place if another operator needs to load the
version. See [D16-04](decision-log.md#d16-04--registered-pipeline-reload-on-the-frozen-validation-cohort)
for the measured run.
