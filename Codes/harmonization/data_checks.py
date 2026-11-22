"""The two check tools of the agents: count_where and household_check.

Added (2026-10-04, checks). The owner asked "what other tools do you expect
the agent to need but not there? think like a harmonizer". Four tools came
back, and the owner answered "ok do 1 and 2":

1. ``count_where`` counts the rows that meet a condition. The agent writes
   the condition in the condition language of a scope (the "when" of a
   route), and the interpreter of the proposals
   (proposal_executor._Interpreter) evaluates it with its three-valued
   logic. The count is the count of the rows that a scope with the same
   condition selects. The answer also gives the unknown rows: the rows
   where a blank in a tested column, or a test that cannot run, leaves the
   condition open.
2. ``household_check`` checks the households of the approved hhid, or of
   the prep key when hhid is not approved yet: a column that must be the
   same for each member ("constant"), the household sizes ("size"), and the
   heads, spouses, children and parents ("composition").

An input of a condition, "by" or a household check is an assembled column
or a temporary variable of the session ({"source_id": name}) or an approved
GLD result of the run ({"gld_variable": name}). The approved results come
from the store of the run (approved_columns.ApprovedColumns), which
section_run binds here (bind_run) next to benchmark_tools.bind_store. A
session with no bound run reads its assembled columns and its temporary
variables only.

Both answers hold counts, percents, codes, labels and names only: never a
row and never a household id. The privacy rules of the cross-tab stay: a
row key and an identifier are refused, and a text column whose values the
profile withholds can only be tested for a blank. Nothing here writes a
file. The session (section_session) offers the two tools with the
cross-tab: the fill, the lstatus session and the [s] conversation.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import functools
import json
import math
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

COUNT_TOOL = "count_where"
HOUSEHOLD_TOOL = "household_check"
TOOLS = (COUNT_TOOL, HOUSEHOLD_TOOL)
# The bounds of one condition: its tests and the nesting of all, any and not.
MAX_CONDITION_TESTS = 40
MAX_CONDITION_DEPTH = 8
# The most groups of "by", as in summarize_by (MAX_SUMMARY_GROUPS).
MAX_BY_GROUPS = 50
# The most codes of one role of a household composition.
MAX_ROLE_CODES = 50
# The GLD results that identify a household or a person. A condition, "by"
# and a household check refuse them; the household key reads hhid only.
GLD_IDENTIFIERS = frozenset({"hhid", "pid"})
# The GLD results that hold the original text of the survey. A condition
# can test them for a blank only.
GLD_TEXT_SUFFIX = "_orig"
# The GLD codes of relationharm (VAR-relationharm: 1 head, 2 spouse,
# 3 children, 4 parents).
RELATIONHARM_CODES = {"head": (1,), "spouse": (2,), "child": (3,), "parent": (4,)}
ROLES = ("head", "spouse", "child", "parent")
HOUSEHOLD_KINDS = ("constant", "size", "composition")
_OPERATORS = ("eq", "ne", "lt", "le", "gt", "ge", "in", "not_in")
_PAIR_OPERATORS = ("eq", "ne", "lt", "le", "gt", "ge")
_RANGE_OPERATORS = ("lt", "le", "gt", "ge")

COUNT_RULE = (
    "count: the rows where the condition is true, as a scope with this "
    "condition selects them. A blank is its own value: a test of a value, a "
    "range or a list is false on a blank, ne and not_in are true on a "
    "blank, and eq null tests a blank. unknown: the rows where a blank in a "
    "tested column, or a test that cannot run, leaves the condition open. "
    "unknown_in_count: the unknown rows that the count holds, for example "
    "ne on a blank. among: the rows where the among condition is true, the "
    "count among them, its percent, and the unknown rows among them. The "
    "numbers count rows, with no weight.")
CONSTANT_RULE = (
    "Each number counts households, except people and blank_people. A blank "
    "member does not count as a value. differ: the households with two or "
    "more values, and how many households have 2, 3, ... values. "
    "one_value_and_blanks: the households with one value and some blank "
    "members; the household fill gives these members the value.")
SIZE_RULE = "A household holds the rows of one key. The numbers count rows."
COMPOSITION_RULE = (
    "Each number counts households. A household with no relation value "
    "counts in no_relation_value only. child_older_than_head and "
    "parent_younger_than_head read the households with one head whose age "
    "is known; head_age_missing counts the households with one head and no "
    "age for the head. A member with no age counts in no age check.")
KEY_UNKNOWN = "The household key is not known yet: hhid has no approved result, and {reason}."


class CheckRefused(Exception):
    """A check request that the tools refuse, with one plain line. The line
    holds names and codes of the request only, never a data value."""


# ---------------------------------------------------------------------------
# the run: the approved results and the survey of the prep key
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RunBinding:
    """The survey and the store of approved columns of one run."""

    survey: Path
    store: Any


_RUNS: dict[str, RunBinding] = {}


def _folder_key(folder: Path | str) -> str:
    return str(Path(folder).resolve())


def bind_run(survey: Path | str, store: Any) -> None:
    """Give the sessions of the survey's Work/harmonization folder the store
    of approved columns of the run (section_run) and the survey of the prep
    key. A survey outside the folder layout gets no binding."""
    import plan_choices  # noqa: PLC0415

    try:
        folder = Path(plan_choices.plan_file(Path(survey).resolve())).parent
    except Exception:  # noqa: BLE001 - a folder outside the layout has none
        return
    _RUNS[_folder_key(folder)] = RunBinding(Path(survey).resolve(), store)


def run_of(folder: Path | str | None) -> RunBinding | None:
    """The binding of one Work/harmonization folder, or None."""
    if folder is None:
        return None
    return _RUNS.get(_folder_key(folder))


def clear() -> None:
    """Forget every binding (for the tests)."""
    _RUNS.clear()


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), default=str)


def _percent(rows: int, total: int) -> float:
    return round(100.0 * rows / total, 1) if total else 0.0


def _names_text(names: Sequence[str]) -> str:
    """"a", "a and b" or "a, b and c"."""
    names = list(names)
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _section_session():
    import section_session  # noqa: PLC0415 - it imports this module

    return section_session


def _missing(value: Any) -> bool:
    """The blank of a condition (checker_layer.missing)."""
    import checker_layer  # noqa: PLC0415

    return checker_layer.missing(value)


def _stata_missing(value: Any) -> bool:
    """The blank of a household key or value (checker_layer.stata_missing,
    the rule of the household fill)."""
    import checker_layer  # noqa: PLC0415

    return checker_layer.stata_missing(value)


def _part(value: Any) -> tuple:
    """The comparison form of a key part or a value: 1 and 1.0 are one
    value, and a text compares exactly (checker_layer._household_part)."""
    import checker_layer  # noqa: PLC0415

    return checker_layer._household_part(value)


# ---------------------------------------------------------------------------
# the distinct values of a column
# ---------------------------------------------------------------------------
#
# CHANGED (2026-11-20, faster data tools): count_where, summarize_by and the
# cross-tab ran a Python test on each row. A column of a survey holds few
# distinct values, so the tools now run the old test one time for each
# distinct value, and numpy carries the answer to each row and adds up the
# counts. Two values of one exact type that compare equal give the same
# answer in each test, so the key of a value is its type and the value. A
# float NaN is not equal to itself, so the NaN values of one type join one
# key here: each test reads a NaN as a blank, whichever NaN it is.


def row_values(values: Any) -> Any:
    """A list, a tuple or a one-dimensional numpy array stays as it is,
    because an index by row number reads its rows. Another sequence, such
    as a pandas Series, becomes a list."""
    if type(values) in (list, tuple) or (
            type(values).__module__ == "numpy" and getattr(values, "ndim", None) == 1):
        return values
    return list(values)


def _numeric_array(values: Any) -> bool:
    return (type(values).__module__ == "numpy" and getattr(values, "ndim", None) == 1
            and getattr(getattr(values, "dtype", None), "kind", "") in "biuf")


def _self_unequal(value: Any) -> bool:
    try:
        return bool(value != value)
    except (TypeError, ValueError):
        return False


_NEVER_NAN = frozenset((type(None), bool, int, str))


def distinct_rows(values: Any) -> tuple[Any, list[int], Any] | None:
    """The distinct values of one column.

    The answer is (inverse, first, rows): ``inverse`` is a numpy array with
    the number of the distinct value of each row, ``first`` is the first
    row of each distinct value, and ``rows`` is the column, so
    ``rows[first[k]]`` is the distinct value number k. The numbers follow
    the order of the first rows. The answer is None when a value cannot be
    a dict key: the caller then keeps its loop over the rows."""
    import numpy  # noqa: PLC0415

    rows = row_values(values)
    size = len(rows)
    if size == 0:
        return numpy.zeros(0, dtype=numpy.intp), [], rows
    if _numeric_array(rows):
        _found, first, inverse = numpy.unique(rows, return_index=True,
                                              return_inverse=True)
        order = numpy.argsort(first, kind="stable")
        rank = numpy.empty(len(order), dtype=numpy.intp)
        rank[order] = numpy.arange(len(order), dtype=numpy.intp)
        return rank[inverse.reshape(-1)], first[order].tolist(), rows
    seen: dict[tuple, int] = {}
    try:
        numbers = [seen.setdefault(key, len(seen))
                   for key in zip(map(type, rows), rows)]
    except TypeError:
        return None
    inverse = numpy.fromiter(numbers, dtype=numpy.intp, count=size)
    # The numbers grow by one at the first row of each value.
    running = numpy.maximum.accumulate(inverse)
    starts = numpy.empty(size, dtype=bool)
    starts[0] = True
    starts[1:] = running[1:] > running[:-1]
    first = numpy.flatnonzero(starts)
    nan_of: dict[type, int] = {}
    remap = numpy.arange(len(seen), dtype=numpy.intp)
    folded = False
    for (kind, value), number in seen.items():
        if kind not in _NEVER_NAN and _self_unequal(value):
            if kind in nan_of:
                remap[number] = nan_of[kind]
                folded = True
            else:
                nan_of[kind] = number
    if not folded:
        return inverse, first.tolist(), rows
    kept = remap == numpy.arange(len(seen), dtype=numpy.intp)
    renumber = numpy.cumsum(kept) - 1
    return (renumber[remap][inverse], first[kept].tolist(), rows)


def code_groups(values: Any, code: Callable[[Any], Any]) -> tuple[Any, list[Any]]:
    """The group of each row by the code of its value, and the code of
    each group. The groups follow the order of their first rows, and each
    group keeps the code of its first row, as a dict of the codes of the
    rows does. ``code`` runs one time for each distinct value."""
    import numpy  # noqa: PLC0415

    found = distinct_rows(values)
    if found is None:
        found = distinct_rows([code(value) for value in values])
        code = same_code
    if found is None:
        raise TypeError("a code cannot be a dict key")
    inverse, first, rows = found
    groups: dict[Any, int] = {}
    mapping = numpy.empty(len(first), dtype=numpy.intp)
    for number, row in enumerate(first):
        mapping[number] = groups.setdefault(code(rows[row]), len(groups))
    return mapping[inverse], list(groups)


def same_code(value: Any) -> Any:
    """The code of a value that is a code already."""
    return value


# ---------------------------------------------------------------------------
# the condition language
# ---------------------------------------------------------------------------

_INPUT_SCHEMA = {"oneOf": [
    {"type": "object", "properties": {"source_id": {"type": "string",
                                                    "minLength": 1}},
     "required": ["source_id"], "additionalProperties": False},
    {"type": "object", "properties": {"gld_variable": {"type": "string",
                                                       "minLength": 1}},
     "required": ["gld_variable"], "additionalProperties": False},
]}
_SCALAR = {"type": ["string", "number", "boolean", "null"]}


def condition_schema() -> dict[str, Any]:
    """The local schema of one condition: the forms of a scope condition
    (schema_catalog.condition_forms) with the inputs source_id and
    gld_variable, without "always", "unresolved" and the list tests of a
    multiple-choice answer (contains_any, contains_all), which no column
    holds."""
    child = {"$ref": "#/$defs/condition"}
    forms = [
        {"type": "object", "properties": {key: {"type": "array", "items": child,
                                                "minItems": 1}},
         "required": [key], "additionalProperties": False}
        for key in ("all", "any")
    ]
    forms.append({"type": "object", "properties": {"not": child},
                  "required": ["not"], "additionalProperties": False})
    for operators, value in ((["eq", "ne"], _SCALAR),
                             (list(_RANGE_OPERATORS), {"type": "number"}),
                             (["in", "not_in"], {"type": "array", "items": _SCALAR,
                                                 "minItems": 1,
                                                 "uniqueItems": True})):
        forms.append({"type": "object", "properties": {
            "input": {"$ref": "#/$defs/input"},
            "operator": {"enum": operators}, "value": value},
            "required": ["input", "operator", "value"],
            "additionalProperties": False})
    forms.append({"type": "object", "properties": {
        "left": {"$ref": "#/$defs/input"},
        "operator": {"enum": list(_PAIR_OPERATORS)},
        "right": {"$ref": "#/$defs/input"}},
        "required": ["left", "operator", "right"],
        "additionalProperties": False})
    return {"$defs": {"input": _INPUT_SCHEMA, "condition": {"oneOf": forms}},
            "$ref": "#/$defs/condition"}


_PATH_WORDS = frozenset({"condition", "among", "by", "all", "any", "not",
                         "input", "left", "right", "operator", "value",
                         "source_id", "gld_variable", "column", "relation",
                         "age", "codes", "kind", *ROLES})


def _shape(schema: Mapping[str, Any], value: Any, label: str) -> None:
    """Refuse a value that does not fit its schema, with the place of the
    first fault. The place holds keys of the language and indices only."""
    from jsonschema import Draft7Validator  # noqa: PLC0415
    from jsonschema.exceptions import best_match  # noqa: PLC0415

    error = best_match(Draft7Validator(dict(schema)).iter_errors(value))
    if error is None:
        return
    place = "/".join(
        str(part) if isinstance(part, int) or part in _PATH_WORDS else "?"
        for part in error.absolute_path)
    raise CheckRefused(f"The {label} does not follow the condition language "
                       "of a scope" + (f" (at {place})" if place else "") + ".")


def _tests(condition: Any, label: str = "condition",
           depth: int = 1) -> list[Mapping[str, Any]]:
    """The tests (leaves) of a condition that passed its shape check."""
    if depth > MAX_CONDITION_DEPTH:
        raise CheckRefused(
            f"The {label} nests all, any and not deeper than "
            f"{MAX_CONDITION_DEPTH} levels.")
    for key in ("all", "any"):
        if key in condition:
            return [test for child in condition[key]
                    for test in _tests(child, label, depth + 1)]
    if "not" in condition:
        return _tests(condition["not"], label, depth + 1)
    return [condition]


def _inputs(test: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [test[key] for key in ("input", "left", "right") if key in test]


def _names_blank(test: Mapping[str, Any]) -> bool:
    """True when the test names a blank: eq null, ne null, or a list of in
    or not_in that holds null."""
    operator = test.get("operator")
    value = test.get("value")
    if operator in ("eq", "ne"):
        return "value" in test and value is None
    if operator in ("in", "not_in"):
        return isinstance(value, list) and None in value
    return False


def _blank_test_only(test: Mapping[str, Any]) -> bool:
    """True for eq null and ne null: the only tests of a text column whose
    values the profile withholds."""
    return test.get("operator") in ("eq", "ne") and "value" in test \
        and test.get("value") is None


@functools.lru_cache(maxsize=1)
def _strict_class() -> type:
    """The interpreter of a scope with one change: a test that does not
    name a blank is unknown on a blank (the strict reading). Its unknown
    rows are the unknown rows of count_where."""
    import proposal_executor  # noqa: PLC0415

    class StrictInterpreter(proposal_executor._Interpreter):
        def condition(self, condition: Any, row: int,
                      applicability: bool = False) -> Any:
            if isinstance(condition, Mapping) and "operator" in condition \
                    and not _names_blank(condition):
                left = self.input_value(
                    condition.get("input", condition.get("left", {})), row)
                if _missing(left):
                    return None
                if "right" in condition and _missing(
                        self.input_value(condition["right"], row)):
                    return None
            return super().condition(condition, row, applicability)

    return StrictInterpreter


# ---------------------------------------------------------------------------
# the inputs of a session
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Column:
    """One input that passed its checks before the data read.

    ``kind`` is "source" (an assembled column), "temporary" (a temporary
    variable of the session) or "gld" (an approved GLD result). ``blank_only``
    is True for a text column whose values the profile withholds."""

    kind: str
    name: str
    blank_only: bool = False

    @property
    def reference(self) -> dict[str, str]:
        return {"gld_variable" if self.kind == "gld" else "source_id": self.name}


class DataChecks:
    """count_where and household_check for one session.

    Added (2026-10-04, checks). ``crosstab`` is the CrossTabulator of the
    session: its profiles, its row keys, its temporary variables and its
    loader of the assembled columns. ``shared`` is the shared payload (the
    column types of the prep key). ``output_root`` is the Work/harmonization
    folder, which finds the binding of the run (bind_run)."""

    def __init__(self, crosstab: Any, shared: Mapping[str, Any],
                 output_root: Path | str) -> None:
        self.crosstab = crosstab
        self.profiles = crosstab.profiles
        self.shared = shared
        self.output_root = Path(output_root)

    # -- the run ----------------------------------------------------------

    def store(self) -> Any:
        found = run_of(self.output_root)
        return found.store if found is not None else None

    def approved_names(self) -> tuple[str, ...]:
        store = self.store()
        return tuple(store.names()) if store is not None else ()

    def _approved(self, name: str) -> list[Any]:
        store = self.store()
        values = store.column(name) if store is not None else None
        if values is None:
            raise CheckRefused(f"{name} has no approved result in this run.")
        return list(values)

    def _revision(self, name: str) -> str | None:
        store = self.store()
        identity = store.identity(name) if store is not None else None
        return str(identity.get("result_revision")) if identity else None

    # -- the tools --------------------------------------------------------

    def schemas(self) -> list[dict[str, Any]]:
        return [count_schema(self.profiles.names), household_schema()]

    @staticmethod
    def handles(name: str) -> bool:
        return name in TOOLS

    def action_words(self, name: str, arguments: Any) -> str:
        """The call in plain words: names only."""
        if name == COUNT_TOOL:
            shown: list[str] = []
            for key in ("condition", "among"):
                value = arguments.get(key) if isinstance(arguments, Mapping) else None
                for item in self._known_names(value):
                    if item not in shown:
                        shown.append(item)
            return "counting rows" + (f" of {_names_text(shown)}" if shown else "")
        kind = arguments.get("kind") if isinstance(arguments, Mapping) else None
        if kind == "size":
            return "checking household sizes"
        if kind == "composition":
            return "checking household composition"
        names = self._known_names(arguments.get("column")) \
            if isinstance(arguments, Mapping) else []
        return ("checking that " + names[0] + " is constant in each household"
                if names else "checking households")

    def _known_names(self, value: Any) -> list[str]:
        """The column names that a request names and the session knows."""
        found: list[str] = []
        stack = [value]
        approved = set(self.approved_names())
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(reversed(node))
            elif isinstance(node, Mapping):
                source = node.get("source_id")
                gld = node.get("gld_variable")
                if isinstance(source, str) and (
                        source in self.profiles.names
                        or source in self.crosstab.temporary):
                    found.append(source)
                if isinstance(gld, str) and gld in approved:
                    found.append(gld)
                for key in ("all", "any", "not", "input", "left", "right"):
                    if key in node:
                        stack.append(node[key])
        return list(dict.fromkeys(found))

    def call(self, name: str, arguments: Any) -> tuple[dict[str, Any], tuple]:
        """The answer of one call and its progress key."""
        if name == COUNT_TOOL:
            return self.count(arguments)
        return self.household(arguments)

    # -- one input --------------------------------------------------------

    def column(self, reference: Any, *, label: str = "input") -> Column:
        """Check one input before the data read."""
        if not isinstance(reference, Mapping) or len(reference) != 1:
            raise CheckRefused(
                f"Give the {label} as source_id or gld_variable.")
        if "gld_variable" in reference:
            return self._gld(reference["gld_variable"])
        name = reference.get("source_id")
        if not isinstance(name, str):
            raise CheckRefused(f"Give the {label} as source_id or gld_variable.")
        if name in self.crosstab.temporary:
            return Column("temporary", name)
        session = _section_session()
        if session._TEMPORARY_NAME.fullmatch(name) and name not in self.profiles.names:
            raise CheckRefused(f"{name} does not exist in this session. Make it "
                               "with make_variable first.")
        if name not in self.profiles.names:
            raise CheckRefused(f"{name} is not a column of the assembled dataset.")
        session.admit_source(self.crosstab, name, CheckRefused)
        return Column("source", name, blank_only=self._withheld_text(name))

    def _gld(self, name: Any) -> Column:
        if not isinstance(name, str) or not name:
            raise CheckRefused("Give the gld_variable as a name.")
        if name in GLD_IDENTIFIERS:
            raise CheckRefused(f"{name} is refused: it identifies rows.")
        names = self.approved_names()
        if name not in names:
            listed = [item for item in names if item not in GLD_IDENTIFIERS]
            raise CheckRefused(
                f"{name} has no approved result in this run. "
                + (f"The approved results are: {_names_text(listed)}."
                   if listed else "No GLD result is approved yet."))
        return Column("gld", name, blank_only=name.endswith(GLD_TEXT_SUFFIX))

    def _withheld_text(self, name: str) -> bool:
        """True for a text column whose values the profile withholds."""
        record = self.profiles._columns.get(name) or {}
        profile = self.profiles._categories.get(name)
        text = str(record.get("storage_type", "")).startswith("str") or (
            isinstance(profile, Mapping) and profile.get("kind") == "string")
        enumerated = isinstance(profile, Mapping) \
            and profile.get("status") == "enumerated"
        return text and not enumerated

    def _values(self, column: Column, data: Callable[[], Mapping[str, Any]]
                ) -> list[Any]:
        if column.kind == "temporary":
            return list(self.crosstab.temporary[column.name].codes)
        if column.kind == "gld":
            return self._approved(column.name)
        return list(data()[column.name])

    def _raw(self, column: Column, data: Callable[[], Mapping[str, Any]]) -> Any:
        """The values of one column with no copy of an assembled column: a
        numpy column of numbers stays a numpy column."""
        if column.kind == "temporary":
            return self.crosstab.temporary[column.name].codes
        if column.kind == "gld":
            return self._approved(column.name)
        return row_values(data()[column.name])

    def _key(self, columns: Sequence[Column]) -> tuple:
        """The identity of the inputs of a call: a temporary variable with
        its definition and an approved result with its revision."""
        return tuple(sorted(
            self.crosstab.identity(column.name) if column.kind == "temporary"
            else f"{column.name}@{self._revision(column.name)}"
            if column.kind == "gld" else column.name
            for column in columns))

    def _loader(self) -> Callable[[], Mapping[str, Any]]:
        held: dict[str, Mapping[str, Any]] = {}

        def data() -> Mapping[str, Any]:
            if "data" not in held:
                held["data"] = self.crosstab.loader()
            return held["data"]

        return data

    @staticmethod
    def _same_length(columns: Mapping[str, Sequence[Any]]) -> int:
        lengths = {len(values) for values in columns.values()}
        if len(lengths) != 1:
            raise CheckRefused("The columns of the request differ in length.")
        return lengths.pop()

    # -- count_where ------------------------------------------------------

    def _condition(self, value: Any, label: str) -> tuple[Any, list[Column]]:
        """Check one condition before the data read: its shape, its size and
        each input."""
        if not isinstance(value, Mapping):
            raise CheckRefused(f"Give the {label} as a condition of a scope.")
        _shape(condition_schema(), value, label)
        tests = _tests(value, label)
        if len(tests) > MAX_CONDITION_TESTS:
            raise CheckRefused(f"The {label} has {len(tests)} tests. The limit "
                               f"is {MAX_CONDITION_TESTS}.")
        columns: list[Column] = []
        for test in tests:
            for reference in _inputs(test):
                column = self.column(reference)
                if column.blank_only and ("left" in test or not _blank_test_only(test)):
                    raise CheckRefused(
                        f"{column.name} is refused in this test: it holds text "
                        "whose values the profile withholds. Test it for a "
                        "blank only (eq null or ne null).")
                if column not in columns:
                    columns.append(column)
        return value, columns

    def _by(self, reference: Any) -> tuple[Column, dict[Any, str]]:
        """The "by" column and the label of each code, before the data read.
        The gate of the cross-tab decides an assembled column."""
        column = self.column(reference, label="by")
        if column.kind == "temporary":
            return column, dict(self.crosstab.temporary[column.name].labels)
        if column.kind == "source":
            return column, self.crosstab.labels(column.name)
        import checker_layer  # noqa: PLC0415

        try:
            listed = checker_layer.contract(column.name)["x-gld"].get("value_labels")
        except Exception:  # noqa: BLE001 - a result with no contract has no labels
            listed = None
        if not isinstance(listed, list) or not listed:
            raise CheckRefused(f"{column.name} is refused as by: it is not a "
                               "coded GLD variable.")
        return column, {self.crosstab._code(item.get("value")): str(item.get("label") or "")
                        for item in listed if isinstance(item, Mapping)}

    def count(self, arguments: Any) -> tuple[dict[str, Any], tuple]:
        if not isinstance(arguments, Mapping) or "condition" not in arguments \
                or set(arguments) - {"condition", "among", "by"}:
            raise CheckRefused("Give a condition, and an among condition and a "
                               "by column when you need them.")
        condition, columns = self._condition(arguments["condition"], "condition")
        among = arguments.get("among")
        if among is not None:
            among, more = self._condition(among, "among condition")
            columns += [column for column in more if column not in columns]
        by_column, labels = (self._by(arguments["by"])
                             if arguments.get("by") is not None else (None, {}))
        data = self._loader()
        values = {column.name if column.kind != "gld" else "gld:" + column.name:
                  self._raw(column, data) for column in columns}
        by_raw = self._raw(by_column, data) if by_column is not None else None
        lengths = dict(values)
        if by_raw is not None:
            lengths["by"] = by_raw
        rows = self._same_length(lengths)
        before = {column.name: values[column.name] for column in columns
                  if column.kind != "gld"}
        approved = {column.name: values["gld:" + column.name] for column in columns
                    if column.kind == "gld"}
        conditions = {"scope": condition}
        if among is not None:
            conditions["among"] = among
        states = _distinct_states(conditions, before, approved)
        if states is None:
            return self._count_rows(arguments, condition, among, columns, by_column,
                                    labels, before, approved, by_raw, rows)
        answer: dict[str, Any] = {"rule": COUNT_RULE}
        import numpy  # noqa: PLC0415

        answer["all_rows"] = _count_lines(
            states, numpy.zeros(rows, dtype=numpy.intp), 1)[0]
        if by_column is not None:
            group_of_row, codes = code_groups(by_raw, self.crosstab._code)
            if len(codes) > MAX_BY_GROUPS:
                raise CheckRefused(f"{by_column.name} gives {len(codes)} groups. "
                                   f"The limit is {MAX_BY_GROUPS}.")
            lines = _count_lines(states, group_of_row, len(codes))
            answer["by"] = by_column.reference
            answer["groups"] = [
                {"code": codes[number],
                 "label": "missing" if codes[number] is None
                 else labels.get(codes[number], ""),
                 **lines[number]}
                for number in sorted(range(len(codes)),
                                     key=lambda item: _code_order(codes[item]))]
        key = (COUNT_TOOL, _canonical(dict(arguments)),
               self._key([*columns, *([by_column] if by_column else [])]))
        return answer, key

    def _count_rows(self, arguments: Mapping[str, Any], condition: Any, among: Any,
                    columns: Sequence[Column], by_column: Column | None,
                    labels: Mapping[Any, str], before: Mapping[str, Any],
                    approved: Mapping[str, Any], by_raw: Any, rows: int
                    ) -> tuple[dict[str, Any], tuple]:
        """count_where with one test of the condition on each row. A column
        whose values cannot be dict keys takes this way."""
        before = {name: list(column) for name, column in before.items()}
        approved = {name: list(column) for name, column in approved.items()}
        by_values = None
        if by_raw is not None:
            by_values = [self.crosstab._code(value) for value in by_raw]
        proposal = {"sources": [{"id": name, "kind": "raw_answer",
                                 "missing_codes": []} for name in before]}
        import proposal_executor  # noqa: PLC0415

        scope = proposal_executor._Interpreter(proposal, before, approved)
        strict = _strict_class()(proposal, before, approved)
        readings = {"scope": [scope.condition(condition, row) for row in range(rows)],
                    "strict": [strict.condition(condition, row) for row in range(rows)]}
        if among is not None:
            readings["among"] = [scope.condition(among, row) for row in range(rows)]
            readings["among_strict"] = [strict.condition(among, row)
                                        for row in range(rows)]
        answer: dict[str, Any] = {"rule": COUNT_RULE,
                                  "all_rows": _count_line(range(rows), readings)}
        if by_column is not None:
            groups: dict[Any, list[int]] = {}
            for row, code in enumerate(by_values):
                groups.setdefault(code, []).append(row)
            if len(groups) > MAX_BY_GROUPS:
                raise CheckRefused(f"{by_column.name} gives {len(groups)} groups. "
                                   f"The limit is {MAX_BY_GROUPS}.")
            answer["by"] = by_column.reference
            answer["groups"] = [
                {"code": code,
                 "label": "missing" if code is None else labels.get(code, ""),
                 **_count_line(groups[code], readings)}
                for code in sorted(groups, key=_code_order)]
        key = (COUNT_TOOL, _canonical(dict(arguments)),
               self._key([*columns, *([by_column] if by_column else [])]))
        return answer, key

    # -- household_check --------------------------------------------------

    def household(self, arguments: Any) -> tuple[dict[str, Any], tuple]:
        if not isinstance(arguments, Mapping) \
                or arguments.get("kind") not in HOUSEHOLD_KINDS:
            raise CheckRefused("Give kind constant, size or composition.")
        kind = arguments["kind"]
        allowed = {"constant": {"kind", "column"}, "size": {"kind"},
                   "composition": {"kind", "relation", "codes", "age"}}[kind]
        extra = sorted(str(key) for key in set(arguments) - allowed
                       if str(key) in _PATH_WORDS)
        if set(arguments) - allowed:
            raise CheckRefused(f"kind {kind} takes "
                               + _names_text(sorted(allowed - {"kind"}) or ["nothing else"])
                               + (f", not {_names_text(extra)}" if extra else "")
                               + ".")
        columns: list[Column] = []
        if kind == "constant":
            if arguments.get("column") is None:
                raise CheckRefused("kind constant needs the column to check.")
            columns.append(self.column(arguments["column"], label="column"))
        elif kind == "composition":
            relation, codes = self._relation(arguments)
            age = self._age(arguments.get("age"))
            columns += [relation, age]
        data = self._loader()
        key_text, key_columns, key_names = self._household_key(data)
        values = {"key " + str(index): list(part)
                  for index, part in enumerate(key_columns)}
        for column in columns:
            values[column.kind + ":" + column.name] = self._values(column, data)
        rows = self._same_length(values)
        households, without = _households(key_columns, rows)
        answer: dict[str, Any] = {"kind": kind, "key": key_text,
                                  "households": len(households),
                                  "people": sum(len(members) for members in
                                                households.values()),
                                  "rows_without_key": without}
        if kind == "size":
            answer.update(_sizes(households))
            answer["rule"] = SIZE_RULE
        elif kind == "constant":
            column = columns[0]
            answer["column"] = column.reference
            answer.update(_constant(households,
                                    values[column.kind + ":" + column.name]))
            answer["rule"] = CONSTANT_RULE
        else:
            relation, age = columns
            ages = _section_session().ColumnSummary._numbers(
                age.name, values[age.kind + ":" + age.name])
            answer.update(relation=relation.reference, age=age.reference,
                          codes={role: list(codes[role]) for role in ROLES
                                 if role in codes})
            answer.update(_composition(
                households, values[relation.kind + ":" + relation.name], ages,
                codes))
            answer["rule"] = COMPOSITION_RULE
        key = (HOUSEHOLD_TOOL, _canonical(dict(arguments)), tuple(key_names),
               self._key(columns))
        return answer, key

    def _household_key(self, data: Callable[[], Mapping[str, Any]]
                       ) -> tuple[str, list[Sequence[Any]], list[str]]:
        """The key of the households: the approved hhid, else the household
        parts of the prep key (code_built.key_plan). The text names the
        key; the values stay here.

        CHANGED (2026-11-04, rotation panel): in a rotation panel hhid has no
        time part, so the tool groups by the approved hhid and the time
        parts of the plan (constructions.household_period_key), as hsize
        counts the households. With no approved hhid, it groups by the
        household parts and the time parts of the plan."""
        store = self.store()
        found = run_of(self.output_root)
        import code_built  # noqa: PLC0415 - it imports section_session
        import constructions  # noqa: PLC0415
        import rotation_panel  # noqa: PLC0415
        import run_common  # noqa: PLC0415

        if store is not None and "hhid" in store:
            revision = self._revision("hhid")
            # The time parts come from the record of the run, so the approved
            # hhid still needs no prep file.
            period = rotation_panel.household_period(
                rotation_panel.read_record(found.survey)) if found is not None else ()
            times = [column for column, _width in period]
            if period and all(column in data() for column in times):
                return (f"the approved hhid and {_names_text(times)}",
                        [constructions.household_period_key(
                            self._approved("hhid"), data(), period)],
                        [f"hhid@{revision}", *times])
            return "the approved hhid", [self._approved("hhid")], \
                [f"hhid@{revision}"]
        if found is None:
            raise CheckRefused(KEY_UNKNOWN.format(
                reason="this session knows no prep key"))
        try:
            types = run_common._column_types(self.shared)
        except run_common.RunError:
            types = {}
        plan = code_built.survey_key_plan(found.survey, data(), types)
        if isinstance(plan, str):
            raise CheckRefused(KEY_UNKNOWN.format(reason=plan))
        # CHANGED (2026-11-04, check round 1 of the build): a key with no
        # household part (hhid has its own card) gives no household key
        # before hhid is approved. The time parts alone are no household.
        if not plan.has_household:
            raise CheckRefused(KEY_UNKNOWN.format(
                reason="prep found no household part in the confirmed key"))
        times = [column for column, _width in plan.household_period]
        names = [*plan.household_keys, *times]
        return (f"the prep key ({_names_text(names)})",
                [list(data()[name]) for name in names], names)

    def _relation(self, arguments: Mapping[str, Any]
                  ) -> tuple[Column, dict[str, tuple[Any, ...]]]:
        """The relation column and the codes of each role."""
        reference = arguments.get("relation")
        if reference is None:
            if "relationharm" not in self.approved_names():
                raise CheckRefused(
                    "Name the relation column: relationharm has no approved "
                    "result in this run. Give relationcs or the source column, "
                    "with the codes of each role.")
            reference = {"gld_variable": "relationharm"}
        relation = self.column(reference, label="relation")
        if relation.blank_only:
            raise CheckRefused(f"{relation.name} is refused as relation: it holds "
                               "text whose values the profile withholds.")
        codes = arguments.get("codes")
        if relation.kind == "gld" and relation.name == "relationharm":
            if codes is not None:
                raise CheckRefused("relationharm has the GLD codes 1 head, 2 "
                                   "spouse, 3 children and 4 parents. Leave "
                                   "out codes.")
            return relation, dict(RELATIONHARM_CODES)
        if not isinstance(codes, Mapping) or not codes \
                or set(codes) - set(ROLES) or "head" not in codes:
            raise CheckRefused(f"Give the codes of {relation.name} for head, and "
                               "for spouse, child and parent when it has them.")
        enumerated = None
        if relation.kind == "source":
            profile = self.profiles._categories.get(relation.name)
            if isinstance(profile, Mapping) and profile.get("status") == "enumerated":
                enumerated = {_part(code) for code in self.crosstab.labels(relation.name)}
        elif relation.kind == "temporary":
            enumerated = {_part(code) for code in
                          self.crosstab.temporary[relation.name].labels}
        held: dict[str, tuple[Any, ...]] = {}
        seen: set[tuple] = set()
        for role in ROLES:
            if role not in codes:
                continue
            listed = codes[role]
            if not isinstance(listed, list) or not 1 <= len(listed) <= MAX_ROLE_CODES \
                    or any(isinstance(code, bool) or not isinstance(code, (int, float, str))
                           or (isinstance(code, float) and not math.isfinite(code))
                           for code in listed):
                raise CheckRefused(f"Give 1 to {MAX_ROLE_CODES} codes of {role}, "
                                   "each a number or a text.")
            for code in listed:
                if enumerated is not None and _part(code) not in enumerated:
                    raise CheckRefused(f"{relation.name} has no code {str(code)[:40]}.")
                if _part(code) in seen:
                    raise CheckRefused(f"The code {str(code)[:40]} is in two roles.")
                seen.add(_part(code))
            held[role] = tuple(listed)
        return relation, held

    def _age(self, reference: Any) -> Column:
        if reference is None:
            if "age" not in self.approved_names():
                raise CheckRefused("Name the age column: age has no approved "
                                   "result in this run.")
            reference = {"gld_variable": "age"}
        age = self.column(reference, label="age")
        if age.blank_only:
            raise CheckRefused(f"{age.name} is refused as age: it holds text.")
        return age


# ---------------------------------------------------------------------------
# the counts
# ---------------------------------------------------------------------------


def _code_order(code: Any) -> tuple:
    """Numbers first, then texts, then the missing group (summarize_by)."""
    if code is None:
        return (1, 0, 0.0, "")
    if isinstance(code, (int, float)):
        return (0, 0, float(code), "")
    return (0, 1, 0.0, str(code))


def _count_line(indices: Any, readings: Mapping[str, list[Any]]) -> dict[str, Any]:
    """The counts of one line: all rows, or one group of "by"."""
    rows = list(indices)
    scope, strict = readings["scope"], readings["strict"]
    count = sum(1 for row in rows if scope[row] is True)
    line: dict[str, Any] = {
        "rows": len(rows), "count": count, "percent": _percent(count, len(rows)),
        "unknown": sum(1 for row in rows if strict[row] is None)}
    held = sum(1 for row in rows if scope[row] is True and strict[row] is None)
    if held:
        line["unknown_in_count"] = held
    if "among" in readings:
        among = [row for row in rows if readings["among"][row] is True]
        meet = sum(1 for row in among if scope[row] is True)
        line["among"] = {
            "rows": len(among),
            "unknown_rows": sum(1 for row in rows
                                if readings["among_strict"][row] is None),
            "count": meet, "percent": _percent(meet, len(among)),
            "unknown": sum(1 for row in among if strict[row] is None)}
    return line


# The three states of a condition in a numpy column: true, false, unknown.
_TRUE, _FALSE, _OPEN = 1, 0, -1


class _RowLoop(Exception):
    """The distinct values cannot carry this condition: the caller keeps
    its loop over the rows."""


def _distinct_states(conditions: Mapping[str, Any], before: Mapping[str, Any],
                     approved: Mapping[str, Any]) -> dict[str, Any] | None:
    """The scope reading and the strict reading of each condition, as numpy
    columns of _TRUE, _FALSE and _OPEN, or None for the loop over the rows.

    Each test runs in the interpreter of a scope (and in the strict
    interpreter) one time for each distinct value of its column, or for
    each distinct pair of values of a test of two columns. The tests then
    join with all, any and not in numpy, as the interpreter joins them on
    one row. The keys of the answer are the keys of ``conditions`` and the
    same keys with "_strict"."""
    import numpy  # noqa: PLC0415
    import proposal_executor  # noqa: PLC0415

    distinct: dict[tuple[str, str], tuple | None] = {}
    tested: dict[int, tuple[Any, Any]] = {}

    def column_of(reference: Mapping[str, Any]) -> tuple[str, str]:
        if "gld_variable" in reference:
            return ("gld", reference["gld_variable"])
        return ("source", reference["source_id"])

    def factor(key: tuple[str, str]) -> tuple:
        if key not in distinct:
            values = approved[key[1]] if key[0] == "gld" else before[key[1]]
            distinct[key] = distinct_rows(values)
        if distinct[key] is None:
            raise _RowLoop
        return distinct[key]

    def leaf(test: Mapping[str, Any]) -> tuple[Any, Any]:
        if id(test) in tested:
            return tested[id(test)]
        keys = list(dict.fromkeys(column_of(reference) for reference in _inputs(test)))
        if not keys or len(keys) > 2:
            raise _RowLoop
        if len(keys) == 1:
            inverse, first, rows = factor(keys[0])
            picks = {keys[0]: [rows[row] for row in first]}
            size = len(first)
        else:
            left, right = factor(keys[0]), factor(keys[1])
            pairs = left[0].astype(numpy.int64) * max(len(right[1]), 1) + right[0]
            _found, first, inverse = numpy.unique(pairs, return_index=True,
                                                  return_inverse=True)
            inverse = inverse.reshape(-1)
            picks = {key: [found[2][row] for row in first.tolist()]
                     for key, found in zip(keys, (left, right))}
            size = len(first)
        small_before = {name: picks[(kind, name)] for kind, name in picks
                        if kind == "source"}
        small_approved = {name: picks[(kind, name)] for kind, name in picks
                          if kind == "gld"}
        proposal = {"sources": [{"id": name, "kind": "raw_answer",
                                 "missing_codes": []} for name in small_before]}
        readers = (proposal_executor._Interpreter(proposal, small_before, small_approved),
                   _strict_class()(proposal, small_before, small_approved))
        found = []
        for reader in readers:
            states = numpy.empty(size, dtype=numpy.int8)
            for number in range(size):
                state = reader.condition(test, number)
                if state is True:
                    states[number] = _TRUE
                elif state is False:
                    states[number] = _FALSE
                elif state is None:
                    states[number] = _OPEN
                else:
                    raise _RowLoop
            found.append(states[inverse])
        tested[id(test)] = (found[0], found[1])
        return tested[id(test)]

    def join(node: Any, strict: bool) -> Any:
        if not isinstance(node, Mapping) or node.get("always") is True \
                or node.get("unresolved") is True:
            raise _RowLoop
        for key in ("all", "any"):
            if key in node:
                parts = [join(child, strict) for child in node[key]]
                if not parts:
                    raise _RowLoop
                if key == "all":
                    decided = numpy.logical_or.reduce([part == _FALSE for part in parts])
                    result = numpy.full(len(parts[0]), _TRUE, dtype=numpy.int8)
                else:
                    decided = numpy.logical_or.reduce([part == _TRUE for part in parts])
                    result = numpy.full(len(parts[0]), _FALSE, dtype=numpy.int8)
                result[numpy.logical_or.reduce([part == _OPEN for part in parts])] = _OPEN
                result[decided] = _FALSE if key == "all" else _TRUE
                return result
        if "not" in node:
            part = join(node["not"], strict)
            return numpy.where(part == _OPEN, _OPEN, 1 - part).astype(numpy.int8)
        if "operator" not in node:
            raise _RowLoop
        return leaf(node)[1 if strict else 0]

    try:
        answer = {}
        for name, condition in conditions.items():
            answer[name] = join(condition, False)
            answer[name + "_strict"] = join(condition, True)
    except _RowLoop:
        return None
    return answer


def _count_lines(states: Mapping[str, Any], group_of_row: Any,
                 size: int) -> list[dict[str, Any]]:
    """The count line of each group (_count_line), from the numpy states of
    _distinct_states and the group number of each row."""
    import numpy  # noqa: PLC0415

    def tally(flags: Any) -> list[int]:
        return numpy.bincount(group_of_row[flags], minlength=size).tolist()

    rows = numpy.bincount(group_of_row, minlength=size).tolist()
    meets = states["scope"] == _TRUE
    unknown = states["scope_strict"] == _OPEN
    count, open_rows, held = tally(meets), tally(unknown), tally(meets & unknown)
    if "among" in states:
        among = states["among"] == _TRUE
        among_rows, among_open = tally(among), tally(states["among_strict"] == _OPEN)
        among_meet, among_unknown = tally(among & meets), tally(among & unknown)
    lines = []
    for number in range(size):
        line: dict[str, Any] = {
            "rows": rows[number], "count": count[number],
            "percent": _percent(count[number], rows[number]),
            "unknown": open_rows[number]}
        if held[number]:
            line["unknown_in_count"] = held[number]
        if "among" in states:
            line["among"] = {
                "rows": among_rows[number], "unknown_rows": among_open[number],
                "count": among_meet[number],
                "percent": _percent(among_meet[number], among_rows[number]),
                "unknown": among_unknown[number]}
        lines.append(line)
    return lines


def _households(key_columns: Sequence[Sequence[Any]], rows: int
                ) -> tuple[dict[tuple, list[int]], int]:
    """The rows of each household, and the rows with a blank key part. A
    row joins a household as in the household fill: no key part is blank
    (checker_layer.stata_missing)."""
    households: dict[tuple, list[int]] = {}
    without = 0
    for row in range(rows):
        parts = [column[row] for column in key_columns]
        if any(_stata_missing(part) for part in parts):
            without += 1
            continue
        households.setdefault(tuple(_part(part) for part in parts), []).append(row)
    return households, without


def _sizes(households: Mapping[tuple, list[int]]) -> dict[str, Any]:
    """The households by size, the mean, the median and the largest."""
    sizes = sorted(len(members) for members in households.values())
    counted = Counter(sizes)
    result: dict[str, Any] = {"sizes": [{"size": size, "households": counted[size]}
                                        for size in sorted(counted)]}
    if sizes:
        session = _section_session()
        result.update(mean=session._summary_number(sum(sizes) / len(sizes)),
                      median=session._summary_number(
                          session.summary_percentile(sizes, 50)),
                      largest=sizes[-1])
    return result


def _constant(households: Mapping[tuple, list[int]],
              values: Sequence[Any]) -> dict[str, Any]:
    """The households where the column differs among the members."""
    patterns: Counter = Counter()
    differ_people = blank_households = blank_people = all_blank = 0
    for members in households.values():
        found: set[tuple] = set()
        blanks = 0
        for row in members:
            if _stata_missing(values[row]):
                blanks += 1
            else:
                found.add(_part(values[row]))
        if len(found) >= 2:
            patterns[len(found)] += 1
            differ_people += len(members)
        elif found and blanks:
            blank_households += 1
            blank_people += blanks
        elif not found:
            all_blank += 1
    return {"differ": {"households": sum(patterns.values()), "people": differ_people,
                       "patterns": [{"values": count, "households": patterns[count]}
                                    for count in sorted(patterns)]},
            "one_value_and_blanks": {"households": blank_households,
                                     "blank_people": blank_people},
            "all_blank_households": all_blank}


def _composition(households: Mapping[tuple, list[int]], relation: Sequence[Any],
                 ages: Sequence[float | None],
                 codes: Mapping[str, tuple[Any, ...]]) -> dict[str, Any]:
    """The households that break a rule of the heads, spouses, children
    and parents. Counts of households only."""
    parts = {role: {_part(code) for code in codes[role]} for role in codes}

    def role_of(row: int) -> str | None:
        value = relation[row]
        if _stata_missing(value):
            return None
        part = _part(value)
        return next((role for role, held in parts.items() if part in held), "other")

    checks = {"no_head": 0, "two_or_more_heads": 0, "head_younger_than_15": 0,
              "head_age_missing": 0}
    if "spouse" in parts:
        checks["spouse_younger_than_12"] = 0
    if "child" in parts:
        checks["child_older_than_head"] = 0
    if "parent" in parts:
        checks["parent_younger_than_head"] = 0
    no_relation = 0
    for members in households.values():
        roles = {row: role_of(row) for row in members}
        if all(role is None for role in roles.values()):
            no_relation += 1
            continue
        heads = [row for row, role in roles.items() if role == "head"]
        if not heads:
            checks["no_head"] += 1
        if len(heads) >= 2:
            checks["two_or_more_heads"] += 1
        if any(ages[row] is not None and ages[row] < 15 for row in heads):
            checks["head_younger_than_15"] += 1
        if "spouse" in parts and any(
                role == "spouse" and ages[row] is not None and ages[row] < 12
                for row, role in roles.items()):
            checks["spouse_younger_than_12"] += 1
        if len(heads) != 1:
            continue
        head_age = ages[heads[0]]
        if head_age is None:
            checks["head_age_missing"] += 1
            continue
        if "child" in parts and any(
                role == "child" and ages[row] is not None and ages[row] > head_age
                for row, role in roles.items()):
            checks["child_older_than_head"] += 1
        if "parent" in parts and any(
                role == "parent" and ages[row] is not None and ages[row] < head_age
                for row, role in roles.items()):
            checks["parent_younger_than_head"] += 1
    result: dict[str, Any] = {"no_relation_value": no_relation, "checks": checks}
    missing = [role for role in ROLES[1:] if role not in parts]
    if missing:
        result["not_checked"] = (f"no codes for {_names_text(missing)}, so the "
                                 "checks of these roles did not run")
    return result


# ---------------------------------------------------------------------------
# the schemas
# ---------------------------------------------------------------------------

_REFERENCE_SCHEMA = {
    "type": "object",
    "properties": {"source_id": {"type": "string"},
                   "gld_variable": {"type": "string"}},
    "additionalProperties": False,
    "description": ('{"source_id": an assembled column or tmp_<name>} or '
                    '{"gld_variable": an approved GLD result of this run}'),
}


def count_schema(names: Sequence[str]) -> dict[str, Any]:
    """The schema of count_where. The gateway gets the condition as an open
    object; the tool checks it against condition_schema()."""
    del names  # an input names any column; the tool checks each name
    return {
        "name": COUNT_TOOL,
        "description": (
            "Count the rows that meet a condition, written in the condition "
            "language of a scope (the 'when' of a route). An input is "
            '{"source_id": <assembled column or tmp_<name>>} or '
            '{"gld_variable": <approved GLD result of this run>}. A test is '
            '{"input": ..., "operator": eq|ne|lt|le|gt|ge|in|not_in, '
            '"value": ...} or {"left": ..., "operator": ..., "right": ...}; '
            'join tests with {"all": [...]}, {"any": [...]} and {"not": ...}. '
            "eq null tests a blank. Example, the employed with no industry: "
            '{"all": [{"input": {"gld_variable": "lstatus"}, "operator": '
            '"eq", "value": 1}, {"input": {"gld_variable": "industrycat10"}, '
            '"operator": "eq", "value": null}]} with among {"input": '
            '{"gld_variable": "lstatus"}, "operator": "eq", "value": 1}. The '
            "answer gives the count, its percent of all rows and of the among "
            "rows, the unknown rows (a blank in a tested column leaves the "
            "condition open), and with 'by' (one categorical column) the same "
            "for each group. Counts only, never a row. Row keys and "
            "identifiers are refused; a text column whose values the profile "
            "withholds can be tested for a blank only."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "condition": {"type": "object",
                              "description": "The condition of the rows to count."},
                "among": {"type": "object",
                          "description": "Optional: the condition of the rows "
                                         "that the percent of among divides by."},
                "by": _REFERENCE_SCHEMA,
            },
            "required": ["condition"],
            "additionalProperties": False,
        },
    }


def household_schema() -> dict[str, Any]:
    """The schema of household_check."""
    codes = {"type": "array", "minItems": 1, "maxItems": MAX_ROLE_CODES,
             "items": {"type": ["number", "string"]}}
    return {
        "name": HOUSEHOLD_TOOL,
        "description": (
            "Check the households, with the approved hhid, or with the prep "
            "key when hhid is not approved yet. In a rotation panel, the "
            "tool adds the time part, so each household counts in each "
            "period. kind 'constant': the "
            "households where 'column' differs among the members (for "
            "example urban, subnatid1, a household weight, int_month or "
            "wave): the households and the people, and how many households "
            "have 2, 3, ... values. kind 'size': the households by size, the "
            "mean, the median and the largest. kind 'composition': with "
            "'relation' (by default the approved relationharm; for relationcs "
            "or a source column give 'codes', the codes of head, spouse, "
            "child and parent) and 'age' (by default the approved age): the "
            "households with no head, with two or more heads, a spouse "
            "younger than 12, a child older than the head, a parent younger "
            "than the head, and a head younger than 15. An input is "
            '{"source_id": ...} or {"gld_variable": ...}. Counts only, never '
            "a household id."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": list(HOUSEHOLD_KINDS)},
                "column": _REFERENCE_SCHEMA,
                "relation": _REFERENCE_SCHEMA,
                "age": _REFERENCE_SCHEMA,
                "codes": {"type": "object",
                          "properties": {role: codes for role in ROLES},
                          "additionalProperties": False},
            },
            "required": ["kind"],
            "additionalProperties": False,
        },
    }


__all__ = [
    "COUNT_TOOL", "HOUSEHOLD_TOOL", "TOOLS", "CheckRefused", "DataChecks",
    "RunBinding", "bind_run", "clear", "condition_schema", "count_schema",
    "household_schema", "run_of",
]
