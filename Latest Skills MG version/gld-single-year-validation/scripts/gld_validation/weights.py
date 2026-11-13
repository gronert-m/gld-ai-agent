"""The state of the survey weight for the weighted checks.

Added 2026-11-04 (benchmark weights). The owner asked on 2026-11-04:
"Remove that validaton skill saying 1. only when weight is missing." The
external, bivariate and wage checks gave each row a weight of 1.0 when the
column weight was absent or blank in every row, and gave a blank weight the
value 1.0. Their figures were then counts of rows with the label "weighted".
Now a check uses the weight only:

- A weight in every row: the figures do not change.
- A weight that is blank in some rows: the check uses the rows with a weight,
  and one review issue gives the count of the rows with a blank weight.
- No weight (the column is absent or blank in every row): the check gives no
  weighted figure, and one review issue says so. The check never stops.
"""
from __future__ import annotations

import pandas as pd

WEIGHT = "weight"
FULL = "full"
PARTIAL = "partial"
MISSING = "missing"

MISSING_TEXT = ("The weight is missing: the column weight is absent or blank in every "
                "row. {what}")
PARTIAL_TEXT = ("{rows} {verb} a blank weight. The weighted figures use only the rows "
                "with a weight.")


class WeightMissing(ValueError):
    """A weighted figure was asked for a frame with no column weight."""


def weight_state(df: pd.DataFrame) -> tuple[str, int]:
    """(FULL, 0), (PARTIAL, the rows with a blank weight) or (MISSING, the
    rows of the frame). A value that does not read as a number is blank."""
    if WEIGHT not in df.columns:
        return MISSING, len(df)
    weight = pd.to_numeric(df[WEIGHT], errors="coerce")
    blank = int(weight.isna().sum())
    if len(df) and blank == len(df):
        return MISSING, blank
    return (PARTIAL, blank) if blank else (FULL, 0)


def weight_series(df: pd.DataFrame) -> pd.Series:
    """The weight of each row as a number, with no value for a blank weight.
    A sum then uses the rows with a weight only. It raises WeightMissing
    when the frame has no column weight."""
    if WEIGHT not in df.columns:
        raise WeightMissing("the column weight is absent")
    return pd.to_numeric(df[WEIGHT], errors="coerce")


def missing_text(what: str) -> str:
    """The plain message of a missing weight, with what the check did not do."""
    return MISSING_TEXT.format(what=what)


def partial_text(rows: int) -> str:
    """The plain message of a weight that is blank in ``rows`` rows."""
    return PARTIAL_TEXT.format(rows=f"{rows:,} row" if rows == 1 else f"{rows:,} rows",
                               verb="has" if rows == 1 else "have")
