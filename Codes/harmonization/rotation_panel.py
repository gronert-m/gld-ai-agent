"""The rotation panel assessment of the confirmed key of prep.

Added (2026-11-04, rotation panel). Owner, 2026-11-03: "if the unique key
includes month or wave or some time component in its concatenation process,
then its a rotation panel ... or maybe its the case where there is only one
pid but it is varying across time ... if rotation panel, we need to code
hhid and pid without the time component." He then ruled out a test of the
traits of the people: "lets not complicate this ... they assign the household
key to the housing and the person who moved out and moved in would be
assigend the same ID".

Code decides with one rule, and it makes no model call. The rule reads the
confirmed key of the master record of unique-id-findings.json, the prep role
of each key part, the columns that prep listed outside the key with a time
role, and counts of the assembled data. It compares no trait across periods.

The verdicts:

- rotation_panel: a pid (the key without its time parts) occurs in two or
  more periods of the time columns, in the key or listed; or the key holds a
  time part, and a household occurs in two or more of its values. One
  repeat is enough.
- time_part_not_needed: the time columns have two or more values, and
  nothing repeats as above.
- single_period: the time part has one value.
- no_time_part: prep gave no key column the role period or visit, and
  listed no column with these roles.

hhid and pid leave out the time parts for every verdict (owner, 2026-11-03,
and the lead's decision 1 for a file that is not a panel). For a rotation
panel, pid and the time parts identify one row, and hsize and the head rule
count each household in each period (household_period). The person can keep
the time part in hhid and pid with the key [t] of the keys card. His choice
is the final word.

The record of the assessment (RECORD_FILE in Work/harmonization) follows the
schema schemas/rotation-panel-assessment.schema.json. It holds column names,
roles, counts, widths and shares only. It holds no data value.

The module reads plain columns (a mapping of a name to a sequence of
values), as the executor and code_built.key_plan read them.
"""
from __future__ import annotations

from collections import OrderedDict
from datetime import datetime, timezone
import itertools
import json
import math
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import checker_layer  # noqa: E402
import constructions  # noqa: E402

SCHEMA_VERSION = "1.0"
RECORD_NAME = "rotation-panel-assessment"
RECORD_FILE = "rotation-panel.json"
FINDINGS_PATH = "Work/harmonization-prep/unique-id-findings.json"
DATA_PATH = "Work/harmonization-prep/assembly/assembled.dta"
SCHEMA_PATH = HERE / "schemas" / "rotation-panel-assessment.schema.json"
UNIQUE_KEY = "unique_primary_key_found"

# The prep roles, as Codes/assembly/key_columns.py names them. The household
# roles are code_built.HOUSEHOLD_ROLES.
HOUSEHOLD_ROLES = ("household", "sampling unit", "stratum", "area type",
                   "geography", "interview")
TIME_ROLES = ("period", "visit")
PERIOD_ROLE = "period"
VISIT_ROLE = "visit"
PERSON_ROLE = "person line"

ROTATION_PANEL = "rotation_panel"
TIME_PART_NOT_NEEDED = "time_part_not_needed"
SINGLE_PERIOD = "single_period"
NO_TIME_PART = "no_time_part"
VERDICTS = (ROTATION_PANEL, TIME_PART_NOT_NEEDED, SINGLE_PERIOD, NO_TIME_PART)

LEAVE_OUT = "leave_out"
KEEP = "keep"

# The most sets of listed time columns that the search tries one by one.
# Above it, the search adds one column at a time (fewest_listed_columns).
MOST_SETS_TO_TRY = 1000


class RotationPanelError(ValueError):
    """The record cannot be made or written. The message holds names and
    fixed text only."""


class KeyNotClear(RotationPanelError):
    """The confirmed key is not clear. The message holds names and roles
    only. It is the reason text of code_built.key_plan."""


# ---------------------------------------------------------------------------
# the text form of concatenate_padded
# ---------------------------------------------------------------------------

def value_width(column: str, values: Sequence[Any], kind: str | None, *,
                allow_empty: bool = False) -> int | str:
    """The width of the widest text of one key column, or the reason that
    makes the key unclear. A number must be whole, from 0 to 2**53 - 1.

    This is the rule of code_built._part_width (moved here 2026-11-04, so a
    time column that prep listed outside the key gets the same check as a
    key part). With ``allow_empty`` a column with no value gives 0: a time
    part may be blank on every row, and prep counts a blank as one value."""
    widest = 0
    bad = (f"the key part {column} holds a number that is not a whole number "
           "from 0 to 2^53 - 1")
    for value in values:
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if kind == "numeric" and isinstance(value, str) and value != "":
            return bad
        try:
            text = constructions.key_part_text(value, column)
        except constructions.OperationError:
            return bad
        if text is None:
            continue
        if number and text.startswith("-"):
            return bad
        widest = max(widest, len(text))
    if not widest:
        return 0 if allow_empty else f"the key part {column} holds no value"
    if widest > constructions.MAX_KEY_WIDTH:
        return (f"the key part {column} is wider than "
                f"{constructions.MAX_KEY_WIDTH} characters")
    return widest


def padded_texts(column: str, values: Sequence[Any], width: int) -> list[str | None]:
    """Each value padded on the left with 0 to ``width``, as
    concatenate_padded pads one part. A blank gives None. So "1" and "01"
    are one value, as in hhid."""
    out: list[str | None] = []
    for value in values:
        text = constructions.key_part_text(value, column)
        out.append(None if text is None else "0" * (width - len(text)) + text)
    return out


def _join(pieces: Sequence[Sequence[str | None]], rows: int) -> list[str | None]:
    """The pieces joined with "-". A row with a blank piece gets None."""
    if not pieces:
        return [None] * rows
    out: list[str | None] = []
    for parts in zip(*pieces):
        out.append(None if any(part is None for part in parts) else "-".join(parts))
    return out


def household_period_key(hhid: Sequence[Any], before: Mapping[str, Sequence[Any]],
                         parts: Sequence[tuple[str, int]]) -> list[str | None]:
    """The household of one period: the approved hhid as it is, then each
    time part padded to its width, joined with "-". A row with a blank hhid
    or a blank time part gets None.

    The function never pads hhid again, so it never merges two values of
    hhid. hsize, the head rule of relationharm and the household checks
    group by this key in a rotation panel. Its Stata form is
    constructions.period_key_lines."""
    rows = len(hhid)
    pieces: list[list[str | None]] = []
    hhid_text: list[str | None] = []
    for value in hhid:
        if checker_layer.stata_missing(value):
            hhid_text.append(None)
        elif isinstance(value, str):
            hhid_text.append(value)
        else:
            try:
                hhid_text.append(constructions.key_part_text(value, "hhid"))
            except constructions.OperationError:
                hhid_text.append(str(value))
    pieces.append(hhid_text)
    for column, width in parts:
        if column not in before:
            raise RotationPanelError(f"The time part {column} is not an assembled column.")
        values = before[column]
        if len(values) != rows:
            raise RotationPanelError(f"The time part {column} has another row count.")
        pieces.append(padded_texts(column, values, max(int(width), 1)))
    return _join(pieces, rows)


# ---------------------------------------------------------------------------
# step 1: read the key and the roles
# ---------------------------------------------------------------------------

def _roles(master: Mapping[str, Any]) -> dict[str, str]:
    roles: dict[str, str] = {}
    for item in master.get("variables") or []:
        if isinstance(item, Mapping) and isinstance(item.get("variable"), str):
            roles.setdefault(item["variable"], str(item.get("role") or "").strip())
    return roles


def read_key(master: Mapping[str, Any], columns: Sequence[str] | set[str]) -> dict[str, Any]:
    """The confirmed key, sorted by role: the household parts, the time
    parts in the key (prep role period or visit), every person-line part,
    and the time columns that prep listed outside the key with one of these
    roles. A key with more than one person-line part is read in full."""
    if master.get("status") != UNIQUE_KEY:
        raise KeyNotClear("prep found no confirmed unique key for the master dataset")
    key = master.get("candidate_key")
    if not isinstance(key, list) or not key or len(set(key)) != len(key) \
            or not all(isinstance(name, str) and name for name in key):
        raise KeyNotClear("prep found no confirmed unique key for the master dataset")
    roles = _roles(master)
    columns = set(columns)
    for column in key:
        role = roles.get(column, "")
        if role not in (*HOUSEHOLD_ROLES, *TIME_ROLES, PERSON_ROLE):
            raise KeyNotClear(f"prep gave the key part {column} the role {role}"
                              if role else f"prep gave the key part {column} no role")
    for column in key:
        if column not in columns:
            raise KeyNotClear(f"the key part {column} is not an assembled column")
    person = [column for column in key if roles[column] == PERSON_ROLE]
    household = [column for column in key if roles[column] in HOUSEHOLD_ROLES]
    if not household and not person:
        raise KeyNotClear("prep found no household part and no person line in the key")
    in_key = [column for column in key if roles[column] in TIME_ROLES]
    listed = [name for name, role in roles.items()
              if role in TIME_ROLES and name not in key and name in columns]
    return {"key": list(key), "roles": roles, "household": household,
            "in_key_time": in_key, "listed_time": listed, "person_lines": person,
            "person": person[0] if len(person) == 1 else None}


# ---------------------------------------------------------------------------
# counts
# ---------------------------------------------------------------------------

def _duplicates(rows: Sequence[tuple]) -> int:
    """The rows minus the distinct values. A blank is one value, as in
    prep's key measure and in Stata's isid with missok."""
    return len(rows) - len(set(rows))


def _repeats(ids: Sequence[Any], periods: Sequence[tuple]) -> dict[str, Any]:
    """How many ids appear in more than one period, the share, and the most
    periods of one id."""
    seen: dict[Any, set] = {}
    for one, period in zip(ids, periods):
        seen.setdefault(one, set()).add(period)
    total = len(seen)
    if not total:
        return dict(NO_REPEATS)
    more = sum(len(found) > 1 for found in seen.values())
    return {"ids": total, "in_more_than_one_period": more,
            "share": round(more / total, 4),
            "most_periods": max(len(found) for found in seen.values())}


NO_REPEATS = {"ids": None, "in_more_than_one_period": None, "share": None,
              "most_periods": None}


def fewest_listed_columns(units: Sequence[str], households: Sequence[str | None],
                          times: Mapping[str, Sequence[str | None]],
                          base: Sequence[str], listed: Sequence[str],
                          roles: Mapping[str, str], *, at_least_one: bool,
                          budget: int = MOST_SETS_TO_TRY) -> list[str]:
    """The listed time columns that join the time parts of a rotation panel.

    The target is the repeats of the record key with every listed column
    (the unit, the time parts of the key ``base``, and the listed columns).
    Code takes the fewest listed columns that reach it. It tries the sets of
    one column, then of two, and so on, and stops at the first size that
    reaches the target. The size 0 counts only when ``at_least_one`` is
    False. Between sets of one size, code takes:

    1. the set that keeps each household visit whole: the fewest groups of
       (household, set). A column that varies inside one visit of a
       household splits it, so it makes more groups (CHANGED 2026-11-04:
       the lead's decision after check round 3);
    2. then the role period before the role visit, because a period feeds
       wave and the weight rule;
    3. then the set with fewer distinct values;
    4. then the order of the listing.

    When the next size would bring the sets tried above ``budget``, code
    adds one column at a time (the column that leaves the fewest repeats)
    and then drops each column that the target does not need.

    ``units`` and ``households`` hold the unit id and the household id of
    each row that has a unit id; ``times`` holds the padded time texts of
    the same rows."""
    if not listed:
        return []

    def dups(names: Sequence[str]) -> int:
        columns = [times[name] for name in [*base, *names]]
        return _duplicates(list(zip(units, *columns)))

    def order(names: Sequence[str]) -> tuple:
        columns = [times[name] for name in names]
        groups = len(set(zip(households, *columns))) if names else 0
        distinct = len(set(zip(*columns))) if names else 0
        return (groups, sum(roles.get(name) == VISIT_ROLE for name in names),
                distinct, [listed.index(name) for name in names])

    target = dups(listed)
    tried = 0
    for size in range(1 if at_least_one else 0, len(listed) + 1):
        if tried + math.comb(len(listed), size) > budget:
            break
        sets = [list(combo) for combo in itertools.combinations(listed, size)]
        tried += len(sets)
        reached = [names for names in sets if dups(names) == target]
        if reached:
            return min(reached, key=order)
    chosen: list[str] = []
    while dups(chosen) > target or (at_least_one and not chosen):
        left = [name for name in listed if name not in chosen]
        chosen.append(min(left, key=lambda name: (dups([*chosen, name]), order([name]))))
    for name in list(reversed(chosen)):
        rest = [other for other in chosen if other != name]
        if (rest or not at_least_one) and dups(rest) == target:
            chosen = rest
    return [name for name in listed if name in chosen]


def _rows_text(count: int) -> str:
    """"1 row" or "2,345 rows"."""
    return f"{count:,} row" if count == 1 else f"{count:,} rows"


def names_text(columns: Sequence[str]) -> str:
    """"A", "A and B" or "A, B and C"."""
    columns = list(columns)
    if len(columns) < 3:
        return " and ".join(columns)
    return ", ".join(columns[:-1]) + " and " + columns[-1]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# steps 2 to 6: the verdict, the parts, the record key, the flags
# ---------------------------------------------------------------------------

def assess(master: Mapping[str, Any], before: Mapping[str, Sequence[Any]], *,
           survey: str = "survey",
           column_types: Mapping[str, str] | None = None,
           override: Mapping[str, Any] | None = None,
           inputs: Mapping[str, Any] | None = None,
           made_on: str | None = None,
           budget: int = MOST_SETS_TO_TRY) -> dict[str, Any]:
    """The rotation panel assessment of one survey, as a record of the
    schema. It raises KeyNotClear when the key is not clear.

    ``override`` is the person's choice: "time_part_in_ids" ("keep" or
    "leave_out"), "made_on", and optionally "verdict" (one of VERDICTS) and
    "note". The record names the person as the decider."""
    columns = list(before)
    found = read_key(master, columns)
    types = dict(column_types or {})
    household, person = found["household"], found["person"]
    person_lines = found["person_lines"]
    roles = found["roles"]
    key = found["key"]
    in_key = list(found["in_key_time"])
    # CHANGED (2026-11-14): the keys card shows each flag text, so the record
    # keeps it whole. Before, a flag text stopped at 240 characters. Owner,
    # 2026-11-14: "No text cut please".
    flags: list[dict[str, Any]] = []

    # The widths, with the value check of a key part (code_built._part_width).
    widths: dict[str, int] = {}
    for column in key:
        width = value_width(column, before[column], types.get(column),
                            allow_empty=roles[column] in TIME_ROLES)
        if isinstance(width, str):
            raise KeyNotClear(width)
        widths[column] = width
    listed: list[str] = []
    unusable: list[str] = []
    for column in found["listed_time"]:
        width = value_width(column, before[column], types.get(column), allow_empty=True)
        if isinstance(width, str):
            # CHANGED (2026-11-04, check round 3): a listed time column gets
            # the value check of a key part. A column that fails it cannot
            # be a time part, and a flag says so. CHANGED (2026-11-04, check
            # round 1 of the build): the sentence names the column after
            # "but", so it has a subject.
            flags.append({"code": "time_column_not_usable", "columns": [column],
                          "text": (f"Prep listed {column} with a time role, but "
                                   f"{width.removeprefix('the key part ')}. "
                                   "Code does not read it as a time part.")})
            unusable.append(column)
            continue
        widths[column] = width
        listed.append(column)
    all_time = list(dict.fromkeys(in_key + listed))
    rows = len(before[key[0]]) if key else 0
    unit = "pid" if person_lines else "hhid"

    def texts(column: str) -> list[str | None]:
        return padded_texts(column, before[column], max(widths[column], 1))

    hh_text = _join([texts(column) for column in household], rows)
    unit_text = (_join([texts(column) for column in household + person_lines], rows)
                 if person_lines else hh_text)
    time_text = {column: texts(column) for column in all_time}
    unit_rows = [row for row in range(rows) if unit_text[row] is not None]
    hh_rows = [row for row in range(rows) if hh_text[row] is not None]
    # CHANGED (2026-11-04, check round 2 of the build): the periods and the
    # counts of the time columns read every row that has the household
    # parts, or the person key when the key has no household part. A
    # household can come back in a period on rows with a blank person line
    # only. Before, the record then counted one period, failed its schema
    # rule, and code built neither hhid nor pid.
    count_rows = sorted(set(unit_rows) | set(hh_rows))
    units = [unit_text[row] for row in unit_rows]
    unit_households = [hh_text[row] for row in unit_rows]
    unit_times = {column: [values[row] for row in unit_rows]
                  for column, values in time_text.items()}

    def periods_of(selected: Sequence[int], parts: Sequence[str]) -> list[tuple]:
        return [tuple(time_text[column][row] for column in parts) for row in selected]

    def unit_repeat(parts: Sequence[str]) -> dict[str, Any]:
        if not unit_rows or not parts:
            return dict(NO_REPEATS)
        return _repeats(units, periods_of(unit_rows, parts))

    def household_repeat(parts: Sequence[str]) -> dict[str, Any]:
        # CHANGED (2026-11-04, check round 3): a household return counts on
        # every row that has the household parts, also when its person line
        # is blank. A blank person line hid the return before.
        if not household or not hh_rows or not parts:
            return dict(NO_REPEATS)
        return _repeats([hh_text[row] for row in hh_rows], periods_of(hh_rows, parts))

    def period_count(parts: Sequence[str]) -> int:
        if not count_rows or not parts:
            return 0
        return len(set(periods_of(count_rows, parts)))

    def more(numbers: Mapping[str, Any]) -> int:
        return int(numbers["in_more_than_one_period"] or 0)

    # Step 3: the verdict of code.
    if not all_time:
        code_verdict = NO_TIME_PART
    elif more(unit_repeat(all_time)) or (in_key and more(household_repeat(in_key))):
        code_verdict = ROTATION_PANEL
    else:
        code_verdict = SINGLE_PERIOD if period_count(in_key or listed) <= 1 \
            else TIME_PART_NOT_NEEDED

    # The person's choice. A choice of a rotation panel on a file with no
    # time column cannot apply: code keeps its verdict, and a flag says so.
    override = dict(override) if override else None
    asked = (override or {}).get("verdict")
    verdict = asked if asked in VERDICTS else code_verdict
    if verdict == ROTATION_PANEL and not all_time:
        verdict = code_verdict
        # CHANGED (2026-11-04, check round 2 of the build): the text names
        # no internal verdict.
        flags.append({"code": "override_not_used",
                      "text": ("You chose a rotation panel, but the key has no time part, "
                               "and prep listed no time column. So code keeps its own "
                               "verdict, and hhid and pid are as before.")})
    decider = "person" if override else "code"

    # Step 4: the time parts. A rotation panel takes the time parts of the
    # key and the fewest listed columns that keep the record key as unique
    # as all of them; the added columns come first, because prep confirmed
    # the key on one slice and the listed column names the slice. Every
    # other verdict takes the time parts of the key only.
    def panel_parts() -> list[str]:
        added = fewest_listed_columns(units, unit_households, unit_times, in_key,
                                      listed, roles, at_least_one=not in_key,
                                      budget=budget)
        return added + in_key

    code_parts = panel_parts() if code_verdict == ROTATION_PANEL else list(in_key)
    if verdict == code_verdict:
        time_parts = list(code_parts)
    else:
        time_parts = panel_parts() if verdict == ROTATION_PANEL else list(in_key)
    added = [column for column in time_parts if column not in in_key]
    unchosen = [column for column in listed if column not in time_parts]
    keep = (override or {}).get("time_part_in_ids") == KEEP and bool(time_parts)
    panel = verdict == ROTATION_PANEL and not keep

    # The counts that the rule of code used.
    counted_parts = code_parts if code_verdict == ROTATION_PANEL else (in_key or listed)
    if all_time:
        periods = period_count(counted_parts)
        unit_numbers = unit_repeat(counted_parts)
        household_numbers = household_repeat(counted_parts)
        if code_verdict != ROTATION_PANEL and not in_key and person_lines:
            # With no time part in the key, the rule used the pid repeat
            # only. A household that spans two values of a listed column is
            # not a panel.
            household_numbers = dict(NO_REPEATS)
    else:
        periods, unit_numbers, household_numbers = 0, dict(NO_REPEATS), dict(NO_REPEATS)
    person_numbers = unit_numbers if person_lines else dict(NO_REPEATS)

    # Step 5: the parts of hhid and pid, the record key, the household grain.
    hhid_parts = (household + (time_parts if keep else [])) if household else []
    if person:
        pid_parts = (hhid_parts if household else (time_parts if keep else [])) + [person]
    else:
        pid_parts = []
    record_key = [unit] + (list(time_parts) if panel else [])
    # CHANGED (2026-11-04, check round 1 of the build): a rotation panel
    # whose key has no household part (the lead's decision 10) groups by
    # hhid and the time parts too. hhid then comes from its own card and
    # leaves out the time part, so hhid alone merges the periods. When that
    # hhid holds the time part, the time part changes no group.
    # CHANGED (2026-11-04, check round 2 of the build): this holds after [t]
    # keep too. [t] cannot put the time part in a hhid of its own card, so
    # hsize and the head rule still count each household in each period.
    household_grain = grain_of(verdict, keep, household, time_parts, hhid_parts)

    # The record key on every row that has its unit id.
    id_parts = pid_parts if person else \
        (hhid_parts + person_lines if person_lines else hhid_parts)
    built = _join([texts(column) for column in id_parts], rows) if id_parts else [None] * rows
    built_rows = [row for row in range(rows) if built[row] is not None]
    record_rows = [(built[row], *(time_text[column][row] for column in record_key[1:]))
                   for row in built_rows]
    record_dups = _duplicates(record_rows)
    key_dups = _duplicates([(unit_text[row], *(time_text[c][row] for c in in_key))
                            for row in unit_rows])
    without_time_dups = _duplicates([(value,) for value in units]) if time_parts else None
    blank_key_rows = rows - len(unit_rows)
    blank_time_rows = sum(any(time_text[column][row] is None for column in time_parts)
                          for row in unit_rows) if time_parts else 0
    blank_time_columns = [column for column in time_parts
                          if any(time_text[column][row] is None for row in unit_rows)]

    time_columns = []
    for column in all_time:
        # CHANGED (2026-11-04, check round 2 of the build): distinct and
        # blank_rows read the rows of the period count (count_rows). The
        # repeats of the person key read the rows with a person key.
        values = [time_text[column][row] for row in count_rows]
        time_columns.append({
            "column": column, "prep_role": roles[column],
            "in_confirmed_key": column in key,
            "time_part": column in time_parts,
            "distinct": len({value for value in values if value is not None}),
            "blank_rows": sum(value is None for value in values),
            "key_duplicate_rows_with_it": _duplicates(
                list(zip(units, (time_text[column][row] for row in unit_rows))))})

    # Step 6: the flags. A flag never blocks.
    period_text = names_text(time_parts)
    if verdict == ROTATION_PANEL and added:
        one = len(added) == 1
        if in_key:
            text = (f"The record key {', '.join([unit, *in_key])} repeats across "
                    f"{names_text(added)}. Prep listed {'it' if one else 'them'} with a "
                    f"time role outside the key, so code adds {'it' if one else 'them'} "
                    "to the time parts.")
        else:
            text = (f"{names_text(added)} {'is' if one else 'are'} not in the confirmed "
                    f"key, but {unit} repeats across {'it' if one else 'them'}. Prep "
                    f"listed {'it' if one else 'them'} with a time role, so code reads "
                    f"{'it as the time part' if one else 'them as the time parts'}.")
        if unchosen:
            text += (f" {names_text(unchosen)} "
                     f"{'adds' if len(unchosen) == 1 else 'add'} nothing to the record "
                     f"key, so code leaves {'it' if len(unchosen) == 1 else 'them'} out.")
        flags.append({"code": "time_part_outside_key", "columns": list(added),
                      "text": text})
    # CHANGED (2026-11-04, check round 1 of the build): the flag shows only
    # when the record key holds the time parts. After [t] keep, the record
    # key is pid alone.
    if len(time_parts) > 1 and panel:
        flags.append({"code": "two_time_parts", "columns": list(time_parts),
                      "text": (f"The record key holds more than one time part: {period_text}. "
                               "Code reads all of them as the time parts.")})
    visits = [column for column in time_parts if roles[column] == VISIT_ROLE]
    if visits and verdict == ROTATION_PANEL:
        flags.append({"code": "time_part_role_visit", "columns": visits,
                      "text": (f"Prep gave {names_text(visits)} the role visit. Code "
                               "reads a visit as a time part.")})
    if panel:
        for entry in time_columns:
            with_it = entry["key_duplicate_rows_with_it"]
            if [entry["column"]] != record_key[1:] and with_it > record_dups:
                flags.append({"code": "time_column_repeats_pid",
                              "columns": [entry["column"]], "count": with_it,
                              "text": (f"{unit} repeats inside one value of "
                                       f"{entry['column']} in {_rows_text(with_it)}. A "
                                       f"wave made from {entry['column']} alone does not "
                                       f"keep {unit} unique.")})
    if record_dups:
        flags.append({"code": "record_key_not_unique", "count": record_dups,
                      "columns": list(record_key),
                      "text": (f"The record key {', '.join(record_key)} repeats in "
                               f"{_rows_text(record_dups)}.")})
    if not household:
        flags.append({"code": "no_household_part",
                      "text": "The key has no household part. Code cannot build hhid from the key."})
    if not person_lines:
        flags.append({"code": "no_person_line",
                      "text": "The key has no person-line part. Code cannot build pid from the key."})
    if len(person_lines) > 1:
        flags.append({"code": "person_line_not_clear", "columns": list(person_lines),
                      "text": (f"The key has {len(person_lines)} person-line parts: "
                               f"{names_text(person_lines)}. Code builds hhid, and pid gets "
                               "its own card, as before. The counts read all of these "
                               "parts.")})
    if blank_key_rows:
        # CHANGED (2026-11-04, check round 1 of the build): the verb agrees
        # with the count ("1 row ... has", "2 rows ... have").
        one = blank_key_rows == 1
        flags.append({"code": "blank_key_rows", "count": blank_key_rows,
                      "text": (f"{_rows_text(blank_key_rows)} with a blank household part "
                               f"or person line {'has' if one else 'have'} no {unit}. "
                               f"Code leaves {'it' if one else 'them'} out of the counts "
                               "of the person keys.")})
    if blank_time_rows:
        # CHANGED (2026-11-04, check round 2 of the build): the flag names
        # only the time parts with a blank, and the verb agrees with them.
        if len(blank_time_columns) == 1:
            first = (f"The time part {blank_time_columns[0]} is blank in "
                     f"{_rows_text(blank_time_rows)}.")
        else:
            either = ", ".join(blank_time_columns[:-1]) + " or " + blank_time_columns[-1]
            first = (f"{_rows_text(blank_time_rows)} "
                     f"{'has' if blank_time_rows == 1 else 'have'} a blank in the time "
                     f"part {either}.")
        flags.append({"code": "blank_time_part", "count": blank_time_rows,
                      "columns": list(blank_time_columns),
                      "text": (f"{first} Code counts a blank as one value, as prep does "
                               "when it confirms the key.")})

    # The reason in one sentence, from the counts that the rule used.
    unit_words = "person keys" if person_lines else "households"
    counted_text = names_text(counted_parts)
    if not count_rows:
        reason = ("The data has no row with a complete key, so code cannot count "
                  "the periods.")
    elif code_verdict == ROTATION_PANEL:
        unit_all = unit_repeat(code_parts)
        if more(unit_all):
            level, numbers = unit_words, unit_all
        else:
            level, numbers = "households", household_repeat(code_parts)
        # CHANGED (2026-11-04, check round 1 of the build): the verb agrees
        # with the count ("1 of 2 households appears").
        verb = "appears" if numbers["in_more_than_one_period"] == 1 else "appear"
        if not in_key:
            reason = (f"The key has no time part, but {numbers['in_more_than_one_period']:,} "
                      f"of {numbers['ids']:,} {level} {verb} in more than one period of "
                      f"{counted_text}.")
        else:
            reason = (f"{numbers['in_more_than_one_period']:,} of {numbers['ids']:,} "
                      f"{level} without {counted_text} {verb} in more than one period.")
    elif code_verdict == TIME_PART_NOT_NEEDED:
        if not in_key:
            reason = (f"The key has no time part, and no {unit_words[:-1]} appears in "
                      f"more than one period of {counted_text}.")
        else:
            reason = (f"No key without {counted_text} appears in more than one period, "
                      f"so {counted_text} {'adds' if len(in_key) == 1 else 'add'} "
                      "nothing to the key.")
    elif code_verdict == SINGLE_PERIOD:
        columns_used = in_key or listed
        reason = (("The key has no time part, and " if not in_key else "")
                  + f"{counted_text} {'has' if len(columns_used) == 1 else 'have'} one "
                  "value in the data, so the file holds one period.")
        reason = reason[0].upper() + reason[1:]
    elif unusable:
        # CHANGED (2026-11-04, check round 1 of the build): prep listed time
        # columns, but none passed the value check of a key part.
        reason = ("Prep gave no key column the role period or visit, and code cannot "
                  f"read {names_text(unusable)} as a time part.")
    else:
        reason = ("Prep gave no key column the role period or visit, and listed no "
                  "time column outside the key.")

    entries = []
    for column in key:
        role = roles[column]
        part = ("household" if role in HOUSEHOLD_ROLES else
                "person_line" if role == PERSON_ROLE else "time")
        entries.append({"column": column, "prep_role": role, "part": part,
                        "in_confirmed_key": True, "found_by": "prep_key_role",
                        "width": widths[column]})
    for column in all_time:
        if column not in key:
            entries.append({"column": column, "prep_role": roles[column],
                            "part": "time" if column in time_parts else "other_time",
                            "in_confirmed_key": False, "found_by": "prep_listed_role",
                            "width": widths[column]})

    return {
        "schema_version": SCHEMA_VERSION,
        "record": RECORD_NAME,
        "survey": str(survey) or "survey",
        "made_on": made_on or _now(),
        "inputs": dict(inputs) if inputs else {
            "findings": {"path": FINDINGS_PATH, "sha256": None,
                         "dataset": str(master.get("dataset") or ""),
                         "status": master.get("status"),
                         "resolved_by_duplicate_step": bool(
                             master.get("resolved_by_duplicate_step"))},
            "data": {"path": DATA_PATH, "sha256": None, "rows": rows}},
        "confirmed_key": list(key),
        "columns": entries,
        "household_parts": list(household),
        "time_parts": list(time_parts),
        "person_line": person,
        "person_lines": list(person_lines),
        "rotation_group": None,
        "measures": {
            "rows": rows,
            "blank_key_rows": blank_key_rows,
            "blank_time_rows": blank_time_rows,
            "periods": periods,
            "key_duplicate_rows": key_dups,
            "key_without_time_duplicate_rows": without_time_dups,
            "person_keys": person_numbers["ids"],
            "person_keys_in_more_than_one_period": person_numbers["in_more_than_one_period"],
            "person_share_in_more_than_one_period": person_numbers["share"],
            "households": household_numbers["ids"],
            "households_in_more_than_one_period": household_numbers["in_more_than_one_period"],
            "household_share_in_more_than_one_period": household_numbers["share"],
            "most_periods_for_one_household": household_numbers["most_periods"],
            "record_key_duplicate_rows": record_dups,
            "time_columns": time_columns,
        },
        "code_verdict": code_verdict,
        "verdict": verdict,
        "reason": reason[:240],
        "decider": decider,
        "time_part_in_ids": KEEP if keep else LEAVE_OUT,
        "hhid_parts": hhid_parts,
        "pid_parts": pid_parts,
        "record_key": record_key,
        "household_grain": household_grain,
        "flags": flags,
        "override": override,
    }


def grain_of(verdict: str, keep: bool, household: Sequence[str],
             time_parts: Sequence[str], hhid_parts: Sequence[str]) -> list[str]:
    """What hsize, the head rule and the household checks group by (Added
    2026-11-04, check round 2 of the build).

    A rotation panel groups by hhid and the time parts when hhid leaves the
    time parts out. That is the case when the time part is left out, and
    also after [t] keep when the key has no household part (the lead's
    decision 10): hhid then comes from its own card, and [t] cannot put the
    time part in it. When that hhid holds the time part, the time part
    changes no group. Every other record groups by hhid, or by nothing when
    code cannot build hhid."""
    if verdict == ROTATION_PANEL and time_parts and (not keep or not household):
        return ["hhid", *time_parts]
    return ["hhid"] if hhid_parts else []


def household_period(record: Mapping[str, Any] | None) -> tuple[tuple[str, int], ...]:
    """The time parts and their widths that hsize, the head rule and the
    household checks add to hhid: the time parts of a rotation panel that
    hhid leaves out, else ().

    CHANGED (2026-11-04, check round 2 of the build): the household grain
    alone decides. After [t] keep, a key with no household part still adds
    the time parts (grain_of)."""
    if not isinstance(record, Mapping) or record.get("verdict") != ROTATION_PANEL \
            or len(record.get("household_grain") or []) < 2:
        return ()
    widths = {entry.get("column"): entry.get("width")
              for entry in record.get("columns") or [] if isinstance(entry, Mapping)}
    return tuple((str(column), max(int(widths.get(column) or 0), 1))
                 for column in record.get("household_grain")[1:])


def card_time_parts(attempt_root: Path | str | None) -> list[str]:
    """The time parts that hsize and the head rule add to hhid, for the card
    of one attempt, or [] (Added 2026-11-04, check round 4 of the build).

    It reads the record in the Work/harmonization folder that holds the
    attempt (variables/<name>/attempts/<id>). Only a rotation panel whose
    household grain holds a time part gives names (household_period). The
    hsize card and the head count of the relationharm card read this one
    function. It moved here from proposal_review._head_households_label.
    Names only. Any read error gives []."""
    if attempt_root is None:
        return []
    try:
        root = Path(attempt_root)
        if root.parents[2].name != "variables":
            return []
        record = json.loads((root.parents[3] / RECORD_FILE).read_text(encoding="utf-8"))
        names = [column for column, _width in household_period(record)]
    except (OSError, ValueError, IndexError, TypeError):
        return []
    return names if all(isinstance(name, str) and name for name in names) else []


# ---------------------------------------------------------------------------
# the parts rule that the schema cannot hold
# ---------------------------------------------------------------------------

def check_record(record: Mapping[str, Any]) -> list[str]:
    """The problems of a record against the parts rule. write_record runs
    this check after the schema, and it writes no record with a problem.
    The texts hold column names only."""
    problems: list[str] = []
    time_parts = list(record.get("time_parts") or [])
    household = list(record.get("household_parts") or [])
    person_lines = list(record.get("person_lines") or [])
    person = record.get("person_line")
    key = list(record.get("confirmed_key") or [])
    entries = list(record.get("columns") or [])
    keep = record.get("time_part_in_ids") == KEEP
    panel = record.get("verdict") == ROTATION_PANEL and not keep
    if keep and not time_parts:
        problems.append("the record keeps a time part, but it has none")
    want_person = person_lines[0] if len(person_lines) == 1 else None
    if person != want_person:
        problems.append(f"person_line must be {want_person}")
    marked_person = [entry.get("column") for entry in entries
                     if entry.get("part") == "person_line"]
    if marked_person != person_lines:
        problems.append("the columns with the part person_line must be the person lines")
    want_hhid = (household + (time_parts if keep else [])) if household else []
    if list(record.get("hhid_parts") or []) != want_hhid:
        problems.append(f"hhid_parts must be {want_hhid}")
    want_pid = ((want_hhid if household else (time_parts if keep else [])) + [want_person]) \
        if want_person else []
    if list(record.get("pid_parts") or []) != want_pid:
        problems.append(f"pid_parts must be {want_pid}")
    unit = "pid" if person_lines else "hhid"
    want_key = [unit] + (time_parts if panel else [])
    if list(record.get("record_key") or []) != want_key:
        problems.append(f"record_key must be {want_key}")
    # CHANGED (2026-11-04, check round 1 of the build): a rotation panel
    # adds the time parts also when hhid comes from its own card.
    # CHANGED (2026-11-04, check round 2 of the build): the rule of
    # grain_of, also after [t] keep on a key with no household part.
    want_grain = grain_of(str(record.get("verdict")), keep, household, time_parts,
                          want_hhid)
    if list(record.get("household_grain") or []) != want_grain:
        problems.append(f"household_grain must be {want_grain}")
    marked = [entry.get("column") for entry in entries if entry.get("part") == "time"]
    if sorted(marked) != sorted(time_parts):
        problems.append("the columns with the part time must be the time parts")
    in_key_time = [entry.get("column") for entry in entries
                   if entry.get("in_confirmed_key") and entry.get("prep_role") in TIME_ROLES]
    if any(column not in time_parts for column in in_key_time):
        problems.append("every key part with a time role must be a time part")
    if record.get("verdict") != ROTATION_PANEL and any(c not in key for c in time_parts):
        problems.append("a listed column is a time part only for a rotation_panel")
    if not set(household) <= set(key):
        problems.append("a household part is not in the confirmed key")
    dups = (record.get("measures") or {}).get("record_key_duplicate_rows") or 0
    flagged = any(flag.get("code") == "record_key_not_unique"
                  for flag in record.get("flags") or [])
    if bool(dups) != flagged:
        problems.append("the flag record_key_not_unique must show exactly when the "
                        "record key repeats")
    return problems


def schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _schema_errors(record: Mapping[str, Any]) -> list[Any]:
    from jsonschema import Draft202012Validator  # noqa: PLC0415

    validator = Draft202012Validator(
        schema(), format_checker=Draft202012Validator.FORMAT_CHECKER)
    return list(validator.iter_errors(record))


def problems_of(record: Mapping[str, Any]) -> list[str]:
    """The problems of a record: the schema first, then the parts rule."""
    found = [error.message[:160] for error in _schema_errors(record)]
    return found + check_record(record)


# The plain words of each field of the record, for the issue text of the
# keys card (Added 2026-11-04, check round 3 of the build). A person cannot
# act on a field path such as "measures.periods".
FIELD_WORDS = {
    "schema_version": "the version of the record",
    "record": "the name of the record",
    "survey": "the name of the survey",
    "made_on": "the date of the record",
    "inputs": "the names of the input files",
    "confirmed_key": "the confirmed key",
    "columns": "the list of the key parts",
    "household_parts": "the household parts",
    "time_parts": "the time parts",
    "person_line": "the person line",
    "person_lines": "the person lines",
    "rotation_group": "the rotation group",
    "measures": "the counts",
    "code_verdict": "the verdict of code",
    "verdict": "the verdict",
    "reason": "the reason of the verdict",
    "decider": "the name of who decided",
    "time_part_in_ids": "your choice of [t]",
    "hhid_parts": "the parts of hhid",
    "pid_parts": "the parts of pid",
    "record_key": "the record key",
    "household_grain": "the household key",
    "flags": "the flags",
    "override": "your choice",
}
# The start of each sentence of the parts rule (check_record) that names no
# field first, and its place in plain words.
_RULE_PLACES = (
    ("the record keeps a time part", "the time parts"),
    ("the columns with the part person_line", "the list of the key parts"),
    ("the columns with the part time", "the list of the key parts"),
    ("every key part with a time role", "the time parts"),
    ("a listed column is a time part", "the time parts"),
    ("a household part is not", "the household parts"),
    ("the flag record_key_not_unique", "the flags"),
)


def _field_words(path: Sequence[Any]) -> str:
    """The plain words of a field path of the record."""
    if not path:
        return "the record as a whole"
    if path[0] == "measures" and len(path) > 1 and isinstance(path[1], str):
        return "the count of " + path[1].replace("_", " ")
    return FIELD_WORDS.get(str(path[0]), "the record as a whole")


def problem_place(record: Mapping[str, Any]) -> str | None:
    """The place of the first problem of a record in plain words, or None
    (Added 2026-11-04, check round 2 of the build). The card shows this
    text, not the message of the schema library.

    CHANGED (2026-11-04, check round 3 of the build): the text names the
    place in plain words, for example "the count of periods" or "the parts
    of hhid". It named the field path, for example "the field
    measures.periods", or the sentence of the parts rule with a field
    name."""
    errors = _schema_errors(record)
    if errors:
        return _field_words(list(errors[0].absolute_path))
    parts = check_record(record)
    if not parts:
        return None
    first = parts[0]
    name = first.split(" ", 1)[0]
    if name in FIELD_WORDS and first.startswith(f"{name} must be"):
        return FIELD_WORDS[name]
    for start, words in _RULE_PLACES:
        if first.startswith(start):
            return words
    return "the parts of the key"


# ---------------------------------------------------------------------------
# the record file
# ---------------------------------------------------------------------------

def record_path(survey: Path) -> Path:
    """Work/harmonization/rotation-panel.json of the survey."""
    import run_common  # noqa: PLC0415 - it imports modules that import this one

    return run_common._harmonization_root(Path(survey)) / RECORD_FILE


def read_record(survey: Path) -> dict[str, Any] | None:
    """The saved record, or None when it is missing or unreadable."""
    try:
        path = record_path(survey)
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, ImportError):
        return None
    return found if isinstance(found, dict) and found.get("record") == RECORD_NAME else None


def write_record(survey: Path, record: Mapping[str, Any]) -> Path:
    """Check the record with the schema and the parts rule, then write it.
    A record that fails is a fault of the program: code writes nothing and
    raises RotationPanelError."""
    import run_common  # noqa: PLC0415
    import section_session  # noqa: PLC0415

    # CHANGED (2026-11-04, check round 2 of the build): the message starts
    # with "There is an issue" and names the field in plain words. It held
    # the raw message of the schema library before.
    place = problem_place(record)
    if place is not None:
        raise RotationPanelError("There is an issue: the rotation panel record failed "
                                 f"its check. The problem is in {place}")
    root = run_common._harmonization_root(Path(survey))
    path = root / RECORD_FILE
    section_session._atomic_json(path, dict(record), root=root)
    return path


def read_choice(survey: Path | None, master: Mapping[str, Any] | None
                ) -> tuple[dict[str, Any] | None, str | None]:
    """The person's choice of the saved record, and the text of a flag when
    code dropped it.

    The record follows the files (owner rule, 2026-10-17). The choice holds
    while the confirmed key is the key of the record. When the key changed,
    code drops the choice, and the flag says so. A stale record never stops
    the run."""
    if survey is None or not isinstance(master, Mapping):
        return None, None
    saved = read_record(Path(survey))
    if saved is None or not isinstance(saved.get("override"), Mapping):
        return None, None
    if list(saved.get("confirmed_key") or []) != list(master.get("candidate_key") or []):
        return None, ("The confirmed key of prep changed, so code dropped your earlier "
                      "choice about the time part.")
    return dict(saved["override"]), None


def choice(time_part_in_ids: str, *, verdict: str | None = None,
           note: str | None = None) -> dict[str, Any]:
    """A new choice of the person (the key [t] of the keys card)."""
    if time_part_in_ids not in (KEEP, LEAVE_OUT):
        raise RotationPanelError("The choice keeps or leaves out the time part.")
    found: dict[str, Any] = {"by": "person", "time_part_in_ids": time_part_in_ids,
                             "made_on": _now()}
    if verdict is not None:
        found["verdict"] = verdict
    if note:
        found["note"] = str(note)[:2000]
    return found


# ---------------------------------------------------------------------------
# one assessment for each set of inputs
# ---------------------------------------------------------------------------

# The assessment counts the data, and the run reads the key plan many times
# (the checks, the weight rule, the household tool). The cache keeps the
# last results. Its key holds the master record, the choice and the identity
# of each column that the rule reads. The entry keeps the columns, so the
# identity of a column cannot be reused while the entry lives.
# CHANGED (2026-11-04, check round 1 of the build): the key also holds a
# hash of the values of each column (column_fingerprint). A caller that
# changes a column in place then gets a new assessment, not a stale one.
_CACHE: "OrderedDict[tuple, tuple[list, dict]]" = OrderedDict()
_CACHE_SIZE = 4


def column_fingerprint(name: str, values: Sequence[Any]) -> tuple:
    """The cache key of one column: its name, identity, length and a hash
    of its values. It raises TypeError for a value that has no hash."""
    return (name, id(values), len(values), hash(tuple(values)))


def cached_assess(master: Mapping[str, Any], before: Mapping[str, Sequence[Any]], *,
                  column_types: Mapping[str, str] | None = None,
                  override: Mapping[str, Any] | None = None,
                  survey: str = "survey") -> dict[str, Any]:
    """assess with a small cache. The caller gets its own copy."""
    roles = _roles(master)
    used = [name for name in master.get("candidate_key") or [] if isinstance(name, str)]
    used += [name for name, role in roles.items() if role in TIME_ROLES and name not in used]
    held = [(name, before[name]) for name in used if name in before]
    try:
        key = (json.dumps(master, sort_keys=True, default=str),
               json.dumps(override, sort_keys=True, default=str),
               json.dumps({name: (column_types or {}).get(name) for name in used},
                          sort_keys=True),
               str(survey),
               tuple(column_fingerprint(name, values) for name, values in held))
    except TypeError:
        key = None
    if key is not None and key in _CACHE:
        _CACHE.move_to_end(key)
        return json.loads(json.dumps(_CACHE[key][1]))
    record = assess(master, before, column_types=column_types, override=override,
                    survey=survey)
    if key is not None:
        _CACHE[key] = ([values for _name, values in held], record)
        while len(_CACHE) > _CACHE_SIZE:
            _CACHE.popitem(last=False)
    return json.loads(json.dumps(record))
