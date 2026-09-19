#!/usr/bin/env python3
"""Read one raw variable and its saved CSV category identities; change nothing.

Only aggregate values/counts for the requested variable are printed. This fixed
diagnostic never opens a workbook, executes survey code, or rebuilds a profile.
Prep stopped building the profile CSVs and the workbook on 2026-09-18, so only a
survey profiled before then has saved CSVs; the raw read works on every survey.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import os
from pathlib import Path
import re
import time

MAX_DIRECTORY_ENTRIES = 256
MAX_CSV_FILES = 8
MAX_CSV_BYTES = 32 * 1024 * 1024
MAX_CSV_ROWS = 250_000
MAX_FIELD_CHARS = 16_384
MAX_RAW_ROWS = 5_000_000
MAX_DISTINCT = 2048
MAX_DETAIL_ROWS = 64
MAX_REPORT_CHARS = 24_000
MAX_SECONDS = 150
CHUNK_ROWS = 100_000
NUMERIC_STORAGE = {"int8": "byte", "int16": "int", "int32": "long",
                   "float": "float", "double": "double"}


def validate_dataset(value: str) -> str:
    if (not isinstance(value, str) or not 5 <= len(value) <= 200
            or not value.lower().endswith(".dta") or value.startswith("-")
            or any(c in value for c in '/\\:*?"<>|')
            or any(ord(c) < 32 for c in value) or value != value.strip()
            or value.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *[f"COM{i}" for i in range(10)], *[f"LPT{i}" for i in range(10)]}):
        raise ValueError("dataset must be one .dta basename, without path components")
    return value


def validate_variable(value: str) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= 32 or not value.isidentifier():
        raise ValueError("variable must be one literal Stata variable name")
    return value


def validate_request_args(args: list[str]) -> str | None:
    """The mailbox accepts exactly two glued flags, never a path or program."""
    found = {}
    for arg in args:
        key, sep, value = arg.partition("=")
        if not sep or key not in {"--dataset", "--variable"} or key in found:
            return "profile-identity-check requires exactly --dataset=NAME.dta and --variable=NAME"
        found[key] = value
    if set(found) != {"--dataset", "--variable"}:
        return "profile-identity-check requires --dataset=NAME.dta and --variable=NAME"
    try:
        validate_dataset(found["--dataset"])
        validate_variable(found["--variable"])
    except ValueError as exc:
        return str(exc)
    return None


def _native(path: Path) -> str:
    """Use Windows' long-path spelling for reads, without creating an alias."""
    text = str(path)
    if os.name != "nt" or text.startswith("\\\\?\\"):
        return text
    return "\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text


def _safe(root: Path, path: Path) -> Path:
    relative = path.relative_to(root)
    current = root
    for part in relative.parts:
        current /= part
        stat = os.lstat(_native(current))
        if (current.is_symlink() or getattr(stat, "st_reparse_tag", 0) in {0xA0000003, 0xA000000C}
                or (hasattr(current, "is_junction") and current.is_junction())):
            raise ValueError("diagnostic paths must not contain symlinks or junctions")
    if not path.resolve().is_relative_to(root):
        raise ValueError("diagnostic path leaves the survey")
    return path


def _children(root: Path) -> list[Path]:
    entries = []
    with os.scandir(_native(root)) as scan:
        for entry in scan:
            if len(entries) >= MAX_DIRECTORY_ENTRIES:
                raise ValueError("survey directory exceeds the bounded discovery limit")
            entries.append(root / entry.name)
    return sorted(entries)


def _paths(survey: Path, dataset: str) -> tuple[Path, list[tuple]]:
    children = _children(survey)
    raw_roots = [survey] + [p for p in children if p.name.endswith("_M")]
    candidates = []
    for raw in raw_roots:
        path = raw / "Data" / "Stata" / dataset
        try:
            safe = _safe(survey, path)
        except FileNotFoundError:
            continue
        if not safe.is_file():
            raise ValueError("the requested dataset is not a regular file")
        candidates.append(safe)
    if len(candidates) != 1:
        raise ValueError("expected exactly one requested dataset in survey Data/Stata; "
                         f"found {len(candidates)} (no version is guessed)")
    harmonized = [p for p in children if p.name.endswith("_A_GLD")]
    base = harmonized[-1] if harmonized else survey
    output = base / "Work" / "harmonization-readiness" / "varprofile" / "output"
    try:
        _safe(survey, output)
    except FileNotFoundError:
        return candidates[0], []
    profiles = []
    try:
        folder = _safe(survey, output / "csv")
        profiles = [p for p in _children(folder) if p.name.endswith("_variable_profile_combined.csv")]
    except FileNotFoundError:
        pass
    if len(profiles) > MAX_CSV_FILES:
        raise ValueError("too many saved profile CSVs for a bounded diagnostic")
    pairs = []
    for profile in profiles:
        stub = profile.name.removesuffix("_variable_profile_combined.csv")
        category = output / "categorical_csv" / f"{stub}_categorical_breakdown_combined.csv"
        pairs.append((_safe(survey, profile), category, None))
    receipts = [p for p in _children(output) if p.name.endswith("_build.json")]
    if len(receipts) + len(profiles) > MAX_CSV_FILES:
        raise ValueError("too many saved profile builds for a bounded diagnostic")
    for receipt_path in receipts:
        _safe(survey, receipt_path)
        if _stat(receipt_path)[0] > 64 * 1024:
            raise ValueError("profile build receipt exceeds the read limit")
        with open(_native(receipt_path), encoding="utf-8") as handle:
            receipt = json.load(handle)
        build = receipt.get("build_id") if isinstance(receipt, dict) else None
        if (not isinstance(receipt, dict) or receipt.get("schema_version") != 2 or receipt.get("state") != "complete"
                or not isinstance(build, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", build)):
            raise ValueError("profile receipt does not identify a supported complete build")
        stub = receipt_path.name.removesuffix("_build.json")
        profile_rel = f"output/builds/{build}/csv/{stub}_variable_profile_combined.csv"
        category_rel = f"output/builds/{build}/categorical_csv/{stub}_categorical_breakdown_combined.csv"
        hashes = receipt.get("artifacts", {})
        if (not isinstance(hashes, dict) or any(not isinstance(hashes.get(key), str)
                or not re.fullmatch("[a-f0-9]{64}", hashes[key]) for key in (profile_rel, category_rel))):
            raise ValueError("profile receipt does not contain the expected CSV artifact hashes")
        # Construct only these fixed paths; never follow an arbitrary manifest key.
        profile, category = output.parent / profile_rel, output.parent / category_rel
        pairs.append((_safe(survey, profile), _safe(survey, category),
                      {"path": str(receipt_path), "build_id": build,
                       "profile_sha256": hashes[profile_rel], "category_sha256": hashes[category_rel]}))
    return candidates[0], pairs


def _fingerprint(text: str) -> dict:
    raw = text.encode("utf-8")
    return {"text": text[:120], "chars": len(text), "utf8_bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(), "truncated": len(text) > 120}


def _typed_key(value: str, numeric: bool) -> str:
    if not numeric:
        return "string:" + value
    try:
        number = Decimal(value)
        if not number.is_finite():
            return "numeric-special:" + value
        sign, digits, exponent = number.as_tuple()
        digits = list(digits)
        if not any(digits):
            return "number:0"
        while digits[-1] == 0:
            digits.pop()
            exponent += 1
        return f"number:{'-' if sign else ''}{''.join(map(str, digits))}e{exponent}"
    except InvalidOperation:
        return "invalid-numeric:" + value


def _old_key(value, numeric: bool) -> str:
    """Reproduce the pre-fix workbook identity, for evidence rather than reuse."""
    import pandas as pd
    text = "" if pd.isna(value) else str(value)
    if numeric:
        try:
            number = Decimal(text)
            if number.is_finite():
                text = str(number.normalize())
        except InvalidOperation:
            pass
    return text


def _stat(path: Path) -> tuple[int, int]:
    stat = os.stat(_native(path))
    return stat.st_size, stat.st_mtime_ns


def _deadline(started: float) -> None:
    if time.monotonic() - started > MAX_SECONDS:
        raise ValueError("diagnostic exceeded its read budget; no complete inventory is claimed")


def _raw_categories(path: Path, variable: str, started: float) -> dict:
    import pyreadstat
    before = _stat(path)
    options = dict(usecols=[variable], apply_value_formats=False,
                   disable_datetime_conversion=True, user_missing=True)
    _, meta = pyreadstat.read_dta(_native(path), metadataonly=True, **options)
    if variable not in meta.column_names:
        raise ValueError("the literal requested variable is absent from the dataset")
    count = meta.number_rows
    if count is None or count > MAX_RAW_ROWS:
        raise ValueError(f"raw column exceeds the {MAX_RAW_ROWS} row read limit or its size is unknown")
    kind = meta.readstat_variable_types[variable]
    if kind not in NUMERIC_STORAGE and kind != "string":
        raise ValueError(f"unsupported raw storage type: {kind}")
    numeric = kind != "string"
    width = (meta.variable_storage_width or {}).get(variable)
    if kind == "string" and (not width or width < 2 or width > MAX_FIELD_CHARS):
        raise ValueError("unbounded strL or oversized string storage is outside this diagnostic's read limit")
    storage = NUMERIC_STORAGE.get(kind, "strL" if not width or width < 2 else f"str{width - 1}")
    values = Counter()
    missing = 0
    rows = 0
    for frame, _ in pyreadstat.read_file_in_chunks(pyreadstat.read_dta, _native(path),
            chunksize=CHUNK_ROWS, limit=MAX_RAW_ROWS + 1, **options):
        _deadline(started)
        for value in frame[variable]:
            rows += 1
            if rows > MAX_RAW_ROWS:
                raise ValueError("raw data grew beyond the row read limit")
            if value is None or (isinstance(value, float) and math.isnan(value)) or (not numeric and value == ""):
                missing += 1
                continue
            # ReadStat exposes Stata extended missings as letters when requested.
            if numeric and isinstance(value, str) and re.fullmatch("[a-z]", value):
                missing += 1
                continue
            text = str(value)
            values[text] += 1
            if len(values) > MAX_DISTINCT:
                raise ValueError(f"raw variable exceeds {MAX_DISTINCT} distinct values; no row samples are returned")
    if before != _stat(path) or rows != count:
        raise ValueError("dataset changed while reading; no complete inventory is claimed")
    return {"path": str(path), "file_bytes": before[0], "mtime_ns": before[1],
            "storage_type": storage, "readstat_type": kind,
            "display_format": (meta.original_variable_types or {}).get(variable),
            "rows": rows, "missing": missing, "distinct_nonmissing": len(values),
            "categories": [{"raw": _fingerprint(value), "n_obs": n,
                            "typed_key": _fingerprint(_typed_key(value, numeric))}
                           for value, n in sorted(values.items())],
            "complete": True}


def _csv_rows(path: Path, dataset: str, variable: str, required: set[str], started: float) -> dict:
    before = _stat(path)
    if before[0] > MAX_CSV_BYTES:
        raise ValueError("saved CSV exceeds the 32 MiB diagnostic limit")
    limit = csv.field_size_limit()
    csv.field_size_limit(MAX_FIELD_CHARS)
    try:
        for encoding in ("utf-8-sig", "latin-1"):
            selected = []
            total = 0
            try:
                with open(_native(path), encoding=encoding, newline="") as handle:
                    reader = csv.DictReader(handle)
                    header = reader.fieldnames or []
                    if len(header) > 64 or len(set(header)) != len(header) or not required <= set(header):
                        raise ValueError("saved CSV has duplicate, missing or excessive columns")
                    previous_line = reader.line_num
                    for index, row in enumerate(reader):
                        _deadline(started)
                        total += 1
                        if total > MAX_CSV_ROWS:
                            raise ValueError("saved CSV exceeds the row read limit")
                        if None in row or any(value is None for value in row.values()):
                            raise ValueError("saved CSV contains a malformed record")
                        if row["source_dataset"] == dataset and row["variable"] == variable:
                            selected.append({"index": index, "line_start": previous_line + 1,
                                             "line_end": reader.line_num, "row": row})
                            if len(selected) > MAX_DISTINCT:
                                raise ValueError("too many matching category rows for a bounded diagnostic")
                        previous_line = reader.line_num
                break
            except UnicodeDecodeError:
                if encoding == "latin-1":
                    raise
    finally:
        csv.field_size_limit(limit)
    if before != _stat(path):
        raise ValueError("saved CSV changed during its lexical read")
    return {"path": str(path), "file_bytes": before[0], "mtime_ns": before[1],
            "encoding": encoding, "total_rows": total, "selected": selected}


def _csv_evidence(survey: Path, profile: Path, category: Path, dataset: str,
                  variable: str, raw: dict, started: float, receipt=None) -> dict:
    import pandas as pd
    profile = _safe(survey, profile)
    category = _safe(survey, category)
    identity_fields = {"source_dataset", "variable"}
    source = _csv_rows(profile, dataset, variable, identity_fields | {"storage_type"}, started)
    if len(source["selected"]) != 1:
        raise ValueError("expected exactly one matching variable profile row")
    metadata = source["selected"][0]
    declared_storage = metadata["row"]["storage_type"]
    legacy_numeric = not declared_storage.startswith("str")
    typed_numeric = raw["readstat_type"] != "string"
    saved = _csv_rows(category, dataset, variable, identity_fields | {"raw_value", "n_obs"}, started)
    # Read the whole bounded table with pandas defaults: other variables affect
    # dtype inference. Inferring only the selected rows would be a false repro.
    inferred = pd.read_csv(_native(category), encoding=saved["encoding"])
    if len(inferred) != saved["total_rows"]:
        raise ValueError("CSV and pandas record counts differ; cannot align inferred values safely")
    if (saved["file_bytes"], saved["mtime_ns"]) != _stat(category):
        raise ValueError("saved CSV changed during the pandas comparison")
    if receipt:
        for path, key in ((profile, "profile_sha256"), (category, "category_sha256")):
            digest = hashlib.sha256()
            with open(_native(path), "rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != receipt[key]:
                raise ValueError("saved CSV does not match its completed-build receipt")
    rows = []
    groups = defaultdict(list)
    for record in saved["selected"]:
        row = record["row"]
        value = inferred.iloc[record["index"]]["raw_value"]
        key = _old_key(value, legacy_numeric)
        detail = {"line_start": record["line_start"], "line_end": record["line_end"],
                  "raw_value": _fingerprint(row["raw_value"]), "n_obs": _fingerprint(row["n_obs"]),
                  "pandas_value": _fingerprint(str(value)), "pandas_type": type(value).__name__,
                  "legacy_key": _fingerprint(key),
                  "typed_key": _fingerprint(_typed_key(row["raw_value"], typed_numeric))}
        rows.append(detail)
        groups[key].append(detail)
    collisions = [{"legacy_key": _fingerprint(key), "row_count": len(items),
                   "lexical_value_count": len({r["raw_value"]["sha256"] for r in items}),
                   "typed_identity_count": len({r["typed_key"]["sha256"] for r in items}),
                   "rows": items} for key, items in groups.items() if len(items) > 1]
    return {"receipt": receipt, "profile_path": str(profile), "profile_mtime_ns": source["mtime_ns"],
            "profile_line": metadata["line_start"], "profile_storage_type": declared_storage,
            "storage_matches_raw": declared_storage == raw["storage_type"],
            "category_path": str(category), "category_mtime_ns": saved["mtime_ns"],
            "encoding": saved["encoding"], "table_rows": saved["total_rows"],
            "matched_rows": len(rows), "pandas_column_dtype": str(inferred["raw_value"].dtype),
            "rows": rows, "collision_groups": collisions, "collision_group_count": len(collisions),
            "complete": True}


def collect(survey: Path, dataset: str, variable: str) -> dict:
    validate_dataset(dataset)
    validate_variable(variable)
    root = Path(survey).expanduser().resolve(strict=True)
    started = time.monotonic()
    data_path, csv_pairs = _paths(root, dataset)
    result = {"survey": str(root), "dataset": dataset, "variable": variable,
              "read_only": True, "issues": [], "csv_evidence": [],
              "notes": ["Only aggregate values/counts for one variable are returned; no respondent rows or workbook contents are read.",
                        "Saved CSVs are snapshots, not a fresh export; compare their timestamps with the dataset.",
                        "legacy_key reproduces default pandas inference plus the pre-fix workbook key; it does not claim the current pipeline still uses it.",
                        "String identities preserve whitespace and leading zeros. Numeric identities use exact Decimal digits without rounding.",
                        "Ordinary/extended Stata missings and empty strings are counted as missing, not category values."]}
    result["raw"] = _raw_categories(data_path, variable, started)
    if not csv_pairs:
        result["issues"].append("No existing combined profile CSV was found; no CSV collision conclusion is available. "
                                "Prep no longer builds these CSVs (since 2026-09-18); the raw categories are still read in full.")
    for profile, category, receipt in csv_pairs:
        try:
            _deadline(started)
            result["csv_evidence"].append(_csv_evidence(root, profile, category, dataset, variable, result["raw"], started, receipt))
        except Exception as exc:
            result["issues"].append(f"{profile.name}: {type(exc).__name__}: {str(exc)[:300]}")
    result["elapsed_seconds"] = round(time.monotonic() - started, 3)
    result["complete"] = not result["issues"]
    return result


def render(result: dict) -> str:
    """Bound the console without losing hashes/lengths for retained evidence."""
    result = json.loads(json.dumps(result, ensure_ascii=False))
    lists = [result["raw"]["categories"]]
    for evidence in result["csv_evidence"]:
        lists.extend([evidence["rows"], evidence["collision_groups"]])
        lists.extend(group["rows"] for group in evidence["collision_groups"])
    removed = 0
    for items in lists:
        removed += max(0, len(items) - MAX_DETAIL_ROWS)
        del items[MAX_DETAIL_ROWS:]
    result["details_truncated"] = removed > 0
    result["omitted_detail_entries"] = removed
    while True:
        text = json.dumps(result, ensure_ascii=True, indent=2)
        if len(text) <= MAX_REPORT_CHARS:
            return text
        remaining = [items for items in lists if items]
        if not remaining:
            return json.dumps({"complete": False, "details_truncated": True,
                               "issues": ["Diagnostic metadata exceeds the report size limit."]})
        max(remaining, key=lambda items: len(json.dumps(items))).pop()
        result["details_truncated"] = True
        result["omitted_detail_entries"] += 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey", type=Path)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--variable", required=True)
    args = parser.parse_args(argv)
    try:
        result = collect(args.survey, args.dataset, args.variable)
        report = render(result)
        print(report, flush=True)
        return 0 if json.loads(report).get("complete") is True else 1
    except Exception as exc:
        print(json.dumps({"complete": False, "read_only": True,
                          "error": f"{type(exc).__name__}: {str(exc)[:500]}"}), flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
