"""The stored series of each GLD variable, and how the fetch keeps them.

Added (2026-10-04, code compare). Owner, 2026-10-04: "so it shoudl
shortlist the relevant indicators already in our series rather than looking
up the entire series... and its just code i dont understand why its using
reasoning? its just code you can run", then "yes, do that shortlist, include
occupation... but sometimes we will ask for variables outside the series, we
need to ask that first". He approved the mockup with "yes".

The shortlist is a fixed table. Each GLD variable has its measures (what
code computes as ours from the card's result) and its series (the published
figures that the benchmark fetch keeps in benchmarks.json). No model
chooses a series, and no model computes a number.

The pairings:

* lstatus, aged 15+: the unemployment rate is lstatus 2 among 1 and 2 (WDI
  SL.UEM.TOTL.ZS, ILOSTAT UNE_DEAP_SEX_AGE_RT_A); the employment to
  population ratio is lstatus 1 among every code (WDI SL.EMP.TOTL.SP.ZS,
  ILOSTAT EMP_DWAP_SEX_AGE_RT_A); the labor force participation rate is
  lstatus 1 and 2 among every code (ILOSTAT EAP_DWAP_SEX_AGE_RT_A).
* educat7, aged 25+: educat7 >= 3 is the share with ISCED-11 level 1 to 8
  (WDI SE.PRM.CUAT.ZS, at least completed primary), and educat7 >= 5 is the
  share with ISCED-11 level 3 to 8 (WDI SE.SEC.CUAT.UP.ZS, at least
  completed upper secondary). The ILOSTAT side is POP_XWAP_SEX_AGE_EDU_NB_A
  (counts, sex=SEX_T, classif1=AGE_YTHADULT_YGE25): the levels over the
  total, less the level that is not stated (EDU_ISCED11_9), because a blank
  educat7 is not in ours either. GLD primary complete is ISCED 1 completed,
  and GLD secondary complete is ISCED 3 completed, as in the comparison of
  educat7 since 2026-10-02 ("ILOSTAT ISCED 3 to 8 vs ours educat7 >= 5").
* industrycat10, the employed aged 15+: agriculture is code 1, industry is
  codes 2 to 5 (mining, manufacturing, utilities, construction) and services
  are codes 6 to 10, as the sector checks of the GLD validation code
  (checks_external.py) pair them. WDI SL.AGR.EMPL.ZS, SL.IND.EMPL.ZS and
  SL.SRV.EMPL.ZS; ILOSTAT EMP_TEMP_SEX_ECO_NB_A, the broad sector over the
  total (the rows share_agriculture, share_industry and share_services of
  ROW_DEFINITIONS, so the fetch asks no second time).
* occup, the employed aged 15+: each ISCO-08 major group is one GLD code of
  the same number. ISCO group 0 (armed forces) is GLD occup 10, "Armed
  forces occupations" in contract_occup.json. ILOSTAT EMP_TEMP_SEX_OCU_NB_A
  (counts, sex=SEX_T): each group over OCU_ISCO08_TOTAL.
* empstat, the employed aged 15+: each status in employment is one GLD code
  among every code. CHANGED (2026-10-08, empstat benchmark): it was the wage
  worker share only. Owner, 2026-10-08: "why ILOStat estimates only showing
  paid employee, how about self-employed, etc???". ILOSTAT
  EMP_TEMP_SEX_STE_NB_A (counts, sex=SEX_T): each ICSE-93 status over
  STE_ICSE93_TOTAL, paired as the GLD validation code pairs them (external.py
  ICSE_TO_EMPSTAT): ICSE 1 employees is 1 Paid employee, 5 contributing
  family workers is 2 Non-paid employee, 2 employers is 3 Employer, 3
  own-account workers is 4 Self-employed, and 4 members of producers'
  cooperatives and 6 workers not classifiable by status are 5 Other. A
  status with no published count gives no row. WDI: SL.EMP.WORK.ZS is 1,
  SL.FAM.WORK.ZS is 2 and SL.EMP.MPYR.ZS is 3. WDI SL.EMP.SELF.ZS is not
  used: it holds employers, own-account workers, cooperative members and
  contributing family workers, so it is not code 4.
* urban: urban 1 among every code (WDI SP.URB.TOTL.IN.ZS).
* male: the female share, male 0 among every code (WDI SP.POP.TOTL.FE.ZS).
* weight: the populations, as before (the weight card).

"Among every code" is every code of the card's result that is not blank.
Ours uses the approved weight, and the approved age for an age group.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

# The block of benchmarks.json that holds the stored series.
BLOCK = "shortlist"
# The status of one stored series.
FOUND = "found"
NONE = "none"
FAILED = "failed"

_AGE15 = {"sex": "SEX_T", "classif1": "AGE_YTHADULT_YGE15"}
_AGE25 = {"sex": "SEX_T", "classif1": "AGE_YTHADULT_YGE25"}


def _isced(low: int) -> tuple[str, ...]:
    """The ILOSTAT codes of the ISCED-11 levels ``low`` to 8."""
    return tuple(f"EDU_ISCED11_{level}" for level in range(low, 9))


# The measures of each variable: the key, the label of the card row and the
# ours of code (codes, among, age_min). among None is every code that is not
# blank. ``base`` heads the table, and ``unit`` counts the rows in the line
# of a covered request ("10 groups", as in the mockup).
_EMPLOYED = "share of the employed"
_OCCUPATIONS = (
    (1, "Managers"), (2, "Professionals"), (3, "Technicians and associates"),
    (4, "Clerical support workers"), (5, "Service and sales workers"),
    (6, "Skilled agricultural workers"), (7, "Craft and trades workers"),
    (8, "Plant and machine operators"), (9, "Elementary occupations"),
    (10, "Armed forces"))
# The GLD empstat codes (contract_empstat.json), their keys and labels, and
# the ILOSTAT ICSE-93 codes of each (Added 2026-10-08, empstat benchmark).
_STATUSES = (
    (1, "wage", "Paid employee"), (2, "non_paid", "Non-paid employee"),
    (3, "employer", "Employer"), (4, "self_employed", "Self-employed"),
    (5, "other", "Other"))
_ICSE93 = {"wage": ("STE_ICSE93_1",), "non_paid": ("STE_ICSE93_5",),
           "employer": ("STE_ICSE93_2",), "self_employed": ("STE_ICSE93_3",),
           "other": ("STE_ICSE93_4", "STE_ICSE93_6")}
MEASURES: dict[str, dict[str, Any]] = {
    "lstatus": {"base": "aged 15+", "unit": "row", "rows": (
        ("unemployment_rate", "unemployment rate",
         {"codes": [2], "among": [1, 2], "age_min": 15}),
        ("employment_to_population", "employment to population",
         {"codes": [1], "among": None, "age_min": 15}),
        ("labor_force_participation", "labor force participation",
         {"codes": [1, 2], "among": None, "age_min": 15}))},
    "educat7": {"base": "aged 25+", "unit": "row", "rows": (
        ("at_least_3", "educat7 >= 3 (primary complete)",
         {"codes": [3, 4, 5, 6, 7], "among": None, "age_min": 25}),
        ("at_least_5", "educat7 >= 5 (secondary complete)",
         {"codes": [5, 6, 7], "among": None, "age_min": 25}))},
    "industrycat10": {"base": _EMPLOYED, "unit": "row", "rows": (
        ("agriculture", "agriculture (1)",
         {"codes": [1], "among": None, "age_min": 15}),
        ("industry", "industry (2 to 5)",
         {"codes": [2, 3, 4, 5], "among": None, "age_min": 15}),
        ("services", "services (6 to 10)",
         {"codes": [6, 7, 8, 9, 10], "among": None, "age_min": 15}))},
    "occup": {"base": _EMPLOYED, "unit": "group", "rows": tuple(
        (f"occup_{code}", f"{code} {label}",
         {"codes": [code], "among": None, "age_min": 15})
        for code, label in _OCCUPATIONS)},
    # CHANGED (2026-10-08, empstat benchmark): every code, not code 1 only.
    # The key of code 1 stays "wage", so a benchmarks.json of before still
    # gives its value.
    "empstat": {"base": _EMPLOYED, "unit": "row", "rows": tuple(
        (name, f"{code} {label}", {"codes": [code], "among": None, "age_min": 15})
        for code, name, label in _STATUSES)},
    "urban": {"base": "share of the population", "unit": "row", "rows": (
        ("urban", "1 Urban", {"codes": [1], "among": None}),)},
    "male": {"base": "share of the population", "unit": "row", "rows": (
        ("female", "0 Female", {"codes": [0], "among": None}),)},
}
VARIABLES = tuple(MEASURES)

# The stored series. ``fetch`` says how the fetch gets the values: "wdi"
# from the one WDI request, "row" from a row of ROW_DEFINITIONS (no second
# request), "rate" from a request of its own for a published rate, "counts"
# from a request of its own for published counts. ``rows`` maps each
# measure to what serves it: None for a "wdi" or "rate" series, the row of
# ROW_DEFINITIONS for "row", and the codes of the published part for
# "counts". A "counts" series names the column of its codes (dimension), the
# code of the total and the codes that the total loses (unstated).
SERIES: tuple[dict[str, Any], ...] = (
    {"variable": "lstatus", "source": "WDI", "id": "SL.UEM.TOTL.ZS", "fetch": "wdi",
     "title": "unemployment rate, aged 15+", "rows": {"unemployment_rate": None}},
    {"variable": "lstatus", "source": "WDI", "id": "SL.EMP.TOTL.SP.ZS", "fetch": "wdi",
     "title": "employment to population ratio, aged 15+",
     "rows": {"employment_to_population": None}},
    {"variable": "lstatus", "source": "ILOSTAT", "id": "UNE_DEAP_SEX_AGE_RT_A",
     "fetch": "row", "title": "unemployment rate by sex and age, 15+",
     "rows": {"unemployment_rate": "unemployment_rate"}},
    {"variable": "lstatus", "source": "ILOSTAT", "id": "EMP_DWAP_SEX_AGE_RT_A",
     "fetch": "rate", "filters": _AGE15,
     "title": "employment to population ratio by sex and age, 15+",
     "rows": {"employment_to_population": None}},
    {"variable": "lstatus", "source": "ILOSTAT", "id": "EAP_DWAP_SEX_AGE_RT_A",
     "fetch": "rate", "filters": _AGE15,
     "title": "labour force participation rate by sex and age, 15+",
     "rows": {"labor_force_participation": None}},
    {"variable": "educat7", "source": "WDI", "id": "SE.PRM.CUAT.ZS", "fetch": "wdi",
     "title": "at least completed primary education, population 25+",
     "rows": {"at_least_3": None}},
    {"variable": "educat7", "source": "WDI", "id": "SE.SEC.CUAT.UP.ZS", "fetch": "wdi",
     "title": "at least completed upper secondary education, population 25+",
     "rows": {"at_least_5": None}},
    {"variable": "educat7", "source": "ILOSTAT", "id": "POP_XWAP_SEX_AGE_EDU_NB_A",
     "fetch": "counts", "filters": _AGE25, "dimension": "classif2",
     "total": "EDU_ISCED11_TOTAL", "unstated": ("EDU_ISCED11_9",),
     "words": "ISCED-11 levels",
     "title": "working-age population by sex, age and education, 25+",
     "rows": {"at_least_3": _isced(1), "at_least_5": _isced(3)}},
    {"variable": "industrycat10", "source": "WDI", "id": "SL.AGR.EMPL.ZS",
     "fetch": "wdi", "title": "employment in agriculture",
     "rows": {"agriculture": None}},
    {"variable": "industrycat10", "source": "WDI", "id": "SL.IND.EMPL.ZS",
     "fetch": "wdi", "title": "employment in industry", "rows": {"industry": None}},
    {"variable": "industrycat10", "source": "WDI", "id": "SL.SRV.EMPL.ZS",
     "fetch": "wdi", "title": "employment in services", "rows": {"services": None}},
    {"variable": "industrycat10", "source": "ILOSTAT", "id": "EMP_TEMP_SEX_ECO_NB_A",
     "fetch": "row", "words": "broad sectors",
     "title": "employment by sex and economic activity",
     "rows": {"agriculture": "share_agriculture", "industry": "share_industry",
              "services": "share_services"}},
    {"variable": "occup", "source": "ILOSTAT", "id": "EMP_TEMP_SEX_OCU_NB_A",
     "fetch": "counts", "filters": {"sex": "SEX_T"}, "dimension": "classif1",
     "total": "OCU_ISCO08_TOTAL", "unstated": (), "words": "ISCO-08 major groups",
     "title": "employment by sex and occupation",
     "rows": {f"occup_{code}": (f"OCU_ISCO08_{code % 10}",)
              for code, _label in _OCCUPATIONS}},
    {"variable": "empstat", "source": "WDI", "id": "SL.EMP.WORK.ZS", "fetch": "wdi",
     "title": "wage and salaried workers", "rows": {"wage": None}},
    # CHANGED (2026-10-08, empstat benchmark): two WDI series of the same
    # statuses, and the ILOSTAT series in the "counts" form (it was the row
    # share_paid_employee). ``skip_empty``: a row with no value shows no row.
    {"variable": "empstat", "source": "WDI", "id": "SL.FAM.WORK.ZS", "fetch": "wdi",
     "title": "contributing family workers", "rows": {"non_paid": None}},
    {"variable": "empstat", "source": "WDI", "id": "SL.EMP.MPYR.ZS", "fetch": "wdi",
     "title": "employers", "rows": {"employer": None}},
    {"variable": "empstat", "source": "ILOSTAT", "id": "EMP_TEMP_SEX_STE_NB_A",
     "fetch": "counts", "filters": {"sex": "SEX_T"}, "dimension": "classif1",
     "total": "STE_ICSE93_TOTAL", "unstated": (), "words": "ICSE-93 statuses",
     "skip_empty": True, "title": "employment by sex and status in employment",
     "rows": dict(_ICSE93)},
    {"variable": "urban", "source": "WDI", "id": "SP.URB.TOTL.IN.ZS", "fetch": "wdi",
     "title": "urban population", "rows": {"urban": None}},
    {"variable": "male", "source": "WDI", "id": "SP.POP.TOTL.FE.ZS", "fetch": "wdi",
     "title": "female population", "rows": {"female": None}},
)


def key(series: Mapping[str, Any]) -> str:
    """The key of one series in the block: "<source> <id>"."""
    return f"{series['source']} {series['id']}"


def series_of(variable: str) -> list[dict[str, Any]]:
    """The stored series of one variable, in their order."""
    return [dict(item) for item in SERIES if item["variable"] == variable]


def wdi_ids() -> list[str]:
    """The WDI ids of the stored series, for the one WDI request."""
    return list(dict.fromkeys(item["id"] for item in SERIES if item["fetch"] == "wdi"))


def own_requests() -> list[dict[str, Any]]:
    """The series that need an ILOSTAT request of their own."""
    return [dict(item) for item in SERIES if item["fetch"] in {"rate", "counts"}]


def measure_rows(variable: str) -> list[tuple[str, str, dict[str, Any]]]:
    """(key, label, ours) of each measure of one variable."""
    return list((MEASURES.get(variable) or {}).get("rows") or ())


# ---------------------------------------------------------------------------
# the parse of the fetch (benchmarks.build_cache calls these)
# ---------------------------------------------------------------------------


def _number(value: Any) -> float | None:
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def _year(value: Any) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def nearest_years(years: Sequence[int], year: int, window: int) -> list[int]:
    """The years within ``window`` of ``year``, nearest first; on a tie the
    earlier year first (the year fallback of benchmarks.nearest_year)."""
    return sorted({item for item in years if abs(item - year) <= window},
                  key=lambda item: (abs(item - year), item))


def counts_values(series: Mapping[str, Any], rows: Sequence[Mapping[str, Any]],
                  year: int, window: int) -> dict[str, Any]:
    """The shares of one "counts" series: {"status", "year", "rows",
    "data_source"}.

    The year is the nearest year (window) whose total is above 0 and that
    gives a value to at least one row. A year can hold the rows of several
    data sources; the rows of the first source of that year are used, as in
    benchmarks.breakdown_pick. A row's value is the sum of its codes over
    the total less the unstated codes, in percent to one decimal. A row
    whose codes are all absent has no value."""
    dimension = series["dimension"]
    by_year: dict[int, list[Mapping[str, Any]]] = {}
    for row in rows:
        found = _year(row.get("time"))
        if found is not None and _number(row.get("obs_value")) is not None:
            by_year.setdefault(found, []).append(row)
    for picked in nearest_years(list(by_year), year, window):
        held = by_year[picked]

        def source_of(row: Mapping[str, Any]) -> str:
            return str(row.get("source.label") or row.get("source") or "")

        first = source_of(held[0])
        codes: dict[str, float] = {}
        for row in held:
            if source_of(row) == first:
                codes.setdefault(str(row.get(dimension)), _number(row.get("obs_value")))
        total = codes.get(series["total"])
        if total is None:
            continue
        total -= sum(codes.get(code) or 0.0 for code in series.get("unstated") or ())
        if total <= 0:
            continue
        values: dict[str, Any] = {}
        for name, picks in series["rows"].items():
            present = [codes[code] for code in picks if code in codes]
            values[name] = ({"value": round(100.0 * sum(present) / total, 1),
                             "year": picked} if present else None)
        if any(item is not None for item in values.values()):
            return {"status": FOUND, "year": picked, "rows": values,
                    "data_source": first or None}
    return {"status": NONE, "year": None, "rows": {}, "data_source": None}


def rate_values(series: Mapping[str, Any], value: float | None,
                used: int | None) -> dict[str, Any]:
    """The entry of one "rate", "wdi" or one-row series."""
    if value is None:
        return {"status": NONE, "year": None, "rows": {}}
    return {"status": FOUND, "year": used,
            "rows": {name: {"value": value, "year": used} for name in series["rows"]}}


def row_values(series: Mapping[str, Any], values: Mapping[str, Any],
               years: Mapping[str, Any]) -> dict[str, Any]:
    """The entry of one "row" series: each measure takes the value and the
    year of its row of ROW_DEFINITIONS."""
    rows: dict[str, Any] = {}
    for name, row_id in series["rows"].items():
        value = _number(values.get(row_id)) if values.get(row_id) is not None else None
        rows[name] = ({"value": value, "year": _year(years.get(row_id))}
                      if value is not None else None)
    found = [item for item in rows.values() if item is not None]
    if not found:
        return {"status": NONE, "year": None, "rows": {}}
    return {"status": FOUND, "year": found[0]["year"], "rows": rows}


# ---------------------------------------------------------------------------
# the reading of the cache
# ---------------------------------------------------------------------------


def held(cache: Mapping[str, Any] | None) -> bool:
    """True when the cache holds the block of the stored series."""
    return isinstance(cache, Mapping) and isinstance(cache.get(BLOCK), Mapping)


def stored(cache: Mapping[str, Any] | None, variable: str) -> list[dict[str, Any]] | None:
    """The stored series of one variable with their saved values, or None
    when the cache holds no block of stored series (a cache from before
    2026-10-04, or no fetch). Each item is the series of SERIES with
    "status", "year" (of the series), "rows" ({measure: {"value", "year"}
    or None}),
    "data_source" and "error". Reading never touches the network, and a
    hand-edit that is not a number is no value."""
    if not held(cache):
        return None
    block = cache[BLOCK].get("series")
    block = block if isinstance(block, Mapping) else {}
    found: list[dict[str, Any]] = []
    for series in series_of(variable):
        entry = block.get(key(series))
        entry = entry if isinstance(entry, Mapping) else {}
        rows: dict[str, Any] = {}
        saved = entry.get("rows") if isinstance(entry.get("rows"), Mapping) else {}
        for name in series["rows"]:
            item = saved.get(name)
            value = _number(item.get("value")) if isinstance(item, Mapping) else None
            rows[name] = ({"value": value, "year": _year(item.get("year"))}
                          if value is not None else None)
        status = entry.get("status")
        if status not in {FOUND, NONE, FAILED}:
            status = NONE
        if status == FOUND and not any(rows.values()):
            status = NONE
        found.append({**series, "status": status, "year": _year(entry.get("year")),
                      "rows": rows, "data_source": entry.get("data_source"),
                      "error": entry.get("error")})
    return found


# ---------------------------------------------------------------------------
# the search of the agent: the shortlist first
# ---------------------------------------------------------------------------


def search_hits(variables: Sequence[str], source: str, words: Any) -> list[dict[str, Any]]:
    """The stored series of the variables of one source ("WDI" or
    "ILOSTAT") that match the words, best first. A series scores one point
    for each word of the search that starts a word of its title or its id,
    as in benchmarks.search_catalogue."""
    wanted = [word[:6] for word in dict.fromkeys(
        re.findall(r"[a-z0-9]+", str(words).casefold()))]
    stop = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on",
            "or", "our", "the", "to", "vs", "with"}
    wanted = list(dict.fromkeys(word for word in wanted if word not in stop))
    scored = []
    for index, series in enumerate(SERIES):
        if series["variable"] not in variables or series["source"] != source:
            continue
        text = series["title"] + " " + re.sub(r"[_.]", " ", series["id"])
        stems = [word[:6] for word in re.findall(r"[a-z0-9]+", text.casefold())]
        score = sum(1 for word in wanted if any(stem.startswith(word) for stem in stems))
        if score:
            scored.append((-score, index, series))
    scored.sort(key=lambda entry: entry[:2])
    return [{"id": series["id"], "title": series["title"], "shortlist": True,
             "variable": series["variable"]} for _score, _index, series in scored]


__all__ = ["BLOCK", "MEASURES", "SERIES", "VARIABLES", "counts_values", "held",
           "key", "measure_rows", "own_requests", "rate_values", "row_values",
           "search_hits", "series_of", "stored", "wdi_ids"]
