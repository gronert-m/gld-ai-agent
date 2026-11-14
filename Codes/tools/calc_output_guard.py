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
row index header (row_count, text_rows). Such output shows rows of the
data.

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


def snapshot(frame, skip=()) -> dict:
    """The columns of the loaded data, taken before the code runs. The code
    can put a new column in df. The snapshot keeps the loaded one."""
    return {name: frame[name] for name in frame.columns if name not in skip}


def row_count(value, columns=()) -> int:
    """The rows of the data in a value that the code prints: the length of
    a DataFrame or a Series whose index is the row index of df. 0 for any
    other value, for example a count by group.

    CHANGED (2026-11-14, rows printed as text or one row of df). A text
    counts its rows under a row index header (text_rows). A Series whose
    index holds only column names of df and whose name is no column name
    is one row of df, for example df.loc[7]."""
    import pandas as pd
    if isinstance(value, str):
        return text_rows(value)
    if not isinstance(value, (pd.DataFrame, pd.Series)):
        return 0
    if ROW in value.index.names:
        return len(value)
    names = set(columns)
    if (isinstance(value, pd.Series) and len(value) and names
            and value.name is not None and value.name not in names
            and all(label in names for label in value.index)):
        return 1
    return 0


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
