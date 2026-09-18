"""The three measurements the key agent is allowed to make. Counts only.

``measure_key`` reads one .dta with pandas and says how many rows it
holds, how many distinct combinations the candidate key has, how many
rows repeat a combination, how many rows carry a missing value in a key
column, and what type each key column has.

``explain_duplicates`` looks into the duplicates a key leaves. It says
how the duplicate groups are sized, how many duplicate rows repeat a
whole row, how many share the key only because a key column is missing,
which allowed column would split the rest, and in how many sampling units
the duplicates sit.

``compare_columns`` reads one column in two files and says what type each
side holds, whether one side is text and the other a number, whether one
side carries leading zeros, and how many distinct values the two sides
share.

NO VALUE IS EVER RETURNED. Every field of every answer is a count, a
column name, a type name or a yes/no. The agent decides a key from
counts alone, which is all a key question needs, and the survey's data
never leaves the laptop. A boundary test greps every answer and every
prompt for the fixture's sentinels.

The three tools are deterministic and free. No model, no network, no
billing. Reading a .dta is the expensive part, so ``DatasetReader`` keeps
each frame in memory for the life of one step.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import key_columns

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

# A value that looks like 007: a digit string with a leading zero and more
# than one character. Stata and SPSS deliver such codes as text, and a
# merge against the same code held as a number matches nothing.
_LEADING_ZERO = re.compile(r"^0\d+$")


def _read_dta(path: Path):
    """(frame, metadata) through the profiler's own reader.

    The same reader the variable profile uses, so the types here and the
    types in the workbook cannot disagree.
    """
    varprofile = str(CODES / "varprofile")
    if varprofile not in sys.path:
        sys.path.insert(0, varprofile)
    import python_profiles  # noqa: PLC0415

    return python_profiles.read_dta(path)


class DatasetReader:
    """Every .dta of one folder, read at most once.

    ``frame(name)`` returns the pandas frame. ``columns(name)`` returns
    the (name, label) pairs, which is what the allowed-column rule reads.
    Nothing here returns a data value.
    """

    def __init__(self, stata_dir: Path | str) -> None:
        self.stata_dir = Path(stata_dir)
        self._frames: dict[str, Any] = {}
        self._labels: dict[str, dict[str, str]] = {}

    def names(self) -> list[str]:
        return sorted(p.name for p in self.stata_dir.glob("*.dta"))

    def path(self, name: str) -> Path:
        return self.stata_dir / name

    def frame(self, name: str):
        if name not in self._frames:
            path = self.path(name)
            if not path.is_file():
                raise FileNotFoundError(f"{name} is not a dataset of this survey")
            frame, meta = _read_dta(path)
            self._frames[name] = frame
            labels = dict(zip(meta.column_names or [],
                              meta.column_labels or []))
            self._labels[name] = {str(k): str(v or "")
                                  for k, v in labels.items()}
        return self._frames[name]

    def columns(self, name: str) -> list[tuple[str, str]]:
        frame = self.frame(name)
        labels = self._labels.get(name, {})
        return [(str(column), labels.get(str(column), ""))
                for column in frame.columns]

    def forget(self, name: str) -> None:
        self._frames.pop(name, None)


# ---------------------------------------------------------------------------
# measure_key
# ---------------------------------------------------------------------------


def _missing_series(series):
    """Where one column has no usable value.

    A NaN is missing. So is an empty or blank string, because a text key
    column delivered with "" instead of a code matches nothing and a
    merge silently loses those rows.
    """
    import pandas as pd  # noqa: PLC0415

    gone = series.isna()
    if series.dtype == object or pd.api.types.is_string_dtype(series):
        gone = gone | series.astype("string").str.strip().eq("").fillna(False)
    return gone


def _missing_mask(frame, columns):
    """Rows where any key column has no usable value."""
    mask = None
    for column in columns:
        gone = _missing_series(frame[column])
        mask = gone if mask is None else (mask | gone)
    return mask


def measure_frame(frame, columns: list[str]) -> dict[str, Any]:
    """The counts for one candidate key on one frame already in memory."""
    rows = int(len(frame))
    part = frame.loc[:, list(columns)]
    distinct = int(len(part.drop_duplicates()))
    missing = _missing_mask(frame, columns)
    return {
        "rows": rows,
        "distinct": distinct,
        "duplicates": max(0, rows - distinct),
        "rows_with_a_missing_key_value": int(missing.sum()) if rows else 0,
        "unique": rows == distinct,
        "dtypes": {str(column): str(frame[column].dtype)
                   for column in columns},
    }


def measure_key(reader: DatasetReader, dataset: str,
                columns: list[str]) -> dict[str, Any]:
    """The counts for one candidate key on one dataset. Counts only."""
    frame = reader.frame(dataset)
    missing = [c for c in columns if c not in frame.columns]
    if missing:
        raise KeyError(f"{dataset} has no column named "
                       + ", ".join(sorted(missing)))
    answer = {"dataset": dataset, "key": list(columns)}
    answer.update(measure_frame(frame, list(columns)))
    return answer


# ---------------------------------------------------------------------------
# explain_duplicates
# ---------------------------------------------------------------------------

# Part 4 returns at most this many columns, best first. A survey with 40
# candidate columns would otherwise fill the answer with columns that
# change nothing.
MAX_SPLIT_COLUMNS = 10


def _codes(values):
    """(one integer per value, how many distinct values).

    Every NaN gets the code -1, so all of them count as ONE value. That is
    how ``drop_duplicates`` counts them too, so a count built on these
    codes is the count ``measure_key`` reports.
    """
    import pandas as pd  # noqa: PLC0415

    codes, uniques = pd.factorize(values)
    return codes.astype("int64"), int(len(uniques))


def _refine(classes, codes, width: int):
    """(the finer classes, how many there are).

    Two rows share a finer class when they share the old class AND the
    value of one more column. The pair is packed into one integer, so the
    whole step is one hash pass over one array.
    """
    return _codes(classes * (width + 1) + (codes + 1))


def _column_values(frame, column, rows):
    """The values of one column at the given row positions."""
    return frame[column].to_numpy()[rows]


# A flat yes/no table of every possible (group, value) pair is faster than
# a hash when the table is small. 32 million cells is 32 MB.
_PAIR_TABLE_CELLS = 32_000_000


def _distinct_pairs(groups, group_count: int, codes, width: int):
    """(how many distinct (group, value) pairs exist, the count per group).

    ``codes`` holds -1 for a missing value, so a missing value is one more
    value of the column, as ``drop_duplicates`` counts it.
    """
    import numpy as np  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415

    span = width + 1
    packed = groups * span + (codes + 1)
    if group_count * span <= _PAIR_TABLE_CELLS:
        seen = np.zeros(group_count * span, dtype=bool)
        seen[packed] = True
        per_group = seen.reshape(group_count, span).sum(axis=1)
        return int(per_group.sum()), per_group
    pairs = pd.unique(packed)
    return int(len(pairs)), np.bincount(pairs // span, minlength=group_count)


def _exact_copies_per_group(frame, key, rows, groups, group_count):
    """How many rows of each duplicate group repeat another row whole.

    The whole-row comparison refines the key groups one column at a
    time. A row that is alone in its class after a column can never be
    a copy, so it leaves the work at once. Real data rarely keeps many
    rows alive after the first few columns, so the cost follows the
    copies and not the width of the file. Float columns go first because
    they separate rows fastest; the order changes the speed and never
    the count.
    """
    import numpy as np  # noqa: PLC0415

    in_key = set(key)
    rest = [c for c in frame.columns if c not in in_key]
    rest.sort(key=lambda c: 0 if frame[c].dtype.kind == "f" else 1)
    alive = np.arange(len(rows))
    classes = groups.copy()
    class_count = group_count
    for column in rest:
        if not len(alive):
            break
        codes, width = _codes(_column_values(frame, column, rows[alive]))
        classes, class_count = _refine(classes, codes, width)
        keep = np.bincount(classes, minlength=class_count)[classes] > 1
        if not keep.all():
            alive = alive[keep]
            classes, class_count = _codes(classes[keep])
    # Every class still alive holds identical whole rows. Its rows beyond
    # the first are the copies.
    group_of_class = np.zeros(class_count, dtype="int64")
    group_of_class[classes] = groups[alive]
    return (np.bincount(groups[alive], minlength=group_count)
            - np.bincount(group_of_class, minlength=group_count))


def _join(clauses: list[str]) -> str:
    if len(clauses) < 2:
        return "".join(clauses)
    return ", ".join(clauses[:-1]) + ", and " + clauses[-1]


def _either(names: list[str]) -> str:
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " or " + names[-1]


def duplicate_clauses(explained: dict) -> str:
    """Why the duplicates are there, as one clause list, or "".

    One text for the tool answer and for the assembly note, so the agent
    and the person read the same words. Counts and column names only.
    """
    clauses = []
    copies = int(explained.get("exact_copies") or 0)
    missing = int(explained.get("missing_key_collisions") or 0)
    other = int(explained.get("other_collisions") or 0)
    if copies:
        clauses.append(f"{copies} row(s) repeat another row whole")
    if missing:
        columns = list(explained.get("missing_key_collisions_by_column")
                       or {})
        clauses.append(f"{missing} row(s) have no value in "
                       + (_either(columns) or "a key column"))
    if other:
        clauses.append(f"{other} row(s) share the key with a row that "
                       "differs from them")
    return _join(clauses)


def explain_frame(frame, key: list[str], labels: dict | None = None, *,
                  split: bool = True) -> dict[str, Any]:
    """The five parts of the answer for one key on one frame in memory.

    The duplicate rows of a key are the rows beyond the first in each
    group of rows that share the key. They fall in three kinds that do
    not overlap and add up to the whole:

      * an exact copy repeats another row in every column. No column can
        split it, so it is a record to drop and not a key problem;
      * a missing-key collision is not an exact copy, and it shares the
        key only because a key column is missing or blank in it;
      * every other duplicate row shares a complete key with a row that
        differs from it, which is what a deeper key can split.

    ``split`` False leaves out part 4, the one part that reads the
    candidate columns. The plan's own record needs parts 2 and 3 only.
    """
    import numpy as np  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415

    key = list(key)
    labels = dict(labels or {})
    rows = int(len(frame))
    answer: dict[str, Any] = {
        "rows": rows,
        "duplicates": 0,
        "unique": True,
        "group_sizes": {"duplicate_groups": 0, "groups_of_2_rows": 0,
                        "groups_of_3_rows": 0, "groups_of_4_or_more_rows": 0,
                        "largest_group": 0},
        "exact_copies": 0,
        "missing_key_collisions": 0,
        "missing_key_collisions_by_column": {},
        "other_collisions": 0,
    }
    decisions = [key_columns.decide(str(column), labels.get(str(column), ""))
                 for column in frame.columns]
    allowed = [found for found in decisions if found.allowed]
    candidates = [found for found in allowed if found.column not in key]
    unit = next((found.column for found in allowed
                 if found.role == key_columns.SAMPLING_UNIT), "")
    if split:
        answer["columns_that_would_split_them"] = []
        answer["candidate_columns_measured"] = 0
    unit_codes = present = None
    if unit:
        present = ~_missing_series(frame[unit]).to_numpy(dtype=bool)
        unit_codes, _ = _codes(frame[unit].to_numpy())
        answer["where_they_sit"] = {
            "sampling_unit_column": unit, "units_with_duplicates": 0,
            "units": int(len(pd.unique(unit_codes[present]))),
            "duplicate_rows_with_no_unit_value": 0}
    else:
        answer["where_they_sit"] = {
            "sampling_unit_column": None,
            "note": "no column of this dataset holds the sampling-unit role"}

    # One integer per row for the key it holds, built the way
    # drop_duplicates builds it.
    ids = np.zeros(rows, dtype="int64")
    for column in key:
        codes, width = _codes(frame[column].to_numpy())
        ids, _ = _refine(ids, codes, width)
    sizes = np.bincount(ids) if rows else np.zeros(0, dtype="int64")
    repeated = sizes[sizes > 1]
    duplicates = int((repeated - 1).sum())
    answer["duplicates"] = duplicates
    answer["unique"] = duplicates == 0
    if not duplicates:
        answer["reason"] = "the key is unique, so there is no duplicate."
        return answer
    answer["group_sizes"] = {
        "duplicate_groups": int(len(repeated)),
        "groups_of_2_rows": int((repeated == 2).sum()),
        "groups_of_3_rows": int((repeated == 3).sum()),
        "groups_of_4_or_more_rows": int((repeated >= 4).sum()),
        "largest_group": int(repeated.max()),
    }

    # From here on only the rows of a duplicate group take part. A row
    # outside them is unique on the key and stays unique on any wider key.
    in_group = np.flatnonzero(sizes[ids] > 1)
    groups, group_count = _codes(ids[in_group])
    group_size = np.bincount(groups, minlength=group_count)

    # Part 2: the exact copies.
    copies = _exact_copies_per_group(frame, key, in_group, groups,
                                     group_count)
    answer["exact_copies"] = int(copies.sum())

    # Part 3: the missing-key collisions. Every row of one group holds the
    # same key, so a group is missing a key column or it is not.
    beyond_first = group_size - copies - 1
    missing_any = np.zeros(group_count, dtype=bool)
    by_column: dict[str, int] = {}
    for column in key:
        gone = _missing_series(frame[column].iloc[in_group]).to_numpy(
            dtype=bool)
        missing_here = np.zeros(group_count, dtype=bool)
        missing_here[groups[gone]] = True
        missing_any |= missing_here
        count = int(beyond_first[missing_here].sum())
        if count:
            by_column[column] = count
    missing = int(beyond_first[missing_any].sum())
    answer["missing_key_collisions"] = missing
    answer["missing_key_collisions_by_column"] = by_column
    answer["other_collisions"] = duplicates - answer["exact_copies"] - missing

    # Part 4: which column would split them. One pass per column over the
    # duplicate rows alone: the pairs (group, value) that exist say in how
    # many groups the column varies and how many rows stay repeated.
    if split:
        measured = []
        for found in candidates:
            codes, width = _codes(_column_values(frame, found.column,
                                                 in_group))
            distinct, per_group = _distinct_pairs(groups, group_count,
                                                  codes, width)
            measured.append({
                "column": found.column,
                "role": found.role,
                "varies_in_groups": int((per_group > 1).sum()),
                "duplicates_left_if_added": int(len(in_group) - distinct),
            })
        # Fewest duplicates left first, then the most groups split. The
        # sort is stable, so a tie keeps the order of the file.
        measured.sort(key=lambda entry: (entry["duplicates_left_if_added"],
                                         -entry["varies_in_groups"]))
        answer["columns_that_would_split_them"] = measured[:MAX_SPLIT_COLUMNS]
        answer["candidate_columns_measured"] = len(measured)

    # Part 5: where they sit. The number of units, never a unit code.
    if unit:
        here = present[in_group]
        answer["where_they_sit"]["units_with_duplicates"] = int(
            len(pd.unique(unit_codes[in_group][here])))
        answer["where_they_sit"]["duplicate_rows_with_no_unit_value"] = int(
            (~here).sum())

    answer["reason"] = (f"{duplicates} duplicate row(s) left: "
                        + duplicate_clauses(answer) + ".")
    return answer


def explain_duplicates(reader: DatasetReader, dataset: str, key: list[str],
                       *, split: bool = True) -> dict[str, Any]:
    """Look into the duplicates one key leaves in one dataset. Counts only.

    The allowed-column rule is checked here as well as in the two agents'
    guards, so a refused column cannot enter this measurement from any
    caller.
    """
    frame = reader.frame(dataset)
    key = [str(column) for column in key]
    missing = [c for c in key if c not in frame.columns]
    if missing:
        raise KeyError(f"{dataset} has no column named "
                       + ", ".join(sorted(missing)))
    labels = dict(reader.columns(dataset))
    for column in key:
        found = key_columns.decide(column, labels.get(column, ""))
        if not found.allowed:
            raise ValueError(f"{column} is refused as a key column of "
                             f"{dataset}: {found.reason}.")
    answer: dict[str, Any] = {"dataset": dataset, "key": key}
    answer.update(explain_frame(frame, key, labels, split=split))
    return answer


# ---------------------------------------------------------------------------
# compare_columns
# ---------------------------------------------------------------------------


def _is_text(series) -> bool:
    import pandas as pd  # noqa: PLC0415

    return bool(series.dtype == object
                or pd.api.types.is_string_dtype(series))


def _text_form(series):
    """Each value as the text a merge would compare, or None.

    A float that holds a whole number becomes "1001" and not "1001.0",
    because the same code delivered as text is "1001". This builds a
    comparison, never an answer: only the SIZE of the overlap leaves this
    module.
    """
    def one(value):
        if value is None:
            return None
        try:
            if value != value:  # NaN
                return None
        except (TypeError, ValueError):
            pass
        if isinstance(value, bool):
            return str(value)
        if isinstance(value, float):
            return str(int(value)) if float(value).is_integer() else repr(value)
        if isinstance(value, int):
            return str(value)
        text = str(value).strip()
        return text or None

    return series.map(one)


def _zero_width(series) -> int:
    """The width of the widest value that carries a leading zero, or 0."""
    if not _is_text(series):
        return 0
    widths = [len(text) for text in series.dropna().astype(str).unique()
              if _LEADING_ZERO.fullmatch(text.strip())]
    return max(widths) if widths else 0


def compare_columns(reader: DatasetReader, file_a: str, file_b: str,
                    column: str) -> dict[str, Any]:
    """What the same column looks like on each side of a join.

    Counts and type names only. The overlap is measured twice: as the
    values sit, and again after both sides are read as text with the
    leading zeros stripped. A raw overlap of zero and a text overlap of
    thousands is the signature of the type mismatch this tool exists to
    find.
    """
    frame_a = reader.frame(file_a)
    frame_b = reader.frame(file_b)
    for name, frame in ((file_a, frame_a), (file_b, frame_b)):
        if column not in frame.columns:
            raise KeyError(f"{name} has no column named {column}")
    side_a, side_b = frame_a[column], frame_b[column]
    text_a, text_b = _is_text(side_a), _is_text(side_b)
    zeros_a, zeros_b = _zero_width(side_a), _zero_width(side_b)

    raw_a = set(side_a.dropna().unique())
    raw_b = set(side_b.dropna().unique())
    as_text_a = {t for t in _text_form(side_a).dropna().unique()}
    as_text_b = {t for t in _text_form(side_b).dropna().unique()}
    bare_a = {t.lstrip("0") or "0" for t in as_text_a}
    bare_b = {t.lstrip("0") or "0" for t in as_text_b}
    return {
        "column": column,
        "file_a": file_a,
        "file_b": file_b,
        "dtype_a": str(side_a.dtype),
        "dtype_b": str(side_b.dtype),
        "one_side_is_text_and_the_other_a_number": text_a != text_b,
        "leading_zeros_a": zeros_a > 0,
        "leading_zeros_b": zeros_b > 0,
        "leading_zero_width": max(zeros_a, zeros_b),
        "distinct_a": len(raw_a),
        "distinct_b": len(raw_b),
        "distinct_values_shared": len(raw_a & raw_b),
        "distinct_values_shared_as_text": len(bare_a & bare_b),
    }
