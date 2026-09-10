"""The Python twin of the Stata variable profiler.

Scope. This module reproduces ONLY what Stata itself computes: the two
combined CSVs from steps 01 and 02 of the profiler do-suite. Everything
after the CSVs (the candidate mapping, the workbook, its sheet order,
its column order, and the pandas dtype inference) comes from the SAME
shipped scripts that Stata shells, ``build_candidate_mapping.py`` and
``build_harmonizer_workbook.py``, run verbatim on the twin CSVs. So the
workbook downstream of the CSVs is identical by construction, and a
mismatch between the engines localizes to the CSV layer.

The Stata reference is the do-suite under
``Codes/Summarized Data/gld_var_profile/do/programs``:

    profile_variables_program.do        the per-variable profile rows
    01_run_variable_profile.do          the combined profile CSV
    categorical_value_breakdown_program.do  the per-value category rows
    02_run_categorical_breakdown.do     the combined categorical CSV
    03_build_harmonizer_workbook.do     the two Python script calls

Every rule here cites the line it mirrors. When Stata's behavior cannot
be reproduced exactly, the case is listed in KNOWN_DIVERGENCES and the
code points at the entry. The equivalence tests compare the two engines
cell by cell and never round or normalize to pass.

This engine never writes to the raw datasets. It reads them with
pyreadstat and writes only under the staged project root.
"""
from __future__ import annotations

import csv
import math
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# declared divergences from the Stata engine
# ---------------------------------------------------------------------------

# Each entry names one way a twin cell can differ from a Stata cell.
# The equivalence harness fails loudly on any cell mismatch and prints
# the entry a divergence belongs to. Nothing here is silently tolerated.
KNOWN_DIVERGENCES = [
    {
        "name": "mean_accumulation_order",
        "detail": (
            "The twin sums left to right in doubles over observation "
            "order. Stata does not document the accumulation order of "
            "summarize, so a last-ulp difference in the mean text is "
            "possible on data the fixtures do not pin."
        ),
    },
    {
        "name": "g_format_exotic_shapes",
        "detail": (
            "string(v, \"%24.0g\") is implemented for the shapes the "
            "fixtures pin: integers within double precision and simple "
            "fractions, with the leading zero dropped (.5, -.5). "
            "E-notation shapes and values elided by the 24-character "
            "width cap are not pinned."
        ),
    },
    {
        "name": "byte_truncation_at_character_boundary",
        "detail": (
            "Stata postfile widths truncate by BYTES and can cut a "
            "multibyte character in half, which makes the whole CSV "
            "invalid UTF-8 and flips the readers to latin-1. The twin "
            "truncates by bytes but backs off to the last complete "
            "character, so the file stays valid UTF-8."
        ),
    },
    {
        "name": "strl_not_supported",
        "detail": (
            "A strL variable has no str<width> storage type to report. "
            "The twin refuses the file with a clear error instead of "
            "guessing."
        ),
    },
    {
        "name": "legacy_encoding_files",
        "detail": (
            "A pre-Unicode .dta that Stata would translate on use is "
            "read with the declared encoding first and WINDOWS-1252 on "
            "UnicodeDecodeError, the repo convention. The re-encoded "
            "text can differ from what a Unicode Stata exports."
        ),
    },
]


# ---------------------------------------------------------------------------
# Stata text rendering
# ---------------------------------------------------------------------------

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


def g24_0(value: float) -> str:
    """A double the way ``string(v, "%24.0g")`` writes it.

    Stata %g drops the leading zero (.5, -.5) and switches to
    e-notation for values too long for the width. Only the dropped
    leading zero and plain shapes are pinned by fixtures; see
    KNOWN_DIVERGENCES["g_format_exotic_shapes"].
    """
    return _drop_leading_zero(f"{value:.16g}")[:24]


def stata_truncate(text: str, width: int) -> str:
    """Cut a string to a postfile width, counted in BYTES of UTF-8.

    Stata cuts at exactly the byte width, even inside a multibyte
    character. The twin backs off to the last complete character so the
    CSV stays valid UTF-8; see
    KNOWN_DIVERGENCES["byte_truncation_at_character_boundary"].
    """
    data = text.encode("utf-8")
    if len(data) <= width:
        return text
    return data[:width].decode("utf-8", errors="ignore")


def flatten(text: str) -> str:
    """Replace LF, CR and TAB with one space each.

    Mirrors the driver loops in 01_run_variable_profile.do:83-98 and
    02_run_categorical_breakdown.do. CRLF becomes two spaces.
    """
    return text.replace("\n", " ").replace("\r", " ").replace("\t", " ")


# ---------------------------------------------------------------------------
# reading a dataset the way the repo reads datasets
# ---------------------------------------------------------------------------

# The encoding tried when a file's own declaration turns out to be wrong.
# Same convention as completeness._read_with_fallback: never errors=
# "replace", because a silently damaged label is worse than a loud stop.
FALLBACK_ENCODING = "WINDOWS-1252"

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
        return pyreadstat.read_dta(str(path))
    except UnicodeDecodeError:
        return pyreadstat.read_dta(str(path), encoding=FALLBACK_ENCODING)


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
            raise ValueError(
                f"{name} looks like a strL variable; the Python engine "
                "does not profile strL (see KNOWN_DIVERGENCES)")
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
            values.append(str(v))
    return values


def _numeric_values(series):
    """Nonmissing values of a numeric variable, in observation order."""
    import numpy as np
    arr = series.to_numpy(dtype=np.float64, na_value=np.nan)
    return arr[~np.isnan(arr)]


def profile_dataset(path: Path, dataset_name: str) -> list[dict]:
    """One profile row per variable, mirroring profile_variables _all."""
    frame, meta = read_dta(path)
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
            "source_dataset": stata_truncate(dataset_name, 64),
            "variable": stata_truncate(name, 64),
            "storage_type": stata_truncate(storage_type(meta, name), 16),
            "variable_label": stata_truncate(labels.get(name) or "", 244),
            "display_format": stata_truncate(formats.get(name) or "", 24),
            "value_label_name": stata_truncate(label_names.get(name) or "",
                                               32),
            "total_obs": total_obs,
            "nonmissing": nonmissing,
            "missing": missing,
            "distinct_nonmissing": distinct,
            "mean": mean,
            "min": min_,
            "max": max_,
            "rule_based_type": stata_truncate(rule, 24),
            "classification_reason": stata_truncate(reason, 80),
            "review_flag": stata_truncate(review_flag, 32),
        })
    return rows


def write_profile_csv(rows: list[dict], out_csv: Path) -> None:
    """The combined profile CSV, sorted and flattened like the driver.

    Stata sorts by (source_dataset, variable) in byte order. UTF-8 byte
    order equals codepoint order, so a plain str sort matches.
    """
    rows = sorted(rows, key=lambda r: (r["source_dataset"], r["variable"]))
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with open(out_csv, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(PROFILE_COLUMNS)
        for row in rows:
            record = []
            for col in PROFILE_COLUMNS:
                value = row[col]
                if col in PROFILE_STRING_COLUMNS:
                    record.append(flatten(value))
                else:
                    record.append(g16(value))
            writer.writerow(record)


# ---------------------------------------------------------------------------
# step 02: the categorical breakdown
# ---------------------------------------------------------------------------

CATEGORICAL_TYPES = {"binary", "binary_string", "categorical",
                     "categorical_string"}
CATEGORICAL_COLUMNS = ["source_dataset", "variable", "variable_label",
                       "raw_value", "value_label", "n_obs"]


def _clean_category_text(text: str) -> str:
    """The program's own cleaning: control chars to spaces, quote to
    apostrophe. Applied only to raw_value and value_label
    (categorical_value_breakdown_program.do lines 49-66)."""
    return flatten(text).replace('"', "'")


def categorical_rows_for_variable(series, meta: Any, name: str,
                                  dataset_name: str) -> list[dict]:
    """One row per observed nonmissing value, with its count."""
    labels = dict(meta.column_names_to_labels or {})
    variable_label = stata_truncate(labels.get(name) or "", 244)
    rows: list[dict] = []

    if _is_string_series(meta, name):
        values = _string_values(series)
        counts: dict[str, int] = {}
        for v in values:
            counts[v] = counts.get(v, 0) + 1
        for v, n in counts.items():
            raw = _clean_category_text(stata_truncate(v, 80))
            lab = _clean_category_text(stata_truncate(v, 244))
            rows.append({"source_dataset": stata_truncate(dataset_name, 64),
                         "variable": stata_truncate(name, 64),
                         "variable_label": variable_label,
                         "raw_value": raw, "value_label": lab,
                         "n_obs": float(n)})
        return rows

    values = _numeric_values(series)
    counts_num: dict[float, int] = {}
    for v in values:
        v = float(v)
        counts_num[v] = counts_num.get(v, 0) + 1

    label_set_name = (meta.variable_to_label or {}).get(name) or ""
    value_labels = {}
    if label_set_name:
        # decode's rule: a code the attached set does not label decodes
        # to the EMPTY string, which is different from the no-set case
        # below, where value_label repeats the raw code text.
        raw_map = (meta.variable_value_labels or {}).get(name) or {}
        value_labels = {float(k): str(v) for k, v in raw_map.items()}

    for v, n in counts_num.items():
        raw = stata_truncate(g24_0(v), 80)
        if label_set_name:
            lab = stata_truncate(value_labels.get(v, ""), 244)
        else:
            lab = stata_truncate(raw, 244)
        rows.append({"source_dataset": stata_truncate(dataset_name, 64),
                     "variable": stata_truncate(name, 64),
                     "variable_label": variable_label,
                     "raw_value": _clean_category_text(raw),
                     "value_label": _clean_category_text(lab),
                     "n_obs": float(n)})
    return rows


def write_categorical_csv(rows: list[dict], out_csv: Path) -> None:
    """The combined categorical CSV, sorted and flattened like the driver.

    The final sort compares raw_value AS A STRING, so numeric codes
    order 1, 10, 11, 2 (02_run_categorical_breakdown.do lines 64-96).
    """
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
                    record.append(flatten(value))
            writer.writerow(record)


# ---------------------------------------------------------------------------
# the whole build, mirroring run_all.do
# ---------------------------------------------------------------------------

def _run_script(python_exe: str, script: Path, args: list[str],
                log_lines: list[str]) -> str:
    """Run one shipped workbook script the way 03 shells it.

    Returns "" on a clean exit and a reason string otherwise. Output is
    captured into the engine log either way.
    """
    completed = subprocess.run(
        [python_exe, str(script), *args],
        capture_output=True, text=True)
    log_lines.append(f"$ {script.name} {' '.join(args)}")
    if completed.stdout:
        log_lines.append(completed.stdout.rstrip())
    if completed.stderr:
        log_lines.append(completed.stderr.rstrip())
    if completed.returncode != 0:
        return (f"{script.name} exited with {completed.returncode}; "
                "check that pandas and openpyxl are available")
    return ""


def build_from_datasets(project_root: Path, stata_dir: Path, stub: str,
                        workbook: Path, files: list[str],
                        log_path: Path) -> str:
    """Build the two CSVs and the workbook without Stata.

    Returns "" on success and a plain reason on failure. On failure no
    workbook is written, so the caller's exists-and-mtime test reports
    it honestly, the same way it does for a Stata run that stopped.
    """
    project_root = Path(project_root)
    stata_dir = Path(stata_dir)
    workbook = Path(workbook)
    log_lines: list[str] = [f"Python engine build for {stub}"]

    profile_csv = (project_root / "output" / "csv"
                   / f"{stub}_variable_profile_combined.csv")
    categorical_csv = (project_root / "output" / "categorical_csv"
                       / f"{stub}_categorical_breakdown_combined.csv")
    candidate_csv = (project_root / "output" / "candidate_csv"
                     / f"{stub}_gld_candidate_mapping.csv")
    candidate_xlsx = (project_root / "output" / "candidate_xlsx"
                      / f"{stub}_gld_candidate_mapping.xlsx")

    def finish(reason: str) -> str:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if reason:
            log_lines.append(f"FAILED: {reason}")
        else:
            log_lines.append(f"Done. Workbook: {workbook}")
        log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
        return reason

    # Step 01: the variable profile.
    profile_rows: list[dict] = []
    for name in files:
        path = stata_dir / name
        if not path.is_file():
            return finish(f"raw Stata file not found: {path}")
        profile_rows.extend(profile_dataset(path, name))
    if not profile_rows:
        return finish("no raw files were profiled")
    write_profile_csv(profile_rows, profile_csv)
    log_lines.append(f"profile CSV: {profile_csv}")

    # Step 02: the categorical breakdown. Stata stops with error 498
    # and builds NO workbook when no variable is in the categorical
    # family; the twin refuses the same way.
    selected = {(r["source_dataset"], r["variable"])
                for r in profile_rows
                if r["rule_based_type"] in CATEGORICAL_TYPES}
    categorical_rows: list[dict] = []
    for name in files:
        wanted = [v for d, v in selected if d == name]
        if not wanted:
            continue
        frame, meta = read_dta(stata_dir / name)
        for variable in wanted:
            categorical_rows.extend(categorical_rows_for_variable(
                frame[variable], meta, variable, name))
    if not categorical_rows:
        return finish(
            "no variable was classified as binary, binary_string, "
            "categorical, or categorical_string, so there is no "
            "categorical sheet and no workbook (Stata stops with "
            "error 498 here)")
    write_categorical_csv(categorical_rows, categorical_csv)
    log_lines.append(f"categorical CSV: {categorical_csv}")

    # Step 03: the SAME shipped scripts Stata shells, run verbatim, so
    # the workbook is pandas' re-typing of the CSV text in both engines.
    python_exe = sys.executable
    scripts = project_root / "scripts"
    for stale in (candidate_csv, candidate_xlsx):
        if stale.exists():
            stale.unlink()
    reason = _run_script(
        python_exe, scripts / "build_candidate_mapping.py",
        ["--project-root", str(project_root), "--output-stub", stub,
         "--profile-csv", str(profile_csv), "--out-csv", str(candidate_csv),
         "--out-xlsx", str(candidate_xlsx)], log_lines)
    if reason:
        return finish(reason)
    if not candidate_csv.is_file():
        return finish("build_candidate_mapping.py wrote no candidate CSV")

    if workbook.exists():
        workbook.unlink()
    reason = _run_script(
        python_exe, scripts / "build_harmonizer_workbook.py",
        ["--project-root", str(project_root), "--output-stub", stub,
         "--profile-csv", str(profile_csv),
         "--categorical-csv", str(categorical_csv),
         "--candidate-csv", str(candidate_csv),
         "--out-xlsx", str(workbook)], log_lines)
    if reason:
        return finish(reason)
    if not workbook.is_file():
        return finish("build_harmonizer_workbook.py wrote no workbook")
    return finish("")
