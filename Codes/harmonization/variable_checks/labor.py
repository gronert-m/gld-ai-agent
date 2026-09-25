"""Labor-status, employment, wage, and work-time domain checks."""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from .common import (CheckError, code_key, code_mask, column, domain_faults,
                     flag, map_codes, mismatch_count, numeric,
                     optional_column, outside_universe_populated, present,
                     result, universe_mask)


def _true_mask(frame: pd.DataFrame, spec: dict[str, Any], role: str) -> pd.Series:
    series = column(frame, spec.get("column"), role)
    values = spec.get("values")
    if not isinstance(values, list) or not values:
        raise CheckError(f"{role}.values must be a nonempty list")
    return code_mask(series, values)


def force_state(frame: pd.DataFrame, args: dict[str, Any]) -> dict[str, Any]:
    """Rebuild ordered labor-force states from grounded component masks."""
    output = column(frame, args.get("output"), "output")
    eligible = universe_mask(frame, args.get("universe"))
    age_name = str(args.get("age") or "").strip()
    minimum = args.get("minimum_age")
    if age_name and minimum is not None:
        age_values = numeric(column(frame, age_name, "age"))
        eligible &= age_values.isna() | (age_values >= float(minimum))

    blocks = args.get("employment_blocks") or []
    if not blocks:
        raise CheckError("employment_blocks must contain at least one grounded route")
    employed = pd.Series(False, index=frame.index)
    overlap_rows = pd.Series(False, index=frame.index)
    assigned = pd.Series(0, index=frame.index, dtype=int)
    for number, block in enumerate(blocks, 1):
        route = _true_mask(frame, block, f"employment_blocks[{number}]") & eligible
        assigned += route.astype(int)
        overlap_rows |= employed & route
        employed |= route

    search_spec = args.get("search")
    available_spec = args.get("available")
    search = (_true_mask(frame, search_spec, "search")
              if isinstance(search_spec, dict)
              else pd.Series(False, index=frame.index))
    available = (_true_mask(frame, available_spec, "available")
                 if isinstance(available_spec, dict)
                 else pd.Series(False, index=frame.index))
    future_spec = args.get("future_starter")
    future = (_true_mask(frame, future_spec, "future_starter")
              if isinstance(future_spec, dict)
              else pd.Series(False, index=frame.index))
    can_classify_nonworkers = isinstance(search_spec, dict) and isinstance(available_spec, dict)
    unemployed = eligible & ~employed & available & (search | future)
    expected = pd.Series(np.nan, index=frame.index)
    expected.loc[eligible & employed] = 1
    if can_classify_nonworkers:
        expected.loc[unemployed] = 2
        expected.loc[eligible & ~employed & ~unemployed] = 3

    out_num = numeric(output)
    compare = expected.notna() & out_num.notna()
    disagreements = int((compare & (expected != out_num)).sum())
    missing_expected = int((expected.notna() & out_num.isna()).sum())
    invalid_output = domain_faults(output, [1, 2, 3], eligible)
    outside = outside_universe_populated(output, eligible)
    unsupported_nonworker = 0
    if not can_classify_nonworkers:
        unsupported_nonworker = int((eligible & ~employed
                                     & out_num.isin([2, 3])).sum())
    flags: list[dict[str, str]] = []
    if overlap_rows.any():
        flags.append(flag("employment_overlap", "employment evidence blocks overlap", "error"))
    if disagreements or missing_expected:
        flags.append(flag("ordered_classification", "lstatus disagrees with the declared ordered component logic", "error"))
    if invalid_output or outside:
        flags.append(flag("output_universe", "lstatus has invalid codes or populated out-of-universe rows", "error"))
    if unsupported_nonworker:
        flags.append(flag("annual_nonworkers", "codes 2 or 3 were assigned without both search and availability evidence", "error"))

    official_name = str(args.get("official") or "").strip()
    official_disagreement = 0
    if official_name:
        official = column(frame, official_name, "official")
        mapping = args.get("official_mapping") or []
        rebuilt = map_codes(official, mapping, target="target")
        official_disagreement = mismatch_count(output, rebuilt, eligible)
        if official_disagreement > int(args.get("disagreement_limit", 10)):
            flags.append(flag("official_reconciliation",
                              "the component result exceeds the allowed disagreement count against the official status",
                              "error"))
    return result(
        "Checked ordered labor-force classification and official-status reconciliation.",
        {"rows": len(frame), "eligible": int(eligible.sum()),
         "employed": int((eligible & employed).sum()),
         "unemployed": int(unemployed.sum()),
         "outside_labor_force": int((expected == 3).sum()),
         "employment_overlap_rows": int(overlap_rows.sum()),
         "compared": int(compare.sum()), "disagreements": disagreements,
         "missing_expected": missing_expected,
         "invalid_output": invalid_output, "outside_universe": outside,
         "unsupported_nonworker_status": unsupported_nonworker,
         "official_disagreements": official_disagreement}, flags, review=True)


def employment_arrangement(frame: pd.DataFrame,
                           args: dict[str, Any]) -> dict[str, Any]:
    """Check status-in-employment or enterprise-sector mapping and scope."""
    output = column(frame, args.get("output"), "output")
    source = column(frame, args.get("source"), "source")
    family = str(args.get("family") or "")
    allowed = [1, 2, 3, 4, 5] if family == "empstat" else [1, 2, 3, 4]
    if family not in {"empstat", "ocusec"}:
        raise CheckError("family must be empstat or ocusec")
    eligible = universe_mask(frame, args.get("universe"))
    expected = map_codes(source, args.get("mapping") or [], target="target")
    observed = present(source) & eligible
    unmapped = int((observed & expected.isna()).sum())
    compared = expected.notna() & present(output) & eligible
    disagreements = mismatch_count(output, expected, compared)
    missing_expected = int((expected.notna() & eligible
                            & ~present(output)).sum())
    unexpected_output = int((eligible & expected.isna()
                             & present(output)).sum())
    invalid = domain_faults(output, allowed, eligible)
    outside = outside_universe_populated(output, eligible)
    flags: list[dict[str, str]] = []
    if unmapped:
        flags.append(flag("mapping_coverage", "observed employment categories are absent from the declared map", "error"))
    if disagreements or missing_expected or unexpected_output:
        flags.append(flag("mapping", "the output disagrees with the declared employment map", "error"))
    if invalid or outside:
        flags.append(flag("output_universe", "the output has invalid codes or values outside its employed universe", "error"))
    corrections = args.get("corrections") or []
    correction_rows = 0
    for number, correction in enumerate(corrections, 1):
        mask = _true_mask(frame, correction, f"corrections[{number}]") & eligible
        target = correction.get("target")
        correction_rows += int(mask.sum())
        wrong = int((mask & (numeric(output) != float(target))).sum())
        if wrong:
            flags.append(flag("conditional_correction",
                              "a declared same-job correction is not reflected in the output",
                              "error"))
    return result(
        f"Checked {family} mapping, universe, and declared same-job corrections.",
        {"rows": len(frame), "eligible": int(eligible.sum()),
         "source_populated": int(observed.sum()), "unmapped": unmapped,
         "compared": int(compared.sum()), "disagreements": disagreements,
         "missing_expected": missing_expected,
         "unexpected_output": unexpected_output,
         "invalid_output": invalid, "outside_universe": outside,
         "correction_rows": correction_rows}, flags, review=True)


def _bracket_points(definitions: list[dict[str, Any]],
                    allow_zero_lower: bool) -> tuple[dict[tuple[str, Any], float], int]:
    points: dict[tuple[str, Any], float] = {}
    invalid = 0
    for row in definitions:
        low, high = row.get("lower"), row.get("upper")
        if low is None:
            if not allow_zero_lower or high is None:
                invalid += 1
                continue
            low = 0
        if high is None:
            point = float(low)
        else:
            if float(high) < float(low):
                invalid += 1
                continue
            point = (float(low) + float(high)) / 2
        points[code_key(row.get("code"))] = point
    return points, invalid


def _weighted_mean(values: pd.Series, weights: pd.Series | None) -> float:
    values = numeric(values)
    valid = values.notna()
    if weights is None:
        return float(values[valid].mean())
    weights = numeric(weights)
    valid &= weights.notna() & (weights > 0)
    if not valid.any():
        return math.nan
    return float(np.average(values[valid], weights=weights[valid]))


def wage_ledger(frame: pd.DataFrame, args: dict[str, Any]) -> dict[str, Any]:
    """Audit exact/bracket wage precedence, donors, units, and components."""
    output = column(frame, args.get("output"), "output")
    out = numeric(output)
    eligible = universe_mask(frame, args.get("universe"))
    exact = optional_column(frame, args.get("exact_source"))
    bracket = optional_column(frame, args.get("bracket_source"))
    definitions = args.get("brackets") or []
    points, invalid_brackets = _bracket_points(
        definitions, bool(args.get("allow_zero_lower", False)))
    flags: list[dict[str, str]] = []
    exact_reporters = recipients = imputed = fallback = unresolved = 0
    exact_changed = donor_outside = donor_sparse = 0
    expected = pd.Series(np.nan, index=frame.index, dtype=float)

    if exact is not None:
        exact_num = numeric(exact)
        exact_mask = eligible & exact_num.notna()
        exact_reporters = int(exact_mask.sum())
        expected.loc[exact_mask] = exact_num.loc[exact_mask]
        exact_changed = int((exact_mask & out.notna()
                             & ~np.isclose(out, exact_num, atol=1e-9,
                                            rtol=0, equal_nan=True)).sum())
    else:
        exact_num = pd.Series(np.nan, index=frame.index)
        exact_mask = pd.Series(False, index=frame.index)

    if bracket is not None:
        bracket_point = bracket.map(lambda value: points.get(code_key(value), np.nan))
        bracket_mask = eligible & present(bracket)
        uncovered = int((bracket_mask & bracket_point.isna()).sum())
        recipients_mask = bracket_mask & ~exact_mask
        recipients = int(recipients_mask.sum())
        tiers = args.get("donor_tiers") or []
        minimum = int(args.get("minimum_donors", 0) or 0)
        statistic = str(args.get("donor_statistic") or "mean")
        weight = optional_column(frame, args.get("weight"))
        for index in frame.index[recipients_mask]:
            chosen = math.nan
            for tier in tiers:
                bracket_identity = code_key(bracket.loc[index])
                donors = exact_mask & bracket.map(
                    lambda value: code_key(value) == bracket_identity)
                for name in tier:
                    series = column(frame, name, "donor tier")
                    identity = code_key(series.loc[index])
                    donors &= series.map(
                        lambda value: code_key(value) == identity)
                if int(donors.sum()) < minimum:
                    continue
                if statistic == "median":
                    chosen = float(exact_num[donors].median())
                elif statistic == "mean":
                    chosen = _weighted_mean(exact_num[donors], weight[donors] if weight is not None else None)
                else:
                    raise CheckError("donor_statistic must be mean or median")
                if math.isfinite(chosen):
                    imputed += 1
                    break
            if not math.isfinite(chosen):
                chosen = float(bracket_point.loc[index]) if pd.notna(bracket_point.loc[index]) else math.nan
                if math.isfinite(chosen):
                    fallback += 1
                else:
                    unresolved += 1
            expected.loc[index] = chosen
            definition = next((row for row in definitions
                               if code_key(row.get("code")) == code_key(bracket.loc[index])), None)
            if definition and math.isfinite(chosen):
                low, high = definition.get("lower"), definition.get("upper")
                if (low is not None and chosen < float(low)) or (high is not None and chosen > float(high)):
                    donor_outside += 1
        donor_sparse = max(0, recipients - imputed)
        if uncovered:
            flags.append(flag("bracket_coverage", "observed wage brackets lack valid declared bounds", "error"))
    components = args.get("components") or []
    if components and exact is None and bracket is None:
        total = pd.Series(0.0, index=frame.index)
        any_component = pd.Series(False, index=frame.index)
        for item in components:
            values = numeric(column(frame, item.get("column"), "component"))
            factor = float(item.get("factor", 1))
            total += values.fillna(0) * factor
            any_component |= values.notna()
        expected.loc[eligible & any_component] = total.loc[eligible & any_component]
    elif exact is None and bracket is None:
        raise CheckError("wage check needs exact_source, bracket_source, or components")

    compared = eligible & expected.notna() & out.notna()
    disagreements = int((compared & ~np.isclose(
        expected, out, atol=float(args.get("tolerance", 1e-6)),
        rtol=0, equal_nan=True)).sum())
    missing_expected = int((eligible & expected.notna() & out.isna()).sum())
    unexpected_output = int((eligible & expected.isna() & out.notna()).sum())
    outside = outside_universe_populated(output, eligible)
    negative = int((eligible & out.notna() & (out < 0)).sum())
    unit_name = str(args.get("unit") or "").strip()
    unit_mismatch = 0
    if unit_name:
        unit = column(frame, unit_name, "unit")
        unit_mismatch = int((present(unit) != present(output)).sum())

    if invalid_brackets:
        flags.append(flag("bracket_definition", "one or more wage brackets have unsupported bounds", "error"))
    if exact_changed:
        flags.append(flag("exact_precedence", "valid exact wages were replaced", "error"))
    if donor_outside:
        flags.append(flag("donor_bounds", "donor estimates fall outside their respondent bracket", "error"))
    if disagreements or missing_expected or unexpected_output:
        flags.append(flag("wage_construction", "the output disagrees with the declared wage plan", "error"))
    if outside or negative or unit_mismatch:
        flags.append(flag("wage_domain", "wage universe, sign, or amount-unit linkage is inconsistent", "error"))
    if donor_sparse:
        flags.append(flag("sparse_donors", "some bracket-only cases used a bracket fallback or remained unresolved"))
    return result(
        "Checked wage source precedence, bracket handling, donor tiers, components, and amount-unit linkage.",
        {"rows": len(frame), "eligible": int(eligible.sum()),
         "exact_reporters": exact_reporters, "bracket_recipients": recipients,
         "donor_imputed": imputed, "bracket_fallback": fallback,
         "unresolved": unresolved, "sparse_or_fallback": donor_sparse,
         "invalid_brackets": invalid_brackets,
         "exact_values_changed": exact_changed,
         "donor_values_outside_bracket": donor_outside,
         "compared": int(compared.sum()), "disagreements": disagreements,
         "missing_expected": missing_expected, "negative": negative,
         "unexpected_output": unexpected_output,
         "outside_universe": outside, "unit_missingness_mismatch": unit_mismatch},
        flags, review=True)


def work_time(frame: pd.DataFrame, args: dict[str, Any]) -> dict[str, Any]:
    """Audit job/reference scope, component addition, and exposure conversion."""
    output = column(frame, args.get("output"), "output")
    out = numeric(output)
    eligible = universe_mask(frame, args.get("universe"))
    direct = optional_column(frame, args.get("direct_source"))
    components = args.get("components") or []
    expected = pd.Series(np.nan, index=frame.index, dtype=float)
    source_rows = pd.Series(False, index=frame.index)
    if direct is not None:
        direct_num = numeric(direct)
        source_rows = eligible & direct_num.notna()
        expected.loc[source_rows] = direct_num.loc[source_rows]
    elif components:
        total = pd.Series(0.0, index=frame.index)
        any_component = pd.Series(False, index=frame.index)
        for item in components:
            values = numeric(column(frame, item.get("column"), "component"))
            factor = float(item.get("factor", 1))
            total += values.fillna(0) * factor
            any_component |= values.notna()
        source_rows = eligible & any_component
        expected.loc[source_rows] = total.loc[source_rows]
    else:
        raise CheckError("work-time check needs direct_source or components")
    compared = expected.notna() & out.notna() & eligible
    disagreements = int((compared & ~np.isclose(
        expected, out, atol=float(args.get("tolerance", 1e-6)),
        rtol=0, equal_nan=True)).sum())
    missing_expected = int((expected.notna() & eligible & out.isna()).sum())
    unexpected_output = int((expected.isna() & eligible & out.notna()).sum())
    negative = int((eligible & out.notna() & (out < 0)).sum())
    extreme = 0
    if str(args.get("period") or "") == "week":
        extreme = int((eligible & out.notna() & (out > 168)).sum())
    outside = outside_universe_populated(output, eligible)
    zeroes = int((eligible & out.notna() & (out == 0)).sum())
    flags: list[dict[str, str]] = []
    if disagreements or missing_expected or unexpected_output:
        flags.append(flag("component_total", "work time disagrees with the declared direct source or components", "error"))
    if negative or outside:
        flags.append(flag("output_domain", "work time is negative or populated outside its universe", "error"))
    if extreme:
        flags.append(flag("weekly_hours", "weekly hours exceed 168 and require review"))
    return result(
        "Checked work-time source precedence, component total, universe, and exposure bounds.",
        {"rows": len(frame), "eligible": int(eligible.sum()),
         "source_rows": int(source_rows.sum()), "compared": int(compared.sum()),
         "disagreements": disagreements, "negative": negative,
         "missing_expected": missing_expected,
         "unexpected_output": unexpected_output,
         "weekly_above_168": extreme, "valid_zeroes": zeroes,
         "outside_universe": outside}, flags, review=True)
