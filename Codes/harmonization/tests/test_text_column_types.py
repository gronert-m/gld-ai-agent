"""The types of the columns: a text weight and a code of the wrong type.

Added (2026-11-15, the column types). Owner, 2026-11-15: "lets make sure
nothing will interrupt that or no execution error would occur", then "yes
lets do the fix as well". A text source of weight or weight_q with no key
gets "conversion": "text_to_number" by code. A code that has the other type
than its source column gets the type of the column when the change is
lossless (schema_catalog.match_column_types).

Every column, text, code and value in here is INVENTED. The run test uses
the invented survey of the whole run (run_fixtures.py) with one more
invented text column. One scripted runner answers every session, so no
model call and no network call happen.
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import ls_fixtures as ls  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import template_adapter as adapter  # noqa: E402
from test_arithmetic import arithmetic_proposal, col, num  # noqa: E402
from test_geo_stata_parity import assertion_lines, setup_lines  # noqa: E402
from test_run_stata_parity import run_stata  # noqa: E402
from test_template_adapter import render  # noqa: E402
from test_text_weight import (STRING, TEXTS, by_periods, keyed, text_weight,  # noqa: E402
                              weight_copy)
from test_weight_card import WeightRunCase  # noqa: E402

NAN = float("nan")
READ = [{"column": "raw_weight", "read_as_number": True}]


def two_operations(variable: str = "weight") -> dict:
    """INVENTED: the text column times 1000, divided by the quarter."""
    proposal = arithmetic_proposal(variable, {"divide": [
        {"multiply": [col("raw_weight", "people"), num(1000)]},
        col("quarter", "number of quarters")]})
    return proposal


def weight_cases() -> list[tuple[str, dict]]:
    return [
        ("copy", weight_copy("identity")),
        ("copy lossless_numeric", weight_copy("lossless_numeric")),
        ("formula", arithmetic_proposal("weight", {"multiply": [
            col("raw_weight", "people"), num(1000)]})),
        ("divide_by_periods", by_periods()),
        ("two operations", two_operations()),
        ("weight_q copy", weight_copy("identity", "weight_q")),
        ("weight_q formula", arithmetic_proposal("weight_q", {"multiply": [
            col("raw_weight", "people"), num(1000)]})),
    ]


def numbers(proposal: dict, data: dict, types: dict):
    run = executor.execute_variable(proposal, data, column_types=types)
    return list(run.result.after[proposal["variable"]]), run.display.get("number_reads")


class TheWeightKeyTests(unittest.TestCase):
    """A text weight with no key gives the numbers of the same proposal
    with the key, and the stored proposal holds the key."""

    data = {"raw_weight": list(TEXTS), "quarter": [1.0, 2.0] * 5}
    types = {"raw_weight": "string", "quarter": "numeric"}

    def test_each_form_with_no_key_gives_the_numbers_of_the_key(self):
        for name, proposal in weight_cases():
            with self.subTest(name):
                stored, changes = schema_catalog.match_column_types(proposal, self.types)
                self.assertEqual(keyed(copy.deepcopy(proposal)), stored)
                self.assertEqual(READ, changes)
                self.assertEqual(numbers(keyed(copy.deepcopy(proposal)), self.data, self.types),
                                 numbers(proposal, self.data, self.types))
                self.assertEqual(
                    render(keyed(copy.deepcopy(proposal)), column_types=self.types,
                           available_columns=set(self.data)),
                    render(proposal, column_types=self.types,
                           available_columns=set(self.data)))
                # The stored proposal has the revision of the proposal that
                # the model writes with the key.
                self.assertEqual(runtime._canonical_revision(keyed(copy.deepcopy(proposal))),
                                 runtime._canonical_revision(stored))

    def test_a_number_missing_code_of_a_text_weight_renders(self):
        data = {"raw_weight": ["-99", "3", "NA", "4"]}
        for key in (False, True):
            with self.subTest(key=key):
                proposal = weight_copy("identity")
                proposal["sources"][0]["missing_codes"] = [-99]
                if key:
                    keyed(proposal)
                self.assertEqual([None, 3, None, 4], numbers(proposal, data, STRING)[0])
                block = render(proposal, column_types=STRING, available_columns=set(data))
                self.assertIn("gen double raw_weight_str_0", block)

    def test_a_number_weight_gets_no_key(self):
        proposal = weight_copy("identity")
        stored, changes = schema_catalog.match_column_types(
            proposal, {"raw_weight": "numeric"})
        self.assertIs(proposal, stored)
        self.assertEqual([], changes)
        self.assertNotIn("conversion", proposal["sources"][0])

    def test_a_key_that_the_model_wrote_stays_one_key(self):
        proposal = keyed(weight_copy("identity"))
        stored, changes = schema_catalog.match_column_types(proposal, STRING)
        self.assertIs(proposal, stored)
        self.assertEqual([], changes)

    def test_a_text_whours_formula_still_refuses_with_the_reason(self):
        proposal = arithmetic_proposal("whours", {"multiply": [
            col("raw_weight", "hours"), num(1)]})
        with self.assertRaises(adapter.UnsupportedConstruction) as caught:
            render(proposal, column_types=STRING, available_columns={"raw_weight"})
        self.assertEqual("The formula column raw_weight is not a number column. "
                         "It is a text column.", str(caught.exception))

    def test_a_text_whours_copy_still_stops(self):
        proposal = weight_copy("lossless_numeric", "whours")
        stored, _changes = schema_catalog.match_column_types(proposal, STRING)
        self.assertNotIn("conversion", stored["sources"][0])
        with self.assertRaises(executor.ProposalExecutionError):
            executor.execute_variable(proposal, {"raw_weight": ["8", "NA"]},
                                      column_types=STRING)


def lstatus_proposal(codes: str = "number") -> dict:
    """The INVENTED lstatus fixture. ``codes`` "text" stores the codes of
    the code map as text, and "abc" stores the code 1 as "abc"."""
    proposal = ls.lstatus_proposal("doc1")
    for binding in proposal["bindings"]:
        for entry in binding["code_map"]:
            code = entry["stored_codes"][0]
            if codes == "text":
                entry["stored_codes"] = [str(code)]
            elif codes == "abc" and code == 1:
                entry["stored_codes"] = ["abc"]
    return proposal


# INVENTED rows: q_work, q_search, q_avail, age.
ROWS = [(1, None, None, 30), (2, 1, 1, 25), (2, 2, None, 40),
        (1, None, None, 52), (2, 1, 2, 19), (2, 1, 1, 61)]
LSTATUS = [1, 2, 3, 1, None, 2]
QUESTIONS = ("q_work", "q_search", "q_avail")


def lstatus_data(text: bool, odd: bool = False) -> tuple[dict, dict]:
    def cell(value):
        if value is None:
            return "" if text else NAN
        return str(value) if text else float(value)

    columns = {name: [cell(row[index]) for row in ROWS]
               for index, name in enumerate(QUESTIONS)}
    if odd:
        columns["q_work"][0], columns["q_work"][3] = " 1", "01"
    columns["age"] = [float(row[3]) for row in ROWS]
    columns["nso_status"] = [1.0, 2.0, 3.0, 1.0, 2.0, 3.0]
    types = {name: "string" if text else "numeric" for name in QUESTIONS}
    types.update({"age": "numeric", "nso_status": "numeric"})
    return columns, types


def lstatus_values(proposal: dict, columns: dict, types: dict) -> list:
    run = executor.execute_variable(proposal, columns, column_types=types)
    return [None if value is None else int(value) for value in run.result.after["lstatus"]]


class TheCodeTypeTests(unittest.TestCase):
    """A code of the other type than its column gets the type of the
    column. A code that cannot get it keeps the refusal of before."""

    def test_a_text_column_with_number_codes_gives_the_lstatus_of_text_codes(self):
        columns, types = lstatus_data(text=True)
        self.assertEqual(LSTATUS, lstatus_values(lstatus_proposal("text"), columns, types))
        self.assertEqual(LSTATUS, lstatus_values(lstatus_proposal(), columns, types))
        block = render(lstatus_proposal(), column_types=types, available_columns=set(columns))
        self.assertIn('q_work == "1"', block)
        self.assertEqual(render(lstatus_proposal("text"), column_types=types,
                                available_columns=set(columns)), block)
        stored, changes = schema_catalog.match_column_types(lstatus_proposal(), types)
        self.assertEqual(lstatus_proposal("text"), stored)
        self.assertEqual([{"column": name, "codes": 2, "kind": "string"}
                          for name in QUESTIONS], changes)

    def test_a_number_column_with_text_codes_gives_the_lstatus_of_number_codes(self):
        columns, types = lstatus_data(text=False)
        self.assertEqual(LSTATUS, lstatus_values(lstatus_proposal(), columns, types))
        self.assertEqual(LSTATUS, lstatus_values(lstatus_proposal("text"), columns, types))
        self.assertEqual(render(lstatus_proposal(), column_types=types,
                                available_columns=set(columns)),
                         render(lstatus_proposal("text"), column_types=types,
                                available_columns=set(columns)))

    def test_a_code_that_cannot_become_a_number_keeps_the_refusal(self):
        columns, types = lstatus_data(text=False)
        proposal = lstatus_proposal("abc")
        stored, _changes = schema_catalog.match_column_types(proposal, types)
        self.assertEqual(["abc"], stored["bindings"][0]["code_map"][0]["stored_codes"])
        with self.assertRaises(adapter.UnsupportedConstruction) as caught:
            render(proposal, column_types=types, available_columns=set(columns))
        self.assertEqual("Literal 'abc' is string, but source q_work is numeric",
                         str(caught.exception))

    def test_a_text_with_a_space_or_a_leading_zero_stays_unmatched(self):
        columns, types = lstatus_data(text=True, odd=True)
        for codes in ("number", "text"):
            with self.subTest(codes):
                self.assertEqual([None, 2, 3, None, None, 2],
                                 lstatus_values(lstatus_proposal(codes), columns, types))

    def test_a_proposal_whose_types_match_stays_byte_for_byte(self):
        for proposal, types in ((lstatus_proposal("text"), lstatus_data(True)[1]),
                                (lstatus_proposal(), lstatus_data(False)[1]),
                                (keyed(text_weight(False)), STRING)):
            before = json.dumps(proposal, sort_keys=False)
            stored, changes = schema_catalog.match_column_types(proposal, types)
            self.assertIs(proposal, stored)
            self.assertEqual([], changes)
            self.assertEqual(before, json.dumps(stored, sort_keys=False))


class TheCardNoteTests(unittest.TestCase):
    """The NOTES lines of the record of acceptance.json. A record of
    another form gives no line."""

    def test_the_card_says_what_code_changed(self):
        import tempfile  # noqa: PLC0415

        import proposal_review as review  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "acceptance.json").write_text(json.dumps({"column_types": [
                *READ,
                {"column": "q_1", "codes": 3, "kind": "string"},
                {"column": "q_2", "codes": 1, "kind": "numeric"},
                {"column": "bad name", "codes": 3, "kind": "string"},
                {"column": "q_3", "codes": 0, "kind": "string"},
                {"column": "q_4", "codes": 2, "kind": "other"}]}), encoding="utf-8")
            self.assertEqual([
                "The column raw_weight stores text. The code reads it as a number.",
                "The code made 3 codes of q_1 text, because the column is text.",
                "The code made 1 code of q_2 numbers, because the column stores numbers.",
            ], review.column_type_lines(root))
            (root / "acceptance.json").write_text(json.dumps({"status": "accepted"}),
                                                  encoding="utf-8")
            self.assertEqual([], review.column_type_lines(root))


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class TheStataParityTests(unittest.TestCase):
    """Python and the do-file give the same rows for a text weight with no
    key and for a text lstatus column with number codes."""

    def test_python_and_stata_give_the_same_rows(self):
        data = {"raw_weight": ["1.25", " 2 ", "NA", "-99", "", "0.5"],
                "quarter": [1.0, 2.0, 1.0, 2.0, 1.0, 2.0]}
        types = {"raw_weight": "string", "quarter": "numeric"}
        text = ["clear all", "set more off"]
        for name, proposal in (
                ("formula", arithmetic_proposal("weight", {"multiply": [
                    col("raw_weight", "thousands of people"), num(1000)]})),
                ("two operations", two_operations())):
            values, _reads = numbers(proposal, data, types)
            self.assertEqual(numbers(keyed(copy.deepcopy(proposal)), data, types)[0], values)
            block = render(proposal, column_types=types, available_columns=set(data))
            self.assertIn("gen double raw_weight_str_0 = real(strtrim(raw_weight))", block)
            text += [f"* case: {name}", *setup_lines(data, types), block.rstrip("\n"),
                     *assertion_lines("weight", values)]
        columns, types = lstatus_data(text=True)
        values = lstatus_values(lstatus_proposal(), columns, types)
        self.assertEqual(LSTATUS, values)
        block = render(lstatus_proposal(), column_types=types, available_columns=set(columns))
        # The block clears the ages below minlaborage. Each INVENTED age is
        # 19 or more, so the line clears no row.
        text += ["* case: lstatus", *setup_lines(columns, types),
                 "gen byte minlaborage = 15", block.rstrip("\n"),
                 *assertion_lines("lstatus", values)]
        text.append('display "COLUMN_TYPES_PASSED"')
        output = run_stata("\n".join(text) + "\n")
        self.assertIn("\nCOLUMN_TYPES_PASSED\n", output, output[-4000:])


class TheFillSessionTests(WeightRunCase):
    """The Fill session accepts a text weight formula with no key at
    submit. The card shows the rows that are not a number and the note."""

    extra = {"raw_weight": ["1.25", "NA", "-99", "2"]}

    def test_a_formula_with_no_key_is_accepted_at_submit(self):
        script = rf.RunScript()
        script.find_columns["weight"] = ["raw_weight"]
        script.proposals["weight"] = lambda opening: text_weight(False)
        ask, lines, held = self.answers("k", "k", "k", "k", "k", "k", "a", "k", "k")
        code = section_run.run(self.survey, section="SUR", say=lines.append,
                               ask=ask, runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        replies = [reply for record in script.sessions
                   if record.get("kind") == "section_fill_task"
                   for reply in record["replies"]
                   if reply.get("variable") == "weight"
                   or reply.get("status") == "repair_required"]
        self.assertEqual(["accepted"], [reply.get("status") for reply in replies], replies)
        self.assertIn("raw_weight is text, read as a number", text)
        self.assertRegex(text, r"not a number, set to missing +1 ")
        self.assertIn("The column raw_weight stores text. The code reads it as a number.",
                      " ".join(text.split()))
        self.assertIn("weight approved", text)
        attempt = next(path.parent for path in self.survey.rglob("proposal.json")
                       if "weight" in path.parent.parent.parent.name
                       and path.parent.parent.parent.name == "weight")
        stored = json.loads((attempt / "proposal.json").read_text(encoding="utf-8"))
        self.assertEqual("text_to_number", stored["sources"][0]["conversion"])
        receipt = json.loads((attempt / "acceptance.json").read_text(encoding="utf-8"))
        self.assertEqual(READ, receipt["column_types"])


if __name__ == "__main__":
    unittest.main()
