"""A limit of 10 requests for every model session (build B4b, item 26).

Added (2026-10-01, B4b item 26). The owner approved the B4b spec on
2026-10-01: "yes approve". Owner, 2026-10-01: "I think request calls limits
are problematic, we should limit it all to 10." On THA the industry fill
used its 4 requests to look things up and submitted one proposal in the
last one, so industrycat_isic got none. SPEC.md item 26: "The stop after 3
requests with no progress stays. The texts that name a limit read it from
the one constant, and the plan page computes its "at most N requests" from
the new limits."

The run tests use the invented survey of the whole run, and one scripted
runner answers every session, so no model call and no network call happen.
Each rule is tested in both directions.
"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import plan_fixtures as fx  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import schema_catalog  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import test_approved_columns as tac  # noqa: E402
import test_run_plan_page as plan_tests  # noqa: E402
import test_section_fill as fill_tests  # noqa: E402

LIMIT = session_limits.MAX_SESSION_REQUESTS
NAMES = ("MAX_READ_REQUESTS", "MAX_FILL_REQUESTS", "MAX_MODEL_REQUESTS_PER_ATTEMPT")
# The texts that the item removes. No code file and no prompt holds them.
OLD_TEXTS = ("4-request", "three-request", "four-request", "eight-request",
             "at most 3 requests", "at most 4 requests", "at most 8 requests")


class TheConstantTests(unittest.TestCase):

    def test_one_constant_of_ten(self):
        self.assertEqual(10, LIMIT)
        for name in NAMES:
            with self.subTest(name=name):
                self.assertEqual(LIMIT, getattr(session_limits, name))
        self.assertEqual(LIMIT, section_session.MAX_FILL_REQUESTS)
        self.assertEqual(LIMIT, section_session.MAX_MODEL_REQUESTS_PER_ATTEMPT)
        self.assertEqual(LIMIT, qx.MAX_READ_REQUESTS)
        self.assertEqual(LIMIT, section_session.SectionFillSession.REQUEST_LIMIT)
        self.assertEqual(LIMIT, section_session.VariableAgentSession.REQUEST_LIMIT)
        # The stop after 3 requests with no progress stays.
        self.assertEqual(3, section_session.MAX_CONSECUTIVE_NO_PROGRESS)

    def test_the_maximum_of_the_run(self):
        self.assertEqual(200, session_limits.max_requests())
        routes = sum(1 for agent in schema_catalog.AGENTS if agent.route is not None)
        self.assertEqual(len(schema_catalog.AGENTS) * 2 * LIMIT + routes * 2 * LIMIT,
                         session_limits.max_requests())

    def test_no_code_file_or_prompt_names_an_old_limit(self):
        folder = HERE.parent
        files = [*folder.glob("*.py"), *(folder / "prompts").glob("*.md")]
        self.assertTrue(files)
        for path in files:
            text = path.read_text(encoding="utf-8")
            for old in OLD_TEXTS:
                with self.subTest(path=path.name, text=old):
                    self.assertNotIn(old, text)


class TheTextTests(unittest.TestCase):
    """Each text that names a limit holds the number of its constant."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.schema = fx.build_schema(self.root)
        self.survey = fx.build_survey(self.root, "prepped")

    def page(self, section):
        code, text = plan_tests.page_text(self.root, self.survey, self.schema,
                                          "plain", section=section, whole_run=False)
        self.assertEqual(0, code, text)
        return " ".join(text.split())

    def test_the_section_page(self):
        text = self.page("GEO")
        self.assertIn(f"One session, at most {LIMIT} requests, the PDFs attached once.",
                      text)
        # CHANGED (2026-10-01, B4b item 13): the line said "[s] on a card
        # starts one small fill." [s] on a card now opens a conversation.
        # Owner, 2026-10-01: "lets just do A... then that convesatoin agent
        # can also revise the proposal". The limit part does not change.
        self.assertIn(f"One session, at most {LIMIT} requests. [s] on a card opens "
                      "a conversation with the agent.", text)
        # The other direction: the page reads the constants.
        with mock.patch.object(session_limits, "MAX_READ_REQUESTS", 7), \
                mock.patch.object(session_limits, "MAX_FILL_REQUESTS", 6):
            text = self.page("GEO")
        self.assertIn("One session, at most 7 requests, the PDFs attached once.", text)
        self.assertIn("One session, at most 6 requests. [s] on a card", text)

    def test_the_labor_status_page(self):
        text = self.page("LS")
        self.assertIn(f"One questionnaire read, then one model session: at most {LIMIT} "
                      "requests, up to two schema repairs", text)
        self.assertIn(f"One session, at most {LIMIT} requests.", text)
        with mock.patch.object(session_limits, "MAX_MODEL_REQUESTS_PER_ATTEMPT", 5):
            text = self.page("LS")
        self.assertIn("then one model session: at most 5 requests", text)

    def test_the_stop_texts(self):
        self.assertEqual(f"The questionnaire read exceeded its {LIMIT}-request limit.",
                         qx.QuestionnaireReadSession.TEXTS["limit"])
        self.assertEqual(f"The find exceeded its {LIMIT}-request limit.",
                         qx.SectionFindSession.TEXTS["limit"])
        self.assertEqual(f"the fill reached its {LIMIT}-request limit",
                         section_session.FILL_STOPS["request_limit"])


class TheRunnerTests(tac.JobRunCase):
    """The find, the fill, the questionnaire read and the lstatus session of a
    whole run each configure their runner with the limit."""

    def test_every_session_gets_the_limit(self):
        script = self.script()
        runners = []

        def factory(*args, **kwargs):
            runner = script.factory(*args, **kwargs)
            runners.append(runner)
            return runner

        ask, lines, held = self.answers(*tac.run_answers())
        code = tac.survey_run.run(self.survey, say=lines.append, ask=ask,
                                  runner_factory=factory)
        self.assertEqual(0, code, "\n".join(lines))
        kinds = {runner.record.get("kind") for runner in runners}
        self.assertEqual({"section_find_task", "section_fill_task",
                          "questionnaire_read_task", "harmonization_specialist_task"},
                         kinds)
        for runner in runners:
            with self.subTest(kind=runner.record.get("kind")):
                self.assertEqual(LIMIT, runner.max_requests)


class TheStallTests(unittest.TestCase):
    """The other direction: three requests with no progress still stop a
    fill at request 3, before the limit."""

    def test_three_stalls_stop_before_the_limit(self):
        case = fill_tests.SectionFillCase(methodName="setUp")
        case.setUp()
        self.addCleanup(case.doCleanups)
        result, runners = case.fill([[("no_such_tool", {})]] * LIMIT)
        self.assertEqual(3, runners[0].requests)
        self.assertLess(runners[0].requests, LIMIT)
        self.assertEqual("no_progress", result.stop)


if __name__ == "__main__":
    unittest.main()
