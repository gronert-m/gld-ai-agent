"""The free labels of the new source columns of harmonize-compare.

Added (2026-10-26, compare readable page). Owner, 2026-10-26, on the list
"New source variables in TUR 2021:", where each of 21 columns showed "no
label": "we want to probably run a label and try to see whether this new
source variable could code a new variable ... And then kind of flag that."
The owner approved the mockup of the list ("Yes, I approve this mock-up").

A label is free when one of these sources already holds it. The first
source that has a label gives it:

1. the target data: the variable label of the .dta or .sav file;
2. the saved output of the label step of harmonization-prep,
   Work/harmonization-prep/labels/reviewed-labels.json (a label that the
   review rejected does not count);
3. a codebook of the new master: a DDI .xml codebook, or a workbook or a
   CSV file in Doc/Technical or Doc/Questionnaires. Code reads a workbook
   or a CSV file by its structure: the first row with a cell that holds
   the column name. The label is the first later cell of that row with
   two or more words, else the first later cell with a letter. A number or
   the name of another column is no label. A row that holds more than
   three column names is the header of a data table, and it gives no
   label.

The module makes no model call and no network call, and it writes no file.
It reads the outputs of prep and never changes them. A source that does
not read gives no label. A label that only repeats the column name is no
label.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

ROW_SUFFIXES = frozenset({".xlsx", ".xlsm", ".xls", ".csv"})
CODEBOOK_FOLDERS = ("Technical", "Questionnaires")
MAX_FILES = 12
MAX_BYTES = 25_000_000
MAX_CELLS = 40
HEADER_NAMES = 3
MAX_LABEL = 300
NUMBER = re.compile(r"^[+-]?\d+(?:[.,]\d+)?$")
SOURCES = {"data": "", "review": "label review", "codebook": "codebook"}


@dataclass(frozen=True)
class Label:
    """One free label: its text, its source ("data", "review" or
    "codebook") and the file of a codebook."""

    text: str
    source: str
    where: str = ""

    def note(self) -> str:
        """The words in parentheses after the label on the page: none for
        the data, "label review", or "codebook <file>"."""
        if self.source == "codebook" and self.where:
            return f"codebook {self.where}"
        return SOURCES.get(self.source, "")


def _clean(text: Any) -> str:
    return " ".join(str(text or "").split())


def is_label(name: str, text: Any) -> bool:
    """True when ``text`` says something about the column ``name``: it is
    not empty and does not only repeat the name."""
    words = _clean(text)
    if not words or len(words) > MAX_LABEL:
        return False
    try:
        import category_labels  # noqa: PLC0415 - Codes/varprofile

        return bool(category_labels.is_real_variable_label(name, words))
    except Exception:  # noqa: BLE001 - the plain rule below
        def fold(value: str) -> str:
            return "".join(char for char in value.casefold() if char.isalnum())
        return fold(words) != fold(name)


def _on_path(*folders: Path) -> None:
    for folder in folders:
        if str(folder) not in sys.path:
            sys.path.append(str(folder))


def _reviewed(survey: Path | None) -> dict[str, list[tuple[str, str]]]:
    """{folded column name: [(source dataset, label)]} of the reviewed
    labels that prep saved for ``survey``, or {}."""
    if survey is None:
        return {}
    try:
        _on_path(CODES / "varprofile", CODES / "readiness")
        import workbook_labels  # noqa: PLC0415

        folder = workbook_labels.prep_workbook_folder(survey)
        if folder is None:
            return {}
        path = folder.parents[1] / "labels" / "reviewed-labels.json"
        if not path.is_file():
            return {}
        artifact = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - no reviewed label
        return {}
    held: dict[str, list[tuple[str, str]]] = {}
    if not isinstance(artifact, dict) or artifact.get("status") != "ready":
        return held
    for entry in artifact.get("variables") or []:
        if not isinstance(entry, dict) or entry.get("variable_label_rejected"):
            continue
        label = entry.get("variable_label")
        name = entry.get("source_variable")
        if isinstance(label, dict) and isinstance(name, str) \
                and isinstance(label.get("text"), str):
            held.setdefault(name.casefold(), []).append(
                (str(entry.get("source_dataset") or ""), label["text"]))
    return held


def _codebook_files(master: Path) -> list[Path]:
    """The workbooks and CSV files of Doc/Technical and Doc/Questionnaires,
    with no archive folder, at most MAX_FILES."""
    found: list[Path] = []
    try:
        _on_path(CODES / "varprofile")
        import label_sources  # noqa: PLC0415

        archived = label_sources.is_archived
    except Exception:  # noqa: BLE001 - every file counts
        def archived(root: Path, path: Path) -> bool:
            return any(part.casefold() == "archive" for part in path.parts)
    for folder in CODEBOOK_FOLDERS:
        base = master / "Doc" / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            try:
                if path.is_file() and not path.is_symlink() \
                        and path.suffix.lower() in ROW_SUFFIXES \
                        and path.stat().st_size <= MAX_BYTES \
                        and not archived(master, path):
                    found.append(path)
            except OSError:
                continue
    return found[:MAX_FILES]


def _row_labels(path: Path, wanted: set[str],
                columns: set[str]) -> dict[str, str]:
    """{folded column name: label} of one workbook or CSV file."""
    try:
        _on_path(CODES / "readiness", CODES / "docmap")
        import docmap_blocks  # noqa: PLC0415
        import survey_tools  # noqa: PLC0415

        rows = survey_tools.document_rows(path)
    except Exception:  # noqa: BLE001 - the file gives no label
        return {}
    if rows.problem is not None:
        return {}
    held: dict[str, str] = {}
    for row in rows.rows:
        try:
            cells = [text for _key, text in docmap_blocks._row_cells(row)]
        except Exception:  # noqa: BLE001 - the row gives no label
            continue
        folded = [_clean(cell).casefold() for cell in cells]
        # A row with many column names is the header of a data table.
        if len(cells) > MAX_CELLS or sum(item in columns for item in folded) > HEADER_NAMES:
            continue
        for index, key in enumerate(folded):
            if key not in wanted or key in held:
                continue
            texts = [_clean(after) for after in cells[index + 1:]]
            texts = [text for text in texts
                     if text and not NUMBER.match(text)
                     and text.casefold() not in columns
                     and any(char.isalpha() for char in text)]
            # A label has words; a single word can be a storage type.
            pick = next((text for text in texts if " " in text), texts[0] if texts else "")
            if pick and is_label(cells[index], pick):
                held[key] = pick
    return held


def _ddi_labels(master: Path, wanted: set[str]) -> dict[str, tuple[str, str]]:
    """{folded column name: (label, file name)} of the DDI codebooks."""
    held: dict[str, tuple[str, str]] = {}
    try:
        import document_access  # noqa: PLC0415
        import questionnaire_log  # noqa: PLC0415

        books = document_access._codebooks(master, save=False).found
    except Exception:  # noqa: BLE001 - no DDI label
        return held
    for book in books:
        try:
            codebook, _reason = questionnaire_log.read_codebook(book["path"])
        except Exception:  # noqa: BLE001 - the file gives no label
            continue
        for variable in getattr(codebook, "variables", ()) or ():
            key = variable.name.casefold()
            text = variable.label or variable.question
            if key in wanted and key not in held and is_label(variable.name, text):
                held[key] = (_clean(text), str(book.get("name") or ""))
    return held


def free_labels(sides: Iterable[Any], *, master: Path | None,
                survey: Path | None,
                columns: Iterable[str] = ()) -> dict[tuple[str, str], Label]:
    """The free label of each new column, by (file, name).

    ``sides`` are the compare_typology.Side of the new columns. ``master``
    is the raw master of the new year, ``survey`` its survey folder, and
    ``columns`` every column name of the new year (a cell that holds one is
    a name, not a label). A column with no free label has no entry."""
    sides = [side for side in sides if side is not None]
    found: dict[tuple[str, str], Label] = {}
    rest = []
    for side in sides:
        key = (_file(side), side.name)
        text = getattr(side, "label", "")
        if is_label(side.name, text):
            found[key] = Label(_clean(text), "data")
        else:
            rest.append(side)
    if not rest:
        return found
    reviewed = _reviewed(survey)
    later = []
    for side in rest:
        options = reviewed.get(side.name.casefold(), [])
        stem = Path(_path_name(side)).stem.casefold()
        same = [text for dataset, text in options
                if Path(dataset).stem.casefold() == stem]
        pick = same[:1] or (options[0][1:] if len(options) == 1 else [])
        if pick and is_label(side.name, pick[0]):
            found[(_file(side), side.name)] = Label(_clean(pick[0]), "review")
        else:
            later.append(side)
    if not later or master is None:
        return found
    wanted = {side.name.casefold() for side in later}
    known = {str(name).casefold() for name in columns}
    ddi = _ddi_labels(master, wanted)
    rows: dict[str, tuple[str, str]] = {}
    for path in _codebook_files(master):
        left = wanted - set(ddi) - set(rows)
        if not left:
            break
        for key, text in _row_labels(path, left, known).items():
            rows.setdefault(key, (text, path.name))
    for side in later:
        key = side.name.casefold()
        held = ddi.get(key) or rows.get(key)
        if held:
            found[(_file(side), side.name)] = Label(held[0], "codebook", held[1])
    return found


def _file(side: Any) -> str:
    try:
        return side.file()
    except Exception:  # noqa: BLE001 - a side with no file
        return ""


def _path_name(side: Any) -> str:
    dataset = getattr(side, "dataset", None)
    path = getattr(dataset, "path", None)
    return Path(path).name if path is not None else _file(side)
