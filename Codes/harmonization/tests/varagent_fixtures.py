"""The invented survey the variable agent tests run on.

Everything here is invented. The survey QRV_2021_LFS carries one
person dataset with two sentinels that sit in DATA cells and nowhere
else: the number 424242.5 is the maximum of the continuous wage_amt
column, and the string SENTINEL_LEAK_STR is a value of the string
pay_note column. The boundary tests assert that neither reaches a tool
answer, a prompt text or a card field, even when the fake probes for
them. The string pay_code column is the opposite direction: a
string-coded categorical whose values are the digit codes "1" and
"2", which a tool answer may enumerate.

The dataset holds three coding targets:

* wage: one component, b5_q5, a numeric categorical with value
  labels. The happy path codes it as case A.
* empstat: the provided emp_nso plus the component work1, case B1.
  The two agree on 57 of 60 rows, so the measured agreement share is
  0.95 exactly.
* contract: asked in the questionnaire (B5_q6) and captured by no
  variable, case D, the give-up path.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pyreadstat

SURVEY = "QRV_2021_LFS"
SENTINEL_NUMBER = 424242.5
SENTINEL_TEXT = "SENTINEL_LEAK_STR"

VALUE_LABELS = {
    "b5_q5": {1: "Bracket 20-100", 2: "Bracket 100-500",
              3: "Bracket 500 and over"},
    "work1": {1: "Yes", 2: "No"},
    "emp_nso": {1: "Employed", 2: "Not employed"},
}
COLUMN_LABELS = {"hhid": "Household number",
                 "work1": "Did any work last week?",
                 "emp_nso": "Employment status (NSO)",
                 "wage_amt": "Weekly wage amount",
                 "pay_note": "How the wage was paid",
                 "pay_code": "Payment mode code",
                 "b5_q5": "Weekly wage bracket"}


def persons_frame() -> pd.DataFrame:
    rows = []
    for number in range(60):
        work1 = 1 if number < 40 else 2
        emp_nso = 2 if number < 3 else (1 if work1 == 1 else 2)
        rows.append({
            "hhid": 1000 + number,
            "work1": work1,
            "emp_nso": emp_nso,
            "wage_amt": SENTINEL_NUMBER if number == 30
            else 100.0 + number * 3.5,
            "pay_note": SENTINEL_TEXT if number == 12
            else ("cash" if number % 2 else "kind"),
            "pay_code": "1" if number % 2 else "2",
            "b5_q5": 1 + (number % 3),
        })
    return pd.DataFrame(rows)


# The rows the fixture plants: emp_nso disagrees with the rebuild on
# rows 0 to 2, so the agreement share is 57 / 60.
AGREEMENT_SHARE = 57 / 60

QUESTION_INDEX = {
    "survey": SURVEY,
    "document": "QRV_2021_LFS_Q-Household.pdf",
    "language": "English",
    "pages": 40,
    "schema": 1,
    "entries": [
        {"id": "B51_q1", "block": "5.1", "number": "1", "page": 10,
         "text": "Did you do any work last week?",
         "options": [{"code": "1", "label": "Yes"}],
         "universe": "all household members", "goto": None,
         "source": "page_model", "sure": True, "continues_from": None},
        {"id": "B5_q3", "block": "5", "number": "3", "page": 31,
         "text": "How much was the wage last week?", "options": [],
         "universe": "employed wage workers", "goto": None,
         "source": "page_model", "sure": True, "continues_from": None},
        {"id": "B5_q5", "block": "5", "number": "5", "page": 32,
         "text": "Which bracket holds the weekly wage?",
         "options": [{"code": "1", "label": "20-100"}],
         "universe": "employed wage workers", "goto": None,
         "source": "page_model", "sure": True, "continues_from": None},
        {"id": "B5_q6", "block": "5", "number": "6", "page": 32,
         "text": "Does the job have a written contract?", "options": [],
         "universe": "employed wage workers", "goto": None,
         "source": "page_model", "sure": True, "continues_from": None},
    ],
    "unread_pages": [],
    "doubtful": 0,
}

SURVEY_CONTEXT = {
    "survey": SURVEY,
    "country": "QRV", "year": "2021", "acronym": "LFS",
    "datasets": {"D1": "persons.dta"},
    "currency": None,
    "currency_note": "the currency is not in prep-2's outputs.",
}

CANDIDATES = {
    "section": "labor",
    "made_by": "hand-written fixture",
    "entries": {
        "wage": {
            "components": [
                {"variable": "b5_q5", "dataset": "D1",
                 "question": "B5_q5"}],
            "reason": "the label names the weekly wage bracket"},
        "empstat": {
            "provided": {"variable": "emp_nso", "dataset": "D1"},
            "components": [
                {"variable": "work1", "dataset": "D1",
                 "question": "B51_q1"}],
            "reason": "the NSO status and the activity question both "
                      "exist"},
        "contract": {
            "not_found": True,
            "reason": "the question exists and no variable holds it"},
    },
}

def gld_page(variable: str, label: str,
             data_type: str = "numeric_continuous") -> str:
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

`{variable}` is an invented GLD variable page used by the tests. This page is
an invented fixture.
"""


GLD_PAGES = {
    "wage": gld_page("wage", "Wage") + """

## Categories

Continuous, local currency.
""",
    "empstat": gld_page("empstat", "Employment status",
                         "categorical_unordered"),
    "contract": gld_page("contract", "Written contract", "binary"),
}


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
    for name, text in GLD_PAGES.items():
        (schema_dir / f"VAR-{name}.md").write_text(text, encoding="utf-8")
    return {
        "gld_schema": root / "gld_schema",
        "survey_context": work / "survey_context.json",
        "candidates": work / "candidates-labor.json",
        "question_index": work / "question_index.json",
        "data_dir": data_dir,
        "cards_dir": cards_dir,
        "briefs": work / "briefs",
    }
