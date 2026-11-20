from __future__ import annotations

import pandas as pd

from .results import Issue, issue


def _has(df: pd.DataFrame, *cols: str) -> bool:
    return all(col in df.columns for col in cols)


def run_logic_checks(df: pd.DataFrame) -> list[Issue]:
    issues: list[Issue] = []

    subnational_hierarchies = [
        ("subnatid1", "subnatid2", "subnatid3"),
        ("subnatid1_prev", "subnatid2_prev", "subnatid3_prev"),
        ("gaul_adm1_code", "gaul_adm2_code", "gaul_adm3_code"),
    ]
    for hierarchy in subnational_hierarchies:
        for idx in range(1, len(hierarchy)):
            higher = hierarchy[idx - 1]
            lower = hierarchy[idx]
            if lower in df.columns and higher not in df.columns:
                issues.append(issue(
                    "3. Geography",
                    "lower_subnational_level_without_higher_level",
                    lower,
                    "error",
                    "Lower-level subnational identifier is present without the preceding higher-level identifier",
                    observed=f"{lower} present; {higher} absent",
                    expected=f"{higher} present when {lower} is present",
                ))
    if _has(df, "hhid", "hsize"):
        valid = df["hhid"].notna() & df["hhid"].astype("string").str.strip().ne("")
        household_keys = ["hhid", "wave"] if "wave" in df.columns else ["hhid"]
        household_records = df.loc[valid]
        counts = household_records.groupby(household_keys, dropna=False).size()
        expected = household_records.groupby(household_keys, dropna=False)["hsize"].first()
        aligned = counts.rename("observed").to_frame().join(expected.rename("expected"))
        bad = aligned[aligned["expected"].notna() & (aligned["observed"] != aligned["expected"])]
        if len(bad) > 0:
            issues.append(issue(
                "4. Demography",
                "hsize_differs_from_household_count",
                "hsize",
                "error",
                "Household size differs from observed records per household",
                observed=int(len(bad)),
                expected=f"hsize equals count by {'hhid-wave' if 'wave' in household_keys else 'hhid'}",
                denominator=int(len(aligned)),
            ))

    if _has(df, "age"):
        age = df["age"].dropna()
        bad = age[(age < 0) | (age > 120)]
        if len(bad) > 0:
            issues.append(issue(
                "4. Demography",
                "age_unexpected",
                "age",
                "error",
                "Age has unexpected values",
                observed=int(len(bad)),
                expected="0 <= age <= 120",
                denominator=int(len(age)),
            ))

    if _has(df, "educat7", "educat5") and df["educat7"].notna().any() and df["educat5"].notna().any():
        expected5 = df["educat7"].replace({4: 3, 5: 4, 6: 5, 7: 5})
        mask = df["educat7"].notna() & df["educat5"].notna() & (df["educat5"] != expected5)
        if mask.any():
            issues.append(issue(
                "6. Education",
                "educat7_5_concordance",
                "educat7 educat5",
                "error",
                "Educat7 and educat5 correspondence does not hold",
                observed=int(mask.sum()),
                expected="educat5 derived from educat7",
                denominator=int((df["educat7"].notna() & df["educat5"].notna()).sum()),
            ))

    if _has(df, "educat7", "educat4") and df["educat7"].notna().any() and df["educat4"].notna().any():
        expected4 = df["educat7"].replace({2: 2, 3: 2, 4: 2, 5: 3, 6: 4, 7: 4})
        mask = df["educat7"].notna() & df["educat4"].notna() & (df["educat4"] != expected4)
        if mask.any():
            issues.append(issue(
                "6. Education",
                "educat7_4_concordance",
                "educat7 educat4",
                "error",
                "Educat7 and educat4 correspondence does not hold",
                observed=int(mask.sum()),
                expected="educat4 derived from educat7",
                denominator=int((df["educat7"].notna() & df["educat4"].notna()).sum()),
            ))

    wage_pairs = [
        ("wage_no_compen", "unitwage"),
        ("wage_no_compen_2", "unitwage_2"),
        ("wage_no_compen_year", "unitwage_year"),
        ("wage_no_compen_2_year", "unitwage_2_year"),
    ]
    for wage, unit in wage_pairs:
        if wage in df.columns and unit not in df.columns:
            issues.append(issue("8. Labour", "wage_without_unit", f"{wage} {unit}", "error", "Wage variable exists but unit variable is missing"))
        if unit in df.columns and wage not in df.columns:
            issues.append(issue("8. Labour", "unit_without_wage", f"{wage} {unit}", "error", "Unit variable exists but wage variable is missing"))

    return issues


