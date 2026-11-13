"""The fill of the JOB agent gets 20 requests (2026-10-08).

Added (2026-10-08, JOB fill of 20). Owner, 2026-10-08: "how many variables
do we have for JOB? I think we should also incrase the request there", and
the answer "20 for JOB only". JOB has 11 model variables in one fill batch,
but every session had the one limit of 10 requests since 2026-10-01. Now the
JOB fill gets session_limits.JOB_FILL_REQUESTS (20). Every other session
keeps 10: the fills of the other agents, every find and questionnaire read,
and the [s] card conversation also on a JOB card. The stop after 3 requests
with no progress stays. The plan page maximum and the remaining count
include 20 for the JOB fill.

The payloads are the invented GEO payload of geo_fixtures, written for the
sections JOB and DEM with two of their variables. Every column, code and
label is invented. The runners are scripted, so no model call and no network
call happen. Each rule is tested in both directions.

CHANGED (2026-10-20, find limit): every find and the questionnaire read of
LS get 20 requests (session_limits.MAX_READ_REQUESTS), and the tier 1 find
gets 200. The fills keep their limits: 20 for JOB, 10 for the others.
Owner, 2026-10-20: "20* and tier 1 200". The assertions that counted a find
of 10 changed, and each has its own CHANGED note.
"""
from __future__ import annotations

import copy
import itertools
import json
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

import card_conversation  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import payload_builder  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import schema_catalog  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import test_run_plan_page as plan_tests  # noqa: E402
import test_section_fill as fill_tests  # noqa: E402
from test_section_session import REVISION, _shared_sha  # noqa: E402

TEN = session_limits.MAX_SESSION_REQUESTS
JOB_LIMIT = session_limits.JOB_FILL_REQUESTS
# CHANGED (2026-10-20, find limit): the limit of a find of a section.
FIND = 20
JOB_VARIABLES = ("whours", "firmsize_l")
DEM_VARIABLES = ("male", "marital")
COLUMNS = ("Region", "Urban_Rural", "income", "district_name", "hhid", "pid")


def agent(code):
    return next(item for item in schema_catalog.AGENTS if item.code == code)


def write_payload(case, section, variables) -> payload_builder.PayloadBuild:
    """One payload revision of ``section`` with its manifest, as
    geo.write_geo_payload writes the GEO payload."""
    shared = geo.geo_shared(case, variables=variables)
    shared["section"] = section
    categories = geo.geo_categories()
    shared["categorical_profiles"] = {"ref": "categorical-profiles.json",
                                      "sha256": _shared_sha(categories)}
    shared_sha = _shared_sha(shared)
    artifacts = {
        payload_builder.SHARED_NAME: payload_builder._json_bytes(shared),
        payload_builder.CATEGORIES_NAME: payload_builder._json_bytes(categories),
    }
    for variable in variables:
        contract, output = payload_builder._schema_packet(variable)
        task = payload_builder._task_payload(
            survey_id=geo.SURVEY_ID, section=section, variable=variable,
            input_revision=REVISION, shared_sha=shared_sha,
            contract=contract, output=output, dependencies={},
            has_questionnaires=True)
        artifacts[f"tasks/{variable}.json"] = payload_builder._json_bytes(task)
    records = {ref: payload_builder._artifact_record(data)
               for ref, data in sorted(artifacts.items())}
    revision = payload_builder._sha256(payload_builder._canonical_bytes(records))
    manifest = {"schema_version": "1.0", "revision": revision,
                "artifacts": records}
    root = case.root / "Work" / "harmonization" / "payloads" / revision
    for ref, data in artifacts.items():
        (root / ref).parent.mkdir(parents=True, exist_ok=True)
        (root / ref).write_bytes(data)
    (root / payload_builder.MANIFEST_NAME).write_bytes(
        payload_builder._json_bytes(manifest))
    return payload_builder.PayloadBuild(
        revision=revision, root=root,
        shared_path=root / payload_builder.SHARED_NAME,
        categorical_profiles_path=root / payload_builder.CATEGORIES_NAME,
        reviewed_labels_path=root / payload_builder.REVIEWED_LABELS_NAME,
        task_paths={variable: root / "tasks" / f"{variable}.json"
                    for variable in variables},
        input_revision=copy.deepcopy(REVISION),
        available_columns=tuple(column["variable"]
                                for column in shared["columns"]),
    )


def find_of(variables):
    """A find with one question and one shortlisted column per variable."""
    return {"questions": [geo.question("Q10", 1)],
            "shortlist": {name: {"columns": ["income"], "question_ids": ["Q10"]}
                          for name in variables}}


def progress_reads(count):
    """``count`` requests, each one read of a new set of columns, so each
    request is progress and the stall rule never stops the fill first."""
    sets = [list(group) for size in range(1, len(COLUMNS) + 1)
            for group in itertools.combinations(COLUMNS, size)]
    if count > len(sets):
        raise AssertionError("progress_reads needs more column sets")
    return [[fill_tests.read(names)] for names in sets[:count]]


class TheLimitTests(unittest.TestCase):
    """session_limits: the limit of each fill and the two counts."""

    def test_the_job_fill_gets_20_and_every_other_fill_10(self):
        self.assertEqual(20, JOB_LIMIT)
        self.assertEqual(JOB_LIMIT, session_limits.fill_requests("JOB"))
        for code in schema_catalog.AGENT_CODES:
            if code != "JOB":
                with self.subTest(code=code):
                    self.assertEqual(TEN, session_limits.fill_requests(code))
        # The other sessions keep the one limit of 10.
        self.assertEqual(TEN, session_limits.MAX_FILL_REQUESTS)
        # CHANGED (2026-10-20, find limit): the find limit is FIND (20). The
        # assertion was TEN for MAX_READ_REQUESTS.
        self.assertEqual(FIND, session_limits.MAX_READ_REQUESTS)
        self.assertEqual(TEN, session_limits.MAX_TALK_REQUESTS)
        self.assertEqual(TEN, session_limits.fill_requests(None))
        self.assertEqual(TEN, session_limits.fill_requests("job"))

    def test_the_function_reads_the_constants(self):
        with mock.patch.object(session_limits, "JOB_FILL_REQUESTS", 15):
            self.assertEqual(15, session_limits.fill_requests("JOB"))
            self.assertEqual(TEN, session_limits.fill_requests("DEM"))
        with mock.patch.object(session_limits, "MAX_FILL_REQUESTS", 7):
            self.assertEqual(JOB_LIMIT, session_limits.fill_requests("JOB"))
            self.assertEqual(7, session_limits.fill_requests("DEM"))

    def test_the_first_run_maximum_counts_20_for_the_job_fill(self):
        job, dem = agent("JOB"), agent("DEM")
        # CHANGED (2026-10-20, find limit): each find counts FIND (20). The
        # assertions counted a find of TEN: 30, 20, 200, the formula with
        # 2 x TEN, and 190. Now: 9 x (20 + 10) + 20 for the LS find + 10
        # more for the JOB fill = 300, and 290 with a JOB fill of 10.
        # CHANGED (2026-10-28, second look): each fill also counts the user
        # lens (2) and one second look with the fill limit of its agent, so
        # the JOB second look counts 20 too. The assertions were FIND +
        # JOB_LIMIT, FIND + TEN, 300, the formula with no lens and no second
        # look, and 290. Now 418, and 398 with a JOB fill of 10 (20 less:
        # the fill and the second look). Owner, 2026-10-28: "Yes, good Lets
        # try to do everything".
        lens = session_limits.LENS_REQUESTS
        self.assertEqual(FIND + JOB_LIMIT + lens + JOB_LIMIT,
                         session_limits.max_requests([job]))
        self.assertEqual(FIND + TEN + lens + TEN, session_limits.max_requests([dem]))
        # CHANGED (2026-11-12, section 10): 460. It was 418. The agent
        # Secondary activity adds a find (20), a fill (10), the user lens (2)
        # and a second look (10).
        self.assertEqual(460, session_limits.max_requests())
        self.assertEqual(len(schema_catalog.AGENTS) * (FIND + TEN + lens + TEN) + FIND
                         + 2 * (JOB_LIMIT - TEN), session_limits.max_requests())
        # CHANGED (2026-11-12, section 10): 440. It was 398 (418 less 20).
        # The whole run counts 460 with the agent Secondary activity.
        with mock.patch.object(session_limits, "JOB_FILL_REQUESTS", TEN):
            self.assertEqual(440, session_limits.max_requests())

    def test_the_remaining_count_counts_20_for_the_job_fill(self):
        job, dem = agent("JOB"), agent("DEM")
        # CHANGED (2026-10-20, find limit): the find of JOB counts FIND (20).
        # The assertion was TEN + JOB_LIMIT.
        # CHANGED (2026-10-28, second look): each fill that a resumed run can
        # still make also counts the user lens (2) and one second look with
        # the fill limit. The assertions were FIND + JOB_LIMIT, JOB_LIMIT,
        # TEN and JOB_LIMIT.
        after_job = session_limits.LENS_REQUESTS + JOB_LIMIT
        after_dem = session_limits.LENS_REQUESTS + TEN
        self.assertEqual(FIND + JOB_LIMIT + after_job,
                         session_limits.requests_left([job], {}, ()))
        self.assertEqual(JOB_LIMIT + after_job,
                         session_limits.requests_left([job], {}, {"JOB"}))
        self.assertEqual(TEN + after_dem,
                         session_limits.requests_left([dem], {}, {"DEM"}))
        self.assertEqual(0, session_limits.requests_left(
            [job], {"JOB": job.variables}, ()))
        open_one = {"JOB": job.variables[1:]}
        self.assertEqual(JOB_LIMIT + after_job, session_limits.requests_left(
            [job], open_one, {"JOB"}))
        self.assertEqual(session_limits.max_requests(),
                         session_limits.requests_left(schema_catalog.AGENTS,
                                                      {}, ()))

    def test_the_stop_texts_name_the_limit_of_the_fill(self):
        self.assertEqual("the fill reached its 20-request limit",
                         section_session.fill_stop_text("request_limit", 20))
        self.assertEqual("not looked at: the fill reached its 20-request limit",
                         section_session.fill_stop_logic("request_limit", False,
                                                         JOB_LIMIT))
        self.assertEqual("not finished: the fill reached its 20-request limit",
                         section_session.fill_stop_logic("request_limit", True,
                                                         JOB_LIMIT))
        # The other direction: with no limit, the text names 10, and the
        # stall text has no limit.
        self.assertEqual("the fill reached its 10-request limit",
                         section_session.fill_stop_text("request_limit"))
        self.assertEqual(section_session.FILL_STOPS["no_progress"],
                         section_session.fill_stop_text("no_progress", JOB_LIMIT))


class FillCase(fill_tests.SectionFillCase):
    """A fill of two variables of one section on the invented payload."""

    SECTION = "JOB"
    VARIABLES = JOB_VARIABLES

    def setUp(self):
        fill_tests.session_tests.SectionSessionCase.setUp(self)
        self.work = self.root / "Work" / "harmonization"
        self.build = write_payload(self, self.SECTION, self.VARIABLES)

    def section_fill(self, requests):
        runners: list = []
        result = section_session.run_section_fill(
            self.root, self.build, section=self.SECTION,
            variables=list(self.VARIABLES), find=find_of(self.VARIABLES),
            batch_id="b1", runner_factory=geo.factory(runners, requests))
        return result, runners

    def failure(self, variable):
        return json.loads((self.attempt(variable) / "failure.json")
                          .read_text(encoding="utf-8"))


class TheJobFillTests(FillCase):

    def test_a_job_fill_gets_20_and_stops_at_20(self):
        result, runners = self.section_fill(progress_reads(JOB_LIMIT + 5))
        runner = runners[0]
        self.assertEqual(JOB_LIMIT, runner.max_requests)
        self.assertEqual(JOB_LIMIT, runner.requests)
        opening = json.loads(runner.texts[0])
        self.assertEqual("JOB", opening["section"])
        self.assertEqual(JOB_LIMIT, opening["runtime"]["request_limit"])
        self.assertEqual("request_limit", result.stop)
        text = "not looked at: the fill reached its 20-request limit"
        self.assertEqual({name: text for name in JOB_VARIABLES}, result.stopped)
        for name in JOB_VARIABLES:
            failure = self.failure(name)
            self.assertEqual(("failed", "request_limit", False),
                             (failure["status"], failure["stop"],
                              failure["looked_at"]))

    def test_a_job_fill_goes_past_10_requests(self):
        # The other direction of the old limit: request 11 to 20 run.
        _result, runners = self.section_fill(progress_reads(TEN + 2))
        self.assertEqual(TEN + 2, runners[0].requests)

    def test_three_stalls_still_stop_a_job_fill(self):
        result, runners = self.section_fill([[fill_tests.read(["Region"])]]
                                            * JOB_LIMIT)
        self.assertEqual(1 + section_session.MAX_CONSECUTIVE_NO_PROGRESS,
                         runners[0].requests)
        self.assertEqual("no_progress", result.stop)


class TheDemFillTests(FillCase):

    SECTION = "DEM"
    VARIABLES = DEM_VARIABLES

    def test_a_dem_fill_gets_10_and_stops_at_10(self):
        result, runners = self.section_fill(progress_reads(JOB_LIMIT + 5))
        runner = runners[0]
        self.assertEqual(TEN, runner.max_requests)
        self.assertEqual(TEN, runner.requests)
        self.assertEqual(TEN, json.loads(runner.texts[0])["runtime"]
                         ["request_limit"])
        self.assertEqual("request_limit", result.stop)
        text = "not looked at: the fill reached its 10-request limit"
        self.assertEqual({name: text for name in DEM_VARIABLES}, result.stopped)


class TheJobCardTests(FillCase):
    """[s] on a JOB card keeps MAX_TALK_REQUESTS."""

    def conversation(self, runners, requests):
        variable = JOB_VARIABLES[0]
        inputs = section_session.fill_inputs(self.root, self.build,
                                             section="JOB", names=[variable])
        attempt_root = (inputs.harmonization_root / "variables" / variable
                        / "attempts" / f"t1-{variable}")
        return card_conversation.CardConversation(
            card_facts={"variable": variable}, card_attempt="a1",
            message="Read the columns again and tell me what you see.",
            shared_payload=inputs.shared, task_payloads=inputs.tasks,
            questionnaire_paths=inputs.questionnaire_paths,
            categorical_profiles=inputs.categorical,
            find=find_of([variable]), variables=[variable],
            attempt_roots={variable: attempt_root},
            request_log_path=inputs.log_path, batch_id="t1",
            output_root=inputs.harmonization_root,
            runner_factory=geo.factory(runners, requests),
            documents=inputs.documents)

    def test_s_on_a_job_card_gets_10(self):
        runners: list = []
        session = self.conversation(runners, progress_reads(JOB_LIMIT + 5))
        self.assertEqual("JOB", session.section)
        self.assertEqual(TEN, session.REQUEST_LIMIT)
        runner = runners[0]
        self.assertEqual(TEN, runner.max_requests)
        session.ask("Read the columns again and tell me what you see.")
        self.assertEqual(TEN, runner.max_requests)
        self.assertEqual(TEN, runner.requests)
        opening = json.loads(runner.texts[0])
        self.assertEqual("card_conversation_task", opening["message_type"])
        self.assertEqual(TEN, opening["runtime"]["request_limit"])
        self.assertTrue(session.limit_reached)

    def test_the_fill_of_the_same_card_gets_20(self):
        # The other direction: the fill session of the same JOB payload.
        runners: list = []
        variable = JOB_VARIABLES[0]
        section_session.run_section_fill(
            self.root, self.build, section="JOB", variables=[variable],
            find=find_of([variable]), batch_id="f1",
            runner_factory=geo.factory(runners, progress_reads(1)))
        self.assertEqual(JOB_LIMIT, runners[0].max_requests)


class ThePageTests(unittest.TestCase):
    """The section page names the fill limit of its agent."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.schema = fx.build_schema(self.root)
        self.survey = fx.build_survey(self.root, "prepped")

    def page(self, section):
        code, text = plan_tests.page_text(self.root, self.survey, self.schema,
                                          "plain", section=section,
                                          whole_run=False)
        self.assertEqual(0, code, text)
        return " ".join(text.split())

    def test_the_job_page_says_20_and_the_geo_page_10(self):
        text = self.page("JOB")
        self.assertIn(f"One session, at most {JOB_LIMIT} requests. [s] on a card "
                      "opens a conversation with the agent.", text)
        # CHANGED (2026-10-20, find limit): the find of JOB names FIND (20).
        # The assertion was "The find of JOB keeps 10" with TEN. The GEO find
        # names 20 too, so the last assertion looks at the fill line of GEO
        # only. It was assertNotIn(f"at most {JOB_LIMIT} requests").
        self.assertIn(f"One session, at most {FIND} requests, the PDFs attached "
                      "once.", text)
        text = self.page("GEO")
        self.assertIn(f"One session, at most {TEN} requests. [s] on a card", text)
        self.assertNotIn(f"at most {JOB_LIMIT} requests. [s] on a card", text)

    def test_the_whole_run_page_counts_300(self):
        # CHANGED (2026-10-20, find limit): the maximum is 300, with a find
        # limit of 20. The test was test_the_whole_run_page_counts_200 and
        # asserted "at most 200 requests in all".
        code, text = plan_tests.page_text(self.root, self.survey, self.schema,
                                          "plain")
        self.assertEqual(0, code, text)
        # The plain page starts each line with the clock.
        # CHANGED (2026-10-28, second look): the maximum is 418, with the user
        # lens and the second look after each fill. It asserted "at most 300".
        words = [word for word in text.split() if word != fx.CLOCK]
        # CHANGED (2026-11-12, section 10): 460. It was 418. The agent
        # Secondary activity adds a find (20), a fill (10), the user lens (2)
        # and a second look (10).
        self.assertIn("at most 460 requests in all", " ".join(words))


if __name__ == "__main__":
    unittest.main()
