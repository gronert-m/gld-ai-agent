#!/usr/bin/env python3
"""Read a dataset, reduce it to a small profile, and compare two profiles.

This is the reader and comparison layer of the Data check. Every
library-specific quirk lives in here: which reader opens which extension, what
flags each reader needs, and what Stata does to variable names it dislikes.
It has no idea what a survey folder looks like. ``data_check.py`` owns that.

THE ONE DESIGN CHOICE EVERYTHING FOLLOWS FROM
---------------------------------------------
We never hold two datasets in memory. The obvious implementation loads both
files into DataFrames and diffs them, and that does not survive contact with
real survey folders: ``PHL_LFS_2024.dta`` is 126 MB on disk, about 674 MB once
loaded, and the read itself peaks near 1.36 GB because the reader builds
intermediate structures before handing back the frame. ``GEO_2018`` has
fourteen datasets in one folder.

So each file is opened once, reduced to a ``DatasetProfile`` of a few hundred
bytes per column, and the frame is dropped. Then profiles are compared. Three
things fall out of that:

1. Peak memory is one file, never two.
2. The comparison code is format-agnostic. A ``.sav``, a ``.dta``, a ``.csv``
   and an Excel sheet all reduce to the same object, so the comparison never
   branches on format (except for the one deliberate asymmetry in criterion 6,
   see MISSING_COUNT_STRICT_FOR_DELIMITED, which is about what a format can
   physically represent).
3. A profile is a plain object you can build by hand, so every comparison rule
   is unit-testable with no data files on disk at all.

WHAT THIS DOES NOT PROVE
------------------------
Agreement here is not proof the two files are identical. Swap the values of two
rows and every number in a profile is unchanged. This is a screen for
conversions that went *wrong*, and conversions go wrong in ways that move
aggregate numbers: dropped rows, a mis-parsed delimiter, a column read as text,
a missing code counted as the literal number 99.

Standalone: ``python3 app/scripts/dataset_profile.py <file>`` prints the
profile(s) of one file as JSON, for eyeballing.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pandas.api.types import is_datetime64_any_dtype, is_numeric_dtype


# Same tolerance rule as compare_harmonized.py, which already uses it against
# real harmonized data: abs(a - b) <= max(ATOL, RTOL * abs(b)). The absolute
# floor exists so a mean of exactly zero does not demand exact float equality,
# which floating-point arithmetic cannot deliver.
NUMERIC_RTOL = 1e-4
NUMERIC_ATOL = 1e-6

# Stata refuses a variable name longer than this and renames it. See
# stata_safe_name for what it renames it to.
STATA_NAME_MAX = 32

# Extensions this module has a reader for. Anything else profiles as
# read_ok=False rather than raising, because "we could not look" is a real and
# reportable answer (see the not_checked verdict in compare_profiles).
#
# .txt is here because ensure_stata_inputs.py will convert one, and a format
# that can be converted but never read cannot be verified: the content guard in
# ensure_stata_inputs cannot compare it against the .dta files in Data/Stata, so
# every .txt beside an unmatched .dta was held back forever with no way out.
READABLE_EXTENSIONS = {".dta", ".sav", ".csv", ".tsv", ".tab", ".txt", ".xlsx"}

# .txt is read exactly as a .csv is, comma-separated with a header row, which is
# what the generated do-file's `import delimited ... varnames(1)` line does with
# it and what dataset_stocktake.py already assumes. A tab-separated file is
# delivered as .tsv or .tab.
_DELIMITED_EXTENSIONS = {".csv", ".tsv", ".tab", ".txt"}

# A missing-count difference is only trustworthy between two formats that can
# physically carry a missing value. See compare_profiles.
_MISSING_CAPABLE_EXTENSIONS = {".dta", ".sav"}

# Should a missing-count difference be a hard difference when one side is a CSV,
# a TSV or an Excel sheet? No, by default, and the reason is physical rather than
# statistical. A CSV cannot represent an SPSS user-missing code: 99 meaning
# "refused" arrives as the number 99 in the text file and as a blank in the .sav,
# so a CORRECT export legitimately shows different missing counts. Making that
# hard produces false alarms on good data, and a check that cries wolf on good
# data stops being read.
#
# Between two .dta/.sav files the difference is real and stays hard, which is the
# ordinary case in these folders. Flip this to True to demand exact missing
# counts everywhere.
MISSING_COUNT_STRICT_FOR_DELIMITED = False

# Stata's rule for an acceptable variable name.
_STATA_LEGAL_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# Excel sheets smaller than this are cover pages, not datasets.
_MIN_SHEET_ROWS = 2
_MIN_SHEET_COLS = 2

_DIGEST_CHUNK_BYTES = 1024 * 1024


@dataclass
class ColumnProfile:
    """One column boiled down to a handful of summary numbers, a few hundred
    bytes in total rather than the whole column of data.

    We deliberately do not record the column's storage type here. Pandas calls
    that the "dtype", meaning how the values are physically stored in memory,
    for example float64 or int8. The two readers store the same values as
    different types, so keeping that type would cause false alarms. Instead we
    keep a coarser label called "kind" (see the kind field below and _kind_of),
    which groups all those storage types into a few buckets that mean the same
    thing on both sides.
    """

    name: str          # exactly as the reader handed it back
    # The column name after normalize_name has cleaned it up (spaces trimmed,
    # letters lower-cased), so "Region " and "region" become the same key. When
    # we later try to match a column in one file to a column in the other, this
    # cleaned-up key is the first thing we compare on.
    key: str
    kind: str          # "numeric" | "text" | "datetime" | "empty"
    n_missing: int
    # Numeric columns only, None elsewhere.
    mean: float | None = None
    median: float | None = None
    vmin: float | None = None
    vmax: float | None = None
    # Filled in for EVERY column, whatever its kind. For each value we measure
    # how many characters it takes when written out as text, then record three
    # spread points of those lengths: len_p25, len_p50 and len_p75. A percentile
    # here just means a length that a given share of the values fall below, so
    # len_p25 is the length a quarter of the values come in under, len_p50 the
    # middle length, and len_p75 the length three quarters fall under. We also
    # keep the count of distinct values.
    # We compute these for numeric columns too, and the reason is criterion 4's
    # fallback in compare_profiles: when a column is numeric on one side and text
    # on the other there is no other measurement the two sides share, and
    # skipping the column's contents entirely was how a numeric 111..555 passed
    # against a text "A1".."A5". See _as_text_lengths.
    len_p25: float | None = None
    len_p50: float | None = None
    len_p75: float | None = None
    n_distinct: int | None = None


@dataclass
class DatasetProfile:
    """One dataset reduced to a profile. One Excel sheet counts as one dataset."""

    path: Path
    ext: str
    sheet: str | None
    n_rows: int
    n_cols: int
    columns: list[ColumnProfile] = field(default_factory=list)
    read_ok: bool = True
    # A short, fixed code meant for other code to read rather than a human
    # sentence, for example "file_not_found" or "content_not_tabular". Empty
    # string when the read succeeded.
    error: str = ""


@dataclass
class ComparisonResult:
    verdict: str                                     # "agrees" | "disagrees" | "not_checked"
    # A short, fixed code naming the first thing that disagreed, for example
    # "row_count" or "numeric_summary". Empty string when the two versions agree.
    reason: str = ""
    hard_reasons: list[str] = field(default_factory=list)
    weak_reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------

def normalize_name(name: str) -> str:
    """Clean up a column name so tiny cosmetic differences do not split one
    column into two. We lower-case every letter and squeeze any run of spaces
    down to one (trimming the ends too), so "Region " and "region" come out
    identical.

    This is the first and main way we match a column in one file to the same
    column in the other. On the measured GEO_2022 pair (LFS_ECSTAT_ENG_2022,
    134 columns) it lines up 121 of them on its own, and the Stata rename
    simulation below catches the remaining 13.
    """
    return " ".join(str(name).split()).casefold()


def _needs_stata_rename(name: str) -> bool:
    """Would Stata refuse this name and replace it? See stata_safe_name."""
    return len(name) > STATA_NAME_MAX or not _STATA_LEGAL_NAME.match(name)


def stata_safe_name(name: str, seq: int) -> str:
    """Reproduce what Stata does to a variable name it will not accept.

    Stata rejects names over 32 characters and names containing anything
    outside ``[A-Za-z0-9_]`` (or starting with a digit), and renames them to
    ``_v1``, ``_v2``, ... in the order they appear. That is documented Stata
    behaviour, not a broken conversion, so this function exists to *predict*
    the rename rather than report it as a difference.

    Measured on LFS_ECSTAT_ENG_2022.sav against its .dta, a conversion known to
    be correct: 13 of 134 columns were renamed this way. Twelve were between 33
    and 51 characters; one was ``@15``, only three characters but carrying an
    illegal ``@``. A rule that compared names directly would report thirteen
    mismatches on a file that is entirely fine.

    ``seq`` is the position among the *renamed* columns, counting from 1, not
    the column's position in the file. stata_name_map maintains that counter.
    """
    if _needs_stata_rename(name):
        return f"_v{seq}"
    return name.casefold()


def stata_name_map(names: list[str]) -> dict[str, str]:
    """Map every original name to the name Stata would give it.

    The ``_vN`` counter advances only on a rename, which is why this cannot be
    a plain comprehension over enumerate(names): in the measured GEO pair the
    illegal name sits at column index 1 and became ``_v1``, while the first
    over-long name sits at index 3 and became ``_v2``.

    NAMES THE FILE ALREADY USES ARE RESERVED BEFORE ANY ``_vN`` IS HANDED OUT.
    Stata will not give a new variable a name that is already taken, and without
    reserving them this function produced two originals mapping to one simulated
    name:

        >>> stata_name_map(["_v1", "x@1"])
        {'_v1': '_v1', 'x@1': '_v1'}

    End to end that broke a correct conversion. A CSV with headers
    ``_v1, bad@name, keep`` against the .dta Stata would really write
    (``_v1, _v2, keep``) reported "none agree" with ``unaligned_column: _v2``.
    """
    # Every name Stata keeps as-is is a name it cannot reuse for a rename.
    reserved = {name.casefold() for name in names if not _needs_stata_rename(name)}

    mapping: dict[str, str] = {}
    seq = 0
    for name in names:
        if _needs_stata_rename(name):
            seq += 1
            # Step past anything the file already occupies, so the counter lands
            # where Stata's would.
            while f"_v{seq}" in reserved:
                seq += 1
            mapping[name] = f"_v{seq}"
        else:
            mapping[name] = name.casefold()
    return mapping


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------

def _finite_or_none(value: Any) -> float | None:
    """Keep two kinds of broken number out of a profile, turning either into
    None. The first is NaN, short for "not a number", the value a calculation
    returns when there is no real answer, such as the average of an empty
    column. The second is inf, meaning infinity.

    There are two reasons. First, the tool that writes our output as JSON prints
    a bare ``NaN``, which is not valid JSON and breaks whatever program reads it.
    Second, a NaN quietly corrupts every later comparison, because by definition
    NaN is never equal to anything, not even to another NaN, so a column carrying
    one would look different from an identical column.
    """
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _kind_of(series: pd.Series) -> str:
    """Collapse the pandas dtype to one of four kinds.

    A dtype describes how values are stored in memory, and the two readers make
    different storage decisions from identical values. Measured on the
    LFS_ECSTAT_ENG_2022 pair, a conversion with identical row counts, column
    counts and missing counts: 45 of 134 columns differed by dtype string
    (40 float64/int8, 3 float64/int16, 2 float64/int32) and 0 differed by kind.
    The SPSS reader returns everything numeric as float64; Stata narrows each
    variable to the smallest type that fits. Every one of those 45 is a false
    alarm.

    kind exists to STEER the comparison, deciding whether a column gets the
    numeric checks or the text-length checks. It is not itself one of the six
    criteria, so a kind mismatch is recorded as a note and never decides the
    verdict. See compare_profiles: the raw folders' converter do-files run
    `tostring` on identifiers on purpose, so a numeric/text difference turns up
    on conversions that are correct. The column's CONTENTS are still checked in
    that case, through the character-length fallback in compare_profiles.

    "empty" is its own kind so an all-missing column never fights with whatever
    arbitrary type the other reader chose for it. It does not excuse the column
    from checking either: one side entirely missing while the other holds values
    is a hard difference, see the column_wiped check in compare_profiles.
    """
    if len(series) == 0 or bool(series.isna().all()):
        return "empty"
    if is_datetime64_any_dtype(series):
        return "datetime"
    if is_numeric_dtype(series):
        return "numeric"
    return "text"


# Whole numbers bigger than this can lose their exact value if we route them
# through a 64-bit integer, because a floating-point number can only hold about
# 15 to 16 exact digits and anything larger gets rounded off. So for values past
# this size we skip the integer shortcut below and format them the ordinary way
# a decimal number is formatted, which stays honest about how many characters
# the value takes.
_INT_SAFE_MAX = 2.0**53


def _numeric_text_lengths(values: pd.Series) -> pd.Series:
    """Character length of each number written the way Stata's ``tostring`` would.

    A plain ``astype(str)`` on a float64 column turns 111 into "111.0", five
    characters, while ``tostring`` writes "111", three. The whole point of
    measuring lengths across kinds (criterion 4's fallback in compare_profiles)
    is that a deliberate ``tostring UID`` conversion must still pass, so an
    integral value has to render without the trailing ".0" or the fallback would
    flag every one of those conversions as a difference.

    Done through numpy rather than a per-element Python call because this now
    runs on every numeric column of every file, and the files this module exists
    for are 126 MB .dta files with hundreds of columns.
    """
    try:
        arr = np.asarray(values.astype("float64"))
    except (TypeError, ValueError):
        # Not something float64 can hold (complex, say). The generic path is
        # still honest about length, so fall back rather than lose the column.
        return values.astype(str).str.len()

    integral = np.isfinite(arr) & (arr == np.trunc(arr)) & (np.abs(arr) < _INT_SAFE_MAX)
    lengths = np.zeros(arr.shape[0], dtype=np.int64)
    if integral.any():
        lengths[integral] = np.char.str_len(arr[integral].astype("int64").astype(str))
    other = ~integral
    if other.any():
        lengths[other] = np.char.str_len(arr[other].astype(str))
    return pd.Series(lengths)


def _as_text_lengths(series: pd.Series, kind: str) -> pd.Series:
    """Character length of every non-missing value, written out as text.

    Computed for EVERY kind, not only text. See ColumnProfile.len_p25 and the
    differing-kind fallback in compare_profiles for why.
    """
    values = series.dropna()
    if not len(values):
        return pd.Series(dtype="float64")
    if kind == "numeric":
        return _numeric_text_lengths(values)
    return values.astype(str).str.len()


def _profile_column(name: str, series: pd.Series) -> ColumnProfile:
    kind = _kind_of(series)
    profile = ColumnProfile(
        name=str(name),
        key=normalize_name(name),
        kind=kind,
        n_missing=int(series.isna().sum()),
    )

    if kind == "numeric":
        profile.mean = _finite_or_none(series.mean())
        profile.median = _finite_or_none(series.median())
        profile.vmin = _finite_or_none(series.min())
        profile.vmax = _finite_or_none(series.max())

    # Length percentiles at p25/p50/p75 are criterion 4 of the six, so
    # compare_profiles treats a difference here as a real difference. They are
    # imperfect in both directions: they fire when one side was decoded as UTF-8
    # and the other as latin-1 (common with Georgian text in these folders), and
    # they pass wrongly when values are scrambled at constant length. An
    # encoding difference is still a difference.
    #
    # These used to be text-only. They are computed for every kind now because a
    # column that changed kind between the two sides was otherwise never
    # value-checked at all: k.dta holding 111..555 against k.csv holding
    # "A1".."A5" agreed with an empty reasons column. Numeric columns still get
    # the numeric statistics above, and criterion 5 still owns numeric/numeric
    # pairs, so nothing here changes what a same-kind comparison measures.
    lengths = _as_text_lengths(series, kind)
    if len(lengths):
        profile.len_p25 = _finite_or_none(lengths.quantile(0.25))
        profile.len_p50 = _finite_or_none(lengths.quantile(0.50))
        profile.len_p75 = _finite_or_none(lengths.quantile(0.75))
    profile.n_distinct = int(series.nunique(dropna=True))

    return profile


def _profile_frame(path: Path, ext: str, frame: pd.DataFrame, sheet: str | None) -> DatasetProfile:
    return DatasetProfile(
        path=path,
        ext=ext,
        sheet=sheet,
        n_rows=int(frame.shape[0]),
        n_cols=int(frame.shape[1]),
        columns=[_profile_column(name, frame[name]) for name in frame.columns],
    )


def _unreadable(path: Path, ext: str, error: str, sheet: str | None = None) -> DatasetProfile:
    return DatasetProfile(
        path=path, ext=ext, sheet=sheet, n_rows=0, n_cols=0,
        columns=[], read_ok=False, error=error,
    )


def _read_stata_frame(path: Path) -> pd.DataFrame:
    """Read a .dta with pandas, never with pyreadstat.

    Both flags matter and both must stay off.

    ``convert_categoricals=True`` (the pandas default) turns any Stata variable
    carrying value labels into a Categorical of label strings, so ``sex``
    arrives as "Male"/"Female" instead of 1/2. The SPSS side is read with
    ``apply_value_formats=False`` and hands back the codes, so the kind would
    be text on one side and numeric on the other, and every value-labelled
    variable in the survey becomes a false mismatch. In a labour force survey
    that is most of the file.

    ``convert_missing=False`` collapses Stata's 27 missing values (., .a-.z) to
    NaN, matching ``user_missing=False`` on the SPSS side, so a missing count
    means the same thing on both sides.

    pyreadstat is not used here even though it can read .dta:
    ``pyreadstat.read_dta`` fails on LFS_ECSTAT_ENG_2022.dta with a
    UnicodeDecodeError, because the file holds a non-UTF-8 byte in a variable
    label. pandas reads the same file after falling back to latin-1.
    """
    return pd.read_stata(str(path), convert_categoricals=False, convert_missing=False)


def _read_sav_frame(path: Path) -> pd.DataFrame:
    """Read a .sav with pyreadstat, importing it lazily.

    pyreadstat is an optional dependency in this repo and several scripts
    already degrade to "reader_unavailable" without it, so the import lives
    inside the function: a missing library must never stop the whole check from
    running over the files it *can* read.

    ``apply_value_formats=False`` pairs with ``convert_categoricals=False`` on
    the Stata side (see _read_stata_frame). ``user_missing=False`` collapses
    SPSS user-missing codes, which are real numbers like 98 or 99 declared to
    mean "refused", down to NaN. Without it one side counts a 99 as a value and
    the other counts it as missing, and the missing counts disagree on a
    conversion that is correct.
    """
    import pyreadstat  # noqa: PLC0415 - deliberate, see docstring

    frame, _meta = pyreadstat.read_sav(
        str(path), apply_value_formats=False, user_missing=False
    )
    return frame


def _header_looks_tabular(path: Path, delimiter: str) -> bool:
    """Does the first non-empty line actually contain the delimiter?

    Used only to explain a failed delimited read. S5's ``fake.csv`` is an HTML
    503 page saved with a .csv extension; its first line is ``<!DOCTYPE html>``
    and the commas that do appear sit inside tags, so pandas raises a
    ParserError on inconsistent field counts. Sniffing the header lets us say
    content_not_tabular instead of a bare parser-error code, which is the
    difference between a reviewer understanding the problem and not.
    """
    try:
        with path.open("r", encoding="utf-8-sig", errors="replace") as handle:
            for line in handle:
                if line.strip():
                    return delimiter in line
    except OSError:
        return False
    return False


def profile_file(path: Path) -> list[DatasetProfile]:
    """Reduce one file to profiles. Always a list, never raises.

    A list because one Excel workbook holds several datasets, one per sheet.
    Every other format returns a single-element list. A uniform return type
    kills a special case in every caller.

    Never raises because this runs over folders of files that humans assembled
    by hand over years. An unreadable file is a normal outcome and gets a
    single profile with read_ok=False and a short machine-readable error code,
    which compare_profiles then turns into a not_checked verdict.
    """
    path = Path(path)
    ext = path.suffix.lower()

    if not path.is_file():
        return [_unreadable(path, ext, "file_not_found")]
    if ext not in READABLE_EXTENSIONS:
        return [_unreadable(path, ext, f"unsupported_extension:{ext or 'none'}")]

    try:
        if ext == ".dta":
            frame = _read_stata_frame(path)
        elif ext == ".sav":
            frame = _read_sav_frame(path)
        elif ext in _DELIMITED_EXTENSIONS:
            delimiter = "\t" if ext in {".tsv", ".tab"} else ","
            frame = pd.read_csv(path, sep=delimiter)
        elif ext == ".xlsx":
            return _profile_workbook(path, ext)
        else:  # pragma: no cover - READABLE_EXTENSIONS and this branch agree
            return [_unreadable(path, ext, f"unsupported_extension:{ext}")]
    except ImportError as exc:
        # pyreadstat is the usual culprit, but pandas also raises ImportError
        # for a missing optional engine (openpyxl on the .xlsx path), so name
        # the library that is actually missing rather than always blaming
        # pyreadstat and sending the reader on a wrong errand.
        library = "pyreadstat" if ext == ".sav" else (exc.name or "unknown")
        return [_unreadable(path, ext, f"reader_unavailable:{library}")]
    except Exception as exc:
        if ext in _DELIMITED_EXTENSIONS:
            delimiter = "\t" if ext in {".tsv", ".tab"} else ","
            if not _header_looks_tabular(path, delimiter):
                return [_unreadable(path, ext, "content_not_tabular")]
        return [_unreadable(path, ext, f"read_failed:{type(exc).__name__}")]

    # A delimited file that parses to a single column is almost never a real
    # one-column dataset. It is a file whose extension lies about its contents,
    # or one saved with a delimiter we did not use. Either way we do not know
    # enough to profile it honestly, so we refuse rather than emit a confident
    # one-column profile that a caller would compare against something.
    if ext in _DELIMITED_EXTENSIONS and frame.shape[1] < 2:
        del frame
        return [_unreadable(path, ext, "content_not_tabular")]

    profile = _profile_frame(path, ext, frame, sheet=None)
    del frame  # the whole point: the frame dies here, the profile survives
    return [profile]


def _profile_workbook(path: Path, ext: str) -> list[DatasetProfile]:
    """One profile per sheet, cover sheets dropped.

    ``sheet_name=None`` is the one place this module holds more than one
    dataset at a time, because that is the only pandas call that enumerates
    sheets and reads them in a single pass. Workbooks in these folders are
    small; the 126 MB files that motivated the whole profile design are .dta,
    never .xlsx. If that ever stops being true, switch to reading sheet names
    first and looping one sheet at a time.

    A sheet under 2 rows or under 2 columns is a cover page or a note, not a
    dataset. S5's book.xlsx opens with one title cell in Sheet1 followed by two
    real 5-row sheets.
    """
    sheets = pd.read_excel(path, sheet_name=None)
    profiles: list[DatasetProfile] = []
    for sheet_name, frame in sheets.items():
        if frame.shape[0] < _MIN_SHEET_ROWS or frame.shape[1] < _MIN_SHEET_COLS:
            continue
        profiles.append(_profile_frame(path, ext, frame, sheet=str(sheet_name)))
    del sheets
    if not profiles:
        return [_unreadable(path, ext, "no_data_sheets")]
    return profiles


def file_digest(path: Path) -> str:
    """sha256 of the file, read in fixed-size chunks.

    Chunked because the caller uses this on the same 126 MB files the profile
    design exists to avoid loading. Reading the whole file into a bytes object
    to hash it would reintroduce exactly the memory problem.

    The caller uses this as a shortcut: two files with the same digest are the
    same file and need no profiling at all. That is a real case, not a
    micro-optimisation. ``GEO_LFS_2022_A_original.dta`` exists in both
    Data/Original and Data/Stata at 2,911,691 bytes with identical digests, and
    several Georgia folders repeat that pattern.
    """
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(_DIGEST_CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --------------------------------------------------------------------------
# Comparison
# --------------------------------------------------------------------------

def numbers_agree(a: float | None, b: float | None) -> bool:
    """Tolerant float comparison, with None handled on purpose.

    Two Nones agree: neither side measured the thing, so there is nothing to
    disagree about. One None and one number do not agree: one side measured it
    and the other did not, which usually means the two columns are not the same
    kind of thing.
    """
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    if math.isnan(a) and math.isnan(b):
        return True
    if math.isnan(a) or math.isnan(b):
        return False
    return abs(a - b) <= max(NUMERIC_ATOL, NUMERIC_RTOL * abs(b))


def _align_columns(
    ref: DatasetProfile, other: DatasetProfile
) -> tuple[list[tuple[ColumnProfile, ColumnProfile]], list[str], list[str]]:
    """Match reference columns to candidate columns. Returns (pairs, unaligned, notes).

    Two passes, first match wins, because comparing names directly rejects
    correct conversions (see stata_safe_name for the measurement).

    1. Exact normalized name. The ordinary case.
    2. The simulated Stata rename map, run in BOTH directions. If one side is
       ``@15`` and the other is ``_v1``, that is Stata behaving as documented.
       Both directions are needed because the reference is normally the .dta,
       whose names are already Stata-safe, so simulating on the reference alone
       would never fire on the pair that matters.

    A match from pass two goes into notes and NEVER into hard_reasons, because a
    predicted Stata rename is a specific, checkable claim. A column that
    survives both passes is genuinely absent from the other file, and the caller
    treats that as a hard difference.

    THERE WAS A THIRD PASS AND IT IS GONE ON PURPOSE. It paired columns by
    POSITION whenever the two column counts happened to be equal. That defeats
    the criterion "same set of variable names": two files sharing not one single
    column name would align end to end and report as agreeing, as long as they
    had the same width. Do not add it back. Pass two already covers the real
    case it was written for, the ``_v1``/``_v2`` rename (fixture S3 wide.sav vs
    wide.dta passes on pass two alone).
    """
    pairs: list[tuple[ColumnProfile, ColumnProfile]] = []
    unaligned: list[str] = []
    notes: list[str] = []
    renamed: list[str] = []

    ref_safe = stata_name_map([column.name for column in ref.columns])
    other_safe = stata_name_map([column.name for column in other.columns])

    by_key: dict[str, list[ColumnProfile]] = {}
    by_safe_key: dict[str, list[ColumnProfile]] = {}
    for column in other.columns:
        by_key.setdefault(column.key, []).append(column)
        by_safe_key.setdefault(normalize_name(other_safe[column.name]), []).append(column)

    claimed: set[int] = set()

    def take(index: dict[str, list[ColumnProfile]], key: str) -> ColumnProfile | None:
        for candidate in index.get(key, []):
            if id(candidate) not in claimed:
                claimed.add(id(candidate))
                return candidate
        return None

    for column in ref.columns:
        match = take(by_key, column.key)

        if match is None:
            # Reference name renamed forward, e.g. ref "@15" -> candidate "_v1".
            match = take(by_key, normalize_name(ref_safe[column.name]))
            if match is None:
                # Candidate name renamed forward, e.g. ref "_v1" <- candidate "@15".
                match = take(by_safe_key, column.key)
            if match is not None:
                renamed.append(f"{column.name} <-> {match.name}")

        if match is None:
            unaligned.append(column.name)
        else:
            pairs.append((column, match))

    if renamed:
        notes.append(
            f"{len(renamed)} column(s) renamed by Stata "
            f"(name too long or illegal character): " + "; ".join(renamed)
        )
    return pairs, unaligned, notes


def compare_profiles(ref: DatasetProfile, other: DatasetProfile) -> ComparisonResult:
    """Decide whether two profiles agree, and say why when they do not.

    TWO VERSIONS ARE THE SAME ONLY IF ALL SIX OF THESE PASS. This list is the
    specification, not an implementation detail, and every one of the six sets
    the verdict:

      1. same number of rows
      2. same number of columns
      3. same set of variable names, order irrelevant (enforced by the
         unaligned-column check, see _align_columns)
      4. same character-length distribution at p25/p50/p75, for text columns and
         also for any column whose kind differs between the two sides, which is
         the only measurement those two sides share
      5. numeric columns: same mean, median, min and max, within tolerance
      6. same count of missing values, for a column of any type

    Criterion 6 carries the one deliberate format asymmetry, see
    MISSING_COUNT_STRICT_FOR_DELIMITED. That asymmetry does NOT extend to a
    column that is entirely missing on one side, see the column_wiped check
    below.

    The verdict is deliberately three-valued. "not_checked" is not a softer
    "disagrees": failing to look is not the same as looking and finding a
    difference, and a check that reports a disagreement it never actually
    measured teaches a reviewer to ignore its output.

    hard_reasons set the verdict. weak_reasons are recorded and shown but never
    change it: they are the evidence that sits OUTSIDE the six criteria, such as
    a distinct-value count. notes are things that are fine, or at least not
    disqualifying, and worth recording, the main one being Stata renames.
    """
    if not ref.read_ok or not other.read_ok:
        unreadable = [p for p in (ref, other) if not p.read_ok]
        return ComparisonResult(
            verdict="not_checked",
            reason="unreadable",
            notes=[f"could not read {p.path.name}: {p.error}" for p in unreadable],
        )

    hard: list[str] = []
    weak: list[str] = []
    notes: list[str] = []

    # ------------------------------------------------------------------
    # ORDER MATTERS FOR REPORTING: the hard checks run structural-first. The
    # reported `reason` is the machine code of hard[0], so whichever check
    # appends first is the headline a reviewer reads in the report table.
    #
    # Put any new check AFTER these three. A dropped row also shifts every mean,
    # so a genuine row-count break would otherwise be reported as
    # "numeric_summary" and send the reviewer looking at the wrong thing.
    # ------------------------------------------------------------------
    if ref.n_rows != other.n_rows:
        hard.append(f"row_count: {ref.n_rows} vs {other.n_rows}")
    if ref.n_cols != other.n_cols:
        hard.append(f"column_count: {ref.n_cols} vs {other.n_cols}")

    pairs, unaligned, align_notes = _align_columns(ref, other)
    notes.extend(align_notes)
    for name in unaligned:
        hard.append(f"unaligned_column: {name}")

    # Criterion 6, with the one deliberate format asymmetry in this module. Both
    # .dta and .sav can represent a missing value natively, so between them a
    # missing-count difference means data changed and is hard. A CSV or an Excel
    # sheet cannot, see MISSING_COUNT_STRICT_FOR_DELIMITED for why.
    missing_is_hard = MISSING_COUNT_STRICT_FOR_DELIMITED or (
        ref.ext in _MISSING_CAPABLE_EXTENSIONS and other.ext in _MISSING_CAPABLE_EXTENSIONS
    )

    for a, b in pairs:
        label = a.name if a.name == b.name else f"{a.name}/{b.name}"

        # ------------------------------------------------------------------
        # A COLUMN WIPED OUT ON ONE SIDE IS ALWAYS HARD. This runs ahead of the
        # kind-based branching below, and ahead of criterion 6, because four
        # separate rules used to line up to let it through:
        #
        #   b.dta   wage = 10, 20, 30, 40, 50
        #   b.xlsx  wage entirely blank
        #   -> filename,extensions,equivalence,reasons,method
        #      b,".dta, .xlsx",".dta, .xlsx",,profile        status: success
        #
        # _kind_of returns "empty" for the wiped side; the kind-difference note
        # is suppressed by its own `"empty" not in (a.kind, b.kind)` guard;
        # criterion 5 needs both sides numeric and criterion 4 needs both sides
        # text, so neither ran; and the surviving missing_count signal was
        # demoted to weak by MISSING_COUNT_STRICT_FOR_DELIMITED because .xlsx
        # cannot carry a missing value.
        #
        # That exception is about a CSV or a sheet not being able to distinguish
        # "refused, coded 99" from the number 99, and it is right about that. It
        # has nothing to say about one side holding five numbers while the other
        # holds nothing at all. No format restriction explains that, so it is a
        # hard difference in every format pair. This is the exact failure the
        # tool exists to catch.
        # ------------------------------------------------------------------
        if (a.kind == "empty") != (b.kind == "empty"):
            wiped_ext = ref.ext if a.kind == "empty" else other.ext
            kept_ext = other.ext if a.kind == "empty" else ref.ext
            hard.append(
                f"column_wiped: {label} is entirely missing in the {wiped_ext} "
                f"and holds values in the {kept_ext}"
            )

        # A NUMERIC/TEXT KIND MISMATCH IS A NOTE, NOT A DIFFERENCE, and that is
        # deliberate. The six criteria say nothing about types, and the raw
        # folders' own converter do-files run `tostring UID` on purpose, so this
        # rule fired on conversions that were correct. It stays recorded because
        # it explains why the numeric and text checks below went quiet on this
        # column, and a reader looking at a surprising result needs that.
        if a.kind != b.kind and "empty" not in (a.kind, b.kind):
            notes.append(f"kind differs (not a criterion): {label} is {a.kind} vs {b.kind}")

            # ...AND THE COLUMN IS STILL VALUE-CHECKED. Not failing on a type
            # difference is deliberate, because the converter do-files run
            # `tostring UID` on purpose. Skipping the column's CONTENTS was not
            # deliberate, it was a hole: criterion 5 needs both sides numeric and
            # criterion 4 needs both sides text, so a column that changed kind
            # fell between them and nothing about its values was measured.
            #
            #   k.dta  code = 111, 222, 333, 444, 555
            #   k.csv  code = "A1", "A2", "A3", "A4", "A5"
            #   -> agrees, empty reasons column, status success
            #
            # Character-length percentiles are the one measurement both kinds
            # share, so criterion 4 runs on them here as an ordinary check. This
            # keeps the false alarm suppressed and closes the hole at the same
            # time: `tostring UID` writes the same characters on both sides, so
            # 111..555 against "111".."555" gives identical lengths and passes,
            # while 111..555 against "A1".."A5" gives 3 against 2 and fails,
            # which is right. See _number_as_text for why the numeric side is
            # rendered "111" and not "111.0".
            for stat in ("len_p25", "len_p50", "len_p75"):
                left, right = getattr(a, stat), getattr(b, stat)
                if not numbers_agree(left, right):
                    hard.append(f"text_length: {label} {stat} {left} vs {right}")

        # Criterion 6.
        if a.n_missing != b.n_missing:
            detail = f"missing_count: {label} {a.n_missing} vs {b.n_missing}"
            (hard if missing_is_hard else weak).append(detail)

        # Criterion 5.
        if a.kind == "numeric" and b.kind == "numeric":
            for stat in ("mean", "median", "vmin", "vmax"):
                left, right = getattr(a, stat), getattr(b, stat)
                if not numbers_agree(left, right):
                    hard.append(f"numeric_summary: {label} {stat} {left} vs {right}")

        if a.kind == "text" and b.kind == "text":
            # Criterion 4. These percentiles are imperfect evidence in both
            # directions: they can fire when one side was decoded as UTF-8 and
            # the other as latin-1, and they pass wrongly when values are
            # scrambled at constant length. They are still one of the six, so
            # they decide the verdict, and an encoding difference IS a real
            # difference worth a reviewer's time.
            for stat in ("len_p25", "len_p50", "len_p75"):
                left, right = getattr(a, stat), getattr(b, stat)
                if not numbers_agree(left, right):
                    hard.append(f"text_length: {label} {stat} {left} vs {right}")
            # Distinct counts are NOT one of the six, so they stay weak: they
            # are recorded and shown and never change the verdict.
            if a.n_distinct != b.n_distinct:
                weak.append(
                    f"text_distinct: {label} {a.n_distinct} vs {b.n_distinct}"
                )

    if hard:
        # The reason is the machine code of the first hard difference, and the
        # ordering note above the shape checks is why that is the useful one.
        return ComparisonResult("disagrees", hard[0].split(":", 1)[0], hard, weak, notes)
    return ComparisonResult("agrees", "", [], weak, notes)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Print one file's dataset profile(s) as JSON.")
    parser.add_argument("file", type=Path, help="Path to a .dta/.sav/.csv/.tsv/.tab/.txt/.xlsx file")
    args = parser.parse_args()

    profiles = profile_file(args.file.resolve())
    print(json.dumps([dataclasses.asdict(p) for p in profiles], indent=2, default=str))


if __name__ == "__main__":
    main()
