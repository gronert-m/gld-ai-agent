"""The request log names the variables of each request (build B4b, item 27).

Added (2026-10-01, B4b item 27). Owner, 2026-10-01: "why dont we specify
which variable was proposed? rather than variable: IND". The spec: "Each
line of the request log also records the variables that the request
submitted or repaired, by name (from the submit and repair calls), in place
of only the batch code." The field ``variable`` keeps the batch code
(decision B4b-D18).

The fill runs on the invented GEO payload of geo_fixtures.py with its
scripted runner, which reports each request after its calls, as the real
transport does. No model call and no network call happen. Each rule is
tested in both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import proposal_transport  # noqa: E402
import questionnaire_extract  # noqa: E402
import section_session  # noqa: E402
import test_section_fill as fill_tests  # noqa: E402
import test_section_session as session_tests  # noqa: E402

REPAIR = proposal_transport.REPAIR_TOOL_NAME


def read(columns):
    return ("read_column_profiles", {"columns": list(columns)})


def log_lines(folder: Path) -> list[dict]:
    lines: list[dict] = []
    for path in sorted(folder.glob("*.jsonl")):
        lines += [json.loads(line) for line in path.read_text().splitlines()]
    return lines


class TheFillLogTests(fill_tests.SectionFillCase):
    """Tests 1 to 4 on a scripted fill."""

    def lines(self):
        return log_lines(self.work / "request-log")

    def test_one_request_that_submits_two_variables_names_both(self):
        self.fill([[geo.call("urban", geo.urban_recode()),
                    geo.call("subnatid1", geo.subnatid1_recode())]],
                  variables=["urban", "subnatid1"], find=geo.good_find())
        (line,) = self.lines()
        self.assertEqual(["urban", "subnatid1"], line["variables"])
        self.assertEqual("GEO", line["variable"])

    def test_a_request_with_reads_only_names_none(self):
        self.fill([[read(["Region"])],
                   [geo.call("urban", geo.urban_recode()),
                    geo.call("subnatid1", geo.subnatid1_recode())]],
                  variables=["urban", "subnatid1"], find=geo.good_find())
        self.assertEqual([[], ["urban", "subnatid1"]],
                         [line["variables"] for line in self.lines()])

    def test_a_repair_names_its_variable_once(self):
        self.fill([
            [geo.call("urban", geo.urban_recode(urban_target=2)),
             geo.call("subnatid1", geo.subnatid1_recode())],
            [(REPAIR, {"variable": "urban", "base_revision": 1, "patch": [
                {"op": "replace", "path": "/construction/mapping/0/target",
                 "value": 1}]})],
        ], variables=["urban", "subnatid1"], find=geo.good_find())
        self.assertEqual([["urban", "subnatid1"], ["urban"]],
                         [line["variables"] for line in self.lines()])

    def test_a_call_that_the_batch_refuses_adds_no_name(self):
        # survey is not in this batch, and urban is accepted before its
        # second submission.
        _result, runners = self.fill([
            [geo.call("urban", geo.urban_recode())],
            [geo.call("survey", geo.survey_unresolved()),
             geo.call("urban", geo.urban_recode(urban_target=0)),
             geo.call("subnatid1", geo.subnatid1_recode())],
        ], variables=["urban", "subnatid1"], find=geo.good_find())
        self.assertEqual(["refused", "refused", "accepted"],
                         [reply["status"] for reply in runners[0].replies[1]])
        self.assertEqual([["urban"], ["subnatid1"]],
                         [line["variables"] for line in self.lines()])
        self.assertFalse(any("last_request_notice" in line for line in self.lines()))


class AfterRunner(session_tests.ScriptedRunner):
    """The scripted runner of test_section_session.py, with the order of
    the real transport: the calls first, then the record."""

    def run_turn(self, text, *, retry_text=None):
        self.turns.append((text, retry_text))
        self.action(self.dispatch)
        self.observer({
            "request_no": 1, "status": "completed", "input_tokens": 200,
            "output_tokens": 50, "reasoning_tokens": 10,
            "tool_calls": ["submit_variable_proposal"],
            "outcomes": ["dispatched"], "empty_reply": False,
            "elapsed_seconds": 0.5})
        return "model text"


class TheOtherSessionTests(unittest.TestCase):
    """Tests 5 and 6: the lstatus session, and the find and the read."""

    def setUp(self):
        self.case = session_tests.SectionSessionCase(
            methodName="test_questionnaire_search_and_exact_page_attachment")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.work = self.case.root / "Work" / "harmonization"

    def test_the_lstatus_session_names_lstatus(self):
        def factory(_provider, _system, _tools, dispatch, *, observer=None):
            return AfterRunner(dispatch, observer, lambda send: send(
                "submit_variable_proposal",
                {"variable": "lstatus", "proposal": {"status": "partial"}}))

        built = section_session.VariableAgentSession(allowed_row_units=section_session.LSTATUS_ROW_UNITS, 
            shared_payload=self.case.shared, task_payload=self.case.task,
            questionnaire_paths={"labor-form": self.case.pdf},
            categorical_profiles=self.case.categories,
            proposal_path=self.work / "proposal.json",
            request_log_path=self.work / "requests.jsonl",
            attempt_id="attempt-1", runner_factory=factory,
            proposal_session_factory=lambda **_kwargs: session_tests.FakeDraft(),
            output_root=self.work)
        built.run()
        (line,) = log_lines(self.work)
        self.assertEqual(["lstatus"], line["variables"])
        self.assertEqual("lstatus", line["variable"])



class TheFindLogTests(fill_tests.SectionFillCase):
    """Test 6: the find and the questionnaire read log through their own
    observer, so their lines have no names (the other direction). The find
    session is a questionnaire read session (SectionFindSession subclasses
    QuestionnaireReadSession), so one run covers the observer of both."""

    def test_the_find_lines_have_no_names(self):
        runners: list = []
        questionnaire_extract.find_or_load(
            self.root, self.build, section="GEO",
            runner_factory=geo.factory(runners, [
                [(questionnaire_extract.FIND_TOOL, geo.batch_find())]]))
        lines = log_lines(self.work / "request-log")
        self.assertEqual(1, len(lines))
        self.assertEqual(["submit_section_find"], lines[0]["tool_calls"])
        self.assertNotIn("variables", lines[0])
        self.assertNotIn("last_request_notice", lines[0])


if __name__ == "__main__":
    unittest.main()
