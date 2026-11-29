"""Load the PBI #25 engineer roster and candidate manifest from `config/retrain_roster.toml`.

Factories are looked up by name in `models.py` only, so the file cannot import
arbitrary code. `load_roster()` returns what `EvaluationInputs` needs besides the
frozen validation frame and champion, which the caller supplies.
"""

import math
import tomllib
from pathlib import Path

from . import models
from .retrain import ModelSpec, validate_manifest

DEFAULT_PATH = Path(__file__).parents[2] / "config" / "retrain_roster.toml"


def load_roster(
    path: str | Path = DEFAULT_PATH,
) -> tuple[list[str], list[ModelSpec]]:
    """Return `(engineers, models)`, checking that every engineer has a model."""
    with Path(path).open("rb") as source:
        settings = tomllib.load(source)
    if set(settings) != {"engineers", "models"}:
        raise ValueError("Expected only `engineers` and `models` in the roster file.")
    required = {"name", "owner", "factory", "params"}
    optional = {"country_input", "recency_half_life_days"}
    specs = []
    for entry in settings["models"]:
        if not required <= entry.keys() <= required | optional:
            raise ValueError(
                f"Model {entry.get('name')} needs fields {sorted(required)} "
                f"and only accepts optional fields {sorted(optional)}."
            )
        factory = entry["factory"]
        if not factory.endswith("_model") or not callable(
            build := getattr(models, factory, None)
        ):
            raise ValueError(f"Unknown model factory: {factory}")
        country_input = entry.get("country_input", False)
        if not isinstance(country_input, bool):
            raise TypeError("country_input must be a boolean.")
        half_life = entry.get("recency_half_life_days")
        if half_life is not None and (
            type(half_life) not in (int, float)
            or not math.isfinite(half_life)
            or half_life <= 0
        ):
            raise ValueError("recency_half_life_days must be a positive finite number.")
        specs.append(
            ModelSpec(
                entry["name"],
                entry["owner"],
                build,
                entry["params"],
                country_input=country_input,
                recency_half_life_days=half_life,
            )
        )
    engineers = list(settings["engineers"])
    validate_manifest(specs, engineers)
    return engineers, specs
