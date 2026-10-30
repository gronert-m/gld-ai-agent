"""The surveys the assembly tests run against.

``build`` writes the four-dataset survey Angelo asked to see on the
screen. It holds one append pair, one clean merge and one merge with
unmatched rows:

  * ``persons_jan.dta`` and ``persons_feb.dta`` hold the same 60
    households under the same columns, with a constant ``month`` of 1 and
    2. They are the append pair, and January is the master.
  * ``educ.dta`` holds one row per person per month, so it merges 1:1
    onto the appended master and nothing is unmatched.
  * ``hh.dta`` holds 50 of the 60 households, so it merges m:1 and the
    persons of the 10 households it does not hold are unmatched.

The keys the agent has to find are a two-column key on the person files,
a three-column key on the education file and a one-column key on the
household file.

``build_four_columns`` writes a roster whose household serial only counts
inside its sampling unit, so nothing shorter than psu, hhno, line and
month is unique. ``build_duplicated`` writes a file no allowed key can
make unique. ``build_zero_padded`` writes three files on one key, where
the first join pads the master and the second one has to pad with it.
``build_duplicated_master`` writes a master that keeps duplicates, which
is a master Stata refuses to merge 1:1.

Two sentinels sit in the DATA cells and nowhere else: the string
"SENTINEL_LEAK" and the number 424242. The number is the maximum of the
wage column and of the income column, so a leaked column maximum exposes
it. The boundary test greps the prompt, the JSON, the Markdown and the
screen for both.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pyreadstat

SENTINEL_TEXT = "SENTINEL_LEAK"
SENTINEL_NUMBER = 424242

SURVEY_NAME = "ASM_2026_LFS"
MASTER_FOLDER = "ASM_2026_LFS_V01_M"

# 60 households of people, 50 of which the household file holds.
FIRST_HOUSEHOLD = 1001
HOUSEHOLDS = 60
HOUSEHOLDS_IN_HH_FILE = 50


def _members(hhid: int) -> int:
    return 3 if hhid % 2 else 2


def households() -> pd.DataFrame:
    rows = []
    for i, hhid in enumerate(range(FIRST_HOUSEHOLD,
                                   FIRST_HOUSEHOLD + HOUSEHOLDS_IN_HH_FILE)):
        rows.append({
            "hhid": hhid,
            "psu": 1 + (hhid % 12),
            "strata": 1 + (hhid % 4),
            "region": 1 + (hhid % 2),
            "hh_size": _members(hhid),
            "income": float(SENTINEL_NUMBER) if hhid == 1030
            else 500.5 + (hhid - 1000) * 1.25,
            "hh_note": SENTINEL_TEXT if hhid == 1005 else f"addr {i + 1}",
        })
    return pd.DataFrame(rows)


def persons(month: int) -> pd.DataFrame:
    rows = []
    seq = 0
    for hhid in range(FIRST_HOUSEHOLD, FIRST_HOUSEHOLD + HOUSEHOLDS):
        for pid in range(1, _members(hhid) + 1):
            seq += 1
            rows.append({
                "hhid": hhid,
                "pid": pid,
                "month": month,
                "age": 15 + ((hhid * 3 + pid * 7) % 60),
                "sex": 1 + ((hhid + pid) % 2),
                "empstat": 1 + ((hhid + pid) % 3),
                "wage": float(SENTINEL_NUMBER) if (seq == 7 and month == 1)
                else 100.5 + (hhid % 50) * 3 + pid,
                "contact": SENTINEL_TEXT if (seq == 4 and month == 1)
                else f"c {seq}",
            })
    return pd.DataFrame(rows)


def education() -> pd.DataFrame:
    """One row per person per month, so the merge is clean and 1:1."""
    rows = []
    for month in (1, 2):
        for hhid in range(FIRST_HOUSEHOLD, FIRST_HOUSEHOLD + HOUSEHOLDS):
            for pid in range(1, _members(hhid) + 1):
                rows.append({
                    "hhid": hhid,
                    "pid": pid,
                    "month": month,
                    "educy": (hhid + pid) % 18,
                    "educat4": 1 + ((hhid + pid) % 4),
                    "school": (hhid + pid) % 2,
                })
    return pd.DataFrame(rows)


PERSON_LABELS = {
    "hhid": "Household identifier", "pid": "Person line number",
    "month": "Month of the interview", "age": "Age in years",
    "sex": "Sex of the person", "empstat": "Employment status",
    "wage": "Monthly wage", "contact": "Contact note"}
PERSON_VALUE_LABELS = {
    "sex": {1: "Male", 2: "Female"},
    "empstat": {1: "Employed", 2: "Unemployed", 3: "Out of labor force"}}
HH_LABELS = {
    "hhid": "Household identifier", "psu": "Primary sampling unit",
    "strata": "Sampling stratum", "region": "Region of residence",
    "hh_size": "Household size", "income": "Household income",
    "hh_note": "Address note"}
HH_VALUE_LABELS = {"region": {1: "Urban", 2: "Rural"}}
EDU_LABELS = {
    "hhid": "Household identifier", "pid": "Person line number",
    "month": "Month of the interview", "educy": "Years of education",
    "educat4": "Education level", "school": "Attends school now"}
EDU_VALUE_LABELS = {
    "educat4": {1: "None", 2: "Primary", 3: "Secondary", 4: "Higher"},
    "school": {0: "No", 1: "Yes"}}


def stata_dir(survey: Path) -> Path:
    """Where the builders put the datasets."""
    return Path(survey) / MASTER_FOLDER / "Data" / "Stata"


def _folder(root: Path, name: str, master: str) -> Path:
    stata = Path(root) / name / master / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    return stata


def build(root: Path) -> Path:
    """The four-dataset survey. Returns the survey folder."""
    survey = Path(root) / SURVEY_NAME
    stata = _folder(root, SURVEY_NAME, MASTER_FOLDER)
    pyreadstat.write_dta(households(), str(stata / "hh.dta"),
                         column_labels=HH_LABELS,
                         variable_value_labels=HH_VALUE_LABELS)
    pyreadstat.write_dta(persons(1), str(stata / "persons_jan.dta"),
                         column_labels=PERSON_LABELS,
                         variable_value_labels=PERSON_VALUE_LABELS)
    pyreadstat.write_dta(persons(2), str(stata / "persons_feb.dta"),
                         column_labels=PERSON_LABELS,
                         variable_value_labels=PERSON_VALUE_LABELS)
    pyreadstat.write_dta(education(), str(stata / "educ.dta"),
                         column_labels=EDU_LABELS,
                         variable_value_labels=EDU_VALUE_LABELS)
    return survey


# The classification answer for the four datasets, as the model would
# return it. The assembly tests hand this to the classification step's
# fake adapter, so the master comes from the real master rule.
CLASSIFICATION_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "educ.dta", "classification": "educ",
     "concepts": ["years of education", "education level",
                  "current school attendance", "household and person keys",
                  "the month of the interview"],
     "note": "The education module, one row per person per month."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "hh.dta", "classification": "demog household-only",
     "concepts": ["sampling design", "area of residence", "household size",
                  "household income", "household keys"],
     "note": "One row per household, with the sampling design."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "persons_feb.dta", "classification": "labor february-only",
     "concepts": ["labor status", "age", "sex", "wage payment",
                  "household and person keys"],
     "note": "The labor module for February."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "persons_jan.dta", "classification": "labor january-only",
     "concepts": ["labor status", "age", "sex", "wage payment",
                  "household and person keys"],
     "note": "The labor module for January."},
]}


# ---------------------------------------------------------------------------
# the smaller shapes
# ---------------------------------------------------------------------------


def roster() -> pd.DataFrame:
    """A roster whose household serial only counts inside its psu.

    Nothing shorter than psu, hhno, line and month identifies a row, so
    an agent that stops at three columns is measurably wrong.
    """
    rows = []
    for psu in range(1, 6):
        for hhno in range(1, 11):
            for line in range(1, 4):
                for month in (1, 2):
                    rows.append({
                        "psu": psu, "hhno": hhno, "line": line,
                        "month": month,
                        "age": 15 + ((psu * 7 + hhno * 3 + line) % 60),
                        "wage": 100.0 + psu * hhno * line,
                    })
    return pd.DataFrame(rows)


ROSTER_LABELS = {
    "psu": "Primary sampling unit", "hhno": "Household serial number",
    "line": "Line number of the person", "month": "Month of the interview",
    "age": "Age in years", "wage": "Monthly wage"}


def build_four_columns(root: Path) -> Path:
    """A one-dataset survey whose key needs four columns."""
    survey = Path(root) / "FOU_2026_LFS"
    stata = _folder(root, "FOU_2026_LFS", "FOU_2026_LFS_V01_M")
    pyreadstat.write_dta(roster(), str(stata / "roster.dta"),
                         column_labels=ROSTER_LABELS)
    return survey


MONTH_WORD = {1: "january", 2: "february", 4: "april"}


def build_three_slices(root: Path) -> Path:
    """Three month slices whose file names sort against the period order.

    By the alphabet the files are april, february, january. By the period
    they are january, february, april. An append that follows the file
    name puts April's rows in front of January's and nothing on the
    screen would say so.
    """
    survey = Path(root) / "SLI_2026_LFS"
    stata = _folder(root, "SLI_2026_LFS", "SLI_2026_LFS_V01_M")
    for month in (1, 2, 4):
        pyreadstat.write_dta(
            persons(month), str(stata / f"persons_{MONTH_WORD[month]}.dta"),
            column_labels=PERSON_LABELS,
            variable_value_labels=PERSON_VALUE_LABELS)
    return survey


SLICE_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": f"persons_{word}.dta", "classification": f"labor {word}-only",
     "concepts": ["labor status", "age", "sex", "wage payment",
                  "household and person keys"],
     "note": f"The labor module for {word}."}
    for word in ("april", "february", "january")]}


def build_type_mismatch(root: Path) -> Path:
    """Two files whose shared key is text on one side and a number on the
    other, with leading zeros on the text side."""
    survey = Path(root) / "TYP_2026_LFS"
    stata = _folder(root, "TYP_2026_LFS", "TYP_2026_LFS_V01_M")
    people = []
    for hhid in range(1001, 1021):
        for pid in (1, 2):
            people.append({"hhid": f"0{hhid}", "pid": pid,
                           "age": 20 + hhid % 40})
    pyreadstat.write_dta(
        pd.DataFrame(people), str(stata / "persons.dta"),
        column_labels={"hhid": "Household identifier",
                       "pid": "Person line number", "age": "Age in years"})
    houses = [{"hhid": hhid, "region": 1 + hhid % 2,
               "psu": 1 + hhid % 5, "strata": 1 + hhid % 2,
               "hh_size": 2} for hhid in range(1001, 1021)]
    pyreadstat.write_dta(
        pd.DataFrame(houses), str(stata / "hh.dta"),
        column_labels={"hhid": "Household identifier",
                       "region": "Region of residence",
                       "psu": "Primary sampling unit",
                       "strata": "Sampling stratum",
                       "hh_size": "Household size"})
    return survey


TYPE_MISMATCH_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "hh.dta", "classification": "demog household-only",
     "concepts": ["sampling design", "area of residence", "household size",
                  "household keys"],
     "note": "One row per household."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "persons.dta", "classification": "labor",
     "concepts": ["age", "household and person keys", "the person roster"],
     "note": "One row per person."},
]}


def build_zero_padded(root: Path) -> Path:
    """Three files on one key, where the first join pads the master.

    ``dwell.dta`` is the master and holds hhid as a number.
    ``hh.dta`` holds the same code as the text "01001", so the first
    step makes the running master text and pads it to five digits.
    ``persons.dta`` holds hhid as a number again, so the second step
    joins a padded master against an unpadded number. A plan that
    measures the padding against the master FILE writes width 0 there
    and the second join matches nothing.
    """
    survey = Path(root) / "ZER_2026_LFS"
    stata = _folder(root, "ZER_2026_LFS", "ZER_2026_LFS_V01_M")
    dwell = [{"hhid": hhid, "rooms": 2 + hhid % 4, "psu": 1 + hhid % 5,
              "strata": 1 + hhid % 2} for hhid in range(1001, 1021)]
    pyreadstat.write_dta(
        pd.DataFrame(dwell), str(stata / "dwell.dta"),
        column_labels={"hhid": "Household identifier",
                       "rooms": "Rooms in the dwelling",
                       "psu": "Primary sampling unit",
                       "strata": "Sampling stratum"})
    houses = [{"hhid": f"0{hhid}", "region": 1 + hhid % 2,
               "psu": 1 + hhid % 5, "strata": 1 + hhid % 2, "hh_size": 2}
              for hhid in range(1001, 1021)]
    pyreadstat.write_dta(
        pd.DataFrame(houses), str(stata / "hh.dta"),
        column_labels={"hhid": "Household identifier",
                       "region": "Region of residence",
                       "psu": "Primary sampling unit",
                       "strata": "Sampling stratum",
                       "hh_size": "Household size"})
    people = [{"hhid": hhid, "pid": pid, "age": 20 + hhid % 40}
              for hhid in range(1001, 1021) for pid in (1, 2)]
    pyreadstat.write_dta(
        pd.DataFrame(people), str(stata / "persons.dta"),
        column_labels={"hhid": "Household identifier",
                       "pid": "Person line number", "age": "Age in years"})
    return survey


ZERO_PADDED_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "dwell.dta", "classification": "housing",
     "concepts": ["the dwelling", "sampling design", "household keys"],
     "note": "One row per dwelling."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "hh.dta", "classification": "demog household-only",
     "concepts": ["sampling design", "area of residence", "household size",
                  "household keys"],
     "note": "One row per household."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "persons.dta", "classification": "labor",
     "concepts": ["age", "household and person keys", "the person roster"],
     "note": "One row per person."},
]}


def build_duplicated_master(root: Path) -> Path:
    """A master that keeps duplicates, and a using file that does not.

    ``people.dta`` holds three rows per household and no key column that
    separates them, so its best key leaves 40 duplicate rows. It is the
    master because it holds the biggest sample. ``hh.dta`` is unique on
    the same key. Stata refuses a merge 1:1 whose master repeats a key,
    so the plan has to say m:1.

    CHANGED (2026-10-29, the code drops exact copies). The three rows of
    a household held the same wage, so they were exact copies, and the
    code now drops exact copies with no model call. The master then holds
    each household once. Each row now has its own wage, so the rows are
    not copies and the master still repeats its key.
    """
    survey = Path(root) / "DUM_2026_LFS"
    stata = _folder(root, "DUM_2026_LFS", "DUM_2026_LFS_V01_M")
    people = []
    for hhid in range(1001, 1021):
        for number in range(3):
            people.append({"hhid": hhid, "region": 1 + hhid % 2,
                           "wage": 100.0 + hhid + 10.0 * number})
    pyreadstat.write_dta(pd.DataFrame(people), str(stata / "people.dta"),
                         column_labels={"hhid": "Household identifier",
                                        "region": "Region of residence",
                                        "wage": "Monthly wage"})
    houses = [{"hhid": hhid, "region": 1 + hhid % 2, "hh_size": 3}
              for hhid in range(1001, 1021)]
    pyreadstat.write_dta(pd.DataFrame(houses), str(stata / "hh.dta"),
                         column_labels={"hhid": "Household identifier",
                                        "region": "Region of residence",
                                        "hh_size": "Household size"})
    return survey


DUPLICATED_MASTER_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "hh.dta", "classification": "demog household-only",
     "concepts": ["area of residence", "household size", "household keys"],
     "note": "One row per household."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "people.dta", "classification": "labor",
     "concepts": ["wage payment", "area of residence", "household keys"],
     "note": "Three rows per household."},
]}


def duplicated() -> pd.DataFrame:
    """A file no allowed key can make unique: every allowed column
    repeats, and the one column that would separate the rows is a wage."""
    rows = []
    for hhid in range(1001, 1021):
        for _ in range(3):
            rows.append({"hhid": hhid, "region": 1 + (hhid % 2),
                         "wage": 100.0 + hhid})
    return pd.DataFrame(rows)


DUPLICATED_LABELS = {"hhid": "Household identifier",
                     "region": "Region of residence", "wage": "Monthly wage"}


def build_duplicated(root: Path) -> Path:
    """A one-dataset survey that stays duplicated after the best key."""
    survey = Path(root) / "DUP_2026_LFS"
    stata = _folder(root, "DUP_2026_LFS", "DUP_2026_LFS_V01_M")
    pyreadstat.write_dta(duplicated(), str(stata / "people.dta"),
                         column_labels=DUPLICATED_LABELS)
    return survey


# ---------------------------------------------------------------------------
# the three levels, the two rosters, and the rows only the using file holds
# ---------------------------------------------------------------------------

HPJ_HOUSEHOLDS = 10
HPJ_PERSONS = 3
HPJ_RECORDS = 2


def hpj_age(hhid: int, pid: int) -> int:
    """One age per person, different for every person of a household.

    A merge that pairs the age of one person with the line number of
    another is then visible in the data itself.
    """
    return 20 + pid * 5 + (hhid % 7)


def build_household_person_job(root: Path) -> Path:
    """A household file, a person roster and a job roster: three levels.

    ``hh.dta`` holds 10 households and is unique on hhid. ``persons.dta``
    holds 3 persons per household, 30 rows, on hhid pid. ``jobs.dta``
    holds 2 records per person, 60 rows, on hhid pid recordno. The
    assembled dataset holds 60 rows, one per record, and every row
    carries the age of the person its pid names.
    """
    survey = Path(root) / "HPJ_2026_LFS"
    stata = _folder(root, "HPJ_2026_LFS", "HPJ_2026_LFS_V01_M")
    houses, people, records = [], [], []
    for hhid in range(1001, 1001 + HPJ_HOUSEHOLDS):
        houses.append({"hhid": hhid, "psu": 1 + hhid % 5,
                       "strata": 1 + hhid % 2, "region": 1 + hhid % 2,
                       "hh_size": HPJ_PERSONS})
        for pid in range(1, HPJ_PERSONS + 1):
            people.append({"hhid": hhid, "pid": pid,
                           "age": hpj_age(hhid, pid),
                           "sex": 1 + ((hhid + pid) % 2),
                           "empstat": 1 + ((hhid + pid) % 3)})
            for recordno in range(1, HPJ_RECORDS + 1):
                records.append({"hhid": hhid, "pid": pid,
                                "recordno": recordno,
                                "wage": 100.0 + pid * 10 + recordno})
    pyreadstat.write_dta(
        pd.DataFrame(houses), str(stata / "hh.dta"),
        column_labels={"hhid": "Household identifier",
                       "psu": "Primary sampling unit",
                       "strata": "Sampling stratum",
                       "region": "Region of residence",
                       "hh_size": "Household size"})
    pyreadstat.write_dta(
        pd.DataFrame(people), str(stata / "persons.dta"),
        column_labels={"hhid": "Household identifier",
                       "pid": "Person line number", "age": "Age in years",
                       "sex": "Sex of the person",
                       "empstat": "Employment status"})
    pyreadstat.write_dta(
        pd.DataFrame(records), str(stata / "jobs.dta"),
        column_labels={"hhid": "Household identifier",
                       "pid": "Person line number",
                       "recordno": "Record number inside the person",
                       "wage": "Monthly wage"})
    return survey


HOUSEHOLD_PERSON_JOB_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "hh.dta", "classification": "demog household-only",
     "concepts": ["sampling design", "area of residence", "household size",
                  "household keys"],
     "note": "One row per household."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "jobs.dta", "classification": "labor",
     "concepts": ["wage payment", "the record inside the person",
                  "household and person keys"],
     "note": "Two records per person."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "persons.dta", "classification": "labor",
     "concepts": ["age", "sex", "labor status",
                  "household and person keys"],
     "note": "Three persons per household."},
]}


TWO_HOUSEHOLDS = 30
TWO_DWELLING_HOUSEHOLDS = 10


def build_two_rosters(root: Path) -> Path:
    """A household master with two rosters that do not nest.

    ``dwell.dta`` holds 2 dwellings for each of the first 10 households,
    on hhid dwellno. ``persons.dta`` holds 3 persons for each of the 30
    households, on hhid pid. One of the two can be merged onto the
    household master. The second one meets a master that already repeats
    hhid, and a join of two files that both repeat the key invents rows.
    """
    survey = Path(root) / "TWO_2026_LFS"
    stata = _folder(root, "TWO_2026_LFS", "TWO_2026_LFS_V01_M")
    houses, dwellings, people = [], [], []
    for hhid in range(1001, 1001 + TWO_HOUSEHOLDS):
        houses.append({"hhid": hhid, "psu": 1 + hhid % 5,
                       "strata": 1 + hhid % 2, "region": 1 + hhid % 2,
                       "hh_size": 3})
        for pid in (1, 2, 3):
            people.append({"hhid": hhid, "pid": pid,
                           "age": hpj_age(hhid, pid),
                           "sex": 1 + ((hhid + pid) % 2)})
        if hhid < 1001 + TWO_DWELLING_HOUSEHOLDS:
            for dwellno in (1, 2):
                dwellings.append({"hhid": hhid, "dwellno": dwellno,
                                  "rooms": 2 + (hhid + dwellno) % 4})
    pyreadstat.write_dta(
        pd.DataFrame(houses), str(stata / "hh.dta"),
        column_labels={"hhid": "Household identifier",
                       "psu": "Primary sampling unit",
                       "strata": "Sampling stratum",
                       "region": "Region of residence",
                       "hh_size": "Household size"})
    pyreadstat.write_dta(
        pd.DataFrame(dwellings), str(stata / "dwell.dta"),
        column_labels={"hhid": "Household identifier",
                       "dwellno": "Dwelling number",
                       "rooms": "Rooms in the dwelling"})
    pyreadstat.write_dta(
        pd.DataFrame(people), str(stata / "persons.dta"),
        column_labels={"hhid": "Household identifier",
                       "pid": "Person line number", "age": "Age in years",
                       "sex": "Sex of the person"})
    return survey


TWO_ROSTERS_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "dwell.dta", "classification": "housing",
     "concepts": ["the dwelling", "household keys"],
     "note": "Two dwellings for each of ten households."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "hh.dta", "classification": "demog household-only",
     "concepts": ["sampling design", "area of residence", "household size",
                  "household keys"],
     "note": "One row per household."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "persons.dta", "classification": "labor",
     "concepts": ["age", "sex", "household and person keys"],
     "note": "Three persons per household."},
]}


ONLY_HOUSEHOLDS_IN_HH = 20
ONLY_HOUSEHOLDS_IN_PERSONS = 25
ONLY_MASTER_REGION = 7
ONLY_USING_REGION = 1


def build_using_only_rows(root: Path) -> Path:
    """A using file with rows the master does not have, on a shared column.

    ``hh.dta`` is the master. It holds 20 households and says the region
    is 7. ``persons.dta`` holds 2 persons for each of 25 households and
    says the region is 1. Ten person rows belong to households the
    master does not have, and the source holds a region for every one of
    them.
    """
    survey = Path(root) / "ONL_2026_LFS"
    stata = _folder(root, "ONL_2026_LFS", "ONL_2026_LFS_V01_M")
    houses = [{"hhid": hhid, "psu": 1 + hhid % 5, "strata": 1 + hhid % 2,
               "region": ONLY_MASTER_REGION, "hh_size": 2}
              for hhid in range(1001, 1001 + ONLY_HOUSEHOLDS_IN_HH)]
    people = [{"hhid": hhid, "pid": pid, "region": ONLY_USING_REGION,
               "age": hpj_age(hhid, pid)}
              for hhid in range(1001, 1001 + ONLY_HOUSEHOLDS_IN_PERSONS)
              for pid in (1, 2)]
    pyreadstat.write_dta(
        pd.DataFrame(houses), str(stata / "hh.dta"),
        column_labels={"hhid": "Household identifier",
                       "psu": "Primary sampling unit",
                       "strata": "Sampling stratum",
                       "region": "Region of residence",
                       "hh_size": "Household size"})
    pyreadstat.write_dta(
        pd.DataFrame(people), str(stata / "persons.dta"),
        column_labels={"hhid": "Household identifier",
                       "pid": "Person line number",
                       "region": "Region of residence",
                       "age": "Age in years"})
    return survey


USING_ONLY_ROWS_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "hh.dta", "classification": "demog household-only",
     "concepts": ["sampling design", "area of residence", "household size",
                  "household keys"],
     "note": "One row per household."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "persons.dta", "classification": "labor",
     "concepts": ["age", "area of residence", "household and person keys"],
     "note": "Two persons per household."},
]}


def build_shared_type_mismatch(root: Path, *, master_is_text: bool) -> Path:
    """A column both files carry, held as a number here and text there.

    ``hh.dta`` is the master with 20 households. ``persons.dta`` holds 2
    persons for each of 25 households, so 10 person rows belong to
    households the master does not have. Both files carry ``region``,
    one as a number and the other as text. Filling the master's column
    from the other file would turn every row of it into text.
    """
    name = "MIX_2026_LFS"
    survey = Path(root) / name
    stata = _folder(root, name, f"{name}_V01_M")
    master_region = "north" if master_is_text else ONLY_MASTER_REGION
    using_region = ONLY_USING_REGION if master_is_text else "south"
    houses = [{"hhid": hhid, "psu": 1 + hhid % 5, "strata": 1 + hhid % 2,
               "region": master_region, "hh_size": 2}
              for hhid in range(1001, 1001 + ONLY_HOUSEHOLDS_IN_HH)]
    people = [{"hhid": hhid, "pid": pid, "region": using_region,
               "age": hpj_age(hhid, pid)}
              for hhid in range(1001, 1001 + ONLY_HOUSEHOLDS_IN_PERSONS)
              for pid in (1, 2)]
    pyreadstat.write_dta(
        pd.DataFrame(houses), str(stata / "hh.dta"),
        column_labels={"hhid": "Household identifier",
                       "psu": "Primary sampling unit",
                       "strata": "Sampling stratum",
                       "region": "Region of residence",
                       "hh_size": "Household size"})
    pyreadstat.write_dta(
        pd.DataFrame(people), str(stata / "persons.dta"),
        column_labels={"hhid": "Household identifier",
                       "pid": "Person line number",
                       "region": "Region of residence",
                       "age": "Age in years"})
    return survey


SHARED_TYPE_MISMATCH_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "hh.dta", "classification": "demog household-only",
     "concepts": ["sampling design", "area of residence", "household size",
                  "household keys"],
     "note": "One row per household."},
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "persons.dta", "classification": "labor",
     "concepts": ["age", "area of residence", "household and person keys"],
     "note": "Two persons per household."},
]}


# ---------------------------------------------------------------------------
# duplicates with a reason: copies, missing keys and a splitting column
# ---------------------------------------------------------------------------

# Unit codes no count in an answer can equal, so a leaked code is visible.
EXPLAINED_UNITS = (91001, 91002, 91003, 91004, 91005)
EXPLAINED_COPIES = 36
EXPLAINED_MISSING_ROWS = 5


def explained_roster() -> pd.DataFrame:
    """A roster whose best key leaves 40 duplicates, for two reasons.

    The 60 base rows are unique on psu, hhno and line: 5 units, 4
    households in each, 3 persons in each household. Then:

      * the first 36 base rows appear a second time, whole. They are
        exact copies, and no column can split them;
      * 5 more rows of unit 91001 and line 1 have no hhno. They differ in
        age, so they are not copies. They share the key only because hhno
        is missing, which makes 4 missing-key collisions.

    On psu hhno the key leaves 80 duplicates, and line splits every group
    it can. region is constant inside a unit and month is constant, so
    neither splits anything. The first 36 base rows sit in the first 3
    units, so the duplicates fall in 3 of the 5 units.
    """
    rows = []
    seq = 0
    for psu in EXPLAINED_UNITS:
        for hhno in range(1, 5):
            for line in range(1, 4):
                seq += 1
                rows.append({
                    "psu": psu, "hhno": float(hhno), "line": line,
                    "month": 1, "region": 1 + psu % 2,
                    "age": 18 + (seq * 7) % 50,
                    "wage": float(SENTINEL_NUMBER) if seq == 50
                    else 100.0 + seq,
                    "note": SENTINEL_TEXT if seq == 5 else f"n {seq}",
                })
    copies = [dict(row) for row in rows[:EXPLAINED_COPIES]]
    no_hhno = [{"psu": EXPLAINED_UNITS[0], "hhno": float("nan"), "line": 1,
                "month": 1, "region": 1 + EXPLAINED_UNITS[0] % 2,
                "age": 70 + extra, "wage": 50.0 + extra,
                "note": f"m {extra}"}
               for extra in range(EXPLAINED_MISSING_ROWS)]
    return pd.DataFrame(rows + copies + no_hhno)


EXPLAINED_LABELS = {
    "psu": "Primary sampling unit", "hhno": "Household serial number",
    "line": "Line number of the person", "month": "Month of the interview",
    "region": "Region of residence", "age": "Age in years",
    "wage": "Monthly wage", "note": "Contact note"}


def build_explained(root: Path) -> Path:
    """A one-dataset survey whose best key leaves copies and missing keys."""
    survey = Path(root) / "EXP_2026_LFS"
    stata = _folder(root, "EXP_2026_LFS", "EXP_2026_LFS_V01_M")
    pyreadstat.write_dta(explained_roster(), str(stata / "roster.dta"),
                         column_labels=EXPLAINED_LABELS)
    return survey


EXPLAINED_ANSWER = {"datasets": [
    {"relevant": True, "relevance_reason": "A GLD variable can come from it.",
     "file": "roster.dta", "classification": "all-in-one",
     "concepts": ["age", "wage payment", "household and person keys"],
     "note": "The whole survey, with repeated rows."}]}


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
