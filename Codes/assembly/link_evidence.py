"""Read the survey's own do-files for lines that map one column to another.

A local code and a GLD identifier can hold the same codes under two
names. Nothing in the data says so: two columns whose values overlap may
still mean two different things, so an overlap alone never creates a
link. A harmonization do-file that already says ``gen <gld name> =
<local name>`` does say so. This module finds such lines and returns them
as documented evidence, with the file and the line, for the key rule and
for the link proposal.

The read is read-only and stays inside the survey folder. It reads the
``.do`` files of every ``Programs`` folder of the survey: the raw folder's
own and the harmonized folder's. A file whose real location is outside
the survey folder is skipped, and so is a file larger than
``MAX_FILE_BYTES``. The module writes nothing and runs nothing.

Only the command, the two column names and the place are kept. The
statement is rebuilt from the two names, so no data value in a do-file
line, such as the number in an ``if`` condition, can leave this module.

Five forms are read, each as one whole, unconditional statement:

    gen [type] <new> = <old>            generate, g, clonevar, replace
    gen [type] <new> = real(<old>)      also string() and int()
    rename <old> <new>                  ren, rena, renam
    destring <old>, gen(<new>)          also generate()
    tostring <old>, gen(<new>)          also generate()
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

MAX_FILES = 400
MAX_FILE_BYTES = 5_000_000

_NAME = r"[A-Za-z_][A-Za-z0-9_]{0,31}"
_PREFIX = r"(?:(?:quietly|qui|capture|cap|noisily|noi)\s*:?\s+)*"
_TYPE = r"(?:(?:byte|int|long|float|double|str\d+|strL)\s+)?"
_GENERATE = re.compile(
    rf"^{_PREFIX}(?P<verb>g|ge|gen|gene|gener|genera|generat|generate|"
    rf"clonevar|replace)\s+{_TYPE}(?P<new>{_NAME})\s*=\s*"
    rf"(?:(?:real|string|int)\(\s*(?P<wrapped>{_NAME})\s*\)|"
    rf"(?P<old>{_NAME}))\s*$")
_RENAME = re.compile(
    rf"^{_PREFIX}(?:ren|rena|renam|rename)\s+(?P<old>{_NAME})\s+"
    rf"(?P<new>{_NAME})\s*$")
_CONVERT = re.compile(
    rf"^{_PREFIX}(?P<verb>destring|tostring)\s+(?P<old>{_NAME})\s*,.*?"
    rf"\bgen(?:erate)?\(\s*(?P<new>{_NAME})\s*\)")


def survey_root_of(stata_dir: Path | str | None) -> Path | None:
    """The survey folder that holds a Data/Stata folder, or None.

    ``<survey>/<raw folder>/Data/Stata`` gives ``<survey>`` when the raw
    folder carries the GLD name, and the raw folder itself otherwise.
    """
    if not stata_dir:
        return None
    stata = Path(stata_dir)
    if stata.name != "Stata" or stata.parent.name != "Data":
        return None
    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    from survey_paths import survey_folder_of  # noqa: PLC0415

    return survey_folder_of(stata.parent.parent)


def _inside(path: Path, root: Path) -> bool:
    try:
        return path.resolve().is_relative_to(root)
    except OSError:
        return False


def do_files(survey_root: Path | str) -> list[Path]:
    """The .do files of every Programs folder inside the survey folder."""
    root = Path(survey_root).resolve()
    if not root.is_dir():
        return []
    folders = [root / "Programs"]
    folders += sorted(child / "Programs" for child in root.iterdir()
                      if child.is_dir())
    found: list[Path] = []
    for folder in folders:
        if not folder.is_dir() or not _inside(folder, root):
            continue
        for path in sorted(folder.rglob("*.do")):
            if len(found) >= MAX_FILES:
                return found
            if not path.is_file() or not _inside(path, root):
                continue
            try:
                if path.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            found.append(path)
    return found


def _statements(text: str) -> list[tuple[int, str]]:
    """(the first line number, the statement) for each Stata statement.

    Block comments, line comments and star comments go first. A line
    that ends with ``///`` continues on the next one.
    """
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"),
                  text, flags=re.S)
    out: list[tuple[int, str]] = []
    pending: list[str] = []
    start = 0
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw
        if not pending and line.lstrip().startswith("*"):
            continue
        cut = line.find("//")
        continues = False
        if cut >= 0:
            continues = line[cut:].startswith("///")
            line = line[:cut]
        if not pending:
            start = number
        pending.append(line.strip())
        if continues:
            continue
        statement = " ".join(part for part in pending if part).strip()
        pending = []
        if statement:
            out.append((start, statement))
    return out


def _read(statement: str) -> tuple[str, str, str] | None:
    """(the verb, the old name, the new name) of a mapping, or None."""
    match = _GENERATE.match(statement)
    if match:
        old = match.group("wrapped") or match.group("old")
        verb = match.group("verb")
        verb = "gen" if verb.startswith("g") else verb
        return verb, old, match.group("new")
    match = _RENAME.match(statement)
    if match:
        return "rename", match.group("old"), match.group("new")
    match = _CONVERT.match(statement)
    if match:
        return match.group("verb"), match.group("old"), match.group("new")
    return None


def _rebuilt(verb: str, old: str, new: str) -> str:
    """The statement, rebuilt from the two names alone."""
    if verb == "rename":
        return f"rename {old} {new}"
    if verb in ("destring", "tostring"):
        return f"{verb} {old}, gen({new})"
    return f"{verb} {new} = {old}"


def mappings(survey_root: Path | str | None) -> list[dict[str, Any]]:
    """Every documented mapping of one column to another in the survey.

    Each entry holds ``source`` (the old name), ``target`` (the new name),
    ``statement`` (rebuilt from the two names), ``file`` (the path inside
    the survey folder) and ``line``. Names only, never a value.
    """
    if not survey_root:
        return []
    root = Path(survey_root).resolve()
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, int]] = set()
    for path in do_files(root):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        where = path.resolve().relative_to(root).as_posix()
        for number, statement in _statements(text):
            read = _read(statement)
            if read is None:
                continue
            verb, old, new = read
            if old == new or old[0].isdigit():
                continue
            key = (old, new, where, number)
            if key in seen:
                continue
            seen.add(key)
            found.append({"source": old, "target": new,
                          "statement": _rebuilt(verb, old, new),
                          "file": where, "line": number})
    return found


def evidence_text(mapping: dict[str, Any]) -> str:
    """One mapping, as a person reads it."""
    return (f"{mapping['statement']} in {mapping['file']}, line "
            f"{mapping['line']}")


def partners(found: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Each column name mapped to the names a do-file pairs it with.

    Both directions: ``gen new = old`` says old and new hold the same
    codes, so each one is documented as the partner of the other. The
    entry carries the evidence text the key rule shows.
    """
    out: dict[str, list[dict[str, Any]]] = {}
    for mapping in found:
        text = evidence_text(mapping)
        for one, other in ((mapping["source"], mapping["target"]),
                           (mapping["target"], mapping["source"])):
            entries = out.setdefault(one, [])
            if not any(e["partner"] == other for e in entries):
                entries.append({"partner": other, "evidence": text,
                                "statement": mapping["statement"],
                                "file": mapping["file"],
                                "line": mapping["line"]})
    return out
