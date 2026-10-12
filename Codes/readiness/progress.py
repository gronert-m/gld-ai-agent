"""The progress of the prep steps: tasks, clock, tokens, live lines.

The prep screens (prep_screen.py), the questionnaire encoder and the
benchmark fetch share this module, so every screen counts the same
tasks and prints the same run line.

This module moved from Codes/harmonization to Codes/readiness on the
harmonization-2 branch (2026-09-25). That branch removed the
harmonization pipeline: the pilot, the source search, the variable
cards, the review and the Stata checks of the cards. The parts of this
module that only the pipeline used were removed with it.

The task model (the owner's ruling of 2026-09-25: the run percentage
counts the finished tasks over all tasks) keeps the tasks of the steps
that remain:

* 1 data preparation. It is done when the dataset classification
  classified the datasets and Stata saved the assembled dataset: the
  assembly plan says "assembled", and the assembled dataset exists. A
  plan that Stata did not save leaves the task open.
* The questionnaire calls: one task per model call of the encoder,
  that is one call per 4 pages of each questionnaire. A questionnaire
  whose page count cannot be read counts as 1 task. A questionnaire
  that the person skips in this run leaves the total.
* 1 benchmark fetch. It is done when the saved benchmark rates exist.

``Tasks`` reads the disk when it is built and when ``refresh`` runs.
It keeps no other state. The skipped questionnaires are an explicit
argument, and the default is GLD_SKIPPED_QUESTIONNAIRES.

The token numbers come from the request log, which holds value-free
records with the input and output tokens of each model request. The
questionnaire encoder writes no request-log record, and its receipts
carry no usage, so its tokens are not in the run total. A missing
number is never invented: the helpers return None, and the screens
leave the number out.

The quiet form is for a step that another command starts. These
environment variables set it:

* GLD_PILOT=1: the step runs quiet (``quiet``). It prints no consent
  block and no developer echo, only its live lines and one result
  line. The removed pilot set it. The prep screens keep the quiet form
  for a caller that sets it.
* GLD_RUN_STARTED: the start of the run, ISO UTC (``run_started_utc``).
* GLD_SKIPPED_QUESTIONNAIRES: a JSON list of the questionnaire file
  names that the run skips.
* GLD_STOP_FILE: a file outside the survey folder for the stop reason
  of this step (``record_stop``). The caller reads it after the step
  ends and removes the file.
* GLD_THEME (styled or plain) and GLD_GLYPHS (unicode, cp437 or
  plain): the theme decision. GLD_PLAIN=1 comes with the plain form.

No model call and no network call happens here. The module writes two
files. ``record_stop`` writes the stop reason to the file that the caller
names, outside the survey folder. ``doc_folder_files`` and
``doc_folder_digests`` write the saved document hashes,
Work/harmonization/doc-hashes.json (HASHES_NAME), when that folder exists
and ``save`` is True.

CHANGED (2026-10-08, doc hash once): the second write is new. Owner,
2026-10-08: "it should do this once per survey". Before, the walk of
doc_folder_files read every file of the folder in full at each call, to
count a copy once. questionnaire_documents keeps that walk and writes no
file. CHANGED (round 1): the plan page and the resume scan pass ``save``
False, so they read the saved hashes and write no file.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import theme  # noqa: E402

ENV_PILOT = "GLD_PILOT"
ENV_RUN_STARTED = "GLD_RUN_STARTED"
ENV_SKIPPED = "GLD_SKIPPED_QUESTIONNAIRES"
ENV_STOP_FILE = "GLD_STOP_FILE"

# The width of the bar. Live line 1 and the lines that stay on the
# screen use the same width.
BAR_WIDTH = 22
# The budget of ``run_line`` for live line 1: the window width minus 1,
# minus the indent of 2.
WINDOW = "window"

# The file names of the data preparation (harmonization-prep).
CLASSIFICATION_NAME = "dataset-classification.json"
ASSEMBLY_PLAN_NAME = "assembly-plan.json"
ASSEMBLED_PATH = ("assembly", "assembled.dta")

# The encoder sends this many pages in one model call
# (question_index.PAGES_PER_CALL).
PAGES_PER_CALL = 4

# This process's own start, for a step that a person starts by hand.
_PROCESS_STARTED = datetime.now(timezone.utc).replace(microsecond=0)


def _on_path(folder: str) -> None:
    path = str(CODES / folder)
    if path not in sys.path:
        sys.path.insert(0, path)


# ---------------------------------------------------------------------------
# the environment of a step
# ---------------------------------------------------------------------------


def quiet() -> bool:
    """True inside the pilot (GLD_PILOT=1).

    A quiet child prints no consent block and no developer echo. It
    prints its live lines and one result line. A step that a person
    runs by hand keeps its full consent screen and asks its own yes.
    """
    return os.environ.get(ENV_PILOT, "").strip() == "1"


def _parse_utc(text: Any) -> datetime | None:
    raw = str(text or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def utc_text(moment: datetime) -> str:
    """One moment as the ISO UTC text of the request log."""
    return moment.astimezone(timezone.utc).replace(microsecond=0) \
        .isoformat(timespec="seconds")


def now_utc() -> str:
    """This moment, as the ISO UTC text of the request log."""
    return utc_text(datetime.now(timezone.utc))


def run_started_utc() -> str:
    """The start of the run, ISO UTC, to the second.

    The pilot sets GLD_RUN_STARTED in the environment of every child,
    so a child can compute the run numbers. A child that a person
    starts by hand uses its own start time.
    """
    held = _parse_utc(os.environ.get(ENV_RUN_STARTED))
    return utc_text(held or _PROCESS_STARTED)


def seconds_since(start_utc: str) -> float:
    """The seconds from ``start_utc`` to now, at least 0."""
    held = _parse_utc(start_utc)
    if held is None:
        return 0.0
    return max((datetime.now(timezone.utc) - held).total_seconds(), 0.0)


def skipped_questionnaires() -> tuple[str, ...]:
    """The questionnaire file names that the run skips, from the
    environment the pilot sets. Empty when the list is missing or
    cannot be read."""
    raw = os.environ.get(ENV_SKIPPED, "").strip()
    if not raw:
        return ()
    try:
        held = json.loads(raw)
    except ValueError:
        return ()
    if not isinstance(held, list):
        return ()
    return tuple(str(name) for name in held if str(name))

# ---------------------------------------------------------------------------
# the words and the numbers
# ---------------------------------------------------------------------------


def count(n: int, noun: str, plural: str | None = None) -> str:
    """"1 model call", "2 model calls", with a thousands separator."""
    word = noun if n == 1 else (plural or noun + "s")
    return f"{n:,} {word}"


def run_clock(seconds: float) -> str:
    """The run clock: h:mm:ss, for example 0:24:10."""
    total = int(max(seconds, 0))
    return f"{total // 3600}:{total % 3600 // 60:02d}:{total % 60:02d}"


def task_clock(seconds: float) -> str:
    """The time of one task: m:ss, or h:mm:ss from one hour on."""
    total = int(max(seconds, 0))
    if total >= 3600:
        return run_clock(total)
    return f"{total // 60}:{total % 60:02d}"


def tokens_text(n: int | None) -> str | None:
    """"12,345 tokens", or None for a missing number."""
    if n is None:
        return None
    return count(int(n), "token")


def page_ranges(pages: Iterable[int]) -> str:
    """"1-8, 12" for the pages 1 to 8 and 12."""
    held = sorted({int(p) for p in pages})
    parts: list[str] = []
    start = prev = None
    for page in held:
        if start is None:
            start = prev = page
        elif page == prev + 1:
            prev = page
        else:
            parts.append(f"{start}-{prev}" if start != prev else f"{start}")
            start = prev = page
    if start is not None:
        parts.append(f"{start}-{prev}" if start != prev else f"{start}")
    return ", ".join(parts)

# ---------------------------------------------------------------------------
# the data preparation
# ---------------------------------------------------------------------------


def prep_folder(work: Path | str) -> Path:
    """Work/harmonization-prep, beside Work/harmonization (``work``)."""
    return Path(work).parent / "harmonization-prep"


def read_json(path: Path | str) -> dict[str, Any] | None:
    """One JSON object from the disk, or None when the file is
    missing, cannot be read or holds no object."""
    try:
        held = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return held if isinstance(held, dict) else None


def prep_done(work: Path | str) -> bool:
    """True when the sections can use the output of part 1: the
    dataset classification classified the datasets, the assembly plan
    says "assembled", and the assembled dataset exists.

    A classification that names no status comes from an older version
    and counts as classified. The fingerprints of the saved dataset are
    checked later, when a variable session reads it.
    """
    prep = prep_folder(work)
    classification = read_json(prep / CLASSIFICATION_NAME)
    if classification is None or classification.get("status") not in (
            None, "classified"):
        return False
    plan = read_json(prep / ASSEMBLY_PLAN_NAME)
    if plan is None or plan.get("status") != "assembled":
        return False
    return prep.joinpath(*ASSEMBLED_PATH).is_file()

# ---------------------------------------------------------------------------
# the stop reason of a step
# ---------------------------------------------------------------------------


def record_stop(lines: Iterable[Any]) -> bool:
    """Write the stop reason of this child for the pilot. True when
    the pilot asked for it (GLD_STOP_FILE) and the file was written.

    Each line is a sentence, or a (color, text) pair where the color
    is "dim" or "b". The pilot prints the lines as the first lines of
    its stop block, so a child inside the pilot does not print them
    itself. The sentences must be value-free: the words of the mock,
    an error code or a file name, never a data value. The file lives
    outside the survey folder, and the pilot removes it after it reads
    it. A problem here never stops the child.
    """
    target = os.environ.get(ENV_STOP_FILE, "").strip()
    if not target:
        return False
    held: list[Any] = []
    for line in lines:
        if isinstance(line, (tuple, list)) and len(line) == 2:
            held.append([str(line[0]), str(line[1])])
        elif line is not None:
            held.append(str(line))
    try:
        Path(target).write_text(json.dumps({"lines": held}),
                                encoding="utf-8")
    except OSError:
        return False
    return True

# ---------------------------------------------------------------------------
# the tasks
# ---------------------------------------------------------------------------


_PAGE_COUNTS: dict[tuple[str, int, int], int | None] = {}


def pdf_pages(path: Path | str) -> int | None:
    """The page count of one PDF, or None when pypdf cannot read it.
    The answer is cached for the same file size and time."""
    path = Path(path)
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path), stat.st_size, stat.st_mtime_ns)
    if key not in _PAGE_COUNTS:
        try:
            from pypdf import PdfReader  # noqa: PLC0415

            _PAGE_COUNTS[key] = len(PdfReader(str(path)).pages)
        except Exception:  # noqa: BLE001 - an unreadable PDF has no count
            _PAGE_COUNTS[key] = None
    return _PAGE_COUNTS[key]


def calls_for(pages: int | None) -> int:
    """The planned model calls of one questionnaire: one call per 4
    pages, and 1 when the page count is unknown."""
    if not pages:
        return 1
    return math.ceil(pages / PAGES_PER_CALL)


@dataclass
class Questionnaire:
    """One questionnaire of the run, as the disk shows it."""

    name: str
    path: Path
    pages: int | None
    calls: int
    calls_done: int
    encoded: bool
    partial: bool
    unread_pages: list[int] = field(default_factory=list)
    questions: int | None = None
    unsure: int | None = None
    index_path: Path | None = None
    skipped: bool = False


# A survey master folder, the same pattern survey_paths keeps. It is
# the pattern of the removed harmonize.py (_MASTER).
_MASTER = re.compile(r"[A-Za-z]{3}_\d{4}_[A-Za-z0-9-]+_V\d+_M(?:_V\d+_A_GLD)?")


def _roots(survey: Path) -> list[Path]:
    """The survey folder and its master or harmonized folders."""
    held = [survey]
    try:
        held += sorted(p for p in survey.iterdir()
                       if p.is_dir() and _MASTER.fullmatch(p.name))
    except OSError:
        pass
    return held


def _file_digest(path: Path) -> bytes | None:
    """The SHA-256 digest of the file bytes, or None when unreadable. It is
    the one place where the walk reads a whole file."""
    try:
        with open(path, "rb") as handle:
            digest = hashlib.sha256()
            for piece in iter(lambda: handle.read(1 << 20), b""):
                digest.update(piece)
        return digest.digest()
    except OSError:
        return None


_UNREADABLE = b"unreadable:"


def _unreadable(path: Path) -> bytes:
    return _UNREADABLE + str(path).encode("utf-8", "replace")


def _content_digest(path: Path) -> bytes:
    """A digest of the file bytes, or a marker when unreadable."""
    digest = _file_digest(path)
    return _unreadable(path) if digest is None else digest


# The saved document hashes in Work/harmonization (2026-10-08, doc hash
# once) and the version of their shape.
HASHES_NAME = "doc-hashes.json"
HASHES_VERSION = 1
_SHA256_HEX = re.compile(r"[0-9a-f]{64}")


def _hashes_path(survey: Path) -> Path | None:
    """Work/harmonization/doc-hashes.json of the survey, or None when the
    survey has no Work/harmonization folder or that folder is a link. No
    folder is made."""
    try:
        _on_path("questionnaire_index")
        import question_index  # noqa: PLC0415

        home = question_index.harmonization_folder(survey)
        if home.is_symlink() or not home.is_dir():
            return None
    except Exception:  # noqa: BLE001 - no Work folder means no saved hashes
        return None
    return home / HASHES_NAME


def _read_hashes(path: Path) -> dict[str, list[Any]]:
    """The rows of the saved file: {path below the survey: [size,
    modification time in ns, sha256 hex]}. A link, a file that does not
    parse and another version give {}. A row of a wrong shape, or a path
    that is absolute or holds "..", is left out."""
    try:
        if path.is_symlink() or not path.is_file():
            return {}
        held = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(held, dict) or held.get("version") != HASHES_VERSION \
            or not isinstance(held.get("files"), dict):
        return {}
    rows: dict[str, list[Any]] = {}
    for name, row in held["files"].items():
        parts = Path(name).parts if isinstance(name, str) else ()
        if (parts and not Path(name).is_absolute() and ".." not in parts
                and isinstance(row, list) and len(row) == 3
                and type(row[0]) is int and type(row[1]) is int
                and isinstance(row[2], str) and _SHA256_HEX.fullmatch(row[2])):
            rows[name] = list(row)
    return rows


class _SavedHashes:
    """The saved document hashes of one walk (HASHES_NAME).

    The file is {"version": 1, "files": {path: [size, mtime_ns, sha256]}}.
    The path is the path of the file below the survey, with "/".
    ``digest`` gives the saved digest of a file whose size and
    modification time (st_mtime_ns) did not change, and it reads no file.
    It hashes a new or changed file and keeps the new row. ``listed`` drops
    the rows of the files that left a walked folder. ``save`` writes the
    file when a row changed. With no Work/harmonization folder, or with a
    saved file that does not read, every file is hashed, as before. A read
    or write failure never stops the walk.

    Added (2026-10-08, doc hash once). Owner, 2026-10-08: "it should do
    this once per survey"."""

    def __init__(self, survey: Path | None) -> None:
        """``survey`` None keeps no saved hashes: each file is hashed."""
        self.survey = survey
        self.changed = False
        self.path, self.rows = None, {}
        if survey is None:
            return
        try:
            self.path = _hashes_path(survey)
            self.rows = _read_hashes(self.path) if self.path is not None else {}
        except Exception:  # noqa: BLE001 - the saved hashes never stop a walk
            self.path, self.rows = None, {}

    def digest(self, path: Path) -> bytes:
        """The digest of ``path`` for the copy rule of _pdfs_under."""
        if self.path is None:
            return _content_digest(path)
        try:
            name = path.relative_to(self.survey).as_posix()
            before = path.stat()
        except (OSError, ValueError):
            return _content_digest(path)
        key = [int(before.st_size), int(before.st_mtime_ns)]
        row = self.rows.get(name)
        if row is not None and row[:2] == key:
            return bytes.fromhex(row[2])
        digest = _file_digest(path)
        if digest is None:
            # An unreadable file is never saved, so the next walk tries it
            # again.
            return _unreadable(path)
        try:
            after = path.stat()
        except OSError:
            return digest
        # A file that changed during the read is not saved.
        if [int(after.st_size), int(after.st_mtime_ns)] == key:
            self.rows[name] = [*key, digest.hex()]
            self.changed = True
        return digest

    def listed(self, folder: Path, names: set[str]) -> None:
        """Drop the rows of ``folder`` whose file is not in ``names``, the
        names of every file in the folder (any extension)."""
        if self.path is None:
            return
        try:
            place = folder.relative_to(self.survey).as_posix()
        except ValueError:
            return
        for name in [item for item in self.rows
                     if item.rpartition("/")[0] == place
                     and item.rpartition("/")[2] not in names]:
            del self.rows[name]
            self.changed = True

    def save(self) -> None:
        """Write the file when a row changed. A failure is ignored."""
        if self.path is None or not self.changed:
            return
        part = self.path.with_name(
            f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.part")
        try:
            data = {"version": HASHES_VERSION,
                    "files": dict(sorted(self.rows.items()))}
            part.write_text(json.dumps(data, ensure_ascii=False, indent=1)
                            + "\n", encoding="utf-8")
            os.replace(part, self.path)
        except Exception:  # noqa: BLE001 - the saved hashes never stop a walk
            pass
        finally:
            try:
                if part.exists():
                    part.unlink()
            except OSError:
                pass


# The questionnaire files that a model can read: PDFs, which are attached,
# and the formats that survey_tools.read_document reads. The naming
# convention files questionnaires, data layouts, skip logic and codebooks
# in Doc/Questionnaires.
QUESTIONNAIRE_EXTENSIONS = frozenset({
    ".pdf", ".xls", ".xlsx", ".xlsm", ".docx", ".txt", ".csv"})


def _pdfs_under(survey: Path, *tail: str,
                extensions: frozenset[str] = frozenset({".pdf"}),
                saved: bool = False, save: bool = True) -> list[Path]:
    """The files under the tail folder of every root, copies once.

    The default takes PDFs only. ``extensions`` names other suffixes.

    The GLD convention copies the Doc folder into the derived folder,
    so the same document sits under two roots. A file whose name and
    bytes match an earlier find counts once, and the first root's copy
    wins. Two different files that share a name both stay, because a
    name proves nothing. The rule is the one of the removed
    harmonize.py (_files_under).

    CHANGED (2026-10-01, B4a item 4): the walk skips an Office owner
    file ("~$<name>.docx"). Word and Excel write one while a file is
    open, and it is not a document. Before, the manifest listed it, so
    every saved payload stopped loading and the run rebuilt them with
    no message. The rule is the one of run_harmonization_prep.py and
    docreview/doc_check.py. Owner, 2026-10-01 (approved spec, item 4):
    "The questionnaire walk skips "~$..." files."

    CHANGED (2026-10-08, doc hash once): with ``saved`` True (the walk of
    doc_folder_files), the digests come from the saved document hashes
    (_SavedHashes, Work/harmonization/doc-hashes.json). A file whose path,
    size and modification time did not change gets its saved hash and is
    not read. Before, the walk read every file in full at each call: at
    each fill batch and each [s] start, the large PDFs of Doc/Technical
    were read again. Owner, 2026-10-08: "it should do this once per
    survey". The list and the copy rule do not change. With ``saved``
    False (questionnaire_documents), the walk reads every file and writes
    no file, as before.

    CHANGED (2026-10-08, doc hash once, round 1): with ``save`` False,
    the walk uses the saved hashes and writes no file. The plan page and
    --plan-only write no file before the yes (plan_page.py, the entry
    tests).
    """
    return [path for path, _digest in
            _listed_digests(survey, *tail, extensions=extensions,
                            saved=saved, save=save)]


def _listed_digests(survey: Path, *tail: str, extensions: frozenset[str],
                    saved: bool, save: bool) -> list[tuple[Path, bytes]]:
    """The walk of _pdfs_under: each listed file with the digest that the
    copy rule used (the unreadable marker for a file that does not read)."""
    found: list[tuple[Path, bytes]] = []
    seen: dict[str, bytes] = {}
    hashes = _SavedHashes(survey if saved else None)
    for root in _roots(survey):
        folder = root.joinpath(*tail)
        if not folder.is_dir():
            continue
        try:
            files = [p for p in folder.iterdir() if p.is_file()]
        except OSError:
            continue
        batch = sorted(p for p in files
                       if not p.name.startswith(".")
                       and not p.name.startswith("~$")
                       and p.suffix.lower() in extensions)
        hashes.listed(folder, {p.name for p in files})
        for path in batch:
            digest = hashes.digest(path)
            if path.name in seen and seen[path.name] == digest:
                continue
            seen[path.name] = digest
            found.append((path, digest))
    if save:
        hashes.save()
    return found


def doc_folder_files(survey: Path | str, folder: str,
                     extensions, *, save: bool = True) -> list[Path]:
    """The files of one Doc folder, such as Doc/Technical, copies once.

    The walk is the walk of questionnaire_documents: it covers the
    survey folder and its master and harmonized folders, it counts a
    copy once, and it skips an Office owner file ("~$..."). It does not
    enter Data, the top of Doc, or any folder below Doc/Questionnaires or
    Doc/Technical, so an archive such as Doc/Technical/Archive is never
    read. ``extensions`` names the
    suffixes, such as {".pdf", ".xlsx"}.

    Added (2026-10-02, label fill build): prep's label fill lists the
    codebooks of Doc/Technical. Owner, 2026-10-01: "on prep's label
    fill, it should do it not only for pdf but also for xls xlsx csv and
    xml".

    CHANGED (2026-10-08, doc hash once): the walk keeps the hash of each
    file in the saved document hashes, Work/harmonization/doc-hashes.json,
    and a later call reads no unchanged file (_SavedHashes). The document
    list and the chain check call it at each fill batch and each [s] start.
    The list does not change. Owner, 2026-10-08: "it should do this once
    per survey".

    CHANGED (2026-10-08, doc hash once, round 1): ``save`` False uses the
    saved hashes and writes no file. The plan page and the resume scan
    pass it, because they write no file before the yes.
    """
    return _pdfs_under(Path(survey), "Doc", folder,
                       extensions=frozenset(str(item).lower()
                                            for item in extensions),
                       saved=True, save=save)


def doc_folder_digests(survey: Path | str, folder: str, extensions, *,
                       save: bool = True) -> list[tuple[Path, str | None]]:
    """The files of doc_folder_files, each with the SHA-256 hex of its
    bytes, or None for a file that does not read. The hex comes from the
    saved document hashes when the file did not change, so an unchanged
    file is not read. ``save`` is the flag of doc_folder_files.

    Added (2026-10-08, doc hash once, round 1): document_access.
    technical_count counts the distinct Doc/Technical files with it. Before,
    it read each listed file in full again at each call, three times at
    each command start. Owner, 2026-10-08: "it should do this once per
    survey"."""
    pairs = _listed_digests(Path(survey), "Doc", folder,
                            extensions=frozenset(str(item).lower()
                                                 for item in extensions),
                            saved=True, save=save)
    return [(path, None if digest.startswith(_UNREADABLE) else digest.hex())
            for path, digest in pairs]


def questionnaire_documents(survey: Path | str) -> tuple[list[Path], bool]:
    """Every questionnaire file under Doc/Questionnaires, and False.

    A file gets into Doc/Questionnaires only after a person accepts it:
    doc-review files it after a typed yes (a waiver included), or a
    person puts it there. The folder is therefore the survey's list of
    questionnaires, and no later stage judges again whether a file fits
    the survey. The review table of the last doc-review run is not the
    list, because each run writes only its own rows. The list holds the
    PDFs and the other readable files (QUESTIONNAIRE_EXTENSIONS). The
    second value is always False. It stays so that the callers keep
    their shape.

    CHANGED (2026-09-29, lstatus MVP): the review-table branch is gone,
    and the list is no longer PDFs only.
    """
    return _pdfs_under(Path(survey), "Doc", "Questionnaires",
                       extensions=QUESTIONNAIRE_EXTENSIONS), False


def questionnaire_folders(survey: Path | str) -> list[Path]:
    """Every Doc/Questionnaires folder of the survey, in root order.

    The roots are those of the walk: the survey folder, then its master
    and harmonized folders. Only folders that exist are listed. The
    questionnaire check names these folders when it tells the person
    how to leave a file out.

    CHANGED (2026-10-01, B4a item 6): new. Owner, 2026-10-01: "there
    are multiple questionnaires, please confirm they will be used?"
    """
    held: list[Path] = []
    for root in _roots(Path(survey)):
        folder = root / "Doc" / "Questionnaires"
        if folder.is_dir():
            held.append(folder)
    return held


def questionnaire_pdfs(survey: Path | str) -> list[Path]:
    """The PDFs of questionnaire_documents. Only these can be indexed."""
    paths, _ = questionnaire_documents(survey)
    return [path for path in paths if path.suffix.lower() == ".pdf"]


class Tasks:
    """The tasks of the prep steps, read from the disk.

    ``Tasks(survey, skipped=None)`` reads the survey folder once.
    ``refresh()`` reads it again. ``skipped`` names the questionnaires
    that the run skips; the default is the list in
    GLD_SKIPPED_QUESTIONNAIRES.

    ``total()``, ``done()`` and ``percent()`` (floor) answer from the
    last read. ``questionnaires()`` gives the detail that the screens
    print.

    CHANGED (2026-09-25, harmonization-2): the sections, the variables
    and the Stata checks of the removed harmonization run are no longer
    tasks.
    """

    def __init__(self, survey: Path | str, *,
                 skipped: Iterable[str] | None = None) -> None:
        self.survey = Path(survey)
        self.skipped = (tuple(skipped) if skipped is not None
                        else skipped_questionnaires())
        self.refresh()

    # -- the read ------------------------------------------------------

    def refresh(self) -> "Tasks":
        """Read the survey folder again. Returns self."""
        _on_path("questionnaire_index")
        _on_path("benchmarks")
        import benchmarks  # noqa: PLC0415
        import question_index  # noqa: PLC0415

        self.work = question_index.harmonization_folder(self.survey)
        self.prep_done = prep_done(self.work)

        documents, filed = questionnaire_documents(self.survey)
        self.filed_by_doc_review = bool(filed)
        # The question index reads PDFs only, so only a PDF is a task.
        documents = [path for path in documents
                     if path.suffix.lower() == ".pdf"]
        try:
            indexes = question_index.load_indexes(self.survey)
            files = question_index.index_files(self.survey)
        except Exception:  # noqa: BLE001 - no index is readable
            indexes, files = {}, {}
        self._questionnaires = [
            self._questionnaire(path, indexes, files, question_index)
            for path in documents]
        self.benchmarks_fetched = benchmarks.cache_path(
            self.survey).is_file()
        return self

    def _questionnaire(self, path: Path, indexes: dict, files: dict,
                       question_index) -> Questionnaire:
        slug = question_index.slugify(path.name)
        index = None
        index_path = None
        for key, held in indexes.items():
            if (Path(str(held.get("document") or "")).name == path.name
                    or key == slug):
                index, index_path = held, files.get(key)
                break
        skipped = path.name in self.skipped
        if index is not None:
            try:
                pages = int(index.get("pages") or 0) or None
            except (TypeError, ValueError):
                pages = None
            unread = [int(p) for p in index.get("unread_pages") or []
                      if str(p).isdigit()]
            calls = calls_for(pages)
            left = math.ceil(len(unread) / PAGES_PER_CALL) if unread else 0
            entries = index.get("entries")
            doubtful = index.get("doubtful")
            return Questionnaire(
                name=path.name, path=path, pages=pages, calls=calls,
                calls_done=max(calls - left, 0), encoded=not unread,
                partial=bool(unread), unread_pages=unread,
                questions=len(entries) if isinstance(entries, list)
                else None,
                unsure=int(doubtful) if isinstance(doubtful, int) else None,
                index_path=index_path, skipped=skipped)
        pages = pdf_pages(path)
        return Questionnaire(name=path.name, path=path, pages=pages,
                             calls=calls_for(pages), calls_done=0,
                             encoded=False, partial=False, skipped=skipped)

    # -- the detail ----------------------------------------------------

    def questionnaires(self, *, with_skipped: bool = False
                       ) -> list[Questionnaire]:
        return [q for q in self._questionnaires
                if with_skipped or not q.skipped]

    def items(self) -> list[tuple[str, str, bool]]:
        """Every task as (kind, name, done), in run order."""
        held: list[tuple[str, str, bool]] = [
            ("data preparation", "", self.prep_done)]
        for q in self.questionnaires():
            for call in range(q.calls):
                held.append(("questionnaire call", f"{q.name} {call + 1}",
                             call < q.calls_done))
        held.append(("benchmark fetch", "", self.benchmarks_fetched))
        return held

    def breakdown(self) -> dict[str, int]:
        """The task count of each kind, in run order."""
        held: dict[str, int] = {}
        for kind, _, _ in self.items():
            held[kind] = held.get(kind, 0) + 1
        return held

    # -- the counts ----------------------------------------------------

    def total(self) -> int:
        return len(self.items())

    def done(self) -> int:
        return sum(1 for _, _, finished in self.items() if finished)

    def percent(self) -> int:
        total = self.total()
        return (100 * self.done()) // total if total else 0

    def work_left(self) -> bool:
        """True while the run has something to do."""
        return (not self.prep_done
                or any(not q.encoded for q in self.questionnaires())
                or not self.benchmarks_fetched)

# ---------------------------------------------------------------------------
# the request log: the model calls and the tokens
# ---------------------------------------------------------------------------


def _log_folder(work: Path | str) -> Path:
    """The request-log folder. ``work`` is Work/harmonization (the
    parent of the cards folder); the Work folder also works."""
    work = Path(work)
    if (work / "request-log").is_dir():
        return work / "request-log"
    if (work / "harmonization" / "request-log").is_dir():
        return work / "harmonization" / "request-log"
    return work / "request-log"


def request_records(work: Path | str, since_utc: str, *,
                    until_utc: str | None = None,
                    step: str | None = None, section: str | None = None,
                    variable: str | None = None) -> list[dict[str, Any]]:
    """The request records at or after ``since_utc`` (and before
    ``until_utc``), oldest first. The session-end lines are left out.
    A filter keeps the records whose field equals its value."""
    since = _parse_utc(since_utc)
    until = _parse_utc(until_utc) if until_utc else None
    if since is None:
        return []
    folder = _log_folder(work)
    try:
        files = sorted(path for path in folder.glob("*.jsonl")
                       if path.is_file() and not path.is_symlink())
    except OSError:
        return []
    first_day = since.strftime("%Y-%m-%d")
    wanted = {"step": step, "section": section, "variable": variable}
    held: list[dict[str, Any]] = []
    for path in files:
        if path.stem < first_day:
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for text in lines:
            try:
                record = json.loads(text)
            except ValueError:
                continue
            if not isinstance(record, dict) or record.get("event"):
                continue
            moment = _parse_utc(record.get("at"))
            if moment is None or moment < since:
                continue
            if until is not None and moment >= until:
                continue
            if any(value is not None and record.get(key) != value
                   for key, value in wanted.items()):
                continue
            held.append(record)
    return held


def _token_number(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def elapsed_tokens(work: Path | str, since_utc: str, **filters: Any
                   ) -> int | None:
    """The sum of the input and output tokens of the request-log
    records at or after ``since_utc``.

    None when no record exists, or when no record carries a token
    number. ``filters`` are the keywords of ``request_records``
    (until_utc, step, section, variable).
    """
    total = 0
    seen = False
    for record in request_records(work, since_utc, **filters):
        for key in ("input_tokens", "output_tokens"):
            number = _token_number(record.get(key))
            if number is not None:
                total += number
                seen = True
    return total if seen else None

# ---------------------------------------------------------------------------
# the bar and the run line
# ---------------------------------------------------------------------------


def bar(done: int, total: int, width: int = 22, *,
        plain: bool | None = None) -> str:
    """The block bar with floor filling, for example "[███░░░]".

    The plain form is "[###...]". ``plain`` None decides from the
    theme (GLD_GLYPHS, GLD_PLAIN, the terminal). The bar has no color;
    the caller paints it cyan.
    """
    if plain is None:
        plain = theme.glyph_set() == "plain"
    marks = theme.GLYPH_SETS["plain" if plain else "unicode"]
    width = max(int(width), 1)
    if total and total > 0:
        held = min(max(int(done), 0), int(total))
        filled = width * held // int(total)
    else:
        filled = 0
    return ("[" + marks["bar_full"] * filled
            + marks["bar_empty"] * (width - filled) + "]")


def live_columns() -> int:
    """The widest live line: the window width minus 1, at least 20.

    A wrapped line breaks the rewrite in the Windows console, so the
    live lines never reach the last column.
    """
    return max(shutil.get_terminal_size((100, 24)).columns - 1, 20)


def run_line(tasks: Tasks | None, *, where: str | None = None,
             started_utc: str | None = None,
             tokens: int | None = None, plain: bool | None = None,
             with_bar: bool = True,
             limit: int | str | None = WINDOW) -> str:
    """The run line: the bar, the run percentage, the position, the
    elapsed time and the elapsed tokens.

    ``where`` replaces the task count, for example "survey 20 of 23".
    ``started_utc`` adds the run clock. ``tokens`` adds the token
    count; None leaves it out. The styled form paints the bar cyan and
    the separators dim; the plain form has no bar and uses commas.

    The bar is always BAR_WIDTH wide, so it keeps one width on live
    line 1 from the first draw to the last (the mock, screen 7).
    ``limit`` is the budget of the styled line without its indent. The
    default, WINDOW, is the window width minus 1, minus the indent of
    2 that the caller adds: the budget of live line 1. When the whole
    line does not fit the budget, the token count gives way and the
    bar stays. The token count is also on the run line of the section
    frame and on each result line, so the person still sees it. A
    longer line that remains is cut by the live block. ``limit`` None
    keeps every part, for a line that stays on the screen.
    """
    if plain is None:
        plain = theme.glyph_set() == "plain"
    parts: list[str] = []
    if tasks is not None:
        parts.append(f"run {tasks.percent()}%")
        parts.append(where or f"{tasks.done():,} of "
                     f"{count(tasks.total(), 'task')}")
    elif where:
        parts.append(where)
    if started_utc:
        parts.append(run_clock(seconds_since(started_utc)))
    shown = tokens_text(tokens)
    if plain:
        return ", ".join(parts + ([shown] if shown else []))
    sep = " " + theme.paint("dim", "·") + " "
    head = ""
    if with_bar and tasks is not None:
        head = theme.paint("c", bar(tasks.done(), tasks.total(),
                                    BAR_WIDTH, plain=False)) + "  "
    text = sep.join(parts + ([shown] if shown else []))
    if limit == WINDOW:
        limit = live_columns() - 2
    if (isinstance(limit, int) and shown
            and visible_length(head + text) > limit):
        text = sep.join(parts)
    return head + text

# ---------------------------------------------------------------------------
# the live lines
# ---------------------------------------------------------------------------


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def visible_length(text: str) -> int:
    """The length of the text without its ANSI codes."""
    return len(_ANSI.sub("", text))


def cut(text: str, width: int) -> str:
    """The text cut to ``width`` visible characters. The ANSI codes
    stay, and a cut text ends with a reset."""
    if width <= 0:
        return ""
    if visible_length(text) <= width:
        return text
    out: list[str] = []
    shown = 0
    position = 0
    while position < len(text) and shown < width:
        held = _ANSI.match(text, position)
        if held:
            out.append(held.group(0))
            position = held.end()
            continue
        out.append(text[position])
        shown += 1
        position += 1
    return "".join(out) + "\x1b[0m"


class LiveBlock:
    """One to two live lines at the bottom of the screen.

    On a VT terminal ``update(i, text)`` rewrites line ``i`` in place
    (carriage return, cursor up, clear), and ``finish(result_text)``
    removes the live lines and prints the result line. Each live line
    is cut to the window width minus 1, because a wrapped line breaks
    the rewrite in the Windows console.

    The plain form (a pipe, a log, GLD_PLAIN, a console without VT)
    prints nothing on ``update``. ``note(text)`` prints one permanent
    line above the live lines in both forms, and ``finish`` prints the
    result line. So a log gets one line per event and no redraws.

    ``start(stream, tick=..., interval=1.0)`` can run a clock: every
    interval, ``tick()`` returns one text (or None) per line, and the
    block draws them. The block is also a context manager that
    finishes with no result line.

    After a Ctrl-C the live lines stay on the screen (the mock, screen
    15): ``finish`` on the interrupt path ends the line and clears
    nothing. The terminal prints "^C" where the cursor is, at the end
    of the last live line, and the stop block follows one blank line
    below. A Ctrl-C can also make the terminal drop the output that it
    did not show yet, so the cursor is not always where the last draw
    left it. The interrupt path therefore never moves the cursor up.
    ``finish`` finds the interrupt path by itself when it runs while a
    KeyboardInterrupt is handled, and ``finish(interrupted=True)``
    names it.
    """

    def __init__(self, lines: int = 1, *, plain: bool | None = None,
                 width: int | None = None) -> None:
        self.lines = max(1, min(int(lines), 2))
        self._plain = plain
        self._width = width
        self._texts: list[str] = [""] * self.lines
        self._stream: Any = None
        self._vt = False
        self._drawn = False
        self._started = False
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def vt(self) -> bool:
        return self._vt

    def start(self, stream: Any = None, *,
              tick: Callable[[], Sequence[str | None] | None] | None = None,
              interval: float = 1.0) -> "LiveBlock":
        self._stream = stream if stream is not None else sys.stdout
        if self._plain is True:
            self._vt = False
        else:
            self._vt = theme.active(self._stream)
        self._started = True
        if tick is not None and self._vt:
            self._thread = threading.Thread(
                target=self._run_clock, args=(tick, interval), daemon=True)
            self._thread.start()
        return self

    def _run_clock(self, tick, interval: float) -> None:
        while not self._stop.wait(interval):
            try:
                texts = tick()
            except Exception:  # noqa: BLE001 - a clock never stops a run
                continue
            if not texts:
                continue
            with self._lock:
                for index, text in enumerate(list(texts)[:self.lines]):
                    if text is not None:
                        self._texts[index] = str(text)
                self._draw()

    def _columns(self) -> int:
        if self._width:
            return int(self._width)
        return live_columns()

    def _write(self, text: str) -> None:
        try:
            self._stream.write(text)
            self._stream.flush()
        except (OSError, ValueError):
            pass

    def _clear(self, *, interrupted: bool = False) -> None:
        if not self._drawn:
            return
        if interrupted:
            # The interrupt path keeps the live lines and never moves
            # the cursor up. It only ends the last line.
            self._write("\n")
        else:
            up = f"\x1b[{self.lines - 1}A" if self.lines > 1 else ""
            self._write(up + "\r\x1b[J")
        self._drawn = False

    def _draw(self) -> None:
        if not self._vt or not self._started:
            return
        width = self._columns()
        body = "\n".join(cut(text, width) for text in self._texts)
        self._clear()
        self._write("\r\x1b[J" + body)
        self._drawn = True

    def update(self, index: int, text: str) -> None:
        with self._lock:
            if 0 <= index < self.lines:
                self._texts[index] = str(text)
            self._draw()

    def show(self, texts: Sequence[str | None]) -> None:
        """Set every live line at once and draw one time. A None keeps
        that line as it is."""
        with self._lock:
            for index, text in enumerate(list(texts)[:self.lines]):
                if text is not None:
                    self._texts[index] = str(text)
            self._draw()

    def note(self, text: str) -> None:
        """One permanent line above the live lines."""
        with self._lock:
            if self._vt:
                self._clear()
                self._write(str(text) + "\n")
                self._draw()
            else:
                self._write(str(text) + "\n")

    def finish(self, result_text: str | None = None, *,
               interrupted: bool | None = None) -> None:
        """End the live lines and print the result line, if any.
        ``interrupted`` None finds the interrupt path by itself: a
        KeyboardInterrupt that is handled while this runs."""
        if interrupted is None:
            interrupted = isinstance(sys.exc_info()[1], KeyboardInterrupt)
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        with self._lock:
            if self._vt:
                self._clear(interrupted=bool(interrupted))
            if result_text is not None and self._started:
                self._write(str(result_text) + "\n")
            self._started = False

    def __enter__(self) -> "LiveBlock":
        if not self._started:
            self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        kind = exc[0] if exc else None
        self.finish(None, interrupted=isinstance(kind, type)
                    and issubclass(kind, KeyboardInterrupt))
