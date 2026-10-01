"""The questionnaire set of a survey: the files that each find attaches.

Added (2026-10-01, B4a item 6). Owner, 2026-10-01: "Can we add a
questionnaire checker -- that if there is multiple questionnaires, we
should flag that in the beginning of harmonization and say, there are
multiple questionnaires, please confirm they will be used? PLease ensure
no duplicate questionnaire to avoid token waste", and "separate prompt".

``read_set(survey)`` lists the files of Doc/Questionnaires that the
payload manifest keeps, and the copies that it attaches once:

* The list is the one of progress.questionnaire_documents, so the Office
  owner files ("~$...") stay out (B4a item 4).
* The order is the order of the payload manifest: the survey-relative
  path, without case.
* In a group of copies, the kept file is the first file, in that order,
  whose name does not hold the name of another file of the group. A name
  holds another name when its stem, without case, is longer and contains
  the whole stem of the other. A default copy name holds the name of the
  original: "X - Copy.pdf" (Windows), "X copy.pdf" (macOS), "X (1).pdf"
  (a browser download) and "Copy of X.pdf" (Google Drive) all hold "X".
  The original therefore stays the kept file, and a new copy leaves the
  payload manifest and the saved work as they were. CHANGED (2026-10-01,
  B4a round 1): before, the first file of a group in path order was kept.
  A space, "(" or "C" sorts before "." or "L", so the copy became the
  kept file, and the saved payloads of every agent no longer loaded.
  Owner, 2026-10-01: "PLease ensure no duplicate questionnaire to avoid
  token waste". When no name of a group holds another name, the first
  file in path order is kept, as before.
* A non-PDF file of size 0 is skipped, as the manifest skips it.
* A file with the same bytes (sha256) as a file of a group joins that
  group. Each copy is "same bytes" when it has the bytes of the kept
  file, else "same text".
* A PDF with the same page count as the first PDF of a group, other bytes
  and the same text is a copy "same text". The text is the text that pypdf
  extracts, with each run of white space made one space. A PDF with no
  text is never a copy by text. The code reads the text only when the
  first PDF of a group has the same page count, and it keeps the text of
  each sha256 for the process.

The plan page, the start question (run_start.py) and the payload
manifest (payload_builder.py) use this module. It imports progress and
pypdf only: no model module, no network call and no file write.
"""
from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
READINESS = HERE.parent / "readiness"
if str(READINESS) not in sys.path:
    sys.path.insert(0, str(READINESS))

import progress  # noqa: E402

SAME_BYTES = "same bytes"
SAME_TEXT = "same text"

# The normalized text of each PDF that the process read, by its sha256.
_TEXTS: dict[str, str] = {}


@dataclass(frozen=True)
class QuestionnaireFile:
    """One kept questionnaire file. ``pages`` is None for a file that is
    not a PDF and for a PDF that cannot be read."""

    path: Path
    ref: str
    name: str
    sha256: str
    size: int
    pdf: bool
    pages: int | None


@dataclass(frozen=True)
class Duplicate:
    """One copy that the set attaches once: the copy and the kept file."""

    name: str
    ref: str
    kept_name: str
    kept_ref: str
    how: str


@dataclass(frozen=True)
class QuestionnaireSet:
    """The kept files, the copies and the Doc/Questionnaires folders."""

    files: tuple[QuestionnaireFile, ...] = ()
    duplicates: tuple[Duplicate, ...] = ()
    folders: tuple[Path, ...] = field(default_factory=tuple)

    @property
    def count(self) -> int:
        return len(self.files)

    @property
    def pages(self) -> int:
        """The sum of the PDF pages."""
        return sum(item.pages or 0 for item in self.files if item.pdf)


def _ref(path: Path, survey: Path) -> str:
    """The survey-relative POSIX path, or the file name when the path is
    not inside the survey folder."""
    try:
        return path.resolve().relative_to(survey.resolve()).as_posix()
    except (OSError, ValueError):
        return path.name


def _digest(path: Path) -> tuple[int, str]:
    """The size and the sha256 of a file. (-1, "") marks a file that
    cannot be read; the manifest then gives its own error."""
    try:
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as handle:
            for piece in iter(lambda: handle.read(1 << 20), b""):
                digest.update(piece)
                size += len(piece)
        return size, digest.hexdigest()
    except OSError:
        return -1, ""


def _page_count(path: Path) -> int | None:
    try:
        from pypdf import PdfReader  # noqa: PLC0415

        return len(PdfReader(str(path)).pages)
    except Exception:  # noqa: BLE001 - the manifest gives its own error
        return None


def _pdf_text(path: Path, sha256: str) -> str:
    """The text of a PDF with each run of white space made one space.
    An empty string when the PDF has no text or cannot be read."""
    if sha256 in _TEXTS:
        return _TEXTS[sha256]
    try:
        from pypdf import PdfReader  # noqa: PLC0415

        pages = PdfReader(str(path)).pages
        text = " ".join(" ".join((page.extract_text() or "").split())
                        for page in pages)
        text = " ".join(text.split())
    except Exception:  # noqa: BLE001 - no text means no copy by text
        text = ""
    _TEXTS[sha256] = text
    return text


def _holds_name(name: str, other: str) -> bool:
    """True when the stem of ``name``, without case, is longer than the
    stem of ``other`` and contains all of it ("X - Copy" holds "X")."""
    held = Path(name).stem.casefold()
    inner = Path(other).stem.casefold()
    return len(inner) < len(held) and inner in held


def read_set(survey: Path | str) -> QuestionnaireSet:
    """The questionnaire set of the survey (see the module note)."""
    survey = Path(survey)
    paths, _ = progress.questionnaire_documents(survey)
    ordered = sorted(((Path(item), _ref(Path(item), survey)) for item in paths),
                     key=lambda pair: pair[1].casefold())
    # Each group holds the files with the same content, in path order.
    groups: list[list[QuestionnaireFile]] = []
    for path, ref in ordered:
        size, sha = _digest(path)
        is_pdf = path.suffix.casefold() == ".pdf"
        if not is_pdf and size == 0:
            # An empty file holds nothing to read (the manifest rule).
            continue
        twin = next(((group, item) for group in groups for item in group
                     if sha and item.sha256 == sha), None)
        if twin is not None:
            group, item = twin
            group.append(QuestionnaireFile(path=path, ref=ref, name=path.name,
                                           sha256=sha, size=max(size, 0),
                                           pdf=is_pdf, pages=item.pages))
            continue
        pages = _page_count(path) if is_pdf and sha else None
        entry = QuestionnaireFile(path=path, ref=ref, name=path.name,
                                  sha256=sha, size=max(size, 0),
                                  pdf=is_pdf, pages=pages)
        same = None
        if pages:
            for group in groups:
                first = group[0]
                if not first.pdf or first.pages != pages:
                    continue
                text = _pdf_text(path, sha)
                if text and text == _pdf_text(first.path, first.sha256):
                    same = group
                    break
        if same is None:
            groups.append([entry])
        else:
            same.append(entry)
    kept: list[QuestionnaireFile] = []
    copies: list[Duplicate] = []
    for group in groups:
        # The file with the shortest stem holds no other name, so a kept
        # file always exists.
        keep = next(item for item in group
                    if not any(_holds_name(item.name, other.name)
                               for other in group if other is not item))
        kept.append(keep)
        for item in group:
            if item is not keep:
                copies.append(Duplicate(
                    item.name, item.ref, keep.name, keep.ref,
                    SAME_BYTES if item.sha256 == keep.sha256 else SAME_TEXT))
    kept.sort(key=lambda item: item.ref.casefold())
    copies.sort(key=lambda item: item.ref.casefold())
    return QuestionnaireSet(files=tuple(kept), duplicates=tuple(copies),
                            folders=tuple(progress.questionnaire_folders(survey)))


__all__ = [
    "Duplicate",
    "QuestionnaireFile",
    "QuestionnaireSet",
    "SAME_BYTES",
    "SAME_TEXT",
    "read_set",
]
