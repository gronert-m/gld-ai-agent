"""The invented cards the card tests run on.

The three cards reproduce the approved screens of design note section
7.1 with the note's own invented values: age (case A, no transform),
occup_isco (case A plus a lookup) and wage (case B2 plus an
imputation). The marital card reproduces the note's supplementary
snippets: the "rejected:" line and the MAP table's full form. Every
number is the note's invented number.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import card as card_mod  # noqa: E402


def age_parts() -> dict:
    return {
        "survey": "IND_1999_EUS", "section": "demography",
        "variable": "age",
        "definition": "Individual age  (GLD: integer, years)",
        "case": "A", "transforms": [],
        "mapping": {"sources": [
            {"variable": "B4_q5", "dataset": "D1",
             "question": {"id": "B4_q5", "text": "Age in completed years",
                          "page": 12},
             "note": ""}],
            "evidence": "the label and the question agree",
            "alternatives_rejected": []},
        "case_evidence": {},
        "logic": {"universe": "all household members",
                  "stata_block": ("gen age = B4_q5\n"
                                  "replace age = 98 if age > 98 & age != ."),
                  "response_map": [], "missing_tokens": [],
                  "depends_on": [], "feeds": []},
        "numbers": {"engine": {"n": 596686, "missing": 214,
                               "by_category": {}, "min": 0, "max": 98},
                    "stata_agrees": True, "prior_year": None,
                    "benchmark": None},
    }


def age_card() -> dict:
    return card_mod.build_card(checker={"verdict": "ok", "flags": []}, **age_parts())


AGE_PLACE = {"section": "demography", "n": 2, "of": 9, "card": 2}


def occup_parts() -> dict:
    return {
        "survey": "IND_1999_EUS", "section": "labor",
        "variable": "occup_isco",
        "definition": "Occupation, ISCO-88  (GLD: 4-digit code)",
        "case": "A",
        "transforms": [{"type": "lookup", "component": None,
                        "detail": {
                            "from": "NCO-68", "to": "ISCO-88",
                            "crosswalk": "India_occup_correspondences.dta",
                            "unmatched": {"codes": 3, "rows": 412,
                                          "to": "missing",
                                          "listed": ["101", "204", "307"],
                                          "unlisted": 0}}}],
        "mapping": {"sources": [
            {"variable": "B51_q6", "dataset": "D3",
             "question": {"id": "B5.1_q6", "text": "Occupation (NCO-68)",
                          "page": 28},
             "note": ""},
            {"variable": "nco_68", "dataset": "D14", "question": None,
             "note": "(crosswalk: India_occup_corr...)"}],
            "evidence": "the label names the NCO-68 code",
            "alternatives_rejected": []},
        "case_evidence": {},
        "logic": {"universe": "",
                  "stata_block": ("merge m:1 nco_68 using "
                                  "\"`path_in_stata'/India_occup...\"\n"
                                  "gen occup_isco = isco_88"),
                  "response_map": [], "missing_tokens": [],
                  "depends_on": [], "feeds": [],
                  "map_note": ("(300 codes; the 15 biggest shown; 285 "
                               "more in the card file)")},
        "numbers": {"engine": {"n": 227802, "missing": 1204,
                               "by_category": {}},
                    "stata_agrees": True, "prior_year": None,
                    "benchmark": None},
    }


def occup_card() -> dict:
    return card_mod.build_card(checker={"verdict": "ok", "flags": []}, **occup_parts())


OCCUP_PLACE = {"section": "labor", "n": 12, "of": 31, "card": 38}


def wage_parts() -> dict:
    return {
        "survey": "IND_1999_EUS", "section": "labor", "variable": "wage",
        "definition": "Wage, main job  (GLD: continuous, local currency)",
        "case": "B2",
        "transforms": [{"type": "imputation", "component": None,
                        "detail": {
                            "assumption": "bracket midpoint",
                            "sensitivity": {"statistic": "mean",
                                            "lower": 1050,
                                            "midpoint": 1240,
                                            "upper": 1430},
                            "top_bracket": {"rule": "1.5 x its lower bound",
                                            "share": "4.1%"},
                            "note": ("NSO bands only; the exact wage was "
                                     "never captured (B2)")}}],
        "mapping": {"sources": [
            {"variable": "wage_band", "dataset": "D3",
             "question": {"id": "B5.3_q15", "text": "Weekly wage bracket",
                          "page": 31},
             "note": ""},
            {"variable": None, "dataset": None, "question": None,
             "note": "components asked, not captured"}],
            "evidence": "the label names the weekly wage bracket",
            "alternatives_rejected": []},
        "case_evidence": {"comparison": {
            "provided": "wage_band", "rebuilt_from": [],
            "choice": "provided",
            "why": ("components not captured; the GLD definition cannot "
                    "be applied")}},
        "logic": {"universe": "employed wage workers",
                  "stata_block": ("gen wage = 60  if wage_band == 1    "
                                  "// bracket 20-100\n"
                                  "gen wage = ..."),
                  "response_map": [], "missing_tokens": [],
                  "depends_on": ["lstatus"], "feeds": [],
                  "map_note": ("12 brackets -> midpoints  [full table in "
                               "the card file]")},
        "numbers": {"engine": {"n": 84310, "missing": 2101,
                               "by_category": {}},
                    "stata_agrees": True, "prior_year": None,
                    "benchmark": None},
    }


def wage_card() -> dict:
    return card_mod.build_card(checker={"verdict": "ok", "flags": []}, **wage_parts())


WAGE_PLACE = {"section": "labor", "n": 19, "of": 31, "card": 45,
              "cards": {"lstatus": 33}}


def marital_parts() -> dict:
    return {
        "survey": "IND_1999_EUS", "section": "demography",
        "variable": "marital",
        "definition": "Marital status  (GLD: 5 categories)",
        "case": "A", "transforms": [],
        "mapping": {"sources": [
            {"variable": "B4_q6", "dataset": "D1",
             "question": {"id": "B4_q6", "text": "Current marital status?",
                          "page": 12},
             "note": ""}],
            "evidence": "the label and the question agree",
            "alternatives_rejected": [{"id": "B4_q9",
                                       "why": "refers to the spouse"}]},
        "case_evidence": {},
        "logic": {"universe": "all household members",
                  "stata_block": "gen marital = .",
                  "response_map": [
                      {"raw": "1", "raw_label": "never married", "gld": 1,
                       "gld_label": "Never married"},
                      {"raw": "2", "raw_label": "currently married",
                       "gld": 2, "gld_label": "Married"},
                      {"raw": "9", "raw_label": "not recorded", "gld": ".",
                       "gld_label": "(missing)"}],
                  "missing_tokens": ["9"], "depends_on": [], "feeds": []},
        "numbers": {"engine": {"n": 561472, "missing": 214,
                               "by_category": {"1": 301422, "2": 260050,
                                               "9": 214}},
                    "stata_agrees": True, "prior_year": None,
                    "benchmark": None},
    }


def marital_card() -> dict:
    return card_mod.build_card(checker={"verdict": "ok", "flags": []}, **marital_parts())


MARITAL_PLACE = {"section": "demography", "n": 3, "of": 9, "card": 3}
