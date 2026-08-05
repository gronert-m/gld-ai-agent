#!/usr/bin/env python3
"""
Describe repetition and uniqueness for a candidate GLD hhid, pid, or record key.

Input is a CSV extract from the loaded survey data. Pass one or more columns that
make up the candidate identifier. The script reports the share of nonmissing
records whose combined identifier appears exactly once. Repetition is descriptive:
a stable pid may legitimately repeat in panel, spell, job, or visit data.

The script uses only the Python standard library.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path


MISSING = {"", ".", "nan", "none", "missing"}


def clean_value(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text.lower() in MISSING:
        return ""
    if text.endswith(".0") and text[:-2].isdigit():
        return text[:-2]
    return text


def make_key(row: dict[str, str], columns: list[str]) -> tuple[str, ...] | None:
    values = tuple(clean_value(row.get(col)) for col in columns)
    if any(value == "" for value in values):
        return None
    return values


def read_keys(path: Path, columns: list[str]) -> tuple[list[tuple[str, ...]], int]:
    keys: list[tuple[str, ...]] = []
    total_rows = 0
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames or []
        missing_cols = [col for col in columns if col not in fieldnames]
        if missing_cols:
            raise ValueError(f"Input CSV missing ID column(s): {', '.join(missing_cols)}")
        for row in reader:
            total_rows += 1
            key = make_key(row, columns)
            if key is not None:
                keys.append(key)
    return keys, total_rows


def uniqueness_result(path: Path, identifier: str, columns: list[str], assessed_on: str) -> dict[str, object]:
    keys, total_rows = read_keys(path, columns)
    counts = Counter(keys)
    nonmissing_records = len(keys)
    unique_records = sum(1 for key in keys if counts[key] == 1)
    duplicate_records = nonmissing_records - unique_records
    duplicate_groups = sum(1 for count in counts.values() if count > 1)
    uniqueness_percent = round(100.0 * unique_records / nonmissing_records, 2) if nonmissing_records else None
    records_per_id = sorted(counts.values())
    repeated_ids = sum(1 for count in records_per_id if count > 1)
    nonmissing_percent = round(100.0 * nonmissing_records / total_rows, 2) if total_rows else None

    return {
        "identifier": identifier,
        "columns": columns,
        "input_csv": str(path),
        "assessed_on": assessed_on,
        "total_rows": total_rows,
        "nonmissing_records": nonmissing_records,
        "nonmissing_percent": nonmissing_percent,
        "distinct_ids": len(counts),
        "repeated_ids": repeated_ids,
        "max_records_per_id": max(records_per_id) if records_per_id else None,
        "unique_records": unique_records,
        "duplicate_records": duplicate_records,
        "duplicate_groups": duplicate_groups,
        "uniqueness_percent": uniqueness_percent,
        "is_unique": uniqueness_percent == 100.0 if uniqueness_percent is not None else False,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Describe repetition and uniqueness of candidate identifier columns.")
    parser.add_argument("--input-csv", required=True, type=Path)
    parser.add_argument("--identifier", required=True, choices=["hhid", "pid", "record_key"])
    parser.add_argument("--columns", required=True, nargs="+", help="One or more columns composing the candidate ID.")
    parser.add_argument("--assessed-on", default="unspecified", help="Name of the file/extract used for the test.")
    parser.add_argument("--out-json", required=True, type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    result = uniqueness_result(args.input_csv, args.identifier, args.columns, args.assessed_on)
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        f"{result['identifier']}: {result['unique_records']}/{result['nonmissing_records']} "
        f"nonmissing records unique = {result['uniqueness_percent']}%; "
        f"distinct IDs = {result['distinct_ids']}; repeated IDs = {result['repeated_ids']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


