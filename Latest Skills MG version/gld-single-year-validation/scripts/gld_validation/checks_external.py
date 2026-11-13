from __future__ import annotations

import logging
from typing import Any

import pandas as pd

from .external import (
    ECO_DETAILS_TO_ICAT10,
    ICSE_TO_EMPSTAT,
    ISIC4_TO_ICAT10,
    ext_summary,
    fetch_ilostat,
    fetch_wdi,
    is_flagged,
    pick_closest_year,
    record_access_event,
)
from .results import Issue, issue
from .weights import MISSING, PARTIAL, WeightMissing, missing_text, partial_text, weight_series, weight_state

log = logging.getLogger(__name__)
_CHECK_EVENTS: list[dict[str, Any]] = []
_CHECK_FAILURES: dict[str, str] = {}


def reset_check_events() -> None:
    _CHECK_EVENTS.clear()
    _CHECK_FAILURES.clear()


def get_check_events() -> list[dict[str, Any]]:
    return list(_CHECK_EVENTS)


def get_check_failures() -> dict[str, str]:
    return dict(_CHECK_FAILURES)

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _w(df: pd.DataFrame) -> pd.Series:
    """Return the weight series, with no value for a blank weight, so a sum
    uses the rows with a weight only. Raise WeightMissing when the column is
    absent. A weight of 1.0 never takes the place of a missing weight
    (2026-11-04): the figure was then a count of rows with the label
    "weighted". run_external_checks drops a column that is blank in every
    row, so such a weight is missing too."""
    return weight_series(df)


EXTERNAL_MISSING = missing_text(
    "The external checks did not compare the GLD figures with the external figures.")


def _make_issue(
    check_id: str,
    variable: str,
    message: str,
    gld_value: float,
    ext_records: list[dict[str, Any]],
) -> Issue:
    return issue(
        "2. External",
        check_id,
        variable,
        "review",
        message,
        observed=round(gld_value, 4),
        expected=ext_summary(ext_records),
    )


def _collect_ext(frames: list[tuple[str, pd.DataFrame | None]], target_year: int) -> list[dict[str, Any]]:
    """Pick closest year from each external DataFrame and return a flat list of dicts."""
    records: list[dict[str, Any]] = []
    for label, df in frames:
        if df is None or df.empty:
            continue
        row = pick_closest_year(df, target_year)
        if row.empty:
            continue
        val = pd.to_numeric(row["value"].iloc[0], errors="coerce")
        if pd.isna(val):
            continue
        records.append({"source": label, "value": float(val), "year": int(row["year"].iloc[0])})
    return records


# ---------------------------------------------------------------------------
# GLD survey-side computations
# ---------------------------------------------------------------------------

def _gld_lf_size(df: pd.DataFrame) -> float | None:
    if "lstatus" not in df.columns or "age" not in df.columns:
        return None
    mask = df["lstatus"].isin([1, 2]) & df["age"].between(15, 999)
    return float((_w(df[mask])).sum())


def _gld_lfpr(df: pd.DataFrame) -> float | None:
    if "lstatus" not in df.columns or "age" not in df.columns:
        return None
    wa = df["age"].between(15, 999)
    lf = wa & df["lstatus"].isin([1, 2])
    den = float(_w(df[wa]).sum())
    if den == 0:
        return None
    return 100.0 * float(_w(df[lf]).sum()) / den


def _gld_employment(df: pd.DataFrame) -> float | None:
    if "lstatus" not in df.columns or "age" not in df.columns:
        return None
    mask = (df["lstatus"] == 1) & df["age"].between(15, 999)
    return float(_w(df[mask]).sum())


def _gld_etp(df: pd.DataFrame) -> float | None:
    if "lstatus" not in df.columns or "age" not in df.columns:
        return None
    wa  = df["age"].between(15, 999)
    emp = wa & (df["lstatus"] == 1)
    den = float(_w(df[wa]).sum())
    if den == 0:
        return None
    return 100.0 * float(_w(df[emp]).sum()) / den


def _gld_unemp_rate(df: pd.DataFrame) -> float | None:
    if "lstatus" not in df.columns or "age" not in df.columns:
        return None
    wa  = df["age"].between(15, 999)
    une = wa & (df["lstatus"] == 2)
    lf  = wa & df["lstatus"].isin([1, 2])
    den = float(_w(df[lf]).sum())
    if den == 0:
        return None
    return 100.0 * float(_w(df[une]).sum()) / den


def _gld_sector_share(df: pd.DataFrame, cat4_value: int | list[int]) -> float | None:
    """Share of employed 15+ in given industrycat4 value(s)."""
    if "industrycat4" not in df.columns or "lstatus" not in df.columns or "age" not in df.columns:
        return None
    cats = [cat4_value] if isinstance(cat4_value, int) else cat4_value
    emp = (df["lstatus"] == 1) & df["age"].between(15, 999)
    den = float(_w(df[emp]).sum())
    if den == 0:
        return None
    num = emp & df["industrycat4"].isin(cats)
    return 100.0 * float(_w(df[num]).sum()) / den


def _gld_icat10_share(df: pd.DataFrame, cat10: int) -> float | None:
    """Share of employed 15+ with industrycat10 == cat10."""
    if "industrycat10" not in df.columns or "lstatus" not in df.columns or "age" not in df.columns:
        return None
    emp = (df["lstatus"] == 1) & df["age"].between(15, 999) & df["industrycat10"].notna()
    den = float(_w(df[emp]).sum())
    if den == 0:
        return None
    num = emp & (df["industrycat10"] == cat10)
    return 100.0 * float(_w(df[num]).sum()) / den


def _gld_empstat_shares(df: pd.DataFrame) -> dict[int, float]:
    """Weighted shares of each empstat category among employed 15+ with non-missing empstat."""
    if "empstat" not in df.columns or "age" not in df.columns:
        return {}
    base = df["age"].between(15, 999) & df["empstat"].notna()
    total = float(_w(df[base]).sum())
    if total == 0:
        return {}
    shares: dict[int, float] = {}
    for cat in [1, 2, 3, 4, 5]:
        mask = base & (df["empstat"] == cat)
        shares[cat] = 100.0 * float(_w(df[mask]).sum()) / total
    return shares


def _gld_total_pop(df: pd.DataFrame) -> float | None:
    if df.empty:
        return None
    return float(_w(df).sum())


def _gld_female_share(df: pd.DataFrame) -> float | None:
    if "male" not in df.columns:
        return None
    sub = df[df["male"].isin([0, 1])]
    if sub.empty:
        return None
    den = float(_w(sub).sum())
    if den == 0:
        return None
    fem = float(_w(sub[sub["male"] == 0]).sum())
    return 100.0 * fem / den


def _gld_urban_share(df: pd.DataFrame) -> float | None:
    if "urban" not in df.columns:
        return None
    sub = df[df["urban"].isin([0, 1])]
    if sub.empty:
        return None
    den = float(_w(sub).sum())
    if den == 0:
        return None
    urb = float(_w(sub[sub["urban"] == 1]).sum())
    return 100.0 * urb / den


def _gld_age_share(df: pd.DataFrame, lo: int, hi: int) -> float | None:
    if "age" not in df.columns:
        return None
    sub = df[df["age"].notna()]
    if sub.empty:
        return None
    den = float(_w(sub).sum())
    if den == 0:
        return None
    num = float(_w(sub[sub["age"].between(lo, hi)]).sum())
    return 100.0 * num / den


def _hourly_from_unit(df: pd.DataFrame, wage_col: str, unit_col: str, hour_col: str) -> pd.Series:
    w = pd.to_numeric(df[wage_col], errors="coerce")
    u = pd.to_numeric(df[unit_col], errors="coerce")
    h = pd.to_numeric(df[hour_col], errors="coerce")
    week = pd.Series(float("nan"), index=df.index, dtype="float64")
    week = week.mask(u == 1, w * 7.0)
    week = week.mask(u == 2, w)
    week = week.mask(u == 3, w / 2.0)
    week = week.mask(u == 4, w / 8.67)
    week = week.mask(u == 5, w / 4.33)
    week = week.mask(u == 6, w / 13.0)
    week = week.mask(u == 7, w / 26.0)
    week = week.mask(u == 8, w / 52.0)
    hw = week / h
    hw = hw.mask(u == 9, w)
    return hw


def _gld_hourly_wage(df: pd.DataFrame) -> float | None:
    cols = None
    if all(c in df.columns for c in ("wage_no_compen", "unitwage", "whours")):
        cols = ("wage_no_compen", "unitwage", "whours")
    elif all(c in df.columns for c in ("wage_no_compen_year", "unitwage_year", "whours_year")):
        cols = ("wage_no_compen_year", "unitwage_year", "whours_year")
    if cols is None:
        return None
    wage_col, unit_col, hour_col = cols
    if "empstat" not in df.columns:
        return None
    sub = df[df["empstat"] == 1].copy()
    if sub.empty:
        return None
    sub["_hw"] = _hourly_from_unit(sub, wage_col, unit_col, hour_col)
    s = sub["_hw"].dropna()
    if s.empty:
        return None
    lo = float(s.quantile(0.01))
    hi = float(s.quantile(0.99))
    sub = sub[(sub["_hw"] >= lo) & (sub["_hw"] <= hi)]
    if sub.empty:
        return None
    den = float(_w(sub).sum())
    if den == 0:
        return None
    return float((sub["_hw"] * _w(sub)).sum() / den)


def _gld_monthly_wage(df: pd.DataFrame) -> float | None:
    if "wage_no_compen" in df.columns and "unitwage" in df.columns:
        wage_col, unit_col = "wage_no_compen", "unitwage"
    elif "wage_no_compen_year" in df.columns and "unitwage_year" in df.columns:
        wage_col, unit_col = "wage_no_compen_year", "unitwage_year"
    else:
        return None
    if "empstat" not in df.columns:
        return None
    sub = df[df["empstat"] == 1].copy()
    if sub.empty:
        return None
    w = pd.to_numeric(sub[wage_col], errors="coerce")
    u = pd.to_numeric(sub[unit_col], errors="coerce")
    month = pd.Series(float("nan"), index=sub.index, dtype="float64")
    month = month.mask(u == 1, w * 30.0)
    month = month.mask(u == 2, w * 4.33)
    month = month.mask(u == 3, w * 2.17)
    month = month.mask(u == 4, w * 2.0)
    month = month.mask(u == 5, w)
    month = month.mask(u == 6, w / 3.0)
    month = month.mask(u == 7, w / 6.0)
    month = month.mask(u == 8, w / 12.0)
    month = month.mask(u == 9, w * 4.33 * 40.0)
    sub["_mw"] = month
    s = sub["_mw"].dropna()
    if s.empty:
        return None
    lo = float(s.quantile(0.01))
    hi = float(s.quantile(0.99))
    sub = sub[(sub["_mw"] >= lo) & (sub["_mw"] <= hi)]
    if sub.empty:
        return None
    den = float(_w(sub).sum())
    if den == 0:
        return None
    return float((sub["_mw"] * _w(sub)).sum() / den)


# ---------------------------------------------------------------------------
# External data fetchers (return tidy DataFrames with year + value columns)
# ---------------------------------------------------------------------------

def _ilo_lf_size(country: str) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """ILO-1: EAP_TEAP_SEX_AGE_NB (thousands); ILO-2: EAP_2EAP_SEX_AGE_NB (thousands)."""
    ilo1 = fetch_ilostat("EAP_TEAP_SEX_AGE_NB", country,
                         {"CLASSIF1": "AGE_10YRBANDS_TOTAL"}, multiply=1000)
    ilo2 = fetch_ilostat("EAP_2EAP_SEX_AGE_NB", country,
                         {"CLASSIF1": "AGE_YTHADULT_YGE15"}, multiply=1000)
    return ilo1, ilo2


def _ilo_lfpr(country: str) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    ilo1 = fetch_ilostat("EAP_DWAP_SEX_AGE_RT", country,
                         {"CLASSIF1": "AGE_YTHADULT_YGE15"})
    ilo2 = fetch_ilostat("EAP_2WAP_SEX_AGE_RT", country,
                         {"CLASSIF1": "AGE_YTHADULT_YGE15"})
    return ilo1, ilo2


def _ilo_employment(country: str) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    ilo1 = fetch_ilostat("EMP_TEMP_SEX_AGE_NB", country,
                         {"CLASSIF1": "AGE_YTHADULT_YGE15"}, multiply=1000)
    ilo2 = fetch_ilostat("EMP_2EMP_SEX_AGE_NB", country,
                         {"CLASSIF1": "AGE_YTHADULT_YGE15"}, multiply=1000)
    return ilo1, ilo2


def _ilo_etp(country: str) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    ilo1 = fetch_ilostat("EMP_DWAP_SEX_AGE_RT", country,
                         {"CLASSIF1": "AGE_YTHADULT_YGE15"})
    ilo2 = fetch_ilostat("EMP_2WAP_SEX_AGE_RT", country,
                         {"CLASSIF1": "AGE_YTHADULT_YGE15"})
    return ilo1, ilo2


def _ilo_unemp(country: str) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    ilo1 = fetch_ilostat("UNE_DEAP_SEX_AGE_RT", country,
                         {"CLASSIF1": "AGE_AGGREGATE_TOTAL"})
    ilo2 = fetch_ilostat("UNE_2EAP_SEX_AGE_RT", country,
                         {"CLASSIF1": "AGE_YTHADULT_YGE15"})
    return ilo1, ilo2


def _ilo_sector(country: str, eco_code: str) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """Compute sector share (%) from ILO employment-by-activity flows."""
    def _share(raw: pd.DataFrame | None, sector_code: str) -> pd.DataFrame | None:
        if raw is None or raw.empty or "CLASSIF1" not in raw.columns:
            return None
        need = raw[raw["CLASSIF1"].isin([sector_code, "ECO_SECTOR_TOTAL"])].copy()
        if need.empty:
            return None
        grp = need.groupby(["year", "CLASSIF1"])["value"].sum().unstack("CLASSIF1")
        if sector_code not in grp.columns or "ECO_SECTOR_TOTAL" not in grp.columns:
            return None
        grp["value"] = 100.0 * grp[sector_code] / grp["ECO_SECTOR_TOTAL"]
        return grp[["value"]].reset_index().dropna(subset=["value"])

    raw1 = fetch_ilostat("EMP_TEMP_SEX_ECO_NB", country, {})
    raw2 = fetch_ilostat("EMP_2EMP_SEX_ECO_NB", country, {})
    return _share(raw1, eco_code), _share(raw2, eco_code)


def _ilo_icat10_share(country: str, cat10: int) -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """Detailed industry-category shares from ISIC-letter codes (ILO-1) and ECO_DETAILS (ILO-2)."""

    # --- ILO-1: EMP_TEMP_SEX_ECO_NB, ISIC4 letter codes ---
    def _share_isic4(raw: pd.DataFrame | None) -> pd.DataFrame | None:
        if raw is None or raw.empty or "CLASSIF1" not in raw.columns:
            return None
        raw = raw.copy()
        # Keep ISIC4_X codes + TOTAL
        raw = raw[raw["CLASSIF1"].str.startswith("ECO_ISIC4_", na=False)].copy()
        if raw.empty:
            return None
        # Map letter → industrycat10
        raw["_letter"] = raw["CLASSIF1"].str.replace("ECO_ISIC4_", "", regex=False)
        raw["_icat"] = raw["_letter"].map(ISIC4_TO_ICAT10)
        # Handle TOTAL
        total_mask = raw["CLASSIF1"] == "ECO_ISIC4_TOTAL"
        raw.loc[total_mask, "_icat"] = 99
        grp = raw.groupby(["year", "_icat"])["value"].sum().unstack("_icat")
        if cat10 not in grp.columns or 99 not in grp.columns:
            return None
        grp["value"] = 100.0 * grp[cat10] / grp[99]
        return grp[["value"]].reset_index().dropna(subset=["value"])

    # --- ILO-2: EMP_2EMP_SEX_ECO_NB, ECO_DETAILS codes ---
    def _share_details(raw: pd.DataFrame | None) -> pd.DataFrame | None:
        if raw is None or raw.empty or "CLASSIF1" not in raw.columns:
            return None
        raw = raw.copy()
        raw["_icat"] = raw["CLASSIF1"].map(ECO_DETAILS_TO_ICAT10)
        grp = raw.groupby(["year", "_icat"])["value"].sum().unstack("_icat")
        if cat10 not in grp.columns or 99 not in grp.columns:
            return None
        grp["value"] = 100.0 * grp[cat10] / grp[99]
        return grp[["value"]].reset_index().dropna(subset=["value"])

    raw1 = fetch_ilostat("EMP_TEMP_SEX_ECO_NB", country, {})
    raw2 = fetch_ilostat("EMP_2EMP_SEX_ECO_NB", country, {})
    return _share_isic4(raw1), _share_details(raw2)


def _ilo_empstat(country: str) -> dict[int, pd.DataFrame | None]:
    """Fetch ILO status-in-employment shares by GLD empstat category."""
    raw = fetch_ilostat("EMP_2EMP_AGE_STE_NB", country, {})
    result: dict[int, pd.DataFrame | None] = {cat: None for cat in [1, 2, 3, 4, 5]}
    if raw is None or raw.empty:
        return result

    # ILO stores ICSE codes in CLASSIF2; keep only ICSE-labelled series
    if "CLASSIF2" not in raw.columns:
        return result

    raw = raw[raw["CLASSIF2"].str.contains("ICSE", na=False)].copy()
    # Last character of the CLASSIF2 code identifies the ICSE category
    raw["_icse_last"] = raw["CLASSIF2"].str[-1]
    raw["empstat"]    = raw["_icse_last"].map(ICSE_TO_EMPSTAT)

    # Aggregate to year × empstat (summing in case of multiple rows)
    grp = (
        raw.groupby(["year", "empstat"])["value"]
        .sum()
        .unstack("empstat")
    )
    # total is empstat 9
    if 9 not in grp.columns:
        return result

    for cat in [1, 2, 3, 4, 5]:
        if cat not in grp.columns:
            continue
        share = (100.0 * grp[cat] / grp[9]).rename("value").reset_index().dropna(subset=["value"])
        result[cat] = share

    return result


def _wdi_closest(indicator: str, country: str, source: str, year: int) -> pd.DataFrame | None:
    df = fetch_wdi(indicator, country, source)
    if df is None or df.empty:
        return None
    row = pick_closest_year(df, year)
    return row if not row.empty else None


def _ilo_demog(country: str, flow: str, classif: str, year: int, source: str) -> pd.DataFrame | None:
    df = fetch_ilostat(flow, country, {"CLASSIF1": classif}, multiply=1000)
    if df is None or df.empty:
        return None
    row = pick_closest_year(df, year)
    if row.empty:
        return None
    row = row.copy()
    row["source"] = source
    return row


def _ilo_wage(country: str, year: int) -> pd.DataFrame | None:
    df = fetch_ilostat("EAR_HEES_SEX_OCU_NB", country, {
        "CLASSIF1": ["OCU_ISCO88_TOTAL", "OCU_ISCO08_TOTAL"],
    })
    if df is None or df.empty:
        return None
    row = pick_closest_year(df, year)
    if row.empty:
        return None
    row = row.copy()
    row["source"] = "ILO"
    return row


def _run_universe_check(df: pd.DataFrame) -> list[Issue]:
    """Emulate int_classif_universe.ado behavior for present *_isic / *_isco variables."""
    issues: list[Issue] = []

    def _load_universe(kind: str, version: str) -> pd.DataFrame | None:
        url = (
            "https://raw.githubusercontent.com/worldbank/gld/main/Support/Z%20-%20GLD%20Ecosystem%20Tools/"
            "ISIC%20ISCO%20universe%20check/utilities/"
            f"{kind}_codes.txt"
        )
        try:
            uni = pd.read_csv(url, dtype=str)
        except Exception as exc:
            log.warning("Universe download failed for %s: %s", kind, exc)
            record_access_event("GitHub", f"{kind}_codes.txt", "not_accessible", str(exc))
            return None
        if "version" not in uni.columns or "code" not in uni.columns:
            record_access_event("GitHub", f"{kind}_codes.txt", "not_accessible", "Required version/code columns are absent")
            return None
        record_access_event("GitHub", f"{kind}_codes.txt", "accessible")
        return uni[uni["version"].astype(str) == str(version)][["code"]].drop_duplicates()

    # ISIC realm
    isic_vars = [c for c in df.columns if "_isic" in c]
    if isic_vars and "isic_version" in df.columns and df["isic_version"].notna().any():
        version = str(df["isic_version"].dropna().iloc[0])
        uni = _load_universe("isic", version)
        if uni is None or uni.empty:
            _CHECK_EVENTS.append({"check_id": "isic_classification_universe", "status": "not_accessible"})
        else:
            before = len(issues)
            allowed = set(uni["code"].astype(str))
            for var in isic_vars:
                bad = df[var].dropna().astype(str)
                bad = bad[~bad.isin(allowed)]
                if len(bad) > 0:
                    freq = bad.value_counts().head(10).to_dict()
                    issues.append(issue(
                        "1. Overall",
                        "isic_code_not_in_universe",
                        var,
                        "error",
                        "ISIC code values are not in the selected ISIC universe",
                        observed=int(len(bad)),
                        expected={"version": version, "top_offenders": freq},
                        denominator=int(df[var].notna().sum()),
                    ))
            _CHECK_EVENTS.append({"check_id": "isic_classification_universe", "status": "flagged" if len(issues) > before else "passed"})

    # ISCO realm
    isco_vars = [c for c in df.columns if "_isco" in c]
    if isco_vars and "isco_version" in df.columns and df["isco_version"].notna().any():
        version = str(df["isco_version"].dropna().iloc[0])
        uni = _load_universe("isco", version)
        if uni is None or uni.empty:
            _CHECK_EVENTS.append({"check_id": "isco_classification_universe", "status": "not_accessible"})
        else:
            before = len(issues)
            allowed = set(uni["code"].astype(str))
            for var in isco_vars:
                bad = df[var].dropna().astype(str)
                bad = bad[~bad.isin(allowed)]
                if len(bad) > 0:
                    freq = bad.value_counts().head(10).to_dict()
                    issues.append(issue(
                        "1. Overall",
                        "isco_code_not_in_universe",
                        var,
                        "error",
                        "ISCO code values are not in the selected ISCO universe",
                        observed=int(len(bad)),
                        expected={"version": version, "top_offenders": freq},
                        denominator=int(df[var].notna().sum()),
                    ))
            _CHECK_EVENTS.append({"check_id": "isco_classification_universe", "status": "flagged" if len(issues) > before else "passed"})

    return issues


# ---------------------------------------------------------------------------
# Individual check runners
# ---------------------------------------------------------------------------

def _run_check(
    check_id: str,
    variable: str,
    message: str,
    gld_value: float | None,
    ext_frames: list[tuple[str, pd.DataFrame | None]],
    target_year: int,
) -> Issue | None:
    if gld_value is None:
        _CHECK_EVENTS.append({"check_id": check_id, "status": "not_applicable"})
        return None
    records = _collect_ext(ext_frames, target_year)
    if not records:
        _CHECK_EVENTS.append({"check_id": check_id, "status": "not_accessible"})
        return None
    if is_flagged(gld_value, records):
        _CHECK_EVENTS.append({"check_id": check_id, "status": "flagged"})
        return _make_issue(check_id, variable, message, gld_value, records)
    _CHECK_EVENTS.append({"check_id": check_id, "status": "passed"})
    return None


def _check_lf_size(df: pd.DataFrame, country: str, year: int) -> Issue | None:
    gld = _gld_lf_size(df)
    wdi  = fetch_wdi("SL.TLF.TOTL.IN", country, "WDI")
    ilo1, ilo2 = _ilo_lf_size(country)
    return _run_check(
        "external_lf_size", "lstatus age weight",
        "Labour force size (GLD weighted count) is outside the range of external benchmarks",
        gld,
        [("WDI", wdi), ("ILO-1", ilo1), ("ILO-2", ilo2)],
        year,
    )


def _check_lfpr(df: pd.DataFrame, country: str, year: int) -> Issue | None:
    gld = _gld_lfpr(df)
    wdi1 = fetch_wdi("SL.TLF.CACT.ZS",    country, "WDI-1")
    wdi2 = fetch_wdi("SL.TLF.CACT.NE.ZS", country, "WDI-2")
    ilo1, ilo2 = _ilo_lfpr(country)
    return _run_check(
        "external_lfpr", "lstatus age weight",
        "Labour force participation rate (GLD) is outside the range of external benchmarks",
        gld,
        [("WDI-1", wdi1), ("WDI-2", wdi2), ("ILO-1", ilo1), ("ILO-2", ilo2)],
        year,
    )


def _check_employment(df: pd.DataFrame, country: str, year: int) -> Issue | None:
    gld = _gld_employment(df)
    ilo1, ilo2 = _ilo_employment(country)
    return _run_check(
        "external_employment_count", "lstatus age weight",
        "Employment count (GLD weighted) is outside the range of external benchmarks",
        gld,
        [("ILO-1", ilo1), ("ILO-2", ilo2)],
        year,
    )


def _check_etp(df: pd.DataFrame, country: str, year: int) -> Issue | None:
    gld = _gld_etp(df)
    wdi1 = fetch_wdi("SL.EMP.TOTL.SP.ZS",    country, "WDI-1")
    wdi2 = fetch_wdi("SL.EMP.TOTL.SP.NE.ZS", country, "WDI-2")
    ilo1, ilo2 = _ilo_etp(country)
    return _run_check(
        "external_etp_ratio", "lstatus age weight",
        "Employment-to-population ratio (GLD) is outside the range of external benchmarks",
        gld,
        [("WDI-1", wdi1), ("WDI-2", wdi2), ("ILO-1", ilo1), ("ILO-2", ilo2)],
        year,
    )


def _check_unemployment(df: pd.DataFrame, country: str, year: int) -> Issue | None:
    gld = _gld_unemp_rate(df)
    wdi1 = fetch_wdi("SL.UEM.TOTL.ZS",    country, "WDI-1")
    wdi2 = fetch_wdi("SL.UEM.TOTL.NE.ZS", country, "WDI-2")
    ilo1, ilo2 = _ilo_unemp(country)
    return _run_check(
        "external_unemployment_rate", "lstatus age weight",
        "Unemployment rate (GLD) is outside the range of external benchmarks",
        gld,
        [("WDI-1", wdi1), ("WDI-2", wdi2), ("ILO-1", ilo1), ("ILO-2", ilo2)],
        year,
    )


def _check_sector_shares(df: pd.DataFrame, country: str, year: int) -> list[Issue]:
    checks = [
        ("ECO_SECTOR_AGR", [1],    "SL.AGR.EMPL.ZS", "external_agric_share",
         "Agriculture employment share (GLD) is outside external benchmarks"),
        ("ECO_SECTOR_IND", [2],    "SL.IND.EMPL.ZS", "external_industry_share",
         "Industry employment share (GLD) is outside external benchmarks"),
        ("ECO_SECTOR_SER", [3, 4], "SL.SRV.EMPL.ZS", "external_services_share",
         "Services employment share (GLD) is outside external benchmarks"),
    ]
    issues: list[Issue] = []
    for eco_code, cat4_vals, wdi_ind, check_id, msg in checks:
        gld = _gld_sector_share(df, cat4_vals)
        wdi_df  = fetch_wdi(wdi_ind, country, "WDI")
        ilo1, ilo2 = _ilo_sector(country, eco_code)
        result = _run_check(
            check_id, "industrycat4 lstatus age weight", msg,
            gld,
            [("WDI", wdi_df), ("ILO-1", ilo1), ("ILO-2", ilo2)],
            year,
        )
        if result:
            issues.append(result)
    return issues


def _check_icat10_shares(df: pd.DataFrame, country: str, year: int) -> list[Issue]:
    labels = {
        1: "Agriculture", 2: "Mining", 3: "Manufacturing",
        4: "Public Utilities", 5: "Construction", 6: "Commerce",
        7: "Transport & Communications", 8: "Financial & Business",
        9: "Public Administration", 10: "Other Services",
    }
    issues: list[Issue] = []
    for cat10, label in labels.items():
        gld_val    = _gld_icat10_share(df, cat10)
        ilo1, ilo2 = _ilo_icat10_share(country, cat10)
        result = _run_check(
            f"external_icat10_{cat10}",
            "industrycat10 lstatus age weight",
            f"Industry category share — {label} (industrycat10={cat10}) — is outside external benchmarks",
            gld_val,
            [("ILO-1", ilo1), ("ILO-2", ilo2)],
            year,
        )
        if result:
            issues.append(result)
    return issues


def _check_empstat_shares(df: pd.DataFrame, country: str, year: int) -> list[Issue]:
    labels = {1: "Paid employee", 2: "Non-paid employee", 3: "Employer",
              4: "Self-employed", 5: "Other"}
    gld_shares  = _gld_empstat_shares(df)
    ilo_by_cat  = _ilo_empstat(country)
    issues: list[Issue] = []
    for cat, label in labels.items():
        gld_val = gld_shares.get(cat)
        result  = _run_check(
            f"external_empstat_{cat}",
            "empstat age weight",
            f"Employment status share — {label} (empstat={cat}) — is outside external benchmarks",
            gld_val,
            [("ILO-1", ilo_by_cat.get(cat))],
            year,
        )
        if result:
            issues.append(result)
    return issues


def _check_demographics(df: pd.DataFrame, country: str, year: int) -> list[Issue]:
    checks = [
        (
            "external_total_population",
            "weight",
            "Total population (weighted count) is outside external benchmarks",
            _gld_total_pop(df),
            [
                ("WDI", _wdi_closest("SP.POP.TOTL", country, "WDI", year)),
                ("ILO-1", _ilo_demog(country, "POP_2POP_GEO_NB", "GEO_COV_NAT", year, "ILO-1")),
                ("ILO-2", _ilo_demog(country, "POP_2POP_SEX_AGE_NB", "AGE_10YRBANDS_TOTAL", year, "ILO-2")),
            ],
        ),
        (
            "external_female_share",
            "male weight",
            "Female share is outside external benchmarks",
            _gld_female_share(df),
            [
                ("WDI", _wdi_closest("SP.POP.TOTL.FE.ZS", country, "WDI", year)),
            ],
        ),
        (
            "external_urban_share",
            "urban weight",
            "Urban share is outside external benchmarks",
            _gld_urban_share(df),
            [
                ("WDI", _wdi_closest("SP.URB.TOTL.IN.ZS", country, "WDI", year)),
            ],
        ),
        (
            "external_children_0_14_share",
            "age weight",
            "Children share (0-14) is outside external benchmarks",
            _gld_age_share(df, 0, 14),
            [
                ("WDI", _wdi_closest("SP.POP.0014.TO.ZS", country, "WDI", year)),
            ],
        ),
        (
            "external_working_age_15_64_share",
            "age weight",
            "Working-age share (15-64) is outside external benchmarks",
            _gld_age_share(df, 15, 64),
            [
                ("WDI", _wdi_closest("SP.POP.1564.TO.ZS", country, "WDI", year)),
            ],
        ),
        (
            "external_seniors_65_plus_share",
            "age weight",
            "Seniors share (65+) is outside external benchmarks",
            _gld_age_share(df, 65, 120),
            [
                ("WDI", _wdi_closest("SP.POP.65UP.TO.ZS", country, "WDI", year)),
            ],
        ),
    ]

    out: list[Issue] = []
    for cid, var, msg, gld_val, frames in checks:
        res = _run_check(cid, var, msg, gld_val, frames, year)
        if res is not None:
            out.append(res)
    return out


def _check_external_wages(df: pd.DataFrame, country: str, year: int) -> list[Issue]:
    issues: list[Issue] = []

    # 17. Average hourly wages
    gld_hour = _gld_hourly_wage(df)
    ilo_w = _ilo_wage(country, year)
    res_hour = _run_check(
        "external_hourly_wage",
        "wage_no_compen unitwage whours empstat",
        "Average hourly wage is outside external benchmarks",
        gld_hour,
        [("ILO", ilo_w)],
        year,
    )
    if res_hour is not None:
        issues.append(res_hour)

    # 18. Average monthly wages
    gld_month = _gld_monthly_wage(df)
    res_month = _run_check(
        "external_monthly_wage",
        "wage_no_compen unitwage empstat",
        "Average monthly wage is outside external benchmarks",
        gld_month,
        [("ILO", ilo_w)],
        year,
    )
    if res_month is not None:
        issues.append(res_month)

    return issues


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def run_external_checks(df: pd.DataFrame, metadata: dict) -> list[Issue]:
    """Run all external benchmark comparisons and return Issues for flagged indicators."""
    country = metadata.get("countrycode")
    year    = metadata.get("year")
    reset_check_events()

    if not country or not year:
        log.warning("External checks skipped: countrycode or year missing from metadata.")
        return []

    try:
        year = int(year)
    except (TypeError, ValueError):
        log.warning("External checks skipped: year '%s' is not an integer.", year)
        return []

    issues: list[Issue] = []

    # The weight of the comparisons (2026-11-04). With no weight, each
    # weighted check gives no figure and records "not_applicable", and one
    # review issue says why. With a weight that is blank in some rows, the
    # figures use the rows with a weight, and one review issue gives the
    # count of the rows with a blank weight.
    state, blank = weight_state(df)
    if state == MISSING:
        issues.append(issue(
            "2. External", "external_weight_missing", "weight", "review", EXTERNAL_MISSING,
            observed=None, expected="a weight in at least one row",
            denominator=int(len(df)),
        ))
        df = df.drop(columns=["weight"], errors="ignore")
    elif state == PARTIAL:
        issues.append(issue(
            "2. External", "external_weight_partly_blank", "weight", "review",
            partial_text(blank), observed=blank, expected=0, denominator=int(len(df)),
        ))

    _checks = [
        (("external_total_population", "external_female_share", "external_urban_share",
          "external_children_0_14_share", "external_working_age_15_64_share",
          "external_seniors_65_plus_share"),
         lambda: _check_demographics(df, country, year)),
        (("external_lf_size",), lambda: [_check_lf_size(df, country, year)]),
        (("external_lfpr",), lambda: [_check_lfpr(df, country, year)]),
        (("external_employment_count",), lambda: [_check_employment(df, country, year)]),
        (("external_etp_ratio",), lambda: [_check_etp(df, country, year)]),
        (("external_unemployment_rate",), lambda: [_check_unemployment(df, country, year)]),
        (("external_agric_share", "external_industry_share", "external_services_share"),
         lambda: _check_sector_shares(df, country, year)),
        (tuple(f"external_icat10_{cat}" for cat in range(1, 11)),
         lambda: _check_icat10_shares(df, country, year)),
        (tuple(f"external_empstat_{cat}" for cat in range(1, 6)),
         lambda: _check_empstat_shares(df, country, year)),
        (("external_hourly_wage", "external_monthly_wage"),
         lambda: _check_external_wages(df, country, year)),
        # These are data-integrity checks and do not depend on external APIs.
        (("isic_classification_universe", "isco_classification_universe"),
         lambda: _run_universe_check(df)),
    ]

    for check_ids, fn in _checks:
        try:
            results = fn()
        except WeightMissing:
            # No weight: no weighted figure and no comparison. The review
            # issue external_weight_missing says so.
            for check_id in check_ids:
                _CHECK_EVENTS.append({"check_id": check_id, "status": "not_applicable"})
            continue
        except Exception as exc:
            detail = f"{type(exc).__name__}: {exc}"
            for check_id in check_ids:
                _CHECK_FAILURES[check_id] = detail
                _CHECK_EVENTS.append({"check_id": check_id, "status": "failed"})
            continue
        for result in results:
            if result is not None:
                issues.append(result)

    return issues
