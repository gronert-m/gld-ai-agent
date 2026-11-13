"""The guard of the files that hold row values: no model tool returns their content.

Added (2026-11-12, saved approved values). The harmonization run saves the
approved values of each variable in Work/harmonization/approved-values, one
file for each variable (Codes/harmonization/approved_values.py). A file
there holds one value for each row of the survey. It is a text file outside
a Data folder, so the data rule of inspect_file did not gate it, and the
tool gave its content to the model. The owner's rule is that no respondent
value goes to a model.

So each tool that a model can call and that reads, searches, copies, moves
or attaches a file asks this module first. holds_row_values() is the one
rule. A tool may still say that the file exists and give its size. It gives
no content, and REASON is the one plain line that says why.

The guard knows a values file in two ways, as household_guard knows the
household list:

  * The folder. A path below a folder named approved-values is a values
    file, at any depth, in any case of the letters, with a trailing dot or
    space, in a lookalike spelling (NFKC), and through a link:
    holds_row_values() also reads the path that a link resolves to. A
    temporary file of the folder counts too. The folder itself does not
    count, so a tool can list the names in it.
  * The first line. A file that starts with the record line of a values
    file is a values file, whatever its name and its folder. A copy or a
    move can put the file in another place with another name. The check
    reads at most FIRST_BYTES bytes of the file, one time.

A later file that holds row values gets its rule here, and every tool that
asks this module then guards it too.

The module makes no model call and no network call.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat
import unicodedata

# The name of the folder, as approved_values.FOLDER has it. A test keeps the
# two the same, because this module does not import the harmonization code.
FOLDER = "approved-values"
REASON = ("This file holds the approved values of a variable, one value for "
          "each row of the survey. The values stay on this computer, and no "
          "tool returns the content of the file.")
# The start of the record line that approved_values.save writes: the keys in
# sorted order, the attempt path, and two SHA-256 values.
_RECORD = re.compile(
    rb'\{"attempt":"(?:[^"\\]|\\.)*","body_sha256":"[0-9a-f]{64}",'
    rb'"code":"[0-9a-f]{64}"')
_BOM = b"\xef\xbb\xbf"
# The one read of the check. The attempt path is short, and a path of a
# Windows computer has at most 260 characters.
FIRST_BYTES = 4096


class Refused(PermissionError):
    """A tool was asked for the content of a values file. The message is
    REASON."""

    def __init__(self) -> None:
        super().__init__(REASON)


def _parts(path) -> list[str]:
    text = os.fspath(path) if isinstance(path, os.PathLike) else str(path)
    return [part for part in re.split(r"[\\/]", text) if part not in ("", ".")]


def _plain(part: str) -> str:
    return unicodedata.normalize("NFKC", part).casefold().rstrip(" .")


def in_folder(path) -> bool:
    """True when ``path`` names a place below a folder approved-values.

    The folder itself gives False. A part with a colon counts when one piece
    of it has the name, so a Windows drive form and a stream form count too.
    The function reads no file."""
    if path is None:
        return False
    return any(_plain(piece) == FOLDER
               for part in _parts(path)[:-1] for piece in part.split(":"))


def starts_with_record(data: bytes) -> bool:
    """True when ``data`` starts with the record line of a values file.

    An optional UTF-8 BOM comes first. ``data`` is the whole file or at
    least its first FIRST_BYTES bytes."""
    if data.startswith(_BOM):
        data = data[len(_BOM):]
    return _RECORD.match(data) is not None


def headed(path) -> bool:
    """True when the file at ``path`` starts with the record line of a
    values file, whatever its name.

    ``path`` is absolute. The function reads at most FIRST_BYTES bytes, one
    time. A relative path, a path that does not exist, a path that is not a
    regular file and a file that does not read give False."""
    if path is None:
        return False
    try:
        candidate = Path(path)
        if not candidate.is_absolute():
            return False
        if not stat.S_ISREG(os.stat(candidate).st_mode):
            return False
        with open(candidate, "rb") as handle:
            return starts_with_record(handle.read(FIRST_BYTES))
    except (OSError, ValueError, TypeError):
        return False


def holds_row_values(*paths) -> bool:
    """True when one of ``paths`` is a file that holds row values.

    This is the one rule for every tool. The folder counts for each path,
    and for the path that an absolute path resolves to. The first line
    counts for the file that an absolute path resolves to. A relative path
    counts by its folder only, because it would resolve against the working
    folder of the process. A caller that resolves a relative path against
    its own root passes that resolved path too."""
    real_paths = []
    for path in paths:
        if path is None:
            continue
        if in_folder(path):
            return True
        try:
            candidate = Path(path)
            if not candidate.is_absolute():
                continue
            real = candidate.resolve()
        except (OSError, RuntimeError, ValueError, TypeError):
            continue
        if in_folder(real):
            return True
        if real not in real_paths:
            real_paths.append(real)
    return any(headed(real) for real in real_paths)


def check(*paths) -> None:
    """Raise Refused when holds_row_values(*paths) is True."""
    if holds_row_values(*paths):
        raise Refused()


def exists_line(path) -> str:
    """What a tool may say about a values file: its name, its size and
    REASON. ``path`` is absolute. A file that gives no size gets REASON
    alone."""
    try:
        size = os.stat(path).st_size
    except (OSError, ValueError, TypeError):
        return REASON
    return f"{_parts(path)[-1]} exists ({size:,} bytes). {REASON}"
