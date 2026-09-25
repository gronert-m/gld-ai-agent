"""The invented survey the brief tests run on.

Everything here is invented. The survey QRV_2020_LFS carries one
person dataset with two sentinels that sit in DATA cells and nowhere
else: the number 424242.5 is the maximum of the continuous wage_amt
column, and the string SENTINEL_LEAK_STR is a value of the string
pay_note column. The boundary test asserts that neither reaches a
brief or a prompt part. b5_q5 is a numeric categorical with value
labels, so the response card must carry its codes, labels and counts.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pyreadstat

SURVEY = "QRV_2020_LFS"
SENTINEL_NUMBER = 424242.5
SENTINEL_TEXT = "SENTINEL_LEAK_STR"

VALUE_LABELS = {"b5_q5": {1: "Bracket 20-100", 2: "Bracket 100-500",
                          3: "Bracket 500 and over"}}
COLUMN_LABELS = {"hhid": "Household number",
                 "wage_amt": "Weekly wage amount",
                 "pay_note": "How the wage was paid",
                 "b5_q5": "Weekly wage bracket"}


def persons_frame() -> pd.DataFrame:
    rows = []
    for number in range(60):
        rows.append({
            "hhid": 1000 + number,
            "wage_amt": SENTINEL_NUMBER if number == 30
            else 100.0 + number * 3.5,
            "pay_note": SENTINEL_TEXT if number == 12
            else ("cash" if number % 2 else "kind"),
            "b5_q5": 1 + (number % 3),
        })
    return pd.DataFrame(rows)


QUESTION_INDEX = {
    "survey": SURVEY,
    "document": "QRV_2020_LFS_Q-Household.pdf",
    "language": "English",
    "pages": 40,
    "schema": 1,
    "entries": [
        {"id": "B5_q3", "block": "5", "number": "3", "page": 31,
         "text": "How much was the wage last week?", "options": [],
         "universe": "employed wage workers", "goto": None,
         "source": "page_model", "sure": True, "continues_from": None},
        {"id": "B5_q4", "block": "5", "number": "4", "page": 31,
         "text": "How was the wage paid?", "options": [],
         "universe": "employed wage workers", "goto": None,
         "source": "page_model", "sure": True, "continues_from": None},
        {"id": "B5_q5", "block": "5", "number": "5", "page": 32,
         "text": "Which bracket holds the weekly wage?",
         "options": [{"code": "1", "label": "20-100"}],
         "universe": "employed wage workers", "goto": None,
         "source": "page_model", "sure": True, "continues_from": None},
    ],
    "unread_pages": [],
    "doubtful": 0,
}

SURVEY_CONTEXT = {
    "survey": SURVEY,
    "country": "QRV", "year": "2020", "acronym": "LFS",
    "datasets": {"D1": "persons.dta"},
    "currency": None,
    "currency_note": "the currency is not in prep-2's outputs.",
}

CANDIDATES = {
    "section": "labor",
    "made_by": "hand-written fixture",
    "entries": {
        "wage": {
            "provided": {"variable": "wage_amt", "dataset": "D1",
                         "question": "B5_q3"},
            "components": [
                {"variable": "pay_note", "dataset": "D1",
                 "question": "B5_q4"},
                {"variable": "b5_q5", "dataset": "D1",
                 "question": "B5_q5"}],
            "reason": "the labels name the weekly wage"},
        "orphan": {
            "provided": {"variable": "wage_amt", "dataset": "D1",
                         "question": "B9_q9"},
            "components": [],
            "reason": "cites a question the index does not hold"},
    },
}

def gld_page(variable: str, label: str | None = None,
             data_type: str = "numeric_continuous") -> str:
    """One complete invented GLD page that the contract compiler accepts."""
    label = label or variable.replace("_", " ").title()
    return f"""---
variable_id: VAR-{variable}
canonical_label: "{label}"
variable_name: {variable}
module_id: MOD-LAB
gld_version: "1.0"
schema_version: "0.2"
status: draft
tier: "TO BE DEFINED"
unit_of_analysis: individual
mapping_role: atomic
data_type: {data_type}
value_codes: null
allowed_range: null
derived_from: []
derives_to: []
country_parameters: []
prerequisites: []
rules: []
exceptions: []
external_standards: []
source_hints:
  question_keywords: []
  typical_section_names: []
---

## Definition

`{variable}` is the GLD variable for the wage of the main job. This page is
an invented fixture.
"""


GLD_PAGE = gld_page("wage", "Wage")

PRIOR_CARD = {"variable": "age", "case": "A", "display_case": "A",
              "review": {"state": "approved", "history": [],
                         "approved_by": "fixture", "approved_at": None}}


def write_survey(root: Path) -> dict:
    """Write the whole fixture and return the paths dict build_brief
    takes."""
    root = Path(root)
    survey = root / SURVEY
    data_dir = survey / "Data" / "Stata"
    work = survey / "Work" / "harmonization"
    schema_dir = root / "gld_schema" / "LAB"
    cards_dir = work / "cards"
    for folder in (data_dir, work, schema_dir, cards_dir):
        folder.mkdir(parents=True, exist_ok=True)

    pyreadstat.write_dta(persons_frame(), str(data_dir / "persons.dta"),
                         column_labels=COLUMN_LABELS,
                         variable_value_labels=VALUE_LABELS)
    (work / "question_index.json").write_text(
        json.dumps(QUESTION_INDEX, indent=2), encoding="utf-8")
    (work / "survey_context.json").write_text(
        json.dumps(SURVEY_CONTEXT, indent=2), encoding="utf-8")
    (work / "candidates-labor.json").write_text(
        json.dumps(CANDIDATES, indent=2), encoding="utf-8")
    (schema_dir / "VAR-wage.md").write_text(GLD_PAGE, encoding="utf-8")
    (cards_dir / "age.json").write_text(json.dumps(PRIOR_CARD, indent=2),
                                        encoding="utf-8")
    return {
        "gld_schema": root / "gld_schema",
        "survey_context": work / "survey_context.json",
        "candidates": work / "candidates-labor.json",
        "question_index": work / "question_index.json",
        "data_dir": data_dir,
        "cards_dir": cards_dir,
        "briefs": work / "briefs",
    }
