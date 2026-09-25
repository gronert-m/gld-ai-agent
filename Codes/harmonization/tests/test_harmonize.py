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
import progress  # noqa: E402
import question_index  # noqa: E402
import revisions  # noqa: E402
import section_agent  # noqa: E402
import simulate  # noqa: E402
import theme  # noqa: E402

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


def plant_readiness(survey: Path, *, data: str | None = "OK",
                    doc: str | None = "PROCEED") -> None:
    """The readiness logs of the survey, as harmonization-readiness
    writes them: one run entry for data-check and one for doc-review.
    None leaves that check with no run. The states are invented."""
    folder = str(HERE.parents[1] / "readiness")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import runlog  # noqa: PLC0415

    metadata = survey / "Work" / "harmonization-readiness" / "metadata"
    for which, check, state in (("data", "Data check", data),
                                ("doc", "Doc check", doc)):
        if state is not None:
            runlog.RunLog(metadata, which, survey.name).record(
                "run", check=check, state=state)


def plant_prep(survey: Path, *, status: str = "assembled",
               assembled: bool = True) -> Path:
    """The output of part 1 (the data preparation): the dataset
    classification, the assembly plan with its status, and the
    assembled dataset that Stata saved. The contents are invented.

    CHANGED (2026-09-25): part 1 is done only when Stata saved the
    assembled dataset (the mock, 4.3), so the fixture writes the status
    "assembled" and the dataset file. Before, two files with no status
    were enough.
    """
    prep = survey / "Work" / "harmonization-prep"
    prep.mkdir(parents=True, exist_ok=True)
    (prep / "dataset-classification.json").write_text(
        json.dumps({"status": "classified", "datasets": []}),
        encoding="utf-8")
    (prep / "assembly-plan.json").write_text(
        json.dumps({"survey": survey.name, "status": status,
                    "stata": {"status": "saved" if status == "assembled"
                              else "declined"}}), encoding="utf-8")
    if assembled:
        (prep / "assembly").mkdir(exist_ok=True)
        (prep / "assembly" / "assembled.dta").write_bytes(b"")
    return prep


def build_survey(root: Path, stage: str) -> Path:
    """One invented GEO-shaped survey at the named chain stage.

    The stages nest: each later stage holds every earlier artifact.
    "empty" has the raw files, the documents and the readiness logs
    of a survey that readiness cleared.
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
    # Readiness cleared the survey before the harmonization run.
    plant_readiness(survey)
    if stage == "empty":
        return survey

    plant_prep(survey)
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
    # CHANGED (2026-09-25, fix4 round 3): the list was written with no
    # section_state record. The pilot now searches again for a list with
    # no record, so the stage saves it through section_state, as the real
    # search does. The file holds the same entries.
    import section_state  # noqa: PLC0415
    receipt = section_state.build_receipt(survey, "DEM", "candidates", {})
    attempt = section_state.begin(survey, "DEM", "candidates", receipt)
    section_state.succeed(survey, "DEM", "candidates", attempt,
                          {"entries": {"age": {}, "marital": {}}})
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
        os.environ.pop("GLD_SCHEMA_DIR", None)

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def screen(self, *, answers: list[str] | None = None,
               plain: bool = True, stream=None,
               gld_schema: Path | None = None) -> tuple[int, str]:
        stream = stream if stream is not None else io.StringIO()
        code = harmonize.run(self.survey, plain=plain, stream=stream,
                             ask=Keyboard(answers or []),
                             gld_schema=gld_schema)
        return code, stream.getvalue()

    def steps(self) -> list[dict]:
        found = harmonize.discover(self.survey)
        return harmonize.chain_status(found, str(self.survey))


class _Terminal(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:  # noqa: D102
        return True


# ---------------------------------------------------------------------------
# the status screen at each stage (the mock, screen 17)
# ---------------------------------------------------------------------------

# CHANGED (2026-09-25, the checker's finding 3): the status is screen
# 17 of the mock. It no longer prints the D1 to D8 discovery banner,
# the eight chain steps with their internal names, or the pasted step
# command. It prints the survey folder block, the run bar with the
# approved count, the three steps of the run and one next line with
# the front-door command. Each test below that kept its old name
# asserts the new words of the same fact, and says so.


def one_section_schema(root: Path) -> Path:
    """A GLD Schema folder with one section, demography, and the two
    variables of the fixture's source list. Invented for the tests."""
    schema = root / "One Section Schema"
    (schema / "DEM").mkdir(parents=True)
    for variable in ("age", "marital"):
        (schema / "DEM" / f"VAR-{variable}.md").write_text(
            f"# {variable}\n", encoding="utf-8")
    return schema


def schema_variables() -> int:
    """The GLD variables of the repository's own schema folder."""
    return sum(1 for _ in (REPO / "Environment Prepping" / "GLD Schema")
               .glob("*/VAR-*.md"))


class TestEmptySurvey(WithSurvey):
    stage = "empty"

    def test_every_step_pending_and_blocked_on_prep2(self):
        # CHANGED: the three steps of the run replace the eight chain
        # steps, and one dim line says which steps wait.
        code, text = self.screen()
        self.assertEqual(code, 0)
        lines = text.split("\n")
        self.assertIn("  1  prepare the data            to do", lines)
        self.assertIn("  2  encode the questionnaires   0 of 2 (billable)",
                      lines)
        self.assertIn(f"  3  code the sections           0 of "
                      f"{schema_variables()} variables coded (billable)",
                      lines)
        self.assertIn("  Steps 2 and 3 wait for step 1.", lines)

    def test_the_first_and_only_command_is_the_prep2_one(self):
        # CHANGED: the next line names the front door, which shows the
        # plan and asks one yes. No step command prints.
        _, text = self.screen()
        nexts = [line for line in text.split("\n")
                 if line.startswith("  next:")]
        self.assertEqual(nexts, [f'  next: harmonization "{self.survey}"  '
                                 "It shows the plan and asks one yes."])
        self.assertNotIn(sys.executable, text)
        self.assertNotIn("run_harmonization_prep.py", text)

    def test_the_banner_holds_the_folder_contents_with_handles(self):
        # CHANGED: the survey folder block has no D1 to D8 handles,
        # because the cards use D1 and D2 for the datasets.
        _, text = self.screen()
        lines = text.split("\n")
        self.assertIn(theme.plain_rule("what the survey folder holds"), lines)
        self.assertIn("  raw datasets        2   GEO_LFS_2024_HH.sav, "
                      "GEO_LFS_2024_IND.sav", lines)
        self.assertIn("  questionnaires      2   GEO_2024_Q_HH.pdf, "
                      "GEO_2024_Q_IND.pdf", lines)
        self.assertIn("  technical reports   1   GEO_2024_report.pdf", lines)
        self.assertNotRegex(text, r"\bD\d\b")

    def test_the_run_block_counts_the_tasks(self):
        _, text = self.screen()
        tasks = progress.Tasks(self.survey, skipped=(),
                               stale={"sources": {}, "cards": {}})
        lines = text.split("\n")
        self.assertIn(f"  run 0%, 0 of {tasks.total()} tasks", lines)
        self.assertIn(f"  approved 0 of {schema_variables()} variables (0%)",
                      lines)

    def test_a_missing_survey_folder_answers_a_polite_sentence(self):
        stream = io.StringIO()
        code = harmonize.run(self.survey / "no-such-folder",
                             plain=True, stream=stream)
        self.assertEqual(code, 1)
        # CHANGED (2026-09-25): the run and --status print the same two
        # lines of the mock (screen 1), which end "Nothing ran.".
        first, second = harmonize.missing_folder_text(
            self.survey / "no-such-folder")
        self.assertEqual(stream.getvalue().split("\n")[:2],
                         [f"FAIL  {first}", f"  {second}"])
        self.assertIn("does not exist", stream.getvalue())
        self.assertIn("Nothing ran.", stream.getvalue())

    def test_the_pilot_prints_the_same_two_lines(self):
        pilot = harmonize._pilot_module()
        lines: list[str] = []
        code = pilot.run(self.survey / "no-such-folder", say=lines.append,
                         ask=Keyboard([]), spawn=lambda c: 0)
        stream = io.StringIO()
        harmonize.run(self.survey / "no-such-folder", plain=True,
                      stream=stream)
        self.assertEqual(code, 1)
        self.assertEqual(lines, stream.getvalue().split("\n")[:2])

    def test_a_terminal_gets_the_red_refusal(self):
        stream = _Terminal()
        code = harmonize.run(self.survey / "no-such-folder", plain=False,
                             stream=stream)
        self.assertEqual(code, 1)
        self.assertIn("\x1b[31m✗ The survey folder", stream.getvalue())


class TestPreppedSurvey(WithSurvey):
    stage = "prepped"

    def test_the_next_command_is_the_encoder_and_billable(self):
        # CHANGED: step 2 says what is left and that it is billable;
        # step 3 waits for it. The encoder command no longer prints.
        _, text = self.screen()
        lines = text.split("\n")
        self.assertIn("  2  encode the questionnaires   0 of 2 (billable)",
                      lines)
        self.assertIn("  Step 3 waits for step 2.", lines)
        self.assertNotIn("question_index.py", text)

    def test_one_line_per_unencoded_questionnaire(self):
        # CHANGED: the questionnaire row of the survey folder block
        # names each questionnaire.
        _, text = self.screen()
        row = [line for line in text.split("\n")
               if line.startswith("  questionnaires")][0]
        for name in PDF_NAMES:
            self.assertIn(name, row)

    def test_prep2_shows_done(self):
        # CHANGED: step 1 is "prepare the data" (no "prep-2").
        _, text = self.screen()
        self.assertIn("  1  prepare the data            done",
                      text.split("\n"))
        self.assertNotIn("prep-2", text)


class TestEncodedSurvey(WithSurvey):
    stage = "encoded"

    def test_the_next_command_is_the_section_candidates_and_billable(self):
        # CHANGED: step 3 counts the variables that wait, billable. The
        # source-search command no longer prints.
        _, text = self.screen()
        self.assertIn(f"  3  code the sections           0 of "
                      f"{schema_variables()} variables coded (billable)",
                      text.split("\n"))
        self.assertNotIn("section_agent.py", text)
        self.assertNotIn("candidates", text)

    def test_each_questionnaire_shows_encoded(self):
        # CHANGED: step 2 says "2 of 2" with the question count, and the
        # questionnaire row says that doc-review filed them.
        _, text = self.screen()
        lines = text.split("\n")
        self.assertIn("  2  encode the questionnaires   2 of 2, 0 questions",
                      lines)
        self.assertIn("  questionnaires      2   GEO_2024_Q_HH.pdf, "
                      "GEO_2024_Q_IND.pdf (filed by doc-review)", lines)


class TestCandidatesSurvey(WithSurvey):
    stage = "candidates"

    def test_the_next_command_is_the_variable_agent_and_billable(self):
        # CHANGED: step 3 shows its parts once a source list exists.
        # The variable-agent command no longer prints.
        _, text = self.screen()
        lines = text.split("\n")
        total = schema_variables() - 12 + 2
        self.assertIn("  3  code the sections", lines)
        self.assertIn("       source search               1 of 7 sections "
                      "(billable)", lines)
        self.assertIn(f"       code the variables          0 of {total} "
                      "coded (billable)", lines)
        self.assertIn("       Stata check                 no card yet", lines)
        self.assertNotIn("variable_agent.py", text)


class TestCardsSurvey(WithSurvey):
    stage = "cards"

    def cards_dir(self) -> Path:
        return self.survey / "Work" / "harmonization" / "cards"

    def test_the_status_counts_the_cards(self):
        # CHANGED: the Stata check row and the review row count the
        # cards in the words of the run.
        _, text = self.screen(answers=["q"])
        lines = text.split("\n")
        total = schema_variables() - 12 + 2
        self.assertIn("       code the variables          2 of "
                      f"{total} coded (billable)", lines)
        self.assertIn("       Stata check                 Stata agrees on "
                      "2 of 2 cards", lines)
        self.assertIn(f"       your review                 0 of {total} "
                      "approved, 2 cards wait", lines)

    def test_the_offer_line_appears(self):
        _, text = self.screen(answers=["q"])
        self.assertIn("  " + harmonize.OFFER, text.split("\n"))

    def test_any_other_key_exits_zero_without_the_loop(self):
        code, text = self.screen(answers=["q"])
        self.assertEqual(code, 0)
        # CHANGED (2026-09-25): the status screen itself has a "your
        # review" row now, so the check looks for the section frame of
        # the review ("demography, your review").
        self.assertNotIn("demography, your review", text)

    def test_enter_opens_the_review_loop_and_a_key_approves(self):
        code, text = self.screen(answers=["", "a"])
        self.assertEqual(code, 0)
        # CHANGED (2026-09-25): the review prints the section frame of
        # the mock ("section k of N: demography, your review") in place
        # of "reviewing section demography".
        self.assertIn("demography, your review", text)
        current = {c["variable"]: c
                   for c in revisions.load_current(self.cards_dir())}
        self.assertEqual(current["age"]["review"]["state"], "approved")

    def test_eof_at_the_offer_exits_zero(self):
        code, _ = self.screen(answers=[])
        self.assertEqual(code, 0)

    def test_the_next_step_is_the_free_review_command(self):
        # CHANGED: with only the review left, the next line names the
        # front door and says that it opens the review. The review.py
        # command no longer prints.
        schema = one_section_schema(Path(self._tmp.name))
        _, text = self.screen(answers=["q"], gld_schema=schema)
        line = [line for line in text.split("\n")
                if line.startswith("  next:")][0]
        self.assertEqual(line, f'  next: harmonization "{self.survey}"  It '
                               "opens the review of the cards that wait.")
        self.assertNotIn("billable", line)

    def test_a_variable_with_no_card_is_named(self):
        schema = one_section_schema(Path(self._tmp.name))
        cards = self.cards_dir()
        attempt = revisions.begin(cards, "marital",
                                  {"input_revision": "harmonize-test"})
        revisions.fail(cards, attempt, {
            "variable": "marital",
            "reason": "the agent stopped calling tools"})
        for card in revisions.load_current(cards):
            card["review"] = {"state": "approved", "approved_by": "x",
                              "approved_at": "y"}
            revisions.save_current(card, cards)
        _, text = self.screen(answers=["q"], gld_schema=schema)
        lines = text.split("\n")
        self.assertIn("       code the variables          1 of 2 coded, "
                      "no card: marital", lines)
        self.assertIn(f'  next: harmonization "{self.survey}"  It codes '
                      "marital (billable).", lines)

    def test_a_complete_survey_says_so(self):
        schema = one_section_schema(Path(self._tmp.name))
        cards = self.cards_dir()
        for card in revisions.load_current(cards):
            card["review"] = {"state": "approved", "approved_by": "x",
                              "approved_at": "y"}
            revisions.save_current(card, cards)
        _, text = self.screen(answers=["q"], gld_schema=schema)
        lines = text.split("\n")
        tasks = progress.Tasks(self.survey, schema, skipped=(),
                               stale={"sources": {}, "cards": {}})
        self.assertEqual(tasks.done(), tasks.total())
        self.assertIn(f"  run 100%, {tasks.total()} of {tasks.total()} "
                      "tasks", lines)
        self.assertIn("  The survey is complete. All 2 variables have an "
                      "approved card, and Stata agrees on each card.", lines)
        self.assertFalse(any(line.startswith("  next:") for line in lines))


class TestUnstampedSurvey(WithSurvey):
    stage = "unstamped"

    def test_the_next_command_is_the_fidelity_run(self):
        # CHANGED: the Stata check row says what waits, and the next
        # line says that the run starts the Stata check. The fidelity
        # command no longer prints.
        schema = one_section_schema(Path(self._tmp.name))
        _, text = self.screen(answers=["q"], gld_schema=schema)
        lines = text.split("\n")
        self.assertIn("       Stata check                 1 of 2 cards has "
                      "no Stata result yet (free)", lines)
        self.assertIn(f'  next: harmonization "{self.survey}"  It runs the '
                      "Stata check (free) and opens the review of the cards "
                      "that wait.", lines)
        self.assertNotIn("fidelity", text)

    def test_a_null_stamp_counts_as_no_stata_result(self):
        # The engine writes "stata_agrees": null into each new card
        # (engine.py). The status must count it as no Stata result, as
        # progress.Tasks does, and never as a card where Stata differs.
        cards = self.survey / "Work" / "harmonization" / "cards"
        attempt = revisions.begin(cards, "age",
                                  {"input_revision": "harmonize-test"})
        card = fx.age_card()
        card["numbers"]["stata_agrees"] = None
        revisions.succeed(cards, attempt, card)
        schema = one_section_schema(Path(self._tmp.name))
        _, text = self.screen(answers=["q"], gld_schema=schema)
        self.assertIn("       Stata check                 1 of 2 cards has "
                      "no Stata result yet (free)", text.split("\n"))
        self.assertNotIn("differs", text)
        steps = self.steps()
        stata = [step for step in steps if step["name"] == "Stata fidelity"][0]
        self.assertFalse(stata["done"])


class TestNoInternalWordsOnTheStatus(unittest.TestCase):
    BANNED = ("wb_gateway", "schema", "packet", "render", "candidates",
              "session frame", "engine subset", "template pass", "prep-2",
              "chain", "fidelity", "discovery", "stamped", "carded",
              "sweep", "loop")

    def test_no_status_line_uses_an_internal_word(self):
        for stage in ("empty", "prepped", "encoded", "candidates",
                      "unstamped", "cards"):
            with tempfile.TemporaryDirectory() as tmp:
                survey = build_survey(Path(tmp), stage)
                stream = io.StringIO()
                harmonize.run(survey, plain=True, stream=stream,
                              ask=Keyboard(["q"]))
                for line in stream.getvalue().split("\n"):
                    if str(survey) in line:
                        continue
                    for word in self.BANNED:
                        self.assertNotRegex(line, rf"\b{re.escape(word)}\b",
                                            f"{stage}: {line}")
                    self.assertNotIn("—", line)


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

    # CHANGED (2026-09-25, the checker's finding 3): render and
    # themed_screen are gone with the old status. The same promise
    # holds for the new screen: the styled form and the plain form
    # print the same words, at every stage of the run.
    def test_the_chrome_strips_back_to_the_plain_text(self):
        for stage in ("empty", "encoded", "candidates", "unstamped"):
            with tempfile.TemporaryDirectory() as tmp:
                survey = build_survey(Path(tmp), stage)
                forms = []
                for plain, stream in ((True, io.StringIO()),
                                      (False, _Terminal())):
                    harmonize.run(survey, plain=plain, stream=stream,
                                  ask=Keyboard(["q"]))
                    forms.append(status_words(stream.getvalue()))
                self.assertEqual(forms[1], forms[0], stage)


def status_words(text: str) -> list[str]:
    """The words of a status screen, the same for the styled and the
    plain form: no color, no box, no glyph, no bar and no separator."""
    out = []
    for raw in text.split("\n"):
        line = _ANSI.sub("", raw)
        if line.strip()[:1] in ("╔", "╚"):
            continue
        line = re.sub(r"\[[█░#.]+\]", " ", line)
        line = line.replace("·", " ").replace(",", " ").replace(" - ", " ")
        line = re.sub(r"[║─✓✗⚑▶]", " ", line)
        line = re.sub(r"^\s*-{2,}\s", " ", line)
        line = re.sub(r"\s-{2,}\s*$", " ", line)
        tokens = line.split()
        if tokens:
            out.append(" ".join(tokens))
    return out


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
