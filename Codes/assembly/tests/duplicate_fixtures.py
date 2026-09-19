"""The survey the duplicate step tests run against. Every number is
invented.

The owner's words: "is this just all duplicates like for same all
throughout? same person (age, sex, household ID, location) but different
responses ... first rule out this is not a rotation panel survey (i.e.,
interview_dates are different), then select the entry with the most
non-missing variables ... if the same, pick the later interview date ...
if they are two different ones, then we need to create a different person
classification, like 1 for all the uniques, but runs 1, 2, 3 padded on
each person's shared key".

``build_four`` writes one survey with a dataset of each nature:

- ``persons.dta``, the master: a ROTATION PANEL. 30 persons (10
  households of 3) are each in round 1 and in round 2, so the best key
  hhid pid leaves 30 duplicate rows in 30 groups. The key agent's
  universe leaves round out; the duplicate step adds it to the key.
- ``exact.dta``: EXACT COPIES. 30 persons, and the first 6 rows appear a
  second time, whole, at the end of the file.
- ``twice.dta``: THE SAME PERSON ANSWERED TWICE. 30 persons, and 5 of them
  have a second row with the same age, sex and round and other answers:

    group 1: the second row says "Don't know" (code 98) for educ and has
             the later date. The first row stays, because the code counts
             as missing. Without the code the later date would keep the
             second row.
    group 2: the first row says "NA" for occup and has the later date. The
             second row stays, because "NA" counts as missing.
    group 3: both rows are complete. The second row has the later date
             and stays.
    group 4: the first row has no wage, and the second row has no date.
             They tie on the count, and the row with a date stays: the
             first.
    group 5: both rows are complete and share the date. The last row of
             the file stays: the second.

  So the rows that stay are, by rowid: 100, 201, 202, 103 and 204.
- ``people.dta``: DIFFERENT PEOPLE SHARE A KEY. One row per person and
  round (60 rows), and 4 more rows of other people who share hhid pid
  round with one of them: one in group (2001, 1, 1), two in group
  (2003, 2, 2), and one in group (2005, 3, 1) that sits at the top of the
  file, before the row it shares the key with. dup_seq numbers them in the
  order of the file.

Two sentinels sit in DATA cells and nowhere else: the text
"SENTINEL_LEAK" and the number 424242. The boundary tests grep every
prompt, every answer, every panel and every report for both.

``build_four(root, unicode=True)`` gives twice.dta two more columns whose
names are outside ASCII, as Stata 14 and later allow: ``año`` and the
Thai word for province, ``จังหวัด``, whose vowel sign is a combining
mark. Both are complete in every row, except that rowid 204 has no año.
So in group 5 the first row is the most complete and stays, and the rows
that stay are, by rowid: 100, 201, 202, 103 and 104.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pyreadstat

import join_fixtures as jf

SENTINEL_TEXT = jf.SENTINEL_TEXT
SENTINEL_NUMBER = jf.SENTINEL_NUMBER
SURVEY = "DUP_2026_LFS"
HOUSEHOLDS = 10
PERSONS = 3
FIRST = 2001
COPIES = 6
# The rowid of each row that keep_most_complete keeps in groups 1 to 5.
KEPT_ROWIDS = [100, 201, 202, 103, 204]
# The groups of people.dta that hold other people, with how many rows.
PEOPLE_GROUPS = {(2001, 1, 1): 2, (2003, 2, 2): 3, (2005, 3, 1): 2}
EDUC_LABELS = {1: "None", 2: "Primary", 3: "Secondary", 4: "Tertiary",
               98: "Don't know"}
DATE = 23100
# The two column names outside ASCII of build_four(root, unicode=True).
YEAR = "año"
PROVINCE = "จังหวัด"
UNICODE_LABELS = {YEAR: "Year of birth", PROVINCE: "Province"}
# The rowid of each row that keep_most_complete keeps with those columns.
KEPT_ROWIDS_UNICODE = [100, 201, 202, 103, 104]


def people() -> list[tuple[int, int]]:
    return [(hhid, pid) for hhid in range(FIRST, FIRST + HOUSEHOLDS)
            for pid in range(1, PERSONS + 1)]


def stata_dir(survey: Path) -> Path:
    return Path(survey) / f"{Path(survey).name}_V01_M" / "Data" / "Stata"


def _write(stata: Path, name: str, frame: pd.DataFrame, labels: dict,
           values: dict | None = None) -> None:
    options = {"column_labels": labels}
    if values:
        options["variable_value_labels"] = values
    pyreadstat.write_dta(frame, str(stata / name), **options)


def persons() -> pd.DataFrame:
    rows = []
    for number, (hhid, pid) in enumerate(people()):
        for rnd in (1, 2):
            rows.append({
                "hhid": hhid, "pid": pid, "psu": 1 + hhid % 4, "round": rnd,
                "wgt": 100.25 + hhid % 7, "age": 20 + number + rnd - 1,
                "sex": 1 + number % 2,
                "note": SENTINEL_TEXT if (number, rnd) == (4, 1)
                else f"n{number}",
                "income": float(SENTINEL_NUMBER) if (number, rnd) == (7, 2)
                else 500.5 + number})
    return pd.DataFrame(rows)


def exact() -> pd.DataFrame:
    rows = [{"hhid": hhid, "pid": pid, "educy": 6 + number % 9,
             "lit": 1 + number % 2}
            for number, (hhid, pid) in enumerate(people())]
    return pd.DataFrame(rows + [dict(row) for row in rows[:COPIES]])


def _twice_row(number: int, hhid: int, pid: int, rowid: int) -> dict:
    return {"hhid": hhid, "pid": pid, "age": 20 + number,
            "sex": 1 + number % 2, "round": 1, "intdate": DATE + number,
            "educ": 1 + number % 4,
            "occup": ("farmer", "clerk", "teacher")[number % 3],
            "wage": 100.25 + number,
            "remark": SENTINEL_TEXT if number == 9 else f"r{number}",
            "rowid": rowid}


def twice(unicode: bool = False) -> pd.DataFrame:
    base = [_twice_row(number, hhid, pid, 100 + number)
            for number, (hhid, pid) in enumerate(people())]
    second = []
    for number in range(5):
        hhid, pid = people()[number]
        row = _twice_row(number, hhid, pid, 200 + number)
        second.append(row)
    # Group 1: the second row says "Don't know" and has the later date.
    second[0]["educ"] = 98
    second[0]["intdate"] = DATE + 0 + 10
    # Group 2: the first row says "NA" and has the later date.
    base[1]["occup"] = "NA"
    base[1]["intdate"] = DATE + 1 + 10
    # Group 3: both complete, the second row has the later date.
    second[2]["intdate"] = DATE + 2 + 10
    second[2]["occup"] = "driver"
    # Group 4: the first row has no wage, the second no date.
    base[3]["wage"] = float("nan")
    second[3]["intdate"] = float("nan")
    # Group 5: both complete, the same date, other answers.
    second[4]["occup"] = "nurse"
    frame = pd.DataFrame(base + second)
    frame.loc[frame["rowid"] == 107, "wage"] = float(SENTINEL_NUMBER)
    if unicode:
        # The same person has the same year of birth and province in both
        # rows. Rowid 204 has no year, so row 104 stays in group 5.
        frame[YEAR] = [1980.0 + rowid % 100 for rowid in frame["rowid"]]
        frame.loc[frame["rowid"] == 204, YEAR] = float("nan")
        frame[PROVINCE] = [10 + hhid % 5 for hhid in frame["hhid"]]
    return frame


def people_rows() -> pd.DataFrame:
    rows = []
    for number, (hhid, pid) in enumerate(people()):
        for rnd in (1, 2):
            rows.append({"hhid": hhid, "pid": pid, "round": rnd,
                         "age": 20 + number, "sex": 1 + number % 2,
                         "rel": 1 + pid, "job": f"j{number}",
                         "rowid": 1000 + len(rows)})
    others = []
    for (hhid, pid, rnd), size in PEOPLE_GROUPS.items():
        for extra in range(size - 1):
            others.append({"hhid": hhid, "pid": pid, "round": rnd,
                           "age": 60 + extra, "sex": 2 - extra % 2,
                           "rel": 9, "job": SENTINEL_TEXT if extra else "k",
                           "rowid": 5000 + len(others)})
    # The other person of group (2005, 3, 1) sits at the top of the file.
    first = [row for row in others if (row["hhid"], row["pid"],
                                       row["round"]) == (2005, 3, 1)]
    rest = [row for row in others if row not in first]
    return pd.DataFrame(first + rows + rest)


LABELS = {
    "persons.dta": {"hhid": "Household identifier",
                    "pid": "Person line number",
                    "psu": "Primary sampling unit", "round": "Survey round",
                    "wgt": "Survey weight", "age": "Age in years",
                    "sex": "Sex", "note": "Interviewer note",
                    "income": "Monthly income"},
    "exact.dta": {"hhid": "Household identifier",
                  "pid": "Person line number",
                  "educy": "Years of schooling", "lit": "Can read"},
    "twice.dta": {"hhid": "Household identifier",
                  "pid": "Person line number", "age": "Age in years",
                  "sex": "Sex", "round": "Survey round",
                  "intdate": "Date of the interview",
                  "educ": "Highest level of education",
                  "occup": "Occupation in words", "wage": "Monthly wage",
                  "remark": "Interviewer remark", "rowid": "Record serial"},
    "people.dta": {"hhid": "Household identifier",
                   "pid": "Person line number", "round": "Survey round",
                   "age": "Age in years", "sex": "Sex",
                   "rel": "Relationship to the head",
                   "job": "Job in words", "rowid": "Record serial"},
}


def build_four(root: Path, unicode: bool = False) -> Path:
    survey = Path(root) / SURVEY
    stata = stata_dir(survey)
    stata.mkdir(parents=True, exist_ok=True)
    _write(stata, "persons.dta", persons(), LABELS["persons.dta"])
    _write(stata, "exact.dta", exact(), LABELS["exact.dta"])
    twice_labels = dict(LABELS["twice.dta"],
                        **(UNICODE_LABELS if unicode else {}))
    _write(stata, "twice.dta", twice(unicode), twice_labels,
           {"educ": EDUC_LABELS})
    _write(stata, "people.dta", people_rows(), LABELS["people.dta"])
    return survey


ANSWER = jf.answer_for("persons.dta", "labor & demog",
                       {"exact.dta": "educ", "twice.dta": "health",
                        "people.dta": "migration"})

# The universe the scripted key agent submits. It leaves round out of the
# master's universe, so the best key of the master is hhid pid, and the
# duplicate step finds the rounds.
_HH = ("hhid", "household", "the label says household identifier")
_PID = ("pid", "person line", "the label says person line number")
UNIVERSE = {
    "persons.dta": [_HH, _PID, ("psu", "sampling unit",
                                "the label says primary sampling unit")],
    "exact.dta": [_HH, _PID],
    "twice.dta": [_HH, _PID],
    "people.dta": [_HH, _PID, ("round", "visit",
                               "the label says survey round")],
}

# What the scripted duplicate agent reads by meaning, for each dataset:
# the date, visit, round or period columns, the person traits, the date
# of the tie-break, and the tokens and the labels that mean missing. It is
# TEST DATA that stands where the model stands. The code holds no such
# list.
MEANINGS = {
    "persons.dta": {"periods": ["round"], "traits": ["age", "sex"]},
    "exact.dta": {"periods": [], "traits": []},
    "twice.dta": {"periods": ["round"], "traits": ["age", "sex"],
                  "date": "intdate", "tokens": ["NA", "N/A", "-"],
                  "labels": ["Don't know"]},
    "people.dta": {"periods": ["round"], "traits": ["age", "sex"]},
}


# ---------------------------------------------------------------------------
# the compressed survey
# ---------------------------------------------------------------------------
#
# Real GLD data is compressed: a whole number sits in a byte, an int or a
# long column, and such a column holds missing values. pyreadstat gives
# every one of them the pandas object type, the type a text column gets,
# so the pandas type cannot say which column holds text. ``build_two``
# writes a survey of that shape:
#
# - ``roster.dta``, the master: one row per person, 12 rows, unique on
#   hhid pid. hhsize is a byte column that holds a missing value.
# - ``answers.dta``: THE SAME PERSON ANSWERED TWICE. 12 persons, and 4 of
#   them have a second row with the same age, sex and round:
#
#     group 1: the second row says "Don't know" (code 98) for educ, a byte
#              column that holds a missing value, and has the later date.
#              The first row stays, because the code counts as missing.
#     group 2: the first row says "NA" for occup and has the later date.
#              The second row stays, because "NA" counts as missing.
#     group 3: both rows are complete. The second row has the later
#              interview date and stays.
#     group 4: the first row has no wage. The second row stays.
#
#   So the rows that stay are, by rowid: 100, 201, 202, 203, and the 8
#   rows of the persons with one row. age, educ, wage and intdate each
#   hold a missing value, so each comes back as an object column.
#
# ``build_two(root, double_date=True)`` writes intdate as a double and
# changes nothing else. The date then reads as a number under the pandas
# type too, so the rule is accepted there, and the count lines of the
# byte, int and long columns are what Stata has to run.

COMPRESSED = "CMP_2026_LFS"
CMP_HOUSEHOLDS = 4
CMP_PERSONS = 3
CMP_FIRST = 3001
CMP_DATE = 23100
CMP_EDUC_LABELS = dict(EDUC_LABELS)
# The rowid of each row that keep_most_complete keeps in groups 1 to 4.
CMP_KEPT = [100, 201, 202, 203]
# The storage type of each column of answers.dta, as Stata holds it.
CMP_TYPES = {"hhid": "Int16", "pid": "Int8", "round": "Int8", "age": "Int8",
             "sex": "Int8", "educ": "Int8", "intdate": "Int32",
             "wage": "Int32", "rowid": "Int16"}
CMP_LABELS = {
    "roster.dta": {"hhid": "Household identifier",
                   "pid": "Person line number", "sex": "Sex",
                   "relate": "Relationship to the head",
                   "hhsize": "Persons in the household",
                   "region": "Region of the country",
                   "wgt": "Survey weight"},
    "answers.dta": {"hhid": "Household identifier",
                    "pid": "Person line number", "round": "Survey round",
                    "age": "Age in years", "sex": "Sex",
                    "educ": "Highest level of education",
                    "intdate": "Date of the interview",
                    "wage": "Monthly wage", "occup": "Occupation in words",
                    "rowid": "Record serial"},
}


def cmp_people() -> list[tuple[int, int]]:
    return [(hhid, pid)
            for hhid in range(CMP_FIRST, CMP_FIRST + CMP_HOUSEHOLDS)
            for pid in range(1, CMP_PERSONS + 1)]


def _compress(frame: pd.DataFrame, types: dict) -> pd.DataFrame:
    for column, dtype in types.items():
        if column in frame.columns:
            frame[column] = pd.array(list(frame[column]), dtype=dtype)
    return frame


def roster() -> pd.DataFrame:
    rows = [{"hhid": hhid, "pid": pid, "sex": 1 + number % 2,
             "relate": 1 + pid, "hhsize": CMP_PERSONS,
             "region": 1 + hhid % 4, "wgt": 100.25 + number}
            for number, (hhid, pid) in enumerate(cmp_people())]
    # One missing value, so hhsize is a byte column with a missing value.
    rows[2]["hhsize"] = None
    return _compress(pd.DataFrame(rows),
                     {"hhid": "Int16", "pid": "Int8", "sex": "Int8",
                      "relate": "Int8", "hhsize": "Int8", "region": "Int8"})


def _answer_row(number: int, hhid: int, pid: int, rowid: int) -> dict:
    return {"hhid": hhid, "pid": pid, "round": 1, "age": 20 + number,
            "sex": 1 + number % 2, "educ": 1 + number % 4,
            "intdate": CMP_DATE + number, "wage": 100 + number,
            "occup": ("farmer", "clerk", "teacher")[number % 3],
            "rowid": rowid}


def answers(double_date: bool = False) -> pd.DataFrame:
    base = [_answer_row(number, hhid, pid, 100 + number)
            for number, (hhid, pid) in enumerate(cmp_people())]
    second = [_answer_row(number, *cmp_people()[number], 200 + number)
              for number in range(4)]
    # Group 1: the second row says "Don't know" and has the later date.
    second[0]["educ"] = 98
    second[0]["intdate"] = CMP_DATE + 0 + 10
    # Group 2: the first row says "NA" and has the later date.
    base[1]["occup"] = "NA"
    base[1]["intdate"] = CMP_DATE + 1 + 10
    # Group 3: both complete, the second row has the later date.
    second[2]["intdate"] = CMP_DATE + 2 + 10
    second[2]["occup"] = "driver"
    # Group 4: the first row has no wage.
    base[3]["wage"] = None
    # The missing values of three persons with one row. They make educ,
    # intdate and age byte, int and long columns that hold a missing
    # value, which is the shape of compressed GLD data.
    base[9]["intdate"] = None
    base[10]["educ"] = None
    base[11]["age"] = None
    base[5]["occup"] = SENTINEL_TEXT
    base[7]["wage"] = SENTINEL_NUMBER
    types = dict(CMP_TYPES)
    if double_date:
        types.pop("intdate")
    return _compress(pd.DataFrame(base + second), types)


def _write_stata(stata: Path, name: str, frame: pd.DataFrame, labels: dict,
                 values: dict | None = None) -> None:
    """One .dta through pandas, which keeps the byte, int and long types.

    pyreadstat writes a column that holds a missing value as a double, so
    the compressed shape needs pandas here.
    """
    frame.to_stata(str(stata / name), write_index=False, version=118,
                   variable_labels=labels,
                   **({"value_labels": values} if values else {}))


def build_two(root: Path, double_date: bool = False) -> Path:
    survey = Path(root) / COMPRESSED
    stata = stata_dir(survey)
    stata.mkdir(parents=True, exist_ok=True)
    _write_stata(stata, "roster.dta", roster(), CMP_LABELS["roster.dta"])
    _write_stata(stata, "answers.dta", answers(double_date),
                 CMP_LABELS["answers.dta"], {"educ": CMP_EDUC_LABELS})
    return survey


CMP_ANSWER = jf.answer_for("roster.dta", "household roster & demog",
                           {"answers.dta": "labor"})

CMP_UNIVERSE = {"roster.dta": [_HH, _PID], "answers.dta": [_HH, _PID]}

# What the scripted duplicate agent reads by meaning in this survey.
CMP_MEANINGS = {
    "answers.dta": {"periods": ["round"], "traits": ["age", "sex"],
                    "date": "intdate", "tokens": ["NA", "N/A", "-"],
                    "labels": ["Don't know"]},
}

# The same, with no value label named. With a double interview date and
# no label to look up, the rule is accepted even when the pandas type
# decides which column holds text, so the count lines of the byte, int
# and long columns are the ones Stata has to run. Group 1 then keeps its
# second row, because the code 98 counts as a value and that row has the
# later date.
CMP_NO_LABEL = {"answers.dta": dict(CMP_MEANINGS["answers.dta"],
                                    labels=[])}
CMP_KEPT_NO_LABEL = [200, 201, 202, 203]
