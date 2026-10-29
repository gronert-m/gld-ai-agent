"""The benchmark rates of a survey from the WDI and ILOSTAT APIs.

The fetch reads the published rates for the country and the year of
the survey and saves them in benchmarks.json, in the survey's durable
Work/harmonization folder. The owner approved the benchmark block on
2026-09-23 through a GEO 2024 mock; design note section 7.2 records
the approved shape.

This module moved from Codes/harmonization to Codes/benchmarks on the
harmonization-2 branch (2026-09-25). That branch removed the variable
cards, so the parts that attached the rates to a card (attach_benchmark,
sweep_section, attach_if_declared, ours_numbers, the allow-list gate of
the card block) and the billable report extraction were removed. The
fetch, the row table, the cache and the fetch CLI stay. The cache path
did not change, so a cache that an earlier run saved stays valid.

The rules this module enforces:

* A missing source is an honest hole. It stays None in the cache,
  never a zero.
* The band default is 1.5 percentage points and is PROVISIONAL (an
  open owner decision). It lives in benchmarks.json and a person may
  hand-edit it. A re-fetch keeps a hand-edited band.
* The web fetch is free but it is still a network call. It runs only
  after a plain yes (or --yes). What leaves the machine is the country
  code and the year, inside a URL to api.worldbank.org and
  rplumber.ilo.org, and no survey data.
* Reading the cache never touches the network.
* A report source that an earlier run saved in the cache is kept on a
  re-fetch, because its extraction was paid.

CHANGED (2026-10-02, benchmarks): the year fallback and the lookups. Owner,
2026-10-02: "we need to give the agent a WDI agent tool, like it can use the
ILOStat and WDI to look up values for population, etc...unemployment rates
for a given year, etc.." and "same thing for WDI if its not there, then lets
say the exact year is not there, then we can benchmark with other available
information". Each request asks for the years from 5 years before to 5
years after the survey year in one date range. A value takes the survey
year when it has one, else the nearest year with a value (the earlier year
on a tie). A value more than 5 years away is not used. The cache records
the year of each value (``years``). ``lookup`` gives one value of a WDI
indicator or of an ILOSTAT series of ROW_DEFINITIONS, and the cache keeps
every answer in ``lookups``, a missing one included, so a repeat makes no
web call. A re-fetch keeps the saved lookups.

CHANGED (2026-10-03, compare): the cache records the requests of the fetch
that gave no answer (``failed_requests``), so a run asks the fetch question
again after a failed fetch.

CHANGED (2026-10-03, compare): the catalogues and the wider lookup. Owner,
2026-10-03: "Yes, we need that, not just for ILOSTAT, but also for WDI and
the official report. so i can ask it, can you compare our estimates with the
official report or ILOSTAT? If not vailable taht year, it uses the nearest
year by default but flags it". ``load_catalogue`` downloads the ILOSTAT
catalogue or the WDI indicator list once and keeps it in
benchmark_catalogues.json, and ``search_catalogue`` searches it with no web
call. ``lookup`` also takes any ILOSTAT series id (for example
POP_XWAP_SEX_AGE_EDU_NB_A) with the filters sex, classif1 and classif2.
What leaves the machine is the country code, the years, the id and the
filter codes, in a URL.

CHANGED (2026-10-03, ilopop): the population from ILOSTAT when WDI gives
none. Owner, 2026-10-03, on the offer "When the WDI data service fails, as it
did today, the run would take the population from ILOSTAT instead": "Yes.
take it from ILOSTAT". When the WDI request gives no total population, or no
population aged 15 and over, the fetch asks ILOSTAT for the UN estimates of
that population (ILOSTAT_POPULATION_SERIES), with the same year fallback.
WDI stays first: a WDI value is never replaced. The block ``population`` of
the cache records the source and the year of each population.

CHANGED (2026-10-04, code compare): the stored series. Owner, 2026-10-04: "so
it shoudl shortlist the relevant indicators already in our series rather than
looking up the entire series... and its just code i dont understand why its
using reasoning? its just code you can run", then "yes, do that shortlist,
include occupation". The full fetch (no rows named) also keeps the series of
shortlist.SERIES in the block ``shortlist`` of the cache, under the same yes.
The WDI series go into the one WDI request, the ILOSTAT series that a row of
ROW_DEFINITIONS already fetches take its value, and the other ILOSTAT series
get one request each (shortlist.own_requests: 4 requests). The year fallback
applies to each. A failed request of a stored series counts as a failed
request of the fetch, so the next run asks the fetch question again.

CHANGED (2026-10-08, empstat benchmark): the empstat series of ILOSTAT
(EMP_TEMP_SEX_STE_NB_A) gets a request of its own in the "counts" form, so
shortlist.own_requests gives 5 requests. Owner, 2026-10-08: "why ILOStat
estimates only showing paid employee, how about self-employed, etc???".
The rows of ROW_DEFINITIONS do not change.

CHANGED (2026-10-25, benchmark counts): the stored series keep the published
counts of lstatus, educat7 and empstat. Owner, 2026-10-25: "So can we pull
the counts instead of the percent" and the scope "lstatus, educat7,
empstat". The two rate series of lstatus with a request of their own
(EMP_DWAP_SEX_AGE_RT_A, EAP_DWAP_SEX_AGE_RT_A) are replaced by four count
series (shortlist.SERIES, fetch "count"), so shortlist.own_requests gives 7
requests. The rows of ROW_DEFINITIONS do not change.

    python3 benchmarks.py <survey_dir> [--yes]
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import tempfile
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import shortlist  # noqa: E402
# The screen modules (child_screen, progress, theme) are in
# Codes/readiness, and the Work folder convention (question_index,
# prep_paths) is in Codes/questionnaire_index and Codes/readiness.
for _folder in (HERE, CODES / "readiness", CODES / "questionnaire_index"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

# The tolerance band, in percentage points. PROVISIONAL: the owner has
# not ruled on the band yet. The cache stores it, and a person may
# hand-edit it there.
BAND = 1.5
BAND_NOTE = "provisional, owner decision open"

# The note a counts-derived ILOSTAT value carries in the cache.
COUNTS_NOTE = "computed from published counts"

CACHE_NAME = "benchmarks.json"
HARMONIZATION_DIRNAME = "harmonization"

# CHANGED (2026-10-01, B2 new constructions): the WDI total population. The
# weight card compares the sum of the weights with it. Owner, 2026-09-30:
# "Yes lets add that population". It goes into the one WDI request of the
# rates, so the fetch makes no new request.
POPULATION_INDICATOR = "SP.POP.TOTL"
# CHANGED (2026-10-01, B4b item 16): the population aged 15 and over is the
# sum of the WDI populations aged 15 to 64 and aged 65 and above. Owner,
# 2026-10-01: "The benchmark step also fetches the population aged 15 and
# over." The two series go into the one WDI request of the rates, so the
# fetch makes no new request (decision B4b-D12).
POPULATION_15_INDICATORS = ("SP.POP.1564.TO", "SP.POP.65UP.TO")

# CHANGED (2026-10-03, ilopop): the populations from ILOSTAT when WDI gives
# none. Owner, 2026-10-03: "Yes. take it from ILOSTAT". On 2026-10-03 the WDI
# data API answered 502 to every data request for hours, and rplumber.ilo.org
# answered. Both series are UN estimates and projections (July 2024) in
# thousands, so the fetch multiplies each value by 1,000. The population aged
# 15 and over is the sex total of POP_2WAP_SEX_AGE_NB_A at AGE_YTHADULT_YGE15.
# The total population is that value plus the sex total of
# CLD_2POP_SEX_AGE_NB_A at AGE_CLDVERSION_Y00-14 (the children aged 0 to 14),
# at one common year. Measured on 2026-10-03: THA 2003 gave 49,974.435 and
# 14,893.733 (sum 64,868,168; WDI SP.POP.TOTL 64,868,166), and GHA 2025 gave
# 22,641.114 and 12,423.159 (sum 35,064,273; WDI 35,064,272). The fetch does
# not use POP_2POP_SEX_NB_A ("Population by sex"): its sex total equals the
# population aged 15+ to the last digit (THA 2003 49,974.435, GHA 2020 to 2030),
# so it is not the total population.
ILOSTAT_POPULATION = "ILOSTAT (UN estimates)"
WDI_POPULATION = "WDI"
POPULATION_15_SERIES = ("POP_2WAP_SEX_AGE_NB_A", "AGE_YTHADULT_YGE15")
POPULATION_0_14_SERIES = ("CLD_2POP_SEX_AGE_NB_A", "AGE_CLDVERSION_Y00-14")
ILOSTAT_POPULATION_SERIES = (POPULATION_15_SERIES, POPULATION_0_14_SERIES)
POPULATION_UNIT = 1000
# The two populations of the cache block "population", and their words.
TOTAL = "total"
AGED_15_PLUS = "aged_15_plus"
POPULATION_WORDS = {TOTAL: "total population", AGED_15_PLUS: "population aged 15+"}
# The words of the live line for each ILOSTAT population request.
_REQUEST_WORDS = {POPULATION_15_SERIES[0]: "ILOSTAT population aged 15+ (UN estimates)",
                  POPULATION_0_14_SERIES[0]: "ILOSTAT population aged 0 to 14 "
                                             "(UN estimates)"}

# CHANGED (2026-10-02, benchmarks): one request asks for a range of years
# (YEAR_WINDOW before and after the survey year), and a page holds 1,000
# rows, so 12 indicators of 11 years fit on one page. Measured on
# 2026-10-02: the WDI answer of GEO for date=2019:2029 held the years 2019 to
# 2025, and rplumber.ilo.org answered timefrom=2015&timeto=2030 for GHA.
YEAR_WINDOW = 5
WDI_URL = ("https://api.worldbank.org/v2/country/{country}/indicator/"
           "{indicators}?source=2&date={start}:{end}&format=json&per_page=1000")
ILOSTAT_URL = ("https://rplumber.ilo.org/data/indicator/?id={id}"
               "&ref_area={area}&timefrom={start}&timeto={end}"
               "&type=label&format=.csv")
# The columns of an ILOSTAT answer that the parsers read. An answer whose
# header does not name them is not the expected CSV (Added 2026-10-03,
# benchmarks finish).
ILOSTAT_COLUMNS = ("time", "obs_value")
NOT_THE_CSV = ("the ILOSTAT answer is not the expected CSV: its header has no "
               "time and obs_value columns")
# The lookup id of an ILOSTAT series is this prefix and a row id of
# ROW_DEFINITIONS, for example ILOSTAT:unemployment_rate.
ILOSTAT_PREFIX = "ILOSTAT:"
# A WDI indicator id: capital letters and digits in 2 to 8 parts with dots,
# for example SP.POP.TOTL. The id goes into a URL, so nothing else passes.
_WDI_ID = re.compile(r"[A-Z][A-Z0-9]{0,11}(?:\.[A-Z0-9]{1,12}){1,7}")
# CHANGED (2026-10-03, compare): the catalogues of the search tools and the
# ILOSTAT series of the wider lookup. Measured on 2026-10-03: the ILOSTAT
# catalogue held 1,966 series (1,204 annual), and the WDI list of source 2
# held 1,498 indicators in one answer of per_page=20000.
CATALOGUE_NAME = "benchmark_catalogues.json"
ILOSTAT_TOC_URL = ("https://rplumber.ilo.org/metadata/toc/indicator/"
                   "?lang=en&format=.csv")
WDI_LIST_URL = ("https://api.worldbank.org/v2/indicator?source=2&format=json"
                "&per_page=20000")
# The data of one ILOSTAT series with the codes and the labels of its columns
# (type=both). Measured on 2026-10-03: the answer for
# POP_XWAP_SEX_AGE_EDU_NB_A, GHA, sex=SEX_T and classif1=AGE_YTHADULT_YGE25
# named classif2 EDU_ISCED11_3 with the label "Education (ISCED-11): 3. Upper
# secondary education". The same request with no classif1 filter gave an
# HTTP 502.
ILOSTAT_SERIES_URL = ILOSTAT_URL.replace("type=label", "type=both")
SEARCH_LIMIT = 10
ROW_LIMIT = 40
# An ILOSTAT series id: capital letters and digits in parts joined with "_",
# the last part "A" (an annual series), for example
# POP_XWAP_SEX_AGE_EDU_NB_A. The id goes into a URL, so nothing else passes.
_ILOSTAT_ID = re.compile(r"[A-Z0-9]{2,12}(?:_[A-Z0-9]{1,12}){1,8}_A")
# A filter code of an ILOSTAT series, for example SEX_T, AGE_YTHADULT_YGE25
# or EDU_ISCED11_3. It goes into a URL, so nothing else passes.
_FILTER_CODE = re.compile(r"[A-Z0-9][A-Z0-9_.\-]{0,47}")
FILTER_NAMES = ("sex", "classif1", "classif2")
# The words that a search leaves out.
_STOP_WORDS = frozenset({"a", "an", "and", "as", "at", "by", "for", "from",
                         "in", "of", "on", "or", "our", "the", "to", "vs",
                         "with"})
# The words of the WDI ids that the run uses. Another WDI id has its id as
# its words.
WDI_LABELS = {
    "SP.POP.TOTL": "total population",
    "SP.POP.1564.TO": "population aged 15 to 64",
    "SP.POP.65UP.TO": "population aged 65 and above",
    "SE.PRM.CUAT.ZS": "at least completed primary, population 25+ (%)",
    "SE.SEC.CUAT.LO.ZS": "at least completed lower secondary, population 25+ (%)",
    "SE.SEC.CUAT.UP.ZS": "at least completed upper secondary, population 25+ (%)",
    "SE.SEC.CUAT.PO.ZS": "at least completed post-secondary, population 25+ (%)",
    "SE.TER.CUAT.ST.ZS": "at least completed short-cycle tertiary, population 25+ (%)",
    "SE.TER.CUAT.BA.ZS": "at least a bachelor's or equivalent, population 25+ (%)",
}

# ---------------------------------------------------------------------------
# the row definitions
# ---------------------------------------------------------------------------

# One entry per benchmark row, in render order. Each entry names the
# row label, the WDI indicator id or None, the ILOSTAT series or None,
# the report key or None, and the "ours" measure. The report key and
# the "ours" measure served the removed variable cards; they stay in
# the table as data for the design that restarts. An ILOSTAT series is a dict: the indicator id, the sex
# code, the classif1 filter for a rate, the kind ("rate" reads the
# published rate; "counts" reads published counts and computes the
# share over the Total row), and the category label tail for counts.
ROW_DEFINITIONS: dict[str, dict[str, Any]] = {
    "employment_rate": {
        "label": "employment rate",
        "wdi": "SL.EMP.TOTL.SP.ZS", "ilostat": None,
        "report": "employment_rate", "ours": "employment_rate"},
    "employment_rate_male": {
        "label": "employment rate, male",
        "wdi": "SL.EMP.TOTL.SP.MA.ZS", "ilostat": None,
        "report": "employment_rate_male", "ours": "employment_rate_male"},
    "employment_rate_female": {
        "label": "employment rate, female",
        "wdi": "SL.EMP.TOTL.SP.FE.ZS", "ilostat": None,
        "report": "employment_rate_female",
        "ours": "employment_rate_female"},
    "unemployment_rate": {
        "label": "unemployment rate",
        "wdi": "SL.UEM.TOTL.ZS",
        "ilostat": {"id": "UNE_DEAP_SEX_AGE_RT_A", "sex": "SEX_T",
                    "classif1": "AGE_YTHADULT_YGE15", "kind": "rate"},
        "report": "unemployment_rate", "ours": "unemployment_rate"},
    "unemployment_rate_male": {
        "label": "unemployment rate, male",
        "wdi": "SL.UEM.TOTL.MA.ZS",
        "ilostat": {"id": "UNE_DEAP_SEX_AGE_RT_A", "sex": "SEX_M",
                    "classif1": "AGE_YTHADULT_YGE15", "kind": "rate"},
        "report": "unemployment_rate_male",
        "ours": "unemployment_rate_male"},
    "unemployment_rate_female": {
        "label": "unemployment rate, female",
        "wdi": "SL.UEM.TOTL.FE.ZS",
        "ilostat": {"id": "UNE_DEAP_SEX_AGE_RT_A", "sex": "SEX_F",
                    "classif1": "AGE_YTHADULT_YGE15", "kind": "rate"},
        "report": "unemployment_rate_female",
        "ours": "unemployment_rate_female"},
    "share_agriculture": {
        "label": "share agriculture",
        "wdi": "SL.AGR.EMPL.ZS",
        "ilostat": {"id": "EMP_TEMP_SEX_ECO_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Agriculture"},
        "report": None, "ours": "share_agriculture"},
    "share_industry": {
        "label": "share industry",
        "wdi": "SL.IND.EMPL.ZS",
        "ilostat": {"id": "EMP_TEMP_SEX_ECO_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Industry"},
        "report": None, "ours": "share_industry"},
    "share_services": {
        "label": "share services",
        "wdi": "SL.SRV.EMPL.ZS",
        "ilostat": {"id": "EMP_TEMP_SEX_ECO_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Services"},
        "report": None, "ours": "share_services"},
    "share_paid_employee": {
        "label": "share paid employee",
        "wdi": None,
        "ilostat": {"id": "EMP_TEMP_SEX_STE_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Employees"},
        "report": None, "ours": "share_paid_employee"},
    "share_employer": {
        "label": "share employer",
        "wdi": None,
        "ilostat": {"id": "EMP_TEMP_SEX_STE_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Employers"},
        "report": None, "ours": "share_employer"},
    "share_self_employed": {
        "label": "share self-employed",
        "wdi": None,
        "ilostat": {"id": "EMP_TEMP_SEX_STE_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Own-account workers"},
        "report": None, "ours": "share_self_employed"},
    "share_non_paid": {
        "label": "share non-paid",
        "wdi": None,
        "ilostat": {"id": "EMP_TEMP_SEX_STE_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Contributing family workers"},
        "report": None, "ours": "share_non_paid"},
    "share_public_sector": {
        "label": "share public sector",
        "wdi": None,
        "ilostat": {"id": "EMP_TEMP_SEX_INS_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Public"},
        "report": None, "ours": "share_public_sector"},
}


# ---------------------------------------------------------------------------
# the number gates
# ---------------------------------------------------------------------------


def _number(value: Any) -> float | None:
    """The value as a float, or None. A bool and every non-number is
    None. This is the strict gate the block passes through."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _edited_number(value: Any) -> float | None:
    """The tolerant reader for a hand-edited cache: a numeric string
    also counts. Everything else is None."""
    held = _number(value)
    if held is not None:
        return held
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


# ---------------------------------------------------------------------------
# the fetchers (one GET each; the opener is injectable)
# ---------------------------------------------------------------------------


USER_AGENT = "gld-benchmarks/1.0"


def _default_opener(url: str) -> str:
    """The real opener. It exists only for a consented live fetch;
    tests always inject a fake.

    The request names itself with a User-Agent header, because
    rplumber.ilo.org refuses a request with the Python default
    agent (HTTP 403, measured on 2026-09-24)."""
    from urllib.request import Request, urlopen  # noqa: PLC0415

    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8-sig")


def _text(found: Any) -> str:
    if isinstance(found, bytes):
        return found.decode("utf-8-sig")
    return str(found).lstrip("﻿")


def _year(value: Any) -> int | None:
    """A year as an int, or None."""
    if isinstance(value, bool):
        return None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def year_window(year: int | str) -> tuple[int, int]:
    """The first and the last year of one request: YEAR_WINDOW years before
    and after the survey year (Added 2026-10-02, benchmarks)."""
    held = int(str(year).strip())
    return held - YEAR_WINDOW, held + YEAR_WINDOW


def nearest_year(years: Any, year: int | str) -> int | None:
    """The year of the value to use, or None.

    Added (2026-10-02, benchmarks). The survey year when it has a value;
    else the nearest year with a value, at most YEAR_WINDOW years away; on a
    tie, the earlier year. ``years`` holds the years that have a value."""
    target = int(str(year).strip())
    held = sorted({int(item) for item in years
                   if isinstance(item, int) and not isinstance(item, bool)
                   and abs(item - target) <= YEAR_WINDOW},
                  key=lambda item: (abs(item - target), item))
    return held[0] if held else None


def year_note(source: str, used: Any, survey_year: Any) -> str | None:
    """"WDI 2021, 3 years before the survey", or None when the value is of
    the survey year or a year is unknown (Added 2026-10-02, benchmarks)."""
    used, survey_year = _year(used), _year(survey_year)
    if used is None or survey_year is None or used == survey_year:
        return None
    gap = abs(used - survey_year)
    side = "before" if used < survey_year else "after"
    return (f"{source} {used}, {gap} year{'' if gap == 1 else 's'} {side} "
            "the survey")


def _wdi_refusal(body: Any) -> str | None:
    """The message of a WDI answer that refuses the request, for example an
    unknown indicator id ([{"message": [...]}], measured on 2026-10-02), or
    None."""
    if not isinstance(body, list) or not body or not isinstance(body[0], dict):
        return None
    messages = body[0].get("message")
    if not isinstance(messages, list) or not messages:
        return None
    first = messages[0] if isinstance(messages[0], dict) else {}
    return str(first.get("value") or first.get("key") or "the request was refused")


def fetch_wdi(country: str, year: int | str, indicators: list[str],
              opener, *, together: tuple[tuple[str, ...], ...] = ()
              ) -> dict[str, Any]:
    """One GET to the WDI API for the named indicators.

    The answer is a two-element JSON list, [meta, rows]. Each row
    carries the indicator id, the date and the value or null. The
    result maps every requested indicator id to its value, with None
    for a null and for an unanswered indicator.

    CHANGED (2026-10-02, benchmarks): the request asks for the years of
    year_window, and each value takes its year by nearest_year. ``years``
    maps each indicator id to the year of its value, or None. The ids of one
    group of ``together`` take one common year, the nearest year at which
    each of them has a value, so a sum of two series is of one year. A
    refusal of the API (an unknown id) raises ValueError with its message.
    """
    start, end = year_window(year)
    url = WDI_URL.format(country=country, indicators=";".join(indicators),
                         start=start, end=end)
    body = json.loads(_text(opener(url)))
    refusal = _wdi_refusal(body)
    if refusal is not None:
        raise ValueError(f"the WDI API refused the request: {refusal}")
    series: dict[str, dict[int, float]] = {ind: {} for ind in indicators}
    rows = body[1] if isinstance(body, list) and len(body) > 1 else None
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        ind = (row.get("indicator") or {}).get("id")
        found_year = _year(row.get("date"))
        value = _number(row.get("value"))
        if ind in series and found_year is not None and value is not None:
            series[ind].setdefault(found_year, value)
    values: dict[str, float | None] = {}
    years: dict[str, int | None] = {}
    for ind in indicators:
        picked = nearest_year(series[ind], year)
        values[ind] = series[ind][picked] if picked is not None else None
        years[ind] = picked
    for group in together:
        names = [ind for ind in group if ind in series]
        if not names:
            continue
        common = set.intersection(*(set(series[ind]) for ind in names))
        picked = nearest_year(common, year)
        for ind in names:
            values[ind] = series[ind][picked] if picked is not None else None
            years[ind] = picked
    return {"url": url, "values": values, "years": years}


def fetch_ilostat(indicator_id: str, ref_area: str, year: int | str,
                  opener, *, form: str = "label", **filters: str) -> dict[str, Any]:
    """One GET to the ILOSTAT API for one series.

    The answer is a CSV with a UTF-8 BOM. The result carries the URL
    and the parsed rows, one dict per CSV row. Optional filters, such
    as ``sex`` or ``classif1``, append to the URL.

    CHANGED (2026-10-03, compare): ``form`` "both" asks for the codes and
    the labels of each column (ILOSTAT_SERIES_URL). The fetch of the rows of
    ROW_DEFINITIONS keeps "label".
    """
    # CHANGED (2026-10-02, benchmarks): the years of year_window. An answer
    # that is a JSON error ({"error": "deprecated or invalid dataset id=..."},
    # measured on 2026-10-02) raises ValueError with its message.
    start, end = year_window(year)
    template = ILOSTAT_SERIES_URL if form == "both" else ILOSTAT_URL
    url = template.format(id=indicator_id, area=ref_area, start=start, end=end)
    for name, value in filters.items():
        if value:
            url += f"&{name}={value}"
    text = _text(opener(url))
    if text.lstrip().startswith("{"):
        try:
            message = json.loads(text).get("error")
        except (ValueError, AttributeError):
            message = None
        raise ValueError("the ILOSTAT API refused the request"
                         + (f": {message}" if message else ""))
    # CHANGED (2026-10-03, benchmarks finish): an answer that is not the
    # expected CSV, such as the HTML page of a captive portal or an empty
    # answer, parsed as a CSV with no row, so a lookup saved it as "none".
    # It is now a failed call: it raises ValueError (not a refusal), so a
    # lookup saves nothing and the fetch counts a failed request. A header
    # with the columns and no row is a real empty answer.
    reader = csv.DictReader(io.StringIO(text))
    header = {str(name).strip() for name in reader.fieldnames or ()}
    if not set(ILOSTAT_COLUMNS) <= header:
        raise ValueError(NOT_THE_CSV)
    rows = list(reader)
    return {"url": url, "rows": rows}


def _classif_tail(label: Any) -> str:
    """The category part of a classif1 label: the text after the last
    colon, stripped and lowercased, with a leading enumeration
    removed. ILOSTAT numbers the ICSE-93 categories, for example
    "Status in employment (ICSE-93): 2. Employers", measured on
    2026-09-24, and the number is not part of the category."""
    text = str(label or "")
    tail = text.rsplit(":", 1)[-1].strip().lower()
    return re.sub(r"^\d+\.\s*", "", tail)


def _obs_value(row: dict) -> float | None:
    try:
        return float(str(row.get("obs_value", "")).strip())
    except ValueError:
        return None


def _rate_value(rows: list[dict], year: int | str) -> float | None:
    """The published rate: the first numeric obs_value of the year."""
    for row in rows:
        if str(row.get("time")) != str(year):
            continue
        value = _obs_value(row)
        if value is not None:
            return value
    return None


def _counts_share(rows: list[dict], year: int | str,
                  category: str) -> float | None:
    """The category count over the Total row's count, in percent to
    one decimal. None when either count is missing or zero."""
    total = None
    count = None
    for row in rows:
        if str(row.get("time")) != str(year):
            continue
        tail = _classif_tail(row.get("classif1.label"))
        if tail == "total":
            total = _obs_value(row)
        elif tail == category.strip().lower():
            count = _obs_value(row)
    if total is None or count is None or total <= 0:
        return None
    return round(count / total * 100, 1)


def rate_pick(rows: list[dict], year: int | str) -> tuple[float | None, int | None]:
    """(the published rate, its year) by nearest_year, or (None, None).

    Added (2026-10-02, benchmarks). The first numeric obs_value of a year
    counts, as in _rate_value."""
    found: dict[int, float] = {}
    for row in rows:
        found_year = _year(row.get("time"))
        value = _obs_value(row)
        if found_year is not None and value is not None:
            found.setdefault(found_year, value)
    picked = nearest_year(found, year)
    return (found[picked], picked) if picked is not None else (None, None)


def counts_pick(rows: list[dict], year: int | str,
                category: str) -> tuple[float | None, int | None]:
    """(the share of the category, its year) by nearest_year, or (None,
    None). A year counts only when it has a Total count above 0 and a count
    of the category (Added 2026-10-02, benchmarks)."""
    years = {found for found in (_year(row.get("time")) for row in rows)
             if found is not None}
    usable = [found for found in years
              if _counts_share(rows, found, category) is not None]
    picked = nearest_year(usable, year)
    if picked is None:
        return None, None
    return _counts_share(rows, picked, category), picked


def _unit(label: Any) -> str | None:
    """The unit of an ILOSTAT series from its label: "%" for "(%)",
    "thousands" for "(thousands)", or None (Added 2026-10-03, compare)."""
    text = str(label or "")
    if "(%)" in text:
        return "%"
    if "(thousands)" in text.casefold():
        return "thousands"
    return None


def breakdown_pick(rows: list[dict], year: int | str) -> dict[str, Any]:
    """The rows of one ILOSTAT series (form "both") for the year fallback.

    Added (2026-10-03, compare). The year is the nearest year with a value
    (nearest_year). A year can hold the rows of several data sources (for
    example a labour force survey and a census); the rows of the first
    source of that year in the answer are used, and the others are named in
    ``other_sources``. ``breakdown`` names the columns (sex, classif1,
    classif2) whose code differs between those rows, and ``fixed`` gives the
    code of each other column. Each row gives its codes of the breakdown, its
    label and its value. ``value`` is the value when one row is left."""
    by_year: dict[int, list[dict]] = {}
    for row in rows:
        found_year = _year(row.get("time"))
        if found_year is not None and _obs_value(row) is not None:
            by_year.setdefault(found_year, []).append(row)
    picked = nearest_year(by_year, year)
    if picked is None:
        return {"status": "none", "value": None, "year": None, "rows": [],
                "breakdown": [], "fixed": {}, "unit": None, "label": None,
                "data_source": None, "other_sources": []}

    def source_of(row: dict) -> str:
        return str(row.get("source.label") or row.get("source") or "")

    held = by_year[picked]
    sources = list(dict.fromkeys(source_of(row) for row in held))
    held = [row for row in held if source_of(row) == sources[0]]
    columns = [name for name in held[0]
               if name == "sex" or (name.startswith("classif") and "." not in name)]
    breakdown = [name for name in columns if len({str(row.get(name)) for row in held}) > 1]
    found: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    for row in held:
        codes = {name: str(row.get(name)) for name in breakdown}
        mark = tuple(codes.items())
        if mark in seen:
            continue
        seen.add(mark)
        found.append({"codes": codes,
                      "label": "; ".join(" ".join(str(row.get(f"{name}.label")
                                                      or row.get(name)).split())
                                         for name in breakdown),
                      "value": _obs_value(row)})
    label = " ".join(str(held[0].get("indicator.label") or "").split()) or None
    answer: dict[str, Any] = {
        "status": "found", "year": picked,
        "value": found[0]["value"] if len(found) == 1 else None,
        "rows": found[:ROW_LIMIT], "breakdown": breakdown,
        "fixed": {name: str(held[0].get(name)) for name in columns
                  if name not in breakdown},
        "unit": _unit(label), "label": label, "data_source": sources[0] or None,
        "other_sources": [name for name in sources[1:] if name]}
    if len(found) > ROW_LIMIT:
        answer["more_rows"] = len(found) - ROW_LIMIT
    return answer


# ---------------------------------------------------------------------------
# the cache
# ---------------------------------------------------------------------------


def cache_path(survey_root: Path | str) -> Path:
    """The cache file inside the survey's durable Work folder.

    The Work folder comes from the prep_paths convention, the same
    resolution every other module uses. A literal <survey>/Work would
    miss the GLD folder's Work and hide the cache from discovery,
    measured on the GEO 2024 folder on 2026-09-24. The fallback for a
    bare folder outside the convention stays the literal path.
    """
    survey_root = Path(survey_root)
    try:
        import question_index  # noqa: PLC0415
        folder = question_index.harmonization_folder(survey_root)
    except Exception:  # noqa: BLE001 - a bare folder outside the layout
        folder = survey_root / "Work" / HARMONIZATION_DIRNAME
    return folder / CACHE_NAME


def _write_json(value: dict[str, Any], path: Path) -> None:
    """Atomic write, so a killed process never leaves a truncated
    cache."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".benchmarks-",
                                        suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(value, indent=2, default=str))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def read_cache(path: Path | str) -> dict[str, Any] | None:
    """The saved cache, validated and tolerant of hand-edits.

    A missing file is None. A file that is not readable JSON raises
    ValueError with a plain sentence, because a person should hear
    that the hand-edit broke the file. Edited values pass through the
    tolerant number reader: a numeric string counts, anything else
    becomes None. Reading never touches the network.
    """
    path = Path(path)
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"{path.name} is not readable JSON after the "
                         f"edit: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} must hold one JSON object")
    held = deepcopy(value)
    band = _edited_number(held.get("band"))
    held["band"] = band if band is not None and band > 0 else BAND
    sources = held.get("sources")
    held["sources"] = sources if isinstance(sources, dict) else {}
    for name in ("wdi", "ilostat", "report"):
        source = held["sources"].get(name)
        if not isinstance(source, dict):
            continue
        values = source.get("values")
        source["values"] = {
            str(key): _edited_number(entry)
            for key, entry in (values.items()
                               if isinstance(values, dict) else ())}
        # CHANGED (2026-10-02, benchmarks): the year of each value. A cache
        # from before has none; its values are of the survey year.
        years = source.get("years")
        if isinstance(years, dict):
            source["years"] = {str(key): _year(entry)
                               for key, entry in years.items()}
    # CHANGED (2026-10-03, ilopop): the source, the year and the value of each
    # population. An edited value passes the tolerant number reader.
    block = held.get("population")
    if isinstance(block, dict):
        for kind in (TOTAL, AGED_15_PLUS):
            entry = block.get(kind)
            if isinstance(entry, dict):
                entry["value"] = _edited_number(entry.get("value"))
                entry["year"] = _year(entry.get("year"))
    lookups = held.get("lookups")
    held["lookups"] = lookups if isinstance(lookups, dict) else {}
    return held


def _wdi_values(cache: dict[str, Any] | None) -> dict[str, Any] | None:
    """The saved WDI values of the cache, or None."""
    if not isinstance(cache, dict):
        return None
    wdi = (cache.get("sources") or {}).get("wdi")
    values = wdi.get("values") if isinstance(wdi, dict) else None
    return values if isinstance(values, dict) else None


def _wdi_population(cache: dict[str, Any] | None) -> float | None:
    """The saved WDI total population (SP.POP.TOTL), or None."""
    values = _wdi_values(cache)
    return None if values is None else _edited_number(values.get(POPULATION_INDICATOR))


def _wdi_population_15(cache: dict[str, Any] | None) -> float | None:
    """The saved WDI population aged 15 and over: the sum of the two series
    of POPULATION_15_INDICATORS when both are numbers above 0, or None."""
    values = _wdi_values(cache)
    if values is None:
        return None
    parts = [_edited_number(values.get(name)) for name in POPULATION_15_INDICATORS]
    if any(part is None or part <= 0 for part in parts):
        return None
    return float(sum(parts))


def _ilostat_population(cache: dict[str, Any] | None,
                        kind: str) -> tuple[float | None, int | None]:
    """(the value, its year) of one ILOSTAT population of the block
    ``population`` (TOTAL or AGED_15_PLUS), or (None, None).

    Added (2026-10-03, ilopop). Only an entry whose source is
    ILOSTAT_POPULATION and whose value is above 0 counts. A WDI value is read
    from the WDI values of the cache, never from the block."""
    block = cache.get("population") if isinstance(cache, dict) else None
    entry = block.get(kind) if isinstance(block, dict) else None
    if not isinstance(entry, dict) or entry.get("source") != ILOSTAT_POPULATION:
        return None, None
    value = _edited_number(entry.get("value"))
    if value is None or value <= 0:
        return None, None
    return value, _year(entry.get("year"))


def population(cache: dict[str, Any] | None) -> float | None:
    """The saved WDI total population (SP.POP.TOTL) of the cache, or None.

    Added (2026-10-01, B2 new constructions). A cache from before the
    population, or a fetch with no value, gives None: an honest hole.

    CHANGED (2026-10-03, ilopop): when the cache holds no WDI total population
    above 0, the ILOSTAT total population of the block ``population`` (owner:
    "Yes. take it from ILOSTAT"). A WDI value above 0 always comes first."""
    value = _wdi_population(cache)
    if value is not None and value > 0:
        return value
    fallback, _used = _ilostat_population(cache, TOTAL)
    return fallback if fallback is not None else value


def population_15_plus(cache: dict[str, Any] | None) -> float | None:
    """The saved WDI population aged 15 and over of the cache, or None.

    Added (2026-10-01, B4b item 16). Owner, 2026-10-01: "The benchmark step
    also fetches the population aged 15 and over." It is the sum of the two
    series of POPULATION_15_INDICATORS when both are numbers above 0. A
    cache from before B4b, or a fetch with a null, gives None.

    CHANGED (2026-10-03, ilopop): when the WDI pair gives none, the ILOSTAT
    population aged 15 and over of the block ``population``."""
    value = _wdi_population_15(cache)
    if value is not None:
        return value
    return _ilostat_population(cache, AGED_15_PLUS)[0]


def population_source(cache: dict[str, Any] | None, kind: str = TOTAL) -> str | None:
    """The source of one population of the cache (TOTAL or AGED_15_PLUS):
    "WDI", "ILOSTAT (UN estimates)", or None when the cache holds none.

    Added (2026-10-03, ilopop)."""
    if kind == TOTAL:
        wdi = _wdi_population(cache)
        if wdi is not None and wdi > 0:
            return WDI_POPULATION
    elif _wdi_population_15(cache) is not None:
        return WDI_POPULATION
    return ILOSTAT_POPULATION if _ilostat_population(cache, kind)[0] is not None else None


def failed_requests(cache: dict[str, Any] | None) -> int:
    """The requests of the last fetch that gave no answer (Added 2026-10-03,
    compare). A cache from before, or a hand-edit that is not a number,
    counts 0."""
    if not isinstance(cache, dict):
        return 0
    held = _edited_number(cache.get("failed_requests"))
    return int(held) if held is not None and held > 0 else 0


def holds_population(cache: dict[str, Any] | None) -> bool:
    """True when the cache holds a WDI total population above 0.

    Added (2026-10-02, benchmarks). The run fetches the benchmarks when
    benchmarks.json is missing or this is False, and the plan page row
    "benchmark fetch" is done only when it is True.

    CHANGED (2026-10-03, ilopop): an ILOSTAT total population above 0 also
    counts (population)."""
    value = population(cache)
    return value is not None and value > 0


def value_year(cache: dict[str, Any] | None, source: str,
               key: str) -> int | None:
    """The year of one saved value: the year that the cache records for it,
    or the survey year for a cache from before the years (Added 2026-10-02,
    benchmarks). None when the cache holds no such value."""
    if not isinstance(cache, dict):
        return None
    held = (cache.get("sources") or {}).get(source)
    if not isinstance(held, dict) or not isinstance(held.get("values"), dict):
        return None
    if _edited_number(held["values"].get(key)) is None:
        return None
    years = held.get("years")
    if isinstance(years, dict):
        return _year(years.get(key))
    return _year(cache.get("year"))


def population_year(cache: dict[str, Any] | None) -> int | None:
    """The year of the saved total population (Added 2026-10-02).

    CHANGED (2026-10-03, ilopop): the year of the ILOSTAT total population when
    the population comes from ILOSTAT."""
    if population_source(cache, TOTAL) == ILOSTAT_POPULATION:
        return _ilostat_population(cache, TOTAL)[1]
    return value_year(cache, "wdi", POPULATION_INDICATOR)


def population_15_year(cache: dict[str, Any] | None) -> int | None:
    """The year of the saved population aged 15 and over: the one year of
    its two series (fetch_wdi takes one common year for them), or None
    (Added 2026-10-02).

    CHANGED (2026-10-03, ilopop): the year of the ILOSTAT population aged 15
    and over when the WDI pair gives none."""
    if _wdi_population_15(cache) is None:
        return _ilostat_population(cache, AGED_15_PLUS)[1]
    years = {value_year(cache, "wdi", name) for name in POPULATION_15_INDICATORS}
    return years.pop() if len(years) == 1 else None


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_consent_lines(country: str, year: int | str) -> list[str]:
    """The free question of the fetch and its two facts (the mock,
    section 18). The fetch is free, so it gets no box.

    CHANGED (2026-10-01, B2 new constructions): the question names the
    population too. What leaves the machine does not change."""
    return [
        f"Fetch the benchmark rates and the population for {country} {year}?",
        f"It is free. It sends the country code {country} and the year "
        f"{year} to api.worldbank.org",
        "and rplumber.ilo.org. No survey data leaves this machine.",
    ]


def _series_label(served: list[str]) -> str:
    """The words for one ILOSTAT request: the label of its first row,
    and how many more rows it serves."""
    labels = [ROW_DEFINITIONS[row_id]["label"] for row_id in served
              if row_id in ROW_DEFINITIONS]
    if not labels:
        return "a series"
    if len(labels) == 1:
        return labels[0]
    return f"{labels[0]} and {len(labels) - 1} more"


def _needed_series(rows: list[str]) -> dict[tuple, list[str]]:
    """{(indicator id, sex, classif1): the row ids it serves}."""
    needed: dict[tuple, list[str]] = {}
    for row_id in rows:
        series = (ROW_DEFINITIONS.get(row_id) or {}).get("ilostat")
        if not series:
            continue
        key = (series["id"], series["sex"], series.get("classif1"))
        needed.setdefault(key, []).append(row_id)
    return needed


# ---------------------------------------------------------------------------
# the population from ILOSTAT (Added 2026-10-03, ilopop)
# ---------------------------------------------------------------------------


def _population_entry(source: str | None = None, year: Any = None,
                      value: float | None = None,
                      series: tuple[str, ...] = ()) -> dict[str, Any]:
    """One population of the cache block ``population``."""
    return {"source": source, "year": _year(year), "value": value,
            "series": list(series)}


def _wdi_population_block(wdi: dict[str, Any]) -> dict[str, Any]:
    """The block ``population`` of one WDI answer: each population that WDI
    gives above 0 has the source "WDI" and its year; the other has no
    source."""
    values = wdi.get("values") or {}
    years = wdi.get("years") or {}
    block = {TOTAL: _population_entry(), AGED_15_PLUS: _population_entry()}
    total = _number(values.get(POPULATION_INDICATOR))
    if total is not None and total > 0:
        block[TOTAL] = _population_entry(WDI_POPULATION, years.get(POPULATION_INDICATOR),
                                         total, (POPULATION_INDICATOR,))
    parts = [_number(values.get(name)) for name in POPULATION_15_INDICATORS]
    if all(part is not None and part > 0 for part in parts):
        block[AGED_15_PLUS] = _population_entry(
            WDI_POPULATION, years.get(POPULATION_15_INDICATORS[0]),
            float(sum(parts)), POPULATION_15_INDICATORS)
    return block


def persons_by_year(rows: list[dict]) -> dict[int, float]:
    """{year: persons} of one ILOSTAT population answer in thousands: the
    first numeric obs_value above 0 of each year, times POPULATION_UNIT,
    rounded to whole persons."""
    found: dict[int, float] = {}
    for row in rows:
        found_year = _year(row.get("time"))
        value = _obs_value(row)
        if found_year is not None and value is not None and value > 0:
            found.setdefault(found_year, float(round(value * POPULATION_UNIT)))
    return found


def ilostat_population_block(block: dict[str, Any], adults: dict[int, float] | None,
                             children: dict[int, float] | None,
                             year: int | str) -> dict[str, Any]:
    """The block with the ILOSTAT populations in place of the missing ones.

    ``adults`` and ``children`` are persons_by_year of the population aged
    15+ and of the children aged 0 to 14 (None for a failed or unasked
    request). A missing population aged 15+ takes the nearest year of
    ``adults``. A missing total population is adults plus children at the
    nearest year that both hold. An entry with a source (WDI) stays."""
    held = {kind: dict(entry) for kind, entry in block.items()}
    if held[AGED_15_PLUS]["source"] is None and adults:
        picked = nearest_year(adults, year)
        if picked is not None:
            held[AGED_15_PLUS] = _population_entry(
                ILOSTAT_POPULATION, picked, adults[picked], (POPULATION_15_SERIES[0],))
    if held[TOTAL]["source"] is None and adults and children:
        picked = nearest_year(set(adults) & set(children), year)
        if picked is not None:
            held[TOTAL] = _population_entry(
                ILOSTAT_POPULATION, picked, adults[picked] + children[picked],
                tuple(series for series, _code in ILOSTAT_POPULATION_SERIES))
    return held


def population_note(block: dict[str, Any], year: int | str,
                    wdi_error: str | None) -> str | None:
    """The sentence that names the fallback, for example "WDI did not answer;
    the population comes from ILOSTAT (UN estimates).", or None when no
    population comes from ILOSTAT. ``wdi_error`` is the error of a failed
    WDI request, or None when WDI answered."""
    kinds = [kind for kind in (TOTAL, AGED_15_PLUS)
             if (block.get(kind) or {}).get("source") == ILOSTAT_POPULATION]
    if not kinds:
        return None
    what = "population" if len(kinds) == 2 else POPULATION_WORDS[kinds[0]]
    if wdi_error is None:
        reason = f"WDI has no {what} within {YEAR_WINDOW} years of {year}"
    elif "refused the request" in wdi_error:
        reason = "WDI refused the request"
    else:
        reason = "WDI did not answer"
    return f"{reason}; the {what} comes from {ILOSTAT_POPULATION}."


def build_cache(survey_root: Path | str, *, country: str,
                year: int | str, rows: list[str] | None = None,
                opener=None, ask=None, on_request=None,
                consented: bool = False) -> dict[str, Any]:
    """Fetch the WDI and ILOSTAT values and write benchmarks.json.

    The fetch runs only after a plain yes. A declined consent makes
    no web request and writes nothing. A source that fails or answers
    nothing stays None, an honest hole. A report source already in
    the cache file is kept, because its extraction was paid.

    ``consented`` is the yes of --yes: the step asks nothing then.
    ``on_request(number, total, words)`` hears each web request before
    it is sent ("ILOSTAT unemployment rate, male"); the screen draws
    its live line from it. The result counts the values that each
    source answered (``counts``) and names the failed requests.

    CHANGED (2026-10-02, benchmarks): each value takes its year by the year
    fallback (nearest_year), and ``years`` of each source records it. The
    saved ``lookups`` of an earlier cache stay.

    CHANGED (2026-10-04, code compare): a full fetch (``rows`` None) also
    keeps the stored series of shortlist.SERIES in the block ``shortlist``.
    Their WDI ids join the one WDI request, and ``counts`` still counts the
    rates of ROW_DEFINITIONS only. The 4 ILOSTAT series of
    shortlist.own_requests get one request each, after the other requests,
    so ``requests`` grows by 4, and a failed one counts as a failed request.
    A fetch that names its rows keeps no block ``shortlist``. CHANGED
    (2026-10-08, empstat benchmark): 5 ILOSTAT series, so ``requests`` grows
    by 5. CHANGED (2026-10-25, benchmark counts): 7 ILOSTAT series, so
    ``requests`` grows by 7. A "count" series keeps its published count of
    each year of the window (shortlist.count_values).

    CHANGED (2026-10-03, ilopop): after the WDI request, a missing total
    population or population aged 15 and over comes from ILOSTAT. Owner,
    2026-10-03: "Yes. take it from ILOSTAT". The fetch then sends one request
    for the population aged 15+ and, for a missing total, one for the
    children aged 0 to 14 (ILOSTAT_POPULATION_SERIES), so ``requests`` grows
    by 1 or 2 after the WDI answer. A WDI value is never replaced. The cache
    block ``population`` records the source, the year and the value of each
    population, and ``population_note`` of the result names the fallback. A
    failed ILOSTAT request gives no value and counts as a failed request. A
    fetch with no WDI request (no WDI row) asks ILOSTAT for no population.
    """
    survey_root = Path(survey_root)
    # CHANGED (2026-10-04, code compare): the full fetch keeps the stored
    # series too.
    full = rows is None
    rows = [row_id for row_id in (rows or list(ROW_DEFINITIONS))
            if row_id in ROW_DEFINITIONS]
    country = str(country).strip()
    lines = fetch_consent_lines(country, year)
    if not consented:
        import child_screen  # noqa: PLC0415

        screen = child_screen.Screen()
        screen.question(lines[0], lines[1:])
        answer = screen.ask("Type yes to fetch them (Enter skips): ", ask)
        if not child_screen.is_yes(answer):
            return {"status": "declined", "consent": lines,
                    "sentence": "You said no. The step fetched nothing."}
    if opener is None:
        opener = _default_opener

    def heard(number: int, total: int, words: str) -> None:
        if on_request is None:
            return
        try:
            on_request(number, total, words)
        except Exception:  # noqa: BLE001 - a screen never stops a fetch
            pass

    sentences: list[str] = []
    failed = {"wdi": 0, "ilostat": 0}
    # CHANGED (2026-10-03, compare): the failed requests that the cache
    # records, so the next run asks the fetch question again. A refusal of
    # the API (an unknown or retired id) is an answer, not a failure.
    unanswered = 0
    indicators = [ROW_DEFINITIONS[row_id]["wdi"] for row_id in rows
                  if ROW_DEFINITIONS[row_id]["wdi"]]
    indicators = list(dict.fromkeys(indicators))
    series = _needed_series(rows)
    own = shortlist.own_requests() if full else []
    requests = (1 if indicators else 0) + len(series) + len(own)
    number = 0
    wdi: dict[str, Any] = {"url": None, "values": {}}
    wdi_error: str | None = None
    if indicators:
        number += 1
        # CHANGED (2026-10-01, B2 new constructions): the same request also
        # fetches the total population. The rate counts stay over the rates.
        # CHANGED (2026-10-01, B4b item 16): and the two series of the
        # population aged 15 and over. The live line keeps its words.
        requested = [*indicators, POPULATION_INDICATOR, *POPULATION_15_INDICATORS]
        # CHANGED (2026-10-04, code compare): and the WDI ids of the stored
        # series, in the same request.
        if full:
            requested += [ind for ind in shortlist.wdi_ids() if ind not in requested]
        heard(number, requests, f"WDI, {len(indicators)} rates and the population")
        try:
            # CHANGED (2026-10-02, benchmarks): the two series of the
            # population aged 15 and over take one common year.
            wdi = fetch_wdi(country, year, requested, opener,
                            together=(POPULATION_15_INDICATORS,))
        except Exception as exc:  # noqa: BLE001 - transport or parse
            wdi = {"url": None,
                   "values": {ind: None for ind in requested},
                   "years": {ind: None for ind in requested}}
            sentences.append(f"the WDI fetch failed: {exc}")
            failed["wdi"] += 1
            unanswered += "refused the request" not in str(exc)
            wdi_error = str(exc)

    # CHANGED (2026-10-03, ilopop): the populations that WDI did not give come
    # from ILOSTAT (owner: "Yes. take it from ILOSTAT"). WDI stays first.
    block = _wdi_population_block(wdi)
    missing = ([kind for kind in (TOTAL, AGED_15_PLUS) if block[kind]["source"] is None]
               if indicators else [])
    # The total population needs the population aged 15+ and the children.
    asked = ([POPULATION_15_SERIES] if missing else []) \
        + ([POPULATION_0_14_SERIES] if TOTAL in missing else [])
    requests += len(asked)
    persons: dict[str, dict[int, float]] = {}
    population_urls: list[str] = []
    for series_id, code in asked:
        number += 1
        heard(number, requests, _REQUEST_WORDS[series_id])
        try:
            found = fetch_ilostat(series_id, country, year, opener,
                                  sex="SEX_T", classif1=code)
        except Exception as exc:  # noqa: BLE001 - transport or parse
            sentences.append(f"the ILOSTAT fetch for {series_id} failed: {exc}")
            failed["ilostat"] += 1
            unanswered += "refused the request" not in str(exc)
            continue
        population_urls.append(found["url"])
        persons[series_id] = persons_by_year(found["rows"])
    block = ilostat_population_block(block, persons.get(POPULATION_15_SERIES[0]),
                                     persons.get(POPULATION_0_14_SERIES[0]), year)
    note = population_note(block, year, wdi_error)
    block["urls"] = population_urls

    # CHANGED (2026-10-02, benchmarks): ``years`` gives the year of each
    # ILOSTAT value.
    ilostat: dict[str, Any] = {"urls": [], "values": {}, "notes": {},
                               "years": {}}
    # CHANGED (2026-10-04, code compare): the rows of a failed request, so a
    # stored series that takes the value of one of them is a failed one.
    failed_rows: set[str] = set()
    for (series_id, sex, classif1), served in series.items():
        number += 1
        heard(number, requests, "ILOSTAT " + _series_label(served))
        try:
            found = fetch_ilostat(series_id, country, year, opener,
                                  sex=sex, classif1=classif1 or "")
        except Exception as exc:  # noqa: BLE001 - transport or parse
            for row_id in served:
                ilostat["values"][row_id] = None
                ilostat["years"][row_id] = None
            sentences.append(f"the ILOSTAT fetch for {series_id} "
                             f"failed: {exc}")
            failed["ilostat"] += 1
            unanswered += "refused the request" not in str(exc)
            if "refused the request" not in str(exc):
                failed_rows.update(served)
            continue
        ilostat["urls"].append(found["url"])
        for row_id in served:
            series_def = ROW_DEFINITIONS[row_id]["ilostat"]
            # CHANGED (2026-10-02, benchmarks): the year fallback.
            if series_def["kind"] == "rate":
                value, used = rate_pick(found["rows"], year)
            else:
                value, used = counts_pick(found["rows"], year,
                                          series_def["category"])
                if value is not None:
                    ilostat["notes"][row_id] = COUNTS_NOTE
            ilostat["values"][row_id] = value
            ilostat["years"][row_id] = used

    # CHANGED (2026-10-04, code compare): the stored series.
    stored: dict[str, Any] | None = None
    if full:
        stored = {"series": {}, "urls": []}
        held_year = int(str(year).strip())
        for item in shortlist.SERIES:
            if item["fetch"] == "wdi":
                if wdi_error is not None and "refused the request" not in wdi_error:
                    entry = {"status": shortlist.FAILED, "year": None, "rows": {}}
                else:
                    entry = shortlist.rate_values(
                        item, _number((wdi.get("values") or {}).get(item["id"])),
                        _year((wdi.get("years") or {}).get(item["id"])))
            elif item["fetch"] == "row":
                if any(row_id in failed_rows for row_id in item["rows"].values()):
                    entry = {"status": shortlist.FAILED, "year": None, "rows": {}}
                else:
                    entry = shortlist.row_values(item, ilostat["values"], ilostat["years"])
            else:
                continue
            stored["series"][shortlist.key(item)] = entry
        for item in own:
            number += 1
            heard(number, requests, f"ILOSTAT {item['title']} (stored series)")
            try:
                found = fetch_ilostat(item["id"], country, year, opener, form="both",
                                      **item.get("filters", {}))
            except Exception as exc:  # noqa: BLE001 - transport or parse
                sentences.append(f"the ILOSTAT fetch for {item['id']} failed: {exc}")
                refused = "refused the request" in str(exc)
                failed["ilostat"] += 1
                unanswered += not refused
                stored["series"][shortlist.key(item)] = {
                    "status": shortlist.NONE if refused else shortlist.FAILED,
                    "year": None, "rows": {}, "error": str(exc)[:200]}
                continue
            stored["urls"].append(found["url"])
            if item["fetch"] == "rate":
                value, used = rate_pick(found["rows"], year)
                entry = shortlist.rate_values(item, value, used)
            elif item["fetch"] == "count":
                # CHANGED (2026-10-25, benchmark counts): the published count
                # of each year of the window, as whole people.
                entry = shortlist.count_values(item, found["rows"], held_year,
                                               YEAR_WINDOW)
            else:
                entry = shortlist.counts_values(item, found["rows"], held_year,
                                                YEAR_WINDOW)
            stored["series"][shortlist.key(item)] = entry

    path = cache_path(survey_root)
    report = {"file": None, "values": {}, "receipts": {}}
    try:
        prior = read_cache(path)
    except ValueError:
        prior = None
    if prior is not None:
        held = (prior.get("sources") or {}).get("report")
        if isinstance(held, dict):
            report = held

    cache = {
        "survey": survey_root.name,
        "country": country,
        "year": year,
        "fetched_utc": _now(),
        "band": BAND,
        "band_note": BAND_NOTE,
        "sources": {"wdi": wdi, "ilostat": ilostat, "report": report},
        "failed_requests": unanswered,
        # CHANGED (2026-10-03, ilopop): the source and the year of each
        # population.
        "population": block,
    }
    # CHANGED (2026-10-04, code compare): the stored series of a full fetch.
    if stored is not None:
        cache[shortlist.BLOCK] = stored
    if prior is not None and _edited_number(prior.get("band")) is not None:
        # A hand-edited band survives a re-fetch.
        cache["band"] = prior["band"]
    # CHANGED (2026-10-02, benchmarks): the saved lookups survive a re-fetch,
    # so a later run repeats no lookup.
    if prior is not None and prior.get("lookups"):
        cache["lookups"] = prior["lookups"]
    _write_json(cache, path)
    counts = {
        "wdi": (sum(1 for indicator in indicators
                    if wdi["values"].get(indicator) is not None), len(indicators)),
        "ilostat": (sum(1 for row_id in ilostat["values"]
                        if ilostat["values"][row_id] is not None),
                    len(ilostat["values"])),
    }
    return {"status": "written", "path": path, "cache": cache,
            "consent": lines, "sentences": sentences, "counts": counts,
            "requests": requests,
            "failed_requests": failed["wdi"] + failed["ilostat"],
            "population_note": note}


# ---------------------------------------------------------------------------
# the lookups (Added 2026-10-02, benchmarks)
# ---------------------------------------------------------------------------


class UnknownIndicator(ValueError):
    """A lookup id of no known form, or an id that the API does not know."""


class BadFilter(UnknownIndicator):
    """A filter of no known form (Added 2026-10-03, compare)."""


def lookup_series(indicator: Any) -> dict[str, Any] | None:
    """The series of one lookup id, or None for an id of no known form.

    A WDI id (_WDI_ID, capital letters) gives {"source": "WDI", "id",
    "label"}. ILOSTAT:<row id> of a row of ROW_DEFINITIONS with an ILOSTAT
    series gives {"source": "ILOSTAT", "id", "row", "series", "label"}.

    CHANGED (2026-10-03, compare): an ILOSTAT series id of an annual series
    (_ILOSTAT_ID, for example POP_XWAP_SEX_AGE_EDU_NB_A), with or without
    the prefix ILOSTAT:, gives {"source": "ILOSTAT", "id", "series": None,
    "label"}. Such a lookup takes filters."""
    text = str(indicator or "").strip()
    prefixed = text[:len(ILOSTAT_PREFIX)].upper() == ILOSTAT_PREFIX.upper()
    if prefixed:
        row_id = text[len(ILOSTAT_PREFIX):].strip()
        row = ROW_DEFINITIONS.get(row_id)
        if row is not None and row.get("ilostat"):
            return {"source": "ILOSTAT", "id": ILOSTAT_PREFIX + row_id,
                    "row": row_id, "series": row["ilostat"],
                    "label": row["label"] + " (ILOSTAT)"}
        text = row_id
    text = text.upper()
    if _ILOSTAT_ID.fullmatch(text):
        return {"source": "ILOSTAT", "id": text, "series": None, "label": text}
    if prefixed or not _WDI_ID.fullmatch(text):
        return None
    return {"source": "WDI", "id": text, "label": WDI_LABELS.get(text, text)}


def check_filters(filters: Any) -> dict[str, str]:
    """The filters of an ILOSTAT lookup in their checked form, sorted by
    name: sex, classif1 and classif2, each a code such as SEX_T,
    AGE_YTHADULT_YGE25 or EDU_ISCED11_3. A blank filter is left out. Another
    name or a code of another form raises BadFilter (Added 2026-10-03,
    compare)."""
    if filters is None:
        return {}
    if not isinstance(filters, dict):
        raise BadFilter("the filters must be an object with sex, classif1 or classif2")
    checked: dict[str, str] = {}
    for name, value in filters.items():
        if name not in FILTER_NAMES:
            raise BadFilter(f"{str(name)[:30]!r} is not a filter: use sex, classif1 "
                            "or classif2")
        if value is None or str(value).strip() == "":
            continue
        code = str(value).strip().upper()
        if not _FILTER_CODE.fullmatch(code):
            raise BadFilter(f"{str(value)[:48]!r} is not a filter code, such as SEX_T, "
                            "AGE_YTHADULT_YGE25 or EDU_ISCED11_3")
        checked[name] = code
    return dict(sorted(checked.items()))


def filters_text(filters: dict[str, str] | None) -> str:
    """"classif1=AGE_YTHADULT_YGE25;sex=SEX_T", or "" with no filter."""
    return ";".join(f"{name}={code}" for name, code in sorted((filters or {}).items()))


def lookup_key(series_id: str, year: int | str,
               filters: dict[str, str] | None = None) -> str:
    """The key of one lookup in the cache: "<id>|<year>".

    CHANGED (2026-10-03, compare): a lookup with filters has the key
    "<id>|<filters_text>|<year>". A key with no filter is as before."""
    if filters:
        return f"{series_id}|{filters_text(filters)}|{int(str(year).strip())}"
    return f"{series_id}|{int(str(year).strip())}"


def _raw_cache(path: Path) -> dict[str, Any]:
    """The cache file as it is, for a write that keeps every part; {} when
    the file is missing. A file that is not readable JSON raises
    ValueError, so a lookup never overwrites a broken hand-edit."""
    if not path.is_file():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} must hold one JSON object")
    return value


def saved_lookup(path: Path | str, series_id: str,
                 year: int | str,
                 filters: dict[str, str] | None = None) -> dict[str, Any] | None:
    """The saved answer of one lookup, or None. Reading never touches the
    network."""
    try:
        held = _raw_cache(Path(path)).get("lookups")
    except (OSError, ValueError):
        return None
    if not isinstance(held, dict):
        return None
    found = held.get(lookup_key(series_id, year, filters))
    return dict(found) if isinstance(found, dict) else None


def _save_lookup(path: Path, key: str, answer: dict[str, Any], *,
                 country: str, year: int) -> None:
    """Add one answer to the "lookups" part of the cache. Every other part
    of the file stays as it is."""
    held = _raw_cache(path)
    if not held:
        held = {"survey": None, "country": country, "year": year,
                "band": BAND, "band_note": BAND_NOTE, "sources": {}}
    lookups = held.get("lookups")
    lookups = dict(lookups) if isinstance(lookups, dict) else {}
    lookups[key] = answer
    held["lookups"] = lookups
    _write_json(held, path)


def lookup(path: Path | str, *, country: str, survey_year: int | str,
           indicator: Any, year: int | str | None = None,
           opener=None, filters: Any = None) -> tuple[dict[str, Any], bool]:
    """One value of a WDI indicator or an ILOSTAT series for the country.

    The value takes the asked year (the survey year by default) when it has
    one, else the nearest year with a value at most YEAR_WINDOW years away,
    in one request. The answer is {"indicator", "source", "label", "status"
    ("found" or "none"), "value", "year", "asked_year", "survey_year"}. It
    is saved in the "lookups" part of benchmarks.json, a missing value
    included, so a repeat makes no web call. The second item is True when a
    web call was made.

    An id of no known form, and an id that the API does not know, raise
    UnknownIndicator; the second is saved, so it is not asked again. A
    failed call raises the error of the transport or the parse, and nothing
    is saved, so a later lookup tries again. An answer that is not the
    expected data (an HTML page in place of the WDI JSON or the ILOSTAT CSV)
    is a failed call. What leaves the machine is the
    country code, the years and the id, in a URL.

    CHANGED (2026-10-03, compare): an ILOSTAT series id (lookup_series)
    takes ``filters`` (check_filters), and its answer also holds the rows
    of breakdown_pick: "rows", "breakdown", "fixed", "unit", "data_source"
    and "other_sources", with "filters". A filter on another id raises
    BadFilter. The filter codes leave the machine too."""
    path = Path(path)
    series = lookup_series(indicator)
    if series is None:
        raise UnknownIndicator(
            f"{str(indicator)[:60]!r} is not a WDI indicator id (such as "
            "SP.POP.TOTL) or an ILOSTAT series (such as "
            "ILOSTAT:unemployment_rate or POP_XWAP_SEX_AGE_EDU_NB_A)")
    checked = check_filters(filters)
    wide = series["source"] == "ILOSTAT" and series.get("series") is None
    if checked and not wide:
        raise BadFilter("only an ILOSTAT series id, such as "
                        "POP_XWAP_SEX_AGE_EDU_NB_A, takes filters")
    survey = int(str(survey_year).strip())
    asked = survey if year is None else int(str(year).strip())
    key = lookup_key(series["id"], asked, checked)
    saved = saved_lookup(path, series["id"], asked, checked)
    if saved is not None:
        if saved.get("status") == "unknown":
            raise UnknownIndicator(str(saved.get("reason") or "unknown id"))
        return saved, False
    opener = opener or _default_opener
    country = str(country).strip()
    extra: dict[str, Any] = {}
    try:
        if series["source"] == "WDI":
            found = fetch_wdi(country, asked, [series["id"]], opener)
            value = found["values"].get(series["id"])
            used = found["years"].get(series["id"])
        elif wide:
            found = fetch_ilostat(series["id"], country, asked, opener, form="both",
                                  **checked)
            extra = breakdown_pick(found["rows"], asked)
            value, used = extra.pop("value"), extra.pop("year")
            extra.pop("status")
            label = extra.pop("label")
            if label:
                series = {**series, "label": label}
            extra = {"filters": checked, **extra}
            if not extra["rows"]:
                value = None
        else:
            spec = series["series"]
            found = fetch_ilostat(spec["id"], country, asked, opener,
                                  sex=spec["sex"], classif1=spec.get("classif1") or "")
            if spec["kind"] == "rate":
                value, used = rate_pick(found["rows"], asked)
            else:
                value, used = counts_pick(found["rows"], asked, spec["category"])
    except ValueError as error:
        if "refused the request" not in str(error):
            raise
        _save_lookup(path, key, {"indicator": series["id"], "source": series["source"],
                                 "status": "unknown", "reason": str(error)[:200]},
                     country=country, year=survey)
        raise UnknownIndicator(str(error)) from None
    found_any = value is not None or bool(extra.get("rows"))
    answer = {"indicator": series["id"], "source": series["source"],
              "label": series["label"],
              "status": "found" if found_any else "none",
              "value": value, "year": used if found_any else None,
              "asked_year": asked, "survey_year": survey, **extra}
    _save_lookup(path, key, answer, country=country, year=survey)
    return answer, True


# ---------------------------------------------------------------------------
# the catalogues and the search (Added 2026-10-03, compare)
# ---------------------------------------------------------------------------


def catalogue_path(survey_root: Path | str) -> Path:
    """benchmark_catalogues.json, next to benchmarks.json."""
    return cache_path(survey_root).with_name(CATALOGUE_NAME)


def _ilostat_catalogue(text: str) -> list[dict[str, Any]]:
    """The annual series of the ILOSTAT catalogue (a CSV): the id, the
    title, the years and the breakdowns."""
    reader = csv.DictReader(io.StringIO(text))
    header = {str(name).strip() for name in reader.fieldnames or ()}
    if not {"id", "indicator.label", "freq"} <= header:
        raise ValueError("the ILOSTAT catalogue is not the expected CSV: its header "
                         "has no id, indicator.label and freq columns")
    series: list[dict[str, Any]] = []
    for row in reader:
        series_id = str(row.get("id") or "").strip()
        if str(row.get("freq") or "").strip() != "A" or not _ILOSTAT_ID.fullmatch(series_id):
            continue
        start, end = _year(row.get("data.start")), _year(row.get("data.end"))
        series.append({
            "id": series_id,
            "title": " ".join(str(row.get("indicator.label") or "").split()),
            "years": f"{start}-{end}" if start and end else None,
            "breakdowns": " ".join(str(row.get("classif.labels") or "").split()) or None,
        })
    if not series:
        raise ValueError("the ILOSTAT catalogue holds no annual series")
    return series


def _wdi_catalogue(text: str) -> list[dict[str, Any]]:
    """The indicators of the WDI list (source 2): the id, the title and the
    topics. An id of another form than _WDI_ID is left out, because the
    lookup refuses it."""
    body = json.loads(text)
    refusal = _wdi_refusal(body)
    if refusal is not None:
        raise ValueError(f"the WDI API refused the request: {refusal}")
    rows = body[1] if isinstance(body, list) and len(body) > 1 else None
    series: list[dict[str, Any]] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        series_id = str(row.get("id") or "").strip()
        if not _WDI_ID.fullmatch(series_id):
            continue
        topics = [" ".join(str(item.get("value") or "").split())
                  for item in row.get("topics") or [] if isinstance(item, dict)]
        series.append({"id": series_id,
                       "title": " ".join(str(row.get("name") or "").split()),
                       "topics": ", ".join(item for item in topics if item) or None})
    if not series:
        raise ValueError("the WDI list holds no indicator")
    return series


CATALOGUES = {
    "ilostat": (ILOSTAT_TOC_URL, _ilostat_catalogue),
    "wdi": (WDI_LIST_URL, _wdi_catalogue),
}


def load_catalogue(path: Path | str, source: str,
                   opener=None) -> tuple[list[dict[str, Any]], bool]:
    """(the series of one catalogue, True when this call downloaded it).

    The first call downloads the catalogue ("ilostat" or "wdi") with one GET
    and keeps it in benchmark_catalogues.json; a later call reads the file
    and makes no web call. A failed download raises its error and keeps
    nothing, so a later call tries again. The GET sends no survey data and
    no country code."""
    url, parse = CATALOGUES[source]
    path = Path(path)
    try:
        held = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        held = {}
    held = held if isinstance(held, dict) else {}
    entry = held.get(source)
    if isinstance(entry, dict) and isinstance(entry.get("series"), list) \
            and entry["series"]:
        return [item for item in entry["series"] if isinstance(item, dict)], False
    series = parse(_text((opener or _default_opener)(url)))
    held[source] = {"url": url, "fetched_utc": _now(), "series": series}
    _write_json(held, path)
    return series, True


def _stems(text: Any) -> list[str]:
    """The words of a text, folded, each cut to its first 6 letters, so
    "education" and "educational" match."""
    return [word[:6] for word in re.findall(r"[a-z0-9]+", str(text).casefold())]


def search_catalogue(series: list[dict[str, Any]], words: Any, *,
                     limit: int = SEARCH_LIMIT) -> list[dict[str, Any]]:
    """The series of a catalogue that best match the words: at most
    ``limit``. A series scores one point for each word of the search that
    starts a word of its title or its id. The best score comes first, then
    the shorter title, then the order of the catalogue. A series with no
    point is left out."""
    wanted = [word[:6] for word in dict.fromkeys(
        re.findall(r"[a-z0-9]+", str(words).casefold())) if word not in _STOP_WORDS]
    wanted = list(dict.fromkeys(wanted))
    if not wanted:
        return []
    scored = []
    for index, item in enumerate(series):
        title = str(item.get("title") or "")
        held = _stems(title + " " + re.sub(r"[_.]", " ", str(item.get("id") or "")))
        score = sum(1 for word in wanted if any(stem.startswith(word) for stem in held))
        if score:
            scored.append((-score, len(title), index, item))
    scored.sort(key=lambda entry: entry[:3])
    return [dict(entry[3]) for entry in scored[:limit]]


# ---------------------------------------------------------------------------
# the fetch CLI
# ---------------------------------------------------------------------------


def _context_identity(survey_root: Path | str) -> tuple[str, str]:
    """The country and the year of the survey.

    The saved survey context (survey_context.json) wins when it exists,
    because an earlier run may have saved it. The harmonization-2
    branch removed survey_context.py, which wrote that file, so without
    it the folder name CCC_YYYY_SURV gives the country and the year, the
    way template_locals splits it.
    """
    import question_index  # noqa: PLC0415

    path = (question_index.harmonization_folder(survey_root)
            / "survey_context.json")
    if Path(path).is_file():
        try:
            context = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(
                f"the survey context {path} is not readable: {exc}. Move "
                "it out of the folder, and the fetch uses the folder "
                "name; nothing was fetched.") from exc
        country = str(context.get("country") or "").strip()
        year = str(context.get("year") or "").strip()
        if not country or not year:
            raise ValueError(
                f"the survey context {path} names no country or year. "
                "Fill it before the fetch; nothing was fetched.")
        return country, year
    if str(CODES / "assembly") not in sys.path:
        sys.path.insert(0, str(CODES / "assembly"))
    import template_locals  # noqa: PLC0415

    name = Path(survey_root).name
    split = template_locals._NAME.fullmatch(name)
    if not split:
        raise ValueError(
            f"the folder name {name} does not split into CCC_YYYY_SURV, "
            "and no survey context names the country and the year; "
            "nothing was fetched.")
    country, year, _ = split.groups()
    return country, year


def fetch_result_lines(result: dict[str, Any], screen: Any, *,
                       seconds: float | None = None) -> None:
    """The one result line of the fetch, in the words of the mock.

    "✓ benchmark rates: WDI 9 of 9 · ILOSTAT 11 of 11 · 0:09". A fetch
    whose web requests all failed gets the yellow line of section
    14.6; the run goes on, and the cache keeps no value for it.

    CHANGED (2026-10-03, ilopop): a population from ILOSTAT adds one dim line
    under the result line that names the fallback, for example "WDI did not
    answer; the population comes from ILOSTAT (UN estimates)." (owner: "Yes.
    take it from ILOSTAT").
    """
    import progress  # noqa: PLC0415

    status = str(result.get("status"))
    if status == "declined":
        screen.dim(str(result.get("sentence")))
        return
    if status != "written":
        screen.mark("flag", "benchmark rates: the fetch stopped with an "
                            "error.", whole=True)
        return
    counts = result.get("counts") or {}
    wdi = counts.get("wdi") or (0, 0)
    ilostat = counts.get("ilostat") or (0, 0)
    text = screen.join(f"benchmark rates: WDI {wdi[0]} of {wdi[1]}",
                       f"ILOSTAT {ilostat[0]} of {ilostat[1]}")
    detail = [progress.task_clock(seconds)] if seconds is not None else []
    failed = int(result.get("failed_requests") or 0)
    requests = int(result.get("requests") or 0)
    note = result.get("population_note")
    if failed and failed >= requests:
        screen.mark("flag", text + ". The web requests failed.", whole=True)
    elif failed:
        screen.mark("flag", screen.join(
            text, progress.count(failed, "web request") + " failed"),
            detail=detail)
    else:
        screen.mark("done", text, detail=detail)
        if note:
            screen.dim(str(note), 4)
        return
    if note:
        screen.dim(str(note), 4)
    for sentence in result.get("sentences") or []:
        screen.dim(sentence[:1].upper() + sentence[1:], 4)
    screen.dim("The cache keeps no value for a failed request. The next "
               "fetch tries again.", 4)


def main(argv: list[str] | None = None, *, opener=None,
         ask=None) -> int:
    """The fetch CLI: one consented web fetch into the survey's cache.

    The country and the year come from the saved survey context or the
    folder name (``_context_identity``), so the caller passes only the
    folder. ``--yes`` is the consent of a
    run with no person; without it the plain question is asked.
    Inside the pilot the step prints its live line ("request 3 of 7 ·
    ILOSTAT unemployment rate, male · 0:04") and one result line.
    """
    import argparse  # noqa: PLC0415
    import child_screen  # noqa: PLC0415
    import progress  # noqa: PLC0415

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder whose benchmark rates "
                             "are fetched")
    parser.add_argument("--yes", action="store_true",
                        help="the consent for a run with no person")
    args = parser.parse_args(argv)
    screen = child_screen.Screen()
    try:
        country, year = _context_identity(args.survey_dir)
    except ValueError as exc:
        screen.mark("fail", "The survey context cannot be read.", whole=True)
        screen.line(str(exc), 4)
        return 1
    if args.yes and not progress.quiet():
        lines = fetch_consent_lines(country, year)
        screen.question(lines[0], lines[1:])
        screen.dim("You gave --yes, so the step fetches without a "
                   "question.")
    now = {"number": 0, "total": 0, "words": ""}

    def task(live) -> list[str]:
        if not now["number"]:
            return ["starting", live.clock()]
        return [f"request {now['number']} of {now['total']}", now["words"],
                live.clock()]

    live = child_screen.Live(screen, task, survey=args.survey_dir)

    def heard(number: int, total: int, words: str) -> None:
        now.update(number=number, total=total, words=words)
        if number == 1:
            if not progress.quiet():
                screen.running("Now running the benchmark fetch from WDI "
                               "and ILOSTAT (free)...")
            live.start()
        live.redraw()

    try:
        result = build_cache(args.survey_dir, country=country, year=year,
                             opener=opener, ask=ask, on_request=heard,
                             consented=args.yes)
    finally:
        live.finish()
    fetch_result_lines(result, screen,
                       seconds=live.elapsed() if now["number"] else None)
    status = str(result.get("status"))
    if status == "written":
        return 0
    return 0 if status == "declined" else 1


if __name__ == "__main__":
    import child_screen  # noqa: E402

    raise SystemExit(child_screen.guarded(main))
