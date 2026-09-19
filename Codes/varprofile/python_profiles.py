"""Read Stata datasets in Python and profile each variable, losslessly.

Names, labels and category values retain their source text. Numeric category
codes use round-trip-safe text and an explicit value kind. Statistical
classification retains the historical profiler rules; display formatting never
serves as category identity. Nothing here changes a raw dataset or writes a
file.

These rows were the two sheets of the harmonizer workbook, which prep built
until 2026-09-18. The workbook step is gone. The agent's variable_profile tool
(survey_tools.py) returns the same rows on demand, and the classification and
the key tools read datasets through read_dta and storage_type.
"""
from __future__ import annotations

import importlib.util
import math
import re
import sys
from pathlib import Path
from typing import Any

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

# Historical statistical fixtures still pin classification and counts
# (tests/fixtures/golden and test_variable_profile.py).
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
        string_labels = {str(k).strip(): str(v) for k, v in raw_map.items()}
        for v, n in counts.items():
            raw = v
            lab = string_labels.get(str(v).strip(), "")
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
