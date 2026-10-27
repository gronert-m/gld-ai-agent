"""The invented LS surveys of the option B tests (2026-10-05).

Added (2026-10-05, option B). Every column, code, label and value in here
is invented. The survey is the run fixture (run_fixtures.RunCase) with four
more invented columns: the job search answer q_search, the availability
answer q_avail, an NSO labor status nso_status and the ages 12, 35, 48 and
8. The parity proposal has an employment route, an unemployment route and
an outside route, the printed age universe "aged 10 and over", and the code
alignment of the NSO status. minlaborage is 15, so the labor-age rule clears
the person aged 12, and the person aged 8 is outside the universe.

The code of 7a906b8 (before option B) ran this survey once with the same
proposal, from its lstatus session. That run made the three files
tests/golden/lstatus-parity-card.txt, lstatus-parity-block.do and
lstatus-parity-counts.json. The parity test compares the LS fill of now
with them.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import run_fixtures as rf

NAN = float("nan")
EXTRA_COLUMNS = {
    "age": [12, 35, 48, 8],
    "q_search": [NAN, 1.0, NAN, 1.0],
    "q_avail": [NAN, 1.0, NAN, 1.0],
    "nso_status": [1.0, 2.0, 1.0, 3.0],
}
EXTRA_LABELS = {
    "q_search": "Looked for work in the last four weeks",
    "q_avail": "Could start work within two weeks",
    "nso_status": "Labour force status (NSO)",
}
EXTRA_VALUE_LABELS = {
    "q_search": {1: "Yes", 2: "No"},
    "q_avail": {1: "Yes", 2: "No"},
    "nso_status": {1: "Employed", 2: "Unemployed", 3: "Outside the labour force"},
}
# The title line of the lstatus card, and the first line after the card.
CARD_TITLE = "Labour (LS) 2/3 - lstatus"
# CHANGED (2026-10-26, set to missing): the first line of the keys, with
# [m]. The row of five keys is wider than the screen, so [c] is on the next
# line. It was "[a] approve   [s] spawn agent (billable)   [k] skip   [c]
# show the harmonization code". Owner, 2026-10-26: "a s k c and m for
# missing".
CARD_KEYS = ("[a] approve   [s] spawn agent (billable)   [k] skip   "
             "[m] set to missing")


class ParityCase(rf.RunCase):
    """The run fixture with the invented labor columns."""

    def setUp(self):
        self.case = rf.payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant(
            extra_columns={"Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1],
                           **EXTRA_COLUMNS},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement", **EXTRA_LABELS},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                "Urban_Rural": {1: "Urban", 2: "Rural"},
                                **EXTRA_VALUE_LABELS})
        self.survey = self.case.survey.resolve()
        self.work = (self.survey / rf.payload_fixtures.HARMONIZED / "Work"
                     / "harmonization")


def test_of(qid: str, value) -> dict:
    """A questionnaire test: question ``qid`` equals ``value``."""
    return {"input": {"question_id": qid}, "operator": "eq", "value": value}


def lstatus_proposal(document_id: str) -> dict:
    """The invented lstatus proposal of the parity run."""
    from test_schema_catalog import base  # noqa: PLC0415

    proposal = base("lstatus")
    proposal["status"] = "proposed"
    proposal["scope"]["applies_if"] = {
        "input": {"source_id": "age"}, "operator": "ge", "value": 10}
    proposal["sources"] = [
        {"id": "q_work", "kind": "raw_answer", "missing_codes": []},
        {"id": "q_search", "kind": "raw_answer", "missing_codes": []},
        {"id": "q_avail", "kind": "raw_answer", "missing_codes": []},
        {"id": "age", "kind": "raw_answer", "missing_codes": []},
        {"id": "nso_status", "kind": "provided_classification", "missing_codes": []},
    ]
    proposal["evidence"] = [
        {"id": "e-q1", "kind": "questionnaire", "reference": f"{document_id}:Q1",
         "page": 1, "quote": None},
        {"id": "e-prof", "kind": "profile", "reference": "q_work", "page": None,
         "quote": None},
    ]
    questions = []
    for qid, text, _column in (
            ("Q1", "Did you work for pay or profit last week?", "q_work"),
            ("Q2", "Did you look for work in the last four weeks?", "q_search"),
            ("Q3", "Could you start work within two weeks?", "q_avail")):
        questions.append({
            "id": qid, "document_id": document_id, "printed_id": qid, "page": 1,
            "text_en": text, "wording": "original_english",
            "response_type": "single_choice",
            "options": [{"code": 1, "text_en": "Yes"}, {"code": 2, "text_en": "No"}],
            "universe": "Household members aged 10 and over",
            "routing": None if qid == "Q1" else "Asked if Q1 = No",
            "applies_if": {"always": True} if qid == "Q1" else test_of("Q1", 2),
            "reference_period": "Last seven days" if qid == "Q1" else "Last four weeks",
            "evidence_refs": ["e-q1"],
        })
    proposal["questions"] = questions
    proposal["bindings"] = [{
        "question_id": qid, "status": "matched", "source_ids": [column],
        "code_map": [{"question_code": code, "source_id": column,
                      "stored_codes": [code]} for code in (1, 2)],
        "explanation": "The invented column stores the printed answers.",
    } for qid, column in (("Q1", "q_work"), ("Q2", "q_search"), ("Q3", "q_avail"))]
    routes = [
        ({"all": [test_of("Q1", 1)]}, 1, "employed",
         "A yes to the work question is employment."),
        ({"all": [test_of("Q1", 2), test_of("Q2", 1), test_of("Q3", 1)]}, 2,
         "unemployed, searched",
         "No work, a job search and availability is unemployment."),
        ({"all": [test_of("Q1", 2), test_of("Q2", 2)]}, 3, "outside, no search",
         "No work and no job search is outside the labor force."),
    ]
    proposal["construction"] = {
        "strategy": "multi_question_construction",
        "routes": [{"when": copy.deepcopy(when),
                    "questionnaire_when": copy.deepcopy(when),
                    "label": label, "assign": {"variable": "lstatus", "value": value},
                    "evidence_refs": ["e-q1", "e-prof"], "explanation": explanation}
                   for when, value, label, explanation in routes],
        "assignment_policy": "first_conclusive_route",
        "otherwise": "unresolved_missing",
        "unknown_conditions": "preserve_unknown",
        "evidence_refs": ["e-q1", "e-prof"],
        "explanation": "The invented labor module: work, then search and availability.",
    }
    proposal["domain"] = {"own_use_production": {
        "treatment": "The invented survey asks no own-use question."}}
    proposal["preserve_and_compare"] = {
        "provided_source_ids": ["nso_status"],
        "preserved_names": [{"source_id": "nso_status", "name": "lstatus_src_nso"}],
        "comparison": "requested",
        "reason": "Compare the invented NSO status by code.",
        "code_alignment": [
            {"source_id": "nso_status", "source_codes": [1], "target": 1},
            {"source_id": "nso_status", "source_codes": [2], "target": 2},
            {"source_id": "nso_status", "source_codes": [3], "target": 3},
        ],
    }
    proposal["limitations"] = []
    return proposal


def document_of(opening: dict) -> str:
    """The id of the first questionnaire document of an opening."""
    shared = opening.get("shared_payload") or {}
    return shared["questionnaires"]["documents"][0]["id"]


def parity_script() -> rf.RunScript:
    """The scripted model of the parity run: the LS fill gives minlaborage
    15, icls_v ICLS-13 and the lstatus proposal of lstatus_proposal."""
    script = rf.RunScript()
    script.proposals["lstatus"] = lambda opening: lstatus_proposal(
        document_of(opening))
    return script


def current_attempt(case: rf.RunCase, variable: str) -> Path:
    """The attempt folder that the current pointer of ``variable`` names."""
    pointer = json.loads((case.work / "variables" / variable / "current.json")
                         .read_text(encoding="utf-8"))
    return case.work / pointer["attempt_ref"]


def card_of(lines: list[str], title: str = CARD_TITLE) -> list[str]:
    """The lines of one card on the screen: from its title to its keys."""
    start = lines.index(title)
    end = lines.index(CARD_KEYS, start)
    return lines[start:end + 1]


def counts_of(attempt: Path) -> dict:
    """The value-free facts of a checked lstatus attempt that the parity
    golden holds: the checker status, the diagnostics, each check with its
    status, the result revision and the summary."""
    result = json.loads((attempt / "result.json").read_text(encoding="utf-8"))
    checker = json.loads((attempt / "checker.json").read_text(encoding="utf-8"))
    return {
        "checker_status": checker["status"],
        "diagnostics": result["diagnostics"],
        "findings": sorted([item["check"], item["status"]]
                           for item in checker["report"]["findings"]),
        "result_revision": result["result_revision"],
        "summary": result["summary"],
    }


# ---------------------------------------------------------------------------
# the survey with no document
# ---------------------------------------------------------------------------

ONE = {"kind": "one question", "reason": "Invented: one column gives it."}
SEVERAL = {"kind": "several questions",
           "reason": "Invented: the labor module needs several questions."}
# The id of the column index as the document of a question with no
# document (section-fill.md, the LS passage).
COLUMN_INDEX = "column_index"


def no_document_find(opening: dict) -> list:
    """The scripted find of a survey with no document. For DEM it
    shortlists age. For LS: minlaborage names q_work (the first question of
    the labor module), lstatus names the labor columns, and icls_v has no
    source."""
    shortlist = {}
    for entry in opening["section_brief"]:
        name = entry["variable"]
        if name == "age":
            shortlist[name] = {"columns": ["age"], "question_ids": []}
        elif name == "minlaborage":
            shortlist[name] = {"columns": ["q_work"], "question_ids": [],
                               "classification": ONE}
        elif name == "lstatus":
            shortlist[name] = {"columns": ["q_work", "q_search", "q_avail",
                                           "nso_status", "age"],
                               "question_ids": [], "classification": SEVERAL}
        else:
            shortlist[name] = {"no_source": True, "reason": rf.NO_SOURCE}
    return [("submit_section_find", {"questions": [], "shortlist": shortlist})]


def no_document_minimum(_opening: dict) -> dict:
    """The unresolved minlaborage of a survey with no document: q_work
    first in sources, and no value."""
    from test_schema_catalog import base, source  # noqa: PLC0415

    proposal = base("minlaborage")
    proposal["sources"] = [source("q_work")]
    proposal["questions"] = []
    proposal["bindings"] = []
    proposal.update(status="unresolved", construction=None, domain=None,
                    limitations=[{"affected_refs": [],
                                  "issue": "no document states a minimum age",
                                  "needed_evidence": "A printed age filter."}])
    return proposal


def stated_minimum(_opening: dict, _first: dict) -> list:
    """The reply of the minlaborage conversation: the person states 15."""
    from test_schema_catalog import source  # noqa: PLC0415

    proposal = rf.fixed_value("minlaborage", 15)
    proposal["sources"] = [source("q_work")]
    return [("submit_variable_proposal",
             {"variable": "minlaborage", "proposal": proposal})]


def data_chain_proposal(_opening: dict | None = None) -> dict:
    """The lstatus proposal of a survey with no document: the routes of the
    parity proposal, each question written from its column, no printed
    universe, and the chain from the data (who answered)."""
    proposal = lstatus_proposal(COLUMN_INDEX)
    proposal["scope"]["applies_if"] = {"always": True}
    for question in proposal["questions"]:
        question.update(applies_if={"always": True}, routing=None,
                        universe="Not printed: the survey has no document.",
                        evidence_refs=["e-prof"])
    proposal["evidence"] = [{"id": "e-prof", "kind": "profile",
                             "reference": "q_work", "page": None, "quote": None}]
    routes = proposal["construction"]["routes"]
    for route in routes:
        route["evidence_refs"] = ["e-prof"]
    proposal["construction"]["evidence_refs"] = ["e-prof"]
    search = {"question": "Q2", "given": "Q1", "asked_if": [2],
              "reason": "q_search is blank when q_work is not 2."}
    routes[1].update(chain_source="data", data_steps=[
        search, {"question": "Q3", "given": "Q2", "asked_if": [1],
                 "reason": "q_avail is blank when q_search is not 1."}])
    routes[2].update(chain_source="data", data_steps=[dict(search)])
    return proposal


def no_document_script() -> rf.RunScript:
    """The scripted model of the survey with no document."""
    script = rf.RunScript()
    script.find = no_document_find
    script.proposals["minlaborage"] = no_document_minimum
    script.proposals["lstatus"] = data_chain_proposal
    # CHANGED (2026-10-08, no word triggers): every talk starts in question
    # mode, so the scripted agent of question mode calls request_change
    # first (rf.change_then), and the change session submits the stated 15.
    # Before, the words of the message opened change mode at once.
    script.talk_with = rf.change_then(stated_minimum)
    script.talk_reply = "Invented: minlaborage is 15, as you said."
    return script


# ---------------------------------------------------------------------------
# the saved work of 7a906b8
# ---------------------------------------------------------------------------


class OldSession:
    """A stand-in for the lstatus session of 7a906b8: one request that
    submits the parity proposal."""

    def __init__(self, system, tools, dispatch, observer):
        self.dispatch = dispatch
        self.observer = observer
        self.max_requests = None

    def set_prompt_cache_key(self, _key):
        return None

    def configure_limits(self, *, max_requests, should_stop):
        del should_stop
        self.max_requests = max_requests

    def queue_documents(self, documents):
        return len(documents)

    def run_turn(self, text, *, retry_text=None):
        del retry_text
        opening = json.loads(text)
        self.observer({"request_no": 1, "status": "completed",
                       "input_tokens": 100, "output_tokens": 20,
                       "tool_calls": ["submit_variable_proposal"],
                       "outcomes": ["dispatched"], "empty_reply": False,
                       "elapsed_seconds": 0.1})
        self.dispatch("submit_variable_proposal", {
            "variable": "lstatus",
            "proposal": lstatus_proposal(document_of(opening))})
        return "done"

    def usage(self):
        return {"requests": 1}


def approve(attempt: Path) -> None:
    """Save the approval of a checked attempt."""
    import proposal_review  # noqa: PLC0415

    checker = json.loads((attempt / proposal_review.CHECKER_RECORD)
                         .read_text(encoding="utf-8"))
    proposal_review.save_approval(
        attempt, review_acknowledged=checker["status"] == "review")


def old_layout(case: rf.RunCase, *, ls: bool = True) -> dict:
    """The saved LS work of 7a906b8 on the case survey, with age approved:
    the LAB payload of lstatus (payloads/current.json) with its saved
    extract and an approved lstatus, and the LS payload with minlaborage and
    icls_v, its find from the extract and their approvals. With ``ls``
    False, the LS payload is left out: the work of the labor-status command
    of before, which ran lstatus alone.

    The steps are those of 7a906b8, run with the functions of now: the read
    of the LAB payload (questionnaire_extract.read_or_load), the find from
    the extract, one fill of the two LS variables, the lstatus session (the
    variable agent on the LAB payload) and the free local stages. The files
    keep the paths of 7a906b8. No model call and no network call happen."""
    import payload_builder  # noqa: PLC0415
    import questionnaire_extract  # noqa: PLC0415
    import run_common  # noqa: PLC0415
    import section_run  # noqa: PLC0415
    import section_session  # noqa: PLC0415

    survey = case.survey
    lab = payload_builder.build_and_persist_lstatus_payload(survey)
    script = rf.RunScript()
    extract = questionnaire_extract.read_or_load(
        survey, lab, runner_factory=script.factory, say=lambda _line: None)
    old_ls = None
    if ls:
        old_ls = payload_builder.build_and_persist_payload(
            survey, section="LS", assigned_variables=("minlaborage", "icls_v"))
        find = questionnaire_extract.find_from_extract(
            survey, old_ls, extract, section="LS", extract_revision=lab.revision)
        fill = section_session.run_section_fill(
            survey, old_ls, section="LS", variables=["minlaborage", "icls_v"],
            find=find, runner_factory=script.factory,
            column_loader=run_common._column_loader(old_ls))
        for attempt in fill.attempts.values():
            section_run._execute_and_persist(survey, old_ls, attempt,
                                             section="LS")
            approve(attempt)
    session = section_session.run_variable_agent(
        survey, lab, variable="lstatus",
        runner_factory=lambda _provider, system, tools, dispatch, *, observer=None:
            OldSession(system, tools, dispatch, observer))
    lstatus = Path(session.proposal_path).parent
    section_run._execute_lstatus(survey, lab, lstatus, section="LAB")
    approve(lstatus)
    return {"lab": lab, "old_ls": old_ls, "lstatus": lstatus,
            "extract": questionnaire_extract.extract_path(case.work, lab.revision)}


def files_of(folder: Path) -> dict[str, bytes]:
    """Every file under ``folder`` by its relative path, with its bytes."""
    return {path.relative_to(folder).as_posix(): path.read_bytes()
            for path in sorted(folder.rglob("*")) if path.is_file()}
