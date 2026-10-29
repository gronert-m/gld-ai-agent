"""The reused cards of the harmonization run (reuse_cards.py and its seam in
section_run.run_agent), in both directions.

Added (2026-10-07, harmonize-compare, part B). The tests use the synthetic
approved assembly of the payload-builder tests with invented Region and
Urban_Rural columns, as the GEO section run tests do, and an invented reuse
plan beside it. A scripted runner answers each model session, so no model
call and no network call happen. With ``refuse`` as the runner factory, a
test proves that no model session starts.

Every survey, name, code and value here is invented.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import payload_builder  # noqa: E402
import proposal_review  # noqa: E402
import reuse_cards  # noqa: E402
import run_common  # noqa: E402
import section_run  # noqa: E402
import test_classification_run as classification  # noqa: E402
import test_payload_builder as payload_fixtures  # noqa: E402
from test_section_run import Script, refuse  # noqa: E402

REFERENCE = "TST_2023_LFS"
REFERENCE_GLD = "TST_2023_LFS_V01_M_V02_A_GLD"
LINES = "the GLD do-file of TST 2023 V02, lines 10 to 14"


def chain_entry(variable: str, source: str, rows: list[tuple[list, object]],
                *, card: str = "code", dependencies=(), scope=None,
                new_source: str | None = None) -> dict:
    """One plan entry with a chain draft (compare_translate form chain)."""
    return {
        "variable": variable, "agent": "GEO", "class": "reuse", "reasons": [],
        "inputs": [{"name": source, "reference_name": source,
                    "new_name": new_source or source}],
        "renames": [],
        "card": {"source": card, "why": "invented",
                 "draft": {"form": "chain", "strategy": "recode_or_standardize",
                           "source": source, "new_source": new_source or source,
                           "mapping": [{"source_codes": codes, "target": target}
                                       for codes, target in rows],
                           "missing_codes": [],
                           "scope": scope or {"always": True},
                           "dependencies": list(dependencies),
                           "reference": LINES}},
        "entry_sha256": "c" * 64,
    }


URBAN = chain_entry("urban", "Urban_Rural", [([1], 1), ([2], 0)])
SUBNATID1 = chain_entry("subnatid1", "Region",
                        [([1], "1 - Alpha"), ([2], "2 - Beta"), ([3], "3 - Gamma")])


class ReuseCase(unittest.TestCase):
    def setUp(self):
        self.case = payload_fixtures.PayloadBuilderTests(
            methodName="test_builds_stable_complete_relative_payload")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.case.plant(
            extra_columns={"Region": [1, 2, 3, 2], "Urban_Rural": [1, 2, 1, 1]},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                "Urban_Rural": {1: "Urban", 2: "Rural"}})
        self.survey = self.case.survey.resolve()
        self.root = self.survey.parent
        self.work = self.survey / payload_fixtures.HARMONIZED / "Work" / "harmonization"
        do_file = (self.root / REFERENCE / REFERENCE_GLD / "Programs"
                   / f"{REFERENCE_GLD}_ALL.do")
        do_file.parent.mkdir(parents=True, exist_ok=True)
        do_file.write_text("*<_urban_>\n\tgen urban = .\n*</_urban_>\n",
                           encoding="utf-8")
        self.do_file = do_file
        self.raw = (self.case.stata / "persons.dta").resolve()

    # -- helpers ---------------------------------------------------------

    def write_plan(self, *entries, raw_sha: str | None = None) -> Path:
        def sha(path: Path) -> str:
            return hashlib.sha256(path.read_bytes()).hexdigest()

        plan = {
            "schema": "gld-reuse-plan/1", "made": "2026-10-07T00:00:00Z",
            "reference": {"survey": REFERENCE, "logic": "gld_do_file",
                          "path": self.do_file.relative_to(self.root).as_posix(),
                          "sha256": sha(self.do_file), "version": "V02"},
            "new": {"survey": self.survey.name, "prep": None,
                    "raw_files": [{"path": self.raw.relative_to(self.root).as_posix(),
                                   "sha256": raw_sha or sha(self.raw), "rows": 4}]},
            "variables": list(entries),
        }
        path = self.work / "reuse" / "plan.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(plan), encoding="utf-8")
        return path

    def answers(self, *answers):
        lines: list[str] = []
        held = list(answers)

        def ask(prompt):
            answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        return ask, lines, held

    def run_geo(self, script, *answers):
        ask, lines, held = self.answers(*answers)
        factory = refuse if script is None else script.factory
        code = section_run.run(self.survey, section="GEO", say=lines.append,
                               ask=ask, runner_factory=factory)
        return code, lines, held

    def payload(self):
        return payload_builder.load_current_payload(self.survey, section="GEO")

    def current(self, variable):
        return run_common._current_attempt(self.survey, self.payload(),
                                           variable=variable)

    def task(self, variable) -> dict:
        return json.loads((self.current(variable) / "task.json").read_text())


class ReusedCardTests(ReuseCase):

    def test_a_safe_reused_card_is_built_and_approved_with_a(self):
        self.write_plan(URBAN, SUBNATID1)
        code, lines, held = self.run_geo(None, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertIn("GEO: code built 2 reused cards from the reuse plan: "
                      "subnatid1, urban.", text)
        for variable in ("subnatid1", "urban"):
            task = self.task(variable)
            self.assertEqual("reused", task["origin"])
            self.assertEqual("TST 2023 V02", task["reused_from"])
            self.assertEqual(LINES, task["reference_lines"])
            self.assertEqual(f"Reused from {LINES}.", task["basis"])
            approval = json.loads((self.current(variable)
                                   / proposal_review.APPROVAL_RECORD).read_text())
            self.assertEqual("complete_result", approval["approval_scope"])
            self.assertIn(f"{variable} approved", text)
        self.assertIn("reused from TST 2023 V02, lines 10 to 14", text)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn(f"* basis   Reused from {LINES}.", text)
        # No find and no fill ran: the runner factory refuses any session.
        self.assertIn("GEO: 2 approved, 0 skipped, 0 unresolved, 0 open, "
                      "0 requests", text)
        proposal = json.loads((self.current("urban") / "proposal.json").read_text())
        self.assertEqual("recode_or_standardize",
                         proposal["construction"]["strategy"])
        self.assertEqual("Urban_Rural", proposal["construction"]["source_id"])
        self.assertEqual("metadata", proposal["evidence"][0]["kind"])
        self.assertEqual(LINES, proposal["evidence"][0]["reference"])
        # The card keeps all four keys: [s] is not removed as on code_built.
        # CHANGED (2026-10-26, set to missing): [m] follows [k], and the row
        # of five keys breaks before [c], so [c] is on the next line.
        rows = [index for index, line in enumerate(lines)
                if "[s]" in line and "[a]" in line and "[k]" in line and "[m]" in line]
        self.assertTrue(rows, text)
        self.assertTrue(all(lines[index + 1].startswith("[c]") for index in rows), text)

    def test_a_reused_card_flags_each_rename_in_notes(self):
        """Added (2026-10-07, check round 1): design 3.3, "a NOTES line for
        each rename". The card of urban has no rename, so it has no line."""
        renamed = chain_entry("subnatid1", "Area",
                              [([1], "1 - Alpha"), ([2], "2 - Beta"),
                               ([3], "3 - Gamma")], new_source="Region")
        renamed["class"] = "reuse_renamed"
        renamed["renames"] = [{"from": "Area", "to": "Region", "by": "nso"}]
        self.write_plan(URBAN, renamed)
        code, lines, held = self.run_geo(None, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(renamed["renames"], self.task("subnatid1")["renames"])
        self.assertEqual([], self.task("urban")["renames"])
        shown = [line for line in lines if "rename:" in line]
        self.assertEqual(1, len(shown), text)
        self.assertIn("rename: Area in TST 2023 V02 is Region in this survey.",
                      shown[0])

    def test_k_skips_a_reused_card(self):
        self.write_plan(URBAN, SUBNATID1)
        code, lines, held = self.run_geo(None, "k", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual("reused", self.task("subnatid1")["origin"])
        self.assertTrue((self.current("subnatid1")
                         / proposal_review.SKIP_RECORD).is_file())
        self.assertIn("GEO: 1 approved, 1 skipped, 0 unresolved, 0 open, "
                      "0 requests", text)

    def test_c_shows_the_code_of_a_reused_card(self):
        self.write_plan(URBAN, SUBNATID1)
        code, lines, held = self.run_geo(None, "c", "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertIn("replace subnatid1", text)

    def test_s_opens_the_conversation_on_a_reused_card(self):
        self.write_plan(URBAN, SUBNATID1)
        script = Script()
        code, lines, held = self.run_geo(script, "s", "Use the labels.", "a",
                                         "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-08, no word triggers): the talk starts in question
        # mode, and the scripted agent calls request_change, so the kinds
        # hold two conversations. The test asserted one. Both hold the card.
        # CHANGED (2026-10-27, the card agent): one session again, so one
        # conversation with no mode, and the line REVISED of the talk. The
        # test asserted two conversations, the first in question mode, and
        # "Revised subnatid1 proposal received". Owner, 2026-10-26: "Yes
        # please" (one session).
        kinds = [item.get("kind") for item in script.sessions]
        self.assertEqual(["card_conversation_task"], kinds)
        opening = script.sessions[0]["opening"]
        self.assertNotIn("mode", opening)
        self.assertEqual("subnatid1", opening["card"]["variable"])
        task = self.task("subnatid1")
        self.assertEqual("card-conversation", task["agent"])
        self.assertNotEqual("reused", task.get("origin"))
        self.assertIn("Applying the change...", text)
        self.assertIn("subnatid1 approved", text)
        self.assertEqual("reused", self.task("urban")["origin"])


class GoesToItsAgentTests(ReuseCase):

    def test_a_card_that_the_plan_gives_to_its_agent_gets_the_find_and_fill(self):
        refused = chain_entry("subnatid1", "Region", [([1], "1 - Alpha")],
                              card="agent")
        self.write_plan(URBAN, refused)
        script = Script()
        code, lines, held = self.run_geo(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        kinds = [item.get("kind") for item in script.sessions]
        self.assertEqual(["section_find_task", "section_fill_task"], kinds)
        fill = script.sessions[1]["opening"]
        self.assertEqual(["subnatid1"],
                         [task["variable"] for task in fill["tasks"]["variables"]])
        self.assertEqual(["subnatid1"], [entry["variable"] for entry in
                                         script.sessions[0]["opening"]["section_brief"]])
        self.assertIsNone(self.task("subnatid1").get("origin"))
        self.assertEqual("reused", self.task("urban")["origin"])

    def test_a_scope_with_no_approved_dependency_goes_to_its_agent(self):
        waiting = chain_entry(
            "urban", "Urban_Rural", [([1], 1), ([2], 0)],
            dependencies=["lstatus"],
            scope={"not": {"input": {"gld_variable": "lstatus"},
                           "operator": "ne", "value": 1}})
        self.write_plan(waiting, SUBNATID1)
        script = Script()
        code, lines, held = self.run_geo(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("urban goes to its agent: code cannot build its reused "
                      "card, because lstatus has no approved result.", text)
        self.assertEqual(["urban"], [task["variable"] for task in
                                     script.sessions[1]["opening"]["tasks"]["variables"]])
        self.assertEqual("reused", self.task("subnatid1")["origin"])

    def test_a_missing_column_goes_to_its_agent(self):
        moved = chain_entry("urban", "Urban_Rural", [([1], 1), ([2], 0)],
                            new_source="Settlement_type")
        self.write_plan(moved, SUBNATID1)
        script = Script()
        code, lines, held = self.run_geo(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("urban goes to its agent: code cannot build its reused "
                      "card, because the assembled data has no column "
                      "Settlement_type.", text)

    def test_a_stale_plan_builds_no_card_and_says_so_once(self):
        self.write_plan(URBAN, SUBNATID1, raw_sha="0" * 64)
        script = Script()
        code, lines, held = self.run_geo(script, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(1, text.count(reuse_cards.STALE_LINE))
        self.assertEqual(["section_find_task", "section_fill_task"],
                         [item.get("kind") for item in script.sessions])
        for variable in ("subnatid1", "urban"):
            self.assertIsNone(self.task(variable).get("origin"))

    def test_a_changed_reference_do_file_makes_the_plan_stale(self):
        self.write_plan(URBAN, SUBNATID1)
        self.do_file.write_text("*<_urban_>\n\tgen urban = 1\n*</_urban_>\n",
                                encoding="utf-8")
        plan, problem = reuse_cards.load_plan(self.survey)
        self.assertIsNone(plan)
        self.assertEqual(reuse_cards.STALE_LINE, problem)

    def test_a_plan_path_outside_the_root_is_refused(self):
        path = self.write_plan(URBAN)
        plan = json.loads(path.read_text())
        plan["new"]["raw_files"][0]["path"] = "../outside.dta"
        path.write_text(json.dumps(plan))
        self.assertEqual((None, reuse_cards.STALE_LINE),
                         reuse_cards.load_plan(self.survey))


def industry_entry(draft: dict) -> dict:
    """One plan entry of industry_orig (agent IND). The reference name of
    the source is Old_branch, and its new name is IndOrig. The scope keeps
    the employed (``replace industry_orig = . if lstatus != 1``)."""
    return {
        "variable": "industry_orig", "agent": "IND", "class": "reuse",
        "reasons": [],
        "inputs": [{"name": "Old_branch", "reference_name": "Old_branch",
                    "new_name": "IndOrig"}],
        "renames": [],
        "card": {"source": "code", "why": "invented",
                 "draft": {"source": "Old_branch", "new_source": "IndOrig",
                           "scope": {"input": {"gld_variable": "lstatus"},
                                     "operator": "eq", "value": 1},
                           "dependencies": ["lstatus"],
                           "reference": LINES, **draft}},
        "entry_sha256": "d" * 64,
    }


INDUSTRY_COPY = industry_entry({"form": "copy", "strategy": "direct_copy"})


def industry_chain(targets: dict[int, str], missing: list[int]) -> dict:
    return industry_entry({
        "form": "chain", "strategy": "recode_or_standardize",
        "mapping": [{"source_codes": [code], "target": target}
                    for code, target in targets.items()],
        "missing_codes": missing})


class IndustryReuseTests(classification.ClassificationRunCase):
    """Added (2026-10-09, compare industry_orig). The run builds the reused
    industry_orig card. The owner, 2026-10-09: "Build, push after checks",
    with the rule of 2026-09-27: "Zero is preserved unless cited source
    documentation identifies it as missing". The invented column IndOrig
    holds the code 0 in row 1."""

    extra = {**classification.ClassificationRunCase.extra,
             "IndOrig": [0, 4510, 8530, 4510]}
    write_plan = ReuseCase.write_plan

    def setUp(self):
        super().setUp()
        self.root = self.survey.parent
        do_file = (self.root / REFERENCE / REFERENCE_GLD / "Programs"
                   / f"{REFERENCE_GLD}_ALL.do")
        do_file.parent.mkdir(parents=True, exist_ok=True)
        do_file.write_text("*<_industry_orig_>\n\tgen industry_orig = "
                           "Old_branch\n*</_industry_orig_>\n", encoding="utf-8")
        self.do_file = do_file
        self.raw = (self.case.stata / "persons.dta").resolve()

    def run_ind(self):
        answers = {**classification.TheIndustryRunTests.ANSWERS,
                   "industry_orig": ["a"]}
        return self.run_agent("IND", answers)

    def test_a_copy_of_industry_orig_is_built_and_keeps_code_zero(self):
        self.write_plan(INDUSTRY_COPY)
        code, text, asked = self.run_ind()
        self.assertEqual("done", code, text)
        self.assertIn("IND: code built 1 reused card from the reuse plan: "
                      "industry_orig.", text)
        self.assertIn("industry_orig approved", text)
        task = self.task("industry_orig")
        self.assertEqual("reused", task["origin"])
        proposal = json.loads((self.attempt("industry_orig")
                               / "proposal.json").read_text())
        self.assertEqual("IndOrig", proposal["construction"]["source_id"])
        self.assertEqual({"selected_source_id": "IndOrig",
                          "preserve_original_codes": True,
                          "zero_handling": {
                              "treatment": "preserve_as_observed_code",
                              "evidence_refs": ["e1"],
                              "explanation": "The reference keeps each source "
                                             "code, so a zero code stays a "
                                             "code."}}, proposal["domain"])
        self.assertEqual("0", self.state.approved.column("industry_orig")[0])
        # The reused card leaves the find: no find column of industry_orig.
        find = next(item for item in self.script.sessions
                    if item.get("kind") == "section_find_task")
        self.assertNotIn("industry_orig",
                         [entry["variable"] for entry in
                          find["opening"]["section_brief"]])

    def test_a_chain_that_keeps_zero_is_built(self):
        """The control of the two refusals below: the same chain with 0 kept
        as "0" validates."""
        self.write_plan(industry_chain(
            {0: "0", 4510: "4510", 8530: "8530"}, missing=[]))
        code, text, asked = self.run_ind()
        self.assertEqual("done", code, text)
        self.assertIn("industry_orig approved", text)
        self.assertEqual("reused", self.task("industry_orig")["origin"])
        self.assertEqual("0", self.state.approved.column("industry_orig")[0])

    def check_refused(self, entry):
        self.write_plan(entry)
        code, text, asked = self.run_ind()
        self.assertEqual("done", code, text)
        self.assertIn("industry_orig goes to its agent: code cannot build its "
                      "reused card, because the proposal does not validate",
                      text)
        self.assertNotIn("code built 1 reused card", text)
        self.assertNotEqual("reused", self.task("industry_orig").get("origin"))
        self.assertIn("industry_orig", asked)

    def test_a_chain_that_does_not_validate_still_goes_to_its_agent(self):
        # Added (2026-10-27, check audit): the guard of a reused card holds.
        # A blank target fails the schema, so code builds no card.
        self.check_refused(industry_chain(
            {0: "", 4510: "4510", 8530: "8530"}, missing=[]))

    # CHANGED (2026-10-27, check audit): the zero agreement refusals of the
    # proposal check are gone, so code builds these two reused cards. The
    # tests were test_a_chain_that_makes_zero_missing_goes_to_its_agent and
    # test_a_chain_that_gives_zero_another_code_goes_to_its_agent, and they
    # asserted (check_refused) that the card goes to its agent because the
    # proposal does not validate. Now the card shows the zero row in LOGIC,
    # and the checker counts the lost or changed zero with a review
    # (original_industry_zero), so code approves nothing by itself. Owner,
    # 2026-10-26: "Stop being so anal." The owner's rule of 2026-09-27: "Zero
    # is preserved unless cited source documentation identifies it as
    # missing".
    def check_flagged(self, entry, row):
        self.write_plan(entry)
        code, text, asked = self.run_ind()
        self.assertEqual("done", code, text)
        self.assertIn("IND: code built 1 reused card from the reuse plan: "
                      "industry_orig.", text)
        self.assertNotIn("industry_orig goes to its agent", text)
        self.assertEqual("reused", self.task("industry_orig")["origin"])
        self.assertRegex(text, row)
        checker = json.loads((self.attempt("industry_orig") / "checker.json").read_text())
        zero = next(item for item in checker["report"]["findings"]
                    if item["check"] == "original_industry_zero")
        self.assertEqual(("review", 1), (zero["status"], zero["metrics"]["affected_rows"]))
        self.assertEqual("review", checker["status"])

    def test_a_chain_that_makes_zero_missing_is_built_with_a_review(self):
        self.check_flagged(industry_chain(
            {4510: "4510", 8530: "8530"}, missing=[0]),
            r"0 \(no label\) +1 +-> missing")

    def test_a_chain_that_gives_zero_another_code_is_built_with_a_review(self):
        self.check_flagged(industry_chain(
            {0: "9999", 4510: "4510", 8530: "8530"}, missing=[]),
            r'0 \(no label\) +1 +-> "9999"')


class NoPlanTests(ReuseCase):

    @staticmethod
    def _plain(lines):
        # The live line holds elapsed times; the cards and the end line do
        # not change with them.
        return [re.sub(r"\d+(\.\d+)?s\b", "Ns", line) for line in lines]

    def test_a_run_with_no_plan_is_the_run_of_before(self):
        script = Script()
        code, lines, held = self.run_geo(script, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertFalse((self.work / "reuse").exists())
        self.assertEqual(["section_find_task", "section_fill_task"],
                         [item.get("kind") for item in script.sessions])
        for variable in ("subnatid1", "urban"):
            self.assertIsNone(self.task(variable).get("origin"))
        # The same run with the reuse step switched off (the code of before)
        # gives the same lines on a second fixture.
        other = ReuseCase(methodName="setUp")
        other.setUp()
        self.addCleanup(other.doCleanups)
        before_script = Script()
        with mock.patch.object(reuse_cards, "build_attempts",
                               return_value=([], [], None)) as step:
            code_b, lines_b, held_b = other.run_geo(before_script, "a", "a")
        self.assertEqual(0, code_b)
        self.assertTrue(step.called)
        self.assertEqual(self._plain(lines_b), self._plain(lines))
        self.assertEqual([item.get("kind") for item in before_script.sessions],
                         [item.get("kind") for item in script.sessions])

    def test_load_plan_with_no_file_gives_nothing(self):
        self.assertEqual((None, None), reuse_cards.load_plan(self.survey))


if __name__ == "__main__":
    unittest.main()
