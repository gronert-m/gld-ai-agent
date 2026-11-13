"""The invented survey and the scripted model of the D2a whole run.

Owner, 2026-10-04: "1 2 6 7... I think pretty much they are all important".
The whole run shows the hsize card (a count by code) and the cards of
nlfreason, potential_lf and underemployment (routes from a scripted fill).
The free replay of the build uses the same survey and the same answers.
The JOB find classifies the three labor variables (routes build, addition
C): "several questions" by default, so the fill may send routes.

The survey is the synthetic survey of the run tests (TST_2024_LFS) with 12
invented people in 5 households and invented labor columns. An invented
unique-id-findings.json gives the key hhid, pid, so code builds hhid and
pid. The lstatus proposal of the run fixture gives 1 to q_work 1 and 3 to
everyone else, and the labor-age rule (minlaborage 15) clears the children.
Every key, column, code, label and value in here is invented.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import pandas as pd  # noqa: E402

import labor_fixtures as lf  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
from test_keys import master  # noqa: E402

NAN = float("nan")
# (hhid, pid, q_work, age, look, avail, more_hours, avail_more, why_na, why_ns)
PEOPLE = [
    (1, 1, 1, 45, NAN, NAN, 1, 2, NAN, NAN),   # employed, wants more hours
    (1, 2, 2, 40, 2, 1, NAN, NAN, NAN, 2),     # available, did not search
    (1, 3, 2, 10, NAN, NAN, NAN, NAN, NAN, NAN),  # a child
    (2, 1, 1, 30, NAN, NAN, 2, NAN, NAN, NAN),  # employed, no more hours
    (2, 2, 2, 22, 1, 2, NAN, NAN, 1, NAN),      # searched, not available
    (3, 1, 2, 70, 2, 2, NAN, NAN, 3, 3),        # neither; retired
    (4, 1, 1, 50, NAN, NAN, NAN, NAN, NAN, NAN),  # employed, no answer
    (4, 2, 2, 48, 2, 2, NAN, NAN, 4, 1),        # neither; both reasons
    (4, 3, 2, 19, 2, NAN, NAN, NAN, NAN, 1),    # availability blank
    (4, 4, 2, 8, NAN, NAN, NAN, NAN, NAN, NAN),  # a child
    (5, 1, 1, 33, NAN, NAN, 1, 1, NAN, NAN),    # employed, wants more hours
    (5, 2, 2, 31, 2, 1, NAN, NAN, NAN, 6),      # available, did not search
]
NAMES = ("hhid", "pid", "q_work", "age", "look", "avail", "more_hours",
         "avail_more", "why_na", "why_ns")
# Each result by hand, in the row order of PEOPLE.
HSIZE = [3, 3, 3, 2, 2, 1, 4, 4, 4, 4, 2, 2]
LSTATUS = [1, 3, None, 1, 3, 3, 1, 3, 3, None, 1, 3]
POTENTIAL_LF = [None, 1, None, None, 1, 0, None, 0, None, None, None, 1]
UNDEREMPLOYMENT = [1, None, None, 0, None, None, None, None, None, None, 1, None]
NLFREASON = [None, 2, None, None, 1, 3, None, 4, 1, None, None, 5]
LABELS = {"look": "Looked for work in the last four weeks",
          "avail": "Could start work within two weeks",
          "more_hours": "Would like to work more hours",
          "avail_more": "Could start more hours within two weeks",
          "why_na": "Reason not available to start work",
          "why_ns": "Reason did not look for work"}
VALUE_LABELS = {
    "look": dict(lf.YES_NO), "avail": dict(lf.YES_NO),
    "more_hours": dict(lf.YES_NO), "avail_more": dict(lf.YES_NO),
    "why_na": dict(lf.AVAILABILITY_REASONS), "why_ns": dict(lf.SEARCH_REASONS)}
KEY = ["hhid", "pid"]
ROLES = {"hhid": "household", "pid": "person line"}
# The cards that the run approves; every other card gets [k].
APPROVE = ("survey constants", "hhid and pid", "age", "hsize", "minlaborage",
           "lstatus", "icls_v", "nlfreason", "potential_lf", "underemployment")
FIND_COLUMNS = {"potential_lf": ["look", "avail"],
                "underemployment": ["more_hours", "avail_more"],
                "nlfreason": ["why_na", "why_ns"]}


def frame(*, duplicate_key: bool = False) -> pd.DataFrame:
    """The 12 invented people, with the columns of the payload fixture."""
    rows = [dict(zip(NAMES, person)) for person in PEOPLE]
    for row in rows:
        row["respondent_name"] = "Alice" if row["pid"] == 1 else "Bob"
        row["digit_code"] = f"{row['pid']:02d}"
        row["weight"] = 1.25
    return pd.DataFrame(rows)


def plant(case) -> Path:
    """Plant the survey in a PayloadBuilderTests case and write the key file
    of prep. It returns the survey folder."""
    case.frame = frame
    case.plant(extra_labels=LABELS, extra_value_labels=VALUE_LABELS)
    (case.prep / "unique-id-findings.json").write_text(
        json.dumps({"survey": "TST", "datasets": [master(KEY, ROLES)]}),
        encoding="utf-8")
    return case.survey.resolve()


def on_form(proposal: dict, document: str) -> dict:
    """The proposal with its questions on the invented form and one
    questionnaire evidence item."""
    proposal = copy.deepcopy(proposal)
    proposal["evidence"] = [{"id": "e1", "kind": "questionnaire",
                             "reference": f"{document}:labor", "page": 1, "quote": None}]
    for question in proposal["questions"]:
        question["document_id"] = document
        question["page"] = 1
    return proposal


def find_questions(proposal: dict, document: str) -> list[dict]:
    """The questions of a proposal in the form of the find."""
    found = []
    for question in proposal["questions"]:
        found.append({"id": question["id"], "document_id": document,
                      "printed_id": question["printed_id"], "page": 1,
                      "text_original": None, "text_en": question["text_en"],
                      "wording": "original_english", "response_type": "single_choice",
                      "options": [{"code": item["code"], "text_en": item["text_en"],
                                   "text_original": None}
                                  for item in question["options"]],
                      "universe": None, "routing": None, "reference_period": None})
    return found


BUILDS = {"potential_lf": lf.potential_lf_routes,
          "underemployment": lf.underemployment_routes,
          "nlfreason": lf.nlfreason_routes}
# CHANGED (2026-10-04, D2a on the routes commit acc6d2e): the JOB find
# classifies the three labor variables first (routes build, addition C).
# Owner, 2026-10-04: "it should first classify if this is a multi-varianle
# of multi-qeuestion resopnse". The fill may send routes only for a variable
# that the find marks "several questions". The reasons are invented.
SEVERAL = "several questions"
ONE = "one question"
REASONS = {
    (SEVERAL, "potential_lf"): "potential_lf needs P1 and P2: 1 when the "
                               "person looked but could not start, or could "
                               "start but did not look.",
    (SEVERAL, "underemployment"): "underemployment needs U1 for the wish; U2 "
                                  "asks the availability, which the owner's "
                                  "rule does not need.",
    (SEVERAL, "nlfreason"): "nlfreason needs R1 and R2: R2 gives the reason "
                            "only when R1 is blank.",
    (ONE, "potential_lf"): "P1 alone is taken to give potential_lf.",
    (ONE, "underemployment"): "U1 alone gives the wish for more hours.",
    (ONE, "nlfreason"): "R1 alone is taken to give nlfreason.",
}


def classification(variable: str, kind: str = SEVERAL) -> dict:
    """The classification field of the JOB find for one labor variable."""
    found = {"kind": kind, "reason": REASONS[(kind, variable)]}
    if kind == SEVERAL:
        found["chain"] = "questionnaire"
    return found


def underemployment_recode() -> dict:
    """underemployment from U1 (more_hours) alone: a recode, the strategy of
    a "one question" variable. 1 = Yes (wants more hours), 2 = No."""
    proposal = lf.underemployment_routes()
    proposal["questions"] = proposal["questions"][:1]
    proposal["bindings"] = proposal["bindings"][:1]
    proposal["sources"] = proposal["sources"][:1]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": "more_hours",
        "mapping": [{"source_codes": [1], "target": 1, "evidence_refs": ["e1"]},
                    {"source_codes": [2], "target": 0, "evidence_refs": ["e1"]}],
        "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
        "explanation": "U1 alone gives the wish for more hours."}
    return proposal


class D2aScript(rf.RunScript):
    """The scripted model: the run fixture, with the JOB find naming the
    labor questions and the JOB fill giving the routes of labor_fixtures.

    ``kinds`` gives the classification of each labor variable in the JOB
    find (default: "several questions" for the three). ``builds`` replaces
    the proposal of a labor variable (default: the routes of BUILDS)."""

    def __init__(self, *, kinds=None, builds=None, **options):
        super().__init__(**options)
        self.kinds = {variable: SEVERAL for variable in BUILDS}
        self.kinds.update(kinds or {})
        self.builds = {**BUILDS, **(builds or {})}
        for variable, build in self.builds.items():
            self.proposals[variable] = (
                lambda opening, build=build: on_form(
                    build(), opening["shared_payload"]["questionnaires"]
                    ["documents"][0]["id"]))

    def find(self, opening):
        calls = super().find(opening)
        if opening["section"] != "JOB":
            return calls
        name, found = calls[0]
        document = opening["questionnaires"][0]["document_id"]
        for variable, build in BUILDS.items():
            proposal = build()
            found["questions"] += find_questions(proposal, document)
            found["shortlist"][variable] = {
                "columns": FIND_COLUMNS[variable],
                "question_ids": [item["id"] for item in proposal["questions"]],
                "classification": classification(variable, self.kinds[variable])}
        return [(name, found)]


def answer(asked: list[str], lines: list[str], approve=APPROVE):
    """The ask of the run: [a] on the cards of ``approve``, [k] on every
    other card, "no" to the fetch question and Enter to the retry question."""
    def ask(prompt):
        if prompt.startswith("Type reviewed"):
            raise AssertionError("The Type reviewed prompt is gone (B4b item 15).")
        folded = prompt.casefold()
        if "fetch" in folded or "benchmark" in folded:
            reply = "no"
        elif "again" in folded:
            reply = ""
        # CHANGED (2026-10-26, the end of the run): Enter at the question of a
        # review after the last card, so the run goes on to its end. A
        # skipped card that shows again gets [k] again, as on the first
        # pass. Owner, 2026-10-26: "Then it should ask would you like to
        # review other variables approved or set to missing?".
        # CHANGED (2026-10-28, the review question): the prompt is the second
        # line of the question, after the head line "Would you like to review
        # other variables, approved or set to missing?". It matched the head.
        # CHANGED (2026-11-13, check of release 24): the fixture reads the
        # prompts from section_run (REVIEW_QUESTION, REVIEW_SECTION), so a
        # new text of the question cannot leave the fixture behind. It
        # matched the old text "Type a name, or press Enter to make the
        # do-file", and the review got [k] in place of Enter.
        elif prompt.startswith((section_run.REVIEW_QUESTION.rstrip(),
                                section_run.REVIEW_SECTION.rstrip())):
            reply = ""
        else:
            name = prompt.rstrip().rsplit(" ", 1)[0]
            reply = "a" if name in approve and name not in asked else "k"
            asked.append(name)
        lines.append(prompt + reply)
        # CHANGED (2026-11-13, join of release 24): 4000 lines, as in
        # test_whole_run_b2. The run of 10 agents with the card spacing
        # prints more than 2000 lines. The number of questions does not
        # change; the guard still stops a run that asks with no end.
        if len(lines) > 4000:
            raise AssertionError("The run asked too many questions.")
        return reply

    return ask

