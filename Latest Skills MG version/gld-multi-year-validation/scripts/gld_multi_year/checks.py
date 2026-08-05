from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

import numpy as np
import pandas as pd

from .statistics import weighted_ks_test, weighted_quantile, weighted_share


COMPARISON_COLUMNS = [
    "check_id", "variable", "universe", "year_from", "year_to", "year_gap",
    "category", "transition", "metric", "value_from", "value_to", "change_abs",
    "change_rel", "adaptive_score", "z_score", "status", "severity", "message",
]
FINDING_COLUMNS = [
    "issue_id", "check_id", "variable", "severity", "year_from", "year_to",
    "category", "evidence", "likely_cause", "recommended_action", "human_response",
]


def adjacent_pairs(
    waves: dict[int, pd.DataFrame], eligible_pairs: list[tuple[int, int]] | None = None,
) -> list[tuple[int, int]]:
    if eligible_pairs is not None:
        return [(year_from, year_to) for year_from, year_to in eligible_pairs if year_from in waves and year_to in waves]
    years = sorted(waves)
    return list(zip(years[:-1], years[1:]))


def _numbers(series: pd.Series) -> pd.Series:
    return pd.to_numeric(series, errors="coerce")


def _valid_weight(frame: pd.DataFrame) -> pd.Series:
    weight = _numbers(frame["weight"])
    return weight.notna() & np.isfinite(weight) & (weight > 0)


def _universe(frame: pd.DataFrame, name: str) -> pd.DataFrame:
    if name == "all_15_64":
        return frame
    if name == "employed_15_64":
        if "lstatus" not in frame.columns:
            return frame.iloc[0:0]
        return frame.loc[_numbers(frame["lstatus"]) == 1]
    raise ValueError(f"Unknown universe: {name}")


def _state(frame: pd.DataFrame, variable: str) -> str:
    if variable not in frame.columns:
        return "absent"
    return "all_missing" if frame[variable].notna().sum() == 0 else "available"


def _category_key(value: Any) -> str:
    try:
        number = float(value)
        if math.isfinite(number):
            return str(int(number)) if number.is_integer() else format(number, ".15g")
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def check_availability(
    waves: dict[int, pd.DataFrame], variables: list[str], eligible_pairs: list[tuple[int, int]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    comparisons: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    for year_from, year_to in adjacent_pairs(waves, eligible_pairs):
        for variable in variables:
            state_from = _state(waves[year_from], variable)
            state_to = _state(waves[year_to], variable)
            changed = state_from != state_to
            message = f"{variable} changed from {state_from} to {state_to}." if changed else f"{variable} remained {state_to}."
            comparisons.append({
                "check_id": "variable_availability_continuity", "variable": variable,
                "universe": "all_15_64", "year_from": year_from, "year_to": year_to,
                "year_gap": year_to - year_from, "category": "", "transition": f"{state_from}_to_{state_to}",
                "metric": "availability_state", "value_from": state_from, "value_to": state_to,
                "change_abs": None, "change_rel": None, "adaptive_score": None, "z_score": None,
                "status": "flagged" if changed else "passed", "severity": "warning" if changed else "info",
                "message": message,
            })
            if changed:
                findings.append({
                    "check_id": "variable_availability_continuity", "variable": variable,
                    "severity": "warning", "year_from": year_from, "year_to": year_to,
                    "category": "", "evidence": message,
                    "likely_cause": "Variable creation, source availability, or missing-value handling changed between waves.",
                    "recommended_action": "Inspect the harmonization blocks and source-variable coverage for both waves.",
                    "human_response": "",
                })
    return comparisons, findings


def _category_shares(frame: pd.DataFrame, variable: str, universe: str) -> dict[str, float] | None:
    if variable not in frame.columns or "weight" not in frame.columns:
        return None
    working = _universe(frame, universe)
    if working.empty:
        return None
    valid = working[variable].notna() & _valid_weight(working)
    working = working.loc[valid, [variable, "weight"]].copy()
    if working.empty:
        return None
    working["_category"] = working[variable].map(_category_key)
    working["_weight"] = _numbers(working["weight"])
    totals = working.groupby("_category", dropna=False)["_weight"].sum()
    denominator = float(totals.sum())
    return {str(category): float(value / denominator) for category, value in totals.items()}


def check_category_shares(
    waves: dict[int, pd.DataFrame], variables: list[str], universes: dict[str, str], thresholds: dict[str, Any],
    eligible_pairs: list[tuple[int, int]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []
    for variable in variables:
        universe = universes[variable]
        shares = {year: _category_shares(frame, variable, universe) for year, frame in waves.items()}
        for year_from, year_to in adjacent_pairs(waves, eligible_pairs):
            previous, current = shares[year_from], shares[year_to]
            if previous is None or current is None:
                rows.append({
                    "check_id": "category_share_stability", "variable": variable, "universe": universe,
                    "year_from": year_from, "year_to": year_to, "year_gap": year_to - year_from,
                    "category": "", "transition": "unavailable", "metric": "weighted_category_share",
                    "value_from": None, "value_to": None, "change_abs": None, "change_rel": None,
                    "adaptive_score": None, "z_score": None, "status": "not_applicable", "severity": "info",
                    "message": f"{variable} or its universe was unavailable in one or both waves.",
                })
                continue
            for category in sorted(set(previous) | set(current)):
                value_from = previous.get(category, 0.0)
                value_to = current.get(category, 0.0)
                change = value_to - value_from
                abs_pp = abs(change) * 100.0
                average_pp = ((value_from + value_to) / 2.0) * 100.0
                denominator = max(average_pp, float(thresholds["average_share_floor_pp"]))
                score = (abs_pp ** 2) / denominator
                relative = change / max((value_from + value_to) / 2.0, float(thresholds["average_share_floor_pp"]) / 100.0)
                transition = (
                    "remained_zero" if value_from == 0 and value_to == 0 else
                    "appeared" if value_from == 0 else
                    "disappeared" if value_to == 0 else
                    "ordinary_change"
                )
                rows.append({
                    "check_id": "category_share_stability", "variable": variable, "universe": universe,
                    "year_from": year_from, "year_to": year_to, "year_gap": year_to - year_from,
                    "category": category, "transition": transition, "metric": "weighted_category_share",
                    "value_from": value_from, "value_to": value_to, "change_abs": change,
                    "change_rel": relative, "adaptive_score": score, "z_score": None,
                    "status": "passed", "severity": "info", "message": "",
                })

    by_category: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["category"] != "" and row["change_abs"] is not None:
            by_category[(str(row["variable"]), str(row["category"]))].append(row)
    for group in by_category.values():
        changes = np.asarray([abs(float(row["change_abs"])) * 100.0 for row in group])
        for index, row in enumerate(group):
            benchmark = np.delete(changes, index)
            if len(changes) >= int(thresholds["z_min_instances"]) and benchmark.size > 1:
                deviation = float(np.std(benchmark, ddof=1))
                if deviation > 0:
                    row["z_score"] = (changes[index] - float(np.mean(benchmark))) / deviation

    findings: list[dict[str, Any]] = []
    for row in rows:
        if row["adaptive_score"] is None:
            continue
        score_error = float(row["adaptive_score"]) >= float(thresholds["score_error"])
        score_warning = float(row["adaptive_score"]) >= float(thresholds["score_warning"])
        z_value = row["z_score"]
        abs_pp = abs(float(row["change_abs"])) * 100.0
        z_error = z_value is not None and abs_pp >= float(thresholds["z_min_abs_change_pp"]) and z_value > float(thresholds["z_error"])
        z_warning = z_value is not None and abs_pp >= float(thresholds["z_min_abs_change_pp"]) and z_value > float(thresholds["z_warning"])
        flagged = score_warning or z_warning
        if not flagged:
            row["message"] = f"Share changed by {abs_pp:.2f} percentage points."
            continue
        row["status"] = "flagged"
        row["severity"] = "error" if score_error or z_error else "warning"
        row["message"] = (
            f"{row['variable']} category {row['category']} {row['transition']} between "
            f"{row['year_from']} and {row['year_to']}; share changed from "
            f"{float(row['value_from']) * 100:.2f}% to {float(row['value_to']) * 100:.2f}%."
        )
        findings.append({
            "check_id": "category_share_stability", "variable": row["variable"],
            "severity": row["severity"], "year_from": row["year_from"], "year_to": row["year_to"],
            "category": row["category"], "evidence": row["message"],
            "likely_cause": "Questionnaire, universe, source coding, category mapping, or true population composition changed.",
            "recommended_action": "Inspect both waves' harmonization code and source documentation for this category.",
            "human_response": "",
        })
    return rows, findings


def _highest_common(frame_a: pd.DataFrame, frame_b: pd.DataFrame, hierarchy: list[dict[str, Any]]) -> dict[str, Any] | None:
    for entry in hierarchy:
        variable = str(entry["variable"])
        if variable in frame_a.columns and variable in frame_b.columns:
            if frame_a[variable].notna().any() and frame_b[variable].notna().any():
                return entry
    return None


def _coded_share(frame: pd.DataFrame, variable: str, codes: list[int], employed: bool) -> float:
    working = _universe(frame, "employed_15_64" if employed else "all_15_64")
    valid = working[variable].notna() & _valid_weight(working)
    working = working.loc[valid]
    if working.empty:
        return float("nan")
    values = _numbers(working[variable])
    return weighted_share(values.isin(codes), _numbers(working["weight"]))


def check_advisory(
    waves: dict[int, pd.DataFrame], education_hierarchy: list[dict[str, Any]],
    agriculture_hierarchy: list[dict[str, Any]], thresholds: dict[str, Any],
    eligible_pairs: list[tuple[int, int]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    comparisons: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    for year_from, year_to in adjacent_pairs(waves, eligible_pairs):
        frame_from, frame_to = waves[year_from], waves[year_to]
        pair_values: dict[str, float] = {}
        for check_id, hierarchy, codes_key, employed, threshold_key in [
            ("education_continuity", education_hierarchy, "higher_codes", False, "education_change_pp"),
            ("agriculture_continuity", agriculture_hierarchy, "codes", True, "agriculture_change_pp"),
        ]:
            entry = _highest_common(frame_from, frame_to, hierarchy)
            if entry is None or "weight" not in frame_from.columns or "weight" not in frame_to.columns:
                comparisons.append({
                    "check_id": check_id, "variable": "", "universe": "employed_15_64" if employed else "all_15_64",
                    "year_from": year_from, "year_to": year_to, "year_gap": year_to - year_from,
                    "category": "", "transition": "unavailable", "metric": "weighted_share",
                    "value_from": None, "value_to": None, "change_abs": None, "change_rel": None,
                    "adaptive_score": None, "z_score": None, "status": "not_applicable", "severity": "info",
                    "message": "No common safe classification was available in both waves.",
                })
                continue
            variable = str(entry["variable"])
            value_from = _coded_share(frame_from, variable, list(entry[codes_key]), employed)
            value_to = _coded_share(frame_to, variable, list(entry[codes_key]), employed)
            if not math.isfinite(value_from) or not math.isfinite(value_to):
                status, severity, message = "not_applicable", "info", "No valid weighted observations were available."
                change = None
            else:
                change = value_to - value_from
                flagged = abs(change) * 100.0 >= float(thresholds[threshold_key])
                status, severity = ("flagged", "warning") if flagged else ("passed", "info")
                message = f"{variable} share changed from {value_from * 100:.2f}% to {value_to * 100:.2f}%."
                pair_values[check_id] = change
                if flagged:
                    findings.append({
                        "check_id": check_id, "variable": variable, "severity": "warning",
                        "year_from": year_from, "year_to": year_to, "category": "",
                        "evidence": message,
                        "likely_cause": "A real compositional change or a change in classification, universe, or coding.",
                        "recommended_action": "Review the relevant source questions and harmonization blocks across both waves.",
                        "human_response": "",
                    })
            comparisons.append({
                "check_id": check_id, "variable": variable, "universe": "employed_15_64" if employed else "all_15_64",
                "year_from": year_from, "year_to": year_to, "year_gap": year_to - year_from,
                "category": "", "transition": "ordinary_change", "metric": "weighted_share",
                "value_from": value_from, "value_to": value_to, "change_abs": change, "change_rel": None,
                "adaptive_score": None, "z_score": None, "status": status, "severity": severity, "message": message,
            })

        education_change = pair_values.get("education_continuity")
        agriculture_change = pair_values.get("agriculture_continuity")
        joint = (
            education_change is not None and agriculture_change is not None
            and education_change * 100.0 >= float(thresholds["education_change_pp"])
            and agriculture_change * 100.0 >= float(thresholds["agriculture_change_pp"])
        )
        status = "flagged" if joint else "passed" if education_change is not None and agriculture_change is not None else "not_applicable"
        message = (
            "Higher education and agriculture shares both rose materially."
            if joint else "The joint-shift condition was not met."
            if status == "passed" else "One or both component shares were unavailable."
        )
        comparisons.append({
            "check_id": "education_agriculture_joint_shift", "variable": "education;industry",
            "universe": "mixed", "year_from": year_from, "year_to": year_to, "year_gap": year_to - year_from,
            "category": "", "transition": "joint_change", "metric": "percentage_point_change",
            "value_from": education_change, "value_to": agriculture_change, "change_abs": None, "change_rel": None,
            "adaptive_score": None, "z_score": None, "status": status,
            "severity": "warning" if joint else "info", "message": message,
        })
        if joint:
            findings.append({
                "check_id": "education_agriculture_joint_shift", "variable": "education;industry",
                "severity": "warning", "year_from": year_from, "year_to": year_to, "category": "",
                "evidence": message,
                "likely_cause": "Possible classification or universe inconsistency; the combination may also reflect a real structural change.",
                "recommended_action": "Inspect education, industry, questionnaire changes, and harmonization code before interpreting the movement.",
                "human_response": "",
            })
    return comparisons, findings


def _hourly_wage(frame: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    required = {"empstat", "wage_no_compen", "unitwage", "whours", "weight"}
    if not required.issubset(frame.columns):
        return pd.DataFrame(), 0
    empstat = _numbers(frame["empstat"])
    employed = frame.loc[empstat == 1].copy()
    denominator = len(employed)
    if employed.empty:
        return pd.DataFrame(), denominator
    wage = _numbers(employed["wage_no_compen"])
    unit = _numbers(employed["unitwage"])
    hours = _numbers(employed["whours"])
    weight = _numbers(employed["weight"])
    valid = wage.notna() & unit.notna() & hours.notna() & weight.notna() & (weight > 0) & (wage > 0) & (hours > 0) & unit.between(1, 9)
    wage, unit, hours, weight = wage[valid], unit[valid], hours[valid], weight[valid]
    if wage.empty:
        return pd.DataFrame(), denominator
    weekly = np.select(
        [unit == 1, unit == 2, unit == 3, unit == 4, unit == 5, unit == 6, unit == 7, unit == 8],
        [wage * 7, wage, wage / 2, wage / 8.67, wage / 4.33, wage / 13, wage / 26, wage / 52],
        default=wage,
    )
    hourly = np.where(unit < 9, weekly / hours, wage)
    return pd.DataFrame({"hourly": hourly, "weight": weight.to_numpy()}), denominator


def check_wages(
    waves: dict[int, pd.DataFrame], cpi: dict[int, float], cpi_accessible: bool, thresholds: dict[str, Any],
    eligible_pairs: list[tuple[int, int]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    comparisons: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    wage_data: dict[int, pd.DataFrame] = {}
    for year, frame in sorted(waves.items()):
        wage, denominator = _hourly_wage(frame)
        coverage = (len(wage) / denominator * 100.0) if denominator else None
        status = "not_applicable" if coverage is None else "flagged" if coverage < float(thresholds["minimum_coverage_pct"]) else "passed"
        message = "No wage employees were available." if coverage is None else f"Usable wage coverage was {len(wage)} of {denominator} records ({coverage:.2f}%)."
        comparisons.append({
            "check_id": "wage_sample_coverage", "variable": "wage_no_compen", "universe": "wage_employees_15_64",
            "year_from": None, "year_to": year, "year_gap": None, "category": "", "transition": "wave_level",
            "metric": "coverage_pct", "value_from": denominator, "value_to": len(wage), "change_abs": coverage,
            "change_rel": None, "adaptive_score": None, "z_score": None, "status": status,
            "severity": "warning" if status == "flagged" else "info", "message": message,
        })
        if status == "flagged":
            findings.append({
                "check_id": "wage_sample_coverage", "variable": "wage_no_compen", "severity": "warning",
                "year_from": None, "year_to": year, "category": "", "evidence": message,
                "likely_cause": "Wage, unit, hours, or weight values are missing or unusable for many wage employees.",
                "recommended_action": "Inspect wage_no_compen, unitwage, and whours coverage and coding in this wave.",
                "human_response": "",
            })
        if not wage.empty:
            wage_data[year] = wage

    for year_from, year_to in adjacent_pairs(waves, eligible_pairs):
        base = {
            "check_id": "wage_distribution_stability", "variable": "wage_no_compen", "universe": "wage_employees_15_64",
            "year_from": year_from, "year_to": year_to, "year_gap": year_to - year_from, "category": "",
            "transition": "adjacent_wave", "metric": "weighted_ks", "value_from": None, "value_to": None,
            "change_abs": None, "change_rel": None, "adaptive_score": None, "z_score": None,
        }
        if year_from not in wage_data or year_to not in wage_data:
            comparisons.append({**base, "status": "not_applicable", "severity": "info", "message": "Valid wage microdata were unavailable for one or both waves."})
            continue
        if not cpi_accessible or year_from not in cpi or year_to not in cpi:
            comparisons.append({**base, "status": "not_accessible", "severity": "info", "message": "Exact-year CPI was unavailable for one or both waves."})
            continue
        real: dict[int, pd.DataFrame] = {}
        for year in [year_from, year_to]:
            frame = wage_data[year].copy()
            frame["real"] = frame["hourly"] / (float(cpi[year]) / 100.0)
            lower = weighted_quantile(frame["real"], frame["weight"], float(thresholds["winsor_lower"]))
            upper = weighted_quantile(frame["real"], frame["weight"], float(thresholds["winsor_upper"]))
            frame["real"] = frame["real"].clip(lower=lower, upper=upper)
            real[year] = frame
        result = weighted_ks_test(real[year_from]["real"], real[year_from]["weight"], real[year_to]["real"], real[year_to]["weight"])
        error = result["p_value"] < float(thresholds["ks_p_error"]) and result["d"] >= float(thresholds["ks_d_error"])
        warning = error or (result["p_value"] < float(thresholds["ks_p_warning"]) and result["d"] >= float(thresholds["ks_d_warning"]))
        status, severity = ("flagged", "error" if error else "warning") if warning else ("passed", "info")
        median_from = weighted_quantile(real[year_from]["real"], real[year_from]["weight"], 0.5)
        median_to = weighted_quantile(real[year_to]["real"], real[year_to]["weight"], 0.5)
        message = f"Weighted KS D={result['d']:.4f}, p={result['p_value']:.4f}, Kish n_eff={result['n_eff']:.1f}; real hourly median {median_from:.2f} to {median_to:.2f}."
        comparisons.append({**base, "value_from": result["d"], "value_to": result["p_value"], "change_abs": median_to - median_from, "status": status, "severity": severity, "message": message})
        if warning:
            findings.append({
                "check_id": "wage_distribution_stability", "variable": "wage_no_compen", "severity": severity,
                "year_from": year_from, "year_to": year_to, "category": "", "evidence": message,
                "likely_cause": "Real wage distribution, questionnaire, universe, unit coding, currency regime, or data coverage changed.",
                "recommended_action": "Inspect the full wage distribution, unitwage, currency history, CPI coverage, and questionnaire changes.",
                "human_response": "",
            })
    return comparisons, findings
