import hashlib
import json

import pytest

from mlops_fraud_prediction_ca1.impact_preflight import main

AMOUNTS = b"country_code,order_id,order_value,currency\nSG,001,0,SGD\nMY,001,5.3,SGD\nSG,NA,1,SGD\nSG,1,2,SGD\n"
KEYS = b"order_id,country_code\n1,SG\nNA,SG\n001,MY\n001,SG\n"


def _arguments(
    tmp_path, amounts=AMOUNTS, keys=KEYS, source="mock-ledger-v1", currency="SGD"
):
    amounts_path = tmp_path / "mock-private-amounts.csv"
    keys_path = tmp_path / "mock-private-inventory.csv"
    amounts_path.write_bytes(amounts)
    keys_path.write_bytes(keys)
    return [
        "--amounts-csv",
        str(amounts_path),
        "--eligible-keys-csv",
        str(keys_path),
        "--amount-source",
        source,
        "--currency",
        currency,
    ]


def test_preflight_aligns_literal_keys_and_binds_exact_input_bytes(tmp_path, capsys):
    # Another serialization of the same inventory should give another byte digest.
    for keys in (KEYS, KEYS.replace(b"\n", b"\r\n")):
        main(_arguments(tmp_path, keys=keys))
        result = capsys.readouterr()
        assert not result.err
        assert json.loads(result.out) == {
            "status": "passed",
            "aligned_orders": 4,
            "declared_amount_source": "mock-ledger-v1",
            "declared_currency": "SGD",
            "amounts_sha256": hashlib.sha256(AMOUNTS).hexdigest(),
            "eligible_keys_sha256": hashlib.sha256(keys).hexdigest(),
        }
        assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == {
            "mock-private-amounts.csv": AMOUNTS,
            "mock-private-inventory.csv": keys,
        }


@pytest.mark.parametrize(
    ("amounts", "keys", "message"),
    [
        (
            AMOUNTS.replace(b"MY,001,5.3,SGD\n", b""),
            KEYS,
            "1 eligible keys missing from amounts, 0 amount keys outside",
        ),
        (
            AMOUNTS + b"SG,MOCK-PRIVATE,3,SGD\n",
            KEYS,
            "0 eligible keys missing from amounts, 1 amount keys outside",
        ),
        (
            AMOUNTS,
            KEYS.replace(b"001,MY", b"MOCK-PRIVATE,MY"),
            "1 eligible keys missing from amounts, 1 amount keys outside",
        ),
        (
            AMOUNTS,
            KEYS.replace(b"001,MY", b" 001,MY"),
            "1 eligible keys missing from amounts, 1 amount keys outside",
        ),
        (
            AMOUNTS + b"SG,001,3,SGD\n",
            KEYS,
            "amounts CSV has 1 duplicate composite key",
        ),
        (
            AMOUNTS,
            KEYS + b"001,SG\n",
            "eligible inventory CSV has 1 duplicate composite key",
        ),
        (AMOUNTS, KEYS.replace(b"NA,SG", b",SG"), "1 rows with a missing order key"),
        (AMOUNTS.replace(b"SG,NA", b",NA"), KEYS, "1 rows with a missing order key"),
        (
            AMOUNTS.replace(b"5.3,SGD", b"5.3,MYR"),
            KEYS,
            "1 of 4 rows lack an explicit SGD",
        ),
        (
            AMOUNTS.replace(b"5.3,SGD", b"5.3,"),
            KEYS,
            "1 of 4 rows lack an explicit SGD",
        ),
        (AMOUNTS.replace(b"5.3,SGD", b"5.3"), KEYS, "wrong field count"),
        (AMOUNTS, KEYS + b"MOCK-PRIVATE,MY,extra\n", "wrong field count"),
        (
            AMOUNTS,
            KEYS.splitlines(keepends=True)[0],
            "eligible inventory CSV has no data rows",
        ),
        (AMOUNTS.splitlines(keepends=True)[0], KEYS, "amounts CSV has no data rows"),
        (
            AMOUNTS,
            KEYS.replace(b"order_id,country_code", b"order_id,order_id"),
            "must have exactly",
        ),
        (AMOUNTS, KEYS + b'"MOCK-PRIVATE,SG\n', "well-formed UTF-8 CSV"),
        (AMOUNTS + b"\xff", KEYS, "well-formed UTF-8 CSV"),
    ],
)
def test_preflight_rejects_invalid_input_without_disclosing_rows(
    tmp_path, capsys, amounts, keys, message
):
    with pytest.raises(SystemExit) as error:
        main(_arguments(tmp_path, amounts, keys))

    assert error.value.code == 2
    result = capsys.readouterr()
    assert not result.out
    assert message in result.err
    assert "MOCK-PRIVATE" not in result.err
    assert "mock-private" not in result.err


@pytest.mark.parametrize("amount", [b"", b"NaN", b"inf", b"-inf", b"MOCK-PRIVATE"])
def test_preflight_rejects_missing_and_nonfinite_amounts(tmp_path, capsys, amount):
    amounts = AMOUNTS.replace(b"5.3,SGD", amount + b",SGD")
    with pytest.raises(SystemExit) as error:
        main(_arguments(tmp_path, amounts=amounts))

    assert error.value.code == 2
    result = capsys.readouterr()
    assert not result.out
    assert (
        "1 of 4 aligned orders have a missing, invalid or infinite SGD amount"
        in result.err
    )
    assert "MOCK-PRIVATE" not in result.err


@pytest.mark.parametrize(
    ("source", "currency", "message"),
    [
        ("", "SGD", "Declare a non-sensitive amount source"),
        ("mock-ledger-v1", "MYR", "Declared source currency must be SGD"),
    ],
)
def test_preflight_requires_valid_source_declaration(
    tmp_path, capsys, source, currency, message
):
    with pytest.raises(SystemExit) as error:
        main(_arguments(tmp_path, source=source, currency=currency))

    assert error.value.code == 2
    result = capsys.readouterr()
    assert not result.out
    assert message in result.err


def test_preflight_reports_unreadable_csv_without_disclosing_path(tmp_path, capsys):
    args = _arguments(tmp_path)
    (tmp_path / "mock-private-inventory.csv").unlink()
    with pytest.raises(SystemExit) as error:
        main(args)

    assert error.value.code == 2
    result = capsys.readouterr()
    assert not result.out
    assert "Could not read the eligible inventory CSV." in result.err
    assert "mock-private" not in result.err


def test_preflight_reports_unexpected_arguments_without_echoing_them(tmp_path, capsys):
    with pytest.raises(SystemExit) as error:
        main([*_arguments(tmp_path), "mock-private-extra.csv"])

    assert error.value.code == 2
    result = capsys.readouterr()
    assert not result.out
    assert "Unexpected arguments." in result.err
    assert "mock-private" not in result.err
