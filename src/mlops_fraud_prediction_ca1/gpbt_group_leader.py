"""Compare seeded group-leader tuning with fixed D22-04 at equal iterations.

Run from a checkout with the three authorized base CSVs:
    uv run gpbt-group-leader --data-dir data > output/group-leader.jsonl

Each new member starts with zero improvement. Ties favour lower member IDs.
The population's result is its best observed validation catches across rounds,
holding the earlier result on a tie. The same validation window guides tuning,
so the comparison is descriptive. New trees receive jittered parameters while
each member keeps its existing trees. The fixed arm fits one model with the
same actual number of trees grown across the population, including replacements.
"""

import argparse
import hashlib
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from threadpoolctl import threadpool_limits

from mlops_fraud_prediction_ca1.models import boosted_trees_model
from mlops_fraud_prediction_ca1.top_k import K, select_top_k
from mlops_fraud_prediction_ca1.training import (
    RECENCY_HALF_LIFE_DAYS,
    _add_history,
    _git,
    _recency_weights,
    _with_country,
    check_feature_columns,
    load_window,
)

BOUNDS = {
    "learning_rate": (0.02, 0.30),
    "max_leaf_nodes": (8, 63),
    "min_samples_leaf": (10, 100),
    "l2_regularization": (0.0, 5.0),
}
JITTER = (0.8, 1.2)
FIXED_RECIPE_RUN_ID = "319d13f11eb246e5b5ff625589d356fd"

Parameters = dict[str, float | int]


@dataclass(frozen=True)
class Settings:
    population: int = 12
    group_size: int = 4
    eliminate: int = 2
    rounds: int = 3
    step: int = 5
    weight: float = 0.5
    seed: int = 0

    def __post_init__(self):
        if self.group_size < 2 or self.population < self.group_size:
            raise ValueError("Require population >= group size >= 2.")
        if self.population % self.group_size:
            raise ValueError("Population must be divisible by group size.")
        if not 0 <= self.eliminate < self.population:
            raise ValueError("Require 0 <= eliminate < population.")
        if min(self.rounds, self.step) < 1:
            raise ValueError("Rounds and step must be positive.")
        if not 0 <= self.weight <= 1:
            raise ValueError("Weight must be between 0 and 1.")
        if not 0 <= self.seed < 2**32:
            raise ValueError("Seed must be between 0 and 2**32 - 1.")


@dataclass
class Member:
    id: int
    model: HistGradientBoostingClassifier
    parameters: Parameters
    catches: int | None = None


@dataclass
class Windows:
    train_x: np.ndarray
    train_y: pd.Series
    sample_weight: np.ndarray
    validation_x: np.ndarray
    validation_keys: pd.DataFrame
    digest: str

    def fit(self, model):
        model.fit(self.train_x, self.train_y, sample_weight=self.sample_weight)

    def catches(self, model) -> int:
        positive = model.predict_proba(self.validation_x)[:, 1]
        selected = select_top_k(self.validation_keys, positive, K)
        return int(self.validation_keys.is_fraud.to_numpy()[selected].sum())


def _load_windows(data_dir: Path, preprocessor) -> Windows:
    train_keys, train_x = load_window(data_dir, "train", False)
    validation_keys, validation_x = load_window(data_dir, "validation", False)
    if set(train_keys.is_fraud) != {0, 1} or validation_keys.empty:
        raise ValueError(
            "Training needs both labels and validation needs labelled rows."
        )

    train_x, validation_x = _add_history(
        train_keys, train_x, validation_keys, validation_x
    )
    train_x = _with_country(train_keys, train_x)
    validation_x = _with_country(validation_keys, validation_x)
    check_feature_columns(train_x)
    check_feature_columns(validation_x)
    sample_weight = _recency_weights(train_keys.order_date, RECENCY_HALF_LIFE_DAYS)

    # Identify the effective input, using only rows returned by the guarded reader.
    digest = hashlib.sha256()
    for frame in (train_keys, train_x, validation_keys, validation_x):
        digest.update(json.dumps(list(frame.columns)).encode())
        hashes = pd.util.hash_pandas_object(frame, index=False).to_numpy(dtype="<u8")
        digest.update(len(hashes).to_bytes(8, "little"))
        digest.update(hashes.tobytes())
    return Windows(
        preprocessor.fit_transform(train_x),
        train_keys.is_fraud,
        sample_weight,
        preprocessor.transform(validation_x),
        validation_keys,
        digest.hexdigest(),
    )


def _random_parameters(rng: np.random.Generator) -> Parameters:
    return {
        name: (
            int(rng.integers(low, high + 1))
            if isinstance(low, int)
            else float(rng.uniform(low, high))
        )
        for name, (low, high) in BOUNDS.items()
    }


def _jittered(parameters: Parameters, rng: np.random.Generator) -> Parameters:
    updated = {}
    for name, (low, high) in BOUNDS.items():
        value = float(np.clip(parameters[name] * rng.uniform(*JITTER), low, high))
        updated[name] = round(value) if isinstance(low, int) else value
    return updated


def _spawn(member_id, seed, rng) -> Member:
    model = boosted_trees_model()[-1].set_params(random_state=seed, warm_start=True)
    return Member(member_id, model, _random_parameters(rng))


def _fit_member(member: Member, windows: Windows, settings: Settings) -> dict:
    before = getattr(member.model, "n_iter_", 0)
    member.model.set_params(**member.parameters, max_iter=before + settings.step)
    windows.fit(member.model)
    after = member.model.n_iter_
    if after != before + settings.step:
        raise RuntimeError(f"Member {member.id} fitted {after - before} iterations.")
    previous = member.catches
    member.catches = windows.catches(member.model)
    improvement = 0 if previous is None else member.catches - previous
    return {
        "member_id": member.id,
        "parameters": member.parameters,
        "iterations_before": before,
        "iterations_after": after,
        "iterations_added": after - before,
        "validation_catches": member.catches,
        "previous_validation_catches": previous,
        "improvement": improvement,
        "weighted_score": settings.weight * improvement
        + (1 - settings.weight) * member.catches,
    }


def _rank(record: dict) -> tuple[float, int]:
    return -record["weighted_score"], record["member_id"]


def _update_population(population, records, settings, rng, next_id):
    """Apply group proposals from pre-update parameters, then replace global losers."""
    shuffled = rng.permutation(list(population)).tolist()
    ranked = sorted(shuffled, key=lambda member_id: _rank(records[member_id]))
    eliminated = ranked[len(ranked) - settings.eliminate :]
    groups = []
    for start in range(0, len(shuffled), settings.group_size):
        group = shuffled[start : start + settings.group_size]
        leader_id = min(group, key=lambda member_id: _rank(records[member_id]))
        leader_parameters = records[leader_id]["parameters"]
        for member_id in group:
            member = population[member_id]
            record = records[member_id]
            survives = member_id not in eliminated
            record["leader_id"] = leader_id
            record["eliminated"] = not survives
            if member_id != leader_id:
                member.parameters = _jittered(leader_parameters, rng)
            record["post_update_parameters"] = member.parameters
        groups.append({"members": group, "leader_id": leader_id})

    replacements = []
    for member_id in eliminated:
        del population[member_id]
        fresh = _spawn(next_id, settings.seed, rng)
        population[next_id] = fresh
        replacements.append(
            {
                "eliminated_id": member_id,
                "member_id": next_id,
                "initial_iterations": 0,
                "parameters": fresh.parameters,
            }
        )
        next_id += 1
    return groups, replacements


def _compare(windows, fixed_model, settings, metadata, emit):
    experiment_id = hashlib.sha256(
        json.dumps(metadata, sort_keys=True).encode()
    ).hexdigest()
    tuned_id = f"{experiment_id}:group-leader"
    fixed_id = f"{experiment_id}:fixed"
    emit(
        {
            "event": "start",
            **metadata,
            "experiment_id": experiment_id,
            "group_leader_run_id": tuned_id,
            "fixed_run_id": fixed_id,
        }
    )
    rng = np.random.default_rng(settings.seed)
    population = {
        member_id: _spawn(member_id, settings.seed, rng)
        for member_id in range(settings.population)
    }
    next_id = settings.population
    total = 0
    best = None
    for round_number in range(1, settings.rounds + 1):
        records = {
            member_id: _fit_member(member, windows, settings)
            for member_id, member in population.items()
        }
        added = sum(record["iterations_added"] for record in records.values())
        total += added
        for record in records.values():
            # Keep the first occurrence of the highest raw catches, including
            # evaluated states that are later changed or eliminated.
            if (
                best is None
                or record["validation_catches"] > best["validation_catches"]
            ):
                best = {
                    field: record[field]
                    for field in ("member_id", "validation_catches", "parameters")
                } | {
                    "round": round_number,
                    "boosting_iterations": record["iterations_after"],
                }
        groups, replacements = _update_population(
            population, records, settings, rng, next_id
        )
        next_id += len(replacements)
        emit(
            {
                "event": "round",
                "run_id": tuned_id,
                "round": round_number,
                "members": list(records.values()),
                "groups": groups,
                "replacements": replacements,
                "iterations_added": added,
                "cumulative_iterations": total,
            }
        )

    fixed_model.set_params(max_iter=total, random_state=settings.seed)
    windows.fit(fixed_model)
    if fixed_model.n_iter_ != total:
        raise RuntimeError("Fixed recipe did not match the population's fitted budget.")
    emit(
        {
            "event": "comparison",
            "experiment_id": experiment_id,
            "group_leader": {
                "run_id": tuned_id,
                "total_boosting_iterations": total,
                "best_observed": best,
            },
            "fixed": {
                "run_id": fixed_id,
                "total_boosting_iterations": fixed_model.n_iter_,
                "validation_catches": windows.catches(fixed_model),
                "parameters": fixed_model.get_params(deep=False),
            },
        }
    )


def _write_event(event: dict) -> None:
    sys.stdout.write(json.dumps(event, sort_keys=True) + "\n")
    sys.stdout.flush()


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0],
        epilog="Writes JSON Lines with round decisions and a final comparison to stdout.",
    )
    parser.add_argument("--data-dir", default=Path("data"), type=Path)
    defaults = Settings()
    for name, default in asdict(defaults).items():
        parser.add_argument(
            f"--{name.replace('_', '-')}",
            type=type(default),
            default=default,
            help=f"default: {default}",
        )
    args = parser.parse_args(argv)
    try:
        settings = Settings(**{name: getattr(args, name) for name in asdict(defaults)})
    except ValueError as error:
        parser.error(str(error))

    preprocessor, fixed_model = boosted_trees_model()
    with threadpool_limits(limits=1):
        windows = _load_windows(args.data_dir, preprocessor)
        metadata = {
            "settings": asdict(settings),
            "validation_daily_k": K,
            "recipe": "D22-04",
            "recipe_source_run_id": FIXED_RECIPE_RUN_ID,
            "parameter_bounds": BOUNDS,
            "jitter_factors": JITTER,
            "code_commit": _git("rev-parse", "HEAD"),
            "scoped_input_digest": windows.digest,
            "train_rows": len(windows.train_y),
            "validation_rows": len(windows.validation_keys),
        }
        _compare(windows, fixed_model, settings, metadata, _write_event)
