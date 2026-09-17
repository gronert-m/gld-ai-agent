"""ask() must not let a keystroke typed before the question answer it.

A long free stage invites a stray Enter. Without the flush, the buffered
empty line answers the next consent prompt the instant it appears, and a
person watches "not opened" print with no chance to type. The flush must
also leave a piped stdin alone, because every scripted test and every
mailbox run feeds answers through a pipe.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
READINESS = HERE.parent


class TestPipedStdinIsLeftAlone(unittest.TestCase):
    def test_answers_fed_through_a_pipe_still_arrive(self) -> None:
        """A pipe is not a tty, so the flush is a no-op and the fed
        answer is read whole."""
        child = textwrap.dedent("""
            import sys
            sys.path.insert(0, %r)
            import ui
            print("GOT:" + repr(ui.ask("q: ")))
        """) % str(READINESS)
        done = subprocess.run([sys.executable, "-c", child],
                              input="yes\n", capture_output=True,
                              text=True, timeout=30)
        self.assertIn("GOT:'yes'", done.stdout,
                      f"stdout: {done.stdout!r} stderr: {done.stderr!r}")


@unittest.skipUnless(os.name == "posix", "the tty half needs a pty")
class TestAStrayEnterDoesNotAnswerTheQuestion(unittest.TestCase):
    def test_pre_typed_line_is_dropped_and_the_real_answer_read(self) -> None:
        import pty  # noqa: PLC0415

        child = textwrap.dedent("""
            import sys, time
            sys.path.insert(0, %r)
            import ui
            time.sleep(0.6)
            print("GOT:" + repr(ui.ask("q: ")))
        """) % str(READINESS)
        master, slave = pty.openpty()
        try:
            proc = subprocess.Popen([sys.executable, "-c", child],
                                    stdin=slave, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True)
            os.write(master, b"stray enter pressed early\n")
            time.sleep(1.2)
            os.write(master, b"yes\n")
            out, _ = proc.communicate(timeout=30)
        finally:
            os.close(master)
            os.close(slave)
        self.assertIn("GOT:'yes'", out,
                      "the stray pre-typed line answered the question")


if __name__ == "__main__":
    unittest.main()
