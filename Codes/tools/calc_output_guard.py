"""The check of the text that a calculation prints (run_calculation).

Added (2026-11-14, no respondent value to a model). The child of the
calculation tool runs scan() after the code. It looks in the printed text
for values of the loaded data that fewer than SMALL_CELL rows hold. Such a
value can point to one person, for example a name, an exact weight or the
largest income. The result gives the column, the count of such values and
their rows, never a value. The main program then holds the output back
until the person types yes.

The child also counts each printed DataFrame or Series that keeps the row
index of df, each printed row of df, and each printed text table under the
row index header (row_count, text_rows). It also counts the text that a
text method (to_csv, to_dict and others) makes from such an object, when
the output holds that text. Such output shows rows of the data.

The check reads the text of the columns, and the numbers with a decimal
part or with 5 digits or more. A whole number of 4 digits or less is also a
count, an age or a year, so the check leaves it alone. In a column with a
decimal part, a number counts only when it is also in a tail of its
column: fewer than SMALL_CELL rows have that value or a value further out
(the largest income, the smallest weight). A median or a quartile of such a
column is in no tail, so it prints with no question. A column of whole
numbers (a code, an identifier) keeps the plain small-cell rule. The check helps
against a normal mistake. Code that sets out to hide a value can get past
it, so the prompt still says to print counts and summaries only.
"""
from __future__ import annotations

import re

SMALL_CELL = 5
MIN_DIGITS = 5
# The child gives the row index of df this name. A printed table that keeps
# it holds rows of the data.
ROW = "_row"
# A number with this many decimals or more also matches a value that it
# rounds (pandas prints at most 6 decimals in a table). A number with fewer
# decimals matches a value with no more decimals than it.
ROUND_DECIMALS = 4
FORMAT_WORDS = frozenset({"", "nan", "none", "true", "false", "nat", "<na>"})
_NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w.])")
_SPLIT = re.compile(r"[\s,;:()\[\]{}'\"=|]+")


class Snapshot(dict):
    """{column label: column}. It also keeps the counts of each column that
    _rare reads, so the counts are made one time per run. CHANGED
    (2026-11-14, a loop over rows ran to the time limit)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.counts: dict = {}


def snapshot(frame, skip=()) -> dict:
    """The columns of the loaded data, taken before the code runs. The code
    can put a new column in df. The snapshot keeps the loaded one."""
    return Snapshot((name, frame[name]) for name in frame.columns
                    if name not in skip)


def row_count(value, columns=None) -> int:
    """The rows of the data in a value that the code prints: the length of
    a DataFrame or a Series whose index is the row index of df. 0 for any
    other value, for example a count by group.

    CHANGED (2026-11-14, rows printed as text or one row of df). A text
    counts its rows under a row index header (text_rows). A Series is one
    row of df, for example df.loc[7], when its name is a label of the row
    index of df and its values are the values of that row in the snapshot
    ``columns``. CHANGED (2026-11-14, a median of codes for one group): it
    is one row only when one of these values is rare (_rare). An aggregate
    by column, for example a median, the mode or the means of one region,
    holds no rare value, so it is no row. A row of common values only (a
    code, an age, a blank) is also no row."""
    import pandas as pd
    if isinstance(value, str):
        return text_rows(value)
    if not isinstance(value, (pd.DataFrame, pd.Series)):
        return 0
    if ROW in value.index.names or (isinstance(value, pd.DataFrame)
                                    and ROW in value.columns):
        return len(value)
    if isinstance(value, pd.Series) and columns:
        return int(_one_row(value, columns))
    return 0


def _one_row(value, columns: dict) -> bool:
    """True when the Series holds at least two values of one row of df,
    and one of them is rare, so the values point to the row."""
    import pandas as pd
    name = value.name
    if name is None or not len(value):
        return False
    try:
        if name not in next(iter(columns.values())).index:
            return False
    except TypeError:
        return False
    same = 0
    rare = False
    for label, shown in value.items():
        if label not in columns:
            continue
        try:
            kept = columns[label].loc[name]
        except (KeyError, TypeError):
            return False
        if isinstance(kept, pd.Series) or not _same(shown, kept):
            return False
        same += 1
        rare = rare or _rare(columns, label, kept)
    return same >= 2 and rare


def _rare(columns: dict, label, kept) -> bool:
    """True when fewer than SMALL_CELL rows of the column hold the value.
    Added (2026-11-14). A blank and the most common value of the column are
    never rare: the mode of each column and a blank group hold them."""
    import pandas as pd
    try:
        if pd.isna(kept):
            return False
        cache = getattr(columns, "counts", {})
        if label not in cache:
            column = columns[label]
            top = column.mode(dropna=True)
            cache[label] = (top.iloc[0] if len(top) else None,
                            column.value_counts(dropna=True))
        top, counts = cache[label]
        if top is not None and bool(top == kept):
            return False
        return int(counts.get(kept, 0)) < SMALL_CELL
    except (TypeError, ValueError):
        return True


def _same(shown, kept) -> bool:
    """A printed value and a value of df are the same at the precision
    that the code shows. CHANGED (2026-11-14): a whole number matches when
    the difference is less than 1, so round(0) and astype(int) match. A
    number with d decimals matches the value rounded to d decimals."""
    import math
    import pandas as pd
    try:
        if pd.isna(shown) and pd.isna(kept):
            return True
        number, value = float(shown), float(kept)
    except (TypeError, ValueError):
        return str(shown).strip() == str(kept).strip()
    if number == value:
        return True
    if not (math.isfinite(number) and math.isfinite(value)):
        return False
    if number.is_integer():
        return abs(number - value) < 1
    text = repr(number)
    if "e" in text or "." not in text:
        return math.isclose(number, value, rel_tol=1e-9)
    places = len(text.split(".")[1])
    return abs(number - value) <= max(0.5 * 10 ** -places, 1e-6 * abs(value))


# Added (2026-11-14, rows printed as CSV, a dict or a text with no index).
# The text methods of DataFrame and Series. The child notes the rows of a
# text that such a method makes from rows of df, and counts them when the
# output holds the start of that text (PROBE characters).
TEXT_METHODS = ("to_string", "to_csv", "to_json", "to_markdown", "to_html",
                "to_dict", "to_records")
PROBE = 80


def probe(made) -> str:
    """The start of the text that a text method made. The probe drops the
    blanks at the start, so the start still matches after strip()."""
    return (made if isinstance(made, str) else str(made)).strip()[:PROBE]


def printed(start: str, output: str) -> bool:
    """True when the output holds the start of a made text, as it is or as
    the repr that a last bare expression prints."""
    return bool(start) and (start in output or repr(start)[1:-1] in output)


_MARKDOWN_HEAD = re.compile(r"^\|\s*" + ROW + r"\s*\|")
_MARKDOWN_RULE = re.compile(r"^\|[\s:|-]+\|$")


def text_rows(text: str) -> int:
    """The rows of the data in a printed text. Added (2026-11-14). The text
    form of a table (to_string, to_markdown) keeps the row index name of df
    in its header. Each line after that header, up to a blank line, is a
    row. An aggregate has no such header."""
    count = 0
    under = None
    for line in text.splitlines():
        bare = line.strip()
        if under == "text":
            if bare:
                count += 1
                continue
            under = None
        elif under == "markdown":
            if bare.startswith("|"):
                if not _MARKDOWN_RULE.match(bare):
                    count += 1
                continue
            under = None
        if bare.split(None, 1)[:1] == [ROW]:
            under = "text"
        elif _MARKDOWN_HEAD.match(bare):
            under = "markdown"
    return count


def _numbers(text: str) -> dict:
    """{count of decimals: the numbers with it} that the check reads."""
    found: dict = {}
    for token in _NUMBER.findall(text):
        value = float(token)
        if value.is_integer() and len(str(abs(int(value)))) < MIN_DIGITS:
            continue
        decimals = len(token.split(".")[1]) if "." in token else 0
        found.setdefault(decimals, set()).add(value)
    return found


def scan(text: str, columns: dict, limit: int = SMALL_CELL) -> list[dict]:
    """[{"column", "values", "rows"}] for each column of which the text
    holds a value that fewer than limit rows have. No value is in it."""
    import pandas as pd
    if not text or not columns:
        return []
    words = set(_SPLIT.split(text))
    numbers = _numbers(text)
    found = []
    for name, column in columns.items():
        if pd.api.types.is_bool_dtype(column):
            continue
        if pd.api.types.is_numeric_dtype(column):
            if not numbers:
                continue
            values = column.dropna().astype(float)
            hit = pd.Series(False, index=values.index)
            for decimals, wanted in numbers.items():
                near = values.round(decimals)
                same = near.isin(wanted)
                if decimals < ROUND_DECIMALS:
                    # The value must have no more decimals than the number.
                    same &= (values - near).abs() <= 1e-9 * values.abs().clip(lower=1)
                hit |= same
            if not hit.any():
                continue
            seen = values[hit].unique()
            counts = values[values.isin(seen)].value_counts()
            # CHANGED (2026-11-14, a median by group printed with no yes):
            # a number counts only in a tail of its column.
            # CHANGED (2026-11-14, a rare code stored as a number printed):
            # the tail rule is only for a column with a decimal part. A
            # column of whole numbers (a code, an identifier) keeps the
            # plain small-cell rule.
            if not bool((values % 1 == 0).all()):
                ordered = values.sort_values().to_numpy()
                below = ordered.searchsorted(counts.index.to_numpy(), "right")
                above = len(ordered) - ordered.searchsorted(
                    counts.index.to_numpy(), "left")
                counts = counts[(below < limit) | (above < limit)]
        else:
            texts = column.dropna().astype(str).str.strip()
            seen = [value for value in texts.unique()
                    if value.lower() not in FORMAT_WORDS
                    and value.split(None, 1)[0] in words and value in text]
            if not seen:
                continue
            counts = texts[texts.isin(seen)].value_counts()
        rare = counts[counts < limit]
        if len(rare):
            found.append({"column": str(name), "values": int(len(rare)),
                          "rows": int(rare.sum())})
    return found
