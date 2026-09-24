"""Hand-written fixtures for the fidelity run tests.

One small assembled frame and three candidate cards: age (numeric,
with a dot and an extended missing code), child (categorical, depends
on age, and its block leans on the missing-sorts-high trap), and wage
(a weighted numeric). Every raw value is invented by hand; every card
number is computed by the engine through ``engine.run_coding``, so the
fidelity run compares Stata against the numbers the engine really
measured.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card as card_mod  # noqa: E402
import engine  # noqa: E402

_N = np.nan

DATA_NAME = "assembled.dta"
SURVEY_ID = "FID_2026_FIX"
SECTION = "demography"

# By hand, per row (NaN writes to .dta as the dot missing; 99 is the
# refused age the block turns into .a):
# hhid      1    2    3    4    5    6    7    8    9   10
# age_raw  10   25   99   40    .   60   15   30    8   70
# wage_raw 100 200    .  400  500  600  700    .  900 1000
# w         1    2    1    3    1    2    1    1    2    4


def assembled_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "hhid": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
        "age_raw": [10, 25, 99, 40, _N, 60, 15, 30, 8, 70],
        "wage_raw": [100, 200, _N, 400, 500, 600, 700, _N, 900, 1000],
        "w": [1, 2, 1, 3, 1, 2, 1, 1, 2, 4],
    })


AGE_BLOCK = ("gen age = age_raw\n"
             "replace age = .a if age_raw == 99")

# age < 15 is 0 for a missing age, because missing sorts high. The
# fidelity run therefore proves the trap on both sides.
CHILD_BLOCK = ("gen child = age < 15\n"
               'label define childlab 0 "no" 1 "yes"\n'
               "label values child childlab")

WAGE_BLOCK = "gen wage = wage_raw"

# The string card: a text id built with the string tools, so the
# fidelity batch proves the engine's string subset against real
# Stata. hhid 1 becomes "011": the zero-padded id plus the first
# character of the plain id text. Every value is a digit text, so the
# card keeps its category enumeration.
HID_BLOCK = ('gen hid = string(hhid, "%02.0f") '
             '+ substr(string(hhid), 1, 1)')


class _Reader:
    """The smallest reader ``engine.run_coding`` needs."""

    def __init__(self, frame: pd.DataFrame) -> None:
        self._frame = frame

    def frame(self, dataset: str) -> pd.DataFrame:
        if dataset != DATA_NAME:
            raise ValueError(f"the fixture holds only {DATA_NAME}, "
                             f"not {dataset}")
        return self._frame.copy(deep=True)


def card_numbers() -> dict[str, dict]:
    """Use the same card handoff as the variable agent, without patching stats."""
    frame = assembled_frame()
    numbers = {}
    for variable, block in (("age", AGE_BLOCK),
                             ("child", AGE_BLOCK + "\n" + CHILD_BLOCK),
                             ("wage", WAGE_BLOCK)):
        ran = engine.execute(frame, block)
        answer = {"variable": variable, "mapping": {"sources": []},
                  "logic": {"response_map": []}}
        numbers[variable] = engine.card_numbers(
            answer, ran["frame"], labels=ran["labels"],
            source_frame=frame, weight="w" if variable == "wage" else None)
    return numbers


def _parts(variable: str, definition: str, block: str, depends_on: list,
           numbers: dict, response_map: list | None = None) -> dict:
    return {
        "survey": SURVEY_ID, "section": SECTION, "variable": variable,
        "definition": definition, "case": "A", "transforms": [],
        "mapping": {"sources": [
            {"variable": f"{variable}_raw", "dataset": "D1",
             "question": None, "note": "fixture"}],
            "evidence": "invented for the fidelity tests",
            "alternatives_rejected": []},
        "case_evidence": {},
        "logic": {"universe": "", "stata_block": block,
                  "response_map": response_map or [],
                  "missing_tokens": [], "depends_on": depends_on,
                  "feeds": []},
        "numbers": numbers,
    }


def three_cards(numbers: dict[str, dict] | None = None) -> list[dict]:
    """The three candidate cards, in an order that is NOT the run
    order: child comes first and depends on age."""
    if numbers is None:
        numbers = card_numbers()
    return [
        card_mod.build_card(**_parts(
            "child", "Child under 15  (fixture: 0/1)", CHILD_BLOCK,
            ["age"], numbers["child"],
            response_map=[{"raw": "0", "raw_label": "no", "gld": 0,
                           "gld_label": "No"},
                          {"raw": "1", "raw_label": "yes", "gld": 1,
                           "gld_label": "Yes"}])),
        card_mod.build_card(**_parts(
            "age", "Age in years  (fixture: integer)", AGE_BLOCK,
            [], numbers["age"])),
        card_mod.build_card(**_parts(
            "wage", "Wage  (fixture: weighted numeric)", WAGE_BLOCK,
            [], numbers["wage"])),
    ]


def string_card() -> dict:
    """One string-output card, numbers computed by the engine."""
    frame = assembled_frame()
    ran = engine.execute(frame, HID_BLOCK)
    answer = {"variable": "hid", "mapping": {"sources": []},
              "logic": {"response_map": []}}
    numbers = engine.card_numbers(answer, ran["frame"],
                                  labels=ran["labels"],
                                  source_frame=frame)
    return card_mod.build_card(**_parts(
        "hid", "Household id text  (fixture: string)", HID_BLOCK,
        [], numbers))


def build_survey(root: Path, cards: list[dict] | None = None) -> Path:
    """One fixture survey on disk, ready for a fidelity run.

    ``root`` is an empty folder. The raw data lands under Data/Stata,
    the assembled dataset where prep-2's assembly saves it, and the
    cards under Work/harmonization/cards. Returns the survey folder.
    """
    import pyreadstat  # noqa: PLC0415

    import fidelity  # noqa: PLC0415

    survey = Path(root) / SURVEY_ID
    stata_dir = survey / "Data" / "Stata"
    stata_dir.mkdir(parents=True)
    pyreadstat.write_dta(assembled_frame(),
                         str(stata_dir / "raw_household.dta"))
    assembled = (survey / "Work" / "harmonization-prep" / "assembly"
                 / DATA_NAME)
    assembled.parent.mkdir(parents=True)
    pyreadstat.write_dta(assembled_frame(), str(assembled))
    import execution_fixtures
    context = execution_fixtures.bind_assembly(survey, assembled_frame(), "raw_household.dta", ["hhid"])
    cards_dir = survey / "Work" / "harmonization" / "cards"
    for card in cards if cards is not None else three_cards():
        execution_fixtures.bind_card(card, context)
        fidelity.save_card(card, cards_dir)
    return survey


def approved_upstream(variable: str = "one",
                      block: str = "gen one = 1") -> dict:
    """One approved upstream card whose block the do-file must place
    before every candidate block."""
    parts = _parts(variable, "Upstream fixture", block, [],
                   {"engine": {"n": 10, "missing": 0, "by_category": {}},
                    "stata_agrees": True, "prior_year": None,
                    "benchmark": None})
    parts["section"] = "upstream"
    card = card_mod.build_card(**parts)
    card["review"]["state"] = "approved"
    card["review"]["approved_by"] = "the fixture"
    return card
