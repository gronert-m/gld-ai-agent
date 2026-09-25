"""The screens of the steps that the pilot starts (the mock, version 3).

Inside the pilot (GLD_PILOT=1) a step prints no consent block and no
developer echo: only its live lines and one result line. By hand a
step shows the consent screen of the mock and asks its own yes. The
plain form prints the same words with no color, no glyph and no
in-place update.

Every survey, file name, token count, time and reason in these tests
is invented. No test makes a model call or a network call.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmarks  # noqa: E402
import child_screen  # noqa: E402
import fidelity  # noqa: E402
import qindex_fakes as qfakes  # noqa: E402
import qindex_fixtures as qfixtures  # noqa: E402
import question_index as qi  # noqa: E402
import request_log  # noqa: E402
import section_agent  # noqa: E402
import theme  # noqa: E402
import variable_agent as va  # noqa: E402

# The environment of a child that a person runs by hand, and of one
# that the pilot starts. GLD_PLAIN and GLD_THEME are cleared, so a fake
# terminal gets the styled form.
HAND = {"GLD_PILOT": "", "GLD_PLAIN": "", "GLD_THEME": "", "GLD_TRY": "",
        "GLD_GLYPHS": ""}
PILOT = {**HAND, "GLD_PILOT": "1"}


class Tty(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:
        return True


def env(values: dict[str, str]):
    return mock.patch.dict(os.environ, values)


def captured(fn, *args, stream=None, **kwargs):
    """Run ``fn`` with stdout captured. Returns (result, text)."""
    out = stream if stream is not None else io.StringIO()
    with contextlib.redirect_stdout(out):
        result = fn(*args, **kwargs)
    return result, out.getvalue()


def lines_of(text: str) -> list[str]:
    return [line for line in text.split("\n") if line.strip()]


# ---------------------------------------------------------------------------
# the shared pieces
# ---------------------------------------------------------------------------


class TestTheScreen(unittest.TestCase):
    def test_a_plain_mark_uses_the_word_and_parentheses(self):
        said: list[str] = []
        screen = child_screen.Screen(say=said.append)
        screen.mark("done", "survey sources: 8 of 23 in the data",
                    detail=["3:02", "9 model calls"])
        self.assertEqual(["ok    survey sources: 8 of 23 in the data "
                          "(3:02, 9 model calls)"], said)

    def test_a_styled_mark_paints_the_glyph_and_dims_the_detail(self):
        out = Tty()
        with env(HAND):
            screen = child_screen.Screen(out)
            screen.mark("done", "weight", detail=["0:41"])
        text = out.getvalue()
        self.assertIn("\x1b[32m✓\x1b[0m weight", text)
        self.assertIn("\x1b[2m· 0:41\x1b[0m", text)

    def test_inside_the_pilot_a_plain_line_starts_with_the_clock(self):
        out = io.StringIO()
        with env(PILOT):
            screen = child_screen.Screen(out, clock=lambda: "14:02:11")
            screen.mark("done", "call 1 of 5")
        self.assertEqual("14:02:11 ok    call 1 of 5\n", out.getvalue())

    def test_by_hand_a_plain_line_has_no_clock(self):
        out = io.StringIO()
        with env(HAND):
            screen = child_screen.Screen(out, clock=lambda: "14:02:11")
            screen.mark("done", "call 1 of 5")
        self.assertEqual("ok    call 1 of 5\n", out.getvalue())

    def test_a_missing_number_is_left_out_of_the_cost(self):
        self.assertEqual(["0:38"], child_screen.cost_parts(38))
        self.assertEqual(["0:38", "4 model calls"],
                         child_screen.cost_parts(38, 4, None))
        # 0 tokens mean that the transport said nothing.
        self.assertEqual(["0:38", "1 model call"],
                         child_screen.cost_parts(38, 1, 0))
        self.assertEqual(["0:38", "4 model calls", "12,345 tokens"],
                         child_screen.cost_parts(38, 4, 12345))

    def test_the_box_is_yellow_and_the_plain_box_is_a_rule(self):
        out = Tty()
        with env(HAND):
            child_screen.Screen(out).box("encode the questionnaire",
                                         ["one", "two"])
        self.assertIn("\x1b[33m╭─ billable step: encode the questionnaire",
                      out.getvalue())
        said: list[str] = []
        child_screen.Screen(say=said.append).box("encode the questionnaire",
                                                 ["one"])
        self.assertIn("-- billable step: encode the questionnaire ", said[1])
        self.assertNotIn("\x1b", "".join(said))

    def test_enter_and_the_end_of_input_are_never_a_yes(self):
        screen = child_screen.Screen(say=lambda _line: None)
        self.assertEqual("", screen.ask("Type yes to run it (Enter "
                                        "skips): ", lambda _p: ""))

        def closed(_prompt):
            raise EOFError

        self.assertIsNone(screen.ask("Type yes: ", closed))
        self.assertFalse(child_screen.is_yes(""))
        self.assertFalse(child_screen.is_yes(None))
        self.assertTrue(child_screen.is_yes("yes"))


RECORD = {"status": "completed", "input_tokens": 1200, "output_tokens": 300,
          "tool_calls": ["try_block"], "outcomes": ["dispatched"],
          "arguments": {"stata_block": "gen secret_value = 42"},
          "text": "the model's words"}


class TestTheLiveLines(unittest.TestCase):
    def live(self, out, **kwargs):
        with env(HAND):
            screen = child_screen.Screen(out)
            return child_screen.Live(
                screen, lambda live: ["wage", live.action,
                                      f"call {max(live.calls, 1)}"],
                **kwargs)

    def test_the_plain_form_draws_nothing(self):
        out = io.StringIO()
        live = self.live(out).start()
        live.record(RECORD)
        live.redraw()
        live.finish()
        self.assertEqual("", out.getvalue())

    def test_a_terminal_gets_one_line_rewritten_in_place(self):
        out = Tty()
        live = self.live(out).start()
        live.record(RECORD)
        live.finish()
        text = out.getvalue()
        self.assertIn("\r\x1b[J", text)
        self.assertIn("testing Stata code", text)
        self.assertIn("call 1", text)
        # The live line never ends a line: finish removes it.
        self.assertNotIn("\n", text)
        self.assertTrue(text.endswith("\r\x1b[J"))

    def test_the_line_shows_tool_names_and_counts_only(self):
        out = Tty()
        live = self.live(out).start()
        live.record(RECORD)
        live.finish()
        self.assertNotIn("secret_value", out.getvalue())
        self.assertNotIn("the model's words", out.getvalue())

    def test_the_record_counts_calls_and_tokens(self):
        live = self.live(io.StringIO())
        live.record({"status": "completed", "tool_calls": []})
        self.assertEqual(1, live.calls)
        self.assertIsNone(live.tokens, "no token number, no invented one")
        self.assertEqual(child_screen.WAITING, live.action)
        live.record(RECORD)
        self.assertEqual(2, live.calls)
        self.assertEqual(1500, live.tokens)

    def test_follow_keeps_the_request_log_writing(self):
        written: list[dict] = []

        class Log:
            def write(self, record):
                written.append(record)

        watch = request_log.TurnWatch(silent_reason="stopped")
        watch.log = Log()
        live = self.live(io.StringIO())
        child_screen.follow(watch, live)
        watch.observe(RECORD)
        self.assertEqual(1, len(written))
        self.assertNotIn("arguments", written[0])
        self.assertEqual(1, live.calls)
        self.assertEqual("testing Stata code", live.action)

    def test_the_clock_starts_at_the_given_start_of_the_child(self):
        import time  # noqa: PLC0415

        live = self.live(io.StringIO(), started=time.monotonic() - 30)
        live.start()
        live.finish()
        # The start of the child, and not the start of the live line,
        # is the start of the clock.
        self.assertGreaterEqual(live.elapsed(), 30)

    def test_with_no_start_the_clock_starts_at_start(self):
        import time  # noqa: PLC0415

        live = self.live(io.StringIO())
        live.started = time.monotonic() - 30
        live.start()
        self.assertLess(live.elapsed(), 30)
        live.finish()

    def test_the_setup_words_change_when_the_model_starts(self):
        out = Tty()
        live = self.live(out, action=child_screen.SETUP).start()
        self.assertTrue(live.setup)
        self.assertIn("loading the survey data", out.getvalue())
        live.model_starts()
        self.assertFalse(live.setup)
        self.assertEqual(child_screen.WAITING, live.action)
        self.assertIn("waiting for the model", out.getvalue())
        live.finish()

    def test_a_line_above_the_live_line_keeps_the_live_line(self):
        out = Tty()
        live = self.live(out).start()
        live.screen.mark("flag", "The run refused answer 1: it holds no "
                                 "entry. The model tries again.")
        live.finish()
        text = out.getvalue()
        refused = text.index("The run refused answer 1")
        self.assertIn("\n", text[refused:])
        # The live line is drawn again after the permanent line.
        self.assertIn("▶", text[refused:])


class TestTheReasons(unittest.TestCase):
    def test_the_repeat_guard_names_the_action(self):
        self.assertEqual(
            "The model repeated the same step three times (testing Stata "
            "code).",
            child_screen.session_sentence(
                "the agent repeated the same call three times: try_block"))

    def test_a_setup_error_names_the_input_sentence(self):
        self.assertEqual(
            "The PDF of a questionnaire changed after the run encoded it. "
            "Encode it again by hand with --replace-index.",
            child_screen.session_sentence(
                "the variable run could not finish: ValueError: the "
                "questionnaire index is stale or unversioned; re-encode "
                "with --replace-index", variable="wage"))

    def test_an_unknown_setup_error_keeps_its_text(self):
        self.assertEqual(
            "The session of wage stopped with an error: the disk is full",
            child_screen.session_sentence(
                "the variable run could not finish: OSError: the disk is "
                "full", variable="wage"))

    def test_the_gate_refusal_asks_for_the_decision(self):
        self.assertIn("It needs your decision on weight or lstatus.",
                      child_screen.input_sentence(
                          "the section-agent preflight refused: weight and "
                          "lstatus must both be assessed before variable "
                          "coding"))

    def test_a_missing_team_name_reads_the_sentence_of_the_mock(self):
        import wb_auth  # noqa: PLC0415

        for reason in (
                "the variable run could not finish: CompanyAuthError: "
                + wb_auth.NO_TEAM_SENTENCE,
                "candidate run failed: CompanyAuthError: "
                + wb_auth.NO_TEAM_SENTENCE):
            self.assertEqual(child_screen.NO_CONNECTION,
                             child_screen.session_sentence(reason))
        self.assertEqual("The model connection is not set up on this "
                         "machine. Run harmonization-readiness --configure.",
                         child_screen.NO_CONNECTION)

    def test_an_unknown_reason_answers_none(self):
        self.assertIsNone(child_screen.session_sentence("something new"))
        self.assertIsNone(child_screen.input_sentence("something new"))


class TestCtrlC(unittest.TestCase):
    def test_ctrl_c_exits_130_and_prints_nothing(self):
        def main():
            raise KeyboardInterrupt

        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                self.assertRaises(SystemExit) as caught:
            child_screen.guarded(main)
        self.assertEqual(130, caught.exception.code)
        self.assertEqual("", out.getvalue())

    def test_a_normal_main_passes_its_answer(self):
        self.assertEqual(7, child_screen.guarded(lambda: 7))


# ---------------------------------------------------------------------------
# the questionnaire encoder
# ---------------------------------------------------------------------------


class _Usage:
    input_tokens = 5000
    output_tokens = 800


class EncoderCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / qfixtures.SURVEY
        self.document = (self.survey / "Doc" / "Questionnaires"
                         / qfixtures.DOCUMENT_NAME)
        qfixtures.build_pdf(self.document)
        self.receipts = (self.survey / "Work" / qi.HARMONIZATION_DIRNAME
                         / qi.ENCODE_DIRNAME / qi.RECEIPTS_NAME)

    def encode(self, values, *, adapter=None, stream=None, **kwargs):
        result_holder = {}

        def run():
            result = qi.run_step(self.survey, document=self.document,
                                 encode_flag=True,
                                 adapter=adapter or qfakes.FakeAdapter(
                                     [qfakes.FakeResult(
                                         qfixtures.answer_all_pages())]),
                                 **kwargs)
            qi.result_lines(result, child_screen.Screen())
            result_holder["result"] = result

        with env(values):
            _, text = captured(run, stream=stream)
        return result_holder["result"], text


class TestTheEncoderScreens(EncoderCase):
    def test_inside_the_pilot_it_prints_no_box_and_one_result_line(self):
        result, text = self.encode(PILOT)
        self.assertEqual("encoded", result["status"])
        self.assertNotIn("billable step", text)
        self.assertNotIn("Now running", text, "the pilot prints that line")
        self.assertNotIn("json can be found", text,
                         "the pilot prints the json line")
        shown = lines_of(text)
        # One plain line per model call, then the one result line.
        self.assertEqual(2, len(shown), text)
        self.assertRegex(shown[0], r"^\d\d:\d\d:\d\d ok    call 1 of 1: "
                                   r"pages 1-3 of 3 read \(3 of 3, 100%\)$")
        # The mock (5.1): the counts with the one plural helper, the
        # separator of the plain form and no final period, then the cost.
        self.assertRegex(shown[1], r"^\d\d:\d\d:\d\d ok    3 of 3 pages "
                                   r"read, 4 questions, 1 marked "
                                   r"unsure \(\d:\d\d, 1 model call\)$")

    def test_by_hand_it_shows_the_box_and_the_owner_lines(self):
        result, text = self.encode(HAND)
        self.assertIn("billable step: encode the questionnaire", text)
        self.assertIn("Output: " + str(Path("Work/harmonization/"
                                            "question_index")), text)
        self.assertIn("You gave --encode", text)
        self.assertIn('Now running questionnaire text encoding for '
                      f'"{qfixtures.DOCUMENT_NAME}"...', text)
        self.assertIn("3 of 3 pages read, 4 questions, 1 marked "
                      "unsure (", text)
        self.assertNotIn("page(s)", text)
        self.assertNotIn("unsure.", text)
        self.assertIn("The questionnaire json can be found here: "
                      f"{result['index_path']}", text)

    def test_the_plain_form_has_no_in_place_update(self):
        _, text = self.encode(PILOT)
        self.assertNotIn("\r", text)
        self.assertNotIn("\x1b", text)

    def test_a_terminal_gets_the_live_lines_of_the_pilot(self):
        with mock.patch.dict(os.environ, {"GLD_RUN_STARTED":
                                          "2026-09-24T10:00:00+00:00"}):
            _, text = self.encode(PILOT, stream=Tty())
        self.assertIn("pages read (", text)
        self.assertIn("call 1 of 1", text)
        self.assertIn("run ", text, "live line 1 is the run line")
        self.assertIn("\x1b[1A", text, "two live lines")
        # The styled line of the mock (5.1): the dim separator between
        # the counts, the unsure count in yellow, no final period, and
        # the dim cost detail after it.
        self.assertIn("\x1b[32m✓\x1b[0m 3 of 3 pages read \x1b[2m·\x1b[0m "
                      "4 questions \x1b[2m·\x1b[0m "
                      + theme.paint("y", "1 marked unsure")
                      + " \x1b[2m· ", text)
        self.assertNotIn("unsure. ·", text)

    def test_usage_numbers_reach_the_receipt_and_the_result_line(self):
        answer = qfakes.FakeResult(qfixtures.answer_all_pages())
        answer.usage = _Usage()
        result, text = self.encode(PILOT, adapter=qfakes.FakeAdapter(
            [answer]))
        receipt = json.loads(self.receipts.read_text(
            encoding="utf-8").splitlines()[0])
        self.assertEqual({"input_tokens": 5000, "output_tokens": 800},
                         receipt["usage"])
        self.assertEqual(1, receipt["model_calls"])
        self.assertEqual(5800, result["tokens"])
        self.assertIn("5,800 tokens", text)

    def test_no_usage_leaves_the_tokens_out(self):
        result, text = self.encode(PILOT)
        receipt = json.loads(self.receipts.read_text(
            encoding="utf-8").splitlines()[0])
        self.assertNotIn("usage", receipt)
        self.assertIsNone(result["tokens"])
        self.assertNotIn("token", text)

    def test_a_stopped_encoding_names_the_pages_that_failed(self):
        adapter = qfakes.FakeAdapter([
            qfakes.FakeResult(qfixtures.answer_pages_1_2()),
            RuntimeError("the gateway answered 503")])
        result, text = self.encode(HAND, adapter=adapter, per_call=2)
        self.assertEqual("stopped", result["status"])
        self.assertIn(f'FAIL  The model call for pages 3 of '
                      f'"{qfixtures.DOCUMENT_NAME}" failed 3 times.', text)
        self.assertIn("The error: the gateway answered 503", text)
        self.assertIn("The run saved pages 1-2. The next run sends pages 3 "
                      "only.", text)
        # A transport failure leaves the count of model calls unknown.
        self.assertIsNone(result["model_calls"])

    def test_inside_the_pilot_the_stop_block_names_the_saved_pages(self):
        adapter = qfakes.FakeAdapter([
            qfakes.FakeResult(qfixtures.answer_pages_1_2()),
            RuntimeError("the gateway answered 503")])
        _, text = self.encode(PILOT, adapter=adapter, per_call=2)
        self.assertIn("failed 3 times.", text)
        self.assertNotIn("The run saved pages", text)

    def test_enter_at_the_box_makes_no_call(self):
        adapter = qfakes.FakeAdapter([])
        prompts: list[str] = []

        def enter(prompt):
            prompts.append(prompt)
            return ""

        with env(HAND):
            result, text = captured(
                qi.run_step, self.survey, document=self.document,
                encode_flag=None, adapter=adapter, ask=enter)
        self.assertEqual("declined", result["status"])
        self.assertEqual(0, adapter.calls)
        self.assertEqual(["Type yes to run it (Enter skips): "], prompts)
        self.assertIn("billable step: encode the questionnaire", text)
        self.assertNotIn("Now running", text)

    def test_a_typed_yes_runs(self):
        adapter = qfakes.FakeAdapter(
            [qfakes.FakeResult(qfixtures.answer_all_pages())])
        with env(HAND):
            result, text = captured(
                qi.run_step, self.survey, document=self.document,
                encode_flag=None, adapter=adapter, ask=lambda _p: "yes")
        self.assertEqual("encoded", result["status"])
        self.assertEqual(1, adapter.calls)
        self.assertIn("Now running questionnaire text encoding", text)

    def test_the_refusals_print_the_words_of_the_mock(self):
        said: list[str] = []
        screen = child_screen.Screen(say=said.append)
        qi.result_lines({"status": "bad_document", "kind": "not_pdf",
                         "name": "Main.docx"}, screen)
        qi.result_lines({"status": "needs_document",
                         "kind": "replace_needs_document", "count": 2},
                        screen)
        text = "\n".join(said)
        self.assertIn("FAIL  Main.docx is not a PDF.", text)
        self.assertIn("Save the document as a PDF", text)
        self.assertIn("FAIL  --replace-index needs --document.", text)
        self.assertIn("2 questionnaires are encoded", text)
        self.assertNotIn("index exist", text)

    def encoder_main(self, values):
        import wb_auth  # noqa: PLC0415

        out = Tty()
        argv = ["question_index.py", str(self.survey), "--encode"]
        with env(values), mock.patch.object(sys, "argv", argv), \
                mock.patch.object(wb_auth, "team_name", return_value=""), \
                mock.patch.object(qi, "run_step") as run_step, \
                contextlib.redirect_stdout(out), \
                self.assertRaises(SystemExit) as caught:
            qi.main()
        run_step.assert_not_called()
        return caught.exception.code, out.getvalue()

    def test_inside_the_pilot_no_team_name_prints_the_red_line(self):
        code, text = self.encoder_main(PILOT)
        self.assertEqual(1, code)
        self.assertIn("\x1b[31m✗ The model connection is not set up on "
                      "this machine.\x1b[0m", text)
        self.assertIn("Run harmonization-readiness --configure.", text)
        self.assertNotIn("WB_TEAM_NAME", text)
        self.assertEqual(2, len(lines_of(text)), text)

    def test_by_hand_no_team_name_keeps_the_long_sentence(self):
        import wb_auth  # noqa: PLC0415

        code, text = self.encoder_main(HAND)
        self.assertEqual(wb_auth.NO_TEAM_SENTENCE, code)
        self.assertEqual("", text)


# ---------------------------------------------------------------------------
# the source search and the check of weight and lstatus
# ---------------------------------------------------------------------------


def _candidate_session():
    import section_fixtures as fx  # noqa: PLC0415

    inventory = section_agent.build_inventory(fx.InventoryContext(),
                                              fx.LEGEND)
    targets = [{"variable": name, "file": f"VAR-{name}.md",
                "text": f"# {name}\nFixture definition"}
               for name in ("weight", "lstatus")]
    return section_agent.CandidateSession(
        section=fx.SECTION, targets=targets, inventory=inventory,
        question_index=json.loads(json.dumps(fx.QUESTION_INDEX)),
        survey_context={"survey": fx.SURVEY, "datasets": fx.LEGEND},
        context=fx.InventoryContext())


class TestTheSourceSearchScreens(unittest.TestCase):
    def test_a_refused_answer_prints_one_line_with_counts_only(self):
        session = _candidate_session()
        said: list[str] = []
        session.on_refused = said.append
        answer = session.dispatch("submit_candidate_batch", {"answer": {
            "section": session.section,
            "entries": {"secret_name": {}, "other_secret": {}}}})
        self.assertIn("refused", answer)
        self.assertEqual(["The run refused answer 1: 2 of its names are "
                          "not variables of this section. The model tries "
                          "again."], said)
        empty = session.dispatch("submit_candidate_batch", {"answer": {
            "section": session.section, "entries": {}}})
        self.assertIn("refused", empty)
        self.assertEqual("The run refused answer 2: it holds no entry. The "
                         "model tries again.", said[-1])
        self.assertNotIn("secret", " ".join(said))

    def test_inside_the_pilot_the_run_flag_prints_nothing(self):
        with env(PILOT):
            said, text = captured(section_agent._confirm, "find the "
                                  "sources of section labor", ["a", "b"],
                                  True)
        self.assertTrue(said)
        self.assertEqual("", text)

    def test_by_hand_the_run_flag_shows_the_box(self):
        with env(HAND):
            said, text = captured(section_agent._confirm, "find the "
                                  "sources of section labor", ["a", "b"],
                                  True)
        self.assertTrue(said)
        self.assertIn("billable step: find the sources of section labor",
                      text)
        self.assertIn("You gave --run, so the step runs without a question.",
                      text)

    def test_by_hand_enter_skips_the_billable_step(self):
        prompts: list[str] = []

        def enter(prompt):
            prompts.append(prompt)
            return ""

        with env(HAND):
            said, _ = captured(section_agent._confirm, "find the sources",
                               ["a"], None, enter)
        self.assertFalse(said)
        self.assertEqual(["Type yes to run it (Enter skips): "], prompts)

    def result(self, status, **extra):
        entries = {"weight": {"not_found": False, "sure": True},
                   "lstatus": {"not_found": True, "sure": False}}
        return {"status": status, "section_name": "labor", "seconds": 182,
                "calls": 9, "tokens": None,
                "candidates": {"entries": entries}, "path": "/s/Work/x.json",
                **extra}

    def test_the_result_line_counts_the_sources(self):
        said: list[str] = []
        section_agent.candidate_result_lines(
            self.result("succeeded"), child_screen.Screen(say=said.append),
            quiet=True)
        self.assertEqual(["ok    labor sources: 1 of 2 in the data, 1 not "
                          "in the data, 1 unsure (3:02, 9 model calls)"],
                         said)

    def test_inside_the_pilot_a_reason_the_pilot_knows_prints_once(self):
        said: list[str] = []
        section_agent.candidate_result_lines(
            self.result("failed",
                        reason="the section agent stopped calling tools"),
            child_screen.Screen(say=said.append), quiet=True)
        self.assertEqual(["FAIL  labor sources: the search stopped (3:02, "
                          "9 model calls)"], said)

    def test_inside_the_pilot_a_missing_team_name_prints_the_mock(self):
        import wb_auth  # noqa: PLC0415

        said: list[str] = []
        section_agent.candidate_result_lines(
            self.result("failed", reason="candidate run failed: "
                        "CompanyAuthError: " + wb_auth.NO_TEAM_SENTENCE),
            child_screen.Screen(say=said.append), quiet=True)
        self.assertEqual(["FAIL  labor sources: the search stopped (3:02, "
                          "9 model calls)",
                          "  " + child_screen.NO_CONNECTION], said)
        self.assertNotIn("WB_TEAM_NAME", " ".join(said))

    def test_inside_the_pilot_the_live_line_covers_the_input_read(self):
        """The live line starts before the step reads its inputs, and
        the time on the result line covers that read."""
        import time  # noqa: PLC0415

        out = Tty()
        seen: dict[str, str] = {}

        def slow_inputs(*_args, **_kwargs):
            seen["screen"] = out.getvalue()
            time.sleep(0.25)
            raise FileNotFoundError("/s/Work/harmonization/x.json")

        with tempfile.TemporaryDirectory() as folder, env(PILOT), \
                mock.patch.object(section_agent, "_candidate_inputs",
                                  side_effect=slow_inputs), \
                mock.patch.object(section_agent,
                                  "_retire_preflight_failure"):
            result, _ = captured(
                section_agent.run_candidates_step, Path(folder), "LAB",
                gld_schema=Path(folder) / "schema", run_flag=True,
                stream=out)
        self.assertEqual("failed", result["status"])
        self.assertIn("loading the survey data", seen["screen"])
        self.assertNotIn("call 1", seen["screen"],
                         "no model call happened yet")
        self.assertGreaterEqual(result["seconds"], 0.25)

    def test_the_time_starts_at_the_start_of_the_child(self):
        import time  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as folder, env(PILOT), \
                mock.patch.object(section_agent, "_candidate_inputs",
                                  side_effect=FileNotFoundError("x")), \
                mock.patch.object(section_agent,
                                  "_retire_preflight_failure"):
            result, _ = captured(
                section_agent.run_candidates_step, Path(folder), "LAB",
                gld_schema=Path(folder) / "schema", run_flag=True,
                started=time.monotonic() - 30)
        self.assertGreaterEqual(result["seconds"], 30)

    def test_by_hand_the_reason_and_the_saved_state_print(self):
        said: list[str] = []
        section_agent.candidate_result_lines(
            self.result("failed",
                        reason="the section agent stopped calling tools"),
            child_screen.Screen(say=said.append), quiet=False)
        self.assertIn("  The model stopped working on the task. It made no "
                      "tool call in two turns.", said)
        self.assertIn("  The search saved nothing for labor.", said)

    def test_a_stop_before_any_call_prints_its_reason_in_the_pilot(self):
        said: list[str] = []
        section_agent.candidate_result_lines(
            {"status": "failed", "section_name": "labor", "preflight": True,
             "reason": "the survey context /s/Work/survey_context.json does "
                       "not exist. Run Codes/harmonization/survey_context.py "
                       "first; nothing was written."},
            child_screen.Screen(say=said.append), quiet=True)
        self.assertIn("  The survey context is missing. The next run makes "
                      "it again.", said)


# ---------------------------------------------------------------------------
# the window width
# ---------------------------------------------------------------------------


def _visible(text: str) -> list[str]:
    import progress  # noqa: PLC0415

    return [progress._ANSI.sub("", line) for line in text.split("\n")
            if line.strip()]


class TestTheWindowWidth(unittest.TestCase):
    """The checker's finding: with the token count, the result line of
    a source search was 108 to 111 columns in the themed run, so it
    wrapped in a window of 100 columns. A styled line that is wider
    than the window width minus 1 puts the time, the model calls and
    the tokens on a second dim line."""

    def sources(self, section, total, found, unsure, seconds, calls,
                tokens):
        entries = {f"v{index}": {"not_found": index >= found,
                                 "sure": index >= unsure}
                   for index in range(total)}
        return {"status": "succeeded", "section_name": section,
                "seconds": seconds, "calls": calls, "tokens": tokens,
                "candidates": {"entries": entries}, "path": "/s/Work/x.json"}

    def styled(self, write, width=100):
        out = Tty()
        with env(PILOT):
            write(child_screen.Screen(out, width=width))
        return out.getvalue()

    def test_a_source_line_with_5_digit_tokens_fits_in_100_columns(self):
        for result in (self.sources("demography", 12, 6, 0, 5, 1, 13500),
                       self.sources("labor", 105, 35, 2, 588, 31, 98765),
                       self.sources("survey", 23, 8, 5, 3599, 119, 12345)):
            text = self.styled(lambda screen: section_agent
                               .candidate_result_lines(result, screen,
                                                       quiet=True))
            shown = _visible(text)
            self.assertTrue(all(len(line) <= 99 for line in shown), shown)
            self.assertEqual(2, len(shown), shown)
            self.assertIn(f"{result['section_name']} sources: ", shown[0])
            self.assertTrue(shown[1].startswith("    "), shown)
            self.assertIn(" tokens", shown[1])
            self.assertNotIn("tokens", shown[0])
        # The detail line is dim.
        self.assertIn("\x1b[2m", text.split("\n")[1])

    def test_the_numbers_keep_their_words_on_the_second_line(self):
        text = self.styled(lambda screen: section_agent.candidate_result_lines(
            self.sources("labor", 105, 35, 2, 588, 31, 98765), screen,
            quiet=True))
        self.assertEqual(["  ✓ labor sources: 35 of 105 in the data · 70 "
                          "not in the data · 2 unsure",
                          "    9:48 · 31 model calls · 98,765 tokens"],
                         _visible(text))

    def test_a_line_that_fits_stays_one_line(self):
        """The rule does not split a line that fits."""
        short = self.sources("labor", 2, 1, 1, 182, 9, None)
        text = self.styled(lambda screen: section_agent
                           .candidate_result_lines(short, screen,
                                                   quiet=True))
        self.assertEqual(["  ✓ labor sources: 1 of 2 in the data · 1 not "
                          "in the data · 1 unsure · 3:02 · 9 model calls"],
                         _visible(text))
        wide = self.sources("labor", 105, 35, 2, 588, 31, 98765)
        text = self.styled(lambda screen: section_agent
                           .candidate_result_lines(wide, screen, quiet=True),
                           width=140)
        self.assertEqual(1, len(_visible(text)))

    def test_the_plain_form_keeps_one_line(self):
        """A log has no window, so the plain line stays whole."""
        said: list[str] = []
        section_agent.candidate_result_lines(
            self.sources("labor", 105, 35, 2, 588, 31, 98765),
            child_screen.Screen(say=said.append, width=100), quiet=True)
        self.assertEqual(["ok    labor sources: 35 of 105 in the data, 70 "
                          "not in the data, 2 unsure (9:48, 31 model calls, "
                          "98,765 tokens)"], said)

    def test_a_variable_failure_with_5_digit_tokens_fits(self):
        failure = {"status": va.STATE_FAILED, "variable": "industrycat_isic",
                   "section_name": "labor", "position": 105, "of": 105,
                   "seconds": 1452, "calls": 131, "tokens": 98765, "try": 1,
                   "earlier_try": True,
                   "reason": "the agent stopped calling tools"}
        text = self.styled(lambda screen: va.variable_result_lines(
            failure, screen))
        shown = _visible(text)
        self.assertTrue(all(len(line) <= 99 for line in shown), shown)
        self.assertIn("no card after 1 more try", shown[0])
        self.assertEqual("    24:12 · 131 model calls · 98,765 tokens",
                         shown[1])

    def test_a_variable_success_that_fits_stays_one_line(self):
        success = {"status": va.STATE_PENDING, "variable": "countrycode",
                   "section_name": "survey", "position": 1, "of": 23,
                   "seconds": 38, "calls": 4, "tokens": 12345,
                   "card": {"case": "H"}}
        text = self.styled(lambda screen: va.variable_result_lines(
            success, screen))
        self.assertEqual(1, len(_visible(text)))
        text = self.styled(lambda screen: va.variable_result_lines(
            success, screen), width=60)
        shown = _visible(text)
        self.assertEqual(2, len(shown), shown)
        self.assertTrue(all(len(line) <= 59 for line in shown), shown)
        self.assertEqual("    0:38 · 4 model calls · 12,345 tokens",
                         shown[1])

    def test_the_width_comes_from_columns_then_the_mock(self):
        with env({"COLUMNS": "80"}):
            self.assertEqual(80, child_screen.Screen(Tty()).columns())
        with env({"COLUMNS": ""}):
            self.assertEqual(100, child_screen.Screen(Tty()).columns())
            self.assertEqual(60, child_screen.Screen(Tty(),
                                                     width=60).columns())


# ---------------------------------------------------------------------------
# the variable agent
# ---------------------------------------------------------------------------


class TestTheVariableResultLine(unittest.TestCase):
    def success(self, **extra):
        return {"status": va.STATE_PENDING, "variable": "countrycode",
                "section_name": "survey", "position": 1, "of": 23,
                "seconds": 38, "calls": 4, "tokens": None,
                "card": {"case": "H"}, **extra}

    def test_the_styled_line_of_the_mock(self):
        out = Tty()
        with env(PILOT):
            va.variable_result_lines(self.success(),
                                     child_screen.Screen(out))
        text = out.getvalue()
        self.assertIn("countrycode          ", text)
        self.assertIn(" 1 of 23   ", text)
        self.assertIn("[ H ]", text)
        self.assertIn("0:38 · 4 model calls", text)
        self.assertEqual(1, len(lines_of(text)))

    def test_the_plain_line_of_the_mock(self):
        said: list[str] = []
        va.variable_result_lines(self.success(tokens=12345),
                                 child_screen.Screen(say=said.append),
                                 quiet=True)
        self.assertEqual(["ok    survey 1 of 23: countrycode, case H (0:38, "
                          "4 model calls, 12,345 tokens)"], said)

    def failure(self, try_number, reason):
        return {"status": va.STATE_FAILED, "variable": "unitwage",
                "section_name": "labor", "position": 86, "of": 105,
                "seconds": 252, "calls": 31, "tokens": None,
                "try": try_number, "reason": reason}

    def test_a_second_failure_says_no_card_after_2_tries(self):
        said: list[str] = []
        va.variable_result_lines(
            self.failure(2, "the agent repeated the same call three times: "
                            "try_block"),
            child_screen.Screen(say=said.append), quiet=True)
        self.assertEqual(
            ["FAIL  labor 86 of 105: unitwage, no card after 2 tries (4:12, "
             "31 model calls)",
             "  The model repeated the same step three times (testing Stata "
             "code)."], said)

    def test_a_failure_before_one_more_try_prints_no_line(self):
        """The checker's finding: a variable that failed printed 6
        lines. The mock prints 2, on the last try. Try 1 prints
        nothing, because the pilot tries once more."""
        said: list[str] = []
        va.variable_result_lines(
            {**self.failure(1, "the agent stopped calling tools"),
             "more_tries": True},
            child_screen.Screen(say=said.append), quiet=True)
        self.assertEqual([], said)
        out = Tty()
        with env(PILOT):
            va.variable_result_lines(
                {**self.failure(1, "the agent stopped calling tools"),
                 "more_tries": True}, child_screen.Screen(out))
        self.assertEqual("", out.getvalue())

    def test_a_success_before_one_more_try_still_prints_its_line(self):
        said: list[str] = []
        va.variable_result_lines({**self.success(), "try": 1,
                                  "more_tries": True},
                                 child_screen.Screen(say=said.append),
                                 quiet=True)
        self.assertEqual(1, len(said))
        self.assertTrue(said[0].startswith("ok    survey 1 of 23"))

    def test_the_t_key_try_says_one_more_try(self):
        said: list[str] = []
        va.variable_result_lines(
            {**self.failure(1, "the agent stopped calling tools"),
             "earlier_try": True},
            child_screen.Screen(say=said.append), quiet=True)
        self.assertEqual(
            ["FAIL  labor 86 of 105: unitwage, no card after 1 more try "
             "(4:12, 31 model calls)",
             "  The model stopped working on the task. It made no tool "
             "call in two turns."], said)

    def test_the_styled_failure_is_red(self):
        out = Tty()
        with env(PILOT):
            va.variable_result_lines(
                self.failure(2, "the agent stopped calling tools"),
                child_screen.Screen(out))
        self.assertIn("\x1b[31m✗\x1b[0m unitwage", out.getvalue())
        self.assertIn("\x1b[31mno card after 2 tries\x1b[0m",
                      out.getvalue())

    def test_a_refusal_before_any_call_says_not_coded(self):
        said: list[str] = []
        va.variable_result_lines(
            {"status": "blocked", "variable": "weight",
             "section_name": "survey", "position": 20, "of": 23,
             "reason": "the section-agent preflight refused: missing weight "
                       "or lstatus still needs a human gate decision"},
            child_screen.Screen(say=said.append), quiet=True)
        self.assertEqual("FAIL  survey 20 of 23: weight, not coded", said[0])
        self.assertIn("It needs your decision on weight or lstatus.",
                      said[1])

    def run_main(self, values, candidates):
        import wb_auth  # noqa: PLC0415

        out = Tty()
        argv = ["variable_agent.py", "/s/GEO_2024_LFS", "countrycode",
                "--gld-schema", "/s/schema", "--candidates",
                str(candidates), "--run"]
        with env(values), mock.patch.object(sys, "argv", argv), \
                mock.patch.object(wb_auth, "team_name", return_value=""), \
                mock.patch.object(va, "run_step") as run_step, \
                contextlib.redirect_stdout(out), \
                self.assertRaises(SystemExit) as caught:
            va.main()
        run_step.assert_not_called()
        return caught.exception.code, out.getvalue()

    def test_inside_the_pilot_no_team_name_prints_the_red_line(self):
        with tempfile.TemporaryDirectory() as folder:
            candidates = Path(folder) / "candidates-sur.json"
            candidates.write_text(json.dumps(
                {"section": "SUR", "entries": {"countrycode": {},
                                               "hhid": {}, "year": {}}}))
            code, text = self.run_main({**PILOT, "GLD_TRY": "2"},
                                       candidates)
        self.assertEqual(1, code)
        self.assertIn("\x1b[31m✗\x1b[0m countrycode", text)
        self.assertIn(" 1 of 3   ", text)
        self.assertIn("\x1b[31mnot coded\x1b[0m", text)
        self.assertIn(child_screen.NO_CONNECTION, text)
        # The developer sentence stays off the pilot's screen.
        self.assertNotIn("WB_TEAM_NAME", text)
        self.assertNotIn("SETUP.md", text)
        self.assertEqual(2, len(lines_of(text)), text)

    def test_inside_the_pilot_try_1_of_2_with_no_team_name_prints_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            candidates = Path(folder) / "candidates-sur.json"
            candidates.write_text(json.dumps(
                {"section": "SUR", "entries": {"countrycode": {}}}))
            code, text = self.run_main({**PILOT, "GLD_TRY": "1"},
                                       candidates)
        self.assertEqual(1, code, "the pilot still sees the failure")
        self.assertEqual("", text)

    def test_by_hand_no_team_name_keeps_the_long_sentence(self):
        import wb_auth  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as folder:
            code, text = self.run_main(HAND, Path(folder) / "none.json")
        self.assertEqual(wb_auth.NO_TEAM_SENTENCE, code)
        self.assertEqual("", text)

    def test_the_place_follows_the_source_list_order(self):
        packet = {"section": "SUR",
                  "entries": {"year": {}, "countrycode": {}, "hhid": {}}}
        self.assertEqual(("survey", 1, 3),
                         va._position(packet, "countrycode"))
        self.assertEqual(("survey", 3, 3), va._position(packet, "year"))
        self.assertEqual(("survey", None, 3), va._position(packet, "pid"))


# ---------------------------------------------------------------------------
# the Stata check
# ---------------------------------------------------------------------------


class TestTheStataCheckScreens(unittest.TestCase):
    def test_the_log_watch_counts_the_printed_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            watch = fidelity.LogWatch(scratch, ["age", "marital"], 0.0)
            self.assertEqual((0, None), watch.read(), "no log yet")
            log = scratch / f"guarded_20260926_101512_{os.getpid()}_0.log"
            log.write_text('. display "GLD_FIDELITY age BEGIN"\n'
                           "GLD_FIDELITY age BEGIN\n", encoding="utf-8")
            self.assertEqual((1, "age"), watch.read())
            with open(log, "a", encoding="utf-8") as handle:
                handle.write("GLD_FIDELITY age n 13\nGLD_FIDELITY marital "
                             "BEGIN\n")
            self.assertEqual((2, "marital"), watch.read())

    def test_a_stata_error_names_the_block_and_the_log(self):
        said: list[str] = []
        fidelity.refusal_lines(
            {"status": "refused", "refusal_kind": "r_code", "code": "198",
             "variable": "whours", "error_line": "invalid syntax",
             "log": "/s/GEO/Work/harmonization-prep/stata_scratch/g.log"},
            child_screen.Screen(say=said.append), section="LAB",
            quiet=False)
        self.assertEqual("FAIL  Stata stopped with error r(198) in the block "
                         "of whours.", said[0])
        self.assertIn("  invalid syntax", said)
        self.assertIn("  Stata saved nothing, and the labor cards have no "
                      "Stata result yet.", said)
        self.assertIn("  log: " + str(Path("Work/harmonization-prep/"
                                           "stata_scratch/g.log")), said)
        self.assertTrue(any("must change" in line for line in said))

    def test_inside_the_pilot_the_stop_block_gives_the_next_step(self):
        said: list[str] = []
        fidelity.refusal_lines(
            {"status": "refused", "refusal_kind": "r_code", "code": "198",
             "variable": "whours", "error_line": "invalid syntax"},
            child_screen.Screen(say=said.append), section="LAB", quiet=True)
        self.assertFalse(any("must change" in line for line in said))

    def test_the_result_line_agrees_or_names_the_differences(self):
        said: list[str] = []
        screen = child_screen.Screen(say=said.append)
        fidelity.result_lines({"verdicts": {"a": True, "b": True},
                               "statistics": 26}, screen, section="MIG",
                              seconds=62)
        fidelity.result_lines({"verdicts": {"a": True, "child": False},
                               "diffs": {"child": [{"statistic":
                                                    "category 1"}]},
                               "statistics": 26}, screen, section="MIG",
                              seconds=62)
        self.assertEqual(["ok    Stata agrees on 2 of 2 migration cards (26 "
                          "statistics, 1:02)",
                          "FAIL  Stata differs on 1 of 2 migration cards: "
                          "child (category 1)"], said)

    def run_main_with_answer(self, answer):
        """fidelity.main by hand, with the typed ``answer`` (None is the
        end of input). Returns the exit code and the screen."""
        asked: list[list[str]] = []

        def fake_run(candidates, survey, *, section, confirm, say,
                     on_stata):
            lines = ["Run the Stata check of section labor?", "a fact"]
            asked.append(lines)
            # The same default as run_fidelity: no confirm asks the
            # keyboard.
            ask = confirm if confirm is not None else \
                fidelity._keyboard_confirm
            if not ask(lines):
                return {"status": "declined", "verdicts": {},
                        "report": None}
            raise AssertionError("the test answers no or Enter only")

        def fake_input(prompt):
            if answer is None:
                raise EOFError
            return answer

        out = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp) / "GEO_2024_LFS"
            cards = Path(tmp) / "cards"
            survey.mkdir()
            cards.mkdir()
            argv = ["fidelity.py", str(survey), "--section", "LAB"]
            with env(HAND), mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(fidelity, "cards_folder",
                                      return_value=cards), \
                    mock.patch.object(fidelity, "load_cards",
                                      return_value=[{"variable": "age",
                                                     "section": "LAB"}]), \
                    mock.patch.object(fidelity, "run_fidelity",
                                      side_effect=fake_run), \
                    mock.patch("builtins.input", side_effect=fake_input), \
                    contextlib.redirect_stdout(out), \
                    self.assertRaises(SystemExit) as caught:
                fidelity.main()
        self.assertEqual(1, len(asked), "the question was asked once")
        return caught.exception.code, out.getvalue()

    def test_enter_at_the_free_question_says_you_skipped_it(self):
        """The checker's finding: an Enter printed "You said no." The
        mock (screen 4.3) prints "You skipped it." for an Enter."""
        for answer in ("", "   ", None):
            with self.subTest(answer=answer):
                code, text = self.run_main_with_answer(answer)
                self.assertEqual(1, code)
                self.assertIn("You skipped it. Stata did not run.", text)
                self.assertNotIn("You said no", text)

    def test_a_typed_no_at_the_free_question_says_you_said_no(self):
        for answer in ("no", "n", "No."):
            with self.subTest(answer=answer):
                code, text = self.run_main_with_answer(answer)
                self.assertEqual(1, code)
                self.assertIn("You said no. Stata did not run.", text)
                self.assertNotIn("You skipped it", text)

    def test_the_question_counts_the_blocks_and_the_statistics(self):
        import fidelity_fixtures as ffx  # noqa: PLC0415

        cards = ffx.three_cards()
        count = fidelity.statistics_count(cards)
        self.assertGreater(count, 0)
        lines = fidelity.panel_lines("GEO", "LAB", Path("/x"), "sha", [],
                                     cards)
        self.assertEqual("Run the Stata check of section labor?", lines[0])
        self.assertIn(f"Stata runs the 3 labor blocks and computes {count} "
                      "statistics.", lines[1])
        self.assertNotIn("sha", " ".join(lines))


# ---------------------------------------------------------------------------
# the benchmark fetch
# ---------------------------------------------------------------------------


def _opener(url: str) -> str:
    if "worldbank" in url:
        return json.dumps([{"page": 1}, [
            {"indicator": {"id": "SL.UEM.TOTL.ZS"}, "date": "2024",
             "value": 11.5}]])
    return ('"ref_area.label","sex.label","classif1.label","time",'
            '"obs_value"\n')


def _failing_opener(url: str) -> str:
    raise OSError("the network is off")


class TestTheBenchmarkScreens(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "TST_2026_LFS"
        harm = (self.survey / "TST_2026_LFS_V01_M_V01_A_GLD" / "Work"
                / "harmonization")
        harm.mkdir(parents=True)
        (self.survey / "TST_2026_LFS_V01_M" / "Data").mkdir(parents=True)
        (harm / "survey_context.json").write_text(json.dumps(
            {"survey": "TST_2026_LFS", "country": "GEO", "year": "2024"}),
            encoding="utf-8")

    def test_the_yes_of_the_flag_asks_nothing_and_hears_each_request(self):
        heard: list[tuple] = []
        result, text = captured(
            benchmarks.build_cache, self.survey, country="GEO", year=2024,
            opener=_opener, consented=True,
            ask=lambda _p: self.fail("the step asked a question"),
            on_request=lambda *args: heard.append(args))
        self.assertEqual("", text)
        self.assertEqual("written", result["status"])
        self.assertEqual(7, len(heard))
        self.assertEqual((1, 7, "WDI, 9 rates"), heard[0])
        self.assertIn("ILOSTAT unemployment rate", [row[2] for row in heard])
        self.assertEqual({"wdi": (1, 9), "ilostat": (0, 11)},
                         result["counts"])

    def test_inside_the_pilot_the_fetch_prints_one_result_line(self):
        with env(PILOT):
            code, text = captured(benchmarks.main,
                                  [str(self.survey), "--yes"],
                                  opener=_opener)
        self.assertEqual(0, code)
        shown = lines_of(text)
        self.assertEqual(1, len(shown), text)
        self.assertRegex(shown[0], r"ok    benchmark rates: WDI 1 of 9, "
                                   r"ILOSTAT 0 of 11 \(\d:\d\d\)$")

    def test_by_hand_the_flag_shows_the_question_facts(self):
        with env(HAND):
            _, text = captured(benchmarks.main, [str(self.survey), "--yes"],
                               opener=_opener)
        self.assertIn("Fetch the benchmark rates for GEO 2024?", text)
        self.assertIn("You gave --yes", text)
        self.assertIn("Now running the benchmark fetch from WDI and ILOSTAT "
                      "(free)...", text)

    def test_failed_requests_warn_and_the_run_goes_on(self):
        with env(PILOT):
            code, text = captured(benchmarks.main,
                                  [str(self.survey), "--yes"],
                                  opener=_failing_opener)
        self.assertEqual(0, code, "the run goes on; the cards show a dash")
        self.assertIn("flag  benchmark rates: WDI 0 of 9, ILOSTAT 0 of 11. "
                      "The web requests failed.", text)
        self.assertIn("The WDI fetch failed: the network is off", text)
        self.assertIn("The cards show a dash in the benchmark columns. The "
                      "next run tries again.", text)


# ---------------------------------------------------------------------------
# the survey context: the pilot shows the last line of a failure
# ---------------------------------------------------------------------------


class TestTheContextLines(unittest.TestCase):
    def test_a_failure_ends_with_its_sentence(self):
        import subprocess  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            done = subprocess.run(
                [sys.executable, "-X", "pycache_prefix=" + tmp,
                 str(HERE.parent / "survey_context.py"),
                 str(Path(tmp) / "QRV_2020_LFS"),
                 "--plan", str(Path(tmp) / "gone.json"),
                 "--out", str(Path(tmp) / "out.json")],
                capture_output=True, text=True,
                env={**os.environ, **PILOT})
        self.assertEqual(1, done.returncode, done.stderr)
        last = lines_of(done.stdout)[-1]
        self.assertTrue(last.startswith("The assembly plan does not exist:"),
                        done.stdout)
        self.assertTrue(last.endswith("Nothing was written."))
        self.assertNotRegex(last, r"^\d\d:\d\d:\d\d ")


if __name__ == "__main__":
    unittest.main()
