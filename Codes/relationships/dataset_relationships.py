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
  2. How do the considered datasets fit together? Datasets that share an
     identifier whose VALUES actually overlap form a merge set. Two sets
     (or files) with the same variables and disjoint people are an
     append.
  3. What links them, and what stands in the way: the key variables, a
     key named differently in one file, a key typed differently, and the
     rows that match nothing.

Everything here is a PROPOSAL, judged from the data alone, free and
local. Nothing is written into the survey; the do-file this stage emits
is a proposal with its save commented out, like the label do-files.

    python3 dataset_relationships.py <survey folder> --out <folder>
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

DO_NAME = "DatasetAssembly_PROPOSED.do"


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
    as_digits = use[use.str.fullmatch(r"[0-9]+")] if len(use) else use
    if len(as_digits):
        try:
            max_int = int(as_digits.astype("int64").abs().max())
        except (OverflowError, ValueError):
            max_int = None
    total = len(series)
    return {
        "values": set(use),
        "ratio": (raw_distinct / len(raw)) if len(raw) else 0.0,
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
                            "link_vars": {}, "dtypes": {}})
            continue
        signals = gld_signals.dataset_signals(frame)
        substantive = [s for s in signals
                       if s.gld_target != gld_signals.LINKING_TARGET]
        link_vars: dict[str, set] = {}
        key_meta: dict[str, dict[str, Any]] = {}
        for s in signals:
            if s.gld_target == gld_signals.LINKING_TARGET:
                profile = _key_profile(frame[s.variable])
                link_vars[s.variable] = profile.pop("values")
                key_meta[s.variable] = profile
        records.append({
            "name": path.name,
            "path": str(path),
            "size": int(path.stat().st_size),
            "rows": int(len(frame)),
            "columns": [str(c) for c in frame.columns],
            "substantive": substantive,
            "link_vars": link_vars,
            "key_meta": key_meta,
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
        return "repeated", (f"{key} runs 1..n in both files, so it may be a "
                            "row counter rather than a person id; the "
                            f"answers differ in {len(disagreeing)} shared "
                            "column(s). A person decides")
    return "repeated", (f"the shared key matches but answers differ in "
                        f"{len(disagreeing)} shared column(s) "
                        f"({', '.join(disagreeing[:4])}"
                        f"{', ...' if len(disagreeing) > 4 else ''}): "
                        "repeated measurement (waves or a panel), or the "
                        "key is a row counter. A person decides")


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

def build_relationships(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Merge sets from measured id links, then appends between them."""
    considered = [r for r in records if r["verdict"] == "CONSIDER"]
    links: list[dict[str, Any]] = []
    for i, rec in enumerate(considered):
        for other in considered[i + 1:]:
            best, on, rename = 0.0, None, None
            for name, mine in rec["link_vars"].items():
                for other_name, theirs in other["link_vars"].items():
                    if not mine or not theirs:
                        continue
                    core = name.lower().rstrip("0123456789_")
                    other_core = other_name.lower().rstrip("0123456789_")
                    exact = name.lower() == other_name.lower()
                    if not exact and core != other_core:
                        continue
                    overlap = len(mine & theirs) / min(len(mine), len(theirs))
                    # An exact name wins over a near-name at equal overlap.
                    if overlap > best or (overlap == best and exact and rename):
                        best = overlap
                        if exact:
                            on, rename = name, None
                        elif other_name.lower() == core:
                            # rec spells it with the suffix: pid2 loses its
                            # digit, never the other way around
                            on = other_name
                            rename = {"in": rec["name"], "from": name,
                                      "to": other_name}
                        else:
                            on = name
                            rename = {"in": other["name"], "from": other_name,
                                      "to": name}
            if on and best >= LINK_VALUE_OVERLAP:
                link = {"a": rec["name"], "b": other["name"],
                        "on": on, "overlap": round(best, 4)}
                if rename:
                    # The link is real, the values prove it, and one file
                    # simply spells the key differently. Recorded on the
                    # link so stage 3 turns it into the rename to make.
                    link["rename"] = rename
                links.append(link)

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

    # appends: two sets (compared by their fullest member) with the same
    # variables and different people
    appends: list[dict[str, Any]] = []
    by_name = {r["name"]: r for r in considered}
    for i, one in enumerate(named):
        for two in named[i + 1:]:
            big1 = max((by_name[m] for m in one["members"]),
                       key=lambda r: len(r["columns"]))
            big2 = max((by_name[m] for m in two["members"]),
                       key=lambda r: len(r["columns"]))
            shared = _variable_overlap(big1["columns"], big2["columns"])
            if shared < TWIN_VARIABLE_OVERLAP:
                continue
            ids = _id_overlap(big1["link_vars"], big2["link_vars"])
            entry = {
                "sets": [one["set"], two["set"]],
                "shared_variables": round(shared, 4),
                "rows": big1["rows"] + big2["rows"],
            }
            if ids is None:
                # Same variables and different row counts LOOKS like two
                # halves of a year, but without a shared id nothing here
                # proves the people differ; one file could contain the
                # other. Said on the proposal, decided by a person.
                entry["caveat"] = ("no shared id proves these hold different "
                                   "people; one could contain the other. "
                                   "A person confirms before appending.")
            elif ids >= SAME_PEOPLE_OVERLAP:
                continue  # the same people twice is a supersede question
            appends.append(entry)
    return {"merge_sets": named, "appends": appends, "links": links}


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
                          f"and variables, but {note['why']}.")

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
        if link["overlap"] < 1.0:
            a, b = by_name[link["a"]], by_name[link["b"]]
            smaller = min(len(a["link_vars"].get(link["on"], ())),
                          len(b["link_vars"].get(link["on"], ()))) or 1
            orphans = round((1 - link["overlap"]) * smaller)
            issues.append(
                f"{link['a']} and {link['b']} match on {link['on']} for "
                f"{link['overlap']:.1%} of ids; about {orphans} id(s) on the "
                "smaller side match nothing. Merge and list the orphans.")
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
    return issues


# --- the whole analysis ---------------------------------------------------

def analyze(stata_dir: Path) -> dict[str, Any]:
    records = profile_datasets(Path(stata_dir))
    decide_verdicts(records)
    relationships = build_relationships(records)
    issues = find_issues(records, relationships)
    return {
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
        "issues": issues,
        "_records": records,
    }


# --- the do-file proposal -------------------------------------------------

def write_assembly_do(result: dict[str, Any], out_dir: Path,
                      stata_dir: Path) -> Path | None:
    """DatasetAssembly_PROPOSED.do: the merges and appends, as Stata code.

    A PROPOSAL, like the label do-files: the save at the end is commented
    out, nothing runs it, and every decision above it is stated as a
    comment a person can disagree with. Written only when there is an
    assembly to propose, because an empty proposal is noise with a
    filename.
    """
    sets = [g for g in result["merge_sets"] if len(g["members"]) > 1]
    if not sets and not result["appends"]:
        return None
    considered = {d["name"] for d in result["datasets"]
                  if d["verdict"] == "CONSIDER"}
    lines = [
        "* DatasetAssembly_PROPOSED.do",
        "* Written by the dataset-relationships check. A PROPOSAL: read it,",
        "* disagree with it, run it only when you agree. The save at the end",
        "* is commented out on purpose. Nothing has been written anywhere.",
        "*",
        "* Verdicts this assembly rests on:",
    ]
    for d in result["datasets"]:
        if d["verdict"] != "CONSIDER":
            lines.append(f"*   {d['name']}: {d['verdict']}. {d['why']}")
    lines += ["", "version 16.0", "clear all",
              f'cd "{Path(stata_dir).resolve()}"', ""]

    produced: dict[str, str] = {}
    for group in sets:
        members = list(group["members"])
        lines.append(f"* ---- merge set {group['set']} "
                     f"({len(members)} datasets) ----")
        # A member that spells the key differently, or types it
        # differently, gets a fixed copy in a tempfile FIRST, so the
        # merge chain below stays one straight run. destring appears
        # only when key_alignment proves it reproduces the match the
        # normalization found; a collision or a float-rotted key emits
        # an issue instead of a line.
        by_rec = {r["name"]: r for r in result.get("_records") or []}
        ops: dict[str, dict[str, Any]] = {
            m: {"rename": None, "destring": set()} for m in members}
        for link in group["links"]:
            rename = link.get("rename")
            if rename and rename["in"] in ops:
                ops[rename["in"]]["rename"] = (rename["from"], rename["to"])
            if by_rec:
                alignment = key_alignment(link, by_rec)
                for member in alignment["destring"]:
                    if member in ops:
                        ops[member]["destring"].add(link["on"])
        source: dict[str, str] = {m: f'"{m}"' for m in members}
        fixed = 0
        for member in members:
            todo = ops[member]
            if not todo["rename"] and not todo["destring"]:
                continue
            fixed += 1
            handle = f"fixed_{group['set']}_{fixed}"
            lines.append(f"* {member} needs its key aligned first:")
            lines.append(f'use "{member}", clear')
            if todo["rename"]:
                lines.append(f"rename {todo['rename'][0]} {todo['rename'][1]}")
            for key in sorted(todo["destring"]):
                lines.append(f"destring {key}, replace")
            lines += [f"tempfile {handle}", 'save "`' + handle + "'\""]
            source[member] = '"`' + handle + "'\""
        first, *rest = members
        lines.append(f"use {source[first]}, clear")
        for member in rest:
            link = next((l for l in group["links"]
                         if member in (l["a"], l["b"])), None)
            key = (link.get("rename") or {}).get("to") or \
                (link["on"] if link else "/* no measured key */")
            lines.append(f"merge 1:1 {key} using {source[member]}, nogenerate")
        produced[group["set"]] = f"assembled_{group['set']}"
        lines.append(f'tempfile {produced[group["set"]]}')
        lines.append(f'save "`{produced[group["set"]]}\'"')
        lines.append("")

    for append in result["appends"]:
        one, two = append["sets"]
        for name in (one, two):
            if name not in produced:
                group = next(g for g in result["merge_sets"] if g["set"] == name)
                produced[name] = group["members"][0]
        lines.append(f"* ---- append set {one} + set {two} ----")
        first, second = produced[one], produced[two]

        def ref(name: str) -> str:
            return f'"`{name}\'"' if name.startswith("assembled_") else f'"{name}"'

        lines.append(f"use {ref(first)}, clear")
        lines.append(f"append using {ref(second)}")
        lines.append("")

    if result["issues"]:
        lines.append("* ---- settle these BEFORE running ----")
        lines += [f"*   {issue}" for issue in result["issues"]]
        lines.append("")
    lines += ["* When you agree with all of the above:",
              '* save "assembled_survey.dta", replace', ""]
    path = Path(out_dir) / DO_NAME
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
        say(f"  then APPEND {append['sets'][0]} + {append['sets'][1]}"
            f"  ==>  {append['rows']:,} rows", "cyan")
        if append.get("caveat"):
            notes.append(f"append {append['sets'][0]} + {append['sets'][1]}: "
                         + append["caveat"])
            say(f"    [{len(notes)}] {append['caveat']}", "yellow")
    if single and (multi or result["appends"]):
        names = ", ".join(g["members"][0] for g in single)
        say(f"  standing alone: {names}", "dim")

    say("", "")
    say("Stage 3 of 3: what links them", "bold")
    if not result["links"]:
        say("  no measured links.")
    for link in result["links"]:
        say(f"  {link['a']} + {link['b']}  on {link['on']}  "
            f"({link['overlap']:.1%} of ids match)")
    for issue in result["issues"]:
        notes.append(issue)
        say(f"  [{len(notes)}] {issue}", "yellow")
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
        lines.append(f"* set {append['sets'][0]} + set {append['sets'][1]}")
    lines += ["", "## Issues", ""]
    lines += [f"* {issue}" for issue in result["issues"]] or ["* none"]
    (out_dir / "dataset_relationships.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    candidates = sorted(Path(args.survey_dir).rglob("Data/Stata"))
    stata_dir = next((c for c in candidates
                      if c.is_dir() and any(c.glob("*.dta"))), None)
    if stata_dir is None:
        print("no .dta files under Data/Stata; nothing to relate.")
        return 0
    result = analyze(stata_dir)
    write_reports(result, args.out)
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
    do_path = write_assembly_do(result, args.out, stata_dir)
    terminal_report(result)
    print(f"\nSee {args.out / 'dataset_relationships.md'}")
    if do_path:
        print(f"Proposed assembly: {do_path} (a proposal; its save is "
              "commented out)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
