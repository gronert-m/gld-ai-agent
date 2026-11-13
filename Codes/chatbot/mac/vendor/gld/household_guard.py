"""The guard of household-heads.csv: no tool that the model can call reads it.

Added (2026-10-03, household list). The harmonization run writes
household-heads.csv in the attempt folder of relationharm. The file holds
the hhid and the pid of each person that the head rule changed or flagged.
Owner, 2026-10-03: "the household id should he stored somewhere but not in
the output bec its too long but if i pull it up i should be able to see the
hhid." The file stays on this machine and never reaches the model.

So each tool that the model can call and that reads a file asks this module
first. The guard knows the list in two ways, by its name and by its header
line, and REFUSAL is the one plain line for both.

  * The name. A file named household-heads.csv is refused wherever it is.
    The name counts in any case of the letters, with a trailing dot or space
    (Windows opens "x.csv." as x.csv), and through a link: refused() also
    reads the name of the file that a path resolves to.
  * The header line. CHANGED (2026-10-03, guard round 2): a file whose first
    line is the header of the list (HEADER, after an optional UTF-8 BOM,
    with any line end) is refused too, whatever its name or extension. A
    copy, a move or a rename can give the list another name (q1.txt,
    data.csv, report.xml), and the name check alone missed it in three
    places: the data check inventory, write_readme and
    apply_proposed_action. refused() reads at most FIRST_BYTES bytes of the
    file, one time. A file that does not read for the check is refused when
    its name ends in .csv or .txt, and allowed otherwise.

A person can still make a copy that the guard does not know: a copy with an
edited header line, or a copy in another format (an .xlsx or a .dta). The
person opens the file himself, in Excel or Stata.

The module makes no model call and no network call.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat

NAME = "household-heads.csv"
REFUSAL = ("household-heads.csv holds household ids. It stays on this "
           "machine and no tool reads it.")
# The columns of the list, as checker_layer.HOUSEHOLD_LIST_HEADER names them.
# proposal_review writes them as the first line, joined with commas. A test
# keeps the two the same, because this module does not import the
# harmonization code.
HEADER = ("hhid", "pid", "before", "after", "reason")
_HEADER_LINE = ",".join(HEADER).encode("ascii")
_BOM = b"\xef\xbb\xbf"
# The one read of the check: an optional BOM, the header line and a line end.
FIRST_BYTES = len(_BOM) + len(_HEADER_LINE) + 2
# A file that does not read for the check is refused with one of these
# extensions: the list is a .csv, and a .txt is the usual other name of it.
UNREADABLE_REFUSED = (".csv", ".txt")


class Refused(PermissionError):
    """A tool was asked for household-heads.csv. The message is REFUSAL."""

    def __init__(self) -> None:
        super().__init__(REFUSAL)


def _last_part(path) -> str:
    text = os.fspath(path) if isinstance(path, os.PathLike) else str(path)
    return re.split(r"[\\/]", text.rstrip("\\/"))[-1]


def named(path) -> bool:
    """True when the last part of ``path`` is household-heads.csv.

    The compare ignores the case of the letters and a trailing dot or space.
    A part with a colon counts when one piece of it has the name, so a
    Windows drive form ("C:household-heads.csv") and a stream form
    ("household-heads.csv::$DATA") count too. The function reads no file."""
    if path is None:
        return False
    return any(piece.rstrip(" .").casefold() == NAME
               for piece in _last_part(path).split(":"))


def starts_with_header(data: bytes) -> bool:
    """True when ``data`` starts with the header line of the household list.

    An optional UTF-8 BOM comes first. The line ends with "\\n", "\\r\\n",
    "\\r" or the end of ``data``. ``data`` is the whole file or at least its
    first FIRST_BYTES bytes."""
    if data.startswith(_BOM):
        data = data[len(_BOM):]
    if not data.startswith(_HEADER_LINE):
        return False
    after = data[len(_HEADER_LINE):len(_HEADER_LINE) + 1]
    return after in (b"", b"\n", b"\r")


def _text_extension(*paths) -> bool:
    """True when the name of one of ``paths`` ends in .csv or .txt, in any
    case and with a trailing dot or space."""
    return any(_last_part(path).rstrip(" .").casefold().endswith(
        UNREADABLE_REFUSED) for path in paths if path is not None)


def headed(path, *names) -> bool:
    """True when the file at ``path`` starts with the header line of the
    household list, whatever its name.

    ``path`` is absolute. The function reads at most FIRST_BYTES bytes, one
    time. A relative path, a path that does not exist and a path that is not
    a regular file (a folder, a pipe) give False, and nothing is read. A
    file that does not open or read gives True when the name of ``path`` or
    of one of ``names`` ends in .csv or .txt, and False otherwise."""
    if path is None:
        return False
    try:
        candidate = Path(path)
        if not candidate.is_absolute():
            return False
        info = os.stat(candidate)
    except (FileNotFoundError, NotADirectoryError, ValueError, TypeError):
        return False
    except OSError:
        return _text_extension(path, *names)
    if not stat.S_ISREG(info.st_mode):
        return False
    try:
        with open(candidate, "rb") as handle:
            data = handle.read(FIRST_BYTES)
    except OSError:
        return _text_extension(path, *names)
    return starts_with_header(data)


def refused(*paths) -> bool:
    """True when one of ``paths`` is the household list, by its name or by
    its header line.

    The name counts for each path, and for the file that an absolute path
    resolves to. The header line counts for the file that an absolute path
    resolves to (headed). A relative path counts by its name only, because
    it would resolve against the working folder of the process. A caller
    that resolves a relative path against its own root passes that resolved
    path too. A path that does not resolve counts by its name."""
    real_paths = []
    for path in paths:
        if path is None:
            continue
        if named(path):
            return True
        try:
            candidate = Path(path)
            if not candidate.is_absolute():
                continue
            real = candidate.resolve()
        except (OSError, RuntimeError, ValueError, TypeError):
            continue
        if named(real):
            return True
        real_paths.append((real, path))
    seen = set()
    for real, path in real_paths:
        if real in seen:
            continue
        seen.add(real)
        if headed(real, path):
            return True
    return False


def check(*paths) -> None:
    """Raise Refused when refused(*paths) is True."""
    if refused(*paths):
        raise Refused()
