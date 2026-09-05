"""Which variables in a dataset are GLD-relevant, judged by SHAPE.

The candidate mapping in the variable profiler matches English names and
English labels, so on a survey whose variables are called A1 and B07 with
Thai labels it finds nothing, and a consider-or-dismiss built on it would
dismiss a real survey. Shape does not speak a language:

    a survey weight is positive, continuous, non-integer, and takes many
    distinct values; age is integers filling most of 0-100; sex is a
    two-value code split somewhere near the middle; an id is close to
    unique per row; a month lives in 1-12.

A lookup table and a payroll extract fail every one of those shapes.

Each detector returns None or a Signal saying WHY it matched, because a
verdict a person cannot check is a verdict they cannot trust. Name-based
hints from the profiler's rules remain a second, confirming signal; they
are handled by the caller, never here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class Signal:
    variable: str
    gld_target: str     # which GLD variable this shape belongs to
    why: str            # the evidence, in words a person can check


# The shapes below are deliberately conservative. A false CONSIDER costs a
# person one look at a table; a false DISMISS silently drops a source
# dataset, so every threshold here leans toward keeping.

def weight_signal(name: str, series: pd.Series) -> Signal | None:
    """Positive, continuous, mostly non-integer, many distinct values."""
    values = pd.to_numeric(series, errors="coerce").dropna()
    if len(values) < 30 or (values <= 0).any():
        return None
    distinct = values.nunique()
    if distinct < max(30, len(values) // 100):
        return None
    fractional = (values % 1 != 0).mean()
    if fractional < 0.5:
        return None
    return Signal(name, "weight",
                  f"positive and continuous, {distinct} distinct values, "
                  f"{fractional:.0%} with decimals: the shape of a "
                  "sampling weight")


def age_signal(name: str, series: pd.Series) -> Signal | None:
    """Integers covering most of 0-100."""
    values = pd.to_numeric(series, errors="coerce").dropna()
    if len(values) < 30 or (values % 1 == 0).mean() < 0.99:
        return None
    if values.min() < 0 or values.max() > 110 or values.max() < 60:
        return None
    coverage = values.nunique()
    if coverage < 40:
        return None
    return Signal(name, "age",
                  f"integers from {int(values.min())} to {int(values.max())} "
                  f"with {coverage} distinct values: the shape of age")


def binary_signal(name: str, series: pd.Series) -> Signal | None:
    """Exactly two low codes, neither side rarer than one in five.

    Deliberately NOT called sex. Urban, employed and active have exactly
    this shape too, and all of them are GLD variables, so the shape is
    solid evidence of relevance while naming which one is a guess this
    module refuses to make. On a Georgian survey this fired on Sex,
    Urban_Rural, Active and Employed alike, every one a real GLD target.
    """
    values = series.dropna()
    if len(values) < 30 or values.nunique() != 2:
        return None
    share = values.value_counts(normalize=True).iloc[0]
    if share > 0.80:
        return None
    codes = sorted(str(v) for v in values.unique())
    if not set(codes) <= {"0", "1", "2", "1.0", "2.0", "0.0"}:
        return None
    return Signal(name, "a binary (sex/urban/employed)",
                  f"two codes {codes} split {share:.0%}/{1 - share:.0%}: "
                  "the shape of a GLD yes-no variable")


def id_signal(name: str, series: pd.Series) -> Signal | None:
    """Distinct for (nearly) every row.

    An id is LINKING evidence, never relevance evidence, and the caller
    must not count it toward consider-or-dismiss: every table of any kind
    has a key, and a crosswalk's code column has exactly this shape. On
    the Georgian survey the crosswalk earned three of these and nothing
    else, which is precisely how a lookup table should look."""
    values = series.dropna()
    if len(values) < 30:
        return None
    ratio = values.nunique() / len(values)
    if ratio < 0.5:
        return None
    return Signal(name, "hhid/pid",
                  f"{values.nunique()} distinct values over {len(values)} "
                  f"rows ({ratio:.0%}): the shape of an identifier")


def strata_signal(name: str, series: pd.Series) -> Signal | None:
    """Integer codes, moderate cardinality, each code carried by many rows."""
    values = pd.to_numeric(series, errors="coerce").dropna()
    if len(values) < 100 or (values % 1 == 0).mean() < 0.99:
        return None
    distinct = values.nunique()
    if not 4 <= distinct <= max(4, len(values) // 50):
        return None
    if values.value_counts().min() < 5:
        return None
    return Signal(name, "strata/psu",
                  f"{distinct} integer codes, every code on 5+ rows: the "
                  "shape of a stratum or cluster")


# Ordered so the most specific shape claims a variable first: age before
# strata (age IS integer codes), weight before id (a weight is near-unique
# too). One variable yields at most one signal.
# Substantive shapes say "this is survey content"; the id says only
# "rows have a key". Stage 1 counts the first kind alone.
SUBSTANTIVE = (age_signal, binary_signal, weight_signal,
               strata_signal)
DETECTORS = (*SUBSTANTIVE, id_signal)
LINKING_TARGET = "hhid/pid"


def dataset_signals(frame: pd.DataFrame) -> list[Signal]:
    """Every GLD-relevant variable in one dataset, judged by shape alone."""
    found: list[Signal] = []
    for name in frame.columns:
        series = frame[name]
        for detect in DETECTORS:
            try:
                signal = detect(str(name), series)
            except Exception:  # noqa: BLE001 - one odd column never stops the scan
                continue
            if signal is not None:
                found.append(signal)
                break
    return found
