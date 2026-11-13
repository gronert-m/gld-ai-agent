"""Tier 1 in one run (issue 43): four JOB and WAGE variables join tier 1,
and the tier 1 fill is two sessions in the same run with no stop.

Added (2026-10-21, tier 1 in one run). Owner, 2026-10-20: "for tier 1 can
we add whours empstat ocusec and wage_no_compen?", then "Yes also unit
wage", and "i dont want to approv elstatus, i want it in one run.. all of
them, create different agents, just separate it idk but split the processes
but not necessarily it stops then i approve then run again". The scripted
model uses the real payload builder, find, fill, checks and cards of an
invented four-person survey. No test makes a paid call or a network call.
"""
import json
from pathlib import Path
import sys
from unittest import mock

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
               HERE.parents[1] / "readiness" / "tests"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import proposal_transport  # noqa: E402
import run_common  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
from test_approved_columns import JobRunCase, job_copy  # noqa: E402
from test_schema_catalog import unresolved  # noqa: E402
import test_tier_workflow as workflow  # noqa: E402

NEW = ("ocusec", "whours", "wage_no_compen", "unitwage")


def briefed(script, kind="section_find_task"):
    """The variables of the brief of each find session, in session order."""
    return [[entry["variable"] for entry in item["opening"]["section_brief"]]
            for item in script.sessions if item.get("kind") == kind]


def tasks(script):
    """The variables of the tasks of each fill session, in session order."""
    return [[task["variable"] for task in item["opening"]["tasks"]["variables"]]
            for item in script.sessions if item.get("kind") == "section_fill_task"]


class TierRunCase(JobRunCase):
    """The fixture of test_tier_workflow, with a source column and a
    proposal for each of the four new tier 1 variables."""

    @staticmethod
    def with_new(script):
        script.find_columns["ocusec"] = ["q_work"]
        script.proposals["ocusec"] = lambda _opening: job_copy(
            "ocusec", "q_work", scope_lstatus=True)
        for name in ("wage_no_compen", "unitwage"):
            script.find_columns[name] = ["hours"]
            script.proposals[name] = lambda _opening, name=name: unresolved(name)
        return script

    def tier_script(self):
        return self.with_new(workflow.TierWorkflowTests.tier_script(self))

    def section_script(self):
        return self.with_new(self.script())

    def run_selected(self, script, section, decisions, *, prerequisites=True):
        return workflow.TierWorkflowTests.run_selected(
            self, script, section, decisions, prerequisites=prerequisites)


class TheFourVariablesTests(TierRunCase):
    def test_the_four_variables_are_tier_1_variables_with_their_parents(self):
        names = set(schema_catalog.TIER1_VARIABLES)
        self.assertTrue(set(NEW) <= names)
        for name in NEW:
            with self.subTest(variable=name):
                self.assertTrue(set(schema_catalog.NEEDS[name]) <= names)
        # The other direction: the JOB and WAGE agents keep their variables,
        # and a JOB variable that the owner did not name stays out.
        self.assertIn("whours", schema_catalog.agent_variables("JOB"))
        self.assertEqual(("wage_no_compen", "unitwage"),
                         schema_catalog.agent_variables("WAGE"))
        for name in ("contract", "firmsize_l", "firmsize_u", "nlfreason"):
            self.assertNotIn(name, names)

    def test_the_tier_1_find_and_fill_cover_the_four_variables(self):
        script = self.tier_script()
        code, lines = self.run_selected(script, "TIER1", {
            name: "a" for name in ("age", "minlaborage", "lstatus", "icls_v")})
        self.assertEqual(0, code, "\n".join(lines))
        finds = briefed(script)
        self.assertEqual(1, len(finds))
        for name in NEW:
            with self.subTest(variable=name):
                self.assertIn(name, finds[0])
                self.assertTrue(any(name in fill for fill in tasks(script)))
        self.assertNotIn("firmsize_l", finds[0])
        self.assertEqual(["TIER1"], sorted(set(script.sections("section_fill_task"))))
        cards = rf.shown_cards(lines)
        for name in NEW:
            with self.subTest(card=name):
                self.assertLess(cards.index("lstatus"), cards.index(name))
        self.assertLess(cards.index("wage_no_compen"), cards.index("unitwage"))

    def test_a_wage_run_keeps_its_own_find_and_fill(self):
        script = self.section_script()
        code, lines = self.run_selected(script, "WAGE", {
            name: "a" for name in ("age", "minlaborage", "lstatus", "icls_v")})
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["DEM", "LS", "WAGE"], script.sections("section_fill_task"))
        self.assertEqual(["wage_no_compen", "unitwage"], tasks(script)[-1])
        self.assertNotIn("TIER1", script.sections("section_find_task"))
        self.assertEqual(["wage_no_compen", "unitwage"], briefed(script)[-1])
        cards = rf.shown_cards(lines)
        self.assertLess(cards.index("lstatus"), cards.index("wage_no_compen"))
        self.assertNotIn("empstat", cards)
        replay = section_run.RunState()
        section_run.replay_saved(self.survey, state=replay)
        self.assertIn("lstatus", replay.approved)


FIRST, SECOND = schema_catalog.TIER1_FILLS
APPROVE = ("age", "minlaborage", "lstatus", "icls_v", "empstat")


def fills(script):
    """The scripted sessions of the fills, in session order."""
    return [item for item in script.sessions if item.get("kind") == "section_fill_task"]


class TheTwoFillsTests(TierRunCase):
    def run_logged(self, script):
        """A tier 1 run that records, for each question to the person, how
        many fill sessions had started, and the fill sessions that
        SectionFillSession built with their batch_proposals."""
        lines, asked, built = [], [], []
        questions: dict[str, int] = {}

        def ask(prompt):
            asked.append(len(fills(script)))
            cards = rf.shown_cards(lines)
            variable = cards[-1] if cards else ""
            questions[variable] = questions.get(variable, 0) + 1
            answer = "a" if variable in APPROVE else "k"
            if questions[variable] > 3:
                answer = None
            lines.append(prompt + (answer or ""))
            return answer

        original = section_session.SectionFillSession.__init__
        step = run_common._LiveLine.step
        self.steps = []

        def spy(session, *args, **kwargs):
            built.append((list(kwargs["variables"]),
                          json.loads(json.dumps(kwargs.get("batch_proposals") or {}))))
            return original(session, *args, **kwargs)

        def stepped(live, name, action):
            self.steps.append(name)
            return step(live, name, action)

        with mock.patch.object(section_session.SectionFillSession, "__init__", spy), \
                mock.patch.object(run_common._LiveLine, "step", stepped):
            code = section_run.run(self.survey, section="TIER1", say=lines.append,
                                   ask=ask, runner_factory=script.factory,
                                   with_prerequisites=True)
        return code, lines, asked, built

    def test_tier_1_makes_one_find_and_two_fills_in_order(self):
        script = self.tier_script()
        code, lines, _asked, _built = self.run_logged(script)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["section_find_task", "section_fill_task",
                          "section_fill_task"], script.kinds())
        first, second = tasks(script)
        self.assertTrue(set(first) <= set(FIRST), first)
        self.assertIn("lstatus", first)
        self.assertIn("icls_v", first)
        self.assertTrue(set(second) <= set(SECOND), second)
        for name in ("empstat", *NEW):
            with self.subTest(variable=name):
                self.assertIn(name, second)
                self.assertNotIn(name, first)
        # Each fill gets the find entries of its own variables only.
        for item, names in zip(fills(script), (first, second)):
            self.assertEqual(set(names), set(item["opening"]["evidence"]["shortlist"]))
        # The cards still come at the end, in catalog order, lstatus first.
        cards = rf.shown_cards(lines)
        for name in ("empstat", *NEW):
            self.assertLess(cards.index("lstatus"), cards.index(name))
        # The live line names each fill, and each fill has its end line.
        self.assertEqual(["fill 1 of 2", "fill 2 of 2"],
                         [name for name in self.steps if name.startswith("fill")])
        self.assertEqual(2, sum("TIER1 proposals received" in line for line in lines))

    def test_the_first_request_of_fill_2_holds_no_message_of_fill_1(self):
        script = self.tier_script()
        code, lines, _asked, _built = self.run_logged(script)
        self.assertEqual(0, code, "\n".join(lines))
        one, two = fills(script)
        # A new runner, so a new conversation: its first message is a fresh
        # opening, and it got no message of fill 1.
        self.assertIsNot(one, two)
        self.assertEqual("section_fill_task", two["openings"][0]["message_type"])
        self.assertEqual(1, len(two["openings"]))
        opening = json.dumps(two["openings"][0])
        for reply in one["replies"]:
            self.assertNotIn(json.dumps(reply), opening)
        for name in tasks(script)[0]:
            self.assertNotIn(name, [task["variable"] for task in
                                    two["openings"][0]["tasks"]["variables"]])
            self.assertNotIn(name, two["openings"][0]["evidence"]["shortlist"])
        # The column index of the assembled dataset goes with lstatus, so
        # fill 1 has it and fill 2 does not.
        self.assertIn("column_index", one["openings"][0]["evidence"])
        self.assertNotIn("column_index", two["openings"][0]["evidence"])
        # The prompt cache key of the two fills stays gld-<survey>-TIER1.
        self.assertEqual(one["cache_key"], two["cache_key"])
        self.assertTrue(one["cache_key"].startswith("gld-"))
        self.assertTrue(one["cache_key"].endswith("-TIER1"))

    def test_fill_2_gets_the_lstatus_draft_in_its_graph(self):
        script = self.tier_script()
        code, lines, _asked, built = self.run_logged(script)
        self.assertEqual(0, code, "\n".join(lines))
        (names_one, graph_one), (names_two, graph_two) = built[:2]
        self.assertIn("lstatus", names_one)
        self.assertIn("empstat", names_two)
        # The first fill of a first run has no saved draft. The second fill
        # gets the accepted drafts of the first fill, lstatus included.
        self.assertEqual({}, graph_one)
        self.assertIn("lstatus", graph_two)
        self.assertTrue(set(graph_two) <= set(names_one))
        saved = [json.loads(path.read_text()) for path in sorted(
            (self.work / "variables" / "lstatus" / "attempts").glob("*/proposal.json"))]
        self.assertIn(graph_two["lstatus"], saved)
        # The empstat draft of fill 2 cites the lstatus draft with no pin.
        proposal = json.loads((self.attempt("empstat") / "proposal.json").read_text())
        self.assertEqual(proposal_transport.DRAFT_DEPENDENCY_REVISION,
                         proposal["dependency_revisions"]["lstatus"])
        # The approved lstatus then feeds the approved empstat in the same run.
        replay = section_run.RunState()
        section_run.replay_saved(self.survey, state=replay)
        self.assertEqual([None, 3, 1, 3], replay.approved.column("lstatus"))
        self.assertEqual([None, None, 1, None], replay.approved.column("empstat"))

    def test_no_question_comes_between_the_two_fills(self):
        script = self.tier_script()
        code, lines, asked, _built = self.run_logged(script)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(2, len(fills(script)))
        # No question while only fill 1 had started. The cards ask after
        # both fills.
        self.assertNotIn(1, asked)
        self.assertIn(2, asked)
        self.assertEqual(sorted(asked), asked)

    def test_a_rerun_after_a_stop_in_fill_2_repeats_fill_2_only(self):
        script = self.tier_script()
        original = script.fill
        stop = {"on": True}

        def fill(opening):
            names = [task["variable"] for task in opening["tasks"]["variables"]]
            if stop["on"] and "empstat" in names:
                raise ConnectionError("invented connection error")
            return original(opening)

        script.fill = fill
        code, lines, _asked, _built = self.run_logged(script)
        self.assertNotEqual(0, code, "\n".join(lines))
        self.assertEqual(["section_find_task", "section_fill_task",
                          "section_fill_task"], script.kinds())
        stop["on"] = False
        rerun = self.tier_script()
        code, lines, _asked, built = self.run_logged(rerun)
        self.assertEqual(0, code, "\n".join(lines))
        # The saved find and the fill 1 drafts stay. Only fill 2 runs again,
        # and it gets the lstatus draft of the first run.
        self.assertEqual(["section_fill_task"], rerun.kinds())
        self.assertTrue(set(tasks(rerun)[0]) <= set(SECOND))
        self.assertIn("lstatus", built[0][1])

    def test_a_job_run_keeps_one_fill(self):
        script = self.section_script()
        step, steps = run_common._LiveLine.step, []

        def stepped(live, name, action):
            steps.append(name)
            return step(live, name, action)

        with mock.patch.object(run_common._LiveLine, "step", stepped):
            code, lines = self.run_selected(script, "JOB", {
                name: "a" for name in ("age", "minlaborage", "lstatus", "icls_v",
                                        "whours")})
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(["DEM", "LS", "JOB"], script.sections("section_fill_task"))
        self.assertEqual(["fill", "fill", "fill"],
                         [name for name in steps if name.startswith("fill")])
        job = tasks(script)[-1]
        for name in ("ocusec", "whours", "firmsize_l", "firmsize_u"):
            self.assertIn(name, job)
        self.assertNotIn("TIER1", script.sections("section_fill_task"))


class TheGroupsAndCountsTests(rf.unittest.TestCase):
    def test_the_two_fills_cover_tier_1_once_and_lstatus_ends_fill_1(self):
        self.assertEqual(2, len(schema_catalog.TIER1_FILLS))
        self.assertEqual(set(schema_catalog.TIER1_VARIABLES), set(FIRST) | set(SECOND))
        self.assertFalse(set(FIRST) & set(SECOND))
        self.assertEqual(("lstatus", "icls_v"), FIRST[-2:])
        # Every variable of fill 2 needs lstatus, directly or through its
        # partner (the versions need their detailed code).
        for name in SECOND:
            with self.subTest(variable=name):
                parents = set(schema_catalog.NEEDS.get(name, ()))
                self.assertTrue("lstatus" in parents or parents & set(SECOND))
        # The other direction: each other agent keeps one fill group.
        for agent in schema_catalog.AGENTS:
            with self.subTest(agent=agent.code):
                self.assertEqual((agent.variables,),
                                 schema_catalog.fill_groups(agent.code))

    def test_the_counts_take_two_tier_1_fills(self):
        tier = schema_catalog.TIER1_AGENT
        find = session_limits.find_requests("TIER1")
        # CHANGED (2026-10-28, second look): each tier 1 fill also counts the
        # user lens (2) and one second look of 20 (after_fill_requests), so
        # ``fill`` is the fill and what comes after it: 20 + 2 + 20 = 42. It
        # was fill_requests alone (20). The totals were 240, 240 and 40, the
        # whole run 300 and the JOB agent 20 + 20. Each new value comes from
        # the same formula. Owner, 2026-10-28: "Yes, good Lets try to do
        # everything".
        fill = session_limits.fill_requests("TIER1") + session_limits.after_fill_requests(
            "TIER1")
        self.assertEqual(284, find + 2 * fill)
        self.assertEqual(284, session_limits.max_requests([tier]))
        self.assertEqual(84, session_limits.requests_left([tier], {}, {"TIER1"}))
        # A rerun with only fill 2 open counts one fill, and with only fill 1
        # open one fill too.
        self.assertEqual(fill, session_limits.requests_left(
            [tier], {"TIER1": FIRST}, {"TIER1"}))
        self.assertEqual(fill, session_limits.requests_left(
            [tier], {"TIER1": SECOND}, {"TIER1"}))
        self.assertEqual(find + fill, session_limits.requests_left(
            [tier], {"TIER1": FIRST}, ()))
        # The whole run and a JOB agent take the user lens and the second
        # look after their fill too.
        # CHANGED (2026-11-12, section 10): 460. It was 418. The agent
        # Secondary activity adds a find (20), a fill (10), the user lens (2)
        # and a second look (10).
        self.assertEqual(460, session_limits.max_requests())
        job = schema_catalog.agent_for("JOB")
        self.assertEqual(20 + 20 + 2 + 20, session_limits.max_requests([job]))


class TheFillPromptTests(rf.unittest.TestCase):
    def test_the_fill_prompt_names_the_drafts_of_the_first_fill(self):
        text = section_session.FILL_PROMPT.read_text(encoding="utf-8")
        words = " ".join(section_session.prompt_for_section(
            text, "TIER1", list(SECOND)).split())
        self.assertIn("A Tier 1 run has two fills, one after the other. In the "
                      "second fill, a listed variable with no task in this "
                      "conversation has its draft from the first fill, for "
                      "example `lstatus`.", words)


class TheSavedPayloadTests(rf.RunCase):
    """A Tier 1 payload saved before the change holds 19 variables. The scan
    calls it stale, so the start check asks before a rebuild."""

    OLD = tuple(name for name in schema_catalog.TIER1_VARIABLES if name not in NEW)

    def test_a_saved_payload_of_19_variables_is_stale(self):
        import payload_builder  # noqa: PLC0415
        import resume_scan  # noqa: PLC0415

        self.assertEqual(19, len(self.OLD))
        payload_builder.build_and_persist_payload(
            self.survey, section="TIER1", assigned_variables=self.OLD)
        state = resume_scan.payload_status(
            self.survey, "TIER1", variables=section_run.payload_variables("TIER1"))
        self.assertEqual("stale", state.state)
        self.assertEqual(resume_scan.VARIABLES_CHANGED, state.detail)
        # The other direction: the same payload is current for its own list.
        same = resume_scan.payload_status(self.survey, "TIER1", variables=self.OLD)
        self.assertEqual("current", same.state)


if __name__ == "__main__":
    rf.unittest.main()
