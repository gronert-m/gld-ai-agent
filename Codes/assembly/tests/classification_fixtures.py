"""A four-dataset survey the classification tests run against.

The shape is the one the step has to get right:

  * ``hh.dta`` is the household file. It alone carries psu, strata and a
    weight, so it wins the sampling rule whenever the append rule does
    not fire first.
  * ``persons_jan.dta`` and ``persons_feb.dta`` hold the same columns and
    a constant ``month`` with a different value in each, so they are an
    append pair and January is the earliest.
  * ``educ.dta`` is the education module, keyed by household and person.

Two sentinels sit in the DATA cells and nowhere else: the string
"SENTINEL_LEAK" and the number 424242. The number is the maximum of a
wage column and of an income column, so a leaked column maximum exposes
it. The boundary test greps the model payload for both.

Two raw variable names, ``b12a`` and ``voc7``, mean nothing to a reader.
A note that carries one of them must lose it.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pyreadstat

SENTINEL_TEXT = "SENTINEL_LEAK"
SENTINEL_NUMBER = 424242


def households() -> pd.DataFrame:
    rows = []
    for i, hhid in enumerate(range(1001, 1061)):
        rows.append({
            "hhid": hhid,
            "psu": 1 + (hhid % 12),
            "strata": 1 + (hhid % 4),
            "weight": 10.25 + (hhid % 37) * 0.5,
            "region": 1 + (hhid % 2),
            "hh_size": 2 + (hhid % 3),
            "income": float(SENTINEL_NUMBER) if hhid == 1030
            else 500.5 + (hhid - 1000) * 1.25,
            "hh_note": SENTINEL_TEXT if hhid == 1005 else f"addr {i + 1}",
        })
    return pd.DataFrame(rows)


def persons(month: int, members: int) -> pd.DataFrame:
    rows = []
    seq = 0
    for hhid in range(1001, 1061):
        count = members if hhid % 2 else members - 1
        for pid in range(1, count + 1):
            seq += 1
            rows.append({
                "hhid": hhid,
                "pid": pid,
                "month": month,
                "age": 15 + ((hhid * 3 + pid * 7) % 60),
                "sex": 1 + ((hhid + pid) % 2),
                "empstat": 1 + ((hhid + pid) % 3),
                "b12a": 1 + ((hhid + pid) % 4),
                "wage": float(SENTINEL_NUMBER) if seq == 7
                else 100.5 + (hhid % 50) * 3 + pid,
                "contact": SENTINEL_TEXT if seq == 4 else f"c {seq}",
            })
    return pd.DataFrame(rows)


def education() -> pd.DataFrame:
    rows = []
    for hhid in range(1001, 1061):
        for pid in range(1, 3):
            rows.append({
                "hhid": hhid,
                "pid": pid,
                "educy": (hhid + pid) % 18,
                "educat4": 1 + ((hhid + pid) % 4),
                "school": (hhid + pid) % 2,
                "voc7": 1 + ((hhid * pid) % 5),
            })
    return pd.DataFrame(rows)


PERSON_LABELS = {
    "hhid": "Household id", "pid": "Person number",
    "month": "Month of the interview", "age": "Age in years",
    "sex": "Sex of the person", "empstat": "Employment status",
    "b12a": "Secondary activity last week", "wage": "Monthly wage",
    "contact": "Contact note"}
PERSON_VALUE_LABELS = {
    "sex": {1: "Male", 2: "Female"},
    "empstat": {1: "Employed", 2: "Unemployed", 3: "Out of labor force"},
    "b12a": {1: "Farming", 2: "Trade", 3: "Services", 4: "None"}}
HH_LABELS = {
    "hhid": "Household id", "psu": "Primary sampling unit",
    "strata": "Sampling stratum", "weight": "Household sampling weight",
    "region": "Area of residence", "hh_size": "Household size",
    "income": "Household income", "hh_note": "Address note"}
HH_VALUE_LABELS = {"region": {1: "Urban", 2: "Rural"}}
EDU_LABELS = {
    "hhid": "Household id", "pid": "Person number",
    "educy": "Years of education", "educat4": "Education level",
    "school": "Attends school now", "voc7": "Vocational training field"}
EDU_VALUE_LABELS = {
    "educat4": {1: "None", 2: "Primary", 3: "Secondary", 4: "Higher"},
    "school": {0: "No", 1: "Yes"},
    "voc7": {1: "Trade", 2: "Health", 3: "Teaching", 4: "Farming", 5: "Other"}}


def build(root: Path) -> Path:
    survey = Path(root) / "TST_2026_LFS"
    stata = survey / "TST_2026_LFS_V01_M" / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    pyreadstat.write_dta(households(), str(stata / "hh.dta"),
                         column_labels=HH_LABELS,
                         variable_value_labels=HH_VALUE_LABELS)
    pyreadstat.write_dta(persons(1, 3), str(stata / "persons_jan.dta"),
                         column_labels=PERSON_LABELS,
                         variable_value_labels=PERSON_VALUE_LABELS)
    pyreadstat.write_dta(persons(2, 2), str(stata / "persons_feb.dta"),
                         column_labels=PERSON_LABELS,
                         variable_value_labels=PERSON_VALUE_LABELS)
    pyreadstat.write_dta(education(), str(stata / "educ.dta"),
                         column_labels=EDU_LABELS,
                         variable_value_labels=EDU_VALUE_LABELS)
    return survey


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))


def stata_dir(survey: Path) -> Path:
    """Where ``build`` put the four datasets."""
    return Path(survey) / "TST_2026_LFS_V01_M" / "Data" / "Stata"


def build_one_file(root: Path) -> Path:
    """A survey delivered as ONE dataset. It is all-in-one, and the
    master, because there is nothing else to be the master."""
    survey = Path(root) / "ONE_2026_LFS"
    stata = survey / "ONE_2026_LFS_V01_M" / "Data" / "Stata"
    stata.mkdir(parents=True, exist_ok=True)
    frame = households().merge(persons(1, 3), on="hhid")
    labels = dict(HH_LABELS)
    labels.update({k: v for k, v in PERSON_LABELS.items() if k != "hhid"})
    values = dict(HH_VALUE_LABELS)
    values.update(PERSON_VALUE_LABELS)
    pyreadstat.write_dta(frame, str(stata / "everything.dta"),
                         column_labels=labels,
                         variable_value_labels=values)
    return survey
