"""The retry question of a failed find at the start of a run (2026-10-03).

Added (2026-10-03, retry question). Owner, 2026-10-03, to the question
"should a run ask 'The DEM find failed. Run it again? (billable)' at the
start, so a failed find can be retried without --fresh?": "yes".

Since the hotfix (600b290), [s] runs no find, and the pre-pass fills the
find_failed cards only from a saved find. The start check now lists each
agent whose current find_failed cards wait for a decision and whose find
has no saved file (for LS: no saved extract), with the reason that its card
holds, one billable line, and "Type yes to run these finds again (Enter
skips): ". A yes runs each listed find once in the pre-pass (for LS, the
questionnaire read) and fills the cards. Enter, another answer and the end
of input run nothing. --section limits the list to its agent, and
--plan-only lists the agents and asks nothing.

The fixture is the invented survey of run_fixtures. A scripted runner
answers every session. Every name, value and label is invented. No model
call and no network call happen. Each rule is tested in both directions.

CHANGED (2026-10-27, from the comparison to the run): the retry asks no
question. The owner's answer of 2026-10-26: a failed find runs again with
no second question, because the one yes at the start of the run covers it.
The block shows the lead, one line per agent, the billable line and the
line run_start.retry_covered, and every listed find runs again. The tests
of the question and its answers now give no answer to the retry, and they
check that the prompt does not come and that the find runs.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools  # noqa: E402
import harmonize  # noqa: E402
import payload_builder  # noqa: E402
import plan_choices  # noqa: E402
import plan_page  # noqa: E402
import questionnaire_extract as qx  # noqa: E402
import resume_scan  # noqa: E402
import run_fixtures as rf  # noqa: E402
import run_start  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import survey_run  # noqa: E402
import test_payload_rebuild as rebuild  # noqa: E402

GEO = ("subnatid1", "urban")
# CHANGED (2026-10-05, option B): lstatus is in the normal LS fill, so a
# failed LS read gives find_failed cards to the three LS variables. LS was
# ("minlaborage", "icls_v"), because the lstatus session ran after the fill.
# The owner asked to "move lstatus onto the normal LS fill with the coming
# routes".
LS = ("minlaborage", "lstatus", "icls_v")
# The reason of the failed find of RunScript.find_fail: an empty find is
# refused once for its missing shortlist.
REASON = "1 submission in 1 request, the last with 1 error (required)"
GEO_LINE = f"  GEO: {REASON}"
# CHANGED (2026-10-20, find limit): the line names the find limit of 20
# (session_limits.find_requests). It named 10. Owner, 2026-10-20: "20* and
# tier 1 200".
ONE_FIND = "Billable: 1 find of at most 20 requests, then the fill of its cards."


class RetryCase(rf.RunCase):
    """The first run that fails a find, and the rerun through the start
    check of the command."""

    def first_run(self, section: str, *answers, fail: bool = True) -> rf.RunScript:
        """One agent with no start check (a direct call): a failed find (or
        for LS a failed read), then the cards, which wait with no answer."""
        script = rf.RunScript()
        if section == "LS":
            script.read_fail = fail
        elif fail:
            script.find_fail = {section}
        ask, lines, _held = self.answers(*answers)
        code = section_run.run(self.survey, section=section, say=lines.append,
                               ask=ask, runner_factory=script.factory)
        self.assertIn(code, (0, section_run.REVIEW_PENDING), "\n".join(lines))
        return script

    def start_answers(self) -> tuple[str, ...]:
        """The answers before the retry question: yes to the questionnaire
        question (two files), and no to the fetch question when it comes."""
        return ("yes", *(("no",) if benchmark_tools.needs_fetch(self.survey) else ()))

    def rerun(self, section: str | None, *answers, script: rf.RunScript | None = None):
        """The command after the page's yes: the start check, then the run of
        one agent (``section``) or of the whole survey (None)."""
        ask, lines, held = self.answers(*self.start_answers(), *answers)
        prompts: list[str] = []

        def asked(prompt):
            prompts.append(prompt)
            return ask(prompt)

        screen = plan_page.Screen(say=lines.append, ask=asked)
        confirmation = plan_choices.confirmed_dataset_confirmation(self.survey)
        factory = rf.refuse if script is None else script.factory
        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=factory):
            if section is None:
                code = harmonize.continue_with_run(self.survey, screen, confirmation)
            else:
                code = harmonize.continue_with_section(self.survey, screen,
                                                       confirmation, section=section)
        return code, lines, prompts, held

    def card(self, variable: str, section: str = "GEO") -> Path:
        payload = payload_builder.load_current_payload(self.survey, section=section)
        attempt = section_run.run_common._current_attempt(
            self.survey, payload, variable=variable)
        self.assertIsNotNone(attempt, variable)
        return attempt

    def origin(self, variable: str, section: str = "GEO") -> str | None:
        task = json.loads((self.card(variable, section) / "task.json").read_text())
        return task.get("origin")

    def save_a_find(self, section: str = "GEO") -> None:
        """A find that works, saved for the current payload."""
        good = rf.RunScript()
        payload = payload_builder.load_current_payload(self.survey, section=section)
        qx.find_or_load(self.survey, payload, section=section,
                        runner_factory=good.factory, say=lambda text: None)
        self.assertEqual(["section_find_task"], good.kinds())

    def failed(self, *codes: str):
        scan = resume_scan.scan(self.survey, codes=codes or schema_catalog.AGENT_CODES)
        return resume_scan.failed_finds(self.survey, scan)


# ---------------------------------------------------------------------------
# 1. the list of failed finds
# ---------------------------------------------------------------------------


class TheListTests(RetryCase):
    def test_a_failed_find_with_no_saved_find_is_listed_with_its_reason(self):
        self.first_run("GEO")
        self.assertEqual((resume_scan.FailedFind("GEO", REASON, GEO),),
                         self.failed("GEO"))
        self.assertEqual(f"GEO: {REASON}", self.failed("GEO")[0].line)

    def test_no_saved_run_and_a_valid_find_list_nothing(self):
        self.assertEqual((), self.failed())
        self.first_run("GEO", fail=False)
        self.assertEqual((), self.failed())

    def test_a_saved_find_is_left_to_the_refill(self):
        self.first_run("GEO")
        self.save_a_find()
        self.assertEqual((), self.failed("GEO"))

    def test_a_decided_card_is_not_listed(self):
        # [k] on the subnatid1 card only: urban still waits, so GEO is listed
        # with urban alone. [k] on both leaves nothing to list.
        # CHANGED (2026-10-27, check audit): the failed find of the first run
        # asks the retry question at once, and Enter ("") skips it, so the
        # first answer is "". The test gave "k" first. Owner, 2026-10-26:
        # "Stop being so anal".
        self.first_run("GEO", "", "k")
        self.assertEqual(("urban",), self.failed("GEO")[0].variables)
        self.rerun("GEO", "", "k")
        self.assertEqual((), self.failed("GEO"))

    def test_a_stale_payload_is_left_to_the_rebuild_question(self):
        self.first_run("GEO")
        rebuild.add_extra(self.survey)
        self.assertEqual("stale", resume_scan.scan(
            self.survey, codes=("GEO",)).agent("GEO").payloads[0].state)
        self.assertEqual((), self.failed("GEO"))

    def test_ls_is_listed_until_its_extract_is_saved(self):
        rf.approve_age(self)
        self.first_run("LS")
        found = self.failed("LS")
        self.assertEqual(("LS", LS), (found[0].code, found[0].variables))
        # The other direction: a saved extract of the current LS payload
        # refills the cards, so LS is not listed.
        # CHANGED (2026-10-05, option B): the extract belongs to the LS
        # payload. It belonged to the LAB payload, which the run no longer
        # builds.
        good = rf.RunScript()
        qx.read_or_load(self.survey,
                        payload_builder.load_current_payload(self.survey,
                                                             section="LS"),
                        runner_factory=good.factory, say=lambda text: None)
        self.assertEqual(["questionnaire_read_task"], good.kinds())
        self.assertEqual((), self.failed("LS"))

    def test_the_reason_of_a_card(self):
        self.assertEqual("the agent sent no submission in 1 request",
                         resume_scan.card_reason(
                             "The DEM find gave no valid result: the agent sent no "
                             "submission in 1 request.", "DEM"))
        # A card from before the hotfix holds no reason.
        self.assertEqual(resume_scan.NO_REASON, resume_scan.card_reason(
            "The DEM find gave no valid result.", "DEM"))
        self.assertEqual(resume_scan.NO_REASON, resume_scan.card_reason(
            "The GEO find gave no valid result: a reason.", "DEM"))
        self.assertEqual(resume_scan.NO_REASON, resume_scan.card_reason(None, "DEM"))


# ---------------------------------------------------------------------------
# 2. the question and its answers
# ---------------------------------------------------------------------------


class TheQuestionTests(RetryCase):
    def test_no_failed_find_asks_nothing(self):
        self.first_run("GEO", fail=False)
        code, lines, prompts, _held = self.rerun("GEO", "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertNotIn(run_start.RETRY_PROMPT, prompts)
        self.assertNotIn(resume_scan.RETRY_LEAD_ONE, "\n".join(lines))

    def test_a_failed_find_with_a_saved_find_asks_nothing(self):
        # The refill of the hotfix handles it: no question, the find loads
        # for free, and one paid fill gives the two cards.
        self.first_run("GEO")
        self.save_a_find()
        script = rf.RunScript()
        code, lines, prompts, _held = self.rerun("GEO", "a", "a", script=script)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertNotIn(run_start.RETRY_PROMPT, prompts)
        self.assertEqual(["section_fill_task"], script.kinds())
        self.assertIsNone(self.origin("subnatid1"))

    def test_a_failed_find_with_no_saved_find_runs_again_with_no_question(self):
        # CHANGED (2026-10-27, from the comparison to the run): this test was
        # test_a_failed_find_with_no_saved_find_asks. It asserted one retry
        # prompt and that Enter ran nothing. Now no prompt comes, the line of
        # retry_covered takes its place, and the find runs again.
        self.first_run("GEO")
        attempts = {name: self.card(name).name for name in GEO}
        script = rf.RunScript()
        code, lines, prompts, held = self.rerun("GEO", "a", "a", script=script)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(0, prompts.count(run_start.RETRY_PROMPT))
        # One block: the lead, one line per agent, the billable line, then
        # the line of the yes, in this order, after the benchmark question.
        lead = lines.index("flag  " + resume_scan.RETRY_LEAD_ONE)
        self.assertEqual(GEO_LINE, lines[lead + 1])
        self.assertEqual(ONE_FIND, lines[lead + 2])
        self.assertEqual(run_start.retry_covered(["GEO"]), lines[lead + 3])
        self.assertEqual("This find runs again now with no question. The yes at "
                         "the start of the run covers it.", lines[lead + 3])
        self.assertNotIn(run_start.RETRY_SKIPPED, text)
        self.assertLess(text.index(benchmark_tools.FETCH_PROMPT.strip()),
                        text.index(resume_scan.RETRY_LEAD_ONE))
        # The find ran again, so the cards are new cards.
        self.assertEqual(["section_find_task", "section_fill_task"], script.kinds())
        self.assertNotEqual({name: self.card(name).name for name in GEO}, attempts)

    def test_yes_runs_one_find_and_fills_the_cards(self):
        # CHANGED (2026-10-27, from the comparison to the run): no answer to
        # the retry; the first answer "yes" is gone. The assertions stay.
        self.first_run("GEO")
        script = rf.RunScript()
        code, lines, prompts, held = self.rerun("GEO", "a", "a", script=script)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertNotIn(run_start.RETRY_SKIPPED, text)
        # Exactly one find, then one fill for the two find_failed cards.
        self.assertEqual(["section_find_task", "section_fill_task"], script.kinds())
        fill = script.sessions[1]["opening"]
        self.assertEqual(list(GEO), sorted(
            task["variable"] for task in fill["tasks"]["variables"]))
        # The cards changed: model cards now, both approved, and the find is
        # saved.
        self.assertEqual([None, None], [self.origin(name) for name in GEO])
        self.assertIn("GEO: 2 approved", text)
        self.assertEqual((), self.failed("GEO"))

    def test_yes_with_a_find_that_fails_again_runs_one_find(self):
        # CHANGED (2026-10-27, from the comparison to the run): no answer to
        # the retry; the first answer "yes" is gone. The assertions stay.
        self.first_run("GEO")
        before = {name: self.card(name).name for name in GEO}
        script = rf.RunScript()
        script.find_fail = {"GEO"}
        code, lines, _prompts, _held = self.rerun("GEO", "k", "k", script=script)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["section_find_task"], script.kinds())
        self.assertEqual(1, text.count("The GEO find gave no valid result. Its "
                                       "variables get unresolved cards."))
        # New find_failed cards with the reason of the new find.
        for name in GEO:
            self.assertEqual("find_failed", self.origin(name))
            self.assertNotEqual(before[name], self.card(name).name)

    def test_no_answer_is_needed_and_a_no_goes_to_the_card(self):
        # CHANGED (2026-10-27, from the comparison to the run): this test was
        # test_no_runs_nothing. It asserted that "no" at the retry question
        # ran nothing and kept the cards of the first run. Now no question
        # comes: the find runs again, and a "no" goes to the first card,
        # which asks again for one of its keys.
        self.first_run("GEO")
        before = {name: self.card(name).name for name in GEO}
        script = rf.RunScript()
        script.find_fail = {"GEO"}
        code, lines, prompts, held = self.rerun("GEO", "no", "k", "k", script=script)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertNotIn(run_start.RETRY_SKIPPED, lines)
        self.assertNotIn(run_start.RETRY_PROMPT, prompts)
        self.assertEqual(["section_find_task"], script.kinds())
        self.assertIn("subnatid1 > no", lines)
        self.assertIn("urban skipped for now", text)
        self.assertNotEqual(before, {name: self.card(name).name for name in GEO})

    def test_the_end_of_input_at_the_first_card_after_the_retry(self):
        # CHANGED (2026-10-27, from the comparison to the run): this test was
        # test_the_end_of_input_runs_nothing. It asserted the retry prompt
        # and that the end of input there ran nothing. Now the find runs
        # with no question, and the end of input comes at the first card,
        # which waits.
        self.first_run("GEO")
        before = {name: self.card(name).name for name in GEO}
        script = rf.RunScript()
        code, lines, prompts, _held = self.rerun("GEO", script=script)
        text = "\n".join(lines)
        self.assertEqual(section_run.REVIEW_PENDING, code, text)
        self.assertNotIn(run_start.RETRY_PROMPT, prompts)
        self.assertIn(run_start.retry_covered(["GEO"]), lines)
        self.assertIn("subnatid1 > ", lines)
        self.assertEqual(["section_find_task", "section_fill_task"], script.kinds())
        self.assertNotEqual(before, {name: self.card(name).name for name in GEO})

    def test_section_limits_the_list(self):
        self.first_run("DEM")
        self.first_run("GEO")
        self.assertEqual(["DEM", "GEO"], [item.code for item in self.failed()])
        # --section GEO: only GEO is listed, and only its find runs.
        # CHANGED (2026-10-27, from the comparison to the run): no answer to
        # the retry; the answer "yes" is gone. The assertions stay.
        script = rf.RunScript()
        code, lines, _prompts, _held = self.rerun("GEO", script=script)
        text = "\n".join(lines)
        self.assertEqual(section_run.REVIEW_PENDING, code, text)
        self.assertIn(GEO_LINE, lines)
        self.assertFalse(any(line.startswith("  DEM:") for line in lines), text)
        self.assertEqual(["section_find_task", "section_fill_task"], script.kinds())
        self.assertEqual(["GEO"], script.sections("section_find_task"))
        self.assertEqual("find_failed", self.origin("age", "DEM"))

    def test_the_whole_run_lists_every_agent(self):
        # CHANGED (2026-10-27, from the comparison to the run): no answer to
        # the retry. The check asserted no agent after Enter and both agents
        # after a typed YES. Now both agents come with no answer, the line
        # of retry_covered follows the billable line, and no answer is read.
        self.first_run("DEM")
        self.first_run("GEO")
        ask, lines, held = self.answers(*self.start_answers(), "YES")
        screen = plan_page.Screen(say=lines.append, ask=ask)
        start = run_start.check(self.survey, screen,
                                plan_choices.confirmed_dataset_confirmation(self.survey),
                                codes=schema_catalog.AGENT_CODES)
        self.assertEqual(frozenset({"DEM", "GEO"}), start.retry)
        self.assertEqual(["YES"], held)
        lead = lines.index("flag  " + resume_scan.RETRY_LEAD_MANY.format(count=2))
        self.assertTrue(lines[lead + 1].startswith("  DEM: "), lines[lead + 1])
        self.assertEqual(GEO_LINE, lines[lead + 2])
        # CHANGED (2026-10-20, find limit): each find has 20 requests. The
        # line said 10.
        self.assertEqual("Billable: 2 finds of at most 20 requests each, then the "
                         "fill of their cards.", lines[lead + 3])
        self.assertEqual("These finds run again now with no question. The yes at "
                         "the start of the run covers them.", lines[lead + 4])

    def test_the_whole_run_runs_the_find_of_its_yes(self):
        # A whole run decides SUR and DEM and stops at the first GEO card,
        # after a failed GEO find. The rerun of the whole survey asks, and its
        # yes runs the GEO find once and its fill; SUR and DEM replay free.
        first = rf.RunScript()
        first.find_fail = {"GEO"}
        answers = rf.card_answers()[:rf.card_names().index("subnatid1")]
        ask, lines, _held = self.answers(*answers)
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=first.factory)
        self.assertEqual(section_run.REVIEW_PENDING, code, "\n".join(lines))
        self.assertEqual("find_failed", self.origin("subnatid1"))
        # CHANGED (2026-10-27, from the comparison to the run): no answer to
        # the retry, and no retry prompt (it asserted one prompt).
        script = rf.RunScript()
        code, lines, prompts, _held = self.rerun(None, script=script)
        text = "\n".join(lines)
        self.assertEqual(section_run.REVIEW_PENDING, code, text)
        self.assertEqual(0, prompts.count(run_start.RETRY_PROMPT))
        self.assertIn(GEO_LINE, lines)
        self.assertEqual(["section_find_task", "section_fill_task"], script.kinds())
        self.assertEqual(["GEO"], script.sections("section_find_task"))
        self.assertEqual([None, None], [self.origin(name) for name in GEO])

    def test_ls_yes_runs_one_questionnaire_read(self):
        # CHANGED (2026-10-27, from the comparison to the run): no answer to
        # the retry; the answer "yes" is gone. The assertions stay.
        rf.approve_age(self)
        self.first_run("LS")
        script = rf.RunScript()
        code, lines, _prompts, _held = self.rerun("LS", script=script)
        text = "\n".join(lines)
        self.assertEqual(section_run.REVIEW_PENDING, code, text)
        # CHANGED (2026-10-20, find limit): the read of LS has 20 requests.
        # The line said 10.
        self.assertIn("Billable: 1 questionnaire read of at most 20 requests, then "
                      "the fill of its cards.", lines)
        # One read (no section find for LS), then one fill of the three
        # cards. CHANGED (2026-10-05, option B): the fill has lstatus too (see
        # LS above), so three origins are None. The list had two.
        self.assertEqual(["questionnaire_read_task", "section_fill_task"],
                         script.kinds())
        fill = script.sessions[1]["opening"]
        self.assertEqual(sorted(LS), sorted(
            task["variable"] for task in fill["tasks"]["variables"]))
        self.assertEqual([None] * len(LS),
                         [self.origin(name, "LS") for name in LS])

    def test_a_start_check_with_no_yes_retries_nothing(self):
        # A direct call of the run (no start check) and a StartCheck with no
        # yes keep the cards: the rerun sends no request.
        self.first_run("GEO")
        before = {name: self.card(name).name for name in GEO}
        for start in (None, run_start.StartCheck(rebuild=frozenset(), scan=None)):
            with self.subTest(start=start):
                ask, lines, _held = self.answers()
                code = section_run.run(self.survey, section="GEO", say=lines.append,
                                       ask=ask, runner_factory=rf.refuse, start=start)
                self.assertEqual(section_run.REVIEW_PENDING, code, "\n".join(lines))
                self.assertEqual(before, {name: self.card(name).name for name in GEO})


# ---------------------------------------------------------------------------
# 3. --plan-only
# ---------------------------------------------------------------------------


class ThePlanOnlyTests(RetryCase):
    def plan_only(self):
        ask, lines, held = self.answers("yes")
        prompts: list[str] = []

        def asked(prompt):
            prompts.append(prompt)
            return ask(prompt)

        with mock.patch.object(section_session.readiness_chat, "build_runner",
                               side_effect=rf.refuse):
            code = harmonize.run(self.survey, gld_schema=plan_page.DEFAULT_SCHEMA,
                                 ask=asked, say=lines.append, after_confirmation=None,
                                 proposal_only=True, confirmation_only=True,
                                 whole_run=True)
        return code, lines, prompts, held

    def test_plan_only_lists_the_failed_finds_and_asks_nothing(self):
        self.first_run("GEO")
        code, lines, prompts, held = self.plan_only()
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], held)
        lead = lines.index("flag  " + resume_scan.RETRY_LEAD_ONE)
        self.assertEqual(GEO_LINE, lines[lead + 1])
        self.assertEqual(plan_page.PLAN_ONLY_RETRY, lines[lead + 2])
        # One question only: the prompt of the page.
        self.assertEqual(1, len(prompts), prompts)
        self.assertNotIn(run_start.RETRY_PROMPT, prompts)
        self.assertEqual("find_failed", self.origin("urban"))

    def test_plan_only_with_no_failed_find_lists_nothing(self):
        self.first_run("GEO", fail=False)
        code, lines, prompts, _held = self.plan_only()
        self.assertEqual(0, code, "\n".join(lines))
        self.assertNotIn(resume_scan.RETRY_LEAD_ONE, "\n".join(lines))
        self.assertNotIn(plan_page.PLAN_ONLY_RETRY, "\n".join(lines))
        self.assertEqual(1, len(prompts), prompts)


if __name__ == "__main__":
    unittest.main()
