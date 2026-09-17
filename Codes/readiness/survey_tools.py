"""Agent tools over one survey folder, for the readiness chat.

These are the hands the chat gets when it is given a survey root: list the
files, open a dataset's profile, compare two datasets, read a document's text,
tabulate and preview values, search documents, inspect what a file really is,
and run the review loop.

Some tools write into the metadata folder: log_proposal appends to the
proposals log, waive records a human-confirmed dismissal in waivers.json,
assess_readiness writes readiness_assessment.json, and rerun_check snapshots
the old report into history/ before refreshing it. The gated file verbs
(rename, move, convert, create a folder, split, merge) change survey files,
each behind its own typed yes; nothing is ever deleted or overwritten. No file
verb puts a file or a folder inside an archive folder at any depth in
Data/Original or Data/Stata; see _misplaced_data_archive. Every change and
every decline lands in the run log (doc_log or data_log, by the path it
touches), so the survey's memory holds what the chat did. A chat
opened without a metadata folder refuses the file verbs: a change with no
place to record it is a change the next reader cannot explain.

Two rules shape every function:

  * CONFINED. Every path the model asks for is resolved and must land inside
    the survey folder. A path outside it is refused, symlinks included,
    because the resolved location is what gets checked.
  * CAPPED. Every return value has a size ceiling, so one tool call cannot
    flood the conversation with a whole dataset.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import file_inspect
import gld_settings
import runlog
import stata_exec
import ui
from survey_paths import find_stata_dir, survey_folder_of

# The comparison engine is datacheck's, imported rather than rewritten, so the
# chat and the pipeline can never disagree about what "the same data" means.
_DATACHECK_DIR = Path(__file__).resolve().parent.parent / "datacheck"

MAX_TEXT_CHARS = 20_000
MAX_PROPOSAL_CHARS = 4_000
MAX_LIST_ENTRIES = 200
MAX_PDF_PAGES = 10
MAX_SEARCH_PAGES = 500
MAX_SEARCH_MATCHES = 12
MAX_TAB_VALUES = 30
PREVIEW_ROWS = 15
PREVIEW_COLS = 25
RERUN_TIMEOUT_SECONDS = 900
# read_run_log's entry ceilings. The default keeps one answer short; the
# maximum keeps one tool call from flooding the conversation with a whole
# history, the same reason every other cap here exists.
RUN_LOG_DEFAULT_ENTRIES = 20
RUN_LOG_MAX_ENTRIES = 100
# The doc check is slower than data-check: the pipeline's own doc-review
# runs untimed, and one live model call can take minutes. The child gets
# SIGINT first on a timeout, because a paid answer reaches the disk cache
# the moment it exists and an interrupted child still flushes and reports.
DOC_CHECK_TIMEOUT_SECONDS = 3600
DOC_CHECK_GRACE_SECONDS = 30
LIVE_CONFIG_FILENAME = "live_config.yaml"
# The one question string for a declined spend. The doc screen counts
# doc-log consent declines as declined ACTIONS (doc_check.declines_in_last_run),
# so this decline goes into the DATA log under this question instead.
SPEND_QUESTION = "billable model calls: doc-check re-run"
PROPOSALS_FILENAME = "chat_proposals.md"
WAIVERS_FILENAME = "waivers.json"
CHANGES_FILENAME = "chat_changes.json"
PROTECTED_FILENAME = "Where is this data from - ReadMe.txt"
_NO_LOG_HOME = ("no metadata folder was given, so this change could not be "
                "recorded in the run log; nothing changed. Open the chat "
                "through the pipeline, which passes the metadata folder.")

# A master folder is CCC_YYYY_Survey_V##_M and a harmonized one adds
# _V##_A_GLD. Matched by name, because create_folder is called both on the
# container that holds them and on one of them directly.
_MASTER_OR_HARMONIZED = re.compile(
    r"[A-Za-z]{3}_\d{4}_[A-Za-z0-9-]+_V\d+_M(?:_V\d+_A_GLD)?")
# The part a harmonized folder adds to its master folder's name.
_HARMONIZED_SUFFIX = re.compile(r"_V\d+_A_GLD$")

# The folders GFFS names, relative to a master or harmonized folder.
# create_folder makes these and refuses everything else: a survey folder
# rots by gaining places the contract does not know, and doc-check judges
# the tree against exactly this list. gffs_folder_schema.yaml calls it
# fixed_folder_names and says a filing step may treat any name outside it
# as invalid.
GFFS_FOLDERS = (
    "Data", "Data/Original", "Data/Stata", "Data/Harmonized",
    "Data/Additional Data",
    # Created on demand by a person, for data files retired from the current
    # delivery. The pipeline files nothing there, and data-check only counts
    # its files.
    "Data/Archive",
    "Doc", "Doc/Questionnaires", "Doc/Technical",
    # Created on demand for the originals of converted documents. Never a
    # filing destination: doc_filing_destinations stays at two entries.
    "Doc/Archive",
    "Programs", "Work",
)
ASSESSMENT_FILENAME = "readiness_assessment.json"
HISTORY_DIRNAME = "history"

DATA_EXTENSIONS = {".dta", ".sav", ".csv", ".tsv", ".tab", ".txt", ".xlsx", ".xls"}

# --- inspect_file ---------------------------------------------------------
# The bounds this chat gives file_inspect.inspect_file. The JSON of a result
# stays inside max_output_chars plus file_inspect.OUTPUT_ENVELOPE_CHARS, so
# 16,000 leaves room under MAX_TEXT_CHARS for the note the data rule adds.
INSPECT_MAX_BYTES = file_inspect.DEFAULT_MAX_BYTES
INSPECT_MAX_OUTPUT_CHARS = file_inspect.DEFAULT_MAX_OUTPUT_CHARS

# THE DATA RULE, half one: the extension. inspect_file answers a file with
# one of these extensions in metadata mode, in whatever folder the file
# sits, because the file holds survey data values and those values never
# leave this computer. A hex or strings view of a .dta shows the values of
# real people, so the rule is on the tool and not on the model's manners.
#
# The list holds the survey data formats this repo already knows, plus the
# other formats a statistics office delivers: .dta and .sav from
# datacheck/ensure_stata_inputs.SUPPORTED_EXTENSIONS, .nesstar from
# datacheck/data_check.UNCONVERTIBLE_HINTS, and .dat and .por from the
# KNOWN_DATA_EXTENSIONS that data_check.py records as removed.
#
# .csv, .tsv, .txt, .xlsx and .xls are NOT here, although a dataset arrives
# in them too. They are document formats as well: read_document already
# sends the text of a .csv or a .txt, and a questionnaire under Doc is
# often an .xlsx. Under a Data folder they are gated anyway, because the
# folder half of the rule holds whatever the extension is.
INSPECT_DATA_EXTENSIONS = frozenset({
    ".dta", ".sav", ".por", ".sas7bdat", ".xpt", ".rds", ".rdata",
    ".parquet", ".feather", ".nesstar", ".nsdstat", ".dbf", ".tab", ".dat"})

# THE DATA RULE, half two: the folder. A file below a folder with this
# name, in any capitals and at any depth, holds data. The master folder and
# the harmonized folder both keep their datasets under Data. The compare
# runs on the NFKC form of the name, so a lookalike spelling of Data, such
# as the fullwidth letters, does not walk past the rule.
INSPECT_DATA_DIRNAME = "data"

# THE DATA RULE, half three: the bytes. The first two halves read the path
# the model wrote, and a path lies in two ways. A link inside Doc can point
# at a dataset under Data, and a dataset can carry any name at all: a .dta
# renamed .txt, a hard link, a file with no extension, a .sav named .bak.
# This half runs on the ANSWER, after file_inspect has opened the file, so
# it sees the real path behind a link and the type the first bytes show.
#
# The rule here names what MAY show its content, and not what may not. A
# text file may, and a binary file may only when its type is a document
# format this pipeline already reads and already sends to a model. Every
# other binary answers in metadata mode. The reason: a list of data
# formats is never complete. SAS7BDAT, Parquet, Feather, RDS and dBase
# hold survey values too, and a renamed one carries no extension and no
# folder to gate it. A document list is short, and this repository knows
# it, because the document check reads exactly these formats.
INSPECT_DOCUMENT_TYPES = frozenset({
    "application/pdf",
    "application/rtf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.oasis.opendocument.text",
    "application/vnd.oasis.opendocument.spreadsheet",
    "application/vnd.oasis.opendocument.presentation",
    "image/png", "image/jpeg", "image/gif", "image/tiff", "image/bmp"})

# The keys file_inspect adds to an answer when it returns content. A gated
# answer carries none of them. The tool asks file_inspect again in metadata
# mode, which returns none of these, and then drops them anyway, so a key
# added to file_inspect later cannot ride out through this tool.
# test_inspect_file_tool.py compares a content answer with a metadata answer
# and fails when this list stops covering the difference.
INSPECT_CONTENT_KEYS = ("text", "hex", "strings", "encoding",
                        "encoding_basis", "strings_truncated", "warning")

# --- Stata in the loop ----------------------------------------------------
# The guard itself lives in stata_exec.run_guarded. This module is the chat
# face: the confirmation gate, the typed yes, and the stata_run log entry.
# The named per-do budget. On expiry stata_exec kills the Stata process;
# the batch log streams to disk during the run, so a kill keeps the
# evidence written so far.
STATA_BUDGET_MINUTES = 20
STATA_BUDGET_MINUTES_MAX = 120
# Inline code above this size must come as a do-file with its sha256, so
# the confirmation panel never shows a truncated program.
STATA_MAX_INLINE_CHARS = 4_000

# The merge investigation sidecars, in the metadata folder. The .md is
# rendered from the .json on every write and is never edited on its own.
MERGE_INVESTIGATIONS_FILENAME = "merge_investigations.json"
MERGE_INVESTIGATIONS_MD = "merge_investigations.md"
# The playbook bound: hypothesis N+1 for one pair is refused without an
# explicit human override.
MAX_HYPOTHESES_PER_PAIR = 3
HYPOTHESIS_OUTCOMES = ("verified", "dead_end")
PLAYBOOK_POINTER = "Environment Prepping/merge_investigation_playbook.md"
# The source tag on an investigation entry the interpretation step wrote.
# An entry with no source, or source "person", is person-recorded and
# counts against the playbook bound; an interpretation entry does not.
INTERPRETATION_SOURCE = "interpretation"
# The source tag on an entry the assembly agent's measured hypotheses
# wrote. An agent entry stays outside the playbook bound the same way an
# interpretation entry does.
AGENT_SOURCE = "agent"
# The consent question for the interpret_datasets verb's decline entry.
# Routed into the DATA log, like SPEND_QUESTION, because the doc screen
# counts doc-log consent declines as declined actions.
INTERPRET_SPEND_QUESTION = "billable model calls: dataset interpretation"


def _load_doc_check():
    """The doc-review screen module, for the pieces that convert and
    archive a document. Imported late: the chat runs without docreview on
    a machine that only has the data half."""
    try:
        docreview = str(Path(__file__).resolve().parent.parent / "docreview")
        if docreview not in sys.path:
            sys.path.insert(0, docreview)
        import doc_check  # noqa: PLC0415

        return doc_check
    except Exception:
        return None


def _load_document_readers():
    """(doc_readers, readability), or None when docreview is not there.

    Imported late for the same reason as _load_doc_check.
    """
    try:
        docreview = str(Path(__file__).resolve().parent.parent / "docreview")
        if docreview not in sys.path:
            sys.path.insert(0, docreview)
        import doc_readers  # noqa: PLC0415
        import readability  # noqa: PLC0415

        return doc_readers, readability
    except Exception:
        return None


# The plain-text formats read_document decodes as raw bytes. .tsv, .md and
# .json stay here although doc_readers reads them for the doc check: the raw
# text shows every value, true, false and null included, and every row of a
# table within the read cap. The chat reads these files to check facts, and a
# located reading drops booleans and nulls and spends characters on
# locations.
_RAW_TEXT_EXTENSIONS = {".txt", ".csv", ".tsv", ".md", ".log", ".json"}
# readability.READER_EXTENSIONS without .tsv, .md and .json, plus .doc and
# .ppt. The set is written out because the chat imports without docreview;
# a test keeps the two in step. These formats go through _located_document.
_LOCATED_EXTENSIONS = {
    ".xml", ".html", ".htm", ".asc", ".rtf", ".odt", ".pptx",
    ".yaml", ".yml", ".do", ".ado", ".dct", ".sps", ".sas",
    ".doc", ".ppt",
}
# The statuses that still give text to show. partial shows what parsed.
_SHOWN_STATUSES = ("machine_readable", "partial")
# Room for the brackets and the closing notes of a render, in characters.
_RENDER_NOTE_ROOM = 400


def _located_document(target: Path, shown: str) -> tuple[bool, str]:
    """(True, located text) or (False, why nothing can be shown).

    The text comes from doc_readers, one "[location] text" line per unit,
    within MAX_TEXT_CHARS. A file that does not read gives its status and
    reason. A .doc or a .ppt has no reader on this machine, so the answer
    names convert_document, which makes a readable copy after a typed yes.
    """
    readers = _load_document_readers()
    if readers is None:
        return False, "the document readers could not be loaded; nothing was read."
    doc_readers, readability = readers
    ext = target.suffix.lower()
    if ext in readability.LEGACY_OFFICE_EXTENSIONS:
        status, reason = readability.explain(target)
        doc_check = _load_doc_check()
        converts_to = (doc_check.CONVERTIBLE.get(ext)
                       if doc_check is not None else None)
        advice = (f" convert_document converts it to {converts_to} after a "
                  "typed yes; read that copy afterwards."
                  if converts_to and status == "unsupported" else "")
        return False, f"{shown!r} cannot be read: {status}: {reason}.{advice}"

    # The scan budget of the doc check's rating, so a large file without
    # early text costs the chat bounded work too.
    extraction = doc_readers.extract(target, max_chars=MAX_TEXT_CHARS,
                                     max_scan_bytes=readability.SCAN_MAX_BYTES)
    if extraction.status not in _SHOWN_STATUSES:
        why = f"{extraction.status}: {extraction.reason}"
        return False, f"{shown!r} cannot be read: {why}."
    header = f"[{extraction.status}: {extraction.reason}"
    stopped = ("; the reading stopped at its limit, so the file holds more "
               "text than this")
    # The wrapper that read_document adds counts toward MAX_TEXT_CHARS too,
    # so the render keeps room for it and its own closing note survives.
    room = max(MAX_TEXT_CHARS - len(header) - len(stopped) - 1
               - len(target.name) - 64, 0)
    # render keeps whole units only. A first unit that fills the whole room,
    # such as 40 long syntax lines or one long XML text, would not fit, and
    # nothing would show. It is cut to fit, as handover.located_text cuts it.
    if extraction.units:
        first = extraction.units[0]
        fits = max(room - len(first.location) - _RENDER_NOTE_ROOM, 0)
        if len(first.text) > fits:
            extraction.units[0] = doc_readers.Unit(first.location, first.text[:fits])
            extraction.truncated = True
    if extraction.truncated:
        header += stopped
    header += "]"
    return True, header + "\n" + doc_readers.render(extraction, room)


def _existing_archive_folder(parent: Path) -> Path | None:
    """An existing child folder of ``parent`` named Archive in any case.

    The exact name Archive wins when two exist; otherwise the first in
    sorted order answers. None means no such folder exists. It makes the
    same lookup as find_data_archive in datacheck/data_check.py, done here
    without importing data_check, which needs pandas. Change the two
    together.
    """
    try:
        matches = sorted(child for child in parent.iterdir()
                         if child.name.casefold() == "archive"
                         and child.is_dir())
    except OSError:
        return None
    for child in matches:
        if child.name == "Archive":
            return child
    return matches[0] if matches else None


# The two Data subfolders that must never hold an archive folder, compared
# in any capitals.
_NO_ARCHIVE_INSIDE = ("original", "stata")
# The first sentence of every refusal and notice about a misplaced archive.
ARCHIVE_RULE = "Archive folders belong directly in Data."


def _find_misplaced_archive(root: Path,
                            folder: Path) -> tuple[Path, Path] | None:
    """The misplaced archive that holds ``folder`` and its Data folder.

    The answer is None, or the pair (archive, data). ``archive`` is the
    misplaced archive folder, and ``data`` is the Data folder whose
    Original or Stata folder holds it. _misplaced_data_archive states the
    rule. The path is read from left to right, and the first Data folder
    that is followed by Archive, Original or Stata decides.
    """
    root = Path(root)
    try:
        rel = Path(folder).relative_to(root)
    except ValueError:
        return None
    names = [root.name, *rel.parts]
    for i in range(len(names) - 1):
        if names[i].casefold() != "data":
            continue
        below = names[i + 1].casefold()
        if below == "archive":
            return None
        if below not in _NO_ARCHIVE_INSIDE:
            continue
        for j in range(i + 2, len(names)):
            if names[j].casefold() == "archive":
                data = root if i == 0 else root.joinpath(*names[1:i + 1])
                return root.joinpath(*names[1:j + 1]), data
        return None
    return None


def _misplaced_data_archive(root: Path, folder: Path) -> Path | None:
    """The misplaced data archive that holds ``folder``, or None.

    The rule: the only data archive is Data/Archive, directly inside Data
    of the master folder. A folder named archive in any capitals at any
    depth below Data/Original or Data/Stata is misplaced, in the master
    folder and in the harmonized folder. Data/Stata/archive and
    Data/Stata/2022/archive are both misplaced. ``folder`` counts when it
    is such a folder or lies at any depth below one. The answer is the
    outermost such archive folder, below ``root``. The folder names decide,
    wherever the Data folder sits below ``root``, because the chat can be
    rooted at a master folder, at the survey folder, or at a folder of many
    surveys.

    The reason: a misplaced archive is not treated as an archive. The
    label steps read its files as part of the current delivery, except a
    Data/Archive nested below Data/Original or Data/Stata, which
    label_sources.is_archived already skips. The
    data check skips it only because it skips every subfolder. A file that
    a tool puts there stays in the run. So the file verbs of the chat
    refuse a place inside one: rename_file, move_file, create_folder,
    convert_document, split_pdf, merge_pdfs, and convert_nesstar_to_dta
    through the chat dispatch. run_stata cannot be refused by path before
    it runs, so it only names such files after the run. The person moves
    such files to Data/Archive. Only the place that receives the file is
    tested, so a move OUT of a misplaced archive is allowed.

    Pass the folder that receives a file, or the folder to create. Do not
    pass the file itself, because a file named archive is not a folder.
    Names are compared in any capitals, because Windows NTFS and default
    macOS APFS treat Stata and stata as one folder. ``root`` itself can be
    the Data folder. A place below a real Data/Archive is never misplaced,
    because a retired delivery copied there keeps its own layout. That
    exemption holds only when the Data/Archive comes first in the path. A
    Data/Archive below Data/Original or Data/Stata, such as
    Data/Stata/<master>/Data/Archive, is itself misplaced. A place outside
    ``root`` is never misplaced; _inside refuses it first.
    """
    found = _find_misplaced_archive(root, folder)
    return found[0] if found else None


def _data_archive_home(misplaced: Path, data: Path | None = None) -> str:
    """The convention place for the files of a misplaced archive.

    The answer is <master>/Data/Archive, where <master> is the folder that
    holds ``data``, the Data folder above ``misplaced``. Pass ``data`` from
    _find_misplaced_archive. Without it, ``misplaced`` must sit directly in
    Data/Original or Data/Stata. A harmonized folder answers with its
    master folder's name, because Data/Archive belongs to the master
    folder only.
    """
    if data is None:
        data = misplaced.parent.parent
    holder = data.parent.name
    harmonized = _HARMONIZED_SUFFIX.search(holder)
    if harmonized and _MASTER_OR_HARMONIZED.fullmatch(holder):
        holder = holder[:harmonized.start()]
    return f"{holder}/Data/Archive" if holder else "Data/Archive"


def _load_docreview():
    """The doc-review modules the run_doc_check pre-count needs.

    Imported late for the same reason as _load_doc_check: the chat runs
    without docreview on a machine that only has the data half. None
    means the modules are not there, and the caller says so plainly.
    """
    try:
        docreview = str(Path(__file__).resolve().parent.parent / "docreview")
        if docreview not in sys.path:
            sys.path.insert(0, docreview)
        import classifier_config  # noqa: PLC0415
        import contracts  # noqa: PLC0415
        import intake  # noqa: PLC0415
        import readability  # noqa: PLC0415
        import response_provider  # noqa: PLC0415
        import run_read_path  # noqa: PLC0415

        return {
            "classifier_config": classifier_config,
            "contracts": contracts,
            "intake": intake,
            "readability": readability,
            "response_provider": response_provider,
            "run_read_path": run_read_path,
        }
    except Exception:
        return None


def _load_survey_board():
    """The portfolio board module, or None when it is not there.

    survey_board.py is a sibling module that is shipped separately. A
    machine without it still gets a working chat, and the survey_board
    tool says plainly that the board is not available.
    """
    try:
        import survey_board  # noqa: PLC0415

        return survey_board
    except Exception:
        return None


def _load_interpret_datasets():
    """The interpretation module, or None when it is not there.

    Imported late and guardedly, like the doc-review loaders: the
    module lives in Codes/relationships and ships beside this one. A
    chat on a machine without it still works, and the verb then says
    so plainly.
    """
    try:
        relationships = str(Path(__file__).resolve().parent.parent
                            / "relationships")
        if relationships not in sys.path:
            sys.path.insert(0, relationships)
        import interpret_datasets  # noqa: PLC0415

        return interpret_datasets
    except Exception:
        return None


def _load_dataset_relationships():
    """The static relationships module, or None when it is not there."""
    try:
        relationships = str(Path(__file__).resolve().parent.parent
                            / "relationships")
        if relationships not in sys.path:
            sys.path.insert(0, relationships)
        import dataset_relationships  # noqa: PLC0415

        return dataset_relationships
    except Exception:
        return None


def _measure_with_static_check(stata_dir: Path, hypotheses: list[dict]):
    """Measure the hypotheses with dataset_relationships.analyze.

    Returns the report dict, or None when the module is not there. The
    static check reads the named key columns and applies its native
    bars; nothing here trusts the model's own claims.
    """
    module = _load_dataset_relationships()
    if module is None:
        return None
    return module.analyze(Path(stata_dir), hypotheses=hypotheses)


def _model_backend() -> str | None:
    """Which model backend this machine can reach, or None.

    The same order run_readiness.detect_model_backend uses: the bank
    gateway wins when both are available, because at the bank the
    gateway is the allowed path and the personal key is the exception.
    """
    if gld_settings.get("WB_TEAM_NAME"):
        return "wb_gateway"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return None


def _load_dataset_profile():
    if str(_DATACHECK_DIR) not in sys.path:
        sys.path.insert(0, str(_DATACHECK_DIR))
    import dataset_profile  # noqa: PLC0415 - lazy so the chat runs without pandas

    return dataset_profile


def _read_frame(target: Path, columns: list[str] | None = None, nrows: int | None = None):
    """Read one dataset into a DataFrame, bounded where the format allows.

    A small reader of its own on purpose: dataset_profile's readers are
    internal to the comparison engine, and tabulate/preview need column and
    row bounds the engine never wants.
    """
    import pandas as pd  # noqa: PLC0415

    ext = target.suffix.lower()
    if ext == ".dta":
        if nrows is not None:
            try:
                with pd.read_stata(target, columns=columns,
                                   chunksize=max(1, nrows)) as reader:
                    return next(iter(reader)).head(max(0, nrows))
            except StopIteration:
                # a valid zero-row file yields no chunk at all
                return pd.read_stata(target, columns=columns)
        return pd.read_stata(target, columns=columns)
    if ext == ".sav":
        try:
            import pyreadstat  # noqa: PLC0415 - bounds the read at the source

            kwargs = {}
            if columns:
                kwargs["usecols"] = list(columns)
            if nrows is not None:
                kwargs["row_limit"] = max(1, nrows)
            frame, _ = pyreadstat.read_sav(str(target), **kwargs)
        except ImportError:
            frame = pd.read_spss(target)  # unbounded fallback
    elif ext in {".csv", ".txt"}:
        frame = pd.read_csv(target, usecols=columns, nrows=nrows)
    elif ext in {".tsv", ".tab"}:
        frame = pd.read_csv(target, sep="\t", usecols=columns, nrows=nrows)
    elif ext in {".xlsx", ".xls"}:
        frame = pd.read_excel(target, usecols=columns, nrows=nrows)
    else:
        raise ValueError(f"no reader for {ext!r}")
    if columns:
        keep = [c for c in frame.columns if c in set(columns)]
        # An empty keep means the requested column does not exist. Hand back
        # the unfiltered frame so the caller can name the REAL columns
        # instead of reporting "Columns: []".
        if keep:
            frame = frame[keep]
    if nrows is not None:
        frame = frame.head(nrows)
    return frame


def _page_range(spec: str, total: int) -> tuple[int, int, int] | None:
    """(first, last, asked_last), 1-based inclusive, from "7" or "3-9".

    With no spec the first MAX_PDF_PAGES pages are read, as before. A spec
    is clamped to the document and to MAX_PDF_PAGES pages per call, so one
    call can never pull a whole long PDF into the conversation. asked_last
    is the last page the spec named, so the caller can say when the range
    was cut. None means the spec could not be read at all.
    """
    spec = str(spec or "").strip()
    if not spec:
        last = min(total, MAX_PDF_PAGES)
        return 1, last, last
    match = re.fullmatch(r"(\d+)\s*(?:-\s*(\d+))?", spec)
    if not match:
        return None
    first = int(match.group(1))
    asked_last = int(match.group(2) or first)
    if first < 1 or asked_last < first or first > total:
        return None
    return first, min(asked_last, total, first + MAX_PDF_PAGES - 1), asked_last


def _page_numbers(spec: str, total: int) -> list[int] | None:
    """The 1-based pages a spec names, in order, each one once.

    "88-131", "5" and "1,4,9-12" are all accepted. None means the spec could
    not be read or names a page the document does not have. Unlike
    _page_range this puts no ceiling on the count: it writes a file rather
    than pulling text into the conversation, so the only limit is the
    document itself.
    """
    spec = str(spec or "").strip()
    if not spec:
        return None
    out: list[int] = []
    for piece in spec.split(","):
        match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+))?\s*", piece)
        if not match:
            return None
        first = int(match.group(1))
        last = int(match.group(2) or first)
        if first < 1 or last < first or last > total:
            return None
        out.extend(n for n in range(first, last + 1) if n not in out)
    return out or None


def _spell_pages(numbers: list[int]) -> str:
    """A page list as ranges: [1,2,3,7] becomes "1-3, 7"."""
    if not numbers:
        return "none"
    parts, start, prev = [], numbers[0], numbers[0]
    for n in numbers[1:] + [None]:
        if n == prev + 1:
            prev = n
            continue
        parts.append(str(start) if start == prev else f"{start}-{prev}")
        start = prev = n
    return ", ".join(parts)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _plain(text: str) -> str:
    """The NFKC form of a name, case-folded.

    A folder called Data can be written with fullwidth letters, and a
    name that looks the same to a person must answer the same way. NFKC
    maps the lookalike forms onto the plain letters before the compare.
    """
    return unicodedata.normalize("NFKC", str(text)).casefold()


def _data_rule_note(rel: str) -> str:
    """Why inspect_file must answer this path in metadata mode, or "".

    The answer is the reason sentence for a survey data file, and the
    empty string for anything else. The rule has two halves here: the
    file sits under a Data folder, or the file carries a data extension.
    Both read the path. _answer_rule_note reads the answer and holds the
    third half. The reason goes into the answer, so the model can say why
    it saw no content and does not ask again in another mode.
    """
    parts = [part for part in str(rel).replace("\\", "/").split("/")
             if part not in ("", ".")]
    if any(_plain(part).rstrip(". ") == INSPECT_DATA_DIRNAME
           for part in parts[:-1]):
        return ("This file sits under a Data folder, so the tool answered "
                "in metadata mode and returned no content, whatever mode "
                "the call asked for. Survey data values stay on this "
                "computer.")
    # The name is normalized BEFORE the suffix is taken, and a trailing
    # dot or space is removed. "wages.dta." and a fullwidth full stop are
    # the same file to Windows and to a reader, so they answer the same.
    suffix = Path(_plain(parts[-1]).rstrip(". ")).suffix if parts else ""
    if suffix in INSPECT_DATA_EXTENSIONS:
        return (f"The extension {suffix} is a survey data format, so the "
                "tool answered in metadata mode and returned no content, "
                "whatever mode the call asked for. Survey data values stay "
                "on this computer.")
    return ""


def _answer_rule_note(result: dict) -> str:
    """Why the ANSWER must carry no content, or "".

    The path the model wrote does not say what the tool read. A link in
    Doc can point at a dataset under Data, and a dataset can carry a name
    that hides it. This check runs on the answer file_inspect gives back,
    which already holds the real path behind a link and the type the
    first bytes show. Nothing here reads the file again.

    The link check runs first, because it names the folder the file
    really sits in. The byte check then catches a dataset whose name and
    whose folder both say nothing, which is the case the extension half
    and the folder half cannot see.
    """
    target = result.get("link_target_full") or result.get("link_target") or ""
    if target:
        note = _data_rule_note(str(target))
        if note:
            shown = result.get("link_target") or target
            return f"This file is a link to {shown}. {note}"
    kind = str(result.get("content_kind") or "")
    detected = str(result.get("detected_type") or "")
    if kind != "text" and detected not in INSPECT_DOCUMENT_TYPES:
        signature = result.get("signature") or detected or "an unnamed format"
        return (f"The bytes of this file are {signature}, which is not text "
                "and is not a document format this pipeline reads. A binary "
                "file can hold survey data under any name, so the tool "
                "answered in metadata mode and returned no content, whatever "
                "mode the call asked for and whatever the name says. Survey "
                "data values stay on this computer. The type, the size and "
                "the checksum above still identify the file.")
    return ""


def _whole_number(value, default: int):
    """A whole number from a model argument, or the value untouched.

    None and an empty string mean the default. A model sends a number as
    a string often enough to be worth converting here. Anything else goes
    on untouched, so file_inspect gives its own refusal for it.
    """
    if value is None or value == "":
        return default
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return value
    return value


def _write_json_atomic(path: Path, value: dict) -> None:
    """Write JSON through a temporary file and one rename.

    A crash in the middle of a plain write leaves a truncated file.
    The rename is one step, so a reader sees the old content or the
    new content, never a half-written file. The screen side writes
    waivers.json the same way through vendored.atomic_json.
    """
    handle = tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="\n", dir=path.parent,
        prefix=f".{path.name}.", suffix=".tmp", delete=False,
    )
    temporary = Path(handle.name)
    try:
        with handle:
            handle.write(json.dumps(value, indent=2))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


class SurveyTools:
    """The tool set for one survey folder. Construct once per chat session."""

    def __init__(self, survey_root: Path, metadata_dir: Path | None = None,
                 docs_dir: Path | None = None,
                 doc_dir: Path | None = None) -> None:
        self.root = Path(survey_root).resolve()
        self._logs: dict[str, object] = {}
        if not self.root.is_dir():
            raise NotADirectoryError(f"not a folder: {self.root}")
        # These are caller-supplied report roots, including prep's temporary
        # Windows drive. Preserve that spelling for I/O; model-supplied
        # survey paths still pass the canonical confinement check in _inside.
        self.metadata_dir = Path(metadata_dir).absolute() if metadata_dir else None
        self.docs_dir = Path(docs_dir).absolute() if docs_dir else None
        # The Doc folder the pipeline run actually used, when the caller
        # names it. _doc_dir() guesses otherwise, and a container with a
        # stray Doc of its own would make the guess act on the wrong one.
        self.doc_dir = Path(doc_dir).resolve() if doc_dir else None
        self._sha_cache: dict[tuple, str] = {}

    # -- confinement ------------------------------------------------------
    def _inside(self, raw: str) -> Path:
        """Resolve a model-supplied path and refuse anything outside the survey.

        Relative paths resolve against the survey root. The check runs on the
        RESOLVED path, so a symlink pointing out of the folder is refused too.
        """
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        resolved = candidate.resolve()
        if resolved != self.root and self.root not in resolved.parents:
            raise PermissionError(
                f"{raw!r} is outside the survey folder. This chat can only "
                f"open files under {self.root}."
            )
        return resolved

    # -- tools ------------------------------------------------------------
    def list_files(self, subfolder: str = ".") -> str:
        """Names and sizes under one subfolder, two levels deep at most.

        The walk itself is pruned to two levels (rglob would materialise a
        whole deep tree before any cap could bite), hidden folders hide their
        contents too, and a symlink whose target resolves outside the survey
        is skipped rather than described.
        """
        folder = self._inside(subfolder)
        if not folder.is_dir():
            return f"{subfolder!r} is not a folder in this survey."

        def two_levels(root: Path):
            for child in sorted(root.iterdir()):
                yield child
                if child.is_dir() and not child.is_symlink():
                    yield from sorted(child.iterdir())

        rows = []
        for child in two_levels(folder):
            rel = child.relative_to(folder)
            if any(part.startswith(".") for part in rel.parts):
                continue
            if child.is_symlink():
                resolved = child.resolve()
                if resolved != self.root and self.root not in resolved.parents:
                    continue
            if child.is_file():
                rows.append(f"{rel}  ({child.stat().st_size:,} bytes)")
            elif child.is_dir():
                rows.append(f"{rel}{'/'}")
            if len(rows) >= MAX_LIST_ENTRIES:
                rows.append(f"... capped at {MAX_LIST_ENTRIES} entries")
                break
        return "\n".join(rows) or "(empty)"

    def profile_dataset(self, path: str) -> str:
        """Open one dataset and return its profile: rows, columns, summaries.

        This is the same reduction data-check uses, so the numbers here match
        the report. Reading a big file takes a moment; nothing is modified.
        """
        target = self._inside(path)
        if not target.is_file():
            return f"{path!r} is not a file in this survey."
        if target.suffix.lower() not in DATA_EXTENSIONS:
            return (f"{path!r} does not look like a dataset "
                    f"(known: {sorted(DATA_EXTENSIONS)}).")
        dp = _load_dataset_profile()
        profiles = dp.profile_file(target)
        out = []
        for prof in profiles:
            entry: dict = {
                "file": str(target.relative_to(self.root)),
                "sheet": prof.sheet,
                "read_ok": prof.read_ok,
                "rows": prof.n_rows,
                "columns": prof.n_cols,
            }
            if not prof.read_ok:
                entry["error"] = prof.error
            else:
                entry["column_profiles"] = [
                    {
                        "name": c.name,
                        "kind": c.kind,
                        "missing": c.n_missing,
                        "mean": c.mean,
                        "median": c.median,
                        "min": c.vmin,
                        "max": c.vmax,
                        "distinct": c.n_distinct,
                    }
                    for c in prof.columns[:60]
                ]
                if len(prof.columns) > 60:
                    entry["columns_not_shown"] = len(prof.columns) - 60
            out.append(entry)
        return _capped(json.dumps(out, indent=2, default=str))

    def compare_datasets(self, path_a: str, path_b: str) -> str:
        """Compare two datasets with data-check's own six-criteria engine."""
        a, b = self._inside(path_a), self._inside(path_b)
        for raw, target in ((path_a, a), (path_b, b)):
            if not target.is_file():
                return f"{raw!r} is not a file in this survey."
        dp = _load_dataset_profile()
        prof_a, prof_b = dp.profile_file(a), dp.profile_file(b)
        if not prof_a or not prof_b:
            return "one of the files produced no profile at all."
        results = []
        for pa in prof_a:
            for pb in prof_b:
                cmp = dp.compare_profiles(pa, pb)
                results.append({
                    "a": str(a.relative_to(self.root)) + (f" [{pa.sheet}]" if pa.sheet else ""),
                    "b": str(b.relative_to(self.root)) + (f" [{pb.sheet}]" if pb.sheet else ""),
                    "verdict": cmp.verdict,
                    "hard_reasons": cmp.hard_reasons,
                    "weak_reasons": cmp.weak_reasons,
                    "notes": cmp.notes,
                })
        return _capped(json.dumps(results, indent=2, default=str))

    def read_document(self, path: str, pages: str = "") -> str:
        """Extract the text of one document: PDF, Word, or another text format.

        PDFs are read with pypdf: the first pages by default, or the pages
        named in ``pages`` ("7" or "3-9"), at most MAX_PDF_PAGES per call.
        Every page is marked with its number, so a fact can be cited by
        page. A scanned PDF with no text layer honestly returns almost
        nothing rather than invented content.

        .txt, .csv, .tsv, .md, .log and .json show their raw text. The
        other formats in readability.READER_EXTENSIONS, such as a DDI .xml
        codebook, a .pptx or a .sps file, are read by doc_readers. Every
        piece of text starts with its location, such as an XML path or a
        slide number. A file that does not read gives its status and the
        reason. A .doc or a .ppt gives the reason and points to
        convert_document.
        """
        target = self._inside(path)
        if not target.is_file():
            return f"{path!r} is not a file in this survey."
        ext = target.suffix.lower()
        try:
            if ext == ".pdf":
                from pypdf import PdfReader  # noqa: PLC0415

                reader = PdfReader(str(target))
                total = len(reader.pages)
                if total == 0:
                    return f"{path!r} is a PDF with no pages."
                span = _page_range(pages, total)
                if span is None:
                    return (f"pages must look like 7 or 3-9, within 1-{total}; "
                            f"got {pages!r}.")
                first, last, asked_last = span
                chosen = reader.pages[first - 1:last]
                extracted = [page.extract_text() or "" for page in chosen]
                if not any(piece.strip() for piece in extracted):
                    # Checked before the header and page markers are added,
                    # or the markers alone would count as text.
                    return (f"{path!r} opened, but pages {first}-{last} hold no "
                            "extractable text. A scanned PDF has no text "
                            "layer; say so rather than guessing.")
                text = "\n\n".join(
                    f"[page {first + index}]\n" + piece
                    for index, piece in enumerate(extracted))
                header = f"[{total} pages; showing pages {first}-{last}"
                if last < min(asked_last, total):
                    header += (f"; you asked for {first}-{asked_last}, and a "
                               f"call shows at most {MAX_PDF_PAGES} pages")
                if last < total:
                    header += "; ask for a page range to read further"
                body = header + "]\n" + text
            elif ext == ".docx":
                import docx  # noqa: PLC0415

                document = docx.Document(str(target))
                body = "\n".join(p.text for p in document.paragraphs)
            elif ext in _RAW_TEXT_EXTENSIONS:
                # Bound the READ, not just the reply: a multi-gigabyte log
                # must not be pulled into memory to be thrown away.
                with target.open("rb") as handle:
                    raw = handle.read(MAX_TEXT_CHARS * 4)
                    truncated_read = bool(handle.read(1))
                body = raw.decode("utf-8", errors="replace")
                if truncated_read:
                    body += "\n[file continues beyond the read cap]"
            elif ext in _LOCATED_EXTENSIONS:
                readable, body = _located_document(target, path)
                if not readable:
                    return body
            else:
                return (f"no reader for {ext!r}. This tool opens .pdf, .docx, "
                        f"{', '.join(sorted(_RAW_TEXT_EXTENSIONS | _LOCATED_EXTENSIONS))}.")
        except Exception as exc:
            return f"could not read {path!r}: {type(exc).__name__}: {exc}"
        if not body.strip():
            return (f"{path!r} opened but held no extractable text. A scanned "
                    "PDF has no text layer; say so rather than guessing.")
        return _capped(f'<document name="{target.name}">\n{body}\n</document>')

    def log_proposal(self, title: str, proposal: str) -> str:
        """Append one proposal to chat_proposals.md in the metadata folder.

        This is the single write this tool set can perform: an append to one
        named file, so review proposals survive the chat session. It never
        overwrites and it cannot touch any other file.
        """
        if self.metadata_dir is None:
            return ("no metadata folder was given, so proposals cannot be "
                    "logged this session. State the proposal in the answer "
                    "instead.")
        title = " ".join(str(title).split())[:120]
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        # Blockquote every body line so a proposal cannot forge entry-level
        # structure in the log, and cap it so one call cannot flood the file.
        capped = str(proposal)[:MAX_PROPOSAL_CHARS]
        body = "\n".join("> " + line for line in capped.splitlines()).strip()
        body = body or "> (empty proposal)"
        entry = f"\n## {title}\n\n- proposed by the readiness chat, {stamp}\n\n{body}\n"
        path = self.metadata_dir / PROPOSALS_FILENAME
        with path.open("a", encoding="utf-8") as handle:
            if handle.tell() == 0:
                handle.write("# Proposals from the readiness chat\n\n"
                             "Each entry is a proposal for a person to act "
                             "on. Nothing here has been executed.\n")
            handle.write(entry)
        return f"logged to {PROPOSALS_FILENAME} as {title!r}. A person decides."

    # -- the review-loop tools --------------------------------------------
    def _waivers_path(self) -> Path | None:
        return self.metadata_dir / WAIVERS_FILENAME if self.metadata_dir else None

    def _load_waivers_or_error(self) -> tuple[list[dict], str | None]:
        """The waivers plus an error string when the file is unusable.

        A corrupt waivers.json must never read as "no waivers": it holds
        human decisions, and treating it as empty would let the next waive()
        overwrite it and silently destroy them.
        """
        path = self._waivers_path()
        if path is None or not path.exists():
            return [], None
        try:
            blob = json.loads(path.read_text())
        except ValueError as exc:
            return [], f"waivers.json is corrupt ({exc}); fix or remove it by hand"
        if not isinstance(blob, dict) or not isinstance(blob.get("waivers"), list):
            return [], "waivers.json does not hold a {\"waivers\": [...]} object"
        return list(blob["waivers"]), None

    def load_waivers(self) -> list[dict]:
        waivers, _ = self._load_waivers_or_error()
        return waivers

    def waiver_status(self, entry: dict) -> str:
        """"active" while the waived file still matches its fingerprint.

        A waiver bound to content cannot outlive the file it describes: ship a
        corrected file and the waiver voids itself instead of silencing a
        finding about data nobody has looked at.
        """
        try:
            raw = str(entry.get("target", ""))
            target = self._inside(raw)
            if not target.is_file():
                # The target is stored relative to the folder that holds
                # Doc; a container-rooted chat must look one level down.
                for child in sorted(self.root.iterdir()):
                    if (child.is_dir()
                            and _MASTER_OR_HARMONIZED.fullmatch(child.name)
                            and (child / raw).is_file()):
                        target = self._inside(f"{child.name}/{raw}")
                        break
        except (PermissionError, OSError):
            return "void (target unusable)"
        if not target.is_file():
            return "void (file is gone)"
        stat = target.stat()
        key = (str(target), stat.st_mtime_ns, stat.st_size)
        digest = self._sha_cache.get(key)
        if digest is None:
            digest = _sha256(target)
            self._sha_cache[key] = digest
        if digest != entry.get("sha256"):
            return "void (file changed since the waiver)"
        return "active"

    def waive(self, target: str, reason: str, confirm=input) -> str:
        """Record "a person looked at this file's finding; not relevant".

        The one gated verb: it asks the person at the keyboard to type yes
        before anything is written. The waiver is bound to the file's sha256,
        and read back by assess_readiness, read_proposals, and the waivers
        section of list_problems.
        """
        path = self._waivers_path()
        if path is None:
            return "no metadata folder was given, so waivers cannot be recorded."
        resolved = self._inside(target)
        if not resolved.is_file():
            return f"{target!r} is not a file in this survey; a waiver binds to a file."
        # Strip control characters: an ANSI escape smuggled into the reason
        # (or a hostile filename) could rewrite the already-printed prompt on
        # a real terminal, so the human would confirm something they never
        # saw. Only printable characters reach print() or the record.
        reason = " ".join(str(reason).split())
        reason = "".join(ch for ch in reason if ch.isprintable())[:500]
        if not reason:
            return "a waiver needs a reason; give one."
        rel = str(resolved.relative_to(self.root))
        shown_rel = "".join(ch for ch in rel if ch.isprintable())
        _, store_error = self._load_waivers_or_error()
        if store_error:
            return f"refusing to write: {store_error}."
        ui.confirm_panel("waive", [
            f"The chat proposes to WAIVE findings about {shown_rel}:",
            f"  reason: {reason}",
        ])
        answer = confirm("  Type yes to record this waiver: ").strip().lower()
        if not ui.is_yes(answer):
            self._record_decline(f"waive findings about {rel}", rel)
            return "the person at the keyboard did not confirm; nothing was recorded."
        # The prompt can wait for minutes, and another writer (the
        # doc-check screen, a second chat) can record a waiver in that
        # window. The store is read again at write time, so a decision
        # recorded while the prompt waited is kept. A store that became
        # corrupt in the same window still refuses the write.
        waivers, store_error = self._load_waivers_or_error()
        if store_error:
            return f"refusing to write: {store_error}."
        # Stored relative to the folder that HOLDS Doc, not to the chat
        # root: doc_check.load_waivers resolves targets against the
        # master folder, and a container-rooted chat writing the longer
        # path would record a waiver the screen can never match.
        waivers.append({
            "target": self._under_survey(rel),
            "sha256": _sha256(resolved),
            "reason": reason,
            "recorded_via": "readiness chat",
            "recorded_on": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        })
        _write_json_atomic(path, {"waivers": waivers})
        log = self._run_log(rel)
        if log is not None:
            log.record("waived", actor="person via chat", file=rel,
                       why=reason, sha256=waivers[-1]["sha256"])
        return f"waiver recorded for {rel}. It voids itself if the file changes."

    def _waiver_store_target(self, raw: str) -> str:
        """The waiver-store form of a model-supplied target path.

        The store keeps targets relative to the folder that holds Doc
        (see waive). A chat can be rooted at that folder or at the
        container above it, so the given path is normalized the same way
        before it is compared with the stored strings.
        """
        raw = str(raw).replace("\\", "/").strip().strip("/")
        try:
            resolved = self._inside(raw)
            rel = str(resolved.relative_to(self.root)).replace("\\", "/")
            return self._under_survey(rel)
        except (PermissionError, OSError):
            # A path that does not resolve inside the survey can still
            # match a stored string. Matching is a read; nothing acts on
            # the raw path itself.
            return self._under_survey(raw)

    def revoke_waiver(self, target: str, confirm=input) -> str:
        """Remove the ACTIVE waiver for one file, after a typed yes.

        The entry is REMOVED, not marked revoked, and that choice is
        load-bearing. Three readers decide activeness on their own:
        doc_check.load_waivers, this module's waiver_status, and
        assess_readiness. A "revoked" flag would silence a finding until
        every one of them learns the flag. An entry that is gone is
        inactive to every reader, current and future.

        EVERY active entry for the target is removed, not the first one
        found. The store can hold duplicates for one file, and the
        readers build {name: reason} dicts that overwrite by name, so
        one surviving duplicate would keep the finding silenced.
        """
        path = self._waivers_path()
        if path is None:
            return "no metadata folder was given, so waivers cannot be revoked."
        waivers, store_error = self._load_waivers_or_error()
        if store_error:
            return f"refusing to write: {store_error}."
        wanted = self._waiver_store_target(target)
        matches = [e for e in waivers
                   if str(e.get("target") or "") == wanted]
        if not matches:
            # A bare file name is accepted when it names exactly one
            # stored target. Two targets sharing the name is ambiguous,
            # and a guess here removes a decision the person never named.
            name = Path(wanted).name
            named = sorted({str(e.get("target") or "") for e in waivers
                            if Path(str(e.get("target") or "")).name == name})
            if len(named) > 1:
                return ("several waived files share that name: "
                        + ", ".join(named) + ". Give the full target path.")
            if named:
                wanted = named[0]
                matches = [e for e in waivers
                           if str(e.get("target") or "") == wanted]
        if not matches:
            targets = sorted({str(e.get("target") or "") for e in waivers})
            tail = (" Recorded waivers: " + ", ".join(targets) + "."
                    if targets else " No waivers are recorded.")
            return f"no waiver is recorded for {wanted!r}.{tail}"
        active = [e for e in matches if self.waiver_status(e) == "active"]
        if not active:
            status = self.waiver_status(matches[-1])
            return (f"the waiver for {wanted} is already {status}. It "
                    "silences nothing, so there is nothing to revoke.")
        shown = "".join(ch for ch in wanted if ch.isprintable())
        lines = [f"The chat proposes to REVOKE the waiver for {shown}:"]
        for entry in active:
            reason = " ".join(str(entry.get("reason")
                                  or "no reason recorded").split())
            reason = "".join(ch for ch in reason if ch.isprintable())
            lines.append(f"  waived on "
                         f"{entry.get('recorded_on', 'an unknown date')}: "
                         f"{reason}")
        if len(active) > 1:
            lines.append(f"  {len(active)} recorded entries name this "
                         "file; all of them are removed together.")
        lines.append("The finding it silenced returns on the next run.")
        ui.confirm_panel("revoke waiver", lines)
        answer = confirm("  Type yes to revoke this waiver: ").strip().lower()
        if not ui.is_yes(answer):
            self._record_decline(f"revoke the waiver for {wanted}", wanted)
            return "the person at the keyboard did not confirm; nothing changed."
        # The prompt can wait for minutes, and another writer can change
        # the store in that window. The store is read again at write
        # time, the rule waive() keeps: an entry recorded meanwhile
        # survives, and a store that became corrupt refuses the write.
        waivers, store_error = self._load_waivers_or_error()
        if store_error:
            return f"refusing to write: {store_error}."
        keep, removed = [], []
        for entry in waivers:
            if (str(entry.get("target") or "") == wanted
                    and self.waiver_status(entry) == "active"):
                removed.append(entry)
            else:
                keep.append(entry)
        if not removed:
            return (f"no active waiver for {wanted} was in the store at "
                    "write time; nothing changed.")
        _write_json_atomic(path, {"waivers": keep})
        reasons: list[str] = []
        for entry in removed:
            reason = str(entry.get("reason") or "no reason recorded")
            if reason not in reasons:
                reasons.append(reason)
        log = self._run_log(wanted)
        if log is not None:
            log.record("waiver_revoked", actor="person via chat",
                       file=wanted, why="; ".join(reasons),
                       revoked_on=datetime.now(timezone.utc)
                       .strftime("%Y-%m-%d %H:%M UTC"))
        word = "entry" if len(removed) == 1 else "entries"
        return (f"the waiver for {wanted} is revoked ({len(removed)} "
                f"recorded {word} removed). The finding it silenced "
                "returns on the next run.")

    def _survey_id(self) -> str:
        match = re.match(r"([A-Za-z]{3}_\d{4}_[A-Za-z0-9-]+)_V\d+",
                         self.root.name)
        return match.group(1) if match else self.root.name

    def _under_survey(self, rel: str) -> str:
        """The path with a leading master/harmonized folder cut off.

        A container-rooted chat sees "GEO_2024_LFS_V01_M/Data/x.dta"
        where a master-rooted one sees "Data/x.dta". Every rule that
        branches on the first segment (the log split, the Data caution,
        the waiver targets doc-check reads back) must judge the SAME
        path, whichever root the chat was given.
        """
        parts = str(rel).replace("\\", "/").split("/")
        if parts and _MASTER_OR_HARMONIZED.fullmatch(parts[0]):
            parts = parts[1:]
        return "/".join(parts)

    def _run_log(self, rel: str):
        """The run log a change at this path belongs to, or None.

        Data/ paths go to the data log, everything else to the doc log,
        the same split the pipeline itself uses. One RunLog per log per
        chat session, so every entry of the session shares a run id.
        """
        if self.metadata_dir is None:
            return None
        which = ("data" if self._under_survey(rel).startswith("Data/")
                 else "doc")
        try:
            if which not in self._logs:
                self._logs[which] = runlog.RunLog(self.metadata_dir, which,
                                                  self._survey_id())
            return self._logs[which]
        except Exception:
            return None

    def _record_decline(self, question: str, rel: str = "") -> None:
        """A typed no is a decision, and decisions are what the log keeps.

        The same shape the pipeline writes for its per-action declines,
        so History and the screen's declines note read both alike.
        """
        log = self._run_log(rel)
        if log is not None:
            log.record("consent", actor="person", outcome="declined",
                       answer="no", question=question[:120])

    def _record_change(self, action: str, source: str, target: str) -> None:
        """One file change, in BOTH memories.

        chat_changes.json is the chat's own receipt, named in every tool
        answer. The run log is the survey's memory: History.origin_of
        follows renames through it, missing_from_disk explains moves
        through it, and doc_log.md is the narrative a person reads.
        A change in only the receipt is invisible to all three.
        """
        log = self._run_log(target or source)
        if log is not None:
            actor = "person via chat"
            if action in ("rename", "move"):
                log.record("renamed" if action == "rename" else "moved",
                           actor=actor, **{"from": source, "to": target})
            elif action == "convert document":
                log.record("converted", actor=actor,
                           **{"from": source, "to": target})
            elif action == "archive original":
                log.record("archived", actor=actor,
                           file=Path(source).name,
                           to=str(Path(target).parent).replace("\\", "/"),
                           why="original of a converted document")
            elif action == "create folder":
                log.record("folder_created", actor=actor, path=target)
            elif action == "split pdf":
                log.record("split_pdf", actor=actor,
                           **{"from": source, "to": target})
            elif action == "merge pdfs":
                log.record("merged_pdfs", actor=actor,
                           **{"from": source, "to": target})
        self._record_receipt(action, source, target)

    def _archive_refusal(self, subject: str, folder: Path,
                         advice: str = "") -> str | None:
        """The refusal for a place inside a misplaced archive, or None.

        ``subject`` names the file or folder, and ``folder`` is the place
        that would receive it. _misplaced_data_archive holds the rule. The
        refusal comes before any question, so nothing is asked and nothing
        changes. ``advice`` replaces the sentence that names the convention
        place. It is a format string, and {home} in it becomes that place.
        """
        found = _find_misplaced_archive(self.root, folder)
        if found is None:
            return None
        misplaced, data = found
        home = _data_archive_home(misplaced, data)
        where = misplaced.relative_to(self.root).as_posix()
        shown = "".join(ch for ch in f"{subject} would land in {where}"
                        if ch.isprintable())
        tail = (advice.format(home=home) if advice
                else f"The convention place is {home}.")
        return f"refusing: {shown}. {ARCHIVE_RULE} {tail} Nothing changed."

    def _record_receipt(self, action: str, source: str, target: str) -> None:
        """Append one change to chat_changes.json, the chat's own receipt.

        A caller that already wrote its own run-log entry for the
        action uses this method alone. The run log then holds one
        entry per action, and the receipt still lists the change.
        """
        if self.metadata_dir is None:
            return
        path = self.metadata_dir / CHANGES_FILENAME
        try:
            blob = json.loads(path.read_text()) if path.exists() else {}
        except ValueError:
            blob = {"note": "previous log was corrupt; starting a new list"}
        changes = blob.get("changes", [])
        changes.append({
            "action": action, "from": source, "to": target,
            "at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        })
        blob["changes"] = changes
        path.write_text(json.dumps(blob, indent=2))

    def _gated_file_change(self, action: str, source_raw: str, target_raw: str,
                          confirm) -> str:
        """The shared gate for rename and move: confined, confirmed, recorded.

        Refuses the protected ReadMe, refuses to overwrite anything, prints
        exactly what will happen (control characters stripped), and acts only
        after the person at the keyboard types yes. It also refuses a
        destination inside a misplaced archive (see _misplaced_data_archive).
        Only the destination is tested, so a file can leave such a folder.
        A rename keeps the file in its folder, so a rename inside a
        misplaced archive is refused too.
        """
        source = self._inside(source_raw)
        target = self._inside(target_raw)
        if not source.is_file():
            return f"{source_raw!r} is not a file in this survey."
        subject = source.relative_to(self.root).as_posix()
        if action == "rename":
            subject += f", renamed to {target.name},"
        refusal = self._archive_refusal(subject, target.parent)
        if refusal:
            return refusal
        if source.name == PROTECTED_FILENAME or target.name == PROTECTED_FILENAME:
            return ("the provenance ReadMe is protected and is never renamed "
                    "or moved.")
        if target.exists():
            return (f"refusing: {str(target.relative_to(self.root))!r} already "
                    "exists, and nothing is ever overwritten.")
        if not target.parent.is_dir():
            return (f"refusing: the destination folder "
                    f"{str(target.parent.relative_to(self.root))!r} does not "
                    "exist. This tool moves files into existing folders only.")
        rel_from = str(source.relative_to(self.root))
        rel_to = str(target.relative_to(self.root))
        shown_from = "".join(ch for ch in rel_from if ch.isprintable())
        shown_to = "".join(ch for ch in rel_to if ch.isprintable())
        caution = ""
        if self._under_survey(rel_from).startswith("Data/"):
            caution = ("\n  CAUTION: this is inside the Data folder; re-run "
                       "data-check afterwards so the reports match the disk.")
        if self.metadata_dir is None:
            return _NO_LOG_HOME
        ui.confirm_panel(action, [
            f"The chat proposes to {action.upper()}:",
            f"  from: {shown_from}",
            f"  to  : {shown_to}{caution}",
        ])
        answer = confirm(f"  Type yes to {action} this file: ").strip().lower()
        if not ui.is_yes(answer):
            self._record_decline(f"{action} {rel_from} to {rel_to}", rel_to)
            return "the person at the keyboard did not confirm; nothing changed."
        if target.exists():  # re-checked at act time, same rule as filing.py
            return "refusing: the target appeared in the meantime; nothing changed."
        shutil.move(str(source), str(target))
        self._record_change(action, rel_from, rel_to)
        return (f"{action}d: {rel_from} -> {rel_to}. Recorded in "
                f"{CHANGES_FILENAME}.")

    def rename_file(self, path: str, new_name: str, confirm=input) -> str:
        """Rename one file in place, after a typed yes at the keyboard."""
        new_name = Path(str(new_name)).name  # a name, never a path
        if not new_name:
            return "give the new filename."
        source = self._inside(path)
        return self._gated_file_change(
            "rename", path, str(source.parent / new_name), confirm
        )

    def move_file(self, path: str, destination: str, confirm=input) -> str:
        """Move one file into an existing survey folder, after a typed yes."""
        source = self._inside(path)
        dest_dir = self._inside(destination)
        if not dest_dir.is_dir():
            return f"{destination!r} is not a folder in this survey."
        return self._gated_file_change(
            "move", path, str(dest_dir / source.name), confirm
        )

    def file_hash(self, path: str, algorithm: str = "sha256") -> str:
        """The checksum of one file. Read-only.

        The same answer PowerShell's Get-FileHash gives, so a person can
        check it by hand. What it is for: deciding whether two files that
        look alike really are the same before proposing to remove one, and
        proving a converted document came from the original.
        """
        algorithm = str(algorithm or "sha256").strip().lower().replace("-", "")
        if algorithm not in ("sha256", "sha1", "md5", "sha512"):
            return ("give one of sha256, sha1, md5, sha512. sha256 is the "
                    "default and is what Get-FileHash uses.")
        target = self._inside(path)
        if not target.is_file():
            return f"{path!r} is not a file in this survey."
        digest = hashlib.new(algorithm)
        try:
            with target.open("rb") as handle:
                for block in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(block)
        except OSError as exc:
            return f"{path!r} could not be read: {exc}"
        rel = target.relative_to(self.root)
        return (f"{algorithm.upper()} of {rel}: {digest.hexdigest()}\n"
                f"{target.stat().st_size} bytes")

    def _inspect_target(self, raw: str) -> str:
        """The path for file_inspect, relative to the survey root.

        An absolute path goes through _inside first, so a path outside the
        survey is refused with the sentence every other tool uses. A
        relative path goes on untouched, because file_inspect's own
        confined walk is the authority on a ".." component and on a link
        that leaves the survey, and it must see the path as written.
        """
        text = str(raw or "").strip()
        if not Path(text).is_absolute():
            return text
        resolved = self._inside(text)
        if resolved == self.root:
            return ""
        return resolved.relative_to(self.root).as_posix()

    def inspect_file(self, path: str, mode: str = "auto",
                     max_bytes: int = INSPECT_MAX_BYTES,
                     max_output_chars: int = INSPECT_MAX_OUTPUT_CHARS) -> str:
        """Say what one file in the survey really is. Read-only.

        The answer is JSON: the path relative to the survey, the size, the
        extension, the SHA-256, the type the bytes show, whether the
        content is text or binary, how many bytes the tool read, and a
        bounded view of the content. The modes are auto, text, hex,
        strings and metadata. The work happens in
        file_inspect.inspect_file, which opens the file for reading only,
        confines every path to the survey root, and refuses a traversal
        path, an escaping link, a FIFO and a device.

        What it is for: a file no reader opens, a name that may not match
        the content, and the question whether two files are the same.

        THE DATA RULE, in three halves. Two read the path: a file under a
        Data folder, in any capitals and at any depth, and a file with a
        survey data extension (INSPECT_DATA_EXTENSIONS). The third reads
        the answer, because a path lies: a link in Doc can point at a
        dataset under Data, and a .dta can be named .txt. The third half
        shows content only for a text file and for a binary file whose
        type is a document format this pipeline reads
        (INSPECT_DOCUMENT_TYPES). Every other binary is answered in
        metadata mode.

        The third half names what MAY show its content, and not what may
        not. A list of data formats is never complete: SAS7BDAT, Parquet,
        Feather, RDS and dBase hold survey values too, and a renamed one
        carries no extension and no folder to gate it. A gated answer
        gives the type, the size, the checksum and a note that says why,
        whatever mode the call asked for. Survey data values never leave
        this computer, and a hex or strings view of a dataset shows the
        values of real people. A document under Doc keeps every mode,
        because read_document already sends document text to the model.

        Nothing is written, and no question is asked.
        """
        mode = str(mode or "auto").strip().lower()
        if mode not in file_inspect.MODES:
            return (f"the mode must be one of {', '.join(file_inspect.MODES)}; "
                    f"got {mode!r}.")
        try:
            rel = self._inspect_target(path)
        except PermissionError as exc:
            return str(exc)
        note = _data_rule_note(rel)
        asked = mode
        if note:
            mode = "metadata"
        max_bytes = _whole_number(max_bytes, INSPECT_MAX_BYTES)
        max_output_chars = _whole_number(max_output_chars,
                                         INSPECT_MAX_OUTPUT_CHARS)
        if type(max_output_chars) is int:
            # The model cannot ask for more room than this tool has.
            max_output_chars = min(max_output_chars, INSPECT_MAX_OUTPUT_CHARS)
        try:
            result = file_inspect.inspect_file(
                self.root, rel, mode=mode, max_bytes=max_bytes,
                max_output_chars=max_output_chars)
        except file_inspect.InspectError as exc:
            return f"inspect_file refused {path!r}. {exc}"
        except OSError as exc:
            return f"inspect_file could not read {path!r}: {exc}"
        if not note:
            # The path the model wrote is not always the file the tool
            # read. Ask the answer itself, and when it says data, throw
            # this answer away and take the metadata answer instead.
            note = _answer_rule_note(result)
            if note:
                try:
                    result = file_inspect.inspect_file(
                        self.root, rel, mode="metadata", max_bytes=max_bytes,
                        max_output_chars=max_output_chars)
                except file_inspect.InspectError as exc:
                    return f"inspect_file refused {path!r}. {exc}"
                except OSError as exc:
                    return f"inspect_file could not read {path!r}: {exc}"
                # A metadata answer carries no content key. This drop is
                # the second lock: a content key that a later change adds
                # to metadata mode still cannot leave through this tool.
                for key in INSPECT_CONTENT_KEYS:
                    result.pop(key, None)
        if note:
            result["mode_requested"] = asked
            result.setdefault("notes", []).append(note)
        return _capped(json.dumps(result, ensure_ascii=False, default=str))

    def convert_document(self, path: str, confirm=input) -> str:
        """Convert one document the pipeline cannot read, after a typed yes.

        A .doc or .ppt, or a damaged .rtf, .odt or .xls, is unreadable
        to this pipeline, so it is reported as unreadable on every run
        and nobody can act on it. This makes the readable copy without
        leaving the chat. A valid .rtf or .odt reads since 2026-09-17, and
        this still converts one when a person asks.

        The original is KEPT and moved into Doc/Archive, which the GFFS
        contract names for exactly this. Nothing is deleted and nothing is
        overwritten: a target that already exists is refused, and so is an
        archive name already taken.

        Both actions are described in one box and bought with one yes,
        because a conversion whose original stays at the top of Doc would
        be reported unreadable again on the next run, so they are one
        piece of work rather than two.
        """
        source = self._inside(path)
        if not source.is_file():
            return f"{path!r} is not a file in this survey."
        doc_check = _load_doc_check()
        if doc_check is None:
            return "the document tools could not be loaded; nothing changed."
        target_ext = doc_check.CONVERTIBLE.get(source.suffix.lower())
        if target_ext is None:
            readable = ", ".join(sorted(doc_check.CONVERTIBLE))
            return (f"refusing: {source.suffix or 'that'} is not a format this "
                    f"converts. It converts {readable}.")
        target = source.with_suffix(target_ext)

        # The original archives into the Doc folder's own archive, the
        # one folder the GFFS contract names for this. A source inside
        # Doc/Questionnaires or Doc/Technical must not grow a nested
        # archive there, because the promotion holds a nested folder
        # forever.
        doc_dir = source.parent
        for ancestor in source.parents:
            if ancestor.name == "Doc":
                doc_dir = ancestor
                break
            if ancestor == self.root:
                break
        archive = doc_check.archive_dir(doc_dir)
        archived = archive / source.name
        rel = source.relative_to(self.root)
        # A source outside Doc archives beside itself. For a file at any
        # depth below Data/Original or Data/Stata, such as a corrupted .xls
        # in Data/Original/2024_delivery, that place is a misplaced archive.
        # A source already inside one would put the new copy there too.
        # Both are refused before anything else. This tool cannot put the
        # original into Data/Archive, so the refusal tells the person to do
        # the work by hand.
        refusal = (self._archive_refusal(
                       target.relative_to(self.root).as_posix(), target.parent)
                   or self._archive_refusal(
                       f"the original {rel.as_posix()}", archive,
                       advice=("This tool cannot keep the original there. "
                               "Save a readable copy by hand, and move the "
                               "original to {home}.")))
        if refusal:
            return refusal
        if target.exists():
            return (f"refusing: {target.name} already exists. Nothing is "
                    "overwritten; a person settles which copy to keep.")
        converter = doc_check.converter_for(source.suffix)
        if converter is None:
            return ("refusing: no converter for this format is installed "
                    "on this machine. Install LibreOffice, or save the "
                    f"file as {target_ext} by hand.")
        if self.metadata_dir is None:
            return _NO_LOG_HOME
        if archived.exists():
            # Refused BEFORE the ask: a typed yes is never spent on a
            # conversion that cannot happen. The refusal is recorded,
            # because a refusal with no record erases the attempt and
            # the reason together.
            log = self._run_log(str(rel))
            if log is not None:
                log.record("not_converted", outcome="refused",
                           actor="person via chat", file=source.name,
                           why=(f"{doc_check.ARCHIVE_DIRNAME}/"
                                f"{source.name} already exists"))
            return (f"refusing: {doc_check.ARCHIVE_DIRNAME}/{source.name} "
                    "already exists. Nothing changed.")
        ui.confirm_panel("convert this document", [
            f"CONVERT one document, using {converter[0]}:",
            f"  {rel}",
            f"  ==> {target.name}",
            "",
            f"The original is kept and MOVED into {doc_dir.name}/"
            f"{doc_check.ARCHIVE_DIRNAME}, which is created if it is not",
            "there. Nothing is deleted and nothing is overwritten.",
            "Yes, y or yeah all mean yes. Anything else means no, "
            "including Enter.",
        ])
        try:
            answer = confirm("  Type yes to convert it: ")
        except EOFError:
            # A run with no keyboard is a no, and a no is a decision
            # the log keeps.
            answer = ""
        if not ui.is_yes(answer):
            self._record_decline(f"convert {rel} to {target.name}", str(rel))
            return "the person at the keyboard did not confirm; nothing changed."

        failed = doc_check.convert_one(source, target, converter)
        if failed:
            log = self._run_log(str(rel))
            if log is not None:
                log.record("not_converted", outcome="failed",
                           actor="person via chat",
                           file=source.name, why=failed)
            return f"the converter failed: {failed}. Nothing changed."
        self._record_change("convert document", str(rel),
                            str(target.relative_to(self.root)))
        try:
            archive.mkdir(parents=True, exist_ok=True)
            source.replace(archived)
        except OSError as exc:
            log = self._run_log(str(rel))
            if log is not None:
                log.record("not_archived", outcome="failed",
                           actor="person via chat", file=source.name,
                           to=f"Doc/{doc_check.ARCHIVE_DIRNAME}", why=str(exc))
            return (f"converted: {target.name} is there. The original could "
                    f"not be archived ({exc}), so it is still beside it and "
                    "will be reported unreadable again.")
        self._record_change("archive original", str(rel),
                            str(archived.relative_to(self.root)))
        return (f"converted: {rel} became {target.name}. The original moved "
                f"to {doc_dir.name}/{doc_check.ARCHIVE_DIRNAME}/{source.name}. "
                f"Both recorded in {CHANGES_FILENAME}.")

    def create_folder(self, path: str, confirm=input) -> str:
        """Create one GLD folder inside the survey, after a typed yes.

        Only the folders the GFFS contract names, and only inside the
        survey. doc-check reports a missing Doc/Questionnaires as something
        that has to be created, and this is what creates it without anyone
        leaving the chat.

        A folder the contract does not name is refused. Creating one would
        make a place documents could be filed into that no check looks at,
        which is the drift the contract exists to stop.

        Data/Archive is refused inside a harmonized (_A_GLD) folder. The
        convention puts it in the master folder only, because the harmonized
        folder's Data holds outputs, not deliveries. Doc/Archive is allowed
        in both folders. A folder inside a misplaced archive, or the
        misplaced archive itself, is refused (see _misplaced_data_archive).
        A path that puts a master or harmonized folder inside a Data or Doc
        folder is refused too, because the contract check reads only the
        part after that name.
        """
        target = self._inside(path)
        rel = target.relative_to(self.root)
        # Data/Stata/Archive is not a contract folder, and the check below
        # refuses it too. This refusal comes first because it says where the
        # archive belongs. It also stops a contract path nested below a
        # misplaced archive, such as Data/Stata/Archive/<master>/Data/Archive,
        # whose parents the mkdir would make.
        refusal = self._archive_refusal(f"the folder {rel.as_posix()}", target)
        if refusal:
            return refusal
        # What the contract names is the path UNDER the master or harmonized
        # folder. The root may be either the container that holds them or one
        # of them, so the folder is found by its name rather than by counting
        # path components.
        parts = rel.parts
        cut = 0
        for i, part in enumerate(parts):
            if _MASTER_OR_HARMONIZED.fullmatch(part):
                cut = i + 1
                break
        # A master or harmonized name below a Data or Doc folder is a copy
        # nested inside a survey folder, such as Data/Stata/<master>/Doc in
        # a chat rooted at the master folder. The contract check below reads
        # only the path after that name, so it would allow the copy.
        nested_in = [part for part in parts[:max(cut - 1, 0)]
                     if part.casefold() in ("data", "doc")]
        if nested_in:
            shown = "".join(
                ch for ch in (f"the folder {rel.as_posix()} puts "
                              f"{parts[cut - 1]} inside a {nested_in[0]} "
                              "folder")
                if ch.isprintable())
            return (f"refusing: {shown}. A master or harmonized folder never "
                    "sits inside Data or Doc. Nothing changed.")
        inner = "/".join(parts[cut:])
        if not inner:
            return ("give a folder inside the master or harmonized folder, "
                    "for example GEO_2024_LFS_V01_M/Doc/Questionnaires.")
        if inner not in GFFS_FOLDERS:
            allowed = ", ".join(GFFS_FOLDERS)
            return (f"refusing: {inner!r} is not a folder the GLD structure "
                    f"names. This tool creates only: {allowed}.")
        if inner == "Data/Archive":
            # The name that decides is the folder the contract path sits
            # under. With no master or harmonized name in the path, the root
            # itself is that folder.
            base = parts[cut - 1] if cut else self.root.name
            harmonized = _HARMONIZED_SUFFIX.search(base)
            if _MASTER_OR_HARMONIZED.fullmatch(base) and harmonized:
                master = base[:harmonized.start()]
                return ("refusing: Data/Archive belongs in the master folder "
                        "only, because the harmonized folder's Data holds "
                        "outputs, not deliveries. The convention place is "
                        f"{master}/Data/Archive.")
        if inner == "Doc/Archive":
            # A survey archived before the name took its capital A holds a
            # lowercase archive folder. On a case-sensitive disk a new
            # Doc/Archive would sit beside it, so the old one answers.
            doc_check = _load_doc_check()
            if doc_check is not None:
                target = doc_check.archive_dir(target.parent)
                rel = target.relative_to(self.root)
        if inner == "Data/Archive":
            # A person makes Data/Archive by hand, often in lowercase. On a
            # case-sensitive disk a new Data/Archive would sit beside it, so
            # the existing folder answers, as for Doc/Archive above.
            existing = _existing_archive_folder(target.parent)
            if existing is not None:
                target = existing
                rel = target.relative_to(self.root)
        if target.is_dir():
            return f"{str(rel)!r} already exists; nothing to do."
        if target.exists():
            return (f"refusing: {str(rel)!r} exists and is a file, not a "
                    "folder. A person settles that one.")
        missing = [p for p in (target, *target.parents)
                   if self.root in p.parents and not p.exists()]
        shown = "".join(ch for ch in str(rel) if ch.isprintable())
        if self.metadata_dir is None:
            return _NO_LOG_HOME
        ui.confirm_panel("create folder", [
            "The chat proposes to CREATE a folder:",
            f"  {shown}",
            f"  {len(missing)} folder(s) will be made, parents included.",
            "Nothing is written into it and no file moves.",
            "Yes, y or yeah all mean yes. Anything else means no, including Enter.",
        ])
        answer = confirm("  Type yes to create this folder: ").strip().lower()
        if not ui.is_yes(answer):
            self._record_decline(f"create the folder {rel}", str(rel))
            return "the person at the keyboard did not confirm; nothing changed."
        if target.exists():  # re-checked at act time, same rule as filing.py
            return "refusing: it appeared in the meantime; nothing changed."
        target.mkdir(parents=True)
        self._record_change("create folder", "", str(rel))
        return (f"created: {rel}. Recorded in {CHANGES_FILENAME}. "
                "Nothing was moved into it.")

    def split_pdf(self, path: str, pages: str, new_name: str,
                  confirm=input) -> str:
        """Copy a page range out of a PDF into a NEW file, after a typed yes.

        The case this exists for: a questionnaire delivered as an annex of a
        report, which the GLD structure wants as its own file in
        Doc/Questionnaires. The source is never touched and never deleted,
        so a wrong range costs a file to throw away and nothing else.

        Pages are 1-based and inclusive, written as "88-131", "5" or
        "1,4,9-12". Page numbers here are the PDF's own, which are what
        read_document reports, not the numbers printed on the paper.
        """
        source = self._inside(path)
        if not source.is_file():
            return f"{path!r} is not a file in this survey."
        if source.suffix.lower() != ".pdf":
            return (f"refusing: {source.name} is not a PDF. Pages are a PDF "
                    "idea; a .docx has no fixed pages until something renders "
                    "it, so save it as a PDF first.")
        name = Path(str(new_name)).name  # a name, never a path
        if not name.lower().endswith(".pdf"):
            return "the new name must end in .pdf."
        target = source.parent / name
        refusal = self._archive_refusal(
            target.relative_to(self.root).as_posix(), target.parent)
        if refusal:
            return refusal
        if target.exists():
            return (f"refusing: {str(target.relative_to(self.root))!r} already "
                    "exists, and nothing is ever overwritten.")
        try:
            from pypdf import PdfReader, PdfWriter  # noqa: PLC0415

            reader = PdfReader(str(source))
            total = len(reader.pages)
        except Exception as exc:
            return f"could not open {source.name}: {type(exc).__name__}: {exc}"
        wanted = _page_numbers(pages, total)
        if wanted is None:
            return (f"could not read the page range {pages!r}. Write it like "
                    f"\"88-131\", \"5\" or \"1,4,9-12\". {source.name} has "
                    f"{total} page(s).")
        # Everything refusable is refused before the panel, so a typed yes is
        # never spent on a split that cannot happen.
        if self.metadata_dir is None:
            return _NO_LOG_HOME
        ui.confirm_panel("split a PDF", [
            f"COPY {len(wanted)} page(s) out of {source.name} into a NEW file:",
            f"  {target.relative_to(self.root)}",
            f"  pages {_spell_pages(wanted)} of {total}",
            f"{source.name} is not changed and not deleted.",
            "Yes, y or yeah all mean yes. Anything else means no, including Enter.",
        ])
        if not ui.is_yes(confirm("  Type yes to write this file: ")):
            self._record_decline(
                f"split {source.name} into {target.relative_to(self.root)}",
                str(target.relative_to(self.root)))
            return "the person at the keyboard did not confirm; nothing changed."
        if target.exists():  # re-checked at act time, same rule as filing.py
            return "refusing: the target appeared in the meantime; nothing changed."
        # Written to a sibling and moved into place only when complete, so a
        # failure part way leaves nothing at the name the person asked for.
        part = target.with_name(target.name + ".part")
        try:
            writer = PdfWriter()
            for number in wanted:
                writer.add_page(reader.pages[number - 1])
            with part.open("xb") as handle:
                writer.write(handle)
            os.replace(part, target)
        except Exception as exc:
            part.unlink(missing_ok=True)
            return (f"the split failed and nothing was written: "
                    f"{type(exc).__name__}: {exc}")
        rel = str(target.relative_to(self.root))
        self._record_change("split pdf", f"{source.name} pages "
                            f"{_spell_pages(wanted)}", rel)
        return (f"wrote {rel}: {len(wanted)} page(s) from {source.name}. "
                f"The source is unchanged. Recorded in {CHANGES_FILENAME}. "
                "File it with move_file when you are happy with it.")

    def merge_pdfs(self, paths, new_name: str, confirm=input) -> str:
        """Join PDFs, in the order given, into one NEW file, after a typed yes.

        Each source becomes a bookmark, and the reply says which pages each
        one landed on, so the result can be cited by page. The sources are
        never touched.
        """
        if isinstance(paths, str):
            paths = [paths]
        sources = [self._inside(str(raw)) for raw in (paths or []) if str(raw).strip()]
        if len(sources) < 2:
            return "give at least two PDFs to merge, in the order they should appear."
        for src in sources:
            if not src.is_file():
                return f"{src.relative_to(self.root)!s} is not a file in this survey."
            if src.suffix.lower() != ".pdf":
                return f"refusing: {src.relative_to(self.root)!s} is not a PDF."
        name = Path(str(new_name)).name
        if not name.lower().endswith(".pdf"):
            return "the new name must end in .pdf."
        target = sources[0].parent / name
        refusal = self._archive_refusal(
            target.relative_to(self.root).as_posix(), target.parent)
        if refusal:
            return refusal
        if target.exists():
            return (f"refusing: {str(target.relative_to(self.root))!r} already "
                    "exists, and a merge never overwrites.")
        try:
            from pypdf import PdfReader, PdfWriter  # noqa: PLC0415

            counts = [len(PdfReader(str(src)).pages) for src in sources]
        except Exception as exc:
            return f"could not open the PDFs: {type(exc).__name__}: {exc}"
        for src, count in zip(sources, counts):
            if count == 0:
                return f"refusing: {src.relative_to(self.root)!s} has no pages."
        total = sum(counts)
        lines = [f"MERGE {len(sources)} PDF(s), {total} pages in all, into a "
                 f"NEW file: {target.relative_to(self.root)}"]
        lines += [f"  {i}. {src.name}  ({count} pages)"
                  for i, (src, count) in enumerate(zip(sources, counts), 1)]
        lines += ["No source is changed or deleted.",
                  "Yes, y or yeah all mean yes. Anything else means no, including Enter."]
        if self.metadata_dir is None:
            return _NO_LOG_HOME
        ui.confirm_panel("merge these PDFs", lines)
        if not ui.is_yes(confirm("  Type yes to merge them: ")):
            self._record_decline(
                f"merge {len(sources)} PDFs into "
                f"{target.relative_to(self.root)}",
                str(target.relative_to(self.root)))
            return "the person at the keyboard did not confirm; nothing changed."
        if target.exists():
            return "refusing: the target appeared in the meantime; nothing changed."
        part = target.with_name(target.name + ".part")
        try:
            writer = PdfWriter()
            for src in sources:
                writer.append(str(src), outline_item=src.name)
            with part.open("xb") as handle:
                writer.write(handle)
            os.replace(part, target)
        except Exception as exc:
            part.unlink(missing_ok=True)
            return (f"the merge failed and nothing was written: "
                    f"{type(exc).__name__}: {exc}")
        contents, start = [], 1
        for src, count in zip(sources, counts):
            contents.append(f"{src.name} (pages {start}-{start + count - 1})")
            start += count
        rel = str(target.relative_to(self.root))
        self._record_change("merge pdfs", ", ".join(s.name for s in sources), rel)
        return (f"wrote {rel}: {total} pages. Contents: " + "; ".join(contents)
                + f". Each source is a bookmark. Recorded in {CHANGES_FILENAME}.")

    def _label_proposal_menu(self):
        """The numbered, writable label proposals, deterministic.

        Built from workbook_labels.plan over the one workbook, so a
        number always names a change the write can actually make (a
        blank cell in an existing row). A proposal for a variable the
        workbook does not hold is never offered; the pipeline's own
        chooser follows the same rule.
        """
        varprofile = str(Path(__file__).resolve().parent.parent
                         / "varprofile")
        if varprofile not in sys.path:
            sys.path.insert(0, varprofile)
        import workbook_labels  # noqa: PLC0415

        if self.metadata_dir is None:
            return None, None, None, _NO_LOG_HOME
        reports = sorted(self.metadata_dir.rglob(
            "document_label_proposals.json"))
        proposals = workbook_labels.load_proposals(reports)
        books = workbook_labels.find_workbooks(self.root)
        if not books:
            return None, None, None, (
                "no harmonizer workbook under this survey's Work "
                "folder; run harmonization-prep first.")
        if len(books) > 1:
            return None, None, None, (
                f"{len(books)} harmonizer workbooks found, so none was "
                "chosen: " + ", ".join(b.name for b in books))
        outline = workbook_labels.plan(books[0], proposals)
        menu = []
        for sheet_name in sorted(outline.get("sheets") or {}):
            for change in outline["sheets"][sheet_name]["changes"]:
                if change.get("label") is None:
                    continue
                key = tuple(change["key"])
                shown_key = (*key[:2], change.get("raw_value", key[2])) if len(key) == 3 else key
                shown = " ".join(str(part) for part in shown_key)
                menu.append((key, f'{shown}: "{change["label"]}"'))
        menu.sort(key=lambda item: item[0])
        return menu, proposals, books[0], None

    def apply_label_proposals(self, numbers="", confirm=input) -> str:
        """List the writable label proposals, or write a chosen subset.

        With no numbers: the numbered listing, read-only. With numbers
        ("1,3", "1-4", or "all"): the chosen labels are written into
        the harmonizer workbook behind one typed yes, blank cells
        only, the same rule the pipeline's own chooser follows.
        """
        menu, proposals, book, problem = self._label_proposal_menu()
        if problem:
            return problem
        if not menu:
            return ("no writable label proposals for this survey; run "
                    "harmonization-prep's label step first.")
        listing = "\n".join(f"  {i}. {line}"
                            for i, (_, line) in enumerate(menu, 1))
        if not str(numbers).strip():
            return (f"{len(menu)} writable label proposal(s):\n"
                    f"{listing}\n"
                    "Call again with numbers (like 1-3,7) or all to "
                    "write a chosen set.")
        text = str(numbers).strip().lower()
        chosen: set[int] = set()
        if text == "all":
            chosen = set(range(1, len(menu) + 1))
        else:
            try:
                for part in text.split(","):
                    part = part.strip()
                    if "-" in part:
                        low, high = part.split("-", 1)
                        chosen.update(range(int(low), int(high) + 1))
                    elif part:
                        chosen.add(int(part))
            except ValueError:
                return ("numbers look like 1-3,7 or all; nothing was "
                        "written.")
        bad = [n for n in chosen if n < 1 or n > len(menu)]
        if bad:
            return (f"there is no proposal {bad[0]}; the list runs 1 "
                    f"to {len(menu)}. Nothing was written.")
        varprofile = str(Path(__file__).resolve().parent.parent
                         / "varprofile")
        if varprofile not in sys.path:
            sys.path.insert(0, varprofile)
        import workbook_labels  # noqa: PLC0415

        keys = {menu[n - 1][0] for n in sorted(chosen)}
        picked = [menu[n - 1][1] for n in sorted(chosen)]
        ui.confirm_panel("write labels into the workbook", [
            f"The chat proposes to WRITE {len(keys)} chosen label(s) "
            f"into {book.name}:",
            *[f"  {line}" for line in picked[:10]],
            *(["  ..."] if len(picked) > 10 else []),
            "Only BLANK cells are filled; the raw datasets are not "
            "touched.",
        ])
        answer = confirm("  Type yes to write the chosen labels: ")
        if not ui.is_yes(str(answer).strip().lower()):
            self._record_decline(
                f"write {len(keys)} chosen label(s) into {book.name}",
                "Data/x")
            return ("the person at the keyboard did not confirm; "
                    "nothing was written.")
        outcome = workbook_labels.apply(book, proposals, keys=keys)
        log = self._run_log("Data/x")
        if log is not None:
            log.record("consent", actor="person via chat", answer="yes",
                       question=(f"write {len(keys)} chosen label(s) "
                                 f"into {book.name}")[:120],
                       labels=len(keys))
        written = outcome.get("filled", len(keys)) if isinstance(
            outcome, dict) else len(keys)
        return (f"{written} label(s) written into {book.name}. Blank "
                "cells only; the rest of the proposals stay recorded.")

    def promote_doc(self, confirm=input) -> str:
        """Copy the settled Doc into the harmonized _A_GLD folder.

        The same discovery, the same copy discipline, and the same log
        entries as the pipeline's closing offer, behind the same kind
        of typed yes. The master is read-only: every file is copied
        and sha256-verified, nothing moves, nothing is deleted, and
        nothing is overwritten. This verb is never listed in
        proposed_actions.json: it is not a doc-check action, it is the
        step after the doc check is settled, and it stays a chat verb
        with its own consent.
        """
        if self.metadata_dir is None:
            return _NO_LOG_HOME
        doc_check = _load_doc_check()
        if doc_check is None:
            return "the document tools could not be loaded; nothing ran."
        doc_dir = self._doc_dir()
        if doc_dir is None:
            return "no Doc folder was found in this survey."
        # The promotion copies only a SETTLED Doc. The doc log's newest
        # run entry is the same authority the harmonization-prep gate
        # reads, and it must say PROCEED before anything is offered.
        try:
            history = runlog.History(self.metadata_dir, "doc")
            runs = [e for e in history.runs()
                    if e.get("check") == "Doc check"]
            state = str(runs[-1].get("state") or "") if runs else ""
        except Exception:
            state = ""
        if state != "PROCEED":
            said = state or "never recorded"
            return (f"the doc check's last recorded run ended {said}, "
                    "not PROCEED. Settle the doc check first "
                    "(run_doc_check), then promote.")
        target, problem = doc_check.find_promotion_target(doc_dir)
        if target is None:
            return problem
        resolved = target.resolve()
        if resolved != self.root and self.root not in resolved.parents:
            # The doc-check agent is rooted at the master (_M) folder,
            # and the harmonized sibling sits outside that root.
            # _inside stays exactly as it is; this verb refuses with a
            # plain sentence instead.
            return ("this chat is confined to the master folder; run "
                    "the promotion from the readiness chat or the "
                    "pipeline close.")
        waivers_path = self._waivers_path()
        waivers = (doc_check.load_waivers(waivers_path, doc_dir)
                   if waivers_path else {})
        manifest = doc_check.promotion_manifest(doc_dir, target, waivers)
        notes = [f"  held, not copied: {shown}: {why}"
                 for shown, why in manifest.held]
        notes += [f"  in the adaptation only, left untouched: {shown}"
                  for shown in manifest.target_only]
        if not manifest.to_copy:
            head = (f"everything is already there: "
                    f"{len(manifest.already_there)} file(s) already in "
                    f"{target.name}/Doc and identical; nothing to copy. "
                    "Nothing in the master moved or changed.")
            return "\n".join([head] + notes)
        ui.confirm_panel("promote doc", [
            doc_check.promotion_question(manifest),
            *[f"  copy: {shown}" for _, _, shown in manifest.to_copy],
            *notes,
        ])
        try:
            answer = confirm("  Type yes to copy the settled Doc: ")
        except EOFError:
            answer = ""
        if not ui.is_yes(answer):
            self._record_decline(doc_check.PROMOTION_QUESTION, "Doc/x")
            return ("the person at the keyboard did not confirm; "
                    "nothing was copied.")
        log = self._run_log("Doc/x")
        summary = doc_check.run_promotion(manifest, log=log,
                                          actor="person via chat")
        for record in summary["records"]:
            self._record_receipt("promote doc", record["from"],
                                 record["to"])
        lines = [f"copied {len(summary['records'])} file(s) into "
                 f"{target.name}/Doc, each sha256-verified; "
                 f"{len(manifest.already_there)} already there. Nothing "
                 "in the master moved or changed. Recorded in "
                 f"{CHANGES_FILENAME}."]
        lines += [f"  not copied: {shown}: {why}"
                  for shown, why in summary["held_now"]]
        lines += notes
        return "\n".join(lines)

    def _doc_dir(self) -> Path | None:
        """The survey's Doc folder: the one the run used when known.

        The master's Doc is preferred over a stray Doc at the container
        top, matching run_readiness's own search order.
        """
        if self.doc_dir is not None and self.doc_dir.is_dir():
            return self.doc_dir
        candidates = sorted(self.root.glob("*_M/Doc"))
        candidates.append(self.root / "Doc")
        for candidate in candidates:
            if candidate.is_dir():
                return candidate
        return None

    def apply_proposed_action(self, number, confirm=input) -> str:
        """Do ONE numbered action from doc-check's proposed_actions.json.

        "Do proposed action 2" means n=2 in that file, exactly as the
        person saw it on the doc-check screen. The mechanical kinds
        (convert, archive a duplicate, move the ReadMe) run through the
        SAME executor the pipeline uses, so the behavior and the log
        entries cannot drift apart. A rename is a plain move here, with
        a filed entry marked unverified: the pipeline's own filing does
        the copy-verify-remove dance, and the next doc-check run judges
        the result either way.
        """
        if self.metadata_dir is None:
            return _NO_LOG_HOME
        if self.docs_dir is None:
            return ("no docs folder was given, so there is no "
                    "proposed_actions.json to read.")
        path = self.docs_dir / "proposed_actions.json"
        if not path.is_file():
            return ("proposed_actions.json is not there; run doc-check "
                    "first, it writes the list.")
        try:
            blob = json.loads(path.read_text(encoding="utf-8"))
            actions = blob.get("actions") or []
        except ValueError:
            return "proposed_actions.json could not be read."
        try:
            number = int(number)
        except (TypeError, ValueError):
            return "give the action's number, as shown on the screen."
        step = next((a for a in actions if a.get("n") == number), None)
        if step is None:
            have = ", ".join(str(a.get("n")) for a in actions) or "none"
            return (f"there is no proposed action {number}; the list "
                    f"holds: {have}.")
        doc_dir = self._doc_dir()
        if doc_dir is None:
            return "this survey has no Doc folder."
        doc_check = _load_doc_check()
        if doc_check is None:
            return "the document tools could not be loaded; nothing changed."
        sentence = str(step.get("sentence") or "")
        ui.confirm_panel("apply a proposed action", [
            f"The chat proposes to DO proposed action {number}:",
            f"  {sentence}",
            "Yes, y or yeah all mean yes. Anything else means no, "
            "including Enter.",
        ])
        if not ui.is_yes(confirm("  Type yes to do it: ").strip().lower()):
            self._record_decline(f"proposed action {number}: {sentence}",
                                 "Doc/x")
            return "the person at the keyboard did not confirm; nothing changed."

        kind = step.get("kind")
        log = self._run_log("Doc/x")
        if kind in ("convert", "archive_duplicate", "move_readme"):
            # The step comes from a JSON file, and a crafted 'file',
            # 'target' or 'duplicate_of' with path parts could walk the
            # move outside Doc. Bare names only, except duplicate_of,
            # which may point at a filed keep one known subfolder down.
            for field in ("file", "target"):
                value = str(step.get(field) or "")
                if value and value != Path(value).name:
                    return (f"refusing: action {number} carries a path "
                            "where a file name belongs; run doc-check "
                            "again for a fresh list.")
            keep = str(step.get("duplicate_of") or "")
            if keep and keep != Path(keep).name:
                parts = Path(keep).parts
                if not (len(parts) == 2
                        and parts[0] in ("Questionnaires", "Technical")
                        and parts[1] == Path(parts[1]).name):
                    return (f"refusing: action {number} names {keep!r}, "
                            "which is not a file this tool touches.")
            outcome = doc_check.execute_plan([step], doc_dir, log)
            if outcome.get("failed"):
                name, why = outcome["failed"][0]
                return f"action {number} could not be done: {why}"
            done = (outcome.get("converted") or outcome.get("archived")
                    or outcome.get("moved") or [step.get("file")])[0]
            parts = [f"done: {done}."]
            for name, why in outcome.get("archive_failed", []):
                # The conversion landed and only the tidy-up move did
                # not. run_full reports this partial outcome, and the
                # chat answer must report it too.
                parts.append(f"The original {name} could not move to "
                             f"Doc/{doc_check.ARCHIVE_DIRNAME}: {why}. "
                             "It still sits beside the new copy.")
            parts.append("Run doc-check again to refresh the screen "
                         "and the list.")
            return " ".join(parts)
        if kind == "rename":
            name = str(step.get("file") or "")
            proposed = str(step.get("target") or "")
            # The step comes from a JSON file, and a crafted one must
            # not walk this move outside Doc. Every field is cut to a
            # bare name, and a field that WAS more than a name is
            # refused out loud rather than half-obeyed.
            if name != Path(name).name or proposed != Path(proposed).name:
                return (f"refusing: action {number} carries a path where "
                        "a file name belongs; run doc-check again for a "
                        "fresh list.")
            if PROTECTED_FILENAME in (name, proposed):
                return ("the provenance ReadMe is protected and is never "
                        "renamed or moved.")
            dest = Path(str(step.get("destination") or "Doc")).name
            location = str(step.get("location") or "")
            if location:
                # A file intake took from a Doc subfolder. Only the two
                # known subfolders are ever joined under Doc; anything
                # else in the field is refused out loud.
                if location not in ("Doc/Questionnaires", "Doc/Technical"):
                    return (f"refusing: action {number} names {location!r}, "
                            "which is not a Doc subfolder this tool "
                            "touches.")
                source = doc_dir / Path(location).name / name
                gone = f"{name} is not in {location} any more"
            else:
                source = doc_dir / name
                gone = f"{name} is not at the top of Doc any more"
            folder = doc_dir / dest
            if not source.is_file():
                return f"{gone}; run doc-check again for a fresh list."
            if folder.name not in ("Questionnaires", "Technical"):
                return (f"action {number} wants to file into {dest!r}, "
                        "which is not a Doc subfolder this tool touches.")
            if (folder / proposed).exists():
                return (f"refusing: {dest}/{proposed} already exists, and "
                        "nothing is ever overwritten.")
            existed = folder.is_dir()
            folder.mkdir(parents=True, exist_ok=True)
            if not existed and log is not None:
                log.record("folder_created", path=f"Doc/{dest}",
                           actor="person via chat")
            shutil.move(str(source), str(folder / proposed))
            from_shown = f"{location}/{name}" if location else f"Doc/{name}"
            if log is not None:
                log.record("filed", actor="person via chat", verified=False,
                           **{"from": name, "to": f"Doc/{dest}/{proposed}"})
            # The filed entry above is the one run-log record for this
            # action. A second run-log row would count one decision as
            # two actions, so only the chat receipt is written here.
            self._record_receipt("move", from_shown,
                                 f"Doc/{dest}/{proposed}")
            return (f"filed: {name} -> {dest}/{proposed}. Run doc-check "
                    "again to refresh the screen and the list.")
        return (f"action {number} is a {kind!r} step, which this tool "
                "does not do; the pipeline's own run handles it.")

    def read_proposals(self) -> str:
        """What was already proposed and waived, so a session starts informed."""
        if self.metadata_dir is None:
            return "no metadata folder was given."
        parts = []
        proposals = self.metadata_dir / PROPOSALS_FILENAME
        if proposals.exists():
            parts.append(proposals.read_text(errors="replace"))
        else:
            parts.append("(no proposals logged yet)")
        waivers, store_error = self._load_waivers_or_error()
        if store_error:
            parts.append(f"WAIVERS: {store_error}")
        elif waivers:
            parts.append("WAIVERS:")
            for entry in waivers:
                parts.append(json.dumps({**entry, "status": self.waiver_status(entry)}))
        else:
            parts.append("(no waivers recorded)")
        return _capped("\n\n".join(parts))

    def read_run_log(self, which: str, last_n=None, contains: str = "") -> str:
        """The survey's run log as plain sentences, newest first. Read-only.

        Each line is runlog.sentence over one jsonl entry, so the words
        match data_log.md and doc_log.md exactly, gate state words
        included. The jsonl is safe to read while a run appends to it:
        read_entries skips a partial line.
        """
        if self.metadata_dir is None:
            return "no metadata folder was given, so there is no log to read."
        which = str(which or "").strip().lower()
        if which not in runlog.KINDS:
            return "give one of: " + ", ".join(sorted(runlog.KINDS)) + "."
        entries = list(runlog.read_entries(
            self.metadata_dir / f"{which}_log.jsonl"))
        if not entries:
            return (f"the {which} log has no entries yet. Nothing has "
                    "been recorded for this survey.")
        try:
            count = (int(last_n) if last_n is not None
                     else RUN_LOG_DEFAULT_ENTRIES)
        except (TypeError, ValueError):
            count = RUN_LOG_DEFAULT_ENTRIES
        count = max(1, min(count, RUN_LOG_MAX_ENTRIES))
        needle = str(contains or "").strip().lower()
        lines: list[str] = []
        for entry in reversed(entries):
            line = f"{entry.get('at', '')}  {runlog.sentence(entry)}"
            outcome = str(entry.get("outcome", "done"))
            if outcome != "done":
                line += f"  [{outcome}]"
            if needle and needle not in line.lower():
                continue
            lines.append(line)
            if len(lines) >= count:
                break
        total = len(entries)
        word = "entry" if total == 1 else "entries"
        if not lines:
            return (f"nothing in the {which} log matches {contains!r} "
                    f"({total} {word} in all).")
        head = f"{which} log: {total} {word}, newest first"
        if needle:
            head += f", filtered by {contains!r}"
        if len(lines) < total:
            head += f", showing {len(lines)}"
        return _capped("\n".join([head] + lines))

    def survey_board(self) -> str:
        """The portfolio board over this chat's root, as text. Read-only.

        One row per survey under the root, built by survey_board.py from
        the reports that already exist. The board writes nothing into
        any survey, and a survey with no metadata reads never-run.
        """
        module = _load_survey_board()
        if module is None:
            return ("the survey board module is not on this machine, so "
                    "the board cannot be built. Use list_problems for "
                    "the one survey this chat covers.")
        try:
            # build_board takes an iterable of paths, one path per row
            # source. A bare Path is not iterable, so the root rides in
            # a one-element list.
            board = module.build_board([self.root])
            return _capped(str(module.render_board(board)))
        except Exception as exc:
            return (f"the board could not be built: "
                    f"{type(exc).__name__}: {exc}")

    def rerun_check(self) -> str:
        """Re-run data-check on this survey so the reports refresh.

        The current data_check.json is snapshotted into metadata/history/
        first, which is what diff_reports compares against. data-check is
        report-only, so this is safe to run at will; it just takes a moment.
        """
        if self.metadata_dir is None:
            return "no metadata folder was given, so there is nowhere to write."
        current = self.metadata_dir / "data_check.json"
        if current.exists():
            history = self.metadata_dir / HISTORY_DIRNAME
            history.mkdir(exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            shutil.copy2(current, history / f"data_check_{stamp}.json")
        script = _DATACHECK_DIR / "data_check.py"
        # A chat rooted at the master folder is a supported design, but
        # data-check expects the survey folder that HOLDS the master. Only
        # the argument handed to the child climbs; self.root and the
        # confinement stay exactly as they are.
        check_root = survey_folder_of(self.root)
        note = ""
        if check_root != self.root:
            note = (f"this chat is rooted at the {self.root.name} folder; "
                    f"data-check ran on its parent {check_root.name}, the "
                    "survey folder.\n")
        result = subprocess.run(
            [sys.executable, str(script), str(check_root),
             "--metadata-dir", str(self.metadata_dir)],
            capture_output=True, text=True, timeout=RERUN_TIMEOUT_SECONDS,
        )
        text = _summary_excerpt((result.stdout + result.stderr).strip())
        if result.returncode != 0:
            return f"{note}data-check failed (exit {result.returncode}):\n{text}"
        return f"{note}data-check reran. Its summary:\n{text}"

    def run_doc_check(self, confirm=input) -> str:
        """Re-run the document check, with the model-call spend gated.

        The mirror of rerun_check for the document side. The pre-count
        names the cost BEFORE any question: provider.misses is the one
        counting authority, so a file whose answer an earlier run paid
        for is never counted or paid again. A run with no fresh call
        runs free with no question. A run that needs fresh calls asks
        for one typed yes and passes the consented ceiling to the
        child, which enforces it in its own call budget.
        """
        if self.metadata_dir is None:
            return _NO_LOG_HOME
        if self.docs_dir is None:
            return ("no docs folder was given, so there is nowhere to read "
                    "or write the doc-check reports. Open the chat through "
                    "the pipeline, which passes the docs folder.")
        if self.doc_dir is None:
            return ("no Doc folder was given, so the doc check cannot run "
                    "on the folder the pipeline used. Open the chat through "
                    "the pipeline, which passes it.")
        config_path = self.docs_dir / LIVE_CONFIG_FILENAME
        if not config_path.is_file():
            return (f"{LIVE_CONFIG_FILENAME} is not in the docs folder. The "
                    "pipeline writes it on a live doc-review run; run the "
                    "pipeline once with documents approved.")
        mods = _load_docreview()
        if mods is None:
            return "the document tools could not be loaded; nothing ran."
        try:
            contracts = mods["contracts"].load_contracts()
            config = mods["classifier_config"].load_classifier_config(
                config_path)
        except Exception as exc:
            return (f"the doc-check setup could not be read, so nothing "
                    f"ran: {type(exc).__name__}: {exc}")
        # The pre-count reads the top of Doc the same way the child run
        # will: intake, then readability, then the one model-bound test.
        try:
            manifest = mods["intake"].scan(self.doc_dir,
                                           contracts.readme_filename(),
                                           contracts)
            bound = []
            for record in manifest.files:
                status = mods["readability"].rate(Path(record.path))
                if mods["run_read_path"].needs_the_model(record.name, status,
                                                         contracts):
                    bound.append(record)
        except Exception as exc:
            return (f"the pre-count failed, so nothing ran: "
                    f"{type(exc).__name__}: {exc}")
        # The child would refuse the same run, but only after the person
        # typed yes. The guard runs here too, so a typed yes is never
        # spent on a run that cannot happen.
        try:
            mods["run_read_path"].check_cost_guard(len(bound), config)
        except Exception as exc:
            return f"refusing: {exc}"
        provider_mod = mods["response_provider"]
        fresh = provider_mod.LiveModelProvider(
            config, contracts=contracts, cached_only=True).misses(bound)
        cached = len(bound) - len(fresh)
        if fresh:
            # The ceiling is files times the config's own worst case per
            # file. One file can cost several billed sends across repair
            # rounds and transient retries, and a tighter ceiling would
            # abort a consented run on a legitimate retry.
            ceiling = (len(fresh) * config.retry.repair_total_calls
                       * config.retry.transient_total_calls)
            ui.confirm_panel("run doc check", [
                "The chat proposes to RE-RUN the document check:",
                f"  {len(fresh)} file(s) need billable model calls; "
                f"{cached} are read from the cache free.",
                "  A file can cost more than one billed call when the "
                "answer needs repair.",
                f"  The run is capped at {ceiling} billed call(s).",
                "Yes, y or yeah all mean yes. Anything else means no, "
                "including Enter.",
            ])
            try:
                answer = confirm("  Type yes to spend the model calls: ")
            except EOFError:
                # A run with no keyboard is a no, and a no is a decision
                # the log keeps.
                answer = ""
            if not ui.is_yes(answer):
                # The rel routes this decline into the DATA log. See the
                # SPEND_QUESTION comment: a doc-log decline would be
                # counted as a declined action on the doc screen.
                self._record_decline(SPEND_QUESTION, "Data/x")
                return ("the person at the keyboard did not confirm; "
                        "nothing ran and nothing was spent.")
        else:
            ceiling = 0
        script = (Path(__file__).resolve().parent.parent / "docreview"
                  / "run_full.py")
        # --no-ask: the child never prompts inside the chat; filing and
        # waivers stay in the chat's own gated verbs. --max-model-calls
        # is the child-side enforcement of the consented ceiling; 0 means
        # cached-only, and a surprise miss exits 2 REFUSED.
        command = [sys.executable, str(script),
                   "--doc-dir", str(self.doc_dir),
                   "--out", str(self.docs_dir),
                   "--metadata-dir", str(self.metadata_dir),
                   "--model-config", str(config_path),
                   "--run-id", runlog.new_run_id(),
                   "--no-ask",
                   "--max-model-calls", str(ceiling)]
        proc = subprocess.Popen(command, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True)
        try:
            stdout, stderr = proc.communicate(
                timeout=DOC_CHECK_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            # SIGINT first, then a grace period, then the kill. A paid
            # answer reaches the disk cache the moment it exists, and an
            # interrupted child still flushes and exits its own way.
            try:
                proc.send_signal(signal.SIGINT)
            except (ValueError, OSError):
                proc.terminate()
            try:
                stdout, stderr = proc.communicate(
                    timeout=DOC_CHECK_GRACE_SECONDS)
            except subprocess.TimeoutExpired:
                proc.kill()
                stdout, stderr = proc.communicate()
            return (f"doc-check ran past {DOC_CHECK_TIMEOUT_SECONDS} "
                    "seconds and was stopped. Every answer already paid "
                    "for is in the cache; run the tool again to "
                    "continue.\n"
                    + _summary_excerpt(((stdout or "") + (stderr or ""))
                                       .strip()))
        output = ((stdout or "") + (stderr or "")).strip()
        if proc.returncode == 2 and "REFUSED" in (stderr or ""):
            if ceiling == 0:
                return ("the survey changed since the count; ask me "
                        "again. A document at the top of Doc is no "
                        "longer covered by the answer cache, so a free "
                        "run was not possible.")
            return "doc-check refused the run (exit 2):\n" + _summary_excerpt(output)
        if proc.returncode != 0:
            return (f"doc-check failed (exit {proc.returncode}):\n"
                    + _summary_excerpt(output))
        return _capped(self._doc_check_answer(bound, fresh, cached, ceiling,
                                              config, contracts,
                                              provider_mod))

    def _doc_check_answer(self, bound, fresh, cached, ceiling, config,
                          contracts, provider_mod) -> str:
        """The compact answer after a completed child run.

        Read from the artifacts the child wrote, never from this
        process's memory of the plan: doc_check_screen.json is the
        screen as a person would have seen it, and proposed_actions.json
        is the numbered list apply_proposed_action acts on.
        """
        parts: list[str] = []
        try:
            screen = json.loads((self.docs_dir / "doc_check_screen.json")
                                .read_text(encoding="utf-8"))
        except (OSError, ValueError):
            screen = None
        if screen is None:
            parts.append("doc-check reran, but doc_check_screen.json could "
                         "not be read; use read_report for the tables.")
        else:
            parts.append(f"doc-check reran. State: {screen.get('state')}.")
            reasons = screen.get("reasons") or []
            if reasons:
                parts.append("Reasons: "
                             + "; ".join(str(r) for r in reasons) + ".")
            if screen.get("tally"):
                parts.append(f"Tally: {screen['tally']}.")
            for answer in screen.get("answers") or []:
                if answer.get("label") == "classifier":
                    parts.append(f"Classifier: {answer.get('text')}.")
                    break
        try:
            blob = json.loads((self.docs_dir / "proposed_actions.json")
                              .read_text(encoding="utf-8"))
            actions = blob.get("actions") or []
        except (OSError, ValueError):
            actions = []
        if actions:
            parts.append(f"Proposed actions ({len(actions)}):")
            parts.extend(f"  {step.get('n')}. {step.get('sentence')}"
                         for step in actions)
            parts.append("Each runs through apply_proposed_action, one "
                         "typed yes each.")
        else:
            parts.append("No proposed actions.")
        # The cost, proven through the same counting authority as the
        # pre-count: a file the child paid for is in the disk cache now,
        # so the recount says what the run actually settled.
        still = set(provider_mod.LiveModelProvider(
            config, contracts=contracts, cached_only=True).misses(bound))
        if ceiling == 0:
            parts.append(f"Cost: the re-run was free. {cached} answer(s) "
                         "came from the cache and no model call was "
                         "consented.")
        else:
            answered = len(fresh) - sum(1 for name in fresh if name in still)
            parts.append(f"Cost: {len(fresh)} file(s) were consented for "
                         f"fresh billable calls, capped at {ceiling} billed "
                         f"call(s); {cached} came from the cache free. "
                         f"{answered} of the {len(fresh)} now have cached "
                         "answers.")
            missing = sorted(name for name in fresh if name in still)
            if missing:
                parts.append("Still unclassified: "
                             + ", ".join(missing[:10]) + ".")
        return "\n".join(parts)

    def diff_reports(self) -> str:
        """Current data_check.json against the newest snapshot in history/."""
        if self.metadata_dir is None:
            return "no metadata folder was given."
        current_path = self.metadata_dir / "data_check.json"
        if not current_path.exists():
            return "there is no data_check.json yet; run the check first."
        history = sorted((self.metadata_dir / HISTORY_DIRNAME).glob("data_check_*.json"))
        if not history:
            return ("no history snapshot exists yet. rerun_check saves one "
                    "before each rerun, so run it once and there will be "
                    "something to compare.")
        old = json.loads(history[-1].read_text())
        new = json.loads(current_path.read_text())

        def reasons_by_name(blob):
            return {r.get("filename"): (r.get("reasons") or "").strip()
                    for r in blob.get("rows", [])}

        before, after = reasons_by_name(old), reasons_by_name(new)
        diff = {
            "compared_against": history[-1].name,
            "status": {"before": old.get("status"), "after": new.get("status")},
            "harmonization_can_begin": {
                "before": old.get("harmonization_can_begin"),
                "after": new.get("harmonization_can_begin"),
            },
            "findings_cleared": sorted(
                n for n, r in before.items() if r and not after.get(n, "")
            ),
            "findings_new": sorted(
                n for n, r in after.items() if r and not before.get(n, "")
            ),
            "findings_changed": sorted(
                n for n in before
                if before[n] and after.get(n) and before[n] != after[n]
            ),
            "counts_before": old.get("counts", {}),
            "counts_after": new.get("counts", {}),
            "note": ("rows are compared by dataset name, so a renamed "
                     "dataset reads as one cleared plus one new"),
        }
        return _capped(json.dumps(diff, indent=2))

    def assess_readiness(self) -> str:
        """Assemble the one verdict: ready, not_ready, or needs_human.

        Joins the data check, the conversion state, the doc review, and the
        active waivers into a single record, writes it to
        readiness_assessment.json, and returns it. Deterministic rules:

          ready       harmonization_can_begin, and no unwaived finding
                      anywhere, and the doc review (when present) holds
                      nothing for a person
          needs_human something is unresolved but a person can settle it
          not_ready   no usable .dta, or the data check itself failed
        """
        if self.metadata_dir is None:
            return "no metadata folder was given."
        data_path = self.metadata_dir / "data_check.json"
        if not data_path.exists():
            return "there is no data_check.json; run the check first."
        data = json.loads(data_path.read_text())

        waivers, store_error = self._load_waivers_or_error()
        waived_targets = {
            entry["target"] for entry in waivers
            if self.waiver_status(entry) == "active"
        }

        def is_waived(name: str) -> bool:
            """Anchored match only: the full path, the filename, or the stem.

            An unanchored substring test let a waiver on one file silence
            findings about any dataset whose short name appeared anywhere in
            the waived path, which defeated the per-file sha256 binding.
            """
            if not name:
                return False
            name_path = Path(str(name))
            for target in waived_targets:
                t = Path(target)
                if (str(name) == target or name_path.name == t.name
                        or name_path.stem == t.stem):
                    return True
            return False

        unresolved: list[str] = []
        if store_error:
            unresolved.append(f"waivers: {store_error}")
        for row in data.get("rows", []):
            reason = (row.get("reasons") or "").strip()
            if reason and not is_waived(row.get("filename", "")):
                unresolved.append(f"data: {row.get('filename')}: {reason[:160]}")
        for conv in data.get("conversions_needed", []):
            if not is_waived(str(conv)):
                unresolved.append(f"conversion outstanding: {conv}")

        prep_path = self.metadata_dir / "stata_input_preparation.json"
        if prep_path.exists():
            prep = json.loads(prep_path.read_text())
            for held in prep.get("held_back_files", []):
                if not is_waived(str(held)):
                    unresolved.append(f"conversion held back: {held}")

        docs_note = "doc review not present"
        docs_pending = 0
        if self.docs_dir is not None:
            docs_path = self.docs_dir / "review_table.csv"
        else:
            docs_path = self.metadata_dir.parent / "docreview" / "review_table.csv"
        if docs_path.exists():
            import csv as _csv  # noqa: PLC0415

            with docs_path.open(newline="", encoding="utf-8") as handle:
                rows = list(_csv.DictReader(handle))
            pending = [
                r for r in rows
                if (r.get("recommended_action") or "").strip() != "auto_file"
                and not is_waived(r.get("original_filename", ""))
            ]
            docs_pending = len(pending)
            docs_note = f"{len(rows)} documents, {docs_pending} waiting on a person"

        can_begin = bool(data.get("harmonization_can_begin"))
        if not can_begin:
            verdict = "not_ready"
        elif unresolved or docs_pending:
            verdict = "needs_human"
        else:
            verdict = "ready"

        assessment = {
            "survey_id": data.get("survey_id"),
            "assessed_on": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "verdict": verdict,
            "harmonization_can_begin": can_begin,
            "unresolved": unresolved,
            "documents": docs_note,
            "waivers_active": sorted(waived_targets),
            "rule": ("ready = a usable .dta, no unwaived finding, and no "
                     "document waiting on a person"),
        }
        (self.metadata_dir / ASSESSMENT_FILENAME).write_text(
            json.dumps(assessment, indent=2)
        )
        return json.dumps(assessment, indent=2)

    # -- deeper data and document tools -----------------------------------
    def tabulate_column(self, path: str, column: str) -> str:
        """A frequency table of one column, like Stata's tab."""
        target = self._inside(path)
        if not target.is_file():
            return f"{path!r} is not a file in this survey."
        try:
            frame = _read_frame(target, columns=[column])
        except Exception as exc:
            # Some readers reject an unknown column before we can check it.
            # Read the header alone so the answer can name the real columns.
            try:
                header = _read_frame(target, nrows=0)
                return (f"no column {column!r} in {path!r}. Columns: "
                        f"{list(header.columns)[:40]}")
            except Exception:
                return f"could not read {path!r}: {type(exc).__name__}: {exc}"
        if column not in frame.columns:
            return (f"no column {column!r} in {path!r}. Columns: "
                    f"{list(frame.columns)[:40]}")
        import pandas as pd  # noqa: PLC0415

        series = frame[column]
        # One scan: every later number is derived from this value_counts.
        all_counts = series.value_counts(dropna=False)
        has_missing = any(pd.isna(value) for value in all_counts.index)
        distinct = len(all_counts) - (1 if has_missing else 0)
        total = len(series)
        lines = [f"{column} in {target.name}: {total:,} rows, "
                 f"{distinct} distinct values"]
        for value, count in all_counts.head(MAX_TAB_VALUES).items():
            share = 100.0 * count / total if total else 0.0
            lines.append(f"  {value!r}: {count:,}  ({share:.1f}%)")
        if len(all_counts) > MAX_TAB_VALUES:
            lines.append(f"  ... only the top {MAX_TAB_VALUES} values shown")
        return _capped("\n".join(lines))

    def preview_rows(self, path: str) -> str:
        """The first rows of a dataset, actual values.

        This sends raw microdata values to the model provider, which the
        operator approved for this deployment. Row and column counts are
        capped hard.
        """
        target = self._inside(path)
        if not target.is_file():
            return f"{path!r} is not a file in this survey."
        try:
            frame = _read_frame(target, nrows=PREVIEW_ROWS)
        except Exception as exc:
            return f"could not read {path!r}: {type(exc).__name__}: {exc}"
        clipped = frame.iloc[:PREVIEW_ROWS, :PREVIEW_COLS]
        note = ""
        if len(frame.columns) > PREVIEW_COLS:
            note = f"\n[{len(frame.columns) - PREVIEW_COLS} more columns not shown]"
        return _capped(
            f"first {len(clipped)} rows of {target.name}:\n"
            + clipped.to_string(max_colwidth=24) + note
        )

    def search_document(self, path: str, phrase: str) -> str:
        """Find a phrase in a document, with page numbers for PDFs.

        Searches the raw content, never this module's own wrappers or error
        text. PDFs are scanned page by page up to MAX_SEARCH_PAGES; other
        readable files are searched within the same byte bound read_document
        uses, and the answer says how much was searched.
        """
        target = self._inside(path)
        if not target.is_file():
            return f"{path!r} is not a file in this survey."
        phrase = str(phrase).strip()
        if not phrase:
            return "give a phrase to search for."
        needle = phrase.lower()
        matches: list[str] = []
        ext = target.suffix.lower()

        def collect(text: str, prefix: str = "") -> None:
            low = text.lower()
            start = 0
            while (hit := low.find(needle, start)) != -1:
                snippet = " ".join(
                    text[max(0, hit - 80): hit + len(phrase) + 80].split()
                )
                matches.append(f"{prefix}...{snippet}...")
                start = hit + len(phrase)
                if len(matches) >= MAX_SEARCH_MATCHES:
                    return

        try:
            if ext == ".pdf":
                from pypdf import PdfReader  # noqa: PLC0415

                reader = PdfReader(str(target))
                scanned = 0
                for number, page in enumerate(
                    reader.pages[:MAX_SEARCH_PAGES], start=1
                ):
                    scanned = number
                    collect(page.extract_text() or "", prefix=f"page {number}: ")
                    if len(matches) >= MAX_SEARCH_MATCHES:
                        break
                where = f"{scanned} of {len(reader.pages)} pages scanned"
            elif ext == ".docx":
                import docx  # noqa: PLC0415

                document = docx.Document(str(target))
                collect("\n".join(p.text for p in document.paragraphs))
                where = "the whole document"
            elif ext in {".txt", ".csv", ".tsv", ".md", ".log", ".json"}:
                with target.open("rb") as handle:
                    raw = handle.read(MAX_TEXT_CHARS * 4)
                    more = bool(handle.read(1))
                collect(raw.decode("utf-8", errors="replace"))
                where = ("the first part of the file; it continues past the "
                         "search bound" if more else "the whole file")
            else:
                return (f"no reader for {ext!r}, so it cannot be searched. "
                        "This tool searches .pdf, .docx, and plain-text files.")
        except Exception as exc:
            return f"could not search {path!r}: {type(exc).__name__}: {exc}"

        capped_note = (
            f" (stopped at {MAX_SEARCH_MATCHES} matches)"
            if len(matches) >= MAX_SEARCH_MATCHES else ""
        )
        if not matches:
            return f"{phrase!r} was not found in {target.name} ({where})."
        return _capped(
            f"{phrase!r} in {target.name} ({where}){capped_note}:\n"
            + "\n".join(matches)
        )

    # -- Stata in the loop -------------------------------------------------
    # The guard is stata_exec.run_guarded. This is its chat face: the gate,
    # the typed yes, and the stata_run entry in the data log.

    def _stata_exe(self) -> str:
        """Where Stata lives: the STATA_EXE setting, then the macOS default."""
        exe = str(gld_settings.get("STATA_EXE", "") or "").strip()
        if exe and Path(exe).is_file():
            return exe
        mac = Path("/Applications/Stata/StataMP.app/Contents/MacOS/stata-mp")
        return str(mac) if mac.is_file() else ""

    def run_stata(self, code: str = "", do_file: str = "", sha256: str = "",
                  timeout_minutes=None, confirm=input) -> str:
        """Run Stata code against this survey, behind one typed yes.

        Two input forms, and exactly one must be given. Inline ``code``
        is shown IN FULL in the confirmation panel, so it is capped: a
        longer program must come as ``do_file`` plus its ``sha256``. The
        do-file must sit under the survey's Work folder; its text is
        read once, verified against the given checksum, and that exact
        text is what runs, so the panel can never bless one file and run
        another. Either way the code is linted first and every flagged
        line is named in the refusal; a refusal never opens the gate.

        The gate itself makes control characters visible, and a run with
        no keyboard (EOF at the prompt) is a recorded no. What the run
        did lands in the data log as a stata_run entry: the code hash,
        the informational exit code, the r() codes, the files created in
        the scratch, and the before/after inventories. A file the run added
        inside a misplaced archive is named in the reply, with the place it
        belongs (see _misplaced_data_archive).
        """
        if self.metadata_dir is None:
            return _NO_LOG_HOME
        code = str(code or "")
        do_file = str(do_file or "").strip()
        if bool(code.strip()) == bool(do_file):
            return ("give exactly one of code (inline Stata commands) or "
                    "do_file (a .do under the survey's Work folder, with "
                    "its sha256).")

        if do_file:
            target = self._inside(do_file)
            if not target.is_file():
                return f"{do_file!r} is not a file in this survey."
            rel = target.relative_to(self.root)
            if "Work" not in rel.parts:
                return ("refusing: a do-file for run_stata must sit under "
                        "the survey's Work folder, and "
                        f"{rel.as_posix()!r} does not.")
            digest = _sha256(target)
            given = str(sha256 or "").strip().lower()
            if not given:
                return ("the do-file form requires its sha256, so the "
                        "panel pins exactly what runs. Get it with "
                        f"file_hash, then call again. ({rel.as_posix()} "
                        f"is {digest}.)")
            if given != digest:
                return ("refusing: the sha256 does not match. Given "
                        f"{given}, but {rel.as_posix()} is {digest}. "
                        "Re-read the file and call again.")
            code_text = target.read_text(encoding="utf-8", errors="replace")
            shown = [f"  do-file: {rel.as_posix()}",
                     f"  sha256 (verified): {digest}",
                     f"  {len(code_text.splitlines())} line(s)"]
        else:
            if len(code) > STATA_MAX_INLINE_CHARS:
                return (f"the inline code is {len(code)} characters and the "
                        f"panel shows at most {STATA_MAX_INLINE_CHARS} in "
                        "full. Write it to a do-file under Work, take its "
                        "sha256 with file_hash, and call run_stata with "
                        "do_file and sha256.")
            code_text = code
            digest = hashlib.sha256(code_text.encode("utf-8")).hexdigest()
            shown = [f"  code sha256: {digest}",
                     "  --- the code, in full ---"] + code_text.splitlines()

        # Lint before the gate. A program the guard refuses is refused
        # here, with every flagged line named, and the person is never
        # asked to bless it.
        flagged = stata_exec.lint(code_text)
        if flagged:
            listed = "\n".join(f"  line {f['line']}: {f['text']}"
                               f"  [{f['reason']}]" for f in flagged)
            return ("refusing to run this code. The guard flagged "
                    f"{len(flagged)} line(s):\n{listed}\n"
                    "Remove the flagged commands; saves are legal only "
                    "into a tempfile macro declared in the same code.")

        exe = self._stata_exe()
        if not exe:
            return ("Stata was not found on this machine. Set STATA_EXE "
                    "(harmonization-readiness --configure), then call "
                    "run_stata again.")

        try:
            minutes = int(timeout_minutes or STATA_BUDGET_MINUTES)
        except (TypeError, ValueError):
            minutes = STATA_BUDGET_MINUTES
        minutes = max(1, min(minutes, STATA_BUDGET_MINUTES_MAX))

        lines = ["RUN STATA on this survey, in batch:"] + shown + [
            f"  budget: {minutes} minute(s); on expiry the Stata process "
            "is killed and the partial log is kept",
            "  Stata CAN write files. The raw Data folders are set "
            "read-only for the run, the working folder is the",
            "  Work stata_scratch folder, and the run log records every "
            "file the run creates plus the before/after",
            "  inventory of the survey tree. The lint flagged no line; "
            "the typed yes covers the residual risk.",
        ]

        def eof_is_no(prompt: str) -> str:
            try:
                return confirm(prompt)
            except EOFError:
                # A run with no keyboard is a no, and a no is a decision
                # the log keeps.
                return ""

        if not ui.gate_confirm("run this Stata code", lines, eof_is_no):
            self._record_decline(f"run stata code {digest[:8]}", "Data/")
            return "the person at the keyboard did not confirm; nothing ran."

        # A trailing newline forces the text form: a one-line command that
        # happens to end in ".do" must never be re-read as a path.
        if not code_text.endswith("\n"):
            code_text += "\n"
        result = stata_exec.run_guarded(self.root, code_text, exe,
                                        timeout_seconds=minutes * 60)

        if result.get("refused"):
            listed = "\n".join(f"  line {f['line']}: {f['text']}"
                               f"  [{f['reason']}]"
                               for f in result.get("flagged_lines", []))
            return ("the guard refused the staged code; nothing ran:\n"
                    + listed)

        diff = result.get("inventory_diff") or {}
        outside = sorted(set(diff.get("added", []))
                         | set(diff.get("removed", []))
                         | set(diff.get("changed", [])))
        window = result.get("data_readonly_window") or {}
        outcome = "timed_out" if result.get("timed_out") else "done"
        log = self._run_log("Data/")
        if log is not None:
            log.record(
                "stata_run", actor="person via chat", outcome=outcome,
                code_sha256=result.get("code_sha256"),
                do=(Path(result["staged_do"]).name
                    if result.get("staged_do") else None),
                exit=result.get("exit"),
                timed_out=True if result.get("timed_out") else None,
                budget_minutes=minutes,
                log=(Path(result["log_path"]).name
                     if result.get("log_path") else None),
                r_codes=result.get("r_codes") or None,
                scratch_new=result.get("scratch_created") or [],
                data_stata_before=diff.get("data_stata_before"),
                data_stata_after=diff.get("data_stata_after"),
                changed_outside_work=outside,
                readonly_applied=window.get("applied"),
                readonly_paths=window.get("paths"),
                duration_seconds=result.get("duration_seconds"),
            )

        parts = [f"ran {Path(result['staged_do']).name} "
                 f"(exit {result.get('exit')}, informational; trust the "
                 "r() codes and the log, not the exit code)"]
        if result.get("timed_out"):
            parts.append(f"not verified: timed out after {minutes} "
                         "minute(s); the partial log was kept")
        if result.get("error"):
            parts.append(str(result["error"]))
        codes = result.get("r_codes") or []
        if codes:
            parts.append("error codes in the log: "
                         + ", ".join(f"r({c})" for c in codes))
        parts.append(f"log: {result.get('log_path') or 'no log was written'}")
        created = result.get("scratch_created") or []
        parts.append("new in the scratch: "
                     + (", ".join(created) if created else "nothing"))
        parts.append("the survey tree outside Work is unchanged" if not outside
                     else "CHANGED OUTSIDE WORK: " + ", ".join(outside))
        # Stata code can write through commands the lint does not flag,
        # such as export or log using, so a path check cannot refuse the run
        # before it starts. The inventory shows every file the run added,
        # and a file that landed in a misplaced archive is named here.
        landed: dict[str, list[str]] = {}
        for added in sorted(diff.get("added", [])):
            folder = (self.root / str(added)).parent
            found = _find_misplaced_archive(self.root, folder)
            if found is not None:
                landed.setdefault(_data_archive_home(*found),
                                  []).append(str(added).replace("\\", "/"))
        for home, files in landed.items():
            parts.append("IN A MISPLACED ARCHIVE: " + ", ".join(files) + ". "
                         f"{ARCHIVE_RULE} Move these files to {home}.")
        tail = result.get("log_tail") or ""
        reply = "\n".join(parts)
        if tail:
            reply += "\n--- end of the log ---\n" + tail
        return _capped(reply)

    # -- the merge investigation record -------------------------------------

    def _investigations_path(self) -> Path | None:
        if self.metadata_dir is None:
            return None
        return self.metadata_dir / MERGE_INVESTIGATIONS_FILENAME

    def _load_investigations(self) -> dict:
        return _load_investigations_blob(self._investigations_path())

    def _save_investigations(self, blob: dict) -> None:
        _save_investigations_blob(self.metadata_dir, blob,
                                  self._survey_id())

    def record_hypothesis(self, pair: str, hypothesis: str, evidence: str,
                          override=False) -> str:
        """Record one merge hypothesis BEFORE its run.

        The record is the discipline: a hypothesis with no written
        evidence is a shape guess, and a run before the record leaves no
        trace when it dead-ends. ``evidence`` must be something other
        than a value-shape overlap: a variable label, questionnaire
        text, or the shape of a lookup file. The bound is
        MAX_HYPOTHESES_PER_PAIR per pair; the next one is refused unless
        ``override`` is true, which the person at the keyboard must have
        asked for in words.
        """
        if self.metadata_dir is None:
            return _NO_LOG_HOME
        pair_key = _normalize_pair(pair)
        if not pair_key:
            return "name the pair, for example 'person.dta + household.dta'."
        hypothesis = " ".join(str(hypothesis).split())
        evidence = " ".join(str(evidence).split())
        if not hypothesis:
            return "state the hypothesis: the merge direction and the key."
        if not evidence:
            return ("refusing: the evidence field is required, and it must "
                    "be non-shape evidence - a variable label, "
                    "questionnaire text, or a lookup file's shape. A "
                    "value-shape overlap alone is what the static check "
                    "already measured.")
        if evidence.lower() == hypothesis.lower():
            return ("refusing: the evidence repeats the hypothesis. Name "
                    "the label, document text, or lookup shape that "
                    "supports it.")
        blob = self._load_investigations()
        home = None
        for investigation in blob["investigations"]:
            if investigation.get("pair") == pair_key:
                home = investigation
                break
        if home is None:
            home = {"pair": pair_key, "hypotheses": []}
            blob["investigations"].append(home)
        # The playbook bound is a human budget. Entries the interpretation
        # step recorded carry source="interpretation" and stay out of the
        # count, so a model run never drains the hypotheses a person may
        # still record for the pair. The number stays unique across all
        # entries, because record_outcome looks an entry up by it.
        count = sum(1 for entry in home["hypotheses"]
                    if entry.get("source") in (None, "person"))
        if count >= MAX_HYPOTHESES_PER_PAIR and not _is_true(override):
            return (f"refusing: {pair_key} already has {count} "
                    f"person-recorded hypothesis(es), and the playbook "
                    f"bound is {MAX_HYPOTHESES_PER_PAIR} per pair. Ask the "
                    "person whether to continue; only their explicit yes "
                    "in the conversation justifies calling again with "
                    "override=true.")
        entry = {
            "number": len(home["hypotheses"]) + 1,
            "hypothesis": hypothesis[:600],
            "evidence": evidence[:600],
            "recorded_utc": runlog.utc_now(),
            "outcome": "not yet run",
        }
        if count >= MAX_HYPOTHESES_PER_PAIR:
            entry["override"] = True
        home["hypotheses"].append(entry)
        self._save_investigations(blob)
        log = self._run_log("Data/")
        if log is not None:
            log.record("hypothesis", actor="chat", pair=pair_key,
                       number=entry["number"],
                       hypothesis=entry["hypothesis"][:200],
                       evidence=entry["evidence"][:200])
        # The number and the person position differ when interpretation
        # entries share the pair. The reply then says both, so "4 of 3"
        # never appears for a person whose budget still has room.
        if entry["number"] == count + 1:
            head = (f"recorded hypothesis {entry['number']} of "
                    f"{MAX_HYPOTHESES_PER_PAIR} for {pair_key}")
        else:
            head = (f"recorded hypothesis {entry['number']} for {pair_key} "
                    f"(person hypothesis {count + 1} of "
                    f"{MAX_HYPOTHESES_PER_PAIR})")
        return (f"{head} in "
                f"{MERGE_INVESTIGATIONS_FILENAME}. Now run the merge with "
                "run_stata (its own typed yes) and record the outcome "
                "either way with record_outcome.")

    def record_outcome(self, pair: str, number, outcome: str,
                       measurement: str, code_sha256: str = "") -> str:
        """Close one hypothesis with what the run measured.

        Both outcomes are documented, per the playbook: "verified" with
        the measured _merge counts and caveats, or "dead_end" with why,
        so the next person does not repeat the hunt. A person-level
        merge counts as verified only after its falsification
        measurement: say in ``measurement`` how a shared non-key column
        agreed across matched rows.
        """
        if self.metadata_dir is None:
            return _NO_LOG_HOME
        pair_key = _normalize_pair(pair)
        outcome = str(outcome).strip().lower()
        measurement = " ".join(str(measurement).split())
        if outcome not in HYPOTHESIS_OUTCOMES:
            return ("outcome must be one of "
                    + ", ".join(HYPOTHESIS_OUTCOMES) + ".")
        if not measurement:
            return ("refusing: the measurement field is required - the "
                    "_merge counts and caveats for a verified merge, or "
                    "what was tried and what the log said for a dead end.")
        try:
            number = int(number)
        except (TypeError, ValueError):
            return "give the hypothesis number, as record_hypothesis said it."
        blob = self._load_investigations()
        entry = None
        for investigation in blob["investigations"]:
            if investigation.get("pair") != pair_key:
                continue
            for hypothesis in investigation.get("hypotheses", []):
                if hypothesis.get("number") == number:
                    entry = hypothesis
                    break
        if entry is None:
            return (f"no recorded hypothesis {number} for {pair_key}. "
                    "record_hypothesis comes FIRST, before any run.")
        entry["outcome"] = outcome
        entry["measurement"] = measurement[:600]
        entry["outcome_utc"] = runlog.utc_now()
        if str(code_sha256 or "").strip():
            entry["code_sha256"] = str(code_sha256).strip()
        self._save_investigations(blob)
        log = self._run_log("Data/")
        if log is not None:
            if outcome == "verified":
                log.record("merge_verified", actor="chat", pair=pair_key,
                           number=number, measurement=measurement[:200],
                           code_sha256=entry.get("code_sha256"))
            else:
                log.record("merge_failed", actor="chat", pair=pair_key,
                           number=number, why=measurement[:200],
                           code_sha256=entry.get("code_sha256"))
        step = ("propose the assembly addition with log_proposal, save "
                "still off, with the measured caveats"
                if outcome == "verified"
                else "the dead end is documented, so the next person does "
                     "not repeat the hunt")
        return (f"hypothesis {number} for {pair_key} is {outcome}: "
                f"{measurement[:200]}. Next: {step}.")

    # -- the interpretation step (billable, its own typed yes) --------------

    def interpret_datasets(self, confirm=input, module=None, adapter=None,
                           analyze=None) -> str:
        """Ask the model to propose merge or append keys, behind a typed yes.

        The person-triggered second opinion: it runs on a connected
        survey too. The model reads metadata and document text only,
        never raw data values. Every proposal is measured by the free
        static check before anything is recorded; the measurement
        decides, never the model. The measured proposals land in
        merge_investigations.json tagged source="interpretation", and
        the data log gets one "interpretation" entry.

        ``module``, ``adapter`` and ``analyze`` exist so tests can
        inject fakes. No test makes a billable call.
        """
        if self.metadata_dir is None:
            return _NO_LOG_HOME
        stata_dir = find_stata_dir(self.root)
        datasets = (sorted(path for path in stata_dir.glob("*.dta")
                           if path.is_file()) if stata_dir is not None else [])
        if len(datasets) < 2:
            return (f"Data/Stata holds {len(datasets)} dataset(s), and a "
                    "relationship needs two. Nothing ran and nothing was "
                    "spent.")
        if module is None:
            module = _load_interpret_datasets()
        if module is None:
            return ("the interpretation module could not be loaded; "
                    "nothing ran and nothing was spent.")
        backend = None
        if adapter is None:
            backend = _model_backend()
            if backend is None:
                return ("no model backend is reachable (WB_TEAM_NAME is "
                        "not set and ANTHROPIC_API_KEY is not set), so "
                        "the interpretation cannot run. Nothing was "
                        "spent.")
        ui.confirm_panel("interpret datasets", [
            "The chat proposes to ASK THE MODEL to read the documents "
            "and propose merge or append keys:",
            f"  {len(datasets)} dataset(s); the model sees metadata and "
            "document text only, never raw data values.",
            "  The ceiling is ONE billable packet call for the whole "
            "survey, plus the adapter's own repair budget.",
            "  Every proposal is measured by the free static check "
            "before it is recorded; the measurement decides.",
            "Yes, y or yeah all mean yes. Anything else means no, "
            "including Enter.",
        ])
        try:
            answer = confirm("  Type yes to spend the model call: ")
        except EOFError:
            # A run with no keyboard is a no, and a no is a decision
            # the log keeps.
            answer = ""
        if not ui.is_yes(answer):
            self._record_decline(INTERPRET_SPEND_QUESTION, "Data/x")
            return ("the person at the keyboard did not confirm; nothing "
                    "ran and nothing was spent.")
        if adapter is None:
            build = getattr(module, "build_adapter", None)
            if build is None:
                return ("the interpretation module has no build_adapter, "
                        "so no adapter exists to call. Nothing ran and "
                        "nothing was spent.")
            try:
                adapter = build(backend)
            except Exception as exc:
                return ("the adapter could not be built, so nothing ran: "
                        f"{type(exc).__name__}: {exc}")
        try:
            outcome = module.run_interpretation(stata_dir,
                                                self.metadata_dir,
                                                adapter, self.root)
        except Exception as exc:
            return ("the interpretation failed before any result: "
                    f"{type(exc).__name__}: {exc}")
        outcome = outcome if isinstance(outcome, dict) else {}
        status = str(outcome.get("status") or "")
        calls = int(outcome.get("calls_made") or 0)
        cache_hits = int(outcome.get("cache_hits") or 0)
        hypotheses = [h for h in (outcome.get("hypotheses") or [])
                      if isinstance(h, dict)]
        sure = sum(1 for h in hypotheses
                   if str(h.get("certainty")) == "sure")
        unsure = len(hypotheses) - sure
        log = self._run_log("Data/")
        if log is not None:
            log.record("interpretation", actor="chat", status=status,
                       datasets=len(datasets),
                       proposals=len(hypotheses), sure=sure,
                       unsure=unsure, cache_hits=cache_hits,
                       calls_made=calls)
        if status == "no_readable_documents":
            return ("no readable document was found, so the "
                    "interpretation made zero model calls. Nothing was "
                    "spent and the record is unchanged.")
        if status == "model_call_failed":
            return (f"the model call failed after {calls} call(s); "
                    "nothing was applied and the shapes verdict stands.")
        if status == "model_output_invalid":
            return ("the model's answer did not fit the schema and was "
                    f"refused whole after {calls} call(s); nothing was "
                    "applied and the shapes verdict stands.")
        if not hypotheses:
            return (f"the model proposed nothing for {len(datasets)} "
                    f"dataset(s) in {calls} call(s); the record is "
                    "unchanged.")
        if analyze is None:
            analyze = _measure_with_static_check
        try:
            report = analyze(stata_dir, hypotheses)
        except Exception as exc:
            return (f"the measurement failed: {type(exc).__name__}: "
                    f"{exc}. No proposal was recorded; the sidecars hold "
                    "the unmeasured proposals.")
        if report is None:
            return (f"{len(hypotheses)} proposal(s) came back, but the "
                    "static check module could not be loaded, so nothing "
                    "was measured or recorded. The sidecars hold the "
                    "unmeasured proposals.")
        results = _measured_results(hypotheses, report)
        recorded = record_interpretation_results(self.metadata_dir,
                                                 results)
        confirmed = sum(1 for r in results
                        if r.get("outcome") == "confirmed")
        rejected = len(results) - confirmed
        parts = [
            f"the interpretation proposed {len(hypotheses)} key(s) "
            f"({sure} sure, {unsure} unsure) over {len(datasets)} "
            "dataset(s).",
            f"The static measurement confirmed {confirmed} and rejected "
            f"{rejected}.",
            recorded,
            f"Model calls made: {calls}"
            + (f"; {cache_hits} answer(s) came from the cache."
               if cache_hits else "."),
            "A confirmed proposal stays open until a Stata run proves "
            "it. The detail is in dataset_interpretation.json and .md.",
        ]
        return _capped(" ".join(parts))


def _normalize_pair(pair: str) -> str:
    """One canonical name for a pair, so 'a + b' and 'b + a' count together.

    A single file name is a valid "pair" too: the within-file padding
    study (the PHL case) is an investigation with one member.
    """
    parts = [part.strip() for part in str(pair).split("+")]
    parts = [part for part in parts if part]
    return " + ".join(sorted(parts, key=str.lower))


def _is_true(value) -> bool:
    """An explicit override, from a model that may send a string."""
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1"}
    return bool(value)


def _render_investigations_md(blob: dict, survey_id: str) -> str:
    """merge_investigations.md, rebuilt whole from the JSON on every write."""
    lines = [
        f"# Merge investigations: {survey_id}",
        "",
        f"Updated {blob.get('updated_utc', '')}. Rendered from "
        f"`{MERGE_INVESTIGATIONS_FILENAME}`; edit that file's tools, "
        "never this file.",
        f"The playbook is `{PLAYBOOK_POINTER}`: evidence before "
        "hypothesis, one typed yes per run, at most "
        f"{MAX_HYPOTHESES_PER_PAIR} hypotheses per pair, both outcomes "
        "documented.",
        "",
    ]
    investigations = blob.get("investigations", [])
    if not investigations:
        lines += ["No investigation has been recorded yet.", ""]
        return "\n".join(lines)
    for investigation in investigations:
        lines.append(f"## {investigation.get('pair', '?')}")
        lines.append("")
        for entry in investigation.get("hypotheses", []):
            outcome = entry.get("outcome", "not yet run")
            word = {"verified": "VERIFIED", "dead_end": "dead end"}.get(
                outcome, outcome)
            lines.append(f"### Hypothesis {entry.get('number', '?')} - "
                         f"{word}")
            lines.append("")
            lines.append(f"- hypothesis: {entry.get('hypothesis', '')}")
            lines.append(f"- evidence: {entry.get('evidence', '')}")
            lines.append(f"- recorded: {entry.get('recorded_utc', '')}")
            if entry.get("source") == INTERPRETATION_SOURCE:
                lines.append("- source: the interpretation step; the "
                             "static check measured it, and it does not "
                             "count against the per-pair bound")
            elif entry.get("source") == AGENT_SOURCE:
                lines.append("- source: the assembly agent; the static "
                             "check measured it, and it does not count "
                             "against the per-pair bound")
            if entry.get("override"):
                lines.append("- recorded past the playbook bound, on an "
                             "explicit human override")
            if entry.get("measurement"):
                # A confirmed interpretation entry carries a measurement
                # but no outcome_utc yet: the note dates from the record.
                when = (entry.get("outcome_utc")
                        or entry.get("recorded_utc", ""))
                lines.append(f"- measured: {entry['measurement']} "
                             f"({when})")
            if entry.get("code_sha256"):
                lines.append(f"- do code sha256: {entry['code_sha256']}")
            lines.append("")
    return "\n".join(lines)


def _load_investigations_blob(path: Path) -> dict:
    """The merge investigation record, or a fresh one.

    The same tolerance the chat always had: a missing file starts a new
    record, and a corrupt one starts a new record that says so.
    """
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(blob, dict):
            raise ValueError("not an object")
    except FileNotFoundError:
        blob = {}
    except (ValueError, OSError):
        blob = {"note": "the previous file was corrupt; starting a new "
                        "record"}
    blob.setdefault("schema", 1)
    blob.setdefault("investigations", [])
    return blob


def _save_investigations_blob(metadata_dir: Path, blob: dict,
                              survey_id: str) -> None:
    """Write the record atomically and rebuild the .md beside it."""
    blob["updated_utc"] = runlog.utc_now()
    blob["playbook"] = PLAYBOOK_POINTER
    _write_json_atomic(Path(metadata_dir) / MERGE_INVESTIGATIONS_FILENAME,
                       blob)
    md = Path(metadata_dir) / MERGE_INVESTIGATIONS_MD
    md.write_text(_render_investigations_md(blob, survey_id),
                  encoding="utf-8")


def _survey_id_near(metadata_dir: Path) -> str:
    """The survey id read from the folder names above the metadata dir.

    The metadata folder sits inside the survey's own tree, so an
    ancestor carries the CCC_YYYY_Survey name. When none does (a test
    scratch folder), the metadata folder's own name stands in.
    """
    metadata_dir = Path(metadata_dir)
    for folder in (metadata_dir, *metadata_dir.resolve().parents):
        match = re.match(r"([A-Za-z]{3}_\d{4}_[A-Za-z0-9-]+)_V\d+",
                         folder.name)
        if match:
            return match.group(1)
    return metadata_dir.name


def _hypothesis_text(result: dict) -> str:
    """One plain sentence naming the proposed relationship."""
    kind = str(result.get("kind") or "merge")
    left = str(result.get("left") or "?")
    right = str(result.get("right") or "?")
    if kind == "append":
        return f"append {left} and {right}"
    left_key = [str(c) for c in (result.get("left_key") or [])]
    right_key = [str(c) for c in (result.get("right_key") or [])]
    if not left_key or not right_key:
        return f"merge {left} with {right} (no key named)"
    key = ", ".join((a if a == b else f"{a}={b}")
                    for a, b in zip(left_key, right_key))
    text = f"merge {left} with {right} on {key}"
    expected = result.get("expected")
    if expected:
        text += f" (expected {expected})"
    return text


def record_interpretation_results(metadata_dir, results,
                                  source=INTERPRETATION_SOURCE) -> str:
    """Write the model step's measured proposals into the record.

    The module-level face of the investigation machinery, so the
    pipeline can record without a chat session. Each item in
    ``results`` is a hypothesis object (kind, left, right, left_key,
    right_key, expected, certainty, evidence) plus what the static
    measurement said about it: ``outcome`` is "confirmed" or
    "rejected", and ``measurement`` is the honest report line.

    ``source`` names the step that proposed the hypotheses:
    "interpretation" (the default) or "agent". Every entry is stamped
    with it, so a model entry never counts against the person's
    per-pair bound. A rejected proposal closes as dead_end with the
    measurement text. A confirmed one stays "not yet run" with the
    measurement noted; only an F7 verify pass or a chat run closes it
    verified. A confirmed_superseded proposal arrives here already
    marked "confirmed" by _measured_results, so it is filed open. An
    item with outcome "refused" (the running-id tripwire) is not
    recorded and the reply routes it to a person. An item with no
    measured outcome is not recorded, and the reply says how many were
    left out.
    """
    metadata_dir = Path(metadata_dir)
    source = str(source or INTERPRETATION_SOURCE)
    items = [item for item in (results or []) if isinstance(item, dict)]
    if not items:
        return (f"the {source} had no measured proposals to record; "
                f"{MERGE_INVESTIGATIONS_FILENAME} is unchanged.")
    blob = _load_investigations_blob(
        metadata_dir / MERGE_INVESTIGATIONS_FILENAME)
    recorded = confirmed = rejected = skipped = refused = 0
    for item in items:
        outcome = str(item.get("outcome") or "").strip().lower()
        pair_key = _normalize_pair(
            f"{item.get('left') or ''} + {item.get('right') or ''}")
        if outcome == "refused" and pair_key:
            refused += 1
            continue
        if outcome not in ("confirmed", "rejected") or not pair_key:
            skipped += 1
            continue
        home = None
        for investigation in blob["investigations"]:
            if investigation.get("pair") == pair_key:
                home = investigation
                break
        if home is None:
            home = {"pair": pair_key, "hypotheses": []}
            blob["investigations"].append(home)
        evidence = " ".join(str(item.get("evidence") or "").split())
        measurement = " ".join(str(item.get("measurement") or "").split())
        entry = {
            "number": len(home["hypotheses"]) + 1,
            "source": source,
            "hypothesis": _hypothesis_text(item)[:600],
            "evidence": (evidence or "the model cited no text")[:600],
            "certainty": str(item.get("certainty") or "unsure"),
            "recorded_utc": runlog.utc_now(),
        }
        if outcome == "rejected":
            entry["outcome"] = "dead_end"
            entry["measurement"] = (measurement
                                    or "rejected by the static "
                                       "measurement")[:600]
            entry["outcome_utc"] = runlog.utc_now()
            rejected += 1
        else:
            entry["outcome"] = "not yet run"
            entry["measurement"] = (measurement
                                    or "confirmed by the static "
                                       "measurement; not yet proven by "
                                       "a run")[:600]
            confirmed += 1
        home["hypotheses"].append(entry)
        recorded += 1
    if recorded:
        _save_investigations_blob(metadata_dir, blob,
                                  _survey_id_near(metadata_dir))
    reply = (f"recorded {recorded} measured proposal(s) from the "
             f"{source} in {MERGE_INVESTIGATIONS_FILENAME}: "
             f"{confirmed} confirmed (open until a run proves them), "
             f"{rejected} rejected (closed as dead ends).")
    if refused:
        reply += (f" {refused} proposal(s) were refused by the "
                  "running-id tripwire and were not recorded; a person "
                  "must decide.")
    if skipped:
        reply += (f" {skipped} item(s) carried no measured outcome and "
                  "were not recorded.")
    return reply


def _short_name(value) -> str:
    """One comparable dataset name: the file name, lower case, no .dta."""
    name = Path(str(value or "")).name.lower()
    return name[:-4] if name.endswith(".dta") else name


CONTESTED_MEASUREMENT = ("confirmed by measurement; an edge on another "
                         "key stands; a person must choose")
REFUSED_MEASUREMENT = ("refused: the files look like append twins and "
                       "the key looks like a running row number; a "
                       "person must decide")


def _key_words(value) -> list[str]:
    """One comparable key list: each column name, lower case."""
    return [str(column).strip().lower() for column in (value or [])]


def _hyp_matches_listed(hypothesis: dict, listed: dict) -> bool:
    """True when a contested or refused entry names this hypothesis.

    The pair must match by short dataset name, and the key columns must
    match case-insensitively, in either orientation. An entry with no
    key on either side matches on the pair alone.
    """
    pair = {_short_name(hypothesis.get("left")),
            _short_name(hypothesis.get("right"))}
    if pair != {_short_name(listed.get("left")),
                _short_name(listed.get("right"))}:
        return False
    hyp_left = _key_words(hypothesis.get("left_key"))
    hyp_right = _key_words(hypothesis.get("right_key"))
    listed_left = _key_words(listed.get("left_key"))
    listed_right = _key_words(listed.get("right_key"))
    if not (hyp_left or hyp_right or listed_left or listed_right):
        return True
    if _short_name(hypothesis.get("left")) == _short_name(
            listed.get("left")):
        return hyp_left == listed_left and hyp_right == listed_right
    return hyp_left == listed_right and hyp_right == listed_left


def _measured_results(hypotheses, report,
                      accepted_sources=(INTERPRETATION_SOURCE,)
                      ) -> list[dict]:
    """Join each proposal with what the static measurement said.

    Reads only what the interface contract promises: every edge in the
    report carries found_by, and the report's hypotheses block carries
    the honest lines. A proposal whose edge carries a found_by in
    ``accepted_sources`` is confirmed; a proposal the block's
    "contested" list records as confirmed_superseded is confirmed with
    the note that another key stands; a proposal the "refused" list
    records is marked "refused" and never rejected; every other
    proposal is rejected. The line that names both files becomes the
    measurement text, with an honest fallback when no line does.
    """
    if isinstance(accepted_sources, str):
        accepted_sources = (accepted_sources,)
    accepted = {str(source) for source in (accepted_sources or ())}
    report = report if isinstance(report, dict) else {}
    links = [link for link in (report.get("links") or [])
             if isinstance(link, dict)]
    appends = [entry for entry in (report.get("appends") or [])
               if isinstance(entry, dict)]
    block = report.get("hypotheses")
    block = block if isinstance(block, dict) else {}
    lines = [str(line) for line in (block.get("lines") or [])]
    contested = [entry for entry in (block.get("contested") or [])
                 if isinstance(entry, dict)
                 and str(entry.get("result")) == "confirmed_superseded"]
    refused = [entry for entry in (block.get("refused") or [])
               if isinstance(entry, dict)]

    def confirmed_by_edge(left: str, right: str) -> bool:
        for link in links:
            if str(link.get("found_by") or "") not in accepted:
                continue
            if {left, right} == {_short_name(link.get("a")),
                                 _short_name(link.get("b"))}:
                return True
        for entry in appends:
            if str(entry.get("found_by") or "") not in accepted:
                continue
            names = {_short_name(name)
                     for name in (entry.get("members") or [])}
            names |= {_short_name(entry.get(key))
                      for key in ("a", "b") if entry.get(key)}
            if {left, right} <= names:
                return True
        return False

    results: list[dict] = []
    for hypothesis in hypotheses or []:
        if not isinstance(hypothesis, dict):
            continue
        left = _short_name(hypothesis.get("left"))
        right = _short_name(hypothesis.get("right"))
        named = next((line for line in lines
                      if left in line.lower() and right in line.lower()),
                     "")
        entry = dict(hypothesis)
        if any(_hyp_matches_listed(hypothesis, item) for item in refused):
            entry["outcome"] = "refused"
            entry["measurement"] = named or REFUSED_MEASUREMENT
        elif any(_hyp_matches_listed(hypothesis, item)
                 for item in contested):
            # The contested-pair rule: a measured-qualifying key on a
            # pair whose standing edge wins stays confirmed, so it is
            # filed open and never as a dead end.
            entry["outcome"] = "confirmed"
            entry["measurement"] = CONTESTED_MEASUREMENT
        else:
            confirmed = confirmed_by_edge(left, right)
            entry["outcome"] = "confirmed" if confirmed else "rejected"
            entry["measurement"] = named or (
                "confirmed by the static measurement; see "
                "dataset_relationships.md" if confirmed else
                "rejected by the static measurement; see "
                "dataset_relationships.md")
        results.append(entry)
    return results


def _summary_excerpt(text: str, limit: int = 6000) -> str:
    """data-check's screen output for the chat: whole when it fits.

    A long run is cut in the middle, never at the top: the first three
    lines are the status, the gate sentence and the tally. The footnotes
    are kept in full when they fit, because they are the findings, and
    the table rows are what goes. When even that is too long, the text is
    cut by characters and the end is kept. The old tail-only slice lost
    the status line on a survey of twenty datasets.
    """
    if len(text) <= limit:
        return text
    lines = text.splitlines()
    head = "\n".join(lines[:3])
    issues_at = next((i for i, line in enumerate(lines)
                      if line.startswith(("Issues (", "No issues"))), None)
    if issues_at is not None and issues_at > 3:
        block = "\n".join(lines[issues_at:])
        candidate = f"{head}\n[... {issues_at - 3} table lines cut ...]\n{block}"
        if len(candidate) <= limit:
            return candidate
    budget = limit - len(head) - 60
    if budget <= 0:
        return text[:limit] + f"\n[... {len(text) - limit} characters cut ...]"
    tail = text[-budget:]
    tail = tail[tail.find("\n") + 1:]
    # The newline after the head is written again, so it is not cut.
    cut = len(text) - len(head) - 1 - len(tail)
    return f"{head}\n[... {cut} characters cut ...]\n{tail}"


def _capped(text: str) -> str:
    if len(text) > MAX_TEXT_CHARS:
        return text[:MAX_TEXT_CHARS] + (
            f"\n\n[truncated, {len(text) - MAX_TEXT_CHARS} more characters]"
        )
    return text


def tool_schemas() -> list[dict]:
    """The survey tools in the chat's provider-neutral schema shape."""
    return [
        {
            "name": "list_files",
            "description": "List the files in one subfolder of the survey "
                           "(for example 'Data/Stata' or 'Doc'), with sizes.",
            "input_schema": {
                "type": "object",
                "properties": {"subfolder": {"type": "string"}},
                "required": [],
            },
        },
        {
            "name": "profile_dataset",
            "description": "Open one dataset inside the survey and return its "
                           "profile: rows, columns, and per-column summaries. "
                           "Same reduction data-check uses.",
            "input_schema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
        {
            "name": "compare_datasets",
            "description": "Compare two datasets inside the survey with "
                           "data-check's six-criteria engine. Returns the "
                           "verdict and the reasons.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path_a": {"type": "string"},
                    "path_b": {"type": "string"},
                },
                "required": ["path_a", "path_b"],
            },
        },
        {
            "name": "read_document",
            "description": "Extract the text of one document in the survey "
                           "(.pdf with page numbers, .docx, plain text such "
                           "as .txt, .csv, .tsv, .md or .json, or a located "
                           "format such as a DDI .xml codebook, .pptx, .odt, "
                           ".rtf, .html, .yaml or a syntax file, "
                           "where each piece of text starts with its location "
                           "in square brackets). "
                           "A PDF shows its first pages unless pages names "
                           "a range such as 3-9.",
            "input_schema": {
                "type": "object",
                "properties": {"path": {"type": "string"},
                               "pages": {"type": "string",
                                         "description": "one page or a range "
                                                        "of pages, e.g. 7 or 3-9; "
                                                        f"at most {MAX_PDF_PAGES} "
                                                        "pages per call"}},
                "required": ["path"],
            },
        },
        {
            "name": "log_proposal",
            "description": "Append one proposal to chat_proposals.md in the "
                           "metadata folder so a person can act on it later.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "proposal": {"type": "string"},
                },
                "required": ["title", "proposal"],
            },
        },
        {
            "name": "waive",
            "description": "Record that a person reviewed a file's finding and "
                           "it is not relevant to the GLD. Asks the person at "
                           "the keyboard to confirm before writing, and the "
                           "waiver voids itself if the file later changes. Use "
                           "only when the user explicitly asks to waive.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "target": {"type": "string",
                               "description": "the file the finding is about"},
                    "reason": {"type": "string"},
                },
                "required": ["target", "reason"],
            },
        },
        {
            "name": "revoke_waiver",
            "description": "Remove the ACTIVE waiver for one file, so the "
                           "finding it silenced returns on the next run. "
                           "Shows the original reason, and the person at "
                           "the keyboard must type yes before anything is "
                           "removed. Every recorded entry for the file is "
                           "removed together. Use only when the user "
                           "explicitly asks to revoke or remove a waiver.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "target": {"type": "string",
                               "description": "the waived file, as "
                                              "read_proposals lists it"},
                },
                "required": ["target"],
            },
        },
        {
            "name": "rename_file",
            "description": "Rename one file inside the survey, in place. The "
                           "person at the keyboard must type yes first, "
                           "nothing is ever overwritten, and the change is "
                           "recorded. It refuses a file inside an archive "
                           "folder in Data/Original or Data/Stata, because "
                           "archive folders belong directly in Data. Use only "
                           "when the user explicitly asked for the rename.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "new_name": {"type": "string",
                                 "description": "the new filename, not a path"},
                },
                "required": ["path", "new_name"],
            },
        },
        {
            "name": "move_file",
            "description": "Move one file into an existing folder inside the "
                           "survey, for example Doc/Questionnaires. The person "
                           "at the keyboard must type yes first, nothing is "
                           "ever overwritten, and the change is recorded. It "
                           "refuses a destination inside an archive folder in "
                           "Data/Original or Data/Stata, because archive "
                           "folders belong directly in Data. The place for "
                           "retired data files is Data/Archive. Use only when "
                           "the user explicitly asked for the move.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "destination": {"type": "string",
                                    "description": "an existing survey folder"},
                },
                "required": ["path", "destination"],
            },
        },
        {
            "name": "file_hash",
            "description": "The checksum of one file in the survey. The same "
                           "answer PowerShell's Get-FileHash gives, so a "
                           "person can check it by hand. Use it to decide "
                           "whether two files that look alike really are the "
                           "same before proposing to remove one, or to prove "
                           "a converted document came from the original. "
                           "Read-only.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string",
                             "description": "the file, relative to the survey"},
                    "algorithm": {"type": "string",
                                  "enum": ["sha256", "sha1", "md5", "sha512"],
                                  "description": "default sha256"},
                },
                "required": ["path"],
            },
        },
        {
            "name": "inspect_file",
            "description": "Say what one file in the survey really is: its "
                           "size, its SHA-256, the type its bytes show, "
                           "whether the content is text or binary, and a "
                           "bounded view of the content. Use it for a file "
                           "no reader opens, for a name that may not match "
                           "the content, and to tell two files apart. It is "
                           "read-only: it never writes, renames, converts "
                           "or unpacks. THE DATA RULE: you see the content "
                           "of a text file and of a document (PDF, Word, "
                           "Excel, PowerPoint, OpenDocument, RTF, an "
                           "image). Every other binary file gives metadata "
                           "only: its type, its size and its checksum, with "
                           "a note that says why. A file under a Data "
                           "folder at any depth, a file with a survey data "
                           "extension (" +
                           ", ".join(sorted(INSPECT_DATA_EXTENSIONS)) +
                           ") and a link that points at either of those "
                           "give metadata only too, whatever mode you ask "
                           "for and whatever the name says. So a .dta "
                           "renamed .txt gives you the facts and no "
                           "values. Survey data values never leave this "
                           "computer.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string",
                             "description": "the file, relative to the survey"},
                    "mode": {"type": "string",
                             "enum": list(file_inspect.MODES),
                             "description": "auto picks text or a binary "
                                            "view by the content; default "
                                            "auto"},
                    "max_bytes": {"type": "integer",
                                  "description": "content bytes to read; "
                                                 f"default {INSPECT_MAX_BYTES}"},
                    "max_output_chars": {
                        "type": "integer",
                        "description": "size of the answer; default and "
                                       f"ceiling {INSPECT_MAX_OUTPUT_CHARS}"},
                },
                "required": ["path"],
            },
        },
        {
            "name": "convert_document",
            "description": "Convert one document this pipeline cannot read "
                           "into a format it can: a .doc, or a damaged .rtf "
                           "or .odt, becomes .docx, a corrupted .xls becomes "
                           ".xlsx, and a .ppt becomes a PDF. Use it when a check "
                           "reports a document as unreadable. The "
                           "original is kept and moved into Doc/Archive, "
                           "nothing is deleted, nothing is overwritten, and "
                           "the person at the keyboard must type yes first. "
                           "Both changes are recorded. A file outside Doc "
                           "keeps its original in an Archive folder beside "
                           "it. So it refuses a file at any depth below "
                           "Data/Original or Data/Stata, because archive "
                           "folders belong directly in Data. A person "
                           "converts that file by hand and moves the "
                           "original to Data/Archive.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string",
                             "description": "the document, relative to the "
                                            "survey"},
                },
                "required": ["path"],
            },
        },
        {
            "name": "create_folder",
            "description": "Create one folder the GLD structure names, inside "
                           "the survey, for example "
                           "GEO_2024_LFS_V01_M/Doc/Questionnaires. Use it when "
                           "a check reports a required folder is missing. Only "
                           "the contract's folders are allowed, the person at "
                           "the keyboard must type yes first, nothing is "
                           "written into it, and the change is recorded. It "
                           "refuses a folder inside an archive folder in "
                           "Data/Original or Data/Stata, and a master or "
                           "harmonized folder inside a Data or Doc folder.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string",
                             "description": "the folder to create, relative to "
                                            "the survey"},
                },
                "required": ["path"],
            },
        },
        {
            "name": "split_pdf",
            "description": "Copy a page range out of a PDF into a NEW file "
                           "beside it, for example pulling a questionnaire "
                           "annex out of a report so it can live in "
                           "Doc/Questionnaires. Pages are the PDF's own "
                           "1-based numbers, the ones read_document reports. "
                           "The source is never changed or deleted, nothing "
                           "is overwritten, and the person at the keyboard "
                           "must type yes first.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "the PDF to copy from"},
                    "pages": {"type": "string",
                              "description": 'a range like "88-131", "5" or "1,4,9-12"'},
                    "new_name": {"type": "string",
                                 "description": "the new file name, ending in .pdf"},
                },
                "required": ["path", "pages", "new_name"],
            },
        },
        {
            "name": "apply_proposed_action",
            "description": "Do ONE numbered action from doc-check's "
                           "proposed_actions.json, exactly as the person "
                           "saw it on the screen: convert, archive a "
                           "duplicate, move the ReadMe, or file a rename. "
                           "Nothing is deleted, nothing is overwritten, "
                           "every change lands in the document log, and "
                           "the person at the keyboard must type yes "
                           "first. After doing actions, tell the person "
                           "to run doc-check again for a fresh screen.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "number": {"type": "integer",
                               "description": "the action's number n, as "
                                              "shown on the doc-check "
                                              "screen and in "
                                              "proposed_actions.json"},
                },
                "required": ["number"],
            },
        },
        {
            "name": "promote_doc",
            "description": "Copy the settled Doc (the files at the top of "
                           "Doc/Questionnaires and Doc/Technical, plus "
                           "waived files at the top of Doc) from the "
                           "master folder into the harmonized _A_GLD Doc "
                           "folder. Copy only: each file is "
                           "sha256-verified, nothing in the master moves "
                           "or changes, nothing is overwritten, nothing "
                           "is deleted, and the person at the keyboard "
                           "must type yes first. Works only after the "
                           "doc check's last recorded run ended PROCEED. "
                           "Use only when the user explicitly asks to "
                           "promote or copy the Doc folder.",
            "input_schema": {"type": "object", "properties": {},
                             "required": []},
        },
        {
            "name": "merge_pdfs",
            "description": "Join two or more PDFs, in the order given, into "
                           "one NEW file beside the first. Each source "
                           "becomes a bookmark and the reply says which "
                           "pages it landed on. No source is changed or "
                           "deleted, nothing is overwritten, and the person "
                           "at the keyboard must type yes first.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "paths": {"type": "array", "items": {"type": "string"},
                              "description": "the PDFs, in the order they should appear"},
                    "new_name": {"type": "string",
                                 "description": "the new file name, ending in .pdf"},
                },
                "required": ["paths", "new_name"],
            },
        },
        {
            "name": "read_proposals",
            "description": "What was already proposed and waived in earlier "
                           "sessions, so nothing is rediscovered.",
            "input_schema": {"type": "object", "properties": {}, "required": []},
        },
        {
            "name": "read_run_log",
            "description": "Read the survey's run log as plain sentences, "
                           "newest first: the data log or the doc log, "
                           "the same words data_log.md and doc_log.md "
                           "carry. Use it for questions like 'what "
                           "happened on the last run' and 'why is this "
                           "file marked WA': every run, waiver, decline, "
                           "rename and conversion is in here with its "
                           "reason. Read-only and free.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "which": {"type": "string",
                              "enum": ["data", "doc"],
                              "description": "which log to read"},
                    "last_n": {"type": "integer",
                               "description": "how many entries, newest "
                                              f"first; default "
                                              f"{RUN_LOG_DEFAULT_ENTRIES}, "
                                              f"max {RUN_LOG_MAX_ENTRIES}"},
                    "contains": {"type": "string",
                                 "description": "keep only the lines that "
                                                "hold this text, matched "
                                                "without case"},
                },
                "required": ["which"],
            },
        },
        {
            "name": "apply_label_proposals",
            "description": "List the writable label proposals for this "
                           "survey, or write a chosen subset into the "
                           "harmonizer workbook. Call with no numbers "
                           "to see the numbered list; call with "
                           "numbers like 1-3,7 or all to write those "
                           "labels behind one typed yes. Blank cells "
                           "only; the raw datasets are never touched.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "numbers": {
                        "type": "string",
                        "description": "empty to list; 1-3,7 or all "
                                       "to write",
                    },
                },
                "required": [],
            },
        },
        {
            "name": "survey_board",
            "description": "The portfolio board: one row per survey under "
                           "this chat's root folder, read from the "
                           "reports that already exist - check states, "
                           "pending counts, unresolved labels, waivers, "
                           "and the newest activity. Read-only and free; "
                           "it writes nothing into any survey. Use it "
                           "when the chat is rooted at a folder that "
                           "holds many surveys.",
            "input_schema": {"type": "object", "properties": {},
                             "required": []},
        },
        {
            "name": "rerun_check",
            "description": "Re-run data-check on this survey so the reports "
                           "refresh. Snapshots the old report first for "
                           "diff_reports. Report-only and safe; takes a moment.",
            "input_schema": {"type": "object", "properties": {}, "required": []},
        },
        {
            "name": "run_doc_check",
            "description": "Re-run the document check and read back the "
                           "fresh state: the mirror of rerun_check for "
                           "documents, for 'are we clear now / did the "
                           "change reflect' questions. Run it ONCE after a "
                           "batch of changes, not after every step; for a "
                           "question an earlier session already answered or "
                           "waived, read_proposals is free. The pre-count "
                           "names the cost before anything is spent: cached "
                           "answers are free, and fresh billable model "
                           "calls run only after the person at the "
                           "keyboard types yes.",
            "input_schema": {"type": "object", "properties": {}, "required": []},
        },
        {
            "name": "diff_reports",
            "description": "Compare the current data_check.json against the "
                           "newest snapshot: findings cleared, new, changed.",
            "input_schema": {"type": "object", "properties": {}, "required": []},
        },
        {
            "name": "assess_readiness",
            "description": "Assemble the one verdict for this survey - ready, "
                           "needs_human, or not_ready - from the data check, "
                           "the conversion state, the doc review, and the "
                           "active waivers. Writes readiness_assessment.json.",
            "input_schema": {"type": "object", "properties": {}, "required": []},
        },
        {
            "name": "tabulate_column",
            "description": "A frequency table of one column in a dataset, "
                           "like Stata's tab: each value with its count and "
                           "share. The right tool for code and label checks.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "column": {"type": "string"},
                },
                "required": ["path", "column"],
            },
        },
        {
            "name": "preview_rows",
            "description": "The first rows of a dataset with actual values, "
                           "capped in rows and columns. Sends raw microdata "
                           "values to the model provider.",
            "input_schema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
        {
            "name": "search_document",
            "description": "Find a phrase inside a document, with page "
                           "numbers for PDFs. Scans far more than "
                           "read_document shows, and says how much of the "
                           "file was searched.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "phrase": {"type": "string"},
                },
                "required": ["path", "phrase"],
            },
        },
        {
            "name": "run_stata",
            "description": "Run Stata code against this survey, in batch, "
                           "under the guard: the raw Data folders are set "
                           "read-only for the run, the working folder is "
                           "the Work scratch, the code is linted and every "
                           "flagged line is named, and the person at the "
                           "keyboard sees the FULL code and must type yes "
                           "first. The reply carries the informational "
                           "exit code, the r() codes, the log tail, and "
                           "what the run created. For a merge "
                           "investigation, record_hypothesis comes FIRST. "
                           "Use only when the user asked to run or "
                           "measure something in Stata.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "code": {"type": "string",
                             "description": "inline Stata commands, shown "
                                            "in full in the panel; at most "
                                            f"{STATA_MAX_INLINE_CHARS} "
                                            "characters"},
                    "do_file": {"type": "string",
                                "description": "a .do file under the "
                                               "survey's Work folder, for "
                                               "longer code; requires "
                                               "sha256"},
                    "sha256": {"type": "string",
                               "description": "the do-file's sha256, from "
                                              "file_hash, so the panel "
                                              "pins exactly what runs"},
                    "timeout_minutes": {"type": "integer",
                                        "description": "the per-do budget; "
                                                       f"default "
                                                       f"{STATA_BUDGET_MINUTES}"
                                                       ", max "
                                                       f"{STATA_BUDGET_MINUTES_MAX}"},
                },
                "required": [],
            },
        },
        {
            "name": "record_hypothesis",
            "description": "Record one merge hypothesis in "
                           "merge_investigations.json BEFORE running it. "
                           "Required: the pair, the hypothesis (direction "
                           "and key), and non-shape evidence - a variable "
                           "label, questionnaire text, or a lookup file's "
                           "shape, never a value-shape overlap alone. At "
                           f"most {MAX_HYPOTHESES_PER_PAIR} hypotheses per "
                           "pair; the next one is refused unless the "
                           "person explicitly said to continue "
                           "(override=true).",
            "input_schema": {
                "type": "object",
                "properties": {
                    "pair": {"type": "string",
                             "description": "the datasets under study, "
                                            "'a.dta + b.dta', or one file "
                                            "for a within-file study"},
                    "hypothesis": {"type": "string",
                                   "description": "the proposed merge: "
                                                  "direction and key "
                                                  "columns"},
                    "evidence": {"type": "string",
                                 "description": "the non-shape evidence "
                                                "that motivates it"},
                    "override": {"type": "boolean",
                                 "description": "true only after the "
                                                "person explicitly asked "
                                                "to pass the per-pair "
                                                "bound"},
                },
                "required": ["pair", "hypothesis", "evidence"],
            },
        },
        {
            "name": "record_outcome",
            "description": "Close one recorded hypothesis with what the "
                           "run measured: 'verified' with the _merge "
                           "counts and caveats (a person-level merge also "
                           "needs its falsification measurement - a "
                           "shared non-key column agreeing across matched "
                           "rows), or 'dead_end' with why, so the next "
                           "person does not repeat the hunt. Updates "
                           "merge_investigations.json and the run log.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "pair": {"type": "string"},
                    "number": {"type": "integer",
                               "description": "the hypothesis number"},
                    "outcome": {"type": "string",
                                "enum": list(HYPOTHESIS_OUTCOMES)},
                    "measurement": {"type": "string",
                                    "description": "the measured counts "
                                                   "and caveats, or the "
                                                   "reason it dead-ended"},
                    "code_sha256": {"type": "string",
                                    "description": "the sha256 of the code "
                                                   "that ran, from the "
                                                   "run_stata reply"},
                },
                "required": ["pair", "number", "outcome", "measurement"],
            },
        },
        {
            "name": "interpret_datasets",
            "description": "Ask the model to read the survey's documents "
                           "and propose merge or append keys, as a second "
                           "opinion beside the static shape check. "
                           "Billable: the person at the keyboard must "
                           "type yes first, and the ceiling is one packet "
                           "call for the whole survey plus the adapter's "
                           "own repair budget. Every proposal is measured "
                           "by the free static check before it is "
                           "recorded; the measurement decides, never the "
                           "model. Measured proposals land in "
                           "merge_investigations.json tagged "
                           "source=interpretation and never spend the "
                           "person's per-pair hypothesis budget. Use only "
                           "when the user explicitly asked for the "
                           "interpretation or a second opinion on the "
                           "dataset relationships.",
            "input_schema": {"type": "object", "properties": {},
                             "required": []},
        },
    ]
