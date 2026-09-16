#!/usr/bin/env python3
"""The free end-to-end simulation of the agentic prep (plan task 12).

The test runs the FULL prep command on the mini fixture with both new
flags on. A fake adapter answers stage 1 and a scripted session plays
stage 2, so the run is free: the fakes count every invocation, the
real adapter builder and the real runner builder are replaced, and a
socket guard raises on any in-process connect attempt while the run
is live. The emission run is the real dataset_relationships.py child
process; it is local and deterministic.

The assertions cover the plan's task 12 proof: zero billable calls
left the machine, every contract file exists afterwards, the summary
board carries the two new rows, and no sentinel from the data cells
reached a packet or a tool reply. A second class proves the
--write-assembly amendment in both directions: with the flag the
amended do-file saves the assembled survey into the assembly folder
with the expected merged row count, and without the flag no assembled
file exists and the save stays commented.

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


# The stage 1 script against the fixture's six-concept schema: the
# person file supplies age, lstatus and the wage pair; the household
# file supplies hsize and an unsure urban. visit2 opens nothing new.
APPLICABILITY_ANSWERS = {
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


def _explore(dispatch, text):
    dispatch("test_merge", {"left": "persons_visit1.dta",
                            "right": "household.dta",
                            "left_key": ["hhid"], "right_key": ["hhid"]})
    dispatch("append_check", {"left": "persons_visit1.dta",
                              "right": "persons_visit2.dta"})
    return "explored; I will submit next"


def _submit(dispatch, text):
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


# ---------------------------------------------------------------------------
# one full prep run with the fakes in place
# ---------------------------------------------------------------------------

CONTRACT_FILES = (
    "variable_applicability.json", "variable_applicability.md",
    "assembly_agent.json", "assembly_agent.md",
    "assembly_agent_journal.json", "agent_hypotheses.json",
    "dataset_relationships.json", "dataset_relationships.md",
    "DatasetAssembly_PROPOSED.do", "DatasetAssembly_VERIFY.do",
    "applicability_answers.json",
)


def run_full_prep(root: Path, extra=()) -> SimpleNamespace:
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

    adapter = FakeAdapter(APPLICABILITY_ANSWERS)
    holder: dict = {}

    def factory(provider, system_text, tools, dispatch):
        holder["provider"] = provider
        runner = ScriptedRunner(dispatch, [_explore, _submit])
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


def run_emitted_do_file(text: str) -> list[Path]:
    """Execute the emitted assembly do-file in pandas.

    It handles exactly the command forms the emission writes: cd, use,
    merge m:1, tempfile, save, gen, replace-if-missing, and append.
    Any other command fails the test by name, so a changed emission
    surfaces honestly instead of passing silently. Stata semantics that
    matter here are kept: assert(match) requires every row on both
    sides to match, a save never creates a folder, and a string
    variable absent from an appended file arrives as the empty string.
    Returns the real (non-tempfile) paths that were saved.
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
    return saved


# ---------------------------------------------------------------------------
# the simulation with both flags on and no write-assembly
# ---------------------------------------------------------------------------


class TestFreeEndToEndSim(unittest.TestCase):
    """One full run, shared by the class. Every test reads it."""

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
        # Stage 1: the pass built exactly one adapter, and every call
        # landed on the fake: one per dataset, none anywhere else.
        self.assertEqual(1, run.adapter_builder.call_count)
        self.assertEqual(3, run.adapter.calls)
        self.assertIn("3 model call(s) made, 0 answered from cache",
                      run.screen)
        # Stage 2: one scripted runner took every request.
        self.assertEqual(1, run.runner_builder.call_count)
        self.assertEqual("anthropic", run.provider)
        self.assertEqual(2, run.runner.request_count())
        self.assertIn("2 model request(s) made", run.screen)
        blob = json.loads(
            (run.metadata / "assembly_agent.json").read_text("utf-8"))
        self.assertEqual("submitted", blob["status"])
        self.assertEqual(2, blob["requests"])
        # Both flags were the consent, and both landed in the runlog.
        self.assertEqual(["--applicability-live", "--assemble-live"],
                         [c.get("consent_source")
                          for c in _consents(run.metadata)])

    def test_every_contract_file_exists(self):
        for name in CONTRACT_FILES:
            self.assertTrue((self.sim.metadata / name).is_file(), name)

    def test_the_summary_board_carries_the_two_new_rows(self):
        board = self.sim.board
        applicability = _rows(board, prep.APPLICABILITY_STEP)
        self.assertEqual(1, len(applicability))
        self.assertEqual("review", applicability[0][0])
        self.assertIn("4 closed, 1 provisional, 0 open of 5 concept(s)",
                      applicability[0][2])
        self.assertIn("workbook row(s) filled", applicability[0][2])
        agent = _rows(board, prep.AGENT_STEP)
        self.assertEqual(1, len(agent))
        self.assertEqual("ok", agent[0][0])
        self.assertIn("2 hypothesis(es) proposed, 1 confirmed, 0 rejected",
                      agent[0][2])
        # The agent path replaced the static run and the interpretation.
        self.assertEqual(1, len(_rows(board, prep.AGENT_MEASURE_STEP)))
        self.assertEqual([], _rows(board, "dataset relationships"))
        self.assertEqual("the assembly agent ran instead",
                         _rows(board, prep.INTERPRET_STEP)[0][2])
        # The printed summary shows the same two rows.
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
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        cls.sim = run_full_prep(Path(cls._tmp.name),
                                extra=("--write-assembly",))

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
        run = self.sim
        target = prep.assembly_save_path(run.metadata)
        # The pipeline prepared the folder but wrote no data itself:
        # the guarded verification run admits only tempfile saves.
        self.assertTrue(target.parent.is_dir())
        self.assertFalse(target.exists())
        do_text = (run.metadata
                   / prep.PROPOSED_DO_NAME).read_text(encoding="utf-8")
        saved = run_emitted_do_file(do_text)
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


if __name__ == "__main__":
    unittest.main()
