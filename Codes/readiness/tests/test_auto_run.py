"""harmonization-readiness --auto and harmonization-prep --auto.

Added (2026-11-12). The owner, 2026-11-12: "can we add a feature where we
have harmonization-readiness --auto that it just auto runs the conversion
etc... requires no more human approval same with harmonization-prep".

Each survey folder here is invented. No test calls a model: the fixture
classifier replays invented answers, the map adapter and the key agent are
scripted, and the label proposals are a fake. data-check and the converter
run as the real commands, so the conversion tests need Stata
(GLD_STATA_EXE). The input of each run gives no answer: a read of it
raises EOFError, and the test then sees the prompt in ``script.prompts``.

Both directions are tested: a run with --auto asks no person and runs each
step, and a run with no --auto keeps its questions (the goldens of
test_readiness_blocks.py and test_prep_blocks.py are the screens of
before, and this file changes none of them).
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, CODES / "readiness", CODES / "assembly",
                CODES / "assembly" / "tests", CODES / "varprofile",
                CODES / "varprofile" / "tests", CODES / "docmap" / "tests",
                CODES / "remote"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import auto_run  # noqa: E402
import blocks  # noqa: E402
import dataset_classification as dc  # noqa: E402
import docmap_fakes  # noqa: E402
import key_agent  # noqa: E402
import prep_run  # noqa: E402
import prep_screen  # noqa: E402
import propose_from_documents  # noqa: E402
import readiness_blocks as rb  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import run_readiness  # noqa: E402
import runlog  # noqa: E402
import screen_fixtures as sf  # noqa: E402
import stata_exec  # noqa: E402
import test_profile_question_and_gate as tpq  # noqa: E402
import test_prep_blocks as tpb  # noqa: E402

FORM = "CLN_2024_LFS_Q-Household.pdf"


@contextlib.contextmanager
def keyboard_kept():
    """Put the input stream and the --auto marks back after a run."""
    stream = sys.stdin
    with mock.patch.dict(os.environ):
        os.environ.pop(auto_run.ENV, None)
        os.environ.pop(auto_run.ENV_POINTS, None)
        try:
            yield
        finally:
            auto_run.finish()
            sys.stdin = stream


def master(survey: Path) -> Path:
    return next(survey.glob("*_V01_M"))


def readiness(case, kind: str, *flags, answers=(), map_adapter=None):
    """One run of harmonization-readiness. Returns (screen, script, survey,
    exit code, the limits of the map adapters that the run built)."""
    holder = tempfile.TemporaryDirectory()
    case.addCleanup(holder.cleanup)
    root = Path(holder.name)
    survey = (sf.clean_survey(root) if kind == "clean"
              else sf.messy_survey(root, readme=True))
    built: list[int] = []

    def make(limit):
        built.append(limit)
        return map_adapter

    with keyboard_kept(), \
            mock.patch.dict(os.environ, {"GLD_ATTACH_MAX_PAGES": "0"}), \
            sf.readiness_run(list(answers),
                             responses=({} if kind == "clean"
                                        else sf.MSY_RESPONSES),
                             root=root, map_step=map_adapter is not None
                             ) as (out, script), \
            mock.patch.object(rb, "map_adapter", side_effect=make):
        sys.argv = ["run_readiness.py", str(survey), *flags,
                    "--sign-in", "desktop"]
        try:
            run_readiness.main()
            code = 0
        except SystemExit as exc:
            code = exc.code or 0
    return sf.visible(out.getvalue()), script, survey, code, built


class TestTheAnswers(unittest.TestCase):
    """The automatic answer of each prompt of the two pipelines. The
    prompts come from the constants of the screens, so a prompt that
    changes its words fails here and does not get the wrong answer."""

    def test_a_typed_yes_question_gets_yes(self):
        for prompt in (rb.CONVERT_PROMPT, prep_screen.BILLABLE_PROMPT,
                       prep_screen.PROFILE_PROMPT, prep_screen.LABELS_PROMPT,
                       prep_screen.WRITE_PROMPT,
                       "Type yes to copy (Enter skips):",
                       "  Type yes to write these label decisions: ",
                       "File 3? (y/n):", "Archive 1? (y/n):"):
            self.assertEqual(("yes", ""), auto_run.decide(prompt), prompt)

    def test_a_choice_list_gets_all(self):
        self.assertEqual(("all", ""),
                         auto_run.decide(prep_screen.CHOICE_PROMPT))
        self.assertEqual(("all", ""), auto_run.decide(
            "  Type all to accept all 66, or Enter to review each label: "))
        # A wide prompt of the label review shows in two lines.
        self.assertEqual(("all", ""), auto_run.decide(
            "or Enter to review each label:",
            "Type all to accept all 66, exact to accept the 12 exact ones,"))
        self.assertEqual(("a", ""), auto_run.decide(
            "  hh.dta / age: [a]ccept, [e]dit, [r]eject, or Enter to defer: "))

    def test_no_agent_and_no_chat_opens(self):
        for prompt in (blocks.AGENT_PROMPT,
                       "  Spawn the doc-check agent? (y/n): "):
            self.assertEqual(("", ""), auto_run.decide(prompt), prompt)

    def test_the_data_exports_get_no_yes(self):
        self.assertEqual(("", ""), auto_run.decide(
            "Type yes to include them (Enter skips):"))

    def test_a_real_choice_gets_enter_and_is_a_point(self):
        for prompt in (rb.MOVE_PROMPT,
                       "Type what to keep (3, 1 3, 2 3 or 1 2 3):",
                       "Write the ReadMe now? I ask three short questions. "
                       "(y / Enter):",
                       "  Waive it, open the agent, or leave it? "
                       "(w / a / Enter): "):
            given, needs = auto_run.decide(prompt, "The question.")
            self.assertEqual("", given, prompt)
            self.assertTrue(needs, prompt)

    def test_an_unknown_question_gets_the_end_of_input(self):
        given, needs = auto_run.decide("Choose 1, 2 or 3:")
        self.assertIsNone(given)
        self.assertIn("Choose 1, 2 or 3:", needs)

    def test_the_door_of_doc_review_prints_the_answer_and_never_waits(self):
        out = io.StringIO()
        with keyboard_kept(), contextlib.redirect_stdout(out), \
                mock.patch("builtins.input",
                           side_effect=AssertionError("no read")):
            auto_run.start()
            self.assertEqual("yes", auto_run.typed("  Copy them now? (y/n): "))
            self.assertEqual("", auto_run.typed(
                "  Waive it, open the agent, or leave it? (w / a / Enter): "))
            with self.assertRaises(EOFError):
                auto_run.typed("  Choose 1, 2 or 3: ")
            self.assertEqual(2, len(auto_run.points()))
        self.assertIn("  Copy them now? (y/n): yes (--auto)", out.getvalue())

    def test_a_run_with_no_auto_reads_the_keyboard(self):
        self.assertFalse(auto_run.on())
        out = io.StringIO()
        script = sf.Script(["no"], out)
        view = blocks.Blocks(prep_screen.modules()[1].Screen(out), ask=script)
        self.assertEqual("no", view.prompt(rb.CONVERT_PROMPT))
        self.assertEqual(1, len(script.prompts))
        self.assertNotIn("--auto", out.getvalue())

    def test_a_point_counts_one_time_and_gives_the_exit_code(self):
        with keyboard_kept():
            auto_run.start()
            auto_run.answer("Type what to keep (3, 1 3, 2 3 or 1 2 3):")
            auto_run.answer("Type what to keep (3, 1 3, 2 3 or 1 2 3):")
            self.assertEqual(1, len(auto_run.points()))
            lines: list[str] = []
            self.assertEqual(auto_run.EXIT_NEEDS_PERSON,
                             auto_run.show_end(lines.append))
            self.assertIn(auto_run.HEADING, lines)
        with keyboard_kept():
            auto_run.start()
            lines = []
            self.assertEqual(0, auto_run.show_end(lines.append))
            self.assertNotIn(auto_run.HEADING, lines)

    def test_the_log_names_the_flag_and_not_a_person(self):
        with tempfile.TemporaryDirectory() as tmp, keyboard_kept():
            log = runlog.RunLog(Path(tmp), "data", "S")
            by_hand = log.record("consent", actor="person", answer="yes",
                                 question="q")
            auto_run.start()
            by_flag = log.record("consent", actor="person", answer="yes",
                                 question="q")
        self.assertEqual("person", by_hand["actor"])
        self.assertNotIn("how", by_hand)
        self.assertEqual("flag", by_flag["actor"])
        self.assertEqual("--auto was given", by_flag["how"])


@unittest.skipUnless(sf.stata_exe(), "needs Stata (GLD_STATA_EXE)")
class TestReadinessAuto(unittest.TestCase):
    """The messy survey: income.csv to convert, two documents to file,
    one memo that needs a person, and two copies of one .dta."""

    @classmethod
    def setUpClass(cls):
        cls.case = unittest.TestCase()
        cls.screen, cls.script, cls.survey, cls.code, _ = readiness(
            cls.case, "messy", "--auto")

    @classmethod
    def tearDownClass(cls):
        cls.case.doCleanups()

    def test_no_question_waits_and_the_run_ends(self):
        # A read of the input would show its prompt here.
        self.assertEqual([], self.script.prompts, self.screen)
        self.assertIn("for harmonization-prep", self.screen)
        self.assertNotIn(blocks.BACK_HINT, self.screen)

    def test_the_start_block_lists_the_paid_steps_before_the_first_step(self):
        self.assertRegex(self.screen, r"AUTO\s+--auto is the consent for each "
                                      r"step of this run\.")
        self.assertIn("- the document check: 1 to 6 model calls for each "
                      "document", self.screen)
        self.assertIn("- the document map: 1 to 3 model calls for each "
                      "group of pages, 60 at most.", self.screen)
        self.assertLess(self.screen.index("\nAUTO"),
                        self.screen.index("\nDATA"))

    def test_the_conversion_ran(self):
        self.assertIn("Type yes to convert (Enter skips): yes (--auto)",
                      self.screen)
        self.assertTrue((master(self.survey) / "Data" / "Stata"
                         / "income.dta").is_file(), self.screen)
        # The source stays: no question moved it.
        self.assertTrue((master(self.survey) / "Data" / "Original"
                         / "income.csv").is_file())
        self.assertNotIn(rb.MOVE_PROMPT, self.screen)

    def test_the_paid_document_check_ran_and_filed_the_documents(self):
        self.assertIn("Type yes to run it (Enter skips): yes (--auto)",
                      self.screen)
        work = next(self.survey.glob("*_A_GLD")) / "Work"
        table = (work / "harmonization-readiness" / "docreview"
                 / "review_table.csv")
        self.assertTrue(table.is_file(), self.screen)
        # The step started: the fixture classifier, which stands in for
        # the model, got the three documents at the top of Doc.
        self.assertIn("3 documents to classify", self.screen)
        self.assertRegex(self.screen, r"classifier\s+fixture answers, no "
                                      r"model was called")
        self.assertRegex(self.screen, r"to file\s+2")
        doc = master(self.survey) / "Doc"
        self.assertEqual([], [path.name for path in doc.glob("*.pdf")
                              if path.name != "memo.pdf"], self.screen)
        self.assertTrue(list((doc / "Questionnaires").glob("MSY_*.pdf")))
        self.assertRegex(self.screen, r"File \d\? \(y/n\): yes \(--auto\)")

    def test_no_agent_and_no_chat_opens(self):
        self.assertEqual([], self.script.refused)
        self.assertNotIn("\nCHAT", self.screen)
        self.assertNotIn("data agent", self.screen)
        # doc-review asks its agent question, and --auto does not open it.
        for line in self.screen.splitlines():
            if blocks.AGENT_PROMPT in line:
                self.assertIn(auto_run.SHOWN_ENTER, line)

    def test_a_point_for_a_person_is_on_the_list_with_the_exit_code(self):
        self.assertIn("NOT READY for harmonization-prep", self.screen)
        tail = self.screen[self.screen.index(auto_run.HEADING):]
        self.assertIn("The verdict is NOT READY. The open items above need "
                      "a person.", tail)
        self.assertIn("The exit code is 4.", tail)
        self.assertEqual(auto_run.EXIT_NEEDS_PERSON, self.code)

    def test_the_log_says_that_the_flag_answered(self):
        work = next(self.survey.glob("*_A_GLD")) / "Work"
        rows = [row for row in runlog.read_entries(
            work / "harmonization-readiness" / "metadata" / "data_log.jsonl")
            if row.get("kind") == "consent"]
        self.assertTrue(rows)
        self.assertEqual({"flag"}, {row.get("actor") for row in rows})


class TestReadinessEndsOnAnError(unittest.TestCase):
    def test_the_file_of_the_points_goes_away(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        survey = sf.clean_survey(root)
        seen: dict[str, Path] = {}

        def stop(*args, **kwargs):
            seen["file"] = Path(os.environ[auto_run.ENV_POINTS])
            self.assertTrue(seen["file"].exists())
            raise RuntimeError("an invented error")

        # keyboard_kept removes the file too, so this test puts the
        # input stream and the marks back by hand.
        stream = sys.stdin
        with mock.patch.dict(os.environ), \
                sf.readiness_run([], responses={}, root=root), \
                mock.patch.object(rb, "run_blocks", side_effect=stop):
            os.environ.pop(auto_run.ENV, None)
            os.environ.pop(auto_run.ENV_POINTS, None)
            sys.argv = ["run_readiness.py", str(survey), "--auto",
                        "--sign-in", "desktop"]
            try:
                with self.assertRaises(RuntimeError):
                    run_readiness.main()
                self.assertFalse(seen["file"].exists())
                self.assertNotIn(auto_run.ENV_POINTS, os.environ)
            finally:
                sys.stdin = stream


@unittest.skipUnless(sf.stata_exe(), "needs Stata (GLD_STATA_EXE)")
class TestReadinessNoFlagsWin(unittest.TestCase):
    def test_no_docs_and_no_convert_win_and_the_block_says_so(self):
        screen, script, survey, code, _ = readiness(
            self, "messy", "--auto", "--no-docs", "--no-convert")
        self.assertEqual([], script.prompts, screen)
        self.assertIn("You gave --no-docs, so the document check and the "
                      "document map do not run.", screen)
        self.assertIn("You gave --no-convert, so the run converts nothing.",
                      screen)
        self.assertIn("This run can start no paid step.", screen)
        self.assertNotIn("- the document check", screen)
        self.assertFalse((master(survey) / "Data" / "Stata"
                          / "income.dta").exists())
        work = next(survey.glob("*_A_GLD")) / "Work"
        self.assertFalse((work / "harmonization-readiness" / "docreview"
                          / "review_table.csv").exists())
        self.assertNotIn("(--auto)", screen.split("\nDATA", 1)[1])
        self.assertEqual(auto_run.EXIT_NEEDS_PERSON, code)

    def test_no_docs_has_its_line_also_with_no_model_connection(self):
        import argparse  # noqa: PLC0415

        lines: list[str] = []
        view = mock.Mock()
        view.label.side_effect = lambda name, text: lines.append(text)
        view.line.side_effect = lambda text, **_: lines.append(text)
        run = mock.Mock(view=view, args=argparse.Namespace(
            docs_live=False, convert=None))
        rb.auto_start(run, None, None)
        self.assertIn("There is no model connection, so no paid step runs.",
                      lines)
        self.assertIn("You gave --no-docs, so the document check and the "
                      "document map do not run.", lines)
        self.assertIn("This run can start no paid step.", lines)

    def test_the_conversion_writes_the_same_files_as_a_typed_yes(self):
        import pandas as pd  # noqa: PLC0415

        def files(survey: Path) -> list[str]:
            base = master(survey)
            return sorted(str(path.relative_to(base))
                          for folder in ("Data", "Programs")
                          for path in (base / folder).rglob("*")
                          if path.is_file())

        typed_screen, typed, by_hand, _, _ = readiness(
            self, "messy", "--no-docs", answers=["yes"])
        self.assertEqual(rb.CONVERT_PROMPT, typed.prompts[0], typed_screen)
        _, script, by_flag, _, _ = readiness(self, "messy", "--auto",
                                             "--no-docs")
        self.assertEqual([], script.prompts)
        self.assertEqual(files(by_hand), files(by_flag))
        self.assertIn(str(Path("Data") / "Stata" / "income.dta"),
                      files(by_flag))
        one = pd.read_stata(master(by_hand) / "Data" / "Stata" / "income.dta")
        two = pd.read_stata(master(by_flag) / "Data" / "Stata" / "income.dta")
        pd.testing.assert_frame_equal(one, two)


class TestReadinessAutoMap(unittest.TestCase):
    """The clean survey: every document is filed, and one questionnaire
    has no map. The paid map step runs with no question."""

    def test_the_paid_map_step_starts_and_the_run_is_ready(self):
        adapter = docmap_fakes.scripted_adapter([{"documents": [
            {"file": FORM, "summary": "A household form.", "sections": {}}]}])
        screen, script, _, code, built = readiness(
            self, "clean", "--auto", map_adapter=adapter)
        self.assertEqual([], script.prompts, screen)
        self.assertEqual(1, len(built), screen)
        self.assertEqual(1, len(adapter.scripted.requests))
        self.assertIn("1 of 1 documents mapped", screen)
        self.assertIn("READY for harmonization-prep", screen)
        self.assertIn("--auto: no point needs a person.", screen)
        self.assertNotIn(auto_run.HEADING, screen)
        self.assertEqual(0, code)
        self.assertEqual([], script.refused)


def prep_auto(survey: Path, exe: str, *flags, patches=()) -> dict:
    """harmonization-prep on the THA survey with the fakes of the block
    tests, and a count of each fake model step."""
    counts = {"classification": 0, "keys": 0, "labels": 0}

    def adapter(which):
        counts["classification"] += 1
        return prep_run.ThaAdapter()

    def runner(provider, tools, dispatch):
        counts["keys"] += 1
        return prep_run.greedy_runner(provider, tools, dispatch)

    def proposals(*args, **kwargs):
        counts["labels"] += 1
        return tpq.fake_proposals(*args, **kwargs)

    out = io.StringIO()
    script = sf.Script([], out)
    with keyboard_kept(), contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.dict(os.environ, tpb.HAND))
        stack.enter_context(mock.patch.object(prep, "ensure_dependencies"))
        stack.enter_context(mock.patch.object(
            prep, "detect_model_backend", return_value="wb_gateway"))
        stack.enter_context(mock.patch.object(dc, "build_adapter",
                                              side_effect=adapter))
        stack.enter_context(mock.patch.object(key_agent, "build_runner",
                                              side_effect=runner))
        stack.enter_context(mock.patch.object(
            stata_exec, "find_stata_exe", return_value=exe))
        stack.enter_context(mock.patch.object(
            propose_from_documents, "build_adapter", return_value=object()))
        stack.enter_context(mock.patch.object(
            propose_from_documents, "run", side_effect=proposals))
        stack.enter_context(mock.patch.object(prep_screen, "read_line",
                                              side_effect=script))
        stack.enter_context(mock.patch("builtins.input", side_effect=script))
        for patch in patches:
            stack.enter_context(patch)
        stack.enter_context(mock.patch.object(
            prep, "build_chat_command",
            side_effect=AssertionError("no agent opens")))
        stack.enter_context(contextlib.redirect_stdout(out))
        code = prep.main([str(survey), "--no-install", "--no-short-paths",
                          *flags])
    return {"code": code, "screen": sf.visible(out.getvalue()),
            "prompts": script.prompts, "counts": counts}


class TestPrepAuto(tpb.ThaCase):
    def test_each_step_runs_and_no_question_waits(self):
        ran = prep_auto(self.survey, self.exe, "--auto")
        shown = ran["screen"]
        self.assertEqual([], ran["prompts"], shown)
        for label in ("AUTO", "READINESS", "PROFILE", "LABELS", "DATASETS",
                      "KEYS", "ASSEMBLY"):
            self.assertIn("\n" + label.ljust(12), shown, label)
        self.assertLess(shown.index("\nAUTO"), shown.index("\nREADINESS"))
        self.assertIn("Type yes to build it (Enter skips): yes (--auto)",
                      shown)
        self.assertIn("Type yes to add labels (Enter skips): yes (--auto)",
                      shown)
        self.assertTrue(list(self.prep.rglob("*_harmonizer_workbook.xlsx")))
        # Each paid step started, with the fake of its model.
        self.assertEqual(1, ran["counts"]["classification"], shown)
        self.assertEqual(1, ran["counts"]["keys"], shown)
        self.assertGreaterEqual(ran["counts"]["labels"], 1, shown)
        self.assertNotIn("\nAGENT", shown)
        self.assertNotIn(blocks.AGENT_PROMPT, shown)
        self.assertNotIn(blocks.BACK_HINT, shown)

    def test_the_start_block_lists_each_paid_step_with_its_limit(self):
        shown = prep_auto(self.survey, self.exe, "--auto")["screen"]
        block = shown[shown.index("\nAUTO"):shown.index("\nREADINESS")]
        self.assertIn("--auto is the consent for each step of this run.",
                      block)
        for text in ("- the document check again, only when its last record "
                     "is not clean: 1 to 6 model calls",
                     "- the labels from the documents: batches of 20 "
                     "variables at most. The step stops after 3 failed "
                     "batches in a row. When the step lists no document "
                     "in Doc/Questionnaires and Doc/Technical, the label "
                     "proposals run in its place: 300 model calls at most.",
                     "- the dataset classification: 1 model call, or 6 at "
                     "most with retries.",
                     "- the search for the unique IDs and the joins: at most "
                     "34 model calls for each dataset, and 24 more for each "
                     "join.",
                     "- the duplicates: at most 32 model calls for each "
                     "dataset that keeps duplicates."):
            self.assertIn(text, " ".join(block.split()), text)
        self.assertIn("is not sent to the model", " ".join(block.split()))
        self.assertNotIn("no total request limit", " ".join(block.split()))

    def test_the_limit_of_the_label_proposals_is_the_limit_of_the_adapter(
            self):
        limit = prep._proposal_call_limit()
        import classifier_config  # noqa: PLC0415

        self.assertEqual(
            classifier_config.default_config().cost.max_total_model_calls,
            limit)
        self.assertEqual(300, limit)

    def test_the_keep_rule_is_a_point_with_the_exit_code(self):
        ran = prep_auto(self.survey, self.exe, "--auto")
        shown = ran["screen"]
        self.assertIn("Type what to keep (3, 1 3, 2 3 or 1 2 3): "
                      + auto_run.SHOWN_ENTER, shown)
        tail = shown[shown.index(auto_run.HEADING):]
        self.assertIn("The assembly needs the keep rule of a merge", tail)
        self.assertEqual(auto_run.EXIT_NEEDS_PERSON, ran["code"], shown)
        # No rule was taken for the person, so Stata saved no dataset.
        self.assertFalse((self.prep / "assembly" / "assembled.dta").exists())

    def test_a_no_flag_wins_and_the_block_says_so(self):
        ran = prep_auto(self.survey, self.exe, "--auto", "--no-labels",
                        "--no-assemble")
        shown = ran["screen"]
        self.assertEqual([], ran["prompts"], shown)
        self.assertIn("You gave --no-labels, so that step does not run.",
                      shown)
        self.assertIn("You gave --no-assemble, so that step does not run.",
                      shown)
        self.assertNotIn("- the labels from the documents", shown)
        self.assertNotIn("- the search for the unique IDs", shown)
        self.assertEqual(0, ran["counts"]["labels"])
        self.assertEqual(0, ran["counts"]["keys"])
        self.assertEqual(1, ran["counts"]["classification"])
        self.assertNotIn("Type what to keep", shown)

    def test_a_not_ready_verdict_alone_is_a_point_with_the_exit_code(self):
        # No step fails and no question needs a choice here. The verdict
        # is NOT READY, so the exit code is not 0.
        ran = prep_auto(self.survey, self.exe, "--auto", "--no-labels",
                        "--no-assemble")
        shown = ran["screen"]
        self.assertEqual([], ran["prompts"], shown)
        self.assertIn("NOT READY for harmonization", shown)
        self.assertNotIn("--auto: no point needs a person.", shown)
        tail = shown[shown.index(auto_run.HEADING):]
        self.assertEqual(
            ["  1  The verdict is NOT READY. The open items above need a "
             "person.", "  The exit code is 4."],
            [line.rstrip() for line in tail.splitlines()[1:] if line.strip()])
        self.assertEqual(auto_run.EXIT_NEEDS_PERSON, ran["code"], shown)

    def test_a_ready_verdict_with_no_point_gives_exit_code_0(self):
        lines: list[str] = []
        view = mock.Mock(stops=[], verdict_ready=True)
        view.b.emit.side_effect = lines.append
        with keyboard_kept(), mock.patch.object(prep, "_PREP_BOARD", []):
            auto_run.start()
            self.assertEqual(0, prep._auto_end(0, view))
        self.assertIn("  --auto: no point needs a person.", lines)
        self.assertNotIn(auto_run.HEADING, lines)

    def test_a_gate_stop_is_a_point_and_nothing_waits(self):
        survey = tpb.stopped_survey(self.root / "early")
        ran = prep_auto(survey, self.exe, "--auto")
        self.assertEqual([], ran["prompts"], ran["screen"])
        self.assertIn("NOT READY", ran["screen"])
        tail = ran["screen"][ran["screen"].index(auto_run.HEADING):]
        self.assertIn("Readiness has not cleared THA_2004_LFS.", tail)
        self.assertEqual(auto_run.EXIT_NEEDS_PERSON, ran["code"])
        self.assertEqual(0, ran["counts"]["classification"])

    def test_a_step_that_fails_is_a_point_and_the_run_goes_on(self):
        adapter = mock.Mock()
        adapter.classify.side_effect = RuntimeError("classification "
                                                    "unavailable")
        ran = prep_auto(self.survey, self.exe, "--auto", patches=[
            mock.patch.object(dc, "build_adapter", return_value=adapter)])
        shown = ran["screen"]
        self.assertEqual([], ran["prompts"], shown)
        # The run goes to its end: the verdict, then the list.
        self.assertIn("NOT READY for harmonization", shown)
        tail = shown[shown.index(auto_run.HEADING):]
        self.assertIn("dataset classification: the model call failed", tail)
        self.assertEqual(auto_run.EXIT_NEEDS_PERSON, ran["code"])
        self.assertEqual(0, ran["counts"]["keys"])

    def test_the_prep_log_says_that_the_flag_answered(self):
        prep_auto(self.survey, self.exe, "--auto")
        rows = [row for row in self.log_rows()
                if row.get("kind") in ("consent", "answer")]
        self.assertTrue(rows)
        self.assertEqual({"flag"}, {row.get("actor") for row in rows})
        self.assertEqual({"--auto was given"},
                         {row.get("how") for row in rows})

    def test_auto_and_chat_only_do_not_go_together(self):
        with self.assertRaises(SystemExit), \
                contextlib.redirect_stderr(io.StringIO()):
            prep.main([str(self.survey), "--auto", "--chat-only"])


class TestPrepAutoQuestions(unittest.TestCase):
    """The questions of prep that the THA run does not reach."""

    def view(self, out):
        with mock.patch.dict(os.environ, tpb.HAND):
            return prep_screen.PilotView(
                Path("S"), Path("S/Work/p"), stream=out,
                ask=mock.Mock(side_effect=AssertionError("no read")))

    def test_the_data_exports_are_left_out_with_one_line(self):
        note = mock.Mock(ref="Doc/Technical/rows.csv",
                         detail="it has 400 rows and 12 columns",
                         folder="Technical")
        sources = mock.Mock(flagged=[note], left_out=[note])
        out = io.StringIO()
        with keyboard_kept(), tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(prep, "_label_sources",
                                  side_effect=AssertionError("not included")):
            auto_run.start()
            view = self.view(out)
            view.open("LABELS")
            kept = prep._ask_about_exports(
                Path(tmp), Path(tmp), Path(tmp) / "book.xlsx", sources,
                lambda by_hand, pilot: view.flag(pilot), view)
            self.assertEqual([], auto_run.points())
        shown = " ".join(sf.visible(out.getvalue()).split())
        self.assertIs(sources, kept)
        self.assertIn("Type yes to include them (Enter skips): "
                      + auto_run.SHOWN_ENTER, shown)
        self.assertIn("--auto left out rows.csv: a file that looks like a "
                      "data export is not sent to the model. To include it, "
                      "run harmonization-prep without --auto and answer yes.",
                      shown)

    def test_by_hand_the_exports_line_of_auto_does_not_print(self):
        note = mock.Mock(ref="Doc/Technical/rows.csv", detail="d",
                         folder="Technical")
        sources = mock.Mock(flagged=[note], left_out=[note])
        out = io.StringIO()
        with mock.patch.dict(os.environ, tpb.HAND), \
                tempfile.TemporaryDirectory() as tmp:
            view = prep_screen.PilotView(Path("S"), Path("S/Work/p"),
                                         stream=out, ask=sf.Script(["no"]))
            view.open("LABELS")
            prep._ask_about_exports(
                Path(tmp), Path(tmp), Path(tmp) / "book.xlsx", sources,
                lambda by_hand, pilot: view.flag(pilot), view)
        self.assertNotIn("--auto", out.getvalue())

    def test_the_label_choice_gets_all_and_the_write_gets_yes(self):
        out = io.StringIO()
        groups = [{"dataset": "hh.dta", "items": [
            {"n": 1, "variable": "age", "label": "Age", "word": "sure"},
            {"n": 2, "variable": "sex", "label": "Sex", "word": "unsure"}]}]
        with keyboard_kept():
            auto_run.start()
            view = self.view(out)
            view.open("LABELS")
            picked = view.label_groups(groups, prep.read_group_choice)
            written = view.write_question(2)
        self.assertEqual([(groups[0], {1, 2})], picked)
        self.assertEqual((True, "confirmed"), written)


class TestTheMailbox(unittest.TestCase):
    """--auto spends and changes files, so a request cannot carry it. The
    consent rule of the mailbox stays as it is."""

    def test_the_watcher_admits_no_auto_flag(self):
        import watch_and_run  # noqa: PLC0415

        for command in ("harmonization-readiness", "harmonization-prep"):
            allowed = watch_and_run._allowed_flags({
                "command": command, "billable_ok": ["labels"],
                "file_changes_ok": ["fresh-workbook",
                                    "apply-proposed-labels"]})
            self.assertNotIn("--auto", allowed, command)


if __name__ == "__main__":
    unittest.main()



class TheMarkAloneTests(unittest.TestCase):
    """Only the flag --auto starts an automatic run (Added 2026-11-12). A
    mark that is left in the environment answers no question."""

    def test_readiness_with_the_mark_and_no_flag_asks_the_person(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        survey = sf.messy_survey(root, readme=True)
        with keyboard_kept(), \
                mock.patch.dict(os.environ, {"GLD_ATTACH_MAX_PAGES": "0",
                                             auto_run.ENV: "1"}), \
                sf.readiness_run([], responses=sf.MSY_RESPONSES,
                                 root=root) as (out, script):
            sys.argv = ["run_readiness.py", str(survey), "--sign-in", "desktop"]
            try:
                run_readiness.main()
            except SystemExit:
                pass
            self.assertFalse(auto_run.on())
        screen = sf.visible(out.getvalue())
        # The person gets the questions, and no line carries the mark of an
        # automatic answer or the block of an automatic run.
        self.assertTrue(script.prompts)
        self.assertNotIn("(--auto)", screen)
        self.assertNotIn("POINTS FOR A PERSON", screen)

    def test_prep_drops_the_mark_before_its_first_step(self):
        text = Path(prep.__file__).read_text(encoding="utf-8")
        parse = text.index("args = parser.parse_args(argv)")
        drop = text.index("os.environ.pop(auto_run.ENV, None)", parse)
        self.assertLess(drop - parse, 500)
        self.assertIn("if not args.auto:", text[parse:drop])
