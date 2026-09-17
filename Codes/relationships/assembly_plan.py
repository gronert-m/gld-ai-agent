"""Measure and publish explicit survey assembly plans without changing raw files.

This executor makes no relevance, duplicate, or schema-similarity inference.
An append may contain complementary columns. Its declared observation key,
metadata compatibility, and complete source coverage decide whether it is safe.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any

import pandas as pd
import pyreadstat

_PROFILE_PATH = Path(__file__).resolve().parents[1] / "varprofile" / "python_profiles.py"
_SPEC = importlib.util.spec_from_file_location("assembly_python_profiles", _PROFILE_PATH)
_PROFILES = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_PROFILES)

class PlanError(ValueError):
    """A controlled explanation containing metadata, never respondent values."""


OWNER = "gld.assembly_plan"
MAX_FILES = 200
MAX_GROUPS = 200
MAX_PLAN_BYTES = 1_000_000
MAX_FILE_BYTES = 2_000_000_000
MAX_TOTAL_BYTES = 4_000_000_000
MAX_ROWS = 10_000_000
MAX_CELLS = 100_000_000
_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}\Z")
_NAME = re.compile(r"[^\W\d]\w{0,31}\Z", re.UNICODE)


def _canonical(plan: dict) -> str:
    return json.dumps(plan, sort_keys=True, ensure_ascii=False, allow_nan=False)


def _text(value: Any, what: str) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > 4000:
        raise PlanError(f"{what} must be nonempty text of at most 4000 characters")


def _keys(value: Any, what: str) -> None:
    if (not isinstance(value, list) or not 1 <= len(value) <= 16
            or any(not isinstance(v, str) or not _NAME.fullmatch(v) for v in value)
            or len(set(value)) != len(value)):
        raise PlanError(f"{what} must contain 1–16 distinct Stata variable names")


def _leaf(value: Any) -> bool:
    return (isinstance(value, str) and bool(value) and value not in {".", ".."}
            and "/" not in value and "\\" not in value and ":" not in value
            and not any(ord(c) < 32 for c in value) and len(value) <= 255)


def _validate_plan(plan: dict, available_files: list[str]) -> None:
    """Validate structure, complete inventory, ordered DAG and source coverage."""
    if not isinstance(plan, dict):
        raise PlanError("plan must be an object")
    if len(_canonical(plan).encode("utf-8")) > MAX_PLAN_BYTES:
        raise PlanError("plan exceeds the 1 MB limit")
    if set(plan) - {"files", "groups", "outputs", "issues"}:
        raise PlanError("unknown plan fields")
    files, groups, outputs = (plan.get(k) for k in ("files", "groups", "outputs"))
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        raise PlanError("files must account for 1–200 datasets")
    if not isinstance(groups, list) or len(groups) > MAX_GROUPS:
        raise PlanError("groups must be an ordered list of at most 200 operations")
    if not isinstance(outputs, list) or not outputs or len(outputs) != len(set(outputs)):
        raise PlanError("outputs must be a nonempty list of distinct references")
    listed, dispositions, lineage, units = [], {}, {}, {}
    for row in files:
        if not isinstance(row, dict) or set(row) - {
                "file", "module", "observation_unit", "population", "period",
                "disposition", "evidence", "exclusion_reason", "duplicate_of", "reusable"}:
            raise PlanError("invalid file record or unknown file fields")
        name = row.get("file")
        if not _leaf(name) or not name.lower().endswith(".dta"):
            raise PlanError("file must be a direct .dta filename")
        for field in ("module", "observation_unit", "population", "period", "evidence"):
            _text(row.get(field), f"{name}: {field}")
        disposition = row.get("disposition")
        if "reusable" in row and type(row["reusable"]) is not bool:
            raise PlanError(f"{name}: reusable must be a boolean")
        if row.get("reusable") and (disposition != "include" or row["observation_unit"].lower() not in {"household", "lookup", "reference", "bridge"}):
            raise PlanError(f"{name}: reusable is allowed only for an included household/lookup/reference/bridge with evidence")
        if disposition not in {"include", "exclude", "unresolved"}:
            raise PlanError(f"{name}: invalid disposition")
        if disposition == "exclude":
            if row.get("exclusion_reason") not in {"reference", "nonrespondent", "not_needed", "duplicate"}:
                raise PlanError(f"{name}: exclusion needs an explicit supported exclusion_reason")
            if row["exclusion_reason"] == "duplicate" and not _leaf(row.get("duplicate_of")):
                raise PlanError(f"{name}: duplicate exclusion needs duplicate_of")
        elif row.get("duplicate_of") or row.get("exclusion_reason"):
            raise PlanError(f"{name}: exclusion fields require exclude disposition")
        listed.append(name)
        dispositions[name] = disposition
        lineage[name] = {name}
        units[name] = row["observation_unit"].strip().casefold()
    if len(set(listed)) != len(listed) or set(listed) != set(available_files):
        raise PlanError("files must account for every available .dta exactly once")
    file_rows = {r["file"]: r for r in files}
    for row in files:
        if row.get("exclusion_reason") == "duplicate":
            other = file_rows.get(row["duplicate_of"])
            if other is None or other["file"] == row["file"] or other["disposition"] != "include":
                raise PlanError("duplicate_of must name a different included raw file")
            if any(row[k] != other[k] for k in ("observation_unit", "population", "period")):
                raise PlanError("duplicate exclusion requires identical unit, population and period")
    for group in groups:
        if not isinstance(group, dict) or set(group) - {
                "id", "label", "operation", "inputs", "observation_unit", "evidence",
                "left_key", "right_key", "cardinality", "row_key", "tags", "renames"}:
            raise PlanError("invalid group record or unknown group fields")
        ident, operation, inputs = (group.get(k) for k in ("id", "operation", "inputs"))
        if not isinstance(ident, str) or not _ID.fullmatch(ident) or ident in lineage:
            raise PlanError("group id must be a unique safe identifier")
        for field in ("label", "observation_unit", "evidence"):
            _text(group.get(field), f"{ident}: {field}")
        if operation not in {"merge", "append"}:
            raise PlanError(f"{ident}: operation must be merge or append")
        if (not isinstance(inputs, list) or len(inputs) < 2
                or any(not isinstance(i, str) or i not in lineage for i in inputs)
                or len(set(inputs)) != len(inputs)):
            raise PlanError(f"{ident}: inputs must be distinct raw files or earlier groups")
        sources = set().union(*(lineage[i] for i in inputs))
        if any(dispositions[s] != "include" for s in sources):
            raise PlanError(f"{ident}: excluded/unresolved input cannot be assembled")
        if operation == "merge":
            if len(inputs) != 2 or group.get("cardinality") not in {"1:1", "m:1", "1:m"}:
                raise PlanError(f"{ident}: binary merge requires 1:1, m:1 or 1:m cardinality")
            _keys(group.get("left_key"), f"{ident}: left_key")
            _keys(group.get("right_key"), f"{ident}: right_key")
            if len(group["left_key"]) != len(group["right_key"]):
                raise PlanError(f"{ident}: key arities differ")
        else:
            if any(k in group for k in ("left_key", "right_key", "cardinality")):
                raise PlanError(f"{ident}: append cannot carry merge settings")
            _keys(group.get("row_key"), f"{ident}: append row_key")
            if any(units[i] != group["observation_unit"].strip().casefold() for i in inputs):
                raise PlanError(f"{ident}: append observation units differ; do not combine different record grains")
            repeated = {s for s in sources if sum(s in lineage[i] for i in inputs) > 1}
            if any(not file_rows[s].get("reusable", False) for s in repeated):
                raise PlanError(f"{ident}: append repeats respondent raw lineage; only explicit reusable bridges may repeat")
        if "row_key" in group:
            _keys(group["row_key"], f"{ident}: row_key")
        tags, renames = group.get("tags", {}), group.get("renames", {})
        if not isinstance(tags, dict) or not isinstance(renames, dict):
            raise PlanError(f"{ident}: tags and renames must be objects")
        for column, values in tags.items():
            if not isinstance(column, str) or not _NAME.fullmatch(column) or not isinstance(values, dict) or set(values) != set(inputs):
                raise PlanError(f"{ident}: each tag needs a new column and a value for every input")
            for value in values.values():
                _text(value, f"{ident}: tag value")
        for ref, mapping in renames.items():
            if ref not in inputs or not isinstance(mapping, dict):
                raise PlanError(f"{ident}: renames must name an input")
            if any(not isinstance(k, str) or not _NAME.fullmatch(k) or not isinstance(v, str) or not _NAME.fullmatch(v) for k, v in mapping.items()):
                raise PlanError(f"{ident}: invalid rename column")
            if len(set(mapping.values())) != len(mapping):
                raise PlanError(f"{ident}: colliding rename destinations")
        lineage[ident] = sources
        units[ident] = group["observation_unit"].strip().casefold()
    if any(not isinstance(o, str) or o not in lineage for o in outputs):
        raise PlanError("outputs must name raw files or defined groups")
    reached = set().union(*(lineage[o] for o in outputs))
    if reached != {n for n, state in dispositions.items() if state == "include"}:
        raise PlanError("every included raw file must reach an output; excluded/unresolved files cannot be outputs")
    for issue in plan.get("issues", []):
        if not isinstance(issue, dict) or issue.get("severity") not in {"blocking", "review"}:
            raise PlanError("issues require blocking/review severity")
        _text(issue.get("message"), "issue message")
        if "files" in issue and (not isinstance(issue["files"], list) or any(n not in dispositions for n in issue["files"])):
            raise PlanError("issue files must name known datasets")


def validate_plan(plan: dict, available_files: list[str]) -> None:
    """Raise ValueError for invalid structure, references or coverage."""
    try:
        _validate_plan(plan, available_files)
    except (TypeError, KeyError, OverflowError) as exc:
        raise PlanError(f"malformed assembly plan: {exc}") from exc


def _fingerprint(path: Path) -> dict:
    before = path.stat()
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1_048_576), b""):
            h.update(chunk)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise PlanError(f"source changed while hashing: {path.name}")
    return {"sha256": h.hexdigest(), "size": after.st_size}


def _inventory(folder: Path) -> dict[str, Path]:
    if not folder.is_dir():
        raise PlanError("stata_dir is not an existing directory")
    found = {}
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() != ".dta":
            continue
        if path.is_symlink() or not path.is_file() or path.resolve().parent != folder.resolve():
            raise PlanError(f"unsafe raw dataset path: {path.name}")
        found[path.name] = path
    if sum(p.stat().st_size for p in found.values()) > MAX_TOTAL_BYTES or any(p.stat().st_size > MAX_FILE_BYTES for p in found.values()):
        raise PlanError("raw datasets exceed the configured byte limits")
    return found


@dataclass
class _Table:
    frame: pd.DataFrame
    metadata: dict[str, dict]
    lineage: dict[str, list[dict]]
    sources: set[str]


def _bounds(frame: pd.DataFrame) -> None:
    if len(frame) > MAX_ROWS or frame.size > MAX_CELLS:
        raise PlanError("assembled table exceeds row/cell limits")
    if frame.empty or not len(frame.columns):
        raise PlanError("empty datasets cannot establish an assembly")


def _read(path: Path) -> _Table:
    try:
        _, header = pyreadstat.read_dta(str(path), metadataonly=True,
                                       disable_datetime_conversion=True)
    except UnicodeDecodeError:
        _, header = pyreadstat.read_dta(str(path), metadataonly=True,
                                       disable_datetime_conversion=True, encoding="WINDOWS-1252")
    rows, columns = header.number_rows, len(header.column_names)
    if rows is None or rows < 0:
        raise PlanError(f"{path.name}: source row count is unavailable before loading")
    if rows > MAX_ROWS or rows * columns > MAX_CELLS:
        raise PlanError(f"{path.name}: source exceeds row/cell limits before loading")
    frame, meta = _PROFILES.read_dta(path)
    _bounds(frame)
    numeric = [c for c in frame if meta.readstat_variable_types.get(c) != "string"]
    # The shared profile reader normalizes .a–.z to NaN. Refuse such sources
    # instead of silently changing their missing-value identities in a DTA.
    if numeric:
        try:
            _, missing_meta = pyreadstat.read_dta(str(path), usecols=numeric, user_missing=True,
                                                disable_datetime_conversion=True)
        except UnicodeDecodeError:
            _, missing_meta = pyreadstat.read_dta(str(path), usecols=numeric, user_missing=True,
                                                disable_datetime_conversion=True, encoding="WINDOWS-1252")
        if missing_meta.missing_user_values:
            raise PlanError(f"{path.name}: extended missing values need an explicit lossless policy")
    metadata, lineage = {}, {}
    for name in frame:
        label = (meta.column_names_to_labels or {}).get(name) or ""
        metadata[name] = {"kind": "string" if meta.readstat_variable_types.get(name) == "string" else "numeric",
                          "label": label, "format": (meta.original_variable_types or {}).get(name) or "",
                          "values": dict((meta.variable_value_labels or {}).get(name) or {})}
        lineage[name] = [{"dataset": path.name, "variable": name, "label": label}]
    return _Table(frame, metadata, lineage, {path.name})


def _missing(series: pd.Series, kind: str) -> pd.Series:
    result = series.isna()
    return result | series.eq("") if kind == "string" else result


def _unique(table: _Table, keys: list[str], where: str) -> None:
    for key in keys:
        if key not in table.frame:
            raise PlanError(f"{where}: key {key} does not exist after renames/tags")
        if _missing(table.frame[key], table.metadata[key]["kind"]).any():
            raise PlanError(f"{where}: missing row/join key {key}")
    if table.frame.duplicated(keys).any():
        raise PlanError(f"{where}: row key is not unique")


def _prepare(table: _Table, group: dict, ref: str) -> _Table:
    mapping = group.get("renames", {}).get(ref, {})
    if any(name not in table.frame for name in mapping):
        raise PlanError(f"{group['id']}: rename source does not exist in {ref}")
    names = [mapping.get(c, c) for c in table.frame]
    if len(names) != len(set(names)):
        raise PlanError(f"{group['id']}: rename overwrites another column")
    frame = table.frame.rename(columns=mapping).copy()
    metadata = {mapping.get(c, c): dict(m) for c, m in table.metadata.items()}
    lineage = {mapping.get(c, c): list(v) for c, v in table.lineage.items()}
    for column, values in group.get("tags", {}).items():
        if column in frame:
            raise PlanError(f"{group['id']}: tag would overwrite {column}")
        frame[column] = values[ref]
        metadata[column] = {"kind": "string", "label": column, "format": "%80s", "values": {}}
        lineage[column] = []  # A declared tag is derived, not a raw variable.
    return _Table(frame, metadata, lineage, set(table.sources))


def _combine_metadata(tables: list[_Table], issues: list[dict], ident: str) -> tuple[dict, dict]:
    metadata, lineage = {}, {}
    for table in tables:
        for col, new in table.metadata.items():
            if col in metadata:
                old = metadata[col]
                if old["kind"] != new["kind"]:
                    raise PlanError(f"{ident}: incompatible string/numeric types for {col}; use explicit renames")
                if old["values"] != new["values"]:
                    raise PlanError(f"{ident}: incompatible code labels for {col}; reconcile or rename explicitly")
                if old["format"] != new["format"] and any(str(f).startswith(("%t", "%d")) for f in (old["format"], new["format"])):
                    raise PlanError(f"{ident}: incompatible date/time formats for {col}")
                if old["label"] != new["label"]:
                    issue = {"severity": "review", "message": f"{ident}: differing variable labels for {col}; the first label is retained and all source labels remain in lineage"}
                    if issue not in issues:
                        issues.append(issue)
                for source in table.lineage[col]:
                    if source not in lineage[col]:
                        lineage[col].append(source)
            else:
                metadata[col] = dict(new)
                lineage[col] = list(table.lineage[col])
    return metadata, lineage


def _merge(group: dict, tables: list[_Table], issues: list[dict]) -> tuple[_Table, dict]:
    left, right = tables
    lk, rk = group["left_key"], group["right_key"]
    for table, keys in ((left, lk), (right, rk)):
        for key in keys:
            if key not in table.frame or _missing(table.frame[key], table.metadata[key]["kind"]).any():
                raise PlanError(f"{group['id']}: missing/unknown join key {key}")
    for a, b in zip(lk, rk):
        if left.metadata[a]["kind"] != right.metadata[b]["kind"]:
            raise PlanError(f"{group['id']}: incompatible key types {a}/{b}; no implicit conversion")
    l_unique, r_unique = not left.frame.duplicated(lk).any(), not right.frame.duplicated(rk).any()
    card = group["cardinality"]
    if (not l_unique and not r_unique) or (card in {"1:1", "1:m"} and not l_unique) or (card in {"1:1", "m:1"} and not r_unique):
        raise PlanError(f"{group['id']}: measured uniqueness violates {card}; m:m is never executed")
    # Align the right key to the left spelling without erasing another variable.
    align = {b: a for a, b in zip(lk, rk) if a != b}
    names = [align.get(c, c) for c in right.frame]
    if len(names) != len(set(names)):
        raise PlanError(f"{group['id']}: right key alignment collides; provide explicit renames")
    right = _Table(right.frame.rename(columns=align), {align.get(c, c): m for c, m in right.metadata.items()},
                   {align.get(c, c): v for c, v in right.lineage.items()}, right.sources)
    metadata, lineage = _combine_metadata([left, right], issues, group["id"])
    common = [c for c in left.frame if c in right.frame and c not in lk]
    reserved = set(left.frame) | set(right.frame)
    def temp(prefix):
        name = prefix
        while name in reserved:
            name += "_"
        reserved.add(name)
        return name
    remap = {c: temp("__using_" + str(i)) for i, c in enumerate(common)}
    indicator = temp("__join_state")
    # A validated one-sided merge has at most the sum of input rows. Refuse
    # large allocations before pandas can create the resulting frame.
    projected_rows = len(left.frame) + len(right.frame)
    if projected_rows > MAX_ROWS or projected_rows * len(metadata) > MAX_CELLS:
        raise PlanError(f"{group['id']}: projected merge exceeds row/cell limits")
    frame = left.frame.merge(right.frame.rename(columns=remap), how="outer", on=lk,
                             validate=card, indicator=indicator, sort=False)
    counts = frame[indicator].value_counts()
    check = {"id": group["id"], "operation": "merge", "cardinality": card,
             "left_unique": l_unique, "right_unique": r_unique,
             "matched": int(counts.get("both", 0)), "left_only": int(counts.get("left_only", 0)),
             "right_only": int(counts.get("right_only", 0)), "rows": len(frame)}
    if not check["matched"]:
        raise PlanError(f"{group['id']}: zero matched rows ({check['left_only']} left-only, {check['right_only']} right-only); the proposed keys do not establish a merge")
    if check["left_only"] or check["right_only"]:
        issues.append({"severity": "review", "message": f"{group['id']}: merge has {check['matched']} matched, {check['left_only']} left-only and {check['right_only']} right-only rows; all rows are retained, but join coverage needs review"})
    for col in common:
        rhs = remap[col]
        lm, rm = _missing(frame[col], metadata[col]["kind"]), _missing(frame[rhs], metadata[col]["kind"])
        if ((~lm & ~rm) & ~frame[col].eq(frame[rhs])).any():
            raise PlanError(f"{group['id']}: populated shared values conflict in {col}; provide explicit renames")
        frame[col] = frame[col].where(~lm, frame[rhs])
    frame = frame.drop(columns=[indicator, *remap.values()])
    return _Table(frame, metadata, lineage, left.sources | right.sources), check


def _append(group: dict, tables: list[_Table], issues: list[dict]) -> tuple[_Table, dict]:
    metadata, lineage = _combine_metadata(tables, issues, group["id"])
    rows = sum(len(t.frame) for t in tables)
    if rows > MAX_ROWS or rows * len(metadata) > MAX_CELLS:
        raise PlanError(f"{group['id']}: projected append exceeds row/cell limits")
    frame = pd.concat([t.frame for t in tables], ignore_index=True, sort=False)
    table = _Table(frame, metadata, lineage, set().union(*(t.sources for t in tables)))
    _unique(table, group["row_key"], group["id"])
    return table, {"id": group["id"], "operation": "append", "input_rows": [len(t.frame) for t in tables],
                   "rows": len(frame), "row_key": group["row_key"], "row_key_unique": True}


def _measure(plan: dict, stata_dir: Path, *, expected_source_fingerprints: dict | None = None) -> tuple[dict, dict[str, _Table]]:
    result = {"status": "blocked", "outputs": [], "groups": [], "issues": []}
    try:
        paths = _inventory(Path(stata_dir))
        validate_plan(plan, list(paths))
        result["plan_sha256"] = hashlib.sha256(_canonical(plan).encode("utf-8")).hexdigest()
        result["issues"] = list(plan.get("issues", []))
        result["issues"] += [{"severity": "blocking", "message": f"{r['file']}: disposition is unresolved", "files": [r["file"]]}
                             for r in plan["files"] if r["disposition"] == "unresolved"]
        unknown = {"unknown", "unspecified", "unresolved", "not known", "?"}
        for row in plan["files"]:
            if row["disposition"] == "include":
                fields = [k for k in ("module", "observation_unit", "population", "period", "evidence")
                          if row[k].strip().casefold() in unknown]
                if fields:
                    result["issues"].append({"severity": "blocking", "message": f"{row['file']}: unresolved context ({', '.join(fields)}); the file remains relevant but publication is held", "files": [row["file"]]})
        if any(i["severity"] == "blocking" for i in result["issues"]):
            return result, {}
        fingerprints = {n: _fingerprint(p) for n, p in paths.items()}
        result["source_fingerprints"] = fingerprints
        if expected_source_fingerprints is not None and fingerprints != expected_source_fingerprints:
            raise PlanError("raw source inventory or bytes changed since the approved preview; preview the plan again before assembly")
        for row in plan["files"]:
            if row.get("exclusion_reason") == "duplicate" and fingerprints[row["file"]] != fingerprints[row["duplicate_of"]]:
                raise PlanError(f"{row['file']}: duplicate exclusion is not supported by full-byte equality")
        remaining = Counter(ref for g in plan["groups"] for ref in g["inputs"])
        remaining.update(plan["outputs"])
        built: dict[str, _Table] = {}
        def get(ref):
            return built[ref] if ref in built else _read(paths[ref])
        for group in plan["groups"]:
            tables = [_prepare(get(ref), group, ref) for ref in group["inputs"]]
            if group["operation"] == "merge":
                table, check = _merge(group, tables, result["issues"])
            else:
                table, check = _append(group, tables, result["issues"])
            if group.get("row_key"):
                _unique(table, group["row_key"], group["id"])
            _bounds(table.frame)
            built[group["id"]] = table
            result["groups"].append(check)
            for ref in group["inputs"]:
                remaining[ref] -= 1
                if not remaining[ref]:
                    built.pop(ref, None)
        output_tables = {ref: get(ref) for ref in plan["outputs"]}
        for ref, table in output_tables.items():
            result["outputs"].append({"id": ref, "rows": len(table.frame), "columns": list(table.frame),
                                      "sources": sorted(table.sources), "lineage": table.lineage,
                                      "reusable_sources": [r["file"] for r in plan["files"] if r.get("reusable") and r["file"] in table.sources]})
        # No successful result can refer to inputs that changed during analysis.
        if any(_fingerprint(paths[n]) != fp for n, fp in fingerprints.items()):
            raise PlanError("raw source changed during assembly; rerun against a stable input snapshot")
        result["status"] = "ready"
        return result, output_tables
    except PlanError as exc:
        result["issues"].append({"severity": "blocking", "message": str(exc)})
    except Exception as exc:
        result["status"] = "failed"
        result["issues"].append({"severity": "blocking", "message": f"{type(exc).__name__}: local assembly operation failed; respondent values are not included in this report"})
    return result, {}


def preview_plan(plan: dict, stata_dir: Path) -> dict:
    """Read local values and return only aggregate checks; never write files."""
    result, _ = _measure(plan, Path(stata_dir))
    return result


def _atomic_json(path: Path, value: dict) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix=".assembly-json-", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _write_report(root: Path, result: dict) -> None:
    report = root / "assembly-plan.md"
    if report.is_symlink():
        raise PlanError("assembly report must not be a symlink")
    lines = ["# Assembly plan", "", f"Status: {result['status']}", ""]
    if result["status"] == "assembled":
        lines += [f"- {o['id']}: {o['rows']:,} rows; sources: {', '.join(o['sources'])}" for o in result["outputs"]]
    else:
        lines.append("No current completed assembly is available from this run.")
    lines += [f"- {i['severity']}: {i['message']}" for i in result.get("issues", [])]
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")


def invalidate_outputs(output_dir: Path) -> None:
    """Mark an earlier publication unavailable while retaining owned cleanup receipts."""
    root = Path(output_dir)
    if root.is_symlink():
        raise PlanError("output directory must not be a symlink")
    manifest = root / "assembly-manifest.json"
    if not manifest.exists():
        return
    if manifest.is_symlink():
        raise PlanError("manifest must not be a symlink")
    previous = json.loads(manifest.read_text(encoding="utf-8"))
    if previous.get("managed_by") != OWNER:
        raise PlanError("refusing to replace an unowned assembly manifest")
    for name in ("assembly-plan.json", "assembly-plan.md"):
        if (root / name).is_symlink():
            raise PlanError("assembly report must not be a symlink")
    previous["status"] = "not_run"
    previous["issues"] = [{"severity": "blocking", "message": "A new preparation started; the prior assembled files are not current results."}]
    _atomic_json(manifest, previous)
    (root / "assembly-plan.json").unlink(missing_ok=True)
    _write_report(root, previous)


def _invalidate(root: Path) -> None:
    manifest = root / "assembly-manifest.json"
    for name in ("assembly-plan.json", "assembly-plan.md"):
        report = root / name
        if report.is_symlink():
            raise PlanError("assembly report must not be a symlink")
        if report.exists() and not manifest.exists():
            raise PlanError("refusing to replace assembly reports without an owned manifest")
    if manifest.exists():
        if manifest.is_symlink():
            raise PlanError("manifest must not be a symlink")
        previous = json.loads(manifest.read_text(encoding="utf-8"))
        if previous.get("managed_by") != OWNER:
            raise PlanError("refusing to replace an unowned assembly manifest")
        invalidate_outputs(root)
        manifest.unlink()
        for output in previous.get("outputs", []):
            file = output.get("file", "")
            if not isinstance(file, str) or not file.startswith("datasets/") or not _leaf(file[9:]):
                continue
            candidate = root / file
            if candidate.exists():
                if candidate.is_symlink() or candidate.parent.is_symlink() or not candidate.is_file():
                    raise PlanError("unsafe previously generated dataset path")
                if _fingerprint(candidate)["sha256"] != output.get("sha256"):
                    raise PlanError("previous assembled output was modified; it was not deleted")
                candidate.unlink()


def _write_dataset(table: _Table, path: Path) -> None:
    frame = table.frame.copy()
    for col, meta in table.metadata.items():
        if meta["kind"] == "string":
            frame[col] = frame[col].fillna("")
    pyreadstat.write_dta(frame, str(path), version=15,
                        column_labels={c: m["label"] for c, m in table.metadata.items()},
                        variable_value_labels={c: m["values"] for c, m in table.metadata.items() if m["values"]},
                        variable_format={c: m["format"] for c, m in table.metadata.items() if m["format"]})
    actual, meta = _PROFILES.read_dta(path)
    if list(actual) != list(frame) or len(actual) != len(frame):
        raise PlanError("written dataset changed names or row count")
    for col, info in table.metadata.items():
        if not actual[col].eq(frame[col]).fillna(False).where(~(actual[col].isna() & frame[col].isna()), True).all():
            raise PlanError(f"written dataset changed values in {col}")
        if ((meta.column_names_to_labels or {}).get(col) or "") != info["label"]:
            raise PlanError(f"written dataset changed variable label for {col}")
        if dict((meta.variable_value_labels or {}).get(col) or {}) != info["values"]:
            raise PlanError(f"written dataset changed code labels for {col}")
        if info["format"] and (meta.original_variable_types or {}).get(col) != info["format"]:
            raise PlanError(f"written dataset changed display format for {col}")


def execute_plan(plan: dict, stata_dir: Path, output_dir: Path, *, durable_output_dir: Path | None = None,
                 expected_source_fingerprints: dict | None = None) -> dict:
    """Publish a complete, checked assembly; the manifest is written last."""
    root = Path(output_dir).absolute()
    durable_root = Path(durable_output_dir).absolute() if durable_output_dir is not None else root
    result = {"status": "failed", "outputs": [], "groups": [], "issues": [], "managed_by": OWNER}
    staging, published = None, []
    reports_owned = False
    try:
        if root.is_symlink() or (root / "datasets").is_symlink():
            raise PlanError("output directory/datasets must not be symlinks")
        if root.resolve() == Path(stata_dir).resolve() or root.resolve().is_relative_to(Path(stata_dir).resolve()):
            raise PlanError("assembly output must be outside raw Data/Stata")
        root.mkdir(parents=True, exist_ok=True)
        manifest = root / "assembly-manifest.json"
        if manifest.exists() and not manifest.is_symlink():
            reports_owned = json.loads(manifest.read_text(encoding="utf-8")).get("managed_by") == OWNER
        elif not manifest.is_symlink():
            reports_owned = not any((root / n).exists() or (root / n).is_symlink()
                                    for n in ("assembly-plan.json", "assembly-plan.md"))
        _invalidate(root)
        result, tables = _measure(plan, Path(stata_dir), expected_source_fingerprints=expected_source_fingerprints)
        result["managed_by"] = OWNER
        if result["status"] == "ready":
            datasets = root / "datasets"
            datasets.mkdir(exist_ok=True)
            staging = Path(tempfile.mkdtemp(prefix=".assembly-staging-", dir=root))
            for index, output in enumerate(result["outputs"], 1):
                name = f"{index:03d}_" + re.sub(r"[^A-Za-z0-9_-]", "_", Path(output["id"]).stem)[:60] + ".dta"
                if (datasets / name).exists():
                    raise PlanError(f"refusing to overwrite an unowned dataset: {name}")
                staged = staging / name
                _write_dataset(tables[output["id"]], staged)
                output["file"] = f"datasets/{name}"
                output["sha256"] = _fingerprint(staged)["sha256"]
            paths = _inventory(Path(stata_dir))
            if set(paths) != set(result["source_fingerprints"]) or any(
                    _fingerprint(paths[n]) != fp for n, fp in result["source_fingerprints"].items()):
                raise PlanError("raw sources changed before publication; no assembled outputs were published")
            for output in result["outputs"]:
                target = root / output["file"]
                os.replace(staging / target.name, target)
                published.append(target)
                output["path"] = str(target)
                output["durable_path"] = str(durable_root / output["file"])
            result["datasets_dir"] = str(datasets)
            result["durable_datasets_dir"] = str(durable_root / "datasets")
            result["status"] = "assembled"
        _atomic_json(root / "assembly-plan.json", plan)
        _write_report(root, result)
        persisted = json.loads(json.dumps(result))
        if persisted.get("datasets_dir"):
            persisted["datasets_dir"] = persisted["durable_datasets_dir"]
        for output in persisted["outputs"]:
            if output.get("durable_path"):
                output["path"] = output["durable_path"]
        _atomic_json(root / "assembly-manifest.json", persisted)
    except Exception as exc:
        for path in published:
            path.unlink(missing_ok=True)
        result["status"] = "failed"
        result.pop("datasets_dir", None)
        result.pop("durable_datasets_dir", None)
        for output in result.get("outputs", []):
            for key in ("path", "durable_path", "file", "sha256"):
                output.pop(key, None)
        result.setdefault("issues", []).append({"severity": "blocking", "message": str(exc) if isinstance(exc, PlanError) else f"{type(exc).__name__}: local assembly operation failed; respondent values are not included in this report"})
        if reports_owned:
            try:
                if not (root / "assembly-plan.json").is_symlink():
                    (root / "assembly-plan.json").unlink(missing_ok=True)
                _write_report(root, result)
            except (OSError, ValueError):
                pass
        # A failure must never leave an earlier successful completion marker.
        manifest = root / "assembly-manifest.json"
        if reports_owned and root.is_dir() and not root.is_symlink() and not manifest.is_symlink():
            try:
                if not manifest.exists() or json.loads(manifest.read_text()).get("managed_by") == OWNER:
                    _atomic_json(manifest, result)
            except (OSError, ValueError):
                pass
    finally:
        if staging is not None:
            shutil.rmtree(staging)
    return result
