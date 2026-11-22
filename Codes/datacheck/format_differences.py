#!/usr/bin/env python3
"""Explain the small differences between two formats of one dataset.

data-check compares the formats of one dataset name by their profiles
(``data_check.compare_pair``). When two formats disagree, the report says
which criteria failed, but it cannot say why. Many of these pairs differ
only in a way that changes no harmonized value. The owner, 2026-11-19: "If
the difference is simply just character difference, like 18 numeric vs 19
char string, then its negligible if the 0 in the beginning that makes teh
difference. Otherwise, it should flag."

This module reads both files of each pair that disagrees, on this machine,
and compares them cell by cell. It knows three small differences:

* a type only: a number in one file and text with the same number in the
  other file;
* leading zeros: "018" against "18" or against the number 18;
* spaces at the end: "abc  " against "abc".

A pair is negligible when each difference is one of these three. A pair
with no difference at all is the same. Each other pair needs a review, and
the result lists what is left as counts: the columns that differ, the rows
that differ in each column, and the kind of each difference.

No data value leaves this module. A result holds file names, column names,
types and counts. A read problem keeps only the name of the error. The
caller can send a result to a model (``PairDifference.payload``).

The comparison holds the two files of one pair in memory at the same time.
data-check reads one file at a time, and this module reads two. It runs
only on the pairs that disagree, after data-check, and only when the
FORMATS block of harmonization-prep asks for it.

Rows are compared by their position, because a conversion keeps the order
of the rows. Columns are paired by name: the same name first, then the same
name in other capitals or spaces, then the name that Stata gives a source
column. A column that finds no partner is a difference that is left.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from pandas.api.types import is_datetime64_any_dtype, is_numeric_dtype

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import dataset_profile as dp  # noqa: E402

# The three small kinds, in the order a person reads them.
TYPE = "type"
LEADING_ZEROS = "leading_zeros"
TRAILING_SPACES = "trailing_spaces"
SMALL_KINDS = (TYPE, LEADING_ZEROS, TRAILING_SPACES)

# The kinds that are left for a review.
OTHER_VALUES = "other_values"
MISSING_IN_ONE = "missing_in_one"
LEFT_KINDS = (OTHER_VALUES, MISSING_IN_ONE)

# The result of a pair.
SAME = "same"
NEGLIGIBLE = "negligible"
REVIEW = "review"
NOT_READ = "not_read"

# The types of a column, as the payload names them.
NUMBER = "number"
TEXT = "text"
DATE = "date"

# Two numbers of one cell agree only when they are equal. The one
# exception is a column that a file stores as a Stata float (single
# precision). A float holds about seven digits, so the decimal 0.1 of a
# .csv is 0.100000001490116 in a float .dta. Such a cell agrees when the
# float of the other value is the float of the cell. An integer never takes
# this exception: a float cannot hold an integer above 16,777,216, and an
# ID that a float changed is another value. The owner, 2026-11-19: a
# difference other than the small kinds "should flag".

# The texts that pandas reads as missing in a delimited file. data-check
# reads a .csv with pandas and its default missing texts, so this module
# reads them as missing too, and the two see the same cells.
CSV_MISSING = frozenset({
    "", "#N/A", "#N/A N/A", "#NA", "-1.#IND", "-1.#QNAN", "-NaN", "-nan",
    "1.#IND", "1.#QNAN", "<NA>", "N/A", "NA", "NULL", "NaN", "None", "n/a",
    "nan", "null"})

DELIMITED = {".csv", ".tsv", ".tab", ".txt"}
WORKBOOK = {".xlsx", ".xls"}


class NotRead(Exception):
    """A file of a pair that this module cannot read. The text is a short
    code word, never a data value."""


# ---------------------------------------------------------------------------
# the results
# ---------------------------------------------------------------------------


@dataclass
class ColumnDifference:
    """One column that differs between the two files of a pair.

    ``rows`` counts the rows that differ in this column in any way, and
    ``kinds`` counts the rows of each kind. A column of the kind "type"
    counts each row that holds a value in both files."""

    name_a: str
    name_b: str
    type_a: str
    type_b: str
    rows: int = 0
    kinds: dict[str, int] = field(default_factory=dict)

    @property
    def left(self) -> bool:
        return any(self.kinds.get(kind) for kind in LEFT_KINDS)


@dataclass
class PairDifference:
    """The result for one pair of formats that disagrees.

    File A is the file that data-check compared the other format against:
    the .dta of Data/Stata when there is one. The paths stay on this
    machine. ``payload`` leaves them out."""

    dataset: str
    file_a: str
    folder_a: str
    file_b: str
    folder_b: str
    path_a: Path
    path_b: Path
    status: str = SAME
    rows_a: int = 0
    rows_b: int = 0
    columns_a: int = 0
    columns_b: int = 0
    rows_compared: int = 0
    columns_compared: int = 0
    renamed: int = 0
    columns: list[ColumnDifference] = field(default_factory=list)
    only_in_a: list[str] = field(default_factory=list)
    only_in_b: list[str] = field(default_factory=list)
    problem: str = ""

    @property
    def negligible(self) -> bool:
        """True for a pair with only small differences, or with none."""
        return self.status in (SAME, NEGLIGIBLE)

    @property
    def row_gap(self) -> int:
        return abs(self.rows_a - self.rows_b)

    def totals(self, kinds: tuple[str, ...]) -> dict[str, dict[str, int]]:
        """For each kind of ``kinds`` that occurs: the columns and the rows
        of that kind."""
        found: dict[str, dict[str, int]] = {}
        for kind in kinds:
            columns = [column for column in self.columns
                       if column.kinds.get(kind)]
            if columns:
                found[kind] = {"columns": len(columns),
                               "rows": sum(column.kinds[kind]
                                           for column in columns)}
        return found

    @property
    def small(self) -> dict[str, dict[str, int]]:
        return self.totals(SMALL_KINDS)

    @property
    def left(self) -> dict[str, dict[str, int]]:
        return self.totals(LEFT_KINDS)

    def payload(self, column_limit: int = 40) -> dict[str, Any]:
        """Names, types and counts, for a model. No data value and no path.

        At most ``column_limit`` columns are listed one by one, and the
        payload counts the rest, so a wide dataset gives a short request."""
        listed = [{"column_a": column.name_a, "column_b": column.name_b,
                   "type_a": column.type_a, "type_b": column.type_b,
                   "rows_that_differ": column.rows,
                   "kinds": dict(column.kinds)}
                  for column in self.columns[:column_limit]]
        return {
            "dataset": self.dataset,
            "file_a": {"name": self.file_a, "folder": f"Data/{self.folder_a}",
                       "format": Path(self.file_a).suffix.lower(),
                       "rows": self.rows_a, "columns": self.columns_a},
            "file_b": {"name": self.file_b, "folder": f"Data/{self.folder_b}",
                       "format": Path(self.file_b).suffix.lower(),
                       "rows": self.rows_b, "columns": self.columns_b},
            "rows_compared": self.rows_compared,
            "columns_compared": self.columns_compared,
            "columns_paired_by_a_changed_name": self.renamed,
            "explained_by_code": self.small,
            "left": self.left,
            "columns_only_in_file_a": list(self.only_in_a),
            "columns_only_in_file_b": list(self.only_in_b),
            "columns_that_differ": listed,
            "columns_not_listed": max(0, len(self.columns) - column_limit),
            "read_problem": self.problem,
        }


# ---------------------------------------------------------------------------
# reading one file
# ---------------------------------------------------------------------------


@dataclass
class Table:
    """The cells of one file and the type of each column.

    ``frame`` holds floats for a number column, strings for a text column
    ("" for a missing text) and datetimes for a date column."""

    frame: pd.DataFrame
    types: dict[str, str]
    decimal: str = "."
    # The number columns that the file stores as a float (single
    # precision). Only a .dta holds such columns.
    single: frozenset[str] = frozenset()


def _type_of(series: pd.Series) -> str:
    if is_datetime64_any_dtype(series):
        return DATE
    if is_numeric_dtype(series) and not series.dtype == bool:
        return NUMBER
    return TEXT


def _number_text(value: Any) -> str:
    """A number of a workbook cell as text: 18.0 reads "18"."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _as_text(series: pd.Series) -> pd.Series:
    """Each cell as a string, with "" for a missing cell."""
    filled = series.astype(object).where(series.notna(), "")
    # A text column of a .dta holds strings only, and this test runs in C.
    # Only a column with numbers between its strings takes the slow path.
    if pd.api.types.infer_dtype(filled, skipna=True) in ("string", "empty"):
        return filled

    def one(value: Any) -> str:
        if value is None:
            return ""
        if isinstance(value, float) and np.isnan(value):
            return ""
        if value is pd.NaT:
            return ""
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return _number_text(value)
        return str(value)

    return series.map(one).astype(object)


def _parse_numbers(texts: pd.Series, decimal: str) -> pd.Series:
    if decimal and decimal != ".":
        texts = texts.str.replace(decimal, ".", regex=False)
    return pd.to_numeric(texts, errors="coerce")


def _delimited_frame(path: Path) -> tuple[pd.DataFrame, dict[str, str], str]:
    """A delimited file as text, then each column that holds only numbers
    as numbers. pandas makes the same choice in data-check, so a column of
    "018" is the number 18 there and here."""
    from name_lineage import decimal_selection  # noqa: PLC0415

    with path.open("rb") as handle:
        prefix = handle.read(4)
    if prefix.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff")):
        raise NotRead("unsupported_text_encoding")
    names, delimiter, encoding = dp._delimited_header(path)
    if dp._header_error(names):
        raise NotRead(dp._header_error(names))
    decimal = decimal_selection(path, delimiter).get("decimal", ".")
    options = dict(sep=delimiter, dtype=str, keep_default_na=False,
                   na_filter=False)
    try:
        frame = pd.read_csv(path, encoding=encoding, **options)
    except UnicodeDecodeError:
        frame = pd.read_csv(path, encoding="latin-1", **options)
    if len(names) != frame.shape[1]:
        raise NotRead("header_column_count_mismatch")
    frame.columns = names
    types: dict[str, str] = {}
    for name in names:
        texts = frame[name].astype(str)
        missing = texts.isin(CSV_MISSING)
        texts = texts.where(~missing, "")
        filled = texts != ""
        numbers = _parse_numbers(texts.where(filled, None), decimal)
        if filled.any() and bool(numbers[filled].notna().all()):
            frame[name] = numbers.where(filled, np.nan).astype(float)
            types[name] = NUMBER
        else:
            frame[name] = texts.astype(object)
            types[name] = TEXT
    return frame, types, decimal


def _workbook_frame(path: Path, ext: str) -> tuple[pd.DataFrame, dict[str, str]]:
    """The first sheet, as data-check reads it, with each cell as stored."""
    engine = "xlrd" if ext == ".xls" else "openpyxl"
    with pd.ExcelFile(path, engine=engine) as book:
        if not book.sheet_names:
            raise NotRead("no_data_sheets")
        header = book.parse(sheet_name=0, header=None, nrows=1, dtype=object,
                            keep_default_na=False)
        if header.empty:
            raise NotRead("empty_first_sheet")
        names = [_number_text(value) for value in header.iloc[0]]
        if dp._header_error(names):
            raise NotRead(dp._header_error(names))
        frame = book.parse(sheet_name=0, header=0, dtype=object)
    if len(names) != frame.shape[1]:
        raise NotRead("header_column_count_mismatch")
    frame.columns = names
    types: dict[str, str] = {}
    for name in names:
        values = frame[name]
        present = values[values.notna()]
        if len(present) and all(isinstance(value, (int, float))
                                and not isinstance(value, bool)
                                for value in present):
            frame[name] = pd.to_numeric(values, errors="coerce").astype(float)
            types[name] = NUMBER
        elif len(present) and all(isinstance(value, pd.Timestamp)
                                  for value in present):
            frame[name] = pd.to_datetime(values, errors="coerce")
            types[name] = DATE
        else:
            frame[name] = _as_text(values)
            types[name] = TEXT
    return frame, types


def read_table(path: Path | str) -> Table:
    """Read one file of a pair. Raises NotRead with a code word."""
    path = Path(path)
    ext = path.suffix.lower()
    if not path.is_file():
        raise NotRead("file_not_found")
    try:
        if ext in DELIMITED:
            frame, types, decimal = _delimited_frame(path)
            return Table(frame, types, decimal)
        if ext in WORKBOOK:
            frame, types = _workbook_frame(path, ext)
            return Table(frame, types)
        if ext == ".dta":
            frame = dp._read_stata_frame(path)
        elif ext == ".sav":
            frame = dp._read_sav_frame(path)
        else:
            raise NotRead(f"unsupported_extension:{ext or 'none'}")
    except NotRead:
        raise
    except ImportError as error:
        raise NotRead(f"reader_unavailable:{error.name or 'unknown'}") from None
    except Exception as error:  # noqa: BLE001 - a bad file is one result
        # Only the name of the error: its text can quote a cell.
        raise NotRead(f"read_failed:{type(error).__name__}") from None
    frame.columns = [str(name) for name in frame.columns]
    types = {}
    single = set()
    for name in frame.columns:
        kind = _type_of(frame[name])
        types[name] = kind
        if kind == TEXT:
            frame[name] = _as_text(frame[name])
        elif kind == NUMBER:
            if frame[name].dtype == np.float32:
                single.add(name)
            frame[name] = frame[name].astype(float)
    return Table(frame, types, single=frozenset(single))


# ---------------------------------------------------------------------------
# the comparison of two tables
# ---------------------------------------------------------------------------


def pair_columns(names_a: list[str], names_b: list[str], *,
                 stata_a: bool = False, stata_b: bool = False
                 ) -> tuple[list[tuple[str, str]], list[str], list[str], int]:
    """(the pairs of names, the names only in A, the names only in B, the
    number of pairs that a changed name made).

    The same name pairs first. Then the same name in other capitals or
    spaces, when it is the one such name on each side. Then the name that
    Stata gives a source column (dataset_profile.stata_name_map), when
    one file is a .dta and the other is not."""
    pairs: list[tuple[str, str]] = []
    set_b = set(names_b)
    for name in names_a:
        if name in set_b:
            pairs.append((name, name))
    taken_a = {a for a, _ in pairs}
    taken_b = {b for _, b in pairs}
    rest_a = [name for name in names_a if name not in taken_a]
    rest_b = [name for name in names_b if name not in taken_b]
    renamed = 0

    def match(key_a: dict[str, str], key_b: dict[str, str]) -> None:
        nonlocal rest_a, rest_b, renamed
        by_key_a: dict[str, list[str]] = {}
        by_key_b: dict[str, list[str]] = {}
        for name in rest_a:
            by_key_a.setdefault(key_a.get(name, name), []).append(name)
        for name in rest_b:
            by_key_b.setdefault(key_b.get(name, name), []).append(name)
        for key, found_a in by_key_a.items():
            found_b = by_key_b.get(key) or []
            if len(found_a) == 1 and len(found_b) == 1:
                pairs.append((found_a[0], found_b[0]))
                renamed += 1
        paired_a = {a for a, _ in pairs}
        paired_b = {b for _, b in pairs}
        rest_a = [name for name in rest_a if name not in paired_a]
        rest_b = [name for name in rest_b if name not in paired_b]

    if rest_a and rest_b:
        match({name: dp.normalize_name(name) for name in rest_a},
              {name: dp.normalize_name(name) for name in rest_b})
    if rest_a and rest_b and stata_a != stata_b:
        if stata_a:
            match({name: name for name in rest_a},
                  dp.stata_name_map(list(names_b)))
        else:
            match(dp.stata_name_map(list(names_a)),
                  {name: name for name in rest_b})
    return pairs, rest_a, rest_b, renamed


_LEADING_ZEROS = r"^0+(?=\d)"


def _count(mask: pd.Series | np.ndarray) -> int:
    return int(np.asarray(mask, dtype=bool).sum())


def _same(a: np.ndarray, b: np.ndarray, *, single_a: bool = False,
          single_b: bool = False) -> np.ndarray:
    """True for each cell where the two numbers are the same value.

    Two numbers are the same value when they are equal. When only one
    column is a float (single precision), a cell of it is also the same
    as a value that is not an integer and that a float stores as that
    cell: the decimal 0.1 against the float 0.1."""
    with np.errstate(invalid="ignore", over="ignore"):
        same = a == b
        if single_a == single_b:
            return same
        stored, other = (a, b) if single_a else (b, a)
        as_float = other.astype(np.float32).astype(float)
        integer = np.isfinite(other) & (np.floor(other) == other)
        return same | ((as_float == stored) & ~integer)


def _numbers(series: pd.Series) -> np.ndarray:
    return np.asarray(pd.to_numeric(series, errors="coerce"), dtype=float)


def _texts(series: pd.Series) -> pd.Series:
    return series.astype(object).where(series.notna(), "").astype(str)


def _compare_numbers(a: pd.Series, b: pd.Series, *, single_a: bool = False,
                     single_b: bool = False) -> tuple[dict[str, int], int]:
    va, vb = _numbers(a), _numbers(b)
    miss_a, miss_b = np.isnan(va), np.isnan(vb)
    same = (miss_a & miss_b) | (~miss_a & ~miss_b & _same(
        va, vb, single_a=single_a, single_b=single_b))
    differ = ~same
    one = differ & (miss_a ^ miss_b)
    return ({MISSING_IN_ONE: _count(one), OTHER_VALUES: _count(differ & ~one)},
            _count(differ))


def _compare_texts(a: pd.Series, b: pd.Series) -> tuple[dict[str, int], int]:
    ta, tb = _texts(a), _texts(b)
    differ = (ta != tb).to_numpy()
    ra, rb = ta.str.rstrip(" "), tb.str.rstrip(" ")
    za = ra.str.replace(_LEADING_ZEROS, "", regex=True)
    zb = rb.str.replace(_LEADING_ZEROS, "", regex=True)
    explained = differ & (za == zb).to_numpy()
    spaces = explained & ((ta.str.len() - ra.str.len())
                          != (tb.str.len() - rb.str.len())).to_numpy()
    zeros = explained & ((ra.str.len() - za.str.len())
                         != (rb.str.len() - zb.str.len())).to_numpy()
    rest = differ & ~explained
    one = rest & ((ra == "") ^ (rb == "")).to_numpy()
    return ({TRAILING_SPACES: _count(spaces), LEADING_ZEROS: _count(zeros),
             MISSING_IN_ONE: _count(one), OTHER_VALUES: _count(rest & ~one)},
            _count(differ))


def _compare_number_text(numbers: pd.Series, texts: pd.Series,
                         decimal: str, *, single: bool = False
                         ) -> tuple[dict[str, int], int]:
    """A number column against a text column. The type differs in each
    row that holds a value in both files, so each such row differs.
    ``single`` is True when the number column is a float."""
    value = _numbers(numbers)
    text = _texts(texts)
    trimmed = text.str.rstrip(" ")
    bare = trimmed.str.replace(_LEADING_ZEROS, "", regex=True)
    # pandas reads " 18" as 18. A space at the start is not one of the
    # small kinds, so such a text does not count as the number.
    clean = (bare == bare.str.strip()) & (bare != "")
    parsed = np.asarray(_parse_numbers(bare.where(clean, None), decimal),
                        dtype=float)
    no_number = np.isnan(value)
    no_text = (trimmed == "").to_numpy()
    both_missing = no_number & no_text
    matched = ~no_number & ~np.isnan(parsed) & _same(parsed, value,
                                                     single_b=single)
    explained = both_missing | matched
    spaces = explained & (trimmed.str.len() != text.str.len()).to_numpy()
    zeros = matched & (bare.str.len() != trimmed.str.len()).to_numpy()
    rest = ~explained
    one = rest & (no_number ^ no_text)
    differ = matched | rest | spaces
    return ({TYPE: _count(matched), TRAILING_SPACES: _count(spaces),
             LEADING_ZEROS: _count(zeros), MISSING_IN_ONE: _count(one),
             OTHER_VALUES: _count(rest & ~one)}, _count(differ))


def _compare_other(a: pd.Series, b: pd.Series, same_type: bool
                   ) -> tuple[dict[str, int], int]:
    """Dates, or a date against another type: equal cells only."""
    miss_a, miss_b = a.isna().to_numpy(), b.isna().to_numpy()
    if same_type:
        equal = (a == b).to_numpy()
    else:
        equal = np.zeros(len(a), dtype=bool)
    same = (miss_a & miss_b) | equal
    differ = ~same
    one = differ & (miss_a ^ miss_b)
    return ({MISSING_IN_ONE: _count(one), OTHER_VALUES: _count(differ & ~one)},
            _count(differ))


def _empty(series: pd.Series, kind: str) -> bool:
    if kind == TEXT:
        return bool((_texts(series) == "").all())
    return bool(series.isna().all())


def _as_type(series: pd.Series, kind: str) -> pd.Series:
    """An empty column in the form of ``kind``: NaN, "" or NaT."""
    if kind == NUMBER:
        return pd.Series(np.full(len(series), np.nan))
    if kind == TEXT:
        return pd.Series([""] * len(series), dtype=object)
    return pd.Series(pd.NaT, index=range(len(series)))


def compare_columns(a: pd.Series, type_a: str, b: pd.Series, type_b: str,
                    *, decimal_a: str = ".", decimal_b: str = ".",
                    single_a: bool = False, single_b: bool = False
                    ) -> tuple[dict[str, int], int]:
    """(the rows of each kind, the rows that differ) in one pair of
    columns of equal length.

    ``single_a`` and ``single_b`` are True for a number column that its
    file stores as a float (single precision). A column with no value at
    all fits any type, so it takes the type of the other column and adds
    no "type" difference."""
    a = a.reset_index(drop=True)
    b = b.reset_index(drop=True)
    if type_a != type_b and _empty(a, type_a):
        a, type_a = _as_type(a, type_b), type_b
    elif type_a != type_b and _empty(b, type_b):
        b, type_b = _as_type(b, type_a), type_a
    if type_a == type_b == NUMBER:
        found, rows = _compare_numbers(a, b, single_a=single_a,
                                       single_b=single_b)
    elif type_a == type_b == TEXT:
        found, rows = _compare_texts(a, b)
    elif {type_a, type_b} == {NUMBER, TEXT}:
        if type_a == NUMBER:
            found, rows = _compare_number_text(a, b, decimal_b,
                                               single=single_a)
        else:
            found, rows = _compare_number_text(b, a, decimal_a,
                                               single=single_b)
    else:
        found, rows = _compare_other(a, b, type_a == type_b)
    return {kind: count for kind, count in found.items() if count}, rows


def compare_tables(a: Table, b: Table, result: PairDifference, *,
                   stata_a: bool = False, stata_b: bool = False
                   ) -> PairDifference:
    """Fill ``result`` with the differences of two tables."""
    names_a = [str(name) for name in a.frame.columns]
    names_b = [str(name) for name in b.frame.columns]
    result.rows_a, result.rows_b = int(a.frame.shape[0]), int(b.frame.shape[0])
    result.columns_a, result.columns_b = len(names_a), len(names_b)
    pairs, only_a, only_b, renamed = pair_columns(
        names_a, names_b, stata_a=stata_a, stata_b=stata_b)
    result.only_in_a, result.only_in_b = only_a, only_b
    result.renamed = renamed
    rows = min(result.rows_a, result.rows_b)
    result.rows_compared = rows
    result.columns_compared = len(pairs)
    for name_a, name_b in pairs:
        type_a, type_b = a.types[name_a], b.types[name_b]
        kinds, differ = compare_columns(
            a.frame[name_a].iloc[:rows], type_a,
            b.frame[name_b].iloc[:rows], type_b,
            decimal_a=a.decimal, decimal_b=b.decimal,
            single_a=name_a in a.single, single_b=name_b in b.single)
        if kinds:
            result.columns.append(ColumnDifference(
                name_a=name_a, name_b=name_b, type_a=type_a, type_b=type_b,
                rows=differ, kinds=kinds))
    structural = bool(only_a or only_b or result.rows_a != result.rows_b)
    if structural or any(column.left for column in result.columns):
        result.status = REVIEW
    elif result.columns:
        result.status = NEGLIGIBLE
    else:
        result.status = SAME
    return result


# ---------------------------------------------------------------------------
# the pairs of a report of data-check
# ---------------------------------------------------------------------------


def _data_check():
    import data_check  # noqa: PLC0415

    return data_check


def disagreeing_pairs(report: dict | None) -> list[PairDifference]:
    """One empty result for each pair of formats that disagrees in the
    report, with its two paths. File A is the file that data-check
    compared the other format against (data_check.route), so a pair keeps
    the .dta of Data/Stata as file A when there is one."""
    report = report or {}
    folders = {"Original": report.get("original_dir"),
               "Stata": report.get("stata_dir")}
    if not all(folders.values()):
        return []
    data_check = _data_check()
    found: list[PairDifference] = []
    for entry in report.get("names") or []:
        disagrees = [comparison for comparison in entry.get("comparisons") or []
                     if comparison.get("verdict") == "disagrees"]
        if not disagrees:
            continue
        refs = []
        for item in entry.get("files") or []:
            path = Path(str(folders.get(str(item.get("folder")), ""))) \
                / str(item.get("name") or "")
            if path.is_file():
                refs.append(data_check.build_file_ref(path, str(item.get("folder"))))
        if not refs:
            continue
        record = data_check.StemRecord(key=refs[0].key, files=refs)
        data_check.route(record)
        base = record.baseline
        if base is None:
            continue
        for comparison in disagrees:
            other = next((ref for ref in refs
                          if ref.name == comparison.get("file")
                          and ref.folder == comparison.get("folder")
                          and ref.path != base.path), None)
            if other is None:
                continue
            found.append(PairDifference(
                dataset=str(entry.get("filename") or record.display_name),
                file_a=base.name, folder_a=base.folder,
                file_b=other.name, folder_b=other.folder,
                path_a=base.path, path_b=other.path))
    return found


def examine_pair(result: PairDifference) -> PairDifference:
    """Read both files of one pair and fill its result."""
    try:
        table_a = read_table(result.path_a)
        table_b = read_table(result.path_b)
    except NotRead as problem:
        result.status = NOT_READ
        result.problem = str(problem)
        return result
    return compare_tables(table_a, table_b, result,
                          stata_a=result.path_a.suffix.lower() == ".dta",
                          stata_b=result.path_b.suffix.lower() == ".dta")


def examine(report: dict | None) -> list[PairDifference]:
    """The result of each pair of formats that disagrees in ``report``."""
    return [examine_pair(pair) for pair in disagreeing_pairs(report)]


def main() -> None:
    """Print the results of one survey as JSON: names, types and counts."""
    import argparse  # noqa: PLC0415
    import json  # noqa: PLC0415

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path,
                        help="the data_check.json of one survey")
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8"))
    results = examine(report)
    print(json.dumps([dict(result.payload(), status=result.status)
                      for result in results], indent=2))


if __name__ == "__main__":
    main()
