"""Plan how one survey's datasets go together, and write the Stata code.

The output a person reads is a PLAN: the ordered list of appends and
merges that turns the separate delivered files into one dataset. The
uniqueness work behind it is evidence, not the product. A note appears
only where something can change the result.

Python plans. Stata merges. Python never appends, merges or saves a
dataset: the owner wants the Stata code tested in Stata, and nothing
saved from Python.

The step runs in four parts.

  1. THE KEYS, THE DUPLICATES AND THE JOINS. A bounded agent session
     proposes a key per dataset and the code measures it. When no key is
     unique, the record keeps the best key it measured. The uniqueness
     table shows every key, and a key with duplicates is FLAGGED. Then the
     duplicate step (``duplicate_agent.py``), an agent with its own
     consent, reads the nature of the duplicates of each best key and
     submits rules the code measures. After it, for every dataset marked
     U, the key agent's session submits the JOIN to the master, measured
     on the data after the rules: the master's columns =
     the dataset's columns, by position, with a one-line reason. The code
     measures each join with counts and accepts only 1:1, m:1 or 1:m. The
     agent never sees a value. Each dataset has its own share of
     requests, measurements and time. The rule about what a key column
     may be lives in ``key_columns.py`` and is enforced in code. See
     ``key_agent.py``.
  2. THE PLAN, built here, in code, from the classification and the
     joins. The period slices of one module are appended first, in period
     order, starting from the master. Then every U dataset is merged on
     its submitted join, and on nothing else, in the order
     ``key_agent.place_joins`` gives: from the coarsest level to the
     finest, the lookup, crosswalk and aggregate tables last, and a join
     that takes its master columns from another U dataset after it. Every
     step is decided against the RUNNING master, which is the dataset
     the earlier steps leave behind. A U dataset with no accepted join,
     or with a join that would be m:m against the running master, is in
     ``no_join`` with its measured reason. It is LEFT OUT: Stata
     assembles the others, and every screen and report names it. A U
     dataset whose join columns still repeat after its duplicate rules,
     and that is not at a finer level, has those rows left out of its
     merge, so each row of the master stays once. Each merge carries the
     _merge counts that ``key_tools.measure_link`` expects, measured with
     counts only.
  3. THE DO-FILE. ``assembly.do`` holds every step, in plan order, with
     the type and leading-zero fixes and the renames. After each merge it
     writes the three _merge counts and the rows to the log on GLD_STEP
     lines, applies the keep rule the person typed, and drops _merge. It
     opens with the GLD template's sections 1.1 and 1.2, with the
     survey's own folders in the template's locals, and every raw file is
     read as "`path_in_stata'/<file>.dta" (``template_locals.py``). It
     ends with a save to "`path_prep'/assembly", the survey's durable
     Work/harmonization-prep/assembly folder.
  4. STATA. After a typed yes, Stata runs assembly.do once as a check run
     that saves nothing. The pipeline reads the counts back from the log
     (``stata_run.py``), shows them, and asks the person to TYPE what to
     keep after each merge. The keep rules go into assembly.do, and after
     one more typed yes Stata runs it again and saves the dataset.

Every panel before a typed yes, and every keep question, lists each
flagged key column of the steps it approves, with the flag and the
model's reason (``flag_lines``). A flagged column in an accepted key is
never hidden from the person. The report, assembly-plan.md, ends with
the keys: under each dataset the universe, the test plan, the path of
every attempt and the flags (``key_report_lines``).

A dataset the classification marked X, not relevant to GLD, gets no key
search: the key agent never sees it. It is not merged, and the plan, the
screen and assembly.do show it as "not relevant to GLD (X)" with the
model's reason. The prep chat can put it back with set_assembly_step
restore, and it is then U. When no dataset is relevant there is no plan.
Only X datasets are outside the plan: a person who drops a dataset in the
prep chat marks it X with that reason.

A survey with one relevant dataset gets a ONE-DATASET PLAN: the master
with its key, and no step (``one_dataset``). There is nothing to merge.
assembly.do opens the dataset, applies its duplicate rules, and saves it
as the assembled dataset. Stata runs it as any plan: the check run, a
typed yes, and the final run that saves. There is no keep question. A
master with no key still has no plan, and Stata does not start.

No model call happens here. The one model session is the key agent's, and
the pipeline asks before it starts.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import dataset_classification as dc
import duplicate_agent
import key_agent
import key_columns
import key_tools
import link_evidence
import stata_run
import template_locals
from short_paths import durable_text, resolved

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

JSON_NAME = "assembly-plan.json"
MD_NAME = "assembly-plan.md"
UNIQUE_ID_JSON_NAME = "unique-id-findings.json"
UNIQUE_ID_MD_NAME = "unique-id-findings.md"
DO_NAME = "assembly.do"
# The name Stata saves the assembled dataset under, in the durable
# Work/harmonization-prep/assembly folder (stata_run.durable_save_dir).
DATA_NAME = stata_run.DATA_NAME
# The files of this step in the prep folder, Work/harmonization-prep.
# assembled.dta is in the list for one reason: the pandas run of an older
# version saved it beside the reports, and a stale copy would read as
# current. Nothing writes it there now: Stata saves it one level down, in
# the assembly folder.
OUTPUT_NAMES = (JSON_NAME, MD_NAME, UNIQUE_ID_JSON_NAME, UNIQUE_ID_MD_NAME,
                *duplicate_agent.OUTPUT_NAMES, DO_NAME, DATA_NAME)

# What the plan expects one step to do to the row count.
ONE_TO_ONE = "1:1"
MANY_TO_ONE = "m:1"
ONE_TO_MANY = "1:m"
ROWS_ADD = "rows add"


# ---------------------------------------------------------------------------
# the classification, re-read into the entries the append rule needs
# ---------------------------------------------------------------------------


def plan_entries(records: list[dict], classification: dict,
                 vocabulary: dict | None = None) -> list[dict]:
    """The dataset records joined to their classification words.

    ``dataset_classification.append_groups`` needs the module words and
    the period word of each dataset. The classification report keeps the
    classification STRING, so the words are read out of it again here
    with the same vocabulary the classification step used. Reading it
    twice is cheaper than storing a parsed form that can drift.
    """
    vocabulary = vocabulary or dc.load_vocabulary()
    said = {str(row["dataset"]): str(row["classification"])
            for row in classification.get("rows") or []}
    entries = []
    for record in records:
        check = dc.check_classification(said.get(record["file"], ""),
                                        vocabulary)
        modules, subsets, periods, structures = [], [], [], []
        for word in check["words"]:
            kind = dc.word_kind(word, vocabulary)
            if kind in ("modules", "whole"):
                modules.append(word.lower())
            elif kind == "subsets":
                subsets.append(word.lower())
            elif kind == "periods":
                periods.append(word.lower())
            elif kind == "structures":
                structures.append(word.lower())
        entries.append({
            "file": record["file"],
            "rows": record["rows"],
            "facts": record["facts"],
            "variable_names": record["variable_names"],
            "period_variable": record.get("period_variable"),
            "period_value": record.get("period_value"),
            "classification": check["text"],
            "module_words": tuple(sorted(modules)),
            "subset_words": tuple(sorted(subsets)),
            "period_word": periods[0] if periods else "",
            "structure_words": tuple(sorted(structures)),
        })
    return entries


def _word_rank(member: dict) -> tuple[str, float] | None:
    key = dc.period_key(member.get("period_word") or "")
    return None if key is None else (key[0], float(key[1]))


def _value_rank(member: dict) -> tuple[str, float] | None:
    return dc.period_value_key(member.get("period_value"))


def period_order(members: list[dict]) -> tuple[list[dict], bool]:
    """(the members in period order, whether the order could be read).

    The classification word first, the constant period column second. A
    reader is used only when it places EVERY member on ONE scale: a month
    cannot be ordered against a quarter, and text cannot be ordered
    against a number. When neither reader works the members come back in
    file name order and the caller says so on the screen, because an
    append in the wrong order puts the wrong period first and nothing on
    the screen would show it.
    """
    for rank_of in (_word_rank, _value_rank):
        ranked = [(rank_of(member), member) for member in members]
        if any(rank is None for rank, _ in ranked):
            continue
        if len({rank[0] for rank, _ in ranked}) != 1:
            continue
        ordered = sorted(ranked, key=lambda pair: (pair[0][1],
                                                   pair[1]["file"]))
        return [member for _, member in ordered], True
    return sorted(members, key=lambda m: m["file"]), False


def master_group(entries: list[dict], master: str) -> list[dict]:
    """The append group the master belongs to, or an empty list."""
    groups = [g for g in dc.append_groups(entries)
              if any(member["file"] == master for member in g)]
    if not groups:
        return []
    return sorted(groups, key=lambda g: (-len(g), g[0]["file"]))[0]


# ---------------------------------------------------------------------------
# the plan
# ---------------------------------------------------------------------------


def _constant_value(reader, dataset: str, column: str):
    """(True, the one value) when a column holds one value, else (False, None).

    Missing values are left out. The value stays in code: it tells the
    slices apart and it never reaches a text.
    """
    try:
        values = reader.frame(dataset)[column].dropna().unique()
    except Exception:  # noqa: BLE001 - a file Stata will report
        return False, None
    if len(values) != 1:
        return False, None
    value = values[0]
    return True, (value.item() if hasattr(value, "item") else value)


def period_values(members: list[dict], reader, column: str) -> list | None:
    """The constant value of ``column`` in each member, or None.

    None when a member does not hold the column as one value.
    """
    if not column:
        return None
    values = []
    for member in members:
        constant, value = _constant_value(reader, member["file"], column)
        if not constant:
            return None
        values.append(value)
    return values


def _shared_period_column(members: list[dict], reader,
                          master_record: dict | None = None) -> str:
    """The period column every member carries as a constant, or "".

    Two month slices of one file are each unique on the household and the
    person. After the append they are not, because the same person is in
    both months. The period column is what separates them, so the key of
    the appended master carries it. Without this the plan would claim a
    1:1 merge that is really m:1.

    The model chooses the column, and no word list does. A column is a
    candidate only when the universe of the master's key record holds it
    with the role ``key_columns.PERIOD`` and no block, and
    ``key_tools.decide_column`` allows it on the values, so the block on
    fractional values holds here too. A person's decision in that row
    lifts the block, as everywhere else. A candidate must be in every
    member and hold one value in each. When several candidates pass, the
    ones whose values tell every slice apart come first, then the
    universe order.
    """
    universe = (master_record or {}).get("universe") or []
    if not master_record or not members:
        return ""
    master = str(master_record.get("dataset") or members[0]["file"])
    role = str(master_record.get("dataset_role")
               or key_columns.OBSERVATIONAL)
    passed: list[tuple[str, list]] = []
    for row in universe:
        column = str(row.get("variable") or "")
        if not column or row.get("role") != key_columns.PERIOD:
            continue
        if row.get("block"):
            continue
        try:
            found = key_tools.decide_column(
                reader, master, column, key_columns.PRIMARY_KEY, role,
                role=key_columns.PERIOD, reason=str(row.get("reason") or ""),
                overridden=bool(row.get("person_decision")
                                or row.get("source") == key_agent.FROM_PERSON))
        except Exception:  # noqa: BLE001 - a column the reader cannot read
            continue
        if not found.allowed:
            continue
        if not all(column in dict(reader.columns(member["file"]))
                   for member in members):
            continue
        values = period_values(members, reader, column)
        if values is None:
            continue
        passed.append((column, values))
    if not passed:
        return ""
    apart = [column for column, values in passed
             if len(set(values)) == len(values)]
    return apart[0] if apart else passed[0][0]


def step_keys(step: dict) -> tuple[list[str], list[str]]:
    """(the master's key columns, the using file's key columns) of a step.

    The two lists pair by position. A step written before a key could
    carry two names holds ``key`` alone, and then both sides use it.
    """
    left = [str(c) for c in (step.get("left_key") or step.get("key") or [])]
    right = [str(c) for c in (step.get("right_key") or left)]
    return left, right


def renamed_keys(step: dict) -> list[tuple[str, str]]:
    """(the using file's name, the master's name) of each renamed column."""
    left, right = step_keys(step)
    return [(r, l) for l, r in zip(left, right) if l != r]


def key_cell(step: dict) -> str:
    """The key as the table shows it: the master's columns = the using
    file's columns, ``hhid pid = hhid line``, or the names once when the
    two sides share them."""
    left, right = step_keys(step)
    return key_agent.join_pairs(left, right)


def using_columns(step: dict, reader) -> set[str]:
    """The using file's columns as the join meets them.

    The columns the step drops are gone, and the renamed key columns
    carry the master's names.
    """
    try:
        names = [name for name, _ in reader.columns(step["input"])]
    except Exception:  # noqa: BLE001 - Stata reports a file it cannot read
        return set()
    rename = dict(renamed_keys(step))
    dropped = set(step.get("using_columns_dropped") or [])
    return {rename.get(name, name) for name in names if name not in dropped}


def _type_fixes(reader, using_file: str, columns: list[str],
                source_of: dict[str, str],
                rename: dict[str, str] | None = None) -> list[dict]:
    """The key columns that do not line up across the two files.

    Measured before anything runs, so the do-file carries the fix before
    Stata runs it.

    ``source_of`` maps a column to the file the running master got it
    from. A step deeper in the plan joins on a column the master file
    does not hold: the job roster meets a master that took pid from the
    person roster. The comparison has to read pid in the person roster,
    because the master file has no pid to compare. ``rename`` maps a
    master key column to the using file's name for it, when the two
    differ. The fix carries the master's name, because the using file's
    column is renamed before the fix runs.
    """
    rename = dict(rename or {})
    fixes = []
    for column in columns:
        master_file = source_of.get(column)
        if not master_file:
            continue
        try:
            found = key_tools.compare_columns(reader, master_file, using_file,
                                              column,
                                              rename.get(column, column))
        except KeyError:
            continue
        mixed = bool(found["one_side_is_text_and_the_other_a_number"])
        zeros = bool(found["leading_zeros_a"]) != bool(found["leading_zeros_b"])
        if not (mixed or zeros):
            continue
        fixes.append({
            "column": column,
            **({"using_column": rename[column]}
               if rename.get(column, column) != column else {}),
            "type_mismatch": mixed,
            "leading_zero_mismatch": zeros,
            "width": int(found["leading_zero_width"]),
            "dtype_master": found["dtype_a"],
            "dtype_using": found["dtype_b"],
            "distinct_values_shared": found["distinct_values_shared"],
            "distinct_values_shared_as_text":
                found["distinct_values_shared_as_text"],
        })
    return fixes


def _fillable_columns(reader, using_file: str, both: list[str],
                      source_of: dict[str, str]) -> dict:
    """Split the columns both files carry into the ones the step fills.

    Filling a row from the using file writes that file's value into the
    master's column. That is right when the two files store the column
    the same way. When one side holds a number and the other holds text,
    Stata's merge stops with r(106) on the column, and a replace would
    stop with r(109). Such a column is left alone: the do-file drops the
    using file's copy before the merge, the master keeps its own values,
    a row only the using file holds stays empty there, and the note says
    so.
    """
    fill: list[str] = []
    left: list[dict] = []
    for column in both:
        master_file = source_of.get(column)
        try:
            found = key_tools.compare_columns(reader, master_file,
                                              using_file, column)
        except (KeyError, TypeError):
            fill.append(column)
            continue
        if found["one_side_is_text_and_the_other_a_number"]:
            left.append({"column": column,
                         "dtype_master": found["dtype_a"],
                         "dtype_using": found["dtype_b"]})
        else:
            fill.append(column)
    return {"columns_in_both": fill, "columns_not_filled": left}


def _carry_fixes(steps: list[dict], reader) -> None:
    """Give a later step the fix an earlier step already applied.

    A fix changes the running master. Step 1 can turn the master's hhid
    into the text "01001", and step 2 then joins it against the number
    1001 held in another file. Without this the second join matches
    nothing. The carried fix belongs in the PLAN and not only in the run,
    because the do-file has to give Stata the same instruction.
    """
    made_text: dict[str, int] = {}
    for step in steps:
        here = using_columns(step, reader)
        fixes = {fix["column"]: fix for fix in step.get("fixes") or []}
        for column, width in made_text.items():
            if column not in step["key"] or column not in here:
                continue
            fix = fixes.get(column)
            if fix is None:
                fixes[column] = {"column": column, "type_mismatch": False,
                                 "leading_zero_mismatch": False,
                                 "width": width, "carried": True}
            elif width > int(fix.get("width") or 0):
                fix["width"] = width
        for column, fix in fixes.items():
            made_text[column] = max(made_text.get(column, 0),
                                    int(fix.get("width") or 0))
        step["fixes"] = [fixes[c] for c in step["key"] if c in fixes]


def expected_counts(reader, step: dict, source_of: dict[str, str]
                    ) -> dict | None:
    """The _merge counts the plan expects of one merge, or None.

    ``key_tools.measure_link`` counts the rows of each side that find a
    partner, between the file that brings the master's key columns and
    the using file. Counts only. The numbers describe what the plan
    EXPECTS; Stata's counts are what happened. The two agree when the
    running master at this step holds the rows of that file and nothing
    else, and the comparison is made only then (``expected_differs``).

    A key whose master columns come from more than one file cannot be
    measured on one file, and gives None.
    """
    if step.get("operation") != "merge":
        return None
    left, right = step_keys(step)
    files = {source_of.get(column) for column in left}
    if len(files) != 1 or None in files:
        return None
    left_file = files.pop()
    try:
        link = key_tools.measure_link(reader, left_file, left,
                                      step["input"], right)
    except (KeyError, ValueError):
        return None
    if link["cardinality"] == "m:m":
        return None
    matched = (link["matched_rows_b"] if step.get("expected") == ONE_TO_MANY
               else link["matched_rows_a"])
    return {"measured_between": left_file,
            "merge1": int(link["rows_a"] - link["matched_rows_a"]),
            "merge2": int(link["rows_b"] - link["matched_rows_b"]),
            "merge3": int(matched),
            "cardinality": link["cardinality"]}


def _merge_order(record: dict) -> tuple[int, int, str]:
    """Coarsest level first, then the shortest key, then the file name.

    ``key_agent.merge_rank``, which ``key_agent.place_joins`` orders the
    joins with.
    """
    return key_agent.merge_rank(record)


def no_key_reason(record: dict | None) -> str:
    """Why a dataset has no key, from what was really measured.

    A dataset whose every column was refused is never reported as a
    dataset whose keys were measured and found wanting: nothing was
    measured.
    """
    if not record:
        return "the key agent did not report on it"
    status = key_agent.key_status(record)
    if status == key_agent.NO_UNIVERSE:
        return ("the model submitted no identification universe for it, "
                "and no rule filled in")
    if status == key_agent.NO_CANDIDATE:
        refused = [str(entry.get("column")) for entry in
                   record.get("refused_before_measurement") or []]
        if not record.get("universe") and not refused:
            return ("the model submitted an empty identification universe "
                    "for it, so it holds no column to measure")
        said = ("every column of it was refused as a key column before "
                "anything was measured, so no key could be measured")
        if refused:
            said += " (the refused columns include " + ", ".join(
                refused[:5]) + ")"
        return said
    if status == key_agent.NOT_UNIQUE:
        tried = len(record.get("rejected") or [])
        return (f"the key agent measured {tried or 'its'} candidate key(s), "
                "none of them identifies its rows, and it submitted no key")
    allowed = record.get("allowed_candidates")
    counted = f" {allowed}" if isinstance(allowed, int) else ""
    return (f"the key agent measured none of its{counted} allowed key "
            "column(s)")


def finer_level(record: dict | None, columns: list[str]) -> bool:
    """Whether a dataset sits at a finer level than its join columns.

    It does when its key is unique, and when that key without ``dup_seq``
    is longer than the join columns. A job file keyed on hhid pid quarter
    jobno that joins on hhid pid quarter is one: its merge repeats the
    master's rows on purpose, one row per job. ``record`` is the key
    record as the plan reads it (``key_agent.effective_record``): after
    the code's drop of the exact copies and after the accepted duplicate
    rules. One exact copy, or one job row that the rules resolved, does
    not move a job file to the level of its join. A ``dup_seq`` that
    ``add_sequence`` added only numbers rows that share a key, so it does
    not count. A person module keyed on hhid pid quarter dup_seq is at the
    level of its join, and a job file keyed on hhid pid quarter jobno
    dup_seq is still at the level of its jobs.
    """
    record = record or {}
    key = [str(c) for c in record.get("key") or []
           if str(c) != duplicate_agent.DUP_SEQ]
    return bool(record.get("unique")) and len(key) > len(columns or [])


def counted_after_leave_out(reader, name: str, join: dict,
                            left_out: set[str]) -> dict:
    """One join, counted again after the plan left repeated keys out.

    ``left_out`` holds the datasets whose repeated keys the plan leaves
    out of their merge, and ``reader`` reads the data after that rule. A
    join that reads none of them comes back unchanged. Any other join
    gets the counts of ``key_tools.measure_link`` on the data after the
    rule, in ``measured``. Its counts before the rule stay in
    ``measured_before``, and ``left_out_first`` names the datasets that
    the rule cut. When the code cannot count the join again,
    ``recounted`` is False and the counts stay as they were, with the
    using side unique, as the rule makes it.
    """
    before = dict(join.get("measured") or {})
    files = [str(f) for f in join.get("master_side")
             or before.get("files_a") or [before.get("file_a")] if f]
    whose = sorted((set(files) | {name}) & set(left_out))
    if not whose:
        return join
    try:
        again = key_agent._join_counts(key_tools.measure_link(
            reader, files if len(files) > 1 else files[0],
            list(join.get("master_columns") or []), name,
            list(join.get("columns") or [])))
    except (KeyError, ValueError, IndexError):
        again = None
    if again is None:
        now = dict(before, unique_b=True) if name in left_out else before
    else:
        now = again
    return dict(join, measured=now, measured_before=before,
                left_out_first=whose, recounted=again is not None)


def left_out_first_phrase(join: dict) -> str:
    """``the code left out the repeated keys of p_labor.dta``, or ""."""
    whose = [str(name) for name in join.get("left_out_first") or []]
    if not whose:
        return ""
    said = (whose[0] if len(whose) == 1
            else ", ".join(whose[:-1]) + " and " + whose[-1])
    return "the code left out the repeated keys of " + said


def no_join_entry(name: str, record: dict | None) -> dict:
    """One U dataset with no accepted join, with the measured reason.

    The reason names each refused attempt with its measured reason, and
    why its key step stopped when that is why there was no attempt.
    Counts, names and the model's words only.
    """
    record = record or {}
    attempts = [dict(attempt) for attempt in record.get("join_attempts")
                or []]
    status = key_agent.key_status(record)
    keyless = bool(record) and not record.get("key")
    if not record:
        reason = "the key agent did not report on it"
    elif status == key_agent.NO_UNIVERSE:
        reason = ("its key step stopped with status "
                  f"{key_agent.NO_UNIVERSE}: the model submitted no "
                  "identification universe for it, so no join column could "
                  "be named, and no rule filled in")
    else:
        reason = (f"its key step stopped with status {status}: "
                  + no_key_reason(record) + ". " if keyless else "")
        if not keyless and not record.get("unique") \
                and status == key_agent.NOT_UNIQUE:
            # The best key repeats. The join may still hold, but the
            # person reads why the key step did not end with a unique key.
            tried = len({tuple(row.get("key") or []) for row
                         in record.get("rejected") or []}
                        | {tuple(record.get("key") or [])})
            reason = (f"its key step ended with status {status}: the key "
                      f"agent measured {tried} candidate key(s), none of "
                      "them identifies its rows, and the best of them, "
                      f"{' '.join(record.get('key') or [])}, leaves "
                      f"{int(record.get('duplicates') or 0)} duplicate "
                      "row(s). ")
        if attempts:
            reason += ("No join the measurement accepts: " + "; ".join(
                key_agent.attempt_sentence(attempt) for attempt
                in key_agent.distinct_attempts(attempts)))
        else:
            reason += "The key agent submitted no join for it"
        reason = reason[0].lower() + reason[1:]
    stopped = str((record.get("share") or {}).get("stop") or "")
    if stopped and not attempts:
        reason += f" ({stopped})"
    return {"dataset": name, "status": key_agent.NO_JOIN,
            "reason": reason, "attempts": attempts}


def step_join(join: dict) -> dict:
    """The join a step carries: the submitted join and its measurement.

    After the plan leaves repeated keys out, ``measured`` holds the counts
    after that rule, and ``measured_before``, ``left_out_first`` and
    ``recounted`` say so (``counted_after_leave_out``).
    """
    return {name: (list(join[name]) if isinstance(join.get(name), list)
                   else join.get(name))
            for name in ("from_dataset", "master_side", "master_columns",
                         "columns", "cardinality", "reason", "measured",
                         "flags", "suggested_by", "measured_before",
                         "left_out_first", "recounted")
            if name in join}


def join_evidence(join: dict) -> str:
    """Why two differently named join columns hold the same codes."""
    said = str(join.get("reason") or "").strip().rstrip(".")
    evidence = f"the key agent's reason: {said}" if said else ""
    suggested = str(join.get("suggested_by") or "")
    if suggested and suggested not in evidence:
        evidence += ("; " if evidence else "") + (
            "the code suggested it: " + suggested)
    return evidence


def merge_details(reader, name: str, left: list[str], right: list[str],
                  source_of: dict[str, str]) -> dict:
    """The fields of a merge step that its two keys decide.

    The using file's key columns take the master's names, and a using
    column that already holds one of those names is dropped first,
    because the master's key column wins. The columns both files carry
    and the type fixes are measured here, before anything runs.
    """
    try:
        names = [column for column, _ in reader.columns(name)]
    except Exception:  # noqa: BLE001 - Stata reports a file it cannot read
        names = []
    # One rule for the rename and the drop, shared with the placement of
    # the joins (key_agent.names_after_join).
    held = key_agent.names_after_join(names, left, right)
    dropped = [c for c in names if not held.get(c)]
    after = [held[c] for c in names if held.get(c)]
    details = _fillable_columns(reader, name,
                                [c for c in after if c in source_of
                                 and c not in left], source_of)
    details["fixes"] = _type_fixes(reader, name, left, source_of,
                                   {l: r for l, r in zip(left, right)})
    details["using_columns_dropped"] = dropped
    return details


def _no_shared_value(reader, name: str, key: list[str], placed: list[str],
                     cache: dict | None = None,
                     right: list[str] | None = None) -> str:
    """Why a same-name merge would match no row, or "".

    The merge joins ``name`` on ``key``, a list of columns both sides hold
    under the same names. The running master's rows come from the files
    in ``placed``: the master, the appended slices and the merged files.
    Each of them that holds every key column is measured against ``name``
    with ``key_tools.measure_link``, counts only. When none of them shares
    one value of the key with ``name``, the join matches no row. That is
    the third measured block, and the answer says so in counts. When no
    placed file holds the whole key, nothing can be measured on one file,
    and nothing is blocked: only a measured fact blocks.

    ``right`` names the key columns in ``name`` when they differ from the
    master's names in ``key``. They pair by position.
    """
    right = list(right or key)
    holders = []
    for placed_file in placed:
        try:
            held = dict(reader.columns(placed_file))
        except Exception:  # noqa: BLE001 - a file Stata will report
            continue
        if all(column in held for column in key):
            holders.append(placed_file)
    if not holders:
        return ""
    here = (name, tuple(key), tuple(right), tuple(holders))
    if cache is not None and here in cache:
        return cache[here]
    said = ""
    counted = []
    for holder in holders:
        try:
            measured = key_tools.measure_link(reader, holder, key, name, right)
        except (KeyError, ValueError):
            counted = []
            break
        if measured["distinct_shared"]:
            counted = []
            break
        counted.append((holder, measured))
    if counted:
        rows = int(counted[0][1]["rows_b"])
        said = (f"it would merge on {' '.join(key)}, and the two sides "
                "share no value of it. Measured against "
                f"{', '.join(held for held, _ in counted)}, 0 distinct "
                "values are on both sides, so the merge would match none "
                f"of its {rows} row(s)")
    if cache is not None:
        cache[here] = said
    return said


def _appended_is_unique(master_record: dict, ordered: list[dict],
                        by_key: dict, period_column: str,
                        values: list | None = None) -> bool:
    """Whether the master still holds one row per key after the appends.

    The appends run before any merge, so this is the first thing the
    running master is. Two month slices hold the same people, and the
    appended master repeats hhid pid unless the period column separates
    them and every slice carries a different period value. When anything
    here cannot be shown, the answer is no: a merge planned m:1 onto a
    master that is in fact unique still runs and still gives the right
    rows, and a merge planned 1:1 onto a master that repeats the key
    stops Stata with an error.

    ``values`` are the constant values of the period column in each
    member, in the order of ``ordered``, read by ``period_values``. They
    stay in code.
    """
    if not bool(master_record.get("unique")):
        return False
    if len(ordered) < 2:
        return True
    if not period_column:
        return False
    master_key = list(master_record["key"])
    for member in ordered[1:]:
        record = by_key.get(member["file"])
        if not record or not bool(record.get("unique")):
            return False
        if list(record["key"]) != master_key:
            return False
    if values is None or len(values) != len(ordered):
        return False
    if any(value is None for value in values):
        return False
    return len(set(values)) == len(values)


def appended_start(ordered: list[dict], reader, master_record: dict,
                   by_key: dict) -> dict[str, Any]:
    """The running master after the appends, before any merge.

    ``ordered`` holds the master first and then its period slices, each
    as a dict with its "file". Returns ``{"append_key", "period_column",
    "unique"}``: the master's key with the shared period column when
    slices are appended, and ``_appended_is_unique``. build_plan starts
    from it, and so does the key agent's trial placement
    (``session_start``), so the two cannot start from different masters.
    """
    append_key = list(master_record.get("key") or [])
    period_column = ""
    values = None
    if len(ordered) > 1:
        period_column = _shared_period_column(ordered, reader, master_record)
        values = period_values(ordered, reader, period_column)
        if period_column and period_column not in append_key:
            append_key.append(period_column)
    return {"append_key": append_key, "period_column": period_column,
            "unique": _appended_is_unique(master_record, ordered, by_key,
                                          period_column, values)}


def session_start(reader):
    """The start the key agent's session gives its trial placement.

    ``start(submissions, stack)`` gives (the append key, whether it is
    unique) by ``appended_start``, with the key records the session
    holds and the session's stack: the master first, then its slices.
    The order of the slices does not change the key or the answer.
    """
    def start(submissions: dict, stack: list[str]
              ) -> tuple[list[str], bool]:
        record = submissions.get(stack[0]) if stack else None
        if not record or not record.get("key"):
            return [], False
        found = appended_start([{"file": name} for name in stack], reader,
                               record, submissions)
        return found["append_key"], found["unique"]

    return start


def build_plan(classification: dict, keys: list[dict], records: list[dict],
               reader, vocabulary: dict | None = None,
               links: list[dict] | None = None) -> dict[str, Any]:
    """The ordered steps, in code, from the classification and the joins.

    Returns ``{"master", "master_key", "append_key", "steps", "no_join",
    "not_relevant", ...}``. A dataset the classification
    marked X is in ``not_relevant`` with the model's reason, and nowhere
    else: it is not an append slice and not a step. ``left_out`` stays
    empty: a U dataset is never left out.

    The period slices of the master's module are appended first, as
    before. Then every other relevant dataset, every U, is merged on the
    JOIN the key agent submitted and the code measured (its ``join`` in
    the key record), and on nothing else: the old same-name rule and a
    link ``find_links`` proposed were suggestions to the key agent, and
    ``links`` is not read here. ``key_agent.place_joins`` orders the
    joins against the RUNNING master: a join whose master side comes
    from another U dataset comes after it, and each join gets the
    cardinality it has at its place. A U dataset with no accepted join,
    or with a join that does not fit the running master, is in
    ``no_join`` with its measured reason: it is LEFT OUT, and Stata
    assembles the others. A U dataset that still repeats its join columns
    after its rules, and that is not at a finer level (``finer_level``),
    gets the code's rule ``duplicate_agent.LEAVE_OUT`` on those columns:
    every row of a repeated value stays out of its merge, so each row of
    the master stays once. Nothing is read from a model here: the master
    comes from the classification step's own rule and every join from a
    measurement.
    """
    plan: dict[str, Any] = {
        "master": "", "master_key": [], "master_level": "",
        "append_key": [], "steps": [], "left_out": [], "no_join": [],
        "period_order_read": True, "shared_period_column": "",
        "reason": "", "not_relevant": dc.not_relevant(classification),
    }
    excluded = {gone["dataset"] for gone in plan["not_relevant"]}
    records = [record for record in records
               if record["file"] not in excluded]
    # A dataset whose duplicate rules were accepted is planned after its
    # rules: its key is the resolved key (key_agent.effective_record).
    # The reader must then be the one of the data after the rules.
    resolved = {str(record["dataset"]): record["duplicate_resolution"]
                for record in keys
                if key_agent.resolution_of(record)}
    # The key records before the rules give the reason of a dataset that
    # has no join when the code set its rules (no_join_entry).
    raw = {str(record["dataset"]): record for record in keys}
    keys = [key_agent.effective_record(record) for record in keys]
    by_key = {record["dataset"]: record for record in keys}
    master = str(classification.get("master") or "")
    if not master:
        plan["reason"] = (dc.NO_RELEVANT_SENTENCE if excluded
                          and classification.get("no_relevant_dataset")
                          else "the classification named no master")
        return plan
    master_key_record = by_key.get(master)
    if not master_key_record or not master_key_record["key"]:
        status = key_agent.key_status(master_key_record)
        if status == key_agent.NO_CANDIDATE:
            plan["reason"] = (f"the master {master} has no key, status "
                              f"{status}: "
                              + no_key_reason(master_key_record)
                              + ". Nothing can be joined onto it")
        else:
            plan["reason"] = (f"no key was found for the master {master}, "
                              f"status {status}: "
                              + no_key_reason(master_key_record)
                              + ". Nothing can be joined onto it")
        plan["master"] = master
        return plan

    entries = plan_entries(records, classification, vocabulary)
    by_file = {entry["file"]: entry for entry in entries}
    plan["master"] = master
    plan["master_key"] = list(master_key_record["key"])
    plan["master_level"] = master_key_record["level"]

    group = master_group(entries, master)
    ordered, read = period_order(group) if group else ([], True)
    plan["period_order_read"] = read
    if ordered and ordered[0]["file"] != master:
        # The classification chose the master. When the period order
        # cannot be read the fallback is the file name, which can put
        # another slice first; the master still opens the plan.
        ordered = ([by_file[master]]
                   + [m for m in ordered if m["file"] != master])

    start = appended_start(ordered, reader, master_key_record, by_key)
    append_key = start["append_key"]
    plan["shared_period_column"] = start["period_column"]
    plan["append_key"] = append_key

    # The running master, as the plan builds it. ``source_of`` says which
    # file each column came from, because a step deeper in the plan joins
    # on a column the master file does not hold.
    source_of: dict[str, str] = {}
    number = 0
    in_group = {member["file"] for member in ordered}
    for column, _ in reader.columns(master):
        source_of.setdefault(column, master)
    for member in ordered[1:]:
        for column, _ in reader.columns(member["file"]):
            source_of.setdefault(column, member["file"])

    for member in ordered[1:]:
        number += 1
        plan["steps"].append({
            "n": number,
            "operation": "append",
            "input": member["file"],
            "key": list(append_key),
            "left_key": list(append_key),
            "right_key": list(append_key),
            "expected": ROWS_ADD,
            "level": plan["master_level"],
            "fixes": _type_fixes(reader, member["file"],
                                 [c for c in append_key
                                  if c in dict(reader.columns(member["file"]))],
                                 source_of),
            "reason": ("it is a period slice of the same module as the "
                       "master"),
        })

    running_key = list(append_key)
    running_unique = start["unique"]

    # Every other relevant dataset is U, and it joins the master on the
    # join the key agent submitted and the code measured. Nothing else
    # makes a step: the same names and a proposed link were suggestions.
    joins: dict[str, dict] = {}
    for record in records:
        name = record["file"]
        if name == master or name in in_group:
            continue
        found = by_key.get(name)
        join = (found or {}).get("join")
        if not join:
            # The rules the code set say nothing of the key step, so the
            # reason reads the key record as the key step left it.
            code = (key_agent.resolution_of(raw.get(name)) or {}).get(
                "by_code")
            plan["no_join"].append(no_join_entry(
                name, raw.get(name) if code else found))
            continue
        joins[name] = join
    # A U dataset that still repeats its join columns after its rules,
    # and that is not at a finer level, would repeat rows of the master.
    # The code leaves every row of each repeated value out of its merge,
    # so each row of the master stays once. The rule joins the dataset's
    # duplicate rules, and the plan reads the dataset after it.
    added: dict[str, dict] = {}
    for name, join in list(joins.items()):
        right = [str(c) for c in join.get("columns") or []]
        # Only a join measured 1:m repeats rows of a master that holds its
        # key once. The key agent refuses an m:m join.
        # The level is read after the drop of the exact copies and the
        # accepted rules, as the plan reads the dataset.
        if not right or join.get("cardinality") != ONE_TO_MANY \
                or finer_level(by_key.get(name), right):
            continue
        try:
            frame = reader.frame(name)
            if not duplicate_agent.leaves_rows(frame, right):
                continue
        except Exception:  # noqa: BLE001 - Stata reports a file it cannot read
            continue
        added[name] = duplicate_agent.with_leave_out(
            duplicate_agent.plan_entry(resolved[name])
            if name in resolved else None, name, frame, right,
            set(duplicate_agent.text_columns(reader, name, frame)))
        resolved[name] = added[name]
    if added:
        reader = duplicate_agent.ResolvedReader(reader, {
            name: {"dataset": name, "key": list(entry["rules"][-1]["columns"]),
                   "rules": [entry["rules"][-1]]}
            for name, entry in added.items()})
        # The joins were measured before these rules. Each join that reads
        # a dataset with such a rule is counted again on the data after it,
        # so the plan and assembly.do give the counts of the merge that
        # runs.
        for name, join in list(joins.items()):
            joins[name] = counted_after_leave_out(reader, name, join,
                                                  set(added))
    stack = [master] + [member["file"] for member in ordered[1:]]
    columns: dict[str, list[str]] = {}
    for name in stack + list(joins):
        try:
            columns[name] = [column for column, _ in reader.columns(name)]
        except Exception:  # noqa: BLE001 - Stata reports a file it cannot read
            columns[name] = []
    # Before any 1:m step the master side of a join is counted on the
    # stack, as the session's trial counts it (KeySession.stack_unique).
    counts: dict[tuple[str, ...], bool | None] = {}

    def stack_unique(names: list[str]) -> bool | None:
        here = tuple(names)
        if here not in counts:
            counts[here] = key_tools.stacked_unique(reader, stack, names)
        return counts[here]

    placed, misfits = key_agent.place_joins(joins, by_key, stack,
                                            running_key, running_unique,
                                            columns=columns,
                                            stack_unique=stack_unique)
    # A join can take its master columns from another U dataset, in that
    # dataset's own names. That dataset's merge renamed its join columns
    # to the running master's names, so the step reads them through
    # ``held_as``, as place_joins did. Without it the do-file would say
    # "merge m:1 hhid" after hhid became hhno, and Stata stops with r(111).
    held_as: dict[str, dict[str, str]] = {}
    for name, expected in placed:
        found = by_key[name]
        join = joins[name]
        right = list(join["columns"])
        origin = str(join.get("from_dataset") or "")
        if origin and origin not in stack and origin not in held_as:
            misfits[name] = {
                "status": key_agent.JOIN_DOES_NOT_FIT,
                "reason": ("its join " + key_agent.join_pairs(
                    join["master_columns"], right) + " takes "
                    + " ".join(join["master_columns"]) + f" from {origin}, "
                    f"and {origin} has no join that fits")}
            continue
        left = key_agent.running_names(join, held_as)
        missing = [column or mine for mine, column
                   in zip(join["master_columns"], left)
                   if not column or column not in source_of]
        if missing:
            # place_joins refuses the same join first. This guard keeps a
            # column Stata cannot find out of the do-file in any case.
            misfits[name] = {
                "status": key_agent.JOIN_DOES_NOT_FIT,
                "reason": ("its join " + key_agent.join_pairs(
                    join["master_columns"], right) + " needs "
                    + " ".join(missing) + ", and the running master holds "
                    "no such column at this step")}
            continue
        held_as[name] = key_agent.names_after_join(
            columns.get(name) or right, left, right)
        number += 1
        grain = str(found.get("grain") or found.get("level") or "")
        source = str(join.get("from_dataset") or master)
        step = {
            "n": number,
            "operation": "merge",
            "input": name,
            "key": list(left),
            "left_key": list(left),
            "right_key": list(right),
            "expected": expected,
            "level": grain,
            # The non-key columns both sides carry. The master's value
            # wins on a matched row, and the using file fills a row the
            # master does not have. A column the two files store
            # differently, a number here and text there, is not filled:
            # see _fillable_columns.
            **merge_details(reader, name, left, right, source_of),
            "reason": ("its key is " + " ".join(found.get("key") or right)
                       + f", at the {grain or 'unknown'} level"),
            "join": step_join(join),
        }
        if left != list(join["master_columns"]):
            # The key agent named the columns of another U dataset, and
            # that dataset's merge renamed them. The step joins on the
            # names the running master holds.
            step["join"]["running_columns"] = list(left)
        step["expected_counts"] = expected_counts(reader, step, source_of)
        if left != right:
            # The key carries another name on each side. The link says
            # so for the note, the do-file and the flags, with the
            # model's reason as the evidence.
            step["link"] = {
                "left_dataset": source, "left_key": list(left),
                "right_dataset": name, "right_key": list(right),
                "expected_cardinality": join.get("cardinality"),
                "evidence": join_evidence(join),
                "status": key_agent.NAMES_DIFFER,
                "measured": dict(join.get("measured") or {}),
                "flags": [dict(row) for row in join.get("flags") or []]}
            step["reason"] = ("it is "
                              + (key_columns.with_article(grain) if grain
                                 else "a")
                              + " table keyed on "
                              + " ".join(found.get("key") or right)
                              + ", and it joins "
                              + key_agent.join_pairs(left, right) + " "
                              + ("from the master" if source == master
                                 else "from " + source)
                              + renamed_by_sentence(step, "; "))
        plan["steps"].append(step)
        for column in using_columns(step, reader):
            source_of.setdefault(column, name)
    for name, gone in misfits.items():
        plan["no_join"].append({
            "dataset": name, "status": gone["status"],
            "reason": gone["reason"],
            "join": step_join(joins[name]),
            "attempts": [dict(a) for a in
                         (by_key.get(name) or {}).get("join_attempts") or []]})
    order = {record["file"]: index for index, record in enumerate(records)}
    plan["no_join"].sort(key=lambda gone: order.get(gone["dataset"], 0))

    _carry_fixes(plan["steps"], reader)
    if resolved:
        # The rules of each dataset the plan reads, in the order of the
        # do-file: the master first, then the input of each step.
        plan["duplicate_rules"] = duplicate_agent.ordered_entries(
            resolved, master, plan["steps"])
    return plan


# ---------------------------------------------------------------------------
# the plan, measured again with counts only (the prep chat's check)
# ---------------------------------------------------------------------------


def _stacked_duplicates(reader, files: list[str], columns: list[str]
                        ) -> int | None:
    """How many rows of several files together repeat a key. Counts only.

    A row repeats the key when an earlier row holds the same combination.
    A combination with a missing value counts as one more value, as
    drop_duplicates and Stata count it. None when a file lacks a key
    column or cannot be read.
    """
    if not columns:
        return None
    seen: set = set()
    missing = 0
    repeated = 0
    for name in files:
        try:
            frame = reader.frame(name)
        except Exception:  # noqa: BLE001 - an unreadable file proves nothing
            return None
        if any(column not in frame.columns for column in columns):
            return None
        for combo in key_tools._combinations(frame, columns):
            if combo is None:
                missing += 1
                repeated += missing > 1
                continue
            if combo in seen:
                repeated += 1
            seen.add(combo)
    return repeated


def _stacked_unique(reader, files: list[str], columns: list[str]) -> bool:
    """Whether the rows of several files together hold each key once.

    The appends stack the master and its period slices. The count is
    ``key_tools.stacked_unique``, which the placement of the joins uses
    too. When the counts cannot show it, the answer is no.
    """
    return bool(key_tools.stacked_unique(reader, files, columns))


def measure_plan(plan: dict, reader, keys: list[dict] | None = None
                 ) -> dict[str, Any]:
    """Walk the plan against the running master, with counts only.

    The prep chat calls this before it asks about a change. Nothing is
    merged and nothing is written. Each merge is judged by the uniqueness
    of its two sides, as build_plan judges it: the using side on the
    using file, and the master side on the files the master's rows come
    from, until a 1:m step multiplies them. After that the running key
    decides, as in build_plan. A step where neither side is unique is m:m.
    A step whose key column is missing on one side is broken. A step whose
    two sides share no value of the key matches no row, as build_plan
    measures it with ``_no_shared_value``.

    Every merge step's ``expected`` becomes the cardinality the counts
    give, and its expected _merge counts are measured again. Returns
    ``{"m_to_m", "no_overlap", "broken", "changed_expectations"}``.
    """
    out: dict[str, Any] = {"m_to_m": [], "no_overlap": [], "broken": [],
                           "changed_expectations": []}
    master = str(plan.get("master") or "")
    if not master:
        return out
    by_key = {str(record.get("dataset")): key_agent.effective_record(record)
              for record in keys or []}
    steps = plan.get("steps") or []
    source_of: dict[str, str] = {}
    for column, _ in reader.columns(master):
        source_of.setdefault(column, master)
    stacked = [master]
    for step in steps:
        if step.get("operation") != "append":
            continue
        stacked.append(step["input"])
        try:
            for column, _ in reader.columns(step["input"]):
                source_of.setdefault(column, step["input"])
        except Exception as exc:  # noqa: BLE001 - one sentence, not a crash
            out["broken"].append({"input": step["input"],
                                  "error": f"{step['input']} could not be "
                                           f"read: {type(exc).__name__}"})
    running_key = list(plan.get("append_key") or plan.get("master_key")
                       or [])
    # The rows the appends repeat on their key, counted on the raw files
    # after each append. The panel of the prep chat shows the count.
    appended = [step for step in steps if step.get("operation") == "append"]
    for place, step in enumerate(appended, 2):
        step["duplicates_on_the_key"] = _stacked_duplicates(
            reader, stacked[:place], running_key)
    running_unique = _stacked_unique(reader, stacked, running_key)
    multiplied = False
    placed = list(stacked)
    for step in steps:
        if step.get("operation") != "merge":
            continue
        name = step["input"]
        left, right = step_keys(step)
        try:
            using_names = [column for column, _ in reader.columns(name)]
        except Exception as exc:  # noqa: BLE001
            out["broken"].append({"input": name,
                                  "error": f"{name} could not be read: "
                                           f"{type(exc).__name__}"})
            continue
        gone = [column for column in right if column not in using_names]
        if gone or len(left) != len(right) or not left:
            out["broken"].append({
                "input": name,
                "error": (f"{name} has no column named " + ", ".join(gone)
                          if gone else "the two sides of the key have a "
                          "different number of columns")})
            continue
        absent = [column for column in left if column not in source_of]
        if absent:
            out["broken"].append({
                "input": name,
                "error": ("the master holds no column named "
                          + ", ".join(absent) + " at this step")})
            continue
        using_unique = bool(key_tools.measure_key(reader, name,
                                                  right)["unique"])
        if not multiplied and all(source_of[column] in stacked
                                  for column in left):
            master_unique = _stacked_unique(reader, stacked, left)
        else:
            master_unique = (running_unique
                             and set(running_key) <= set(left))
        word = key_tools.cardinality_word(master_unique, using_unique)
        if word == "m:m":
            out["m_to_m"].append({
                "input": name,
                "error": (f"neither the running master nor {name} is unique "
                          "on " + key_cell(step) + ", so the join would be "
                          "m:m and would invent rows")})
            continue
        apart = _no_shared_value(reader, name, left, placed, right=right)
        if apart:
            out["no_overlap"].append({"input": name, "error": apart})
            continue
        placed.append(name)
        if step.get("expected") != word:
            out["changed_expectations"].append(
                f"{name} is {word}, not {step.get('expected')}")
            step["expected"] = word
        step["expected_counts"] = expected_counts(reader, step, source_of)
        if word == ONE_TO_MANY:
            record = by_key.get(name) or {}
            # The running master holds the key of this dataset in the
            # master's names: its merge renamed the join columns, as
            # key_agent.place_joins reads it.
            key = list(record.get("key") or right)
            held = key_agent.names_after_join(key, left, right)
            running_key = [held.get(column) or column for column in key]
            running_unique = (bool(record.get("unique")) if record.get("key")
                              else using_unique)
            multiplied = True
        for column in using_columns(step, reader):
            source_of.setdefault(column, name)
    return out


def plan_fingerprint(plan: dict, keep: bool = True) -> str:
    """One checksum over everything that decides what the plan does.

    The do-file and each Stata run carry the fingerprint of the plan they
    were made from. Equal fingerprints mean the files agree; a different
    one means a file is stale. The keep rules are part of the plan,
    because they change what Stata keeps. ``keep=False`` leaves them out:
    the counts of a check run still describe the steps while only the
    keep rules have changed since.
    """
    shape = {
        "master": plan.get("master") or "",
        "master_key": list(plan.get("master_key") or []),
        "append_key": list(plan.get("append_key") or []),
        "steps": [
            {"n": step.get("n"), "operation": step.get("operation"),
             "input": step.get("input"), "key": list(step.get("key") or []),
             **_extra_shape(step, keep),
             "expected": step.get("expected"),
             "fixes": [{"column": fix.get("column"),
                        "width": fix.get("width"),
                        "type_mismatch": fix.get("type_mismatch"),
                        "leading_zero_mismatch": fix.get(
                            "leading_zero_mismatch")}
                       for fix in step.get("fixes") or []],
             "columns_not_filled": [left.get("column") for left
                                    in step.get("columns_not_filled") or []]}
            for step in plan.get("steps") or []],
        "left_out": sorted(str(gone.get("dataset"))
                           for gone in plan.get("left_out") or []),
    }
    if plan.get("not_relevant"):
        # Only when there is one, so a plan written before position X
        # existed keeps its fingerprint.
        shape["not_relevant"] = sorted(str(gone.get("dataset"))
                                       for gone in plan["not_relevant"])
    if plan.get("no_join"):
        # The same for the U datasets with no join.
        shape["no_join"] = sorted(str(gone.get("dataset"))
                                  for gone in plan["no_join"])
    if plan.get("duplicate_rules"):
        # The same for the duplicate rules: a changed rule changes what
        # Stata keeps.
        shape["duplicate_rules"] = [
            {"dataset": entry.get("dataset"),
             "key": list(entry.get("key") or []),
             "rules": entry.get("rules") or [],
             "resolved_key": list(entry.get("resolved_key") or [])}
            for entry in plan["duplicate_rules"]]
    text = json.dumps(shape, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _extra_shape(step: dict, keep: bool = True) -> dict:
    """The fields a step adds to the fingerprint only when they are used.

    A step that joins on the same names on both sides, drops nothing and
    has no keep rule gives the fingerprint it gave before those fields
    existed, so a plan written then does not read as stale now.
    """
    extra: dict = {}
    left, right = step_keys(step)
    if right != left:
        extra["right_key"] = right
    dropped = list(step.get("using_columns_dropped") or [])
    if dropped:
        extra["using_columns_dropped"] = dropped
    rule = step_keep(step) if keep else None
    if rule:
        extra["keep"] = list(rule)
    return extra


# ---------------------------------------------------------------------------
# the keep rule after each merge
# ---------------------------------------------------------------------------

# The four answers a person may type. Each one keeps the matched rows: a
# rule that drops them is not a merge.
KEEP_CHOICES = ((3,), (1, 3), (2, 3), (1, 2, 3))
KEEP_FORMS = "3, 1 3, 2 3 or 1 2 3"


def parse_keep(answer: Any) -> tuple[int, ...] | None:
    """The keep rule a person typed, or None when it is not one of four.

    "3", "1 3", "2 3" and "1 2 3" in any order, with spaces or commas
    between the numbers. A number twice, a number other than 1, 2 or 3,
    a word, or an empty answer is refused.
    """
    text = str(answer or "").strip()
    if not text:
        return None
    parts = [part for part in re.split(r"[\s,]+", text) if part]
    if not parts or any(part not in ("1", "2", "3") for part in parts):
        return None
    numbers = tuple(sorted(int(part) for part in parts))
    if len(set(numbers)) != len(numbers):
        return None
    return numbers if numbers in KEEP_CHOICES else None


def step_keep(step: dict) -> tuple[int, ...] | None:
    """The keep rule a step carries, or None when none is chosen yet."""
    value = step.get("keep")
    if not value:
        return None
    try:
        numbers = tuple(sorted(int(number) for number in value))
    except (TypeError, ValueError):
        return None
    return numbers if numbers in KEEP_CHOICES else None


def keep_text(keep) -> str:
    """A keep rule as a person types it: ``1 3``."""
    return " ".join(str(number) for number in keep)


def keep_command(keep) -> str:
    """The Stata line of one keep rule."""
    return ("keep if inlist(_merge, "
            + ", ".join(str(number) for number in keep) + ")")


def suggest_keep(step: dict, roles: dict[str, str] | None = None
                 ) -> tuple[tuple[int, ...], str]:
    """(the suggested keep rule, why) for one merge step.

    Only a suggestion. It is shown beside the question and never applied
    without a typed answer. It comes from the join's cardinality and the
    role of the using file.
    """
    name = step["input"]
    role = (roles or {}).get(name, key_columns.OBSERVATIONAL)
    expected = step.get("expected")
    if expected == ONE_TO_MANY:
        return (1, 2, 3), (f"A 1:m merge gives one row per row of {name}. "
                           "Keeping every row loses no record. Drop a group "
                           "only when you know why it has no partner.")
    if role in key_columns.LOOKUP_ROLES:
        return (1, 3), (f"{name} is {key_columns.with_article(role.replace('_', ' '))} "
                        "table. 1 3 keeps every survey row and drops the "
                        f"rows of {name} that match no survey row.")
    return (1, 3), ("1 3 keeps every row of the master and drops the rows "
                    f"of {name} that match no row of the master.")


# ---------------------------------------------------------------------------
# the do-file
# ---------------------------------------------------------------------------


def _using_names(number: int, columns: list[str]) -> dict[str, str]:
    """The name the using file's copy of each column takes in one step.

    Both sides of the join hold the column, so one of the two has to be
    renamed before they meet. Stata allows 32 characters in a variable
    name, so the name is cut to 32.

    The name carries the step number. A survey column already named this
    way would collide, and Stata stops with an error there rather than
    write a wrong value.
    """
    names: dict[str, str] = {}
    for column in columns:
        name = f"_u{number}_{column}"[:32]
        while name in names.values():
            name = name[:30] + f"{len(names):02d}"
        names[column] = name
    return names


def _count(expression: str) -> str:
    """A Stata count as whole-number text, however large it is."""
    return f'string({expression}, "%20.0f")'


def do_file_text(plan: dict, stata_dir: Path, save_dir: Path,
                 survey_id: str = "", stamp: str = "") -> str:
    """The Stata do-file that runs the plan, step by step.

    It opens with the GLD template's section 1.1 and section 1.2, filled
    in with the survey's real folders, with the template's local names in
    the template's order (``template_locals``). Section 1.3 follows: the
    path_prep local, then one comment per step, saying what it does and
    why, and the step's code. Every raw file is read as
    "`path_in_stata'/<file>.dta". The keys and the order are the plan's.
    Each step writes its counts to the log on a GLD_STEP line, and each
    merge applies its keep rule before it drops _merge. The last line
    saves the assembled dataset in "`path_prep'/assembly", which is
    ``save_dir``, the survey's durable Work/harmonization-prep/assembly.
    The lines right before it create that folder, so a person can run the
    file by hand before any final run did (``stata_run.mkdir_lines``).
    A harmonizer can paste section 1.3 into a template do-file unchanged.
    """
    stamp = stamp or datetime.now().strftime("%Y-%m-%d %H:%M")
    master = plan.get("master") or ""
    section, prep_lines, work = template_locals.lines(stata_dir, save_dir)
    lines = [
        "* " + "=" * 68,
        f"* assembly.do - {survey_id or 'this survey'}",
        f"* Written by harmonization-prep on {stamp}.",
        "* Sections 1.1 and 1.2 are the GLD harmonization template's, with",
        "* this survey's folders. Section 1.3 holds the assembly plan: every",
        "* append and merge, in plan order, with the plan's keys. Each step",
        "* writes its counts to the log on a line that starts with GLD_STEP.",
        "* After each merge it counts _merge == 1, 2 and 3, applies the keep",
        "* rule the person typed, and drops _merge. Stata saves the assembled",
        "* dataset in the survey's Work/harmonization-prep/assembly folder,",
        "* and first creates that folder when it is missing.",
        "* " + "=" * 68,
        "",
        *_left_out_head(plan),
        *section,
        "",
        template_locals.HEAD_13,
        "",
        *prep_lines,
        "",
    ]
    if not master:
        lines += _comment_lines("There is no plan: "
                                + (plan.get("reason") or "no master")) + [""]
        lines += not_relevant_lines(plan)
        return "\n".join(lines)
    if not plan.get("master_key") and plan.get("reason"):
        # The reason names the status of the master's key record, such
        # as no_universe_from_model, so the do-file says why too.
        lines += _comment_lines("There is no plan: " + plan["reason"]
                                + ".") + [""]
    lines += [
        f"* The master is {master}. Its key is "
        + (" ".join(plan.get("master_key") or []) or "(none)") + ".",
        f'use "`path_in_stata\'/{master}", clear',
        *(duplicate_agent.do_lines(duplicate_agent.entry_of(plan, master))
          if duplicate_agent.entry_of(plan, master) else []),
        f'display "GLD_MASTER ROWS " {_count("_N")}',
        "",
    ]
    steps = plan.get("steps") or []
    appends = [step for step in steps if step["operation"] == "append"]
    for step in steps:
        # The appends can widen the key: two month slices need the month
        # column to stay unique. Say so once, where it happens.
        if appends and step["operation"] == "merge" \
                and step["n"] == appends[-1]["n"] + 1:
            lines += ["* After the appends the key of the master is "
                      + " ".join(plan.get("append_key") or []) + ".", ""]
        lines += _do_step(step, duplicate_agent.entry_of(plan,
                                                         step["input"]),
                          plan=plan)
    for gone in plan.get("left_out") or []:
        lines += _comment_lines(left_out_sentence(gone))
    if plan.get("left_out"):
        lines.append("")
    lines += not_relevant_lines(plan)
    if not saves_a_dataset(plan):
        # Saving the master under another name would look like an
        # assembled dataset that nothing was assembled into.
        lines += ["* The plan holds no step, so there is nothing to assemble "
                  "and nothing to save.", ""]
        return "\n".join(lines)
    if one_dataset(plan):
        # One relevant dataset is the whole survey. It is saved as the
        # assembled dataset, so the harmonization reads one file name for
        # every survey.
        lines += _comment_lines(one_dataset_sentence(plan)) + [""]
    lines += [f'display "GLD_FINAL ROWS " {_count("_N")} " COLUMNS " '
              f'{_count("c(k)")}',
              "* Stata creates the output folder when it is missing, one "
              "level per line.",
              "* capture hides the error of a level that exists.",
              *stata_run.mkdir_lines(work),
              stata_run.FINAL_SAVE, ""]
    return "\n".join(lines)


def compact_assembly(plan: dict) -> str:
    """Section 1.3's body for the final harmonization do-file.

    The caller defines ``path_in_stata`` and handles the final save. This
    renderer reads the approved plan without changing it or calling a
    model. It requires a complete plan and an explicit keep rule for
    every merge; the exporter checks the saved run and its fingerprint.
    A bare ``build_plan`` result is accepted, but a result carrying a
    status must be assembled. Invalid plans raise ``ValueError``.

    A plan that leaves datasets out with no join is accepted: prep saved
    ``assembled.dta`` without them, and the body opens with one comment
    line that names them (``no_join_names``). ``left_out`` and ``reason``
    still refuse the plan. ``reason`` says that there is no plan at all,
    and ``left_out`` is the field of the plans before 2026-09-19, which
    the plan no longer writes.

    Transformations come from the same step and duplicate renderers as
    the diagnostic prep do-file. Temporary saves remain where a using
    dataset needs preparation; prep reports and the assembled save do
    not belong in this body.
    """
    if not isinstance(plan, dict):
        raise ValueError("The assembly plan must be an object.")
    if "status" in plan and plan["status"] != "assembled":
        raise ValueError("The assembly plan has not been assembled.")
    if not plan.get("master") or not plan.get("master_key"):
        raise ValueError("The assembly plan needs a master and its key.")
    if any(plan.get(name) for name in ("left_out", "reason")):
        raise ValueError("The assembly plan is incomplete.")
    gone = no_join_names(plan)
    steps = plan.get("steps") or []
    if not isinstance(steps, list):
        raise ValueError("The assembly steps must be a list.")
    merging = False
    for number, step in enumerate(steps, 1):
        if not isinstance(step, dict) or step.get("n") != number:
            raise ValueError("The assembly steps must be numbered in order.")
        if not step.get("input"):
            raise ValueError(f"Assembly step {number} needs its input.")
        operation = step.get("operation")
        if operation not in ("append", "merge"):
            raise ValueError(f"Assembly step {number} has an unknown operation.")
        if operation == "append":
            if merging:
                raise ValueError("Assembly appends must precede merges.")
            continue
        merging = True
        left, right = step_keys(step)
        if not left or len(left) != len(right):
            raise ValueError(f"Assembly step {number} needs matching join keys.")
        if step.get("expected") not in (ONE_TO_ONE, MANY_TO_ONE, ONE_TO_MANY):
            raise ValueError(f"Assembly step {number} has an invalid cardinality.")
        if step_keep(step) is None:
            raise ValueError(f"Assembly step {number} needs an approved keep rule.")
    for entry in duplicate_agent.read_by_plan(plan):
        if not entry.get("key") or not entry.get("resolved_key") \
                or not entry.get("rules"):
            raise ValueError("The assembly plan has incomplete duplicate rules.")
        if any(rule.get("rule") not in duplicate_agent.ALL_RULES
               for rule in entry["rules"]):
            raise ValueError("The assembly plan has an unknown duplicate rule.")

    master = plan["master"]
    lines = _comment_lines(no_join_comment(gone))
    lines += [f"* Load the master dataset, {master}.",
              f'use "`path_in_stata\'/{master}", clear']
    rules = duplicate_agent.entry_of(plan, master)
    if rules:
        lines += duplicate_agent.do_lines(rules, diagnostics=False)
    lines.append("")
    for step in steps:
        lines += _do_step(step, duplicate_agent.entry_of(plan, step["input"]),
                          diagnostics=False)
    return "\n".join(lines)


def no_join_names(plan: dict) -> list[str]:
    """The datasets that a saved plan leaves out of assembled.dta with no
    join to the master, in plan order.

    Since 2026-10-29 Stata runs such a plan and saves the other datasets,
    so the harmonization reads that assembled.dta. Raises ``ValueError``
    when ``no_join`` holds an entry that is not such a dataset: no name,
    a status other than no_join or join_does_not_fit, a name twice, or
    the master or the input of a step. The plans of 2026-10-29 also carry
    ``incomplete``, which then only repeats that ``no_join`` has an
    entry. An ``incomplete`` with no entry in ``no_join`` raises.
    """
    taken = {str(plan.get("master") or "")} | {
        str(step.get("input")) for step in plan.get("steps") or []
        if isinstance(step, dict)}
    names: list[str] = []
    for gone in plan.get("no_join") or []:
        name = str(gone.get("dataset") or "") if isinstance(gone, dict) \
            else ""
        status = gone.get("status") if isinstance(gone, dict) else None
        if not name or name in taken or name in names \
                or status not in (key_agent.NO_JOIN,
                                  key_agent.JOIN_DOES_NOT_FIT):
            raise ValueError("The assembly plan leaves out a dataset for a "
                             "reason other than a missing join.")
        names.append(name)
    if plan.get("incomplete") and not names:
        raise ValueError("The assembly plan is incomplete.")
    return names


def _names_said(names: list[str]) -> str:
    """``a.dta``, ``a.dta and b.dta``, ``a.dta, b.dta and c.dta``."""
    return (names[0] if len(names) == 1
            else ", ".join(names[:-1]) + " and " + names[-1])


def no_join_comment(names: list[str]) -> str:
    """The comment of the exported do-file that names the datasets left
    out with no join, or "". ``p_educ.dta and p_labor.dta have no join to
    the master, so this file does not merge them. Their variables are not
    in the data.``"""
    if not names:
        return ""
    if len(names) == 1:
        return (f"{names[0]} has no join to the master, so this file does "
                "not merge it. Its variables are not in the data.")
    return (f"{_names_said(names)} have no join to the master, so this "
            "file does not merge them. Their variables are not in the data.")


def no_join_flag(plan: dict) -> str:
    """The one flag line at the start of a harmonization run on a plan
    that leaves datasets out with no join, or "".

    ``assembled.dta leaves out 3 datasets with no join to the master:
    p_educ.dta, p_labor.dta, p_health.dta. Their variables are not in the
    data.`` A plan that ``no_join_names`` refuses gives "": the payload
    then stops with its own reason.
    """
    try:
        names = no_join_names(plan)
    except ValueError:
        return ""
    if not names:
        return ""
    count = "1 dataset" if len(names) == 1 else f"{len(names)} datasets"
    their = "Its variables are" if len(names) == 1 else "Their variables are"
    return (f"{DATA_NAME} leaves out {count} with no join to the master: "
            f"{', '.join(names)}. {their} not in the data.")


def fix_sentence(fix: dict) -> str:
    """What is wrong with one key column, and what is done about it.

    One text, used by the note under the table and by the comment in the
    do-file, so a person reads the same words in both places.
    """
    column = fix["column"]
    width = int(fix.get("width") or 0)
    padded = (f" Both sides are made text and padded to {width} digits "
              "before the join." if width else
              " Both sides are made text before the join.")
    if fix.get("carried"):
        earlier = (f"An earlier step made the key column {column} text and "
                   f"padded it to {width} digits." if width else
                   f"An earlier step made the key column {column} text.")
        return earlier + (" This side is made text and padded the same way "
                          "before the join." if width else
                          " This side is made text the same way before the "
                          "join.")
    zeros = fix.get("leading_zero_mismatch")
    if fix.get("type_mismatch") and zeros:
        return (f"The key column {column} is text on one side and a number "
                "on the other, and one side carries leading zeros." + padded)
    if fix.get("type_mismatch"):
        return (f"The key column {column} is text on one side and a number "
                "on the other." + padded)
    return (f"The key column {column} carries leading zeros on one side "
            "only." + padded)


def shared_column_sentence(step: dict, column: str) -> str:
    """What happens to one column both files carry.

    One text, used by the note under the table and by the comment in the
    do-file, so a person reads the same words in both places.
    """
    where = step["input"]
    return (f"The column {column} is in both files. A row both files hold "
            f"keeps the master's value. A row that only {where} holds takes "
            f"{column} from {where}.")


def link_sentence(step: dict) -> str:
    """Why a step joins on columns that carry other names in the using file.

    One text, for the note under the table and for the comment in the
    do-file, so a person reads the same words in both places. It gives
    the evidence and the overlap measured before the plan. Counts and
    names only.
    """
    renamed = renamed_keys(step)
    if not renamed:
        return ""
    left, right = step_keys(step)
    link = step.get("link") or {}
    where = link.get("left_dataset") or "the master"
    said = (f"The key is {' '.join(left)} in {where} and {' '.join(right)} "
            f"in {step['input']}.")
    renamed_by = renamed_by_sentence(step)
    if renamed_by:
        # The key agent named the columns of another U dataset, and that
        # dataset's merge renamed them: it does not hold these names.
        said = (f"The key is {' '.join(left)} in the running master and "
                f"{' '.join(right)} in {step['input']}: {renamed_by}.")
    if link.get("evidence"):
        said += f" The evidence: {link['evidence']}."
    measured = link.get("measured") or {}
    cut = left_out_first_phrase(step.get("join") or {})
    when = (f"Counted after {cut}" if cut and (step.get("join") or {}).get(
        "recounted") else "Measured before the plan")
    if measured:
        said += (f" {when}, {measured['distinct_shared']} "
                 f"distinct value(s) are on both sides: "
                 f"{measured['matched_rows_a']} of {measured['rows_a']} "
                 f"row(s) of {where} and {measured['matched_rows_b']} of "
                 f"{measured['rows_b']} row(s) of {step['input']} find a "
                 "partner.")
    names = ", ".join(f"{r} becomes {l}" for r, l in renamed)
    said += (f" The using file's key is renamed before the merge: {names}.")
    return said


def join_flags(step: dict) -> list[dict]:
    """The flagged join columns of one merge step.

    The flags of the submitted join, each with the model's reason from
    submit_join. A step of a plan written before the joins carries them
    in its link, with the model's universe reason.
    """
    return list((step.get("join") or {}).get("flags")
                or (step.get("link") or {}).get("flags") or [])


def _flag_reason_phrase(row: dict) -> str:
    """The model's reason for one flagged join column, as a phrase."""
    if row.get("universe_reason"):
        reason = str(row["universe_reason"]).strip().rstrip(".")
        return f"the model's universe reason: {reason}"
    reason = str(row.get("model_reason") or "").strip().rstrip(".")
    return f"the model's reason: {reason}" if reason else ""


def link_flags_sentence(step: dict) -> str:
    """The flags of a join's columns, for the step note, or "".

    A flag never stops a join, so the join was made, and the person reads
    each flag with the model's reason for it. Names and the model's words
    only.
    """
    rows = join_flags(step)
    if not rows:
        return ""
    parts = []
    for row in rows:
        part = (f"{row.get('column')} in {row.get('dataset')}: "
                + "; ".join(str(f) for f in row.get("flags") or []))
        reason = _flag_reason_phrase(row)
        if reason:
            part += f" ({reason})"
        parts.append(part)
    return ("The join key carries flags, and a flag never stops a join: "
            + "; ".join(parts) + ".")


def dropped_column_sentence(step: dict, column: str) -> str:
    """Why a column of the using file is dropped before the merge."""
    return (f"{step['input']} holds a column named {column} that is not its "
            f"key. The master's key column {column} wins, so that column is "
            "dropped before the merge.")


def unfilled_column_sentence(step: dict, left: dict) -> str:
    """Why one column both files carry is left alone.

    One text, for the note under the table and for the comment in the
    do-file, so a person reads the same words in both places.
    """
    return (f"The column {left['column']} is in both files, and the two "
            f"files store it differently: {left['dtype_master']} in the "
            f"master and {left['dtype_using']} in {step['input']}. The "
            "master keeps its own values, and a row that only "
            f"{step['input']} holds stays empty in {left['column']}. "
            "Filling it would turn the whole column into text, and Stata's "
            f"merge stops with r(106) on such a column, so the copy in "
            f"{step['input']} is dropped before the merge.")


def _comment_lines(text: str, prefix: str = "* ") -> list[str]:
    """One sentence as a do-file comment line that Stata reads as one.

    A comment can carry the model's own words. Stata reads "/*" as the
    start of a block comment, "*/" as its end and "//" as a comment
    inside a line, even inside a line that starts with "*", so each of
    them is broken with a space.
    """
    said = " ".join(str(text or "").split())
    for mark, safe in (("/*", "/ *"), ("*/", "* /"), ("//", "/ /")):
        while mark in said:
            said = said.replace(mark, safe)
    return [prefix + said] if said else []


def renamed_by_sentence(step: dict, lead: str = "") -> str:
    """The rename that a join from another U dataset reads through, or "".

    ``the merge of educ.dta renamed its hhid to hhno``, after ``lead``.
    The key agent names the columns of that dataset in its own names, and
    the step joins on the names the running master holds.
    """
    join = step.get("join") or {}
    source = str(join.get("from_dataset") or "")
    pairs = [(mine, held) for mine, held in
             zip(join.get("master_columns") or [],
                 join.get("running_columns") or [])
             if held and mine != held]
    if not source or not pairs:
        return ""
    return (f"{lead}the merge of {source} renamed its "
            + " ".join(mine for mine, _ in pairs) + " to "
            + " ".join(held for _, held in pairs))


def join_step_sentence(step: dict, plan: dict | None = None) -> str:
    """The join of one merge step, for the do-file and the plan.

    The master's columns = the using file's columns, where the master side
    comes from, the cardinality at this place of the plan, the counts the
    key agent's join was measured with, and the model's reason. When the
    key agent named the columns of another U dataset that its own merge
    renamed, the sentence gives the submitted join, then the rename and
    the columns the step joins on. With the ``plan``, a step that runs as
    another type than its join was measured says why, in the words of the
    joins section (``_type_reason``): "It is m:1 at this step, and it was
    measured 1:1, because step 6 repeats rows of the master."
    """
    join = step.get("join") or {}
    left, right = step_keys(step)
    measured = join.get("measured") or {}
    renamed = renamed_by_sentence(step)
    submitted = (join.get("master_columns") or left) if renamed else left
    said = (f"The join, submitted by the key agent: "
            f"{key_agent.join_pairs(submitted, right)}, "
            + key_agent.master_side_phrase(join.get("from_dataset", ""),
                                           join.get("master_side")))
    if renamed:
        said += (f". {renamed[0].upper()}{renamed[1:]}, so this step joins "
                 f"on {key_agent.join_pairs(left, right)}")
    said += f". It is {step.get('expected')} at this step"
    # The plan can leave repeated keys out after the join was measured.
    # The counts then say whether they were taken before or after that.
    cut = left_out_first_phrase(join)
    differs = bool(join.get("cardinality")) and join.get("cardinality") \
        != step.get("expected")
    if differs:
        said += f", and it was measured {join['cardinality']}"
        if cut:
            said += f" before {cut}"
        elif plan is not None:
            said += ", because " + _type_reason(
                plan, step, str(join["cardinality"]))
    counts = key_agent.join_counts_sentence(
        step["input"], str(join.get("from_dataset") or ""),
        join.get("master_side"), measured)
    if cut and join.get("recounted"):
        said += (". After that, " if differs else f". After {cut}, ") \
            + counts
    elif cut:
        said += (". The counts are from before that, because the code "
                 "could not count the join again: " if differs else
                 f". The counts are from before {cut}, because the code "
                 "could not count the join again: ") + counts
    else:
        said += ". " + counts[0].upper() + counts[1:]
    earlier = _repeats_before(plan, step) if plan is not None else ""
    if cut and differs and earlier:
        # The leave-out explains the measured type. An earlier 1:m step
        # can also make this step run as m:1.
        said += (f" It is {step.get('expected')} at this step because "
                 f"{earlier}.")
    reason = str(join.get("reason") or "").strip().rstrip(".")
    if reason:
        said += f" The model's reason: {reason}."
    return said


def incomplete_text(plan: dict) -> str:
    """``2 dataset(s) left out with no join: a.dta, b.dta``, for the plan's
    own words."""
    gone = [str(entry.get("dataset")) for entry in plan.get("no_join") or []]
    return (f"{len(gone)} dataset(s) left out with no join"
            + (": " + ", ".join(gone) if gone else ""))


# The words of a plan that assembles one dataset. The pilot screen of
# the prep (Codes/readiness/prep_screen.py) finds the panel of such a
# plan by these words, so both read this one constant.
ONE_DATASET = "One dataset: nothing to merge."


def _left_out_head(plan: dict) -> list[str]:
    """The comment at the top of assembly.do that names each dataset left
    out with no join, with its measured reason, then a blank line."""
    gone = plan.get("no_join") or []
    if not gone:
        return []
    lines = _comment_lines(
        f"This file leaves {len(gone)} dataset(s) out, because each has no "
        "join to the master. The assembled dataset holds the others.")
    for entry in gone:
        lines += _comment_lines(no_join_sentence(entry))
    return lines + [""]


def one_dataset(plan: dict) -> bool:
    """Whether the plan assembles the master alone.

    The plan has a master with a key, no step, no dataset with no join or
    left out, and no reason that stops it. This is a survey with one
    relevant dataset: Stata opens it, applies its duplicate rules, and
    saves it as the assembled dataset. The check reads the plan fields
    and adds none, so the plan fingerprint does not change. A master with no
    key keeps its reason, so it is not a one-dataset plan.
    """
    return bool(plan.get("master") and plan.get("master_key")
                and not plan.get("steps") and not plan.get("no_join")
                and not plan.get("left_out") and not plan.get("reason"))


def saves_a_dataset(plan: dict) -> bool:
    """Whether Stata can save an assembled dataset from the plan.

    It can when the master has a key and the plan has a step, is a
    one-dataset plan, or leaves every U dataset out with no join. In the
    last case Stata saves the master after its appends and its rules.
    """
    return bool(plan.get("steps") or one_dataset(plan)
                or (plan.get("master") and plan.get("master_key")
                    and plan.get("no_join") and not plan.get("reason")))


def one_dataset_sentence(plan: dict) -> str:
    """``One dataset: nothing to merge. The assembled dataset is x.dta.``

    One text, for the screen, the report, the do-file and the panel
    before the typed yes. It names the duplicate rules when the master
    has them, because they change the rows Stata saves.
    """
    master = str(plan.get("master") or "")
    rules = duplicate_agent.entry_of(plan, master)
    return (f"{ONE_DATASET} The assembled dataset is {master}"
            + (", after its duplicate rules" if rules else "") + ".")


def no_join_sentence(gone: dict) -> str:
    """One U dataset with no join, with its measured reason and what to do.

    One text, for the note under the table, the do-file and the plan.
    """
    reason = " ".join(str(gone.get("reason") or "").split()).rstrip(".")
    return (f"{gone['dataset']} is left out: it has no join to the master, "
            f"status {gone.get('status') or key_agent.NO_JOIN}: {reason}. "
            "Stata assembles the other datasets without it. To put it back, "
            "set the join in the prep chat: measure it with measure_link, "
            "then give it with set_assembly_step restore, key (the master's "
            "columns) and using_key (the columns of "
            + str(gone["dataset"]) + ").")


def _rename_command(renamed: list[tuple[str, str]]) -> str:
    """The Stata rename of the using file's key columns, all at once."""
    if len(renamed) == 1:
        return f"rename {renamed[0][0]} {renamed[0][1]}"
    old = " ".join(r for r, _ in renamed)
    new = " ".join(l for _, l in renamed)
    return f"rename ({old}) ({new})"


def _do_step(step: dict, rules: dict | None = None, *,
             diagnostics: bool = True, plan: dict | None = None) -> list[str]:
    """One step's comment and its Stata code, with its count lines.

    ``rules`` is the input's duplicate rules (``duplicate_agent.
    entry_of``). A dataset with rules is prepared into a tempfile: it is
    loaded, its rules run, and then it is appended or merged. With
    ``diagnostics=False`` the same transformations run without the prep
    counts and report commentary. With the ``plan``, the comment of a
    merge that runs as another type than its join was measured says why
    (``join_step_sentence``).
    """
    left_key, _ = step_keys(step)
    keys = " ".join(left_key)
    number = step["n"]
    lines = [f"* Step {number}. "
             + ("Append" if step["operation"] == "append" else "Merge")
             + f" {step['input']}"
             + (f": {step['reason']}" if step.get("reason") else "") + "."]
    fixes = step.get("fixes") or []
    both = list(step.get("columns_in_both") or [])
    spare = _using_names(number, both)
    renamed = renamed_keys(step) if step["operation"] == "merge" else []
    dropped = list(step.get("using_columns_dropped") or []) \
        if step["operation"] == "merge" else []
    # A column the two files store differently stops Stata's merge with
    # r(106), a number on one side and text on the other. The master keeps
    # its own column, so the using file's copy goes before the merge.
    unfilled = [left["column"] for left in step.get("columns_not_filled")
                or []] if step["operation"] == "merge" else []
    if step["operation"] == "merge" and step.get("join"):
        if diagnostics:
            lines += _comment_lines(join_step_sentence(step, plan), "*   ")
        if renamed:
            names = ", ".join(f"{r} becomes {l}" for r, l in renamed)
            lines.append("*   The using file's key is renamed before the "
                         f"merge: {names}.")
    elif renamed and diagnostics:
        lines += _comment_lines(link_sentence(step), "*   ")
    for column in dropped:
        lines.append("*   " + dropped_column_sentence(step, column))
    for fix in fixes:
        lines.append("*   " + fix_sentence(fix))
    for column in both:
        lines.append("*   " + shared_column_sentence(step, column))
    for left in step.get("columns_not_filled") or []:
        lines.append("*   " + unfilled_column_sentence(step, left))
    if diagnostics:
        lines.append(f'display "GLD_STEP {number} BEGIN"')
    if fixes or both or renamed or dropped or unfilled or rules:
        lines.append(f"tempfile using{number}")
        lines.append("preserve")
        lines.append(f'use "`path_in_stata\'/{step["input"]}", clear')
        if rules:
            lines += duplicate_agent.do_lines(rules, diagnostics=diagnostics)
        if dropped or unfilled:
            lines.append("drop " + " ".join(dropped + unfilled))
        if renamed:
            lines.append(_rename_command(renamed))
        for fix in fixes:
            lines.append(_tostring(fix))
        for column in both:
            lines.append(f"rename {column} {spare[column]}")
        lines.append(f"save \"`using{number}'\"")
        lines.append("restore")
        for fix in fixes:
            lines.append(_tostring(fix))
        source = f"\"`using{number}'\""
    else:
        source = f'"`path_in_stata\'/{step["input"]}"'
    if step["operation"] == "append":
        if diagnostics:
            lines.append("local gld_rows = _N")
        lines.append(f"append using {source}")
        if diagnostics:
            lines.append(f'display "GLD_STEP {number} APPEND " '
                         + _count("_N - `gld_rows'"))
            lines.append(f'display "GLD_STEP {number} ROWS " {_count("_N")}')
        lines.append("")
        return lines
    lines.append(f"merge {step['expected']} {keys} using {source}")
    for column in both:
        # _merge == 2 is a row only the using file holds. Stata keeps
        # the master's value everywhere else.
        lines.append(f"replace {column} = {spare[column]} if _merge == 2")
    for column in both:
        lines.append(f"drop {spare[column]}")
    if diagnostics:
        for side in (1, 2, 3):
            lines.append(f"quietly count if _merge == {side}")
            lines.append(f'display "GLD_STEP {number} MERGE{side} " '
                         + _count("r(N)"))
        lines.append(f'display "GLD_STEP {number} ROWS " {_count("_N")}')
    keep = step_keep(step)
    if keep:
        lines.append(f"* The keep rule of step {number}, typed by the "
                     f"person: {keep_text(keep)}.")
        lines.append(keep_command(keep))
    else:
        lines.append(f"* No keep rule is chosen for step {number} yet, so "
                     "every row stays.")
    lines.append("drop _merge")
    if diagnostics:
        lines.append(f'display "GLD_STEP {number} KEPT " {_count("_N")}')
    lines.append("")
    return lines


def _tostring(fix: dict) -> str:
    """The Stata block that makes one key column match on both sides.

    A number becomes text with its leading zeros. A column that is text
    already is padded to the same width, because both sides are padded.
    Without the second half, Stata would join "01001" against "1001" on a
    step whose master an earlier step already padded. A value that is not
    a number keeps its own text.
    """
    column = fix["column"]
    width = int(fix.get("width") or 0)
    if not width:
        return (f"capture confirm string variable {column}\n"
                f"if _rc tostring {column}, replace force")
    return (f"capture confirm string variable {column}\n"
            "if _rc {\n"
            f"\ttostring {column}, replace format(%0{width}.0f)\n"
            "}\n"
            "else {\n"
            f"\treplace {column} = string(real({column}), \"%0{width}.0f\") "
            f"if real({column}) < .\n"
            "}")


# ---------------------------------------------------------------------------
# what Stata counted
# ---------------------------------------------------------------------------


def run_counts(outcome: dict | None, number: int) -> dict:
    """The counts one Stata run wrote for one step, or {}."""
    for entry in (outcome or {}).get("steps") or []:
        if int(entry.get("n", -1)) == int(number):
            return entry
    return {}


def _keeps_used(outcome: dict | None) -> dict[int, tuple[int, ...]]:
    """The keep rule each merge step had in the do-file that ran."""
    used: dict[int, tuple[int, ...]] = {}
    for number, keep in ((outcome or {}).get("keeps") or {}).items():
        found = step_keep({"keep": keep})
        if found:
            used[int(number)] = found
    return used


def _step_of(plan: dict, number) -> dict | None:
    return next((step for step in plan.get("steps") or []
                 if step.get("n") == number), None)


# ---------------------------------------------------------------------------
# the counts a keep rule was typed from
# ---------------------------------------------------------------------------

# A merge with no keep rule keeps every row, the same as 1 2 3.
ALL_ROWS = (1, 2, 3)


def merge_counts(counts: dict | None) -> dict[str, int] | None:
    """The three _merge counts of one step, or None when one is missing."""
    counts = counts or {}
    if not all(isinstance(counts.get(f"merge{side}"), int)
               for side in ALL_ROWS):
        return None
    return {f"merge{side}": int(counts[f"merge{side}"]) for side in ALL_ROWS}


def counts_text(counts: dict) -> str:
    """Three _merge counts as a sentence reads them: ``0, 50 and 250``."""
    return f"{counts['merge1']}, {counts['merge2']} and {counts['merge3']}"


def dropped_rows(counts: dict, keep) -> int:
    """The rows one keep rule drops, from one run's counts of its step."""
    return sum(int(counts.get(f"merge{side}") or 0) for side in ALL_ROWS
               if side not in (keep or ALL_ROWS))


def _earlier_merges(plan: dict, number) -> list[dict]:
    return [step for step in plan.get("steps") or []
            if step.get("operation") == "merge" and step["n"] < number]


def counts_hold(plan: dict, outcome: dict | None, number) -> bool:
    """Whether one run's counts of merge step ``number`` still hold.

    The rows that reach a merge depend on the keep rules of the merges
    before it. The counts of a run hold for the plan as it stands when
    each earlier merge keeps the same rows now as it kept in that run: the
    rule is the same, or the two rules differ only in a _merge group that
    the run counted as empty. A run of another plan shape never holds.
    """
    if not outcome or merge_counts(run_counts(outcome, number)) is None:
        return False
    shape = outcome.get("shape_fingerprint")
    if shape and shape != plan_fingerprint(plan, keep=False):
        return False
    used = _keeps_used(outcome)
    for step in _earlier_merges(plan, number):
        was = set(used.get(step["n"]) or ALL_ROWS)
        now = set(step_keep(step) or ALL_ROWS)
        counts = run_counts(outcome, step["n"])
        if any(counts.get(f"merge{side}") != 0 for side in was ^ now):
            return False
    return True


def rules_that_drop(plan: dict, outcome: dict | None, number
                    ) -> list[tuple[int, tuple[int, ...], int]]:
    """(step, rule, rows) of each earlier merge whose rule drops rows.

    The rule is the one the plan carries now, and the rows are counted
    from ``outcome``. These are the rules that change what reaches merge
    step ``number``.
    """
    found = []
    for step in _earlier_merges(plan, number):
        keep = step_keep(step)
        counts = run_counts(outcome, step["n"])
        if keep and merge_counts(counts) and dropped_rows(counts, keep):
            found.append((step["n"], keep, dropped_rows(counts, keep)))
    return found


def drops_text(dropping: list[tuple[int, tuple[int, ...], int]]) -> str:
    """``the keep rule 3 of step 2 drops 50 row(s)``, for each rule."""
    return ", and ".join(f"the keep rule {keep_text(keep)} of step {number} "
                         f"drops {rows} row(s)"
                         for number, keep, rows in dropping)


def keep_problems(plan: dict, outcome: dict | None) -> dict[int, dict]:
    """The merges whose keep rule ``outcome`` does not confirm.

    A keep rule carries ``keep_counts``, the three counts the person saw
    when they typed it. The rule is confirmed when the run's counts of
    that step hold for the plan as it stands and equal those counts.
    Otherwise the step is listed with ``kind``:

    - "changed": the run counted the step with the rules as they stand,
      and the counts differ from the ones the rule was typed from;
    - "not counted": the run did not count the step with the rules as
      they stand, so nobody knows yet whether the counts still hold.

    A rule typed before any Stata run counted its step has no
    ``keep_counts``. The prep chat's set_merge_keep can set such a rule.
    Nobody saw the three counts when it was typed, so no run confirms it:
    it is listed as "not counted" with ``typed_from`` None, and the final
    run waits until the person types it again from Stata's counts. A merge
    with no keep rule is not listed.
    """
    problems: dict[int, dict] = {}
    for step in plan.get("steps") or []:
        keep = step_keep(step)
        if step.get("operation") != "merge" or not keep:
            continue
        number = step["n"]
        typed_from = merge_counts(step.get("keep_counts"))
        if not typed_from:
            problems[number] = {"kind": "not counted", "typed_from": None,
                                "keep": keep}
            continue
        if not counts_hold(plan, outcome, number):
            problems[number] = {"kind": "not counted",
                                "typed_from": typed_from, "keep": keep}
            continue
        counts = run_counts(outcome, number)
        if merge_counts(counts) != typed_from:
            problems[number] = {
                "kind": "changed", "typed_from": typed_from, "keep": keep,
                "counted": merge_counts(counts),
                "kept": (counts.get("kept") if _keeps_used(outcome)
                         .get(number) == keep else None),
                "dropping": rules_that_drop(plan, outcome, number)}
    return problems


def changed_sentence(step: dict, problem: dict) -> str:
    """What a person reads when a keep rule was typed from other counts."""
    rule = keep_text(problem["keep"])
    said = (f"The keep rule {rule} of step {step['n']} was typed from "
            f"{counts_text(problem['typed_from'])} row(s) with _merge == 1, "
            f"2 and 3. This run counted {counts_text(problem['counted'])}.")
    dropping = problem.get("dropping") or []
    said += (f" Before this step, {drops_text(dropping)}." if dropping else
             " The rows that reach this step changed after the rule was "
             "typed.")
    if problem.get("kept") is not None:
        said += f" With keep {rule}, {problem['kept']} row(s) stay."
    return (said + " The rule was chosen for other counts: choose it again "
            "with set_merge_keep and run assembly.do again.")


def typed_before_count(problem: dict | None) -> bool:
    """Whether a keep problem is a rule typed before Stata counted it."""
    return bool(problem and problem["kind"] == "not counted"
                and problem.get("typed_from") is None)


def blind_sentence(step: dict, counts: dict | None) -> str:
    """The note of a keep rule typed before Stata counted its step.

    ``counts`` are the counts of a run that holds for the plan as it
    stands. The sentence gives them, so the person can type the rule
    again from them.
    """
    said = (f"The keep rule {keep_text(step_keep(step))} of step "
            f"{step['n']} was typed before Stata counted this step.")
    found = merge_counts(counts)
    if found:
        said += (f" This run counted {counts_text(found)} row(s) with "
                 "_merge == 1, 2 and 3.")
    return (said + " The final run saves only a rule that was typed from "
            "Stata's counts: choose it again with set_merge_keep and run "
            "assembly.do again.")


def recount_sentence(plan: dict, step: dict, outcome: dict | None) -> str:
    """Why a step's counts differ from the first check run, or "".

    The first check run keeps every row. When a keep rule drops rows,
    Stata counts the later merges again before it asks about them, and
    the rule of such a step is typed from the second count.
    """
    first = merge_counts(step.get("first_check_counts"))
    typed_from = merge_counts(step.get("keep_counts"))
    keep = step_keep(step)
    if not first or not typed_from or not keep or first == typed_from:
        return ""
    dropping = rules_that_drop(plan, outcome, step["n"])
    after = (f", because {drops_text(dropping)} before it" if dropping else
             " with the keep rules typed before it")
    return (f"Stata counted this step again{after}. The first check run "
            f"counted {counts_text(first)} row(s) with _merge == 1, 2 and "
            "3, when every row still stayed. The keep rule "
            f"{keep_text(keep)} was typed from the new count: "
            f"{counts_text(typed_from)}.")


def stale_sentence(plan: dict, step: dict, outcome: dict | None) -> str:
    """The note of a merge whose counts no longer hold, or "".

    A run counts each merge with the keep rules the do-file had then. When
    a rule before the step changed after that run, the table still shows
    the old counts, and this sentence says that they no longer hold. It
    happens when a person declines the count again.
    """
    counts = run_counts(outcome, step["n"])
    shape = (outcome or {}).get("shape_fingerprint")
    if step.get("operation") != "merge" or not merge_counts(counts) \
            or (shape and shape != plan_fingerprint(plan, keep=False)) \
            or counts_hold(plan, outcome, step["n"]):
        return ""
    dropping = rules_that_drop(plan, outcome, step["n"])
    return ("Stata counted this step with other keep rules before it."
            + (f" Now {drops_text(dropping)}." if dropping else "")
            + " These counts therefore no longer hold. Run assembly.do in "
            "Stata again to count this step with the keep rules as they "
            "stand.")


def failure_sentence(plan: dict, outcome: dict | None) -> str:
    """What stopped Stata, in plain words, or "" when it ran through.

    A 1:1 or m:1 merge whose key is not unique stops Stata with r(459).
    That sentence names the step and the file, because it means the
    merge is not appropriate. Any other error gives the step, the code
    and Stata's own message line, which never holds a data value.
    """
    if not outcome or outcome.get("ok"):
        return ""
    if outcome.get("refused"):
        return f"Stata did not run. {outcome['refused']}."
    if outcome.get("error"):
        return f"Stata did not run: {outcome['error']}."
    if outcome.get("timed_out"):
        return (f"Stata ran past the time limit of "
                f"{stata_run.TIME_LIMIT_MINUTES} minutes and was stopped.")
    codes = outcome.get("r_codes") or []
    number = outcome.get("last_step")
    step = _step_of(plan, number)
    where = (f"step {number} ({step['operation']} {step['input']})"
             if step else f"the opening of the master {plan.get('master')}")
    if codes and outcome.get("final") is not None:
        # The GLD_FINAL line comes after the last step, so the error came
        # at the save: for example r(603) when the save folder could not
        # be created.
        where = ("the save of the assembled dataset, after "
                 + (f"step {number}," if step else "the last step,"))
    unique = outcome.get("not_unique") or {}
    if 459 in codes and step and step["operation"] == "merge":
        # r(459) at a merge means the key is not unique on one side. The
        # log names the side; when it cannot be read, the sentence says so
        # and still names the step, because the verdict is the same.
        master = f"the master, {plan.get('master')}"
        if number and any(other["n"] < number
                          for other in plan.get("steps") or []):
            master += f" as the steps before step {number} leave it"
        side = unique.get("side")
        holder = (step["input"] if side == "using" else master
                  if side == "master" else
                  f"{master}, or in {step['input']} (the log does not say "
                  "which side)")
        said = (f"Stata stopped at {where} with r(459): the key is not "
                f"unique in {holder}, so the merge is not appropriate.")
        columns = " ".join(unique.get("columns") or [])
        return said + (f" Stata named the key {columns}." if columns else
                       f" The key of the step is {key_cell(step)}.")
    if codes:
        message = next((line for line in outcome.get("error_lines") or []
                        if not re.fullmatch(r"r\(\d+\);", line)), "")
        said = (f"Stata stopped at {where} with "
                + ", ".join(f"r({code})" for code in codes) + ".")
        if message:
            said += f" Stata said: {message}."
        return said
    if outcome.get("final") is None:
        return ("Stata did not reach the end of assembly.do, and the log "
                "holds no error code.")
    if outcome.get("saves") and not outcome.get("saved"):
        return ("Stata ran assembly.do to the end, but it did not save the "
                "assembled dataset.")
    return "Stata did not finish assembly.do."


def _master_intact(plan: dict, before: int, outcome: dict) -> bool:
    """Whether the running master at step ``before`` holds only the
    master file's rows, each once, by Stata's own counts."""
    keeps = _keeps_used(outcome)
    for step in plan.get("steps") or []:
        if step["n"] >= before:
            break
        if step["operation"] == "append":
            return False
        if step.get("expected") not in (ONE_TO_ONE, MANY_TO_ONE):
            return False
        counts = run_counts(outcome, step["n"])
        keep = keeps.get(step["n"], (1, 2, 3))
        if counts.get("merge2") and 2 in keep:
            return False
        if counts.get("merge1") and 1 not in keep:
            return False
        if counts.get("merge3") and 3 not in keep:
            return False
    return True


def expected_sentence(plan: dict, step: dict, outcome: dict | None) -> str:
    """Where Stata's counts differ from what the plan expected, or "".

    The plan's numbers come from ``key_tools.measure_link`` between the
    master file and the using file. They describe the step only while
    the running master is the master file itself, so the comparison is
    made only then.
    """
    expected = step.get("expected_counts")
    counts = run_counts(outcome, step["n"])
    if not expected or step.get("operation") != "merge":
        return ""
    if not all(name in counts for name in ("merge1", "merge2", "merge3")):
        return ""
    if expected.get("measured_between") != plan.get("master"):
        return ""
    if not _master_intact(plan, step["n"], outcome or {}):
        return ""
    got = [counts["merge1"], counts["merge2"], counts["merge3"]]
    want = [expected["merge1"], expected["merge2"], expected["merge3"]]
    if got == want:
        return ""
    return ("Stata's counts differ from what the plan expected. Stata "
            f"counted {got[0]}, {got[1]} and {got[2]} row(s) with _merge == "
            "1, 2 and 3. measure_link between "
            f"{expected['measured_between']} and {step['input']} expected "
            f"{want[0]}, {want[1]} and {want[2]}. Look at the key before you "
            "choose what to keep.")


def differs_from_expected(plan: dict, outcome: dict | None) -> list[int]:
    """The merge steps whose Stata counts differ from the plan's."""
    return [step["n"] for step in plan.get("steps") or []
            if expected_sentence(plan, step, outcome)]


def extra_rows(plan: dict, outcome: dict | None) -> dict | None:
    """The rows the final run saved beyond the master after its appends,
    or None when it saved no more.

    The counts are the ones Stata wrote to the log: the master's rows, the
    rows after the last append, each merge's _merge counts and the final
    rows. A merge repeats rows of the master when its _merge == 1 and 3
    rows are more than the rows before it. A keep rule that keeps
    _merge == 2 adds the rows only the using file holds. A flag only.
    """
    if not outcome or not outcome.get("ok") or not outcome.get("saves"):
        return None
    final = (outcome.get("final") or {}).get("rows")
    base = outcome.get("master_rows")
    steps = plan.get("steps") or []
    appends = [step for step in steps if step.get("operation") == "append"]
    if appends:
        base = run_counts(outcome, appends[-1]["n"]).get("rows", base)
    if final is None or base is None or int(final) <= int(base):
        return None
    keeps = _keeps_used(outcome)
    before = int(base)
    repeating: list[tuple[dict, int]] = []
    adding: list[tuple[dict, int]] = []
    for step in steps:
        counts = run_counts(outcome, step["n"])
        if step.get("operation") != "merge":
            continue
        if not all(name in counts for name in ("merge1", "merge2", "merge3")):
            continue
        kept = int(counts["merge1"]) + int(counts["merge3"])
        if kept > before:
            repeating.append((step, kept - before))
        keep = keeps.get(step["n"])
        if counts["merge2"] and (keep is None or 2 in keep):
            adding.append((step, int(counts["merge2"])))
        before = int(counts.get("kept", counts.get("rows", before)))
    return {"rows": int(final), "master": int(base),
            "extra": int(final) - int(base), "repeating": repeating,
            "adding": adding}


def extra_rows_sentence(plan: dict, outcome: dict | None) -> str:
    """``assembled.dta has X rows, Y more than the master after the
    appends. Step N (file) repeats rows of the master.``, or ""."""
    found = extra_rows(plan, outcome)
    if not found:
        return ""
    said = (f"{DATA_NAME} has {found['rows']} rows, {found['extra']} more "
            "than the master after the appends.")
    for step, _ in found["repeating"]:
        said += (f" Step {step['n']} ({step['input']}) repeats rows of the "
                 "master.")
    for step, count in found["adding"]:
        said += (f" Step {step['n']} ({step['input']}) adds {count} row(s) "
                 f"that only {step['input']} holds, by its keep rule.")
    return said


# ---------------------------------------------------------------------------
# the screen, by exception
# ---------------------------------------------------------------------------

COLUMNS = ["step", "operation", "input", "key", "_merge==1", "_merge==2",
           "_merge==3", "rows after", "keep", "note"]
JUSTIFY = {"step": "right", "_merge==1": "right", "_merge==2": "right",
           "_merge==3": "right", "rows after": "right", "note": "right"}


def _fix_outcome(step: dict, fix: dict, counts: dict) -> str:
    """What the fix achieved, taken from Stata's counts and never from the
    plan.

    The plan compares two files before anything runs. How many values
    line up in that comparison is not how many rows the join matched, and
    a note that reports the first number as if it were the second tells a
    person the opposite of what happened.
    """
    if step["operation"] == "merge" and "merge3" in counts:
        return f"Stata then matched {counts['merge3']} row(s)."
    if step["operation"] == "append" and "added" in counts:
        return "Stata then appended both sides as text."
    shared = fix.get("distinct_values_shared_as_text")
    if shared is None:
        return "Stata has not run this step yet."
    return (f"Stata has not run this step yet. Read as text, the two files "
            f"hold {shared} distinct value(s) of {fix['column']} in common.")


def kept_duplicates_sentence(who: str, record: dict) -> str:
    """The duplicates a dataset keeps after its best key, and why.

    The reason comes from the key record, which carries parts 2 and 3 of
    ``key_tools.explain_duplicates``: the rows that repeat another row
    whole and the rows that share the key only because a key column is
    missing. A record written before that field existed gets the count
    alone.
    """
    text = (f"{who} keeps {record['duplicates']} duplicate row(s) after the "
            "best key the agent could find, " + " ".join(record["key"]) + ".")
    reason = key_tools.duplicate_clauses(record.get("duplicates_explained")
                                         or {})
    if reason:
        text += f" Of those, {reason}."
    found = key_agent.resolution_of(record)
    if found and found.get("by_code"):
        # The rows a leave-out rule takes out get a sentence of their own
        # (duplicate_agent.repeated_keys_sentence).
        copies = int(found.get("copies_dropped") or 0)
        if copies:
            text += " " + duplicate_agent.copies_sentence(copies)
        left = int(found.get("duplicates_after") or 0)
        if left:
            text += (f" {left} duplicate row(s) remain on "
                     + " ".join(found.get("resolved_key") or []) + ".")
    elif found:
        text += (" The duplicate step found: "
                 + str(found.get("nature") or "a nature it did not name")
                 + ". Its rules run in Stata before the dataset is used: "
                 + duplicate_agent.rules_cell(found)
                 + ". The resolved key is "
                 + " ".join(found.get("resolved_key") or []) + ".")
    return text


def _step_sentences(plan: dict, step: dict, outcome: dict | None,
                    key_record: dict | None) -> list[str]:
    """Everything about one step that can change the result. Nothing else.

    A step whose counts are in the table and agree with the plan, with no
    fix, no renamed key and no failure, says nothing at all. That is the
    point of a screen by exception: a note on the screen means a person
    has to look.
    """
    said: list[str] = []
    counts = run_counts(outcome, step["n"])
    if step.get("operation") == "merge" and renamed_keys(step):
        said.append(link_sentence(step))
    flagged = link_flags_sentence(step)
    if flagged:
        said.append(flagged)
    for column in step.get("using_columns_dropped") or []:
        said.append(dropped_column_sentence(step, column))
    for fix in step.get("fixes") or []:
        said.append(fix_sentence(fix) + " " + _fix_outcome(step, fix, counts))
    if key_record and key_record.get("duplicates"):
        said.append(kept_duplicates_sentence(step["input"], key_record))
    left = duplicate_agent.left_out_of(
        duplicate_agent.entry_of(plan, step["input"]))
    if left:
        said.append(duplicate_agent.repeated_keys_sentence(step["input"],
                                                           left))
    if key_record and key_record.get("rows_with_a_missing_key_value"):
        said.append(f"{key_record['rows_with_a_missing_key_value']} row(s) of "
                    f"{step['input']} have a missing value in a key column.")
    if outcome and not outcome.get("ok") \
            and outcome.get("last_step") == step["n"]:
        said.append(failure_sentence(plan, outcome))
        return said
    if step.get("operation") != "merge" or "merge2" not in counts:
        return said
    keep = _keeps_used(outcome).get(step["n"])
    fills = counts.get("merge2") and (keep is None or 2 in keep)
    if fills:
        for column in step.get("columns_in_both") or []:
            said.append(shared_column_sentence(step, column))
        for left in step.get("columns_not_filled") or []:
            said.append(unfilled_column_sentence(step, left))
    differ = expected_sentence(plan, step, outcome)
    if differ:
        said.append(differ)
    problem = keep_problems(plan, outcome).get(step["n"])
    if problem and problem["kind"] == "changed":
        said.append(changed_sentence(step, problem))
    elif typed_before_count(problem) \
            and counts_hold(plan, outcome, step["n"]):
        said.append(blind_sentence(step, counts))
    recount = recount_sentence(plan, step, outcome)
    if recount:
        said.append(recount)
    stale = stale_sentence(plan, step, outcome)
    if stale:
        said.append(stale)
    return said


def _cell(value) -> str:
    return "" if value is None else str(value)


def screen(plan: dict, outcome: dict | None,
           keys: list[dict]) -> tuple[list[dict], list[str]]:
    """(the table rows, the numbered notes). One row per step.

    ``outcome`` is the last Stata run, or None when Stata has not run.
    The first row is the master and the last rows are the datasets left
    out. The note cell holds a number, or nothing at all when the step
    has nothing wrong with it.
    """
    by_key = {record["dataset"]: record for record in keys}
    rows: list[dict] = []
    notes: list[str] = []
    master = plan.get("master") or ""
    master_said: list[str] = []
    master_record = by_key.get(master)
    if master_record:
        if master_record.get("duplicates"):
            master_said.append(kept_duplicates_sentence(
                f"The master {master}", master_record))
        if master_record.get("rows_with_a_missing_key_value"):
            master_said.append(
                f"{master_record['rows_with_a_missing_key_value']} row(s) of "
                f"the master {master} have a missing value in a key "
                "column.")
    if not plan.get("period_order_read") and plan.get("steps"):
        master_said.append("The period order could not be read from the "
                           "classification or from a period column, so the "
                           "slices are appended in file name order.")
    if outcome and not outcome.get("ok") and not outcome.get("last_step"):
        master_said.append(failure_sentence(plan, outcome))
    # By exception: a duplicate rule whose Stata count differs from the
    # tool's, or a resolved key that still repeats in Stata.
    master_said += duplicate_agent.stata_differences(plan, outcome)
    # The final run saved more rows than the master after its appends.
    extra = extra_rows_sentence(plan, outcome)
    if extra:
        master_said.append(extra)
    if not plan.get("steps"):
        # No step carries a note here, so the uniqueness work has to
        # speak for itself. Angelo asked for the duplicates that remain
        # after the best key, and a run that builds no plan is exactly
        # where a person needs them.
        left_out = {gone["dataset"] for gone in (plan.get("left_out") or [])
                    + (plan.get("no_join") or [])}
        for record in keys:
            if record["dataset"] == master:
                continue
            if record.get("duplicates"):
                master_said.append(kept_duplicates_sentence(
                    record["dataset"], record))
            elif (not record.get("key")
                  and record["dataset"] not in left_out):
                master_said.append(f"{record['dataset']} has no key, status "
                                   f"{key_agent.key_status(record)}: "
                                   f"{no_key_reason(record)}.")
    if master and (plan.get("steps") or plan.get("no_join")
                   or one_dataset(plan)):
        number = 0
        if master_said:
            notes.append(" ".join(master_said))
            number = len(notes)
            master_said = []
        rows.append({
            "step": 0, "operation": "master", "input": master,
            "key": " ".join(plan.get("master_key") or []),
            "merge1": "", "merge2": "", "merge3": "",
            "rows_after": _cell((outcome or {}).get("master_rows")),
            "keep": "", "note": number,
        })

    failed_at = (outcome.get("last_step") if outcome
                 and not outcome.get("ok") else None)
    keeps = _keeps_used(outcome)
    for step in plan.get("steps") or []:
        said = _step_sentences(plan, step, outcome,
                               by_key.get(step["input"]))
        number = 0
        if said:
            notes.append(" ".join(said))
            number = len(notes)
        counts = run_counts(outcome, step["n"])
        merge = step["operation"] == "merge"
        if failed_at is not None and step["n"] == failed_at:
            after = "FAILED"
        elif failed_at is not None and step["n"] > failed_at:
            after = "not run"
        elif merge:
            after = _cell(counts.get("kept", counts.get("rows")))
        else:
            after = _cell(counts.get("rows"))
        keep = step_keep(step)
        if not merge:
            keep_cell = "-"
        elif outcome and step["n"] in keeps:
            keep_cell = keep_text(keeps[step["n"]])
        elif keep:
            keep_cell = keep_text(keep)
        else:
            keep_cell = "not set"
        rows.append({
            "step": step["n"],
            "operation": step["operation"],
            "input": step["input"],
            "key": key_cell(step),
            "merge1": _cell(counts.get("merge1")) if merge else "-",
            "merge2": _cell(counts.get("merge2")) if merge else "-",
            "merge3": _cell(counts.get("merge3")) if merge else "-",
            "rows_after": after,
            "keep": keep_cell,
            "note": number,
        })
    for gone in plan.get("left_out") or []:
        # A plan written before every U dataset needed a join.
        notes.append(left_out_sentence(gone))
        rows.append({
            "step": "-", "operation": "left out", "input": gone["dataset"],
            "key": "", "merge1": "", "merge2": "", "merge3": "",
            "rows_after": "not joined", "keep": "", "note": len(notes),
        })
    for gone in plan.get("no_join") or []:
        notes.append(no_join_sentence(gone))
        rows.append({
            "step": "-", "operation": "left out", "input": gone["dataset"],
            "key": "", "merge1": "", "merge2": "", "merge3": "",
            "rows_after": "no join", "keep": "", "note": len(notes),
        })
    for gone in plan.get("not_relevant") or []:
        notes.append(not_relevant_sentence(gone))
        rows.append({
            "step": "-", "operation": "not relevant (X)",
            "input": gone["dataset"],
            "key": "", "merge1": "", "merge2": "", "merge3": "",
            "rows_after": "not merged", "keep": "", "note": len(notes),
        })
    if master_said:
        notes.append(" ".join(master_said))
    return rows, notes


def not_relevant_sentence(gone: dict) -> str:
    """One dataset the classification marked X, with the model's reason.

    One text, for the note under the table, the do-file and the plan.
    """
    said = " ".join(str(gone.get("reason") or "").split()).rstrip(".")
    return (f"{gone['dataset']}: not relevant to GLD (X): "
            + (said or "the classification gave no reason") + ".")


def not_relevant_lines(plan: dict) -> list[str]:
    """The do-file comments of the X datasets, then a blank line."""
    gone = plan.get("not_relevant") or []
    if not gone:
        return []
    # The reason is the model's own words, so each line goes through
    # _comment_lines: a "/*" in it would open a block comment that hides
    # the rest of the do-file, the save included.
    return [line for entry in gone
            for line in _comment_lines(not_relevant_sentence(entry))] + [""]


def left_out_sentence(gone: dict) -> str:
    """One dataset the plan leaves out, with its status and its reason.

    One text, for the note under the table and for the do-file.
    """
    status = gone.get("status")
    return (f"{gone['dataset']} is left out of the plan"
            + (f", status {status}" if status else "")
            + f": {gone['reason']}.")


def table_cells(rows: list[dict]) -> list[list]:
    """The cells of the screen table, in the order of COLUMNS."""
    return [[str(row["step"]), row["operation"], (row["input"], "bold"),
             row["key"], row["merge1"], row["merge2"], row["merge3"],
             row["rows_after"], row["keep"],
             f"[{row['note']}]" if row["note"] else ""] for row in rows]


def stata_lines(result: dict) -> list[str]:
    """What the last Stata run did, in one or two lines."""
    outcome = last_outcome(result)
    stata = result.get("stata") or {}
    if outcome is None:
        said = {
            "no_stata": "Stata was not found, so assembly.do was written "
                        "and not run.",
            "declined": "Stata did not run: the run was not confirmed.",
        }.get(stata.get("status"), "Stata has not run assembly.do yet.")
        return [said]
    kind = "the final run" if outcome.get("saves") else "the check run"
    if not outcome.get("ok"):
        return [f"Stata FAILED in {kind}. "
                + failure_sentence(_plan_view(result), outcome)]
    final = outcome.get("final") or {}
    counted = duplicate_rule_lines(_plan_view(result), outcome)
    if outcome.get("saves"):
        return [f"Stata ran {DO_NAME} and saved the assembled dataset: "
                f"{final.get('rows')} row(s) and {final.get('columns')} "
                f"column(s).", f"saved: {outcome.get('saved')}", *counted]
    return [f"Stata ran {DO_NAME} as a check run: {final.get('rows')} "
            f"row(s) and {final.get('columns')} column(s). The check run "
            "saves no dataset.", *counted]


def duplicate_rule_lines(plan: dict, outcome: dict | None) -> list[str]:
    """What Stata counted for each dataset's duplicate rules, one line
    each: the rows each rule dropped, next to the tool's count, and the
    duplicates the resolved key has left."""
    lines = []
    for entry in plan.get("duplicate_rules") or []:
        counts = duplicate_agent.stata_counts(outcome, entry.get("n", 0))
        if not counts:
            continue
        dropped = {int(rule.get("rule")): rule.get("dropped")
                   for rule in counts.get("rules") or []}
        parts = [f"{step['rule']} dropped {dropped.get(step['number'], '?')}"
                 f" row(s) (the tool counted {step['rows_dropped']})"
                 for step in entry.get("steps") or []]
        lines.append(f"Duplicate rules of {entry['dataset']} in Stata: "
                     + "; ".join(parts) + f". {counts.get('left', '?')} "
                     "duplicate row(s) left on "
                     + " ".join(entry.get("resolved_key") or []) + ".")
    return lines


def _plan_view(result: dict) -> dict:
    return {name: result.get(name) for name in (
        "master", "master_key", "append_key", "steps", "left_out", "reason",
        "shared_period_column", "period_order_read", "not_relevant",
        "no_join", "duplicate_rules")}


def last_outcome(result: dict) -> dict | None:
    """The last Stata run recorded in a report, or None."""
    stata = result.get("stata") or {}
    return stata.get("final_run") or stata.get("check_run")


def render(result: dict, ui: Any = None) -> None:
    """The table and the numbered notes, with the existing renderers."""
    ui = ui or _ui()
    master = result.get("master") or ""
    if master:
        ui.styled(f"   master: {master}"
                  + (f", key {' '.join(result.get('append_key') or [])}"
                     if result.get("append_key") else ""), "dim")
    if one_dataset(result):
        ui.styled(f"   {one_dataset_sentence(result)}", "dim")
    rows = result.get("rows") or []
    notes = result.get("notes") or []
    if rows:
        ui.flat_table(COLUMNS, table_cells(rows), justify=JUSTIFY)
    if result.get("reason") and (not rows or not result.get("steps")):
        # No step. The uniqueness work still has to reach the screen: the
        # duplicates a key could not remove are exactly what a person has
        # to look at when no plan was built. The rows of a plan with no
        # step are the datasets it left out or found not relevant.
        ui.styled(f"   no plan: {result['reason']}", "dim")
    if rows and (result.get("steps") or not result.get("reason")):
        for line in stata_lines(result):
            ui.styled(f"   {line}", "dim")
    if notes:
        ui.footnotes(f"Notes ({len(notes)})", notes)


def _ui():
    readiness = str(CODES / "readiness")
    if readiness not in sys.path:
        sys.path.insert(0, readiness)
    import ui as ui_module  # noqa: PLC0415

    return ui_module


def _markdown(result: dict) -> str:
    def cell(text: Any) -> str:
        return " ".join(str(text).split()).replace("|", "\\|")

    outcome = last_outcome(result)
    lines = [
        "# Assembly plan",
        "",
        "One row per step. The plan opens the master, appends the period "
        "slices of its own module in period order, and then merges every "
        "other dataset onto it. Stata runs every step; the counts are "
        "Stata's own. A step with nothing wrong carries no note.",
        "",
        f"- Survey: `{result.get('survey')}`",
        f"- Status: `{result.get('status')}`",
        f"- Master: `{result.get('master') or ''}`",
        f"- Key after the appends: "
        f"`{' '.join(result.get('append_key') or []) or '(none)'}`",
        f"- Stata: {cell(' '.join(stata_lines(result)))}",
        f"- Assembled dataset: `{result.get('saved') or 'not saved'}`",
        "",
    ]
    # The key agent's own outcome, so a stopped session is never read as
    # the model choosing to submit nothing. Errors come first: the first
    # one is the cause.
    agent = result.get("agent") or {}
    if result.get("no_join") or result.get("errors")             or agent.get("status") == "failed":
        said = str(agent.get("stop_reason") or "")
        if said:
            lines.insert(len(lines) - 1,
                         f"- Key agent: {cell(said)}")
        for error in (result.get("errors") or [])[:5]:
            lines.insert(len(lines) - 1,
                         f"- Key agent error: {cell(error)}")
    if one_dataset(result):
        lines += [cell(one_dataset_sentence(result)), ""]
    if result.get("no_join"):
        lines += [f"**{cell(incomplete_text(result))}.** Stata assembles the "
                  "other datasets without them. Each is named below with the "
                  "measured reason.", ""]
    for entry in duplicate_agent.read_by_plan(_plan_view(result)):
        left = duplicate_agent.left_out_of(entry)
        if left:
            lines += ["**" + cell(duplicate_agent.repeated_keys_sentence(
                str(entry["dataset"]), left)) + "**", ""]
    extra = extra_rows_sentence(_plan_view(result), outcome)
    if extra:
        lines += [f"**{cell(extra)}**", ""]
    rows = result.get("rows") or []
    notes = result.get("notes") or []
    if not rows:
        lines += [f"No plan was built: {cell(result.get('reason') or '')}", ""]
        if notes:
            lines += [f"## Notes ({len(notes)})", ""]
            for number, note in enumerate(notes, 1):
                lines.append(f"{number}. {cell(note)}")
            lines.append("")
        lines += key_report_lines(result.get("keys") or [],
                                  str(result.get("master") or ""))
        return "\n".join(lines)
    if not result.get("steps") and result.get("reason"):
        lines += [f"No plan was built: {cell(result.get('reason'))}", ""]
    lines += ["| " + " | ".join(COLUMNS) + " |",
              "|" + "|".join(["---"] * len(COLUMNS)) + "|"]
    for row in rows:
        note = f"[{row['note']}]" if row["note"] else ""
        lines.append(f"| {cell(row['step'])} | {cell(row['operation'])} "
                     f"| `{cell(row['input'])}` | {cell(row['key'])} "
                     f"| {cell(row['merge1'])} | {cell(row['merge2'])} "
                     f"| {cell(row['merge3'])} | {cell(row['rows_after'])} "
                     f"| {cell(row['keep'])} | {note} |")
    lines.append("")
    if outcome is not None:
        lines.append("The counts come from the "
                     + ("final run" if outcome.get("saves") else "check run")
                     + " of Stata.")
        lines.append("")
    lines += _keep_rule_lines(result, outcome)
    lines += join_table_lines(result)
    if notes:
        lines += [f"## Notes ({len(notes)})", ""]
        for number, note in enumerate(notes, 1):
            lines.append(f"{number}. {cell(note)}")
        lines.append("")
    lines += key_report_lines(result.get("keys") or [],
                              str(result.get("master") or ""))
    return "\n".join(lines)


def join_table_lines(result: dict) -> list[str]:
    """The Markdown table of the joins: one row per U dataset.

    Each merge step gives the master's columns = the using file's
    columns, where the master side comes from, the cardinality at its
    step, the rows with a partner on each side, and the model's reason.
    Each U dataset with no join gives NO JOIN and its measured reason.
    """
    steps = [step for step in result.get("steps") or []
             if step.get("operation") == "merge" and step.get("join")]
    missing = list(result.get("no_join") or [])
    if not steps and not missing:
        return []

    def cell(text: Any) -> str:
        return " ".join(str(text).split()).replace("|", "\\|")

    recounted = [str(step["input"]) for step in steps
                 if step["join"].get("left_out_first")
                 and step["join"].get("recounted")]
    lines = ["## Joins", "",
             "Every U dataset joins the master on the join the key agent "
             "submitted and the code measured with counts. \"master side\" "
             "is where the master's columns come from. The rows with a "
             "partner are the master side's, then the dataset's."
             + (" The code counted the join of " + ", ".join(recounted)
                + " again, after it left out the repeated keys."
                if recounted else ""), "",
             "| step | dataset | join | master side | cardinality | "
             "rows with a partner | the model's reason |",
             "|---:|---|---|---|---|---|---|"]
    for step in steps:
        join = step["join"]
        measured = join.get("measured") or {}
        left, right = step_keys(step)
        side = (key_agent.master_side_phrase(join.get("from_dataset", ""),
                                             join.get("master_side"))
                + renamed_by_sentence(step, "; "))
        lines.append(
            f"| {step['n']} | `{cell(step['input'])}` "
            f"| {cell(key_agent.join_pairs(left, right))} "
            f"| {cell(side)} "
            f"| {cell(step.get('expected'))} "
            f"| {measured.get('matched_rows_a', '')} of "
            f"{measured.get('rows_a', '')}; {measured.get('matched_rows_b', '')}"
            f" of {measured.get('rows_b', '')} "
            f"| {cell(join.get('reason') or '')} |")
    for gone in missing:
        lines.append(f"| - | `{cell(gone['dataset'])}` | **NO JOIN, left "
                     f"out** | | | | {cell(gone.get('reason') or '')} |")
    lines.append("")
    return lines


def _blocks(text_lines: list[str]) -> list[str]:
    """Lines with a blank line after a table, so Markdown ends the table."""
    out: list[str] = []
    for line in text_lines:
        if out and out[-1].startswith("|") and not line.startswith("|"):
            out.append("")
        out.append(line)
    return out


def key_report_lines(keys: list[dict], master: str = "") -> list[str]:
    """The Markdown section on the keys: one part per dataset.

    Each part gives the key and its status, each flagged key column with
    its flag and the model's reason, the identification universe with
    the test plan (``key_agent.universe_lines``), and the path of every
    attempt with the model's reason and the outcome in counts
    (``key_agent.path_lines``). Names, counts, flags and the model's
    words only. "Every key attempt carries the LLM's reason, and the
    report shows the whole path."
    """
    if not keys:
        return []

    def cell(text: Any) -> str:
        return " ".join(str(text).split()).replace("|", "\\|")

    lines = ["## Keys", "",
             "For each dataset: the key, each flagged key column with its "
             "flag and the model's reason, the identification universe the "
             "model submitted, its test plan, and the path. The path lists "
             "every attempt in order, with the model's reason and the "
             "outcome in counts. A flag never stops a column.", ""]
    for record in keys:
        name = str(record.get("dataset") or "")
        key = " ".join(record.get("key") or []) or "(none)"
        lines += [f"### `{cell(name)}`", "",
                  f"- Key: `{cell(key)}`, status "
                  f"`{key_agent.key_status(record)}`."]
        flagged = record.get("flags") or []
        if not flagged:
            lines.append("- Flagged key columns: none.")
        for row in flagged:
            lines.append("- " + cell(key_flag_item(name, row)))
        if not record.get("key"):
            lines.append("- Why there is no key: "
                         + cell(no_key_reason(record)) + ".")
        joined = key_agent.join_lines(record, master)
        if joined:
            lines += ["", "Join to the master:", ""]
            lines += [cell(line) for line in joined]
        lines += ["", "Identification universe:", ""]
        lines += _blocks(key_agent.universe_lines(record))
        lines += ["", "Path:", ""]
        lines += [cell(line) for line in key_agent.path_lines(record)]
        lines.append("")
    return lines


def _keep_rule_lines(result: dict, outcome: dict | None) -> list[str]:
    """The Markdown table of the keep rules and the counts behind them.

    For each merge with a keep rule: the counts the person saw when they
    typed it, the counts of the first check run when Stata counted the
    step again after an earlier rule, and the counts of the last run.
    The three are _merge == 1, 2 and 3.
    """
    plan = _plan_view(result)
    ruled = [step for step in plan.get("steps") or []
             if step.get("operation") == "merge" and step_keep(step)]
    if not ruled:
        return []

    def three(counts) -> str:
        counts = merge_counts(counts)
        return (f"{counts['merge1']} / {counts['merge2']} / "
                f"{counts['merge3']}" if counts else "")

    lines = ["## Keep rules", "",
             "The counts are _merge == 1 / 2 / 3. \"Typed from\" is what "
             "the person saw when they typed the rule.", "",
             "| step | input | keep | typed from | first check run | "
             "last run | rows kept |",
             "|---|---|---|---|---|---|---|"]
    used = _keeps_used(outcome)
    for step in ruled:
        counts = run_counts(outcome, step["n"])
        kept = (counts.get("kept") if used.get(step["n"])
                == step_keep(step) else None)
        lines.append(
            f"| {step['n']} | `{step['input']}` "
            f"| {keep_text(step_keep(step))} "
            f"| {three(step.get('keep_counts')) or 'no count'} "
            f"| {three(step.get('first_check_counts'))} "
            f"| {three(counts)} | {'' if kept is None else kept} |")
    lines.append("")
    return lines


def _candidate_combinations(record: dict) -> list[dict]:
    """The distinct candidate keys explored, in order, with their counts.

    New records carry the chronological path. ``rejected`` is retained as a
    fallback for older reports. The submitted key is included once even when
    the agent submitted it without a preceding measure_key call.
    """
    candidates: list[dict] = []
    seen: set[tuple[str, ...]] = set()

    def add(columns, counts=None, selected=False) -> None:
        key = tuple(str(column) for column in columns or [])
        if not key or key in seen:
            if selected and key:
                for row in candidates:
                    if tuple(row["key"]) == key:
                        row["selected"] = True
                        for field in ("rows", "distinct", "duplicates",
                                      "rows_with_a_missing_key_value"):
                            if row[field] is None and counts is not None:
                                row[field] = counts.get(field)
            return
        seen.add(key)
        counts = counts or {}
        candidates.append({
            "key": list(key),
            "rows": counts.get("rows"),
            "distinct": counts.get("distinct"),
            "duplicates": counts.get("duplicates"),
            "rows_with_a_missing_key_value":
                counts.get("rows_with_a_missing_key_value"),
            "selected": bool(selected),
        })

    # The path supplies order, while rejected supplies counts in reports made
    # before paths were recorded.
    rejected = {tuple(row.get("key") or []): row
                for row in record.get("rejected") or []}
    for step in record.get("path") or []:
        if step.get("tool") != "measure_key" \
                or str(step.get("outcome") or "").startswith("refused:"):
            continue
        key = tuple(step.get("columns") or [])
        add(key, rejected.get(key), key == tuple(record.get("key") or []))
    for key, counts in rejected.items():
        add(key, counts)

    selected = tuple(record.get("key") or [])
    if selected:
        add(selected, record, True)
    return candidates


UNIQUE_ID_COLUMNS = ["dataset name", "duplicate cases", "unique ID",
                     "join to the master"]
# What the uniqueness table says of a U dataset before the joins: the
# key agent submits them after the duplicate step.
JOIN_PENDING = "after the duplicate step"


def join_cell(record: dict, plan: dict | None = None) -> str:
    """The join of one key record in a few words, for the tables.

    "master", "appended", "hhid pid = hhid line (1:1)", or "NO JOIN".
    An empty text for a record of a session that knew no master. With the
    ``plan``, the cardinality is the merge type assembly.do runs. When it
    is not the measured one, the cell gives both and why, for example
    "hhid pid quarter (m:1, measured 1:1, because step 2 repeats rows of
    the master)".
    """
    position = record.get("position")
    if position == key_agent.MASTER_POSITION:
        return "master"
    if position == key_agent.APPENDED:
        return "appended to the master"
    if position != key_agent.USED:
        return ""
    if record.get("join_pending"):
        return JOIN_PENDING
    join = record.get("join")
    # The plan is the last word: a join the session's trial placement
    # refused can fit the plan once the code leaves repeated keys out.
    name = str(record.get("dataset"))
    step = _merge_step(plan, name)
    left_out = any(gone.get("dataset") == name
                   for gone in (plan or {}).get("no_join") or [])
    if not join or left_out or (record.get("join_problem") and not step):
        return "NO JOIN"
    pairs = key_agent.join_pairs(join.get("master_columns"),
                                 join.get("columns"))
    measured = str(join.get("cardinality") or "")
    runs = str((step or {}).get("expected") or measured)
    if not step or runs == measured:
        return f"{pairs} ({measured})"
    return (f"{pairs} ({runs}, measured {measured}, because "
            + _type_reason(plan or {}, step, measured) + ")")


def _merge_step(plan: dict | None, name: str) -> dict | None:
    """The merge step of one dataset in the plan, or None."""
    return next((step for step in (plan or {}).get("steps") or []
                 if step.get("operation") == "merge"
                 and step.get("input") == name), None)


def _type_reason(plan: dict, step: dict, measured: str) -> str:
    """Why a merge runs as another type than its join was measured."""
    why = []
    name = str(step.get("input"))
    left = duplicate_agent.left_out_of(duplicate_agent.entry_of(plan, name))
    if left and measured in (ONE_TO_MANY, "m:m"):
        why.append(f"the repeated keys of {name} are left out of the "
                   "merge")
    earlier = _repeats_before(plan, step)
    if earlier:
        why.append(earlier)
    return " and ".join(why) or "of its place in the plan"


def _repeats_before(plan: dict, step: dict) -> str:
    """``step 6 repeats rows of the master``, when an earlier 1:m merge
    makes this step run as m:1, or ""."""
    earlier = [other for other in plan.get("steps") or []
               if other.get("operation") == "merge"
               and other.get("expected") == ONE_TO_MANY
               and int(other.get("n") or 0) < int(step.get("n") or 0)]
    if earlier and str(step.get("expected")) in (MANY_TO_ONE, "m:m"):
        return f"step {earlier[-1]['n']} repeats rows of the master"
    return ""


def no_join_reason(record: dict, plan: dict | None = None) -> str:
    """Why one U key record has no join that fits, or "".

    With the ``plan``, a dataset the plan merges has no such reason, and
    a dataset the plan leaves out has the plan's own reason.
    """
    if record.get("position") != key_agent.USED \
            or record.get("join_pending"):
        return ""
    name = str(record.get("dataset"))
    if _merge_step(plan, name):
        return ""
    for gone in (plan or {}).get("no_join") or []:
        if gone.get("dataset") == name and gone.get("reason"):
            return str(gone["reason"])
    if record.get("join_problem"):
        return str(record["join_problem"])
    if record.get("join"):
        return ""
    return no_join_entry(str(record.get("dataset")), record)["reason"]


def unique_id_findings(result: dict) -> dict:
    """A compact, auditable key report for every dataset in the prep run."""
    datasets = []
    for record in result.get("keys") or []:
        key = list(record.get("key") or [])
        candidates = _candidate_combinations(record)
        selected_at = next((i for i, row in enumerate(candidates)
                            if row["selected"]), None)
        universe = []
        selected = set(key)
        dtypes = record.get("dtypes") or {}
        for row in record.get("universe") or []:
            flags = [str(flag.get("reason") or "")
                     for flag in row.get("flags") or []]
            universe.append({
                "variable": row.get("variable"),
                "in_selected_id": row.get("variable") in selected,
                "role": row.get("role") or "",
                "storage_type": dtypes.get(row.get("variable"), ""),
                "may_key": bool(row.get("may_key")),
                "reason": row.get("reason") or "",
                "flags": [flag for flag in flags if flag],
                "block": row.get("block") or "",
            })
        join = record.get("join") or None
        datasets.append({
            "dataset": record.get("dataset"),
            "candidate_key": key,
            "position": record.get("position") or "",
            "join_to_the_master": join_cell(record, result),
            "join": ({name: join.get(name) for name in (
                "from_dataset", "master_side", "master_columns", "columns",
                "cardinality", "measured", "reason", "flags")}
                if join else None),
            "join_problem": no_join_reason(record, result),
            "join_attempts": [dict(attempt) for attempt in
                              record.get("join_attempts") or []],
            "status": key_agent.key_status(record),
            "verdict": ("unique primary key confirmed"
                        if record.get("unique") else "no unique key confirmed"),
            "rows": int(record.get("rows") or 0),
            "distinct_key_combinations": int(record.get("distinct") or 0),
            "duplicate_rows_on_key": int(record.get("duplicates") or 0),
            "rows_with_a_missing_key_component":
                int(record.get("rows_with_a_missing_key_value") or 0),
            "candidate_combinations_explored_before_selection":
                selected_at if selected_at is not None else len(candidates),
            "candidate_combinations_explored_total": len(candidates),
            "candidate_combinations": candidates,
            "variables": universe,
        })
    return {"survey": result.get("survey"), "datasets": datasets}


def unique_id_table_cells(report: dict) -> list[list[Any]]:
    """The three-column uniqueness table, with one style for each row.

    A zero-duplicate row is green. Any positive duplicate count is marked in
    words as well as yellow, so redirected and plain PowerShell output keeps
    the warning when colour is unavailable.
    """
    rows = []
    for finding in report.get("datasets") or []:
        duplicates = int(finding.get("duplicate_rows_on_key") or 0)
        duplicate_cell = (str(duplicates) if duplicates == 0
                          else f"{duplicates} FLAGGED")
        key = " ".join(finding.get("candidate_key") or []) or "(none)"
        style = "green" if duplicates == 0 else "yellow"
        joined = str(finding.get("join_to_the_master") or "")
        rows.append([(str(finding.get("dataset") or ""), style),
                     (duplicate_cell, style), (key, style),
                     (joined, "yellow" if joined == "NO JOIN" else style)])
    return rows


def render_uniqueness(result: dict, ui: Any = None) -> None:
    """Show the key findings before any assembly plan or Stata run."""
    ui = ui or _ui()
    report = unique_id_findings(result)
    rows = unique_id_table_cells(report)
    if rows:
        ui.flat_table(UNIQUE_ID_COLUMNS, rows,
                      justify={"duplicate cases": "right"})
    else:
        ui.styled("   no dataset received a key finding.", "yellow")
    for finding in report.get("datasets") or []:
        if finding.get("join_problem"):
            ui.styled(f"   {finding['dataset']} has no join to the master: "
                      f"{finding['join_problem']}.", "yellow")


JOIN_COLUMNS = ["dataset name", "join to the master"]


def render_joins(result: dict, ui: Any = None) -> None:
    """Show the join of each U dataset, after the duplicate step.

    The joins are measured on the data after the duplicate rules. A U
    dataset with no join that fits is NO JOIN in yellow, and a line under
    the table gives the measured reason and says that it is left out. When
    the plan is in ``result``, each join shows the merge type assembly.do
    runs, with the measured type when the two differ (``join_cell``).

    The line starts "X has no join to the master: ". The pilot screen
    shows one short flag for each such dataset and skips the line by that
    start (prep_screen._NO_JOIN), so the start must stay.
    """
    ui = ui or _ui()
    rows = []
    reasons = []
    for record in result.get("keys") or []:
        if record.get("position") != key_agent.USED:
            continue
        cell = join_cell(record, result)
        style = "yellow" if cell == "NO JOIN" else "green"
        rows.append([(str(record.get("dataset") or ""), style),
                     (cell, style)])
        why = no_join_reason(record, result)
        if why:
            reasons.append(f"{record.get('dataset')} has no join to the "
                           f"master: {why.rstrip('.')}. It is left out.")
    if rows:
        ui.flat_table(JOIN_COLUMNS, rows)
    for line in reasons:
        ui.styled(f"   {line}", "yellow")


def duplicate_step(survey_id: str, reader, records: list[dict],
                   roles: dict[str, str], duplicates, shown) -> dict:
    """The duplicate step, between the uniqueness table and the joins.

    For each dataset whose best key leaves duplicates, the agent reads
    their nature and submits rules; the code accepts the rules only when
    no duplicate of the resolved key remains. ``duplicates(session)``
    asks the step's own consent and returns the runner, or None. Without
    a runner nothing is sent, and each best key keeps its duplicates.
    The screen shows the duplicates table and the agent's reasons.
    """
    if hasattr(shown, "step"):
        shown.step("duplicates")
    else:
        shown.styled("=== duplicates ===", "bold cyan")
    if not duplicate_agent.targets_of(records):
        found = duplicate_agent.skipped_result(
            records, duplicate_agent.NO_DUPLICATES, "", survey_id)
        duplicate_agent.render(found, shown)
        return found
    session = duplicate_agent.DuplicateSession(reader, records, roles=roles)
    runner = None
    why = "no duplicate agent was given to this run, so no model call was made"
    if duplicates is not None:
        why = ("the duplicate step was not confirmed, so no model call was "
               "made")
        try:
            runner = duplicates(session)
        except Exception as exc:  # noqa: BLE001 - one line, never a crash
            why = (f"the duplicate agent could not start: "
                   f"{type(exc).__name__}")
            runner = None
    if runner is None:
        status = (duplicate_agent.DECLINED if duplicates is not None
                  else duplicate_agent.NOT_RUN)
        found = duplicate_agent.skipped_result(
            records, status, session.skip_reason or why, survey_id)
    else:
        found = duplicate_agent.run_duplicate_agent(session, runner,
                                                    survey_id)
    code_rules(found, reader, records)
    duplicate_agent.render(found, shown)
    return found


def code_rules(found: dict, reader, records: list[dict]) -> dict:
    """The rules the code sets with no model call, after the duplicate
    step. Changes ``found`` in place and returns it.

    First the code drops the exact copies of every dataset whose best key
    still has duplicates (``duplicate_agent.code_rules``). Then, in each U
    dataset, it leaves every row of a key that two or more different rows
    share out of the merge, so each row of the master stays once. It does
    that only when the running master after the appends holds its key
    once (``master_holds_its_key``). When the master repeats its own key,
    a U dataset cut to one row per key would still meet several master
    rows, so the join stays as the measurement finds it.
    """
    duplicate_agent.code_rules(found, reader)
    used = {str(record.get("dataset")) for record in records
            if record.get("position") == key_agent.USED}
    still = [str(record.get("dataset")) for record
             in found.get("datasets") or []
             if record.get("status") != duplicate_agent.RESOLVED
             and str(record.get("dataset")) in used]
    if still and master_holds_its_key(found, reader, records):
        duplicate_agent.code_rules(found, reader, leave_out=still)
    return found


def master_holds_its_key(found: dict, reader, records: list[dict]) -> bool:
    """Whether the running master after the appends holds each value of its
    key once, after the duplicate rules of the master and its slices.

    The same rule as the plan's start (``appended_start``), on the data
    after the rules.
    """
    stack = ([str(r.get("dataset")) for r in records
              if r.get("position") == key_agent.MASTER_POSITION]
             + [str(r.get("dataset")) for r in records
                if r.get("position") == key_agent.APPENDED])
    if not stack:
        return False
    rules = duplicate_agent.resolutions(found)
    work = (duplicate_agent.ResolvedReader(reader, {
        name: duplicate_agent.plan_entry(record)
        for name, record in rules.items()}) if rules else reader)
    effective = {}
    for record in records:
        name = str(record.get("dataset"))
        effective[name] = key_agent.effective_record(
            dict(record, duplicate_resolution=rules[name])
            if name in rules else record)
    master = effective.get(stack[0]) or {}
    if not master.get("key"):
        return False
    return bool(appended_start([{"file": name} for name in stack], work,
                               master, effective)["unique"])


def write_unique_id_reports(result: dict, out_dir: Path) -> dict[str, Path]:
    """Write the uniqueness reports as soon as key measurement finishes."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = unique_id_findings(result)
    json_path = out_dir / UNIQUE_ID_JSON_NAME
    json_path.write_text(json.dumps(report, indent=2, default=str),
                         encoding="utf-8")
    md_path = out_dir / UNIQUE_ID_MD_NAME
    md_path.write_text(_unique_id_markdown(report), encoding="utf-8")
    return {"unique_id_json": json_path, "unique_id_md": md_path}


def _unique_id_markdown(report: dict) -> str:
    """Human-readable companion to unique-id-findings.json."""
    def cell(value: Any) -> str:
        if isinstance(value, bool):
            value = "yes" if value else "no"
        return " ".join(str(value if value is not None else "").split()).replace(
            "|", "\\|")

    lines = ["# Unique-ID findings", "",
             "One section per dataset. Candidate-combination counts are "
             "distinct key sets measured by harmonization-prep; repeated "
             "measurements of the same set count once.", "",
             f"- Survey: `{cell(report.get('survey'))}`", "",
             "## Uniqueness summary", "",
             "| Dataset name | Duplicate cases | Unique ID | Join to the "
             "master |",
             "|---|---:|---|---|"]
    for finding in report.get("datasets") or []:
        duplicates = finding["duplicate_rows_on_key"]
        duplicate_cell = (str(duplicates) if duplicates == 0
                          else f"{duplicates} **FLAGGED**")
        key = " ".join(finding["candidate_key"]) or "(none)"
        joined = finding.get("join_to_the_master") or ""
        lines.append("| " + " | ".join([
            cell(finding["dataset"]), duplicate_cell, f"`{cell(key)}`",
            ("**NO JOIN**" if joined == "NO JOIN" else cell(joined))])
            + " |")
    if not report.get("datasets"):
        lines.append("| (none) |  |  |  |")
    lines.append("")
    for finding in report.get("datasets") or []:
        key = " ".join(finding["candidate_key"]) or "(none)"
        lines += [f"## `{cell(finding['dataset'])}`", "",
                  "| Measure | Result |", "|---|---:|",
                  f"| Candidate key | `{cell(key)}` |",
                  f"| Rows | {finding['rows']} |",
                  "| Distinct key combinations | "
                  f"{finding['distinct_key_combinations']} |",
                  "| Duplicate rows on key | "
                  f"{finding['duplicate_rows_on_key']} |",
                  "| Rows with a missing key component | "
                  f"{finding['rows_with_a_missing_key_component']} |",
                  "| Candidate combinations explored before selection | "
                  f"{finding['candidate_combinations_explored_before_selection']} |",
                  "| Candidate combinations explored including selection | "
                  f"{finding['candidate_combinations_explored_total']} |",
                  f"| Verdict | **{cell(finding['verdict'])}** |", "",
                  "### Variables considered", "",
                  "| Variable | In selected ID? | Role | May key? | Reason | "
                  "Flags or block |",
                  "|---|---|---|---|---|---|"]
        for row in finding["variables"]:
            marks = list(row["flags"])
            if row["block"]:
                marks.append("block: " + row["block"])
            lines.append("| " + " | ".join([
                f"`{cell(row['variable'])}`", cell(row["in_selected_id"]),
                cell(row["role"]), cell(row["may_key"]), cell(row["reason"]),
                cell("; ".join(marks))]) + " |")
        if not finding["variables"]:
            lines.append("| (none) |  |  |  |  |  |")
        lines += ["", "### Candidate combinations", "",
                  "| Order | Candidate | Rows | Distinct | Duplicates | "
                  "Missing-key rows | Selected? |",
                  "|---:|---|---:|---:|---:|---:|---|"]
        for number, row in enumerate(finding["candidate_combinations"], 1):
            lines.append("| " + " | ".join([
                str(number), f"`{cell(' '.join(row['key']))}`",
                cell(row["rows"]), cell(row["distinct"]),
                cell(row["duplicates"]),
                cell(row["rows_with_a_missing_key_value"]),
                cell(row["selected"])]) + " |")
        if not finding["candidate_combinations"]:
            lines.append("|  | (none measured) |  |  |  |  |  |")
        lines.append("")
        lines += _unique_id_join_lines(finding, cell)
    return "\n".join(lines)


def _unique_id_join_lines(finding: dict, cell) -> list[str]:
    """The join section of one dataset in unique-id-findings.md.

    A U dataset shows the master's columns = its columns, where the master
    side comes from, the measured cardinality, the counts and the model's
    reason, or why it has no join; then each refused attempt with its
    measured reason. The master and an appended slice say they need no
    join. A record of a session with no master shows nothing.
    """
    position = finding.get("position")
    if not position:
        return []
    lines = ["### Join to the master", ""]
    if position == key_agent.MASTER_POSITION:
        return lines + ["The master: every U dataset joins it.", ""]
    if position == key_agent.APPENDED:
        return lines + ["A period slice of the master's module: the plan "
                        "appends it, so it needs no join.", ""]
    join = finding.get("join")
    name = cell(finding.get("dataset"))
    if join:
        measured = join.get("measured") or {}
        side = key_agent.master_side_phrase(join.get("from_dataset", ""),
                                            join.get("master_side"))
        lines += ["| Measure | Result |", "|---|---|",
                  f"| Master columns | `{cell(' '.join(join.get('master_columns') or []))}` |",
                  f"| Columns of {name} | `{cell(' '.join(join.get('columns') or []))}` |",
                  f"| Master side | {cell(side)} |",
                  f"| Cardinality | {cell(join.get('cardinality'))} |",
                  f"| Rows of the master side | {cell(measured.get('rows_a'))} |",
                  f"| Rows of {name} | {cell(measured.get('rows_b'))} |",
                  "| Distinct combinations on both sides | "
                  f"{cell(measured.get('distinct_shared'))} |",
                  "| Rows of the master side with a partner | "
                  f"{cell(measured.get('matched_rows_a'))} of "
                  f"{cell(measured.get('rows_a'))} |",
                  f"| Rows of {name} with a partner | "
                  f"{cell(measured.get('matched_rows_b'))} of "
                  f"{cell(measured.get('rows_b'))} |",
                  f"| The model's reason | {cell(join.get('reason'))} |", ""]
    if finding.get("join_problem"):
        lines += [f"**No join.** {cell(finding['join_problem'])}.", ""]
    attempts = key_agent.distinct_attempts(finding.get("join_attempts")
                                           or [])
    if attempts:
        lines += ["Refused join attempts:", ""]
        lines += [f"{number}. {cell(key_agent.attempt_sentence(attempt))}."
                  for number, attempt in enumerate(attempts, 1)]
        lines.append("")
    return lines


def write_reports(result: dict, out_dir: Path) -> dict[str, Path]:
    """Write assembly-plan.json and assembly-plan.md into ``out_dir``.

    ``out_dir`` may be a drive alias of the prep folder. Every path the two
    files name is the durable one (``durable_text``), because the files
    outlive the alias.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    json_path = out_dir / JSON_NAME
    json_path.write_text(durable_text(json.dumps(result, indent=2,
                                                 default=str)),
                         encoding="utf-8")
    written["json"] = json_path
    md_path = out_dir / MD_NAME
    md_path.write_text(durable_text(_markdown(result)), encoding="utf-8")
    written["md"] = md_path
    written.update(write_unique_id_reports(result, out_dir))
    if result.get("duplicates"):
        written.update(duplicate_agent.write_reports(result["duplicates"],
                                                     out_dir))
    return written


def remove_stale_outputs(out_dir: Path) -> list[str]:
    """Remove this step's files from an earlier run. Returns what went.

    An assembled.dta that an older version saved beside the reports goes
    too. A dataset left by an earlier run reads as today's, and it
    can hold datasets the survey no longer has.
    """
    out_dir = Path(out_dir)
    removed = []
    for name in OUTPUT_NAMES:
        path = out_dir / name
        if path.exists():
            path.unlink()
            removed.append(name)
    return removed


# ---------------------------------------------------------------------------
# the questions: two typed yes answers and one typed keep rule per merge
# ---------------------------------------------------------------------------


# The head of the flag lines in a panel before a typed yes.
FLAGS_HEAD = ("  Flagged key columns. A flag never stops a column. Read each "
              "flag and the reason before you type yes:")


def _sentence_end(text: Any) -> str:
    """One piece of text as the end of a sentence, with one stop."""
    said = " ".join(str(text or "").split()).rstrip(".")
    return said + "." if said else ""


def key_flag_item(dataset: str, row: dict,
                  no_reason: str = "The model gave no reason for it.") -> str:
    """One flagged column of a key record, as a panel item.

    The dataset, the column, what the code read, and the model's reason
    from ``submit_key`` (``row["model_reason"]``). ``no_reason`` is said
    when there is none. Names and the model's words only.
    """
    flags = "; ".join(str(f) for f in row.get("flags") or []) or "a flag"
    said = f"{dataset}, key column {row.get('column')}: flag, {flags}."
    reason = _sentence_end(row.get("model_reason"))
    return said + (f" The model's reason: {reason}" if reason else
                   f" {no_reason}")


def link_flag_item(number, row: dict) -> str:
    """One flagged join column of a step, as a panel item.

    The key agent submitted the join, so the reason is the model's reason
    for the flag, from submit_join (``model_reason``). A step of a plan
    written before the joins carries the model's reason for putting the
    column in the universe (``universe_reason``).
    """
    flags = "; ".join(str(f) for f in row.get("flags") or []) or "a flag"
    said = (f"{row.get('dataset')}, join key column {row.get('column')} of "
            f"step {number}: flag, {flags}.")
    reason = _flag_reason_phrase(row)
    if not reason:
        return said
    return said + " " + reason[0].upper() + reason[1:] + "."


def flag_items(plan: dict, keys: list[dict] | None,
               numbers=None) -> list[str]:
    """The flagged key columns of the steps ``numbers``, one item each.

    ``numbers`` None means the whole plan: the master and every step. For
    one merge step the items are the flags of its input's key record, the
    flags of its link, and the flags of an earlier key record whose
    flagged column is in the step's key on the master's side. For one
    append step they are the flags of the master and of the slice. A key
    with no flag adds no item, so a plan with no flag gives [].
    """
    by_key = {str(record.get("dataset")): record for record in keys or []}
    master = str(plan.get("master") or "")
    steps = list(plan.get("steps") or [])
    wanted = None if numbers is None else {int(n) for n in numbers}
    items: list[str] = []

    def add(item: str) -> None:
        if item not in items:
            items.append(item)

    def record_items(dataset: str, columns=None) -> None:
        for row in (by_key.get(dataset) or {}).get("flags") or []:
            if columns is None or row.get("column") in columns:
                add(key_flag_item(dataset, row))

    if wanted is None:
        record_items(master)
    placed = [master]
    for step in steps:
        number = int(step.get("n") or 0)
        if wanted is None or number in wanted:
            if step.get("operation") == "append":
                record_items(master)
                record_items(step["input"])
            else:
                left, _ = step_keys(step)
                for earlier in placed:
                    record_items(earlier, set(left))
                record_items(step["input"])
                for row in join_flags(step):
                    add(link_flag_item(number, row))
        placed.append(step["input"])
    return items


def flag_block(items: list[str], indent: str = "    ") -> list[str]:
    """Panel items under their head, or [] when there is none."""
    if not items:
        return []
    return [FLAGS_HEAD] + [f"{indent}- {item}" for item in items]


def flag_lines(plan: dict, keys: list[dict] | None, numbers=None,
               indent: str = "    ") -> list[str]:
    """The panel lines of ``flag_items``, with their head, or []."""
    return flag_block(flag_items(plan, keys, numbers), indent)


def recount_lines(plan: dict, outcome: dict | None, number) -> list[str]:
    """Why Stata counts again before it asks about merge step ``number``."""
    dropping = rules_that_drop(plan, outcome, number)
    return [(f"  Before step {number}, {drops_text(dropping)} that the "
             "last run still held." if dropping else
             f"  The keep rules before step {number} changed after the last "
             "run."),
            f"  The counts of step {number} in that run no longer hold, so "
            "Stata counts again with the keep",
            f"  rules typed so far before it asks about step {number}."]


def stata_run_lines(plan: dict, do_path: Path, do_text: str, *,
                    survey_id: str = "", save_path: Path | None = None,
                    recount: list[str] | None = None,
                    keys: list[dict] | None = None) -> list[str]:
    """What the person is asked before Stata runs assembly.do.

    The check run saves nothing. The final run saves the assembled
    dataset at ``save_path``, in the survey's durable Work folder.
    ``recount`` holds the lines of a check run that counts again after a
    keep rule dropped rows (``recount_lines``). ``keys`` are the key
    records: each flagged key column of the plan is listed with its flag
    and the model's reason (``flag_lines``), because a flagged column in
    an accepted key is never hidden from the person.
    """
    digest = hashlib.sha256(do_text.encode("utf-8")).hexdigest()
    head = ("RUN the final assembly.do IN STATA and SAVE the assembled "
            "dataset" if save_path else
            "RUN assembly.do IN STATA again, as a check run with the keep "
            "rules typed so far" if recount else
            "RUN assembly.do IN STATA as a check run")
    # durable_text: the panel names the survey's real folder. A drive
    # alias that serves Python's own reads during the run is never shown.
    lines = [f"{head} for {survey_id or 'this survey'}:",
             f"  do-file: {durable_text(do_path)}",
             f"  sha256 : {digest}", ""]
    alone = one_dataset(plan)
    if alone:
        lines.append(f"  {one_dataset_sentence(plan)}")
    for step in plan.get("steps") or []:
        keep = step_keep(step)
        lines.append(f"  {step['n']}. {step['operation']} {step['input']} "
                     f"on {key_cell(step)} ({step['expected']})"
                     + (f", keep {keep_text(keep)}"
                        if step["operation"] == "merge" and keep else ""))
    for gone in plan.get("no_join") or []:
        lines.append(f"  -  {gone['dataset']} is left out: it has no join "
                     "to the master.")
    rules = duplicate_agent.panel_lines(plan)
    if rules:
        lines += [""] + rules
    flagged = flag_lines(plan, keys)
    if flagged:
        lines += [""] + flagged
    if recount:
        lines += [""] + list(recount)
    lines += [
        "",
        f"  Stata runs every step in batch, with a time limit of "
        f"{stata_run.TIME_LIMIT_MINUTES} minutes. On expiry Stata is stopped.",
        "  The raw Data folders are read-only for the run.",
        ("  The log gives the rows and the columns of the dataset. No data "
         "value is read." if alone else
         "  The log gives, for each merge, _merge == 1, _merge == 2, "
         "_merge == 3 and the rows after it. No data value is read."),
        *(["  The log also gives, for each duplicate rule, the rows it "
           "drops, and the duplicates the resolved key has left."]
          if plan.get("duplicate_rules") else []),
    ]
    if save_path:
        lines += [f"  Stata saves the assembled dataset to "
                  f"{durable_text(save_path)}.",
                  "  An earlier file of that name is removed first. Python "
                  "writes no dataset."]
    elif recount:
        lines += ["  This run saves no dataset. After it you type what to "
                  "keep after the next merges,",
                  "  and Stata runs once more to save, after another yes."]
    elif alone:
        lines += ["  This run saves no dataset. There is no merge, so there "
                  "is no keep question.",
                  "  Stata runs once more to save, after another yes."]
    else:
        lines += ["  This run saves no dataset. After it you type what to "
                  "keep after each merge,",
                  "  and Stata runs once more to save, after another yes.",
                  "  When a keep rule drops rows before a later merge, Stata "
                  "first counts that merge again,",
                  "  after another yes, so each question shows the counts "
                  "the final run will have."]
    return lines


def keep_question(step: dict, counts: dict, roles: dict[str, str] | None,
                  flags: list[str] | None = None) -> tuple[list[str], str]:
    """(the lines shown before one keep question, the prompt).

    ``flags`` are the step's flag lines (``flag_lines``), shown before
    the suggestion. A step with no flagged key column has none.
    """
    suggested, why = suggest_keep(step, roles)
    width = max(len(str(counts.get(name, ""))) for name in
                ("merge1", "merge2", "merge3"))
    lines = [
        f"Step {step['n']}. merge {step['input']} on {key_cell(step)} "
        f"({step['expected']})",
        f"  _merge == 1: {str(counts.get('merge1', '')).rjust(width)}  "
        "row(s) of the master with no match",
        f"  _merge == 2: {str(counts.get('merge2', '')).rjust(width)}  "
        f"row(s) of {step['input']} with no match",
        f"  _merge == 3: {str(counts.get('merge3', '')).rjust(width)}  "
        "matched row(s)",
        *(flags or []),
        f"  Suggested: {keep_text(suggested)}. {why}",
    ]
    prompt = (f"  Type what to keep after step {step['n']} "
              f"({KEEP_FORMS}): ")
    return lines, prompt


def ask_keep(step: dict, counts: dict, roles: dict[str, str] | None, ask,
             say, flags: list[str] | None = None) -> tuple[int, ...] | None:
    """Ask for one step's keep rule. An invalid answer is asked again once.

    ``ask(prompt)`` returns what the person typed. ``say(line)`` shows a
    line. Returns the rule, or None after two answers that are not one of
    the four forms. A suggestion is never taken without a typed answer.
    """
    lines, prompt = keep_question(step, counts, roles, flags)
    for line in lines:
        say(line)
    for attempt in (1, 2):
        try:
            answer = ask(prompt)
        except EOFError:
            answer = ""
        keep = parse_keep(answer)
        if keep:
            return keep
        typed = str(answer or "").strip()
        say(("  An empty answer is" if not typed else
             f"  '{typed[:40]}' is") + f" not one of {KEEP_FORMS}."
            + (" Type it again." if attempt == 1 else ""))
    return None


# ---------------------------------------------------------------------------
# the step
# ---------------------------------------------------------------------------


def _outcome_record(outcome: dict, plan: dict) -> dict:
    """One Stata run as the report keeps it: counts, codes and paths."""
    record = dict(outcome)
    record["plan_fingerprint"] = plan_fingerprint(plan)
    record["shape_fingerprint"] = plan_fingerprint(plan, keep=False)
    record["keeps"] = {str(step["n"]): list(step_keep(step))
                       for step in plan.get("steps") or []
                       if step["operation"] == "merge" and step_keep(step)}
    record["at_utc"] = datetime.now(timezone.utc).isoformat()
    return record


def run_in_stata(plan: dict, stata, do_path: Path, *, survey_id: str,
                 save_path: Path, stata_dir: Path, confirm, ask, say,
                 roles: dict[str, str] | None, show_table,
                 keys: list[dict] | None = None,
                 back_errors: tuple[type[BaseException], ...] = ()
                 ) -> dict[str, Any]:
    """The check runs, the keep questions and the final run.

    Returns ``{"status", "check_run", "check_runs", "final_run",
    "saved"}``. Each run waits for its own typed yes through
    ``confirm(lines)``. The keep rule of each merge is typed through
    ``ask``; an empty or invalid answer is asked again once, and a second
    one stops without saving.

    The first check run keeps every row. A keep rule that drops rows
    changes what reaches the later merges, so their counts in that run
    no longer hold. Before such a merge is asked about, Stata counts
    again with the keep rules typed so far, after its own typed yes. Each
    question therefore shows the counts the final run will have. Each
    rule keeps the counts it was typed from (``keep_counts``), and the
    final run is compared with them.

    ``keys`` are the key records. Each panel before a typed yes and each
    keep question lists the flagged key columns of the steps involved.

    CHANGED (2026-10-02, screens build): ``back_errors`` are the
    exceptions that ``confirm`` and ``ask`` raise when the person types
    back (blocks.Back). Back returns to the question before: a keep rule
    or a recount question to the keep rule of the merge before, the first
    keep rule to the question of the check run, and the question of the
    final run to the last keep rule. The keep rule that back passes is
    removed. Back at the question of the first check run goes to the
    caller. The final run saves the dataset, so no question comes after
    it here.
    """
    catch = tuple(back_errors) or ()
    do_text = do_path.read_text(encoding="utf-8")
    merges = [step for step in plan.get("steps") or []
              if step["operation"] == "merge"]

    def drop_keep(step: dict) -> None:
        for name in ("keep", "keep_counts", "first_check_counts"):
            step.pop(name, None)

    def write_do() -> str:
        text = do_file_text(plan, stata_dir, save_path.parent, survey_id)
        do_path.write_text(text, encoding="utf-8")
        return text

    # The folders the do-file must name: the survey's Data/Stata folder,
    # and the durable Work/harmonization-prep above the save folder.
    folders = {"stata_dir": stata_dir, "prep_dir": save_path.parent.parent}
    while True:
        state: dict[str, Any] = {"status": "declined", "check_run": None,
                                 "check_runs": 0, "final_run": None,
                                 "saved": ""}
        if not confirm(stata_run_lines(plan, do_path, do_text,
                                       survey_id=survey_id, keys=keys)):
            return state
        check = _outcome_record(stata_run.run_do_file(stata, do_text,
                                                      **folders), plan)
        state["check_run"] = check
        state["check_runs"] = 1
        first = check
        if not check["ok"]:
            state["status"] = "failed"
            return state
        state["status"] = "checked"
        show_table(check, "The check run of Stata counted:")

        index = 0
        restart = False
        while True:
            try:
                if index < len(merges):
                    step = merges[index]
                    if not counts_hold(plan, check, step["n"]):
                        say("")
                        reason = recount_lines(plan, check, step["n"])
                        do_text = write_do()
                        if not confirm(stata_run_lines(
                                plan, do_path, do_text, survey_id=survey_id,
                                recount=reason, keys=keys)):
                            say(f"  Stata did not count step {step['n']} "
                                "again, so no keep rule is asked for it and "
                                "nothing is saved.")
                            state["status"] = "keep_not_chosen"
                            state["stopped_at_step"] = step["n"]
                            state["recount_declined"] = True
                            return state
                        check = _outcome_record(stata_run.run_do_file(
                            stata, do_text, **folders), plan)
                        state["check_run"] = check
                        state["check_runs"] += 1
                        if not check["ok"]:
                            state["status"] = "failed"
                            return state
                        show_table(check, "Stata counted again with the "
                                          "keep rules typed so far:")
                        continue
                    say("")
                    counts = run_counts(check, step["n"])
                    keep = ask_keep(step, counts, roles, ask, say,
                                    flag_lines(plan, keys, [step["n"]]))
                    if keep is None:
                        say(f"  No keep rule was typed for step {step['n']}, "
                            "so Stata does not run again and nothing is "
                            "saved.")
                        # The rules typed so far stay, in the plan and in
                        # the do-file alike, so the two still agree. The
                        # prep chat sets the rest with set_merge_keep.
                        write_do()
                        state["status"] = "keep_not_chosen"
                        state["stopped_at_step"] = step["n"]
                        return state
                    step["keep"] = list(keep)
                    step["keep_counts"] = merge_counts(counts)
                    before = merge_counts(run_counts(first, step["n"]))
                    if check is not first and before \
                            and before != step["keep_counts"]:
                        step["first_check_counts"] = before
                    else:
                        step.pop("first_check_counts", None)
                    index += 1
                    continue
                do_text = write_do()
                if merges:
                    say("")
                    say(f"  {DO_NAME} now carries the keep rule of every "
                        "merge.")
                if not confirm(stata_run_lines(plan, do_path, do_text,
                                               survey_id=survey_id,
                                               save_path=save_path,
                                               keys=keys)):
                    state["status"] = "keep_chosen"
                    return state
                break
            except catch:
                if index == 0:
                    # Back to the question of the check run.
                    restart = True
                    break
                index -= 1
                drop_keep(merges[index])
                continue
        if restart:
            for step in merges:
                drop_keep(step)
            do_text = write_do()
            continue
        break
    final = _outcome_record(stata_run.run_do_file(stata, do_text,
                                                  save_to=save_path,
                                                  **folders), plan)
    state["final_run"] = final
    if final["ok"]:
        state["status"] = "saved"
        state["saved"] = final["saved"]
    else:
        state["status"] = "failed"
    changed = [number for number, problem in keep_problems(plan, final)
               .items() if problem["kind"] == "changed"]
    if changed:
        # The questions showed counts that hold for the final run, so this
        # happens only when the data changed between the runs.
        say("")
        say("  The final run counted step(s) "
            + ", ".join(str(number) for number in changed)
            + " differently from the counts their keep rules were typed "
            "from. See the note of each step.")
    return state


def run(survey_id: str, stata_dir: Path, out_dir: Path, classification: dict,
        runner, *, records: list[dict] | None = None, confirm=None,
        ask=None, stata=None, save_dir: Path | None = None,
        caps: dict | None = None, vocabulary: dict | None = None,
        reader=None, session=None, survey_root: Path | None = None,
        ui: Any = None,
        proposed_labels: dict[str, dict[str, str]] | None = None,
        duplicates=None, say=None,
        back_errors: tuple[type[BaseException], ...] = ()) -> dict[str, Any]:
    """The whole step for one survey: the keys, the duplicates, the joins,
    the plan, the do-file, Stata.

    ``runner`` is any object with ``run_turn(text)``; the pipeline passes
    a chat runner and the tests pass a scripted fake.

    ``stata`` is any object with ``run(code, save_to)`` that returns the
    result of ``stata_exec.run_guarded``: ``stata_run.GuardedStata`` in
    the pipeline, a fake in the tests. Without it Stata does not run, and
    the plan and the do-file are still written. ``confirm(lines)``
    returns whether Stata may run; it is asked before each run.
    ``ask(prompt)`` reads the keep rule a person types after each merge.

    ``out_dir`` is the prep folder, Work/harmonization-prep, where the
    plan, the reports and assembly.do go. It may be a short drive alias
    that serves Python's own writes during the run. ``save_dir`` is where
    Stata saves the assembled dataset: the survey's durable
    Work/harmonization-prep/assembly (``stata_run.durable_save_dir``),
    found from the survey folder when it is not given. It is never on
    the alias.

    ``session`` is the key session the runner was built around. The
    runner needs the session's tools before the first request, so a
    caller that builds a live runner has to build the session first and
    hand both of them over.

    ``survey_root`` is the survey folder whose Programs folders hold the
    harmonization do-files. They are read, never written, for the lines
    that map a local code to a GLD identifier. Without it, the folder is
    found from ``stata_dir``.

    The key agent works on the relevant datasets only. A dataset the
    classification marked X is not in its session, and the plan names it
    as not relevant. When no dataset is relevant, the runner is never
    called and there is no plan. ``proposed_labels`` is {dataset:
    {variable: label}}, the labels the label proposals supplied; the key
    agent's view shows each one with its mark.

    The key agent learns the master and the period slices appended to it
    before it starts, so it knows which datasets are U and must submit a
    join. When a U dataset has no join that fits, it is left out: Stata
    assembles the others, and the reports name the dataset with the
    measured reason.

    The order of the work is the owner's: the keys (the key agent's
    universes and keys, ``key_agent.PHASE_KEYS``), then the uniqueness
    table, then the DUPLICATE STEP, then the joins of the U datasets
    (``key_agent.PHASE_JOINS``, measured on the data after the rules),
    then the plan and assembly.do. ``duplicates(session)`` gets the
    duplicate step's session (``duplicate_agent.DuplicateSession``) and
    returns its runner, or None when the step may not run: it asks the
    step's own consent. Without it the step does not run, and each best
    key keeps its duplicates, FLAGGED.

    ``say(line)`` shows one line of the Stata runs and the keep
    questions. Without it the line prints with an indent of 3. The
    pilot's short form of the data preparation gives its own.
    """
    caps = dict(caps or {})
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {
        "survey": survey_id,
        "assembled_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "no_datasets",
        "master": "", "master_key": [], "append_key": [],
        "steps": [], "left_out": [], "no_join": [],
        "keys": [], "rows": [], "notes": [],
        "links": [], "mapping_evidence": [], "dataset_roles": {},
        "stata": {"status": "not_run", "check_run": None, "final_run": None},
        "agent": {}, "saved": "", "save_dir": "", "do_file": "",
        "reason": "", "errors": [], "not_relevant": [],
    }
    reader = reader or key_tools.DatasetReader(stata_dir)
    datasets = reader.names()
    if not datasets:
        result["reason"] = "the survey holds no .dta"
        return result
    if classification.get("status") != "classified":
        result["status"] = "no_classification"
        result["reason"] = ("the dataset classification did not run, so "
                            "there is no master to assemble onto")
        return result

    relevant = dc.relevant_datasets(classification, datasets)
    if not relevant:
        # No dataset is relevant to GLD. Nothing is measured and nothing
        # is sent: the key agent has no dataset to work on.
        plan = {"master": "", "master_key": [], "append_key": [],
                "steps": [], "left_out": [], "no_join": [],
                "reason": dc.NO_RELEVANT_SENTENCE,
                "shared_period_column": "", "period_order_read": True,
                "not_relevant": dc.not_relevant(classification)}
        _copy_plan(plan, result)
        result["status"] = "no_plan"
        root = (Path(survey_root) if survey_root
                else link_evidence.survey_root_of(stata_dir))
        if save_dir is None:
            save_dir = (stata_run.durable_save_dir(root) if root
                        else Path(durable_text(out_dir))
                        / stata_run.SAVE_FOLDERS[-1])
        result["save_dir"] = durable_text(save_dir)
        do_path = out_dir / DO_NAME
        do_path.write_text(do_file_text(plan, resolved(stata_dir),
                                        Path(save_dir), survey_id),
                           encoding="utf-8")
        result["do_file"] = durable_text(do_path)
        rows, notes = screen(plan, None, [])
        result["rows"] = rows
        result["notes"] = notes
        result["review_reason"] = needs_review(result)
        write_reports(result, out_dir)
        return result
    records = records if records is not None else dc.collect_facts(stata_dir)
    roles = key_agent.dataset_roles(classification, vocabulary)
    root = (Path(survey_root) if survey_root
            else link_evidence.survey_root_of(stata_dir))
    mappings = link_evidence.mappings(root) if root else []
    documented = link_evidence.partners(mappings)
    result["dataset_roles"] = roles
    result["mapping_evidence"] = mappings
    if session is None:
        session = key_agent.KeySession(
            reader, relevant,
            max_measurements=caps.get("max_measurements"),
            deadline_seconds=caps.get("deadline_seconds"))
    # The master and the period slices appended to it, by the same rule
    # the plan uses, so the key agent knows which datasets are U and must
    # join the master.
    master = str(classification.get("master") or "")
    stack = [entry["file"] for entry in master_group(
        plan_entries([record for record in records
                      if record["file"] in relevant],
                     classification, vocabulary), master)] if master else []
    session.set_context(roles, documented, proposed=proposed_labels,
                        master=master, group=stack,
                        outside=[name for name in datasets
                                 if name not in relevant],
                        start=session_start(reader))
    # 1. The keys. The joins wait for the duplicate step.
    keyed = key_agent.run_key_agent(
        session, runner, survey_id,
        max_requests=caps.get("max_requests"),
        max_turns=caps.get("max_turns"), phase=key_agent.PHASE_KEYS)
    result["keys"] = keyed["datasets"]
    result["errors"] = list(keyed.get("errors") or [])

    # 2. The uniqueness table. Key finding is its own visible stage.
    # Publish and show it before the duplicate step, the joins, the plan,
    # assembly.do and Stata.
    write_unique_id_reports(result, out_dir)
    shown = ui or _ui()
    render_uniqueness(result, shown)

    # 3. The duplicate step, with its own consent.
    found = duplicate_step(survey_id, reader, keyed["datasets"], roles,
                           duplicates, shown)
    result["duplicates"] = duplicate_agent.report(found)
    duplicate_agent.write_reports(found, out_dir)
    done = duplicate_agent.resolutions(found)
    work = (duplicate_agent.ResolvedReader(reader, {
        name: duplicate_agent.plan_entry(record)
        for name, record in done.items()}) if done else reader)
    session.apply_resolutions(
        {str(record["dataset"]): record
         for record in found.get("datasets") or []},
        reader=work, start=session_start(work))

    # 4. The joins of the U datasets, measured on the data after the rules.
    # A model that failed in the phase of the keys is not asked again.
    session.phase = key_agent.PHASE_JOINS
    if keyed.get("status") == "failed":
        # The joins phase is skipped, so run_key_agent cannot stamp the
        # reason. Without the stamp every U dataset would read as if the
        # model chose to submit nothing.
        why = (keyed.get("errors") or ["the model failed"])[0]
        for name in session.join_order():
            spent = session.spend.get(name)
            if spent is not None and not session.done(name)                     and not spent.get("stop"):
                spent["stop"] = ("the joins phase was not run: the model "
                                 f"failed in the phase of the keys ({why})")
        agent = key_agent.close_session(session, runner, dict(
            keyed, datasets=[], phase=key_agent.PHASE_JOINS))
    else:
        agent = key_agent.run_key_agent(
            session, runner, survey_id,
            max_requests=caps.get("max_requests"),
            max_turns=caps.get("max_turns"), phase=key_agent.PHASE_JOINS)
        agent["errors"] = list(keyed.get("errors") or []) \
            + list(agent.get("errors") or [])
    # The session's work is done. A caller that reuses the session, as
    # the prep chat's tests do, measures and submits as in one session.
    session.phase = key_agent.PHASE_BOTH
    agent["turns"] = session.turns_used
    # Each phase has its own clock and its own ceilings, so "seconds"
    # and "requests" of the joins result cover that phase alone. The
    # snapshot keeps both phases' numbers side by side.
    agent["phases"] = {
        "keys": {name: keyed.get(name) for name in (
            "turns", "stop_reason", "status", "extra_turns",
            "seconds", "requests")},
        "joins": {name: agent.get(name) for name in (
            "turns", "stop_reason", "status", "extra_turns",
            "seconds", "requests")}}
    result["agent"] = {k: v for k, v in agent.items() if k != "datasets"}
    result["keys"] = agent["datasets"]
    result["errors"] = list(agent.get("errors") or [])

    # 5. The plan and assembly.do, on the data after the rules. The plan
    # comes before the joins section, so that section shows the merge
    # type assembly.do runs.
    reader = work
    order = [record["dataset"] for record
             in sorted(agent["datasets"], key=_merge_order)]
    # The links read each key as the joins read it: after the rules.
    links = key_agent.find_links(reader, [key_agent.effective_record(record)
                                          for record in agent["datasets"]],
                                 roles, documented,
                                 str(classification.get("master") or ""),
                                 order)
    result["links"] = links
    plan = build_plan(classification, agent["datasets"], records, reader,
                      vocabulary, links=links)
    _copy_plan(plan, result)
    if session.join_datasets():
        if hasattr(shown, "step"):
            shown.step("joins")
        else:
            shown.styled("=== joins ===", "bold cyan")
        render_joins(result, shown)
    if hasattr(shown, "step"):
        shown.step("assembly")
    else:
        shown.styled("=== assembly ===", "bold cyan")

    if save_dir is None:
        # Without a survey folder, the prep folder itself holds the
        # assembly folder, by its durable name.
        save_dir = (stata_run.durable_save_dir(root) if root
                    else Path(durable_text(out_dir))
                    / stata_run.SAVE_FOLDERS[-1])
    save_dir = Path(save_dir)
    result["save_dir"] = durable_text(save_dir)
    # The raw folder in the resolved spelling, which is the spelling of
    # the save folder too. The do-file's path_in_stata and the guard's
    # check of it then read the same text.
    raw_dir = resolved(stata_dir)
    do_path = out_dir / DO_NAME
    do_path.write_text(do_file_text(plan, raw_dir, save_dir,
                                    survey_id), encoding="utf-8")
    # out_dir may be a drive alias. The report names the durable path.
    result["do_file"] = durable_text(do_path)

    outcome = None
    if not saves_a_dataset(plan):
        # A plan with one dataset and a key runs in Stata like any plan,
        # and so does a plan whose U datasets are all left out with no
        # join: Stata saves the master. Only a plan that cannot save a
        # dataset stops here.
        result["status"] = "no_plan"
        if not result["reason"]:
            result["reason"] = ("no dataset could be joined onto the master"
                                if plan["left_out"] else
                                "the plan holds no step")
    elif stata is None:
        result["status"] = "planned"
        result["stata"]["status"] = "no_stata"
    elif confirm is None or ask is None:
        result["status"] = "planned"
        result["stata"]["status"] = "declined"
    else:
        def show_table(check: dict, title: str) -> None:
            rows, notes = screen(plan, check, agent["datasets"])
            shown.styled(f"   {title}", "dim")
            shown.flat_table(COLUMNS, table_cells(rows), justify=JUSTIFY)
            counted = duplicate_agent.stata_rows(plan, check)
            if counted:
                # The Stata counts of each duplicate rule, next to the
                # tool's counts, from the GLD_DUP lines of the log.
                shown.styled("   The duplicate rules, as Stata counted "
                             "them:", "dim")
                shown.flat_table(duplicate_agent.STATA_COLUMNS, counted,
                                 justify={"rows the tool drops": "right",
                                          "rows Stata dropped": "right",
                                          "duplicates Stata left": "right"})
            if notes:
                shown.footnotes(f"Notes ({len(notes)})", notes)

        def printed(line: str) -> None:
            print(("   " + line) if line else "")

        state = run_in_stata(
            plan, stata, do_path, survey_id=survey_id,
            save_path=save_dir / DATA_NAME, stata_dir=raw_dir,
            confirm=confirm, ask=ask, say=say or printed, roles=roles,
            show_table=show_table, keys=agent["datasets"],
            back_errors=back_errors)
        _copy_plan(plan, result)
        result["stata"] = {"status": state["status"],
                           "check_run": state["check_run"],
                           "check_runs": state["check_runs"],
                           "final_run": state["final_run"]}
        for name in ("stopped_at_step", "recount_declined"):
            if state.get(name):
                result["stata"][name] = state[name]
        result["saved"] = state["saved"]
        result["status"] = {"declined": "planned", "failed": "stata_failed",
                            "checked": "checked",
                            "keep_not_chosen": "keep_not_chosen",
                            "keep_chosen": "keep_chosen",
                            "saved": "assembled"}[state["status"]]
        outcome = state["final_run"] or state["check_run"]
        if outcome and not outcome["ok"]:
            result["errors"].append(failure_sentence(plan, outcome))

    rows, notes = screen(plan, outcome, agent["datasets"])
    result["rows"] = rows
    result["notes"] = notes
    result["review_reason"] = needs_review(result)
    write_reports(result, out_dir)
    return result


def _copy_plan(plan: dict, result: dict) -> None:
    """The plan fields of build_plan's answer, copied into the report."""
    result["master"] = plan["master"]
    result["master_key"] = plan["master_key"]
    result["append_key"] = plan["append_key"]
    result["steps"] = plan["steps"]
    result["left_out"] = plan["left_out"]
    result["no_join"] = plan.get("no_join") or []
    result["not_relevant"] = plan.get("not_relevant") or []
    result["reason"] = plan["reason"]
    result["shared_period_column"] = plan["shared_period_column"]
    result["period_order_read"] = plan["period_order_read"]
    if plan.get("duplicate_rules"):
        result["duplicate_rules"] = plan["duplicate_rules"]
    else:
        result.pop("duplicate_rules", None)


def needs_review(result: dict) -> str:
    """Why a person should look at the table, or "" when nothing asks."""
    problems = []
    if result.get("reason") == dc.NO_RELEVANT_SENTENCE:
        problems.append(dc.NO_RELEVANT_SENTENCE)
    if result.get("no_join"):
        problems.append(incomplete_text(result))
    for entry in duplicate_agent.read_by_plan(_plan_view(result)):
        left = duplicate_agent.left_out_of(entry)
        if left:
            problems.append(
                f"{left['keys']} key(s) of {entry['dataset']} left out of "
                f"the merge, {left['rows']} row(s) that share a key and "
                "differ: resolve them with the duplicate step or with "
                "set_duplicate_rules")
    if result.get("left_out"):
        problems.append(f"{len(result['left_out'])} dataset(s) left out of "
                        "the plan")
    unsolved = [k for k in result.get("keys") or [] if not k.get("key")]
    if unsolved:
        problems.append(f"{len(unsolved)} dataset(s) with no key")
    renamed = [step for step in result.get("steps") or []
               if step.get("operation") == "merge" and renamed_keys(step)]
    if renamed:
        problems.append(f"{len(renamed)} step(s) joined on key columns "
                        "that carry another name in the using file")
    # A dataset whose rules leave duplicates is still duplicated: the
    # code's drop of the exact copies can leave some in the master.
    duplicated = [k for k in result.get("keys") or [] if k.get("duplicates")
                  and (not key_agent.resolution_of(k)
                       or int(key_agent.resolution_of(k).get(
                           "duplicates_after") or 0))]
    if duplicated:
        problems.append(f"{len(duplicated)} dataset(s) still duplicated "
                        "after the best key")
    outcome = last_outcome(result)
    plan = _plan_view(result)
    if outcome is not None and not outcome.get("ok"):
        number = outcome.get("last_step")
        problems.append("Stata stopped" + (f" at step {number}"
                                           if number else ""))
    found = extra_rows(plan, outcome)
    if found:
        problems.append(f"{DATA_NAME} has {found['rows']} rows, "
                        f"{found['extra']} more than the master after the "
                        "appends")
    if outcome is not None:
        unmatched = sum(1 for entry in outcome.get("steps") or []
                        if entry.get("merge1") or entry.get("merge2"))
        if unmatched:
            problems.append(f"{unmatched} merge(s) with unmatched rows")
        differ = differs_from_expected(plan, outcome)
        if differ:
            problems.append(f"{len(differ)} merge(s) whose Stata counts "
                            "differ from the plan's")
    found = list(keep_problems(plan, outcome).values())
    changed = sum(1 for problem in found if problem["kind"] == "changed")
    blind = sum(1 for problem in found if typed_before_count(problem))
    waiting = sum(1 for problem in found if problem["kind"] == "not counted"
                  and not typed_before_count(problem))
    if changed:
        problems.append(f"{changed} merge(s) whose counts changed after the "
                        "keep rule was typed")
    if blind:
        problems.append(f"{blind} keep rule(s) typed before Stata counted "
                        "the step")
    if waiting:
        problems.append(f"{waiting} keep rule(s) typed from counts that "
                        "Stata has not confirmed with the keep rules before "
                        "them")
    unset = [step for step in result.get("steps") or []
             if step.get("operation") == "merge" and not step_keep(step)]
    if unset and outcome is not None and outcome.get("ok"):
        problems.append(f"{len(unset)} merge(s) with no keep rule yet")
    return "; ".join(problems)
