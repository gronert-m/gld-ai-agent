"""Tests for the one color of a question to the person (theme.py).

Added (2026-10-15, reply style, item 4). Owner, 2026-10-15: "they should be
all consistent, when asking spawn agent, there is a color right?... make
sure we do that". Every line that asks the person to type an answer has
theme.QUESTION_COLOR (cyan): the chat prompts of ui.ask, the prompts of the
readiness screens (child_screen.Screen.ask and blocks.Blocks) and, in
Codes/harmonization/tests/test_question_color.py, the questions of the plan
page, the run start, the cards and [s]. A plain screen shows the same words
with no color. Billable boxes and flags keep yellow. Every text is invented.
No model call and no network call happens.
"""
from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import blocks  # noqa: E402
import child_screen  # noqa: E402
import theme  # noqa: E402
import ui  # noqa: E402

CYAN = "\x1b[36m"
YELLOW = "\x1b[33m"
BOLD = "\x1b[1m"
STYLED = {"GLD_PLAIN": "", "GLD_THEME": "", "GLD_GLYPHS": "unicode"}


class _Terminal(io.StringIO):
    """A captured stream that says it is a terminal."""

    def isatty(self) -> bool:
        return True


class TheConstantTests(unittest.TestCase):

    def test_the_question_color_is_cyan(self):
        self.assertEqual("c", theme.QUESTION_COLOR)
        self.assertEqual("cyan", theme.QUESTION_STYLE)
        self.assertEqual(CYAN + "q" + "\x1b[0m",
                         theme.paint(theme.QUESTION_COLOR, "q"))

    def test_a_billable_box_keeps_yellow(self):
        box = theme.billable_box("title", ["one line"],
                                 glyph_set_name="unicode")
        self.assertTrue(box.startswith(YELLOW), box)
        self.assertNotIn(CYAN, box)


class TheChatPromptTests(unittest.TestCase):

    def test_ui_ask_paints_the_prompt_cyan(self):
        try:
            from rich.console import Console  # noqa: PLC0415
        except ImportError:
            self.skipTest("rich is needed")
        buffer = io.StringIO()
        console = Console(file=buffer, force_terminal=True, width=80,
                          color_system="standard", highlight=False)
        with mock.patch.object(ui, "_console", console), \
                mock.patch("builtins.input", lambda *a: "yes"):
            self.assertEqual("yes", ui.ask("you> "))
        shown = buffer.getvalue()
        self.assertIn(CYAN + "you> ", shown)
        self.assertNotIn("\x1b[1;35m", shown)  # the bold magenta of before

    def test_a_plain_ui_ask_has_no_color(self):
        asked = []
        with mock.patch.object(ui, "_console", False), \
                mock.patch("builtins.input",
                           lambda prompt="": asked.append(prompt) or "no"):
            self.assertEqual("no", ui.ask("you> "))
        self.assertEqual(["you> "], asked)


class TheScreenPromptTests(unittest.TestCase):

    def test_the_child_screen_question_is_cyan(self):
        asked: list[str] = []
        with mock.patch.dict(os.environ, STYLED):
            screen = child_screen.Screen(_Terminal())
            self.assertTrue(screen.styled)
            screen.ask("Type yes to run it (Enter skips): ",
                       lambda shown: asked.append(shown) or "")
        self.assertIn(CYAN + "Type yes to run it", asked[0])
        self.assertNotIn(BOLD + "Type yes", asked[0])

    def test_the_block_prompt_is_cyan_and_no_longer_yellow(self):
        asked: list[str] = []
        with mock.patch.dict(os.environ, STYLED):
            view = blocks.Blocks(child_screen.Screen(_Terminal()),
                                 ask=lambda shown: asked.append(shown) or "y")
            self.assertEqual("y", view.prompt("Type yes to run it (Enter skips):",
                                              back=False))
        self.assertIn(CYAN + "Type yes to run it", asked[0])
        self.assertNotIn(YELLOW + "Type yes", asked[0])

    def test_the_plain_prompts_hold_the_same_words_and_no_color(self):
        asked: list[str] = []
        with mock.patch.dict(os.environ, {"GLD_PLAIN": "1"}):
            screen = child_screen.Screen(io.StringIO())
            screen.ask("Type yes to run it (Enter skips): ",
                       lambda shown: asked.append(shown) or "")
            view = blocks.Blocks(child_screen.Screen(io.StringIO()),
                                 ask=lambda shown: asked.append(shown) or "")
            view.prompt("Type yes to run it (Enter skips):", back=False)
        for shown in asked:
            self.assertNotIn("\x1b", shown)
            self.assertIn("Type yes to run it (Enter skips):", shown)


class TheToolQuestionTests(unittest.TestCase):
    """The typed yes of a tool asks through ui.ask, so it is cyan. Added
    (2026-10-15, reply style, round 1 of the check). Before, the gates
    that gave the builtin input (the survey verbs of the chats, the prep
    tools, wba) printed a prompt with no color."""

    def styled_console(self):
        try:
            from rich.console import Console  # noqa: PLC0415
        except ImportError:
            self.skipTest("rich is needed")
        buffer = io.StringIO()
        return buffer, Console(file=buffer, force_terminal=True, width=80,
                               color_system="standard", highlight=False)

    def test_a_gate_with_the_builtin_input_asks_in_cyan(self):
        def prep_like_gate(confirm=input):
            # The default of the prep tools and of survey_tools.
            return ui.gate_confirm("move this file", ["MOVE invented.dta"],
                                   confirm)

        for answer, expected in (("y", True), ("no", False)):
            with self.subTest(answer=answer):
                buffer, console = self.styled_console()
                with mock.patch.object(ui, "_console", console), \
                        mock.patch("builtins.input", lambda *a: answer):
                    self.assertIs(expected, prep_like_gate())
                self.assertIn(CYAN + "  Type yes to move this file: ",
                              buffer.getvalue())

    def test_a_gate_with_its_own_function_keeps_it(self):
        asked: list[str] = []

        def trap(prompt):
            raise AssertionError(f"ui.ask was called: {prompt}")

        with mock.patch.object(ui, "_console", False), \
                mock.patch.object(ui, "confirm_panel", lambda *a: None), \
                mock.patch.object(ui, "ask", trap):
            self.assertTrue(ui.gate_confirm(
                "move this file", ["MOVE invented.dta"],
                lambda prompt: asked.append(prompt) or "yes"))
        self.assertEqual(["  Type yes to move this file: "], asked)

    def test_every_gated_survey_verb_of_the_chat_asks_through_ui_ask(self):
        import readiness_chat  # noqa: PLC0415
        import survey_tools  # noqa: PLC0415

        verbs = {
            "waive": {"target": "Data/Original/invented.dta",
                      "reason": "An invented copy."},
            "revoke_waiver": {"target": "Data/Original/invented.dta"},
            "rename_file": {"path": "Doc/a.txt", "new_name": "b.txt"},
            "apply_proposed_action": {"number": 1},
            "promote_doc": {},
            "split_pdf": {"path": "Doc/a.pdf", "pages": "1",
                          "new_name": "b.pdf"},
            "merge_pdfs": {"paths": ["Doc/a.pdf"], "new_name": "b.pdf"},
            "convert_document": {"path": "Doc/a.doc"},
            "create_folder": {"path": "Doc/Notes"},
            "move_file": {"path": "Doc/a.txt", "destination": "Doc/Old"},
            "copy_file": {"path": "Doc/a.txt", "destination": "Doc/Old"},
            "write_readme": {"text": "An invented note."},
            "apply_label_proposals": {"numbers": "1"},
            "run_doc_check": {},
        }
        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp) / "TST_2024_LFS"
            meta = survey / "Work" / "harmonization-readiness" / "metadata"
            meta.mkdir(parents=True)
            (survey / "Doc").mkdir()
            _, dispatch = readiness_chat.build_tools(
                meta, None, survey_root=survey, stage="readiness")
            for name, args in verbs.items():
                with self.subTest(verb=name), mock.patch.object(
                        survey_tools.SurveyTools, name, autospec=True,
                        return_value="fake") as tool:
                    self.assertEqual("fake", dispatch(name, args))
                    self.assertIs(ui.ask, tool.call_args.kwargs.get("confirm"))

    def test_a_real_chat_verb_asks_in_cyan(self):
        import readiness_chat  # noqa: PLC0415

        buffer, console = self.styled_console()
        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp) / "TST_2024_LFS"
            meta = survey / "Work" / "harmonization-readiness" / "metadata"
            meta.mkdir(parents=True)
            (survey / "Data" / "Original" / "Archive").mkdir(parents=True)
            (survey / "Data" / "Original" / "old.dta").write_bytes(b"invented")
            _, dispatch = readiness_chat.build_tools(
                meta, None, survey_root=survey, stage="readiness")
            with mock.patch.object(ui, "_console", console), \
                    mock.patch("builtins.input", lambda *a: "no"):
                out = dispatch("move_file", {
                    "path": "Data/Original/old.dta",
                    "destination": "Data/Original/Archive"})
            self.assertIn("did not confirm", out)
            self.assertTrue((survey / "Data" / "Original" / "old.dta").is_file())
        self.assertIn(CYAN + "  Type yes to move this file: ", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
