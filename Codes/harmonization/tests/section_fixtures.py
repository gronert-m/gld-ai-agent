"""Invented metadata-only fixtures for the Step 6 section agent tests.

The sentinels in ``raw_rows`` stand for respondent values.  A section-agent
prompt, candidate artifact, checker answer, or failure report must never carry
either sentinel.  The public inventory input contains names and labels only.
"""
from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path

import card_fixtures
import revisions


SURVEY = "QRV_2026_LFS"
SECTION = "labor"
SENTINEL_NUMBER = 987654321.125
SENTINEL_TEXT = "RESPONDENT_SECRET_STEP6"

LEGEND = {
    "D1": "men.dta",
    "D2": "women.dta",
    "D3": "retired.dta",
}

SOURCE_INVENTORY = [
    {"dataset": "men.dta", "variable": "pid", "label": "Person ID"},
    {"dataset": "men.dta", "variable": "wt_raw", "label": "Selection factor"},
    {"dataset": "men.dta", "variable": "work1", "label": "Worked last week"},
    {"dataset": "men.dta", "variable": "xopaque", "label": "Form item ZX-41"},
    {"dataset": "women.dta", "variable": "pid", "label": "Person ID"},
    {"dataset": "women.dta", "variable": "wt_final", "label": "Final survey weight"},
    {"dataset": "women.dta", "variable": "avail1", "label": "Available for work"},
    {"dataset": "retired.dta", "variable": "old_status", "label": "Superseded status"},
]

EXECUTION_NAMES = {
    ("D1", "pid"): "pid",
    ("D1", "wt_raw"): "wt_raw_m",
    ("D1", "work1"): "work1",
    ("D1", "xopaque"): "xopaque",
    ("D2", "pid"): "pid",
    ("D2", "wt_final"): "wt_final",
    ("D2", "avail1"): "avail1",
}

QUESTION_INDEX = {
    "survey": SURVEY,
    "document": "QRV_2026_LFS_questionnaire.pdf",
    "source_fingerprint": {"sha256": "a" * 64},
    "unread_pages": [],
    "entries": [
        {"id": "B5_q1", "page": 10, "text": "Did you work last week?",
         "options": [{"code": "1", "label": "Yes"}],
         "continues_from": None},
        {"id": "B5_q2", "page": 11,
         "text": "Were you available to start work?", "options": [],
         "continues_from": None},
        {"id": "B5_q2_cont", "page": 12,
         "text": "If not, why not?", "options": [],
         "continues_from": "B5_q2"},
    ],
}


class _NoRowsReader:
    """Explodes if the section pass tries to read observations."""

    def frame(self, *_args, **_kwargs):
        raise AssertionError("the section agent must not read raw rows")


class InventoryContext:
    """The small surface ``build_inventory`` should need."""

    source_inventory = deepcopy(SOURCE_INVENTORY)
    crosswalks: list[str] = []
    reader = _NoRowsReader()
    receipt = {"input_revision": "fixture-input-revision"}
    raw_rows = [{"amount": SENTINEL_NUMBER, "comment": SENTINEL_TEXT}]

    def resolve(self, dataset, variable, legend):
        handle = str(dataset)
        if handle not in legend:
            for candidate, filename in legend.items():
                if filename == handle:
                    handle = candidate
                    break
        try:
            return EXECUTION_NAMES[(handle, str(variable))]
        except KeyError as exc:
            raise ValueError("source column has no approved assembly lineage") from exc


def candidate_answer() -> dict:
    """A complete section answer with both critical variables available."""
    return {
        "schema_version": 1,
        "survey": SURVEY,
        "section": SECTION,
        "entries": {
            "weight": {
                "provided": {"dataset": "D2", "variable": "wt_final",
                             "question": None,
                             "variable_quote": "Final survey weight",
                             "question_quote": None,
                             "why": "This is the final adjusted survey weight."},
                "components": [], "not_found": False,
                "reason": "The survey identifies this as its final weight.",
                "rejected": [
                    {"dataset": "D1", "variable": "wt_raw",
                     "question": None,
                     "why": "It is the selection factor before adjustment."}],
                "sure": True, "flags": [],
            },
            "lstatus": {
                "provided": None,
                "components": [
                    {"dataset": "D1", "variable": "work1",
                     "question": "B5_q1",
                     "variable_quote": "Worked last week",
                     "question_quote": "Did you work last week?",
                     "why": "This is the employment screening question."},
                    {"dataset": "D2", "variable": "avail1",
                     "question": "B5_q2",
                     "variable_quote": "Available for work",
                     "question_quote": "Were you available to start work?",
                     "why": "Availability is an unemployment component."},
                ],
                "not_found": False,
                "reason": "Work and availability jointly construct labor status.",
                "rejected": [
                    {"dataset": "D3", "variable": "old_status",
                     "question": None,
                     "why": "This column belongs to a retired source and has no lineage."}],
                "sure": True, "flags": [],
            },
        },
        "question_leftovers": [],
    }


def missing_critical(which: str = "weight") -> dict:
    answer = candidate_answer()
    answer["entries"][which] = {
        "provided": None, "components": [], "not_found": True,
        "reason": f"No source for {which} was found in the full inventory.",
        "rejected": [
            {"dataset": "D1", "variable": "xopaque",
             "question": None,
             "why": f"The label and cited questions do not describe {which}."}],
        "sure": True,
        "flags": [f"{which} is absent"],
    }
    return answer


def validated_candidates() -> dict:
    """The expected persisted envelope after grounding the model answer."""
    value = candidate_answer()
    value.update(made_by="section_agent",
                 input_revision={"input_revision": "fixture-input-revision"})
    return value


def audit_cards() -> list[dict]:
    age = card_fixtures.age_card()
    marital = card_fixtures.marital_card()
    for held in (age, marital):
        held["checker"] = {"verdict": "not_run", "flags": []}
        held["review"]["state"] = "pending_review"
        held["contract_validation"] = {
            "contract_version": 1,
            "variable": held["variable"],
            "contract_sha256": "a" * 64,
            "source_name": f"DEM/VAR-{held['variable']}.md",
            "source_sha256": "b" * 64,
            "status": "pass",
            "checks": [],
        }
    age["agent_flags"] = [{"about": "universe", "reason": "Verify the age universe."}]
    return [age, marital]


def audit_answer() -> dict:
    return {
        "schema_version": 1,
        "survey": "IND_1999_EUS",
        "section": "demography",
        "card_reviews": [
            {"variable": "age", "flags": [
                {"kind": "universe", "basis": "semantic",
                 "text": "Confirm that visitors are included.",
                 "suggestion": "Compare the roster universe with the questionnaire.",
                 "evidence": [{"source": "card", "id": "age:universe",
                                "quote": "all household members"},
                              {"source": "agent_flag", "id": "age:agent_flags:0",
                               "quote": "Verify the age universe."}]}],
             "note": "The universe needs a human check."},
            {"variable": "marital", "flags": [], "note": ""},
        ],
        "section_flags": [],
        "ranking": [{"variable": "age", "priority": "yellow",
                     "why": "Its universe is not fully documented."}],
    }


def write_current_cards(cards_dir: Path) -> list[dict]:
    cards_dir = Path(cards_dir)
    cards = audit_cards()
    for held in cards:
        attempt = revisions.begin(cards_dir, held["variable"],
                                  {"input_revision": "fixture-card-input"})
        revisions.succeed(cards_dir, attempt, held)
    return cards


def dump(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
