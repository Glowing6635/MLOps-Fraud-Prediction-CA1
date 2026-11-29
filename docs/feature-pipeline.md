# Feature pipeline (issue #16)

Pass an unfitted candidate pipeline to `feature_pipeline.build_pipeline(candidate, group)`.
The scikit-learn pipeline it returns applies `FeatureGroup` first. It then passes the
resulting DataFrame to the candidate's own preprocessing and classifier. Existing
columns keep their types. The training harness logs the whole pipeline as one MLflow
model, so loading a run or a registered version applies the same steps to the order
inputs.

```python
from mlops_fraud_prediction_ca1.feature_pipeline import build_pipeline
from mlops_fraud_prediction_ca1.training import baseline_model

pipeline = build_pipeline(baseline_model(), group="order_log")
```

`models.boosted_trees_model()` in `models.py` takes the same DataFrame input. It handles
missing numbers in the classifier and encodes text in its own preprocessing step. When
you score outside the harness, use the harness's input convention: floats for numbers,
object columns for text, and NaN for missing values.

- **Fitted on training rows only.** `Pipeline.fit` runs inside the harness on the
  training window. `FeatureGroup` learns nothing from the data, so no later row can
  change it. It applies a signed `log1p` from `skew_outliers`, and
  `skew_outliers.TREATMENTS` gives the reason for each feature.
- **Shared, not copied.** Candidates import `build_pipeline`, so nothing is written
  twice.
- **Comparing groups.** `uv run train compare-feature-groups --k 250` trains the
  baseline logistic regression on each group, with one MLflow run each, scored on the
  validation window. Use the same CSV files and MLflow settings as the
  [training harness](training.md).

The results and the decision are in [the decision log](decision-log.md), under the
feature-group comparison.

## Load a logged or registered model

The saved pipeline imports `FeatureGroup` from this project. The model's generated
`requirements.txt` lists only outside packages, so whoever loads the model also needs
this project installed. In a checkout of this repository, use the source run's
`git_commit` tag as `RUN_COMMIT`, and install that commit's locked environment:

```bash
git checkout --detach "$RUN_COMMIT"
uv sync --locked
```

Set `MLFLOW_TRACKING_URI` to the server that holds the run, and set up access to its
artifacts. For a registered version, get the tag from the source run that the version
links to. Then, from the synced checkout, load the model with:

```bash
uv run python -c 'import sys; import mlflow.sklearn; model = mlflow.sklearn.load_model(sys.argv[1])' "$MODEL_URI"
```

Set `MODEL_URI` to `runs:/<run-id>/model` or `models:/<registered-name>/<version>`.
For a serving image, install the project from the same run commit into the serving
environment. A run tagged `git_dirty=true` may also depend on local changes that aren't
in that commit.

## Verify a real local fit and reload

From a checkout with the locked environment, point `APPROVED_DATA_DIR` at the three
private base CSV files. Set `LOCAL_REGISTRY_DIR` to a new path inside a private folder.
The locked Python environment must already be in the `uv` cache.

```sh
umask 077
export MLFLOW_DISABLE_TELEMETRY=true
uv run --locked --offline python -m mlops_fraud_prediction_ca1.verify_packaged_pipeline \
  --data-dir "$APPROVED_DATA_DIR" --registry-dir "$LOCAL_REGISTRY_DIR"
```

The command:

1. Creates a separate SQLite registry and a local artifact folder.
2. Fits one `order_log` logistic regression with the training harness.
3. Finds the exact model logged by that run, and loads the registered version once its
   status is `READY`.
4. Checks that the validation keys and model inputs it reads again match, in the same
   order.
5. Compares the probabilities and predicted classes for every row.

The model receives the four order inputs before any feature engineering. The output
shows where the run, model and version came from, and the totals of each check. Keep
the registry and artifact folder private, and leave them in place if another person
needs to load the version.
[The registered pipeline reload decision](decision-log.md#d16-04--registered-pipeline-reload-on-the-frozen-validation-cohort)
has the measured run.
