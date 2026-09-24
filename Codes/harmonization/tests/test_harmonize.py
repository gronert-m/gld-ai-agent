"""Tests for the entry command of the harmonization block.

Fixture surveys sit in temp folders at each stage of the chain, and
the tests read the chain status the command prints on them. The whole
module runs under a refusing socket and with a refusing model adapter,
which proves the command is read-only: no test opens the network and
no test builds a model adapter. Every survey, file name and value in
here is invented for the tests.
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import os
import re
import shlex
import socket
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import card_fixtures as fx  # noqa: E402
import harmonize  # noqa: E402
import question_index  # noqa: E402
import revisions  # noqa: E402
import section_agent  # noqa: E402
import simulate  # noqa: E402

REPO = HERE.parents[2]

# The plain module name "review" belongs to Codes/docreview when the
# whole suite shares one process, so the loop loads by its file path.
review = simulate._import_by_path("harmonization_review",
                                  HERE.parent / "review.py")

_ANSI = re.compile(r"\x1b\[[0-9;]*m")

_HELD_SOCKET = None
_HELD_ADAPTER = None
_HELD_BUILD_ADAPTER = None


class _NoNetwork:
    """A socket constructor that refuses every call."""

    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a harmonize test opened a network socket")


class _RefusingAdapterModule(types.ModuleType):
    """A model_adapter whose every attribute raises."""

    def __getattr__(self, name):
        raise AssertionError(
            f"a harmonize test touched model_adapter.{name}")


def _no_adapter(*_args, **_kwargs):
    raise AssertionError("a harmonize test built a model adapter")


def setUpModule() -> None:
    global _HELD_SOCKET, _HELD_ADAPTER, _HELD_BUILD_ADAPTER
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork
    _HELD_ADAPTER = sys.modules.get("model_adapter")
    sys.modules["model_adapter"] = _RefusingAdapterModule("model_adapter")
    _HELD_BUILD_ADAPTER = question_index.build_adapter
    question_index.build_adapter = _no_adapter


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET
    if _HELD_ADAPTER is None:
        sys.modules.pop("model_adapter", None)
    else:
        sys.modules["model_adapter"] = _HELD_ADAPTER
    question_index.build_adapter = _HELD_BUILD_ADAPTER


# ---------------------------------------------------------------------------
# the fixture surveys, one per chain stage
# ---------------------------------------------------------------------------

PDF_NAMES = ("GEO_2024_Q_HH.pdf", "GEO_2024_Q_IND.pdf")


def build_survey(root: Path, stage: str) -> Path:
    """One invented GEO-shaped survey at the named chain stage.

    The stages nest: each later stage holds every earlier artifact.
    "empty" has the raw files and documents and no Work folder.
    "prepped" adds the prep-2 artifacts. "encoded" adds one complete
    index per questionnaire and the doc-review filed list.
    "candidates" adds one section candidates file. "cards" adds
    current cards. "unstamped" is "cards" with one card missing its
    Stata fidelity stamp.
    """
    survey = root / "GEO_2024_LFS"
    master = survey / "GEO_2024_LFS_V01_M"
    (master / "Data" / "Original").mkdir(parents=True)
    for name in ("GEO_LFS_2024_HH.sav", "GEO_LFS_2024_IND.sav"):
        (master / "Data" / "Original" / name).write_bytes(b"")
    (master / "Doc" / "Questionnaires").mkdir(parents=True)
    for name in PDF_NAMES:
        (master / "Doc" / "Questionnaires" / name).write_bytes(b"%PDF-1.4")
    (master / "Doc" / "Technical").mkdir(parents=True)
    (master / "Doc" / "Technical" / "GEO_2024_report.pdf") \
        .write_bytes(b"%PDF-1.4")
    if stage == "empty":
        return survey

    prep = survey / "Work" / "harmonization-prep"
    prep.mkdir(parents=True)
    (prep / "dataset-classification.json").write_text(
        json.dumps({"datasets": []}), encoding="utf-8")
    (prep / "assembly-plan.json").write_text(
        json.dumps({"survey": "GEO_2024_LFS"}), encoding="utf-8")
    if stage == "prepped":
        return survey

    index_dir = survey / "Work" / "harmonization" / "question_index"
    index_dir.mkdir(parents=True)
    for name in PDF_NAMES:
        slug = question_index.slugify(name)
        document = master / "Doc" / "Questionnaires" / name
        (index_dir / f"{slug}.json").write_text(json.dumps(
            {"document": str(document), "entries": [],
             "language": "en"}), encoding="utf-8")
    (index_dir / "manifest.json").write_text(json.dumps({}),
                                             encoding="utf-8")
    docreview = survey / "Work" / "harmonization-readiness" / "docreview"
    docreview.mkdir(parents=True)
    (docreview / "review_table.csv").write_text(
        "type,proposed_filename,original_filename\n"
        + "".join(f"questionnaire,{name},{name}\n" for name in PDF_NAMES),
        encoding="utf-8")
    harm_dir = survey / "Work" / "harmonization"
    (harm_dir / "survey_context.json").write_text(json.dumps(
        {"survey": "GEO_2024_LFS", "country": "GEO", "year": "2024",
         "datasets": {"D1": "a.dta"}}), encoding="utf-8")
    (harm_dir / "crosswalks.json").write_text(json.dumps(
        {"crosswalks": []}), encoding="utf-8")
    (harm_dir / "benchmarks.json").write_text(json.dumps(
        {"survey": "GEO_2024_LFS", "band": 1.5, "sources": {}}),
        encoding="utf-8")
    if stage == "encoded":
        return survey

    harm = survey / "Work" / "harmonization"
    (harm / "candidates-dem.json").write_text(json.dumps(
        {"entries": {"age": {}, "marital": {}}}), encoding="utf-8")
    if stage == "candidates":
        return survey

    cards = [fx.age_card(), fx.marital_card()]
    if stage == "unstamped":
        del cards[0]["numbers"]["stata_agrees"]
    for card in cards:
        attempt = revisions.begin(harm / "cards", card["variable"],
                                  {"input_revision": "harmonize-test"})
        revisions.succeed(harm / "cards", attempt, card)
    return survey


class Keyboard:
    """A scripted keyboard that records every prompt."""

    def __init__(self, answers: list[str]) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)


class WithSurvey(unittest.TestCase):
    stage = "empty"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.survey = build_survey(Path(self._tmp.name), self.stage)
        self._env = mock.patch.dict(os.environ)
        self._env.start()
        os.environ.pop("GLD_PLAIN", None)

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def screen(self, *, answers: list[str] | None = None,
               plain: bool = True, stream=None) -> tuple[int, str]:
        stream = stream if stream is not None else io.StringIO()
        code = harmonize.run(self.survey, plain=plain, stream=stream,
                             ask=Keyboard(answers or []))
        return code, stream.getvalue()

    def steps(self) -> list[dict]:
        found = harmonize.discover(self.survey)
        return harmonize.chain_status(found, str(self.survey))


class _Terminal(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:  # noqa: D102
        return True


# ---------------------------------------------------------------------------
# the chain stages
# ---------------------------------------------------------------------------


class TestEmptySurvey(WithSurvey):
    stage = "empty"

    def test_every_step_pending_and_blocked_on_prep2(self):
        code, text = self.screen()
        self.assertEqual(code, 0)
        self.assertIn("prep-2 classification    pending", text)
        for name in ("prep-2 assembly", "encode questionnaires",
                     "section candidates", "variable coding (cards)",
                     "Stata fidelity", "review"):
            self.assertIn(f"{name}", text)
        self.assertEqual(text.count("blocked on prep-2 classification"),
                         6)

    def test_the_first_and_only_command_is_the_prep2_one(self):
        _, text = self.screen()
        commands = [line for line in text.split("\n")
                    if line.startswith("next:")]
        self.assertEqual(len(commands), 1)
        self.assertIn(str(harmonize.PREP_MODULE), commands[0])
        argv = shlex.split(commands[0].removeprefix("next: "))
        self.assertEqual(argv[0], sys.executable)

    def test_the_banner_holds_the_folder_contents_with_handles(self):
        _, text = self.screen()
        self.assertIn("D1", text)
        self.assertIn("GEO_LFS_2024_HH.sav", text)
        self.assertIn("GEO_2024_Q_HH.pdf", text)
        self.assertIn("GEO_2024_report.pdf", text)
        self.assertIn("classification absent; assembly plan absent",
                      text)

    def test_a_missing_survey_folder_answers_a_polite_sentence(self):
        stream = io.StringIO()
        code = harmonize.run(self.survey / "no-such-folder",
                             plain=True, stream=stream)
        self.assertEqual(code, 1)
        self.assertIn("does not exist", stream.getvalue())
        self.assertIn("nothing was written", stream.getvalue())


class TestPreppedSurvey(WithSurvey):
    stage = "prepped"

    def test_the_next_command_is_the_encoder_and_billable(self):
        _, text = self.screen()
        self.assertIn("next (billable):", text)
        line = [l for l in text.split("\n")
                if l.startswith("next (billable):")][0]
        self.assertIn(str(harmonize.ENCODE_MODULE), line)
        self.assertIn("--document", line)
        self.assertIn("paid model calls", text)

    def test_one_line_per_unencoded_questionnaire(self):
        _, text = self.screen()
        for name in PDF_NAMES:
            self.assertIn(f"{name}: pending", text)

    def test_prep2_shows_done(self):
        _, text = self.screen()
        self.assertIn("prep-2 classification    done", text)
        self.assertIn("prep-2 assembly          done", text)


class TestEncodedSurvey(WithSurvey):
    stage = "encoded"

    def test_the_next_command_is_the_section_candidates_and_billable(self):
        _, text = self.screen()
        line = [l for l in text.split("\n")
                if l.startswith("next (billable):")][0]
        self.assertIn(str(harmonize.SECTION_MODULE), line)
        self.assertIn("candidates", line)
        self.assertIn("--gld-schema", line)

    def test_each_questionnaire_shows_encoded(self):
        _, text = self.screen()
        for name in PDF_NAMES:
            self.assertIn(f"{name}: encoded", text)


class TestCandidatesSurvey(WithSurvey):
    stage = "candidates"

    def test_the_next_command_is_the_variable_agent_and_billable(self):
        _, text = self.screen()
        line = [l for l in text.split("\n")
                if l.startswith("next (billable):")][0]
        self.assertIn(str(harmonize.VARIABLE_MODULE), line)
        self.assertIn("--candidates", line)
        # The variable comes from the candidates file's own entries.
        self.assertIn(" age ", line)


class TestCardsSurvey(WithSurvey):
    stage = "cards"

    def cards_dir(self) -> Path:
        return self.survey / "Work" / "harmonization" / "cards"

    def test_the_status_counts_the_cards(self):
        _, text = self.screen(answers=["q"])
        self.assertIn("2 (0 approved, 0 flagged, 2 pending)", text)

    def test_the_offer_line_appears(self):
        _, text = self.screen(answers=["q"])
        self.assertIn(harmonize.OFFER, text)

    def test_any_other_key_exits_zero_without_the_loop(self):
        code, text = self.screen(answers=["q"])
        self.assertEqual(code, 0)
        self.assertNotIn("reviewing section", text)

    def test_enter_opens_the_review_loop_and_a_key_approves(self):
        with mock.patch.object(review.ReviewLoop,
                               "_validate_binding_inputs",
                               return_value=None):
            code, text = self.screen(answers=["", "a"])
        self.assertEqual(code, 0)
        self.assertIn("reviewing section demography", text)
        current = {c["variable"]: c
                   for c in revisions.load_current(self.cards_dir())}
        self.assertEqual(current["age"]["review"]["state"], "approved")

    def test_eof_at_the_offer_exits_zero(self):
        code, _ = self.screen(answers=[])
        self.assertEqual(code, 0)

    def test_the_next_step_is_the_free_review_command(self):
        _, text = self.screen(answers=["q"])
        line = [l for l in text.split("\n") if l.startswith("next")][0]
        self.assertIn(str(harmonize.REVIEW_MODULE), line)
        self.assertNotIn("billable", line)


class TestUnstampedSurvey(WithSurvey):
    stage = "unstamped"

    def test_the_next_command_is_the_fidelity_run(self):
        _, text = self.screen(answers=["q"])
        line = [l for l in text.split("\n") if l.startswith("next")][0]
        self.assertIn(str(harmonize.FIDELITY_MODULE), line)
        self.assertIn("--section", line)


class TestBenchmarksStayOptional(unittest.TestCase):
    def test_the_benchmark_line_never_blocks_any_stage(self):
        for stage in ("empty", "prepped", "encoded", "candidates",
                      "cards"):
            with tempfile.TemporaryDirectory() as tmp:
                survey = build_survey(Path(tmp), stage)
                # The encoded fixture plants the cache a prior pilot
                # run would leave; this test wants the unfetched view.
                cache = (survey / "Work" / "harmonization"
                         / "benchmarks.json")
                if cache.is_file():
                    cache.unlink()
                found = harmonize.discover(survey)
                steps = harmonize.chain_status(found, str(survey))
                bench = [s for s in steps
                         if s["name"] == "fetch benchmarks"][0]
                self.assertIn("not fetched", bench["state"])
                self.assertIn("optional", bench["state"])
                held = harmonize.next_step(steps)
                self.assertIsNotNone(held)
                self.assertNotEqual(held["name"], "fetch benchmarks")


# ---------------------------------------------------------------------------
# the theme
# ---------------------------------------------------------------------------


class TestTheme(WithSurvey):
    stage = "empty"

    def test_a_terminal_gets_the_box_and_cyan(self):
        _, text = self.screen(plain=False, stream=_Terminal())
        self.assertIn("╔", text)
        self.assertIn("\x1b[36m", text)

    def test_a_pipe_gets_plain_bytes(self):
        _, text = self.screen(plain=False, stream=io.StringIO())
        self.assertNotIn("\x1b[", text)
        self.assertNotIn("╔", text)

    def test_plain_on_a_terminal_gets_plain_bytes(self):
        _, text = self.screen(plain=True, stream=_Terminal())
        self.assertNotIn("\x1b[", text)
        self.assertNotIn("╔", text)

    def test_gld_plain_wins_over_the_terminal(self):
        os.environ["GLD_PLAIN"] = "1"
        _, text = self.screen(plain=False, stream=_Terminal())
        self.assertNotIn("\x1b[", text)

    def test_the_chrome_strips_back_to_the_plain_text(self):
        found = harmonize.discover(self.survey)
        steps = harmonize.chain_status(found, str(self.survey))
        plain = harmonize.render(found, steps)
        themed = harmonize.themed_screen(plain, self.survey)
        lines = []
        for line in _ANSI.sub("", themed).split("\n"):
            bare = line.strip()
            if bare and bare[0] in "╔║╚─":
                continue
            lines.append(line)
        expected = [l for l in plain.split("\n")
                    if l not in ("discovery", "chain status")]
        self.assertEqual(lines, expected)


# ---------------------------------------------------------------------------
# the section-agent preflight sentences
# ---------------------------------------------------------------------------


class TestSectionPreflight(WithSurvey):
    stage = "empty"

    def test_the_missing_plan_answers_the_polite_sentence(self):
        result = section_agent.run_candidates_step(
            self.survey, "DEM",
            gld_schema=REPO / "Environment Prepping" / "GLD Schema",
            run_flag=False)
        self.assertEqual(result["status"], "failed")
        self.assertIn("the assembly plan", result["sentence"])
        self.assertIn("does not exist. Run harmonization-prep first; "
                      "nothing was written.", result["sentence"])
        self.assertNotIn("FileNotFoundError", result["sentence"])
        self.assertNotIn("Traceback", result["sentence"])

    def test_the_audit_step_answers_the_same_sentence(self):
        result = section_agent.run_audit_step(
            self.survey, "DEM",
            gld_schema=REPO / "Environment Prepping" / "GLD Schema",
            run_flag=False)
        self.assertEqual(result["status"], "failed")
        self.assertIn("the assembly plan", result["sentence"])
        self.assertNotIn("FileNotFoundError", result["sentence"])


# ---------------------------------------------------------------------------
# command truth: each printed command parses in its own module
# ---------------------------------------------------------------------------


class _Stop(Exception):
    pass


def _module_by_path(path: Path):
    name = "cmdtruth_" + path.stem
    module = sys.modules.get(name)
    if module is None:
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return module


def _capture_parser(module) -> argparse.ArgumentParser:
    held = {}

    def fake(self, args=None, namespace=None):
        held["parser"] = self
        raise _Stop

    with mock.patch.object(argparse.ArgumentParser, "parse_args", fake):
        try:
            module.main()
        except _Stop:
            pass
    return held["parser"]


class TestCommandTruth(unittest.TestCase):
    def test_every_step_command_parses_in_its_own_module(self):
        seen = set()
        for stage in ("empty", "prepped", "encoded", "candidates",
                      "unstamped", "cards"):
            with tempfile.TemporaryDirectory() as tmp:
                survey = build_survey(Path(tmp), stage)
                found = harmonize.discover(survey)
                steps = harmonize.chain_status(found, str(survey))
                for step in steps:
                    if step["command"]:
                        self._check(step["command"])
                        seen.add(step["name"])
        self.assertGreaterEqual(len(seen), 6)

    def _check(self, command: str) -> None:
        tokens = shlex.split(command)
        # CHANGED (2026-09-25): the command names the running
        # interpreter itself, because a bare python3 hits the Windows
        # store decoy. The assertion follows the new contract.
        self.assertEqual(tokens[0], sys.executable, command)
        module_path = REPO / tokens[1]
        self.assertTrue(module_path.is_file(),
                        f"the command names a missing module: {command}")
        module = _module_by_path(module_path)
        parser = _capture_parser(module)
        try:
            parser.parse_args(tokens[2:])
        except SystemExit as exc:
            self.fail(f"the printed command does not parse: {command} "
                      f"({exc})")


if __name__ == "__main__":
    unittest.main()


class TestCopiesCountOnce(WithSurvey):
    """The GLD folder's copy of a document must not count twice."""

    def test_an_identical_copy_in_the_derived_folder_counts_once(self):
        master = self.survey / "TST_2026_LFS_V01_M"
        derived = self.survey / "TST_2026_LFS_V01_M_V01_A_GLD"
        for root in (master, derived):
            folder = root / "Doc" / "Questionnaires"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "Main.pdf").write_bytes(b"%PDF-1.4 same bytes")
        found = harmonize.discover(self.survey)
        names = [p.name for p in found["documents"]]
        self.assertEqual(names.count("Main.pdf"), 1)
        kept = [p for p in found["documents"] if p.name == "Main.pdf"][0]
        self.assertIn("TST_2026_LFS_V01_M/", str(kept).replace("\\", "/"))

    def test_a_different_file_with_the_same_name_stays(self):
        master = self.survey / "TST_2026_LFS_V01_M"
        derived = self.survey / "TST_2026_LFS_V01_M_V01_A_GLD"
        for root, body in ((master, b"%PDF-1.4 first"),
                           (derived, b"%PDF-1.4 second")):
            folder = root / "Doc" / "Questionnaires"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "Main.pdf").write_bytes(body)
        found = harmonize.discover(self.survey)
        names = [p.name for p in found["documents"]]
        self.assertEqual(names.count("Main.pdf"), 2)
