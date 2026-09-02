from __future__ import annotations

import csv
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Iterable

from safety import resolve_inside_workspace


CANDIDATES: tuple[tuple[str, Callable[[str], str]], ...] = (
    ("raw", lambda value: value),
    ("pad4", lambda value: value.zfill(4)),
    ("first4", lambda value: value[:4]),
    ("first2", lambda value: value[:2] + "00"),
    ("first2p", lambda value: value.zfill(4)[:2] + "00"),
    ("pad3t0", lambda value: value.zfill(3) + "0"),
)


def analyze_gld_classification(
    *,
    workspace: Path,
    classification: str,
    helper_path: str | None = None,
    codes: list[str] | None = None,
    counts: dict[str, int] | None = None,
    data_path: str | None = None,
    variable: str | None = None,
    documented_version: str | None = None,
    max_unmatched: int = 20,
) -> dict[str, Any]:
    """Run the GLD ISIC/ISCO code-shape and candidate match sweep."""

    workspace = Path(workspace).resolve()
    classification = classification.lower()
    if classification not in {"isic", "isco"}:
        raise ValueError("classification must be 'isic' or 'isco'")
    if max_unmatched < 1 or max_unmatched > 100:
        raise ValueError("max_unmatched must be between 1 and 100")
    if data_path and codes is not None:
        raise ValueError("Provide either data_path or codes, not both")
    if data_path and not variable:
        raise ValueError("variable is required when data_path is provided")
    if not data_path and codes is None and counts is None:
        raise ValueError("Provide codes, counts, or a data_path and variable")

    helper = _resolve_helper(workspace, classification, helper_path)
    universes, labels = _read_helper(helper)
    raw_counts, storage = _load_raw_counts(
        workspace=workspace,
        codes=codes,
        counts=counts,
        data_path=data_path,
        variable=variable,
    )
    if not raw_counts:
        raise ValueError("No nonmissing classification codes were supplied")

    total_cases = sum(raw_counts.values())
    lengths = sorted({len(code) for code in raw_counts})
    sweep: list[dict[str, Any]] = []
    details: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for version, universe in sorted(universes.items()):
        for config, transform in CANDIDATES:
            formatted = {raw: transform(raw) for raw in raw_counts}
            distinct = set(formatted.values())
            matched = distinct & universe
            unmatched = distinct - universe
            unmatched_rows = _unmatched_rows(
                raw_counts,
                formatted,
                unmatched,
                labels.get(version, {}),
                total_cases,
            )
            unmatched_cases = sum(row["cases"] for row in unmatched_rows)
            unmatched_share = unmatched_cases / total_cases if total_cases else 0.0
            any_code_over_threshold = any(row["share"] > 0.01 for row in unmatched_rows)
            row = {
                "version": version,
                "configuration": config,
                "distinct_codes": len(distinct),
                "matched_codes": len(matched),
                "match_rate": round(100 * len(matched) / len(distinct), 3),
                "unmatched_cases": unmatched_cases,
                "unmatched_share": round(unmatched_share, 6),
                "human_review": any_code_over_threshold or unmatched_share > 0.01,
            }
            sweep.append(row)
            details[(version, config)] = unmatched_rows

    best_rate = max(row["match_rate"] for row in sweep)
    best_rows = [row for row in sweep if row["match_rate"] == best_rate]
    best_matches = [
        {
            **row,
            "unmatched": details[(row["version"], row["configuration"])][
                :max_unmatched
            ],
        }
        for row in best_rows[:10]
    ]

    documented_matches: list[dict[str, Any]] = []
    if documented_version:
        canonical_documented = _canonical_version(documented_version)
        candidates = [
            row
            for row in sweep
            if _canonical_version(row["version"]) == canonical_documented
        ]
        if candidates:
            documented_best = max(row["match_rate"] for row in candidates)
            documented_matches = [
                {
                    **row,
                    "unmatched": details[(row["version"], row["configuration"])][
                        :max_unmatched
                    ],
                }
                for row in candidates
                if row["match_rate"] == documented_best
            ]

    return {
        "ok": True,
        "classification": classification,
        "helper_path": helper.relative_to(workspace).as_posix(),
        "source": {
            "data_path": data_path,
            "variable": variable,
            "storage": storage,
        },
        "code_shape": {
            "nonmissing_cases": total_cases,
            "distinct_codes": len(raw_counts),
            "observed_lengths": lengths,
            "minimum_code": min(raw_counts),
            "maximum_code": max(raw_counts),
        },
        "candidate_sweep": sweep,
        "best_match_rate": best_rate,
        "best_matches": best_matches,
        "documented_version": documented_version,
        "documented_version_best_matches": documented_matches,
        "decision_required": True,
        "decision_note": (
            "Match rates are code-level evidence, not an automatic version choice. "
            "Confirm documentation, labels, detailed-code shape, and broad-variable "
            "triangulation before choosing a version or coding level."
        ),
    }


def _resolve_helper(
    workspace: Path,
    classification: str,
    helper_path: str | None,
) -> Path:
    if helper_path:
        helper = resolve_inside_workspace(workspace, helper_path)
        if not helper.is_file():
            raise FileNotFoundError(f"Helper file does not exist: {helper_path}")
        return helper

    filename = f"{classification}_codes.txt"
    matches = [
        path.resolve()
        for path in workspace.rglob(filename)
        if path.is_file() and workspace in path.resolve().parents
    ]
    if not matches:
        raise FileNotFoundError(
            f"Could not find {filename} inside the workspace; provide helper_path"
        )
    if len(matches) > 1:
        relative = [path.relative_to(workspace).as_posix() for path in matches[:20]]
        raise ValueError(f"Multiple {filename} files found; choose helper_path: {relative}")
    return matches[0]


def _read_helper(
    path: Path,
) -> tuple[dict[str, set[str]], dict[str, dict[str, str]]]:
    universes: dict[str, set[str]] = defaultdict(set)
    labels: dict[str, dict[str, str]] = defaultdict(dict)
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise ValueError(f"Helper file has no header: {path}")
        columns = {name.lower(): name for name in reader.fieldnames}
        if "code" not in columns or "version" not in columns:
            raise ValueError("Helper file must contain Code and Version columns")
        for row in reader:
            code = _raw_code(row.get(columns["code"]))
            version = (row.get(columns["version"]) or "").strip()
            if not code or not version:
                continue
            universes[version].add(code)
            if "label" in columns:
                labels[version][code] = (row.get(columns["label"]) or "").strip()
    if not universes:
        raise ValueError(f"Helper file contains no usable codes: {path}")
    return dict(universes), dict(labels)


def _load_raw_counts(
    *,
    workspace: Path,
    codes: list[str] | None,
    counts: dict[str, int] | None,
    data_path: str | None,
    variable: str | None,
) -> tuple[Counter[str], str]:
    if data_path:
        path = resolve_inside_workspace(workspace, data_path)
        if not path.is_file():
            raise FileNotFoundError(f"Data file does not exist: {data_path}")
        values = _read_data_column(path, variable or "")
        normalized = [_raw_code(value) for value in values]
        return Counter(value for value in normalized if value), path.suffix.lower()

    result: Counter[str] = Counter()
    if counts:
        for value, count in counts.items():
            normalized = _raw_code(value)
            if not normalized:
                continue
            if not isinstance(count, int) or count < 0:
                raise ValueError("counts values must be nonnegative integers")
            result[normalized] += count
    elif codes is not None:
        result.update(value for value in (_raw_code(item) for item in codes) if value)
    return result, "provided"


def _read_data_column(path: Path, variable: str) -> Iterable[Any]:
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames is None or variable not in reader.fieldnames:
                raise ValueError(f"Variable not found in CSV: {variable}")
            return [row.get(variable) for row in reader]
    if path.suffix.lower() == ".dta":
        try:
            import pandas as pd
        except ImportError as exc:
            raise RuntimeError("Install the gld extra to inspect Stata datasets") from exc
        frame = pd.read_stata(path, columns=[variable], convert_categoricals=False)
        return frame[variable].tolist()
    raise ValueError("Classification data_path must be a .csv or .dta file")


def _raw_code(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        if value.is_integer():
            return str(int(value))
    text = str(value).strip()
    if not text or text.lower() in {"nan", "none", "null"}:
        return ""
    return text


def _unmatched_rows(
    raw_counts: Counter[str],
    formatted: dict[str, str],
    unmatched: set[str],
    labels: dict[str, str],
    total_cases: int,
) -> list[dict[str, Any]]:
    rows = [
        {
            "raw_code": raw,
            "candidate_code": formatted[raw],
            "label": labels.get(formatted[raw], ""),
            "cases": cases,
            "share": round(cases / total_cases, 6) if total_cases else 0.0,
        }
        for raw, cases in raw_counts.items()
        if formatted[raw] in unmatched
    ]
    return sorted(rows, key=lambda row: (-row["cases"], row["raw_code"]))


def _canonical_version(value: str) -> str:
    normalized = value.strip().lower().replace("isic_3_1", "isic_3.1")
    if normalized == "isic_31":
        return "isic_3.1"
    return normalized
