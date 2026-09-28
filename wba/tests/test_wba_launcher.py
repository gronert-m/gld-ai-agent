"""Text tests for wba/wba.bat, the Windows launcher in this folder.

The owner asked on 2026-09-28 that wba "directory" work. The launcher
now looks for Python the way bin/harmonization.bat does: the py
launcher first, then python3, then python. Each exit line returns the
exit code of the run. These tests read the text only. They run no cmd.exe.
"""
from __future__ import annotations

import unittest
from pathlib import Path

WBA = Path(__file__).resolve().parents[1]
LAUNCHER = WBA / "wba.bat"
CALLS = ('py -3 "%DOOR%" %*', 'python3 "%DOOR%" %*', 'python "%DOOR%" %*')


def errorlevel_in_block(text: str) -> list[str]:
    """The lines that read %ERRORLEVEL% inside a parenthesized block.
    cmd.exe expands them when it reads the block, before the run."""
    held: list[str] = []
    depth = 0
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(")"):
            depth -= 1
        if depth > 0 and "%ERRORLEVEL%" in stripped.upper():
            held.append(stripped)
        if stripped.endswith("("):
            depth += 1
    return held


def fallback_problems(text: str) -> list[str]:
    """What the launcher text lacks: each of the three calls, in order,
    each followed by its own exit line. [] when nothing is missing."""
    lines = [line.strip() for line in text.splitlines()]
    missing = [f"no call: {call}" for call in CALLS if call not in lines]
    if missing:
        return missing
    places = [lines.index(call) for call in CALLS]
    problems = [] if places == sorted(places) else ["the order is wrong"]
    problems += [f"no exit line after: {call}" for call in CALLS
                 if lines[lines.index(call) + 1:lines.index(call) + 2]
                 != ["exit /b %ERRORLEVEL%"]]
    if sum(line.startswith("python ") for line in lines) != 1:
        problems.append("a second bare python call")
    return problems


class LauncherTests(unittest.TestCase):

    def test_every_line_ends_in_crlf(self):
        data = LAUNCHER.read_bytes()
        self.assertTrue(data.endswith(b"\r\n"))
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""),
                         "every line ends in CRLF")

    def test_the_launcher_calls_wba_py_beside_it(self):
        text = LAUNCHER.read_text(encoding="ascii")
        self.assertIn('set "HERE=%~dp0"', text)
        self.assertIn('set "DOOR=%HERE%wba.py"', text)
        self.assertTrue((WBA / "wba.py").is_file())
        self.assertTrue(text.startswith("@echo off"))

    def test_the_interpreter_fallback_order(self):
        text = LAUNCHER.read_text(encoding="ascii")
        self.assertEqual([], fallback_problems(text))
        self.assertLess(text.index("where py "), text.index(CALLS[0]))
        self.assertLess(text.index("where python3 "), text.index(CALLS[1]))

    def test_each_run_exits_with_its_own_error_level(self):
        text = LAUNCHER.read_text(encoding="ascii")
        self.assertEqual([], errorlevel_in_block(text))
        lines = [line.strip() for line in text.splitlines()]
        for call in CALLS:
            with self.subTest(call=call):
                self.assertEqual("exit /b %ERRORLEVEL%",
                                 lines[lines.index(call) + 1])
        # The check finds the fault of a launcher that exits in a block.
        old = ('if %ERRORLEVEL%==0 (\r\n    py -3 "%DOOR%" %*\r\n'
               '    exit /b %ERRORLEVEL%\r\n)\r\n')
        self.assertEqual(["exit /b %ERRORLEVEL%"], errorlevel_in_block(old))

    def test_the_launcher_of_d91b0fd_fails_the_fallback_check(self):
        """The check has teeth: the launcher of d91b0fd called a bare
        python and returned no exit code of its own."""
        old = ('@echo off\r\n'
               'rem wba - a general-purpose agent for one workspace folder.\r\n'
               'rem Usage: wba C:\\path\\to\\folder\r\n'
               'python "%~dp0wba.py" %*\r\n')
        self.assertEqual(["no call: " + call for call in CALLS],
                         fallback_problems(old))


if __name__ == "__main__":
    unittest.main()
