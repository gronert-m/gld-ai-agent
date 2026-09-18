"""Put one survey's datasets together, and write the code that does it.

The output a person reads is a PLAN: the ordered list of appends and
merges that turns the separate delivered files into one dataset. The
uniqueness work behind it is evidence, not the product. A note appears
only where something can change the result.

The step runs in four parts.

  1. THE KEYS. A bounded agent session proposes a key per dataset and the
     code measures it. The agent never sees a value. The rule about what
     a key column may be lives in ``key_columns.py`` and is enforced in
     code. See ``key_agent.py``.
  2. THE PLAN, built here, in code, from the classification, the keys
     and the links. The period slices of one module are appended first,
     in period order, starting from the master. Then every remaining
     dataset is merged on, from the coarsest level to the finest, and the
     lookup, crosswalk and aggregate tables last. Every step is decided
     against the RUNNING master, which is the dataset the earlier steps
     leave behind. A step joins on the deepest key both sides carry, or,
     when the keys share no name, on a LINK: a join key that may repeat
     on the master's side and may carry another name on each side, which
     ``key_agent.find_links`` proposed and measured. A dataset that would
     multiply the rows is left out with its reason and its status.
  3. THE RUN. Every step is run locally with pandas and measured: matched
     rows, unmatched rows on each side, duplicates created, rows with a
     missing key value, and every type or leading-zero mismatch the run
     had to fix. The assembled dataset is saved only after a typed yes.
  4. THE DO-FILE. ``assembly.do`` reproduces exactly those steps, in the
     same order, with the same keys, one comment per step. It is written
     whether or not the run is approved, because the plan is the product
     and a person may want to run it in Stata themselves.

No model call happens here. The one model session is the key agent's, and
the pipeline asks before it starts.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import dataset_classification as dc
import key_agent
import key_columns
import key_tools
import link_evidence

HERE = Path(__file__).resolve().parent
CODES = HERE.parent

JSON_NAME = "assembly-plan.json"
MD_NAME = "assembly-plan.md"
DO_NAME = "assembly.do"
DATA_NAME = "assembled.dta"
OUTPUT_NAMES = (JSON_NAME, MD_NAME, DO_NAME, DATA_NAME)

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


def _shared_period_column(members: list[dict], reader) -> str:
    """The period column every member carries as a constant, or "".

    Two month slices of one file are each unique on the household and the
    person. After the append they are not, because the same person is in
    both months. The period column is what separates them, and it is an
    allowed key column, so the key of the appended master carries it.
    Without this the plan would claim a 1:1 merge that is really m:1.
    """
    names = set()
    for member in members:
        if not member["facts"].get("period_is_constant"):
            return ""
        name = member.get("period_variable")
        if not name:
            return ""
        names.add(str(name))
    if len(names) != 1:
        return ""
    name = names.pop()
    for member in members:
        labels = dict(reader.columns(member["file"]))
        if name not in labels:
            return ""
        if not key_columns.decide(name, labels.get(name, "")).allowed:
            return ""
    return name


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
    """The key as the table shows it: ``dist_code = subnatid2`` for two names."""
    left, right = step_keys(step)
    return " ".join(l if l == r else f"{l} = {r}"
                    for l, r in zip(left, right))


def using_columns(step: dict, reader) -> set[str]:
    """The using file's columns as the join meets them.

    The columns the step drops are gone, and the renamed key columns
    carry the master's names.
    """
    try:
        names = [name for name, _ in reader.columns(step["input"])]
    except Exception:  # noqa: BLE001 - the run reports a file it cannot read
        return set()
    rename = dict(renamed_keys(step))
    dropped = set(step.get("using_columns_dropped") or [])
    return {rename.get(name, name) for name in names if name not in dropped}


def _type_fixes(reader, using_file: str, columns: list[str],
                source_of: dict[str, str],
                rename: dict[str, str] | None = None) -> list[dict]:
    """The key columns that do not line up across the two files.

    Measured before anything runs, so the do-file can carry the fix even
    on a run nobody approved.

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
    the fill would turn the whole column into text, so every row of the
    master would carry "7.0" in place of the number 7. Stata refuses the
    same replace with r(109), so the saved file and the do-file would
    disagree as well. Such a column is left alone: the master keeps its
    own values, a row only the using file holds stays empty there, and
    the note says so.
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


def _merge_order(record: dict) -> tuple[int, int, str]:
    """Coarsest level first, then the shortest key, then the file name.

    The order matters because a 1:m step makes the running master repeat
    its key. A household file merged onto a household master is 1:1 or
    m:1 and changes nothing; the person roster then joins 1:m; the job
    roster then joins 1:m on the deeper key the person roster brought
    in. The other way round the plan would meet a master it can no
    longer join cleanly. A lookup, a crosswalk or an aggregate table goes
    last: it joins m:1 on a code the survey files bring in.
    """
    level = str(record.get("grain") or record.get("level") or "")
    rank = (key_columns.LEVELS.index(level) if level in key_columns.LEVELS
            else len(key_columns.LEVELS))
    return rank, len(record.get("key") or []), str(record["dataset"])


def no_key_reason(record: dict | None) -> str:
    """Why a dataset has no key, from what was really measured.

    A dataset whose every column was refused is never reported as a
    dataset whose keys were measured and found wanting: nothing was
    measured.
    """
    if not record:
        return "the key agent did not report on it"
    status = key_agent.key_status(record)
    if status == key_agent.NO_CANDIDATE:
        refused = [str(entry.get("column")) for entry in
                   record.get("refused_before_measurement") or []]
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


def _left_out_entry(record: dict, reason: str, links: list[dict] | None,
                    source_of: dict[str, str]) -> dict:
    """One dataset the plan cannot join, with its status and its reason."""
    name = record["dataset"]
    status = key_agent.key_status(record)
    if status != key_agent.UNIQUE_KEY:
        return {"dataset": name, "status": status, "reason": reason}
    proposed = [link for link in links or []
                if link.get("right_dataset") == name]
    for link in proposed:
        if link.get("status") in key_agent.CONFIRMED_LINKS:
            missing = [c for c in link["left_key"] if c not in source_of]
            return {"dataset": name, "status": "join_columns_not_in_plan",
                    "reason": (f"it joins on {', '.join(missing)} of "
                               f"{link['left_dataset']}, which the plan "
                               "does not hold")}
        if link["status"] == key_agent.NEEDS_EVIDENCE:
            return {"dataset": name, "status": link["status"],
                    "reason": f"{reason}. No join was made: "
                              f"{link['reason']}"}
        return {"dataset": name, "status": link["status"],
                "reason": f"{reason}. The join the code proposed, "
                          f"{link_text(link)}, was not made: "
                          f"{link['reason']}"}
    if "m:m" in reason:
        return {"dataset": name, "status": key_agent.MANY_TO_MANY,
                "reason": reason}
    return {"dataset": name, "status": key_agent.NEEDS_EVIDENCE,
            "reason": reason + ", and no name, label or document connects "
                      "its key to a column the master holds"}


def link_text(link: dict) -> str:
    """A proposed link as one short phrase: ``dist_code = subnatid2``."""
    left = list(link.get("left_key") or [])
    right = list(link.get("right_key") or [])
    if not left:
        return " ".join(right) + " of " + str(link.get("right_dataset"))
    return " ".join(l if l == r else f"{l} = {r}"
                    for l, r in zip(left, right))


def _usable_link(name: str, links: list[dict] | None,
                 source_of: dict[str, str]) -> dict | None:
    """A confirmed link whose master columns the running master holds."""
    for link in links or []:
        if link.get("right_dataset") != name:
            continue
        if link.get("status") not in key_agent.CONFIRMED_LINKS:
            continue
        if all(column in source_of for column in link["left_key"]):
            return link
    return None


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
    except Exception:  # noqa: BLE001 - the run reports a file it cannot read
        names = []
    rename = {r: l for l, r in zip(left, right) if l != r}
    dropped = [c for c in names if c in rename.values() and c not in rename]
    after = [rename.get(c, c) for c in names if c not in dropped]
    details = _fillable_columns(reader, name,
                                [c for c in after if c in source_of
                                 and c not in left], source_of)
    details["fixes"] = _type_fixes(reader, name, left, source_of,
                                   {l: r for l, r in zip(left, right)})
    details["using_columns_dropped"] = dropped
    return details


def _decide_merge(record: dict, running_key: list[str], running_unique: bool,
                  after_a_step: bool) -> tuple[tuple | None, str]:
    """((the merge key, the cardinality), "") or (None, the reason).

    Both answers are decided against the RUNNING master, which is the
    dataset as the earlier steps leave it, and never against the master
    file on disk. The key of the running master grows with every 1:m
    step, so the deepest key both sides carry is the one to join on. A
    step where neither side identifies the shared columns is m:m: it
    pairs every row of one side with every row of the other and invents
    rows that neither file holds.
    """
    using_key = list(record["key"])
    shared = [c for c in running_key if c in using_key]
    if not shared:
        return None, ("its key " + " ".join(using_key) + " shares no column "
                      "with the master's key " + " ".join(running_key))
    # The shared columns are a subset of both keys, so a key is covered
    # whole when the count matches. The count and not the order: the
    # agent may submit hhid pid where the master says pid hhid, and the
    # same two columns identify the same row either way.
    master_unique = len(shared) == len(running_key) and bool(running_unique)
    using_unique = len(shared) == len(using_key) and bool(record.get("unique"))
    if master_unique and using_unique:
        return (shared, ONE_TO_ONE), ""
    if using_unique:
        return (shared, MANY_TO_ONE), ""
    if master_unique:
        return (shared, ONE_TO_MANY), ""
    where = (" the master carries after the earlier steps" if after_a_step
             else " it shares with the master")
    return None, ("the columns" + where + ", " + " ".join(shared)
                  + ", identify neither file, so the join would be m:m and "
                  "would multiply rows")


def _appended_is_unique(master_record: dict, ordered: list[dict],
                        by_key: dict, period_column: str) -> bool:
    """Whether the master still holds one row per key after the appends.

    The appends run before any merge, so this is the first thing the
    running master is. Two month slices hold the same people, and the
    appended master repeats hhid pid unless the period column separates
    them and every slice carries a different period value. When anything
    here cannot be shown, the answer is no: a merge planned m:1 onto a
    master that is in fact unique still runs and still gives the right
    rows, and a merge planned 1:1 onto a master that repeats the key
    stops Stata with an error.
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
    values = [member.get("period_value") for member in ordered]
    if any(value is None for value in values):
        return False
    return len(set(values)) == len(values)


def build_plan(classification: dict, keys: list[dict], records: list[dict],
               reader, vocabulary: dict | None = None,
               links: list[dict] | None = None) -> dict[str, Any]:
    """The ordered steps, in code, from the classification and the keys.

    Returns ``{"master", "master_key", "steps", "left_out", "notes_seed"}``.
    Nothing is read from a model here: the master comes from the
    classification step's own rule and every key comes from a
    measurement.

    Every step is decided against the RUNNING master: the appended,
    merged dataset the earlier steps leave behind, and not the master
    file on disk. The steps run from the coarsest level to the finest,
    each one on the deepest key both sides carry. A dataset whose key
    shares no name with the running master joins on a confirmed LINK
    from ``links`` instead, when the running master holds the link's
    columns: a join key that may repeat on the master's side and may
    carry other names in the using file. A step that is still m:m is not
    planned at all, and the dataset is left out with its reason and its
    status.
    """
    plan: dict[str, Any] = {
        "master": "", "master_key": [], "master_level": "",
        "append_key": [], "steps": [], "left_out": [],
        "period_order_read": True, "shared_period_column": "",
        "reason": "",
    }
    by_key = {record["dataset"]: record for record in keys}
    master = str(classification.get("master") or "")
    if not master:
        plan["reason"] = "the classification named no master"
        return plan
    master_key_record = by_key.get(master)
    if not master_key_record or not master_key_record["key"]:
        if key_agent.key_status(master_key_record) == key_agent.NO_CANDIDATE:
            plan["reason"] = (f"the master {master} has no key: "
                              + no_key_reason(master_key_record)
                              + ", so nothing can be joined onto it")
        else:
            plan["reason"] = (f"no key was found for the master {master}: "
                              + no_key_reason(master_key_record)
                              + ", so nothing can be joined onto it")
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

    append_key = list(plan["master_key"])
    if len(ordered) > 1:
        period_column = _shared_period_column(ordered, reader)
        plan["shared_period_column"] = period_column
        if period_column and period_column not in append_key:
            append_key.append(period_column)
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
    running_unique = _appended_is_unique(master_key_record, ordered, by_key,
                                         plan["shared_period_column"])

    waiting = []
    for record in records:
        name = record["file"]
        if name == master or name in in_group:
            continue
        found = by_key.get(name)
        if found is None or not found["key"]:
            plan["left_out"].append({
                "dataset": name,
                "status": key_agent.key_status(found),
                "reason": no_key_reason(found)
                + ", so there is nothing to join on"})
            continue
        waiting.append(found)

    # One step at a time, because every step changes the master the next
    # step is decided against. The coarsest level goes first, and a
    # dataset that no longer fits waits for the key of the running master
    # to grow.
    while waiting:
        chosen = None
        refused: dict[str, str] = {}
        for found in sorted(waiting, key=_merge_order):
            decided, reason = _decide_merge(found, running_key,
                                            running_unique, bool(plan["steps"]))
            if decided:
                shared, expected = decided
                chosen = (found, shared, shared, expected, None)
                break
            link = _usable_link(found["dataset"], links, source_of)
            if link:
                left = list(link["left_key"])
                expected = (ONE_TO_ONE if sorted(left) == sorted(running_key)
                            and running_unique else MANY_TO_ONE)
                chosen = (found, left, list(link["right_key"]), expected,
                          link)
                break
            refused[found["dataset"]] = reason
        if chosen is None:
            for found in sorted(waiting, key=_merge_order):
                plan["left_out"].append(_left_out_entry(
                    found, refused[found["dataset"]], links, source_of))
            break
        found, left, right, expected, link = chosen
        waiting.remove(found)
        name = found["dataset"]
        number += 1
        grain = str(found.get("grain") or found["level"])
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
            "reason": ("its key is " + " ".join(found["key"])
                       + f", at the {grain} level"),
        }
        if link is not None:
            step["link"] = {k: link[k] for k in (
                "left_dataset", "left_key", "right_dataset", "right_key",
                "expected_cardinality", "evidence", "status", "measured")}
            step["reason"] = (f"it is {key_columns.with_article(grain)} "
                              "table keyed on "
                              + " ".join(right) + ", and it joins "
                              + link_text(link) + " "
                              + ("from the master" if link["left_dataset"]
                                 == master else "from "
                                 + link["left_dataset"]))
        plan["steps"].append(step)
        if expected == ONE_TO_MANY:
            # The running master now holds one row per row of the using
            # file, so its key is the using file's key.
            running_key = list(found["key"])
            running_unique = bool(found.get("unique"))
        for column in using_columns(step, reader):
            source_of.setdefault(column, name)

    _carry_fixes(plan["steps"], reader)
    return plan


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------


def _text_series(series):
    """The column as the text a merge compares. NaN stays NaN."""
    return key_tools._text_form(series)


def _pad(series, width: int):
    """Put the leading zeros back, on a value made only of digits.

    A key that is not a number keeps its own text. Padding "AB12" to five
    characters would invent a value, and the Stata block the do-file
    carries leaves such a value alone as well.
    """
    def one(text):
        if not isinstance(text, str) or not text.isdigit():
            return text
        return text.zfill(width)

    return series.map(one)


def _apply_fixes(left, right, fixes: list[dict]) -> list[str]:
    """Make both sides of a key column comparable. Returns what was fixed.

    A code held as text on one side and as a number on the other matches
    nothing, and the merge reports every row unmatched while the data is
    perfectly fine. Both sides become text, and the leading zeros one
    side carries are put back on the other side.

    The width is measured HERE, on the two frames as they are at the
    moment of the join, and not only in the plan. The plan compares each
    using file against the master FILE. Once an earlier step has padded
    the running master to five digits, the plan's width is stale, and
    padding to it would join "01001" against "1001".
    """
    fixed = []
    for fix in fixes:
        column = fix["column"]
        if column not in left.columns or column not in right.columns:
            continue
        left[column] = _text_series(left[column])
        right[column] = _text_series(right[column])
        width = max(int(fix.get("width") or 0),
                    key_tools._zero_width(left[column]),
                    key_tools._zero_width(right[column]))
        if width:
            left[column] = _pad(left[column], width)
            right[column] = _pad(right[column], width)
        fixed.append(column)
    return fixed


def _late_fixes(left, right, columns: list[str],
                already: list[dict]) -> list[dict]:
    """Key columns that do not line up NOW, which the plan did not predict.

    The plan compares each using file against the master FILE. A fix on
    an earlier step changes the running master, so a later join can meet
    a mismatch that was not there when the plan was built. Measuring the
    running frame here catches it instead of merging text against a
    number and reporting every row unmatched.

    Two mismatches are read, not one. One side text and the other a
    number is the first. Two text sides where only one carries leading
    zeros is the second, and it is what a padded master meets when the
    next file holds the same code as plain text.
    """
    done = {fix["column"] for fix in already}
    late = []
    for column in columns:
        if column in done:
            continue
        if column not in left.columns or column not in right.columns:
            continue
        mixed = (key_tools._is_text(left[column])
                 != key_tools._is_text(right[column]))
        zeros_left = key_tools._zero_width(left[column])
        zeros_right = key_tools._zero_width(right[column])
        zeros = bool(zeros_left) != bool(zeros_right)
        if not (mixed or zeros):
            continue
        late.append({"column": column, "type_mismatch": mixed,
                     "leading_zero_mismatch": zeros,
                     "width": max(zeros_left, zeros_right),
                     "predicted": False})
    return late


def _missing_count(frame, columns: list[str]) -> int:
    present = [c for c in columns if c in frame.columns]
    if not present or not len(frame):
        return 0
    return int(key_tools._missing_mask(frame, present).sum())


def _using_names(number: int, columns: list[str]) -> dict[str, str]:
    """The name the using file's copy of each column takes in one step.

    Both sides of the join hold the column, so one of the two has to be
    renamed before they meet. Stata allows 32 characters in a variable
    name, so the run cuts the name the same way the do-file does, and
    the two rename the same columns to the same names.

    The name carries the step number. A survey column already named this
    way would collide, and both the run and Stata stop with an error
    there rather than write a wrong value.
    """
    names: dict[str, str] = {}
    for column in columns:
        name = f"_u{number}_{column}"[:32]
        while name in names.values():
            name = name[:30] + f"{len(names):02d}"
        names[column] = name
    return names


def run_plan(plan: dict, reader) -> dict[str, Any]:
    """Run every step with pandas and measure what happened.

    Returns ``{"status", "steps", "rows", "columns", "frame"}``. The
    frame is the assembled dataset, held in memory; saving it is the
    caller's decision and needs the typed yes.
    """
    import pandas as pd  # noqa: PLC0415

    result: dict[str, Any] = {"status": "ran", "steps": [], "rows": 0,
                              "columns": 0, "frame": None, "errors": []}
    master = plan.get("master")
    if not master or not plan.get("steps"):
        result["status"] = "nothing_to_run"
        return result
    try:
        frame = reader.frame(master).copy()
    except Exception as exc:  # noqa: BLE001 - one row, never a crash
        result["status"] = "failed"
        result["errors"] = [f"{master}: {type(exc).__name__}: {exc}"]
        return result

    append_key = list(plan.get("append_key") or [])
    for step in plan["steps"]:
        measured: dict[str, Any] = {"n": step["n"],
                                    "operation": step["operation"],
                                    "input": step["input"],
                                    "key": list(step["key"]),
                                    "expected": step["expected"]}
        try:
            other = reader.frame(step["input"]).copy()
        except Exception as exc:  # noqa: BLE001
            measured["error"] = f"{type(exc).__name__}: {exc}"
            result["steps"].append(measured)
            result["errors"].append(f"{step['input']}: {exc}")
            continue
        if step["operation"] == "merge":
            # The using file's key columns take the master's names before
            # anything else, as the do-file renames them in its tempfile.
            # A using column that already holds one of those names goes
            # first, because the master's key column wins.
            left, right = step_keys(step)
            gone = [c for c in right if c not in other.columns]
            if gone or len(left) != len(right):
                measured["error"] = (
                    f"{step['input']} has no column named "
                    + ", ".join(gone) if gone else
                    "the two sides of the key have a different number of "
                    "columns")
                result["steps"].append(measured)
                result["errors"].append(f"{step['input']}: "
                                        f"{measured['error']}")
                continue
            dropped = [c for c in step.get("using_columns_dropped") or []
                       if c in other.columns]
            if dropped:
                other = other.drop(columns=dropped)
            rename = dict(renamed_keys(step))
            if rename:
                other = other.rename(columns=rename)
                measured["right_key"] = list(right)
        planned = list(step.get("fixes") or [])
        here = [c for c in step["key"] if c in frame.columns
                and c in other.columns]
        late = _late_fixes(frame, other, here, planned)
        measured["fixed_columns"] = _apply_fixes(frame, other, planned + late)
        measured["fixes_the_plan_did_not_predict"] = [f["column"]
                                                      for f in late]
        rows_before = int(len(frame))
        if step["operation"] == "append":
            new_columns = [c for c in other.columns if c not in frame.columns]
            absent = [c for c in frame.columns if c not in other.columns]
            frame = pd.concat([frame, other], ignore_index=True, sort=False)
            here = [c for c in append_key if c in frame.columns]
            counts = (key_tools.measure_frame(frame, here) if here
                      else {"duplicates": 0})
            measured.update({
                "rows_before": rows_before,
                "rows_added": int(len(other)),
                "rows_after": int(len(frame)),
                "duplicates_on_the_key": int(counts.get("duplicates", 0)),
                "rows_with_a_missing_key_value": _missing_count(frame, here),
                "columns_only_in_the_appended_file": new_columns,
                "columns_missing_from_the_appended_file": absent,
                "cardinality_held": True,
            })
            result["steps"].append(measured)
            continue

        shared = [c for c in step["key"] if c in frame.columns
                  and c in other.columns]
        if len(shared) != len(step["key"]):
            measured["error"] = ("a key column is missing from one side of "
                                 "the merge")
            result["steps"].append(measured)
            result["errors"].append(f"{step['input']}: {measured['error']}")
            continue
        master_unique = key_tools.measure_frame(frame, shared)["unique"]
        using_unique = key_tools.measure_frame(other, shared)["unique"]
        missing_master = _missing_count(frame, shared)
        missing_using = _missing_count(other, shared)
        if not master_unique and not using_unique:
            # An m:m join pairs every row of one side with every row of
            # the other and invents rows that neither file holds. The
            # plan decides this against the running master and does not
            # plan such a step; the data can still turn out worse than
            # the keys the agent measured, and then the step stops here.
            measured.update({
                "rows_before": rows_before,
                "rows_after": rows_before,
                "master_unique_on_the_key": False,
                "using_unique_on_the_key": False,
                "rows_with_a_missing_key_value_master": missing_master,
                "rows_with_a_missing_key_value_using": missing_using,
                "cardinality_held": False,
                "did_not_run": True,
                "error": ("the master and " + step["input"] + " both repeat "
                          "the key " + " ".join(shared) + ", so the join "
                          "would be m:m and would invent rows"),
            })
            result["steps"].append(measured)
            result["errors"].append(f"{step['input']}: {measured['error']}")
            continue
        # The master's own value wins on a row both files hold, which is
        # what Stata does. A row that only the using file holds has no
        # master value to win, and an empty cell there beside a source
        # that holds a value is wrong data, so the using file fills it.
        # A column the plan left out of the fill is still renamed, so the
        # join does not meet two columns of one name, and then dropped
        # with the other spares. The master keeps its own column whole.
        not_filled = {left["column"]
                      for left in step.get("columns_not_filled") or []}
        both = [c for c in other.columns
                if c in frame.columns and c not in shared]
        spare = _using_names(step["n"], both)
        merged = frame.merge(other.rename(columns=spare), on=shared,
                             how="outer", indicator=True)
        side = merged["_merge"].value_counts()
        matched = int(side.get("both", 0))
        only_master = int(side.get("left_only", 0))
        only_using = int(side.get("right_only", 0))
        from_using = merged["_merge"] == "right_only"
        filled: dict[str, int] = {}
        for column, name in spare.items():
            if column in not_filled:
                continue
            count = int((from_using & merged[name].notna()).sum())
            if count:
                merged[column] = merged[column].where(~from_using,
                                                      merged[name])
                filled[column] = count
        merged = merged.drop(columns=["_merge"] + list(spare.values()))
        rows_after = int(len(merged))
        if step["expected"] == ONE_TO_MANY:
            extra = 0
            held = master_unique
        else:
            extra = max(0, rows_after - (rows_before + only_using))
            held = using_unique and (master_unique
                                     or step["expected"] == MANY_TO_ONE)
        measured.update({
            "rows_before": rows_before,
            "rows_after": rows_after,
            "matched_rows": matched,
            "unmatched_master_rows": only_master,
            "unmatched_using_rows": only_using,
            "duplicates_created": int(extra),
            "rows_with_a_missing_key_value_master": missing_master,
            "rows_with_a_missing_key_value_using": missing_using,
            "master_unique_on_the_key": bool(master_unique),
            "using_unique_on_the_key": bool(using_unique),
            "columns_in_both_files": [c for c in spare
                                      if c not in not_filled],
            "columns_filled_from_the_using_file": filled,
            "columns_not_filled": list(step.get("columns_not_filled") or []),
            "cardinality_held": bool(held),
        })
        frame = merged
        result["steps"].append(measured)

    result["frame"] = frame
    result["rows"] = int(len(frame))
    result["columns"] = int(len(frame.columns))
    if result["errors"]:
        result["status"] = "ran_with_errors"
    return result


def save_assembled(frame, path: Path) -> str:
    """Write the assembled dataset. Returns "" or the reason it failed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import pyreadstat  # noqa: PLC0415

        pyreadstat.write_dta(frame, str(path))
        return ""
    except Exception as exc:  # noqa: BLE001 - reported, never a crash
        try:
            frame.to_stata(str(path), write_index=False)
            return ""
        except Exception as second:  # noqa: BLE001
            return f"{type(exc).__name__}: {exc}; then {type(second).__name__}: {second}"


# ---------------------------------------------------------------------------
# the do-file
# ---------------------------------------------------------------------------


def _quoted(path: Path | str) -> str:
    return Path(path).as_posix()


def do_file_text(plan: dict, stata_dir: Path, out_dir: Path,
                 survey_id: str = "", stamp: str = "") -> str:
    """The Stata do-file that reproduces the plan, step by step.

    One comment per step, saying what it does and why. The keys and the
    order are the plan's, so a person who runs this in Stata gets the
    dataset the Python run measured.
    """
    stamp = stamp or datetime.now().strftime("%Y-%m-%d %H:%M")
    master = plan.get("master") or ""
    lines = [
        "* " + "=" * 68,
        f"* assembly.do - {survey_id or 'this survey'}",
        f"* Written by harmonization-prep on {stamp}.",
        "* It reproduces the assembly plan: the same steps, in the same",
        "* order, with the same keys.",
        "* " + "=" * 68,
        "",
        f'local raw "{_quoted(stata_dir)}"',
        f'local out "{_quoted(out_dir)}"',
        "",
    ]
    if not master:
        lines += ["* There is no plan: " + (plan.get("reason") or "no master"),
                  ""]
        return "\n".join(lines)
    lines += [
        f"* The master is {master}. Its key is "
        + (" ".join(plan.get("master_key") or []) or "(none)") + ".",
        f'use "`raw\'/{master}", clear',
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
        lines += _do_step(step)
    for gone in plan.get("left_out") or []:
        lines.append("* " + left_out_sentence(gone))
    if plan.get("left_out"):
        lines.append("")
    if not steps:
        # Saving the master under another name would look like an
        # assembled dataset that nothing was assembled into.
        lines += ["* The plan holds no step, so there is nothing to assemble "
                  "and nothing to save.", ""]
        return "\n".join(lines)
    lines += [f'save "`out\'/{DATA_NAME}", replace', ""]
    return "\n".join(lines)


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


def shared_column_sentence(step: dict, column: str, rows: int = 0) -> str:
    """What happens to one column both files carry.

    One text, used by the note under the table and by the comment in the
    do-file, so a person reads the same words in both places.
    """
    where = step["input"]
    said = (f"The column {column} is in both files. A row both files hold "
            f"keeps the master's value. A row that only {where} holds takes "
            f"{column} from {where}.")
    if rows:
        said += f" {rows} row(s) took {column} from {where}."
    return said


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
    if link.get("evidence"):
        said += f" The evidence: {link['evidence']}."
    measured = link.get("measured") or {}
    if measured:
        said += (f" Measured before the plan, {measured['distinct_shared']} "
                 f"distinct value(s) are on both sides: "
                 f"{measured['matched_rows_a']} of {measured['rows_a']} "
                 f"row(s) of {where} and {measured['matched_rows_b']} of "
                 f"{measured['rows_b']} row(s) of {step['input']} find a "
                 "partner.")
    names = ", ".join(f"{r} becomes {l}" for r, l in renamed)
    said += (f" The using file's key is renamed before the merge: {names}.")
    return said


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
            "Filling it would turn the whole column into text.")


def _rename_command(renamed: list[tuple[str, str]]) -> str:
    """The Stata rename of the using file's key columns, all at once."""
    if len(renamed) == 1:
        return f"rename {renamed[0][0]} {renamed[0][1]}"
    old = " ".join(r for r, _ in renamed)
    new = " ".join(l for _, l in renamed)
    return f"rename ({old}) ({new})"


def _do_step(step: dict) -> list[str]:
    """One step's comment and its Stata code."""
    left_key, _ = step_keys(step)
    keys = " ".join(left_key)
    lines = [f"* Step {step['n']}. "
             + ("Append" if step["operation"] == "append" else "Merge")
             + f" {step['input']}: {step['reason']}."]
    fixes = step.get("fixes") or []
    both = list(step.get("columns_in_both") or [])
    spare = _using_names(step["n"], both)
    renamed = renamed_keys(step) if step["operation"] == "merge" else []
    dropped = list(step.get("using_columns_dropped") or []) \
        if step["operation"] == "merge" else []
    if renamed:
        lines.append("*   " + link_sentence(step))
    for column in dropped:
        lines.append("*   " + dropped_column_sentence(step, column))
    for fix in fixes:
        lines.append("*   " + fix_sentence(fix))
    for column in both:
        lines.append("*   " + shared_column_sentence(step, column))
    for left in step.get("columns_not_filled") or []:
        lines.append("*   " + unfilled_column_sentence(step, left))
    if fixes or both or renamed or dropped:
        lines.append(f"tempfile using{step['n']}")
        lines.append("preserve")
        lines.append(f'use "`raw\'/{step["input"]}", clear')
        if dropped:
            lines.append("drop " + " ".join(dropped))
        if renamed:
            lines.append(_rename_command(renamed))
        for fix in fixes:
            lines.append(_tostring(fix))
        for column in both:
            lines.append(f"rename {column} {spare[column]}")
        lines.append(f"save \"`using{step['n']}'\"")
        lines.append("restore")
        for fix in fixes:
            lines.append(_tostring(fix))
        source = f"\"`using{step['n']}'\""
    else:
        source = f'"`raw\'/{step["input"]}"'
    if step["operation"] == "append":
        lines.append(f"append using {source}")
    else:
        lines.append(f"merge {step['expected']} {keys} using {source}")
        for column in both:
            # _merge == 2 is a row only the using file holds. Stata keeps
            # the master's value everywhere else, which is what the run
            # does as well.
            lines.append(f"replace {column} = {spare[column]} "
                         "if _merge == 2")
        for column in both:
            lines.append(f"drop {spare[column]}")
        lines.append("tabulate _merge")
        lines.append("drop _merge")
    lines.append("")
    return lines


def _tostring(fix: dict) -> str:
    """The Stata block that makes one key column match the run.

    A number becomes text with its leading zeros. A column that is text
    already is padded to the same width, because the run pads both
    sides. Without the second half, Stata would join "01001" against
    "1001" on a step whose master an earlier step already padded. A
    value that is not a number keeps its own text.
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
# the screen, by exception
# ---------------------------------------------------------------------------

COLUMNS = ["step", "operation", "input", "key", "result", "note"]
JUSTIFY = {"step": "right", "note": "right"}


def _step_result(step: dict, measured: dict | None) -> str:
    if measured is None:
        return "not run"
    if measured.get("did_not_run"):
        return "not run, m:m"
    if measured.get("error"):
        return "FAILED"
    if step["operation"] == "append":
        return (f"{measured['rows_added']} rows added, "
                f"{measured['rows_after']} rows now")
    return (f"{measured['matched_rows']} matched, "
            f"{measured['unmatched_master_rows']} + "
            f"{measured['unmatched_using_rows']} unmatched, "
            f"{measured['rows_after']} rows now")


def _fix_outcome(step: dict, fix: dict, measured: dict | None,
                 ran: bool) -> str:
    """What the fix achieved, taken from the RUN and never from the plan.

    The plan compares two files before anything runs. How many values
    line up in that comparison is not how many rows the join matched, and
    a note that reports the first number as if it were the second tells a
    person the opposite of what happened.
    """
    if ran and step["operation"] == "merge" and "matched_rows" in measured:
        return f"The join then matched {measured['matched_rows']} row(s)."
    if ran:
        return "The append then held both sides as text."
    shared = fix.get("distinct_values_shared_as_text")
    if shared is None:
        return "The plan was not run, so the join is not measured."
    return (f"The plan was not run. Read as text, the two files hold "
            f"{shared} distinct value(s) of {fix['column']} in common.")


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
    return text


def _step_sentences(step: dict, measured: dict | None,
                    key_record: dict | None) -> list[str]:
    """Everything about one step that can change the result. Nothing else.

    A step where the join held, nothing was unmatched, no duplicate was
    created and no type had to be fixed says nothing at all. That is the
    point of a screen by exception: a note on the screen means a person
    has to look.
    """
    said: list[str] = []
    ran = measured is not None and not measured.get("error")
    if step.get("operation") == "merge" and renamed_keys(step):
        said.append(link_sentence(step))
    for column in step.get("using_columns_dropped") or []:
        said.append(dropped_column_sentence(step, column))
    for fix in step.get("fixes") or []:
        said.append(fix_sentence(fix) + " " + _fix_outcome(step, fix, measured,
                                                           ran))
    if key_record and key_record.get("duplicates"):
        said.append(kept_duplicates_sentence(step["input"], key_record))
    if key_record and key_record.get("rows_with_a_missing_key_value"):
        said.append(f"{key_record['rows_with_a_missing_key_value']} row(s) of "
                    f"{step['input']} have a missing value in a key column.")
    if measured is None:
        return said
    if measured.get("error"):
        said.append(("The step did not run: " if measured.get("did_not_run")
                     else "The step failed: ") + measured["error"] + ".")
        return said
    for column in measured.get("fixes_the_plan_did_not_predict") or []:
        said.append(f"The key column {column} did not line up at the moment "
                    "of the join, which the plan did not predict. The run "
                    "made both sides text and put the leading zeros back. "
                    f"{DO_NAME} does not carry this fix, so add it there "
                    "before you run the do-file.")
    if step["operation"] == "append":
        if measured.get("duplicates_on_the_key"):
            said.append(f"{measured['duplicates_on_the_key']} row(s) repeat "
                        "the key " + " ".join(step["key"])
                        + " after this append.")
        if measured.get("columns_only_in_the_appended_file"):
            said.append(str(len(measured["columns_only_in_the_appended_file"]))
                        + " column(s) exist only in the appended file, so "
                        "the master's rows are empty in them.")
        if measured.get("columns_missing_from_the_appended_file"):
            said.append(
                str(len(measured["columns_missing_from_the_appended_file"]))
                + " column(s) of the master are missing from the appended "
                "file, so the appended rows are empty in them.")
        if measured.get("rows_with_a_missing_key_value"):
            said.append(f"{measured['rows_with_a_missing_key_value']} row(s) "
                        "have a missing value in a key column after this "
                        "append.")
        return said
    if measured.get("unmatched_master_rows"):
        said.append(f"{measured['unmatched_master_rows']} row(s) of the "
                    f"master found no match in {step['input']}.")
    if measured.get("unmatched_using_rows"):
        said.append(f"{measured['unmatched_using_rows']} row(s) of "
                    f"{step['input']} matched nothing in the master. They "
                    "are kept, and they are empty in the columns only the "
                    "master holds.")
    for column, rows in (measured.get("columns_filled_from_the_using_file")
                         or {}).items():
        said.append(shared_column_sentence(step, column, rows))
    for left in measured.get("columns_not_filled") or []:
        said.append(unfilled_column_sentence(step, left))
    if measured.get("duplicates_created"):
        said.append(f"The merge created {measured['duplicates_created']} "
                    "row(s) that the plan did not expect.")
    if not measured.get("cardinality_held", True):
        said.append(f"The plan expected {step['expected']} and the data did "
                    "not hold it: the master is "
                    + ("unique" if measured.get("master_unique_on_the_key")
                       else "not unique")
                    + " on the key and the using file is "
                    + ("unique" if measured.get("using_unique_on_the_key")
                       else "not unique") + " on it.")
    for side in ("master", "using"):
        count = measured.get(f"rows_with_a_missing_key_value_{side}", 0)
        if count:
            where = "the master" if side == "master" else step["input"]
            said.append(f"{count} row(s) of {where} have a missing value in a "
                        "key column, so they cannot match.")
    return said


def screen(plan: dict, run_result: dict | None,
           keys: list[dict]) -> tuple[list[dict], list[str]]:
    """(the table rows, the numbered notes). One row per step.

    The note cell holds a number, or nothing at all when the step has
    nothing wrong with it.
    """
    by_key = {record["dataset"]: record for record in keys}
    measured = {step["n"]: step
                for step in ((run_result or {}).get("steps") or [])}
    rows: list[dict] = []
    notes: list[str] = []
    master_said: list[str] = []
    master_record = by_key.get(plan.get("master") or "")
    if master_record:
        if master_record.get("duplicates"):
            master_said.append(kept_duplicates_sentence(
                f"The master {plan['master']}", master_record))
        if master_record.get("rows_with_a_missing_key_value"):
            master_said.append(
                f"{master_record['rows_with_a_missing_key_value']} row(s) of "
                f"the master {plan['master']} have a missing value in a key "
                "column.")
    if not plan.get("period_order_read") and plan.get("steps"):
        master_said.append("The period order could not be read from the "
                           "classification or from a period column, so the "
                           "slices are appended in file name order.")
    if not plan.get("steps"):
        # No step carries a note here, so the uniqueness work has to
        # speak for itself. Angelo asked for the duplicates that remain
        # after the best key, and a run that builds no plan is exactly
        # where a person needs them.
        left_out = {gone["dataset"] for gone in plan.get("left_out") or []}
        for record in keys:
            if record["dataset"] == plan.get("master"):
                continue
            if record.get("duplicates"):
                master_said.append(kept_duplicates_sentence(
                    record["dataset"], record))
            elif (not record.get("key")
                  and record["dataset"] not in left_out):
                master_said.append(f"{record['dataset']} has no key, status "
                                   f"{key_agent.key_status(record)}: "
                                   f"{no_key_reason(record)}.")

    for step in plan.get("steps") or []:
        # What is wrong with the master itself rides on the first step,
        # because the first step is the first thing done to it.
        said = master_said
        master_said = []
        said = said + _step_sentences(step, measured.get(step["n"]),
                                      by_key.get(step["input"]))
        number = 0
        if said:
            notes.append(" ".join(said))
            number = len(notes)
        rows.append({
            "step": step["n"],
            "operation": step["operation"],
            "input": step["input"],
            "key": key_cell(step),
            "result": _step_result(step, measured.get(step["n"])),
            "note": number,
        })
    for gone in plan.get("left_out") or []:
        notes.append(left_out_sentence(gone))
        rows.append({
            "step": "-",
            "operation": "left out",
            "input": gone["dataset"],
            "key": "",
            "result": "not joined",
            "note": len(notes),
        })
    if master_said:
        notes.append(" ".join(master_said))
    return rows, notes


def left_out_sentence(gone: dict) -> str:
    """One dataset the plan leaves out, with its status and its reason.

    One text, for the note under the table and for the do-file.
    """
    status = gone.get("status")
    return (f"{gone['dataset']} is left out of the plan"
            + (f", status {status}" if status else "")
            + f": {gone['reason']}.")


def render(result: dict, ui: Any = None) -> None:
    """The table and the numbered notes, with the existing renderers."""
    if ui is None:
        readiness = str(CODES / "readiness")
        if readiness not in sys.path:
            sys.path.insert(0, readiness)
        import ui as ui_module  # noqa: PLC0415

        ui = ui_module
    master = result.get("master") or ""
    if master:
        ui.styled(f"   master: {master}"
                  + (f", key {' '.join(result.get('append_key') or [])}"
                     if result.get("append_key") else ""), "dim")
    rows = result.get("rows") or []
    notes = result.get("notes") or []
    if rows:
        cells = [[str(row["step"]), row["operation"], (row["input"], "bold"),
                  row["key"], row["result"],
                  f"[{row['note']}]" if row["note"] else ""] for row in rows]
        ui.flat_table(COLUMNS, cells, justify=JUSTIFY)
    elif result.get("reason"):
        # No step, so no table. The uniqueness work still has to reach
        # the screen: the duplicates a key could not remove are exactly
        # what a person has to look at when no plan was built.
        ui.styled(f"   no plan: {result['reason']}", "dim")
    if notes:
        ui.footnotes(f"Notes ({len(notes)})", notes)


def _markdown(result: dict) -> str:
    def cell(text: Any) -> str:
        return " ".join(str(text).split()).replace("|", "\\|")

    lines = [
        "# Assembly plan",
        "",
        "One row per step. The plan opens the master, appends the period "
        "slices of its own module in period order, and then merges every "
        "other dataset onto it. A step with nothing wrong carries no note.",
        "",
        f"- Survey: `{result.get('survey')}`",
        f"- Status: `{result.get('status')}`",
        f"- Master: `{result.get('master') or ''}`",
        f"- Key after the appends: "
        f"`{' '.join(result.get('append_key') or []) or '(none)'}`",
        f"- Assembled dataset: `{result.get('saved') or 'not saved'}`",
        "",
    ]
    rows = result.get("rows") or []
    notes = result.get("notes") or []
    if not rows:
        lines += [f"No plan was built: {cell(result.get('reason') or '')}", ""]
        if notes:
            lines += [f"## Notes ({len(notes)})", ""]
            for number, note in enumerate(notes, 1):
                lines.append(f"{number}. {cell(note)}")
            lines.append("")
        return "\n".join(lines)
    lines += ["| " + " | ".join(COLUMNS) + " |",
              "|" + "|".join(["---"] * len(COLUMNS)) + "|"]
    for row in rows:
        note = f"[{row['note']}]" if row["note"] else ""
        lines.append(f"| {cell(row['step'])} | {cell(row['operation'])} "
                     f"| `{cell(row['input'])}` | {cell(row['key'])} "
                     f"| {cell(row['result'])} | {note} |")
    lines.append("")
    notes = result.get("notes") or []
    if notes:
        lines += [f"## Notes ({len(notes)})", ""]
        for number, note in enumerate(notes, 1):
            lines.append(f"{number}. {cell(note)}")
        lines.append("")
    return "\n".join(lines)


def write_reports(result: dict, out_dir: Path) -> dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, Path] = {}
    json_path = out_dir / JSON_NAME
    json_path.write_text(json.dumps(result, indent=2, default=str),
                         encoding="utf-8")
    written["json"] = json_path
    md_path = out_dir / MD_NAME
    md_path.write_text(_markdown(result), encoding="utf-8")
    written["md"] = md_path
    return written


def remove_stale_outputs(out_dir: Path) -> list[str]:
    """Remove this step's files from an earlier run. Returns what went.

    The assembled dataset goes too. A dataset left by an earlier run
    reads as today's, and it can hold datasets the survey no longer has.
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
# the step
# ---------------------------------------------------------------------------


def confirm_lines(plan: dict, out_dir: Path,
                  writes_do_file: bool = True) -> list[str]:
    """What the person is asked before the plan is run and saved.

    The step writes the do-file with the plan whatever the answer is, so
    its own panel says so. The prep chat runs the plan alone, and there
    ``writes_do_file`` is False: the panel must not promise a file the
    call does not write.
    """
    lines = [f"RUN the assembly plan on the master {plan.get('master')} and "
             "SAVE the assembled dataset.", ""]
    for step in plan.get("steps") or []:
        keys = key_cell(step)
        lines.append(f"  {step['n']}. {step['operation']} {step['input']} "
                     f"on {keys} ({step['expected']})")
    for gone in plan.get("left_out") or []:
        lines.append(f"  -  {gone['dataset']} is left out: {gone['reason']}")
    lines += [
        "",
        f"The assembled dataset is written to {Path(out_dir) / DATA_NAME}.",
        "The raw datasets are not touched, and no model call is made by "
        "this question."]
    if writes_do_file:
        lines.append(f"{DO_NAME} is written either way, so you can run the "
                     "same steps in Stata yourself.")
    else:
        lines.append(f"{DO_NAME} is not rewritten by this question. "
                     "write_assembly_do refreshes it from the plan, behind "
                     "its own typed yes.")
    return lines


def run(survey_id: str, stata_dir: Path, out_dir: Path, classification: dict,
        runner, *, records: list[dict] | None = None, confirm=None,
        caps: dict | None = None, vocabulary: dict | None = None,
        reader=None, session=None,
        survey_root: Path | None = None) -> dict[str, Any]:
    """The whole step for one survey: the keys, the plan, the run, the files.

    ``runner`` is any object with ``run_turn(text)``; the pipeline passes
    a chat runner and the tests pass a scripted fake. ``confirm(lines)``
    returns whether the plan may run and the assembled dataset may be
    saved; without it nothing runs and nothing is saved, and the plan and
    the do-file are still written.

    ``session`` is the key session the runner was built around. The
    runner needs the session's tools before the first request, so a
    caller that builds a live runner has to build the session first and
    hand both of them over.

    ``survey_root`` is the survey folder whose Programs folders hold the
    harmonization do-files. They are read, never written, for the lines
    that map a local code to a GLD identifier. Without it, the folder is
    found from ``stata_dir``.
    """
    caps = dict(caps or {})
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {
        "survey": survey_id,
        "assembled_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "no_datasets",
        "master": "", "master_key": [], "append_key": [],
        "steps": [], "left_out": [], "keys": [], "rows": [], "notes": [],
        "links": [], "mapping_evidence": [], "dataset_roles": {},
        "run": {}, "agent": {}, "saved": "", "do_file": "",
        "reason": "", "errors": [],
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
            reader, datasets,
            max_measurements=caps.get("max_measurements",
                                      key_agent.MAX_MEASUREMENTS),
            deadline_seconds=caps.get("deadline_seconds",
                                      key_agent.DEADLINE_SECONDS))
    session.set_context(roles, documented)
    agent = key_agent.run_key_agent(
        session, runner, survey_id,
        max_requests=caps.get("max_requests", key_agent.MAX_REQUESTS),
        max_turns=caps.get("max_turns", key_agent.MAX_TURNS))
    result["agent"] = {k: v for k, v in agent.items() if k != "datasets"}
    result["keys"] = agent["datasets"]
    result["errors"] = list(agent.get("errors") or [])

    order = [record["dataset"] for record
             in sorted(agent["datasets"], key=_merge_order)]
    links = key_agent.find_links(reader, agent["datasets"], roles,
                                 documented,
                                 str(classification.get("master") or ""),
                                 order)
    result["links"] = links
    plan = build_plan(classification, agent["datasets"], records, reader,
                      vocabulary, links=links)
    result["master"] = plan["master"]
    result["master_key"] = plan["master_key"]
    result["append_key"] = plan["append_key"]
    result["steps"] = plan["steps"]
    result["left_out"] = plan["left_out"]
    result["reason"] = plan["reason"]
    result["shared_period_column"] = plan["shared_period_column"]
    result["period_order_read"] = plan["period_order_read"]

    do_text = do_file_text(plan, Path(stata_dir), out_dir, survey_id)
    do_path = out_dir / DO_NAME
    do_path.write_text(do_text, encoding="utf-8")
    result["do_file"] = str(do_path)

    run_result = None
    if not plan["steps"]:
        result["status"] = "no_plan"
        if not result["reason"]:
            result["reason"] = ("no dataset could be joined onto the master"
                                if plan["left_out"] else
                                "the survey holds one dataset, so there is "
                                "nothing to assemble")
    else:
        approved = bool(confirm(confirm_lines(plan, out_dir))) if confirm \
            else False
        if not approved:
            result["status"] = "planned"
            result["run"] = {"status": "declined"}
        else:
            run_result = run_plan(plan, reader)
            frame = run_result.pop("frame", None)
            result["run"] = run_result
            result["errors"] += list(run_result.get("errors") or [])
            if frame is not None:
                problem = save_assembled(frame, out_dir / DATA_NAME)
                if problem:
                    result["errors"].append(f"the assembled dataset could "
                                            f"not be written: {problem}")
                    result["status"] = "save_failed"
                else:
                    result["saved"] = str(out_dir / DATA_NAME)
                    result["status"] = ("assembled"
                                        if run_result["status"] == "ran"
                                        else "assembled_with_errors")
            else:
                result["status"] = "run_failed"

    rows, notes = screen(plan, run_result, agent["datasets"])
    result["rows"] = rows
    result["notes"] = notes
    result["review_reason"] = needs_review(result)
    write_reports(result, out_dir)
    return result


def needs_review(result: dict) -> str:
    """Why a person should look at the table, or "" when nothing asks."""
    problems = []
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
    duplicated = [k for k in result.get("keys") or [] if k.get("duplicates")]
    if duplicated:
        problems.append(f"{len(duplicated)} dataset(s) still duplicated "
                        "after the best key")
    steps = (result.get("run") or {}).get("steps") or []
    unmatched = sum(1 for step in steps
                    if step.get("unmatched_master_rows")
                    or step.get("unmatched_using_rows"))
    if unmatched:
        problems.append(f"{unmatched} step(s) with unmatched rows")
    stopped = sum(1 for step in steps if step.get("did_not_run"))
    if stopped:
        problems.append(f"{stopped} step(s) the run stopped because the join "
                        "would be m:m")
    broken = sum(1 for step in steps
                 if not step.get("cardinality_held", True)
                 and not step.get("did_not_run"))
    if broken:
        problems.append(f"{broken} step(s) where the cardinality did not hold")
    return "; ".join(problems)
