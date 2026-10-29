"""The readable compare page: a shared input change shows once, the new
source columns show their labels, and a block that this system compiled
reads as plain code.

Added (2026-10-26, compare readable page). Owner, 2026-10-26, on the TUR
2020 to TUR 2021 page: "age is just not the important variable here ... We
should just show that for age, not for every GLD variable", and on its new
source columns: "we want to probably run a label and try to see whether
this new source variable could code a new variable ... And then kind of
flag that." The owner approved both mockups ("Yes, that looks good. Yes, I
approve this mock-up").

The tests run in both directions: a helper-only change no longer demotes a
variable, and a change of a main source still does. Every survey, name,
label, question and number here is invented (compare_fixtures.py). No test
makes a model call or a network call; the paid path runs on the scripted
runner of test_reuse_command.
"""
from __future__ import annotations

import json
import re
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import compare_assessment  # noqa: E402
import compare_fixtures as fx  # noqa: E402
import compare_labels  # noqa: E402
import compare_logic  # noqa: E402
import compare_plan  # noqa: E402
import harmonize_compare as hc  # noqa: E402
import template_adapter as adapter  # noqa: E402
from test_reuse_command import ScriptedRunner  # noqa: E402


def _refuse(*args, **kwargs):
    raise OSError("the network is closed in this test")


def younger(frame, labels, values):
    """The new year is ten years younger: the mean of Age moves (C4)."""
    frame["Age"] = frame["Age"] - 10
    return frame


# The invented do-file reads Age only as a helper in whours (a universe) and
# in industry_orig (a condition of the value).
HELPER_DO = fx.DO_FILE.replace(
    "\tgen whours = Hours\n",
    "\tgen whours = Hours\n\treplace whours = . if Age < 15\n").replace(
    "\tgen industry_orig = Industry\n",
    "\tgen industry_orig = Industry if Age >= 15\n")
# A chain whose condition mixes the value test and the age test: the reader
# cannot tell, so Age stays a main source of lstatus.
CHAIN_DO = fx.DO_FILE.replace("replace lstatus = 1 if Employed == 1",
                              "replace lstatus = 1 if Employed == 1 & Age >= 15")

AGE_SCOPE = {"input": {"source_id": "Age"}, "operator": "ge", "value": 15}
COLUMNS = ("Age", "Industry", "Sex")


def compiled(variable: str, construction: dict, sources: tuple[str, ...]) -> str:
    """The block of ``variable`` as the template compiler of this system
    writes it, with the scope "Age >= 15" (template_adapter._Compiler)."""
    proposal = {"variable": variable, "status": "proposed",
                "scope": {"applies_if": AGE_SCOPE}, "construction": construction,
                "sources": [{"id": name, "kind": "source_column", "missing_codes": []}
                            for name in sources],
                "dependencies": [], "preserve_and_compare": {"preserved_names": []}}
    order = {name: index for index, name in
             enumerate(adapter.Template.from_path().blocks)}
    lines = adapter._Compiler(proposal, available_columns=frozenset(COLUMNS),
                              template_order=order, approved_dependency_revisions={},
                              column_types={name: "numeric" for name in COLUMNS}).compile()
    return f"*<_{variable}_>\n" + "\n".join(lines) + f"\n*</_{variable}_>"


def compiled_do() -> str:
    """The invented do-file with the blocks of male, minlaborage and
    industry_orig in the compiled form of this system."""
    blocks = {
        "male": compiled("male", {"strategy": "recode_or_standardize", "source_id": "Sex",
                                  "unmapped": "missing_and_flag",
                                  "mapping": [{"source_codes": [1], "target": 1},
                                              {"source_codes": [2], "target": 0}]},
                         ("Age", "Sex")),
        "minlaborage": compiled("minlaborage", {"strategy": "fixed_value_or_metadata",
                                                "value": 15}, ("Age",)),
        "industry_orig": compiled("industry_orig", {"strategy": "direct_copy",
                                                    "source_id": "Industry",
                                                    "conversion": "identity"},
                                  ("Age", "Industry")),
    }
    text = fx.DO_FILE
    for name, block in blocks.items():
        text = re.sub(r"\*<_" + name + r"_>.*?\*</_" + name + r"_>",
                      lambda _match, block=block: block, text, flags=re.S)
    return text


def entry_of(result, variable: str) -> dict:
    return next(entry for entry in result.variables if entry["variable"] == variable)


def inputs_of(result, variable: str) -> dict[str, dict]:
    return {item["name"]: item for item in entry_of(result, variable)["inputs"]}


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        patcher = mock.patch.object(socket, "socket", _refuse)
        patcher.start()
        self.addCleanup(patcher.stop)

    def page(self, pair) -> list[str]:
        lines: list[str] = []
        code = hc.run(["--local", str(pair.reference), str(pair.new)], say=lines.append)
        self.assertEqual(0, code, lines)
        return lines

    @staticmethod
    def flat(lines) -> str:
        return " ".join(" ".join(lines).split())

    @staticmethod
    def group_rows(lines, number: int) -> str:
        start = next(index for index, line in enumerate(lines)
                     if line.startswith(f"-- {number}."))
        end = next((index for index, line in enumerate(lines)
                    if index > start and line.startswith("-- ")), len(lines))
        return "\n".join(lines[start:end])


class HelperChangeTests(Case):
    """Age changes; whours and industry_orig read it only as a helper."""

    def setUp(self):
        super().setUp()
        self.pair = fx.make_pair(self.root, younger, do_text=HELPER_DO)
        self.result = fx.run_compare(self.pair)

    def test_a_helper_only_change_gives_no_review(self):
        held = fx.classes(self.result)
        self.assertEqual("review", held["age"])
        self.assertIn("C4", fx.reasons(self.result, "age"))
        for variable in ("whours", "industry_orig"):
            self.assertEqual("reuse", held[variable], variable)
            self.assertEqual([], fx.reasons(self.result, variable), variable)
            self.assertFalse(inputs_of(self.result, variable)["Age"]["main"])
            self.assertEqual(["C4"], inputs_of(self.result, variable)["Age"]["changes"])
        self.assertTrue(inputs_of(self.result, "age")["Age"]["main"])
        self.assertTrue(inputs_of(self.result, "whours")["Hours"]["main"])
        self.assertTrue(inputs_of(self.result, "industry_orig")["Industry"]["main"])

    def test_the_groups_put_the_helper_users_in_group_1_and_age_in_group_2(self):
        self.assertEqual(hc.CHANGED, hc.group_of(entry_of(self.result, "age")))
        self.assertEqual(hc.SAME, hc.group_of(entry_of(self.result, "whours")))
        self.assertEqual(hc.SAME, hc.group_of(entry_of(self.result, "industry_orig")))

    def test_the_shared_block_names_the_change_once(self):
        shared = compare_plan.shared_changes(self.result)
        self.assertEqual(1, len(shared))
        self.assertEqual(("Age", ["age"], ["C4"]),
                         (shared[0]["name"], shared[0]["main"], shared[0]["codes"]))
        self.assertEqual({"whours", "industry_orig"}, set(shared[0]["helper"]))
        lines = self.page(self.pair)
        self.assertEqual(1, sum(line.startswith("-- shared input changed") for line in lines))
        at = next(index for index, line in enumerate(lines)
                  if line.startswith("-- shared input changed"))
        self.assertLess(at, next(index for index, line in enumerate(lines)
                                 if line.startswith("-- 1.")))
        # CHANGED (2026-10-26, compare layout): the change is a bullet ("* "
        # in the plain form) beside the name, and the helper sentence is a
        # point under it with the dash ("- "). Before, the two lines had no
        # mark. The words do not change. Owner, 2026-10-26: "use bullet
        # points ... and, you know, dashes or whatever".
        self.assertRegex(lines[at + 1],
                         r"^ {9}Age \(age\) +\* the mean moved from [\d.]+ to [\d.]+ "
                         r"\(SMD [\d.]+\)\.$")
        under = " ".join(line.strip() for line in lines[at + 2:at + 4])
        self.assertRegex(under, r"^- (whours and industry_orig|industry_orig and whours) use "
                                r"it only as a helper \(a universe, such as an age limit, or a key\)\.")
        # The age row of group 2 says the change with no repeat of the name.
        changed = self.group_rows(lines, 2)
        self.assertIn("age", changed)
        self.assertRegex(changed, r"changed: the mean moved from [\d.]+ to [\d.]+")
        self.assertNotIn("changed: Age:", changed)
        self.assertNotIn("whours", changed)
        self.assertNotIn("industry_orig", changed)
        same = self.group_rows(lines, 1)
        self.assertIn("whours", same)
        self.assertIn("industry_orig", same)
        self.assertIn("Hours; helpers Age", self.flat(same.split("\n")))
        # The change shows in the shared block and under age, nowhere else.
        self.assertEqual(2, self.flat(lines).count("the mean moved from"))

    def test_the_answer_line_counts_the_helper_users_as_reusable(self):
        counts = self.result.counts()
        reusable = counts["reuse"] + counts["reuse_renamed"]
        lines = self.page(self.pair)
        self.assertIn(f"XYZ 2031 can reuse {reusable} of the 38 agent variables of XYZ 2030.",
                      self.flat(lines))
        # age is the only review that the change of Age gives.
        self.assertEqual({"age", "school"}, {name for name, kind in fx.classes(self.result).items()
                                             if kind == "review"})

    def test_the_report_lists_the_shared_change_once(self):
        self.page(self.pair)
        report = (self.pair.reuse / "report.md").read_text()
        section = report[report.index("## 2b."):report.index("## 3.")]
        self.assertIn("| Age | The mean moved from", section)
        self.assertRegex(section, r"\| age \| 2: (whours, industry_orig|industry_orig, whours) \|")
        two = report[report.index("## 2."):report.index("## 2a.")]
        self.assertNotIn("| whours |", two)

    def test_the_opening_of_the_assessment_names_the_change_once(self):
        with mock.patch.object(compare_assessment, "_documents", return_value=([], {}, [])):
            packet = compare_assessment.build_packet(self.result)
        shared = packet["shared_input_changes"]
        self.assertEqual(1, len(shared))
        self.assertEqual(("Age", ["C4"], ["age"]),
                         (shared[0]["variable"], shared[0]["codes"], shared[0]["main_for"]))
        self.assertEqual({"whours", "industry_orig"}, set(shared[0]["helper_for"]))
        # The text of the finding stays local; the packet holds the codes.
        self.assertNotIn("text", shared[0])
        opening = compare_assessment.opening(packet)
        self.assertEqual(shared, opening["shared_input_changes"])
        whours = next(row for row in opening["variables"] if row["variable"] == "whours")
        self.assertEqual({"Hours": True, "Age": False},
                         {item["name"]: item["main"] for item in whours["inputs"]})


class MainSourceTests(Case):
    """The other direction: a change of a main source still demotes."""

    def test_a_chain_condition_with_age_keeps_age_a_main_source(self):
        result = fx.run_compare(fx.make_pair(self.root, younger, do_text=CHAIN_DO))
        self.assertTrue(inputs_of(result, "lstatus")["Age"]["main"])
        self.assertEqual("review", fx.classes(result)["lstatus"])
        self.assertIn("C4", fx.reasons(result, "lstatus"))
        self.assertEqual(hc.CHANGED, hc.group_of(entry_of(result, "lstatus")))

    def test_a_universe_test_that_a_later_line_fills_is_a_main_source(self):
        """The GEO 2022 lstatus form: a line sets some rows to missing, and a
        later line fills the missing rows, so the test decides the value. A
        test with no later fill stays a helper: a trailing age limit after
        the fill, and a copy test before a recode that reads no missing
        code. The blocks here are invented."""
        text = (fx.DO_FILE
                .replace("\treplace lstatus = 3 if lstatus == .\n",
                         "\treplace lstatus = . if lstatus == 1 & Age < 20\n"
                         "\treplace lstatus = 3 if lstatus == .\n")
                .replace("\tgen whours = Hours\n",
                         "\tgen whours = Hours if Age >= 15\n"
                         "\treplace whours = 0 if missing(whours)\n")
                .replace("\tgen occup_orig = Occupation\n",
                         "\tgen occup_orig = Occupation\n"
                         "\treplace occup_orig = 0 if missing(occup_orig)\n"
                         "\treplace occup_orig = . if Age < 15\n")
                .replace("\tgen industry_orig = Industry\n",
                         "\tgen industry_orig = Industry if Age >= 15\n"
                         "\trecode industry_orig (1 = 2)\n"))
        result = fx.run_compare(fx.make_pair(self.root, younger, do_text=text))
        for variable in ("lstatus", "whours"):
            self.assertTrue(inputs_of(result, variable)["Age"]["main"], variable)
            self.assertEqual("review", fx.classes(result)[variable], variable)
            self.assertIn("C4", fx.reasons(result, variable), variable)
            self.assertEqual(hc.CHANGED, hc.group_of(entry_of(result, variable)), variable)
        for variable in ("occup_orig", "industry_orig"):
            self.assertFalse(inputs_of(result, variable)["Age"]["main"], variable)
            self.assertEqual("reuse", fx.classes(result)[variable], variable)
            self.assertEqual(hc.SAME, hc.group_of(entry_of(result, variable)), variable)

    def test_a_value_input_change_still_demotes(self):
        def change(frame, labels, values):
            frame.loc[frame.index[:100], "Firm_size"] = 6.0
            return frame
        result = fx.run_compare(fx.make_pair(self.root, change, do_text=HELPER_DO))
        self.assertEqual("review", fx.classes(result)["firmsize_l"])
        self.assertTrue(inputs_of(result, "firmsize_l")["Firm_size"]["main"])
        self.assertEqual([], compare_plan.shared_changes(result))

    def test_a_changed_sort_key_is_a_shared_change_and_no_change_of_whours(self):
        """A sort key never changed the class. Since 2026-10-26 it no longer
        puts the variable in group 2 either; the shared block shows it."""
        def change(frame, labels, values):
            frame.loc[frame.index[:400], "Region"] = 1.0
            return frame
        text = fx.DO_FILE.replace("\tgen whours = Hours\n", "\tsort Region\n\tgen whours = Hours\n")
        result = fx.run_compare(fx.make_pair(self.root, change, do_text=text))
        self.assertEqual("context", inputs_of(result, "whours")["Region"]["role"])
        self.assertFalse(inputs_of(result, "whours")["Region"]["main"])
        self.assertEqual("reuse", fx.classes(result)["whours"])
        self.assertEqual(hc.SAME, hc.group_of(entry_of(result, "whours")))
        self.assertEqual("review", fx.classes(result)["subnatid1"])
        self.assertEqual(hc.CHANGED, hc.group_of(entry_of(result, "subnatid1")))
        shared = compare_plan.shared_changes(result)
        self.assertEqual([("Region", ["subnatid1"], ["whours"])],
                         [(item["name"], item["main"], item["helper"]) for item in shared])

    def test_a_stable_pair_has_no_shared_block(self):
        lines = self.page(fx.make_pair(self.root, do_text=HELPER_DO))
        self.assertFalse(any(line.startswith("-- shared input changed") for line in lines))


class GroupRuleTests(unittest.TestCase):

    @staticmethod
    def entry(main):
        item = {"name": "Key", "match": "SS", "role": "condition", "changes": ["C4"]}
        if main is not None:
            item["main"] = main
        return {"variable": "whours", "class": "reuse", "reasons": [], "renames": [],
                "inputs": [{"name": "Hours", "match": "SS", "role": "value",
                            "changes": []}, item], "card": {"source": "agent"}}

    def test_a_helper_change_stays_in_group_1_and_a_main_change_is_group_2(self):
        self.assertEqual(hc.SAME, hc.group_of(self.entry(False)))
        self.assertEqual(hc.CHANGED, hc.group_of(self.entry(True)))
        # An input with no "main" (a plan of before) is a main source.
        self.assertEqual(hc.CHANGED, hc.group_of(self.entry(None)))

    def test_the_reason_line_keeps_the_name_when_the_row_has_two_inputs(self):
        found = {"variable": "lstatus", "class": "review", "renames": [],
                 "inputs": [{"name": "Employed", "match": "SS", "role": "value"},
                            {"name": "Seeking", "match": "SS", "role": "value"}],
                 "reasons": [{"code": "C4", "input": "Seeking",
                              "text": "Seeking: The code shares moved (TVD 0.178)."}],
                 "card": {"source": "agent"}}
        self.assertEqual("changed: Seeking: the code shares moved (TVD 0.178).",
                         hc.reason_line(found, hc.CHANGED))
        found["inputs"] = found["inputs"][1:]
        self.assertEqual("changed: the code shares moved (TVD 0.178).",
                         hc.reason_line(found, hc.CHANGED))


class CompiledBlockTests(Case):
    """A block that the template compiler of this system wrote reads."""

    def logic(self, text: str):
        pair = fx.make_pair(self.root, do_text=text)
        result = fx.run_compare(pair)
        return pair, result, result.logic

    def test_the_compiled_blocks_have_no_name_that_the_reader_cannot_place(self):
        text = compiled_do()
        self.assertIn("tempvar gld_scope1", text)
        self.assertIn("rename `gld_result2' minlaborage", text)
        _pair, result, logic = self.logic(text)
        for variable in ("male", "minlaborage", "industry_orig"):
            held = logic.variable(variable)
            self.assertEqual(([], []), (held.unknown, held.macros), variable)
            self.assertTrue(held.has_block)
            self.assertFalse(held.missing_only, variable)
            self.assertNotIn("X2", fx.reasons(result, variable), variable)
        male = logic.variable("male").inputs
        self.assertEqual({"Sex": True, "Age": False},
                         {name: item.main for name, item in male.items()})
        self.assertEqual({"Industry": True, "Age": False},
                         {name: item.main for name, item
                          in logic.variable("industry_orig").inputs.items()})
        self.assertEqual({"Age": False}, {name: item.main for name, item
                                          in logic.variable("minlaborage").inputs.items()})
        # The lines keep the text of the do-file for the page and the gate.
        self.assertIn("`gld_scope1'", "\n".join(line.code for line in
                                                 logic.variable("male").lines))

    def test_the_compiled_blocks_give_no_check_line_and_no_review(self):
        pair = fx.make_pair(self.root, younger, do_text=compiled_do())
        result = fx.run_compare(pair)
        held = fx.classes(result)
        for variable in ("male", "minlaborage", "industry_orig"):
            self.assertEqual("reuse", held[variable], variable)
        self.assertEqual("review", held["age"])
        lines = self.page(pair)
        page = self.flat(lines)
        self.assertNotIn("cannot place", page)
        self.assertNotIn("gld_scope1", page)
        self.assertNotIn("gld_result2", page)
        same = self.flat(self.group_rows(lines, 1).split("\n"))
        self.assertIn("male Sex; helpers Age agent", same)
        # A fixed value with an age scope has no main source.
        self.assertIn("minlaborage helpers Age agent", same)

    def test_a_human_do_file_reads_as_before(self):
        _pair, result, logic = self.logic(fx.DO_FILE)
        self.assertEqual(({}, set()), (logic.plain, logic.skipped))
        # A gld_ name that no tempvar line declares stays a macro.
        text = fx.DO_FILE.replace("gen whours = Hours", "gen whours = Hours * `gld_factor'")
        _pair, result, logic = self.logic(text)
        self.assertEqual(["gld_factor"], logic.variable("whours").macros)
        self.assertEqual(["X2"], fx.reasons(result, "whours"))


def opportunity(frame, labels, values):
    """Two new columns: New_q with no data label, and Birth_year with one."""
    import numpy as np  # noqa: PLC0415

    frame["New_q"] = np.where(np.arange(len(frame)) % 4 == 0, 1.0, 2.0)
    frame["Birth_year"] = float(fx.NEW_YEAR) - frame["Age"]
    labels["Birth_year"] = "Year of birth"
    return frame


class LocalLabelTests(Case):

    def setUp(self):
        super().setUp()
        self.pair = fx.make_pair(self.root, opportunity)

    def rows(self, lines) -> dict[str, str]:
        at = next(index for index, line in enumerate(lines)
                  if line.strip().startswith("New source variables in XYZ 2031"))
        return {line.split()[0]: line.split(None, 1)[1] for line in lines[at + 1:at + 3]}

    def test_a_column_with_no_free_label_says_no_label_and_local_says_why(self):
        lines = self.page(self.pair)
        self.assertEqual({"Birth_year": '"Year of birth"', "New_q": "no label"},
                         self.rows(lines))
        self.assertIn("Pairing a new column with a GLD variable needs the reuse agent, "
                      "and --local does not run it.", self.flat(lines))
        self.assertNotIn("Code pairs", self.flat(lines))

    def test_a_codebook_csv_gives_the_label_with_no_model_call(self):
        technical = self.pair.new_master / "Doc" / "Technical"
        technical.mkdir(parents=True)
        (technical / "codebook.csv").write_text(
            "Variable,Type,Label\nNew_q,numeric,Has a second job\n"
            "Birth_year,numeric,Birth year of the person\n", encoding="utf-8")
        rows = self.rows(self.page(self.pair))
        self.assertEqual('"Has a second job" (codebook codebook.csv)', rows["New_q"])
        # The data label comes first.
        self.assertEqual('"Year of birth"', rows["Birth_year"])
        report = (self.pair.reuse / "report.md").read_text()
        self.assertIn('- New_q: "Has a second job" (codebook codebook.csv)', report)

    def test_the_label_sources_import_no_model_module(self):
        """A fresh process runs --local with a codebook and a column with no
        data label, then lists the model modules that it imported."""
        import os
        import subprocess
        from test_harmonize_compare import MODEL_MODULES

        technical = self.pair.new_master / "Doc" / "Technical"
        technical.mkdir(parents=True)
        (technical / "codebook.csv").write_text("Variable,Label\nNew_q,Has a second job\n",
                                                encoding="utf-8")
        script = "\n".join([
            "import socket, sys",
            "def refuse(*a, **k): raise OSError('closed')",
            "socket.socket = refuse",
            f"sys.path.insert(0, {str(HERE.parent)!r})",
            "import harmonize_compare",
            "lines = []",
            f"code = harmonize_compare.run(['--local', {str(self.pair.reference)!r}, "
            f"{str(self.pair.new)!r}], say=lines.append)",
            "print(code, any('(codebook codebook.csv)' in line for line in lines), "
            f"sorted(set({list(MODEL_MODULES)!r}) & set(sys.modules)))",
        ])
        done = subprocess.run([sys.executable, "-c", script], capture_output=True,
                              text=True, timeout=300,
                              env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual("0 True []", done.stdout.strip(), done.stderr)

    def test_the_header_row_of_a_data_table_gives_no_label(self):
        technical = self.pair.new_master / "Doc" / "Technical"
        technical.mkdir(parents=True)
        (technical / "export.csv").write_text(
            "HH_ID,MemberNo,New_q,Region,Sex,Age\n1,1,2,3,1,40\n", encoding="utf-8")
        self.assertEqual("no label", self.rows(self.page(self.pair))["New_q"])

    def test_the_label_review_of_prep_gives_the_label(self):
        labels = self.pair.new_gld / "Work" / "harmonization-prep" / "labels"
        labels.mkdir(parents=True)
        (labels / "reviewed-labels.json").write_text(json.dumps({
            "schema_version": "1.2", "status": "ready", "survey_id": "XYZ_2031_LFS",
            "input_revision": None, "variables": [{
                "source_dataset": "XYZ_2031_LFS_V01_M/Data/Stata/person_2031.dta",
                "source_variable": "New_q", "value_labels": [],
                "variable_label": {"text": "Has a second job",
                                   "provenance": "human_reviewed"}}]}), encoding="utf-8")
        self.assertEqual('"Has a second job" (label review)',
                         self.rows(self.page(self.pair))["New_q"])

    def test_a_rejected_review_label_is_no_label(self):
        labels = self.pair.new_gld / "Work" / "harmonization-prep" / "labels"
        labels.mkdir(parents=True)
        (labels / "reviewed-labels.json").write_text(json.dumps({
            "schema_version": "1.2", "status": "ready", "survey_id": "XYZ_2031_LFS",
            "input_revision": None, "variables": [{
                "source_dataset": "person_2031.dta", "source_variable": "New_q",
                "value_labels": [], "variable_label_rejected": True}]}), encoding="utf-8")
        self.assertEqual("no label", self.rows(self.page(self.pair))["New_q"])


class Opportunity(ScriptedRunner):
    """An invented assessment: New_q may code school, which the reference
    leaves missing, and Birth_year is of no GLD use. school and survey get
    the route unavailable."""

    @staticmethod
    def change(answer):
        for row in answer["new_source_review"]:
            if row["source"]["variable"] == "New_q":
                row.update(disposition="new_opportunity", affected_variables=["school"],
                           label="Do you attend school now?",
                           reason="It asks about school attendance.")
            elif row["source"]["variable"] == "Birth_year":
                row.update(disposition="no_action", reason="age comes from Age.")
        for row in answer["variables"]:
            if row["variable"] in ("school", "survey"):
                row.update(route="unavailable", reason="The reference leaves it with no source.")
        return answer


class AssessedLabelTests(Case):

    def setUp(self):
        super().setUp()
        self.pair = fx.make_pair(self.root, opportunity)
        self.lines: list[str] = []
        code = hc.run([str(self.pair.reference), str(self.pair.new)], ask=lambda _: "yes",
                      say=self.lines.append, runner_factory=Opportunity)
        self.assertEqual(0, code, self.lines)

    def test_the_page_shows_the_label_the_outcome_and_the_flag(self):
        at = next(index for index, line in enumerate(self.lines)
                  if "New source variables in XYZ 2031 (reviewed by the agent)" in line)
        # CHANGED (2026-10-26, compare layout): a blank line goes between two
        # columns, and an outcome with no flag gets the dash ("- "). The rows
        # are the same four lines, so the test skips the blank line. Before,
        # it read the four lines after the label line, and the last one had
        # no dash.
        rows = [line.strip() for line in self.lines[at + 1:at + 6] if line.strip()]
        self.assertEqual(4, len(rows), rows)
        self.assertEqual("", self.lines[at + 3])
        self.assertRegex(rows[0], r'^New_q +"Do you attend school now\?"$')
        self.assertEqual("⚑ new opportunity: may code school, which XYZ 2030 left missing",
                         rows[1])
        self.assertRegex(rows[2], r'^Birth_year +"Year of birth"$')
        self.assertEqual("- no GLD use: age comes from Age.", rows[3])

    def test_the_new_opportunity_goes_to_fill_with_the_new_column(self):
        # CHANGED (2026-10-27, from the comparison to the run): this test was
        # test_the_new_opportunity_goes_to_find_and_fill. A new opportunity
        # now sends school to Fill with New_q among its assessed sources
        # (new_source true), with the class review. The test asserted the
        # route find_fill, the class redo, the flag "so Find and Fill check
        # it" and the page word "Find + Fill". When prep did not assemble
        # New_q, the variable is refused, so the run flags it and Find runs.
        plan = json.loads((self.pair.reuse / "plan.json").read_text())
        rows = {row["variable"]: row for row in plan["variables"]}
        self.assertEqual(("fill", "review"),
                         (rows["school"]["execution_route"], rows["school"]["class"]))
        self.assertIs(True, rows["school"]["new_source"])
        self.assertEqual("agent", rows["school"]["card"]["source"])
        self.assertIn("The new source column New_q may code this variable, so Fill "
                      "gets it as a source.", rows["school"]["assessment"]["flags"])
        self.assertEqual("Do you attend school now?",
                         rows["school"]["assessment"]["new_sources"][0]["label"])
        page = {line.split()[0]: line for line in self.lines
                if line.strip() and line.split()[0] in ("school", "survey")}
        self.assertTrue(page["school"].rstrip().endswith("Fill + new source"), page["school"])
        self.assertTrue(page["survey"].rstrip().endswith("investigate / skip"), page["survey"])
        # The other direction: an unavailable variable that no finding names
        # keeps its route, so no Find runs for it.
        self.assertEqual("unavailable", rows["survey"]["execution_route"])
        self.assertNotIn("flags", rows["survey"]["assessment"])
        self.assertNotIn("new_source", rows["survey"])
        import reuse_cards
        loaded, problem = reuse_cards.load_plan(self.pair.new)
        self.assertIsNotNone(loaded, problem)
        found, refused = reuse_cards.assessed_find(
            self.pair.new, SimpleNamespace(available_columns=[]), loaded, ["school", "survey"])
        self.assertNotIn("school", found["shortlist"])
        self.assertEqual(["school"], [name for name, _reason in refused])
        self.assertTrue(found["shortlist"]["survey"]["no_source"])
        # With New_q in the assembled data, Fill gets it.
        found, refused = reuse_cards.assessed_find(
            self.pair.new, SimpleNamespace(available_columns=["New_q"]), loaded, ["school"])
        self.assertEqual([], refused)
        self.assertEqual(["New_q"], found["shortlist"]["school"]["columns"])

    def test_the_report_gives_the_label_of_each_new_column(self):
        report = (self.pair.reuse / "report.md").read_text()
        self.assertIn('New_q | "Do you attend school now?" | new_opportunity | school |', report)
        self.assertIn('Birth_year | "Year of birth" | no_action |', report)

    def test_the_packet_gives_the_free_label(self):
        result = fx.run_compare(self.pair)
        with mock.patch.object(compare_assessment, "_documents", return_value=([], {}, [])):
            packet = compare_assessment.build_packet(result)
        labels = {row["variable"]: row for row in packet["new_source_labels"]}
        self.assertEqual(("Year of birth", "data"), (labels["Birth_year"]["label"],
                                                     labels["Birth_year"]["label_source"]))
        self.assertNotIn("New_q", labels)
        # A new_sources entry stays a source of the schema, which the agent
        # copies into its answer.
        self.assertEqual([{"dataset", "variable"}],
                         list({frozenset(row) for row in packet["new_sources"]}))


class ReviewedLabelTests(unittest.TestCase):
    """compare_plan.reviewed_label with an invented result."""

    @staticmethod
    def result(free=None):
        return SimpleNamespace(free_labels=free or {}, assessment_documents=[
            {"id": "target-q1", "ref": "Doc/Questionnaires/form.pdf"},
            {"id": "target-t1", "ref": "Doc/Technical/manual.pdf"}])

    @staticmethod
    def row(**extra):
        return {"source": {"dataset": "S/person.dta", "variable": "Q9"},
                "disposition": "new_opportunity", "affected_variables": ["potential_lf"],
                "reason": "Invented.", "evidence": [
                    {"kind": "profile", "ref": "target-profile-00001"},
                    {"kind": "questionnaire", "ref": "target-q1", "page": 9,
                     "quote": "Do you want to work?"}], **extra}

    def test_the_label_of_the_agent_names_the_cited_page(self):
        self.assertEqual(("Do you want to work now?", "questionnaire, page 9"),
                         compare_plan.reviewed_label(self.result(),
                                                     self.row(label="Do you want to work now?")))

    def test_with_no_label_a_short_quote_of_the_evidence_is_the_label(self):
        self.assertEqual(("Do you want to work?", "questionnaire, page 9"),
                         compare_plan.reviewed_label(self.result(), self.row()))

    def test_a_free_label_comes_first(self):
        free = {("S/person.dta", "Q9"): compare_labels.Label("Wants to work", "data")}
        self.assertEqual(("Wants to work", ""),
                         compare_plan.reviewed_label(self.result(free), self.row()))

    def test_a_long_quote_and_no_label_give_no_label(self):
        row = self.row()
        row["evidence"][1]["quote"] = "Do you want to work? " * 20
        self.assertIsNone(compare_plan.reviewed_label(self.result(), row))


class FreeLabelTests(unittest.TestCase):

    @staticmethod
    def side(name, label=""):
        return SimpleNamespace(name=name, label=label, file=lambda: "S/person.dta",
                               dataset=SimpleNamespace(path=Path("S/person.dta")))

    def test_a_label_that_repeats_the_name_is_no_label(self):
        found = compare_labels.free_labels([self.side("New_q", "NEW_Q"),
                                            self.side("Age", "Age in years")],
                                           master=None, survey=None)
        self.assertEqual({("S/person.dta", "Age"): compare_labels.Label("Age in years", "data")},
                         found)


if __name__ == "__main__":
    unittest.main()
