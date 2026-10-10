"""Tests for the markdown theme of a model reply (ui.reply_theme).

Added (2026-10-10, kb-c7-win2). rich is not pinned. Newer versions of rich
changed the markdown defaults: the list bullet was bold yellow and is now
bold, and the number of a numbered item was bold yellow and is now cyan. In
K4 run 7 on the owner's Windows laptop (request 20261010-103252-kb-dry-run)
the golden file talk-screen-styled.txt failed for this reason. The console
of ui.chat_reply and the console of card_conversation.panel_lines now take
ui.reply_theme(), the markdown styles of rich 13.7.1.

``newer_rich`` gives the defaults of a newer rich for one block. The
harmonization test of the golden talk screen uses it too. Every text in
here is invented. No model call and no network call happens.
"""
from __future__ import annotations

import contextlib
import io
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import ui  # noqa: E402

try:
    import rich  # noqa: F401
except ImportError:
    rich = None

needs_rich = unittest.skipIf(rich is None, "rich is needed")

BULLET_13_7_1 = "\x1b[1;33m • "
BULLET_NEWER = "\x1b[1m • "
# An invented reply with a bullet list and a numbered list.
REPLY = "Two lists:\n\n- Alpha\n- Beta\n\n1. Gamma\n2. Delta"


@contextlib.contextmanager
def newer_rich():
    """The markdown defaults of a newer rich (the rich source of
    Textualize/rich master) for the block: the list bullet is bold, and the
    number of a numbered item is cyan. rich builds themes.DEFAULT, the
    theme of a console with no theme, from DEFAULT_STYLES when it is
    imported. So the block also gets a themes.DEFAULT that is built again
    from the changed styles, as the import of a newer rich builds it."""
    from rich import default_styles, themes  # noqa: PLC0415
    from rich.style import Style  # noqa: PLC0415
    from rich.theme import Theme  # noqa: PLC0415

    newer = {"markdown.item.bullet": Style(bold=True),
             "markdown.item.number": Style(color="cyan")}
    with mock.patch.dict(default_styles.DEFAULT_STYLES, newer), \
            mock.patch.object(themes, "DEFAULT",
                              Theme(default_styles.DEFAULT_STYLES)):
        yield


def rendered(theme=None) -> str:
    """REPLY in the panel of ui.reply_panel, on a console of 60 columns
    with ``theme`` (None: the default theme of rich)."""
    from rich.console import Console  # noqa: PLC0415

    buffer = io.StringIO()
    console = Console(file=buffer, width=60, force_terminal=True,
                      color_system="standard", highlight=False, emoji=False,
                      legacy_windows=False, theme=theme)
    console.print(ui.reply_panel(REPLY))
    return buffer.getvalue()


class _Terminal(io.StringIO):
    """A captured stdout that says it is a terminal."""

    def isatty(self) -> bool:
        return True


@needs_rich
class TheReplyThemeTests(unittest.TestCase):
    def test_the_simulation_gives_the_bullets_of_a_newer_rich(self):
        # The proof that newer_rich() works: a console with no theme gets
        # the bold bullet and the cyan number.
        with newer_rich():
            text = rendered()
        self.assertIn(BULLET_NEWER + "\x1b[0mAlpha", text)
        self.assertIn("\x1b[36m 1 \x1b[0mGamma", text)
        self.assertNotIn("\x1b[1;33m", text)

    def test_the_reply_theme_keeps_the_bullets_with_every_version(self):
        for name, block in (("installed rich", contextlib.nullcontext),
                            ("newer rich", newer_rich)):
            with self.subTest(rich=name), block():
                text = rendered(ui.reply_theme())
                self.assertIn(BULLET_13_7_1 + "\x1b[0mAlpha", text)
                self.assertIn("\x1b[1;33m 1 \x1b[0mGamma", text)
                self.assertNotIn(BULLET_NEWER, text)
                self.assertNotIn("\x1b[36m 1 ", text)

    def test_the_reply_styles_are_the_markdown_defaults_of_rich_13_7_1(self):
        import importlib.metadata  # noqa: PLC0415

        from rich.default_styles import DEFAULT_STYLES  # noqa: PLC0415
        from rich.style import Style  # noqa: PLC0415

        if importlib.metadata.version("rich") != "13.7.1":
            self.skipTest("the values come from rich 13.7.1")
        installed = {key: value for key, value in DEFAULT_STYLES.items()
                     if key.startswith("markdown.")}
        self.assertEqual(installed, {key: Style.parse(value)
                                     for key, value in ui.REPLY_STYLES.items()})

    def test_the_console_of_chat_reply_takes_the_reply_theme(self):
        from rich.style import Style  # noqa: PLC0415

        settings = types.ModuleType("gld_settings")
        settings.load = lambda: {}
        for name, block in (("installed rich", contextlib.nullcontext),
                            ("newer rich", newer_rich)):
            stdout = _Terminal()
            with self.subTest(rich=name), block(), \
                    mock.patch.dict(os.environ, {"TERM": "xterm"}, clear=True), \
                    mock.patch.dict(sys.modules, {"gld_settings": settings}), \
                    mock.patch.object(sys, "stdout", stdout), \
                    mock.patch.object(ui, "_console", None):
                console = ui._rich()
                self.assertIsNotNone(console)
                self.assertEqual(Style.parse("bold yellow"),
                                 console.get_style("markdown.item.bullet"))
                self.assertEqual(Style.parse("bold yellow"),
                                 console.get_style("markdown.item.number"))
                ui.chat_reply(REPLY)
            # On Windows, rich writes to sys.stdout through the console API
            # when the real console refuses VT processing, so the captured
            # text has no color codes there. The styles above decide.
            if sys.platform != "win32":
                self.assertIn(BULLET_13_7_1 + "\x1b[0mAlpha", stdout.getvalue())
                self.assertNotIn(BULLET_NEWER, stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
