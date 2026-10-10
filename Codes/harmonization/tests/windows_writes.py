"""Run Python with the text writes of Windows, on any system. For tests.

Added (2026-10-09, kb-lf-writes). Python on Windows turns each "\\n" of a
text write into "\\r\\n" (os.linesep), unless the write names newline="\\n"
or newline="". This module does the same on the Mac and on Linux, so a test
can find a writer without the LF setting.

    python windows_writes.py MODE SCRIPT ARGS...
    python windows_writes.py MODE -m MODULE ARGS...

MODE "windows": a text write with no newline argument gives "\\r\\n", as on
Windows. MODE "legacy": newline="\\n" and newline="" are dropped as well, so
every text write gives "\\r\\n". That is the writer without the LF setting.
"""
from __future__ import annotations

import builtins
import io
import os
import runpy
import sys

REAL_OPEN = io.open
MODES = ("windows", "legacy")


def _text_write(mode: str) -> bool:
    return "b" not in mode and any(letter in mode for letter in "wax+")


def make_open(legacy: bool = False, real=REAL_OPEN):
    """An open() with the newline rule of Windows."""

    def windows_open(file, mode="r", buffering=-1, encoding=None, errors=None,
                     newline=None, closefd=True, opener=None):
        if _text_write(mode):
            if legacy and newline in ("", "\n"):
                newline = None
            if newline is None:
                newline = "\r\n"
        return real(file, mode, buffering, encoding, errors, newline, closefd, opener)

    return windows_open


def install(legacy: bool = False) -> None:
    """Put the Windows open() in place of builtins.open and io.open.

    pathlib (Path.open, Path.write_text) and os.fdopen call io.open, so they
    follow it too.
    """
    builtins.open = io.open = make_open(legacy)


def main(argv: list[str]) -> None:
    if len(argv) < 2 or argv[0] not in MODES:
        raise SystemExit(__doc__)
    mode, rest = argv[0], argv[1:]
    install(legacy=mode == "legacy")
    if rest[0] == "-m":
        sys.argv = [rest[1], *rest[2:]]
        sys.path[0] = os.getcwd()
        runpy.run_module(rest[1], run_name="__main__", alter_sys=True)
    else:
        sys.argv = list(rest)
        sys.path[0] = os.path.dirname(os.path.abspath(rest[0]))
        runpy.run_path(rest[0], run_name="__main__")


if __name__ == "__main__":
    main(sys.argv[1:])
