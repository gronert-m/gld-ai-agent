"""The next card in the background.

Added (2026-11-21, the next card in the background). While the person reads
a card, a thread computes the result and the checks of the next card in
card order. It sends no model request and writes no file. The next card
uses that result only when each input of its computation is equal to the
input of now, so a new decision on an earlier card drops it.

Most tests force the thread: it starts at once (EARLY_DELAY 0), and each
scripted answer waits until the thread is done. So the next card always
finds a finished result, as it does after a person reads a card.

The surveys, the columns, the ages, the values, the weights and the
decisions are INVENTED. A scripted runner plays the model, so no model call
and no network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks", HERE.parents[1] / "benchmarks" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import general_tools  # noqa: E402
import pandas as pd  # noqa: E402
import proposal_runtime  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import survey_run  # noqa: E402
import test_benchmark_recalculate as recalc_tests  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402

# A guard against a hang in seconds, not a measurement.
WAIT = 60


class Recorder:
    """Each holder of the early card in a run, each start and each take."""

    def __init__(self) -> None:
        self.cards: list[section_run._EarlyCard] = []
        self.entries: list[tuple[str, section_run._EarlyEntry]] = []
        self.taken: list[tuple[str, bool]] = []

    def factory(self) -> type:
        recorder = self

        class Recorded(section_run._EarlyCard):
            def __init__(self) -> None:
                super().__init__()
                recorder.cards.append(self)

            def start(self, attempt, makes):
                super().start(attempt, makes)
                recorder.entries.append((Path(attempt).parent.parent.name, self._entry))

            def take(self, plan):
                found = super().take(plan)
                recorder.taken.append((plan.attempt.parent.parent.name, found is not None))
                return found

        return Recorded

    def settle(self) -> None:
        """Wait until each computation in the background is done."""
        for _name, entry in list(self.entries):
            entry.planned.wait(WAIT)
            for guess in entry.guesses:
                guess.done.wait(WAIT)

    def of(self, variable: str) -> list[section_run._EarlyEntry]:
        return [entry for name, entry in self.entries if name == variable]

    @property
    def used(self) -> int:
        return sum(card.used for card in self.cards)


@contextlib.contextmanager
def thread_mode(recorder: Recorder | None, *, delay: float = 0.0):
    """The thread on (with ``recorder``) or off (None)."""
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.object(section_run, "EARLY_CARD",
                                              recorder is not None))
        stack.enter_context(mock.patch.object(section_run, "EARLY_DELAY", delay))
        if recorder is not None:
            stack.enter_context(mock.patch.object(section_run, "_EarlyCard",
                                                  recorder.factory()))
        yield


def settled(recorder: Recorder, ask):
    """``ask`` after the thread is done, as a person who reads the card."""
    def call(prompt):
        recorder.settle()
        return ask(prompt)
    return call


def young(self, *, duplicate_key=False):
    """The INVENTED frame of test_payload_builder with two young people, so
    the minimum labor age changes the labor status of a person."""
    return pd.DataFrame({
        "hhid": [1, 1, 2, 2], "pid": [1, 2, 1, 2],
        "respondent_name": ["Alice", "Bob", "Alice", "Bob"],
        "digit_code": ["01", "02", "01", "02"],
        "q_work": [1, 2, 1, 2], "age": [12, 16, 35, 48],
        "weight": [1.25, 1.50, 0.75, 2.0]})


class _Survey(rf.RunCase):
    """A holder of the fixture only. It is no test."""

    __test__ = False

    def runTest(self):
        pass


def answers_for(plan: dict[str, list] | None = None) -> list:
    """The answers of rf.card_answers, with the answers of ``plan`` in place
    of the answer of each card that it names."""
    plan = plan or {}
    answers: list = []
    for name, answer in zip(rf.card_names(), rf.card_answers()):
        answers += plan.get(name, [answer])
    return answers


def card_of(text: str, title: str) -> str:
    """The lines of the last card with ``title``, up to its key question."""
    start = text.rindex(title)
    return text[start:text.index(" > ", start)]


class WholeRunCase(unittest.TestCase):
    """The whole run of run_fixtures on a new INVENTED survey for each call."""

    def whole_run(self, answers, *, early: bool, script=None, frame=None):
        case = _Survey()
        with mock.patch.object(payload_fixtures.PayloadBuilderTests, "frame",
                               frame or payload_fixtures.PayloadBuilderTests.frame):
            case.setUp()
        self.addCleanup(case.doCleanups)
        recorder = Recorder()
        ask, lines, held = case.answers(*answers)
        if early:
            ask = settled(recorder, ask)
        with thread_mode(recorder if early else None):
            code = survey_run.run(case.survey, say=lines.append, ask=ask,
                                  runner_factory=(script or rf.RunScript()).factory)
            recorder.settle()
        text = "\n".join(lines).replace(str(case.survey), "<survey>")
        return code, text, held, recorder, case.survey

    def same_run(self, answers, *, script=None, frame=None, make_script=None):
        """The run without the thread and the run with it, on two new
        surveys with the same answers."""
        def a_script():
            return make_script() if make_script is not None else script
        off = self.whole_run(answers, early=False, script=a_script(), frame=frame)
        on = self.whole_run(answers, early=True, script=a_script(), frame=frame)
        self.assertEqual(0, off[0], off[1])
        self.assertEqual([], off[2])
        self.assertEqual(off[0], on[0], on[1])
        self.assertEqual([], on[2])
        return off, on


class TheSameCardsTests(WholeRunCase):
    def test_the_cards_with_the_thread_are_the_cards_without_it(self):
        off, on = self.same_run(answers_for())
        # Each line of each card is the same, byte for byte. The files of
        # two runs are not compared: each run makes its own proposal
        # revisions, also with no thread.
        self.assertEqual(off[1], on[1])
        recorder = on[3]
        # The thread gave results, and the cards used them: the guess of an
        # approval (urban after subnatid1, lstatus after minlaborage) and the
        # guess of a skip (marital after male).
        self.assertGreater(recorder.used, 0)
        for name in ("urban", "lstatus", "icls_v", "marital"):
            self.assertIn((name, True), recorder.taken, name)

    def test_a_run_without_the_thread_makes_no_early_card(self):
        recorder = Recorder()
        with mock.patch.object(section_run, "_EarlyCard", recorder.factory()):
            code, text, held, _unused, _survey = self.whole_run(answers_for(), early=False)
        self.assertEqual(0, code, text)
        self.assertEqual([], recorder.cards)

    def test_a_card_answered_at_once_waits_for_no_thread(self):
        # The thread waits EARLY_DELAY before it starts. Here the delay is
        # longer than the run, and each answer comes at once, so no
        # computation begins, and the run does not wait for the delay.
        recorder = Recorder()
        case = _Survey()
        case.setUp()
        self.addCleanup(case.doCleanups)
        ask, lines, held = case.answers(*answers_for())
        began = time.monotonic()
        with thread_mode(recorder, delay=WAIT):
            code = survey_run.run(case.survey, say=lines.append, ask=ask,
                                  runner_factory=rf.RunScript().factory)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertLess(time.monotonic() - began, WAIT)
        self.assertGreater(len(recorder.entries), 0)
        self.assertEqual(0, recorder.used)
        self.assertTrue(all(not entry.begun for _name, entry in recorder.entries))


class TheChangedEarlierCardTests(WholeRunCase):
    """minlaborage, then lstatus, on the INVENTED ages 12, 16, 35 and 48."""

    LSTATUS = "Labour (LS) 2/3 - lstatus"

    def talk_script(self):
        script = rf.RunScript()
        # INVENTED: the talk on the minlaborage card gives the age 10.
        script.talk_with = lambda opening, first: [(
            "submit_variable_proposal",
            {"variable": "minlaborage", "proposal": rf.fixed_value("minlaborage", 10)})]
        return script

    def test_a_changed_earlier_card_shows_its_new_numbers_on_the_next_card(self):
        answers = answers_for({"minlaborage": ["s", "Use 10, please.", "", "a"]})
        off, on = self.same_run(answers, make_script=self.talk_script, frame=young)
        self.assertEqual(off[1], on[1])
        card = card_of(on[1], self.LSTATUS)
        # With the age 10 nobody is below the minimum labor age.
        self.assertIn("labor-age rule missing when approved age < minlaborage or "
                      "blank: 0 people", card)
        recorder = on[3]
        early, *later = recorder.of("lstatus")
        # The thread computed lstatus while the first minlaborage card (the
        # age 15 of the fill) showed. Its first guess, an approval of the
        # age 15, holds other numbers: the person of age 12 is below the
        # minimum labor age. The card did not use it.
        self.assertTrue(later)
        self.assertTrue(early.dropped)
        self.assertEqual(2, len(early.guesses))
        approval = early.guesses[0].computed
        self.assertIsNotNone(approval)
        final = json.loads(self.current_result(on[4], "lstatus"))["result_revision"]
        self.assertNotEqual(final, approval[1].result.result_revision)
        self.assertEqual(1, list(approval[1].result.after["lstatus"]).count(None))

    def test_a_decision_that_no_guess_holds_computes_the_next_card_again(self):
        # [m] on the minlaborage card puts an all-missing column in the
        # store. The thread guessed an approval and a store with no column,
        # so neither guess fits, and the lstatus card computes again.
        off, on = self.same_run(answers_for({"minlaborage": ["m"]}), frame=young)
        self.assertEqual(off[1], on[1])
        self.assertIn("minlaborage > m", on[1])
        early = on[3].of("lstatus")
        self.assertEqual(1, len(early))
        self.assertEqual(2, len(early[0].guesses))
        self.assertIn(("lstatus", False), on[3].taken)
        self.assertNotIn(("lstatus", True), on[3].taken)

    def test_an_earlier_card_with_no_change_gives_its_early_result(self):
        # The other direction: with no talk the lstatus card uses the result
        # of the thread, and it shows the numbers of the age 15.
        off, on = self.same_run(answers_for(), frame=young)
        self.assertEqual(off[1], on[1])
        self.assertIn(("lstatus", True), on[3].taken)
        self.assertIn("labor-age rule missing when approved age < minlaborage or "
                      "blank: 1 person", card_of(on[1], self.LSTATUS))

    @staticmethod
    def current_result(survey: Path, variable: str) -> bytes:
        attempts = (survey / payload_fixtures.HARMONIZED / "Work" / "harmonization"
                    / "variables" / variable / "attempts")
        found = [path for path in sorted(attempts.iterdir()) if (path / "result.json").is_file()]
        return (found[-1] / "result.json").read_bytes()


class TheDropTests(WholeRunCase):
    def test_r_drops_the_early_result(self):
        # [r] on the minlaborage card, Enter, then [a].
        off, on = self.same_run(answers_for({"minlaborage": ["r", "", "a"]}))
        self.assertEqual(off[1], on[1])
        self.assertIn("minlaborage > r", on[1])
        recorder = on[3]
        first, second = recorder.of("lstatus")
        self.assertTrue(first.dropped)
        # The card of lstatus used the result that the second show of the
        # minlaborage card started.
        self.assertIn(("lstatus", True), recorder.taken)
        self.assertEqual(1, recorder.taken.count(("lstatus", True)))
        self.assertEqual(2, len(recorder.of("lstatus")))
        self.assertIsNot(first, second)

    def test_go_back_drops_the_early_result(self):
        # The talk on the lstatus card goes back to minlaborage. The thread
        # had started icls_v while the lstatus card showed.
        answers = answers_for({"lstatus": ["s", "Go back to minlaborage.", "a", "a"]})
        off, on = self.same_run(answers, make_script=self.go_script)
        self.assertEqual(off[1], on[1])
        self.assertIn(card_conversation.GO_LINE.format(variable="minlaborage"), on[1])
        recorder = on[3]
        first, *later = recorder.of("icls_v")
        self.assertTrue(first.dropped)
        self.assertTrue(later)
        self.assertIn(("icls_v", True), recorder.taken)

    @staticmethod
    def go_script():
        script = rf.RunScript()
        script.talk_with = lambda opening, first: [
            (general_tools.GO_TOOL, {"variable": "minlaborage"})]
        return script


class TheWeightTests(recalc_tests.TheRunCardTests):
    """The test of the stored benchmarks after a new weight, with the thread.
    The urban card of the GEO run uses the result that the thread computed
    while the subnatid1 card showed, and a new weight still updates its
    stored benchmark."""

    def setUp(self):
        super().setUp()
        self.recorder = Recorder()
        mode = thread_mode(self.recorder)
        mode.__enter__()
        self.addCleanup(mode.__exit__, None, None, None)
        answers = self.case.answers

        def answers_with_thread(*given):
            ask, lines = answers(*given)
            return settled(self.recorder, ask), lines

        patch = mock.patch.object(self.case, "answers", answers_with_thread)
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_urban_card_of_the_run_follows_a_new_weight(self):
        super().test_the_urban_card_of_the_run_follows_a_new_weight()
        self.assertIn(("urban", True), self.recorder.taken)


class TheStopTests(WholeRunCase):
    """A stop on a card while the thread computes the next card."""

    def stop_run(self, stop):
        """Run until the subnatid1 card, block the thread inside the next
        card, and answer the subnatid1 card with ``stop``."""
        case = _Survey()
        case.setUp()
        self.addCleanup(case.doCleanups)
        answers = []
        for name, answer in zip(rf.card_names(), rf.card_answers()):
            if name == "subnatid1":
                break
            answers.append(answer)
        recorder = Recorder()
        entered, release = threading.Event(), threading.Event()
        real = proposal_runtime.run_submission

        def blocked(arguments, *args, **kwargs):
            # Only the computation of urban in the thread waits.
            if threading.current_thread().name == "next card" \
                    and arguments.get("variable") == "urban":
                entered.set()
                release.wait(WAIT)
            return real(arguments, *args, **kwargs)

        ask, lines, held = case.answers(*answers)
        result: dict[str, object] = {}

        def call(prompt):
            if str(prompt).rstrip().endswith("subnatid1 >"):
                result["entered"] = entered.wait(WAIT)
                return stop()
            return ask(prompt)

        def work():
            with thread_mode(recorder), \
                    mock.patch.object(proposal_runtime, "run_submission", blocked):
                result["code"] = survey_run.run(
                    case.survey, say=lines.append, ask=call,
                    runner_factory=rf.RunScript().factory)

        runner = threading.Thread(target=work)
        runner.start()
        runner.join(WAIT)
        stopped = not runner.is_alive()
        # The thread of the next card still waits now. Let it go, and wait
        # for it, so the survey folder can go.
        release.set()
        runner.join(WAIT)
        for thread in threading.enumerate():
            if thread.name == "next card":
                thread.join(WAIT)
        self.assertTrue(result.get("entered"), "\n".join(lines))
        return stopped, result.get("code"), "\n".join(lines), recorder

    def test_the_end_of_input_during_the_thread_ends_the_run(self):
        stopped, code, text, recorder = self.stop_run(lambda: None)
        self.assertTrue(stopped, text)
        self.assertEqual(survey_run.REVIEW_PENDING, code, text)
        self.assertEqual("urban", recorder.entries[-1][0])
        self.assertTrue(recorder.entries[-1][1].dropped)
        self.assertNotIn("urban", [name for name, _used in recorder.taken])

    def test_ctrl_c_during_the_thread_ends_the_run(self):
        def interrupt():
            raise KeyboardInterrupt

        stopped, code, text, _recorder = self.stop_run(interrupt)
        self.assertTrue(stopped, text)
        self.assertEqual(survey_run.INTERRUPTED, code, text)


class TheSameRuleTests(unittest.TestCase):
    """_same, the rule that compares two inputs of a computation."""

    def test_equal_values_of_the_same_types_are_the_same(self):
        column = [1, 2.5, "a", None, True]
        self.assertTrue(section_run._same(column, list(column)))
        self.assertTrue(section_run._same({"a": [1, 2], "b": (3, "x")},
                                          {"a": [1, 2], "b": (3, "x")}))
        nan = float("nan")
        self.assertTrue(section_run._same([nan], [nan]))
        self.assertTrue(section_run._same(frozenset({"a", "b"}), frozenset({"b", "a"})))

    def test_values_that_equal_with_another_type_are_not_the_same(self):
        self.assertFalse(section_run._same([1], [1.0]))
        self.assertFalse(section_run._same([1], [True]))
        self.assertFalse(section_run._same([0.0], [-0.0]))
        self.assertFalse(section_run._same([float("nan")], [float("nan")]))
        self.assertFalse(section_run._same((1, 2), [1, 2]))
        self.assertFalse(section_run._same(frozenset({1}), frozenset({1.0})))

    def test_another_order_of_the_keys_is_not_the_same(self):
        self.assertFalse(section_run._same({"a": 1, "b": 2}, {"b": 2, "a": 1}))
        self.assertFalse(section_run._same([1, 2, 3], [1, 2]))


if __name__ == "__main__":
    unittest.main()
