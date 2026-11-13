"""The [s] talk reads a message of several lines on the screen of a run.

Added (2026-10-16, multi-line messages). Owner, 2026-10-16: "yes, i want
that alt + enter for a new line that makes sense". On the terminal screen
of a run (card_conversation.terminal_screen), the message of the talk reads
through ui.ask_message. A test or a scripted screen keeps screen.ask. The
card keys and the other questions keep screen.ask on every screen. A blank
line inside a message does not end the talk, and an empty message still
ends it. The message keeps its line breaks in the request and in the card
log.

The GEO tests use the section fixture of test_section_run.py through
test_card_log_talk.py. A scripted runner answers each turn, so no model
call and no network call happen. Every message is invented. Each rule is
tested in both directions.

CHANGED (2026-10-22, chat box): the message is typed in the chat box of
ui.ask_message, which gets TALK_PLACEHOLDER, and the hint line of the keys
sits under the box, so the talk prints no hint line.
"""
from __future__ import annotations

import io
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import plan_page  # noqa: E402
import test_card_log_talk as log_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import ui  # noqa: E402

THREE_LINES = "line one\n\nline three"


def texts(value) -> list[str]:
    """Every text inside an opening."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in texts(item)]
    if isinstance(value, (list, tuple)):
        return [text for item in value for text in texts(item)]
    return []


class _Terminal:
    """A stream that says it is a terminal and keeps what is written."""

    def __init__(self) -> None:
        self.written = io.StringIO()

    def isatty(self) -> bool:
        return True

    def write(self, text: str) -> int:
        return self.written.write(text)

    def flush(self) -> None:
        pass


class _Pipe(_Terminal):
    def isatty(self) -> bool:
        return False


class TheTerminalScreenTests(unittest.TestCase):

    def screen(self, **kwargs) -> plan_page.Screen:
        kwargs.setdefault("stream", _Terminal())
        return plan_page.Screen(plain=True, **kwargs)

    def test_the_screen_of_a_run_on_a_terminal_is_a_terminal_screen(self):
        with mock.patch.object(card_conversation.sys, "stdin", _Terminal()):
            self.assertTrue(card_conversation.terminal_screen(self.screen()))

    def test_a_scripted_or_piped_screen_is_not(self):
        with mock.patch.object(card_conversation.sys, "stdin", _Terminal()):
            self.assertFalse(card_conversation.terminal_screen(
                self.screen(ask=lambda prompt: "")))
            self.assertFalse(card_conversation.terminal_screen(
                self.screen(say=lambda line: None)))
            self.assertFalse(card_conversation.terminal_screen(
                self.screen(stream=_Pipe())))
            self.assertFalse(card_conversation.terminal_screen(object()))
        with mock.patch.object(card_conversation.sys, "stdin", _Pipe()):
            self.assertFalse(card_conversation.terminal_screen(self.screen()))

    def test_a_terminal_screen_reads_with_ask_message(self):
        screen = self.screen()
        seen = []

        def ask_message(prompt, **kwargs):
            seen.append((prompt, kwargs, screen.asking))
            return THREE_LINES

        with mock.patch.object(ui, "multiline_ready", return_value=True), \
                mock.patch.object(ui, "ask_message", side_effect=ask_message), \
                mock.patch.object(screen, "ask",
                                  side_effect=AssertionError("screen.ask")):
            self.assertEqual(THREE_LINES,
                             card_conversation._talk_message(screen, True))
        # CHANGED (2026-10-22, chat box): the box also gets the placeholder
        # of the talk. The test checked {"color": False} alone.
        self.assertEqual([(card_conversation.TALK_QUESTION,
                           {"color": False,
                            "placeholder": card_conversation.TALK_PLACEHOLDER},
                           True)], seen)
        self.assertIn("press Enter to end the talk",
                      card_conversation.TALK_PLACEHOLDER)
        self.assertFalse(screen.asking)

    def test_the_first_box_of_an_unresolved_card_has_its_own_texts(self):
        # Added (2026-11-12, chat box first). Owner, 2026-11-12: "it doesnt
        # let me ask a question... it just auto-prompts for me". In the
        # first box of an unresolved card an empty Enter starts the agent,
        # so the box and the one-line question say that, and they do not
        # say that Enter ends the talk.
        screen = self.screen()
        seen = []

        def ask_message(prompt, **kwargs):
            seen.append((prompt, kwargs))
            return ""

        with mock.patch.object(ui, "multiline_ready", return_value=True), \
                mock.patch.object(ui, "ask_message", side_effect=ask_message):
            self.assertEqual("", card_conversation._talk_message(
                screen, True, first_unresolved=True))
        self.assertEqual([(card_conversation.RESOLVE_QUESTION,
                           {"color": False,
                            "placeholder": card_conversation.RESOLVE_PLACEHOLDER})],
                         seen)
        self.assertEqual("Ask the agent about this card, or press Enter and "
                         "the agent tries to resolve it",
                         card_conversation.RESOLVE_PLACEHOLDER)
        self.assertEqual(card_conversation.RESOLVE_PLACEHOLDER + ": ",
                         card_conversation.RESOLVE_QUESTION)
        self.assertNotIn("end", card_conversation.RESOLVE_PLACEHOLDER)
        # A screen that is no terminal asks the same question in one line.
        asked = []
        plain = self.screen(ask=lambda prompt: asked.append(prompt) or "")
        with mock.patch.object(ui, "ask_message",
                               side_effect=AssertionError("ask_message")):
            self.assertEqual("", card_conversation._talk_message(
                plain, False, first_unresolved=True))
            self.assertEqual("", card_conversation._talk_message(plain, False))
        self.assertEqual([card_conversation.RESOLVE_QUESTION,
                          card_conversation.TALK_QUESTION], asked)

    def test_the_end_of_input_gives_none(self):
        screen = self.screen()
        with mock.patch.object(ui, "multiline_ready", return_value=True), \
                mock.patch.object(ui, "ask_message", side_effect=EOFError):
            self.assertIsNone(card_conversation._talk_message(screen, True))
        self.assertFalse(screen.asking)

    def test_a_ctrl_c_goes_up_with_the_question_open(self):
        screen = self.screen()
        with mock.patch.object(ui, "multiline_ready", return_value=True), \
                mock.patch.object(ui, "ask_message",
                                  side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                card_conversation._talk_message(screen, True)
        # As in screen.ask: the run ends the prompt line (survey_run).
        self.assertTrue(screen.asking)

    def test_no_prompt_toolkit_or_no_terminal_keeps_screen_ask(self):
        for terminal, ready in ((True, False), (False, True)):
            screen = self.screen(ask=lambda prompt: "one line")
            with self.subTest(terminal=terminal, ready=ready), \
                    mock.patch.object(ui, "multiline_ready",
                                      return_value=ready), \
                    mock.patch.object(ui, "ask_message",
                                      side_effect=AssertionError("ask_message")):
                self.assertEqual("one line", card_conversation._talk_message(
                    screen, terminal))


class TheTalkTests(log_tests.GeoTalkCase):

    def talk_run(self, *messages, terminal=True):
        """The subnatid1 card gets [s]. On a terminal screen the talk reads
        ``messages`` through ui.ask_message, and the card keys come from
        the scripted screen."""
        script = run_tests.Script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = log_tests.REPLY
        queue = list(messages)
        asked = []
        prompts = []

        def ask_message(prompt, **kwargs):
            asked.append(prompt)
            return queue.pop(0) if queue else None

        def watch(prompt):
            prompts.append(prompt)

        with mock.patch.object(card_conversation, "terminal_screen",
                               return_value=terminal), \
                mock.patch.object(ui, "multiline_ready", return_value=True), \
                mock.patch.object(ui, "ask_message", side_effect=ask_message):
            if terminal:
                code, lines = self.front_door(script, watch, "yes", "s", "a", "a")
            else:
                code, lines = self.front_door(script, watch, "yes", "s",
                                              *messages, "a", "a")
        return script, code, lines, asked, prompts

    def openings(self, script) -> list[dict]:
        return [opening for session in script.sessions
                for opening in session.get("openings") or []
                if opening.get("message_type") in ("card_conversation_task",
                                                   "person_message")]

    def test_a_message_with_a_blank_line_reaches_the_agent_and_the_log(self):
        script, code, lines, asked, prompts = self.talk_run(THREE_LINES, "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # The blank line did not end the talk: the agent got the message,
        # and the talk asked again. The empty message then ended it.
        self.assertEqual([card_conversation.TALK_QUESTION] * 2, asked)
        opening, = self.openings(script)
        self.assertIn(THREE_LINES, texts(opening["person_message"]))
        message, = self.of("person_message")
        # CHANGED (2026-10-27, the card agent): the mode of every message
        # in the log is "change". It was "question". Owner, 2026-10-26: "Yes
        # please" (one session).
        self.assertEqual({"mode": "change", "text": THREE_LINES},
                         message["payload"])
        self.assertEqual(1, len(self.of("agent_reply")))
        # CHANGED (2026-10-22, chat box): the talk prints no hint line; the
        # hint sits under the box. The test checked one hint line after the
        # help line of the talk.
        self.assertIn(card_conversation.TALK_HELP, lines)
        self.assertFalse([line for line in lines if "new line" in line])
        # The card keys came from the screen, never from ask_message.
        self.assertNotIn(card_conversation.TALK_QUESTION, prompts)
        self.assertEqual(["subnatid1 > ", "subnatid1 > ", "urban > "],
                         [prompt for prompt in prompts
                          if prompt.endswith(" > ")])

    def test_two_messages_of_several_lines_each_go_to_the_agent(self):
        script, code, lines, asked, _ = self.talk_run(
            "first\nquestion", "second\nquestion", "")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["first\nquestion", "second\nquestion"],
                         [event["payload"]["text"]
                          for event in self.of("person_message")])
        self.assertEqual(3, len(asked))

    def test_an_empty_message_of_spaces_and_line_breaks_ends_the_talk(self):
        script, code, lines, asked, _ = self.talk_run(" \n  \n")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, len(asked))
        self.assertEqual([], self.of("person_message"))
        self.assertEqual([], self.openings(script))

    def test_the_end_of_input_ends_the_talk(self):
        script, code, lines, asked, _ = self.talk_run()
        self.assertEqual(1, len(asked))
        self.assertEqual([], self.of("person_message"))

    def test_a_scripted_screen_keeps_screen_ask_and_shows_no_hint(self):
        # The other direction: the screen of the tests is no terminal
        # screen, so the talk reads with screen.ask, as before.
        script, code, lines, asked, prompts = self.talk_run(
            THREE_LINES, "", terminal=False)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], asked)
        self.assertIn(card_conversation.TALK_QUESTION, prompts)
        # CHANGED (2026-10-22, chat box): the old hint constant is gone, so
        # the test checks the words of the new hint line.
        self.assertFalse([line for line in lines if "new line" in line])
        message, = self.of("person_message")
        self.assertEqual(THREE_LINES, message["payload"]["text"])


if __name__ == "__main__":
    unittest.main()
