"""The billable step for the formats that disagree (format_agent.py) and
its place in FORMATS (prep_stages.py).

The owner, 2026-11-19: "Can we have an agent go in and examine the
inconsistencies and flag if its negligible? ... Then it provides a
recommendation whether to put in the Archive or ask for your review." Code
explains the small differences first (format_differences.py). One box asks
one typed yes for the rest, and one model request for each pair gets the
counts of that pair and no data value.

Each test checks one direction: the box asks only when something is left,
a yes sends one request for each pair, and every other answer sends none.
A negligible pair gets the Archive question, and a review pair gets a flag
and an item of the verdict.

Each survey, file name, column name and value in these tests is INVENTED.
No test calls a model: a scripted runner plays the model, and the request
of the real adapter is only built, never sent.
"""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pandas as pd

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE.parent, HERE, CODES / "datacheck",
                CODES / "datacheck" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import blocks  # noqa: E402
import child_screen  # noqa: E402
import data_check  # noqa: E402
import format_agent as fa  # noqa: E402
import format_differences as fd  # noqa: E402
import runlog  # noqa: E402
import screen_fixtures as sf  # noqa: E402
from test_prep_stages import (block, lines_of, places, squash,  # noqa: E402
                              stage_run)

# INVENTED values. Each one is long and odd, so a test can look for it in
# a request and not find a count by chance.
CODES_TEXT = ["0731", "0842", "0953"]
CODES_NUMBER = [731, 842, 953]
WAGES = [1500.75, 2250.5, 3100.25]
WRONG_WAGE = 9876.125
HOURS = [37.25, 41.5, 44.75]
WRONG_HOURS = 61.875
AGES = [47, 58, 69]
VALUES = [*CODES_TEXT, *(str(value) for value in WAGES), str(WRONG_WAGE),
          *(str(value) for value in HOURS), str(WRONG_HOURS)]
REASON = "The column wage holds other values in 1 row."


def write_pairs(master: Path, *, negligible: bool = True,
                review: int = 1) -> None:
    """INVENTED pairs in a master folder: pid (a type and leading zeros
    only) and wage and hours (one other value each)."""
    original = master / "Data" / "Original"
    stata = master / "Data" / "Stata"
    original.mkdir(parents=True, exist_ok=True)
    stata.mkdir(parents=True, exist_ok=True)
    if negligible:
        pd.DataFrame({"pid": CODES_TEXT, "age": AGES}).to_stata(
            stata / "pid.dta", write_index=False)
        (original / "pid.csv").write_text(
            "pid,age\n" + "".join(f"{code},{age}\n" for code, age
                                  in zip(CODES_NUMBER, AGES)),
            encoding="utf-8")
    for name, right, wrong in (("wage", WAGES, WRONG_WAGE),
                               ("hours", HOURS, WRONG_HOURS))[:review]:
        pd.DataFrame({name: right, "age": AGES}).to_stata(
            stata / f"{name}.dta", write_index=False)
        (original / f"{name}.csv").write_text(
            f"{name},age\n{right[0]},{AGES[0]}\n{wrong},{AGES[1]}\n"
            f"{right[2]},{AGES[2]}\n", encoding="utf-8")


def invented_pairs(case: unittest.TestCase, **kinds) -> list[fd.PairDifference]:
    """The results of code for the INVENTED pairs of a new survey."""
    holder = tempfile.TemporaryDirectory()
    case.addCleanup(holder.cleanup)
    root = Path(holder.name)
    survey = root / "INV_2024_LFS"
    (survey / "INV_2024_LFS_V01_M_V01_A_GLD" / "Work").mkdir(parents=True)
    write_pairs(survey / "INV_2024_LFS_V01_M", **kinds)
    report = data_check.run_data_check(survey,
                                       metadata_dir_override=root / "meta")
    return fd.examine(report)


class Runner:
    """A scripted runner in the place of the adapter. It keeps each packet
    and answers with the verdict of the dataset of the packet, or with a
    review."""

    def __init__(self, answers=None, *, fail: bool = False) -> None:
        self.answers = dict(answers or {})
        self.packets: list[dict] = []
        self.built: list[tuple] = []
        self.fail = fail
        self.budget = None

    def build(self, backend, calls):
        self.built.append((backend, calls))
        return self

    def classify(self, packet):
        self.packets.append(packet)
        if self.fail:
            raise ConnectionError("INVENTED transport failure")
        dataset = str(packet["current_file_name"]).split(":", 1)[0]
        answer = self.answers.get(dataset,
                                  {"verdict": "review", "reason": REASON})
        return SimpleNamespace(obj=answer, valid=True)


def screen(answers):
    """A block screen whose input is ``answers``."""
    stream = io.StringIO()
    script = sf.Script(answers)
    view = blocks.Blocks(child_screen.Screen(stream), ask=script)
    return view, stream, script


def run_examine(case, pairs, answers, *, keyboard=True,
                backend="wb_gateway", runner=None, force=False):
    view, stream, script = screen(answers)
    runner = runner or Runner()
    consents: list[bool] = []
    examined = fa.examine(view, pairs, keyboard=keyboard, backend=backend,
                          force=force, build=runner.build,
                          consent=consents.append)
    return examined, sf.visible(stream.getvalue()), script, runner, consents


class TestTheBox(unittest.TestCase):
    def test_no_box_when_code_explains_each_pair(self):
        pairs = invented_pairs(self, negligible=True, review=0)
        self.assertEqual([fd.NEGLIGIBLE], [pair.status for pair in pairs])
        examined, shown, script, runner, _ = run_examine(self, pairs, [])
        self.assertNotIn("billable step", shown)
        self.assertEqual([], script.prompts)
        self.assertEqual([], runner.packets)
        self.assertFalse(examined.asked)
        self.assertEqual([(fa.NEGLIGIBLE, fa.BY_CODE)],
                         [(item.verdict, item.by) for item in examined.judged])

    def test_the_box_shows_when_something_is_left(self):
        pairs = invented_pairs(self, negligible=True, review=1)
        examined, shown, script, _, _ = run_examine(self, pairs, [""])
        said = " ".join(shown.split())
        self.assertIn("billable step: examine the formats that disagree",
                      said)
        self.assertIn("Code could not explain 1 pair of formats that "
                      "disagree. It makes 1 model call, one for each pair.",
                      said)
        self.assertIn("It sends names, types and counts. It sends no data "
                      "value.", said)
        self.assertEqual(["Type yes to run it (Enter skips):"],
                         script.prompts)
        self.assertTrue(examined.asked)

    def test_no_box_with_no_pair(self):
        examined, shown, script, _, _ = run_examine(self, [], [])
        self.assertEqual(("", [], []), (shown, script.prompts,
                                        examined.judged))


class TestTheRequests(unittest.TestCase):
    def test_a_yes_sends_one_request_for_each_pair(self):
        pairs = invented_pairs(self, negligible=True, review=2)
        runner = Runner({"hours": {"verdict": "negligible",
                                   "reason": "INVENTED reason of the model."}})
        examined, shown, _, _, consents = run_examine(
            self, pairs, ["yes"], runner=runner)
        self.assertEqual([("wb_gateway", 2)], runner.built)
        self.assertEqual(2, len(runner.packets))
        self.assertEqual([True], consents)
        self.assertEqual(2, examined.sent)
        self.assertIn("sent            2 (billable)", shown)
        verdicts = {item.pair.dataset: (item.verdict, item.by)
                    for item in examined.judged}
        self.assertEqual({"pid": (fa.NEGLIGIBLE, fa.BY_CODE),
                          "wage": (fa.REVIEW, fa.BY_MODEL),
                          "hours": (fa.NEGLIGIBLE, fa.BY_MODEL)}, verdicts)

    def test_a_budget_that_counts_no_call_shows_0_sent(self):
        pairs = invented_pairs(self, negligible=True, review=2)
        runner = Runner()
        runner.budget = SimpleNamespace(used=0)
        examined, shown, _, _, _ = run_examine(
            self, pairs, ["yes"], runner=runner)
        self.assertEqual(0, examined.sent)
        self.assertIn("sent            0 (billable)", shown)

    def test_the_request_text_holds_no_value_of_the_data(self):
        pairs = invented_pairs(self, negligible=True, review=2)
        runner = Runner()
        run_examine(self, pairs, ["yes"], runner=runner)
        adapter = fa.build_adapter("wb_gateway", len(runner.packets))
        for packet in runner.packets:
            sent = json.dumps(packet)
            request = json.dumps(adapter.build_request(packet))
            for value in VALUES:
                self.assertNotIn(value, sent)
                self.assertNotIn(value, request)
            # The names and the counts are there.
            self.assertIn("other_values", request)
            self.assertIn(".csv", request)
            self.assertEqual(fa.SYSTEM_SENTENCE,
                             adapter.build_request(packet)["instructions"])
        # The adapter makes one call for each pair, with no second try.
        self.assertEqual((0, 1, 2), (adapter.repair_attempts,
                                     adapter.transient_total_calls,
                                     adapter.budget.limit))

    def test_enter_no_and_the_end_of_input_send_no_request(self):
        for answers in ([""], ["no"], []):
            with self.subTest(answers=answers):
                pairs = invented_pairs(self, negligible=False, review=1)
                runner = Runner()
                examined, shown, _, _, consents = run_examine(
                    self, pairs, answers, runner=runner)
                self.assertEqual([], runner.packets)
                self.assertEqual([], runner.built)
                self.assertEqual([False], consents)
                self.assertEqual([fa.REVIEW],
                                 [item.verdict for item in examined.judged])
                self.assertIn("No model call was made.", " ".join(
                    shown.split()))

    def test_no_keyboard_and_no_connection_send_no_request(self):
        for keyboard, backend, said in (
                (False, "wb_gateway", fa.NO_KEYBOARD),
                (True, None, fa.NO_CONNECTION)):
            with self.subTest(keyboard=keyboard, backend=backend):
                pairs = invented_pairs(self, negligible=False, review=1)
                runner = Runner()
                examined, shown, script, _, consents = run_examine(
                    self, pairs, ["yes"], keyboard=keyboard,
                    backend=backend, runner=runner)
                self.assertEqual([], runner.packets)
                self.assertEqual([], script.prompts)
                self.assertEqual([], consents)
                self.assertNotIn("billable step", shown)
                self.assertIn(said, " ".join(shown.split()))
                self.assertEqual([fa.REVIEW],
                                 [item.verdict for item in examined.judged])

    def test_a_failed_call_and_a_wrong_answer_stay_for_a_review(self):
        pairs = invented_pairs(self, negligible=False, review=1)
        examined, _, _, _, _ = run_examine(self, pairs, ["yes"],
                                           runner=Runner(fail=True))
        [item] = examined.judged
        self.assertEqual((fa.REVIEW, fa.BY_NONE), (item.verdict, item.by))
        self.assertIn("ConnectionError", item.note)
        self.assertNotIn("INVENTED", item.note)
        pairs = invented_pairs(self, negligible=False, review=1)
        wrong = Runner({"wage": {"verdict": "fine", "reason": "INVENTED"}})
        examined, _, _, _, _ = run_examine(self, pairs, ["yes"], runner=wrong)
        [item] = examined.judged
        self.assertEqual((fa.REVIEW, fa.BY_NONE), (item.verdict, item.by))
        self.assertIn("did not fit the form", item.note)

    def test_back_at_the_box_sends_no_request(self):
        pairs = invented_pairs(self, negligible=False, review=1)
        runner = Runner()
        with self.assertRaises(blocks.Back):
            run_examine(self, pairs, ["back"], runner=runner)
        self.assertEqual([], runner.packets)


class TestTheWords(unittest.TestCase):
    def test_the_line_of_a_negligible_pair(self):
        [pair] = invented_pairs(self, negligible=True, review=0)
        kind, text = fa.pair_line(fa.Judged(pair, fa.NEGLIGIBLE, fa.BY_CODE))
        self.assertEqual("done", kind)
        self.assertEqual("pid.dta and pid.csv differ only in the type of 1 "
                         "column (a number against text) and leading zeros "
                         "in 3 rows. Recommendation: move pid.csv to the "
                         "Archive.", text)
        self.assertEqual(pair.path_b, fa.to_move(pair))

    def test_the_line_of_a_review_pair(self):
        [pair] = invented_pairs(self, negligible=False, review=1)
        item = fa.Judged(pair, fa.REVIEW, fa.BY_MODEL, reason=REASON)
        kind, text = fa.pair_line(item)
        self.assertEqual("flag", kind)
        self.assertEqual("wage.dta and wage.csv differ in other values in 1 "
                         "column (1 row). Recommendation: review them.", text)
        self.assertEqual([f"The model asks for a review: {REASON}"],
                         fa.pair_notes(item))

    def test_the_reason_keeps_one_sentence(self):
        self.assertEqual("One.", fa.clean_reason("One.  Two.\nThree."))
        long = "word " * 80
        self.assertLessEqual(len(fa.clean_reason(long)), fa.REASON_LIMIT + 3)


# ---------------------------------------------------------------------------
# the place of the step in FORMATS
# ---------------------------------------------------------------------------


def with_pairs(**kinds):
    def extra(survey):
        write_pairs(next(survey.glob("*_V01_M")), **kinds)

    return extra


def master(survey: Path) -> Path:
    return next(survey.glob("*_V01_M"))


class TestFormats(unittest.TestCase):
    def setUp(self):
        self.runner = Runner()
        patcher = mock.patch.object(fa, "build_adapter",
                                    side_effect=self.runner.build)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_negligible_pair_gets_the_archive_question_and_no_keeps_both(self):
        shown, script, _, survey = stage_run(
            self, "clean", ["y", "no"], "--no-chat", responses={},
            extra=with_pairs(negligible=True, review=0))
        formats = squash("\n".join(block(lines_of(shown), "FORMATS")))
        self.assertIn("FORMATS 1 pair of formats that disagree", formats)
        self.assertIn("ok pid.dta and pid.csv differ only in the type of 1 "
                      "column (a number against text) and leading zeros in 3 "
                      "rows. Recommendation: move pid.csv to the Archive.",
                      formats)
        self.assertIn("Move pid.csv to Data/Original/Archive?", formats)
        self.assertNotIn("billable step", formats)
        self.assertEqual(["Type yes to copy (Enter skips):",
                          "Type yes to move it (Enter skips):"],
                         script.prompts)
        self.assertTrue((master(survey) / "Data" / "Original" / "pid.csv")
                        .is_file())
        self.assertTrue((master(survey) / "Data" / "Stata" / "pid.dta")
                        .is_file())
        self.assertEqual([], self.runner.packets)

    def test_a_yes_moves_the_file_that_is_not_the_dta(self):
        shown, _, _, survey = stage_run(
            self, "clean", ["y", "yes"], "--no-chat", responses={},
            extra=with_pairs(negligible=True, review=0))
        data = master(survey) / "Data"
        self.assertTrue((data / "Original" / "Archive" / "pid.csv").is_file())
        self.assertFalse((data / "Original" / "pid.csv").exists())
        self.assertTrue((data / "Stata" / "pid.dta").is_file())
        self.assertIn("ok moved to Data/Original/Archive/pid.csv",
                      sf.visible(shown))
        moves = [entry for entry in runlog.RunLog(
            places(survey)[1], "data", survey.name).entries()
            if entry.get("kind") == "moved"]
        self.assertEqual(1, len(moves), moves)

    def test_a_review_pair_gets_the_flag_and_the_verdict_item(self):
        shown, script, _, survey = stage_run(
            self, "clean", ["y", "yes", "no"], responses={},
            extra=with_pairs(negligible=False, review=1))
        said = squash(shown)
        formats = squash("\n".join(block(lines_of(shown), "FORMATS")))
        self.assertIn("flag wage.dta and wage.csv differ in other values in 1 "
                      "column (1 row). Recommendation: review them.", formats)
        self.assertIn(f"The model asks for a review: {REASON}", formats)
        self.assertEqual(1, len(self.runner.packets))
        # The question of the data prep agent names the two files.
        self.assertIn("data prep agent about wage.dta, wage.csv", formats)
        self.assertEqual(["Type yes to copy (Enter skips):",
                          "Type yes to run it (Enter skips):",
                          "Type yes to open it (Enter skips):"],
                         script.prompts)
        closing = said[said.index("READY for harmonization-prep"):]
        self.assertIn("wage.dta and wage.csv differ in other values in 1 "
                      "column (1 row). Review them.", closing)
        # The item of today for the same disagreement is gone.
        self.assertNotIn("wage.csv disagrees on", closing)
        self.assertEqual(1, closing.count("wage.dta and wage.csv differ"))
        for name in ("wage.dta", "wage.csv"):
            folder = "Stata" if name.endswith(".dta") else "Original"
            self.assertTrue((master(survey) / "Data" / folder / name)
                            .is_file())

    def test_the_agent_gets_the_names_and_the_counts(self):
        _, script, _, _ = stage_run(
            self, "clean", ["y", "", "yes"], responses={},
            extra=with_pairs(negligible=False, review=1))
        self.assertEqual([], self.runner.packets)
        # The fixtures refuse the chat and keep its command.
        [command] = script.refused
        ask = command[command.index("--ask") + 1]
        self.assertEqual("readiness", command[command.index("--stage") + 1])
        self.assertIn("Help me with wage.dta, wage.csv.", ask)
        self.assertIn("wage.dta and wage.csv differ in other values in 1 "
                      "column (1 row).", ask)
        for value in VALUES:
            self.assertNotIn(value, ask)

    def test_no_keyboard_asks_nothing_and_sends_nothing(self):
        shown, script, _, survey = stage_run(
            self, "clean", ["y"], responses={}, keyboard=False,
            extra=with_pairs(negligible=True, review=1))
        formats = squash("\n".join(block(lines_of(shown), "FORMATS")))
        self.assertIn(" ".join(fa.NO_KEYBOARD.split()), formats)
        self.assertIn("No person is at the keyboard, so no file moved.",
                      formats)
        self.assertIn("flag wage.dta and wage.csv differ", formats)
        self.assertNotIn("billable step", formats)
        self.assertEqual(["Type yes to copy (Enter skips):"], script.prompts)
        self.assertEqual([], self.runner.packets)
        self.assertTrue((master(survey) / "Data" / "Original" / "pid.csv")
                        .is_file())
        closing = squash(shown)[squash(shown).index(
            "READY for harmonization-prep"):]
        self.assertIn("wage.dta and wage.csv differ in other values", closing)

    def test_back_after_a_no_asks_the_box_again(self):
        shown, script, _, _ = stage_run(
            self, "clean", ["y", "no", "back", "yes", "no"], responses={},
            extra=with_pairs(negligible=False, review=1))
        self.assertIn("back to the billable step: examine the formats that "
                      "disagree", squash(shown))
        self.assertEqual(2, script.prompts.count(
            "Type yes to run it (Enter skips):"))
        self.assertEqual(1, len(self.runner.packets))


if __name__ == "__main__":
    unittest.main()
