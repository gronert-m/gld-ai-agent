"""Identical files go to the Archive of their own Data folder.

The owner, 2026-11-15: "It should automatically one in archive either in
data original or data stata if they are exactly the same. Then flag to the
person and add a readme in the archive reasons why those files were
archived".

data-check lists the group ``duplicate_files``: files of equal size with
the same sha256 of all bytes. This module reads that group from the report
of data-check and does the move. It also asks about each group of
``possible_variant_groups``, the possible alternates, because those files
have other bytes and a person must choose.

Identical files:

* The move works inside one Data folder. Of the identical files of one
  folder, one stays (``keep_rule``). The file with a partner in the other
  Data folder stays. A partner has the same name key. Then the shorter
  name stays. Then the first name in the alphabet stays.
* Just before each move, the code computes the sha256 of both files again.
  It moves only when both values agree with the value of data-check, so a
  file that changed after data-check stays.
* One rename (``file_retry.rename``) puts the file into the Archive of its
  own folder, with the next free numbered name at a clash. The move copies
  no byte and deletes nothing. A move that fails changes nothing, and one
  flag gives the reason.
* The move comes first, then the entry in ``readme.txt`` of the Archive,
  then the entry in the data log. A README that fails gives a flag, and
  the move stays.
* With no person at the keyboard, or with ``--force``, nothing moves and
  one flag shows for each group.
* The same bytes under two names, one in each Data folder, move nothing.
  One flag names the two files.

This is the one move of a data file with no typed yes. The limits above
keep it safe: identical bytes that the code proves two times, one folder,
one rename, no delete, a keyboard, a README, a log entry and a flag.

The caller gives the screen (a ``blocks.Blocks``), the report of
data-check and, for the alternates, the list of answers that back reads.
Each function returns an ``Outcome`` with the flags, the verdict items and
whether data-check must run again. Each file name in the examples of this
module is invented.
"""
from __future__ import annotations

import hashlib
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import blocks  # noqa: E402
import runlog  # noqa: E402
from survey_paths import free_archive_name  # noqa: E402

ARCHIVE_NAME = "Archive"
README_NAME = "readme.txt"
# The question of the alternates has the words of the archive question of
# today, so a person reads one form for each move with a typed yes.
MOVE_PROMPT = "Type yes to move it (Enter skips):"
ARCHIVE_FACT = "It is free. It is recorded, and back can undo it."

# The three rules of the keep rule, in their order.
RULE_PARTNER = "partner"
RULE_SHORTER = "shorter"
RULE_ALPHABET = "alphabet"

# The kind of an answer of the alternates question in the list of answers.
ALTERNATE = "alternate"

# Read the files in blocks of 1 MiB, so a large dataset never sits in
# memory as one bytes object.
_CHUNK = 1024 * 1024


# ---------------------------------------------------------------------------
# the results
# ---------------------------------------------------------------------------


@dataclass
class FolderPlan:
    """The identical files of one group in one Data folder.

    ``kept`` stays, and each file of ``moving`` goes to the Archive of
    ``folder``. ``rule`` names the rule that chose ``kept``, and
    ``partner_folder`` is the other Data folder as a person reads it, such
    as Data/Original, when the rule is the partner rule."""

    folder: Path
    kept: Path
    moving: list[Path]
    rule: str
    partner_folder: str
    sha256: str
    size: int


@dataclass
class CrossPair:
    """The same bytes under two names, one in each Data folder."""

    first: Path
    second: Path


@dataclass
class Plan:
    """What the identical files of one report ask for."""

    folders: list[FolderPlan] = field(default_factory=list)
    cross: list[CrossPair] = field(default_factory=list)

    @property
    def count(self) -> int:
        """The number of files that go to an Archive."""
        return sum(len(plan.moving) for plan in self.folders)


@dataclass
class Moved:
    """One file that moved, with the facts of its README entry."""

    source: Path
    target: Path
    kept: Path
    rule: str
    sha256: str = ""
    size: int = 0
    readme: Path | None = None
    readme_problem: str = ""


@dataclass
class Outcome:
    """What one call did.

    ``flags`` are the texts of the flag lines on the screen. ``items`` are
    (area, text) pairs for the verdict. ``changed`` is True when a file
    moved, so the caller runs data-check again."""

    moved: list[Moved] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    items: list[tuple[str, str]] = field(default_factory=list)
    changed: bool = False


@dataclass
class Answer:
    """One answer to the alternates question, for back.

    It has the fields of the answers of the vertical screen (kind, name,
    effect, undo, kept), so one list holds both. ``group`` names the group
    of possible alternates."""

    kind: str
    name: str = ""
    effect: str = ""
    undo: Callable[[], str] | None = None
    kept: str = ""
    group: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# small pieces
# ---------------------------------------------------------------------------


def _file_retry() -> Any:
    """Codes/harmonization/file_retry.py: a rename that tries again while
    Windows or OneDrive holds the file."""
    folder = str(CODES / "harmonization")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import file_retry  # noqa: PLC0415

    return file_retry


def _stem_key(name: str) -> str:
    """The name key of data-check, so this module and data-check join the
    same names."""
    folder = str(CODES / "datacheck")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    from ensure_stata_inputs import stem_key  # noqa: PLC0415

    return stem_key(name)


def sha256_of(path: Path | str) -> str:
    """The sha256 of all bytes of one file."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def has_keyboard() -> bool:
    """Whether a person can type an answer."""
    try:
        import gateway_sign_in  # noqa: PLC0415

        return bool(gateway_sign_in.has_keyboard())
    except Exception:  # noqa: BLE001 - the same test, done here
        try:
            return bool(sys.stdin is not None and sys.stdin.isatty())
        except (AttributeError, OSError, ValueError):
            return False


def shown_folder(folder: Path) -> str:
    """A Data folder as a person reads it: Data/Stata."""
    return f"Data/{Path(folder).name}"


def archive_of(folder: Path) -> Path:
    """The Archive folder directly inside ``folder``, in any capitals.

    An existing folder named archive in any capitals answers, the exact
    name first, so a case-sensitive disk never gets a second one beside a
    lowercase one. Otherwise the answer is ``folder`` / Archive. It is the
    lookup of the archive question of the vertical screen."""
    try:
        matches = sorted(child for child in Path(folder).iterdir()
                         if child.is_dir()
                         and child.name.casefold() == ARCHIVE_NAME.casefold())
    except OSError:
        matches = []
    for child in matches:
        if child.name == ARCHIVE_NAME:
            return child
    return matches[0] if matches else Path(folder) / ARCHIVE_NAME


def _shown_archive(archive: Path) -> str:
    return f"Data/{archive.parent.name}/{archive.name}"


def _and(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _rel(report: dict | None, path: Path) -> str:
    """The path below the survey folder of data-check, such as
    Data/Stata/hh.dta. The log shows no path of the laptop."""
    raw = (report or {}).get("raw_folder")
    if raw:
        try:
            return Path(path).resolve().relative_to(
                Path(str(raw)).resolve()).as_posix()
        except (ValueError, OSError):
            pass
    return f"{shown_folder(Path(path).parent)}/{Path(path).name}"


def _data_log(metadata_dir: Path | None, survey: Path | None) -> Any:
    if metadata_dir is None:
        return None
    try:
        return runlog.RunLog(metadata_dir, "data",
                             Path(survey).name if survey else "")
    except Exception:  # noqa: BLE001 - a log never stops a run
        return None


def _record(log: Any, kind: str, **details: Any) -> None:
    if log is None:
        return
    try:
        log.record(kind, **details)
    except Exception:  # noqa: BLE001 - a log never stops a run
        pass


def _refusal(error: BaseException, name: str) -> tuple[str, str]:
    """The reason of a move that failed: (the screen words, the short
    words of the verdict)."""
    if isinstance(error, PermissionError):
        system = "Windows" if os.name == "nt" else "The system"
        return (f"{system} says another program is using {name} (for "
                "example OneDrive or an open program)",
                "another program is using it")
    words = getattr(error, "strerror", None) or str(error) or \
        type(error).__name__
    return (f"the system refused the move ({words})",
            "the system refused the move")


# ---------------------------------------------------------------------------
# the keep rule
# ---------------------------------------------------------------------------


def _partners(report: dict | None) -> dict[str, set[str]]:
    """The name keys of the files of each Data folder of the report:
    {"Original": {...}, "Stata": {...}}."""
    keys: dict[str, set[str]] = {}
    for name in (report or {}).get("names") or []:
        for entry in name.get("files") or []:
            folder = str(entry.get("folder") or "")
            keys.setdefault(folder, set()).add(_stem_key(str(entry.get("name"))))
    return keys


def _other_folder(report: dict | None, folder: str) -> tuple[str, str]:
    """The other Data folder: (its label in the report, its name as a
    person reads it)."""
    other = "Original" if folder == "Stata" else "Stata"
    path = (report or {}).get(f"{other.lower()}_dir")
    return other, shown_folder(Path(str(path))) if path else f"Data/{other}"


def keep_rule(names: Iterable[str], partnered: Iterable[str] = ()
              ) -> tuple[str, str, list[str]]:
    """Which file of one folder stays: (the kept name, the rule, every
    name from the most likely to stay to the least likely).

    1. The file with a partner in the other Data folder stays.
    2. With no such file, or with two or more, the shorter name stays.
       With two or more partners, only those files take part, so the rule
       never lets a file with no partner win over a file with one.
    3. A tie goes to the first name in the alphabet.

    A copy mostly has the longer name ("_copy", "(1)"), and rule 1 keeps a
    source with its .dta."""
    names = list(dict.fromkeys(names))
    partnered = {name for name in partnered if name in names}

    def rank(name: str) -> tuple:
        return (name not in partnered, len(name), name.casefold(), name)

    ordered = sorted(names, key=rank)
    kept = ordered[0]
    if len(partnered) == 1:
        return kept, RULE_PARTNER, ordered
    pool = [name for name in names if name in partnered] if partnered \
        else names
    shortest = min(len(name) for name in pool)
    if sum(1 for name in pool if len(name) == shortest) == 1:
        return kept, RULE_SHORTER, ordered
    return kept, RULE_ALPHABET, ordered


def reason_line(kept: str, rule: str, partner_folder: str = "") -> str:
    """The line that says why the kept file stays."""
    if rule == RULE_PARTNER:
        return (f"{kept} stays, because {partner_folder} holds a file with "
                "the same name.")
    if rule == RULE_SHORTER:
        return f"{kept} stays, because its name is shorter."
    return f"{kept} stays, because its name comes first in the alphabet."


def plan_identical(report: dict | None) -> Plan:
    """The moves that the group duplicate_files of data-check asks for.

    No file moves here. The caller can count the files for the label of
    its block before ``archive_identical`` moves them."""
    plan = Plan()
    keys = _partners(report)
    for group in (report or {}).get("duplicate_files") or []:
        by_folder: dict[str, list[dict]] = {}
        for entry in group.get("files") or []:
            by_folder.setdefault(str(entry.get("folder") or ""), []).append(entry)
        kept_of: dict[str, Path] = {}
        for folder in sorted(by_folder):
            entries = by_folder[folder]
            paths = {str(entry.get("name")): Path(str(entry.get("path")))
                     for entry in entries}
            other, other_shown = _other_folder(report, folder)
            partnered = [name for name in paths
                         if _stem_key(name) in keys.get(other, set())]
            kept, rule, _ = keep_rule(paths, partnered)
            kept_of[folder] = paths[kept]
            moving = [paths[name] for name in sorted(paths) if name != kept]
            if moving:
                plan.folders.append(FolderPlan(
                    folder=paths[kept].parent, kept=paths[kept],
                    moving=moving, rule=rule, partner_folder=other_shown,
                    sha256=str(group.get("sha256") or ""),
                    size=int(group.get("size_bytes") or 0)))
        if len(kept_of) == 2:
            first, second = (kept_of[folder] for folder in sorted(kept_of))
            if first.name != second.name:
                # One name in both folders is the normal pair. Two names
                # hold the same bytes, and a person must choose.
                plan.cross.append(CrossPair(first, second))
    return plan


# ---------------------------------------------------------------------------
# the move
# ---------------------------------------------------------------------------


def _rename_into_archive(source: Path) -> tuple[Path, bool]:
    """Move ``source`` into the Archive of its own folder with one rename.

    Returns (the new path, True when the Archive folder is new). The file
    takes the next free numbered name at a clash. It raises OSError when
    the move fails, and then nothing has changed: an Archive folder that
    this call made goes again when it is still empty."""
    archive = archive_of(source.parent)
    free = free_archive_name(archive, source.name)
    if free is None:
        raise FileExistsError(
            0, f"{_shown_archive(archive)} has no free numbered name for "
               f"{source.name}")
    target = archive / free
    made = not archive.is_dir()
    archive.mkdir(parents=True, exist_ok=True)
    try:
        _file_retry().rename(source, target)
    except OSError:
        if made:
            try:
                archive.rmdir()
            except OSError:
                pass
        raise
    if os.path.lexists(source) or not target.is_file():
        raise OSError(0, f"{source.name} was not in its new place after "
                         "the rename")
    return target, made


def _readme_path(archive: Path) -> Path:
    """The readme.txt of the Archive, in any capitals, the exact name
    first."""
    try:
        matches = sorted(child for child in archive.iterdir()
                         if child.name.casefold() == README_NAME
                         and child.is_file())
    except OSError:
        matches = []
    for child in matches:
        if child.name == README_NAME:
            return child
    return matches[0] if matches else archive / README_NAME


def readme_head(folder: str) -> str:
    """The head of a new readme.txt. ``folder`` is the Data folder as a
    person reads it."""
    return ("Why these files are in this folder\n"
            "\n"
            f"harmonization-prep moved each file below from {folder} into "
            "this folder.\n"
            "It changed no file, and it deleted no file.\n"
            f"To put a file back, move it from this folder to {folder}.\n")


def readme_entry(moved: Moved, *, partner_folder: str, command: str,
                 stamp: str) -> str:
    """One dated entry of the README, with no line end at the end."""
    folder = shown_folder(moved.kept.parent)
    lines = [f"[{stamp}]"]
    if moved.target.name == moved.source.name:
        lines.append(f"The file {moved.source.name} is in this folder.")
    else:
        lines.append(f"The file {moved.source.name} is in this folder with "
                     f"the name {moved.target.name}.")
        lines.append("This folder already held a file with the name "
                     f"{moved.source.name}.")
    lines += [
        f"The file {moved.kept.name} stays in {folder}.",
        "The two files hold the same bytes, so the survey needs only one of "
        "them.",
        reason_line(moved.kept.name, moved.rule, partner_folder),
        f"The sha256 of each file is {moved.sha256}.",
        f"The size of each file is {moved.size:,} bytes.",
        f"The command was: {command}",
        "The person typed no yes for this move. The rule of the tool moved "
        "the file.",
    ]
    return "\n".join(lines)


def write_readme(moved: Moved, *, partner_folder: str, command: str
                 ) -> tuple[Path, str]:
    """Add the entry of ``moved`` at the end of readme.txt in the Archive.

    A new file gets the head first. An old file keeps each byte: the code
    only appends. Returns (the README, "") or (the README, the reason it
    was not written). It never raises."""
    archive = moved.target.parent
    readme = _readme_path(archive)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    entry = readme_entry(moved, partner_folder=partner_folder,
                         command=command, stamp=stamp)
    try:
        if os.path.islink(readme):
            return readme, f"{readme.name} is a link"
        if os.path.lexists(readme):
            if not readme.is_file():
                return readme, f"{readme.name} is not a file"
            with readme.open("rb") as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                ends = True
                if size:
                    handle.seek(-1, os.SEEK_END)
                    ends = handle.read(1) == b"\n"
            text = ("" if ends else "\n") + "\n" + entry + "\n"
        else:
            text = readme_head(shown_folder(moved.kept.parent)) + "\n" \
                + entry + "\n"
        _file_retry().append(readme, text)
    except OSError as error:
        words = getattr(error, "strerror", None) or str(error) or \
            type(error).__name__
        return readme, words
    return readme, ""


def _command(survey: Path | None, command: str | None) -> str:
    if command:
        return command
    name = Path(survey).name if survey else ""
    return f'harmonization-prep "{name}"'


def _changed(plan: FolderPlan, source: Path) -> str:
    """"" when both files still hold the bytes of data-check. Otherwise
    the name of the file that changed, or that is gone."""
    for path in (plan.kept, source):
        if os.path.islink(path) or not path.is_file():
            return path.name
    for path in (plan.kept, source):
        try:
            if path.stat().st_size != plan.size:
                return path.name
        except OSError:
            return path.name
    for path in (plan.kept, source):
        try:
            if sha256_of(path) != plan.sha256:
                return path.name
        except OSError:
            return path.name
    return ""


def _move_one(view: Any, report: dict | None, plan: FolderPlan,
              source: Path, outcome: Outcome, log: Any, command: str) -> None:
    """Move one identical file, with each check, the README, the log entry
    and the flag."""
    folder = shown_folder(plan.folder)
    kept = plan.kept.name
    archive = archive_of(source.parent)
    shown = _shown_archive(archive)
    changed = _changed(plan, source)
    if changed:
        text = (f"{source.name} and {kept} held the same bytes at "
                f"data-check. {changed} changed after it, so no file moved.")
        view.flag(text)
        view.line(f"Both files stay in {folder}. Run harmonization-prep "
                  "again to check them again.")
        outcome.flags.append(text)
        outcome.items.append(("data", f"{kept} and {source.name} in {folder} "
                              f"held the same bytes. {changed} changed after "
                              "data-check, so no file moved."))
        _record(log, "not_moved", outcome="failed",
                why=f"{changed} changed after data-check",
                **{"from": _rel(report, source), "to": shown})
        return
    try:
        target, made = _rename_into_archive(source)
    except OSError as error:
        said, short = _refusal(error, source.name)
        text = (f"{source.name} holds the same bytes as {kept}. It was not "
                f"moved: {said}.")
        view.flag(text)
        if isinstance(error, PermissionError):
            view.line(f"Both files stay in {folder}. Close the program or "
                      "wait for OneDrive, then run harmonization-prep again.")
        else:
            view.line(f"Both files stay in {folder}. Fix the cause, then run "
                      "harmonization-prep again.")
        outcome.flags.append(text)
        outcome.items.append(("data", f"{kept} and {source.name} in {folder} "
                              f"hold the same bytes. {source.name} was not "
                              f"moved: {short}."))
        _record(log, "not_moved", outcome="failed", why=short,
                **{"from": _rel(report, source), "to": shown})
        return
    outcome.changed = True
    moved = Moved(source=source, target=target, kept=plan.kept,
                  rule=plan.rule, sha256=plan.sha256, size=plan.size)
    outcome.moved.append(moved)
    if made:
        _record(log, "folder_created", path=_rel(report, target.parent))
    _record(log, "moved", why=f"the same bytes as {kept}",
            kept=_rel(report, plan.kept), rule=plan.rule,
            sha256=plan.sha256, size_bytes=plan.size,
            **{"from": _rel(report, source), "to": _rel(report, target)})
    existed = os.path.lexists(_readme_path(target.parent))
    readme, problem = write_readme(moved, partner_folder=plan.partner_folder,
                                   command=command)
    moved.readme = readme
    moved.readme_problem = problem
    if not problem:
        _record(log, "readme_written", path=_rel(report, readme),
                mode="add" if existed else "create")
    else:
        _record(log, "readme_not_written", outcome="failed",
                path=_rel(report, readme), why=problem)
    where = shown if target.name == source.name \
        else f"{shown} with the name {target.name}"
    text = (f"{source.name} holds the same bytes as {kept}. It is now in "
            f"{where}.")
    view.flag(text)
    outcome.flags.append(text)
    view.line(reason_line(kept, plan.rule, plan.partner_folder))
    item = (f"{source.name} is in {shown}, because {kept} holds the same "
            "bytes.")
    if problem:
        said = (f"The {readme.name} in {shown} was not written: {problem}. "
                "The data log records the move.")
        view.flag(said)
        outcome.flags.append(said)
        item += f" The {readme.name} there was not written."
    else:
        view.line(f"The {readme.name} in {shown} gives the reason.")
        item += f" The {readme.name} there gives the reason."
    view.line(f"To put the file back, move it from {shown} to {folder}. The "
              "flag --force keeps both files.")
    outcome.items.append(("data", item))


def archive_identical(view: Any, report: dict | None, *,
                      survey: Path | None = None,
                      metadata_dir: Path | None = None,
                      keyboard: bool | None = None, force: bool = False,
                      command: str | None = None) -> Outcome:
    """Move each identical file of the report into the Archive of its own
    Data folder, with no question.

    ``view`` is the screen. ``report`` is the report of data-check.
    ``survey`` is the survey folder: its name goes into the command line of
    the README, and the data log in ``metadata_dir`` gets one entry for
    each move. ``keyboard`` is None to ask the terminal. With no keyboard
    or with ``force``, nothing moves and one flag shows for each group.
    ``command`` replaces the command line of the README; it must name the
    survey folder only and no path of the laptop."""
    outcome = Outcome()
    plan = plan_identical(report)
    if keyboard is None:
        keyboard = has_keyboard()
    log = _data_log(metadata_dir, survey)
    line = _command(survey, command)
    for folder_plan in plan.folders:
        folder = shown_folder(folder_plan.folder)
        kept = folder_plan.kept.name
        moving = [path.name for path in folder_plan.moving]
        verb = "holds" if len(moving) == 1 else "hold"
        archive = _shown_archive(archive_of(folder_plan.folder))
        files = "both files" if len(moving) == 1 else "each file"
        if force or not keyboard:
            why = ("You gave --force" if force
                   else "No person is at the keyboard")
            text = (f"{_and(moving)} {verb} the same bytes as {kept}. {why}, "
                    "so no file moved.")
            view.flag(text)
            outcome.flags.append(text)
            if force:
                view.line(f"{files.capitalize()} stay in {folder}.")
            else:
                view.line(f"{files.capitalize()} stay in {folder}. Run "
                          "harmonization-prep at the keyboard to move "
                          f"{_and(moving)} to {archive}.")
            short = ("the run had --force" if force
                     else "no person was at the keyboard")
            outcome.items.append(("data", f"{_and(sorted([kept] + moving))} "
                                  f"in {folder} hold the same bytes. No file "
                                  f"moved: {short}."))
            continue
        for source in folder_plan.moving:
            _move_one(view, report, folder_plan, source, outcome, log, line)
    for pair in plan.cross:
        text = (f"{pair.first.name} in {shown_folder(pair.first.parent)} and "
                f"{pair.second.name} in {shown_folder(pair.second.parent)} "
                "hold the same bytes under two names. Both files stay.")
        view.flag(text)
        outcome.flags.append(text)
        outcome.items.append(("data", text))
    return outcome


# ---------------------------------------------------------------------------
# the question for a group of possible alternates
# ---------------------------------------------------------------------------


def _group_key(group: dict) -> tuple[str, ...]:
    return tuple(sorted(str(entry.get("path")) for entry in
                        group.get("files") or []))


def _mine(answer: Any, key: tuple[str, ...] | None = None) -> bool:
    return (getattr(answer, "kind", "") == ALTERNATE
            and (key is None or getattr(answer, "group", ()) == key))


def _ask_order(report: dict | None, group: dict) -> list[Path]:
    """The files of one group in the order of the questions: the file
    that the keep rule keeps comes last."""
    paths = {str(entry.get("name")): Path(str(entry.get("path")))
             for entry in group.get("files") or []}
    folder = str(((group.get("files") or [{}])[0]).get("folder") or "Stata")
    other, _ = _other_folder(report, folder)
    keys = _partners(report).get(other, set())
    partnered = [name for name in paths if _stem_key(name) in keys]
    _, _, ordered = keep_rule(paths, partnered)
    return [paths[name] for name in reversed(ordered)]


def _state(order: list[Path], key: tuple[str, ...], answers: list
           ) -> tuple[Path | None, list[Path]]:
    """(the next file to ask about or None, the files that stay).

    A file that is gone and that no answer moved is out of the group."""
    said = {answer.name: answer.effect for answer in answers
            if _mine(answer, key)}
    members = [path for path in order
               if path.is_file() or said.get(path.name) == "yes"]
    staying = [path for path in members if said.get(path.name) != "yes"]
    if len(staying) <= 1:
        return None, staying
    for path in members:
        if path.name not in said:
            return path, staying
    return None, staying


def _undo_move(target: Path, name: str, report: dict | None, log: Any
               ) -> str:
    """Put a file of the Archive back under its own name."""
    back = target.parent.parent / name
    folder = shown_folder(back.parent)
    if os.path.lexists(back):
        return f"{name} cannot go back: {folder} holds a file of that name"
    if not target.is_file():
        return f"{target.name} is not in the archive any more"
    try:
        _file_retry().rename(target, back)
    except OSError as error:
        said, _ = _refusal(error, target.name)
        return f"{name} cannot go back: {said}"
    _record(log, "moved", actor="person", why="undone with back",
            **{"from": _rel(report, target), "to": _rel(report, back)})
    return f"undone: {name} is back in {folder}"


def undo_last(view: Any, answers: list) -> bool:
    """Back for an answer of the alternates question: undo the last answer
    and forget it. False when the last answer is not one of them.

    The caller runs data-check again after a True, because a file can
    have come back."""
    if not answers or not _mine(answers[-1]):
        return False
    last = answers.pop()
    said = last.undo() if last.undo is not None else ""
    view.blank()
    view.undone(said or f"back to the question about {last.name}")
    return True


def _ask_one(view: Any, report: dict | None, path: Path,
             key: tuple[str, ...], answers: list, outcome: Outcome,
             log: Any) -> None:
    """Move <file> to Data/Stata/Archive? One question, one answer."""
    archive = _shown_archive(archive_of(path.parent))
    view.question(f"Move {path.name} to {archive}?", [ARCHIVE_FACT])
    answer = view.prompt(MOVE_PROMPT)
    # The end of input is never a yes.
    approved = answer is not None and blocks._is_yes(answer)
    _record(log, "consent", actor="person",
            outcome="done" if approved else "declined",
            answer="yes" if approved else "no",
            question=f"move {path.name} to {archive}")
    if not approved:
        answers.append(Answer(ALTERNATE, path.name, "no", group=key))
        return
    try:
        target, made = _rename_into_archive(path)
    except OSError as error:
        said, _ = _refusal(error, path.name)
        text = f"{path.name} was not moved: {said}."
        view.fail(text)
        outcome.flags.append(text)
        _record(log, "not_moved", outcome="failed", actor="person",
                why=said, **{"from": _rel(report, path), "to": archive})
        answers.append(Answer(ALTERNATE, path.name, "failed", group=key))
        return
    if made:
        _record(log, "folder_created", actor="person",
                path=_rel(report, target.parent))
    _record(log, "moved", actor="person",
            why="the person moved a possible alternate to the archive",
            **{"from": _rel(report, path), "to": _rel(report, target)})
    view.done(f"moved to {archive}/{target.name}")
    outcome.changed = True
    outcome.moved.append(Moved(source=path, target=target, kept=path,
                               rule=""))
    answers.append(Answer(
        ALTERNATE, path.name, "yes", group=key,
        undo=lambda: _undo_move(target, path.name, report, log)))


def _stay_text(staying: list[Path]) -> tuple[str, str]:
    names = sorted(path.name for path in staying)
    folder = shown_folder(staying[0].parent)
    both = "Both files stay." if len(names) == 2 else "Each file stays."
    return (f"{_and(names)} stay in {folder}. The assembly can read one "
            "dataset two times.",
            f"{_and(names)} in {folder} may hold one dataset in two forms. "
            f"{both}")


def ask_alternates(view: Any, report: dict | None, answers: list, *,
                   survey: Path | None = None,
                   metadata_dir: Path | None = None,
                   keyboard: bool | None = None,
                   force: bool = False) -> Outcome:
    """Ask about each group of possible alternates of the report.

    The question comes first for the file that the keep rule does not
    keep. A yes moves the file with one rename into the Archive of its
    folder, and the data log records it. An Enter or a no gives the next
    file of the group the question. After the last no, each file stays and
    one flag shows. With no keyboard or with ``force``, no question comes,
    each file stays, and one flag shows for each group.

    ``answers`` is the list of the answers of the run. This function adds
    one ``Answer`` for each question. A question that has an answer in the
    list does not come again, so the caller can call the function again
    after back. Back at a question undoes the last answer of the list when
    it is an answer of this question (``undo_last``). Otherwise ``Back``
    goes up to the caller."""
    outcome = Outcome()
    groups = [group for group in (report or {}).get("possible_variant_groups")
              or [] if len(group.get("files") or []) >= 2]
    if not groups:
        return outcome
    if keyboard is None:
        keyboard = has_keyboard()
    log = _data_log(metadata_dir, survey)
    plans = [(group, _group_key(group), _ask_order(report, group))
             for group in groups]

    def header(group: dict, order: list[Path]) -> None:
        names = sorted(path.name for path in order)
        view.line(f"{_and(names)} may hold one dataset in two forms.")
        view.line("Their bytes differ, so no file moved.")
        for evidence in group.get("evidence") or []:
            view.dim(" ".join(str(evidence).split()))

    if force or not keyboard:
        for group, key, order in plans:
            _, staying = _state(order, key, answers)
            if len(staying) < 2:
                continue
            header(group, order)
            view.dim("You gave --force, so no question came." if force
                     else "No person is at the keyboard, so no question "
                          "came.")
            text, item = _stay_text(staying)
            view.flag(text)
            outcome.flags.append(text)
            outcome.items.append(("data", item))
        return outcome

    shown: set[tuple[str, ...]] = set()
    while True:
        step = None
        for group, key, order in plans:
            path, _ = _state(order, key, answers)
            if path is not None:
                step = (group, key, order, path)
                break
        if step is None:
            break
        group, key, order, path = step
        if key not in shown:
            shown.add(key)
            if not any(_mine(answer, key) for answer in answers):
                view.blank()
                header(group, order)
        try:
            _ask_one(view, report, path, key, answers, outcome, log)
        except blocks.Back:
            if not undo_last(view, answers):
                raise
            continue
        following, staying = _state(order, key, answers)
        if following is None and len(staying) >= 2:
            text, _ = _stay_text(staying)
            view.flag(text)
            outcome.flags.append(text)
    for group, key, order in plans:
        following, staying = _state(order, key, answers)
        if following is None and len(staying) >= 2:
            outcome.items.append(("data", _stay_text(staying)[1]))
    # A move that back undid in this call is not a move any more.
    outcome.moved = [moved for moved in outcome.moved
                     if moved.target.is_file()
                     and not os.path.lexists(moved.source)]
    return outcome
