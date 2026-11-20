from __future__ import annotations

from typing import Any

import pandas as pd

from .results import Issue, issue
from .schema import schema_variables


def _is_numeric(series: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(series)


def _is_string_like(series: pd.Series) -> bool:
    return pd.api.types.is_string_dtype(series) or pd.api.types.is_object_dtype(series)


def _non_missing(series: pd.Series, expected_type: str | None) -> pd.Series:
    observed = series.dropna()
    if expected_type == "string":
        observed = observed[observed.astype(str) != ""]
    return observed


def _outside_range(values: pd.Series, bounds: list[Any], extras: list[Any] | None = None) -> pd.Series:
    low, high = bounds
    inside = values.between(low, high, inclusive="both")
    if extras:
        inside = inside | values.isin(extras)
    return values[~inside]


def run_format_checks(df: pd.DataFrame, schema: dict[str, Any]) -> list[Issue]:
    issues: list[Issue] = []
    variables = schema_variables(schema)
    schema_names = set(variables)
    actual_names = set(df.columns)

    canonical = [name for name in schema.get("variable_order", []) if name in actual_names]
    actual_canonical = [name for name in df.columns if name in schema_names]
    if actual_canonical != canonical:
        issues.append(issue(
            "1. Overall",
            "canonical_variable_order",
            " ".join(actual_canonical),
            "error",
            "Present GLD variables do not follow canonical relative order",
            observed=actual_canonical,
            expected=canonical,
        ))

    for name in sorted(actual_names - schema_names):
        issues.append(issue(
            "1. Overall",
            "variable_not_in_schema",
            name,
            "warning",
            "Variable in harmonized data is not in schema",
            observed="present",
            expected="absent",
        ))

    for name, spec in variables.items():
        if name not in df.columns:
            continue
        series = df[name]
        expected_type = spec.get("type")
        observed = _non_missing(series, expected_type)

        if len(observed) == 0:
            issues.append(issue(
                "1. Overall",
                "all_values_missing",
                name,
                "review",
                "All values are missing",
                observed=int(series.shape[0]),
                expected="some non-missing values when applicable",
                denominator=int(series.shape[0]),
            ))

        if expected_type == "numeric" and not _is_numeric(series):
            issues.append(issue(
                "1. Overall",
                "expected_numeric",
                name,
                "error",
                "Variable is expected to be numeric",
                observed=str(series.dtype),
                expected="numeric",
            ))
            continue
        if expected_type == "string" and not _is_string_like(series):
            issues.append(issue(
                "1. Overall",
                "expected_string",
                name,
                "error",
                "Variable is expected to be string-like",
                observed=str(series.dtype),
                expected="string",
            ))
            continue

        allowed_values = spec.get("allowed_values")
        if allowed_values is not None:
            outside = observed[~observed.isin(allowed_values)]
            if len(outside) > 0:
                issues.append(issue(
                    "1. Overall",
                    "outside_allowed_values",
                    name,
                    "error",
                    "Variable has values outside allowed set",
                    observed=int(len(outside)),
                    expected=allowed_values,
                    denominator=int(len(observed)),
                ))

        if spec.get("pattern") and expected_type == "string":
            pattern = spec["pattern"]
            outside = observed[~observed.astype(str).str.match(pattern, na=False)]
            if len(outside) > 0:
                issues.append(issue(
                    "2. Survey & ID",
                    "string_pattern_mismatch",
                    name,
                    "error",
                    "String variable has values outside expected pattern",
                    observed=int(len(outside)),
                    expected=pattern,
                    denominator=int(len(observed)),
                ))

        if spec.get("storage_width") and expected_type == "string":
            width = int(spec["storage_width"])
            bad = observed[observed.astype(str).str.len() != width]
            if len(bad) > 0:
                issues.append(issue(
                    "2. Survey & ID",
                    "string_width_mismatch",
                    name,
                    "error",
                    "String variable values do not have expected width",
                    observed=int(len(bad)),
                    expected=width,
                    denominator=int(len(observed)),
                ))

        if spec.get("allowed_string_lengths") and expected_type == "string":
            lengths = spec["allowed_string_lengths"]
            bad = observed[~observed.astype(str).str.len().isin(lengths)]
            if len(bad) > 0:
                issues.append(issue(
                    "8. Labour",
                    "string_length_not_allowed",
                    name,
                    "error",
                    "String variable values have disallowed lengths",
                    observed=int(len(bad)),
                    expected=lengths,
                    denominator=int(len(observed)),
                ))

        if spec.get("invariant"):
            n_unique = observed.nunique(dropna=True)
            if n_unique > 1:
                issues.append(issue(
                    "1. Overall",
                    "invariant_varies",
                    name,
                    "error",
                    "Invariant variable takes more than one value",
                    observed=int(n_unique),
                    expected=1,
                    denominator=int(len(observed)),
                ))

        if "range" in spec and _is_numeric(series):
            bad = _outside_range(series.dropna(), spec["range"], spec.get("range_extra"))
            if len(bad) > 0:
                issues.append(issue(
                    "1. Overall",
                    "outside_range",
                    name,
                    "error",
                    "Variable has values outside allowed range",
                    observed=int(len(bad)),
                    expected={"range": spec["range"], "range_extra": spec.get("range_extra", [])},
                    denominator=int(series.dropna().shape[0]),
                ))

        if "allowed_range" in spec and _is_numeric(series):
            bad = _outside_range(series.dropna(), spec["allowed_range"])
            if len(bad) > 0:
                issues.append(issue(
                    "1. Overall",
                    "outside_allowed_range",
                    name,
                    "error",
                    "Variable has values outside allowed range",
                    observed=int(len(bad)),
                    expected=spec["allowed_range"],
                    denominator=int(series.dropna().shape[0]),
                ))

        if "expected_range" in spec and _is_numeric(series):
            bad = _outside_range(series.dropna(), spec["expected_range"])
            if len(bad) > 0:
                issues.append(issue(
                    "1. Overall",
                    "outside_expected_range",
                    name,
                    "review",
                    "Variable has values outside expected range but inside the broader allowed range may be acceptable",
                    observed=int(len(bad)),
                    expected=spec["expected_range"],
                    denominator=int(series.dropna().shape[0]),
                ))

        if "min" in spec and _is_numeric(series):
            bad = series.dropna() < spec["min"]
            if bad.any():
                issues.append(issue(
                    "1. Overall",
                    "below_minimum",
                    name,
                    "error",
                    "Variable has values below minimum",
                    observed=int(bad.sum()),
                    expected=spec["min"],
                    denominator=int(series.dropna().shape[0]),
                ))

        if "max" in spec and _is_numeric(series):
            bad = series.dropna() > spec["max"]
            if bad.any():
                issues.append(issue(
                    "1. Overall",
                    "above_maximum",
                    name,
                    "error",
                    "Variable has values above maximum",
                    observed=int(bad.sum()),
                    expected=spec["max"],
                    denominator=int(series.dropna().shape[0]),
                ))

    return issues

