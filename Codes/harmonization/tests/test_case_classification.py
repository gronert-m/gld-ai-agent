"""Tests for the classification: the tree, the free checks, the pairs.

Every facts object here is invented. The wage facts reproduce the
example of design note section 8.1, and the tree must give them B2.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import classification  # noqa: E402


def fact(answer, **grounding):
    return {"answer": answer, **grounding}


def base_facts():
    """A facts object with every answer false and every false
    grounded, the shape of a variable that is nowhere: case F."""
    return {
        "provided_in_data": fact(False, searched=["D1"]),
        "components_in_data": fact(False, searched=["D1"]),
        "asked_in_questionnaire": fact(False, searched=["the index"]),
        "captured_exactly": fact(False, why="never captured"),
        "twins": fact(False),
        "constant_from_identity": fact(False),
    }


def facts_for(case):
    """One facts object per reachable letter."""
    facts = base_facts()
    if case == "H":
        facts["constant_from_identity"] = fact(True)
    elif case == "I":
        facts["provided_in_data"] = fact(True, variable="B3_q2")
        facts["twins"] = fact(True, variables=["B3_q2", "B4_q6"])
    elif case == "B1":
        facts["provided_in_data"] = fact(True, variable="employed")
        facts["components_in_data"] = fact(True,
                                           variables=["B51_q3", "B51_q4"])
        facts["asked_in_questionnaire"] = fact(True, question="B51_q3")
    elif case == "B2":
        facts["provided_in_data"] = fact(True, variable="wage_band")
        facts["asked_in_questionnaire"] = fact(True, question="B53_q15")
    elif case == "E":
        facts["provided_in_data"] = fact(True, variable="wgt")
    elif case == "A":
        facts["components_in_data"] = fact(True, variables=["B4_q5"])
        facts["asked_in_questionnaire"] = fact(True, question="B4_q5")
    elif case == "C":
        facts["components_in_data"] = fact(
            True, variables=["B51_q1", "B51_q2", "B51_q3"])
        facts["asked_in_questionnaire"] = fact(True, question="B51_q1")
    elif case == "D":
        facts["asked_in_questionnaire"] = fact(True, question="B6_q2")
    return facts


# The example of note section 8.1, word for word where it matters.
WAGE_FACTS = {
    "provided_in_data": {"answer": True, "variable": "wage_band",
                         "quote": "Weekly wage bracket"},
    "components_in_data": {"answer": False, "searched": ["D3", "D5"]},
    "asked_in_questionnaire": {"answer": True, "question": "B53_q15",
                               "quote": "Weekly wage..."},
    "captured_exactly": {"answer": False, "why": "12 brackets"},
    "twins": {"answer": False},
    "constant_from_identity": {"answer": False},
}


class TestDeriveCase(unittest.TestCase):
    def test_every_letter_is_reachable(self):
        reached = {classification.derive_case(facts_for(case))
                   for case in classification.CASES}
        self.assertEqual(reached, set(classification.CASES))
        for case in classification.CASES:
            self.assertEqual(classification.derive_case(facts_for(case)),
                             case)

    def test_the_tree_table_names_every_case(self):
        letters = {row["case"] for row in classification.DECISION_TREE}
        self.assertEqual(letters, set(classification.CASES))

    def test_the_bracket_wage_facts_give_b2(self):
        self.assertEqual(classification.derive_case(WAGE_FACTS), "B2")

    def test_a_missing_fact_raises_and_names_it(self):
        facts = base_facts()
        del facts["twins"]
        with self.assertRaises(ValueError) as caught:
            classification.derive_case(facts)
        self.assertIn("missing the fact twins", str(caught.exception))

    def test_an_unanswered_fact_raises(self):
        facts = base_facts()
        facts["twins"] = {"answer": "maybe"}
        with self.assertRaises(ValueError) as caught:
            classification.derive_case(facts)
        self.assertIn("no true-or-false answer", str(caught.exception))

    def test_a_constant_with_a_data_source_is_contradictory(self):
        facts = facts_for("H")
        facts["provided_in_data"] = fact(True, variable="year")
        with self.assertRaises(ValueError) as caught:
            classification.derive_case(facts)
        self.assertIn("contradictory", str(caught.exception))

    def test_twins_with_nothing_in_the_data_is_contradictory(self):
        facts = base_facts()
        facts["twins"] = fact(True, variables=["a", "b"])
        with self.assertRaises(ValueError) as caught:
            classification.derive_case(facts)
        self.assertIn("contradictory", str(caught.exception))

    def test_true_answers_without_names_raise(self):
        for name, grounding in (
                ("provided_in_data", {}),
                ("components_in_data", {}),
                ("asked_in_questionnaire", {})):
            facts = base_facts()
            facts[name] = fact(True, **grounding)
            with self.assertRaises(ValueError) as caught:
                classification.derive_case(facts)
            self.assertIn(name, str(caught.exception))

    def test_one_twin_name_is_too_few(self):
        facts = facts_for("I")
        facts["twins"] = fact(True, variables=["B4_q6"])
        with self.assertRaises(ValueError) as caught:
            classification.derive_case(facts)
        self.assertIn("fewer than two", str(caught.exception))

    def test_an_unknown_fact_raises(self):
        facts = base_facts()
        facts["asked_nicely"] = fact(True)
        with self.assertRaises(ValueError) as caught:
            classification.derive_case(facts)
        self.assertIn("unknown facts", str(caught.exception))


# The invented inventory and index the free checks run against.
INVENTORY = {"wage_band": "Weekly wage bracket",
             "B3_q2": "Marital status of the head's family",
             "B4_q6": "Current marital status"}
INDEX = {"entries": [
    {"id": "B53_q15", "text": "Weekly wage  last week, in brackets",
     "page": 31},
    {"id": "B4_q6", "text": "Current marital status?", "page": 12},
]}


class TestVerifyFacts(unittest.TestCase):
    def test_correct_facts_pass(self):
        classification.verify_facts(WAGE_FACTS, INDEX, INVENTORY)

    def test_the_quote_match_folds_case_and_whitespace(self):
        facts = dict(WAGE_FACTS)
        facts["asked_in_questionnaire"] = fact(
            True, question="B53_q15", quote="WEEKLY   wage last")
        classification.verify_facts(facts, INDEX, INVENTORY)

    def test_a_wrong_quote_refuses(self):
        facts = dict(WAGE_FACTS)
        facts["provided_in_data"] = fact(True, variable="wage_band",
                                         quote="Monthly wage bracket")
        with self.assertRaises(ValueError) as caught:
            classification.verify_facts(facts, INDEX, INVENTORY)
        self.assertIn("does not match the real label or question text",
                      str(caught.exception))

    def test_a_missing_variable_refuses(self):
        facts = dict(WAGE_FACTS)
        facts["provided_in_data"] = fact(True, variable="wage_bands",
                                         quote="Weekly wage bracket")
        with self.assertRaises(ValueError) as caught:
            classification.verify_facts(facts, INDEX, INVENTORY)
        self.assertIn("the variable wage_bands, which is not in the "
                      "inventory", str(caught.exception))

    def test_a_missing_question_refuses(self):
        facts = dict(WAGE_FACTS)
        facts["asked_in_questionnaire"] = fact(True, question="B53_q16",
                                               quote="Weekly wage...")
        with self.assertRaises(ValueError) as caught:
            classification.verify_facts(facts, INDEX, INVENTORY)
        self.assertIn("the question B53_q16, which is not in the question "
                      "index", str(caught.exception))

    def test_a_false_without_a_searched_list_refuses(self):
        facts = dict(WAGE_FACTS)
        facts["components_in_data"] = fact(False)
        with self.assertRaises(ValueError) as caught:
            classification.verify_facts(facts, INDEX, INVENTORY)
        self.assertIn("components_in_data is false but carries no "
                      "searched list", str(caught.exception))

    def test_a_false_captured_exactly_needs_a_why(self):
        facts = dict(WAGE_FACTS)
        facts["captured_exactly"] = fact(False)
        with self.assertRaises(ValueError) as caught:
            classification.verify_facts(facts, INDEX, INVENTORY)
        self.assertIn("captured_exactly is false but does not say why",
                      str(caught.exception))

    def test_a_quote_with_nothing_to_match_refuses(self):
        facts = dict(WAGE_FACTS)
        facts["captured_exactly"] = fact(False, why="12 brackets",
                                         quote="Weekly wage bracket")
        with self.assertRaises(ValueError) as caught:
            classification.verify_facts(facts, INDEX, INVENTORY)
        self.assertIn("names no variable and no question",
                      str(caught.exception))

    def test_every_fault_is_named_at_once(self):
        facts = dict(WAGE_FACTS)
        facts["provided_in_data"] = fact(True, variable="wage_bands")
        facts["components_in_data"] = fact(False)
        with self.assertRaises(ValueError) as caught:
            classification.verify_facts(facts, INDEX, INVENTORY)
        said = str(caught.exception)
        self.assertIn("wage_bands", said)
        self.assertIn("searched list", said)

    def test_the_index_and_inventory_shapes_are_flexible(self):
        flat_index = {"B53_q15": "Weekly wage last week, in brackets"}
        rows = [{"variable": "wage_band", "label": "Weekly wage bracket"}]
        facts = dict(WAGE_FACTS)
        classification.verify_facts(facts, flat_index, rows)


class TestFrozenSchemas(unittest.TestCase):
    """The four schema files compile, and the note's example object
    fits the classification schema."""

    def test_the_four_schemas_compile(self):
        import json

        import jsonschema

        schemas = HERE.parent / "schemas"
        for name in ("variable-card.schema.json",
                     "classification.schema.json",
                     "coding-answer.schema.json",
                     "variable-contract.schema.json"):
            schema = json.loads((schemas / name).read_text(
                encoding="utf-8"))
            jsonschema.Draft7Validator.check_schema(schema)

    def test_the_wage_example_fits_the_classification_schema(self):
        import json

        import jsonschema

        schema = json.loads(
            (HERE.parent / "schemas" / "classification.schema.json"
             ).read_text(encoding="utf-8"))
        obj = {"variable": "wage", "facts": WAGE_FACTS,
               "expected_transforms": [
                   {"type": "imputation",
                    "why": "a point must be picked inside each bracket"}],
               "sure": True, "note": ""}
        jsonschema.validate(obj, schema)

    def test_an_extra_fact_field_is_refused_by_the_schema(self):
        import json

        import jsonschema

        schema = json.loads(
            (HERE.parent / "schemas" / "classification.schema.json"
             ).read_text(encoding="utf-8"))
        facts = {name: dict(value) for name, value in WAGE_FACTS.items()}
        facts["twins"]["case"] = "I"
        obj = {"variable": "wage", "facts": facts,
               "expected_transforms": [], "sure": True, "note": ""}
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(obj, schema)

    def test_contract_source_has_a_strict_auditable_shape(self):
        import json

        import jsonschema

        schema = json.loads(
            (HERE.parent / "schemas" / "classification.schema.json"
             ).read_text(encoding="utf-8"))
        obj = {"variable": "wage", "facts": WAGE_FACTS,
               "expected_transforms": [], "sure": True, "note": "",
               "contract_source": {
                   "option": "age_band_years",
                   "variables": ["wage_band"],
                   "higher_priority": [{
                       "option": "exact_age_years",
                       "status": "unavailable",
                       "searched": ["inventory labels", "question index"],
                       "why": "No exact-age item was found.",
                   }]}}
        jsonschema.validate(obj, schema)
        obj["contract_source"]["higher_priority"][0]["searched"] = []
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(obj, schema)


class TestValidPairs(unittest.TestCase):
    def test_the_pairs_table(self):
        blocked = {case for case, allowed
                   in classification.VALID_PAIRS.items() if not allowed}
        self.assertEqual(blocked, {"D", "F", "H"})
        self.assertEqual(set(classification.VALID_PAIRS),
                         set(classification.CASES))

    def test_a_blocked_case_with_a_transform_refuses(self):
        transform = [{"type": "lookup", "detail": {}}]
        for case in ("D", "F", "H"):
            with self.assertRaises(ValueError) as caught:
                classification.check_transforms_allowed(case, transform)
            self.assertIn(f"the case {case} never carries a transform",
                          str(caught.exception))

    def test_the_other_cases_and_empty_lists_pass(self):
        transform = [{"type": "imputation", "detail": {}}]
        for case in ("A", "B1", "B2", "C", "E", "I"):
            classification.check_transforms_allowed(case, transform)
        for case in classification.CASES:
            classification.check_transforms_allowed(case, [])

    def test_an_unknown_case_refuses(self):
        with self.assertRaises(ValueError):
            classification.check_transforms_allowed("G", [])


if __name__ == "__main__":
    unittest.main()
