"""One command that walks the harmonization block end to end, free.

The simulator builds a small invented demo survey in a scratch
folder, with TWO questionnaires (a Main form and a Demographic form)
so the whole chain proves the document dimension end to end, then
runs the real chain with scripted fakes for every model step: the encoder's answers, the section candidates, the variable
agents and the checker are scripts; the engine is the real engine;
the state, the consents, the critical gate, the card machinery and
the review loop are the real code. The fidelity step runs real Stata
when a Stata install is present, and an in-process fake otherwise,
and it says which it used.

Zero model calls, zero billable anything, zero network. The consents
are the real consent screens; the auto-typed answers print with
"[simulated]" appended. The critical gate fires once, for a missing
weight. At the end the run drops into the REAL review loop of
review.py, where the person actually types a, s, k, u and p.

Nothing writes outside the scratch folder; rerunning resets it.

Two scripted shortcuts, both declared: the variable agents are faked
at the answer level (a scripted answer goes through the real
build_card, the real engine numbers and the real revisions), and the
section checker's flag is a scripted stamp through the real card
machinery instead of a model audit session.
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import getpass  # noqa: E402
import hashlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
from copy import deepcopy  # noqa: E402
from datetime import datetime, timezone  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any, Callable  # noqa: E402

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, HERE / "tests", CODES / "readiness",
                CODES / "varprofile", CODES / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card as card_mod  # noqa: E402
import engine  # noqa: E402
import execution_context  # noqa: E402
import fidelity  # noqa: E402
import question_index  # noqa: E402
import revisions  # noqa: E402
import section_agent  # noqa: E402


def _import_by_path(name: str, path: Path):
    """Import one module under a unique name. The plain name
    "review" belongs to Codes/docreview in a shared test process, so
    the harmonization review loop loads by its file path."""
    import importlib.util  # noqa: PLC0415

    module = sys.modules.get(name)
    if module is None:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return module


review = _import_by_path("harmonization_review", HERE / "review.py")

SURVEY_ID = "SIM_2026_LFS"
DEFAULT_SCRATCH = Path(tempfile.gettempdir()) / "gld-harmonization-simulation"
GLD_SCHEMA_SOURCE = HERE.parents[1] / "Environment Prepping" / "GLD Schema"

# The demography pages come from DEM, the labor pages from LAB, and
# the weight page from SUR, all copied into the scratch schema.
SCHEMA_PAGES = {
    "demography": (("DEM", "VAR-age.md"), ("DEM", "VAR-marital.md")),
    "labor": (("LAB", "VAR-empstat.md"), ("LAB", "VAR-lstatus.md"),
              ("LAB", "VAR-wage_no_compen.md"), ("SUR", "VAR-weight.md")),
}

# The demo survey has TWO questionnaires, the common case: a
# Demographic form with the roster and the work screen, and a Main
# form with the labor detail. Each encodes into its own index.
DEMOGRAPHIC_DOC = f"{SURVEY_ID}_Q-Demographic.pdf"
MAIN_DOC = f"{SURVEY_ID}_Q-Main.pdf"
DEMOGRAPHIC_SLUG = question_index.slugify(DEMOGRAPHIC_DOC)
MAIN_SLUG = question_index.slugify(MAIN_DOC)
DEMOGRAPHIC_LINES = [
    "BLOCK 4. DEMOGRAPHY",
    "Ask all household members.",
    "5. Age in completed years? ____",
    "6. Current marital status?",
    "   1. Never married   2. Currently married   9. Not recorded",
    "7. Did you work last week?   1. Yes   2. No",
]
MAIN_LINES = [
    "BLOCK 5. LABOR",
    "Ask persons aged 15 and over.",
    "2. Were you available to start work?   1. Yes   2. No",
    "3. Status in employment?",
    "   1. Employee  2. Employer  3. Own-account  4. Unpaid family",
    "4. Weekly wage bracket?   1. 20-100   2. 100-200   3. 200 and over",
]

# The invented demo rows. pid 3 is 12 years old and reports an
# employment status, which the scripted checker flags.
RAW_COLUMNS = {
    "pid": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14],
    "age_raw": [34, 41, 12, 67, 29, 8, 55, 23, 46, 31, 19, 72, 38, None],
    "marital_raw": [2, 2, 1, 2, 1, 1, 2, 1, 2, 2, 1, 9, 2, 1],
    "work1": [1, 1, 1, 2, 1, 2, 1, 1, 1, 2, 2, 2, 1, 2],
    "avail1": [2, 2, 2, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2],
    "empstat_raw": [1, 2, 1, None, 3, None, 1, 6, 1, None, None, None, 4,
                    None],
    "wage_band": [1, 2, 1, None, 2, None, 3, 1, 2, None, None, None, 1,
                  None],
    "sel_code": [4, 4, 4, 2, 4, 4, 1, 4, 4, 4, 2, 4, 4, 4],
}
RAW_LABELS = {
    "pid": "Person ID",
    "age_raw": "Age in completed years",
    "marital_raw": "Current marital status",
    "work1": "Worked last week",
    "avail1": "Available for work",
    "empstat_raw": "Status in employment",
    "wage_band": "Weekly wage bracket",
    "sel_code": "Selection form code",
}

AGE_BLOCK = ("gen age = age_raw\n"
             "replace age = 98 if age > 98 & age != .")
MARITAL_BLOCK = ("gen marital = .\n"
                 "replace marital = 1 if marital_raw == 1\n"
                 "replace marital = 2 if marital_raw == 2")
LSTATUS_BLOCK = ("gen lstatus = .\n"
                 "replace lstatus = 1 if work1 == 1\n"
                 "replace lstatus = 2 if work1 == 2 & avail1 == 1\n"
                 "replace lstatus = 3 if work1 == 2 & avail1 == 2")
EMPSTAT_BLOCK = ("gen empstat = empstat_raw\n"
                 "replace empstat = . if empstat_raw == 6")
WAGE_BLOCK = ("gen wage_no_compen = 60 if wage_band == 1\n"
              "replace wage_no_compen = 150 if wage_band == 2\n"
              "replace wage_no_compen = 300 if wage_band == 3\n"
              "replace wage_no_compen = . if lstatus != 1")


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# the scripted keyboards
# ---------------------------------------------------------------------------


class SimulatedAsk:
    """The auto-typed answers of the pre-review steps.

    The prompt prints as the real code wrote it; the answer prints
    with "[simulated]" appended, so the person sees the real consent
    and what the script typed into it.
    """

    def __init__(self, script: list[tuple[str, str]], say: Callable) -> None:
        self.script = list(script)
        self._say = say

    def __call__(self, prompt: str) -> str:
        for mark, answer in self.script:
            if mark in prompt:
                self._say(f"{prompt}{answer}   [simulated]")
                return answer
        self._say(f"{prompt}   [simulated: no scripted answer]")
        return ""


class ScriptedCandidateRunner:
    """A scripted model for the candidate session.

    ``run_candidate_agent`` hands the session's ``finished`` bound
    method to ``configure_limits``, which is how this fake reaches
    the session and submits the scripted answer through the real
    dispatch and the real validator.
    """

    def __init__(self, answer: dict) -> None:
        self._answer = answer
        self._session = None
        self._requests = 0

    def configure_limits(self, should_stop=None, **_ignored) -> None:
        self._session = should_stop.__self__

    def run_turn(self, _text: str) -> None:
        self._requests += 1
        result = self._session.dispatch(
            "submit_candidate_batch", {"answer": deepcopy(self._answer)})
        if "accepted" not in str(result):
            raise ValueError(f"the scripted candidate answer was refused: "
                             f"{result}")

    def request_count(self) -> int:
        return self._requests

    def usage(self) -> dict:
        return {"note": "scripted fake, zero tokens"}


# ---------------------------------------------------------------------------
# the demo survey on disk
# ---------------------------------------------------------------------------


def build_questionnaire(path: Path, lines: list[str]) -> Path:
    """One one-page invented questionnaire, with a real text layer,
    built with the test fixtures' pypdf page builder."""
    import qindex_fixtures  # noqa: PLC0415
    from pypdf import PdfWriter  # noqa: PLC0415

    writer = PdfWriter()
    qindex_fixtures._add_text_page(writer, lines)
    buffer = io.BytesIO()
    writer.write(buffer)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(buffer.getvalue())
    return path


def _entry(qid, block, number, page, text, options, universe=None):
    return {"id": qid, "block": block, "number": number, "page": page,
            "text": text, "options": options, "universe": universe,
            "goto": None, "source": "page_model", "sure": True,
            "continues_from": None}


def demographic_index_entries() -> list[dict]:
    return [
        _entry("B4_q5", "4", "5", 1, "Age in completed years?", [],
               "all household members"),
        _entry("B4_q6", "4", "6", 1, "Current marital status?",
               [{"code": "1", "label": "Never married"},
                {"code": "2", "label": "Currently married"},
                {"code": "9", "label": "Not recorded"}]),
        _entry("B4_q7", "4", "7", 1, "Did you work last week?",
               [{"code": "1", "label": "Yes"},
                {"code": "2", "label": "No"}]),
    ]


def main_index_entries() -> list[dict]:
    return [
        _entry("B5_q2", "5", "2", 1, "Were you available to start work?",
               [{"code": "1", "label": "Yes"}, {"code": "2", "label": "No"}],
               "persons aged 15 and over"),
        _entry("B5_q3", "5", "3", 1, "Status in employment?",
               [{"code": "1", "label": "Employee"},
                {"code": "2", "label": "Employer"},
                {"code": "3", "label": "Own-account"},
                {"code": "4", "label": "Unpaid family"}]),
        _entry("B5_q4", "5", "4", 1, "Weekly wage bracket?",
               [{"code": "1", "label": "20-100"},
                {"code": "2", "label": "100-200"},
                {"code": "3", "label": "200 and over"}]),
    ]


def build_survey(scratch: Path) -> tuple[Path, Path]:
    """The demo survey and the scratch GLD schema, on disk."""
    import pandas as pd  # noqa: PLC0415

    import execution_fixtures  # noqa: PLC0415

    import sim_fixtures  # noqa: PLC0415

    survey = scratch / SURVEY_ID
    frame = pd.DataFrame(RAW_COLUMNS)
    # The dataset writers live in the test fixtures; the stata-only
    # rule keeps them out of the pipeline modules.
    sim_fixtures.write_persons(survey / "Data" / "Stata" / "persons.dta",
                               frame, RAW_LABELS)
    execution_fixtures.bind_assembly(survey, frame, "persons.dta", ["pid"])
    work = survey / "Work" / "harmonization"
    work.mkdir(parents=True, exist_ok=True)
    (work / "survey_context.json").write_text(json.dumps(
        {"survey": SURVEY_ID, "datasets": {"D1": "persons.dta"}},
        indent=2), encoding="utf-8")
    build_questionnaire(survey / DEMOGRAPHIC_DOC, DEMOGRAPHIC_LINES)
    build_questionnaire(survey / MAIN_DOC, MAIN_LINES)

    schema = scratch / "gld-schema"
    for section, pages in SCHEMA_PAGES.items():
        folder = schema / section
        folder.mkdir(parents=True)
        for source_folder, name in pages:
            shutil.copyfile(GLD_SCHEMA_SOURCE / source_folder / name,
                            folder / name)
    return survey, schema


def assembled_frame(survey: Path):
    import pyreadstat  # noqa: PLC0415

    paths = execution_context.default_paths(survey)
    frame, _meta = pyreadstat.read_dta(str(paths["assembled"]))
    return frame


# ---------------------------------------------------------------------------
# the scripted model answers
# ---------------------------------------------------------------------------


def candidate_answer() -> dict:
    """The labor candidates, with the weight missing so the critical
    gate fires once."""

    def source(variable, question, question_quote, why):
        return {"dataset": "D1", "variable": variable, "question": question,
                "variable_quote": RAW_LABELS[variable],
                "question_quote": question_quote, "why": why}

    return {
        "schema_version": 1,
        "survey": SURVEY_ID,
        "section": "labor",
        "entries": {
            "empstat": {
                "provided": source(
                    "empstat_raw", "B5_q3", "Status in employment?",
                    "The label and the question name the employment "
                    "status directly."),
                "components": [], "not_found": False,
                "reason": "One question captures the status in "
                          "employment.",
                "rejected": [], "sure": True, "flags": [],
            },
            "lstatus": {
                "provided": None,
                "components": [
                    source("work1", "B4_q7", "Did you work last week?",
                           "The screening question on the demographic "
                           "form."),
                    source("avail1", "B5_q2",
                           "Were you available to start work?",
                           "Availability separates unemployment from "
                           "out of the labor force."),
                ],
                "not_found": False,
                "reason": "Work and availability jointly construct the "
                          "labor status.",
                "rejected": [], "sure": True, "flags": [],
            },
            "wage_no_compen": {
                "provided": source(
                    "wage_band", "B5_q4", "Weekly wage bracket?",
                    "The wage is captured only as a bracket."),
                "components": [], "not_found": False,
                "reason": "The bracket is the only wage capture.",
                "rejected": [], "sure": True,
                "flags": ["the wage needs a bracket-midpoint imputation"],
            },
            "weight": {
                "provided": None, "components": [], "not_found": True,
                "reason": "No column in the inventory is a survey "
                          "weight.",
                "rejected": [
                    {"dataset": "D1", "variable": "sel_code",
                     "question": None,
                     "why": "The label names a selection form code, "
                            "not a weight."}],
                "sure": True, "flags": ["weight is absent"],
            },
        },
        "question_leftovers": [],
    }


def agent_answers() -> list[dict]:
    """The scripted variable-agent answers, one per card. The numbers
    are computed by the real engine, never scripted."""
    return [
        {"section": "demography", "variable": "age",
         "definition": "Individual age  (GLD: integer, years)",
         "case": "A", "transforms": [],
         "block": AGE_BLOCK, "universe": "all household members",
         "depends_on": [], "response_map": [], "missing_tokens": [],
         "sources": [{"variable": "age_raw", "dataset": "D1",
                      "question": {"id": "B4_q5", "page": 1,
                                   "text": "Age in completed years?",
                                   "document": DEMOGRAPHIC_SLUG},
                      "note": ""}],
         "evidence": "the label and the question agree",
         "case_evidence": {}},
        {"section": "demography", "variable": "marital",
         "definition": "Marital status  (GLD: 5 categories)",
         "case": "A", "transforms": [],
         "block": MARITAL_BLOCK, "universe": "all household members",
         "depends_on": [], "missing_tokens": ["9"],
         "response_map": [
             {"raw": "1", "raw_label": "never married", "gld": 1,
              "gld_label": "Never married"},
             {"raw": "2", "raw_label": "currently married", "gld": 2,
              "gld_label": "Married"},
             {"raw": "9", "raw_label": "not recorded", "gld": ".",
              "gld_label": "(missing)"}],
         "sources": [{"variable": "marital_raw", "dataset": "D1",
                      "question": {"id": "B4_q6", "page": 1,
                                   "text": "Current marital status?",
                                   "document": DEMOGRAPHIC_SLUG},
                      "note": ""}],
         "evidence": "the label and the question agree",
         "case_evidence": {}},
        {"section": "labor", "variable": "empstat",
         "definition": "Status in employment  (GLD: 5 categories)",
         "case": "A", "transforms": [],
         "block": EMPSTAT_BLOCK, "universe": "employed persons",
         "depends_on": [], "missing_tokens": [],
         "response_map": [
             {"raw": "1", "raw_label": "employee", "gld": 1,
              "gld_label": "Paid employee"},
             {"raw": "2", "raw_label": "employer", "gld": 3,
              "gld_label": "Employer"},
             {"raw": "3", "raw_label": "own-account", "gld": 4,
              "gld_label": "Self-employed"},
             {"raw": "4", "raw_label": "unpaid family", "gld": 2,
              "gld_label": "Non-paid employee"}],
         "sources": [{"variable": "empstat_raw", "dataset": "D1",
                      "question": {"id": "B5_q3", "page": 1,
                                   "text": "Status in employment?",
                                   "document": MAIN_SLUG},
                      "note": ""}],
         "evidence": "the label names the status in employment",
         "case_evidence": {}},
        {"section": "labor", "variable": "lstatus",
         "definition": "Labor status  (GLD: 3 categories)",
         "case": "C", "transforms": [],
         "block": LSTATUS_BLOCK, "universe": "persons aged 15 and over",
         "depends_on": [], "missing_tokens": [],
         "response_map": [],
         "sources": [
             {"variable": "work1", "dataset": "D1",
              "question": {"id": "B4_q7", "page": 1,
                           "text": "Did you work last week?",
                           "document": DEMOGRAPHIC_SLUG},
              "note": ""},
             {"variable": "avail1", "dataset": "D1",
              "question": {"id": "B5_q2", "page": 1,
                           "text": "Were you available to start work?",
                           "document": MAIN_SLUG},
              "note": ""}],
         "evidence": "the components construct the ICLS priority order",
         "case_evidence": {"construction": {
             "order": ["employment first", "then unemployment",
                       "then OLF"],
             "rule": "ICLS-13 priority order",
             "components_missing_handling": "a person with every "
             "component missing stays missing"}}},
        {"section": "labor", "variable": "wage_no_compen",
         "definition": "Wage, main job  (GLD: continuous, local currency)",
         "case": "A",
         "transforms": [{"type": "imputation", "component": None,
                         "detail": {
                             "assumption": "bracket midpoint",
                             "sensitivity": {"statistic": "mean",
                                             "lower": 104, "midpoint": 124,
                                             "upper": 144},
                             "top_bracket": {"rule": "1.5 x its lower "
                                             "bound", "share": "12.5%"},
                             "note": "NSO bands only; the exact wage was "
                                     "never captured"}}],
         "block": WAGE_BLOCK, "universe": "employed wage workers",
         "depends_on": ["lstatus"], "missing_tokens": [],
         "response_map": [],
         "map_note": "3 brackets -> midpoints  [full table in the card "
                     "file]",
         "sources": [{"variable": "wage_band", "dataset": "D1",
                      "question": {"id": "B5_q4", "page": 1,
                                   "text": "Weekly wage bracket?",
                                   "document": MAIN_SLUG},
                      "note": ""}],
         "evidence": "the label names the weekly wage bracket",
         "case_evidence": {}},
    ]


BLOCKS_BY_VARIABLE = {"age": AGE_BLOCK, "marital": MARITAL_BLOCK,
                      "empstat": EMPSTAT_BLOCK, "lstatus": LSTATUS_BLOCK,
                      "wage_no_compen": WAGE_BLOCK}


def real_engine_numbers(frame, answer: dict, block: str | None = None
                        ) -> dict:
    """The card's numbers member, computed by the real engine."""
    held = block if block is not None else answer["block"]
    upstream = "\n".join(BLOCKS_BY_VARIABLE[name]
                         for name in answer.get("depends_on") or [])
    ran = engine.execute(frame, (upstream + "\n" + held).strip())
    shaped = {"variable": answer["variable"],
              "mapping": {"sources": answer["sources"]},
              "logic": {"response_map": answer.get("response_map") or []},
              "transforms": answer.get("transforms") or []}
    return engine.card_numbers(shaped, ran["frame"], labels=ran["labels"],
                               source_frame=frame)


def build_cards(survey: Path, frame, say: Callable) -> list[dict]:
    """The scripted agent answers through the real card machinery."""
    context = execution_context.load(survey)
    cards_dir = execution_context.default_paths(survey)["cards_dir"]
    import execution_fixtures  # noqa: PLC0415

    cards = []
    for answer in agent_answers():
        numbers = real_engine_numbers(frame, answer)
        logic = {"universe": answer["universe"],
                 "stata_block": answer["block"],
                 "response_map": answer.get("response_map") or [],
                 "missing_tokens": answer.get("missing_tokens") or [],
                 "depends_on": answer.get("depends_on") or [],
                 "feeds": []}
        if answer.get("map_note"):
            logic["map_note"] = answer["map_note"]
        card = card_mod.build_card(
            survey=SURVEY_ID, section=answer["section"],
            variable=answer["variable"], definition=answer["definition"],
            case=answer["case"], transforms=answer["transforms"],
            mapping={"sources": answer["sources"],
                     "evidence": answer["evidence"],
                     "alternatives_rejected": []},
            case_evidence=answer["case_evidence"], logic=logic,
            numbers=numbers)
        execution_fixtures.bind_card(card, context)
        attempt = revisions.begin(cards_dir, card["variable"],
                                  deepcopy(context.receipt))
        revisions.succeed(cards_dir, attempt, card)
        engine_n = card["numbers"]["engine"]
        say(f"  agent {card['variable']}: case {card['case']}, "
            f"n {engine_n.get('n')}, missing {engine_n.get('missing')} "
            "(scripted answer, real engine)")
        cards.append(card)
    return cards


def stamp_checker(cards_dir: Path, say: Callable) -> None:
    """The scripted section checker: one flag on empstat, ok
    everywhere else, stamped through the real card machinery."""
    for card in revisions.load_current(cards_dir):
        if card["variable"] == "empstat":
            card["checker"] = {"verdict": "flag", "flags": [
                {"kind": "universe",
                 "text": "1 person aged under 15 reports an employment "
                         "status",
                 "suggestion": "exclude persons under 15, as the "
                               "questionnaire routes them out"}]}
        else:
            card["checker"] = {"verdict": "ok", "flags": []}
        revisions.save_current(card, cards_dir)
    say("  section checker (scripted): FLAG (universe) on empstat; "
        "the other cards are ok")


# ---------------------------------------------------------------------------
# fidelity: real Stata when present, the in-process fake otherwise
# ---------------------------------------------------------------------------


def fake_fidelity(section: str, survey: Path, cards_dir: Path,
                  assembled_path: Path, frame, confirm: Callable,
                  say: Callable) -> None:
    """The in-process Stata fake: the real do-file text and the real
    panel, then a re-execution of every block with the real engine in
    place of Stata, compared number for number with fidelity.compare
    and stamped through the real card machinery."""
    import stata_exec  # noqa: PLC0415

    cards = [card for card in revisions.load_current(cards_dir)
             if card["section"] == section]
    cards = fidelity.ordered(cards)
    text = fidelity.fidelity_do_text(cards, assembled_path, [])
    sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
    do_path = stata_exec.scratch_folder(survey) / "fidelity.do"
    lines = fidelity.panel_lines(survey.name, section, do_path, sha256,
                                 [], cards)
    if not confirm(lines):
        say("not confirmed. Nothing ran and nothing was written.")
        return
    answers = {a["variable"]: a for a in agent_answers()}
    for card in cards:
        answer = answers[card["variable"]]
        recomputed = real_engine_numbers(
            frame, answer, block=card["logic"]["stata_block"])["engine"]
        stata_numbers = {m["statistic"]: m["engine"]
                         for m in fidelity.measurements(recomputed)}
        found = fidelity.compare(card["numbers"]["engine"], stata_numbers)
        card["numbers"]["stata_agrees"] = found["agrees"]
        if found["diffs"]:
            card["numbers"]["stata_diffs"] = found["diffs"]
        fidelity.save_card(card, cards_dir)
    agree = sum(1 for card in cards
                if card["numbers"]["stata_agrees"])
    say(f"{section}: {len(cards)} variable(s), {agree} agree "
        "(in-process fake, not Stata)")


def run_fidelity_step(section: str, survey: Path, cards_dir: Path,
                      frame, ask: Callable, say: Callable) -> str:
    import stata_exec  # noqa: PLC0415

    assembled_path = execution_context.default_paths(survey)["assembled"]
    exe = stata_exec.find_stata_exe()

    def confirm(lines: list[str]) -> bool:
        for line in lines:
            say("   " + line)
        answer = ask("  Type yes to run the fidelity check: ")
        return str(answer).strip().casefold() in {"yes", "y"}

    if exe:
        say(f"fidelity: real Stata ({exe})")
        cards = [card for card in revisions.load_current(cards_dir)
                 if card["section"] == section]
        result = fidelity.run_fidelity(
            cards, survey, section=section,
            assembled_path=assembled_path, cards_dir=cards_dir,
            stata_exe=exe, confirm=confirm, say=say)
        if result.get("refusal"):
            say(f"the Stata run was refused: {result['refusal']}")
            say("falling back to the in-process fake for this section.")
            fake_fidelity(section, survey, cards_dir, assembled_path,
                          frame, lambda _lines: True, say)
            return "fake"
        return "stata"
    say("fidelity: the in-process fake (Stata is not installed here)")
    fake_fidelity(section, survey, cards_dir, assembled_path, frame,
                  confirm, say)
    return "fake"


# ---------------------------------------------------------------------------
# the spawned variable agent (the review loop's seam)
# ---------------------------------------------------------------------------


def scripted_spawn(frame) -> Callable:
    """The scripted variable agent behind the review loop's seam. It
    applies the reviewer's note as one added logic line, recomputes
    the numbers with the real engine, and clears the flag."""

    def seam(card: dict, note: str) -> dict:
        fresh = deepcopy(card)
        variable = fresh["variable"]
        line = f"replace {variable} = . if age_raw < 15"
        block = fresh["logic"]["stata_block"]
        if line not in block:
            block = block + "\n" + line
        fresh["logic"]["stata_block"] = block
        answers = {a["variable"]: a for a in agent_answers()}
        fresh["numbers"] = real_engine_numbers(frame, answers[variable],
                                               block=block)
        fresh["checker"] = {"verdict": "ok", "flags": []}
        return fresh

    return seam


# ---------------------------------------------------------------------------
# the whole run
# ---------------------------------------------------------------------------


def run(scratch: Path | str | None = None, *,
        review_ask: Callable | None = None,
        review_opener: Callable | None = None,
        stream: Any = None) -> dict[str, Any]:
    stream = stream if stream is not None else sys.stdout

    def say(text: str = "") -> None:
        print(card_mod.colorize(text, stream), file=stream)

    scratch = Path(scratch) if scratch is not None else DEFAULT_SCRATCH
    if scratch.exists():
        shutil.rmtree(scratch)
    scratch.mkdir(parents=True)

    import stata_exec  # noqa: PLC0415

    stata = stata_exec.find_stata_exe()
    fidelity_word = "real Stata" if stata else "in-process Stata fake"
    say("=" * 68)
    say(f"SIMULATED: scripted model, real engine, {fidelity_word}; "
        "no call leaves this machine.")
    say(f"scratch: {scratch} (rerunning resets it)")
    say("=" * 68)

    # The billable boxes of the mock (2026-09-25) all ask "Type yes to
    # run it (Enter skips):", and the check of weight and lstatus asks
    # "Type d to draft an email to the NSO, or w to waive:".
    ask = SimulatedAsk([
        ("Type yes to run it", "yes"),
        ("Type yes to run the fidelity check", "yes"),
        ("truly missing", "yes"),
        ("your name for the gate record", "the simulation script"),
        ("or w to waive", "w"),
        ("the waiver reason",
         "simulated run: the invented demo survey ships no weight"),
    ], say)

    say("")
    say("[1] the demo survey (invented rows, written to scratch)")
    survey, schema = build_survey(scratch)
    frame = assembled_frame(survey)
    say(f"  survey: {survey.name}, {len(frame)} rows, "
        f"{len(frame.columns)} columns; questionnaires: 2 documents, "
        "one page each")

    say("")
    say("[2] the question indexes, one per document (real step, "
        "scripted encoder)")
    import qindex_fakes  # noqa: PLC0415

    for document, entries in ((DEMOGRAPHIC_DOC, demographic_index_entries()),
                              (MAIN_DOC, main_index_entries())):
        adapter = qindex_fakes.FakeAdapter([qindex_fakes.FakeResult(
            {"language": "English", "entries": entries})])
        result = question_index.run_step(
            survey, document=survey / document,
            encode_flag=None, adapter=adapter, ask=ask)
        say("  " + str(result.get("summary") or result.get("sentence")))
        if result.get("status") not in {"encoded", "already_encoded"}:
            raise RuntimeError(f"the encode step did not finish: {result}")

    say("")
    say("[3] section candidates for labor (real step, scripted model)")
    result = section_agent.run_candidates_step(
        survey, "labor", gld_schema=schema, run_flag=None,
        runner=ScriptedCandidateRunner(candidate_answer()), ask=ask)
    if result.get("status") != "succeeded":
        raise RuntimeError(f"the candidate step did not finish: {result}")
    say("  " + str(result.get("sentence")))

    say("")
    say("[4] the critical variables gate (real gate, one missing weight)")
    result = section_agent.run_critical_step(
        survey, gld_schema=schema, ask=ask, say=say)
    if result.get("status") != "succeeded":
        raise RuntimeError(f"the gate did not resolve: {result}")
    say("  the gate is resolved by waiver; the run continues unweighted.")

    say("")
    say("[5] the variable agents (scripted answers, real engine, real "
        "cards)")
    cards_dir = execution_context.default_paths(survey)["cards_dir"]
    build_cards(survey, frame, say)
    stamp_checker(cards_dir, say)

    say("")
    say("[6] the fidelity run, per section")
    used = None
    for section in ("demography", "labor"):
        used = run_fidelity_step(section, survey, cards_dir, frame, ask,
                                 say)

    say("")
    say("[7] the review loop (the real loop; you type a, s, k, u, p)")
    loop = review.ReviewLoop(
        survey, cards_dir=cards_dir, ask=review_ask, stream=stream,
        plain=not review.theme.active(stream),
        spawn=scripted_spawn(frame), opener=review_opener,
        actor=getpass.getuser() + " (simulated run)")
    summary = loop.run()
    say("")
    say(f"the simulation is complete: {summary['approved']} approved, "
        f"{summary['skipped']} skipped. Everything above lives under "
        f"{scratch}.")
    return {"scratch": scratch, "survey": survey, "fidelity": used,
            "review": summary}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scratch", nargs="?", type=Path, default=None,
                        help="the scratch folder (default: "
                             f"{DEFAULT_SCRATCH}); rerunning resets it")
    args = parser.parse_args()
    run(args.scratch)


if __name__ == "__main__":
    main()
