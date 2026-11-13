from __future__ import annotations

import pandas as pd

from .results import Issue, issue
from .weights import MISSING, PARTIAL, WeightMissing, missing_text, partial_text, weight_state

BIVARIATE_MISSING = missing_text(
    "The checks of the weighted shares (lstatus and educat4 by age group, industrycat4 "
    "and educat4 by occup) did not run.")


def _has(df: pd.DataFrame, *cols: str) -> bool:
    return all(col in df.columns for col in cols)


def _wtd_share(df: pd.DataFrame, row_col: str, col_col: str, weight_col: str | None) -> pd.DataFrame:
    """Weighted percentage crosstab: rows=row_col, cols=col_col (0–100 scale).

    The rows with a blank weight stay out. A weight of 1.0 never takes the
    place of a missing weight (2026-11-04): with no column weight_col, the
    function raises WeightMissing."""
    if not weight_col or weight_col not in df.columns:
        raise WeightMissing(f"the column {weight_col or 'weight'} is absent")
    w = pd.to_numeric(df[weight_col], errors="coerce")
    tmp = df.assign(_w=w).dropna(subset=[row_col, col_col, "_w"])
    ct = tmp.groupby([row_col, col_col])["_w"].sum().unstack(fill_value=0.0)
    row_totals = ct.sum(axis=1)
    return ct.div(row_totals, axis=0).mul(100)


def run_bivariate_checks(df: pd.DataFrame) -> list[Issue]:
    issues: list[Issue] = []

    # The weight of the weighted shares (2026-11-04). With no weight, the
    # four checks of weighted shares do not run, and one review issue says
    # so. With a weight that is blank in some rows, the shares use the rows
    # with a weight, and one review issue gives the count of those rows.
    # That issue comes last (check round 1, 2026-11-04), so the checks CSV
    # still shows the first plausibility finding of the family.
    state, blank = weight_state(df)
    weighted = state != MISSING
    weight_note: list[Issue] = []
    if any(_has(df, *cols) for cols in (("lstatus", "age"), ("educat4", "age"),
                                         ("industrycat4", "occup"),
                                         ("occup", "educat4", "lstatus"))):
        if state == MISSING:
            issues.append(issue(
                "4. Bivariate", "bivariate_weight_missing", "weight", "review",
                BIVARIATE_MISSING, observed=None, expected="a weight in at least one row",
                denominator=int(len(df)),
            ))
        elif state == PARTIAL:
            weight_note.append(issue(
                "4. Bivariate", "bivariate_weight_partly_blank", "weight", "review",
                partial_text(blank), observed=blank, expected=0, denominator=int(len(df)),
            ))

    # ------------------------------------------------------------------ #
    # Check 2/3 – Industry cross-categories (ISIC version auto-selected)  #
    # ------------------------------------------------------------------ #
    if _has(df, "industrycat_isic", "industrycat10", "industrycat4", "isic_version"):
        sub = df.dropna(subset=["industrycat_isic", "industrycat10", "industrycat4"]).copy()
        if len(sub) > 0:
            ver_raw = df["isic_version"].dropna().iloc[0] if df["isic_version"].notna().any() else ""
            parts = str(ver_raw).split("_")
            ver = parts[1] if len(parts) > 1 else parts[0]

            sub["ind_2d"] = sub["industrycat_isic"].astype(str).str[:2]

            def _in(d2: str, lo: int, hi: int) -> bool:
                return d2.isdigit() and lo <= int(d2) <= hi

            def _correct_isic4(row: pd.Series) -> bool:
                i10, i4, d2 = row["industrycat10"], row["industrycat4"], row["ind_2d"]
                if i10 == 1  and i4 == 1: return _in(d2, 1, 3)   or d2 == "A"
                if i10 == 2  and i4 == 2: return _in(d2, 5, 9)   or d2 == "B"
                if i10 == 3  and i4 == 2: return _in(d2, 10, 33) or d2 == "C"
                if i10 == 4  and i4 == 2: return _in(d2, 35, 39) or d2 in ("D", "E")
                if i10 == 5  and i4 == 2: return _in(d2, 41, 43) or d2 == "F"
                if i10 == 6  and i4 == 3: return _in(d2, 45, 47) or _in(d2, 55, 56) or d2 in ("G", "I")
                if i10 == 7  and i4 == 3: return _in(d2, 49, 53) or _in(d2, 58, 63) or d2 in ("H", "J")
                if i10 == 8  and i4 == 3: return _in(d2, 64, 82) or d2 in ("K", "L", "M", "N")
                if i10 == 9  and i4 == 3: return d2 == "84" or d2 == "O"
                if i10 == 10 and i4 == 4: return _in(d2, 85, 99) or d2 in ("P", "Q", "R", "S", "T", "U")
                return False

            def _correct_isic3(row: pd.Series) -> bool:
                i10, i4, d2 = row["industrycat10"], row["industrycat4"], row["ind_2d"]
                if i10 == 1  and i4 == 1: return _in(d2, 1, 5)   or d2 in ("A", "B")
                if i10 == 2  and i4 == 2: return _in(d2, 10, 14) or d2 == "C"
                if i10 == 3  and i4 == 2: return _in(d2, 15, 37) or d2 == "D"
                if i10 == 4  and i4 == 2: return _in(d2, 40, 41) or d2 == "E"
                if i10 == 5  and i4 == 2: return d2 == "45"       or d2 == "F"
                if i10 == 6  and i4 == 3: return _in(d2, 50, 55) or d2 in ("G", "H")
                if i10 == 7  and i4 == 3: return _in(d2, 60, 64) or d2 == "I"
                if i10 == 8  and i4 == 3: return _in(d2, 65, 74) or d2 in ("J", "K")
                if i10 == 9  and i4 == 3: return d2 == "75"       or d2 == "L"
                if i10 == 10 and i4 == 4: return _in(d2, 80, 99) or d2 in ("M", "N", "O", "P", "Q")
                return False

            if ver == "4":
                sub["_correct"] = sub.apply(_correct_isic4, axis=1)
            elif ver in ("3", "3.1"):
                sub["_correct"] = sub.apply(_correct_isic3, axis=1)
            else:
                sub = pd.DataFrame()

            if len(sub) > 0 and "_correct" in sub.columns:
                n_bad = int((~sub["_correct"]).sum())
                if n_bad > 0:
                    issues.append(issue(
                        "4. Bivariate",
                        "industry_crosscat_inconsistency",
                        "industrycat_isic industrycat10 industrycat4",
                        "error",
                        "Industry cross-category variables are inconsistent with ISIC code",
                        observed=n_bad,
                        expected="consistent ISIC/industrycat10/industrycat4 mapping",
                        denominator=len(sub),
                    ))

    # ------------------------------------------------------------------ #
    # Check 4 – Occupation cross-categories                               #
    # ------------------------------------------------------------------ #
    if _has(df, "occup_isco", "occup_skill", "occup", "isco_version"):
        sub = df.dropna(subset=["occup_isco", "occup_skill", "occup"]).copy()
        if len(sub) > 0:
            ver_raw = df["isco_version"].dropna().iloc[0] if df["isco_version"].notna().any() else ""
            parts = str(ver_raw).split("_")
            ver = parts[1] if len(parts) > 1 else parts[0]

            if ver in ("1988", "2008"):
                # occup → (occup_skill, expected first digit)
                isco_map: dict[int, tuple[int | None, str]] = {
                    10: (None, "0"),
                    1:  (3,    "1"),
                    2:  (3,    "2"),
                    3:  (3,    "3"),
                    4:  (2,    "4"),
                    5:  (2,    "5"),
                    6:  (2,    "6"),
                    7:  (2,    "7"),
                    8:  (2,    "8"),
                    9:  (1,    "9"),
                }

                sub["occ_1d"] = sub["occup_isco"].astype(str).str[:1]

                def _correct_isco(row: pd.Series) -> bool:
                    occ = row["occup"]
                    if occ not in isco_map:
                        return False
                    exp_skill, exp_1d = isco_map[occ]
                    if row["occ_1d"] != exp_1d:
                        return False
                    if exp_skill is not None and row["occup_skill"] != exp_skill:
                        return False
                    return True

                sub["_correct"] = sub.apply(_correct_isco, axis=1)
                n_bad = int((~sub["_correct"]).sum())
                if n_bad > 0:
                    issues.append(issue(
                        "4. Bivariate",
                        "occupation_crosscat_inconsistency",
                        "occup_isco occup occup_skill",
                        "error",
                        "Occupation cross-category variables are inconsistent with ISCO code",
                        observed=n_bad,
                        expected="consistent ISCO/occup/occup_skill mapping",
                        denominator=len(sub),
                    ))

    # ------------------------------------------------------------------ #
    # Checks 5/6 – lstatus × empstat                                      #
    # ------------------------------------------------------------------ #
    if _has(df, "lstatus", "empstat"):
        emp_missing = int(((df["lstatus"] == 1) & df["empstat"].isna()).sum())
        if emp_missing > 0:
            issues.append(issue(
                "4. Bivariate",
                "employed_missing_empstat",
                "lstatus empstat",
                "review",
                "Employed individuals (lstatus==1) should have a non-missing empstat",
                observed=emp_missing,
                expected="empstat present for all employed",
                denominator=int((df["lstatus"] == 1).sum()),
            ))

        non_emp_has = int((df["lstatus"].isin([2, 3]) & df["empstat"].notna()).sum())
        if non_emp_has > 0:
            issues.append(issue(
                "4. Bivariate",
                "nonemployed_has_empstat",
                "lstatus empstat",
                "review",
                "Unemployed/NLF individuals (lstatus 2 or 3) should have missing empstat",
                observed=non_emp_has,
                expected="empstat absent for unemployed and NLF",
                denominator=int(df["lstatus"].isin([2, 3]).sum()),
            ))

    # ------------------------------------------------------------------ #
    # Checks 7-12 – lstatus × age                                         #
    # ------------------------------------------------------------------ #
    if _has(df, "lstatus", "age") and weighted:
        sub = df.dropna(subset=["age"]).copy()
        sub["age_grp"] = pd.cut(
            sub["age"],
            bins=[-1, 14, 24, 54, 70, 120],
            labels=[1, 2, 3, 4, 5],
        ).astype("Int64")

        w_col = "weight" if "weight" in df.columns else None
        pct = _wtd_share(sub, "age_grp", "lstatus", w_col)

        def _nlf(grp: int) -> float:
            return float(pct.loc[grp, 3]) if (grp in pct.index and 3 in pct.columns) else 0.0

        def _lf(grp: int) -> float:
            emp   = float(pct.loc[grp, 1]) if (grp in pct.index and 1 in pct.columns) else 0.0
            unemp = float(pct.loc[grp, 2]) if (grp in pct.index and 2 in pct.columns) else 0.0
            return emp + unemp

        # 7. Children (0-14): >=90% non-LF
        if 1 in pct.index:
            val = _nlf(1)
            if val < 90:
                issues.append(issue(
                    "4. Bivariate", "children_lf_share_high", "lstatus age", "review",
                    "Children (age 0-14) should have >=90% non-LF",
                    observed=round(val, 2), expected=">=90%",
                ))

        # 8. Youth (15-24): >=50% non-LF
        if 2 in pct.index:
            val = _nlf(2)
            if val < 50:
                issues.append(issue(
                    "4. Bivariate", "youth_lf_share_high", "lstatus age", "review",
                    "Youth (age 15-24) should have >=50% non-LF",
                    observed=round(val, 2), expected=">=50%",
                ))

        # 9. Adults (25-54): >=50% in LF
        if 3 in pct.index:
            val = _lf(3)
            if val < 50:
                issues.append(issue(
                    "4. Bivariate", "adults_lf_share_low", "lstatus age", "review",
                    "Adults (age 25-54) should have >=50% in LF",
                    observed=round(val, 2), expected=">=50%",
                ))

        # 10. Seniors (55-70): higher non-LF share than adults
        if 3 in pct.index and 4 in pct.index:
            nlf_adult  = _nlf(3)
            nlf_senior = _nlf(4)
            if nlf_senior <= nlf_adult:
                issues.append(issue(
                    "4. Bivariate", "senior_lf_not_lower_than_adult", "lstatus age", "review",
                    "Seniors (age 55-70) should have lower LF participation than adults (25-54)",
                    observed=round(nlf_senior, 2), expected=f">{round(nlf_adult, 2)}%",
                ))

        # 11. Retirees (71-120): >=80% non-LF
        if 5 in pct.index:
            val = _nlf(5)
            if val < 80:
                issues.append(issue(
                    "4. Bivariate", "retirees_lf_share_high", "lstatus age", "review",
                    "Retirees (age 71-120) should have >=80% non-LF",
                    observed=round(val, 2), expected=">=80%",
                ))

        # 12. All lstatus groups should be non-zero for working-age (15-70)
        age_labels = {2: "Youth (15-24)", 3: "Adults (25-54)", 4: "Seniors (55-70)"}
        stat_labels = {1: "employed", 2: "unemployed", 3: "non-LF"}
        for grp in [2, 3, 4]:
            if grp in pct.index:
                for stat in [1, 2, 3]:
                    val = float(pct.loc[grp, stat]) if stat in pct.columns else 0.0
                    if val == 0.0:
                        issues.append(issue(
                            "4. Bivariate", "zero_lstatus_group_working_age", "lstatus age", "review",
                            f"{age_labels[grp]}: share of {stat_labels[stat]} is 0% — all lstatus groups should be present",
                            observed=0.0, expected=">0%",
                        ))

    # ------------------------------------------------------------------ #
    # Checks 13-15 – Education × age                                       #
    # ------------------------------------------------------------------ #
    if _has(df, "educat4", "age") and weighted:
        sub = df.dropna(subset=["age", "educat4"]).copy()
        sub["age_grp"] = pd.cut(
            sub["age"],
            bins=[-1, 14, 24, 54, 70, 120],
            labels=[1, 2, 3, 4, 5],
        ).astype("Int64")

        w_col = "weight" if "weight" in df.columns else None
        pct = _wtd_share(sub, "age_grp", "educat4", w_col)

        def _se(grp: int, cat: int) -> float:
            return float(pct.loc[grp, cat]) if (grp in pct.index and cat in pct.columns) else 0.0

        cat_labels = {1: "no-education", 2: "primary", 3: "secondary", 4: "post-secondary"}
        age_labels_edu = {2: "Youth (15-24)", 3: "Adults (25-54)", 4: "Seniors (55-70)"}

        # 13. Children (0-14): >=90% no-ed + primary
        if 1 in pct.index:
            val = _se(1, 1) + _se(1, 2)
            if val < 90:
                issues.append(issue(
                    "4. Bivariate", "children_educ_above_primary", "educat4 age", "review",
                    "Children (age 0-14) should have >=90% no-education or primary",
                    observed=round(val, 2), expected=">=90%",
                ))

        # 14. Youth+ (15-70): all four education levels should be non-zero
        for grp in [2, 3, 4]:
            if grp in pct.index:
                for cat in [1, 2, 3, 4]:
                    if _se(grp, cat) == 0.0:
                        issues.append(issue(
                            "4. Bivariate", "zero_education_level_for_age_group", "educat4 age", "review",
                            f"{age_labels_edu[grp]}: share of {cat_labels[cat]} is 0% — all education levels should be present",
                            observed=0.0, expected=">0%",
                        ))

        # 15. No single education level should be 100% for any age group
        for grp in pct.index:
            for cat in [1, 2, 3, 4]:
                if _se(int(grp), cat) >= 100.0:
                    issues.append(issue(
                        "4. Bivariate", "education_level_fully_dominant", "educat4 age", "review",
                        f"Education level '{cat_labels[cat]}' accounts for 100% of an age group — no level should be exclusive",
                        observed=100.0, expected="<100%",
                    ))

    # ------------------------------------------------------------------ #
    # Checks 16-27, 29-30 – Industry × occupation                         #
    # ------------------------------------------------------------------ #
    if _has(df, "industrycat4", "occup") and weighted:
        sub = df.dropna(subset=["industrycat4", "occup"]).copy()
        w_col = "weight" if "weight" in df.columns else None
        pct = _wtd_share(sub, "occup", "industrycat4", w_col)

        def s(occ: int, cat: int) -> float | None:
            if occ in pct.index and cat in pct.columns:
                return float(pct.loc[occ, cat])
            return None

        def _serv2(occ: int) -> float | None:
            a = s(occ, 1) or 0.0
            i = s(occ, 2) or 0.0
            sv = s(occ, 3) or 0.0
            denom = a + i + sv
            return 100.0 * sv / denom if denom > 0 else None

        def _ind2(occ: int) -> float | None:
            a = s(occ, 1) or 0.0
            i = s(occ, 2) or 0.0
            sv = s(occ, 3) or 0.0
            denom = a + i + sv
            return 100.0 * i / denom if denom > 0 else None

        def _flag7(occ: int, val: float | None, low: float, high: float, check_id: str, msg: str) -> None:
            if val is None:
                return
            if not (low <= val <= high):
                issues.append(issue(
                    "4. Bivariate", check_id, "occup industrycat4", "review", msg,
                    observed=round(val, 2), expected=f"{low}–{high}%",
                ))

        # 16. Managers: agriculture <20%
        _flag7(1, s(1, 1),    0, 20,  "mgr_agric_share_high",      "Managers should not be prevalent in agriculture (<20%)")
        # 17. Professionals: agriculture <10%
        _flag7(2, s(2, 1),    0, 10,  "prof_agric_share_high",      "Professionals should be low in agriculture (<10%)")
        # 18. Professionals: services >60%
        _flag7(2, _serv2(2), 60, 100, "prof_services_share_low",    "Professionals should be mainly in services (>60%)")
        # 19. Technicians: agriculture <10%
        _flag7(3, s(3, 1),    0, 10,  "tech_agric_share_high",      "Technicians should be low in agriculture (<10%)")
        # 20. Clerks: agriculture <10%
        _flag7(4, s(4, 1),    0, 10,  "clerk_agric_share_high",     "Clerks should be low in agriculture (<10%)")
        # 21. Clerks: services >60%
        _flag7(4, _serv2(4), 60, 100, "clerk_services_share_low",   "Clerks should be mainly in services (>60%)")
        # 22. Service & market workers: agriculture <10%
        _flag7(5, s(5, 1),    0, 10,  "service_agric_share_high",   "Service and market workers should be low in agriculture (<10%)")
        # 23. Service & market workers: services >80%
        _flag7(5, _serv2(5), 80, 100, "service_services_share_low", "Service and market workers should be almost exclusively in services (>80%)")
        # 24. Skilled agricultural workers: agriculture >80%
        _flag7(6, s(6, 1),   80, 100, "skilled_agric_share_low",    "Skilled agricultural workers should be almost exclusively in agriculture (>80%)")
        # 25. Craft workers: agriculture <10%
        _flag7(7, s(7, 1),    0, 10,  "craft_agric_share_high",     "Craft workers should be low in agriculture (<10%)")
        # 26. Craft workers: industry >60%
        _flag7(7, _ind2(7),  60, 100, "craft_industry_share_low",   "Craft workers should be mainly in industry (>60%)")
        # 27. Machine operators: agriculture <10%
        _flag7(8, s(8, 1),    0, 10,  "machop_agric_share_high",    "Machine operators should be low in agriculture (<10%)")

        # 29. No single industry category should be 100% for any occupation
        for occ in pct.index:
            for cat in [1, 2, 3, 4]:
                val = s(int(occ), cat)
                if val is not None and val >= 100.0:
                    issues.append(issue(
                        "4. Bivariate", "industry_cat_exclusive_for_occup", "occup industrycat4", "review",
                        f"For occup={occ}, industrycat4={cat} accounts for 100% — no industry should be exclusive",
                        observed=100.0, expected="<100%",
                    ))

        # 30. For each occupation, no industry category should be 0%
        for occ in pct.index:
            for cat in [1, 2, 3, 4]:
                val = s(int(occ), cat)
                if val is not None and val == 0.0:
                    issues.append(issue(
                        "4. Bivariate", "industry_cat_zero_for_occup", "occup industrycat4", "review",
                        f"For occup={occ}, industrycat4={cat} has 0% share — all industry categories should be present",
                        observed=0.0, expected=">0%",
                    ))

    # ------------------------------------------------------------------ #
    # Checks 31-36 – Occupation × education (among employed only)         #
    # ------------------------------------------------------------------ #
    if _has(df, "occup", "educat4", "lstatus") and weighted:
        sub = df[df["lstatus"] == 1].dropna(subset=["occup", "educat4"]).copy()
        if len(sub) > 0:
            w_col = "weight" if "weight" in df.columns else None
            pct = _wtd_share(sub, "occup", "educat4", w_col)

            def se(occ: int, cat: int) -> float | None:
                if occ in pct.index and cat in pct.columns:
                    return float(pct.loc[occ, cat])
                return None

            def _flag8(occ: int, val: float | None, low: float, high: float, check_id: str, msg: str) -> None:
                if val is None:
                    return
                if not (low <= val <= high):
                    issues.append(issue(
                        "4. Bivariate", check_id, "occup educat4", "review", msg,
                        observed=round(val, 2), expected=f"{low}–{high}%",
                    ))

            # 31. Professionals: no-education <10%
            _flag8(2, se(2, 1),  0, 10,  "prof_no_edu_high",      "Professionals with no education should be low (<10%)")
            # 32. Professionals: post-secondary >60%
            _flag8(2, se(2, 4), 60, 100, "prof_postsec_low",       "Professionals should mainly have post-secondary education (>60%)")
            # 33. Technicians: no-education <10%
            _flag8(3, se(3, 1),  0, 10,  "tech_no_edu_high",       "Technicians with no education should be low (<10%)")
            # 34. Clerks: no-education <10%
            _flag8(4, se(4, 1),  0, 10,  "clerk_no_edu_high",      "Clerks with no education should be low (<10%)")
            # 35. Machine operators: post-secondary <20%
            _flag8(8, se(8, 4),  0, 20,  "machop_postsec_high",    "Machine operators with post-secondary should not be prevalent (<20%)")
            # 36. Elementary occupations: post-secondary <10%
            _flag8(9, se(9, 4),  0, 10,  "elementary_postsec_high","Elementary occupations with post-secondary should be low (<10%)")

    # ------------------------------------------------------------------ #
    # Demography checks                                                    #
    # ------------------------------------------------------------------ #

    # Male/female ratio: male share should be between 45% and 55%
    if _has(df, "male"):
        valid = df["male"].dropna()
        if len(valid) > 0:
            male_share = float(valid.mean() * 100)
            if not (45.0 <= male_share <= 55.0):
                issues.append(issue(
                    "4. Bivariate",
                    "sex_ratio_out_of_range",
                    "male",
                    "review",
                    "Male share is outside the expected 45–55% range",
                    observed=round(male_share, 2),
                    expected="45–55%",
                    denominator=int(len(valid)),
                ))

    # Married population (marital==1) should be >=95% aged 15+
    if _has(df, "marital", "age"):
        married = df[df["marital"] == 1].dropna(subset=["age"])
        if len(married) > 0:
            share_15plus = float((married["age"] >= 15).mean() * 100)
            if share_15plus < 95.0:
                issues.append(issue(
                    "4. Bivariate",
                    "married_below_age_15",
                    "marital age",
                    "review",
                    "Married population (marital==1) should be >=95% aged 15 or older",
                    observed=round(share_15plus, 2),
                    expected=">=95%",
                    denominator=int(len(married)),
                ))

    # Widowed population (marital==5) should be >=60% aged 50+
    if _has(df, "marital", "age"):
        widowed = df[df["marital"] == 5].dropna(subset=["age"])
        if len(widowed) > 0:
            share_50plus = float((widowed["age"] >= 50).mean() * 100)
            if share_50plus < 60.0:
                issues.append(issue(
                    "4. Bivariate",
                    "widowed_below_age_50",
                    "marital age",
                    "review",
                    "Widowed population (marital==5) should be >=60% aged 50 or older",
                    observed=round(share_50plus, 2),
                    expected=">=60%",
                    denominator=int(len(widowed)),
                ))

    # Mean age of never-married (marital==2) should be less than mean age of married (marital==1)
    if _has(df, "marital", "age"):
        never_married = df[df["marital"] == 2].dropna(subset=["age"])
        married       = df[df["marital"] == 1].dropna(subset=["age"])
        if len(never_married) > 0 and len(married) > 0:
            mean_never = float(never_married["age"].mean())
            mean_marr  = float(married["age"].mean())
            if mean_never >= mean_marr:
                issues.append(issue(
                    "4. Bivariate",
                    "never_married_older_than_married",
                    "marital age",
                    "review",
                    "Mean age of never-married (marital==2) should be lower than mean age of married (marital==1)",
                    observed=round(mean_never, 2),
                    expected=f"<{round(mean_marr, 2)} (mean age of married)",
                ))

    return issues + weight_note
