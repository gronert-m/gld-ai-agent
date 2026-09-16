#!/usr/bin/env python3
"""How a survey's datasets relate: consider or dismiss, merge, append.

The stage after labels. Three questions, in order, each building on the
last:

  1. Which datasets belong in the GLD at all? A dataset is CONSIDERED
     when at least one variable has a GLD shape (see gld_signals; shape
     speaks every language). It is SUPERSEDED when another dataset holds
     the same people and the same variables and more. It is proposed
     DISMISSED only on positive evidence: no GLD-shaped variable and no
     link into the considered set.
  2. How do the considered datasets fit together? Datasets that share a
     key whose VALUES actually overlap form a merge set, each link with
     its measured cardinality (a household id repeated per person joins
     m:1; keys are compared in a canonical form so type and padding
     drift cannot hide a link). Sets with the same variables and
     different people form ONE append group with a source variable.
     Out of scope, deliberately: composite keys of two columns (a
     follow-up), concatenated ids (a split point is guesswork), and
     repeated NON-digit grouping keys (an alphanumeric hhid that never
     appears uniquely anywhere cannot be told from a code list).
  3. What links them, and what stands in the way: the key variables, a
     key named differently in one file, a key typed differently, and the
     rows that match nothing.

Everything here is a PROPOSAL, judged from the data alone, free and
local. Nothing is written into the survey; the do-file this stage emits
is a proposal with its save commented out, like the label do-files.

    python3 dataset_relationships.py <survey folder> --out <folder>
        [--hypotheses <json file>]

The hypotheses file carries relationship proposals from the
interpretation step or from the assembly agent; each proposal names its
source. Every proposal is validated before any read and then measured
with the same bars the native search uses. A proposal never changes a
verdict; measurement decides every edge.

The ``excluded`` argument of analyze() names datasets the agent set
aside. A set-aside dataset is still profiled and still reported, with
the verdict "set_aside" and the reason. It joins no pair test, no
merge set and no append group, and the do-files never name it. A
hypothesis that names a set-aside dataset is refused, never measured.
"""
from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path
from typing import Any

import pandas as pd

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(CODES / "varprofile"))
sys.path.insert(0, str(CODES / "readiness"))

import gld_signals  # noqa: E402

# A pair of datasets is TWINS when their variable sets overlap this much.
TWIN_VARIABLE_OVERLAP = 0.90
# Two id columns link when this share of the smaller side's values appears
# in the other. Person-to-person merges sit near 1.0; the bar is low
# because a partial link is still a link, and the orphans are reported.
LINK_VALUE_OVERLAP = 0.50
# Twins with id overlap above this hold the same people (supersede);
# below it they hold different people (append).
SAME_PEOPLE_OVERLAP = 0.50

# An id this close to unique is a real person key with a few doubled
# rows, and a person must look; below this it is simply not a key.
NEAR_UNIQUE_RATIO = 0.99

# An id fills its numeric range densely (300 ids across a span of a
# few hundred); a measure scatters sparsely (300 wages across many
# thousands). The floor separates the two without reading names.
ID_DENSITY_FLOOR = 0.5
# Same people is not the same as delivered twice: a panel interviews the
# same people again. A twin is a DUPLICATE only when every shared column
# agrees at least this much on cells where both sides hold a value
# (judged per column: a rotating panel changes a few columns completely
# while sixty others agree, and a pooled average would hide that).
DUPLICATE_COLUMN_AGREEMENT = 0.98
# How many shared ids the duplicate check compares. A sample, because
# the answer stabilizes long before the row count matters.
DUPLICATE_SAMPLE_IDS = 200
# Files above this size are not value-compared; both stay CONSIDER and a
# person decides. Never fall back to schema-only superseding: that is
# the exact mistake the panel guard exists to prevent.
DUPLICATE_COMPARE_MAX_BYTES = 500_000_000
# A Stata float holds integers exactly only up to 2^24. An id above it
# is already rounded at source, and no destring can rebuild the link.
FLOAT_EXACT_MAX = 16_777_215
# The GROUPING-KEY shape: a household id in a person file repeats per
# member, so it fails the id test, yet it is exactly what an m:1 merge
# needs. The bounds come from judge probes: distinct >= 30 keeps out
# line numbers and month codes; ratio < 0.5 is the id test's floor;
# ratio >= 0.02 and per-value group sizes of 2..20 (median) keep out
# strata, districts and 4-digit occupation codes, whose codes sit on
# far more rows each. Columns a substantive detector claimed (age,
# sex, weight, strata) are excluded before shape is even asked.
GROUP_KEY_MIN_DISTINCT = 30
GROUP_KEY_RATIO = (0.02, 0.5)
GROUP_KEY_SIZE = (2, 20)
# A merge needs a "1" side: a link is recorded only when one side's key
# is at least this unique, and the do-file emits an UNCOMMENTED merge
# only when that side is exactly unique (Stata aborts on duplicates).
UNIQUE_SIDE_RATIO = 0.90
# Append groups need agreement in both directions: containment catches
# the 5-of-6-variable quarter, and jaccard keeps a 10-variable extract
# out of a 40-variable group (containment 1.0, jaccard 0.25).
APPEND_JACCARD = 0.75
# The column the append chain adds so quarters stay distinguishable.
# The harmonizer maps it to the GLD wave variable.
GLD_SOURCE_VAR = "gld_append_source"
# A hypothesis from the interpretation step is measured with reads that
# fetch ONLY the named key columns, so no whole-frame size guard applies.
# A file above this byte cap still skips with an honest line, so a model
# proposal can never force an unbounded read.
HYPOTHESIS_READ_MAX_BYTES = 2_000_000_000
# The composite-key search, for pairs no single column links: hhid plus
# a line number is the most common person key in LFS deliveries. The
# FIRST component is a real key (distinct >= 30: the link and group
# columns); the SECOND may be small (a line number has ~11 distinct
# values at any file size). Ranked by uniqueness, capped so the search
# stays a couple of dozen pairs, judged by the same overlap and
# unique-side bars as single keys. Triples stay out of scope, said in
# the report when the search comes up empty.
COMPOSITE_FIRST_MAX = 6
COMPOSITE_SECOND_MAX = 4
COMPOSITE_SECOND_DISTINCT = (2, 30)
# The quasi-match, REPORT-ONLY: a renumbered panel holds the same
# people under new ids, so no id can prove it. Household COMPOSITION
# can: the multiset of (age, yes-no codes) across the members. Chance
# collisions live almost entirely in 1- and 2-member households (a
# (30, 28) couple exists everywhere), so households with fewer than
# QUASI_MIN_MEMBERS members leave the numerator and the denominator
# both. With that guard, a simulated chance share stays at or under
# 0.002 even in blocks of 200 households, while a simulated true
# panel with heaped ages and churn lands at 0.06-0.25. The numbers
# come from a simulation, not from a real survey. The share bar sits
# between the two, and the household floor keeps sampling noise out.
QUASI_MATCH_SHARE = 0.15
QUASI_MIN_HOUSEHOLDS = 50
QUASI_MIN_MEMBERS = 3
# A missing or topcoded age marks a placeholder convention that two
# unrelated files of one NSO can share, which is correlation the
# chance argument cannot see. Such households leave both sides of the
# share. When one composition still covers more than the cap of
# either file's comparable households, the check refuses to warn.
QUASI_AGE_TOPCODE = 98
QUASI_FINGERPRINT_CAP = 0.05
# Reported ages step +1 per member INDEPENDENTLY between waves, so
# the drift match is per member (a small bipartite check), never one
# global shift. The check is exact up to this household size; larger
# households compare with zero drift only.
QUASI_MAX_MEMBERS = 12
# A yes-no column joins the fingerprint only when it takes both
# values inside at least this share of multi-person households, in
# both files. Sex passes; urban is household-constant, adds nothing,
# and a wrong pick would quietly coarsen the fingerprint.
QUASI_BINARY_VARIATION = 0.5
# A block column must be constant within at least this share of each
# file's households, and its value sets must overlap on the min side.
QUASI_BLOCK_CONSTANT = 0.99
QUASI_BLOCK_OVERLAP = 0.5

DO_NAME = "DatasetAssembly_PROPOSED.do"
# The verification twin, emitted beside the proposal from the same code
# path. It measures every merge and append with a sentinel line and
# never asserts, so the verification pass can parse the counts.
VERIFY_DO_NAME = "DatasetAssembly_VERIFY.do"


def read_frame(path: Path, columns: list[str] | None = None) -> pd.DataFrame:
    """One dataset, values only. The declared encoding first, then
    WINDOWS-1252, the same order the completeness check reads with.
    ``columns`` restricts the read, so the duplicate check can fetch two
    keys and the shared columns without loading a whole panel file."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            return pd.read_stata(path, convert_categoricals=False,
                                 columns=columns)
        except UnicodeDecodeError:
            import pyreadstat  # noqa: PLC0415

            frame, _ = pyreadstat.read_dta(str(path), encoding="WINDOWS-1252",
                                           apply_value_formats=False,
                                           usecols=columns)
            return frame


def _canon_series(series: pd.Series) -> pd.Series:
    """Each key value as its canonical string, index preserved.

    "1.0" and 1 and "01" all mean the same id when files drift in type
    or padding: a numeric that is integral prints as its integer, a
    string is stripped, and a digit-only string loses leading zeros
    ("0" survives). The caller checks injectivity before trusting this.
    """
    values = series.dropna()
    if values.empty:
        return values.astype(str)
    if pd.api.types.is_numeric_dtype(values):
        nums = pd.to_numeric(values, errors="coerce")
        out = nums.astype(str)
        integral = nums.notna() & (nums % 1 == 0)
        # Cast through int64 so 42.0 prints "42"; ids beyond int64 stay
        # as float text, which at that size is already rounded anyway.
        try:
            out[integral] = nums[integral].astype("int64").astype(str)
        except (OverflowError, ValueError):
            pass
        return out
    text = values.astype(str).str.strip()
    text = text[text != ""]
    digits = text.str.fullmatch(r"[0-9]+")
    stripped = text.str.lstrip("0")
    stripped = stripped.where(stripped != "", "0")
    return text.where(~digits, stripped)


def _group_key_shape(series: pd.Series) -> bool:
    """Whether a column is shaped like a grouping key (hhid in a person
    file): id-like tokens, many distinct values, each on a few rows."""
    values = series.dropna()
    if len(values) < 100:
        return False
    if pd.api.types.is_numeric_dtype(values):
        nums = pd.to_numeric(values, errors="coerce").dropna()
        if len(nums) == 0 or (nums % 1 == 0).mean() < 0.99:
            return False
    else:
        text = values.astype(str).str.strip()
        if not text.str.fullmatch(r"[0-9]+").mean() >= 0.99:
            return False
    distinct = values.nunique()
    if distinct < GROUP_KEY_MIN_DISTINCT:
        return False
    ratio = distinct / len(values)
    if not GROUP_KEY_RATIO[0] <= ratio < GROUP_KEY_RATIO[1]:
        return False
    median_group = float(values.value_counts().median())
    return GROUP_KEY_SIZE[0] <= median_group <= GROUP_KEY_SIZE[1]


def _key_profile(series: pd.Series) -> dict[str, Any]:
    """Everything the linking layer needs to know about one key column.

    ``values`` is the canonical set used for overlap. When canonical
    strings collide INSIDE the column ("042" and "42" both present), the
    padding may carry meaning, so the raw values are kept, no alignment
    line may be emitted, and the collision is reported for a person.
    """
    raw = series.dropna()
    if not pd.api.types.is_numeric_dtype(raw):
        raw = raw.astype(str).str.strip()
        raw = raw[raw != ""]
    canon = _canon_series(series)
    raw_distinct = int(raw.nunique())
    collision = int(canon.nunique()) != raw_distinct
    colliding: list[str] = []
    if collision:
        groups = raw.groupby(canon).nunique()
        colliding = [str(g) for g, n in groups.items() if n > 1][:5]
    use = raw.astype(str) if collision else canon
    max_int = None
    min_int = None
    as_digits = use[use.str.fullmatch(r"[0-9]+")] if len(use) else use
    if len(as_digits):
        try:
            nums = as_digits.astype("int64").abs()
            max_int = int(nums.max())
            min_int = int(nums.min())
        except (OverflowError, ValueError):
            max_int = None
            min_int = None
    total = len(series)
    return {
        "values": set(use),
        "ratio": (raw_distinct / len(raw)) if len(raw) else 0.0,
        "distinct": raw_distinct,
        "nonmissing": int(len(raw)),
        # Stata's merge counts a missing key as a value, so exactness is
        # judged over ALL rows: one missing key already breaks 1:1.
        "exact_unique": bool(total and series.notna().all()
                             and raw_distinct == total),
        "missing_keys": int(series.isna().sum()),
        "float_typed": str(series.dtype) == "float32",
        "zero_padded": bool((not collision) and len(canon)
                            and not canon.equals(
                                series.dropna().astype(str).str.strip()
                                if not pd.api.types.is_numeric_dtype(series)
                                else canon)),
        "text": not pd.api.types.is_numeric_dtype(series),
        "all_digits": bool(len(use) and use.str.fullmatch(r"[0-9]+").all()),
        "collision": collision,
        "colliding": colliding,
        "max_int": max_int,
        "min_int": min_int,
    }


# --- stage 1: consider, supersede, dismiss --------------------------------

def profile_datasets(stata_dir: Path) -> list[dict[str, Any]]:
    """One record per .dta: its signals, its id columns, its id values."""
    records: list[dict[str, Any]] = []
    for path in sorted(stata_dir.glob("*.dta")):
        try:
            frame = read_frame(path)
        except Exception as exc:  # noqa: BLE001 - one bad file is a row, not a stop
            records.append({"name": path.name, "error": f"{type(exc).__name__}: {exc}",
                            "rows": 0, "columns": [], "substantive": [],
                            "link_vars": {}, "group_vars": {},
                            "small_vars": {}, "key_meta": {},
                            "value_labels": {}, "dtypes": {}})
            continue
        signals = gld_signals.dataset_signals(frame)
        substantive = [s for s in signals
                       if s.gld_target != gld_signals.LINKING_TARGET]
        link_vars: dict[str, set] = {}
        group_vars: dict[str, set] = {}
        key_meta: dict[str, dict[str, Any]] = {}
        claimed = {s.variable for s in signals}
        for s in signals:
            if s.gld_target == gld_signals.LINKING_TARGET:
                profile = _key_profile(frame[s.variable])
                link_vars[s.variable] = profile.pop("values")
                key_meta[s.variable] = profile
        for name in frame.columns:
            column = str(name)
            if column in claimed or column in link_vars:
                continue
            if _group_key_shape(frame[column]):
                profile = _key_profile(frame[column])
                group_vars[column] = profile.pop("values")
                profile["group"] = True
                key_meta[column] = profile
        small_vars: dict[str, float] = {}
        # A line number is shaped exactly like a stratum (a few integer
        # codes, each on many rows) or like a binary, so the substantive
        # claim must not bar it from the composite-key candidate pool:
        # the tuple-uniqueness bar is the real judge there, and hhid
        # plus a true stratum never reaches it (households nest inside
        # strata, so the tuple adds nothing). Age stays excluded: an
        # age-based key can align rows and still be the wrong meaning.
        second_ok = {s.variable for s in signals
                     if s.gld_target in ("strata/psu",
                                         "a binary (sex/urban/employed)")}
        for name in frame.columns:
            column = str(name)
            if column in link_vars or column in group_vars:
                continue
            if column in claimed and column not in second_ok:
                continue
            series = frame[column].dropna()
            if len(series) < 30:
                continue
            if pd.api.types.is_numeric_dtype(series):
                nums = pd.to_numeric(series, errors="coerce").dropna()
                if len(nums) == 0 or (nums % 1 == 0).mean() < 0.99:
                    continue
            elif not series.astype(str).str.strip().str.fullmatch(
                    r"[0-9]+").mean() >= 0.99:
                continue
            distinct = series.nunique()
            low, high = COMPOSITE_SECOND_DISTINCT
            if low <= distinct < high:
                small_vars[column] = distinct / len(series)
        value_labels: dict[str, dict] = {}
        try:
            import pyreadstat  # noqa: PLC0415

            _, meta = pyreadstat.read_dta(str(path), metadataonly=True)
            value_labels = {label: dict(mapping) for label, mapping
                            in (meta.value_labels or {}).items()}
        except Exception:  # noqa: BLE001 - labels are advisory here
            value_labels = {}
        records.append({
            "name": path.name,
            "path": str(path),
            "size": int(path.stat().st_size),
            "rows": int(len(frame)),
            "columns": [str(c) for c in frame.columns],
            "substantive": substantive,
            "link_vars": link_vars,
            "group_vars": group_vars,
            "small_vars": small_vars,
            "key_meta": key_meta,
            "value_labels": value_labels,
            "dtypes": {str(c): str(frame[c].dtype) for c in frame.columns},
            "missing_cells": int(frame.isna().sum().sum()),
        })
    return records


def _variable_overlap(a: list[str], b: list[str]) -> float:
    one, two = {v.lower() for v in a}, {v.lower() for v in b}
    if not one or not two:
        return 0.0
    return len(one & two) / len(one | two)


def _containment(a: list[str], b: list[str]) -> float:
    """How much the smaller variable set sits inside the larger.

    The twin measure. A file that is another file minus one variable is
    exactly the delivered-twice case, and jaccard under-counts it: four
    shared of five total reads 0.80 and misses the 0.90 bar, while every
    variable of the smaller file being in the larger is the whole story.
    """
    one, two = {v.lower() for v in a}, {v.lower() for v in b}
    if not one or not two:
        return 0.0
    return len(one & two) / min(len(one), len(two))


def _id_overlap(a: dict[str, set], b: dict[str, set]) -> float | None:
    """The best value overlap across id columns the two datasets share.

    None when they share no comparable id column at all. That case is
    NOT zero: zero means a shared column PROVED the people differ, None
    means nothing here can prove anything, and a caller that treats the
    two alike supersedes one half of a year with the other, which is how
    the first version of this file behaved.
    """
    best = None
    for name, values in a.items():
        for other, theirs in b.items():
            if name.lower() != other.lower() or not values or not theirs:
                continue
            overlap = len(values & theirs) / min(len(values), len(theirs))
            best = overlap if best is None else max(best, overlap)
    return best


def _shared_unique_key(rec: dict[str, Any], other: dict[str, Any]) -> str | None:
    """The best shared id column for aligning two twins, or None."""
    best, best_ratio = None, 0.0
    for name in rec["link_vars"]:
        for theirs in other["link_vars"]:
            if name.lower() != theirs.lower():
                continue
            ratio = min(rec["key_meta"][name]["ratio"],
                        other["key_meta"][theirs]["ratio"])
            if ratio > best_ratio:
                best, best_ratio = name, ratio
    return best if best_ratio >= 0.9 else None


def _row_counter_key(rec: dict[str, Any], name: str) -> bool:
    """Whether this key is just 1..n: such keys overlap across ANY two
    files of similar size and prove nothing about shared people."""
    meta = rec["key_meta"].get(name) or {}
    values = rec["link_vars"].get(name) or set()
    if not values or not meta.get("all_digits"):
        return False
    n = len(values)
    return (meta.get("max_int") == n and meta.get("exact_unique")
            and n == rec["rows"])


def twin_is_duplicate(rec: dict[str, Any],
                      other: dict[str, Any]) -> tuple[str, str]:
    """("duplicate" | "repeated" | "inconclusive", the reason in words).

    Same people plus same schema is NOT yet "delivered twice": a panel
    interviews the same people again. The proof is in the VALUES, judged
    per column on a sample of shared ids, over cells where both sides
    hold a value. Every shared column agreeing is a duplicate; any one
    column disagreeing is repeated measurement, and both files stay.
    """
    import hashlib  # noqa: PLC0415

    path_a, path_b = Path(rec["path"]), Path(other["path"])
    if rec["size"] == other["size"]:
        digest_a = hashlib.sha256(path_a.read_bytes()).hexdigest()
        if digest_a == hashlib.sha256(path_b.read_bytes()).hexdigest():
            return "duplicate", "the two files hold identical bytes"
    if max(rec["size"], other["size"]) > DUPLICATE_COMPARE_MAX_BYTES:
        return "inconclusive", ("too large to value-compare; nothing is "
                                "superseded on schema alone")
    key = _shared_unique_key(rec, other)
    if key is None:
        return "inconclusive", "no shared near-unique key to align rows on"
    shared = sorted(({c.lower(): c for c in rec["columns"]}.keys()
                     & {c.lower(): c for c in other["columns"]}.keys())
                    - {key.lower()})
    case_a = {c.lower(): c for c in rec["columns"]}
    case_b = {c.lower(): c for c in other["columns"]}
    if not shared:
        return "inconclusive", "no shared column besides the key"
    try:
        frame_a = read_frame(path_a, columns=[case_a[key.lower()],
                                              *[case_a[c] for c in shared]])
        frame_b = read_frame(path_b, columns=[case_b[key.lower()],
                                              *[case_b[c] for c in shared]])
    except Exception as exc:  # noqa: BLE001 - a failed read decides nothing
        return "inconclusive", f"could not re-read for comparison: {exc}"
    frame_a.columns = [str(c).lower() for c in frame_a.columns]
    frame_b.columns = [str(c).lower() for c in frame_b.columns]
    key_l = key.lower()
    for frame in (frame_a, frame_b):
        frame[key_l] = _canon_series(frame[key_l]).reindex(frame.index)
        frame.dropna(subset=[key_l], inplace=True)
        frame.drop_duplicates(subset=[key_l], keep=False, inplace=True)
    ids = sorted(set(frame_a[key_l]) & set(frame_b[key_l]))[:DUPLICATE_SAMPLE_IDS]
    if not ids:
        return "inconclusive", ("the shared key matched no sampled rows "
                                "after alignment")
    left = frame_a[frame_a[key_l].isin(ids)].set_index(key_l).sort_index()
    right = frame_b[frame_b[key_l].isin(ids)].set_index(key_l).sort_index()
    import numpy as np  # noqa: PLC0415

    disagreeing: list[str] = []
    for column in shared:
        a, b = left[column], right[column]
        both = a.notna() & b.notna()
        if not both.any():
            continue
        if (pd.api.types.is_numeric_dtype(a)
                and pd.api.types.is_numeric_dtype(b)):
            agree = np.isclose(a[both].astype(float), b[both].astype(float),
                               rtol=1e-5)
        else:
            agree = (a[both].astype(str).str.strip()
                     == b[both].astype(str).str.strip())
        if float(pd.Series(agree).mean()) < DUPLICATE_COLUMN_AGREEMENT:
            disagreeing.append(column)
    if not disagreeing:
        return "duplicate", ("every shared column agrees on the sampled "
                             "shared ids")
    counter = _row_counter_key(rec, key) and _row_counter_key(other, key)
    if counter:
        return "repeated", (f"{key} runs 1..n in both files, so it may be "
                            "a row counter rather than a person id; the "
                            f"answers differ in {len(disagreeing)} shared "
                            "column(s)")
    return "repeated", (f"the answers differ in "
                        f"{len(disagreeing)} shared column(s) "
                        f"({', '.join(disagreeing[:4])}"
                        f"{', ...' if len(disagreeing) > 4 else ''}): "
                        "repeated measurement (waves or a panel), or the "
                        "key may be a row counter")


def decide_verdicts(records: list[dict[str, Any]]) -> None:
    """Stage 1, written onto the records: verdict and why.

    The order of the rules is the order of caution. Substantive shape
    keeps a dataset outright. Twins holding the same people yield to the
    richer twin. A dataset with no shape of its own but a real link into
    a considered dataset is kept as auxiliary, because a file that merges
    cleanly into the survey belongs to it (a family-size file with one id
    and one count is exactly this). Only what is left is proposed for
    dismissal, and the reason is stated.
    """
    for rec in records:
        if rec.get("verdict") == "set_aside":
            # The agent set this dataset aside before the verdicts ran.
            # It keeps that verdict and joins no pair test below.
            continue
        if rec.get("error"):
            rec["verdict"], rec["why"] = "UNREADABLE", rec["error"]
        elif rec["substantive"]:
            rec["verdict"] = "CONSIDER"
            first = rec["substantive"][0]
            rec["why"] = (f"{len(rec['substantive'])} GLD-shaped variable(s); "
                          f"first: {first.variable}, {first.why}")
        else:
            rec["verdict"], rec["why"] = "DISMISS", ""

    considered = [r for r in records if r["verdict"] == "CONSIDER"]

    # twins with the same people: the richer one stays
    for rec in considered:
        if rec["verdict"] != "CONSIDER":
            continue
        for other in considered:
            if other is rec or other["verdict"] != "CONSIDER":
                continue
            if _containment(rec["columns"], other["columns"]) < TWIN_VARIABLE_OVERLAP:
                continue
            ids = _id_overlap(rec["link_vars"], other["link_vars"])
            if ids is not None:
                same_people = ids >= SAME_PEOPLE_OVERLAP
            else:
                # No shared id column, so nothing PROVES anything. Twins
                # delivered twice share their row count; two halves of a
                # year rarely do to within 2%.
                same_people = (abs(rec["rows"] - other["rows"])
                               <= 0.02 * max(rec["rows"], other["rows"]))
            if not same_people:
                continue
            # Same people and same schema could still be a PANEL: the
            # same people interviewed again. Only the values can tell.
            call, reason = twin_is_duplicate(rec, other)
            if call != "duplicate":
                # Nothing is superseded on schema alone, in either
                # unresolved direction. Recorded on both records so the
                # report, the issues, and the append stage all see it.
                for record, twin in ((rec, other), (other, rec)):
                    pairs = record.setdefault("twin_notes", [])
                    if not any(n["with"] == twin["name"] for n in pairs):
                        pairs.append({"with": twin["name"], "call": call,
                                      "why": reason})
                continue
            better = sorted(
                [rec, other],
                key=lambda r: (-len(r["columns"]), -r["rows"],
                               r.get("missing_cells", 0), r["name"]))[0]
            worse = other if better is rec else rec
            worse["verdict"] = "SUPERSEDED"
            worse["superseded_by"] = better["name"]
            worse["why"] = (
                f"{better['name']} holds the same people "
                f"({_containment(rec['columns'], other['columns']):.0%} "
                f"of the smaller file's variables are in it) with "
                f"{len(better['columns'])} variables to {len(worse['columns'])} "
                f"and {better['rows']:,} rows to {worse['rows']:,}, "
                f"and {reason}. Keep the fuller one.")

    # no shape of its own, but a real link into the considered set
    considered = [r for r in records if r["verdict"] == "CONSIDER"]
    for rec in records:
        if rec["verdict"] != "DISMISS":
            continue
        for other in considered:
            overlap = _id_overlap(rec["link_vars"], other["link_vars"])
            grouped = _id_overlap(rec["link_vars"],
                                  other.get("group_vars") or {})
            if grouped is not None and (overlap is None or grouped > overlap):
                overlap = grouped
            if overlap is not None and overlap >= LINK_VALUE_OVERLAP:
                rec["verdict"] = "CONSIDER"
                rec["linked"] = True
                rec["why"] = (f"no GLD-shaped variable of its own, but its id "
                              f"matches {overlap:.0%} of {other['name']}: an "
                              "auxiliary file of the same survey")
                break
        else:
            names = ", ".join(list(rec["link_vars"]) or ["none"])
            rec["why"] = ("no variable has a GLD shape (no weight, age, "
                          "sex-like code or stratum) and no id links "
                          f"it to a considered dataset (id-shaped: {names}). "
                          "A lookup table or an extract, not a source.")


# --- stage 2: merge sets and appends --------------------------------------

def _pair_link(rec: dict[str, Any], other: dict[str, Any]
               ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """(the best qualifying link, the best m:m note) for one pair.

    A candidate key is a shared column from either the unique ids
    (link_vars, where near-name matching is allowed because near-unique
    values are their own guard) or the grouping keys (group_vars, exact
    lowercase names only: small code sets overlap by coincidence, so the
    name must carry the claim). A link QUALIFIES when the values overlap
    and one side is unique enough to be the "1" of a merge; the best
    qualifying candidate wins by the larger MINIMUM ratio, so a person
    id beats a household id when both connect the same pair.
    """
    mine = {**rec["link_vars"], **rec.get("group_vars", {})}
    theirs = {**other["link_vars"], **other.get("group_vars", {})}
    best: dict[str, Any] | None = None
    best_rank: tuple = ()
    best_mm: dict[str, Any] | None = None
    for name, values in mine.items():
        for other_name, their_values in theirs.items():
            if not values or not their_values:
                continue
            exact = name.lower() == other_name.lower()
            group_side = (name in rec.get("group_vars", {})
                          or other_name in other.get("group_vars", {}))
            if not exact:
                if group_side:
                    continue
                core = name.lower().rstrip("0123456789_")
                if core != other_name.lower().rstrip("0123456789_"):
                    continue
            overlap = len(values & their_values) / min(len(values),
                                                       len(their_values))
            if overlap < LINK_VALUE_OVERLAP:
                continue
            meta_a = rec["key_meta"].get(name, {})
            meta_b = other["key_meta"].get(other_name, {})
            ratio_a = meta_a.get("ratio", 0.0)
            ratio_b = meta_b.get("ratio", 0.0)
            if max(ratio_a, ratio_b) < UNIQUE_SIDE_RATIO:
                note = {"a": rec["name"], "b": other["name"],
                        "column": name, "overlap": round(overlap, 4)}
                if best_mm is None or overlap > best_mm["overlap"]:
                    best_mm = note
                continue
            rank = (min(ratio_a, ratio_b), overlap, exact)
            if best is not None and rank <= best_rank:
                continue
            best_rank = rank
            exact_a = bool(meta_a.get("exact_unique"))
            exact_b = bool(meta_b.get("exact_unique"))
            if exact_a and exact_b:
                cardinality, one_side = "1:1", "both"
            elif exact_b:
                cardinality, one_side = "m:1", "b"
            elif exact_a:
                cardinality, one_side = "1:m", "a"
            else:
                cardinality, one_side = "m:m", "neither"
            best = {"a": rec["name"], "b": other["name"],
                    "found_by": "shapes",
                    "overlap": round(overlap, 4),
                    "cardinality": cardinality, "one_side": one_side,
                    "sizes": [len(values), len(their_values)],
                    "missing_keys": [meta_a.get("missing_keys", 0),
                                     meta_b.get("missing_keys", 0)]}
            if exact:
                best["on"] = name if name == other_name else other_name
                if name != other_name:
                    best["rename"] = {"in": rec["name"], "from": name,
                                      "to": other_name}
            elif other_name.lower() == name.lower().rstrip("0123456789_"):
                best["on"] = other_name
                best["rename"] = {"in": rec["name"], "from": name,
                                  "to": other_name}
            else:
                best["on"] = name
                best["rename"] = {"in": other["name"], "from": other_name,
                                  "to": name}
    return best, best_mm


def _composite_link(rec: dict[str, Any], other: dict[str, Any]
                    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """(a two-column link, or a searched-and-empty note) for one pair.

    Tried only when no single column links the pair. First components
    are the pair's real key columns, second components its small
    integer columns (a line number), both shared by exact lowercase
    name. The two frames are re-read ONCE each with just the candidate
    columns; tuples are canonicalized per component, and the same
    overlap and unique-side bars as single keys decide. The note names
    the candidates when nothing passes, because a key of three or more
    columns stays out of scope and a person should know where to look.
    The note is a dict: "text" carries the sentence for the issues,
    "candidates" carries the searched column names for the JSON.
    """
    def firsts(record: dict[str, Any]) -> dict[str, float]:
        out = {}
        for name in {**record["link_vars"], **record.get("group_vars", {})}:
            out[name] = record["key_meta"].get(name, {}).get("ratio", 0.0)
        return out

    mine_first, mine_second = firsts(rec), rec.get("small_vars") or {}
    theirs_first, theirs_second = firsts(other), other.get("small_vars") or {}
    shared_first = sorted(
        {n for n in mine_first if n.lower() in
         {t.lower(): t for t in theirs_first}},
        key=lambda n: -mine_first[n])[:COMPOSITE_FIRST_MAX]
    theirs_first_by_lower = {t.lower(): t for t in theirs_first}
    theirs_second_by_lower = {t.lower(): t for t in theirs_second}
    shared_second = sorted(
        (n for n in mine_second if n.lower() in theirs_second_by_lower),
        key=lambda n: -mine_second[n])[:COMPOSITE_SECOND_MAX]
    if not shared_first or not shared_second:
        return None, None
    if max(rec["size"], other["size"]) > DUPLICATE_COMPARE_MAX_BYTES:
        return None, None
    needed_a = shared_first + shared_second
    needed_b = [theirs_first_by_lower.get(n.lower())
                or theirs_second_by_lower[n.lower()] for n in needed_a]
    try:
        frame_a = read_frame(Path(rec["path"]), columns=needed_a)
        frame_b = read_frame(Path(other["path"]), columns=needed_b)
    except Exception:  # noqa: BLE001 - a failed read proposes nothing
        return None, None
    frame_a.columns = [str(c).lower() for c in frame_a.columns]
    frame_b.columns = [str(c).lower() for c in frame_b.columns]

    def tuples(frame: pd.DataFrame, k1: str, k2: str):
        one = _canon_series(frame[k1]).reindex(frame.index)
        two = _canon_series(frame[k2]).reindex(frame.index)
        keep = one.notna() & two.notna()
        pairs = list(zip(one[keep], two[keep]))
        distinct = len(set(pairs))
        total = len(frame)
        return (set(pairs), distinct / len(pairs) if pairs else 0.0,
                bool(total and keep.all() and distinct == total))

    best, best_rank = None, ()
    for k1 in shared_first:
        for k2 in shared_second:
            vals_a, ratio_a, exact_a = tuples(frame_a, k1.lower(), k2.lower())
            vals_b, ratio_b, exact_b = tuples(frame_b, k1.lower(), k2.lower())
            if not vals_a or not vals_b:
                continue
            overlap = len(vals_a & vals_b) / min(len(vals_a), len(vals_b))
            if overlap < LINK_VALUE_OVERLAP:
                continue
            if max(ratio_a, ratio_b) < UNIQUE_SIDE_RATIO:
                continue
            rank = (min(ratio_a, ratio_b), overlap)
            if best is not None and rank <= best_rank:
                continue
            best_rank = rank
            if exact_a and exact_b:
                cardinality, one_side = "1:1", "both"
            elif exact_b:
                cardinality, one_side = "m:1", "b"
            elif exact_a:
                cardinality, one_side = "1:m", "a"
            else:
                continue  # neither side exact: not worth a composite claim
            destring: dict[str, list[str]] = {}
            other_cols = (theirs_first_by_lower[k1.lower()],
                          theirs_second_by_lower[k2.lower()])
            for record, frame_cols in ((rec, (k1, k2)), (other, other_cols)):
                for column, canonical in zip(frame_cols, (k1, k2)):
                    dtype = record["dtypes"].get(column, "").lower()
                    if dtype.startswith(("object", "str")):
                        destring.setdefault(record["name"], []).append(canonical)
            best = {"a": rec["name"], "b": other["name"],
                    "on": [k1, k2], "composite": True,
                    "found_by": "shapes",
                    "overlap": round(overlap, 4),
                    "cardinality": cardinality, "one_side": one_side,
                    "sizes": [len(vals_a), len(vals_b)],
                    "missing_keys": [0, 0],
                    "destring": destring}
            renames = [{"from": own, "to": canonical}
                       for own, canonical in zip(other_cols, (k1, k2)) if own != canonical]
            if renames:
                best["renames"] = {other["name"]: renames}
    if best is not None:
        return best, None
    candidates = sorted(set(shared_first) | set(shared_second))
    note = {
        "text": (f"{rec['name']} and {other['name']}: single columns and "
                 "pairs of columns were searched and no key links them; a "
                 "key of three or more columns may exist among: "
                 + ", ".join(candidates)),
        "candidates": candidates,
    }
    return None, note


def _suffix_hidden_candidates(rec: dict[str, Any], other: dict[str, Any]
                              ) -> list[dict[str, str]]:
    """Key-shaped name pairs that match once each file's own suffix
    goes. The IND PLFS delivery names its keys per file (fsu_p in the
    person file, fsu_h in the household file), so no shared name
    exists and the composite search never starts. The scan is static
    and name-based. It proposes no merge; it tells a person where to
    look.

    The trigger is strict so the note stays honest. A name's stem is
    the part before its last underscore; an underscore-less name is
    its own stem. At least two distinct stems must match, because a
    key of one column is single-key territory. Each file must use one
    suffix across the matched pairs, because a per-file suffix is
    constant within its file by definition.
    """
    def pool(record: dict[str, Any]) -> list[str]:
        names = set(record.get("link_vars") or {})
        names |= set(record.get("group_vars") or {})
        names |= set(record.get("small_vars") or {})
        return sorted(names)

    def split(name: str) -> tuple[str, str]:
        base, sep, tail = name.lower().rpartition("_")
        if sep and base:
            return base, tail
        return name.lower(), ""

    pairs: list[dict[str, str]] = []
    for name in pool(rec):
        stem_a, suffix_a = split(name)
        if len(stem_a) < 2:
            continue
        for their in pool(other):
            if their.lower() == name.lower():
                continue
            stem_b, suffix_b = split(their)
            if stem_a != stem_b or suffix_a == suffix_b:
                continue
            pairs.append({"in_a": name, "in_b": their, "stem": stem_a})
    if len({p["stem"] for p in pairs}) < 2:
        return []
    if len({split(p["in_a"])[1] for p in pairs}) != 1:
        return []
    if len({split(p["in_b"])[1] for p in pairs}) != 1:
        return []
    return sorted(pairs, key=lambda p: p["stem"])


# --- measured multi-column keys (suffix stems and hypotheses) -------------

def _canon_component(series: pd.Series) -> tuple[pd.Series, bool]:
    """(canonical strings for one key component, collision flag).

    The canonical-collision rule from _key_profile, applied per
    component. When canonical strings collide inside a text column, the
    padding may carry meaning, so the raw strings are used and no
    destring may be proposed for that component. A numeric column
    cannot collide: distinct numbers keep distinct canonical strings.
    """
    values = series.dropna()
    if pd.api.types.is_numeric_dtype(values):
        return _canon_series(series), False
    raw = values.astype(str).str.strip()
    raw = raw[raw != ""]
    canon = _canon_series(series)
    if int(canon.nunique()) != int(raw.nunique()):
        return raw, True
    return canon, False


def _tuple_side(frame: pd.DataFrame, columns: list[str]) -> dict[str, Any]:
    """One file's side of an aligned key tuple, measured.

    The components canonicalize through _canon_component, the tuples
    keep only rows where every component is present, and exactness is
    judged over ALL rows, the same convention the single-key profile
    uses (one missing key already breaks 1:1).
    """
    parts: list[pd.Series] = []
    collisions: list[int] = []
    for index, column in enumerate(columns):
        canon, collision = _canon_component(frame[column])
        parts.append(canon.reindex(frame.index))
        if collision:
            collisions.append(index)
    keep = parts[0].notna()
    for part in parts[1:]:
        keep &= part.notna()
    tuples = list(zip(*(part[keep] for part in parts)))
    distinct = len(set(tuples))
    total = len(frame)
    return {
        "values": set(tuples),
        "ratio": distinct / len(tuples) if tuples else 0.0,
        "exact": bool(total and keep.all() and distinct == total),
        "missing": int(total - int(keep.sum())),
        "collisions": collisions,
    }


def _judge_tuple(side_a: dict[str, Any], side_b: dict[str, Any]
                 ) -> tuple[dict[str, Any] | None, str | None]:
    """(the measured facts for an edge, None) or (None, why it fails).

    Every native bar applies: the value-overlap floor, the unique-side
    ratio, and at least one side exactly unique on the tuple. The
    cardinality is measured, never assumed.
    """
    if not side_a["values"] or not side_b["values"]:
        return None, "one side holds no complete key tuple"
    overlap = (len(side_a["values"] & side_b["values"])
               / min(len(side_a["values"]), len(side_b["values"])))
    if overlap < LINK_VALUE_OVERLAP:
        return None, (f"measured overlap {overlap:.2f} is under "
                      f"{LINK_VALUE_OVERLAP}")
    if max(side_a["ratio"], side_b["ratio"]) < UNIQUE_SIDE_RATIO:
        return None, ("neither side is near-unique on the tuple (ratios "
                      f"{side_a['ratio']:.2f} and {side_b['ratio']:.2f})")
    if side_a["exact"] and side_b["exact"]:
        cardinality, one_side = "1:1", "both"
    elif side_b["exact"]:
        cardinality, one_side = "m:1", "b"
    elif side_a["exact"]:
        cardinality, one_side = "1:m", "a"
    else:
        return None, "no side is exactly unique on the tuple"
    return {"overlap": round(overlap, 4),
            "cardinality": cardinality, "one_side": one_side,
            "sizes": [len(side_a["values"]), len(side_b["values"])],
            "missing_keys": [side_a["missing"], side_b["missing"]]}, None


def _emit_order(record: dict[str, Any]) -> tuple:
    """The sort key the do-file emitter uses to pick its base member.
    The record that sorts first keeps its key names; the other side
    renames to them, so the using side renames to the in-memory side."""
    return (-record.get("rows", 0), -len(record.get("columns", [])),
            record["name"])


def _measured_tuple_link(rec: dict[str, Any], other: dict[str, Any],
                         cols_a: list[str], cols_b: list[str],
                         found_by: str
                         ) -> tuple[dict[str, Any] | None, str | None]:
    """(a measured edge over an aligned key tuple, None) or (None, why).

    Shared by the suffix-stem free pass and the hypothesis path. The
    reads fetch ONLY the named columns. The keeper side (the emitter's
    base order) keeps its names; the other side carries a per-member
    rename list, and link["on"] holds the post-rename names.
    """
    try:
        frame_a = read_frame(Path(rec["path"]), columns=cols_a)
        frame_b = read_frame(Path(other["path"]), columns=cols_b)
    except Exception as exc:  # noqa: BLE001 - a failed read proposes nothing
        return None, f"could not read the key columns: {exc}"
    side_a = _tuple_side(frame_a, cols_a)
    side_b = _tuple_side(frame_b, cols_b)
    facts, why = _judge_tuple(side_a, side_b)
    if facts is None:
        return None, why
    keeper_is_a = _emit_order(rec) <= _emit_order(other)
    if keeper_is_a:
        keeper, follower = rec, other
        keeper_cols, follower_cols = cols_a, cols_b
    else:
        keeper, follower = other, rec
        keeper_cols, follower_cols = cols_b, cols_a
    follower_names = set(follower["columns"])
    renames: list[dict[str, str]] = []
    for from_name, to_name in zip(follower_cols, keeper_cols):
        if from_name == to_name:
            continue
        if to_name in follower_names:
            return None, (f"renaming {from_name} to {to_name} would "
                          f"collide with a column {follower['name']} "
                          "already holds")
        renames.append({"from": from_name, "to": to_name})
    # Every position's post-rename name is the keeper's column there.
    # A collision component proposes no destring, like the single-key
    # rule: the padding may carry meaning.
    blocked = set(side_a["collisions"]) | set(side_b["collisions"])
    destring: dict[str, list[str]] = {}
    for record, own_cols in ((rec, cols_a), (other, cols_b)):
        for index, column in enumerate(own_cols):
            if index in blocked:
                continue
            dtype = record["dtypes"].get(column, "").lower()
            if dtype.startswith(("object", "str")):
                destring.setdefault(record["name"],
                                    []).append(keeper_cols[index])
    link: dict[str, Any] = {
        "a": rec["name"], "b": other["name"],
        "on": list(keeper_cols),
        "found_by": found_by,
        **facts,
        "destring": destring,
    }
    if len(keeper_cols) > 1:
        link["composite"] = True
    if renames:
        link["renames"] = {follower["name"]: renames}
    return link, None


def _suffix_stem_link(rec: dict[str, Any], other: dict[str, Any],
                      hidden: list[dict[str, str]]
                      ) -> tuple[dict[str, Any] | None, str | None]:
    """Amendment 1, the free pass: measure the suffix-hidden stems.

    The candidates the suffix scan names are aligned stem by stem and
    measured with every native bar, at zero cost, in the ordinary
    static run. A pair that passes becomes a real edge with
    found_by "suffix_stems". A failing pair keeps the honest note,
    extended with the measured reason.
    """
    if max(rec["size"], other["size"]) > DUPLICATE_COMPARE_MAX_BYTES:
        return None, "a file exceeds the value-compare byte cap"
    cols_a = [p["in_a"] for p in hidden]
    cols_b = [p["in_b"] for p in hidden]
    return _measured_tuple_link(rec, other, cols_a, cols_b, "suffix_stems")


# --- the quasi-match: same people under new ids ---------------------------

def _quasi_code(value: Any) -> str | None:
    """One code value as a canonical string, so 1, 1.0 and "1" agree
    across files. None marks a missing value."""
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    try:
        number = float(value)
        if number == int(number):
            return str(int(number))
        return str(number)
    except (TypeError, ValueError):
        text = str(value).strip()
        return text or None


def _quasi_columns(rec: dict[str, Any], other: dict[str, Any]
                   ) -> tuple[dict[str, Any] | None, str | None]:
    """(the column plan for one pair, None) or (None, why it cannot run).

    Everything is found by SHAPE and shared lowercase NAME, never by an
    English word list: the age column is the shared age-shaped column,
    the yes-no candidates are the shared binary-shaped columns, and the
    block candidates are the shared strata-shaped columns. The check
    never claims which binary is sex; the sentence names the columns it
    used. The household column is chosen per file from the group-shaped
    columns (the finest one wins), because a renumbered panel renames
    and renumbers its household id, so no cross-file name can be asked.
    """
    def by_target(record: dict[str, Any], target: str) -> dict[str, str]:
        return {s.variable.lower(): s.variable
                for s in record["substantive"] if s.gld_target == target}

    def household(record: dict[str, Any]) -> str | None:
        groups = record.get("group_vars") or {}
        if not groups:
            return None
        return sorted(groups, key=lambda n: (-len(groups[n]), n))[0]

    hh_a, hh_b = household(rec), household(other)
    if hh_a is None or hh_b is None:
        missing = rec["name"] if hh_a is None else other["name"]
        return None, f"no household grouping column in {missing}"
    ages = sorted(set(by_target(rec, "age")) & set(by_target(other, "age")))
    if not ages:
        return None, "no shared age-shaped column"
    binary = "a binary (sex/urban/employed)"
    binaries = sorted(set(by_target(rec, binary))
                      & set(by_target(other, binary)))
    blocks = sorted(set(by_target(rec, "strata/psu"))
                    & set(by_target(other, "strata/psu")))
    return {"hh": {rec["name"]: hh_a, other["name"]: hh_b},
            "age": ages[0], "binaries": binaries, "blocks": blocks}, None


def _quasi_prepare(record: dict[str, Any], hh_col: str, age: str,
                   binaries: list[str], blocks: list[str],
                   cache: dict[tuple, Any]) -> dict[str, Any] | None:
    """One file read once, grouped into households, with the per-column
    facts the pair-level rules need. Cached per (file, columns), so a
    four-part append group reads each file once, not once per edge."""
    key = (record["name"], hh_col.lower(), age, tuple(binaries),
           tuple(blocks))
    if key in cache:
        return cache[key]
    case = {c.lower(): c for c in record["columns"]}
    wanted = [hh_col] + [case[c] for c in [age, *binaries, *blocks]
                         if c in case and case[c] != hh_col]
    try:
        frame = read_frame(Path(record["path"]), columns=wanted)
    except Exception:  # noqa: BLE001 - a failed read claims nothing
        cache[key] = None
        return None
    frame.columns = [str(c).lower() for c in frame.columns]
    hh_l = hh_col.lower()
    households: list[dict[str, Any]] = []
    for _, rows in frame.groupby(hh_l, sort=True, dropna=True):
        raw_ages = pd.to_numeric(rows[age], errors="coerce")
        age_bad = bool(raw_ages.isna().any()
                       or (raw_ages < 0).any()
                       or (raw_ages >= QUASI_AGE_TOPCODE).any())
        entry: dict[str, Any] = {
            "size": int(len(rows)),
            "ages": ([] if age_bad
                     else [int(a) for a in raw_ages]),
            "age_bad": age_bad,
            "bins": {}, "blks": {},
        }
        for column in binaries:
            codes = [_quasi_code(v) for v in rows[column]]
            entry["bins"][column] = None if None in codes else codes
        for column in blocks:
            codes = {_quasi_code(v) for v in rows[column]}
            entry["blks"][column] = (sorted(codes)[0]
                                     if len(codes) == 1
                                     and None not in codes else None)
        households.append(entry)
    multi = [h for h in households if h["size"] >= 2]
    bin_var: dict[str, float] = {}
    for column in binaries:
        usable = [h for h in multi if h["bins"][column] is not None]
        varying = sum(1 for h in usable
                      if len(set(h["bins"][column])) == 2)
        bin_var[column] = varying / len(usable) if usable else 0.0
    blk_const: dict[str, float] = {}
    blk_vals: dict[str, set] = {}
    for column in blocks:
        constant = sum(1 for h in households
                       if h["blks"][column] is not None)
        blk_const[column] = constant / len(households) if households else 0.0
        blk_vals[column] = {h["blks"][column] for h in households
                            if h["blks"][column] is not None}
    prepared = {"households": households, "bin_var": bin_var,
                "blk_const": blk_const, "blk_vals": blk_vals}
    cache[key] = prepared
    return prepared


def _drift_match(younger: tuple, older: tuple) -> bool:
    """Whether every member of the younger household pairs with exactly
    one member of the older household: equal codes, age +0 or +1. The
    drift is PER MEMBER, because members age past their birthday
    independently between two waves; a global shift only fits annual
    gaps. Backtracking is exact, and households cap at
    QUASI_MAX_MEMBERS, so the search stays tiny."""
    n = len(younger)
    if n != len(older):
        return False
    if n > QUASI_MAX_MEMBERS:
        return younger == older
    used = [False] * n

    def fits(y: tuple, o: tuple) -> bool:
        return y[1:] == o[1:] and o[0] - y[0] in (0, 1)

    def solve(k: int) -> bool:
        if k == n:
            return True
        for j in range(n):
            if not used[j] and fits(younger[k], older[j]):
                used[j] = True
                if solve(k + 1):
                    return True
                used[j] = False
        return False

    return solve(0)


def quasi_match_notes(rec: dict[str, Any], other: dict[str, Any],
                      cache: dict[tuple, Any],
                      say_not_attempted: bool) -> list[str]:
    """REPORT-ONLY caveat sentences for one append edge, or [].

    A sentence comes back in three cases: the share clears the bar (the
    warning), a degenerate composition defeats the chance argument (a
    refusal), or the check cannot run at all and ``say_not_attempted``
    is set (so a missing warning is never read as evidence of different
    people). A check that ran and stayed under the bar says nothing.
    The warning states exactly what was measured: the numerator, the
    denominator (the smaller file's comparable households, the same
    min-side convention the id overlap uses), the columns, the
    grouping columns, the blocks, and which file is the older wave.
    Nothing here touches a verdict, a merge, or a supersede.
    """
    def not_attempted(reason: str) -> list[str]:
        if not say_not_attempted:
            return []
        return [f"quasi-match between {rec['name']} and {other['name']} "
                f"not attempted: {reason}. The absence of a warning here "
                "is not evidence of different people."]

    if max(rec["size"], other["size"]) > DUPLICATE_COMPARE_MAX_BYTES:
        return not_attempted("a file exceeds the value-compare byte cap")
    spec, reason = _quasi_columns(rec, other)
    if spec is None:
        return not_attempted(reason)
    prepared = {}
    for record in (rec, other):
        prepared[record["name"]] = _quasi_prepare(
            record, spec["hh"][record["name"]], spec["age"],
            spec["binaries"], spec["blocks"], cache)
        if prepared[record["name"]] is None:
            return not_attempted(f"could not re-read {record['name']}")
    kept_bins = [b for b in spec["binaries"]
                 if all(prepared[r["name"]]["bin_var"][b]
                        >= QUASI_BINARY_VARIATION for r in (rec, other))]
    kept_blocks = [
        b for b in spec["blocks"]
        if all(prepared[r["name"]]["blk_const"][b] >= QUASI_BLOCK_CONSTANT
               for r in (rec, other))
        and min(len(prepared[rec["name"]]["blk_vals"][b]),
                len(prepared[other["name"]]["blk_vals"][b])) > 0
        and (len(prepared[rec["name"]]["blk_vals"][b]
                 & prepared[other["name"]]["blk_vals"][b])
             / min(len(prepared[rec["name"]]["blk_vals"][b]),
                   len(prepared[other["name"]]["blk_vals"][b])))
        >= QUASI_BLOCK_OVERLAP]

    def clean(entry: dict[str, Any]) -> tuple | None:
        """(block key, sorted member tuples) or None when unusable."""
        if entry["age_bad"] or entry["size"] < QUASI_MIN_MEMBERS:
            return None
        codes = []
        for column in kept_bins:
            if entry["bins"][column] is None:
                return None
            codes.append(entry["bins"][column])
        block = []
        for column in kept_blocks:
            if entry["blks"][column] is None:
                return None
            block.append(entry["blks"][column])
        members = tuple(sorted(
            (entry["ages"][i], *(c[i] for c in codes))
            for i in range(entry["size"])))
        return tuple(block), members

    usable: dict[str, list[tuple]] = {}
    for record in (rec, other):
        usable[record["name"]] = [
            c for c in (clean(h)
                        for h in prepared[record["name"]]["households"])
            if c is not None]

    # The degenerate guard runs BEFORE uniqueness: a placeholder
    # composition shared by many households fails uniqueness and would
    # silently leave the denominator, which is exactly how a shared
    # placeholder convention could hide.
    from collections import Counter  # noqa: PLC0415

    for record in (rec, other):
        rows = usable[record["name"]]
        if not rows:
            continue
        top = max(Counter(rows).values())
        if top / len(rows) > QUASI_FINGERPRINT_CAP:
            return [f"quasi-match between {rec['name']} and "
                    f"{other['name']} refused: one member composition "
                    f"covers {top / len(rows):.0%} of the comparable "
                    f"households in {record['name']}. A shared "
                    "placeholder or topcoded convention would make the "
                    "matched share untrustworthy, so nothing is claimed."]

    counts = {name: Counter(rows) for name, rows in usable.items()}
    comparable = {name: [c for c in rows if counts[name][c] == 1]
                  for name, rows in usable.items()}
    smaller, larger = sorted(
        (rec, other), key=lambda r: (len(comparable[r["name"]]), r["name"]))
    denominator = comparable[smaller["name"]]
    if len(denominator) < QUASI_MIN_HOUSEHOLDS:
        return []
    candidates: dict[tuple, list[tuple]] = {}
    for block, members in usable[larger["name"]]:
        candidates.setdefault((block, len(members)), []).append(members)
    matched = {"larger_older": 0, "smaller_older": 0}
    for block, members in denominator:
        pool = candidates.get((block, len(members)), [])
        as_larger_older = sum(1 for c in pool if _drift_match(members, c))
        as_smaller_older = sum(1 for c in pool if _drift_match(c, members))
        if as_larger_older == 1:
            matched["larger_older"] += 1
        if as_smaller_older == 1:
            matched["smaller_older"] += 1
    # Nothing says which file is the earlier wave, so both directions
    # are tried and the sentence names the one that fit.
    if matched["larger_older"] >= matched["smaller_older"]:
        hits, older_file = matched["larger_older"], larger["name"]
    else:
        hits, older_file = matched["smaller_older"], smaller["name"]
    if hits / len(denominator) < QUASI_MATCH_SHARE:
        return []
    columns_used = ", ".join([spec["age"], *kept_bins])
    if kept_blocks:
        cells: dict[tuple, int] = {}
        for block, _members in denominator:
            cells[block] = cells.get(block, 0) + 1
        sizes = sorted(cells.values())
        median = sizes[len(sizes) // 2]
        block_text = (f"blocked by {', '.join(kept_blocks)} "
                      f"(median cell: {median} comparable household(s) "
                      f"in {smaller['name']})")
    else:
        block_text = ("with no shared household-constant geographic "
                      "column, so each whole file is one block")
    sentence = (
        f"{hits} of the {len(denominator)} households in "
        f"{smaller['name']} with {QUASI_MIN_MEMBERS}+ members and a "
        "member composition unique in their cell match exactly one "
        f"household in {larger['name']} on ({columns_used}), exactly or "
        f"one year older per member in {older_file}. Rows were grouped "
        f"into households by {spec['hh'][smaller['name']]} in "
        f"{smaller['name']} and {spec['hh'][larger['name']]} in "
        f"{larger['name']}, {block_text}. The files may hold the same "
        "people under new ids; appending would double them. A person "
        "decides.")
    if spec["binaries"] and not kept_bins:
        sentence += (" No shared yes-no column varies inside "
                     "households, so the match used "
                     f"{spec['age']} alone.")
    return [sentence]


def build_relationships(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Merge sets from measured id links, then append groups.

    Every link carries its measured cardinality: a household file joins
    its person file m:1, and a pair where neither side is unique enough
    is never a merge, only a note. Appends are GROUPS, not pairs: four
    quarters are one proposal with one summed row count, and a subset
    extract stays out because jaccard vetoes what containment alone
    would admit.
    """
    considered = [r for r in records if r["verdict"] == "CONSIDER"]
    twin_noted = {
        tuple(sorted((rec["name"], note["with"])))
        for rec in considered for note in rec.get("twin_notes") or []}
    links: list[dict[str, Any]] = []
    mm_notes: list[dict[str, Any]] = []
    searched_pairs: list[dict[str, Any]] = []
    for i, rec in enumerate(considered):
        for other in considered[i + 1:]:
            if tuple(sorted((rec["name"], other["name"]))) in twin_noted:
                # A twin pair the value comparison left unresolved (a
                # panel, or too large to compare) is NOT a merge: their
                # columns are the same, so a side-by-side merge would
                # collide every name. The pair reaches the person as an
                # append proposal carrying the twin caveat instead.
                continue
            link, mm_note = _pair_link(rec, other)
            if link is None:
                link, searched = _composite_link(rec, other)
                if link is None and searched:
                    # Carries the pair too, so a searched-and-empty note
                    # for two quarters that end in one append group is
                    # suppressed like any m:m note: the append IS their
                    # relationship, and the note would be noise.
                    mm_notes.append({"a": rec["name"], "b": other["name"],
                                     "text": searched["text"]})
                    searched_pairs.append({
                        "a": rec["name"], "b": other["name"],
                        "reason": "pairs_searched_empty",
                        "candidates": searched["candidates"]})
                elif link is None:
                    # The composite search never started: the pair
                    # shares no candidate name at all. The suffix scan
                    # asks whether per-file naming hides the key, and
                    # the free pass measures the candidates it finds.
                    hidden = _suffix_hidden_candidates(rec, other)
                    measured_why = None
                    if hidden:
                        link, measured_why = _suffix_stem_link(
                            rec, other, hidden)
                    if hidden and link is None:
                        shown = ", ".join(f"{p['in_a']} / {p['in_b']}"
                                          for p in hidden)
                        mm_notes.append({
                            "a": rec["name"], "b": other["name"],
                            "text": (
                                f"{rec['name']} and {other['name']}: no "
                                "shared column name links them, but "
                                "key-shaped names match once each file's "
                                f"own suffix is removed ({shown}); "
                                "per-file suffixes may hide the key. The "
                                "stems were measured and do not link: "
                                f"{measured_why}. A person decides.")})
                        searched_pairs.append({
                            "a": rec["name"], "b": other["name"],
                            "reason": "per_file_suffixes",
                            "measured": measured_why,
                            "candidates": hidden})
            if link is not None:
                links.append(link)
            elif mm_note is not None:
                mm_notes.append(mm_note)

    # connected components over the measured links
    sets: list[set[str]] = []
    for link in links:
        home = [s for s in sets if link["a"] in s or link["b"] in s]
        if not home:
            sets.append({link["a"], link["b"]})
        else:
            merged = set().union(*home, {link["a"], link["b"]})
            sets = [s for s in sets if s not in home] + [merged]
    for rec in considered:
        if not any(rec["name"] in s for s in sets):
            sets.append({rec["name"]})
    # Letters go to the sets that actually merge, in order, so the first
    # thing a person sees is SET A and not SET F. A dataset standing alone
    # keeps its own name; it does not need a letter to be talked about.
    sets.sort(key=lambda s: (len(s) < 2, sorted(s)[0]))

    named = []
    letter = ord("A")
    for group in sets:
        label = chr(letter) if len(group) > 1 else sorted(group)[0]
        if len(group) > 1:
            letter += 1
        named.append({"set": label, "members": sorted(group),
                      "links": [l for l in links
                                if l["a"] in group or l["b"] in group]})

    # append GROUPS: sets whose fullest members share the same variables
    # (both directions: containment for the near-miss quarter, jaccard
    # against the subset extract) and whose people differ, or whose twin
    # comparison already said "repeated measurement, a person decides".
    by_name = {r["name"]: r for r in considered}
    twin_pairs = {}
    for rec in considered:
        for note in rec.get("twin_notes") or []:
            twin_pairs[tuple(sorted((rec["name"], note["with"])))] = note
    edges: list[tuple[int, int, dict[str, Any]]] = []
    quasi_cache: dict[tuple, Any] = {}
    for i, one in enumerate(named):
        for j in range(i + 1, len(named)):
            two = named[j]
            big1 = max((by_name[m] for m in one["members"]),
                       key=lambda r: len(r["columns"]))
            big2 = max((by_name[m] for m in two["members"]),
                       key=lambda r: len(r["columns"]))
            contained = _containment(big1["columns"], big2["columns"])
            jaccard = _variable_overlap(big1["columns"], big2["columns"])
            if contained < TWIN_VARIABLE_OVERLAP or jaccard < APPEND_JACCARD:
                continue
            ids = _id_overlap(big1["link_vars"], big2["link_vars"])
            twin = twin_pairs.get(tuple(sorted((big1["name"], big2["name"]))))
            edge_info: dict[str, Any] = {}
            notes: list[str] = []
            if ids is None:
                notes.append(
                    "no shared id proves these hold different people; one "
                    "could contain the other. A person confirms before "
                    "appending.")
                # Nothing here proves anything, so a quasi-match that
                # cannot run must say so out loud.
                notes.extend(quasi_match_notes(big1, big2, quasi_cache,
                                               say_not_attempted=True))
            elif ids >= SAME_PEOPLE_OVERLAP:
                if twin is None:
                    continue  # the same people twice is a supersede question
                notes.append(
                    "the id overlap says the same people, and " + twin["why"]
                    + ". Appending would double them; merging would "
                    "compare waves. A person decides the shape.")
            else:
                # A shared id column whose values are disjoint: the
                # usual quarterly delivery, but also exactly what a
                # RENUMBERED panel looks like. The quasi-match runs
                # quietly and speaks only when it finds something,
                # because the disjoint shared id is already stated
                # evidence of different people.
                notes.extend(quasi_match_notes(big1, big2, quasi_cache,
                                               say_not_attempted=False))
            if notes:
                edge_info["caveats"] = notes
            edges.append((i, j, edge_info))

    parent = list(range(len(named)))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for i, j, _info in edges:
        parent[find(i)] = find(j)

    groups: dict[int, list[int]] = {}
    for index in range(len(named)):
        if any(index in (i, j) for i, j, _ in edges):
            groups.setdefault(find(index), []).append(index)

    appends: list[dict[str, Any]] = []
    for members in groups.values():
        group_sets = [named[i] for i in sorted(members)]
        parts = [max((by_name[m] for m in g["members"]),
                     key=lambda r: len(r["columns"])) for g in group_sets]
        column_sets = [{c.lower() for c in p["columns"]} for p in parts]
        common = set.intersection(*column_sets)
        union = set.union(*column_sets)
        uneven = sorted(union - common)
        # Quasi-match sentences name their two files, so one caveat per
        # firing pair survives this set even in a multi-set group.
        caveats = sorted({note for i, j, info in edges
                          if find(i) == find(sorted(members)[0])
                          for note in info.get("caveats") or []})
        entry: dict[str, Any] = {
            "sets": [g["set"] for g in group_sets],
            "rows": sum(p["rows"] for p in parts),
        }
        if uneven:
            entry["uneven_variables"] = uneven[:12]
            entry["caveats"] = caveats + [
                f"{len(uneven)} variable(s) exist in some parts and not "
                "others; Stata's append fills them with missing there: "
                + ", ".join(uneven[:8])
                + (", ..." if len(uneven) > 8 else "")]
        elif caveats:
            entry["caveats"] = caveats
        conflicts = []
        for column in sorted(common):
            kinds = set()
            for part in parts:
                dtype = part["dtypes"].get(
                    next((c for c in part["columns"]
                          if c.lower() == column), column), "")
                kinds.add("text" if dtype.startswith(("object", "str"))
                          else "numeric")
            if len(kinds) > 1:
                conflicts.append(column)
        if conflicts:
            entry["dtype_conflicts"] = conflicts
        appends.append(entry)
    appends.sort(key=lambda e: e["sets"])

    # m:m notes stay out of the issues for pairs that landed in one
    # append group: same-schema quarters share every code list by
    # construction, and the note would be noise.
    grouped_names: list[set[str]] = []
    for entry in appends:
        names: set[str] = set()
        for label in entry["sets"]:
            names |= set(next(g["members"] for g in named
                              if g["set"] == label))
        grouped_names.append(names)
    mm_kept = [note for note in mm_notes
               if not any(note["a"] in g and note["b"] in g
                          for g in grouped_names)]
    # The structured searched-candidates follow the same suppression:
    # a pair whose relationship is the append needs no key hunt.
    searched_kept = [entry for entry in searched_pairs
                     if not any(entry["a"] in g and entry["b"] in g
                                for g in grouped_names)]

    return {"merge_sets": named, "appends": appends, "links": links,
            "mm_notes": mm_kept, "searched_candidates": searched_kept}


# --- stage 3: keys and what stands in the way -----------------------------

def _link_key_names(link: dict[str, Any]) -> tuple[str, str]:
    """The key's own column name on side a and side b of a link."""
    rename = link.get("rename") or {}
    name_a = rename["from"] if rename.get("in") == link["a"] else link["on"]
    name_b = rename["from"] if rename.get("in") == link["b"] else link["on"]
    return name_a, name_b


def key_alignment(link: dict[str, Any], by_name: dict[str, dict[str, Any]]
                  ) -> dict[str, Any]:
    """How the do-file may align this link's key types, and why not.

    destring is proposed only when it provably reproduces the match the
    normalization found: never when canonical ids collide inside a
    column (padding may carry meaning), and never when the numeric side
    is a Stata float with ids beyond 2^24 (the key is rounded at source
    and no conversion can rebuild it).
    """
    name_a, name_b = _link_key_names(link)
    meta_a = by_name[link["a"]]["key_meta"].get(name_a) or {}
    meta_b = by_name[link["b"]]["key_meta"].get(name_b) or {}
    out: dict[str, Any] = {"destring": [], "blocked": ""}
    if meta_a.get("collision") or meta_b.get("collision"):
        out["blocked"] = "collision"
        return out
    for meta in (meta_a, meta_b):
        if (meta.get("float_typed")
                and (meta.get("max_int") or 0) > FLOAT_EXACT_MAX):
            out["blocked"] = "float_precision"
            return out
    text_a, text_b = meta_a.get("text"), meta_b.get("text")
    if text_a and meta_a.get("all_digits") and not text_b:
        out["destring"].append(link["a"])
    if text_b and meta_b.get("all_digits") and not text_a:
        out["destring"].append(link["b"])
    if (text_a and text_b and meta_a.get("all_digits")
            and meta_b.get("all_digits")
            and (meta_a.get("zero_padded") or meta_b.get("zero_padded"))):
        out["destring"] = [link["a"], link["b"]]
    return out


def find_issues(records: list[dict[str, Any]],
                relationships: dict[str, Any]) -> list[str]:
    """What a person or the do-file has to settle before the assembly."""
    issues: list[str] = []
    by_name = {r["name"]: r for r in records}

    # ids whose canonical forms collide INSIDE one column: padding may
    # carry meaning there, and no automatic alignment is proposed.
    for rec in records:
        for column, meta in (rec.get("key_meta") or {}).items():
            if meta.get("collision"):
                pairs = ", ".join(meta.get("colliding", [])[:5])
                issues.append(
                    f"{rec['name']}: distinct values of {column} collide "
                    f"once padding is ignored ({pairs}); the padding may "
                    "carry meaning (hierarchical ids), so no automatic "
                    "alignment is proposed. A person decides.")

    # a nearly unique id: a person key with a few doubled rows. It was
    # invisible before, because it only silently failed the "1" side of
    # every merge, and nobody was told a person sits twice in the file.
    for rec in records:
        for column, meta in (rec.get("key_meta") or {}).items():
            if meta.get("group"):
                continue
            distinct = meta.get("distinct")
            nonmissing = meta.get("nonmissing")
            if not distinct or not nonmissing:
                continue
            dups = nonmissing - distinct
            ratio = meta.get("ratio") or 0.0
            # Digit-shaped and range-dense only: a wage can be nearly
            # unique by chance and digit-shaped when its values are
            # whole numbers, but a wage scatters across a wide range
            # while an id fills its range densely. Storage type cannot
            # decide it, because Stata files come back float64.
            max_int = meta.get("max_int")
            min_int = meta.get("min_int")
            span = (max_int - min_int + 1) if (
                max_int is not None and min_int is not None) else 0
            dense = bool(span) and (distinct / span) >= ID_DENSITY_FLOOR
            if dups and ratio >= NEAR_UNIQUE_RATIO \
                    and meta.get("all_digits") and dense:
                issues.append(
                    f"{rec['name']}: {column} is nearly unique: {dups} id "
                    f"value(s) appear on more than one row ({distinct} "
                    f"distinct on {nonmissing} rows). A duplicated person, "
                    "or a correction delivered as an extra row; a person "
                    "looks before this key carries a merge.")

    # twins that held the same people but NOT the same answers: nothing
    # was superseded, and the reader deserves the reason.
    said: set[tuple[str, str]] = set()
    for rec in records:
        for note in rec.get("twin_notes") or []:
            pair = tuple(sorted((rec["name"], note["with"])))
            if pair in said:
                continue
            said.add(pair)
            issues.append(f"{pair[0]} and {pair[1]} hold the same people "
                          f"and variables, but {note['why']}. "
                          "A person decides.")

    # a shared float key rounded at source can silently fail to link.
    considered = [r for r in records if r["verdict"] == "CONSIDER"]
    linked_pairs = {tuple(sorted((l["a"], l["b"])))
                    for l in relationships["links"]}
    for i, rec in enumerate(considered):
        for other in considered[i + 1:]:
            if tuple(sorted((rec["name"], other["name"]))) in linked_pairs:
                continue
            for column in set(rec.get("key_meta") or {}) & set(
                    other.get("key_meta") or {}):
                metas = (rec["key_meta"][column], other["key_meta"][column])
                if any(m.get("float_typed")
                       and (m.get("max_int") or 0) > FLOAT_EXACT_MAX
                       for m in metas):
                    issues.append(
                        f"{rec['name']} and {other['name']} share the key "
                        f"{column}, but it is stored as a Stata float and "
                        "the ids exceed float precision (2^24): the key is "
                        "rounded at source and cannot link. Fix the type "
                        "upstream and convert again.")

    for link in relationships["links"]:
        key_shown = ("+".join(link["on"]) if isinstance(link["on"], list)
                     else link["on"])
        if link["overlap"] < 1.0:
            smaller = min(link.get("sizes") or [1]) or 1
            orphans = round((1 - link["overlap"]) * smaller)
            issues.append(
                f"{link['a']} and {link['b']} match on {key_shown} for "
                f"{link['overlap']:.1%} of ids; about {orphans} id(s) on the "
                "smaller side match nothing. Merge and list the orphans.")
        if isinstance(link["on"], list):
            if link.get("destring"):
                parts = "; ".join(
                    f"{member} destrings {', '.join(sorted(cols))}"
                    for member, cols in sorted(link["destring"].items()))
                width = ("two-column" if len(link["on"]) == 2
                         else f"{len(link['on'])}-column")
                issues.append(
                    f"the {width} key {key_shown} joins {link['a']} and "
                    f"{link['b']}, with text components aligned first: "
                    f"{parts}.")
            continue
        a, b = by_name[link["a"]], by_name[link["b"]]
        name_a, name_b = _link_key_names(link)
        ta = a["dtypes"].get(name_a, "")
        tb = b["dtypes"].get(name_b, "")
        text_a, text_b = ta.startswith(("object", "str")), tb.startswith(("object", "str"))
        alignment = key_alignment(link, by_name)
        if text_a != text_b:
            if alignment["destring"]:
                issues.append(
                    f"{link['on']} is text in one of {link['a']} / "
                    f"{link['b']} and numeric in the other; the ids match "
                    "once aligned, and the proposed do-file destrings the "
                    "text side before the merge.")
            else:
                issues.append(
                    f"{link['on']} is text in one of {link['a']} / {link['b']} and "
                    "numeric in the other. Convert before merging; text is the "
                    "safe direction (leading zeros survive).")
        elif len(alignment["destring"]) == 2:
            issues.append(
                f"{link['on']} carries different zero-padding in "
                f"{link['a']} and {link['b']}; the ids match once aligned, "
                "and the proposed do-file destrings both sides before the "
                "merge.")
        if alignment["blocked"] == "float_precision":
            issues.append(
                f"{link['on']} in {link['a']} / {link['b']} is stored as a "
                "Stata float and the ids exceed float precision (2^24): "
                "the values match only because both sides are rounded the "
                "same way. The key is damaged at source; fix the type "
                "upstream. No conversion line is proposed.")

    # pairs that connect only through repeated keys, or where even the
    # composite search came up empty: no merge, said why.
    for note in relationships.get("mm_notes") or []:
        if "text" in note:
            issues.append(note["text"])
            continue
        issues.append(
            f"{note['a']} and {note['b']} share {note['column']} with "
            f"{note['overlap']:.0%} of values in common, but neither side "
            "is unique on it (an m:m shape): no merge is proposed. A "
            "person decides what the pair means.")

    # missing keys break the merge quietly: Stata counts missing as a
    # value, so those rows match each other and nothing else.
    for link in relationships["links"]:
        missing = link.get("missing_keys") or [0, 0]
        key_shown = ("+".join(link["on"]) if isinstance(link["on"], list)
                     else link["on"])
        for count, side in zip(missing, (link["a"], link["b"])):
            if count:
                issues.append(
                    f"{side}: {count} row(s) carry a missing {key_shown}; "
                    "they can never merge and Stata will refuse a 1:1 on "
                    "them. Settle those rows first.")

    # two parts of one append that define the same value-label name with
    # different meanings: Stata keeps the master's labels and the other
    # part's codes land under the wrong words, silently.
    label_sets = {g["set"]: g["members"]
                  for g in relationships["merge_sets"]}
    for append in relationships.get("appends") or []:
        names = [m for label in append["sets"]
                 for m in label_sets.get(label, [])]
        seen: dict[str, tuple[str, dict]] = {}
        for member in names:
            for label, mapping in (by_name.get(member, {})
                                   .get("value_labels") or {}).items():
                if label in seen and seen[label][1] != mapping:
                    issues.append(
                        f"{member} and {seen[label][0]} both define the "
                        f"value-label set {label} with different meanings; "
                        "Stata's append keeps the first file's labels and "
                        "the other's codes land under the wrong words. "
                        "Reconcile the labels before appending.")
                else:
                    seen.setdefault(label, (member, mapping))

    # a key spelled differently in one file, proven by the values
    for link in relationships["links"]:
        rename = link.get("rename")
        if rename:
            issues.append(
                f"{rename['in']} names its id {rename['from']} where "
                f"{link['a'] if rename['in'] != link['a'] else link['b']} "
                f"says {rename['to']}, and {link['overlap']:.0%} of the "
                f"values match. Rename {rename['from']} to {rename['to']} "
                "before the merge.")
        for member, pairs in sorted((link.get("renames") or {}).items()):
            shown = ", ".join(f"{p['from']} to {p['to']}" for p in pairs)
            other_side = link["a"] if member != link["a"] else link["b"]
            issues.append(
                f"{member} names the key parts differently from "
                f"{other_side}, and {link['overlap']:.0%} of the values "
                f"match once aligned. Rename {shown} before the merge; "
                "the proposed do-file does this in a tempfile copy.")

    # The hypothesis measurement queues sentences here: a contested
    # pair, a replaced edge, a refused running-id key, and a removed
    # append entry. The board reads the issues, so each sentence turns
    # the board row to review.
    issues.extend(relationships.get("hypothesis_issues") or [])
    return issues


# --- hypotheses from the interpretation step ------------------------------

def _hyp_source(hyp: dict[str, Any]) -> str:
    """The provenance an edge carries: "interpretation" or "agent".

    The two words are the whole vocabulary. An unknown source falls
    back to "interpretation", the historical default, so an old
    hypotheses file keeps its meaning.
    """
    source = hyp.get("source")
    return source if source in ("interpretation", "agent") \
        else "interpretation"


def _hyp_who(hyp: dict[str, Any]) -> str:
    """Who proposed the hypothesis, for the report sentences."""
    return ("the agent" if _hyp_source(hyp) == "agent"
            else "the interpretation")


def _hyp_words(hyp: dict[str, Any]) -> str:
    """The stable opening words for every report line on one hypothesis."""
    left_key = "+".join(hyp.get("left_key") or []) or "?"
    right_key = "+".join(hyp.get("right_key") or []) or "?"
    return (f"{_hyp_who(hyp)} proposed {hyp.get('kind', '?')} of "
            f"{hyp.get('left', '?')} and {hyp.get('right', '?')} on "
            f"{left_key} / {right_key}")


def _key_shown(on: Any) -> str:
    """One key, printable: the components joined with + for a composite."""
    return "+".join(on) if isinstance(on, list) else str(on)


def _link_side_names(link: dict[str, Any]) -> dict[str, tuple[str, ...]]:
    """Each member's own key column names on one link, lowercased."""
    if isinstance(link["on"], list):
        names = {link["a"]: list(link["on"]), link["b"]: list(link["on"])}
        for member, pairs in (link.get("renames") or {}).items():
            back = {p["to"].lower(): p["from"] for p in pairs}
            names[member] = [back.get(n.lower(), n) for n in names[member]]
        return {m: tuple(n.lower() for n in v) for m, v in names.items()}
    name_a, name_b = _link_key_names(link)
    return {link["a"]: (name_a.lower(),), link["b"]: (name_b.lower(),)}


def _hyp_claim(hyp: dict[str, Any]) -> tuple:
    """The identity of one hypothesis, for the duplicate rule."""
    if hyp.get("kind") == "append":
        return ("append", tuple(sorted((hyp["left"], hyp["right"]))))
    sides = ((hyp["left"], tuple(c.lower() for c in hyp["left_key"])),
             (hyp["right"], tuple(c.lower() for c in hyp["right_key"])))
    return ("merge", tuple(sorted(sides)))


def _hyp_membership_problem(hyp: dict[str, Any],
                            by_name: dict[str, dict[str, Any]],
                            seen: set,
                            links: list[dict[str, Any]]) -> str | None:
    """Amendment 4: the first membership violation, or None.

    Every check here runs BEFORE any read. The caller drops a violating
    hypothesis with one honest line that carries the returned reason.
    """
    if not isinstance(hyp, dict):
        return "the hypothesis is not an object"
    if hyp.get("kind") not in ("merge", "append"):
        return "the kind is not merge or append"
    for side in ("left", "right"):
        name = hyp.get(side)
        if not isinstance(name, str) or name not in by_name:
            return f"{name!r} is not a dataset of this survey"
        verdict = by_name[name]["verdict"]
        if verdict != "CONSIDER":
            return f"{name} is not CONSIDER (it is {verdict})"
    if hyp["left"] == hyp["right"]:
        return "the left and right files are the same"
    if hyp["kind"] == "merge":
        left_key, right_key = hyp.get("left_key"), hyp.get("right_key")
        for key in (left_key, right_key):
            if (not isinstance(key, list) or not key
                    or not all(isinstance(c, str) for c in key)):
                return "the key lists must hold column names"
        if len(left_key) != len(right_key):
            return "left_key and right_key have different lengths"
        if not 1 <= len(left_key) <= 5:
            return (f"the key has {len(left_key)} column(s); the allowed "
                    "arity is 1 to 5")
        for name, key in ((hyp["left"], left_key),
                          (hyp["right"], right_key)):
            for column in key:
                if column not in by_name[name]["columns"]:
                    return f"{column} is not a column of {name}"
        claim_sides = {hyp["left"]: tuple(c.lower() for c in left_key),
                       hyp["right"]: tuple(c.lower() for c in right_key)}
        for link in links:
            if {link["a"], link["b"]} != {hyp["left"], hyp["right"]}:
                continue
            if _link_side_names(link) == {
                    link["a"]: claim_sides[link["a"]],
                    link["b"]: claim_sides[link["b"]]}:
                return "it duplicates an edge the shape search already found"
    if _hyp_claim(hyp) in seen:
        return "it duplicates an earlier hypothesis"
    return None


def _grouped_append_names(relationships: dict[str, Any]) -> list[set[str]]:
    """The member names of each proposed append group."""
    label_sets = {g["set"]: set(g["members"])
                  for g in relationships["merge_sets"]}
    return [set().union(*(label_sets.get(label, set())
                          for label in entry["sets"]))
            for entry in relationships.get("appends") or []]


def _join_hypothesis_edge(relationships: dict[str, Any],
                          link: dict[str, Any]) -> list[str]:
    """Join one confirmed hypothesis edge into the merge sets.

    Two singleton sets merge under the next free letter. A lettered set
    absorbs a singleton and keeps its letter. Two lettered sets keep
    the alphabetically first letter. Append entries follow a relabeled
    set; an entry left with one member set is removed, and the returned
    lines say so.
    """
    lines: list[str] = []
    sets = relationships["merge_sets"]
    relationships["links"].append(link)
    pair = {link["a"], link["b"]}
    relationships["mm_notes"] = [
        n for n in relationships["mm_notes"] if {n["a"], n["b"]} != pair]
    relationships["searched_candidates"] = [
        e for e in relationships["searched_candidates"]
        if {e["a"], e["b"]} != pair]
    home_a = next(s for s in sets if link["a"] in s["members"])
    home_b = next(s for s in sets if link["b"] in s["members"])
    if home_a is home_b:
        home_a["links"].append(link)
        return lines
    lettered = [s["set"] for s in sets if len(s["members"]) > 1]
    multi_a = len(home_a["members"]) > 1
    multi_b = len(home_b["members"]) > 1
    if multi_a and multi_b:
        keep, drop = sorted((home_a, home_b), key=lambda s: s["set"])
    elif multi_b:
        keep, drop = home_b, home_a
    else:
        keep, drop = home_a, home_b
    relabels = {drop["set"]: keep["set"]}
    if not multi_a and not multi_b:
        new_label = chr(ord("A") + len(lettered))
        relabels[keep["set"]] = new_label
        relabels[drop["set"]] = new_label
        keep["set"] = new_label
    keep["members"] = sorted(set(keep["members"]) | set(drop["members"]))
    keep["links"] = keep["links"] + drop["links"] + [link]
    sets.remove(drop)
    sets.sort(key=lambda s: (len(s["members"]) < 2,
                             sorted(s["members"])[0]))
    kept_appends = []
    for entry in relationships["appends"]:
        labels: list[str] = []
        for label in entry["sets"]:
            new = relabels.get(label, label)
            if new not in labels:
                labels.append(new)
        if len(labels) >= 2:
            entry["sets"] = labels
            kept_appends.append(entry)
        else:
            # The removal is never silent: the sentence goes into the
            # hypothesis lines AND into the issues, so the board row
            # turns to review and a person sees the removal.
            sentence = (
                "the confirmed key merges the parts of one append "
                "proposal, so that append entry is removed: "
                + " + ".join(entry["sets"])
                + "; a person reviews the removal.")
            lines.append(sentence)
            relationships.setdefault("hypothesis_issues",
                                     []).append(sentence)
    relationships["appends"] = kept_appends
    return lines


def _running_id_tripwire(rec: dict[str, Any], other: dict[str, Any],
                         col_a: str, col_b: str) -> bool:
    """Whether a single-column key on an append-twin pair looks like a
    running row number: all digits and exactly unique on both sides.

    Such a key clears every native bar and still proves nothing: a row
    counter overlaps across ANY two files of similar size. A judge
    probe showed this exact shape delete a correct append. The caller
    refuses the hypothesis and routes the pair to a person. The reads
    fetch only the named key columns; a failed read decides nothing,
    and the ordinary measurement reports it honestly.
    """
    try:
        frame_a = read_frame(Path(rec["path"]), columns=[col_a])
        frame_b = read_frame(Path(other["path"]), columns=[col_b])
    except Exception:  # noqa: BLE001 - a failed read decides nothing here
        return False
    for frame, column in ((frame_a, col_a), (frame_b, col_b)):
        profile = _key_profile(frame[column])
        if not (profile["all_digits"] and profile["exact_unique"]):
            return False
    return True


def _measure_hypotheses(records: list[dict[str, Any]],
                        relationships: dict[str, Any],
                        hypotheses: list[dict[str, Any]],
                        set_aside: dict[str, str] | None = None
                        ) -> dict[str, Any]:
    """Amendments 4, 5 and 6: measure every membership-valid hypothesis.

    ``set_aside`` maps a set-aside dataset name to its reason. A
    hypothesis that names one is refused before any read, with the
    refusal reason "set_aside", and is never measured.

    Validation runs before any read; a violation drops that hypothesis
    with one honest line. Measurement reads only the named key columns
    and applies every native bar. The measured cardinality always wins
    over the expected word. Certainty never gates. Hypotheses never
    touch the verdicts. The contested-pair rule decides a pair that
    already carries an edge: a different key with HIGHER measured
    overlap replaces the edge, and a lower or equal key is recorded in
    the "contested" list with result "confirmed_superseded". A
    measured-qualifying key is never counted rejected, so it can never
    be filed as a dead end. The "review" flag turns on whenever a
    replacement, a contested key, a tripwire refusal, or an append
    removal needs a person.
    """
    by_name = {r["name"]: r for r in records}
    block: dict[str, Any] = {"proposed": len(hypotheses), "measured": 0,
                             "confirmed": 0, "rejected": 0,
                             "contested": [], "replaced": [],
                             "refused": [], "review": False,
                             "lines": []}
    seen: set = set()
    for hyp in hypotheses:
        words = _hyp_words(hyp) if isinstance(hyp, dict) else \
            "the interpretation proposed something that is not an object"
        if isinstance(hyp, dict) and set_aside:
            aside = [name for name in (hyp.get("left"), hyp.get("right"))
                     if isinstance(name, str) and name in set_aside]
            if aside:
                block["refused"].append({
                    "left": hyp.get("left"), "right": hyp.get("right"),
                    "source": _hyp_source(hyp), "result": "refused",
                    "reason": "set_aside"})
                said = "; ".join(
                    f"the agent set {name} aside: {set_aside[name]}"
                    for name in aside)
                block["lines"].append(
                    f"{words}; refused before any read: {said}; "
                    "not measured.")
                continue
        problem = _hyp_membership_problem(hyp, by_name, seen,
                                          relationships["links"])
        if problem:
            block["lines"].append(
                f"{words}; dropped before any read: {problem}.")
            continue
        seen.add(_hyp_claim(hyp))
        left, right = by_name[hyp["left"]], by_name[hyp["right"]]
        if hyp["kind"] == "append":
            block["measured"] += 1
            contained = _containment(left["columns"], right["columns"])
            jaccard = _variable_overlap(left["columns"], right["columns"])
            measured = (f"measured containment {contained:.2f} and "
                        f"jaccard {jaccard:.2f}")
            if (contained >= TWIN_VARIABLE_OVERLAP
                    and jaccard >= APPEND_JACCARD):
                block["confirmed"] += 1
                already = any(
                    hyp["left"] in group and hyp["right"] in group
                    for group in _grouped_append_names(relationships))
                tail = ("; the append is already proposed" if already
                        else "; a person decides whether to append")
                block["lines"].append(
                    f"{words}; {measured}; the append gate passes"
                    + tail + ".")
            else:
                block["rejected"] += 1
                block["lines"].append(
                    f"{words}; {measured}; the append gate refuses it; "
                    "not used.")
            continue
        oversized = next(
            (r for r in (left, right)
             if r["size"] > HYPOTHESIS_READ_MAX_BYTES), None)
        if oversized is not None:
            block["lines"].append(
                f"{words}; skipped before the read: {oversized['name']} "
                "is larger than the hypothesis read cap; not measured.")
            continue
        source = _hyp_source(hyp)
        twin_gate = (
            _containment(left["columns"], right["columns"])
            >= TWIN_VARIABLE_OVERLAP
            and _variable_overlap(left["columns"], right["columns"])
            >= APPEND_JACCARD)
        if (twin_gate and len(hyp["left_key"]) == 1
                and _running_id_tripwire(left, right, hyp["left_key"][0],
                                         hyp["right_key"][0])):
            block["measured"] += 1
            block["refused"].append({
                "left": hyp["left"], "right": hyp["right"],
                "left_key": list(hyp["left_key"]),
                "right_key": list(hyp["right_key"]),
                "source": source, "result": "refused",
                "reason": "running_id_tripwire"})
            block["review"] = True
            block["lines"].append(
                f"{words}; refused: the files look like append twins "
                "and the key looks like a running row number; a person "
                "must decide.")
            relationships.setdefault("hypothesis_issues", []).append(
                f"{hyp['left']} and {hyp['right']}: the files look "
                f"like append twins and the key {hyp['left_key'][0]} "
                "looks like a running row number; no merge is proposed "
                "and the append proposal stands; a person must decide.")
            continue
        link, why = _measured_tuple_link(left, right, hyp["left_key"],
                                         hyp["right_key"], source)
        if link is None and why.startswith("could not read"):
            block["lines"].append(f"{words}; {why}; not measured.")
            continue
        block["measured"] += 1
        if link is None:
            block["rejected"] += 1
            block["lines"].append(f"{words}; {why}; not used.")
            continue
        block["confirmed"] += 1
        expected = hyp.get("expected")
        if expected and expected != link["cardinality"]:
            block["lines"].append(
                f"{words}; {_hyp_who(hyp)} expected {expected}; the "
                f"measured cardinality is {link['cardinality']}; the "
                "measured word stands.")
        existing = next(
            (l for l in relationships["links"]
             if {l["a"], l["b"]} == {hyp["left"], hyp["right"]}), None)
        if existing is not None:
            existing_key = _key_shown(existing["on"])
            new_key = _key_shown(link["on"])
            if link["overlap"] > existing["overlap"]:
                # The winning half of the contested-pair rule: the
                # higher measured overlap replaces the standing edge,
                # and the loser is named out loud.
                relationships["links"] = [
                    l for l in relationships["links"] if l is not existing]
                for group in relationships["merge_sets"]:
                    if existing in group["links"]:
                        group["links"] = [
                            l for l in group["links"] if l is not existing]
                block["replaced"].append({
                    "left": hyp["left"], "right": hyp["right"],
                    "on": link["on"], "overlap": link["overlap"],
                    "source": source,
                    "replaced_on": existing["on"],
                    "replaced_overlap": existing["overlap"],
                    "replaced_found_by": existing.get("found_by",
                                                      "shapes")})
                block["review"] = True
                block["lines"].append(
                    f"{words}; measured overlap {link['overlap']:.2f} "
                    "is higher than the standing edge's "
                    f"{existing['overlap']:.2f}, so the new key "
                    "replaces that edge; the losing key is "
                    f"{existing_key}; a person reviews the change.")
                relationships.setdefault("hypothesis_issues", []).append(
                    f"{hyp['left']} and {hyp['right']}: a measured "
                    f"{source} key ({new_key}) replaced the standing "
                    f"edge on {existing_key}; review the change before "
                    "the assembly runs.")
                join_lines = _join_hypothesis_edge(relationships, link)
                block["lines"].extend(join_lines)
                continue
            # The losing half: the standing edge stays, and the
            # qualifying key is recorded contested, never rejected,
            # so it can never be filed as a dead end.
            block["contested"].append({
                "left": hyp["left"], "right": hyp["right"],
                "left_key": list(hyp["left_key"]),
                "right_key": list(hyp["right_key"]),
                "on": link["on"], "overlap": link["overlap"],
                "cardinality": link["cardinality"],
                "source": source,
                "existing_on": existing["on"],
                "existing_overlap": existing["overlap"],
                "existing_found_by": existing.get("found_by", "shapes"),
                "result": "confirmed_superseded"})
            block["review"] = True
            block["lines"].append(
                f"{words}; confirmed by measurement (overlap "
                f"{link['overlap']:.2f}); an edge on another key "
                f"({existing_key}, overlap {existing['overlap']:.2f}) "
                "stands; a person must choose; recorded as contested.")
            relationships.setdefault("hypothesis_issues", []).append(
                f"{hyp['left']} and {hyp['right']}: a measured {source} "
                f"key ({new_key}) qualifies, but the edge on "
                f"{existing_key} stands; a person chooses the key.")
            continue
        block["lines"].append(
            f"{words}; measured overlap {link['overlap']:.2f}, "
            f"cardinality {link['cardinality']}; confirmed.")
        join_lines = _join_hypothesis_edge(relationships, link)
        block["lines"].extend(join_lines)
        if join_lines:
            block["review"] = True
    return block


# --- the whole analysis ---------------------------------------------------

def analyze(stata_dir: Path,
            hypotheses: list[dict[str, Any]] | None = None,
            excluded: dict[str, str] | None = None
            ) -> dict[str, Any]:
    """The whole analysis for one survey folder.

    ``excluded`` maps a dataset file name to the reason the agent set
    it aside. A set-aside dataset is still profiled and appears in the
    datasets list, but its verdict is "set_aside" and it joins no pair
    test, no merge set and no append group. The do-files never name
    it. A hypothesis that names it is refused, never measured. The
    report carries the files and reasons in a top-level "set_aside"
    list. An absent or empty ``excluded`` changes nothing.
    """
    excluded = dict(excluded or {})
    records = profile_datasets(Path(stata_dir))
    set_aside: list[dict[str, str]] = []
    for rec in records:
        reason = excluded.get(rec["name"])
        if reason is None:
            continue
        rec["verdict"] = "set_aside"
        rec["why"] = f"the agent set it aside: {reason}"
        set_aside.append({"name": rec["name"], "reason": reason})
    decide_verdicts(records)
    relationships = build_relationships(records)
    hyp_block: dict[str, Any] = {"proposed": 0, "measured": 0,
                                 "confirmed": 0, "rejected": 0,
                                 "contested": [], "replaced": [],
                                 "refused": [], "review": False,
                                 "lines": []}
    if hypotheses:
        hyp_block = _measure_hypotheses(records, relationships, hypotheses,
                                        set_aside=excluded)
    issues = find_issues(records, relationships)
    matched = {entry["name"] for entry in set_aside}
    for name in sorted(set(excluded) - matched):
        issues.append(
            f"the agent set aside {name}, but no dataset of that name "
            "exists in the survey; the exclusion did nothing. Check "
            "the name.")
    result: dict[str, Any] = {
        "datasets": [{
            "name": r["name"], "rows": r["rows"],
            "variables": len(r["columns"]),
            "gld_shaped": len(r["substantive"]),
            "signals": [{"variable": s.variable, "gld_target": s.gld_target,
                         "why": s.why} for s in r["substantive"]],
            "verdict": r["verdict"],
            "why": r["why"],
            **({"twin_notes": r["twin_notes"]}
               if r.get("twin_notes") else {}),
            **({"superseded_by": r["superseded_by"]}
               if r.get("superseded_by") else {}),
            **({"linked": True} if r.get("linked") else {}),
        } for r in records],
        "merge_sets": relationships["merge_sets"],
        "appends": relationships["appends"],
        "links": relationships["links"],
        "searched_candidates": relationships["searched_candidates"],
        "hypotheses": hyp_block,
        "issues": issues,
        "_records": records,
    }
    if set_aside:
        result["set_aside"] = set_aside
    return result


# --- the do-file proposal -------------------------------------------------

def _verify_sentinel(label: str, step: int) -> str:
    """The sentinel line the verification pass parses exactly. The
    three counts come from local macros the emitted block fills."""
    return (f'display "VERIFY set={label} step={step} '
            "matched=`vrfy_matched' master=`vrfy_master' "
            'using=`vrfy_using\'"')


def _verify_merge_block(label: str, step: int) -> list[str]:
    """The measurement after one merge in the verify twin. _merge
    codes: 1 is master only, 2 is using only, 3 is matched. The counts
    are measured, never asserted."""
    return [
        f"quietly count if _vrfy{step} == 3",
        "local vrfy_matched = r(N)",
        f"quietly count if _vrfy{step} == 1",
        "local vrfy_master = r(N)",
        f"quietly count if _vrfy{step} == 2",
        "local vrfy_using = r(N)",
        _verify_sentinel(label, step),
    ]


def _assembly_key_plan(group: dict, records: dict[str, dict]) -> dict:
    """Resolve edge-local key aliases once for the entire merge component.

    A file may participate in several differently named links. Applying each
    edge's rename independently destroys names another edge still needs. Nodes
    here are observed (file, column) identities, never case-folded identities.
    """
    parents: dict[tuple[str, str], tuple[str, str]] = {}
    edges, notes, numeric = [], [], set()

    def root(node):
        parents.setdefault(node, node)
        if parents[node] != node:
            parents[node] = root(parents[node])
        return parents[node]

    def actual(member, requested):
        columns = records.get(member, {}).get("columns", [])
        if requested in columns:
            return requested
        matches = [c for c in columns if c.lower() == requested.lower()]
        if len(matches) == 1:
            return matches[0]
        raise ValueError(f"{member}: key {requested} is missing or ambiguous")

    for link in group["links"]:
        try:
            keys = link["on"] if isinstance(link["on"], list) else [link["on"]]
            own = {}
            for member in (link["a"], link["b"]):
                pairs = list((link.get("renames") or {}).get(member, []))
                rename = link.get("rename") or {}
                if rename.get("in") == member:
                    pairs.append(rename)
                back = {p["to"]: p["from"] for p in pairs}
                own[member] = [actual(member, back.get(k, k)) for k in keys]
            requested_numeric = set()
            if isinstance(link.get("destring"), dict):
                for member, columns in link["destring"].items():
                    for col in columns:
                        index = keys.index(col) if col in keys else own[member].index(col)
                        requested_numeric.add((member, own[member][index]))
            elif not isinstance(link["on"], list):
                alignment = key_alignment(link, records)
                if alignment["blocked"]:
                    raise ValueError(f"key normalization is unsafe ({alignment['blocked']})")
                requested_numeric.update((member, own[member][0]) for member in alignment["destring"])
            for a, b in zip(own[link["a"]], own[link["b"]]):
                parents[root((link["a"], a))] = root((link["b"], b))
            numeric.update(requested_numeric)
            edges.append((link, own))
        except (KeyError, ValueError) as exc:
            notes.append(f"{link['a']} + {link['b']}: assembly link omitted: {exc}.")

    components: dict[tuple, list[tuple]] = {}
    for node in list(parents):
        components.setdefault(root(node), []).append(node)
    numeric_roots = {root(n) for n in numeric}
    mapping, blocked, canonical_owners = {}, set(), {}
    for identity, nodes in components.items():
        if identity in numeric_roots:
            for member, column in nodes:
                meta = (records[member].get("key_meta") or {}).get(column, {})
                if meta.get("collision") or (meta.get("float_typed") and (meta.get("max_int") or 0) > FLOAT_EXACT_MAX):
                    blocked.add(identity)
                    notes.append(f"Assembly key normalization is unsafe for {member}:{column}; "
                                 "a collision or precision loss prevents applying another edge's numeric alignment.")
        members = [member for member, _ in nodes]
        if len(set(members)) != len(members):
            blocked.add(identity)
            notes.append("Assembly key collision: measured links identify different columns "
                         "in the same file as one key; those links are omitted: "
                         + ", ".join(f"{m}:{c}" for m, c in sorted(nodes)) + ".")
            continue
        keeper = min(nodes, key=lambda n: (_emit_order(records[n[0]]), n[1]))
        canonical = keeper[1]
        if canonical in canonical_owners and canonical_owners[canonical] != identity:
            blocked.update((identity, canonical_owners[canonical]))
            notes.append(f"Assembly key collision: different measured key identities would share {canonical} "
                         "in the assembled frame; those links are omitted.")
        canonical_owners[canonical] = identity
        for member, column in nodes:
            if canonical != column and canonical in records[member]["columns"]:
                blocked.add(identity)
                notes.append(f"Assembly key collision: {member} already holds {canonical}; "
                             f"renaming {column} would overwrite it, so those links are omitted.")
            mapping[(member, column)] = canonical
    destinations = {}
    for node, name in mapping.items():
        destination = (node[0], name)
        if destination in destinations and destinations[destination] != root(node):
            blocked.update((destinations[destination], root(node)))
            notes.append(f"Assembly key collision: two different keys would become {node[0]}:{name}; those links are omitted.")
        destinations[destination] = root(node)

    normalized, used = [], set()
    for link, own in edges:
        nodes = [(m, c) for m, cols in own.items() for c in cols]
        if any(root(node) in blocked for node in nodes):
            continue
        used.update(nodes)
        keys = [mapping[(link["a"], col)] for col in own[link["a"]]]
        normalized.append({**link, "on": keys, "_own": own})
    ops = {m: {"rename": [], "destring": set()} for m in group["members"]}
    unique = {m: set() for m in group["members"]}
    for member, col in sorted(used):
        final = mapping[(member, col)]
        if col != final:
            ops[member]["rename"].append({"from": col, "to": final})
        meta = (records[member].get("key_meta") or {}).get(col, {})
        text = meta.get("text", str(records[member].get("dtypes", {}).get(col, "")).startswith(("object", "str")))
        if root((member, col)) in numeric_roots and text:
            ops[member]["destring"].add(final)
        if meta.get("exact_unique"):
            unique[member].add(frozenset([final]))
    for link in normalized:
        for side in ("a", "b"):
            if link.get("one_side") in ("both", side):
                unique[link[side]].add(frozenset(link["on"]))
    return {"links": normalized, "ops": ops, "unique": unique, "notes": notes}


def write_assembly_do(result: dict[str, Any], out_dir: Path,
                      stata_dir: Path,
                      profile: str = "proposed") -> Path | None:
    """DatasetAssembly_PROPOSED.do: the merges and appends, as Stata code.

    A PROPOSAL, like the label do-files: the save at the end is commented
    out, nothing runs it, and every decision above it is stated as a
    comment a person can disagree with. Written only when there is an
    assembly to propose, because an empty proposal is noise with a
    filename.

    profile="verify" emits DatasetAssembly_VERIFY.do from the same code
    path: the same merges and appends, with three constraints. Every
    merge keeps its result in a generate(_vrfyN) variable and never
    asserts, because the twin measures instead of trusting. The twin
    never changes directory into the data; every raw dataset is used by
    its absolute path. After every merge and append a sentinel line
    reports the counts for the verification pass to parse. The save
    rule is the same in both profiles: an uncommented save may target
    only a tempfile macro, and the final real save stays a comment.
    """
    verify = profile == "verify"
    sets = [g for g in result["merge_sets"] if len(g["members"]) > 1]
    if not sets and not result["appends"]:
        for name in (DO_NAME, VERIFY_DO_NAME,
                     "assembly_verification.json", "assembly_verification.md"):
            (Path(out_dir) / name).unlink(missing_ok=True)
        return None
    data_dir = Path(stata_dir).resolve()

    def raw(name: str) -> str:
        # The verify twin uses absolute paths because it has no cd.
        return f'"{data_dir / name}"' if verify else f'"{name}"'

    considered = {d["name"] for d in result["datasets"]
                  if d["verdict"] == "CONSIDER"}
    if verify:
        lines = [
            f"* {VERIFY_DO_NAME}",
            "* The verification twin of DatasetAssembly_PROPOSED.do,",
            "* emitted from the same analysis. It measures instead of",
            "* trusting: every merge keeps its result in a _vrfyN",
            "* variable and never asserts, and a sentinel line after",
            "* every merge and append reports the counts for the",
            "* verification pass to parse. The save at the end is",
            "* commented out on purpose. Nothing is written into the",
            "* survey.",
            "*",
            "* Verdicts this assembly rests on:",
        ]
    else:
        lines = [
            "* DatasetAssembly_PROPOSED.do",
            "* Written by the dataset-relationships check. A PROPOSAL: read it,",
            "* disagree with it, run it only when you agree. The save at the end",
            "* is commented out on purpose. Nothing has been written anywhere.",
            "*",
            "* Verdicts this assembly rests on:",
        ]
    for d in result["datasets"]:
        if d["verdict"] == "CONSIDER":
            continue
        if d["verdict"] == "set_aside":
            # The do-file never names a set-aside dataset. The report
            # carries the file and the reason.
            continue
        lines.append(f"*   {d['name']}: {d['verdict']}. {d['why']}")
    lines += ["", "version 16.0", "clear all"]
    if not verify:
        lines.append(f'cd "{data_dir}"')
    lines.append("")

    produced: dict[str, str] = {}
    for group in sets:
        members = list(group["members"])
        lines.append(f"* ---- merge set {group['set']} "
                     f"({len(members)} datasets) ----")
        by_rec = {r["name"]: r for r in result.get("_records") or []}
        plan = _assembly_key_plan(group, by_rec)
        ops = plan["ops"]

        def skipped(reason: str, member: str | None = None, kind: str = "dataset") -> None:
            entry = {"set": group["set"], "kind": kind, "reason": reason}
            if member is not None:
                entry["dataset"] = member
            if entry not in result.setdefault("assembly_skipped", []):
                result["assembly_skipped"].append(entry)
            finding = f"Assembly set {group['set']}: {reason}"
            if finding not in result["issues"]:
                result["issues"].append(finding)
            lines.append(f"* {finding}")

        for reason in plan["notes"]:
            skipped(reason, kind="key_alignment")
        source: dict[str, str] = {m: raw(m) for m in members}
        fixed = 0
        for member in members:
            todo = ops[member]
            if not todo["rename"] and not todo["destring"]:
                continue
            fixed += 1
            handle = f"fixed_{group['set']}_{fixed}"
            lines.append(f"* {member} needs its key aligned first:")
            lines.append(f"use {raw(member)}, clear")
            for pair in todo["rename"]:
                lines.append(f"rename {pair['from']} {pair['to']}")
            for key in sorted(todo["destring"]):
                lines.append(f"destring {key}, replace")
            lines += [f"tempfile {handle}", 'save "`' + handle + "'\""]
            source[member] = '"`' + handle + "'\""
        # Start at the finest observed grain. A key's uniqueness belongs
        # to the assembled frame, not to an original pair elsewhere in it.
        base = sorted(members, key=lambda m: _emit_order(by_rec.get(m, {"name": m})))[0]
        lines.append(f"use {source[base]}, clear")
        in_memory = {base}
        unique_in_memory = set(plan["unique"][base])
        remaining = [m for m in members if m != base]
        step = 0
        while remaining:
            def rank(link: dict[str, Any]) -> tuple:
                order = {"m:1": 0, "1:1": 0, "1:m": 1}.get(
                    link.get("cardinality", ""), 2)
                return (order, -link.get("overlap", 0.0), link["a"],
                        link["b"])

            candidates = sorted(
                (l for l in plan["links"]
                 if (l["a"] in in_memory) != (l["b"] in in_memory)
                 and (l["a"] in remaining or l["b"] in remaining)), key=rank)
            selected = None
            for candidate in candidates:
                member = candidate["b"] if candidate["a"] in in_memory else candidate["a"]
                key_set = frozenset(candidate["on"])
                member_exact = any(k <= key_set for k in plan["unique"][member])
                memory_unique = any(k <= key_set for k in unique_in_memory)
                if member_exact or memory_unique:
                    selected = candidate, member, key_set, member_exact, memory_unique
                    break
            if selected is None:
                for member in remaining:
                    has_edge = any(member in (l["a"], l["b"]) for l in candidates)
                    reason = (f"{member}: current-frame uniqueness is not established "
                              "on a measured joining key (m:m or lost after an outer merge); "
                              "not merged; review the grain." if has_edge else
                              f"{member}: no safe measured link reaches it from the assembled frame; not merged.")
                    skipped(reason, member)
                break
            link, member, key_set, member_exact, memory_unique = selected
            key = " ".join(link["on"])
            if member_exact and memory_unique:
                merge_type = "1:1"
            elif member_exact:
                merge_type = "m:1"
            else:
                merge_type = "1:m"
                lines.append(f"* The assembled frame is unique on {key} by the retained key evidence.")
            step += 1
            found = link.get("found_by")
            if found == "interpretation":
                lines.append("* key proposed by the interpretation "
                             "step, confirmed by measurement")
            elif found == "agent":
                lines.append("* key proposed by the assembly agent, "
                             "confirmed by measurement")
            elif found == "suffix_stems":
                lines.append("* key hidden by per-file suffixes, "
                             "confirmed by measurement")
            full_match = (link.get("overlap") == 1.0
                          and len(set(link.get("sizes") or [0, 1])) == 1)
            if verify:
                # The twin never asserts, a full match included: the
                # point is the measured count, not the abort.
                options = f", generate(_vrfy{step})"
            elif full_match:
                options = ", assert(match) nogenerate"
            else:
                options = f", generate(_mrg{step})"
            lines.append(f"merge {merge_type} {key} using "
                         f"{source[member]}{options}")
            if verify:
                lines += _verify_merge_block(group["set"], step)
            elif not full_match:
                lines.append(f"* tab _mrg{step} lists the orphans; drop "
                             f"_mrg{step} when reviewed.")
            # An outer merge can introduce using-only rows with missing
            # values in another key, invalidating that key's old uniqueness.
            # Only a merge key unique on both sides remains proven unique.
            unique_in_memory = {key_set} if member_exact and memory_unique else set()
            in_memory.add(member)
            remaining.remove(member)
        produced[group["set"]] = f"assembled_{group['set']}"
        lines.append(f'tempfile {produced[group["set"]]}')
        lines.append(f'save "`{produced[group["set"]]}\'"')
        lines.append("")

    for append in result["appends"]:
        labels = append["sets"]
        incomplete = {entry["set"] for entry in result.get("assembly_skipped", [])
                      if entry["kind"] == "dataset"}
        if incomplete.intersection(labels):
            reason = ("Append " + " + ".join(labels)
                      + " omitted because a contributing merge set is incomplete; review its omitted datasets first.")
            entry = {"set": "+".join(labels), "kind": "append", "reason": reason}
            if entry not in result.setdefault("assembly_skipped", []):
                result["assembly_skipped"].append(entry)
            if reason not in result["issues"]:
                result["issues"].append(reason)
            lines.append(f"* {reason}")
            continue
        for name in labels:
            if name not in produced:
                group = next(g for g in result["merge_sets"]
                             if g["set"] == name)
                produced[name] = group["members"][0]
        lines.append("* ---- append " + " + ".join(
            f"set {label}" for label in labels) + " ----")
        for caveat in append.get("caveats") or []:
            lines.append(f"* {caveat}")
        for column in append.get("dtype_conflicts") or []:
            lines.append(f"* {column} is text in one part and numeric in "
                         "another; Stata's append will refuse it. Align "
                         "the type first; never use force.")

        def ref(name: str) -> str:
            return (f'"`{name}\'"' if name.startswith("assembled_")
                    else raw(name))

        def stem(label: str) -> str:
            part = produced[label]
            return label if part.startswith("assembled_") else Path(part).stem

        first_label, *rest_labels = labels
        set_label = "+".join(labels)
        if verify and rest_labels:
            lines.append("* For an append, matched counts the combined "
                         "rows, master the rows before the append, and "
                         "using the rows the appended part added.")
        lines.append(f"use {ref(produced[first_label])}, clear")
        lines.append(f'gen {GLD_SOURCE_VAR} = "{stem(first_label)}"')
        append_step = 0
        for label in rest_labels:
            if verify:
                lines += ["quietly count", "local vrfy_master = r(N)"]
            lines.append(f"append using {ref(produced[label])}")
            lines.append(f'replace {GLD_SOURCE_VAR} = "{stem(label)}" '
                         f"if missing({GLD_SOURCE_VAR})")
            if verify:
                append_step += 1
                lines += [
                    "quietly count",
                    "local vrfy_matched = r(N)",
                    "local vrfy_using = `vrfy_matched' - `vrfy_master'",
                    _verify_sentinel(set_label, append_step),
                ]
        lines.append(f"* {GLD_SOURCE_VAR} says which part each row came "
                     "from; the harmonizer maps it to the wave variable.")
        lines.append("")

    if result["issues"]:
        lines.append("* ---- settle these BEFORE running ----")
        lines += [f"*   {issue}" for issue in result["issues"]]
        lines.append("")
    lines += ["* When you agree with all of the above:",
              '* save "assembled_survey.dta", replace', ""]
    path = Path(out_dir) / (VERIFY_DO_NAME if verify else DO_NAME)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# --- the reports ----------------------------------------------------------

def _ui():
    try:
        import ui  # noqa: PLC0415

        return ui
    except Exception:
        return None


VERDICT_STYLES = {"CONSIDER": "green", "SUPERSEDED": "dim",
                  "DISMISS": "yellow", "UNREADABLE": "bold red"}


def terminal_report(result: dict[str, Any]) -> None:
    """The three stages on one screen, notes numbered once across it."""
    ui = _ui()

    def say(text: str, style: str = "") -> None:
        if ui:
            ui.styled(text, style)
        else:
            print(text)

    datasets = result["datasets"]
    considered = sum(1 for d in datasets if d["verdict"] == "CONSIDER")
    notes: list[str] = []

    say("Stage 1 of 3: which datasets belong in the GLD", "bold")
    say(f"{len(datasets)} datasets: {considered} considered, "
        f"{sum(1 for d in datasets if d['verdict'] == 'SUPERSEDED')} superseded, "
        f"{sum(1 for d in datasets if d['verdict'] == 'DISMISS')} proposed for dismissal")
    cells = []
    for d in datasets:
        mark = ""
        if d["why"]:
            notes.append(f"{d['name']}: {d['why']}")
            mark = f"[{len(notes)}]"
        shaped = f"{d['gld_shaped']} of {d['variables']}"
        cells.append([(d["name"], "bold"), f"{d['rows']:,}", shaped,
                      (d["verdict"], VERDICT_STYLES.get(d["verdict"], "")), mark])
    if ui:
        ui.flat_table(["dataset", "rows", "gld-shaped", "verdict", "note"],
                      cells, justify={"rows": "right", "gld-shaped": "right",
                                      "note": "right"})
    else:
        for row in cells:
            print("  " + "  ".join(str(c[0] if isinstance(c, tuple) else c)
                                   for c in row))

    say("", "")
    say("Stage 2 of 3: how the considered datasets fit together", "bold")
    multi = [g for g in result["merge_sets"] if len(g["members"]) > 1]
    single = [g for g in result["merge_sets"] if len(g["members"]) == 1]
    if not multi and not result["appends"]:
        say("  nothing to relate: each considered dataset stands alone.")
    for group in multi:
        say(f"  MERGE SET {group['set']}", "cyan")
        for member in group["members"]:
            data = next(d for d in datasets if d["name"] == member)
            say(f"    {member}  ({data['rows']:,} rows)")
    for append in result["appends"]:
        joined = " + ".join(append["sets"])
        say(f"  then APPEND {joined}  ==>  {append['rows']:,} rows", "cyan")
        for caveat in append.get("caveats") or []:
            notes.append(f"append {joined}: {caveat}")
            say(f"    [{len(notes)}] {caveat}", "yellow")
    if single and (multi or result["appends"]):
        names = ", ".join(g["members"][0] for g in single)
        say(f"  standing alone: {names}", "dim")

    say("", "")
    say("Stage 3 of 3: what links them", "bold")
    if not result["links"]:
        say("  no measured links.")
    for link in result["links"]:
        kind = link.get("cardinality", "")
        shown = ("+".join(link["on"]) if isinstance(link["on"], list)
                 else link["on"])
        say(f"  {link['a']} + {link['b']}  on {shown}  "
            f"({link['overlap']:.1%} of ids match"
            + (f", {kind}" if kind else "") + ")")
    for issue in result["issues"]:
        notes.append(issue)
        say(f"  [{len(notes)}] {issue}", "yellow")
    block = result.get("hypotheses") or {}
    if block.get("proposed"):
        say("", "")
        say("Hypotheses from the interpretation step", "bold")
        say(f"  {block['proposed']} proposed, {block['measured']} "
            f"measured, {block['confirmed']} confirmed, "
            f"{block['rejected']} rejected")
        for line in block["lines"]:
            notes.append(line)
            say(f"  [{len(notes)}] {line}", "yellow")
    if notes and ui:
        ui.footnotes(f"Notes ({len(notes)})", notes)


def write_reports(result: dict[str, Any], out_dir: Path) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "dataset_relationships.json").write_text(
        json.dumps({k: v for k, v in result.items()
                    if not k.startswith("_")},
                   indent=2, default=str) + "\n", encoding="utf-8")
    lines = ["# Dataset relationships", "",
             "| dataset | rows | gld-shaped | verdict | why |", "|---|---:|---:|---|---|"]
    for d in result["datasets"]:
        lines.append(f"| {d['name']} | {d['rows']:,} | {d['gld_shaped']} of "
                     f"{d['variables']} | {d['verdict']} | {d['why']} |")
    lines += ["", "## Merge sets", ""]
    for group in result["merge_sets"]:
        lines.append(f"* set {group['set']}: " + ", ".join(group["members"]))
    lines += ["", "## Appends", ""]
    for append in result["appends"]:
        lines.append("* " + " + ".join(f"set {label}"
                                       for label in append["sets"])
                     + f" ({append['rows']:,} rows)")
    lines += ["", "## Issues", ""]
    lines += [f"* {issue}" for issue in result["issues"]] or ["* none"]
    if result.get("assembly_skipped"):
        lines += ["", "## Assembly omissions", "",
                  "These joins were not executed by the generated assembly. "
                  "Successful execution of its remaining steps does not resolve them."]
        lines += [f"* set {entry['set']}: {entry['reason']}" for entry in result["assembly_skipped"]]
    block = result.get("hypotheses") or {}
    if block.get("proposed"):
        lines += ["", "## Hypotheses", "",
                  f"* proposed: {block['proposed']}, measured: "
                  f"{block['measured']}, confirmed: {block['confirmed']}, "
                  f"rejected: {block['rejected']}"]
        lines += [f"* {line}" for line in block["lines"]]
    (out_dir / "dataset_relationships.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")


def _remove_current_reports(out_dir: Path) -> None:
    for name in ("dataset_relationships.json", "dataset_relationships.md",
                 DO_NAME, VERIFY_DO_NAME,
                 "assembly_verification.json", "assembly_verification.md"):
        (out_dir / name).unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--hypotheses", type=Path, default=None,
                        help="a JSON file with relationship hypotheses "
                             "to measure (a list, or an object with a "
                             "hypotheses list)")
    args = parser.parse_args(argv)
    # These are current results, not history. Invalidate them before a read
    # can fail, so a later stage cannot mistake an older assembly for this run.
    _remove_current_reports(args.out)
    hypotheses = None
    if args.hypotheses is not None:
        try:
            loaded = json.loads(
                Path(args.hypotheses).read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001 - a bad file is a clear stop
            print(f"could not read the hypotheses file: {exc}")
            return 2
        hypotheses = (loaded.get("hypotheses")
                      if isinstance(loaded, dict) else loaded)
        if not isinstance(hypotheses, list):
            print("the hypotheses file must hold a JSON list of "
                  "hypothesis objects.")
            return 2
    from survey_paths import find_stata_dir

    stata_dir = find_stata_dir(args.survey_dir)
    if stata_dir is None:
        print("no .dta files under Data/Stata; nothing to relate.")
        try:
            write_reports({"datasets": [], "merge_sets": [], "appends": [],
                           "links": [], "searched_candidates": [], "issues": []}, args.out)
        except Exception:
            _remove_current_reports(args.out)
            raise
        return 0
    result = analyze(stata_dir, hypotheses=hypotheses)
    try:
        args.out.mkdir(parents=True, exist_ok=True)
        do_path = write_assembly_do(result, args.out, stata_dir)
        verify_path = (write_assembly_do(result, args.out, stata_dir, profile="verify")
                       if do_path else None)
        write_reports(result, args.out)
    except Exception:
        _remove_current_reports(args.out)
        raise
    try:
        import runlog  # noqa: PLC0415

        counts = {d["verdict"]: 0 for d in result["datasets"]}
        for d in result["datasets"]:
            counts[d["verdict"]] += 1
        runlog.RunLog(args.out, "data",
                      Path(args.survey_dir).name).record(
            "run", check="Dataset relationships",
            files=len(result["datasets"]),
            considered=counts.get("CONSIDER"),
            superseded=counts.get("SUPERSEDED"),
            dismissed=counts.get("DISMISS"),
            unreadable=counts.get("UNREADABLE"),
            issues=len(result["issues"]) or None)
    except Exception:  # noqa: BLE001 - a log must never stop the check
        pass
    terminal_report(result)
    print(f"\nSee {args.out / 'dataset_relationships.md'}")
    if do_path:
        print(f"Proposed assembly: {do_path} (a proposal; its save is "
              "commented out)")
    if verify_path:
        print(f"Verification twin: {verify_path} (the same assembly, "
              "emitted to measure; its save is commented out)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
