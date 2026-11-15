"""The operation arithmetic: a formula of number columns (2026-10-08).

Owner, 2026-10-08: "We should expouse artihmetic operations for the
variables involving numbers, like wage, like unempldur_l, whours. etc...",
and "we need to be able to combine months and years ... Then we need to be
able to convert this". The owner's answers: the ten node forms ("Ten
parts"), a blank rule for each column with a declared missing code that
always gives a blank ("Per column, codes blank"), the four variables
whours, unempldur_l, unempldur_u and wage_no_compen, and the same formula for
both bounds of one exact duration. Later changes added active weights and
made arithmetic a shared capability of every numeric output, including
numeric category codes. The original six-variable examples below remain
regressions for their units and missing rules; test_arithmetic_shared covers
the broader capability. Deferred variables remain outside the operation.

Each rule is tested in both directions. Every attempt goes through the real
executor, the real runtime with the checker and the real persistence step:
no model call and no network call. Every survey, column, code and value in
here is invented. The parity cases of ARITHMETIC_CASES run in Stata in
tests/test_construction_stata_parity.py, and the storage types in
tests/test_arithmetic_stata_parity.py.
"""
from __future__ import annotations

import copy
from itertools import product
import json
import math
from pathlib import Path
import random
import re
import socket
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import Draft7Validator, ValidationError  # noqa: E402

import checker_layer as checks  # noqa: E402
import constructions  # noqa: E402
import number_route_fixtures as nf  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport as transport  # noqa: E402
import route_chain  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import section_session  # noqa: E402
import template_adapter as adapter  # noqa: E402
import test_number_routes as number_tests  # noqa: E402
from test_constructions import context, mapping  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402
from test_template_adapter import output_schema, render  # noqa: E402

NAN = float("nan")
ARITHMETIC_VARIABLES = ("whours", "unempldur_l", "unempldur_u", "wage_no_compen",
                        "weight", "weight_q")
ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
_HELD_CONNECT = None


def setUpModule() -> None:
    global _HELD_CONNECT
    _HELD_CONNECT = socket.socket.connect

    def no_network(*_args, **_kwargs):
        raise AssertionError("a test of the arithmetic operation opened a network socket")

    socket.socket.connect = no_network


def tearDownModule() -> None:
    socket.socket.connect = _HELD_CONNECT


def col(name, unit="units", rule="blank"):
    return {"source_id": name, "unit": unit, "if_blank": rule}


def num(value):
    return {"number": value}


def names_of(formula):
    """The source_id of every node, in tree order. A broken node of a test
    of the schema has none."""
    found, stack = [], [formula]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            if isinstance(node.get("source_id"), str):
                found.append(node["source_id"])
            stack.extend(reversed(list(node.values())))
        elif isinstance(node, list):
            stack.extend(reversed(node))
    return list(dict.fromkeys(found))


def arithmetic_proposal(variable, formula, missing=None, kinds=None):
    """An invented proposal of the operation arithmetic. ``missing`` gives
    the declared missing codes of a column, ``kinds`` its source kind."""
    proposal = base(variable)
    proposal["sources"] = [source(name, (kinds or {}).get(name, "raw_answer"))
                           for name in names_of(formula)]
    for item in proposal["sources"]:
        item["missing_codes"] = list((missing or {}).get(item["id"], []))
    if variable == "wage_no_compen":
        proposal["domain"] = nf.wage_domain(tuple(names_of(formula)))
    proposal["construction"] = {
        "strategy": "calculation_or_derivation", "operation": "arithmetic",
        "formula": copy.deepcopy(formula), "evidence_refs": ["e1"],
        "explanation": "An invented formula of the test."}
    return proposal


# The invented formulas of the named cases (arithmetic-SPEC.md section 0).
DURATION = {"add": [{"multiply": [num(12), col("s5q2", "years", "zero")]},
                    col("s5q3", "months", "zero")]}
HOURS = {"multiply": [col("h1", "hours per day"), col("h2", "days per week")]}
DAYS = {"add": [col(f"d{day}", "hours that day", "zero") for day in range(1, 8)]}
THOUSANDS = {"multiply": [col("w1", "thousands"), num(1000)]}
ALLOWANCE = {"add": [col("wf", "cash"), col("al", "cash allowance", "zero")]}
NET = {"subtract": [col("rev", "cash"),
                    {"add": [col("c1", "cash", "zero"), col("c2", "cash", "zero")]}]}
WEEKS = {"divide": [{"multiply": [col("wk", "weeks"), num(12)]}, num(52)]}
# The four forms of the owner's "Ten parts" and the column divisor.
ROUNDED_WEEKS = {"round": WEEKS, "to": 1}
WHOLE_MONTHS = {"floor": {"divide": [col("wk", "weeks"), num(4.33)]}}
PER_HOUR = {"maximum": [{"divide": [col("amt", "cash"), col("hrs", "hours")]}, num(0)]}
SMALLER = {"minimum": [{"multiply": [col("h1", "hours per day"),
                                     col("h2", "days per week")]},
                       col("h3", "hours", "zero")]}
COLUMNS = {"s5q2": "numeric", "s5q3": "numeric", "h1": "numeric", "h2": "numeric",
           "h3": "numeric", "wk": "numeric", "amt": "numeric", "hrs": "numeric",
           "w1": "numeric", "wf": "numeric", "al": "numeric", "rev": "numeric",
           "c1": "numeric", "c2": "numeric", "x": "numeric", "y": "numeric",
           "z": "numeric", **{f"d{day}": "numeric" for day in range(1, 8)}}


def numeric(columns):
    return {name: "numeric" for name in columns}


def parity_case(name, variable, formula, columns, missing=None, status=None):
    """One case of the parity harness of test_construction_stata_parity:
    (name, proposal, columns, column types, display formats, approved
    columns). The approved lstatus holds the code of the universe of the
    variable, or ``status``."""
    rows = len(next(iter(columns.values())))
    code = 2 if variable.startswith("unempldur") else 1
    approved = {"lstatus": list(status) if status is not None else [code] * rows}
    return (name, lambda: arithmetic_proposal(variable, formula, missing), columns,
            numeric(columns), {}, approved)


def battery(rows=3000, seed=20261008):
    """3,000 invented random rows: blanks, the declared code 99, zeros of
    the divisor bd and negative values."""
    pick = random.Random(seed)

    def maybe(value, blank=0.1):
        return NAN if pick.random() < blank else value

    return {
        "bx": [maybe(round(pick.uniform(-500, 500), 2)) for _ in range(rows)],
        "bw": [maybe(pick.uniform(0, 60)) for _ in range(rows)],
        "bz": [99.0 if pick.random() < 0.05 else maybe(float(pick.randint(-50, 149)))
               for _ in range(rows)],
        "bv": [maybe(float(pick.randint(0, 999999))) for _ in range(rows)],
        "bd": [maybe(pick.choice([0.0, 0.0, 1.0, 2.5, -3.0, 7.0, 0.25])) for _ in range(rows)],
    }


BATTERY_SIX = {"divide": [{"subtract": [{"add": [{"multiply": [col("bx"), col("bw", "b", "zero")]},
                                                 col("bz", "c", "zero")]},
                                        col("bv", "d", "zero")]}, num(7)]}
BATTERY_TEN = {"round": {"maximum": [
    {"divide": [{"add": [{"multiply": [col("bx"), col("bw", "b", "zero")]},
                         col("bz", "c", "zero"),
                         {"multiply": [col("bv", "d", "zero"), num(-0.001)]}]},
                col("bd", "e")]},
    {"floor": {"minimum": [col("bx"), num(-50)]}}]}, "to": 0.25}
# A formula of 6 levels with a minimum or a maximum on each level, so the
# Stata form repeats each term in its guard.
NESTED = {"maximum": [{"minimum": [{"maximum": [{"minimum": [
    {"maximum": [col("x"), col("y", "u", "zero")]}, num(3)]}, col("z")]}, num(50)]},
    num(-2)]}

ARITHMETIC_CASES = [
    parity_case("A unempldur_l 12 x years + months", "unempldur_l", DURATION,
                {"s5q2": [1.0, 0.0, 2.0, NAN, NAN, 99.0, 99.0, 1.5, 40.0, -1.0, 99.0, 0.0],
                 "s5q3": [2.0, 5.0, NAN, 7.0, NAN, 3.0, 98.0, 0.0, 11.0, 2.0, NAN, 98.0]},
                {"s5q2": [99], "s5q3": [98]}, [2] * 9 + [1, 2, 2]),
    parity_case("B unempldur_u the same formula", "unempldur_u", DURATION,
                {"s5q2": [1.0, 0.0, 2.0, NAN, NAN, 99.0, 99.0, 1.5, 40.0, -1.0, 99.0, 0.0],
                 "s5q3": [2.0, 5.0, NAN, 7.0, NAN, 3.0, 98.0, 0.0, 11.0, 2.0, NAN, 98.0]},
                {"s5q2": [99], "s5q3": [98]}, [2] * 9 + [1, 2, 2]),
    parity_case("C unempldur_l weeks x 12 / 52", "unempldur_l", WEEKS,
                {"wk": [float(week) for week in range(0, 30)] + [NAN, 6.5, 999.0]},
                {"wk": [999]}),
    parity_case("D whours hours per day x days", "whours", HOURS,
                {"h1": [8.0, 7.5, NAN, 8.0, 24.0, 0.0, 99.0, 12.25, 16.0],
                 "h2": [5.0, 6.0, 5.0, NAN, 7.0, 5.0, 5.0, 6.5, 7.0]},
                {"h1": [99]}, [1, 1, 1, 1, 1, 1, 1, 2, 1]),
    parity_case("E whours seven days", "whours", DAYS,
                {f"d{day}": [8.0, NAN, 4.5, NAN, 0.0, 12.0] for day in range(1, 8)}),
    parity_case("F wage thousands x 1000", "wage_no_compen", THOUSANDS,
                {"w1": [1.5, 0.001, NAN, 2147.483, 0.0, -3.0]}),
    parity_case("G wage cash + allowance", "wage_no_compen", ALLOWANCE,
                {"wf": [100.0, 99.9, NAN, 1234.56, 0.1, 50.0],
                 "al": [NAN, 25.0, 10.0, -9.0, 0.2, 0.0]}, {"al": [-9]}),
    parity_case("H wage revenue - (cost 1 + cost 2)", "wage_no_compen", NET,
                {"rev": [1000.0, 1000.0, NAN, 500.0, 0.1, 250.0, 1e9],
                 "c1": [200.0, NAN, 100.0, 600.0, 0.2, -9.0, 1e8],
                 "c2": [50.5, NAN, 10.0, NAN, NAN, 10.0, 999.0]}, {"c1": [-9], "c2": [999]}),
    # The limit with both signs. The first value is 0, because 2e30 + 1 is
    # 2e30 and the other direction would change nothing.
    parity_case("I the limit, both signs", "wage_no_compen",
                {"multiply": [col("x"), num(1e15), num(1e15)]},
                {"x": [0.0, 2.0, 1e278, -8e277, 9e277, -2e278, NAN]}),
    parity_case("J battery of six forms, 3,000 rows", "wage_no_compen", BATTERY_SIX,
                {name: values for name, values in battery().items() if name != "bd"},
                {"bz": [99]}),
    parity_case("K battery of the ten forms with a column divisor, 3,000 rows",
                "wage_no_compen", BATTERY_TEN, battery(seed=20261009), {"bz": [99]}),
    parity_case("L unempldur_l weeks to months rounded to 1", "unempldur_l",
                ROUNDED_WEEKS,
                {"wk": [float(week) for week in range(0, 30)] + [NAN, 6.5, 999.0, -4.0]},
                {"wk": [999]}),
    parity_case("M round halves to 1", "wage_no_compen", {"round": col("x"), "to": 1},
                {"x": [1.0, 2.5, -2.5, 0.49999999999999994, -0.5, 3.5, NAN,
                       1e15 + 0.5, -1e15 - 0.5, 4503599627370497.0]}),
    parity_case("N round to 0.5 and to 0.01", "whours",
                {"add": [{"round": col("x"), "to": 0.5},
                         {"round": col("y", "u", "zero"), "to": 0.01}]},
                {"x": [7.25, 7.75, -1.25, NAN, 0.1, 1234.5678, 8.0],
                 "y": [0.005, 1.234, 2.675, 3.0, NAN, 0.015, -0.005]}),
    parity_case("O unempldur_l whole months by floor", "unempldur_l", WHOLE_MONTHS,
                {"wk": [10.0, 0.0, -3.0, 4.33, 8.66, NAN, 999.0, 12.99, -0.5]},
                {"wk": [999]}),
    parity_case("P the larger of amount / hours and 0, with zero hours",
                "wage_no_compen", PER_HOUR,
                {"amt": [100.0, 50.0, -20.0, NAN, 30.0, 0.0, 7.0, 1e300],
                 "hrs": [5.0, 0.0, 4.0, 2.0, NAN, 0.0, -0.0, 1e-10]}),
    parity_case("Q the smaller of hours x days and a zero column", "whours", SMALLER,
                {"h1": [8.0, 8.0, NAN, 10.0, 6.0, 7.5],
                 "h2": [5.0, 5.0, 5.0, 7.0, NAN, 6.0],
                 "h3": [30.0, NAN, 20.0, 80.0, 10.0, -1.0]}),
    parity_case("R six levels of minimum and maximum", "whours", NESTED,
                {"x": [1.0, 10.0, -5.0, NAN, 100.0, 4.0],
                 "y": [2.0, NAN, -10.0, 7.0, 20.0, 4.0],
                 "z": [2.5, 9.0, 1.0, 1.0, 60.0, NAN]}),
    parity_case("S a division by a sum of columns, with zero rows", "wage_no_compen",
                {"divide": [{"add": [col("x"), col("y", "u", "zero")]},
                            {"subtract": [col("z"), num(2)]}]},
                {"x": [10.0, 4.0, -6.0, 3.0, 8.0],
                 "y": [2.0, NAN, 0.0, 1.0, 99.0],
                 "z": [5.0, 2.0, 2.0, NAN, 4.0]}, {"y": [99]}),
    *[parity_case(f"{variable} documented scale x 1000", variable,
                  {"multiply": [col("raw_weight", "thousands of people"), num(1000)]},
                  {"raw_weight": [1.25, 0.00125, NAN, -99.0, 0.0, 2.000125]},
                  {"raw_weight": [-99]})
      for variable in ("weight", "weight_q")],
]


# ---------------------------------------------------------------------------
# the registry, the policies and the contracts
# ---------------------------------------------------------------------------

def policies():
    return json.loads((catalog.ROOT / "schema-policies.json").read_text())


def contract(variable):
    return json.loads((catalog.ROOT / "contract schema"
                       / f"contract_{variable}.json").read_text())


class RegistryTests(unittest.TestCase):
    def test_shared_operation_keeps_registry_order_without_variable_allowlist(self):
        operation = catalog.OPERATIONS["arithmetic"]
        self.assertEqual((), operation.variables)
        self.assertEqual("calculation_or_derivation", operation.strategy)
        self.assertFalse(operation.code_only)
        self.assertEqual("arithmetic", list(catalog.OPERATIONS)[-1])
        held = policies()
        for variable in ARITHMETIC_VARIABLES:
            with self.subTest(variable=variable):
                registered = [name for name, item in catalog.OPERATIONS.items()
                              if catalog.operation_supports(name, variable)]
                self.assertEqual(registered, contract(variable)["x-gld"]["operations"])
                self.assertEqual(registered, catalog.policy_operations(variable, held[variable]))
        self.assertEqual(["band_midpoint", "arithmetic"],
                         catalog.policy_operations("wage_no_compen", held["wage_no_compen"]))

    def test_numeric_policy_needs_no_explicit_arithmetic_entry(self):
        held = policies()
        for variable in ("age", "firmsize_l"):
            with self.subTest(variable=variable):
                policy = {**held[variable], "operations": []}
                self.assertEqual(["arithmetic"], catalog.policy_operations(variable, policy))
        with self.assertRaisesRegex(ValueError, "not registered"):
            catalog.policy_operations("hhid", {**held["hhid"], "operations": ["arithmetic"]})

    def test_supported_variables_have_number_contract_values_with_no_labels(self):
        for variable in ARITHMETIC_VARIABLES:
            with self.subTest(variable=variable):
                value = contract(variable)["$defs"]["value"]
                self.assertIn(value.get("type"), ("number", "integer"))
                self.assertNotIn("enum", value)
                self.assertFalse(contract(variable)["x-gld"].get("value_labels"))

    def test_deferred_weight_has_no_arithmetic_capability(self):
        self.assertNotIn("weight_m", catalog.catalog_scopes()["active"])
        self.assertFalse(catalog.operation_supports("arithmetic", "weight_m"))

    def test_the_policies_hold_the_owner_rule(self):
        held = policies()
        for variable in ARITHMETIC_VARIABLES:
            with self.subTest(variable=variable):
                rule = next(item for item in held[variable]["requirements"]
                            if item["id"] == "arithmetic_formula")
                self.assertEqual("User decision", rule["source_heading"])
                self.assertIn("A declared missing code gives a blank result", rule["statement"])
                self.assertIn("arithmetic", held[variable]["strategy_notes"]
                              ["calculation_or_derivation"])
        self.assertIn("unitwage gives that period", next(
            item["statement"] for item in held["wage_no_compen"]["requirements"]
            if item["id"] == "arithmetic_formula"))
        self.assertNotIn("unitwage", next(
            item["statement"] for item in held["whours"]["requirements"]
            if item["id"] == "arithmetic_formula"))

    def test_the_card_record_keys_are_the_constructions_keys(self):
        self.assertEqual((*constructions.ARITHMETIC_BLANKS, constructions.TEMPLATE_LINE),
                         review._ARITHMETIC_BLANKS)
        self.assertEqual(constructions.COUNTED_AS_ZERO, review._COUNTED_AS_ZERO)


# ---------------------------------------------------------------------------
# the output schema and the code rules
# ---------------------------------------------------------------------------

ONE_OF_EACH = {
    "column": {"add": [col("x"), num(1)]},
    "number": {"multiply": [col("x"), num(-2.5)]},
    "add": {"add": [col("x"), col("y"), num(3)]},
    "subtract": {"subtract": [col("x"), col("y")]},
    "multiply": {"multiply": [col("x"), col("y"), num(2)]},
    "divide": {"divide": [col("x"), col("y")]},
    "minimum": {"minimum": [col("x"), col("y"), num(168)]},
    "maximum": {"maximum": [col("x"), num(0)]},
    "round": {"round": col("x"), "to": 0.5},
    "floor": {"floor": col("x")},
}


def construction_errors(variable, formula):
    """The schema errors of an arithmetic construction in the output schema
    of the variable."""
    proposal = arithmetic_proposal(variable, formula)
    return list(Draft7Validator(output_schema(variable)).iter_errors(proposal))


def chain(levels):
    """A formula of ``levels`` levels: add of add of ... of two columns."""
    node = {"add": [col("x"), col("y")]}
    for _ in range(levels - 1):
        node = {"add": [node, num(1)]}
    return node


def many(nodes):
    """A formula of ``nodes`` nodes in 3 levels: an add of three adds of
    columns (each at most 8 terms)."""
    left = nodes - 4
    sizes = [left // 3 + (1 if index < left % 3 else 0) for index in range(3)]
    return {"add": [{"add": [col(f"x{group}_{index}") for index in range(size)]}
                    for group, size in enumerate(sizes)]}


def node_count(formula):
    count, stack = 0, [formula]
    while stack:
        node = stack.pop()
        count += 1
        stack.extend(catalog.formula_terms(node))
    return count


class SchemaTests(unittest.TestCase):
    def test_each_form_validates_for_every_supported_variable(self):
        for variable in ARITHMETIC_VARIABLES:
            for form, formula in ONE_OF_EACH.items():
                with self.subTest(variable=variable, form=form):
                    self.assertEqual([], construction_errors(variable, formula))
                    proposal = arithmetic_proposal(variable, formula)
                    self.assertTrue(catalog.validate_proposal(proposal)["schema_valid"])

    def test_the_construction_fails_for_string_outputs(self):
        for variable in ("hhid", "pid", "industry_orig"):
            with self.subTest(variable=variable):
                with self.assertRaises(ValidationError):
                    catalog.validate_proposal(arithmetic_proposal(variable, HOURS))

    def test_arithmetic_variables_exclude_legacy_expression_but_age_keeps_it(self):
        def expression_shapes(variable):
            return [shape for shape in output_schema(variable)["properties"]
                    ["construction"]["oneOf"]
                    if "expression" in (shape.get("properties") or {})]

        for variable in ARITHMETIC_VARIABLES:
            with self.subTest(variable=variable):
                self.assertEqual([], expression_shapes(variable))
                self.assertIn("calculation_or_derivation",
                              contract(variable)["properties"]["construction"]
                              ["properties"]["strategy"]["enum"])
        self.assertEqual(1, len(expression_shapes("age")))
        # The other direction: an expression proposal of whours fails.
        proposal = base("whours")
        proposal["construction"] = {
            "strategy": "calculation_or_derivation",
            "expression": {"operator": "divide", "arguments": [
                {"input": {"source_id": "raw_value"}}, {"literal": 60}], "parameters": []},
            "input_units": [{"input": {"source_id": "raw_value"},
                             "unit_or_format": "minutes"}],
            "evidence_refs": ["e1"], "explanation": "Invented."}
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(proposal)

    def test_the_descriptions_name_the_ten_forms(self):
        schema = output_schema("whours")
        forms = schema["$defs"]["formula"]["oneOf"]
        self.assertEqual(10, len(forms))
        self.assertEqual(10, len(catalog.FORMULA_FORMS))
        words = [form["description"].split(":")[0] for form in forms]
        self.assertEqual(list(catalog.FORMULA_FORMS), words)
        shape = next(item for item in schema["properties"]["construction"]["oneOf"]
                     if (item.get("properties") or {}).get("operation") == {"const": "arithmetic"})
        self.assertTrue(shape["properties"]["formula"]["description"].startswith(
            "Ten node forms"))


class ShapeLimitTests(unittest.TestCase):
    def test_the_limits_pass(self):
        passing = {
            "subtract of 2": {"subtract": [col("x"), col("y")]},
            "add of 8": {"add": [col(f"x{index}") for index in range(8)]},
            "number of 1e15": {"multiply": [col("x"), num(1e15)]},
            "number of -1e15": {"multiply": [col("x"), num(-1e15)]},
            "round to 0.5": {"round": col("x"), "to": 0.5},
            "round to 1e15": {"round": col("x"), "to": 1e15},
            "minimum of 8": {"minimum": [col(f"x{index}") for index in range(8)]},
            "6 levels": chain(5),
            "24 nodes": many(24),
        }
        self.assertEqual(6, self.depth(chain(5)))
        self.assertEqual(24, node_count(many(24)))
        for name, formula in passing.items():
            with self.subTest(name=name):
                proposal = arithmetic_proposal("whours", formula)
                self.assertTrue(catalog.validate_proposal(proposal)["schema_valid"])

    @staticmethod
    def depth(formula):
        best, stack = 0, [(formula, 1)]
        while stack:
            node, level = stack.pop()
            best = max(best, level)
            stack.extend((child, level + 1) for child in catalog.formula_terms(node))
        return best

    def test_the_schema_refuses_a_form_outside_the_limits(self):
        refused = {
            "subtract of 3": {"subtract": [col("x"), col("y"), num(1)]},
            # CHANGED (2026-10-27, check audit): "add of 9" left this list,
            # because add has no cap of 8 terms now
            # (test_the_code_rules_accept_9_terms_7_levels_and_25_nodes).
            "divide of 3": {"divide": [col("x"), col("y"), num(2)]},
            "minimum of 1": {"minimum": [col("x")]},
            "number of 1e16": {"multiply": [col("x"), num(1e16)]},
            "a text number": {"add": [col("x"), {"number": "y * 2"}]},
            "a true number": {"add": [col("x"), {"number": True}]},
            "an eval key": {"eval": "x * y"},
            "round to 0": {"round": col("x"), "to": 0},
            "round to -1": {"round": col("x"), "to": -1},
            "round to 1e16": {"round": col("x"), "to": 1e16},
            "round with no step": {"round": col("x")},
            "the blank rule maybe": {"add": [col("x", "u", "maybe"), col("y")]},
            "a unit with a bracket": {"add": [col("x", "hours (main job)"), col("y")]},
            "a unit on two lines": {"add": [col("x", "hours\nper day"), col("y")]},
            "a column with an extra key": {"add": [{**col("x"), "label": "a"}, col("y")]},
        }
        for name, formula in refused.items():
            with self.subTest(name=name):
                with self.assertRaises(ValidationError):
                    catalog.validate_proposal(arithmetic_proposal("whours", formula))

    # CHANGED (2026-10-27, check audit): the caps of 6 levels, 24 nodes and 8
    # terms are gone. The test test_the_code_rules_refuse_7_levels_and_25_nodes
    # asserted the refusals "deeper than 6 levels" and "more than 24 nodes".
    # Owner, 2026-10-26: "Stop being so anal."
    def test_the_code_rules_accept_9_terms_7_levels_and_25_nodes(self):
        self.assertEqual(7, self.depth(chain(6)))
        self.assertEqual(25, node_count(many(25)))
        nine = {"add": [col(f"x{index}") for index in range(9)]}
        for name, formula in (("7 levels", chain(6)), ("25 nodes", many(25)),
                              ("9 terms", nine), ("40 terms", {"multiply": [
                                  col(f"x{index}") for index in range(40)]})):
            with self.subTest(name=name):
                result = catalog.validate_proposal(arithmetic_proposal("whours", formula))
                self.assertTrue(result["references_valid"])
        self.assertNotIn("deep", catalog.FORMULA_PROBLEMS)
        self.assertNotIn("nodes", catalog.FORMULA_PROBLEMS)

    def test_the_number_bound_and_the_zero_rules_stay(self):
        # Added (2026-10-27, check audit): the guards next to the caps hold.
        with self.assertRaises(ValidationError):
            catalog.validate_proposal(arithmetic_proposal(
                "whours", {"add": [col("x"), num(1e16)]}))
        for formula, message in (
                ({"multiply": [col("x"), num(0)]}, "has the number 0 as a term"),
                ({"divide": [col("x"), num(0)]}, "has the number 0 as its divisor")):
            with self.subTest(message=message):
                with self.assertRaisesRegex(catalog.ProposalReferenceError, message):
                    catalog.validate_proposal(arithmetic_proposal("whours", formula))


class _LineCompiler:
    """The three parts of the template compiler that the arithmetic line
    uses, for a test of the line alone."""

    def __init__(self, sources):
        self.sources = sources

    def source_kind(self, _name):
        return "numeric"

    def validate_literal(self, _name, _code):
        return None


# The tokens of a Stata expression of the render, for the cost of Stata.
_TOKEN = re.compile(r"(?P<function>[A-Za-z_]\w*)\(|(?P<name>[A-Za-z_]\w*)"
                    r"|(?P<number>\d+(?:\.\d*)?(?:[eE][-+]?\d+)?)|(?P<missing>\.)"
                    r"|(?P<operator>>=|!=|==|[-+*/|&!])|(?P<other>[(), ])")


def text_size(text):
    """(cost, distinct numbers) of one Stata expression, from its text, by
    the costs that Stata 19 MP showed (schema_catalog.STATA_EXPRESSION_COST).
    A second count from the text, so a change of the render that the size
    of schema_catalog does not follow fails the test."""
    cost, numbers, at = 0, set(), 0
    while at < len(text):
        match = _TOKEN.match(text, at)
        if match is None:
            raise AssertionError(f"An unknown token at {text[at:at + 20]!r}")
        at = match.end()
        group = match.lastgroup
        if group == "function":
            cost += {"floor": 1, "missing": 3}.get(match.group("function"), 2)
        elif group in ("name", "number", "missing"):
            cost += 2
            if group == "number":
                numbers.add(float(match.group("number")))
            if group == "missing":
                numbers.add(".")
        elif group == "operator":
            cost += 1
    return cost, len(numbers)


def nested_minimum(levels):
    """A minimum in a maximum in a minimum ..., ``levels`` deep, of two
    invented columns."""
    node = col("x")
    for level in range(levels):
        node = {("minimum" if level % 2 else "maximum"): [node, col("y")]}
    return node


class StataBoundTests(unittest.TestCase):
    """CHANGED (2026-10-27, check audit): the bounds of Stata on the line of
    one formula take the place of the invented caps of terms, levels and
    nodes. A check found that the caps also kept a nested minimum inside
    what Stata runs, so the bound stays as Stata itself sets it. The
    numbers come from tests on Stata 19.0 MP: an add of 800 columns runs,
    and an add of 801 columns gets r(130)."""

    SOURCES = {name: {"kind": "raw_answer"} for name in ("x", "y", "z")}

    def problem(self, formula, sources=None):
        return catalog.formula_problem(formula, sources or self.SOURCES)

    def test_a_formula_in_the_bounds_passes(self):
        passing = {
            "9 terms": {"add": [col(f"x{index}") for index in range(9)]},
            "40 terms": {"multiply": [col(f"x{index}") for index in range(40)]},
            "7 levels": chain(6),
            "40 levels of add": chain(40),
            "6 levels of minimum and maximum": nested_minimum(6),
            "an add of 800 columns": {"add": [col("x")] * 800},
            "a minimum of 250 terms": {"minimum": [col("x")] * 250},
            "300 distinct numbers": {"add": [col("x")] + [num(n + 1) for n in range(300)]},
        }
        for name, formula in passing.items():
            with self.subTest(name=name):
                result = catalog.validate_proposal(arithmetic_proposal("whours", formula))
                self.assertTrue(result["references_valid"])
        for count, cost in ((800, 2399), (801, 2402)):
            with self.subTest(columns=count):
                self.assertEqual(cost, catalog.formula_stata_size(
                    {"add": [col("x")] * count}, self.SOURCES)["cost"])

    def test_a_formula_over_the_bounds_is_refused_with_its_place(self):
        size = catalog.FORMULA_PROBLEMS["stata_size"]
        refused = {
            "7 levels of minimum and maximum": (nested_minimum(7), size, "/construction/formula"),
            "14 levels of minimum and maximum": (nested_minimum(14), size,
                                                 "/construction/formula"),
            "45 levels of minimum and maximum": (nested_minimum(45), size,
                                                 "/construction/formula"),
            "an add of 801 columns": ({"add": [col("x")] * 801}, size, "/construction/formula"),
            "a minimum of 251 terms": ({"add": [col("y"), {"minimum": [col("x")] * 251}]},
                                       catalog.FORMULA_PROBLEMS["stata_terms"],
                                       "/construction/formula/add/1"),
            "301 distinct numbers": ({"add": [col("x")] + [num(n + 1) for n in range(301)]},
                                     catalog.FORMULA_PROBLEMS["stata_numbers"],
                                     "/construction/formula"),
        }
        for name, (formula, message, place) in refused.items():
            with self.subTest(name=name):
                with self.assertRaises(catalog.ProposalReferenceError) as found:
                    catalog.validate_proposal(arithmetic_proposal("whours", formula))
                self.assertIn(message, str(found.exception))
                self.assertIn(place, found.exception.locations)
        with self.assertRaises(catalog.ProposalReferenceError) as found:
            catalog.validate_proposal(arithmetic_proposal("whours", nested_minimum(7)))
        self.assertIn("Stata writes each term of a minimum or a maximum two times",
                      str(found.exception))

    def test_the_render_refuses_a_deep_minimum_before_it_builds_the_text(self):
        # The old caps refused this formula at level 7. With no bound, the
        # render wrote one line of 737,347 characters at 14 levels.
        for levels, refused in ((6, False), (14, True)):
            with self.subTest(levels=levels):
                proposal = arithmetic_proposal("whours", nested_minimum(levels))
                if refused:
                    with self.assertRaisesRegex((adapter.UnsupportedConstruction,
                                                 catalog.ProposalReferenceError),
                                                "too large for one Stata expression"):
                        render(proposal, column_types=COLUMNS, available_columns=set(COLUMNS))
                else:
                    text = render(proposal, column_types=COLUMNS,
                                  available_columns=set(COLUMNS))
                    self.assertLess(max(len(line) for line in text.splitlines()), 4000)
        with self.assertRaisesRegex(constructions.OperationError, "too large"):
            constructions._arithmetic_lines(_LineCompiler(self.SOURCES), nested_minimum(30),
                                            "whours", "_gld_scope == 1")

    def test_the_if_condition_has_its_own_bound(self):
        # 171 columns of the rule blank give an if condition of cost 2399,
        # and 172 columns give 2413. The expression stays small.
        for count, refused in ((171, False), (172, True)):
            with self.subTest(columns=count):
                proposal = arithmetic_proposal(
                    "whours", {"add": [col(f"c{index}") for index in range(count)]})
                if refused:
                    with self.assertRaises(catalog.ProposalReferenceError) as found:
                        catalog.validate_proposal(proposal)
                    self.assertIn(catalog.FORMULA_PROBLEMS["stata_guard"], str(found.exception))
                    self.assertIn("/sources", found.exception.locations)
                else:
                    self.assertTrue(catalog.validate_proposal(proposal)["references_valid"])
        # The scope test (s == 1) holds the number 1, so 299 more codes fit.
        for count, refused in ((299, False), (300, True)):
            with self.subTest(codes=count):
                sources = {"x": {"kind": "raw_answer",
                                 "missing_codes": [5000 + n for n in range(count)]},
                           "y": {"kind": "raw_answer"}}
                found = self.problem({"add": [col("x"), col("y")]}, sources)
                self.assertEqual(catalog.FORMULA_PROBLEMS["stata_guard"] if refused else None,
                                 found and found[0])

    def test_the_size_follows_the_text_of_the_render(self):
        rng = random.Random(20261027)
        names = {"b0": "blank", "b1": "blank", "z0": "zero", "z1": "zero"}
        sources = {name: {"kind": "raw_answer",
                          "missing_codes": [rng.choice([97, -99, 98.5, 1])]}
                   for name in names}

        def formula(depth):
            if depth <= 0 or rng.random() < 0.25:
                if rng.random() < 0.7:
                    name = rng.choice(sorted(names))
                    return col(name, "u", names[name])
                return num(rng.choice([-5, -0.25, 0.5, 12, 1e-05, 1e15, -1e15, 123.456]))
            kind = rng.choice(["add", "subtract", "multiply", "divide", "minimum",
                               "maximum", "round", "floor"])
            if kind == "round":
                return {"round": formula(depth - 1), "to": rng.choice([0.25, 1, 5])}
            if kind == "floor":
                return {"floor": formula(depth - 1)}
            count = 2 if kind in ("subtract", "divide") else rng.randint(2, 4)
            return {kind: [formula(depth - 1) for _ in range(count)]}

        checked = 0
        while checked < 200:
            tree = {"add": [formula(rng.randint(1, 4)), col("b0")]}
            size = catalog.formula_stata_size(tree, sources)
            if size["cost"] > catalog.STATA_EXPRESSION_COST:
                continue
            with self.subTest(formula=checked):
                self.assertEqual((size["cost"], size["numbers"]),
                                 text_size(constructions._stata_formula(tree)))
                if catalog.formula_problem(tree, sources) is None:
                    line = constructions._arithmetic_lines(
                        _LineCompiler(sources), tree, "whours", "_gld_scope == 1")[0]
                    self.assertEqual((size["guard_cost"], size["guard_numbers"]),
                                     text_size(line.split(" if ", 1)[1]))
            checked += 1


class ReferenceTests(unittest.TestCase):
    def refused(self, proposal, message):
        with self.assertRaisesRegex(catalog.ProposalReferenceError, message) as found:
            catalog.validate_proposal(proposal, available_columns={"x", "y", "h1", "h2"})
        return list(found.exception.locations)

    def test_a_declared_raw_answer_column_passes(self):
        for formula in (HOURS, {"divide": [col("x"), col("y")]},
                        {"multiply": [col("x"), num(0.5)]},
                        {"divide": [col("x"), num(2)]}):
            with self.subTest(formula=formula):
                proposal = arithmetic_proposal("whours", formula)
                result = catalog.validate_proposal(
                    proposal, available_columns={"x", "y", "h1", "h2"})
                self.assertTrue(result["references_valid"])

    def test_the_code_rules_refuse_each_fault(self):
        undeclared = arithmetic_proposal("whours", HOURS)
        undeclared["sources"] = undeclared["sources"][:1]
        self.assertIn("/construction/formula/multiply/1/source_id",
                      self.refused(undeclared, "Unknown source"))
        provided = arithmetic_proposal("whours", HOURS,
                                       kinds={"h2": "provided_classification"})
        self.assertEqual(["/construction/formula/multiply/1", "/sources"],
                         self.refused(provided, "A formula column must be a raw_answer source: h2"))
        twice = arithmetic_proposal("whours", {"add": [col("x", "hours"), col("x", "hours", "zero")]})
        self.assertEqual(["/construction/formula/add/1"],
                         self.refused(twice, "two units or two blank rules: x"))
        self.refused(arithmetic_proposal("whours", {"add": [col("x"), col("x", "days")]}),
                     "two units")
        self.assertEqual(["/construction/formula"], self.refused(
            arithmetic_proposal("whours", col("x")), "needs a column and an operator"))
        for formula in (num(5), {"add": [num(1), num(2)]}):
            with self.subTest(formula=formula):
                proposal = arithmetic_proposal("whours", {"add": [col("x"), num(1)]})
                proposal["construction"]["formula"] = formula
                self.refused(proposal, "needs a column and an operator")
        for zero in (0, 0.0, -0.0):
            with self.subTest(zero=zero):
                self.assertEqual(["/construction/formula/add/0/multiply/1"], self.refused(
                    arithmetic_proposal("whours", {"add": [{"multiply": [col("x"), num(zero)]},
                                                           num(40)]}),
                    "A multiplication has the number 0 as a term"))
                self.assertEqual(["/construction/formula/divide/1"], self.refused(
                    arithmetic_proposal("whours", {"divide": [col("x"), num(zero)]}),
                    "A division has the number 0 as its divisor"))



class RepairPointerTests(unittest.TestCase):
    def locations(self, formula, variable="whours"):
        proposal = arithmetic_proposal(variable, HOURS)
        proposal["construction"]["formula"] = formula
        with self.assertRaises(transport.ProposalTransportError) as found:
            transport._validate_candidate(proposal, available_columns={"h1", "h2"},
                                          proposal_schema=output_schema(variable))
        return list(found.exception.locations), str(found.exception)

    def test_each_broken_formula_gets_its_narrowed_pointer(self):
        cases = [
            ({"subtract": [col("h1"), col("h2"), num(1)]}, "/construction/formula/subtract"),
            ({"add": [col("h1"), {"number": "h2 * 2"}]}, "/construction/formula/add/1/number"),
            ({"eval": "h1*h2"}, "/construction/formula"),
            ({"add": [col("h1", "h", "maybe"), col("h2")]},
             "/construction/formula/add/0/if_blank"),
            ({"multiply": [col("h1"), num(1e16)]}, "/construction/formula/multiply/1/number"),
            ({"round": col("h1"), "to": 0}, "/construction/formula/to"),
            ({"divide": [col("h1"), col("h2"), num(2)]}, "/construction/formula/divide"),
        ]
        for formula, pointer in cases:
            with self.subTest(pointer=pointer):
                locations, message = self.locations(formula)
                self.assertEqual([pointer], locations)
                self.assertIn("failed its local schema check in 1 places", message)
                self.assertNotIn("h2 * 2", message)

    def test_the_code_rules_point_into_the_formula(self):
        locations, message = self.locations({"multiply": [col("h1"), col("h2"), num(0)]})
        self.assertEqual(["/construction/formula/multiply/2"], locations)
        self.assertIn("A multiplication has the number 0 as a term", message)

    def test_another_operation_keeps_its_locations(self):
        band = base("wage_no_compen")
        band["sources"] = [source("w4")]
        band["domain"] = nf.wage_domain(("w4",))
        band["construction"] = {"strategy": "imputation", "operation": "band_midpoint",
                                "source_id": "w4", "bands": [{"source_codes": [1],
                                                              "lower": -5, "upper": 10}],
                                "evidence_refs": ["e1"], "explanation": "Invented."}
        schema = output_schema("wage_no_compen")
        self.assertEqual((0, []), transport._operation_errors(band, schema))

        def today(candidate):
            with mock.patch.object(transport, "_operation_errors", return_value=(0, [])):
                with self.assertRaises(transport.ProposalTransportError) as held:
                    transport._validate_candidate(candidate, available_columns=None,
                                                  proposal_schema=schema)
            return list(held.exception.locations)

        with self.assertRaises(transport.ProposalTransportError) as found:
            transport._validate_candidate(band, available_columns=None, proposal_schema=schema)
        self.assertEqual(today(band), list(found.exception.locations))
        self.assertIn("/construction/strategy", list(found.exception.locations))


# ---------------------------------------------------------------------------
# the Python half
# ---------------------------------------------------------------------------

def value(formula, codes=None, **values):
    return constructions.formula_value(formula, values, codes or {})


class RowRuleTests(unittest.TestCase):
    def test_each_rule_on_a_row_that_hits_it(self):
        codes = {"s5q2": [99], "s5q3": [98]}
        self.assertEqual((None, "missing_code"), value(DURATION, codes, s5q2=99, s5q3=3))
        self.assertEqual((None, "missing_code"), value(DURATION, codes, s5q2=2, s5q3=98))
        self.assertEqual((None, "every_blank"), value(DURATION, codes, s5q2=NAN, s5q3=None))
        self.assertEqual((None, "part_blank"), value(HOURS, h1=8.0, h2=NAN))
        self.assertEqual((None, "zero_divisor"), value(PER_HOUR, amt=50.0, hrs=0.0))
        self.assertEqual((None, "zero_divisor"), value(PER_HOUR, amt=50.0, hrs=-0.0))
        self.assertEqual((None, "too_large"),
                         value({"multiply": [col("x"), num(2)]}, x=8.9e307))
        self.assertEqual((26.0, "value"), value(DURATION, codes, s5q2=2, s5q3=2))

    def test_the_other_direction(self):
        codes = {"s5q2": [99], "s5q3": [98]}
        # A blank zero column counts as 0, and two real zeros give 0.
        self.assertEqual((5.0, "value"), value(DURATION, codes, s5q2=NAN, s5q3=5))
        self.assertEqual((12.0, "value"), value(DURATION, codes, s5q2=1, s5q3=" "))
        self.assertEqual((0.0, "value"), value(DURATION, codes, s5q2=0, s5q3=0))
        # A declared code gives a blank, but a blank in the same column gives 0.
        self.assertEqual((None, "missing_code"), value(DURATION, codes, s5q2=99, s5q3=4))
        self.assertEqual((4.0, "value"), value(DURATION, codes, s5q2=NAN, s5q3=4))
        # 99 is a value when it is not declared.
        self.assertEqual((1191.0, "value"), value(DURATION, {}, s5q2=99, s5q3=3))

    def test_minus_zero_is_zero(self):
        found, outcome = value({"multiply": [col("x"), num(-1)]}, x=0.0)
        self.assertEqual("value", outcome)
        self.assertEqual("0.0", repr(found))

    def test_each_column_value_is_a_float_first(self):
        found, _outcome = value({"divide": [col("x"), col("y")]}, x=7, y=2)
        self.assertEqual(3.5, found)
        self.assertIsInstance(value(HOURS, h1=8, h2=5)[0], float)


class OrderAndLimitTests(unittest.TestCase):
    def test_add_goes_left_to_right_as_in_stata(self):
        three = {"add": [col("x", "u", "zero"), col("y", "u", "zero"), col("z", "u", "zero")]}
        self.assertEqual((0.0, "value"), value(three, x=1e16, y=1.0, z=-1e16))
        # The other direction: math.fsum gives 1, so the operation does not use it.
        self.assertEqual(1.0, math.fsum([1e16, 1.0, -1e16]))

    def test_the_limit_is_one_sided(self):
        twice = {"multiply": [col("x"), num(2)]}
        self.assertEqual("value", value(twice, x=-8.9e307)[1])
        self.assertEqual((None, "too_large"), value(twice, x=8.9e307))
        self.assertEqual((8.98e307, "value"), value({"add": [col("x"), num(0)]}, x=8.98e307))
        self.assertEqual((None, "too_large"),
                         value({"multiply": [col("x"), col("y")]}, x=1e300, y=1e10))
        self.assertEqual((None, "too_large"), value({"floor": col("x")}, x=float("inf")))


class RoundFloorMinMaxTests(unittest.TestCase):
    def test_round_is_stata_round(self):
        to_one = {"round": col("x"), "to": 1}
        self.assertEqual(3.0, value(to_one, x=2.5)[0])
        self.assertEqual(-2.0, value(to_one, x=-2.5)[0])
        self.assertEqual(1.0, value(to_one, x=0.49999999999999994)[0])
        half = {"round": col("x"), "to": 0.5}
        self.assertEqual(1.5, value(half, x=1.25)[0])
        self.assertEqual(-1.0, value(half, x=-1.25)[0])
        # x / to above c(maxdouble) inside round() still gives a value in
        # Stata (probe_round.py), so it gives a value here too.
        self.assertEqual("value", value(half, x=8e307)[1])
        self.assertEqual((None, "too_large"),
                         value({"round": col("x"), "to": 1e-10}, x=1e300))
        # The other direction: Python round() rounds a half to even, so the
        # operation does not use it.
        self.assertEqual(2, round(2.5))
        self.assertEqual(0, round(0.49999999999999994))

    def test_floor_rounds_down(self):
        down = {"floor": col("x")}
        self.assertEqual(-3.0, value(down, x=-2.5)[0])
        self.assertEqual(2.0, value(down, x=2.7)[0])
        self.assertEqual(-2.0, value(down, x=-2.0)[0])
        # The other direction: int() goes toward 0, which the operation does not do.
        self.assertEqual(-2, int(-2.5))

    def test_minimum_and_maximum(self):
        self.assertEqual(5.0, value({"maximum": [col("x"), num(3)]}, x=5)[0])
        self.assertEqual(3.0, value({"minimum": [col("x"), num(3)]}, x=5)[0])
        self.assertEqual(-1.0, value({"maximum": [col("x"), col("y"), num(-4)]},
                                     x=-1, y=-2)[0])
        # The other direction: the larger of a division by 0 and 3 is blank, not 3.
        self.assertEqual((None, "zero_divisor"),
                         value({"maximum": [{"divide": [col("x"), col("y")]}, num(3)]},
                               x=5, y=0))
        self.assertEqual(3, max([3]))


class TypeTests(unittest.TestCase):
    def test_a_number_column_runs(self):
        run = executor.execute_variable(
            arithmetic_proposal("whours", HOURS), {"h1": [8.0, 7.0], "h2": [5.0, NAN]},
            column_types={"h1": "numeric", "h2": "numeric"})
        self.assertEqual([40.0, None], run.result.after["whours"])
        self.assertEqual(0, run.display["unmapped_rows"])

    def test_a_text_column_stops_both_halves(self):
        proposal = arithmetic_proposal("whours", HOURS)
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "The formula column h2 is not a number column"):
            executor.execute_variable(proposal, {"h1": [8.0], "h2": ["5"]},
                                      column_types={"h1": "numeric", "h2": "string"})
        with self.assertRaisesRegex(adapter.UnsupportedConstruction,
                                    "The formula column h2 is not a number column"):
            render(proposal, column_types={"h1": "numeric", "h2": "string"},
                   available_columns={"h1", "h2"})
        # Without the trusted kinds (the checker replay), a text value stops it.
        with self.assertRaisesRegex(constructions.OperationError,
                                    "The formula column h2 is not a number column"):
            constructions.row_function(proposal, {"h1": [8.0], "h2": ["5"]})
        self.assertIsNotNone(constructions.row_function(proposal, {"h1": [8.0], "h2": [" "]}))

    def test_a_text_missing_code_of_a_number_column_stops_both_halves(self):
        # CHANGED (2026-11-15, the column types): the text "99" of a number
        # column becomes the number 99 (schema_catalog.match_column_types),
        # so it gives the rows of the number code. The test asserted a stop
        # for "99". A text that is not a plain number, "NA", still stops both
        # halves. Owner, 2026-11-15: "yes lets do the fix as well".
        text_number = arithmetic_proposal("whours", HOURS, {"h1": ["99"]})
        self.assertEqual([None, 40.0], executor.execute_variable(
            text_number, {"h1": [99.0, 8.0], "h2": [5.0, 5.0]},
            column_types={"h1": "numeric", "h2": "numeric"}).result.after["whours"])
        render(text_number, column_types={"h1": "numeric", "h2": "numeric"},
               available_columns={"h1", "h2"})
        proposal = arithmetic_proposal("whours", HOURS, {"h1": ["NA"]})
        with self.assertRaisesRegex(executor.ProposalExecutionError,
                                    "A missing code of h1 is not a number"):
            executor.execute_variable(proposal, {"h1": [8.0], "h2": [5.0]},
                                      column_types={"h1": "numeric", "h2": "numeric"})
        with self.assertRaisesRegex(adapter.UnsupportedConstruction, "h1"):
            render(proposal, column_types={"h1": "numeric", "h2": "numeric"},
                   available_columns={"h1", "h2"})
        number = arithmetic_proposal("whours", HOURS, {"h1": [99]})
        self.assertEqual([None, 40.0], executor.execute_variable(
            number, {"h1": [99.0, 8.0], "h2": [5.0, 5.0]},
            column_types={"h1": "numeric", "h2": "numeric"}).result.after["whours"])

    def test_the_block_keeps_the_template_line(self):
        # CHANGED (2026-10-28, readable code): the arithmetic operation gets
        # the plain form now. The compiled line is read on render_compiled,
        # with the same text. The plain line keeps the formula and the same
        # terms, with no scope term. Before, both assertions read the render.
        from test_template_adapter import render_compiled  # noqa: PLC0415
        arguments = dict(column_types={"h1": "numeric", "h2": "numeric"},
                         available_columns={"h1", "h2"})
        compiled = render_compiled(arithmetic_proposal("whours", HOURS), **arguments)
        rendered = render(arithmetic_proposal("whours", HOURS), **arguments)
        for block in (compiled, rendered):
            self.assertIn("replace whours = . if lstatus != 1", block)
            self.assertNotIn("hours per day", block)
        self.assertIn("(h1 * h2) if (`gld_scope1' == 1) & !missing(h1) & !missing(h2) "
                      "& (!missing(h1) | !missing(h2))", compiled)
        self.assertIn("gen double whours = (h1 * h2) ///\n\t    if !missing(h1) & "
                      "!missing(h2) & (!missing(h1) | !missing(h2))\n", rendered)


class CheckerTests(unittest.TestCase):
    def test_the_replay_passes_and_a_changed_value_fails(self):
        proposal = arithmetic_proposal("whours", HOURS)
        before = {"h1": [8.0, 7.5, NAN], "h2": [5.0, 6.0, 5.0]}
        result = executor.execute_variable(
            proposal, before, column_types={"h1": "numeric", "h2": "numeric"}).result
        self.assertEqual([40.0, 45.0, None], list(result.after["whours"]))

        def check(after):
            return mapping(checks.check_result(
                "whours", before, after, proposal=proposal,
                context=context(3, outside_executor=True)))

        self.assertEqual("pass", check(result.after)["status"])
        found = check({**result.after, "whours": [40.0, 46.0, None]})
        self.assertEqual(("fail", 1), (found["status"], found["metrics"]["affected_rows"]))


# ---------------------------------------------------------------------------
# the card
# ---------------------------------------------------------------------------

class CardWordTests(unittest.TestCase):
    def test_brackets_where_the_order_needs_them(self):
        self.assertEqual("rev (cash) - (c1 (cash) + c2 (cash))", review.formula_words(NET))
        self.assertEqual("12 x s5q2 (years) + s5q3 (months)", review.formula_words(DURATION))
        self.assertEqual("h1 (hours per day) x h2 (days per week)", review.formula_words(HOURS))
        self.assertEqual("wk (weeks) x 12 / 52", review.formula_words(WEEKS))
        self.assertEqual("x (u) / (y (u) x 2)", review.formula_words(
            {"divide": [col("x", "u"), {"multiply": [col("y", "u"), num(2)]}]}))
        self.assertEqual("x (u) + (y (u) + z (u))", review.formula_words(
            {"add": [col("x", "u"), {"add": [col("y", "u"), col("z", "u")]}]}))
        self.assertEqual("x (u) + y (u) + z (u)", review.formula_words(
            {"add": [{"add": [col("x", "u"), col("y", "u")]}, col("z", "u")]}))

    def test_the_four_forms_bracket_every_argument(self):
        self.assertEqual("the smaller of (a (u)) and (b (u) + c (u))", review.formula_words(
            {"minimum": [col("a", "u"), {"add": [col("b", "u"), col("c", "u")]}]}))
        self.assertEqual("(the smaller of (a (u)) and (b (u))) + c (u)", review.formula_words(
            {"add": [{"minimum": [col("a", "u"), col("b", "u")]}, col("c", "u")]}))
        self.assertEqual("the largest of (a (u)), (b (u)) and (0)", review.formula_words(
            {"maximum": [col("a", "u"), col("b", "u"), num(0)]}))
        self.assertEqual("(wk (weeks) x 12 / 52) rounded to the nearest whole number",
                         review.formula_words(ROUNDED_WEEKS))
        self.assertEqual("(x (u)) rounded to the nearest 0.5",
                         review.formula_words({"round": col("x", "u"), "to": 0.5}))
        self.assertEqual("rounded down to a whole number of (wk (weeks) / 4.33)",
                         review.formula_words(WHOLE_MONTHS))
        self.assertEqual("12 x (rounded down to a whole number of (x (u)))",
                         review.formula_words({"multiply": [num(12), {"floor": col("x", "u")}]}))

    def test_two_formulas_with_different_values_never_share_their_words(self):
        # The method of the review's words_probe.py: every formula of up to
        # two levels over a, b and the number 2, grouped by its words, and
        # run on invented rows. Every group must give the same value on
        # every row, bit for bit.
        leaves = [col("a", "u"), col("b", "u"), num(2)]

        def trees(depth):
            if depth == 0:
                return list(leaves)
            smaller = trees(depth - 1)
            found = list(smaller)
            for left, right in product(smaller, leaves):
                for name in catalog.FORMULA_LISTS:
                    found += [{name: [left, right]}, {name: [right, left]}]
            for inner in smaller:
                found += [{"round": inner, "to": 1}, {"round": inner, "to": 0.5},
                          {"floor": inner}]
            return found

        pick = random.Random(7)
        rows = [{"a": pick.choice([0.0, pick.uniform(-9, 9)]), "b": pick.uniform(-9, 9)}
                for _ in range(24)] + [{"a": 1e16, "b": 1.0}, {"a": 2.5, "b": -2.5}]
        groups: dict[str, list] = {}
        formulas = trees(2)
        for formula in formulas:
            groups.setdefault(review.formula_words(formula), []).append(formula)
        bad = []
        for words, members in groups.items():
            results = {tuple(repr(constructions.formula_value(member, row, {})[0])
                             for row in rows) for member in members}
            if len(results) > 1:
                bad.append(words)
        self.assertGreater(len(formulas), 4000)
        self.assertEqual([], bad)

    def test_the_blank_rule_line(self):
        line = review.blank_rule_line(arithmetic_proposal(
            "unempldur_l", DURATION, {"s5q2": [99], "s5q3": [98]}))
        self.assertEqual("blank rule: a blank s5q2 or s5q3 counts as 0; a missing code "
                         "(s5q2 99; s5q3 98) gives a blank unempldur_l; with every column "
                         "blank, unempldur_l is blank", line)
        # The other direction: with blank columns only, the line does not
        # repeat the rule with "with every column blank".
        self.assertEqual("blank rule: a blank h1 or h2 gives a blank whours",
                         review.blank_rule_line(arithmetic_proposal("whours", HOURS)))
        self.assertIn("; a division by 0 gives a blank",
                      review.blank_rule_line(arithmetic_proposal("wage_no_compen", PER_HOUR)))
        self.assertNotIn("division", review.blank_rule_line(
            arithmetic_proposal("unempldur_l", WEEKS)))
        self.assertIn("a blank d1, d2, d3, d4, d5, d6 or d7 counts as 0",
                      review.blank_rule_line(arithmetic_proposal("whours", DAYS)))
        self.assertIsNone(review.blank_rule_line(base("whours")))

    def test_the_logic_line(self):
        self.assertEqual("formula: unempldur_l = 12 x s5q2 (years) + s5q3 (months)",
                         review._operation_line(arithmetic_proposal(
                             "unempldur_l", DURATION)["construction"], "unempldur_l"))


class SeveralQuestionTests(unittest.TestCase):
    record = {"kind": route_chain.SEVERAL, "questions": ["Q1", "Q2"], "reason": "r",
              "by": "find"}

    def test_a_formula_with_fewer_columns_keeps_the_flag(self):
        proposal = arithmetic_proposal("whours", {"multiply": [col("h1"), num(5)]})
        self.assertEqual("the find named 2 questions (Q1, Q2); the proposal uses 1",
                         route_chain.uses_flag(self.record, proposal))
        unnamed = {**self.record, "questions": []}
        self.assertIsNotNone(route_chain.uses_flag(unnamed, proposal))

    def test_a_formula_with_as_many_columns_has_no_flag(self):
        self.assertIsNone(route_chain.uses_flag(self.record, arithmetic_proposal("whours", HOURS)))
        self.assertIsNone(route_chain.uses_flag(
            self.record, arithmetic_proposal("whours", {"add": [HOURS, col("h3")]})))
        self.assertIsNone(route_chain.uses_flag({**self.record, "questions": []},
                                                arithmetic_proposal("whours", HOURS)))
        # A direct copy keeps the flag.
        self.assertEqual("the find named 2 questions (Q1, Q2); the proposal uses 1",
                         route_chain.uses_flag(self.record, base("whours")))


class PromptTests(unittest.TestCase):
    def test_survey_fill_offers_arithmetic_to_both_active_weights(self):
        text = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        shown = " ".join(section_session.prompt_for_section(text, "SUR").split())
        self.assertIn("weight and weight_q may use the operation `arithmetic`", shown)
        operations = section_session.executable_operations(catalog.agent_variables("SUR"))
        self.assertEqual(["divide_by_periods", "arithmetic"], operations["weight"])
        self.assertEqual(["arithmetic"], operations["weight_q"])
        self.assertNotIn("weight_m", operations)

    def test_the_job_and_wage_fills_hold_their_passage(self):
        text = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        job = " ".join(section_session.prompt_for_section(text, "JOB").split())
        wage = " ".join(section_session.prompt_for_section(text, "WAGE").split())
        self.assertIn("whours, unempldur_l and unempldur_u may use the operation "
                      "`arithmetic`", job)
        self.assertIn("Use the same formula for both bounds of one exact duration.", job)
        self.assertIn("Keep the exact value. Add round or floor only when a document says "
                      "the variable is in whole units.", job)
        self.assertNotIn("wage_no_compen may use the operation `arithmetic`", job)
        self.assertIn("wage_no_compen may use the operation `arithmetic`", wage)
        self.assertIn("Keep the period of the amount: unitwage gives that period.", wage)
        self.assertNotIn("whours, unempldur_l and unempldur_u may use", wage)
        # The passages name no form: the forms are in the output schema.
        passages = re.findall(r"^<!-- section: (?:JOB|WAGE) -->\n(.*?)^<!-- end section -->",
                              text, re.M | re.S)
        passages = [item for item in passages if "`arithmetic`" in item]
        self.assertEqual(2, len(passages))
        for passage in passages:
            self.assertIn("The formula uses only the node forms of the output schema.",
                          " ".join(passage.split()))
            for form in ("minimum", "maximum", "subtract", "multiply", "divide", "`add`"):
                self.assertNotIn(form, passage)
        self.assertEqual({"whours": ["arithmetic"], "unempldur_l": ["arithmetic"],
                          "empstat": ["arithmetic"]},
                         section_session.executable_operations(["whours", "unempldur_l",
                                                                "empstat"]))
        self.assertEqual({"wage_no_compen": ["band_midpoint", "arithmetic"],
                          "unitwage": ["arithmetic"]},
                         section_session.executable_operations(["wage_no_compen", "unitwage"]))

    def test_every_section_sees_the_shared_numeric_capability(self):
        text = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        for section in ("DEM", "LS", "EDU"):
            with self.subTest(section=section):
                shown = " ".join(section_session.prompt_for_section(text, section).split())
                self.assertIn("Every numeric output can use `arithmetic`", shown)
                self.assertNotIn("<!--", shown.split("A variable may use an operation")[1]
                                 .split("int_year and int_month")[0])
        for variables in (catalog.agent_variables("DEM"), catalog.agent_variables("LS"),
                          catalog.agent_variables("EDU")):
            operations = section_session.executable_operations(variables)
            numeric_variables = {
                variable for variable in variables
                if catalog.operation_supports("arithmetic", variable)}
            self.assertTrue(numeric_variables)
            self.assertEqual(numeric_variables, {
                variable for variable, names in operations.items() if "arithmetic" in names})


class ArithmeticCardCase(number_tests.NumberCardCase):
    """The real card of an arithmetic attempt."""

    def arithmetic_attempt(self, proposal, before, approved, *, display=None, name="a-1"):
        types = {column: "numeric" for column in before}
        with mock.patch.dict(nf.TYPES, types):
            return self.number_attempt(proposal, before, approved, display=display, name=name)

    def text(self, root) -> str:
        return ESCAPE.sub("", super().text(root))


def unempldur_rows():
    """The rows of the mockup of arithmetic-SPEC.md 7.4: 60 invented people
    with emp 2 (32 months only, 16 years and months, 7 years only, 3 with
    99 and 98, 2 with 99 years and months), then 20 people with emp 1 and no
    answer."""
    pick = random.Random(61008)
    rows = [(NAN, float(pick.randint(0, 11))) for _ in range(32)]
    rows += [(float(pick.randint(1, 4)), float(pick.randint(0, 11))) for _ in range(16)]
    rows += [(float(pick.randint(1, 4)), NAN) for _ in range(7)]
    rows += [(99.0, 98.0)] * 3 + [(99.0, 4.0), (99.0, 6.0)]
    years = [row[0] for row in rows] + [NAN] * 20
    months = [row[1] for row in rows] + [NAN] * 20
    status = [2.0] * 60 + [1.0] * 20
    return {"s5q2": years, "s5q3": months, "emp": list(status)}, status


def whours_rows():
    """The rows of the mockup of arithmetic-SPEC.md 7.5: 70 invented people
    with emp 1 and 10 with emp 2."""
    pick = random.Random(9)
    hours, days, status = [], [], []
    for index in range(80):
        if index < 70:
            status.append(1.0)
            draw = pick.random()
            if draw < 0.85:
                hours.append(pick.choice([4.0, 6.0, 7.5, 8.0, 8.0, 8.0, 9.0, 10.0, 12.0]))
                days.append(pick.choice([3.0, 5.0, 5.0, 5.0, 6.0, 6.0, 7.0]))
            elif draw < 0.92:
                hours.append(NAN)
                days.append(5.0)
            elif draw < 0.97:
                hours.append(16.0)
                days.append(7.0)
            else:
                hours.append(8.0)
                days.append(NAN)
        else:
            status.append(2.0)
            hours.append(NAN)
            days.append(NAN)
    return {"h1": hours, "h2": days, "emp": list(status)}, status


def scoped(proposal, code):
    proposal["sources"].append(source("emp"))
    proposal["scope"]["applies_if"] = {"input": {"source_id": "emp"}, "operator": "eq",
                                       "value": code}
    return proposal


class CardTests(ArithmeticCardCase):
    def test_the_unempldur_l_card_of_the_mockup(self):
        columns, status = unempldur_rows()
        proposal = scoped(arithmetic_proposal("unempldur_l", DURATION,
                                              {"s5q2": [99], "s5q3": [98]}), 2)
        text = self.text(self.arithmetic_attempt(proposal, columns, {"lstatus": status}))
        self.assertIn("formula: unempldur_l = 12 x s5q2 (years) + s5q3 (months)", text)
        self.assertIn("blank rule: a blank s5q2 or s5q3 counts as 0; a missing code "
                      "(s5q2 99; s5q3 98) gives a blank unempldur_l; with every column "
                      "blank, unempldur_l is blank", " ".join(text.split()))
        self.assertRegex(text, r"people asked +60")
        self.assertRegex(text, r"with a value +55 +91\.7%")
        self.assertRegex(text, r"Blank +5 +8\.3%\n +  a missing code \(s5q2 99 or s5q3 98\): 5\n")
        self.assertRegex(text, r"\n +s5q2 blank, counted as 0: 32\n")
        self.assertRegex(text, r"\n +s5q3 blank, counted as 0: 7\n")
        self.assertRegex(text, r"mean +16\.22")
        self.assertRegex(text, r"SD +16\.95")
        self.assertNotIn("every column blank:", text)
        self.assertNotIn("Observed source code was not mapped", text)
        self.assertEqual({"missing_code": 5, "every_blank": 0, "part_blank": 0,
                          "zero_divisor": 0, "too_large": 0, "template_line": 0,
                          "counted_as_zero": [{"source_id": "s5q2", "rows": 32},
                                              {"source_id": "s5q3", "rows": 7}]},
                         self.done.display["arithmetic"])

    def test_the_whours_card_of_the_mockup(self):
        columns, status = whours_rows()
        proposal = scoped(arithmetic_proposal("whours", HOURS), 1)
        text = self.text(self.arithmetic_attempt(proposal, columns, {"lstatus": status}))
        self.assertIn("formula: whours = h1 (hours per day) x h2 (days per week)", text)
        self.assertIn("blank rule: a blank h1 or h2 gives a blank whours", text)
        self.assertRegex(text, r"Blank +4 +5\.7%\n +  h1 or h2 blank: 4\n")
        self.assertRegex(text, r"112-167 \(implausible\) +2 +2\.9%")
        self.assertRegex(text, r"mean +42\.24")
        self.assertNotIn("counted as 0", text)
        self.assertNotIn("largest Stata number", text)

    def test_the_counts_add_up_to_blank_and_a_count_of_0_shows_no_line(self):
        columns = {"amt": [100.0, 50.0, NAN, 9e307, 30.0, 8.0],
                   "hrs": [5.0, 0.0, 2.0, 0.5, NAN, 4.0]}
        proposal = arithmetic_proposal("wage_no_compen", {"divide": [col("amt", "cash"),
                                                                     col("hrs", "hours")]})
        text = self.text(self.arithmetic_attempt(
            proposal, columns, {"lstatus": [1.0, 1.0, 1.0, 1.0, 1.0, 2.0]}))
        # CHANGED (2026-10-09, the rebase of the lstatus universe onto the
        # arithmetic operation): the invented person with lstatus 2 is
        # outside the universe "employed (lstatus = 1)", so the person
        # counts with "not asked" and not in the Blank row. Before, the
        # assertions were "Blank 5", the line "template line, lstatus is
        # not 1: 1" and a sum of 5. The four blank reasons of the employed
        # people still add up to the Blank row, and a count of 0 (the
        # template line now) still shows no line.
        self.assertIn("universe       employed (lstatus = 1)", text)
        self.assertIn("people asked   5", text)
        self.assertRegex(text, r"not asked \(outside the universe\) +1\n")
        self.assertRegex(text, r"Blank +4 ")
        self.assertIn("  amt or hrs blank: 2", text)
        self.assertIn("  a division by 0: 1", text)
        self.assertRegex(text, r"  \S+ above the largest Stata number, left blank: 1")
        self.assertNotIn("template line, lstatus is not 1", text)
        self.assertNotIn("a missing code", text)
        self.assertNotIn("every column blank", text)
        self.assertIn("a division by 0 gives a blank", " ".join(text.split()))
        held = self.done.display["arithmetic"]
        self.assertEqual(4, sum(held[name] for name in review._ARITHMETIC_BLANKS))
        self.assertEqual(0, held["template_line"])

    def test_a_formula_with_no_large_value_has_no_flag_line(self):
        columns = {"amt": [100.0, 50.0], "hrs": [5.0, 2.0]}
        proposal = arithmetic_proposal("wage_no_compen", {"divide": [col("amt", "cash"),
                                                                     col("hrs", "hours")]})
        text = self.text(self.arithmetic_attempt(proposal, columns, {"lstatus": [1.0, 1.0]}))
        self.assertNotIn("largest Stata number", text)
        self.assertNotIn("a division by 0:", text)

    def test_counts_that_do_not_add_up_are_refused(self):
        columns = {"h1": [8.0, NAN, 7.0], "h2": [5.0, 5.0, 5.0]}
        proposal = arithmetic_proposal("whours", HOURS)

        def wrong(display):
            display = copy.deepcopy(display)
            display["arithmetic"]["part_blank"] += 1
            return display

        with self.assertRaisesRegex(review.ProposalReviewError,
                                    "result.json does not contain valid arithmetic counts"):
            self.arithmetic_attempt(proposal, columns, {"lstatus": [1.0] * 3}, display=wrong)

        def gone(display):
            display = dict(display)
            display.pop("arithmetic")
            return display

        with self.assertRaisesRegex(review.ProposalReviewError,
                                    "result.json does not contain valid arithmetic counts"):
            self.arithmetic_attempt(proposal, columns, {"lstatus": [1.0] * 3}, display=gone,
                                    name="a-2")

        def renamed(display):
            display = copy.deepcopy(display)
            display["arithmetic"]["counted_as_zero"] = [{"source_id": "h1", "rows": 0}]
            return display

        with self.assertRaisesRegex(review.ProposalReviewError,
                                    "result.json does not contain valid arithmetic counts"):
            self.arithmetic_attempt(proposal, columns, {"lstatus": [1.0] * 3},
                                    display=renamed, name="a-3")
        # The right counts are saved and read.
        root = self.arithmetic_attempt(proposal, columns, {"lstatus": [1.0] * 3}, name="a-4")
        self.assertIn("  h1 or h2 blank: 1", self.text(root))

    def test_the_record_belongs_to_an_arithmetic_result_only(self):
        held = {"arithmetic": {"missing_code": 0, "every_blank": 0, "part_blank": 0,
                               "zero_divisor": 0, "too_large": 0, "template_line": 0,
                               "counted_as_zero": []},
                "out_of_scope_rows": 0, "scope_unknown_rows": 0}
        summary = {"missing_rows": 0, "total_rows": 2}
        with self.assertRaisesRegex(review.ProposalReviewError, "arithmetic counts"):
            review._check_arithmetic(held, summary, base("whours"))
        review._check_arithmetic({"out_of_scope_rows": 0}, summary, base("whours"))
        review._check_arithmetic(held, summary, arithmetic_proposal("whours", HOURS))


if __name__ == "__main__":
    unittest.main()
