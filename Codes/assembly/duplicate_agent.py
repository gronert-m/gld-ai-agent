"""The duplicate step: the nature of the duplicates a best key leaves, and
the rules that resolve them.

The owner's words: "when there are duplicates, it just doesnt flag it, it
just doesnt find a unique key. What we need to do is find the best unique
key ... then identify the duplicates based on that ... Then, after the
uniqueness table, and before the assembly we need to sort out the nature
of the duplicates (this should use llm reasoning) ... that process should
be agentic, and the agent should be given tools to assess this".

The order of the work:

  1. The key agent finds the key of each dataset. When no key is unique,
     the key record keeps the BEST key it measured: the fewest duplicate
     rows, then the fewest columns (``key_agent.KeySession.record_for``).
  2. The uniqueness table shows every key. A key with duplicates is yellow
     and FLAGGED.
  3. THIS STEP. For each dataset whose best key leaves duplicates, an agent
     reads the duplicates with counts only and submits one rule set. The
     code applies the rules in memory, measures the result, and accepts the
     rules only when no duplicate of the resolved key remains.
  4. The key agent then submits the joins, measured on the data after the
     rules (``ResolvedReader``).
  5. The plan and assembly.do. The rules run in Stata, in section 1.3,
     before each dataset is used (``do_lines``).

The rules, applied in the order the agent gives:

  a. drop_exact: drop the rows that are exact copies of another row.
  b. add_to_key: the date, visit, round or period columns the agent names
     join the key. Nothing is dropped. This is the rule of a rotation
     panel or of repeated visits.
  c. keep_most_complete: in each group, keep the row with the most
     non-missing values. The agent's text tokens and value-label codes
     count as missing. On a tie the later value of the date column it
     names stays, and on a full tie the last row of the file stays. The
     rule is REFUSED when a visit, round or period column the agent named
     varies inside the groups: that is a measured fact of a panel.
  d. add_sequence: a new variable DUP_SEQ is 1 for every row whose key is
     unique and runs 1, 2, 3 inside each group, in the file's row order.
     It joins the key.

COUNTS ONLY. No tool returns a data value. describe_dataset reads the file
header, value_shapes shows a letter as A and a digit as 9, and every other
answer is a count, a column name, a label text or the agent's own words.
Python computes the counts in memory and saves no dataset. The rules run
in Stata.

WHICH COLUMN HOLDS TEXT comes from the file's own storage type
(``is_text_column``), and never from the pandas type. pyreadstat gives
every byte, int or long column that holds a missing value the object
type, the type a text column gets, and real GLD data is compressed to
those types. One decision serves the count in memory, the missing spec
the rule carries, the tie-break date, the label search and the count line
the do-file writes, so Stata reads the same columns as text.

The agent works on the chat loop of the readiness agent
(``readiness_chat.build_runner``), with its own consent, which the
pipeline asks before the step, and its own share for each dataset.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import key_columns
import key_tools
import duplicate_buckets

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

# The variable that add_sequence makes. One named constant: the owner may
# rename it, and the do-file, the guard and the reports follow.
DUP_SEQ = "dup_seq"
DUP_SEQ_LABEL = "Row number inside a shared key, from the duplicate step"
# The helper columns the rules make in Stata and drop again.
ROW_HELPER = "_dup_row"
COUNT_HELPER = "_dup_nm"
DATE_HELPER = "_dup_hasdate"
HELPERS = (ROW_HELPER, COUNT_HELPER, DATE_HELPER)
# The file row, in memory only. It never reaches a dataset or an answer.
_ROW = "__dup_file_row__"

DROP_EXACT = "drop_exact"
ADD_TO_KEY = "add_to_key"
KEEP_MOST_COMPLETE = "keep_most_complete"
ADD_SEQUENCE = "add_sequence"
RULES = (DROP_EXACT, ADD_TO_KEY, KEEP_MOST_COMPLETE, ADD_SEQUENCE)
RULE_WORDS = {
    DROP_EXACT: "drop the rows that are exact copies of another row",
    ADD_TO_KEY: "add the date, visit, round or period column(s) to the key",
    KEEP_MOST_COMPLETE: "keep the most complete row of each group",
    ADD_SEQUENCE: f"number the rows of each group in {DUP_SEQ}",
}
# The roles a column that add_to_key adds may take in the universe.
ADDED_ROLES = (key_columns.VISIT, key_columns.PERIOD, key_columns.INTERVIEW)

# The share of each dataset. The step is smaller than the key search: one
# dataset, one rule set.
REQUESTS_PER_DATASET = 8
MEASUREMENTS_PER_DATASET = 20
SECONDS_PER_DATASET = 120
TURNS_PER_DATASET = 2
# It mirrors readiness_chat.MAX_TOOL_ROUNDS, because a share is read
# BEFORE a turn and the turn that crosses it can still run its rounds out.
MAX_TOOL_ROUNDS_PER_TURN = 24
MAX_IDLE_TURNS = 2

MAX_TOKENS = 20
MAX_TOKEN_CHARS = 40
MAX_VARYING_SHOWN = 40
MAX_NATURE = 80
MAX_REASON = 400
MAX_ANSWER_CHARS = 20_000
# A token the do-file cannot hold as a Stata string: a double quote ends
# the string, and a backtick or a dollar sign expands a macro.
_UNSAFE_TOKEN = re.compile(r'["`$\\\r\n]')

# What happened to one dataset.
RESOLVED = "resolved"
NOT_RESOLVED = "not_resolved"
DECLINED = "declined"
NOT_RUN = "not_run"
# What happened to the step.
NO_DUPLICATES = "no_duplicates"
STEP_DONE = "done"
STEP_INCOMPLETE = "incomplete"
STEP_FAILED = "failed"

# The reports of the step, in the prep folder.
JSON_NAME = "duplicate-resolution.json"
MD_NAME = "duplicate-resolution.md"
ACTION_DIR = "duplicate-actions"
OUTPUT_NAMES = (JSON_NAME, MD_NAME, ACTION_DIR)

NO_REASON = "no reason given"


def survey_caps(datasets: int) -> dict[str, int]:
    """The caps of the step, from the shares, for ``datasets`` datasets.

    The worst case of sends adds, for each dataset, one turn of tool
    rounds, because a share is read before a turn.
    """
    count = max(0, int(datasets))
    return {
        "datasets": count,
        "requests_per_dataset": REQUESTS_PER_DATASET,
        "measurements_per_dataset": MEASUREMENTS_PER_DATASET,
        "seconds_per_dataset": SECONDS_PER_DATASET,
        "turns_per_dataset": TURNS_PER_DATASET,
        "max_requests": REQUESTS_PER_DATASET * count,
        "max_measurements": MEASUREMENTS_PER_DATASET * count,
        "deadline_seconds": SECONDS_PER_DATASET * count,
        "max_turns": TURNS_PER_DATASET * count,
        "worst_case_sends": (REQUESTS_PER_DATASET
                             + MAX_TOOL_ROUNDS_PER_TURN) * count,
    }


def _one_line(text: Any, limit: int = MAX_REASON) -> str:
    return " ".join(str(text or "").split())[:limit]


def _first_line(text: str) -> str:
    return str(text or "").split("\n\n", 1)[0].strip().rstrip(".")


def _number_text(value: Any) -> str:
    """A code as Stata writes it: 98, not 98.0."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if number == int(number):
        return str(int(number))
    return repr(number)


def _norm_label(text: Any) -> str:
    """A value-label text as the match reads it: one line, no case, and a
    curly apostrophe read as a straight one."""
    said = str(text or "").replace("’", "'").replace("‘", "'")
    return " ".join(said.split()).casefold()


# ---------------------------------------------------------------------------
# the counts, in memory
# ---------------------------------------------------------------------------


def _is_text(series) -> bool:
    return key_tools._is_text(series)


def data_columns(frame) -> list[str]:
    """The dataset's own columns, without the file row of this module."""
    return [str(c) for c in frame.columns if c != _ROW]


# The Stata storage types that hold a number. A type that starts with
# "str" holds text: str1 to str2045 and strL.
NUMERIC_STORAGE = frozenset({"byte", "int", "long", "float", "double"})


def storage_is_text(storage: Any) -> bool | None:
    """Whether one Stata storage type holds text, or None when the text is
    not a Stata storage type and the reader gave a pandas type instead."""
    said = str(storage or "").strip().lower()
    if said.startswith("str"):
        return True
    if said in NUMERIC_STORAGE:
        return False
    return None


def is_text_column(reader, dataset: str, column: str, frame=None) -> bool:
    """Whether one column holds text, from the file's own storage type.

    The pandas type cannot answer this. pyreadstat gives every byte, int
    or long column that holds a missing value the object type, and real
    GLD data is compressed to those types and holds missing values, so
    the pandas type reads an ordinary numeric column as text. It then
    writes a string count line for a numeric column, and Stata stops with
    a type mismatch. The file's own storage type is the answer: the
    column is text only when its type starts with "str". The pandas type
    is the fallback for a frame with no file behind it.
    """
    found = None
    read = getattr(reader, "storage_type", None)
    if read is not None and dataset:
        try:
            found = storage_is_text(read(dataset, column))
        except Exception:  # noqa: BLE001 - the pandas type is the fallback
            found = None
    if found is not None:
        return found
    if frame is None:
        frame = reader.frame(dataset)
    return _is_text(frame[column])


def text_columns(reader, dataset: str, frame=None) -> list[str]:
    """The columns of one dataset that hold text, by storage type."""
    if frame is None:
        frame = reader.frame(dataset)
    return [column for column in data_columns(frame)
            if is_text_column(reader, dataset, column, frame)]


def _named_text(spec: dict) -> set[str] | None:
    """The text columns the missing spec names, or None when it names
    none and the pandas type is the fallback."""
    named = spec.get("text")
    return None if named is None else {str(c) for c in named}


def _text_here(frame, column: str, named: set[str] | None) -> bool:
    """Whether one column of a frame counts as text under one decision."""
    if named is None:
        return _is_text(frame[column])
    return str(column) in named


def _group_ids(frame, key: list[str]):
    """(the group of each row, the size of its group). A missing key value
    is a value, as Stata's bysort reads it."""
    ids = frame.groupby(list(key), dropna=False, sort=False).ngroup()
    sizes = ids.map(ids.value_counts())
    return ids, sizes


def _in_groups(frame, key: list[str]):
    """(the rows of the duplicate groups, their group ids)."""
    ids, sizes = _group_ids(frame, key)
    mask = sizes > 1
    return frame[mask], ids[mask]


def exact_copies(frame):
    """The rows that repeat an earlier row in every column.

    A missing value equals a missing value, as Stata's ``duplicates drop``
    reads it. Two rows that repeat each other in every column share the
    key, so every copy sits inside a duplicate group.
    """
    return frame[data_columns(frame)].duplicated(keep="first")


def measure(frame, key: list[str]) -> dict[str, Any]:
    """The rows, the distinct combinations and the duplicates of a key."""
    columns = data_columns(frame)
    found = key_tools.measure_frame(frame[columns], list(key))
    groups = key_tools.duplicate_groups(frame[columns], list(key)) \
        if not found["unique"] else 0
    return {"rows": found["rows"], "distinct": found["distinct"],
            "duplicates": found["duplicates"], "groups": int(groups),
            "unique": bool(found["unique"])}


def group_summary(frame, key: list[str]) -> dict[str, Any]:
    """The duplicate groups of a key: how many, how large, and how many of
    their rows are exact copies of another row. Counts only."""
    rows = int(len(frame))
    part, gids = _in_groups(frame, key)
    sizes = gids.value_counts()
    copies = exact_copies(frame)
    # The rows of each group that are not a copy of an earlier row: the
    # distinct whole rows. A group of copies alone holds one.
    whole = (~copies[part.index]).groupby(gids).sum() if len(part) else sizes
    return {
        "rows": rows,
        "groups": int(len(sizes)),
        "rows_in_groups": int(len(part)),
        "duplicate_rows": int(len(part) - len(sizes)),
        "group_sizes": {"2": int((sizes == 2).sum()),
                        "3": int((sizes == 3).sum()),
                        "4_or_more": int((sizes >= 4).sum())},
        "largest_group": int(sizes.max()) if len(sizes) else 0,
        "exact_copies": int(copies.sum()),
        "groups_of_exact_copies_only": int((whole == 1).sum()),
        "groups_with_other_differences": int((whole > 1).sum()),
    }


def _missing_cells(series):
    """Where a column has no value: a missing number, or empty text."""
    return key_tools._missing_series(series)


def varies_in(part, gids, column: str, *, missing_is_a_value: bool = True
              ) -> int:
    """In how many groups one column holds more than one value."""
    if not len(part):
        return 0
    series = part[column]
    if not missing_is_a_value:
        series = series.where(~_missing_cells(series))
        counts = series.groupby(gids).nunique(dropna=True)
    else:
        counts = series.groupby(gids).nunique(dropna=False)
    return int((counts > 1).sum())


def varying_columns(frame, key: list[str], columns: list[str] | None = None
                    ) -> list[tuple[str, int]]:
    """Each column with the number of groups it varies in, most first."""
    part, gids = _in_groups(frame, key)
    names = [c for c in (columns or data_columns(frame)) if c not in key]
    found = [(name, varies_in(part, gids, name)) for name in names]
    return sorted(found, key=lambda pair: (-pair[1], names.index(pair[0])))


def agreement(frame, key: list[str], columns: list[str]) -> dict[str, Any]:
    """Whether the named columns agree inside the groups.

    A column differs in a group when it holds two different values there,
    a missing value left aside. It agrees when every row holds the same
    value, or every row is missing. A group where it does neither holds a
    value in some rows and none in others.
    """
    part, gids = _in_groups(frame, key)
    groups = int(gids.nunique()) if len(part) else 0
    per_column = []
    differs_any = None
    for column in columns:
        series = part[column]
        gone = _missing_cells(series)
        kept = series.where(~gone)
        distinct = kept.groupby(gids).nunique(dropna=True)
        some = gone.groupby(gids).any()
        every = gone.groupby(gids).all()
        differ = distinct > 1
        agree = (~differ) & ((~some) | every)
        per_column.append({"column": column,
                           "groups_where_they_agree": int(agree.sum()),
                           "groups_where_they_differ": int(differ.sum()),
                           "groups_with_a_missing_value_in_part":
                               int(((~differ) & some & ~every).sum())})
        differs_any = differ if differs_any is None else (differs_any
                                                          | differ)
    differing = int(differs_any.sum()) if differs_any is not None else 0
    return {"groups": groups, "columns": per_column,
            "groups_where_every_named_column_agrees": groups - differing,
            "groups_where_a_named_column_differs": differing}


def read_missing(frame, value_labels: dict, tokens=None, labels=None,
                 codes=None, text=None) -> tuple[dict, list[str], list[dict]]:
    """(the missing spec, the problems, the codes found by label text).

    ``tokens`` are the agent's text tokens that mean missing ("NA", "-").
    They are compared with the text of each text column trimmed and in
    capitals, so "na" and " NA " match "NA". ``labels`` are value-label
    texts that mean missing ("Don't know"): every numeric column whose
    label set gives a code that text counts that code as missing.
    ``codes`` are ``{"column", "code"}`` pairs named directly. ``text``
    names the text columns of the dataset, by storage type
    (``text_columns``); without it the pandas type decides, which is the
    fallback for a frame with no file behind it. The spec is
    ``{"tokens": [...], "codes": {column: [code, ...]}, "text": [...]}``,
    and it travels with the rule, so the count in memory and the Stata
    line read the same columns as text.
    """
    problems: list[str] = []
    wanted: list[str] = []
    for token in tokens or []:
        said = str(token)
        if _UNSAFE_TOKEN.search(said):
            problems.append(f"the token {said[:MAX_TOKEN_CHARS]!r} holds a "
                            "quote, a backtick, a dollar sign, a backslash "
                            "or a line break, which a Stata string cannot "
                            "hold safely")
            continue
        said = said.strip().upper()
        if len(said) > MAX_TOKEN_CHARS:
            problems.append(f"a token may hold at most {MAX_TOKEN_CHARS} "
                            "characters")
            continue
        if said and said not in wanted:
            wanted.append(said)
    if len(wanted) > MAX_TOKENS:
        problems.append(f"at most {MAX_TOKENS} tokens are read; the rest "
                        "were left out")
        wanted = wanted[:MAX_TOKENS]
    named = None if text is None else {str(c) for c in text}
    numeric = {column for column in data_columns(frame)
               if not _text_here(frame, column, named)}
    found_codes: dict[str, set] = {}
    described: list[dict] = []
    for text in labels or []:
        target = _norm_label(text)
        if not target:
            continue
        hits = []
        for column, pairs in (value_labels or {}).items():
            if column not in numeric:
                continue
            for code, said in (pairs or {}).items():
                if _norm_label(said) == target:
                    hits.append((column, code))
                    found_codes.setdefault(column, set()).add(float(code))
        described.append({"label": _one_line(text, 80),
                          "columns": sorted({c for c, _ in hits}),
                          "codes": [{"column": c, "code": _number_text(k)}
                                    for c, k in hits]})
        if not hits:
            problems.append(f"no value label of a numeric column reads "
                            f"{_one_line(text, 80)!r}")
    for item in codes or []:
        if not isinstance(item, dict):
            problems.append(f"{item!r} is not a {{column, code}} pair")
            continue
        column = str(item.get("column") or "")
        if column not in numeric:
            problems.append(f"{column!r} is not a numeric column of the "
                            "dataset, so a code cannot mean missing in it")
            continue
        try:
            code = float(item.get("code"))
        except (TypeError, ValueError):
            problems.append(f"the code of {column} is not a number")
            continue
        found_codes.setdefault(column, set()).add(code)
    spec = {"tokens": wanted,
            "codes": {column: sorted(values) for column, values
                      in sorted(found_codes.items())}}
    if named is not None:
        spec["text"] = [column for column in data_columns(frame)
                        if column in named]
    return spec, problems, described


def missing_mask(frame, column: str, spec: dict):
    """Where one column counts as missing under the spec."""
    series = frame[column]
    if _text_here(frame, column, _named_text(spec)):
        text = series.fillna("").astype(str).str.strip().str.upper()
        return text.isin([""] + list(spec.get("tokens") or []))
    gone = series.isna()
    codes = (spec.get("codes") or {}).get(column)
    if codes:
        gone = gone | series.isin(list(codes))
    return gone


def nonmissing_counts(frame, spec: dict):
    """The non-missing values of each row, under the spec."""
    import pandas as pd  # noqa: PLC0415

    total = pd.Series(0, index=frame.index, dtype="int64")
    for column in data_columns(frame):
        total = total + (~missing_mask(frame, column, spec)).astype("int64")
    return total


def token_cells(frame, spec: dict) -> dict[str, int]:
    """How many cells of the text columns each token matches."""
    out = {token: 0 for token in spec.get("tokens") or []}
    if not out:
        return out
    named = _named_text(spec)
    for column in data_columns(frame):
        series = frame[column]
        if not _text_here(frame, column, named):
            continue
        text = series.fillna("").astype(str).str.strip().str.upper()
        for token, count in text[text.isin(list(out))].value_counts().items():
            out[str(token)] += int(count)
    return out


def code_cells(frame, spec: dict) -> list[dict[str, Any]]:
    """How many cells each missing code matches, per column."""
    out = []
    for column, codes in (spec.get("codes") or {}).items():
        if column not in frame.columns:
            continue
        for code in codes:
            out.append({"column": column, "code": _number_text(code),
                        "cells": int((frame[column] == code).sum())})
    return out


def _date_parts(frame, date_column: str):
    """(whether the date is there, the date as a number) of each row."""
    import pandas as pd  # noqa: PLC0415

    if not date_column:
        zero = pd.Series(0, index=frame.index)
        return zero, zero
    series = pd.to_numeric(frame[date_column], errors="coerce")
    return series.notna().astype("int64"), series


def completeness(frame, key: list[str], spec: dict,
                 date_column: str = "") -> dict[str, Any]:
    """In how many groups one row is the most complete, and how many ties
    the later date breaks. Counts only."""
    import pandas as pd  # noqa: PLC0415

    part, gids = _in_groups(frame, key)
    counts = nonmissing_counts(frame, spec)[part.index]
    groups = int(gids.nunique()) if len(part) else 0
    best = counts.groupby(gids).transform("max")
    top = counts == best
    tops = top.groupby(gids).sum()
    tied = tops[tops > 1].index
    answer: dict[str, Any] = {
        "groups": groups,
        "groups_with_one_most_complete_row": int((tops == 1).sum()),
        "groups_with_a_tie": int(len(tied)),
        "rows_the_rule_would_drop": int(len(part) - groups),
    }
    if date_column:
        has, value = _date_parts(part, date_column)
        frame_t = pd.DataFrame({"gid": gids, "top": top, "has": has,
                                "date": value})
        tied_rows = frame_t[frame_t["top"] & frame_t["gid"].isin(tied)]
        with_date = tied_rows[tied_rows["has"] == 1]
        latest = with_date.groupby("gid")["date"].max()
        at_latest = with_date[with_date["date"]
                              == with_date["gid"].map(latest)]
        winners = at_latest.groupby("gid").size()
        broken = int((winners == 1).sum())
        answer["date_column"] = {
            "column": date_column,
            "tied_groups_the_later_date_breaks": broken,
            "tied_groups_still_tied": int(len(tied)) - broken,
            "groups_where_it_varies": varies_in(part, gids, date_column,
                                                missing_is_a_value=False),
        }
    return answer


def apply_rules(frame, key: list[str], rules: list[dict]) -> dict[str, Any]:
    """Apply the rules to a copy of the frame, in memory, in order.

    Each rule is already checked (``DuplicateSession.check_rules``) and
    carries its own fields: ``columns`` for add_to_key; ``missing``,
    ``date_column`` and ``panel_columns`` for keep_most_complete. Returns
    ``{"frame", "key", "steps", "before", "after", "refused"}``. ``steps``
    gives, per rule, the rows before, the rows it drops, the rows after
    and the duplicate rows the key still has then. ``refused`` is the
    measured reason a rule cannot hold, or "". Nothing is written: the
    frame stays in memory, and Stata applies the same rules to the file.
    """
    work = frame.copy()
    work[_ROW] = range(len(work))
    key_now = [str(c) for c in key]
    before = measure(work, key_now)
    steps: list[dict[str, Any]] = []
    for number, rule in enumerate(rules, 1):
        name = rule.get("rule")
        rows_before = int(len(work))
        if name == DROP_EXACT:
            work = work[~exact_copies(work)]
        elif name == ADD_TO_KEY:
            key_now += [c for c in rule.get("columns") or []
                        if c not in key_now]
        elif name == KEEP_MOST_COMPLETE:
            part, gids = _in_groups(work, key_now)
            varying = [c for c in rule.get("panel_columns") or []
                       if varies_in(part, gids, c,
                                    missing_is_a_value=False)]
            if varying:
                counts = {c: varies_in(part, gids, c,
                                       missing_is_a_value=False)
                          for c in varying}
                return {"frame": None, "key": key_now, "steps": steps,
                        "before": before, "after": None,
                        "refused": (
                            "keep_most_complete is refused: "
                            + "; ".join(f"{c} varies in {n} of "
                                        f"{int(gids.nunique())} group(s)"
                                        for c, n in counts.items())
                            + ". A visit, round or period column that "
                              "varies inside the groups is the measured "
                              "sign of a rotation panel or of repeated "
                              "visits, so no row is dropped. Use "
                              "add_to_key with that column.")}
            work = _keep_most_complete(work, key_now,
                                       rule.get("missing") or {},
                                       str(rule.get("date_column") or ""))
        elif name == ADD_SEQUENCE:
            if DUP_SEQ in work.columns:
                return {"frame": None, "key": key_now, "steps": steps,
                        "before": before, "after": None,
                        "refused": (f"add_sequence is refused: the dataset "
                                    f"already holds a column named "
                                    f"{DUP_SEQ}")}
            work = work.sort_values(_ROW, kind="mergesort")
            ids, _ = _group_ids(work, key_now)
            work[DUP_SEQ] = (work.groupby(ids, sort=False).cumcount()
                             + 1).astype("int64")
            key_now.append(DUP_SEQ)
        else:
            return {"frame": None, "key": key_now, "steps": steps,
                    "before": before, "after": None,
                    "refused": f"{name!r} is not one of the rules "
                               + ", ".join(RULES)}
        found = measure(work, key_now)
        steps.append({"number": number, "rule": name,
                      "rows_before": rows_before,
                      "rows_dropped": rows_before - int(len(work)),
                      "rows_after": int(len(work)),
                      "duplicates_left": found["duplicates"],
                      "key": list(key_now)})
    work = (work.sort_values(_ROW, kind="mergesort").drop(columns=[_ROW])
            .reset_index(drop=True))
    return {"frame": work, "key": key_now, "steps": steps, "before": before,
            "after": measure(work, key_now), "refused": ""}


def _keep_most_complete(work, key: list[str], spec: dict, date_column: str):
    """Keep, in each group, the row with the most non-missing values.

    The order is the one the do-file gives Stata: the count, then whether
    the date is there, then the date, then the file row; the last row of
    each group stays. A row with no date never wins the tie over a row
    with one.
    """
    import pandas as pd  # noqa: PLC0415

    counts = nonmissing_counts(work, spec)
    has, value = _date_parts(work, date_column)
    ids, _ = _group_ids(work, key)
    order = pd.DataFrame({"gid": ids, "count": counts, "has": has,
                          "date": value, "row": work[_ROW]},
                         index=work.index)
    ranked = order.sort_values(["gid", "count", "has", "date", "row"],
                               kind="mergesort")
    kept = ranked.groupby("gid", sort=False).tail(1).index
    return work.loc[kept].sort_values(_ROW, kind="mergesort")


# ---------------------------------------------------------------------------
# the data after the rules
# ---------------------------------------------------------------------------


def resolved_frame(frame, entry: dict):
    """The frame after one dataset's accepted rules, in memory."""
    if int(entry.get("schema_version") or 0) >= 2 \
            and entry.get("bucket_resolution"):
        return duplicate_buckets.apply(frame, entry["bucket_resolution"])
    return apply_rules(frame, list(entry.get("key") or []),
                       list(entry.get("rules") or []))["frame"]


class ResolvedReader:
    """A DatasetReader whose frames are the data after the duplicate rules.

    The joins, the plan and the prep chat measure what Stata will merge:
    each dataset after its rules. A dataset with no rules reads as it is.
    ``entries`` is {dataset: the accepted resolution}, as ``plan_entry``
    gives it. The frames stay in memory; nothing is written.
    """

    def __init__(self, base, entries: dict[str, dict] | None = None) -> None:
        self.base = base
        self.entries = {str(name): dict(entry)
                        for name, entry in (entries or {}).items()
                        if entry and entry.get("rules")}
        self._frames: dict[str, Any] = {}
        self._profiles: dict[tuple[str, str], dict] = {}

    @property
    def stata_dir(self):
        return getattr(self.base, "stata_dir", None)

    def rules_of(self, name: str) -> dict | None:
        return self.entries.get(str(name))

    def names(self) -> list[str]:
        return self.base.names()

    def path(self, name: str):
        return self.base.path(name)

    def frame(self, name: str):
        entry = self.entries.get(name)
        if entry is None:
            return self.base.frame(name)
        if name not in self._frames:
            found = resolved_frame(self.base.frame(name), entry)
            self._frames[name] = (found if found is not None
                                  else self.base.frame(name))
        return self._frames[name]

    def columns(self, name: str) -> list[tuple[str, str]]:
        pairs = list(self.base.columns(name))
        if name in self.entries and DUP_SEQ in self.frame(name).columns \
                and DUP_SEQ not in {column for column, _ in pairs}:
            pairs.append((DUP_SEQ, DUP_SEQ_LABEL))
        return pairs

    def labels(self, name: str) -> dict[str, str]:
        return dict(self.columns(name))

    def value_labels(self, name: str) -> dict[str, dict]:
        return self.base.value_labels(name)

    def storage_type(self, name: str, column: str) -> str:
        if name in self.entries and column == DUP_SEQ:
            return "long"
        return self.base.storage_type(name, column)

    def profile(self, name: str, column: str) -> dict[str, Any]:
        if name not in self.entries:
            return self.base.profile(name, column)
        if (name, column) not in self._profiles:
            self._profiles[(name, column)] = key_tools.column_profile(
                self.frame(name), column)
        return self._profiles[(name, column)]

    def forget(self, name: str) -> None:
        self._frames.pop(name, None)
        for pair in [pair for pair in self._profiles if pair[0] == name]:
            self._profiles.pop(pair, None)
        forget = getattr(self.base, "forget", None)
        if forget:
            forget(name)


# ---------------------------------------------------------------------------
# the session
# ---------------------------------------------------------------------------


SYSTEM = """You classify buckets of duplicate groups. Code has already
removed exact copies for measurement, compared the remaining rows pair by
pair, and grouped identical measured patterns into buckets. Work on one
dataset at a time.

Call build_duplicate_buckets first. Then call submit_bucket_ruling once for
each bucket. The allowed types are exact_copy, rotation_panel, same_person,
different_people, different_people_twins and unclear. Explain the measured
basis. Confidence is sure or unsure. For rotation_panel name the period,
visit or date columns that distinguish the records.

Use open_group only when aggregate evidence cannot decide a bucket. It can
show selected raw values, including names, because the person explicitly
accepted that privacy risk. Open no more than three groups from one bucket.
Never ask for unrelated columns. A mixed bucket should be unclear unless an
opened example supplies a sound bucket-level ruling.

Code chooses and enforces the action. It drops exact copies first; an unsure
same-person ruling cannot delete; different people, twins and unclear never
delete. When every bucket is ruled, code builds the unique technical storage
key. An unclear bucket stays yellow even when that storage key is unique."""


def _key_arg() -> dict:
    return {"type": "array", "items": {"type": "string"},
            "description": "the key whose duplicates to read; omit it for "
                           "the best key of the dataset"}


def _common(extra: dict | None = None, required=("dataset", "reason")
            ) -> dict:
    properties = {
        "dataset": {"type": "string", "description": "the dataset file name"},
        "key": _key_arg(),
        "drop_exact_first": {"type": "boolean",
                             "description": "measure the groups that remain "
                                            "after drop_exact"},
        "reason": {"type": "string",
                   "description": "one line: what you want to learn"},
    }
    properties.update(extra or {})
    return {"type": "object", "properties": properties,
            "required": list(required)}


_COLUMNS = {"type": "array", "items": {"type": "string"}}

TOOL_SCHEMAS = [
    {"name": "build_duplicate_buckets",
     "description": ("Measure every duplicate group locally, remove exact "
                     "copies for comparison, and show the value-free bucket "
                     "inventory and proposed evidence-column roles."),
     "input_schema": {"type": "object", "properties": {
         "dataset": {"type": "string"}}, "required": ["dataset"]}},
    {"name": "open_group",
     "description": ("Open one exceptional group from a bucket. This is the "
                     "only tool that returns selected raw values and can "
                     "return names. Use only when bucket evidence is "
                     "insufficient."),
     "input_schema": {"type": "object", "properties": {
         "dataset": {"type": "string"},
         "bucket_id": {"type": "string"},
         "group_token": {"type": "string"},
         "columns": dict(_COLUMNS, description="at most 12 necessary columns"),
         "reason": {"type": "string"}},
         "required": ["dataset", "bucket_id", "group_token", "columns", "reason"]}},
    {"name": "submit_bucket_ruling",
     "description": ("Classify one bucket. Code validates the ruling and "
                     "finalizes the dataset automatically after the last "
                     "bucket. Accepted rulings are saved immediately."),
     "input_schema": {"type": "object", "properties": {
         "dataset": {"type": "string"},
         "bucket_id": {"type": "string"},
         "type": {"type": "string", "enum": list(duplicate_buckets.TYPES)},
         "confidence": {"type": "string", "enum": ["sure", "unsure"]},
         "reason": {"type": "string"},
         "period_columns": dict(_COLUMNS, description=(
             "required for rotation_panel; columns that distinguish visits"))},
         "required": ["dataset", "bucket_id", "type", "confidence", "reason"]}},
    {"name": "duplicate_groups",
     "description": (
         "The duplicate groups of a key in one dataset: the number of "
         "groups, their sizes, the rows in them, and how many rows are "
         "exact copies of another row in every column. Counts only. One "
         "measurement."),
     "input_schema": _common()},
    {"name": "varying_columns",
     "description": (
         "Which columns vary inside the duplicate groups, and in how many "
         "groups each one varies, most first, at most 40. Counts only. One "
         "measurement."),
     "input_schema": _common()},
    {"name": "period_columns",
     "description": (
         "For the columns you name as the interview date, the visit, the "
         "round or the period: in how many groups each one varies, and in "
         "how many groups any of them varies. A column that varies in the "
         "groups is the sign of a rotation panel or of repeated visits. "
         "Counts only. One measurement."),
     "input_schema": _common({"columns": dict(_COLUMNS, description=(
         "the date, visit, round or period columns"))},
         ("dataset", "columns", "reason"))},
    {"name": "person_traits",
     "description": (
         "For the columns you name as person traits (age, sex, the "
         "household ID, the location): in how many groups each one agrees "
         "and differs, and in how many groups all agree (the same person) "
         "or one differs (different people). Counts only. One "
         "measurement."),
     "input_schema": _common({"columns": dict(_COLUMNS, description=(
         "the person trait columns"))}, ("dataset", "columns", "reason"))},
    {"name": "completeness",
     "description": (
         "The completeness of the rows in each group. Missing is a system "
         "missing value, a Stata extended missing value, empty or blank "
         "text, a text token you name, and a code whose value label you "
         "name. Returns in how many groups one row is the most complete "
         "and in how many a tie remains, and, for the date column you "
         "name, in how many tied groups the later date breaks the tie. It "
         "also counts the cells each token and code matches. Counts only. "
         "One measurement."),
     "input_schema": _common({
         "missing_tokens": dict(_COLUMNS, description=(
             'text values that mean missing, for example "NA", "N/A", '
             '"-"; compared trimmed and in capitals')),
         "missing_labels": dict(_COLUMNS, description=(
             "value-label texts that mean missing, for example \"Don't "
             "know\"; every code with that label counts as missing")),
         "missing_codes": {"type": "array", "items": {
             "type": "object", "properties": {
                 "column": {"type": "string"}, "code": {"type": "number"}},
             "required": ["column", "code"]},
             "description": "codes that mean missing, named directly"},
         "date_column": {"type": "string",
                         "description": "the interview date, for the "
                                        "tie-break"}})},
    {"name": "describe_dataset",
     "description": (
         "The header of one dataset, like Stata's describe: the names, the "
         "types, the variable labels and the value labels. No data value. "
         "Free: it counts no measurement."),
     "input_schema": {"type": "object", "properties": {
         "dataset": {"type": "string"}}, "required": ["dataset"]}},
    {"name": "value_shapes",
     "description": (
         "The shapes of the values of up to 10 columns: every letter is A "
         "and every digit is 9, with counts. No data value. Free: it counts "
         "no measurement."),
     "input_schema": {"type": "object", "properties": {
         "dataset": {"type": "string"},
         "columns": dict(_COLUMNS, description="up to 10 columns")},
         "required": ["dataset", "columns"]}},
    {"name": "submit_rules",
     "description": (
         "Submit the rules of one dataset, in the order they apply. Each "
         "rule is an object with rule: drop_exact; add_to_key with columns "
         "(and role: visit, period or interview); keep_most_complete with "
         "missing_tokens, missing_labels, missing_codes, date_column and "
         "panel_columns (the visit, round or period columns, or "
         "no_panel_column_reason when the dataset holds none); "
         "add_sequence. The code applies the rules in memory, measures the "
         "result, and accepts them only when no duplicate of the resolved "
         "key remains. The answer gives the counts before and after and "
         "the rows each rule drops."),
     "input_schema": {"type": "object", "properties": {
         "dataset": {"type": "string"},
         "rules": {"type": "array", "items": {"type": "object",
                                              "properties": {
                                                  "rule": {"type": "string",
                                                           "enum": list(RULES)}},
                                              "required": ["rule"]}},
         "nature": {"type": "string",
                    "description": "the nature of the duplicates, in a few "
                                   "words"},
         "reason": {"type": "string",
                    "description": "why, in one to three sentences"}},
         "required": ["dataset", "rules", "nature", "reason"]}},
]

TOOL_NAMES = tuple(schema["name"] for schema in TOOL_SCHEMAS)
# The tools that count one measurement of the share.
MEASURING = ("duplicate_groups", "varying_columns", "period_columns",
             "person_traits", "completeness")


def targets_of(records: list[dict]) -> list[str]:
    """The datasets whose key leaves duplicates, in the order given."""
    return [str(record.get("dataset")) for record in records or []
            if record.get("key") and int(record.get("duplicates") or 0) > 0]


class DuplicateSession:
    """One survey's duplicate step: the tools, the shares and the records.

    The session owns every rule the agent cannot be trusted with. It
    measures in memory and returns counts only, it counts the
    measurements against each share, and it applies a submitted rule set
    itself and accepts it only when no duplicate of the resolved key
    remains.
    """

    def __init__(self, reader, records: list[dict], *,
                 roles: dict | None = None, clock=time.monotonic,
                 persist_dir: Path | None = None,
                 previous_result: dict | None = None,
                 requests_per_dataset: int = REQUESTS_PER_DATASET,
                 measurements_per_dataset: int = MEASUREMENTS_PER_DATASET,
                 seconds_per_dataset: float = SECONDS_PER_DATASET,
                 turns_per_dataset: int = TURNS_PER_DATASET) -> None:
        self.reader = reader
        self.records = {str(record.get("dataset")): record
                        for record in records or []}
        self.targets = targets_of(records)
        self.roles = dict(roles or {})
        self.requests_per_dataset = int(requests_per_dataset)
        self.measurements_per_dataset = int(measurements_per_dataset)
        self.seconds_per_dataset = float(seconds_per_dataset)
        self.turns_per_dataset = int(turns_per_dataset)
        self._clock = clock
        self.started = clock()
        self.spend = {name: {"requests": 0, "measurements": 0,
                             "seconds": 0.0, "turns": 0, "stop": ""}
                      for name in self.targets}
        self.paths: dict[str, list[dict]] = {n: [] for n in self.targets}
        self.attempts: dict[str, list[dict]] = {n: [] for n in self.targets}
        self.accepted: dict[str, dict] = {}
        # The columns the agent named as a date, a visit, a round or a
        # period of each dataset. keep_most_complete reads them.
        self.named_periods: dict[str, list[str]] = {n: []
                                                    for n in self.targets}
        self.measurement_count = 0
        # Why the step did not run, when the caller that asks its question
        # says so: a flag, no model backend, or a no.
        self.skip_reason = ""
        self.focus = ""
        self._turn_clock: float | None = None
        self._turn_requests = 0
        self.requests_used = lambda: 0
        # The text columns of each dataset, read once from the file's own
        # storage types. Every place that asks whether a column holds
        # text reads this one answer.
        self._text: dict[str, list[str]] = {}
        self.bucket_scans: dict[str, dict] = {}
        self.persist_dir = Path(persist_dir) if persist_dir else None
        self.consecutive_refusals = 0
        self.stop_after_refusals = False
        self.migration: dict[str, dict] = {}
        if previous_result:
            self._migrate(previous_result)

    def _migrate(self, previous_result: dict) -> None:
        """Recertify safe v1 rules locally; leave risky rules for the model."""
        old = {str(item.get("dataset")): item
               for item in previous_result.get("datasets") or []}
        for dataset in self.targets:
            prior = old.get(dataset)
            if not prior or prior.get("status") != RESOLVED:
                continue
            names = [str(rule.get("rule")) for rule in prior.get("rules") or []]
            safe = set(names) <= {DROP_EXACT, ADD_TO_KEY} and bool(names)
            if not safe:
                self.migration[dataset] = {"status": "risky_rerun",
                                           "previous_rules": names}
                continue
            scan = duplicate_buckets.build(
                self.reader.frame(dataset), self.best_key(dataset),
                list(self.reader.columns(dataset)), dataset)
            source = Path(self.reader.path(dataset))
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            scan["source_sha256"] = digest
            scan["source_size"] = source.stat().st_size
            add = next((rule for rule in prior.get("rules") or []
                        if rule.get("rule") == ADD_TO_KEY), None)
            try:
                if add:
                    for bucket in scan["buckets"]:
                        duplicate_buckets.rule_bucket(
                            self.reader.frame(dataset), scan,
                            bucket["bucket_id"], "rotation_panel", "sure",
                            "Recertified from the previous documented period rule.",
                            list(add.get("columns") or []))
                elif scan["buckets"]:
                    raise ValueError("rows remain after exact copies")
                duplicate_buckets.finalize(self.reader.frame(dataset), scan)
            except (ValueError, AssertionError):
                self.migration[dataset] = {"status": "risky_rerun",
                                           "previous_rules": names}
                continue
            self.bucket_scans[dataset] = scan
            self.accepted[dataset] = {"bucket_scan": scan}
            self.migration[dataset] = {"status": "recertified_locally",
                                       "previous_rules": names}

    def _scan(self, dataset: str) -> dict:
        """Build and bind one local scan, hashing the source only once."""
        if dataset in self.bucket_scans:
            return self.bucket_scans[dataset]
        scan = duplicate_buckets.build(
            self.reader.frame(dataset), self.best_key(dataset),
            list(self.reader.columns(dataset)), dataset)
        source = Path(self.reader.path(dataset))
        digest = hashlib.sha256()
        with source.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        scan["source_sha256"] = digest.hexdigest()
        scan["source_size"] = source.stat().st_size
        self.bucket_scans[dataset] = scan
        return scan

    def prepare_local_scans(self) -> None:
        """Measure before consent and finish exact-copy-only inputs locally."""
        for dataset in self.targets:
            if self.done(dataset):
                continue
            scan = self._scan(dataset)
            if scan["buckets"]:
                continue
            duplicate_buckets.finalize(self.reader.frame(dataset), scan)
            self.accepted[dataset] = {"bucket_scan": scan}
        if self.accepted:
            self._checkpoint()

    def _checkpoint(self) -> None:
        """Persist accepted bucket rulings before another paid request."""
        if self.persist_dir is None:
            return
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        path = self.persist_dir / JSON_NAME
        temporary = path.with_suffix(".json.tmp")
        datasets = []
        for name in self.targets:
            record = self.record_for(name)
            scan = self.bucket_scans.get(name)
            # A valid ruling belongs on disk immediately, even while other
            # buckets in the dataset are still open. record_for becomes a
            # resolved record only after finalize(), so preserve the partial
            # value-free scan explicitly during that interval.
            if scan is not None and "bucket_resolution" not in record:
                record["schema_version"] = duplicate_buckets.SCHEMA_VERSION
                record["bucket_resolution"] = scan
            datasets.append(record)
        payload = {"schema_version": duplicate_buckets.SCHEMA_VERSION,
                   "status": "in_progress", "datasets": datasets}
        temporary.write_text(json.dumps(payload, indent=2, default=str),
                             encoding="utf-8")
        temporary.replace(path)

    def should_stop(self) -> bool:
        if self.stop_after_refusals:
            return True
        if self.focus:
            return int(self._spent(self.focus).get("requests", 0)) \
                >= self.requests_per_dataset
        return False

    def _refusal(self) -> None:
        self.consecutive_refusals += 1
        if self.consecutive_refusals >= 3:
            self.stop_after_refusals = True

    def _progressed(self) -> None:
        self.consecutive_refusals = 0

    def text_columns(self, dataset: str) -> list[str]:
        """The columns of one dataset that hold text, by storage type."""
        name = str(dataset)
        if name not in self._text:
            self._text[name] = text_columns(self.reader, name)
        return self._text[name]

    # -- the shares --------------------------------------------------------

    def begin_turn(self, dataset: str) -> None:
        self.focus = dataset
        self._turn_clock = self._clock()
        self._turn_requests = int(self.requests_used() or 0)

    def end_turn(self) -> None:
        name = self.focus
        if name in self.spend and self._turn_clock is not None:
            spent = self.spend[name]
            spent["requests"] += max(0, int(self.requests_used() or 0)
                                     - self._turn_requests)
            spent["seconds"] += max(0.0, self._clock() - self._turn_clock)
            spent["turns"] += 1
        self._turn_clock = None

    def _spent(self, dataset: str) -> dict:
        spent = dict(self.spend.get(dataset) or {})
        if dataset == self.focus and self._turn_clock is not None:
            spent["requests"] = spent.get("requests", 0) + max(
                0, int(self.requests_used() or 0) - self._turn_requests)
            spent["seconds"] = spent.get("seconds", 0.0) + max(
                0.0, self._clock() - self._turn_clock)
        return spent

    def share_spent(self, dataset: str) -> str:
        spent = self._spent(dataset)
        if spent.get("measurements", 0) >= self.measurements_per_dataset:
            return (f"its share of {self.measurements_per_dataset} "
                    "measurements is spent")
        if spent.get("requests", 0) >= self.requests_per_dataset:
            return (f"its share of {self.requests_per_dataset} model "
                    "requests is spent")
        if spent.get("seconds", 0.0) >= self.seconds_per_dataset:
            return (f"its share of {int(self.seconds_per_dataset)} seconds "
                    "is spent")
        if spent.get("turns", 0) >= self.turns_per_dataset:
            return f"its share of {self.turns_per_dataset} turns is spent"
        return ""

    def share_left(self, dataset: str) -> str:
        spent = self._spent(dataset)
        return (f"{max(0, self.requests_per_dataset - int(spent.get('requests', 0)))}"
                " model request(s), "
                f"{max(0, self.measurements_per_dataset - int(spent.get('measurements', 0)))}"
                " measurement(s)")

    def done(self, dataset: str) -> bool:
        return dataset in self.accepted

    def progress(self) -> tuple:
        return (self.measurement_count, len(self.accepted),
                sum(len(a) for a in self.attempts.values()))

    # -- the guards --------------------------------------------------------

    def _check_dataset(self, name: str) -> str:
        if name not in self.targets:
            return (f"{name!r} is not a dataset of this step. The datasets "
                    "whose best key leaves duplicates are: "
                    + (", ".join(self.targets) or "none") + ".")
        return ""

    def best_key(self, dataset: str) -> list[str]:
        return [str(c) for c in
                (self.records.get(dataset) or {}).get("key") or []]

    def _frame(self, dataset: str, drop_exact_first: bool = False):
        frame = self.reader.frame(dataset)
        if drop_exact_first:
            frame = frame[~exact_copies(frame)]
        return frame

    def _columns_problem(self, dataset: str, columns) -> str:
        present = {name for name, _ in self.reader.columns(dataset)}
        names = [str(c) for c in columns or []]
        gone = [c for c in names if c not in present]
        if not names:
            return "name at least one column"
        if gone:
            return (f"{dataset} has no column named " + ", ".join(gone))
        return ""

    def _key(self, dataset: str, key) -> tuple[list[str], str]:
        names = [str(c) for c in key or []] or self.best_key(dataset)
        return names, self._columns_problem(dataset, names)

    def _measure_note(self, dataset: str) -> str:
        """Why no more measuring is allowed on the dataset, or ""."""
        spent = self._spent(dataset)
        if spent.get("measurements", 0) >= self.measurements_per_dataset:
            return (f"The share of {dataset} is spent: its "
                    f"{self.measurements_per_dataset} measurements are "
                    "used. Submit the rules you have with submit_rules.")
        return ""

    def _step(self, dataset: str, tool: str, columns, reason: str,
              outcome: str) -> None:
        path = self.paths.setdefault(dataset, [])
        path.append({"step": len(path) + 1, "tool": tool,
                     "columns": [str(c) for c in columns or []],
                     "reason": _one_line(reason, 200) or NO_REASON,
                     "outcome": _one_line(outcome, 600)})

    def _counted(self, dataset: str) -> None:
        self.measurement_count += 1
        self.spend[dataset]["measurements"] += 1

    # -- the tools ---------------------------------------------------------

    def _measuring(self, tool: str, dataset: str, key, reason: str,
                   columns=None, need_columns: bool = False):
        """(the key, the problem) before a counting tool runs."""
        problem = self._check_dataset(dataset)
        if problem:
            return None, problem
        key, problem = self._key(dataset, key)
        if not problem and need_columns:
            problem = self._columns_problem(dataset, columns)
        if problem:
            answer = f"{tool} refused: {problem}."
            self._step(dataset, tool, columns or key, reason,
                       "refused: " + _first_line(answer))
            return None, answer
        stop = self._measure_note(dataset)
        if stop:
            self._step(dataset, tool, columns or key, reason,
                       "refused: " + _first_line(stop))
            return None, stop
        self._counted(dataset)
        return key, ""

    def duplicate_groups(self, dataset: str, key=None, reason: str = "",
                         drop_exact_first: bool = False) -> str:
        key, problem = self._measuring("duplicate_groups", dataset, key,
                                       reason)
        if problem:
            return problem
        found = group_summary(self._frame(dataset, drop_exact_first), key)
        answer = {"dataset": dataset, "key": key,
                  "after_drop_exact": bool(drop_exact_first), **found,
                  "measurements_left": self.measurements_left(dataset)}
        self._step(dataset, "duplicate_groups", key, reason,
                   f"{found['duplicate_rows']} duplicate row(s) in "
                   f"{found['groups']} group(s) of {found['rows']} row(s); "
                   f"{found['exact_copies']} row(s) are exact copies; "
                   f"{found['groups_with_other_differences']} group(s) hold "
                   "rows that differ")
        return json.dumps(answer, indent=2)

    def varying_columns(self, dataset: str, key=None, reason: str = "",
                        drop_exact_first: bool = False) -> str:
        key, problem = self._measuring("varying_columns", dataset, key,
                                       reason)
        if problem:
            return problem
        frame = self._frame(dataset, drop_exact_first)
        labels = dict(self.reader.columns(dataset))
        found = varying_columns(frame, key)
        _, gids = _in_groups(frame, key)
        shown = [{"column": name, "label": _one_line(labels.get(name), 80),
                  "groups_where_it_varies": count}
                 for name, count in found if count][:MAX_VARYING_SHOWN]
        varying = sum(1 for _, count in found if count)
        answer = {"dataset": dataset, "key": key,
                  "after_drop_exact": bool(drop_exact_first),
                  "groups": int(gids.nunique()) if len(gids) else 0,
                  "columns": shown,
                  "columns_that_vary": varying,
                  "columns_not_shown": max(0, varying - len(shown)),
                  "columns_constant_in_every_group": len(found) - varying,
                  "measurements_left": self.measurements_left(dataset)}
        self._step(dataset, "varying_columns", key, reason,
                   f"{varying} column(s) vary inside the groups, "
                   f"{len(found) - varying} are constant in every group")
        return json.dumps(answer, indent=2)

    def period_columns(self, dataset: str, columns=None, key=None,
                       reason: str = "", drop_exact_first: bool = False
                       ) -> str:
        key, problem = self._measuring("period_columns", dataset, key,
                                       reason, columns, need_columns=True)
        if problem:
            return problem
        names = [str(c) for c in columns]
        for name in names:
            if name not in self.named_periods[dataset]:
                self.named_periods[dataset].append(name)
        frame = self._frame(dataset, drop_exact_first)
        part, gids = _in_groups(frame, key)
        groups = int(gids.nunique()) if len(gids) else 0
        rows = []
        any_varies = None
        for name in names:
            series = part[name]
            gone = _missing_cells(series)
            kept = series.where(~gone)
            varies = kept.groupby(gids).nunique(dropna=True) > 1
            rows.append({"column": name,
                         "groups_where_it_varies": int(varies.sum()),
                         "groups_where_it_is_constant":
                             groups - int(varies.sum()),
                         "groups_with_a_missing_value":
                             int(gone.groupby(gids).any().sum())})
            any_varies = varies if any_varies is None else (any_varies
                                                            | varies)
        count = int(any_varies.sum()) if any_varies is not None else 0
        answer = {"dataset": dataset, "key": key,
                  "after_drop_exact": bool(drop_exact_first),
                  "groups": groups, "columns": rows,
                  "groups_where_any_of_them_varies": count,
                  "reading": (f"They vary in {count} of {groups} group(s). "
                              "A column that varies inside the groups is "
                              "the sign of a rotation panel or of repeated "
                              "visits." if count else
                              f"They vary in none of the {groups} "
                              "group(s)."),
                  "measurements_left": self.measurements_left(dataset)}
        self._step(dataset, "period_columns", names, reason,
                   f"they vary in {count} of {groups} group(s)")
        return json.dumps(answer, indent=2)

    def person_traits(self, dataset: str, columns=None, key=None,
                      reason: str = "", drop_exact_first: bool = False
                      ) -> str:
        key, problem = self._measuring("person_traits", dataset, key, reason,
                                       columns, need_columns=True)
        if problem:
            return problem
        names = [str(c) for c in columns]
        found = agreement(self._frame(dataset, drop_exact_first), key,
                          names)
        answer = {"dataset": dataset, "key": key,
                  "after_drop_exact": bool(drop_exact_first), **found,
                  "measurements_left": self.measurements_left(dataset)}
        self._step(dataset, "person_traits", names, reason,
                   f"all agree in "
                   f"{found['groups_where_every_named_column_agrees']} and "
                   f"one differs in "
                   f"{found['groups_where_a_named_column_differs']} of "
                   f"{found['groups']} group(s)")
        return json.dumps(answer, indent=2)

    def completeness(self, dataset: str, key=None, reason: str = "",
                     drop_exact_first: bool = False, missing_tokens=None,
                     missing_labels=None, missing_codes=None,
                     date_column: str = "") -> str:
        key, problem = self._measuring("completeness", dataset, key, reason)
        if problem:
            return problem
        frame = self._frame(dataset, drop_exact_first)
        spec, problems, described = read_missing(
            frame, self.reader.value_labels(dataset), missing_tokens,
            missing_labels, missing_codes, self.text_columns(dataset))
        date_column = str(date_column or "")
        if date_column:
            date_problem = self._date_problem(dataset, date_column)
            if date_problem:
                problems.append(date_problem)
                date_column = ""
        found = completeness(frame, key, spec, date_column)
        answer = {"dataset": dataset, "key": key,
                  "after_drop_exact": bool(drop_exact_first),
                  "missing_tokens": spec["tokens"],
                  "token_cells": token_cells(frame, spec),
                  "missing_labels": described,
                  "missing_code_cells": code_cells(frame, spec),
                  **found,
                  **({"not_read": problems} if problems else {}),
                  "measurements_left": self.measurements_left(dataset)}
        self._step(dataset, "completeness", key, reason,
                   f"one row is the most complete in "
                   f"{found['groups_with_one_most_complete_row']} and a tie "
                   f"remains in {found['groups_with_a_tie']} of "
                   f"{found['groups']} group(s)"
                   + (f"; the later date breaks "
                      f"{found['date_column']['tied_groups_the_later_date_breaks']}"
                      " tie(s)" if found.get("date_column") else ""))
        return json.dumps(answer, indent=2)

    def _date_problem(self, dataset: str, column: str) -> str:
        present = {name for name, _ in self.reader.columns(dataset)}
        if column not in present:
            return f"{dataset} has no column named {column}"
        if column in set(self.text_columns(dataset)):
            return (f"the date column {column} holds text, so the later "
                    "value cannot be read as the later date; name a date "
                    "held as a number")
        return ""

    def describe_dataset(self, dataset: str) -> str:
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        survey_tools = _survey_tools()
        try:
            text = survey_tools._describe_stat_file(
                Path(self.reader.path(dataset)), dataset, ".dta")
        except Exception as exc:  # noqa: BLE001 - a reader message can quote data
            return f"could not describe {dataset}: {type(exc).__name__}."
        self._step(dataset, "describe_dataset", [], "read the header",
                   "the header was read")
        return text[:MAX_ANSWER_CHARS]

    def value_shapes(self, dataset: str, columns=None) -> str:
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        survey_tools = _survey_tools()
        wanted = [str(c) for c in columns or []]
        problem = self._columns_problem(dataset, wanted)
        if problem:
            return f"value_shapes refused: {problem}."
        if len(wanted) > survey_tools.SHAPES_MAX_COLUMNS:
            return (f"value_shapes takes at most "
                    f"{survey_tools.SHAPES_MAX_COLUMNS} columns in one call.")
        try:
            names, kinds, frame, extended = survey_tools._shape_frame(
                Path(self.reader.path(dataset)), ".dta", wanted)
        except Exception as exc:  # noqa: BLE001 - a reader message can quote data
            return f"could not read {dataset}: {type(exc).__name__}."
        lines = [f"value_shapes: {dataset}, {len(frame):,} rows. No data "
                 "value is shown: a letter of any script is A, a digit is "
                 "9, and a shape seen in fewer than "
                 f"{survey_tools.SHAPES_MIN_ROWS} rows is pooled."]
        for name in names:
            lines.append("")
            lines += survey_tools._column_shapes(name, frame[name],
                                                 kinds[name],
                                                 extended.get(name, {}))
        self._step(dataset, "value_shapes", wanted, "read the shapes",
                   "the shapes were read")
        return "\n".join(lines)[:MAX_ANSWER_CHARS]

    def measurements_left(self, dataset: str) -> int:
        return max(0, self.measurements_per_dataset
                   - int(self._spent(dataset).get("measurements", 0)))

    # -- bucket workflow -------------------------------------------------

    def build_duplicate_buckets(self, dataset: str) -> str:
        problem = self._check_dataset(dataset)
        if problem:
            self._refusal()
            return problem
        if dataset not in self.bucket_scans:
            try:
                self._scan(dataset)
            except ValueError as exc:
                self._refusal()
                return f"build_duplicate_buckets refused: {exc}."
            self._step(dataset, "build_duplicate_buckets", [],
                       "measure every duplicate group",
                       f"{len(self.bucket_scans[dataset]['buckets'])} bucket(s)")
            self._progressed()
            if not self.bucket_scans[dataset]["buckets"]:
                duplicate_buckets.finalize(self.reader.frame(dataset),
                                           self.bucket_scans[dataset])
                self.accepted[dataset] = {
                    "bucket_scan": self.bucket_scans[dataset]}
                self._checkpoint()
        return json.dumps(duplicate_buckets.public_inventory(
            self.bucket_scans[dataset]), indent=2, default=str)

    def open_group(self, dataset: str, bucket_id: str, group_token: str,
                   columns, reason: str) -> str:
        problem = self._check_dataset(dataset)
        if problem:
            self._refusal()
            return problem
        if dataset not in self.bucket_scans:
            self._refusal()
            return "Call build_duplicate_buckets for this dataset first."
        scan = self.bucket_scans[dataset]
        bucket = next((item for item in scan["buckets"]
                       if item["bucket_id"] == bucket_id), None)
        if bucket is None or group_token not in bucket["group_tokens"]:
            self._refusal()
            return "open_group refused: that group is not in that bucket."
        opened_here = [token for token in scan.get("opened_groups", [])
                       if token in bucket["group_tokens"]]
        if group_token not in opened_here and len(opened_here) >= 3:
            self._refusal()
            return "open_group refused: this bucket's limit of 3 groups is spent."
        try:
            answer = duplicate_buckets.open_group(
                self.reader.frame(dataset), scan, group_token,
                [str(column) for column in columns or []])
        except ValueError as exc:
            self._refusal()
            return f"open_group refused: {exc}."
        self._step(dataset, "open_group", list(columns or []), reason,
                   f"opened {group_token}")
        self._progressed()
        return json.dumps(answer, indent=2, default=str)

    def submit_bucket_ruling(self, dataset: str, bucket_id: str,
                             kind: str, confidence: str, reason: str,
                             period_columns=None) -> str:
        problem = self._check_dataset(dataset)
        if problem:
            self._refusal()
            return problem
        if dataset not in self.bucket_scans:
            self._refusal()
            return "Call build_duplicate_buckets for this dataset first."
        scan = self.bucket_scans[dataset]
        try:
            ruling = duplicate_buckets.rule_bucket(
                self.reader.frame(dataset), scan, bucket_id, kind,
                confidence, reason, list(period_columns or []))
        except ValueError as exc:
            self._step(dataset, "submit_bucket_ruling", [], reason,
                       "refused: " + str(exc))
            self._refusal()
            return f"submit_bucket_ruling refused: {exc}."
        self._step(dataset, "submit_bucket_ruling", ruling.get("period_columns"),
                   reason, f"accepted {bucket_id} as {ruling['type']}")
        self._progressed()
        open_ids = [item["bucket_id"] for item in scan["buckets"]
                    if not item.get("ruling")]
        if open_ids:
            self._checkpoint()
            return (f"accepted {bucket_id} as {ruling['type']} "
                    f"({confidence}). Still open: {', '.join(open_ids)}.")
        try:
            duplicate_buckets.finalize(self.reader.frame(dataset), scan)
        except (ValueError, AssertionError) as exc:
            self._refusal()
            return f"the bucket set could not be finalized: {exc}."
        unclear = sum(item["ruling"]["type"] == "unclear"
                      for item in scan["buckets"])
        self.accepted[dataset] = {"bucket_scan": scan}
        self._checkpoint()
        return (f"accepted {bucket_id} as {ruling['type']}. The technical "
                f"storage key is unique after {scan['rows_dropped']} row "
                f"removal(s); {unclear} bucket(s) remain unclear. "
                + self.open_tail())

    # -- the rules ---------------------------------------------------------

    def check_rules(self, dataset: str, rules) -> tuple[list[dict], str]:
        """(the rules as the code applies them, the refusal).

        Each rule is read and checked before anything is applied: a known
        name, each rule once, the columns there, the block on fractional
        values for a column add_to_key adds, the missing tokens and
        labels, a date held as a number, and the panel columns of
        keep_most_complete. The rules keep the order the agent gave.
        """
        if not isinstance(rules, list) or not rules:
            return [], "submit_rules needs at least one rule, in a list"
        present = [name for name, _ in self.reader.columns(dataset)]
        frame = self.reader.frame(dataset)
        seen: set[str] = set()
        out: list[dict] = []
        for number, item in enumerate(rules, 1):
            if isinstance(item, str):
                item = {"rule": item}
            if not isinstance(item, dict):
                return [], f"rule {number} is not an object with a rule"
            name = str(item.get("rule") or "")
            if name not in RULES:
                return [], (f"rule {number}, {name!r}, is not one of "
                            + ", ".join(RULES))
            if name in seen:
                return [], f"the rule {name} is given twice"
            seen.add(name)
            if name in (DROP_EXACT, ADD_SEQUENCE):
                if name == ADD_SEQUENCE and DUP_SEQ in present:
                    return [], (f"add_sequence is refused: {dataset} "
                                f"already holds a column named {DUP_SEQ}")
                out.append({"rule": name})
                continue
            if name == ADD_TO_KEY:
                columns = [str(c) for c in item.get("columns") or []]
                problem = self._columns_problem(dataset, columns)
                if problem:
                    return [], f"add_to_key is refused: {problem}"
                inside = [c for c in columns if c in self.best_key(dataset)]
                if inside:
                    return [], ("add_to_key is refused: "
                                + ", ".join(inside) + " is in the key "
                                "already")
                for column in columns:
                    found = key_tools.decide_column(
                        self.reader, dataset, column, key_columns.PRIMARY_KEY,
                        self.roles.get(dataset, key_columns.OBSERVATIONAL))
                    if not found.allowed:
                        return [], (f"add_to_key is refused: {column} is "
                                    f"never a key column: {found.reason}")
                role = str(item.get("role") or key_columns.VISIT).lower()
                if role not in ADDED_ROLES:
                    role = key_columns.VISIT
                out.append({"rule": name, "columns": columns, "role": role})
                continue
            # keep_most_complete
            spec, problems, described = read_missing(
                frame, self.reader.value_labels(dataset),
                item.get("missing_tokens"), item.get("missing_labels"),
                item.get("missing_codes"), self.text_columns(dataset))
            if problems:
                return [], ("keep_most_complete is refused: "
                            + "; ".join(problems))
            date_column = str(item.get("date_column") or "")
            if date_column:
                problem = self._date_problem(dataset, date_column)
                if problem:
                    return [], f"keep_most_complete is refused: {problem}"
            panel = [str(c) for c in item.get("panel_columns") or []]
            problem = self._columns_problem(dataset, panel) if panel else ""
            if problem:
                return [], f"keep_most_complete is refused: {problem}"
            named = [c for c in panel + self.named_periods.get(dataset, [])
                     if c != date_column]
            named = list(dict.fromkeys(named))
            why_none = _one_line(item.get("no_panel_column_reason"), 200)
            if not named and not why_none:
                return [], (
                    "keep_most_complete is refused: no visit, round or "
                    "period column was named, so a rotation panel is not "
                    "ruled out. Name them in panel_columns, or measure them "
                    "with period_columns first. When the dataset holds none, "
                    "say why in no_panel_column_reason.")
            out.append({"rule": name, "missing": spec,
                        "missing_labels": described,
                        "date_column": date_column, "panel_columns": named,
                        **({"no_panel_column_reason": why_none}
                           if why_none and not named else {})})
        return out, ""

    def submit_rules(self, dataset: str, rules=None, nature: str = "",
                     reason: str = "") -> str:
        problem = self._check_dataset(dataset)
        if problem:
            return problem
        nature = _one_line(nature, MAX_NATURE)
        said = _one_line(reason) or NO_REASON
        checked, refusal = self.check_rules(dataset, rules)
        names = [str((r if isinstance(r, dict) else {"rule": r}).get("rule"))
                 for r in rules or []] if isinstance(rules, list) else []
        if refusal:
            return self._refused(dataset, names, nature, said,
                                 f"submit_rules refused the rules of "
                                 f"{dataset}: {refusal}.")
        key = self.best_key(dataset)
        found = apply_rules(self.reader.frame(dataset), key, checked)
        if found["refused"]:
            return self._refused(dataset, names, nature, said,
                                 f"submit_rules refused the rules of "
                                 f"{dataset}: {found['refused']}",
                                 found)
        after = found["after"]
        counts = rule_counts_sentence(found)
        if after["duplicates"]:
            return self._refused(
                dataset, names, nature, said,
                f"submit_rules refused the rules of {dataset}: the resolved "
                f"key {' '.join(found['key'])} still repeats in "
                f"{after['duplicates']} row(s) of {after['groups']} "
                f"group(s). {counts} Reason again about the nature of the "
                "rows that remain, and submit another rule set.", found)
        self.accepted[dataset] = {
            "rules": checked, "nature": nature or "not named",
            "reason": said, "found": found}
        self._step(dataset, "submit_rules", names, said,
                   f"accepted: {counts}")
        return (f"accepted the rules of {dataset}: "
                + ", ".join(names) + f". {counts} The resolved key is "
                f"{' '.join(found['key'])}, unique in {after['rows']} "
                "row(s). " + self.open_tail())

    def _refused(self, dataset: str, names, nature: str, reason: str,
                 answer: str, found: dict | None = None) -> str:
        self._step(dataset, "submit_rules", names, reason,
                   "refused: " + _first_line(answer))
        attempt = {"rules": list(names), "nature": nature, "reason": reason,
                   "refusal": _one_line(answer, 600)}
        if found and found.get("steps"):
            attempt["steps"] = [dict(step) for step in found["steps"]]
        self.attempts.setdefault(dataset, []).append(attempt)
        return answer

    def open_tail(self) -> str:
        still = [name for name in self.targets if not self.done(name)]
        return ("Still open: " + ", ".join(still) + "." if still
                else "Every dataset has its rules. Stop now.")

    # -- the dispatch ------------------------------------------------------

    def dispatch(self, name: str, args: dict) -> str:
        args = dict(args or {})
        dataset = str(args.get("dataset") or "")
        first = bool(args.get("drop_exact_first"))
        reason = str(args.get("reason") or "")
        try:
            if name == "build_duplicate_buckets":
                return self.build_duplicate_buckets(dataset)
            if name == "open_group":
                return self.open_group(dataset, str(args.get("bucket_id") or ""),
                                       str(args.get("group_token") or ""),
                                       args.get("columns"), reason)
            if name == "submit_bucket_ruling":
                return self.submit_bucket_ruling(
                    dataset, str(args.get("bucket_id") or ""),
                    str(args.get("type") or ""),
                    str(args.get("confidence") or ""), reason,
                    args.get("period_columns"))
            if name == "duplicate_groups":
                return self.duplicate_groups(dataset, args.get("key"), reason,
                                             first)
            if name == "varying_columns":
                return self.varying_columns(dataset, args.get("key"), reason,
                                            first)
            if name == "period_columns":
                return self.period_columns(dataset, args.get("columns"),
                                           args.get("key"), reason, first)
            if name == "person_traits":
                return self.person_traits(dataset, args.get("columns"),
                                          args.get("key"), reason, first)
            if name == "completeness":
                return self.completeness(
                    dataset, args.get("key"), reason, first,
                    args.get("missing_tokens"), args.get("missing_labels"),
                    args.get("missing_codes"),
                    str(args.get("date_column") or ""))
            if name == "describe_dataset":
                return self.describe_dataset(dataset)
            if name == "value_shapes":
                return self.value_shapes(dataset, args.get("columns")
                                         or ([args["column"]]
                                             if args.get("column") else []))
            if name == "submit_rules":
                return self.submit_rules(dataset, args.get("rules"),
                                         str(args.get("nature") or ""),
                                         reason)
            return f"unknown tool: {name}"
        except Exception as exc:  # noqa: BLE001 - surfaced, never a crash
            self._refusal()
            return f"tool {name} failed: {type(exc).__name__}"

    # -- the record --------------------------------------------------------

    def record_for(self, dataset: str, status: str = "") -> dict[str, Any]:
        """One dataset's outcome of the step. Names, counts and the model's
        words only."""
        base = self.records.get(dataset) or {}
        record: dict[str, Any] = {
            "dataset": dataset,
            "key": self.best_key(dataset),
            "rows": int(base.get("rows") or 0),
            "duplicates": int(base.get("duplicates") or 0),
            "duplicate_groups": int(base.get("duplicate_groups") or 0),
            "status": status or NOT_RESOLVED,
            "nature": "", "reason": "", "rules": [], "resolved_key": [],
            "steps": [], "rows_after": None, "duplicates_after": None,
            "columns": [],
            "attempts": [dict(a) for a in self.attempts.get(dataset) or []],
            "path": [dict(step) for step in self.paths.get(dataset) or []],
            "share": dict(self.spend.get(dataset) or {}),
            **({"migration": dict(self.migration[dataset])}
               if dataset in self.migration else {}),
        }
        accepted = self.accepted.get(dataset)
        if accepted and not status:
            if accepted.get("bucket_scan"):
                scan = accepted["bucket_scan"]
                rulings = [item["ruling"] for item in scan["buckets"]]
                unclear = sum(item["type"] == "unclear" for item in rulings)
                exact = int(scan.get("exact_copies") or 0)
                if rulings:
                    nature = "bucketed duplicate groups"
                    reason = (f"{len(rulings)} bucket(s) classified; "
                              f"{unclear} remain unclear")
                else:
                    nature = "exact copies certified by code"
                    reason = (f"{exact} exact-copy row(s) certified locally; "
                              "no model request was needed")
                record.update({
                    "schema_version": duplicate_buckets.SCHEMA_VERSION,
                    "status": RESOLVED,
                    "nature": nature,
                    "reason": reason,
                    "rules": [{"rule": "bucket_actions"}],
                    "resolved_key": list(scan.get("technical_key") or
                                         self.best_key(dataset)),
                    "steps": [{"number": 1, "rule": "bucket_actions",
                               "rows_before": len(self.reader.frame(dataset)),
                               "rows_dropped": scan["rows_dropped"],
                               "rows_after": scan["rows_after"],
                               "duplicates_left": 0,
                               "key": list(scan.get("technical_key") or
                                           self.best_key(dataset))}],
                    "rows_after": scan["rows_after"],
                    "duplicates_after": 0,
                    "storage_key_unique": True,
                    "identity_review_complete": scan["identity_review_complete"],
                    "provisional_pid": not scan["identity_review_complete"],
                    "bucket_resolution": scan,
                    "columns": [{"name": str(column),
                                 "text": str(column) in set(self.text_columns(dataset))}
                                for column in self.reader.frame(dataset).columns],
                })
                return record
            found = accepted["found"]
            frame = self.reader.frame(dataset)
            text = set(self.text_columns(dataset))
            record.update({
                "status": RESOLVED,
                "nature": accepted["nature"],
                "reason": accepted["reason"],
                "rules": [dict(rule) for rule in accepted["rules"]],
                "resolved_key": list(found["key"]),
                "steps": [dict(step) for step in found["steps"]],
                "rows_after": int(found["after"]["rows"]),
                "duplicates_after": int(found["after"]["duplicates"]),
                "columns": [{"name": str(column),
                             "text": str(column) in text}
                            for column in frame.columns],
            })
        return record


def _survey_tools():
    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    import survey_tools  # noqa: PLC0415

    return survey_tools


def rule_counts_sentence(found: dict) -> str:
    """The counts before and after and the rows each rule drops."""
    before, after = found.get("before") or {}, found.get("after") or {}
    parts = [f"rule {step['number']}, {step['rule']}, drops "
             f"{step['rows_dropped']} row(s) and leaves "
             f"{step['duplicates_left']} duplicate row(s)"
             for step in found.get("steps") or []]
    said = (f"Before: {before.get('rows', 0)} row(s), "
            f"{before.get('duplicates', 0)} duplicate row(s) in "
            f"{before.get('groups', 0)} group(s). " + "; ".join(parts) + ".")
    if after:
        said += (f" After: {after.get('rows', 0)} row(s), "
                 f"{after.get('duplicates', 0)} duplicate row(s).")
    return said


# ---------------------------------------------------------------------------
# what the agent is told
# ---------------------------------------------------------------------------


def _view_lines(reader, dataset: str) -> list[str]:
    import key_agent  # noqa: PLC0415 - the key agent owns the view line

    return ["  " + key_agent.view_line(entry)
            for entry in key_tools.variable_view(reader, dataset)]


def opening_prompt(session: DuplicateSession, survey_id: str) -> str:
    lines = [f"Survey {survey_id}. The key agent found the best key of each "
             "dataset. These datasets keep duplicates on their best key. "
             "Build their local buckets and classify every bucket.", ""]
    for name in session.targets:
        record = session.records.get(name) or {}
        lines.append(f"{name}: {record.get('rows', 0)} rows. Its best key is "
                     + " ".join(session.best_key(name)) + f", with "
                     f"{record.get('duplicates', 0)} duplicate row(s) in "
                     f"{record.get('duplicate_groups', 0)} group(s).")
        lines.append("  Each variable: name | label | storage type | whole "
                     "numbers | distinct | missing, then its categories.")
        lines += _view_lines(session.reader, name)
        lines.append("")
    lines += [f"Each dataset has its own share: at most "
              f"{session.requests_per_dataset} model requests and "
              f"{session.measurements_per_dataset} measurements. "
              "describe_dataset and value_shapes are free.",
              "", "Work in this order: " + ", ".join(session.targets) + ".",
              f"Start with {session.targets[0]} by calling "
              "build_duplicate_buckets now."
              if session.targets else ""]
    return "\n".join(lines)


def focus_prompt(session: DuplicateSession, name: str) -> str:
    lines = [f"Work on {name} now. Its best key is "
             + " ".join(session.best_key(name)) + "."]
    attempts = session.attempts.get(name) or []
    if attempts:
        lines.append("Each refused rule set so far, with its measured "
                     "reason:")
        lines += [f"  {number}. " + ", ".join(attempt["rules"]) + ": "
                  + attempt["refusal"]
                  for number, attempt in enumerate(attempts, 1)]
    lines.append(f"Its share has {session.share_left(name)} left. Build its "
                 "buckets if needed and submit every bucket ruling.")
    rest = [other for other in session.targets
            if other != name and not session.done(other)]
    if rest:
        lines.append("Still open after it: " + ", ".join(rest) + ".")
    return "\n".join(lines)


def build_runner(provider: str, tools, dispatch):
    """The chat runner, from the readiness chat's own builder.

    Imported here so the tests, which inject a fake runner, never import
    an SDK or reach a network.
    """
    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    import readiness_chat  # noqa: PLC0415

    readiness_chat.assert_no_gated_tools(tools)
    return readiness_chat.build_runner(provider, SYSTEM, tools, dispatch)


def _requests_of(runner) -> int:
    try:
        return int(runner.request_count())
    except Exception:  # noqa: BLE001 - a fake runner need not count
        return 0


def run_duplicate_agent(session: DuplicateSession, runner,
                        survey_id: str = "", *,
                        max_requests: int | None = None,
                        max_turns: int | None = None) -> dict[str, Any]:
    """One bounded session over the datasets whose best key leaves
    duplicates.

    The session works dataset by dataset. A dataset gets turns until its
    rules are accepted, its share is spent, or the agent stops working on
    it. A model failure ends the session and keeps every accepted rule
    set. Returns the records and what the session spent.
    """
    caps = survey_caps(len(session.targets))
    ceiling = (caps["max_requests"] if max_requests is None
               else int(max_requests))
    turn_cap = caps["max_turns"] if max_turns is None else int(max_turns)
    session.requests_used = lambda: _requests_of(runner)
    configure = getattr(runner, "configure_limits", None)
    if configure is not None:
        configure(max_requests=ceiling, should_stop=session.should_stop)
    result: dict[str, Any] = {"survey": survey_id, "status": STEP_DONE,
                              "datasets": [], "errors": [], "turns": 0,
                              "requests": 0, "measurements": 0,
                              "seconds": 0.0, "stop_reason": "",
                              "caps": dict(caps, request_ceiling=ceiling,
                                           turn_cap=turn_cap)}
    if not session.targets:
        result["status"] = NO_DUPLICATES
        result["stop_reason"] = "no dataset keeps duplicates on its key"
        return result
    opening = opening_prompt(session, survey_id or "this survey")
    first = True
    worked = False
    stop = ""
    for name in session.targets:
        idle = 0
        while not session.done(name) and not stop:
            why = session.share_spent(name)
            if why:
                session.spend[name]["stop"] = why
                break
            if result["turns"] >= turn_cap:
                stop = f"the turn cap of {turn_cap}"
                break
            if _requests_of(runner) >= ceiling:
                stop = f"the model request cap of {ceiling}"
                break
            if session.should_stop():
                stop = "three consecutive refused answers with no progress"
                break
            text = opening if first else focus_prompt(session, name)
            first = False
            before = session.progress()
            session.begin_turn(name)
            try:
                runner.run_turn(text)
            except Exception as exc:  # noqa: BLE001 - one row, never a crash
                session.end_turn()
                result["errors"].append(f"{type(exc).__name__}: {exc}")
                stop = "the model call failed"
                break
            session.end_turn()
            result["turns"] += 1
            if session.progress() != before:
                idle = 0
                worked = True
                continue
            idle += 1
            if idle >= MAX_IDLE_TURNS:
                if not worked:
                    stop = ("the agent stopped measuring and stopped "
                            "submitting")
                else:
                    session.spend[name]["stop"] = ("the agent stopped "
                                                   "working on it")
                break
        if stop:
            break
    # A bounded session must still produce a safe, usable storage key.
    # Every bucket the model did not rule becomes unclear; code keeps all
    # rows and gives them a stable technical sequence.
    for name, scan in session.bucket_scans.items():
        if session.done(name):
            continue
        for bucket in scan["buckets"]:
            if not bucket.get("ruling"):
                duplicate_buckets.rule_bucket(
                    session.reader.frame(name), scan, bucket["bucket_id"],
                    "unclear", "unsure",
                    "The session ended before this bucket received a ruling.")
        duplicate_buckets.finalize(session.reader.frame(name), scan)
        session.accepted[name] = {"bucket_scan": scan}
        session._checkpoint()
    result["datasets"] = [session.record_for(name)
                          for name in session.targets]
    for record in result["datasets"]:
        if record["status"] != RESOLVED and not record["share"].get("stop"):
            record["share"]["stop"] = stop or "the session ended"
    resolved = sum(1 for r in result["datasets"] if r["status"] == RESOLVED)
    result["stop_reason"] = (stop or ("every dataset has its rules"
                                      if resolved == len(session.targets)
                                      else "the share of every open dataset "
                                           "is spent"))
    if result["errors"]:
        result["status"] = STEP_FAILED
    elif resolved < len(session.targets):
        result["status"] = STEP_INCOMPLETE
    result["requests"] = _requests_of(runner)
    result["measurements"] = session.measurement_count
    result["seconds"] = round(session._clock() - session.started, 2)
    return result


def skipped_result(records: list[dict], status: str, why: str,
                   survey_id: str = "") -> dict[str, Any]:
    """The step's result when the agent did not run: declined, not run, or
    no dataset keeps duplicates."""
    session_targets = targets_of(records)
    by_name = {str(r.get("dataset")): r for r in records or []}
    rows = []
    for name in session_targets:
        base = by_name[name]
        rows.append({"dataset": name, "key": list(base.get("key") or []),
                     "rows": int(base.get("rows") or 0),
                     "duplicates": int(base.get("duplicates") or 0),
                     "duplicate_groups": int(base.get("duplicate_groups")
                                             or 0),
                     "status": status, "nature": "", "reason": "",
                     "rules": [], "resolved_key": [], "steps": [],
                     "rows_after": None, "duplicates_after": None,
                     "columns": [], "attempts": [], "path": [],
                     "share": {"stop": why}})
    return {"survey": survey_id,
            "status": NO_DUPLICATES if not session_targets else status,
            "datasets": rows, "errors": [], "turns": 0, "requests": 0,
            "measurements": 0, "seconds": 0.0,
            "stop_reason": why if session_targets else
            "no dataset keeps duplicates on its key"}


# ---------------------------------------------------------------------------
# the plan, the do-file and the guard
# ---------------------------------------------------------------------------


def resolutions(result: dict | None) -> dict[str, dict]:
    """{dataset: the record} of every resolved dataset of the step."""
    return {str(record["dataset"]): record
            for record in (result or {}).get("datasets") or []
            if record.get("status") == RESOLVED and record.get("rules")}


def plan_entry(record: dict) -> dict[str, Any]:
    """What the plan and the do-file keep of one resolved dataset."""
    return {name: (json.loads(json.dumps(record.get(name), default=str)))
            for name in ("schema_version", "dataset", "key", "resolved_key", "rules", "nature",
                         "reason", "columns", "steps", "rows", "duplicates",
                         "duplicate_groups", "rows_after",
                         "duplicates_after", "storage_key_unique",
                         "identity_review_complete", "provisional_pid",
                         "bucket_resolution", "action_map")}


def ordered_entries(entries: dict[str, dict], master: str,
                    steps: list[dict]) -> list[dict]:
    """The entries in the order of the do-file: the master, then the input
    of each step, then the datasets the plan does not read yet, such as a
    U dataset with no join. Each carries ``n``, the number of its GLD_DUP
    lines. The do-file writes a block only for a dataset the plan reads,
    and a join the prep chat sets later finds the rules there."""
    order = [master] + [str(step.get("input")) for step in steps or []]
    order += sorted(name for name in entries if name not in order)
    out = []
    for name in order:
        if name in entries and all(entry["dataset"] != name
                                   for entry in out):
            out.append(dict(plan_entry(entries[name]), n=len(out) + 1))
    return out


def read_by_plan(plan: dict) -> list[dict]:
    """The entries of the datasets the plan reads: the master and the
    input of each step."""
    used = {str(plan.get("master") or "")} | {
        str(step.get("input")) for step in plan.get("steps") or []}
    return [entry for entry in plan.get("duplicate_rules") or []
            if entry.get("dataset") in used]


def entry_of(plan: dict, dataset: str) -> dict | None:
    for entry in plan.get("duplicate_rules") or []:
        if entry.get("dataset") == dataset:
            return entry
    return None


def _count(expression: str) -> str:
    return f'string({expression}, "%20.0f")'


def _comment(text: str, prefix: str = "* ") -> list[str]:
    """One sentence as a comment line Stata reads as one. A comment can
    carry the model's words, so /*, */ and // are broken."""
    said = " ".join(str(text or "").split())
    for mark, safe in (("/*", "/ *"), ("*/", "* /"), ("//", "/ /")):
        while mark in said:
            said = said.replace(mark, safe)
    return [prefix + said] if said else []


def _chunks(values: list[str], size: int) -> list[list[str]]:
    return [values[i:i + size] for i in range(0, len(values), size)]


def _count_condition(column: dict, spec: dict) -> str:
    """The Stata condition under which one column counts as non-missing."""
    name = str(column["name"])
    if column.get("text"):
        values = ['""'] + [f'"{token}"' for token in spec.get("tokens") or []]
        expression = f"ustrupper(ustrtrim({name}))"
        return " & ".join(f"!inlist({expression}, " + ", ".join(chunk) + ")"
                          for chunk in _chunks(values, 9))
    said = f"!missing({name})"
    codes = [_number_text(code) for code
             in (spec.get("codes") or {}).get(name) or []]
    for chunk in _chunks(codes, 200):
        said += f" & !inlist({name}, " + ", ".join(chunk) + ")"
    return said


def rule_sentence(rule: dict) -> str:
    """One rule in words, for the do-file, the panel and the reports."""
    name = rule.get("rule")
    if name == "bucket_actions":
        return ("bucket_actions: apply the reviewed action of each duplicate "
                "group; protected and unclear groups keep every row")
    if name == DROP_EXACT:
        return "drop_exact: drop the rows that repeat another row in every column"
    if name == ADD_TO_KEY:
        return ("add_to_key: " + " ".join(rule.get("columns") or [])
                + " joins the key, and nothing is dropped")
    if name == ADD_SEQUENCE:
        return (f"add_sequence: {DUP_SEQ} numbers the rows of each group "
                "1, 2, 3 in file order, and joins the key")
    spec = rule.get("missing") or {}
    parts = []
    if spec.get("tokens"):
        parts.append("the text " + ", ".join(f'"{t}"' for t in spec["tokens"]))
    labelled = [f'"{entry["label"]}"' for entry in rule.get("missing_labels")
                or []]
    if labelled:
        parts.append("the value label(s) " + ", ".join(labelled))
    coded = sum(len(v) for v in (spec.get("codes") or {}).values())
    if coded and not labelled:
        parts.append(f"{coded} code(s)")
    said = ("keep_most_complete: keep the row with the most non-missing "
            "values in each group")
    if parts:
        said += "; " + " and ".join(parts) + " count as missing"
    if rule.get("date_column"):
        said += f"; on a tie the later {rule['date_column']} stays"
    return said


def rule_short(rule: dict) -> str:
    """One rule in a few words, for a table cell."""
    name = str(rule.get("rule"))
    if name == "bucket_actions":
        return "bucket actions"
    if name == ADD_TO_KEY:
        return f"add_to_key {' '.join(rule.get('columns') or [])}"
    if name == ADD_SEQUENCE:
        return f"add_sequence {DUP_SEQ}"
    if name == KEEP_MOST_COMPLETE and rule.get("date_column"):
        return f"keep_most_complete, tie: later {rule['date_column']}"
    return name


def do_lines(entry: dict) -> list[str]:
    """The Stata lines of one dataset's rules, for section 1.3.

    They run right after the dataset is loaded. Each rule writes the rows
    it drops to the log on a GLD_DUP line, and the block ends with the
    rows after the rules and the duplicate rows the resolved key still
    has, which must be 0. The guard accepts these lines and refuses any
    other line inside the block (``block_problems``).
    """
    number = int(entry.get("n") or 1)
    name = str(entry["dataset"])
    key = [str(c) for c in entry.get("key") or []]
    if int(entry.get("schema_version") or 0) >= 2:
        action = entry.get("action_map") or {}
        relative = str(action.get("path") or "")
        expected = int(action.get("rows") or entry.get("rows") or 0)
        resolved_key = [str(column) for column in
                        entry.get("resolved_key") or key]
        needs_sequence = DUP_SEQ in resolved_key
        if not relative:
            raise ValueError(f"{name} has bucket rulings but no action map")
        lines = _comment(
            f"Duplicate buckets of {name}. Exact copies were handled first; "
            "the remaining groups were classified separately. Different "
            "people, twins and unclear groups are protected from deletion.")
        lines += [f'display "GLD_DUP {number} BEGIN"',
                  f'display "GLD_DUP {number} ROWS " {_count("_N")}',
                  f"generate long {ROW_HELPER} = _n",
                  f"assert _N == {expected}",
                  f"tempfile gld_dup_source{number} gld_dup_actions{number}",
                  f'save "`gld_dup_source{number}\'"',
                  f'import delimited using "`path_prep\'/{relative}", clear '
                  "varnames(1) stringcols(_all)",
                  "destring _gld_source_row _gld_keep _gld_dup_seq, replace",
                  f"rename _gld_source_row {ROW_HELPER}",
                  f"isid {ROW_HELPER}",
                  f"assert _N == {expected}",
                  f'save "`gld_dup_actions{number}\'"',
                  f'use "`gld_dup_source{number}\'", clear',
                  f'merge 1:1 {ROW_HELPER} using "`gld_dup_actions{number}\'", '
                  "assert(3) nogen",
                  'assert _gld_keep == 1 if inlist(_gld_type, '
                  '"different_people", "different_people_twins", "unclear")',
                  "local gld_rows = _N",
                  "keep if _gld_keep == 1"]
        if needs_sequence:
            lines.append(f"generate long {DUP_SEQ} = _gld_dup_seq")
        lines += [
                  "drop _gld_keep _gld_dup_seq _gld_bucket "
                  f"_gld_group _gld_type {ROW_HELPER}",
                  f'display "GLD_DUP {number} RULE 1 DROPPED " '
                  + _count("`gld_rows' - _N"),
                  f'display "GLD_DUP {number} AFTER " {_count("_N")}',
                  f"quietly duplicates report {' '.join(resolved_key)}",
                  f'display "GLD_DUP {number} LEFT " '
                  + _count("r(N) - r(unique_value)")]
        return lines
    held = [dict(c) for c in entry.get("columns") or []]
    lines = _comment(
        f"Duplicate rules of {name}, from the duplicate step. Its best key "
        f"{' '.join(key)} leaves {entry.get('duplicates', 0)} duplicate "
        f"row(s). The agent found: {entry.get('nature') or 'not named'}. "
        f"The resolved key is {' '.join(entry.get('resolved_key') or [])}.")
    lines += [f'display "GLD_DUP {number} BEGIN"',
              f'display "GLD_DUP {number} ROWS " {_count("_N")}']
    row_made = False
    for index, rule in enumerate(entry.get("rules") or [], 1):
        lines += _comment(f"Rule {index}, {rule_sentence(rule)}.")
        lines.append("local gld_rows = _N")
        kind = rule.get("rule")
        if kind == DROP_EXACT:
            lines.append("duplicates drop" if not row_made else
                         "duplicates drop "
                         + " ".join(c["name"] for c in held) + ", force")
        elif kind == ADD_TO_KEY:
            key += [c for c in rule.get("columns") or [] if c not in key]
        elif kind == KEEP_MOST_COMPLETE:
            if not row_made:
                lines.append(f"generate long {ROW_HELPER} = _n")
                row_made = True
            spec = rule.get("missing") or {}
            lines.append(f"generate long {COUNT_HELPER} = 0")
            for column in held:
                lines.append(f"quietly replace {COUNT_HELPER} = "
                             f"{COUNT_HELPER} + 1 if "
                             + _count_condition(column, spec))
            date = str(rule.get("date_column") or "")
            if date:
                lines.append(f"generate byte {DATE_HELPER} = !missing({date})")
                order = f"{COUNT_HELPER} {DATE_HELPER} {date} {ROW_HELPER}"
            else:
                order = f"{COUNT_HELPER} {ROW_HELPER}"
            lines.append(f"bysort {' '.join(key)} ({order}): keep if "
                         "_n == _N")
            lines.append(f"drop {COUNT_HELPER}"
                         + (f" {DATE_HELPER}" if date else ""))
        elif kind == ADD_SEQUENCE:
            if not row_made:
                lines.append(f"generate long {ROW_HELPER} = _n")
                row_made = True
            lines.append(f"bysort {' '.join(key)} ({ROW_HELPER}): generate "
                         f"long {DUP_SEQ} = _n")
            key.append(DUP_SEQ)
            held.append({"name": DUP_SEQ, "text": False})
        lines.append(f'display "GLD_DUP {number} RULE {index} DROPPED " '
                     + _count("`gld_rows' - _N"))
    if row_made:
        lines += [f"sort {ROW_HELPER}", f"drop {ROW_HELPER}"]
    lines += [f'display "GLD_DUP {number} AFTER " {_count("_N")}',
              f"quietly duplicates report {' '.join(key)}",
              f'display "GLD_DUP {number} LEFT " '
              + _count("r(N) - r(unique_value)")]
    return lines


# A Stata variable name. Stata 14 and later accept names outside ASCII:
# the first character is a letter of any script or an underscore, and
# after it Stata reads every character outside ASCII as a part of the name
# (a probe with Stata 19 accepts año, the same word with a combining
# tilde, Thai and Hindi words with a combining vowel sign, and curly
# quotes or full-width signs inside a name). Only the ASCII characters of
# a name are limited to letters, digits and the underscore, so a name
# cannot hold Stata syntax.
_NAME = r"[^\W\d][0-9A-Za-z_\x80-\U0010ffff]*"
_NAMES = rf"{_NAME}(?: {_NAME})*"
_NUM = r"-?[0-9]+(?:\.[0-9]+)?(?:e-?[0-9]+)?"
_TOKEN = r'"[^"`$\\]*"'
_SEQ = re.escape(DUP_SEQ)
_BEGIN = re.compile(r'display "GLD_DUP (\d+) BEGIN"')
_LEFT = re.compile(r'display "GLD_DUP (\d+) LEFT " string\(r\(N\) - '
                   r'r\(unique_value\), "%20\.0f"\)')
_TEXT_TEST = (rf"!inlist\(ustrupper\(ustrtrim\((?P<t>{_NAME})\)\)"
              rf"(?:, {_TOKEN})+\)")
_TEXT_MORE = (rf"!inlist\(ustrupper\(ustrtrim\((?P=t)\)\)"
              rf"(?:, {_TOKEN})+\)")
_NUM_TEST = (rf"!missing\((?P<v>{_NAME})\)"
             rf"(?: & !inlist\((?P=v)(?:, {_NUM})+\))*")
BLOCK_LINES = [re.compile(pattern) for pattern in (
    r'display "GLD_DUP \d+ ROWS " string\(_N, "%20\.0f"\)',
    r"local gld_rows = _N",
    r"duplicates drop",
    rf"duplicates drop {_NAMES}, force",
    rf"generate long {ROW_HELPER} = _n",
    rf"generate long {COUNT_HELPER} = 0",
    rf"quietly replace {COUNT_HELPER} = {COUNT_HELPER} \+ 1 if "
    rf"(?:{_NUM_TEST}|{_TEXT_TEST}(?: & {_TEXT_MORE})*)",
    rf"generate byte {DATE_HELPER} = !missing\({_NAME}\)",
    rf"bysort {_NAMES} \({COUNT_HELPER}(?: {DATE_HELPER} {_NAME})? "
    rf"{ROW_HELPER}\): keep if _n == _N",
    rf"drop {COUNT_HELPER}(?: {DATE_HELPER})?",
    rf"bysort {_NAMES} \({ROW_HELPER}\): generate long {_SEQ} = _n",
    r'display "GLD_DUP \d+ RULE \d+ DROPPED " string\(`gld_rows\' - _N, '
    r'"%20\.0f"\)',
    rf"sort {ROW_HELPER}",
    rf"drop {ROW_HELPER}",
    r'display "GLD_DUP \d+ AFTER " string\(_N, "%20\.0f"\)',
    rf"quietly duplicates report {_NAMES}",
    r"assert _N == [0-9]+",
    r"tempfile gld_dup_source[0-9]+ gld_dup_actions[0-9]+",
    r'save "`gld_dup_source[0-9]+\'"',
    r'import delimited using "`path_prep\'/duplicate-actions/[0-9A-Za-z_.-]+\.csv", clear varnames\(1\) stringcols\(_all\)',
    r"destring _gld_source_row _gld_keep _gld_dup_seq, replace",
    rf"rename _gld_source_row {ROW_HELPER}",
    rf"isid {ROW_HELPER}",
    r'save "`gld_dup_actions[0-9]+\'"',
    r'use "`gld_dup_source[0-9]+\'", clear',
    rf'merge 1:1 {ROW_HELPER} using "`gld_dup_actions[0-9]+\'", assert\(3\) nogen',
    r'assert _gld_keep == 1 if inlist\(_gld_type, "different_people", "different_people_twins", "unclear"\)',
    r"keep if _gld_keep == 1",
    rf"generate long {_SEQ} = _gld_dup_seq",
    rf"drop _gld_keep _gld_dup_seq _gld_bucket _gld_group _gld_type {ROW_HELPER}",
)]
# Outside a block, a line may name dup_seq in a key, and nothing else of
# the rules: no duplicates command, no helper and no GLD_DUP line.
_OUTSIDE = re.compile(rf"\bduplicates\b|\b_dup_\w+|GLD_DUP|"
                      rf"\b(?:generate|gen|egen)\b[^\n]*\b{_SEQ}\s*=")
# A text in double quotes: a compound one (`"..."') or a simple one. The
# search outside a block reads a line without its quoted texts, because a
# folder or a file name in a path (a folder named duplicates or _dup_old)
# is not a rule line.
_STRING = re.compile(r'`"(?:[^"]|"(?!\'))*"\'|"[^"]*"')
_MARKER = "GLD_DUP"


def _outside_problem(line: str, stata_exec) -> bool:
    """Whether a line outside a block holds a rule line.

    The line is read without its quoted texts. A display statement is the
    one exception: it writes its quoted text to the log, so a GLD_DUP in
    its quotes would write a marker line, and the guard refuses it. The
    check stops a hand edit. It does not stop a marker built from a macro,
    and the table of the Stata counts shows such a difference after the
    run.
    """
    bare = _STRING.sub('""', line)
    if _OUTSIDE.search(bare):
        return True
    if _MARKER not in line:
        return False
    for segment in bare.split(";"):
        tokens = segment.replace(":", ": ").split()
        for at in stata_exec._command_positions(tokens):
            if stata_exec._matches(tokens[at].lower().rstrip(":,"),
                                   "display", 2):
                return True
    return False


def block_problems(code: str) -> list[str]:
    """The lines of the duplicate rule blocks the guard refuses.

    A block starts with the GLD_DUP BEGIN line and ends with its LEFT
    line. Inside it, every line of code must be one of the lines
    ``do_lines`` writes. Outside a block, no line may run a duplicates
    command, touch a helper column, write a GLD_DUP line or make
    dup_seq. The search outside a block skips the quoted texts, so a path
    under a folder named duplicates, _dup_old or GLD_DUP is accepted
    (``_outside_problem``). The comments are left out, as the lint leaves
    them out.
    """
    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    import stata_exec  # noqa: PLC0415

    problems: list[str] = []
    open_block: str | None = None
    for number, line in stata_exec._logical_lines(code):
        begin = _BEGIN.fullmatch(line)
        if begin:
            if open_block is not None:
                problems.append(f"line {number}: a duplicate rule block "
                                "starts inside another one")
            open_block = begin.group(1)
            continue
        if open_block is not None:
            left = _LEFT.fullmatch(line)
            if left:
                if left.group(1) != open_block:
                    problems.append(f"line {number}: the block ends with "
                                    "the number of another block")
                open_block = None
                continue
            if not any(pattern.fullmatch(line) for pattern in BLOCK_LINES):
                problems.append(f"line {number}: a line inside a duplicate "
                                "rule block that is not one of the rule "
                                "lines")
            continue
        if _outside_problem(line, stata_exec):
            problems.append(f"line {number}: a duplicate rule line outside "
                            "its block")
    if open_block is not None:
        problems.append("a duplicate rule block has no end")
    return problems


# ---------------------------------------------------------------------------
# the Stata counts
# ---------------------------------------------------------------------------


def stata_counts(outcome: dict | None, number: int) -> dict:
    for entry in (outcome or {}).get("duplicates") or []:
        if int(entry.get("n", -1)) == int(number):
            return entry
    return {}


def stata_rows(plan: dict, outcome: dict | None) -> list[list[Any]]:
    """One row per rule: the dataset, the rule, the rows the tool dropped,
    the rows Stata dropped, and the duplicate rows Stata left."""
    rows = []
    for entry in read_by_plan(plan):
        counts = stata_counts(outcome, entry.get("n", 0))
        dropped = {int(r.get("rule")): r.get("dropped")
                   for r in counts.get("rules") or []}
        for step in entry.get("steps") or []:
            number = int(step.get("number") or 0)
            stata = dropped.get(number)
            same = stata is not None and int(stata) == int(step["rows_dropped"])
            style = "green" if same else "yellow"
            last = number == len(entry.get("steps") or [])
            left = counts.get("left") if last else ""
            rows.append([(str(entry["dataset"]), style),
                         (f"{number}. "
                          + rule_short((entry.get("rules") or [{}])[
                              number - 1]), style),
                         (str(step["rows_dropped"]), style),
                         ("not run" if stata is None else str(stata), style),
                         ("" if left in ("", None) else str(left),
                          "green" if left in ("", None, 0) else "yellow")])
    return rows


STATA_COLUMNS = ["dataset", "rule", "rows the tool drops",
                 "rows Stata dropped", "duplicates Stata left"]


def stata_differences(plan: dict, outcome: dict | None) -> list[str]:
    """A sentence for each dataset whose Stata counts differ from the
    tool's, or whose resolved key still repeats in Stata."""
    said = []
    if not outcome:
        return said
    for entry in plan.get("duplicate_rules") or []:
        counts = stata_counts(outcome, entry.get("n", 0))
        if not counts:
            continue
        dropped = {int(r.get("rule")): r.get("dropped")
                   for r in counts.get("rules") or []}
        differ = [f"rule {step['number']} dropped {dropped.get(step['number'])}"
                  f" row(s) in Stata and {step['rows_dropped']} in the "
                  "tool's count"
                  for step in entry.get("steps") or []
                  if dropped.get(step["number"]) is not None
                  and int(dropped[step["number"]]) != int(step["rows_dropped"])]
        if differ:
            said.append(f"The duplicate rules of {entry['dataset']}: "
                        + "; ".join(differ) + ".")
        if counts.get("left"):
            said.append(f"The resolved key of {entry['dataset']}, "
                        + " ".join(entry.get("resolved_key") or [])
                        + f", still repeats in {counts['left']} row(s) in "
                        "Stata.")
    return said


def panel_lines(plan: dict, indent: str = "  ") -> list[str]:
    """The lines of a panel before a Stata run: each dataset's rules and the
    rows they drop."""
    entries = read_by_plan(plan)
    if not entries:
        return []
    lines = [f"{indent}Duplicate rules. Stata runs them right after each "
             "dataset is loaded:"]
    for entry in entries:
        lines.append(f"{indent}  {entry['dataset']}, best key "
                     f"{' '.join(entry.get('key') or [])}, "
                     f"{entry.get('duplicates', 0)} duplicate row(s), "
                     f"{entry.get('nature') or 'nature not named'}:")
        for step, rule in zip(entry.get("steps") or [],
                              entry.get("rules") or []):
            drops = ("" if rule.get("rule") in (ADD_TO_KEY, ADD_SEQUENCE)
                     and not step["rows_dropped"] else
                     f"; it drops {step['rows_dropped']} row(s)")
            lines.append(f"{indent}    {step['number']}. "
                         f"{rule_sentence(rule)}{drops}.")
        lines.append(f"{indent}    The resolved key is "
                     f"{' '.join(entry.get('resolved_key') or [])}, with "
                     f"{entry.get('rows_after')} row(s) and 0 duplicates.")
    return lines


# ---------------------------------------------------------------------------
# the screen and the reports
# ---------------------------------------------------------------------------

COLUMNS = ["dataset", "duplicate rows", "nature", "rules", "duplicates left",
           "note"]
JUSTIFY = {"duplicate rows": "right", "duplicates left": "right",
           "note": "right"}


def rules_cell(record: dict) -> str:
    steps = {int(step.get("number") or 0): step
             for step in record.get("steps") or []}
    parts = []
    for number, rule in enumerate(record.get("rules") or [], 1):
        dropped = (steps.get(number) or {}).get("rows_dropped")
        parts.append(f"{number}. {rule_short(rule)}"
                     + (f" (-{dropped})" if dropped else ""))
    return "; ".join(parts) or "none"


def reason_note(record: dict) -> str:
    """The footnote of one dataset: the agent's reason, or why there are no
    rules."""
    name = record.get("dataset")
    if record.get("status") == RESOLVED and int(record.get("schema_version") or 0) >= 2:
        review = ("complete" if record.get("identity_review_complete")
                  else "incomplete; unclear buckets remain yellow")
        return (f"{name}: the technical storage key is unique. Identity "
                f"review is {review}. The resolved key is "
                f"{' '.join(record.get('resolved_key') or [])}.")
    if record.get("status") == RESOLVED:
        return (f"{name}: {str(record.get('reason') or NO_REASON).rstrip('.')}."
                f" The resolved key is "
                f"{' '.join(record.get('resolved_key') or [])}.")
    stop = str((record.get("share") or {}).get("stop") or "").rstrip(".")
    refused = record.get("attempts") or []
    said = f"{name} keeps its duplicates: no rule set was accepted"
    if record.get("status") == DECLINED:
        said = f"{name} keeps its duplicates: the duplicate step was not run"
    if stop:
        said += f" ({stop})"
    if refused:
        said += (". The last refused rule set: "
                 + str(refused[-1].get("refusal") or "").rstrip("."))
    return said + "."


def table_rows(result: dict) -> tuple[list[list[Any]], list[str]]:
    """(the cells of the duplicates table, the numbered notes)."""
    rows, notes = [], []
    for record in (result or {}).get("datasets") or []:
        done = record.get("status") == RESOLVED
        reviewed = bool(record.get("identity_review_complete", done))
        style = "green" if done and reviewed else "yellow"
        notes.append(reason_note(record))
        left = (record.get("duplicates_after") if done
                else record.get("duplicates"))
        rows.append([(str(record.get("dataset")), style),
                     (str(record.get("duplicates") or 0), style),
                     (record.get("nature") or "-", style),
                     (rules_cell(record), style),
                     (str(left) if done else f"{left} FLAGGED", style),
                     (f"[{len(notes)}]", style)])
    return rows, notes


def render(result: dict, ui: Any) -> None:
    """The duplicates table and its notes, after the uniqueness table."""
    v2 = [record for record in (result or {}).get("datasets") or []
          if int(record.get("schema_version") or 0) >= 2]
    if v2:
        for record in v2:
            scan = record.get("bucket_resolution") or {}
            buckets = list(scan.get("buckets") or [])
            unclear = [bucket for bucket in buckets
                       if (bucket.get("ruling") or {}).get("type") == "unclear"
                       or (bucket.get("ruling") or {}).get("confidence") == "unsure"]
            if unclear:
                ui.styled(
                    f"   DUPLICATE REVIEW COMPLETE WITH FLAGS: "
                    f"{sum(int(b.get('groups') or 0) for b in unclear)} "
                    "group(s) need review. No row from them was deleted.",
                    "yellow")
            else:
                ui.styled("   DUPLICATE REVIEW COMPLETE", "green")
            ui.styled(
                f"   {record.get('dataset')}: {scan.get('exact_copies', 0)} "
                f"exact-copy row(s) removed; {record.get('rows_after', 0)} "
                f"row(s) kept; {len(buckets)} agent bucket(s).", "dim")
            ordered = sorted(buckets, key=lambda bucket: (
                0 if ((bucket.get("ruling") or {}).get("type") == "unclear"
                      or (bucket.get("ruling") or {}).get("confidence") == "unsure")
                else 1, str(bucket.get("bucket_id") or "")))
            shown = ordered if len(ordered) <= 10 else ordered[:10]
            bucket_rows = []
            actions = {"rotation_panel": "keep all",
                       "same_person": "keep best",
                       "different_people": "keep all",
                       "different_people_twins": "keep all",
                       "unclear": "keep all; flag"}
            for bucket in shown:
                ruling = bucket.get("ruling") or {}
                kind = str(ruling.get("type") or "unruled")
                style = ("yellow" if kind == "unclear"
                         or ruling.get("confidence") == "unsure" else "green")
                bucket_rows.append([
                    (str(bucket.get("bucket_id") or ""), style),
                    (kind.replace("_", " "), style),
                    (str(ruling.get("confidence") or "-"), style),
                    (str(bucket.get("groups") or 0), style),
                    (str(bucket.get("rows") or 0), style),
                    (actions.get(kind, "flag"), style)])
            if bucket_rows:
                ui.flat_table(["ID", "decision", "confidence", "groups",
                               "rows", "action"], bucket_rows,
                              justify={"groups": "right", "rows": "right"})
            if len(ordered) > len(shown):
                ui.styled(f"   {len(ordered) - len(shown)} more bucket(s) are "
                          "in duplicate-resolution.md.", "dim")
            ui.styled(
                "   Storage key unique: "
                + ("yes" if record.get("storage_key_unique") else "no"),
                "green" if record.get("storage_key_unique") else "yellow")
            ui.styled(
                "   Identity review complete: "
                + ("yes" if record.get("identity_review_complete") else "no"),
                "green" if record.get("identity_review_complete") else "yellow")
        legacy = [record for record in (result or {}).get("datasets") or []
                  if int(record.get("schema_version") or 0) < 2]
        if not legacy:
            return
        result = {**result, "datasets": legacy}
    rows, notes = table_rows(result)
    status = (result or {}).get("status")
    if not rows:
        ui.styled("   No dataset keeps duplicates on its key, so the "
                  "duplicate step has nothing to do.", "dim")
        return
    ui.flat_table(COLUMNS, rows, justify=JUSTIFY)
    if notes:
        ui.footnotes(f"Notes ({len(notes)})", notes)
    if status in (DECLINED, NOT_RUN):
        ui.styled(f"   {result.get('stop_reason')}", "yellow")


def report(result: dict) -> dict[str, Any]:
    """The JSON report of the step."""
    return {name: result.get(name) for name in (
        "survey", "status", "stop_reason", "datasets", "turns", "requests",
        "measurements", "seconds", "errors", "caps")}


def markdown(result: dict) -> str:
    def cell(value: Any) -> str:
        return " ".join(str(value if value is not None else "").split()) \
            .replace("|", "\\|")

    lines = ["# Duplicate resolution", "",
             "Code certifies exact copies, measures the remaining duplicate "
             "groups locally, and groups matching patterns into buckets. "
             "The agent classifies each bucket; code chooses and checks the "
             "fixed row action. Protected and unclear buckets never lose a "
             "row. Stata applies the saved action map in `assembly.do`, "
             "section 1.3, before each dataset is used.", "",
             f"- Survey: `{cell(result.get('survey'))}`",
             f"- Status: `{cell(result.get('status'))}`",
             f"- Stop: {cell(result.get('stop_reason'))}", "",
             "| Dataset | Duplicate rows | Nature | Rules | Duplicates left |",
             "|---|---:|---|---|---:|"]
    records = result.get("datasets") or []
    for record in records:
        done = record.get("status") == RESOLVED
        left = (record.get("duplicates_after") if done
                else f"{record.get('duplicates')} **FLAGGED**")
        lines.append(f"| `{cell(record.get('dataset'))}` "
                     f"| {cell(record.get('duplicates'))} "
                     f"| {cell(record.get('nature') or '-')} "
                     f"| {cell(rules_cell(record))} | {cell(left)} |")
    if not records:
        lines.append("| (none) |  |  |  |  |")
    lines.append("")
    for record in records:
        lines += [f"## `{cell(record.get('dataset'))}`", "",
                  f"- Best key: `{cell(' '.join(record.get('key') or []))}`, "
                  f"{record.get('duplicates')} duplicate row(s) in "
                  f"{record.get('duplicate_groups')} group(s) of "
                  f"{record.get('rows')} row(s).",
                  f"- Status: `{cell(record.get('status'))}`."]
        if record.get("status") == RESOLVED:
            lines += [f"- Nature: {cell(record.get('nature'))}.",
                      f"- The agent's reason: {cell(record.get('reason'))}",
                      f"- Resolved key: "
                      f"`{cell(' '.join(record.get('resolved_key') or []))}`, "
                      f"{record.get('rows_after')} row(s), "
                      f"{record.get('duplicates_after')} duplicate row(s).",
                      "", "| Order | Rule | Rows before | Rows dropped | "
                          "Rows after | Duplicates left |",
                      "|---:|---|---:|---:|---:|---:|"]
            for step, rule in zip(record.get("steps") or [],
                                  record.get("rules") or []):
                lines.append(f"| {step['number']} | {cell(rule_sentence(rule))} "
                             f"| {step['rows_before']} | {step['rows_dropped']} "
                             f"| {step['rows_after']} "
                             f"| {step['duplicates_left']} |")
            scan = record.get("bucket_resolution") or {}
            if scan:
                lines += ["", "### Buckets", "",
                          f"- Storage key unique: "
                          f"`{'yes' if record.get('storage_key_unique') else 'no'}`.",
                          f"- Identity review complete: "
                          f"`{'yes' if record.get('identity_review_complete') else 'no'}`.",
                          f"- Provisional pid: "
                          f"`{'yes' if record.get('provisional_pid') else 'no'}`.",
                          "", "| Bucket | Groups | Rows | Type | Confidence | Reason |",
                          "|---|---:|---:|---|---|---|"]
                for bucket in scan.get("buckets") or []:
                    ruling = bucket.get("ruling") or {}
                    lines.append(
                        f"| {cell(bucket.get('bucket_id'))} | {bucket.get('groups', 0)} "
                        f"| {bucket.get('rows', 0)} | {cell(ruling.get('type'))} "
                        f"| {cell(ruling.get('confidence'))} "
                        f"| {cell(ruling.get('reason'))} |")
        else:
            lines.append("- " + cell(reason_note(record)))
        attempts = record.get("attempts") or []
        if attempts:
            lines += ["", "Refused rule sets:", ""]
            lines += [f"{number}. {cell(', '.join(a.get('rules') or []))}: "
                      f"{cell(a.get('refusal'))}"
                      for number, a in enumerate(attempts, 1)]
        path = record.get("path") or []
        if path:
            lines += ["", "Path:", ""]
            lines += [f"{step['step']}. {cell(step['tool'])} "
                      f"{cell(' '.join(step.get('columns') or []))}. Reason: "
                      f"{cell(step.get('reason'))}. Result: "
                      f"{cell(step.get('outcome'))}."
                      for step in path]
        lines.append("")
    return "\n".join(lines)


def write_reports(result: dict, out_dir: Path) -> dict[str, Path]:
    """Write duplicate-resolution.json and .md into the prep folder."""
    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    from short_paths import durable_text  # noqa: PLC0415

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    action_dir = out_dir / "duplicate-actions"
    action_paths: list[Path] = []
    for record in result.get("datasets") or []:
        scan = record.get("bucket_resolution") or {}
        actions = scan.get("actions") or []
        if not actions:
            continue
        action_dir.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^0-9A-Za-z_.-]+", "_", str(record["dataset"]))
        action_path = action_dir / f"{safe}.csv"
        fields = ("_gld_source_row", "_gld_keep", "_gld_dup_seq",
                  "_gld_bucket", "_gld_group", "_gld_type")
        with action_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields,
                                    extrasaction="ignore")
            writer.writeheader()
            for action in actions:
                writer.writerow({
                    "_gld_source_row": action["source_row"],
                    "_gld_keep": action["keep"],
                    "_gld_dup_seq": action["dup_seq"],
                    "_gld_bucket": action["bucket_id"],
                    "_gld_group": action["group_token"],
                    "_gld_type": action["type"],
                })
        digest = hashlib.sha256(action_path.read_bytes()).hexdigest()
        record["action_map"] = {
            "path": f"duplicate-actions/{action_path.name}",
            "sha256": digest, "rows": len(actions),
            "resolution_revision": scan.get("resolution_revision", "")}
        action_paths.append(action_path)
    json_path = out_dir / JSON_NAME
    json_path.write_text(durable_text(json.dumps(report(result), indent=2,
                                                 default=str)),
                         encoding="utf-8")
    md_path = out_dir / MD_NAME
    md_path.write_text(durable_text(markdown(result)), encoding="utf-8")
    return {"duplicates_json": json_path, "duplicates_md": md_path,
            **{f"duplicate_action_{number}": path
               for number, path in enumerate(action_paths, 1)}}


def consent_lines(session: DuplicateSession, backend: str) -> list[str]:
    """What the person reads before the step spends anything."""
    pending = [name for name in session.targets if not session.done(name)]
    caps = survey_caps(len(pending))
    names = ", ".join(pending)
    summaries = []
    for name in pending:
        scan = session.bucket_scans.get(name) or {}
        groups = sum(int(bucket.get("groups") or 0)
                     for bucket in scan.get("buckets") or [])
        summaries.append(
            f"  {name}: {scan.get('exact_copies', 0)} exact-copy row(s); "
            f"{groups} group(s) in {len(scan.get('buckets') or [])} "
            "reasoning bucket(s).")
    return [
        "FREE LOCAL DUPLICATE SCAN COMPLETE", "",
        *summaries, "",
        f"This step sends data to {backend} and the calls are BILLABLE.", "",
        f"  One bounded agent session reviews the duplicate buckets in "
        f"{len(pending)} dataset(s): {names}.",
        "  Code drops exact copies for comparison and measures each remaining "
        "group locally. The agent classifies buckets as a rotation panel, "
        "the same person, different people (including twins), or unclear. "
        "Code chooses and checks the action.", "",
        "  PRIVACY: aggregate bucket summaries contain no raw values. If the "
        "agent cannot decide, open_group may send selected raw values, "
        "including names, to the model provider. Those values can enter the "
        "provider-side session. Durable reports never store those values.", "",
        f"The caps: each dataset gets its own share of at most "
        f"{REQUESTS_PER_DATASET} model requests and "
        f"{MEASUREMENTS_PER_DATASET} measurements. For these "
        f"{len(pending)} dataset(s) that is at most "
        f"{caps['max_requests']} actual model requests. Three consecutive "
        "refused answers with no progress stop the session; remaining "
        "buckets become unclear.", "",
        "The approved row actions run in Stata, in assembly.do, section 1.3. "
        "Python saves no dataset. A no keeps the duplicates, and the "
        "uniqueness table keeps them FLAGGED."]
