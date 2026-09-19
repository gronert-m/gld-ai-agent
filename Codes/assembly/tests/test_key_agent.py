"""Tests for the bounded key agent. No model and no network anywhere.

Every test drives the REAL session, the real vetoes, the real
measurements and the real caps. Only the thing that would cost money is
replaced: a scripted fake stands where the chat runner stands.

The fake that matters is agent_fakes.GreedySearch. It submits the
universe a careful reader would, then grows a key one universe column at
a time until the key is unique, which is exactly what the prompt asks a
model to do, so a test that passes with it proves the tools can FIND a
key and not only refuse a bad one.

CHANGED, for the file. A session now measures nothing before the model
submits the dataset's identification universe. The tests that call a
tool by hand submit the careful reader's universe first, through
``with_universe``. That changes their setup, not what they assert, unless
a test says otherwise.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import agent_fakes as fakes  # noqa: E402
import assembly_fixtures as fixtures  # noqa: E402
import key_agent  # noqa: E402
import key_tools  # noqa: E402


class Clock:
    """A clock a test moves by hand."""

    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def session_for(stata_dir, **options) -> key_agent.KeySession:
    reader = key_tools.DatasetReader(stata_dir)
    return key_agent.KeySession(reader, reader.names(), **options)


def with_universe(session: key_agent.KeySession) -> key_agent.KeySession:
    """The session after the scripted agent submitted every universe."""
    for name in session.datasets:
        session.dispatch("submit_universe", {
            "dataset": name,
            "variables": fakes.careful_universe(session, name)})
    return session


class TestTheSearch(unittest.TestCase):
    """The agent finds the key, whatever length it is."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls.four = fixtures.build(root)
        cls.wide = fixtures.build_four_columns(root)
        cls.dup = fixtures.build_duplicated(root)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def run_agent(self, stata_dir, **options):
        session = session_for(stata_dir, **options)
        runner = fakes.GreedySearch(session)
        result = key_agent.run_key_agent(session, runner, "TST")
        return result, session, runner

    def test_the_agent_finds_a_two_column_key(self):
        result, _, _ = self.run_agent(fixtures.stata_dir(self.four))
        found = {r["dataset"]: r for r in result["datasets"]}
        self.assertEqual(["hhid", "pid"], found["persons_jan.dta"]["key"])
        self.assertTrue(found["persons_jan.dta"]["unique"])
        self.assertEqual("person", found["persons_jan.dta"]["level"])

    def test_the_agent_finds_a_four_column_key(self):
        """The household serial only counts inside its sampling unit, and
        the file holds two months. Nothing shorter is unique."""
        stata = self.wide / "FOU_2026_LFS_V01_M" / "Data" / "Stata"
        result, _, _ = self.run_agent(stata)
        record = result["datasets"][0]
        self.assertEqual(["psu", "hhno", "line", "month"], record["key"])
        self.assertTrue(record["unique"])
        self.assertEqual("done", result["status"])

    def test_the_keys_it_rejected_are_kept_with_their_counts(self):
        stata = self.wide / "FOU_2026_LFS_V01_M" / "Data" / "Stata"
        result, _, _ = self.run_agent(stata)
        rejected = result["datasets"][0]["rejected"]
        self.assertEqual([["psu"], ["psu", "hhno"], ["psu", "hhno", "line"]],
                         [r["key"] for r in rejected])
        self.assertTrue(all(r["duplicates"] > 0 for r in rejected))
        self.assertEqual(300, rejected[0]["rows"])

    def test_a_dataset_that_stays_duplicated_reports_its_duplicates(self):
        """No allowed column can separate these rows, and the one column
        that would is a wage. The record says so with the count instead
        of claiming a key that is not one.

        CHANGED. The status was "duplicates_left". The owner's
        specification names the statuses, and a key that was measured and
        is not unique is "candidates_measured_not_unique". The test still
        asks for the same thing: a measured key that leaves duplicates.
        """
        stata = self.dup / "DUP_2026_LFS_V01_M" / "Data" / "Stata"
        result, _, _ = self.run_agent(stata)
        record = result["datasets"][0]
        self.assertFalse(record["unique"])
        self.assertEqual("candidates_measured_not_unique", record["status"])
        self.assertEqual(60, record["rows"])
        self.assertEqual(20, record["distinct"])
        self.assertEqual(40, record["duplicates"])

    def test_the_session_stops_as_soon_as_every_dataset_has_a_key(self):
        result, _, runner = self.run_agent(fixtures.stata_dir(self.four))
        self.assertEqual("every dataset has a key", result["stop_reason"])
        self.assertEqual(1, result["turns"])
        self.assertEqual(4, len(result["datasets"]))

    def test_a_dataset_it_cannot_solve_does_not_stop_the_rest(self):
        """CHANGED. The status was "no_key_found". The agent measured
        region on hh.dta, found it not unique and submitted nothing, so
        the accurate status is "candidates_measured_not_unique": a key
        was measured, and none identifies the rows. The owner's
        specification forbids a status that hides what was measured.
        The rest of the test is unchanged.

        CHANGED (2026-09-19, the best key). The key was empty. When no
        key the agent measured is unique, the record now keeps the best
        one it measured, so the key is region, with its duplicates, and
        the status stays candidates_measured_not_unique. The session's
        status was "incomplete", because a dataset had no key. Every
        dataset has a key now, one of them with duplicates, so the status
        is "done", as it was for a submitted key that repeats."""
        session = session_for(fixtures.stata_dir(self.four))
        runner = fakes.GreedySearch(
            session, order={"hh.dta": ["region"]},
            submit_when_not_unique=False)
        result = key_agent.run_key_agent(session, runner, "TST")
        found = {r["dataset"]: r for r in result["datasets"]}
        self.assertEqual("candidates_measured_not_unique",
                         found["hh.dta"]["status"])
        self.assertEqual(["region"], found["hh.dta"]["key"])
        self.assertGreater(found["hh.dta"]["duplicates"], 0)
        self.assertEqual([], found["hh.dta"]["submitted_key"])
        self.assertEqual("done", result["status"])
        for name in ("persons_jan.dta", "persons_feb.dta", "educ.dta"):
            self.assertTrue(found[name]["unique"], name)

    def test_the_level_falls_back_when_the_agent_names_a_word_of_its_own(self):
        session = with_universe(session_for(fixtures.stata_dir(self.four)))
        session.dispatch("submit_key", {"dataset": "persons_jan.dta",
                                        "columns": ["hhid", "pid"],
                                        "level": "whatever"})
        self.assertEqual("person",
                         session.submissions["persons_jan.dta"]["level"])


class TestTheRuleIsEnforcedInCode(unittest.TestCase):
    """A prompt is advice. This is the part that cannot be talked past."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.survey = fixtures.build(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def setUp(self):
        self.session = with_universe(
            session_for(fixtures.stata_dir(self.survey)))

    def test_nothing_is_measured_before_the_universe(self):
        session = session_for(fixtures.stata_dir(self.survey))
        answer = session.dispatch("measure_key", {
            "dataset": "persons_jan.dta", "columns": ["hhid", "pid"]})
        self.assertIn("no identification universe yet", answer)
        self.assertIn("submit_universe", answer)
        self.assertEqual(0, session.measurement_count)

    def test_a_column_outside_the_universe_is_never_measured(self):
        """No veto stops ``contact``, a text note. The model left it out
        of the universe, so it cannot enter a key."""
        answer = self.session.dispatch(
            "measure_key", {"dataset": "persons_jan.dta",
                            "columns": ["hhid", "contact"]})
        self.assertIn("contact is refused", answer)
        self.assertIn("not in the identification universe", answer)
        self.assertEqual(0, self.session.measurement_count)

    def test_a_refused_column_is_never_measured(self):
        answer = self.session.dispatch(
            "measure_key", {"dataset": "persons_jan.dta",
                            "columns": ["hhid", "age"]})
        self.assertIn("age is refused", answer)
        self.assertIn("age of the person", answer)
        self.assertEqual(0, self.session.measurement_count)
        self.assertEqual([], self.session.measurements["persons_jan.dta"])

    def test_the_refusal_carries_the_whole_allowed_list(self):
        answer = self.session.dispatch(
            "measure_key", {"dataset": "persons_jan.dta",
                            "columns": ["sex"]})
        for role in ("sampling unit", "household", "person line", "period"):
            self.assertIn(role, answer)
        self.assertIn("hhid, pid, month", answer)

    def test_a_refused_column_cannot_be_submitted_either(self):
        answer = self.session.dispatch(
            "submit_key", {"dataset": "persons_jan.dta",
                           "columns": ["hhid", "sex"], "level": "person"})
        self.assertIn("refused", answer)
        self.assertEqual({}, self.session.submissions)

    def test_a_column_the_dataset_does_not_hold_is_named(self):
        answer = self.session.dispatch(
            "measure_key", {"dataset": "hh.dta", "columns": ["ghost"]})
        self.assertIn("ghost", answer)
        self.assertEqual(0, self.session.measurement_count)

    def test_a_dataset_outside_the_survey_is_refused(self):
        answer = self.session.dispatch(
            "measure_key", {"dataset": "/etc/passwd", "columns": ["hhid"]})
        self.assertIn("not a dataset of this survey", answer)

    def test_the_submitted_counts_are_measured_and_not_taken_on_trust(self):
        """The agent submits a key it never measured. The record still
        holds the real counts, because the code measures it again."""
        self.session.dispatch("submit_key", {"dataset": "persons_jan.dta",
                                             "columns": ["hhid"],
                                             "level": "person"})
        record = self.session.submissions["persons_jan.dta"]
        self.assertEqual(0, self.session.measurement_count)
        self.assertFalse(record["unique"])
        self.assertEqual(90, record["duplicates"])

    def test_the_refusals_are_kept_for_the_report(self):
        """CHANGED (2026-09-18, flags). The kept reason was "the name says
        it is a wage, a payment or an income". A word is a flag now and
        never refuses a column. wage is still refused, by the one measured
        fact the key columns carry: 149 of its 150 values have a
        fractional part. The test still asks that the refusal is kept
        with its reason."""
        self.session.dispatch("measure_key", {"dataset": "persons_jan.dta",
                                              "columns": ["wage"]})
        self.assertEqual([{"dataset": "persons_jan.dta", "column": "wage",
                           "reason": "the values say 149 of its values have "
                                     "a fractional part, so it measures a "
                                     "quantity and does not hold codes, and "
                                     "a decimal key does not merge safely "
                                     "in Stata"}],
                         self.session.refusals)


class TestTheCaps(unittest.TestCase):
    """Four bounds, because an agent that cannot finish must not be able
    to spend without end."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.survey = fixtures.build(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_measurement_cap_holds(self):
        session = session_for(fixtures.stata_dir(self.survey),
                              max_measurements=4)
        runner = fakes.NeverStops(session, "persons_jan.dta", ["hhid"])
        result = key_agent.run_key_agent(session, runner, "TST",
                                         max_requests=100)
        self.assertEqual(4, result["measurements"])
        self.assertEqual(4, session.measurement_count)
        self.assertTrue(any("measurement cap" in answer
                            for answer in runner.answers))

    def test_the_request_cap_ends_the_session(self):
        session = session_for(fixtures.stata_dir(self.survey))
        runner = fakes.NeverStops(session, "persons_jan.dta", ["hhid"])
        result = key_agent.run_key_agent(session, runner, "TST",
                                         max_requests=5)
        self.assertIn("request cap", result["stop_reason"])
        self.assertEqual("incomplete", result["status"])

    def test_the_deadline_ends_the_session(self):
        clock = Clock()
        session = session_for(fixtures.stata_dir(self.survey),
                              deadline_seconds=10, clock=clock)

        class Slow(fakes.SaysNothing):
            def run_turn(inner, text):
                clock.now += 11
                return super().run_turn(text)

        result = key_agent.run_key_agent(session, Slow(), "TST")
        self.assertIn("time limit", result["stop_reason"])

    def test_the_turn_cap_holds(self):
        session = session_for(fixtures.stata_dir(self.survey))
        result = key_agent.run_key_agent(session, fakes.SaysNothing(), "TST",
                                         max_turns=1)
        self.assertIn("turn cap", result["stop_reason"])
        self.assertEqual(1, result["turns"])

    def test_an_agent_that_stops_working_ends_the_session(self):
        session = session_for(fixtures.stata_dir(self.survey))
        runner = fakes.SaysNothing()
        result = key_agent.run_key_agent(session, runner, "TST")
        self.assertIn("stopped measuring", result["stop_reason"])
        self.assertEqual(key_agent.MAX_IDLE_TURNS, len(runner.turns))

    def test_a_failed_model_call_is_one_row_and_never_a_crash(self):
        session = session_for(fixtures.stata_dir(self.survey))
        result = key_agent.run_key_agent(session, fakes.Boom(), "TST")
        self.assertEqual("failed", result["status"])
        self.assertIn("the gateway said no", result["errors"][0])
        self.assertEqual(4, len(result["datasets"]))
        # The model never answered, so no dataset has a universe, and no
        # rule filled one in.
        self.assertEqual({"no_universe_from_model"},
                         {r["status"] for r in result["datasets"]})

    def test_the_shares_come_from_the_numbers_angelo_named(self):
        """CHANGED (2026-09-19, a budget for each dataset). The test held
        the survey caps 40, 120 and 600. The owner asked that each
        dataset get its own share, so one hard dataset cannot starve the
        others, and that the survey cap be the share times the number of
        datasets. His caps were for a survey of about five datasets, so
        a share is a fifth of them, with two requests more for the join.
        The test now holds the shares and the survey caps they give."""
        self.assertEqual(10, key_agent.REQUESTS_PER_DATASET)
        self.assertEqual(24, key_agent.MEASUREMENTS_PER_DATASET)
        self.assertEqual(120, key_agent.SECONDS_PER_DATASET)
        self.assertEqual(3, key_agent.TURNS_PER_DATASET)
        caps = key_agent.survey_caps(5)
        self.assertEqual(120, caps["max_measurements"])
        self.assertEqual(600, caps["deadline_seconds"])
        self.assertEqual(50, caps["max_requests"])
        nine = key_agent.survey_caps(9)
        self.assertEqual(9 * 10, nine["max_requests"])
        self.assertEqual(9 * 24, nine["max_measurements"])
        self.assertEqual(9 * 120, nine["deadline_seconds"])
        # The worst case: each dataset's share plus one turn of tool
        # rounds, and one extra turn for each of the 8 U datasets.
        self.assertEqual(9 * (10 + 24) + 8 * 24, nine["worst_case_sends"])

    def test_the_rounds_per_turn_matches_the_chat_loop(self):
        """The consent box states the request cap plus one turn of tool
        rounds. A drift here would understate what a person approves."""
        sys.path.insert(0, str(HERE.parents[1] / "readiness"))
        import readiness_chat  # noqa: PLC0415

        self.assertEqual(readiness_chat.MAX_TOOL_ROUNDS,
                         key_agent.MAX_TOOL_ROUNDS_PER_TURN)


class TestTheBoundary(unittest.TestCase):
    """No data value may reach a model, in the prompt or in an answer."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.survey = fixtures.build(Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_no_sentinel_reaches_the_opening_prompt(self):
        session = session_for(fixtures.stata_dir(self.survey))
        text = key_agent.opening_prompt(session, "ASM_2026_LFS")
        # The guard is worth nothing if the prompt left the columns out
        # whose data hold the sentinels.
        self.assertIn("contact | Contact note", text)
        self.assertIn("wage | Monthly wage", text)
        self.assertIn("hh_note | Address note", text)
        text = key_agent.opening_prompt(session, "ASM_2026_LFS")
        self.assertNotIn(fixtures.SENTINEL_TEXT, text)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), text)

    def test_no_sentinel_reaches_a_tool_answer(self):
        session = session_for(fixtures.stata_dir(self.survey))
        answers = [
            session.dispatch("submit_universe", {
                "dataset": "persons_jan.dta",
                "variables": fakes.careful_universe(session,
                                                    "persons_jan.dta")}),
            session.dispatch("submit_universe", {
                "dataset": "hh.dta",
                "variables": fakes.careful_universe(session, "hh.dta")}),
            session.dispatch("measure_key", {"dataset": "persons_jan.dta",
                                             "columns": ["hhid", "pid"]}),
            session.dispatch("compare_columns", {"file_a": "persons_jan.dta",
                                                 "file_b": "hh.dta",
                                                 "column": "hhid"}),
            session.dispatch("submit_key", {"dataset": "persons_jan.dta",
                                            "columns": ["hhid", "pid"],
                                            "level": "person"}),
        ]
        for answer in answers:
            self.assertNotIn(fixtures.SENTINEL_TEXT, answer)
            self.assertNotIn(str(fixtures.SENTINEL_NUMBER), answer)

    def test_the_prompt_shows_every_variable_and_no_role(self):
        """CHANGED. At 1b1a186 the prompt listed only the columns the
        allow list let through, each with the role the list read
        ("hhid [household]"), and it hid a refused column behind a count.
        The owner asked that the model read every variable and choose the
        universe itself. So the prompt now shows every variable with its
        metadata, the vetoed ones marked, and no role at all.

        CHANGED (2026-09-18, flags). The mark on empstat was "never in the
        primary key: ...". A word is a flag now, so the mark reads "flag:
        ..." with the same reason."""
        session = session_for(fixtures.stata_dir(self.survey))
        text = key_agent.opening_prompt(session, "ASM_2026_LFS")
        self.assertIn("hhid | Household identifier | double | whole numbers "
                      "| 60 distinct | 0 missing", text)
        self.assertIn("empstat | Employment status", text)
        self.assertIn("categories: 1 = Employed; 2 = Unemployed; "
                      "3 = Out of labor force", text)
        self.assertIn("flag: the name says it is the employment of the "
                      "person", text)
        for tag in ("[household]", "[person line]", "[period]",
                    "candidate key columns", "refused as key columns"):
            self.assertNotIn(tag, text)

    def test_the_mount_carries_no_tool_that_waits_for_a_keyboard(self):
        """The session is headless. A gated tool would hang the step."""
        sys.path.insert(0, str(HERE.parents[1] / "readiness"))
        import readiness_chat  # noqa: PLC0415

        readiness_chat.assert_no_gated_tools(key_agent.TOOL_SCHEMAS)

    def test_the_agent_has_exactly_six_tools(self):
        """CHANGED. The list was measure_key, explain_duplicates,
        compare_columns and submit_key. The owner asked that the model
        choose the candidate universe, so submit_universe comes first.

        CHANGED (2026-09-19). The owner asked that the key agent decide
        each merge, so submit_join comes last: the list had five tools
        and has six. The test still holds the whole list exactly."""
        self.assertEqual(["submit_universe", "measure_key",
                          "explain_duplicates", "compare_columns",
                          "submit_key", "submit_join"],
                         [t["name"] for t in key_agent.TOOL_SCHEMAS])

    def test_an_unknown_tool_is_answered_and_never_raises(self):
        session = session_for(fixtures.stata_dir(self.survey))
        self.assertIn("unknown tool", session.dispatch("read_file", {}))


class TestExplainDuplicatesInTheAgent(unittest.TestCase):
    """The key agent can look into the duplicates a key leaves, under the
    same rule and the same cap as measure_key."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        survey = fixtures.build_explained(Path(cls._tmp.name))
        cls.stata = survey / "EXP_2026_LFS_V01_M" / "Data" / "Stata"

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_prompt_says_to_call_it_before_guessing(self):
        self.assertIn("call explain_duplicates", key_agent.SYSTEM)
        self.assertIn("before you guess the next column", key_agent.SYSTEM)

    def test_the_agent_reads_the_answer(self):
        session = with_universe(session_for(self.stata))
        answer = json.loads(session.dispatch(
            "explain_duplicates", {"dataset": "roster.dta",
                                   "key": ["psu", "hhno"]}))
        self.assertEqual(80, answer["duplicates"])
        self.assertEqual("line",
                         answer["columns_that_would_split_them"][0]["column"])

    def test_each_call_counts_against_the_measurement_cap(self):
        session = with_universe(session_for(self.stata, max_measurements=2))
        call = {"dataset": "roster.dta", "key": ["psu", "hhno"]}
        first = json.loads(session.dispatch("explain_duplicates", call))
        self.assertEqual(1, first["measurements_left"])
        json.loads(session.dispatch("explain_duplicates", call))
        third = session.dispatch("explain_duplicates", call)
        self.assertIn("measurement cap of 2 is reached", third)
        self.assertEqual(2, session.measurement_count)
        # measure_key shares the same cap.
        self.assertIn("measurement cap", session.dispatch(
            "measure_key", {"dataset": "roster.dta", "columns": ["psu"]}))

    def test_a_refused_column_is_refused_with_the_same_refusal(self):
        session = with_universe(session_for(self.stata))
        answer = session.dispatch("explain_duplicates",
                                  {"dataset": "roster.dta",
                                   "key": ["psu", "age"]})
        self.assertIn("age is refused as a key column of roster.dta", answer)
        self.assertIn("A key column must be a sampling or an identification "
                      "variable", answer)
        self.assertNotIn('"duplicates"', answer)
        self.assertEqual(0, session.measurement_count)
        self.assertEqual(answer, session.dispatch(
            "measure_key", {"dataset": "roster.dta",
                            "columns": ["psu", "age"]}))

    def test_no_sentinel_reaches_the_answer(self):
        session = with_universe(session_for(self.stata))
        answers = [session.dispatch(
            "explain_duplicates", {"dataset": "roster.dta", "key": key})
            for key in (["psu"], ["psu", "hhno"], ["psu", "hhno", "line"])]
        # Every answer is a real measurement, not a refusal.
        for answer in answers:
            self.assertIn('"exact_copies"', answer)
        text = "".join(answers)
        self.assertNotIn(fixtures.SENTINEL_TEXT, text)
        self.assertNotIn(str(fixtures.SENTINEL_NUMBER), text)

    def test_the_submitted_record_says_why_the_duplicates_are_there(self):
        """The plan's note reads this field. It is the code's own
        measurement, so it costs the agent no measurement."""
        session = with_universe(session_for(self.stata))
        session.dispatch("submit_key", {"dataset": "roster.dta",
                                        "columns": ["psu", "hhno", "line"],
                                        "level": "person"})
        record = session.submissions["roster.dta"]
        self.assertEqual(40, record["duplicates"])
        self.assertEqual({"exact_copies": 36, "missing_key_collisions": 4,
                          "missing_key_collisions_by_column": {"hhno": 4},
                          "other_collisions": 0},
                         record["duplicates_explained"])
        self.assertEqual(0, session.measurement_count)

    def test_a_unique_key_carries_no_explanation(self):
        survey = fixtures.build(Path(self._tmp.name) / "plain")
        session = with_universe(session_for(fixtures.stata_dir(survey)))
        session.dispatch("submit_key", {"dataset": "hh.dta",
                                        "columns": ["hhid"],
                                        "level": "household"})
        self.assertEqual({}, session.submissions["hh.dta"][
            "duplicates_explained"])


if __name__ == "__main__":
    unittest.main()
