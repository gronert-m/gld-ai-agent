"""Read-only dataset facts and comparisons using explicitly supplied identifiers.

This module never searches for keys, coerces identifier types, executes assembly,
or writes datasets. Comparisons align only complete, unique identifiers on both
sides and return aggregate counts. A retain_master recommendation concerns one
shared column on the matched records; it does not establish release authority,
permit dropping a source population, or establish conceptual equivalence.

Results carry a private _snapshot for assert_unchanged(). Callers must omit it
from model/report payloads. Inventory snapshots cover header metadata only;
comparison snapshots cover the exact file bytes before and after reading values.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import pandas as pd
import pyreadstat

MAX_FILE_BYTES = 512 * 1024 * 1024
MAX_ROWS = 2_000_000
MAX_SELECTED_CELLS = 12_000_000
MAX_IDENTIFIERS = 16
MAX_METADATA_VARIABLES = 10_000
MAX_CATEGORY_DEFINITIONS = 20_000


class DatasetReviewError(ValueError):
    """Controlled error text containing no respondent values."""


def _path(paths, name):
    if not isinstance(name, str) or name not in paths:
        raise DatasetReviewError("Use an exact filename from the supplied inventory.")
    path = Path(paths[name])
    if (path.name != name or path.suffix.lower() != ".dta" or path.is_symlink()
            or not path.is_file()):
        raise DatasetReviewError("The requested dataset must be a regular raw DTA file, not a link.")
    return path.resolve()


def _read(path, **kwargs):
    options = {"disable_datetime_conversion": True, "user_missing": True, **kwargs}
    try:
        return pyreadstat.read_dta(str(path), **options)
    except UnicodeDecodeError:
        return pyreadstat.read_dta(str(path), encoding="WINDOWS-1252", **options)


def _code(value, kind):
    if isinstance(value, str):
        if kind == "numeric":
            if len(value) != 1 or not "a" <= value <= "z":
                raise DatasetReviewError("A numeric category definition has an unsupported missing code.")
            return {"code": "." + value, "code_type": "stata_missing"}
        return {"code": value, "code_type": "string"}
    number = float(value)
    if not math.isfinite(number):
        raise DatasetReviewError("A category definition has an unsupported code.")
    return {"code": format(number, ".17g"), "code_type": "numeric"}


def _metadata(meta):
    names = list(meta.column_names)
    if len(names) != len(set(names)) or len(names) > MAX_METADATA_VARIABLES:
        raise DatasetReviewError("Variable identities are duplicated or exceed the metadata limit.")
    categories = meta.variable_value_labels or {}
    if sum(len(definitions or {}) for definitions in categories.values()) > MAX_CATEGORY_DEFINITIONS:
        raise DatasetReviewError("Category definitions exceed the metadata limit.")
    variables = []
    for name in names:
        storage = str((meta.readstat_variable_types or {}).get(name, "unknown"))
        if storage not in {"string", "int8", "int16", "int32", "float", "double"}:
            raise DatasetReviewError("A variable has an unsupported raw storage type.")
        kind = "string" if storage == "string" else "numeric"
        definitions = [{**_code(code, kind), "label": str(label)}
                       for code, label in (categories.get(name) or {}).items()]
        definitions.sort(key=lambda item: (item["code_type"], item["code"]))
        variables.append({"name": name, "type": kind, "storage_type": storage,
                          "label": str((meta.column_names_to_labels or {}).get(name) or ""),
                          "category_definitions": definitions,
                          "format": str((meta.original_variable_types or {}).get(name) or ""),
                          "missing_handling": ("Empty string is missing; other string codes remain literal."
                              if kind == "string" else "Stata . and .a through .z are distinct missing states.")})
    return variables


def _header(path):
    before = path.stat()
    _, meta = _read(path, metadataonly=True)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise DatasetReviewError("Dataset changed while its header was being read.")
    rows = meta.number_rows
    if rows is not None and (not isinstance(rows, int) or rows < 0):
        rows = None
    return {"rows": rows, "variable_count": len(meta.column_names), "variables": _metadata(meta)}


def _header_hash(header):
    return hashlib.sha256(json.dumps(header, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode("utf-8")).hexdigest()


def _content_hash(path):
    before = path.stat()
    if before.st_size > MAX_FILE_BYTES:
        raise DatasetReviewError("Dataset exceeds the per-file byte limit for value comparison.")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise DatasetReviewError("Dataset changed while its bytes were being checked.")
    return {"sha256": digest.hexdigest(), "size": after.st_size}


def _reason(exc):
    return str(exc) if isinstance(exc, DatasetReviewError) else "The local dataset read or comparison could not complete."


def inventory(paths: dict[str, Path]) -> dict:
    """Measure raw headers only; report unavailable facts instead of guessing.

    Each dataset has file, status, rows, variable_count and variables. Variables
    expose names, raw storage/semantic types, labels, category definitions, format
    and missing handling. No observed values or value statistics are returned.
    """
    result = {"status": "measured", "datasets": [], "issues": [], "_snapshot": {}}
    for name in sorted(paths):
        entry = {"file": name, "status": "unverified", "rows": None,
                 "variable_count": None, "variables": []}
        try:
            path = _path(paths, name)
            header = _header(path)
            entry.update(header)
            entry["status"] = "measured"
            result["_snapshot"][name] = {"path": str(path), "kind": "header",
                                         "sha256": _header_hash(header)}
        except Exception as exc:
            result["status"] = "unverified"
            entry["reason"] = _reason(exc)
            result["issues"].append({"file": name, "reason": entry["reason"]})
        result["datasets"].append(entry)
    if not result["datasets"]:
        result["status"] = "unverified"
        result["issues"].append({"reason": "No datasets were supplied."})
    return result


def assert_unchanged(receipt: dict) -> None:
    """Revalidate the receipt's private header/content snapshots; raises on change."""
    snapshots = receipt.get("_snapshot")
    if not isinstance(snapshots, dict):
        raise DatasetReviewError("No dataset snapshot is available to validate.")
    try:
        for name, snapshot in snapshots.items():
            path = _path({name: Path(snapshot["path"])}, name)
            if snapshot["kind"] == "header":
                same = _header_hash(_header(path)) == snapshot["sha256"]
            elif snapshot["kind"] == "content":
                same = _content_hash(path) == {"sha256": snapshot["sha256"], "size": snapshot["size"]}
            else:
                raise DatasetReviewError("The dataset snapshot has an unsupported kind.")
            if not same:
                raise DatasetReviewError("Dataset evidence changed; repeat the local review.")
    except DatasetReviewError:
        raise
    except Exception:
        raise DatasetReviewError("Dataset evidence is no longer readable; repeat the local review.") from None


def _missing(series, metadata, user_missing):
    mask = series.isna()
    states = pd.Series("", index=series.index, dtype=object)
    states.loc[mask] = "."
    if metadata["type"] == "string":
        empty = series.eq("").fillna(False)
        mask |= empty
        states.loc[empty] = "empty_string"
    else:
        for code in user_missing:
            if not isinstance(code, str) or len(code) != 1 or not "a" <= code <= "z":
                raise DatasetReviewError("An extended missing code is unsupported.")
            extended = series.eq(code).fillna(False)
            mask |= extended
            states.loc[extended] = "." + code
    return mask, states


def _metadata_conflicts(master, using):
    conflicts = []
    for field, text in (("type", "String/numeric types differ."),
                        ("storage_type", "Raw storage types differ."),
                        ("category_definitions", "Raw category definitions differ.")):
        if master[field] != using[field]:
            conflicts.append(text)
    if master["label"].strip() != using["label"].strip():
        conflicts.append("Raw variable labels differ or are missing on one side.")
    elif not master["label"].strip():
        conflicts.append("Neither file supplies a raw variable definition; equal values alone do not establish meaning.")
    if master["format"] != using["format"] and any(
            value.startswith(("%t", "%d")) for value in (master["format"], using["format"])):
        conflicts.append("Date/time meanings differ.")
    return conflicts


def _variable(name, master, using):
    return {"name": name, "status": "unverified", "recommendation": "unverified",
            "metadata_conflicts": _metadata_conflicts(master, using),
            "counts": {key: None for key in ("matched_rows", "equal_values", "different_values",
                        "both_missing", "master_missing", "using_missing", "different_missing_codes")}}


def compare_shared_variables(paths: dict[str, Path], master: str, using: str,
                             identifiers: list[dict[str, str]]) -> dict:
    """Compare exact-name shared columns on supplied documented identifiers only.

    Both identifier tuples must be complete and unique. Unsupported one-to-many
    or many-to-one relationships return unverified, without deduplicating data.
    Identifiers may have different names, but strings are never converted to
    numbers. No variable or identifier mapping is inferred. Callers must verify
    the documentary basis and common sample/period before offering this tool.

    Per-variable status describes matched-record values: equal, different, or
    unverified (including no matches or entirely missing values). Recommendation
    is separate: retain_master also requires complete using coverage and matching
    raw definitions. Duplicate-key counts count every row in a duplicate tuple.
    both_missing includes different_missing_codes; the remaining value-count
    categories are disjoint. No value comparison uses samples or tolerances.
    """
    result = {"status": "unverified", "master": master, "using": using,
              "identifiers": identifiers, "variables": [], "issues": [], "_snapshot": {},
              "counts": {key: None for key in ("matched", "master_only", "using_only",
                         "master_missing_keys", "using_missing_keys", "master_duplicate_keys", "using_duplicate_keys")}}
    try:
        if master == using:
            raise DatasetReviewError("Compare two different datasets.")
        selected_paths = {name: _path(paths, name) for name in (master, using)}
        if (not isinstance(identifiers, list) or not 1 <= len(identifiers) <= MAX_IDENTIFIERS
                or any(not isinstance(pair, dict) or set(pair) != {"master", "using"}
                       or any(not isinstance(pair[side], str) or not pair[side] for side in ("master", "using"))
                       for pair in identifiers)):
            raise DatasetReviewError("Supply 1–16 explicit master/using identifier pairs.")
        keys = {side: [pair[side] for pair in identifiers] for side in ("master", "using")}
        if any(len(value) != len(set(value)) for value in keys.values()):
            raise DatasetReviewError("An identifier column cannot occur twice in a tuple.")
        headers = {name: _header(path) for name, path in selected_paths.items()}
        metadata = {name: {entry["name"]: entry for entry in header["variables"]} for name, header in headers.items()}
        for side, name in (("master", master), ("using", using)):
            if any(key not in metadata[name] for key in keys[side]):
                raise DatasetReviewError("A supplied identifier is absent from its dataset.")
        identifier_names = set(keys["master"]) | set(keys["using"])
        shared = [name for name in metadata[master] if name in metadata[using] and name not in identifier_names]
        result["variables"] = [_variable(name, metadata[master][name], metadata[using][name]) for name in shared]
        columns = {master: list(dict.fromkeys(keys["master"] + shared)),
                   using: list(dict.fromkeys(keys["using"] + shared))}
        cells = 0
        for name, header in headers.items():
            if selected_paths[name].stat().st_size > MAX_FILE_BYTES:
                raise DatasetReviewError("Dataset exceeds the per-file byte limit for value comparison.")
            if header["rows"] is None or header["rows"] > MAX_ROWS:
                raise DatasetReviewError("Dataset row count is unavailable or exceeds the comparison limit.")
            cells += header["rows"] * len(columns[name])
        if cells > MAX_SELECTED_CELLS:
            raise DatasetReviewError("Selected identifier/shared-variable cells exceed the comparison limit.")
        for pair in identifiers:
            left, right = metadata[master][pair["master"]], metadata[using][pair["using"]]
            if left["type"] != right["type"]:
                raise DatasetReviewError("Identifier string/numeric types differ; no conversion is permitted.")
            if left["category_definitions"] != right["category_definitions"]:
                raise DatasetReviewError("Identifier category definitions differ; identity is unverified.")
            if left["format"] != right["format"] and any(
                    fmt.startswith(("%t", "%d")) for fmt in (left["format"], right["format"])):
                raise DatasetReviewError("Identifier date/time meanings differ; identity is unverified.")
        for name, path in selected_paths.items():
            result["_snapshot"][name] = {"path": str(path), "kind": "content", **_content_hash(path)}
        frames, missing_codes = {}, {}
        for name, path in selected_paths.items():
            frame, actual = _read(path, usecols=columns[name], row_limit=headers[name]["rows"] + 1)
            if len(frame) != headers[name]["rows"] or list(frame.columns) != [column for column in metadata[name] if column in columns[name]]:
                raise DatasetReviewError("Dataset shape changed during comparison.")
            if _metadata(actual) != [entry for entry in headers[name]["variables"] if entry["name"] in columns[name]]:
                raise DatasetReviewError("Dataset metadata changed during comparison.")
            frames[name] = frame
            missing_codes[name] = actual.missing_user_values or {}
        for side, name in (("master", master), ("using", using)):
            frame = frames[name]
            missing = pd.Series(False, index=frame.index)
            for key in keys[side]:
                missing |= _missing(frame[key], metadata[name][key], missing_codes[name].get(key, []))[0]
            result["counts"][side + "_missing_keys"] = int(missing.sum())
            result["counts"][side + "_duplicate_keys"] = int(frame.duplicated(keys[side], keep=False).sum())
        if any(result["counts"][key] for key in ("master_missing_keys", "using_missing_keys", "master_duplicate_keys", "using_duplicate_keys")):
            raise DatasetReviewError("Identifiers must be complete and unique on both sides; m:1/1:m comparisons are not supported.")
        master_index = pd.MultiIndex.from_frame(frames[master][keys["master"]])
        using_index = pd.MultiIndex.from_frame(frames[using][keys["using"]])
        positions = master_index.get_indexer(using_index)
        matched = positions >= 0
        count = int(matched.sum())
        result["counts"].update(matched=count, master_only=len(master_index) - count,
                                using_only=len(using_index) - count)
        left = frames[master].iloc[positions[matched]].reset_index(drop=True)
        right = frames[using].loc[matched].reset_index(drop=True)
        for item in result["variables"]:
            name = item["name"]
            lm, lc = _missing(left[name], metadata[master][name], missing_codes[master].get(name, []))
            rm, rc = _missing(right[name], metadata[using][name], missing_codes[using].get(name, []))
            informative = ~lm & ~rm
            same = left[name].eq(right[name]).fillna(False)
            counts = {"matched_rows": count, "equal_values": int((informative & same).sum()),
                      "different_values": int((informative & ~same).sum()), "both_missing": int((lm & rm).sum()),
                      "master_missing": int((lm & ~rm).sum()), "using_missing": int((~lm & rm).sum()),
                      "different_missing_codes": int((lm & rm & lc.ne(rc)).sum())}
            item["counts"] = counts
            different = any(counts[key] for key in ("different_values", "master_missing", "using_missing", "different_missing_codes"))
            if different:
                item.update(status="different", recommendation="review")
            elif count and counts["equal_values"]:
                item.update(status="equal", recommendation=("review" if result["counts"]["using_only"] or item["metadata_conflicts"] else "retain_master"))
            elif item["metadata_conflicts"] or result["counts"]["using_only"]:
                item["recommendation"] = "review"
        result["status"] = "compared"
        if not count:
            result["issues"].append("No documented identifiers matched; shared values remain unverified.")
        if not shared:
            result["issues"].append("No exact-name shared non-identifier columns were found.")
    except Exception as exc:
        result["issues"].append(_reason(exc))
        # Counts may be partial, but no recommendation survives a failed read or
        # source change. They cannot establish equality of the current files.
        for item in result["variables"]:
            item.update(status="unverified", recommendation="unverified")
    finally:
        if result["_snapshot"]:
            try:
                assert_unchanged(result)
            except Exception as exc:
                result["status"] = "unverified"
                result["issues"].append(_reason(exc))
                for item in result["variables"]:
                    item.update(status="unverified", recommendation="unverified")
    return result
