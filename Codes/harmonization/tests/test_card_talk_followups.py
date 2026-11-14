"""The [s] conversation follow-ups of 2026-10-02 and the short text table.

Added (2026-10-02, items 5 to 9 of the agent follow-ups brief). The owner's
words:
- Item 5: "in the spawn agent, can you change the color of the 'Ask the
  agent a question ...' into someting else because i mix that up with the
  response".
- Item 6: "how do i escape when a run is onoing? lets say i have a question
  then i sent it to the agent, and i dont like it to check it".
- Item 7: "it should just do what i told it to do".
- Item 8: "I thought i have already fixed this with the previous chats where
  the responses are more formatted see readiness and prep chats".
- Item 9: "For wave it should tabulate it not do this".

The golden files golden/talk-screen-plain.txt, golden/talk-screen-styled.txt,
golden/text-table-plain.txt and golden/text-table-styled.txt are new. No
other golden file changed. Write them again with
``python test_card_talk_followups.py --write-golden`` only after a reviewed
change of the screen.

CHANGED (2026-10-02, blue labels): text-table-styled.txt was written again
once with --write-golden. Owner, 2026-10-02: "no i like the blue". Its
seven label lines (line 2, "NUMBERS", and lines 3 to 8, the empty label
column of the next rows) have "\x1b[36m" in place of "\x1b[35m". No other
line and no other golden file of this test changed.

CHANGED (2026-10-02, one fact a line and card cuts): text-table-plain.txt
and text-table-styled.txt were written again once with --write-golden.
Owner, 2026-10-02: "Card universe line two lines yes" and "Yes to the four
options in screen report". In both files, line 2 "universe: everyone, 9
people asked" (styled: with a dim " · ") becomes two lines, "universe
everyone" and "people asked   9". Lines 6 to 8, the line of dashes, "not
asked (outside the universe) 0" and "of which answered anyway 0", are gone,
because the universe is everyone and both counts are zero. Lines 3 to 5,
the three value rows, do not change. No other golden file of this test
changed.

CHANGED (2026-10-03, compare): talk-screen-plain.txt and talk-screen-styled.txt
were written again once with --write-golden. Owner, 2026-10-03: "when i
spawned an agent, it just started readin g the questionnaire files and
started doing the find again? Thats wrong", and the brief: drop "check" and
"find" from the look-up words and add the comparison words. In both files
only line 1, the help line, changed: it names "look up, search,
questionnaire, codebook, page, document" for the documents and "compare,
comparison, benchmark, official report, WDI, ILOSTAT" for the published
figures. The other lines and the text-table files did not change.

CHANGED (2026-10-03, landing of hotfix and compare): the hotfix wrote line 1
of talk-screen-plain.txt and talk-screen-styled.txt as "(look, search,
questionnaire, codebook, page, document)". Owner, 2026-10-03: "when i
spawned an agent, it just started readin g the questionnaire files and
started doing the find again? Thats wrong". The stack keeps the help line
of the compare build above. The four golden files were written again once
with --write-golden on the stack, and they are equal byte for byte to the
files of the compare build.

The GEO tests use the section fixture of test_section_run.py. A scripted
runner answers each turn, so no model call and no network call happen.
Every message, reply and value is invented. Each rule is tested in both
directions.

CHANGED (2026-10-02, Escape stops one message). Owner, 2026-10-02: "can we
not use control C to stop one message can we use escape?". The stop tests
press Escape on a fake key source (FakeKeys) or on a real pseudo-terminal
while the fake runner blocks in the worker thread. A Ctrl-C is a real
SIGINT to this process, and it stops the run. The rule of a second Ctrl-C
within 2 seconds goes, so its two tests go: two cuts in a row now cut two
messages. The help line of the golden screens says "Esc stops this
message." The fake runner of a blocked turn now gives the row of the
blocked request when it is released (a late reply), so a turn that nobody
cut passes the request audit.

CHANGED (2026-10-08, no word triggers): talk-screen-plain.txt and
talk-screen-styled.txt were written again once with --write-golden. Owner,
2026-10-08: "Agree let th emodel judge by meaning not word rules. please no
word triggers...". In both files only line 1, the help line, changed: it
was the long line that named the look-up words, the comparison words and
the earlier-year words, and it is now "The agent reads the documents, other
GLD years and published figures when it judges them useful. Esc stops this
message." The other lines and the text-table files did not change. The
tests of the look-up words now assert that every message offers the
document tools; each changed test says what it asserted before.

CHANGED (2026-10-28, card bullets): in talk-screen-styled.txt only lines 7
to 9 changed. The bullet of each list item is "\x1b[36m • " (the cyan of
the card bullets) in place of "\x1b[1;33m • " (bold yellow). The words and
every other line, and the other three golden files, did not change.

CHANGED (2026-11-04, card spacing): text-table-plain.txt and
text-table-styled.txt were written again once. Owner, 2026-11-04: "Need
more white space in that card. Its all packed text." In both files one
blank line is new: line 3, after the thin rule of NUMBERS. The words and
every other line, and the two talk-screen files, did not change.
"""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import re
import signal
import sys
import threading
import time
import unittest
from unittest import mock

# CHANGED (2026-10-10, kb-windows-paths): C7 of the KB chain runs this file
# on the Windows laptop. Windows has no pty and no termios, so the two
# imports stopped the whole file there. TheRealTerminalTests need them and
# skip on Windows. On Windows, os.kill(pid, SIGINT) sends no Ctrl-C:
# Python ends the process (TerminateProcess, exit code 2), and the whole
# test run stops. The six tests that press Ctrl-C with os.kill skip on
# Windows. On the Mac every test runs as before.
try:
    import pty
    import termios
except ImportError:
    pty = termios = None
WINDOWS = sys.platform == "win32"
presses_ctrl_c = unittest.skipIf(
    WINDOWS, "os.kill(pid, SIGINT) ends the whole process on Windows")
needs_a_pty = unittest.skipIf(
    pty is None or termios is None, "Windows has no pty and no termios")

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card_conversation  # noqa: E402
import escape_keys  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport  # noqa: E402
import readiness_chat  # noqa: E402
import section_session  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import theme  # noqa: E402
import geo_fixtures as geo  # noqa: E402
from test_schema_catalog import age_exact, base  # noqa: E402
import test_variable_card as card_tests  # noqa: E402
from test_variable_executor import copy_proposal  # noqa: E402

GOLDEN = HERE / "golden"
ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
TALK = "card_conversation_task"
RULES = "This session is a conversation with the person"
ASK = card_conversation.TALK_QUESTION
CUT = card_conversation.CUT_LINE
WAIT = card_conversation.WAIT_LINE
# A message with this word blocks in the fake runner until the test
# releases it (CutRunner).
BLOCK = "WAIT"
# The reply of a blocked turn after its release.
WAITED_REPLY = "An invented reply after a wait."
# The answer that stands for a Ctrl-C at the question.
CTRL_C = object()
QUESTION = "Which column gives the region?"
SET = "Set subnatid1 to the region labels of the dataset."
LOOKUP = "Check the questionnaire for the region question."
# An invented reply with the markdown of the owner's photo: bold, code and
# bullets.
MARKDOWN = ("**Region** gives the region. It has `3` codes:\n"
            "- 1 Alpha\n- 2 Beta\n- 3 Gamma\n\n"
            "The labels come from the value labels of the column.")


def theme_env() -> dict[str, str]:
    """The environment of a styled golden screen, as test_lstatus_snapshot
    sets it."""
    held = {key: value for key, value in os.environ.items()
            if key not in ("GLD_PLAIN", "GLD_THEME",
                           "GLD_SKIPPED_QUESTIONNAIRES")}
    held["GLD_GLYPHS"] = "unicode"
    return held


def screen_for(form: str, *answers):
    """A styled or plain screen on a captured stream. The screen decides
    its style and glyphs in the environment of theme_env."""
    stream = fx.Capture(tty=form == "styled")
    with mock.patch.dict(os.environ, theme_env(), clear=True):
        screen = plan_page.Screen(stream=stream,
                                  ask=fx.answering(stream, *answers),
                                  plain=form == "plain", clock=lambda: fx.CLOCK)
    return screen, stream


# ---------------------------------------------------------------------------
# the fake conversation of the golden screen
# ---------------------------------------------------------------------------


class FakeSession:
    """The stand-in of a CardConversation for the screen of talk(): the
    first message gets the markdown reply, the second one is cut.

    CHANGED (2026-10-02, Escape stops one message): ask() takes the key
    options of talk(), and settle() does nothing. Owner: "can we not use
    control C to stop one message can we use escape?"."""

    accepted = stalled = limit_reached = chain_lost = False
    # CHANGED (2026-10-27, the card agent): the fake has no mode and no
    # change request, because the talk has one session with no modes. It
    # had mode = QUESTION_MODE and change_requested = None (2026-10-07). The
    # screen does not change. Owner, 2026-10-26: "Yes please".

    def __init__(self):
        self.messages: list[str] = []

    def ask(self, message, **_options):
        self.messages.append(message)
        if len(self.messages) == 2:
            raise card_conversation.MessageCut()
        return MARKDOWN

    def settle(self, waiting=None):
        return None


def talk_screen(form: str) -> str:
    """The screen of one conversation: the help line, a question with its
    reply, a cut message, and the empty line that ends it.

    CHANGED (2026-10-02, Escape stops one message): talk() has no clock
    argument, because the rule of a second Ctrl-C within 2 seconds goes.
    Owner: "can we not use control C to stop one message can we use
    escape?"."""
    screen, stream = screen_for(form, QUESTION, "Read the codebook too.", "")
    session = FakeSession()
    with mock.patch.dict(os.environ, theme_env(), clear=True), \
            mock.patch.object(card_conversation, "_start",
                              lambda *_args, **_kwargs: session), \
            mock.patch.object(card_conversation, "KEYS", lambda: None):
        ended = card_conversation.talk(
            "invented-survey", None, variable="subnatid1",
            card_attempt="invented-attempt", section="GEO", find={},
            column_loader=None, runner_factory=None, screen=screen,
            status=None)
    assert ended is False
    return stream.getvalue()


def text_table_screen(form: str) -> str:
    """The NUMBERS block of an invented wave result: two quarters and one
    blank."""
    screen, stream = screen_for(form)
    values = ["2023Q4"] * 5 + ["2024Q1"] * 3 + [""]
    result = {"summary": executor.result_summary("wave", values),
              "diagnostics": {"out_of_scope_rows": 0, "scope_unknown_rows": 0,
                              "unmapped_rows": 0, "answered_anyway_rows": 0}}
    review._block(screen, "NUMBERS", review._variable_number_lines(
        screen, base("wave"), result))
    return stream.getvalue()


def golden_texts() -> dict[str, str]:
    texts = {}
    for form in ("plain", "styled"):
        texts[f"talk-screen-{form}.txt"] = talk_screen(form)
        texts[f"text-table-{form}.txt"] = text_table_screen(form)
    return texts


class TheGoldenScreensTests(unittest.TestCase):
    def test_the_screens_match_their_golden_files(self):
        for name, text in golden_texts().items():
            with self.subTest(name=name):
                self.assertEqual((GOLDEN / name).read_text(encoding="utf-8"),
                                 text, f"{name} differs from its golden file")

    def test_the_styled_talk_screen_is_the_same_with_a_newer_rich(self):
        # Added (2026-10-10, kb-c7-win2). In K4 run 7 the owner's Windows
        # laptop had a newer rich, and this golden failed: the list bullets
        # were bold, and the golden has bold yellow. newer_rich() gives the
        # markdown defaults of that version. On origin/harmonization-2, which
        # has no reply theme, this test fails.
        try:
            import rich  # noqa: F401, PLC0415
        except ImportError:
            self.skipTest("rich is needed")
        from test_reply_theme import newer_rich  # noqa: PLC0415 - readiness
        golden = (GOLDEN / "talk-screen-styled.txt").read_text(encoding="utf-8")
        with newer_rich():
            text = talk_screen("styled")
        # CHANGED (2026-10-28, card bullets): the bullet is the cyan of the
        # card screen. It was "\x1b[1;33m • " (bold yellow). A newer rich
        # still gives the same golden, because the theme sets the bullet.
        self.assertIn("\x1b[36m • \x1b[0m1 Alpha", text)
        self.assertNotIn("\x1b[1;33m", text)
        self.assertEqual(golden, text,
                         "talk-screen-styled.txt differs with a newer rich")

    def test_the_list_marks_of_the_reply_box_are_the_card_blue(self):
        """Added (2026-10-28, card bullets). The bullet and the number of a
        list item in the reply box are cyan, as the bullets of the card
        screen, and the words are the words of the chat style. The chats
        keep their own style (ui.reply_theme): the other direction."""
        try:
            from rich.console import Console  # noqa: PLC0415
        except ImportError:
            self.skipTest("rich is needed")
        import io  # noqa: PLC0415
        import ui  # noqa: PLC0415 - Codes/readiness

        reply = "Two lists:\n\n- Alpha\n- Beta\n\n1. Gamma\n2. Delta"
        card = "\n".join(card_conversation.panel_lines(reply, 60))
        self.assertIn("\x1b[36m • \x1b[0mAlpha", card)
        self.assertIn("\x1b[36m 1 \x1b[0mGamma", card)
        self.assertNotIn("\x1b[1;33m", card)
        buffer = io.StringIO()
        Console(file=buffer, width=60, force_terminal=True,
                color_system="standard", highlight=False, emoji=False,
                legacy_windows=False, theme=ui.reply_theme()).print(
                    ui.reply_panel(reply))
        chat = buffer.getvalue().rstrip("\n")
        self.assertIn("\x1b[1;33m • \x1b[0mAlpha", chat)
        self.assertEqual(ESCAPE.sub("", chat), ESCAPE.sub("", card))


# ---------------------------------------------------------------------------
# item 5 and item 8: the question, the label and the reply
# ---------------------------------------------------------------------------


class TheQuestionAndReplyScreenTests(unittest.TestCase):
    def test_the_question_is_cyan_and_other_prompts_stay_bold(self):
        text = talk_screen("styled")
        self.assertIn(theme.paint("c", ASK), text)
        self.assertNotIn(theme.paint("b", ASK), text)
        # CHANGED (2026-10-02, blue labels): this asserted that no card
        # element is cyan, because the block labels were magenta. The labels
        # are now the blue (cyan "c") of the title box and the verdict rule,
        # so the NUMBERS label of the table is cyan. The question stays cyan;
        # the reply under it has the dim label and the panel (item 5). Owner,
        # 2026-10-02: "no i like the blue".
        self.assertEqual("c", card_conversation.QUESTION_COLOR)
        self.assertIn(theme.paint("c", "NUMBERS".ljust(review.CARD_LABEL)),
                      text_table_screen("styled"))
        self.assertNotIn("\x1b[35m", text_table_screen("styled"))
        # The other direction: another prompt of the screen stays bold.
        # CHANGED (2026-10-17, later list): the default color of
        # plan_page.Screen.ask is theme.QUESTION_COLOR now (approved on the
        # later list of 2026-10-15), so a prompt with no color is cyan. A
        # prompt that names another color keeps it, so the bold check names
        # "b". Both directions are checked.
        screen, stream = screen_for("styled", "k", "k")
        with mock.patch.dict(os.environ, theme_env(), clear=True):
            screen.ask("subnatid1 > ", color="b")
            screen.ask("urban > ")
        self.assertIn(theme.paint("b", "subnatid1 > "), stream.getvalue())
        self.assertIn(theme.paint("c", "urban > "), stream.getvalue())
        self.assertNotIn(theme.paint("b", "urban > "), stream.getvalue())
        # The plain screen has no color.
        self.assertNotIn("\x1b[", talk_screen("plain"))

    def test_the_plain_reply_has_the_label_and_the_bar_and_no_markers(self):
        lines = talk_screen("plain").splitlines()
        start = lines.index(fx.CLOCK + "   agent")
        self.assertEqual([
            fx.CLOCK + "   agent",
            fx.CLOCK + "   │ Region gives the region. It has 3 codes:",
            fx.CLOCK + "   │ - 1 Alpha",
            fx.CLOCK + "   │ - 2 Beta",
            fx.CLOCK + "   │ - 3 Gamma",
            fx.CLOCK + "   │",
            fx.CLOCK + "   │ The labels come from the value labels of the column.",
        ], lines[start:start + 7])
        text = "\n".join(lines)
        self.assertNotIn("**", text)
        self.assertNotIn("`", text)

    def test_reply_lines_remove_the_markers_and_keep_the_bullets(self):
        self.assertEqual(["Region has 3 codes.", "- 1 Alpha"],
                         card_conversation.reply_lines(
                             "**Region** has `3` codes.\n- 1 Alpha"))
        # A folded bullet line continues two spaces in.
        lines = card_conversation.reply_lines("- " + "word " * 40)
        self.assertTrue(lines[0].startswith("- "))
        self.assertTrue(all(line.startswith("  ") for line in lines[1:]))
        # The other direction: a text with no marker keeps every character,
        # and one star is not a marker.
        self.assertEqual(["2 * 3 = 6, and a_b stays."],
                         card_conversation.reply_lines("2 * 3 = 6, and a_b stays."))

    def test_the_styled_reply_is_the_markdown_panel_of_chat_reply(self):
        text = talk_screen("styled")
        lines = text.splitlines()
        label = next(index for index, line in enumerate(lines)
                     if ESCAPE.sub("", line) == "    agent")
        self.assertIn(theme.paint("dim", "agent"), lines[label])
        panel = [ESCAPE.sub("", line) for line in lines[label + 1:label + 10]]
        self.assertTrue(panel[0].startswith("    ╭"), panel[0])
        self.assertTrue(panel[-1].startswith("    ╰"), panel[-1])
        body = "\n".join(panel)
        # The markdown is rendered: no markers, the bold is a style, and the
        # bullets are rich bullets.
        self.assertNotIn("**", body)
        self.assertNotIn("`", body)
        self.assertIn("Region gives the region", body)
        self.assertIn("• 1 Alpha", body)
        self.assertIn("\x1b[1m", "\n".join(lines[label + 1:label + 10]))
        # The renderer is ui.reply_panel, the one of the readiness and prep
        # chats.
        with mock.patch("ui.reply_panel", side_effect=AssertionError("used")):
            with self.assertRaisesRegex(AssertionError, "used"):
                card_conversation.panel_lines(MARKDOWN, 60)

    def test_the_styled_reply_shows_every_line(self):
        # CHANGED (2026-10-08): this test was
        # test_the_styled_reply_keeps_40_lines. It asserted 44 lines (40
        # reply lines and a count line). Now every reply line shows and no
        # count line comes (owner: "why is there a limit on wahts shown").
        many = "\n\n".join(f"Invented line {number}." for number in range(1, 46))
        screen, stream = screen_for("styled")
        with mock.patch.dict(os.environ, theme_env(), clear=True):
            card_conversation._show_reply(screen, many)
        lines = [ESCAPE.sub("", line) for line in stream.getvalue().splitlines()]
        # The label, the top border, every line, the bottom border.
        body = len(card_conversation.panel_lines(many, review.LINE_LIMIT - 4)) - 2
        self.assertEqual(body + 3, len(lines))
        self.assertTrue(lines[1].startswith("    ╭"))
        self.assertTrue(lines[-1].startswith("    ╰"))
        self.assertIn("Invented line 45.", stream.getvalue())
        self.assertNotIn("more lines not shown", stream.getvalue())
        # The other direction: a short reply shows every line and no count.
        screen, stream = screen_for("styled")
        with mock.patch.dict(os.environ, theme_env(), clear=True):
            card_conversation._show_reply(screen, "One line.")
        self.assertNotIn("more lines not shown", stream.getvalue())

    def test_a_finished_session_shows_no_label(self):
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append)
        card_conversation._show_reply(screen, card_conversation.FINISHED)
        self.assertEqual([], lines)
        card_conversation._show_reply(screen, "Done.")
        self.assertEqual(["  agent", "  │ Done."], lines)


# ---------------------------------------------------------------------------
# the scripted GEO conversation: tools, chain and cut
# ---------------------------------------------------------------------------


class FakeKeys:
    """A key source with no terminal, for escape_keys.watch. press() stands
    for the Escape key. It counts its starts and its stops, so a test sees
    that the key source stopped (the terminal mode came back)."""

    def __init__(self):
        self._pressed = threading.Event()
        self.active = False
        self.starts = self.stops = 0

    def press(self):
        self._pressed.set()

    def start(self):
        self.starts += 1
        self.active = True

    def stop(self):
        if self.active:
            self.stops += 1
        self.active = False

    def escape(self, timeout):
        if self._pressed.wait(timeout):
            self._pressed.clear()
            return True
        return False


class CutRunner(run_tests.ScriptedRunner):
    """The conversation runner of the GEO script, with a chain.

    It records the tools that each turn offers and the person messages of
    the chain at each turn. A turn whose message holds BLOCK makes the calls
    of ``script.cut_calls`` in one request and counts one more request.
    Then it calls ``script.press`` (Escape on the fake key source by
    default) and waits for ``script.release``. After the release, the
    blocked request gets its record (a late reply when a cut came first),
    ``script.late`` runs, and the turn returns WAITED_REPLY.
    ``script.fail_with`` makes a BLOCK turn fail at once.

    CHANGED (2026-10-02, Escape stops one message): the turn waits for a
    release and not for a SIGINT, and the blocked request gets its record
    after the release. Owner: "can we not use control C to stop one
    message can we use escape?"."""

    def __init__(self, script, dispatch, observer, tools):
        super().__init__(script, dispatch, observer)
        self.tools = tools
        self.chain: list[str] = []
        self.record["offered"] = []
        self.record["chains"] = []

    def chain_mark(self):
        return list(self.chain)

    def rewind(self, mark):
        self.chain[:] = mark
        return True

    def run_turn(self, text, *, retry_text=None):
        opening = json.loads(text)
        message = opening.get("person_message") or opening.get("text")
        self.script.events.append(f"turn {message}")
        self.chain.append(message)
        self.record["chains"].append(list(self.chain))
        self.record["offered"].append(sorted(tool["name"] for tool in self.tools))
        # CHANGED (2026-11-14, change result): the request after an accepted
        # change has no text of the person (None).
        if message is None or BLOCK not in message:
            return super().run_turn(text, retry_text=retry_text)
        self.record["openings"].append(opening)
        if self.record["opening"] is None:
            self.record["opening"] = opening
            self.record["kind"] = opening["message_type"]
        if self.script.fail_with is not None:
            raise self.script.fail_with
        calls = self.script.cut_calls(opening)
        if calls:
            self.record["requests"] += 1
            for name, arguments in calls:
                self.record["replies"].append(
                    json.loads(str(self.dispatch(name, arguments))))
            self.observer(self.row(calls))
        self.record["requests"] += 1
        self.script.blocked += 1
        self.script.press()
        if not self.script.release.wait(30):
            raise AssertionError("the blocked turn was not released")
        self.observer(self.row([]))
        if self.script.late is not None:
            self.script.late(self, opening)
        self.script.events.append("late reply")
        return WAITED_REPLY

    def row(self, calls):
        return {"request_no": self.record["requests"], "status": "completed",
                "input_tokens": 1000, "output_tokens": 200,
                "tool_calls": [name for name, _ in calls],
                "outcomes": ["dispatched"] * len(calls),
                "empty_reply": False, "elapsed_seconds": 0.1}


class CutScript(run_tests.Script):
    """The GEO script whose conversation runs on a CutRunner."""

    def __init__(self):
        super().__init__()
        self.blocked = 0
        self.cut_calls = lambda opening: []
        self.runners: list[CutRunner] = []
        self.keys = FakeKeys()
        self.press = self.keys.press
        self.release = threading.Event()
        self.late = None
        self.fail_with = None
        self.events: list[str] = []

    def factory(self, provider, system, tools, dispatch, *, observer=None):
        if RULES not in system:
            return super().factory(provider, system, tools, dispatch,
                                   observer=observer)
        runner = CutRunner(self, dispatch, observer, tools)
        self.runners.append(runner)
        return runner


def release(script):
    """The answer marker that releases the blocked turn, and waits until
    its worker thread ends."""
    def marker(_prompt):
        script.release.set()
        for thread in threading.enumerate():
            if thread.name == "card-conversation-turn":
                thread.join(10)
    return marker


def release_later(script, seconds=1.0):
    """The answer marker that releases the blocked turn after ``seconds``,
    so the next message waits for it."""
    def marker(_prompt):
        timer = threading.Timer(seconds, script.release.set)
        timer.daemon = True
        timer.start()
    return marker


def late_changes(runner, opening):
    """The late reply of a cut turn tries to change each part: it submits
    the proposal, changes the chain, and makes one more request that the
    log does not get."""
    runner.record["late"] = json.loads(str(runner.dispatch(
        "submit_variable_proposal",
        {"variable": "subnatid1", "proposal": geo.subnatid1_recode()})))
    runner.chain.append("late")
    runner.record["requests"] += 1


def submit_on_set(opening, first):
    """The talk turns of the cut tests: SET submits the proposal of the
    card, another message gets a reply in text."""
    message = opening.get("person_message") or opening.get("text")
    if message != SET:
        return []
    return [("submit_variable_proposal",
             {"variable": "subnatid1", "proposal": geo.subnatid1_recode()})]


def invalid_submission(opening):
    """One submission that the gate refuses (a repair is required)."""
    proposal = geo.subnatid1_recode()
    proposal["construction"]["strategy"] = "invented_strategy"
    return [("submit_variable_proposal",
             {"variable": "subnatid1", "proposal": proposal})]


# Added (2026-10-02, verifier round 2): the helpers of the fence tests.


def late_submits(runner, opening):
    """The reply of a blocked turn submits the proposal of the card, and
    makes no other request."""
    runner.record["late"] = json.loads(str(runner.dispatch(
        "submit_variable_proposal",
        {"variable": "subnatid1", "proposal": geo.subnatid1_recode()})))


def late_asks_again(runner, opening):
    """The worker after the blocked request asks should_stop before its
    next request, as the real runner does
    (transport_control.RequestControl.begin_request). It sends the request
    only when the session does not stop."""
    if runner.should_stop():
        runner.record["next_request"] = "refused"
        return
    runner.record["next_request"] = "sent"
    runner.record["requests"] += 1
    runner.observer(runner.row([]))


def read_region(opening, first):
    """A talk turn that reads the column profile of Region (one evidence
    read of the session)."""
    return [("read_column_profiles", {"columns": ["Region"]})]


REGION_READ = {("read_column_profiles", "Region")}


class BrokenKeys(FakeKeys):
    """A key source whose read fails (an invented terminal read error)
    while the turn of the script blocks."""

    def __init__(self, script):
        super().__init__()
        self.script = script

    def escape(self, timeout):
        if self.script.blocked:
            raise OSError(5, "an invented read error")
        return super().escape(timeout)


class GeoTalkCase(unittest.TestCase):
    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.work = self.case.work
        held = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, signal.default_int_handler)
        self.addCleanup(signal.signal, signal.SIGINT, held)
        self.case.answers = self.answers
        # CHANGED (2026-10-02, Escape stops one message): no key source
        # unless a test gives one, also when pytest runs on a terminal.
        self.keys = None

    def new_script(self):
        """A CutScript whose blocked turn ends when the test ends."""
        script = CutScript()
        self.addCleanup(script.release.set)
        return script

    def answers(self, *answers):
        """The answers of test_section_run, where CTRL_C raises
        KeyboardInterrupt at its question. CHANGED (2026-10-02, Escape
        stops one message): a function in the answers is a marker. It runs
        at the question, and the next answer answers it."""
        lines: list[str] = []
        held = list(answers)

        def ask(prompt):
            answer = held.pop(0) if held else None
            while callable(answer):
                answer(prompt)
                answer = held.pop(0) if held else None
            if answer is CTRL_C:
                lines.append(prompt)
                raise KeyboardInterrupt
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        return ask, lines

    def run_geo(self, script, *answers, keys=None):
        """The GEO front door. ``keys`` is the key source of each message
        (None: no key source)."""
        with mock.patch.object(card_conversation, "KEYS", lambda: keys):
            code, lines = self.case.front_door(script, *answers)
        return code, lines, "\n".join(lines)

    def talks(self, script):
        return [item for item in script.sessions if item.get("kind") == TALK]

    def attempts(self, variable):
        return sorted((self.work / "variables" / variable / "attempts").iterdir())

    def log_rows(self):
        rows = []
        for path in sorted((self.work / "request-log").glob("*.jsonl")):
            rows += [json.loads(line) for line in path.read_text().splitlines()]
        return [row for row in rows if row["agent"] == "card-conversation"]


DOCUMENTS = sorted(card_conversation.DOCUMENT_TOOLS - {"read_questionnaire_file"})


class TheDirectInstructionTests(GeoTalkCase):
    """Item 7: a direct instruction is not searched."""

    def test_no_word_list_and_a_neutral_help_line(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_the_look_up_words_in_both_directions. It asserted that seven
        # messages with a look-up word asked for a look-up (asks_lookup),
        # that six messages did not, and that TALK_HELP named each word of
        # LOOKUP_WORDS. The owner removed the words ("please no word
        # triggers"), so (C) the names are gone and (W) the help line names
        # no word.
        for name in ("asks_lookup", "asks_documents", "LOOKUP_WORDS",
                     "DOCUMENT_WORDS", "NOT_ASKED"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(card_conversation, name))
        self.assertEqual("The agent reads the documents, other GLD years and "
                         "published figures when it judges them useful. Esc "
                         "stops this message.", card_conversation.TALK_HELP)

    def test_set_gives_a_proposal_in_one_request_with_no_document_call(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_set_gives_a_proposal_in_one_request_with_no_document_tool. It
        # asserted one session, whose one request offered no document tool.
        # SET now opens question mode, and the scripted agent calls
        # request_change (test_section_run.Script). The change session then
        # gives the proposal in one request. Every message offers the
        # document tools, so the test asserts that the agent called none.
        # CHANGED (2026-10-27, the card agent): one session gives the
        # proposal in one request. The test asserted two sessions, the first
        # in question mode. Owner, 2026-10-26: "Yes please" (one session).
        script = CutScript()
        code, lines, text = self.run_geo(script, "yes", "s", SET, "a", "a")
        self.assertEqual(0, code, text)
        (talk,) = self.talks(script)
        self.assertNotIn("mode", talk["opening"])
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. It was 1 request
        # and 1 tool list. The second list has no submit tool.
        self.assertEqual(2, talk["requests"])
        self.assertEqual(2, len(talk["offered"]))
        self.assertNotIn("submit_variable_proposal", talk["offered"][1])
        for name in DOCUMENTS:
            self.assertIn(name, talk["offered"][0])
        self.assertEqual(["accepted"], [reply.get("status") for reply in talk["replies"]])
        self.assertIn("submit_variable_proposal", talk["offered"][0])
        self.assertIn(card_conversation.REVISED, text)
        self.assertIn(card_conversation.TALK_HELP, lines)
        # The NOTES of the new card names the message; the first card has
        # no such line.
        first, revised = self.attempts("subnatid1")
        self.assertEqual(1, text.count(review.SET_BY_YOU))
        # CHANGED (2026-11-04, card spacing): the note wraps at 72 columns
        # after its bullet, so the test reads the words with one space
        # between two words. It read the screen text, where the note was on
        # one line. Owner, 2026-11-04: "Need more white space in that card.
        # Its all packed text."
        self.assertIn(review.SET_BY_YOU + SET, " ".join(text.split()))
        self.assertLess(text.index(card_conversation.REVISED),
                        text.index(review.SET_BY_YOU))
        task = json.loads((revised / "task.json").read_text())
        self.assertEqual(SET, task["human_review_feedback"])

    def test_a_long_message_on_the_revised_card_folds_with_no_cut(self):
        # Added (2026-10-15, reply style, item 3): the message of the person
        # in NOTES folds on as many lines as it needs. It was cut to one
        # line with "...". The owner's rule of 2026-10-08 is no cut on the
        # screens ("we don't like trunctation"). The message is invented.
        long = (SET + " Keep the codes of the dataset as they are, and use "
                "the labels of the value labels for every region of the "
                "invented survey, also for the two regions with no data.")
        script = CutScript()
        code, lines, text = self.run_geo(script, "yes", "s", long, "a", "a")
        self.assertEqual(0, code, text)
        start = next(index for index, line in enumerate(lines)
                     if review.SET_BY_YOU in line)
        width = review.LINE_LIMIT - review.CARD_LABEL - 4
        folded = review._note(review.SET_BY_YOU + long, width)
        self.assertGreater(len(folded), 1)
        for offset, piece in enumerate(folded):
            self.assertIn(piece, lines[start + offset])
        self.assertFalse(any(line.rstrip().endswith("...")
                             for line in lines[start:start + len(folded)]))

    def test_a_question_gets_an_answer_with_no_document_call(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_a_question_gets_an_answer_with_no_document_tool, and it
        # asserted that the request offered no document tool. (W) A message
        # with no look-up word now gets the document tools. (C) The agent
        # that reads nothing makes one request and no tool call.
        script = CutScript()
        script.talk_with = lambda opening, first: []
        script.talk_reply = "The column Region gives the region."
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, "",
                                         "a", "a")
        self.assertEqual(0, code, text)
        talk = self.talks(script)[0]
        self.assertEqual(1, talk["requests"])
        for name in DOCUMENTS:
            self.assertIn(name, talk["offered"][0])
        self.assertEqual([], talk["replies"])
        self.assertIn("  │ The column Region gives the region.", lines)
        self.assertNotIn(review.SET_BY_YOU, text)

    def test_every_message_offers_the_document_tools(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_check_the_questionnaire_offers_the_tools. It asserted that
        # LOOKUP offered the document tools and that the next message
        # (QUESTION, no look-up word) did not. Both messages offer them now.
        script = CutScript()
        script.talk_with = lambda opening, first: []
        code, lines, text = self.run_geo(script, "yes", "s", LOOKUP, QUESTION,
                                         "", "a", "a")
        self.assertEqual(0, code, text)
        offered = self.talks(script)[0]["offered"]
        self.assertEqual(2, len(offered))
        for name in DOCUMENTS:
            self.assertIn(name, offered[0])
            self.assertIn(name, offered[1])

    def test_a_document_call_runs_in_every_message(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_a_document_call_with_no_look_up_is_refused. It asserted the
        # refusal NOT_ASKED for the call in QUESTION and a run of the same
        # call after LOOKUP. The agent judges when a document helps, so the
        # call runs in both messages.
        script = CutScript()
        script.talk_with = lambda opening, first: [
            ("search_questionnaire", {"query": "region"})]
        code, lines, text = self.run_geo(script, "yes", "s", QUESTION, LOOKUP,
                                         "", "a", "a")
        self.assertEqual(0, code, text)
        replies = self.talks(script)[0]["replies"]
        self.assertEqual(2, len(replies))
        for reply in replies:
            self.assertNotEqual("refused", reply.get("status"), reply)

    def test_the_message_counts_as_questionnaire_evidence(self):
        # B3 F4: a proposed result needs a question when the task requires
        # questionnaire evidence. The person's message counts as that
        # evidence; with no person, the rule refuses the proposal.
        def session(variable, columns, proposal, person):
            draft = proposal_transport.ProposalDraftSession(
                expected_variable=variable,
                proposal_schema=proposal_transport.load_output_schema(variable),
                available_columns=columns,
                expected_input_revision=proposal["input_revision"],
                expected_shared_payload_sha256=proposal["shared_payload_sha256"],
                expected_survey_id=proposal["survey_id"],
                expected_row_unit="person",
                questionnaire_documents={"synthetic-form": 1},
                require_questionnaire_evidence=True)
            draft.person_basis = person
            return draft

        proposal = age_exact()
        self.assertEqual([], proposal["questions"])
        # CHANGED (2026-10-27, check audit): with no person, the rule gave a
        # refusal at /questions. It gives a flag now (item PC-11, owner:
        # "checks flag, never block"): the proposal is accepted with one
        # flag limitation. With the person, it gets no flag.
        accepted, _validation = session("age", ["raw_value"], proposal, False).submit(
            {"variable": "age", "proposal": proposal})
        self.assertEqual([proposal_transport.NO_QUESTION_FLAG],
                         [item["issue"] for item in accepted["limitations"]])
        accepted, validation = session("age", ["raw_value"], proposal, True).submit(
            {"variable": "age", "proposal": proposal})
        self.assertTrue(validation["schema_valid"])
        self.assertEqual([], accepted["questions"])
        self.assertEqual([], accepted["limitations"])
        # The binding rule of a cited question does not change.
        routing = json.loads((HERE / "schema_fixtures" / "lstatus-routing.json")
                             .read_text(encoding="utf-8"))
        for binding in routing["bindings"]:
            binding.update(status="missing", source_ids=[], code_map=[])
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            session("lstatus", ["q1", "q2"], routing, True).submit(
                {"variable": "lstatus", "proposal": routing})
        self.assertIn("/bindings", caught.exception.locations)
        # The conversation slots take the message as the basis; a new draft
        # (a fill) does not.
        # CHANGED (2026-10-27, the card agent): the slots take the basis
        # with the typed message (CardConversation._set_message), so the
        # spy reads it after ask(). It read it after __init__. The resolve
        # turn of an unresolved card has no typed message, so its slots
        # have no basis (test_card_agent.py). The assertion is the same.
        script = CutScript()
        seen = {}
        real = card_conversation.CardConversation.ask

        def spy(conversation, *args, **kwargs):
            try:
                return real(conversation, *args, **kwargs)
            finally:
                seen["basis"] = [slot.draft.person_basis
                                 for slot in conversation.slots.values()]

        with mock.patch.object(card_conversation.CardConversation, "ask",
                               spy):
            self.run_geo(script, "yes", "s", SET, "a", "a")
        self.assertEqual([True], seen["basis"])
        self.assertFalse(session("age", ["raw_value"], proposal, False).person_basis)
        fresh = proposal_transport.ProposalDraftSession(
            expected_variable="age",
            proposal_schema=proposal_transport.load_output_schema("age"),
            available_columns=["raw_value"],
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"])
        self.assertFalse(fresh.person_basis)

    def test_the_prompt_lets_the_agent_judge_a_read(self):
        # CHANGED (2026-10-08, no word triggers): this test was
        # test_the_prompt_never_searches_on_its_own. It asserted "Never
        # search or read a document on your own." and "say so in one line
        # and stop" (the rule for a message that did not ask to look). Both
        # prompts now say that the tools are there in every message and that
        # the agent reads only when the answer needs a document. The direct
        # instruction keeps "with no search and no read".
        # CHANGED (2026-10-27, the card agent): card-question.md is gone, so
        # the loop reads the one prompt of the talk. It read QUESTION_PROMPT
        # too. Owner, 2026-10-26: "Yes please" (one session).
        self.assertFalse((card_conversation.HERE / "prompts"
                          / "card-question.md").exists())
        for path in (card_conversation.TALK_PROMPT,):
            text = " ".join(path.read_text(encoding="utf-8").split())
            with self.subTest(prompt=path.name):
                # CHANGED (2026-11-14, card procedure): steps 1 and 3 of
                # the card procedure replace the sentence about documents.
                # The test asserted "The search and read tools are there in
                # every message. Use them when the answer needs a document."
                self.assertIn("Use no tool for a fact that the card already "
                              "gives.", text)
                self.assertIn("then a search in the documents, then a page "
                              "read.", text)
                self.assertNotIn("Never search or read a document on your own.",
                                 text)
                self.assertNotIn("did not ask you to look", text)
                self.assertNotIn("Only such a message offers", text)
                self.assertNotIn("A message with the word compare", text)
        text = " ".join(card_conversation.TALK_PROMPT.read_text(
            encoding="utf-8").split())
        self.assertIn("in your first request, with no search and no read", text)
        self.assertNotIn("When the change needs evidence that you cannot find",
                         text)


def change_mode():
    """Every message opens change mode (Added 2026-10-07, small [s]
    context). The cut tests with a submission keep one session for their
    messages, as before the two modes; test_card_modes.py tests the mode
    rule. CHANGED (2026-10-08, no word triggers): message_mode is gone, so
    the helper sets START_MODE, the mode of the first session of a talk.

    CHANGED (2026-10-27, the card agent): the talk has one session with no
    modes, so the helper patches nothing. The tests that use it keep their
    assertions. Owner, 2026-10-26: "Yes please"."""
    return contextlib.nullcontext()


class TheStopOneMessageTests(GeoTalkCase):
    """Item 6: a cut while the agent works stops one message.

    CHANGED (2026-10-02, Escape stops one message): Escape makes the cut,
    and Ctrl-C stops the run. Owner, 2026-10-02: "can we not use control C
    to stop one message can we use escape?". The tests below press Escape
    on FakeKeys or on a real pseudo-terminal in place of a SIGINT. Their
    assertions on the cut line, the chain, the restore and the log rows
    are as before. The two tests of a second Ctrl-C within 2 seconds go
    with the rule; test_two_escapes_cut_two_messages replaces them."""

    def test_an_escape_cancels_one_message_and_the_talk_goes_on(self):
        script = self.new_script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = "The column Region gives the region."
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} on this one.", release(script),
            QUESTION, "", "a", "a", keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertEqual(1, script.blocked)
        self.assertIn("flag  " + CUT, lines)
        # The question comes again after the cut line, and the next message
        # gets its reply.
        after = lines[lines.index("flag  " + CUT) + 1]
        self.assertEqual(ASK + QUESTION, after)
        self.assertIn("  │ The column Region gives the region.", lines)
        # The reply that came after the cut is not shown.
        self.assertNotIn(WAITED_REPLY, text)
        # The card stays: one attempt, approved, and the run goes on.
        self.assertEqual(1, len(self.attempts("subnatid1")))
        self.assertIn("subnatid1 approved", text)
        self.assertIn("urban approved", text)
        self.assertNotIn("interrupted", text)
        # The cut turn is not in the chain: the next message is the opening
        # again, with the new message only.
        talk = self.talks(script)[0]
        self.assertEqual([[f"{BLOCK} on this one."], [QUESTION]], talk["chains"])
        # Added (2026-10-07, small [s] context): the two messages are
        # questions, so the cut happens in question mode. CHANGED
        # (2026-10-27, the card agent): the talk has no mode, so the opening
        # has no "mode". It asserted the mode "question".
        self.assertNotIn("mode", talk["openings"][0])
        self.assertEqual(TALK, talk["openings"][-1]["message_type"])
        self.assertEqual(QUESTION, talk["openings"][-1]["person_message"])
        # The cut request has a value-free log row, and the next message
        # passed the request audit. The late record of the cut request got
        # no second row.
        rows = self.log_rows()
        self.assertEqual(["interrupted", "completed"],
                         [row["status"] for row in rows])
        # The run counts the cut request: the find, the fill, the cut
        # request and the next message are 4 requests.
        self.assertIn("4 requests", text)
        # The key source stopped after each message (the reply and the cut).
        self.assertEqual((2, 2, False), (script.keys.starts,
                                         script.keys.stops, script.keys.active))

    def test_no_escape_gives_the_reply_of_the_blocked_turn(self):
        # The other direction: with no Escape, the blocked turn ends with
        # its reply, and nothing is cut.
        script = self.new_script()
        script.press = lambda: threading.Timer(0.2, script.release.set).start()
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} and answer.", "", "a", "a",
            keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertNotIn(CUT, text)
        self.assertIn("  │ " + WAITED_REPLY, lines)
        self.assertEqual(["completed"],
                         [row["status"] for row in self.log_rows()])
        self.assertEqual((1, 1, False), (script.keys.starts,
                                         script.keys.stops, script.keys.active))

    def test_the_submission_of_a_cut_message_comes_back(self):
        script = self.new_script()
        script.talk_with = submit_on_set
        script.cut_calls = invalid_submission
        # CHANGED (2026-10-07, small [s] context): every message opens
        # change mode (change_mode), so the messages share one session, as
        # before. Without it, the first message opens question mode and the
        # change opens a second session. This is an input change only; no
        # assertion changed. Owner, 2026-10-06: "yes, we need to fix that
        # [s] code".
        with change_mode():
            code, lines, text = self.run_geo(
                script, "yes", "s", QUESTION, f"{BLOCK} and submit.",
                release(script), SET, "a", "a", keys=script.keys)
        self.assertEqual(0, code, text)
        talk = self.talks(script)[0]
        # The cut message used the one submission (a repair was required).
        self.assertEqual("repair_required", talk["replies"][0]["status"])
        # The submission came back: the next message submitted again, and
        # the runtime accepted it.
        self.assertEqual("accepted", talk["replies"][-1]["status"])
        self.assertIn(card_conversation.REVISED, text)
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. That turn has no text of
        # the person (None).
        self.assertEqual([[QUESTION], [QUESTION, f"{BLOCK} and submit."],
                          [QUESTION, SET], [QUESTION, SET, None]], talk["chains"])
        # Added (2026-10-27, the card agent): the cut message gave back its
        # number, so SET is message 2.
        self.assertEqual(2, talk["openings"][-1]["number"])

    def test_without_the_restore_the_number_of_the_cut_message_stays_used(self):
        # The other direction of the test above: with no restore, the
        # number of the cut message stays used, so SET is message 3. This
        # proves that the test above sees the restore.
        # CHANGED (2026-10-27, the card agent): this test was
        # test_without_the_restore_the_submission_stays_used. It asserted
        # that the next submission was refused. The talk has no budget of
        # one submission now (each message starts the slot again), so the
        # submission is accepted with no restore too, and the test proves
        # the restore with the message number. Owner, 2026-10-26: "Yes
        # please" (one session).
        script = self.new_script()
        script.talk_with = submit_on_set
        script.cut_calls = invalid_submission
        with mock.patch.object(card_conversation.CardConversation, "_restore",
                               lambda self, saved: None), change_mode():
            code, lines, text = self.run_geo(
                script, "yes", "s", QUESTION, f"{BLOCK} and submit.",
                release(script), SET, "a", "a", keys=script.keys)
        self.assertEqual(0, code, text)
        talk = self.talks(script)[0]
        self.assertEqual(3, talk["openings"][-1]["number"])
        self.assertEqual("accepted", talk["replies"][-1]["status"])

    def test_a_late_reply_changes_nothing_after_the_cut(self):
        # The late reply submits the proposal, changes the chain and makes
        # one more request. The fence refuses the submission, the rewind
        # after the late reply puts back the chain, and each request has
        # one row.
        script = self.new_script()
        script.talk_with = submit_on_set
        script.late = late_changes
        # CHANGED (2026-10-07, small [s] context): every message opens
        # change mode (change_mode), so the messages share one session, as
        # before. Without it, the first message opens question mode and the
        # change opens a second session. This is an input change only; no
        # assertion changed. Owner, 2026-10-06: "yes, we need to fix that
        # [s] code".
        with change_mode():
            code, lines, text = self.run_geo(
                script, "yes", "s", f"{BLOCK} and stop.", release(script), SET,
                "a", "a", keys=script.keys)
        self.assertEqual(0, code, text)
        talk = self.talks(script)[0]
        self.assertEqual("stopped", talk["late"]["status"])
        # The slots are as they were: the next message submits, and the
        # runtime accepts it. The late submission saved no attempt.
        self.assertEqual("accepted", talk["replies"][-1]["status"])
        self.assertIn(card_conversation.REVISED, text)
        self.assertEqual(2, len(self.attempts("subnatid1")))
        # The chain: the next turn has the new message only.
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. That turn has no text of
        # the person (None).
        self.assertEqual([[f"{BLOCK} and stop."], [SET], [SET, None]], talk["chains"])
        # The audit: the cut request and the late request are interrupted,
        # and the next message passed the audit.
        # CHANGED (2026-11-14, change result): the request after the accepted
        # change adds one completed row. It was ["interrupted", "interrupted",
        # "completed"].
        self.assertEqual(["interrupted", "interrupted", "completed", "completed"],
                         [row["status"] for row in self.log_rows()])

    def test_without_the_fence_the_late_reply_changes_the_card(self):
        # The other direction of the test above: with no fence, the late
        # submission is accepted, so the test above sees the fence.
        script = self.new_script()
        script.talk_with = submit_on_set
        script.late = late_changes
        real = card_conversation.CardConversation._cut

        def cut_with_no_fence(conversation, *args):
            real(conversation, *args)
            conversation._fenced = False

        # CHANGED (2026-10-07, small [s] context): every message opens
        # change mode (change_mode), so the messages share one session, as
        # before. Without it, the first message opens question mode and the
        # change opens a second session. This is an input change only; no
        # assertion changed. Owner, 2026-10-06: "yes, we need to fix that
        # [s] code".
        with mock.patch.object(card_conversation.CardConversation, "_cut",
                               cut_with_no_fence), change_mode():
            code, lines, text = self.run_geo(
                script, "yes", "s", f"{BLOCK} and stop.", release(script),
                SET, "a", "a", keys=script.keys)
        self.assertEqual("accepted", self.talks(script)[0]["late"]["status"])

    def test_without_the_rewind_the_late_reply_stays_in_the_chain(self):
        # The other direction of the chain assertion: with no rewind after
        # the late reply, the next turn holds the cut turn and the late part.
        script = self.new_script()
        script.talk_with = submit_on_set
        script.late = late_changes
        # CHANGED (2026-10-07, small [s] context): every message opens
        # change mode (change_mode), so the messages share one session, as
        # before. Without it, the first message opens question mode and the
        # change opens a second session. This is an input change only; no
        # assertion changed. Owner, 2026-10-06: "yes, we need to fix that
        # [s] code".
        with mock.patch.object(card_conversation, "_chain_rewind",
                               lambda runner, mark: True), change_mode():
            self.run_geo(script, "yes", "s", f"{BLOCK} and stop.",
                         release(script), SET, "a", "a", keys=script.keys)
        # CHANGED (2026-11-14, change result): after the accepted change, the
        # agent gets one more request with the new result. That turn has no text of
        # the person (None), so the chain of the message is the one before.
        self.assertEqual([f"{BLOCK} and stop.", "late", SET],
                         self.talks(script)[0]["chains"][-2])
        self.assertEqual([f"{BLOCK} and stop.", "late", SET, None],
                         self.talks(script)[0]["chains"][-1])

    def test_the_next_message_waits_for_the_cut_request(self):
        script = self.new_script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = "The column Region gives the region."
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} on this one.", release_later(script),
            QUESTION, "", "a", "a", keys=script.keys)
        self.assertEqual(0, code, text)
        # One dim line while the next message waits, after its question and
        # before its reply.
        self.assertEqual(1, lines.count(WAIT))
        self.assertLess(lines.index(ASK + QUESTION), lines.index(WAIT))
        self.assertLess(lines.index(WAIT),
                        lines.index("  │ The column Region gives the region."))
        # The next turn starts after the late reply ended.
        self.assertLess(script.events.index("late reply"),
                        script.events.index(f"turn {QUESTION}"))
        self.assertEqual(["interrupted", "completed"],
                         [row["status"] for row in self.log_rows()])
        # The other direction: a request that already ended gives no wait
        # line (the first test releases the turn before the next message).
        script = self.new_script()
        script.talk_with = lambda opening, first: []
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} on this one.", release(script),
            QUESTION, "", "a", "a", keys=script.keys)
        self.assertNotIn(WAIT, lines)

    def slow_tool(self, script, during, seconds=0.4):
        """The first submission tool of the conversation runs ``seconds``
        more after its work (0.4 s by default). ``during`` runs in that
        time (the person presses a key while the tool runs). The tools of
        the fill are as before."""
        real = section_session.SectionFillSession.dispatch

        def dispatch(conversation, name, arguments):
            if (not isinstance(conversation, card_conversation.CardConversation)
                    or name != "submit_variable_proposal"
                    or "tool start" in script.events):
                return real(conversation, name, arguments)
            script.events.append("tool start")
            try:
                result = real(conversation, name, arguments)
                during()
                threading.Event().wait(seconds)
                return result
            finally:
                script.events.append("tool end")

        return mock.patch.object(section_session.SectionFillSession,
                                 "dispatch", dispatch)

    def test_a_tool_that_runs_at_the_escape_ends_first(self):
        script = self.new_script()
        script.talk_with = submit_on_set
        script.cut_calls = invalid_submission
        script.press = lambda: None
        real_restore = card_conversation.CardConversation._restore

        def restore(conversation, saved):
            script.events.append("restore")
            real_restore(conversation, saved)

        # CHANGED (2026-10-08, no word triggers): the word "submit" of the
        # message opened change mode (message_mode). No word picks the mode
        # now, so the test sets the change mode with change_mode(), as the
        # other cut tests with a submission do. This is an input change
        # only; no assertion changed.
        with self.slow_tool(script, script.keys.press), \
                mock.patch.object(card_conversation.CardConversation,
                                  "_restore", restore), change_mode():
            code, lines, text = self.run_geo(
                script, "yes", "s", f"{BLOCK} and submit.", release(script),
                SET, "a", "a", keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertEqual(1, text.count(CUT))
        # The cut waited for the tool, then gave the submission back.
        self.assertEqual(["tool start", "tool end", "restore"],
                         [event for event in script.events
                          if not event.startswith(("turn", "late"))])
        talk = self.talks(script)[0]
        self.assertEqual("repair_required", talk["replies"][0]["status"])
        self.assertEqual("accepted", talk["replies"][-1]["status"])
        # CHANGED (2026-11-14, change result): the request after the accepted
        # change adds one completed row. It was ["interrupted", "interrupted",
        # "completed"].
        self.assertEqual(["interrupted", "interrupted", "completed", "completed"],
                         [row["status"] for row in self.log_rows()])

    @presses_ctrl_c
    def test_a_ctrl_c_while_the_cut_waits_for_a_tool_stops_the_run(self):
        script = self.new_script()
        script.cut_calls = invalid_submission
        script.press = lambda: None
        script.late = late_changes

        def escape_then_ctrl_c():
            script.keys.press()
            timer = threading.Timer(0.15, os.kill, (os.getpid(), signal.SIGINT))
            timer.start()

        # CHANGED (2026-10-08, no word triggers): the word "submit" of the
        # message opened change mode (message_mode). No word picks the mode
        # now, so the test sets the change mode with change_mode(), as the
        # other cut tests with a submission do. This is an input change
        # only; no assertion changed.
        with self.slow_tool(script, escape_then_ctrl_c), change_mode():
            code, lines, text = self.run_geo(
                script, "yes", "s", f"{BLOCK} and submit.", QUESTION, "a", "a",
                keys=script.keys)
        self.assertEqual(130, code, text)
        self.assertNotIn(CUT, text)
        self.assertIn("The GEO run was interrupted. Its completed work was kept.",
                      text)
        # The fence stays: the late reply after the stop changes nothing.
        release(script)(None)
        self.assertEqual("stopped", self.talks(script)[0]["late"]["status"])
        self.assertEqual(1, len(self.attempts("subnatid1")))

    # CHANGED (2026-10-02, Escape stops one message, verifier round 1).
    # Owner, 2026-10-02: "can we not use control C to stop one message can
    # we use escape?". The brief keeps the request audit complete: every
    # request gets its value-free log row. The program ends at the return
    # of a stopped run, and the worker thread ends with it. So the three
    # tests below look at the log rows at the return of the run. The turn
    # of QUESTION makes one invalid submission in one request, and that
    # request gets its row only after its tool ends.

    def stopped_in_a_tool(self, script, during, seconds=0.4):
        """The GEO run whose first message makes one invalid submission.
        ``during`` runs while its tool runs. Returns the code, the text,
        and the log rows, the counted requests and the tool end at the
        return of the run."""
        script.talk_with = lambda opening, first: invalid_submission(opening)
        # CHANGED (2026-10-07, small [s] context): QUESTION opens change
        # mode here (change_mode), so its submission reaches the slow tool,
        # as before. Question mode refuses a submission before any tool
        # runs. This is an input change only; no assertion changed. Owner,
        # 2026-10-06: "yes, we need to fix that [s] code".
        with self.slow_tool(script, during, seconds), change_mode():
            code, lines, text = self.run_geo(
                script, "yes", "s", QUESTION, "a", "a", keys=script.keys)
            at_return = ([row["status"] for row in self.log_rows()],
                         self.talks(script)[0]["requests"],
                         "tool end" in script.events)
        return code, text, at_return

    @presses_ctrl_c
    def test_a_ctrl_c_while_a_tool_runs_logs_its_request_first(self):
        script = self.new_script()

        def ctrl_c():
            threading.Timer(0.1, os.kill, (os.getpid(), signal.SIGINT)).start()

        code, text, at_return = self.stopped_in_a_tool(script, ctrl_c)
        self.assertEqual(130, code, text)
        self.assertNotIn(CUT, text)
        self.assertIn("The GEO run was interrupted. Its completed work was kept.",
                      text)
        # The tool ended first, then the request got its row.
        self.assertEqual((["interrupted"], 1, True), at_return)
        self.assertEqual((1, 1, False), (script.keys.starts,
                                         script.keys.stops, script.keys.active))
        # The worker ends after the stop. It adds no second row.
        release(script)(None)
        talk = self.talks(script)[0]
        self.assertEqual("repair_required", talk["replies"][0]["status"])
        self.assertEqual(["interrupted"],
                         [row["status"] for row in self.log_rows()])
        self.assertEqual(1, len(self.attempts("subnatid1")))

    @presses_ctrl_c
    def test_a_ctrl_c_while_the_cut_waits_for_a_tool_logs_its_request(self):
        script = self.new_script()

        def escape_then_ctrl_c():
            script.keys.press()
            threading.Timer(0.15, os.kill, (os.getpid(), signal.SIGINT)).start()

        code, text, at_return = self.stopped_in_a_tool(script, escape_then_ctrl_c)
        self.assertEqual(130, code, text)
        self.assertNotIn(CUT, text)
        self.assertEqual((["interrupted"], 1, True), at_return)
        release(script)(None)
        self.assertEqual(["interrupted"],
                         [row["status"] for row in self.log_rows()])

    @presses_ctrl_c
    def test_a_second_ctrl_c_stops_the_wait_for_a_tool_at_once(self):
        # The other direction: the wait for the tool does not hold the run.
        # A second Ctrl-C stops the run at once, while the tool still runs.
        script = self.new_script()
        seen = {}

        def two_ctrl_c():
            seen["start"] = time.monotonic()
            for seconds in (0.1, 0.4):
                threading.Timer(seconds, os.kill,
                                (os.getpid(), signal.SIGINT)).start()

        code, text, at_return = self.stopped_in_a_tool(
            script, two_ctrl_c, seconds=3.0)
        waited = time.monotonic() - seen["start"]
        self.assertEqual(130, code, text)
        self.assertNotIn(CUT, text)
        # The run returned before the tool ended.
        self.assertFalse(at_return[2])
        self.assertLess(waited, 2.0)
        # The fence stays: the worker ends and saves nothing.
        release(script)(None)
        self.assertEqual(1, len(self.attempts("subnatid1")))

    def test_two_escapes_cut_two_messages(self):
        # The rule of a second Ctrl-C within 2 seconds goes: two cuts in a
        # row cut two messages, and the run goes on.
        script = self.new_script()
        script.talk_with = lambda opening, first: []

        def next_block(_prompt):
            script.release.set()
            release(script)(_prompt)
            script.release.clear()

        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} one.", next_block, f"{BLOCK} two.",
            release(script), "", "a", "a", keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertEqual(2, script.blocked)
        self.assertEqual(2, text.count(CUT))
        self.assertNotIn("interrupted", text)
        self.assertIn("subnatid1 approved", text)

    @presses_ctrl_c
    def test_a_ctrl_c_while_the_agent_works_stops_the_run(self):
        script = self.new_script()
        script.late = late_changes
        script.press = lambda: os.kill(os.getpid(), signal.SIGINT)
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} one.", QUESTION, "a", "a",
            keys=script.keys)
        self.assertEqual(130, code, text)
        self.assertNotIn(CUT, text)
        self.assertIn("The GEO run was interrupted. Its completed work was kept.",
                      text)
        # The question did not come again.
        self.assertEqual(1, text.count(ASK))
        self.assertEqual(1, len(self.attempts("subnatid1")))
        self.assertEqual((1, 1, False), (script.keys.starts,
                                         script.keys.stops, script.keys.active))
        self.assertEqual(["interrupted"],
                         [row["status"] for row in self.log_rows()])
        # The late reply after the stop changes nothing, and its extra
        # request gets its row.
        release(script)(None)
        self.assertEqual("stopped", self.talks(script)[0]["late"]["status"])
        self.assertEqual(1, len(self.attempts("subnatid1")))
        self.assertEqual(["interrupted", "interrupted"],
                         [row["status"] for row in self.log_rows()])

    @presses_ctrl_c
    def test_a_ctrl_c_with_no_key_source_stops_the_run(self):
        # With no terminal, the turn runs in the main thread, and a Ctrl-C
        # stops the run too.
        script = self.new_script()
        script.press = lambda: os.kill(os.getpid(), signal.SIGINT)
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} one.", QUESTION, "a", "a")
        self.assertEqual(130, code, text)
        self.assertNotIn(CUT, text)
        self.assertIn("The GEO run was interrupted. Its completed work was kept.",
                      text)

    def test_a_ctrl_c_at_the_question_stops_the_run(self):
        script = self.new_script()
        code, lines, text = self.run_geo(script, "yes", "s", CTRL_C,
                                         keys=script.keys)
        self.assertEqual(130, code, text)
        self.assertNotIn(CUT, text)
        self.assertIn("The GEO run was interrupted. Its completed work was kept.",
                      text)
        # After a cut, a Ctrl-C at the question stops the run too.
        script = self.new_script()
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} one.", release(script), CTRL_C,
            keys=script.keys)
        self.assertEqual(130, code, text)
        self.assertEqual(1, text.count(CUT))
        self.assertIn("The GEO run was interrupted. Its completed work was kept.",
                      text)

    def test_an_error_in_the_worker_ends_the_talk_and_stops_the_keys(self):
        script = self.new_script()
        script.fail_with = RuntimeError("invented fault")
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} one.", "a", "a", keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertIn(card_conversation.STOPPED.format(reason="RuntimeError"),
                      text)
        self.assertNotIn(CUT, text)
        self.assertIn("subnatid1 approved", text)
        self.assertEqual((1, 1, False), (script.keys.starts,
                                         script.keys.stops, script.keys.active))

    def test_write_readme_asks_in_the_main_thread_with_the_keys_stopped(self):
        script = self.new_script()
        seen = {}

        def write(arguments):
            seen["main"] = threading.current_thread() is threading.main_thread()
            seen["keys"] = script.keys.active
            return "The invented note was written."

        script.talk_with = lambda opening, first: [
            (card_conversation.README_TOOL, {"text": "An invented note."})]
        with mock.patch.object(card_conversation, "readme_tool",
                               lambda *_args, **_kwargs: write):
            code, lines, text = self.run_geo(
                script, "yes", "s", "Write a note.", "", "a", "a",
                keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertEqual({"main": True, "keys": False}, seen)
        self.assertEqual({"tool": card_conversation.README_TOOL,
                          "result": "The invented note was written."},
                         self.talks(script)[0]["replies"][0])
        # The key source started again after the answer, and stopped at the
        # end of the turn.
        self.assertEqual((2, 2, False), (script.keys.starts,
                                         script.keys.stops, script.keys.active))

    def test_with_no_key_source_write_readme_runs_in_the_turn(self):
        # The other direction: with no key source, the note runs at once in
        # the thread of the turn (the main thread), and no key source starts.
        script = self.new_script()
        seen = {}

        def write(arguments):
            seen["main"] = threading.current_thread() is threading.main_thread()
            seen["threads"] = [thread.name for thread in threading.enumerate()]
            return "The invented note was written."

        script.talk_with = lambda opening, first: [
            (card_conversation.README_TOOL, {"text": "An invented note."})]
        with mock.patch.object(card_conversation, "readme_tool",
                               lambda *_args, **_kwargs: write):
            code, lines, text = self.run_geo(script, "yes", "s",
                                             "Write a note.", "", "a", "a")
        self.assertEqual(0, code, text)
        self.assertTrue(seen["main"])
        self.assertNotIn("card-conversation-turn", seen["threads"])
        self.assertEqual(0, script.keys.starts)

    # Added (2026-10-02, verifier round 2). Owner, 2026-10-02: "can we not
    # use control C to stop one message can we use escape?". The brief: a
    # reply after the cut "must never change the chain, the session, the
    # slots, the saved proposal or the request audit". The tests below
    # prove each part of the fence that no earlier test saw. Each test has
    # its other direction. No earlier assertion changed.

    def keep_sessions(self):
        """The conversations that talk() builds, and the patch of
        card_conversation._start that keeps them."""
        sessions: list[card_conversation.CardConversation] = []
        real = card_conversation._start

        def start(*args, **kwargs):
            session = real(*args, **kwargs)
            # CHANGED (2026-11-14, [s] on every card): the session of the
            # token figure of the first box makes no request, so the list
            # leaves it out.
            if not isinstance(session.runner, card_conversation._NoRequests):
                sessions.append(session)
            return session

        return sessions, mock.patch.object(card_conversation, "_start", start)

    def test_an_error_in_the_watch_fences_the_late_reply(self):
        # The key read fails while the worker waits for the gateway. The
        # error goes up as before: the talk ends with one line, and the run
        # goes on. The fence stops the worker: its late submission is
        # refused, no attempt is saved, and each request has its row.
        script = self.new_script()
        script.late = late_submits
        script.press = lambda: None
        keys = BrokenKeys(script)
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} and stop.", "a", "a", keys=keys)
        self.assertEqual(0, code, text)
        self.assertIn(card_conversation.STOPPED.format(reason="OSError"), text)
        self.assertNotIn(CUT, text)
        self.assertIn("subnatid1 approved", text)
        self.assertEqual((1, 1, False), (keys.starts, keys.stops, keys.active))
        release(script)(None)
        self.assertEqual("stopped", self.talks(script)[0]["late"]["status"])
        self.assertEqual(1, len(self.attempts("subnatid1")))
        self.assertEqual(["interrupted"],
                         [row["status"] for row in self.log_rows()])

    def test_with_no_error_the_reply_of_the_blocked_turn_is_accepted(self):
        # The other direction: with no error and no Escape, the same reply
        # submits the proposal, and the runtime accepts it. The fence does
        # not stop correct work.
        script = self.new_script()
        script.late = late_submits
        script.press = lambda: threading.Timer(0.2, script.release.set).start()
        # CHANGED (2026-10-08, no word triggers): the word "submit" of the
        # message opened change mode (message_mode). No word picks the mode
        # now, so the test sets the change mode with change_mode(), as the
        # other cut tests with a submission do. This is an input change
        # only; no assertion changed.
        with change_mode():
            code, lines, text = self.run_geo(
                script, "yes", "s", f"{BLOCK} and submit.", "a", "a",
                keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertEqual("accepted", self.talks(script)[0]["late"]["status"])
        self.assertIn(card_conversation.REVISED, text)
        self.assertEqual(2, len(self.attempts("subnatid1")))
        # CHANGED (2026-11-14, change result): the request after the accepted
        # change adds one completed row. It was ["completed"].
        self.assertEqual(["completed", "completed"],
                         [row["status"] for row in self.log_rows()])

    def test_a_late_worker_sends_no_new_request_after_the_cut(self):
        # should_stop is true after the cut, so the late worker sends no new
        # paid request. The cut request has its one row.
        script = self.new_script()
        script.late = late_asks_again
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} one.", release(script), "", "a",
            "a", keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertEqual(1, text.count(CUT))
        talk = self.talks(script)[0]
        self.assertEqual("refused", talk["next_request"])
        self.assertEqual(1, talk["requests"])
        self.assertEqual(["interrupted"],
                         [row["status"] for row in self.log_rows()])

    def test_without_a_cut_the_worker_sends_its_next_request(self):
        # The other direction: with no Escape, should_stop is false at the
        # same point, and the worker sends its next request.
        script = self.new_script()
        script.late = late_asks_again
        script.press = lambda: threading.Timer(0.2, script.release.set).start()
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} and answer.", "", "a", "a",
            keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertNotIn(CUT, text)
        talk = self.talks(script)[0]
        self.assertEqual("sent", talk["next_request"])
        self.assertEqual(2, talk["requests"])
        self.assertEqual(["completed", "completed"],
                         [row["status"] for row in self.log_rows()])

    def test_a_tool_report_after_the_escape_does_not_reach_the_live_line(self):
        # A tool that runs at the Escape ends first. A report of the tool
        # after the fence (as the progress report of a questionnaire read)
        # does not reach the live line. Its report before the Escape does.
        script = self.new_script()
        script.cut_calls = invalid_submission
        script.press = lambda: None
        told: list[str] = []
        real_tell = section_session.SectionFillSession._tell
        real_dispatch = section_session.SectionFillSession.dispatch

        def tell(session, **fields):
            if isinstance(session, card_conversation.CardConversation) \
                    and "action" in fields:
                told.append(fields["action"])
            real_tell(session, **fields)

        def dispatch(conversation, name, arguments):
            if (not isinstance(conversation, card_conversation.CardConversation)
                    or name != "submit_variable_proposal"):
                return real_dispatch(conversation, name, arguments)
            conversation._tell(action="before the Escape")
            result = real_dispatch(conversation, name, arguments)
            script.keys.press()
            end = time.monotonic() + 10
            while not conversation._fenced and time.monotonic() < end:
                threading.Event().wait(0.01)
            conversation._tell(action="after the Escape")
            return result

        # CHANGED (2026-10-08, no word triggers): the word "submit" of the
        # message opened change mode (message_mode). No word picks the mode
        # now, so the test sets the change mode with change_mode(), as the
        # other cut tests with a submission do. This is an input change
        # only; no assertion changed.
        with mock.patch.object(section_session.SectionFillSession, "_tell",
                               tell), \
                mock.patch.object(section_session.SectionFillSession,
                                  "dispatch", dispatch), change_mode():
            code, lines, text = self.run_geo(
                script, "yes", "s", f"{BLOCK} and submit.", release(script),
                "", "a", "a", keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertEqual(1, text.count(CUT))
        self.assertIn("before the Escape", told)
        self.assertNotIn("after the Escape", told)

    def test_a_late_retry_after_the_cut_forgets_no_read(self):
        # The real runner calls retry_text (_rehydrate) after a lost chain.
        # A late worker that does so after the cut gets the opening, and the
        # session keeps the read of the message before the cut.
        script = self.new_script()
        script.talk_with = read_region
        sessions, keep = self.keep_sessions()

        def late_retry(runner, opening):
            runner.record["retried"] = json.loads(
                sessions[0]._rehydrate())["message_type"]

        script.late = late_retry
        with keep:
            code, lines, text = self.run_geo(
                script, "yes", "s", QUESTION, f"{BLOCK} one.", release(script),
                "", "a", "a", keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertEqual(1, text.count(CUT))
        self.assertEqual(TALK, self.talks(script)[0]["retried"])
        self.assertEqual(REGION_READ, sessions[0]._evidence_reads)

    def test_a_retry_in_a_turn_that_nobody_cut_forgets_the_reads(self):
        # The other direction: with no cut, the same retry forgets the reads
        # (the lost chain took them), as the fill rule says.
        script = self.new_script()
        script.talk_with = read_region
        script.press = lambda: threading.Timer(0.2, script.release.set).start()
        sessions, keep = self.keep_sessions()

        def late_retry(runner, opening):
            runner.record["reads before"] = set(sessions[0]._evidence_reads)
            runner.record["retried"] = json.loads(
                sessions[0]._rehydrate())["message_type"]

        script.late = late_retry
        with keep:
            code, lines, text = self.run_geo(
                script, "yes", "s", QUESTION, f"{BLOCK} and answer.", "",
                "a", "a", keys=script.keys)
        self.assertEqual(0, code, text)
        self.assertNotIn(CUT, text)
        talk = self.talks(script)[0]
        self.assertEqual(TALK, talk["retried"])
        self.assertEqual(REGION_READ, talk["reads before"])
        self.assertEqual(set(), sessions[0]._evidence_reads)


@needs_a_pty
class TheRealTerminalTests(GeoTalkCase):
    """Escape on a real pseudo-terminal (escape_keys.PosixKeys): a lone
    Escape cuts, an arrow key and a letter do not, and the terminal mode
    comes back. Added (2026-10-02, Escape stops one message)."""

    def setUp(self):
        super().setUp()
        self.master, self.slave = pty.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, self.slave)
        self.before = termios.tcgetattr(self.slave)

    def test_a_lone_escape_cuts_and_the_mode_comes_back(self):
        script = self.new_script()
        script.talk_with = lambda opening, first: []
        script.talk_reply = "The column Region gives the region."
        script.press = lambda: os.write(self.master, b"\x1b")
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} on this one.", release(script),
            QUESTION, "", "a", "a", keys=escape_keys.PosixKeys(self.slave))
        self.assertEqual(0, code, text)
        self.assertEqual(1, text.count(CUT))
        self.assertIn("  │ The column Region gives the region.", lines)
        self.assertEqual(self.before, termios.tcgetattr(self.slave))

    def test_an_arrow_key_and_a_letter_do_not_cut(self):
        script = self.new_script()

        def press():
            os.write(self.master, b"\x1b[Ax\x1bOP")
            threading.Timer(0.3, script.release.set).start()

        script.press = press
        code, lines, text = self.run_geo(
            script, "yes", "s", f"{BLOCK} and answer.", "", "a", "a",
            keys=escape_keys.PosixKeys(self.slave))
        self.assertEqual(0, code, text)
        self.assertNotIn(CUT, text)
        self.assertIn("  │ " + WAITED_REPLY, lines)
        self.assertEqual(self.before, termios.tcgetattr(self.slave))


class TheChatRunnerChainTests(unittest.TestCase):
    """The chain of the real ChatRunner (Responses transport): after a
    rewind, the next request does not name the response of the cut turn."""

    def test_rewind_drops_the_cut_turn(self):
        sent: list[dict] = []

        class Response:
            def __init__(self, number):
                self.id = f"resp-{number}"
                self.output = []
                self.output_text = "An invented reply."
                self.status = "completed"
                self.usage = None
                self.incomplete_details = None

        class Responses:
            def create(self, **kwargs):
                sent.append(kwargs)
                return Response(len(sent))

        class Client:
            responses = Responses()

        with mock.patch.object(readiness_chat.wb_auth, "company_client",
                               return_value=Client()), \
                mock.patch.object(readiness_chat.wb_auth, "company_model",
                                  return_value="invented-model"), \
                mock.patch.object(readiness_chat.gld_settings, "get",
                                  side_effect=lambda key, default=None: default):
            runner = readiness_chat.build_runner(
                "company", "invented rules", [], lambda *_args: "")
        runner.run_turn("first")
        mark = runner.chain_mark()
        runner.run_turn("cut")
        self.assertEqual("resp-1", sent[1].get("previous_response_id"))
        self.assertTrue(runner.rewind(mark))
        runner.run_turn("next")
        # The next request chains from the turn before the cut one.
        self.assertEqual("resp-1", sent[2].get("previous_response_id"))
        # The other direction: with no rewind, it chains from the cut turn.
        runner.run_turn("after")
        self.assertEqual("resp-3", sent[3].get("previous_response_id"))
        # A custom runner cannot rewind.
        self.assertIsNone(card_conversation._chain_mark(object()))
        self.assertFalse(card_conversation._chain_rewind(object(), mark))


# ---------------------------------------------------------------------------
# item 9: the short text table
# ---------------------------------------------------------------------------


def number_lines(variable, values):
    summary = executor.result_summary(variable, values)
    result = {"summary": summary,
              "diagnostics": {"out_of_scope_rows": 0, "scope_unknown_rows": 0,
                              "unmapped_rows": 0, "answered_anyway_rows": 0}}
    screen = plan_page.Screen(say=lambda _line: None)
    return [ESCAPE.sub("", line) for line in review._variable_number_lines(
        screen, base(variable), result)]


class TheShortTextTableTests(unittest.TestCase):
    def test_wave_with_two_values_tabulates(self):
        lines = number_lines("wave", ["2023Q4"] * 5 + ["2024Q1"] * 3 + [""])
        # CHANGED (2026-10-02, one fact a line): the universe line is two
        # fact lines, so the table starts at line 3, not line 2. Before,
        # lines[0] was "universe: everyone, 9 people asked". Owner,
        # 2026-10-02: "Card universe line two lines yes".
        self.assertEqual(["universe       everyone", "people asked   9"], lines[:2])
        self.assertRegex(lines[2], r"^2023Q4 +5   55\.6%$")
        self.assertRegex(lines[3], r"^2024Q1 +3   33\.3%$")
        self.assertRegex(lines[4], r"^Blank +1   11\.1%$")
        self.assertFalse(any(line.startswith(("distinct values", "with a value"))
                             for line in lines))

    def test_a_longer_list_or_a_longer_value_keeps_the_counts(self):
        thirteen = [f"W{number:02d}" for number in range(13)]
        twelve = thirteen[:12]
        long = "x" * (executor.TEXT_TABLE_CHARS + 1)
        exact = "y" * executor.TEXT_TABLE_CHARS
        for values, table in ((thirteen, False), ([long, "Q1"], False),
                              (twelve, True), ([exact, "Q1"], True)):
            with self.subTest(values=values[:2], table=table):
                lines = number_lines("wave", values)
                # CHANGED (2026-10-02, one fact a line): line 3, not line 2,
                # because the universe line is two fact lines now.
                self.assertEqual(not table, lines[2].startswith("distinct values"))
                self.assertEqual(not table, any(long in line for line in lines)
                                 or not table)
                summary = executor.result_summary("wave", values)
                self.assertEqual(table, "values" in summary)
        # The 31-character value never shows.
        self.assertFalse(any(long in line
                             for line in number_lines("wave", [long, "Q1"])))
        # A number in the counts form is not text: no table.
        self.assertNotIn("values", executor.result_summary("relationcs", [1, 2]))

    def test_the_card_shows_the_values_and_the_model_gets_none(self):
        # The card of a copy with 4 short texts tabulates them; the facts of
        # the [s] conversation and the summary of the automatic revision
        # keep the counts only, as before.
        case = card_tests.VariableCardTests(
            methodName="test_the_numbers_follow_the_summary_form")
        case.setUp()
        self.addCleanup(case.doCleanups)
        root = card_tests.VariableCardTests.attempt(case, copy_proposal())
        saved = json.loads((root / review.RESULT_RECORD).read_text())
        self.assertIn("values", saved["summary"])
        card = "\n".join(card_tests.VariableCardTests.card(case, root))
        self.assertRegex(card, r"\n +99\s+1\s+20.0%")
        facts = review.conversation_facts(root)["result_summary"]
        self.assertEqual({"form": "counts", "total_rows": 5,
                          "distinct_values": 4, "missing_rows": 1}, facts)
        self.assertEqual(facts, review.model_summary(saved["summary"]))
        # The other direction: another form keeps every key.
        numbers = executor.result_summary("int_month", [1.0, 2.0])
        self.assertEqual(numbers, review.model_summary(numbers))

    def test_the_saved_summary_is_checked(self):
        good = executor.result_summary("wave", ["Q1", "Q1", "Q2", ""])
        review._check_variable_summary(good, "wave", base("wave"))
        old = {key: value for key, value in good.items() if key != "values"}
        review._check_variable_summary(old, "wave", base("wave"))
        broken = [
            {**good, "values": good["values"][:1]},
            {**good, "values": [{"value": "Q1", "rows": 3},
                                {"value": "Q2", "rows": 1}]},
            {**good, "values": [{"value": "x" * 31, "rows": 2},
                                {"value": "Q2", "rows": 1}]},
            {**good, "values": [{"value": 1, "rows": 2},
                                {"value": "Q2", "rows": 1}]},
            {**good, "values": [{"value": "Q1", "rows": 2, "percent": 1.0},
                                {"value": "Q2", "rows": 1}]},
            {**good, "values": [{"value": "Q1", "rows": 2},
                                {"value": "Q1", "rows": 1}]},
            {**good, "values": "Q1"},
        ]
        for summary in broken:
            with self.subTest(summary=summary["values"]):
                with self.assertRaises(review.ProposalReviewError):
                    review._check_variable_summary(summary, "wave", base("wave"))


if __name__ == "__main__":
    if sys.argv[1:] == ["--write-golden"]:
        for name, text in golden_texts().items():
            (GOLDEN / name).write_text(text, encoding="utf-8")
        print("wrote", ", ".join(sorted(golden_texts())))
    else:
        unittest.main()
