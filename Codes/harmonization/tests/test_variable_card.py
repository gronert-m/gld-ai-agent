"""The card and review of any variable (2026-09-30, GEO section run).

Each attempt folder is variables/<variable>/attempts/<id> under an invented
Work/harmonization folder. The result comes from the real executor and the
real runtime, so the saved files are the ones a section run writes. All
data here is invented.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import specialized_checks  # noqa: E402
import geo_fixtures as geo  # noqa: E402
from test_schema_catalog import unresolved  # noqa: E402
from test_template_adapter import output_schema  # noqa: E402
from test_variable_executor import (  # noqa: E402
    SECRET_TEXT, TYPES, columns, copy_proposal, fixed_proposal,
)


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8")


def pointer(path: Path, ref: str | None = None) -> dict[str, str]:
    return {"ref": ref or path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def categories() -> dict:
    """The invented categorical profile of the payload."""
    def values(pairs):
        return [{"raw_value": code, "effective_value_label": label}
                for code, label in pairs]

    return {"columns": [
        {"variable": "Region", "kind": "numeric", "status": "enumerated",
         "values": values((("1.0", "Alpha"), ("2.0", "Beta"),
                           ("3.0", "Gamma"), ("99.0", "Other")))},
        {"variable": "Urban_Rural", "kind": "numeric", "status": "enumerated",
         "values": values((("1.0", "Urban"), ("2.0", "Rural")))},
    ]}


class VariableCardTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.harmonization = Path(self.temporary.name) / "Work" / "harmonization"
        payload = self.harmonization / "payloads" / ("e" * 64)
        write_json(payload / "categorical-profiles.json", categories())
        write_json(payload / "shared-section.json", {
            "survey": {"id": "SYNTHETIC_SCHEMA_EXAMPLE"},
            "categorical_profiles": {"ref": "categorical-profiles.json"},
            "questionnaires": {"documents": [], "files": []},
        })
        self.shared = payload / "shared-section.json"

    def attempt(self, proposal, *, name="a-1", before=None,
                approved=None, keys=None) -> Path:
        """One checked attempt, written by the real persistence step.

        CHANGED (2026-10-02, build D head rule): ``approved`` gives approved
        GLD columns to the executor and names them in the checker context,
        as the run does. relationharm needs the approved hhid, pid, male and
        age (schema_catalog.NEEDS). None keeps the call of before.

        CHANGED (2026-10-03, household list): ``keys`` gives other invented
        row keys (hhid, pid), for the test of household-heads.csv with
        invented text ids. None keeps the keys of before. This is a fixture
        change only; no assertion changed. Owner, 2026-10-03: "if i pull it
        up i should be able to see the hhid." """
        variable = proposal["variable"]
        root = self.harmonization / "variables" / variable / "attempts" / name
        write_json(root / "task.json", {
            "schema_version": "1.0", "variable": variable, "attempt_id": name,
            "shared_payload": pointer(self.shared,
                                      self.shared.relative_to(
                                          self.harmonization).as_posix()),
        })
        write_json(root / "proposal.json", proposal)
        write_json(root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": variable,
            "proposal": pointer(root / "proposal.json"),
            "validation": {"schema_valid": True},
            "accepted_at_utc": "2026-09-30T12:00:00+00:00",
        })
        before = columns() if before is None else before
        # Invented row keys, so the row stability check can pass.
        hhid, pid = keys if keys is not None else ([1, 1, 2, 2, 3], [1, 2, 1, 2, 1])
        before = {**before, "hhid": list(hhid), "pid": list(pid)}
        runtime_executor = executor.VariableRuntimeExecutor(
            proposal, before, column_types=TYPES,
            categorical_profiles=categories(), approved_columns=approved)
        checked = runtime.run_submission(
            {"variable": variable, "proposal": proposal},
            expected_variable=variable, before=before,
            available_columns=set(before),
            expected_survey_id=proposal["survey_id"],
            expected_row_unit="person",
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            proposal_schema=output_schema(variable),
            approved_dependencies={}, questionnaire_documents={},
            checker_context={
                "actual_revision": copy.deepcopy(proposal["input_revision"]),
                "row_keys": ["hhid", "pid"],
                "row_key_receipt": {
                    "input_revision": copy.deepcopy(proposal["input_revision"]),
                    "row_keys": ["hhid", "pid"], "row_count": 5},
                "approved_columns": sorted(approved or {}),
            },
            executor=runtime_executor, column_types=TYPES,
        )
        review.persist_checked_attempt(
            root, checked,
            execution_display=runtime_executor.last_execution.display)
        return root

    @staticmethod
    def screen(*answers):
        lines = []
        held = list(answers)

        def ask(prompt):
            answer = held.pop(0) if held else None
            lines.append(prompt + ("" if answer is None else answer))
            return answer

        return plan_page.Screen(say=lines.append, ask=ask), lines

    def card(self, root) -> list[str]:
        screen, lines = self.screen()
        review.render_review(screen, root)
        return lines

    def test_the_card_has_the_blocks_in_order(self):
        proposal = geo.subnatid1_recode()
        proposal["status"] = "partial"
        proposal["limitations"] = [{"affected_refs": [], "issue":
                                    "Code 99 has no documented name.",
                                    "needed_evidence": "A code list."}]
        lines = self.card(self.attempt(proposal))
        # CHANGED (2026-10-01, B4b items 15 and 23): the test found the end
        # rule as the first line that starts with "----", and the labels held
        # CHECKER. The plain block rule (66 dashes) now comes before every
        # block but WHAT, so the test finds the end rule as the first line
        # that starts with the 68 dashes of the plain end rule, and the labels
        # have no CHECKER. Owner, 2026-10-01: "Can we also remove the checker
        # in the output? we dont need that" (item 15), and "just line between
        # WHAT SOURCE, etc... UNIVERSE LOGIC just to separate them?" (item
        # 23).
        rule = next(index for index, line in enumerate(lines)
                    if line.startswith("-" * 68))
        labels = [line.split()[0] for line in lines[:rule]
                  if line[:1].isupper() and line.split()[0].isupper()]
        self.assertEqual(["GLD", "WHAT", "SOURCE", "LOGIC", "NUMBERS",
                          "NOTES"], labels)
        text = "\n".join(lines)
        # CHANGED (2026-10-02, card titles): the survey box, then the card
        # title "Geography (GEO) 1/2 - subnatid1". The title was "GLD
        # HARMONIZATION - SYNTHETIC_SCHEMA_EXAMPLE - subnatid1". Owner,
        # 2026-10-02: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every
        # variable? Because we just want that at the very first...". The
        # first label "GLD" above is now the survey box.
        self.assertEqual(lines.index("GLD HARMONIZATION - SYNTHETIC_SCHEMA_EXAMPLE") + 2,
                         lines.index("Geography (GEO) 1/2 - subnatid1"))
        self.assertNotIn("SYNTHETIC_SCHEMA_EXAMPLE - subnatid1", text)
        self.assertIn("Subnational ID - first level (GLD: text)", text)
        self.assertNotIn("UNIVERSE", text)
        self.assertNotIn("labor", text.casefold())

    def test_a_recode_shows_the_code_table_with_labels(self):
        text = "\n".join(self.card(self.attempt(geo.subnatid1_recode())))
        self.assertRegex(text, r'1 "Alpha"\s+-> "1 - Alpha"')
        self.assertRegex(text, r'3 "Gamma"\s+-> "3 - Gamma"')
        # CHANGED (2026-10-02, every category in LOGIC): the observed code 99
        # that the recode does not map has its own row with the target
        # missing, and no "otherwise" line shows, because the table lists
        # every observed code. Owner, 2026-10-02: "all the source variable
        # categories should be shown and mapped to missing rather than
        # hiding them in 'otherwise'. Also, if you have nothing to code to
        # missing, no need to show otherwise --> missing".
        self.assertRegex(text, r'99 "Other"\s+-> missing')
        self.assertNotIn("otherwise", text)
        urban = "\n".join(self.card(self.attempt(geo.urban_recode())))
        self.assertIn("Binary - Individual in urban area (GLD: 0 Rural, 1 Urban)",
                      urban)
        self.assertRegex(urban, r'2 "Rural"\s+-> 0 \(Rural\)')

    def test_a_copy_shows_one_line(self):
        text = "\n".join(self.card(self.attempt(copy_proposal())))
        self.assertIn("copy Region to subnatid1 (lossless string)", text)

    def test_a_fixed_value_shows_its_basis(self):
        # CHANGED (2026-09-30, household fill): the fixed value is a value of
        # survey, because the owner deferred subnatidsurvey.
        text = "\n".join(self.card(self.attempt(fixed_proposal())))
        self.assertIn('every row in scope gets "LFS"', text)
        self.assertIn("basis: The invented cover page names the survey type.", text)

    def test_an_unresolved_card_cannot_be_approved(self):
        # CHANGED (2026-09-30, B1 run loop): an unresolved proposal gets the
        # short card. Spec R6: "One short card for every unresolved case".
        # The card has one LOGIC line, no NUMBERS and no CHECKER block, and
        # [a] gives the new refusal line.
        root = self.attempt(unresolved("urban"))
        screen, lines = self.screen("a", "k")
        decision = review.review_attempt(root, screen=screen)
        text = "\n".join(lines)
        self.assertIn("the agent found no construction that runs today", text)
        self.assertNotIn("NUMBERS", text)
        self.assertNotIn("CHECKER", text)
        self.assertIn("An unresolved card cannot be approved.", text)
        self.assertNotIn("[a] approve", text)
        self.assertNotIn("[c]", text)
        self.assertEqual("skip", decision.decision)
        self.assertTrue((root / review.SKIP_RECORD).is_file())
        self.assertIn("urban skipped for now", text)
        self.assertEqual("urban", json.loads(
            (root / review.SKIP_RECORD).read_text())["variable"])

    def test_the_numbers_follow_the_summary_form(self):
        # CHANGED (2026-09-30, universe rule): the owner approved the universe rule for every card: "Yes thats
        # good, that should apply for all".
        # "Missing" became "Blank", the "rows checked" line became the
        # universe line, and the shares are of the people asked. The scope
        # here is everyone, so the numbers stay the same.
        codes = "\n".join(self.card(self.attempt(geo.urban_recode())))
        # CHANGED (2026-10-02, one fact a line): two fact lines in place of
        # "universe: everyone, 5 people asked". Owner, 2026-10-02: "Card
        # universe line two lines yes".
        self.assertRegex(codes, r"universe       everyone\n.*people asked   5\n")
        self.assertNotIn("rows checked", codes)
        self.assertRegex(codes, r"0 Rural\s+2\s+40.0%")
        self.assertRegex(codes, r"Blank\s+1\s+20.0%")
        values = "\n".join(self.card(self.attempt(geo.subnatid1_recode())))
        self.assertRegex(values, r"1 - Alpha\s+1\s+20.0%")
        # CHANGED (2026-10-01, B3 short fixes, F5): "1 rows" became "1 row".
        # Owner: "On the short-fix: yes do them". Reason: F5, one row, one code.
        self.assertIn("Observed source code was not mapped: 1 row", values)
        self.assertNotIn("1 rows", values)
        # CHANGED (2026-10-02, short text table). Owner, 2026-10-02: "For
        # wave it should tabulate it not do this". The copy gives 4 short
        # texts, at most 12 of at most 30 characters, so NUMBERS has one row
        # for each value in place of "distinct values 4". Blank does not
        # change. A longer text keeps the counts: the next lines.
        counts = "\n".join(self.card(self.attempt(copy_proposal(), name="a-2")))
        self.assertRegex(counts, r"\n +99\s+1\s+20.0%")
        self.assertNotIn("distinct values", counts)
        self.assertRegex(counts, r"Blank\s+1\s+20.0%")
        with mock.patch.object(executor, "TEXT_TABLE_VALUES", 3):
            counts = "\n".join(self.card(self.attempt(copy_proposal(),
                                                       name="a-3")))
        self.assertRegex(counts, r"distinct values\s+4")
        self.assertRegex(counts, r"Blank\s+1\s+20.0%")

    def test_a_bad_summary_is_refused_on_read(self):
        root = self.attempt(geo.subnatid1_recode())
        path = root / review.RESULT_RECORD
        good = json.loads(path.read_text())
        self.assertEqual("values", good["summary"]["form"])

        def broken(change):
            result = copy.deepcopy(good)
            change(result)
            return result

        cases = {
            "an extra key": broken(lambda r: r["summary"].update(extra=1)),
            "a negative count": broken(
                lambda r: r["summary"].update(missing_rows=-1)),
            "a wrong form": broken(lambda r: r["summary"].update(form="codes")),
            "a value that is not a target": broken(
                lambda r: r["summary"]["distribution"][0].update(
                    value=SECRET_TEXT)),
            "counts that do not add up": broken(
                lambda r: r["summary"].update(total_rows=99)),
            "an extra diagnostic": broken(
                lambda r: r["diagnostics"].update(route_counts=[])),
        }
        for name, result in cases.items():
            with self.subTest(case=name):
                write_json(path, result)
                with self.assertRaises(review.ProposalReviewError) as caught:
                    review.inspect_attempt(root)
                self.assertNotIn(SECRET_TEXT, str(caught.exception))
        write_json(path, good)
        self.assertEqual("review", review.inspect_attempt(root).next_action)

    def test_approve_saves_the_complete_result_scope(self):
        # CHANGED (2026-09-30, B1 run loop): the owner removed the two review
        # lines "geography codes" and "geography representativeness": "Yes,
        # remove that its useless". The urban checker status goes from
        # "review" to "pass", so [a] saves at once with no "reviewed", and
        # review_acknowledged is false. The test still proves the complete
        # result scope.
        root = self.attempt(geo.urban_recode())
        self.assertEqual("pass", json.loads(
            (root / review.CHECKER_RECORD).read_text())["status"])
        screen, lines = self.screen("a")
        decision = review.review_attempt(root, screen=screen)
        self.assertEqual("approve", decision.decision)
        self.assertEqual(review.COMPLETE_RESULT, decision.approval_scope)
        record = json.loads((root / review.APPROVAL_RECORD).read_text())
        self.assertEqual(review.COMPLETE_RESULT, record["approval_scope"])
        self.assertEqual("complete", record["identity"]["approval_scope"])
        self.assertFalse(record["review_acknowledged"])
        self.assertIn("urban approved", "\n".join(lines))
        self.assertEqual("complete", review.inspect_attempt(root).next_action)

    # Added (2026-10-02, build D head rule): the invented approved columns
    # that the relationharm head rule reads. The hhid and pid equal the
    # invented row keys of attempt().
    HEAD_INPUTS = {"hhid": [1, 1, 2, 2, 3], "pid": [1, 2, 1, 2, 1],
                   "male": [1, 0, 1, 0, 1], "age": [40, 38, 30, 28, 50]}

    def relationharm_recode(self):
        """An invented relationharm recode of the invented Region column."""
        proposal = geo.base("relationharm")
        proposal["sources"] = [geo.source("Region")]
        proposal["evidence"] = [{"id": "e1", "kind": "profile", "reference": "Region",
                                 "page": None, "quote": None}]
        proposal["construction"] = {
            "strategy": "recode_or_standardize", "source_id": "Region",
            "mapping": [{"source_codes": [code], "target": code,
                         "evidence_refs": ["e1"]} for code in (1, 2, 3)],
            "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
            "explanation": "Invented relationship codes."}
        return proposal

    def test_the_relationship_cards_show_one_household_line_and_are_approvable(self):
        # Added (2026-09-30, B1 run loop): owner, "can we move the household
        # checks of relationharm to build D?" The card shows one review line
        # and the person can approve it.
        # CHANGED (2026-10-01, B4b item 15): the test asserted the review line
        # "household groups: The household checks wait for build D." on the
        # card and answered ("a", "reviewed"). The B1 ruling put the line on
        # the card; item 15's approved default removes every review line.
        # The test now asserts that checker.json holds the finding with status
        # review and that message, that the card does not show it, and that
        # [a] alone approves (CHECKER K9). Owner, 2026-10-01: "Can we also
        # remove the checker in the output? we dont need that".
        # CHANGED (2026-10-02, build D head rule): relationharm has its head
        # check now. Owner, 2026-10-02: "So there should be one household
        # head." For relationharm the test asserted the review line "The
        # household checks wait for build D." It now asserts the
        # household_heads finding with status pass, and that [a] alone
        # approves. The attempt gets the approved hhid, pid, male and age,
        # as in the run. relationcs keeps every assertion of before.
        for proposal, approved, found_check, expected in (
                (self.relationharm_recode(), self.HEAD_INPUTS, "household_heads",
                 [("pass", specialized_checks.HEAD_CHECK)]),
                (copy_proposal("relationcs", "Region", "identity"), None,
                 "household_groups",
                 # CHANGED (2026-10-15, no plan labels): the line was "The
                 # household checks wait for build D." Owner, 2026-10-15:
                 # "Please make sure that nothing says (build D) or
                 # somethign int he runs".
                 [("review", "The run does not do the household checks of "
                             "this variable yet.")])):
            variable = proposal["variable"]
            with self.subTest(variable=variable):
                root = self.attempt(proposal, name="r-" + variable,
                                    approved=approved)
                text = "\n".join(self.card(root))
                self.assertNotIn("household groups", text)
                self.assertNotIn("household identifiers", text)
                checker = json.loads((root / review.CHECKER_RECORD).read_text())
                found = [(finding.get("status"), finding.get("message"))
                         for finding in checker["report"]["findings"]
                         if finding.get("check") == found_check]
                self.assertEqual(expected, found)
                screen, lines = self.screen("a")
                decision = review.review_attempt(root, screen=screen)
                self.assertEqual("approve", decision.decision)
                self.assertEqual(review.COMPLETE_RESULT, decision.approval_scope)
                self.assertTrue(json.loads((root / review.APPROVAL_RECORD)
                                           .read_text())["review_acknowledged"])

    def test_the_geo_cards_show_no_geography_review_line(self):
        # Added (2026-09-30, B1 run loop): owner, "Yes, remove that its
        # useless".
        # CHANGED (2026-10-01, B4b item 15): the test asserted that the card
        # had a CHECKER block. It now asserts that the card has none, and
        # that checker.json holds no geography_codes and no
        # geography_representativeness finding, so the test still proves
        # that the lines are gone (CHECKER K9). Owner, 2026-10-01: "Can we
        # also remove the checker in the output? we dont need that".
        cases = (("u-1", geo.urban_recode()), ("s-1", geo.subnatid1_recode()),
                 ("s-2", copy_proposal()))
        for name, proposal in cases:
            with self.subTest(variable=proposal["variable"], attempt=name):
                root = self.attempt(proposal, name=name)
                text = "\n".join(self.card(root))
                self.assertNotIn("CHECKER", text)
                self.assertNotIn("geography codes", text)
                self.assertNotIn("geography representativeness", text)
                checker = json.loads((root / review.CHECKER_RECORD).read_text())
                checks = {finding.get("check")
                          for finding in checker["report"]["findings"]}
                self.assertFalse(checks & {"geography_codes",
                                           "geography_representativeness"})

    def test_c_prints_the_block_in_color(self):
        root = self.attempt(geo.urban_recode())
        env = {key: value for key, value in os.environ.items()
               if key not in ("GLD_PLAIN", "GLD_THEME")}
        with mock.patch.dict(os.environ, env, clear=True):
            stream = fx.Capture(tty=True)
            screen = plan_page.Screen(stream=stream,
                                      ask=fx.answering(stream, "c", None))
            review.review_attempt(root, screen=screen)
        styled = stream.getvalue()
        self.assertIn("\x1b[", styled)
        self.assertIn("replace", styled)
        self.assertIn("Urban_Rural", styled)
        screen, lines = self.screen("c")
        review.review_attempt(root, screen=screen)
        plain = "\n".join(lines)
        self.assertIn("replace urban = 0 if Urban_Rural == 2", plain)
        self.assertNotIn("\x1b[", plain)
        self.assertIn("urban > c", plain)

    def test_a_proposal_of_another_variable_in_the_folder_is_refused(self):
        root = self.attempt(geo.urban_recode())
        wrong = self.harmonization / "variables" / "subnatid1" / "attempts" / "a-1"
        wrong.parent.mkdir(parents=True)
        root.rename(wrong)
        with self.assertRaisesRegex(review.ProposalReviewError,
                                    "another variable than its attempt folder"):
            review.inspect_attempt(wrong)
        # The same files in their own folder read as before.
        wrong.rename(root)
        self.assertEqual("review", review.inspect_attempt(root).next_action)

    def test_the_failure_card_names_the_variable(self):
        proposal = geo.urban_recode()
        root = self.harmonization / "variables" / "urban" / "attempts" / "a-9"
        write_json(root / "task.json", {"schema_version": "1.0",
                                        "variable": "urban", "attempt_id": "a-9"})
        write_json(root / "proposal.json", proposal)
        write_json(root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": "urban",
            "proposal": pointer(root / "proposal.json"),
            "validation": {}, "accepted_at_utc": "2026-09-30T12:00:00+00:00"})
        review.persist_failed_attempt(
            root, stage="execution",
            error=executor.ProposalExecutionError("invented"))
        screen, lines = self.screen("k")
        decision = review.review_failed_attempt(root, screen=screen)
        text = "\n".join(lines)
        # CHANGED (2026-10-02, card titles): the failure card has the short
        # title too; it was "GLD HARMONIZATION - SYNTHETIC_SCHEMA_EXAMPLE -
        # urban". Owner, 2026-10-02: "can we remove GLD HARMONIZATIOn GHA
        # 2025 QLFS in every variable?".
        self.assertIn("GLD HARMONIZATION - SYNTHETIC_SCHEMA_EXAMPLE", lines)
        self.assertIn("Geography (GEO) 2/2 - urban", lines)
        self.assertIn("restricted interpreter", text)
        self.assertNotIn("labor", text.casefold())
        self.assertIn("urban > k", text)
        self.assertEqual("skip", decision.decision)
        self.assertEqual("urban", json.loads(
            (root / review.LOCAL_FAILURE_RECORD).read_text())["variable"])


if __name__ == "__main__":
    unittest.main()
