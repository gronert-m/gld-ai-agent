"""Deterministic GLD contract-logic checks (family ``contract_logic``).

C2, Wave 2b -- THE LEDGER MUST NOT CLAIM A CHECK RAN WHEN ITS BODY DID NOT.

``build_check_ledger`` reports ``passed`` for any applicable rule that produced no
finding, and applicability is decided from the rule's ``requires_any`` / ``requires_all``
column lists alone. When a rule's real guard is NARROWER than its declared columns, the
ledger reports ``passed`` for a body that never executed. ``hours_over_168`` is exactly
that shape: its rule declares ``requires_any: [whours, whours_year]``, but the body needs
BOTH halves of a pair (``_has`` is an ``all()``), so a survey carrying ``whours`` and no
``whours_2`` was recorded ``passed`` on a combined-hours test that never ran.

The fix is this module's ``CheckEvents`` channel -- the same one ``checks_declared`` uses,
merged into ``status_overrides`` by ``run_single_year_validation.run``. A recorded status
loses to a real finding and to a real crash, both decided first
(``results.build_check_ledger:114-124``), so declaring ``not_applicable`` can never mask a
flag or a failure.
"""

from __future__ import annotations

from typing import Any, Iterable

import pandas as pd

from .artifacts import CheckEvents
from .results import Issue, issue

HH_LEVEL = "int_year int_month weight strata wave psu urban subnatid1 subnatid2 subnatid3 subnatid1_prev subnatid2_prev subnatid3_prev gaul_adm1_code gaul_adm2_code gaul_adm3_code hsize".split()
SUBNATIONAL_LEVELS = {"subnatid1", "subnatid2", "subnatid3"}
SUBNATIONAL_PREVIOUS = {"subnatid1_prev", "subnatid2_prev", "subnatid3_prev"}
SHOULD_VARY = "weight weight_m weight_q strata wave psu panel visit_no urban subnatid1 subnatid2 subnatid3 hsize age male relationharm relationcs marital migrated_binary migrated_years school literacy educy educat7 educat5 educat4 vocational lstatus nlfreason empstat ocusec industry_orig industrycat_isic industrycat10 industrycat4 occup_orig occup_isco occup wage_no_compen unitwage whours wmonths wage_total lstatus_year empstat_year industrycat10_year industrycat4_year occup_year wage_no_compen_year unitwage_year whours_year wmonths_year wage_total_year njobs t_hours_annual linc_nc laborincome".split()
MIGRATION_FOLLOWUPS = "migrated_years migrated_from_urban migrated_from_cat migrated_from_code migrated_from_country migrated_reason".split()
TRAINING_FOLLOWUPS = "vocational_type vocational_length_l vocational_length_u vocational_field_orig vocational_financed".split()
JOB_WEEK = "empstat ocusec industry_orig industrycat_isic industrycat10 industrycat4 occup_orig occup_isco occup wage_no_compen unitwage whours wmonths wage_total contract healthins socialsec union firmsize_l firmsize_u empstat_2 ocusec_2 industry_orig_2 industrycat_isic_2 industrycat10_2 industrycat4_2 occup_orig_2 occup_isco_2 occup_2 wage_no_compen_2 unitwage_2 whours_2 wmonths_2 wage_total_2 firmsize_l_2 firmsize_u_2 t_hours_others t_wage_nocompen_others t_wage_others t_hours_total t_wage_nocompen_total t_wage_total".split()
JOB_YEAR = [f"{name}_year" for name in JOB_WEEK if not name.endswith("_2")] + ["empstat_2_year", "ocusec_2_year", "industry_orig_2_year", "industrycat_isic_2_year", "industrycat10_2_year", "industrycat4_2_year", "occup_orig_2_year", "occup_isco_2_year", "occup_2_year", "wage_no_compen_2_year", "unitwage_2_year", "whours_2_year", "wmonths_2_year", "wage_total_2_year", "firmsize_l_2_year", "firmsize_u_2_year"]


#: The pairs ``hours_over_168`` actually needs. Its rule declares only the LEFT column of
#: each pair in ``requires_any``, which is why the ledger needed a truth channel (C2).
HOURS_PAIRS = [("whours", "whours_2"), ("whours_year", "whours_2_year")]

EVENTS = CheckEvents()


def reset_check_events() -> None:
    EVENTS.reset()


def get_check_events() -> list[dict[str, str]]:
    return EVENTS.events()


def _has(df: pd.DataFrame, *columns: str) -> bool:
    return all(column in df.columns for column in columns)


def _nonempty(series: pd.Series) -> pd.Series:
    return series.notna() & series.astype("string").str.strip().ne("")


def _flag(issues: list[Issue], block: str, check_id: str, variable: str, message: str, mask: pd.Series, expected: Any, severity: str = "error", denominator: int | None = None) -> None:
    count = int(mask.fillna(False).sum())
    if count:
        issues.append(issue(block, check_id, variable, severity, message, observed=count, expected=expected, denominator=int(len(mask) if denominator is None else denominator), source="validation_rules.json"))


def _universe(issues: list[Issue], df: pd.DataFrame, status: str, value: int, variables: Iterable[str], check_id: str, message: str) -> None:
    if status not in df.columns:
        return
    base = df[status] == value
    for variable in variables:
        if variable in df.columns:
            _flag(issues, "8. Labour", check_id, variable, message, base & _nonempty(df[variable]), f"{variable} missing when {status} == {value}")


def run_contract_checks(df: pd.DataFrame, schema: dict[str, Any]) -> list[Issue]:
    """Apply the deterministic logic rules defined by the Step 5 skill."""
    issues: list[Issue] = []

    for variable in SHOULD_VARY:
        if variable in df.columns:
            values = df[variable].dropna()
            if len(values) > 1 and values.nunique(dropna=True) == 1:
                issues.append(issue("1. Overall", "should_vary", variable, "review", "Variable expected to vary is invariant", observed=1, expected="more than one distinct value", denominator=int(len(values)), source="validation_rules.json"))

    if "hhid" not in df.columns or not _nonempty(df["hhid"]).any():
        issues.append(issue("2. Survey & ID", "hhid_unavailable", "hhid", "review", "Household identifier is unavailable; household-dependent checks cannot be performed", observed="hhid absent or entirely missing", expected="document source limitation", source="validation_rules.json"))
    else:
        valid_hhid = _nonempty(df["hhid"])
        _flag(issues, "2. Survey & ID", "hhid_partial_missing", "hhid", "Household identifier is missing or blank for only part of the file", ~valid_hhid, "nonmissing, nonblank hhid on every record when available")
        panel_data = "wave" in df.columns and _nonempty(df["wave"]).any()
        household_keys = ["hhid", "wave"] if panel_data else ["hhid"]
        valid_households = df.loc[valid_hhid]
        for variable in HH_LEVEL:
            if variable in df.columns:
                variation = valid_households.groupby(household_keys, dropna=False)[variable].nunique(dropna=True)
                if (variation > 1).any():
                    record_name = "household-wave" if "wave" in household_keys else "household"
                    geographic = variable in SUBNATIONAL_LEVELS
                    check_id = "subnational_household_variation" if geographic else "household_level_invariance"
                    severity = "review" if geographic else "error"
                    message = f"Subnational geography varies within {record_name}" if geographic else f"Household-level variable varies within {record_name}"
                    issues.append(issue("1. Overall", check_id, variable, severity, message, observed=int((variation > 1).sum()), expected=f"one value per {record_name}", denominator=int(len(variation)), source="validation_rules.json"))

    for variable in SUBNATIONAL_PREVIOUS:
        if variable in df.columns:
            _flag(issues, "3. Geography", "subnatid_previous_populated", variable, "Reserved previous-subnational field is populated", _nonempty(df[variable]), f"{variable} entirely missing")

    if "pid" not in df.columns or not _nonempty(df["pid"]).any():
        issues.append(issue("2. Survey & ID", "pid_unavailable", "pid", "review", "Person identifier is unavailable; record linkage cannot be performed", observed="pid absent or entirely missing", expected="document source limitation", source="validation_rules.json"))
    else:
        valid_pid = _nonempty(df["pid"])
        _flag(issues, "2. Survey & ID", "pid_partial_missing", "pid", "Person identifier is missing or blank for only part of the file", ~valid_pid, "nonmissing, nonblank pid on every record when available")
        panel_data = "wave" in df.columns and _nonempty(df["wave"]).any()
        person_keys = ["pid", "wave"] if panel_data else ["pid"]
        duplicate = df.loc[valid_pid].duplicated(person_keys, keep=False)
        record_name = "person-wave" if panel_data else "person"
        _flag(issues, "2. Survey & ID", "pid_not_unique", " ".join(person_keys), f"Person identifier is duplicated within the {record_name} key", duplicate, f"unique {record_name} records", denominator=int(valid_pid.sum()))

    for hierarchy in [("subnatid1", "subnatid2", "subnatid3"), ("subnatid1_prev", "subnatid2_prev", "subnatid3_prev"), ("gaul_adm1_code", "gaul_adm2_code", "gaul_adm3_code")]:
        for higher, lower in zip(hierarchy, hierarchy[1:]):
            if _has(df, higher, lower):
                _flag(issues, "3. Geography", "subnational_value_hierarchy", lower, "Lower geography level is populated while preceding level is missing", _nonempty(df[lower]) & ~_nonempty(df[higher]), f"{higher} populated whenever {lower} is populated")

    if "age" in df.columns:
        age = pd.to_numeric(df["age"], errors="coerce")
        _flag(issues, "4. Demography", "age_unexpected", "age", "Age is not an integer", age.notna() & age.mod(1).ne(0), "integer age between 0 and 120")

    if "migrated_binary" in df.columns:
        for variable in MIGRATION_FOLLOWUPS:
            if variable in df.columns:
                followup_populated = _nonempty(df[variable])
                _flag(issues, "5. Migration", "migration_universe", variable, "Migration follow-up is populated while migrated_binary does not equal one", followup_populated & df["migrated_binary"].ne(1), f"migrated_binary == 1 whenever {variable} is populated")
    else:
        for variable in MIGRATION_FOLLOWUPS:
            if variable in df.columns:
                _flag(issues, "5. Migration", "migration_universe", variable, "Migration follow-up is populated but migrated_binary is absent", _nonempty(df[variable]), "migrated_binary present and equal to 1")

    if _has(df, "migrated_years", "migrated_ref_time"):
        years = pd.to_numeric(df["migrated_years"], errors="coerce")
        reference = pd.to_numeric(df["migrated_ref_time"], errors="coerce")
        finite_reference = reference.notna() & reference.ne(99)
        invalid_timing = years.notna() & ((years < 0) | (finite_reference & years.gt(reference)))
        _flag(issues, "5. Migration", "migration_reference_window", "migrated_years migrated_ref_time", "Migration timing is negative or exceeds the finite reference period", invalid_timing, "0 <= migrated_years <= migrated_ref_time when migrated_ref_time != 99")

    if _has(df, "age", "migrated_mod_age", "migrated_binary"):
        age = pd.to_numeric(df["age"], errors="coerce")
        module_age = pd.to_numeric(df["migrated_mod_age"], errors="coerce")
        below_module_age = age.notna() & module_age.notna() & age.lt(module_age)
        _flag(issues, "5. Migration", "migration_age_universe", "migrated_binary", "Migration status is populated below the survey-specific module age", below_module_age & df["migrated_binary"].notna(), "migrated_binary missing below migrated_mod_age")

    if _has(df, "educy", "age"):
        educy, age = pd.to_numeric(df["educy"], errors="coerce"), pd.to_numeric(df["age"], errors="coerce")
        _flag(issues, "6. Education", "educy_age_consistency", "educy age", "Education years are negative or exceed age", educy.notna() & ((educy < 0) | (age.notna() & (educy > age))), "0 <= educy <= age")

    for higher, lower in [("educat7", "educat5"), ("educat5", "educat4")]:
        if higher not in df.columns or not df[higher].notna().any():
            continue
        higher_n = int(df[higher].notna().sum())
        if lower not in df.columns or not df[lower].notna().any():
            state = "absent" if lower not in df.columns else "all missing"
            issues.append(issue("6. Education", "education_presence_hierarchy", f"{higher} {lower}", "error", f"{higher} is populated while {lower} is {state}", observed=state, expected=f"{lower} populated whenever {higher} is populated", denominator=higher_n, source="validation_rules.json"))
        else:
            _flag(issues, "6. Education", "education_presence_hierarchy", f"{higher} {lower}", f"{higher} is populated while {lower} is missing", df[higher].notna() & df[lower].isna(), f"{lower} populated whenever {higher} is populated", denominator=higher_n)
    if _has(df, "educat5", "educat4"):
        expected = df["educat5"].map({1: 1, 2: 2, 3: 2, 4: 3, 5: 4})
        _flag(issues, "6. Education", "educat5_4_concordance", "educat5 educat4", "Educat5 and educat4 correspondence does not hold", expected.notna() & df["educat4"].notna() & df["educat4"].ne(expected), "educat4 derived canonically from educat5")
    if "educat_isced" in df.columns:
        values = pd.to_numeric(df["educat_isced"], errors="coerce")
        _flag(issues, "6. Education", "isced_three_digits", "educat_isced", "ISCED code is not a three-digit value", values.notna() & ((values < 100) | (values > 999) | values.mod(1).ne(0)), "integer from 100 through 999")

    if "vocational" in df.columns:
        for variable in TRAINING_FOLLOWUPS:
            if variable in df.columns:
                _flag(issues, "7. Training", "training_universe", variable, "Training follow-up is populated for a person without vocational training", df["vocational"].eq(0) & _nonempty(df[variable]), f"{variable} missing when vocational == 0")

    _universe(issues, df, "lstatus", 2, JOB_WEEK, "unemployed_followup_universe", "Employment follow-up is populated for a seven-day unemployed person")
    _universe(issues, df, "lstatus_year", 2, JOB_YEAR, "unemployed_followup_universe", "Employment follow-up is populated for a twelve-month unemployed person")
    _universe(issues, df, "lstatus", 3, ["unempldur_l", "unempldur_u", *JOB_WEEK], "nlf_followup_universe", "Employment or unemployment follow-up is populated for a person outside the labour force")
    _universe(issues, df, "lstatus_year", 3, ["unempldur_l_year", "unempldur_u_year", *JOB_YEAR], "nlf_followup_universe", "Employment or unemployment follow-up is populated for a person outside the labour force")

    for status, reason in [("lstatus", "nlfreason"), ("lstatus_year", "nlfreason_year")]:
        if _has(df, status, reason):
            base = df[status].eq(3)
            total, missing = int(base.sum()), int((base & df[reason].isna()).sum())
            if total and 0 < missing < total:
                issues.append(issue("8. Labour", "nlfreason_partial_missing", reason, "review", "NLF reason is populated for only part of the NLF universe", observed=missing, expected="all populated or all missing", denominator=total, source="validation_rules.json"))

    category_map = {1: 1, 2: 2, 3: 2, 4: 2, 5: 2, 6: 3, 7: 3, 8: 3, 9: 3, 10: 4}
    for detailed, broad in [("industrycat10", "industrycat4"), ("industrycat10_2", "industrycat4_2"), ("industrycat10_year", "industrycat4_year"), ("industrycat10_2_year", "industrycat4_2_year")]:
        if _has(df, detailed, broad):
            expected = df[detailed].map(category_map)
            _flag(issues, "8. Labour", "industrycat10_4_concordance", f"{detailed} {broad}", "Industrycat10 and industrycat4 correspondence does not hold", expected.notna() & df[broad].notna() & df[broad].ne(expected), f"{broad} derived canonically from {detailed}")

    for detailed, broad in [("occup_isco", "occup"), ("occup_isco_2", "occup_2"), ("occup_isco_year", "occup_year"), ("occup_isco_2_year", "occup_2_year")]:
        if _has(df, detailed, broad):
            first_digit = pd.to_numeric(df[detailed].astype("string").str.strip().str[0], errors="coerce")
            expected = first_digit.replace({0: 10})
            broad_values = pd.to_numeric(df[broad], errors="coerce")
            mismatch = _nonempty(df[detailed]) & expected.notna() & broad_values.notna() & broad_values.ne(expected)
            _flag(issues, "8. Labour", "occup_isco_concordance", f"{detailed} {broad}", "Occupation category does not agree with the ISCO major group", mismatch, f"leading digits 1-9 map to 1-9; leading digit 0 maps to 10")

    for variables in [["wage_total", "wage_total_2", "t_wage_others"], ["wage_total_year", "wage_total_2_year", "t_wage_others_year"]]:
        present = [v for v in variables if v in df.columns]
        for left, right in zip(present, present[1:]):
            _flag(issues, "8. Labour", "job_wage_descending", " ".join(present), "Primary, secondary, and other-job wages do not descend", df[left].notna() & df[right].notna() & df[left].lt(df[right]), "primary >= secondary >= other")

    totals = [("t_hours_total", ["whours", "whours_2", "t_hours_others"]), ("t_hours_total_year", ["whours_year", "whours_2_year", "t_hours_others_year"]), ("t_wage_nocompen_total", ["wage_no_compen", "wage_no_compen_2", "t_wage_nocompen_others"]), ("t_wage_nocompen_total_year", ["wage_no_compen_year", "wage_no_compen_2_year", "t_wage_nocompen_others_year"]), ("t_wage_total", ["wage_total", "wage_total_2", "t_wage_others"]), ("t_wage_total_year", ["wage_total_year", "wage_total_2_year", "t_wage_others_year"])]
    for total, components in totals:
        if total in df.columns:
            for component in components:
                if component in df.columns:
                    _flag(issues, "8. Labour", "job_total_relationship", f"{total} {component}", "Reported total is missing or smaller than a populated component", df[component].notna() & (df[total].isna() | df[total].lt(df[component])), f"{total} >= {component}")

    # C2. Record ONCE, and only when the ledger would otherwise have read ``passed``:
    # at least one declared column present (so the rule is applicable) and no pair complete
    # (so the body below never ran). If any pair is complete the body speaks for itself and
    # nothing is recorded -- a declared status must never pre-empt a real finding.
    _declared = {column for pair in HOURS_PAIRS for column in pair[:1]}
    if any(column in df.columns for column in _declared) and not any(_has(df, *pair) for pair in HOURS_PAIRS):
        EVENTS.record("hours_over_168", "not_applicable")
    for first, second in HOURS_PAIRS:
        if _has(df, first, second):
            combined = df[[first, second]].fillna(0).sum(axis=1)
            _flag(issues, "8. Labour", "hours_over_168", f"{first} {second}", "Combined primary and secondary weekly hours exceed 168", combined > 168, "combined hours <= 168")
    for variable in ["whours", "whours_year"]:
        if variable in df.columns:
            values = pd.to_numeric(df[variable], errors="coerce").dropna()
            share = float(values.between(15, 65).mean()) if len(values) else 1.0
            if share < 0.70:
                issues.append(issue("8. Labour", "normal_hours_share_low", variable, "review", "Fewer than 70 percent of main-job hours are between 15 and 65", observed=round(share, 4), expected=0.70, denominator=int(len(values)), source="validation_rules.json"))

    for income, wage in [("linc_nc", "t_wage_nocompen_total"), ("linc_nc", "t_wage_nocompen_total_year"), ("laborincome", "t_wage_total"), ("laborincome", "t_wage_total_year")]:
        if wage in df.columns:
            if income not in df.columns:
                issues.append(issue("8. Labour", "labour_income_smaller_than_wages", f"{income} {wage}", "error", "Wage total is present but aggregate labour income variable is absent", observed="income variable absent", expected=f"{income} present", source="validation_rules.json"))
            else:
                _flag(issues, "8. Labour", "labour_income_smaller_than_wages", f"{income} {wage}", "Aggregate labour income is missing or smaller than wage total", df[wage].notna() & (df[income].isna() | df[income].lt(df[wage])), f"{income} >= {wage}")

    for original, detailed, broad in [("industry_orig", "industrycat10", "industrycat4"), ("industry_orig_2", "industrycat10_2", "industrycat4_2"), ("industry_orig_year", "industrycat10_year", "industrycat4_year"), ("industry_orig_2_year", "industrycat10_2_year", "industrycat4_2_year")]:
        if original in df.columns:
            detailed_missing = df[detailed].isna() if detailed in df.columns else pd.Series(True, index=df.index)
            broad_missing = df[broad].isna() if broad in df.columns else pd.Series(True, index=df.index)
            _flag(issues, "8. Labour", "industry_original_without_category", f"{original} {detailed} {broad}", "Original industry is populated while both harmonized categories are missing", _nonempty(df[original]) & detailed_missing & broad_missing, f"{detailed} preferred; otherwise {broad} populated whenever {original} is populated")

    if _has(df, "age", "minlaborage"):
        age = pd.to_numeric(df["age"], errors="coerce")
        minimum_age = pd.to_numeric(df["minlaborage"], errors="coerce")
        eligible = age.notna() & minimum_age.notna() & age.ge(minimum_age)
        below_minimum = age.notna() & minimum_age.notna() & age.lt(minimum_age)
        if "lstatus" in df.columns:
            _flag(issues, "8. Labour", "working_age_lstatus_missing", "lstatus", "Seven-day labour status is missing at or above the survey-specific minimum labour age", eligible & df["lstatus"].isna(), "lstatus populated at or above minlaborage")
        for variable in ["lstatus", "lstatus_year"]:
            if variable in df.columns:
                _flag(issues, "8. Labour", "below_minlaborage_lstatus_populated", variable, "Labour status is populated below the survey-specific minimum labour age", below_minimum & df[variable].notna(), f"{variable} missing below minlaborage")

    labour_statuses = ["lstatus", "lstatus_year"]
    labour_status_populated = any(status in df.columns and _nonempty(df[status]).any() for status in labour_statuses)
    icls_version_populated = "icls_v" in df.columns and _nonempty(df["icls_v"]).any()
    if labour_status_populated and not icls_version_populated:
        issues.append(issue("8. Labour", "icls_version_missing", "icls_v", "error", "Labour status is populated but ICLS version information is missing", observed="labour status populated", expected="populated icls_v", source="validation_rules.json"))
    if icls_version_populated and not labour_status_populated:
        issues.append(issue("8. Labour", "icls_version_without_status", "icls_v", "error", "ICLS version is populated but both labour-status variables are missing", observed="icls_v populated", expected="missing icls_v", source="validation_rules.json"))
    if icls_version_populated:
        versions = df.loc[_nonempty(df["icls_v"]), "icls_v"].astype("string").str.strip()
        if versions.nunique() > 1:
            issues.append(issue("8. Labour", "icls_version_varies", "icls_v", "error", "ICLS version varies within the survey", observed=int(versions.nunique()), expected="one invariant icls_v value", source="validation_rules.json"))

    for version, codes in [("isic_version", ["industrycat_isic", "industrycat_isic_2", "industrycat_isic_year", "industrycat_isic_2_year"]), ("isco_version", ["occup_isco", "occup_isco_2", "occup_isco_year", "occup_isco_2_year"])]:
        populated = any(c in df.columns and _nonempty(df[c]).any() for c in codes)
        if populated and (version not in df.columns or not _nonempty(df[version]).any()):
            issues.append(issue("8. Labour", "classification_version_missing", version, "error", "Classification codes are populated but version information is missing", observed="codes populated", expected=f"populated {version}", source="validation_rules.json"))

    isco_codes = ["occup_isco", "occup_isco_2", "occup_isco_year", "occup_isco_2_year"]
    isco_populated = any(code in df.columns and _nonempty(df[code]).any() for code in isco_codes)
    isco_version_populated = "isco_version" in df.columns and _nonempty(df["isco_version"]).any()
    if isco_version_populated and not isco_populated:
        issues.append(issue("8. Labour", "classification_version_without_codes", "isco_version", "error", "ISCO version is populated but all occupation ISCO variables are missing", observed="isco_version populated", expected="missing isco_version", source="validation_rules.json"))

    for wage, unit in [("wage_no_compen", "unitwage"), ("wage_no_compen_2", "unitwage_2"), ("wage_no_compen_year", "unitwage_year"), ("wage_no_compen_2_year", "unitwage_2_year")]:
        if (wage in df.columns) != (unit in df.columns):
            issues.append(issue("8. Labour", "wage_unit_pair", f"{wage} {unit}", "error", "Wage and wage-unit variables do not occur as a pair", observed={wage: wage in df.columns, unit: unit in df.columns}, expected="both present or both absent", source="validation_rules.json"))

    return issues


