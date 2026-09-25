"""The screens of the questionnaire encoder (the mock, version 3).

In the quiet form (GLD_PILOT=1) the encoder prints no consent block
and no developer echo: only its live lines and one result line. By
hand it shows the yellow billable box and asks its own yes.

CHANGED (2026-09-25, harmonization-2): these tests moved here from
Codes/harmonization/tests/test_child_screens.py with the encoder. The
assertions did not change.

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
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import child_screen  # noqa: E402
import qindex_fakes as qfakes  # noqa: E402
import qindex_fixtures as qfixtures  # noqa: E402
import question_index as qi  # noqa: E402
import theme  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
