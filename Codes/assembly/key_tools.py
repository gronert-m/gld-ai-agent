"""The two measurements the key agent is allowed to make. Counts only.

``measure_key`` reads one .dta with pandas and says how many rows it
holds, how many distinct combinations the candidate key has, how many
rows repeat a combination, how many rows carry a missing value in a key
column, and what type each key column has.

``compare_columns`` reads one column in two files and says what type each
side holds, whether one side is text and the other a number, whether one
side carries leading zeros, and how many distinct values the two sides
share.

NO VALUE IS EVER RETURNED. Every field of every answer is a count, a
type name or a yes/no. The agent decides a key from counts alone, which
is all a key question needs, and the survey's data never leaves the
laptop. A boundary test greps every answer and every prompt for the
fixture's sentinels.

Both tools are deterministic and free. No model, no network, no billing.
Reading a .dta is the expensive part, so ``DatasetReader`` keeps each
frame in memory for the life of one step.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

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


def _missing_mask(frame, columns):
    """Rows where any key column has no usable value.

    A NaN is missing. So is an empty or blank string, because a text key
    column delivered with "" instead of a code matches nothing and a
    merge silently loses those rows.
    """
    import pandas as pd  # noqa: PLC0415

    mask = None
    for column in columns:
        series = frame[column]
        gone = series.isna()
        if series.dtype == object or pd.api.types.is_string_dtype(series):
            gone = gone | series.astype("string").str.strip().eq("").fillna(False)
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
