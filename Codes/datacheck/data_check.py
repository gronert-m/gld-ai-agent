#!/usr/bin/env python3
"""Data check: does every dataset exist as a .dta, and do the copies agree?

Harmonization only ever reads .dta files. Two things can go wrong before it
starts, and nothing else in this repo checks either one.

1. The statistics office sent SPSS, CSV or Excel and nobody converted it, so
   harmonization has nothing to read.
2. The same dataset exists in two formats and the two copies do not actually
   agree. A .dta sitting next to a .sav is somebody's assertion that the
   conversion was faithful. A bad conversion is silent: it does not crash, it
   produces a harmonized dataset with wrong numbers in it.

WHAT THIS CHECK DOES, IN THE ORDER IT DOES IT

1. Is there at least one .dta in Data/Stata? If not, harmonization does not
   start, and the report says so. A .sav sitting in Data/Stata is still an
   unconverted source, because a folder name is not a format. Both folders
   empty means nothing was delivered and the run stops there.
2. Decide which of three situations applies: data only in Data/Stata, only in
   Data/Original, or in both.
3. Only in Data/Stata: done, it is already in Stata format.
4. Only in Data/Original: every file needs converting to a .dta of the same
   name. Where one dataset arrives in several formats (income.csv and
   income.sav both becoming income.dta), the versions are compared.
5. Data in both: one combined list of every file in both folders, names matched
   case-insensitively, each name sorted into a bucket. Only a .dta, nothing to
   do. A .dta plus other formats, compare them. A non-.dta with no .dta twin,
   it needs converting.

A DISAGREEMENT IS RECORDED AND THE RUN CONTINUES. Deciding which of two
disagreeing files is the correct one is a separate process and not this check's
job, so no file is nominated as the reference in the output and no verdict is
graded. The review table has one row per dataset NAME and says which formats
are present and which of them agree with each other.

AN ARCHIVE IS COUNTED AND NEVER READ. A data file retired from the current
delivery goes into the Archive of its own folder: Data/Original/Archive or
Data/Stata/Archive (the owner, 2026-10-02: "In creating an archive, it should
be possible to create for Data/Original/Archive and Data/Stata/Archive"). An
old Data/Archive that a survey already has stays an archive, but no tool
creates a new one (the owner, 2026-10-04: "It should not create the Archive
in Data or Doc top folders"). The report gives the file count of each
archive on one line, and nothing in an archive is inventoried, profiled or
compared. See archived_data and folder_archives. An archive directly inside
Data/Original or Data/Stata is not a skipped folder. A folder named archive
deeper inside Data/Original or Data/Stata is misplaced. It stays skipped and
counted like any subfolder, and its line tells the person to move the files
to the Archive of that folder. See skipped_pointer. A data file that a
person waived in the readiness chat was moved by the waiver into the Archive
of its own folder, Data/Original/Archive or Data/Stata/Archive, and the
report names it with the reason from waivers.json. See waived_data_files
(added 2026-10-15). CHANGED (2026-10-28, stale texts): this paragraph named
Data/Original/Archive only. A waiver on a file in Data/Stata moves it into
Data/Stata/Archive since 2026-10-27.

ONE DATASET STORED IN TWO WAYS IS A FINDING. Two .dta files in Data/Stata
under different names can hold one dataset, for example raw codes in one and
text labels in the other. The strict comparison rejects such a pair, and
harmonization-prep would merge or append the two. possible_variant_groups
reports them as possible alternate representations, and the status stays
completed_with_findings until a person moves the alternates to
Data/Stata/Archive.
No file is chosen, moved or changed.

THIS VERSION IS REPORT ONLY. It converts nothing. It never writes into Data/,
never creates or touches a .dta, and never modifies anything inside the raw _M
folder. The only thing it writes is the report files in Work/ai_run/metadata/.
Where the design says "convert", this version records "conversion needed" and
reports it, and a later version will wire the conversion in. If you are reading
this because you expected Data/Stata to have gained a file, it did not, and
that is on purpose.

All reading and comparing lives in dataset_profile.py. That module knows about
pyreadstat, pandas and openpyxl and reduces any file to a small profile object
so two datasets are never held in memory at once. This module is the plumbing
around it: gate, inventory, routing, output. It never imports pyreadstat.

Usage:
    python3 app/scripts/data_check.py <survey_dir> [--metadata-dir DIR]
    python3 app/scripts/data_check.py <survey_dir> --copy-counts

--copy-counts prints the two counts of copy_counts as one JSON line and
writes nothing (added 2026-10-28, for the courtesy check of prep).

Exit codes:
    0  the check ran and wrote its report, whatever it found
    1  nothing was delivered at all (both Data folders empty), which is a
       deliberate answer and not a failure of this script
    2  the check itself failed and wrote nothing. Never read this as a finding
       about the data.

Disagreements, unreadable files and outstanding conversions are all findings to
report, and none of them stops the run.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# The intake pipeline runs each step as `python3 <abs path to script> <survey>`
# from the repo root, so the scripts folder is not automatically importable.
# Put it on the path before the sibling imports below.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dataset_profile import (  # noqa: E402
    DatasetProfile,
    ComparisonResult,
    READABLE_EXTENSIONS,
    profile_file,
    file_digest,
    compare_profiles,
    compare_possible_variants,
    stata_header,
    variant_difference_lines,
    variant_names_correspond,
)

# Reuse rather than redefine. If somebody adds a junk filename in
# ensure_stata_inputs.py, this check picks it up for free. Two copies of a
# filter list drift apart, and the drift is invisible until a run disagrees with
# itself. CHANGED (2026-10-27, check audit): is_helper is gone, see below.
from ensure_stata_inputs import (  # noqa: E402
    JUNK_NAMES,
    RICHNESS_ORDER,
    SUPPORTED_EXTENSIONS,
    infer_folders,
    stem_key,
)

# The guard of household-heads.csv lives in Codes/readiness. The folder is on
# the path for this one import only, so the later imports of ui and runlog
# find their modules as before.
sys.path.append(str(Path(__file__).resolve().parents[1] / "readiness"))
try:
    import household_guard  # noqa: E402
finally:
    sys.path.pop()


# A master folder is CCC_YYYY_Survey_V##_M and a harmonized one adds
# _V##_A_GLD. main() uses this to notice a caller who handed over the master
# or harmonized folder itself instead of the survey folder that holds it.
# The pattern is a deliberate copy of _MASTER_OR_HARMONIZED in
# readiness/survey_tools.py, kept local because this script stays standalone;
# change the two together.
_MASTER_OR_HARMONIZED = re.compile(
    r"[A-Za-z]{3}_\d{4}_[A-Za-z0-9-]+_V\d+_M(?:_V\d+_A_GLD)?")

# Extensions the Stata conversion step in ensure_stata_inputs.py can hand to
# Stata. A file with one of these can be converted later even if our own readers
# cannot open it, which is the difference between a conversion somebody can
# automate and one that has to be done by hand.
CONVERTIBLE_EXTENSIONS = set(SUPPORTED_EXTENSIONS)

# KNOWN_DATA_EXTENSIONS USED TO LIVE HERE and it is gone because it was dead.
# It named .dat and .por on top of the convertible set, but list_top_level()
# already keeps every extension that is not in NON_DATA_EXTENSIONS, so those two
# were never treated differently and the gate condition that mentioned the set
# was always true. Do not add it back to document formats: NON_DATA_EXTENSIONS
# below is the only list that changes behaviour.

# Everything else in Data/Original is treated as a dataset candidate of unknown
# format, because that is how real ones arrive: GEO folders contain .nesstar
# exports, and a whitelist would silently drop the one file nobody can read,
# which is exactly the file a reviewer needs to hear about. This short list is
# the exception: documentation and images that land in Data/ by accident and are
# obviously not datasets.
# The converter writes "<file>.dta.names.json" next to each .dta it makes
# (name_lineage.sidecar_path): the column names it saw in the source. It is
# conversion evidence, not a dataset. Before 2026-10-02 data-check listed it
# as a dataset with no .dta, so every survey that the converter touched read
# REVIEW and harmonization-prep refused it.
CONVERTER_SIDECAR_SUFFIX = ".names.json"

NON_DATA_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".rtf", ".md", ".html", ".htm",
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff",
    ".zip", ".rar", ".7z", ".gz", ".tar",
    ".do", ".ado", ".log", ".smcl", ".py", ".r", ".sps",
}

# A format the Stata step cannot import, for which a tool nevertheless exists.
# Without this the report tells a reader to do by hand something the tooling
# can do for them, which is how a capability stays unused.
UNCONVERTIBLE_HINTS = {
    ".nesstar": (". The harmonization-readiness conversion step converts it "
                 "with Python (the nesstar-converter package) behind the "
                 "same typed yes as every other source; the readiness chat's "
                 "convert_nesstar_to_dta does the same by hand"),
}

# RICHNESS_ORDER, imported above, ranks the file formats by how much information
# each one can hold, richest first. Richest means most detail: a .sav stores the
# variable and value labels alongside the data, while a .csv holds only the raw
# numbers, so .sav outranks .csv. Here we use that ranking for one job: when a
# dataset has no .dta, we pick the richest format present as an internal baseline
# to compare the others against. The baseline is
# never presented as the correct file. ensure_stata_inputs.py uses the same list
# to decide which of a dataset's formats is the one it converts, and the two
# answers have to agree: a report that says a conversion should start from the
# .sav, beside a conversion step that started from the .csv, is one run
# disagreeing with itself.

# The method column, and the only place its words are defined. A value here is a
# claim about WHAT THIS RUN ACTUALLY DID, so `not_read` has to mean exactly one
# thing: no file was opened for this name. The old code broke that promise: five
# 16 MB files that the cross-name search (see rescue_links) HAD opened still came
# out labelled `not_read` in dataset_profiles.json, so the report contradicted
# its own evidence.
METHOD_LEGEND = {
    "digest": "the files are identical byte for byte",
    "profile": (
        "the summary criteria compare_profiles checks (row and column counts, "
        "and per-column figures such as the mean and the count of missing values) "
        "were measured and matched"
    ),
    "read_failed": "the file was opened and could not be read",
    "read_not_compared": (
        "the file was opened, by the search for a partner under another name, "
        "and had nothing to be compared against"
    ),
    "not_read": "no file was opened for this name",
}

# STRUCTURAL_REASONS, is_structural() AND escalate() USED TO LIVE HERE. They
# sorted a disagreement into blocking or warning, which is a judgment about
# which file is right, and that is a separate process. A disagreement is now
# recorded and the run continues. The only thing that stops a run is an empty
# Data/Original and an empty Data/Stata, meaning nothing was delivered at all.


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass
class FileRef:
    """One file in Data/Original or Data/Stata, plus the facts routing needs.

    `folder` records which folder the file sits in, and that is a statement
    about FORMAT and nothing else. Data/Stata means "files in Stata format",
    whoever produced them, and Data/Original means "files in the format they
    arrived in". THIS FIELD MUST NOT BE READ AS PROVENANCE. An earlier version
    inferred who produced a file from where it sat, and there is no basis for
    that: a .dta in Data/Stata may have been sent by the statistics office or
    converted by hand last Tuesday, and the folder cannot tell you which.
    """

    path: Path
    folder: str  # "Original" or "Stata", meaning the FORMAT family, not the source
    ext: str
    key: str  # hardened stem key, see stem_key()
    size: int
    # CHANGED (2026-10-27, check audit): the field likely_helper is gone. It
    # came from a list of words in the file name (crosswalk, lookup,
    # codelist, code_list, helper). The owner's rule of 2026-10-08 is
    # against word rules, and the converter plans such a file like any
    # other source now.
    readable: bool  # our readers can open this extension
    convertible: bool  # Stata can import this extension

    @property
    def name(self) -> str:
        return self.path.name


@dataclass
class FormatOutcome:
    """One file compared against this dataset's internal baseline.

    The baseline is not recorded here on purpose. It is scaffolding for running
    the comparison and it never reaches the report, because naming it would be
    naming the file we think is correct.
    """

    file: FileRef
    verdict: str  # "agrees" | "disagrees" | "not_checked"
    reason: str   # why it did not agree, "" when it agrees
    method: str   # see METHOD_LEGEND
    sheet: str
    # weak_reasons holds differences we actually measured but chose NOT to fail
    # the comparison on. For example, one format shows a missing value where the
    # other format cannot store missing values at all, so the gap is real but
    # expected. We keep them so a row that otherwise agreed can still mention them.
    weak_reasons: list[str] = field(default_factory=list)
    # scope says which file the reason is about. "pair" means this format, while
    # "baseline" means the file every format on the row was compared against was
    # the one that could not be read, so the reason belongs to the whole row
    # rather than to this one format.
    scope: str = "pair"
    # Added 2026-10-27 (check audit): True for a not_checked format beside a
    # .dta of the name that reads. The format stays in the counts, and it
    # is a flag that does not change the state.
    flag_only: bool = False


@dataclass
class Row:
    """ONE LINE PER DATASET NAME. Not one line per comparison pair.

    A pair-per-line table has to put some file in the left-hand column, and a
    reader takes the left-hand column to be the correct one. These five columns
    describe a name and say nothing about which of its files is right.
    """

    filename: str      # the dataset name, best available spelling of the stem
    extensions: str    # formats present, e.g. ".dta, .csv"
    equivalence: str   # which formats agree with each other, e.g. ".dta, .sav"
    reasons: str       # why a format did not agree
    method: str        # how agreement was established: digest, profile, not_read


@dataclass
class StemRecord:
    """Everything known about one dataset. Its files are grouped by a single key
    made from the filename with the extension dropped and punctuation and case
    stripped, so "survey data.sav" and "survey_data.dta" count as the same
    dataset.
    """

    key: str
    files: list[FileRef]
    bucket: str = ""
    # Internal only. Every non-.dta format is compared against this file, so
    # something has to hold still while the others are measured against it. It
    # is deliberately absent from every output.
    baseline: FileRef | None = None
    outcomes: list[FormatOutcome] = field(default_factory=list)
    conversion_needed: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    # One line per file of this name that is byte-identical to a file filed
    # under a DIFFERENT name. See duplicate_groups. It goes in the reasons
    # column rather than in notes, because the CSV has no notes section and a
    # duplicate has to reach a reader who only opens the CSV.
    duplicate_notes: list[str] = field(default_factory=list)
    # One line per file of this name that may be an alternate representation
    # of a .dta under another name. See possible_variant_groups. It goes in
    # the reasons column for the same reason as duplicate_notes.
    variant_notes: list[str] = field(default_factory=list)
    # The read error of the one file of this name, when the check opened it
    # and could not read it. Empty otherwise. See process_stem. Added
    # (2026-10-26, semicolon CSV): such a file had no word about it.
    unread: str = ""
    # Added 2026-10-27 (check audit): the flags of this name. A flag is a
    # finding that does not change the state: a source that no reader opens
    # (not converted), and a format that no reader opens beside a readable
    # .dta. Names and short reasons only, never a data value, because the
    # data log and the readiness record carry them.
    flags: list[str] = field(default_factory=list)
    # True when the name has a disagreement and a person decided each one:
    # for each source that disagrees with the .dta, an entry of
    # manual_conversions.json whose "dta_is_right_over" names that source,
    # bound to its sha256 (see decisions_for). Only then does the
    # disagreement no longer keep the state from OK. A provenance entry is
    # no decision, and an entry that a tool wrote is never one.
    settled: bool = False

    @property
    def dta_files(self) -> list[FileRef]:
        return [f for f in self.files if f.ext == ".dta"]

    @property
    def other_files(self) -> list[FileRef]:
        return [f for f in self.files if f.ext != ".dta"]

    @property
    def has_stata_dta(self) -> bool:
        """Is there a .dta in Data/Stata for this name right now?

        This is what the conversion log reports, and it is a statement about the
        current state of the folder rather than about anything we did.
        """
        return any(f.ext == ".dta" and f.folder == "Stata" for f in self.files)

    @property
    def display_name(self) -> str:
        """A readable name for the report, since the stem key is squashed.

        The stem key strips punctuation and case so `survey data.sav` and
        `survey_data.dta` group together, which makes it unreadable. Prefer the
        .dta's stem, because that is the name harmonization will look for, and
        otherwise the baseline's.
        """
        for f in self.files:
            if f.ext == ".dta" and f.folder == "Stata":
                return f.path.stem
        for f in self.files:
            if f.ext == ".dta":
                return f.path.stem
        if self.baseline is not None:
            return self.baseline.path.stem
        return self.key


# ---------------------------------------------------------------------------
# Gate and inventory
# ---------------------------------------------------------------------------


def list_top_level(folder: Path) -> list[Path]:
    """Files directly inside `folder`, never recursive.

    This is not a style preference. GEO_2023_LFS/.../Data/Stata/archive/ holds
    five files from 2022, including LFS_ECSTAT_ENG_2022.dta. A recursive walk
    pulls last year's data into this year's inventory, profiles it, and may
    compare something against it, so the 2023 run ends up reporting on 2022
    data. That is the single easiest way to make this check produce a
    confidently wrong answer, so rglob is not offered as an option.

    This function leaves out a file named household-heads.csv, and a link
    to it (2026-10-03). The harmonization run writes the file with the hhid
    and the pid of each person that the head rule changed or flagged, and
    no tool that the model can call reads it. The profiles, the comparisons
    and the reports of this check reach the model through rerun_check and
    read_report, so this check never opens the file. CHANGED (2026-10-03,
    guard round 2): it also leaves out a file whose first line is the
    header of the list, whatever its name (a copy as data.csv). The guard
    reads the first line only.
    """
    if not folder.exists():
        return []
    return sorted(
        p
        for p in folder.iterdir()
        if p.is_file()
        and p.name not in JUNK_NAMES
        and not p.name.startswith("._")  # macOS resource forks
        and p.suffix.lower() not in NON_DATA_EXTENSIONS
        and not p.name.lower().endswith(CONVERTER_SIDECAR_SUFFIX)
        and not household_guard.refused(p, p.absolute())
    )


def skipped_subdirectories(folder: Path) -> list[dict[str, Any]]:
    """The subfolders list_top_level walked past, with a file count each.

    An archive folder directly inside ``folder`` (Data/Original/Archive or
    Data/Stata/Archive, in any capitals) is not walked past: it is a valid
    archive, so it is left out here and folder_archives counts it.

    Not recursing is right, for the archive/ reason above. Saying nothing about
    what was walked past is not. A `Data/Original/2024_delivery/` folder holding
    the real datasets is invisible to the inventory, and the report reads clean
    while every dataset in the survey is unaccounted for. One line per skipped
    folder is the cheapest possible defence against that.

    The count is every file underneath, of any type, because the point is to
    tell a reader there is something in there worth looking at, and filtering
    the count would understate a folder full of formats we do not recognise.

    A folder named archive at any depth below a skipped folder is a misplaced
    archive too. When the skipped folder has another name and holds one, the
    entry gains "archives_inside": the paths of the outermost such folders,
    relative to the Original or Stata folder, such as 2022/archive. The key
    is absent when there is none, so the entry of an ordinary folder is the
    same as before.
    """
    if not folder.exists():
        return []
    skipped: list[dict[str, Any]] = []
    for sub in sorted(p for p in folder.iterdir()
                      if p.is_dir() and not looks_like_archive(p.name)):
        n_files = 0
        inside: list[str] = []
        for p in sub.rglob("*"):
            if p.is_file():
                n_files += 1
            elif p.is_dir() and looks_like_archive(p.name):
                parts = p.relative_to(sub).parts
                if not any(looks_like_archive(part) for part in parts[:-1]):
                    inside.append("/".join((sub.name, *parts)))
        entry: dict[str, Any] = {"folder": str(sub), "name": sub.name,
                                 "file_count": n_files}
        if inside and not looks_like_archive(sub.name):
            entry["archives_inside"] = sorted(inside)
        skipped.append(entry)
    return skipped


# The name of every data archive folder. An old Data/Archive keeps data files
# retired from the survey's current delivery, such as an earlier delivery or
# last year's .dta. No tool creates a new one since 2026-10-06 (the owner,
# 2026-10-04: "It should not create the Archive in Data or Doc top
# folders"), but a survey that has one keeps it. Nothing in this pipeline
# files into it, and this check never reads it. It only counts the files.
DATA_ARCHIVE_DIRNAME = "Archive"

# The two folders of Data that may hold an archive directly inside them, such
# as the GEO_2023_LFS Data/Stata/archive described in list_top_level. The
# owner, 2026-10-02: "In creating an archive, it should be possible to create
# for Data/Original/Archive and Data/Stata/Archive".
FOLDER_ARCHIVE_PARENTS = ("Original", "Stata")

# Added to the line of a skipped subfolder of Data/Original or Data/Stata that
# holds a folder named archive in any capitals below it, such as
# Data/Stata/2022/archive. The data archives are Data/Original/Archive and
# Data/Stata/Archive, and an old Data/Archive. A folder named archive deeper
# below Data/Original or Data/Stata is misplaced, so the line tells the person
# to move its files. It is not a finding: the folder stays skipped and
# counted, and the status does not change.
# CHANGED (2026-10-06, archive rule): the rule named Data first, and the
# pointer said "Move these files to Data/Archive". The owner, 2026-10-04:
# "It should be permitted to do that for Doc/Technical, Doc/Questionnaire,
# Data/Original, Data/Stata. It should not create the Archive in Data or Doc
# top folders". The pointer now names the Archive of the skipped folder's
# own parent (skipped_pointer).
ARCHIVE_RULE = ("An Archive folder sits directly inside the folder of the "
                "files it holds: Data/Original/Archive or Data/Stata/Archive.")
ARCHIVE_POINTER = (f"{ARCHIVE_RULE} Move these files to the Archive of their "
                   "own folder.")
# The sentence the Markdown table adds to its introduction when a row carries
# one of the archive instructions. The introduction says "move them up a
# level", and a misplaced archive moves to the Archive of its folder instead.
ARCHIVE_TABLE_NOTE = ("Move the files of a folder named archive to "
                      "Data/Original/Archive or Data/Stata/Archive instead, "
                      "whichever folder holds it.")


def looks_like_archive(name: str) -> bool:
    """True when a folder name is archive, whatever its capitals."""
    return name.casefold() == DATA_ARCHIVE_DIRNAME.casefold()


def find_data_archive(data_dir: Path) -> Path | None:
    """The archive folder directly under the master Data folder, or None.

    The name is matched without regard to case, because Windows NTFS and
    default macOS APFS treat Archive and archive as one name, and a folder
    made by hand is often lowercase. If two such folders exist on a
    case-sensitive disk, the exact name Archive wins; otherwise the first in
    sorted order is used.

    This is a deliberate copy of archive_dir in docreview/doc_check.py,
    kept local because this script stays standalone. It differs in one
    point: it returns None when no folder exists, because this check never
    creates the folder. _existing_archive_folder in
    readiness/survey_tools.py makes the same lookup for create_folder.
    Change the three together.
    """
    wanted = DATA_ARCHIVE_DIRNAME.casefold()
    try:
        matches = sorted(child for child in data_dir.iterdir()
                         if child.name.casefold() == wanted and child.is_dir())
    except OSError:
        return None
    for child in matches:
        if child.name == DATA_ARCHIVE_DIRNAME:
            return child
    return matches[0] if matches else None


def archived_data(raw_folder: Path) -> dict[str, Any] | None:
    """The old Data/Archive folder of the master folder and its file count.

    The result is {"folder": the name on disk relative to the master folder,
    "files": every file underneath, of any type}, or None when the folder is
    absent. Nothing in the folder is opened. The count is the only fact the
    report gives, and it is not a finding: an archive is where retired data
    belongs, so it never changes the status or the counts.
    """
    archive = find_data_archive(raw_folder / "Data")
    if archive is None:
        return None
    files = sum(1 for p in archive.rglob("*") if p.is_file())
    return {"folder": archive.relative_to(raw_folder).as_posix(), "files": files}


def folder_archives(raw_folder: Path) -> list[dict[str, Any]]:
    """The archives directly inside Data/Original and Data/Stata, counted.

    One entry per folder named archive in any capitals, in the shape of
    archived_data: {"folder": the name on disk relative to the master
    folder, "files": every file underneath, of any type}. Nothing in them
    is opened, and they never change the status or the counts. [] when
    there is none.
    """
    found: list[dict[str, Any]] = []
    for parent in FOLDER_ARCHIVE_PARENTS:
        folder = raw_folder / "Data" / parent
        try:
            children = sorted(child for child in folder.iterdir()
                              if child.is_dir() and looks_like_archive(child.name))
        except OSError:
            continue
        for archive in children:
            files = sum(1 for p in archive.rglob("*") if p.is_file())
            found.append({"folder": archive.relative_to(raw_folder).as_posix(),
                          "files": files})
    return found


def archived_data_line(archived: dict[str, Any] | None) -> str:
    """The one report line about one archive, or "" when there is no folder.

    The archive is Data/Archive (archived_data), or Data/Original/Archive or
    Data/Stata/Archive (folder_archives). A folder with other capitals gets
    a note that asks for a rename. The note is part of the same line and is
    not a finding.
    """
    if not archived:
        return ""
    folder = str(archived.get("folder", "")).replace("\\", "/")
    parent, _, name = folder.rpartition("/")
    # The path below the master folder: Data, Data/Original or Data/Stata.
    parent = parent if parent.split("/", 1)[0].casefold() == "data" else "Data"
    line = (f"{parent}/{DATA_ARCHIVE_DIRNAME} holds {archived.get('files', 0)} "
            "archived file(s). This check does not read them.")
    if name and name != DATA_ARCHIVE_DIRNAME:
        line += (f" {parent}/{name} should be named {parent}/{DATA_ARCHIVE_DIRNAME}. "
                 "Rename the folder when convenient.")
    return line


def waived_data_files(metadata_dir: Path, raw_folder: Path) -> list[str]:
    """One line per data file that a waiver moved into the archive.

    Added 2026-10-15 (data waiver). The owner, 2026-10-15: "the waived data
    file is only in Original... and the waived data file goes to Archive".
    The readiness chat moves a waived file from Data/Original into
    Data/Original/Archive, and a waived file from Data/Stata into
    Data/Stata/Archive, and records the waiver in waivers.json in the
    metadata folder. CHANGED (2026-10-28, stale texts): this docstring named
    Data/Original only. The archive keeps the file out of this check (see
    archived_data), so the lines only say why it is there, for example
    "LFS_2019.sav: waived by you on 2026-10-15 and moved to
    Data/Original/Archive: unreadable copy of the Stata file." The line
    comes from readiness_rule.waiver_caveat, the words of the readiness
    verdict. A store that cannot be read gives no line.
    """
    try:
        if str(READINESS_DIR) not in sys.path:
            sys.path.insert(0, str(READINESS_DIR))
        import readiness_rule  # noqa: PLC0415

        return readiness_rule.data_waiver_caveats(metadata_dir, raw_folder)
    except Exception:
        return []


def build_file_ref(path: Path, folder: str) -> FileRef:
    ext = path.suffix.lower()
    return FileRef(
        path=path,
        folder=folder,
        ext=ext,
        key=stem_key(path.name),
        size=path.stat().st_size,
        readable=ext in READABLE_EXTENSIONS,
        convertible=ext in CONVERTIBLE_EXTENSIONS,
    )


def inventory(original_dir: Path, stata_dir: Path) -> dict[str, StemRecord]:
    """Group both folders' top-level files into one record per dataset."""
    records: dict[str, StemRecord] = {}
    for folder_name, folder in (("Original", original_dir), ("Stata", stata_dir)):
        for path in list_top_level(folder):
            ref = build_file_ref(path, folder_name)
            records.setdefault(ref.key, StemRecord(key=ref.key, files=[])).files.append(ref)
    return records


@dataclass
class Gate:
    """The three ways a folder can arrive, and what each one means."""

    proceed: bool
    harmonization_can_begin: bool
    situation: str  # "stata_only" | "original_only" | "both" | "nothing_delivered"
    message: str
    # IS THERE A .dta IN Data/Stata? This, and not "is Data/Stata non-empty", is
    # what harmonization_can_begin keys on, because a .dta is what harmonization
    # opens. See gate().
    stata_dta_present: bool = False


def gate(original_dir: Path, stata_dir: Path) -> Gate:
    """Decide whether to run, and which of the three situations this folder is in.

    There is one precondition and it is the spec's first line: harmonization
    does not begin until Data/Stata holds at least one .dta. A file in
    Data/Stata is not enough, see stata_dta below. The three cases:

      Data/Stata has files                proceed, and route by where the data
                                          sits (stata_only or both).
                                          harmonization_can_begin only when at
                                          least one of those files is a .dta
      Data/Stata empty, Original has      proceed with the check and report
      files                               every name as conversion needed.
                                          Harmonization cannot begin yet. This
                                          is outstanding work rather than an
                                          error, and fixture S2 is exactly it
      both empty                          stop. Nothing has been delivered

    The last case is worded as a delivery that has not happened, because that is
    what it is. Calling an empty folder a data-quality failure sends a reviewer
    looking for a problem in files that do not exist.

    list_top_level() has already dropped junk and NON_DATA_EXTENSIONS, so
    anything it returns counts. Unknown formats are deliberately included: a
    .nesstar that vanished from the inventory would leave a genuinely missing
    dataset unreported, and silence is the failure mode this check exists to
    prevent.
    """
    stata_files = list_top_level(stata_dir)
    original_files = list_top_level(original_dir)
    # HARMONIZATION OPENS A .dta, SO A .dta IS THE PRECONDITION, not a non-empty
    # Data/Stata. One .sav and no .dta in Data/Stata used to report
    # harmonization_can_begin=true and print "All data is in Data/Stata. It is
    # already in Stata format and nothing needs converting", while the table
    # below it listed the conversion as outstanding. A .sav sitting in
    # Data/Stata is still an unconverted source, whichever folder it sits in.
    stata_dta = [p for p in stata_files if p.suffix.lower() == ".dta"]

    if stata_files:
        situation = "both" if original_files else "stata_only"
        message = (
            f"{len(stata_files)} file(s) in Data/Stata "
            f"({len(stata_dta)} of them .dta), "
            f"{len(original_files)} in Data/Original"
        )
        if not stata_dta:
            message += (
                ". No .dta in Data/Stata, so harmonization cannot begin until "
                "these are converted."
            )
        return Gate(
            proceed=True,
            harmonization_can_begin=bool(stata_dta),
            situation=situation,
            message=message,
            stata_dta_present=bool(stata_dta),
        )

    if original_files:
        return Gate(
            proceed=True,
            harmonization_can_begin=False,
            situation="original_only",
            message=(
                f"Data/Stata is empty and Data/Original holds {len(original_files)} file(s). "
                "Every dataset still needs converting, and harmonization cannot begin "
                "until Data/Stata has a .dta."
            ),
        )

    return Gate(
        proceed=False,
        harmonization_can_begin=False,
        situation="nothing_delivered",
        message=(
            f"No files have been delivered. Both {original_dir} and {stata_dir} are empty, "
            "so there is nothing to check yet."
        ),
    )


# ---------------------------------------------------------------------------
# Routing
# ---------------------------------------------------------------------------


def richest(files: list[FileRef]) -> FileRef:
    """Pick the source carrying the most information (.sav > .xlsx > delimited).

    Richest means most metadata, not most correct. It is used to pick a baseline
    when there is no .dta, and to say which source a conversion should start
    from, because converting the CSV when a .sav was available throws variable
    and value labels away for nothing.
    """

    def rank(f: FileRef) -> tuple[int, str]:
        order = RICHNESS_ORDER.index(f.ext) if f.ext in RICHNESS_ORDER else len(RICHNESS_ORDER)
        return (order, f.path.name)

    return sorted(files, key=rank)[0]


def route(record: StemRecord) -> None:
    """Assign a bucket and pick the internal baseline for one stem.

    A1  exactly one .dta and nothing else            nothing to do
    A2  two or more .dta and no other format         compare them
        (usually the same file in Data/Original and Data/Stata, which is the
        case this bucket was written for, but the rule is by count and not by
        folder, so two .dta sharing a stem key inside one folder land here too)
    B   a .dta plus one or more other formats        compare each against the .dta
    C   a single non-.dta, no .dta                   conversion needed
    D   several non-.dta, no .dta                    compare, then convert the richest

    THE BASELINE IS INTERNAL SCAFFOLDING. Comparing N files needs something to
    compare them against, so the .dta is used when there is one, and the richest
    source otherwise. That choice carries no claim that the baseline is correct,
    and it never appears in the report. When a comparison fails, the report says
    which formats disagreed and leaves the adjudication to a human.
    """
    dtas = record.dta_files
    others = record.other_files

    if dtas:
        in_stata = [f for f in dtas if f.folder == "Stata"]
        record.baseline = in_stata[0] if in_stata else dtas[0]
        if others:
            record.bucket = "B"
        elif len(dtas) == 1:
            record.bucket = "A1"
        else:
            record.bucket = "A2"
        return

    record.baseline = richest(others) if others else None
    record.bucket = "C" if len(others) == 1 else "D"


# ---------------------------------------------------------------------------
# Comparison
# ---------------------------------------------------------------------------


class ProfileCache:
    """Profile each file at most once per run.

    The rescue pass (see rescue_links) profiles candidate .dta files to look for
    a content match, and the ordinary comparison pass may then profile the same
    file again. Reading PHL_LFS_2024.dta twice costs about a gigabyte of churn
    for no new information.
    """

    def __init__(self) -> None:
        self._profiles: dict[Path, list[DatasetProfile]] = {}
        self._digests: dict[Path, str] = {}

        self._errors: dict[Path, str] = {}

    def profiles(self, path: Path) -> list[DatasetProfile]:
        if path not in self._profiles:
            try:
                self._profiles[path] = list(profile_file(path))
            except Exception as exc:
                # profile_file already turns a bad file into an unreadable
                # profile. This catches the case it cannot: a reader that raises
                # something it does not expect. An exploding reader is a finding
                # about one file, never a reason for the whole run to die.
                self._profiles[path] = []
                self._errors[path] = f"{type(exc).__name__}: {exc}"
        return self._profiles[path]

    def error(self, path: Path) -> str:
        return self._errors.get(path, "")

    def cached(self, path: Path) -> list[DatasetProfile] | None:
        """The profiles already built for a path, or None. Opens nothing."""
        return self._profiles.get(path)

    def all_profiles(self) -> dict[Path, list[DatasetProfile]]:
        """Every file that was opened this run, for dataset_profiles.json.

        A comparison is not the only thing that opens a file: rescue_links opens
        candidates and pool .dta files while looking for a partner under another
        name. Nothing is opened in order to fill this in, and that is a different
        statement from "only files a comparison needed are here".
        """
        return dict(self._profiles)

    def opened(self) -> set[Path]:
        """Paths this run opened, whether or not the read succeeded.

        This is the ground truth behind the method column, and it was sitting
        here unused while the report claimed files it had opened were not read.
        """
        return set(self._profiles)

    def digest(self, path: Path) -> str:
        if path not in self._digests:
            try:
                self._digests[path] = file_digest(path)
            except Exception:
                self._digests[path] = ""
        return self._digests[path]


def readable_profiles(cache: ProfileCache, ref: FileRef) -> list[DatasetProfile]:
    """Return only the profiles that were read successfully.

    A profile is the small summary that dataset_profile.py builds for one table
    of data: its row count, column count, and per-column numbers. A plain .dta
    gives one profile, while a spreadsheet gives one per sheet, because each
    sheet is its own table. We drop the ones that failed to read, so the caller
    only handles data it can actually compare.
    """
    return [p for p in cache.profiles(ref.path) if getattr(p, "read_ok", False)]


def first_error(cache: ProfileCache, ref: FileRef) -> str:
    """The first error a file's profiles recorded, else the exception the
    reader raised. "no readable content" is the last resort, said only when
    nothing recorded why."""
    for p in cache.profiles(ref.path):
        if not getattr(p, "read_ok", False) and getattr(p, "error", ""):
            return str(p.error)
    return cache.error(ref.path) or "no readable content"


def describe_failure(result: ComparisonResult) -> str:
    """Why these two did not agree, hard evidence first. This is the reasons
    column. "Hard" reasons are the differences that made the comparison fail,
    and "weak" reasons are differences we measured but chose not to fail on (see
    weak_reasons on FormatOutcome). Both are printed here, but only the hard ones
    set the verdict.

    Notes are deliberately left out. A note is a thing that is fine, such as a
    predicted Stata rename, and it belongs in the notes section rather than in a
    column headed "why a format did not agree".

    The `weak:` section is the same evidence build_row labels "noted, did not
    fail" on an agreeing row. It did not set this verdict either; the `hard:`
    section did. Only the wording differs, because on a failing row the reader
    already knows something failed.
    """
    parts: list[str] = []
    if getattr(result, "reason", ""):
        parts.append(str(result.reason))
    for label, key in (("hard", "hard_reasons"), ("weak", "weak_reasons")):
        items = list(getattr(result, key, []) or [])
        if items:
            parts.append(f"{label}: " + "; ".join(str(i) for i in items))
    return " | ".join(parts) if parts else "difference not recorded"


@dataclass
class PairOutcome:
    verdict: str
    reason: str            # "" when it agrees
    notes: list[str]       # things that are fine and worth recording
    sheet: str
    method: str            # see METHOD_LEGEND
    # Differences that were measured and deliberately did not set the verdict:
    # a missing-count gap against a format that cannot carry a missing value, or
    # a distinct-value count. compare_profiles has always computed these and
    # this field is how they reach the report. They used to be dropped on the
    # floor on the agree path, so a run whose only difference was
    # `missing_count: flat 1 vs 0` mentioned "missing" in NONE of its four
    # output files. A difference that is reported but does not fail has to
    # actually be reported. See build_row for how they are labelled.
    weak_reasons: list[str] = field(default_factory=list)
    # Which file the reason is about. "pair" means this format; "baseline" means
    # the file every format on this row was being compared against could not be
    # read, so the reason belongs to the row and not to this format. Without it
    # the row for a good g.csv beside a corrupt g.dta read
    #   g.csv: could not check (unreadable: read_failed:ValueError (g.dta))
    # which points a reader at the wrong file, once per sibling format.
    scope: str = "pair"


def compare_pair(cache: ProfileCache, base: FileRef, other: FileRef) -> PairOutcome:
    """Compare one file against the internal baseline, cheapest evidence first.

    `base` is scaffolding, see route(). Nothing here treats it as the correct
    file, and the returned outcome is about `other` only.
    """

    # Byte-digest shortcut. GEO_LFS_2022_A_original.dta sits in both
    # Data/Original and Data/Stata at 2,911,691 bytes with the same digest, and
    # several Georgia folders repeat that duplication. Two identical files agree
    # by definition, so there is nothing to learn from profiling them.
    #
    # Be precise about what this saves, because an earlier version of this
    # comment said "before any file is read" and that is wrong. Both files ARE
    # read, end to end, because a digest is computed from every byte. What is
    # skipped is the far slower work of parsing them into DataFrames and
    # measuring every column. Size is checked first because that costs a stat
    # call rather than a full read of the bytes.
    #
    # The shortcut is REPORTED, through the method field. An agreement from
    # identical bytes and an agreement from a profile comparison are different
    # claims: the first says the two files are the same file, the second says
    # six summary criteria matched. A reader has to be able to tell which.
    if base.size == other.size and base.size > 0:
        d_base = cache.digest(base.path)
        if d_base and d_base == cache.digest(other.path):
            return PairOutcome("agrees", "", ["identical bytes, so no profile was needed"], "", "digest")

    # The baseline is checked FIRST and separately, and its failures are marked
    # scope="baseline". When the baseline is the broken file, every format on the
    # row fails for the same one reason, and repeating that reason under each
    # other format's name reads as though those files were the problem.
    if not base.readable:
        return PairOutcome(
            "not_checked",
            f"{base.name} could not be read (unsupported_format:{base.ext or 'none'})",
            [], "", "not_read", scope="baseline",
        )
    base_profiles = readable_profiles(cache, base)
    if not base_profiles:
        # read_failed, not not_read: this file was opened and the reader gave up
        # on it. The two are different facts and a reviewer chasing a bad file
        # needs to know which one happened.
        return PairOutcome(
            "not_checked",
            f"{base.name} could not be read ({first_error(cache, base)})",
            [], "", "read_failed", scope="baseline",
        )

    if not other.readable:
        return PairOutcome(
            "not_checked", f"unsupported_format:{other.ext or 'none'} ({other.name})", [], "", "not_read"
        )
    other_profiles = readable_profiles(cache, other)
    if not other_profiles:
        return PairOutcome(
            "not_checked", f"unreadable: {first_error(cache, other)} ({other.name})", [], "", "read_failed"
        )

    # A workbook is several datasets, so profile_file returns one profile per
    # sheet. The baseline is normally a .dta with exactly one profile; if it is
    # a workbook we use its first readable sheet and say so, rather than running
    # a cross product of sheets that no reviewer could interpret.
    base_profile = base_profiles[0]
    base_sheet_note: list[str] = []
    if len(base_profiles) > 1:
        base_sheet_note = [
            f"compared against sheet {getattr(base_profile, 'sheet', '') or '1'} "
            f"of {len(base_profiles)} in {base.name}"
        ]

    results: list[tuple[DatasetProfile, ComparisonResult]] = []
    for prof in other_profiles:
        try:
            results.append((prof, compare_profiles(base_profile, prof)))
        except Exception as exc:
            return PairOutcome(
                "not_checked", f"comparison_error: {type(exc).__name__}: {exc}", [], "", "profile"
            )

    agreeing = [(p, r) for p, r in results if r.verdict == "agrees"]

    # Exactly one sheet, not at least one. If two sheets both agree we do not
    # know which one corresponds to the .dta, and a reviewer should look at that
    # rather than have the check pick one.
    if len(agreeing) == 1:
        prof, res = agreeing[0]
        # res.weak_reasons travels with the agreement. It used to be read only
        # on the failure path, through describe_failure, so a difference the
        # comparison deliberately chose not to fail on was computed and then
        # thrown away.
        return PairOutcome(
            "agrees",
            "",
            list(res.notes) + base_sheet_note,
            sheet_of(prof),
            "profile",
            weak_reasons=list(res.weak_reasons or []),
        )
    if len(agreeing) > 1:
        names = ", ".join(sheet_of(p) or "?" for p, _ in agreeing)
        return PairOutcome(
            "not_checked",
            f"ambiguous_sheet_match: {len(agreeing)} sheets agree ({names}), so none was accepted",
            base_sheet_note,
            "",
            "profile",
        )

    # Nothing agreed. Report the closest sheet, meaning the one with the fewest
    # hard reasons, so a workbook is judged on its best candidate sheet instead
    # of on whichever sheet happened to be first.
    def hard_count(item: tuple[DatasetProfile, ComparisonResult]) -> int:
        return len(list(getattr(item[1], "hard_reasons", []) or []))

    prof, res = sorted(results, key=hard_count)[0]
    verdict = res.verdict if res.verdict in {"disagrees", "not_checked"} else "disagrees"
    return PairOutcome(
        verdict,
        describe_failure(res),
        list(res.notes) + base_sheet_note,
        sheet_of(prof),
        "profile",
        # describe_failure already prints these inside the reason on this path,
        # so they are carried but not re-printed by build_row. See build_row.
        weak_reasons=list(res.weak_reasons or []),
    )


def sheet_of(profile: DatasetProfile) -> str:
    return str(getattr(profile, "sheet", "") or "")


# ---------------------------------------------------------------------------
# The content-based rescue
# ---------------------------------------------------------------------------


def rescue_links(records: dict[str, StemRecord], cache: ProfileCache) -> list[tuple[str, str, str]]:
    """Find sources that were already converted under a different filename.

    Buckets C and D say "no .dta for this stem, so it needs converting". That is
    wrong often enough to matter, because the conversion may already exist under
    a name no stem key can reach. GEO_2018 holds LFS_Demograpics.sav (the office
    dropped the h) next to LFS_Demographics.dta, the same data. GEO_2023 holds
    two long-named .sav files whose conversions somebody named add_1.dta and
    add_2.dta; no filename rule on earth connects those, only content does.
    GEO_2019 already contains LFS_Demograpics.dta and LFS_Demographics.dta side
    by side, both 1,786,369 bytes, which is what this mistake looks like after
    somebody makes it.

    Candidates are matched only against .dta files that no other comparison has
    claimed, and only when the row count matches exactly and the full profile
    comparison agrees. Exactly one match is required: two datasets with the same
    shape are a state a human should resolve. Returns the merges made as
    (candidate stem key, absorbed .dta stem key, matched .dta name).

    This is the one place a .dta with no same-name partner gets opened, and it
    is opened to look for a partner rather than to harvest its numbers. A single
    .dta that this pass never reaches is never read at all.
    """
    # Pool: .dta files whose own stem group holds no other format, so no
    # comparison has claimed them. A .dta already sitting beside its .sav is
    # accounted for and must not be stolen by another stem.
    pool = [
        (key, rec.dta_files[0])
        for key, rec in records.items()
        if rec.bucket == "A1" and rec.dta_files and rec.dta_files[0].folder == "Stata"
    ]
    merges: list[tuple[str, str, str]] = []

    # sorted(records) IS A SNAPSHOT AND THE DICT SHRINKS UNDER IT. A successful
    # match pops the absorbed .dta's own stem record, and that key may sort after
    # the key we matched from, so the loop later walks onto a key that no longer
    # exists. `records[key]` raised KeyError on roughly half of all content
    # matches, decided by nothing but alphabetical accident:
    #
    #   Data/Original/aaa.sav + Data/Stata/zzz.dta, same data
    #   -> KeyError: 'zzz', no CSV, no Markdown, no JSON, no conversion log
    #
    # Fixture S4 survived only because "lfsdemograpics" sorts before
    # "lfsdemographics"; inverting the typo killed it. Look the key up and skip
    # it when an earlier merge already absorbed it.
    for key in sorted(records):
        rec = records.get(key)
        if rec is None:
            continue
        if rec.bucket not in {"C", "D"} or rec.baseline is None:
            continue
        candidate = rec.baseline
        if not candidate.readable:
            continue
        cand_profiles = readable_profiles(cache, candidate)
        if not cand_profiles:
            continue

        matches: list[tuple[str, FileRef, str]] = []
        for dta_key, dta in pool:
            if any(m[1] == dta_key for m in merges):
                continue
            dta_profiles = readable_profiles(cache, dta)
            if not dta_profiles:
                continue
            dta_profile = dta_profiles[0]
            for prof in cand_profiles:
                # Row count is the prefilter for the COMPARISON, and not for the
                # read. Be clear about that, because the wording here used to
                # imply otherwise: readable_profiles above has already opened and
                # measured every .dta in the pool by the time we reach this line.
                # In a folder with twelve .dta files an exact row-count match
                # usually leaves one or two candidates, so compare_profiles runs
                # twice instead of twelve times, while all twelve were read
                # either way. Moving the saving to the read would mean asking the
                # reader for a row count without building a full profile, which
                # this module has no path for today.
                if getattr(prof, "n_rows", None) != getattr(dta_profile, "n_rows", None):
                    continue
                try:
                    result = compare_profiles(dta_profile, prof)
                except Exception:
                    continue
                if result.verdict == "agrees":
                    matches.append((dta_key, dta, sheet_of(prof)))
                    break

        if len(matches) == 1:
            dta_key, dta, sheet = matches[0]
            absorbed = records.pop(dta_key)
            rec.files.extend(absorbed.files)
            rec.notes.append(
                f"content match: {candidate.name} was already converted as {dta.name} "
                f"(names do not match, contents do)"
            )
            if sheet:
                rec.notes.append(f"matched sheet: {sheet}")
            route(rec)  # now that it owns a .dta, it is bucket B
            merges.append((key, dta_key, dta.name))
        elif len(matches) > 1:
            names = ", ".join(m[1].name for m in matches)
            rec.notes.append(
                f"content match ambiguous: {candidate.name} matches {len(matches)} .dta files ({names}), "
                "so no link was recorded"
            )

    return merges


def duplicate_groups(records: dict[str, StemRecord], cache: ProfileCache) -> list[dict[str, Any]]:
    """Files holding identical bytes under two different names.

    rescue_links only ever looks at names with no .dta, so two lone .dta files
    are never compared to each other however identical they are. That is the
    confusion this check exists to prevent. Downstream, harmonization that picks
    up both processes the same records twice, and harmonization that picks one
    has silently chosen between two files nobody knows to be the same. Fixture S8
    is the case this catches: two .dta of 3,924 bytes with the same digest.

    AND HERE IS THE LIMIT, because an earlier version of this docstring named a
    case that this function does not actually catch. GEO_2019 holds
    LFS_Demograpics.dta and LFS_Demographics.dta side by side, both 1,786,369
    bytes, the office having dropped the h and somebody having converted both.
    They are the same SIZE and they hold the same data (77,005 rows by 18
    columns, and compare_profiles returns agrees with no reasons at all), and
    their BYTES differ, in the header region where Stata records when a file was
    saved. So their digests differ and this function stays silent about them.
    It catches a plain copy and misses a re-save, and a re-save is the more
    common way one dataset ends up in a folder twice. Closing that would mean
    profiling every unpaired .dta and comparing summaries, which costs a full
    read of every one of them, so it is a real trade rather than an oversight.

    Size first, digest only when the sizes match, so a folder of a hundred files
    of different sizes costs a hundred stat calls that were made during the
    inventory anyway and not one hash.

    SAME NAME IN BOTH FOLDERS IS NOT A FINDING. Data/Original and Data/Stata
    holding one GEO_LFS_2022_A_original.dta each is the ordinary duplication
    routing already handles as bucket A2, and reporting it here would bury the
    real case under it.
    """
    by_size: dict[int, list[FileRef]] = {}
    for record in records.values():
        for ref in record.files:
            if ref.size > 0:
                by_size.setdefault(ref.size, []).append(ref)

    groups: list[dict[str, Any]] = []
    for size in sorted(by_size):
        candidates = by_size[size]
        if len(candidates) < 2 or len({f.name for f in candidates}) < 2:
            continue
        by_digest: dict[str, list[FileRef]] = {}
        for ref in candidates:
            digest = cache.digest(ref.path)
            if digest:
                by_digest.setdefault(digest, []).append(ref)
        for digest in sorted(by_digest):
            same = sorted(by_digest[digest], key=lambda f: (f.name, f.folder))
            if len({f.name for f in same}) < 2:
                continue
            groups.append(
                {
                    "size_bytes": size,
                    "sha256": digest,
                    "files": [
                        {"name": f.name, "folder": f.folder, "path": str(f.path)} for f in same
                    ],
                }
            )
    return groups


def attach_duplicate_notes(records: dict[str, StemRecord], groups: list[dict[str, Any]]) -> None:
    """Put each duplicate on the row of every name it involves.

    Two files with different names are two rows of a table keyed by name, so the
    finding belongs to neither row alone. Each row gets a note pointing at the
    other file, and the Markdown gets a section listing the group once. The row
    note is what carries this into the CSV, which has no sections.
    """
    by_path = {f.path: (key, rec) for key, rec in records.items() for f in rec.files}
    for group in groups:
        names = [entry["name"] for entry in group["files"]]
        for entry in group["files"]:
            found = by_path.get(Path(entry["path"]))
            if found is None:
                continue
            _, record = found
            others = ", ".join(n for n in names if n != entry["name"])
            record.duplicate_notes.append(
                f"{entry['name']}: identical bytes to {others} "
                f"({group['size_bytes']} bytes, same sha256), so this is one dataset delivered twice"
            )


# ---------------------------------------------------------------------------
# Possible alternate representations of the same dataset
# ---------------------------------------------------------------------------

VARIANT_TITLE = "Possible alternate representations of the same dataset"
VARIANT_NEXT_ACTION = (
    "Choose the authoritative current dataset. Move alternate or superseded "
    "representations to Data/Stata/Archive, then rerun "
    "harmonization-readiness."
)


def _dta_header(cache: ProfileCache, ref: FileRef) -> tuple[int, list[str]] | None:
    """The row count and the variable names of one .dta, as cheaply as possible.

    A profile already in the cache is used first, so no file is profiled
    twice. Then the file header. A file whose header cannot be read is left
    out, and the ordinary check reports it. The full profile is the last
    resort, for a pandas version whose reader does not give the row count.
    """
    for profile in cache.cached(ref.path) or []:
        if getattr(profile, "read_ok", False):
            return profile.n_rows, [column.name for column in profile.columns]
    header = stata_header(ref.path)
    if header is None:
        return None
    if header[0] is not None:
        return header[0], header[1]
    profiles = readable_profiles(cache, ref)
    if not profiles:
        return None
    return profiles[0].n_rows, [column.name for column in profiles[0].columns]


def possible_variant_groups(records: dict[str, StemRecord], cache: ProfileCache,
                            duplicates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """.dta files in Data/Stata that may be one dataset stored in two ways.

    duplicate_groups catches identical bytes and misses a re-save or a file
    with text labels in place of codes. Harmonization-prep would take such
    files as separate datasets and merge or append them. This finds them,
    in four steps, the cheap ones first:

      1. Only the top-level .dta files of Data/Stata take part. The archives
         and every subfolder are outside the inventory already.
      2. The row count and the column count shortlist the pairs. They come
         from the cache or from the file header, so a .dta with a shape of
         its own is never profiled here.
      3. The normalized variable names of the two headers must correspond
         (variant_names_correspond). A pair with unrelated names is never
         profiled.
      4. compare_possible_variants runs on the profiles of each pair that
         is left. A profile already in the cache is not built again.

    A pair of identical bytes stays in duplicate_groups and is not also
    reported here. Two files of one name are compared by the ordinary row
    already. Connected pairs form one group: when A pairs with B and B with
    C, the group is A, B and C.

    Each group lists its files, the evidence per pair, the measured
    differences per pair and the next action. It holds names, counts and
    kinds only, never a data value. It never names an authoritative file.
    """
    candidates = sorted(
        (ref for record in records.values() for ref in record.files
         if ref.ext == ".dta" and ref.folder == "Stata"),
        key=lambda ref: ref.name,
    )
    if len(candidates) < 2:
        return []
    identical = {
        frozenset((str(a["path"]), str(b["path"])))
        for group in duplicates for a in group.get("files", [])
        for b in group.get("files", []) if a["path"] != b["path"]
    }
    by_shape: dict[tuple[int, int], list[FileRef]] = {}
    names: dict[Path, list[str]] = {}
    for ref in candidates:
        header = _dta_header(cache, ref)
        if header is not None:
            names[ref.path] = header[1]
            by_shape.setdefault((header[0], len(header[1])), []).append(ref)

    parent: dict[Path, Path] = {}

    def root(path: Path) -> Path:
        while parent.get(path, path) != path:
            path = parent[path]
        return path

    found: list[tuple[FileRef, FileRef, dict[str, Any]]] = []
    for shape in sorted(by_shape):
        members = by_shape[shape]
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                if a.key == b.key or frozenset((str(a.path), str(b.path))) in identical:
                    continue
                if not variant_names_correspond(names[a.path], names[b.path]):
                    continue
                profiles_a = readable_profiles(cache, a)
                profiles_b = readable_profiles(cache, b)
                if not profiles_a or not profiles_b:
                    continue
                try:
                    result = compare_possible_variants(profiles_a[0], profiles_b[0])
                except Exception:
                    continue
                if result.get("is_possible_variant"):
                    found.append((a, b, result))
                    parent[root(b.path)] = root(a.path)

    groups: dict[Path, dict[str, Any]] = {}
    for a, b, result in found:
        group = groups.setdefault(root(a.path), {
            "files": [], "pairs": [], "evidence": [], "differences": [],
            "next_action": VARIANT_NEXT_ACTION,
        })
        for ref in (a, b):
            if all(entry["path"] != str(ref.path) for entry in group["files"]):
                group["files"].append({"name": ref.name, "folder": ref.folder,
                                       "path": str(ref.path)})
        group["pairs"].append([a.name, b.name])
        group["evidence"].extend(f"{a.name} and {b.name}: {item}" for item in result["evidence"])
        group["differences"].extend({"files": [a.name, b.name], **item}
                                    for item in result["differences"])
    ordered = []
    for group in groups.values():
        group["files"].sort(key=lambda entry: entry["name"])
        ordered.append(group)
    return sorted(ordered, key=lambda group: [entry["name"] for entry in group["files"]])


def attach_variant_notes(records: dict[str, StemRecord], groups: list[dict[str, Any]]) -> None:
    """Put each possible-variant group on the row of every file it involves.

    The same reason as attach_duplicate_notes: the CSV has no sections, so
    the row note is what carries the finding to a reader of the CSV.
    """
    by_path = {f.path: rec for rec in records.values() for f in rec.files}
    for group in groups:
        names = [entry["name"] for entry in group["files"]]
        for entry in group["files"]:
            record = by_path.get(Path(entry["path"]))
            if record is None:
                continue
            others = ", ".join(n for n in names if n != entry["name"])
            record.variant_notes.append(
                f"{entry['name']}: possible alternate representation of {others}. "
                "A person chooses the authoritative file; see possible_variant_groups"
            )


def variant_group_lines(group: dict[str, Any], number: int) -> list[str]:
    """The lines that describe one group, for the report and the screen.

    The first line names the files. Then the evidence, the measured
    differences per pair, and the next action. No line holds a data value.
    """
    files = [str(entry.get("name", "")) for entry in group.get("files", []) or []]
    lines = [f"Group {number}: {', '.join(files)}"]
    for pair in group.get("pairs", []) or []:
        prefix = f"{pair[0]} and {pair[1]}: "
        evidence = [str(item)[len(prefix):] for item in group.get("evidence", []) or []
                    if str(item).startswith(prefix)]
        if evidence:
            lines.append(f"Evidence for {pair[0]} and {pair[1]}:")
            lines.extend(f"  {item}" for item in evidence)
        items = [d for d in group.get("differences", []) or [] if d.get("files") == pair]
        if not items:
            lines.append(f"Differences between {pair[0]} and {pair[1]}: none measured.")
            continue
        lines.append(f"Differences between {pair[0]} and {pair[1]}:")
        lines.extend(f"  {line}" for line in variant_difference_lines(items, (pair[0], pair[1])))
    lines.append(f"Next action: {group.get('next_action') or VARIANT_NEXT_ACTION}")
    return lines


def variant_summary_sentence(group: dict[str, Any], number: int) -> str:
    """One group in a few short sentences, for the readiness summary.

    The screen of the data check gives the full evidence and every measured
    difference. This names the files, the rule they passed, the kinds of
    difference and the next action.
    """
    from dataset_profile import and_join, variant_difference_kinds  # noqa: PLC0415

    files = [str(entry.get("name", "")) for entry in group.get("files", []) or []]
    kinds = variant_difference_kinds(group.get("differences", []) or [])
    parts = [f"Group {number} of possible alternate representations: {and_join(files)}.",
             "They have the same row and column counts, corresponding variable names "
             "and mostly agreeing numeric summaries."]
    if kinds:
        parts.append(f"Measured differences: {and_join(kinds)}.")
    parts.append(str(group.get("next_action") or VARIANT_NEXT_ACTION))
    return " ".join(parts)


# ---------------------------------------------------------------------------
# The human conversion note
#
# ORIGINS ARE GONE FROM THIS FILE. assign_origins() used to label every .dta
# "delivered", "human_converted", "pipeline_converted" or "unknown", and it
# reached "delivered" by looking at which folder the file sat in. Data/Stata
# means "files in Stata format", whoever produced them, and Data/Original means
# "files in the format they arrived in". Neither folder records a source, so
# inferring provenance from location has no basis. load_conversion_log() and
# pipeline_conversion_for() went with it: they existed only to feed origins, and
# this version converts nothing, so there was never a log for them to read.
#
# What survives is manual_conversions.json, DEMOTED. A valid entry now produces
# a note on the row, saying a human recorded converting this file. It feeds no
# grade and no category, because there are no grades left. The hash check stays,
# for the reason in load_manual_conversions. Since 2026-10-27 (check audit) the
# same file can hold a DECISION entry, which is not a conversion record: the
# person decided that the .dta is right over a source that disagrees. Only a
# decision settles a disagreement. See decisions_for.
# ---------------------------------------------------------------------------

# Added 2026-10-27 (check audit): the field of a decision entry in
# manual_conversions.json. Its value names the source that disagrees with the
# .dta, and the entry records that a person decided that the .dta is right.
# See decisions_for.
DECISION_FIELD = "dta_is_right_over"


def load_manual_conversions(metadata_dir: Path, fallback_dir: Path) -> list[dict[str, Any]]:
    """Human attestations: "I converted this source into that .dta".

    This is the ONLY human-authored input the check reads, and the Markdown
    report tells reviewers to write it, so the format is documented here.
    Write it to <_A_GLD>/Work/ai_run/metadata/manual_conversions.json:

        {
          "manual_conversions": [
            {
              "stem": "legacy",
              "source_file": "Data/Original/legacy.nesstar",
              "source_sha256": "1901da1c9f699b...",
              "produced": "Data/Stata/legacy.dta",
              "tool": "Nesstar Publisher 4.0",
              "converted_by": "A. Santos",
              "converted_on": "2026-08-08",
              "notes": "Exported to Stata from the NSD package."
            }
          ]
        }

    A bare list without the wrapper key also works. Alternative key names are
    accepted for the three that matter (target for produced, source for
    source_file, sha256 for source_sha256), because people writing this by hand
    guess differently.

    RELATIVE PATHS RESOLVE AGAINST THE RAW _M FOLDER, not the metadata folder
    and not the working directory.

    WHY THE HASH: the attestation is re-checked against the source file on every
    run. If the office later ships a corrected source, the hash stops matching
    and the note says the attestation is void instead of repeating it. An
    attestation that is not bound to content is a permanent silencer, and a note
    somebody wrote a year ago would keep vouching for a file it no longer
    describes.

    A malformed file is swallowed and treated as no attestations at all, which
    is silent, so check this file first if a name you attested shows no note.

    A DECISION is a separate entry (added 2026-10-27, check audit). It
    records that the .dta is right where a source disagrees with it:

        {
          "produced": "Data/Stata/lfs.dta",
          "dta_is_right_over": "Data/Original/lfs.csv",
          "source_sha256": "<the sha256 of Data/Original/lfs.csv>",
          "decided_by": "A. Santos",
          "decided_on": "2026-10-27"
        }

    "dta_is_right_over" names the source that disagrees, and
    "source_sha256" is the hash of that source. One entry names one
    source. An entry with "dta_is_right_over" is never a conversion
    record, and an entry with "recorded_by_tool" is never a decision.
    See decisions_for.
    """
    for folder in (metadata_dir, fallback_dir):
        path = folder / "manual_conversions.json"
        if path.exists():
            try:
                blob = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return []
            if isinstance(blob, dict):
                return list(blob.get("manual_conversions", []))
            if isinstance(blob, list):
                return list(blob)
    return []


def _clean_field(value: Any, limit: int = 120) -> str:
    """One short line of printable text from a hand-written record.

    These strings are written by whoever edited manual_conversions.json and
    they end up in a Markdown report and in the chat's context. A control
    character among them can rewrite a printed line, so none gets through.
    """
    if value is None:
        return ""
    text = " ".join(str(value).split())
    return "".join(ch for ch in text if ch.isprintable())[:limit]


def resolve_under(raw_folder: Path, value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else (raw_folder / p)


def attestation_for(
    dta: FileRef, entries: list[dict[str, Any]], raw_folder: Path, cache: ProfileCache
) -> tuple[str, str]:
    """Match a .dta to a manual_conversions entry and verify it still holds.

    An attestation names a source file and the sha256 that source had when the
    conversion was made. If the source on disk no longer hashes to that value,
    somebody replaced the source after the conversion, the .dta was made from
    something that is no longer there, and the attestation is void. Returning a
    stale attestation as if it were valid would be worse than having none,
    because it would look like evidence.

    The result is a NOTE on the row and nothing more. It changes no verdict and
    no count. A human saying they converted a file is worth recording next to
    the file, and it is not a measurement of the data. This stays true after
    2026-10-27: a conversion record, by a person or by the Nesstar converter,
    settles no disagreement. Only a decision entry does that, and
    decisions_for reads it. A decision entry is skipped here, because it
    records no conversion.

    Returns (status, note) where status is "valid", "void" or "none".
    """
    for entry in entries:
        if isinstance(entry, dict) and DECISION_FIELD in entry:
            continue
        produced = str(entry.get("produced") or entry.get("target") or "")
        entry_stem = str(entry.get("stem") or "")
        matches = False
        if produced and resolve_under(raw_folder, produced).resolve() == dta.path.resolve():
            matches = True
        elif entry_stem and stem_key(entry_stem) == dta.key:
            matches = True
        if not matches:
            continue

        source_value = str(entry.get("source_file") or entry.get("source") or "")
        recorded = str(entry.get("source_sha256") or entry.get("sha256") or "").strip().lower()
        if not source_value or not recorded:
            return "void", "attestation incomplete: no source file or no recorded hash"
        source_path = resolve_under(raw_folder, source_value)
        if not source_path.exists():
            return "void", f"attested source missing from disk: {source_value}"
        actual = (cache.digest(source_path) or "").strip().lower()
        if actual != recorded:
            return "void", (
                f"attestation void: {source_path.name} no longer hashes to the recorded value, "
                "so this .dta was made from a source that has since changed"
            )
        who = _clean_field(entry.get("converted_by")) or "unrecorded"
        when = _clean_field(entry.get("converted_on")) or "unrecorded"
        tool = _clean_field(entry.get("tool"))
        if tool:
            return "valid", (f"conversion by {tool}, recorded by {who} on {when}, "
                             "source hash verified")
        return "valid", f"human conversion attested by {who} on {when}, source hash verified"
    return "none", ""


def _decision_names_dta(entry: dict[str, Any], dta: FileRef, raw_folder: Path) -> bool:
    """True when a decision entry names this .dta (added 2026-10-27).

    "produced" names the .dta by its path. When it is absent, "stem" names
    it by the name. A "produced" that names another .dta never matches by
    the stem.
    """
    produced = str(entry.get("produced") or entry.get("target") or "")
    if produced:
        return resolve_under(raw_folder, produced).resolve() == dta.path.resolve()
    entry_stem = str(entry.get("stem") or "")
    return bool(entry_stem) and stem_key(entry_stem) == dta.key


def _decision_names_file(value: str, files: list[FileRef],
                         raw_folder: Path) -> FileRef | None:
    """The file of `files` that a "dta_is_right_over" value names, or None.

    Added 2026-10-27. A path resolves against the raw _M folder, as in the
    other entries. A bare file name also names a file, when exactly one
    file of the list has that name.
    """
    if not value:
        return None
    target = resolve_under(raw_folder, value).resolve()
    for ref in files:
        if ref.path.resolve() == target:
            return ref
    if Path(value).name == value:
        same = [ref for ref in files if ref.name == value]
        if len(same) == 1:
            return same[0]
    return None


def decisions_for(
    record: StemRecord,
    entries: list[dict[str, Any]],
    raw_folder: Path,
    cache: ProfileCache,
) -> tuple[bool, list[str]]:
    """Read the decisions of a person for the disagreements of one name.

    Added 2026-10-27 (check audit). The owner: "checks flag, never block".
    A disagreement between the .dta and a source is a flag. A person clears
    it with a decision entry in manual_conversions.json (the format is in
    load_manual_conversions). A decision counts only when all of these
    hold:

      * the entry has "dta_is_right_over" and no "recorded_by_tool". A
        tool records a conversion, and a conversion is no decision. The
        Nesstar converter writes such entries by itself;
      * the entry names the .dta that the name compares against (the
        .dta of Data/Stata when there is one), by "produced" or by "stem";
      * "dta_is_right_over" names a file of the name that disagrees with
        that .dta, and the file is not a .dta in Data/Stata. Prep reads
        every .dta there, so a decision cannot keep one of them out;
      * the file still hashes to "source_sha256". A decision then voids
        itself when the source changes, as a conversion record does.

    Returns (settled, notes). settled is True only when every disagreement
    of the name has a valid decision. The notes name each valid decision
    and each decision that does not count, with the reason. They hold
    names and dates, never a data value.
    """
    base = record.baseline
    disagreeing = [o.file for o in record.outcomes if o.verdict == "disagrees"]
    if base is None or base.ext != ".dta" or not disagreeing:
        return False, []
    decided: set[Path] = set()
    notes: list[str] = []
    for entry in entries:
        if not isinstance(entry, dict) or DECISION_FIELD not in entry:
            continue
        if not _decision_names_dta(entry, base, raw_folder):
            continue
        other = _decision_names_file(str(entry.get(DECISION_FIELD) or "").strip(),
                                     disagreeing, raw_folder)
        if other is None:
            continue
        if _clean_field(entry.get("recorded_by_tool")):
            notes.append(f"{base.name}: the decision about {other.name} does not "
                         "count. A tool wrote the entry, and only a person "
                         "decides. Write the decision in an entry of its own.")
            continue
        if other.ext == ".dta" and other.folder == "Stata":
            notes.append(f"{base.name}: the decision about {other.name} does not "
                         "count. Prep reads every .dta in Data/Stata, so keep "
                         "one of the two files there.")
            continue
        recorded = str(entry.get("source_sha256") or entry.get("sha256") or "").strip().lower()
        if not recorded:
            notes.append(f"{base.name}: the decision about {other.name} is void. "
                         f"It records no sha256 of {other.name}.")
            continue
        if (cache.digest(other.path) or "").strip().lower() != recorded:
            notes.append(f"{base.name}: the decision about {other.name} is void. "
                         f"{other.name} does not hash to the recorded sha256, so "
                         "the file changed after the decision, or the hash is "
                         "of another file.")
            continue
        who = _clean_field(entry.get("decided_by") or entry.get("converted_by")) or "a person"
        when = _clean_field(entry.get("decided_on") or entry.get("converted_on"))
        on = f" on {when}" if when else ""
        decided.add(other.path)
        notes.append(f"{base.name}: {who} recorded{on} that this .dta is right "
                     f"over {other.name}. The sha256 of {other.name} is verified.")
    settled = all(ref.path in decided for ref in disagreeing)
    return settled, notes


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------


def process_stem(
    record: StemRecord,
    cache: ProfileCache,
    manual_entries: list[dict[str, Any]],
    raw_folder: Path,
) -> None:
    """Compare every other format against the internal baseline for one name.

    The baseline is compared against and never reported. What comes out is a
    list of FormatOutcome, one per other file, which build_row turns into a
    single line of the review table.
    """
    base = record.baseline
    if base is None:
        return

    if record.bucket in {"A2", "B"}:
        # Every file that is not the baseline, including a second .dta.
        to_compare = [f for f in record.files if f.path != base.path]
    elif record.bucket == "D":
        # Spec item 4's extra check: one dataset delivered in several formats,
        # income.csv and income.sav both destined to become income.dta. Compare
        # them. If they all agree, no action. If any differ, the reader is
        # pointed at the reasons column.
        to_compare = [f for f in record.other_files if f.path != base.path]
    else:
        # A1 and C get no comparison, and A1 in particular IS NEVER OPENED. A
        # single .dta with nothing to compare against is bucket A, nothing to do.
        to_compare = []

    for other in to_compare:
        outcome = compare_pair(cache, base, other)
        record.outcomes.append(
            FormatOutcome(
                file=other,
                verdict=outcome.verdict,
                reason=outcome.reason,
                method=outcome.method,
                sheet=outcome.sheet,
                weak_reasons=list(outcome.weak_reasons),
                scope=outcome.scope,
            )
        )
        record.notes.extend(f"{other.name}: {n}" for n in outcome.notes)
        if outcome.sheet:
            # A workbook holds several datasets. Which sheet matched is the
            # thing a reviewer needs in order to reproduce the answer, and the
            # five review columns have no room for it.
            record.notes.append(f"{other.name}: matched on sheet {outcome.sheet}")

    # CHANGED (2026-10-27, check audit): a format that no reader opens
    # beside a .dta of the name gave REVIEW, and harmonization-prep stopped.
    # Prep reads only the .dta. When the .dta reads, the format is a flag
    # and the state stays OK. The check opens the .dta for this, once. A
    # .dta that does not read keeps the finding. The owner: "checks flag,
    # never block".
    unread_pairs = [o for o in record.outcomes
                    if o.verdict == "not_checked" and o.scope == "pair"]
    if (unread_pairs and base.ext == ".dta" and base.folder == "Stata"
            and readable_profiles(cache, base)):
        for outcome in unread_pairs:
            outcome.flag_only = True
            record.flags.append(
                f"{outcome.file.name}: no reader opens this format. "
                f"{base.name} reads, and prep uses it.")

    # Added (2026-10-26, semicolon CSV). rescue_links opened the one source
    # of bucket C. When it could not be read, the row says why. Nothing is
    # opened here.
    profiles = cache.cached(base.path) if record.bucket == "C" else None
    unread_source = profiles is not None and not any(p.read_ok for p in profiles)

    if record.bucket in {"C", "D"} and unread_source:
        # CHANGED (2026-10-27, check audit): a lone source that no reader
        # opens, such as a notes.csv of one line of text, counted as a
        # conversion needed. One such file gave REVIEW, and prep stopped.
        # It is a flag now, with no conversion: the converter cannot read
        # it either. The owner: "checks flag, never block".
        record.flags.append(
            f"{base.name}: no reader opens it as a table, so it is not "
            "converted.")
    elif record.bucket in {"C", "D"}:
        # No .dta anywhere for this name, so a conversion is outstanding. In a
        # version that converts, this is where the conversion would fire.
        record.conversion_needed.append(str(base.path))
        if not base.convertible:
            record.notes.append(
                f"{base.name}: format {base.ext or 'none'} is one the Stata conversion step "
                "does not handle, so this conversion needs doing by hand"
                + UNCONVERTIBLE_HINTS.get(base.ext, "")
            )

    if unread_source:
        record.unread = first_error(cache, base)
        record.notes.append(f"{base.name}: unreadable: {record.unread}")
    # A semicolon file with a decimal comma and a decimal point: the reader
    # read those columns as text (name_lineage.decimal_mark). It is a flag.
    for ref in record.files:
        for profile in cache.cached(ref.path) or []:
            unclear = (profile.source_selection or {}).get("decimal_unclear")
            if unclear:
                record.notes.append(f"{ref.name}: decimal mark unclear: "
                                    + ", ".join(str(name) for name in unclear))

    # The human conversion note, demoted from a grade to a note. See
    # attestation_for and the section comment above load_manual_conversions.
    for dta in record.dta_files:
        status, note = attestation_for(dta, manual_entries, raw_folder, cache)
        if status in {"valid", "void"}:
            record.notes.append(f"{dta.name}: {note}")

    # CHANGED (2026-10-27, check audit): a disagreement between the .dta and
    # its source kept REVIEW until a person moved one copy. The person can
    # now record a decision that the .dta is right: an entry of
    # manual_conversions.json whose "dta_is_right_over" names the source
    # that disagrees, bound to the sha256 of that source (decisions_for).
    # When each source that disagrees has such a decision, the disagreement
    # is settled. A conversion record settles nothing: it is a note only,
    # and the Nesstar converter writes one by itself. Without a decision,
    # the disagreement is a flag of the name, and the readiness rule does
    # not stop prep for it. The reasons stay in the table and in
    # data_check.md. The flag holds no value, because the data log carries
    # it. The owner: "checks flag, never block".
    if any(o.verdict == "disagrees" for o in record.outcomes):
        record.settled, decision_notes = decisions_for(
            record, manual_entries, raw_folder, cache)
        record.notes.extend(decision_notes)
        if not record.settled:
            record.flags.append(
                f"{record.display_name}: the formats disagree, and "
                "data_check.md gives the reasons. Keep the right copy. Or "
                "record your decision in manual_conversions.json: an entry "
                "for the .dta with \"dta_is_right_over\", the source that "
                "disagrees, and \"source_sha256\", the sha256 of that "
                "source.")


# ---------------------------------------------------------------------------
# One row per dataset name
# ---------------------------------------------------------------------------


def format_labels(record: StemRecord) -> dict[Path, str]:
    """A short label per file, for the extensions and equivalence columns.

    Normally the extension is enough and is what the author asked for. When two
    files of a name share an extension, which happens when the same .dta sits in
    both folders, the bare extension would name two different files, so the
    folder and filename are appended to tell them apart.
    """
    counts: dict[str, int] = {}
    for f in record.files:
        counts[f.ext] = counts.get(f.ext, 0) + 1
    return {
        f.path: (f.ext if counts[f.ext] == 1 else f"{f.ext} ({f.folder}/{f.name})")
        for f in record.files
    }


def _extension_sort_key(ext: str) -> tuple[int, str]:
    # .dta first, because it is the format harmonization reads and the reader is
    # looking for it. Everything else alphabetical.
    return (0 if ext == ".dta" else 1, ext)


def build_row(record: StemRecord, opened: set[Path]) -> Row:
    """Turn one dataset name into one line of the review table.

    equivalence is COMPUTED, not asserted. Every file that agreed with the
    baseline is in the same equivalence group as the baseline, and the group is
    printed as its formats. Grouping the agreeing files together relies on the
    six criteria being equalities, so agreeing with the same baseline within
    tolerance makes them agree with each other within tolerance. Files that
    disagreed, or that could not be read, are simply not in the group, and the
    reasons column says which and why.
    """
    labels = format_labels(record)

    extensions = ", ".join(
        sorted({f.ext for f in record.files}, key=_extension_sort_key)
    )

    # --- equivalence -------------------------------------------------------
    if record.baseline is None:
        equivalence = "not compared"
    else:
        agreeing = [o.file for o in record.outcomes if o.verdict == "agrees"]
        if not record.outcomes and record.unread:
            # The one file of this name was opened and could not be read
            # (added 2026-10-26, semicolon CSV).
            equivalence = "not compared, could not read"
        elif not record.outcomes:
            # Nothing to compare it against. Bucket A1 and bucket C. When a
            # duplicate under another name was found, "only one file" would
            # contradict the reasons cell on the same row, so the phrase says
            # what is actually true: one file of THIS name.
            equivalence = (
                "not compared, only one file of this name"
                if record.duplicate_notes or record.variant_notes
                else "not compared, only one file"
            )
        elif agreeing:
            members = [record.baseline] + agreeing
            equivalence = ", ".join(
                sorted({labels[f.path] for f in members}, key=_extension_sort_key)
            )
        elif any(o.verdict == "disagrees" for o in record.outcomes):
            equivalence = "none agree"
        else:
            # Every comparison came back not_checked, so nothing was measured.
            # "none agree" would read as a finding, and failing to look is not a
            # finding. This is the S5 .nesstar and fake.csv case.
            equivalence = "not compared, could not read"

    # --- reasons -----------------------------------------------------------
    reasons: list[str] = []
    if record.bucket in {"C", "D"} and record.conversion_needed:
        reasons.append("no .dta in Data/Stata, conversion needed")
    elif record.bucket in {"C", "D"}:
        # Added 2026-10-27 (check audit): a source that no reader opens is
        # not converted, and it is a flag (see process_stem).
        reasons.append("no .dta in Data/Stata, not converted: no reader "
                       "opens it as a table")
    if record.unread and record.baseline is not None:
        reasons.append(f"{record.baseline.name}: could not read ({record.unread})")

    # A scope="baseline" reason is about the file every format on this row was
    # measured against, so it is stated ONCE at row level and never repeated
    # under each format's name. Before this, a good g.csv beside a corrupt g.dta
    # read "g.csv: could not check (unreadable: read_failed:ValueError (g.dta))",
    # and a reader scanning the reasons column acted on the wrong file.
    row_level = list(dict.fromkeys(o.reason for o in record.outcomes if o.scope == "baseline"))
    for reason in row_level:
        reasons.append(f"could not check any format: {reason}")

    for outcome in record.outcomes:
        if outcome.scope == "baseline":
            continue  # already stated once above
        if outcome.verdict == "agrees":
            # A difference that was measured and deliberately did not fail is
            # still a difference, and it has to appear somewhere a reader looks.
            # The marker matters as much as the text: this row agreed.
            for weak in outcome.weak_reasons:
                reasons.append(f"{outcome.file.name}: noted, did not fail: {weak}")
            continue
        if outcome.verdict == "not_checked":
            # NEVER "disagrees". Failing to look is not the same as looking and
            # finding a difference, and a check that reports a difference it
            # never measured teaches a reviewer to ignore its output.
            reasons.append(f"{outcome.file.name}: could not check ({outcome.reason})")
        else:
            # describe_failure already folds weak_reasons into this text, so
            # they are not appended a second time here.
            reasons.append(f"{outcome.file.name}: {outcome.reason}")

    reasons.extend(record.duplicate_notes)
    reasons.extend(record.variant_notes)

    # --- method ------------------------------------------------------------
    # Which evidence produced the answer, so a reader can tell an agreement from
    # identical bytes apart from an agreement from a profile comparison. With no
    # comparison on the row the answer is whether anything was opened, and the
    # cache is the only thing that knows. See METHOD_LEGEND.
    methods = sorted({o.method for o in record.outcomes})
    if methods:
        method = ", ".join(methods)
    elif record.unread:
        method = "read_failed"
    elif any(f.path in opened for f in record.files):
        method = "read_not_compared"
    else:
        method = "not_read"

    return Row(
        filename=record.display_name,
        extensions=extensions,
        equivalence=equivalence,
        reasons=" | ".join(reasons),
        method=method,
    )


def counts_of(records: dict[str, StemRecord]) -> dict[str, int]:
    """Plain counts of dataset names. No grades, no scores, no fractions of proof.

    An earlier version sorted every name into one of five assurance categories
    and printed a headline fraction. Those categories rested on knowing where
    each .dta came from, which nothing on disk records, so they were inference
    dressed as measurement. These numbers are things that were observed.

    "WE TRIED AND COULD NOT" AND "THERE WAS NOTHING TO COMPARE" ARE DIFFERENT
    FACTS AND ARE COUNTED SEPARATELY. names_not_checked used to be
    names_total - names_compared, which folded them together, so a lone .dta
    counted as a shortfall. A lone .dta is spec item 3, the done case: fixture
    S7 is three good .dta files and an empty Data/Original and it reported
    "3 not checked" with findings. Real survey folders hold several lone .dta
    each, so every real run reported findings forever, and a status that cannot
    change tells a reviewer nothing.

    names_compared + names_not_checked + names_nothing_to_compare = names_total,
    and names_agreed + names_disagreed = names_compared. conversions_needed is
    separate from all of them, because a name can be compared and still be
    waiting for a .dta. formats_not_read and names_with_a_format_not_read are
    separate too, and overlap the others on purpose, see the comment below.
    """
    names_total = len(records)
    compared = agreed = disagreed = 0
    not_checked = nothing_to_compare = 0
    formats_not_read = 0
    names_with_a_format_not_read = 0
    for record in records.values():
        verdicts = {o.verdict for o in record.outcomes}
        if verdicts & {"agrees", "disagrees"}:
            compared += 1
            if "disagrees" in verdicts:
                disagreed += 1
            else:
                agreed += 1
        elif record.outcomes:
            # Comparisons ran and every one of them came back not_checked, so
            # something on this row could not be read. This is the finding.
            not_checked += 1
        else:
            # No comparison was even possible: one file of this name, and
            # nothing to hold it against. Bucket A1 (a lone .dta, done) and
            # bucket C (a lone source, already counted under conversions
            # needed). Neither is a problem with the check or the data.
            nothing_to_compare += 1
        # A NAME WITH AN UNREADABLE FORMAT IS NOT FULLY CHECKED, even when a
        # sibling format agreed. A name with .dta, .sav and an unreadable .txt
        # reported "1 agreed, 0 disagreed, 0 not checked" and status success:
        # the row itself was honest, the counts were not, because names_agreed
        # and names_not_checked both key on the name as a whole and the .sav's
        # agreement swallowed the .txt.
        #
        # These are SEPARATE counts and the ones above keep their meanings, so
        # names_agreed + names_disagreed still equals names_compared.
        unread = sum(1 for o in record.outcomes if o.verdict == "not_checked")
        formats_not_read += unread
        if unread:
            names_with_a_format_not_read += 1
    counts = {
        "names_total": names_total,
        "names_compared": compared,
        "names_agreed": agreed,
        "names_disagreed": disagreed,
        "names_not_checked": not_checked,
        "names_nothing_to_compare": nothing_to_compare,
        "conversions_needed": sum(len(r.conversion_needed) for r in records.values()),
        "formats_not_read": formats_not_read,
        "names_with_a_format_not_read": names_with_a_format_not_read,
    }
    # Added 2026-10-27 (check audit): the part of each count above that is a
    # flag and does not keep the state from OK (see process_stem). Each key
    # is absent when it is 0, so the report of a survey with no flag stays
    # the same.
    flagged = {
        "names_disagreed_settled": sum(
            1 for r in records.values() if r.settled
            and any(o.verdict == "disagrees" for o in r.outcomes)),
        "names_not_checked_flagged": sum(
            1 for r in records.values() if r.outcomes
            and all(o.verdict == "not_checked" and o.flag_only
                    for o in r.outcomes)),
        "formats_not_read_flagged": sum(
            1 for r in records.values() for o in r.outcomes
            if o.verdict == "not_checked" and o.flag_only),
        "sources_not_read": sum(
            1 for r in records.values()
            if r.bucket in {"C", "D"} and r.unread and not r.conversion_needed),
    }
    counts.update({key: value for key, value in flagged.items() if value})
    return counts


# Added 2026-10-27 (check audit): each count that can keep the state from
# OK, with the count of its flagged part. The open part is the count less
# the flagged part.
FLAGGED_PART = {"names_disagreed": "names_disagreed_settled",
                "names_not_checked": "names_not_checked_flagged",
                "formats_not_read": "formats_not_read_flagged"}


def open_count(counts: dict[str, Any], key: str) -> int:
    """The part of a count that keeps the state from OK (added 2026-10-27)."""
    try:
        total = int(counts.get(key) or 0)
        part = int(counts.get(FLAGGED_PART.get(key, ""), 0) or 0)
    except (TypeError, ValueError):
        return 0
    return max(total - part, 0)


def name_summary(record: StemRecord) -> dict[str, Any]:
    """The per-name detail behind one row of the review table.

    No baseline here either. The comparison needed one, the reader does not.
    """
    return {
        "filename": record.display_name,
        "stem_key": record.key,
        "bucket": record.bucket,
        "files": [
            {
                "name": f.name,
                "folder": f.folder,
                "extension": f.ext,
                "size_bytes": f.size,
            }
            for f in record.files
        ],
        "comparisons": [
            {
                "file": o.file.name,
                "folder": o.file.folder,
                "verdict": o.verdict,
                "reason": o.reason,
                # Differences that were measured and deliberately did not set the
                # verdict. Present on agreeing comparisons too, which is the
                # point: they used to be computed and then dropped.
                "noted_did_not_fail": o.weak_reasons,
                "reason_is_about": o.scope,  # "pair" or "baseline"
                "method": o.method,
                "sheet": o.sheet,
            }
            for o in record.outcomes
        ],
        "conversion_needed": record.conversion_needed,
        "notes": record.notes,
    }


def conversion_log_entries(records: dict[str, StemRecord]) -> list[dict[str, str]]:
    """The two columns of the conversion log: filename, and converted yes or no.

    "Converted: yes" means A MATCHING FILE EXISTS IN Data/Stata RIGHT NOW. That
    is a statement about the current state of the folder, not a claim that this
    run produced anything, which is why this version can write the log honestly
    while converting nothing.

    Matching is by the hardened stem key, so LFS_Demograpics.sav counts as
    converted when LFS_Demographics.dta is present. That is the point of the
    key, see stem_key.
    """
    entries: list[dict[str, str]] = []
    for key in sorted(records):
        record = records[key]
        converted = "yes" if record.has_stata_dta else "no"
        for f in sorted(record.other_files, key=lambda x: x.name):
            entries.append({"filename": f.name, "converted": converted})
    return entries


def dataset_profiles_payload(cache: ProfileCache) -> dict[str, Any]:
    """The per-variable numbers already computed, keyed by path and sheet.

    THIS OPENS NOTHING. It reads the cache of files this run opened, which is
    the files a comparison needed PLUS the files rescue_links opened while
    looking for a partner under another name. A file can therefore be listed
    here and have no comparison in data_check.json. Reading a file just to fill
    this in would be a second metadata step, and the project already has one,
    the Stata step that writes raw_variable_metadata.csv.

    Deliberately absent: variable labels, value labels and storage types. The
    Stata metadata step owns those, and two producers of the same facts drift
    apart. `kind` here is the coarse numeric/text/datetime/empty class the
    comparison uses to decide which checks to run, and it is not a Stata storage
    type.
    """
    profiles: dict[str, Any] = {}
    for path, profile_list in sorted(cache.all_profiles().items(), key=lambda kv: str(kv[0])):
        by_sheet: dict[str, Any] = {}
        for profile in profile_list:
            if not getattr(profile, "read_ok", False):
                continue
            by_sheet[str(getattr(profile, "sheet", "") or "")] = {
                "n_rows": profile.n_rows,
                "n_cols": profile.n_cols,
                "variables": [
                    {
                        "name": c.name,
                        "kind": c.kind,
                        "n_missing": c.n_missing,
                        "mean": c.mean,
                        "median": c.median,
                        "min": c.vmin,
                        "max": c.vmax,
                        "len_p25": c.len_p25,
                        "len_p50": c.len_p50,
                        "len_p75": c.len_p75,
                        "n_distinct": c.n_distinct,
                    }
                    for c in profile.columns
                ],
            }
        if by_sheet:
            profiles[str(path)] = by_sheet
    return {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "note": (
            "Per-variable numbers for every file this run opened and could read. That is "
            "the files a comparison needed, plus files opened by the search for a partner "
            "under another name, so a file can appear here with no comparison against it in "
            "data_check.json. No file was opened in order to fill this in. Variable and "
            "value labels come from the Stata metadata step, not from here."
        ),
        "profiles": profiles,
    }


def run_data_check(survey_dir: Path, metadata_dir_override: Path | None = None) -> dict[str, Any]:
    """The whole check. Returns the summary that gets written to JSON.

    CHANGED (2026-10-27, check audit): with ``metadata_dir_override``, a
    survey with no *_A_GLD folder is checked too. The check reads only the
    _M folder, and the reports go to the override. The owner: "checks
    flag, never block".
    """
    raw_folder, harm_folder = infer_folders(
        survey_dir, need_harmonized=metadata_dir_override is None)
    original_dir = raw_folder / "Data" / "Original"
    stata_dir = raw_folder / "Data" / "Stata"
    default_metadata_dir = (harm_folder / "Work" / "ai_run" / "metadata"
                            if harm_folder is not None
                            else metadata_dir_override)
    metadata_dir = metadata_dir_override or default_metadata_dir
    # The only directory this script is allowed to create. Data/Stata is
    # deliberately not created here, because creating it would be a change to
    # the raw folder and this version changes nothing there.
    metadata_dir.mkdir(parents=True, exist_ok=True)

    skipped = skipped_subdirectories(original_dir) + skipped_subdirectories(stata_dir)

    summary: dict[str, Any] = {
        "survey_id": survey_dir.name,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "report_only": True,
        "raw_folder": str(raw_folder),
        # None when the survey has no *_A_GLD folder (added 2026-10-27).
        "harmonized_folder": str(harm_folder) if harm_folder else None,
        "original_dir": str(original_dir),
        "stata_dir": str(stata_dir),
        "skipped_subdirectories": skipped,
        # Counted only. The inventory, the gate and every comparison read
        # Data/Original and Data/Stata, so nothing below can reach this
        # folder, and it is not part of the counts or the status.
        "archived_data": archived_data(raw_folder),
        # Data/Original/Archive and Data/Stata/Archive, counted the same way.
        "folder_archives": folder_archives(raw_folder),
    }
    # The files that a waiver moved into the archive, with the reason
    # (added 2026-10-15). The key is absent when there is none, so the
    # report of a survey without one is the same as before.
    waived = waived_data_files(metadata_dir, raw_folder)
    if waived:
        summary["waived_data_files"] = waived

    decision = gate(original_dir, stata_dir)
    summary["gate"] = decision.message
    summary["situation"] = decision.situation
    summary["harmonization_can_begin"] = decision.harmonization_can_begin
    summary["stata_dta_present"] = decision.stata_dta_present

    if not decision.proceed:
        # Nothing was delivered. This is the one condition that stops the run.
        summary.update(
            {
                "status": "no_source_datasets",
                "counts": {
                    "names_total": 0,
                    "names_compared": 0,
                    "names_agreed": 0,
                    "names_disagreed": 0,
                    "names_not_checked": 0,
                    "names_nothing_to_compare": 0,
                    "conversions_needed": 0,
                    "formats_not_read": 0,
                    "names_with_a_format_not_read": 0,
                    "duplicate_file_groups": 0,
                },
                "rows": [],
                "names": [],
                "content_matches": [],
                "duplicate_files": [],
                "conversions_needed": [],
                "conversion_log": [],
            }
        )
        return summary

    records = inventory(original_dir, stata_dir)
    for record in records.values():
        route(record)

    cache = ProfileCache()
    merges = rescue_links(records, cache)

    manual_entries = load_manual_conversions(metadata_dir, default_metadata_dir)

    for key in sorted(records):
        process_stem(records[key], cache, manual_entries, raw_folder)

    # After routing and after the rescue merges, so a pair already reunited into
    # one row is not also reported as two files that happen to match.
    duplicates = duplicate_groups(records, cache)
    attach_duplicate_notes(records, duplicates)
    # After the duplicates, so a pair of identical bytes stays a duplicate
    # and is not also reported as a possible variant.
    variants = possible_variant_groups(records, cache, duplicates)
    attach_variant_notes(records, variants)

    opened = cache.opened()
    rows = [build_row(records[key], opened) for key in sorted(records)]
    counts = counts_of(records)
    counts["duplicate_file_groups"] = len(duplicates)
    if variants:
        # The count and the report field are absent when there is no group,
        # so a survey without one gets the same report as before.
        counts["possible_variant_groups"] = len(variants)

    # A disagreement is recorded and the run continues, so status describes what
    # was found rather than whether to stop.
    #
    # names_nothing_to_compare IS DELIBERATELY ABSENT. A lone .dta is the spec's
    # done case, and counting it here pinned every real folder at
    # completed_with_findings forever. See counts_of.
    # CHANGED (2026-10-27, check audit): the flagged part of a count does not
    # keep the state from OK (open_count). A disagreement that a person
    # settled, a format that no reader opens beside a .dta that reads, and a
    # lone source that no reader opens are flags. The owner: "checks flag,
    # never block".
    has_findings = bool(
        open_count(counts, "names_disagreed")
        or open_count(counts, "names_not_checked")
        or counts["conversions_needed"]
        # A format nobody could read is a finding even when a sibling format
        # agreed, and "success" over the top of one is the same lie the counts
        # used to tell. See counts_of.
        or open_count(counts, "formats_not_read")
        # One dataset delivered twice under two names is a finding: whoever
        # harmonizes next either processes it twice or silently picks one.
        or counts["duplicate_file_groups"]
        # The same holds for one dataset stored in two ways. Until a person
        # moves the alternates to Data/Stata/Archive, the status is not success,
        # so the data log is not clean and harmonization-prep stops.
        or counts.get("possible_variant_groups", 0)
    )
    status = "completed_with_findings" if has_findings else "success"

    # Written here rather than in main() because this is the only place holding
    # the cache, and the point of the file is that the numbers in it were
    # already computed. It goes in the metadata folder like everything else.
    (metadata_dir / "dataset_profiles.json").write_text(
        json.dumps(dataset_profiles_payload(cache), indent=2), encoding="utf-8"
    )

    summary.update(
        {
            "status": status,
            "counts": counts,
            "rows": [row.__dict__ for row in rows],
            "names": [name_summary(records[key]) for key in sorted(records)],
            "content_matches": [
                {"source_stem": a, "absorbed_stem": b, "matched_dta": c} for a, b, c in merges
            ],
            "duplicate_files": duplicates,
            "conversions_needed": [
                p for key in sorted(records) for p in records[key].conversion_needed
            ],
            "conversion_log": conversion_log_entries(records),
        }
    )
    # Added 2026-10-27 (check audit): the flags of every name, in the order
    # of the names. Names and short reasons only. The key is absent when
    # there is none, so the report of a survey without one is the same as
    # before.
    flags = [flag for key in sorted(records) for flag in records[key].flags]
    if flags:
        summary["flags"] = flags
    if variants:
        summary["possible_variant_groups"] = variants
    return summary


def copy_counts(survey_dir: Path) -> dict[str, int]:
    """The two counts of two copies of one dataset, with no report and no
    record: duplicate_file_groups and possible_variant_groups.

    Added 2026-10-28 (the stop for two copies). The courtesy check of
    harmonization-prep calls it when data-check ran again and left no
    record that the readiness rule can read: an unreadable data log, a
    crash or a timeout. These two counts are the stop of the rule that
    waits for the owner's decision.

    The steps are the steps of run_data_check that the two counts read: the
    gate, the inventory, duplicate_groups and possible_variant_groups. The
    routing, the rescue merges and the comparison of each name
    (process_stem) do not change the list of files or their names, sizes
    and digests, so they are left out. They are the slow part of the check.
    Nothing is written, and no data value is kept.

    CHANGED (2026-10-28, copy count limit): the courtesy check runs the
    count in a child process (main with --copy-counts) and stops the child
    when the time of data-check is used up. Before, the count ran in the
    process of prep with no time limit, also after a data-check timeout,
    and on large data it hashes the files of equal size and profiles the
    .dta files that look alike.
    """
    raw_folder, _harm = infer_folders(survey_dir, need_harmonized=False)
    original_dir = raw_folder / "Data" / "Original"
    stata_dir = raw_folder / "Data" / "Stata"
    if not gate(original_dir, stata_dir).proceed:
        return {"duplicate_file_groups": 0, "possible_variant_groups": 0}
    records = inventory(original_dir, stata_dir)
    cache = ProfileCache()
    duplicates = duplicate_groups(records, cache)
    variants = possible_variant_groups(records, cache, duplicates)
    return {"duplicate_file_groups": len(duplicates),
            "possible_variant_groups": len(variants)}


# ---------------------------------------------------------------------------
# Output: the same content three ways, per the repo convention, plus the
# conversion log and the saved profiles. Everything lands in
# <_A_GLD>/Work/ai_run/metadata/ and nothing is ever written into the raw _M
# folder.
# ---------------------------------------------------------------------------


# The author's four columns plus one he approved. Without `reasons` a
# disagreement is visible and not actionable, and `method` is what tells a
# reader whether an agreement came from identical bytes or from comparing six
# summary criteria.
CSV_FIELDS = ["filename", "extensions", "equivalence", "reasons", "method"]

# How many differences the reasons cell shows before it points at the JSON. A
# dataset with 134 columns and a bad conversion puts the mean, median, min and
# max of every differing column into one cell, thousands of characters wide,
# which is unreadable in a table and unreadable in a spreadsheet.
REASONS_SHOWN = 3


def cap_reasons(text: str) -> str:
    """Trim the reasons cell for the CSV, and NOWHERE ELSE.

    This function is called from write_csv and from nowhere else. An earlier
    version of this docstring claimed it trimmed the Markdown too, which was
    never true: write_markdown prints the reasons cell in full. If you ever want
    the Markdown trimmed as well, you have to call this from there, and think
    first about whether a reader of the readable report is better served by the
    whole list.

    This is a render-layer cap. data_check.json keeps the full list, because it
    is the machine-readable record and a truncated record is destroyed evidence.
    The pieces are split back out on the separators this file joined them with,
    ` | ` between reasons and `; ` inside a hard or weak section.
    """
    if not text:
        return text
    items = [piece for section in text.split(" | ") for piece in section.split("; ")]
    if len(items) <= REASONS_SHOWN:
        return text
    return (
        " | ".join(items[:REASONS_SHOWN])
        + f" | and {len(items) - REASONS_SHOWN} more, see data_check.json"
    )


def write_csv(path: Path, summary: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for row in summary.get("rows", []):
            values = {k: row.get(k, "") for k in CSV_FIELDS}
            values["reasons"] = cap_reasons(str(values.get("reasons", "")))
            writer.writerow(values)


SITUATION_TEXT = {
    "stata_only": "All data is in Data/Stata. It is already in Stata format and nothing needs converting.",
    "original_only": (
        "All data is in Data/Original and Data/Stata is empty. Every dataset still needs "
        "converting to a .dta of the same name. **Harmonization cannot begin until Data/Stata "
        "has a .dta.** This is outstanding work, not a fault in the data."
    ),
    "both": "Data sits in both Data/Original and Data/Stata, so the two folders are compared name by name.",
    "nothing_delivered": "Neither Data/Original nor Data/Stata holds any file. Nothing has been delivered yet.",
}

# What to say instead when Data/Stata holds files but not one .dta among them.
# The stata_only line above claims the data "is already in Stata format and
# nothing needs converting", and with one .sav and no .dta in Data/Stata that
# contradicted the table directly underneath it, which listed the conversion as
# outstanding. Which FOLDER a file sits in says nothing about its FORMAT.
SITUATION_TEXT_NO_DTA = {
    "stata_only": (
        "All files sit in Data/Stata and Data/Original is empty, but none of those files is a "
        ".dta. Harmonization reads .dta files, so these are still unconverted sources. "
        "**Harmonization cannot begin until Data/Stata has a .dta.**"
    ),
    "both": (
        "Data sits in both Data/Original and Data/Stata, so the two folders are compared name "
        "by name. No file in Data/Stata is a .dta, so **harmonization cannot begin until "
        "Data/Stata has a .dta.**"
    ),
}


def situation_text(summary: dict[str, Any]) -> str:
    """The sentence under the header, which must agree with the table below it."""
    situation = summary.get("situation", "")
    if not summary.get("harmonization_can_begin", False) and situation in SITUATION_TEXT_NO_DTA:
        return SITUATION_TEXT_NO_DTA[situation]
    return SITUATION_TEXT.get(situation, "")


def skipped_pointer(entry: dict[str, Any]) -> str:
    """". An archive folder belongs ..." for a misplaced archive.

    A skipped folder with another name that holds a folder named archive at
    any depth gets an instruction that names those folders, and the person
    moves their files to the Archive of the folder that holds the skipped
    folder, Data/Original/Archive or Data/Stata/Archive. The folder stays
    skipped and counted, and the status does not change. Any other folder
    gets "". Since 2026-10-02 an archive folder directly inside
    Data/Original or Data/Stata is a valid archive and
    skipped_subdirectories leaves it out, so only an entry written before
    that date can carry the name archive itself.

    CHANGED (2026-10-06, archive rule): the instruction said "Data/Archive".
    The owner, 2026-10-04: "It should not create the Archive in Data or Doc
    top folders".
    """
    if looks_like_archive(str(entry.get("name", ""))):
        return f". {ARCHIVE_POINTER}"
    inside = [str(path) for path in entry.get("archives_inside") or []]
    if not inside:
        return ""
    home = _skipped_archive_home(entry)
    if len(inside) == 1:
        return (f". It holds the archive folder {inside[0]}. {ARCHIVE_RULE} "
                f"Move the files of that folder to {home}.")
    return (f". It holds the archive folders {', '.join(inside)}. {ARCHIVE_RULE} "
            f"Move the files of those folders to {home}.")


def _skipped_archive_home(entry: dict[str, Any]) -> str:
    """The archive for the files of a skipped folder's misplaced archives.

    The skipped folder sits directly in Data/Original or Data/Stata, and
    its "folder" names the path. The answer is the Archive of that parent:
    Data/Original/Archive or Data/Stata/Archive. A parent with another name
    gives both places.
    """
    parent = Path(str(entry.get("folder", "")).replace("\\", "/")).parent.name
    for name in FOLDER_ARCHIVE_PARENTS:
        if parent.casefold() == name.casefold():
            return f"Data/{name}/{DATA_ARCHIVE_DIRNAME}"
    return "Data/Original/Archive or Data/Stata/Archive"


def _escape_cell(value: Any) -> str:
    # Reasons carry a pipe between their sections, and a raw pipe inside a
    # Markdown table cell silently splits the row into extra columns.
    return str(value).replace("|", "\\|")


def write_markdown(path: Path, summary: dict[str, Any]) -> None:
    counts = summary.get("counts", {})
    lines = [
        "# Data Check",
        "",
        "This check is report only. It converted nothing and changed nothing in the raw _M folder.",
        "",
        f"- Survey: `{summary['survey_id']}`",
        f"- Status: `{summary['status']}`",
        f"- Where the data sits: `{summary.get('situation', 'unknown')}`",
        f"- Harmonization can begin: "
        f"`{'yes' if summary.get('harmonization_can_begin') else 'no'}` "
        f"(a .dta in Data/Stata is what it opens)",
        "",
        situation_text(summary),
        "",
        "## Counts",
        "",
        "| Count | Dataset names |",
        "|---|---:|",
        f"| Names in total | {counts.get('names_total', 0)} |",
        f"| Compared against another format | {counts.get('names_compared', 0)} |",
        f"| Agreed | {counts.get('names_agreed', 0)} |",
        f"| Disagreed | {counts.get('names_disagreed', 0)} |",
        f"| Tried to check and could not | {counts.get('names_not_checked', 0)} |",
        f"| Nothing to compare against, only one file of that name | "
        f"{counts.get('names_nothing_to_compare', 0)} |",
        f"| Conversions outstanding | {counts.get('conversions_needed', 0)} |",
        f"| Names with at least one format nobody could read | "
        f"{counts.get('names_with_a_format_not_read', 0)} |",
        f"| Formats that could not be read | {counts.get('formats_not_read', 0)} |",
        f"| Files duplicated under another name | {counts.get('duplicate_file_groups', 0)} |",
    ]
    if counts.get("possible_variant_groups"):
        # Only when there is a group, so a survey without one gets the
        # same report as before.
        lines.append(f"| Groups of possible alternate representations | "
                     f"{counts['possible_variant_groups']} |")
    lines += [
        "",
        "A disagreement is recorded and the run continues. Which of two disagreeing files is "
        "the correct one is a separate decision and this check does not make it.",
        "",
        "\"Nothing to compare against\" is not a shortfall. A dataset delivered as a single "
        ".dta is already in the format harmonization reads, and there is no second copy to "
        "hold it against. It is counted apart from \"tried to check and could not\" because "
        "only the second is something to act on.",
        "",
        "The last three rows overlap the others on purpose. A name can be counted under Agreed "
        "and still have a format nobody could open, and the rows above them on their own would "
        "hide that.",
        "",
    ]
    # Added 2026-10-27 (check audit): the flags. A flag does not change the
    # status. The section is absent when there is no flag.
    flags = [str(flag) for flag in summary.get("flags") or []]
    if flags:
        lines += ["## Flags", "",
                  "These findings do not change the status, and "
                  "harmonization-prep goes on.", ""]
        lines += [f"- {_escape_cell(flag)}" for flag in flags]
        lines.append("")

    # One line per archive, and only when the folder exists, so a survey
    # without one gets the same report as before the archives were part of
    # the convention.
    for archived in [summary.get("archived_data"),
                     *(summary.get("folder_archives") or [])]:
        archive_line = archived_data_line(archived)
        if archive_line:
            lines.extend([archive_line, ""])
    waived = summary.get("waived_data_files") or []
    if waived:
        # Added 2026-10-15 (data waiver).
        lines.extend(["## Waived data files", "",
                      "A person waived each of these files in the readiness "
                      "chat, and the waiver moved it to the archive. This "
                      "check does not read them.", "",
                      *(f"- {line}" for line in waived), ""])

    skipped = summary.get("skipped_subdirectories", []) or []
    if skipped:
        lines.extend(
            [
                "## Subfolders that were not looked in",
                "",
                "This check reads the top level of Data/Original and Data/Stata and does not "
                "recurse, so a subfolder's contents are not in the inventory below. If real "
                "datasets are in one of these, move them up a level."
                + (f" {ARCHIVE_TABLE_NOTE}" if any(skipped_pointer(s) for s in skipped)
                   else ""),
                "",
                "| Subfolder | Files inside |",
                "|---|---:|",
            ]
        )
        lines.extend(
            f"| `{s['folder']}`{skipped_pointer(s)} | {s['file_count']} |" for s in skipped
        )
        lines.append("")

    lines.extend(
        [
            "## Review",
            "",
            "| Filename | Extensions | Equivalence | Reasons | Method |",
            "|---|---|---|---|---|",
        ]
    )
    for row in summary.get("rows", []):
        lines.append(
            f"| `{row['filename']}` | {_escape_cell(row['extensions'])} | "
            f"{_escape_cell(row['equivalence'])} | {_escape_cell(row['reasons'])} | "
            f"{row['method']} |"
        )
    lines.extend(
        [
            "",
            "Equivalence lists the formats that agree with each other. Method says how: "
            "`digest` means the files are identical byte for byte, `profile` means the six "
            "comparison criteria were measured and matched, `not_read` means no file was opened.",
            "",
        ]
    )

    variant_groups = summary.get("possible_variant_groups", []) or []
    if variant_groups:
        lines.extend([
            f"## {VARIANT_TITLE}",
            "",
            "These .dta files in Data/Stata have the same row and column counts, "
            "corresponding variable names, and mostly the same numeric summaries. "
            "They may be one dataset stored in different ways, such as codes against "
            "text labels. This is not a claim that the files are identical. No file "
            "was chosen, moved or changed.",
            "",
        ])
        for number, group in enumerate(variant_groups, 1):
            head, *rest = variant_group_lines(group, number)
            lines.extend([f"### {head}", ""])
            lines.extend(f"- {line}" if not line.startswith("  ") else f"  - {line.strip()}"
                         for line in rest)
            lines.append("")

    notes = [
        (name["filename"], note)
        for name in summary.get("names", [])
        for note in name.get("notes", [])
    ]
    if notes:
        lines.extend(["## Notes", ""])
        lines.extend(f"- `{name}`: {note}" for name, note in notes)
        lines.append("")

    conversions = summary.get("conversions_needed", [])
    if conversions:
        lines.extend(
            [
                "## Conversions outstanding",
                "",
                "These datasets have no .dta. This version reports them and does not convert them. "
                "See `conversion_log.md` for the file-by-file state.",
                "",
            ]
        )
        lines.extend(f"- `{p}`" for p in conversions)
        lines.append("")

    lines.extend(
        [
            "## Recording a conversion you did by hand",
            "",
            "Write `manual_conversions.json` in this folder naming the source, its sha256 and "
            "the .dta it produced. It appears as a note above, with the hash re-checked on "
            "every run so a note cannot outlive the file it describes.",
            "",
        ]
    )
    # Added 2026-10-27 (check audit): the decision entry (decisions_for). A
    # conversion record stays a note only. The section is there only when a
    # name has a disagreement, so the report of a survey with none stays the
    # same as before.
    if counts.get("names_disagreed"):
        lines.extend([
            "## Recording that the .dta is right",
            "",
            "A conversion record is a note only. It does not settle a disagreement. "
            "When a source disagrees with the .dta and the .dta is right, add one entry "
            "to `manual_conversions.json` for each source that disagrees. The entry names "
            "the .dta in `produced`, the source in `dta_is_right_over` and the sha256 of "
            "that source in `source_sha256`. Add `decided_by` and `decided_on` if you "
            "like. The check verifies the hash on every run, so the decision ends when "
            "the source changes. An entry that a tool wrote is never a decision.",
            "",
        ])

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_conversion_log(path: Path, summary: dict[str, Any]) -> None:
    """The two-column conversion log: filename, converted yes or no.

    Yes means a matching file exists in Data/Stata right now. See
    conversion_log_entries.
    """
    lines = [
        "# Conversion log",
        "",
        f"Survey `{summary['survey_id']}`. One line per non-.dta file found in Data/Original "
        "or Data/Stata. `yes` means a matching .dta exists in Data/Stata right now. This "
        "version converts nothing, so every `yes` here was somebody else's work.",
        "",
        "| Filename | Converted |",
        "|---|---|",
    ]
    entries = summary.get("conversion_log", []) or []
    if not entries:
        lines.append("| (no non-.dta files) | n/a |")
    else:
        lines.extend(f"| `{e['filename']}` | {e['converted']} |" for e in entries)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# The terminal report: the same findings as data_check.md, on the screen, in a
# table that never wraps. The words a cell cannot hold go into numbered
# footnotes under the table. The readiness ui layer draws it with rich on a
# terminal and plainly everywhere else; the words are the same in both.
# ---------------------------------------------------------------------------

READINESS_DIR = Path(__file__).resolve().parents[1] / "readiness"

# What the equivalence column says on the screen. The report keeps the full
# sentence; the screen keeps the column narrow. A format list and "none agree"
# are short already and pass through unchanged. "could not read" is decided
# per row in short_equivalence, because a row can be uncompared with every
# file read (an ambiguous sheet match).
EQUIVALENCE_SHORT = {
    "not compared, could not read": "not read",
    "not compared, only one file": "single file",
    "not compared, only one file of this name": "single file",
}

# Colour per run status, for the headline. A colour is emphasis only: plain
# mode prints the same word with no colour and loses nothing.
STATUS_STYLES = {
    "success": "green",
    "completed_with_findings": "yellow",
    "no_source_datasets": "red",
}

# What the headline SAYS. The status values are JSON keys, and
# "completed_with_findings" was the first coloured word of the whole run
# while doc-check printed REVIEW on the same run for the same idea. One
# ladder, OK / REVIEW / BLOCKED / NOT RUN, runs through every screen. The
# keys are untouched in data_check.json, where a machine reads them.
STATUS_WORDS = {
    "success": "OK",
    "completed_with_findings": "REVIEW",
    "no_source_datasets": "NOTHING DELIVERED",
}

# Methods that mean a file was never measured. Any other method on a
# not_checked comparison means the file was read and the comparison was
# what failed.
UNREAD_METHODS = {"not_read", "read_failed"}


def _ui():
    """The readiness ui module, or None when it cannot be imported.

    data_check.py runs on its own and under run_readiness.py, so it reaches
    the ui layer by path rather than as a package. Without it the report
    prints plainly through print().
    """
    try:
        if str(READINESS_DIR) not in sys.path:
            sys.path.insert(0, str(READINESS_DIR))
        import ui  # noqa: PLC0415

        return ui
    except Exception:
        return None


def _bare_extensions(value: str) -> list[str]:
    """The extensions in an equivalence value, in order, one per label.

    format_labels appends " (folder/name)" when two files share an
    extension; that suffix is dropped here.
    """
    out = []
    for label in value.split(","):
        ext = label.split(" (")[0].strip()
        if ext:
            out.append(ext)
    return out


def equivalence_style(value: str, extensions: str,
                      comparisons: list[dict[str, Any]] | None = None) -> str:
    """Green when every file on the row agrees, yellow when only some do,
    bold red when none do, dim when nothing was compared.

    The comparisons decide, not the extension words alone: a second copy
    of a format that disagreed shares its extension with the copy that
    agreed, so the extension sets alone would say green.
    """
    if value.startswith("not compared"):
        return "dim"
    if value == "none agree":
        return "bold red"
    if any(c.get("verdict") in {"disagrees", "not_checked"} for c in comparisons or []):
        return "yellow"
    agreeing = set(_bare_extensions(value))
    present = set(_bare_extensions(extensions))
    return "green" if agreeing >= present else "yellow"


def short_equivalence(value: str, comparisons: list[dict[str, Any]]) -> str:
    """The equivalence value as the screen shows it.

    A folder-labelled list such as ".dta (Original/x.dta), .dta (Stata/x.dta)"
    becomes ".dta x2". "not compared, could not read" becomes "not read" when
    the file to compare could not be opened or read; when it was read and
    the comparison itself could not settle, the screen says "not compared".
    """
    if value == "not compared, could not read":
        methods = {str(c.get("method", "")) for c in comparisons
                   if c.get("verdict") == "not_checked"}
        # No comparison at all: the one file of the name could not be read
        # (build_row, 2026-10-26).
        return ("not read" if not comparisons or (methods and methods <= UNREAD_METHODS)
                else "not compared")
    if value in EQUIVALENCE_SHORT:
        return EQUIVALENCE_SHORT[value]
    if value.startswith("not compared") or value == "none agree":
        return value
    counts: dict[str, int] = {}
    for ext in _bare_extensions(value):
        counts[ext] = counts.get(ext, 0) + 1
    return ", ".join(ext if n == 1 else f"{ext} x{n}" for ext, n in counts.items())


def _plain_code(code: str) -> str:
    """An error code as words: "reader_unavailable:pyreadstat" becomes
    "reader unavailable: pyreadstat". Text that already has spaces, such as
    an exception message, is returned as it is."""
    code = code.strip()
    if " " in code:
        return code
    head, sep, tail = code.partition(":")
    head = head.replace("_", " ")
    return f"{head}: {tail}" if sep and tail else head


def _hard_items(reason: str) -> list[str]:
    """The failed criteria out of a describe_failure string, in order."""
    for part in reason.split("|"):
        part = part.strip()
        if part.startswith("hard:"):
            return [x.strip() for x in part[len("hard:"):].split(";") if x.strip()]
    return []


def _comparison_sentence(comparison: dict[str, Any],
                         repeated: frozenset[str] = frozenset()) -> str:
    """One sentence about one file's comparison, or "" when there is nothing
    to say. The file is named first so the reader knows which one to open;
    when the row holds two files of that name, the folder is named too.
    A baseline-scope comparison is handled by _baseline_sentence."""
    file = str(comparison.get("file", ""))
    folder = str(comparison.get("folder", "") or "")
    shown = f"{folder}/{file}" if file in repeated and folder else file
    verdict = comparison.get("verdict", "")
    reason = str(comparison.get("reason", "") or "")
    if comparison.get("reason_is_about") == "baseline":
        return ""
    if verdict == "not_checked":
        identity_reasons = {
            "unverified_column_identity": "variable names differ, and their conversion mapping is unverified",
            "ambiguous_column_identity": "variable names have ambiguous matches; an observed conversion mapping is required",
            "lineage_profile_mismatch": "the saved profiles do not match the verified conversion record; rebuild the profiles",
        }
        identity_reason = reason.split("|", 1)[0].strip()
        if identity_reason in identity_reasons:
            return f"{shown} could not be checked: {identity_reasons[identity_reason]}."
        # The reason carries the file name too; it is not parsed back out,
        # because a name may hold a parenthesis. Only the code is read.
        if reason.startswith("unsupported_format:"):
            code = reason[len("unsupported_format:"):].split(" ", 1)[0].strip()
            if code == "none":
                return f"{shown} has no extension, so the check cannot open it."
            return f"{shown} is a format the check cannot open ({code})."
        if reason.startswith("unreadable:"):
            code = reason[len("unreadable:"):].strip()
            suffix = f"({file})"
            if code.endswith(suffix):
                code = code[:-len(suffix)].strip()
            return _unreadable_sentence(shown, code)
        m = re.match(r"([a-z_]+):\s*(.+)$", reason)
        if m:
            return (f"{shown} could not be checked: {m.group(1).replace('_', ' ')}, "
                    f"{m.group(2).rstrip('.')}.")
        return f"{shown} could not be checked ({reason.rstrip('.')})."
    if verdict == "disagrees":
        items = _hard_items(reason)
        if not items:
            return f"{shown}: {reason.rstrip('.')}."
        criteria = list(dict.fromkeys(item.split(":", 1)[0].strip() for item in items))
        first = items[0].replace(":", "", 1)
        if len(criteria) == 1:
            detail = first.split(" ", 1)[1] if " " in first else first
            if len(items) == 1:
                return f"{shown} disagrees on {criteria[0]}: {detail}."
            return (f"{shown} disagrees on {criteria[0]} ({len(items)} differences). "
                    f"First: {detail}.")
        return (f"{shown} disagrees on {len(criteria)} criteria "
                f"({', '.join(criteria)}). First: {first}.")
    noted = list(comparison.get("noted_did_not_fail", []) or [])
    if verdict == "agrees" and noted:
        # Measured, reported, and deliberately not failed. It still has to
        # be on the screen, marked as what it is.
        return f"{shown} agreed; noted, did not fail: {'; '.join(str(n) for n in noted)}."
    return ""


def _unreadable_sentence(shown: str, code: str) -> str:
    """One sentence about a file that the check opened and could not read.

    CHANGED (2026-10-26, semicolon CSV): a file that is not a table says so
    in words. "could not be read (content not tabular)" did not say what
    the file is. Other codes keep their words."""
    if code == "content_not_tabular":
        marks = ("a tab" if shown.lower().endswith((".tsv", ".tab"))
                 else "a comma, a semicolon or a tab")
        return (f"{shown} is not a table. Its first line does not split into "
                f"columns at {marks}.")
    return f"{shown} could not be read ({_plain_code(code)})."


def _baseline_sentence(comparisons: list[dict[str, Any]]) -> str:
    """One sentence for the comparisons that never ran because the file
    they were measured against could not be read. Said once, and about the
    comparison, because a byte-identical twin can still agree by digest on
    the same row."""
    skipped = [c for c in comparisons if c.get("reason_is_about") == "baseline"]
    if not skipped:
        return ""
    files = ", ".join(dict.fromkeys(str(c.get("file", "")) for c in skipped))
    reason = str(skipped[0].get("reason", "") or "")
    m = re.match(r"(.+?) could not be read \((.+)\)$", reason)
    if m:
        return (f"{files} could not be checked against {m.group(1)}: "
                f"{m.group(1)} could not be read ({_plain_code(m.group(2))}).")
    return f"{files} could not be checked: {reason}."


def _note_sentences(notes: list[str]) -> list[str]:
    """The notes a reader must see on the screen, as sentences.

    Four kinds reach the screen: a by-hand conversion, an attestation
    (valid or void, because the difference between an attested row and an
    unattested one is the point of the record), and a content match that
    put a file under another name. A note that only records something fine
    (a matched sheet, a predicted rename) stays in the report. Two kinds
    were added on 2026-10-26 (semicolon CSV): a lone file that could not
    be read, and a semicolon file whose decimal mark is not clear.
    """
    out: list[str] = []
    for note in notes:
        name, _, rest = note.partition(": ")
        if "needs doing by hand" in note:
            m = re.search(r"format (\S+) is one the Stata conversion step does not handle", note)
            ext = m.group(1) if m else "this format"
            if ext == "none":
                out.append("The Stata conversion step does not handle a file with no "
                           f"extension, so convert {name} by hand.")
            else:
                out.append(f"The Stata conversion step does not handle {ext}, so convert it by hand.")
        elif rest.startswith(("attestation void:", "attestation incomplete:",
                              "attested source missing", "human conversion attested")):
            out.append(f"{name}: {rest.rstrip('.')}.")
        elif note.startswith("content match:"):
            # The sentence starts with a file name, kept exactly as it is.
            out.append(note[len("content match:"):].strip() + ".")
        elif rest.startswith("unreadable:"):
            # The one file of a name, opened and not read (process_stem).
            out.append(_unreadable_sentence(name, rest[len("unreadable:"):].strip()))
        elif rest.startswith("decimal mark unclear:"):
            columns = rest[len("decimal mark unclear:"):].strip()
            out.append(f"{name} has numbers with a decimal comma and numbers with a "
                       f"decimal point. The check read these columns as text: {columns}.")
        elif (rest.startswith("the decision about ")
              or " that this .dta is right over " in rest):
            # Added 2026-10-27 (check audit): a decision that the .dta is
            # right (decisions_for), and a decision that does not count.
            # The person must see both, as with an attestation.
            out.append(f"{name}: {rest}")
    return out


def issue_notes(summary: dict[str, Any]) -> dict[str, str]:
    """One footnote per dataset name that has something to act on or know.

    Keyed by the row's filename. Built from the structured `names` entries,
    their notes, and the duplicate groups, never from the joined reasons
    column.
    """
    duplicates: dict[str, list[str]] = {}
    for group in summary.get("duplicate_files", []) or []:
        names = list(dict.fromkeys(entry["name"] for entry in group.get("files", [])))
        for name in names:
            duplicates[name] = [n for n in names if n != name]
    variants: dict[str, list[str]] = {}
    for group in summary.get("possible_variant_groups", []) or []:
        names = list(dict.fromkeys(entry["name"] for entry in group.get("files", [])))
        for name in names:
            variants[name] = [n for n in names if n != name]

    notes: dict[str, str] = {}
    for entry in summary.get("names", []) or []:
        sentences: list[str] = []
        entry_notes = [str(n) for n in entry.get("notes", []) or []]
        needed = [Path(str(p)).name for p in entry.get("conversion_needed", []) or []]
        if needed:
            ambiguous = [n for n in entry_notes if "content match ambiguous:" in n]
            if ambiguous:
                # The conversion probably exists already. Saying "convert"
                # here would make a third copy.
                for note in ambiguous:
                    text = note.split("content match ambiguous:", 1)[1].strip()
                    sentences.append(f"{text}. Decide which .dta is the conversion "
                                     "before converting again.")
            else:
                sentences.append(f"No .dta in Data/Stata. Conversion needed for {', '.join(needed)}.")
        elif entry.get("bucket") in {"C", "D"}:
            # Added 2026-10-27 (check audit): a lone source that no reader
            # opens is a flag, with no conversion (process_stem). The note
            # of the reader gives the reason when it has one, so the
            # general reason comes only when it has none.
            names = ", ".join(str(f.get("name", ""))
                              for f in entry.get("files", []) or [])
            why = ("" if _note_sentences(entry_notes)
                   else " No reader opens it as a table.")
            sentences.append(f"No .dta in Data/Stata. {names} is not "
                             f"converted.{why}")
        comparisons = entry.get("comparisons", []) or []
        baseline = _baseline_sentence(comparisons)
        if baseline:
            sentences.append(baseline)
        on_row = [str(f.get("name", "")) for f in entry.get("files", []) or []]
        repeated = frozenset(n for n in on_row if on_row.count(n) > 1)
        for comparison in comparisons:
            sentence = _comparison_sentence(comparison, repeated)
            if sentence:
                sentences.append(sentence)
        sentences.extend(_note_sentences(entry_notes))
        said: set[str] = set()
        for f in entry.get("files", []) or []:
            name = f.get("name", "")
            others = duplicates.get(name)
            if others and name not in said:
                said.add(name)
                times = "twice" if len(others) == 1 else f"{len(others) + 1} times"
                sentences.append(f"{name} holds the same bytes as {', '.join(others)}. "
                                 f"One dataset delivered {times}.")
        for f in entry.get("files", []) or []:
            name = f.get("name", "")
            others = variants.get(name)
            if others and f.get("folder") == "Stata":
                sentences.append(f"{name} may be an alternate representation of "
                                 f"{', '.join(others)}. See the possible alternate "
                                 "representations below.")
        if sentences:
            notes[entry["filename"]] = " ".join(sentences)
    return notes


def names_compared(counts: dict[str, Any]) -> int:
    """How many names actually had a second format to compare against.

    ``names_compared`` is derived when it is absent rather than assumed to
    be zero. A report written before that key existed, and any caller that
    passes only the headline counts, would otherwise be read as "nothing
    was compared" while sitting on three names that agreed.
    """
    compared = counts.get("names_compared")
    if compared is not None:
        return int(compared)
    return int(counts.get("names_agreed", 0)) + int(counts.get("names_disagreed", 0))


def compared_phrase(counts: dict[str, Any]) -> str:
    """How the comparison went, in words that stay true when there was
    nothing to compare.

    "0 agreed" reads as a failure, and it is not one when every dataset
    arrived as a single file. Nothing was compared, so nothing could
    agree. The per-dataset table already says "single file" on every row,
    and the verdict box below said "every dataset agrees"; only the tally
    between them contradicted both.

    ONE function, because the tally and the status board both say this and
    they must never say it differently.
    """
    if names_compared(counts):
        return f"{counts.get('names_agreed', 0)} agreed"
    alone = counts.get("names_nothing_to_compare", 0)
    if alone:
        return (f"{alone} single file{'' if alone == 1 else 's'}, "
                "nothing to compare")
    return "nothing to compare"


def counts_line(counts: dict[str, Any]) -> str:
    """The one-line tally. The two rarer counts appear only when non-zero,
    so the everyday line stays short.

    "disagreed" is dropped when nothing was compared, because a count that
    can only be zero is noise beside the reason it can only be zero.

    The parts add up to the total. They used to leave the single-file
    names out, so a reader of "5 names: 3 agreed, 1 disagreed" had to
    wonder what happened to the fifth.
    """
    parts = [compared_phrase(counts)]
    alone = counts.get("names_nothing_to_compare", 0)
    if names_compared(counts):
        parts.append(f"{counts.get('names_disagreed', 0)} disagreed")
        if alone:
            # Otherwise the parts do not add up to the total, and a reader
            # is left hunting for the name that went missing.
            parts.append(f"{alone} single file{'' if alone == 1 else 's'}")
    parts.append(f"{counts.get('names_not_checked', 0)} not checked")
    parts.append(f"{counts.get('conversions_needed', 0)} to convert")
    line = f"{counts.get('names_total', 0)} names: " + ", ".join(parts)
    extras = [
        (counts.get("formats_not_read", 0), "formats not read"),
        (counts.get("duplicate_file_groups", 0), "duplicate file groups"),
        (counts.get("possible_variant_groups", 0),
         "possible alternate representation group(s)"),
    ]
    for value, label in extras:
        if value:
            line += f", {value} {label}"
    return line


def history_lines(metadata_dir: Path, survey_dir: Path | None) -> list[str]:
    """What earlier runs already did, read from the data log.

    Only two things are worth the space, and both are things the disk
    cannot say. The first is a file the converter has now refused several
    times, because "why was this one never converted" is the question
    that comes up months later and nothing else can answer it. The second
    is a .dta the log says was made and the disk does not have.

    A dataset that is already converted needs no line here. The check
    compares the profiles and reports the pair as equivalent, which is
    the disk speaking for itself.
    """
    try:
        if str(READINESS_DIR) not in sys.path:
            sys.path.insert(0, str(READINESS_DIR))
        import runlog  # noqa: PLC0415

        history = runlog.History(metadata_dir, "data")
    except Exception:
        return []
    if not history:
        return []

    lines: list[str] = []
    refused: dict[str, list[str]] = {}
    for entry in history.entries:
        if entry.get("kind") == "not_converted":
            refused.setdefault(str(entry.get("file") or ""), []).append(
                str(entry.get("why") or "no reason recorded"))
    for name, whys in sorted(refused.items()):
        if len(whys) >= 2:
            lines.append(f"{name} was left unconverted on {len(whys)} earlier "
                         f"run(s): {whys[-1]}")

    if survey_dir:
        # The converter records the target relative to the raw *_M folder,
        # and the caller can pass either that folder or the survey container
        # that holds it. The check must look under both, because a file the
        # disk has must never be reported as missing.
        roots = [Path(survey_dir)]
        try:
            roots.extend(sorted(
                p for p in Path(survey_dir).iterdir()
                if p.is_dir() and p.name.endswith("_M")))
        except OSError:
            pass
        for entry in history.entries:
            target = entry.get("to")
            if entry.get("kind") == "converted_dataset" and target:
                if not any((root / str(target)).is_file() for root in roots):
                    lines.append(f"The log says {target} was made and it is not "
                                 "there now. It counts as missing, because the "
                                 "disk is right.")
    return lines


def variant_report(groups: list[dict[str, Any]], ui=None) -> None:
    """The possible-variant groups on the screen: files, evidence, measured
    differences and the next action. Prints nothing when there is none."""
    if not groups:
        return
    title = f"{VARIANT_TITLE} ({len(groups)} group{'' if len(groups) == 1 else 's'})"
    lines = ["This is not a claim that the files are identical. No file was "
             "chosen, moved or changed."]
    for number, group in enumerate(groups, 1):
        lines.extend(variant_group_lines(group, number))
    if ui:
        ui.styled(title, "bold yellow")
        for line in lines:
            ui.styled(f"  {line}", "yellow" if line.startswith("Next action") else "")
    else:
        print(title)
        for line in lines:
            print(f"  {line}")


REVIEW_COLUMNS = ["dataset", "formats", "equivalence", "issue"]


def review_cells(summary: dict[str, Any]) -> tuple[list[list[Any]], list[str]]:
    """The review table of the screen: (the cells, the numbered notes).

    One row for each dataset name, in the columns of REVIEW_COLUMNS. A
    cell is a text, or a (text, style) pair with a rich style. The issue
    cell of a row with a note says [n], and note n is item n - 1 of the
    notes. terminal_report draws the table, and so does the DATA block of
    harmonization-readiness (readiness_blocks.data_block, 2026-10-26).
    """
    notes = issue_notes(summary)
    entries = {e.get("filename"): e for e in summary.get("names", []) or []}
    ordered: list[str] = []
    cells: list[list[Any]] = []
    for row in summary.get("rows", []) or []:
        name = row.get("filename", "")
        mark = ""
        if name in notes:
            ordered.append(notes[name])
            mark = f"[{len(ordered)}]"
        equivalence = row.get("equivalence", "")
        extensions = row.get("extensions", "")
        comparisons = entries.get(name, {}).get("comparisons", []) or []
        cells.append([
            (name, "bold"),
            extensions,
            (short_equivalence(equivalence, comparisons),
             equivalence_style(equivalence, extensions, comparisons)),
            mark,
        ])
    return cells, ordered


def terminal_report(summary: dict[str, Any], metadata_dir: Path,
                    survey_dir: Path | None = None) -> None:
    """Print the findings to the screen.

    The layout is: the status line, the gate sentence, the tally, the table
    with one row per dataset name, the numbered footnotes, then the path of
    the full report. On a terminal the ui layer draws the table with rich;
    everywhere else the same words print plainly.
    """
    ui = _ui()
    status = summary.get("status", "")
    headline = (f"Data check for {summary.get('survey_id', '')}: "
                f"{STATUS_WORDS.get(status, status)}")
    if ui:
        ui.styled(headline, STATUS_STYLES.get(status, ""))
    else:
        print(headline)
    print(summary.get("gate", ""))

    rows = summary.get("rows", []) or []
    if rows:
        print(counts_line(summary.get("counts", {}) or {}))
        cells, ordered = review_cells(summary)
        columns = REVIEW_COLUMNS
        if ui:
            ui.flat_table(columns, cells, justify={"issue": "right"})
            if ordered:
                ui.footnotes(f"Issues ({len(ordered)})", ordered)
            else:
                ui.styled("No issues.", "green")
        else:
            _plain_rows(columns, cells)
            if ordered:
                print(f"Issues ({len(ordered)})")
                for i, note in enumerate(ordered, 1):
                    print(f"  [{i}] {' '.join(note.split())}")
            else:
                print("No issues.")

    variant_report(summary.get("possible_variant_groups", []) or [], ui)
    # Added 2026-10-27 (check audit): the flags, which do not change the
    # state. Each one wraps, and none is cut.
    flags = [str(flag) for flag in summary.get("flags") or []]
    if flags:
        if ui:
            ui.styled(f"Flags ({len(flags)}). They do not change the state.",
                      "yellow")
            for flag in flags:
                ui.styled(f"  {flag}", "")
        else:
            print(f"Flags ({len(flags)}). They do not change the state.")
            for flag in flags:
                print(f"  {flag}")

    for entry in summary.get("skipped_subdirectories", []) or []:
        print(f"Not looked in: {entry['folder']} ({entry['file_count']} file(s) inside)"
              f"{skipped_pointer(entry)}")
    for archived in [summary.get("archived_data"),
                     *(summary.get("folder_archives") or [])]:
        archive_line = archived_data_line(archived)
        if archive_line:
            print(archive_line)
    # Added 2026-10-15 (data waiver): the files that a waiver moved there.
    for line in summary.get("waived_data_files") or []:
        print(f"Waived: {line}")

    earlier = history_lines(metadata_dir, survey_dir)
    if earlier:
        if ui:
            ui.styled(f"Earlier runs ({len(earlier)})", "bold")
            for line in earlier:
                ui.styled(f"  {line}", "dim")
        else:
            print(f"Earlier runs ({len(earlier)})")
            for line in earlier:
                print(f"  {line}")
    print(f"See {metadata_dir / 'data_check.md'}")


def _cell_width(text: str) -> int:
    """The width of a string on the screen. A wide character takes two
    cells, and len() would misalign a column behind it."""
    try:
        from rich.cells import cell_len  # noqa: PLC0415

        return cell_len(text)
    except Exception:
        return len(text)


def _plain_rows(columns: list[str], cells: list[list[Any]]) -> None:
    """The table without the ui layer: aligned with spaces, one line per row."""
    texts = [[" ".join(str(c[0] if isinstance(c, tuple) else c).split()) for c in row]
             for row in cells]
    widths = [max(_cell_width(columns[i]), *(_cell_width(r[i]) for r in texts))
              for i in range(len(columns))]

    def pad(text: str, width: int, right: bool) -> str:
        gap = " " * (width - _cell_width(text))
        return gap + text if right else text + gap

    print()
    print("  " + "  ".join(pad(columns[i], widths[i], False) for i in range(len(columns))).rstrip())
    print("  " + "  ".join("-" * w for w in widths))
    for row in texts:
        line = "  ".join(pad(row[i], widths[i], columns[i] == "issue") for i in range(len(columns)))
        print("  " + line.rstrip())


# The counts that stop the state from OK. The run entry records each one
# that is above zero, and readiness_rule.DATA_STOP_WORDS says them in words.
RECORDED_STOPS = ("names_disagreed", "names_not_checked", "conversions_needed",
                  "duplicate_file_groups", "formats_not_read",
                  "possible_variant_groups")


def _record_run(metadata_dir: Path, summary: dict[str, Any]) -> None:
    """One line in the data log saying this run happened and what it found.

    A run is one entry, never one per dataset: the per-dataset detail is
    what data_check.md is for. The log answers "what happened, and when".
    """
    try:
        if str(READINESS_DIR) not in sys.path:
            sys.path.insert(0, str(READINESS_DIR))
        import runlog  # noqa: PLC0415

        counts = summary.get("counts", {}) or {}
        # The counts that keep the state from OK, by name, for the readiness
        # rule's reasons. RunLog drops a None value, so a clean run writes
        # an empty dict: the entry then still says that it found nothing.
        # CHANGED (2026-10-27, check audit): only the open part of a count
        # (open_count). The flags go into "flags" of the entry, so the
        # readiness record names them.
        stops = {key: open_count(counts, key) for key in RECORDED_STOPS
                 if isinstance(counts.get(key), int)
                 and open_count(counts, key) > 0}
        flags = [str(flag) for flag in summary.get("flags") or []]
        runlog.RunLog(metadata_dir, "data", summary.get("survey_id", "")).record(
            "run",
            check="Data check",
            state=STATUS_WORDS.get(summary.get("status", ""), summary.get("status")),
            files=counts.get("names_total"),
            agreed=counts.get("names_agreed"),
            disagreed=counts.get("names_disagreed"),
            to_convert=counts.get("conversions_needed"),
            stops=stops,
            flags=flags or None,
            can_begin=summary.get("harmonization_can_begin"),
        )
    except Exception:
        # A log that can stop the check is worse than no log.
        pass


# Exit codes. THESE TWO MUST STAY DIFFERENT. Both used to be 1, so a caller
# could not tell "the folder is empty, which is a real and expected answer" from
# "the check blew up and wrote nothing". The rescue-pass KeyError (see
# rescue_links) exited 1 with no CSV, no Markdown, no JSON and no conversion log,
# reading to a caller exactly like an empty folder.
EXIT_NOTHING_DELIVERED = 1  # deliberate: status == "no_source_datasets"
EXIT_RUN_FAILED = 2         # a bug in this check, nothing was written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path, help="Path to COUNTRY_YEAR_SURVEY folder")
    parser.add_argument(
        "--metadata-dir",
        type=Path,
        default=None,
        help="Write outputs here instead of <_A_GLD>/Work/ai_run/metadata",
    )
    # Added 2026-10-28 (copy count limit): the courtesy check of prep runs
    # copy_counts in this mode, in a child that it can stop at its time
    # limit (fresh_checks._copies_here).
    parser.add_argument(
        "--copy-counts",
        action="store_true",
        help="Print the two counts of two copies of one dataset as one JSON "
             "line and write nothing",
    )
    args = parser.parse_args()

    # A dataset name outside the console's code page must not end the run.
    # With errors="replace" such a character prints as "?" instead.
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(errors="replace")
        except Exception:
            pass

    survey_dir = args.survey_dir.resolve()
    # A caller sometimes hands over the master or harmonized folder itself.
    # The check searches for the *_M folder BELOW its root, so that root
    # would fail with a misleading "no raw folder" message. The parent is
    # the survey folder, so use it and say so.
    if _MASTER_OR_HARMONIZED.fullmatch(survey_dir.name):
        kind = ("harmonized" if survey_dir.name.endswith("_A_GLD")
                else "master")
        survey_dir = survey_dir.parent
        print(f"The given folder is the {kind} folder; using its parent "
              f"{survey_dir.name} as the survey folder.")
    if args.copy_counts:
        # The counts are the last line on stdout. A fault exits
        # EXIT_RUN_FAILED with the traceback on stderr, as a run does.
        try:
            counts = copy_counts(survey_dir)
        except Exception:
            import traceback  # noqa: PLC0415 - only needed on this path

            traceback.print_exc()
            raise SystemExit(EXIT_RUN_FAILED) from None
        print(json.dumps(counts))
        return
    override = args.metadata_dir.resolve() if args.metadata_dir else None
    # CHANGED (2026-10-27, check audit): the *_A_GLD folder is needed only
    # for the default report folder. With --metadata-dir it is optional.
    _, harm_folder = infer_folders(survey_dir,
                                   need_harmonized=override is None)
    metadata_dir = override or harm_folder / "Work" / "ai_run" / "metadata"

    try:
        summary = run_data_check(survey_dir, override)
    except Exception:
        # Say plainly that the RUN failed rather than letting a traceback and an
        # exit code shared with the empty-folder case imply a finding about the
        # data. The traceback still goes to stderr for whoever has to fix it.
        import traceback  # noqa: PLC0415 - only needed on this path

        traceback.print_exc()
        print(
            f"Data check for {survey_dir.name}: RUN FAILED. This is a fault in the check "
            "itself, not a finding about the data. No report was written, so nothing below "
            "should be read as a result.",
            file=sys.stderr,
        )
        raise SystemExit(EXIT_RUN_FAILED) from None

    write_csv(metadata_dir / "data_check.csv", summary)
    write_markdown(metadata_dir / "data_check.md", summary)
    write_conversion_log(metadata_dir / "conversion_log.md", summary)
    (metadata_dir / "data_check.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    _record_run(metadata_dir, summary)

    # The reports are on disk by now. A failure in the screen report is
    # reported and never changes the exit code, which is about the data.
    try:
        terminal_report(summary, metadata_dir, survey_dir)
    except Exception as exc:
        print(f"Reports written to {metadata_dir}. The screen summary failed: "
              f"{type(exc).__name__}: {exc}", file=sys.stderr)

    # Non-zero only when nothing was delivered. A disagreement, an unreadable
    # file and an outstanding conversion are all findings to report, and the run
    # completes so the reviewer gets the whole picture instead of the first
    # problem. A crash exits EXIT_RUN_FAILED above, never this code.
    if summary["status"] == "no_source_datasets":
        raise SystemExit(EXIT_NOTHING_DELIVERED)


if __name__ == "__main__":
    main()
