from __future__ import annotations

import io
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable

import pandas as pd
import requests

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ILOSTAT_REST = "https://sdmx.ilo.org/rest/data"
WDI_REST     = "https://api.worldbank.org/v2/country"
_TIMEOUT     = 60  # seconds
_ACCESS_EVENTS: list[dict[str, str]] = []


def reset_access_events() -> None:
    _ACCESS_EVENTS.clear()


def get_access_events() -> list[dict[str, str]]:
    return list(_ACCESS_EVENTS)


def _access(source: str, series: str, status: str, detail: str = "") -> None:
    _ACCESS_EVENTS.append({
        "source": source,
        "series": series,
        "status": status,
        "detail": detail,
    })


def record_access_event(source: str, series: str, status: str, detail: str = "") -> None:
    _access(source, series, status, detail)

# SDMX key template per ILOSTAT dataflow.
# {c} = ISO3 country code; remaining positions use positional wildcards.
# Standard 4-dim flows:  REF_AREA . SEX . CLASSIF1 . FREQUENCY
# EMP_2EMP_AGE_STE_NB :  REF_AREA . AGE . CLASSIF1 . CLASSIF2 . FREQUENCY
_ILOSTAT_KEYS: dict[str, str] = {
    "EAP_TEAP_SEX_AGE_NB":  "{c}.SEX_T..A",
    "EAP_2EAP_SEX_AGE_NB":  "{c}.SEX_T..A",
    "EAP_DWAP_SEX_AGE_RT":  "{c}.SEX_T..A",
    "EAP_2WAP_SEX_AGE_RT":  "{c}.SEX_T..A",
    "EMP_TEMP_SEX_AGE_NB":  "{c}.SEX_T..A",
    "EMP_2EMP_SEX_AGE_NB":  "{c}.SEX_T..A",
    "EMP_DWAP_SEX_AGE_RT":  "{c}.SEX_T..A",
    "EMP_2WAP_SEX_AGE_RT":  "{c}.SEX_T..A",
    "UNE_DEAP_SEX_AGE_RT":  "{c}.SEX_T..A",
    "UNE_2EAP_SEX_AGE_RT":  "{c}.SEX_T..A",
    "EMP_TEMP_SEX_ECO_NB":  "{c}.SEX_T..A",
    "EMP_2EMP_SEX_ECO_NB":  "{c}.SEX_T..A",
    "EMP_2EMP_AGE_STE_NB":  "{c}.AGE_YTHADULT_YGE15...A",
    "POP_2POP_GEO_NB":      "{c}.SEX_T..A",
    "POP_2POP_SEX_AGE_NB":  "{c}.SEX_T..A",
    "EAR_HEES_SEX_OCU_NB":  "{c}.SEX_T..A",
}

# ISIC4 section letter → GLD industrycat10 value
ISIC4_TO_ICAT10: dict[str, int] = {
    "A": 1,
    "B": 2,
    "C": 3,
    "D": 4, "E": 4,
    "F": 5,
    "G": 6, "I": 6,
    "H": 7, "J": 7,
    "K": 8, "L": 8, "M": 8, "N": 8,
    "O": 9,
    "P": 10, "Q": 10, "R": 10, "S": 10, "T": 10, "U": 10,
}

# ECO_DETAILS codes (EMP_2EMP_SEX_ECO_NB) → GLD industrycat10 value
ECO_DETAILS_TO_ICAT10: dict[str, int] = {
    "ECO_DETAILS_A":    1,
    "ECO_DETAILS_B":    2,
    "ECO_DETAILS_C":    3,
    "ECO_DETAILS_DE":   4,
    "ECO_DETAILS_F":    5,
    "ECO_DETAILS_G":    6, "ECO_DETAILS_I":    6,
    "ECO_DETAILS_HJ":   7,
    "ECO_DETAILS_K":    8, "ECO_DETAILS_LMN":  8,
    "ECO_DETAILS_O":    9,
    "ECO_DETAILS_P":    10, "ECO_DETAILS_Q":   10, "ECO_DETAILS_RSTU": 10,
    "ECO_DETAILS_TOTAL": 99,
}

# ICSE93 last-character → GLD empstat value (9 = total, to be dropped)
ICSE_TO_EMPSTAT: dict[str, int] = {
    "1": 1,   # Employees      → Paid employee
    "5": 2,   # Family workers → Non-paid employee
    "2": 3,   # Employers      → Employer
    "3": 4,   # Own-account    → Self-employed
    "4": 5,   # Cooperative    → Other
    "6": 5,   # Other          → Other
    "L": 9,   # Total
}


# ---------------------------------------------------------------------------
# Legacy helpers (preserved)
# ---------------------------------------------------------------------------

@dataclass
class YearChoice:
    target_year: int
    selected_year: int | None
    available_years: list[int]
    rule: str = "closest_absolute_distance_earliest_tie"


def choose_closest_year(target_year: int, available_years: Iterable[int]) -> YearChoice:
    years = sorted({int(y) for y in available_years if y is not None})
    if not years:
        return YearChoice(target_year=target_year, selected_year=None, available_years=[])
    selected = sorted(years, key=lambda y: (abs(y - target_year), y))[0]
    return YearChoice(target_year=target_year, selected_year=selected, available_years=years)


def utc_pull_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def wdi_url(country: str, indicator: str) -> str:
    return f"{WDI_REST}/{country}/indicator/{indicator}?format=json&per_page=20000"


# ---------------------------------------------------------------------------
# Core fetch helpers
# ---------------------------------------------------------------------------

def fetch_ilostat(
    dataflow: str,
    country: str,
    filters: dict[str, Any],
    multiply: float = 1.0,
    start_period: int = 1990,
) -> pd.DataFrame | None:
    """Fetch an ILOSTAT SDMX-CSV series and return a tidy DataFrame.

    Parameters
    ----------
    dataflow:
        ILOSTAT dataflow ID, e.g. ``"EAP_TEAP_SEX_AGE_NB"``.
    country:
        ISO3 country code, e.g. ``"IND"``.
    filters:
        Dimension code → value(s) to keep *after* download.
        E.g. ``{"CLASSIF1": "AGE_YTHADULT_YGE15"}``.
        Values can be a single string or a list of strings.
    multiply:
        Scalar applied to ``OBS_VALUE`` (use ``1000`` for thousands → units).
    start_period:
        Earliest year to retrieve.

    Returns
    -------
    DataFrame with columns [``year``, ``value``, …all dimension columns] or
    ``None`` if the request fails or returns no usable rows.
    """
    key_template = _ILOSTAT_KEYS.get(dataflow)
    if key_template is None:
        log.warning("No SDMX key template defined for dataflow %s", dataflow)
        _access("ILOSTAT", dataflow, "not_accessible", "No SDMX key template is configured")
        return None

    key = key_template.format(c=country)
    url = (
        f"{ILOSTAT_REST}/ILO,{dataflow},1.0/{key}"
        f"?format=csv&startPeriod={start_period}"
    )
    try:
        resp = requests.get(url, timeout=_TIMEOUT)
        if resp.status_code != 200:
            log.warning("ILOSTAT %s HTTP %s", dataflow, resp.status_code)
            _access("ILOSTAT", dataflow, "not_accessible", f"HTTP {resp.status_code}")
            return None
        df = pd.read_csv(io.StringIO(resp.text), dtype=str)
    except Exception as exc:
        log.warning("ILOSTAT fetch failed for %s: %s", dataflow, exc)
        _access("ILOSTAT", dataflow, "not_accessible", str(exc))
        return None

    # Normalise column names: strip ":Label" suffix
    df.columns = [c.split(":")[0].strip() for c in df.columns]

    # Apply caller-supplied dimension filters
    for dim, val in filters.items():
        if dim not in df.columns:
            continue
        if isinstance(val, list):
            df = df[df[dim].isin(val)]
        else:
            df = df[df[dim] == val]

    if df.empty:
        _access("ILOSTAT", dataflow, "not_accessible", "No rows matched the requested dimensions")
        return None

    # Rename standard observation columns
    renames = {}
    if "TIME_PERIOD" in df.columns:
        renames["TIME_PERIOD"] = "year"
    if "OBS_VALUE" in df.columns:
        renames["OBS_VALUE"] = "value"
    df = df.rename(columns=renames)

    df["year"]  = pd.to_numeric(df.get("year"),  errors="coerce")
    df["value"] = pd.to_numeric(df.get("value"), errors="coerce")
    df = df.dropna(subset=["year", "value"])
    if df.empty:
        _access("ILOSTAT", dataflow, "not_accessible", "No usable observations")
        return None

    df["value"] = df["value"] * multiply
    _access("ILOSTAT", dataflow, "accessible")
    return df


def fetch_wdi(
    indicator: str,
    country: str,
    source_label: str,
) -> pd.DataFrame | None:
    """Fetch a WDI indicator and return a tidy DataFrame.

    Returns DataFrame with columns [``year``, ``value``, ``countrycode``,
    ``source``] or ``None`` on failure.
    """
    url = wdi_url(country, indicator)
    try:
        resp = requests.get(url, timeout=_TIMEOUT)
        if resp.status_code != 200:
            log.warning("WDI %s/%s HTTP %s", country, indicator, resp.status_code)
            _access("WDI", indicator, "not_accessible", f"HTTP {resp.status_code}")
            return None
        payload = resp.json()
        if len(payload) < 2 or not payload[1]:
            _access("WDI", indicator, "not_accessible", "No observations returned")
            return None
        rows = [
            {"year": int(r["date"]), "value": r["value"]}
            for r in payload[1]
            if r.get("value") is not None
        ]
        if not rows:
            _access("WDI", indicator, "not_accessible", "No non-missing observations returned")
            return None
        df = pd.DataFrame(rows)
        df["countrycode"] = country
        df["source"]      = source_label
        _access("WDI", indicator, "accessible")
        return df
    except Exception as exc:
        log.warning("WDI fetch failed for %s/%s: %s", country, indicator, exc)
        _access("WDI", indicator, "not_accessible", str(exc))
        return None


# ---------------------------------------------------------------------------
# Year selection and bound helpers
# ---------------------------------------------------------------------------

def pick_closest_year(df: pd.DataFrame, target_year: int, year_col: str = "year") -> pd.DataFrame:
    """Return the row(s) in *df* whose year is closest to *target_year*.

    Ties are broken by keeping the *earlier* year (matching Stata logic).
    """
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.copy()
    df["_diff"] = (df[year_col] - target_year).abs()
    min_diff = df["_diff"].min()
    candidates = df[df["_diff"] == min_diff]
    best_year  = candidates[year_col].min()
    return df[df[year_col] == best_year].drop(columns=["_diff"])


def add_bounds(df: pd.DataFrame, pct: float = 0.05) -> pd.DataFrame:
    """Add ``ub`` (upper bound) and ``lb`` (lower bound) columns to *df*."""
    df = df.copy()
    df["ub"] = (1 + pct) * df["value"]
    df["lb"] = (1 - pct) * df["value"]
    return df


def standardize_external(
    df: pd.DataFrame,
    source_label: str,
    country: str,
    target_year: int,
    multiply: float = 1.0,
) -> pd.DataFrame | None:
    """Pick the closest year row, apply bounds, and add metadata columns.

    Returns a one-row DataFrame with columns
    [year, value, ub, lb, countrycode, source] or ``None``.
    """
    if df is None or df.empty:
        return None
    if multiply != 1.0:
        df = df.copy()
        df["value"] = df["value"] * multiply
    row = pick_closest_year(df, target_year)
    if row.empty:
        return None
    row = row.iloc[[0]].copy()
    row["source"]      = source_label
    row["countrycode"] = country
    return add_bounds(row)[["year", "value", "ub", "lb", "countrycode", "source"]]


# ---------------------------------------------------------------------------
# Flag logic (mirrors Stata B2.04 logic)
# ---------------------------------------------------------------------------

def is_flagged(gld_value: float, ext_records: list[dict[str, float]]) -> bool:
    """Return True if the GLD ±5% band does not overlap with the mean external ±5% band.

    Replicates::

        flag = 1 if source == "GLD" & (lb_GLD >= meanub_ext | ub_GLD <= meanlb_ext)
    """
    if not ext_records:
        return False
    ext_values = [r["value"] for r in ext_records if r.get("value") is not None]
    if not ext_values:
        return False
    mean_ext = sum(ext_values) / len(ext_values)
    gld_lb   = 0.95 * gld_value
    gld_ub   = 1.05 * gld_value
    ext_meanub = 1.05 * mean_ext
    ext_meanlb = 0.95 * mean_ext
    return (gld_lb >= ext_meanub) or (gld_ub <= ext_meanlb)


def ext_summary(ext_records: list[dict[str, float]]) -> dict[str, Any]:
    """Return a compact summary of external reference values for Issue.expected."""
    return {
        r["source"]: {"value": round(r["value"], 4), "year": r.get("year")}
        for r in ext_records
        if r.get("value") is not None
    }
