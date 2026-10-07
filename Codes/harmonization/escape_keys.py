"""Escape stops one message of the [s] conversation: the key watcher.

Added (2026-10-02, Escape stops one message). Owner, 2026-10-02: "can we
not use control C to stop one message can we use escape?". While the agent
works on a message, the work runs in a worker thread, and the main thread
watches the keys and the worker (watch). Escape stops the message at once.
Ctrl-C stops the run: it is a KeyboardInterrupt in the main thread, and it
goes up. On Windows, Ctrl-C copies text, and Ctrl-Break stops the run.

The key sources:

* WindowsKeys reads msvcrt.kbhit and msvcrt.getwch. Escape is "\\x1b". A key
  that starts with "\\x00" or "\\xe0" (an arrow key or a function key) has
  two characters, and the watcher drops both.
* PosixKeys puts the terminal in cbreak mode (tty.setcbreak) and reads the
  bytes with select and a short timeout. A lone "\\x1b" with no next byte
  within SEQUENCE_SECONDS is Escape. The watcher drops a "\\x1b[" or a
  "\\x1bO" sequence (an arrow key or a function key). stop() puts back the
  terminal mode: after a reply, a cut, an error and a Ctrl-C.
* terminal_keys gives no key source when stdin is not a terminal. Then the
  work runs in the main thread, and Ctrl-C still stops the run.

The watcher drops every other key that the person types while the agent
works, as ui._drop_pending_input drops the keys typed before a question.
No key shows on the screen, and no key is saved.

A tool of the agent that needs a typed answer (write_readme asks for a
typed yes) runs in the main thread (MainCalls). The watcher stops for it
and starts again after it, so the answer goes to the question.

CHANGED (2026-10-06, Escape stops one variable). Owner, 2026-10-06: "Yes,
create a key to stop one variable". The fill of an agent uses the same
watcher with ``on_escape``. Escape then asks the stop question of the run
in the main thread and does not end the watch: the key source stops for
the question and starts again after it, and the work goes on. With no
``on_escape``, Escape raises Escaped as before, so Escape in the [s]
conversation still stops one message.
"""
from __future__ import annotations

import os
import queue
import sys
import threading
import time
from typing import Any, Callable

ESCAPE = "\x1b"
# The seconds of one wait for a key, and the seconds that the bytes of one
# key sequence (an arrow key) can take after its "\x1b".
POLL_SECONDS = 0.05
SEQUENCE_SECONDS = 0.03
# The first character of a Windows key with two characters.
_PREFIXES = ("\x00", "\xe0")
_ESC = 0x1B
_CSI = 0x5B  # "["
_SS3 = 0x4F  # "O"


class Escaped(Exception):
    """The person pressed Escape while the work ran. ``worker`` is the
    thread of the work. It can still run, for example while it waits for
    the gateway."""

    def __init__(self, worker: threading.Thread) -> None:
        super().__init__("Escape")
        self.worker = worker


class WindowsKeys:
    """The keys of a Windows console, through msvcrt (or a fake of it)."""

    def __init__(self, msvcrt: Any, *,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._msvcrt = msvcrt
        self._clock = clock
        self._sleep = sleep

    def start(self) -> None:
        """A console needs no mode change."""

    def stop(self) -> None:
        """Drop the keys that wait."""
        try:
            while self._msvcrt.kbhit():
                self._msvcrt.getwch()
        except Exception:  # noqa: BLE001 - dropping is best effort
            pass

    def escape(self, timeout: float) -> bool:
        """True when the person pressed Escape within ``timeout`` seconds.
        Another key is dropped."""
        end = self._clock() + max(float(timeout), 0.0)
        while True:
            while self._msvcrt.kbhit():
                key = self._msvcrt.getwch()
                if key in _PREFIXES:
                    # The second character of an arrow key or a function key.
                    if self._msvcrt.kbhit():
                        self._msvcrt.getwch()
                    continue
                if key == ESCAPE:
                    return True
            left = end - self._clock()
            if left <= 0:
                return False
            self._sleep(min(left, 0.01))


class PosixKeys:
    """The keys of a Mac or Linux terminal on the descriptor ``fd``.

    start() saves the terminal mode and sets cbreak mode: each key comes
    at once and does not show. Ctrl-C still sends SIGINT. stop() puts back
    the saved mode and drops the keys that wait."""

    def __init__(self, fd: int, *, termios_module: Any = None,
                 tty_module: Any = None,
                 select_function: Callable[..., Any] | None = None,
                 read: Callable[[int, int], bytes] = os.read) -> None:
        if termios_module is None:
            import termios as termios_module  # noqa: PLC0415 - Unix only
        if tty_module is None:
            import tty as tty_module  # noqa: PLC0415 - Unix only
        if select_function is None:
            import select  # noqa: PLC0415

            select_function = select.select
        self._fd = fd
        self._termios = termios_module
        self._tty = tty_module
        self._select = select_function
        self._read = read
        self._saved: Any = None

    def start(self) -> None:
        if self._saved is not None:
            return
        # The saved mode comes before the change of mode. A Ctrl-C just
        # after tty.setcbreak then leaves a saved mode, and stop() puts it
        # back (verifier round 2, 2026-10-02).
        self._saved = self._termios.tcgetattr(self._fd)
        self._tty.setcbreak(self._fd, self._termios.TCSANOW)

    def stop(self) -> None:
        if self._saved is None:
            return
        saved, self._saved = self._saved, None
        self._termios.tcsetattr(self._fd, self._termios.TCSAFLUSH, saved)

    def escape(self, timeout: float) -> bool:
        """True when the person pressed Escape within ``timeout`` seconds.
        Another key and a key sequence are dropped."""
        if not self._ready(timeout):
            return False
        return self._scan(self._read_some())

    def _ready(self, timeout: float) -> bool:
        readable, _, _ = self._select([self._fd], [], [], max(float(timeout), 0.0))
        return bool(readable)

    def _read_some(self) -> bytes:
        try:
            return bytes(self._read(self._fd, 1024))
        except (BlockingIOError, InterruptedError):
            return b""

    def _more(self) -> bytes:
        """The next bytes of a key sequence, or b"" after SEQUENCE_SECONDS."""
        return self._read_some() if self._ready(SEQUENCE_SECONDS) else b""

    def _scan(self, data: bytes) -> bool:
        index = 0
        while index < len(data):
            if data[index] != _ESC:
                index += 1
                continue
            if index + 1 >= len(data):
                more = self._more()
                if not more:
                    return True
                data += more
            follow = data[index + 1]
            if follow == _CSI:
                index, data = self._skip_csi(data, index + 2)
            elif follow == _SS3:
                index, data = self._skip_one(data, index + 2)
            elif follow == _ESC:
                index += 1
            else:
                # Alt and a key: "\x1b" and the key. It is not Escape.
                index += 2
        return False

    def _skip_csi(self, data: bytes, index: int) -> tuple[int, bytes]:
        """The index after a "\x1b[" sequence: its final byte is 0x40 to
        0x7E."""
        while True:
            while index < len(data):
                if 0x40 <= data[index] <= 0x7E:
                    return index + 1, data
                index += 1
            more = self._more()
            if not more:
                return index, data
            data += more

    def _skip_one(self, data: bytes, index: int) -> tuple[int, bytes]:
        """The index after a "\x1bO" sequence: one more byte."""
        if index >= len(data):
            data += self._more()
        return min(index + 1, len(data)), data


def terminal_keys(stream: Any = None) -> WindowsKeys | PosixKeys | None:
    """The key source of the terminal, or None when ``stream`` (stdin by
    default) is not a terminal."""
    stream = sys.stdin if stream is None else stream
    try:
        if stream is None or not stream.isatty():
            return None
        fd = stream.fileno()
    except (AttributeError, OSError, ValueError):
        return None
    if os.name == "nt":
        try:
            import msvcrt  # noqa: PLC0415 - Windows only
        except ImportError:
            return None
        return WindowsKeys(msvcrt)
    try:
        return PosixKeys(fd)
    except ImportError:
        return None


class MainCalls:
    """The functions that the worker asks the main thread to run.

    run() from the worker puts a function in the queue and waits for its
    result. The watcher (watch) runs it in the main thread. In the main
    thread, run() calls the function at once. In another thread after the
    end of the turn, run() raises CallCancelled, so a late worker never
    asks the person."""

    def __init__(self) -> None:
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self.open = False

    def run(self, function: Callable[[], Any], *,
            cancelled: Callable[[], bool] = lambda: False) -> Any:
        """The result of ``function``. Raises CallCancelled when the turn
        ended or ``cancelled()`` is true before the main thread ran it."""
        if threading.current_thread() is threading.main_thread():
            return function()
        if not self.open:
            raise CallCancelled()
        box: dict[str, Any] = {"done": threading.Event(), "taken": False,
                               "dropped": False, "lock": threading.Lock()}
        self._queue.put((function, box))
        while not box["done"].wait(POLL_SECONDS):
            with box["lock"]:
                if not box["taken"] and (cancelled() or not self.open):
                    box["dropped"] = True
                    raise CallCancelled()
        if "error" in box:
            raise box["error"]
        return box.get("result")

    def serve(self, keys: Any = None) -> bool:
        """Run one waiting function in the main thread, with the key source
        ``keys`` stopped (None: no key source runs). False when no function
        waits."""
        while True:
            try:
                function, box = self._queue.get_nowait()
            except queue.Empty:
                return False
            with box["lock"]:
                if not box["dropped"]:
                    box["taken"] = True
                    break
        if keys is not None:
            _stop(keys)
        try:
            box["result"] = function()
        except Exception as error:  # noqa: BLE001 - the worker gets it
            box["error"] = error
        except BaseException:
            # A Ctrl-C at the question stops the run. The worker gets a
            # plain error, and the KeyboardInterrupt goes up here.
            box["error"] = CallCancelled()
            box["done"].set()
            raise
        # The key source starts again before the worker goes on.
        if keys is not None:
            _start(keys)
        box["done"].set()
        return True


class CallCancelled(RuntimeError):
    """The main thread did not run the function: the turn ended first."""

    def __init__(self) -> None:
        super().__init__("the message was stopped before the question")


def _start(keys: Any) -> bool:
    """Start the key source. False when it cannot start (then no key is
    watched, and Ctrl-C still works)."""
    try:
        keys.start()
    except Exception:  # noqa: BLE001 - a key source that cannot start
        return False
    return True


def _stop(keys: Any) -> None:
    try:
        keys.stop()
    except Exception:  # noqa: BLE001 - the mode was not changed
        pass


def watch(work: Callable[[], Any], keys: Any, *,
          calls: MainCalls | None = None,
          poll: float = POLL_SECONDS,
          on_escape: Callable[[], None] | None = None,
          name: str = "card-conversation-turn") -> Any:
    """Run ``work`` in a worker thread while the main thread watches
    ``keys``, and return its result or raise its error.

    Raises Escaped when the person presses Escape first. The worker can
    still run then. A KeyboardInterrupt (Ctrl-C) in the main thread goes
    up. ``calls`` holds the functions that the work asks the main thread to
    run (MainCalls). The key source stops in every case.

    CHANGED (2026-10-06, Escape stops one variable): with ``on_escape``,
    Escape does not raise. The key source stops, ``on_escape()`` runs in
    the main thread (it can ask the person), the key source starts again,
    and the watch goes on until the work ends. An error of ``on_escape``
    (a Ctrl-C at its question) goes up. ``name`` is the name of the
    worker thread."""
    box: dict[str, Any] = {}
    done = threading.Event()

    def run() -> None:
        try:
            box["result"] = work()
        except BaseException as error:  # noqa: BLE001 - the main thread raises it
            box["error"] = error
        finally:
            done.set()

    worker = threading.Thread(target=run, name=name, daemon=True)
    watching = False
    try:
        watching = _start(keys)
        if calls is not None:
            calls.open = True
        worker.start()
        while not done.is_set():
            if calls is not None and calls.serve(keys if watching else None):
                continue
            if watching:
                if keys.escape(poll):
                    if on_escape is None:
                        raise Escaped(worker)
                    # The question reads the typed line in the normal
                    # terminal mode. An error here goes up, and the
                    # finally below stops the key source.
                    _stop(keys)
                    on_escape()
                    watching = _start(keys)
            else:
                done.wait(poll)
    finally:
        if calls is not None:
            calls.open = False
        _stop(keys)
    if "error" in box:
        raise box["error"]
    return box.get("result")
