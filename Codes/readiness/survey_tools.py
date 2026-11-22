"""Agent tools over one survey folder, for the readiness chat.

These are the hands the chat gets when it is given a survey root: list the
files, describe a dataset from its header, show the shapes of a column's
values, open a dataset's profile, compare two datasets, read a document's
text, tabulate a column, preview the first rows of a dataset, search
documents, inspect what a file really is, and run the review loop.

describe_dataset and value_shapes send no data value. describe_dataset reads
the file header only; value_shapes turns every letter into A and every digit
into 9 and sends shapes and counts. Other tools here do send values.
preview_rows sends the first rows of a dataset, actual values, at most
PREVIEW_ROWS rows and PREVIEW_COLS columns: the sneak peek at real rows.
tabulate_column sends a column's values with their counts. profile_dataset
and compare_datasets send the smallest, largest, mean and median of a
column. variable_profile sends the mean, the smallest and the largest value
of each variable, and the codes of each categorical variable with their
counts. read_document sends a plain-text file as it is, so a .csv, .tsv or
.txt dataset goes with its rows, and search_document sends the text around
each match in such a file. read_document also sends the text of the formats
doc_readers reads, such as a DDI .xml codebook or a syntax file, so an .asc
dataset goes with its rows too. inspect_file sends the first bytes of a text
file or a document outside a Data folder, so a .csv or .txt dataset kept
outside Data sends its first rows. A file under Data, a file with a survey
data extension, and every other binary file give only their type, size and
checksum (see THE DATA RULE below).

Some tools write into the metadata folder: log_proposal appends to the
proposals log, waive records a human-confirmed dismissal in waivers.json,
assess_readiness writes readiness_assessment.json, and rerun_check snapshots
the old report into history/ before refreshing it. The gated file verbs
(rename, move, copy, convert, create a folder, split, merge, write a note)
change survey files, each behind its own typed yes; nothing is ever deleted
or overwritten, and an edit of a note keeps the old version. An Archive
folder sits directly inside the folder of the files it holds:
Data/Original/Archive, Data/Stata/Archive, Doc/Technical/Archive and
Doc/Questionnaires/Archive (ARCHIVE_RULE). No file verb puts a file or a
folder inside a misplaced archive folder in Data/Original or Data/Stata
(see _misplaced_data_archive), and no file verb creates a new Data/Archive
or Doc/Archive (see _find_new_top_archive). An old Data/Archive or
Doc/Archive that a survey already has stays an archive. Every change and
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
  * NO HOUSEHOLD LIST. No tool here opens household-heads.csv, the file of
    hhid and pid that the head rule writes (added 2026-10-03). The answer
    is household_guard.REFUSAL. _inside, inspect_file, document_rows,
    write_readme and apply_proposed_action ask household_guard. The guard
    knows the list by its name and by its header line (guard round 2), so
    a copy with another name is refused too.
  * NO ROW VALUES. No tool here returns the content of a file that holds
    row values, such as a file of Work/harmonization/approved-values
    (added 2026-11-12). row_values_guard.holds_row_values is the one rule.
    _inside refuses such a file with row_values_guard.REASON, so no tool
    reads, searches, copies, moves or renames it. inspect_file answers in
    metadata mode: the size, the checksum and the reason. list_files still
    shows the name and the size.

read_pipeline_file and search_pipeline are the one exception to CONFINED.
They read the pipeline's own code and documents, not the survey, and they
are read-only. Their rules live in pipeline_source.py.
"""
from __future__ import annotations

import csv
import functools
import hashlib
import json
import math
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import file_inspect
import gld_settings
import household_guard
import pipeline_source
import readiness_rule
import row_values_guard
import runlog
import ui
from survey_paths import (find_stata_dir, free_archive_name, is_archived,
                          survey_folder_of)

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
# preview_rows' ceilings. It sends actual values, so one answer holds at
# most this many rows and columns of a dataset.
PREVIEW_ROWS = 15
PREVIEW_COLS = 25
# describe_dataset's ceilings. A survey file can carry thousands of
# variables and hundreds of value-label sets; one answer stays readable.
DESCRIBE_MAX_VARIABLES = 300
DESCRIBE_MAX_LABEL_SETS = 60
DESCRIBE_MAX_CODES = 40
DESCRIBE_MAX_TEXT = 80
DESCRIBE_MAX_SHEETS = 10
# value_shapes' rules. A shape seen in fewer than SHAPES_MIN_ROWS rows is
# pooled, so a rare pattern cannot single out one respondent. A run of
# SHAPES_RUN or more of one character is written like A{12}, and a shape is
# cut at SHAPES_MAX_CHARS characters, on a whole run.
SHAPES_MAX_COLUMNS = 10
SHAPES_TOP = 10
SHAPES_MIN_ROWS = 5
SHAPES_RUN = 4
SHAPES_MAX_CHARS = 60
RERUN_TIMEOUT_SECONDS = 900
# The logs that read_run_log reads (the enum of its schema).
RUN_LOGS = ("data", "doc", "prep")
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
README_REFUSAL = ("the provenance ReadMe is protected and is never renamed, "
                  "moved or copied.")
# The flags copy_file prints in its panel. A flag never refuses: the person
# reads it and types yes or no.
COPY_DOC_FLAG = (
    "This copy goes into Doc, and it may not be safe. The doc check can see "
    "an exact copy as a duplicate, and it classifies an unfiled copy again.")
COPY_DATA_INTO_DOC_FLAG = (
    "The source is a data file. The doc check sends the text of a document "
    "in Doc to the model, so a dataset copied into Doc can send its rows.")
COPY_DATA_FLAG = (
    "This copy goes into Data. A second copy of a dataset can make "
    "data-check say REVIEW, and harmonization-prep then waits until one "
    "copy moves to the Archive of its own folder, Data/Original/Archive or "
    "Data/Stata/Archive.")
# CHANGED (2026-10-27, check audit): _NO_LOG_HOME is gone. It refused a
# change with no metadata folder ("no metadata folder was given, so this
# change could not be recorded in the run log; nothing changed."). The
# verbs now act after the yes, with NO_LOG_FLAG and NO_LOG_DONE.
# Added 2026-10-27 (check audit): the status of a waiver whose file changed
# after the waiver, and the sentence of waive about it. The waiver stays
# active. The owner's rule of 2026-10-17: a record follows its file.
WAIVER_CHANGED_STATUS = "active (the file changed after the waiver)"
WAIVER_FOLLOWS_FILE = ("If the file changes later, the waiver still "
                       "counts, and a flag says that the file changed.")
# What move_file and rename_file say when the system refuses the rename
# because another program holds the file. Added 2026-10-15 (held file). The
# owner's case: OneDrive held a data file, the old move copied it into
# Data/Original/Archive, and the original stayed in Data/Original.
HELD_FILE = ("Nothing was {done}: {system} says another program is using "
             "{name} (for example OneDrive or an open program). Close it or "
             "wait for OneDrive to finish, then ask again.")
# The note of move_file when the archive already holds the same bytes under
# the same name. Added 2026-10-15 (held file).
IDENTICAL_COPY = ("An identical copy of {name} is already in {archive}, "
                  "probably from a move that did not finish.")

# --- write_readme ----------------------------------------------------------
# The owner, 2026-10-02: "Can you also let it create or edit a readme.txt
# just to document things? i meant that for all agents". One gated tool
# writes a note file: a new file, a dated entry at the end, or an edit that
# keeps the old version in a history file next to it.
README_NAME = "readme.txt"
README_MODES = ("create", "add", "edit")
# The history file of readme.txt is readme.history.txt.
README_HISTORY_SUFFIX = ".history.txt"
# One write holds at most this many characters, so one call cannot flood a
# note. A note file larger than README_MAX_BYTES can be a dataset, so add
# and edit flag it in the panel. The owner prefers a flag to a refusal
# (2026-10-02, "flag a risk and ask, never refuse by file type or folder").
README_MAX_CHARS = 20_000
README_MAX_BYTES = 1_000_000
# The most changed lines that the edit panel shows.
README_DIFF_LINES = 60
README_DATA_FLAG = ("This folder is read by data-check. data-check will "
                    "report this file.")
README_DOC_FLAG = ("This folder is read by the doc check. The doc check "
                   "will try to file it.")
# The flag for a name that does not end in .txt. The write still happens
# after the question and a typed yes.
README_NOT_TXT_FLAG = "This is not a .txt note."
# The flags for an existing file larger than README_MAX_BYTES. An edit keeps
# the old version in the history file. An add keeps the old text in place
# and writes no history file, so its flag says that instead.
README_LARGE_FLAG = ("This file is large and may be a dataset; the old "
                     "version is kept in the history file.")
README_LARGE_ADD_FLAG = ("This file is large and may be a dataset; the old "
                         "text stays as it is, and the entry goes at the end.")
README_PROCEED = "Are you sure you want to proceed?"
README_PROVENANCE_REFUSAL = (
    f"refusing: write_readme never writes the provenance ReadMe "
    f"({PROTECTED_FILENAME!r}). It records where the data comes from, and "
    "only a person changes it by hand. Write the note in Work/readme.txt "
    "instead. Nothing changed.")

# A master folder is CCC_YYYY_Survey_V##_M and a harmonized one adds
# _V##_A_GLD. Matched by name, because create_folder is called both on the
# container that holds them and on one of them directly.
_MASTER_OR_HARMONIZED = re.compile(
    r"[A-Za-z]{3}_\d{4}_[A-Za-z0-9-]+_V\d+_M(?:_V\d+_A_GLD)?")
# The part a harmonized folder adds to its master folder's name.
# CHANGED (2026-10-06, archive rule, check round 3): the whole name had to
# match _MASTER_OR_HARMONIZED too, so a harmonized folder with another name,
# such as GEO_2024_LFS_HH_V01_M_V01_A_GLD, got the data archives. The end of
# the name decides now, in any capitals, as the data check decides
# (infer_folders takes a folder that ends in _A_GLD).
_HARMONIZED_SUFFIX = re.compile(r"(?:_V\d+)?_A_GLD$", re.IGNORECASE)

# The folders GFFS names, relative to a master or harmonized folder.
# create_folder makes these and refuses everything else: a survey folder
# rots by gaining places the contract does not know, and doc-check judges
# the tree against exactly this list. gffs_folder_schema.yaml calls it
# fixed_folder_names and says a filing step may treat any name outside it
# as invalid.
# CHANGED (2026-10-06, archive rule): the archives are the four folders
# below, each directly inside the folder of the files it holds. Data/Archive
# and Doc/Archive left the list, so no tool creates them. The owner,
# 2026-10-04: "It should be permitted to do that for Doc/Technical,
# Doc/Questionnaire, Data/Original, Data/Stata. It should not create the
# Archive in Data or Doc top folders".
GFFS_FOLDERS = (
    "Data", "Data/Original", "Data/Stata", "Data/Harmonized",
    "Data/Additional Data",
    # Created on demand, for any file retired from the current delivery of
    # that folder, of any type. The pipeline files nothing there, and
    # data-check only counts their files. Master folder only.
    "Data/Original/Archive", "Data/Stata/Archive",
    "Doc", "Doc/Questionnaires", "Doc/Technical",
    # Created on demand, for the originals of converted documents and for
    # spare copies of documents. Never a filing destination:
    # doc_filing_destinations stays at two entries.
    "Doc/Questionnaires/Archive", "Doc/Technical/Archive",
    "Programs", "Work",
)
ASSESSMENT_FILENAME = "readiness_assessment.json"
# What waive says before the yes about a waiver on a data file in
# Data/Original. CHANGED (2026-10-15, data waiver): the note said that
# data-check reads no waiver, so a waiver on a data file does not let
# harmonization-prep start (decision D1 of 2026-10-01). The owner,
# 2026-10-15: "the waived data file is only in Original... and the waived
# data file goes to Archive, that should be ensured... so tahat it doesnt
# affect harmonization-prep". The waiver now moves the file into the
# archive, which no check reads.
# CHANGED (2026-10-27, check audit): a waiver on a data file in Data/Stata
# moves it into Data/Stata/Archive, the same as a file in Data/Original.
# Before, waive answered "Nothing was waived" for such a file and asked no
# question. The owner: "Override that! I'm already telling you what to
# do." DATA_WAIVER_NOTE_OF names the archive of the file, and
# DATA_WAIVER_NOTE keeps the words of a file in Data/Original.
DATA_WAIVER_NOTE_OF = (
    "The waiver moves the file to {archive}. data-check, "
    "harmonization-readiness and harmonization-prep do not read a file in "
    "an archive. The readiness verdict names the file with your reason.")
DATA_WAIVER_NOTE = DATA_WAIVER_NOTE_OF.format(archive="Data/Original/Archive")
# What waive says about a data file in any other place. Nothing is asked
# and nothing changes. Added 2026-10-15 (data waiver). CHANGED
# (2026-10-27, check audit): the line started with "Nothing was waived" and
# said "Data/Original only". It now says first where waive works and then
# where the file is. {where} is, for example, "Data/Harmonized of the
# harmonized folder".
WAIVER_DATA_ONLY = (
    "The waive tool works on a data file in Data/Original or Data/Stata of "
    "the master folder, and on a document in Doc. {name} is in {where}, so "
    "nothing was waived and nothing moved. To set {name} aside, move it "
    "with move_file.")
WAIVER_ARCHIVED = (
    "{name} is already in an archive, and no check reads a file there, so "
    "nothing was waived and nothing moved. The waive tool works on a data "
    "file in Data/Original or Data/Stata of the master folder.")
# The data folders of a master folder whose files waive moves into their
# own Archive, by the casefolded name of the folder under Data.
WAIVER_DATA_FOLDERS = ("original", "stata")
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


# The Doc subfolders that apply_proposed_action files into.
_PROPOSED_SUBFOLDERS = ("Questionnaires", "Technical")


def _proposed_action_names_the_list(step: dict, doc_dir: Path,
                                    rule=None) -> bool:
    """True when one proposed action touches the household list.

    With ``rule``, the answer is that of ``rule`` for the same files. The
    caller passes row_values_guard.holds_row_values, so a step on a file
    that holds row values is refused too (added 2026-11-12).

    Added (2026-10-03, guard round 2). The fields file, target and
    duplicate_of count by their names (household_guard.named). The files
    under Doc that the step reads or writes count by their names, by the
    names of the files behind them and by their header lines
    (household_guard.refused): the file and the target at the top of Doc,
    in the subfolder that location names and in the destination folder, and
    the keep that duplicate_of names. A field with the shape of a path that
    the action refuses gives no file, so the guard opens no file outside
    Doc."""
    file, target, keep = (str(step.get(field) or "")
                          for field in ("file", "target", "duplicate_of"))
    if rule is None and any(household_guard.named(name)
                            for name in (file, target, keep)):
        return True
    out: list = []

    def bare(name: str) -> bool:
        return bool(name) and name == Path(name).name and name not in (".", "..")

    folders = [doc_dir]
    location = str(step.get("location") or "")
    if location in ("Doc/Questionnaires", "Doc/Technical"):
        folders.append(doc_dir / Path(location).name)
    destination = Path(str(step.get("destination") or "")).name
    if destination in _PROPOSED_SUBFOLDERS:
        folders.append(doc_dir / destination)
    for name in (file, target):
        if bare(name):
            out += [folder / name for folder in folders]
    parts = Path(keep).parts
    if bare(keep) or (len(parts) == 2 and parts[0] in _PROPOSED_SUBFOLDERS
                      and bare(parts[1])):
        out.append(doc_dir / Path(keep))
    return (rule or household_guard.refused)(*out)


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
# The sheet formats. doc_readers reads them with a location (the sheet and
# the cell) on every piece of text. A questionnaire under Doc is often a
# sheet, and the harmonization session reads it through read_document.
# The set stays apart from _LOCATED_EXTENSIONS, which a docreview test
# keeps in step with readability.READER_EXTENSIONS.
_SHEET_EXTENSIONS = {".xlsx", ".xlsm", ".xls"}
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


# CHANGED (2026-10-01, B4a items 9 to 11): the rows of one questionnaire
# file, for the file tool of the harmonization sessions. Owner, 2026-10-01:
# "read_questionnaire_file takes an optional search text and returns only the
# matching rows, with a few rows around them" (SPEC.md item 9). The tool
# searches rows and reads parts of whole rows, so it needs the rows of a file
# and not one capped text. read_document does not change, so the readiness
# chat keeps its text and its cap.
_CELL_PLACE = re.compile(r"([A-Za-z]{1,3})([0-9]+)")
_CSV_PLACE = re.compile(r"row ([0-9]+), column [0-9]+(?: \(header: .*\))?", re.S)
_TEXT_PLACE = re.compile(r"lines ([0-9]+)-[0-9]+")


@dataclass(frozen=True)
class DocumentRow:
    """One row of a questionnaire file: a sheet row, a .csv row or a line.

    ``sheet`` is the sheet name of a workbook row, else None. ``place`` names
    the row, such as "Record1 row 4", "row 3" or "line 7"."""

    sheet: str | None
    place: str
    text: str

    def line(self) -> str:
        return f"[{self.place}] {self.text}"


@dataclass(frozen=True)
class DocumentRows:
    """The rows of one file. A file that does not read has no rows and a
    ``problem``. ``truncated`` is the flag of the extraction."""

    rows: tuple[DocumentRow, ...]
    problem: str | None
    truncated: bool


def _sheet_cell(location: str) -> tuple[str, str, int] | None:
    """(sheet, column, row) of a cell location such as 'Data Layout'!B4.

    The location splits at its last "!". A quoted sheet name loses its
    quotes, and each doubled quote becomes one quote. None means that the
    location is not a cell, for example a location that doc_readers cut."""
    sheet, mark, reference = location.rpartition("!")
    found = _CELL_PLACE.fullmatch(reference)
    if not mark or not sheet or found is None:
        return None
    if len(sheet) >= 2 and sheet.startswith("'") and sheet.endswith("'"):
        sheet = sheet[1:-1].replace("''", "'")
    return sheet, found.group(1).upper(), int(found.group(2))


def _unit_lines(place: str, text: str) -> list[DocumentRow]:
    """One row for each nonblank line of a unit, at the place of the unit."""
    return [DocumentRow(None, place, line) for line in text.split("\n")
            if line.strip()]


def document_rows(path: Path | str) -> DocumentRows:
    """The rows of one questionnaire file that is not a PDF.

    doc_readers reads the file, with its default text limit and the scan
    budget of the doc check. No 20,000-character cap applies here.

    - A sheet (.xlsx, .xlsm, .xls): the cells of one sheet row make one row,
      "<column>: <text>" joined with " | ", at the place "<sheet> row <n>".
    - A .csv: the cells of one row make one row, joined with " | ", at the
      place "row <n>".
    - A text file: each nonblank line is one row, at the place "line <n>".
    - Any other file, such as a .docx: each nonblank line of a unit is one
      row, at the location of the unit.

    A file that does not read gives no rows and the reason, as read_document
    gives it.

    CHANGED (2026-10-03, household list): household-heads.csv gives no rows
    and household_guard.REFUSAL as the reason, and the file is not read.
    The file tool of the harmonization agents, the document facts and the
    label sources read files through here. CHANGED (2026-10-03, guard round
    2): a file whose first line is the header of the list gives the same
    answer, whatever its name. The guard reads the first line only.
    """
    target = Path(path)
    # The reader opens a relative path against the working folder, so the
    # guard checks the header line of that same file.
    if household_guard.refused(target, target.absolute()):
        return DocumentRows((), household_guard.REFUSAL, False)
    # A file that holds row values gives no rows either (2026-11-12).
    if row_values_guard.holds_row_values(target, target.absolute()):
        return DocumentRows((), row_values_guard.REASON, False)
    readers = _load_document_readers()
    if readers is None:
        return DocumentRows(
            (), "the document readers could not be loaded; nothing was read.",
            False)
    doc_readers, readability = readers
    extraction = doc_readers.extract(target,
                                     max_scan_bytes=readability.SCAN_MAX_BYTES)
    if extraction.status not in _SHOWN_STATUSES:
        why = f"{extraction.status}: {extraction.reason}"
        return DocumentRows((), f"{target.name!r} cannot be read: {why}.", False)
    ext = target.suffix.lower()
    # Each entry is a finished row, or the key of a row whose cells follow.
    order: list[DocumentRow | tuple[str | None, str]] = []
    cells: dict[tuple[str | None, str], list[str]] = {}
    for unit in extraction.units:
        location, text = str(unit.location), str(unit.text)
        key: tuple[str | None, str] | None = None
        piece = text
        if ext in _SHEET_EXTENSIONS:
            cell = _sheet_cell(location)
            if cell is not None:
                key = (cell[0], f"{cell[0]} row {cell[2]}")
                piece = f"{cell[1]}: {text}"
        elif ext in {".csv", ".tsv"}:
            found = _CSV_PLACE.fullmatch(location)
            if found is not None:
                key = (None, f"row {int(found.group(1))}")
        elif extraction.family == "text":
            found = _TEXT_PLACE.fullmatch(location)
            if found is not None:
                first = int(found.group(1))
                order.extend(DocumentRow(None, f"line {first + index}", line)
                             for index, line in enumerate(text.split("\n"))
                             if line.strip())
                continue
        if key is None:
            order.extend(_unit_lines(location, text))
            continue
        if key not in cells:
            cells[key] = []
            order.append(key)
        cells[key].append(piece)
    rows = tuple(
        item if isinstance(item, DocumentRow)
        else DocumentRow(item[0], item[1], " | ".join(cells[item]))
        for item in order)
    return DocumentRows(rows, None, bool(extraction.truncated))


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


# The two Data subfolders that may hold an archive folder only directly
# inside them, compared in any capitals. The owner, 2026-10-02: "In
# creating an archive, it should be possible to create for
# Data/Original/Archive and Data/Stata/Archive".
_NO_ARCHIVE_INSIDE = ("original", "stata")
# CHANGED (2026-10-06, archive rule): an Archive folder sits directly inside
# the folder of the files it holds. The owner, 2026-10-04: "It should be
# permitted to do that for Doc/Technical, Doc/Questionnaire, Data/Original,
# Data/Stata. It should not create the Archive in Data or Doc top folders".
# The data archives, relative to a master folder. Each one is valid in any
# capitals of Archive, and each one is refused in a harmonized folder.
DATA_ARCHIVE_FOLDERS = ("Data/Original/Archive", "Data/Stata/Archive")
# The document archives, relative to a master or harmonized folder.
DOC_ARCHIVE_FOLDERS = ("Doc/Questionnaires/Archive", "Doc/Technical/Archive")
ARCHIVE_FOLDERS = DATA_ARCHIVE_FOLDERS + DOC_ARCHIVE_FOLDERS
# The old archives at the top of Data and Doc. A survey that has one keeps
# it: the checks still skip it, and nothing moves out of it. No tool
# creates a new one.
TOP_ARCHIVE_FOLDERS = ("Data/Archive", "Doc/Archive")
# The first sentence of every refusal and notice about an archive folder in
# the wrong place. It names the four places.
ARCHIVE_RULE = ("An Archive folder sits directly inside the folder of the "
                "files it holds: Data/Original/Archive, Data/Stata/Archive, "
                "Doc/Technical/Archive or Doc/Questionnaires/Archive.")
# The second sentence of the refusal of a new top archive.
NO_TOP_ARCHIVE = "No tool creates a new Data/Archive or Doc/Archive."
# The same sentence as a flag before the question (_archive_flag). Added
# 2026-10-27 (check audit): the verbs now make such a folder after a yes.
NEW_TOP_ARCHIVE_FLAG = ("The convention has no new Data/Archive or "
                        "Doc/Archive.")
# The first words of the question back of a folder of many surveys
# (_archive_refusal, create_folder). The tool changes nothing and asks which
# survey the person means. Added 2026-10-07 (archive rule).
WHICH_SURVEY = "which survey?"


def _find_misplaced_archive(root: Path,
                            folder: Path) -> tuple[Path, Path] | None:
    """The misplaced archive that holds ``folder`` and its Data folder.

    The answer is None, or the pair (archive, data). ``archive`` is the
    misplaced archive folder, and ``data`` is the Data folder whose
    Original or Stata folder holds it. _misplaced_data_archive states the
    rule. The path is read from left to right, and the first Data folder
    that is followed by Archive, Original or Stata decides. An Archive
    directly below that Original or Stata folder is a valid archive.

    CHANGED (2026-10-07, archive rule, check round 5): the path was read
    from ``root`` only. A folder named data above the master folder, such
    as many/Work/data/archive/<master>, then decided, and a misplaced
    archive in the master was not refused. When the read from ``root``
    finds nothing, the path is now read again from the place that
    _archive_scan_start gives. The second read can only add a refusal, so
    each refusal of the read from ``root`` stays.
    """
    root = Path(root)
    try:
        Path(folder).relative_to(root)
    except ValueError:
        return None
    found = _scan_for_misplaced_archive(root, folder)
    if found is not None:
        return found
    start = _archive_scan_start(root, folder)
    if start is None or start == root:
        return None
    return _scan_for_misplaced_archive(start, folder)


def _scan_for_misplaced_archive(start: Path,
                                folder: Path) -> tuple[Path, Path] | None:
    """One read of the path of ``folder`` from ``start``, for
    _find_misplaced_archive. ``folder`` lies at or below ``start``."""
    names = [start.name, *Path(folder).relative_to(start).parts]
    for i in range(len(names) - 1):
        if names[i].casefold() != "data":
            continue
        below = names[i + 1].casefold()
        if below == "archive":
            return None
        if below not in _NO_ARCHIVE_INSIDE:
            continue
        if i + 2 < len(names) and names[i + 2].casefold() == "archive":
            # Data/Original/Archive or Data/Stata/Archive: a valid archive,
            # and a place below it is never misplaced.
            return None
        for j in range(i + 3, len(names)):
            if names[j].casefold() == "archive":
                data = start if i == 0 else start.joinpath(*names[1:i + 1])
                return start.joinpath(*names[1:j + 1]), data
        return None
    return None


def _misplaced_data_archive(root: Path, folder: Path) -> Path | None:
    """The misplaced data archive that holds ``folder``, or None.

    The rule: the data archives are Data/Original/Archive and
    Data/Stata/Archive, each directly inside its folder, with Archive in
    any capitals (the owner, 2026-10-02: "In creating an archive, it
    should be possible to create for Data/Original/Archive and
    Data/Stata/Archive"). An old Data/Archive that a survey already has is
    valid too. Any other folder named archive in any capitals below
    Data/Original or Data/Stata is misplaced, in the master folder and in
    the harmonized folder. Data/Stata/archive is valid, and
    Data/Stata/2022/archive is misplaced. ``folder`` counts when it is
    such a folder or lies at any depth below one. The answer is the
    outermost such archive folder, below ``root``. The folder names decide,
    wherever the Data folder sits below ``root``, because the chat can be
    rooted at a master folder, at the survey folder, or at a folder of many
    surveys.

    The reason: a misplaced archive is not treated as an archive. The
    label steps read its files as part of the current delivery
    (label_sources.is_archived skips only the valid archives and a
    Data/Archive nested below them), and the data check skips it only
    because it skips every subfolder. A file that a tool puts there stays
    in the run. So the file verbs of the chat refuse a place inside one:
    rename_file, move_file, create_folder, convert_document, split_pdf,
    merge_pdfs, and convert_nesstar_to_dta through the chat dispatch. The
    chat has no free-form Stata, and run_assembly_do saves only under
    Work. The person moves such files to a valid archive. Only the place
    that receives the file is tested, so a move OUT of a misplaced archive
    is allowed.

    Pass the folder that receives a file, or the folder to create. Do not
    pass the file itself, because a file named archive is not a folder.
    Names are compared in any capitals, because Windows NTFS and default
    macOS APFS treat Stata and stata as one folder. ``root`` itself can be
    the Data folder. A place below a valid archive is never misplaced,
    because a retired delivery copied there keeps its own layout. That
    exemption holds only when the valid archive comes first in the path. A
    Data/Archive below a subfolder of Data/Original or Data/Stata, such as
    Data/Stata/<master>/Data/Archive, is itself misplaced. A folder named
    data or archive above the master folder does not hide a misplaced
    archive in the master (_archive_scan_start), but a valid archive above
    the master keeps the exemption. A place outside ``root`` is never
    misplaced; _inside refuses it first.
    """
    found = _find_misplaced_archive(root, folder)
    return found[0] if found else None


def _find_new_top_archive(root: Path, folder: Path) -> Path | None:
    """The new Data/Archive or Doc/Archive that ``folder`` needs, or None.

    The owner, 2026-10-04: "It should not create the Archive in Data or Doc
    top folders". The path is read from left to right, and each folder
    named archive in any capitals is tested. When its parent is named
    Data or Doc in any capitals, is a top folder of the survey
    (_is_survey_top) and the archive does not exist yet, the answer
    is that archive folder: the place itself, or a place below it, would
    make a new top archive. An old Data/Archive or Doc/Archive that exists
    is a valid archive, so a place in it or below it answers None. Any
    other valid archive (_is_valid_archive) answers None too, because a
    place below it keeps its own layout. A folder named archive that is
    not valid, such as Work/data/Archive or <master>/Archive, does not
    decide, and the scan goes on below it. _find_misplaced_archive judges
    the archives in Data/Original and Data/Stata. ``folder`` is the place
    that receives a file, or the folder to create. A place outside
    ``root`` answers None; _inside refuses it first.

    CHANGED (2026-10-07, archive rule, check round 5): the path was read
    from ``root``. A folder named Archive above the master folder, such as
    GEO_2024_LFS/Archive/<master>, was the first archive, and its parent is
    not Data or Doc. So convert_document made a new Data/Archive in that
    master and in its harmonized folder. Now the path is read from the
    place that _archive_scan_start gives, so an archive above the master
    does not decide. A valid archive above the master still answers None.
    """
    root = Path(root)
    try:
        Path(folder).relative_to(root)
    except ValueError:
        return None
    start = _archive_scan_start(root, folder)
    if start is None:
        return None
    names = [start.name, *Path(folder).relative_to(start).parts]
    for i in range(1, len(names)):
        if names[i].casefold() != "archive":
            continue
        archive = start.joinpath(*names[1:i + 1])
        # CHANGED (2026-10-06, archive rule, check round 2): only the Data
        # or Doc folder of the survey counts (_is_survey_top). A folder
        # named data or doc at any depth, such as Work/data, matched, so
        # convert_document refused Work/data/y.rtf. The owner limited the
        # refusal to the top folders: "It should not create the Archive in
        # Data or Doc top folders".
        if (names[i - 1].casefold() in ("data", "doc")
                and _is_survey_top(root, archive.parent)):
            return None if archive.is_dir() else archive
        # CHANGED (2026-10-07, archive rule, check round 6): any other
        # first archive answered None. An older master kept in a folder
        # named Archive inside a newer master, such as
        # <master>/Archive/<older master>, gave <master>/Archive first, so
        # convert_document made a new Data/Archive in the older master.
        # Now only a valid archive stops the scan, and a folder named
        # archive that is not valid is passed.
        if _is_valid_archive(root, archive):
            return None
    return None


# The folders of a survey that never hold the survey's own Data or Doc
# folder, compared in any capitals. A folder named Data or Doc below one of
# them, such as Work/doc, Data/Additional Data/Doc or Doc/Technical/doc, is
# not a top folder of the survey.
_NOT_SURVEY_TOP_HOLDERS = ("data", "doc", "programs", "work")


def _names_survey_folder(name: str) -> bool:
    """True when ``name`` is the name of a master or harmonized folder.

    That is a name that matches _MASTER_OR_HARMONIZED, or a name that ends
    in _M or _A_GLD in any capitals. The data check takes a folder whose
    name ends in _M or _A_GLD (infer_folders). The capitals do not count
    here, as in _HARMONIZED_SUFFIX. Added 2026-10-07 (archive rule, check
    round 4).
    """
    return bool(_MASTER_OR_HARMONIZED.fullmatch(name)
                or name.casefold().endswith(("_m", "_a_gld")))


def _outer_survey_folder(root: Path, path: Path) -> Path | None:
    """The outermost master or harmonized folder above ``path``, or None.

    The search reads ``root`` and the folders between ``root`` and
    ``path``, from ``root`` down, and the first one with the name of a
    master or harmonized folder (_names_survey_folder) is the answer.
    ``path`` itself does not count. A path outside ``root`` answers None.
    The outermost folder is taken, because a copy of a survey nested in
    Data/Stata of a master, such as Data/Stata/<master>/Doc, is part of
    the outer survey. Added 2026-10-07 (archive rule, check round 4).
    """
    root = Path(root)
    try:
        rel = Path(path).relative_to(root)
    except ValueError:
        return None
    if not rel.parts:
        return None
    if _names_survey_folder(root.name):
        return root
    current = root
    for part in rel.parts[:-1]:
        current = current / part
        if _names_survey_folder(part):
            return current
    return None


def _is_valid_archive(root: Path, archive: Path) -> bool:
    """True when the folder ``archive`` is a valid archive of a survey.

    The valid archives are the four places of ARCHIVE_FOLDERS, and an old
    Data/Archive or Doc/Archive that exists in a top folder of a survey
    (_is_survey_top). The names count in any capitals. ``archive`` is a
    folder named archive below ``root``. Added 2026-10-07 (archive rule,
    check round 5).
    """
    parent = Path(archive).parent
    holder = parent.name.casefold()
    above = parent.parent.name.casefold()
    if holder in _NO_ARCHIVE_INSIDE:
        return above == "data"
    if holder in ("questionnaires", "technical"):
        return above == "doc"
    return (holder in ("data", "doc") and Path(archive).is_dir()
            and _is_survey_top(root, parent))


def _archive_scan_start(root: Path, folder: Path) -> Path | None:
    """The folder where the archive scans of ``folder`` start, or None.

    _find_new_top_archive and _find_misplaced_archive read the path of
    ``folder`` from left to right. The scan starts at the outermost master
    or harmonized folder above ``folder`` (_outer_survey_folder), because a
    folder above the master is not part of the survey. So a folder named
    Archive above the master, such as GEO_2024_LFS/Archive/<master>, does
    not decide. With no such folder, the scan starts at ``root``.

    The answer is None when a valid archive (_is_valid_archive) lies
    between ``root`` and that master folder. A place below a valid archive
    is never judged, because a retired delivery copied there keeps its own
    layout. An example is a chat rooted at <master>/Data with a copy of an
    older master in Data/Original/Archive. Added 2026-10-07 (archive rule,
    check round 5).
    """
    root = Path(root)
    outer = _outer_survey_folder(root, folder)
    if outer is None or outer == root:
        return root
    current = root
    for part in outer.relative_to(root).parts[:-1]:
        current = current / part
        if (part.casefold() == "archive"
                and _is_valid_archive(root, current)):
            return None
    return outer


# The names of the folders inside a master or harmonized folder, compared in
# any capitals. A chat rooted at a folder with one of these names is rooted
# inside a survey.
_INSIDE_SURVEY_NAMES = frozenset({
    "data", "doc", "programs", "work", "original", "stata", "harmonized",
    "additional data", "questionnaires", "technical", "archive"})
# How deep below a folder of many surveys the survey folders can sit. The
# GLD layout is <root>/<country>/<survey>, and the survey board looks one
# level deeper (survey_board.MAX_DEPTH). The two use the same depth.
_LAYOUT_DEPTH = 3


def _child_folders(folder: Path) -> list[Path]:
    """The folders directly inside ``folder``, sorted, without dot folders."""
    try:
        return sorted(child for child in Path(folder).iterdir()
                      if child.is_dir() and not child.name.startswith("."))
    except OSError:
        return []


def _survey_folders_in(folder: Path) -> list[Path]:
    """The master and harmonized folders directly inside ``folder``."""
    return [child for child in _child_folders(folder)
            if _names_survey_folder(child.name)]


def _root_kind(root: Path) -> str:
    """What the chat root is, by the GLD layout.

    "inside": the root is a master or harmonized folder, or a folder inside
    one, by its name (_names_survey_folder, _INSIDE_SURVEY_NAMES).
    "survey": the root holds a master or harmonized folder, so it is the
    folder of one survey. "many": any other folder, a folder of many
    surveys (or of none). Only the names decide, as the data check takes a
    master folder by the end of its name. Added 2026-10-07 (archive rule).

    CHANGED (2026-10-07, archive rule, check round 1): a root with a name
    of _INSIDE_SURVEY_NAMES was "inside" by that name only. So a folder of
    many surveys named Data, Work or Archive got the old rule, and
    create_folder made Doc/Technical/Archive outside every survey. Now
    such a name says "inside" only when a folder above the root is a master
    or harmonized folder, or when the root holds no survey of the GLD
    layout (_layout_surveys).
    """
    root = Path(root)
    name = root.name
    if _names_survey_folder(name):
        return "inside"
    if name.casefold() in _INSIDE_SURVEY_NAMES and (
            any(_names_survey_folder(parent.name) for parent in root.parents)
            or not _layout_surveys(root)):
        return "inside"
    if _survey_folders_in(root):
        return "survey"
    return "many"


def _layout_surveys(root: Path, depth: int = _LAYOUT_DEPTH) -> list[Path]:
    """The survey folders that a folder of many surveys holds.

    A survey folder is a folder that holds a master or harmonized folder
    (_survey_folders_in). The walk reads ``depth`` levels below ``root`` and
    does not enter a survey folder. A survey deeper down, such as a copy of
    a master kept below Work/data/original/archive, is not a survey of this
    folder by the GLD layout, so no tool guesses its archives. The owner,
    2026-10-07: "If many surveys then we need to specify where... bec it
    just needs to know the folder structure". Added 2026-10-07 (archive
    rule).
    """
    found: list[Path] = []
    for child in _child_folders(root):
        if _survey_folders_in(child):
            found.append(child)
        elif depth > 1:
            found.extend(_layout_surveys(child, depth - 1))
    return found


def _new_archive_on_path(root: Path, folder: Path) -> Path | None:
    """The first folder named archive, in any capitals, that does not exist
    yet on the path from ``root`` to ``folder``, ``folder`` included. None
    means a place there makes no new archive folder. Added 2026-10-07
    (archive rule)."""
    current = Path(root)
    for part in Path(folder).relative_to(root).parts:
        current = current / part
        if part.casefold() == "archive" and not current.is_dir():
            return current
    return None


# The folders create_folder makes, relative to a master or harmonized
# folder: the GFFS folders and the four archives.
_CREATABLE_FOLDERS = GFFS_FOLDERS + tuple(name for name in ARCHIVE_FOLDERS
                                          if name not in GFFS_FOLDERS)


def _creatable_name(inner: str) -> str | None:
    """The spelling in _CREATABLE_FOLDERS or TOP_ARCHIVE_FOLDERS of
    ``inner``, compared in any capitals, or None. A person writes
    doc/technical/archive, and the folder is Doc/Technical/Archive. A top
    archive is named here so that _plan_folder can refuse a new one with
    ARCHIVE_RULE, or name an old one that exists."""
    wanted = inner.strip("/").casefold()
    return next((name for name in _CREATABLE_FOLDERS + TOP_ARCHIVE_FOLDERS
                 if name.casefold() == wanted), None)


def _is_survey_top(root: Path, folder: Path) -> bool:
    """True when ``folder`` is a top folder of a survey, such as its Doc.

    That is the Data or Doc folder of a master or harmonized folder. The
    real folders decide, and the name of the master folder does not. The
    answer is True when no folder between ``root`` and ``folder`` is named
    Data, Doc, Programs or Work in any capitals. The name of ``root`` does
    not count, because a folder of many surveys can have any name. For
    ``root`` itself, the folder directly above ``root`` decides. So
    GEO_2024_LFS_M/Doc and GEO_2024_LFS_HH_V01_M/Data are top folders in a
    chat rooted at the survey folder, and Work/doc and Data/Additional
    Data/Doc are not. Added 2026-10-06 (archive rule, check round 2).

    CHANGED (2026-10-06, archive rule, check round 3): the parent had to
    match _MASTER_OR_HARMONIZED or be ``root``. A master folder with
    another name, such as GEO_2024_LFS_M or GEO_2024_LFS_HH_V01_M, failed
    that test in a chat rooted at the survey folder, as run_readiness
    roots it. convert_document then made a new Doc/Archive and Data/Archive
    there. The owner, 2026-10-04: "It should not create the Archive in
    Data or Doc top folders". The pipeline takes such a folder as the
    master too (find_doc_dir takes */Doc, and the data check takes any
    folder that ends in _M).

    CHANGED (2026-10-07, archive rule, check round 4): every folder between
    ``root`` and ``folder`` counted. In a chat rooted at a folder of many
    surveys, a folder named Work, Data or Programs ABOVE the master, such
    as many/Work/GEO/GEO_2024_LFS/GEO_2024_LFS_V01_M, made the Doc and Data
    of that master fail the test. convert_document then made a new
    Doc/Archive and Data/Archive there. Now only the folders below the
    outermost master or harmonized folder count (_outer_survey_folder).
    When no folder has such a name, every folder below ``root`` counts, as
    before.

    CHANGED (2026-10-07, archive rule, check round 1): a folder of many
    surveys (_root_kind) is not a top folder of a survey, whatever its
    name. A loose file at such a root named Data got the refusal of a new
    Data/Archive in place of the question back (which survey).
    """
    root = Path(root)
    folder = Path(folder)
    try:
        rel = folder.relative_to(root)
    except ValueError:
        return False
    if not rel.parts:
        if _root_kind(root) == "many":
            return False
        holders = (root.parent.name,)
    else:
        outer = _outer_survey_folder(root, folder)
        start = root if outer is None else outer
        holders = folder.relative_to(start).parts[:-1]
    return not any(name.casefold() in _NOT_SURVEY_TOP_HOLDERS
                   for name in holders)


def _in_data_archive(under: str) -> bool:
    """True when a path under the master folder lies in a valid data archive.

    ``under`` is the path of a file below the master or harmonized folder,
    in the form _plain(_under_survey(rel)): "data/stata/archive/x.dta".
    Only the folders of the path count, so a file named archive is not an
    archive. The valid archives are DATA_ARCHIVE_FOLDERS and an old
    Data/Archive.
    """
    folders = [part for part in str(under).split("/") if part][:-1]
    if len(folders) < 2 or folders[0] != "data":
        return False
    if folders[1] == "archive":
        return True
    return (len(folders) >= 3 and folders[1] in _NO_ARCHIVE_INSIDE
            and folders[2] == "archive")


def _in_doc_archive(under: str) -> bool:
    """True when a path under the master folder lies in a document archive.

    ``under`` has the form of _in_data_archive: "doc/technical/archive/x.pdf".
    The document archives are Doc/Questionnaires/Archive,
    Doc/Technical/Archive and an old Doc/Archive. No check reads them, so
    copy_file gives a copy there no Doc flag (added 2026-10-06, archive
    rule).
    """
    folders = [part for part in str(under).split("/") if part][:-1]
    if len(folders) < 2 or folders[0] != "doc":
        return False
    if folders[1] == "archive":
        return True
    return (len(folders) >= 3 and folders[1] in ("questionnaires", "technical")
            and folders[2] == "archive")


def _data_archive_home(misplaced: Path, data: Path | None = None) -> str:
    """The convention place for the files of a misplaced archive.

    The answer is <master>/Data/Original/Archive or
    <master>/Data/Stata/Archive: the Archive of the Data subfolder that
    holds ``misplaced``. <master> is the folder that holds ``data``, the
    Data folder above ``misplaced``. Pass ``data`` from
    _find_misplaced_archive. Without it, ``misplaced`` must sit directly in
    Data/Original or Data/Stata. A harmonized folder answers with its
    master folder's name, because the data archives belong to the master
    folder only.

    CHANGED (2026-10-06, archive rule): the answer was <master>/Data/Archive.
    The owner, 2026-10-04: "It should not create the Archive in Data or Doc
    top folders".
    """
    if data is None:
        data = misplaced.parent.parent
    try:
        below = misplaced.relative_to(data).parts[0]
    except (ValueError, IndexError):
        below = ""
    sub = "Original" if below.casefold() == "original" else "Stata"
    holder = data.parent.name
    harmonized = _HARMONIZED_SUFFIX.search(holder)
    if harmonized:
        holder = holder[:harmonized.start()]
    home = f"Data/{sub}/Archive"
    return f"{holder}/{home}" if holder else home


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


def _load_dataset_profile():
    if str(_DATACHECK_DIR) not in sys.path:
        sys.path.insert(0, str(_DATACHECK_DIR))
    import dataset_profile  # noqa: PLC0415 - lazy so the chat runs without pandas

    return dataset_profile


def _read_frame(target: Path, columns: list[str] | None = None, nrows: int | None = None):
    """Read one dataset into a DataFrame, bounded where the format allows.

    A small reader of its own on purpose: dataset_profile's readers are
    internal to the comparison engine, and tabulate_column and preview_rows
    need column and row bounds the engine never wants.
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
        # The delimiter and the decimal mark of data-check (2026-10-26).
        sep = _text_delimiter(target, ext)
        frame = pd.read_csv(target, sep=sep, usecols=columns, nrows=nrows,
                            decimal=_name_lineage().decimal_mark(target, sep)[0])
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


def _free_copy_name(folder: Path, name: str) -> str | None:
    """The first free name <stem>-copy<suffix>, <stem>-copy2<suffix>, ...

    None when the first 999 names are all taken.
    """
    stem, suffix = Path(name).stem, Path(name).suffix
    for number in range(1, 1000):
        candidate = f"{stem}-copy{number if number > 1 else ''}{suffix}"
        if not os.path.lexists(folder / candidate):
            return candidate
    return None


# The type part of a name that follows the naming contract, such as Q in
# GEO_2024_LFS_Q-Main.pdf or Codebook in GEO_2024_LFS_Codebook-Main.pdf.
_NAMED_TYPE = re.compile(r"^[A-Za-z]{3}_\d{4}_[^_]+_([^_-]+)-")


def _type_change_line(source_name: str, copy_name: str) -> str:
    """The panel line for a copy whose name changes the document type, or "".

    questionnaire_answer counts any _Q- name in Doc/Questionnaires, and
    intake never classifies a name that follows the convention again, so
    the person must know that no check reads the content.
    """
    old = _NAMED_TYPE.match(source_name)
    new = _NAMED_TYPE.match(copy_name)
    if not old or not new or old.group(1) == new.group(1):
        return ""
    return (f"This copy changes the document type from {old.group(1)} to "
            f"{new.group(1)}. No check reads the content again, so make sure "
            "that the document holds what the new name says.")


def _copy_verified(source: Path, target: Path) -> str:
    """Copy source to target through a .part file. "" on success.

    The .part file is opened with "xb", so a file of that name already
    there is never touched. It moves into place only when its sha256
    equals the source's, so a failure leaves nothing at the target name.
    """
    part = target.with_name(target.name + ".part")
    try:
        handle = part.open("xb")
    except FileExistsError:
        return (f"refusing: {part.name} is in the way. Nothing changed.")
    except OSError as exc:
        return (f"the copy failed and nothing was written: "
                f"{type(exc).__name__}: {exc}")
    try:
        with handle, source.open("rb") as src:
            shutil.copyfileobj(src, handle, 1 << 20)
        if _sha256(part) != _sha256(source):
            part.unlink(missing_ok=True)
            return "the copy did not match its source; nothing was written."
        os.replace(part, target)
    except Exception as exc:  # noqa: BLE001 - said, and nothing is left
        part.unlink(missing_ok=True)
        return (f"the copy failed and nothing was written: "
                f"{type(exc).__name__}: {exc}")
    return ""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _file_retry():
    """Codes/harmonization/file_retry.py, the rule for a file that the
    system holds: try the rename again after short waits (5 seconds in
    total), then raise FileHeldError. The harmonization folder is on the
    path only for the import, as prep imports label_gate. Added
    2026-10-15 (held file)."""
    folder = str(Path(__file__).resolve().parent.parent / "harmonization")
    added = folder not in sys.path
    if added:
        sys.path.insert(0, folder)
    try:
        import file_retry  # noqa: PLC0415
    finally:
        if added and folder in sys.path:
            sys.path.remove(folder)
    return file_retry


def _same_content(one: Path, two: Path) -> bool:
    """True when two regular files hold the same bytes (sha256)."""
    try:
        return (one.is_file() and two.is_file()
                and one.stat().st_size == two.stat().st_size
                and _sha256(one) == _sha256(two))
    except OSError:
        return False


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


# --- the doc-check re-run, shared ----------------------------------------
# run_doc_check in the chat, the fresh checks after an agent of
# harmonization-readiness, and the courtesy check of harmonization-prep all
# re-run the doc check the same way: one pre-count, one cost text, one
# command line. fresh_checks.py calls these functions, so the cost text a
# person reads before a paid call is the same in every place.


@dataclass
class DocCheckCount:
    """The pre-count of a doc-check re-run: what it reads and what it costs.

    ``fresh`` names the model-bound files with no cached answer. Each of
    them needs a billable call. ``ceiling`` is 0 when the run is free.
    """

    config_path: Path
    config: object
    contracts: object
    provider_mod: object
    bound: list
    fresh: list
    cached: int
    ceiling: int


def count_doc_check(doc_dir: Path,
                    docs_dir: Path) -> tuple[DocCheckCount | None, str]:
    """The pre-count of a doc-check re-run, or None and the reason.

    The pre-count reads the top of Doc the same way the child run will:
    intake, then readability, then the one model-bound test. The cost
    guard runs here too, so a typed yes is never spent on a run that the
    child would refuse. provider.misses is the one counting authority, so
    a file whose answer an earlier run paid for is never counted again.

    CHANGED (2026-10-27, check audit): with no live_config.yaml in the
    docs folder, the pre-count refused, and the courtesy check and every
    doc check rerun did not happen. The pre-count now writes the config
    from the classifier defaults (fresh_checks.live_config_text), the same
    config a live doc-review run writes. A paid call still needs the typed
    yes of the caller. The owner: "checks flag, never block".
    """
    config_path = Path(docs_dir) / LIVE_CONFIG_FILENAME
    if not config_path.is_file():
        import fresh_checks  # noqa: PLC0415 - fresh_checks imports this module late

        try:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(fresh_checks.live_config_text(docs_dir),
                                   encoding="utf-8")
        except OSError as exc:
            return None, (f"{LIVE_CONFIG_FILENAME} could not be written in "
                          f"the docs folder, so nothing ran: "
                          f"{type(exc).__name__}: {exc.strerror or exc}")
    mods = _load_docreview()
    if mods is None:
        return None, "the document tools could not be loaded; nothing ran."
    try:
        contracts = mods["contracts"].load_contracts()
        config = mods["classifier_config"].load_classifier_config(config_path)
    except Exception as exc:
        return None, (f"the doc-check setup could not be read, so nothing "
                      f"ran: {type(exc).__name__}: {exc}")
    try:
        manifest = mods["intake"].scan(Path(doc_dir),
                                       contracts.readme_filename(),
                                       contracts)
        bound = []
        for record in manifest.files:
            status = mods["readability"].rate(Path(record.path))
            if mods["run_read_path"].needs_the_model(record.name, status,
                                                     contracts):
                bound.append(record)
    except Exception as exc:
        return None, (f"the pre-count failed, so nothing ran: "
                      f"{type(exc).__name__}: {exc}")
    try:
        mods["run_read_path"].check_cost_guard(len(bound), config)
    except Exception as exc:
        return None, f"refusing: {exc}"
    provider_mod = mods["response_provider"]
    fresh = provider_mod.LiveModelProvider(
        config, contracts=contracts, cached_only=True).misses(bound)
    # The ceiling is files times the config's own worst case per file. One
    # file can cost several billed sends across repair rounds and transient
    # retries, and a tighter ceiling would abort a consented run on a
    # legitimate retry.
    ceiling = (len(fresh) * config.retry.repair_total_calls
               * config.retry.transient_total_calls) if fresh else 0
    return DocCheckCount(config_path=config_path, config=config,
                         contracts=contracts, provider_mod=provider_mod,
                         bound=bound, fresh=list(fresh),
                         cached=len(bound) - len(fresh),
                         ceiling=ceiling), ""


def doc_check_cost_lines(count: DocCheckCount, who: str = "The chat"
                         ) -> list[str]:
    """The panel before a paid doc-check re-run. ``who`` starts the text."""
    return [
        f"{who} proposes to RE-RUN the document check:",
        f"  {len(count.fresh)} file(s) need billable model calls; "
        f"{count.cached} are read from the cache free.",
        "  A file can cost more than one billed call when the "
        "answer needs repair.",
        f"  The run is capped at {count.ceiling} billed call(s).",
    ]


def doc_check_command(count: DocCheckCount, doc_dir: Path, docs_dir: Path,
                      metadata_dir: Path | None) -> list[str]:
    """The child command of a doc-check re-run.

    --no-ask: the child never prompts; filing and waivers stay in the
    chat's own gated verbs. --max-model-calls is the child-side
    enforcement of the consented ceiling; 0 means cached-only, and a
    surprise miss exits 2 REFUSED. CHANGED (2026-10-27, check audit): with
    no metadata folder, the command has no --metadata-dir, and the child
    writes its doc log in the docs folder.
    """
    script = (Path(__file__).resolve().parent.parent / "docreview"
              / "run_full.py")
    where = (["--metadata-dir", str(metadata_dir)]
             if metadata_dir is not None else [])
    return [sys.executable, str(script),
            "--doc-dir", str(doc_dir),
            "--out", str(docs_dir),
            *where,
            "--model-config", str(count.config_path),
            "--run-id", runlog.new_run_id(),
            "--no-ask",
            "--max-model-calls", str(count.ceiling)]


def run_doc_check_child(command: list[str]) -> tuple[int | None, str, str]:
    """Run the child. (returncode, stdout, stderr); None when it timed out.

    SIGINT first on a timeout, then a grace period, then the kill. A paid
    answer reaches the disk cache the moment it exists, and an interrupted
    child still flushes and exits its own way.
    """
    proc = subprocess.Popen(command, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    try:
        stdout, stderr = proc.communicate(timeout=DOC_CHECK_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        try:
            proc.send_signal(signal.SIGINT)
        except (ValueError, OSError):
            proc.terminate()
        try:
            stdout, stderr = proc.communicate(timeout=DOC_CHECK_GRACE_SECONDS)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()
        return None, stdout or "", stderr or ""
    return proc.returncode, stdout or "", stderr or ""


# Added 2026-10-27 (check audit): a change with no metadata folder. The file
# verbs, write_readme, promote_doc, apply_proposed_action and run_doc_check
# refused it (_NO_LOG_HOME). They now act after the typed yes, and the panel
# and the answer say that the run log does not record the change. The
# owner: "checks flag, never block".
NO_LOG_FLAG = ("No metadata folder was given, so the run log will not "
               "record this change.")
NO_LOG_DONE = ("No metadata folder was given, so the run log did not "
               "record this change.")


def _says_unlogged(method):
    """Add NO_LOG_DONE to the answer of a change that no log records.

    The method sets ``self._acted`` when it changed something. With no
    metadata folder, the answer then loses its "Recorded in
    chat_changes.json." and ends with NO_LOG_DONE. Added 2026-10-27."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        self._acted = False
        answer = method(self, *args, **kwargs)
        if (self.metadata_dir is None and self._acted
                and isinstance(answer, str)):
            for said in (f" Both recorded in {CHANGES_FILENAME}.",
                         f" Recorded in {CHANGES_FILENAME}."):
                answer = answer.replace(said, "")
            answer = f"{answer.rstrip()} {NO_LOG_DONE}"
        return answer
    return wrapper


class SurveyTools:
    """The tool set for one survey folder. Construct once per chat session."""

    # True after a gated verb changed something (_says_unlogged).
    _acted = False

    def _panel(self, title: str, lines: list[str], panel=None) -> None:
        """The confirm panel, with NO_LOG_FLAG when no metadata folder was
        given (added 2026-10-27, check audit)."""
        lines = list(lines)
        if self.metadata_dir is None:
            # The flag goes before the closing question, when there is one.
            at = (len(lines) - 1 if lines and lines[-1] == README_PROCEED
                  else len(lines))
            lines.insert(at, NO_LOG_FLAG)
        (panel or ui.confirm_panel)(title, lines)

    def __init__(self, survey_root: Path, metadata_dir: Path | None = None,
                 docs_dir: Path | None = None,
                 doc_dir: Path | None = None,
                 prep_dir: Path | None = None) -> None:
        self.root = Path(survey_root).resolve()
        self._logs: dict[str, object] = {}
        if not self.root.is_dir():
            raise NotADirectoryError(f"not a folder: {self.root}")
        # These are caller-supplied report roots, including prep's temporary
        # Windows drive. Preserve that spelling for I/O; model-supplied
        # survey paths still pass the canonical confinement check in _inside.
        # metadata_dir is the readiness folder. prep_dir is harmonization-
        # prep's own folder, Work/harmonization-prep, where the label
        # proposals are read and the label do-file is written. Without it,
        # the survey's durable prep folder is used.
        self.metadata_dir = Path(metadata_dir).absolute() if metadata_dir else None
        self.prep_dir = Path(prep_dir).absolute() if prep_dir else None
        self.docs_dir = Path(docs_dir).absolute() if docs_dir else None
        # The Doc folder the pipeline run actually used, when the caller
        # names it. _doc_dir() guesses otherwise, and a container with a
        # stray Doc of its own would make the guess act on the wrong one.
        self.doc_dir = Path(doc_dir).resolve() if doc_dir else None
        self._sha_cache: dict[tuple, str] = {}

    # -- confinement ------------------------------------------------------
    def _inside(self, raw: str, values_ok: bool = False) -> Path:
        """Resolve a model-supplied path and refuse anything outside the survey.

        Relative paths resolve against the survey root. The check runs on the
        RESOLVED path, so a symlink pointing out of the folder is refused too.

        A file that holds row values is refused too, with
        row_values_guard.REASON. Only inspect_file passes ``values_ok``,
        because it answers such a file in metadata mode.
        """
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = self.root / candidate
        resolved = candidate.resolve()
        # CHANGED (2026-10-03, household list): every tool that opens a
        # path through here refuses household-heads.csv, by the name asked
        # and by the name of the file behind a link. The chat dispatch gives
        # the model household_guard.REFUSAL. Owner, 2026-10-03: "the
        # household id should he stored somewhere but not in the output".
        household_guard.check(raw, resolved)
        # CHANGED (2026-11-12, saved approved values): a file of
        # Work/harmonization/approved-values holds one value for each row.
        # It is a text file outside Data, so the data rule did not see it.
        # The folder itself passes, so list_files still shows the names.
        if not values_ok:
            row_values_guard.check(raw, resolved)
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
        codebook, a .pptx or a .sps file, and the sheets (.xlsx, .xlsm and
        .xls) are read by doc_readers. Every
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
            elif ext in _LOCATED_EXTENSIONS or ext in _SHEET_EXTENSIONS:
                readable, body = _located_document(target, path)
                if not readable:
                    return body
            else:
                return (f"no reader for {ext!r}. This tool opens .pdf, .docx, "
                        f"{', '.join(sorted(_RAW_TEXT_EXTENSIONS | _LOCATED_EXTENSIONS | _SHEET_EXTENSIONS))}.")
        except Exception as exc:
            return f"could not read {path!r}: {type(exc).__name__}: {exc}"
        if not body.strip():
            return (f"{path!r} opened but held no extractable text. A scanned "
                    "PDF has no text layer; say so rather than guessing.")
        return _capped(f'<document name="{target.name}">\n{body}\n</document>')

    # -- the pipeline's own code and documents ------------------------------
    def read_pipeline_file(self, path: str, start_line=1,
                           max_lines=None) -> str:
        """One file of the pipeline repository, with line numbers.

        The repository root comes from pipeline_source, never from the
        survey root. Read-only and capped at the chat's text limit.
        """
        return _capped(pipeline_source.read_pipeline_file(
            path, start_line,
            pipeline_source.DEFAULT_MAX_LINES if max_lines is None else max_lines,
            limit=MAX_TEXT_CHARS))

    def search_pipeline(self, text: str, glob: str = "") -> str:
        """Where a word or a name appears in the pipeline repository."""
        return _capped(pipeline_source.search_pipeline(
            text, glob, limit=MAX_TEXT_CHARS))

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
        """"active", or "active (the file changed after the waiver)".

        CHANGED (2026-10-27, check audit): a waiver whose file changed was
        "void", and the finding came back. The waiver now stays active,
        and the status says that the file changed, so the chat can flag
        it. The doc check reads it the same way (doc_check.load_waivers).
        The owner's rule of 2026-10-17: a record follows its file, with a
        flag. A file that is gone, or a target that cannot be used, still
        gives a void status.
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
            return WAIVER_CHANGED_STATUS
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
        # CHANGED (2026-10-15, data waiver): a waiver on a data file was
        # recorded and settled nothing, because data-check reads no
        # waiver. The owner, 2026-10-15: "the waived data file is only in
        # Original... and the waived data file goes to Archive, that should
        # be ensured". A file under Data goes to _waive_data_file, which
        # moves a file in Data/Original into Data/Original/Archive and
        # waives no other data file. A file in Doc keeps this waiver.
        # CHANGED (2026-10-27, check audit): _waive_data_file also moves a
        # file in Data/Stata into Data/Stata/Archive.
        under = self._under_survey(rel)
        if under.split("/", 1)[0].casefold() == "data":
            return self._waive_data_file(resolved, rel, under, reason,
                                         confirm)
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
        return f"waiver recorded for {rel}. {WAIVER_FOLLOWS_FILE}"

    def _waive_data_file(self, source: Path, rel: str, under: str,
                         reason: str, confirm) -> str:
        """Waive one data file in Data/Original or Data/Stata and move it
        to the Archive of its own folder.

        Added 2026-10-15 (data waiver). The owner: "the waived data file
        is only in Original... and the waived data file goes to Archive,
        that should be ensured... so tahat it doesnt affect
        harmonization-prep". ``under`` is the path below the master
        folder, such as Data/Original/LFS_2019.sav.

        The file must be in Data/Original or Data/Stata of a master
        folder, directly or in a subfolder that is not an archive. Any
        other data file gets one plain line that says where waive works,
        and nothing is asked. The move goes to the Archive of that folder,
        with the numbered name of move_file on a name clash, after one
        typed yes. The move is the one rename of _rename_only. A refused
        rename waives nothing and moves nothing. The file is never
        deleted. The waiver is recorded only after the move: in
        waivers.json (the target is the new path, with moved_from and
        moved_to), in chat_changes.json and in the data log. No check
        reads an archive (survey_paths.is_archived), so data-check,
        readiness and harmonization-prep need no list of waived files.

        CHANGED (2026-10-27, check audit): a file in Data/Stata got
        "Nothing was waived" and no question. It now moves into
        Data/Stata/Archive with the reason, the same as a file in
        Data/Original. The owner: "Override that! I'm already telling you
        what to do."
        """
        parts = under.split("/")
        name = source.name
        shown = "".join(ch for ch in name if ch.isprintable())
        if is_archived(self.root, source):
            return WAIVER_ARCHIVED.format(name=shown)
        original = (source.parents[len(parts) - 3] if len(parts) >= 3
                    else None)
        master = original.parent.parent if original is not None else None
        if (original is None
                or parts[1].casefold() not in WAIVER_DATA_FOLDERS
                or master is None
                or master.name.casefold().endswith("_a_gld")):
            folder = "/".join(parts[:-1]) or "the survey folder"
            where = folder
            if master is not None and master.name.casefold().endswith(
                    "_a_gld"):
                where = f"{folder} of the harmonized folder"
            return WAIVER_DATA_ONLY.format(
                name=shown, where="".join(ch for ch in where
                                          if ch.isprintable()))
        if name == PROTECTED_FILENAME:
            return README_REFUSAL
        path = self._waivers_path()
        _, store_error = self._load_waivers_or_error()
        if store_error:
            return f"refusing to write: {store_error}."
        # ``original`` is the Data/Original or the Data/Stata folder of the
        # file, and its Archive takes the file.
        archive = _existing_archive_folder(original) or original / "Archive"
        archive_words = ("Data/Original/Archive"
                         if parts[1].casefold() == "original"
                         else "Data/Stata/Archive")
        subject = source.relative_to(self.root).as_posix()
        # CHANGED (2026-10-27, check audit): a place by the archive rule was
        # refused. It is a flag in the panel now (_archive_flag).
        ask_back, archive_flag = self._archive_flag(
            subject, archive, creates=not archive.is_dir())
        if ask_back:
            return ask_back
        notes: list[str] = [archive_flag] if archive_flag else []
        shown_archive = archive.relative_to(self.root).as_posix()
        if not archive.is_dir():
            notes.append(f"The folder {shown_archive} is made for this "
                         "move.")
        elif os.path.lexists(archive / name):
            free = free_archive_name(archive, name)
            if free is None:
                return (f"Nothing was waived: every numbered name for "
                        f"{shown} in {shown_archive} is taken.")
            if _same_content(source, archive / name):
                notes.append(IDENTICAL_COPY.format(name=name,
                                                   archive=shown_archive))
            notes.append(f"{name} already exists in {shown_archive}. "
                         f"Nothing is overwritten: the file takes the name "
                         f"{free}.")
            name = free
        target = archive / name
        rel_to = str(target.relative_to(self.root))
        shown_from = "".join(ch for ch in rel if ch.isprintable())
        shown_to = "".join(ch for ch in rel_to if ch.isprintable())
        ui.confirm_panel("waive", [
            f"The chat proposes to WAIVE {shown_from} and MOVE it to the "
            "archive:",
            f"  from  : {shown_from}",
            f"  to    : {shown_to}",
            f"  reason: {reason}",
            *("".join(ch for ch in note if ch.isprintable())
              for note in notes),
            DATA_WAIVER_NOTE_OF.format(archive=archive_words),
            *(["Are you sure you want to proceed?"] if archive_flag else []),
        ])
        answer = confirm("  Type yes to waive and move this file: "
                         ).strip().lower()
        if not ui.is_yes(answer):
            self._record_decline(f"waive and move {rel} to {rel_to}", rel)
            return ("the person at the keyboard did not confirm; nothing "
                    "was waived and nothing moved.")
        # The store is read again after the yes, as in waive.
        waivers, store_error = self._load_waivers_or_error()
        if store_error:
            return f"refusing to write: {store_error}."
        if os.path.lexists(target):
            return (f"Nothing was waived: {shown_to} appeared in the "
                    "meantime. Ask again.")
        log = self._run_log(rel)
        try:
            digest = _sha256(source)
        except OSError as exc:
            held = isinstance(exc, PermissionError)
            why = ("another program is using the file" if held
                   else f"{type(exc).__name__}: {exc.strerror or exc}")
            if log is not None:
                log.record("not_waived", outcome="failed",
                           actor="person via chat", file=rel, why=why,
                           reason=reason)
            if held:
                system = "Windows" if os.name == "nt" else "the system"
                return HELD_FILE.format(done="waived", system=system,
                                        name=shown)
            return (f"Nothing was waived: the system could not read "
                    f"{shown_from} ({why}).")
        made = not archive.is_dir()
        if made:
            try:
                archive.mkdir()
            except OSError as exc:
                return (f"Nothing was waived: the folder {shown_archive} "
                        f"could not be made ({type(exc).__name__}: "
                        f"{exc.strerror or exc}).")
        failed = self._rename_only("move", source, target, rel, rel_to,
                                   waiver_reason=reason)
        if failed:
            if made:
                # The new folder goes again, so nothing changed.
                try:
                    archive.rmdir()
                except OSError:
                    pass
            return failed
        rel_archive = str(archive.relative_to(self.root))
        moved_from = under
        moved_to = self._under_survey(rel_to)
        waivers.append({
            "target": moved_to,
            "file": source.name,
            "sha256": digest,
            "reason": reason,
            "recorded_via": "readiness chat",
            "recorded_on": datetime.now(timezone.utc).strftime(
                "%Y-%m-%d %H:%M UTC"),
            "moved_from": moved_from,
            "moved_to": moved_to,
        })
        if made:
            self._record_change("create folder", "", rel_archive)
        try:
            _write_json_atomic(path, {"waivers": waivers})
        except OSError as exc:
            why = f"{type(exc).__name__}: {exc.strerror or exc}"
            self._record_change("move", rel, rel_to)
            if log is not None:
                log.record("not_waived", outcome="failed",
                           actor="person via chat", file=rel, why=why,
                           reason=reason)
            return (f"moved: {rel} -> {rel_to}, but the waiver could not be "
                    f"recorded ({why}). No check reads the file in the "
                    "archive. Ask again to record the reason.")
        self._record_receipt("waive and move", rel, rel_to)
        if log is not None:
            log.record("waived", actor="person via chat", file=rel,
                       why=reason, sha256=digest,
                       **{"from": rel, "to": rel_to})
        return (f"waived and moved: {rel} -> {rel_to}. The reason, the "
                f"sha256 and both paths are recorded in {WAIVERS_FILENAME}, "
                f"{CHANGES_FILENAME} and the data log. No check reads a file "
                "in the archive. Run rerun_check, then assess_readiness.")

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
        active = [e for e in matches
                  if self.waiver_status(e).startswith("active")]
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
        # Added 2026-10-15 (data waiver): a waiver that moved a data file to
        # the archive leaves the file there. No check reads it, so no
        # finding returns.
        moved = any(readiness_rule.moved_data_waiver(entry) for entry in active)
        folder = str(Path(wanted).parent).replace("\\", "/")
        stays = (f"{shown} stays in {folder}, which no check reads. Ask to "
                 "move it back with move_file if the survey needs it.")
        lines.append(stays if moved
                     else "The finding it silenced returns on the next run.")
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
                    and self.waiver_status(entry).startswith("active")):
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
                       .strftime("%Y-%m-%d %H:%M UTC"),
                       **({"stays": folder} if moved else {}))
        word = "entry" if len(removed) == 1 else "entries"
        return (f"the waiver for {wanted} is revoked ({len(removed)} "
                f"recorded {word} removed). "
                + (stays if moved
                   else "The finding it silenced returns on the next run."))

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
            elif action == "copy":
                log.record("copied", actor=actor,
                           **{"from": source, "to": target})
            elif action == "convert document":
                log.record("converted", actor=actor,
                           **{"from": source, "to": target})
            elif action == "archive original":
                # A numbered name in the archive (free_archive_name) is
                # kept in as_name, so the log names the file on disk.
                renamed = ({"as_name": Path(target).name}
                           if Path(target).name != Path(source).name else {})
                log.record("archived", actor=actor,
                           file=Path(source).name,
                           to=str(Path(target).parent).replace("\\", "/"),
                           why="original of a converted document",
                           **renamed)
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
                         advice: str = "",
                         creates: bool = False) -> str | None:
        """The refusal for a place inside a misplaced archive, or None.

        ``subject`` names the file or folder, and ``folder`` is the place
        that would receive it. _misplaced_data_archive holds the rule. The
        refusal comes before any question, so nothing is asked and nothing
        changes. ``advice`` replaces the sentence that names the convention
        place. It is a format string, and {home} in it becomes that place.

        CHANGED (2026-10-06, archive rule): a place that would make a new
        Data/Archive or Doc/Archive is refused too (_find_new_top_archive).
        The owner, 2026-10-04: "It should not create the Archive in Data
        or Doc top folders". That refusal names the four places.
        ``creates`` is True when ``folder`` is the folder to create, so the
        refusal says that the folder itself is the new archive.

        CHANGED (2026-10-07, archive rule): in a chat rooted at a folder of
        many surveys (_root_kind), the place was judged from the chat root,
        and the names in the path decided where the survey starts. A master
        kept deep below such a folder, such as
        many/Work/data/original/archive/<survey>/<master>, then got a new
        Data/Archive. Now the code finds the surveys by the GLD layout
        (_layout_surveys). The read from the chat root stays, so each of
        its refusals stays. A place inside a survey of the layout is read
        again from that survey folder, as in a chat rooted there. A place in
        no survey of the layout that would make a new folder named archive
        gets a question back (which survey), and nothing changes. The
        owner, 2026-10-07: "If many surveys then we need to specify
        where... If not all surbeys, it should ask back".
        """
        refusal = self._archive_refusal_at(self.root, subject, folder,
                                           advice, creates)
        if refusal or _root_kind(self.root) != "many":
            return refusal
        layout = _layout_surveys(self.root)
        survey = next((survey for survey in layout
                       if Path(folder) == survey
                       or survey in Path(folder).parents), None)
        if survey is not None:
            return self._archive_refusal_at(survey, subject, folder, advice,
                                            creates)
        new = _new_archive_on_path(self.root, Path(folder))
        if new is None:
            return None
        where = new.relative_to(self.root).as_posix()
        said = (f"{subject} is a new archive folder"
                if creates and Path(folder) == new
                else f"{subject} would land in the new folder {where}")
        shown = "".join(ch for ch in said if ch.isprintable())
        return (f"{WHICH_SURVEY} {shown[:1].upper()}{shown[1:]}, and that "
                "place is in no survey of this folder by the GLD layout. "
                "The tool does not guess where an archive belongs. "
                f"{self._survey_list(layout)} Name the survey or the "
                "country, or open the chat at the survey folder. Nothing "
                "changed.")

    def _archive_flag(self, subject: str, folder: Path,
                      creates: bool = False) -> tuple[str, str]:
        """(a question back, a flag) for a place by the archive rule.

        Added 2026-10-27 (check audit): the file verbs, write_readme,
        convert_document, create_folder, split_pdf and merge_pdfs refused a
        place in a misplaced archive or a new Data/Archive or Doc/Archive
        before any question (_archive_refusal). They now show the rule and
        the convention place as a flag in the panel, ask "Are you sure you
        want to proceed?", and act on a yes. The owner's rule of 2026-10-01:
        flag a file operation, and do not restrict it. The question back of
        a folder of many surveys stays: the tool still does not guess the
        survey, and nothing changes until the person names it. Both are ""
        for a place that the rule accepts.
        """
        said = self._archive_refusal(subject, folder, creates=creates)
        if not said:
            return "", ""
        if said.startswith(WHICH_SURVEY):
            return said, ""
        text = said[len("refusing: "):] if said.startswith("refusing: ") \
            else said
        text = text.replace(" Nothing changed.", "").strip()
        text = text.replace(NO_TOP_ARCHIVE, NEW_TOP_ARCHIVE_FLAG)
        return "", text[:1].upper() + text[1:]

    def _folder_flags(self, folder: Path) -> list[str]:
        """The flags of a folder that a verb makes, before the question.

        The folder does not exist, and the tool makes it with its parents.
        A folder that the GLD structure does not name gets one more flag,
        and a new Doc subfolder says that the doc check reports it. Added
        2026-10-27 (check audit): the verbs refused such a folder."""
        rel = folder.relative_to(self.root).as_posix()
        shown = "".join(ch for ch in rel if ch.isprintable())
        flags = [f"The folder {shown} does not exist. The tool makes it, "
                 "with its parents."]
        flags += self._outside_gld_flags(self._under_survey(rel))
        return flags

    @staticmethod
    def _outside_gld_flags(inner: str) -> list[str]:
        """The flag of a folder outside the GLD structure, or [].

        ``inner`` is the path below the master or harmonized folder. A
        top archive (Data/Archive, Doc/Archive) has its own flag from the
        archive rule. Added 2026-10-27 (check audit)."""
        inner = inner.strip("/")
        if (not inner or _creatable_name(inner) is not None
                or inner in TOP_ARCHIVE_FOLDERS):
            return []
        shown = "".join(ch for ch in inner if ch.isprintable())
        flag = f"{shown} is not a folder that the GLD structure names."
        parts = inner.split("/")
        if parts[0].casefold() == "doc" and len(parts) > 1 and \
                parts[1].casefold() not in ("questionnaires", "technical"):
            flag += (" The doc check reports an extra Doc subfolder, and it "
                     "does not read the files in it.")
        return [flag]

    def _make_folders(self, folder: Path) -> str:
        """Make a folder and its parents inside the survey, and record it.

        "" when the folder is there, else the problem. Added 2026-10-27
        (check audit), for a verb whose destination folder did not exist."""
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return (f"Nothing changed: the folder could not be made "
                    f"({exc.strerror or exc}).")
        self._record_change("create folder", "",
                            folder.relative_to(self.root).as_posix())
        return ""

    def _archive_refusal_at(self, root: Path, subject: str, folder: Path,
                            advice: str = "",
                            creates: bool = False) -> str | None:
        """The refusal of _archive_refusal, with the place read from
        ``root``. Paths in the answer are relative to the chat root."""
        found = _find_misplaced_archive(root, folder)
        if found is None:
            new_top = _find_new_top_archive(root, folder)
            if new_top is None:
                return None
            where = new_top.relative_to(self.root).as_posix()
            said = (f"{subject} is a new archive at the top of "
                    f"{new_top.parent.name}"
                    if creates and Path(folder) == new_top
                    else f"{subject} would land in the new folder {where}")
            shown = "".join(ch for ch in said if ch.isprintable())
            return (f"refusing: {shown}. {ARCHIVE_RULE} {NO_TOP_ARCHIVE} "
                    "Nothing changed.")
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
        # The verb changed something (_says_unlogged reads it).
        self._acted = True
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
                          confirm, notes: tuple[str, ...] = ()) -> str:
        """The shared gate for rename, move and copy: confined, confirmed,
        recorded.

        Refuses the protected ReadMe, refuses to overwrite anything, prints
        exactly what will happen (control characters stripped), and acts only
        after the person at the keyboard types yes. It also refuses a
        destination inside a misplaced archive (see _misplaced_data_archive).
        Only the destination is tested, so a file can leave such a folder.
        A rename keeps the file in its folder, so a rename inside a
        misplaced archive is refused too. ``notes`` are the flags a copy
        prints in the panel before the question, and the numbered-name note
        of a move into an archive (move_file).
        """
        source = self._inside(source_raw)
        target = self._inside(target_raw)
        if not source.is_file():
            return f"{source_raw!r} is not a file in this survey."
        subject = source.relative_to(self.root).as_posix()
        if action == "rename":
            subject += f", renamed to {target.name},"
        # CHANGED (2026-10-27, check audit): a place by the archive rule and
        # a destination folder that does not exist were refused before the
        # question. Both are flags in the panel now, and the change happens
        # after the yes. The tool makes a missing folder, with its parents,
        # inside the survey. The guards against loss stay: the survey
        # confinement, the protected ReadMe, no overwrite, the typed yes.
        # The owner's rule of 2026-10-01: flag a file operation, and do not
        # restrict it.
        missing = not target.parent.is_dir()
        ask_back, archive_flag = self._archive_flag(subject, target.parent)
        if ask_back:
            return ask_back
        if source.name == PROTECTED_FILENAME or target.name == PROTECTED_FILENAME:
            return README_REFUSAL
        if target.exists():
            return (f"refusing: {str(target.relative_to(self.root))!r} already "
                    "exists, and nothing is ever overwritten.")
        if missing and target.parent.exists():
            return (f"refusing: {str(target.parent.relative_to(self.root))!r} "
                    "is a file, not a folder. Nothing changed.")
        flags = [archive_flag] if archive_flag else []
        if missing:
            flags += self._folder_flags(target.parent)
        rel_from = str(source.relative_to(self.root))
        rel_to = str(target.relative_to(self.root))
        shown_from = "".join(ch for ch in rel_from if ch.isprintable())
        shown_to = "".join(ch for ch in rel_to if ch.isprintable())
        caution = ""
        # A copy changes the folder it lands in, so the Data caution reads
        # the target for a copy and the source for a rename or a move.
        changed = rel_to if action == "copy" else rel_from
        if self._under_survey(changed).startswith("Data/"):
            caution = ("\n  CAUTION: this is inside the Data folder; re-run "
                       "data-check afterwards so the reports match the disk.")
        # CHANGED (2026-10-27, check audit): no metadata folder refused the
        # change (_NO_LOG_HOME). The panel now says that the run log will
        # not record it (_panel), and the change happens after the yes.
        lines = [
            f"The chat proposes to {action.upper()}:",
            f"  from: {shown_from}",
            f"  to  : {shown_to}{caution}",
        ]
        if action == "copy":
            lines.append(f"{source.name} is not changed and not deleted.")
            lines += ["".join(ch for ch in note if ch.isprintable())
                      for note in notes]
        else:
            # A move into an archive can carry the numbered-name note
            # (move_file).
            lines += ["".join(ch for ch in note if ch.isprintable())
                      for note in notes]
        lines += ["".join(ch for ch in flag if ch.isprintable())
                  for flag in flags]
        if flags or (action == "copy" and notes):
            lines.append("Are you sure you want to proceed?")
        self._panel(action, lines)
        answer = confirm(f"  Type yes to {action} this file: ").strip().lower()
        if not ui.is_yes(answer):
            self._record_decline(f"{action} {rel_from} to {rel_to}", rel_to)
            return "the person at the keyboard did not confirm; nothing changed."
        if target.exists():  # re-checked at act time, same rule as filing.py
            return "refusing: the target appeared in the meantime; nothing changed."
        if missing:
            made = self._make_folders(target.parent)
            if made:
                return made
        if action == "copy":
            failed = _copy_verified(source, target)
        else:
            failed = self._rename_only(action, source, target, rel_from,
                                       rel_to)
        if failed:
            return failed
        self._record_change(action, rel_from, rel_to)
        done = "copied" if action == "copy" else f"{action}d"
        return (f"{done}: {rel_from} -> {rel_to}. Recorded in "
                f"{CHANGES_FILENAME}.")

    def _rename_only(self, action: str, source: Path, target: Path,
                     rel_from: str, rel_to: str,
                     waiver_reason: str | None = None) -> str:
        """Move or rename one file with one rename. "" when it is done.

        ``waiver_reason`` is given by _waive_data_file (added 2026-10-15,
        data waiver). A refusal then says "Nothing was waived", and the run
        log records not_waived with the reason in place of not_moved.

        CHANGED (2026-10-15, held file): the move used shutil.move. When
        Windows refused the rename because another program held the file
        (OneDrive, an open program, an antivirus program), shutil.move
        copied the file to the target and then failed to delete the
        source. The copy stayed, the original stayed, the error reached
        the chat, and no change was recorded. The owner, 2026-10-15: "it
        says it cannot move the file out of Archive. It only created a
        copy." The source and the target are in the same survey folder,
        so a rename is enough. file_retry.rename tries again after short
        waits. When the rename still fails, nothing is copied and nothing
        changes, the answer says why in plain words, and the run log
        records the failed attempt. The change is recorded only when the
        source is gone and the target is there.
        """
        done = ("waived" if waiver_reason is not None
                else "moved" if action == "move" else "renamed")
        try:
            _file_retry().rename(source, target)
        except PermissionError:
            system = "Windows" if os.name == "nt" else "the system"
            answer = HELD_FILE.format(done=done, system=system,
                                      name=source.name)
            why = "another program is using the file"
        except OSError as exc:
            why = f"{type(exc).__name__}: {exc.strerror or exc}"
            answer = (f"Nothing was {done}: the system refused it ({why}). "
                      f"{rel_from} stays where it is.")
        else:
            if not os.path.lexists(source) and target.is_file():
                return ""
            why = "the file was not in its new place after the rename"
            answer = (f"The {action} of {rel_from} did not finish: {why}. "
                      "Nothing was recorded. List both folders before you "
                      "ask again.")
            if waiver_reason is not None:
                answer = f"Nothing was waived. {answer}"
        log = self._run_log(rel_from)
        if log is not None and waiver_reason is not None:
            log.record("not_waived", outcome="failed",
                       actor="person via chat", file=rel_from, why=why,
                       reason=waiver_reason,
                       **{"from": rel_from, "to": rel_to})
        elif log is not None:
            log.record("not_moved", outcome="failed", actor="person via chat",
                       action=action, why=why,
                       **{"from": rel_from, "to": rel_to})
        return answer

    @_says_unlogged
    def rename_file(self, path: str, new_name: str, confirm=input) -> str:
        """Rename one file in place, after a typed yes at the keyboard."""
        new_name = Path(str(new_name)).name  # a name, never a path
        if not new_name:
            return "give the new filename."
        source = self._inside(path)
        return self._gated_file_change(
            "rename", path, str(source.parent / new_name), confirm
        )

    @_says_unlogged
    def move_file(self, path: str, destination: str, confirm=input) -> str:
        """Move one file into an existing survey folder, after a typed yes.

        CHANGED (2026-10-07, archive rule): a move into an archive folder
        (survey_paths.is_archived) whose name is taken was refused. Now the
        file takes the first free numbered name, such as oldcopy1.pdf, then
        oldcopy2.pdf, and the panel says so before the question. The owner
        chose "Number on a name clash". A taken name in any other folder is
        still refused, because nothing is ever overwritten.

        CHANGED (2026-10-15, held file): when the archive file of that name
        holds the same bytes (sha256), the panel also says that an
        identical copy is there, probably from a move that did not finish.
        The old move left such a copy when Windows held the file. The move
        takes the numbered name as before.
        """
        source = self._inside(path)
        dest_dir = self._inside(destination)
        # CHANGED (2026-10-27, check audit): a destination folder that does
        # not exist was refused. The panel now flags it, and the move makes
        # it after the yes (_gated_file_change). A file in its place is
        # still refused.
        if dest_dir.exists() and not dest_dir.is_dir():
            return f"{destination!r} is not a folder in this survey."
        name = source.name
        notes: tuple[str, ...] = ()
        if (os.path.lexists(dest_dir / name) and source.is_file()
                and is_archived(self.root, dest_dir)):
            free = free_archive_name(dest_dir, name)
            if free is not None:
                shown = dest_dir.relative_to(self.root).as_posix()
                if _same_content(source, dest_dir / name):
                    notes += (IDENTICAL_COPY.format(name=name, archive=shown),)
                notes += (f"{name} already exists in {shown}. Nothing is "
                          f"overwritten: the file takes the name {free}.",)
                name = free
        return self._gated_file_change(
            "move", path, str(dest_dir / name), confirm, notes=notes
        )

    @_says_unlogged
    def copy_file(self, path: str, destination: str, new_name: str = "",
                  confirm=input) -> str:
        """Copy one file into an existing survey folder, after a typed yes.

        Any file, data files included, into any existing folder of the
        survey. The owner, 2026-10-01: "No let me copy data files, stop
        being so strict." The guards against loss stay: the survey
        confinement, the protected ReadMe, no overwrite, the misplaced-
        archive rule, a typed yes and a record. Where a copy can make a
        check stop, the panel flags it before the question:

          * a copy into Doc (not into an archive of Doc), because the doc
            check can see an exact copy as a duplicate and classifies an
            unfiled copy again;
          * a data file copied into Doc (not into an archive of Doc),
            because the doc check sends a document's text to the model;
          * a copy into Data (not into Data/Original/Archive,
            Data/Stata/Archive or an old Data/Archive), because a second
            copy of a dataset can make data-check say REVIEW;
          * a name that exists at the destination: the copy takes the
            free name <stem>-copy<suffix>, then <stem>-copy2<suffix>;
          * a change of the document type in the name.

        The source never changes. The copy is written to a .part file,
        compared with the source by sha256, and only then put in place.
        """
        source = self._inside(path)
        dest_dir = self._inside(destination)
        if not source.is_file():
            return f"{path!r} is not a file in this survey."
        # CHANGED (2026-10-27, check audit): a destination folder that does
        # not exist was refused. The copy makes it after the yes, and the
        # panel flags it (_gated_file_change).
        if dest_dir.exists() and not dest_dir.is_dir():
            return f"{destination!r} is not a folder in this survey."
        name = Path(str(new_name).strip()).name or source.name  # a name, never a path
        if name == "..":
            return "give a file name for the copy, not a folder."
        if source.name == PROTECTED_FILENAME or name == PROTECTED_FILENAME:
            return README_REFUSAL
        notes: list[str] = []
        dest_rel = dest_dir.relative_to(self.root).as_posix() if dest_dir != self.root else "."
        if os.path.lexists(dest_dir / name):
            free = _free_copy_name(dest_dir, name)
            if free is None:
                return (f"refusing: {name} already exists in {dest_rel}, and "
                        "no free name was found. Nothing changed.")
            notes.append(f"{name} already exists in {dest_rel}. Nothing is "
                         f"overwritten: the copy takes the free name {free}.")
            name = free
        target = dest_dir / name
        rel_from = source.relative_to(self.root).as_posix()
        rel_to = target.relative_to(self.root).as_posix()
        # The folder names are compared in any capitals, as the archive
        # rule compares them.
        under_to = _plain(self._under_survey(rel_to))
        if under_to.startswith("doc/") and not _in_doc_archive(under_to):
            notes.append(COPY_DOC_FLAG)
            if _data_rule_note(rel_from):
                notes.append(COPY_DATA_INTO_DOC_FLAG)
        elif under_to.startswith("data/") and not _in_data_archive(under_to):
            notes.append(COPY_DATA_FLAG)
        type_line = _type_change_line(source.name, target.name)
        if type_line:
            notes.append(type_line)
        return self._gated_file_change("copy", path, str(target), confirm,
                                       notes=tuple(notes))

    def _readme_home(self) -> Path:
        """The default folder of write_readme: Work in the _A_GLD folder.

        The same place harmonization-readiness puts its Work folder
        (run_readiness.find_work_folder): Work in the survey's harmonized
        _A_GLD folder, or <survey>/Work when there is none. No check reads
        Work. A chat rooted at the master folder still finds it, because
        the survey folder holds both.
        """
        survey = survey_folder_of(self.root)
        try:
            harmonized = sorted(p for p in survey.iterdir()
                                if p.is_dir() and p.name.endswith("_A_GLD"))
        except OSError:
            harmonized = []
        if self.root.name.endswith("_A_GLD"):
            harmonized = [self.root]
        return (harmonized[-1] if harmonized else survey) / "Work"

    @_says_unlogged
    def write_readme(self, text: str, mode: str = "add", folder: str = "",
                     name: str = "", confirm=input, panel=None) -> str:
        """Write a note file, after a typed yes at the keyboard.

        Three modes. ``create`` writes a new file and never replaces one.
        ``add`` puts a dated entry at the end of an existing file. ``edit``
        replaces the text; the panel shows the changed lines, and the old
        version goes to the end of the history file next to it, for
        example readme.history.txt. The default place is Work/readme.txt
        in the survey's _A_GLD folder, where no check reads it. Any other
        existing folder inside the survey works on request. A folder that
        a check reads (Data, Doc and their subfolders) gets a flag in the
        panel and "Are you sure you want to proceed?". So does a name that
        does not end in .txt (README_NOT_TXT_FLAG), and an existing file
        larger than README_MAX_BYTES (README_LARGE_FLAG, or
        README_LARGE_ADD_FLAG for an add). The panel of a large file shows
        no changed lines, because the lines can be rows of a dataset.

        The guards against loss stay: the survey confinement, the
        misplaced-archive rule, no overwrite of another file, the history
        of an edit, the protected provenance ReadMe, a typed yes and a
        record in the change records, as move_file. ``panel`` draws the
        panel (ui.confirm_panel when it is None).
        """
        mode = str(mode or "add").strip().lower()
        if mode not in README_MODES:
            return ("give the mode create, add or edit. Nothing changed.")
        name = Path(str(name or "").strip()).name or README_NAME
        folder_text = str(folder or "").strip()
        if (_plain(name) == _plain(PROTECTED_FILENAME)
                or _plain(Path(folder_text).name) == _plain(PROTECTED_FILENAME)):
            return README_PROVENANCE_REFUSAL
        if name in (".txt", ".."):
            return ("give a file name for the note, for example "
                    "readme.txt. Nothing changed.")
        # The owner, 2026-10-02: a flag, not a refusal. The panel says it.
        not_txt = not name.lower().endswith(".txt")
        body = "\n".join(str(text or "").replace("\r\n", "\n")
                         .replace("\r", "\n").rstrip().splitlines())
        if not body.strip():
            return "give the text of the note. Nothing changed."
        if len(body) > README_MAX_CHARS:
            return (f"the note holds at most {README_MAX_CHARS:,} "
                    f"characters, and this text has {len(body):,}. Write "
                    "it in parts with mode add. Nothing changed.")
        # CHANGED (2026-10-27, check audit): no metadata folder refused the
        # note (_NO_LOG_HOME). The panel now says that the run log will not
        # record it, and the note is written after the yes.
        survey = survey_folder_of(self.root).resolve()
        if folder_text:
            place = self._inside(folder_text)
            if not place.is_dir():
                return (f"{folder_text!r} is not a folder in this survey. "
                        "Nothing changed.")
            make_folder = False
        else:
            place = self._readme_home().resolve()
            if place != survey and survey not in place.parents:
                return ("the Work folder is outside the survey, so nothing "
                        "changed.")
            make_folder = not place.is_dir()
            if make_folder and not place.parent.is_dir():
                return (f"the folder {place.parent.name!r} does not exist, "
                        "so Work cannot be made. Nothing changed.")
        target = place / name
        # CHANGED (2026-10-03, household list): the note tool refuses
        # household-heads.csv by its name and through a link, before any
        # read. An edit would copy the ids to a history file that the read
        # tools return. Owner, 2026-10-03: "the household id should he
        # stored somewhere but not in the output".
        if household_guard.refused(name, target):
            return household_guard.REFUSAL
        if row_values_guard.holds_row_values(target):
            return row_values_guard.REASON
        shown_rel = target.relative_to(survey).as_posix()
        # CHANGED (2026-10-27, check audit): a place by the archive rule was
        # refused. It is a flag in the panel now (_archive_flag).
        ask_back, archive_flag = self._archive_flag(shown_rel, place)
        if ask_back:
            return ask_back
        history = place / (Path(name).stem + README_HISTORY_SUFFIX)
        old_bytes = b""
        large = False
        if mode == "create":
            if os.path.lexists(target):
                return (f"refusing: {shown_rel} already exists, and nothing "
                        "is ever overwritten. Use mode add for a dated "
                        "entry, or mode edit to change the text.")
        else:
            if os.path.islink(target) or not target.is_file():
                return (f"{shown_rel} does not exist. Use mode create for a "
                        "new note. Nothing changed.")
            large = target.stat().st_size > README_MAX_BYTES
            old_bytes = target.read_bytes()
        old_text = old_bytes.decode("utf-8", errors="replace")
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        if mode == "create":
            new_text = body + "\n"
            written = body
        elif mode == "add":
            lead = "" if not old_text or old_text.endswith("\n") else "\n"
            written = f"[{stamp}]\n{body}"
            new_text = old_text + lead + "\n" + written + "\n"
        else:
            new_text = body + "\n"
            written = body
            if new_text == old_text:
                return (f"{shown_rel} already holds this text. Nothing "
                        "changed.")

        def printable(line: str) -> str:
            return "".join(ch for ch in line if ch.isprintable())

        words = {"create": "create a new file",
                 "add": "add a dated entry at the end",
                 "edit": "edit: replace the text"}
        lines = [f"The chat proposes to WRITE A NOTE ({words[mode]}):",
                 f"  file: {printable(shown_rel)}"]
        if make_folder:
            lines.append(f"  The folder {printable(place.relative_to(survey).as_posix())} "
                         "does not exist yet. It is made first.")
        if mode == "edit":
            lines.append(f"  The old version goes to the end of "
                         f"{printable(history.relative_to(survey).as_posix())}.")
        if mode == "edit" and large:
            lines.append("The file is large, so the panel does not show the "
                         "changed lines.")
            lines.append("The new text:")
            lines += ["    | " + printable(line)
                      for line in written.splitlines()]
        elif mode == "edit":
            lines.append("The changed lines (- old, + new):")
            import difflib  # noqa: PLC0415

            diff = [line for line in difflib.unified_diff(
                old_text.splitlines(), new_text.splitlines(),
                lineterm="", n=0)
                if not line.startswith(("---", "+++", "@@"))]
            for line in diff[:README_DIFF_LINES]:
                lines.append("    " + printable(line))
            if len(diff) > README_DIFF_LINES:
                lines.append(f"    ({len(diff) - README_DIFF_LINES} more "
                             "changed line(s) not shown)")
        else:
            lines.append("The exact text:")
            lines += ["    | " + printable(line)
                      for line in written.splitlines()]
        under = _plain(self._under_survey(shown_rel))
        flags = []
        if not_txt:
            flags.append(README_NOT_TXT_FLAG)
        if large:
            flags.append(README_LARGE_FLAG if mode == "edit"
                         else README_LARGE_ADD_FLAG)
        if under.startswith("data/"):
            flags.append(README_DATA_FLAG)
        elif under.startswith("doc/"):
            flags.append(README_DOC_FLAG)
        if archive_flag:
            flags.append(archive_flag)
        lines += flags
        lines.append("Write notes about decisions, files and steps, never "
                     "values from the data.")
        if flags:
            lines.append(README_PROCEED)
        self._panel("write note", lines, panel)
        try:
            answer = confirm("  Type yes to write this note: ")
        except EOFError:
            answer = ""
        if not ui.is_yes(answer):
            self._record_decline(f"write note {shown_rel}"[:120], shown_rel)
            return "the person at the keyboard did not confirm; nothing changed."
        # Re-checked at act time: the disk can change while the panel waits.
        if mode == "create" and os.path.lexists(target):
            return ("refusing: the file appeared in the meantime; nothing "
                    "changed.")
        if mode != "create" and (not target.is_file()
                                 or target.read_bytes() != old_bytes):
            return ("refusing: the file changed in the meantime; nothing "
                    "changed.")
        if make_folder:
            place.mkdir()
        if mode == "create":
            with open(target, "x", encoding="utf-8", newline="\n") as handle:
                handle.write(new_text)
        elif mode == "add":
            with open(target, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(new_text[len(old_text):])
        else:
            # The old version is saved first. The new text is written
            # through a temporary file and one rename, so a crash leaves
            # the old text or the new text, never half of it.
            with open(history, "ab") as handle:
                handle.write(f"[{stamp}] the version before an edit by "
                             f"write_readme:\n".encode("utf-8"))
                handle.write(old_bytes)
                if not old_bytes.endswith(b"\n"):
                    handle.write(b"\n")
                handle.write(b"\n")
                handle.flush()
                os.fsync(handle.fileno())
            temporary = target.with_name(f".{target.name}.part")
            temporary.write_text(new_text, encoding="utf-8", newline="\n")
            os.replace(temporary, target)
        history_rel = (history.relative_to(survey).as_posix()
                       if mode == "edit" else None)
        log = self._run_log(shown_rel)
        if log is not None:
            log.record("readme_written", actor="person via chat",
                       path=shown_rel, mode=mode, history=history_rel)
        self._record_receipt(f"write note ({mode})", history_rel or "",
                             shown_rel)
        tail = (f" The old version is in {history_rel}." if history_rel
                else "")
        return (f"wrote {shown_rel} ({mode}).{tail} Recorded in "
                f"{CHANGES_FILENAME}.")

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
        resolved = self._inside(text, values_ok=True)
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
        whatever mode the call asked for. The values in a gated file
        never leave this computer through this tool, and a hex or strings
        view of a dataset shows the values of real people. A document under Doc
        keeps every mode, because read_document already sends document text
        to the model. A text file outside Data is not gated, so a .csv or
        .txt dataset kept there sends its first bytes, as read_document
        sends its rows.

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
        # CHANGED (2026-10-03, household list): a relative path goes on to
        # file_inspect without _inside, so the guard runs here too, on the
        # name asked and on the file behind a link.
        if household_guard.refused(path, self.root / rel):
            return household_guard.REFUSAL
        note = _data_rule_note(rel)
        # CHANGED (2026-11-12, saved approved values): a file that holds row
        # values gets the gate of a data file. It is known by its folder,
        # through a link, and by its first line when a copy has another
        # name. The answer has the size, the checksum and the reason.
        if not note and row_values_guard.holds_row_values(rel, self.root / rel):
            note = (f"{row_values_guard.REASON} The tool answered in "
                    "metadata mode, whatever mode the call asked for.")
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

    @_says_unlogged
    def convert_document(self, path: str, confirm=input) -> str:
        """Convert one document the pipeline cannot read, after a typed yes.

        A .doc or .ppt, or a damaged .rtf, .odt or .xls, is unreadable
        to this pipeline, so it is reported as unreadable on every run
        and nobody can act on it. This makes the readable copy without
        leaving the chat. A valid .rtf or .odt reads since 2026-09-17, and
        this still converts one when a person asks.

        The original is KEPT and moved into the Archive of its folder: a
        document in Doc/Technical or Doc/Questionnaires, at any depth, goes
        into Doc/Technical/Archive or Doc/Questionnaires/Archive. Any other
        document in Doc goes into Doc/Technical/Archive, because its folder
        is not known yet (the owner chose "Doc/Technical/Archive",
        2026-10-04). The Doc folder is the top folder named Doc of the
        source's own survey (_is_survey_top), whatever the master folder is
        called. A Doc folder above the master folder does not count. A
        document outside it, such as one in Work/doc,
        keeps its original in an Archive folder beside it. A data file
        directly in the survey's Data folder is refused, because no tool
        creates a new Data/Archive. Nothing is deleted and nothing is
        overwritten: a target that already exists is refused. CHANGED
        (2026-10-07, archive rule): an archive name already taken was
        refused too. Now the original takes the first free numbered name,
        such as report1.rtf (free_archive_name). The owner chose "Number on
        a name clash".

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

        # CHANGED (2026-10-06, archive rule): the original archives into
        # the Archive of its Doc subfolder, and no longer into Doc/Archive.
        # The owner, 2026-10-04: "It should be permitted to do that for
        # Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It
        # should not create the Archive in Data or Doc top folders". A
        # source whose Doc subfolder is not known (the top of Doc, or
        # another subfolder) goes to Doc/Technical/Archive. The promotion
        # into _A_GLD leaves these archives behind.
        # The Doc folder is the folder named doc, in any capitals, that is a
        # top folder of the survey (_is_survey_top). A
        # subfolder named doc below Doc/Technical, such as
        # Doc/Technical/doc/manual.doc, is not the Doc folder. The nearest
        # match put that original into Doc/Technical/doc/Technical/Archive.
        # CHANGED (2026-10-06, archive rule, check round 2): the outermost
        # folder named doc was taken, so Work/doc/w.rtf went into the new
        # folder Work/doc/Technical/Archive. A folder named doc outside the
        # survey's Doc, such as Work/doc or Data/Additional Data/Doc, is
        # not the Doc folder, and its file keeps the original beside it.
        # CHANGED (2026-10-07, archive rule, check round 4): the search went
        # up to the root. In a chat rooted at a folder of many surveys, a
        # survey kept below a folder named Doc, such as
        # many/Doc/GEO/GEO_2024_LFS/<master>, sent the originals of its Doc
        # and of its Data into many/Doc/Technical/Archive, outside the
        # survey. The search now stops at the outermost master or harmonized
        # folder of the source (_outer_survey_folder), so only the Doc of
        # the source's own survey counts.
        doc_dir = None
        outer = _outer_survey_folder(self.root, source)
        for ancestor in source.parents:
            if ancestor == outer:
                break
            if (ancestor.name.casefold() == "doc"
                    and _is_survey_top(self.root, ancestor)):
                doc_dir = ancestor
            if ancestor == self.root:
                break
        if doc_dir is not None:
            below = source.relative_to(doc_dir).parts
            first = below[0].casefold() if len(below) > 1 else ""
            if first == doc_check.ARCHIVE_DIRNAME.casefold():
                # A document in an old Doc/Archive stays in it: nothing
                # moves out of an old archive. Its own archive is that
                # folder, so the name check below refuses the step.
                home = doc_dir
            elif first in {name.casefold()
                           for name in doc_check.ARCHIVE_HOMES}:
                home = doc_dir / below[0]
            else:
                home = doc_dir / doc_check.DEFAULT_ARCHIVE_HOME
            archive = doc_check.archive_dir(home)
        else:
            archive = doc_check.archive_dir(source.parent)
        archived = archive / source.name
        rel = source.relative_to(self.root)
        shown_archive = archive.relative_to(self.root).as_posix()
        # A source outside Doc archives beside itself. A file directly in
        # Data/Original or Data/Stata archives into Data/Original/Archive or
        # Data/Stata/Archive, which are valid archives. For a file in a
        # subfolder of them, such as a corrupted .xls in
        # Data/Original/2024_delivery, that place is a misplaced archive.
        # A source already inside one would put the new copy there too.
        # Both are refused before anything else. This tool cannot put the
        # original into a valid archive from there, so the refusal tells
        # the person to do the work by hand. A file directly in Data would
        # need a new Data/Archive, and that is refused too.
        # CHANGED (2026-10-27, check audit): these places were refused
        # before the question. They are flags in the panel now, and the
        # conversion happens after the yes (_archive_flag). No metadata
        # folder was refused too (_NO_LOG_HOME). The panel now says that
        # the run log will not record the change. The owner's rule of
        # 2026-10-01: flag a file operation, and do not restrict it.
        archive_flags: list[str] = []
        for subject, place in (
                (target.relative_to(self.root).as_posix(), target.parent),
                (f"the original {rel.as_posix()}", archive)):
            ask_back, flag = self._archive_flag(subject, place)
            if ask_back:
                return ask_back
            if flag and flag not in archive_flags:
                archive_flags.append(flag)
        if target.exists():
            return (f"refusing: {target.name} already exists. Nothing is "
                    "overwritten; a person settles which copy to keep.")
        converter = doc_check.converter_for(source.suffix)
        if converter is None:
            return ("refusing: no converter for this format is installed "
                    "on this machine. Install LibreOffice, or save the "
                    f"file as {target_ext} by hand.")
        # A source that already sits in its own archive, such as a document
        # in an old Doc/Archive or in Doc/Technical/Archive, has no archive
        # to move to: nothing moves out of an archive. Its name is taken by
        # the source itself, so the refusal of a taken name stays for it.
        free = (None if archive == source.parent
                else free_archive_name(archive, source.name))
        if archive == source.parent:
            log = self._run_log(str(rel))
            if log is not None:
                log.record("not_converted", outcome="refused",
                           actor="person via chat", file=source.name,
                           why=f"{shown_archive}/{source.name} already exists")
            return (f"refusing: {shown_archive}/{source.name} "
                    "already exists. Nothing changed.")
        if free is None:
            # Refused BEFORE the ask: a typed yes is never spent on a
            # conversion that cannot happen. The refusal is recorded,
            # because a refusal with no record erases the attempt and
            # the reason together.
            why = (f"{shown_archive} has no free numbered name for "
                   f"{source.name}")
            log = self._run_log(str(rel))
            if log is not None:
                log.record("not_converted", outcome="refused",
                           actor="person via chat", file=source.name,
                           why=why)
            return f"refusing: {why}. Nothing changed."
        # CHANGED (2026-10-07, archive rule): a taken name was refused here.
        # Now the original takes the first free numbered name.
        archived = archive / free
        renamed = ([f"{source.name} already exists there, so the original "
                    f"takes the name {free}."]
                   if free != source.name else [])
        self._panel("convert this document", [
            f"CONVERT one document, using {converter[0]}:",
            f"  {rel}",
            f"  ==> {target.name}",
            "",
            f"The original is kept and MOVED into {shown_archive},",
            "which is created if it is not there. Nothing is deleted and",
            "nothing is overwritten.",
            *renamed,
            *archive_flags,
            *(["Are you sure you want to proceed?"] if archive_flags else []),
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
            if os.path.lexists(archived):
                # The name was taken after the question. The next free
                # number answers, so nothing is overwritten.
                again = free_archive_name(archive, source.name)
                if again is None:
                    raise OSError(f"{shown_archive} has no free numbered "
                                  f"name for {source.name}")
                archived = archive / again
            source.replace(archived)
        except OSError as exc:
            log = self._run_log(str(rel))
            if log is not None:
                log.record("not_archived", outcome="failed",
                           actor="person via chat", file=source.name,
                           to=shown_archive, why=str(exc))
            return (f"converted: {target.name} is there. The original could "
                    f"not be archived ({exc}), so it is still beside it and "
                    "will be reported unreadable again.")
        self._record_change("archive original", str(rel),
                            str(archived.relative_to(self.root)))
        return (f"converted: {rel} became {target.name}. The original moved "
                f"to {shown_archive}/{archived.name}. "
                f"Both recorded in {CHANGES_FILENAME}.")

    @_says_unlogged
    def create_folder(self, path: str, confirm=input, surveys: str = "") -> str:
        """Create one GLD folder inside the survey, after a typed yes.

        Only the folders the GFFS contract names, and only inside the
        survey. doc-check reports a missing Doc/Questionnaires as something
        that has to be created, and this is what creates it without anyone
        leaving the chat.

        A folder the contract does not name is refused. Creating one would
        make a place documents could be filed into that no check looks at,
        which is the drift the contract exists to stop.

        The archives are Data/Original/Archive, Data/Stata/Archive,
        Doc/Questionnaires/Archive and Doc/Technical/Archive
        (ARCHIVE_FOLDERS). The two data archives are refused inside a
        harmonized (_A_GLD) folder. The convention puts them in the master
        folder only, because the harmonized folder's Data holds outputs, not
        deliveries. The two document archives are allowed in both folders.
        A new Data/Archive or Doc/Archive is refused with ARCHIVE_RULE, which
        names the four places (the owner, 2026-10-04: "It should not create
        the Archive in Data or Doc top folders"). An old one that exists is
        reported as there. A folder inside a misplaced archive, or the
        misplaced archive itself, is refused (see _misplaced_data_archive).
        A path that puts a master or harmonized folder inside a Data or Doc
        folder is refused too, because the contract check reads only the
        part after that name.

        CHANGED (2026-10-07, archive rule): in a chat rooted at a survey
        folder or at a folder of many surveys, a path that names no master
        or harmonized folder, such as Doc/Technical/Archive, made that
        folder at the top of the root, outside every survey. Now the tool
        finds the master folders by the GLD layout (_folders_by_layout). A
        survey folder has one survey, so the folder goes into its master
        folder. A folder of many surveys never guesses: with no ``surveys``,
        the answer is a question back (which survey or country), and nothing
        changes. ``surveys`` is "all" for every survey of the folder, or the
        names the person gave: a survey folder, a master folder, a country
        folder or a country code, separated by commas. The owner,
        2026-10-07: "if i say add doc/technical/arhicve in all surveys then
        it should know that. If not all surbeys, it should ask back, what
        country do you want me to add it".
        """
        target = self._inside(path)
        by_layout = self._folders_by_layout(target, str(surveys or "").strip())
        if isinstance(by_layout, str):
            return by_layout
        if by_layout is not None:
            return self._create_folders(by_layout, confirm)
        planned = self._plan_folder(target)
        if isinstance(planned, str):
            return planned
        target, rel, missing, flags = planned
        shown = "".join(ch for ch in str(rel) if ch.isprintable())
        # CHANGED (2026-10-27, check audit): no metadata folder refused the
        # folder (_NO_LOG_HOME), and _plan_folder refused a place outside
        # the GLD structure or the archive rule. Both are flags in the
        # panel now, and the folder is made after the yes.
        self._panel("create folder", [
            "The chat proposes to CREATE a folder:",
            f"  {shown}",
            f"  {len(missing)} folder(s) will be made, parents included.",
            "Nothing is written into it and no file moves.",
            *["".join(ch for ch in flag if ch.isprintable())
              for flag in flags],
            *(["Are you sure you want to proceed?"] if flags else []),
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

    def _plan_folder(self, target: Path, master: Path | None = None):
        """The checks of create_folder for one folder.

        The answer is a sentence when the folder is refused or already
        there, or the triple (target, rel, missing) of a folder to make.
        ``master`` is the master or harmonized folder that holds the
        contract path, when _folders_by_layout found it. Without it, the
        folder is found by its name in the path, as before.
        """
        rel = target.relative_to(self.root)
        # Data/Stata/2022/Archive is not a contract folder, and the check
        # below refuses it too. This refusal comes first because it says
        # where the archive belongs. It also stops a contract path nested
        # below a misplaced archive, such as
        # Data/Stata/2022/archive/<master>/Data/Archive, whose parents the
        # mkdir would make.
        # CHANGED (2026-10-27, check audit): the archive rule, a master folder
        # inside Data or Doc, a folder that the GLD structure does not name
        # and a data archive in a harmonized folder were refusals. They are
        # flags now, and the folder is made after the yes. The owner's rule
        # of 2026-10-01: flag a file operation, and do not restrict it. The
        # question back of a folder of many surveys stays.
        asks, archive_flag = self._archive_flag(
            f"the folder {rel.as_posix()}", target, creates=True)
        flags = [archive_flag] if archive_flag else []
        if master is not None:
            parts = target.relative_to(master).parts
            cut = 0
            base = master.name
        else:
            # What the contract names is the path UNDER the master or
            # harmonized folder. The root may be either the container that
            # holds them or one of them, so the folder is found by its name
            # rather than by counting path components.
            parts = rel.parts
            cut = 0
            for i, part in enumerate(parts):
                if _MASTER_OR_HARMONIZED.fullmatch(part):
                    cut = i + 1
                    break
            else:
                # CHANGED (2026-10-06, archive rule, check round 3): a master
                # folder with another name, such as GEO_2024_LFS_M, gave no
                # cut, so the four archives were refused in it. The real
                # folders decide then: the contract path starts at the first
                # folder named Data, Doc, Programs or Work, the place
                # _is_survey_top takes as a top folder.
                for i, part in enumerate(parts):
                    if part.casefold() in _NOT_SURVEY_TOP_HOLDERS:
                        cut = i
                        break
            # A master or harmonized name below a Data or Doc folder is a
            # copy nested inside a survey folder, such as
            # Data/Stata/<master>/Doc in a chat rooted at the master folder.
            # The contract check below reads only the path after that name,
            # so it would allow the copy.
            nested_in = [part for part in parts[:max(cut - 1, 0)]
                         if part.casefold() in ("data", "doc")]
            if nested_in:
                shown = "".join(
                    ch for ch in (f"the folder {rel.as_posix()} puts "
                                  f"{parts[cut - 1]} inside a {nested_in[0]} "
                                  "folder")
                    if ch.isprintable())
                flags.append(f"{shown[:1].upper()}{shown[1:]}. A master or "
                             "harmonized folder never sits inside Data or "
                             "Doc.")
            # The name that decides is the folder the contract path sits
            # under. With no folder above the contract path, the root itself
            # is that folder.
            base = parts[cut - 1] if cut else self.root.name
        inner = "/".join(parts[cut:])
        if not inner:
            return ("give a folder inside the master or harmonized folder, "
                    "for example GEO_2024_LFS_V01_M/Doc/Questionnaires.")
        if inner in TOP_ARCHIVE_FOLDERS:
            if asks:
                return asks
            # An old archive that a survey already has stays as it is. A new
            # one has the flag of the archive rule above.
            existing = _existing_archive_folder(target.parent)
            if existing is not None or target.is_dir():
                shown = (existing or target).relative_to(self.root).as_posix()
                return (f"{shown!r} already exists; nothing to do. "
                        f"{ARCHIVE_RULE}")
        flags += self._outside_gld_flags(inner)
        if inner in DATA_ARCHIVE_FOLDERS:
            harmonized = _HARMONIZED_SUFFIX.search(base)
            if harmonized:
                master_name = base[:harmonized.start()]
                flags.append(f"{inner} belongs in the master folder only, "
                             "because the harmonized folder's Data holds "
                             "outputs, not deliveries. The convention place "
                             f"is {master_name}/{inner}.")
        if asks:
            return asks
        if inner in ARCHIVE_FOLDERS:
            # A person makes an archive by hand, often in lowercase. On a
            # case-sensitive disk a new Archive would sit beside it, so the
            # existing folder answers.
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
        return target, rel, missing, flags

    def _folders_by_layout(self, target: Path, surveys: str):
        """The master folders that create_folder works in, by the GLD layout.

        The answer is None when the old rule applies: the chat is rooted at
        or inside a master or harmonized folder, the path to ``target``
        names one, or the path below its survey folder does not start with
        Data, Doc, Programs or Work. Otherwise the answer is a sentence (a question back or a
        refusal, and nothing changes), or the list of pairs (master folder,
        folder to make). _root_kind and _layout_surveys hold the layout.
        Added 2026-10-07 (archive rule).
        """
        kind = _root_kind(self.root)
        if kind == "inside":
            if surveys:
                return ("refusing: this chat is rooted inside one survey, so "
                        "give the path of the folder, such as "
                        "Doc/Technical/Archive, without surveys. Nothing "
                        "changed.")
            return None
        # A path through a master or harmonized folder, at any depth, names
        # its folder, and the old rule reads the contract path after it.
        if any(_names_survey_folder(part)
               for part in target.relative_to(self.root).parts):
            if surveys:
                return ("refusing: the path already names a master or "
                        "harmonized folder. Give either that path, or "
                        "surveys and a folder inside the master folder, "
                        "such as Doc/Technical/Archive. Nothing changed.")
            return None
        layout = [self.root] if kind == "survey" else _layout_surveys(self.root)
        holder = next((survey for survey in layout
                       if target == survey or survey in target.parents),
                      None)
        if surveys:
            if holder is not None and holder != self.root:
                return ("refusing: the path already names a survey. Give "
                        "either that path, or surveys and a folder inside "
                        "the master folder, such as Doc/Technical/Archive. "
                        "Nothing changed.")
            inner_path = target.relative_to(self.root)
            selected = self._select_surveys(layout, surveys)
            if isinstance(selected, str):
                return selected
        elif holder is None:
            # A folder of many surveys, and the path is in none of them.
            # create_folder makes only folders of a master, so any folder
            # here would be a guess.
            selected = []
        else:
            # Only a path that starts with a top folder of a master, such as
            # Doc/Technical/Archive, is a folder inside the master folder.
            # Any other path keeps the old rule.
            inner_path = target.relative_to(holder)
            if (not inner_path.parts or inner_path.parts[0].casefold()
                    not in _NOT_SURVEY_TOP_HOLDERS):
                return None
            selected = [holder]
        if not selected:
            shown = "".join(ch for ch in target.relative_to(self.root)
                            .as_posix() if ch.isprintable())
            return (f"{WHICH_SURVEY} This folder holds many surveys, and "
                    f"the tool does not guess where {shown} belongs. "
                    f"{self._survey_list(layout)} Name the survey or the "
                    "country, or say all surveys, and the folder is made "
                    "inside the master folder of each. Nothing changed.")
        inner = _creatable_name(inner_path.as_posix())
        if inner is None:
            shown = "".join(ch for ch in inner_path.as_posix()
                            if ch.isprintable())
            allowed = ", ".join(_CREATABLE_FOLDERS)
            return (f"refusing: {shown!r} is not a folder the GLD structure "
                    f"names. This tool creates only: {allowed}.")
        pairs: list[tuple[Path, Path | None, str]] = []
        for survey in selected:
            folders = _survey_folders_in(survey)
            masters = [folder for folder in folders
                       if not _HARMONIZED_SUFFIX.search(folder.name)]
            homes = masters or folders
            label = (survey.relative_to(self.root).as_posix()
                     if survey != self.root else survey.name)
            if not homes:
                pairs.append((survey, None,
                              f"{label}: no master or harmonized folder "
                              "was found, so nothing was made there."))
            for home in homes:
                pairs.append((home, home / inner, ""))
        return pairs

    def _select_surveys(self, layout: list[Path], surveys: str):
        """The surveys that ``surveys`` names, or a question back.

        "all" or "all surveys" names every survey of the layout, except an
        old copy kept below a folder named Archive. Other words are names,
        separated by commas or semicolons. A name matches a survey when it
        is, in any capitals, the survey folder, a folder between the root
        and it (the country folder), one of its master or harmonized
        folders, or the country code before the first underscore of the
        survey folder. A name that matches nothing gets the question back.

        CHANGED (2026-10-07, archive rule, check round 1): the question
        back names each survey by its path from the root, such as
        GEO/GEO_2024_LFS, but only single folder names matched. A name
        copied from that list got the question again. Now that path
        matches too, in any capitals and with / or \\ between the folders.
        """
        if surveys.casefold() in ("all", "all surveys", "every survey"):
            return [survey for survey in layout
                    if not any(part.casefold() == "archive" for part in
                               survey.relative_to(self.root).parts[:-1])]
        selected: list[Path] = []
        unknown: list[str] = []
        for name in (part.strip() for part in re.split(r"[,;]", surveys)):
            if not name:
                continue
            wanted = name.replace("\\", "/").strip("/").casefold()
            hits = [survey for survey in layout
                    if wanted in self._survey_names(survey)]
            if not hits:
                unknown.append(name)
            selected += [survey for survey in hits if survey not in selected]
        if unknown or not selected:
            shown = "".join(ch for ch in ", ".join(unknown or [surveys])
                            if ch.isprintable())
            return (f"{WHICH_SURVEY} No survey of this folder matches "
                    f"{shown}. {self._survey_list(layout)} Nothing changed.")
        return selected

    def _survey_names(self, survey: Path) -> set[str]:
        """The names that select ``survey``, in lower case (_select_surveys)."""
        names = {survey.name, survey.name.split("_")[0]}
        if survey != self.root:
            names.update(survey.relative_to(self.root).parts)
            names.add(survey.relative_to(self.root).as_posix())
        names.update(folder.name for folder in _survey_folders_in(survey))
        return {name.casefold() for name in names}

    def _survey_list(self, layout: list[Path]) -> str:
        """One sentence that names the surveys of the layout, at most 20."""
        if not layout:
            return ("This folder holds no survey by the GLD layout "
                    "(country, then survey, then the master folder).")
        names = [survey.relative_to(self.root).as_posix()
                 if survey != self.root else survey.name
                 for survey in layout]
        shown = ", ".join(names[:20])
        if len(names) > 20:
            shown += f" and {len(names) - 20} more"
        return "".join(ch for ch in f"The surveys here are: {shown}."
                       if ch.isprintable())

    def _create_folders(self, pairs, confirm) -> str:
        """Create the folders of _folders_by_layout behind one typed yes.

        Each folder goes through the checks of _plan_folder. One panel
        lists every folder to make, and the answer has one line for each
        survey: made, already there, refused, or no master folder.
        """
        lines: list[str] = []
        to_make: list[tuple[Path, Path, list[Path]]] = []
        flags: list[str] = []
        for home, target, note in pairs:
            if target is None:
                lines.append(note)
                continue
            planned = self._plan_folder(target, master=home)
            if isinstance(planned, str):
                lines.append(planned)
            else:
                # CHANGED (2026-10-27, check audit): the flags of each
                # folder go into the one panel (_plan_folder).
                to_make.append(planned[:3])
                flags += [flag for flag in planned[3] if flag not in flags]
                lines.append("")
        if not to_make:
            return " ".join(lines) + " Nothing changed."
        shown = ["".join(ch for ch in rel.as_posix() if ch.isprintable())
                 for _, rel, _ in to_make]
        self._panel("create folders", [
            f"The chat proposes to CREATE {len(to_make)} folder(s), one in "
            "each master folder:",
            *(f"  {name}" for name in shown),
            "Parents are made too. Nothing is written into them and no file "
            "moves.",
            *["".join(ch for ch in flag if ch.isprintable())
              for flag in flags],
            *(["Are you sure you want to proceed?"] if flags else []),
        ])
        answer = confirm("  Type yes to create these folders: ").strip().lower()
        if not ui.is_yes(answer):
            self._record_decline(f"create {len(to_make)} folder(s): "
                                 + ", ".join(shown), shown[0])
            return "the person at the keyboard did not confirm; nothing changed."
        made = iter(to_make)
        for i, line in enumerate(lines):
            if line:
                continue
            target, rel, _missing = next(made)
            if target.exists():  # re-checked at act time
                lines[i] = (f"refusing: {rel.as_posix()} appeared in the "
                            "meantime; nothing changed there.")
                continue
            target.mkdir(parents=True)
            self._record_change("create folder", "", str(rel))
            lines[i] = f"created: {rel.as_posix()}."
        return (" ".join(lines) + f" Recorded in {CHANGES_FILENAME}. "
                "Nothing was moved into them.")

    @_says_unlogged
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
        # CHANGED (2026-10-27, check audit): a place by the archive rule was
        # refused. It is a flag in the panel now (_archive_flag).
        ask_back, archive_flag = self._archive_flag(
            target.relative_to(self.root).as_posix(), target.parent)
        if ask_back:
            return ask_back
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
        # never spent on a split that cannot happen. CHANGED (2026-10-27,
        # check audit): no metadata folder is a flag in the panel now.
        self._panel("split a PDF", [
            f"COPY {len(wanted)} page(s) out of {source.name} into a NEW file:",
            f"  {target.relative_to(self.root)}",
            f"  pages {_spell_pages(wanted)} of {total}",
            f"{source.name} is not changed and not deleted.",
            *([archive_flag, "Are you sure you want to proceed?"]
              if archive_flag else []),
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

    @_says_unlogged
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
        # CHANGED (2026-10-27, check audit): a place by the archive rule was
        # refused. It is a flag in the panel now (_archive_flag).
        ask_back, archive_flag = self._archive_flag(
            target.relative_to(self.root).as_posix(), target.parent)
        if ask_back:
            return ask_back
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
        lines += ["No source is changed or deleted."]
        if archive_flag:
            lines += [archive_flag, "Are you sure you want to proceed?"]
        # CHANGED (2026-10-27, check audit): no metadata folder is a flag in
        # the panel now (_panel), and the merge happens after the yes.
        self._panel("merge these PDFs", lines)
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

    # -- the variable profile and the labels ---------------------------------
    # The caps of variable_profile when no variable is named.
    PROFILE_MAX_VARIABLES = 60
    PROFILE_MAX_CODES = 40

    def variable_profile(self, path: str, variables=None) -> str:
        """The variable profile of one .dta, on demand, as the workbook holds it.

        Per variable: the storage type, the variable label, the display
        format, the value-label set, total_obs, nonmissing, missing,
        distinct_nonmissing, mean, min, max, rule_based_type,
        classification_reason and review_flag. For a categorical variable
        also the codes that occur, with their counts and value labels (the
        old categorical_values sheet). python_profiles computes them, the
        code that builds the harmonizer workbook, and the mean, min and max
        pass through the same 16-digit rendering, so the numbers are the
        workbook's numbers.

        It sends values: the mean, the smallest and the largest value,
        and the codes. ``variables`` narrows the answer. Without it the
        answer holds at most PROFILE_MAX_VARIABLES variables and
        PROFILE_MAX_CODES codes per variable, stays under MAX_TEXT_CHARS,
        and says what was cut. Nothing is written.
        """
        target = self._inside(path)
        if not target.is_file():
            return f"{path!r} is not a file in this survey."
        if target.suffix.lower() != ".dta":
            return (f"{path!r} is not a .dta. variable_profile reads Stata "
                    "datasets; describe_dataset and profile_dataset read the "
                    "other formats.")
        wanted: list[str] = []
        raw = (re.split(r"[\s,]+", variables) if isinstance(variables, str)
               else list(variables or []))
        for name in (str(n).strip() for n in raw):
            if name and name not in wanted:
                wanted.append(name)
        varprofile = str(Path(__file__).resolve().parent.parent
                         / "varprofile")
        if varprofile not in sys.path:
            sys.path.insert(0, varprofile)
        import python_profiles as pp  # noqa: PLC0415

        try:
            frame, meta = pp.read_dta(target)
            rows = pp._profile_frame(frame, meta, target, target.name)
        except Exception as exc:  # noqa: BLE001 - one unreadable file
            return f"could not read {path!r}: {type(exc).__name__}: {exc}"
        by_name = {str(row["variable"]): row for row in rows}
        unknown = [name for name in wanted if name not in by_name]
        if unknown:
            return (f"no variable {', '.join(map(repr, unknown))} in "
                    f"{path!r}. Variables: {list(by_name)[:40]}")
        chosen = [by_name[name] for name in wanted] if wanted else rows

        def number(value):
            text = pp.g16(value)
            return float(text) if text else None

        def entry_for(row: dict) -> dict:
            entry = {key: value for key, value in row.items()
                     if key != "source_dataset"}
            for key in ("total_obs", "nonmissing", "missing",
                        "distinct_nonmissing"):
                entry[key] = int(row[key])
            for key in ("mean", "min", "max"):
                entry[key] = number(row[key])
            if row["rule_based_type"] in pp.CATEGORICAL_TYPES:
                codes = pp.categorical_rows_for_variable(
                    frame[row["variable"]], meta, row["variable"],
                    target.name)
                codes.sort(key=lambda c: (-c["n_obs"], c["raw_value"]))
                cap = MAX_LIST_ENTRIES if wanted else self.PROFILE_MAX_CODES
                entry["value_kind"] = codes[0]["value_kind"] if codes else ""
                entry["categorical_values"] = [
                    {"raw_value": c["raw_value"],
                     "value_label": c["value_label"], "n_obs": int(c["n_obs"])}
                    for c in codes[:cap]]
                if len(codes) > cap:
                    entry["codes_not_shown"] = len(codes) - cap
            return entry

        rel = target.relative_to(self.root).as_posix()
        out: dict = {
            "variable_profile": rel, "rows": len(frame),
            "variables_in_file": len(rows),
            "sends": ("values: the mean, the smallest and the largest value "
                      "of each numeric variable, and the codes of each "
                      "categorical variable with their counts"),
            "variables": []}
        size = len(json.dumps(out, ensure_ascii=False))
        for row in chosen:
            if not wanted and len(out["variables"]) >= self.PROFILE_MAX_VARIABLES:
                break
            entry = entry_for(row)
            grown = len(json.dumps(entry, ensure_ascii=False, default=str)) + 2
            if out["variables"] and size + grown > MAX_TEXT_CHARS - 1000:
                break
            out["variables"].append(entry)
            size += grown
        rest = [str(row["variable"]) for row in chosen[len(out["variables"]):]]
        if rest:
            more = f" and {len(rest) - 40} more" if len(rest) > 40 else ""
            out["not_shown"] = (
                f"{len(rest)} variable(s) not shown, to keep the answer "
                f"short: {', '.join(rest[:40])}{more}. Name them in "
                "variables to see them.")
        if any("codes_not_shown" in e for e in out["variables"]):
            out["codes_cut"] = ("codes_not_shown counts the rarest codes "
                                "left out. Name the variable in variables "
                                f"to see up to {MAX_LIST_ENTRIES} codes.")
        return _capped(json.dumps(out, ensure_ascii=False, default=str))

    def _label_dofile_module(self):
        varprofile = str(Path(__file__).resolve().parent.parent
                         / "varprofile")
        if varprofile not in sys.path:
            sys.path.insert(0, varprofile)
        import label_dofile  # noqa: PLC0415

        return label_dofile

    def _label_dofile_path(self) -> Path:
        """Work/harmonization-prep/labels/variable_labels.do.

        In the survey's durable Work folder, found from the survey folder.
        It is never on prep's short drive alias on Windows, a drive that is
        gone after the run.
        """
        import stata_exec  # noqa: PLC0415 - the Work folder rule

        work = stata_exec._work_path(survey_folder_of(self.root))
        return self._label_dofile_module().dofile_path(work)

    def _prep_folder(self) -> Path:
        """The prep folder the label reports are read from.

        The folder the chat was given, which may be prep's drive alias, or
        else the survey's durable Work/harmonization-prep.
        """
        if self.prep_dir is not None:
            return self.prep_dir
        import prep_paths  # noqa: PLC0415

        return prep_paths.prep_folder(survey_folder_of(self.root))

    def _prep_log_old_place(self, answer: str) -> str:
        """``answer``, and where the older prep entries are, for an old-place
        survey.

        Before 2026-09-19 prep wrote its outputs into the readiness
        metadata folder and its entries into the data log. A survey whose
        prep outputs are only in that old place gets the plain old-place
        sentence and a pointer to the data log. Any other survey gets
        ``answer`` as it is.
        """
        import prep_paths  # noqa: PLC0415

        old_place = prep_paths.old_place_sentence(
            prep_paths.prep_folder(survey_folder_of(self.root)),
            self._prep_folder())
        if not old_place:
            return answer
        return (f"{answer.split('.')[0]}. {old_place} Before prep moved to "
                "its own folder, it recorded its entries in the data log, "
                "so read_run_log with data shows them.")

    def _prep_log(self):
        """The prep log, in the prep folder, or None. One per session."""
        try:
            if "prep" not in self._logs:
                self._logs["prep"] = runlog.RunLog(self._prep_folder(), "prep",
                                                   self._survey_id())
            return self._logs["prep"]
        except Exception:
            return None

    def _label_proposal_menu(self):
        """The numbered label proposals the do-file can take, and the held back.

        Built by label_dofile.offer from prep's reports in the prep folder:
        the model's proposals and the exact recoveries of the label check.
        A model proposal is offered only for a variable the label check
        found with no label, so a number always names a label for a
        variable the dataset holds. The order is fixed. A survey whose
        label reports are only in the old place gets the plain sentence
        that says so.
        """
        folder = self._prep_folder()
        menu, held = self._label_dofile_module().offer(
            sorted(folder.rglob("document_label_proposals.json")),
            sorted(folder.rglob("variable_completeness.json")))
        if not menu:
            import prep_paths  # noqa: PLC0415

            old_place = prep_paths.old_place_sentence(
                prep_paths.prep_folder(survey_folder_of(self.root)), folder)
            if old_place:
                return None, [], old_place
        return menu, held, None

    def apply_label_proposals(self, numbers="", confirm=input) -> str:
        """List the label proposals, or write a chosen subset into a do-file.

        With no numbers: the numbered listing, read-only. With numbers
        ("1,3", "1-4", or "all"): the chosen labels go into
        Work/harmonization-prep/labels/variable_labels.do behind one
        typed yes, one ``label variable`` line per label. The tool opens
        no dataset and saves none; a second write replaces the file. The
        consent and the decline go into the prep log.
        """
        menu, held, problem = self._label_proposal_menu()
        if problem:
            return problem
        held_note = ("\nHeld back: " + " ".join(held)) if held else ""
        if not menu:
            return ("no label proposals to write for this survey; run "
                    "harmonization-prep's label step first." + held_note)
        target = self._label_dofile_path()
        listing = "\n".join(f"  {i}. {item['text']}"
                            for i, item in enumerate(menu, 1))
        if not str(numbers).strip():
            return (f"{len(menu)} label proposal(s):\n{listing}\n"
                    "Call again with numbers (like 1-3,7) or all to write "
                    f"a chosen set into {target}." + held_note)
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
        if not chosen:
            return "no number was given; nothing was written."
        picked = [menu[n - 1] for n in sorted(chosen)]
        name = target.name
        ui.confirm_panel("write labels into a do-file", [
            f"The chat proposes to WRITE {len(picked)} chosen label(s) "
            f"into {target}:",
            *[f"  {item['text']}" for item in picked[:10]],
            *(["  ..."] if len(picked) > 10 else []),
            "One label variable line per label, under a comment that names "
            "its dataset. The tool opens no dataset and saves none; Stata "
            "applies the labels when a person runs the file.",
            *([f"{name} exists, and this write replaces it."]
              if target.exists() else []),
        ])
        answer = confirm("  Type yes to write the chosen labels: ")
        log = self._prep_log()
        if not ui.is_yes(str(answer).strip().lower()):
            if log is not None:
                log.record("consent", actor="person", outcome="declined",
                           answer="no",
                           question=(f"write {len(picked)} chosen label(s) "
                                     f"into {name}")[:120])
            return ("the person at the keyboard did not confirm; "
                    "nothing was written.")
        outcome = self._label_dofile_module().write(target, picked)
        if log is not None:
            log.record("consent", actor="person via chat", answer="yes",
                       question=(f"write {len(picked)} chosen label(s) "
                                 f"into {name}")[:120],
                       labels=outcome["labels"])
        answer = (f"{outcome['labels']} label(s) for {outcome['datasets']} "
                  f"dataset(s) written into {outcome['path']}.")
        if outcome["replaced"]:
            answer += " It replaced the earlier file."
        if outcome["held_back"]:
            answer += (f" {len(outcome['held_back'])} held back: "
                       + "; ".join(outcome["held_back"]) + ".")
        return (answer + " No dataset was opened or saved. To apply the "
                "labels, open each dataset in Stata with use and run its "
                "block of the file.")

    @_says_unlogged
    def promote_doc(self, confirm=input) -> str:
        """Copy the settled Doc into the harmonized _A_GLD folder.

        The same discovery, the same copy discipline, and the same log
        entries as the pipeline's closing offer, behind the same kind
        of typed yes. The master is read-only: every file is copied
        and sha256-verified, nothing in the master moves, nothing is
        deleted, and nothing is overwritten. CHANGED (2026-10-20, exact
        mirror): in Doc/Questionnaires and Doc/Technical of the
        adaptation, a file there only and a file that differs move to
        the Archive of their folder first. This verb is never listed in
        proposed_actions.json: it is not a doc-check action, it is the
        step after the doc check is settled, and it stays a chat verb
        with its own consent.

        CHANGED (2026-10-27, check audit): the copy ran only when the last
        doc check said PROCEED, and no metadata folder refused it. Both
        are flags in the panel now, and the copy happens after the yes.
        The copy is verified by sha256, and the mirror moves a file with
        other bytes to an archive first. The owner: "checks flag, never
        block".
        """
        doc_check = _load_doc_check()
        if doc_check is None:
            return "the document tools could not be loaded; nothing ran."
        doc_dir = self._doc_dir()
        if doc_dir is None:
            return "no Doc folder was found in this survey."
        # The doc log's newest run entry is the same authority the
        # harmonization-prep gate reads. A state other than PROCEED is a
        # flag in the panel.
        state = ""
        if self.metadata_dir is not None:
            try:
                history = runlog.History(self.metadata_dir, "doc")
                runs = [e for e in history.runs()
                        if e.get("check") == "Doc check"]
                state = str(runs[-1].get("state") or "") if runs else ""
            except Exception:
                state = ""
        if state == "PROCEED":
            state_flag = ""
        elif state:
            state_flag = (f"The doc check's last recorded run ended {state}, "
                          "not PROCEED. The copy takes the Doc as it is now.")
        else:
            state_flag = ("The doc check has no recorded run, so it never "
                          "said PROCEED. The copy takes the Doc as it is now.")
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
        # CHANGED (2026-10-20, exact mirror): a file in the adaptation only
        # and a file that differs also need the yes, and the panel names
        # each one before the yes.
        if not manifest.outstanding:
            head = (f"everything is already there: "
                    f"{len(manifest.already_there)} file(s) already in "
                    f"{target.name}/Doc and identical; nothing to copy. "
                    "Nothing in the master moved or changed.")
            return "\n".join([head] + notes)
        # CHANGED (2026-10-28, panel words): with a doc check that did not
        # end PROCEED, the panel and the question do not call the Doc
        # "settled", because the flag of the panel says that it is not.
        settled = not state_flag
        self._panel("promote doc", [
            doc_check.promotion_question(manifest, settled=settled),
            *[f"  copy: {shown}" for _, _, shown in manifest.to_copy],
            *[f"  {line}"
              for line in doc_check.promotion_move_lines(manifest)],
            *notes,
            *([state_flag, "Are you sure you want to proceed?"]
              if state_flag else []),
        ])
        try:
            answer = confirm("  Type yes to copy the settled Doc: "
                             if settled else "  Type yes to copy the Doc: ")
        except EOFError:
            answer = ""
        if not ui.is_yes(answer):
            self._record_decline(doc_check.PROMOTION_QUESTION, "Doc/x")
            return ("the person at the keyboard did not confirm; "
                    "nothing was copied.")
        log = self._run_log("Doc/x")
        summary = doc_check.run_promotion(manifest, log=log,
                                          actor="person via chat")
        for record in summary["archived"]:
            self._record_receipt("promote doc archive", record["from"],
                                 record["to"])
        for record in summary["records"]:
            self._record_receipt("promote doc", record["from"],
                                 record["to"])
        lines = [f"copied {len(summary['records'])} file(s) into "
                 f"{target.name}/Doc, each sha256-verified; "
                 f"{len(manifest.already_there)} already there. Nothing "
                 "in the master moved or changed. Recorded in "
                 f"{CHANGES_FILENAME}."]
        lines += [f"  moved {record['shown']} to {record['to']} "
                  f"({record['why']})" for record in summary["archived"]]
        lines += [f"  not copied: {shown}: {why}"
                  for shown, why in summary["held_now"]]
        if summary["held_now"]:
            lines.append("  " + doc_check.mirror_incomplete_sentence(
                summary["held_now"]))
        lines += notes
        return "\n".join(lines)

    def _doc_dir(self) -> Path | None:
        """The survey's Doc folder: the one the run used when known.

        The master's Doc is preferred over a stray Doc at the container
        top, matching run_readiness's own search order
        (readiness_rule.find_doc_dir).

        CHANGED (2026-10-06, archive rule, check round 3): the search
        stopped after *_M/Doc and Doc, so a chat with no doc_dir found no
        Doc in a master folder with another name, such as
        GEO_2024_LFS_V01_m. find_doc_dir also takes */Doc, and now this
        search does too.
        """
        if self.doc_dir is not None and self.doc_dir.is_dir():
            return self.doc_dir
        candidates = sorted(self.root.glob("*_M/Doc"))
        candidates.append(self.root / "Doc")
        candidates.extend(sorted(self.root.glob("*/Doc")))
        for candidate in candidates:
            if candidate.is_dir():
                return candidate
        return None

    @_says_unlogged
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

        CHANGED (2026-10-27, check audit): no metadata folder refused the
        action (_NO_LOG_HOME). The panel now says that the run log will not
        record it, and the action happens after the yes.
        """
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
        # CHANGED (2026-10-03, guard round 2): a step that names the
        # household list, or whose file is the list by its header line, is
        # refused before the panel. A rename step written into this file
        # moved the list to a name that the read tools then read. Owner,
        # 2026-10-03: "the household id should he stored somewhere but not
        # in the output".
        if _proposed_action_names_the_list(step, doc_dir):
            return household_guard.REFUSAL
        if _proposed_action_names_the_list(
                step, doc_dir, row_values_guard.holds_row_values):
            return row_values_guard.REASON
        doc_check = _load_doc_check()
        if doc_check is None:
            return "the document tools could not be loaded; nothing changed."
        sentence = str(step.get("sentence") or "")
        self._panel("apply a proposed action", [
            f"The chat proposes to DO proposed action {number}:",
            f"  {sentence}",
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
            # The action changed the survey (_says_unlogged).
            self._acted = True
            done = (outcome.get("converted") or outcome.get("archived")
                    or outcome.get("moved") or [step.get("file")])[0]
            parts = [f"done: {done}."]
            for name, new_name in (outcome.get("archived_as") or {}).items():
                # A name clash in the archive: the file took a numbered
                # name (added 2026-10-07, archive rule).
                parts.append(f"{name} was already in the archive, so it "
                             f"moved as {new_name}.")
            for name, why in outcome.get("archive_failed", []):
                # The conversion landed and only the tidy-up move did
                # not. run_full reports this partial outcome, and the
                # chat answer must report it too.
                home = (doc_check.step_archive_home(step)[0]
                        or doc_check.DEFAULT_ARCHIVE_HOME)
                parts.append(f"The original {name} could not move to "
                             f"{doc_check.archive_shown(home)}: {why}. "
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
        match data_log.md, doc_log.md and prep_log.md exactly, gate state
        words included. The data log and the doc log are in the readiness
        metadata folder. The prep log is in the prep folder,
        Work/harmonization-prep, so it is read with no metadata folder
        too. The jsonl is safe to read while a run appends to it:
        read_entries skips a partial line.
        """
        which = str(which or "").strip().lower()
        # CHANGED (2026-10-07, calculation tool): runlog.KINDS also holds the
        # calculation log, which this tool does not read. The three logs
        # below stay the ones it reads.
        if which not in RUN_LOGS:
            return "give one of: " + ", ".join(RUN_LOGS) + "."
        if which == "prep":
            folder = self._prep_folder()
        elif self.metadata_dir is None:
            return "no metadata folder was given, so there is no log to read."
        else:
            folder = self.metadata_dir
        entries = list(runlog.read_entries(folder / f"{which}_log.jsonl"))
        if not entries:
            answer = (f"the {which} log has no entries yet. Nothing has "
                      "been recorded for this survey.")
            if which == "prep":
                answer = self._prep_log_old_place(answer)
            return answer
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
        (count_doc_check) names the cost BEFORE any question:
        provider.misses is the one counting authority, so a file whose
        answer an earlier run paid for is never counted or paid again. A
        run with no fresh call runs free with no question. A run that
        needs fresh calls asks for one typed yes and passes the consented
        ceiling to the child, which enforces it in its own call budget.

        CHANGED (2026-10-27, check audit): no metadata folder refused the
        run (_NO_LOG_HOME). The doc check now runs, and its doc log goes to
        the docs folder. The answer says that the readiness verdict does
        not read that log. The owner: "checks flag, never block".
        """
        if self.docs_dir is None:
            return ("no docs folder was given, so there is nowhere to read "
                    "or write the doc-check reports. Open the chat through "
                    "the pipeline, which passes the docs folder.")
        if self.doc_dir is None:
            return ("no Doc folder was given, so the doc check cannot run "
                    "on the folder the pipeline used. Open the chat through "
                    "the pipeline, which passes it.")
        count, refusal = count_doc_check(self.doc_dir, self.docs_dir)
        if count is None:
            return refusal
        if count.fresh:
            ui.confirm_panel("run doc check", doc_check_cost_lines(count))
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
        command = doc_check_command(count, self.doc_dir, self.docs_dir,
                                    self.metadata_dir)
        returncode, stdout, stderr = run_doc_check_child(command)
        if returncode is None:
            return (f"doc-check ran past {DOC_CHECK_TIMEOUT_SECONDS} "
                    "seconds and was stopped. Every answer already paid "
                    "for is in the cache; run the tool again to "
                    "continue.\n"
                    + _summary_excerpt((stdout + stderr).strip()))
        output = (stdout + stderr).strip()
        if returncode == 2 and "REFUSED" in stderr:
            if count.ceiling == 0:
                return ("the survey changed since the count; ask me "
                        "again. A document at the top of Doc is no "
                        "longer covered by the answer cache, so a free "
                        "run was not possible.")
            return "doc-check refused the run (exit 2):\n" + _summary_excerpt(output)
        if returncode != 0:
            return (f"doc-check failed (exit {returncode}):\n"
                    + _summary_excerpt(output))
        answer = self._doc_check_answer(
            count.bound, count.fresh, count.cached, count.ceiling,
            count.config, count.contracts, count.provider_mod)
        if self.metadata_dir is None:
            # Added 2026-10-27 (check audit).
            answer = (f"{answer}\nNo metadata folder was given, so the doc "
                      "log of this run is in the docs folder, and the "
                      "readiness verdict does not read it.")
        return _capped(answer)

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
        """The one verdict: ready, needs_human or not_ready, with reasons.

        A thin call to readiness_rule.decide_readiness, the same rule the
        harmonization-prep gate and the closing of harmonization-readiness
        use, so the chat and prep can never disagree. The rule reads the
        two run logs and waivers.json. It counts a waiver only where a
        check applies it. A waiver on a data file moved the file to
        Data/Original/Archive, and the answer names it in "caveats"
        (changed 2026-10-15, data waiver).

        The answer is also written to readiness_assessment.json. It holds
        states, counts, names and the rule's reasons, never row text: a
        data-check row can hold a column's smallest or largest value.

        CHANGED (2026-10-27, check audit): "unresolved" holds only the
        items that stop harmonization-prep, and "flags" holds every other
        open item. The rule writes the record itself
        (readiness_rule.write_record), so the chat and the closing of
        harmonization-readiness write the same record. The
        owner: "checks flag, never block".

        CHANGED (2026-11-20, identical files): the chat gives
        copies_stop=False. A group of copies in Data is a flag in the
        answer, and "unresolved" does not name it. The person settles the
        group, and the answer still gives the steps. The owner said on
        2026-11-15, about identical files: "Then flag to the person".
        """
        if self.metadata_dir is None:
            return "no metadata folder was given."
        survey = survey_folder_of(self.root)
        result = readiness_rule.decide_readiness(
            self.metadata_dir, survey, doc_dir=self.doc_dir, record=True,
            copies_stop=False)
        return json.dumps(readiness_rule.record_of(result, survey), indent=2)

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
        """The first rows of a dataset, actual values: a sneak peek.

        This sends raw microdata values to the World Bank gateway. The
        owner keeps this tool, and he checked the data policy himself.
        The answer holds at most PREVIEW_ROWS rows and PREVIEW_COLS
        columns. For the shape of a dataset without a value, the model
        has describe_dataset and value_shapes.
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

    # -- the shape of the data, with no data value ------------------------
    def describe_dataset(self, path: str) -> str:
        """One dataset described from its file header, like Stata's describe.

        .dta and .sav: the header holds the row count, the variable names,
        the storage types, the display formats, the variable labels, the
        value-label sets and the value labels. Only the header is read
        (pyreadstat's metadataonly). .csv, .tsv, .tab, .txt, .xlsx and
        .xls: only the header row is read, so the answer is the column
        names. A first row that holds a number is treated as data and only
        its shape is shown. The answer never holds a data value.
        """
        target = self._inside(path)
        if not target.is_file():
            return f"{path!r} is not a file in this survey."
        ext = target.suffix.lower()
        if ext not in DATA_EXTENSIONS:
            return (f"{path!r} does not look like a dataset "
                    f"(known: {sorted(DATA_EXTENSIONS)}).")
        rel = target.relative_to(self.root).as_posix()
        try:
            if ext in (".dta", ".sav"):
                return _capped(_describe_stat_file(target, rel, ext))
            if ext in (".xlsx", ".xls"):
                return _capped(_describe_sheets(target, rel, ext))
            return _capped(_describe_text_file(target, rel, ext))
        except ImportError as exc:
            return (f"could not describe {path!r}: the {exc.name or 'reader'} "
                    "package is not installed.")
        except Exception as exc:  # noqa: BLE001 - a reader's message can quote data
            # Only the error type goes back. A reader's own message can
            # quote a cell of the file, and this tool sends no data value.
            return f"could not describe {path!r}: {type(exc).__name__}."

    def value_shapes(self, path: str, column=None, columns=None) -> str:
        """The shape of the values in up to 10 columns, with counts only.

        Every letter of any script becomes A, every digit becomes 9, a
        symbol that stands for a letter or a digit (a circled letter, a
        trade mark sign) is masked the same way, and every other character
        stays. A run of four or more is written like
        A{12}. A shape seen in fewer than SHAPES_MIN_ROWS rows is pooled
        into one line. No value, no minimum, no maximum, no mean and no
        median is ever returned.
        """
        target = self._inside(path)
        if not target.is_file():
            return f"{path!r} is not a file in this survey."
        ext = target.suffix.lower()
        if ext not in DATA_EXTENSIONS:
            return (f"{path!r} does not look like a dataset "
                    f"(known: {sorted(DATA_EXTENSIONS)}).")
        wanted: list[str] = []
        for part in (column, columns):
            if part is None or part == "":
                continue
            for name in ([part] if isinstance(part, str) else list(part)):
                name = str(name)
                if name and name not in wanted:
                    wanted.append(name)
        if not wanted:
            return "give a column, or a list of up to 10 columns."
        if len(wanted) > SHAPES_MAX_COLUMNS:
            return (f"value_shapes takes at most {SHAPES_MAX_COLUMNS} columns "
                    f"in one call, and {len(wanted)} were given. Ask again "
                    "with fewer.")
        rel = target.relative_to(self.root).as_posix()
        try:
            names, kinds, frame, extended = _shape_frame(target, ext, wanted)
        except _UnknownColumns as exc:
            asked = ", ".join(repr(c) for c in exc.missing)
            if any(cell is not None and _looks_like_data(cell)
                   for cell in exc.known):
                # A first row with a number in it may be a data row, so its
                # cells are not listed as column names.
                return (f"no column {asked} in {path!r}. Its first row holds "
                        "a number or a date, so it may be a data row, and "
                        "its cells are not shown; describe_dataset shows "
                        "their shapes.")
            shown = exc.known[:40]
            more = (f" and {len(exc.known) - 40} more"
                    if len(exc.known) > 40 else "")
            return f"no column {asked} in {path!r}. Columns: {shown}{more}"
        except ImportError as exc:
            return (f"could not read {path!r}: the {exc.name or 'reader'} "
                    "package is not installed.")
        except Exception as exc:  # noqa: BLE001 - a reader's message can quote data
            return f"could not read {path!r}: {type(exc).__name__}."
        rows = len(frame)
        lines = [
            f"value_shapes: {rel}, {rows:,} rows. No data value is shown: a "
            f"letter of any script is A, a digit is 9, a run of "
            f"{SHAPES_RUN} or more is written like A{{12}}, and a shape seen "
            f"in fewer than {SHAPES_MIN_ROWS} rows is pooled.",
        ]
        for name in names:
            lines.append("")
            lines.extend(_column_shapes(name, frame[name], kinds[name],
                                        extended.get(name, {})))
        return _capped("\n".join(lines))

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



# ---------------------------------------------------------------------------
# describe_dataset and value_shapes: the shape of the data, never a value
# ---------------------------------------------------------------------------

# readstat's numeric types, in Stata's own words.
_STATA_TYPES = {"int8": "byte", "int16": "int", "int32": "long",
                "float": "float", "double": "double"}

_ASCII_MASK = str.maketrans(
    {**{chr(c): "A" for c in range(ord("a"), ord("z") + 1)},
     **{chr(c): "A" for c in range(ord("A"), ord("Z") + 1)},
     **{chr(c): "9" for c in range(ord("0"), ord("9") + 1)}})
_RUN = re.compile(r"(.)\1{%d,}" % (SHAPES_RUN - 1), re.DOTALL)
_SHAPE_TOKEN = re.compile(r".\{\d+\}|.", re.DOTALL)
_LEADING_ZERO = re.compile(r"0[0-9]+")
# A cell that is a number, or a date written with digits. A first row with
# one of these is not trusted as a header.
_DATA_CELL = re.compile(
    r"[-+]?(?:\d+(?:[.,]\d*)?|[.,]\d+)(?:[eE][-+]?\d+)?"
    r"|\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}(?:[ T].*)?")
# Broken characters: the replacement character U+FFFD, and the marks that
# UTF-8 text leaves when it is read as Latin-1 or Windows-1252 (a lead
# byte shown as one of the characters U+00C2 to U+00EF, then a
# continuation byte), the cp1252 form of a UTF-8 quote or dash, and a
# byte-order mark read as Latin-1. Written as escapes, so the source holds
# no broken character itself.
_BROKEN = re.compile(
    "\\ufffd"
    "|[\\u00c2-\\u00ef][\\u0080-\\u00bf\\u0152\\u0153\\u0160\\u0161\\u0178"
    "\\u017d\\u017e\\u0192\\u02c6\\u02dc\\u2013\\u2014\\u2018-\\u201e"
    "\\u2020-\\u2022\\u2026\\u2030\\u2039\\u203a\\u20ac\\u2122]"
    "|\\u00e2\\u20ac"
    "|\\u00ef\\u00bb\\u00bf")


class _UnknownColumns(Exception):
    """The caller named a column the file does not have."""

    def __init__(self, missing: list[str], known: list[str]) -> None:
        super().__init__(", ".join(missing))
        self.missing = missing
        self.known = known


@functools.lru_cache(maxsize=4096)
def _symbol_mask(ch: str) -> str:
    """A symbol that stands for a letter or a digit is masked too.

    Unicode files a circled letter, a trade mark sign or a squared "kg"
    as a symbol, not as a letter, but each one shows a letter of the data.
    A character whose compatibility form (NFKC) holds a letter becomes A,
    and one whose form holds a digit becomes 9. A character that Unicode
    names a LETTER or a DIGIT is masked the same way. Every other
    character stays as it is.
    """
    folded = unicodedata.normalize("NFKC", ch)
    if any(c.isalpha() for c in folded):
        return "A"
    if any(unicodedata.category(c)[0] == "N" for c in folded):
        return "9"
    name = unicodedata.name(ch, "")
    if "DIGIT" in name:
        return "9"
    if "LETTER" in name:
        return "A"
    return ch


def value_shape(text: str) -> str:
    """The shape of one value: letters A, digits 9, the rest as they are.

    Letters of every script become A and digits of every script become 9,
    and so does a symbol that stands for a letter or a digit (see
    _symbol_mask). A combining mark belongs to the letter before it and is
    dropped. A run
    of SHAPES_RUN or more of one character is written like A{12}, and a
    shape longer than SHAPES_MAX_CHARS is cut on a whole run and ends in
    "+", so every long free text pools into a few shapes. The result can
    never hold a letter or a digit of the value.
    """
    text = str(text)
    if text.isascii():
        masked = text.translate(_ASCII_MASK)
    else:
        out = []
        for ch in text:
            group = unicodedata.category(ch)[0]
            if group == "L":
                out.append("A")
            elif group == "N":
                out.append("9")
            elif group == "M":
                continue
            else:
                out.append(_symbol_mask(ch))
        masked = "".join(out)
    shape = _RUN.sub(lambda m: f"{m.group(1)}{{{len(m.group(0))}}}", masked)
    if len(shape) > SHAPES_MAX_CHARS:
        kept = ""
        for token in _SHAPE_TOKEN.findall(shape):
            if len(kept) + len(token) > SHAPES_MAX_CHARS:
                break
            kept += token
        shape = kept + "+"
    return shape


def _one_line(text, limit: int = DESCRIBE_MAX_TEXT) -> str:
    """Metadata text on one line, cut at ``limit`` characters."""
    text = " ".join(str(text or "").split())
    if len(text) > limit:
        return text[:limit] + " [cut]"
    return text


def _code_text(code) -> str:
    if isinstance(code, float) and code.is_integer():
        return str(int(code))
    return str(code)


def _aligned(header: tuple, rows: list[tuple]) -> list[str]:
    """A plain text table; the last column is not padded."""
    table = [tuple(str(cell) for cell in row) for row in (header, *rows)]
    widths = [max(len(row[i]) for row in table)
              for i in range(len(header) - 1)]
    return ["  " + "  ".join([row[i].ljust(widths[i])
                              for i in range(len(header) - 1)]
                             + [row[-1]]).rstrip()
            for row in table]


def _stat_type(meta, name: str, ext: str) -> tuple[str, str]:
    """(storage type, display format) of one variable, from the header.

    Stata: byte, int, long, float, double, str# or strL. readstat counts a
    string's storage width with its closing byte, so str12 has width 13,
    and width 0 is a strL. SPSS: the format carries the type (A10 is text,
    F8.2 is a number), so the type says text or number.
    """
    kind = (getattr(meta, "readstat_variable_types", None) or {}).get(name, "")
    fmt = (getattr(meta, "original_variable_types", None) or {}).get(name) or "-"
    if ext == ".dta":
        if kind == "string":
            width = (getattr(meta, "variable_storage_width", None) or {}).get(name)
            if width == 0:
                return "strL", fmt
            if isinstance(width, int) and width > 1:
                return f"str{width - 1}", fmt
            return "str", fmt
        return _STATA_TYPES.get(kind, kind or "?"), fmt
    return ("text" if kind == "string" else "number"), fmt


def _stat_reader(ext: str):
    import pyreadstat  # noqa: PLC0415 - reads the header without the data

    return pyreadstat.read_dta if ext == ".dta" else pyreadstat.read_sav


def _describe_stat_file(target: Path, rel: str, ext: str) -> str:
    """describe_dataset for .dta and .sav, from the file header only."""
    _, meta = _stat_reader(ext)(str(target), metadataonly=True)
    names = list(meta.column_names or [])
    labels = list(meta.column_labels or [])
    rows = meta.number_rows
    kind = "Stata .dta" if ext == ".dta" else "SPSS .sav"
    lines = [f"describe_dataset: {rel} ({kind}). Only the file header was "
             "read; no data value is shown."]
    if isinstance(rows, int) and rows >= 0:
        lines.append(f"rows: {rows:,} (from the file header)")
    else:
        lines.append("rows: the file header does not hold the row count")
    lines.append(f"columns: {len(names):,}")
    if getattr(meta, "file_label", None):
        lines.append(f"dataset label: {_one_line(meta.file_label)}")
    to_set = getattr(meta, "variable_to_label", None) or {}
    table = []
    for index, name in enumerate(names[:DESCRIBE_MAX_VARIABLES]):
        storage, fmt = _stat_type(meta, name, ext)
        label = labels[index] if index < len(labels) else None
        table.append((name, storage, fmt, to_set.get(name) or "-",
                      _one_line(label) or "-"))
    lines.append("")
    lines.extend(_aligned(("name", "type", "format", "value labels",
                           "variable label"), table))
    if len(names) > DESCRIBE_MAX_VARIABLES:
        lines.append(f"[{len(names) - DESCRIBE_MAX_VARIABLES:,} more "
                     "variables not shown]")
    sets = getattr(meta, "value_labels", None) or {}
    lines.append("")
    if not sets:
        lines.append("value labels: none in this file")
        return "\n".join(lines)
    lines.append(f"value labels (code = text), {len(sets):,} set(s):")
    for set_name in sorted(sets)[:DESCRIBE_MAX_LABEL_SETS]:
        pairs = list(sets[set_name].items())
        shown = "; ".join(f"{_code_text(code)} = {_one_line(text)}"
                          for code, text in pairs[:DESCRIBE_MAX_CODES])
        more = (f"; [{len(pairs) - DESCRIBE_MAX_CODES:,} more codes not "
                "shown]" if len(pairs) > DESCRIBE_MAX_CODES else "")
        lines.append(f"  {set_name}: {shown}{more}")
    if len(sets) > DESCRIBE_MAX_LABEL_SETS:
        lines.append(f"[{len(sets) - DESCRIBE_MAX_LABEL_SETS:,} more "
                     "value-label sets not shown]")
    return "\n".join(lines)


def _looks_like_data(cell) -> bool:
    """True for a first-row cell that is a number or a date."""
    if isinstance(cell, bool):
        return False
    if isinstance(cell, (int, float)):
        return True
    if hasattr(cell, "year") and hasattr(cell, "month"):
        return True
    return bool(_DATA_CELL.fullmatch(str(cell).strip()))


def _trim_row(cells) -> list:
    cells = list(cells or ())
    while cells and (cells[-1] is None or str(cells[-1]).strip() == ""):
        cells.pop()
    return cells


def _header_lines(cells: list, where: str) -> list[str]:
    """The column names of one header row, or only their shapes.

    A first row with a number or a date in it may be a data row, so its
    cells are never shown; only their shapes are.
    """
    lines = [f"columns: {len(cells):,}"]
    if any(cell is not None and _looks_like_data(cell) for cell in cells):
        shapes = ", ".join(
            repr(value_shape(cell)) if cell is not None and str(cell).strip()
            else "(empty)" for cell in cells[:DESCRIBE_MAX_VARIABLES])
        lines.append(f"The first row of {where} holds a number or a date, "
                     "so it may be a data row and its cells are not shown. "
                     f"Their shapes: {shapes}")
        return lines
    lines.append("column names, from the header row, in order:")
    for index, cell in enumerate(cells[:DESCRIBE_MAX_VARIABLES], 1):
        name = _one_line(cell) if cell is not None else ""
        lines.append(f"  {index}. {name or '(empty)'}")
    if len(cells) > DESCRIBE_MAX_VARIABLES:
        lines.append(f"[{len(cells) - DESCRIBE_MAX_VARIABLES:,} more "
                     "columns not shown]")
    return lines


def _name_lineage():
    """name_lineage of data-check. It holds the delimiter rule and the
    decimal rule of a text data file, and it needs no pandas."""
    if str(_DATACHECK_DIR) not in sys.path:
        sys.path.insert(0, str(_DATACHECK_DIR))
    import name_lineage  # noqa: PLC0415

    return name_lineage


def _text_delimiter(target: Path, ext: str) -> str:
    """The delimiter of a text data file, by the rule of data-check
    (name_lineage.text_delimiter).

    CHANGED (2026-10-26, semicolon CSV): a .csv and a .txt were always read
    with a comma, so a semicolon file read as one column. A .txt with no
    clear delimiter keeps the comma."""
    if ext in (".tsv", ".tab"):
        return "\t"
    with target.open("r", encoding="utf-8-sig", errors="replace",
                     newline="") as handle:
        return _name_lineage().text_delimiter(handle, ext) or ","


def _text_header(target: Path, ext: str) -> list[str]:
    """The first record of a text data file, and nothing more."""
    delimiter = _text_delimiter(target, ext)
    with target.open("r", encoding="utf-8-sig", errors="replace",
                     newline="") as handle:
        return next(csv.reader(handle, delimiter=delimiter), [])


def _describe_text_file(target: Path, rel: str, ext: str) -> str:
    """describe_dataset for .csv, .tsv, .tab and .txt: the header row only."""
    lines = [f"describe_dataset: {rel} (a delimited text file). Only the "
             "header row was read; no data value is shown.",
             "rows: a text file has no header that holds the row count"]
    lines += _header_lines(_trim_row(_text_header(target, ext)), "the file")
    lines.append("A text file's header holds no storage type, variable "
                 "label or value label. value_shapes shows what a column "
                 "holds.")
    return "\n".join(lines)


def _describe_sheets(target: Path, rel: str, ext: str) -> str:
    """describe_dataset for .xlsx and .xls: each sheet's first row only."""
    sheets: list[tuple[str, list]] = []
    if ext == ".xlsx":
        import openpyxl  # noqa: PLC0415

        book = openpyxl.load_workbook(str(target), read_only=True,
                                      data_only=True)
        try:
            total = len(book.sheetnames)
            for sheet in book.worksheets[:DESCRIBE_MAX_SHEETS]:
                first = next(sheet.iter_rows(min_row=1, max_row=1,
                                             values_only=True), ())
                sheets.append((sheet.title, _trim_row(first)))
        finally:
            book.close()
    else:
        import pandas as pd  # noqa: PLC0415

        frames = pd.read_excel(target, sheet_name=None, header=None, nrows=1)
        total = len(frames)
        for name, frame in list(frames.items())[:DESCRIBE_MAX_SHEETS]:
            cells = list(frame.iloc[0]) if len(frame) else []
            cells = [None if isinstance(c, float) and math.isnan(c) else c
                     for c in cells]
            sheets.append((str(name), _trim_row(cells)))
    lines = [f"describe_dataset: {rel} (a workbook with {total:,} "
             "sheet(s)). Only the first row of each sheet was read; no data "
             "value is shown.",
             "rows: a workbook has no header that holds the row count"]
    for title, cells in sheets:
        lines.append("")
        lines.append(f"sheet {_one_line(title)!r}:")
        lines += ["  " + line for line in
                  _header_lines(cells, f"sheet {_one_line(title)!r}")]
    if total > DESCRIBE_MAX_SHEETS:
        lines.append(f"[{total - DESCRIBE_MAX_SHEETS:,} more sheets not shown]")
    lines.append("A workbook's header row holds no storage type, variable "
                 "label or value label. value_shapes reads the first sheet.")
    return "\n".join(lines)


def _shape_frame(target: Path, ext: str, wanted: list[str]):
    """(names, kinds, frame, extended missing) for value_shapes.

    ``kinds`` holds, per column, "number" or "text", the storage type, the
    display format and the value-label set. ``extended`` holds the counts
    of Stata's .a to .z codes, per numeric column that has any.
    """
    import pandas as pd  # noqa: PLC0415

    if ext in (".dta", ".sav"):
        reader = _stat_reader(ext)
        _, meta = reader(str(target), metadataonly=True)
        known = list(meta.column_names or [])
        missing = [name for name in wanted if name not in known]
        if missing:
            raise _UnknownColumns(missing, known)
        options = {"usecols": wanted, "disable_datetime_conversion": True,
                   "apply_value_formats": False}
        if ext == ".dta":
            # Stata's .a to .z come back as the letters a to z, so they can
            # be counted apart from the system missing value.
            options["user_missing"] = True
        frame, _ = reader(str(target), **options)
        to_set = getattr(meta, "variable_to_label", None) or {}
        types = getattr(meta, "readstat_variable_types", None) or {}
        kinds, extended = {}, {}
        for name in wanted:
            storage, fmt = _stat_type(meta, name, ext)
            numeric = types.get(name) != "string"
            kinds[name] = {"kind": "number" if numeric else "text",
                           "storage": storage if ext == ".dta" else fmt,
                           "format": fmt if ext == ".dta" else "",
                           "label_set": to_set.get(name)}
            if ext == ".sav":
                kinds[name]["missing_note"] = (
                    " (the system missing value and the SPSS user-missing "
                    "codes)")
            if numeric and ext == ".dta":
                codes = Counter(v for v in frame[name] if isinstance(v, str))
                if codes:
                    extended[name] = codes
        return wanted, kinds, frame, extended
    if ext in (".xlsx", ".xls"):
        head = pd.read_excel(target, nrows=0)
        known = [str(c) for c in head.columns]
        missing = [name for name in wanted if name not in known]
        if missing:
            raise _UnknownColumns(missing, known)
        # By position: a header cell that is a number would be read as a
        # position if it were passed by name.
        positions = [known.index(name) for name in wanted]
        frame = pd.read_excel(target, usecols=positions, dtype=object)
        frame.columns = [known[i] for i in sorted(positions)]
        kinds = {}
        for name in wanted:
            values = [v for v in frame[name] if not _is_missing(v)]
            numeric = bool(values) and all(
                isinstance(v, (int, float)) and not isinstance(v, bool)
                for v in values)
            kinds[name] = {"kind": "number" if numeric else "text",
                           "storage": ("number cells" if numeric
                                       else "text or mixed cells"),
                           "format": "", "label_set": None}
        return wanted, kinds, frame, {}
    header = _text_header(target, ext)
    missing = [name for name in wanted if name not in header]
    if missing:
        raise _UnknownColumns(missing, list(header))
    frame = pd.read_csv(target, sep=_text_delimiter(target, ext), usecols=wanted,
                        dtype=str, keep_default_na=False, na_filter=False,
                        encoding="utf-8-sig", encoding_errors="replace")
    kinds = {name: {"kind": "text", "storage": "text in a delimited file",
                    "format": "", "label_set": None} for name in wanted}
    return wanted, kinds, frame, {}


def _is_missing(value) -> bool:
    if value is None:
        return True
    if isinstance(value, float):
        return math.isnan(value)
    try:
        import pandas as pd  # noqa: PLC0415

        return value is pd.NA or value is pd.NaT
    except ImportError:
        return False


def _weighted_median(pairs: list[tuple[int, int]]):
    """The median of numbers given as (number, count) pairs."""
    total = sum(count for _, count in pairs)
    if not total:
        return None
    positions = sorted({(total - 1) // 2, total // 2})
    middle = []
    seen = 0
    for number, count in sorted(pairs):
        for position in positions:
            if seen <= position < seen + count:
                middle.append(number)
        seen += count
    value = statistics.mean(middle)
    return int(value) if float(value).is_integer() else value


def _plural(count: int, word: str) -> str:
    return f"{count:,} {word}" + ("" if count == 1 else "s")


def _shape_lines(shapes: Counter, valued: int) -> list[str]:
    """The common shapes with counts and shares; rare shapes pooled."""
    if not valued:
        return ["  shapes: there is no value to shape"]
    ranked = sorted(shapes.items(), key=lambda item: (-item[1], item[0]))
    common = [(shape, count) for shape, count in ranked
              if count >= SHAPES_MIN_ROWS]
    rare = [(shape, count) for shape, count in ranked
            if count < SHAPES_MIN_ROWS]
    lines = [f"  shapes of {_plural(valued, 'value')}, "
             f"{_plural(len(shapes), 'distinct shape')}:"]
    for shape, count in common[:SHAPES_TOP]:
        lines.append(f"    {shape!r}  {count:,}  "
                     f"({100.0 * count / valued:.1f}%)")
    beyond = common[SHAPES_TOP:]
    if beyond:
        lines.append(f"    more shapes: {_plural(sum(c for _, c in beyond), 'row')} "
                     f"in {_plural(len(beyond), 'shape')} after the top "
                     f"{SHAPES_TOP}")
    if rare:
        lines.append(f"    other shapes: {_plural(sum(c for _, c in rare), 'row')} "
                     f"in {_plural(len(rare), 'shape')}, each seen in fewer "
                     f"than {SHAPES_MIN_ROWS} rows")
    return lines


def _number_text(value: float) -> str:
    if math.isfinite(value) and value == math.floor(value):
        return str(int(value))
    return repr(float(value))


def _digit_width(value: float):
    if not math.isfinite(value):
        return None
    return len(str(int(abs(value))))


def _column_shapes(name: str, series, info: dict, extended: Counter) -> list[str]:
    """The value_shapes block for one column. Counts and shapes only."""
    details = [info["kind"]]
    if info.get("storage"):
        details.append(f"storage {info['storage']}")
    if info.get("format") and info["format"] != "-":
        details.append(f"format {info['format']}")
    if info.get("label_set"):
        details.append(f"value-label set {info['label_set']}")
    lines = [f"{name}: " + ", ".join(details)]
    # One pass over the column. The missing values are counted apart,
    # because two NaN values are never equal and would not pool.
    missing = 0
    counts: Counter = Counter()
    for value in series.tolist():
        if _is_missing(value):
            missing += 1
        else:
            counts[value] += 1
    shapes: Counter = Counter()
    if info["kind"] == "number":
        numbers: list[tuple[float, int]] = []
        for value, count in counts.items():
            if isinstance(value, str):
                continue  # an extended missing code, counted in ``extended``
            try:
                number = float(value)
            except (TypeError, ValueError):
                missing += count
                continue
            if math.isnan(number):
                missing += count
                continue
            numbers.append((number, count))
        valued = sum(count for _, count in numbers)
        whole = sum(count for number, count in numbers
                    if math.isfinite(number) and number == math.floor(number))
        negative = sum(count for number, count in numbers if number < 0)
        zero = sum(count for number, count in numbers if number == 0)
        widths: Counter = Counter()
        for number, count in numbers:
            widths[_digit_width(number)] += count
            shapes[value_shape(_number_text(number))] += count
        missing_line = f"  missing {missing:,}{info.get('missing_note', '')}"
        if extended:
            missing_line += ("; Stata extended missing "
                             + ", ".join(f".{code} {count:,}" for code, count
                                         in sorted(extended.items())))
        lines.append(missing_line)
        lines.append(f"  whole {whole:,}; fractional {valued - whole:,}; "
                     f"negative {negative:,}; zero {zero:,}; distinct "
                     f"values {len(numbers):,}")
        shown = sorted((width, count) for width, count in widths.items()
                       if width is not None and count >= SHAPES_MIN_ROWS)
        pooled = sum(count for width, count in widths.items()
                     if width is None or count < SHAPES_MIN_ROWS)
        parts = [f"{_plural(width, 'digit')} {count:,}"
                 for width, count in shown]
        if pooled:
            parts.append(f"other widths {_plural(pooled, 'row')}, each "
                         f"width seen in fewer than {SHAPES_MIN_ROWS} rows")
        lines.append("  digits before the decimal point: "
                     + ("; ".join(parts) if parts else "there is no value"))
        lines.extend(_shape_lines(shapes, valued))
        return lines
    blank = spaced = leading_zero = non_ascii = broken = 0
    lengths: list[tuple[int, int]] = []
    distinct = 0
    for value, count in counts.items():
        text = value if isinstance(value, str) else str(value)
        if not text.strip():
            blank += count
            continue
        distinct += 1
        if text != text.strip():
            spaced += count
        if _LEADING_ZERO.fullmatch(text):
            leading_zero += count
        if not text.isascii():
            non_ascii += count
        if _BROKEN.search(text):
            broken += count
        lengths.append((len(text), count))
        shapes[value_shape(text)] += count
    valued = sum(count for _, count in lengths)
    lines.append(f"  missing {missing:,}; blank {blank:,}; leading or "
                 f"trailing spaces {spaced:,}; digit-only with a leading "
                 f"zero {leading_zero:,}; non-ASCII {non_ascii:,}; broken "
                 f"characters {broken:,}; distinct values {distinct:,}")
    if lengths:
        lines.append(f"  text length of the non-blank values: shortest "
                     f"{min(n for n, _ in lengths)}, median "
                     f"{_weighted_median(lengths)}, longest "
                     f"{max(n for n, _ in lengths)}")
    lines.extend(_shape_lines(shapes, valued))
    return lines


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
            "name": "describe_dataset",
            "description": "Describe one dataset from its file header only, "
                           "like Stata's describe. It sends no data value. "
                           "For .dta and .sav: the row count, the column "
                           "count, and each variable's name, storage type, "
                           "display format, variable label and value-label "
                           "set, then the value labels (code = text). For "
                           ".csv, .tsv and .xlsx only the header row is "
                           "read, so it gives the column names. Use it "
                           "first to learn what a dataset holds.",
            "input_schema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        },
        {
            "name": "value_shapes",
            "description": "The shape of the values in one column, or in a "
                           "list of up to 10 columns, with counts only. It "
                           "sends no data value, and no minimum, maximum, "
                           "mean or median: every letter of any script "
                           "becomes A, every digit becomes 9, other "
                           "characters stay, and a long run is written "
                           "like A{12}. It gives the 10 most common shapes "
                           "with counts and shares, pools every shape seen "
                           "in fewer than 5 rows, and counts missing, "
                           "blank, spaces at the ends, leading zeros, "
                           "non-ASCII and broken characters, text lengths, "
                           "whole and fractional numbers, negatives, zeros, "
                           "digit widths and Stata's .a to .z codes. Use it "
                           "for the format of an ID or a date, codes "
                           "against free text, broken encodings, and what a "
                           "column holds.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "column": {"type": "string",
                               "description": "one column name"},
                    "columns": {"type": "array", "items": {"type": "string"},
                                "maxItems": 10,
                                "description": "up to 10 column names"},
                },
                "required": ["path"],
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
                           "a range such as 3-9. A plain-text file comes "
                           "back as it is, so a .csv, .tsv or .txt dataset "
                           "sends its rows and values, and an .asc dataset "
                           "sends its rows too. For a dataset, use "
                           "describe_dataset and value_shapes for its "
                           "shape, and preview_rows for its first rows.",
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
                           "the keyboard to confirm before writing. If the "
                           "file changes later, the waiver still counts, and "
                           "a flag says that the file changed. A "
                           "waiver on a data file applies to a file in "
                           "Data/Original or Data/Stata, and it moves the "
                           "file to the Archive of its own folder, which no "
                           "check reads. A waiver on a document applies to a "
                           "file in Doc, Doc/Questionnaires or "
                           "Doc/Technical. Use only when the user explicitly "
                           "asks to waive.",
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
                           "recorded. A file inside a misplaced archive "
                           "folder in Data/Original or Data/Stata gets a "
                           "flag in the panel and the question 'Are you "
                           "sure?', because an Archive folder sits directly "
                           "inside the folder of the files it holds. Use "
                           "only when the user explicitly asked for the "
                           "rename.",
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
            "description": "Move one file into a folder inside the "
                           "survey, for example Doc/Questionnaires. The person "
                           "at the keyboard must type yes first, nothing is "
                           "ever overwritten, and the change is recorded. A "
                           "folder that does not exist is made after the "
                           "yes, and the panel flags it. A destination "
                           "inside a misplaced archive folder in "
                           "Data/Original or Data/Stata, or a new "
                           "Data/Archive or Doc/Archive, gets a flag and the "
                           "question 'Are you sure?', because an "
                           "Archive folder sits directly inside the folder "
                           "of the files it holds. Data/Original/Archive and "
                           "Data/Stata/Archive take any file retired from "
                           "that folder, of any type, and "
                           "Doc/Technical/Archive and "
                           "Doc/Questionnaires/Archive take a document "
                           "retired from that folder. An old Data/Archive or "
                           "Doc/Archive that exists still takes files. A "
                           "name already taken in an archive folder gets a "
                           "number: oldcopy.pdf moves as oldcopy1.pdf, then "
                           "oldcopy2.pdf. A name that ends in a digit takes "
                           "an underscore: report_2023.pdf moves as "
                           "report_2023_1.pdf. Use "
                           "only when the user explicitly asked for the "
                           "move.",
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
            "name": "copy_file",
            "description": "Copy one file, data files included, into a "
                           "folder inside the survey. The source "
                           "does not change. new_name is optional; without "
                           "it the copy keeps the source name. The person at "
                           "the keyboard must type yes first, nothing is ever "
                           "overwritten, and the copy is recorded. When the "
                           "name exists at the destination, the copy takes a "
                           "free name, <stem>-copy<suffix>, and the panel "
                           "says so. The panel flags a copy into Doc (the doc "
                           "check can see an exact copy as a duplicate, and "
                           "classifies an unfiled copy again) and a copy into "
                           "Data (a second copy of a dataset can make "
                           "data-check say REVIEW). It refuses the provenance "
                           "ReadMe. A destination inside a misplaced "
                           "archive folder in Data/Original or Data/Stata, "
                           "and a folder that does not exist, get a flag; "
                           "the copy makes the folder after the yes. "
                           "A copy into Data/Original/Archive, "
                           "Data/Stata/Archive or an old Data/Archive gets "
                           "no flag. The copy is a "
                           "second copy on purpose, so say so. Use only when "
                           "the user explicitly asked for the copy.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "destination": {"type": "string",
                                    "description": "an existing survey folder"},
                    "new_name": {"type": "string",
                                 "description": "the name of the copy, not a "
                                                "path; optional"},
                },
                "required": ["path", "destination"],
            },
        },
        {
            "name": "write_readme",
            "description": "Write a note file, a readme.txt, that documents "
                           "decisions, files and steps. mode create writes a "
                           "new file and never replaces one; mode add puts a "
                           "dated entry at the end; mode edit replaces the "
                           "text, the panel shows the changed lines, and the "
                           "old version is kept at the end of the history "
                           "file next to it (readme.history.txt). The "
                           "default place is Work/readme.txt in the survey's "
                           "_A_GLD folder, where no check reads it. folder "
                           "names another existing folder of the survey, on "
                           "request; a folder in Data or Doc gets a flag, "
                           "because a check reads it. A name that does not "
                           "end in .txt, and an existing file larger than "
                           "1 MB, get a flag too. The person at the "
                           "keyboard must type yes first, and the write is "
                           "recorded. Write notes about decisions, files and "
                           "steps, never values from the data. It never "
                           "writes the provenance ReadMe. Use it when the "
                           "person asks for a note, or offer it after a "
                           "decision worth keeping.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "text": {"type": "string",
                             "description": "the note: the whole new text "
                                            "for create and edit, the entry "
                                            "for add"},
                    "mode": {"type": "string",
                             "enum": ["create", "add", "edit"],
                             "description": "create, add (the default) or "
                                            "edit"},
                    "folder": {"type": "string",
                               "description": "an existing survey folder; "
                                              "optional, Work in the _A_GLD "
                                              "folder by default"},
                    "name": {"type": "string",
                             "description": "a file name, normally one that "
                                            "ends in .txt; optional, "
                                            "readme.txt by default"},
                },
                "required": ["text"],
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
                           "image), so it sends the first bytes of such a "
                           "file, and a .csv or .txt dataset kept outside "
                           "Data sends its first rows. Every other binary "
                           "file gives metadata "
                           "only: its type, its size and its checksum, with "
                           "a note that says why. A file under a Data "
                           "folder at any depth, a file with a survey data "
                           "extension (" +
                           ", ".join(sorted(INSPECT_DATA_EXTENSIONS)) +
                           ") and a link that points at either of those "
                           "give metadata only too, whatever mode you ask "
                           "for and whatever the name says. So a .dta "
                           "renamed .txt gives you the facts and no "
                           "values. The values in those files never leave "
                           "this computer through this tool.",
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
                           "original is kept and moved into the Archive of "
                           "its Doc subfolder, Doc/Technical/Archive or "
                           "Doc/Questionnaires/Archive (Doc/Technical/Archive "
                           "for a document at the top of Doc), "
                           "nothing is deleted, nothing is overwritten, and "
                           "the person at the keyboard must type yes first. "
                           "An original whose name the archive already "
                           "holds moves as report1.rtf, then report2.rtf. "
                           "Both changes are recorded. A file outside Doc "
                           "keeps its original in an Archive folder beside "
                           "it, so a file directly in Data/Original or "
                           "Data/Stata keeps it in Data/Original/Archive or "
                           "Data/Stata/Archive. A file in a subfolder of "
                           "Data/Original or Data/Stata, and a file directly "
                           "in Data, get a flag and the question 'Are you "
                           "sure?': the original then goes to an Archive "
                           "beside the file, which the convention does not "
                           "use.",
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
            "description": "Create one folder inside the survey, for "
                           "example GEO_2024_LFS_V01_M/Doc/Questionnaires. "
                           "Use it when a check reports a required folder is "
                           "missing. The person at the keyboard must type "
                           "yes first, nothing is written into it, and the "
                           "change is recorded. It also creates the archives "
                           "Data/Original/Archive and Data/Stata/Archive in "
                           "the master folder, and Doc/Technical/Archive and "
                           "Doc/Questionnaires/Archive. A folder that the GLD "
                           "structure does not name, a new Data/Archive or "
                           "Doc/Archive, a folder inside a misplaced archive "
                           "folder, and a master or harmonized folder inside "
                           "a Data or Doc folder get a flag in the panel and "
                           "the question 'Are you sure?'; the doc check "
                           "reports an extra Doc subfolder. In a chat rooted at "
                           "a survey folder, a path such as "
                           "Doc/Technical/Archive goes into the master "
                           "folder. In a chat rooted at a folder of many "
                           "surveys, a path that names no survey gets a "
                           "question back: ask the person which survey or "
                           "country, then call again with surveys.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string",
                             "description": "the folder to create, relative to "
                                            "the survey"},
                    "surveys": {"type": "string",
                                "description": "only in a folder of many "
                                               "surveys: all, or the survey, "
                                               "master or country names the "
                                               "person gave, separated by "
                                               "commas. path is then the "
                                               "folder inside each master "
                                               "folder, such as "
                                               "Doc/Technical/Archive."},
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
                           "folder. Doc/Questionnaires and Doc/Technical "
                           "of _A_GLD become the same as the master: a "
                           "file there only, and a file with other "
                           "bytes, move to the Archive of their folder "
                           "in _A_GLD first. Each file is "
                           "sha256-verified, nothing in the master moves "
                           "or changes, nothing is overwritten, nothing "
                           "is deleted, and the person at the keyboard "
                           "must type yes first. When the doc check's "
                           "last recorded run did not end PROCEED, the "
                           "panel flags it and asks 'Are you sure?'. "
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
            "description": "Read one of the survey's run logs as plain "
                           "sentences, newest first, in the same words "
                           "data_log.md, doc_log.md and prep_log.md carry. "
                           "The data log and the doc log hold the "
                           "readiness records: every run, waiver, decline, "
                           "rename and conversion, with its reason. Use "
                           "them for questions like 'what happened on the "
                           "last run' and 'why is this file marked WA'. "
                           "The prep log, in Work/harmonization-prep, "
                           "holds the prep agent's records: the changes to "
                           "the assembly plan, the keep rules, the "
                           "assembly.do writes, the Stata runs, the label "
                           "do-file writes and each yes or no to them. Use "
                           "it for questions like 'what keep rule did we "
                           "type' and 'did the last Stata run save'. "
                           "Read-only and free.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "which": {"type": "string",
                              "enum": ["data", "doc", "prep"],
                              "description": "which log to read: data, "
                                             "doc or prep"},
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
            "name": "variable_profile",
            "description": "The variable profile of one Stata .dta, the "
                           "numbers the harmonizer workbook holds, "
                           "computed on demand by the same code: per "
                           "variable the storage type, variable label, "
                           "display format, value-label set, total_obs, "
                           "nonmissing, missing, distinct_nonmissing, mean, "
                           "min, max, rule_based_type, classification_reason "
                           "and review_flag, and for a categorical variable "
                           "the codes that occur with their counts and "
                           "value labels. It sends values: the mean, the "
                           "smallest and the largest value, and the codes. "
                           "Name variables to narrow it; without them the "
                           "answer holds at most "
                           f"{SurveyTools.PROFILE_MAX_VARIABLES} variables and "
                           f"{SurveyTools.PROFILE_MAX_CODES} codes per "
                           "variable, and says what was cut. Read-only.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "variables": {"type": "array",
                                  "items": {"type": "string"},
                                  "description": "the variable names to "
                                                 "profile; leave out for "
                                                 "every variable"},
                },
                "required": ["path"],
            },
        },
        {
            "name": "apply_label_proposals",
            "description": "List the variable label proposals for this "
                           "survey, or write a chosen subset into a Stata "
                           "do-file, Work/harmonization-prep/labels/"
                           "variable_labels.do. Call with no numbers to see "
                           "the numbered list; call with numbers like 1-3,7 "
                           "or all to write those labels behind one typed "
                           "yes, one label variable line per label. It "
                           "opens no dataset and saves none, and a second "
                           "write replaces the file.",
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
            "description": "Give the one readiness verdict for this survey "
                           "(ready, needs_human or not_ready), from the same "
                           "rule that harmonization-prep uses: the last "
                           "recorded data-check and doc-check runs. A waiver "
                           "on a document counts on a file in Doc, "
                           "Doc/Questionnaires or Doc/Technical that the doc "
                           "check applied. A data waiver moved its file to "
                           "the Archive of its own folder, and the answer "
                           "names it in caveats. Writes "
                           "readiness_assessment.json.",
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
                           f"capped at {PREVIEW_ROWS} rows and "
                           f"{PREVIEW_COLS} columns. It sends those raw "
                           "microdata values to the World Bank gateway. "
                           "Use it "
                           "when the person wants a sneak peek at real "
                           "rows. For the shape of a dataset without a "
                           "value, use describe_dataset and value_shapes.",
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
                           "file was searched. Each match comes with the "
                           "text around it, so a match in a .csv, .tsv or "
                           ".txt dataset sends part of its rows. For a "
                           "dataset, use describe_dataset and value_shapes "
                           "for its shape, and preview_rows for its first "
                           "rows.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "phrase": {"type": "string"},
                },
                "required": ["path", "phrase"],
            },
        },
        # The pipeline's own code and documents, read-only.
        *pipeline_source.tool_schemas(),
    ]
