"""A stray stop key at a question does not end the run.

Added (2026-11-14, stray stop key). Owner, 2026-11-13: "it asked me if i
want to terminate session then i said no, then it ended the whole thing."
A Ctrl+C (or a Ctrl+Break on Windows) at a question of plan_page.Screen.ask
asks inside the tool if the person wants to stop the run, after the first
card of the screen. A typed yes, the
end of input or a second stop key ends the run as before. Any other answer
asks the first question again. While the agent works on a message, no
question shows, and a stop key goes up as before.

CHANGED (2026-11-14, stop key in the chat box): the chat box of the talk
(ui.ask_message on a terminal) asks the same question. There, a plain
Ctrl+C still clears the draft, so the key is a Ctrl+Break on Windows.
Each test fails, and does not stop the test session, when a
KeyboardInterrupt escapes it.

A fake ask raises the KeyboardInterrupt, so no terminal and no key is
needed. Every answer is invented. No model call and no network call happen.
"""
from __future__ import annotations

import os
import signal
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import functools  # noqa: E402

import card_conversation  # noqa: E402
import plan_page  # noqa: E402
import ui  # noqa: E402 - Codes/readiness

KEY = "Type a, e, s or q: "
STOP = "Stop the run? Your cards are saved. Type yes to stop, or press Enter to go on."


def fake_ask(answers):
    """An ask that gives the answers in turn. The value KeyboardInterrupt
    raises it, as a stop key does. Each prompt goes into ``prompts``."""
    prompts: list[str] = []
    queue = list(answers)

    def ask(prompt):
        prompts.append(prompt)
        answer = queue.pop(0)
        if answer is KeyboardInterrupt:
            raise KeyboardInterrupt
        if answer is EOFError:
            raise EOFError
        return answer
    return ask, prompts


def screen_for(ask, card_shown: bool = True) -> plan_page.Screen:
    """A screen that showed a card (proposal_review.card_box sets
    ``survey_shown``), or no card yet."""
    screen = plan_page.Screen(say=lambda line: None, ask=ask)
    screen.survey_shown = card_shown
    return screen


def no_escape(test):
    """Added (2026-11-14, stop key in the chat box). A KeyboardInterrupt
    that escapes the test fails the test. Without this, pytest stops the
    whole session at the first missing fix."""
    @functools.wraps(test)
    def run(self):
        try:
            test(self)
        except KeyboardInterrupt:
            self.fail("A KeyboardInterrupt escaped the test.")
    return run


# Windows has no SIGUSR1. The tests that use it as the stand-in for
# SIGBREAK skip there.
needs_sigusr1 = unittest.skipUnless(hasattr(signal, "SIGUSR1"),
                                    "this system has no SIGUSR1")


class StopKeyTests(unittest.TestCase):

    @no_escape
    def test_no_brings_the_same_prompt_back(self):
        for answer in ("", "no", "n"):
            ask, prompts = fake_ask([KeyboardInterrupt, answer, "a"])
            with self.subTest(answer=answer):
                self.assertEqual(screen_for(ask).ask(KEY), "a")
                self.assertEqual(len(prompts), 3)
                self.assertEqual(prompts[0], KEY)
                self.assertIn(STOP, prompts[1])
                self.assertEqual(prompts[2], KEY)

    @no_escape
    def test_yes_ends_the_run(self):
        for answer in ("yes", " YES "):
            ask, prompts = fake_ask([KeyboardInterrupt, answer])
            screen = screen_for(ask)
            with self.subTest(answer=answer), \
                    self.assertRaises(KeyboardInterrupt):
                screen.ask(KEY)
            self.assertIn(STOP, prompts[1])
            # As before a stop: the prompt is open, so the run ends its line.
            self.assertTrue(screen.asking)

    @no_escape
    def test_end_of_input_or_a_second_key_ends_the_run(self):
        for second in (EOFError, None, KeyboardInterrupt):
            ask, prompts = fake_ask([KeyboardInterrupt, second])
            with self.subTest(second=second), \
                    self.assertRaises(KeyboardInterrupt):
                screen_for(ask).ask(KEY)
            self.assertEqual(len(prompts), 2)

    @needs_sigusr1
    @no_escape
    def test_no_question_while_a_message_runs(self):
        # The Ctrl+Break handler is active only during the read. During the
        # read, Ctrl+Break gives the question. After the read, while the
        # agent works on a message, Ctrl+Break works as before and no
        # question shows. SIGUSR1 stands in for SIGBREAK, which only
        # Windows has.
        ask, prompts = fake_ask(["", "my message"])
        screen = screen_for(ask)
        sent = []

        def read(prompt):
            if not sent:
                sent.append(True)
                os.kill(os.getpid(), signal.SIGUSR1)
            return ask(prompt)

        screen._ask = read
        # A handler that does nothing, so a missing handler fails the
        # test and does not end the test process.
        previous = signal.signal(signal.SIGUSR1, lambda *args: None)
        self.addCleanup(signal.signal, signal.SIGUSR1, previous)
        before = signal.getsignal(signal.SIGUSR1)
        with mock.patch.object(signal, "SIGBREAK", signal.SIGUSR1,
                               create=True):
            self.assertEqual(screen.ask("Your message: "), "my message")
            self.assertIs(signal.getsignal(signal.SIGUSR1), before)
        self.assertIn(STOP, prompts[0])
        self.assertEqual(prompts[1], "Your message: ")
        self.assertFalse(screen.asking)

        # Before the first card, nothing is saved. A stop key ends the run
        # at once, as before.
        ask, prompts = fake_ask([KeyboardInterrupt])
        with self.assertRaises(KeyboardInterrupt):
            screen_for(ask, card_shown=False).ask(KEY)
        self.assertEqual(prompts, [KEY])

    def talk_box(self, answer):
        """Read the chat box of the talk on a terminal. The fake chat box
        raises the stop key at the first read and gives "my text" at the
        second read. ``handler_set`` records if the break handler is set
        during each read. ``prompts`` holds the prompts of the screen.
        SIGUSR1 stands in for SIGBREAK, which only Windows has."""
        ask, self.prompts = fake_ask([answer])
        self.screen = screen_for(ask)
        self.handler_set = handler_set = []

        def ask_message(prompt, **kwargs):
            handler_set.append(signal.getsignal(signal.SIGUSR1)
                               is plan_page._break_to_interrupt)
            if len(handler_set) == 1:
                raise KeyboardInterrupt
            return "my text"

        previous = signal.signal(signal.SIGUSR1, lambda *args: None)
        self.addCleanup(signal.signal, signal.SIGUSR1, previous)
        before = signal.getsignal(signal.SIGUSR1)
        with mock.patch.object(signal, "SIGBREAK", signal.SIGUSR1,
                               create=True), \
                mock.patch.object(ui, "multiline_ready", return_value=True), \
                mock.patch.object(ui, "ask_message", side_effect=ask_message):
            try:
                return card_conversation._talk_message(self.screen, True)
            finally:
                self.assertIs(signal.getsignal(signal.SIGUSR1), before)

    @needs_sigusr1
    @no_escape
    def test_no_in_the_chat_box_reads_the_box_again(self):
        self.assertEqual(self.talk_box("no"), "my text")
        self.assertEqual(len(self.prompts), 1)
        self.assertIn(STOP, self.prompts[0])
        self.assertEqual(self.handler_set, [True, True])
        self.assertFalse(self.screen.asking)

    @needs_sigusr1
    @no_escape
    def test_yes_in_the_chat_box_ends_the_run(self):
        with self.assertRaises(KeyboardInterrupt):
            self.talk_box("yes")
        # The stop question showed, and the box was read one time only.
        self.assertEqual(len(self.prompts), 1)
        self.assertIn(STOP, self.prompts[0])
        self.assertEqual(self.handler_set, [True])


if __name__ == "__main__":
    unittest.main()
