#!/usr/bin/env python3
"""The free end-to-end simulation of the agentic prep.

The test runs the FULL prep command on the mini fixture with both new
flags on, in the integrated order: the sweep (run_sweep), the
three-phase session (run_session: relevance, assembly, pinning), the
emission, the finalize, the workbook write. A fake adapter answers
the sweep and a scripted session plays the three phases, so the run
is free: the fakes count every invocation, the real adapter builder
and the real runner builder are replaced, and a socket guard raises
on any in-process connect attempt while the run is live. With no
set-aside ruling the emission run is the real dataset_relationships.py
child process; with one, prep calls the module in process, because
only analyze() takes the excluded mapping. Both are local and
deterministic, and the in-process emission runs under the socket
guard itself.

The main class plays the WEIGHT CASE: the sweep accepts wage in
persons_visit2.dta, the scripted session sets that file aside, and
phase 3 pins the concept to the duplicate column in the kept
persons_visit1.dta. The assertions prove zero billable calls left the
machine, every contract file exists afterwards, the final
variable_applicability.json carries the pin (with the sweep evidence
kept), no pin references a column outside the assembled file, the
set-aside file is out of the emitted do-files and stands in the
report with the agent's reason, the reopened list is empty, the
summary board carries the sweep, session and emission rows, and no
sentinel from the data cells reached a packet or a tool reply. The
scripted set_aside ruling is invented for the simulation; the real
fixture's visit 2 is a legitimate append twin.

A second class runs the keep-everything script and proves the
--write-assembly amendment in both directions: with the flag the
amended do-file saves the assembled survey into the assembly folder
with the expected merged row count, and without the flag no assembled
file exists and the save stays commented.

A third class plays the REOPENED PATH: the same weight-case sweep,
the same set_aside ruling, but phase 3 marks wage_no_compen
unresolved instead of pinning it. The finalize then reopens the
concept, keeps the sweep evidence, and puts its own review row on
the board, so all four integrated rows (sweep, session, emission,
finalize) appear at once. The main class proves the empty side of
the reopened assertion; this class proves the non-empty side.

One assertion is PERMANENT, the weight regression: no pin in the
final variable_applicability.json may reference a column outside the
assembled file. Every class checks it against the columns the
emitted do-file really assembles.

The pipeline itself never writes the assembled .dta: the guarded
verification runner admits only tempfile saves, and the amendment
lands after it. The amended do-file is for a person to run. This test
plays that person with a small interpreter that executes the emitted
Stata commands in pandas, so the proof stays free and local.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[0]))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "varprofile"))

import pandas as pd  # noqa: E402
import pyreadstat  # noqa: E402

import prep_fixtures  # noqa: E402
import readiness_chat  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import runlog  # noqa: E402
import variable_applicability as va  # noqa: E402

SENTINELS = (prep_fixtures.SENTINEL_TEXT, str(prep_fixtures.SENTINEL_NUMBER))

_HOME = None


def setUpModule() -> None:
    """Redirect the two home-writing paths, as the folder doctrine asks.

    pytest's conftest already does this for the whole folder; the
    explicit redirect keeps a direct unittest run out of the real home.
    """
    global _HOME
    _HOME = tempfile.TemporaryDirectory()
    os.environ.setdefault("GLD_USAGE_LEDGER",
                          str(Path(_HOME.name) / "ledger.json"))
    os.environ.setdefault("GLD_READINESS_CONFIG",
                          str(Path(_HOME.name) / "config.json"))


def tearDownModule() -> None:
    if _HOME is not None:
        _HOME.cleanup()


# ---------------------------------------------------------------------------
# the fakes: they count every invocation
# ---------------------------------------------------------------------------


class FakeOutcome:
    def __init__(self, obj):
        self.obj = obj
        self.valid = True
        self.errors = ()


class FakeAdapter:
    """The stage 1 model stand-in. It answers from a script keyed by
    dataset name and counts every classify call, so the test can prove
    how many calls the pass made and that all of them landed here."""

    def __init__(self, answers):
        self.answers = dict(answers)
        self.calls = 0
        self.packets = []
        self.config = SimpleNamespace(model=SimpleNamespace(id="fake-model"))

    def classify(self, packet):
        self.calls += 1
        self.packets.append(packet)
        dataset = str(packet.get("current_file_name", "")).split(":")[1]
        return FakeOutcome({"acceptances": self.answers[dataset]})

    def attribution(self):
        return {"provider": "fake"}


class ScriptedRunner:
    """The stage 2 session stand-in. Each turn is a callable that gets
    the real dispatch and returns the reply text. It counts every
    run_turn call and keeps every text and tool reply for the sentinel
    check, because those strings are what a live session would send."""

    def __init__(self, dispatch, turns):
        self._dispatch = dispatch
        self.turns = list(turns)
        self.texts = []
        self.replies = []
        self.model = "scripted"
        self._requests = 0

    def dispatch(self, name, args):
        reply = self._dispatch(name, args)
        self.replies.append(reply)
        return reply

    def run_turn(self, text):
        self.texts.append(text)
        self._requests += 1
        if not self.turns:
            return "the script is finished"
        return self.turns.pop(0)(self.dispatch, text)

    def request_count(self):
        return self._requests

    def usage(self):
        return {"input_tokens": 0, "output_tokens": 0}


def _accept(concept, variable, certainty="sure", evidence="the label",
            companions=()):
    return {"concept": concept, "variable": variable,
            "certainty": certainty, "evidence": evidence,
            "companions": list(companions), "also_plausible": []}


# The sweep script for the WEIGHT CASE, against the fixture's
# six-concept schema: the first person file supplies age and lstatus,
# the SECOND person file supplies the wage pair, and the household
# file supplies hsize and an unsure urban. The scripted session later
# sets persons_visit2.dta aside, so the wage acceptance loses its
# dataset and phase 3 must pin the duplicate column in visit 1.
APPLICABILITY_ANSWERS = {
    "persons_visit1.dta": [
        _accept("age", "age", evidence="label Age in years"),
        _accept("lstatus", "empstat",
                evidence="codes Employed, Unemployed, Out of labor force"),
    ],
    "persons_visit2.dta": [
        _accept("wage_no_compen", "wage", companions=["wage_unit"],
                evidence="label Monthly wage plus the unit variable"),
    ],
    "household.dta": [
        _accept("hsize", "hh_size", evidence="label Household size"),
        _accept("urban", "region", certainty="unsure",
                evidence="codes 1=Urban 2=Rural against the 0/1 concept"),
    ],
}

# The keep-everything variant: the wage pair sits in visit 1, as in
# the real survey, and every file is kept. The write-assembly class
# uses it so the assembled file carries the append.
APPLICABILITY_ANSWERS_KEEP_ALL = {
    "persons_visit1.dta": [
        _accept("age", "age", evidence="label Age in years"),
        _accept("lstatus", "empstat",
                evidence="codes Employed, Unemployed, Out of labor force"),
        _accept("wage_no_compen", "wage", companions=["wage_unit"],
                evidence="label Monthly wage plus the unit variable"),
    ],
    "persons_visit2.dta": [],
    "household.dta": [
        _accept("hsize", "hh_size", evidence="label Household size"),
        _accept("urban", "region", certainty="unsure",
                evidence="codes 1=Urban 2=Rural against the 0/1 concept"),
    ],
}


# -- the weight-case session script: four turns, three phases ---------------

def _rule_aside_visit2(dispatch, text):
    dispatch("submit_relevance", {"files": [
        {"file": "household.dta", "ruling": "keep",
         "evidence": "carries hsize and the urban candidate"},
        {"file": "persons_visit1.dta", "ruling": "keep",
         "evidence": "carries the person-level GLD content"},
        {"file": "persons_visit2.dta", "ruling": "set_aside",
         "evidence": "ruled duplicate coverage for this simulation"},
    ]})
    return "ruled"


def _explore_merge(dispatch, text):
    dispatch("test_merge", {"left": "persons_visit1.dta",
                            "right": "household.dta",
                            "left_key": ["hhid"], "right_key": ["hhid"]})
    return "explored; I will submit next"


def _submit_merge_only(dispatch, text):
    dispatch("submit_assembly", {
        "hypotheses": [
            {"kind": "merge", "left": "persons_visit1.dta",
             "right": "household.dta", "left_key": ["hhid"],
             "right_key": ["hhid"], "expected": "m:1",
             "certainty": "sure", "evidence": "test_merge qualified"},
        ],
        "verdict_notes": ["household.dta is the roster"],
        "plan": "merge the roster into the person file",
        "notes": "visit 2 was set aside in phase 1"})
    return "submitted"


def _pins_weight(dispatch, text):
    dispatch("submit_pins", {"pins": [
        {"concept": "wage_no_compen", "dataset": "persons_visit1.dta",
         "column": "wage",
         "evidence": "the kept visit file carries the same wage column"},
        {"concept": "urban", "dataset": "household.dta",
         "column": "region",
         "evidence": "codes 1 Urban 2 Rural map onto the 0/1 concept"},
    ]})
    return "pinned"


WEIGHT_TURNS = (_rule_aside_visit2, _explore_merge, _submit_merge_only,
                _pins_weight)


# -- the keep-everything session script --------------------------------------

def _rule_keep_all(dispatch, text):
    dispatch("submit_relevance", {"files": [
        {"file": "household.dta", "ruling": "keep",
         "evidence": "carries hsize and the urban candidate"},
        {"file": "persons_visit1.dta", "ruling": "keep",
         "evidence": "carries the person-level GLD content"},
        {"file": "persons_visit2.dta", "ruling": "keep",
         "evidence": "the append twin holds different people"},
    ]})
    return "ruled"


def _explore_full(dispatch, text):
    dispatch("test_merge", {"left": "persons_visit1.dta",
                            "right": "household.dta",
                            "left_key": ["hhid"], "right_key": ["hhid"]})
    dispatch("append_check", {"left": "persons_visit1.dta",
                              "right": "persons_visit2.dta"})
    return "explored; I will submit next"


def _submit_full(dispatch, text):
    dispatch("submit_assembly", {
        "hypotheses": [
            {"kind": "merge", "left": "persons_visit1.dta",
             "right": "household.dta", "left_key": ["hhid"],
             "right_key": ["hhid"], "expected": "m:1",
             "certainty": "sure", "evidence": "test_merge qualified"},
            {"kind": "append", "left": "persons_visit1.dta",
             "right": "persons_visit2.dta", "left_key": [],
             "right_key": [], "expected": None, "certainty": "unsure",
             "evidence": "append_check passed the gate"},
        ],
        "verdict_notes": ["household.dta is the roster"],
        "plan": "merge the roster, then append visit 2",
        "notes": "the running row number rule did not apply"})
    return "submitted"


def _pins_urban(dispatch, text):
    dispatch("submit_pins", {"pins": [
        {"concept": "urban", "dataset": "household.dta",
         "column": "region",
         "evidence": "codes 1 Urban 2 Rural map onto the 0/1 concept"},
    ]})
    return "pinned"


KEEP_ALL_TURNS = (_rule_keep_all, _explore_full, _submit_full,
                  _pins_urban)


# -- the reopened-path session script ----------------------------------------
# The same first three turns as the weight case, but phase 3 marks
# wage_no_compen unresolved instead of pinning it. submit_pins
# requires an answer for every open concept, so the concept is
# declared unresolved, never silently omitted.

def _pins_leave_wage_unresolved(dispatch, text):
    dispatch("submit_pins", {"pins": [
        {"concept": "wage_no_compen", "unresolved": True,
         "reason": "no surviving file was checked for the wage column"},
        {"concept": "urban", "dataset": "household.dta",
         "column": "region",
         "evidence": "codes 1 Urban 2 Rural map onto the 0/1 concept"},
    ]})
    return "pinned"


REOPEN_TURNS = (_rule_aside_visit2, _explore_merge, _submit_merge_only,
                _pins_leave_wage_unresolved)


# ---------------------------------------------------------------------------
# one full prep run with the fakes in place
# ---------------------------------------------------------------------------

CONTRACT_FILES = (
    "variable_applicability.json", "variable_applicability.md",
    "applicability_triage.json",
    "assembly_agent.json", "assembly_agent.md",
    "assembly_agent_journal.json", "agent_hypotheses.json",
    "dataset_relationships.json", "dataset_relationships.md",
    "DatasetAssembly_PROPOSED.do", "DatasetAssembly_VERIFY.do",
    "applicability_answers.json",
)


def run_full_prep(root: Path, extra=(),
                  answers=APPLICABILITY_ANSWERS,
                  turns=WEIGHT_TURNS) -> SimpleNamespace:
    """Build the mini fixture and run prep.main with both flags on.

    The fake adapter and the scripted runner replace the two model
    seams. A socket guard raises on any in-process connect while the
    run is live, so a clean exit proves nothing left the machine from
    this process. The emission child process is local pandas only.
    """
    built = prep_fixtures.make_mini_survey(root)
    # The command resolves the survey path, and on a Mac the temp
    # folder is a /var symlink to /private/var. Resolving here keeps
    # every asserted path equal to the paths the emitted files carry.
    survey = built["survey"].resolve()
    metadata = survey / "Work" / "harmonization-readiness" / "metadata"
    metadata.mkdir(parents=True, exist_ok=True)
    runlog.RunLog(metadata, "data", survey.name, run_id="r1").record(
        "run", check="Data check", state="OK")
    runlog.RunLog(metadata, "doc", survey.name, run_id="r1").record(
        "run", check="Doc check", state="PROCEED")

    adapter = FakeAdapter(answers)
    holder: dict = {}

    def factory(provider, system_text, tools, dispatch):
        holder["provider"] = provider
        runner = ScriptedRunner(dispatch, list(turns))
        holder["runner"] = runner
        return runner

    def no_network(*args, **kwargs):
        raise AssertionError("a socket tried to connect during the "
                             "free simulation")

    buffer = io.StringIO()
    with mock.patch.dict(os.environ), \
            mock.patch.object(va, "build_adapter",
                              return_value=adapter) as adapter_builder, \
            mock.patch.object(va, "DEFAULT_SCHEMA_ROOT",
                              built["schema_root"]), \
            mock.patch.object(readiness_chat, "build_runner",
                              side_effect=factory) as runner_builder, \
            mock.patch.object(prep, "detect_model_backend",
                              return_value="anthropic"), \
            mock.patch.object(prep, "find_stata",
                              return_value=(None, "")), \
            mock.patch.object(socket.socket, "connect", no_network), \
            contextlib.redirect_stdout(buffer):
        os.environ.pop("GLD_RUN_TIMEOUT_SECONDS", None)
        code = prep.main([str(survey), "--no-chat", "--no-labels",
                          "--no-install", "--no-short-paths",
                          "--applicability-live", "--assemble-live",
                          *extra])
    return SimpleNamespace(
        code=code, screen=buffer.getvalue(), survey=survey,
        metadata=metadata, adapter=adapter,
        adapter_builder=adapter_builder, runner_builder=runner_builder,
        runner=holder.get("runner"), provider=holder.get("provider"),
        board=list(prep._PREP_BOARD),
        stata_dir=built["stata_dir"].resolve())


def _consents(metadata: Path) -> list[dict]:
    path = metadata / "data_log.jsonl"
    entries = [json.loads(line)
               for line in path.read_text(encoding="utf-8").splitlines()
               if line.strip()]
    return [e for e in entries if e.get("kind") == "consent"]


def _rows(board, step):
    return [row for row in board if row[1] == step]


# ---------------------------------------------------------------------------
# the do-file interpreter: the test plays the person who runs it
# ---------------------------------------------------------------------------


def run_emitted_do_file(text: str) -> tuple[list[Path], pd.DataFrame]:
    """Execute the emitted assembly do-file in pandas.

    It handles exactly the command forms the emission writes: cd, use,
    merge m:1, tempfile, save, gen, replace-if-missing, and append.
    Any other command fails the test by name, so a changed emission
    surfaces honestly instead of passing silently. Stata semantics that
    matter here are kept: assert(match) requires every row on both
    sides to match, a save never creates a folder, and a string
    variable absent from an appended file arrives as the empty string.
    Returns (saved, frame): the real (non-tempfile) paths that were
    saved, and the frame in memory when the script ends. The emitted
    script ends at its save marker, so that frame is the assembled
    survey even while the save stays a comment.
    """
    data_dir = Path(".")
    frame: pd.DataFrame | None = None
    registry: dict[str, pd.DataFrame] = {}
    saved: list[Path] = []

    def resolve(raw: str):
        macro = re.fullmatch(r"`(\w+)'", raw)
        if macro:
            return macro.group(1)
        path = Path(raw)
        return path if path.is_absolute() else data_dir / raw

    def load(raw: str) -> pd.DataFrame:
        target = resolve(raw)
        if isinstance(target, str):
            return registry[target].copy()
        loaded, _meta = pyreadstat.read_dta(str(target))
        return loaded

    for line in text.splitlines():
        line = line.strip()
        if (not line or line.startswith("*")
                or line.startswith("version ") or line == "clear all"):
            continue
        if match := re.fullmatch(r'cd "([^"]+)"', line):
            data_dir = Path(match.group(1))
            continue
        if match := re.fullmatch(r'use "([^"]+)"(?:, clear)?', line):
            frame = load(match.group(1))
            continue
        if match := re.fullmatch(r"tempfile (\w+)", line):
            registry.setdefault(match.group(1), pd.DataFrame())
            continue
        if match := re.fullmatch(r'save "([^"]+)"(, replace)?', line):
            target = resolve(match.group(1))
            if isinstance(target, str):
                registry[target] = frame.copy()
                continue
            if not target.parent.is_dir():
                raise AssertionError(
                    f"save into a folder that does not exist: {target}")
            out = frame.copy()
            for column in out.columns:
                if out[column].dtype == object:
                    out[column] = out[column].fillna("")
            pyreadstat.write_dta(out, str(target))
            saved.append(target)
            continue
        if match := re.fullmatch(
                r'merge m:1 (.+?) using "([^"]+)"(?:, (.+))?', line):
            keys = match.group(1).split()
            options = match.group(3) or ""
            merged = frame.merge(load(match.group(2)), on=keys,
                                 how="outer", validate="m:1",
                                 indicator=True)
            if "assert(match)" in options and not merged["_merge"].eq(
                    "both").all():
                raise AssertionError("assert(match) failed in: " + line)
            frame = merged.drop(columns=["_merge"])
            continue
        if match := re.fullmatch(r'append using "([^"]+)"', line):
            appended = load(match.group(1))
            frame = pd.concat([frame, appended], ignore_index=True)
            for column in frame.columns:
                if frame[column].dtype == object \
                        and column not in appended.columns:
                    frame[column] = frame[column].fillna("")
            continue
        if match := re.fullmatch(r'gen (\w+) = "([^"]*)"', line):
            frame[match.group(1)] = match.group(2)
            continue
        if match := re.fullmatch(
                r'replace (\w+) = "([^"]*)" if missing\(\1\)', line):
            column = match.group(1)
            empty = frame[column].isna() | frame[column].eq("")
            frame.loc[empty, column] = match.group(2)
            continue
        raise AssertionError(f"the interpreter does not know: {line}")
    if frame is None:
        raise AssertionError("the do-file loaded no data")
    return saved, frame


def assembled_columns(metadata: Path) -> set[str]:
    """The columns of the file the emitted PROPOSED do-file assembles.

    The interpreter plays the whole script. A commented save writes
    nothing, so this read is safe in every class.
    """
    do_text = (metadata / "DatasetAssembly_PROPOSED.do").read_text(
        encoding="utf-8")
    _saved, frame = run_emitted_do_file(do_text)
    return set(frame.columns)


def checked_pins_inside(case: unittest.TestCase, metadata: Path,
                        columns: set[str]) -> int:
    """The weight regression, PERMANENT: no pin may reference a column
    outside the assembled file.

    Reads the final variable_applicability.json. Every pinned
    acceptance must carry an assembled_column, and every
    assembled_column (a pin's or a pass-through's) must be a column of
    the assembled output. Returns how many entries were checked, so
    the caller can prove the check was not vacuous.
    """
    final = json.loads((metadata / "variable_applicability.json")
                       .read_text(encoding="utf-8"))
    checked = 0
    for concept in final["concepts"]:
        entry = concept.get("acceptance")
        if not isinstance(entry, dict):
            continue
        if entry.get("pinned"):
            case.assertIn("assembled_column", entry, concept["concept"])
        if "assembled_column" in entry:
            checked += 1
            case.assertIn(entry["assembled_column"], columns,
                          concept["concept"])
    return checked


# ---------------------------------------------------------------------------
# the simulation with both flags on and no write-assembly
# ---------------------------------------------------------------------------


class TestFreeEndToEndSim(unittest.TestCase):
    """One full weight-case run, shared by the class. Every test
    reads it."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.sim = run_full_prep(Path(cls._tmp.name))

    def test_the_run_finishes_clean_with_zero_billable_calls(self):
        run = self.sim
        self.assertEqual(0, run.code, run.screen)
        self.assertEqual([], [row for row in run.board
                              if row[0] == "FAIL"], run.screen)
        # The sweep built exactly one adapter, and every call landed
        # on the fake: one per dataset, none anywhere else.
        self.assertEqual(1, run.adapter_builder.call_count)
        self.assertEqual(3, run.adapter.calls)
        self.assertIn("3 dataset request(s) attempted; 0 saved answer(s) reused",
                      run.screen)
        # One scripted runner took every session request: the three
        # briefs plus one nudge in phase 2.
        self.assertEqual(1, run.runner_builder.call_count)
        self.assertEqual("anthropic", run.provider)
        self.assertEqual(4, run.runner.request_count())
        self.assertIn("4 model request(s) made", run.screen)
        blob = json.loads(
            (run.metadata / "assembly_agent.json").read_text("utf-8"))
        self.assertEqual("submitted", blob["status"])
        self.assertEqual(4, blob["requests"])
        # Both flags were the consent, and both landed in the runlog.
        self.assertEqual(["--applicability-live", "--assemble-live"],
                         [c.get("consent_source")
                          for c in _consents(run.metadata)])

    def test_every_contract_file_exists(self):
        for name in CONTRACT_FILES:
            self.assertTrue((self.sim.metadata / name).is_file(), name)

    def test_the_session_ran_three_phases_and_ruled_visit2_aside(self):
        blob = json.loads(
            (self.sim.metadata / "assembly_agent.json").read_text("utf-8"))
        self.assertEqual(["relevance", "assembly", "pinning"],
                         [p["name"] for p in blob["phases"]])
        self.assertEqual(["ruled", "submitted", "pinned"],
                         [p["outcome"] for p in blob["phases"]])
        self.assertEqual(["persons_visit2.dta"],
                         blob["relevance"]["set_aside"])
        self.assertEqual("submitted", blob["pins"]["status"])
        self.assertEqual(3, len(blob["pins"]["pass_through"]))
        self.assertEqual(["urban", "wage_no_compen"],
                         sorted(p["concept"]
                                for p in blob["pins"]["pinned"]))
        self.assertEqual([], blob["pins"]["unresolved"])

    def test_the_weight_pin_lands_in_the_final_applicability_file(self):
        """The weight case: the sweep accepted wage in the set-aside
        visit 2 file, and the final file carries the agent's pin into
        the surviving visit 1 file, with the sweep evidence kept."""
        final = json.loads(
            (self.sim.metadata / "variable_applicability.json")
            .read_text("utf-8"))
        by_name = {c["concept"]: c for c in final["concepts"]}
        wage = by_name["wage_no_compen"]
        self.assertEqual("closed", wage["status"])
        self.assertEqual("persons_visit1.dta",
                         wage["acceptance"]["dataset"])
        self.assertEqual("wage", wage["acceptance"]["variable"])
        self.assertTrue(wage["acceptance"]["pinned"])
        self.assertEqual("wage", wage["acceptance"]["assembled_column"])
        # The sweep's own acceptance stays visible with its evidence.
        self.assertEqual("persons_visit2.dta",
                         wage["sweep_acceptance"]["dataset"])
        urban = by_name["urban"]
        self.assertEqual("closed", urban["status"])
        self.assertTrue(urban["acceptance"]["pinned"])
        membership = final["membership"]
        self.assertEqual("pins", membership["mode"])
        self.assertEqual(["household.dta", "persons_visit1.dta"],
                         membership["datasets"])
        self.assertEqual(["persons_visit2.dta"],
                         membership["dropped_datasets"])
        self.assertEqual([], membership["reopened_out_of_assembly"])
        self.assertEqual([], membership["pins_dropped"])
        self.assertEqual(2, final["counts"]["pinned"])
        self.assertEqual(0, final["counts"]["reopened"])
        self.assertEqual(5, final["counts"]["closed"])

    def test_no_pin_references_a_column_outside_the_assembled_file(self):
        """The weight regression, PERMANENT. The final file is written
        once, after the emission, so every pin and every pass-through
        must name a column the emitted do-file really assembles."""
        columns = assembled_columns(self.sim.metadata)
        checked = checked_pins_inside(self, self.sim.metadata, columns)
        # All five concepts stand with an assembled column: three
        # pass-throughs and the two pins. Zero here would mean the
        # check ran against nothing.
        self.assertEqual(5, checked)

    def test_the_set_aside_file_is_out_of_the_emission(self):
        """The regression for the re-entry defect. The session set
        persons_visit2.dta aside, but the emission scanned every .dta
        in the folder, so the free shape search appended the file
        anyway. The rule: a set_aside file takes no part in merge
        sets, appends, or the do-files, and the report says the agent
        set it aside, so nothing vanishes silently."""
        metadata = self.sim.metadata
        # Neither emitted do-file references the set-aside file.
        for name in (prep.PROPOSED_DO_NAME, prep.VERIFY_DO_NAME):
            text = (metadata / name).read_text(encoding="utf-8")
            self.assertNotIn("persons_visit2", text, name)
        # The report carries the verdict with the agent's reason.
        report = json.loads(
            (metadata / "dataset_relationships.json").read_text("utf-8"))
        rows = {d["name"]: d for d in report["datasets"]}
        self.assertEqual("set_aside", rows["persons_visit2.dta"]["verdict"])
        self.assertEqual("the agent set it aside: ruled duplicate "
                         "coverage for this simulation",
                         rows["persons_visit2.dta"]["why"])
        self.assertEqual([{"name": "persons_visit2.dta",
                           "reason": "ruled duplicate coverage for "
                                     "this simulation"}],
                         report["set_aside"])
        # The file joined no merge set and no append group.
        for group in report["merge_sets"]:
            self.assertNotIn("persons_visit2.dta", group["members"])
        self.assertEqual([], report.get("appends") or [])
        # The emission board row says how many files were set aside.
        emission = _rows(self.sim.board, prep.AGENT_MEASURE_STEP)
        self.assertEqual(1, len(emission))
        self.assertIn("1 set aside", emission[0][2])

    def test_the_summary_board_carries_the_new_rows(self):
        board = self.sim.board
        applicability = _rows(board, prep.APPLICABILITY_STEP)
        self.assertEqual(1, len(applicability))
        self.assertEqual("review", applicability[0][0])
        self.assertIn("4 matched, 1 uncertain, 0 without a match (5 checked)",
                      applicability[0][2])
        # The workbook write happens after the finalize and lands on
        # the sweep row when nothing was reopened.
        self.assertIn("workbook row(s) filled", applicability[0][2])
        # The finalize row appears only when a concept was reopened or
        # a pin was dropped; on this happy path neither happened, so
        # the board carries no finalize row. TestReopenedPathSim
        # proves the row does appear on a reopen.
        self.assertEqual([], _rows(board, prep.FINALIZE_STEP))
        # The emission ran as the agent-measured relationships row.
        emission = _rows(board, prep.AGENT_MEASURE_STEP)
        self.assertEqual(1, len(emission))
        self.assertEqual("ok", emission[0][0])
        self.assertIn("3 datasets", emission[0][2])
        agent = _rows(board, prep.AGENT_STEP)
        self.assertEqual(1, len(agent))
        # The session's one merge duplicates an edge the shape search
        # already found, so the emission confirms nothing new and the
        # row asks for review, as a zero-confirmed session always has.
        self.assertEqual("review", agent[0][0])
        self.assertEqual(
            "2 file(s) kept (0 as bridge), 1 set aside; "
            "1 link(s) proven, 0 confirmed, 0 rejected; "
            "2 concept(s) pinned, 3 passed through, 0 unresolved",
            agent[0][2])
        # The agent path replaced the static run and the interpretation.
        self.assertEqual([], _rows(board, "dataset relationships"))
        self.assertEqual("the assembly agent ran instead",
                         _rows(board, prep.INTERPRET_STEP)[0][2])
        # The printed summary shows the same rows.
        self.assertIn(prep.APPLICABILITY_STEP, self.sim.screen)
        self.assertIn(prep.AGENT_STEP, self.sim.screen)

    def test_no_sentinel_reached_a_model_payload(self):
        """The packets and the session texts are what a live run would
        send. The fixture plants the sentinels in data cells only, so
        one of them here would be a boundary leak."""
        payloads = [str(p.get("content", {}).get("text", ""))
                    for p in self.sim.adapter.packets]
        payloads += self.sim.runner.texts
        payloads += self.sim.runner.replies
        self.assertEqual(3, len(self.sim.adapter.packets))
        self.assertTrue(any("persons_visit1.dta" in text
                            for text in payloads))
        for sentinel in SENTINELS:
            for text in payloads:
                self.assertNotIn(sentinel, text)

    def test_without_the_flag_the_save_stays_commented(self):
        metadata = self.sim.metadata
        self.assertFalse((metadata.parent / prep.ASSEMBLY_DIRNAME).exists())
        commented = (prep.COMMENTED_SAVE_HEAD + "\n"
                     + prep.COMMENTED_SAVE_LINE)
        for name in (prep.PROPOSED_DO_NAME, prep.VERIFY_DO_NAME):
            text = (metadata / name).read_text(encoding="utf-8")
            self.assertIn(commented, text, name)
            self.assertNotIn(prep.WRITE_ASSEMBLY_NOTE, text, name)
        self.assertEqual([], _rows(self.sim.board,
                                   prep.WRITE_ASSEMBLY_STEP))


# ---------------------------------------------------------------------------
# the same simulation with --write-assembly
# ---------------------------------------------------------------------------


class TestWriteAssemblySim(unittest.TestCase):
    """The keep-everything script, so the assembled file carries the
    merge and the append."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.sim = run_full_prep(Path(cls._tmp.name),
                                extra=("--write-assembly",),
                                answers=APPLICABILITY_ANSWERS_KEEP_ALL,
                                turns=KEEP_ALL_TURNS)

    def test_the_keep_all_session_row_is_ok_with_a_confirmed_link(self):
        """Both directions of the session mark: the weight case shows
        review (nothing confirmed), and this keep-all run shows ok,
        because the append link is confirmed by the emission."""
        agent = _rows(self.sim.board, prep.AGENT_STEP)
        self.assertEqual(1, len(agent))
        self.assertEqual("ok", agent[0][0])
        self.assertIn("3 file(s) kept (0 as bridge), 0 set aside",
                      agent[0][2])
        self.assertIn("2 link(s) proven, 1 confirmed, 0 rejected",
                      agent[0][2])
        self.assertIn("1 concept(s) pinned, 4 passed through, "
                      "0 unresolved", agent[0][2])

    def test_the_flag_amends_both_do_files_and_logs_the_consent(self):
        run = self.sim
        self.assertEqual(0, run.code, run.screen)
        target = prep.assembly_save_path(run.metadata)
        real_line = f'save "{target.as_posix()}", replace'
        for name in (prep.PROPOSED_DO_NAME, prep.VERIFY_DO_NAME):
            text = (run.metadata / name).read_text(encoding="utf-8")
            self.assertIn(real_line, text, name)
            self.assertNotIn(prep.COMMENTED_SAVE_LINE, text, name)
        row = _rows(run.board, prep.WRITE_ASSEMBLY_STEP)[0]
        self.assertEqual("ok", row[0])
        self.assertIn("2 do-file(s) carry the real save", row[2])
        self.assertIn("--write-assembly",
                      [c.get("consent_source")
                       for c in _consents(run.metadata)])

    def test_running_the_amended_do_file_writes_the_assembled_dta(self):
        """The row count, and the permanent pin check against the
        REAL saved file. Both live in one test on purpose: the pin
        check needs the assembled .dta, and a sibling test writing it
        first would break the no-file-before-the-run assertion."""
        run = self.sim
        target = prep.assembly_save_path(run.metadata)
        # The pipeline prepared the folder but wrote no data itself:
        # the guarded verification run admits only tempfile saves.
        self.assertTrue(target.parent.is_dir())
        self.assertFalse(target.exists())
        do_text = (run.metadata
                   / prep.PROPOSED_DO_NAME).read_text(encoding="utf-8")
        saved, _frame = run_emitted_do_file(do_text)
        self.assertEqual([target], saved)
        self.assertTrue(target.is_file())
        assembled, _meta = pyreadstat.read_dta(str(target))
        expected = 0
        for name in ("persons_visit1.dta", "persons_visit2.dta"):
            _, meta = pyreadstat.read_dta(str(run.stata_dir / name),
                                          metadataonly=True)
            expected += meta.number_rows
        # The m:1 merge changes no row count and the append stacks the
        # two person files, so the assembled survey holds every person
        # row once: 180 from visit 1 and 150 from visit 2.
        self.assertEqual(330, expected)
        self.assertEqual(expected, len(assembled))
        # The merge really joined the household file: every visit 1 row
        # carries a household value, and no visit 2 row does.
        by_source = assembled.groupby("gld_append_source").size()
        self.assertEqual(180, int(by_source["A"]))
        self.assertEqual(150, int(by_source["persons_visit2"]))
        from_visit1 = assembled["gld_append_source"].eq("A")
        self.assertTrue(assembled.loc[from_visit1, "region"].notna().all())
        self.assertTrue(assembled.loc[~from_visit1, "region"].isna().all())
        # The weight regression against the saved file itself: every
        # pinned and passed-through column exists in the assembled
        # .dta. Five entries: four pass-throughs and the urban pin.
        checked = checked_pins_inside(self, run.metadata,
                                      set(assembled.columns))
        self.assertEqual(5, checked)


# ---------------------------------------------------------------------------
# the reopened path: a sweep-accepted file set aside and never re-pinned
# ---------------------------------------------------------------------------


class TestReopenedPathSim(unittest.TestCase):
    """The weight-case sweep again, but phase 3 marks wage_no_compen
    unresolved instead of pinning it. The sweep-accepted dataset was
    set aside, so the finalize reopens the concept with its evidence
    kept and puts its own review row on the board. This is the
    non-empty side of the reopened assertion; TestFreeEndToEndSim
    proves the empty side."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.sim = run_full_prep(Path(cls._tmp.name), turns=REOPEN_TURNS)

    def test_the_run_finishes_clean_with_zero_billable_calls(self):
        run = self.sim
        self.assertEqual(0, run.code, run.screen)
        self.assertEqual([], [row for row in run.board
                              if row[0] == "FAIL"], run.screen)
        self.assertEqual(3, run.adapter.calls)
        self.assertIn("3 dataset request(s) attempted; 0 saved answer(s) reused",
                      run.screen)
        self.assertEqual(4, run.runner.request_count())
        self.assertIn("4 model request(s) made", run.screen)

    def test_every_contract_file_exists(self):
        for name in CONTRACT_FILES:
            self.assertTrue((self.sim.metadata / name).is_file(), name)

    def test_the_board_carries_all_four_integrated_rows(self):
        """Sweep, session, emission and finalize, on one board."""
        board = self.sim.board
        for step in (prep.APPLICABILITY_STEP, prep.AGENT_STEP,
                     prep.AGENT_MEASURE_STEP, prep.FINALIZE_STEP):
            self.assertEqual(1, len(_rows(board, step)), step)
        finalize = _rows(board, prep.FINALIZE_STEP)[0]
        self.assertEqual("review", finalize[0])
        self.assertIn("1 concept(s) reopened out of the assembly",
                      finalize[2])
        # The workbook phrase lands on the finalize row here, because
        # that row exists and owns the write; the sweep row stays
        # unamended.
        self.assertIn("workbook row(s) filled", finalize[2])
        self.assertNotIn("workbook",
                         _rows(board, prep.APPLICABILITY_STEP)[0][2])
        agent = _rows(board, prep.AGENT_STEP)[0]
        self.assertEqual("review", agent[0])
        self.assertIn("1 concept(s) pinned, 3 passed through, "
                      "1 unresolved", agent[2])
        # The printed summary shows the same four rows.
        for step in (prep.APPLICABILITY_STEP, prep.AGENT_STEP,
                     prep.AGENT_MEASURE_STEP, prep.FINALIZE_STEP):
            self.assertIn(step, self.sim.screen)

    def test_the_reopened_list_is_non_empty_with_the_evidence_kept(self):
        final = json.loads(
            (self.sim.metadata / "variable_applicability.json")
            .read_text("utf-8"))
        membership = final["membership"]
        self.assertEqual("pins", membership["mode"])
        self.assertEqual(["persons_visit2.dta"],
                         membership["dropped_datasets"])
        reopened = membership["reopened_out_of_assembly"]
        self.assertEqual(1, len(reopened))
        entry = reopened[0]
        self.assertEqual("wage_no_compen", entry["concept"])
        self.assertEqual("persons_visit2.dta", entry["dataset"])
        self.assertEqual("wage", entry["variable"])
        self.assertEqual("label Monthly wage plus the unit variable",
                         entry["evidence"])
        by_name = {c["concept"]: c for c in final["concepts"]}
        wage = by_name["wage_no_compen"]
        self.assertEqual("reopened_out_of_assembly", wage["status"])
        self.assertIsNone(wage["acceptance"])
        self.assertEqual("label Monthly wage plus the unit variable",
                         wage["reopened_out_of_assembly"]["evidence"])
        self.assertEqual(["urban"], membership["pins_applied"])
        self.assertEqual([], membership["pins_dropped"])
        self.assertEqual(1, final["counts"]["reopened"])
        self.assertEqual(1, final["counts"]["pinned"])
        self.assertEqual(4, final["counts"]["closed"])

    def test_no_pin_references_a_column_outside_the_assembled_file(self):
        """The weight regression, PERMANENT, on this path too. The
        reopened concept carries no acceptance and is not counted."""
        columns = assembled_columns(self.sim.metadata)
        checked = checked_pins_inside(self, self.sim.metadata, columns)
        # Three pass-throughs and the urban pin; wage is reopened.
        self.assertEqual(4, checked)

    def test_no_sentinel_reached_a_model_payload(self):
        payloads = [str(p.get("content", {}).get("text", ""))
                    for p in self.sim.adapter.packets]
        payloads += self.sim.runner.texts
        payloads += self.sim.runner.replies
        self.assertEqual(3, len(self.sim.adapter.packets))
        for sentinel in SENTINELS:
            for text in payloads:
                self.assertNotIn(sentinel, text)


if __name__ == "__main__":
    unittest.main()
