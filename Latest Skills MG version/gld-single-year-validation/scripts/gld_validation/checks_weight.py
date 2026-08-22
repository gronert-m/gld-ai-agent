"""Survey-weight usability guard.

A survey weight says how many people one record stands for. Every weighted rate in this
skill -- labour-force participation, unemployment, sector shares, wage medians -- divides
one weighted sum by another, so a weight column that is absent, empty, non-positive, or
uniformly 1.0 does not produce a *missing* answer. It produces an *unweighted* answer
that still lands inside the ILO plausibility bands and reads as a clean survey.

Until now every weighted helper in this skill quietly substituted 1.0 for a missing or
absent weight, which manufactured exactly that dataset. This family runs on nothing but
the dataframe -- no country, no year, no external service -- so it cannot be skipped on
the malformed surveys that need it most, and its blocking findings opt in to the
content-block channel in ``validation_rules.json``.

Blocking is deliberately narrower than "the weight looks odd": a single constant NONZERO
weight is a legitimate self-weighting design and is flagged, never blocked.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .results import Issue, issue

WEIGHT_COLUMN = "weight"

#: Findings that MUST stop Step 6. Mirrored by ``survey_weight_usable.finding_ids`` in
#: references/validation_rules.json, which is the rule that carries ``content_block``.
BLOCKING_FINDINGS = (
    "weight_column_absent",
    "weight_all_missing",
    "weight_nonpositive",
    "weight_all_unit_constant",
)

#: Findings that are reported but must NOT stop Step 6.
ADVISORY_FINDINGS = (
    "weight_constant_nonunit",
    "weight_missing_rows_dropped",
)

_BLOCK = "1. Weight"


def usable_weight(df: pd.DataFrame, column: str | None = WEIGHT_COLUMN) -> pd.Series:
    """Return the survey weight as floats, with unusable entries left as NaN.

    This is the ONLY weight accessor in the skill. It never substitutes a value: an
    absent column, a non-numeric entry, and an infinite entry all come back as NaN, and
    those rows are DROPPED from weighted sums by pandas' own NaN-skipping arithmetic. The
    count of dropped rows is reported by ``weight_missing_rows_dropped``.
    """
    if not column or column not in df.columns:
        return pd.Series(np.nan, index=df.index, dtype="float64")
    series = pd.to_numeric(df[column], errors="coerce").astype("float64")
    return series.mask(~np.isfinite(series))


def run_weight_checks(df: pd.DataFrame) -> list[Issue]:
    issues: list[Issue] = []
    n_rows = int(len(df))

    if WEIGHT_COLUMN not in df.columns:
        issues.append(issue(
            _BLOCK, "weight_column_absent", WEIGHT_COLUMN, "error",
            "Survey weight column 'weight' is absent, so every weighted statistic in this "
            "run would be an unweighted count presented as a population estimate.",
            observed="absent", expected="a positive survey weight for every record",
            denominator=n_rows,
        ))
        return issues

    weights = usable_weight(df)
    n_unusable = int(weights.isna().sum())
    valid = weights.dropna()

    if valid.empty:
        issues.append(issue(
            _BLOCK, "weight_all_missing", WEIGHT_COLUMN, "error",
            "Survey weight column 'weight' has no usable numeric value, so no weighted "
            "statistic in this run can be computed from the survey design.",
            observed=f"{n_unusable} of {n_rows} records unusable",
            expected="a positive survey weight for every record",
            denominator=n_rows,
        ))
        return issues

    nonpositive = valid[valid <= 0]
    if not nonpositive.empty:
        issues.append(issue(
            _BLOCK, "weight_nonpositive", WEIGHT_COLUMN, "error",
            "Survey weight has non-positive values. A record cannot represent zero or a "
            "negative number of people, so the weighted totals below are not population "
            "estimates.",
            observed={"count": int(len(nonpositive)), "minimum": float(valid.min())},
            expected="every weight strictly greater than zero",
            denominator=n_rows,
        ))
    else:
        distinct = valid.unique()
        if len(distinct) == 1:
            constant = float(distinct[0])
            if constant == 1.0:
                issues.append(issue(
                    _BLOCK, "weight_all_unit_constant", WEIGHT_COLUMN, "error",
                    "Every survey weight is exactly 1.0. That is the fingerprint of a "
                    "weight that was imputed rather than harmonized: the weighted rates "
                    "in this run are unweighted rates wearing a population label.",
                    observed=1.0,
                    expected="weights that reflect the survey's sampling design",
                    denominator=n_rows,
                ))
            else:
                issues.append(issue(
                    _BLOCK, "weight_constant_nonunit", WEIGHT_COLUMN, "review",
                    f"Every survey weight is the same non-unit value ({constant}). This "
                    "may be legitimate self-weighting; confirm it against the survey "
                    "documentation. It does not block Step 6.",
                    observed=constant,
                    expected="a constant weight only if the design is self-weighting",
                    denominator=n_rows,
                ))

    if n_unusable > 0:
        issues.append(issue(
            _BLOCK, "weight_missing_rows_dropped", WEIGHT_COLUMN, "review",
            f"{n_unusable} of {n_rows} records have no usable survey weight. Those rows "
            "are DROPPED from every weighted sum in this run; no value is substituted "
            "for them, so weighted totals under-count by their true population.",
            observed=n_unusable,
            expected="a usable weight for every record",
            denominator=n_rows,
        ))

    return issues
