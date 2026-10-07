"""The translator (compare_translate.py) and the fidelity gate
(compare_gate.py) of harmonize-compare, part B, in both directions.

Added (2026-10-07, harmonize-compare, part B). The translator turns a block
in a closed form into a draft, and refuses every other block with a reason.
The gate builds a code card only when the draft gives the reference result
on the reference rows. Every survey, name and number here is invented
(compare_fixtures.py). The tests make no model call and no network call.
"""
from __future__ import annotations

import itertools
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import compare_fixtures as fx  # noqa: E402
import compare_gate  # noqa: E402
import compare_logic  # noqa: E402
import compare_plan  # noqa: E402
import compare_translate as tr  # noqa: E402
import proposal_executor  # noqa: E402

GLD = {"lstatus", "age", "minlaborage", "ed_mod_age", "relationcs", "male",
       "urban", "subnatid1", "ocusec", "marital", "school", "survey",
       "int_year"}


def draft(variable: str, block: str, *, raw=("Sex", "Region", "Sector", "Code"),
          codes=(1, 2, 3, 4, 97, 98), later: str = "") -> dict:
    return tr.translate(
        variable, compare_logic.logical_lines(block),
        compare_logic.logical_lines(later) if later else [],
        raw_names=set(raw), gld_names=GLD | {variable},
        codes_of=lambda _name: list(codes))


class TranslatorTests(unittest.TestCase):

    def test_a_constant(self):
        found = draft("survey", 'gen survey = "LFS"\nlabel var survey "Survey"\n')
        self.assertEqual("constant", found["form"])
        self.assertEqual("LFS", found["value"])
        self.assertEqual({"always": True}, found["scope"])

    def test_a_copy_with_a_scope_of_gld_variables(self):
        found = draft("relationcs", "gen relationcs = Code\n"
                      "replace relationcs = . if lstatus != 1\n")
        self.assertEqual(("copy", "Code"), (found["form"], found["source"]))
        self.assertEqual({"input": {"gld_variable": "lstatus"}, "operator": "eq",
                          "value": 1}, found["scope"])
        self.assertEqual(["lstatus"], found["dependencies"])

    def test_a_recode_keeps_the_other_reference_codes_and_lists_missing_codes(self):
        found = draft("ocusec", "gen byte ocusec = Sector\n"
                      "recode ocusec (2 3 4=2) (97 98=.)\n")
        self.assertEqual("recode", found["form"])
        self.assertEqual([{"source_codes": [1], "target": 1},
                          {"source_codes": [2, 3, 4], "target": 2}],
                         found["mapping"])
        self.assertEqual([97, 98], found["missing_codes"])

    def test_a_recode_of_a_range_with_a_test_on_gen(self):
        found = draft("marital", "gen marital = Code if inrange(Code, 1, 3)\n"
                      "recode marital (1/2=1)\n")
        self.assertEqual([{"source_codes": [1, 2], "target": 1},
                          {"source_codes": [3], "target": 3}], found["mapping"])
        self.assertEqual([4, 97, 98], found["missing_codes"])

    def test_a_chain_expands_inrange_over_the_reference_codes_and_a_later_line_wins(self):
        found = draft("urban", "gen urban = .\n"
                      "replace urban = 1 if inrange(Code, 1, 3)\n"
                      "replace urban = 0 if Code == 3\n")
        self.assertEqual("chain", found["form"])
        self.assertEqual([{"source_codes": [1, 2], "target": 1},
                          {"source_codes": [3], "target": 0}], found["mapping"])
        # Codes 4, 97 and 98 get no value in the reference: they are missing.
        self.assertEqual([4, 97, 98], found["missing_codes"])

    def test_a_chain_of_texts(self):
        found = draft("subnatid1", 'gen subnatid1 = ""\n'
                      'replace subnatid1 = "1 - North" if Region == 1\n',
                      codes=(1, 2))
        self.assertEqual([{"source_codes": [1], "target": "1 - North"}],
                         found["mapping"])

    def test_a_later_line_that_repeats_a_test_adds_no_clause(self):
        found = draft("ocusec", "gen byte ocusec = Sector\n"
                      "replace ocusec = . if lstatus != 1 | age < minlaborage\n",
                      later="replace ocusec = . if ( age < minlaborage & "
                            "!missing(age) )\n")
        self.assertEqual(
            {"all": [{"any": [{"left": {"gld_variable": "minlaborage"},
                               "operator": "le",
                               "right": {"gld_variable": "age"}},
                              {"input": {"gld_variable": "age"},
                               "operator": "eq", "value": None}]},
                     {"input": {"gld_variable": "lstatus"}, "operator": "eq",
                      "value": 1}]}, found["scope"])
        self.assertNotIn('"not"', json.dumps(found["scope"]))

    def test_the_refusals_name_the_line(self):
        cases = {
            "by": ("relationcs", "gen relationcs = Code\nbys hhid: replace "
                   "relationcs = . if lstatus != 1\n", "groups the rows"),
            "macro": ("survey", "gen survey = \"`name'\"\n", "macro"),
            "helper": ("male", "gen male = helper\n", "not a raw column"),
            "top code": ("relationcs", "gen relationcs = Code\nreplace relationcs "
                         "= 98 if relationcs > 98\n", "reads the variable itself"),
            "value after clear": ("urban", "gen urban = .\nreplace urban = . if "
                                  "lstatus != 1\nreplace urban = 1 if Code == 1\n",
                                  "after a line that clears values"),
            "raw scope": ("relationcs", "gen relationcs = Code\nreplace relationcs "
                          "= . if Sex == 0\n", "clears values with a test that "
                          "reads a raw column"),
            "a new value": ("relationcs", "gen relationcs = Code\nreplace "
                            "relationcs = 5 if lstatus == 1\n",
                            "replaces a value that is not missing"),
            "missing only": ("school", "gen school = .\nreplace school = . if "
                             "age < ed_mod_age\n", "leaves the variable missing"),
            "two inputs": ("urban", "gen urban = .\nreplace urban = 1 if Code == 1"
                           " | Sex == 1\n", "more than one raw input"),
            "missing gets a value": ("urban", "gen urban = .\nreplace urban = 1 if "
                                     "Code != 2\n", "gives a value to a missing"),
            "tostring": ("ocusec", "tostring Code, gen(ocusec) format(%04.0f)\n",
                         "tostring"),
            "self in scope": ("male", "gen male = 1\nreplace male = . if age < male\n",
                              "reads the variable itself"),
            "an if command": ("male", "gen male = .\nif 1 {\nreplace male = 1 "
                              "if Sex == 1\n}\n", "uses if"),
            "a loop": ("male", "gen male = .\nforeach v in 1 2 {\n}\n",
                       "uses foreach"),
            "duplicates": ("male", "gen male = Sex\nduplicates drop\n",
                           "uses duplicates"),
        }
        for name, (variable, block, words) in cases.items():
            with self.subTest(case=name):
                with self.assertRaises(tr.NotTranslatable) as caught:
                    draft(variable, block)
                self.assertIn(words, str(caught.exception))

    def test_a_raw_input_with_no_listed_codes_is_refused(self):
        with self.assertRaises(tr.NotTranslatable) as caught:
            tr.translate("male", compare_logic.logical_lines(
                "gen male = Sex\nrecode male (2=0)\n"), [], raw_names={"Sex"},
                gld_names=GLD, codes_of=lambda _name: None)
        self.assertIn("cannot list the codes of Sex", str(caught.exception))


class StataMissingTests(unittest.TestCase):
    """The scope keeps a row exactly when Stata keeps it: the executor of the
    run, on every combination of values with blanks."""

    TESTS = ["age < minlaborage", "age > 64", "age >= 15 & !mi(age)",
             "lstatus != 1 | age < minlaborage", "!inrange(age, 15, 64)",
             "inlist(lstatus, 2, 3)", "age <= minlaborage", "15 > age",
             "mi(lstatus) | lstatus == 3", "!(age < 15 | lstatus == 1)",
             "minlaborage >= age", "age == minlaborage", "!inlist(lstatus, 1)"]

    def test_each_test_keeps_the_rows_that_stata_keeps(self):
        values = {"age": [10, 15, 64, 65, None], "minlaborage": [15, None],
                  "lstatus": [1, 2, 3, None]}
        rows = list(itertools.product(*values.values()))
        columns = {name: [row[index] for row in rows]
                   for index, name in enumerate(values)}
        for test in self.TESTS:
            with self.subTest(test=test):
                found = draft("survey", f"gen survey = \"LFS\"\n"
                              f"replace survey = \"\" if {test}\n")
                parts = tr.proposal_parts(
                    "survey", found, source_column=None, source_kind=None,
                    target_kind="string",
                    revisions={name: "d" * 64 for name in found["dependencies"]},
                    reference="an invented block", unmapped="missing_and_flag")
                proposal = tr.apply_parts(
                    compare_gate.gate_frame("survey", "XYZ_2031_LFS"), parts)
                executed = proposal_executor.execute_variable(
                    proposal, {"row": list(range(len(rows)))},
                    dependency_columns={name: columns[name]
                                        for name in found["dependencies"]},
                    dependency_revisions={name: "d" * 64
                                          for name in found["dependencies"]})
                got = executed.result.after["survey"]
                tree = tr.parse_test(test)
                want = [None if tr.stata_value(
                    tree, lambda name, r=row: dict(zip(values, r))[name]) else "LFS"
                        for row in rows]
                self.assertEqual(want, got)
                self.assertNotIn('"not"', json.dumps(found["scope"]))


def write_harmonized(pair: fx.Pair, *, flip: int = 0, drop: int = 0) -> Path:
    """The reference harmonized file of the invented pair: pid as the pid
    block builds it, and male, urban and int_year as the reference blocks
    give them. ``flip`` changes male in that many rows, and ``drop`` leaves
    that many rows out (as a sample rule of the assembly would)."""
    import pandas as pd  # noqa: PLC0415

    frame = fx.base_frame()
    frame = frame[frame["Age"].notna()].reset_index(drop=True)
    pid = [f"{hh:05.0f}-{int(member)}" for hh, member
           in zip(frame["HH_ID"], frame["MemberNo"])]
    male = [1.0 if sex == 1 else 0.0 for sex in frame["Sex"]]
    for row in range(flip):
        male[row] = 1.0 - male[row]
    out = pd.DataFrame({
        "pid": pid, "male": male,
        "urban": [1.0 if code == 1 else 0.0 for code in frame["Urban_Rural"]],
        "int_year": frame["Year"].tolist(),
    }).iloc[drop:]
    gld = pair.reference / "XYZ_2030_LFS_V01_M_V02_A_GLD"
    path = gld / "Data" / "Harmonized" / "XYZ_2030_LFS_V01_M_V02_A_GLD_ALL.dta"
    fx.write_dta(out, path, {}, {})
    return path


class GateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def cards(self, result) -> dict[str, dict]:
        return {entry["variable"]: entry["card"] for entry in result.variables}

    def test_a_matching_draft_gets_a_code_card(self):
        pair = fx.make_pair(self.root)
        write_harmonized(pair)
        result = fx.run_compare(pair)
        cards = self.cards(result)
        for variable in ("male", "urban", "int_year"):
            self.assertEqual("code", cards[variable]["source"], cards[variable])
            gate = cards[variable]["gate"]
            self.assertEqual(("pass", 2000, 2000), (gate["status"], gate["rows"],
                                                    gate["agree"]))
        self.assertEqual("recode", cards["male"]["draft"]["form"])
        self.assertEqual("Sex", cards["male"]["draft"]["new_source"])
        self.assertIn("lines", cards["male"]["draft"]["reference"])
        self.assertEqual(3, result.counts()["card_by_code"])
        # A reusable variable that the harmonized file does not hold goes to
        # its agent, and the gate names it.
        self.assertEqual("agent", cards["marital"]["source"])
        self.assertIn("The reference harmonized file has no marital.",
                      cards["marital"]["why"])
        self.assertIn("marital", result.gate["refused"])

    def test_a_draft_whose_result_differs_is_refused(self):
        pair = fx.make_pair(self.root)
        write_harmonized(pair, flip=20)
        result = fx.run_compare(pair)
        card = self.cards(result)["male"]
        self.assertEqual("agent", card["source"])
        self.assertEqual("fail", card["gate"]["status"])
        self.assertEqual(1980, card["gate"]["agree"])
        self.assertIn("The fidelity gate refused the draft. 1,980 of 2,000 "
                      "reference rows agree (99.00%).", card["why"])
        self.assertEqual("code", self.cards(result)["urban"]["source"])

    def test_rows_that_the_harmonized_file_leaves_out_are_not_compared(self):
        pair = fx.make_pair(self.root)
        write_harmonized(pair, drop=10)
        result = fx.run_compare(pair)
        card = self.cards(result)["male"]
        self.assertEqual("code", card["source"])
        self.assertEqual(1990, card["gate"]["rows"])

    def test_no_harmonized_file_sends_every_reusable_variable_to_its_agent(self):
        result = fx.run_compare(fx.make_pair(self.root))
        self.assertEqual(0, result.counts()["card_by_code"])
        self.assertIn("has no harmonized file", result.gate["problem"])
        card = self.cards(result)["male"]
        self.assertEqual("agent", card["source"])
        self.assertTrue(card["why"].startswith("The fidelity gate cannot run:"))
        self.assertEqual("recode", card["draft"]["form"])

    def test_a_variable_that_needs_questionnaire_evidence_goes_to_its_agent(self):
        pair = fx.make_pair(self.root)
        write_harmonized(pair)
        cards = self.cards(fx.run_compare(pair))
        for variable in ("educat7", "literacy", "educat_orig", "ed_mod_age"):
            self.assertEqual({"source": "agent", "why": compare_plan.QUESTIONNAIRE_WHY,
                              "draft": None}, cards[variable])

    def test_a_variable_that_the_reference_leaves_missing_goes_to_its_agent(self):
        pair = fx.make_pair(self.root)
        write_harmonized(pair)
        result = fx.run_compare(pair)
        entry = next(item for item in result.variables
                     if item["variable"] == "school")
        self.assertEqual("review", entry["class"])
        self.assertEqual("agent", entry["card"]["source"])

    def test_the_gate_reads_the_reference_result_and_never_the_answer_key(self):
        """The gate opens the harmonized file of survey 1. No file of the new
        year's GLD folder (its do-file and its harmonized file are the answer
        key) is opened."""
        from unittest import mock  # noqa: PLC0415

        import compare_inventory  # noqa: PLC0415

        pair = fx.make_pair(self.root)
        reference = write_harmonized(pair)
        answer = (pair.new_gld / "Data" / "Harmonized"
                  / "XYZ_2031_LFS_V01_M_V01_A_GLD_ALL.dta")
        answer.write_bytes(reference.read_bytes())
        opened: list[Path] = []
        real = compare_inventory._read

        def read(path, **options):
            opened.append(Path(path))
            return real(path, **options)

        with mock.patch.object(compare_inventory, "_read", read):
            result = fx.run_compare(pair)
        self.assertEqual(3, result.counts()["card_by_code"])
        resolved = [path.resolve() for path in opened]
        self.assertIn(reference.resolve(), resolved)
        new_gld = pair.new_gld.resolve()
        for path in resolved:
            self.assertFalse(path.is_relative_to(new_gld), path)

    def test_the_plan_holds_codes_and_no_data_row(self):
        pair = fx.make_pair(self.root)
        write_harmonized(pair)
        result = fx.run_compare(pair)
        folder = Path(self._tmp.name) / "out"
        compare_plan.write(result, folder)
        plan = json.loads((folder / "plan.json").read_text())
        entry = next(item for item in plan["variables"]
                     if item["variable"] == "male")
        self.assertEqual({"form", "strategy", "source", "new_source", "scope",
                          "dependencies", "mapping", "missing_codes", "reference"},
                         set(entry["card"]["draft"]))
        self.assertEqual({"status", "rows", "agree", "share", "text"},
                         set(entry["card"]["gate"]))
        self.assertNotIn("00001-", (folder / "plan.json").read_text())
        report = (folder / "report.md").read_text()
        self.assertIn("## 2a. The cards of the reusable variables", report)
        self.assertIn("| male | DEM | code | recode |", report)


if __name__ == "__main__":
    unittest.main()
