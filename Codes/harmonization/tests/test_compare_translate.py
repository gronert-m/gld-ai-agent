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
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import compare_fixtures as fx  # noqa: E402
import compare_gate  # noqa: E402
import compare_logic  # noqa: E402
import compare_plan  # noqa: E402
import compare_translate as tr  # noqa: E402
import proposal_executor  # noqa: E402
import schema_catalog  # noqa: E402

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


def write_harmonized(pair: fx.Pair, *, flip: int = 0, drop: int = 0,
                     change=None, extra=None) -> Path:
    """The reference harmonized file of the invented pair: pid as the pid
    block builds it, and male, urban and int_year as the reference blocks
    give them. ``flip`` changes male in that many rows, and ``drop`` leaves
    that many rows out (as a sample rule of the assembly would).

    CHANGED (2026-10-09, compare industry_orig): ``change`` is the
    ``ref_change`` of the pair, so the file reads the same reference rows.
    ``extra(frame)`` gives more GLD columns, for example industry_orig. With
    neither, the file is the file of before."""
    import pandas as pd  # noqa: PLC0415

    frame = fx.base_frame()
    if change is not None:
        frame = change(frame, {}, {})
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
        **(extra(frame) if extra is not None else {}),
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


# ---------------------------------------------------------------------------
# industry_orig keeps each source code (2026-10-09)
# ---------------------------------------------------------------------------

# Added (2026-10-09, compare industry_orig). The owner, 2026-10-09: "Build,
# push after checks", with the rule of 2026-09-27: "Zero is preserved unless
# cited source documentation identifies it as missing". The output schema of
# industry_orig needs a domain, and the reused draft had none, so the gate
# refused every industry_orig draft. Every code and name here is invented.
PARTS = ("construction", "sources", "scope_applies_if", "dependencies",
         "dependency_revisions", "evidence")
KEEP_ZERO = {"selected_source_id": "Industry", "preserve_original_codes": True,
             "zero_handling": {
                 "treatment": "preserve_as_observed_code",
                 "evidence_refs": [tr.EVIDENCE_ID],
                 "explanation": "The reference keeps each source code, so a "
                                "zero code stays a code."}}


def chain_block(targets: dict[int, str]) -> str:
    """A chain block of industry_orig over the raw column Industry."""
    lines = ['gen industry_orig = ""']
    lines += [f'replace industry_orig = "{target}" if Industry == {code}'
              for code, target in targets.items()]
    return "\n".join(lines) + "\n"


def industry(block: str, *, column: str | None = "Industry",
             codes=(0, 111, 4711)) -> tuple[dict, dict, dict]:
    """The draft, the parts and the gate proposal of one industry_orig
    block. ``column`` is the source column of the proposal: the reference
    name in the gate, the new name in the run."""
    found = draft("industry_orig", block, raw=("Industry",), codes=codes)
    parts = tr.proposal_parts(
        "industry_orig", found, source_column=column, source_kind="numeric",
        target_kind=proposal_executor._target_kind("industry_orig"),
        revisions={name: "d" * 64 for name in found["dependencies"]},
        reference="an invented block",
        unmapped=schema_catalog.recode_unmapped_rule("industry_orig"))
    proposal = tr.apply_parts(
        compare_gate.gate_frame("industry_orig", "XYZ_2031_LFS"), parts)
    return found, parts, proposal


def run(proposal: dict, column: str, values: list) -> list:
    """The industry_orig values of a proposal on invented rows. Every row
    is employed."""
    executed = proposal_executor.execute_variable(
        proposal, {column: values}, copy_inputs=False, dependency_columns={},
        dependency_revisions={}, approved_columns={"lstatus": [1] * len(values)},
        column_types={column: "numeric"})
    return executed.result.after["industry_orig"]


class IndustryOriginalTests(unittest.TestCase):
    """The domain part of a reused industry_orig draft, in both
    directions."""

    def test_a_copy_names_its_source_and_keeps_code_zero(self):
        _found, parts, proposal = industry("gen industry_orig = Industry\n")
        self.assertEqual(KEEP_ZERO, parts["domain"])
        self.assertEqual(KEEP_ZERO, proposal["domain"])
        self.assertEqual("Industry", proposal["construction"]["source_id"])
        self.assertEqual([tr.EVIDENCE_ID],
                         [item["id"] for item in proposal["evidence"]])
        schema_catalog.validate_proposal(proposal, available_columns={"Industry"})
        self.assertEqual(["0", "111", None, "4711"],
                         run(proposal, "Industry", [0, 111, None, 4711]))

    def test_the_run_names_the_new_source(self):
        """The run passes the new name of the source (draft new_source)."""
        found, parts, proposal = industry("gen industry_orig = Industry\n",
                                          column="Branch_new")
        self.assertEqual("Industry", found["source"])
        self.assertEqual("Branch_new", parts["domain"]["selected_source_id"])
        self.assertEqual("Branch_new", proposal["construction"]["source_id"])
        schema_catalog.validate_proposal(proposal,
                                         available_columns={"Branch_new"})
        self.assertEqual(["0", "4711"], run(proposal, "Branch_new", [0, 4711]))

    def test_a_chain_that_keeps_zero_validates(self):
        for name, targets in {
                "every code": {0: "0", 111: "111", 4711: "4711"},
                "another code missing": {0: "0", 111: "111"}}.items():
            with self.subTest(case=name):
                _found, _parts, proposal = industry(chain_block(targets))
                schema_catalog.validate_proposal(
                    proposal, available_columns={"Industry"})
                self.assertEqual("0", run(proposal, "Industry", [0])[0])

    # CHANGED (2026-10-27, check audit): the agreement refusals of the zero
    # treatment of industry_orig are gone. The test was
    # test_a_draft_that_makes_zero_missing_or_changes_it_is_refused, and it
    # asserted the refusals "Zero missing-code treatment and selected source
    # disagree" and "Observed zero must be mapped to a preserved zero code",
    # and a stop of the executor. Now the draft validates and runs as the
    # reference do-file does. The checker counts a lost zero
    # (original_industry_zero, review). Owner, 2026-10-26: "Stop being so
    # anal."
    def test_a_draft_that_makes_zero_missing_or_changes_it_runs_as_the_reference(self):
        cases = {
            "zero missing": ({111: "111", 4711: "4711"}, [None, "111"]),
            "zero mapped": ({0: "9999", 111: "111", 4711: "4711"}, ["9999", "111"]),
        }
        for name, (targets, values) in cases.items():
            with self.subTest(case=name):
                _found, _parts, proposal = industry(chain_block(targets))
                schema_catalog.validate_proposal(
                    proposal, available_columns={"Industry"})
                self.assertEqual(values, run(proposal, "Industry", [0, 111]))

    def test_a_constant_industry_orig_gets_no_domain_and_no_new_refusal(self):
        """No source column gives no domain part. proposal_parts raises no
        new error, so the gate still gives a fail and no crash."""
        found = draft("industry_orig", 'gen industry_orig = "0111"\n')
        parts = tr.proposal_parts(
            "industry_orig", found, source_column=None, source_kind=None,
            target_kind="string", revisions={}, reference="an invented block",
            unmapped=schema_catalog.recode_unmapped_rule("industry_orig"))
        self.assertNotIn("domain", parts)
        proposal = tr.apply_parts(
            compare_gate.gate_frame("industry_orig", "XYZ_2031_LFS"), parts)
        self.assertEqual({}, proposal["domain"])

    def test_the_other_code_card_drafts_do_not_change(self):
        blocks = {
            "male": ("gen male = Sex\nrecode male (2=0)\n", "Sex", "numeric"),
            "urban": ("gen urban = .\nreplace urban = 1 if Code == 1\n"
                      "replace urban = 0 if Code == 2\n", "Code", "numeric"),
            "int_year": ("gen int_year = Code\n", "Code", "numeric"),
            "survey": ('gen survey = "LFS"\n', None, "string"),
            "occup_orig": ("gen occup_orig = Code\n", "Code", "string"),
        }
        for variable, (block, column, target) in blocks.items():
            with self.subTest(variable=variable):
                found = draft(variable, block, codes=(1, 2))
                parts = tr.proposal_parts(
                    variable, found, source_column=column, source_kind="numeric",
                    target_kind=target, revisions={},
                    reference="an invented block", unmapped="missing_and_flag")
                self.assertEqual(set(PARTS), set(parts))
                frame = compare_gate.gate_frame("survey", "XYZ_2031_LFS")
                self.assertEqual({}, tr.apply_parts(frame, parts)["domain"])


def zeros(frame, _labels, _values):
    """The reference rows with the invented code 0 in every 50th row."""
    frame = frame.copy()
    frame.loc[frame.index % 50 == 0, "Industry"] = 0.0
    return frame


def industry_column(targets: dict[int, str] | None = None):
    """The reference industry_orig of the harmonized file: each code as
    text (a copy), or the targets of a chain (a code with no target is
    blank)."""
    def extra(frame):
        codes = [int(code) for code in frame["Industry"]]
        if targets is None:
            return {"industry_orig": [str(code) for code in codes]}
        return {"industry_orig": [targets.get(code, "") for code in codes]}
    return extra


class IndustryOriginalGateTests(unittest.TestCase):
    """harmonize-compare on an invented pair whose Industry has code 0."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def compare(self, block: str | None, targets: dict[int, str] | None):
        text = fx.DO_FILE
        if block is not None:
            old = "*<_industry_orig_>\n\tgen industry_orig = Industry\n"
            self.assertIn(old, text)
            text = text.replace(old, "*<_industry_orig_>\n" + block)
        pair = fx.make_pair(self.root, ref_change=zeros, do_text=text)
        write_harmonized(pair, change=zeros, extra=industry_column(targets))
        seen: list[dict] = []
        real = tr.apply_parts

        def spy(frame, parts):
            proposal = real(frame, parts)
            if proposal.get("variable") == "industry_orig":
                seen.append(proposal)
            return proposal

        with mock.patch.object(compare_gate.translate, "apply_parts", spy):
            result = fx.run_compare(pair)
        cards = {entry["variable"]: entry["card"] for entry in result.variables}
        return result, cards, seen

    def test_a_copy_with_code_zero_gets_a_code_card(self):
        result, cards, seen = self.compare(None, None)
        card = cards["industry_orig"]
        self.assertEqual("code", card["source"], card)
        self.assertEqual(("pass", 2000, 2000), (card["gate"]["status"],
                                                card["gate"]["rows"],
                                                card["gate"]["agree"]))
        self.assertEqual("copy", card["draft"]["form"])
        self.assertEqual("Industry", card["draft"]["new_source"])
        # The gate proposal names the source of the reference year.
        self.assertEqual(1, len(seen))
        self.assertEqual(KEEP_ZERO, seen[0]["domain"])
        self.assertEqual(4, result.counts()["card_by_code"])
        for variable in ("male", "urban", "int_year"):
            self.assertEqual("code", cards[variable]["source"])

    # CHANGED (2026-10-27, check audit): the zero agreement refusals are
    # gone, so the draft no longer fails its local validation in the
    # fidelity gate. The test was
    # test_a_reference_that_makes_zero_missing_or_changes_it_goes_to_its_agent,
    # and it asserted the source "agent", the gate status fail with "The
    # industry_orig proposal failed local validation", and 3 cards by code.
    # Now the gate compares the rows, every row agrees with the reference,
    # and code builds the card (4 cards by code). The card of the run then
    # shows the review of a lost zero. Owner, 2026-10-26: "Stop being so
    # anal."
    def test_a_reference_that_makes_zero_missing_or_changes_it_goes_to_code(self):
        others = {code: str(code) for code in fx.INDUSTRY}
        cases = {"zero missing": others,
                 "zero mapped": {0: "9999", **others}}
        for name, targets in cases.items():
            with self.subTest(case=name):
                result, cards, seen = self.compare(chain_block(targets), targets)
                card = cards["industry_orig"]
                self.assertEqual("code", card["source"], card)
                self.assertEqual("chain", card["draft"]["form"])
                self.assertEqual("pass", card["gate"]["status"])
                self.assertEqual(card["gate"]["rows"], card["gate"]["agree"])
                self.assertEqual(1, len(seen))
                self.assertEqual(4, result.counts()["card_by_code"])
                # The plan is written, so harmonize-compare does not crash.
                folder = self.root / f"out {name}"
                compare_plan.write(result, folder)
                self.assertTrue((folder / "plan.json").is_file())


if __name__ == "__main__":
    unittest.main()
