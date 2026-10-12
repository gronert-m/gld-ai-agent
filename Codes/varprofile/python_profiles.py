"""Read Stata datasets in Python and publish lossless review profiles.

Names, labels and category values retain their source text. Numeric category
codes use round-trip-safe text and an explicit value kind. Statistical
classification retains the historical profiler rules; display formatting never
serves as category identity. Each build stages its artifacts and publishes a
receipt only with a validated workbook, without changing raw datasets.

The rows are the two sheets of the harmonizer workbook, which
harmonization-prep builds after a person says yes to the variable and
categories profile. The agent's variable_profile tool (survey_tools.py)
returns the same rows on demand, and the classification and the key tools
read datasets through read_dta and storage_type.
"""
from __future__ import annotations

import csv
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
import shutil
import uuid
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import category_labels  # noqa: E402
# At import time, for the same reason as in propose_from_documents: the
# prep runner removes this folder from sys.path after its imports.
from long_paths import resolved as _long_path_resolved  # noqa: E402

# ---------------------------------------------------------------------------
# intentional differences from the historical Stata profiles
# ---------------------------------------------------------------------------

# Historical statistical fixtures still pin classification and counts.
# Identity correctness is covered by lossless source-to-workbook tests.
KNOWN_DIVERGENCES = [
    {"name": "lossless_identity", "detail": "Names and category values are never truncated or cleaned."},
    {"name": "typed_codes", "detail": "Category codes use lossless text plus an explicit value_kind."},
    {"name": "mean_accumulation_order", "detail": "Means retain sequential double accumulation."},
    {"name": "legacy_encoding_files", "detail": "Legacy files retry decoding with WINDOWS-1252."},
    {"name": "empty_categories", "detail": "A valid survey may have an empty categorical sheet."},
]


# ---------------------------------------------------------------------------
# Stata text rendering
# ---------------------------------------------------------------------------


def _resolved(path) -> Path:
    """Path.resolve() in one spelling. See long_paths.py for why."""
    return _long_path_resolved(path)


def g16(value: float | None) -> str:
    """A double the way ``export delimited`` writes it.

    Stata writes doubles as C %.16g with Stata's own %g habit of
    dropping the leading zero: 16 significant digits, trailing zeros
    trimmed, no decimal point for integral values, ".5" not "0.5", and
    a missing value becomes an empty field. Verified against real
    exports: 7006/150 -> "46.70666666666666" and 0.5 -> ".5". Python
    repr() gives 17 digits and does NOT match.
    """
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    return _drop_leading_zero(f"{value:.16g}")


def _drop_leading_zero(text: str) -> str:
    if text.startswith("0."):
        return text[1:]
    if text.startswith("-0."):
        return "-" + text[2:]
    return text


# ---------------------------------------------------------------------------
# reading a dataset the way the repo reads datasets
# ---------------------------------------------------------------------------

# The encoding tried when a file's own declaration turns out to be wrong.
# Same convention as completeness._read_with_fallback: never errors=
# "replace", because a silently damaged label is worse than a loud stop.
FALLBACK_ENCODING = "WINDOWS-1252"
BUILD_MARKER_SHEET = "_gld_profile_build"

# pyreadstat's readstat type -> the numeric part of Stata's `: type`.
# Strings are handled separately because they carry a width.
NUMERIC_STORAGE = {
    "int8": "byte",
    "int16": "int",
    "int32": "long",
    "float": "float",
    "double": "double",
}


def read_dta(path: Path):
    """(dataframe, metadata), default missings.

    user_missing stays False on purpose: it turns . and .a-.z into NaN,
    which exactly matches Stata's missing() used everywhere in the
    profiler. user_missing=True would surface .a-.z as values and break
    the counts and the categorical rows.
    """
    import pyreadstat
    try:
        return pyreadstat.read_dta(str(path), disable_datetime_conversion=True)
    except UnicodeDecodeError:
        return pyreadstat.read_dta(str(path), encoding=FALLBACK_ENCODING,
                                  disable_datetime_conversion=True)


def storage_type(meta: Any, name: str) -> str:
    """What ``: type v`` reports: byte/int/long/float/double/str<width>."""
    kind = meta.readstat_variable_types.get(name)
    if kind in NUMERIC_STORAGE:
        return NUMERIC_STORAGE[kind]
    if kind == "string":
        # pyreadstat's storage width is ONE MORE than Stata's str
        # width (it counts a terminator byte). Verified against Stata:
        # a str5 variable reports width 6. A width of 0 or 1 has no
        # str<width> to report and marks a strL.
        width = (meta.variable_storage_width or {}).get(name) or 0
        if width < 2:
            return "strL"
        return f"str{width - 1}"
    raise ValueError(f"{name} has readstat type {kind!r}, which the "
                     "Python engine does not map to a Stata storage type")


# ---------------------------------------------------------------------------
# step 01: the variable profile
# ---------------------------------------------------------------------------

# The two name-hint regexes, copied from profile_variables_program.do
# lines 55-57. Stata regexm is an unanchored search over the lowercased
# name; re.search over the same pattern behaves the same way here.
ID_LIKE = re.compile(
    r"(^|_)(id|uid|pid|hhid|hid|memberno|member|serial|folio|caseid"
    r"|cluster|psu|line|personno|persno|hh_no|hhno)($|_)")
CODE_LIKE = re.compile(
    r"(^|_)(code|cat|clas|class|isco|isic|nace|industry|occup|occupation"
    r"|status|type|sector|region|district|geo|educ|level|quarterno"
    r"|quarterno)($|_)")

PROFILE_COLUMNS = [
    "source_dataset", "variable", "storage_type", "variable_label",
    "display_format", "value_label_name", "total_obs", "nonmissing",
    "missing", "distinct_nonmissing", "mean", "min", "max",
    "rule_based_type", "classification_reason", "review_flag",
]

NAME_COLUMNS = ("original_source_file", "original_variable_name",
                "original_column_ordinal", "name_mapping_status")


def _original_names(path: Path) -> tuple[dict, str, str]:
    """Resolve source names only within this raw folder's Data/Original directory."""
    if not Path(str(path) + ".names.json").is_file():
        return {}, "", ""
    helper_path = Path(__file__).resolve().parents[1] / "datacheck" / "name_lineage.py"
    spec = importlib.util.spec_from_file_location("gld_profile_name_lineage", helper_path)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    try:
        header = helper.read_lineage_header(path)
        source_name = header["source"]["name"]
        if (not isinstance(source_name, str) or not source_name or
                Path(source_name).name != source_name or "/" in source_name or "\\" in source_name):
            return {}, "invalid", ""
        original_root = path.parent.parent / "Original"
        source = original_root / source_name
        if not _resolved(source).is_relative_to(_resolved(original_root)):
            return {}, "invalid", ""
        result = helper.read_verified_lineage(path, source_path=source)
        if result["status"] != "verified":
            return {}, result["status"], ""
        return {row["target_name"]: row for row in result["columns"]}, "verified", source_name
    except (OSError, ValueError, KeyError, TypeError):
        return {}, "invalid", ""


# The columns the 01 driver flattens before export (lines 83-98).
PROFILE_STRING_COLUMNS = (
    "source_dataset", "variable", "storage_type", "variable_label",
    "display_format", "value_label_name", "rule_based_type",
    "classification_reason", "review_flag",
)


def _sequential_sum(values) -> float:
    """Left-to-right accumulation in doubles over observation order.

    np.add.accumulate is a strict cumulative sum, never pairwise, so it
    is the compiled form of the naive loop. The order itself is the
    declared divergence, not the implementation; see
    KNOWN_DIVERGENCES["mean_accumulation_order"].
    """
    import numpy as np
    arr = np.asarray(values, dtype=np.float64)
    if arr.size == 0:
        return float("nan")
    return float(np.add.accumulate(arr)[-1])


def _is_string_series(meta: Any, name: str) -> bool:
    return meta.readstat_variable_types.get(name) == "string"


def _string_values(series):
    """Nonmissing values of a string variable, in observation order.

    Stata's missing() for a string is the empty string. pyreadstat can
    also hand back NaN for an empty cell, so both count as missing.
    """
    values = []
    for v in series:
        if isinstance(v, str):
            if v != "":
                values.append(v)
        elif v is None or (isinstance(v, float) and math.isnan(v)):
            continue
        else:
            raise ValueError(f"unsupported non-text value in string variable: {type(v).__name__}")
    return values


def _numeric_values(series):
    """Nonmissing values of a numeric variable, in observation order."""
    import numpy as np
    arr = series.to_numpy(dtype=np.float64, na_value=np.nan)
    return arr[~np.isnan(arr)]


def profile_dataset(path: Path, dataset_name: str) -> list[dict]:
    """One profile row per variable, using the exact names in the dataset."""
    frame, meta = read_dta(path)
    return _profile_frame(frame, meta, path, dataset_name)


def _profile_frame(frame, meta, path: Path, dataset_name: str) -> list[dict]:
    original_names, mapping_status, original_source = _original_names(path)
    total_obs = float(len(frame))
    rows: list[dict] = []

    labels = dict(meta.column_names_to_labels or {})
    label_names = dict(meta.variable_to_label or {})
    formats = dict(meta.original_variable_types or {})

    for name in list(frame.columns):
        series = frame[name]
        is_string = _is_string_series(meta, name)
        lname = name.lower()
        id_like = bool(ID_LIKE.search(lname))
        code_like = bool(CODE_LIKE.search(lname))

        if is_string:
            values = _string_values(series)
            nonmissing = float(len(values))
        else:
            values = _numeric_values(series)
            nonmissing = float(len(values))
        missing = total_obs - nonmissing

        mean = min_ = max_ = None
        distinct = 0.0
        review_flag = "none"

        if nonmissing == 0:
            rule = "all_missing"
            reason = "No nonmissing observations"
        else:
            distinct = float(len(set(values)))
            if distinct == 1:
                rule = "constant"
                reason = "Exactly one distinct nonmissing value"
            elif is_string:
                if id_like and distinct == nonmissing and missing == 0:
                    rule = "string_id"
                    reason = ("String, fully unique, no missing, and "
                              "ID-like name")
                elif distinct == 2:
                    rule = "binary_string"
                    reason = ("String variable with two distinct "
                              "nonmissing values")
                elif distinct <= 20:
                    rule = "categorical_string"
                    reason = ("String variable with limited number of "
                              "distinct values")
                else:
                    rule = "text_string"
                    reason = "String variable with many distinct values"
                    review_flag = "check_text_string"
            else:
                import numpy as np
                mean = _sequential_sum(values) / nonmissing
                min_ = float(values.min())
                max_ = float(values.max())
                is_integer = bool((values == np.floor(values)).all())
                uniqueness_share = distinct / nonmissing
                has_label_set = bool(label_names.get(name))
                if (is_integer and distinct == nonmissing
                        and missing == 0 and id_like):
                    rule = "numeric_id"
                    reason = ("Numeric integer, fully unique, no missing, "
                              "and ID-like name")
                elif (is_integer and distinct == nonmissing
                        and missing == 0 and uniqueness_share > 0.98):
                    rule = "numeric_id"
                    reason = ("Numeric integer, essentially unique, and "
                              "no missing")
                    review_flag = "check_unique_numeric"
                elif distinct == 2:
                    rule = "binary"
                    reason = ("Numeric variable with two distinct "
                              "nonmissing values")
                elif is_integer and (has_label_set or code_like
                                     or distinct <= 12):
                    rule = "categorical"
                    reason = ("Integer variable with value label, "
                              "code-like name, or limited distinct values")
                else:
                    rule = "continuous"
                    reason = ("Numeric variable not meeting ID, binary, "
                              "or categorical rules")
                    if is_integer and distinct > 12:
                        review_flag = "check_high_cardinality_integer"

        rows.append({
            "source_dataset": dataset_name,
            "variable": name,
            "storage_type": storage_type(meta, name),
            "variable_label": labels.get(name) or "",
            "display_format": formats.get(name) or "",
            "value_label_name": label_names.get(name) or "",
            "total_obs": total_obs,
            "nonmissing": nonmissing,
            "missing": missing,
            "distinct_nonmissing": distinct,
            "mean": mean,
            "min": min_,
            "max": max_,
            "rule_based_type": rule,
            "classification_reason": reason,
            "review_flag": review_flag,
        })
        if mapping_status:
            original = original_names.get(name, {})
            rows[-1].update(original_source_file=original_source,
                            original_variable_name=original.get("source_name", ""),
                            original_column_ordinal=str(original.get("source_ordinal", "")),
                            name_mapping_status=mapping_status)
    return rows


def write_profile_csv(rows: list[dict], out_csv: Path) -> None:
    """Write complete source text with CSV quoting and a stable row order."""
    rows = sorted(rows, key=lambda r: (r["source_dataset"], r["variable"]))
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(out_csv, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        columns = PROFILE_COLUMNS + (list(NAME_COLUMNS) if any("name_mapping_status" in row for row in rows) else [])
        writer.writerow(columns)
        for row in rows:
            record = []
            for col in columns:
                value = row.get(col, "")
                if col in PROFILE_STRING_COLUMNS or col in NAME_COLUMNS:
                    record.append(value)
                else:
                    record.append(g16(value))
            writer.writerow(record)


# ---------------------------------------------------------------------------
# step 02: the categorical breakdown
# ---------------------------------------------------------------------------

CATEGORICAL_TYPES = {"binary", "binary_string", "categorical",
                     "categorical_string"}
CATEGORICAL_COLUMNS = ["source_dataset", "variable", "variable_label",
                       "raw_value", "value_label", "n_obs", "value_kind"]


def categorical_rows_for_variable(series, meta: Any, name: str,
                                  dataset_name: str) -> list[dict]:
    """One row per observed nonmissing value, with its count."""
    labels = dict(meta.column_names_to_labels or {})
    variable_label = labels.get(name) or ""
    rows: list[dict] = []

    if _is_string_series(meta, name):
        values = _string_values(series)
        counts: dict[str, int] = {}
        for v in values:
            counts[v] = counts.get(v, 0) + 1
        # A string category is labelled only when the file carries a real
        # label for it. Copying the value into the label column made every
        # string category read as labelled, which hid the gap.
        raw_map = (meta.variable_value_labels or {}).get(name) or {}
        # String category identities are lossless. Leading or trailing spaces
        # can distinguish survey codes, so neither the metadata key nor the
        # observed value is trimmed while matching.
        string_labels = {str(k): str(v) for k, v in raw_map.items()}
        for v, n in counts.items():
            raw = v
            lab = string_labels.get(str(v), "")
            if category_labels.is_value_as_label(v, lab):
                lab = ""
            rows.append({"source_dataset": dataset_name,
                         "variable": name,
                         "variable_label": variable_label,
                         "raw_value": raw, "value_label": lab,
                         "n_obs": float(n), "value_kind": "string"})
        return rows

    values = _numeric_values(series)
    counts_num: dict[float, int] = {}
    for v in values:
        v = float(v)
        counts_num[v] = counts_num.get(v, 0) + 1

    label_set_name = (meta.variable_to_label or {}).get(name) or ""
    value_labels = {}
    if label_set_name:
        # A missing label stays blank, including when no label set exists.
        raw_map = (meta.variable_value_labels or {}).get(name) or {}
        value_labels = {float(k): str(v) for k, v in raw_map.items()}

    for v, n in counts_num.items():
        raw = repr(v if v else 0.0)
        if label_set_name:
            lab = value_labels.get(v, "")
        else:
            lab = ""
        # A label that gives the code back says nothing. Leave it blank.
        if category_labels.is_value_as_label(v, lab):
            lab = ""
        rows.append({"source_dataset": dataset_name,
                     "variable": name,
                     "variable_label": variable_label,
                     "raw_value": raw,
                     "value_label": lab,
                     "n_obs": float(n), "value_kind": "numeric"})
    return rows


def write_categorical_csv(rows: list[dict], out_csv: Path) -> None:
    """Write typed, lossless values; sorting affects presentation only."""
    rows = sorted(rows, key=lambda r: (r["source_dataset"], r["variable"],
                                       r["raw_value"]))
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(out_csv, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(CATEGORICAL_COLUMNS)
        for row in rows:
            record = []
            for col in CATEGORICAL_COLUMNS:
                value = row[col]
                if col == "n_obs":
                    record.append(g16(value))
                else:
                    record.append(value)
            writer.writerow(record)


# ---------------------------------------------------------------------------
# the whole build, mirroring run_all.do
# ---------------------------------------------------------------------------

def _run_script(python_exe: str, script: Path, args: list[str],
                log_lines: list[str]) -> str:
    """Keep the actual builder error in both the result and the engine log."""
    log_lines.append(f"$ {script.name}")
    try:
        completed = subprocess.run(
            [python_exe, str(script), *args], capture_output=True, text=True,
            timeout=300)
    except subprocess.TimeoutExpired:
        return f"{script.name} exceeded 300 seconds"
    if completed.stdout:
        log_lines.append(completed.stdout.rstrip())
    if completed.stderr:
        log_lines.append(completed.stderr.rstrip())
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "no error output").strip().splitlines()[-1]
        return f"{script.name} exited with {completed.returncode}: {detail}"
    return ""


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _fingerprint(path: Path) -> str | None:
    return file_sha256(path) if path.exists() else None


def _validate_workbook_marker(book: Any, build_id: str) -> None:
    """Require the staged workbook to identify this exact profiler run."""
    try:
        sheet = book[BUILD_MARKER_SHEET]
        rows = list(sheet.iter_rows(
            min_row=1, max_row=4, min_col=1, max_col=2,
            values_only=True,
        ))
        while rows and rows[-1] == (None, None):
            rows.pop()
        valid = (
            sheet.sheet_state == "veryHidden"
            and rows == [
                ("key", "value"),
                ("schema_version", "1"),
                ("build_id", build_id),
            ]
        )
    except (KeyError, TypeError, ValueError):
        valid = False
    if not valid:
        raise ValueError("built workbook has no valid profile build marker")


@contextmanager
def _publication_lock(output: Path):
    """An OS-owned lock is released even when a build process is terminated."""
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".profile.lock").open("a+b") as handle:
        handle.seek(0, os.SEEK_END)
        if not handle.tell():
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def build_from_datasets(project_root: Path, stata_dir: Path, stub: str,
                        workbook: Path, files: list[str], log_path: Path,
                        *, build_id: str | None = None,
                        fresh_workbook: bool = False,
                        public_text: Callable[[str], str] = str) -> str:
    """Stage a complete build, preserving the previous workbook on failure.

    A receipt binds the final workbook and intermediates to this invocation and
    these input bytes. Failed intermediates remain in their own build directory.
    Fresh mode discards prior review content only when the newly built workbook
    is validated and ready to replace the existing file.
    public_text translates temporary aliases only in saved log/error text; all
    dataset, workbook, script and receipt I/O retains the supplied active paths.
    """
    project_root, stata_dir, workbook = map(Path, (project_root, stata_dir, workbook))
    build_id = build_id or uuid.uuid4().hex
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", build_id):
        return "invalid profile build identifier"
    output = project_root / "output"
    stage = output / "builds" / build_id
    mode = "fresh" if fresh_workbook else "preserve_reviews"
    log_lines = [f"Python profile build {build_id} for {stub}",
                 f"Workbook mode: {mode}"]

    def finish(reason: str) -> str:
        log_lines.append(f"FAILED: {reason}" if reason else f"Done. Workbook: {workbook}")
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text(public_text("\n".join(log_lines) + "\n"), encoding="utf-8")
        except OSError as exc:
            # Publication success is independent of writing a second log copy.
            print(public_text(f"Profile log could not be saved: {exc}"), file=sys.stderr)
        return public_text(reason)

    try:
        with _publication_lock(output):
            stage.mkdir(parents=True, exist_ok=False)
            before_workbook = _fingerprint(workbook)
            inputs = []
            sidecar_hashes = {}
            print(f"   Checking {len(files)} input dataset(s).", flush=True)
            for name in files:
                if Path(name).name != name or not (stata_dir / name).is_file():
                    raise ValueError(f"raw Stata file not found or invalid name: {name}")
                inputs.append({"name": name, "sha256": file_sha256(stata_dir / name)})
                sidecar_hashes[name] = _fingerprint(Path(str(stata_dir / name) + ".names.json"))
            if len({entry["name"] for entry in inputs}) != len(inputs):
                raise ValueError("duplicate raw dataset names")

            profile_rows = []
            categorical_rows = []
            for index, name in enumerate(files, 1):
                log_lines.append(f"Profiling {name}")
                print(f"   Profiling {index}/{len(files)}: {name}", flush=True)
                frame, meta = read_dta(stata_dir / name)
                rows = _profile_frame(frame, meta, stata_dir / name, name)
                profile_rows.extend(rows)
                wanted = [r["variable"] for r in rows if r["rule_based_type"] in CATEGORICAL_TYPES]
                if wanted:
                    for variable in wanted:
                        categorical_rows.extend(categorical_rows_for_variable(
                            frame[variable], meta, variable, name))
                del frame
            if not profile_rows:
                raise ValueError("no raw variables were profiled")

            profile_csv = stage / "csv" / f"{stub}_variable_profile_combined.csv"
            categorical_csv = stage / "categorical_csv" / f"{stub}_categorical_breakdown_combined.csv"
            candidate_csv = stage / "candidate_csv" / f"{stub}_gld_candidate_mapping.csv"
            candidate_xlsx = stage / "candidate_xlsx" / f"{stub}_gld_candidate_mapping.xlsx"
            write_profile_csv(profile_rows, profile_csv)
            write_categorical_csv(categorical_rows, categorical_csv)
            scripts = project_root / "scripts"
            print("   Building a fresh workbook from raw profiles; prior reviews are not carried forward."
                  if fresh_workbook else "   Building workbook and preserving review work.",
                  flush=True)
            reason = _run_script(sys.executable, scripts / "build_candidate_mapping.py",
                ["--project-root", str(project_root), "--output-stub", stub,
                 "--profile-csv", str(profile_csv), "--out-csv", str(candidate_csv),
                 "--out-xlsx", str(candidate_xlsx)], log_lines)
            if reason:
                return finish(reason)
            if not candidate_csv.is_file():
                raise ValueError("build_candidate_mapping.py wrote no candidate CSV")

            # A distinct filename keeps historical staged books out of discovery.
            staged_book = stage / "review.xlsx"
            if workbook.exists() and not fresh_workbook:
                shutil.copy2(workbook, staged_book)
            reason = _run_script(sys.executable, scripts / "build_harmonizer_workbook.py",
                ["--project-root", str(project_root), "--output-stub", stub,
                 "--profile-csv", str(profile_csv), "--categorical-csv", str(categorical_csv),
                 "--candidate-csv", str(candidate_csv), "--out-xlsx", str(staged_book),
                 "--build-id", build_id], log_lines)
            if reason:
                return finish(reason)
            if not staged_book.is_file():
                raise ValueError("build_harmonizer_workbook.py wrote no workbook")
            staged_receipt = json.loads(staged_book.with_suffix(".built.json").read_text(encoding="utf-8"))
            if (staged_receipt.get("build_id") != build_id or
                    staged_receipt.get("workbook_sha256") != file_sha256(staged_book)):
                raise ValueError("workbook builder did not confirm this build")
            import openpyxl
            check = openpyxl.load_workbook(staged_book, read_only=True)
            try:
                if not {"raw_variable_profile", "categorical_values"}.issubset(check.sheetnames):
                    raise ValueError("built workbook is missing profile sheets")
                _validate_workbook_marker(check, build_id)
            finally:
                check.close()
            print("   Verifying inputs and workbook before publication.", flush=True)
            for entry in inputs:
                if file_sha256(stata_dir / entry["name"]) != entry["sha256"]:
                    raise ValueError(f"raw dataset changed during profiling: {entry['name']}")
                path = stata_dir / entry["name"]
                if _fingerprint(Path(str(path) + ".names.json")) != sidecar_hashes[entry["name"]]:
                    raise ValueError(f"name mapping changed during profiling: {entry['name']}")
                if any(row["source_dataset"] == entry["name"] and
                       row.get("name_mapping_status") == "verified" for row in profile_rows):
                    if _original_names(path)[1] != "verified":
                        raise ValueError(f"original source changed during profiling: {entry['name']}")
            if _fingerprint(workbook) != before_workbook:
                raise ValueError("the workbook changed during refresh; the newer workbook was kept")

            workbook_sha = file_sha256(staged_book)
            artifacts = {str(path.relative_to(project_root).as_posix()): file_sha256(path)
                         for path in (profile_csv, categorical_csv, candidate_csv, candidate_xlsx)}
            artifacts[workbook.relative_to(project_root).as_posix()] = workbook_sha
            receipt = {"schema_version": 2, "state": "complete", "build_id": build_id,
                       "workbook": workbook.name, "workbook_sha256": workbook_sha,
                       "inputs": inputs, "artifacts": artifacts,
                       "name_mapping_sha256": sidecar_hashes,
                       "fresh_workbook": fresh_workbook, "workbook_mode": mode}
            receipt_path = output / f"{stub}_build.json"
            receipt_temp = stage / "receipt.json"
            receipt_temp.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
            old_receipt = receipt_path.read_bytes() if receipt_path.exists() else None
            receipt_temp.replace(receipt_path)
            try:
                if _fingerprint(workbook) != before_workbook:
                    raise ValueError("the workbook changed during refresh; the newer workbook was kept")
                staged_book.replace(workbook)
            except (OSError, ValueError):
                # Until this last swap, the prior workbook has not been touched.
                if old_receipt is None:
                    receipt_path.unlink(missing_ok=True)
                else:
                    receipt_temp.write_bytes(old_receipt)
                    receipt_temp.replace(receipt_path)
                raise
    except Exception as exc:
        return finish(f"{type(exc).__name__}: {exc}")
    return finish("")
