"""Fit real warm-start members and smoke-test the guarded local CLI."""

import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from threadpoolctl import threadpool_limits

from mlops_fraud_prediction_ca1 import gpbt_group_leader as gpbt
from mlops_fraud_prediction_ca1.models import boosted_trees_model


@pytest.fixture
def synthetic_base(tmp_path):
    customers = []
    orders = []
    labels = []
    for window, day, count in (
        ("train", "2023-01-10", 160),
        ("validation", "2023-03-27", 300),
        ("test", "2023-04-17", 1),
    ):
        for i in range(count):
            country = "MY" if i % 2 else "PH"
            order_id = f"{window}-{i:03d}"
            customer_id = f"c{i % 8}" if window != "test" else "private-test-customer"
            fraud = int(i % (15 if window == "validation" else 5) != 0)
            customers.append({"customer_id": customer_id, "country_code": country})
            orders.append(
                {
                    "country_code": country,
                    "order_id": order_id,
                    "order_date": day,
                    "order_value": 100 * fraud + i % 10,
                    "num_items_ordered": 1 + fraud,
                    "payment_method": "credit card",
                    "collect_type": "delivery",
                }
            )
            labels.append(
                {
                    "country_code": country,
                    "order_id": order_id,
                    "customer_id": customer_id,
                    "is_fraud": fraud,
                }
            )
    for name, records in (
        ("customers", customers),
        ("orders", orders),
        ("labels", labels),
    ):
        pd.DataFrame(records).drop_duplicates().to_csv(
            tmp_path / f"{name}_base.csv", index=False
        )
    return tmp_path


def test_follower_continues_its_own_fitted_trees(synthetic_base):
    settings = gpbt.Settings(step=2)
    rng = np.random.default_rng(4)
    leader, follower = (gpbt._spawn(i, settings.seed, rng) for i in range(2))
    with threadpool_limits(limits=1):
        windows = gpbt._load_windows(synthetic_base, boosted_trees_model()[0])
        gpbt._fit_member(leader, windows, settings)
        first = gpbt._fit_member(follower, windows, settings)
        follower_tree = follower.model._predictors[0][0]
        leader_tree = leader.model._predictors[0][0]
        follower.parameters = gpbt._jittered(leader.parameters, rng)
        second = gpbt._fit_member(follower, windows, settings)

    assert follower.model._predictors[0][0] is follower_tree
    assert follower_tree is not leader_tree
    assert second["iterations_before"] == first["iterations_after"] == 2
    assert second["iterations_after"] == 4
    assert second["previous_validation_catches"] == first["validation_catches"]
    assert (
        second["improvement"]
        == second["validation_catches"] - first["validation_catches"]
    )
    assert (
        second["weighted_score"]
        == (second["improvement"] + second["validation_catches"]) / 2
    )


def test_group_leaders_and_global_elimination_with_clipped_jitter():
    settings = gpbt.Settings(population=4, group_size=2, eliminate=1)
    rng = np.random.default_rng(6)
    population = {i: gpbt._spawn(i, settings.seed, rng) for i in range(4)}
    highest = {name: high for name, (_, high) in gpbt.BOUNDS.items()}
    population[2].parameters = highest
    follower = population[0]
    records = {
        i: {
            "member_id": i,
            "parameters": member.parameters,
            "weighted_score": score,
        }
        for (i, member), score in zip(
            population.items(), [0.0, 2.0, 4.0, -1.0], strict=True
        )
    }
    # Explicit shuffle and factors make the boundary and global loser observable.
    random = SimpleNamespace(
        permutation=lambda _: np.array([2, 0, 3, 1]),
        uniform=lambda low, high: high,
        integers=rng.integers,
    )
    groups, replacements = gpbt._update_population(
        population, records, settings, random, next_id=4
    )

    assert groups == [
        {"members": [2, 0], "leader_id": 2},
        {"members": [3, 1], "leader_id": 1},
    ]
    assert population[0] is follower
    assert population[0].parameters == highest
    assert records[0]["parameters"] != highest
    assert records[3]["eliminated"]
    assert list(population) == [0, 1, 2, 4]
    assert replacements == [
        {
            "eliminated_id": 3,
            "member_id": 4,
            "initial_iterations": 0,
            "parameters": population[4].parameters,
        }
    ]
    assert population[4].catches is None
    assert not hasattr(population[4].model, "n_iter_")


def test_cli_audits_budget_and_is_deterministic_without_test_payload(
    synthetic_base, capsys
):
    args = [
        "--data-dir",
        str(synthetic_base),
        "--population",
        "4",
        "--group-size",
        "2",
        "--eliminate",
        "1",
        "--rounds",
        "3",
        "--step",
        "2",
        "--seed",
        "7",
    ]
    gpbt.main(args)
    first = capsys.readouterr().out
    header, *rounds, comparison = map(json.loads, first.splitlines())
    assert header["validation_daily_k"] == 250
    assert (header["train_rows"], header["validation_rows"]) == (160, 300)
    assert header["recipe"] == "D22-04"
    assert [event["cumulative_iterations"] for event in rounds] == [8, 16, 24]

    previous = {}
    for event in rounds:
        assert event["run_id"] == header["group_leader_run_id"]
        assert len(event["members"]) == 4
        assert {m["member_id"] for m in event["members"]} == {
            i for group in event["groups"] for i in group["members"]
        }
        for member in event["members"]:
            prior = previous.get(member["member_id"])
            assert member["iterations_added"] == 2
            if prior is None:
                assert member["iterations_before"] == member["improvement"] == 0
                assert member["previous_validation_catches"] is None
            else:
                assert not prior["eliminated"]
                assert member["iterations_before"] == prior["iterations_after"]
                assert member["parameters"] == prior["post_update_parameters"]
        for replacement in event["replacements"]:
            assert replacement["eliminated_id"] not in {
                m["member_id"] for m in event["members"] if not m["eliminated"]
            }
        previous = {m["member_id"]: m for m in event["members"]}

    fixed, tuned = comparison["fixed"], comparison["group_leader"]
    assert fixed["run_id"] == header["fixed_run_id"] != tuned["run_id"]
    assert (
        fixed["total_boosting_iterations"] == tuned["total_boosting_iterations"] == 24
    )
    assert fixed["parameters"]["max_iter"] == 24
    assert (
        fixed["parameters"]["learning_rate"] == boosted_trees_model()[-1].learning_rate
    )
    assert fixed["validation_catches"] == 250
    assert tuned["best_observed"]["validation_catches"] == max(
        member["validation_catches"] for event in rounds for member in event["members"]
    )

    labels = synthetic_base / "labels_base.csv"
    changed = pd.read_csv(labels)
    changed.loc[changed.order_id == "test-000", "is_fraud"] = 1
    changed.to_csv(labels, index=False)
    gpbt.main(args)
    assert capsys.readouterr().out == first


def test_invalid_group_size_is_rejected_before_data_access(capsys):
    with pytest.raises(SystemExit, match="2"):
        gpbt.main(["--population", "5", "--group-size", "2"])
    assert "Population must be divisible by group size." in capsys.readouterr().err
