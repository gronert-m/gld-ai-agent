"""The resume prompt and the replay lines (B4a item 1).

Added (2026-10-01, B4a item 1). Owner, 2026-10-01: "The idea is that after
harmonization, there should be a check if previous runs have been done to
see where it is left off... then it should ask: continue where you left off
at [variable]. If no previous run, no need to mention anything..." The
spec: "With a saved run, the plan page lists what the run reuses for free,
per agent (decided cards, saved finds), and asks: "Continue where you left
off at <variable>?" With no saved run, it says nothing. The replay lines say
"replaying, free"."

The fixtures are the whole-run fixture of run_fixtures and the GEO fixture
of test_section_run. Every name, value and label is invented. No model call
and no network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import harmonize  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import resume_scan  # noqa: E402
import run_fixtures as rf  # noqa: E402
import run_start  # noqa: E402
import section_run  # noqa: E402
import survey_run  # noqa: E402
import test_payload_rebuild as rebuild  # noqa: E402
import test_section_run as geo_run  # noqa: E402

SURVEY = "TST_2024_LFS"
RESUME = ("Continue where you left off at {variable}? Type yes to continue the "
          f"run for {SURVEY}; any other response spawns an agent. ")
REPLAY = ("Type yes to replay saved cards for free, show the summary and "
          f"finalize the do-file for {SURVEY}; any other response spawns an agent. ")


class ThePageTests(rebuild.PausedRunCase):
    """5.3 tests 1 to 6 and 8: the page of the whole run."""

    def page(self, *answers, script=None):
        """The page and its prompt; the end of input after the answers."""
        return self.front_door(*answers, script=script)

    def test_a_paused_run_lists_the_saved_work_and_names_the_card(self) -> None:
        self.first_run()
        code, lines, _held = self.page()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        stripped = [line.strip() for line in lines]
        self.assertIn("-- the saved run", text)
        self.assertIn(plan_page.REUSE_LEAD, stripped)
        self.assertIn("SUR   14 decided cards, a saved find", stripped)
        # CHANGED (2026-10-04, build D2a): DEM has 6 cards, with hsize after
        # age. It had 5. Owner, 2026-10-04: "1 2 6 7".
        self.assertIn("DEM   6 decided cards, a saved find", stripped)
        self.assertIn("GEO   0 decided cards, a saved find", stripped)
        # CHANGED (2026-10-26, cards at the end): the first run made the
        # finds and the fills of all 9 agents before its first card, so each
        # later agent has a row with its saved find, and every open card
        # holds its saved fill, so the run makes no request. The assertion
        # was the line "No saved work for EDU, LS, JOB, IND, OCC and WAGE."
        # Owner, 2026-10-26: "all the variable cards would just happen in
        # the end".
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        for code in ("EDU", "LS", "JOB", "IND", "OCC", "WAGE", "SEC"):
            self.assertIn(f"{code:<5} 0 decided cards, a saved find", stripped)
        self.assertNotIn("No saved work", text)
        self.assertIn(plan_page.NO_REQUEST_LEFT, stripped)
        self.assertIn(RESUME.format(variable="subnatid1"), text)
        self.assertNotIn(plan_page.ALL_DECIDED, text)
        # The old line is gone, and the page of the plan does not show.
        self.assertNotIn(plan_page.SAVED_RUN_LINE, text)
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertNotIn("run 10 agents in order", text)

    def test_with_no_saved_run_the_page_says_nothing(self) -> None:
        code, lines, _held = self.page()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertNotIn("the saved run", text)
        self.assertNotIn("Continue where you left off", text)
        self.assertNotIn("No saved work", text)
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("run 10 agents in order", text)
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("Type yes to run the 10 agents in order", text)

    def test_a_stale_agent_reuses_nothing_and_names_the_cause(self) -> None:
        # CHANGED (2026-10-17, later list): a yes at the resume question
        # keeps the decided cards of a changed agent (resume_change, landed
        # 771b0126), so the page counts them with the cause. It said
        # "nothing: <cause>". The prompt names the variable of
        # resume_change.left_off, the one that the resume question names:
        # subnatid1. It named "harmonization", the first variable of SUR.
        # The maximum counts the kept cards as decided. The test name stays.
        import schema_catalog  # noqa: PLC0415
        import session_limits  # noqa: PLC0415

        self.first_run()
        rebuild.add_extra(self.survey)
        code, lines, _held = self.page()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        joined = " ".join(line.strip() for line in lines)
        for code_name, cards in (("SUR", 14), ("DEM", 6), ("GEO", 0)):
            with self.subTest(agent=code_name):
                self.assertIn(f"{code_name:<5} {cards} decided cards, kept after "
                              f"yes; {rebuild.NEW_EXTRA}", joined)
                self.assertNotIn(f"{code_name:<5} nothing:", joined)
        self.assertIn(RESUME.format(variable="subnatid1"), text)
        self.assertNotIn(RESUME.format(variable="harmonization"), text)
        agents = {agent.code: agent.variables for agent in schema_catalog.AGENTS}
        kept = session_limits.requests_left(
            schema_catalog.AGENTS, {"SUR": agents["SUR"], "DEM": agents["DEM"]}, ())
        before = session_limits.requests_left(schema_catalog.AGENTS, {}, ())
        self.assertLess(kept, before)
        self.assertIn(plan_page.REQUESTS_LEFT.format(count=kept), text)
        self.assertNotIn(plan_page.REQUESTS_LEFT.format(count=before), text)

    def test_every_variable_decided_asks_for_a_free_replay(self) -> None:
        ask, lines, held = self.answers(*rf.card_answers())
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=rf.RunScript().factory)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], held)
        code, lines, _held = self.page()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn(plan_page.ALL_DECIDED, [line.strip() for line in lines])
        self.assertIn(REPLAY, text)
        self.assertNotIn("Continue where you left off", text)
        # Saved cards replay for free, then the separate finalization flow runs.
        with mock.patch.object(harmonize, "finish_export", return_value=0) as finish:
            code, lines, _held = self.page("yes", "yes")
        finish.assert_called_once()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("0 requests", text)

    def test_a_scan_that_fails_gives_the_old_line_and_the_old_prompt(self) -> None:
        self.first_run()
        with mock.patch.object(resume_scan, "scan", side_effect=RuntimeError("x")):
            code, lines, _held = self.page()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn(plan_page.SAVED_RUN_LINE, text)
        # CHANGED (2026-11-12, section 10): 10 agents. It was 9. The owner
        # added the agent Secondary activity.
        self.assertIn("Type yes to run the 10 agents in order", text)
        self.assertNotIn("the saved run", text)
        self.assertNotIn("Continue where you left off", text)

    def test_the_resumed_page_imports_no_model_module(self) -> None:
        self.first_run()
        names = ("model_adapter", "openai", "wb_auth", "readiness_chat",
                 "section_session", "survey_run")
        held = {name: sys.modules.pop(name) for name in names
                if name in sys.modules}
        try:
            lines: list[str] = []
            code = harmonize.run(self.survey, gld_schema=plan_page.DEFAULT_SCHEMA,
                                 ask=lambda _prompt: None, say=lines.append,
                                 proposal_only=True, whole_run=True)
            self.assertEqual(0, code, "\n".join(lines))
            self.assertIn("-- the saved run", "\n".join(lines))
            for name in names:
                self.assertNotIn(name, sys.modules)
        finally:
            sys.modules.update(held)

    def test_yes_to_the_resume_prompt_continues_the_run(self) -> None:
        self.first_run()
        # "yes" to the resume prompt, "yes" to the questionnaire question;
        # the subnatid1 card then gets the end of input.
        code, lines, held = self.page("yes", "yes")
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertEqual([], held)
        self.assertIn(RESUME.format(variable="subnatid1") + "yes", lines)
        # CHANGED (2026-10-02, card titles): the card title is
        # rf.plain_title([...]), for example "Demography (DEM) 1/5 - age", and
        # was "GLD HARMONIZATION - TST_2024_LFS - <variable>". Owner,
        # 2026-10-02: "can we remove GLD HARMONIZATIOn GHA 2025 QLFS in every
        # variable?".
        self.assertIn(rf.plain_title(["subnatid1"]), text)
        self.assertNotIn(rf.plain_title(["age"]), text)
        # The other direction: another answer opens the planning agent, not
        # the run.
        with mock.patch.object(harmonize, "open_agent") as agent:
            code, lines, _held = self.page("no")
        self.assertEqual(0, code)
        agent.assert_called_once()


class TheReplayLineTests(unittest.TestCase):
    """5.3 test 7: the replay lines of a rerun (CHECKER K7). The fixture is
    the GEO fixture of test_section_run (its setUp)."""

    def setUp(self) -> None:
        geo_run.SectionRunTests.setUp(self)

    def plain_run(self, *answers, script=None, start=None) -> str:
        stream = fx.Capture(tty=False)
        screen = plan_page.Screen(stream=stream, plain=True,
                                  ask=fx.answering(stream, *answers),
                                  clock=lambda: fx.CLOCK)
        factory = geo_run.refuse if script is None else script.factory
        code = section_run.run(self.survey, section="GEO", screen=screen,
                               runner_factory=factory, start=start)
        text = stream.getvalue()
        self.assertEqual(0, code, text)
        return text

    def test_a_rerun_replays_for_free_and_a_first_run_does_not(self) -> None:
        first = self.plain_run("a", "a", script=geo_run.Script())
        self.assertNotIn("replaying, free", first)
        start = run_start.StartCheck(
            rebuild=frozenset(),
            scan=resume_scan.scan(self.survey, codes=("GEO",)))
        again = self.plain_run(start=start)
        self.assertIn("GEO, replaying, free, loading the saved payload", again)
        self.assertIn("GEO, replaying, free, subnatid1, approved card 1 of 2", again)
        self.assertIn("GEO, replaying, free, urban, approved card 2 of 2", again)
        self.assertNotIn("building the payload", again)
        # With no start check the approved-card lines still print, and the
        # payload line keeps its old words.
        direct = self.plain_run()
        self.assertIn("subnatid1, approved card 1 of 2", direct)
        self.assertNotIn("loading the saved payload", direct)
        self.assertIn("GEO, building the payload", direct)


if __name__ == "__main__":
    unittest.main()
