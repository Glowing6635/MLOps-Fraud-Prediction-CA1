"""Check supplied local inputs for the #34 SGD amount contract."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

import pandas as pd

from mlops_fraud_prediction_ca1.impact_report import preflight_order_amounts

KEY_COLUMNS = ("country_code", "order_id")
AMOUNT_COLUMNS = (*KEY_COLUMNS, "order_value", "currency")


def _read_csv(
    path: Path, role: str, columns: tuple[str, ...]
) -> tuple[pd.DataFrame, str]:
    try:
        raw = path.read_bytes()
    except OSError:
        raise ValueError(f"Could not read the {role} CSV.") from None

    # Read literal fields and hash the exact bytes parsed, including quoting and order.
    try:
        reader = csv.reader(
            io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True
        )
        header = next(reader, [])
        if len(header) != len(columns) or set(header) != set(columns):
            raise ValueError(f"The {role} CSV must have exactly: {', '.join(columns)}.")
        rows = list(reader)
    except (UnicodeError, csv.Error):
        raise ValueError(f"The {role} file must be a well-formed UTF-8 CSV.") from None

    if not rows:
        raise ValueError(f"The {role} CSV has no data rows.")
    malformed = sum(len(row) != len(columns) for row in rows)
    if malformed:
        raise ValueError(
            f"The {role} CSV has {malformed} rows with the wrong field count."
        )
    return pd.DataFrame(rows, columns=header), hashlib.sha256(raw).hexdigest()


def _unique_keys(frame: pd.DataFrame, role: str) -> set[tuple[str, str]]:
    keys = list(zip(frame["country_code"], frame["order_id"], strict=True))
    missing = sum(not country.strip() or not order.strip() for country, order in keys)
    if missing:
        raise ValueError(f"The {role} CSV has {missing} rows with a missing order key.")
    distinct = set(keys)
    duplicates = len(keys) - len(distinct)
    if duplicates:
        raise ValueError(
            f"The {role} CSV has {duplicates} duplicate composite key rows."
        )
    return distinct


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--amounts-csv", type=Path, required=True)
    parser.add_argument("--eligible-keys-csv", type=Path, required=True)
    parser.add_argument(
        "--amount-source",
        required=True,
        help="Non-sensitive reference to the SGD source",
    )
    parser.add_argument(
        "--currency", required=True, help="Declared source currency (SGD)"
    )
    args, unexpected = parser.parse_known_args(argv)
    if unexpected:
        parser.error("Unexpected arguments. Run impact-preflight --help for usage.")

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", args.amount_source):
        parser.error(
            "Declare a non-sensitive amount source reference (1–128 ASCII letters, "
            "digits or ._:-, starting with a letter or digit)."
        )
    if args.currency != "SGD":
        parser.error("Declared source currency must be SGD.")

    try:
        amounts, amounts_sha256 = _read_csv(args.amounts_csv, "amounts", AMOUNT_COLUMNS)
        inventory, keys_sha256 = _read_csv(
            args.eligible_keys_csv, "eligible inventory", KEY_COLUMNS
        )
        amount_keys = _unique_keys(amounts, "amounts")
        eligible_keys = _unique_keys(inventory, "eligible inventory")
        missing = len(eligible_keys - amount_keys)
        extra = len(amount_keys - eligible_keys)
        if missing or extra:
            raise ValueError(
                f"Order key mismatch: {missing} eligible keys missing from amounts, "
                f"{extra} amount keys outside the eligible inventory."
            )
        invalid_currency = int(amounts["currency"].ne(args.currency).sum())
        if invalid_currency:
            raise ValueError(
                f"{invalid_currency} of {len(amounts)} rows lack an explicit SGD currency."
            )
        preflight_order_amounts(amounts)
    except ValueError as error:
        parser.exit(2, f"impact-preflight: {error}\n")

    summary = {
        "status": "passed",
        "aligned_orders": len(eligible_keys),
        "declared_amount_source": args.amount_source,
        "declared_currency": args.currency,
        "amounts_sha256": amounts_sha256,
        "eligible_keys_sha256": keys_sha256,
    }
    sys.stdout.write(json.dumps(summary, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
