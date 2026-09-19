"""The surveys the primary-key and join-key tests run against.

Every number in these files is invented. The shapes reproduce the cases
the owner's specification describes; the values are not a real survey's.

``build_tha`` reproduces the THA case. ``lfs461.dta`` holds ``cwd``, a
repeating province code with 76 distinct values, and the two columns the
old rule read as identifiers: ``baht``, whose label names a rate and a
currency, and ``house``, whose label names a currency.
``changwad_subnatid2_prev.dta`` holds 77 rows: ``subnatid2`` is unique,
and ``subnatid2_prev`` holds 76 distinct values, because the newest
province maps to the province it was split from. The harmonized folder
holds a do-file with the line ``gen subnatid2 = cwd``.

``build_alt`` is the fixture the logic was NOT written against. It uses
other names, other currencies and another geography level: ``prov_code``
labelled "Province code", ``pay`` holding decimals, ``hh_rent`` labelled
"rent paid (rupees)", and a geography lookup keyed by ``subnatid1`` with
the do-file line ``gen subnatid1 = prov_code``.

``build_industry`` writes a person file with a repeating industry code
and an industry lookup keyed by the same codes under another name.

``build_jobs`` uses the GLD labels, which name an industry or an
occupation code through the job: "ISIC code of primary job 7 day recall".
The industry lookup's key is named ``class4`` and carries the label "ISIC
Rev.4 class of economic activity", so only its label says what it is.

``build_person_files`` writes two monthly person slices and a person
module, all three with an education code. The prep chat tests use it to
try an education code as a person key.

``build_area`` is the owner's case for the identification universe. The
household number restarts inside each area of a sampling unit, and the
area is labelled "Area" with the categories 1 = "Municipal" and 2 =
"Non-municipal". No key is unique without the area. The old word list
read "Area" as nothing and refused it.

``build_opaque`` writes a household file keyed by ``v107``, a variable
with no label and a name that says nothing. Only a reader of its counts
and its place in the file can call it the household serial.

``build_flags`` holds the columns the old word rules stopped and the new
design only flags: ``q31``, a whole-number "Monthly pay (pesos)" whose
name says nothing, sex and age
that separate the members of a household, an unlabelled ``v9`` with the
categories Male and Female, ``jobno`` labelled "Job number" in a job
file, "Household ID received" and "Value of the stratum". It also holds
``hh_serial3``, a household serial stored with decimals, which a
measured fact still blocks.

``build_link_blocks`` writes a person file and a lookup table that join
on ``code``, in five cases: the join matches, the lookup repeats its
code, the join is m:m, the two sides share no value, or the person
file's code holds one decimal value.

Two sentinels sit in DATA cells and nowhere else, so a leak is visible:
the number 424242 is the largest ``baht`` amount and the largest ``pay``
amount, the largest ``q31`` amount of ``build_flags``, and the text
"SENTINEL_LEAK" sits in a note column.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pyreadstat

SENTINEL_TEXT = "SENTINEL_LEAK"
SENTINEL_NUMBER = 424242

# ---------------------------------------------------------------------------
# the THA case
# ---------------------------------------------------------------------------

THA_SURVEY = "THA_2004_LFS"
THA_MASTER = "THA_2004_LFS_V01_M"
THA_HARMONIZED = "THA_2004_LFS_V01_M_V01_A_GLD"
THA_MASTER_FILE = "lfs461.dta"
THA_CROSSWALK = "changwad_subnatid2_prev.dta"

# 77 invented province codes. The last one is the newest province: the
# crosswalk holds it, the survey does not, and its previous code is the
# code of the province it was split from.
THA_CODES = [c for c in range(10, 97) if c % 10 != 9][:77]
THA_NEW_CODE = THA_CODES[-1]
THA_PARENT_CODE = THA_CODES[-2]
THA_SURVEY_CODES = THA_CODES[:-1]

THA_DO_FILE_TEXT = """* Harmonization of the invented THA fixture.
* It reads the survey and joins the province crosswalk.
use "`path_in'/lfs461.dta", clear
gen subnatid2 = cwd
merge m:1 subnatid2 using "`path_in'/changwad_subnatid2_prev.dta", ///
    keep(master match) nogen
"""

THA_LABELS = {
    "ea": "Enumeration area", "hhno": "Household number",
    "mem_no": "Member number", "reg": "Region", "cwd": "changwad",
    "sex": "Sex", "age": "Age", "baht": "bahts received per hour, day, "
    "week, month", "house": "living quart (baht)", "weight": "Weight",
    "remark": "Remark"}


def _amount(seed: int, low: int, high: int, step: int) -> int:
    """An invented amount on a round step, spread over three widths."""
    choices = list(range(low, high + 1, step))
    return choices[(seed * 7919) % len(choices)]


def tha_survey_frame() -> pd.DataFrame:
    rows = []
    seq = 0
    for index, code in enumerate(THA_SURVEY_CODES):
        for area in (1, 2):
            ea = code * 1000 + area
            for hhno in (1, 2, 3):
                members = 2 + (code + area + hhno) % 2
                for mem_no in range(1, members + 1):
                    seq += 1
                    rows.append({
                        "ea": ea, "hhno": hhno, "mem_no": mem_no,
                        "reg": 1 + index % 5, "cwd": code,
                        "sex": 1 + (seq % 2), "age": 15 + (seq * 7) % 60,
                        "baht": (SENTINEL_NUMBER if seq == 11 else
                                 0 if seq % 5 == 0 else
                                 _amount(seq, 50, 400, 10) if seq % 3 == 0
                                 else _amount(seq, 3000, 30000, 500)),
                        "house": (0 if seq % 4 == 0 else
                                  _amount(seq, 500, 12000, 100)),
                        "weight": 100.5 + (seq % 17),
                        "remark": SENTINEL_TEXT if seq == 7 else f"r{seq}",
                    })
    return pd.DataFrame(rows)


def tha_crosswalk_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "subnatid2": THA_CODES,
        "subnatid2_prev": [THA_PARENT_CODE if code == THA_NEW_CODE else code
                           for code in THA_CODES]})


def build_tha(root: Path, *, do_file: bool = True) -> Path:
    """The THA survey folder. Returns the survey folder."""
    survey = Path(root) / THA_SURVEY
    stata = survey / THA_MASTER / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(tha_survey_frame(), str(stata / THA_MASTER_FILE),
                         column_labels=THA_LABELS)
    # A crosswalk file made by a harmonizer carries no labels.
    pyreadstat.write_dta(tha_crosswalk_frame(), str(stata / THA_CROSSWALK))
    if do_file:
        programs = survey / THA_HARMONIZED / "Programs"
        programs.mkdir(parents=True, exist_ok=True)
        (programs / f"{THA_HARMONIZED}_ALL.do").write_text(THA_DO_FILE_TEXT)
    return survey


def tha_stata_dir(survey: Path) -> Path:
    return Path(survey) / THA_MASTER / "Data" / "Stata"


THA_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A merge needs it: it maps the "
                                           "province code onto subnatid.",
     "file": THA_CROSSWALK, "classification": "crosswalk",
     "concepts": ["province codes", "previous province codes",
                  "geography"],
     "note": "Maps each province code to the code it had before."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": THA_MASTER_FILE, "classification": "labor",
     "concepts": ["labor status", "age", "sex", "wage payment",
                  "household and person keys"],
     "note": "The labor force survey, one row per person."},
]}

# ---------------------------------------------------------------------------
# the anti-overfit case: other names, other money, another level
# ---------------------------------------------------------------------------

ALT_SURVEY = "XYZ_2021_LFS"
ALT_MASTER = "XYZ_2021_LFS_V01_M"
ALT_HARMONIZED = "XYZ_2021_LFS_V01_M_V01_A_GLD"
ALT_PERSONS = "persons.dta"
ALT_LOOKUP = "prov_lookup.dta"
ALT_CODES = list(range(1, 18))
ALT_SURVEY_CODES = ALT_CODES[:-1]

ALT_DO_FILE_TEXT = """* Harmonization of the invented XYZ fixture.
use "`path_in'/persons.dta", clear
gen subnatid1 = prov_code
merge m:1 subnatid1 using "`path_in'/prov_lookup.dta"
"""

ALT_LABELS = {
    "psu": "Primary sampling unit", "hhid": "Household identifier",
    "pid": "Person line number", "prov_code": "Province code",
    "sex": "Sex of the person", "age": "Age in years",
    "pay": "Monthly pay (pesos)", "hh_rent": "rent paid (rupees)",
    "weight": "Survey weight", "comment": "Interviewer comment"}


def alt_persons_frame() -> pd.DataFrame:
    rows = []
    seq = 0
    for index, code in enumerate(ALT_SURVEY_CODES):
        for household in range(1, 5):
            hhid = code * 100 + household
            for pid in (1, 2):
                seq += 1
                rows.append({
                    "psu": code * 10 + household % 2, "hhid": hhid,
                    "pid": pid, "prov_code": code,
                    "sex": 1 + (seq % 2), "age": 18 + (seq * 3) % 50,
                    "pay": (float(SENTINEL_NUMBER) if seq == 9
                            else 1250.75 + (seq * 37) % 900),
                    "hh_rent": 0 if seq % 3 == 0 else _amount(seq, 500,
                                                              9000, 250),
                    "weight": 80.25 + index,
                    "comment": SENTINEL_TEXT if seq == 3 else f"c{seq}",
                })
    return pd.DataFrame(rows)


def alt_lookup_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "subnatid1": ALT_CODES,
        "urban_share": [0.1 + code / 40 for code in ALT_CODES]})


def build_alt(root: Path, *, do_file: bool = True) -> Path:
    survey = Path(root) / ALT_SURVEY
    stata = survey / ALT_MASTER / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(alt_persons_frame(), str(stata / ALT_PERSONS),
                         column_labels=ALT_LABELS)
    pyreadstat.write_dta(alt_lookup_frame(), str(stata / ALT_LOOKUP),
                         column_labels={
                             "subnatid1": "Subnational ID at the first "
                                          "administrative level",
                             "urban_share": "Share of the urban population"})
    if do_file:
        programs = survey / ALT_HARMONIZED / "Programs"
        programs.mkdir(parents=True, exist_ok=True)
        (programs / f"{ALT_HARMONIZED}.do").write_text(ALT_DO_FILE_TEXT)
    return survey


def alt_stata_dir(survey: Path) -> Path:
    return Path(survey) / ALT_MASTER / "Data" / "Stata"


ALT_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": ALT_PERSONS, "classification": "labor",
     "concepts": ["age", "sex", "wage payment", "housing cost",
                  "household and person keys"],
     "note": "One row per person."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": ALT_LOOKUP, "classification": "geography-lookup",
     "concepts": ["province codes", "urban share", "geography"],
     "note": "One row per province."},
]}

# ---------------------------------------------------------------------------
# an industry code: never a person's key, the key of its lookup
# ---------------------------------------------------------------------------

IND_SURVEY = "IND_2022_LFS"
IND_MASTER = "IND_2022_LFS_V01_M"
IND_PERSONS = "persons.dta"
IND_LOOKUP = "isic_lookup.dta"
IND_CODES = [1, 2, 3, 5, 8, 10, 13, 16, 20, 25, 30, 35, 41, 45, 49, 55]


def ind_persons_frame() -> pd.DataFrame:
    rows = []
    for hhid in range(1001, 1041):
        for pid in (1, 2, 3):
            rows.append({"hhid": hhid, "pid": pid,
                         "isic_code": IND_CODES[(hhid + pid) % 12],
                         "age": 20 + (hhid + pid * 5) % 40})
    return pd.DataFrame(rows)


def ind_lookup_frame() -> pd.DataFrame:
    return pd.DataFrame({"isic4": IND_CODES,
                         "broad_sector": [1 + code % 3
                                          for code in IND_CODES]})


def build_industry(root: Path) -> Path:
    survey = Path(root) / IND_SURVEY
    stata = survey / IND_MASTER / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(ind_persons_frame(), str(stata / IND_PERSONS),
                         column_labels={
                             "hhid": "Household identifier",
                             "pid": "Person line number",
                             "isic_code": "Industry code, ISIC section",
                             "age": "Age in years"})
    pyreadstat.write_dta(ind_lookup_frame(), str(stata / IND_LOOKUP),
                         column_labels={
                             "isic4": "ISIC code",
                             "broad_sector": "Broad sector group"})
    return survey


def ind_stata_dir(survey: Path) -> Path:
    return Path(survey) / IND_MASTER / "Data" / "Stata"


IND_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": IND_LOOKUP, "classification": "industry-lookup",
     "concepts": ["industry codes", "broad sectors"],
     "note": "One row per industry code."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": IND_PERSONS, "classification": "labor",
     "concepts": ["age", "industry", "household and person keys"],
     "note": "One row per person."},
]}


# ---------------------------------------------------------------------------
# the GLD job labels: an industry and an occupation code named by the job
# ---------------------------------------------------------------------------

JOB_SURVEY = "JOB_2021_LFS"
JOB_MASTER = "JOB_2021_LFS_V01_M"
JOB_PERSONS = "persons.dta"
JOB_ISIC = "isic_lookup.dta"
JOB_ISCO = "isco_lookup.dta"
JOB_ISIC_CODES = [111, 1010, 1071, 2310, 4100, 4520, 4711, 5610, 8510,
                  8610, 9601, 4921]
JOB_ISCO_CODES = [1120, 2211, 2310, 3313, 4110, 5223, 6111, 7112, 8322,
                  9112]

# The labels as GLD writes them. Every job word here refused the code
# before the job words were read as its context.
JOB_PERSON_LABELS = {
    "hhid": "Household identifier", "pid": "Person line number",
    "industrycat_isic": "ISIC code of primary job 7 day recall",
    "occup_isco": "ISCO code of primary job 7 day recall",
    "whours": "Hours worked in the industry", "age": "Age in years"}


def job_persons_frame() -> pd.DataFrame:
    rows = []
    for hhid in range(2001, 2041):
        for pid in (1, 2, 3):
            seq = (hhid - 2001) * 3 + pid
            rows.append({
                "hhid": hhid, "pid": pid,
                "industrycat_isic": JOB_ISIC_CODES[seq % len(JOB_ISIC_CODES)],
                "occup_isco": JOB_ISCO_CODES[seq % len(JOB_ISCO_CODES)],
                "whours": 20 + seq % 30,
                "age": 18 + (hhid + pid * 7) % 45})
    return pd.DataFrame(rows)


def job_isic_frame() -> pd.DataFrame:
    return pd.DataFrame({"class4": JOB_ISIC_CODES,
                         "broad_sector": [1 + code // 3000
                                          for code in JOB_ISIC_CODES]})


def job_isco_frame() -> pd.DataFrame:
    return pd.DataFrame({"isco08": JOB_ISCO_CODES,
                         "skill_level": [1 + code // 3000
                                         for code in JOB_ISCO_CODES]})


def build_jobs(root: Path) -> Path:
    survey = Path(root) / JOB_SURVEY
    stata = survey / JOB_MASTER / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(job_persons_frame(), str(stata / JOB_PERSONS),
                         column_labels=JOB_PERSON_LABELS)
    pyreadstat.write_dta(job_isic_frame(), str(stata / JOB_ISIC),
                         column_labels={
                             "class4": "ISIC Rev.4 class of economic "
                                       "activity",
                             "broad_sector": "Broad sector group"})
    pyreadstat.write_dta(job_isco_frame(), str(stata / JOB_ISCO),
                         column_labels={
                             "isco08": "ISCO-08 unit group of the main job",
                             "skill_level": "Skill level"})
    return survey


def job_stata_dir(survey: Path) -> Path:
    return Path(survey) / JOB_MASTER / "Data" / "Stata"


JOB_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": JOB_ISIC, "classification": "industry-lookup",
     "concepts": ["industry codes", "broad sectors"],
     "note": "One row per ISIC class."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": JOB_ISCO, "classification": "occupation-lookup",
     "concepts": ["occupation codes", "skill levels"],
     "note": "One row per ISCO unit group."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": JOB_PERSONS, "classification": "labor",
     "concepts": ["industry", "occupation", "hours", "age",
                  "household and person keys"],
     "note": "One row per person."},
]}

# ---------------------------------------------------------------------------
# person files that hold an education code
# ---------------------------------------------------------------------------

PF_SURVEY = "PFE_2020_LFS"
PF_MASTER = "PFE_2020_LFS_V01_M"
PF_JAN = "persons_jan.dta"
PF_FEB = "persons_feb.dta"
PF_HEALTH = "health.dta"
PF_LABELS = {"hhid": "Household identifier", "pid": "Person line number",
             "month": "Month of the interview", "educat4": "Education level",
             "age": "Age in years", "ill": "Ill in the last month"}


def pf_frame(month: int, health: bool = False) -> pd.DataFrame:
    """One row per person. ``educat4`` equals the line number, so the
    education code happens to be unique inside each household: the counts
    alone would accept it as a person key."""
    rows = []
    for hhid in range(3001, 3031):
        for pid in (1, 2, 3):
            row = {"hhid": hhid, "pid": pid, "month": month, "educat4": pid}
            if health:
                row["ill"] = (hhid + pid) % 2
            else:
                row["age"] = 20 + (hhid + pid) % 40
            rows.append(row)
    return pd.DataFrame(rows)


def build_person_files(root: Path) -> Path:
    survey = Path(root) / PF_SURVEY
    stata = survey / PF_MASTER / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    labels = {k: v for k, v in PF_LABELS.items() if k != "ill"}
    pyreadstat.write_dta(pf_frame(1), str(stata / PF_JAN),
                         column_labels=labels)
    pyreadstat.write_dta(pf_frame(2), str(stata / PF_FEB),
                         column_labels=labels)
    health = pd.concat([pf_frame(1, True), pf_frame(2, True)],
                       ignore_index=True)
    pyreadstat.write_dta(health, str(stata / PF_HEALTH), column_labels={
        k: v for k, v in PF_LABELS.items() if k != "age"})
    return survey


def pf_stata_dir(survey: Path) -> Path:
    return Path(survey) / PF_MASTER / "Data" / "Stata"


PF_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": PF_HEALTH, "classification": "health",
     "concepts": ["illness", "education level", "household and person keys"],
     "note": "The health module, one row per person per month."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": PF_FEB, "classification": "labor february-only",
     "concepts": ["age", "education level", "household and person keys"],
     "note": "The labor module for February."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": PF_JAN, "classification": "labor january-only",
     "concepts": ["age", "education level", "household and person keys"],
     "note": "The labor module for January."},
]}


# ---------------------------------------------------------------------------
# the area type: municipal or non-municipal, part of the sample design
# ---------------------------------------------------------------------------

AREA_SURVEY = "ARE_2023_LFS"
AREA_MASTER = "ARE_2023_LFS_V01_M"
AREA_HOUSEHOLDS = "households.dta"
AREA_PERSONS = "persons.dta"
AREA_UNITS = 12
AREA_HOUSEHOLDS_PER_AREA = 4
AREA_CATEGORIES = {1: "Municipal", 2: "Non-municipal"}

AREA_HH_LABELS = {"psu": "Primary sampling unit", "area": "Area",
                  "hhno": "Household number", "hh_size": "Household size",
                  "income": "Household income", "note": "Interviewer note"}
AREA_PERSON_LABELS = {"psu": "Primary sampling unit", "area": "Area",
                      "hhno": "Household number", "line": "Line number",
                      "sex": "Sex", "age": "Age in years",
                      "q31": "Monthly pay (pesos)",
                      "hh_serial2": "Household serial"}


def area_households_frame() -> pd.DataFrame:
    """The household number restarts inside each area of a unit."""
    rows = []
    seq = 0
    for psu in range(1, AREA_UNITS + 1):
        for area in (1, 2):
            for hhno in range(1, AREA_HOUSEHOLDS_PER_AREA + 1):
                seq += 1
                rows.append({
                    "psu": psu, "area": area, "hhno": hhno,
                    "hh_size": 2 + (psu + hhno) % 3,
                    "income": (float(SENTINEL_NUMBER) if seq == 13
                               else 800.25 + seq * 3.5),
                    "note": SENTINEL_TEXT if seq == 5 else f"n{seq}"})
    return pd.DataFrame(rows)


def area_persons_frame() -> pd.DataFrame:
    rows = []
    for house in area_households_frame().to_dict("records"):
        for line in range(1, int(house["hh_size"]) + 1):
            rows.append({
                "psu": house["psu"], "area": house["area"],
                "hhno": house["hhno"], "line": line,
                "sex": 1 + (line + house["hhno"]) % 2,
                "age": 18 + (house["psu"] * 7 + line * 5) % 50,
                # A pay column whose name says nothing: its label does.
                "q31": 1500.75 + line * 11.5 + house["psu"],
                # A household serial the delivery stored with decimals.
                "hh_serial2": house["psu"] * 100 + house["hhno"] + 0.5})
    return pd.DataFrame(rows)


def build_area(root: Path) -> Path:
    survey = Path(root) / AREA_SURVEY
    stata = survey / AREA_MASTER / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(area_households_frame(),
                         str(stata / AREA_HOUSEHOLDS),
                         column_labels=AREA_HH_LABELS,
                         variable_value_labels={"area": AREA_CATEGORIES})
    pyreadstat.write_dta(area_persons_frame(), str(stata / AREA_PERSONS),
                         column_labels=AREA_PERSON_LABELS,
                         variable_value_labels={
                             "area": AREA_CATEGORIES,
                             "sex": {1: "Male", 2: "Female"}})
    return survey


def area_stata_dir(survey: Path) -> Path:
    return Path(survey) / AREA_MASTER / "Data" / "Stata"


AREA_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": AREA_HOUSEHOLDS, "classification": "demog household-only",
     "concepts": ["sampling design", "area type", "household size",
                  "household income"],
     "note": "One row per household."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": AREA_PERSONS, "classification": "labor",
     "concepts": ["sex", "age", "wage payment", "household and person keys"],
     "note": "One row per person."},
]}

# ---------------------------------------------------------------------------
# an identifier whose name and label say nothing
# ---------------------------------------------------------------------------

OPQ_SURVEY = "OPQ_2019_LFS"
OPQ_MASTER = "OPQ_2019_LFS_V01_M"
OPQ_FILE = "hh.dta"
OPQ_ROWS = 400


def opaque_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "v107": [70001 + 13 * n for n in range(OPQ_ROWS)],
        "v110": [1 + n % 7 for n in range(OPQ_ROWS)],
        "v111": [float(SENTINEL_NUMBER) if n == 9 else 250.5 + n
                 for n in range(OPQ_ROWS)]})


def build_opaque(root: Path) -> Path:
    survey = Path(root) / OPQ_SURVEY
    stata = survey / OPQ_MASTER / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(opaque_frame(), str(stata / OPQ_FILE),
                         column_labels={"v110": "Household size",
                                        "v111": "Monthly rent (pesos)"})
    return survey


def opaque_stata_dir(survey: Path) -> Path:
    return Path(survey) / OPQ_MASTER / "Data" / "Stata"


# ---------------------------------------------------------------------------
# the columns a word rule stopped and a flag now marks
# ---------------------------------------------------------------------------

FLG_SURVEY = "FLG_2024_LFS"
FLG_MASTER = "FLG_2024_LFS_V01_M"
FLG_PERSONS = "persons.dta"
FLG_JOBS = "jobs.dta"
FLG_HOUSEHOLDS = "households.dta"
FLG_UNITS = 10
FLG_HOUSEHOLDS_PER_UNIT = 3
FLG_SEX = {1: "Male", 2: "Female"}

FLG_PERSON_LABELS = {"psu": "Primary sampling unit",
                     "hhno": "Household number", "line": "Line number",
                     "sex": "Sex", "age": "Age in years",
                     "q31": "Monthly pay (pesos)",
                     "hh_serial3": "Household serial",
                     "note": "Interviewer note"}
FLG_JOB_LABELS = {"hhid": "Household identifier",
                  "pid": "Person line number", "jobno": "Job number",
                  "hours": "Hours worked in the job"}
FLG_HH_LABELS = {"hhid_r": "Household ID received",
                 "strat_v": "Value of the stratum",
                 "hhno": "Household number in the stratum",
                 "rooms": "Number of rooms"}


def flg_persons_frame() -> pd.DataFrame:
    """Two or three members per household. The members of one household
    differ in sex and in age, so psu hhno sex age identifies a row, and
    q31 is a different whole number for every person."""
    rows = []
    seq = 0
    for psu in range(1, FLG_UNITS + 1):
        for hhno in range(1, FLG_HOUSEHOLDS_PER_UNIT + 1):
            for line in range(1, 2 + (psu + hhno) % 2 + 1):
                seq += 1
                rows.append({
                    "psu": psu, "hhno": hhno, "line": line,
                    "sex": 1 + line % 2, "age": 20 + line * 11 + hhno,
                    "q31": SENTINEL_NUMBER if seq == 5 else 1000 + seq * 7,
                    "v9": 1 + line % 2,
                    "hh_serial3": psu * 100 + hhno + 0.5,
                    "note": SENTINEL_TEXT if seq == 3 else f"n{seq}"})
    return pd.DataFrame(rows)


def flg_jobs_frame() -> pd.DataFrame:
    """One row per job: one or two jobs per person."""
    rows = []
    for hhid in range(6001, 6021):
        for pid in (1, 2):
            for jobno in range(1, 1 + (hhid + pid) % 2 + 1):
                rows.append({"hhid": hhid, "pid": pid, "jobno": jobno,
                             "hours": 10 + (hhid + pid + jobno) % 30})
    return pd.DataFrame(rows)


def flg_households_frame() -> pd.DataFrame:
    """The household number counts inside the stratum."""
    rows = []
    for strat_v in (1, 2, 3):
        for hhno in range(1, 11):
            rows.append({"hhid_r": 5000 + strat_v * 100 + hhno,
                         "strat_v": strat_v, "hhno": hhno,
                         "rooms": 1 + (strat_v + hhno) % 5})
    return pd.DataFrame(rows)


def build_flags(root: Path) -> Path:
    survey = Path(root) / FLG_SURVEY
    stata = survey / FLG_MASTER / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(flg_persons_frame(), str(stata / FLG_PERSONS),
                         column_labels=FLG_PERSON_LABELS,
                         variable_value_labels={"sex": FLG_SEX,
                                                "v9": FLG_SEX})
    pyreadstat.write_dta(flg_jobs_frame(), str(stata / FLG_JOBS),
                         column_labels=FLG_JOB_LABELS)
    pyreadstat.write_dta(flg_households_frame(),
                         str(stata / FLG_HOUSEHOLDS),
                         column_labels=FLG_HH_LABELS)
    return survey


def flags_stata_dir(survey: Path) -> Path:
    return Path(survey) / FLG_MASTER / "Data" / "Stata"


# ---------------------------------------------------------------------------
# the measured blocks on a join: five cases of one person file and a lookup
# ---------------------------------------------------------------------------

LNK_SURVEY = "LNK_2022_LFS"
LNK_MASTER = "LNK_2022_LFS_V01_M"
LNK_PERSONS = "persons.dta"
LNK_CODES = "codes.dta"
LNK_CASES = ("match", "repeat", "m:m", "no_overlap", "decimal")

LNK_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": LNK_CODES, "classification": "lookup",
     "concepts": ["area codes", "area names"],
     "note": "One row per area code."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": LNK_PERSONS, "classification": "labor",
     "concepts": ["household and person keys", "area code"],
     "note": "One row per person."},
]}


def lnk_persons_frame(case: str) -> pd.DataFrame:
    rows = []
    for hhid in range(1, 21):
        for pid in (1, 2):
            code = 1 + hhid % 5
            rows.append({"hhid": hhid, "pid": pid,
                         "code": f"0{code}" if case == "m:m" else code})
    frame = pd.DataFrame(rows)
    if case == "decimal":
        frame["code"] = frame["code"].astype(float)
        frame.loc[0, "code"] = 2.5
    return frame


def lnk_codes_frame(case: str) -> pd.DataFrame:
    if case == "repeat":
        codes = [1, 2, 2, 3, 4, 5]
    elif case == "m:m":
        # Unique as stored, and two of them are one code as a join reads
        # them: "01" and "1".
        codes = ["01", "1", "02", "03", "04", "05"]
    elif case == "no_overlap":
        codes = [101, 102, 103, 104, 105]
    else:
        codes = [1, 2, 3, 4, 5]
    return pd.DataFrame({"code": codes,
                         "title": [f"Area {n}" for n in range(len(codes))]})


def build_link_blocks(root: Path, case: str,
                      code_label: str = "Area code") -> Path:
    """One link case. ``code_label`` is the label of ``code`` on both
    sides, so a test can give the join column a label with money words."""
    if case not in LNK_CASES:
        raise ValueError(f"case must be one of {LNK_CASES}")
    survey = Path(root) / LNK_SURVEY
    stata = survey / LNK_MASTER / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(lnk_persons_frame(case), str(stata / LNK_PERSONS),
                         column_labels={"hhid": "Household identifier",
                                        "pid": "Person line number",
                                        "code": code_label})
    pyreadstat.write_dta(lnk_codes_frame(case), str(stata / LNK_CODES),
                         column_labels={"code": code_label,
                                        "title": "Area name"})
    return survey


def link_blocks_stata_dir(survey: Path) -> Path:
    return Path(survey) / LNK_MASTER / "Data" / "Stata"
