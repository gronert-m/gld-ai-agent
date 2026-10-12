"""Try a file replace, link, rename or removal again when Windows refuses it.

On Windows, os.replace, os.link, os.rename and os.unlink raise
PermissionError while another program holds the file. OneDrive and
antivirus programs do this for a short time after a file changes, and the
survey folders are synced by OneDrive. The helpers here try the operation
again after short waits (5 seconds in total). Then they raise
FileHeldError. Its message names the file and the action, and never holds
a data value.
"""
from __future__ import annotations

import os
from pathlib import Path
import time
from typing import Any, Callable

# The waits between the tries, in seconds (5 seconds in total).
WAITS = (0.1, 0.2, 0.4, 0.8, 1.5, 2.0)
sleep = time.sleep


class FileHeldError(PermissionError):
    """The system still refused a file operation after the last try."""


def _retry(operation: Callable[[], Any], action: str, path: Any) -> None:
    for wait in (*WAITS, None):
        try:
            operation()
            return
        except PermissionError as error:
            if wait is None:
                system = "Windows" if os.name == "nt" else "The system"
                raise FileHeldError(
                    f"{system} would not let the run {action} {Path(path).name}. "
                    "OneDrive or an antivirus may be holding it. "
                    "Run the same command again."
                ) from error
            sleep(wait)


def replace(source: Any, target: Any) -> None:
    _retry(lambda: os.replace(source, target), "replace", target)


def link(source: Any, target: Any) -> None:
    _retry(lambda: os.link(source, target), "create", target)


def rename(source: Any, target: Any) -> None:
    _retry(lambda: os.rename(source, target), "create", target)


def append(path: Any, text: str) -> None:
    """Append ``text`` to a file. The open tries again after the short
    waits, as the replace does.

    Added (2026-10-03, hotfix): the request log of a session. The owner's
    correction of 2026-10-03: "Retry the request-log append with the same
    file retry as _atomic_json (OneDrive locks)." Only the open tries
    again, so a line is never written twice."""
    opened: list[Any] = []
    _retry(lambda: opened.append(
        open(path, "a", encoding="utf-8", newline="\n")), "append to", path)
    with opened[0] as handle:
        handle.write(text)


def remove(path: Any) -> None:
    """Remove a temporary file. A file that the system keeps stays in
    place, because a failed cleanup must never fail the run."""
    try:
        _retry(lambda: os.unlink(path), "remove", path)
    except OSError:
        pass
