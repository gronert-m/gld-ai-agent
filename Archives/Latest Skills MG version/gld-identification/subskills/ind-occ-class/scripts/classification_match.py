#!/usr/bin/env python3
"""
Compare observed industry or occupation codes against a GLD ISIC/ISCO universe.

Inputs are CSV files:
- observed-code extract: an intermediate file produced from the loaded or
  assembled survey data, not a raw survey input. Required column defaults to
  "code". Optional columns: count, label. See references/data_flow.md.
- helper universe: local cached copy of the canonical GLD GitHub helper file, with columns Code, Label, Version.

This matcher does not load, append, or merge raw survey files. The identification
step owns file assembly. The ind-occ-class subskill creates observed-code
extracts from the assembled data or documented source unit, then passes those
extracts to this script.

The script uses only the Python standard library.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, Iterable


VALID_CLASSIFICATIONS = {"isic", "isco"}


@dataclass
class ObservedCode:
    raw_code: str
    count: int
    label: str = ""


@dataclass
class MatchRow:
    classification: str
    candidate: str
    version: str
    distinct_codes_tested: int
    distinct_codes_matched: int
    match_percent: float
    cases_tested: int
    cases_matched: int
    weighted_match_percent: float
    unmatched_codes: list[str]


def clean_code(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text == "" or text.lower() in {"nan", "none", ".", "missing"}:
        return ""
    if text.endswith(".0") and text[:-2].isdigit():
        return text[:-2]
    return text


def digits_only(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


def raw_as_stored(value: str) -> str:
    return value.strip()


def zero_pad_4(value: str) -> str:
    digits = digits_only(value)
    return digits.zfill(4) if digits else ""


def first_four(value: str) -> str:
    digits = digits_only(value)
    return digits[:4] if len(digits) >= 4 else ""


def first_two_plus_00(value: str) -> str:
    digits = digits_only(value)
    return digits[:2] + "00" if len(digits) >= 2 else ""


def first_two_after_zero_pad_plus_00(value: str) -> str:
    padded = zero_pad_4(value)
    return padded[:2] + "00" if len(padded) >= 2 else ""


def three_digits_plus_trailing_0(value: str) -> str:
    digits = digits_only(value)
    return digits + "0" if len(digits) == 3 else ""


def two_digits_plus_00(value: str) -> str:
    digits = digits_only(value)
    return digits + "00" if len(digits) == 2 else ""


TRANSFORMS: dict[str, Callable[[str], str]] = {
    "raw": raw_as_stored,
    "zero_pad_4": zero_pad_4,
    "first_four": first_four,
    "first_two_plus_00": first_two_plus_00,
    "first_two_after_zero_pad_plus_00": first_two_after_zero_pad_plus_00,
    "three_digits_plus_trailing_0": three_digits_plus_trailing_0,
    "two_digits_plus_00": two_digits_plus_00,
}


DEFAULT_TRANSFORMS = {
    "isic": [
        "raw",
        "zero_pad_4",
        "first_four",
        "first_two_plus_00",
        "first_two_after_zero_pad_plus_00",
        "two_digits_plus_00",
    ],
    "isco": [
        "raw",
        "zero_pad_4",
        "first_four",
        "first_two_plus_00",
        "first_two_after_zero_pad_plus_00",
        "three_digits_plus_trailing_0",
        "two_digits_plus_00",
    ],
}


def read_observed(path: Path, code_column: str, count_column: str | None, label_column: str | None) -> list[ObservedCode]:
    grouped: dict[str, ObservedCode] = {}
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if code_column not in (reader.fieldnames or []):
            raise ValueError(f"Observed CSV is missing code column '{code_column}'")
        for row in reader:
            raw_code = clean_code(row.get(code_column))
            if not raw_code:
                continue
            if count_column:
                count_text = clean_code(row.get(count_column))
                count = int(float(count_text)) if count_text else 0
            else:
                count = 1
            label = str(row.get(label_column, "")).strip() if label_column else ""
            if raw_code not in grouped:
                grouped[raw_code] = ObservedCode(raw_code=raw_code, count=count, label=label)
            else:
                grouped[raw_code].count += count
                if not grouped[raw_code].label and label:
                    grouped[raw_code].label = label
    return sorted(grouped.values(), key=lambda item: item.raw_code)


def detect_encoding(path: Path) -> str:
    """Detect common canonical-source encodings without altering the source file."""
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            raw.decode(encoding)
            return encoding
        except UnicodeDecodeError:
            continue
    raise ValueError(f"Could not decode helper file: {path}")


def read_helper(path: Path) -> tuple[dict[str, set[str]], str]:
    by_version: dict[str, set[str]] = defaultdict(set)
    encoding = detect_encoding(path)
    with path.open("r", newline="", encoding=encoding) as f:
        reader = csv.DictReader(f)
        lower_names = {name.lower(): name for name in (reader.fieldnames or [])}
        if "code" not in lower_names or "version" not in lower_names:
            raise ValueError("Helper CSV must contain Code and Version columns")
        code_field = lower_names["code"]
        version_field = lower_names["version"]
        for row in reader:
            code = clean_code(row.get(code_field))
            version = clean_code(row.get(version_field))
            if code and version:
                by_version[version].add(code)
    return dict(sorted(by_version.items())), encoding


def candidate_codes(observed: Iterable[ObservedCode], transform: Callable[[str], str]) -> dict[str, list[ObservedCode]]:
    grouped: dict[str, list[ObservedCode]] = defaultdict(list)
    for item in observed:
        candidate = transform(item.raw_code)
        if candidate:
            grouped[candidate].append(item)
    return dict(grouped)


def run_matches(classification: str, observed: list[ObservedCode], helper: dict[str, set[str]], candidates: list[str]) -> list[MatchRow]:
    rows: list[MatchRow] = []
    for candidate in candidates:
        transformed = candidate_codes(observed, TRANSFORMS[candidate])
        tested = set(transformed)
        for version, universe in helper.items():
            matched = sorted(tested & universe)
            unmatched = sorted(tested - universe)
            denom = len(tested)
            percent = round(100.0 * len(matched) / denom, 2) if denom else 0.0
            cases_tested = sum(item.count for items in transformed.values() for item in items)
            cases_matched = sum(item.count for code in matched for item in transformed[code])
            weighted_percent = round(100.0 * cases_matched / cases_tested, 2) if cases_tested else 0.0
            rows.append(
                MatchRow(
                    classification=classification,
                    candidate=candidate,
                    version=version,
                    distinct_codes_tested=denom,
                    distinct_codes_matched=len(matched),
                    match_percent=percent,
                    cases_tested=cases_tested,
                    cases_matched=cases_matched,
                    weighted_match_percent=weighted_percent,
                    unmatched_codes=unmatched,
                )
            )
    return rows


def write_match_csv(path: Path, rows: list[MatchRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "classification",
                "candidate",
                "version",
                "distinct_codes_tested",
                "distinct_codes_matched",
                "match_percent",
                "cases_tested",
                "cases_matched",
                "weighted_match_percent",
                "unmatched_codes",
            ],
        )
        writer.writeheader()
        for row in rows:
            out = asdict(row)
            out["unmatched_codes"] = "; ".join(row.unmatched_codes)
            writer.writerow(out)


def write_unmatched_csv(path: Path, observed: list[ObservedCode], helper: dict[str, set[str]], candidate: str, version: str) -> None:
    transform = TRANSFORMS[candidate]
    universe = helper[version]
    total = sum(item.count for item in observed)
    rows = []
    for item in observed:
        formatted = transform(item.raw_code)
        if formatted and formatted not in universe:
            rows.append(
                {
                    "raw_code": item.raw_code,
                    "candidate_formatted_code": formatted,
                    "label": item.label,
                    "cases": item.count,
                    "share_of_nonmissing_source": round(item.count / total, 6) if total else 0,
                }
            )
    rows.sort(key=lambda row: (-row["cases"], row["raw_code"]))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "raw_code",
                "candidate_formatted_code",
                "label",
                "cases",
                "share_of_nonmissing_source",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


def summarize_shape(observed: list[ObservedCode]) -> dict[str, object]:
    length_counts = Counter(len(digits_only(item.raw_code)) for item in observed if digits_only(item.raw_code))
    return {
        "nonmissing_cases": sum(item.count for item in observed),
        "distinct_codes": len(observed),
        "observed_digit_lengths": dict(sorted(length_counts.items())),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Match observed classification codes to ISIC/ISCO helper universes.")
    parser.add_argument("--classification", required=True, choices=sorted(VALID_CLASSIFICATIONS))
    parser.add_argument("--observed-csv", required=True, type=Path)
    parser.add_argument("--helper-csv", required=True, type=Path)
    parser.add_argument("--code-column", default="code")
    parser.add_argument("--count-column")
    parser.add_argument("--label-column")
    parser.add_argument("--candidates", nargs="+", help="Candidate transform names. Defaults depend on classification.")
    parser.add_argument("--best-candidate", help="Candidate transform for unmatched-code output.")
    parser.add_argument("--best-version", help="Version for unmatched-code output.")
    parser.add_argument("--out-json", required=True, type=Path)
    parser.add_argument("--out-csv", required=True, type=Path)
    parser.add_argument("--out-unmatched-csv", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    candidates = args.candidates or DEFAULT_TRANSFORMS[args.classification]
    unknown = [name for name in candidates if name not in TRANSFORMS]
    if unknown:
        raise ValueError(f"Unknown candidate transform(s): {', '.join(unknown)}")

    observed = read_observed(args.observed_csv, args.code_column, args.count_column, args.label_column)
    helper, helper_encoding = read_helper(args.helper_csv)
    rows = run_matches(args.classification, observed, helper, candidates)

    output = {
        "classification": args.classification,
        "observed_csv": str(args.observed_csv),
        "helper_csv": str(args.helper_csv),
        "helper_encoding": helper_encoding,
        "code_column": args.code_column,
        "shape": summarize_shape(observed),
        "candidate_tests": [asdict(row) for row in rows],
    }

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(output, indent=2), encoding="utf-8")
    write_match_csv(args.out_csv, rows)

    if args.out_unmatched_csv:
        if not args.best_candidate or not args.best_version:
            raise ValueError("--out-unmatched-csv requires --best-candidate and --best-version")
        if args.best_candidate not in TRANSFORMS:
            raise ValueError(f"Unknown best candidate transform: {args.best_candidate}")
        if args.best_version not in helper:
            raise ValueError(f"Best version '{args.best_version}' is not present in helper universe")
        write_unmatched_csv(args.out_unmatched_csv, observed, helper, args.best_candidate, args.best_version)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())




