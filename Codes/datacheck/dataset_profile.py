#!/usr/bin/env python3
"""Read a dataset, reduce it to a small profile, and compare two profiles.

This is the reader and comparison layer of the Data check. Every
library-specific quirk lives in here: which reader opens which extension, what
flags each reader needs, and how observed conversion names are verified.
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
from collections import Counter
import codecs
import csv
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

# Limit used only by the legacy rename candidate heuristic. Actual importers
# use different rules; a prediction never establishes column identity.
STATA_NAME_MAX = 32

# Extensions this module has a reader for. Anything else profiles as
# read_ok=False rather than raising, because "we could not look" is a real and
# reportable answer (see the not_checked verdict in compare_profiles).
#
# .txt is here because ensure_stata_inputs.py will convert one, and a format
# that can be converted but never read cannot be verified: the content guard in
# ensure_stata_inputs cannot compare it against the .dta files in Data/Stata, so
# every .txt beside an unmatched .dta was held back forever with no way out.
READABLE_EXTENSIONS = {".dta", ".sav", ".csv", ".tsv", ".tab", ".txt", ".xlsx", ".xls"}

# TXT uses an unambiguous comma, tab or semicolon header, matching conversion
# inventory. CSV uses commas when its header has them, else semicolons, else
# tabs; TSV/TAB always use tabs. Ambiguous TXT is not guessed. The rule is
# name_lineage.text_delimiter (CHANGED 2026-10-26, semicolon CSV).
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
    # A cosmetic normalization used only to suggest unresolved candidates.
    # Exact names remain authoritative; case and whitespace can distinguish
    # different columns.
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
    # Bind a cached profile to the bytes that were read before trusting a
    # conversion record subsequently loaded from disk.
    source_sha256: str = ""
    source_selection: dict[str, Any] = field(default_factory=dict)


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
    """A case/whitespace candidate key, never proof two columns are identical."""
    return " ".join(str(name).split()).casefold()


def _needs_stata_rename(name: str) -> bool:
    """Would this name trigger the historical ASCII rename heuristic?"""
    return len(name) > STATA_NAME_MAX or not _STATA_LEGAL_NAME.match(name)


def stata_safe_name(name: str, seq: int) -> str:
    """Suggest the rename observed in one legacy SPSS conversion.

    This is not a universal Stata rule. CSV, Excel, SPSS, and Python writers
    differ. Only a verified conversion record establishes an actual rename.
    ``seq`` counts proposed renamed columns rather than column positions.
    """
    if _needs_stata_rename(name):
        return f"_v{seq}"
    return name.casefold()


def stata_name_map(names: list[str]) -> dict[str, str]:
    """Generate legacy rename candidates, reserving already-used names.

    The ``_vN`` counter advances only on a rename, which is why this cannot be
    a plain comprehension over enumerate(names): in the measured GEO pair the
    illegal name sits at column index 1 and became ``_v1``, while the first
    over-long name sits at index 3 and became ``_v2``.

    Duplicate original headers cannot be represented by this dictionary and
    are rejected by the reader or reported as ambiguous by the comparer.
    """
    # Reserve existing names so even a suggestion cannot reuse them.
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
    names = [str(name) for name in frame.columns]
    if any(not name for name in names):
        return _unreadable(path, ext, "blank_column_name", sheet)
    if len(set(names)) != len(names):
        return _unreadable(path, ext, "duplicate_column_names", sheet)
    return DatasetProfile(
        path=path,
        ext=ext,
        sheet=sheet,
        n_rows=int(frame.shape[0]),
        n_cols=int(frame.shape[1]),
        columns=[_profile_column(name, frame.iloc[:, index]) for index, name in enumerate(names)],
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


def _delimited_header(path: Path, encodings=("utf-8-sig", "latin-1")) -> tuple[list[str], str, str]:
    """Inspect headers before pandas can rename duplicate or empty fields.

    CHANGED (2026-10-26, semicolon CSV): the delimiter comes from
    name_lineage.text_delimiter, the one rule of the conversion inventory.
    A .csv with semicolons is read with semicolons. A .csv with commas is
    read with commas, as before."""
    from name_lineage import text_delimiter  # noqa: PLC0415 - as _lineage_alignment

    for encoding in encodings:
        try:
            with path.open("r", encoding=encoding, newline="") as handle:
                first = handle.readline(1024 * 1024 + 1)
                if len(first) > 1024 * 1024:
                    raise ValueError("source header exceeds the bounded read limit")
                delimiter = text_delimiter(handle, path.suffix)
                if delimiter is None:
                    raise ValueError("TXT delimiter is not uniquely comma, tab or semicolon")
                handle.seek(0)
                for row in csv.reader(handle, delimiter=delimiter):
                    if row and not (len(row) == 1 and not row[0].strip()):
                        return row, delimiter, encoding
                return [], delimiter, encoding
        except UnicodeDecodeError:
            if encoding == "latin-1":
                raise
    raise ValueError("unsupported delimited text encoding")


def _header_error(names: list[str]) -> str:
    if not names or any(not name for name in names):
        return "blank_column_name"
    if len(set(names)) != len(names):
        return "duplicate_column_names"
    return ""


def _file_version(path: Path) -> tuple[int, int, int]:
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _complete_profiles(path: Path, profiles: list[DatasetProfile], version: tuple) -> list[DatasetProfile]:
    if not any(profile.read_ok for profile in profiles):
        return profiles
    digest = file_digest(path)
    if _file_version(path) != version:
        return [_unreadable(path, path.suffix.lower(), "file_changed_during_profile")]
    for profile in profiles:
        profile.source_sha256 = digest
    return profiles


def profile_file(path: Path) -> list[DatasetProfile]:
    """Reduce one file to profiles. Always a list, never raises.

    The list return type is retained for callers. Excel profiles only its
    first worksheet, matching the converter's default import selection.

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

    # The delimiter that explains a failed read. The header sets it when it
    # can be read (CHANGED 2026-10-26, semicolon CSV).
    delimiter = "\t" if ext in {".tsv", ".tab"} else ","
    try:
        version = _file_version(path)
        if ext == ".dta":
            frame = _read_stata_frame(path)
        elif ext == ".sav":
            frame = _read_sav_frame(path)
        elif ext in _DELIMITED_EXTENSIONS:
            with path.open("rb") as handle:
                prefix = handle.read(4)
            if prefix.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff")):
                return [_unreadable(path, ext, "unsupported_text_encoding:utf16_or_utf32")]
            names, delimiter, encoding = _delimited_header(path)
            if error := _header_error(names):
                return [_unreadable(path, ext, error)]
            # A semicolon file can write 1,5 for one and a half. The
            # conversion reads it with the same mark (decimal_selection).
            from name_lineage import decimal_selection  # noqa: PLC0415
            decimal = decimal_selection(path, delimiter)
            try:
                frame = pd.read_csv(path, sep=delimiter, encoding=encoding,
                                    decimal=decimal.get("decimal", "."))
            except UnicodeDecodeError:
                # A UTF-8 header does not establish the encoding of later
                # rows. The native converter uses the same Latin-1 fallback.
                names, delimiter, encoding = _delimited_header(path, ("latin-1",))
                if error := _header_error(names):
                    return [_unreadable(path, ext, error)]
                frame = pd.read_csv(path, sep=delimiter, encoding=encoding,
                                    decimal=decimal.get("decimal", "."))
            if len(names) != frame.shape[1]:
                return [_unreadable(path, ext, "header_column_count_mismatch")]
            frame.columns = names
        elif ext in {".xlsx", ".xls"}:
            return _complete_profiles(path, _profile_workbook(path, ext), version)
        else:  # pragma: no cover - READABLE_EXTENSIONS and this branch agree
            return [_unreadable(path, ext, f"unsupported_extension:{ext}")]
    except ImportError as exc:
        # pyreadstat is the usual culprit, but pandas also raises ImportError
        # for a missing optional engine (openpyxl on the .xlsx path), so name
        # the library that is actually missing rather than always blaming
        # pyreadstat and sending the reader on a wrong errand.
        library = {".sav": "pyreadstat", ".xlsx": "openpyxl", ".xls": "xlrd"}.get(ext, exc.name or "unknown")
        return [_unreadable(path, ext, f"reader_unavailable:{library}")]
    except Exception as exc:
        if ext in _DELIMITED_EXTENSIONS:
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

    try:
        profile = _profile_frame(path, ext, frame, sheet=None)
        if ext in _DELIMITED_EXTENSIONS:
            profile.source_selection = {"sheet": None, "header_row": 1, "delimiter": delimiter,
                                        "encoding": "UTF-8" if encoding == "utf-8-sig" else "ISO-8859-1",
                                        **decimal}
        del frame  # the whole point: the frame dies here, the profile survives
        return _complete_profiles(path, [profile], version)
    except Exception as exc:
        return [_unreadable(path, ext, f"read_failed:{type(exc).__name__}")]


def _profile_workbook(path: Path, ext: str) -> list[DatasetProfile]:
    """Read the first sheet's original headers, without choosing a nicer sheet."""
    with pd.ExcelFile(path, engine="xlrd" if ext == ".xls" else "openpyxl") as book:
        if not book.sheet_names:
            return [_unreadable(path, ext, "no_data_sheets")]
        sheet = str(book.sheet_names[0])
        header = book.parse(sheet_name=0, header=None, nrows=1, dtype=object, keep_default_na=False)
        if header.empty:
            return [_unreadable(path, ext, "empty_first_sheet", sheet)]
        names = [str(int(value)) if isinstance(value, float) and value.is_integer()
                 else str(value) for value in header.iloc[0]]
        if error := _header_error(names):
            return [_unreadable(path, ext, error, sheet)]
        frame = book.parse(sheet_name=0, header=0)
    if len(names) != frame.shape[1]:
        return [_unreadable(path, ext, "header_column_count_mismatch", sheet)]
    if frame.empty:
        return [_unreadable(path, ext, "first_sheet_has_no_data", sheet)]
    frame.columns = names
    profile = _profile_frame(path, ext, frame, sheet)
    profile.source_selection = {"sheet": sheet, "header_row": 1, "cellrange": "A1"}
    return [profile]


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


@dataclass
class _ColumnAlignment:
    pairs: list[tuple[ColumnProfile, ColumnProfile]] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)
    uncertain: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    blocked: bool = False
    blocked_reason: str = "ambiguous_column_identity"


def _verified_ascii_source(source: DatasetProfile, report: dict) -> bool:
    """ASCII and UTF-8 agree only when the verified input bytes prove it."""
    options = report.get("importer", {}).get("options", {})
    if (options.get("encoding_evidence") != "source_bytes_ascii"
            or "reported_encoding" not in options or options["reported_encoding"] is not None):
        return False
    digest = hashlib.sha256()
    try:
        version = _file_version(source.path)
        with source.path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(_DIGEST_CHUNK_BYTES), b""):
                if not chunk.isascii():
                    return False
                digest.update(chunk)
        return (version == _file_version(source.path)
                and digest.hexdigest() == report.get("source", {}).get("sha256"))
    except OSError:
        return False


def _lineage_alignment(ref: DatasetProfile, other: DatasetProfile) -> _ColumnAlignment | None:
    """A verified full conversion map takes precedence over coincident names."""
    if (ref.ext == ".dta") == (other.ext == ".dta"):
        return None
    target, source = (ref, other) if ref.ext == ".dta" else (other, ref)
    from name_lineage import read_verified_lineage

    report = read_verified_lineage(target.path, source_path=source.path)
    if report.get("status") == "missing":
        return None
    status = report.get("status", "invalid")
    result = _ColumnAlignment()
    if status != "verified":
        result.notes.append(f"conversion_lineage_{status}: no rename mapping was accepted")
        result.notes.extend(str(note) for note in report.get("warnings", []))
        return result
    if any(profile.source_sha256 and profile.source_sha256 != report.get(role, {}).get("sha256")
           for profile, role in ((source, "source"), (target, "target"))):
        result.blocked = True
        result.blocked_reason = "lineage_profile_mismatch"
        result.notes.append("conversion_lineage_profile_mismatch: a file changed since profiling; "
                            "rebuild the profiles before comparing")
        return result
    records = report.get("columns", [])
    selection = report.get("source_selection", {})
    expected_source = [column.name for column in source.columns]
    expected_target = [column.name for column in target.columns]

    def same_selection(key, expected):
        actual = selection.get(key)
        if key != "encoding":
            return actual == expected
        try:
            left, right = codecs.lookup(str(actual)).name, codecs.lookup(str(expected)).name
            # utf-8-sig controls BOM handling in Python, not a different source
            # character set. Other codecs (notably CP1252 and Latin-1) differ.
            left, right = left.removesuffix("-sig"), right.removesuffix("-sig")
            if left == right:
                return True
            if left == "ascii" and right == "utf-8":
                return _verified_ascii_source(source, report)
            return False
        except LookupError:
            return False

    valid = (len(records) == len(expected_source) == len(expected_target)
             and [row.get("source_ordinal") for row in records] == list(range(1, len(records) + 1))
             and [row.get("source_name") for row in records] == expected_source
             and [row.get("target_name") for row in records] == expected_target
             and selection.get("full_table") is True
             and selection.get("order_preserved") is True
             and (source.sheet is None or selection.get("sheet") == source.sheet)
             and all(same_selection(key, value) for key, value in source.source_selection.items()))
    if not valid:
        result.blocked = True
        result.blocked_reason = "lineage_profile_mismatch"
        result.notes.append("conversion_lineage_profile_mismatch: verified mapping does not describe "
                            "the profiled columns and worksheet; rebuild the profiles")
        return result
    source_by_position = list(source.columns)
    target_by_name = {column.name: column for column in target.columns}
    for row, source_column in zip(records, source_by_position):
        target_column = target_by_name[row["target_name"]]
        pair = ((target_column, source_column) if target is ref
                else (source_column, target_column))
        result.pairs.append(pair)
    renamed = [f"{row['source_name']} -> {row['target_name']}" for row in records
               if row["source_name"] != row["target_name"]]
    result.notes.append("verified conversion lineage: " +
                        ("; ".join(renamed) if renamed else "all variable names unchanged"))
    return result


def _column_alignment(ref: DatasetProfile, other: DatasetProfile) -> _ColumnAlignment:
    """Use observed lineage or unique exact names; heuristics only explain gaps."""
    result = _ColumnAlignment()
    ref_counts = Counter(column.name for column in ref.columns)
    other_counts = Counter(column.name for column in other.columns)
    duplicates = {name for name, count in ref_counts.items() if count > 1}
    duplicates.update(name for name, count in other_counts.items() if count > 1)
    if duplicates:
        result.blocked = True
        result.unmatched = [column.name for column in ref.columns]
        result.notes.append("ambiguous_column_identity: duplicate column names: " +
                            ", ".join(sorted(duplicates)))
        return result

    lineage = _lineage_alignment(ref, other)
    if lineage is not None:
        if lineage.pairs or lineage.blocked:
            return lineage
        result.notes.extend(lineage.notes)

    if ref.ext != other.ext:
        # An import may turn A,a into a,a1. The surviving exact name 'a'
        # does not establish which original column it came from. Identical
        # exact-name sets (including a reordered A,a pair) remain safe.
        ref_groups: dict[str, set[str]] = {}
        other_groups: dict[str, set[str]] = {}
        for columns, groups in ((ref.columns, ref_groups), (other.columns, other_groups)):
            for column in columns:
                groups.setdefault(normalize_name(column.name), set()).add(column.name)
        conflicts = [key for key in ref_groups.keys() & other_groups.keys()
                     if ref_groups[key] != other_groups[key]
                     and max(len(ref_groups[key]), len(other_groups[key])) > 1]
        if conflicts:
            result.blocked = True
            result.unmatched = [column.name for column in ref.columns]
            result.notes.append("ambiguous_column_identity: case or whitespace collisions require "
                                "observed conversion lineage: " + ", ".join(sorted(conflicts)))
            return result

    # Reserve every exact match before looking at weaker similarities. A and
    # a remain separate variables even when either file changes column order.
    by_name = {column.name: column for column in other.columns}
    claimed = set()
    for column in ref.columns:
        if column.name in by_name:
            result.pairs.append((column, by_name[column.name]))
            claimed.add(column.name)
        else:
            result.unmatched.append(column.name)
    remaining = [column for column in other.columns if column.name not in claimed]
    if not result.unmatched or not remaining or ref.ext == other.ext == ".dta":
        return result

    ref_safe = stata_name_map([column.name for column in ref.columns])
    other_safe = stata_name_map([column.name for column in other.columns])
    for name in result.unmatched:
        candidates = []
        for candidate in remaining:
            if normalize_name(name) == normalize_name(candidate.name):
                candidates.append(candidate.name)
            elif ((ref.ext == ".dta" and other.ext != ".dta"
                   and name == other_safe.get(candidate.name))
                  or (other.ext == ".dta" and ref.ext != ".dta"
                      and candidate.name == ref_safe.get(name))):
                candidates.append(candidate.name)
        if candidates:
            result.uncertain.append(name)
            label = "ambiguous_column_identity" if len(candidates) > 1 else "unverified_column_identity"
            result.notes.append(f"{label}: {name} may correspond to " + ", ".join(candidates) +
                                "; a predicted rename is not a verified conversion mapping")
        elif ((ref.ext == ".dta" and other.ext != ".dta"
               and any(_needs_stata_rename(column.name) for column in remaining))
              or (other.ext == ".dta" and ref.ext != ".dta" and _needs_stata_rename(name))):
            result.uncertain.append(name)
            result.notes.append(f"unverified_column_identity: {name}; the source may require an "
                                "importer-specific rename, but no verified mapping is available")
    return result


def _align_columns(
    ref: DatasetProfile, other: DatasetProfile
) -> tuple[list[tuple[ColumnProfile, ColumnProfile]], list[str], list[str]]:
    """Compatibility wrapper returning proven pairs, unmatched names, and notes."""
    result = _column_alignment(ref, other)
    return result.pairs, result.unmatched, result.notes


def compare_profiles(ref: DatasetProfile, other: DatasetProfile) -> ComparisonResult:
    """Decide whether two profiles agree, and say why when they do not.

    TWO VERSIONS ARE THE SAME ONLY IF ALL SIX OF THESE PASS. This list is the
    specification, not an implementation detail, and every one of the six sets
    the verdict:

      1. same number of rows
      2. same number of columns
      3. unique exact variable names, or a verified observed conversion map;
         predicted renames remain unresolved (see _column_alignment)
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

    Hard reasons establish measured differences. When column identity is
    ambiguous or requires an unverified rename, the result is not_checked.
    Weak reasons record evidence outside the six criteria, such as distinct
    counts. Notes explain accepted lineage and unresolved correspondence.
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

    alignment = _column_alignment(ref, other)
    notes.extend(alignment.notes)
    if alignment.blocked:
        return ComparisonResult("not_checked", alignment.blocked_reason, notes=notes)
    for name in alignment.unmatched:
        if name not in alignment.uncertain:
            hard.append(f"unaligned_column: {name}")

    # Criterion 6, with the one deliberate format asymmetry in this module. Both
    # .dta and .sav can represent a missing value natively, so between them a
    # missing-count difference means data changed and is hard. A CSV or an Excel
    # sheet cannot, see MISSING_COUNT_STRICT_FOR_DELIMITED for why.
    missing_is_hard = MISSING_COUNT_STRICT_FOR_DELIMITED or (
        ref.ext in _MISSING_CAPABLE_EXTENSIONS and other.ext in _MISSING_CAPABLE_EXTENSIONS
    )

    for a, b in alignment.pairs:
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
    if alignment.uncertain:
        return ComparisonResult("not_checked", "unverified_column_identity", [], weak, notes)
    return ComparisonResult("agrees", "", [], weak, notes)


# --------------------------------------------------------------------------
# Possible alternate representations
# --------------------------------------------------------------------------
#
# compare_profiles answers "are these two copies the same data?" with the
# six strict criteria. This section answers a weaker question: "can these
# two files be one dataset stored in two ways?" One file can hold raw codes,
# a second the text labels in place of the codes, and a third value labels.
# The strict comparison rejects each pair, and correctly so. But
# harmonization must not merge or append them.
#
# The answer is a hold for a person and never a claim that the files agree.
# The result has no verdict and never uses the word agrees. Matching
# dimensions alone are not enough, because two unrelated files can have the
# same row and column counts. So the variable names must also correspond,
# and most numeric columns must agree.

# A pair is a possible alternate representation only when every one of
# these holds, and the row and column counts are equal.
VARIANT_MIN_NAME_SHARE = 0.95
VARIANT_MIN_NUMERIC = 5
VARIANT_MIN_NUMERIC_SHARE = 0.80

# The UTF-8 byte order mark (EF BB BF) read as Latin-1 or cp1252. It shows
# at the start of the first header of a file that a program decoded with
# the wrong code page.
_BOM_ARTIFACT = "\u00ef\u00bb\u00bf"
_BOM_ARTIFACT_SHORT = "\u00ef"

_NUMERIC_STATS = ("mean", "median", "vmin", "vmax")
_STAT_WORDS = {"mean": "mean", "median": "median", "vmin": "min", "vmax": "max"}
_LENGTH_STATS = ("len_p25", "len_p50", "len_p75")

# One short phrase per kind of difference, in the order a reader needs
# them. A phrase names a kind and never holds a data value. The conversion
# hold and the data check use the same words.
VARIANT_DIFFERENCE_WORDS = {
    "codes_vs_labels": "category storage",
    "numeric_vs_text": "numeric and text storage",
    "unmatched_variable": "variable names",
    "missing_count": "missing counts",
    "numeric_summary": "numeric summaries",
    "distinct_count": "distinct counts",
    "text_length": "text lengths",
}
# What a line of the report adds to a short phrase, where the phrase alone
# does not say enough.
_VARIANT_LINE_DETAIL = {
    "codes_vs_labels": " (codes in one file, text labels in the other)",
    "numeric_vs_text": " (numbers in one file, text in the other)",
    "unmatched_variable": " without a unique match",
}


def stata_header(path: Path) -> tuple[int | None, list[str]] | None:
    """(the row count, the variable names) of a .dta, or None.

    This reads the header only, so it costs almost nothing on a large file.
    The data check uses it to shortlist pairs before it builds a full
    profile. The reader is the pandas reader of _read_stata_frame, so the
    names decode the same way as in a profile. None means the file cannot
    be read. The row count is a private attribute of that reader, so it is
    None when a pandas version does not have it. The caller then builds
    the profile instead.
    """
    try:
        with pd.io.stata.StataReader(str(path)) as reader:
            names = [str(name) for name in reader.variable_labels()]
            rows = getattr(reader, "_nobs", None)
    except Exception:
        return None
    if not isinstance(rows, (int, np.integer)) or isinstance(rows, bool):
        return None, names
    return int(rows), names


def _variant_key(name: str, first: bool) -> str:
    """A variable name reduced by the safe normalization only.

    The normalization removes surrounding whitespace, a leading U+FEFF and
    case. On the first variable name it also removes the visible byte order
    mark artifact. It removes no other character and does no fuzzy match.
    """
    text = str(name).strip().lstrip("\ufeff").strip()
    if first and text.startswith(_BOM_ARTIFACT):
        text = text[len(_BOM_ARTIFACT):].strip()
    return text.casefold()


def variant_name_pairs(names_a: list[str], names_b: list[str]) -> list[tuple[int, int]]:
    """The one-to-one name correspondence, as (position in a, position in b).

    A normalized name that two columns of one file share is unmatched in
    both files, because a correspondence must be one to one.
    """
    keys_a = [_variant_key(name, i == 0) for i, name in enumerate(names_a)]
    keys_b = [_variant_key(name, i == 0) for i, name in enumerate(names_b)]
    # Some programs keep only the first character of the artifact. That
    # "ï" is removed only when the rest of the name then matches exactly
    # one name in the other file. The rest must match no other name in its
    # own file.
    for keys, other in ((keys_a, keys_b), (keys_b, keys_a)):
        if keys and keys[0].startswith(_BOM_ARTIFACT_SHORT) and keys[0] not in other:
            rest = keys[0][len(_BOM_ARTIFACT_SHORT):]
            if rest and other.count(rest) == 1 and rest not in keys[1:]:
                keys[0] = rest
    count_a, count_b = Counter(keys_a), Counter(keys_b)
    position_b = {key: j for j, key in enumerate(keys_b) if count_b[key] == 1}
    return [(i, position_b[key]) for i, key in enumerate(keys_a)
            if count_a[key] == 1 and key in position_b]


def variant_names_correspond(names_a: list[str], names_b: list[str]) -> bool:
    """Whether two name lists pass the name rule of compare_possible_variants.

    The data check asks this of two file headers before it profiles either
    file, so a pair with unrelated names is never read in full.
    """
    return (len(names_a) == len(names_b) > 0
            and len(variant_name_pairs(names_a, names_b)) >= VARIANT_MIN_NAME_SHARE * len(names_a))


def _variant_alignment(
    a: DatasetProfile, b: DatasetProfile
) -> tuple[list[tuple[ColumnProfile, ColumnProfile]], list[str], list[str]]:
    """(one-to-one column pairs, unmatched names in a, unmatched names in b)."""
    positions = variant_name_pairs([c.name for c in a.columns], [c.name for c in b.columns])
    paired_a = {i for i, _ in positions}
    paired_b = {j for _, j in positions}
    pairs = [(a.columns[i], b.columns[j]) for i, j in positions]
    unmatched_a = [c.name for i, c in enumerate(a.columns) if i not in paired_a]
    unmatched_b = [c.name for j, c in enumerate(b.columns) if j not in paired_b]
    return pairs, unmatched_a, unmatched_b


def _column_differences(ca: ColumnProfile, cb: ColumnProfile) -> tuple[list[dict], bool, bool]:
    """(differences, comparable numeric column, agrees) for one column pair.

    Every difference names the variable and the kind of difference. A count
    goes with it where a count exists. A mean, a median, a minimum, a
    maximum or a text value never does.
    """
    label = ca.name if ca.name == cb.name else f"{ca.name}/{cb.name}"
    found: list[dict] = []
    if ca.kind != cb.kind and "empty" not in (ca.kind, cb.kind):
        lengths_agree = all(numbers_agree(getattr(ca, s), getattr(cb, s)) for s in _LENGTH_STATS)
        # A category code and its label have the same number of distinct
        # values and different lengths. A number stored as text keeps its
        # length, so it is the other kind.
        labels = ca.n_distinct == cb.n_distinct and not lengths_agree
        found.append({"kind": "codes_vs_labels" if labels else "numeric_vs_text",
                      "variable": label, "a": ca.kind, "b": cb.kind})
    if ca.n_missing != cb.n_missing:
        found.append({"kind": "missing_count", "variable": label,
                      "a": ca.n_missing, "b": cb.n_missing})
    comparable = agrees = False
    if ca.kind == cb.kind == "numeric":
        stats = [s for s in _NUMERIC_STATS if not numbers_agree(getattr(ca, s), getattr(cb, s))]
        if stats:
            found.append({"kind": "numeric_summary", "variable": label,
                          "statistics": [_STAT_WORDS[s] for s in stats]})
        comparable = all(getattr(c, s) is not None for c in (ca, cb) for s in _NUMERIC_STATS)
        agrees = comparable and not stats and ca.n_missing == cb.n_missing
    if ca.kind == cb.kind == "text" and not all(
            numbers_agree(getattr(ca, s), getattr(cb, s)) for s in _LENGTH_STATS):
        found.append({"kind": "text_length", "variable": label})
    if ca.n_distinct is not None and cb.n_distinct is not None and ca.n_distinct != cb.n_distinct:
        found.append({"kind": "distinct_count", "variable": label,
                      "a": ca.n_distinct, "b": cb.n_distinct})
    return found, comparable, agrees


def compare_possible_variants(a: DatasetProfile, b: DatasetProfile) -> dict[str, Any]:
    """Whether two profiles can be two representations of one dataset.

    Returns ``{"is_possible_variant", "evidence", "differences",
    "measures"}``. The evidence and the differences hold names, counts and
    kinds only, never a data value. "measures" holds the counts behind the
    evidence, for a caller that writes its own sentence.

    A pair is a possible variant only when all of these hold:

      1. the row counts are equal
      2. the column counts are equal
      3. at least 95% of the columns have a unique correspondence after the
         safe name normalization (see _variant_key)
      4. at least five aligned numeric columns can be compared
      5. at least 80% of those agree on the mean, the median, the minimum,
         the maximum and the missing count, with the tolerances of
         numbers_agree

    This function does not change compare_profiles, and it is not a weaker
    form of it. A pair that passes here is still not called equal.
    """
    evidence: list[str] = []
    differences: list[dict] = []
    measures = {"rows": a.n_rows, "columns": a.n_cols, "corresponding": 0,
                "comparable_numeric": 0, "agreeing_numeric": 0}
    result = {"is_possible_variant": False, "evidence": evidence,
              "differences": differences, "measures": measures}
    if not a.read_ok or not b.read_ok:
        evidence.append("not compared: a file could not be read")
        return result
    if a.n_rows != b.n_rows:
        evidence.append(f"row counts differ: {a.n_rows:,} and {b.n_rows:,}")
        return result
    evidence.append(f"same row count: {a.n_rows:,}")
    if a.n_cols != b.n_cols or len(a.columns) != len(b.columns):
        evidence.append(f"column counts differ: {a.n_cols:,} and {b.n_cols:,}")
        return result
    evidence.append(f"same column count: {a.n_cols:,}")
    if not a.columns:
        return result

    pairs, unmatched_a, unmatched_b = _variant_alignment(a, b)
    for side, names in (("a", unmatched_a), ("b", unmatched_b)):
        differences.extend({"kind": "unmatched_variable", "variable": name, "side": side}
                           for name in names)
    comparable = agreeing = 0
    for ca, cb in pairs:
        found, is_comparable, agrees = _column_differences(ca, cb)
        differences.extend(found)
        comparable += is_comparable
        agreeing += agrees
    measures.update(corresponding=len(pairs), comparable_numeric=comparable,
                    agreeing_numeric=agreeing)
    evidence.append(f"{len(pairs):,} of {len(a.columns):,} variables correspond "
                    "after safe name normalization")
    evidence.append(f"{agreeing:,} of {comparable:,} comparable numeric variables agree "
                    "on mean, median, min, max and missing count")
    order = list(VARIANT_DIFFERENCE_WORDS)
    differences.sort(key=lambda d: order.index(d["kind"]))
    result["is_possible_variant"] = (
        len(pairs) >= VARIANT_MIN_NAME_SHARE * len(a.columns)
        and comparable >= VARIANT_MIN_NUMERIC
        and agreeing >= VARIANT_MIN_NUMERIC_SHARE * comparable
    )
    return result


def variant_difference_kinds(differences: list[dict]) -> list[str]:
    """The kinds of difference in a result, as short phrases, in order."""
    kinds = list(dict.fromkeys(str(d.get("kind", "")) for d in differences))
    return [VARIANT_DIFFERENCE_WORDS[k] for k in VARIANT_DIFFERENCE_WORDS if k in kinds]


def variant_difference_lines(differences: list[dict], names: tuple[str, str] = ("a", "b"),
                             shown: int = 3) -> list[str]:
    """One value-free line per kind of difference, for a report or a screen.

    ``names`` are the two file names, in the order of the comparison. Each
    line names at most ``shown`` variables and counts the rest. A count
    appears where the difference is a count.
    """
    lines: list[str] = []
    for kind, words in VARIANT_DIFFERENCE_WORDS.items():
        items = [d for d in differences if d.get("kind") == kind]
        if not items:
            continue
        parts = []
        for item in items[:shown]:
            name = str(item.get("variable", ""))
            if kind in ("missing_count", "distinct_count"):
                parts.append(f"{name} ({int(item['a']):,} in {names[0]}, "
                             f"{int(item['b']):,} in {names[1]})")
            elif kind == "numeric_summary":
                parts.append(f"{name} ({', '.join(item.get('statistics', []))})")
            elif kind == "unmatched_variable":
                side = names[0] if item.get("side") == "a" else names[1]
                parts.append(f"{name} (in {side})")
            else:
                parts.append(name)
        more = len(items) - shown
        tail = f", and {more} more" if more > 0 else ""
        lines.append(f"{words}{_VARIANT_LINE_DETAIL.get(kind, '')}: {len(items)} "
                     f"variable(s): {', '.join(parts)}{tail}")
    return lines


def and_join(items: list[str]) -> str:
    """"a", "a and b", or "a, b and c"."""
    items = [str(item) for item in items]
    if len(items) < 2:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Print one file's dataset profile(s) as JSON.")
    parser.add_argument("file", type=Path, help="Path to a .dta/.sav/.csv/.tsv/.tab/.txt/.xlsx/.xls file")
    args = parser.parse_args()

    profiles = profile_file(args.file.resolve())
    print(json.dumps([dataclasses.asdict(p) for p in profiles], indent=2, default=str))


if __name__ == "__main__":
    main()
