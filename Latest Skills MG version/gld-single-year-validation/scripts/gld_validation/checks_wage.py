from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .results import Issue, issue
from .weights import MISSING, PARTIAL, missing_text, partial_text, weight_series, weight_state

WAGE_MISSING = missing_text("The checks of the weighted median wages did not run.")


def _resolve_wage_columns(df: pd.DataFrame) -> tuple[str, str, str] | None:
    """Return (wage, unitwage, whours) preferring 7-day variables, then yearly fallback."""
    base = ("wage_no_compen", "unitwage", "whours")
    year = ("wage_no_compen_year", "unitwage_year", "whours_year")
    if all(c in df.columns for c in base):
        return base
    if all(c in df.columns for c in year):
        return year
    return None


def _weight_series(df: pd.DataFrame) -> pd.Series:
    """The weight of each row, with no value for a blank weight. The
    weighted medians use the rows with a weight only. A weight of 1.0 never
    takes the place of a missing weight (2026-11-04)."""
    return weight_series(df)


def _hourly_wage(df: pd.DataFrame, wage_col: str, unit_col: str, hour_col: str) -> pd.Series:
    """Replicate Stata's unit conversion to weekly wage and then hourly wage."""
    wage = pd.to_numeric(df[wage_col], errors="coerce")
    unit = pd.to_numeric(df[unit_col], errors="coerce")
    hrs = pd.to_numeric(df[hour_col], errors="coerce")

    week = pd.Series(np.nan, index=df.index, dtype="float64")
    week = week.mask(unit == 1, wage * 7.0)        # daily
    week = week.mask(unit == 2, wage)              # weekly
    week = week.mask(unit == 3, wage / 2.0)        # every 2 weeks
    week = week.mask(unit == 4, wage / 8.67)       # bi-monthly
    week = week.mask(unit == 5, wage / 4.33)       # monthly
    week = week.mask(unit == 6, wage / 13.0)       # trimester
    week = week.mask(unit == 7, wage / 26.0)       # biannual
    week = week.mask(unit == 8, wage / 52.0)       # annual

    hwage = week / hrs
    hwage = hwage.mask(unit == 9, wage)            # already hourly
    return hwage


def _winsor_trim(series: pd.Series, low_q: float = 0.01, high_q: float = 0.99) -> pd.Series:
    s = series.dropna()
    if s.empty:
        return series * np.nan
    lo = float(s.quantile(low_q))
    hi = float(s.quantile(high_q))
    out = series.copy()
    out[(out < lo) | (out > hi)] = np.nan
    return out


def _weighted_median(values: pd.Series, weights: pd.Series) -> float | None:
    v = pd.to_numeric(values, errors="coerce")
    w = pd.to_numeric(weights, errors="coerce")
    m = v.notna() & w.notna() & (w > 0)
    if not m.any():
        return None
    a = pd.DataFrame({"v": v[m], "w": w[m]}).sort_values("v")
    c = a["w"].cumsum()
    cutoff = 0.5 * float(a["w"].sum())
    return float(a.loc[c >= cutoff, "v"].iloc[0])


def _group_weighted_statistics(
    df: pd.DataFrame, group_col: str, value_col: str, weight_col: str,
) -> tuple[pd.Series, dict[Any, int]]:
    """Return weighted medians and the analytic sample size used for each median."""
    med: dict[Any, float] = {}
    sample_sizes: dict[Any, int] = {}
    for g, sub in df.groupby(group_col):
        values = pd.to_numeric(sub[value_col], errors="coerce")
        weights = pd.to_numeric(sub[weight_col], errors="coerce")
        valid = values.notna() & weights.notna() & (weights > 0)
        m = _weighted_median(values, weights)
        if m is not None:
            med[g] = m
            sample_sizes[g] = int(valid.sum())
    if not med:
        return pd.Series(dtype="float64"), {}
    medians = pd.Series(med).sort_index()
    return medians, {group: sample_sizes[group] for group in medians.index}

def _flag_non_increasing(medians: pd.Series) -> tuple[int, list[dict[str, float]]]:
    violations: list[dict[str, float]] = []
    prev = None
    prev_idx = None
    for idx, val in medians.items():
        if prev is not None and val < prev:
            violations.append({"from": float(prev_idx), "to": float(idx), "delta": float(val - prev)})
        prev = val
        prev_idx = idx
    return len(violations), violations


def run_wage_checks(df: pd.DataFrame) -> list[Issue]:
    issues: list[Issue] = []

    cols = _resolve_wage_columns(df)
    if cols is None:
        return issues

    wage_col, unit_col, hour_col = cols
    required = [wage_col, unit_col, hour_col, "empstat"]
    if not all(c in df.columns for c in required):
        return issues

    # The weight of the medians (2026-11-04). With no weight, no median is
    # computed, and one review issue says so. With a weight that is blank in
    # some rows, the medians use the rows with a weight, and one review issue
    # gives the count of the rows with a blank weight. That issue comes last
    # (check round 1, 2026-11-04), so the checks CSV still shows the first
    # plausibility finding of the family.
    state, blank = weight_state(df)
    weight_note: list[Issue] = []
    if state == MISSING:
        issues.append(issue(
            "5. Wage", "wage_weight_missing", "weight", "review", WAGE_MISSING,
            observed=None, expected="a weight in at least one row",
            denominator=int(len(df)),
        ))
        return issues
    if state == PARTIAL:
        weight_note.append(issue(
            "5. Wage", "wage_weight_partly_blank", "weight", "review",
            partial_text(blank), observed=blank, expected=0, denominator=int(len(df)),
        ))

    work = df.copy()
    work["_w"] = _weight_series(work)
    work["_hwage"] = _hourly_wage(work, wage_col, unit_col, hour_col)
    work["_hwage"] = _winsor_trim(work["_hwage"], 0.01, 0.99)

    # Paid employees only (as in Stata)
    work = work[work["empstat"] == 1].copy()
    if work.empty:
        return issues + weight_note

    # 1) Wage x education (educat4 should be increasing)
    if "educat4" in work.columns:
        s = work[work["educat4"].notna()].copy()
        med, sample_sizes = _group_weighted_statistics(s, "educat4", "_hwage", "_w")
        if len(med) >= 2:
            n_bad, detail = _flag_non_increasing(med)
            if n_bad > 0:
                issues.append(issue(
                    "5. Wage",
                    "wage_educat4_non_monotonic",
                    "wage_no_compen unitwage whours educat4",
                    "review",
                    "Median hourly wage should increase with educat4",
                    observed=n_bad,
                    expected={"rule": "strictly increasing", "medians": med.to_dict(), "sample_sizes": sample_sizes, "violations": detail},
                    denominator=max(len(med) - 1, 1),
                ))

    # 2) Wage x occupation skill (occup_skill should be increasing)
    if "occup_skill" in work.columns:
        s = work[work["occup_skill"].notna()].copy()
        med, sample_sizes = _group_weighted_statistics(s, "occup_skill", "_hwage", "_w")
        if len(med) >= 2:
            n_bad, detail = _flag_non_increasing(med)
            if n_bad > 0:
                issues.append(issue(
                    "5. Wage",
                    "wage_occup_skill_non_monotonic",
                    "wage_no_compen unitwage whours occup_skill",
                    "review",
                    "Median hourly wage should increase with occup_skill",
                    observed=n_bad,
                    expected={"rule": "strictly increasing", "medians": med.to_dict(), "sample_sizes": sample_sizes, "violations": detail},
                    denominator=max(len(med) - 1, 1),
                ))

    # 3) Wage x industry (industrycat4: treat 4 as 3, then increasing over 1-3)
    if "industrycat4" in work.columns:
        s = work[work["industrycat4"].notna()].copy()
        s["_ind4"] = s["industrycat4"].replace({4: 3})
        med, sample_sizes = _group_weighted_statistics(s, "_ind4", "_hwage", "_w")
        med = med[med.index.isin([1, 2, 3])]
        if len(med) >= 2:
            n_bad, detail = _flag_non_increasing(med)
            if n_bad > 0:
                issues.append(issue(
                    "5. Wage",
                    "wage_industrycat4_non_monotonic",
                    "wage_no_compen unitwage whours industrycat4",
                    "review",
                    "Median hourly wage should increase across industrycat4 (with 4 treated as 3)",
                    observed=n_bad,
                    expected={"rule": "strictly increasing", "medians": med.to_dict(), "sample_sizes": sample_sizes, "violations": detail},
                    denominator=max(len(med) - 1, 1),
                ))

    # 4) Wage x age profile (rise until adults, fall for retirees; senior relation agnostic)
    if "age" in work.columns:
        s = work[work["age"].notna()].copy()
        s["_age2"] = pd.cut(
            pd.to_numeric(s["age"], errors="coerce"),
            bins=[-1, 14, 24, 54, 70, 120],
            labels=[1, 2, 3, 4, 5],
        ).astype("Int64")
        s = s[s["_age2"].notna()]
        med, sample_sizes = _group_weighted_statistics(s, "_age2", "_hwage", "_w")
        checks: list[dict[str, Any]] = []

        def _m(i: int) -> float | None:
            if i in med.index:
                return float(med.loc[i])
            return None

        m1, m2, m3, m4, m5 = _m(1), _m(2), _m(3), _m(4), _m(5)
        if m1 is not None and m2 is not None:
            checks.append({"rule": "1_to_2_up", "ok": m2 > m1, "delta": m2 - m1})
        if m2 is not None and m3 is not None:
            checks.append({"rule": "2_to_3_up", "ok": m3 > m2, "delta": m3 - m2})
        # age2==4 is intentionally not constrained relative to age2==3
        if m4 is not None and m5 is not None:
            checks.append({"rule": "4_to_5_down", "ok": m5 < m4, "delta": m5 - m4})

        failed = [c for c in checks if not c["ok"]]
        if failed:
            issues.append(issue(
                "5. Wage",
                "wage_age_profile_unexpected",
                "wage_no_compen unitwage whours age",
                "review",
                "Median hourly wage age profile is inconsistent with expectation (up to adults, down for retirees)",
                observed=len(failed),
                expected={"rules": checks, "medians": med.to_dict(), "sample_sizes": sample_sizes, "group_labels": {1: "0-14", 2: "15-24", 3: "25-54", 4: "55-70", 5: "71-120"}},
                denominator=len(checks),
            ))

    return issues + weight_note

