"""The whole harmonization run and the labor-status agent (build B1).

Added (2026-09-30, B1 run loop). The owner approved spec R3, R4 and R8:
"R1, R2, R3, R4, R6 and R7 "yes"; R8 "sure"". The tests use the invented
survey of run_fixtures.py. One scripted runner answers every session, so no
model call and no network call happen. Payload construction, the finds, the
trim, the fills, the questionnaire read, the lstatus session, the executor,
the Stata render, the checks, the cards and the decisions all stay real.

CHANGED (2026-10-05, option B): lstatus is a variable of the LS fill. The
lstatus session, its LAB payload and its route step are gone, so the tests
of the labor-status agent assert one read and one fill of minlaborage,
lstatus and icls_v, and the LS find holds an entry for lstatus. Each changed
assertion has its own CHANGED note. The lstatus review (2026-10-04), option
B: "move lstatus onto the normal LS fill with the coming routes". The owner,
2026-10-05: "yes, we have to make that fix, add that... but please push the
whole thing".
"""
from __future__ import annotations

import importlib.util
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

import harmonize  # noqa: E402
import payload_builder  # noqa: E402
import questionnaire_extract  # noqa: E402
import run_fixtures as rf  # noqa: E402
import schema_catalog  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import survey_run  # noqa: E402

# CHANGED (2026-10-07, small [s] context): the note ends with "and revise
# the proposal", a change word, so it opens change mode with the full
# context. It was "Read the labor module again.", which has no change word
# and now opens question mode, where the agent cannot submit. The tests
# that use it expect a revised proposal. Owner, 2026-10-06: "yes, we need to
# fix that [s] code".
NOTE = "Read the labor module again and revise the proposal."
# CHANGED (2026-10-05, option B): the text of the flag line of the lstatus
# session after a failed read (lstatus_pilot.READ_FAILED_MESSAGE), which is
# gone with the session. The tests check that it never shows.
OLD_READ_FAILED = ("The questionnaire extract failed, so the full questionnaire "
                   "is attached.")


def lstatus_fills(script):
    """The fills of a scripted run whose batch holds lstatus (Added
    2026-10-05, option B: the LS fill fills lstatus)."""
    return [item for item in script.sessions
            if item.get("kind") == "section_fill_task"
            and "lstatus" in [task["variable"] for task in
                              item["opening"]["tasks"]["variables"]]]


def boxes(lines):
    """The card titles in the order the run shows them.

    CHANGED (2026-10-02, card titles): the titles are read with
    rf.shown_cards, in place of the prefix "GLD HARMONIZATION - TST_2024_LFS
    - ", which no card title holds now. Owner, 2026-10-02: "can we remove
    GLD HARMONIZATIOn GHA 2025 QLFS in every variable?". shown_cards checks
    each title in full."""
    return rf.shown_cards(lines)


def card_order():
    """The expected card titles: the agent table in card order.

    CHANGED (2026-10-01, B2 new constructions): the cards of the fixture
    (run_fixtures.card_names): one constants card for its five members, and
    the automatic cards after their parents. Spec S1: "One summary card for
    the six, with one approval"; spec S4: "Each gets the normal card, marked
    "computed by code", after the card of its parent".

    CHANGED (2026-10-02, card titles): the lstatus card is "lstatus" and was
    "labor status". The title names the variable as the do-file template
    writes it ("Labour (LS) 2/3 - lstatus"). Owner, 2026-10-02: "it should
    jsut be Survey (SUR -- whatever SUR (say 1/10) whatever space dot space
    WAVE is in the do file template"."""
    return rf.card_names()


class WholeRunTests(rf.RunCase):
    """Spec R3: one pass through the 9 agents, one summary line."""

    def run_all(self, script, *answers, **options):
        ask, lines, held = self.answers(*answers)
        factory = rf.refuse if script is None else script.factory
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=factory, **options)
        return code, lines, held

    def test_the_nine_agents_run_in_table_order_and_cards_in_card_order(self):
        script = rf.RunScript()
        code, lines, held = self.run_all(script, *rf.card_answers())
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(card_order(), boxes(lines))
        # Added (2026-10-02, card titles): the survey box shows once, before
        # the first card, and no card title holds the survey name.
        self.assertEqual(1, lines.count(rf.SURVEY_BOX))
        # CHANGED (2026-10-27, card no cuts): the constants title takes two
        # lines, so the checks read the first line of each title
        # (rf.title_starts). They read single lines with rf.shown_cards.
        self.assertLess(lines.index(rf.SURVEY_BOX),
                        lines.index(rf.plain_title(rf.FIXTURE_CONSTANTS).split("\n")[0]))
        titles = rf.title_starts(lines)
        self.assertEqual(len(card_order()), len(titles))
        self.assertFalse(any("TST_2024_LFS" in line for line in titles))
        # Each agent with no route makes one find; LS makes no model find.
        # CHANGED (2026-11-12, section 10): the find of the tenth agent comes
        # last, after WAGE. The list ended with "WAGE".
        self.assertEqual(["SUR", "DEM", "GEO", "EDU", "JOB", "IND", "OCC", "WAGE",
                          "SEC"],
                         script.sections("section_find_task"))
        # CHANGED (2026-09-30, B1 run loop, stage 3): DEM fills age, because
        # lstatus needs an approved age. Decision D1: "after age (DEM) and
        # minlaborage are approved, the run applies the GLD labor-age rule to
        # lstatus". The old list was ["GEO", "LS"].
        self.assertEqual(["DEM", "GEO", "LS"], script.sections("section_fill_task"))
        self.assertEqual(1, script.kinds().count("questionnaire_read_task"))
        # CHANGED (2026-10-05, option B): the assertions were one lstatus
        # session ("harmonization_specialist_task") right after the LS fill.
        # The LS fill fills lstatus now, so no lstatus session runs, and the
        # one LS fill holds lstatus.
        self.assertEqual(0, script.kinds().count("harmonization_specialist_task"))
        self.assertEqual(1, len(lstatus_fills(script)))
        # The read comes before the LS fill.
        kinds = script.kinds()
        read = kinds.index("questionnaire_read_task")
        self.assertEqual("section_fill_task", kinds[read + 1])
        for variable in ("age", "subnatid1", "urban", "minlaborage", "icls_v"):
            self.assertIn(f"{variable} approved", text)
        # The lstatus approval is complete: the run applied the labor-age rule.
        # CHANGED (2026-10-04, lstatus fix A3, F26): the assertion was
        # 'Labor status approved'. The lstatus lines name the variable as the
        # lines of the other cards do. Owner, 2026-10-04: "yes" to "card
        # fixes now".
        self.assertIn("lstatus approved", text)

    def test_a_rerun_makes_no_request_and_shows_no_card(self):
        # [k] on lstatus: a skipped card is not shown again, for every
        # variable, lstatus included (spec R3, one rule).
        code, _lines, _held = self.run_all(
            rf.RunScript(), *rf.card_answers(skip_lstatus=True))
        self.assertEqual(0, code)
        code, lines, _held = self.run_all(None)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-10-01, B2 new constructions): SUR holds 14 variables
        # and the summary counts the 4 automatic variables (B2 plan, R7).
        # The 5 approved constants join the 4 approvals of B1. countrycode,
        # hhid, pid and the 4 automatic cards add 7 unresolved. The B1 line
        # was "4 approved, 1 skipped, 34 unresolved, 0 open".
        self.assertEqual([], boxes(lines))
        # Added (2026-10-02, card titles): no card, so no survey box.
        self.assertNotIn(rf.SURVEY_BOX, lines)
        # CHANGED (2026-10-04, build D2a): 45 unresolved, it was 41. hsize
        # waits for hhid (keys_unclear on this fixture), and nlfreason,
        # potential_lf and underemployment wait for the skipped lstatus. The
        # four were on the waiting list and had no card.
        # Owner, 2026-10-04: "1 2 6 7... I think pretty much they are all
        # important".
        # CHANGED (2026-11-12, section 10): 58 unresolved, it was 45. The 11
        # second-job variables have no source on this fixture, and their 2
        # automatic variables wait for their parents.
        self.assertIn("TST_2024_LFS: 9 approved, 1 skipped, 58 unresolved, 0 open",
                      text)
        self.assertIn("0 requests", text)
        self.assertIn("0 tokens", text)

    def test_a_rerun_starts_at_the_first_card_with_no_decision(self):
        # The first run pauses at the subnatid1 card, after the GEO fill.
        # CHANGED (2026-09-30, B1 run loop, stage 3): the first "a" is now
        # the age card (the fixture approves age for decision D1), so the
        # pause takes the second "a", the subnatid1 card, as before.
        # CHANGED (2026-10-01, B2 new constructions): the constants card adds
        # an "a" before the age card (spec S1: "One summary card for the six,
        # with one approval"), so the pause point is the index of the
        # subnatid1 card. Every card before it takes one answer.
        answers = rf.card_answers()
        first = answers[:rf.card_names().index("subnatid1")]
        code, lines, _held = self.run_all(rf.RunScript(), *first)
        self.assertEqual(2, code, "\n".join(lines))
        script = rf.RunScript()
        code, lines, held = self.run_all(script, *answers[len(first):])
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(card_order()[len(first):], boxes(lines))
        # Added (2026-10-02, card titles): the rerun is a new command, so its
        # first card gets the survey box again, once.
        self.assertEqual(1, lines.count(rf.SURVEY_BOX))
        self.assertEqual([], held)
        # SUR, DEM and GEO reuse every saved step: no find and no fill.
        # CHANGED (2026-10-26, cards at the end): every agent reuses its
        # saved steps, because the first run made the finds and the fills of
        # all 9 agents before its first card. The assertions were the finds
        # ["EDU", "JOB", "IND", "OCC", "WAGE"] and the fill ["LS"] of the
        # agents after the pause. Owner, 2026-10-26: "all the variable cards
        # would just happen in the end".
        self.assertEqual([], script.sections("section_find_task"))
        self.assertEqual([], script.sections("section_fill_task"))
        self.assertEqual([], script.sessions)

    def test_a_pause_gives_exit_2_and_the_summary(self):
        code, lines, _held = self.run_all(rf.RunScript(), "k", "k")
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertIn(survey_run.PAUSED_MESSAGE, text)
        # CHANGED (2026-10-01, B2 new constructions): SUR holds 14 variables
        # and the summary counts the 4 automatic variables (B2 plan, R7).
        # The first "k" skips the 5 constants of the constants card, and the
        # second "k" the countrycode card. The B1 line was "0 approved, 0
        # skipped, 2 unresolved, 37 open".
        # CHANGED (2026-10-04, build D2a): 49 open, it was 45: hsize,
        # nlfreason, potential_lf and underemployment are agent variables
        # now. The waiting line is gone; the test asserted "waiting for build
        # D: hsize, nlfreason, potential_lf, underemployment".
        # Owner, 2026-10-04: "1 2 6 7... I think pretty much they are all
        # important".
        # CHANGED (2026-11-12, section 10): 62 open, it was 49: the 11
        # second-job variables and their 2 automatic variables.
        self.assertIn("TST_2024_LFS: 0 approved, 5 skipped, 1 unresolved, 62 open",
                      text)
        self.assertNotIn("waiting for build", text)

    def test_a_ctrl_c_gives_130_and_the_summary(self):
        lines: list[str] = []
        answered = iter(["k"])

        def ask(prompt):
            lines.append(prompt)
            try:
                return next(answered)
            except StopIteration:
                raise KeyboardInterrupt from None

        script = rf.RunScript()
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=script.factory)
        text = "\n".join(lines)
        self.assertEqual(130, code, text)
        self.assertIn(survey_run.INTERRUPTED_MESSAGE, text)
        # CHANGED (2026-10-01, B2 new constructions): SUR holds 14 variables
        # and the summary counts the 4 automatic variables (B2 plan, R7).
        # The one "k" skips the 5 constants. The B1 line was "0 approved, 0
        # skipped, 1 unresolved, 38 open".
        # CHANGED (2026-10-04, build D2a): 50 open, it was 46: the four
        # variables of the old waiting list are agent variables now.
        # Owner, 2026-10-04: "1 2 6 7... I think pretty much they are all
        # important".
        # CHANGED (2026-11-12, section 10): 63 open, it was 50: the 11
        # second-job variables and their 2 automatic variables.
        self.assertIn("TST_2024_LFS: 0 approved, 5 skipped, 0 unresolved, 63 open",
                      text)

    def test_a_safe_failure_gives_1_and_the_summary(self):
        # CHANGED (2026-09-30, B1 run loop, stage 3): the builder takes the
        # approvals of the earlier agents. Spec R5: "Build each agent's
        # payload with the identities of the complete approvals of the
        # earlier agents (approved_dependencies)." The counts move: age is
        # approved now (6 approved and 15 unresolved, before 5 and 16).
        def build(survey, *, section, confirmation=None, **options):
            if section == "JOB":
                raise payload_builder.PayloadBuildError(
                    "The invented JOB payload cannot be built.")
            return section_run._load_or_build_payload(survey, section=section,
                                                      **options)

        # CHANGED (2026-10-27, check audit): an error inside one agent no
        # longer stops the run. JOB gets the FAIL line and one dim line, and
        # the run goes on: IND, OCC and WAGE run their finds and fills, and
        # the cards follow. The first card gets the end of input, so the run
        # pauses there (exit 2). The test asserted exit 1, the line
        # FAILED_MESSAGE, no card and no request of a later agent. The guard
        # stays: a gateway error and a Ctrl-C still stop the run
        # (test_gateway_stop.py, test_a_ctrl_c_gives_130_and_the_summary).
        # Owner, 2026-10-26: "Stop being so anal".
        script = rf.RunScript()
        code, lines, held = self.run_all(script, build_payload=build)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertIn("FAIL  The invented JOB payload cannot be built.", text)
        self.assertNotIn(survey_run.FAILED_MESSAGE, text)
        self.assertIn(section_run.AGENT_STOPPED_NO_CARD.format(code="JOB"),
                      " ".join(text.split()))
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        for later in ("IND", "OCC", "WAGE", "SEC"):
            self.assertIn(later, script.sections("section_find_task"))
        self.assertNotIn("JOB", script.sections("section_find_task"))
        self.assertIn(survey_run.CARDS_LINE.format(count=len(schema_catalog.AGENTS)),
                      lines)
        self.assertNotIn("empstat", boxes(lines))
        # The history of the count line of before:
        # The 21 variables of the first five agents are decided, and the 18
        # variables of JOB, IND, OCC and WAGE are open.
        # CHANGED (2026-10-01, B2 new constructions): SUR holds 14 variables
        # and the summary counts the 4 automatic variables (B2 plan, R7).
        # Now the 29 variables of the first five agents and educat5 and
        # educat4 are decided: 11 approved (the 5 constants and the 6 of B1)
        # and 20 unresolved (9 SUR, 4 DEM, 5 EDU and the 2 educat cards). The
        # 18 variables of JOB, IND, OCC and WAGE, industrycat4 and
        # occup_skill are open. The B1 line was "6 approved, 0 skipped, 15
        # unresolved, 18 open".
        # CHANGED (2026-10-04, build D2a): 21 unresolved and 23 open, it was
        # 20 and 20. DEM has hsize, which waits for hhid (unresolved), and JOB
        # has 11 variables (3 more open). Owner, 2026-10-04: "1 2 6 7... I
        # think pretty much they are all important". The line was "11
        # approved, 0 skipped, 21 unresolved, 23 open".

    def test_a_failed_find_gives_find_failed_cards_and_the_next_agent_runs(self):
        # Decision D5: "A failed find makes that agent's variables
        # unresolved, and the run goes on."
        script = rf.RunScript()
        script.find_fail = {"DEM"}
        # CHANGED (2026-09-30, B1 run loop, stage 3): the age card is a
        # find_failed card now, so it gets [k], and lstatus and its
        # dependents wait for age. Decision D3: "A skipped or unresolved
        # parent makes its dependents unresolved, with no model call."
        # CHANGED (2026-10-27, check audit): the failed find asks the retry
        # question at once, and Enter ("") skips it. The flag line and the
        # skip line say that the variables get unresolved cards. The test
        # asserted the flag line of find_failed, which the skip line replaces
        # after the question. Owner, 2026-10-26: "Stop being so anal".
        code, lines, _held = self.run_all(script, "",
                                          *rf.card_answers(skip_age=True))
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("flag  " + section_run.FIND_AGAIN_LEAD.format(agent="DEM"), lines)
        self.assertIn(section_run.FIND_AGAIN_PROMPT.format(agent="DEM"), lines)
        self.assertIn(section_run.FIND_AGAIN_SKIPPED, " ".join(text.split()))
        self.assertEqual(1, script.sections("section_find_task").count("DEM"))
        work = self.work / "variables"
        # CHANGED (2026-10-02, build D head rule): relationharm needs the
        # approved hhid, pid, male and age for the head rule (owner,
        # 2026-10-02: "So there should be one household head."). In this
        # invented run hhid and pid are unresolved (keys_unclear), so by
        # decision D3 relationharm leaves the failed find with a card from
        # code that waits for hhid and pid. The test asserted find_failed
        # for every DEM variable; it now asserts that card for relationharm
        # and find_failed for the four other DEM variables, as before.
        # CHANGED (2026-10-04, build D2a): hsize is in DEM now. Code counts
        # it, so it is never in the find or the fill; here it waits for the
        # unresolved hhid. Owner, 2026-10-04: "1 2 6 7... I think pretty much
        # they are all important".
        for variable in schema_catalog.agent_variables("DEM"):
            pointer = json.loads((work / variable / "current.json").read_text())
            task = json.loads((self.work / pointer["task"]["ref"]).read_text())
            if variable == "relationharm":
                self.assertEqual(("waits_for", "hhid and pid"),
                                 (task["origin"], task["waits_for"]))
                continue
            if variable == "hsize":
                self.assertEqual(("waits_for", "hhid"),
                                 (task["origin"], task["waits_for"]))
                continue
            self.assertEqual("find_failed", task["origin"], variable)
        # No lstatus session runs while age has no approval.
        # CHANGED (2026-10-05, option B): and no fill holds lstatus (the LS
        # fill fills lstatus now; no lstatus session exists).
        self.assertEqual(0, script.kinds().count("harmonization_specialist_task"))
        # CHANGED (2026-10-26, cards at the end): the LS fill runs before the
        # age card, while age has no decision and [s] on the age card can
        # still give it an approval, so one LS fill holds lstatus. The
        # assertion was no such fill. The owner accepted that a later fill
        # is paid before its parent card ("I think 2 is the relevant one").
        # The rule of the test stays at the card: the lstatus proposal never
        # ran, and the lstatus card waits for age.
        self.assertEqual(1, len(lstatus_fills(script)))
        pointer = json.loads((work / "lstatus" / "current.json").read_text())
        task = json.loads((self.work / pointer["task"]["ref"]).read_text())
        self.assertEqual(("waits_for", "age"), (task["origin"], task["waits_for"]))
        model = (self.work / pointer["attempt_ref"]).parent / task["model_attempt"]
        self.assertFalse((model / "result.json").exists())
        # The other direction: GEO, the next agent, still runs its find and
        # its fill, and its cards are approved.
        self.assertIn("GEO", script.sections("section_find_task"))
        self.assertIn("GEO", script.sections("section_fill_task"))
        self.assertIn("subnatid1 approved", text)
        self.assertNotIn("The GEO find gave no valid result", text)

    def test_a_fill_that_stops_before_its_attempts_gives_unresolved_cards(self):
        # Added (2026-10-27, check audit): the example of the audit. The GEO
        # fill stops before its attempts exist. Each GEO variable gets an
        # unresolved fill_failed card whose text names the error type and
        # never the text of the error, and the later agents run. Owner,
        # 2026-10-26: "Stop being so anal".
        real = section_session.run_section_fill

        def fill(survey, payload, *, section, **options):
            if section == "GEO":
                raise section_session.SectionSessionError(
                    "invented text that a card must not hold")
            return real(survey, payload, section=section, **options)

        script = rf.RunScript()
        code, lines, _held = self.run_all(script, fill=fill)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertIn("FAIL  invented text that a card must not hold", text)
        self.assertIn("The GEO agent stopped. 2 open variables got an unresolved "
                      "card, and the run goes on with the next agent.",
                      " ".join(text.split()))
        for variable in schema_catalog.agent_variables("GEO"):
            pointer = json.loads((self.work / "variables" / variable
                                  / "current.json").read_text())
            attempt = (self.work / pointer["attempt_ref"])
            task = json.loads((attempt / "task.json").read_text())
            self.assertEqual("fill_failed", task["origin"], variable)
            proposal = (attempt / "proposal.json").read_text()
            self.assertIn("(SectionSessionError)", proposal)
            self.assertNotIn("invented text", proposal)
        # CHANGED (2026-11-12, section 10): the agent Secondary activity (SEC)
        # comes last, after WAGE. The list ended with WAGE.
        for later in ("EDU", "JOB", "IND", "OCC", "WAGE", "SEC"):
            self.assertIn(later, script.sections("section_find_task"))

    def test_a_yes_at_the_retry_question_runs_the_find_again_now(self):
        # Added (2026-10-27, check audit): a yes runs the failed find again
        # in this run (paid), so the agent does not wait for a new run. The
        # find that fails again gives the find_failed cards with no second
        # question. Owner, 2026-10-26: "Stop being so anal".
        script = rf.RunScript()
        script.find_fail = {"DEM"}
        code, lines, _held = self.run_all(script, "yes",
                                          *rf.card_answers(skip_age=True))
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(2, script.sections("section_find_task").count("DEM"))
        self.assertEqual(1, sum(line.startswith(section_run.FIND_AGAIN_PROMPT.format(
            agent="DEM")) for line in lines))
        # The second failure says so with the flag line of find_failed.
        self.assertIn("The DEM find gave no valid result. Its variables get "
                      "unresolved cards.", text)
        work = self.work / "variables"
        pointer = json.loads((work / "age" / "current.json").read_text())
        task = json.loads((self.work / pointer["task"]["ref"]).read_text())
        self.assertEqual("find_failed", task["origin"])

    def test_the_summary_line_holds_the_counts_lists_deferred_and_usage(self):
        script = rf.RunScript(tokens=(3000, 250))
        code, lines, _held = self.run_all(script, *rf.card_answers())
        self.assertEqual(0, code, "\n".join(lines))
        requests = sum(item["requests"] for item in script.sessions)
        # CHANGED (2026-09-30, B1 run loop, stage 3): the DEM fill of age
        # adds one request, and age is approved (decision D1 needs it). The
        # old values were 12 requests, 5 approved, 34 unresolved and 39,000
        # tokens.
        # CHANGED (2026-10-05, option B): 12 requests, it was 13. The LS fill
        # fills lstatus, so the lstatus session and its request are gone. The
        # tokens are 12 x 3,250 = 39,000 (it was 13 x 3,250 = 42,250).
        # CHANGED (2026-11-12, section 10): 13 requests, it was 12. The find
        # of the agent Secondary activity adds one request. The tokens are
        # 13 x 3,250 = 42,250 (it was 39,000), and 57 cards are unresolved
        # (it was 44): the 11 second-job variables and their 2 automatic
        # variables.
        self.assertEqual(13, requests)
        end = lines[lines.index(next(line for line in lines
                                     if line.startswith("ok    TST_2024_LFS:"))):]
        # The line folds at 99 columns, so the tokens go on the next line.
        # CHANGED (2026-10-01, B2 new constructions): SUR holds 14 variables
        # and the summary counts the 4 automatic variables (B2 plan, R7).
        # 11 approved: the 5 constants and the 6 of B1. 40 unresolved: the 33
        # of B1, countrycode, hhid, pid and the 4 automatic cards. The
        # requests stay 13: code builds the constants and the keys with no
        # request. The B2 waiting list is gone (decision B2-D20). The B1 line
        # was "6 approved, 0 skipped, 33 unresolved, 0 open, 18 deferred, 13
        # requests", and the B1 test asserted the "waiting for build B2" line.
        # CHANGED (2026-10-01, B3 short fixes, F5): "18 deferred" became "18
        # deferred by the plan", so "13 requests" moves to the second line.
        # Owner: "On the short-fix: yes do them". Reason: F5, "make it clear
        # that the 18 are the deferred variables of the plan". The B2 lines
        # were "... 0 open, 18 deferred, 13 requests" and "42,250 tokens".
        # CHANGED (2026-10-04, build D2a): 44 unresolved, it was 40. hsize
        # waits for hhid (keys_unclear on this fixture), and the JOB find
        # marks nlfreason, potential_lf and underemployment no_source. The
        # requests stay 13: code counts hsize, and the three get no fill. The
        # waiting line is gone; the test asserted "waiting for build D: hsize,
        # nlfreason, potential_lf, underemployment", and that a waiting
        # variable gets no card. Now each of the four gets a card.
        # Owner, 2026-10-04: "1 2 6 7... I think pretty much they are all
        # important".
        # CHANGED (2026-11-12, section 10): 7 deferred. It was 18. The owner
        # restored the 11 second-job variables.
        self.assertEqual("ok    TST_2024_LFS: 11 approved, 0 skipped, 57 unresolved, "
                         "0 open, 7 deferred by the plan", end[0])
        self.assertEqual("      13 requests, 42,250 tokens", end[1])
        joined = " ".join(line.strip() for line in end)
        self.assertNotIn("waiting for build", joined)
        self.assertTrue(all(len(line) <= 99 for line in end), end)
        for variable in ("hsize", "nlfreason", "potential_lf", "underemployment"):
            self.assertTrue((self.work / "variables" / variable / "current.json")
                            .is_file(), variable)

    def test_an_agent_table_drift_stops_before_any_request(self):
        # CHANGED (2026-10-04, build D2a): the drift is a JOB row with no
        # underemployment. It was a D list with three of the four variables,
        # but the D list is gone and the four are agent variables now.
        # Owner, 2026-10-04: "1 2 6 7... I think pretty much they are all
        # important".
        agents = tuple(
            agent._replace(variables=tuple(name for name in agent.variables
                                           if name != "underemployment"))
            for agent in schema_catalog.AGENTS)
        with mock.patch.object(schema_catalog, "AGENTS", agents):
            code, lines, _held = self.run_all(None)
        text = "\n".join(lines)
        self.assertEqual(1, code, text)
        self.assertIn("underemployment", text)
        self.assertEqual([], boxes(lines))
        self.assertFalse((self.work / "payloads").exists())
        # The other direction: the real table passes.
        # CHANGED (2026-10-01, B2 new constructions): SUR holds the 8 code
        # variables, so the agents hold 47 variables (B2 plan, R2). It was 39.
        # CHANGED (2026-10-04, build D2a): 51, with hsize, nlfreason,
        # potential_lf and underemployment. It was 47. Owner, 2026-10-04: "1 2
        # 6 7... I think pretty much they are all important".
        # CHANGED (2026-11-12, section 10): 62, with the 11 second-job
        # variables. It was 51.
        self.assertEqual(62, schema_catalog.check_agent_table()["agents"])


class LaborStatusAgentTests(rf.RunCase):
    """Spec R4: the labor-status agent, one agent with --section LS."""

    def setUp(self):
        # CHANGED (2026-09-30, B1 run loop, stage 3): each test first runs
        # DEM alone and approves age, with its own script. Decision D1:
        # "after age (DEM) and minlaborage are approved, the run applies the
        # GLD labor-age rule to lstatus". Without an approved age, lstatus
        # waits for age (D3) and no lstatus session runs. The one-agent
        # command replays the approved age for free (replay_earlier).
        super().setUp()
        rf.approve_age(self)

    def run_ls(self, script, *answers, **options):
        ask, lines, held = self.answers(*answers)
        factory = rf.refuse if script is None else script.factory
        code = section_run.run(self.survey, section="LS", say=lines.append,
                               ask=ask, runner_factory=factory, **options)
        return code, lines, held

    def ls_payload(self):
        return payload_builder.load_current_payload(self.survey, section="LS")

    def lstatus_payload(self):
        """CHANGED (2026-10-05, option B): the payload of lstatus is the LS
        payload. It was the LAB payload (payloads/current.json)."""
        return self.ls_payload()

    def find_file(self):
        return questionnaire_extract.find_path(
            self.work, "LS", self.ls_payload().revision)

    # CHANGED (2026-10-01, B4b item 15): the answers were ("a", "reviewed")
    # for each of the three cards. [a] approves a review result at once now.
    # Owner, 2026-10-01: "Can we also remove the checker in the output?
    # we dont need that". The spec: "The "Type reviewed" prompt goes away."
    FULL = ("a", "a", "a")

    def test_ls_reads_once_fills_once_and_makes_no_find(self):
        # CHANGED (2026-10-05, option B): the kinds were the read, the fill
        # and the lstatus session, the fill held minlaborage and icls_v, and
        # the run made 3 requests. The LS fill fills lstatus now: the read and
        # one fill of the three variables, 2 requests. The fill gets the
        # extract and no PDF, as before.
        script = rf.RunScript()
        code, lines, held = self.run_ls(script, *self.FULL)
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(["questionnaire_read_task", "section_fill_task"],
                         script.kinds())
        fill = script.sessions[1]["opening"]
        self.assertEqual(["minlaborage", "lstatus", "icls_v"],
                         [task["variable"] for task in fill["tasks"]["variables"]])
        # The read has the full PDFs. The fill gets the extract and no PDF.
        self.assertTrue(script.sessions[0]["documents"])
        self.assertEqual([], script.sessions[1]["documents"])
        self.assertIn("LS: 3 approved, 0 skipped, 0 unresolved, 0 open, 2 requests",
                      text)

    def test_the_lstatus_card_comes_between_minlaborage_and_icls_v(self):
        code, lines, _held = self.run_ls(rf.RunScript(), *self.FULL)
        self.assertEqual(0, code, "\n".join(lines))
        # CHANGED (2026-10-02, card titles): "lstatus" was "labor status".
        # The title names the variable as the template writes it.
        self.assertEqual(["minlaborage", "lstatus", "icls_v"], boxes(lines))

    def test_the_fill_evidence_holds_the_printed_labor_universe(self):
        script = rf.RunScript()
        code, lines, _held = self.run_ls(script, *self.FULL)
        self.assertEqual(0, code, "\n".join(lines))
        evidence = script.sessions[1]["opening"]["evidence"]
        self.assertEqual(rf.UNIVERSE, evidence["labor_universe"]["text_en"])
        self.assertEqual(["Q1"], [item["id"] for item in evidence["questions"]])
        self.assertEqual([], evidence["columns"])
        # The other direction: an extract with no printed universe adds no
        # key, and neither does the fill of another agent.
        script = rf.RunScript()
        script.universe = False
        self.setUp()
        code, lines, _held = self.run_ls(script, *self.FULL)
        self.assertEqual(0, code, "\n".join(lines))
        self.assertNotIn("labor_universe", script.sessions[1]["opening"]["evidence"])

    def test_the_ls_find_is_saved_and_loads_again_with_0_requests(self):
        # CHANGED (2026-10-01, B4b item 15): no "reviewed" answer, because [a]
        # approves a review result at once. Owner, 2026-10-01: "Can we also
        # remove the checker in the output? we dont need that". The spec:
        # "The "Type reviewed" prompt goes away."
        code, lines, _held = self.run_ls(rf.RunScript(), "a", None)
        self.assertEqual(2, code, "\n".join(lines))
        record = json.loads(self.find_file().read_text())
        self.assertEqual(questionnaire_extract.EXTRACT_FIND_AGENT, record["agent"])
        self.assertEqual(self.ls_payload().revision, record["payload_revision"])
        self.assertEqual(self.lstatus_payload().revision,
                         record["extract_payload_revision"])
        # CHANGED (2026-10-05, option B): the shortlist held minlaborage and
        # icls_v; it holds lstatus too, because lstatus is a task of the LS
        # payload. The extract revision is the LS revision now.
        self.assertEqual({"minlaborage", "lstatus", "icls_v"},
                         set(record["find"]["shortlist"]))
        # CHANGED (2026-10-04, routes build, addition C): each entry of the LS
        # find also carries the classification "one question". Brief C.1:
        # "For LS, the find built from the extract carries it." Owner,
        # 2026-10-04: "it should first classify if this is a multi-varianle of
        # multi-qeuestion resopnse". The entry is still checked exactly.
        # CHANGED (2026-10-05, option B): the entry of lstatus is "several
        # questions", because its value needs the questions of the labor
        # module. The two other entries do not change.
        for name, entry in record["find"]["shortlist"].items():
            several = name == "lstatus"
            self.assertEqual({"columns": [], "question_ids": ["Q1"],
                              "classification": {
                                  "kind": ("several questions" if several
                                           else "one question"),
                                  "reason": (
                                      questionnaire_extract.EXTRACT_ROUTE_REASON
                                      if several else
                                      questionnaire_extract.EXTRACT_FIND_REASON)}},
                             entry, name)
        found = questionnaire_extract.load_saved_find(
            self.survey, self.ls_payload(), section="LS")
        self.assertEqual(record["find"], found)
        # The rerun makes no request: the find, the fill and the lstatus
        # session are saved.
        script = rf.RunScript()
        code, lines, _held = self.run_ls(script, "a", "a")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual([], script.kinds())
        self.assertIn("0 requests", "\n".join(lines))

    def test_another_extract_revision_builds_the_ls_find_again_for_free(self):
        code, _lines, _held = self.run_ls(rf.RunScript(), None)
        self.assertEqual(2, code)
        path = self.find_file()
        record = json.loads(path.read_text())
        record["extract_payload_revision"] = "0" * 64
        path.write_text(json.dumps(record))
        extract = rf.extract(record["find"]["questions"][0]["document_id"])
        found = questionnaire_extract.find_from_extract(
            self.survey, self.ls_payload(), extract, section="LS",
            extract_revision=self.lstatus_payload().revision)
        self.assertEqual(["Q1"], [item["id"] for item in found["questions"]])
        rebuilt = json.loads(path.read_text())
        self.assertEqual(self.lstatus_payload().revision,
                         rebuilt["extract_payload_revision"])
        # The other direction: a saved find that does not validate stops.
        rebuilt["find"]["shortlist"]["minlaborage"] = {"columns": [],
                                                       "question_ids": []}
        path.write_text(json.dumps(rebuilt))
        with self.assertRaises(questionnaire_extract.SavedFindError):
            questionnaire_extract.find_from_extract(
                self.survey, self.ls_payload(), extract, section="LS",
                extract_revision=self.lstatus_payload().revision)

    def test_only_the_ls_agent_accepts_a_find_from_the_extract(self):
        # The other direction of the agent check of saved_find: a GEO find
        # record that names the extract agent is not valid.
        code, _lines, _held = self.run_ls(rf.RunScript(), None)
        self.assertEqual(2, code)
        record = json.loads(self.find_file().read_text())
        document = record["find"]["questions"][0]["document_id"]
        geo = section_run._load_or_build_payload(self.survey, section="GEO")
        path = questionnaire_extract.find_path(self.work, "GEO", geo.revision)
        path.parent.mkdir(parents=True, exist_ok=True)
        saved = {"schema_version": "1.0", "section": "GEO",
                 "agent": questionnaire_extract.FIND_AGENT,
                 "payload_revision": geo.revision,
                 "find": rf.geo.good_find(document)}
        path.write_text(json.dumps(saved))
        self.assertIsNotNone(questionnaire_extract.load_saved_find(
            self.survey, geo, section="GEO"))
        saved["agent"] = questionnaire_extract.EXTRACT_FIND_AGENT
        path.write_text(json.dumps(saved))
        with self.assertRaises(questionnaire_extract.SavedFindError):
            questionnaire_extract.load_saved_find(self.survey, geo, section="GEO")

    def test_the_extract_find_needs_a_question_and_the_ls_agent(self):
        code, _lines, _held = self.run_ls(rf.RunScript(), None)
        self.assertEqual(2, code)
        revision = self.lstatus_payload().revision
        for extract in (None, {"questions": [], "labor_universe": None}):
            with self.assertRaises(section_session.SectionSessionError):
                questionnaire_extract.find_from_extract(
                    self.survey, self.ls_payload(), extract, section="LS",
                    extract_revision="1" * 64)
        with self.assertRaises(section_session.SectionSessionError):
            questionnaire_extract.find_from_extract(
                self.survey, self.ls_payload(), rf.extract("labor-form"),
                section="GEO", extract_revision=revision)

    def test_a_failed_read_gives_find_failed_cards_and_no_fill(self):
        # CHANGED (2026-10-05, option B): lstatus is in the LS batch, so the
        # failed read gives lstatus a find_failed card too. The test asserted
        # that lstatus waits for minlaborage (it had its own route step after
        # the minlaborage card). Each card is still unresolved, and no fill
        # and no lstatus proposal runs.
        # CHANGED (2026-09-30, B1 run loop, stage 3): after [k] on the
        # minlaborage find_failed card, lstatus waits for minlaborage, so no
        # lstatus session runs. The plan check, C7: "in stage 2, an LS read
        # that fails gives lstatus the full PDFs, but from stage 3 lstatus
        # waits for minlaborage". Decision D3: "A skipped or unresolved
        # parent makes its dependents unresolved, with no model call."
        # icls_v keeps its find_failed card. Before, lstatus got the full
        # PDFs and was approved: "k", "a", "reviewed", "k", and 1 approved
        # (the answers before B4b item 15 removed the "reviewed" prompt).
        script = rf.RunScript()
        script.read_fail = True
        # CHANGED (2026-10-27, check audit): the failed read asks the retry
        # question at once, and Enter ("") skips it. The skip line says that
        # the variables get unresolved cards, in place of the flag line of
        # find_failed. Owner, 2026-10-26: "Stop being so anal".
        code, lines, held = self.run_ls(script, "", "k", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertIn("flag  " + section_run.FIND_AGAIN_LEAD.format(agent="LS"), lines)
        self.assertIn(section_run.FIND_AGAIN_SKIPPED, " ".join(text.split()))
        self.assertEqual(0, script.kinds().count("section_fill_task"))
        # One read only, and no lstatus session.
        self.assertEqual(["questionnaire_read_task"], script.kinds())
        self.assertNotIn(OLD_READ_FAILED, text)
        self.assertIn("LS: 0 approved, 0 skipped, 3 unresolved, 0 open", text)
        for variable, origin in (("minlaborage", "find_failed"),
                                 ("lstatus", "find_failed"), ("icls_v", "find_failed")):
            pointer = json.loads((self.work / "variables" / variable
                                  / "current.json").read_text())
            task = json.loads((self.work / pointer["task"]["ref"]).read_text())
            self.assertEqual(origin, task["origin"], variable)

    def test_s_on_an_ls_find_failed_card_talks_with_no_second_read(self):
        # CHANGED (2026-10-01, B4b item 13): the test was
        # test_s_on_an_ls_find_failed_card_reads_again_then_fills, and it
        # asserted one fill of minlaborage with the note. [s] now reads the
        # questionnaire again and then opens a conversation of minlaborage:
        # 2 reads, no fill, one conversation with the note as
        # person_message. Owner, 2026-10-01: "lets just do A... then that
        # convesatoin agent can also revise the proposal".
        # CHANGED (2026-10-03, hotfix): the test was
        # test_s_on_an_ls_find_failed_card_reads_again_then_talks. [s] reads
        # nothing: 1 read (the test asserted 2), the dim line of a missing
        # find, and an opening with no question. The lstatus session then
        # gets the full questionnaire, as after any failed read (the test
        # asserted no READ_FAILED_MESSAGE, because the second read of [s]
        # gave the extract). Owner, 2026-10-03: "when i spawned an agent, it
        # just started readin g the questionnaire files and started doing
        # the find again? Thats wrong".
        script = rf.RunScript()
        script.read_fail = True
        reads = []
        read = script.read

        def read_once_bad(opening):
            reads.append(opening)
            script.read_fail = len(reads) == 1
            return read(opening)

        script.read = read_once_bad
        # CHANGED (2026-10-01, B4b item 15): no "reviewed" answer, because [a]
        # approves a review result at once. Owner, 2026-10-01: "Can we also
        # remove the checker in the output? we dont need that". The spec:
        # "The "Type reviewed" prompt goes away."
        # CHANGED (2026-10-05, option B): the lstatus card is a find_failed
        # card too (lstatus is in the LS batch), so it gets [k] in place of
        # [a]. The test asserted that the lstatus session then got the full
        # questionnaire (READ_FAILED_MESSAGE) after the one read; the
        # lstatus session is gone, and no second read runs.
        # CHANGED (2026-10-27, the card agent): the minlaborage card is a
        # find_failed card, so [s] starts the resolve turn at once, and the
        # scripted agent submits in it. No message is typed, and one
        # conversation holds ``resolve``. The test typed NOTE and asserted
        # two conversations and NOTE as the person_message. The other
        # checks are as before. Owner, 2026-10-26: "Yes please" (on an
        # unresolved card [s] resolves it).
        # CHANGED (2026-10-27, check audit): Enter ("") skips the retry
        # question of the failed read first, so no second read runs. Owner,
        # 2026-10-26: "Stop being so anal".
        # CHANGED (2026-11-12, chat box first): [s] opens the chat box
        # first, so the answers hold one more "" after "s": the Enter in
        # the empty first box, which starts the resolve turn. The checks are
        # as before. Owner, 2026-11-12: "it doesnt let me ask a question...
        # it just auto-prompts for me".
        code, lines, _held = self.run_ls(script, "", "s", "", "a", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(1, len(reads))
        self.assertEqual(0, script.kinds().count("section_fill_task"))
        self.assertEqual(1, text.count(section_run.NO_SAVED_FIND.format(
            agent="LS")))
        talks = rf.change_talks(script)
        self.assertEqual(1, len(talks))
        self.assertNotIn("person_message", talks[0]["opening"])
        self.assertIn("resolve", talks[0]["opening"])
        self.assertEqual(["minlaborage"], [
            task["variable"] for task in talks[0]["opening"]["tasks"]["variables"]])
        self.assertEqual([], talks[0]["opening"]["evidence"]["questions"])
        self.assertIn("minlaborage approved", text)
        # No second read and no lstatus session.
        self.assertNotIn(OLD_READ_FAILED, text)
        self.assertEqual(["questionnaire_read_task", "card_conversation_task"],
                         script.kinds())

    def spoil_extract(self) -> Path:
        """The first run reads and saves an extract. Spoil it, and remove the
        saved LS find, so the run needs the extract again."""
        code, _lines, _held = self.run_ls(rf.RunScript(), None)
        self.assertEqual(2, code)
        path = questionnaire_extract.extract_path(
            self.work, self.lstatus_payload().revision)
        record = json.loads(path.read_text())
        record["extract"] = {"questions": "invalid"}
        path.write_text(json.dumps(record))
        self.find_file().unlink()
        for name in ("minlaborage", "icls_v"):
            (self.work / "variables" / name / "current.json").unlink()
        return path

    def test_a_saved_extract_that_does_not_validate_stops_the_run(self):
        # CHANGED (2026-10-27, check audit): the bad extract moves into
        # Work/harmonization/archive with one flag line, nothing is deleted,
        # and the retry question asks before a new paid read. The end of
        # input skips it, so no request runs and the variables get
        # find_failed cards. The test asserted exit 1 and the stop line "The
        # saved questionnaire extract is not valid". The guard stays: no
        # second paid read starts without a yes (the runner refuses every
        # request here). Owner, 2026-10-26: "Stop being so anal".
        path = self.spoil_extract()
        spoiled = path.read_bytes()
        code, lines, _held = self.run_ls(None)
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertNotIn("FAIL", text)
        self.assertIn("The saved LS questionnaire extract does not pass the check "
                      "of this run, so it moved to", " ".join(text.split()))
        self.assertFalse(path.exists())
        moved = [item for item in (self.work / "archive").rglob(path.name)]
        self.assertEqual(1, len(moved))
        self.assertEqual(spoiled, moved[0].read_bytes())
        self.assertIn(section_run.FIND_AGAIN_PROMPT.format(agent="LS"), lines)
        pointer = json.loads((self.work / "variables" / "minlaborage"
                              / "current.json").read_text())
        task = json.loads((self.work / pointer["task"]["ref"]).read_text())
        self.assertEqual("find_failed", task["origin"])

    def test_a_yes_after_a_bad_saved_extract_reads_again(self):
        # Added (2026-10-27, check audit): the other direction. A yes at the
        # retry question reads the questionnaire again (one paid read).
        self.spoil_extract()
        script = rf.RunScript()
        code, lines, _held = self.run_ls(script, "yes")
        text = "\n".join(lines)
        self.assertEqual(2, code, text)
        self.assertEqual(1, script.kinds().count("questionnaire_read_task"))
        self.assertNotIn("FAIL", text)

    def test_the_ls_pointer_never_changes_current_json(self):
        # CHANGED (2026-10-05, option B): the LS payload holds the three
        # variables, and the run builds no LAB payload, so current.json (the
        # LAB pointer) does not exist. The test asserted a LAB payload with
        # lstatus next to an LS payload with minlaborage and icls_v.
        code, lines, _held = self.run_ls(rf.RunScript(), *self.FULL)
        self.assertEqual(0, code, "\n".join(lines))
        payloads = self.work / "payloads"
        self.assertTrue((payloads / "current-LS.json").is_file())
        self.assertFalse((payloads / "current.json").exists())
        self.assertEqual(("minlaborage", "lstatus", "icls_v"),
                         tuple(self.ls_payload().task_paths))
        shared = json.loads(Path(self.ls_payload().shared_path).read_text())
        self.assertEqual("LS", shared["section"])


def failed_lstatus(_opening):
    """An invented lstatus proposal that fails the local schema check.

    CHANGED (2026-10-05, option B): the proposal of the LS fill; it was the
    tool call of the lstatus session."""
    return {"variable": "lstatus"}


class FailedLstatusSessionTests(rf.RunCase):
    """An lstatus session that ends with no valid proposal (--section LS).

    Added (2026-10-01, B1 run loop, verifier round 1). Spec R6 names "the
    fill failed" as a reason of the unresolved card. A failed section fill
    already gives fill_failed cards, and the run goes on. Before this fix a
    failed lstatus session stopped the run with exit 1 and no card, and each
    rerun started a new paid lstatus session.

    CHANGED (2026-10-05, option B): the LS fill fills lstatus, so the failed
    lstatus proposal comes from the LS fill, and its card is the fill_failed
    card of every fill."""

    def setUp(self):
        # As in LaborStatusAgentTests: DEM runs alone and approves age, so
        # the lstatus session can run (decision D1).
        super().setUp()
        rf.approve_age(self)

    run_ls = LaborStatusAgentTests.run_ls

    def lstatus_sessions(self, script):
        """CHANGED (2026-10-05, option B): the fills that hold lstatus. They
        were the lstatus sessions."""
        return lstatus_fills(script)

    def lstatus_origin(self):
        pointer = json.loads((self.work / "variables" / "lstatus"
                              / "current.json").read_text())
        task = json.loads((self.work / pointer["task"]["ref"]).read_text())
        return task.get("origin")

    def test_a_failed_session_gives_a_fill_failed_card_and_the_run_goes_on(self):
        script = rf.RunScript()
        script.proposals["lstatus"] = failed_lstatus
        # CHANGED (2026-10-01, B4b item 15): no "reviewed" answer, because [a]
        # approves a review result at once. Owner, 2026-10-01: "Can we also
        # remove the checker in the output? we dont need that". The spec:
        # "The "Type reviewed" prompt goes away."
        code, lines, held = self.run_ls(script, "a", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(1, len(self.lstatus_sessions(script)))
        # CHANGED (2026-10-02, card titles): "lstatus" was "labor status".
        # The title names the variable as the template writes it.
        self.assertEqual(["minlaborage", "lstatus", "icls_v"], boxes(lines))
        self.assertEqual("fill_failed", self.lstatus_origin())
        self.assertIn("waits for lstatus", text)
        self.assertIn("LS: 1 approved, 0 skipped, 2 unresolved, 0 open", text)

    def test_a_rerun_shows_the_fill_failed_card_again_with_no_request(self):
        script = rf.RunScript()
        script.proposals["lstatus"] = failed_lstatus
        # CHANGED (2026-10-01, B4b item 15): no "reviewed" answer, because [a]
        # approves a review result at once. Owner, 2026-10-01: "Can we also
        # remove the checker in the output? we dont need that". The spec:
        # "The "Type reviewed" prompt goes away."
        code, lines, _held = self.run_ls(script, "a", None)
        self.assertEqual(2, code, "\n".join(lines))
        code, lines, held = self.run_ls(None, "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        # CHANGED (2026-10-02, card titles): "lstatus" was "labor status".
        self.assertEqual(["lstatus", "icls_v"], boxes(lines))
        self.assertIn("LS: 1 approved, 0 skipped, 2 unresolved, 0 open, 0 requests",
                      text)

    def test_a_failed_attempt_left_by_a_stopped_run_gets_the_card_for_free(self):
        # A Ctrl-C after the failed session and before its card leaves the
        # failed model attempt as the current attempt. The next run writes
        # the card from code and starts no lstatus session.
        script = rf.RunScript()
        script.proposals["lstatus"] = failed_lstatus
        real = section_run._unresolved_attempt

        def stop(*args, **kwargs):
            if args[2] == "lstatus":
                raise KeyboardInterrupt
            return real(*args, **kwargs)

        # CHANGED (2026-10-05, option B): the failed lstatus proposal comes
        # from the LS fill, which runs before the first card, so the Ctrl-C
        # comes before the minlaborage card. The first run gets no answer
        # (it got "a" for minlaborage), and the rerun answers the three
        # cards: "a" for minlaborage, then "k" and "k" as before. The
        # assertions do not change.
        with mock.patch.object(section_run, "_unresolved_attempt", side_effect=stop):
            code, lines, _held = self.run_ls(script)
        self.assertEqual(130, code, "\n".join(lines))
        self.assertIsNone(self.lstatus_origin())
        code, lines, held = self.run_ls(None, "a", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual("fill_failed", self.lstatus_origin())
        self.assertIn("0 requests", text)

    def test_s_on_the_fill_failed_card_talks_and_a_change_gives_the_card(self):
        # CHANGED (2026-10-04, lstatus fix A1): the test was
        # test_s_on_the_fill_failed_card_runs_one_session_with_the_note. It
        # asserted 2 lstatus sessions, the second with the note as
        # human_review_feedback. [s] on the fill_failed card opens the card
        # conversation now, as on every model card: the note is the message
        # of the conversation, and its change becomes the current attempt
        # with no second lstatus session. Owner, 2026-10-04: "the spawn agent
        # still ask what should the agent change, you need to do a deep
        # review of lstatus somethings wrong there". The other assertions
        # stay: the card does not block a change, the revised proposal gets
        # the normal card, and every LS card is approved.
        script = rf.RunScript()
        script.proposals["lstatus"] = failed_lstatus

        # CHANGED (2026-10-08, no word triggers): the agent of question mode
        # calls request_change first (rf.change_then), and the test reads
        # the change session. It asserted one conversation.
        def change(opening, first):
            # CHANGED (2026-10-27, the card agent): the fill_failed card
            # starts the resolve turn at once, and its scripted agent sends
            # nothing; NOTE then submits in the same session. The scripted
            # agent submitted in the opening, which held NOTE before.
            if "resolve" in opening:
                return []
            # CHANGED (2026-10-05, option B): the proposal comes from the
            # opening of the conversation (rf.lstatus_proposal); it read the
            # task of the LAB payload, which is gone.
            proposal = rf.lstatus_proposal(first)
            return [("submit_variable_proposal",
                     {"variable": "lstatus", "proposal": proposal})]

        script.talk_with = rf.change_then(change)
        # CHANGED (2026-10-01, B3 short fixes, F2): icls_v gets "a" only (it
        # got "a" and "reviewed"). Owner: "On the short-fix: yes do them".
        # Reason: F2 removes the only review line of the icls_v card of this
        # fixture (metadata_value), so the card asks no "reviewed". The
        # check that no answer is left (held) does not change.
        # CHANGED (2026-10-01, B4b item 15): no "reviewed" answer, because [a]
        # approves a review result at once. Owner, 2026-10-01: "Can we also
        # remove the checker in the output? we dont need that". The spec:
        # "The "Type reviewed" prompt goes away."
        # CHANGED (2026-11-12, chat box first): [s] opens the chat box
        # first, so the answers hold one more "" after "s": the Enter in
        # the empty first box, which starts the resolve turn. NOTE is the
        # second message, as before. Owner, 2026-11-12: "it doesnt let me
        # ask a question... it just auto-prompts for me".
        code, lines, held = self.run_ls(script, "a", "s", "", NOTE, "a", "a")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual(1, len(self.lstatus_sessions(script)))
        # CHANGED (2026-10-27, the card agent): one conversation, whose
        # opening holds ``resolve`` and whose second message is NOTE. The
        # test asserted two conversations, NOTE as the person_message and
        # "Revised lstatus proposal received". Owner, 2026-10-26: "Yes
        # please".
        talks = [item for item in script.sessions
                 if item.get("kind") == "card_conversation_task"]
        self.assertEqual(1, len(talks))
        self.assertIn("resolve", talks[0]["opening"])
        self.assertEqual(NOTE, talks[0]["openings"][1]["text"])
        self.assertIn("Applying the change...", text)
        # CHANGED (2026-11-04, card spacing): the note wraps at 72 columns
        # after its bullet, so the test reads the words with one space
        # between two words. It read the screen text, where the note was on
        # one line. Owner, 2026-11-04: "Need more white space in that card.
        # Its all packed text."
        self.assertIn("set by you in the conversation: " + NOTE, " ".join(text.split()))
        self.assertIsNone(self.lstatus_origin())
        self.assertIn("LS: 3 approved, 0 skipped, 0 unresolved, 0 open", text)

    def test_a_session_that_stops_before_its_attempt_stops_the_run(self):
        # The other direction: a session that never wrote its attempt would
        # stop in the same way again, so the run stops safely, as for a
        # fill that stops before its attempts exist.
        # CHANGED (2026-10-05, option B): the session is the LS fill (the
        # keyword ``fill``); it was the lstatus route step (``route_step``),
        # which is gone. The assertions do not change.
        def no_attempt(*_args, **_kwargs):
            raise section_session.SectionSessionError(
                "The invented session stopped before its attempt.")

        # CHANGED (2026-10-01, B4b item 15): no "reviewed" answer, because [a]
        # approves a review result at once. Owner, 2026-10-01: "Can we also
        # remove the checker in the output? we dont need that". The spec:
        # "The "Type reviewed" prompt goes away."
        code, lines, _held = self.run_ls(rf.RunScript(), "a", fill=no_attempt)
        text = "\n".join(lines)
        self.assertEqual(1, code, text)
        self.assertIn("The LS run stopped safely before review was completed.", text)
        self.assertFalse((self.work / "variables" / "lstatus"
                          / "current.json").exists())


class EntryTests(unittest.TestCase):
    """Spec R3: the entry command and the request maximum."""

    def test_main_connects_the_whole_run_and_the_agent_codes(self):
        with mock.patch.object(harmonize, "run", return_value=0) as entry:
            with self.assertRaises(SystemExit):
                harmonize.main(["/survey"])
        self.assertIs(harmonize.continue_with_run,
                      entry.call_args.kwargs["after_confirmation"])
        self.assertTrue(entry.call_args.kwargs["whole_run"])
        with mock.patch.object(harmonize, "run", return_value=0) as entry:
            with self.assertRaises(SystemExit):
                harmonize.main(["/survey", "--plan-only"])
        self.assertIsNone(entry.call_args.kwargs["after_confirmation"])
        self.assertTrue(entry.call_args.kwargs["whole_run"])
        for code in schema_catalog.AGENT_CODES:
            with mock.patch.object(harmonize, "run", return_value=0) as entry:
                with self.assertRaises(SystemExit):
                    harmonize.main(["/survey", "--section", code])
            self.assertEqual(code, entry.call_args.kwargs["section"])
            self.assertFalse(entry.call_args.kwargs["whole_run"])
        # The other direction: a code outside the agent table is refused.
        with mock.patch.object(harmonize, "run", return_value=0) as entry, \
                mock.patch("sys.stderr"):
            with self.assertRaises(SystemExit) as stopped:
                harmonize.main(["/survey", "--section", "LAB"])
        self.assertEqual(2, stopped.exception.code)
        entry.assert_not_called()

    def test_continue_with_run_calls_the_whole_run(self):
        # CHANGED (2026-10-01, B4a item 6): continue_with_run now calls the
        # start check (run_start.check) first, which asks the questionnaire
        # question. The test patches it to go on, asserts its one call with
        # the codes of the agent table, and asserts the same call of
        # survey_run.run as before. Owner, 2026-10-01: "separate prompt".
        # CHANGED (2026-10-01, B4a items 1 and 3): survey_run.run also gets
        # the start check (start=), so the run rebuilds only the agents that
        # the person named and replays the saved work for free. Before, the
        # call had no start keyword. Owner (the investigation fix 3, approved
        # with "yes approve"): "the run names the agent and the cause before
        # any paid find".
        import run_start

        held = run_start.StartCheck(rebuild=frozenset({"GEO"}), scan="scan")
        with mock.patch.object(run_start, "check",
                               return_value=held) as start, \
                mock.patch.object(survey_run, "run", return_value=0) as whole, \
                mock.patch.object(harmonize, "finish_export", return_value=0) as finish:
            self.assertEqual(0, harmonize.continue_with_run(
                Path("/survey"), "screen", "confirmation"))
        start.assert_called_once_with(Path("/survey"), "screen", "confirmation",
                                      codes=schema_catalog.AGENT_CODES)
        whole.assert_called_once_with(Path("/survey"), screen="screen",
                                      confirmation="confirmation", start=held)
        finish.assert_called_once_with(Path("/survey"), "screen")

    def test_a_stop_at_the_start_check_runs_nothing(self):
        # Added (2026-10-01, B4a item 6): the other direction. A stop at the
        # start check returns 0 and never calls the whole run.
        import run_start

        with mock.patch.object(run_start, "check", return_value=None), \
                mock.patch.object(survey_run, "run", return_value=0) as whole:
            self.assertEqual(0, harmonize.continue_with_run(
                Path("/survey"), "screen", "confirmation"))
        whole.assert_not_called()

    def test_lstatus_pilot_has_no_direct_command(self):
        # CHANGED (2026-10-05, option B): lstatus_pilot.py is gone, so no
        # direct command of it can exist. The test asserted that the module
        # had no main() and no __main__ block; it now asserts that the module
        # is gone, and the check of section_run stays.
        self.assertIsNone(importlib.util.find_spec("lstatus_pilot"))
        self.assertFalse(hasattr(section_run, "main"))

    def test_the_maximum_is_the_sum_of_the_session_ceilings(self):
        # CHANGED (2026-10-05, option B): the agent with a route (LS) added
        # the lstatus session and its revision (2 x
        # MAX_MODEL_REQUESTS_PER_ATTEMPT). Both are gone, so LS counts its
        # read and its fill, as every agent counts its find and its fill.
        # CHANGED (2026-10-08, JOB fill of 20): the fill of each agent counts
        # session_limits.fill_requests(code), 20 for JOB. The sum used
        # section_session.MAX_FILL_REQUESTS for every agent. Owner, 2026-10-08: "how many variables do we have for JOB? I think
        # we should also incrase the request there", and the answer "20 for
        # JOB only".
        # CHANGED (2026-10-28, second look): the fill of each agent also
        # counts the user lens (2) and one second look with the fill limit
        # of the agent, so ``fill`` is fill_requests + LENS_REQUESTS +
        # fill_requests. One more fill request then adds two for each agent
        # except JOB. The sum had the fill only, and the patched case
        # asserted expected + len(schema_catalog.AGENTS) - 1. Owner,
        # 2026-10-28: "Yes, good Lets try to do everything".
        expected = 0
        for agent in schema_catalog.AGENTS:
            fill = (2 * session_limits.fill_requests(agent.code)
                    + session_limits.LENS_REQUESTS)
            if not agent.extract_find:
                expected += (questionnaire_extract.SectionFindSession.MAX_REQUESTS
                             + fill)
            else:
                # CHANGED (2026-10-07, cost): LS also counts the model find
                # that follows a read with no question. It counted the read
                # and the fill only.
                expected += (questionnaire_extract.QuestionnaireReadSession.MAX_REQUESTS
                             + questionnaire_extract.SectionFindSession.MAX_REQUESTS
                             + fill)
        self.assertEqual(section_session.MAX_FILL_REQUESTS + 10,
                         session_limits.fill_requests("JOB"))
        self.assertEqual(expected, survey_run.max_requests())
        # The sessions take their ceilings from session_limits.
        self.assertEqual(session_limits.MAX_READ_REQUESTS,
                         questionnaire_extract.SectionFindSession.MAX_REQUESTS)
        self.assertEqual(session_limits.MAX_FILL_REQUESTS,
                         section_session.MAX_FILL_REQUESTS)
        # CHANGED (2026-10-08, JOB fill of 20): one more fill request adds
        # one per agent except JOB, whose fill reads JOB_FILL_REQUESTS. The
        # assertion was expected + len(schema_catalog.AGENTS).
        with mock.patch.object(session_limits, "MAX_FILL_REQUESTS",
                               session_limits.MAX_FILL_REQUESTS + 1):
            self.assertEqual(expected + 2 * (len(schema_catalog.AGENTS) - 1),
                             survey_run.max_requests())


if __name__ == "__main__":
    unittest.main()
