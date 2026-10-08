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

CHANGED (2026-10-08, JOB fill of 20): the fill of the JOB agent gets 20
requests (session_limits.JOB_FILL_REQUESTS). Every other session keeps the
limit of 10. Owner, 2026-10-08: "how many variables do we have for JOB? I
think we should also incrase the request there", and the answer "20 for
JOB only". test_job_fill_limit.py tests the JOB limit.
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
        # CHANGED (2026-10-05, option B): the lstatus session is gone, so the
        # maximum is 9 x (10 + 10) = 180. It was 200, with 2 x 10 for the
        # route agent (LS), and the field route of an agent is gone. The
        # owner asked to "move lstatus onto the normal LS fill with the
        # coming routes".
        # CHANGED (2026-10-07, cost): LS counts one more find, because a read
        # whose extract holds no question is followed by a model find. The
        # maximum is 9 x (10 + 10) + 10 = 190. The assertions were 180 and
        # 9 x 2 x LIMIT, which were 10 too low for that path.
        # CHANGED (2026-10-08, JOB fill of 20): the JOB fill counts
        # JOB_FILL_REQUESTS (20), so the maximum is 190 + 10 = 200. The
        # assertions were 190 and 9 x 2 x LIMIT + LIMIT. Owner, 2026-10-08: "how many variables do we have for JOB? I think
        # we should also incrase the request there", and the answer "20 for
        # JOB only".
        self.assertEqual(200, session_limits.max_requests())
        self.assertEqual(len(schema_catalog.AGENTS) * 2 * LIMIT + LIMIT
                         + session_limits.JOB_FILL_REQUESTS - LIMIT,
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
        # CHANGED (2026-10-05, option B): the LS page has the find row of
        # every agent, with the questionnaire read of at most
        # MAX_READ_REQUESTS requests, and the fill row. The row of the
        # lstatus session ("One questionnaire read, then one model session:
        # at most 10 requests, up to two schema repairs") is gone with that
        # session, so the page reads MAX_READ_REQUESTS in place of
        # MAX_MODEL_REQUESTS_PER_ATTEMPT. The owner asked to "move lstatus
        # onto the normal LS fill with the coming routes".
        text = self.page("LS")
        self.assertIn(f"one questionnaire read of at most {LIMIT} requests", text)
        self.assertIn(f"One session, at most {LIMIT} requests.", text)
        self.assertNotIn("one model session", text)
        with mock.patch.object(session_limits, "MAX_READ_REQUESTS", 5):
            text = self.page("LS")
        self.assertIn("one questionnaire read of at most 5 requests", text)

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
        # CHANGED (2026-10-05, option B): the lstatus session
        # (harmonization_specialist_task) is gone, because the LS fill fills
        # lstatus. The set held it.
        self.assertEqual({"section_find_task", "section_fill_task",
                          "questionnaire_read_task"}, kinds)
        # CHANGED (2026-10-08, JOB fill of 20): the JOB fill gets
        # JOB_FILL_REQUESTS (20); every other session, the JOB find too, keeps
        # LIMIT. The loop asserted LIMIT for every runner. Owner, 2026-10-08: "how many variables do we have for JOB? I think
        # we should also incrase the request there", and the answer "20 for
        # JOB only".
        sessions = {(runner.record.get("kind"), runner.record.get("section"))
                    for runner in runners}
        self.assertIn(("section_fill_task", "JOB"), sessions)
        self.assertIn(("section_find_task", "JOB"), sessions)
        for runner in runners:
            kind, section = runner.record.get("kind"), runner.record.get("section")
            with self.subTest(kind=kind, section=section):
                expected = (session_limits.JOB_FILL_REQUESTS
                            if (kind, section) == ("section_fill_task", "JOB")
                            else LIMIT)
                self.assertEqual(expected, runner.max_requests)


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
