"""The key watcher of the [s] conversation (escape_keys.py).

Added (2026-10-02, Escape stops one message). Owner, 2026-10-02: "can we
not use control C to stop one message can we use escape?".

The Windows tests use a fake msvcrt. The Mac and Linux tests use a real
pseudo-terminal (pty.openpty): the test writes the bytes of a key to the
master side, and the key source reads the slave side with the real
termios, tty and select. The Ctrl-C tests send a real SIGINT to this
process. Each rule is tested in both directions: Escape cuts, and no other
key cuts.

Added (2026-10-02, verifier round 2). Three tests are new, and no earlier
assertion changed. A Ctrl-C just after tty.setcbreak leaves the terminal
mode back (start() saves the mode first). A pipe gives no key source. A key
source that cannot start is never read.
"""
from __future__ import annotations

import io
import os
from pathlib import Path
import pty
import select
import signal
import sys
import termios
import threading
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE.parent) not in sys.path:
    sys.path.insert(0, str(HERE.parent))

import escape_keys  # noqa: E402


class FakeMsvcrt:
    """The two calls of msvcrt that WindowsKeys uses, over a list of
    characters. getwch() on an empty list would block, so it fails."""

    def __init__(self, *keys: str) -> None:
        self.keys = list(keys)

    def kbhit(self) -> bool:
        return bool(self.keys)

    def getwch(self) -> str:
        if not self.keys:
            raise AssertionError("getwch would block")
        return self.keys.pop(0)


class TheWindowsKeysTests(unittest.TestCase):
    def keys(self, *typed: str):
        fake = FakeMsvcrt(*typed)
        return escape_keys.WindowsKeys(fake, sleep=lambda _seconds: None), fake

    def test_escape_cuts(self):
        keys, fake = self.keys("\x1b")
        self.assertTrue(keys.escape(0))
        self.assertEqual([], fake.keys)

    def test_another_key_does_not_cut_and_is_dropped(self):
        for typed in (("a",), ("\r",), ("\x03",), ("y", "e", "s", "\r")):
            with self.subTest(typed=typed):
                keys, fake = self.keys(*typed)
                self.assertFalse(keys.escape(0))
                self.assertEqual([], fake.keys)

    def test_an_arrow_key_or_a_function_key_does_not_cut(self):
        # The up arrow is "\xe0" "H"; F1 is "\x00" ";". The second character
        # of an arrow key is not read as a key ("K" is the left arrow).
        for typed in (("\xe0", "H"), ("\xe0", "K"), ("\x00", ";"),
                      ("\x00", "\x1b")):
            with self.subTest(typed=typed):
                keys, fake = self.keys(*typed)
                self.assertFalse(keys.escape(0))
                self.assertEqual([], fake.keys)
        # The other direction: an Escape after an arrow key cuts.
        keys, fake = self.keys("\xe0", "K", "\x1b")
        self.assertTrue(keys.escape(0))

    def test_a_lone_prefix_character_does_not_block(self):
        # "\xe0" is also the letter a with a grave accent. With no second
        # character, the watcher does not wait for one.
        keys, fake = self.keys("\xe0")
        self.assertFalse(keys.escape(0))

    def test_the_wait_ends_at_the_timeout(self):
        now = [100.0]
        sleeps: list[float] = []

        def sleep(seconds):
            sleeps.append(seconds)
            now[0] += seconds

        keys = escape_keys.WindowsKeys(FakeMsvcrt(), clock=lambda: now[0],
                                       sleep=sleep)
        self.assertFalse(keys.escape(0.05))
        self.assertAlmostEqual(0.05, sum(sleeps))
        self.assertTrue(all(seconds <= 0.01 + 1e-9 for seconds in sleeps))

    def test_stop_drops_the_keys_that_wait(self):
        keys, fake = self.keys("a", "b", "\x1b")
        keys.start()
        keys.stop()
        self.assertEqual([], fake.keys)

    def test_terminal_keys_on_windows_reads_msvcrt(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        stream = os.fdopen(slave, "r")
        self.addCleanup(stream.close)
        fake = FakeMsvcrt("\x1b")
        with mock.patch.object(escape_keys.os, "name", "nt"), \
                mock.patch.dict(sys.modules, {"msvcrt": fake}):
            keys = escape_keys.terminal_keys(stream)
        self.assertIsInstance(keys, escape_keys.WindowsKeys)
        self.assertTrue(keys.escape(0))


class PtyCase(unittest.TestCase):
    """A real pseudo-terminal: the test types on ``master``, and the key
    source reads ``slave``."""

    def setUp(self):
        self.master, self.slave = pty.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, self.slave)
        self.before = termios.tcgetattr(self.slave)
        self.keys = escape_keys.PosixKeys(self.slave)
        self.addCleanup(self.keys.stop)
        held = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, signal.default_int_handler)
        self.addCleanup(signal.signal, signal.SIGINT, held)

    def type(self, data: bytes, after: float = 0.0) -> None:
        if after <= 0:
            os.write(self.master, data)
            return
        timer = threading.Timer(after, os.write, (self.master, data))
        timer.daemon = True
        timer.start()
        self.addCleanup(timer.join)

    def pending(self) -> bool:
        return bool(select.select([self.slave], [], [], 0.05)[0])

    def assert_mode_back(self):
        self.assertEqual(self.before, termios.tcgetattr(self.slave))


class ThePosixKeysTests(PtyCase):
    def test_a_lone_escape_cuts(self):
        self.keys.start()
        self.type(b"\x1b")
        self.assertTrue(self.keys.escape(1.0))

    def test_no_key_does_not_cut(self):
        self.keys.start()
        started = time.monotonic()
        self.assertFalse(self.keys.escape(0.1))
        self.assertGreaterEqual(time.monotonic() - started, 0.09)

    def test_another_key_or_a_key_sequence_does_not_cut(self):
        # A letter, Enter, Alt and a letter, the arrows, F1 (SS3), F5 (CSI
        # with a number), and Shift and an arrow.
        for data in (b"x", b"\r", b"\x1bx", b"\x1b[A", b"\x1b[B", b"\x1b[C",
                     b"\x1b[D", b"\x1bOP", b"\x1b[15~", b"\x1b[1;2A",
                     b"x\x1b[Ay\x1bOQ"):
            with self.subTest(data=data):
                self.keys.start()
                self.type(data)
                self.assertFalse(self.keys.escape(1.0))
                self.keys.stop()
                self.assertFalse(self.pending())

    def test_a_sequence_in_two_parts_does_not_cut(self):
        # The rest of the arrow comes 10 ms after its "\x1b", within the
        # 30 ms of one key sequence.
        self.keys.start()
        self.type(b"\x1b")
        self.type(b"[A", after=0.01)
        time.sleep(0.002)
        self.assertFalse(self.keys.escape(1.0))

    def test_an_escape_after_an_arrow_cuts(self):
        self.keys.start()
        self.type(b"\x1b[A\x1b")
        self.assertTrue(self.keys.escape(1.0))
        # Two Escapes in one read cut once.
        self.type(b"\x1b\x1b")
        self.assertTrue(self.keys.escape(1.0))

    def test_cbreak_mode_and_its_end(self):
        self.keys.start()
        mode = termios.tcgetattr(self.slave)
        self.assertFalse(mode[3] & termios.ICANON)
        self.assertFalse(mode[3] & termios.ECHO)
        # Ctrl-C still sends SIGINT.
        self.assertTrue(mode[3] & termios.ISIG)
        # A second start keeps the first saved mode.
        self.keys.start()
        self.keys.stop()
        self.assert_mode_back()
        # A second stop changes nothing.
        self.keys.stop()
        self.assert_mode_back()

    def test_a_ctrl_c_just_after_cbreak_leaves_the_mode_back(self):
        # A SIGINT can come after tty.setcbreak changed the mode and before
        # start() returns. The fake tty module sets the real cbreak mode,
        # then raises the KeyboardInterrupt of that SIGINT. stop() in the
        # finally of watch must still put back the mode.
        import tty  # noqa: PLC0415

        class CtrlCAfterCbreak:
            @staticmethod
            def setcbreak(fd, when):
                tty.setcbreak(fd, when)
                raise KeyboardInterrupt

        keys = escape_keys.PosixKeys(self.slave, tty_module=CtrlCAfterCbreak)
        with self.assertRaises(KeyboardInterrupt):
            escape_keys.watch(lambda: "no reply", keys)
        self.assert_mode_back()

    def test_stop_drops_the_keys_that_wait(self):
        self.keys.start()
        self.type(b"abc")
        time.sleep(0.05)
        self.keys.stop()
        self.assertFalse(self.pending())

    def test_terminal_keys(self):
        self.assertIsNone(escape_keys.terminal_keys(io.StringIO("yes\n")))

        class Broken:
            def isatty(self):
                raise ValueError("closed")

        self.assertIsNone(escape_keys.terminal_keys(Broken()))
        stream = os.fdopen(os.dup(self.slave), "r")
        self.addCleanup(stream.close)
        self.assertIsInstance(escape_keys.terminal_keys(stream),
                              escape_keys.PosixKeys)

    def test_a_pipe_gives_no_key_source(self):
        # A pipe has a real descriptor, but it is not a terminal. The test
        # above gives the other direction: a terminal gives PosixKeys.
        read_end, write_end = os.pipe()
        self.addCleanup(os.close, write_end)
        stream = os.fdopen(read_end, "r")
        self.addCleanup(stream.close)
        self.assertIsNone(escape_keys.terminal_keys(stream))


class TheWatchTests(PtyCase):
    """escape_keys.watch with the real PosixKeys: the terminal mode comes
    back after a reply, a cut, an error and a Ctrl-C."""

    def test_a_reply(self):
        self.assertEqual(42, escape_keys.watch(lambda: 42, self.keys))
        self.assert_mode_back()

    def test_a_cut(self):
        release = threading.Event()
        self.addCleanup(release.set)

        def work():
            self.type(b"\x1b")
            release.wait(10)
            return "late"

        with self.assertRaises(escape_keys.Escaped) as caught:
            escape_keys.watch(work, self.keys)
        # The worker still runs: the cut did not wait for it.
        self.assertTrue(caught.exception.worker.is_alive())
        self.assert_mode_back()
        release.set()
        caught.exception.worker.join(5)
        self.assertFalse(caught.exception.worker.is_alive())

    def test_an_error(self):
        def work():
            raise ValueError("an invented fault")

        with self.assertRaisesRegex(ValueError, "an invented fault"):
            escape_keys.watch(work, self.keys)
        self.assert_mode_back()

    def test_a_ctrl_c(self):
        release = threading.Event()
        self.addCleanup(release.set)

        def work():
            os.kill(os.getpid(), signal.SIGINT)
            release.wait(10)

        with self.assertRaises(KeyboardInterrupt):
            escape_keys.watch(work, self.keys)
        self.assert_mode_back()

    def test_other_keys_while_it_works_do_not_cut(self):
        def work():
            self.type(b"x\x1b[A\x1bOPq\r")
            time.sleep(0.3)
            return "answered"

        self.assertEqual("answered", escape_keys.watch(work, self.keys))
        self.assert_mode_back()
        self.assertFalse(self.pending())

    def test_a_typed_answer_runs_in_the_main_thread_with_the_mode_back(self):
        calls = escape_keys.MainCalls()
        seen = {}

        def question():
            seen["main"] = threading.current_thread() is threading.main_thread()
            seen["mode"] = termios.tcgetattr(self.slave)
            return "yes"

        def work():
            answer = calls.run(question)
            seen["after"] = termios.tcgetattr(self.slave)[3] & termios.ICANON
            return answer

        self.assertEqual("yes", escape_keys.watch(work, self.keys, calls=calls))
        self.assertTrue(seen["main"])
        self.assertEqual(self.before, seen["mode"])
        # The watcher started again after the answer: cbreak mode.
        self.assertFalse(seen["after"])
        self.assert_mode_back()
        # Outside a watched turn, run() calls the function at once.
        self.assertEqual("yes", calls.run(question))

    def test_a_typed_answer_after_the_cut_is_cancelled(self):
        calls = escape_keys.MainCalls()
        release = threading.Event()
        self.addCleanup(release.set)
        seen = {}

        def work():
            self.type(b"\x1b")
            release.wait(10)
            try:
                calls.run(lambda: seen.setdefault("ran", True))
            except escape_keys.CallCancelled:
                seen["cancelled"] = True

        with self.assertRaises(escape_keys.Escaped) as caught:
            escape_keys.watch(work, self.keys, calls=calls)
        release.set()
        caught.exception.worker.join(5)
        self.assertEqual({"cancelled": True}, seen)

    def test_a_key_source_that_cannot_start(self):
        class NoTerminal:
            stops = 0

            def start(self):
                raise termios.error("not a terminal")

            def stop(self):
                NoTerminal.stops += 1

            def escape(self, timeout):
                raise AssertionError("no key is read")

        self.assertEqual("done", escape_keys.watch(lambda: "done", NoTerminal()))

    def test_a_key_source_that_cannot_start_is_never_read(self):
        # The work takes longer than one wait for a key. The watcher reads
        # no key from a key source that did not start, and the work ends
        # with its reply.
        class NoTerminal:
            reads = 0

            def start(self):
                raise termios.error("not a terminal")

            def stop(self):
                pass

            def escape(self, timeout):
                NoTerminal.reads += 1
                return False

        def work():
            threading.Event().wait(0.3)
            return "done"

        self.assertEqual("done", escape_keys.watch(work, NoTerminal()))
        self.assertEqual(0, NoTerminal.reads)


if __name__ == "__main__":
    unittest.main()
