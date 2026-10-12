"""The measurements the key agents are allowed to make. Counts only.

``measure_key`` reads one .dta with pandas and says how many rows it
holds, how many distinct combinations the candidate key has, how many
rows repeat a combination, how many rows carry a missing value in a key
column, and what type each key column has.

``explain_duplicates`` looks into the duplicates a key leaves. It says
how the duplicate groups are sized, how many duplicate rows repeat a
whole row, how many share the key only because a key column is missing,
which allowed column would split the rest, and in how many sampling units
the duplicates sit. It names the flags of the key columns and of the
columns it ranks.

``compare_columns`` reads one column in each of two files, under one name
or under two different names, and says what type each side holds, whether
one side is text and the other a number, whether one side carries leading
zeros, and how many distinct values the two sides share.

``measure_link`` reads a candidate join between two files, where the key
may carry different names on the two sides, and says how many rows and
distinct combinations each side holds, whether each side is unique on its
key, how many rows miss a key value, how many combinations the two sides
share, how many rows match and how many do not, where the types or the
leading zeros differ, and what the cardinality is. An m:m cardinality is
reported as such, and the callers refuse it.

``column_profile`` reads the values of one column for the block and the
flags in ``key_columns``: whether they are numbers, how many have a
fractional part, how they spread, and how many are missing. Counts and
ratios only.

``variable_view`` is what the key agent's model reads before it submits
the identification universe of a dataset: for every variable, the name,
the label, the storage type, whether the values are whole numbers, the
distinct count, the missing count and the value labels. All of it is
metadata. The value labels are the category texts the file itself
defines, such as 1 = "Municipal", and never a value read from a row.

NO VALUE IS EVER RETURNED. Every field of every answer is a count, a
column name, a type name, a label text or a yes/no. The agent decides a
key from counts alone, which is all a key question needs, and the
survey's data never leaves the laptop. A boundary test greps every answer
and every prompt for the fixture's sentinels.

The tools are deterministic and free. No model, no network, no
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
if str(CODES / "varprofile") not in sys.path:
    sys.path.insert(0, str(CODES / "varprofile"))

# The rules of a label that is not a label, and the mark of a proposed
# label: one module, so the label gate, the classification and this view
# read the same rule.
import category_labels  # noqa: E402

PROPOSED_MARK = category_labels.PROPOSED_MARK

# A value that looks like 007: a digit string with a leading zero and more
# than one character. Stata and SPSS deliver such codes as text, and a
# merge against the same code held as a number matches nothing.
_LEADING_ZERO = re.compile(r"^0\d+$")


def _read_dta(path: Path):
    """(frame, metadata) through the profiler's own reader.

    The same reader the variable profile uses, so the types here and the
    types variable_profile shows cannot disagree.
    """
    varprofile = str(CODES / "varprofile")
    if varprofile not in sys.path:
        sys.path.insert(0, varprofile)
    import python_profiles  # noqa: PLC0415

    return python_profiles.read_dta(path)


class DatasetReader:
    """Every .dta of one folder, read at most once.

    ``frame(name)`` returns the pandas frame. ``columns(name)`` returns
    the (name, label) pairs, which is what the flags read.
    ``value_labels(name)`` and ``storage_type(name, column)`` return the
    file's own metadata. Nothing here returns a data value.
    """

    def __init__(self, stata_dir: Path | str) -> None:
        self.stata_dir = Path(stata_dir)
        self._frames: dict[str, Any] = {}
        self._labels: dict[str, dict[str, str]] = {}
        self._value_labels: dict[str, dict[str, dict]] = {}
        self._storage: dict[str, dict[str, str]] = {}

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
            self._value_labels[name] = {
                str(k): dict(v or {}) for k, v in
                (getattr(meta, "variable_value_labels", None) or {}).items()}
            self._storage[name] = _storage_types(meta, list(frame.columns))
        return self._frames[name]

    def columns(self, name: str) -> list[tuple[str, str]]:
        frame = self.frame(name)
        labels = self._labels.get(name, {})
        return [(str(column), labels.get(str(column), ""))
                for column in frame.columns]

    def labels(self, name: str) -> dict[str, str]:
        return dict(self.columns(name))

    def value_labels(self, name: str) -> dict[str, dict]:
        """{column: {code: category text}}, as the file defines them.

        The label set is metadata in the file header. A code in it may
        never occur in a row, and a value in a row may have no label.
        """
        self.frame(name)
        return dict(self._value_labels.get(name, {}))

    def storage_type(self, name: str, column: str) -> str:
        """The Stata storage type of one column: byte, double, str12."""
        frame = self.frame(name)
        found = self._storage.get(name, {}).get(str(column))
        return found or str(frame[column].dtype)

    def profile(self, name: str, column: str) -> dict[str, Any]:
        """The counts ``key_columns`` reads from one column's values."""
        cache = self.__dict__.setdefault("_profiles", {})
        if (name, column) not in cache:
            cache[(name, column)] = column_profile(self.frame(name), column)
        return cache[(name, column)]

    def forget(self, name: str) -> None:
        self._frames.pop(name, None)
        cache = self.__dict__.get("_profiles") or {}
        for key in [key for key in cache if key[0] == name]:
            cache.pop(key, None)


def _storage_types(meta, columns: list) -> dict[str, str]:
    """{column: Stata storage type}, through the profiler's own mapping.

    The same mapping the variable profile uses. A column the mapping
    cannot name keeps no entry, and the reader falls back to the pandas
    type.
    """
    varprofile = str(CODES / "varprofile")
    if varprofile not in sys.path:
        sys.path.insert(0, varprofile)
    try:
        import python_profiles  # noqa: PLC0415
    except Exception:  # noqa: BLE001 - the pandas type is the fallback
        return {}
    out: dict[str, str] = {}
    for column in columns:
        try:
            out[str(column)] = python_profiles.storage_type(meta, column)
        except Exception:  # noqa: BLE001 - one odd column is one fallback
            continue
    return out


# ---------------------------------------------------------------------------
# the values of one column, and the decision that reads them
# ---------------------------------------------------------------------------


def column_profile(frame, column: str) -> dict[str, Any]:
    """Counts and ratios about one column's values. Never a value.

    ``fractional_values`` counts the numbers that are not whole.
    ``digit_widths`` counts the different numbers of digits the nonzero
    values have, ``range_fill`` says what share of the whole numbers
    between the smallest and the largest value occur, and ``round_share``
    says what share of the nonzero values are multiples of ten.
    ``missing`` counts the rows with no usable value: a missing number,
    or an empty or blank text.
    """
    import numpy as np  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415

    series = frame[column]
    rows = int(len(series))
    missing = int(_missing_series(series).sum()) if rows else 0
    numeric = bool(pd.api.types.is_numeric_dtype(series)
                   and not pd.api.types.is_bool_dtype(series))
    if not numeric:
        return {"numeric": False, "rows": rows, "missing": missing,
                "distinct": int(series.dropna().nunique())}
    values = pd.to_numeric(series, errors="coerce").dropna().to_numpy(
        dtype="float64")
    values = values[np.isfinite(values)]
    answer: dict[str, Any] = {"numeric": True, "rows": rows,
                              "nonmissing": int(len(values)),
                              "missing": missing,
                              "fractional_values": 0, "distinct": 0,
                              "digit_widths": 0, "range_fill": None,
                              "round_share": None}
    if not len(values):
        return answer
    answer["fractional_values"] = int((values != np.floor(values)).sum())
    distinct = np.unique(values)
    answer["distinct"] = int(len(distinct))
    whole = np.abs(values[values == np.floor(values)])
    nonzero = whole[whole >= 1]
    if len(nonzero):
        widths = np.floor(np.log10(nonzero)).astype("int64") + 1
        answer["digit_widths"] = int(len(np.unique(widths)))
        answer["round_share"] = float((np.mod(nonzero, 10) == 0).mean())
    span = float(distinct[-1] - distinct[0]) + 1.0
    answer["range_fill"] = float(len(distinct) / span) if span >= 1 else 1.0
    return answer


def category_texts(reader: "DatasetReader", dataset: str,
                   column: str) -> list[str]:
    """The category texts of one column's value labels, or [].

    The label set is metadata in the file header, never a row value.
    """
    labels = reader.value_labels(dataset).get(str(column)) or {}
    return [str(text) for text in labels.values()]


def decide_column(reader: "DatasetReader", dataset: str, column: str,
                  purpose: str = key_columns.PRIMARY_KEY,
                  dataset_role: str = key_columns.OBSERVATIONAL,
                  documented=None, *, role: str = "", reason: str = "",
                  overridden: bool = False) -> key_columns.Decision:
    """The block and the flags of ``key_columns`` for one column.

    The name, the label and the category texts give the flags. The counts
    of the values give the block, when there are fractional values, and
    the spread flag. ``role`` and ``reason`` are the model's, from the
    universe. ``overridden`` is the person's decision to lift the block.
    """
    label = reader.labels(dataset).get(column, "")
    return key_columns.decide(column, label, purpose, dataset_role,
                              profile=reader.profile(dataset, column),
                              documented=documented, role=role,
                              reason=reason, overridden=overridden,
                              categories=category_texts(reader, dataset,
                                                        column))


def split_dataset(reader: "DatasetReader", dataset: str,
                  purpose: str = key_columns.PRIMARY_KEY,
                  dataset_role: str = key_columns.OBSERVATIONAL,
                  documented: dict | None = None
                  ) -> tuple[list[key_columns.Decision],
                             list[key_columns.Decision]]:
    """(the columns of one dataset no block stops, the ones a block stops).

    ``documented`` maps a column name to its documented partners, as
    ``link_evidence.partners`` builds it. Each decision carries its flags.
    The first list is not a list of candidates. The key session reads the
    model's universe for those.
    """
    documented = documented or {}
    allowed, refused = [], []
    for column, _ in reader.columns(dataset):
        found = decide_column(reader, dataset, column, purpose,
                              dataset_role, documented.get(column))
        (allowed if found.allowed else refused).append(found)
    return allowed, refused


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


def duplicate_groups(frame, columns: list[str]) -> int:
    """How many groups of rows share one value of the key. A count only.

    A group holds two or more rows. A unique key has none, so the frame is
    read a second time only when the key repeats.
    """
    part = frame.loc[:, list(columns)]
    repeated = part[part.duplicated(keep=False)]
    return int(len(repeated.drop_duplicates()))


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
                  split: bool = True,
                  allowed: list | None = None) -> dict[str, Any]:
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
    ``allowed`` is the list of candidate decisions for the dataset. The
    key session passes the usable columns of the model's universe, with
    the model's roles and flags, and part 5 finds the sampling unit among
    them. A ranked column that carries a flag names it. The default is
    every column of the frame, read from the names and the labels alone,
    and it names no sampling unit, because no role is known.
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
    if allowed is None:
        decisions = [key_columns.decide(str(column),
                                        labels.get(str(column), ""))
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
            entry = {
                "column": found.column,
                "role": found.role,
                "varies_in_groups": int((per_group > 1).sum()),
                "duplicates_left_if_added": int(len(in_group) - distinct),
            }
            if getattr(found, "flags", ()):
                entry["flags"] = [flag.reason for flag in found.flags]
            measured.append(entry)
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
                       *, split: bool = True,
                       dataset_role: str = key_columns.OBSERVATIONAL,
                       documented: dict | None = None,
                       allowed: list | None = None) -> dict[str, Any]:
    """Look into the duplicates one key leaves in one dataset. Counts only.

    The block is checked here as well as in the agents' guards, so a
    blocked column cannot enter this measurement from any caller. The
    flags are read for a primary key, in the dataset's role, and the
    answer names every flagged key column under ``flagged_columns``. A
    flag never stops the measurement.

    ``allowed`` is the list of candidate decisions the caller holds: the
    key session passes the usable columns of the model's universe, a
    person's decision included. A key column outside that list is
    refused. The block still runs on every key column, because a caller
    can build that list by hand. Only an entry that carries the person's
    decision (``person_decision``) passes the block. Without ``allowed``,
    every column no block stops is a candidate.
    """
    frame = reader.frame(dataset)
    key = [str(column) for column in key]
    missing = [c for c in key if c not in frame.columns]
    if missing:
        raise KeyError(f"{dataset} has no column named "
                       + ", ".join(sorted(missing)))
    labels = dict(reader.columns(dataset))
    documented = documented or {}
    held: dict[str, key_columns.Decision] = {}
    if allowed is not None:
        allowed = [found for found in allowed if found.allowed]
        held = {found.column: found for found in allowed}
        for column in key:
            if column not in held:
                raise ValueError(f"{column} is refused as a key column of "
                                 f"{dataset}: it is not a usable column of "
                                 "the identification universe.")
    flagged = []
    for column in key:
        entry = held.get(column)
        found = decide_column(
            reader, dataset, column, key_columns.PRIMARY_KEY, dataset_role,
            documented.get(column), role=entry.role if entry else "",
            overridden=bool(entry and entry.person_decision))
        if not found.allowed:
            raise ValueError(f"{column} is refused as a key column of "
                             f"{dataset}: {found.reason}.")
        if found.flags:
            flagged.append({"column": column,
                            "flags": [flag.reason for flag in found.flags]})
    if allowed is None and split:
        allowed, _ = split_dataset(reader, dataset, key_columns.PRIMARY_KEY,
                                   dataset_role, documented)
    answer: dict[str, Any] = {"dataset": dataset, "key": key}
    answer.update(explain_frame(frame, key, labels, split=split,
                                allowed=allowed))
    if flagged:
        answer["flagged_columns"] = flagged
    return answer


# ---------------------------------------------------------------------------
# variable_view: the metadata the model reads before it submits a universe
# ---------------------------------------------------------------------------

# How many categories of one variable the view shows. A variable with
# more carries a note that says how many were cut, so the model knows
# the list is not whole.
MAX_CATEGORIES_SHOWN = 12
# How long one category text or one variable label may be in the view.
MAX_TEXT = 80


def _short(text: Any, limit: int = MAX_TEXT) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 3] + "..."


def _code_text(code: Any) -> str:
    """A category code as the label set defines it: 1, not 1.0."""
    if isinstance(code, float) and code.is_integer():
        return str(int(code))
    return str(code)


def variable_view(reader: DatasetReader, dataset: str, *,
                  max_categories: int = MAX_CATEGORIES_SHOWN,
                  proposed: dict[str, str] | None = None
                  ) -> list[dict[str, Any]]:
    """One entry per variable of one dataset, in the order of the file.

    Each entry holds the name, the label, the storage type, whether the
    values are whole numbers (None for a text column), the distinct count,
    the missing count, the categories the file's value labels define
    (at most ``max_categories``, as "code = text"), and how many
    categories were cut. Metadata and counts only. No value of a row is
    read into the answer: the counts come from ``column_profile``, and
    the categories come from the label set in the file header.

    A label that only repeats the variable name is no label, and a
    category whose text only repeats its code is left out
    (category_labels). ``proposed`` maps a variable name to the label the
    label proposals supplied: a variable with no label carries it, with
    ``label_mark`` set to PROPOSED_MARK. A proposal that only repeats the
    name is no label, and the variable carries none.
    """
    frame = reader.frame(dataset)
    labels = reader.labels(dataset)
    value_labels = reader.value_labels(dataset)
    out: list[dict[str, Any]] = []
    for column in frame.columns:
        name = str(column)
        profile = reader.profile(dataset, name)
        whole = None
        if profile.get("numeric"):
            whole = (None if not profile.get("nonmissing")
                     else not int(profile.get("fractional_values") or 0))
        categories = [f"{_code_text(code)} = {_short(text, 40)}"
                      for code, text in (value_labels.get(name) or {}).items()
                      if not category_labels.is_value_as_label(code, text)]
        label = labels.get(name, "")
        if not category_labels.is_real_variable_label(name, label):
            label = ""
        mark = ""
        said = str((proposed or {}).get(name) or "").strip()
        # A proposal that only repeats the name is no label either.
        if not label and category_labels.is_real_variable_label(name, said):
            label, mark = said, PROPOSED_MARK
        out.append({
            "variable": name,
            "label": _short(label),
            **({"label_mark": mark} if mark else {}),
            "storage_type": reader.storage_type(dataset, name),
            "numeric": bool(profile.get("numeric")),
            "whole_numbers": whole,
            "distinct": int(profile.get("distinct") or 0),
            "missing": int(profile.get("missing") or 0),
            "categories": categories[:max_categories],
            "categories_cut": max(0, len(categories) - max_categories),
        })
    return out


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


def _compare_series(side_a, side_b) -> dict[str, Any]:
    """The comparison of two columns already read. Counts and names only."""
    text_a, text_b = _is_text(side_a), _is_text(side_b)
    zeros_a, zeros_b = _zero_width(side_a), _zero_width(side_b)

    raw_a = set(side_a.dropna().unique())
    raw_b = set(side_b.dropna().unique())
    as_text_a = {t for t in _text_form(side_a).dropna().unique()}
    as_text_b = {t for t in _text_form(side_b).dropna().unique()}
    bare_a = {t.lstrip("0") or "0" for t in as_text_a}
    bare_b = {t.lstrip("0") or "0" for t in as_text_b}
    return {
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


def compare_columns(reader: DatasetReader, file_a: str, file_b: str,
                    column: str, column_b: str | None = None
                    ) -> dict[str, Any]:
    """What a join column looks like on each side of a join.

    ``column`` is read in ``file_a`` and ``column_b`` in ``file_b``. When
    ``column_b`` is not given, the two sides carry the same name. Counts
    and type names only. The overlap is measured twice: as the values
    sit, and again after both sides are read as text with the leading
    zeros stripped. A raw overlap of zero and a text overlap of thousands
    is the signature of the type mismatch this tool exists to find.
    """
    column_b = str(column_b or column)
    frame_a = reader.frame(file_a)
    frame_b = reader.frame(file_b)
    if column not in frame_a.columns:
        raise KeyError(f"{file_a} has no column named {column}")
    if column_b not in frame_b.columns:
        raise KeyError(f"{file_b} has no column named {column_b}")
    answer = {"column": column, "column_a": column, "column_b": column_b,
              "file_a": file_a, "file_b": file_b}
    answer.update(_compare_series(frame_a[column], frame_b[column_b]))
    return answer


# ---------------------------------------------------------------------------
# measure_link
# ---------------------------------------------------------------------------


def _bare_text(series):
    """Each value as the text a join compares, leading zeros stripped.

    None stands for a missing value. Only the SIZE of what these build
    ever leaves this module.
    """
    def bare(text):
        if text is None:
            return None
        return text.lstrip("0") or "0" if text.isdigit() else text

    return _text_form(series).map(bare)


def _combinations(frame, columns: list[str]):
    """One comparable combination per row, None where a key value is gone."""
    parts = [_bare_text(frame[column]).tolist() for column in columns]
    combos = []
    for values in zip(*parts):
        combos.append(None if any(v is None for v in values)
                      else tuple(values))
    return combos


def stacked_unique(reader: DatasetReader, files: list[str],
                   columns: list[str]) -> bool | None:
    """Whether the rows of several files together hold each combination of
    ``columns`` once, or None when the counts cannot show it.

    The appends stack the master and its period slices, and this counts
    the combinations of each file without building the stack. A
    combination with a missing value counts as one more value, as Stata
    counts it, so two such rows repeat the key. None when there is no
    column, or when a file lacks one of the columns or cannot be read:
    then no count decides. Counts only. No value leaves.
    """
    columns = [str(c) for c in columns or []]
    if not columns or not files:
        return None
    frames = []
    for name in files:
        try:
            frame = reader.frame(name)
        except Exception:  # noqa: BLE001 - an unreadable file proves nothing
            return None
        if any(column not in frame.columns for column in columns):
            return None
        frames.append(frame)
    seen: set = set()
    missing = 0
    for frame in frames:
        for combo in _combinations(frame, columns):
            if combo is None:
                missing += 1
                if missing > 1:
                    return False
                continue
            if combo in seen:
                return False
            seen.add(combo)
    return True


def cardinality_word(unique_a: bool, unique_b: bool) -> str:
    """The cardinality of a join from the uniqueness of its two sides."""
    if unique_a and unique_b:
        return "1:1"
    if unique_b:
        return "m:1"
    if unique_a:
        return "1:m"
    return "m:m"


def measure_link(reader: DatasetReader, file_a, columns_a: list[str],
                 file_b: str, columns_b: list[str]) -> dict[str, Any]:
    """The counts for one candidate join. Counts, names and types only.

    ``columns_a`` in ``file_a`` pairs with ``columns_b`` in ``file_b`` by
    position, so the two sides may carry different names. The values are
    compared as a join compares them after its key fixes: as text, with
    the leading zeros stripped. A side is unique when no combination,
    a missing one included, appears twice, which is what Stata asks of
    the side a merge calls "1".

    ``file_a`` may be a list of files: the master and the period slices
    appended to it. The rows of the list count as one stacked side, as
    the running master holds them after the appends. No stacked dataset
    is built: the combinations of each file are counted in turn.

    The answer holds the rows and the distinct combinations of each side,
    whether each side is unique, the rows with a missing key value, the
    combinations the two sides share, the matched and the unmatched rows
    of each side, the columns whose types or leading zeros differ, and the
    measured cardinality: 1:1, m:1, 1:m or m:m. No value leaves.
    """
    import pandas as pd  # noqa: PLC0415

    files_a = ([str(name) for name in file_a]
               if isinstance(file_a, (list, tuple)) else [str(file_a)])
    columns_a = [str(c) for c in columns_a or []]
    columns_b = [str(c) for c in columns_b or []]
    if not files_a:
        raise ValueError("measure_link needs at least one file on the "
                         "master's side")
    if not columns_a or len(columns_a) != len(columns_b):
        raise ValueError("measure_link needs the same number of columns on "
                         f"each side, and at least one; it was given "
                         f"{len(columns_a)} and {len(columns_b)}")
    frames_a = [reader.frame(name) for name in files_a]
    frame_b = reader.frame(file_b)
    for name, frame, columns in (*((name, frame, columns_a) for name, frame
                                   in zip(files_a, frames_a)),
                                 (file_b, frame_b, columns_b)):
        gone = [c for c in columns if c not in frame.columns]
        if gone:
            raise KeyError(f"{name} has no column named "
                           + ", ".join(sorted(gone)))
    combos_a = [combo for frame in frames_a
                for combo in _combinations(frame, columns_a)]
    combos_b = _combinations(frame_b, columns_b)
    frame_a = (frames_a[0] if len(frames_a) == 1 else
               pd.concat([frame[columns_a] for frame in frames_a],
                         ignore_index=True))
    file_a = files_a[0]
    complete_a = [c for c in combos_a if c is not None]
    complete_b = [c for c in combos_b if c is not None]
    set_a, set_b = set(complete_a), set(complete_b)
    missing_a = len(combos_a) - len(complete_a)
    missing_b = len(combos_b) - len(complete_b)
    # A missing combination counts as one more value, as drop_duplicates
    # and Stata count it: two rows with no key value repeat the key.
    unique_a = (len(set_a) == len(complete_a)) and missing_a <= 1
    unique_b = (len(set_b) == len(complete_b)) and missing_b <= 1
    shared = set_a & set_b
    matched_a = sum(1 for c in complete_a if c in set_b)
    matched_b = sum(1 for c in complete_b if c in set_a)
    pairs = []
    for left, right in zip(columns_a, columns_b):
        found = _compare_series(frame_a[left], frame_b[right])
        pairs.append({
            "column_a": left, "column_b": right,
            "dtype_a": found["dtype_a"], "dtype_b": found["dtype_b"],
            "one_side_is_text_and_the_other_a_number":
                found["one_side_is_text_and_the_other_a_number"],
            "leading_zeros_differ":
                found["leading_zeros_a"] != found["leading_zeros_b"],
            "leading_zero_width": found["leading_zero_width"],
        })
    return {
        "file_a": file_a, "columns_a": columns_a,
        **({"files_a": files_a} if len(files_a) > 1 else {}),
        "file_b": file_b, "columns_b": columns_b,
        "names_differ": columns_a != columns_b,
        "rows_a": len(combos_a), "rows_b": len(combos_b),
        "distinct_a": len(set_a), "distinct_b": len(set_b),
        "unique_a": bool(unique_a), "unique_b": bool(unique_b),
        "rows_with_a_missing_key_value_a": missing_a,
        "rows_with_a_missing_key_value_b": missing_b,
        "distinct_shared": len(shared),
        "matched_rows_a": matched_a,
        "unmatched_rows_a": len(combos_a) - matched_a,
        "matched_rows_b": matched_b,
        "unmatched_rows_b": len(combos_b) - matched_b,
        "columns": pairs,
        "cardinality": cardinality_word(unique_a, unique_b),
    }
