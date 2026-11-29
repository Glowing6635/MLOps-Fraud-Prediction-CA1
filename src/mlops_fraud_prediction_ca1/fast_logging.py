"""Log one training run to a distant MLflow server in few round trips (D27-05).

`mlflow.sklearn.log_model` and `mlflow.log_artifacts` send their files one after
another, and each request to the team server took 0.5 to 1.2 s from a laptop far away.
A candidate's run took about 35 requests. Here the parameters and tags go in one
request, every file of the diagnostics and of the saved model goes up at the same time,
and the metrics and the diagnostics tags go in one last request. The model is saved
as the run's `model/` folder, so `runs:/<run id>/model` loads it, but the run has no
separate logged model object.

Only for a server over the network. A local store is not safe for simultaneous
uploads, and has no delay to hide.
"""

import os
import tempfile
import time
import zipfile
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mlflow import MlflowClient
from mlflow.entities import Metric, Param, RunTag
from mlflow.store.artifact.artifact_repository_registry import get_artifact_repository

from .diagnostics import Diagnostics, write_diagnostics

_WORKERS = 6
# MLflow takes at most this many parameters or tags in one request.
_BATCH_LIMIT = 100


def log_run_together(
    run,
    *,
    params: Mapping[str, object],
    tags: Mapping[str, object],
    metrics: Mapping[str, float],
    diagnostics: Diagnostics,
    save_model: Callable[[Path], None],
) -> None:
    """Log everything for the active run `run`. `save_model` writes the MLflow model
    folder it is given."""
    client = MlflowClient()
    run_id = run.info.run_id
    _log_batches(client, run_id, params=_params(params), tags=_tags(tags))
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        diagnostic_tags = write_diagnostics(diagnostics, root)
        save_model(root / "model")
        _compress_skops(root)
        _upload_together(run.info.artifact_uri, root)
    now = int(time.time() * 1000)
    _log_batches(
        client,
        run_id,
        metrics=[Metric(name, float(value), now, 0) for name, value in metrics.items()],
        tags=_tags(diagnostic_tags),
    )


def _compress_skops(root: Path) -> None:
    """Rewrite each `.skops` file with its entries compressed.

    skops stores them uncompressed, and the boosted-trees file shrinks to a quarter of
    its size, which is a quarter of the time on a slow upload. `skops.io.load` reads
    either. If the rewrite fails, the original file stays.
    """
    for path in root.rglob("*.skops"):
        temporary = path.with_name(path.name + ".tmp")
        try:
            with (
                zipfile.ZipFile(path) as source,
                zipfile.ZipFile(
                    temporary, "w", zipfile.ZIP_DEFLATED, compresslevel=6
                ) as target,
            ):
                for entry in source.infolist():
                    target.writestr(
                        entry.filename,
                        source.read(entry),
                        compress_type=zipfile.ZIP_DEFLATED,
                        compresslevel=6,
                    )
            os.replace(temporary, path)
        except Exception:  # noqa: BLE001 - the uncompressed file is still valid
            temporary.unlink(missing_ok=True)


def _params(values: Mapping[str, object]) -> list[Param]:
    return [Param(name, str(value)) for name, value in values.items()]


def _tags(values: Mapping[str, object]) -> list[RunTag]:
    return [RunTag(name, str(value)) for name, value in values.items()]


def _log_batches(client, run_id, *, params=(), tags=(), metrics=()) -> None:
    """One request, or one more for each further 100 parameters or tags."""
    params, tags = list(params), list(tags)
    first = True
    while first or params or tags:
        client.log_batch(
            run_id,
            metrics=list(metrics) if first else [],
            params=params[:_BATCH_LIMIT],
            tags=tags[:_BATCH_LIMIT],
        )
        first = False
        params, tags = params[_BATCH_LIMIT:], tags[_BATCH_LIMIT:]


def _upload_together(artifact_uri: str, root: Path) -> None:
    files = sorted(path for path in root.rglob("*") if path.is_file())
    repository = get_artifact_repository(artifact_uri)

    def send(path: Path) -> None:
        folder = path.relative_to(root).parent.as_posix()
        repository.log_artifact(str(path), None if folder == "." else folder)

    with ThreadPoolExecutor(max(1, min(_WORKERS, len(files)))) as pool:
        list(pool.map(send, files))
