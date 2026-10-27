#!/usr/bin/env python3
"""Ensure a raw GLD survey folder has Stata inputs.

Every supported file in Data/Original is decided on its own. A source that
already has a corresponding .dta in Data/Stata is left alone; the rest are
written into a raw-folder conversion do-file and run through Stata, ONE PER
DATASET rather than one per file, because a dataset delivered as both a CSV and
an SPSS file has one conversion between them. See choose_conversion_sources.

THE TRIGGER USED TO BE ALL-OR-NOTHING AND IT COULD NOT SEE A GAP
----------------------------------------------------------------
The old rule was ``if not stata_before``: if Data/Stata held even one .dta the
script reported "already_stata_available" and converted nothing, whatever was
sitting unconverted next to it. It answered a question about the folder when the
question is about each dataset.

Measured over GLD/ with --dry-run, GEO_2018 and GEO_2019 each hold eight sources
in Data/Original of which seven correspond to a .dta and one, the
``GEO_LFS_YYYY_A_original.dta`` beside them, corresponds to nothing in
Data/Stata. The old trigger reported success on both folders and never mentioned
it. That is the failure mode: a report that says nothing is the same as a report
that says everything is fine.

WHY THE OBVIOUS PER-FILE FIX IS WORSE THAN THE BUG
--------------------------------------------------
"Convert every source whose ``<stem>.dta`` is missing" writes duplicates, and a
second copy of a dataset under a third name is harder to recover from than a
missing one. Real folders hold conversions saved under a name the source's stem
never predicts, and the per-file rule would convert every one of them again:

  GEO_2018   LFS_Demograpics.sav   (the office dropped the h)
             LFS_Demographics.dta  (the conversion, spelled correctly)
  GEO_2023   LFS_Geo_additional variables _main questionnaire, 2023.sav
             LFS_Geo_questions 15 -18_demographic questionnaire, 2023.sav
             saved by somebody as add_1.dta and add_2.dta. Nothing about those
             names connects them to their sources; only 58,398 x 27 and
             72,825 x 10 do.

So a source is only converted after three guards have failed to find its .dta:

  1. NAME, forgivingly. Both sides are reduced by stem_key, which casefolds and
     drops everything that is not alphanumeric, so "survey data.sav" and
     "survey_data.dta" are one dataset. stem_key is DEFINED in this file and
     data_check.py imports it from here, so the two scripts cannot group files
     differently. The direction is deliberate and nothing may ever flow the
     other way: this script has to keep working when the pandas stack that
     data_check.py needs is missing. An earlier version of this note said the
     function was duplicated here rather than imported, which described an
     arrangement that no longer exists.
  2. CONTENT, where names cannot reach. A source with the same row count and
     column count as an existing .dta that nothing else claims is treated as
     already converted. This is what rescues LFS_Demograpics.sav, whose name is
     one letter from its conversion, and add_1.dta / add_2.dta, whose names are
     connected to their sources by nothing at all.
  3. A POSSIBLE ALTERNATE REPRESENTATION, where the strict content guard
     fails. One dataset can arrive with raw codes in one file and with text
     labels or value labels in another. The strict comparison rejects that
     pair, and converting the source would add a third copy. So a source
     whose profile is a possible variant of an unmatched .dta (see
     compare_possible_variants in dataset_profile.py) is HELD BACK, and the
     note names every candidate .dta. This is a safety hold and not a claim
     that the files are identical. A person chooses the authoritative file
     and moves the others to the Archive of their own folder,
     Data/Original/Archive or Data/Stata/Archive.

When neither guard can run, because the source cannot be opened for a shape
comparison while unmatched .dta files are sitting in the folder, the source is
HELD BACK rather than converted, and the run says so per file. Holding back a
file loudly is recoverable. Writing a duplicate quietly is not. When the
profiler (pandas) cannot load, the third guard cannot run either, and this
same hold applies.

``--dry-run`` prints the whole plan and writes nothing at all, not the do-file,
not the metadata outputs, not even a directory. That is the way to check this
against a real survey folder before trusting it. The one exception is
``--plan-json``, which writes the plan itself to the path the caller asks
for, so a caller can see whether any conversion is needed without parsing
the printed text.

Every real run appends one record to ``conversion_history.json`` in the
metadata folder: when it ran, what it converted, and how it ended. The
history answers the question the plan cannot: not "is the .dta there now"
but "who made it, and when". run_readiness reads it to skip the conversion
question when the work is already done.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable

# The guard of household-heads.csv lives in Codes/readiness. The folder is on
# the path for this one import only. The guard uses the standard library
# only, so this script still works without the pandas stack.
sys.path.append(str(Path(__file__).resolve().parents[1] / "readiness"))
try:
    import household_guard  # noqa: E402
finally:
    sys.path.pop()


DEFAULT_STATA = "/Applications/Stata/StataMP.app/Contents/MacOS/stata-mp"
SUPPORTED_EXTENSIONS = {".sav", ".csv", ".tsv", ".tab", ".txt", ".xlsx", ".xls", ".dta"}
# .nesstar is listed here so a container sitting in Data/Original is NAMED in
# the report instead of being invisible to this step. It is deliberately not in
# SUPPORTED_EXTENSIONS: no Stata command imports one, so there is no line this
# script could write into the do-file. UNSUPPORTED_NOTES says what to run.
DATA_EXTENSIONS = SUPPORTED_EXTENSIONS | {".dat", ".por", ".nesstar"}
NESSTAR_EXTENSION = ".nesstar"

UNSUPPORTED_NOTES = {
    # Reached only when the nesstar-converter package is not installed:
    # with it installed, a container is planned and converted like any
    # other source, by Python instead of the do-file.
    ".nesstar": ("the Nesstar converter is not installed; run: pip install "
                 "\"nesstar-converter>=1.0.7,<2\", then run this step again"),
}
# CHANGED (2026-10-27, check audit): HELPER_TOKENS ("crosswalk", "lookup",
# "codelist", "code_list", "helper") is gone. A source whose name held one
# of these words was left out of the plan, data-check still counted it as
# a conversion needed, and only --force passed. A helper table is planned
# like any other source now. The owner's rule of 2026-10-08 is against
# word rules, and his words of 2026-10-26 are "checks flag, never block".
JUNK_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}

# Which source format carries the most information, best first. A .sav carries
# variable labels, value labels and declared types; a CSV carries none of those.
# Used here to pick the ONE source converted when a dataset arrives in several
# formats, see choose_conversion_sources. data_check.py imports this list rather
# than keeping a second copy, so the two never disagree about which source a
# conversion should start from.
RICHNESS_ORDER = [".sav", ".xlsx", ".xls", ".csv", ".tsv", ".tab", ".txt"]

# A .dta source is copied verbatim rather than imported, so nothing can be a
# more faithful starting point than it, and it sits ahead of everything
# RICHNESS_ORDER ranks. RICHNESS_ORDER itself deliberately has no .dta entry:
# data_check.py uses it only where there is no .dta to begin with.
_CONVERSION_PRIORITY = [".dta", *RICHNESS_ORDER]

# What was decided about one source file. These strings land in the `action`
# column of stata_input_preparation.csv.
#
# ACTION_NAME_MATCH keeps the old vocabulary's "already_stata_available" so a
# folder where every source is already converted reads exactly as it did before.
ACTION_CONVERT = "convert_to_stata"
ACTION_NAME_MATCH = "already_stata_available"
ACTION_CONTENT_MATCH = "already_stata_available_content_match"
ACTION_CONTENT_AMBIGUOUS = "already_stata_available_content_ambiguous"
ACTION_HELD_BACK = "held_back_unverifiable"
ACTION_UNSUPPORTED = "unsupported_manual_conversion"
# One dataset delivered in several formats. Every one of them would be written
# to the same `<stem>.dta`, so one is converted and the rest say so.
ACTION_SUPERSEDED = "not_converted_richer_format_used"
# A Nesstar container is converted by Python (the nesstar-converter package),
# not by the do-file: no Stata command can open one. It is still planned,
# asked about, run, and logged exactly like every other conversion.
ACTION_CONVERT_NESSTAR = "convert_nesstar"
ACTION_NESSTAR_ALREADY = "already_converted_from_nesstar"
# The third guard: the source may be an alternate representation of a .dta
# in Data/Stata, such as raw codes against text labels. It is a hold for a
# person, never a match. See possible_variant and _content_pass.
ACTION_POSSIBLE_VARIANT = "held_back_possible_dataset_variant"

# A skip is a source we are confident is already converted. An ambiguous match
# is not one of those, so it counts once, as held back.
_SKIP_ACTIONS = {ACTION_NAME_MATCH, ACTION_CONTENT_MATCH,
                 ACTION_NESSTAR_ALREADY}
_HELD_BACK_ACTIONS = {ACTION_HELD_BACK, ACTION_CONTENT_AMBIGUOUS,
                      ACTION_POSSIBLE_VARIANT}


@dataclass
class Decision:
    """One source file and what is going to happen to it."""

    source: Path
    action: str
    matched: Path | None = None   # the existing .dta this source corresponds to
    note: str = ""                # why, in words, naming the file it matched


def infer_folders(survey_dir: Path, *, need_harmonized: bool = True
                  ) -> tuple[Path, Path | None]:
    """(the raw *_M folder, the harmonized *_A_GLD folder or None).

    The checks read only the *_M folder. The *_A_GLD folder only gives the
    default place of the reports, <_A_GLD>/Work/ai_run/metadata. So a
    caller that names its own report folder (--metadata-dir) passes
    ``need_harmonized`` False, and a survey with no *_A_GLD folder gets
    None in its place.

    CHANGED (2026-10-27, check audit): a survey with no *_A_GLD folder
    stopped data-check and the converter, also when --metadata-dir named
    the report folder. The owner: "checks flag, never block".
    """
    raw_folders = sorted(p for p in survey_dir.iterdir() if p.is_dir() and p.name.endswith("_M"))
    harm_folders = sorted(p for p in survey_dir.iterdir() if p.is_dir() and p.name.endswith("_A_GLD"))
    if not raw_folders:
        raise SystemExit(f"No raw *_M folder found in {survey_dir}")
    if not harm_folders:
        if not need_harmonized:
            return raw_folders[-1], None
        raise SystemExit(f"No harmonized *_A_GLD folder found in {survey_dir}. "
                         "Give the report folder with --metadata-dir.")
    return raw_folders[-1], harm_folders[-1]


def list_data_files(folder: Path, extensions: set[str]) -> list[Path]:
    """The data files directly inside ``folder`` with one of ``extensions``.

    CHANGED (2026-10-03, guard round 2, verifier B1): the household list is
    left out, by its name or by its header line (household_guard). The
    guard reads the first line only. Before this change, a copy of the list
    in Data/Original (household-heads.csv, or data.csv with the header line)
    was planned and converted to a .dta, and the read tools of the readiness
    chat then returned its ids. Owner, 2026-10-03: "the household id should
    he stored somewhere but not in the output".

    CHANGED (2026-10-27, check audit): a file whose name held a helper word
    (crosswalk, lookup, codelist, code_list or helper) was left out. Such a
    file is listed now, like any other data file. The household guard
    stays."""
    if not folder.exists():
        return []
    return sorted(
        path
        for path in folder.iterdir()
        if path.is_file()
        and path.name not in JUNK_NAMES
        and not path.name.startswith("._")
        and path.suffix.lower() in extensions
        and not household_guard.refused(path, path.absolute())
    )


# ---------------------------------------------------------------------------
# First check: match by name
# Before converting anything we look for an existing .dta whose name, once
# simplified, is the same as the source's.
# ---------------------------------------------------------------------------

def stem_key(name: str) -> str:
    """Turn a file name into a simplified matching key, so the same dataset saved
    under slightly different names still lines up.

    We drop the file extension, lower-case everything, squeeze any run of spaces
    down to one, and then keep only letters and numbers, throwing away spaces,
    underscores, and punctuation. That
    makes "survey data.sav", "survey_data.dta" and "Survey-Data.dta" one dataset,
    and it is what GEO_2021 needs, where Data/Original holds both
    `2020-2022_LFS_New_ Standards.sav` and `2020-2022_LFS_New_Standards.sav`
    (note the space after `New_`) at the same byte size.

    It deliberately does NOT bridge a spelling difference: "lfsdemograpics" and
    "lfsdemographics" stay apart, because a rule loose enough to join them would
    also join genuinely different datasets. That pair is what the second check,
    matching by size, is for.
    """
    s = Path(name).stem.casefold().strip()
    s = " ".join(s.split())
    return "".join(ch for ch in s if ch.isalnum())


# ---------------------------------------------------------------------------
# Second check: match by size, for the names the first check cannot join
# When two files hold one dataset but their names are too different to match,
# we fall back to comparing how many rows and columns each has. This compares
# only those counts, not the variable names or the data itself.
# ---------------------------------------------------------------------------

def load_profiler() -> Callable[[Path], list[Any]] | None:
    """Load and return the profile_file helper that measures a dataset's size,
    or return None if it cannot be loaded.

    We import it here inside the function, wrapped in a try/except, because it
    depends on pandas and numpy, and this script must keep running on machines
    where those libraries are not installed. When it is missing, the size check
    cannot run, which does not make converting safe: see the held-back branch in
    plan_conversions for what happens instead.
    """
    try:
        from dataset_profile import profile_file  # noqa: PLC0415 - deliberate
    except Exception:
        return None
    return profile_file


def read_profiles(
    path: Path,
    cache: dict[Path, list[Any] | None],
    profiler: Callable[[Path], list[Any]] | None,
) -> list[Any] | None:
    """Every readable profile of one file, or None when none could be read.

    A list because one .xlsx workbook holds several datasets, one per sheet.
    The profiler loads each file once, keeps a few hundred bytes per column
    as a summary, and throws the loaded table away, so this stays affordable
    on a large file. Results are cached, because every unmatched source is
    compared against every leftover .dta.
    """
    if path in cache:
        return cache[path]
    profiles: list[Any] | None = None
    if profiler is not None:
        try:
            found = profiler(path)
        except Exception:
            found = []
        readable = [p for p in found if getattr(p, "read_ok", False)]
        profiles = readable or None
    cache[path] = profiles
    return profiles


def profiles_agree(source_profiles: list[Any], dta_profiles: list[Any]) -> bool:
    """Whether any profile of the source agrees with any profile of the .dta.

    "Agrees" is data-check's own six-criteria comparison, not a size check:
    row count, column count, the set of variable names, the character-length
    spread of text columns, the numeric summaries within tolerance, and the
    missing-value counts. Any pair agreeing is enough, because a workbook
    sheet is its own dataset and only one of them needs to be the .dta.
    """
    try:
        from dataset_profile import compare_profiles  # noqa: PLC0415
    except Exception:
        return False
    for source in source_profiles:
        for dta in dta_profiles:
            try:
                if compare_profiles(dta, source).verdict == "agrees":
                    return True
            except Exception:
                continue
    return False


def possible_variant(source_profiles: list[Any], dta_profiles: list[Any]) -> dict | None:
    """The possible-variant result of a source against one .dta, or None.

    The third guard. It runs only after the strict content guard found no
    match. Any readable profile pair that passes compare_possible_variants
    is enough. The import is lazy for the same reason as in profiles_agree:
    this script must run where pandas is missing. Without it, no candidate
    is found, and the held-back branch for an unreadable source applies.
    """
    try:
        from dataset_profile import compare_possible_variants  # noqa: PLC0415
    except Exception:
        return None
    for source in source_profiles:
        for dta in dta_profiles:
            try:
                result = compare_possible_variants(dta, source)
            except Exception:
                continue
            if result.get("is_possible_variant"):
                return result
    return None


def possible_variant_note(candidates: list[tuple[Path, dict]]) -> str:
    """The hold note: the candidates, the evidence, and what to do.

    The note names files and counts and the kinds of difference. It never
    holds a data value. A candidate exists only when dataset_profile loaded,
    so the import here cannot fail.
    """
    from dataset_profile import and_join, variant_difference_kinds  # noqa: PLC0415

    names = [dta.name for dta, _ in candidates]
    if len(names) == 1:
        parts = [f"Held back: this source may already be represented by {names[0]}."]
    else:
        parts = [f"Held back: this source may already be represented by any of "
                 f"{len(names)} .dta files: {and_join(names)}."]
    for dta, result in candidates:
        measures = result.get("measures", {})
        rows, columns = measures.get("rows", 0), measures.get("columns", 0)
        corresponding = measures.get("corresponding", 0)
        subject = "The files have" if len(names) == 1 else f"This source and {dta.name} have"
        if corresponding == columns:
            parts.append(f"{subject} the same {rows:,} rows and {columns:,} "
                         "corresponding variables.")
        else:
            parts.append(f"{subject} the same {rows:,} rows, and {corresponding:,} of "
                         f"{columns:,} variables correspond.")
        kinds = variant_difference_kinds(result.get("differences", []))
        if kinds:
            parts.append(f"These measurements differ: {and_join(kinds)}.")
    parts.append("Review the representations before conversion.")
    parts.append("This is a safety hold, not a claim that the files are identical.")
    return " ".join(parts)


def read_shapes(
    path: Path,
    cache: dict[Path, set[tuple[int, int]] | None],
    profiler: Callable[[Path], list[Any]] | None,
) -> set[tuple[int, int]] | None:
    """Read one file and report its size as a set of (row count, column count)
    pairs, or return None when the file cannot be read.

    This is what the size check relies on: a source that has the same number of
    rows and columns as an existing .dta is treated as already converted. Note
    it compares only those counts, never the variable names and never the
    values, so two unrelated datasets that happen to be the same size look
    identical here.

    We return a set rather than a single pair because one .xlsx workbook can
    hold several sheets, each its own small dataset, and if any one sheet matches
    the .dta's size that is evidence the workbook was already converted. Reading
    stays cheap because the profiler loads each file only once, keeps a few
    hundred bytes per column as a summary, and then throws the loaded table away,
    so even a 126 MB file is affordable. Results are cached because every
    unmatched source is compared against every leftover .dta.
    """
    if path in cache:
        return cache[path]
    shapes: set[tuple[int, int]] | None = None
    if profiler is not None:
        try:
            profiles = profiler(path)
        except Exception:
            profiles = []
        found = {
            (int(p.n_rows), int(p.n_cols))
            for p in profiles
            if getattr(p, "read_ok", False)
        }
        shapes = found or None
    cache[path] = shapes
    return shapes


def nesstar_available() -> bool:
    """Whether the Python Nesstar parser is importable on this machine."""
    import importlib.util  # noqa: PLC0415

    return importlib.util.find_spec("nesstar_converter") is not None


def nesstar_already_converted(metadata_dir: Path, source: Path,
                              survey_dir: Path) -> bool:
    """Whether THIS container's conversion is on record with outputs present.

    The converter's receipt (nesstar_conversion.json) binds the record to
    the container's sha256, so a corrected container voids it by itself.
    Recorded paths are workspace-relative and the workspace is the survey
    folder, which is what they are resolved against here. The receipt
    holds one conversion, the latest, so a survey with several containers
    re-asks about the older ones; the converter refuses to overwrite, so
    a stray yes there still cannot damage anything.
    """
    try:
        blob = json.loads((Path(metadata_dir) / "nesstar_conversion.json")
                          .read_text(encoding="utf-8"))
        record = blob.get("record") or {}
        recorded = str(record.get("source_sha256") or "")
        if not recorded:
            return False
        digest = sha256()
        with source.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
        if digest.hexdigest() != recorded:
            return False
        # The record calls its published files "datasets" (one .dta per
        # dataset inside the container), with workspace-relative paths.
        outputs = record.get("datasets") or []
        if not outputs:
            return False
        for item in outputs:
            target = Path(str(item.get("path") or ""))
            if not target.is_absolute():
                target = Path(survey_dir) / target
            if not target.is_file():
                return False
        return True
    except Exception:
        return False


def plan_nesstar(sources: list[Path], metadata_dir: Path,
                 survey_dir: Path) -> list[Decision]:
    """One decision per Nesstar container, like any other source."""
    decisions = []
    for source in sources:
        if nesstar_already_converted(metadata_dir, source, survey_dir):
            decisions.append(Decision(
                source=source, action=ACTION_NESSTAR_ALREADY,
                note="already converted from this container; the receipt "
                     "matches its hash and every recorded .dta is present"))
        else:
            decisions.append(Decision(
                source=source, action=ACTION_CONVERT_NESSTAR,
                note="converted with Python (nesstar-converter), not the "
                     "do-file; writes one .dta per dataset inside the "
                     "container"))
    return decisions


def plan_conversions(sources: list[Path], existing_dta: list[Path]) -> list[Decision]:
    """Decide, for each source file, whether its .dta already exists. This plans
    the work but converts nothing itself.

    Kept separate from main() so the decision can be inspected on its own, which
    is all --dry-run does.

    Both checks group files by dataset name rather than judging each file on its
    own, and this grouping is essential to getting the answer right. Files that
    reduce to one simplified name are one dataset delivered in several formats,
    and they all convert to the same ``<stem>.dta``. An earlier draft let the
    size check claim a .dta for the single source that matched it, and the
    sibling then found nothing left to match and converted:

        Data/Original/income.csv, income.sav      Data/Stata/add_9.dta
        -> income.csv content-matches add_9.dta, income.sav converts
        -> add_9.dta and a fresh income.dta, the same records twice

    So a match found for any member of a group settles the whole group.
    """
    decisions: dict[Path, Decision] = {}
    claimed: set[Path] = set()

    dta_by_key: dict[str, list[Path]] = {}
    for dta in existing_dta:
        dta_by_key.setdefault(stem_key(dta.name), []).append(dta)

    groups: dict[str, list[Path]] = {}
    for source in sources:
        groups.setdefault(stem_key(source.name), []).append(source)

    def settle(members: list[Path], action: str, matched: Path | None, note: str) -> None:
        for member in members:
            decisions[member] = Decision(member, action, matched, note)

    # --- guard 1: the name, casefolded and stripped of punctuation ----------
    pending: list[list[Path]] = []
    for key, members in groups.items():
        matches = dta_by_key.get(key, [])
        if matches:
            claimed.update(matches)
            settle(
                members, ACTION_NAME_MATCH, matches[0],
                f"name match: Data/Stata/{matches[0].name} already corresponds to this "
                f"source (matched ignoring case, punctuation and spacing)",
            )
        else:
            pending.append(members)

    if pending:
        unclaimed = [dta for dta in existing_dta if dta not in claimed]
        if not unclaimed:
            # Nothing in Data/Stata is unaccounted for, so there is no file a
            # conversion could duplicate. This is the path an empty Data/Stata
            # takes, and it opens no data file at all.
            for members in pending:
                settle(members, ACTION_CONVERT, None,
                       "no .dta in Data/Stata corresponds to this source")
        else:
            _content_pass(pending, unclaimed, settle)

    # Emit in the order the caller listed the sources, so the CSV, the Markdown
    # and the do-file all read in folder order.
    return [decisions[source] for source in sources]


def _content_pass(
    pending: list[list[Path]],
    unclaimed: list[Path],
    settle: Callable[[list[Path], str, Path | None, str], None],
) -> None:
    """The second and third checks for whether a source has already been
    converted. They run only on the sources whose names the first check could
    not match to a .dta. The third check, the possible-variant hold, runs only
    when the strict content check found no match; see possible_variant.

    It compares each leftover source against the .dta files in Data/Stata that
    no source has matched yet, using data-check's own six criteria: row count,
    column count, the set of variable names, the character-length spread of
    text columns, the numeric summaries within tolerance, and the
    missing-value counts. A source that agrees with exactly one leftover .dta
    on all six is treated as already converted under a name that does not
    match.

    This used to compare the SIZE only, the row count and the column count. It
    was cheap and it was too weak: two unrelated datasets of the same
    dimensions matched, so a real source could be called "already converted"
    and skipped, and no later step would catch it, because the two carry
    different names and never land on the same row of the data-check table.
    The profiles are already loaded to get the size, so the stronger check
    costs almost nothing.

    This step is only reached when there really are unmatched .dta files sitting
    in Data/Stata, which is what keeps it cheap: a folder whose Data/Stata is
    empty, or whose every .dta already has a source matched to it by name, never
    opens a data file.
    """
    profiler = load_profiler()
    cache: dict[Path, list[Any] | None] = {}

    for members in pending:
        source_profiles: list[Any] = []
        for member in members:
            source_profiles += read_profiles(member, cache, profiler) or []

        if not source_profiles:
            why = ("the profiler (pandas) is unavailable" if profiler is None
                   else "it could not be read")
            settle(
                members, ACTION_HELD_BACK, None,
                f"held back: {why}, so this source cannot be compared against the "
                f"{len(unclaimed)} unmatched .dta file(s) in Data/Stata "
                f"({', '.join(d.name for d in unclaimed)}). Converting it now could write "
                f"a second copy of data that is already there. Confirm by hand.",
            )
            continue

        matches = [
            dta for dta in unclaimed
            if profiles_agree(source_profiles, read_profiles(dta, cache, profiler) or [])
        ]

        if len(matches) == 1:
            unclaimed.remove(matches[0])
            settle(
                members, ACTION_CONTENT_MATCH, matches[0],
                f"content match: Data/Stata/{matches[0].name} holds the same data "
                f"(every comparison criterion agrees: row count, column count, "
                f"variable names, text lengths, numeric summaries and missing "
                f"counts) and no other source claims it, so this source is already "
                f"converted under a name that does not match",
            )
            continue

        if len(matches) > 1:
            # When a source agrees with two or more of the leftover .dta files,
            # we cannot tell which one is its conversion, and only a person can.
            # We refuse to convert here, because converting would add yet a
            # third copy of the same data, and a duplicate is the one mistake
            # that reading the folder cannot undo.
            settle(
                members, ACTION_CONTENT_AMBIGUOUS, None,
                f"held back: this source holds the same data as {len(matches)} unmatched "
                f".dta files ({', '.join(d.name for d in matches)}), so which one is its "
                f"conversion cannot be decided here. Not converted, to avoid a third copy.",
            )
            continue

        # The third guard. No .dta holds the same data under the six strict
        # criteria, but one or more may hold the same dataset stored another
        # way. Every candidate is named, and the source is held, because a
        # conversion here writes one more copy of the same records.
        candidates = []
        for dta in unclaimed:
            result = possible_variant(source_profiles, read_profiles(dta, cache, profiler) or [])
            if result is not None:
                candidates.append((dta, result))
        if candidates:
            settle(members, ACTION_POSSIBLE_VARIANT, None, possible_variant_note(candidates))
            continue

        unreadable = [dta for dta in unclaimed if not read_profiles(dta, cache, profiler)]
        if unreadable:
            settle(
                members, ACTION_HELD_BACK, None,
                f"held back: no unmatched .dta holds this source's data, but "
                f"{len(unreadable)} unmatched .dta file(s) could not be read "
                f"({', '.join(d.name for d in unreadable)}), so one of them may already be "
                f"this conversion. Confirm by hand.",
            )
            continue

        settle(
            members, ACTION_CONVERT, None,
            f"no .dta in Data/Stata corresponds to this source by name, and none of the "
            f"{len(unclaimed)} unmatched .dta file(s) holds its data",
        )


# ---------------------------------------------------------------------------
# One conversion per dataset NAME, not per source FILE
# ---------------------------------------------------------------------------

def choose_conversion_sources(decisions: list[Decision]) -> None:
    """Reduce each group of convertible sources to the single one to convert.

    When one dataset arrives in several formats whose names reduce to the same
    key, each of them would be saved to the very same file (income.dta, say), so
    only one may actually be converted. Emitting one conversion per source file
    therefore wrote two sources
    into one file and let the second overwrite the first, without a word about
    it. Fixture S2 holds income.csv and income.sav and produced:

        import delimited using ".../income.csv", varnames(1) clear
        save ".../income.dta", replace
        import spss using ".../income.sav", clear
        save ".../income.dta", replace

    which is the CSV converted, discarded, and replaced by the SPSS file. The
    surviving copy was decided by folder order rather than by anything about the
    data, and the run reported converting two datasets when it converted one.

    plan_conversions already reasons about a whole stem group jointly; this is
    the same grouping applied to the emission step. The survivor is the richest
    format, because converting the CSV when a .sav sits beside it throws variable
    and value labels away for nothing. The others keep their row in the CSV and
    their line in the printed plan, saying which file was used instead.

    This edits the decision records directly rather than returning new ones, and
    it only touches the ones that were set to be converted.
    """
    groups: dict[str, list[Decision]] = {}
    for decision in decisions:
        if decision.action == ACTION_CONVERT:
            groups.setdefault(stem_key(decision.source.name), []).append(decision)

    def rank(decision: Decision) -> tuple[int, str]:
        ext = decision.source.suffix.lower()
        order = (
            _CONVERSION_PRIORITY.index(ext)
            if ext in _CONVERSION_PRIORITY
            else len(_CONVERSION_PRIORITY)
        )
        return (order, decision.source.name)

    for members in groups.values():
        if len(members) < 2:
            continue
        chosen, *superseded = sorted(members, key=rank)
        others = ", ".join(d.source.name for d in superseded)
        chosen.note = (
            f"{chosen.note}. The same dataset was also delivered as {others}, and "
            f"converting every format would write the same records into Data/Stata more "
            f"than once, so this file was converted as the richest of them"
        ).lstrip(". ")
        for member in superseded:
            member.action = ACTION_SUPERSEDED
            member.note = (
                f"not converted, a richer format of the same dataset was used "
                f"({chosen.source.name} -> {chosen.source.stem}.dta). Converting this "
                f"file as well would put the same records into Data/Stata twice"
            )


# ---------------------------------------------------------------------------
# The do-file
# ---------------------------------------------------------------------------


def _label_prefix(stem: str) -> str:
    """A short Stata-safe prefix from the file stem, for label names.

    Ten characters leave room for import spss's own names inside
    Stata's 32-character limit.
    """
    clean = "".join(c for c in stem if c.isalnum())[:8] or "src"
    return f"L{clean}_"


_STATA_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,31}\Z")

# Character sequences a variable label cannot carry onto a do-file
# command line. The backquote and the dollar start a macro expansion,
# and the quote-apostrophe pair ends a compound-quoted string.
_LABEL_UNSAFE = ("`", "$", "\n", "\r", "\"'")

# import spss cuts every variable label at 80 bytes, in the middle of a
# multi-byte character when byte 80 falls inside one (measured in real
# Stata on 2026-09-24 with a 152-byte label whose curly apostrophe
# straddles byte 80: the imported label held 80 bytes of which the last
# two were a dangling partial character, and the saved .dta crashed a
# strict UTF-8 reader). This Mata walk runs after the import and trims
# every label back to its last whole character. ustrfix removes the
# dangling bytes. Mata lines carry no macro expansion, so any label
# content is safe here.
_LABEL_SCRUB_LINES = [
    "mata:",
    "for (__gld_i=1; __gld_i<=st_nvar(); __gld_i++) {",
    "    __gld_lab = st_varlabel(__gld_i)",
    '    __gld_fix = ustrfix(__gld_lab, "")',
    "    if (__gld_fix != __gld_lab) st_varlabel(__gld_i, __gld_fix)",
    "}",
    "end",
]


def _label_is_command_safe(name: str, label: str) -> bool:
    return bool(_STATA_NAME.fullmatch(name)) and not any(
        sequence in label for sequence in _LABEL_UNSAFE)


def sav_label_fix_lines(source: Path) -> list[str]:
    """Stata lines that keep every .sav variable label whole and valid.

    Two layers. The Mata scrub trims any label that import spss cut
    inside a character, so the saved .dta is always valid UTF-8. Then,
    for every source label longer than 80 bytes, an explicit command
    re-sets the label to its first 80 characters (label variable cuts
    at characters, measured in real Stata, so this form is always
    valid) and a label note stores the full original text. The full
    label comes from the .sav itself, because import spss has already
    cut it before any do-file line can read it.
    """
    lines = list(_LABEL_SCRUB_LINES)
    try:
        import pyreadstat  # noqa: PLC0415
        _, meta = pyreadstat.read_sav(str(source), metadataonly=True)
        labels = meta.column_names_to_labels or {}
        names = list(meta.column_names)
    except Exception:
        # The scrub above still keeps the file valid. The source labels
        # cannot be read here, so no label notes are written.
        return lines
    for name in names:
        label = labels.get(name)
        if not label or len(label.encode("utf-8")) <= 80:
            continue
        if not _label_is_command_safe(name, label):
            # The scrub keeps this label valid; the full text cannot be
            # written onto a command line without macro expansion.
            continue
        cut = label[:80]
        lines.append(f"capture confirm variable {name}")
        lines.append("if !_rc {")
        lines.append(f'    label variable {name} `"{cut}"\'')
        if len(label) > 80:
            lines.append(f"    notes {name}: {label}")
        lines.append("}")
    return lines


def repair_dta_variable_labels(target: Path) -> dict[str, Any]:
    """Rewrite the broken variable labels of one .dta, in place.

    A broken label holds bytes that are invalid UTF-8, the state a
    byte-limit cut leaves behind. The repair reads the exact label
    bytes through a latin-1 fallback (latin-1 maps every byte to one
    code point, so the round trip is byte-faithful), finds every label
    that fails a strict UTF-8 decode, and runs a small Stata do-file
    that re-sets only those labels to their safely cut form. Data
    values are never touched. On any obstacle this function raises
    ValueError with a sentence that names the file and the label.
    """
    import pyreadstat  # noqa: PLC0415
    try:
        _, meta = pyreadstat.read_dta(str(target), metadataonly=True,
                                      encoding="latin1")
    except Exception as exc:
        raise ValueError(f"cannot repair {target.name}: the fallback read "
                         f"failed: {exc}") from exc
    broken: dict[str, str] = {}
    for name, label in (meta.column_names_to_labels or {}).items():
        raw = (label or "").encode("latin-1", errors="replace")
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            broken[name] = raw.decode("utf-8", errors="ignore")[:80]
    if not broken:
        raise ValueError(f"cannot repair {target.name}: the strict read "
                         "failed but every variable label decodes as UTF-8")
    first = sorted(broken)[0]
    for name in sorted(broken):
        if not _label_is_command_safe(name, broken[name]):
            raise ValueError(f"cannot repair {target.name}: the repaired "
                             f"label of {name} is unsafe on a Stata command "
                             "line")
    if any(c in str(target) for c in ('"', "`", "$", "\n", "\r")):
        raise ValueError(f"cannot repair {target.name}: the file path cannot "
                         f"be quoted in a do-file; the label of {first} "
                         "stays cut inside a character")
    stata_exe = os.environ.get("STATA_EXE", DEFAULT_STATA)
    if not Path(stata_exe).is_file():
        raise ValueError(f"cannot repair {target.name}: no Stata at "
                         f"{stata_exe}; the label of {first} stays cut "
                         "inside a character")
    token = uuid.uuid4().hex[:12]
    dofile = target.parent / f"gld_label_repair_{token}.do"
    posix = str(target).replace(chr(92), "/")
    do_lines = ["version 16.0", "clear all", f'use "{posix}", clear']
    do_lines += [f'label variable {name} `"{broken[name]}"\''
                 for name in sorted(broken)]
    do_lines.append(f'save "{posix}", replace')
    dofile.write_text("\n".join(do_lines) + "\n", encoding="utf-8")
    try:
        result = subprocess.run(
            stata_batch_command(stata_exe, dofile.name),
            cwd=str(target.parent), text=True, capture_output=True)
    finally:
        dofile.unlink(missing_ok=True)
        (target.parent / f"{dofile.stem}.log").unlink(missing_ok=True)
    if result.returncode != 0:
        raise ValueError(f"cannot repair {target.name}: the Stata label "
                         f"rewrite exited {result.returncode}; the label of "
                         f"{first} stays cut inside a character")
    try:
        pyreadstat.read_dta(str(target), metadataonly=True)
    except Exception as exc:
        raise ValueError(f"cannot repair {target.name}: the strict re-read "
                         f"still fails after the label rewrite: {exc}"
                         ) from exc
    return {"count": len(broken), "names": sorted(broken)}


def apply_label_repair_outcome(status: str, name_lineage: list[dict]) -> str:
    """A verifier that cannot repair a broken label fails the run.

    The old behavior printed one quiet "names unverified" line and kept
    the success status. A .dta that crashes strict readers is not a
    success.
    """
    if any(item.get("label_repair_failed") for item in name_lineage):
        return "conversion_failed"
    return status


def stata_import_lines(source: Path, inventory: dict | None = None) -> list[str]:
    suffix = source.suffix.lower()
    raw_ref = f'`path_in_other\'/{source.name}'
    dta_ref = f'`path_in_stata\'/{source.stem}.dta'

    if suffix == ".sav":
        # import spss names every value-label set labels0, labels1, and
        # so on, the same names in every converted file. A later Stata
        # merge then lets the master's definitions override the using
        # file's sets of the same name, and variables show another
        # file's labels (measured on GEO 2024, 2026-09-24). Renaming
        # every set to a per-file name at conversion removes the
        # collision. The prefix comes from the file stem, Stata-safe
        # and short enough for the 32-character label-name limit.
        prefix = _label_prefix(source.stem)
        return [
            f'import spss using "{raw_ref}", clear',
            'foreach __gld_v of varlist _all {',
            '    local __gld_lab : value label `__gld_v\'',
            '    if "`__gld_lab\'" != "" ' + "{",
            '        capture label list ' + prefix + '`__gld_lab\'',
            '        if _rc {',
            '            label copy `__gld_lab\' ' + prefix
            + '`__gld_lab\'',
            '        }',
            '        label values `__gld_v\' ' + prefix + '`__gld_lab\'',
            '    }',
            '}',
            *sav_label_fix_lines(source),
            f'save "{dta_ref}", replace',
        ]
    if inventory and suffix in {".csv", ".tsv", ".tab", ".txt"}:
        # CHANGED (2026-10-26, semicolon CSV): the delimiter of the
        # inventory, a semicolon too, and the decimal comma when the
        # inventory chose it (name_lineage.decimal_selection).
        selection = inventory["source_selection"]
        delimiter = {"\t": "tab", ",": '","', ";": '";"'}[selection["delimiter"]]
        decimal = (" decimalseparator(,)" if selection.get("decimal") == ","
                   else "")
        return [f'import delimited using "{raw_ref}", delimiter({delimiter}) '
                f'varnames(1) case(lower){decimal} clear',
                'local __gld_encoding "`r(encoding)\'"',
                f'save "{dta_ref}", replace']
    if inventory and suffix in {".xlsx", ".xls"}:
        sheet = inventory["source_selection"]["sheet"]
        if any(c in sheet for c in ('"', '`', '$', '\n', '\r')):
            raise ValueError("Excel sheet name cannot be safely expressed in this fixed Stata import")
        return [f'import excel using "{raw_ref}", sheet("{sheet}") '
                'cellrange(A1) firstrow case(preserve) clear',
                f'save "{dta_ref}", replace']
    if suffix == ".csv":
        return [
            f'import delimited using "{raw_ref}", varnames(1) clear',
            f'save "{dta_ref}", replace',
        ]
    if suffix in {".tsv", ".tab"}:
        return [
            f'import delimited using "{raw_ref}", delimiter(tab) varnames(1) clear',
            f'save "{dta_ref}", replace',
        ]
    if suffix == ".txt":
        return [
            f'import delimited using "{raw_ref}", varnames(1) clear',
            f'save "{dta_ref}", replace',
        ]
    if suffix in {".xlsx", ".xls"}:
        return [
            f'import excel using "{raw_ref}", firstrow clear',
            f'save "{dta_ref}", replace',
        ]
    if suffix == ".dta":
        return [
            f'copy "{raw_ref}" "{dta_ref}", replace',
        ]
    return []


def _prepare_native_lineage(sources: list[Path], stata_dir: Path) -> dict[Path, dict]:
    from name_lineage import capture_source_inventory
    plans = {}
    for source in sources:
        token = uuid.uuid4().hex
        plan = {"token": token, "marker": stata_dir / f".gld-names-{token}.txt"}
        try:
            if any(c in str(source) for c in ('"', '`', '$', '\n', '\r')):
                raise ValueError("source path contains Stata macro or quote characters; literal-source lineage is unverified")
            plan["inventory"] = capture_source_inventory(source)
            # Validate controlled import options before emitting executable text.
            stata_import_lines(source, plan["inventory"])
        except Exception as exc:
            plan.pop("inventory", None)
            plan["error"] = f"{type(exc).__name__}: {exc}"
        plans[source] = plan
    return plans


def _observation_lines(source: Path, plan: dict) -> list[str]:
    marker = f'`path_in_stata\'/{plan["marker"].name}'
    # Headers never become code here. Stata supplies actual legal names after
    # import, and this unique token binds the completion record to this run.
    lines = []
    if source.suffix.lower() == ".dta":
        lines.append(f'use "`path_in_stata\'/{source.stem}.dta", clear')
    encoding = '`__gld_encoding\'' if source.suffix.lower() in {".csv", ".tsv", ".tab", ".txt"} else ""
    return lines + [
        f'file open __gld_names using "{marker}", write text replace',
        f'file write __gld_names "GLD_NAMES_V1" _n "{plan["token"]}" _n',
        'file write __gld_names "`c(stata_version)\'" _n "`c(version)\'" _n',
        f'file write __gld_names "{encoding}" _n',
        'unab __gld_vars : _all',
        'foreach __gld_var of local __gld_vars {',
        '    file write __gld_names "`__gld_var\'" _n',
        '}',
        'file close __gld_names',
    ]


def _finish_native_lineage(plans: dict[Path, dict], stata_dir: Path, returncode: int) -> list[dict]:
    from name_lineage import (LineageError, capture_source_inventory,
                              read_dta_metadata, write_name_lineage)
    reports = []
    for source, plan in plans.items():
        target = stata_dir / f"{source.stem}.dta"
        report = {"source": str(source), "target": str(target), "status": "unverified"}
        marker = plan["marker"]
        try:
            if "error" in plan:
                raise ValueError(plan["error"])
            if returncode != 0:
                raise ValueError("Stata invocation failed; no observed mapping was published")
            if not marker.is_file() or marker.is_symlink() or marker.stat().st_size > 8 * 1024 * 1024:
                raise ValueError("no bounded completion record from this Stata invocation")
            lines = marker.read_text(encoding="utf-8-sig").splitlines()
            if (len(lines) < 6 or lines[:2] != ["GLD_NAMES_V1", plan["token"]]
                    or not all(re.fullmatch(r"\d+(?:\.\d+)?", v.strip()) for v in lines[2:4])):
                raise ValueError("Stata completion record is malformed or belongs to another run")
            inventory = plan["inventory"]
            encoding_evidence = None
            if source.suffix.lower() in {".csv", ".tsv", ".tab", ".txt"}:
                if len(lines[4]) > 128:
                    raise ValueError("Stata reported an invalid text encoding")
                encoding = lines[4]
                encoding_evidence = "importer_reported"
                if not encoding:
                    # The version-16 importer does not return r(encoding).
                    # ASCII bytes are unambiguous; other text stays unverified
                    # instead of changing import behavior or guessing a codec.
                    with source.open("rb") as handle:
                        ascii_only = all(chunk.isascii() for chunk in iter(lambda: handle.read(1024 * 1024), b""))
                    if not ascii_only:
                        raise ValueError("Stata did not report the encoding of this non-ASCII text import; names remain unverified")
                    encoding, encoding_evidence = "ASCII", "source_bytes_ascii"
                observed_inventory = capture_source_inventory(source, encoding=encoding)
                if observed_inventory["fingerprint"] != inventory["fingerprint"]:
                    raise ValueError("source changed after its pre-conversion inventory")
                inventory = observed_inventory
            try:
                actual = read_dta_metadata(target)
            except LineageError as exc:
                if "UnicodeDecodeError" not in str(exc):
                    raise
                # The GEO 2024 fault: a label cut inside a character.
                # Repair it loudly or fail the conversion. The quiet
                # "names unverified" walk-on is gone.
                try:
                    report["label_repair"] = repair_dta_variable_labels(target)
                except ValueError as repair_exc:
                    report["label_repair_failed"] = str(repair_exc)
                    raise
                actual = read_dta_metadata(target)
            if actual["names"] != lines[5:] or len(actual["names"]) != len(inventory["names"]):
                raise ValueError("source, observed import and reopened DTA column inventories do not agree")
            if inventory["rows"] is None or actual["rows"] != inventory["rows"]:
                raise ValueError("source and reopened DTA row counts do not establish a whole-table import")
            columns = [{"source_ordinal": ordinal, "source_name": original, "target_name": final}
                       for ordinal, (original, final) in enumerate(zip(inventory["names"], actual["names"]), 1)]
            command = {".sav": "import spss", ".xlsx": "import excel", ".xls": "import excel",
                       ".dta": "copy"}.get(source.suffix.lower(), "import delimited")
            options = {**inventory["source_selection"], "syntax_version": lines[3].strip(),
                       "completion_token": plan["token"]}
            if encoding_evidence is not None:
                options.update(encoding_evidence=encoding_evidence, reported_encoding=lines[4] or None)
            options["case"] = "lower" if command == "import delimited" else "preserve"
            sidecar = write_name_lineage(target, source, columns=columns,
                importer={"name": f"Stata {command}", "version": lines[2].strip(), "options": options},
                source_selection=inventory["source_selection"], source_fingerprint=inventory["fingerprint"])
            report.update(status="verified", sidecar=str(sidecar), column_count=len(columns),
                          renamed_count=sum(c["source_name"] != c["target_name"] for c in columns))
        except Exception as exc:
            report["reason"] = str(exc)
        finally:
            marker.unlink(missing_ok=True)
        reports.append(report)
    return reports


def write_conversion_dofile(raw_folder: Path, sources: list[Path],
                           lineage_plans: dict[Path, dict] | None = None) -> Path:
    programs_dir = raw_folder / "Programs"
    programs_dir.mkdir(parents=True, exist_ok=True)
    dofile = programs_dir / f"{raw_folder.name}_raw_to_stata.do"
    original_dir = raw_folder / "Data" / "Original"
    stata_dir = raw_folder / "Data" / "Stata"

    lines = [
        "version 16.0",
        "clear all",
        "set more off",
        "set varabbrev off",
        "* Final verified name sidecars are published by ensure_stata_inputs.py after this do-file exits.",
        "* A manual do-file run alone does not publish a verified source-to-output mapping.",
        "",
        f'local path_in_other "{str(original_dir).replace(chr(92), "/")}"',
        f'local path_in_stata "{str(stata_dir).replace(chr(92), "/")}"',
        "",
        'capture mkdir "`path_in_stata\'"',
        "",
    ]
    for source in sources:
        plan = (lineage_plans or {}).get(source, {})
        lines.extend(
            [
                f'display as text "Converting {source.name}"',
                *stata_import_lines(source, plan.get("inventory")),
                *(_observation_lines(source, plan) if plan.get("inventory") else []),
                "",
            ]
        )
    dofile.write_text("\n".join(lines), encoding="utf-8")
    return dofile


# ---------------------------------------------------------------------------
# Outputs
# ---------------------------------------------------------------------------

def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "source_file",
        "source_format",
        "expected_stata_file",
        "action",
        "matched_stata_file",
        "note",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_markdown(path: Path, summary: dict[str, Any], rows: list[dict[str, str]]) -> None:
    lines = [
        "# Stata Input Preparation",
        "",
        f"- Survey: `{summary['survey_id']}`",
        f"- Status: `{summary['status']}`",
        f"- Stata files before: `{summary['stata_files_before']}`",
        f"- Stata files after: `{summary['stata_files_after']}`",
        f"- Sources converted: `{summary['converted_count']}`",
        f"- Sources already converted: `{summary['skipped_count']}`",
        f"- Sources held back for review: `{summary['held_back_count']}`",
        f"- Sources not converted because a richer format of the same dataset was: "
        f"`{summary.get('superseded_count', 0)}`",
        f"- Conversion do-file: `{summary.get('conversion_dofile', '')}`",
        "",
        "| Source file | Format | Expected Stata file | Action | Matched existing file |",
        "|---|---:|---|---|---|",
    ]
    for row in rows:
        matched = Path(row["matched_stata_file"]).name if row["matched_stata_file"] else ""
        lines.append(
            f"| `{Path(row['source_file']).name}` | `{row['source_format']}` | "
            f"`{Path(row['expected_stata_file']).name}` | `{row['action']}` | `{matched}` |"
        )

    notes = [row for row in rows if row["note"]]
    if notes:
        lines.extend(["", "## Why", ""])
        lines.extend(f"- `{Path(row['source_file']).name}`: {row['note']}" for row in notes)
    if summary.get("name_lineage"):
        lines.extend(["", "## Observed variable names", "",
                      "Verified sidecars contain every source column and actual output name, including unchanged names. "
                      "They bind names to file hashes; they do not prove value equivalence.", ""])
        for item in summary["name_lineage"]:
            detail = (f"{item['column_count']} columns recorded in `{item['sidecar']}`"
                      if item["status"] == "verified" else item["reason"])
            lines.append(f"- `{Path(item['source']).name}` — {item['status']}: {detail}")
        repairs = [item["label_repair"] for item in summary["name_lineage"]
                   if item.get("label_repair")]
        failures = [item["label_repair_failed"]
                    for item in summary["name_lineage"]
                    if item.get("label_repair_failed")]
        if repairs or failures:
            lines.extend(["", "## Label repairs", ""])
            for number, repair in enumerate(repairs, 1):
                lines.append(
                    f"{number}. repaired {repair['count']} broken variable "
                    "label(s): " + ", ".join(repair["names"]))
            for number, sentence in enumerate(failures, len(repairs) + 1):
                lines.append(f"{number}. FAILED: {sentence}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


HISTORY_NAME = "conversion_history.json"
HISTORY_MAX_RUNS = 200


def _record_conversions(metadata_dir: Path, summary: dict[str, Any],
                        decisions: list[Decision], converted: list[Path],
                        stata_dir: Path,
                        unsupported: list[Path] | None = None) -> None:
    """One data-log entry per file this run actually converted, and one per
    file it deliberately did not.

    A refusal is worth as much as an action here. Next month the question
    is not "what was converted" but "why was this one never converted",
    and only the log can still answer it.
    """
    try:
        readiness = Path(__file__).resolve().parents[1] / "readiness"
        if str(readiness) not in sys.path:
            sys.path.insert(0, str(readiness))
        import runlog  # noqa: PLC0415

        log = runlog.RunLog(metadata_dir, "data", summary.get("survey_id", ""))
        root = Path(stata_dir).resolve().parents[1]
        done = {p.name for p in converted}
        returncode = summary.get("returncode")
        if returncode not in (0, None):
            # The do-file was written and Stata ran and failed. Without
            # this entry the attempt is invisible: converted_dataset is
            # gated on a clean exit, so a failed run left no data-log
            # trace at all for the files it tried.
            log.record("conversion_failed", outcome="failed",
                       returncode=returncode,
                       files=len(converted) or None,
                       dofile=summary.get("conversion_dofile"))
        for decision in decisions:
            if decision.source.name in done and returncode == 0:
                target = stata_dir / f"{decision.source.stem}.dta"
                log.record("converted_dataset", **{
                    "from": runlog.within(decision.source, root),
                    "to": runlog.within(target, root),
                    "target_exists": target.exists()})
            elif decision.action in (_HELD_BACK_ACTIONS
                                     | {ACTION_UNSUPPORTED, ACTION_SUPERSEDED}):
                # A deliberate refusal is worth as much as an action.
                # SUPERSEDED was the one refusal this loop used to skip.
                log.record("not_converted", outcome="skipped",
                           file=runlog.within(decision.source, root),
                           why=decision.note)
        for source in unsupported or []:
            # These never enter the decisions list because no plan can be
            # made for them, and "why was this one never converted" is
            # exactly the question only the log can answer next month.
            log.record("not_converted", outcome="skipped",
                       file=runlog.within(source, root),
                       why=UNSUPPORTED_NOTES.get(
                           source.suffix.lower(),
                           "unsupported format; convert it by hand"))
        for entry in summary.get("nesstar_converted") or []:
            # The Python conversions, logged with the same kind as the
            # do-file's: the log reader asks WHAT was converted, and the
            # converter field answers how.
            log.record("converted_dataset", **{
                "from": runlog.within(entry.get("from"), root),
                "to": entry.get("to"),
                "converter": "nesstar",
                "target_exists": True})
        for why in summary.get("nesstar_errors") or []:
            log.record("conversion_failed", outcome="failed",
                       converter="nesstar", why=why)
        for item in summary.get("nesstar_held") or []:
            log.record("not_converted", outcome="skipped",
                       file=item.get("file"),
                       why=(f"{item.get('why')}; a person decides: "
                            "convert_nesstar_to_dta with overwrite=true "
                            "in the readiness chat backs the old .dta up "
                            "and replaces them"))
    except Exception:
        pass


def append_conversion_history(metadata_dir: Path, summary: dict[str, Any],
                              converted: list[Path], stata_dir: Path) -> Path:
    """Append one record for this real run to the conversion history.

    The history answers the question the plan cannot: not "is the .dta
    there now" but "when was it made, and by what". run_readiness reads it
    so a person who already typed yes once does not get the conversion
    question again on the next run.
    """
    path = metadata_dir / HISTORY_NAME
    try:
        runs = list(json.loads(path.read_text(encoding="utf-8")).get("runs", []))
    except (OSError, ValueError):
        runs = []
    entry: dict[str, Any] = {
        "at_utc": summary["created_at_utc"],
        "status": summary["status"],
        "returncode": summary["returncode"],
        "converted": [],
        "already_present_count": summary["skipped_count"],
        "held_back_count": summary["held_back_count"],
    }
    for source in converted:
        target = stata_dir / f"{source.stem}.dta"
        record: dict[str, Any] = {
            "source": str(source),
            "target": str(target),
            "target_exists": target.exists(),
        }
        if record["target_exists"]:
            stat = target.stat()
            record["target_size_bytes"] = stat.st_size
            record["target_mtime_utc"] = datetime.fromtimestamp(
                stat.st_mtime, timezone.utc).isoformat()
        entry["converted"].append(record)
    label_repairs = [
        {"target": item.get("target"), "count": item["label_repair"]["count"],
         "names": item["label_repair"]["names"]}
        for item in summary.get("name_lineage") or []
        if item.get("label_repair")]
    if label_repairs:
        entry["label_repairs"] = label_repairs
    runs.append(entry)
    path.write_text(
        json.dumps({"runs": runs[-HISTORY_MAX_RUNS:]}, indent=2),
        encoding="utf-8")
    return path


def decision_rows(decisions: list[Decision], stata_dir: Path) -> list[dict[str, str]]:
    """One CSV row per source.

    `expected_stata_file` means "the .dta this source corresponds to". When a
    guard found that file it is the real one, so a content match reports
    `add_1.dta` rather than a path that will never exist. Otherwise it is where
    the conversion would land.
    """
    return [
        {
            "source_file": str(d.source),
            "source_format": d.source.suffix.lower().lstrip("."),
            "expected_stata_file": str(d.matched or stata_dir / f"{d.source.stem}.dta"),
            "action": d.action,
            "matched_stata_file": str(d.matched) if d.matched else "",
            "note": d.note,
        }
        for d in decisions
    ]


def print_plan(decisions: list[Decision], unsupported: list[Path]) -> None:
    """One line per source, naming the file a skip matched.

    A skip that does not name what it matched is indistinguishable from the bug
    this script used to have, so the match is always in the line.
    """
    for d in decisions:
        verb = {
            ACTION_CONVERT: "convert  ",
            ACTION_CONVERT_NESSTAR: "convert  ",
            ACTION_NESSTAR_ALREADY: "skip     ",
            ACTION_NAME_MATCH: "skip     ",
            ACTION_CONTENT_MATCH: "skip     ",
            ACTION_CONTENT_AMBIGUOUS: "hold back",
            ACTION_HELD_BACK: "hold back",
            ACTION_POSSIBLE_VARIANT: "hold back",
            ACTION_SUPERSEDED: "supersede",
        }.get(d.action, d.action)
        print(f"  {verb}  {d.source.name}: {d.note}")
    for source in unsupported:
        print(f"  manual     {source.name}: no generic conversion exists for this format")


# ---------------------------------------------------------------------------

def stata_batch_command(stata_exe: str, *do_args: str,
                        platform: str | None = None) -> list[str]:
    """The command line for a Stata batch run of a do-file.

    Windows /e exits by itself when the do-file ends. Windows /b stops on a
    confirmation dialog, so the pipeline waits until a person clicks OK.
    Other platforms use -b. Codes/readiness/stata_exec.py applies the same
    rule; the copy here keeps this module standalone.
    """
    flag = "/e" if (platform or os.name) == "nt" else "-b"
    return [stata_exe, flag, "do", *do_args]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path, help="Path to COUNTRY_YEAR_SURVEY folder")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would be converted and what would be skipped, then stop. "
             "Writes nothing: no do-file, no metadata outputs, no directories. "
             "--plan-json is the one exception.",
    )
    parser.add_argument(
        "--metadata-dir", type=Path, default=None,
        help="Where the reports and the conversion history go. Default: "
             "<harmonized>/Work/ai_run/metadata.",
    )
    parser.add_argument(
        "--plan-json", type=Path, default=None,
        help="Also write the decision plan as JSON to this path. Works with "
             "--dry-run; a caller reads it to see whether any conversion is "
             "needed at all.",
    )
    # CHANGED (2026-10-02, screens build): harmonization-readiness asks
    # one question for each file that needs converting (owner, 2026-10-02:
    # "it should ask, would you like to convert income.csv to Stata?"), so
    # a run can convert the files of its yes answers only.
    parser.add_argument(
        "--only", action="append", default=None, metavar="NAME",
        help="Convert only the source file of this name in Data/Original. "
             "Repeat it for more files. The plan JSON still lists every "
             "file that needs converting.",
    )
    args = parser.parse_args()

    survey_dir = args.survey_dir.resolve()
    # CHANGED (2026-10-27, check audit): with --metadata-dir, a survey with
    # no *_A_GLD folder is converted too. The step reads only the _M folder.
    raw_folder, harm_folder = infer_folders(
        survey_dir, need_harmonized=args.metadata_dir is None)
    original_dir = raw_folder / "Data" / "Original"
    stata_dir = raw_folder / "Data" / "Stata"
    metadata_dir = (args.metadata_dir.resolve() if args.metadata_dir
                    else harm_folder / "Work" / "ai_run" / "metadata")
    if not args.dry_run:
        stata_dir.mkdir(parents=True, exist_ok=True)
        metadata_dir.mkdir(parents=True, exist_ok=True)

    stata_before = list_data_files(stata_dir, {".dta"})
    all_sources = list_data_files(original_dir, DATA_EXTENSIONS)
    supported_sources = [path for path in all_sources if path.suffix.lower() in SUPPORTED_EXTENSIONS]
    nesstar_sources = [path for path in all_sources
                       if path.suffix.lower() == NESSTAR_EXTENSION]
    unsupported_sources = [path for path in all_sources
                           if path.suffix.lower() not in SUPPORTED_EXTENSIONS
                           and path.suffix.lower() != NESSTAR_EXTENSION]
    if nesstar_sources and not nesstar_available():
        # Never plan what cannot happen. Without the parser the containers
        # go the old unsupported route, whose note names the pip install.
        unsupported_sources += nesstar_sources
        nesstar_sources = []

    decisions = plan_conversions(supported_sources, stata_before)
    # One conversion per dataset name, not per source file. See
    # choose_conversion_sources: the do-file's target is `<stem>.dta`, so this
    # is what stops one dataset's CSV and SPSS copies both being converted.
    choose_conversion_sources(decisions)
    # Nesstar joins AFTER the stem dedup: a container holds several datasets
    # and no other format ever delivers the same one.
    decisions.extend(plan_nesstar(nesstar_sources, metadata_dir, survey_dir))
    to_convert = [d.source for d in decisions if d.action == ACTION_CONVERT]
    nesstar_to_convert = [d.source for d in decisions
                          if d.action == ACTION_CONVERT_NESSTAR]
    skipped = [d for d in decisions if d.action in _SKIP_ACTIONS]
    held_back = [d for d in decisions if d.action in _HELD_BACK_ACTIONS]
    superseded = [d for d in decisions if d.action == ACTION_SUPERSEDED]

    # The status a run would end with, before anything executes. The same
    # value serves the dry run, the plan JSON, and the real run, which only
    # replaces it on a Stata failure, so the three can never disagree.
    if not supported_sources and not nesstar_sources:
        # A folder whose datasets are all already .dta reads as it always did.
        if stata_before:
            planned_status = "already_stata_available"
        elif unsupported_sources:
            planned_status = "unsupported_sources_only"
        else:
            planned_status = "no_source_datasets"
    elif to_convert or nesstar_to_convert:
        # "stata_created_partial" says "part of this folder was already
        # converted and the rest was converted just now", which is exactly
        # the state GEO_2023 is in, and what an all-or-nothing rule cannot
        # see.
        planned_status = "stata_created_partial" if skipped else "stata_created"
    else:
        planned_status = "already_stata_available"
    if held_back:
        # Nothing was lost and nothing was duplicated, but a person still
        # has to look. Staying silent here would be the original bug
        # wearing a new hat.
        planned_status = "conversion_held_back"

    if args.plan_json:
        plan = {
            "survey_id": survey_dir.name,
            "planned_at_utc": datetime.now(timezone.utc).isoformat(),
            "status_if_run": planned_status,
            "existing_dta_count": len(stata_before),
            "to_convert": [str(path) for path in to_convert],
            "to_convert_nesstar": [str(path) for path in nesstar_to_convert],
            "already_present": [str(d.source) for d in skipped],
            "held_back": [str(d.source) for d in held_back],
            "superseded": [str(d.source) for d in superseded],
            "unsupported": [str(path) for path in unsupported_sources],
            # The per-file decisions, so a caller can show WHICH .dta each
            # source already is and how that was decided. The lists above
            # carry the paths but not the pairing, and the pairing is what a
            # reader wants. The same fields as stata_input_preparation.csv,
            # which only a real run writes.
            "decisions": [
                {
                    "source_file": str(d.source),
                    "expected_stata_file": (
                        "" if d.action in (ACTION_CONVERT_NESSTAR,
                                           ACTION_NESSTAR_ALREADY)
                        else str(d.matched
                                 or stata_dir / f"{d.source.stem}.dta")),
                    "action": d.action,
                    "matched_stata_file": str(d.matched) if d.matched else "",
                    "note": d.note,
                }
                for d in decisions
            ] + [
                # A source no converter can open is not in `decisions`, and a
                # reader who is not told about it will assume the folder held
                # nothing else.
                {
                    "source_file": str(path),
                    "expected_stata_file": "",
                    "action": ACTION_UNSUPPORTED,
                    "matched_stata_file": "",
                    "note": f"unsupported: the Stata step cannot open "
                            f"{path.suffix or 'a file with no extension'}.",
                }
                for path in unsupported_sources
            ],
        }
        args.plan_json.parent.mkdir(parents=True, exist_ok=True)
        args.plan_json.write_text(json.dumps(plan, indent=2), encoding="utf-8")

    if args.only and not args.dry_run:
        # The files of the person's yes answers. The others wait for the
        # next run. The plan JSON above still lists every file.
        wanted = {str(name).casefold() for name in args.only}
        to_convert = [path for path in to_convert
                      if path.name.casefold() in wanted]
        nesstar_to_convert = [path for path in nesstar_to_convert
                              if path.name.casefold() in wanted]

    conversion_dofile = ""
    returncode = 0
    stdout = ""
    stderr = ""
    status = planned_status
    name_lineage = []

    if to_convert and not args.dry_run:
        lineage_plans = _prepare_native_lineage(to_convert, stata_dir)
        conversion_dofile = str(write_conversion_dofile(raw_folder, to_convert, lineage_plans))
        stata_exe = os.environ.get("STATA_EXE", DEFAULT_STATA)
        result = subprocess.run(
            stata_batch_command(stata_exe, conversion_dofile),
            text=True,
            capture_output=True,
        )
        returncode = result.returncode
        stdout = result.stdout.strip()
        stderr = result.stderr.strip()
        if result.returncode != 0:
            status = "conversion_failed"
        name_lineage = _finish_native_lineage(lineage_plans, stata_dir, result.returncode)
        status = apply_label_repair_outcome(status, name_lineage)

    nesstar_converted: list[dict[str, str]] = []
    nesstar_errors: list[str] = []
    nesstar_held: list[tuple[str, str]] = []
    if nesstar_to_convert and not args.dry_run:
        tools_dir = Path(__file__).resolve().parents[1] / "tools"
        if str(tools_dir) not in sys.path:
            sys.path.insert(0, str(tools_dir))
        import nesstar as nesstar_tool  # noqa: PLC0415

        for container in nesstar_to_convert:
            # One stuck container must not hold the others hostage, so
            # each failure is collected and the loop goes on.
            try:
                report = nesstar_tool.convert_nesstar_to_dta(
                    workspace=survey_dir,
                    input_path=str(container),
                    output_directory=str(stata_dir),
                    metadata_dir=metadata_dir,
                    recorded_by="harmonization-readiness (typed yes)")
                for entry in report.get("outputs", []):
                    target = Path(str(entry.get("path") or ""))
                    if target.parts and target.parts[0] == raw_folder.name:
                        target = Path(*target.parts[1:])
                    nesstar_converted.append({
                        "from": str(container), "to": str(target)})
            except FileExistsError as exc:
                # The receipt no longer covers this container (the NSO
                # shipped a corrected one, or it is the older of two),
                # and the converter refuses to overwrite. That is a
                # decision for a person, not a failed run: the remedy is
                # convert_nesstar_to_dta with overwrite=true in the
                # readiness chat, which backs each replaced .dta up.
                nesstar_held.append((container.name, str(exc)))
            except Exception as exc:
                nesstar_errors.append(f"{container.name}: {exc}")
                status = "conversion_failed"
    if nesstar_held and status not in ("conversion_failed",):
        status = "conversion_held_back"

    if args.dry_run:
        wrote = (f"only the plan JSON written ({args.plan_json})"
                 if args.plan_json else "nothing written")
        print(f"DRY RUN for {survey_dir.name}: nothing converted, {wrote}.")
        print(f"  Data/Original: {len(supported_sources)} supported source(s), "
              f"{len(unsupported_sources)} unsupported")
        print(f"  Data/Stata:    {len(stata_before)} existing .dta")
        print_plan(decisions, unsupported_sources)
        print(f"  would convert {len(to_convert) + len(nesstar_to_convert)}, "
              f"skip {len(skipped)}, "
              f"hold back {len(held_back)}, supersede {len(superseded)}")
        print(f"Stata input preparation for {survey_dir.name}: would be {status}")
        return

    rows = decision_rows(decisions, stata_dir)
    rows.extend(
        {
            "source_file": str(source),
            "source_format": source.suffix.lower().lstrip("."),
            "expected_stata_file": "",
            "action": ACTION_UNSUPPORTED,
            "matched_stata_file": "",
            "note": UNSUPPORTED_NOTES.get(
                source.suffix.lower(),
                "no generic conversion exists for this format"),
        }
        for source in unsupported_sources
    )

    stata_after = list_data_files(stata_dir, {".dta"})
    summary = {
        "survey_id": survey_dir.name,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "raw_folder": str(raw_folder),
        # None when the survey has no *_A_GLD folder (added 2026-10-27).
        "harmonized_folder": str(harm_folder) if harm_folder else None,
        "stata_files_before": len(stata_before),
        "stata_files_after": len(stata_after),
        "supported_source_count": len(supported_sources),
        "unsupported_source_count": len(unsupported_sources),
        "converted_count": len(to_convert),
        "skipped_count": len(skipped),
        "held_back_count": len(held_back),
        "superseded_count": len(superseded),
        # The actual file paths behind each count, because a count alone cannot
        # be acted on. run_intake_pipeline.py reads these to name the affected
        # files in
        # issues.json, which is what carries a held-back conversion to a human;
        # a count of "1 held back" tells a reviewer there is a decision to make
        # and not which file it is about.
        "converted_files": [str(path) for path in to_convert],
        "nesstar_converted": nesstar_converted,
        "nesstar_errors": nesstar_errors,
        "name_lineage": name_lineage,
        "nesstar_held": [{"file": name, "why": why}
                         for name, why in nesstar_held],
        "already_present_files": [str(d.source) for d in skipped],
        "held_back_files": [str(d.source) for d in held_back],
        "superseded_files": [str(d.source) for d in superseded],
        "conversion_dofile": conversion_dofile,
        "returncode": returncode,
        "stdout": stdout,
        "stderr": stderr,
    }

    write_csv(metadata_dir / "stata_input_preparation.csv", rows)
    write_markdown(metadata_dir / "stata_input_preparation.md", summary, rows)
    (metadata_dir / "stata_input_preparation.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    append_conversion_history(metadata_dir, summary, to_convert, stata_dir)
    _record_conversions(metadata_dir, summary, decisions, to_convert, stata_dir,
                        unsupported=unsupported_sources)

    print_plan(decisions, unsupported_sources)
    for item in name_lineage:
        repair = item.get("label_repair")
        if repair:
            print(f"  repaired {repair['count']} broken variable label(s): "
                  + ", ".join(repair["names"]))
        if item.get("label_repair_failed"):
            print(f"  LABEL REPAIR FAILED: {item['label_repair_failed']}")
        print(f"  names {item['status']}: {Path(item['source']).name}: "
              + (item.get("reason") or f"{item['column_count']} observed columns recorded"))
    for entry in nesstar_converted:
        print(f"  nesstar: {Path(entry['from']).name} wrote {entry['to']}")
    for why in nesstar_errors:
        print(f"  nesstar FAILED: {why}")
    for name, why in nesstar_held:
        print(f"  nesstar held for a person: {name}: {why}")
    print(f"Stata input preparation for {survey_dir.name}: {status}")
    if status == "conversion_failed":
        raise SystemExit(returncode or 1)


if __name__ == "__main__":
    main()
