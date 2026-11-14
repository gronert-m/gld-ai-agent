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
  CHANGED (2026-10-25, benchmark counts): the ILOSTAT side is four count
  series, and each rate is one count over another: the unemployed
  (UNE_TUNE_SEX_AGE_NB_A) over the labor force (EAP_TEAP_SEX_AGE_NB_A), the
  employed (EMP_TEMP_SEX_AGE_NB_A) over the working-age population
  (POP_XWAP_SEX_AGE_NB_A), and the labor force over the working-age
  population. lstatus 3 is the working-age population less the labor force.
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
  total. CHANGED (2026-11-14, industry counts): the ILOSTAT series is a
  "counts" series in code form. It also gives the ISIC sections, and the
  count table groups them into the 10 GLD codes.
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

CHANGED (2026-10-25, benchmark counts): the counts of lstatus, educat7 and
empstat. Owner, 2026-10-25: "So can we pull the counts instead of the
percent", "Even for education, can we disaggregate the one from ILO, the
typology for education?" and the scope "lstatus, educat7, empstat". He
approved the three mockups of gld-designs/benchmark-counts/SPEC.md. The
lstatus series of ILOSTAT are now four count series (the employed, the
unemployed, the labor force and the working-age population, aged 15+) in
place of the three rate series (REPLACED). The fetch keeps the published
counts of each "count" and "counts" series. COUNT_TABLES pairs the rows of
the count table of each card with the GLD codes, and count_table gives the
ILOSTAT side of the table. ILOSTAT publishes thousands; the counts are kept
as whole people (UNIT). A cache from before keeps the present rule:
stored() reads the rate series that it holds, and counts_held is False, so
the next run asks the fetch question again.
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
# ILOSTAT publishes the counts of these series in thousands (Added
# 2026-10-25, benchmark counts). A count is kept as whole people.
UNIT = 1000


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
    # CHANGED (2026-10-25, benchmark counts): four count series in place of
    # the three rate series of REPLACED. A "count" series has one published
    # count for each year (no dimension). ``part`` names the count in the
    # table, and ``rows`` names the measures that the count takes part in:
    # "part" for the count above the line of a rate, "base" for the count
    # below it. The rates come from the counts (COUNT_TABLES).
    {"variable": "lstatus", "source": "ILOSTAT", "id": "EMP_TEMP_SEX_AGE_NB_A",
     "fetch": "count", "filters": _AGE15, "part": "employed",
     "title": "employment by sex and age, 15+",
     "rows": {"employment_to_population": "part"}},
    {"variable": "lstatus", "source": "ILOSTAT", "id": "UNE_TUNE_SEX_AGE_NB_A",
     "fetch": "count", "filters": _AGE15, "part": "unemployed",
     "title": "unemployment by sex and age, 15+",
     "rows": {"unemployment_rate": "part"}},
    {"variable": "lstatus", "source": "ILOSTAT", "id": "EAP_TEAP_SEX_AGE_NB_A",
     "fetch": "count", "filters": _AGE15, "part": "labor_force",
     "title": "labour force by sex and age, 15+",
     "rows": {"unemployment_rate": "base", "labor_force_participation": "part"}},
    {"variable": "lstatus", "source": "ILOSTAT", "id": "POP_XWAP_SEX_AGE_NB_A",
     "fetch": "count", "filters": _AGE15, "part": "population",
     "title": "working-age population by sex and age, 15+",
     "rows": {"employment_to_population": "base", "labor_force_participation": "base"}},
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
    # CHANGED (2026-11-14, industry counts): the "counts" form in place of
    # the row of the label request. One request in code form gives the
    # broad sectors and the ISIC sections. A second entry of the same id
    # collides in the block, so this entry changes.
    {"variable": "industrycat10", "source": "ILOSTAT", "id": "EMP_TEMP_SEX_ECO_NB_A",
     "fetch": "counts", "filters": {"sex": "SEX_T"}, "dimension": "classif1",
     "total": "ECO_SECTOR_TOTAL", "unstated": (), "words": "broad sectors",
     "title": "employment by sex and economic activity",
     "rows": {"agriculture": ("ECO_SECTOR_AGR",), "industry": ("ECO_SECTOR_IND",),
              "services": ("ECO_SECTOR_SER",)}},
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

# The lstatus series of ILOSTAT that the counts replaced (2026-10-25,
# benchmark counts). The fetch no longer asks for them. A benchmarks.json of
# before holds them, and stored() reads them until the next fetch.
REPLACED: tuple[dict[str, Any], ...] = (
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
)

# The count table of each card (Added 2026-10-25, benchmark counts; the
# mockups of SPEC.md section 2). ``age_min`` is the age of ours. Each row
# names its GLD codes (``codes``) and its ILOSTAT side: for lstatus the
# counts of the parts that add up (+) or take away (-); for educat7 and
# empstat the codes of the dimension. ``isced`` and ``shown`` are the codes
# that the table shows. ``extra`` is a row of ILOSTAT only, shown when
# ILOSTAT gives it. ``absent`` says what a row gets when ILOSTAT gives none
# of its codes: "zero" (educat7: a level that ILO does not publish counts as
# 0) or "none" (empstat: no count is no value, never a zero). ``shares`` are
# the measures of MEASURES under the table, with the label of the table and
# the words of the limit flag. For lstatus each rate is one count over
# another; for educat7 and empstat the share is the rule of counts_values.
# ``blank_where`` (fix round 3) is the approved column and the code that a
# person with a blank result must have to count in the blank row: empstat
# is blank for every person who is not employed, so its blank row counts
# the people with lstatus 1 only.
# CHANGED (2026-11-14, industry counts): the 10 GLD codes of industrycat10
# and the ISIC sections of each code. The grouping is the crosswalk of
# VAR-industrycat10.md and constructions.INDUSTRYCAT10. ILOSTAT gives ISIC
# Rev. 4 as ECO_ISIC4 and ISIC Rev. 3.1 as ECO_ISIC3. An ISIC Rev. 3 survey
# uses the Rev. 3.1 sections.
_INDUSTRIES = (
    (1, "agriculture, hunting, fishing"), (2, "mining"), (3, "manufacturing"),
    (4, "public utility services"), (5, "construction"), (6, "commerce"),
    (7, "transport and communications"), (8, "financial and business services"),
    (9, "public administration"), (10, "other services, unspecified"))
_SECTIONS = {
    "isic_4": {1: "A", 2: "B", 3: "C", 4: "DE", 5: "F", 6: "GI", 7: "HJ", 8: "KLMN",
               9: "O", 10: "PQRSTU"},
    "isic_3.1": {1: "AB", 2: "C", 3: "D", 4: "E", 5: "F", 6: "GH", 7: "I", 8: "JK",
                 9: "L", 10: "MNOPQ"},
}


def _letters(text: str) -> str:
    """The sections of one code as the table shows them: "A", "D, E" or "K-N"."""
    if len(text) == 1:
        return text
    if len(text) == 2:
        return f"{text[0]}, {text[1]}"
    return f"{text[0]}-{text[-1]}"


_ISIC_VERSIONS = {
    version: {"prefix": prefix, "total": f"{prefix}_TOTAL",
              "ilo": {f"cat_{code}": tuple(f"{prefix}_{letter}" for letter in letters)
                      for code, letters in sections.items()},
              "isced": {f"cat_{code}": _letters(letters) for code, letters in sections.items()},
              "extra": {"not_classified": (f"{prefix}_X",)}}
    for version, prefix, sections in (("isic_4", "ECO_ISIC4", _SECTIONS["isic_4"]),
                                      ("isic_3.1", "ECO_ISIC3", _SECTIONS["isic_3.1"]))}
_ISIC_VERSIONS["isic_3"] = _ISIC_VERSIONS["isic_3.1"]

COUNT_TABLES: dict[str, dict[str, Any]] = {
    "lstatus": {
        "kind": "parts", "age_min": 15, "head": "people aged 15+",
        "total": "total aged 15+", "universe": "aged 15+", "people": "aged 15+",
        "code_heads": None, "label_width": 30, "gap_width": 10,
        "ilo_total": "population",
        "rows": (
            {"key": "employed", "label": "employed", "codes": [1],
             "parts": (("+", "employed"),)},
            {"key": "unemployed", "label": "unemployed", "codes": [2],
             "parts": (("+", "unemployed"),)},
            {"key": "outside", "label": "outside the labor force", "codes": [3],
             "parts": (("+", "population"), ("-", "labor_force"))}),
        "extra": (), "absent": "zero",
        "shares_head": "rates from the counts",
        "shares": (
            {"key": "unemployment_rate", "label": "unemployment rate",
             "flag": "the unemployment rate", "over": ("unemployed", "labor_force")},
            {"key": "employment_to_population", "label": "employment to population",
             "flag": "the employment to population ratio",
             "over": ("employed", "population")},
            {"key": "labor_force_participation", "label": "labor force participation",
             "flag": "the labor force participation rate",
             "over": ("labor_force", "population")}),
        "blank": "no lstatus", "limit_flag": True, "same_tail": True,
        "note": None, "group6": None},
    "educat7": {
        "kind": "codes", "id": "POP_XWAP_SEX_AGE_EDU_NB_A", "age_min": 25,
        "head": "people aged 25+", "total": "total aged 25+", "universe": "aged 25+",
        "people": "aged 25+", "code_heads": ("ISCED", "educat7"), "label_width": 32,
        "gap_width": 9,
        "rows": (
            {"key": "less_than_primary", "label": "less than primary", "codes": [1, 2],
             "isced": "X, 0", "shown": "1-2", "ilo": ("EDU_ISCED11_X", "EDU_ISCED11_0")},
            {"key": "primary", "label": "primary or lower secondary", "codes": [3, 4],
             "isced": "1-2", "shown": "3-4", "ilo": ("EDU_ISCED11_1", "EDU_ISCED11_2")},
            {"key": "upper_secondary", "label": "upper secondary", "codes": [5],
             "isced": "3", "shown": "5", "ilo": ("EDU_ISCED11_3",)},
            {"key": "post_secondary", "label": "post-secondary, short tertiary",
             "codes": [6], "isced": "4-5", "shown": "6",
             "ilo": ("EDU_ISCED11_4", "EDU_ISCED11_5")},
            {"key": "bachelor", "label": "bachelor or more", "codes": [7],
             "isced": "6-8", "shown": "7",
             "ilo": ("EDU_ISCED11_6", "EDU_ISCED11_7", "EDU_ISCED11_8")}),
        "extra": ({"key": "not_stated", "label": "level not stated", "isced": "9",
                   "ilo": ("EDU_ISCED11_9",)},),
        "absent": "zero",
        "shares_head": "shares from the counts",
        "shares": (
            {"key": "at_least_3", "label": "at least completed primary",
             "flag": "the share with at least completed primary"},
            {"key": "at_least_5", "label": "at least upper secondary",
             "flag": "the share with at least upper secondary"}),
        # CHANGED (2026-11-14, educat7 limit flag): the card shows the limit
        # column and the flag line for the count rows, as on lstatus.
        "blank": "no educat7", "limit_flag": True, "same_tail": False,
        "note": "educat7", "group6": None},
    "empstat": {
        "kind": "codes", "id": "EMP_TEMP_SEX_STE_NB_A", "age_min": 15,
        "head": "employed aged 15+", "total": "total employed aged 15+",
        "universe": "the employed aged 15+", "people": "aged 15+",
        "code_heads": ("ICSE", "empstat"), "label_width": 32, "gap_width": 9,
        "rows": tuple(
            {"key": name, "label": label.lower(), "codes": [code], "isced": ", ".join(item.rsplit("_", 1)[1]
                                                 for item in _ICSE93[name]),
             "shown": str(code), "ilo": _ICSE93[name]}
            for code, name, label in _STATUSES),
        "extra": (), "absent": "none",
        "shares_head": "share of the employed",
        "shares": tuple({"key": name, "label": label.lower(),
                         "flag": f"the share of {label.lower()}"}
                        for _code, name, label in _STATUSES),
        "blank": "no empstat", "blank_where": ("lstatus", 1),
        "limit_flag": True, "same_tail": True,
        "note": None, "group6": ("other", "STE_ICSE93_6")},
    # CHANGED (2026-11-14, industry counts): the count table of industrycat10.
    # The ILOSTAT side of each row comes from the ISIC version of the run
    # (``versions``). "not classified" is a row of ILOSTAT only, and the ILO
    # total keeps it. The blank row counts the people with lstatus 1 only.
    "industrycat10": {
        "kind": "codes", "id": "EMP_TEMP_SEX_ECO_NB_A", "age_min": 15,
        "head": "employed aged 15+", "total": "total employed aged 15+",
        "universe": "the employed aged 15+", "people": "aged 15+",
        "code_heads": ("ISIC", "GLD"), "label_width": 34, "gap_width": 9,
        "rows": tuple({"key": f"cat_{code}", "label": label, "codes": [code],
                       "isced": "", "shown": str(code), "ilo": ()}
                      for code, label in _INDUSTRIES),
        "versions": _ISIC_VERSIONS,
        "extra": ({"key": "not_classified", "label": "not classified", "isced": "X",
                   "ilo": ()},),
        "absent": "none",
        "shares_head": "share of the employed",
        "shares": (
            {"key": "agriculture", "label": "agriculture (1)", "flag": "agriculture"},
            {"key": "industry", "label": "industry (2 to 5)", "flag": "industry"},
            {"key": "services", "label": "services (6 to 10)", "flag": "services"}),
        "blank": "no industrycat10", "blank_where": ("lstatus", 1),
        "limit_flag": True, "same_tail": True, "note": None, "group6": None},
}


def key(series: Mapping[str, Any]) -> str:
    """The key of one series in the block: "<source> <id>"."""
    return f"{series['source']} {series['id']}"


def series_of(variable: str) -> list[dict[str, Any]]:
    """The stored series of one variable, in their order."""
    return [dict(item) for item in SERIES if item["variable"] == variable]


def table_series(variable: str) -> list[dict[str, Any]]:
    """The series of the count table of one variable, or [] (Added
    2026-10-25, benchmark counts)."""
    table = COUNT_TABLES.get(variable)
    if table is None:
        return []
    if table["kind"] == "parts":
        return [item for item in series_of(variable) if item["fetch"] == "count"]
    return [item for item in series_of(variable) if item["id"] == table["id"]]


def wdi_ids() -> list[str]:
    """The WDI ids of the stored series, for the one WDI request."""
    return list(dict.fromkeys(item["id"] for item in SERIES if item["fetch"] == "wdi"))


def own_requests() -> list[dict[str, Any]]:
    """The series that need an ILOSTAT request of their own.

    CHANGED (2026-10-25, benchmark counts): the "count" series too."""
    return [dict(item) for item in SERIES if item["fetch"] in {"rate", "counts", "count"}]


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


def people(value: Any) -> int | None:
    """A published count in thousands as whole people, or None (Added
    2026-10-25, benchmark counts)."""
    number = _number(value)
    return None if number is None else int(round(number * UNIT))


def _source_of(row: Mapping[str, Any]) -> str:
    return str(row.get("source.label") or row.get("source") or "")


def _filtered(series: Mapping[str, Any], row: Mapping[str, Any]) -> bool:
    """True when a row of an answer is outside the filters of the series.
    The API filters the rows; a row that names another code of a filter
    column (an answer with every age group) is passed over (Added
    2026-10-25, benchmark counts)."""
    for name, code in (series.get("filters") or {}).items():
        held = str(row.get(name) or "").strip()
        if held and held != code:
            return True
    return False


def count_values(series: Mapping[str, Any], rows: Sequence[Mapping[str, Any]],
                 year: int, window: int) -> dict[str, Any]:
    """The counts of one "count" series (Added 2026-10-25, benchmark counts):
    {"status", "year", "rows", "data_source", "by_year"}.

    ``by_year`` holds each year of the window with a count, as whole people,
    with its source: {"<year>": {"value", "source"}}. A year can hold the
    rows of several data sources; the first source of that year is used.
    ``year`` is the nearest year. The count table takes the nearest year that
    every count of the table holds. ``rows`` stays empty: the rates come
    from the counts."""
    found: dict[int, dict[str, Any]] = {}
    for row in rows:
        used = _year(row.get("time"))
        count = people(row.get("obs_value"))
        if used is None or count is None or _filtered(series, row):
            continue
        if used not in found:
            found[used] = {"value": count, "source": _source_of(row) or None}
    picked = nearest_years(list(found), year, window)
    if not picked:
        return {"status": NONE, "year": None, "rows": {}, "data_source": None,
                "by_year": {}}
    held = {str(used): found[used] for used in sorted(found)
            if abs(used - year) <= window}
    return {"status": FOUND, "year": picked[0], "rows": {},
            "data_source": found[picked[0]]["source"], "by_year": held}


def counts_values(series: Mapping[str, Any], rows: Sequence[Mapping[str, Any]],
                  year: int, window: int) -> dict[str, Any]:
    """The shares of one "counts" series: {"status", "year", "rows",
    "data_source", "counts"}.

    The year is the nearest year (window) whose total is above 0 and that
    gives a value to at least one row. A year can hold the rows of several
    data sources; the rows of the first source of that year are used, as in
    benchmarks.breakdown_pick. A row's value is the sum of its codes over
    the total less the unstated codes, in percent to one decimal. A row
    whose codes are all absent has no value.

    CHANGED (2026-10-25, benchmark counts): ``counts`` keeps every code of
    that year and source as whole people, for the count table. A row outside
    the filters of the series is passed over."""
    dimension = series["dimension"]
    by_year: dict[int, list[Mapping[str, Any]]] = {}
    for row in rows:
        found = _year(row.get("time"))
        if found is not None and _number(row.get("obs_value")) is not None \
                and not _filtered(series, row):
            by_year.setdefault(found, []).append(row)
    for picked in nearest_years(list(by_year), year, window):
        held = by_year[picked]
        source_of = _source_of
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
            kept: dict[str, int] = {}
            for row in held:
                if source_of(row) == first:
                    count = people(row.get("obs_value"))
                    if count is not None:
                        kept.setdefault(str(row.get(dimension)), count)
            return {"status": FOUND, "year": picked, "rows": values,
                    "data_source": first or None, "counts": kept}
    return {"status": NONE, "year": None, "rows": {}, "data_source": None, "counts": {}}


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
    listed = series_of(variable)
    # CHANGED (2026-10-25, benchmark counts): a cache from before the counts
    # keeps the present rule. It holds the rate series of REPLACED in place
    # of the count series, so they are read in their place.
    if not _table_held(block, variable):
        ids = {item["id"] for item in table_series(variable)}
        old = [dict(item) for item in REPLACED if item["variable"] == variable]
        if old and ids:
            at = next(index for index, item in enumerate(listed) if item["id"] in ids)
            listed = [item for item in listed if item["id"] not in ids]
            listed[at:at] = old
    for series in listed:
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
# the count table (Added 2026-10-25, benchmark counts)
# ---------------------------------------------------------------------------


def _table_held(block: Mapping[str, Any], variable: str) -> bool:
    """False when the block is of a fetch from before 2026-10-25 for the
    count table of one variable: it holds a rate series of REPLACED and no
    count series (lstatus), or an entry with a value and no counts (educat7,
    empstat). True otherwise, also for a variable with no count table. A
    series that the block does not hold at all (a hand-edit) is no value, as
    in stored()."""
    items = table_series(variable)
    if not any(isinstance(block.get(key(item)), Mapping) for item in items) and any(
            isinstance(block.get(key(old)), Mapping)
            for old in REPLACED if old["variable"] == variable):
        return False
    for item in items:
        entry = block.get(key(item))
        field = "by_year" if item["fetch"] == "count" else "counts"
        if isinstance(entry, Mapping) and entry.get("status") == FOUND \
                and not isinstance(entry.get(field), Mapping):
            return False
    return True


def counts_held(cache: Mapping[str, Any] | None) -> bool:
    """True when the cache holds the counts of every count table. False for
    a cache from before 2026-10-25, so the next run asks the fetch question
    again (benchmark_tools.needs_fetch)."""
    if not held(cache):
        return False
    block = cache[BLOCK].get("series")
    block = block if isinstance(block, Mapping) else {}
    return all(_table_held(block, variable) for variable in COUNT_TABLES)


def _whole(value: Any) -> int | None:
    """A kept count, tolerant of a hand-edit: a number is rounded to whole
    people, anything else is no value."""
    number = _number(value)
    return None if number is None else int(round(number))


def _version_table(table: Mapping[str, Any], counts: Mapping[str, int],
                   version: Any) -> dict[str, Any] | None:
    """The table of one ISIC version, or None.

    Added (2026-11-14, industry counts). None when the version has no
    sections or ILOSTAT gives no total of its sections in the chosen year.
    Then the card shows the broad shares."""
    chosen = (table.get("versions") or {}).get(version)
    if chosen is None or chosen["total"] not in counts:
        return None
    rows = tuple({**row, "ilo": chosen["ilo"][row["key"]],
                  "isced": chosen["isced"][row["key"]]} for row in table["rows"])
    extra = tuple({**row, "ilo": chosen["extra"][row["key"]]} for row in table["extra"])
    return {**table, "rows": rows, "extra": extra, "version_total": chosen["total"]}


def count_table(cache: Mapping[str, Any] | None, variable: str, year: int,
                window: int, version: Any = None) -> dict[str, Any] | None:
    """The ILOSTAT side of the count table of one variable.

    None for a variable with no count table or a cache with no stored
    series. {"held": False} for a cache from before the counts (the present
    rule applies). Otherwise {"held": True, "status", "series"} with the
    status of each series of the table; with status FOUND also "year",
    "data_source", "ids", "words", "total", "rows" ({key: people or None}),
    "extra" ({key: people}, the rows that ILOSTAT gives), "shares" ({measure:
    percent, not rounded, or None}) and "group6". Reading never touches the
    network.

    CHANGED (2026-11-14, industry counts): ``version`` is the approved
    isic_version of the run. A table with ``versions`` gives None when that
    version has no ILOSTAT total in the chosen year. The result also holds
    "isced", the codes that the table shows for each row."""
    table = COUNT_TABLES.get(variable)
    if table is None or not held(cache):
        return None
    block = cache[BLOCK].get("series")
    block = block if isinstance(block, Mapping) else {}
    if not _table_held(block, variable):
        return {"held": False}
    items = table_series(variable)
    entries = [block.get(key(item)) if isinstance(block.get(key(item)), Mapping) else {}
               for item in items]
    statuses = [{"source": item["source"], "id": item["id"],
                 "status": entry.get("status") if entry.get("status") in {
                     FOUND, NONE, FAILED} else NONE}
                for item, entry in zip(items, entries)]
    result: dict[str, Any] = {"held": True, "status": NONE, "series": statuses}
    if any(item["status"] != FOUND for item in statuses):
        return result
    ids = [item["id"] for item in items]
    if table["kind"] == "parts":
        values = _part_values(items, entries)
        common = set.intersection(*(set(found) for found in values.values()))
        picked = nearest_years(list(common), year, window)
        if not picked:
            return result
        used = picked[0]
        parts = {name: found[used][0] for name, found in values.items()}
        rows = {row["key"]: sum(parts[name] if sign == "+" else -parts[name]
                                for sign, name in row["parts"])
                for row in table["rows"]}
        shares = {share["key"]: (100.0 * parts[share["over"][0]] / parts[share["over"][1]]
                                 if parts[share["over"][1]] > 0 else None)
                  for share in table["shares"]}
        result.update(status=FOUND, year=used, ids=ids, words=None,
                      data_source=values[table["ilo_total"]][used][1],
                      total=parts[table["ilo_total"]], rows=rows, extra={},
                      shares=shares, group6=False)
        return result
    item, entry = items[0], entries[0]
    counts = {str(code): _whole(value) for code, value in
              (entry.get("counts") or {}).items()}
    counts = {code: value for code, value in counts.items() if value is not None}
    if table.get("versions"):
        table = _version_table(table, counts, version)
        if table is None:
            return None
    listed = [code for row in (*table["rows"], *table["extra"]) for code in row["ilo"]]
    total = counts.get(table.get("version_total") or item["total"])
    if total is None:
        total = sum(counts.get(code, 0) for code in listed)
    rows: dict[str, int | None] = {}
    for row in table["rows"]:
        present = [counts[code] for code in row["ilo"] if code in counts]
        rows[row["key"]] = (sum(present) if present
                            else (0 if table["absent"] == "zero" else None))
    extra = {row["key"]: sum(counts[code] for code in row["ilo"] if code in counts)
             for row in table["extra"] if any(code in counts for code in row["ilo"])}
    base = total - sum(counts.get(code, 0) for code in item.get("unstated") or ())
    shares: dict[str, float | None] = {}
    for share in table["shares"]:
        present = [counts[code] for code in item["rows"][share["key"]] if code in counts]
        shares[share["key"]] = (100.0 * sum(present) / base if present and base > 0
                                else None)
    group6 = bool(table["group6"]) and counts.get(table["group6"][1], 0) > 0
    words = item.get("words")
    if table.get("versions"):
        words = "ISIC Rev. 4 sections" if version == "isic_4" else "ISIC Rev. 3.1 sections"
    result.update(status=FOUND, year=_year(entry.get("year")), ids=ids,
                  words=words, data_source=entry.get("data_source"),
                  total=total, rows=rows, extra=extra, shares=shares, group6=group6,
                  isced={row["key"]: row["isced"] for row in (*table["rows"], *table["extra"])})
    return result


def _part_values(items: Sequence[Mapping[str, Any]], entries: Sequence[Mapping[str, Any]]
                 ) -> dict[str, dict[int, tuple[int, Any]]]:
    """{part: {year: (people, data source)}} of the "count" series of a
    "parts" table: the kept counts of each year, tolerant of a hand-edit."""
    values: dict[str, dict[int, tuple[int, Any]]] = {}
    for item, entry in zip(items, entries):
        kept = entry.get("by_year") if isinstance(entry.get("by_year"), Mapping) else {}
        values[item["part"]] = {}
        for text, cell in kept.items():
            used = _year(text)
            count = _whole(cell.get("value")) if isinstance(cell, Mapping) else None
            if used is not None and count is not None:
                values[item["part"]][used] = (count, cell.get("source"))
    return values


def part_rates(cache: Mapping[str, Any] | None, variable: str, year: int,
               window: int) -> list[dict[str, Any]]:
    """The rates of a "parts" table (lstatus) whose two counts are held,
    when the count table cannot be drawn (Added 2026-10-25, benchmark
    counts, fix round 3).

    Each item is {"key", "value" (percent, not rounded), "year", "ids",
    "data_source"} of one share of COUNT_TABLES whose two series have the
    status FOUND and a common year within ``window`` years of ``year`` (the
    nearest, as in count_table). A share with a missing series, no common
    year or a base of 0 gives no item. [] for a variable with no "parts"
    table or a cache with no stored series. Reading never touches the
    network."""
    table = COUNT_TABLES.get(variable)
    if table is None or table["kind"] != "parts" or not held(cache):
        return []
    block = cache[BLOCK].get("series")
    block = block if isinstance(block, Mapping) else {}
    items = table_series(variable)
    entries = [block.get(key(item)) if isinstance(block.get(key(item)), Mapping) else {}
               for item in items]
    found = [(item, entry) for item, entry in zip(items, entries)
             if entry.get("status") == FOUND]
    values = _part_values([item for item, _entry in found],
                          [entry for _item, entry in found])
    ids = {item["part"]: item["id"] for item, _entry in found}
    rates = []
    for share in table["shares"]:
        part, over = share["over"]
        if part not in values or over not in values:
            continue
        picked = nearest_years(list(set(values[part]) & set(values[over])), year, window)
        if not picked:
            continue
        used = picked[0]
        if values[over][used][0] <= 0:
            continue
        rates.append({"key": share["key"],
                      "value": 100.0 * values[part][used][0] / values[over][used][0],
                      "year": used, "ids": [ids[part], ids[over]],
                      "data_source": values[over][used][1]})
    return rates


def population_15(cache: Mapping[str, Any] | None, year: Any) -> dict[str, Any] | None:
    """The ILOSTAT population aged 15 and older of one year, or None (Added
    2026-10-28, second look).

    The series is POP_XWAP_SEX_AGE_NB_A (the working-age population, aged
    15+, of the labour force survey), the total of the lstatus count table.
    The fetch keeps its count for each year of the window ("by_year"), so
    no new request is needed. The answer is {"year", "people", "id",
    "data_source"}. None when the cache holds no such year, or the series
    has no value. Owner, 2026-10-28: "given teh conditions that the counts
    are the same for all over 15 with the 15+ population reported by ILO".
    Reading never touches the network, and no WDI figure is read."""
    table = COUNT_TABLES["lstatus"]
    item = next((entry for entry in table_series("lstatus")
                 if entry.get("part") == table["ilo_total"]), None)
    used = _year(year)
    if item is None or used is None or not held(cache):
        return None
    block = cache[BLOCK].get("series")
    entry = block.get(key(item)) if isinstance(block, Mapping) else None
    if not isinstance(entry, Mapping) or entry.get("status") != FOUND:
        return None
    found = _part_values([item], [entry]).get(item["part"], {}).get(used)
    if found is None:
        return None
    return {"year": used, "people": found[0], "id": item["id"], "data_source": found[1]}


# ---------------------------------------------------------------------------
# the search of the agent: the shortlist first
# ---------------------------------------------------------------------------


def search_hits(variables: Sequence[str], source: str, words: Any) -> list[dict[str, Any]]:
    """The stored series of the variables of one source ("WDI" or
    "ILOSTAT") that match the words, best first. A series scores one point
    for each word of the search that starts a word of its title or its id,
    as in benchmarks.search_catalogue.

    CHANGED (2026-10-25, benchmark counts): the rate series of REPLACED stay
    in the search, after the stored series on a tie. They are the published
    ILOSTAT rates of the same measures, and the agent's lookup still gets
    them, so a search for the unemployment rate still finds the rate first."""
    wanted = [word[:6] for word in dict.fromkeys(
        re.findall(r"[a-z0-9]+", str(words).casefold()))]
    stop = {"a", "an", "and", "as", "at", "by", "for", "from", "in", "of", "on",
            "or", "our", "the", "to", "vs", "with"}
    wanted = list(dict.fromkeys(word for word in wanted if word not in stop))
    scored = []
    for index, series in enumerate((*SERIES, *REPLACED)):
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


__all__ = ["BLOCK", "COUNT_TABLES", "MEASURES", "REPLACED", "SERIES", "UNIT",
           "VARIABLES", "count_table", "count_values", "counts_held", "counts_values",
           "held", "key", "measure_rows", "own_requests", "people", "population_15",
           "rate_values",
           "row_values", "search_hits", "series_of", "stored", "table_series", "wdi_ids"]
